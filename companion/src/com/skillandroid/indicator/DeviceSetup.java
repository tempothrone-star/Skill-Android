package com.skillandroid.indicator;

import android.content.Context;
import android.content.pm.PackageManager;
import android.os.Build;
import android.os.SystemClock;

final class DeviceSetup {
    private static long verifiedUntil;

    private DeviceSetup() { }

    static int connectionHelp(Context context) {
        PackageManager packages = context.getPackageManager();
        boolean otherDevice = packages.hasSystemFeature(PackageManager.FEATURE_WATCH)
                || packages.hasSystemFeature(PackageManager.FEATURE_LEANBACK);
        if (Build.VERSION.SDK_INT < (otherDevice ? 33 : 30)) {
            return R.string.setup_usb;
        }
        return Build.VERSION.SDK_INT >= 37 ? R.string.setup_wifi_reconnect : R.string.setup_wifi;
    }

    static void verifiedByAdb() {
        verifiedUntil = SystemClock.elapsedRealtime() + 30_000L;
    }

    static boolean recentlyVerified() {
        return SystemClock.elapsedRealtime() < verifiedUntil;
    }
}
