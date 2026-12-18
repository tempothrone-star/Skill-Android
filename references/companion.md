# Agent Activity Android companion

The optional app guides the owner to Android's Developer options and shows a quiet status-bar and notification-shade indicator while Hermes or OpenClaw uses an already authorized ADB connection. The notification includes animated progress in the shade, clears when the task ends, and expires after 90 seconds without a refresh. It contains generic task status. Android controls notification presentation and visibility.

## Install and turn on the indicator

1. Use a trusted signed **Agent Activity** APK. Install it directly on Android 7.0 or later, or ask your agent to install it to your selected phone using `adb -t ID install Agent-Activity.apk`. See [build instructions](../companion/README.md) if you need to build your own APK.
2. Open **Agent Activity** on the phone. Switch on **Show activity indicator**, allow notifications when prompted, and select **Preview indicator** to see how it appears. Pair ADB separately in Android settings if you have not done so. **Open Developer options** in the companion is a shortcut to those settings.
3. In Hermes or OpenClaw, say `/android-adb show activity on my-phone while you work` and specify the task. To check it directly, run the commands below on the paired ADB host, using `py -3` instead of `python3` on Windows.

```sh
python3 scripts/android_adb.py indicator my-phone start
python3 scripts/android_adb.py indicator my-phone refresh --session TOKEN
python3 scripts/android_adb.py indicator my-phone stop --session TOKEN
```

Use the `session` token printed by `start`. Separate tasks have separate tokens. Turn the switch off on the phone to clear all Agent Activity notifications and disable future ones. This controls the indicator. To end a task, cancel it in the agent or disconnect debugging in Android.

If the notification icon is hidden, check the notification shade and Android's channel settings for **Agent automation**. If the helper reports that the app did not respond, open it once and confirm it is installed under the current Android user. The component only accepts commands from a caller with Android's privileged `DUMP` permission, which the standard ADB shell holds. Some manufacturer or managed builds can limit shell behavior. The companion requires notification permission, uses no network permissions, and adds no automation privileges.

On Android 7.x, manage the app's notifications in Android settings. Expiry uses a local alarm because these versions do not have notification timeouts. Android can defer the alarm while the phone sleeps.

[Android notification permission](https://developer.android.com/develop/ui/views/notifications/notification-permission) · [Android notification timeout](https://developer.android.com/reference/android/app/Notification.Builder#setTimeoutAfter(long))
