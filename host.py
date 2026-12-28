"""Facts about this computer, and the operating-system calls the installer needs."""

import ctypes
import os
from pathlib import Path
import platform
import shutil
import struct
import subprocess
import sys
import time
import webbrowser

SYSTEMS = {"Windows": "windows", "Darwin": "macos", "Linux": "linux"}
ARCHITECTURES = {"x86_64": "x64", "amd64": "x64", "arm64": "arm64", "aarch64": "arm64"}
SYSTEM_NAMES = {"windows": "Windows", "macos": "macOS", "linux": "Linux"}
ARCHITECTURE_NAMES = {"x64": "Intel/AMD 64-bit (x64)", "arm64": "ARM64"}
WINDOWS_MACHINES = {0x8664: "x64", 0xAA64: "arm64"}


class HostError(Exception):
    """A problem with this computer that can be explained in the installer window."""


def native_windows_machine():
    """Return the real CPU, even when an x64 build runs under emulation on ARM64."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    process, native = ctypes.c_ushort(), ctypes.c_ushort()
    kernel.GetCurrentProcess.restype = ctypes.c_void_p
    kernel.IsWow64Process2.argtypes = (ctypes.c_void_p, ctypes.POINTER(ctypes.c_ushort),
                                       ctypes.POINTER(ctypes.c_ushort))
    if not kernel.IsWow64Process2(kernel.GetCurrentProcess(), ctypes.byref(process), ctypes.byref(native)):
        raise OSError("IsWow64Process2 failed")
    return WINDOWS_MACHINES.get(native.value, "unknown")


def translated_mac():
    """True on Apple silicon, including when an Intel build runs under Rosetta."""
    result = subprocess.run(["/usr/sbin/sysctl", "-n", "hw.optional.arm64"], check=False,
                            capture_output=True, text=True, timeout=5)
    return result.stdout.strip() == "1"


def detect_platform():
    system = SYSTEMS.get(platform.system(), "unsupported")
    architecture = ARCHITECTURES.get(platform.machine().lower(), "unknown")
    try:
        if system == "windows":
            architecture = native_windows_machine()
        elif system == "macos" and translated_mac():
            architecture = "arm64"
    except (AttributeError, OSError, subprocess.SubprocessError):
        pass  # Older systems lack these calls. Keep the CPU that Python reported.
    if system == "linux" and struct.calcsize("P") != 8:
        architecture = "unknown"
    return system, architecture


def describe(system, architecture):
    if system not in SYSTEM_NAMES or architecture not in ARCHITECTURE_NAMES:
        return f"{platform.system() or 'Unknown system'} · {platform.machine() or 'unknown CPU'}"
    if system == "macos":
        return "macOS · " + ("Apple silicon" if architecture == "arm64" else "Intel")
    return f"{SYSTEM_NAMES[system]} · {ARCHITECTURE_NAMES[architecture]}"


def glibc_version():
    """Return (major, minor), or None on musl and other C libraries."""
    try:
        name, _, version = os.confstr("CS_GNU_LIBC_VERSION").partition(" ")
        return tuple(int(part) for part in version.split(".")[:2]) if name == "glibc" else None
    except (AttributeError, OSError, TypeError, ValueError):
        return None


def data_home(system):
    home = Path.home()
    if system == "windows":
        location = Path(os.environ.get("LOCALAPPDATA", ""))
        base = location if location.is_absolute() else home / "AppData" / "Local"
        return base / "Portfolio Install"
    if system == "macos":
        return home / "Library" / "Application Support" / "Portfolio Install"
    if system == "linux":
        location = Path(os.environ.get("XDG_DATA_HOME", ""))
        base = location if location.is_absolute() else home / ".local" / "share"
        return base / "portfolio-install"
    raise HostError("This operating system is outside the installer targets.")


def binary_targets(path):
    """Read a PE, ELF or Mach-O header. Return {(system, architecture)}, or None for other files."""
    with Path(path).open("rb") as stream:
        head = stream.read(4096)
        if head[:2] == b"MZ" and len(head) >= 64:
            stream.seek(struct.unpack_from("<I", head, 60)[0])
            header = stream.read(6)
            if header[:4] != b"PE\0\0":
                return {("windows", "unknown")}
            return {("windows", WINDOWS_MACHINES.get(struct.unpack_from("<H", header, 4)[0], "unknown"))}
    if head[:4] == b"\x7fELF" and len(head) >= 20:
        machine = struct.unpack_from("<H" if head[5] == 1 else ">H", head, 18)[0]
        return {("linux", {62: "x64", 183: "arm64"}.get(machine, "unknown"))}
    cpus = {0x01000007: "x64", 0x0100000C: "arm64"}
    if head[:4] == b"\xcf\xfa\xed\xfe":
        return {("macos", cpus.get(struct.unpack_from("<I", head, 4)[0], "unknown"))}
    # Fat Mach-O and Java class files share this magic number. Class files report 45 or more here.
    if head[:4] == b"\xca\xfe\xba\xbe" and 0 < struct.unpack_from(">I", head, 4)[0] < 20:
        count = struct.unpack_from(">I", head, 4)[0]
        return {("macos", cpus.get(struct.unpack_from(">I", head, 8 + 20 * index)[0], "unknown"))
                for index in range(count)}
    return None


def ask_system(command, **options):
    """Run one of the system's own security tools. No answer counts as a refusal."""
    try:
        return subprocess.run(command, check=False, capture_output=True, **options)
    except (OSError, subprocess.SubprocessError) as exc:
        raise HostError("The system could not finish its security check. Nothing was installed. Try again.") from exc


