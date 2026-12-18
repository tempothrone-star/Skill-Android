package com.skillandroid.indicator;

import android.app.KeyguardManager;
import android.content.Context;
import android.os.SystemClock;
import android.os.PowerManager;
import android.os.Build;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;

final class RemoteAccess {
    static final String NOTICE = "remote-access";
    private static final long REQUEST_WINDOW_MS = 120_000L;
    private static long armedUntil;
    private static long activeUntil;
    private static int minutes = 15;
    private static String pending;
    private static String active;
    private static String deviceAlias;

    private RemoteAccess() { }

    static boolean enabled() {
        return remainingSeconds() > 0 || waiting();
    }

    static boolean supported() {
        return Build.VERSION.SDK_INT >= 24;
    }

    static boolean waiting() {
        return SystemClock.elapsedRealtime() < armedUntil;
    }

    static String pendingToken() {
        return waiting() ? pending : null;
    }

    static String deviceAlias() {
        return deviceAlias;
    }

    static int minutes() {
        return minutes;
    }

    static void arm(int requestedMinutes) {
        minutes = requestedMinutes;
        pending = null;
        active = null;
        activeUntil = 0;
        deviceAlias = null;
        armedUntil = SystemClock.elapsedRealtime() + REQUEST_WINDOW_MS;
    }

    static int request(String token, String alias) {
        if (!waiting()) {
            return 4;
        }
        if (pending != null && !pending.equals(token)) {
            return 7;
        }
        pending = token;
        deviceAlias = alias;
        return 1;
    }

    static String verificationCode(String token) {
        return verificationCode(token.getBytes(StandardCharsets.US_ASCII));
    }

    static String verificationCode(byte[] data) {
        try {
            byte[] hash = MessageDigest.getInstance("SHA-256").digest(data);
            return String.format(java.util.Locale.ROOT, "%02X%02X%02X%02X",
                    hash[0] & 255, hash[1] & 255, hash[2] & 255, hash[3] & 255);
        } catch (NoSuchAlgorithmException unavailable) {
            throw new IllegalStateException("SHA-256 unavailable", unavailable);
        }
    }

    static boolean approve(String token) {
        if (token == null || !token.equals(pendingToken())) {
            return false;
        }
        active = token;
        pending = null;
        armedUntil = 0;
        activeUntil = SystemClock.elapsedRealtime() + minutes * 60_000L;
        return true;
    }

    static long remainingSeconds() {
        return Math.max(0, (activeUntil - SystemClock.elapsedRealtime() + 999L) / 1_000L);
    }

    static long noticeDuration() {
        return Math.max(1, Math.min(20_000L, activeUntil - SystemClock.elapsedRealtime()));
    }

    static void stop(Context context) {
        armedUntil = 0;
        activeUntil = 0;
        pending = null;
        active = null;
        deviceAlias = null;
        Indicator.clear(context, NOTICE);
    }

    static int availability(Context context, String token, boolean request) {
        if (!supported()) {
            return 6;
        }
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
        if (request) {
            return 1;
        }
        if (waiting()) {
            return 7;
        }
        return token.equals(active) && remainingSeconds() > 0 ? 1 : 4;
    }
}
