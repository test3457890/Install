"""Public projects and how each one reaches a user. This repository is public: list public projects only."""

from dataclasses import dataclass

from packages import Download, Package, Target
from pins import PINS

GITHUB = "https://github.com/test3457890/"

INSTALL = "Install here"
HOSTED = "Opens in your browser"
GUIDE = "Setup guide"
RESTRICTED = "Organizer or training setup"


@dataclass(frozen=True)
class Project:
    name: str
    repo: str
    outcome: str
    summary: str
    website: str = ""
    guide: str = ""
    package: Package | None = None

    @property
    def github(self):
        return GITHUB + self.repo

    @property
    def setup(self):
        return f"{self.github}/{self.guide}" if self.guide else self.github


def pinned_page(repo, version, revision, entry, channel="stable"):
    files = tuple(Download(*row) for row in PINS[repo])
    return Package(repo, version, revision, {"any": Target(entry, files)}, channel)


BALLIN = "BE-Validation-v0.1.0-alpha-linux-x86_64"

PROJECTS = (
    Project("StudyGOAT", "StudyGOAT", HOSTED,
            "Study app for your browser. The offline copy works without internet. It keeps its own progress, "
            "separate from the website. Use Backup in StudyGOAT's settings to move progress between them.",
            website="https://test3457890.github.io/StudyGOAT/StudyGOAT.html",
            package=pinned_page("StudyGOAT", "2026-12-28 (e71d55e)", 1, "StudyGOAT.html")),
    Project("Waypoint Navigator", "Waypoint", INSTALL,
            "Preview 0.2.0. A browser page for finding Microsoft 365 resources in a local catalog. "
            "It asks for no Microsoft sign-in.",
            package=pinned_page("Waypoint", "navigator-preview-0.2.0", 1, "index.html", "preview")),
    Project("Highway Milepost Mapping, offline viewer", "Highway-Milepost-Mapping", INSTALL,
            "Preview. Opens milepost files you supply and a fictional demo. It has no street map or routing. "
            "Do not use it for navigation or dispatch.",
            package=pinned_page("Highway-Milepost-Mapping", "2026-11-29 preview (01ab5f8)", 1,
                                "offline.html", "preview")),
    Project("Ballin Electric Validation Suite", "Ballin-Electric-Validation-Suite", INSTALL,
            "Hardware diagnostics, alpha 0.1.0. It is unsigned and has not been tested on physical hardware. "
            "This installer supports the Linux x64 build. For Windows, read the project's download notes first.",
            guide="blob/main/README.md#download-development-builds",
            package=Package("Ballin-Electric-Validation-Suite", "v0.1.0-alpha", 1, {
                "linux-x64": Target(
                    f"{BALLIN}/bevalidate-gui",
                    (Download(f"{BALLIN}.tar.gz",
                              f"{GITHUB}Ballin-Electric-Validation-Suite/releases/download/v0.1.0-alpha/"
                              f"{BALLIN}.tar.gz", 23269563,
                              "8ff9f6778f13b4acb84d19d566bd325a25559949ff749e2f3064eb417762adca"),),
                    archive=True, kind="app", min_glibc=(2, 39)),
            }, "preview")),
    Project("AI Photo Defense", "Ai-Photo-Defense-App", GUIDE,
            "Desktop app for Windows, macOS and Linux. The published 1.0.1 packages are unsigned, and the Linux "
            "build needs glibc 2.43 or newer. Follow the project's installation notes.",
            guide="blob/main/docs/INSTALLATION.md"),
    Project("Jarvis", "Jarvis", GUIDE,
            "Offline assistant for Windows. You need Python 3.12, Ollama and several gigabytes of model downloads. "
            "Existing users should use its own upgrade script, which backs up data first.",
            guide="blob/main/README.md#install-once"),
    Project("PC Security Toolkit", "PC-Security-Toolkit", GUIDE,
            "Windows security checks, with read-only macOS and Linux previews. Its own setup asks for administrator "
            "approval when a step needs it. No packaged release is published.",
            guide="blob/main/Docs/Install%20and%20Update.md"),
    Project("File System Manager", "File-System-Manager-Using-C", GUIDE,
            "C coursework program that runs in a terminal and keeps its files in memory. You need a C compiler "
            "until native packages are released.",
            guide="blob/main/docs/Getting-Started.md"),
    Project("PulseSuite", "PulseSuite", GUIDE,
            "Windows desktop tools in source preview. You need AutoHotkey v2.",
            guide="blob/main/README.md#run-from-source"),
    Project("Equity Lens", "Equity-Lens", GUIDE,
            "Research preview for media and AI fairness. You need Python 3.12 with Tk.",
            guide="blob/main/README.md#run-locally"),
    Project("Arbiter", "arbiter", GUIDE,
            "Windows prototype for AI agent approvals. Its own setup creates identities and trust settings.",
            guide="blob/main/README.md#quick-start-windows-powershell"),
    Project("Hybrid Athlete OS", "hybrid-athlete-os", GUIDE,
            "Training app for developers. You run its Python and Node services, or use Docker.",
            guide="blob/main/README.md#run-locally"),
    Project("Net Control ATC CTF", "Net-Control-ATC-CTF", RESTRICTED,
            "Team workstation for an event. Its setup asks you to create an administrator password.",
            guide="blob/main/START_HERE.md"),
    Project("CosmoLog CTF", "CTFcosmolog", RESTRICTED,
            "Training lab. Run it only in the organizer's isolated Linux virtual machine with Docker.",
            guide="blob/main/docs/Setup.md"),
    Project("GHOST VECTOR", "GHOST-VECTOR-", RESTRICTED,
            "Training event for organizers. It needs an isolated environment, and CTFd for scoring.",
            guide="blob/main/INSTALLATION.md"),
    Project("GHOST SIGNAL", "GHOST-SIGNAL", RESTRICTED,
            "Offline training event. The organizer supplies the environment.",
            guide="blob/main/docs/ORGANIZER.md"),
    Project("Kairos Triage Lab", "-Kairos-Triage-Lab", RESTRICTED,
            "Offline triage training. Prepare an authorized, air-gapped virtual machine first.",
            guide="blob/main/docs/AIRGAP-VM-SETUP.md"),
)


def find(name):
    wanted = name.casefold()
    for project in PROJECTS:
        if wanted in (project.name.casefold(), project.repo.casefold()):
            return project
    raise KeyError(name)
