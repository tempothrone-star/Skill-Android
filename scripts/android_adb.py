#!/usr/bin/env python3
"""Remember a user-selected Android transport and resolve it on demand."""

import argparse
from contextlib import closing
import ipaddress
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import time

from device_actions import automation_indicator, companion_status, inspect_screen, tap_element
from host_tools import AdbError, adb, android_client_path, bridge_check, doctor, find_adb, host_path, setup_sdk
from troubleshooter import troubleshoot


SERVICE_TYPE = "_adb-tls-connect._tcp"
SERVICE_SUFFIX = "." + SERVICE_TYPE


class DeviceIdentityError(AdbError):
    pass


def live_transports(binary):
    transports = {}
    for line in adb(binary, "devices", "-l").splitlines():
        fields = line.split()
        if len(fields) < 3 or fields[1] != "device":
            continue
        id_field = fields[-1]
        if re.fullmatch(r"transport_id:[1-9][0-9]*", id_field):
            transports.setdefault(fields[0], []).append(int(id_field.split(":")[1]))
    return transports


def hardware_serial(binary, transport_id):
    serial = adb(binary, "-t", str(transport_id), "shell", "getprop", "ro.serialno")
    if not serial or serial.lower() in {"unknown", "null", "none"} or not serial.strip("0"):
        raise AdbError("Android did not report a usable hardware serial for verification.")
    return serial


def service_serial(name):
    name = name.rstrip(".").removesuffix(".local")
    instance = name.removesuffix(SERVICE_SUFFIX)
    if name.endswith(SERVICE_SUFFIX) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*", instance):
        return name
    return None


def advertised_services(binary):
    services = {}
    for line in adb(binary, "mdns", "services").splitlines():
        fields = line.split()
        if len(fields) < 3 or fields[1].rstrip(".") != SERVICE_TYPE:
            continue
        name = fields[0].rstrip(".").removesuffix(".local").removesuffix(SERVICE_SUFFIX)
        service = service_serial(name + SERVICE_SUFFIX)
        if service:
            services.setdefault(service, set()).add(fields[2])
    return services


def enrolled_service(binary, serial):
    service = service_serial(serial)
    if service:
        return service
    if ":" in serial:
        try:
            matches = [name for name, addresses in advertised_services(binary).items() if addresses == {serial}]
        except AdbError:
            return None  # The current transport still works without discovery.
        if len(matches) == 1:
            return matches[0]
    return None


def pick_transport(transports, *serials):
    for serial in serials:
        if not serial:
            continue
        ids = transports.get(serial, [])
        if len(ids) > 1:
            raise AdbError("ADB reports multiple live transports with that serial. Select a unique transport.")
        if ids:
            return serial, ids[0]
    return None


def resolve_transport(binary, device, explicit_serial):
    known_serials = (explicit_serial,) if explicit_serial else (device["service"], device["adb_serial"])
    found = pick_transport(live_transports(binary), *known_serials)
    service = device["service"]
    if not found and not explicit_serial and service:
        connected = False
        for attempt in range(5):
            if attempt:
                time.sleep(0.4)
            found = pick_transport(live_transports(binary), *known_serials)
            if found:
                break
            if connected:
                continue
            addresses = advertised_services(binary).get(service, set())
            if len(addresses) > 1:
                raise AdbError("The saved service advertises multiple endpoints. Verify the current port on the phone.")
            if addresses:
                adb(binary, "connect", service)
                connected = True

    if not found:
        raise AdbError("No matching live transport. Check Wireless debugging and the current port, "
                       "or connect USB and resolve with --serial using the resulting serial.")
    serial, transport_id = found
    if hardware_serial(binary, transport_id) != device["hardware_serial"]:
        raise DeviceIdentityError("The live transport reports a different device. Check the selected phone.")
    return {"alias": device["alias"], "adb_serial": serial, "transport_id": transport_id}


