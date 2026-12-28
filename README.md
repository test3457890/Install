# Portfolio Install

One window to install or open the projects in this portfolio. It detects your operating system and CPU, downloads the right files from GitHub, checks them, and opens the project. It installs for your account only and asks for no administrator rights.

**No desktop installer has been released yet.** Until then, you can open StudyGOAT in your browser or run the installer from source.

## Start here

1. Extract the ZIP you downloaded from GitHub.
2. Open **Start-Here.html**.
3. Press the button. It says **Open StudyGOAT** today. Once a signed release exists, it becomes **Install** for your computer.

To run from source, you need Python 3.10 or newer with Tk:

| System | Start with |
| --- | --- |
| Windows | Double-click `Start-Windows.cmd` |
| macOS | `sh ./Start-macOS.command` |
| Linux | `sh ./Start-Linux.sh` |

## What you can install or open

| Project | What happens |
| --- | --- |
| StudyGOAT | Opens the website, or installs a copy that works offline |
| Waypoint Navigator | Installs the preview page and opens it |
| Highway Milepost Mapping | Installs the offline viewer and opens it |
| Ballin Electric Validation Suite | Installs the alpha on Linux x64 with glibc 2.39 or newer. Other systems get the setup guide |
| Everything else | Opens that project's own setup guide |

[Every project's route and what blocks a one-click install](docs/PROJECTS.md)

## Your files are safe

- Each download must match a size and SHA-256 that were reviewed in advance. Anything else is refused.
- A new version is prepared beside the old one and then swapped in. If something fails, the old version stays.
- The version before is kept. Press **Go back a version** to return to it.
- If you changed an installed file, the installer leaves it alone. It offers to install a clean copy and keep yours in a `saved-` folder.
- StudyGOAT progress lives in your browser. The offline copy stays at the same address after an update, so its progress stays too. The website and the offline copy keep separate progress. Use StudyGOAT's backup to move it.

Installed projects are in these folders. To remove a project, delete its folder.

| System | Folder |
| --- | --- |
| Windows | `%LOCALAPPDATA%\Portfolio Install` |
| macOS | `~/Library/Application Support/Portfolio Install` |
| Linux | `~/.local/share/portfolio-install` |

## For developers

| File | Purpose |
| --- | --- |
| `installer.py` | Window and command line |
| `catalog.py` | Public projects, their descriptions and routes |
| `packages.py` | Shared release adapter: download, verify, stage, swap, roll back |
| `release_signature.py` | Signature check for signed release manifests |
| `host.py` | System and CPU detection, publisher checks, opening pages and programs |
| `pins.py` | Exact files for browser projects, made by `tools/pin_files.py` |
| `selftest.py` | Self-test built into the packaged installer |
| `vendor/` | Unchanged copy of the portfolio updater |

Run the checks:

```bash
python -m unittest
```

```bash
node tools/test_start_page.cjs
```

```bash
node tools/test_pages.cjs python3
```

The browser checks need Playwright with Chromium. Build a package for your own computer with `python tools/build.py app`, then `python tools/build.py package`, after `python -m pip install --require-hashes -r requirements-build.txt`.

The [verification workflow](.github/workflows/verify.yml) builds each package, installs it and presses its buttons on Windows, macOS and Linux, on x64 and ARM64. Its downloads are unsigned and meant for testing. [Releasing](docs/RELEASING.md) covers signing, notarization and the checks that need a person.
