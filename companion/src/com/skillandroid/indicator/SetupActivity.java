package com.skillandroid.indicator;

import android.Manifest;
import android.animation.ObjectAnimator;
import android.animation.ValueAnimator;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.ActivityNotFoundException;
import android.content.DialogInterface;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Insets;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import android.text.InputType;
import android.view.View;
import android.view.WindowInsets;
import android.widget.Button;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.Switch;
import android.widget.TextView;
import java.io.InputStream;
import java.text.DateFormat;
import java.util.Date;
import java.util.List;

public final class SetupActivity extends Activity {
    private static final String ASKED = "notification_permission_asked";
    private static final int SELECT_INVITATION = 2;
    private static final String ANYDESK_PACKAGE = "com.anydesk.anydeskandroid";
    private static final Uri ANYDESK_DOWNLOAD = Uri.parse("https://anydesk.com/en/downloads/android");
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Runnable updateStatus = this::render;
    private boolean resumed;
    private Switch enabled;
    private TextView status;
    private TextView statusDetail;
    private View statusDot;
    private Button permission;
    private Button preview;
    private Switch remoteSharing;
    private TextView remoteStatus;
    private Button remoteReview;
    private Button remoteLog;
    private TextView adbStatus;
    private TextView appBridgeStatus;
    private Button appBridgeSettings;
    private Button appBridgeInvite;
    private ScreenStatus displayed;
    private ObjectAnimator pulse;

    private enum ScreenStatus {
        OFF(R.string.indicator_off, R.string.indicator_off_help, R.color.status_inactive),
        BLOCKED(R.string.indicator_blocked, R.string.indicator_blocked_help, R.color.status_attention),
        READY(R.string.indicator_ready, R.string.indicator_ready_help, R.color.status_ready),
        PREVIEW(R.string.indicator_preview, R.string.indicator_preview_help, R.color.status_active),
        ACTIVE(R.string.indicator_active, R.string.indicator_active_help, R.color.status_active);

        final int title;
        final int detail;
        final int color;

