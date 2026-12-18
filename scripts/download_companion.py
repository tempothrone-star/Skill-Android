#!/usr/bin/env python3
"""Download and verify the published Agent Activity APK for the user to install."""

import argparse
import hashlib
import json
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


RELEASE = "v1.6.0"
APK_URL = f"https://github.com/tempothrone-star/Skill-Android/releases/download/{RELEASE}/Agent-Activity.apk"
APK_SHA256 = "5124c52c7d383fcea69c11c480ca585bb70590ddfc858ae9aecf6fe67cf9bc09"
MAX_BYTES = 8 * 1024 * 1024
ASSET_HOSTS = {"github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"}


class GitHubRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, new_url):
        destination = urlsplit(new_url)
        if destination.scheme != "https" or destination.hostname not in ASSET_HOSTS:
            raise URLError("The GitHub release redirected to an unexpected download host.")
        return super().redirect_request(request, fp, code, message, headers, new_url)


def read_apk(file):
    data = file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES or hashlib.sha256(data).hexdigest() != APK_SHA256:
        raise ValueError("The APK did not match the SHA-256 of the supported GitHub release.")
    return data


def download(destination):
    if destination.exists():
        with destination.open("rb") as saved:
            try:
                read_apk(saved)
            except ValueError as error:
                raise ValueError(f"{destination} already exists with different content. Choose a new output file.") from error
        return

    request = Request(APK_URL, headers={"User-Agent": "Skill-Android APK downloader"})
    with build_opener(GitHubRedirect()).open(request, timeout=25) as response:
        data = read_apk(response)

    with destination.open("xb") as saved:
        try:
            saved.write(data)
            saved.flush()
        except OSError:
            saved.close()
            destination.unlink(missing_ok=True)
            raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path, help="APK filename in an existing writable output folder")
    args = parser.parse_args()
    destination = args.out.expanduser().absolute()
    if destination.suffix.lower() != ".apk":
        parser.error("Use an output filename ending in .apk.")
    try:
        download(destination)
    except (OSError, ValueError) as error:
        parser.exit(1, f"Agent Activity download failed: {error}\n")
    print(json.dumps({"apk": str(destination), "release": RELEASE, "url": APK_URL, "sha256": APK_SHA256}))


if __name__ == "__main__":
    main()
