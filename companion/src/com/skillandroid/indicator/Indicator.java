package com.skillandroid.indicator;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.os.Build;
import android.service.notification.StatusBarNotification;

final class Indicator {
    static final String CHANNEL = "agent_activity";
    static final String ENABLED = "enabled";
    static final String PREVIEW_TAG = "preview";
    private static final int NOTIFICATION_ID = 1;
    private static final long ACTIVITY_TIMEOUT_MS = 90_000L;
    private static final long PREVIEW_TIMEOUT_MS = 8_000L;

    enum Status { IDLE, PREVIEW, RUNNING }

    private Indicator() { }

    static SharedPreferences preferences(Context context) {
        return context.getSharedPreferences("indicator", Context.MODE_PRIVATE);
    }

    static NotificationManager manager(Context context) {
        return context.getSystemService(NotificationManager.class);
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
        if (!notifications.areNotificationsEnabled()) {
            return false;
        }
        if (Build.VERSION.SDK_INT < 26) {
            return true;
        }
        NotificationChannel channel = notifications.getNotificationChannel(CHANNEL);
        return channel != null && channel.getImportance() != NotificationManager.IMPORTANCE_NONE;
    }

    static Status status(Context context) {
        Status status = Status.IDLE;
        for (StatusBarNotification notification : manager(context).getActiveNotifications()) {
            if (notification.getId() != NOTIFICATION_ID) {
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

    static void show(Context context, String session, boolean preview) {
        show(context, session, preview, preview ? PREVIEW_TIMEOUT_MS : ACTIVITY_TIMEOUT_MS);
    }

    static void show(Context context, String session, boolean preview, long timeout) {
        Intent openSetup = new Intent(context, SetupActivity.class);
        PendingIntent open = PendingIntent.getActivity(context, 0, openSetup,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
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
    }

    @SuppressWarnings("deprecation")
    private static Notification.Builder legacyNotice(Context context) {
        return new Notification.Builder(context).setPriority(Notification.PRIORITY_LOW);
    }

    static void clear(Context context, String session) {
        manager(context).cancel(session, NOTIFICATION_ID);
        if (Build.VERSION.SDK_INT < 26) {
            LegacyExpiryReceiver.cancel(context, session);
        }
    }

    static void clearAll(Context context) {
        manager(context).cancelAll();
        if (Build.VERSION.SDK_INT < 26) {
            LegacyExpiryReceiver.cancelAll(context);
        }
    }
}
