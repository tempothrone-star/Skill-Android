#!/usr/bin/env python3
"""Open one pinned, loopback-only SSH forwarding leg for the Android bridge."""

import argparse
import ipaddress
import json
from pathlib import Path
import re
import subprocess
import tempfile

from host_tools import AdbError, host_path
from remote_bridge import pinned_host_key, ssh_options


def port(value):
    if type(value) is not int or not 1024 <= value <= 65535:
        raise AdbError("Forwarding ports must be integers from 1024 through 65535.")
    return value


def relay_host(value):
    if isinstance(value, str):
        try:
            return str(ipaddress.ip_address(value))
        except ValueError:
            if re.fullmatch(r"(?=.{1,253}\Z)(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z0-9-]+", value):
                return value
    raise AdbError("Set the public relay host to its DNS name or literal IP address.")


def forwarding_command(config, known_hosts, role):
    host = relay_host(config["host"])
    slot = port(config["relay_slot"])
    if role == "origin":
        local = port(config["origin_ssh_port"])
        flag, specification = "-R", f"127.0.0.1:{slot}:127.0.0.1:{local}"
    else:
        local = port(config["local_port"])
        flag, specification = "-L", f"127.0.0.1:{local}:127.0.0.1:{slot}"
    return [*ssh_options(config, known_hosts), "-N", "-o", "ExitOnForwardFailure=yes",
            flag, specification, "--", host]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=("origin", "client"))
    parser.add_argument("--config", type=Path, required=True)
    args = parser.parse_args()
    try:
        config = json.loads(host_path(args.config).read_text(encoding="utf-8"))
        public = host_path(config["host_key_file"]).read_text(encoding="ascii")
        entry = pinned_host_key(public, config["fingerprint"])
        with tempfile.TemporaryDirectory(prefix="android-relay-ssh-") as folder:
            known_hosts = Path(folder) / "known_hosts"
            known_hosts.write_text(entry, encoding="ascii")
            process = subprocess.run(forwarding_command(config, known_hosts, args.role), check=False)
        if process.returncode:
            raise AdbError("The relay disconnected or forwarding was denied. Check its key, route, and assigned port.")
    except KeyboardInterrupt:
        return
    except (AdbError, ValueError, TypeError, KeyError, OSError) as error:
        parser.exit(1, f"SSH relay: {error}\n")


if __name__ == "__main__":
    main()
