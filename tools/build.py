"""Build the desktop installer for the computer this runs on.

    python tools/build.py app        build dist/ with PyInstaller
    python tools/build.py package    wrap dist/ as release/Portfolio-Install-<version>-<target>.<type>

The steps are separate so a release can sign the program between them. This script never publishes.
"""

import argparse
import hashlib
from importlib import metadata
import os
from pathlib import Path
import shutil
import subprocess
import sys
import sysconfig

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import host
from installer import VERSION

DIST, RELEASE = ROOT / "dist", ROOT / "release"
BUNDLED = ("cryptography", "cffi", "pycparser", "truststore", "pyinstaller")


def notices():
    """Collect the licences of everything that ends up inside the package."""
    parts = []
    python = [Path(sys.base_prefix) / "LICENSE.txt", Path(sysconfig.get_path("stdlib")) / "LICENSE.txt"]
    for path in python:
        if path.is_file():
            parts.append(("Python, including OpenSSL and Tcl/Tk notices", path.read_text(encoding="utf-8", errors="replace")))
            break
    for name in BUNDLED:
        try:
            package = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            continue
        for item in package.files or ():
            if ".dist-info" in str(item) and any(word in item.name.upper() for word in ("LICEN", "COPYING", "NOTICE")):
                parts.append((f"{name} {package.version}: {item.name}",
                              Path(item.locate()).read_text(encoding="utf-8", errors="replace")))
    return "\n\n".join(f"{'=' * 78}\n{title}\n{'=' * 78}\n{text.strip()}" for title, text in parts) + "\n"


def app():
    shutil.rmtree(DIST, ignore_errors=True)
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--distpath", str(DIST),
                    "--workpath", str(ROOT / "build"), str(ROOT / "packaging" / "installer.spec")], check=True)


def package(target):
    RELEASE.mkdir(exist_ok=True)
    name = f"Portfolio-Install-{VERSION}-{target}"
    text = notices()
    folder = DIST / "Portfolio-Install"
    if target.startswith("windows"):
        (folder / "THIRD-PARTY-NOTICES.txt").write_text(text, encoding="utf-8")
        programs = [Path(os.environ.get(key, "")) / "Inno Setup 6" / "ISCC.exe"
                    for key in ("ProgramFiles(x86)", "ProgramFiles")]
        compiler = next((str(path) for path in programs if path.is_file()), None) or shutil.which("iscc")
        if not compiler:
            raise SystemExit("Inno Setup 6 is required to build the Windows setup program.")
        command = [compiler, "/Qp", f"/DAppVersion={VERSION}", f"/DSource={folder}", f"/DOutput={RELEASE}",
                   f"/DName={name}", f"/DArch={target.split('-')[1]}"]
        if os.environ.get("SIGNED_UNINSTALLER_DIR"):
            command.append(f"/DSignedUninstallerDir={os.environ['SIGNED_UNINSTALLER_DIR']}")
        subprocess.run([*command, str(ROOT / "packaging" / "windows.iss")], check=True)
        output = RELEASE / f"{name}.exe"
    elif target.startswith("macos"):
        staging = ROOT / "build" / "dmg"
        shutil.rmtree(staging, ignore_errors=True)
        staging.mkdir(parents=True)
        # ditto keeps the signature and any stapled ticket.
        subprocess.run(["ditto", str(DIST / "Portfolio-Install.app"), str(staging / "Portfolio Install.app")], check=True)
        (staging / "Third-party notices.txt").write_text(text, encoding="utf-8")
        (staging / "Applications").symlink_to("/Applications")
        output = RELEASE / f"{name}.dmg"
        subprocess.run(["hdiutil", "create", "-volname", "Portfolio Install", "-srcfolder", str(staging), "-ov",
                        "-format", "UDZO", str(output)], check=True)
    else:
        (folder / "THIRD-PARTY-NOTICES.txt").write_text(text, encoding="utf-8")
        output = RELEASE / f"{name}.tar.gz"
        subprocess.run(["tar", "--owner=0", "--group=0", "-C", str(DIST), "-czf", str(output), folder.name], check=True)
    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    (RELEASE / f"{output.name}.sha256").write_text(f"{digest}  {output.name}\n", encoding="utf-8", newline="\n")
    print(output, digest)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("step", choices=("app", "package"))
    step = parser.parse_args().step
    system, architecture = host.detect_platform()
    if system == "unsupported" or architecture == "unknown":
        raise SystemExit("This computer is not a release target.")
    app() if step == "app" else package(f"{system}-{architecture}")


if __name__ == "__main__":
    main()
