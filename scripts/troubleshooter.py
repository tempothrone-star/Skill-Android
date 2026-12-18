"""Diagnose one local ADB environment and optional owner-provided connection details."""

from contextlib import closing
import errno
import ipaddress
import os
from pathlib import Path
import platform
import re
import socket
import sqlite3

from host_tools import AdbError, adb, adb_candidates, bridge_check, doctor, is_wsl, transport_kind


def local_endpoint(endpoint):
    match = re.fullmatch(r"(?:\[(?P<v6>[^\]]+)\]|(?P<v4>[\d.]+)):(?P<port>[0-9]{1,5})", endpoint)
    if not match:
        raise AdbError("Use the current connection endpoint from the phone as IP:PORT or [IPv6]:PORT.")
    host = match["v6"] or match["v4"]
    port = int(match["port"])
    try:
        address = ipaddress.ip_address(host)
    except ValueError as error:
        raise AdbError("Enter one literal IP address from the phone's Wireless debugging screen.") from error
    if bool(match["v6"]) != (address.version == 6):
        raise AdbError("Use brackets around IPv6 addresses only.")
    if not address.is_loopback and (not (address.is_private or address.is_link_local) or
                                    address.is_multicast or address.is_unspecified or address.is_reserved):
        raise AdbError("The endpoint probe accepts a local connection address. Use the trusted SSH bridge for remote access.")
    if not 1 <= port <= 65535:
        raise AdbError("Enter a connection port between 1 and 65535.")
    return host, port


def probe_endpoint(endpoint):
    try:
        with socket.create_connection(endpoint, timeout=3):
            return "tcp_reachable"
    except ConnectionRefusedError:
        return "connection_refused"
    except TimeoutError:
        return "timed_out"
    except OSError as error:
        if error.errno in {errno.ENETUNREACH, errno.EHOSTUNREACH, 10051, 10065}:
            return "no_route"
        return "socket_error"


def host_environment(binary):
    system = platform.system()
    is_container = bool(os.environ.get("container")) or any(
        Path(marker).is_file() for marker in ("/.dockerenv", "/run/.containerenv")
    )
    return {
        "os": system,
        "architecture": platform.machine(),
        "python": platform.python_version(),
        "wsl": is_wsl(),
        "container_detected": is_container,
        "windows_adb_from_wsl": bool(binary and is_wsl() and binary.lower().endswith(".exe")),
        "linux_usb_bus_visible": Path("/dev/bus/usb").is_dir() if system == "Linux" else None,
    }


def registered_alias(state_dir, alias):
    database = state_dir / "devices.sqlite3"
    if not database.is_file():
        return {"state": "registry_missing"}
    try:
        with closing(sqlite3.connect(database.absolute().as_uri() + "?mode=ro", uri=True, timeout=2)) as connection:
            found = connection.execute("SELECT adb_serial, service FROM devices WHERE alias = ?", (alias,)).fetchone()
    except sqlite3.Error:
        return {"state": "registry_unreadable"}
    if not found:
        return {"state": "alias_missing"}
    return {"state": "registered", "saved_transport": transport_kind(found[0]), "saved_service": bool(found[1])}


def server_backends(binary):
    try:
        output = adb(binary, "server-status")
    except (AdbError, OSError):
        return {}
    fields = ("usb_backend", "mdns_backend")
    result = {}
    for line in output.splitlines():
        name, _, value = line.strip().partition(":")
        if name in fields and re.fullmatch(r"[A-Za-z0-9_+.-]{1,40}", value.strip()):
            result[name] = value.strip()
    return result


def report_bridge(ssh_alias):
    try:
        bridge = bridge_check(ssh_alias)
    except (AdbError, OSError) as error:
        detail = str(error).lower()
        if "host key" in detail or "host identification" in detail:
            return {"state": "host_key_unverified", "next": "Verify the SSH host key with the bridge owner."}
        if "permission denied" in detail or "publickey" in detail:
            return {"state": "ssh_auth_failed", "next": "Check the private SSH alias, SSH key and account on the bridge."}
        if "adb" in detail and ("not found" in detail or "not recognized" in detail):
            return {"state": "bridge_adb_missing", "next": "Put Platform-Tools on the bridge account's non-interactive SSH PATH."}
        return {"state": "bridge_unreachable", "next": "Check the private VPN route, the alias and the SSH listener."}
    return {"state": "bridge_reached", "devices": bridge["states"], "next": bridge["fixes"]}


