# Build Agent Activity

Agent Activity is a plain Android app with no external app libraries. The same APK supports Android 5.0 and later. It selects setup directions and notification capabilities on first launch. Verified remote sharing requires Android 7.0 or later. Install a JDK with `javac`, Python 3.9+, Android SDK Platform 36, and Build Tools 36.0.0. Set `ANDROID_HOME` or pass `--sdk` with the SDK directory.

Build an unsigned APK for inspection or your existing signing process.

```sh
python3 companion/build_apk.py --out Agent-Activity-unsigned.apk
```

Build a signed APK using a keystore you control. The script runs `apksigner verify` before writing the APK. Omit `ANDROID_ADB_KEYSTORE_PASSWORD` to let the signing tool prompt in your terminal. Reuse your signing key to update an existing installation.

```sh
python3 companion/build_apk.py --out Agent-Activity.apk --keystore your-keystore.p12 --key-alias your-alias
```

See [phone setup and verification](../references/companion.md) for use with the skill.

The [AnyDesk support screen](../references/anydesk.md) uses Android's launcher and share sheet. On the desktop, `scripts/anydesk_help.py` reviews the request and opens the installed client using AnyDesk's documented interfaces.

The [host tests](host-tests/README.md) exercise Java sharing rules with a JDK. GitHub Actions also builds the full APK with Android SDK 36. Use the [device test plan](TEST_PLAN.md) for notification and invitation behavior on Android.
