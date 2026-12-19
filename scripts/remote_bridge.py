#!/usr/bin/env python3
"""Use a phone-owner-approved Android bridge through a pinned OpenSSH connection."""

import argparse
import base64
import binascii
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import hmac
import io
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import sqlite3
import stat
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
CLIENT_FINGERPRINT = re.compile(r"SHA256:[A-Za-z0-9+/]{43}")
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
JPEG_MAGIC = b"\xff\xd8\xff"
MAX_PNG = 8 * 1024 * 1024
USER = re.compile(r"[A-Za-z_][A-Za-z0-9_.-]{0,63}")
READ_ONLY = ("check", "inspect", "screenshot")
SCREENSHOT_FORMATS = ("png", "jpeg")
# Unix socket paths hold 104 bytes on macOS and the BSDs (108 on Linux); ssh adds a 17-byte temporary suffix.
SOCKET_PATH_LIMIT = 104 - 1 - 17
AUDIT_LOG = "bridge-audit.log"
AUDIT_LIMIT = 512 * 1024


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
    if not isinstance(config["user"], str) or not USER.fullmatch(config["user"]):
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


def mux_supported():
    # OpenSSH for Windows has no connection sharing, so reuse stays off there.
    return os.name == "posix"


def mux_directory():
    base = Path("/tmp") if Path("/tmp").is_dir() else Path(tempfile.gettempdir())
    return base / f"android-adb-mux-{os.getuid()}"


def control_path(config):
    """Return the private control-socket path for opt-in SSH connection reuse, or None when it is off."""
    if config.get("multiplex") is not True or not mux_supported():
        return None
    directory = mux_directory()
    directory.mkdir(mode=0o700, exist_ok=True)
    status = directory.lstat()
    if not stat.S_ISDIR(status.st_mode) or status.st_uid != os.getuid() or status.st_mode & 0o077:
        raise AdbError("The SSH connection-reuse folder must be a private directory owned by this account.")
    identity_file = host_path(config["identity_file"]).absolute()
    # Include the file version so replacing credentials at the same path changes the socket.
    credentials = []
    for path in (identity_file, Path(f"{identity_file}.pub"), Path(f"{identity_file}-cert.pub")):
        try:
            key = path.stat()
        except FileNotFoundError:
            if path == identity_file:
                raise AdbError("Set identity_file to an existing SSH identity before enabling connection reuse.") from None
            continue
        credentials.append((str(path), key.st_dev, key.st_ino, key.st_size, key.st_mtime_ns, key.st_ctime_ns))
    identity = json.dumps([config["host"], config.get("port", 22), config["user"], config["fingerprint"],
                           credentials])
    socket = directory / hashlib.sha256(identity.encode("utf-8")).hexdigest()[:16]
    if len(os.fsencode(socket)) > SOCKET_PATH_LIMIT or any(character in str(socket) for character in " %$\"'\r\n"):
        raise AdbError("Use a short, plain temporary folder for SSH connection reuse.")
    return socket


def multiplex_options(config):
    path = control_path(config)
    if path is None:
        return []
    seconds = config.get("multiplex_seconds", 120)
    if type(seconds) is not int or not 10 <= seconds <= 600:
        raise AdbError("Set multiplex_seconds to an integer from 10 through 600.")
    return ["-o", "ControlMaster=auto", "-o", f"ControlPath={path}", "-o", f"ControlPersist={seconds}"]


def ssh_command(config, known_hosts):
    return [*ssh_options(config, known_hosts), "-o", "ClearAllForwardings=yes", *multiplex_options(config),
            "--", bridge_ip(config["host"]), SSH_COMMAND]


