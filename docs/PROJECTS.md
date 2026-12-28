# Project routes

Checked December 28, 2026. This page lists the public projects. "Unsigned" means that Windows or macOS will warn about or block the download.

## Ready to install or open

| Project | Route | Evidence | Still missing |
| --- | --- | --- | --- |
| StudyGOAT | Website, or offline copy on any system | The website loads without errors. The offline copy opens with the network off and keeps progress through an update and a rollback | A licence |
| Waypoint Navigator | Offline page on any system, preview 0.2.0 | Same page and digest as the published prerelease | A licence |
| Highway Milepost Mapping | Offline viewer on any system, preview | Opens with the network off and makes no requests | A licence and the data reviews in its release notes. It has no published release |
| Ballin Electric Validation Suite | Linux x64 app, alpha 0.1.0 | The published archive matches its digest, and the window opens on Ubuntu 24.04 | Windows signing, an ARM64 build, tests on physical hardware |

## Setup guide

| Project | Why there is no one-click install |
| --- | --- |
| AI Photo Defense | The 1.0.1 packages are unsigned. The Linux build needs glibc 2.43 and does not start on Ubuntu 24.04. A [draft fix](https://github.com/test3457890/Ai-Photo-Defense-App/pull/47) builds it for older systems |
| File System Manager | No release. A [draft](https://github.com/test3457890/File-System-Manager-Using-C/pull/13) builds native packages. They need a licence, signing and approval to publish |
| Jarvis | Releases hold Windows source only. Setup needs Python 3.12, Ollama and large model downloads |
| PC Security Toolkit | No release and no licence. Its own setup handles administrator approval |
| PulseSuite | Needs AutoHotkey v2. No release or licence |
| Equity Lens | Needs Python 3.12 with Tk. Its licence and third-party reviews are still open |
| Arbiter | Its setup creates identities and trust settings on each computer. No release |
| Hybrid Athlete OS | Runs as Python and Node services or in Docker. No hosted copy exists |

## Organizer or training setup

| Project | Required environment |
| --- | --- |
| Net Control ATC CTF | Team workstation, with an administrator password created at setup |
| CosmoLog CTF | Isolated Linux virtual machine with Docker |
| GHOST VECTOR | Isolated event environment, with CTFd for scoring |
| GHOST SIGNAL | Offline environment supplied by the organizer |
| Kairos Triage Lab | Authorized, air-gapped virtual machine |

The installer only opens these guides. It does not download or start training material.

## Adding a project

1. Publish an immutable release with one package per system and CPU.
2. For a native app, add a signed schema-1 manifest beside each package, named `<package>.manifest.json` and `<package>.manifest.sig`.
3. Add the exact version to `catalog.py`, and raise `revision` with every later version. Set `publisher` for Windows (the full certificate subject) and macOS (the team ID).
4. For a browser app, add its commit and files to `tools/pin_files.py` and regenerate `pins.py`. Keep the project's name and entry file the same so saved progress survives.
