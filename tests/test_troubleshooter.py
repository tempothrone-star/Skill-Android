import importlib
from pathlib import Path
import sqlite3
import sys
import tempfile
from unittest import TestCase, mock


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
host = importlib.import_module("host_tools")
debug = importlib.import_module("troubleshooter")


class TroubleshooterTests(TestCase):
    def test_endpoint_accepts_one_local_ip_and_rejects_public_hosts(self):
        self.assertEqual(debug.local_endpoint("192.168.4.12:43210"), ("192.168.4.12", 43210))
        self.assertEqual(debug.local_endpoint("[::1]:43210"), ("::1", 43210))
        for address in ("example.org:443", "8.8.8.8:443", "0.0.0.0:43210", "192.168.4.12:65536"):
            with self.assertRaises(host.AdbError):
                debug.local_endpoint(address)

    def test_tcp_probe_reports_refused_or_reachable_without_sending_adb_commands(self):
        with mock.patch.object(debug.socket, "create_connection", side_effect=ConnectionRefusedError):
            self.assertEqual(debug.probe_endpoint(("192.168.0.10", 43210)), "connection_refused")
        with mock.patch.object(debug.socket, "create_connection") as connect:
            self.assertEqual(debug.probe_endpoint(("192.168.0.10", 43210)), "tcp_reachable")
            connect.assert_called_once_with(("192.168.0.10", 43210), timeout=3)
            connect.return_value.sendall.assert_not_called()

    def test_reads_alias_metadata_without_exposing_serials_or_creating_a_registry(self):
        with tempfile.TemporaryDirectory() as directory:
            state_dir = Path(directory)
            self.assertEqual(debug.registered_alias(state_dir, "phone"), {"state": "registry_missing"})
            self.assertFalse(list(state_dir.iterdir()))
            connection = sqlite3.connect(state_dir / "devices.sqlite3")
            try:
                with connection:
                    connection.execute("CREATE TABLE devices (alias TEXT, adb_serial TEXT, service TEXT)")
                    connection.execute("INSERT INTO devices VALUES (?, ?, ?)", ("phone", "192.168.0.10:39000", None))
            finally:
                connection.close()
            found = debug.registered_alias(state_dir, "phone")
            self.assertEqual(found, {"state": "registered", "saved_transport": "direct_tcp", "saved_service": False})

    def test_healthy_direct_tcp_is_distinct_from_missing_wifi_discovery(self):
        evidence = {"states": {"device": 1}, "transports": {"direct_tcp": 1}, "tls_connect_services": 0}
        before = {"os": "Linux", "wsl": False, "windows_adb_from_wsl": False, "container_detected": False}
        with mock.patch.object(debug, "adb_candidates", return_value=iter(["/opt/adb"])), \
                mock.patch.object(debug, "doctor", return_value=evidence), \
                mock.patch.object(debug, "host_environment", return_value=before), \
                mock.patch.object(debug, "server_backends", return_value={}) as backends:
            report = debug.troubleshoot(None, "wifi", Path("."))
        backends.assert_called_once_with("/opt/adb")
        self.assertIn("direct TCP transport is connected", " ".join(report["findings"]))
        self.assertNotIn("No wireless debugging service was discovered", " ".join(report["findings"]))

    def test_wsl_translates_an_explicit_windows_executable_and_a_host_file(self):
        exe = r"C:\Android SDK\platform-tools\adb.exe"
        with mock.patch.object(host, "is_wsl", return_value=True), \
                mock.patch.object(host.shutil, "which", return_value="wslpath"), \
                mock.patch.object(host, "capture", return_value="/mnt/c/Android SDK/platform-tools/adb.exe") as convert:
            translated = host.host_path(exe)
            self.assertEqual(translated.name, "adb.exe")
            convert.assert_called_once_with(["wslpath", "-u", exe])
        mapped = r"C:\Users\Me\App test.apk"
        with mock.patch.object(host, "is_wsl", return_value=True), \
                mock.patch.object(host.shutil, "which", return_value="wslpath"), \
                mock.patch.object(host, "capture", return_value=mapped) as convert:
            self.assertEqual(host.android_client_path("adb.exe", "/mnt/c/Users/Me/App test.apk"), mapped)
            self.assertEqual(convert.call_args.args[0][:2], ["wslpath", "-w"])
