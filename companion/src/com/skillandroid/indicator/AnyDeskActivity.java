package com.skillandroid.indicator;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.graphics.Insets;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.view.View;
import android.view.WindowInsets;
import android.widget.Button;
import android.widget.EditText;
import android.widget.TextView;
import org.json.JSONException;
import org.json.JSONObject;

public final class AnyDeskActivity extends Activity {
    private static final String PACKAGE = "com.anydesk.anydeskandroid";
    private static final Uri DOWNLOAD = Uri.parse("https://anydesk.com/en/downloads/android");
    private EditText phoneId;
    private EditText helperId;
    private TextView callerReminder;

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        setContentView(R.layout.anydesk);
        View screen = findViewById(R.id.anydesk_screen);
        if (Build.VERSION.SDK_INT >= 35) {
            screen.setOnApplyWindowInsetsListener((view, insets) -> {
                Insets bars = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout());
                view.setPadding(bars.left, bars.top, bars.right, bars.bottom);
                return insets;
            });
        }
        if (getResources().getConfiguration().screenWidthDp >= 600) {
            findViewById(R.id.anydesk_content).getLayoutParams().width =
                    Math.round(540 * getResources().getDisplayMetrics().density);
        }
        phoneId = findViewById(R.id.anydesk_phone_id);
        helperId = findViewById(R.id.anydesk_helper_id);
        callerReminder = findViewById(R.id.anydesk_caller);
        findViewById(R.id.anydesk_back).setOnClickListener(view -> finish());
        findViewById(R.id.anydesk_open).setOnClickListener(view -> openAnyDesk());
        findViewById(R.id.anydesk_share).setOnClickListener(view -> shareRequest());
    }

    @Override protected void onResume() {
        super.onResume();
        boolean installed = launchIntent() != null;
        ((Button) findViewById(R.id.anydesk_open)).setText(installed ? R.string.anydesk_open : R.string.anydesk_download);
        ((TextView) findViewById(R.id.anydesk_status)).setText(installed ? R.string.anydesk_installed : R.string.anydesk_missing);
        findViewById(R.id.anydesk_request).setVisibility(installed ? View.VISIBLE : View.GONE);
    }

    private Intent launchIntent() {
        return getPackageManager().getLaunchIntentForPackage(PACKAGE);
    }

    private void openAnyDesk() {
        Intent launch = launchIntent();
        try {
            if (launch != null) {
                startActivity(launch);
                return;
            }
        } catch (ActivityNotFoundException | SecurityException unavailable) {
            // Offer the official download if the installed client cannot open.
        }
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, DOWNLOAD).addCategory(Intent.CATEGORY_BROWSABLE));
        } catch (ActivityNotFoundException | SecurityException unavailable) {
            showMessage(R.string.anydesk_download, DOWNLOAD.toString());
        }
    }

    private String readId(EditText field) {
        String id = field.getText().toString().replaceAll("[\\s\\u00a0\\u202f-]", "");
        if (!id.matches("[1-9][0-9]{8,9}")) {
            field.setError(getText(R.string.anydesk_bad_id));
            field.requestFocus();
            return null;
        }
        return id;
    }

    private void shareRequest() {
        String phone = readId(phoneId);
        if (phone == null) {
            return;
        }
        String helper = readId(helperId);
        if (helper == null) {
            return;
        }
        if (phone.equals(helper)) {
            helperId.setError(getText(R.string.anydesk_distinct_ids));
            helperId.requestFocus();
            return;
        }
        String request;
        try {
            request = new JSONObject().put("type", "skill-android-anydesk").put("version", 1)
                    .put("phone_id", phone).put("helper_id", helper)
                    .put("created_at", System.currentTimeMillis() / 1000).toString();
        } catch (JSONException failure) {
            showMessage(R.string.anydesk_share, getText(R.string.anydesk_share_failed));
            return;
        }
        callerReminder.setText(getString(R.string.anydesk_caller, helper));
        callerReminder.setVisibility(View.VISIBLE);
        Intent share = new Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, request);
        try {
            startActivity(Intent.createChooser(share, getText(R.string.anydesk_share)));
        } catch (ActivityNotFoundException | SecurityException unavailable) {
            showMessage(R.string.anydesk_share, getText(R.string.anydesk_share_failed));
        }
    }

    private void showMessage(int title, CharSequence message) {
        new AlertDialog.Builder(this).setTitle(title).setMessage(message)
                .setPositiveButton(android.R.string.ok, null).show();
    }
}
