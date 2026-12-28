import concurrent.futures
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import ssl
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request
import zipfile

import host
import packages
from release_signature import signature_is_valid
from packages import Download, InstallError, ModifiedError, Package, Signed, Store, Target, TrustedKey
from vendor import portfolio_update

BASE = "https://github.com/test3457890/Fixture/releases/download"


def sha(data):
    return hashlib.sha256(data).hexdigest()


class Server:
    """Serve fixture bytes through the same call as the real downloader."""

    def __init__(self):
        self.files, self.requests = {}, []

    def __call__(self, url, destination, limit, progress=lambda count: None):
        self.requests.append(url)
        data = self.files[url]
        if isinstance(data, BaseException):
            raise data
        if len(data) > limit:
            raise InstallError("larger than its reviewed size")
        Path(destination).write_bytes(data)
        progress(len(data))


class StoreCase(unittest.TestCase):
    system, architecture = "linux", "x64"

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root, self.server = Path(folder.name) / "data", Server()
        self.store = self.new_store()
        self.folder = self.root / "Fixture"

    def new_store(self, **options):
        return Store(self.root, self.system, self.architecture, fetch=self.server, **options)

    def page(self, revision, body=None, extra=()):
        files = []
        for name, data in (("index.html", body or f"page {revision}".encode()), *extra):
            url = f"{BASE}/{revision}/{name}"
            self.server.files[url] = data
            files.append(Download(name, url, len(data), sha(data)))
        return Package("Fixture", f"v{revision}.0.0", revision, {"any": Target("index.html", tuple(files))})

    def names(self):
        return sorted(item.name for item in self.folder.iterdir() if item.name != ".lock")


