# Portfolio Install

One window for opening projects, installing supported packages and finding the correct setup for each project. The installer detects the operating system and CPU. It installs into your account and leaves system settings alone.

## Start here

Extract the GitHub source ZIP and open **Start-Here.html** to launch hosted StudyGOAT or check for desktop releases. A release build is the intended double-click installer for a computer without Python. The desktop build workflow currently produces unsigned test artifacts only.

To try the installer from source, use Python 3.10 or newer with Tk:

| Platform | Source launcher | Desktop build target |
| --- | --- | --- |
| Windows | Double-click `Start-Windows.cmd`, or run `py -3 installer.py` | x64 |
| macOS | Run `sh ./Start-macOS.command` | Apple silicon and Intel |
| Linux | Run `sh ./Start-Linux.sh` | glibc x64 and ARM64 desktop systems on Ubuntu 24.04 baselines |

Choose a project and click the displayed action. **Install and open preview** downloads the standalone Waypoint Navigator page from an exact public release commit, checks its pinned size and SHA-256, and opens it in your browser. A repeat launch verifies the installed copy locally. The installer keeps the preview under your platform's per-user app-data directory and preserves a modified copy. The preview works with local catalogs. It installs no Graph connector and requests no Microsoft credentials. **Open website** opens hosted StudyGOAT. Other entries open each project's maintained setup guide.

## Release acceptance

- **Windows:** Sign and timestamp the launcher and app-owned executables with a trusted Authenticode publisher. Use a release packaging format that preserves signatures. Test a downloaded copy on a clean Windows 11 machine with Smart App Control enabled and SmartScreen active. A blocked build requires a packaging/signing fix. [Microsoft signing guidance](https://learn.microsoft.com/en-us/windows/apps/develop/smart-app-control/code-signing-for-smart-app-control)
- **macOS:** Sign the application and nested code with Developer ID, use hardened runtime, notarize, and staple. Test the downloaded quarantined app on both CPU families with Gatekeeper enabled. [Apple notarization guidance](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution)
- **Linux:** Verify the packaged GUI on clean desktops for each target and document library/distro compatibility. Publish a signed manifest for each artifact and its exact architecture. The builds target glibc.
- **Portfolio releases:** Reuse the updater's schema-1 manifest fields and independently pinned public key when adding native installers. Keep release channels, approved publisher and destination, data backup/migration, rollback, and interactive consent in the repository's adapter contract. The Waypoint static preview uses a pinned digest and is labeled separately from signed native packages.

Run `python -m unittest -v` and `python installer.py --list` locally. The GitHub workflow tests the source and builds desktop candidates. A release requires end-to-end testing on clean systems with the applicable OS controls enabled.
