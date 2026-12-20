package com.alostoura.phonecontrolhub;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;
import android.provider.Settings;
import android.view.View;
import android.webkit.JavascriptInterface;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.ProgressBar;

import com.alostoura.phonecontrolhub.agent.R;
import org.json.JSONObject;

/**
 * Phone Control Hub — Agent shell.
 *
 * Hosts the bundled agent UI (assets/agent/agent.html) in a WebView and
 * exposes a native bridge (window.PchAgent) the page uses to execute
 * control commands through AgentService (an AccessibilityService).
 *
 * Control WITHOUT developer options and WITHOUT USB debugging: the user
 * only grants the app the Accessibility permission once.
 */
public class MainActivity extends Activity {

    private WebView web;
    private ProgressBar progress;
    private static final String START_PAGE = "file:///android_asset/agent/agent.html";

    @SuppressLint("SetJavaScriptEnabled")
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.main);

        web = findViewById(R.id.webview);
        progress = findViewById(R.id.progress);

        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setAllowFileAccess(true);
        // local-network control servers are plain http
        if (android.os.Build.VERSION.SDK_INT >= 27) {
            s.setMixedContentMode(android.webkit.WebSettings.MIXED_CONTENT_ALWAYS_ALLOW);
        }

        web.setWebViewClient(new WebViewClient() {
            @Override
            public void onPageFinished(WebView view, String url) {
                progress.setVisibility(View.GONE);
            }
        });
        web.addJavascriptInterface(new Bridge(), "PchAgent");

        // server address passed in from the QR / dashboard (?server=…&token=…)
        String url = START_PAGE;
        String data = getIntent().getDataString();
        if (data != null && data.contains("=")) {
            url = START_PAGE + (START_PAGE.contains("?") ? "&" : "?") +
                  data.substring(data.indexOf('?') + 1);
        }
        web.loadUrl(url);
    }

    /** JS bridge — called from agent.html. */
    private class Bridge {

        @JavascriptInterface
        public String getInfo() {
            JSONObject o = new JSONObject();
            try {
                o.put("model", android.os.Build.MODEL);
                o.put("brand", android.os.Build.BRAND);
                o.put("android_version", android.os.Build.VERSION.RELEASE);
                o.put("package", getPackageName());
                o.put("accessibility", AgentService.isRunning());
                android.os.BatteryManager bm =
                        (android.os.BatteryManager) getSystemService(BATTERY_SERVICE);
                if (bm != null) {
                    Integer pct = bm.getIntProperty(
                            android.os.BatteryManager.BATTERY_PROPERTY_CAPACITY);
                    if (pct != null && pct >= 0) o.put("battery", pct);
                }
            } catch (Exception ignored) {
            }
            return o.toString();
        }

        @JavascriptInterface
        public String exec(String requestJson) {
            return AgentService.execute(MainActivity.this, requestJson);
        }

        @JavascriptInterface
        public void openAccessibilitySettings() {
            startActivity(new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS));
        }
    }
}
