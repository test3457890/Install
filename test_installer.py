import errno
import gc
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch
import weakref

import catalog
import host
import installer
from packages import InstallError, ModifiedError, Package, Store, check_address, safe_path
from test_packages import elf, macho, pe, StoreCase


class HostTests(unittest.TestCase):
    def test_matches_common_system_and_cpu_names(self):
        for name, machine, expected in (
            ("Windows", "AMD64", ("windows", "x64")),
            ("Darwin", "arm64", ("macos", "arm64")),
            ("Darwin", "x86_64", ("macos", "x64")),
            ("Linux", "aarch64", ("linux", "arm64")),
            ("Linux", "x86_64", ("linux", "x64")),
            ("FreeBSD", "other", ("unsupported", "unknown")),
        ):
            with self.subTest(name=name, machine=machine), \
                    patch.object(host.platform, "system", return_value=name), \
                    patch.object(host.platform, "machine", return_value=machine), \
                    patch.object(host, "native_windows_machine", side_effect=OSError), \
                    patch.object(host, "translated_mac", return_value=False):
                self.assertEqual(host.detect_platform(), expected)

    def test_sees_the_real_cpu_under_emulation(self):
        with patch.object(host.platform, "system", return_value="Windows"), \
                patch.object(host.platform, "machine", return_value="AMD64"), \
                patch.object(host, "native_windows_machine", return_value="arm64"):
            self.assertEqual(host.detect_platform(), ("windows", "arm64"))
        with patch.object(host.platform, "system", return_value="Darwin"), \
                patch.object(host.platform, "machine", return_value="x86_64"), \
                patch.object(host, "translated_mac", return_value=True):
            self.assertEqual(host.detect_platform(), ("macos", "arm64"))

    def test_detects_this_computer(self):
        system, architecture = host.detect_platform()
        self.assertEqual({(system, architecture)}, host.binary_targets(os.path.realpath(sys.executable))
                         & {(system, architecture)})

    def test_user_storage_defaults(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            with patch.object(host.Path, "home", return_value=home), patch.dict(
                    os.environ, {"XDG_DATA_HOME": "relative", "LOCALAPPDATA": str(home / "local")}):
                self.assertEqual(host.data_home("linux"), home / ".local/share/portfolio-install")
                self.assertEqual(host.data_home("windows"), home / "local/Portfolio Install")
                self.assertEqual(host.data_home("macos"), home / "Library/Application Support/Portfolio Install")
        with self.assertRaises(host.HostError):
            host.data_home("unsupported")

    def test_reads_program_headers(self):
        fat = b"\xca\xfe\xba\xbe" + struct.pack(">I", 2) + struct.pack(">5I", 0x01000007, 0, 0, 0, 0) \
            + struct.pack(">5I", 0x0100000C, 0, 0, 0, 0)
        java = b"\xca\xfe\xba\xbe" + struct.pack(">HH", 0, 65)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "file"
            for data, expected in ((elf(), {("linux", "x64")}), (elf(183), {("linux", "arm64")}),
                                   (elf(3), {("linux", "unknown")}), (pe(), {("windows", "x64")}),
                                   (pe(0xAA64), {("windows", "arm64")}), (pe(0x14C), {("windows", "unknown")}),
                                   (macho(), {("macos", "arm64")}), (macho(0x01000007), {("macos", "x64")}),
                                   (fat, {("macos", "x64"), ("macos", "arm64")}), (java, None), (b"", None),
                                   (b"MZ", None), (b"text", None)):
                with self.subTest(data=data[:8]):
                    path.write_bytes(data)
                    self.assertEqual(host.binary_targets(path), expected)

    def test_browser_gets_the_users_library_path(self):
        with patch.dict(os.environ, {"LD_LIBRARY_PATH": "/bundle", "LD_LIBRARY_PATH_ORIG": "/user"}):
            self.assertEqual(host.clean_environment()["LD_LIBRARY_PATH"], "/user")
            self.assertNotIn("LD_LIBRARY_PATH_ORIG", host.clean_environment())
        with patch.dict(os.environ, {"LD_LIBRARY_PATH": "/bundle"}), \
                patch.object(sys, "_MEIPASS", "/bundle", create=True):
            os.environ.pop("LD_LIBRARY_PATH_ORIG", None)
            self.assertNotIn("LD_LIBRARY_PATH", host.clean_environment())

    @unittest.skipUnless(sys.platform == "linux", "uses the Linux browser setting")
    def test_really_starts_a_browser_command(self):
        with tempfile.TemporaryDirectory() as folder:
            log, browser, page = (Path(folder) / name for name in ("log", "browser.sh", "a page.html"))
            browser.write_text(f'#!/bin/sh\nprintf %s "$1" > "{log}"\n')
            browser.chmod(0o755)
            page.write_text("hi")
            code = "import sys,host,pathlib;sys.exit(not host.open_page(pathlib.Path(sys.argv[1]),'linux'))"
            subprocess.run([sys.executable, "-c", code, str(page)], check=True, cwd=Path(__file__).parent,
                           env=os.environ | {"BROWSER": str(browser)}, timeout=20)
            for _ in range(100):
                if log.exists() and log.read_text():
                    break
                time.sleep(0.05)
            self.assertEqual(log.read_text(), page.as_uri())

    @unittest.skipUnless(sys.platform == "linux", "starts a Linux program")
    def test_really_starts_a_program(self):
        with tempfile.TemporaryDirectory() as folder:
            program = Path(folder) / "app"
            program.write_text("#!/bin/sh\npwd > started\n")
            program.chmod(0o755)
            self.assertTrue(host.open_program(program, "linux"))
            for _ in range(100):
                if (program.parent / "started").exists():
                    break
                time.sleep(0.05)
            self.assertTrue((program.parent / "started").exists())
            time.sleep(0.05)

    @unittest.skipUnless(sys.platform == "win32", "uses Authenticode")
    def test_windows_publisher_check(self):
        with tempfile.TemporaryDirectory() as folder:
            unsigned = Path(folder) / "unsigned.exe"
            unsigned.write_bytes(pe())
            with self.assertRaisesRegex(host.HostError, "not signed"):
                host.verify_publisher(unsigned, "windows", "CN=Example")
            host.mark_downloaded(Path(folder), "windows")
            with open(f"{unsigned}:Zone.Identifier", encoding="ascii") as stream:
                self.assertIn("ZoneId=3", stream.read())
        signed = next((path for path in (Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
                                         Path(r"C:\Program Files\Git\cmd\git.exe")) if path.exists()), None)
        if signed is None:
            self.skipTest("no signed program on this computer")
        # Windows PowerShell cannot load its own modules with PowerShell 7's module path.
        environment = {name: value for name, value in os.environ.items() if name.upper() != "PSMODULEPATH"}
        subject = subprocess.run(["powershell", "-NoProfile", "-Command",
                                  f"(Get-AuthenticodeSignature -LiteralPath '{signed}').SignerCertificate.Subject"],
                                 capture_output=True, text=True, check=True, timeout=120, env=environment).stdout.strip()
        self.assertTrue(subject)
        host.verify_publisher(signed, "windows", subject)
        with self.assertRaises(host.HostError):
            host.verify_publisher(signed, "windows", subject + "x")

    @unittest.skipUnless(sys.platform == "darwin", "uses codesign")
    def test_mac_publisher_check(self):
        with tempfile.TemporaryDirectory() as folder:
            unsigned = Path(folder) / "unsigned"
            unsigned.write_bytes(macho())
            with self.assertRaisesRegex(host.HostError, "not signed"):
                host.verify_publisher(unsigned, "macos", "ABCDE12345")

    @unittest.skipUnless(sys.platform == "darwin", "uses quarantine")
    def test_mac_downloads_keep_their_mark(self):
        with tempfile.TemporaryDirectory() as folder:
            unsigned = Path(folder) / "inner" / "unsigned"
            unsigned.parent.mkdir()
            unsigned.write_bytes(macho())
            host.mark_downloaded(Path(folder), "macos")
            found = subprocess.run(["/usr/bin/xattr", "-p", "com.apple.quarantine", str(unsigned)],
                                   capture_output=True, text=True, check=True)
            self.assertIn("Portfolio Install", found.stdout)

    @unittest.skipUnless(sys.platform == "darwin", "uses Developer ID")
    def test_mac_accepts_only_the_named_notarized_publisher(self):
        # Test computers can add Finder data that the strict check refuses, so each app is checked as a clean copy.
        accepted = []
        for name, team in (("Firefox", "43AQ936H96"), ("Google Chrome", "EQHXZ8M8AV"), ("Microsoft Edge", "UBF8T346G9")):
            source = Path(f"/Applications/{name}.app")
            if accepted or not source.exists():
                continue
            with tempfile.TemporaryDirectory() as folder:
                copy = Path(folder) / source.name
                subprocess.run(["/usr/bin/ditto", "--norsrc", "--noextattr", str(source), str(copy)], check=True)
                with self.assertRaises(host.HostError):
                    host.verify_publisher(copy, "macos", "ABCDE12345")
                try:
                    host.verify_publisher(copy, "macos", team)
                    accepted.append(name)
                    print("accepted", name)
                except host.HostError as exc:
                    print("refused", name, exc)
        self.assertTrue(accepted, "no notarized app was accepted")

    def test_a_security_check_without_an_answer_refuses(self):
        for problem in (OSError("missing"), subprocess.TimeoutExpired("codesign", 1)):
            with self.subTest(problem=problem), patch.object(host.subprocess, "run", side_effect=problem):
                for system in ("windows", "macos"):
                    with self.assertRaisesRegex(host.HostError, "Nothing was installed"):
                        host.verify_publisher(Path("x"), system, "ABCDE12345")
                with self.assertRaisesRegex(host.HostError, "Nothing was installed"):
                    host.mark_downloaded(Path("x"), "macos")

    def test_mac_checks_every_part_and_then_the_publisher(self):
        done = subprocess.CompletedProcess([], 0, b"", b"")
        with patch.object(host.subprocess, "run", return_value=done) as run:
            host.verify_publisher(Path("x.app"), "macos", "ABCDE12345")
        commands = [call.args[0] for call in run.call_args_list]
        self.assertIn("--deep", commands[0])
        self.assertIn("ABCDE12345", commands[1][commands[1].index("-R") + 1])
        for results in ([1], [0, 1]):
            answers = [subprocess.CompletedProcess([], code, b"", b"no") for code in results]
            with self.subTest(results=results), patch.object(host.subprocess, "run", side_effect=answers):
                with self.assertRaisesRegex(host.HostError, "not signed"):
                    host.verify_publisher(Path("x.app"), "macos", "ABCDE12345")

    def test_mac_team_cannot_change_the_requirement(self):
        with self.assertRaises(host.HostError):
            host.verify_publisher(Path("x"), "macos", 'X" or anchor apple')


class CatalogTests(unittest.TestCase):
    def test_every_project_has_a_route_and_plain_description(self):
        self.assertEqual(len({item.repo for item in catalog.PROJECTS}), len(catalog.PROJECTS))
        for project in catalog.PROJECTS:
            with self.subTest(project=project.name):
                self.assertTrue(project.package or project.website or project.guide)
                self.assertGreater(len(project.summary), 30)
                self.assertTrue(project.setup.startswith(catalog.GITHUB))
                self.assertIs(catalog.find(project.repo.upper()), project)
                if project.outcome == catalog.INSTALL:
                    self.assertIsInstance(project.package, Package)

    def test_pinned_files_are_exact_and_safe(self):
        for project in filter(lambda item: item.package, catalog.PROJECTS):
            self.assertEqual(project.package.project, project.repo)
            for name, target in project.package.targets.items():
                with self.subTest(project=project.name, target=name):
                    self.assertGreater(len(target.files), 0)
                    for item in target.files:
                        check_address(item.url)
                        self.assertEqual(safe_path(item.path), item.path)
                        self.assertRegex(item.url, rf"/{project.repo}/([0-9a-f]{{40}}|releases/download/v[^/]+)/")
                        self.assertRegex(item.sha256, "^[0-9a-f]{64}$")
                    if target.kind != "page" and not name.startswith("linux"):
                        self.assertTrue(target.publisher or target.signed)


try:
    import tkinter
    tkinter.Tk().destroy()
    gc.collect()
    DISPLAY = True
except Exception:
    DISPLAY = False


@unittest.skipUnless(DISPLAY, "needs a desktop display")
class WindowTests(StoreCase):
    def setUp(self):
        super().setUp()
        # Tk aborts the process if another test's thread happens to collect a closed window.
        self.addCleanup(gc.collect)
        projects = (catalog.Project("Hosted", "Fixture", catalog.HOSTED, "Summary", website="https://example.invalid/",
                                    package=self.page(1)),
                    catalog.Project("Guide", "Guide", catalog.GUIDE, "Guide summary", guide="blob/main/x.md"))
        patcher = patch.object(catalog, "PROJECTS", projects)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.open_window()

    def open_window(self, project=None):
        self.window = installer.Window(self.store, self.system, self.architecture, project)
        self.window.open_page = self.opened = Mock(return_value=True)
        self.window.confirm = Mock(return_value=False)
        self.addCleanup(self.close_window, self.window)
        self.window.root.update()

    def close_window(self, window):
        window.root.destroy()
        self.window = None

    def buttons(self):
        window = self.window
        window.root.update()
        return [str(item.cget("text")) for item in (window.primary, window.secondary, window.back) if item.winfo_ismapped()]

    def press(self, title):
        window = self.window
        next(item for item in (window.primary, window.secondary, window.back)
             if item.winfo_ismapped() and str(item.cget("text")) == title).invoke()
        deadline = time.monotonic() + 20
        while window.busy and time.monotonic() < deadline:
            window.root.update()
            time.sleep(0.01)
        self.assertFalse(window.busy)
        return str(window.message.cget("text"))

    def publish(self, revision):
        first = catalog.PROJECTS[0]
        newer = catalog.Project(first.name, first.repo, first.outcome, first.summary, first.website,
                                package=self.page(revision))
        catalog.PROJECTS = (newer, *catalog.PROJECTS[1:])
        self.window.show()

    def test_each_state_offers_the_right_buttons(self):
        self.assertEqual(self.buttons(), ["Open website", "Install offline copy"])
        self.press("Open website")
        self.opened.assert_called_once_with("https://example.invalid/", self.system)
        self.assertIn("ready", self.press("Install offline copy"))
        self.opened.assert_called_with(self.folder / "app/index.html", self.system)
        self.assertEqual(self.buttons(), ["Open website", "Open offline copy"])
        self.publish(2)
        self.assertEqual(self.buttons(), ["Open website", "Open offline copy", "Update offline copy"])
        self.assertIn("v1.0.0", self.press("Open offline copy"))
        self.assertIn("v2.0.0", self.press("Update offline copy"))
        self.assertEqual(self.buttons(), ["Open website", "Open offline copy", "Go back a version"])
        self.assertIn("Went back to v1.0.0", self.press("Go back a version"))
        self.window.select("Guide")
        self.assertEqual(self.buttons(), ["Open setup guide"])

    def test_errors_stay_visible_and_the_window_recovers(self):
        url = self.page(1).targets["any"].files[0].url
        self.server.files[url] = InstallError("GitHub could not be reached.")
        self.assertIn("could not be reached", self.press("Install offline copy"))
        self.server.files[url] = RuntimeError("surprise")
        self.assertIn("surprise", self.press("Install offline copy"))
        self.server.files[url] = b"page 1"
        self.assertIn("ready", self.press("Install offline copy"))

    def test_changed_files_are_replaced_only_after_a_yes(self):
        self.press("Install offline copy")
        page = self.folder / "app/index.html"
        page.write_bytes(b"mine")
        self.assertIn("was changed", self.press("Open offline copy"))
        self.assertEqual(page.read_bytes(), b"mine")
        self.window.confirm.return_value = True
        self.assertIn("Your changed copy is in", self.press("Open offline copy"))
        self.assertEqual(page.read_bytes(), b"page 1")

    def test_shows_the_address_when_nothing_opens(self):
        self.opened.return_value = False
        self.assertIn("https://example.invalid/", self.press("Open website"))
        self.assertIn("index.html", self.press("Install offline copy"))

    def test_the_worker_does_not_keep_a_closed_window_alive(self):
        started, finish = threading.Event(), threading.Event()

        def fetch(*_arguments):
            started.set()
            finish.wait(20)
            raise InstallError("closed")

        self.store.fetch = fetch
        window = installer.Window(self.store, self.system, self.architecture)
        window.work("install")
        self.assertTrue(started.wait(20))
        window.root.destroy()
        reference = weakref.ref(window)
        del window
        gc.collect()
        self.assertIsNone(reference())
        finish.set()

    def test_opens_on_a_requested_project(self):
        self.open_window(catalog.PROJECTS[1])
        self.assertEqual(self.buttons(), ["Open setup guide"])


class MessageTests(unittest.TestCase):
    def test_explains_system_errors(self):
        self.assertIn("disk is full", installer.explain(OSError(errno.ENOSPC, "x")))
        self.assertIn("cannot write", installer.explain(PermissionError(errno.EACCES, "x", "/data")))
        self.assertEqual(installer.explain(ModifiedError("changed")), "changed")


if __name__ == "__main__":
    unittest.main()
