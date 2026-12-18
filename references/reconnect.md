# Restore wireless ADB after the host restarts

Use the host account that already paired with the phone. Keep its existing ADB keys and device registry. The watcher uses that pairing and the recorded device identity. It can restore a dropped host connection after a PC reboot while Android still accepts wireless debugging on the trusted network. Android controls whether its wireless listener is available. Use [app sharing](app-sharing.md) when the phone owner wants debugging off. [Android wireless pairing](https://developer.android.com/tools/adb#connect-to-a-device-over-wi-fi)

1. Under that account, [connect and enroll](setup.md) on a trusted private network. Use the advertised mDNS service on Android 11+ when available. On an older phone already authorized for LAN ADB, a DHCP reservation keeps the saved IP stable. The phone must still have its wireless ADB listener running.
2. Check the saved connection explicitly before making it a startup task.

   ```sh
   python3 scripts/android_adb.py --adb /absolute/platform-tools/adb \
     --state-dir /absolute/private-state reconnect my-phone
   ```

3. Add `--watch` to keep trying at 30-second intervals. Use absolute paths to Python, the helper, Platform-Tools, and the same state folder in a startup task. A host login or boot while the network is down is fine. The watcher will try again when the network returns.

## Start the watcher automatically

**Linux with systemd.** Save this file as `~/.config/systemd/user/android-adb-reconnect.service`, replacing the paths and alias. Then run `systemctl --user daemon-reload` followed by `systemctl --user enable --now android-adb-reconnect.service`. This runs under the enrolled account. If it needs to run before a user signs in, use the system’s supported user lingering setup for that account.

```ini
[Unit]
Description=Restore the enrolled Android wireless ADB connection

[Service]
ExecStart=/usr/bin/python3 /absolute/Skill-Android/scripts/android_adb.py --adb /absolute/platform-tools/adb --state-dir /absolute/private-state reconnect my-phone --watch
Restart=on-abnormal
RestartSec=10

[Install]
WantedBy=default.target
```

Use double quotes around individual paths containing spaces in `ExecStart`. View the watcher’s state with `journalctl --user -u android-adb-reconnect.service`. Disable it with `systemctl --user disable --now android-adb-reconnect.service`.

**macOS.** Use a LaunchAgent for the enrolled user. Put the absolute Python executable and each argument from `reconnect my-phone --watch` and the preceding options in separate `ProgramArguments` strings. Set `Label` to `local.android-adb-reconnect` and `RunAtLoad` to `true`. Save it as `~/Library/LaunchAgents/local.android-adb-reconnect.plist` and load it with `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/local.android-adb-reconnect.plist`. A LaunchAgent starts after that user signs in.

**Windows.** In Task Scheduler, use an **At log on** trigger for the enrolled account. Set **Program/script** to the absolute path to `python.exe`. Set **Add arguments** to the quoted helper path, `--adb` and the quoted `adb.exe` path, `--state-dir` and the quoted registry path, then `reconnect my-phone --watch`. Select **Do not start a new instance** and leave the task running without a maximum duration. A startup task configured to run before sign-in must also run as the enrolled account with its normal profile and ADB keys.

## Interpret recovery failures

- **Device unavailable after reboot or Wi-Fi change.** Wait for trusted Wi-Fi and verify the phone still has Wireless debugging on. Android 17 with Platform-Tools 37+ can rejoin a user-approved Wi-Fi network automatically. On an older Redmi with legacy TCP ADB, a phone reboot or switching back to USB-only can stop its wireless listener. Re-enable it from an approved USB connection if you want to continue using ADB. [ADB Wi-Fi 2.0](https://developer.android.com/blog/posts/introducing-fast-and-reliable-wireless-debugging-with-android-debug-bridge-adb-wi-fi-2-0)
- **No mDNS and the IP or port changed.** Use the exact current endpoint on the phone, connect manually, and re-enroll the same device so the saved endpoint is current.
- **Unauthorized or a hardware identity mismatch.** Verify the phone and the host account’s keys. A new pairing requires approval on the phone. Use the [troubleshooter](troubleshooting.md) to distinguish pairing and registry errors from a network failure.
