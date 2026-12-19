package com.skillandroid.indicator;

import android.content.Context;
import java.util.ArrayList;
import java.util.List;
import java.util.HashSet;
import java.util.Set;

/** Test double for the notification side of the app. Records what RemoteAccess asks it to clear. */
final class Indicator {
    static final String ENABLED = "enabled";
    static boolean optedIn = true;
    static boolean notificationsAllowed = true;
    static final List<String> cleared = new ArrayList<>();
    static final Set<String> visible = new HashSet<>();

    static final class Preferences {
        boolean getBoolean(String key, boolean fallback) {
            return optedIn;
        }
    }

    private Indicator() { }

    static Preferences preferences(Context context) {
        return new Preferences();
    }

    static boolean allowed(Context context) {
        return notificationsAllowed;
    }

    static void clear(Context context, String session) {
        cleared.add(session);
        visible.remove(session);
    }

    static boolean posted(Context context, String session) {
        return visible.contains(session);
    }
}
