import importlib
from contextlib import ExitStack
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import socket
import ssl
import struct
import shutil
import sys
import time
from tempfile import TemporaryDirectory
from unittest import TestCase, mock, skipUnless


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
bridge = importlib.import_module("app_bridge")


class AppBridgeTests(TestCase):
    @skipUnless(shutil.which("openssl"), "needs OpenSSL to create the test server certificate")
    def test_idle_connections_do_not_block_an_approved_tls_client(self):
        with TemporaryDirectory() as directory, ExitStack() as stack:
            root = Path(directory)
            server = stack.enter_context(bridge.listener("127.0.0.1", 0))
            pool = stack.enter_context(ThreadPoolExecutor())
            tls, _ = bridge.make_certificate(root)
            client_tls = ssl.create_default_context(cafile=str(root / "cert.pem"))
            client_tls.check_hostname = False
            with mock.patch.object(bridge, "INVITE_WAIT", 8):
                pending = pool.submit(bridge.wait_for_phone, server, tls, "expected")
                for _ in range(2):
                    stack.enter_context(socket.create_connection(server.getsockname(), timeout=2.5))
                connection = stack.enter_context(socket.create_connection(server.getsockname(), timeout=2.5))
                phone = stack.enter_context(client_tls.wrap_socket(connection))
                bridge.send(phone, {"version": bridge.INVITE_VERSION, "ticket": "expected"})
                self.assertEqual(bridge.receive(phone), {"ready": True})
                stack.enter_context(pending.result(timeout=2.5))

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
