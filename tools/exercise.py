"""Run the packaged program's self-test on a real desktop and keep screenshots as evidence.

    python tools/exercise.py <program> <output folder> [--open-for-real]
"""

import json
from pathlib import Path
import subprocess
import sys
import time

WINDOWS_SHOT = (
    "Add-Type -AssemblyName System.Windows.Forms,System.Drawing;"
    "$b=[System.Windows.Forms.SystemInformation]::VirtualScreen;"
    "$i=New-Object System.Drawing.Bitmap $b.Width,$b.Height;"
    "[System.Drawing.Graphics]::FromImage($i).CopyFromScreen($b.Location,[System.Drawing.Point]::Empty,$b.Size);"
    "$i.Save('{}')"
)


def screenshot(path):
    command = {"win32": ["powershell", "-NoProfile", "-Command", WINDOWS_SHOT.format(path)],
               "darwin": ["screencapture", "-x", str(path)]}.get(sys.platform, ["import", "-window", "root", str(path)])
    try:
        subprocess.run(command, check=False, timeout=30, capture_output=True)
    except (OSError, subprocess.SubprocessError) as exc:
        print("No screenshot:", exc)


def main():
    program, output = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    output.mkdir(parents=True, exist_ok=True)
    report = output / "self-test.json"
    process = subprocess.Popen([str(program), "--self-test", str(report), *sys.argv[3:]])
    deadline, number = time.monotonic() + 420, 0
    while process.poll() is None:
        if time.monotonic() > deadline:
            process.kill()
            raise SystemExit("The self-test did not finish.")
        time.sleep(4)
        number += 1
        screenshot(output / f"screen-{number:02}.png")
    result = json.loads(report.read_text(encoding="utf-8"))
    for check in result["checks"]:
        print("PASS" if check["passed"] else "FAIL", check["name"], "-", check["detail"])
    print({key: result[key] for key in ("platform", "system", "architecture", "frozen")})
    if process.returncode or not result["passed"] or not result["frozen"]:
        raise SystemExit(result.get("error", "The self-test failed."))


if __name__ == "__main__":
    main()