def disconnect(config):
    """Close the shared SSH connection, if one is open."""
    path = control_path(config)
    if path is None:
        return {"disconnected": False, "reason": "Connection reuse is off. Set multiplex to true in the client config."}
    ssh = shutil.which("ssh")
    if not ssh:
        raise AdbError("Install the OpenSSH client on the agent host.")
    user, port = config["user"], config.get("port", 22)
    if not isinstance(user, str) or not USER.fullmatch(user) or type(port) is not int or not 1 <= port <= 65535:
        raise AdbError("Check the bridge user and port in the client config.")
    done = subprocess.run([ssh, "-F", "none", "-o", f"ControlPath={path}", "-O", "exit", "-l", user, "-p", str(port),
                           "--", bridge_ip(config["host"])],
                          capture_output=True, timeout=10, stdin=subprocess.DEVNULL, check=False)
    return {"disconnected": done.returncode == 0}


def client(config, request):
    key_file = host_path(config["host_key_file"])
    entry = pinned_host_key(key_file.read_text(encoding="ascii"), config["fingerprint"])
    # A stale shared connection is retried once, but only for actions that cannot change the phone.
    attempts = 2 if control_path(config) and request["action"] in READ_ONLY else 1
    for attempt in range(attempts):
        with tempfile.TemporaryDirectory(prefix="android-adb-ssh-") as directory:
            known_hosts = Path(directory) / "known_hosts"
            known_hosts.write_text(entry, encoding="ascii")
            try:
                done = subprocess.run(ssh_command(config, known_hosts), input=json.dumps(request).encode(),
                                      capture_output=True, timeout=100, check=False)
            except subprocess.TimeoutExpired as error:
                raise AdbError("The bridge timed out. Inspect the phone before retrying an action.") from error
        if done.returncode == 255 and attempt + 1 < attempts and b"mux_client" in done.stderr:
            disconnect(config)
            continue
        break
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


def phone_access(binary, transport, proof, activity=False, device=None, kind=None, client_key=None):
    action = "REMOTE_REQUEST" if device else "REMOTE_ACTIVITY" if activity else "REMOTE_CHECK"
    extras = ["--es", "proof", proof]
    if device:
        extras.extend(["--es", "device", device])
    if kind in ("inspect", "screenshot", "tap"):
        extras.extend(["--es", "kind", kind])
    if client_key:
        extras.extend(["--es", "clientkey", client_key])
    output = adb(binary, "-t", str(transport), "shell", "am", "broadcast", "--user", "current",
                 "-n", COMPANION + "/.IndicatorReceiver", "-a", COMPANION + "." + action, *extras)
    match = re.search(r"Broadcast completed: result=(-?\d+)", output)
    code = int(match[1]) if match else 0
    if code == 1 and client_key:
        raise AdbError("Install Agent Activity 1.7 or later to enforce the configured SSH client key.")
    if code != (9 if client_key else 1):
        raise AdbError({3: "Enable Agent Activity notifications on the phone.",
                        4: "Start a new sharing timer on the phone and request a connection.",
                        5: "Wake and unlock the phone in person.",
                        6: "Verified remote sharing requires Android 7 or later. Use local authorized ADB on this device.",
                        7: "A connection request is waiting for the phone owner to review. A different request cannot replace it.",
                        8: "The approved sharing window belongs to a different client key. Ask the phone owner for a new window."}
                       .get(code, "Install and open Agent Activity 1.5 or later on the phone."))


def client_fingerprint(value):
    if not CLIENT_FINGERPRINT.fullmatch(value):
        raise argparse.ArgumentTypeError("Use the SHA256:... fingerprint printed by ssh-keygen for the client public key.")
    return value


