# Share one Android app without ADB

Agent Activity 1.6 or later can connect from Android 7+ to the agent host over Wi-Fi or mobile data. Developer options and the USB cable can stay off. Android requires the phone owner to enable **Agent Activity sharing** in Accessibility settings. Each connection also requires an on-phone review and approval. [Android Accessibility service lifecycle](https://developer.android.com/reference/android/accessibilityservice/AccessibilityService#lifecycle)

During the approved window, the skill can list visible, enabled control IDs from one selected app and tap individually approved controls. It returns IDs and approval status. The available commands are `check`, `inspect`, `tap`, and `stop`. Use ADB for screenshots, shell commands, package and file operations, and other debugging tasks. Use the phone itself for protected prompts or sensitive screens.

## Start an invitation

Run the Python helper on the host that will execute the agent commands. It needs Python 3.9+ and the `openssl` executable on `PATH`. Choose one app package and only allow controls for routine navigation. Omit `--tap-id` for inspection only. Use a new private directory under your own profile for every invitation. On Windows, substitute `py -3` for `python3` and use Windows paths.

```sh
python3 scripts/app_bridge.py serve --state-dir /private/app-session-1 \
  --bind 192.168.1.42 --port 9443 --alias my-phone \
  --package com.example.reader --tap-id com.example.reader:id/open_details \
  --minutes 5
```

Set `--bind` to the agent host’s exact interface address. If the phone will dial another address or DNS name, pass it as `--host`. The helper prints the path to `invitation.json` and the confirmation code. Give the file privately to the phone owner, for example through an existing trusted file-transfer method. The invitation contains a one-use credential. Delete the phone’s copy after the session and make a fresh invitation for the next one.

For a test on the same trusted Wi-Fi, use the PC’s LAN address directly. Across networks, the phone opens an outbound TLS connection to the host. Its dedicated port must be reachable from the phone over the internet, or both endpoints must have access to an approved private network. For public use, map only that TLS port. A non-public router WAN address may require upstream forwarding or an internet-reachable host. The app verifies the exact TLS certificate from the invitation before transmitting its credential. The local controller binds to loopback and requires a separate session credential.

## Approve and use the connection

1. In Agent Activity, enable **Show activity indicator** and allow notifications. Under **Share an app without ADB**, open Accessibility settings and enable **Agent Activity sharing** there. On devices that restrict settings for sideloaded apps, Android may require the owner to explicitly allow restricted settings from the app’s information page. [Android restricted settings](https://support.google.com/android/answer/12623953)
2. Back in Agent Activity, choose **Open invitation** and select the private invitation file. Verify the device alias, code, host, duration, app package and any allowed controls. Tap **Approve connection** only if they match. Open the chosen app. Keep the phone unlocked and awake during use.
3. Run these commands under the same host account that started `serve`.

```sh
python3 scripts/app_bridge.py client --state-dir /private/app-session-1 check
python3 scripts/app_bridge.py client --state-dir /private/app-session-1 inspect
python3 scripts/app_bridge.py client --state-dir /private/app-session-1 tap --id com.example.reader:id/open_details
python3 scripts/app_bridge.py client --state-dir /private/app-session-1 stop
```

The phone owner can stop sharing directly in Agent Activity. Ending the session, closing the host process, or losing the connection requires a fresh invitation. The phone checks expiry, lock state, notifications, window ownership and the exact approved control before acting. If a tap times out or results in an unexpected screen, verify the state before attempting another tap.
