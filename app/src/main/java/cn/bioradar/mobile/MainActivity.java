package cn.bioradar.mobile;

import android.app.Activity;
import android.annotation.SuppressLint;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.view.View;
import android.view.WindowInsets;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.window.OnBackInvokedCallback;
import android.window.OnBackInvokedDispatcher;

import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.util.Map;

public final class MainActivity extends Activity {
    private android.webkit.ValueCallback<Uri[]> avatarCallback;
    private static final int PICK_AVATAR = 710;
    private static final String ASSET_HOST = "appassets.androidplatform.net";
    private static final String START_URL = "https://" + ASSET_HOST + "/index.html";
    private static final Map<String, String> ASSETS = Map.ofEntries(
        Map.entry("/index.html", "text/html"),
        Map.entry("/bioradar-logo.svg", "image/svg+xml"),
        Map.entry("/bioradar-radar.webp", "image/webp"),
        Map.entry("/home-situation-1.webp", "image/webp"),
        Map.entry("/home-situation-2.webp", "image/webp"),
        Map.entry("/home-situation-3.webp", "image/webp"),
        Map.entry("/home-situation-4.webp", "image/webp"),
        Map.entry("/login-art.webp", "image/webp"),
        Map.entry("/topic-0.webp", "image/webp"),
        Map.entry("/topic-1.webp", "image/webp"),
        Map.entry("/topic-2.webp", "image/webp"),
        Map.entry("/topic-3.webp", "image/webp"),
        Map.entry("/topic-4.webp", "image/webp"),
        Map.entry("/profile-lake.png", "image/png"),
        Map.entry("/styles.css", "text/css"),
        Map.entry("/choice.css", "text/css"),
        Map.entry("/choice.js", "application/javascript"),
        Map.entry("/app.js", "application/javascript"),
        Map.entry("/api.js", "application/javascript"),
        Map.entry("/content.js", "application/javascript"),
        Map.entry("/library.js", "application/javascript"),
        Map.entry("/brief.js", "application/javascript"),
        Map.entry("/pdf.js", "application/javascript"),
        Map.entry("/ask.css", "text/css"),
        Map.entry("/vendor/markdown-it.min.js", "application/javascript"),
        Map.entry("/ask-markdown.js", "application/javascript"),
        Map.entry("/brief.css", "text/css"),
        Map.entry("/reader-flow.js", "application/javascript"),
        Map.entry("/faculty.js", "application/javascript"),
        Map.entry("/faculty.css", "text/css"),
        Map.entry("/fixtures.json", "application/json"),
        Map.entry("/political-lexicon.txt", "text/plain"),
        Map.entry("/dashboard.html", "text/html"),
        Map.entry("/dashboard/dashboard.css", "text/css"),
        Map.entry("/dashboard/landscape.svg", "image/svg+xml"),
        Map.entry("/dashboard/dashboard.js", "application/javascript"),
        Map.entry("/dashboard/d3.min.js", "application/javascript"),
        Map.entry("/dashboard/china.json", "application/json")
    );

    private WebView webView;
    private MobileApi bridge;
    private AppUpdater updater;
    private OnBackInvokedCallback systemBack;

    @Override
    @SuppressLint("SetJavaScriptEnabled") // LocalClient only serves packaged assets; external pages open in the browser.
    public void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        var window = getWindow();
        window.setStatusBarColor(Color.TRANSPARENT);
        window.setNavigationBarColor(Color.TRANSPARENT);
        window.getDecorView().setSystemUiVisibility(
            View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR | View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR);

