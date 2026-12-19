# Android ADB for Hermes and OpenClaw

One skill for pairing, reconnecting, and operating authorized Android devices. Use ADB for debugging and file tasks, Agent Activity to share one app without ADB, or AnyDesk for attended remote help.

## Install

**OpenClaw**

```sh
openclaw skills install git:tempothrone-star/Skill-Android@main
```

You can also clone this repository and run `openclaw skills install ./Skill-Android`. The active agent needs an approved `exec` path to the ADB host. [OpenClaw skill install](https://docs.openclaw.ai/cli/skills) · [OpenClaw exec routing](https://docs.openclaw.ai/tools/exec)

**Hermes**

Copy this prompt into the Hermes chat that should use the skill.

```text
Install the complete android-adb skill from https://github.com/tempothrone-star/Skill-Android.git for my active Hermes Agent profile.

1. Find the active profile's skills directory. Use its HERMES_HOME when configured. For the default profile, use ~/.hermes/skills. Clone the project into the android-adb directory there, keeping SKILL.md, scripts, references, and companion together. For a clean existing checkout of this repository, update with git pull --ff-only. If I have a manual install or local edits, stage the fresh copy and keep a dated backup outside the scanned skills directory before replacing it.
2. Use skill_view(name="android-adb") to verify Hermes loads the intended copy and can see references, scripts/android_adb.py, scripts/app_bridge.py, scripts/anydesk_setup.py, scripts/anydesk_help.py, and scripts/download_companion.py. If the command is missing from the current session, tell me to run /reload skills. The command to use afterward is /android-adb.
3. Use the installed skill's download_companion.py helper to fetch and verify the signed Agent Activity APK from GitHub Releases. Send me the verified file when this chat supports attachments, and include the direct release download. Tell me to open the APK on my phone, then open Agent Activity, enable Show activity indicator, and allow notifications if asked.
4. When I ask to connect a phone, run the skill's doctor on the computer that can reach it and use troubleshoot for unclear failures. Guide me through Android's Wireless debugging pairing or USB approval on the phone. Use a private ADB bridge when the Hermes terminal cannot reach the phone directly, and follow the skill's device guardrails for automation.
5. If I ask to keep ADB off, use references/app-sharing.md and help me approve an app-sharing invitation in Agent Activity. If I ask to restore wireless ADB after the PC restarts, use references/reconnect.md under the already-paired host account. For attended AnyDesk help, use references/anydesk.md. If a client is missing, use anydesk_setup.py plan and references/anydesk-setup.md for the official platform setup. Run anydesk_help.py doctor --request PATH on the helper's desktop, or review --offline --request PATH from a hosted session. Send a connection request only after I confirm the exact phone ID.

Report the installed path, whether Hermes loaded the skill, and whether the APK download was verified.
```

Clone or extract this folder as `android-adb` under the active profile's `skills` directory, normally `~/.hermes/skills`.

```sh
git clone https://github.com/tempothrone-star/Skill-Android.git ~/.hermes/skills/android-adb
```

On Windows PowerShell, use `"$HOME/.hermes/skills/android-adb"` or the equivalent folder in your configured `HERMES_HOME`. Use a clean install directory, or update an existing Git checkout with `git pull --ff-only`. [Hermes skills](https://hermesagent.com/docs/user-guide/features/skills)

Start with `/android-adb help me set up my phone`. Follow the phone's authorization prompts in person. Existing paired hosts generally reconnect without a new pairing code when Android debugging stays available.

For on-phone setup and activity notifications, ask `/android-adb send me the Agent Activity APK` or [download the signed APK from GitHub](https://github.com/tempothrone-star/Skill-Android/releases/download/v1.8.0/Agent-Activity.apk). The same APK installs on Android 5.0 and later. App sharing without ADB requires Android 7 or later. [Companion setup guide](references/companion.md) · [Android task guide](references/automation.md)

## Host commands

Run from the skill folder using Python 3.9+. On Windows replace `python3` with `py -3` or `python`.

```sh
python3 scripts/android_adb.py doctor --mode wifi
python3 scripts/android_adb.py doctor --mode usb
python3 scripts/android_adb.py troubleshoot --mode wifi --alias my-phone
python3 scripts/android_adb.py setup-sdk
python3 scripts/android_adb.py enroll my-phone "EXACT_SERIAL_FROM_ADB_DEVICES"
python3 scripts/android_adb.py resolve my-phone
python3 scripts/android_adb.py reconnect my-phone --watch
python3 scripts/android_adb.py companion-check my-phone
python3 scripts/android_adb.py inspect my-phone
python3 scripts/android_adb.py tap-node my-phone --label "Exact label"
python3 scripts/android_adb.py tap-node my-phone --label "Send" --review
python3 scripts/android_adb.py screenshot my-phone new-screen.png
python3 scripts/android_adb.py bridge-check android-host
python3 scripts/download_companion.py --out Agent-Activity.apk
```

- **Windows, macOS, Linux and WSL.** Native use requires Python and a supported ADB binary. `--adb` selects an exact executable, and `host-path` translates file arguments when using Windows ADB from WSL. The [advanced troubleshooter](references/troubleshooting.md) covers SDK conflicts, drivers, mDNS, connection ports, containers, and private SSH access.
- **Other operating systems or remote agents.** Execute ADB on a supported computer near the phone. The [bridge guide](references/remote.md) covers 4G/5G, Bluetooth tethering, and private SSH. Mobile data and Bluetooth carry the link to the bridge. The bridge reaches Android by USB or supported Wi-Fi.
- **Device actions.** Routine actions can proceed within the task. For consequential or unclear controls, review the exact effect with the user. Android permission and protected prompts stay with the person on the phone. [Device guardrails](references/guardrails.md)
- **State.** The helper writes device aliases under `HERMES_HOME/android-adb`, `OPENCLAW_STATE_DIR/android-adb`, or `~/.android-adb`. It reuses the previous default Hermes registry if present. Pass `--state-dir PATH` before the subcommand to select a specific host registry. Pairing keys are managed by ADB under the account doing the pairing.

Run the hardware-free test suite with `python3 -m unittest discover -s tests`.

To run the watcher after a PC restart, follow the [startup instructions for Linux, macOS, or Windows](references/reconnect.md). Use the original paired host account and the same enrolled device.

## Share a phone remotely

To set up the helper's AnyDesk client, run `python3 scripts/anydesk_setup.py plan` and follow the [OS-specific setup steps](references/anydesk-setup.md). Run `download --out-dir EXISTING_FOLDER` to save a matching official desktop package. Use `py -3` instead of `python3` on Windows.

For live remote help from a PC while the phone is on mobile data, tap **Set up remote help** in Agent Activity 1.8. Share the support request privately. Run `python3 scripts/anydesk_help.py doctor --request PATH` on the helper’s desktop to check its client and caller ID match. Hosted agents can check the request’s format and age with `review --offline --request PATH` before handing it to the desktop. The owner approves in AnyDesk. [Attended AnyDesk setup](references/anydesk.md)

For approved UI navigation with the cable unplugged and ADB off, use [app sharing without ADB](references/app-sharing.md). The phone owner opens an encrypted invitation for one app and approves a timed session. For mobile data, `app_bridge.py network-check` checks public reachability prerequisites and `serve --publish auto` selects global IPv6 or requests a temporary router forwarding rule.

Use the [verified SSH bridge setup](references/secure-sharing.md) to reach one enrolled phone across networks. The phone owner authorizes a short sharing window in Agent Activity. The bridge accepts authenticated, scoped commands and uses the existing local ADB connection to the phone.

For an internet-accessible relay on your own PC, see [self-hosted SSH relay setup](references/internet-sharing.md). A remote Wi-Fi PC can reach the relay, and the phone owner compares a verification code and chooses a sharing timer.
