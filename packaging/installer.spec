# PyInstaller build for every platform. Run it through tools/build.py.
import os
from pathlib import Path
import sys

ROOT = Path(SPECPATH).parent
sys.path.insert(0, str(ROOT))
from installer import VERSION

NAME, windows, mac = "Portfolio-Install", sys.platform == "win32", sys.platform == "darwin"
identity = os.environ.get("MACOS_SIGN_IDENTITY") or None
entitlements = os.environ.get("MACOS_ENTITLEMENTS") or None
version_info = None
if windows:
    from PyInstaller.utils.win32.versioninfo import (
        FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo)
    numbers = (*map(int, VERSION.split(".")), 0)
    version_info = VSVersionInfo(ffi=FixedFileInfo(filevers=numbers, prodvers=numbers), kids=[
        StringFileInfo([StringTable("040904B0", [
            StringStruct("FileDescription", "Portfolio Install"), StringStruct("ProductName", "Portfolio Install"),
            StringStruct("FileVersion", VERSION), StringStruct("ProductVersion", VERSION),
            StringStruct("OriginalFilename", NAME + ".exe")])]),
        VarFileInfo([VarStruct("Translation", [0x409, 1200])])])

analysis = Analysis([str(ROOT / "installer.py")], pathex=[str(ROOT)], excludes=["unittest", "pydoc"])
exe = EXE(PYZ(analysis.pure), analysis.scripts, [], exclude_binaries=True, name=NAME, upx=False,
          console=not (windows or mac), version=version_info,
          codesign_identity=identity, entitlements_file=entitlements)
folder = COLLECT(exe, analysis.binaries, analysis.datas, name=NAME, upx=False)
if mac:
    BUNDLE(folder, name=NAME + ".app", bundle_identifier="io.github.test3457890.portfolio-install", version=VERSION,
           codesign_identity=identity, entitlements_file=entitlements,
           info_plist={"CFBundleDisplayName": "Portfolio Install", "NSHighResolutionCapable": True,
                       "LSMinimumSystemVersion": "11.0"})
