package com.skillandroid.indicator;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

public final class IndicatorReceiver extends BroadcastReceiver {
    private static final String SHOW = "com.skillandroid.indicator.SHOW";
    private static final String CLEAR = "com.skillandroid.indicator.CLEAR";
    private static final String REMOTE_CHECK = "com.skillandroid.indicator.REMOTE_CHECK";
    private static final String REMOTE_ACTIVITY = "com.skillandroid.indicator.REMOTE_ACTIVITY";
    private static final String REMOTE_REQUEST = "com.skillandroid.indicator.REMOTE_REQUEST";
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
        String action = intent.getAction();
        boolean request = REMOTE_REQUEST.equals(action);
        if (request || REMOTE_CHECK.equals(action) || REMOTE_ACTIVITY.equals(action)) {
            String token = intent.getStringExtra("proof");
            if (token == null || !token.matches("[0-9a-f]{64}")) {
                return;
            }
            int status = RemoteAccess.availability(context, token, request);
            if (status == 1 && request) {
                String alias = intent.getStringExtra("device");
                if (alias == null || !alias.matches("[a-z0-9][a-z0-9-]{0,63}")) {
                    return;
                }
                status = RemoteAccess.request(token, alias);
            } else if (status == 1 && REMOTE_ACTIVITY.equals(action)) {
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
