#!/usr/bin/env python3
"""Find, download, and start AnyDesk for attended remote help."""

import argparse
import hashlib
from html.parser import HTMLParser
from http.client import HTTPException
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from anydesk_help import desktop_context, find_client, launch


VENDOR = "download.anydesk.com"
PAGES = "https://www.anydesk.com/en/downloads"
SUPPORT = "https://support.anydesk.com/supported-operating-systems"
TARGETS = {"windows": "windows", "macos": "mac-os", "linux": "linux",
           "raspberry-pi": "raspberry-pi", "freebsd": "freebsd",
           "android": "android", "chromeos": "chrome-os", "ios": "ios", "tvos": "apple-tv"}
ARCHES = {"x86_64": "amd64", "x64": "amd64", "amd64": "amd64", "aarch64": "arm64",
          "arm64": "arm64", "i386": "i386", "i486": "i386", "i686": "i386", "x86": "i386",
          "armv7l": "armhf", "armhf": "armhf"}
DIRECT_DOWNLOADS = {"windows": "AnyDesk.exe", "macos": "anydesk.dmg"}
STORE_STEPS = {
    "android": ["On the phone, install the standard AnyDesk client from Google Play.",
                "For attended sharing, open Agent Activity and tap Set up remote help. Follow AnyDesk's own prompt if a control plugin is needed."],
    "chromeos": ["Install AnyDesk from Google Play on a supported Chromebook. Ask the administrator if Google Play is managed.",
                 "AnyDesk supports viewing a Chromebook remotely. Use a supported desktop for the skill's caller helper."],
    "ios": ["Install AnyDesk from the App Store on the iPhone or iPad.",
            "Use the app's supported viewing features. Keep Android approval on the Android phone."],
    "tvos": ["Install AnyDesk from the Apple TV App Store. Use a supported desktop for the skill's caller helper."],
}
MAX_CATALOG = 2 * 1024 * 1024
MAX_INSTALLER = 96 * 1024 * 1024


def detect_target(context):
    if context.startswith("wsl-") or sys.platform == "win32":
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    if sys.platform.startswith("freebsd"):
        return "freebsd"
    if sys.platform in ("ios", "tvos", "android"):
        return sys.platform
    if hasattr(sys, "getandroidapilevel") or os.environ.get("ANDROID_ROOT"):
        return "android"
    if sys.platform.startswith("linux"):
        if Path("/mnt/chromeos").is_dir():
            return "chromeos"
        try:
            model = Path("/proc/device-tree/model").read_text(encoding="ascii", errors="replace")
        except OSError:
            model = ""
        return "raspberry-pi" if model.startswith("Raspberry Pi") else "linux"
    return "other"


def local_architecture(target):
    dpkg = shutil.which("dpkg") if target in {"linux", "raspberry-pi"} else None
    if dpkg:
        try:
            result = subprocess.run([dpkg, "--print-architecture"], capture_output=True, text=True,
                                    stdin=subprocess.DEVNULL, check=True, timeout=2)
        except (OSError, subprocess.SubprocessError):
            pass
        else:
            arch = result.stdout.strip().lower()
            if arch in ARCHES:
                return ARCHES[arch]
    return platform.machine().lower()