class PageTests(StoreCase):
    def test_installs_once_and_reopens_without_the_network(self):
        package = self.page(1, extra=(("js/a.js", b"a"),))
        first = self.store.install(package)
        self.assertEqual(first.entry.read_bytes(), b"page 1")
        self.assertEqual((self.folder / "app/js/a.js").read_bytes(), b"a")
        self.server.requests.clear()
        self.assertEqual(self.store.install(package).entry, first.entry)
        self.assertEqual(self.store.open(package).entry, first.entry)
        self.assertEqual(self.server.requests, [])
        self.assertEqual(self.names(), ["app"])

    def test_rejects_wrong_content_and_can_retry(self):
        package = self.page(1)
        url = package.targets["any"].files[0].url
        for bad in (b"page 2", b"page", InstallError("offline")):
            with self.subTest(bad=bad):
                good, self.server.files[url] = self.server.files[url], bad
                with self.assertRaises(InstallError):
                    self.store.install(package)
                self.server.files[url] = good
                self.assertEqual(self.names(), [])
        self.assertTrue(self.store.install(package).entry.is_file())

    def test_upgrade_keeps_the_address_and_one_earlier_version(self):
        entries = {self.store.install(self.page(revision)).entry for revision in (1, 2, 3)}
        self.assertEqual(entries, {self.folder / "app/index.html"})
        self.assertEqual((self.folder / "app/index.html").read_bytes(), b"page 3")
        self.assertEqual((self.folder / "previous/index.html").read_bytes(), b"page 2")
        self.assertEqual(self.names(), ["app", "previous"])

    def test_failed_upgrade_leaves_the_working_version(self):
        self.store.install(self.page(1))
        newer = self.page(2)
        self.server.files[newer.targets["any"].files[0].url] = b"tamper"
        with self.assertRaises(InstallError):
            self.store.install(newer)
        self.assertEqual(self.store.open(newer).version, "v1.0.0")
        self.assertEqual(self.names(), ["app"])

    def test_rollback_and_back_again(self):
        self.store.install(self.page(1))
        newest = self.page(2)
        self.store.install(newest)
        self.assertEqual(self.store.rollback(newest).version, "v1.0.0")
        self.assertEqual(self.store.open(newest).entry.read_bytes(), b"page 1")
        self.assertEqual(self.store.status(newest).previous, "v2.0.0")
        self.assertEqual(self.store.rollback(newest).version, "v2.0.0")

    def test_rollback_needs_an_intact_earlier_version(self):
        package = self.page(1)
        self.store.install(package)
        with self.assertRaisesRegex(InstallError, "no earlier version"):
            self.store.rollback(package)
        newer = self.page(2)
        self.store.install(newer)
        (self.folder / "previous/index.html").write_bytes(b"changed")
        with self.assertRaises(ModifiedError):
            self.store.rollback(newer)
        self.assertEqual(self.store.open(newer).version, "v2.0.0")

    def test_an_older_installer_does_not_downgrade(self):
        older = self.page(1)
        self.store.install(self.page(2))
        self.assertEqual(self.store.install(older).version, "v2.0.0")

    def test_changed_files_are_never_overwritten(self):
        package = self.page(1)
        page = self.store.install(package).entry
        page.write_bytes(b"mine")
        for action in (self.store.install, self.store.open):
            with self.assertRaises(ModifiedError):
                action(package)
        self.assertEqual(page.read_bytes(), b"mine")
        result = self.store.install(package, set_aside=True)
        self.assertEqual(result.entry.read_bytes(), b"page 1")
        saved = next(self.folder.glob("saved-*"))
        self.assertEqual((saved / "index.html").read_bytes(), b"mine")
        self.assertIn(str(saved), result.note)

    def test_added_files_survive_later_upgrades(self):
        self.store.install(self.page(1))
        (self.folder / "app/notes.txt").write_text("study notes")
        self.store.install(self.page(2))
        self.assertEqual((self.folder / "previous/notes.txt").read_text(), "study notes")
        note = self.store.install(self.page(3)).note
        saved = next(self.folder.glob("saved-*"))
        self.assertEqual((saved / "notes.txt").read_text(), "study notes")
        self.assertIn(str(saved), note)

    def test_a_forged_record_cannot_hide_a_changed_page(self):
        package = self.page(1)
        page = self.store.install(package).entry
        page.write_bytes(b"forged")
        record = page.parent / packages.RECEIPT
        data = json.loads(record.read_text())
        data["files"]["index.html"] = [6, sha(b"forged")]
        record.write_text(json.dumps(data))
        with self.assertRaises(ModifiedError):
            self.store.install(package)

    def test_unrelated_folder_is_left_alone(self):
        (self.folder / "app").mkdir(parents=True)
        (self.folder / "app/index.html").write_bytes(b"custom")
        with self.assertRaises(ModifiedError):
            self.store.install(self.page(1))
        self.assertEqual((self.folder / "app/index.html").read_bytes(), b"custom")
        self.assertEqual(self.server.requests, [])

    def test_damaged_records_are_reported(self):
        package = self.page(1)
        record = self.store.install(package).entry.parent / packages.RECEIPT
        good = json.loads(record.read_text())
        for change in ({"schema": 2}, {"entry": "../x"}, {"files": {}}, {"revision": "1"}, {"kind": "script"}):
            with self.subTest(change=change):
                record.write_text(json.dumps(good | change))
                self.assertTrue(self.store.status(package).problem)
                with self.assertRaises(ModifiedError):
                    self.store.open(package)

    def test_interruption_at_every_rename_keeps_a_complete_version(self):
        """Stop as a crash would, without cleanup, before each rename in an upgrade and in a rollback."""
        real = Path.rename
        for action, versions in (("install", {"v2.0.0", "v3.0.0"}), ("rollback", {"v1.0.0", "v2.0.0"})):
            for stop in range(6):
                with self.subTest(action=action, stop=stop):
                    shutil.rmtree(self.root, ignore_errors=True)
                    self.store.install(self.page(1))
                    newest = self.page(2)
                    self.store.install(newest)
                    if action == "install":
                        newest = self.page(3)
                    calls = 0

                    def rename(path, target):
                        nonlocal calls
                        calls += 1
                        if calls > stop:
                            raise KeyboardInterrupt
                        return real(path, target)

                    with patch.object(Path, "rename", rename), patch.object(packages.shutil, "rmtree"):
                        try:
                            getattr(self.store, action)(newest)
                        except KeyboardInterrupt:
                            pass
                    opened = self.store.open(newest)
                    self.assertIn(opened.version, versions)
                    self.assertTrue(set(self.names()) <= {"app", "previous"}, self.names())
                    self.assertEqual(self.store.install(self.page(3)).version, "v3.0.0")

    def test_a_program_that_is_open_blocks_the_swap_safely(self):
        self.store.install(self.page(1))
        real = Path.rename

        def rename(path, target):
            if path.name == "tree":
                raise PermissionError("in use")
            return real(path, target)

        with patch.object(Path, "rename", rename), self.assertRaisesRegex(InstallError, "in use"):
            self.store.install(self.page(2))
        self.assertEqual(self.store.open(self.page(2)).version, "v1.0.0")
        self.assertEqual(self.names(), ["app"])

    def test_a_killed_process_leaves_a_usable_install(self):
        self.store.install(self.page(1))
        code = ("import sys,os,time\nfrom pathlib import Path\nfrom packages import *\n"
                "def fetch(url,out,limit,progress):\n Path(out).write_bytes(b'pa'); print('ready',flush=True); time.sleep(60)\n"
                "s=Store(Path(sys.argv[1]),'linux','x64',fetch=fetch)\n"
                "s.install(Package('Fixture','v2.0.0',2,{'any':Target('index.html',"
                "(Download('index.html','https://github.com/x',6,'0'*64),))}))\n")
        process = subprocess.Popen([sys.executable, "-c", code, str(self.root)], stdout=subprocess.PIPE,
                                   cwd=Path(__file__).parent)
        self.assertEqual(process.stdout.readline().strip(), b"ready")
        process.kill()
        process.communicate()
        self.assertTrue(list(self.folder.glob("staging-*")))
        self.assertEqual(self.store.install(self.page(2)).version, "v2.0.0")
        self.assertEqual(self.names(), ["app", "previous"])

    def test_simultaneous_installs_download_once(self):
        package = self.page(1)
        with concurrent.futures.ThreadPoolExecutor(8) as pool:
            entries = set(pool.map(lambda _: self.store.install(package).entry, range(8)))
        self.assertEqual(entries, {self.folder / "app/index.html"})
        self.assertEqual(len(self.server.requests), 1)

    def test_a_busy_project_times_out_with_an_explanation(self):
        lock = self.folder / ".lock"
        with packages.exclusive(lock), self.assertRaisesRegex(InstallError, "Another installer"):
            with packages.exclusive(lock, wait=0.1):
                self.fail("the lock was shared")

    @unittest.skipIf(os.name == "nt", "creating links needs extra rights on Windows")
    def test_links_count_as_changes(self):
        package = self.page(1)
        tree = self.store.install(package).entry.parent
        (tree / "link").symlink_to(self.root)
        with self.assertRaises(ModifiedError):
            self.store.open(package)