def local_endpoint(serial):
    host, separator, port = serial.rpartition(":")
    if not separator or not re.fullmatch(r"[0-9]{1,5}", port) or not 1 <= int(port) <= 65535:
        return None
    try:
        address = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return None
    networks = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7")
    return serial if any(address in ipaddress.ip_network(network) for network in networks) else None


def reconnect(binary, device, endpoint):
    if endpoint and not pick_transport(live_transports(binary), device["service"], device["adb_serial"]):
        try:
            advertised = device["service"] and advertised_services(binary).get(device["service"])
        except AdbError:
            advertised = False
        if not advertised:
            adb(binary, "connect", endpoint)
    return resolve_transport(binary, device, None)


def restore_wireless(binary, database, args):
    previous = None
    while True:
        device = database.execute("SELECT * FROM devices WHERE alias = ?", (args.alias,)).fetchone()
        if device is None:
            raise AdbError("Unknown alias. Connect and enroll the phone first.")
        endpoint = local_endpoint(device["adb_serial"])
        if not device["service"] and not endpoint:
            raise AdbError("Enroll a paired mDNS service or the phone's exact private Wi-Fi endpoint first.")
        try:
            result = reconnect(binary, device, endpoint)
        except AdbError as error:
            if not args.watch or isinstance(error, DeviceIdentityError):
                raise
            status = str(error)
            if status != previous:
                print(f"{args.alias}: {status}", file=sys.stderr, flush=True)
            previous = status
        else:
            if not args.watch:
                return result
            if previous != result:
                print(json.dumps(result), flush=True)
            previous = result
        time.sleep(30)


def screenshot(binary, target, path):
    command = [binary, "-t", str(target["transport_id"]), "exec-out", "screencap", "-p"]
    try:
        result = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=15)
    except subprocess.TimeoutExpired as error:
        raise AdbError("Screen capture timed out. Verify the phone is still connected.") from error
    if result.returncode or not result.stdout.startswith(b"\x89PNG\r\n\x1a\n"):
        raise AdbError("ADB did not return a PNG. Check the phone state and Android screen-capture restrictions.")
    with path.open("xb") as output:
        try:
            output.write(result.stdout)
            output.flush()
        except OSError:
            output.close()
            path.unlink(missing_ok=True)
            raise
    return {"alias": target["alias"], "png": str(path.resolve())}


def open_registry(state_dir):
    state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    database = sqlite3.connect(state_dir / "devices.sqlite3")
    database.row_factory = sqlite3.Row
    database.execute("""
        CREATE TABLE IF NOT EXISTS devices (
            alias TEXT PRIMARY KEY,
            hardware_serial TEXT NOT NULL,
            adb_serial TEXT NOT NULL,
            service TEXT
        )
    """)
    return database


