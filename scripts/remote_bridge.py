#!/usr/bin/env python3
"""Use a phone-owner-approved Android bridge through a pinned OpenSSH connection."""

import argparse
import base64
import binascii
from contextlib import closing
import hashlib
import hmac
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import sqlite3
import subprocess
import sys
import tempfile

from android_adb import find_adb, resolve_transport
from device_actions import inspect_screen, tap_element
from guardrails import SYSTEM_APPROVAL_UI
from host_tools import AdbError, adb, host_path


SSH_COMMAND = "android-adb-bridge-v2"
VERSION = 2
KEY_ALIAS = "android-adb-bridge"
COMPANION = "com.skillandroid.indicator"
LOCAL_NETWORKS = tuple(map(ipaddress.ip_network, (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "fc00::/7", "127.0.0.0/8", "::1/128",
)))
PACKAGE = re.compile(r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+\Z")
RESOURCE = re.compile(r"([A-Za-z0-9_.]+):id/[A-Za-z0-9_.]+\Z")
ALIAS = re.compile(r"[a-z0-9][a-z0-9-]{0,63}\Z")
PROOF = re.compile(r"[0-9a-f]{64}\Z")
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
MAX_PNG = 8 * 1024 * 1024


def bridge_ip(value):
    try:
        address = ipaddress.ip_address(value)
    except ValueError as error:
        raise AdbError("Use the bridge's literal private VPN or local IP address.") from error
    if not any(address in network for network in LOCAL_NETWORKS):
        raise AdbError("Use a private bridge address. Public SSH and ADB endpoints are unsupported.")
    return str(address)


def pinned_host_key(key, expected):
    fields = key.split()
    if len(fields) < 2 or fields[0] != "ssh-ed25519":
        raise AdbError("Provide the bridge's OpenSSH Ed25519 host public key file.")
    try:
        public = base64.b64decode(fields[1], validate=True)
    except (ValueError, binascii.Error) as error:
        raise AdbError("The host public key is invalid.") from error
    prefix = b"\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20"
    if not public.startswith(prefix) or len(public) != len(prefix) + 32:
        raise AdbError("The host public key is invalid.")
    fingerprint = "SHA256:" + base64.b64encode(hashlib.sha256(public).digest()).decode().rstrip("=")
    if not isinstance(expected, str) or not expected.isascii() or not hmac.compare_digest(fingerprint, expected):
        raise AdbError("The host key does not match the independently verified fingerprint. Check with the bridge owner.")
    return f"{KEY_ALIAS} ssh-ed25519 {fields[1]}\n"


def ssh_options(config, known_hosts):
    ssh = shutil.which("ssh")
    if not ssh:
        raise AdbError("Install the OpenSSH client on the agent host.")
    if not isinstance(config["user"], str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]{0,63}", config["user"]):
        raise AdbError("Use a dedicated SSH account name.")
    port = config.get("port", 22)
    if type(port) is not int or not 1 <= port <= 65535:
        raise AdbError("Set the bridge's configured SSH port.")
    host_file = str(known_hosts).replace("\\", "/").replace("%", "%%")
    if any(character in host_file for character in ('"', '\r', '\n')):
        raise AdbError("Use a temporary folder with a standard file path.")
    return [ssh, "-F", "none", "-T", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
            "-o", "GlobalKnownHostsFile=none", "-o", f'UserKnownHostsFile="{host_file}"',
            "-o", f"HostKeyAlias={KEY_ALIAS}", "-o", "HostKeyAlgorithms=ssh-ed25519",
            "-o", "CheckHostIP=no", "-o", "IdentitiesOnly=yes", "-o", "PreferredAuthentications=publickey",
            "-o", "ForwardAgent=no", "-o", "ForwardX11=no",
            "-o", "ConnectTimeout=10", "-o", "ServerAliveInterval=8", "-o", "ServerAliveCountMax=2",
            "-o", "UpdateHostKeys=no", "-i", str(host_path(config["identity_file"]).absolute()),
            "-l", config["user"], "-p", str(port)]


def ssh_command(config, known_hosts):
    return [*ssh_options(config, known_hosts), "-o", "ClearAllForwardings=yes", "--", bridge_ip(config["host"]), SSH_COMMAND]


def client(config, request):
    key_file = host_path(config["host_key_file"])
    entry = pinned_host_key(key_file.read_text(encoding="ascii"), config["fingerprint"])
    with tempfile.TemporaryDirectory(prefix="android-adb-ssh-") as directory:
        known_hosts = Path(directory) / "known_hosts"
        known_hosts.write_text(entry, encoding="ascii")
        try:
            done = subprocess.run(ssh_command(config, known_hosts), input=json.dumps(request).encode(),
                                  capture_output=True, timeout=100, check=False)
        except subprocess.TimeoutExpired as error:
            raise AdbError("The bridge timed out. Inspect the phone before retrying an action.") from error
    if done.returncode:
        detail = done.stderr.decode("utf-8", errors="replace").lower()
        if "host key" in detail or "host identification" in detail:
            raise AdbError("SSH could not verify the pinned bridge host key. Verify the key with the owner.")
        if "permission denied" in detail:
            raise AdbError("The bridge rejected the client key. Verify the restricted authorized key and the SSH account.")
        raise AdbError("SSH could not complete the request. Check the private network and the bridge service.")
    if len(done.stdout) > (MAX_PNG * 4 // 3 + 8192):
        raise AdbError("The bridge response exceeded the supported size.")
    response = json.loads(done.stdout)
    if not isinstance(response, dict) or response.get("version") != VERSION:
        raise AdbError("The SSH server did not return a current Android bridge response. Update the skill on both hosts.")
    if "error" in response:
        raise AdbError(str(response["error"])[:400])
    return response


def phone_access(binary, transport, proof, activity=False, device=None):
    action = "REMOTE_REQUEST" if device else "REMOTE_ACTIVITY" if activity else "REMOTE_CHECK"
    extras = ["--es", "proof", proof]
    if device:
        extras.extend(["--es", "device", device])
    output = adb(binary, "-t", str(transport), "shell", "am", "broadcast", "--user", "current",
                 "-n", COMPANION + "/.IndicatorReceiver", "-a", COMPANION + "." + action, *extras)
    match = re.search(r"Broadcast completed: result=(-?\d+)", output)
    code = int(match[1]) if match else 0
    if code != 1:
        raise AdbError({3: "Enable Agent Activity notifications on the phone.",
                        4: "Start a new sharing timer on the phone and request a connection.",
                        5: "Wake and unlock the phone in person.",
                        6: "Verified remote sharing requires Android 7 or later. Use local authorized ADB on this device.",
                        7: "A connection request is waiting for the phone owner to review. A different request cannot replace it."}
                       .get(code, "Install and open Agent Activity 1.5 or later on the phone."))


def parse_request(stdin):
    raw = stdin.read(4097)
    if len(raw) > 4096:
        raise AdbError("The bridge request is too large.")
    request = json.loads(raw)
    if not isinstance(request, dict) or type(request.get("version")) is not int or request["version"] != VERSION:
        raise AdbError("The bridge expects a current request. Update the skill on both hosts.")
    action = request.get("action")
    device, proof = request.get("device"), request.get("proof")
    if not isinstance(device, str) or not ALIAS.fullmatch(device) or not isinstance(proof, str) or not PROOF.fullmatch(proof):
        raise AdbError("The bridge requires the enrolled device alias and a valid session proof.")
    fields = {"version", "action", "device", "proof"}
    if action in ("pair", "check", "inspect", "screenshot") and set(request) == fields:
        return action, None, device, proof
    if action == "tap" and set(request) == fields | {"id"}:
        identifier = request["id"]
        if isinstance(identifier, str) and len(identifier) <= 250 and RESOURCE.fullmatch(identifier):
            return action, identifier, device, proof
    raise AdbError("This bridge accepts pair, check, inspect, screenshot, or a tap by exact resource ID.")


def bridge_action(args, request):
    action, identifier, device, proof = request
    if device != args.alias:
        raise AdbError("This SSH key points to a different enrolled device. Confirm the alias with the bridge owner.")
    if action == "tap":
        package = RESOURCE.fullmatch(identifier)[1]
        if package not in args.tap_package or package == COMPANION or package == "android" or package.startswith(
                ("com.android.", "com.google.android.permissioncontroller", "com.miui.securitycenter")):
            raise AdbError("This bridge does not allow taps in the requested package.")
    binary = find_adb(args.adb)
    if binary is None:
        raise AdbError("ADB is missing on the bridge. Check the restricted account's Platform-Tools installation.")
    registry_path = (host_path(args.state_dir) / "devices.sqlite3").absolute()
    with closing(sqlite3.connect(registry_path.as_uri() + "?mode=ro", uri=True, timeout=3)) as registry:
        registry.row_factory = sqlite3.Row
        phone = registry.execute("SELECT * FROM devices WHERE alias = ?", (args.alias,)).fetchone()
        if phone is None:
            raise AdbError("The bridge account has no enrolled phone for this key.")
        transport = resolve_transport(binary, phone, None)["transport_id"]
    if action == "pair":
        phone_access(binary, transport, proof, device=device)
        return {"device_alias": device, "waiting_for_owner": True}
    phone_access(binary, transport, proof, activity=action != "check")
    if action == "check":
        return {"ready": True, "device_alias": device, "tap_packages": args.tap_package}
    screen = inspect_screen(binary, transport)
    if screen["password_field"] or any(SYSTEM_APPROVAL_UI.search(package) for package in screen["packages"]):
        raise AdbError("A protected screen is visible. Ask the phone owner to complete it in person.")
    phone_access(binary, transport, proof)
    if action == "screenshot":
        result = subprocess.run([binary, "-t", str(transport), "exec-out", "screencap", "-p"],
                                capture_output=True, timeout=18, stdin=subprocess.DEVNULL)
        if result.returncode or not result.stdout.startswith(PNG_MAGIC) or len(result.stdout) > MAX_PNG:
            raise AdbError("The phone did not return a supported screenshot. Inspect the current screen instead.")
        return {"png": base64.b64encode(result.stdout).decode()}
    if action == "inspect":
        return {"packages": screen["packages"], "elements": [
            {"package": item["package"], "id": item["id"], "text": item["text"][:160],
             "description": item["description"][:160], "enabled": item["enabled"], "clickable": item["clickable"]}
            for item in screen["elements"][:80]
        ]}
    items = screen["elements"]
    if any(item["id"] == identifier and item["package"] != package for item in items):
        raise AdbError("The visible control did not match the approved application.")
    verdict = tap_element(binary, transport, items, identifier, None, screen_only=True, screen_packages=screen["packages"])
    if verdict["decision"] != "allow":
        raise AdbError("This remote control requires an action by the phone owner.")
    return tap_element(binary, transport, items, identifier, None, screen_packages=screen["packages"])


def serve(args):
    if os.environ.get("SSH_ORIGINAL_COMMAND") != SSH_COMMAND:
        raise AdbError("SSH must invoke the current Android bridge protocol through its forced command.")
    try:
        request = parse_request(sys.stdin.buffer)
        lock_file = host_path(args.state_dir) / "remote-bridge.sqlite3"
        with closing(sqlite3.connect(lock_file, timeout=4)) as lock:
            lock.execute("BEGIN IMMEDIATE")
            result = bridge_action(args, request)
        print(json.dumps({"version": VERSION, **result}))
    except AdbError as error:
        print(json.dumps({"version": VERSION, "error": str(error).splitlines()[0][:320]}))
    except sqlite3.OperationalError:
        print(json.dumps({"version": VERSION, "error": "The bridge is busy or its registry is unavailable. Check the enrolled phone and current state."}))
    except (ValueError, OSError, subprocess.SubprocessError):
        print(json.dumps({"version": VERSION, "error": "The bridge request failed. Check the ADB host and phone state."}))


def session_proof(path, start):
    if start:
        proof = secrets.token_hex(32)
        # A renamed private file prevents partially written tokens on an interrupted request.
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="ascii") as stage:
            staged = Path(stage.name)
            try:
                stage.write(proof + "\n")
                stage.close()
                staged.replace(path)
            finally:
                staged.unlink(missing_ok=True)
        return proof
    if not path.is_file():
        raise AdbError("Start a sharing timer on the phone, then run client pair to get a verification code.")
    proof = path.read_text(encoding="ascii").strip()
    if not PROOF.fullmatch(proof):
        raise AdbError("The local session is invalid. Start a new sharing timer and pair again.")
    return proof


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    server = commands.add_parser("serve", help="Run as a restricted OpenSSH forced command")
    server.add_argument("--alias", required=True)
    server.add_argument("--state-dir", required=True)
    server.add_argument("--adb")
    server.add_argument("--tap-package", action="append", default=[])
    remote = commands.add_parser("client", help="Connect to a phone-owner-configured SSH bridge")
    remote.add_argument("--config", type=Path, required=True)
    remote.add_argument("action", choices=("pair", "check", "inspect", "screenshot", "tap"))
    remote.add_argument("--retry", action="store_true", help="Repeat the pending pair request with the same code")
    remote.add_argument("--id")
    remote.add_argument("--out", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "serve":
            if any(not PACKAGE.fullmatch(package) for package in args.tap_package):
                raise AdbError("Use valid Android package names for the tap allowlist.")
            serve(args)
            return
        if args.retry and args.action != "pair":
            raise AdbError("Use --retry only to resend a pending pair request.")
        config_path = host_path(args.config).absolute()
        config = json.loads(config_path.read_text(encoding="utf-8"))
        device = config.get("device_alias")
        if not isinstance(device, str) or not ALIAS.fullmatch(device):
            raise AdbError("Set device_alias in the client config to the phone alias confirmed by the bridge owner.")
        proof = session_proof(config_path.with_name(config_path.name + ".session"), args.action == "pair" and not args.retry)
        request = {"version": VERSION, "action": args.action, "device": device, "proof": proof}
        if args.id:
            request["id"] = args.id
        if (args.action == "tap") != bool(args.id) or (args.action == "screenshot") != bool(args.out):
            raise AdbError("Supply --id for a tap or --out for a screenshot.")
        response = client(config, request)
        if args.action == "pair":
            if response.get("device_alias") != device or response.get("waiting_for_owner") is not True:
                raise AdbError("The expected phone did not acknowledge the request.")
            response["verification_code"] = hashlib.sha256(proof.encode("ascii")).hexdigest()[:8].upper()
        if args.out:
            image = base64.b64decode(response.pop("png"), validate=True)
            if not image.startswith(PNG_MAGIC) or len(image) > MAX_PNG:
                raise AdbError("The bridge returned an invalid screenshot.")
            destination = host_path(args.out)
            with destination.open("xb") as target:
                target.write(image)
            response["screenshot"] = str(destination.absolute())
        print(json.dumps(response))
    except (AdbError, TypeError, KeyError, ValueError, OSError) as error:
        parser.exit(1, f"remote bridge: {error}\n")


if __name__ == "__main__":
    main()
