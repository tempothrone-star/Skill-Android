import base64
import contextlib
import hashlib
import importlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
from unittest import TestCase, mock, skipUnless


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
bridge = importlib.import_module("remote_bridge")
PROOF = "b" * 64
POSIX = os.name == "posix"


def config(**extra):
    return {"host": "100.90.12.34", "user": "androidbridge", "identity_file": "client key",
            "fingerprint": "SHA256:abc", **extra}


def png(width=1080, height=2400):
    from PIL import Image
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), (30, 90, 160)).save(buffer, "PNG")
    return buffer.getvalue()


@skipUnless(POSIX, "SSH connection reuse is POSIX-only")
class ConnectionReuseTests(TestCase):
    def setUp(self):
        # Keep the socket folder short: macOS temp folders alone can exceed the Unix socket path limit.
        self.root = tempfile.TemporaryDirectory(dir="/tmp")
        self.addCleanup(self.root.cleanup)
        self.directory = Path(self.root.name) / "m"
        self.key = Path(self.root.name) / "client key"
        self.key.write_text("initial identity")

    def reuse_config(self, **extra):
        return config(**{"identity_file": str(self.key), "multiplex": True, **extra})

    def test_socket_paths_longer_than_the_unix_limit_are_refused(self):
        long_folder = Path(self.root.name) / ("d" * 60)
        with mock.patch.object(bridge, "mux_directory", return_value=long_folder):
            with self.assertRaisesRegex(bridge.AdbError, "short, plain"):
                bridge.control_path(self.reuse_config())

    def test_reuse_is_off_by_default_and_changes_nothing(self):
        self.assertIsNone(bridge.control_path(config()))
        self.assertEqual(bridge.multiplex_options(config()), [])
        self.assertIsNone(bridge.control_path(config(multiplex=False)))
        self.assertIsNone(bridge.control_path(config(multiplex="yes")))

    def test_enabled_reuse_uses_a_private_socket_bound_to_the_pinned_identity(self):
        with mock.patch.object(bridge, "mux_directory", return_value=self.directory):
            first = bridge.control_path(self.reuse_config())
            rotated_host = bridge.control_path(self.reuse_config(fingerprint="SHA256:other"))
            options = bridge.multiplex_options(self.reuse_config(multiplex_seconds=30))
            rotated = self.key.with_name("replacement")
            rotated.write_text("replacement identity")
            rotated.replace(self.key)
            rotated_client = bridge.control_path(self.reuse_config())
            self.key.unlink()
            with self.assertRaisesRegex(bridge.AdbError, "existing SSH identity"):
                bridge.control_path(self.reuse_config())
        self.assertEqual(len({first, rotated_host, rotated_client}), 3)
        self.assertEqual(self.directory.stat().st_mode & 0o777, 0o700)
        self.assertEqual(options, ["-o", "ControlMaster=auto", "-o", f"ControlPath={first}", "-o", "ControlPersist=30"])

    def test_ssh_command_still_ends_with_the_constant_remote_command(self):
        with mock.patch.object(bridge.shutil, "which", return_value="ssh"), \
                mock.patch.object(bridge, "mux_directory", return_value=self.directory):
            args = bridge.ssh_command(self.reuse_config(), Path("known hosts"))
        self.assertIn("ControlMaster=auto", args)
        self.assertIn("StrictHostKeyChecking=yes", args)
        self.assertEqual(args[-2:], ["100.90.12.34", bridge.SSH_COMMAND])

    def test_unsafe_socket_folders_and_timers_are_refused(self):
        self.directory.mkdir(mode=0o755)
        os.chmod(self.directory, 0o755)
        with mock.patch.object(bridge, "mux_directory", return_value=self.directory):
            with self.assertRaisesRegex(bridge.AdbError, "private directory"):
                bridge.control_path(self.reuse_config())
        os.chmod(self.directory, 0o700)
        with mock.patch.object(bridge, "mux_directory", return_value=self.directory):
            for seconds in (5, 601, "60", True):
                with self.assertRaisesRegex(bridge.AdbError, "multiplex_seconds"):
                    bridge.multiplex_options(self.reuse_config(multiplex_seconds=seconds))

    def test_reuse_stays_off_where_the_platform_cannot_share_connections(self):
        with mock.patch.object(bridge, "mux_supported", return_value=False):
            self.assertIsNone(bridge.control_path(config(multiplex=True)))

    def _client_config(self, **extra):
        public = b"\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20" + b"a" * 32
        key = Path(self.root.name) / "host.pub"
        key.write_text("ssh-ed25519 " + base64.b64encode(public).decode(), encoding="ascii")
        fingerprint = "SHA256:" + base64.b64encode(hashlib.sha256(public).digest()).decode().rstrip("=")
        return self.reuse_config(host_key_file=str(key), fingerprint=fingerprint, **extra)

    def test_a_stale_shared_connection_is_retried_once_for_read_only_actions(self):
        stale = SimpleNamespace(returncode=255, stdout=b"", stderr=b"mux_client_request_session: read from master failed")
        good = SimpleNamespace(returncode=0, stdout=json.dumps({"version": 2, "ready": True}).encode(), stderr=b"")
        with mock.patch.object(bridge.shutil, "which", return_value="ssh"), \
                mock.patch.object(bridge, "mux_directory", return_value=self.directory), \
                mock.patch.object(bridge, "disconnect") as drop, \
                mock.patch.object(bridge.subprocess, "run", side_effect=[stale, good]) as run:
            response = bridge.client(self._client_config(), {"action": "inspect"})
        self.assertTrue(response["ready"])
        self.assertEqual(run.call_count, 2)
        drop.assert_called_once()

    def test_a_tap_is_never_repeated_after_a_connection_failure(self):
        stale = SimpleNamespace(returncode=255, stdout=b"", stderr=b"mux_client_request_session: read from master failed")
        with mock.patch.object(bridge.shutil, "which", return_value="ssh"), \
                mock.patch.object(bridge, "mux_directory", return_value=self.directory), \
                mock.patch.object(bridge, "disconnect") as drop, \
                mock.patch.object(bridge.subprocess, "run", return_value=stale) as run:
            with self.assertRaisesRegex(bridge.AdbError, "could not complete"):
                bridge.client(self._client_config(), {"action": "tap", "id": "com.example.app:id/open"})
        self.assertEqual(run.call_count, 1)
        drop.assert_not_called()

    def test_disconnect_reports_state_and_is_a_noop_when_reuse_is_off(self):
        self.assertFalse(bridge.disconnect(config())["disconnected"])
        with mock.patch.object(bridge.shutil, "which", return_value="ssh"), \
                mock.patch.object(bridge, "mux_directory", return_value=self.directory), \
                mock.patch.object(bridge.subprocess, "run", return_value=SimpleNamespace(returncode=0)) as run:
            self.assertTrue(bridge.disconnect(self.reuse_config())["disconnected"])
        self.assertIn("exit", run.call_args[0][0])


