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

WINDOWS_TITLES = (
    "Get-Process | Where-Object { $_.MainWindowTitle -or $_.ProcessName -match 'msedge$|chrome|firefox|iexplore|OpenWith' }"
    " | ForEach-Object { $_.ProcessName + ': ' + $_.MainWindowTitle }"
)


def screenshot(path):
    command = {"win32": ["powershell", "-NoProfile", "-Command", WINDOWS_SHOT.format(path)],
               "darwin": ["screencapture", "-x", str(path)]}.get(sys.platform, ["import", "-window", "root", str(path)])
    try:
        subprocess.run(command, check=False, timeout=30, capture_output=True)
    except (OSError, subprocess.SubprocessError) as exc:
        print("No screenshot:", exc)


def window_titles():
    """List window titles, to confirm that a real browser loaded the page."""
    command = {
        "win32": ["powershell", "-NoProfile", "-Command", WINDOWS_TITLES],
        "darwin": ["osascript", "-e", 'tell application "Safari" to get name of every document'],
    }.get(sys.platform, ["xdotool", "search", "--name", "Waypoint", "getwindowname", "%@"])
    try:
        result = subprocess.run(command, check=False, timeout=30, capture_output=True, text=True, errors="replace")
        return {line.strip() for line in result.stdout.splitlines() if line.strip()}
    except (OSError, subprocess.SubprocessError):
        return set()


def main():
    program, output = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    output.mkdir(parents=True, exist_ok=True)
    report = output / "self-test.json"
    process = subprocess.Popen([str(program), "--self-test", str(report), *sys.argv[3:]])
    deadline, number, titles = time.monotonic() + 420, 0, set()
    while process.poll() is None:
        if time.monotonic() > deadline:
            process.kill()
            raise SystemExit("The self-test did not finish.")
        time.sleep(4)
        number += 1
        screenshot(output / f"screen-{number:02}.png")
        if "--open-for-real" in sys.argv:
            titles |= window_titles()
    result = json.loads(report.read_text(encoding="utf-8"))
    for check in result["checks"]:
        print("PASS" if check["passed"] else "FAIL", check["name"], "-", check["detail"])
    print({key: result[key] for key in ("platform", "system", "architecture", "frozen")})
    if "--open-for-real" in sys.argv:
        pages = sorted(name for name in titles if "Waypoint" in name)
        print("Browser window with the page:", pages or "not seen")
        print("All windows seen:", sorted(titles))
    if process.returncode or not result["passed"] or not result["frozen"]:
        raise SystemExit(result.get("error", "The self-test failed."))
    if "--open-for-real" in sys.argv and sys.platform == "linux" and not pages:
        raise SystemExit("The browser did not show the installed page.")


if __name__ == "__main__":
    main()
