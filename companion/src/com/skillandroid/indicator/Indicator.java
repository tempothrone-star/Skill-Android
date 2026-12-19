package com.skillandroid.indicator;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.SystemClock;
import android.service.notification.StatusBarNotification;
import java.util.HashMap;
import java.util.Map;

final class Indicator {
    static final String CHANNEL = "agent_activity";
    static final String ENABLED = "enabled";
    static final String PREVIEW_TAG = "preview";
    private static final int NOTIFICATION_ID = 1;
    private static final long ACTIVITY_TIMEOUT_MS = 90_000L;
    private static final long PREVIEW_TIMEOUT_MS = 8_000L;
    private static final Map<String, Long> legacyNotices = new HashMap<>();

    enum Status { IDLE, PREVIEW, RUNNING }

    private Indicator() { }

    static SharedPreferences preferences(Context context) {
        return context.getSharedPreferences("indicator", Context.MODE_PRIVATE);
    }

    static NotificationManager manager(Context context) {
        return (NotificationManager) context.getSystemService(Context.NOTIFICATION_SERVICE);
    }

    static void createChannel(Context context) {
        if (Build.VERSION.SDK_INT >= 26) {
            NotificationChannel channel = new NotificationChannel(
                    CHANNEL, context.getString(R.string.channel_name), NotificationManager.IMPORTANCE_LOW);
            manager(context).createNotificationChannel(channel);
        }
    }

    static boolean allowed(Context context) {
        NotificationManager notifications = manager(context);
        if (Build.VERSION.SDK_INT >= 24 && !notifications.areNotificationsEnabled()) {
            return false;
        }
        if (Build.VERSION.SDK_INT < 26) {
            return true;
        }
        NotificationChannel channel = notifications.getNotificationChannel(CHANNEL);
        return channel != null && channel.getImportance() != NotificationManager.IMPORTANCE_NONE;
    }

    static Status status(Context context) {
        if (Build.VERSION.SDK_INT < 23) {
            return legacyStatus();
        }
        Status status = Status.IDLE;
        for (StatusBarNotification notification : manager(context).getActiveNotifications()) {
            if (notification.getId() != NOTIFICATION_ID || RemoteAccess.WINDOW.equals(notification.getTag())
                    || AppBridgeService.WINDOW.equals(notification.getTag())) {
                continue;
            }
            if (PREVIEW_TAG.equals(notification.getTag())) {
                status = Status.PREVIEW;
            } else {
                return Status.RUNNING;
            }
        }
        return status;
    }

    static boolean posted(Context context, String tag) {
        if (Build.VERSION.SDK_INT >= 23) {
            for (StatusBarNotification notification : manager(context).getActiveNotifications()) {
                if (notification.getId() == NOTIFICATION_ID && tag.equals(notification.getTag())) {
                    return true;
                }
            }
        }
        return false;
    }

    private static Status legacyStatus() {
        long now = SystemClock.elapsedRealtime();
        Status state = Status.IDLE;
        for (Map.Entry<String, Long> notice : legacyNotices.entrySet()) {
            if (notice.getValue() > now) {
                if (!PREVIEW_TAG.equals(notice.getKey())) {
                    return Status.RUNNING;
                }
                state = Status.PREVIEW;
            }
        }
        return state;
    }

    static int immutableFlag() {
        return Build.VERSION.SDK_INT >= 23 ? PendingIntent.FLAG_IMMUTABLE : 0;
    }

    static void show(Context context, String session, boolean preview) {
        show(context, session, preview, preview ? PREVIEW_TIMEOUT_MS : ACTIVITY_TIMEOUT_MS);
    }

    static void show(Context context, String session, boolean preview, long timeout) {
        Intent openSetup = new Intent(context, SetupActivity.class);
        PendingIntent open = PendingIntent.getActivity(context, 0, openSetup,
                PendingIntent.FLAG_UPDATE_CURRENT | immutableFlag());
        Notification.Builder notice = (Build.VERSION.SDK_INT >= 26
                ? new Notification.Builder(context, CHANNEL)
                : legacyNotice(context))
                .setSmallIcon(R.drawable.ic_activity)
                .setColor(Color.rgb(8, 127, 115))
                .setContentTitle(context.getString(preview ? R.string.preview_title : R.string.active_title))
                .setContentText(context.getString(preview ? R.string.preview_summary : R.string.active_summary))
                .setContentIntent(open)
                .setCategory(Notification.CATEGORY_STATUS)
                .setVisibility(Notification.VISIBILITY_PRIVATE)
                .setProgress(0, 0, true)
                .setOnlyAlertOnce(true)
                .setShowWhen(false)
                .setOngoing(!preview);
        if (Build.VERSION.SDK_INT >= 26) {
            notice.setTimeoutAfter(timeout);
        } else {
            LegacyExpiryReceiver.schedule(context, session, timeout);
        }
        manager(context).notify(session, NOTIFICATION_ID, notice.build());
        if (Build.VERSION.SDK_INT < 23) {
            legacyNotices.put(session, SystemClock.elapsedRealtime() + timeout);
        }
    }

    @SuppressWarnings("deprecation")
    static void showSharingWindow(Context context, String tag, int title, String description, long remaining,
                                  String action, String window) {
        if (Build.VERSION.SDK_INT < 24 || remaining <= 0) {
            return;
        }
        PendingIntent open = PendingIntent.getActivity(context, 0, new Intent(context, SetupActivity.class),
                PendingIntent.FLAG_UPDATE_CURRENT | immutableFlag());
        Intent stopRequest = new Intent(context, RemoteStopReceiver.class).setAction(action)
                .setData(Uri.fromParts("agent-activity", window, null));
        PendingIntent stop = PendingIntent.getBroadcast(context, 0, stopRequest, immutableFlag());
        Notification.Builder notice = (Build.VERSION.SDK_INT >= 26
                ? new Notification.Builder(context, CHANNEL) : legacyNotice(context))
                .setSmallIcon(R.drawable.ic_activity)
                .setColor(Color.rgb(8, 127, 115))
                .setContentTitle(context.getString(title))
                .setContentText(description)
                .setContentIntent(open)
                .setDeleteIntent(stop)
                .setCategory(Notification.CATEGORY_STATUS)
                .setVisibility(Notification.VISIBILITY_PRIVATE)
                .setOnlyAlertOnce(true)
                .setOngoing(true)
                .setShowWhen(true)
                .setUsesChronometer(true)
                .setChronometerCountDown(true)
                .setWhen(System.currentTimeMillis() + remaining)
                .addAction(new Notification.Action.Builder(R.drawable.ic_activity, context.getString(R.string.remote_stop_button), stop).build());
        if (Build.VERSION.SDK_INT >= 26) {
            notice.setTimeoutAfter(remaining);
        } else {
            LegacyExpiryReceiver.schedule(context, tag, remaining);
        }
        manager(context).notify(tag, NOTIFICATION_ID, notice.build());
    }

    @SuppressWarnings("deprecation")
    private static Notification.Builder legacyNotice(Context context) {
        return new Notification.Builder(context).setPriority(Notification.PRIORITY_LOW);
    }

    static void clear(Context context, String session) {
        legacyNotices.remove(session);
        manager(context).cancel(session, NOTIFICATION_ID);
        if (Build.VERSION.SDK_INT < 26) {
            LegacyExpiryReceiver.cancel(context, session);
        }
    }

    static void clearAll(Context context) {
        legacyNotices.clear();
        manager(context).cancelAll();
        if (Build.VERSION.SDK_INT < 26) {
            LegacyExpiryReceiver.cancelAll(context);
        }
    }
}
