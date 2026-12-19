package com.skillandroid.indicator;

import android.accessibilityservice.AccessibilityService;
import android.app.KeyguardManager;
import android.content.Context;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.os.PowerManager;
import android.os.SystemClock;
import android.view.accessibility.AccessibilityEvent;
import android.view.accessibility.AccessibilityNodeInfo;
import android.view.accessibility.AccessibilityWindowInfo;
import java.io.DataInputStream;
import java.io.DataOutputStream;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.cert.CertificateException;
import java.security.cert.X509Certificate;
import java.text.Normalizer;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.UUID;
import java.util.concurrent.FutureTask;
import java.util.concurrent.TimeUnit;
import java.util.regex.Pattern;
import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLSocket;
import javax.net.ssl.X509TrustManager;
import org.json.JSONArray;
import org.json.JSONObject;

public final class AppBridgeService extends AccessibilityService {
    static final String WINDOW = "app-bridge";
    private static final String NOTICE = "app-bridge-action";
    private static final int MAX_FRAME = 65536;
    private static final Pattern CONSEQUENCE = Pattern.compile("\\b(?:send|post|publish|invite|submit|upload|report|delete|erase|remove|"
            + "uninstall|overwrite|replace|clear (?:data|storage|history)|reset|format|confirm|pay|purchase|buy|checkout|order|transfer|"
            + "enable|disable|turn on|turn off|grant access|revoke access|switch account|sign out|shut down)\\b");
    private static final Pattern AMBIGUOUS = Pattern.compile("(?:accept|allow|continue|done|finish|next|ok|proceed|yes|"
            + "(?:button|btn|action|positive|negative)(?: [0-9]+|[0-9]+)?)");
    private static AppBridgeService instance;
    private static int status = R.string.app_bridge_idle;
    private final Handler main = new Handler(Looper.getMainLooper());
    private Session session;

    static boolean available() {
        return Build.VERSION.SDK_INT >= 24 && instance != null;
    }

    static int status() {
        return status;
    }

    static boolean active() {
        return instance != null && instance.session != null;
    }

    static void start(AppInvitation invitation) {
        if (available()) {
            instance.begin(invitation);
        }
    }

    static void stop() {
        if (active()) {
            instance.finish(instance.session, R.string.app_bridge_idle);
        }
    }

    static void stopFromNotice(Context context, String window) {
        if (active()) {
            if (window.equals(instance.session.windowId)) {
                stop();
            }
        } else {
            clearStaleNotice(context);
        }
    }

    static void clearStaleNotice(Context context) {
        if (!active() && Indicator.posted(context, WINDOW)) {
            Indicator.clear(context, WINDOW);
            Indicator.clear(context, NOTICE);
        }
    }

    @Override protected void onServiceConnected() {
        super.onServiceConnected();
        instance = this;
    }

    @Override public void onInterrupt() {
        stop();
    }

    @Override public void onDestroy() {
        if (instance == this) {
            stop();
            instance = null;
        }
        super.onDestroy();
    }

    @Override public void onAccessibilityEvent(AccessibilityEvent event) { }

    private boolean canShare() {
        KeyguardManager lock = getSystemService(KeyguardManager.class);
        PowerManager power = getSystemService(PowerManager.class);
        return !lock.isKeyguardLocked() && !lock.isDeviceLocked() && power.isInteractive()
                && Indicator.preferences(this).getBoolean(Indicator.ENABLED, false) && Indicator.allowed(this);
    }

    private void begin(AppInvitation invitation) {
        stop();
        if (!canShare()) {
            status = R.string.app_bridge_requirements;
            return;
        }
        Session next = new Session(invitation);
        session = next;
        status = R.string.app_bridge_connecting;
        main.postDelayed(next.expiry, next.remaining());
        Indicator.showSharingWindow(this, WINDOW, R.string.app_window_title,
                getString(R.string.app_window_summary, invitation.packageName), next.remaining(),
                RemoteStopReceiver.STOP_APP, next.windowId);
        new Thread(next::connect, "agent-app-bridge").start();
    }

    private void finish(Session target, int result) {
        if (session != target) {
            return;
        }
        session = null;
        main.removeCallbacks(target.expiry);
        target.close();
        Indicator.clear(this, NOTICE);
        Indicator.clear(this, WINDOW);
        status = result;
    }

