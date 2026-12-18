package com.skillandroid.indicator;

import android.app.KeyguardManager;
import android.content.Context;
import android.os.SystemClock;
import android.os.PowerManager;

final class RemoteAccess {
    static final String NOTICE = "remote-access";
    private static final long WINDOW = 15 * 60 * 1_000L;
    private static long until;

    private RemoteAccess() { }

    static boolean enabled() {
        return SystemClock.elapsedRealtime() < until;
    }

    static void start() {
        until = SystemClock.elapsedRealtime() + WINDOW;
    }

    static long noticeDuration() {
        return Math.max(1, Math.min(20_000L, until - SystemClock.elapsedRealtime()));
    }

    static void stop(Context context) {
        until = 0;
        Indicator.clear(context, NOTICE);
    }

    static int availability(Context context) {
        if (!enabled()) {
            return 4;
        }
        KeyguardManager keyguard = context.getSystemService(KeyguardManager.class);
        PowerManager power = context.getSystemService(PowerManager.class);
        if (keyguard.isDeviceLocked() || keyguard.isKeyguardLocked() || !power.isInteractive()) {
            return 5;
        }
        if (!Indicator.preferences(context).getBoolean(Indicator.ENABLED, false) || !Indicator.allowed(context)) {
            return 3;
        }
        return 1;
    }
}
