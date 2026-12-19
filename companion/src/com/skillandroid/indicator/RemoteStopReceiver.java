package com.skillandroid.indicator;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;

/** Handles only the immutable stop actions attached to this app's sharing notices. */
public final class RemoteStopReceiver extends BroadcastReceiver {
    static final String STOP_ADB = "com.skillandroid.indicator.STOP_ADB_SHARING";
    static final String STOP_APP = "com.skillandroid.indicator.STOP_APP_SHARING";

    @Override public void onReceive(Context context, Intent intent) {
        Uri data = intent.getData();
        if (data == null || !"agent-activity".equals(data.getScheme())) {
            return;
        }
        String window = data.getSchemeSpecificPart();
        if (STOP_ADB.equals(intent.getAction())) {
            if (window.equals(RemoteAccess.windowId())) {
                RemoteAccess.stop(context);
            } else {
                RemoteAccess.reconcile(context);
            }
        } else if (STOP_APP.equals(intent.getAction())) {
            AppBridgeService.stopFromNotice(context, window);
        }
    }
}