def host_findings(environment, evidence, mode):
    states = evidence.get("states", {})
    active = evidence.get("transports", {})
    if environment["windows_adb_from_wsl"]:
        yield "Windows ADB is running from WSL. Use the Windows host's USB drivers and network access. Translate file arguments with host-path."
    elif environment["wsl"] and not environment["linux_usb_bus_visible"] and mode != "wifi" and not active.get("usb"):
        yield "The WSL USB bus is unavailable. Use native Windows ADB for the phone, or attach the approved USB device to WSL with usbipd."
    elif environment["container_detected"]:
        yield "The container has its own network namespace and USB visibility. Run ADB on the real host or approved SSH bridge if the phone is missing."
    if states.get("no_permissions"):
        yield "USB is visible but inaccessible. Use the distro's Android udev rules and the user's normal ADB account."
    if environment["os"] == "Windows" and mode != "wifi" and not states.get("device"):
        yield "Check the USB data cable and the phone's ADB interface in Windows Device Manager, using the OEM driver if needed."
    elif environment["os"] in {"Linux", "Darwin"} and mode == "usb" and states and not states.get("device"):
        yield "Try a data cable and direct USB port. Check whether the host detects the USB device, then check USB debugging and the phone's approval prompt."
    if states.get("unauthorized"):
        yield "Approve the expected ADB host on the unlocked phone, or check Wireless debugging → Paired devices."
    if states.get("offline"):
        yield "An ADB transport is offline. Verify the phone's current connection port or replug only the selected cable."
    if (states and len(evidence.get("version", [])) > 1 and mode != "usb"):
        release = re.search(r"^Version (\d+)\.", evidence["version"][1])
        if release and int(release[1]) < 37:
            yield "Use Platform-Tools 37+ for Android 17 Wi-Fi 2.0 reconnection on trusted networks."
    if states and mode != "usb" and not evidence.get("tls_connect_services"):
        if evidence.get("tls_pairing_services"):
            yield "Only the pairing service is visible. Pairing uses its own port. Use the connection port on the main Wireless debugging screen afterward."
        elif active.get("direct_tcp"):
            yield "A direct TCP transport is connected. This connection can work without mDNS; use the phone's current port if that transport drops."
        elif not active.get("wifi_tls") and (mode == "wifi" or not states.get("device")):
            yield "No wireless debugging service was discovered. Check the trusted Wi-Fi, client isolation, and phone toggle. Try the current connection endpoint when multicast is unavailable."


def troubleshoot(override, mode, state_dir, alias=None, endpoint=None, ssh_alias=None):
    target_endpoint = local_endpoint(endpoint) if endpoint else None
    candidates = list(adb_candidates(override))
    binary = candidates[0] if candidates else None
    environment = host_environment(binary)
    evidence = doctor(binary, "usb" if mode == "usb" else "wifi")
    report = {"host": environment, "mode": mode, "adb": binary, "adb_candidates": candidates,
              "findings": []}
    findings = report["findings"]

    if not binary:
        findings.append("Local ADB is missing. Use official Platform-Tools on this host, or use the supported ADB bridge.")
    elif "adb_error" in evidence:
        findings.append("The selected ADB executable or server failed. Check its OS/CPU, conflicting copies, and execution environment with doctor.")
    if len(candidates) > 1:
        findings.append("Multiple ADB installations were found. Keep the reported binary throughout, or pin the correct one with --adb.")
    if evidence.get("adb_server_overrides"):
        findings.append("ADB server overrides are set. Confirm these point to the intended host before resolving a phone.")
        report["server_override_variables"] = evidence["adb_server_overrides"]
    for key in ("states", "transports", "version", "tls_connect_services", "tls_pairing_services"):
        if key in evidence:
            report[key] = evidence[key]
    if binary and "states" in evidence:
        report["server_backends"] = server_backends(binary)
    findings.extend(host_findings(environment, evidence, mode))

    if alias:
        report["alias"] = registered_alias(state_dir, alias)
        if report["alias"]["state"] != "registered":
            findings.append("Check the alias and this agent's registry directory. Enroll the explicitly selected phone if it has not been added.")
    if target_endpoint:
        state = probe_endpoint(target_endpoint)
        report["endpoint"] = state
        findings.append({
            "tcp_reachable": "The endpoint accepts TCP. ADB authorization is separate. Verify the phone's trusted host and then use adb connect with its current connection port.",
            "connection_refused": "The address answered but the port refused TCP. Use the current main-screen connection port and confirm Wireless debugging is on.",
            "timed_out": "The connection timed out. Check the phone's current IP, Wi-Fi client isolation and the host firewall.",
            "no_route": "The host cannot route to that address. Use the host on the phone's trusted network or the private SSH bridge.",
            "socket_error": "The endpoint check failed. Verify the scoped address and run the probe on the same host as ADB.",
        }[state])
    if ssh_alias:
        report["bridge"] = report_bridge(ssh_alias)
    if not findings:
        findings.append("The checks found no common transport problem. Resolve the intended alias and verify the task-specific action.")
    return report
