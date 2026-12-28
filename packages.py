"""Shared release adapter: download, verify, stage, activate and roll back portfolio packages.

Every install takes the same path. Files are downloaded to a staging folder, checked against a reviewed
pin or a signed schema-1 manifest, checked for the right operating system and CPU, and then renamed into
place. One earlier version is kept. Folder names stay the same across versions because browsers tie saved
progress to a page's address.
"""

from contextlib import contextmanager
from dataclasses import dataclass, field
import hashlib
import hmac
import json
import os
from pathlib import Path, PurePosixPath
import re
import secrets
import shutil
import ssl
import stat
import tarfile
import time
from types import MappingProxyType
import urllib.error
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener
import zipfile

import host
from vendor.portfolio_update import DIGEST, SAFE_NAME, UpdateError, parse_unique

OWNER = "test3457890/"
RECEIPT = ".portfolio-install.json"
DOWNLOAD_HOSTS = frozenset({"github.com", "raw.githubusercontent.com",
                            "release-assets.githubusercontent.com", "objects.githubusercontent.com"})
MANIFEST_LIMIT, SIGNATURE_LIMIT = 32768, 16384  # Same limits as the canonical verifier.
PACKAGE_LIMIT = 2 * 1024 ** 3
MEMBER_LIMIT = 20000
WINDOWS_RESERVED = re.compile(r"(?i)(con|prn|aux|nul|com[1-9]|lpt[1-9])(\..*)?")


class InstallError(Exception):
    """A setup issue that can be explained in the installer window."""


class ModifiedError(InstallError):
    """The installed copy no longer matches what was installed."""


@dataclass(frozen=True)
class Download:
    """A pinned file. `path` is its place in the installed folder, or the archive's file name."""
    path: str
    url: str
    size: int
    sha256: str


@dataclass(frozen=True)
class Signed:
    """A package described by a schema-1 manifest and detached signature beside it."""
    package_url: str
    manifest_url: str
    signature_url: str
    key: str


@dataclass(frozen=True)
class Target:
    entry: str
    files: tuple = ()
    signed: Signed | None = None
    archive: bool = False
    kind: str = "page"  # page, app or terminal
    min_glibc: tuple | None = None
    publisher: str = ""


@dataclass(frozen=True)
class Package:
    """One exact reviewed version. Raise `revision` with every new version of the same project."""
    project: str
    version: str
    revision: int
    targets: dict
    channel: str = "stable"


@dataclass(frozen=True)
class TrustedKey:
    pem: bytes
    sha256: str


# Reviewed public release keys, embedded with their fingerprints. None exists yet, so every signed
# package is refused until the owner creates a key and adds its public half here. See docs/RELEASING.md.
TRUSTED_KEYS = MappingProxyType({})


@dataclass
class Installed:
    version: str
    entry: Path
    kind: str
    note: str = ""


@dataclass
class Status:
    installed: str = ""
    previous: str = ""
    revision: int = 0
    problem: str = ""


# Downloading

class GitHubRedirect(HTTPRedirectHandler):
    max_redirections = 3

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_address(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def check_address(url):
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in DOWNLOAD_HOSTS or parts.port not in (None, 443):
        raise InstallError("The download pointed to an address outside GitHub, so it was stopped.")


def tls_context():
    """Use the operating system's certificates. Packaged Python has no certificate list on some systems."""
    try:
        import truststore
    except ImportError:
        return ssl.create_default_context()
    return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)


def download(url, destination, limit, progress=lambda count: None):
    """Save at most `limit` bytes. Going over the limit is an error, never a truncated success."""
    check_address(url)
    opener = build_opener(HTTPSHandler(context=tls_context()), GitHubRedirect())
    request = Request(url, headers={"User-Agent": "Portfolio-Install/1", "Accept-Encoding": "identity"})
    for attempt in range(3):
        total = 0
        try:
            with opener.open(request, timeout=20) as response, Path(destination).open("wb") as output:
                while block := response.read(256 * 1024):
                    total += len(block)
                    if total > limit:
                        raise InstallError("The download is larger than its reviewed size, so it was stopped.")
                    output.write(block)
                    progress(len(block))
            return
        except urllib.error.HTTPError as exc:
            if exc.code < 500 or attempt == 2:
                raise InstallError(f"GitHub could not supply this file (HTTP {exc.code}). Try again later.") from exc
        except (urllib.error.URLError, TimeoutError, ConnectionError, ssl.SSLError) as exc:
            if isinstance(getattr(exc, "reason", exc), ssl.SSLCertVerificationError):
                raise InstallError("GitHub's security certificate could not be checked. Check this computer's date "
                                   "and time, and ask your network administrator if it still fails.") from exc
            if attempt == 2:
                raise InstallError("GitHub could not be reached. Check your internet connection and try again. "
                                   "Projects you already installed still open offline.") from exc
        progress(-total)
        time.sleep(attempt + 1)