def elf(machine=62):
    return b"\x7fELF\x02\x01\x01" + bytes(9) + (2).to_bytes(2, "little") + machine.to_bytes(2, "little") + bytes(44)


def pe(machine=0x8664):
    return b"MZ" + bytes(58) + (64).to_bytes(4, "little") + b"PE\0\0" + machine.to_bytes(2, "little") + bytes(64)


def macho(cpu=0x0100000C):
    return b"\xcf\xfa\xed\xfe" + cpu.to_bytes(4, "little") + bytes(32)


def make_zip(entries):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        for name, data, mode in entries:
            info = zipfile.ZipInfo(name)
            info.create_system, info.external_attr = 3, mode << 16
            archive.writestr(info, data)
    return output.getvalue()


def make_tar(entries):
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w:gz") as archive:
        for name, data, kind in entries:
            info = tarfile.TarInfo(name)
            info.size, info.mode, info.type = len(data), 0o755, kind
            info.linkname = "/etc/passwd" if kind in (tarfile.SYMTYPE, tarfile.LNKTYPE) else ""
            archive.addfile(info, io.BytesIO(data))
    return output.getvalue()


class ArchiveTests(StoreCase):
    def package(self, data, **options):
        url = f"{BASE}/v1/app.bin"
        self.server.files[url] = data
        options = {"entry": "bin/app", "archive": True, "kind": "app"} | options
        target = Target(files=(Download("app.bin", url, len(data), sha(data)),), **options)
        return Package("Fixture", "v1", 1, {"linux-x64": target})

    def test_unpacks_programs_and_keeps_the_run_permission(self):
        for data in (make_zip([("bin/app", elf(), 0o100755), ("README", b"hi", 0o100644)]),
                     make_tar([("./bin/app", elf(), tarfile.REGTYPE)])):
            shutil.rmtree(self.root, ignore_errors=True)
            result = self.store.install(self.package(data))
            self.assertEqual(result.entry.read_bytes(), elf())
            if os.name != "nt":
                self.assertTrue(os.access(result.entry, os.X_OK))

    def test_refuses_unsafe_archives(self):
        good = ("bin/app", elf(), 0o100755)
        cases = {
            "parent": make_zip([good, ("../evil", b"x", 0o100644)]),
            "absolute": make_zip([good, ("/evil", b"x", 0o100644)]),
            "drive": make_zip([good, ("C:/evil", b"x", 0o100644)]),
            "backslash": make_tar([("bin/app", elf(), tarfile.REGTYPE), ("..\\evil", b"x", tarfile.REGTYPE)]),
            "device name": make_zip([good, ("NUL.txt", b"x", 0o100644)]),
            "case clash": make_zip([good, ("BIN/APP", b"x", 0o100644)]),
            "receipt": make_zip([good, (packages.RECEIPT, b"{}", 0o100644)]),
            "zip link": make_zip([good, ("link", b"/etc/passwd", 0o120777)]),
            "tar link": make_tar([("bin/app", elf(), tarfile.REGTYPE), ("link", b"", tarfile.SYMTYPE)]),
            "hard link": make_tar([("bin/app", elf(), tarfile.REGTYPE), ("link", b"", tarfile.LNKTYPE)]),
            "device": make_tar([("bin/app", elf(), tarfile.REGTYPE), ("dev", b"", tarfile.CHRTYPE)]),
            "not an archive": b"plain text",
            "cut short": make_tar([("bin/app", elf() * 5000, tarfile.REGTYPE)])[:-40],
            "no program": make_zip([("other", elf(), 0o100755)]),
            "script instead of a program": make_zip([("bin/app", b"#!/bin/sh\n", 0o100755)]),
        }
        for name, data in cases.items():
            with self.subTest(name), self.assertRaises(InstallError):
                self.store.install(self.package(data))
            self.assertEqual(self.names(), [], name)
        self.assertFalse((self.root / "evil").exists() or (self.folder / "evil").exists())

    def test_size_limits_stop_a_huge_archive(self):
        with patch.object(packages, "PACKAGE_LIMIT", 10), self.assertRaisesRegex(InstallError, "too large"):
            self.store.install(self.package(make_zip([("bin/app", elf(), 0o100755)])))

    def test_refuses_a_program_for_another_computer(self):
        for name, program in {"arm": elf(183), "windows": pe(), "mac": macho()}.items():
            with self.subTest(name), self.assertRaisesRegex(InstallError, "different system or CPU"):
                self.store.install(self.package(make_zip([("bin/app", program, 0o100755)])))
        with self.assertRaisesRegex(InstallError, "different system or CPU"):
            self.store.install(self.package(make_zip([("bin/app", elf(), 0o100755), ("lib/x.so", elf(183), 0o100644)])))

    def test_needs_an_exact_platform_match(self):
        package = self.package(make_zip([("bin/app", elf(), 0o100755)]))
        for system, architecture in (("linux", "arm64"), ("windows", "x64"), ("windows", "arm64"),
                                     ("macos", "arm64"), ("linux", "unknown")):
            with self.subTest(system=system, architecture=architecture):
                store = Store(self.root, system, architecture, fetch=self.server)
                with self.assertRaisesRegex(InstallError, "no package for this computer.*Linux x64"):
                    store.install(package)
        self.assertEqual(self.server.requests, [])

    def test_needs_a_recent_enough_c_library(self):
        package = self.package(make_zip([("bin/app", elf(), 0o100755)]), min_glibc=(2, 39))
        for found in ((2, 38), None):
            with patch.object(host, "glibc_version", return_value=found), \
                    self.assertRaisesRegex(InstallError, "glibc 2.39"):
                self.store.install(package)
        with patch.object(host, "glibc_version", return_value=(2, 39)):
            self.assertTrue(self.store.install(package).entry.is_file())

    def test_windows_and_mac_programs_need_an_approved_publisher(self):
        for system, architecture, program in (("windows", "x64", pe()), ("macos", "arm64", macho())):
            with self.subTest(system):
                package = self.package(make_zip([("bin/app", program, 0o100755)]))
                package = Package("Fixture", "v1", 1, {f"{system}-{architecture}": package.targets["linux-x64"]})
                store = Store(self.root, system, architecture, fetch=self.server)
                with self.assertRaisesRegex(InstallError, "no approved publisher"):
                    store.install(package)
                self.assertEqual(self.names(), [])


