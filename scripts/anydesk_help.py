#!/usr/bin/env python3
"""Prepare an attended AnyDesk request on the helper's desktop."""

import argparse
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

from host_tools import is_wsl


DOWNLOAD = "https://anydesk.com/en/downloads"
DOWNLOAD_PATHS = {"win32": "windows", "darwin": "mac-os", "linux": "linux"}
TROUBLESHOOTING = "https://support.anydesk.com/docs/disconnected-from-the-anydesk-network"
REQUEST_TYPE = "skill-android-anydesk"
REQUEST_VERSION = 1
REQUEST_MAX_AGE = 600
MAX_REQUEST_BYTES = 1024
ANYDESK_ID = re.compile(r"[1-9][0-9]{8,9}")
OFFLINE_STATUSES = {"offline", "disconnected", "not connected"}


def desktop_context():
    if sys.platform.startswith("linux"):
        desktop = "headless"
        if os.environ.get("WAYLAND_DISPLAY"):
            desktop = "wayland"
        elif os.environ.get("DISPLAY"):
            desktop = "x11"
        return f"wsl-{desktop}" if is_wsl() else desktop
    if sys.platform == "win32" and os.environ.get("SESSIONNAME", "").casefold() == "services":
        return "windows-service"
    return "not_checked"


def find_client(explicit):
    if explicit is not None:
        path = explicit.expanduser()
        if not path.is_absolute() or not path.is_file() or (os.name == "nt" and path.suffix.lower() != ".exe"):
            raise ValueError("Give --anydesk the absolute path to the installed AnyDesk executable.")
        return path
    if sys.platform == "darwin":
        candidates = [directory / "AnyDesk.app/Contents/MacOS/AnyDesk"
                      for directory in (Path("/Applications"), Path.home() / "Applications")]
    elif os.name == "nt":
        candidates = [Path(os.environ[name]) / "AnyDesk/AnyDesk.exe"
                      for name in ("ProgramFiles(x86)", "ProgramFiles") if os.environ.get(name)]
    else:
        candidates = []
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    found = shutil.which("AnyDesk.exe" if os.name == "nt" else "anydesk")
    if found:
        return Path(found).absolute()
    raise ValueError(f"AnyDesk was not found. Install it from {DOWNLOAD}, or give --anydesk its absolute path.")


