"""Portfolio installer and project launcher."""

import argparse
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import platform
import queue
import stat
import tempfile
import threading
from urllib.request import HTTPRedirectHandler, Request, build_opener
import webbrowser


SYSTEMS = {"Windows": "windows", "Darwin": "macos", "Linux": "linux"}
ARCHITECTURES = {"x86_64": "x64", "amd64": "x64", "arm64": "arm64", "aarch64": "arm64"}
OWNER = "https://github.com/test3457890/"


@dataclass(frozen=True)
class Project:
    name: str
    repo: str
    description: str
    website: str = ""

    @property
    def guide(self):
        return OWNER + self.repo


PROJECTS = (
    Project("StudyGOAT", "StudyGOAT", "Use the hosted study app in your browser.",
            "https://test3457890.github.io/StudyGOAT/StudyGOAT.html"),
    Project("Waypoint Navigator", "Waypoint",
            "Preview 0.2.0. Install the standalone browser navigator for local catalogs."),
    Project("AI Photo Defense", "Ai-Photo-Defense-App",
            "Windows, macOS and Linux packages are published. The available packages are unsigned."),
    Project("Ballin Electric Validation Suite", "Ballin-Electric-Validation-Suite",
            "Windows and Linux diagnostic alpha. Use the hardware verification guide."),
    Project("File System Manager", "File-System-Manager-Using-C",
            "C coursework CLI. Use the documented compiler and tests for your platform."),
    Project("Highway Milepost Mapping", "Highway-Milepost-Mapping",
            "Static map and a developing desktop bundle. See the map and packaging instructions."),
    Project("Hybrid Athlete OS", "hybrid-athlete-os",
            "Local development services. Follow backend, frontend and data setup."),
    Project("Jarvis", "Jarvis", "Windows source release. Use the project's model and upgrade setup."),
    Project("PC Security Toolkit", "PC-Security-Toolkit",
            "Windows toolkit with macOS and Linux previews. See the platform setup guide."),
    Project("PulseSuite", "PulseSuite", "Windows AutoHotkey v2 source preview."),
    Project("Equity Lens", "Equity-Lens", "Research preview with Python and Tk requirements."),
    Project("Arbiter", "arbiter", "Local prototype. Its own setup handles identities and trust."),
    Project("Net Control ATC CTF", "Net-Control-ATC-CTF",
            "Use the team's workstation setup and event maintenance process."),
    Project("CosmoLog CTF", "CTFcosmolog", "Use the organizer's isolated Linux VM setup."),
    Project("GHOST VECTOR", "GHOST-VECTOR-", "Use the event's isolated training environment."),
    Project("GHOST SIGNAL", "GHOST-SIGNAL", "Use the organizer's offline training environment."),
    Project("Kairos Triage Lab", "-Kairos-Triage-Lab",
            "Use the project guide to prepare an authorized offline triage workstation."),
)


@dataclass(frozen=True)
class StaticRelease:
    version: str
    url: str
    size: int
    sha256: str


# Public release tag navigator-preview-0.2.0, standalone page from its exact commit.
WAYPOINT = StaticRelease(
    "navigator-preview-0.2.0",
    "https://raw.githubusercontent.com/test3457890/Waypoint/"
    "de547d17033b5ce2b0427eeb51ae4fadef57059b/navigator/index.html",
    9618,
    "2671bbfd8458aae9505987a34b4075da93a20fb0d061b593fd6c85abc6f3296a",
)