def setup_plan(target, architecture, requested_format, explicit_client):
    context = desktop_context()
    local = detect_target(context)
    target = local if target == "auto" else target
    architecture = architecture or (local_architecture(target) if local == target else "")
    architecture = ARCHES.get(architecture.lower(), architecture.lower()) or None
    page = f"{PAGES}/{TARGETS[target]}" if target in TARGETS else PAGES
    result = {"target": target, "architecture": architecture, "desktop_context": context, "download_page": page,
              "support": SUPPORT, "client": None, "package_format": None, "steps": []}
    if requested_format in ("deb", "rpm") and target not in ("linux", "raspberry-pi"):
        raise ValueError("DEB and RPM are available for Linux and Raspberry Pi. Use --format auto for this target.")
    if target in STORE_STEPS:
        result["steps"] = STORE_STEPS[target]
        return result
    if target == "other":
        result["steps"] = ["Check the vendor's supported operating systems. If your OS has no client, use a supported desktop to make the call."]
        return result
    if local == target and not context.startswith("wsl-"):
        try:
            result["client"] = str(find_client(explicit_client))
        except ValueError:
            if explicit_client is not None:
                raise
    if context.startswith("wsl-") and target == "windows":
        result["steps"].append("Run the Windows client and finish setup in a native Windows desktop terminal.")
    elif local == target and context in {"headless", "windows-service"}:
        result["steps"].append("Complete setup in the logged-in desktop that will display the AnyDesk window.")
    if result["client"]:
        result["steps"] += ["Open the detected client, then run anydesk_help.py doctor from the helper's desktop.",
                            "Use interactive access and keep Unattended Access disabled."]
    if target == "windows":
        if architecture in {"amd64", "i386"}:
            result["package_format"] = "exe"
        result["steps"] += ["Get the standard Windows executable. In Properties → Digital Signatures, check the AnyDesk publisher.",
                            "Run it directly for portable use, or use the Install AnyDesk button if you need a full installation."]
    elif target == "macos":
        if architecture in {"amd64", "arm64"}:
            result["package_format"] = "dmg"
        result["steps"] += ["Open the official DMG and use the AnyDesk app through Finder. For a permanent copy, follow the vendor's installation steps.",
                            "Use the normal macOS signing checks and permission prompts."]
    else:
        chosen = requested_format
        if chosen == "auto":
            chosen = "deb" if target == "raspberry-pi" else "portable"
        valid_arches = {"linux": {"amd64", "arm64"}, "raspberry-pi": {"arm64"}, "freebsd": {"amd64", "i386"}}
        if architecture in valid_arches[target]:
            result["package_format"] = chosen
        result["steps"].append({
            "deb": "Install the downloaded DEB with your package manager. On a Debian-family desktop, use sudo apt install ./PACKAGE.deb.",
            "rpm": "Install the downloaded RPM with your package manager. Use sudo dnf install ./PACKAGE.rpm on RHEL or sudo zypper install ./PACKAGE.rpm on openSUSE.",
            "portable": "Extract the official TAR.GZ in a user-owned folder and open its AnyDesk executable from your desktop.",
        }[chosen])
    if result["package_format"] is None:
        result["steps"].append("Choose the build for your exact OS and CPU from the official page. For a different device, supply --target and --arch.")
    return result


def trusted_url(url, hosts):
    address = urlsplit(url)
    return (address.scheme == "https" and address.netloc.lower() in hosts and not address.fragment)


class VendorRedirect(HTTPRedirectHandler):
    def __init__(self, hosts):
        self.hosts = hosts

    def redirect_request(self, request, fp, code, message, headers, destination):
        if not trusted_url(destination, self.hosts):
            raise ValueError("AnyDesk redirected to an unexpected host.")
        return super().redirect_request(request, fp, code, message, headers, destination)


def read_vendor(url, hosts, maximum):
    if not trusted_url(url, hosts):
        raise ValueError("Use an official AnyDesk HTTPS source.")
    request = Request(url, headers={"User-Agent": "Skill-Android AnyDesk setup", "Accept-Encoding": "identity"})
    with build_opener(VendorRedirect(hosts)).open(request, timeout=20) as response:
        length = response.headers.get("Content-Length")
        if length is not None and (not length.isascii() or not length.isdecimal() or int(length) > maximum):
            raise ValueError("AnyDesk returned an invalid or oversized download.")
        data = response.read(maximum + 1)
        if not data or len(data) > maximum or (length is not None and len(data) != int(length)):
            raise ValueError("The AnyDesk download was incomplete or larger than expected.")
        return data


class PackageLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            href = dict(attrs).get("href")
            if href and trusted_url(href, {VENDOR}):
                self.urls.append(href)


