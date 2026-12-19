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

1. Tap **Set up remote help**. With AnyDesk absent, **Get AnyDesk** should open its official Android download page, or show the URL on Android images without a browser.
2. With the standard client installed, check **Open AnyDesk** opens the client and lets you return to the setup screen. Check that invalid and duplicate IDs cannot open the share sheet.
3. Enter the two numeric IDs, tap **Share support request**, and pick a private destination. Check that the shared request matches the IDs and the returned screen shows the expected caller.
4. Run `anydesk_help.py review` against the request on the caller's desktop. An expired request, wrong caller ID, or different confirmed phone ID must fail. Check that `connect` opens the official desktop client after confirmation.
5. With the phone on mobile data and the computer on Wi-Fi, compare the caller's ID on the phone, grant view access, and disconnect from AnyDesk. Add input only when the phone supports the matching plugin and the owner approves it.
