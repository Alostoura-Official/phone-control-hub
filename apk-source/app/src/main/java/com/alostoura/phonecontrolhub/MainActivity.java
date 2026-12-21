package com.alostoura.phonecontrolhub;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.print.PrintDocumentAdapter;
import android.print.PrintManager;
import android.view.KeyEvent;
import android.view.View;
import android.view.WindowManager;
import android.webkit.DownloadListener;
import android.webkit.GeolocationPermissions;
import android.webkit.PermissionRequest;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.ProgressBar;
import android.widget.Toast;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.HashMap;
import java.util.Map;

/**
 * Phone Control Hub — Android shell.
 *
 * A self-contained WebView wrapper around the bundled web UI (assets/ui).
 * The UI talks to the control server (pro/server.py) over the local
 * network; this activity only hosts it. Everything is bundled — no
 * external components are loaded at runtime.
 */
public class MainActivity extends Activity {

    private WebView web;
    private ProgressBar progress;
    private static final String START_PAGE = "index.html";
    private static final String UI_DIR = "ui";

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
        s.setDatabaseEnabled(true);
        s.setAllowFileAccess(true);
        s.setAllowContentAccess(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setCacheMode(WebSettings.LOAD_DEFAULT);
        // devices on the LAN use plain http (no TLS) — allow it inside the app
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.LOLLIPOP) {
            s.setMixedContentMode(WebSettings.MIXED_CONTENT_COMPATIBILITY_MODE);
        }
        web.setWebChromeClient(new Chrome());
        web.setWebViewClient(new Client());
        web.setDownloadListener(new Dl());

        // keep the screen on while controlling devices
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);

        if (savedInstanceState != null) {
            web.restoreState(savedInstanceState);
        } else {
            web.loadUrl("file:///android_asset/" + UI_DIR + "/" + START_PAGE);
        }
    }

    @Override
    protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        web.saveState(out);
    }

    @Override
    public boolean onKeyDown(int keyCode, KeyEvent event) {
        // back button navigates the web UI instead of exiting
        if (keyCode == KeyEvent.KEYCODE_BACK && web.canGoBack()) {
            web.goBack();
            return true;
        }
        return super.onKeyDown(keyCode, event);
    }

    /** Progress bar + fullscreen WebRTC/video permission glue. */
    private class Chrome extends WebChromeClient {
        @Override
        public void onProgressChanged(WebView view, int newProgress) {
            progress.setProgress(newProgress);
            progress.setVisibility(newProgress >= 100 ? View.GONE : View.VISIBLE);
        }

        @Override
        public void onPermissionRequest(final PermissionRequest request) {
            // the live screen may request video/audio related features
            runOnUiThread(() -> request.grant(request.getResources()));
        }

        @Override
        public void onGeolocationPermissionsShowPrompt(String origin,
                GeolocationPermissions.Callback cb) {
            cb.invoke(origin, false, false); // not used; deny quietly
        }
    }

    /** Keeps navigation inside the bundled UI; external links → browser. */
    private class Client extends WebViewClient {
        @Override
        public boolean shouldOverrideUrlLoading(WebView view, String url) {
            Uri uri = Uri.parse(url);
            String scheme = uri.getScheme() == null ? "" : uri.getScheme();
            if (scheme.equals("http") || scheme.equals("https")) {
                String host = uri.getHost() == null ? "" : uri.getHost();
                // local network server addresses stay in-app
                if (host.matches("^(localhost|127\\.0\\.0\\.1|10\\..*|192\\.168\\..*|172\\.(1[6-9]|2[0-9]|3[01])\\..*)$")) {
                    return false; // load in the WebView
                }
                try {
                    startActivity(new Intent(Intent.ACTION_VIEW, uri));
                } catch (Exception ignored) { }
                return true;
            }
            return false;
        }
    }

    /** APK/MP4 downloads from the server land in Downloads/. */
    private class Dl implements DownloadListener {
        @Override
        public void onDownloadStart(String url, String agent, String cd, String mime, long size) {
            Toast.makeText(MainActivity.this, R.string.downloading, Toast.LENGTH_SHORT).show();
            new Thread(() -> downloadToPublic(url)).start();
        }
    }

    private void downloadToPublic(String url) {
        try {
            InputStream in = new java.net.URL(url).openStream();
            File out = new File(getExternalFilesDir(null),
                    url.substring(url.lastIndexOf('/') + 1));
            try (OutputStream os = new FileOutputStream(out)) {
                byte[] buf = new byte[8192];
                int n;
                while ((n = in.read(buf)) > 0) os.write(buf, 0, n);
            }
            runOnUiThread(() -> Toast.makeText(this, out.getAbsolutePath(),
                    Toast.LENGTH_LONG).show());
        } catch (IOException e) {
            runOnUiThread(() -> Toast.makeText(this, e.getMessage(),
                    Toast.LENGTH_LONG).show());
        }
    }

    @Override
    protected void onPause() { super.onPause(); }
    @Override
    protected void onResume() { super.onResume(); }
}
