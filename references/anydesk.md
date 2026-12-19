# Attended remote help with AnyDesk

Use this flow for live help from a trusted person. The phone can use 4G/5G while the computer uses Wi-Fi. Both clients need internet access. Standard AnyDesk sessions can use AnyDesk's service without ADB or an inbound port on the PC. [Supported operating systems](https://support.anydesk.com/supported-operating-systems) · [AnyDesk connection guide](https://support.anydesk.com/connect-to-a-remote-client)

## Set up the phone and helper

1. On Android, open Agent Activity 1.8 and tap **Set up remote help**. Tap **Open AnyDesk** to read the phone's numeric ID, or **Get AnyDesk** to open the official download page. If the helper needs AnyDesk, run `python3 scripts/anydesk_setup.py plan` on the desktop or supply `--target` for another device. Follow the [OS-specific setup guide](anydesk-setup.md) and open the client under the helper's desktop account.
2. On the phone, allow interactive requests in AnyDesk. Use the option to show requests only while AnyDesk is open if offered, and keep Unattended Access off. For touch input, follow AnyDesk's prompt for the matching control plugin and enable it in Android Accessibility settings if required. Viewing can work without the plugin. [Interactive Access](https://support.anydesk.com/interactive-access) · [Android control plugins](https://support.anydesk.com/android-control-plugins)
3. In a private terminal on the helper's computer, run the commands below. Share the reported helper ID privately with the phone owner. On Windows use `py -3` in place of `python3`. Run on the logged-in desktop that will display AnyDesk. With a portable or custom executable, insert `--anydesk ABSOLUTE_PATH` before the subcommand.

```sh
python3 scripts/anydesk_help.py doctor
python3 scripts/anydesk_help.py doctor --show-id
```

Use `doctor` first. It reports the detected desktop environment, local client state, and an official download link. Use `--show-id` only when you need to give the caller ID privately to the phone owner.

4. Back in Agent Activity, enter **This phone’s AnyDesk ID** and **The helper’s AnyDesk ID**. Tap **Share support request**, choose a private channel, and send the one-line text to that helper. The phone shows the expected caller ID. The helper gets ten minutes from share time to send the request. The request contains only both numeric IDs, a creation time, and format metadata. Agent Activity leaves the choice of share destination to the phone owner.

## Review and open the request

Save the request text on the helper's desktop or use `--request -` to paste it into an interactive terminal. The helper reads the installed AnyDesk client's actual ID and checks that the phone selected it. Review prints the phone ID so you can verify it with the owner through your trusted channel.

```sh
python3 scripts/anydesk_help.py doctor --request support-request.txt
python3 scripts/anydesk_help.py review --request support-request.txt
python3 scripts/anydesk_help.py connect --request support-request.txt
```

The interactive command asks before launching. Windows and Linux use the vendor's documented client command. On macOS, the standard client supports opening requests through a URL handler starting with AnyDesk 6.3.1. [Windows CLI](https://support.anydesk.com/docs/command-line-interface-for-windows) · [Linux CLI](https://support.anydesk.com/docs/command-line-interface-for-linux) · [macOS CLI](https://support.anydesk.com/docs/command-line-interface-for-macos) · [AnyDesk URL handlers](https://support.anydesk.com/docs/url-handler)

On the phone, keep AnyDesk open and compare the incoming caller ID with the helper's ID. Select viewing first. Enable touch, clipboard, and file transfer only when needed for the agreed task. Approve Android's screen-sharing prompt on the phone when it appears. Use **Disconnect** in AnyDesk to end the session. The ten-minute limit applies to opening the request with the helper. AnyDesk controls the active session and its permissions. [Accepting a connection](https://support.anydesk.com/docs/accepting-the-connection) · [Android session controls](https://support.anydesk.com/anydesk-for-android)

## Hermes and OpenClaw

1. Use Hermes `terminal` or OpenClaw `exec` on the approved computer and desktop account that will display AnyDesk. For a hosted gateway, headless shell, or WSL without access to that desktop, run `review --offline --request PATH` to check format and age, then perform local review on the desktop. Offline review returns a phone ID suffix, remaining time, and `helper_matches: null`.
2. Read the `findings` from `doctor --request PATH` and address the reported issue first. The report checks whether the local ID matches and omits both IDs by default. Use normal `review` to confirm the full phone ID privately with the owner. If the client is missing, use the [setup helper](anydesk-setup.md). Use a native Windows desktop terminal for Windows AnyDesk and `--anydesk ABSOLUTE_PATH` for a trusted portable executable.
3. Once the owner confirms the phone ID and asks for the call, run `connect --json --request PATH --confirm-phone ID`. This rechecks the local caller, known offline status, and request expiry before handing it to AnyDesk. The JSON result `handed_to_client` means the local client was opened. Wait for the phone owner to confirm the incoming prompt and approval. If the result is uncertain, inspect AnyDesk on both sides and get a fresh request if the original expires.
4. Ask the owner to end the session in AnyDesk and confirm it ended. Keep request text, full IDs, screenshots, and logs in the private support session.

## Recover a failed handoff

| What you see | What to check |
| --- | --- |
| `client_missing` or `invalid_client_path` | Use the official link in `doctor`, or point `--anydesk` to the client you already use. |
| `client_unresponsive` | Open that copy of AnyDesk on the desktop and check its startup error. Verify the executable path and the build for your OS and architecture. |
| `desktop_required` | Run from the logged-in desktop that will display AnyDesk. For a hosted agent, use offline review and transfer the request privately to that desktop. |
| `caller_id_unavailable` or `status_unconfirmed` | Open AnyDesk under the desktop user's account and check its online indicator. Check the executable path if several clients are installed. |
| `client_offline` | Confirm internet access and check AnyDesk in the client window. On managed networks, ask the administrator to review AnyDesk's outbound requirements. [Vendor connectivity steps](https://support.anydesk.com/docs/disconnected-from-the-anydesk-network) · [Firewall requirements](https://support.anydesk.com/docs/firewall) |
| `caller_id_mismatch` | Compare the actual desktop ID with the one the phone owner entered. Create a fresh request for the correct desktop. |
| `request_unusable` | Paste the exact one-line text from Agent Activity. If it expired or the clocks disagree, enable automatic date and time on both devices and make a new request. |
| AnyDesk opens and the phone shows no request | Keep AnyDesk in the foreground on the phone, check interactive access and the phone address, and check that the phone client is online. For a 4G/5G test, verify the phone shows a mobile-data connection with Wi-Fi off and the desktop still has internet. Look for a pending request before resending. |
| Viewing works but touch does not | Check the approved session permissions, the installed control plugin, and its Accessibility setting. AnyDesk lists viewing from Android 5 and input from Android 7 on supported phones. |
| No GUI or URL handler is available | Use the logged-in desktop client and manually enter the verified phone ID. On macOS, use the current standard client for the documented URL handler. |

Agent Activity opens the installed Android client using Android's app launcher. AnyDesk's Android API for live status, IDs, and session management is reserved for system apps. Hermes and OpenClaw can help review and open an attended request. For agent-driven actions, use [Agent Activity app sharing](app-sharing.md) or the [verified ADB bridge](secure-sharing.md). [AnyDesk Android API](https://support.anydesk.com/anydesk-for-android)
