"""Local Platform-Tools detection and diagnostics for authorized ADB hosts."""

import os
from pathlib import Path, PureWindowsPath
import platform
import re
import shutil
import subprocess


class AdbError(Exception):
    pass


PLATFORM_TOOLS = "https://developer.android.com/tools/releases/platform-tools"
ADB_SERVER_OVERRIDES = ("ADB_SERVER_SOCKET", "ANDROID_ADB_SERVER_ADDRESS", "ANDROID_ADB_SERVER_PORT")


def is_wsl():
    return platform.system() == "Linux" and (
        "microsoft" in platform.release().lower() or bool(os.environ.get("WSL_INTEROP"))
    )


def host_path(value):
    text = str(value)
    if is_wsl() and PureWindowsPath(text).is_absolute():
        converter = shutil.which("wslpath")
        if not converter:
            raise AdbError("Use the mounted Linux path for this Windows file or enable WSL path translation.")
        translated = capture([converter, "-u", str(PureWindowsPath(text))])
        if not translated.startswith("/"):
            raise AdbError("WSL did not return an absolute mounted path. Check that the drive is available.")
        return Path(translated)
    return Path(text).expanduser()


def sdk_roots():
    for key in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        if os.environ.get(key):
            yield host_path(os.environ[key])
    if os.name == "nt":
        local = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        yield local / "Android" / "Sdk"
    elif platform.system() == "Darwin":
        yield Path.home() / "Library" / "Android" / "sdk"
    else:
        yield Path.home() / "Android" / "Sdk"
        yield Path.home() / "Android" / "sdk"
        yield Path("/usr/lib/android-sdk")
        yield Path("/opt/android-sdk")


def sdk_adb(root):
    return root / "platform-tools" / ("adb.exe" if os.name == "nt" else "adb")


def find_adb(override=None):
    return next(adb_candidates(override), None)


def adb_candidates(override=None):
    """Find distinct SDK and PATH executables without launching them."""
    if override:
        binary = shutil.which(str(host_path(override)))
        if binary:
            yield os.path.abspath(binary)
        return

    names = [sdk_adb(Path()).name]
    if is_wsl():
        names.append("adb.exe")
    seen = set()
    search_dirs = [root / "platform-tools" for root in sdk_roots()]
    search_dirs += [Path(directory) for directory in os.get_exec_path() if directory]
    for directory in search_dirs:
        for name in names:
            path = str((directory / name).absolute())
            binary = shutil.which(path)
            if binary:
                key = os.path.normcase(os.path.realpath(binary))
                if key not in seen:
                    seen.add(key)
                    yield os.path.abspath(binary)


def android_client_path(binary, path):
    """Use a Windows path for host-side files passed to Windows ADB from WSL."""
    mounted = host_path(path).absolute()
    if is_wsl() and binary.lower().endswith(".exe"):
        converter = shutil.which("wslpath")
        if not converter:
            raise AdbError("Use the Windows terminal for Windows ADB file transfers, or enable wslpath.")
        converted = capture([converter, "-w", str(mounted)])
        if not PureWindowsPath(converted).is_absolute():
            raise AdbError("The file path is unavailable to Windows ADB. Use a Windows-mounted folder.")
        return converted
    return str(mounted)


def setup_sdk():
    """Install through the official SDK manager, with the user's license flow intact."""
    manager_name = "sdkmanager.bat" if os.name == "nt" else "sdkmanager"
    for root in sdk_roots():
        tools_dir = root / "cmdline-tools"
        if not tools_dir.is_dir():
            continue
        candidates = [tools_dir / "latest", *sorted(tools_dir.iterdir(), reverse=True)]
        for candidate in candidates:
            manager = shutil.which(str(candidate / "bin" / manager_name))
            if manager:
                return install_platform_tools(manager, root)
    raise AdbError(f"SDK Manager was not found in the configured or standard Android SDK. "
                   f"Set ANDROID_HOME to that SDK, or use {PLATFORM_TOOLS}")


def install_platform_tools(manager, root):
    completed = subprocess.run([manager, f"--sdk_root={root.resolve()}", "platform-tools"], check=False)
    if completed.returncode:
        raise AdbError("SDK Manager failed. Check its output for Java, license, network, or SDK permission errors.")
    binary = str(sdk_adb(root))
    return {"adb": binary, "version": adb(binary, "version").splitlines()}


