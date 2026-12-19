package com.skillandroid.indicator;

import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.net.Uri;
import android.provider.Settings;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.Collections;
import java.util.LinkedHashSet;
import java.util.Set;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

final class AppInvitation {
    static final int VERSION = 2;
    final String host;
    final int port;
    final String fingerprint;
    final String ticket;
    final String alias;
    final String code;
    final String packageName;
    final Set<String> tapIds;
    final int minutes;

    private AppInvitation(JSONObject input, String code) throws JSONException {
        this.code = code;
        host = input.getString("host");
        port = input.getInt("port");
        fingerprint = input.getString("fingerprint");
        ticket = input.getString("ticket");
        alias = input.getString("alias");
        packageName = input.getString("package");
        minutes = input.getInt("minutes");
        JSONArray ids = input.getJSONArray("ids");
        if (input.getInt("version") != VERSION || !host.matches("[a-zA-Z0-9.:%-]{1,253}")
                || port < 1 || port > 65535 || !fingerprint.matches("[0-9a-f]{64}") || !ticket.matches("[0-9a-f]{64}")
                || !alias.matches("[a-z0-9][a-z0-9-]{0,63}") || minutes < 1 || minutes > 60 || ids.length() > 16
                || !packageName.matches("[A-Za-z][A-Za-z0-9_]*(\\.[A-Za-z][A-Za-z0-9_]*)+")
                || packageName.startsWith("com.android.") || packageName.startsWith("com.lbe.security.miui")
                || packageName.startsWith("com.anydesk.")
                || packageName.matches("(?i).*(?:\\.)(?:settings|permissioncontroller|securitycenter|packageinstaller)(?:\\.|$).*")
                || packageName.equals("com.skillandroid.indicator")) {
            throw new JSONException("Invalid app bridge invitation");
        }
        Set<String> scope = new LinkedHashSet<>();
        for (int i = 0; i < ids.length(); i++) {
            String id = ids.getString(i);
            if (!id.startsWith(packageName + ":id/") || !id.matches("[A-Za-z0-9_.]+:id/[A-Za-z0-9_.]+") || id.length() > 250) {
                throw new JSONException("Invalid control in invitation");
            }
            scope.add(id);
        }
        tapIds = Collections.unmodifiableSet(scope);
    }

    static AppInvitation read(InputStream input) throws IOException, JSONException {
        if (input == null) {
            throw new IOException("No invitation file");
        }
        ByteArrayOutputStream buffer = new ByteArrayOutputStream();
        byte[] chunk = new byte[1024];
        int size;
        while ((size = input.read(chunk)) != -1) {
            if (buffer.size() + size > 8192) {
                throw new IOException("The invitation is too large");
            }
            buffer.write(chunk, 0, size);
        }
        byte[] data = buffer.toByteArray();
        return new AppInvitation(new JSONObject(new String(data, StandardCharsets.UTF_8)), RemoteAccess.verificationCode(data, 8));
    }

    @SuppressWarnings("deprecation")
    boolean targetsSensitiveSystemUi(Context context) {
        Intent installer = new Intent(Intent.ACTION_INSTALL_PACKAGE)
                .setDataAndType(Uri.parse("content://com.skillandroid.indicator/probe.apk"), "application/vnd.android.package-archive");
        Intent[] sensitive = {new Intent(Settings.ACTION_SETTINGS), new Intent(Settings.ACTION_SECURITY_SETTINGS),
                new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS), new Intent(Settings.ACTION_APPLICATION_DEVELOPMENT_SETTINGS),
                new Intent("android.intent.action.MANAGE_PERMISSIONS"), installer};
        PackageManager packages = context.getPackageManager();
        for (Intent intent : sensitive) {
            for (ResolveInfo handler : packages.queryIntentActivities(intent, PackageManager.MATCH_DEFAULT_ONLY)) {
                if (handler.activityInfo != null && packageName.equals(handler.activityInfo.packageName)) {
                    return true;
                }
            }
        }
        return false;
    }
}
