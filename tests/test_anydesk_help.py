from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import anydesk_help


class AnyDeskHelpTests(unittest.TestCase):
    now = 1_800_000_000
    request = {"type": "skill-android-anydesk", "version": 1, "created_at": now - 10,
               "phone_id": "123456789", "helper_id": "2345678900"}

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.source = Path(directory.name) / "support-request.txt"

    def write_request(self, **changes):
        self.source.write_text(json.dumps({**self.request, **changes}), encoding="utf-8")

    def test_reader_checks_ids_version_and_time(self):
        self.write_request()
        self.assertEqual(anydesk_help.read_request(str(self.source), self.now), self.request)
        for change in ({"created_at": self.now - 600}, {"created_at": self.now + 61},
                       {"created_at": "1800000000"}, {"version": True},
                       {"phone_id": "--with-password"}, {"helper_id": self.request["phone_id"]},
                       {"phone_id": "１２３４５６７８９"}, {"extra": "anything"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.write_request(**change)
                anydesk_help.read_request(str(self.source), self.now)
        self.source.write_bytes(b"x" * 1025)
        with self.assertRaisesRegex(ValueError, "too large"):
            anydesk_help.read_request(str(self.source), self.now)
        self.source.write_bytes(b"[" * 1010)
        with self.assertRaises(ValueError):
            anydesk_help.read_request(str(self.source), self.now)
        canonical = json.dumps(self.request)
        self.source.write_text(canonical.replace('"version": 1', '"version": 2, "version": 1'), encoding="utf-8")
        with self.assertRaises(ValueError):
            anydesk_help.read_request(str(self.source), self.now)

    def test_doctor_reports_environment_and_checks_the_request_privately(self):
        self.write_request()
        responses = {"--version": "9.1", "--get-status": "Offline", "--get-id": "2345678901"}
        with patch.object(anydesk_help, "desktop_context", return_value="wsl-headless"), \
                patch.object(anydesk_help, "find_client", return_value=Path("anydesk")), \
                patch.object(anydesk_help, "client_query", side_effect=lambda _, flag: responses[flag]), \
                patch.object(anydesk_help.time, "time", return_value=self.now):
            report = anydesk_help.doctor_report(None, False, str(self.source))
            self.assertTrue(report["download_url"].endswith("/windows"))
            self.assertEqual(report["request"], {"valid": True, "helper_matches": False, "seconds_left": 590})
            self.assertEqual({entry["code"] for entry in report["findings"]},
                             {"desktop_required", "client_offline", "caller_id_mismatch"})
            private_output = json.dumps(report)
            for identity in ("123456789", "2345678900", "2345678901"):
                self.assertNotIn(identity, private_output)
            self.assertEqual(anydesk_help.doctor_report(None, True, None)["helper_id"], "2345678901")

    def test_offline_review_does_not_find_or_launch_a_client(self):
        self.write_request()
        args = ["anydesk_help", "review", "--offline", "--request", str(self.source)]
        with patch.object(sys, "argv", args), patch.object(anydesk_help, "find_client") as find, \
                patch.object(anydesk_help.time, "time", return_value=self.now), redirect_stdout(io.StringIO()) as output:
            anydesk_help.main()
        find.assert_not_called()
        self.assertEqual(json.loads(output.getvalue()),
                         {"phone_suffix": "6789", "helper_matches": None, "seconds_left": 590})

    def test_review_and_explicit_connect_check_locally_reported_id(self):
        self.write_request()
        client = Path("AnyDesk")
        common = ["--request", str(self.source)]
        with patch.object(anydesk_help, "find_client", return_value=client), \
                patch.object(anydesk_help, "client_query") as query, \
                patch.object(anydesk_help, "launch") as launch, \
                patch.object(anydesk_help.time, "time", return_value=self.now), \
                redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            query.return_value = "234 567 8900"
            with patch.object(sys, "argv", ["anydesk_help", "review", *common]):
                anydesk_help.main()
            launch.assert_not_called()
            with patch.object(sys, "argv", ["anydesk_help", "connect", *common, "--confirm-phone", "123456789"]):
                anydesk_help.main()
                launch.assert_called_once_with(client, "123456789")
                launch.reset_mock()
                query.return_value = "2345678901"
                with self.assertRaises(SystemExit):
                    anydesk_help.main()
                launch.assert_not_called()
            query.return_value = "2345678900"
            with patch.object(sys, "argv", ["anydesk_help", "connect", *common, "--confirm-phone", "123456788"]):
                with self.assertRaises(SystemExit):
                    anydesk_help.main()
                launch.assert_not_called()

    def test_native_launcher_uses_only_the_numeric_target(self):
        with patch.object(anydesk_help.sys, "platform", "linux"), patch.object(anydesk_help.subprocess, "Popen") as start:
            start.return_value.wait.return_value = 0
            anydesk_help.launch(Path("AnyDesk executable"), "123456789")
            self.assertEqual(start.call_args.args[0], ["AnyDesk executable", "123456789"])
            start.return_value.wait.return_value = 2
            with self.assertRaisesRegex(ValueError, "exited with status 2"):
                anydesk_help.launch(Path("AnyDesk executable"), "123456789")
        app = Path.cwd() / "AnyDesk.app"
        with patch.object(anydesk_help.sys, "platform", "darwin"), patch.object(anydesk_help.subprocess, "run") as start:
            anydesk_help.launch(app / "Contents/MacOS/AnyDesk", "123456789")
            self.assertEqual(start.call_args.args[0], ["/usr/bin/open", "-a", str(app.resolve()), "anydesk:123456789"])

    def test_connect_distinguishes_offline_client_from_a_handoff(self):
        self.write_request()
        responses = {"--get-status": "Offline", "--get-id": self.request["helper_id"]}
        args = ["anydesk_help", "connect", "--request", str(self.source), "--confirm-phone", self.request["phone_id"], "--json"]
        with patch.object(sys, "argv", args), patch.object(anydesk_help, "find_client", return_value=Path("anydesk")), \
                patch.object(anydesk_help, "client_query", side_effect=lambda _, flag: responses[flag]), \
                patch.object(anydesk_help, "launch") as launch, patch.object(anydesk_help.time, "time", return_value=self.now), \
                redirect_stdout(io.StringIO()) as output, redirect_stderr(io.StringIO()) as error:
            with self.assertRaises(SystemExit):
                anydesk_help.main()
            launch.assert_not_called()
            self.assertIn("offline", error.getvalue())
            responses["--get-status"] = "Online"
            anydesk_help.main()
            launch.assert_called_once_with(Path("anydesk"), self.request["phone_id"])
        self.assertEqual(json.loads(output.getvalue()),
                         {"state": "handed_to_client", "phone_approval": "unverified"})