def capture(command, timeout=8):
    try:
        result = subprocess.run(
            command, capture_output=True, encoding="utf-8", errors="replace", timeout=timeout,
            stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired as error:
        raise AdbError(f"{Path(command[0]).name} timed out.") from error
    if result.returncode:
        detail = result.stderr.strip() or result.stdout.strip()
        raise AdbError(detail or f"{Path(command[0]).name} exited with status {result.returncode}.")
    return result.stdout.strip()


def adb(binary, *arguments):
    return capture([binary, *arguments])


def device_states(output):
    states = dict.fromkeys(("device", "offline", "unauthorized", "no_permissions", "other"), 0)
    _, header, rows = output.partition("List of devices attached")
    if not header:
        raise AdbError("The ADB server returned no device-list header.")
    for line in rows.splitlines():
        fields = line.split()
        if len(fields) < 2 or line.startswith("*"):
            continue
        state = fields[1]
        if fields[1:3] == ["no", "permissions"]:
            state = "no_permissions"
        states[state if state in states else "other"] += 1
    return states


def transport_kind(serial, attributes=()):
    if serial.startswith("emulator-"):
        return "emulator"
    if "._adb-tls-connect._tcp" in serial:
        return "wifi_tls"
    if ":" in serial:
        return "direct_tcp"
    if any(field.startswith("usb:") for field in attributes):
        return "usb"
    return "local_or_usb"


def active_transports(output):
    transports = dict.fromkeys(("wifi_tls", "direct_tcp", "usb", "emulator", "local_or_usb"), 0)
    for line in output.splitlines():
        fields = line.split()
        if len(fields) >= 2 and fields[1] == "device":
            transports[transport_kind(fields[0], fields[2:])] += 1
    return transports


def device_fixes(states):
    fixes = []
    if states["unauthorized"]:
        fixes.append("Unlock the selected phone and approve the expected host. For Wi-Fi check Paired devices.")
    if states["offline"]:
        fixes.append("Reconnect the selected transport. For Wi-Fi use the current connection port, or replug USB.")
    if states["no_permissions"]:
        fixes.append("Install your distro's Android udev rules and confirm the ADB account has USB access. Use ADB as that account.")
    return fixes


def doctor(binary, mode):
    report = {"host": f"{platform.system()} {platform.machine()}", "adb": binary, "fixes": []}
    fixes = report["fixes"]
    if not binary:
        fixes.append(f"Install Platform-Tools from {PLATFORM_TOOLS} or run setup-sdk with an existing Android SDK.")
        return report
    try:
        version = adb(binary, "version")
        report["version"] = version.splitlines()
        inventory = adb(binary, "devices", "-l")
        states = device_states(inventory)
    except (AdbError, OSError) as error:
        report["adb_error"] = str(error)
        fixes.append("Verify the binary matches the host OS/CPU and use one Platform-Tools installation for the ADB server.")
        return report
    report["states"] = states
    report["transports"] = active_transports(inventory)
    fixes.extend(device_fixes(states))
    overrides = [key for key in ADB_SERVER_OVERRIDES if os.environ.get(key)]
    if overrides:
        report["adb_server_overrides"] = overrides
        fixes.append("Confirm these variables point to the intended local ADB server before continuing.")
    if mode == "usb" and not states["device"]:
        fixes.append("Try a USB data cable and direct port, enable USB debugging, and approve the RSA prompt. "
                     "On Windows check the OEM ADB driver. For WSL use Windows ADB or attach the USB device explicitly.")
    if mode == "wifi":
        wifi_fixes(report, binary, version)
    return report


def wifi_fixes(report, binary, version):
    fixes = report["fixes"]
    release = re.search(r"^Version (\d+)\.", version, re.MULTILINE)
    if release and int(release[1]) < 37:
        fixes.append("Upgrade to Platform-Tools 37+ for Android 17 trusted-network auto-reconnect.")
    try:
        output = adb(binary, "mdns", "services")
        types = [fields[1].rstrip(".") for fields in (line.split() for line in output.splitlines()) if len(fields) >= 3]
        report["tls_connect_services"] = types.count("_adb-tls-connect._tcp")
        report["tls_pairing_services"] = types.count("_adb-tls-pairing._tcp")
    except AdbError as error:
        report["mdns_error"] = str(error)
    if not report.get("tls_connect_services"):
        fixes.append("Verify Wireless debugging and the trusted network. If the network only blocks discovery, "
                     "connect to the current IP address and connection port on the main Wireless debugging screen.")


def bridge_check(alias):
    """Check one owner-configured SSH host without transferring device identifiers."""
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", alias):
        raise AdbError("Supply one preconfigured SSH alias with letters, digits, dots, underscores or hyphens.")
    ssh = shutil.which("ssh")
    if not ssh:
        raise AdbError("Install an OpenSSH client on the agent host.")
    try:
        output = capture([ssh, "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
                          "-o", "ConnectTimeout=8", "-o", "ClearAllForwardings=yes",
                          "-o", "ForwardAgent=no", "--", alias, "adb", "devices", "-l"], timeout=20)
    except AdbError as error:
        raise AdbError(f"{error}\nVerify the private route, SSH host identity and key access, "
                       "then check that adb is on the bridge account's SSH PATH.") from error
    states = device_states(output)
    fixes = device_fixes(states)
    if not states["device"]:
        fixes.append("SSH reaches the bridge. Check the phone's local USB/Wi-Fi transport on that computer.")
    return {"ssh_alias": alias, "states": states, "fixes": fixes}
