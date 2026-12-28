"""Packaged self-test. It presses the real buttons, downloads from GitHub and writes a JSON report.

It uses a temporary folder and records browser launches instead of opening them. With `open_for_real` it
also asks this computer to open the installed page, which a person or a screenshot can then confirm.
"""

import json
from pathlib import Path
import platform
import sys
import tempfile
import time
import traceback

import catalog
import host
import installer
from packages import InstallError, Store, download, tree_files


def run(report, system, architecture, open_for_real=False):
    result = {"installer": installer.VERSION, "system": system, "architecture": architecture,
              "platform": platform.platform(), "python": platform.python_version(),
              "frozen": bool(getattr(sys, "frozen", False)), "checks": [], "passed": False}
    # Clicks in a hidden runner need no person, but a broken build must not hang the job.
    with tempfile.TemporaryDirectory(prefix="portfolio-self-test-", ignore_cleanup_errors=True) as folder:
        try:
            Exercise(Path(folder) / "Portfolio data", system, architecture, result["checks"]).run(open_for_real)
            result["passed"] = True
        except Exception:
            result["error"] = traceback.format_exc()
        Path(report).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return 0 if result["passed"] else 1


class Exercise:
    def __init__(self, root, system, architecture, checks):
        self.checks, self.system = checks, system
        self.online = True
        self.store = Store(root, system, architecture, fetch=self.fetch)
        self.window = installer.Window(self.store, system, architecture)
        self.window.root.report_callback_exception = self.callback_failed
        self.opened, self.crash = [], None
        self.window.open_page = lambda target, _system: self.opened.append(target) or True
        self.window.open_program = lambda target, _system, terminal=False: self.opened.append(target) or True
        self.window.confirm = lambda *_args, **_options: True

    def callback_failed(self, *error):
        self.crash = "".join(traceback.format_exception(*error))

    def fetch(self, *arguments):
        if not self.online:
            raise InstallError("Self-test: the network is off.")
        return download(*arguments)

    def press(self, repo, title, seconds=240):
        """Select a project, press the button with this exact title and wait for the work to finish."""
        window = self.window
        window.select(repo)
        window.root.update()
        button = next((item for item in (window.primary, window.secondary, window.back, window.github)
                       if item.winfo_ismapped() and str(item.cget("text")) == title), None)
        if button is None:
            raise AssertionError(f"{repo} shows no button named {title!r}")
        self.opened.clear()
        button.invoke()
        deadline = time.monotonic() + seconds
        while window.busy or self.crash:
            if self.crash:
                raise AssertionError(self.crash)
            if time.monotonic() > deadline:
                raise AssertionError(f"{repo}: {title} did not finish")
            window.root.update()
            time.sleep(0.02)
        window.root.update()
        return str(window.message.cget("text"))

    def check(self, name, passed, detail=""):
        self.checks.append({"name": name, "passed": bool(passed), "detail": str(detail)})
        if not passed:
            raise AssertionError(f"{name}: {detail}")

    def run(self, open_for_real):
        window, waypoint = self.window, catalog.find("Waypoint")
        window.root.update()
        self.check("window lists every project", len(window.choices.get_children()) == len(catalog.PROJECTS))

        self.press("StudyGOAT", "Open website")
        self.check("hosted StudyGOAT opens", self.opened == [catalog.find("StudyGOAT").website], self.opened)

        self.online = False
        text = self.press("Waypoint", "Install and open")
        self.check("a failed download is explained", "network is off" in text and not self.opened, text)

        self.online = True
        text = self.press("Waypoint", "Install and open")
        self.check("live Waypoint download installs", len(self.opened) == 1 and self.opened[0].is_file(), text)
        page = self.opened[0]

        self.online = False
        text = self.press("Waypoint", "Open installed app")
        self.check("Waypoint reopens offline", self.opened == [page], text)

        original = page.read_bytes()
        page.write_bytes(b"my changes")
        self.window.confirm = lambda *_args, **_options: False
        text = self.press("Waypoint", "Open installed app")
        self.check("changed files are left alone", "was changed" in text and page.read_bytes() == b"my changes", text)
        self.online = True
        self.window.confirm = lambda *_args, **_options: True
        text = self.press("Waypoint", "Open installed app")
        saved = list(self.store.folder(waypoint.package).glob("saved-*/index.html"))
        self.check("a clean copy installs beside the changed one", page.read_bytes() == original
                   and [item.read_bytes() for item in saved] == [b"my changes"], text)

        for repo, title in (("StudyGOAT", "Install offline copy"), ("Highway-Milepost-Mapping", "Install and open")):
            text = self.press(repo, title)
            self.check(f"live {repo} download installs", self.opened and self.opened[0].is_file(), text)
            tree = self.store.folder(catalog.find(repo).package) / "app"
            self.check(f"{repo} files are complete", len(tree_files(tree)) ==
                       len(catalog.find(repo).package.targets["any"].files))

        ballin = catalog.find("Ballin-Electric-Validation-Suite")
        if window.available(ballin):
            self.press(ballin.repo, "Open setup guide")
            self.check("an unsupported computer gets the guide", self.opened == [ballin.setup], self.opened)
        else:
            text = self.press(ballin.repo, "Install and open")
            self.check("the native package installs", self.opened and self.opened[0].is_file(), text)

        self.press("Jarvis", "Open setup guide")
        self.check("a guide-only project opens its guide", self.opened == [catalog.find("Jarvis").setup])

        if open_for_real:
            self.check("the system accepts the installed page", host.open_page(page, self.system), page)
            end = time.monotonic() + 25  # Leave the page on disk while the browser loads it.
            while time.monotonic() < end:
                window.root.update()
                time.sleep(0.05)
        window.root.destroy()