class ScreenshotOptionTests(TestCase):
    common = {"version": 2, "proof": PROOF, "device": "my-phone", "action": "screenshot"}

    def parse(self, **extra):
        return bridge.parse_request(io.BytesIO(json.dumps({**self.common, **extra}).encode()))

    def test_plain_screenshot_requests_keep_the_old_shape(self):
        self.assertEqual(self.parse(), ("screenshot", None, "my-phone", PROOF))

    def test_bounded_options_are_accepted(self):
        self.assertEqual(self.parse(max_width=720, format="jpeg")[1], {"max_width": 720, "format": "jpeg"})
        self.assertEqual(self.parse(format="png")[1], {"format": "png"})

    def test_unbounded_or_unknown_options_are_refused(self):
        for extra in ({"max_width": 10}, {"max_width": 99999}, {"max_width": "720"}, {"max_width": True},
                      {"format": "gif"}, {"quality": 90}, {"max_width": 720, "id": "a.b:id/c"}):
            with self.assertRaises(bridge.AdbError, msg=extra):
                self.parse(**extra)

    def test_options_are_rejected_on_other_actions(self):
        with self.assertRaises(bridge.AdbError):
            bridge.parse_request(io.BytesIO(json.dumps({**self.common, "action": "inspect", "max_width": 720}).encode()))

    def test_no_options_means_the_png_is_untouched(self):
        original = b"\x89PNG\r\n\x1a\nxxxx"
        self.assertEqual(bridge.shrink_image(original, None), (original, "png", {}))
        self.assertEqual(bridge.shrink_image(original, {"format": "png"}), (original, "png", {}))

    def test_without_pillow_the_full_png_is_returned_with_a_note(self):
        original = b"\x89PNG\r\n\x1a\nxxxx"
        with mock.patch.object(bridge, "load_pillow", return_value=None):
            data, kind, info = bridge.shrink_image(original, {"max_width": 720})
        self.assertEqual((data, kind, info["scaled"]), (original, "png", False))
        self.assertIn("Pillow", info["note"])

    def test_bad_image_data_is_a_clean_error(self):
        pytest_pillow = bridge.load_pillow()
        if pytest_pillow is None:
            self.skipTest("Pillow is not installed")
        with self.assertRaisesRegex(bridge.AdbError, "could not scale"):
            bridge.shrink_image(b"\x89PNG\r\n\x1a\nnot really a png", {"max_width": 720})

    def test_downscaling_and_jpeg_shrink_the_payload(self):
        if bridge.load_pillow() is None:
            self.skipTest("Pillow is not installed")
        original = png()
        scaled, kind, info = bridge.shrink_image(original, {"max_width": 540})
        self.assertEqual((kind, info["width"], info["height"], info["original_width"]), ("png", 540, 1200, 1080))
        self.assertTrue(scaled.startswith(bridge.PNG_MAGIC))
        small, kind, info = bridge.shrink_image(original, {"max_width": 540, "format": "jpeg"})
        self.assertEqual(kind, "jpeg")
        self.assertTrue(small.startswith(bridge.JPEG_MAGIC))
        self.assertLess(len(small), len(original))
        narrow, _, info = bridge.shrink_image(png(300, 600), {"max_width": 540})
        self.assertEqual(info["width"], 300)  # never upscaled
        self.assertFalse(info["scaled"])


