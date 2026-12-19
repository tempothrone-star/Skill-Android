# Share one Android app without ADB

Agent Activity 1.7 or later can connect from Android 7+ to the agent host over Wi-Fi or mobile data. Developer options and the USB cable can stay off. Android requires the phone owner to enable **Agent Activity sharing** in Accessibility settings. Each connection requires on-phone approval. Update the app and skill together, then generate a fresh invitation with the 16-character confirmation code. [Android Accessibility service lifecycle](https://developer.android.com/reference/android/accessibilityservice/AccessibilityService#lifecycle)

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

For a test on the same trusted Wi-Fi, use the PC’s LAN address directly. Across networks, the phone opens an outbound TLS connection to the host. Its dedicated port must be reachable from the phone over the internet, or both endpoints must have access to an approved private network. The app verifies the exact TLS certificate from the invitation before transmitting its credential. The local controller binds to loopback and requires a separate session credential.

## Publish for a phone on mobile data

Run `network-check` first. It checks the PC’s global IPv6 route and can query the local router over UPnP. It leaves the router configuration untouched. Automatic publishing uses the existing Python and TLS setup.

```sh
python3 scripts/app_bridge.py network-check
python3 scripts/app_bridge.py serve --publish auto --state-dir /private/app-cellular-1 \
  --alias my-phone --package com.example.reader --minutes 5
```

- `--publish auto` tries global IPv6 first, then a UPnP router with public IPv4. Select `--publish ipv6` or `--publish upnp` to choose a specific route. The phone must support the selected address family on LTE. The helper chooses the endpoint in the invitation. Add `--bind` to choose a local interface and `--router` to select your router’s private IPv4 address if default gateway detection fails.
- For IPv4, use UPnP on a router you administer. The helper first checks for an existing rule and forwards only this session’s TLS port. It verifies the router reports a finite lease and attempts to remove its rule when the session ends. A confirmed lease expires even if cleanup cannot run. If the helper reports an uncertain cleanup, inspect that port’s forwarding entry in the router. Run again with `--port 0` to select another port. [UPnP port mapping and leases](https://upnp.org/specs/gw/UPnP-gw-WANIPConnection-v2-Service.pdf)
- For IPv6, the helper uses an address routed to the PC. The host and router firewalls still need to allow inbound TCP to the port printed in `public_route`. An address check alone leaves outside reachability unverified. A successful connection with the phone’s Wi-Fi off verifies the LTE path. [Residential IPv6 firewall behavior](https://www.rfc-editor.org/info/rfc6092/)
- If the router has a non-public WAN IPv4 address and the PC has no global IPv6, a rule on the local router alone cannot provide Internet access. An upstream router you administer can forward the same TCP port to the local router, which then forwards it to the PC. A carrier-controlled upstream network needs the ISP to supply a reachable address or forwarding. When the forwarding is already configured, use the ordinary `serve` command with the PC’s LAN `--bind`, the public `--host`, and the forwarded `--port`. [IETF shared IPv4 address space](https://www.rfc-editor.org/info/rfc6598/)

## Approve and use the connection

1. In Agent Activity, enable **Show activity indicator** and allow notifications. Under **Share an app without ADB**, open Accessibility settings and enable **Agent Activity sharing** there. On devices that restrict settings for sideloaded apps, Android may require the owner to explicitly allow restricted settings from the app’s information page. [Android restricted settings](https://support.google.com/android/answer/12623953)
2. Back in Agent Activity, choose **Open invitation** and select the private invitation file. Verify the device alias, all 16 characters of the code, host, duration, app package and any allowed controls. Tap **Approve connection** only if they match. Check that the exact package belongs to the regular app you intend to share. Android identifies handlers for its settings and permission screens, and Agent Activity also blocks known restricted packages. The owner’s package review covers vendor-specific screens. Open the chosen app and keep the phone unlocked and awake during use.
3. Run these commands under the same host account that started `serve`.

```sh
python3 scripts/app_bridge.py client --state-dir /private/app-session-1 check
python3 scripts/app_bridge.py client --state-dir /private/app-session-1 inspect
python3 scripts/app_bridge.py client --state-dir /private/app-session-1 tap --id com.example.reader:id/open_details
python3 scripts/app_bridge.py client --state-dir /private/app-session-1 stop
```

The phone owner can tap **Stop sharing** in the active notification or **Stop app sharing** in Agent Activity. Stopping or expiring the session ends remote access. Android keeps the Accessibility service enabled in the background while idle until the owner switches **Agent Activity sharing** off in Accessibility settings. Disable it there to remove its permission to inspect app windows. Ending the session, closing the host process, or losing the connection requires a fresh invitation. The phone checks expiry, lock state, notifications, window ownership and the approved control before acting. If a tap times out or results in an unexpected screen, verify the state before attempting another tap.
