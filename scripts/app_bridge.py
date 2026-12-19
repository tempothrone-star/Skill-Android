#!/usr/bin/env python3
"""Run a timed, owner-approved Agent Activity session without ADB."""

import argparse
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import ExitStack
import hashlib
import ipaddress
import json
import re
import secrets
import shutil
import signal
import socket
import ssl
import struct
import subprocess
import time
from pathlib import Path

from app_network import find_public_route
from remote_bridge import ALIAS, COMPANION, PACKAGE, RESOURCE


MAX_FRAME = 65536
INVITE_WAIT = 600
INVITE_VERSION = 2
HANDSHAKE_LIMIT = 4
PENDING_LIMIT = 16
PEER_LIMIT = 4


def read_exact(sock, size, deadline):
    data = bytearray()
    while len(data) < size:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise socket.timeout("The app bridge frame timed out.")
        sock.settimeout(remaining)
        chunk = sock.recv(size - len(data))
        if not chunk:
            raise EOFError("The connection closed.")
        data.extend(chunk)
    return data


def receive(sock):
    timeout = sock.gettimeout()
    deadline = time.monotonic() + (5 if timeout is None else timeout)
    try:
        size, = struct.unpack("!I", read_exact(sock, 4, deadline))
        if not 1 <= size <= MAX_FRAME:
            raise ValueError("Invalid app bridge message size.")
        value = json.loads(read_exact(sock, size, deadline))
    finally:
        sock.settimeout(timeout)
    if not isinstance(value, dict):
        raise ValueError("Expected an app bridge object.")
    return value


def send(sock, value):
    data = json.dumps(value, ensure_ascii=True).encode("ascii")
    if len(data) > MAX_FRAME:
        raise ValueError("App bridge message exceeds the limit.")
    sock.sendall(struct.pack("!I", len(data)) + data)


def listener(host, port):
    address = ipaddress.ip_address(host)
    server = socket.socket(socket.AF_INET6 if address.version == 6 else socket.AF_INET, socket.SOCK_STREAM)
    try:
        if address.version == 6:
            server.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
        server.bind((str(address), port))
        server.listen(4)
    except OSError:
        server.close()
        raise
    return server


