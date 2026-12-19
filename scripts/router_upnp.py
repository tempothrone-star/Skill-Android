"""Read and manage one temporary UPnP IGD rule on a selected local router."""

import http.client
import ipaddress
import json
import re
import socket
import subprocess
import sys
import time
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree as ET


SOAP = "http://schemas.xmlsoap.org/soap/envelope/"
UPNP = "urn:schemas-upnp-org:"
LIMIT = 65536


def default_router(source):
    if sys.platform.startswith("linux"):
        output = subprocess.check_output(["ip", "-j", "-4", "route", "get", "1.1.1.1"], text=True, timeout=4)
        route, *_ = json.loads(output)
        if route.get("prefsrc") == source and route.get("gateway"):
            return route["gateway"]
    elif sys.platform == "darwin":
        output = subprocess.check_output(["route", "-n", "get", "-inet", "1.1.1.1"], text=True, timeout=4)
        candidate = re.search(r"^\s*gateway:\s+([\d.]+)\s*$", output, re.MULTILINE)
        if candidate:
            return candidate[1]
    elif sys.platform == "win32":
        output = subprocess.check_output(["route.exe", "PRINT", "-4"], text=True, errors="replace", timeout=4)
        candidates = []
        for line in output.splitlines():
            fields = line.split()
            if len(fields) == 5 and fields[:2] == ["0.0.0.0", "0.0.0.0"] and fields[3] == source and fields[4].isdecimal():
                try:
                    candidates.append((int(fields[4]), str(ipaddress.IPv4Address(fields[2]))))
                except ValueError:
                    continue
        if candidates:
            return min(candidates)[1]
    raise ValueError("Could not identify this interface's default router. Supply its private IPv4 address with --router.")


def local_url(address, url):
    parsed = urlsplit(url)
    if (parsed.scheme != "http" or parsed.hostname != address or parsed.username is not None
            or parsed.password is not None or parsed.fragment):
        raise ValueError("The UPnP endpoint must be on the selected router.")
    return parsed


def descriptor_url(address, source):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as receiver:
        receiver.bind((source, 0))
        receiver.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(source))
        receiver.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
        for version in (1, 2):
            request = ('M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: "ssdp:discover"\r\nMX: 1\r\n'
                       f'ST: {UPNP}device:InternetGatewayDevice:{version}\r\n\r\n')
            receiver.sendto(request.encode("ascii"), ("239.255.255.250", 1900))
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            receiver.settimeout(max(0.01, deadline - time.monotonic()))
            try:
                data, peer = receiver.recvfrom(8192)
            except socket.timeout:
                break
            if peer[0] != address:
                continue
            lines = data.decode("latin1").splitlines()
            if not lines or not re.match(r"^HTTP/1\.[01] 200(?: |$)", lines[0]):
                continue
            for line in lines[1:]:
                name, _, value = line.partition(":")
                if name.lower() == "location":
                    url = value.strip()
                    local_url(address, url)
                    return url
    raise ValueError("The selected router did not respond to UPnP discovery.")


def request_xml(address, source, url, method="GET", body=None, headers=None):
    endpoint = local_url(address, url)
    target = (endpoint.path or "/") + ("?" + endpoint.query if endpoint.query else "")
    client = http.client.HTTPConnection(address, endpoint.port or 80, timeout=4, source_address=(source, 0))
    try:
        client.request(method, target, body, headers or {})
        response = client.getresponse()
        data = response.read(LIMIT + 1)
        if len(data) > LIMIT or b"\x00" in data or b"<!DOCTYPE" in data or b"<!ENTITY" in data:
            raise ValueError("The router returned an unsupported UPnP response.")
        return response.status, ET.fromstring(data)
    except (ET.ParseError, http.client.HTTPException) as error:
        raise ValueError("The selected router did not return valid UPnP XML.") from error
    finally:
        client.close()


class MappingMissing(ValueError):
    pass


class Gateway:
    def __init__(self, address, source, url, service):
        self.address = address
        self.source = source
        self.url = url
        self.service = service

    @classmethod
    def discover(cls, address, source):
        location = descriptor_url(address, source)
        status, root = request_xml(address, source, location)
        if status != 200:
            raise ValueError("Could not read the selected router's UPnP description.")
        base = root.findtext("{*}URLBase") or location
        local_url(address, base)
        services = {entry.findtext("{*}serviceType"): entry.findtext("{*}controlURL")
                    for entry in root.findall(".//{*}service")}
        for kind in ("WANIPConnection:2", "WANIPConnection:1", "WANPPPConnection:1"):
            service = UPNP + "service:" + kind
            if services.get(service):
                url = urljoin(base, services[service])
                local_url(address, url)
                return cls(address, source, url, service)
        raise ValueError("The selected router did not advertise UPnP WAN forwarding.")

    def call(self, action, fields):
        envelope = ET.Element(f"{{{SOAP}}}Envelope")
        body = ET.SubElement(envelope, f"{{{SOAP}}}Body")
        command = ET.SubElement(body, f"{{{self.service}}}{action}")
        for key, value in fields.items():
            ET.SubElement(command, key).text = str(value)
        headers = {"Content-Type": "text/xml; charset=utf-8", "SOAPAction": f'"{self.service}#{action}"'}
        status, document = request_xml(self.address, self.source, self.url, "POST", ET.tostring(envelope), headers)
        fault = document.find(".//{*}UPnPError/{*}errorCode")
        if fault is not None:
            if fault.text == "714" and action == "GetSpecificPortMappingEntry":
                raise MappingMissing()
            code = fault.text if (fault.text or "").isdecimal() else "unknown"
            raise ValueError(f"Router refused {action} (UPnP error {code}).")
        result = document.find(f".//{{{self.service}}}{action}Response")
        if status != 200 or result is None:
            raise ValueError(f"Router did not confirm {action}.")
        return {child.tag.rsplit("}", 1)[-1]: child.text for child in result}

    def external_address(self):
        return self.call("GetExternalIPAddress", {}).get("NewExternalIPAddress")

    @staticmethod
    def rule(port):
        return {"NewRemoteHost": "", "NewExternalPort": port, "NewProtocol": "TCP"}

    def lookup(self, port):
        try:
            entry = self.call("GetSpecificPortMappingEntry", self.rule(port))
        except MappingMissing:
            return None
        try:
            return (entry["NewInternalClient"], int(entry["NewInternalPort"]), entry["NewPortMappingDescription"],
                    entry["NewEnabled"] in ("1", "true"), int(entry["NewLeaseDuration"]))
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError("Router returned incomplete information for this port.") from error

    def add(self, port, host, description, lifetime):
        self.call("AddPortMapping", {**self.rule(port), "NewInternalPort": port, "NewInternalClient": host,
                                     "NewEnabled": 1, "NewPortMappingDescription": description,
                                     "NewLeaseDuration": lifetime})

    def remove(self, port):
        self.call("DeletePortMapping", self.rule(port))
