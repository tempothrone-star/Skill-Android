# Host tests for the sharing window

`RemoteAccess` decides who may use the phone, for how long, and for which client key. These tests run
the real `RemoteAccess.java` on a plain JVM, with tiny fakes for the few Android classes it touches, so
the rules can be checked without a device or the Android SDK. They do **not** replace testing on a phone;
see [TEST_PLAN.md](../TEST_PLAN.md).

```sh
python3 -m unittest discover -s tests -p test_companion_logic.py
```

Everything under `android/` and the fake `Indicator.java` exist only for these tests. They are never
packaged into the APK, which `build_apk.py` builds from `companion/src` alone.
