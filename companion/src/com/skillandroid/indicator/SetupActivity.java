package com.skillandroid.indicator;

import android.Manifest;
import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Insets;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.provider.Settings;
import android.view.View;
import android.view.WindowInsets;
import android.widget.Button;
import android.widget.Switch;
import android.widget.TextView;

public final class SetupActivity extends Activity {
    private static final String ASKED = "notification_permission_asked";
    private Switch enabled;
    private TextView status;
    private Button permission;
    private Button preview;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        setContentView(R.layout.setup);
        if (Build.VERSION.SDK_INT >= 35) {
            findViewById(R.id.screen).setOnApplyWindowInsetsListener((view, insets) -> {
                Insets bars = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout());
                view.setPadding(bars.left, bars.top, bars.right, bars.bottom);
                return insets;
            });
        }
        Indicator.createChannel(this);
        if (Build.VERSION.SDK_INT < 30) {
            ((TextView) findViewById(R.id.pairing_help)).setText(R.string.pairing_help_legacy);
            ((TextView) findViewById(R.id.developer_options_help)).setText(R.string.developer_options_help_legacy);
        }
        enabled = findViewById(R.id.activity_enabled);
        status = findViewById(R.id.status);
        permission = findViewById(R.id.permission);
        preview = findViewById(R.id.preview);
        enabled.setOnClickListener(view -> {
            Indicator.preferences(this).edit().putBoolean(Indicator.ENABLED, enabled.isChecked()).apply();
            if (!enabled.isChecked()) {
                Indicator.clearAll(this);
            }
            render();
        });
        permission.setOnClickListener(view -> openNotificationPermission());
        preview.setOnClickListener(view -> {
            if (Indicator.allowed(this)) {
                Indicator.show(this, "preview", true);
            }
            render();
        });
        findViewById(R.id.developer_options).setOnClickListener(view -> openDeveloperOptions());
    }

    @Override
    protected void onResume() {
        super.onResume();
        render();
    }

    private void render() {
        final boolean optedIn = Indicator.preferences(this).getBoolean(Indicator.ENABLED, false);
        final boolean ready = Indicator.allowed(this);
        enabled.setChecked(optedIn);
        status.setText(!optedIn ? R.string.indicator_off : ready ? R.string.indicator_ready : R.string.indicator_blocked);
        permission.setVisibility(optedIn && !ready ? View.VISIBLE : View.GONE);
        permission.setText(canAskForPermission() ? R.string.allow_notifications : R.string.notification_settings);
        preview.setVisibility(optedIn && ready ? View.VISIBLE : View.GONE);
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

    private void openDeveloperOptions() {
        try {
            startActivity(new Intent(Settings.ACTION_APPLICATION_DEVELOPMENT_SETTINGS));
        } catch (ActivityNotFoundException | SecurityException unavailable) {
            startActivity(new Intent(Settings.ACTION_SETTINGS));
        }
    }
}
