# Agent Activity device checks

Use an emulator or an Android device you administer. Build with `companion/build_apk.py` and install the signed APK. In Agent Activity, enable the indicator and allow notifications when Android asks.

## Verified ADB bridge

1. Start a sharing window and run `remote_bridge.py client --config CONFIG pair`. Check that the phone shows the correct alias and the original 8-character bridge code. Approve and confirm a `check` succeeds. The ongoing notification should count down. Tap **Stop sharing** and verify the same `check` is refused.
2. On an origin with `ExposeAuthInfo yes`, configure two distinct Ed25519 entries with their verified fingerprints. Verify the correct fingerprint in **Review connection**. The matching key and proof should pass `check`; the other key with the same proof should fail. A wrong fingerprint in the forced command should fail before a request reaches the phone.
3. In an approved window, run `inspect` and `screenshot` on a screen safe to share. Check **Recent bridge activity** for the action types and times. End sharing and confirm the list remains available. Start a new window and verify that it resets.
4. Verify expiry, a locked phone, and a disabled or dismissed notification each prevent new operations. Reopen Agent Activity after the process stops and check that any old notice has been cleared.

## ADB-free app sharing

1. Enable **Agent Activity sharing** in Accessibility settings. Start a new `app_bridge.py serve` invitation for a test app. On the phone, compare the alias, endpoint, 16-character code, package, timer and approved controls. Decline once to verify the host stays waiting. Approve a valid session and open the test app.
2. With no active ADB transport, verify `check`, inspect a screen without editable fields, and tap one approved navigation control. Verify an unlisted control and protected window are refused.
3. Check that **App sharing is on** has its own **Stop sharing** action. Tap it and confirm a subsequent `check` fails. Repeat with a short session and let it expire. Turn the service off in Accessibility settings to verify the app can no longer accept invitations.

Run these checks on Android 7 or 8 for alarm-based notification expiry, and Android 13 or newer for runtime notification permissions. An Android build and host tests run in CI. Notification actions and device settings still need an Android run.

## AnyDesk handoff

1. With AnyDesk absent, tap **Get AnyDesk** and verify it opens the official Android download page. On an Android image without a browser, check that a dialog shows the same URL.
2. With the official app installed, return to Agent Activity. Tap **Open AnyDesk** and check that it opens the client without starting a session or passing a remote address.
3. With the phone on mobile data and the computer on Wi-Fi, open AnyDesk on both. On the phone, check the caller's ID, grant view access, then disconnect from AnyDesk. Add input only when the phone supports the matching plugin and the owner approves it.
