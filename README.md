# Android ADB for Hermes and OpenClaw

One skill for pairing, reconnecting, and operating authorized Android devices. It includes UI inspection and taps by label or ID, Platform-Tools diagnostics, portable screenshots, and a private bridge for 4G/5G or Bluetooth-tethered locations.

## Install

**OpenClaw**

```sh
openclaw skills install git:tempothrone-star/Skill-Android@main
```

You can also clone this repository and run `openclaw skills install ./Skill-Android`. The active agent needs an approved `exec` path to the ADB host. [OpenClaw skill install](https://docs.openclaw.ai/cli/skills) · [OpenClaw exec routing](https://docs.openclaw.ai/tools/exec)

**Hermes**

To have Hermes install and verify everything for you, paste the [Hermes installation prompt](HERMES-INSTALL-PROMPT.md) into the target Hermes chat.

Clone or extract this folder as `android-adb` under the active profile's `skills` directory, normally `~/.hermes/skills`.

```sh
git clone https://github.com/tempothrone-star/Skill-Android.git ~/.hermes/skills/android-adb
```

On Windows PowerShell, use `"$HOME/.hermes/skills/android-adb"` or the equivalent folder in your configured `HERMES_HOME`. Use a clean install directory, or update an existing Git checkout with `git pull --ff-only`. [Hermes skills](https://hermesagent.com/docs/user-guide/features/skills)

Start with `/android-adb help me set up my phone`. Follow the phone's authorization prompts in person. Existing paired hosts generally reconnect without a new pairing code when Android debugging stays available.

For an on-phone activity notification while an agent works, ask `/android-adb send me the Agent Activity APK` or [download the signed APK from GitHub](https://github.com/tempothrone-star/Skill-Android/releases/download/v1.2.0/Agent-Activity.apk). Open the file on Android and follow the installer prompts. The [companion setup guide](references/companion.md) covers the phone-side switch and automatic expiry. The [Android task guide](references/automation.md) covers app navigation, system settings, files, and app testing.

## Host commands

Run from the skill folder using Python 3.9+. On Windows replace `python3` with `py -3` or `python`.

```sh
python3 scripts/android_adb.py doctor --mode wifi
python3 scripts/android_adb.py doctor --mode usb
python3 scripts/android_adb.py setup-sdk
python3 scripts/android_adb.py enroll my-phone "EXACT_SERIAL_FROM_ADB_DEVICES"
python3 scripts/android_adb.py resolve my-phone
python3 scripts/android_adb.py inspect my-phone
python3 scripts/android_adb.py tap-node my-phone --label "Exact label"
python3 scripts/android_adb.py screenshot my-phone new-screen.png
python3 scripts/android_adb.py bridge-check android-host
python3 scripts/download_companion.py --out Agent-Activity.apk
```

- **Windows, macOS and Linux.** Native use requires Python and a supported Platform-Tools binary for the host OS and CPU. Run SDK setup only if the SDK Manager is installed. The [setup guide](references/setup.md) covers official downloads, drivers, udev rules, WSL, and pairing fixes.
- **Other operating systems or remote agents.** Execute ADB on a supported computer near the phone. The [bridge guide](references/remote.md) covers 4G/5G, Bluetooth tethering, and private SSH. Mobile data and Bluetooth carry the link to the bridge. The bridge reaches Android by USB or supported Wi-Fi.
- **State.** The helper writes device aliases under `HERMES_HOME/android-adb`, `OPENCLAW_STATE_DIR/android-adb`, or `~/.android-adb`. It reuses the previous default Hermes registry if present. Pass `--state-dir PATH` before the subcommand to select a specific host registry. Pairing keys are managed by ADB under the account doing the pairing.

Run the hardware-free test suite with `python3 -m unittest discover -s tests`.
