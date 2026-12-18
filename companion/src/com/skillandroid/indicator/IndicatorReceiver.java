package com.skillandroid.indicator;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

public final class IndicatorReceiver extends BroadcastReceiver {
    private static final String SHOW = "com.skillandroid.indicator.SHOW";
    private static final String CLEAR = "com.skillandroid.indicator.CLEAR";
    private static final String REMOTE_CHECK = "com.skillandroid.indicator.REMOTE_CHECK";
    private static final String REMOTE_ACTIVITY = "com.skillandroid.indicator.REMOTE_ACTIVITY";
    private static final String VERIFY_SETUP = "com.skillandroid.indicator.VERIFY_SETUP";

    @Override
    public void onReceive(Context context, Intent intent) {
        if (!isOrderedBroadcast()) {
            return;
        }
        if (VERIFY_SETUP.equals(intent.getAction())) {
            DeviceSetup.verifiedByAdb();
            setResultCode(1);
            return;
        }
        if (REMOTE_CHECK.equals(intent.getAction()) || REMOTE_ACTIVITY.equals(intent.getAction())) {
            int status = RemoteAccess.availability(context);
            if (status == 1 && REMOTE_ACTIVITY.equals(intent.getAction())) {
                Indicator.show(context, RemoteAccess.NOTICE, false, RemoteAccess.noticeDuration());
            }
            setResultCode(status);
            return;
        }
        String session = intent.getStringExtra("session");
        if (session == null || !session.matches("[0-9a-f]{16}")) {
            return;
        }
        if (CLEAR.equals(intent.getAction())) {
            Indicator.clear(context, session);
            setResultCode(1);
        } else if (SHOW.equals(intent.getAction())) {
            show(context, session);
        }
    }

    private void show(Context context, String session) {
        if (!Indicator.preferences(context).getBoolean(Indicator.ENABLED, false)) {
            setResultCode(2);
            return;
        }
        Indicator.createChannel(context);
        if (!Indicator.allowed(context)) {
            setResultCode(3);
            return;
        }
        Indicator.show(context, session, false);
        setResultCode(1);
    }
}
