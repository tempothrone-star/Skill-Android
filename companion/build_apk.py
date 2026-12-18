#!/usr/bin/env python3
"""Build Agent Activity using the Android SDK and JDK, without external app libraries."""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import zipfile


SOURCE = Path(__file__).resolve().parent
MIN_API = "21"
TARGET_API = "36"


def sdk_tool(build_tools, name, script=False):
    suffix = (".bat" if script else ".exe") if os.name == "nt" else ""
    return build_tools / (name + suffix)


def run(*command):
    subprocess.run([str(arg) for arg in command], check=True)


def build(sdk, tools_version, destination, keystore, alias):
    platform = sdk / "platforms" / f"android-{TARGET_API}" / "android.jar"
    tools = sdk / "build-tools" / tools_version
    aapt = sdk_tool(tools, "aapt2")
    d8 = sdk_tool(tools, "d8", script=True)
    zipalign = sdk_tool(tools, "zipalign")
    apksigner = sdk_tool(tools, "apksigner", script=True)
    javac = shutil.which("javac")
    for path in (platform, aapt, d8, zipalign, apksigner):
        if not path.is_file():
            raise FileNotFoundError(path)
    if javac is None:
        raise FileNotFoundError("Install a JDK and put javac on PATH.")

    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as directory:
        workspace = Path(directory)
        generated = workspace / "generated"
        classes = workspace / "classes"
        generated.mkdir()
        classes.mkdir()
        resources = workspace / "resources.zip"
        unaligned = workspace / "unaligned.apk"
        aligned = workspace / "aligned.apk"
        dex = workspace / "dex.zip"

        run(aapt, "compile", "--dir", SOURCE / "res", "-o", resources)
        run(aapt, "link", "-I", platform, "--manifest", SOURCE / "AndroidManifest.xml", "--java", generated,
            "--min-sdk-version", MIN_API, "--target-sdk-version", TARGET_API, "-o", unaligned, resources)
        sources = sorted((SOURCE / "src").rglob("*.java")) + sorted(generated.rglob("*.java"))
        run(javac, "--release", "8", "-classpath", platform, "-d", classes, *sources)
        run(d8, "--lib", platform, "--min-api", MIN_API, "--output", dex, *sorted(classes.rglob("*.class")))

        with zipfile.ZipFile(dex) as code, zipfile.ZipFile(unaligned, "a", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("classes.dex", code.read("classes.dex"))
        run(zipalign, "-f", "4", unaligned, aligned)
        if keystore:
            signed = workspace / "signed.apk"
            password = []
            if os.environ.get("ANDROID_ADB_KEYSTORE_PASSWORD"):
                password = ["--ks-pass", "env:ANDROID_ADB_KEYSTORE_PASSWORD"]
            run(apksigner, "sign", "--ks", keystore, "--ks-key-alias", alias, *password,
                "--v4-signing-enabled", "false", "--out", signed, aligned)
            run(apksigner, "verify", signed)
            signed.replace(destination)
        else:
            aligned.replace(destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sdk", type=Path, default=os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT"))
    parser.add_argument("--build-tools", default="36.0.0")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--keystore", type=Path)
    parser.add_argument("--key-alias")
    args = parser.parse_args()
    if args.sdk is None:
        parser.error("Set ANDROID_HOME or pass --sdk to select the Android SDK.")
    if bool(args.keystore) != bool(args.key_alias):
        parser.error("Supply --keystore and --key-alias together for an installable APK.")
    try:
        build(args.sdk.expanduser().resolve(), args.build_tools, args.out.expanduser().resolve(),
              args.keystore.expanduser().resolve() if args.keystore else None, args.key_alias)
    except (OSError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Build failed: {error}\n")
    print(f"Built {'signed' if args.keystore else 'unsigned'} APK: {args.out}")


if __name__ == "__main__":
    main()
