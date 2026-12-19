package com.skillandroid.indicator;

import android.app.KeyguardManager;
import android.content.Context;
import android.os.Build;
import android.os.PowerManager;
import android.os.SystemClock;

/** Plain-JVM checks of the sharing-window rules. Prints one line per check and exits non-zero on any failure. */
public final class RemoteAccessTest {
    private static final String TOKEN = fill('a', 64);
    private static final String OTHER_TOKEN = fill('b', 64);
    private static final String KEY = "SHA256:" + fill('A', 43);
    private static final String OTHER_KEY = "SHA256:" + fill('B', 43);
    private static final long MINUTE = 60_000L;

    private static int failures;
    private static Context context;
    private static KeyguardManager keyguard;
    private static PowerManager power;

    private static String fill(char letter, int count) {
        char[] text = new char[count];
        java.util.Arrays.fill(text, letter);
        return new String(text);
    }

    private static void check(String name, Object expected, Object actual) {
        boolean ok = expected == null ? actual == null : expected.equals(actual);
        System.out.println((ok ? "ok   " : "FAIL ") + name + (ok ? "" : " (expected " + expected + ", got " + actual + ")"));
        if (!ok) {
            failures++;
        }
    }

    private static void reset() {
        SystemClock.now = 1_000_000L;
        Build.VERSION.SDK_INT = 34;
        Indicator.optedIn = true;
        Indicator.notificationsAllowed = true;
        Indicator.cleared.clear();
        Indicator.visible.clear();
        keyguard.locked = false;
        power.interactive = true;
        RemoteAccess.stop(context);
        Indicator.cleared.clear();
    }

    private static void approved(String key, int minutes) {
        RemoteAccess.arm(minutes);
        check("request accepted", 1, RemoteAccess.request(TOKEN, "my-phone", key));
        check("approve succeeds", true, RemoteAccess.approve(TOKEN));
        Indicator.visible.add(RemoteAccess.WINDOW);
    }

