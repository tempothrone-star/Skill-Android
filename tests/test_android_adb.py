import importlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
from unittest import TestCase, mock


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
android = importlib.import_module("android_adb")
host = importlib.import_module("host_tools")
SERVICE = "adb-MYPHONE-abc" + android.SERVICE_SUFFIX
OLD_ENDPOINT = "192.168.1.5:32001"
NEW_ENDPOINT = "192.168.1.8:33001"


class FakeAdb:
    def __init__(self):
        self.transports = {OLD_ENDPOINT: (1, "device", "MYPHONE")}
        self.services = f"adb-MYPHONE-abc\t_adb-tls-connect._tcp.\t{OLD_ENDPOINT}"
        self.calls = []

    def __call__(self, binary, *args):
        self.calls.append(args)
        if args == ("devices", "-l"):
            return "List of devices attached\n" + "\n".join(
                f"{serial}\t{state} model:Fake transport_id:{transport_id}"
                for serial, (transport_id, state, _) in self.transports.items()
            )
        if args == ("mdns", "services"):
            return self.services
        if args == ("connect", SERVICE):
            self.transports[SERVICE] = (7, "device", "MYPHONE")
            return f"connected to {SERVICE}"
        if args == ("connect", OLD_ENDPOINT):
            self.transports[OLD_ENDPOINT] = (8, "device", "MYPHONE")
            return f"connected to {OLD_ENDPOINT}"
        if args[0] == "-t" and args[2:] == ("shell", "getprop", "ro.serialno"):
            return next(row[2] for row in self.transports.values() if row[0] == int(args[1]))
        raise AssertionError(args)


