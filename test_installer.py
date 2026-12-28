import concurrent.futures
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, Mock, patch

import installer


PAYLOAD = b"<!doctype html><title>Fixture</title>"


class InstallTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.release = installer.StaticRelease(
            "preview-fixture", "https://example.invalid/index.html",
            len(PAYLOAD), hashlib.sha256(PAYLOAD).hexdigest(),
        )
        self.destination = self.root / "Waypoint" / "preview-fixture" / "index.html"
        patcher = patch.object(installer, "WAYPOINT", self.release)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_install_and_reopen_offline(self):
        download = Mock(return_value=PAYLOAD)
        self.assertEqual(installer.install_waypoint(self.root, download), self.destination)
        self.assertEqual(self.destination.read_bytes(), PAYLOAD)
        self.assertEqual(installer.install_waypoint(self.root, download), self.destination)
        download.assert_called_once_with(self.release)

    def test_reject_same_size_changed_content(self):
        with self.assertRaisesRegex(installer.InstallError, "SHA-256"):
            installer.install_waypoint(self.root, lambda release: b"x" * len(PAYLOAD))
        self.assertFalse(self.destination.exists())

    def test_reject_extra_bytes(self):
        with self.assertRaises(installer.InstallError):
            installer.install_waypoint(self.root, lambda release: PAYLOAD + b"x")
        self.assertFalse(self.destination.exists())

    def test_failed_fetch_is_retryable(self):
        with self.assertRaises(TimeoutError):
            installer.install_waypoint(self.root, Mock(side_effect=TimeoutError))
        self.assertFalse(self.destination.exists())
        self.assertEqual(installer.install_waypoint(self.root, Mock(return_value=PAYLOAD)), self.destination)

    def test_preserve_a_modified_installation(self):
        self.destination.parent.mkdir(parents=True)
        self.destination.write_bytes(b"custom")
        fetch = Mock()
        with self.assertRaisesRegex(installer.InstallError, "Move it aside"):
            installer.install_waypoint(self.root, fetch)
        self.assertEqual(self.destination.read_bytes(), b"custom")
        fetch.assert_not_called()

    def test_concurrent_install_publishes_one_complete_file(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: installer.install_waypoint(
                self.root, lambda release: PAYLOAD), range(8)))
        self.assertEqual(results, [self.destination] * 8)
        self.assertEqual(list(self.destination.parent.iterdir()), [self.destination])
        self.assertEqual(self.destination.read_bytes(), PAYLOAD)

    def test_fetch_bounds_the_response_and_does_not_follow_redirects(self):
        opener = MagicMock()
        response = opener.open.return_value.__enter__.return_value
        response.read.return_value = PAYLOAD
        with patch.object(installer, "build_opener", return_value=opener) as factory:
            self.assertEqual(installer.fetch_release(self.release), PAYLOAD)
        self.assertIsInstance(factory.call_args.args[0], installer.NoRedirect)
        response.read.assert_called_once_with(len(PAYLOAD) + 1)


class PlatformTests(unittest.TestCase):
    def test_matches_common_os_and_cpu_names(self):
        for name, machine, expected in (
            ("Windows", "AMD64", ("windows", "x64")),
            ("Darwin", "arm64", ("macos", "arm64")),
            ("Darwin", "x86_64", ("macos", "x64")),
            ("Linux", "aarch64", ("linux", "arm64")),
            ("Linux", "x86_64", ("linux", "x64")),
            ("FreeBSD", "other", ("unsupported", "unknown")),
        ):
            with self.subTest(name=name, machine=machine):
                with patch.object(installer.platform, "system", return_value=name):
                    with patch.object(installer.platform, "machine", return_value=machine):
                        self.assertEqual(installer.detect_platform(), expected)

    def test_user_storage_defaults(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            with patch.object(installer.Path, "home", return_value=home), patch.dict(
                installer.os.environ, {"XDG_DATA_HOME": "relative", "LOCALAPPDATA": str(home / "local")}
            ):
                self.assertEqual(installer.data_home("linux"), home / ".local/share/portfolio-install")
                self.assertEqual(installer.data_home("windows"), home / "local/Portfolio Install")
                self.assertEqual(installer.data_home("macos"), home / "Library/Application Support/Portfolio Install")