    public static void main(String[] args) {
        context = new Context();
        keyguard = new KeyguardManager();
        power = new PowerManager();
        context.services.put(KeyguardManager.class, keyguard);
        context.services.put(PowerManager.class, power);

        reset();
        check("off by default", 4, RemoteAccess.availability(context, TOKEN, null, false));
        check("not enabled by default", false, RemoteAccess.enabled());

        reset();
        approved(KEY, 15);
        check("same token and key is allowed", 1, RemoteAccess.availability(context, TOKEN, KEY, false));
        check("same token, different key is refused", 8, RemoteAccess.availability(context, TOKEN, OTHER_KEY, false));
        check("same token, no key is refused when a key was approved", 8, RemoteAccess.availability(context, TOKEN, null, false));
        check("different token is refused", 4, RemoteAccess.availability(context, OTHER_TOKEN, KEY, false));

        reset();
        approved(null, 15);
        check("unbound window allows a keyless check", 1, RemoteAccess.availability(context, TOKEN, null, false));
        check("unbound window refuses a newly appearing key", 8, RemoteAccess.availability(context, TOKEN, KEY, false));

        reset();
        RemoteAccess.arm(10);
        check("pending key is not shown before a request", null, RemoteAccess.pendingKey());
        check("first request", 1, RemoteAccess.request(TOKEN, "my-phone", KEY));
        check("pending key is shown for review", KEY, RemoteAccess.pendingKey());
        check("pending token is shown for review", TOKEN, RemoteAccess.pendingToken());
        check("same request from a different key is refused", 8, RemoteAccess.request(TOKEN, "my-phone", OTHER_KEY));
        check("a different request cannot replace it", 7, RemoteAccess.request(OTHER_TOKEN, "my-phone", KEY));
        check("a different alias cannot replace it", 7, RemoteAccess.request(TOKEN, "other-phone", KEY));
        check("pending key survives refused attempts", KEY, RemoteAccess.pendingKey());
        check("checks are blocked while a request awaits review", 7, RemoteAccess.availability(context, TOKEN, KEY, false));
        check("approving the wrong token fails", false, RemoteAccess.approve(OTHER_TOKEN));
        check("approving null fails", false, RemoteAccess.approve(null));
        check("approving the right token works", true, RemoteAccess.approve(TOKEN));
        check("pending key is cleared after approval", null, RemoteAccess.pendingKey());
        check("window length follows the choice", 10 * MINUTE, RemoteAccess.remainingMillis());

        reset();
        approved(KEY, 5);
        SystemClock.now += 5 * MINUTE - 1;
        check("still allowed just before expiry", 1, RemoteAccess.availability(context, TOKEN, KEY, false));
        SystemClock.now += 2;
        check("refused after expiry", 4, RemoteAccess.availability(context, TOKEN, KEY, false));
        check("no time remains", 0L, RemoteAccess.remainingMillis());
        check("window is not enabled after expiry", false, RemoteAccess.enabled());

        reset();
        approved(KEY, 5);
        RemoteAccess.stop(context);
        check("stop revokes the window", 4, RemoteAccess.availability(context, TOKEN, KEY, false));
        check("stop clears the activity notice", true, Indicator.cleared.contains(RemoteAccess.NOTICE));
        check("stop clears the window notice", true, Indicator.cleared.contains(RemoteAccess.WINDOW));
        RemoteAccess.arm(5);
        check("a new window does not inherit the old key", 1, RemoteAccess.request(TOKEN, "my-phone", OTHER_KEY));
        check("new window shows the new key", OTHER_KEY, RemoteAccess.pendingKey());

        reset();
        RemoteAccess.arm(5);
        SystemClock.now += 120_001L;
        check("setup window closes after two minutes", 4, RemoteAccess.request(TOKEN, "my-phone", KEY));

        reset();
        approved(KEY, 5);
        keyguard.locked = true;
        check("locked phone is refused", 5, RemoteAccess.availability(context, TOKEN, KEY, false));
        keyguard.locked = false;
        power.interactive = false;
        check("sleeping phone is refused", 5, RemoteAccess.availability(context, TOKEN, KEY, false));
        power.interactive = true;
        Indicator.notificationsAllowed = false;
        check("blocked notifications are refused", 3, RemoteAccess.availability(context, TOKEN, KEY, false));
        Indicator.notificationsAllowed = true;
        Indicator.optedIn = false;
        check("indicator switched off is refused", 3, RemoteAccess.availability(context, TOKEN, KEY, false));
        Indicator.optedIn = true;
        Build.VERSION.SDK_INT = 23;
        check("Android 6 is unsupported", 6, RemoteAccess.availability(context, TOKEN, KEY, false));

        reset();
        Indicator.cleared.clear();
        Indicator.visible.add(RemoteAccess.WINDOW);
        RemoteAccess.reconcile(context);
        check("reconcile removes a stale window notice when sharing is off", true, Indicator.cleared.contains(RemoteAccess.WINDOW));
        approved(KEY, 5);
        Indicator.cleared.clear();
        RemoteAccess.reconcile(context);
        check("reconcile keeps the window notice while sharing is on", false, Indicator.cleared.contains(RemoteAccess.WINDOW));
        Indicator.visible.clear();
        RemoteAccess.reconcile(context);
        check("dismissing a window notice revokes access", 4, RemoteAccess.availability(context, TOKEN, KEY, false));
        check("ADB keeps the original verification format", "2CF24DBA", RemoteAccess.verificationCode("hello"));
        check("app invitations use sixteen characters", "2CF24DBA5FB0A30E",
                RemoteAccess.verificationCode(new byte[] {104, 101, 108, 108, 111}, 8));

        reset();
        approved(KEY, 30);
        check("activity notice is capped at 20 seconds", 20_000L, RemoteAccess.noticeDuration());
        SystemClock.now += 30 * MINUTE - 5_000L;
        check("activity notice never outlives the window", 5_000L, RemoteAccess.noticeDuration());

        reset();
        RemoteAccess.arm(5);
        RemoteAccess.noteActivity("tap");
        RemoteAccess.noteActivity("screenshot");
        RemoteAccess.noteActivity("inspect");
        RemoteAccess.noteActivity("rm -rf");
        RemoteAccess.noteActivity(null);
        check("activity count", 5L, RemoteAccess.recordedTotal());
        check("known kinds are kept", "tap", RemoteAccess.recentActions().get(0).kind);
        check("unknown kinds become other", "other", RemoteAccess.recentActions().get(3).kind);
        check("missing kinds become other", "other", RemoteAccess.recentActions().get(4).kind);
        for (int index = 0; index < 100; index++) {
            RemoteAccess.noteActivity("tap");
        }
        check("record is capped", 50, RemoteAccess.recentActions().size());
        check("total keeps counting past the cap", 105L, RemoteAccess.recordedTotal());
        RemoteAccess.stop(context);
        check("stopping keeps the record for review", 105L, RemoteAccess.recordedTotal());
        RemoteAccess.arm(5);
        check("a new window clears the record", 0L, RemoteAccess.recordedTotal());

        System.out.println(failures == 0 ? "ALL CHECKS PASSED" : failures + " CHECK(S) FAILED");
        System.exit(failures == 0 ? 0 : 1);
    }
}