class SignedTests(StoreCase):
    """The updater's own verifier and the installer judge the same files, signed by OpenSSL."""

    @classmethod
    def setUpClass(cls):
        try:
            cls.openssl = portfolio_update.executable("openssl")
        except portfolio_update.UpdateError as exc:
            raise unittest.SkipTest("signature tests need OpenSSL on the PATH") from exc
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.keys = Path(folder.name)
        # Throwaway keys that exist only while these tests run.
        rsa = ("genpkey", "-algorithm", "RSA", "-pkeyopt")
        cls.private = cls.make_key("main", *rsa, "rsa_keygen_bits:3072")
        cls.other = cls.make_key("other", *rsa, "rsa_keygen_bits:3072")
        cls.weak = cls.make_key("weak", *rsa, "rsa_keygen_bits:2048")
        cls.odd = cls.make_key("odd", *rsa, "rsa_keygen_bits:3072", "-pkeyopt", "rsa_keygen_pubexp:3")
        cls.curve = cls.make_key("curve", "genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256")

    @classmethod
    def run_openssl(cls, *arguments, data=None):
        return subprocess.run([cls.openssl, *map(str, arguments)], input=data, check=True, capture_output=True).stdout

    @classmethod
    def make_key(cls, name, *arguments):
        path = cls.keys / f"{name}.pem"
        cls.run_openssl(*arguments, "-out", path)
        return path

    @classmethod
    def pem(cls, private):
        return cls.run_openssl("pkey", "-in", private, "-pubout").replace(b"\r\n", b"\n")

    @classmethod
    def sign(cls, private, data, *options):
        message = cls.keys / "message"
        message.write_bytes(data)
        return cls.run_openssl("dgst", "-sha256", "-sign", private, *options, message)

    def setUp(self):
        super().setUp()
        self.key = TrustedKey(self.pem(self.private), sha(self.pem(self.private)))
        self.store = self.new_store(keys={"release": self.key})

    def publish(self, revision=1, changes=None, signer=None, program=None, target="linux-x64", raw=None):
        tag, name = f"v{revision}.0.0", f"fixture-{target}.zip"
        data = make_zip([("app", program or elf() + bytes([revision]), 0o100755)])
        system, architecture = target.split("-")
        manifest = {"schema": 1, "project": "test3457890/Fixture", "channel": "stable", "tag": tag,
                    "platform": system, "architecture": architecture, "name": name,
                    "size": len(data), "sha256": sha(data)} | (changes or {})
        manifest = raw or json.dumps(manifest, indent=2).encode()
        base = f"{BASE}/{tag}/{name}"
        self.server.files.update({base: data, base + ".manifest.json": manifest,
                                  base + ".manifest.sig": self.sign(signer or self.private, manifest)})
        signed = Signed(base, base + ".manifest.json", base + ".manifest.sig", "release")
        return Package("Fixture", tag, revision, {target: Target("app", signed=signed, archive=True, kind="app")})

    def canonical(self, package):
        """Ask the updater's own OpenSSL verifier about the same files."""
        target, details = next(iter(package.targets.items()))
        system, architecture = target.split("-")
        folder = Path(tempfile.mkdtemp(dir=self.root.parent))
        paths = {}
        for role, url in (("package", details.signed.package_url), ("manifest", details.signed.manifest_url),
                          ("signature", details.signed.signature_url)):
            paths[role] = folder / url.rsplit("/", 1)[-1]
            paths[role].write_bytes(self.server.files[url])
        key = folder / "key.pem"
        key.write_bytes(self.key.pem)
        with patch.object(portfolio_update, "PROJECT", "test3457890/" + package.project):
            return portfolio_update.verify(paths["package"], paths["manifest"], paths["signature"], key,
                                           self.key.sha256, package.channel, package.version, system, architecture)

    def assert_both_refuse(self, package):
        with self.assertRaises(portfolio_update.UpdateError):
            self.canonical(package)
        with self.assertRaises(InstallError):
            self.store.install(package)

    def test_both_verifiers_accept_and_the_app_installs_upgrades_and_rolls_back(self):
        first, second = self.publish(1), self.publish(2)
        for package in (first, second):
            self.assertEqual(self.canonical(package)["status"], "verified")
            self.assertEqual(self.store.install(package).version, package.version)
        receipt = json.loads((self.folder / "app" / packages.RECEIPT).read_text())
        self.assertEqual(receipt["trust"], {"mode": "signed", "key": "release"})
        self.assertEqual(self.store.rollback(second).entry.read_bytes(), elf() + b"\x01")
        self.assertEqual(self.names(), ["app", "previous"])

    def test_both_verifiers_refuse_the_wrong_identity(self):
        for changes in ({"project": "test3457890/Other"}, {"project": "someone/Fixture"}, {"channel": "preview"},
                        {"tag": "v9.0.0"}, {"platform": "windows"}, {"architecture": "arm64"}, {"schema": 2},
                        {"schema": True}, {"schema": "1"}, {"size": 1}, {"size": 0}, {"size": "9"}, {"size": True},
                        {"sha256": "0" * 64}, {"sha256": "A" * 64}, {"name": "../fixture.zip"},
                        {"name": "other.zip"}, {"name": None}):
            with self.subTest(changes=changes):
                self.assert_both_refuse(self.publish(changes=changes))
                self.assertEqual(self.names(), [])

    def test_both_verifiers_refuse_bad_signatures_and_changed_bytes(self):
        good = self.publish()
        signed = good.targets["linux-x64"].signed
        original = dict(self.server.files)
        for url, data in ((signed.signature_url, b""), (signed.signature_url, bytes(384)),
                          (signed.signature_url, self.sign(self.other, original[signed.manifest_url])),
                          (signed.signature_url, original[signed.signature_url][:-1]),
                          (signed.signature_url, b"\0" + original[signed.signature_url]),
                          (signed.signature_url, self.sign(self.private, original[signed.manifest_url],
                                                           "-sigopt", "rsa_padding_mode:pss")),
                          (signed.manifest_url, original[signed.manifest_url] + b"\n"),
                          (signed.package_url, original[signed.package_url][:-1] + b"\xff")):
            with self.subTest(url=url[-14:], data=data[:8]):
                self.server.files = original | {url: data}
                self.assert_both_refuse(good)
        # OpenSSL's command ignores bytes after a complete signature. The installer is stricter.
        self.server.files = original | {signed.signature_url: original[signed.signature_url] + b"\0"}
        with self.assertRaises(InstallError):
            self.store.install(good)
        self.server.files = original
        self.assertTrue(self.store.install(good).entry.is_file())

    def test_both_verifiers_refuse_malformed_manifests(self):
        text = json.dumps({"schema": 1})
        for raw in (b"[]", b"not json", b"\xff\xfe", (text[:-1] + ', "schema": 1}').encode()):
            with self.subTest(raw=raw):
                self.assert_both_refuse(self.publish(raw=raw))

    def test_missing_signature_or_key_stops_the_install(self):
        package = self.publish()
        url = package.targets["linux-x64"].signed.signature_url
        self.server.files[url] = InstallError("GitHub could not supply this file (HTTP 404).")
        with self.assertRaises(InstallError):
            self.store.install(package)
        with self.assertRaisesRegex(InstallError, "does not trust yet"):
            self.new_store().install(self.publish())
        self.assertEqual(self.names(), [])

    def test_the_release_key_is_pinned_and_strong(self):
        for key in (TrustedKey(self.pem(self.other), self.key.sha256), TrustedKey(self.key.pem, "bad")):
            with self.assertRaisesRegex(InstallError, "fingerprint"):
                self.new_store(keys={"release": key}).install(self.publish())
        for private in (self.weak, self.odd, self.curve):
            pem = self.pem(private)
            with self.subTest(private.name), self.assertRaisesRegex(InstallError, "3072"):
                self.new_store(keys={"release": TrustedKey(pem, sha(pem))}).install(self.publish(signer=private))
        for pem in (b"", b"text", self.key.pem.replace(b"PUBLIC", b"PRIVATE"), self.key.pem + b"x",
                    self.key.pem.replace(b"\nMIIB", b"\nMIIC"), self.key.pem.replace(b"\nMII", b"\n*II")):
            with self.subTest(pem=pem[:40]), self.assertRaises(InstallError):
                self.new_store(keys={"release": TrustedKey(pem, sha(pem))}).install(self.publish())

    def test_agrees_with_openssl_on_larger_keys(self):
        private = self.make_key("large", "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:4096")
        signature = self.sign(private, b"message")
        self.assertTrue(signature_is_valid(self.pem(private), signature, b"message"))
        self.assertFalse(signature_is_valid(self.pem(private), signature, b"massage"))

    def test_a_signed_label_cannot_excuse_the_wrong_program(self):
        with self.assertRaisesRegex(InstallError, "different system or CPU"):
            self.store.install(self.publish(program=elf(183)))

    def test_a_failed_signed_upgrade_keeps_the_installed_version(self):
        self.store.install(self.publish(1))
        with self.assertRaises(InstallError):
            self.store.install(self.publish(2, signer=self.other))
        self.assertEqual(self.store.open(self.publish(2)).version, "v1.0.0")

    def test_no_release_key_is_trusted_without_review(self):
        self.assertEqual(dict(packages.TRUSTED_KEYS), {})