# Verification

def hash_file(path):
    digest, size = hashlib.sha256(), 0
    with Path(path).open("rb") as stream:
        while block := stream.read(1024 * 1024):
            digest.update(block)
            size += len(block)
    return size, digest.hexdigest()


def check_file(path, size, sha256):
    actual_size, actual = hash_file(path)
    if actual_size != size or not hmac.compare_digest(actual, sha256):
        raise InstallError("The download failed its size or SHA-256 check. Nothing was installed. Try again later.")


def verify_manifest(manifest, signature, key, project, channel, tag, system, architecture):
    """Check a schema-1 manifest's signature and identity. Return its package name, size and digest."""
    if len(manifest) > MANIFEST_LIMIT or len(signature) > SIGNATURE_LIMIT:
        raise InstallError("The release manifest is too large.")
    if not DIGEST.fullmatch(key.sha256) or not hmac.compare_digest(
            hashlib.sha256(key.pem).hexdigest(), key.sha256):
        raise InstallError("The built-in release key does not match its reviewed fingerprint.")
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import padding, rsa
        from cryptography.hazmat.primitives.serialization import load_pem_public_key
    except ImportError as exc:
        raise InstallError("Signed packages need the desktop installer. "
                           "The source version cannot check release signatures.") from exc
    try:
        public = load_pem_public_key(key.pem)
        if not isinstance(public, rsa.RSAPublicKey) or public.key_size < 3072:
            raise InstallError("The release key must be RSA with at least 3072 bits.")
        public.verify(signature, manifest, padding.PKCS1v15(), hashes.SHA256())
    except InvalidSignature as exc:
        raise InstallError("The release signature is missing or invalid. Nothing was installed.") from exc
    except ValueError as exc:
        raise InstallError("The release key cannot be read.") from exc
    try:
        data = json.loads(manifest, object_pairs_hook=parse_unique)
    except (UnicodeError, ValueError, UpdateError) as exc:
        raise InstallError("The signed release manifest is not valid.") from exc
    expected = {"schema": 1, "project": project, "channel": channel, "tag": tag,
                "platform": system, "architecture": architecture}
    if (not isinstance(data, dict) or type(data.get("schema")) is not int
            or any(data.get(name) != value for name, value in expected.items())):
        raise InstallError("The signed manifest is for a different project, version or computer. "
                           "Nothing was installed.")
    name, size, sha256 = data.get("name"), data.get("size"), data.get("sha256")
    if (not isinstance(name, str) or not SAFE_NAME.fullmatch(name) or name.endswith((".", " "))
            or type(size) is not int or not 0 < size <= PACKAGE_LIMIT
            or not isinstance(sha256, str) or not DIGEST.fullmatch(sha256)):
        raise InstallError("The signed manifest does not describe a usable package.")
    return name, size, sha256


def select_target(package, system, architecture):
    """Return the exact match for this computer. There is no fallback to another CPU."""
    for name in ("any", f"{system}-{architecture}"):
        target = package.targets.get(name)
        if target:
            if target.min_glibc:
                found = host.glibc_version()
                if found is None or found < target.min_glibc:
                    needed = ".".join(map(str, target.min_glibc))
                    have = ".".join(map(str, found)) if found else "a different C library"
                    raise InstallError(f"This package needs glibc {needed} or newer. This computer has {have}.")
            return name, target
    names = {"windows": "Windows", "macos": "macOS", "linux": "Linux"}
    offered = ", ".join(sorted(f"{names[item.split('-')[0]]} {item.split('-')[1]}" for item in package.targets))
    raise InstallError(f"There is no package for this computer ({host.describe(system, architecture)}). "
                       f"Available: {offered}.")


# Unpacking

def safe_path(name):
    """Return a relative path that is safe on every supported file system."""
    parts = PurePosixPath(name).parts
    if (not name or name.startswith("/") or "\\" in name or any(ord(c) < 32 or c in '<>:"|?*' for c in name)
            or not parts or any(part in (".", "..") or part.endswith((".", " ")) or WINDOWS_RESERVED.fullmatch(part)
                                for part in parts)):
        raise InstallError("The package contains an unsafe file name. Nothing was installed.")
    return "/".join(parts)