class RegistryTests(TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.database = android.open_registry(self.directory)
        self.addCleanup(self.database.close)
        self.adb = FakeAdb()
        adb = mock.patch.object(android, "adb", self.adb)
        found = mock.patch.object(android, "find_adb", return_value="adb")
        wait = mock.patch.object(android.time, "sleep")
        for patch in (adb, found, wait):
            patch.start()
            self.addCleanup(patch.stop)

    def invoke(self, command, serial=None, **kwargs):
        args = SimpleNamespace(command=command, alias="my-phone", adb=None, serial=serial, **kwargs)
        return android.run(args, self.database)

    def test_reconnects_only_saved_tls_service_after_port_changes(self):
        self.assertEqual(self.invoke("enroll", OLD_ENDPOINT)["service"], SERVICE)
        self.adb.transports = {"OTHER": (3, "device", "OTHER")}
        self.adb.services = (
            "adb-OTHER-xyz\t_adb-tls-connect._tcp\t192.168.1.9:40000\n"
            "adb-MYPHONE-abc\t_adb-tls-pairing._tcp\t192.168.1.8:44000\n"
            f"adb-MYPHONE-abc\t_adb-tls-connect._tcp\t{NEW_ENDPOINT}"
        )
        self.assertEqual(self.invoke("resolve")["transport_id"], 7)
        self.assertEqual([call for call in self.adb.calls if call[0] == "connect"], [("connect", SERVICE)])
        self.assertNotIn(("-t", "3", "shell", "getprop", "ro.serialno"), self.adb.calls)

    def test_unknown_and_ambiguous_discovery_never_connect(self):
        self.invoke("enroll", OLD_ENDPOINT)
        self.adb.transports = {SERVICE: (4, "offline", "MYPHONE")}
        self.adb.services = "adb-OTHER-xyz\t_adb-tls-connect._tcp\t192.168.1.9:40000"
        with self.assertRaisesRegex(android.AdbError, "No matching live transport"):
            self.invoke("resolve")
        self.adb.services = "\n".join(
            f"adb-MYPHONE-abc\t_adb-tls-connect._tcp\t{endpoint}" for endpoint in (OLD_ENDPOINT, NEW_ENDPOINT)
        )
        with self.assertRaisesRegex(android.AdbError, "multiple endpoints"):
            self.invoke("resolve")
        self.assertFalse(any(call[0] == "connect" for call in self.adb.calls))

    def test_startup_reconnect_uses_only_the_saved_legacy_endpoint(self):
        self.adb.services = ""
        self.invoke("enroll", OLD_ENDPOINT)
        self.adb.transports.clear()  # The new ADB server has no connected transports yet.
        result = self.invoke("reconnect", watch=False)
        self.assertEqual(result["transport_id"], 8)
        self.assertEqual([call for call in self.adb.calls if call[0] == "connect"], [("connect", OLD_ENDPOINT)])

    def test_startup_watch_stops_on_an_identity_mismatch(self):
        self.invoke("enroll", OLD_ENDPOINT)
        self.adb.transports[OLD_ENDPOINT] = (1, "device", "OTHER")
        with self.assertRaises(android.DeviceIdentityError):
            self.invoke("reconnect", watch=True)

    def test_unrecognized_or_public_endpoints_are_ineligible_for_startup(self):
        for address in ("8.8.8.8:5555", "example.test:5555", "192.168.1.23:70000", "USB-SERIAL"):
            with self.subTest(address=address):
                self.assertIsNone(android.local_endpoint(address))

    def test_usb_fallback_checks_identity_and_preserves_saved_service(self):
        self.invoke("enroll", OLD_ENDPOINT)
        self.adb.transports = {"MYPHONE": (8, "device", "MYPHONE"), "OTHER": (9, "device", "OTHER")}
        with self.assertRaisesRegex(android.AdbError, "different device"):
            self.invoke("resolve", "OTHER")
        with self.assertRaisesRegex(android.AdbError, "different device"):
            self.invoke("enroll", "OTHER")
        self.assertEqual(self.invoke("resolve", "MYPHONE")["transport_id"], 8)
        self.assertEqual(self.invoke("enroll", "MYPHONE")["service"], SERVICE)
        self.assertTrue(self.invoke("forget")["forgotten"])
        self.assertEqual(self.invoke("list"), [])

    def test_screenshot_writes_bytes_to_a_new_file(self):
        self.invoke("enroll", OLD_ENDPOINT)
        png = b"\x89PNG\r\n\x1a\nrest-of-binary-fixture"
        result = subprocess.CompletedProcess([], 0, png, b"")
        path = self.directory / "test shot.png"
        with mock.patch.object(android.subprocess, "run", return_value=result) as execute:
            self.assertEqual(self.invoke("screenshot", path=path)["png"], str(path.resolve()))
            self.assertEqual(execute.call_args.args[0], ["adb", "-t", "1", "exec-out", "screencap", "-p"])
            with self.assertRaises(FileExistsError):
                self.invoke("screenshot", path=path)
        self.assertEqual(path.read_bytes(), png)


class HostToolsTests(TestCase):
    def test_doctor_reports_device_states_and_wifi_fixes(self):
        replies = (
            "Android Debug Bridge version 1.0.41\nVersion 34.0.4",
            "List of devices attached\nabc unauthorized\nxyz no permissions\n",
            "List of discovered mdns services\nabc\t_adb-tls-pairing._tcp\t192.168.1.5:41211",
        )
        with mock.patch.object(host, "adb", side_effect=replies):
            report = host.doctor("adb", "wifi")
        self.assertEqual(report["states"]["unauthorized"], 1)
        self.assertEqual(report["states"]["no_permissions"], 1)
        self.assertEqual(report["tls_connect_services"], 0)
        self.assertTrue(any("37+" in fix for fix in report["fixes"]))
        self.assertNotIn("192.168.1.5", str(report))

    def test_bridge_uses_only_one_configured_host_with_strict_checking(self):
        with mock.patch.object(host.shutil, "which", return_value="ssh"), mock.patch.object(
            host, "capture", return_value="List of devices attached\nMYPHONE device"
        ) as capture:
            report = host.bridge_check("android-host")
            command = capture.call_args.args[0]
            self.assertIn("StrictHostKeyChecking=yes", command)
            self.assertEqual(command[-5:], ["--", "android-host", "adb", "devices", "-l"])
            self.assertEqual(report["states"]["device"], 1)
            self.assertNotIn("MYPHONE", str(report))
            with self.assertRaises(host.AdbError):
                host.bridge_check("-oProxyCommand=other")
            capture.assert_called_once()

    def test_cli_list_works_without_adb(self):
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(
                [sys.executable, str(SCRIPTS / "android_adb.py"), "--state-dir", directory, "list"],
                check=True, capture_output=True, text=True, timeout=10,
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            )
        self.assertEqual(result.stdout.strip(), "[]")