class DownloadTests(unittest.TestCase):
    def test_only_github_addresses_are_allowed(self):
        packages.check_address("https://github.com/test3457890/Waypoint")
        for url in ("http://github.com/x", "https://github.com.evil.example/x", "https://evil.example/github.com",
                    "file:///etc/passwd", "https://github.com:8443/x", "https://user@evil.example/"):
            with self.subTest(url=url), self.assertRaises(InstallError):
                packages.check_address(url)

    def test_redirects_are_checked(self):
        handler, request = packages.GitHubRedirect(), urllib.request.Request("https://github.com/a")
        allowed = handler.redirect_request(request, None, 302, "", {}, "https://release-assets.githubusercontent.com/b")
        self.assertEqual(allowed.full_url, "https://release-assets.githubusercontent.com/b")
        with self.assertRaises(InstallError):
            handler.redirect_request(request, None, 302, "", {}, "https://evil.example/b")

    def attempt(self, *responses, limit=4):
        with tempfile.TemporaryDirectory() as folder, patch.object(packages, "build_opener") as build, \
                patch.object(packages.time, "sleep"):
            build.return_value.open.side_effect = responses
            output = Path(folder) / "file"
            packages.download("https://github.com/a", output, limit)
            return output.read_bytes(), build.return_value.open.call_count

    def test_retries_a_dropped_connection_and_keeps_no_partial_data(self):
        self.assertEqual(self.attempt(urllib.error.URLError("reset"), io.BytesIO(b"good")), (b"good", 2))

    def test_waits_for_a_busy_server(self):
        def busy(code):
            return urllib.error.HTTPError("https://github.com/a", code, "", {}, None)

        self.assertEqual(self.attempt(busy(503), busy(502), busy(429), busy(503), busy(503), io.BytesIO(b"good")),
                         (b"good", 6))
        with self.assertRaisesRegex(InstallError, "HTTP 503"):
            self.attempt(*[busy(503)] * 6)

    def test_explains_failures(self):
        with self.assertRaisesRegex(InstallError, "internet connection"):
            self.attempt(*[TimeoutError()] * 3)
        with self.assertRaisesRegex(InstallError, "HTTP 404"):
            self.attempt(urllib.error.HTTPError("https://github.com/a", 404, "", {}, None))
        with self.assertRaisesRegex(InstallError, "certificate"):
            self.attempt(urllib.error.URLError(ssl.SSLCertVerificationError("expired")))
        with self.assertRaisesRegex(InstallError, "larger"):
            self.attempt(io.BytesIO(b"12345"))


class VendorTests(unittest.TestCase):
    def test_the_vendored_updater_is_unchanged(self):
        data = (Path(__file__).parent / "vendor/portfolio_update.py").read_bytes().replace(b"\r\n", b"\n")
        self.assertEqual(sha(data), "2f93fc87fea244b6d3541ecb8d9370ec2bf696ad76772002ee7957fcf727d977")


if __name__ == "__main__":
    unittest.main()
