# Advanced ADB troubleshooting

Run the helper on the same computer, OS account, and network context as the ADB server. Start without optional probes, then supply the smallest relevant detail. Choose `--mode wifi` or `--mode usb` when you know the transport. Use `py -3` instead of `python3` on native Windows.

```sh
python3 scripts/android_adb.py troubleshoot
python3 scripts/android_adb.py troubleshoot --mode wifi --alias my-phone
python3 scripts/android_adb.py troubleshoot --mode wifi --endpoint PHONE_IP:CONNECTION_PORT
python3 scripts/android_adb.py troubleshoot --mode usb --ssh-alias android-host
```

The report includes OS, CPU, detected WSL or container context, executable candidates, ADB/daemon state, transport counts, mDNS pairing and connection counts, alias status, and specific next actions. ADB may start its usual local server when listing devices. The alias probe reads the existing registry. The endpoint probe makes a single short TCP connection to an explicit local IP and port. The SSH probe runs `adb devices -l` on one preconfigured bridge with host-key checking. These probes work independently so you can tell where the connection fails.

## Locate the failed layer

| Evidence | Next step |
| --- | --- |
| `adb` is missing or multiple candidates are listed | Install the [official Platform-Tools](https://developer.android.com/tools/releases/platform-tools) for the ADB host's OS and CPU, or keep the existing SDK Manager installation. Pin a known executable with the global `--adb PATH` option before each subcommand. |
| ADB server command failed or server overrides are listed | Check the chosen binary, host account, and server environment. A `troubleshoot` report shows override names. `doctor` can show the underlying error. Restart the actual local server only after confirming its owner and any other active jobs. |
| `unauthorized` or `offline` | Unlock the selected phone and verify the expected host under its ADB settings. For USB, check the RSA prompt and data cable. For Wi-Fi, confirm the active listening port. Keep the same ADB host account so its authorization key stays consistent. |
| USB permission failure on Linux or no Windows device | On Linux, install the distro's Android udev rules and check the user's access. On Windows, verify the OEM ADB driver in Device Manager and try a data cable and a direct USB port. [Android hardware setup](https://developer.android.com/studio/run/device#setting-up) |
| TLS pairing visible and TLS connection absent | Pair using the short-lived dialog address and code only when needed. To connect, use **IP address & port** from the main Wireless debugging page. [Android ADB guide](https://developer.android.com/tools/adb#connect-to-a-device-over-wi-fi) |
| `tcp_reachable` with no mDNS discovery | Unicast routing is working. Connect using the current main-page port, then verify the selected transport. Multicast isolation and network namespaces can prevent mDNS even when a direct connection works. A successful TCP probe is separate from Android authorization. |
| `connection_refused` | Verify that Wireless debugging is on and that the current main-page port matches. The pairing port and yesterday's connection port can produce this result. |
| `timed_out` or `no_route` | Check the phone's IP, shared trusted network, guest-network isolation, host firewall, and any WSL or container network boundary. If the phone is elsewhere, use the [private bridge](remote.md). |
| `host_key_unverified` or `ssh_auth_failed` | Verify the SSH host key with the bridge owner, then check the account and key. Keep SSH host-key checking enabled. |
| SSH reaches the bridge, and its ADB count is zero | The route to the bridge is working. Diagnose USB or local Wi-Fi on the bridge itself. If its non-interactive shell cannot find ADB, set the approved bridge account's PATH or choose the full executable path in its terminal. |
| Alias missing or registry unreadable | Confirm which Hermes or OpenClaw profile ran enrollment and use that registry or an explicit `--state-dir`. Verify the phone and enroll it again if needed. |

## Mixed environments and file paths

Run Windows ADB under Windows, or explicitly choose it from WSL. In WSL, the helper translates a quoted Windows path using `wslpath`. For Android SDK or ADB paths containing spaces, quote the entire value. Keep Windows ADB paired and running under the intended Windows account. With Linux ADB instead, follow the documented [WSL USB passthrough](https://learn.microsoft.com/windows/wsl/connect-usb) steps.

```sh
python3 scripts/android_adb.py --adb 'C:\Users\Me\AppData\Local\Android\Sdk\platform-tools\adb.exe' troubleshoot --mode usb
python3 scripts/android_adb.py --adb 'C:\Users\Me\AppData\Local\Android\Sdk\platform-tools\adb.exe' host-path '/mnt/c/Users/Me/Downloads/App.apk'
```

Use the `host-path` result for a file argument of the **same executable** in `adb install`, `push`, or `pull`. Keep files on a mounted Windows drive if the Windows tool cannot use WSL's network file path. This translation is for computer-side filenames. Android paths such as `/sdcard/Download` stay Android paths. Python's `screenshot` command already writes the PNG directly on the host and works without shell redirection. [Microsoft WSL interoperability](https://learn.microsoft.com/windows/wsl/interop)

On macOS and Linux, use `python3` with a compatible native ADB build. On Windows, use `py -3` or `python`. Containers and remote agents can call the helper on the real phone host or on a private bridge when direct USB or Wi-Fi access is unavailable. Install or configure the bridge on a supported host when your OS or CPU lacks Platform-Tools. [Official Platform-Tools](https://developer.android.com/tools/releases/platform-tools)

## Attended help over mobile data

For attended AnyDesk help, run `python3 scripts/anydesk_help.py doctor --request PATH` on the helper's desktop. It reports client and request findings without printing either ID by default. In a hosted session, use `review --offline --request PATH` to check format and expiry before handing the request to the desktop. Follow the [AnyDesk troubleshooting steps](anydesk.md#recover-a-failed-handoff) for each finding.