def run(args, database):
    if args.command == "list":
        rows = database.execute("SELECT alias FROM devices ORDER BY alias")
        return [row["alias"] for row in rows]
    if args.command == "forget":
        with database:
            change = database.execute("DELETE FROM devices WHERE alias = ?", (args.alias,))
        return {"alias": args.alias, "forgotten": bool(change.rowcount)}

    binary = find_adb(args.adb)
    if not binary:
        raise AdbError("ADB was not found. Use doctor or pass --adb PATH.")
    if args.command == "reconnect":
        return restore_wireless(binary, database, args)
    if args.command in {"resolve", "screenshot", "inspect", "tap-node", "indicator", "companion-check"}:
        device = database.execute("SELECT * FROM devices WHERE alias = ?", (args.alias,)).fetchone()
        if device is None:
            raise AdbError("Unknown alias. Enroll an explicitly selected device first.")
        target = resolve_transport(binary, device, args.serial)
        transport_id = target["transport_id"]
        if args.command == "screenshot":
            return screenshot(binary, target, host_path(args.path))
        if args.command == "indicator":
            return automation_indicator(binary, transport_id, args.operation, args.session)
        if args.command == "companion-check":
            return companion_status(binary, transport_id)
        if args.command in {"inspect", "tap-node"}:
            screen = inspect_screen(binary, transport_id)
            items = screen["elements"]
            if args.command == "tap-node":
                scope = f"{args.alias}:{device['hardware_serial']}"
                return tap_element(binary, transport_id, items, args.id, args.label, screen_only=args.review,
                                   approval=args.approval, scope=scope, password_field=screen["password_field"],
                                   screen_packages=screen["packages"])
            return {"packages": screen["packages"], "password_field": screen["password_field"],
                    "element_count": len(items), "elements": [
                {**{key: value for key, value in node.items() if key != "target"},
                 "text": node["text"][:200], "description": node["description"][:200],
                 "tap_center": node["target"]["center"] if node["target"] else None}
                for node in items[:args.limit]
            ]}
        return target

    selected = pick_transport(live_transports(binary), args.serial)
    if selected is None:
        raise AdbError("The selected serial is not in the device state. Verify with adb devices -l.")
    serial, transport_id = selected
    identity = hardware_serial(binary, transport_id)
    service = enrolled_service(binary, serial)
    with database:
        change = database.execute("""
            INSERT INTO devices (alias, hardware_serial, adb_serial, service) VALUES (?, ?, ?, ?)
            ON CONFLICT(alias) DO UPDATE SET adb_serial = excluded.adb_serial,
                service = COALESCE(excluded.service, devices.service)
            WHERE devices.hardware_serial = excluded.hardware_serial
        """, (args.alias, identity, serial, service))
        if not change.rowcount:
            raise AdbError("This alias belongs to a different device. Choose another alias.")
        saved = database.execute("SELECT service FROM devices WHERE alias = ?", (args.alias,)).fetchone()
    return {"alias": args.alias, "adb_serial": serial, "service": saved["service"]}