class InstallError(Exception):
    """A setup issue that can be explained in the installer window."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def detect_platform():
    system = SYSTEMS.get(platform.system(), "unsupported")
    architecture = ARCHITECTURES.get(platform.machine().lower(), "unknown")
    return system, architecture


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
    raise InstallError("This operating system is outside the installer targets.")


def fetch_release(release):
    request = Request(release.url, headers={"User-Agent": "Portfolio-Install/0.1"})
    with build_opener(NoRedirect()).open(request, timeout=15) as response:
        return response.read(release.size + 1)


def verify_payload(payload, release):
    if len(payload) != release.size or hashlib.sha256(payload).hexdigest() != release.sha256:
        raise InstallError("Waypoint failed its size or SHA-256 check. Try again later.")


def verify_installed(path, release):
    if path.is_symlink() or not stat.S_ISREG(path.lstat().st_mode):
        raise InstallError(f"A different item already exists at {path}.")
    try:
        with path.open("rb") as installed:
            verify_payload(installed.read(release.size + 1), release)
    except InstallError as exc:
        raise InstallError(f"The existing file was changed. Move it aside before reinstalling: {path}") from exc
    return path


def install_waypoint(root, fetch=fetch_release):
    """Install only the standalone HTML. An intact copy opens offline on later runs."""
    destination = root / "Waypoint" / WAYPOINT.version / "index.html"
    try:
        return verify_installed(destination, WAYPOINT)
    except FileNotFoundError:
        pass

    payload = fetch(WAYPOINT)
    verify_payload(payload, WAYPOINT)
    destination.parent.mkdir(parents=True, exist_ok=True)
    # Publish a complete file and fail if another process already owns the destination.
    with tempfile.TemporaryDirectory(dir=destination.parent) as staging:
        candidate = Path(staging) / "index.html"
        candidate.write_bytes(payload)
        try:
            os.link(candidate, destination)
        except FileExistsError:
            return verify_installed(destination, WAYPOINT)
    return destination


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true", help="show detected platform and project routes")
    args = parser.parse_args()
    system, architecture = detect_platform()
    if args.list:
        print(f"{system} / {architecture}")
        for project in PROJECTS:
            print(f"{project.name} — {project.website or project.guide}")
        return
    try:
        show_window(system, architecture)
    except (ImportError, InstallError) as exc:
        parser.exit(1, f"Unable to open Portfolio Install: {exc}\n")


def show_window(system, architecture):
    import tkinter as tk
    from tkinter import ttk

    try:
        root = tk.Tk()
    except tk.TclError as exc:
        raise InstallError(f"A working Tk desktop display is required ({exc}).") from exc
    root.title("Portfolio Install")
    root.minsize(700, 510)
    root.columnconfigure(0, weight=1)
    root.rowconfigure(0, weight=1)

    panel = ttk.Frame(root, padding=22)
    panel.grid(sticky="nsew")
    panel.columnconfigure(0, weight=1)
    panel.rowconfigure(2, weight=1)
    ttk.Label(panel, text="Install or open a project", font=("TkDefaultFont", 19, "bold")).grid(sticky="w")
    ttk.Label(panel, text=f"{platform.system()} · {architecture}").grid(sticky="w", pady=(4, 14))

    choices = tk.Listbox(panel, exportselection=False, selectmode="browse", activestyle="dotbox",
                         font="TkDefaultFont")
    choices.grid(row=2, column=0, sticky="nsew")
    scroll = ttk.Scrollbar(panel, orient="vertical", command=choices.yview)
    scroll.grid(row=2, column=1, sticky="ns")
    choices.configure(yscrollcommand=scroll.set)
    for project in PROJECTS:
        choices.insert("end", project.name)
    choices.selection_set(0)

    details = ttk.Label(panel, wraplength=615)
    details.grid(row=3, column=0, sticky="w", pady=(12, 8))
    controls = ttk.Frame(panel)
    controls.grid(row=4, column=0, sticky="w")
    status = ttk.Label(panel, wraplength=615)
    status.grid(row=5, column=0, sticky="w", pady=(8, 0))
    result = queue.Queue()

    def selected():
        indices = choices.curselection()
        return PROJECTS[indices[0]] if indices else PROJECTS[0]

    def update_selection(_event=None):
        project = selected()
        details.configure(text=project.description)
        if project.website:
            action.configure(text="Open website")
        elif project.repo == "Waypoint" and system in SYSTEMS.values():
            action.configure(text="Install and open preview")
        else:
            action.configure(text="Open setup guide")

    def open_browser(url):
        try:
            opened = webbrowser.open(url)
        except (OSError, webbrowser.Error):
            opened = False
        if not opened:
            status.configure(text=f"Open in your browser: {url}")

    def finish_install():
        try:
            message, path = result.get_nowait()
        except queue.Empty:
            root.after(100, finish_install)
            return
        status.configure(text=message)
        action.state(["!disabled"])
        if path:
            open_browser(path.as_uri())

    def run_install():
        try:
            path = install_waypoint(data_home(system))
        except (InstallError, OSError) as exc:
            result.put((str(exc), None))
        else:
            result.put((f"Waypoint is ready at {path}", path))

    def activate():
        project = selected()
        status.configure(text="")
        if project.repo != "Waypoint" or system not in SYSTEMS.values():
            open_browser(project.website or project.guide)
            return
        action.state(["disabled"])
        status.configure(text="Verifying the Waypoint preview…")
        threading.Thread(target=run_install, daemon=True).start()
        root.after(100, finish_install)

    action = ttk.Button(controls, command=activate)
    action.pack(side="left")
    ttk.Button(controls, text="Project on GitHub",
               command=lambda: open_browser(selected().guide)).pack(side="left", padx=(8, 0))
    choices.bind("<<ListboxSelect>>", update_selection)
    update_selection()
    choices.focus_set()
    root.mainloop()


if __name__ == "__main__":
    main()
