import importlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import socket
import struct
import sys
import time
from unittest import TestCase


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
bridge = importlib.import_module("app_bridge")


class AppBridgeTests(TestCase):
    def test_oversized_frame_is_rejected_before_reading_the_payload(self):
        sender, receiver = socket.socketpair()
        with sender, receiver:
            sender.sendall(struct.pack("!I", bridge.MAX_FRAME + 1))
            with self.assertRaisesRegex(ValueError, "message size"):
                bridge.receive(receiver)

    def test_only_approved_controls_reach_the_phone(self):
        phone, peer = socket.socketpair()
        approved = "com.example.app:id/open_details"
        with phone, peer, bridge.listener("127.0.0.1", 0) as local, ThreadPoolExecutor() as pool:
            port = local.getsockname()[1]
            job = pool.submit(bridge.relay_commands, local, phone, "private", [approved], time.monotonic() + 3)

            def request(action, identifier=None):
                with socket.create_connection(("127.0.0.1", port), timeout=2) as connection:
                    bridge.send(connection, {"secret": "private", "action": action, "id": identifier})
                    return bridge.receive(connection)

            self.assertIn("error", request("tap", "com.example.app:id/other"))
            with self.assertRaises(socket.timeout):
                peer.settimeout(0.1)
                peer.recv(1)
            peer.settimeout(2)
            tap = pool.submit(request, "tap", approved)
            self.assertEqual(bridge.receive(peer), {"action": "tap", "id": approved})
            bridge.send(peer, {"clicked": True})
            self.assertEqual(tap.result(timeout=2), {"clicked": True})
            stop = pool.submit(request, "stop")
            self.assertEqual(bridge.receive(peer)["action"], "stop")
            bridge.send(peer, {"stopped": True})
            self.assertEqual(stop.result(timeout=2), {"stopped": True})
            job.result(timeout=2)
