package com.skillandroid.indicator;

import android.app.AlarmManager;
import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.net.Uri;
import android.os.Build;
import android.os.SystemClock;

public final class LegacyExpiryReceiver extends BroadcastReceiver {
    private static final String DEADLINE = "deadline";

    private static SharedPreferences deadlines(Context context) {
        return context.getSharedPreferences("legacy_expiry", Context.MODE_PRIVATE);
    }

    private static Intent expiryIntent(Context context, String session) {
        return new Intent(context, LegacyExpiryReceiver.class)
                .setData(Uri.fromParts("agent-activity", session, null));
    }

    static void schedule(Context context, String session, long delay) {
        long deadline = SystemClock.elapsedRealtime() + delay;
        deadlines(context).edit().putLong(session, deadline).apply();
        Intent intent = expiryIntent(context, session).putExtra(DEADLINE, deadline);
        PendingIntent alarm = PendingIntent.getBroadcast(context, 0, intent,
                PendingIntent.FLAG_CANCEL_CURRENT | Indicator.immutableFlag());
        AlarmManager manager = (AlarmManager) context.getSystemService(Context.ALARM_SERVICE);
        if (Build.VERSION.SDK_INT >= 23) {
            manager.setExactAndAllowWhileIdle(AlarmManager.ELAPSED_REALTIME, deadline, alarm);
        } else {
            manager.setExact(AlarmManager.ELAPSED_REALTIME, deadline, alarm);
        }
    }

    static void cancel(Context context, String session) {
        PendingIntent alarm = PendingIntent.getBroadcast(context, 0, expiryIntent(context, session),
                PendingIntent.FLAG_NO_CREATE | Indicator.immutableFlag());
        if (alarm != null) {
            ((AlarmManager) context.getSystemService(Context.ALARM_SERVICE)).cancel(alarm);
            alarm.cancel();
        }
        deadlines(context).edit().remove(session).apply();
    }

    static void cancelAll(Context context) {
        for (String session : deadlines(context).getAll().keySet()) {
            cancel(context, session);
        }
    }

    @Override
    public void onReceive(Context context, Intent intent) {
        if (intent.getData() == null) {
            return;
        }
        String session = intent.getData().getSchemeSpecificPart();
        long deadline = intent.getLongExtra(DEADLINE, 0);
        if (deadline > 0 && deadline == deadlines(context).getLong(session, 0)
                && SystemClock.elapsedRealtime() >= deadline) {
            Indicator.clear(context, session);
        }
    }
}
