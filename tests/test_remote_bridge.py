import base64
import hashlib
import importlib
import io
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest import TestCase, mock


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
bridge = importlib.import_module("remote_bridge")
relay = importlib.import_module("relay_tunnel")
PROOF = "a" * 64


class RemoteBridgeTests(TestCase):
    def test_host_key_requires_the_expected_fingerprint(self):
        public = b"\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20" + b"a" * 32
        content = "ssh-ed25519 " + base64.b64encode(public).decode()
        fingerprint = "SHA256:" + base64.b64encode(hashlib.sha256(public).digest()).decode().rstrip("=")
        self.assertEqual(bridge.pinned_host_key(content, fingerprint), "android-adb-bridge " + content + "\n")
        with self.assertRaisesRegex(bridge.AdbError, "independently verified"):
            bridge.pinned_host_key(content, "SHA256:wrong")

    def test_ssh_is_pinned_and_carries_only_a_constant_remote_command(self):
        config = {"host": "100.90.12.34", "user": "androidbridge", "identity_file": "client key"}
        with mock.patch.object(bridge.shutil, "which", return_value="ssh"):
            args = bridge.ssh_command(config, Path("known hosts"))
            self.assertIn("StrictHostKeyChecking=yes", args)
            self.assertIn("ClearAllForwardings=yes", args)
            self.assertIn("PreferredAuthentications=publickey", args)
            self.assertEqual(args[-2:], ["100.90.12.34", bridge.SSH_COMMAND])
            for invalid in ("8.8.8.8", "example.org", "-oProxyCommand=anything"):
                with self.assertRaises(bridge.AdbError):
                    bridge.ssh_command({**config, "host": invalid}, Path("known hosts"))

    def test_protocol_disallows_shell_device_selection_and_unbounded_requests(self):
        def parse(payload):
            return bridge.parse_request(io.BytesIO(payload))

        common = {"version": 2, "proof": PROOF, "device": "my-phone"}
        self.assertEqual(parse(json.dumps({**common, "action": "tap", "id": "com.example.app:id/details"}).encode()),
                         ("tap", "com.example.app:id/details", "my-phone", PROOF))
        for payload in ({**common, "action": "shell"}, {**common, "action": "check", "serial": "another"},
                        {**common, "action": "tap", "id": "com.example:id/a;other"},
                        {**common, "action": "pair", "proof": "wrong"}):
            with self.assertRaises(bridge.AdbError):
                parse(json.dumps(payload).encode())
        with self.assertRaises(bridge.AdbError):
            parse(b"x" * 4097)

    def test_default_key_cannot_tap_and_companion_controls_are_excluded(self):
        args = SimpleNamespace(alias="my-phone", tap_package=[bridge.COMPANION])
        with mock.patch.object(bridge, "find_adb") as adb:
            for item in ("com.example.app:id/open", bridge.COMPANION + ":id/remote_sharing"):
                with self.assertRaisesRegex(bridge.AdbError, "does not allow taps"):
                    bridge.bridge_action(args, ("tap", item, "my-phone", PROOF))
            adb.assert_not_called()

    def test_unauthorized_window_and_locked_phone_fail_closed(self):
        for code, expected in ((0, "Install and open"), (3, "notifications"),
                               (4, "new sharing timer"), (5, "unlock"), (7, "waiting")):
            with mock.patch.object(bridge, "adb", return_value=f"Broadcast completed: result={code}"):
                with self.assertRaisesRegex(bridge.AdbError, expected):
                    bridge.phone_access("adb", 3, PROOF, activity=True)

    def test_server_refuses_an_ordinary_shell_request(self):
        with mock.patch.dict(bridge.os.environ, {"SSH_ORIGINAL_COMMAND": "id"}):
            with self.assertRaisesRegex(bridge.AdbError, "forced command"):
                bridge.serve(None)

    def test_remote_approval_must_still_hold_before_a_safe_tap(self):
        args = SimpleNamespace(tap_package=["com.example.app"], adb="adb", state_dir=".", alias="phone")
        screen = {"packages": ["com.example.app"], "password_field": False, "elements": []}
        with mock.patch.object(bridge, "find_adb", return_value="adb"), \
                mock.patch.object(bridge.sqlite3, "connect"), \
                mock.patch.object(bridge, "resolve_transport", return_value={"transport_id": 5}), \
                mock.patch.object(bridge, "inspect_screen", return_value=screen), \
                mock.patch.object(bridge, "phone_access", side_effect=[None, bridge.AdbError("sharing expired")]), \
                mock.patch.object(bridge, "tap_element", return_value={"decision": "allow"}) as tap:
            with self.assertRaisesRegex(bridge.AdbError, "sharing expired"):
                bridge.bridge_action(args, ("tap", "com.example.app:id/open", "phone", PROOF))
            tap.assert_called_once()
            self.assertTrue(tap.call_args.kwargs["screen_only"])

    def test_alias_mismatch_stops_before_touching_adb(self):
        with mock.patch.object(bridge, "find_adb") as adb:
            with self.assertRaisesRegex(bridge.AdbError, "different enrolled device"):
                bridge.bridge_action(SimpleNamespace(alias="my-phone"), ("pair", None, "other", PROOF))
            adb.assert_not_called()

    def test_public_relay_legs_only_forward_allocated_loopback_ports(self):
        config = {"host": "relay.example.com", "user": "adb-origin", "identity_file": "identity",
                  "relay_slot": 22422, "origin_ssh_port": 2224, "local_port": 22322}
        with mock.patch.object(bridge.shutil, "which", return_value="ssh"):
            for role, flag, destination in (("origin", "-R", "127.0.0.1:22422:127.0.0.1:2224"),
                                            ("client", "-L", "127.0.0.1:22322:127.0.0.1:22422")):
                cmd = relay.forwarding_command(config, Path("known hosts"), role)
                self.assertIn("StrictHostKeyChecking=yes", cmd)
                self.assertIn("-N", cmd)
                self.assertEqual(cmd[-4:], [flag, destination, "--", "relay.example.com"])
