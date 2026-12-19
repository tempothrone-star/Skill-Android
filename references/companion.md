# Agent Activity Android companion

The optional app guides the owner to Android's Developer options and shows a quiet status-bar and notification-shade indicator while Hermes or OpenClaw uses an already authorized ADB connection. Its activity card shows whether the indicator is off, ready, previewing, or showing an agent task. The notification includes animated progress in the shade, clears when the task ends, and expires after 90 seconds without a refresh. Android controls notification presentation and visibility.

## Install and turn on the indicator

1. Ask your agent for the APK, or download the signed [Agent Activity 1.8 APK](https://github.com/tempothrone-star/Skill-Android/releases/download/v1.8.0/Agent-Activity.apk) from the project's [GitHub Release](https://github.com/tempothrone-star/Skill-Android/releases/tag/v1.8.0). The same APK installs on Android 5.0 and later. Open the downloaded file on the device and follow Android's installer prompts. [Build instructions](../companion/README.md)
2. Open **Agent Activity**. The app selects the USB or Wi-Fi setup directions for the detected Android version and only offers supported features. Switch on **Show activity indicator**, follow the notification prompt if Android shows one, and select **Preview notification**. Choose **Open About this device** if Developer options is hidden. When Developer options is visible, open it from the app and use the USB or Wireless debugging switch. Android handles the system changes and trust prompts. [Android setup](https://developer.android.com/studio/debug/dev-options)
3. In Hermes or OpenClaw, say `/android-adb show activity on my-phone while you work` and specify the task. To check it directly, run the commands below on the paired ADB host, using `py -3` instead of `python3` on Windows.

```sh
python3 scripts/android_adb.py indicator my-phone start
python3 scripts/android_adb.py indicator my-phone refresh --session TOKEN
python3 scripts/android_adb.py indicator my-phone stop --session TOKEN
```

Use the `session` token printed by `start`. Separate tasks have separate tokens. Turn the switch off on the phone to clear all Agent Activity notifications and disable future ones. This controls the indicator. To end a task, cancel it in the agent or disconnect debugging in Android.

For a remote agent, follow [verified SSH sharing](secure-sharing.md). **Allow remote access** asks you to choose 1–60 minutes. When a request arrives, **Review connection** shows the enrolled device alias, a code, and the verified client key fingerprint when configured. The countdown starts after approval. Tap **Stop sharing** on the notification to revoke the window. **Recent bridge activity** lists the times and kinds of permitted bridge requests. For a self-hosted public endpoint, use the [PC relay guide](internet-sharing.md).

To keep debugging off, use [Share an app without ADB](app-sharing.md). It uses an encrypted app connection after the owner enables Accessibility and approves a timed invitation.

For live help over Wi-Fi or mobile data, select **Set up remote help**. Agent Activity opens the official client or its download page, prepares a short-lived request for the selected desktop ID, and reminds you which caller to accept. Review and end sessions inside AnyDesk. [Attended AnyDesk setup](anydesk.md)

## Verify the phone's setup

The app compares **Developer options off**, **Developer options on**, and **Debugging connected and approved**. Android redacts the Developer options status for ordinary apps. The app's verified badge appears only after an authorized ADB host reaches it and expires after 30 seconds. [Android Settings API](https://developer.android.com/reference/android/provider/Settings.Global#DEVELOPMENT_SETTINGS_ENABLED)

Run `python3 scripts/android_adb.py companion-check my-phone` after enrollment. The host reports the debugging settings it can read on that device, and the phone shows **An authorized ADB host just verified this device**. `unavailable` means the device withheld a value or does not expose that setting. An active ADB transport is stronger evidence of reachability than a setting value alone.

## Handoff by Hermes or OpenClaw

Run `python3 scripts/download_companion.py --out PATH/Agent-Activity.apk` from the skill folder. Replace `PATH` with a user-accessible artifact folder or a writable folder supported by the current chat's file-delivery tool. Use `py -3` or `python` on Windows. The helper takes the APK from the supported versioned GitHub Release and checks it against the digest pinned in the skill. It reuses an existing matching file. For a name collision with different content, choose a new filename.

Attach the verified file to your reply when attachments are supported and always include the direct release download link. Ask the user to install it on their Android phone, open it, and enable the indicator. If a verified attachment is unavailable, give the direct link and explain the limitation. Use the signed APK handoff for the companion, leaving installation and opt-in to the phone owner.

## Troubleshooting

If the notification icon is hidden, check the notification shade and Android's channel settings for **Agent automation**. If the ADB helper reports that the app did not respond, open it once and confirm it is installed under the current Android user. The ADB component accepts calls from Android's privileged `DUMP` permission, which the standard ADB shell holds. Some manufacturer or managed builds can limit shell behavior. App sharing uses the network and the Accessibility service only for an owner-approved session.

On Android 5 through 7, expiry uses a local alarm. Android can defer it while the device sleeps. Manage app notifications in Android settings and use the preview to check visibility. On Android 5 and 6 the local indicator is available. Verified SSH sharing starts at Android 7, where the app can check notification delivery permission and lock state.

[Android notification permission](https://developer.android.com/develop/ui/views/notifications/notification-permission) · [Android notification timeout](https://developer.android.com/reference/android/app/Notification.Builder#setTimeoutAfter(long))