    private JSONObject act(Session target, JSONObject request) throws Exception {
        if (session != target || target.remaining() <= 0 || !canShare() || !Indicator.posted(this, WINDOW)) {
            finish(target, R.string.app_bridge_idle);
            return error("Sharing ended. Wake the phone and approve a new session.");
        }
        String action = request.getString("action");
        if (action.equals("check")) {
            return new JSONObject().put("ready", true).put("device_alias", target.invite.alias)
                    .put("package", target.invite.packageName).put("seconds_left", target.remaining() / 1000L);
        }
        if (action.equals("stop")) {
            return new JSONObject().put("stopped", true);
        }
        if (!action.equals("inspect") && !action.equals("tap")) {
            return error("This mode supports check, inspect, tap, and stop.");
        }
        String selected = request.optString("id");
        if (action.equals("tap") && !target.invite.tapIds.contains(selected)) {
            return error("The phone owner did not approve that exact control.");
        }
        AccessibilityNodeInfo root = getRootInActiveWindow();
        if (root == null) {
            return error("Open the approved app on the phone.");
        }
        List<AccessibilityNodeInfo> nodes = new ArrayList<>();
        nodes.add(root);
        try {
            int windowId = root.getWindowId();
            if (!inApprovedWindow(root, target.invite.packageName, windowId)) {
                return error("Open the approved app on the phone.");
            }
            JSONArray controls = new JSONArray();
            AccessibilityNodeInfo match = null;
            for (int index = 0; index < nodes.size(); index++) {
                AccessibilityNodeInfo node = nodes.get(index);
                if (node.isPassword() || node.isEditable() || (Build.VERSION.SDK_INT >= 34 && node.isAccessibilityDataSensitive())) {
                    return error("An editable or protected screen is open. Continue on the phone.");
                }
                for (int child = 0; child < node.getChildCount(); child++) {
                    if (nodes.size() >= 512) {
                        return error("The app screen is too complex. Open a simpler screen on the phone.");
                    }
                    AccessibilityNodeInfo item = node.getChild(child);
                    if (item != null) {
                        nodes.add(item);
                    }
                }
                String id = node.getViewIdResourceName();
                if (!node.isVisibleToUser() || !node.isEnabled() || !node.isClickable() || id == null
                        || !id.startsWith(target.invite.packageName + ":id/") || id.length() > 250
                        || !target.invite.packageName.contentEquals(node.getPackageName() == null ? "" : node.getPackageName())) {
                    continue;
                }
                if (controls.length() < 80) {
                    controls.put(new JSONObject().put("id", id).put("approved", target.invite.tapIds.contains(id)));
                }
                if (action.equals("tap") && selected.equals(id)) {
                    if (match != null) {
                        return error("The approved control is ambiguous on this screen.");
                    }
                    match = node;
                }
            }
            if (action.equals("inspect")) {
                Indicator.show(this, NOTICE, false, Math.max(1, Math.min(20_000L, target.remaining())));
                return new JSONObject().put("package", target.invite.packageName).put("controls", controls);
            }
            if (match == null || target.remaining() <= 0 || !canShare() || !match.refresh()
                    || !selected.equals(match.getViewIdResourceName()) || !match.isVisibleToUser()
                    || !match.isEnabled() || !match.isClickable() || !Indicator.posted(this, WINDOW)
                    || !inApprovedWindow(match, target.invite.packageName, windowId)) {
                return error("The approved control is unavailable on the current screen.");
            }
            if (requiresOwner(selected, match)) {
                return error("This control requires you to act on the phone.");
            }
            Indicator.show(this, NOTICE, false, Math.max(1, Math.min(20_000L, target.remaining())));
            return new JSONObject().put("clicked", match.performAction(AccessibilityNodeInfo.ACTION_CLICK)).put("id", selected);
        } finally {
            for (AccessibilityNodeInfo node : nodes) {
                node.recycle();
            }
        }
    }

    private static boolean inApprovedWindow(AccessibilityNodeInfo node, String packageName, int windowId) {
        if (node.getWindowId() != windowId || node.getPackageName() == null || !packageName.contentEquals(node.getPackageName())) {
            return false;
        }
        AccessibilityWindowInfo window = node.getWindow();
        if (window == null) {
            return false;
        }
        try {
            return window.getType() == AccessibilityWindowInfo.TYPE_APPLICATION && window.isActive() && window.isFocused();
        } finally {
            window.recycle();
        }
    }

    private static String normalize(CharSequence value) {
        return value == null ? "" : Normalizer.normalize(value, Normalizer.Form.NFKC)
                .replaceAll("([a-z0-9])([A-Z])", "$1 $2").toLowerCase(Locale.ROOT)
                .replaceAll("[^\\p{L}\\p{N}]+", " ").trim();
    }

    private static boolean requiresOwner(String id, AccessibilityNodeInfo node) {
        String control = normalize(id.substring(id.indexOf('/') + 1));
        String text = normalize(node.getText());
        String description = normalize(node.getContentDescription());
        return CONSEQUENCE.matcher(control + " " + text + " " + description).find()
                || AMBIGUOUS.matcher(text).matches() || AMBIGUOUS.matcher(description).matches()
                || (text.isEmpty() && description.isEmpty() && AMBIGUOUS.matcher(control).matches());
    }

    private static JSONObject error(String message) throws org.json.JSONException {
        return new JSONObject().put("error", message);
    }

