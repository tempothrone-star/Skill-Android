#!/usr/bin/env python3
"""Prepare an attended AnyDesk request on the helper's desktop."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time


DOWNLOAD = "https://anydesk.com/en/downloads"
REQUEST_TYPE = "skill-android-anydesk"
REQUEST_VERSION = 1
REQUEST_MAX_AGE = 600
MAX_REQUEST_BYTES = 1024
ANYDESK_ID = re.compile(r"[1-9][0-9]{8,9}")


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


def local_id(client):
    identity = re.sub(r"[ \u00a0\u202f-]", "", client_query(client, "--get-id"))
    if not ANYDESK_ID.fullmatch(identity):
        raise ValueError("The local AnyDesk ID is unavailable. Open the client on this desktop, wait until it is online, and retry.")
    return identity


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
        request = json.loads(raw.decode("utf-8"))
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


def verify_caller(client, request):
    if local_id(client) != request["helper_id"]:
        raise ValueError("This desktop's AnyDesk ID differs from the helper ID selected on the phone.")


def launch(client, phone_id):
    if sys.platform == "darwin":
        app = client.resolve().parent.parent.parent
        if app.suffix.lower() != ".app":
            raise ValueError("Point --anydesk to the executable inside the installed AnyDesk app bundle.")
        subprocess.run(["/usr/bin/open", "-a", str(app), f"anydesk:{phone_id}"],
                       stdin=subprocess.DEVNULL, check=True, timeout=10)
    else:
        subprocess.Popen([str(client), phone_id], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--anydesk", type=Path, help="absolute path to a trusted AnyDesk executable")
    commands = parser.add_subparsers(dest="mode", required=True)
    doctor = commands.add_parser("doctor", help="check the local AnyDesk installation")
    doctor.add_argument("--show-id", action="store_true", help="show the local caller ID in this private terminal")
    review = commands.add_parser("review", help="verify a phone request without connecting")
    connect = commands.add_parser("connect", help="send an attended request after review")
    for command in (review, connect):
        command.add_argument("--request", required=True, help="path to the phone's request or - to paste it")
    connect.add_argument("--confirm-phone", help="the exact phone ID the owner approved for a noninteractive launch")
    args = parser.parse_args()
    try:
        if args.mode == "doctor":
            client = find_client(args.anydesk)
            details = {"client": str(client), "version": client_query(client, "--version") or None,
                       "status": client_query(client, "--get-status") or None}
            if args.show_id:
                details["helper_id"] = local_id(client)
            print(json.dumps(details))
            return
        request = read_request(args.request, time.time())
        client = find_client(args.anydesk)
        verify_caller(client, request)
        phone_id = request["phone_id"]
        if args.mode == "review":
            print(json.dumps({"phone_id": phone_id, "helper_matches": True}))
            return
        if args.confirm_phone is not None:
            if args.confirm_phone != phone_id:
                raise ValueError("The confirmed phone ID differs from the one in the request.")
        elif not sys.stdin.isatty():
            raise ValueError("Use review first, then supply the exact owner-approved --confirm-phone ID.")
        elif input(f"Send an attended AnyDesk request to phone {phone_id}? [y/N] ").strip().lower() != "y":
            print("Request cancelled.")
            return
        if time.time() - request["created_at"] >= REQUEST_MAX_AGE:
            raise ValueError("The request expired. Ask the phone owner to create a fresh one.")
        launch(client, phone_id)
        print("Handed the request to AnyDesk. The owner checks the caller ID and approves on the phone.")
    except KeyboardInterrupt:
        parser.exit(130, "\nRequest cancelled.\n")
    except (OSError, EOFError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"AnyDesk help: {error}\n")


if __name__ == "__main__":
    main()