def archive_members(archive):
    """Yield (name, size, executable, open_function) for plain files, refusing links and devices."""
    if isinstance(archive, zipfile.ZipFile):
        for item in archive.infolist():
            mode = item.external_attr >> 16
            if item.is_dir():
                continue
            if stat.S_IFMT(mode) not in (0, stat.S_IFREG) or item.flag_bits & 1:
                raise InstallError("The package contains a link or special file. Nothing was installed.")
            yield item.filename, item.file_size, bool(mode & 0o111), lambda item=item: archive.open(item)
    else:
        for item in archive:
            if item.isdir():
                continue
            if not item.isreg():
                raise InstallError("The package contains a link or special file. Nothing was installed.")
            yield item.name, item.size, bool(item.mode & 0o111), lambda item=item: archive.extractfile(item)


def unpack(path, destination):
    try:
        archive = zipfile.ZipFile(path) if zipfile.is_zipfile(path) else tarfile.open(path, "r:*")
        with archive:
            seen, total = set(), 0
            for name, size, executable, open_member in archive_members(archive):
                name = safe_path(name.removeprefix("./"))
                total += size
                if name.casefold() in seen or name == RECEIPT:
                    raise InstallError("The package contains the same file twice. Nothing was installed.")
                seen.add(name.casefold())
                if len(seen) > MEMBER_LIMIT or total > PACKAGE_LIMIT:
                    raise InstallError("The package is too large to unpack.")
                output = destination / name
                output.parent.mkdir(parents=True, exist_ok=True)
                with open_member() as source, output.open("xb") as target:
                    shutil.copyfileobj(source, target, 1024 * 1024)
                if output.stat().st_size != size:
                    raise InstallError("The package is damaged. Nothing was installed.")
                output.chmod(0o755 if executable else 0o644)
    except (zipfile.BadZipFile, tarfile.TarError, EOFError, zipfile.zlib.error) as exc:
        raise InstallError("The package is damaged. Nothing was installed.") from exc


# Installed folders

def tree_files(tree):
    """List files below a folder. A link anywhere in the tree counts as a change."""
    result = {}
    for folder, directories, names in os.walk(tree):
        for name in directories + names:
            path = Path(folder) / name
            if path.is_symlink():
                raise ModifiedError(f"A link was added to the installed copy: {path}")
        for name in names:
            path = Path(folder) / name
            result[path.relative_to(tree).as_posix()] = path
    result.pop(RECEIPT, None)
    return result


def has_entry(entry, files):
    """The entry is one file, or a macOS application folder."""
    return entry in files or any(name.startswith(entry + "/") for name in files)


def read_receipt(tree):
    if tree.is_symlink() or (tree.exists() and not tree.is_dir()):
        raise ModifiedError(f"A different item already exists at {tree}.")
    if not tree.exists():
        return None
    try:
        data = json.loads((tree / RECEIPT).read_text(encoding="utf-8"), object_pairs_hook=parse_unique)
        safe_path(data["entry"])
        if (data["schema"] != 1 or type(data["revision"]) is not int or not isinstance(data["version"], str)
                or data["kind"] not in ("page", "app", "terminal") or not has_entry(data["entry"], data["files"])):
            raise ValueError
        for name, (size, sha256) in data["files"].items():
            if safe_path(name) != name or type(size) is not int or not DIGEST.fullmatch(sha256):
                raise ValueError
        return data
    except (OSError, UnicodeError, KeyError, TypeError, ValueError, AttributeError, UpdateError, InstallError) as exc:
        raise ModifiedError(f"The record of the installed copy is missing or damaged: {tree}") from exc


def check_tree(tree, receipt):
    """Raise if an installed file changed or is missing. Return files that somebody added."""
    present = tree_files(tree)
    for name, (size, sha256) in receipt["files"].items():
        path = present.pop(name, None)
        if path is None or hash_file(path) != (size, sha256):
            raise ModifiedError(f"The installed copy was changed: {tree / name}")
    return sorted(present)