def client_query(client, flag):
    try:
        result = subprocess.run([str(client), flag], stdin=subprocess.DEVNULL, capture_output=True,
                                text=True, errors="replace", check=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return ""
    output = result.stdout.strip()
    return output if len(output) <= 160 and output.isprintable() else ""


def reported_id(client):
    identity = re.sub(r"[ \u00a0\u202f-]", "", client_query(client, "--get-id"))
    return identity if ANYDESK_ID.fullmatch(identity) else None


def unique_fields(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Repeated field in support request.")
    return result


def read_request(source, now):
    if source == "-":
        if sys.stdin.isatty():
            print("Paste the one-line request, then press Enter.", file=sys.stderr)
            raw = sys.stdin.buffer.readline(MAX_REQUEST_BYTES + 1)
        else:
            raw = sys.stdin.buffer.read(MAX_REQUEST_BYTES + 1)
    else:
        with Path(source).expanduser().open("rb") as saved:
            raw = saved.read(MAX_REQUEST_BYTES + 1)
    if len(raw) > MAX_REQUEST_BYTES:
        raise ValueError("The support request is too large.")
    try:
        request = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_fields)
    except (ValueError, RecursionError):
        raise ValueError("Paste or save the one-line request from Agent Activity.") from None
    keys = {"type", "version", "phone_id", "helper_id", "created_at"}
    if (not isinstance(request, dict) or request.keys() != keys
            or request["type"] != REQUEST_TYPE or type(request["version"]) is not int
            or request["version"] != REQUEST_VERSION or type(request["created_at"]) is not int
            or any(not isinstance(request[key], str) or not ANYDESK_ID.fullmatch(request[key])
                   for key in ("phone_id", "helper_id"))):
        raise ValueError("This is not a supported Agent Activity request with two numeric AnyDesk IDs.")
    if request["phone_id"] == request["helper_id"]:
        raise ValueError("The phone and helper must have different AnyDesk IDs.")
    if not -60 <= now - request["created_at"] < REQUEST_MAX_AGE:
        raise ValueError("The request expired or the clocks disagree. Check automatic date and time and create a fresh request.")
    return request


def seconds_left(request):
    return max(0, min(REQUEST_MAX_AGE, math.ceil(REQUEST_MAX_AGE + request["created_at"] - time.time())))


def doctor_report(explicit, show_id, request_source):
    context = desktop_context()
    download_path = "windows" if context.startswith("wsl-") else DOWNLOAD_PATHS.get(sys.platform)
    report = {"platform": sys.platform, "desktop_context": context, "client": None, "version": None,
              "status": None, "caller_id_available": None, "findings": [],
              "download_url": f"{DOWNLOAD}/{download_path}" if download_path else DOWNLOAD}
    findings = report["findings"]
    if context in {"headless", "wsl-headless", "windows-service"}:
        findings.append({"code": "desktop_required",
                         "detail": "Use the logged-in desktop that will display AnyDesk. For WSL, prefer the native Windows terminal."})
    identity = None
    try:
        client = find_client(explicit)
    except ValueError:
        code = "invalid_client_path" if explicit is not None else "client_missing"
        detail = ("Give --anydesk the full path to a trusted AnyDesk executable." if explicit is not None
                  else "Get AnyDesk from the official download page or point --anydesk to the portable client.")
        findings.append({"code": code, "detail": detail})
    else:
        identity = reported_id(client)
        status = client_query(client, "--get-status")
        version = client_query(client, "--version")
        report.update(client=str(client), version=version or None,
                      status=status or None, caller_id_available=identity is not None)
        if not version and not status and identity is None:
            findings.append({"code": "client_unresponsive",
                             "detail": "Open this copy of AnyDesk on the desktop and check for startup errors. Recheck the executable path and OS compatibility."})
        elif status.casefold() in OFFLINE_STATUSES:
            findings.append({"code": "client_offline", "detail": "Open AnyDesk and check its service or network status.",
                             "url": TROUBLESHOOTING})
        elif status.casefold() != "online":
            findings.append({"code": "status_unconfirmed", "detail": "Check the online status in the desktop client."})
        if identity is None and (version or status):
            findings.append({"code": "caller_id_unavailable",
                             "detail": "Open the desktop client and wait for it to show a numeric AnyDesk ID."})
    if show_id:
        report["helper_id"] = identity
    if request_source is not None:
        try:
            request = read_request(request_source, time.time())
        except (OSError, ValueError) as error:
            report["request"] = {"valid": False}
            detail = str(error) if isinstance(error, ValueError) else "The request file could not be read."
            findings.append({"code": "request_unusable", "detail": detail})
        else:
            matches = None if identity is None else identity == request["helper_id"]
            report["request"] = {"valid": True, "helper_matches": matches, "seconds_left": seconds_left(request)}
            if matches is False:
                findings.append({"code": "caller_id_mismatch",
                                 "detail": "Ask the phone owner to create a request for this desktop's AnyDesk ID."})
    return report


def verify_caller(client, request):
    identity = reported_id(client)
    if identity is None:
        raise ValueError("The local AnyDesk ID is unavailable. Open the client on this desktop, wait until it is online, and retry.")
    if identity != request["helper_id"]:
        raise ValueError("This desktop's AnyDesk ID differs from the helper ID selected on the phone.")


def launch(client, phone_id=None):
    if sys.platform == "darwin":
        app = client.resolve().parent.parent.parent
        if app.suffix.lower() != ".app":
            raise ValueError("Point --anydesk to the executable inside the installed AnyDesk app bundle.")
        address = [f"anydesk:{phone_id}"] if phone_id is not None else []
        subprocess.run(["/usr/bin/open", "-a", str(app), *address],
                       stdin=subprocess.DEVNULL, check=True, timeout=10)
    else:
        address = [phone_id] if phone_id is not None else []
        process = subprocess.Popen([str(client), *address], stdin=subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            result = process.wait(timeout=0.5)
        except subprocess.TimeoutExpired:
            return
        if result:
            raise ValueError(f"AnyDesk exited with status {result}. Check the desktop client before retrying.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--anydesk", type=Path, help="absolute path to a trusted AnyDesk executable")
    commands = parser.add_subparsers(dest="mode", required=True)
    doctor = commands.add_parser("doctor", help="check the local AnyDesk installation")
    doctor.add_argument("--show-id", action="store_true", help="show the local caller ID in this private terminal")
    doctor.add_argument("--request", help="include a request check without revealing either ID by default")
    review = commands.add_parser("review", help="verify a phone request without connecting")
    review.add_argument("--offline", action="store_true", help="check format and age without contacting a local client")
    connect = commands.add_parser("connect", help="send an attended request after review")
    for command in (review, connect):
        command.add_argument("--request", required=True, help="path to the phone's request or - to paste it")
    connect.add_argument("--confirm-phone", help="the exact phone ID the owner approved for a noninteractive launch")
    connect.add_argument("--json", action="store_true", help="report the handoff without printing either AnyDesk ID")
    args = parser.parse_args()
    try:
        if args.mode == "doctor":
            print(json.dumps(doctor_report(args.anydesk, args.show_id, args.request)))
            return
        request = read_request(args.request, time.time())
        phone_id = request["phone_id"]
        if args.mode == "review" and args.offline:
            print(json.dumps({"phone_suffix": phone_id[-4:], "helper_matches": None,
                              "seconds_left": seconds_left(request)}))
            return
        client = find_client(args.anydesk)
        if args.mode == "review":
            verify_caller(client, request)
            print(json.dumps({"phone_id": phone_id, "helper_matches": True, "seconds_left": seconds_left(request)}))
            return
        if args.confirm_phone is not None:
            if args.confirm_phone != phone_id:
                raise ValueError("The confirmed phone ID differs from the one in the request.")
        elif not sys.stdin.isatty():
            raise ValueError("Use review first, then supply the exact owner-approved --confirm-phone ID.")
        else:
            print(f"Send an attended AnyDesk request to phone {phone_id}? [y/N] ", end="", file=sys.stderr, flush=True)
            if input().strip().lower() != "y":
                print(json.dumps({"state": "cancelled"}) if args.json else "Request cancelled.")
                return
        verify_caller(client, request)
        status = client_query(client, "--get-status").casefold()
        if status in OFFLINE_STATUSES:
            raise ValueError(f"AnyDesk reports that this desktop is offline. {TROUBLESHOOTING}")
        if time.time() - request["created_at"] >= REQUEST_MAX_AGE:
            raise ValueError("The request expired. Ask the phone owner to create a fresh one.")
        launch(client, phone_id)
        if args.json:
            print(json.dumps({"state": "handed_to_client", "phone_approval": "unverified"}))
        else:
            print("Handed the request to AnyDesk. The owner checks the caller ID and approves on the phone.")
    except KeyboardInterrupt:
        parser.exit(130, "\nRequest cancelled.\n")
    except (OSError, EOFError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"AnyDesk help: {error}\n")


if __name__ == "__main__":
    main()