        ScreenStatus(int title, int detail, int color) {
            this.title = title;
            this.detail = detail;
            this.color = color;
        }
    }

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        setContentView(R.layout.setup);
        if (Build.VERSION.SDK_INT < 23) {
            getWindow().setStatusBarColor(statusColor(R.color.hero_end));
        }
        if (Build.VERSION.SDK_INT < 26) {
            getWindow().setNavigationBarColor(statusColor(R.color.hero_end));
        }
        if (getResources().getConfiguration().screenWidthDp >= 600) {
            View content = findViewById(R.id.setup_content);
            content.getLayoutParams().width = Math.round(540 * getResources().getDisplayMetrics().density);
        }
        if (Build.VERSION.SDK_INT >= 35) {
            findViewById(R.id.screen).setOnApplyWindowInsetsListener((view, insets) -> {
                Insets bars = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout());
                view.setPadding(bars.left, bars.top, bars.right, bars.bottom);
                return insets;
            });
        }
        Indicator.createChannel(this);
        ((TextView) findViewById(R.id.pairing_help)).setText(DeviceSetup.connectionHelp(this));
        ((TextView) findViewById(R.id.device_version)).setText(getString(R.string.device_version, Build.VERSION.RELEASE));
        enabled = findViewById(R.id.activity_enabled);
        status = findViewById(R.id.status);
        statusDetail = findViewById(R.id.status_detail);
        statusDot = findViewById(R.id.status_dot);
        permission = findViewById(R.id.permission);
        preview = findViewById(R.id.preview);
        remoteSharing = findViewById(R.id.remote_sharing);
        remoteStatus = findViewById(R.id.remote_status);
        remoteReview = findViewById(R.id.remote_review);
        remoteLog = findViewById(R.id.remote_log);
        appBridgeStatus = findViewById(R.id.app_bridge_status);
        appBridgeSettings = findViewById(R.id.app_bridge_settings);
        appBridgeInvite = findViewById(R.id.app_bridge_invite);
        remoteSharing.setFilterTouchesWhenObscured(true);
        adbStatus = findViewById(R.id.adb_status);
        enabled.setOnClickListener(view -> {
            Indicator.preferences(this).edit().putBoolean(Indicator.ENABLED, enabled.isChecked()).apply();
            if (!enabled.isChecked()) {
                RemoteAccess.stop(this);
                AppBridgeService.stop();
                Indicator.clearAll(this);
            } else if (canAskForPermission() && !Indicator.preferences(this).getBoolean(ASKED, false)) {
                openNotificationPermission();
            }
            render();
        });
        permission.setOnClickListener(view -> openNotificationPermission());
        preview.setOnClickListener(view -> {
            if (Indicator.allowed(this)) {
                Indicator.show(this, Indicator.PREVIEW_TAG, true);
            }
            render();
        });
        findViewById(R.id.android_settings).setOnClickListener(view -> startActivity(new Intent(Settings.ACTION_SETTINGS)));
        findViewById(R.id.about_phone).setOnClickListener(view -> openSystemPage(Settings.ACTION_DEVICE_INFO_SETTINGS));
        findViewById(R.id.debug_options).setOnClickListener(view -> openSystemPage(Settings.ACTION_APPLICATION_DEVELOPMENT_SETTINGS));
        remoteSharing.setOnClickListener(view -> {
            if (!remoteSharing.isChecked()) {
                RemoteAccess.stop(this);
                render();
                return;
            }
            remoteSharing.setChecked(false);
            AppBridgeService.stop();
            chooseRemoteDuration();
        });
        remoteReview.setOnClickListener(view -> reviewRemoteRequest());
        remoteLog.setOnClickListener(view -> showRemoteActivity());
        appBridgeSettings.setOnClickListener(view -> openSystemPage(Settings.ACTION_ACCESSIBILITY_SETTINGS));
        appBridgeInvite.setOnClickListener(view -> {
            if (AppBridgeService.active()) {
                AppBridgeService.stop();
                render();
            } else {
                selectInvitation();
            }
        });
        findViewById(R.id.anydesk_open).setOnClickListener(view -> openAnyDesk());
    }

    @Override
    protected void onResume() {
        super.onResume();
        resumed = true;
        RemoteAccess.reconcile(this);
        AppBridgeService.clearStaleNotice(this);
        ((Button) findViewById(R.id.anydesk_open)).setText(
                anyDeskLaunchIntent() == null ? R.string.anydesk_download : R.string.anydesk_open);
        render();
    }

    @Override
    protected void onPause() {
        resumed = false;
        handler.removeCallbacks(updateStatus);
        animateDot(false);
        super.onPause();
    }

    private void render() {
        boolean optedIn = Indicator.preferences(this).getBoolean(Indicator.ENABLED, false);
        ScreenStatus current = screenStatus(optedIn);
        enabled.setChecked(optedIn);
        boolean canShare = RemoteAccess.supported() && optedIn && Indicator.allowed(this);
        if (!canShare && RemoteAccess.enabled()) {
            RemoteAccess.stop(this);
        }
        remoteSharing.setEnabled(canShare);
        remoteSharing.setChecked(RemoteAccess.enabled());
        remoteReview.setVisibility(canShare && RemoteAccess.pendingToken() != null ? View.VISIBLE : View.GONE);
        long requests = RemoteAccess.recordedTotal();
        remoteLog.setVisibility(requests > 0 ? View.VISIBLE : View.GONE);
        if (requests > 0) {
            remoteLog.setText(getString(R.string.remote_log_button, requests));
        }
        CharSequence remoteText = remoteStatusText(canShare);
        if (!remoteStatus.getText().equals(remoteText)) {
            remoteStatus.setText(remoteText);
        }
        boolean appMode = AppBridgeService.available();
        boolean appActive = AppBridgeService.active();
        if (!canShare && appActive) {
            AppBridgeService.stop();
            appActive = false;
        }
        appBridgeSettings.setVisibility(Build.VERSION.SDK_INT >= 24 && !appMode ? View.VISIBLE : View.GONE);
        appBridgeInvite.setVisibility(appMode ? View.VISIBLE : View.GONE);
        appBridgeInvite.setEnabled(canShare);
        appBridgeInvite.setText(appActive ? R.string.app_bridge_stop : R.string.app_bridge_invite);
        int appStatus = Build.VERSION.SDK_INT < 24 ? R.string.app_bridge_version
                : !appMode ? R.string.app_bridge_needs_service
                : !canShare ? R.string.app_bridge_requirements : AppBridgeService.status();
        if (!appBridgeStatus.getText().equals(getText(appStatus))) {
            appBridgeStatus.setText(appStatus);
        }
        if (current != displayed) {
            status.setText(current.title);
            statusDetail.setText(current.detail);
            ((GradientDrawable) statusDot.getBackground().mutate()).setColor(statusColor(current.color));
            permission.setVisibility(current == ScreenStatus.BLOCKED ? View.VISIBLE : View.GONE);
            preview.setVisibility(current == ScreenStatus.BLOCKED ? View.GONE : View.VISIBLE);
            preview.setEnabled(current == ScreenStatus.READY);
            displayed = current;
        }
        int connectionStatus = DeviceSetup.recentlyVerified() ? R.string.adb_verified : R.string.adb_unverified;
        if (!adbStatus.getText().equals(getText(connectionStatus))) {
            adbStatus.setText(connectionStatus);
        }
        if (current == ScreenStatus.BLOCKED) {
            int label = canAskForPermission() ? R.string.allow_notifications : R.string.notification_settings;
            if (!permission.getText().equals(getText(label))) {
                permission.setText(label);
            }
        }
        animateDot(resumed && (current == ScreenStatus.ACTIVE || current == ScreenStatus.PREVIEW));
        handler.removeCallbacks(updateStatus);
        if (resumed) {
            handler.postDelayed(updateStatus, 1_000);
        }
    }

    @SuppressWarnings("deprecation")
    private int statusColor(int resource) {
        return getResources().getColor(resource);
    }

    private CharSequence remoteStatusText(boolean canShare) {
        if (!RemoteAccess.supported()) {
            return getText(R.string.remote_version_required);
        }
        if (!canShare) {
            return getText(R.string.remote_requirements);
        }
        long seconds = RemoteAccess.remainingSeconds();
        if (seconds > 0) {
            return getString(R.string.remote_countdown, RemoteAccess.deviceAlias(), seconds / 60, seconds % 60);
        }
        return getText(RemoteAccess.pendingToken() != null ? R.string.remote_pending
                : RemoteAccess.waiting() ? R.string.remote_waiting : R.string.remote_off);
    }

    private void chooseRemoteDuration() {
        EditText input = new EditText(this);
        input.setInputType(InputType.TYPE_CLASS_NUMBER);
        input.setSelectAllOnFocus(true);
        input.setHint(R.string.remote_duration_hint);
        input.setText(Integer.toString(RemoteAccess.minutes()));
        input.selectAll();
        FrameLayout content = new FrameLayout(this);
        int margin = (int) (24 * getResources().getDisplayMetrics().density);
        content.setPadding(margin, 0, margin, 0);
        content.addView(input, new FrameLayout.LayoutParams(-1, -2));
        AlertDialog dialog = new AlertDialog.Builder(this).setTitle(R.string.remote_duration_title).setView(content)
                .setPositiveButton(R.string.remote_wait_button, null).setNegativeButton(android.R.string.cancel, null).show();
        Button confirm = dialog.getButton(DialogInterface.BUTTON_POSITIVE);
        confirm.setFilterTouchesWhenObscured(true);
        confirm.setOnClickListener(view -> {
            int value = readMinutes(input);
            if (value < 1 || value > 60) {
                input.setError(getText(R.string.remote_duration_help));
                return;
            }
            RemoteAccess.arm(value);
            dialog.dismiss();
            render();
        });
    }

    private int readMinutes(EditText input) {
        try {
            return Integer.parseInt(input.getText().toString());
        } catch (NumberFormatException invalid) {
            return 0;
        }
    }

    private void reviewRemoteRequest() {
        String token = RemoteAccess.pendingToken();
        if (token == null) {
            return;
        }
        String key = RemoteAccess.pendingKey();
        String message = getString(R.string.remote_verify_message, RemoteAccess.deviceAlias(),
                RemoteAccess.verificationCode(token), RemoteAccess.minutes(),
                key == null ? getString(R.string.remote_key_unreported) : key);
        AlertDialog dialog = new AlertDialog.Builder(this).setTitle(R.string.remote_verify_title).setMessage(message)
                .setPositiveButton(R.string.remote_verify_allow, (window, which) -> {
                    if (RemoteAccess.approve(token)) {
                        Indicator.showSharingWindow(this, RemoteAccess.WINDOW, R.string.remote_window_title,
                                getString(R.string.remote_window_summary, RemoteAccess.deviceAlias()),
                                RemoteAccess.remainingMillis(), RemoteStopReceiver.STOP_ADB, RemoteAccess.windowId());
                    } else {
                        RemoteAccess.stop(this);
                    }
                    render();
                }).setNegativeButton(R.string.remote_verify_deny, (window, which) -> {
                    RemoteAccess.stop(this);
                    render();
                }).show();
        dialog.getButton(DialogInterface.BUTTON_POSITIVE).setFilterTouchesWhenObscured(true);
    }

    private void showRemoteActivity() {
        DateFormat time = DateFormat.getTimeInstance(DateFormat.MEDIUM);
        StringBuilder message = new StringBuilder(getText(R.string.remote_log_note));
        List<RemoteAccess.Action> actions = RemoteAccess.recentActions();
        for (int i = actions.size() - 1; i >= 0; i--) {
            RemoteAccess.Action action = actions.get(i);
            int label;
            switch (action.kind) {
                case "inspect": label = R.string.remote_kind_inspect; break;
                case "screenshot": label = R.string.remote_kind_screenshot; break;
                case "tap": label = R.string.remote_kind_tap; break;
                default: label = R.string.remote_kind_other;
            }
            message.append('\n').append(time.format(new Date(action.time))).append("  ·  ").append(getText(label));
        }
        new AlertDialog.Builder(this).setTitle(R.string.remote_log_title).setMessage(message)
                .setPositiveButton(android.R.string.ok, null).show();
    }

    private void selectInvitation() {
        try {
            startActivityForResult(new Intent(Intent.ACTION_OPEN_DOCUMENT)
                    .addCategory(Intent.CATEGORY_OPENABLE).setType("*/*"), SELECT_INVITATION);
        } catch (ActivityNotFoundException unavailable) {
            invalidInvitation();
        }
    }

    @Override protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request == SELECT_INVITATION && result == RESULT_OK && data != null && data.getData() != null) {
            Uri uri = data.getData();
            new Thread(() -> {
                try (InputStream input = getContentResolver().openInputStream(uri)) {
                    AppInvitation invitation = AppInvitation.read(input);
                    runOnUiThread(() -> reviewInvitation(invitation));
                } catch (Exception unavailable) {
                    runOnUiThread(this::invalidInvitation);
                }
            }, "read-app-invitation").start();
        }
    }

    private void invalidInvitation() {
        if (!isFinishing() && !isDestroyed()) {
            new AlertDialog.Builder(this).setMessage(R.string.app_bridge_invalid_invitation)
                    .setPositiveButton(android.R.string.ok, null).show();
        }
    }

    private void reviewInvitation(AppInvitation invitation) {
        if (isFinishing() || isDestroyed()) {
            return;
        }
        if (invitation.targetsSensitiveSystemUi(this)) {
            new AlertDialog.Builder(this).setMessage(R.string.app_bridge_protected)
                    .setPositiveButton(android.R.string.ok, null).show();
            return;
        }
        String scope = invitation.tapIds.isEmpty() ? getString(R.string.app_bridge_view_only)
                : getString(R.string.app_bridge_tap_scope, android.text.TextUtils.join("\n", invitation.tapIds));
        String detail = getString(R.string.app_bridge_review_detail, invitation.alias, invitation.host + "  ·  " + invitation.port,
                invitation.code, invitation.minutes, invitation.packageName, scope);
        AlertDialog dialog = new AlertDialog.Builder(this).setTitle(R.string.app_bridge_review).setMessage(detail)
                .setPositiveButton(R.string.remote_verify_allow, (window, which) -> {
                    RemoteAccess.stop(this);
                    AppBridgeService.start(invitation);
                    render();
                }).setNegativeButton(R.string.remote_verify_deny, null).show();
        dialog.getButton(DialogInterface.BUTTON_POSITIVE).setFilterTouchesWhenObscured(true);
        dialog.getButton(DialogInterface.BUTTON_POSITIVE).setTextColor(statusColor(R.color.hero_end));
        dialog.getButton(DialogInterface.BUTTON_NEGATIVE).setTextColor(statusColor(R.color.hero_end));
    }


    private Intent anyDeskLaunchIntent() {
        return getPackageManager().getLaunchIntentForPackage(ANYDESK_PACKAGE);
    }

    private void openAnyDesk() {
        Intent launch = anyDeskLaunchIntent();
        try {
            if (launch != null) {
                startActivity(launch);
                return;
            }
        } catch (ActivityNotFoundException | SecurityException unavailable) {
            // Continue to the official download if the installed client cannot open.
        }
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, ANYDESK_DOWNLOAD).addCategory(Intent.CATEGORY_BROWSABLE));
        } catch (ActivityNotFoundException | SecurityException unavailable) {
            new AlertDialog.Builder(this).setTitle(R.string.anydesk_download)
                    .setMessage(ANYDESK_DOWNLOAD.toString()).setPositiveButton(android.R.string.ok, null).show();
        }
    }

    private void openSystemPage(String action) {
        try {
            startActivity(new Intent(action));
        } catch (ActivityNotFoundException | SecurityException unavailable) {
            startActivity(new Intent(Settings.ACTION_SETTINGS));
        }
    }

    private ScreenStatus screenStatus(boolean optedIn) {
        if (!optedIn) {
            return ScreenStatus.OFF;
        }
        if (!Indicator.allowed(this)) {
            return ScreenStatus.BLOCKED;
        }
        switch (Indicator.status(this)) {
            case RUNNING: return ScreenStatus.ACTIVE;
            case PREVIEW: return ScreenStatus.PREVIEW;
            default: return ScreenStatus.READY;
        }
    }

    private void animateDot(boolean animate) {
        if (animate && pulse == null) {
            pulse = ObjectAnimator.ofFloat(statusDot, "alpha", 1f, 0.4f);
            pulse.setDuration(850);
            pulse.setRepeatCount(ValueAnimator.INFINITE);
            pulse.setRepeatMode(ValueAnimator.REVERSE);
            pulse.start();
        } else if (!animate && pulse != null) {
            pulse.cancel();
            pulse = null;
            statusDot.setAlpha(1f);
        }
    }

    private boolean canAskForPermission() {
        return Build.VERSION.SDK_INT >= 33
                && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
                && (!Indicator.preferences(this).getBoolean(ASKED, false)
                    || shouldShowRequestPermissionRationale(Manifest.permission.POST_NOTIFICATIONS));
    }

    private void openNotificationPermission() {
        if (canAskForPermission()) {
            Indicator.preferences(this).edit().putBoolean(ASKED, true).apply();
            requestPermissions(new String[] { Manifest.permission.POST_NOTIFICATIONS }, 1);
            return;
        }
        if (Build.VERSION.SDK_INT >= 26) {
            try {
                startActivity(new Intent(Settings.ACTION_CHANNEL_NOTIFICATION_SETTINGS)
                        .putExtra(Settings.EXTRA_APP_PACKAGE, getPackageName())
                        .putExtra(Settings.EXTRA_CHANNEL_ID, Indicator.CHANNEL));
                return;
            } catch (ActivityNotFoundException unavailable) {
                // Fall back to application settings on devices without a channel settings page.
            }
        }
        startActivity(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                Uri.fromParts("package", getPackageName(), null)));
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] results) {
        super.onRequestPermissionsResult(requestCode, permissions, results);
        render();
    }

}