def verified_client_key(expected):
    if expected is None:
        return None
    path = os.environ.get("SSH_USER_AUTH")
    if not path:
        raise AdbError("Set ExposeAuthInfo yes on the origin OpenSSH account to verify the client key.")
    try:
        with Path(path).open("rb") as info:
            raw = info.read(8193)
        fields = raw.split()
        if len(raw) > 8192 or len(fields) != 3 or fields[:2] != [b"publickey", b"ssh-ed25519"]:
            raise ValueError("Expected one Ed25519 authentication entry")
        public = base64.b64decode(fields[2], validate=True)
        header = b"\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20"
        if not public.startswith(header) or len(public) != len(header) + 32:
            raise ValueError("Invalid Ed25519 public key blob")
        actual = "SHA256:" + base64.b64encode(hashlib.sha256(public).digest()).decode("ascii").rstrip("=")
    except (OSError, ValueError) as error:
        raise AdbError("The origin SSH account did not report one usable Ed25519 client key.") from error
    if not hmac.compare_digest(expected, actual):
        raise AdbError("The authenticated SSH client key differs from the configured fingerprint.")
    return actual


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
    if action == "screenshot" and fields < set(request) <= fields | {"max_width", "format"}:
        options = {}
        if "max_width" in request:
            width = request["max_width"]
            if type(width) is not int or not 160 <= width <= 4096:
                raise AdbError("Set max_width to an integer from 160 through 4096.")
            options["max_width"] = width
        if "format" in request:
            if request["format"] not in SCREENSHOT_FORMATS:
                raise AdbError("Set format to png or jpeg.")
            options["format"] = request["format"]
        return action, options, device, proof
    if action == "tap" and set(request) == fields | {"id"}:
        identifier = request["id"]
        if isinstance(identifier, str) and len(identifier) <= 250 and RESOURCE.fullmatch(identifier):
            return action, identifier, device, proof
    raise AdbError("This bridge accepts pair, check, inspect, screenshot, or a tap by exact resource ID.")


def load_pillow():
    try:
        from PIL import Image
    except ImportError:
        return None
    return Image


def shrink_image(png, options):
    """Optionally downscale or re-encode a screenshot on the bridge. Returns (bytes, kind, info)."""
    if not options or (not options.get("max_width") and options.get("format") != "jpeg"):
        return png, "png", {}
    Image = load_pillow()
    if Image is None:
        return png, "png", {"scaled": False, "note": "Install Pillow on the bridge to scale or compress screenshots."}
    try:
        with Image.open(io.BytesIO(png)) as source:
            source.load()
            width, height = source.size
            image = source
            limit = options.get("max_width")
            if limit and width > limit:
                resample = getattr(Image, "Resampling", Image).LANCZOS
                image = source.resize((limit, max(1, round(height * limit / width))), resample)
            kind = "jpeg" if options.get("format") == "jpeg" else "png"
            buffer = io.BytesIO()
            if kind == "jpeg":
                image.convert("RGB").save(buffer, "JPEG", quality=70, optimize=True)
            else:
                image.save(buffer, "PNG", optimize=True)
            info = {"width": image.size[0], "height": image.size[1], "original_width": width, "scaled": image is not source}
    except (OSError, ValueError, Image.DecompressionBombError) as error:
        raise AdbError("The bridge could not scale the screenshot.") from error
    if buffer.tell() > MAX_PNG:
        return png, "png", {"scaled": False, "note": "The converted screenshot exceeded the size limit. Returned the original PNG."}
    return buffer.getvalue(), kind, info