def catalog_package(plan, html):
    target, arch, kind = (plan[name] for name in ("target", "architecture", "package_format"))
    route = {"freebsd": "freebsd", "raspberry-pi": "rpi"}.get(target, "rpi" if arch == "arm64" else "linux")
    version = r"(\d+(?:\.\d+){1,3})"
    if kind == "portable":
        prefix = "anydesk-freebsd" if target == "freebsd" else "anydesk"
        cpu = "x86_64" if target == "freebsd" and arch == "amd64" else arch
        pattern = rf"/{route}/{prefix}-{version}-{cpu}\.tar\.gz"
    else:
        cpu = {"amd64": "x86_64", "arm64": "aarch64"}[arch] if kind == "rpm" else arch
        pattern = rf"/{route}/anydesk_{version}-(\d+)_{cpu}\.{kind}"
    parser = PackageLinks()
    parser.feed(html)
    matches = []
    for url in parser.urls:
        address = urlsplit(url)
        match = re.fullmatch(pattern, address.path, flags=re.ASCII)
        if match and not address.query:
            revision = int(match[2]) if kind != "portable" else 0
            matches.append((tuple(map(int, match[1].split("."))), revision, url))
    if not matches:
        raise ValueError(f"No matching official package was listed. Open {plan['download_page']} to choose a build.")
    return max(matches)[2]


def package_url(plan):
    if plan["package_format"] is None:
        raise ValueError(f"Use the official setup route at {plan['download_page']} for this target.")
    target = plan["target"]
    if target in DIRECT_DOWNLOADS:
        return f"https://{VENDOR}/{DIRECT_DOWNLOADS[target]}"
    html = read_vendor(plan["download_page"], {"www.anydesk.com", "anydesk.com"}, MAX_CATALOG)
    return catalog_package(plan, html.decode("utf-8", errors="replace"))


def download_package(plan, directory):
    url = package_url(plan)
    destination = directory / Path(urlsplit(url).path).name
    if destination.exists():
        raise FileExistsError(f"{destination} already exists. Choose another download directory.")
    data = read_vendor(url, {VENDOR}, MAX_INSTALLER)
    signatures = {"exe": b"MZ", "deb": b"!<arch>\n", "rpm": b"\xed\xab\xee\xdb", "portable": b"\x1f\x8b"}
    kind = plan["package_format"]
    valid = data[-512:-508] == b"koly" if kind == "dmg" else data.startswith(signatures[kind])
    if not valid:
        raise ValueError("The download did not have the expected AnyDesk installer format.")
    with destination.open("xb") as file:
        try:
            file.write(data)
            file.flush()
        except BaseException:
            file.close()
            destination.unlink(missing_ok=True)
            raise
    return {"file": str(destination), "url": url, "sha256": hashlib.sha256(data).hexdigest(), "steps": plan["steps"]}


def open_client(explicit):
    context = desktop_context()
    if context.startswith("wsl-"):
        raise ValueError("Open the Windows client from the native Windows desktop.")
    if detect_target(context) in (*STORE_STEPS, "other"):
        raise ValueError("Run plan for this OS and open AnyDesk on a supported device.")
    launch(find_client(explicit))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--anydesk", type=Path, help="absolute path to a trusted local AnyDesk executable")
    commands = parser.add_subparsers(dest="mode", required=True)
    plan = commands.add_parser("plan", help="show the official setup route for a platform")
    download = commands.add_parser("download", help="save an official desktop package without running it")
    download.add_argument("--out-dir", type=Path, required=True, help="existing folder to receive the package")
    commands.add_parser("open-client", help="open the installed or trusted portable client without sending a request")
    for command in (plan, download):
        command.add_argument("--target", default="auto", choices=("auto", *TARGETS, "other"))
        command.add_argument("--arch", help="target CPU, for example amd64 or arm64")
        command.add_argument("--format", default="auto", choices=("auto", "portable", "deb", "rpm"))
    args = parser.parse_args()
    try:
        if args.mode == "open-client":
            open_client(args.anydesk)
            print(json.dumps({"state": "opened_client", "next": "Run anydesk_help.py doctor on this desktop."}))
            return
        result = setup_plan(args.target, args.arch, args.format, args.anydesk)
        if args.mode == "download":
            directory = args.out_dir.expanduser().absolute()
            if not directory.is_dir():
                raise ValueError("Choose an existing output directory.")
            result = download_package(result, directory)
        print(json.dumps(result, indent=2, ensure_ascii=True))
    except (OSError, ValueError, HTTPException, subprocess.SubprocessError) as error:
        parser.exit(1, f"AnyDesk setup: {error}\n")


if __name__ == "__main__":
    main()
