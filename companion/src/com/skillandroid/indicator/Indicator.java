package com.skillandroid.indicator;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Color;

final class Indicator {
    static final String CHANNEL = "agent_activity";
    static final String ENABLED = "enabled";
    private static final int NOTIFICATION_ID = 1;
    private static final long ACTIVITY_TIMEOUT_MS = 90_000L;
    private static final long PREVIEW_TIMEOUT_MS = 8_000L;

    private Indicator() { }

    static SharedPreferences preferences(Context context) {
        return context.getSharedPreferences("indicator", Context.MODE_PRIVATE);
    }

    static NotificationManager manager(Context context) {
        return context.getSystemService(NotificationManager.class);
    }

    static void createChannel(Context context) {
        NotificationChannel channel = new NotificationChannel(
                CHANNEL, context.getString(R.string.channel_name), NotificationManager.IMPORTANCE_LOW);
        manager(context).createNotificationChannel(channel);
    }

    static boolean allowed(Context context) {
        NotificationManager notifications = manager(context);
        NotificationChannel channel = notifications.getNotificationChannel(CHANNEL);
        return notifications.areNotificationsEnabled() && channel != null
                && channel.getImportance() != NotificationManager.IMPORTANCE_NONE;
    }

    static void show(Context context, String session, boolean preview) {
        Intent openSetup = new Intent(context, SetupActivity.class);
        PendingIntent open = PendingIntent.getActivity(context, 0, openSetup,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        Notification notice = new Notification.Builder(context, CHANNEL)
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
                .setOngoing(!preview)
                .setTimeoutAfter(preview ? PREVIEW_TIMEOUT_MS : ACTIVITY_TIMEOUT_MS)
                .build();
        manager(context).notify(session, NOTIFICATION_ID, notice);
    }

    static void clear(Context context, String session) {
        manager(context).cancel(session, NOTIFICATION_ID);
    }
}
