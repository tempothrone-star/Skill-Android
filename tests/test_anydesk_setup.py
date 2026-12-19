import hashlib
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import anydesk_setup


class AnyDeskSetupTests(TestCase):
    def test_linux_prefers_the_package_architecture_over_the_kernel(self):
        package_info = mock.Mock(stdout="armhf\n")
        with mock.patch.object(anydesk_setup.shutil, "which", return_value="/usr/bin/dpkg"), mock.patch.object(
            anydesk_setup.subprocess, "run", return_value=package_info
        ):
            self.assertEqual(anydesk_setup.local_architecture("raspberry-pi"), "armhf")

    def test_wsl_selects_the_native_windows_package(self):
        with mock.patch.object(anydesk_setup, "desktop_context", return_value="wsl-headless"), mock.patch.object(
            anydesk_setup.platform, "machine", return_value="x86_64"
        ), mock.patch.object(anydesk_setup, "find_client") as find:
            plan = anydesk_setup.setup_plan("auto", None, "auto", None)
        find.assert_not_called()
        self.assertEqual(plan["target"], "windows")
        self.assertEqual(plan["architecture"], "amd64")
        self.assertEqual(plan["package_format"], "exe")
        self.assertIn("native Windows", plan["steps"][0])

    def test_manual_targets_and_cross_architecture_plan(self):
        with mock.patch.object(anydesk_setup, "detect_target", return_value="linux"):
            mobile = anydesk_setup.setup_plan("android", None, "auto", None)
            unsupported = anydesk_setup.setup_plan("other", None, "auto", None)
            mac = anydesk_setup.setup_plan("macos", "aarch64", "auto", None)
        self.assertIsNone(mobile["package_format"])
        self.assertTrue(mobile["download_page"].endswith("/android"))
        self.assertIsNone(unsupported["package_format"])
        self.assertEqual(mac["architecture"], "arm64")
        self.assertEqual(mac["package_format"], "dmg")

    def test_catalog_matches_os_architecture_and_package_format(self):
        plan = {"target": "linux", "architecture": "amd64", "package_format": "deb",
                "download_page": anydesk_setup.PAGES + "/linux"}
        root = "https://download.anydesk.com"
        urls = [f"{root}/linux/anydesk_8.9.0-1_amd64.deb",
                f"{root}/linux/anydesk_8.10.0-1_amd64.deb",
                f"{root}/linux/anydesk_8.10.0-2_amd64.deb",
                f"{root}/rpi/anydesk_9.1.0-1_arm64.deb",
                f"{root}/linux/anydesk_9.1.0-1_x86_64.rpm",
                "https://download.anydesk.com.example.org/linux/anydesk_10.1.0-1_amd64.deb",
                f"{root}/linux/anydesk_11.1.0-1_amd64.deb?custom=true"]
        page = "".join(f'<a href="{url}">Download</a>' for url in urls)
        self.assertEqual(anydesk_setup.catalog_package(plan, page), urls[2])
        self.assertEqual(anydesk_setup.catalog_package({**plan, "architecture": "arm64"}, page), urls[3])
        switching = {**plan, "target": "raspberry-pi", "architecture": "arm64", "package_format": "portable"}
        with self.assertRaisesRegex(ValueError, "No matching official package"):
            anydesk_setup.catalog_package(switching, page)

    def test_download_checks_file_format_and_preserves_existing_files(self):
        plan = {"target": "windows", "package_format": "exe", "steps": []}
        installer = b"MZtest file"
        with TemporaryDirectory() as temporary:
            directory = Path(temporary)
            with mock.patch.object(anydesk_setup, "read_vendor", return_value=b"<!doctype html>"):
                with self.assertRaisesRegex(ValueError, "installer format"):
                    anydesk_setup.download_package(plan, directory)
                self.assertEqual(list(directory.iterdir()), [])
            with mock.patch.object(anydesk_setup, "read_vendor", return_value=installer) as read:
                result = anydesk_setup.download_package(plan, directory)
                self.assertEqual(result["sha256"], hashlib.sha256(installer).hexdigest())
                self.assertEqual(Path(result["file"]).read_bytes(), installer)
                read.assert_called_once_with("https://download.anydesk.com/AnyDesk.exe", {anydesk_setup.VENDOR},
                                             anydesk_setup.MAX_INSTALLER)
                with self.assertRaises(FileExistsError):
                    anydesk_setup.download_package(plan, directory)
                self.assertEqual(read.call_count, 1)
                self.assertEqual(Path(result["file"]).read_bytes(), installer)

    def test_untrusted_redirect_is_rejected(self):
        redirect = anydesk_setup.VendorRedirect({anydesk_setup.VENDOR})
        for url in ("http://download.anydesk.com/anydesk.exe", "https://download.anydesk.com.example.org/pkg",
                    "https://download.anydesk.com@other.net/pkg"):
            with self.subTest(url=url), self.assertRaisesRegex(ValueError, "unexpected host"):
                redirect.redirect_request(None, None, 302, "", None, url)

    def test_open_client_starts_without_a_session_target(self):
        client = Path("trusted client")
        with mock.patch.object(anydesk_setup, "detect_target", return_value="linux"), mock.patch.object(
            anydesk_setup, "desktop_context", return_value="x11"
        ), mock.patch.object(anydesk_setup, "find_client", return_value=client), mock.patch.object(
            anydesk_setup, "launch"
        ) as launch:
            anydesk_setup.open_client(client)
        launch.assert_called_once_with(client)
