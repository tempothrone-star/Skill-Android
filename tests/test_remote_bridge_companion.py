import argparse
import base64
import hashlib
import importlib
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
from unittest import TestCase, mock


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
bridge = importlib.import_module("remote_bridge")
PROOF = "c" * 64


def broadcast(code=1, **kwargs):
    """Run phone_access with a fake adb and return the argument list it would have sent."""
    sent = []

    def fake_adb(binary, *args):
        sent.append(list(args))
        return f"Broadcast completed: result={code}"

    with mock.patch.object(bridge, "adb", side_effect=fake_adb):
        bridge.phone_access("adb", 3, PROOF, **kwargs)
    return sent[0]


def extras(args):
    return {args[i + 1]: args[i + 2] for i, value in enumerate(args) if value == "--es"}


class ActivityKindTests(TestCase):
    def test_remote_actions_tell_the_phone_what_kind_they_are(self):
        for kind in ("inspect", "screenshot", "tap"):
            args = broadcast(activity=True, kind=kind)
            self.assertTrue(any(value.endswith(".REMOTE_ACTIVITY") for value in args))
            self.assertEqual(extras(args)["kind"], kind)

    def test_other_values_are_never_forwarded(self):
        for kind in (None, "check", "pair", "shell", "../x", ""):
            self.assertNotIn("kind", extras(broadcast(activity=True, kind=kind)))

    def test_plain_checks_and_requests_are_unchanged(self):
        self.assertEqual(extras(broadcast()), {"proof": PROOF})
        self.assertEqual(extras(broadcast(device="my-phone")), {"proof": PROOF, "device": "my-phone"})


KEY = "SHA256:" + "A" * 43


class ClientKeyBindingTests(TestCase):
    def test_the_key_is_forwarded_only_when_configured(self):
        self.assertEqual(extras(broadcast(code=9, client_key=KEY))["clientkey"], KEY)
        self.assertEqual(extras(broadcast(code=9, device="my-phone", client_key=KEY))["clientkey"], KEY)
        self.assertNotIn("clientkey", extras(broadcast()))
        self.assertNotIn("clientkey", extras(broadcast(client_key=None, activity=True, kind="tap")))

    def test_a_key_mismatch_has_its_own_message(self):
        with self.assertRaisesRegex(bridge.AdbError, "different client key"):
            broadcast(code=8, client_key=KEY)

    def test_an_older_companion_cannot_claim_key_binding(self):
        with self.assertRaisesRegex(bridge.AdbError, "Agent Activity 1.7"):
            broadcast(code=1, client_key=KEY)

    def test_expected_fingerprint_must_match_the_key_authenticated_by_openssh(self):
        public = b"\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20" + b"x" * 32
        expected = "SHA256:" + base64.b64encode(hashlib.sha256(public).digest()).decode().rstrip("=")
        with tempfile.TemporaryDirectory() as folder:
            auth = Path(folder) / "auth-info"
            auth.write_bytes(b"publickey ssh-ed25519 " + base64.b64encode(public) + b"\n")
            with mock.patch.dict(bridge.os.environ, SSH_USER_AUTH=str(auth)):
                self.assertEqual(bridge.verified_client_key(expected), expected)
                with self.assertRaisesRegex(bridge.AdbError, "differs"):
                    bridge.verified_client_key(KEY)
                auth.write_text("password\n")
                with self.assertRaisesRegex(bridge.AdbError, "Ed25519 client key"):
                    bridge.verified_client_key(expected)

    def test_only_a_real_fingerprint_is_accepted_on_the_command_line(self):
        self.assertEqual(bridge.client_fingerprint(KEY), KEY)
        for value in ("", "SHA256:short", "MD5:" + "A" * 43, KEY + "x", KEY.replace("A", "!", 1), "SHA256:" + "A" * 42 + "\n"):
            with self.assertRaises(argparse.ArgumentTypeError, msg=value):
                bridge.client_fingerprint(value)

    def test_every_phone_call_for_a_request_carries_the_key(self):
        args = SimpleNamespace(tap_package=["com.example.app"], adb="adb", state_dir=".", alias="phone", client_fingerprint=KEY)
        screen = {"packages": ["com.example.app"], "password_field": False, "elements": []}
        for action in ("pair", "check", "inspect"):
            with mock.patch.object(bridge, "find_adb", return_value="adb"), \
                    mock.patch.object(bridge.sqlite3, "connect"), \
                    mock.patch.object(bridge, "resolve_transport", return_value={"transport_id": 5}), \
                    mock.patch.object(bridge, "inspect_screen", return_value=screen), \
                    mock.patch.object(bridge, "verified_client_key", return_value=KEY), \
                    mock.patch.object(bridge, "phone_access") as access:
                result = bridge.bridge_action(args, (action, None, "phone", PROOF))
            self.assertGreaterEqual(access.call_count, 1, action)
            for call in access.call_args_list:
                self.assertEqual(call.kwargs.get("client_key"), KEY, action)
            if action == "check":
                self.assertTrue(result["client_key_bound"])

    def test_unbound_entries_behave_as_before(self):
        args = SimpleNamespace(tap_package=[], adb="adb", state_dir=".", alias="phone")
        with mock.patch.object(bridge, "find_adb", return_value="adb"), \
                mock.patch.object(bridge.sqlite3, "connect"), \
                mock.patch.object(bridge, "resolve_transport", return_value={"transport_id": 5}), \
                mock.patch.object(bridge, "phone_access") as access:
            result = bridge.bridge_action(args, ("check", None, "phone", PROOF))
        self.assertFalse(result["client_key_bound"])
        self.assertIsNone(access.call_args.kwargs.get("client_key"))