def bridge_action(args, request):
    action, detail, device, proof = request
    identifier = detail if action == "tap" else None
    if device != args.alias:
        raise AdbError("This SSH key points to a different enrolled device. Confirm the alias with the bridge owner.")
    client_key = verified_client_key(getattr(args, "client_fingerprint", None))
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
        phone_access(binary, transport, proof, device=device, client_key=client_key)
        return {"device_alias": device, "waiting_for_owner": True, "client_fingerprint": client_key}
    phone_access(binary, transport, proof, client_key=client_key)
    if action == "check":
        return {"ready": True, "device_alias": device, "tap_packages": args.tap_package,
                "client_key_bound": client_key is not None}
    screen = inspect_screen(binary, transport)
    if screen["password_field"] or any(SYSTEM_APPROVAL_UI.search(package) for package in screen["packages"]):
        raise AdbError("A protected screen is visible. Ask the phone owner to complete it in person.")
    if action == "tap":
        items = screen["elements"]
        if any(item["id"] == identifier and item["package"] != package for item in items):
            raise AdbError("The visible control did not match the approved application.")
        verdict = tap_element(binary, transport, items, identifier, None, screen_only=True, screen_packages=screen["packages"])
        if verdict["decision"] != "allow":
            raise AdbError("This remote control requires an action by the phone owner.")
    phone_access(binary, transport, proof, activity=True, kind=action, client_key=client_key)
    if action == "screenshot":
        result = subprocess.run([binary, "-t", str(transport), "exec-out", "screencap", "-p"],
                                capture_output=True, timeout=18, stdin=subprocess.DEVNULL)
        if result.returncode or not result.stdout.startswith(PNG_MAGIC) or len(result.stdout) > MAX_PNG:
            raise AdbError("The phone did not return a supported screenshot. Inspect the current screen instead.")
        image, kind, info = shrink_image(result.stdout, detail)
        return {kind: base64.b64encode(image).decode(), **info}
    if action == "inspect":
        return {"packages": screen["packages"], "elements": [
            {"package": item["package"], "id": item["id"], "text": item["text"][:160],
             "description": item["description"][:160], "enabled": item["enabled"], "clickable": item["clickable"]}
            for item in screen["elements"][:80]
        ]}
    return tap_element(binary, transport, items, identifier, None, screen_packages=screen["packages"])


def audit(args, request, outcome):
    """Append one metadata-only line to the owner's audit log. Never records proofs or screen contents."""
    try:
        action, detail, device, _ = request or (None, None, None, None)
        entry = {"time": datetime.now(timezone.utc).isoformat(timespec="seconds"), "action": action,
                 "device": device, "ok": outcome == "success", "outcome": outcome}
        if action == "tap":
            entry["target"] = detail
        elif action == "screenshot" and detail:
            entry["options"] = detail
        path = host_path(args.state_dir) / AUDIT_LOG
        # Each request runs in a separate SSH process. Hold the same lock across rotation and append.
        with closing(sqlite3.connect(path.with_suffix(".sqlite3"), timeout=1)) as lock:
            lock.execute("BEGIN IMMEDIATE")
            if path.exists() and path.stat().st_size >= AUDIT_LIMIT:
                path.replace(path.with_name(AUDIT_LOG + ".1"))
            with os.fdopen(os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600), "a", encoding="utf-8") as log:
                log.write(json.dumps(entry, separators=(",", ":")) + "\n")
    except (OSError, sqlite3.Error):
        pass  # A full disk or read-only folder must not take the bridge down.


def show_audit(args):
    path = host_path(args.state_dir) / AUDIT_LOG
    if not 1 <= args.tail <= 500:
        raise AdbError("Use --tail from 1 through 500.")
    entries = []
    if path.is_file():
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines()[-args.tail:]:
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if isinstance(entry, dict):
                entries.append(entry)
    print(json.dumps(entries, indent=2))


