# Android tasks and verification

Start with the user's intended outcome and an explicitly enrolled phone. Follow the [device guardrails](guardrails.md) as you choose each next action. Use supported ADB commands for discrete tasks and screen inspection to verify the result. Android app permissions, screen locks, administrator policy, and protected screen content still apply. Ask the user to handle credentials, identity checks, and system approvals when required.

## Inspect and interact

From the skill folder on the ADB host, use `python3` or `py -3` on Windows.

```sh
python3 scripts/android_adb.py inspect my-phone
python3 scripts/android_adb.py tap-node my-phone --id "PACKAGE:id/BUTTON"
python3 scripts/android_adb.py tap-node my-phone --label "Exact visible label"
python3 scripts/android_adb.py screenshot my-phone new-screen.png
```

`inspect` reports current packages, visible labels, resource IDs, and touch coordinates from Android's UI hierarchy. It omits nodes marked as password fields and their children. Read it only when needed for the task. `tap-node` re-reads the hierarchy and applies its guardrails to one enabled, clickable target, including a label inside that target. Use `tap-node --review` when a control requires review, and use `inspect --limit 120` for a larger screen. A screenshot can help when a game, WebView, canvas, or manufacturer screen exposes few UI nodes. Capture a new screen after navigation or rotation. If inspection reports that Android cannot get an idle screen, wait for the animation to finish or use a current screenshot.

For raw examples below, substitute `ID` with the last verified numeric transport from `resolve`. Replace example identifiers with the exact user-approved values. Quote and validate arguments at both the host shell and Android shell boundaries. For Windows ADB called from WSL, run `host-path` for computer-side files before passing them to `install`, `push`, or `pull`. Use `adb shell input text` only for simple, non-sensitive ASCII text with spaces encoded as `%s`. For Unicode, credentials, personal codes, and other sensitive input, let the user paste or type into the intended field.

| Task | How to do it and check the result |
| --- | --- |
| Open or navigate an app | Use the launcher through `inspect` and `tap-node`, or `adb -t ID shell am start -W -n PACKAGE/ACTIVITY` when the exported launcher component is known. Inspect the new screen before interacting. |
| Tap, swipe, scroll, go back, or go home | Use `tap-node` for named controls. For a screenshot-confirmed location, use `adb -t ID shell input tap X Y` or `adb -t ID shell input swipe X1 Y1 X2 Y2 300`. Use `input keyevent KEYCODE_BACK` or `KEYCODE_HOME` for navigation. Recheck the current screen. |
| Change a user setting | Open the corresponding Settings screen with `adb -t ID shell am start -a android.settings.SETTINGS` or a documented Settings intent, then use visible controls and verify the final value. Leave phone-owned prompts and restricted settings for the user. |
| Install or test an app | Confirm the package or user-provided APK, use `adb -t ID install PATH` (or `install -r` when an update was requested), then check `adb -t ID shell pm path PACKAGE` and launch the app if needed. Use bounded, app-specific logs or explicitly requested instrumentation on a test app. |
| Move a file | Use a user-provided local path and an agreed shared-storage destination with `adb -t ID push LOCAL REMOTE` or `adb -t ID pull REMOTE LOCAL`. Verify the expected filename and size. Check for an existing destination before overwriting. |
| Draft or complete a form | Follow the app's visible controls and verify entered values. Pause before external sends, purchases, destructive changes, or irreversible submissions unless the user has explicitly authorized that action. |
| Capture an error or status | Prefer a task-specific screenshot or `adb -t ID shell getprop ro.product.model` for a device check. Use targeted app logs only when needed. When Android blocks visual capture, ask the user how the protected screen looks. |

Keep read, action, and verification close together. On a timeout, inspect the new state before repeating a tap, installing again, or retrying a submission. If a phone cannot expose a safe, accessible way to complete an action, give the user the specific remaining phone step.

[Android ADB commands](https://developer.android.com/tools/adb) · [Android UI Automator](https://developer.android.com/training/testing/other-components/ui-automator-legacy)