        FrameLayout root = new FrameLayout(this);
        int header = Color.rgb(248, 249, 252);
        root.setBackground(new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM,
            new int[] { header, header, Color.WHITE, Color.WHITE }));
        webView = new WebView(this);
        webView.setBackgroundColor(Color.rgb(245, 247, 250));
        root.addView(webView, new FrameLayout.LayoutParams(-1, -1));
        root.setOnApplyWindowInsetsListener((view, insets) -> {
            var safe = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout());
            var keyboard = insets.getInsets(WindowInsets.Type.ime());
            view.setPadding(safe.left, safe.top, safe.right, Math.max(safe.bottom, keyboard.bottom));
            return WindowInsets.CONSUMED;
        });
        window.setDecorFitsSystemWindows(false);
        setContentView(root);

        WebSettings settings = webView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setSupportMultipleWindows(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        updater = new AppUpdater(this);
        bridge = new MobileApi(webView, updater);
        webView.addJavascriptInterface(bridge, "AndroidMobile");
        webView.setWebViewClient(new LocalClient());
        webView.setWebChromeClient(new android.webkit.WebChromeClient() {
            @Override
            public boolean onShowFileChooser(WebView view, android.webkit.ValueCallback<Uri[]> callback,
                                             FileChooserParams params) {
                if (avatarCallback != null || !START_URL.equals(view.getUrl())) return false;
                avatarCallback = callback;
                try {
                    startActivityForResult(new Intent(Intent.ACTION_OPEN_DOCUMENT)
                        .addCategory(Intent.CATEGORY_OPENABLE).setType("image/*"), PICK_AVATAR);
                } catch (ActivityNotFoundException error) {
                    avatarCallback = null;
                    callback.onReceiveValue(null);
                }
                return true;
            }
        });
        if (Build.VERSION.SDK_INT >= 33) {
            systemBack = this::navigateBack;
            getOnBackInvokedDispatcher().registerOnBackInvokedCallback(
                OnBackInvokedDispatcher.PRIORITY_DEFAULT, systemBack);
        }
        if ((getApplicationInfo().flags & android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
            WebView.setWebContentsDebuggingEnabled(true);
        }
        webView.loadUrl(START_URL);
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent result) {
        super.onActivityResult(requestCode, resultCode, result);
        if (requestCode != PICK_AVATAR || avatarCallback == null) return;
        Uri uri = resultCode == RESULT_OK && result != null ? result.getData() : null;
        avatarCallback.onReceiveValue(uri != null && "content".equals(uri.getScheme())
            && !getPackageName().equals(uri.getAuthority()) ? new Uri[]{uri} : null);
        avatarCallback = null;
    }

    private final class LocalClient extends WebViewClient {
        @Override
        public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
            Uri uri = request.getUrl();
            String path = uri.getPath();
            if (isLocal(uri) && !request.isForMainFrame() && "GET".equals(request.getMethod())
                && path != null && path.startsWith("/api/v1/mobile/media/")) {
                WebResourceResponse image = bridge.linkedImage(path, uri.getEncodedQuery());
                if (image != null) return image;
            }
            if (isLocal(uri) && path != null && ASSETS.containsKey(path)) {
                try {
                    return new WebResourceResponse(ASSETS.get(path), "UTF-8", getAssets().open(path.substring(1)));
                } catch (IOException ignored) {
                    // Return a local 404 for a missing packaged file.
                }
            }
            return new WebResourceResponse("text/plain", "UTF-8", 404, "Not Found", Map.of(),
                new ByteArrayInputStream(new byte[0]));
        }

        @Override
        public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
            Uri uri = request.getUrl();
            if (isLocal(uri)) return false;
            if (request.isForMainFrame() && request.hasGesture()
                && ("https".equals(uri.getScheme()) || "http".equals(uri.getScheme()))) {
                try {
                    startActivity(new Intent(Intent.ACTION_VIEW, uri));
                } catch (ActivityNotFoundException ignored) {
                    // A device without a browser keeps the evidence sheet open.
                }
            }
            return true;
        }
    }

    private static boolean isLocal(Uri uri) {
        return "https".equals(uri.getScheme()) && ASSET_HOST.equals(uri.getHost());
    }

    @Override
    public void onBackPressed() {
        navigateBack();
    }

    private void navigateBack() {
        webView.evaluateJavascript("Boolean(window.bioBack && window.bioBack())", result -> {
            if (!"true".equals(result) && !isFinishing()) finish();
        });
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (updater != null) updater.onResume();
        if (webView != null) webView.evaluateJavascript(
            "window.checkAppUpdate && window.checkAppUpdate(false); window.bioResumeCampus && window.bioResumeCampus()", null);
    }

    @Override
    protected void onDestroy() {
        if (Build.VERSION.SDK_INT >= 33 && systemBack != null) {
            getOnBackInvokedDispatcher().unregisterOnBackInvokedCallback(systemBack);
        }
        updater.close();
        bridge.close();
        if (avatarCallback != null) avatarCallback.onReceiveValue(null);
        avatarCallback = null;
        webView.removeJavascriptInterface("AndroidMobile");
        webView.destroy();
        super.onDestroy();
    }
}
