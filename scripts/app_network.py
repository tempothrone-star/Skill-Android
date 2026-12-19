"""Find an internet endpoint for the authenticated Agent Activity listener."""

from contextlib import contextmanager
from dataclasses import dataclass
import ipaddress
import secrets
import socket
import subprocess
import sys

from router_upnp import Gateway, default_router


LAN_V4 = tuple(map(ipaddress.ip_network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
SHARED_V4 = ipaddress.ip_network("100.64.0.0/10")
GLOBAL_V6 = ipaddress.ip_network("2000::/3")


def route_address(family):
    # Connecting a UDP socket selects a source address without sending a datagram.
    probe = "2606:4700:4700::1111" if family == socket.AF_INET6 else "1.1.1.1"
    with socket.socket(family, socket.SOCK_DGRAM) as sock:
        sock.connect((probe, 443))
        return ipaddress.ip_address(sock.getsockname()[0])


@dataclass(frozen=True)
class PublicRoute:
    method: str
    local_addr: str
    public_addr: str
    gateway: object = None

    @contextmanager
    def publish(self, port, lifetime):
        if self.gateway is None:
            yield
            return
        gateway = self.gateway
        try:
            existing = gateway.lookup(port)
        except (OSError, ValueError) as error:
            raise ValueError("Could not check existing forwarding for this port.") from error
        if existing is not None:
            raise ValueError(f"The router already forwards TCP {port}. Use another port or rerun for a new automatic port.")
        description = "AgentActivity-" + secrets.token_hex(5)
        owner = (self.local_addr, port, description)
        try:
            try:
                gateway.add(port, self.local_addr, description, lifetime)
                record = gateway.lookup(port)
            except (OSError, ValueError) as error:
                raise ValueError(f"Could not create the temporary forwarding rule. {error}") from error
            if not (record and tuple(record[:3]) == owner
                    and record[3] and 0 < record[4] <= lifetime):
                raise ValueError("The router did not confirm an expiring forwarding rule for this listener.")
            yield
        finally:
            # Never remove a mapping that another tool or user created or replaced.
            try:
                record = gateway.lookup(port)
                if record and tuple(record[:3]) == owner:
                    gateway.remove(port)
                    remaining = gateway.lookup(port)
                    if remaining and tuple(remaining[:3]) == owner:
                        raise ValueError("The router still reports the rule.")
            except (OSError, ValueError):
                print(f"Could not verify cleanup of Agent Activity TCP {port}. Check its lease in the router.", file=sys.stderr)

    def report(self):
        return {"method": self.method, "bind": self.local_addr, "host": self.public_addr,
                "outside_reachability": "unverified"}


def ipv6_route(bind):
    try:
        address = ipaddress.IPv6Address(bind) if bind else route_address(socket.AF_INET6)
        if not (address in GLOBAL_V6 and address.is_global and address.scope_id is None):
            raise ValueError("The PC has no selected global IPv6 address. An ISP or network administrator must supply one.")
        # An explicit address must actually belong to this machine.
        with socket.socket(socket.AF_INET6, socket.SOCK_STREAM) as probe:
            probe.bind((str(address), 0))
    except OSError as error:
        raise ValueError("The PC has no usable global IPv6 route on the selected interface.") from error
    return PublicRoute("ipv6", str(address), str(address))


def upnp_route(bind, router=None):
    try:
        address = ipaddress.IPv4Address(bind) if bind else route_address(socket.AF_INET)
        if not any(address in network for network in LAN_V4):
            raise ValueError("UPnP publishing requires the PC's private LAN IPv4 address.")
        router_addr = ipaddress.IPv4Address(router or default_router(str(address)))
        if not any(router_addr in network for network in LAN_V4) or router_addr == address:
            raise ValueError("Use the router's private IPv4 address.")
        gateway = Gateway.discover(str(router_addr), str(address))
        public = ipaddress.IPv4Address(gateway.external_address())
    except (OSError, subprocess.SubprocessError) as error:
        raise ValueError("Could not query the selected router. Check its address and UPnP settings.") from error
    if not public.is_global or public.is_multicast or public.is_reserved:
        kind = "a carrier-shared WAN address" if public in SHARED_V4 else "a non-public WAN address"
        raise ValueError(f"The router has {kind}. Forwarding needs a rule on the upstream router or a public IP from the ISP.")
    return PublicRoute("upnp", str(address), str(public), gateway)


def find_public_route(method, bind=None, router=None):
    probes = {"ipv6": lambda: ipv6_route(bind), "upnp": lambda: upnp_route(bind, router)}
    methods = tuple(probes) if method == "auto" else (method,)
    if bind and method == "auto":
        methods = ("ipv6" if ipaddress.ip_address(bind).version == 6 else "upnp",)
    failures = []
    for candidate in methods:
        try:
            return probes[candidate]()
        except ValueError as error:
            failures.append(f"{candidate}: {error}")
    raise ValueError(" ".join(failures))