def make_certificate(directory):
    openssl = shutil.which("openssl")
    if not openssl:
        raise ValueError("Install OpenSSL and add its openssl command to PATH.")
    key, cert = directory / "key.pem", directory / "cert.pem"
    subprocess.run([openssl, "req", "-x509", "-newkey", "rsa:2048", "-sha256", "-days", "1", "-nodes",
                    "-subj", "/CN=Agent Activity", "-keyout", str(key), "-out", str(cert)],
                   check=True, timeout=20, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    key.chmod(0o600)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(cert, key)
    fingerprint = hashlib.sha256(ssl.PEM_cert_to_DER_cert(cert.read_text(encoding="ascii"))).hexdigest()
    return context, fingerprint


def authenticate_phone(phone, ticket, deadline):
    try:
        phone.settimeout(max(0.01, deadline - time.monotonic()))
        phone.do_handshake()
        if time.monotonic() >= deadline:
            return False
        phone.settimeout(deadline - time.monotonic())
        hello = receive(phone)
        token = hello.get("ticket", "")
        return (time.monotonic() < deadline and hello.get("version") == INVITE_VERSION
                and isinstance(token, str) and token.isascii() and secrets.compare_digest(token, ticket))
    except (OSError, EOFError, ValueError):
        return False


def wait_for_phone(server, tls, ticket):
    end = time.monotonic() + INVITE_WAIT
    pending = {}
    pool = ThreadPoolExecutor(max_workers=PENDING_LIMIT)
    try:
        while time.monotonic() < end:
            for job in [job for job in pending if job.done()]:
                phone, _, deadline = pending.pop(job)
                if job.result() and time.monotonic() < deadline:
                    try:
                        send(phone, {"ready": True})
                    except OSError:
                        phone.close()
                        continue
                    return phone
                phone.close()
            remaining = min(0.1, max(0.01, end - time.monotonic()))
            if len(pending) >= PENDING_LIMIT:
                wait(pending, timeout=remaining, return_when=FIRST_COMPLETED)
                continue
            server.settimeout(remaining)
            try:
                connection, peer = server.accept()
            except socket.timeout:
                continue
            deadline = min(end, time.monotonic() + HANDSHAKE_LIMIT)
            if sum(item[1] == peer[0] for item in pending.values()) >= PEER_LIMIT:
                connection.close()
                continue
            try:
                phone = tls.wrap_socket(connection, server_side=True, do_handshake_on_connect=False)
            except OSError:
                connection.close()
                continue
            job = pool.submit(authenticate_phone, phone, ticket, deadline)
            pending[job] = (phone, peer[0], deadline)
    finally:
        for job, (phone, _, _) in pending.items():
            try:
                socket.socket.shutdown(phone, socket.SHUT_RDWR)
            except OSError:
                pass
            # Close after the TLS worker has released the socket on every OS.
            job.add_done_callback(lambda _, connection=phone: connection.close())
        pool.shutdown(wait=False, cancel_futures=True)
    raise ValueError("The invitation expired before the phone joined.")


def relay_commands(control, phone, secret, ids, deadline):
    while time.monotonic() < deadline:
        control.settimeout(max(0.1, deadline - time.monotonic()))
        try:
            conn, _ = control.accept()
        except socket.timeout:
            return
        with conn:
            conn.settimeout(min(3, max(0.1, deadline - time.monotonic())))
            try:
                request = receive(conn)
                given = request.get("secret", "")
                if not isinstance(given, str) or not given.isascii() or not secrets.compare_digest(secret, given):
                    continue
                action = request.get("action")
                target = request.get("id")
                if action not in ("check", "inspect", "tap", "stop") or (action == "tap" and target not in ids):
                    send(conn, {"error": "The phone owner did not approve that control."})
                    continue
            except (OSError, EOFError, ValueError):
                continue
            if time.monotonic() >= deadline:
                return
            try:
                phone.settimeout(min(5, max(0.1, deadline - time.monotonic())))
                send(phone, {"action": action, "id": target})
                reply = receive(phone)
            except (OSError, EOFError, ValueError):
                send(conn, {"error": "The phone ended the session. Check its state before retrying an action."})
                return
            try:
                send(conn, reply)
            except OSError:
                pass  # A disconnected local client must check the outcome before retrying.
            if action == "stop":
                return


def serve(args):
    if args.publish and args.host:
        raise ValueError("Omit --host with --publish. The helper supplies the public endpoint.")
    if args.publish and args.port not in (None, 0) and args.port < 1024:
        raise ValueError("Use --port 0 or an unprivileged port for app sharing.")
    if args.host and not re.fullmatch(r"[a-zA-Z0-9.:%-]{1,253}", args.host):
        raise ValueError("Use a DNS name or a literal IP address for the phone endpoint.")
    if (not ALIAS.fullmatch(args.alias) or not PACKAGE.fullmatch(args.package) or args.package == COMPANION
            or args.package.startswith("com.anydesk.")):
        raise ValueError("Use a device alias and an approved app package.")
    ids = list(dict.fromkeys(args.tap_id))
    if len(ids) > 16 or any(not RESOURCE.fullmatch(i) or not i.startswith(args.package + ":id/") or len(i) > 250 for i in ids):
        raise ValueError("Provide up to 16 exact resource IDs from the approved app.")
    if args.router and args.publish not in ("upnp", "auto"):
        raise ValueError("Use --router with --publish upnp or --publish auto.")
    route = find_public_route(args.publish, args.bind, args.router) if args.publish else None
    bind = route.local_addr if route else args.bind or "127.0.0.1"
    host = route.public_addr if route else args.host or bind
    port = args.port if args.port is not None else 0 if route else 9443
    directory = args.state_dir.expanduser().absolute()
    directory.mkdir(mode=0o700)
    invitation = directory / "invitation.json"
    controller = directory / "controller.json"
    try:
        tls, fingerprint = make_certificate(directory)
        ticket, secret = secrets.token_hex(32), secrets.token_hex(32)
        with ExitStack() as connections:
            endpoint = connections.enter_context(listener(bind, port))
            control = connections.enter_context(listener("127.0.0.1", 0))
            port = endpoint.getsockname()[1]
            if route:
                connections.enter_context(route.publish(port, INVITE_WAIT + args.minutes * 60 + 30))
            invite_data = json.dumps({"version": INVITE_VERSION, "host": host, "port": port,
                                      "fingerprint": fingerprint, "ticket": ticket, "alias": args.alias,
                                      "package": args.package, "ids": ids, "minutes": args.minutes}).encode("ascii")
            invitation.write_bytes(invite_data)
            invitation.chmod(0o600)
            controller.write_text(json.dumps({"port": control.getsockname()[1], "secret": secret}), encoding="ascii")
            controller.chmod(0o600)
            code = hashlib.sha256(invite_data).hexdigest()[:16].upper()
            details = {"invite": str(invitation), "verification_code": code, "alias": args.alias}
            if route:
                details["public_route"] = {**route.report(), "port": port}
            print(json.dumps(details), flush=True)
            with wait_for_phone(endpoint, tls, ticket) as phone:
                endpoint.close()
                invitation.unlink(missing_ok=True)
                print(json.dumps({"connected": True, "alias": args.alias}), flush=True)
                relay_commands(control, phone, secret, ids, time.monotonic() + args.minutes * 60)
    finally:
        for name in ("controller.json", "invitation.json", "key.pem", "cert.pem"):
            (directory / name).unlink(missing_ok=True)


def client(args):
    try:
        state = json.loads((args.state_dir.expanduser() / "controller.json").read_text(encoding="ascii"))
    except FileNotFoundError as error:
        raise ValueError("No active app-sharing session. Start a new invitation and approve it on the phone.") from error
    with socket.create_connection(("127.0.0.1", state["port"]), timeout=10) as conn:
        send(conn, {"secret": state["secret"], "action": args.action, "id": args.id})
        response = receive(conn)
    if "error" in response:
        raise ValueError(response["error"])
    print(json.dumps(response))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    server = commands.add_parser("serve", help="Create a private invitation for one phone and start listening")
    server.add_argument("--state-dir", required=True, type=Path, help="New private per-session directory")
    server.add_argument("--bind", help="The local interface address to listen on")
    server.add_argument("--host", help="The DNS name or IP the phone will use")
    server.add_argument("--port", type=int, help="Listener port (9443 locally, automatic with --publish)")
    methods = ("auto", "ipv6", "upnp")
    server.add_argument("--publish", choices=methods, help="Use a public IPv6 address or forward only this TLS listener")
    server.add_argument("--router", help="Use this private router address for UPnP instead of the default gateway")
    server.add_argument("--alias", required=True)
    server.add_argument("--package", required=True, help="The one app package to share")
    server.add_argument("--tap-id", action="append", default=[], help="One exact approved resource ID, repeatable")
    server.add_argument("--minutes", type=int, choices=range(1, 61), default=5, metavar="1–60")
    remote = commands.add_parser("client", help="Use an approved connection from this host account")
    remote.add_argument("--state-dir", required=True, type=Path)
    remote.add_argument("action", choices=("check", "inspect", "tap", "stop"))
    remote.add_argument("--id", help="The exact approved resource ID for tap")
    check = commands.add_parser("network-check", help="Detect a public route without creating a forwarding rule")
    check.add_argument("--method", choices=methods, default="auto")
    check.add_argument("--bind", help="Use this local interface address")
    check.add_argument("--router", help="Use this private router address for UPnP")
    args = parser.parse_args()
    try:
        if args.mode == "serve":
            if args.port is not None and not 0 <= args.port <= 65535:
                raise ValueError("Use a port from 0 through 65535.")
            serve(args)
        elif args.mode == "network-check":
            if args.router and args.method == "ipv6":
                raise ValueError("Use --router with --method upnp or --method auto.")
            print(json.dumps(find_public_route(args.method, args.bind, args.router).report()))
        else:
            if (args.action == "tap") != (args.id is not None):
                raise ValueError("Supply --id only for a tap.")
            client(args)
    except KeyboardInterrupt:
        return
    except (EOFError, OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"app bridge: {error}\n")


def stop_on_term(signum, frame):
    raise KeyboardInterrupt


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, stop_on_term)
    main()
