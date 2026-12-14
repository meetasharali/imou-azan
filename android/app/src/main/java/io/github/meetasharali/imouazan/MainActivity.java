package io.github.meetasharali.imouazan;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.PowerManager;
import android.provider.Settings;
import android.view.View;
import android.webkit.CookieManager;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import java.net.HttpURLConnection;
import java.net.URL;

/** Shows the same setup page as the Windows/Linux versions, served by the engine on this phone. */
public class MainActivity extends Activity {
    private static final String URL_HOME = "http://127.0.0.1:8080/";
    private static final int FILE_REQ = 7;
    private WebView web;
    private ValueCallback<Uri[]> fileCallback;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private int waited = 0;

    @SuppressLint("SetJavaScriptEnabled")
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        web = new WebView(this);
        setContentView(web);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        CookieManager.getInstance().setAcceptCookie(true);
        web.setWebViewClient(new WebViewClient() {
            @Override
            public void onReceivedError(WebView view, WebResourceRequest req, WebResourceError err) {
                if (req.isForMainFrame()) waitForEngine();
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> cb, FileChooserParams p) {
                if (fileCallback != null) fileCallback.onReceiveValue(null);
                fileCallback = cb;
                Intent i = new Intent(Intent.ACTION_GET_CONTENT);
                i.addCategory(Intent.CATEGORY_OPENABLE);
                i.setType("audio/*");
                startActivityForResult(Intent.createChooser(i, "Choose azan audio"), FILE_REQ);
                return true;
            }
        });
        web.loadData(loadingHtml("Starting the azan service…"), "text/html", "utf-8");

        if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 1);
        }
        AzanService.start(this);
        waitForEngine();
        askBatteryOnce();
    }

    private String loadingHtml(String msg) {
        return "<html><body style='font-family:sans-serif;background:#0f6b4f;color:#fff;display:flex;align-items:center;justify-content:center;height:90vh;text-align:center'>"
                + "<div><h2>Azan for IMOU</h2><p>" + msg + "</p></div></body></html>";
    }

    /** Poll the local engine until its page answers, then show it. */
    private void waitForEngine() {
        new Thread(() -> {
            boolean up = false;
            try {
                HttpURLConnection c = (HttpURLConnection) new URL(URL_HOME + "api/state").openConnection();
                c.setConnectTimeout(800);
                c.setReadTimeout(1500);
                up = c.getResponseCode() == 200;
                c.disconnect();
            } catch (Exception ignored) { }
            final boolean ready = up;
            handler.post(() -> {
                if (ready) {
                    waited = 0;
                    web.loadUrl(URL_HOME);
                } else {
                    waited++;
                    String err = AzanService.lastError;
                    if (err != null) {
                        web.loadData(loadingHtml("The azan service stopped: " + err.replace("<", "&lt;")), "text/html", "utf-8");
                        AzanService.lastError = null;
                        AzanService.start(this);
                    } else if (waited == 8) {
                        web.loadData(loadingHtml("First start takes a little longer…"), "text/html", "utf-8");
                    }
                    handler.postDelayed(this::waitForEngine, 1000);
                }
            });
        }).start();
    }

    /** Android may stop background apps to save battery; ask once to allow this one. */
    private void askBatteryOnce() {
        if (Build.VERSION.SDK_INT < 23) return;
        PowerManager pm = (PowerManager) getSystemService(Context.POWER_SERVICE);
        if (pm.isIgnoringBatteryOptimizations(getPackageName())) return;
        SharedPreferences prefs = getSharedPreferences("app", MODE_PRIVATE);
        if (prefs.getBoolean("asked_battery", false)) return;
        prefs.edit().putBoolean("asked_battery", true).apply();
        new AlertDialog.Builder(this)
                .setTitle("Keep the azan running")
                .setMessage("So the azan is never missed, allow this app to run in the background without battery restrictions. Keep the phone plugged in and on the cameras' Wi-Fi.")
                .setPositiveButton("Allow", (d, w) -> {
                    try {
                        startActivity(new Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:" + getPackageName())));
                    } catch (Exception e) {
                        startActivity(new Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS));
                    }
                })
                .setNegativeButton("Later", null)
                .show();
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        if (requestCode == FILE_REQ && fileCallback != null) {
            Uri[] res = (resultCode == RESULT_OK && data != null && data.getData() != null) ? new Uri[]{data.getData()} : null;
            fileCallback.onReceiveValue(res);
            fileCallback = null;
        }
        super.onActivityResult(requestCode, resultCode, data);
    }

    @Override
    public void onBackPressed() {
        // keep the service running; just leave the screen
        moveTaskToBack(true);
    }
}