def serve(args):
    if os.environ.get("SSH_ORIGINAL_COMMAND") != SSH_COMMAND:
        raise AdbError("SSH must invoke the current Android bridge protocol through its forced command.")
    request = None
    outcome = "failed"
    try:
        request = parse_request(sys.stdin.buffer)
        lock_file = host_path(args.state_dir) / "remote-bridge.sqlite3"
        with closing(sqlite3.connect(lock_file, timeout=4)) as lock:
            lock.execute("BEGIN IMMEDIATE")
            result = bridge_action(args, request)
        print(json.dumps({"version": VERSION, **result}))
        outcome = "success"
    except AdbError as error:
        outcome = "invalid_request" if request is None else "denied"
        print(json.dumps({"version": VERSION, "error": str(error).splitlines()[0][:320]}))
    except sqlite3.OperationalError:
        outcome = "unavailable"
        print(json.dumps({"version": VERSION, "error": "The bridge is busy or its registry is unavailable. Check the enrolled phone and current state."}))
    except (ValueError, OSError, subprocess.SubprocessError):
        if request is None:
            outcome = "invalid_request"
        print(json.dumps({"version": VERSION, "error": "The bridge request failed. Check the ADB host and phone state."}))
    finally:
        audit(args, request, outcome)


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
    server.add_argument("--client-fingerprint", type=client_fingerprint,
                        help="Verify and display the expected Ed25519 client key for this forced command")
    log = commands.add_parser("audit", help="Show the bridge's recent request log (run by the bridge owner)")
    log.add_argument("--state-dir", required=True)
    log.add_argument("--tail", type=int, default=50)
    remote = commands.add_parser("client", help="Connect to a phone-owner-configured SSH bridge")
    remote.add_argument("--config", type=Path, required=True)
    remote.add_argument("action", choices=("pair", "check", "inspect", "screenshot", "tap", "disconnect"))
    remote.add_argument("--retry", action="store_true", help="Repeat the pending pair request with the same code")
    remote.add_argument("--id")
    remote.add_argument("--out", type=Path)
    remote.add_argument("--max-width", type=int, help="Ask the bridge to downscale a screenshot (needs Pillow there)")
    remote.add_argument("--format", choices=SCREENSHOT_FORMATS, help="Screenshot format; jpeg is much smaller")
    args = parser.parse_args()
    try:
        if args.command == "serve":
            if any(not PACKAGE.fullmatch(package) for package in args.tap_package):
                raise AdbError("Use valid Android package names for the tap allowlist.")
            serve(args)
            return
        if args.command == "audit":
            show_audit(args)
            return
        if args.retry and args.action != "pair":
            raise AdbError("Use --retry only to resend a pending pair request.")
        if (args.max_width is not None or args.format) and args.action != "screenshot":
            raise AdbError("Use --max-width and --format only with screenshot.")
        if args.max_width is not None and not 160 <= args.max_width <= 4096:
            raise AdbError("Set --max-width to an integer from 160 through 4096.")
        if (args.action == "tap") != bool(args.id) or (args.action == "screenshot") != bool(args.out):
            raise AdbError("Supply --id for a tap or --out for a screenshot.")
        config_path = host_path(args.config).absolute()
        config = json.loads(config_path.read_text(encoding="utf-8"))
        if args.action == "disconnect":
            print(json.dumps(disconnect(config)))
            return
        device = config.get("device_alias")
        if not isinstance(device, str) or not ALIAS.fullmatch(device):
            raise AdbError("Set device_alias in the client config to the phone alias confirmed by the bridge owner.")
        proof = session_proof(config_path.with_name(config_path.name + ".session"), args.action == "pair" and not args.retry)
        request = {"version": VERSION, "action": args.action, "device": device, "proof": proof}
        if args.id:
            request["id"] = args.id
        if args.max_width is not None:
            request["max_width"] = args.max_width
        if args.format:
            request["format"] = args.format
        response = client(config, request)
        if args.action == "pair":
            if response.get("device_alias") != device or response.get("waiting_for_owner") is not True:
                raise AdbError("The expected phone did not acknowledge the request.")
            response["verification_code"] = hashlib.sha256(proof.encode("ascii")).hexdigest()[:8].upper()
        if args.out:
            kind = "jpeg" if "jpeg" in response else "png"
            image = base64.b64decode(response.pop(kind), validate=True)
            if not image.startswith(JPEG_MAGIC if kind == "jpeg" else PNG_MAGIC) or len(image) > MAX_PNG:
                raise AdbError("The bridge returned an invalid screenshot.")
            response["format"] = kind
            destination = host_path(args.out)
            with destination.open("xb") as target:
                target.write(image)
            response["screenshot"] = str(destination.absolute())
        print(json.dumps(response))
    except (AdbError, TypeError, KeyError, ValueError, OSError, subprocess.SubprocessError) as error:
        parser.exit(1, f"remote bridge: {error}\n")


if __name__ == "__main__":
    main()