    private final class Session {
        final AppInvitation invite;
        final String windowId = UUID.randomUUID().toString();
        final long expiresAt;
        final Runnable expiry = () -> finish(this, R.string.app_bridge_expired);
        private Socket socket;
        private boolean closed;

        Session(AppInvitation invite) {
            this.invite = invite;
            expiresAt = SystemClock.elapsedRealtime() + invite.minutes * 60_000L;
        }

        long remaining() {
            return Math.max(0L, expiresAt - SystemClock.elapsedRealtime());
        }

        synchronized void track(Socket next) throws IOException {
            if (closed) {
                next.close();
                throw new IOException("Sharing has stopped");
            }
            socket = next;
        }

        synchronized void close() {
            closed = true;
            if (socket != null) {
                Socket connection = socket;
                socket = null;
                new Thread(() -> {
                    try {
                        connection.close();
                    } catch (IOException ignored) { }
                }, "stop-app-bridge").start();
            }
        }

        void connect() {
            int result = R.string.app_bridge_failed;
            try {
                SSLContext tls = SSLContext.getInstance("TLS");
                tls.init(null, new X509TrustManager[]{new CertificatePin(invite.fingerprint)}, null);
                try (Socket plain = new Socket()) {
                    track(plain);
                    plain.connect(new InetSocketAddress(invite.host, invite.port), 7000);
                    try (SSLSocket verified = (SSLSocket) tls.getSocketFactory().createSocket(plain, invite.host, invite.port, true)) {
                        List<String> protocols = new ArrayList<>();
                        for (String protocol : verified.getSupportedProtocols()) {
                            if (protocol.equals("TLSv1.2") || protocol.equals("TLSv1.3")) {
                                protocols.add(protocol);
                            }
                        }
                        verified.setEnabledProtocols(protocols.toArray(new String[0]));
                        verified.setSoTimeout(7000);
                        verified.startHandshake();
                        DataInputStream input = new DataInputStream(verified.getInputStream());
                        DataOutputStream output = new DataOutputStream(verified.getOutputStream());
                        write(output, new JSONObject().put("version", AppInvitation.VERSION).put("ticket", invite.ticket));
                        if (!read(input).optBoolean("ready")) {
                            return;
                        }
                        main.post(() -> {
                            if (session == this) {
                                status = R.string.app_bridge_connected;
                            }
                        });
                        result = R.string.app_bridge_idle;
                        while (remaining() > 0) {
                            verified.setSoTimeout((int) Math.max(1, remaining()));
                            JSONObject request = read(input);
                            FutureTask<JSONObject> action = new FutureTask<>(() -> act(this, request));
                            main.post(action);
                            try {
                                write(output, action.get(4, TimeUnit.SECONDS));
                            } finally {
                                action.cancel(false);
                            }
                            if (request.optString("action").equals("stop")) {
                                return;
                            }
                        }
                    }
                }
            } catch (Exception ignored) {
                // A failed transport never renews a session or repeats an action.
            } finally {
                final int ending = remaining() == 0 ? R.string.app_bridge_expired : result;
                main.post(() -> finish(this, ending));
            }
        }
    }

    private static JSONObject read(DataInputStream input) throws Exception {
        int size = input.readInt();
        if (size < 1 || size > MAX_FRAME) {
            throw new IOException("Invalid message size");
        }
        byte[] data = new byte[size];
        input.readFully(data);
        return new JSONObject(new String(data, StandardCharsets.UTF_8));
    }

    private static void write(DataOutputStream output, JSONObject value) throws IOException {
        byte[] data = value.toString().getBytes(StandardCharsets.UTF_8);
        if (data.length > MAX_FRAME) {
            throw new IOException("Message too large");
        }
        output.writeInt(data.length);
        output.write(data);
        output.flush();
    }

    private static final class CertificatePin implements X509TrustManager {
        private final byte[] expected;

        CertificatePin(String hex) {
            expected = new byte[32];
            for (int i = 0; i < expected.length; i++) {
                expected[i] = (byte) Integer.parseInt(hex.substring(i * 2, i * 2 + 2), 16);
            }
        }

        @Override public void checkServerTrusted(X509Certificate[] chain, String authType) throws CertificateException {
            if (chain == null || chain.length == 0) {
                throw new CertificateException("No server certificate");
            }
            try {
                chain[0].checkValidity();
                if (!MessageDigest.isEqual(expected, MessageDigest.getInstance("SHA-256").digest(chain[0].getEncoded()))) {
                    throw new CertificateException("The server certificate does not match the invitation");
                }
            } catch (java.security.NoSuchAlgorithmException unavailable) {
                throw new CertificateException(unavailable);
            }
        }

        @Override public void checkClientTrusted(X509Certificate[] chain, String authType) throws CertificateException {
            throw new CertificateException("This device is a TLS client");
        }

        @Override public X509Certificate[] getAcceptedIssuers() {
            return new X509Certificate[0];
        }
    }
}