def main():
    profile = os.environ.get("HERMES_HOME") or os.environ.get("OPENCLAW_STATE_DIR")
    previous_state = Path.home() / ".hermes" / "android-adb"
    if profile:
        state_dir = Path(profile) / "android-adb"
    elif (previous_state / "devices.sqlite3").is_file():
        state_dir = previous_state
    else:
        state_dir = Path.home() / ".android-adb"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adb", help="Override the ADB executable with a name or an absolute path")
    parser.add_argument("--state-dir", type=Path, default=state_dir, help="Alias registry directory")
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("doctor", help="Check ADB, device states, and common host issues")
    check.add_argument("--mode", choices=("usb", "wifi"), default="wifi")
    debug = commands.add_parser("troubleshoot", help="Diagnose host, transport, registry and private bridge issues")
    debug.add_argument("--mode", choices=("auto", "usb", "wifi"), default="auto")
    debug.add_argument("--alias", help="Inspect the saved alias without connecting to it")
    debug.add_argument("--endpoint", help="Optional TCP probe of the phone's exact local IP:connection-port")
    debug.add_argument("--ssh-alias", help="Optional check of one preconfigured private SSH bridge")
    convert_path = commands.add_parser("host-path", help="Print the correct host file path for the selected ADB client")
    convert_path.add_argument("path", help="Local file path to pass to adb install, push, or pull")
    commands.add_parser("setup-sdk", help="Install Platform-Tools using the existing Android SDK Manager")
    bridge = commands.add_parser("bridge-check", help="Check an existing private SSH bridge and its local ADB")
    bridge.add_argument("ssh_alias")
    commands.add_parser("list", help="List saved device aliases")
    enroll = commands.add_parser("enroll", help="Save an explicitly selected, connected device")
    enroll.add_argument("alias")
    enroll.add_argument("serial", help="Exact serial from adb devices -l")
    resolve = commands.add_parser("resolve", help="Reconnect and verify a recorded device")
    resolve.add_argument("alias")
    resolve.add_argument("--serial", help="Exact serial of a manually connected transport")
    restore = commands.add_parser("reconnect", help="Restore an enrolled, still-authorized wireless ADB connection")
    restore.add_argument("alias")
    restore.add_argument("--watch", action="store_true", help="Keep trying the enrolled connection every 30 seconds")
    image = commands.add_parser("screenshot", help="Save a verified device's screen as a local PNG")
    image.add_argument("alias")
    image.add_argument("path", type=Path, help="New PNG file to create")
    image.add_argument("--serial", help="Exact serial of a manually connected transport")
    inspect = commands.add_parser("inspect", help="Read visible Android UI elements")
    inspect.add_argument("alias")
    inspect.add_argument("--serial", help="Exact serial of a manually connected transport")
    inspect.add_argument("--limit", type=int, default=60, choices=range(1, 201), metavar="1–200")
    tap = commands.add_parser("tap-node", help="Tap one enabled UI element by exact ID or label")
    tap.add_argument("alias")
    tap.add_argument("--serial", help="Exact serial of a manually connected transport")
    selector = tap.add_mutually_exclusive_group(required=True)
    selector.add_argument("--id", help="Exact Android resource ID")
    selector.add_argument("--label", help="Exact visible label or accessibility description")
    checkpoint = tap.add_mutually_exclusive_group()
    checkpoint.add_argument("--review", action="store_true", help="Inspect the decision without tapping")
    checkpoint.add_argument("--approval", help="Current review code, after a task-specific user confirmation")
    indicator = commands.add_parser("indicator", help="Show or clear the optional Android activity notification")
    indicator.add_argument("alias")
    indicator.add_argument("operation", choices=("start", "refresh", "stop"))
    indicator.add_argument("--session", help="Session token returned by start")
    indicator.add_argument("--serial", help="Exact serial of a manually connected transport")
    verify = commands.add_parser("companion-check", help="Verify the companion and report readable debugging settings")
    verify.add_argument("alias")
    verify.add_argument("--serial", help="Exact serial of a manually connected transport")
    commands.add_parser("forget", help="Remove a device alias from the local registry").add_argument("alias")

    args = parser.parse_args()
    if getattr(args, "alias", None) is not None and not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", args.alias):
        parser.error("Use a device alias with up to 64 lowercase letters, numbers, and hyphens.")
    if args.command == "tap-node":
        if not (args.id or args.label or "").strip():
            parser.error("Supply a nonempty resource ID or label.")
        if args.approval is not None and not re.fullmatch(r"[0-9a-f]{24}", args.approval):
            parser.error("Use the review code returned by tap-node --review.")
    if args.command == "indicator":
        if args.operation != "start" and not args.session:
            parser.error("Refresh and stop require the session token returned by start.")
        if args.session and not re.fullmatch(r"[0-9a-f]{16}", args.session):
            parser.error("Use the 16-character hexadecimal indicator session token.")
    try:
        if args.command == "doctor":
            result = doctor(find_adb(args.adb), args.mode)
        elif args.command == "troubleshoot":
            result = troubleshoot(args.adb, args.mode, host_path(args.state_dir), args.alias, args.endpoint, args.ssh_alias)
        elif args.command == "host-path":
            binary = find_adb(args.adb)
            if not binary:
                raise AdbError("ADB was not found. Use troubleshoot or pass --adb PATH.")
            result = {"adb": binary, "path": android_client_path(binary, args.path)}
        elif args.command == "bridge-check":
            result = bridge_check(args.ssh_alias)
        elif args.command == "setup-sdk":
            result = setup_sdk()
        else:
            with closing(open_registry(host_path(args.state_dir))) as database:
                result = run(args, database)
    except KeyboardInterrupt:
        return
    except (AdbError, OSError, sqlite3.Error) as error:
        parser.exit(1, f"android-adb: {error}\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
