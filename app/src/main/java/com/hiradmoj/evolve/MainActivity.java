package com.hiradmoj.evolve;

import android.Manifest;
import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Rect;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.view.Display;
import android.view.DisplayCutout;
import android.view.View;
import android.view.Window;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.WindowManager;
import android.webkit.JavascriptInterface;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import androidx.webkit.WebViewAssetLoader;
import java.util.Locale;

/** Shows the bundled app (assets/index.html) in an edge-to-edge WebView. Works offline. */
public class MainActivity extends Activity {
    private static final int PICK_FILE = 1;
    private static final int ASK_NOTIFY = 2;
    private static final String HOST = "appassets.androidplatform.net";
    private static final int BACKGROUND = 0xFF0C0A1F;

    /** True while the app is on screen. Alarms stay quiet then. */
    static volatile boolean visible;

    private WebView web;
    private FrameLayout root;
    private ValueCallback<Uri[]> fileCallback;
    private int insetTop;
    private int insetBottom;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        setUpWindow();
        Notify.ensureChannels(this);

        // Test builds only: lets the automated device test read the page. Release builds are not debuggable.
        if ((getApplicationInfo().flags & ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
            WebView.setWebContentsDebuggingEnabled(true);
        }
        web = new WebView(this);
        web.setBackgroundColor(BACKGROUND);
        web.setOverScrollMode(View.OVER_SCROLL_NEVER);
        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(false);
        // Keep the layout as designed even if the phone uses a very large system font.
        settings.setTextZoom(100);

        final WebViewAssetLoader loader = new WebViewAssetLoader.Builder()
                .addPathHandler("/assets/", new WebViewAssetLoader.AssetsPathHandler(this))
                .build();
        web.setWebViewClient(new WebViewClient() {
            @Override
            public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                return loader.shouldInterceptRequest(request.getUrl());
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                if (HOST.equals(request.getUrl().getHost())) return false;
                try {
                    startActivity(new Intent(Intent.ACTION_VIEW, request.getUrl()));
                } catch (ActivityNotFoundException ignored) {
                }
                return true;
            }

            @Override
            public void onPageFinished(WebView view, String url) {
                pushInsets();
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback, FileChooserParams params) {
                if (fileCallback != null) fileCallback.onReceiveValue(null);
                fileCallback = callback;
                try {
                    startActivityForResult(params.createIntent(), PICK_FILE);
                } catch (ActivityNotFoundException e) {
                    fileCallback = null;
                    return false;
                }
                return true;
            }
        });

        web.addJavascriptInterface(new Phone(), "EvolveNative");

