# Host and phone setup

## 1. Prepare the ADB host

Use the OS account and terminal backend that will reach the phone. A cloud or container terminal usually cannot discover a phone on the user's Wi-Fi. Run ADB on the host workstation, or on the owner's computer near the phone for remote access. Keep the ADB server on its default loopback socket and keep its keys with that OS account.

From the skill folder, run `python3 scripts/android_adb.py doctor --mode wifi` or `py -3 scripts/android_adb.py doctor --mode usb` on Windows. Change the mode to match your intended connection. The report covers Platform-Tools detection, ADB server/device status, and advertised TLS service count without printing phone serials or IP addresses on successful checks. It may start the normal local ADB server. Raw ADB errors can include local paths. If the issue is unclear, use `troubleshoot` to separate host, discovery, endpoint, registry, and private bridge failures. [Advanced troubleshooting](troubleshooting.md)

1. If Android Studio or an Android SDK is already installed, use its **SDK Manager → SDK Tools → Android SDK Platform-Tools**, or run `python3 scripts/android_adb.py setup-sdk` with an existing command-line SDK Manager. On Windows substitute `py -3`. Set `ANDROID_HOME` to the SDK root if it is in a custom location. SDK Manager may ask the host user to review a license or require Java. Use a host terminal for any prompts.
2. If the SDK Manager is unavailable, install [official SDK Platform-Tools](https://developer.android.com/tools/releases/platform-tools). Extract the OS archive in the user's tools directory, then use the full path to `adb` or add that folder to the host's `PATH`. The helper checks configured and standard SDK locations before `PATH`. Use the `adb` path reported by `doctor` for pairing and all subsequent calls. Use `--adb PATH` before any helper subcommand to override it.
3. Verify with `adb version` and `adb devices -l` as the ordinary user who will run Hermes or OpenClaw. Python 3.9+ runs the helper. Use Platform-Tools 37.0.0 or later with Android 17 for [ADB Wi-Fi 2.0](https://developer.android.com/blog/posts/introducing-fast-and-reliable-wireless-debugging-with-android-debug-bridge-adb-wi-fi-2-0).

| ADB host | Setup and platform-specific fixes |
| --- | --- |
| Windows | Use Android Studio's SDK or the Windows archive. In PowerShell locate the executable with `Get-Command adb -All`. For USB, check Device Manager and install the Google or phone manufacturer's ADB driver as appropriate. For missing `py`, try `python` or install Python 3.9+. |
| macOS | Use the Mac archive or the SDK installation at `~/Library/Android/sdk`. Check competing binaries with `type -a adb`. USB debugging normally needs no separate driver. If Launch Services prompts about the USB accessory, approve the expected device. |
| Linux | Use the Linux archive if compatible with the host CPU. Otherwise use the distribution's supported `adb` package, especially on ARM boards. On Ubuntu, Android documents the `android-sdk-platform-tools-common` udev rules package and membership in `plugdev` for USB. Log out and back in after a group membership change, then replug the phone. |
| WSL, containers, VMs, and Chromebooks | A terminal environment only sees the USB devices and routes it has been assigned. Run ADB on the native host, use documented USB passthrough, or use a supported bridge computer. For WSL, Windows ADB or explicit `usbipd-win` passthrough are the supported starting points. Recheck discovery after changing network namespaces. |
| Other OSes and architectures | The helper needs Python 3.9+ and a compatible ADB executable for native operation. When either is unavailable, run the helper on a supported host reachable through [private SSH](remote.md). |

[Android's USB host setup](https://developer.android.com/studio/run/device#setting-up) · [Microsoft's WSL USB guide](https://learn.microsoft.com/windows/wsl/connect-usb)

## 2. Pair the phone once

1. On Android 11 or newer, open **Settings → About phone → Build number** and tap it seven times. Samsung often puts **Build number** under **Software information**. Enter the device PIN on the phone if asked. Find **Developer options** in Settings, often under **System**. [Android Developer options](https://developer.android.com/studio/debug/dev-options)
2. Put the phone and the ADB host on the same trusted Wi-Fi network. Turn on **Developer options → Wireless debugging**, then approve that network. Choose **Always allow on this network** only for a network you trust and want to reuse. If available, enable **Developer options → Quick settings developer tiles → Wireless debugging** and put the tile in Quick Settings for one-tap recovery. [Android wireless debugging setup](https://developer.android.com/tools/adb#connect-to-a-device-over-wi-fi)
3. Open **Wireless debugging → Pair device with pairing code** and keep the dialog open. On the ADB host, run `adb pair PHONE_IP:PAIRING_PORT` and type the six-digit code when prompted. Use the address and port from that dialog. If the dialog expires, open a new one. Android Studio on the same host can also perform QR pairing.
4. Run `adb devices -l`. If no wireless `device` appears, return to the main **Wireless debugging** screen and run `adb connect PHONE_IP:CONNECTION_PORT` using its **IP address & port**. Wait for `adb devices -l` to show `device`, then enroll that exact transport in the helper.

## 3. Restore a connection

| Symptom | Recovery |
| --- | --- |
| Phone is already paired and on your Wi-Fi | Run `resolve` for its alias. ADB Wi-Fi 2.0 can reconnect on a trusted network automatically. On older builds a network change can switch Wireless debugging off. Turn it back on from the tile or Developer options. |
| `adb mdns services` shows no `_adb-tls-connect._tcp` entry for the phone | Verify Wireless debugging is on and both devices can reach each other on the trusted network. Guest AP isolation and blocked multicast can prevent discovery. When only multicast is blocked, manually connect to the current address and connection port from the phone and run `resolve ALIAS --serial "EXACT_ADB_SERIAL"` with the resulting transport serial. |
| The automatic service name changed | Manually connect or let ADB discover the phone. Verify the new transport with `resolve ALIAS --serial "EXACT_ADB_SERIAL"`, then re-enroll the same alias with that serial to refresh the service. |
| `offline`, `unauthorized`, or no pairing entry | Confirm the phone is available and Hermes uses the same host account and ADB key. For Wi-Fi, check **Paired devices** on the phone and repeat pairing only when authorization is missing or rejected. For USB, unlock and approve the RSA prompt from the expected host. If wired debugging is unavailable, inspect the cable, USB driver or permissions, and device policy. |
| `failed to authenticate`, `connection refused`, or a pairing timeout | Use a fresh pairing dialog for `adb pair`. If pairing succeeded, close the dialog and use the main Wireless debugging screen's current port for `adb connect`. If the phone left the Wi-Fi or was rebooted, verify the toggle and network before retrying. |
| Multiple ADB binaries or stale server | Keep one binary for the same host account. Inspect `adb version` and the `doctor` path. Verify `ADB_SERVER_SOCKET` and any host/port overrides. If you own the local server and no other debugging jobs are active, use the chosen binary to run `adb kill-server`, then `adb start-server`. Recheck `adb devices -l` and resolve again. |
| Wireless debugging or USB debugging is grayed out | Use the phone manufacturer's or administrator's supported authorization flow. For devices without Wireless debugging, use authorized USB. |
| This Android build hides the hardware serial | The alias helper requires a reported `ro.serialno` to check identity. Use official ADB commands with the exact user-confirmed transport selected for the current session. |

When the helper registered a manual IP transport and could not see mDNS at enrollment, it can reuse that transport while connected. To recover after a port change on a network without mDNS, use the phone's current connection port. Re-enroll when a verified mDNS transport becomes available. Use `adb -s "EXACT_ADB_SERIAL" get-state` for a targeted connection check.

## 4. Choose a connection away from home Wi-Fi

| Situation | Supported route |
| --- | --- |
| No internet, with local Wi-Fi | Use a trusted private access point or travel router with both the phone and the ADB host connected. Wireless ADB uses the local connection. |
| No local Wi-Fi, or older Android without the Wireless debugging menu | Use a USB data cable and enable **USB debugging**. Unlock the device and approve the host's RSA prompt. `adb devices -l` then shows the USB serial. |
| The agent is elsewhere or regular Wi-Fi is unavailable | Use the [bridge guide](remote.md) to put a private VPN over fixed internet, 4G/5G, or supported Bluetooth tethering. The phone talks to the local ADB host over USB or a trusted Wi-Fi network. |

An ordinary Android app can open Developer options, but Android controls the debugging toggle and pairing approvals. The built-in tile provides the shortcut on supported phones. A phone companion could offer actions inside its own app over an authenticated connection, which is a separate capability from device-wide ADB. [Android protected settings permission](https://developer.android.com/reference/android/Manifest.permission#WRITE_SECURE_SETTINGS) · [Android Wireless ADB documentation](https://developer.android.com/tools/adb#connect-to-a-device-over-wi-fi)

## 5. End or revoke access

Use `adb disconnect PHONE_IP:CONNECTION_PORT` for an explicitly connected Wi-Fi transport. The paired host may reconnect while Wireless debugging stays on. To pause access, switch off Wireless debugging or unplug USB. To revoke wireless trust, use **Wireless debugging → Paired devices → workstation → Forget**. For USB, use **Revoke USB debugging authorizations** on the phone. To drop the remembered label from Hermes, run `python3 scripts/android_adb.py forget ALIAS`. The label is separate from the phone's trust decision.