def reason(result):
    lines = result.stderr.decode("utf-8", "replace").strip().splitlines()
    return "\n" + lines[-1][:200] if lines else ""


def mark_downloaded(tree, system):
    """Keep SmartScreen, Smart App Control and Gatekeeper in charge of downloaded programs."""
    if system == "windows":
        for path in Path(tree).rglob("*"):
            if path.is_file():
                with open(f"{path}:Zone.Identifier", "w", encoding="ascii") as stream:
                    stream.write("[ZoneTransfer]\r\nZoneId=3\r\nHostUrl=https://github.com/\r\n")
    elif system == "macos":
        value = f"0081;{int(time.time()):x};Portfolio Install;"
        result = ask_system(["/usr/bin/xattr", "-r", "-w", "com.apple.quarantine", value, str(tree)], timeout=60)
        if result.returncode:
            raise HostError("macOS could not mark the files as downloaded. Nothing was installed." + reason(result))


AUTHENTICODE = (
    "$ErrorActionPreference='Stop';"
    "$s=Get-AuthenticodeSignature -LiteralPath $env:PORTFOLIO_FILE;"
    "if($s.Status -ne 'Valid'){exit 3};"
    "if($s.SignerCertificate.Subject -cne $env:PORTFOLIO_PUBLISHER){exit 4};"
    "if($null -eq $s.TimeStamperCertificate){exit 5}"
)


def verify_publisher(path, system, publisher):
    """Check Authenticode or Developer ID plus notarization against the reviewed publisher."""
    if not publisher:
        raise HostError("This package has no approved publisher, so it cannot be installed automatically.")
    if system == "windows":
        folder = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
        environment = {key: value for key, value in os.environ.items() if key.upper() != "PSMODULEPATH"}
        environment.update(PORTFOLIO_FILE=str(path), PORTFOLIO_PUBLISHER=publisher)
        command = [str(folder / "WindowsPowerShell" / "v1.0" / "powershell.exe"),
                   "-NoProfile", "-NonInteractive", "-Command", AUTHENTICODE]
        result = ask_system(command, timeout=120, env=environment,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    elif system == "macos":
        if not publisher.isalnum():
            raise HostError("The approved macOS team identifier is invalid.")
        requirement = (f'=anchor apple generic and certificate leaf[subject.OU] = "{publisher}" and notarized')
        # First every part must be intact. Then the app itself, whose signature seals its parts, must come from
        # the publisher. Apps may carry helpers with other signatures, so the requirement is not for each part.
        # A large app can take minutes to check on an older Mac.
        check = ["/usr/bin/codesign", "--verify", "--strict"]
        result = ask_system([*check, "--deep", str(path)], timeout=600)
        if not result.returncode:
            result = ask_system([*check, "-R", requirement, str(path)], timeout=600)
    else:
        return
    if result.returncode:
        raise HostError("The program is not signed by its approved publisher. Nothing was installed."
                        + reason(result))


def clean_environment():
    """Return the user's library path instead of the one PyInstaller sets for this program."""
    environment = dict(os.environ)
    for name in ("LD_LIBRARY_PATH", "LIBPATH"):
        original = environment.pop(name + "_ORIG", None)
        if original is not None:
            environment[name] = original
        elif hasattr(sys, "_MEIPASS"):
            environment.pop(name, None)
    return environment


def open_page(target, system):
    """Open a web address or a local page in the default browser. Return False if nothing opened."""
    address = target.as_uri() if isinstance(target, Path) else target
    try:
        if system == "windows":
            os.startfile(str(target))
            return True
        if system == "macos":
            return subprocess.run(["/usr/bin/open", str(target)], check=False, timeout=30).returncode == 0
        before, cleaned = dict(os.environ), clean_environment()
        os.environ.clear()
        os.environ.update(cleaned)
        try:
            return webbrowser.open(address)
        finally:
            os.environ.clear()
            os.environ.update(before)
    except (OSError, webbrowser.Error, subprocess.SubprocessError):
        return False


TERMINALS = (("x-terminal-emulator", "-e"), ("gnome-terminal", "--"), ("konsole", "-e"),
             ("xfce4-terminal", "-x"), ("xterm", "-e"))


def open_program(path, system, terminal=False):
    """Start an installed program through the operating system, so its consent prompts still appear."""
    try:
        if system == "windows":
            os.startfile(str(path), cwd=str(path.parent))
            return True
        if system == "macos":
            return subprocess.run(["/usr/bin/open", str(path)], check=False, timeout=30).returncode == 0
        command = [str(path)]
        if terminal:
            found = next(((shutil.which(name), flag) for name, flag in TERMINALS if shutil.which(name)), None)
            if not found:
                return False
            command = [*found, str(path)]
        subprocess.Popen(command, cwd=path.parent, env=clean_environment(), start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except (OSError, subprocess.SubprocessError):
        return False