        root = new FrameLayout(this);
        root.setBackgroundColor(BACKGROUND);
        root.addView(web, new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));
        setContentView(root);
        watchInsets();
        hideSystemBars();
        web.loadUrl("https://" + HOST + "/assets/index.html");
    }

    /** Draw behind the bars and the camera cutout, and ask for the highest refresh rate. */
    @SuppressWarnings("deprecation")
    private void setUpWindow() {
        Window window = getWindow();
        window.setStatusBarColor(Color.TRANSPARENT);
        window.setNavigationBarColor(Color.TRANSPARENT);
        WindowManager.LayoutParams params = window.getAttributes();
        if (Build.VERSION.SDK_INT >= 28) {
            params.layoutInDisplayCutoutMode =
                    WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
        }
        Display display = getWindowManager().getDefaultDisplay();
        Display.Mode current = display.getMode();
        Display.Mode best = current;
        for (Display.Mode mode : display.getSupportedModes()) {
            if (mode.getPhysicalWidth() == current.getPhysicalWidth()
                    && mode.getPhysicalHeight() == current.getPhysicalHeight()
                    && mode.getRefreshRate() > best.getRefreshRate()) {
                best = mode;
            }
        }
        params.preferredDisplayModeId = best.getModeId();
        params.preferredRefreshRate = best.getRefreshRate();
        window.setAttributes(params);
    }

    @SuppressWarnings("deprecation")
    private void hideSystemBars() {
        if (Build.VERSION.SDK_INT >= 30) {
            getWindow().setDecorFitsSystemWindows(false);
            WindowInsetsController controller = getWindow().getInsetsController();
            if (controller != null) {
                controller.setSystemBarsBehavior(
                        WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
                controller.hide(WindowInsets.Type.systemBars());
            }
        } else {
            getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_LAYOUT_STABLE
                    | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION
                    | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                    | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                    | View.SYSTEM_UI_FLAG_FULLSCREEN
                    | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY);
        }
    }

    /** Fullscreen windows do not resize for the keyboard on their own, so do it here. */
    @SuppressWarnings("deprecation")
    private void watchInsets() {
        if (Build.VERSION.SDK_INT >= 30) {
            root.setOnApplyWindowInsetsListener((view, insets) -> {
                int keyboard = insets.getInsets(WindowInsets.Type.ime()).bottom;
                android.graphics.Insets cutout = insets.getInsets(WindowInsets.Type.displayCutout());
                view.setPadding(0, 0, 0, keyboard);
                insetTop = cutout.top;
                insetBottom = keyboard > 0 ? 0 : cutout.bottom;
                pushInsets();
                return insets;
            });
            return;
        }
        root.getViewTreeObserver().addOnGlobalLayoutListener(() -> {
            Rect visible = new Rect();
            root.getWindowVisibleDisplayFrame(visible);
            int full = root.getRootView().getHeight();
            int covered = full - visible.bottom;
            int keyboard = covered > full * 0.15f ? covered : 0;
            if (keyboard != root.getPaddingBottom()) root.setPadding(0, 0, 0, keyboard);
            if (Build.VERSION.SDK_INT >= 28 && root.getRootWindowInsets() != null) {
                DisplayCutout cutout = root.getRootWindowInsets().getDisplayCutout();
                int top = cutout == null ? 0 : cutout.getSafeInsetTop();
                if (top != insetTop) {
                    insetTop = top;
                    pushInsets();
                }
            }
        });
    }

    /** Tells the page how much room the camera cutout takes. */
    private void pushInsets() {
        if (web == null) return;
        float density = getResources().getDisplayMetrics().density;
        web.evaluateJavascript(String.format(Locale.US,
                // The first insets can arrive before the page exists.
                "(function(d){if(d){d.style.setProperty('--sat','%.1fpx');"
                        + "d.style.setProperty('--sab','%.1fpx');}})(document.documentElement)",
                insetTop / density, insetBottom / density), null);
    }

    @Override
    public void onWindowFocusChanged(boolean hasFocus) {
        super.onWindowFocusChanged(hasFocus);
        if (hasFocus) hideSystemBars();
    }

    @Override
    protected void onActivityResult(int request, int result, Intent data) {
        if (request == PICK_FILE && fileCallback != null) {
            fileCallback.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(result, data));
            fileCallback = null;
        }
    }

    /** Back closes a sheet or returns to Home before leaving the app. */
    @Override
    public void onBackPressed() {
        web.evaluateJavascript("back()", value -> {
            if (!"\"stay\"".equals(value)) moveTaskToBack(true);
        });
    }

    @Override
    protected void onStart() {
        super.onStart();
        visible = true;
    }

    @Override
    protected void onStop() {
        visible = false;
        super.onStop();
    }

    @Override
    protected void onPause() {
        // Nothing needs to run for a page nobody is looking at.
        web.onPause();
        web.pauseTimers();
        super.onPause();
    }

    @Override
    protected void onResume() {
        super.onResume();
        setUpWindow();
        web.resumeTimers();
        web.onResume();
    }

    @Override
    public void onRequestPermissionsResult(int code, String[] permissions, int[] results) {
        if (code != ASK_NOTIFY) return;
        final boolean ok = Notify.enabled(this);
        web.post(() -> web.evaluateJavascript("window.onNotifyPerm&&onNotifyPerm(" + ok + ")", null));
    }

    /** What the page may ask the phone to do. */
    private final class Phone {
        @JavascriptInterface
        public boolean canNotify() {
            return Notify.enabled(MainActivity.this);
        }

        @JavascriptInterface
        public void askNotify() {
            runOnUiThread(() -> {
                if (Build.VERSION.SDK_INT >= 33
                        && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
                    requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, ASK_NOTIFY);
                } else {
                    onRequestPermissionsResult(ASK_NOTIFY, new String[0], new int[0]);
                }
            });
        }

        @JavascriptInterface
        public void alarm(double at, String title, String text, String icon) {
            Scheduler.mission(MainActivity.this, (long) at, title, text, icon);
        }

        @JavascriptInterface
        public void cancelAlarm() {
            Scheduler.cancelMission(MainActivity.this);
        }

        @JavascriptInterface
        public void reminders(String json) {
            Scheduler.reminders(MainActivity.this, json);
        }
    }
}
