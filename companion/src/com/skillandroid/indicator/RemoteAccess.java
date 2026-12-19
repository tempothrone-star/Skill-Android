package com.skillandroid.indicator;

import android.app.KeyguardManager;
import android.content.Context;
import android.os.SystemClock;
import android.os.PowerManager;
import android.os.Build;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.List;
import java.util.Objects;
import java.util.UUID;

final class RemoteAccess {
    static final String NOTICE = "remote-access";
    static final String WINDOW = "remote-window";
    private static final long REQUEST_WINDOW_MS = 120_000L;
    private static final int RECORD_LIMIT = 50;
    private static final ArrayDeque<Action> record = new ArrayDeque<>();
    private static long recordedTotal;
    private static long armedUntil;
    private static long activeUntil;
    private static int minutes = 15;
    private static String pending;
    private static String pendingKey;
    private static String active;
    private static String activeKey;
    private static String windowId;
    private static String deviceAlias;

    private RemoteAccess() { }

    static final class Action {
        final long time;
        final String kind;

        Action(long time, String kind) {
            this.time = time;
            this.kind = kind;
        }
    }

    static void noteActivity(String kind) {
        boolean known = "inspect".equals(kind) || "screenshot".equals(kind) || "tap".equals(kind);
        if (record.size() == RECORD_LIMIT) {
            record.removeFirst();
        }
        record.addLast(new Action(System.currentTimeMillis(), known ? kind : "other"));
        recordedTotal++;
    }

    static List<Action> recentActions() {
        return new ArrayList<>(record);
    }

    static long recordedTotal() {
        return recordedTotal;
    }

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

    static String pendingKey() {
        return waiting() ? pendingKey : null;
    }

    static String windowId() {
        return windowId;
    }

    static String deviceAlias() {
        return deviceAlias;
    }

    static int minutes() {
        return minutes;
    }

    static void arm(int requestedMinutes) {
        record.clear();
        recordedTotal = 0;
        minutes = requestedMinutes;
        pending = null;
        pendingKey = null;
        active = null;
        activeKey = null;
        windowId = null;
        activeUntil = 0;
        deviceAlias = null;
        armedUntil = SystemClock.elapsedRealtime() + REQUEST_WINDOW_MS;
    }

    static int request(String token, String alias, String clientKey) {
        if (!waiting()) {
            return 4;
        }
        if (pending != null) {
            if (!pending.equals(token) || !Objects.equals(deviceAlias, alias)) {
                return 7;
            }
            if (!Objects.equals(pendingKey, clientKey)) {
                return 8;
            }
            return 1;
        }
        pending = token;
        pendingKey = clientKey;
        deviceAlias = alias;
        return 1;
    }

    static String verificationCode(String token) {
        return verificationCode(token.getBytes(StandardCharsets.US_ASCII), 4);
    }

    static String verificationCode(byte[] data, int bytes) {
        try {
            byte[] hash = MessageDigest.getInstance("SHA-256").digest(data);
            StringBuilder code = new StringBuilder(bytes * 2);
            for (int i = 0; i < bytes; i++) {
                code.append("0123456789ABCDEF".charAt((hash[i] & 255) >> 4));
                code.append("0123456789ABCDEF".charAt(hash[i] & 15));
            }
            return code.toString();
        } catch (NoSuchAlgorithmException unavailable) {
            throw new IllegalStateException("SHA-256 unavailable", unavailable);
        }
    }

    static boolean approve(String token) {
        if (token == null || !token.equals(pendingToken())) {
            return false;
        }
        active = token;
        activeKey = pendingKey;
        pending = null;
        pendingKey = null;
        armedUntil = 0;
        activeUntil = SystemClock.elapsedRealtime() + minutes * 60_000L;
        windowId = UUID.randomUUID().toString();
        return true;
    }

    static long remainingSeconds() {
        return Math.max(0, (activeUntil - SystemClock.elapsedRealtime() + 999L) / 1_000L);
    }

    static long remainingMillis() {
        return Math.max(0, activeUntil - SystemClock.elapsedRealtime());
    }

    static void reconcile(Context context) {
        if (activeUntil != 0 && (remainingMillis() == 0 || !Indicator.posted(context, WINDOW))) {
            stop(context);
        } else if (activeUntil == 0 && Indicator.posted(context, WINDOW)) {
            Indicator.clear(context, WINDOW);
        }
    }

    static long noticeDuration() {
        return Math.max(1, Math.min(20_000L, activeUntil - SystemClock.elapsedRealtime()));
    }

    static void stop(Context context) {
        armedUntil = 0;
        activeUntil = 0;
        pending = null;
        pendingKey = null;
        active = null;
        activeKey = null;
        windowId = null;
        deviceAlias = null;
        Indicator.clear(context, NOTICE);
        Indicator.clear(context, WINDOW);
    }

    static int availability(Context context, String token, String clientKey, boolean request) {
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
        if (!token.equals(active) || remainingSeconds() <= 0) {
            return 4;
        }
        return Objects.equals(activeKey, clientKey) ? 1 : 8;
    }
}
