# Releasing

Nothing here has been released. The build, tests and signing steps are ready. The accounts, keys and approvals below have to come from the owner.

## What the owner provides

| Item | Where it goes |
| --- | --- |
| Azure Artifact Signing account with a public-trust certificate profile, or another trusted code-signing certificate | `release-signing` environment variables `AZURE_SIGNING_ENDPOINT`, `AZURE_SIGNING_ACCOUNT`, `AZURE_SIGNING_PROFILE`. `WINDOWS_PUBLISHER` holds the certificate's exact subject |
| Azure app registration that trusts this repository's `release-signing` environment | Secrets `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID` |
| Apple Developer Program membership and a Developer ID Application certificate | Secrets `MACOS_CERTIFICATE_P12` (base64), `MACOS_CERTIFICATE_PASSWORD`. Variables `MACOS_SIGN_IDENTITY`, `MACOS_TEAM_ID` |
| App Store Connect API key for notarization | Secrets `APPLE_API_KEY_P8`, `APPLE_API_KEY_ID`, `APPLE_API_ISSUER` |
| RSA release key with at least 3072 bits, kept offline | The private key stays on the signing computer. Only the public PEM and its SHA-256 go in `TRUSTED_KEYS` in `packages.py`, after review |
| A licence for this repository, and approval to publish | Repository |

Create the `release-signing` environment with yourself as a required reviewer, limited to `main`. Turn on immutable releases in the repository settings.

## Steps

1. Merge the reviewed pull request. GitHub only runs manual workflows that exist on `main`.
2. Run **Signed release candidate**. It stops at once if a credential is missing. It signs the program, its libraries, the uninstaller and the setup program with timestamps. On macOS it uses Developer ID and the hardened runtime, then notarizes and staples the app and disk image. It publishes nothing.
3. Finish the hands-on checks below with the candidate files.
4. On the offline signing computer, make one manifest per file with the portfolio updater's `create_manifest.py`, using project `Install` and platform `windows`, `macos` or `linux`. Sign the exact bytes:

   ```bash
   openssl dgst -sha256 -sign /secure/private.pem -out FILE.manifest.sig FILE.manifest.json
   ```

5. Check each file with the updater's `verify` command and the pinned key.
6. Create a draft release tagged `v<version>`. Attach every package, manifest, signature and checksum, then publish it. `Start-Here.html` finds the files by name: `Portfolio-Install-<version>-<system>-<cpu>.exe`, `.dmg` or `.tar.gz`.

## Hands-on checks

Automated tests cannot stand in for these. Record the file's SHA-256, the system version and a screenshot for each one.

| System | Check |
| --- | --- |
| Windows 11 x64 | On a clean computer, turn on Smart App Control and leave SmartScreen on. Download with Edge, run setup, install Waypoint, restart, and open it with Wi-Fi off. If anything is blocked, fix the signing or packaging. Do not turn protection off |
| Windows 11 ARM64 | The same check on an ARM computer with the ARM64 package |
| macOS, Apple silicon and Intel | Download with Safari and leave Gatekeeper on. Open the disk image, drag the app to Applications and open it normally. Repeat with Wi-Fi off to test the stapled ticket |
| Linux x64 and ARM64 | On a real GNOME and a real KDE desktop, extract the package, open it and check that Waypoint opens in the default browser |
| Ballin suite | Follow its own physical hardware testing guide |

## What CI covers

| Result | Where |
| --- | --- |
| Build | Six packages: Windows, macOS and Linux on x64 and ARM64 |
| Automated tests | Source tests on every system, the start page in Chromium, offline pages and saved progress, and signed-package fixtures checked by both the updater's verifier and the installer |
| Packaged app | Installed as a user would, then driven through its real window with live downloads. Clean Ubuntu 24.04, Debian 12 and Fedora containers without Python also run it |
| Signing rehearsal | Windows signs every file with a throwaway certificate. macOS runs with the hardened runtime and an ad hoc signature |
| Not covered | SmartScreen, Smart App Control, Gatekeeper approval, notarization, and real desktops. These need the credentials and computers above |

The Linux packages need glibc 2.35 or newer.