@contextmanager
def exclusive(path, wait=30):
    """Let one installer at a time work on a project. The system frees the lock if a process dies."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as stream:
        deadline = time.monotonic() + wait
        while True:
            try:
                if os.name == "nt":
                    import msvcrt
                    stream.seek(0)
                    msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError as exc:
                if time.monotonic() >= deadline:
                    raise InstallError("Another installer window is working on this project. "
                                       "Wait for it to finish.") from exc
                time.sleep(0.05)
        try:
            yield
        finally:
            if os.name == "nt":
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)


@dataclass
class Store:
    """Installed projects under one per-user folder.

    <root>/<project>/app        the version that opens
    <root>/<project>/previous   the version before it, kept for rollback
    <root>/<project>/retired    exists only while a swap is in progress
    <root>/<project>/saved-*    copies that contained somebody's changes; never deleted here
    """
    root: Path
    system: str
    architecture: str
    fetch: object = download
    keys: object = field(default_factory=lambda: TRUSTED_KEYS)

    def folder(self, package):
        return self.root / package.project

    def status(self, package):
        folder = self.folder(package)
        result = Status()
        try:
            current = read_receipt(folder / "app")
            if current:
                result.installed, result.revision = current["version"], current["revision"]
            previous = read_receipt(folder / "previous")
            if previous:
                result.previous = previous["version"]
        except InstallError as exc:
            result.problem = str(exc)
        return result

    def install(self, package, progress=lambda done, total: None, set_aside=False):
        """Install or update, or open an intact copy without using the network."""
        folder = self.folder(package)
        target_name, target = select_target(package, self.system, self.architecture)
        with exclusive(folder / ".lock"):
            self.recover(folder)
            changed = False
            try:
                current = read_receipt(folder / "app")
                if current:
                    check_tree(folder / "app", current)
                    if current["revision"] == package.revision:
                        self.check_pins(current, target)
            except ModifiedError as exc:
                if not set_aside:
                    raise ModifiedError(f"{exc}\nYour changed copy was left alone.") from exc
                current, changed = None, True
            if current and current["revision"] >= package.revision:
                return self.installed(folder / "app", current)
            staging = folder / f"staging-{secrets.token_hex(6)}"
            try:
                receipt = self.stage(package, target_name, target, staging, progress)
                note = self.activate(folder, staging, changed)
            finally:
                shutil.rmtree(staging, ignore_errors=True)
            return self.installed(folder / "app", receipt, note)

    def open(self, package):
        """Verify and return the installed copy, whatever version it is."""
        folder = self.folder(package)
        with exclusive(folder / ".lock"):
            self.recover(folder)
            receipt = read_receipt(folder / "app")
            if not receipt:
                raise InstallError("This project is not installed yet.")
            check_tree(folder / "app", receipt)
            return self.installed(folder / "app", receipt)

    def rollback(self, package):
        """Swap the installed version with the one before it. Running it twice undoes it."""
        folder = self.folder(package)
        with exclusive(folder / ".lock"):
            self.recover(folder)
            receipt = read_receipt(folder / "previous")
            if not receipt:
                raise InstallError("There is no earlier version to go back to.")
            check_tree(folder / "previous", receipt)
            with self.swapping(folder):
                if (folder / "app").exists():
                    (folder / "app").rename(folder / "retired")
                (folder / "previous").rename(folder / "app")
                if (folder / "retired").exists():
                    (folder / "retired").rename(folder / "previous")
            return self.installed(folder / "app", receipt, f"Went back to {receipt['version']}.")

    def installed(self, tree, receipt, note=""):
        return Installed(receipt["version"], tree / receipt["entry"], receipt["kind"], note)

    @staticmethod
    def check_pins(receipt, target):
        if target.files and not target.archive:
            pinned = {item.path: [item.size, item.sha256] for item in target.files}
            if receipt["files"] != pinned:
                raise ModifiedError("The installed copy does not match its reviewed version.")

    def stage(self, package, target_name, target, staging, progress):
        tree, incoming = staging / "tree", staging / "incoming"
        tree.mkdir(parents=True)
        incoming.mkdir()
        trust = {"mode": "pinned"}
        files = target.files
        if target.signed:
            trust = {"mode": "signed", "key": target.signed.key}
            files = (self.signed_download(package, target, target_name, incoming),)
        elif not files:
            raise InstallError("This package has no reviewed files.")
        total, done = sum(item.size for item in files), 0

        def advance(count):
            nonlocal done
            done += count
            progress(done, total)

        for item in files:
            output = (incoming if target.archive else tree) / safe_path(item.path)
            output.parent.mkdir(parents=True, exist_ok=True)
            self.fetch(item.url, output, item.size, advance)
            check_file(output, item.size, item.sha256)
            if target.archive:
                unpack(output, tree)
        self.check_program(tree, target)
        receipt = {"schema": 1, "project": OWNER + package.project, "version": package.version,
                   "revision": package.revision, "channel": package.channel, "target": target_name,
                   "entry": target.entry, "kind": target.kind, "trust": trust,
                   "files": {name: list(hash_file(path)) for name, path in sorted(tree_files(tree).items())}}
        if not has_entry(target.entry, receipt["files"]):
            raise InstallError("The package does not contain the program it should open.")
        with (tree / RECEIPT).open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(receipt, stream, indent=1)
            stream.flush()
            os.fsync(stream.fileno())
        return receipt

    def signed_download(self, package, target, target_name, incoming):
        signed = target.signed
        key = self.keys.get(signed.key)
        if key is None:
            raise InstallError("This package needs a release key that this installer does not trust yet. "
                               "Nothing was installed.")
        manifest, signature = incoming / "manifest.json", incoming / "manifest.sig"
        self.fetch(signed.manifest_url, manifest, MANIFEST_LIMIT, lambda count: None)
        self.fetch(signed.signature_url, signature, SIGNATURE_LIMIT, lambda count: None)
        system, architecture = target_name.split("-") if "-" in target_name else (target_name, target_name)
        name, size, sha256 = verify_manifest(manifest.read_bytes(), signature.read_bytes(), key,
                                             OWNER + package.project, package.channel, package.version,
                                             system, architecture)
        if signed.package_url.rsplit("/", 1)[-1] != name:
            raise InstallError("The signed manifest names a different package. Nothing was installed.")
        return Download("package-" + name if target.archive else name, signed.package_url, size, sha256)

    def check_program(self, tree, target):
        """Refuse programs for another system or CPU, then apply the system's own signing rules."""
        if target.kind == "page":
            return
        entry = tree / target.entry
        for path in tree_files(tree).values():
            built_for = host.binary_targets(path)
            if built_for is not None and (self.system, self.architecture) not in built_for:
                raise InstallError("The package contains a program for a different system or CPU. "
                                   "Nothing was installed.")
        if entry.is_file() and host.binary_targets(entry) is None:
            raise InstallError("The package's main file is not a program. Nothing was installed.")
        try:
            if self.system in ("windows", "macos"):
                host.verify_publisher(entry, self.system, target.publisher)
            host.mark_downloaded(tree, self.system)
        except host.HostError as exc:
            raise InstallError(str(exc)) from exc

    def activate(self, folder, staging, changed):
        app, previous, retired = folder / "app", folder / "previous", folder / "retired"
        note = ""
        with self.swapping(folder):
            if changed:
                note = f"Your changed copy is in {self.save(app)}."
            elif app.exists():
                if previous.exists():
                    previous.rename(retired)
                app.rename(previous)
            (staging / "tree").rename(app)
        saved = self.discard(retired)
        if saved:
            note = f"An older copy with files you added is in {saved}."
        return note

    @contextmanager
    def swapping(self, folder):
        """Put the working version back if a rename fails, for example because a program is still open."""
        try:
            yield
        except OSError as exc:
            try:
                self.recover(folder)
            except OSError:
                pass  # The next run repeats the same recovery.
            raise InstallError("The installed copy is in use. Close the program and try again.") from exc

    def recover(self, folder):
        """Finish or undo a swap that was cut short. At least one complete version always remains."""
        app, previous, retired = folder / "app", folder / "previous", folder / "retired"
        if not app.exists() and previous.exists():
            previous.rename(app)
        if retired.exists():
            if not previous.exists():
                retired.rename(previous if app.exists() else app)
            else:
                self.discard(retired)
        for leftover in folder.glob("staging-*"):
            shutil.rmtree(leftover, ignore_errors=True)

    def save(self, tree):
        saved = tree.parent / f"saved-{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(3)}"
        tree.rename(saved)
        return saved

    def discard(self, tree):
        """Delete an untouched old version. Keep it under a new name if anything in it was changed."""
        if not tree.exists():
            return None
        try:
            receipt = read_receipt(tree)
            if receipt and not check_tree(tree, receipt):
                # Rename first, so a deletion that is cut short is cleaned up like any other leftover.
                doomed = tree.with_name(f"staging-{secrets.token_hex(6)}")
                tree.rename(doomed)
                shutil.rmtree(doomed, ignore_errors=True)
                return None
        except (InstallError, OSError):
            pass
        return self.save(tree)