class AuditLogTests(TestCase):
    def setUp(self):
        self.root = tempfile.TemporaryDirectory()
        self.addCleanup(self.root.cleanup)
        self.args = SimpleNamespace(state_dir=self.root.name, alias="my-phone", tap_package=["com.example.app"], adb="adb")
        self.log = Path(self.root.name) / bridge.AUDIT_LOG

    def entries(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def test_entries_record_metadata_but_never_the_proof_or_screen_data(self):
        bridge.audit(self.args, ("tap", "com.example.app:id/open", "my-phone", PROOF), "success")
        bridge.audit(self.args, ("screenshot", {"max_width": 720}, "my-phone", PROOF), "denied")
        first, second = self.entries()
        self.assertEqual((first["action"], first["target"], first["ok"]), ("tap", "com.example.app:id/open", True))
        self.assertEqual((second["ok"], second["outcome"], second["options"]), (False, "denied", {"max_width": 720}))
        self.assertNotIn(PROOF, self.log.read_text())
        if POSIX:
            self.assertEqual(self.log.stat().st_mode & 0o777, 0o600)

    def test_the_log_rotates_and_failures_never_raise(self):
        self.log.write_text("x" * (bridge.AUDIT_LIMIT + 1))
        bridge.audit(self.args, ("check", None, "my-phone", PROOF), "success")
        self.assertTrue(self.log.with_name(bridge.AUDIT_LOG + ".1").is_file())
        self.assertEqual(len(self.entries()), 1)
        bridge.audit(SimpleNamespace(state_dir=self.log / "missing"), ("check", None, "my-phone", PROOF), "failed")
        bridge.audit(self.args, None, "invalid_request")

    def test_serve_logs_successes_failures_and_parse_errors(self):
        def run(payload, action=None):
            stdin = SimpleNamespace(buffer=io.BytesIO(payload))
            out = io.StringIO()
            patched = mock.patch.object(bridge, "bridge_action", side_effect=action or (lambda a, r: {"ready": True}))
            with mock.patch.dict(bridge.os.environ, {"SSH_ORIGINAL_COMMAND": bridge.SSH_COMMAND}), \
                    mock.patch.object(bridge.sys, "stdin", stdin), patched, contextlib.redirect_stdout(out):
                bridge.serve(self.args)
            return json.loads(out.getvalue())

        good = json.dumps({"version": 2, "action": "check", "device": "my-phone", "proof": PROOF}).encode()
        self.assertTrue(run(good)["ready"])
        self.assertIn("error", run(good, action=bridge.AdbError(f"Unexpected diagnostic with proof {PROOF}")))
        self.assertIn("error", run(b'{"version": 2, "action": "shell"}'))
        ok, denied, malformed = self.entries()
        self.assertEqual((ok["ok"], denied["ok"], malformed["ok"]), (True, False, False))
        self.assertEqual(denied["outcome"], "denied")
        self.assertNotIn(PROOF, self.log.read_text())
        self.assertIsNone(malformed["action"])

    def test_the_owner_can_read_the_recent_entries(self):
        for _ in range(3):
            bridge.audit(self.args, ("check", None, "my-phone", PROOF), "success")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            bridge.show_audit(SimpleNamespace(state_dir=self.root.name, tail=2))
        self.assertEqual(len(json.loads(out.getvalue())), 2)
        with self.assertRaises(bridge.AdbError):
            bridge.show_audit(SimpleNamespace(state_dir=self.root.name, tail=0))
