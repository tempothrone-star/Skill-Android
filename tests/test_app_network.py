import importlib
from pathlib import Path
import sys
from unittest import TestCase, mock
from xml.etree import ElementTree as ET


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
network = importlib.import_module("app_network")
upnp = importlib.import_module("router_upnp")


class Router:
    lanaddr = "192.168.2.11"

    def __init__(self, wan="93.184.216.34"):
        self.wan = wan
        self.mappings = {}
        self.mutations = []

    def external_address(self):
        return self.wan

    def lookup(self, port):
        return self.mappings.get(port)

    def add(self, port, host, description, lifetime):
        self.mappings[port] = (host, port, description, True, lifetime)
        self.mutations.append(("add", port, lifetime))

    def remove(self, port):
        self.mappings.pop(port)
        self.mutations.append(("delete", port))


class PublicRoutingTests(TestCase):
    def detect(self, router):
        with mock.patch.object(upnp.Gateway, "discover", return_value=router):
            return network.upnp_route(router.lanaddr, "192.168.2.1")

    def test_read_only_discovery_never_creates_a_rule(self):
        router = Router()
        route = self.detect(router)
        self.assertEqual(route.report(), {"method": "upnp", "bind": router.lanaddr, "host": router.wan,
                                          "outside_reachability": "unverified"})
        self.assertEqual(router.mutations, [])

    def test_nonpublic_router_and_ipv6_addresses_are_rejected(self):
        for address in ("192.168.1.2", "100.85.4.2", "0.0.0.0"):
            router = Router(wan=address)
            with self.subTest(address=address), self.assertRaisesRegex(ValueError, "upstream router"):
                self.detect(router)
            self.assertEqual(router.mutations, [])
        for address in ("::1", "fe80::12", "fd01::12", "2001:db8::42"):
            with self.subTest(address=address), self.assertRaisesRegex(ValueError, "global IPv6"):
                network.ipv6_route(address)

    def test_only_the_session_port_is_forwarded_and_removed_on_error(self):
        router = Router()
        route = self.detect(router)
        with self.assertRaisesRegex(RuntimeError, "session cancelled"):
            with route.publish(49152, 660):
                self.assertEqual(set(router.mappings), {49152})
                self.assertEqual(router.mappings[49152][:2], (router.lanaddr, 49152))
                raise RuntimeError("session cancelled")
        self.assertEqual(router.mutations, [("add", 49152, 660), ("delete", 49152)])

    def test_existing_or_replaced_rules_are_preserved(self):
        router = Router()
        route = self.detect(router)
        existing = (router.lanaddr, 49152, "other program", True, 0)
        router.mappings[49152] = existing
        with self.assertRaisesRegex(ValueError, "already forwards"):
            with route.publish(49152, 660):
                self.fail("Started with an existing rule")
        with route.publish(49153, 660):
            replacement = (router.lanaddr, 49153, "new owner", True, 0)
            router.mappings[49153] = replacement
        self.assertEqual(router.mappings, {49152: existing, 49153: replacement})
        self.assertEqual(router.mutations, [("add", 49153, 660)])

    def test_router_that_created_a_permanent_rule_is_cleaned_up(self):
        router = Router()
        route = self.detect(router)
        add = router.add
        with mock.patch.object(router, "add", side_effect=lambda *args: add(*args[:-1], 0)):
            with self.assertRaisesRegex(ValueError, "expiring forwarding"):
                with route.publish(49152, 660):
                    self.fail("Started with a permanent rule")
        self.assertFalse(router.mappings)

    def test_lookup_failure_never_authorizes_creating_a_rule(self):
        router = Router()
        route = self.detect(router)
        with mock.patch.object(router, "lookup", side_effect=ValueError("router call failed")):
            with self.assertRaisesRegex(ValueError, "Could not check existing forwarding"):
                with route.publish(49152, 660):
                    self.fail("Started with an unverified port")
        self.assertEqual(router.mutations, [])

    def test_router_error_is_distinguished_from_a_missing_rule(self):
        service = upnp.UPNP + "service:WANIPConnection:1"
        gateway = upnp.Gateway("192.168.2.1", "192.168.2.11", "http://192.168.2.1/control", service)
        fault = ET.fromstring("<Envelope><Body><Fault><detail><UPnPError><errorCode>714</errorCode>"
                              "</UPnPError></detail></Fault></Body></Envelope>")
        with mock.patch.object(upnp, "request_xml", return_value=(500, fault)):
            self.assertIsNone(gateway.lookup(49152))
            fault.find(".//errorCode").text = "501"
            with self.assertRaisesRegex(ValueError, "501"):
                gateway.lookup(49152)
        with self.assertRaisesRegex(ValueError, "selected router"):
            upnp.local_url("192.168.2.1", "http://192.168.2.2/control")

    def test_auto_falls_back_to_upnp_or_combines_failure_details(self):
        expected = network.PublicRoute("upnp", "192.168.2.11", "93.184.216.34")
        with mock.patch.object(network, "ipv6_route", side_effect=ValueError("no global address")), \
                mock.patch.object(network, "upnp_route", return_value=expected) as upnp:
            self.assertEqual(network.find_public_route("auto"), expected)
            upnp.side_effect = ValueError("non-public WAN address")
            with self.assertRaisesRegex(ValueError, "ipv6: no global address upnp: non-public WAN address"):
                network.find_public_route("auto")
