package cn.bioradar.mobile;

import android.app.Activity;
import android.content.Intent;
import android.graphics.Color;
import android.os.CancellationSignal;
import android.os.Handler;
import android.os.Looper;
import android.os.ParcelFileDescriptor;
import android.print.PageRange;
import android.print.PrintAttributes;
import android.print.PrintDocumentAdapter;
import android.print.PrintDocumentInfo;
import android.print.BioRadarPrintCallbacks;
import android.view.ViewGroup;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import org.json.JSONObject;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.Locale;
import java.util.UUID;
import java.util.regex.Pattern;

/**
 * Renders a self-contained report through WebView's print adapter, then opens
 * the in-app PDF preview. The app WebView never receives PDF bytes or file URIs.
 */
final class ReportPdfExporter {
    private static final Pattern TOKEN_FILE = Pattern.compile("[a-f0-9]{32}\\.(?:pdf|name)");
    private static final long CACHE_AGE_MS = 24L * 60 * 60 * 1000;

    private final Activity activity;
    private final WebView appWebView;
    private final Handler main = new Handler(Looper.getMainLooper());
    private WebView printView;
    private String activeId;
    private String activeToken;
    private File activeFile;
    private CancellationSignal activeCancel;
    private volatile boolean closed;

    ReportPdfExporter(Activity activity, WebView appWebView) {
        this.activity = activity;
        this.appWebView = appWebView;
    }

    void export(String id, String title, String html) {
        main.post(() -> begin(id, title, html));
    }

    void reject(String id, String message) {
        notifyJs(id, message);
    }

    private void begin(String id, String title, String html) {
        if (closed || activity.isFinishing() || activity.isDestroyed()) return;
        if (printView != null) {
            notifyJs(id, "正在生成另一份 PDF，请稍候。");
            return;
        }
        activeId = id;
        activeToken = null;
        activeFile = null;
        activeCancel = new CancellationSignal();
        WebView view = new WebView(activity);
        printView = view;
        view.setBackgroundColor(Color.WHITE);
        view.setAlpha(0.01f);
        WebSettings settings = view.getSettings();
        settings.setJavaScriptEnabled(false);
        settings.setDomStorageEnabled(false);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setSupportMultipleWindows(false);
        settings.setBlockNetworkLoads(true);
        view.setWebViewClient(new WebViewClient() {
            private boolean started;

            @Override
            public void onPageFinished(WebView webView, String url) {
                if (started || closed || printView != webView) return;
                started = true;
                webView.postDelayed(() -> printDocument(webView, id, title), 180);
            }

            @Override
            public void onReceivedError(WebView webView, WebResourceRequest request, WebResourceError error) {
                if (request.isForMainFrame() && printView == webView) {
                    failAndRelease("PDF 排版失败，请重试。", null);
                }
            }
        });
        ViewGroup content = activity.findViewById(android.R.id.content);
        if (content == null) {
            failAndRelease("PDF 排版环境不可用。", null);
            return;
        }
        content.addView(view, new ViewGroup.LayoutParams(1, 1));
        view.loadDataWithBaseURL("https://appassets.androidplatform.net/", html, "text/html", "utf-8", null);
    }

    private void printDocument(WebView view, String id, String title) {
        if (closed || printView != view || !id.equals(activeId)) return;
        PrintAttributes attributes = new PrintAttributes.Builder()
            .setMediaSize(PrintAttributes.MediaSize.ISO_A4)
            .setResolution(new PrintAttributes.Resolution("bioradar", "BioRadar PDF", 300, 300))
            .setColorMode(PrintAttributes.COLOR_MODE_COLOR)
            .setMinMargins(PrintAttributes.Margins.NO_MARGINS)
            .build();
        CancellationSignal cancel = activeCancel;
        PrintDocumentAdapter adapter;
        try {
            adapter = view.createPrintDocumentAdapter("BioRadar Report");
        } catch (RuntimeException error) {
            failAndRelease("当前系统暂不支持生成 PDF。", null);
            return;
        }
        adapter.onLayout(null, attributes, cancel, BioRadarPrintCallbacks.layout(main,
            new BioRadarPrintCallbacks.Layout() {
            @Override
            public void finished(PrintDocumentInfo info, boolean changed) {
                if (closed || cancel.isCanceled() || printView != view) return;
                File directory = new File(activity.getCacheDir(), "reports");
                if (!directory.isDirectory() && !directory.mkdirs()) {
                    failAndRelease("无法创建 PDF 文件。", null);
                    return;
                }
                String token = UUID.randomUUID().toString().replace("-", "");
                File pdf = new File(directory, token + ".pdf");
                ParcelFileDescriptor output = null;
                try {
                    output = ParcelFileDescriptor.open(pdf,
                        ParcelFileDescriptor.MODE_CREATE
                            | ParcelFileDescriptor.MODE_READ_WRITE
                            | ParcelFileDescriptor.MODE_TRUNCATE);
                    activeToken = token;
                    activeFile = pdf;
                    ParcelFileDescriptor destination = output;
                    adapter.onWrite(new PageRange[] { PageRange.ALL_PAGES }, destination, cancel,
                        BioRadarPrintCallbacks.write(main, new BioRadarPrintCallbacks.Write() {
                            @Override
                            public void finished(PageRange[] pages) {
                                closeQuietly(destination);
                                if (closed || cancel.isCanceled() || printView != view) {
                                    failAndRelease("PDF 生成已取消。", pdf);
                                    return;
                                }
                                complete(id, title, token, pdf);
                            }

                            @Override
                            public void failed(CharSequence error) {
                                closeQuietly(destination);
                                failAndRelease("PDF 写入失败，请重试。", pdf);
                            }

                            @Override
                            public void cancelled() {
                                closeQuietly(destination);
                                failAndRelease("PDF 生成已取消。", pdf);
                            }
                        }));
                } catch (IOException | RuntimeException error) {
                    closeQuietly(output);
                    pdf.delete();
                    failAndRelease("无法创建 PDF 文件。", null);
                }
            }

            @Override
            public void failed(CharSequence error) {
                failAndRelease("PDF 排版失败，请重试。", null);
            }

            @Override
            public void cancelled() {
                failAndRelease("PDF 生成已取消。", null);
            }
        }), null);
    }

    private void complete(String id, String title, String token, File pdf) {
        File label = new File(pdf.getParentFile(), token + ".name");
        try {
            if (!isPdf(pdf)) throw new IOException("Invalid PDF");
            String displayName = displayName(title, token);
            try (FileOutputStream stream = new FileOutputStream(label)) {
                stream.write(displayName.getBytes(StandardCharsets.UTF_8));
            }
        } catch (IOException error) {
            pdf.delete();
            label.delete();
            failAndRelease("生成的 PDF 文件不可用，请重试。", null);
            return;
        }
        cleanupCache(pdf.getParentFile(), token);
        WebView finished = releasePrintView();
        activeFile = null;
        notifyJs(id, null);
        if (!closed && !activity.isFinishing() && !activity.isDestroyed()) {
            Intent preview = new Intent(activity, ReportPdfActivity.class)
                .putExtra(ReportPdfActivity.EXTRA_PATH, pdf.getAbsolutePath())
                .putExtra(ReportPdfActivity.EXTRA_TITLE, title)
                .putExtra(ReportPdfActivity.EXTRA_TOKEN, token);
            try {
                activity.startActivity(preview);
            } catch (RuntimeException error) {
                // The PDF still exists and the page stays usable if the preview cannot open.
            }
        }
        destroyLater(finished);
    }

    private boolean isPdf(File file) throws IOException {
        if (!file.isFile() || file.length() < 200) return false;
        byte[] header = new byte[5];
        try (FileInputStream stream = new FileInputStream(file)) {
            if (stream.read(header) != header.length) return false;
        }
        return "%PDF-".equals(new String(header, StandardCharsets.US_ASCII));
    }

    private static String displayName(String title, String token) {
        String cleaned = title == null ? "" : title.replaceAll("[\\\\/:*?\"<>|\\p{Cntrl}]", " ")
            .replaceAll("\\s+", " ").trim();
        if (cleaned.isEmpty()) cleaned = "专题报告";
        if (cleaned.length() > 48) cleaned = cleaned.substring(0, 48).trim();
        return "药研雷达-" + cleaned + "-" + token.substring(0, 6) + ".pdf";
    }

    private static void cleanupCache(File directory, String keepToken) {
        File[] files = directory.listFiles();
        if (files == null) return;
        long cutoff = System.currentTimeMillis() - CACHE_AGE_MS;
        for (File file : files) {
            String name = file.getName().toLowerCase(Locale.ROOT);
            if (!TOKEN_FILE.matcher(name).matches() || name.startsWith(keepToken)
                || file.lastModified() >= cutoff) continue;
            file.delete();
        }
    }

    private void failAndRelease(String message, File partial) {
        if (partial != null) {
            partial.delete();
            File label = new File(partial.getParentFile(), partial.getName().replace(".pdf", ".name"));
            label.delete();
        }
        if (activeFile != null) activeFile.delete();
        activeFile = null;
        WebView failed = releasePrintView();
        if (activeId != null) notifyJs(activeId, message);
        destroyLater(failed);
    }

    private WebView releasePrintView() {
        WebView view = printView;
        printView = null;
        activeId = null;
        activeToken = null;
        CancellationSignal cancel = activeCancel;
        activeCancel = null;
        if (cancel != null) cancel.cancel();
        return view;
    }

    private void destroyLater(WebView view) {
        if (view == null) return;
        main.post(() -> {
            try {
                if (view.getParent() instanceof ViewGroup parent) parent.removeView(view);
                view.stopLoading();
                view.destroy();
            } catch (RuntimeException ignored) {
                // The activity may already be tearing down.
            }
        });
    }

    private void notifyJs(String id, String error) {
        if (id == null || closed) return;
        try {
            JSONObject event = new JSONObject();
            event.put("status", error == null ? "ready" : "failed");
            if (error != null) event.put("message", error);
            String script = "window.bioPdfEvent&&window.bioPdfEvent("
                + JSONObject.quote(id) + "," + event + ")";
            appWebView.post(() -> {
                if (!closed) appWebView.evaluateJavascript(script, null);
            });
        } catch (Exception ignored) {
            // JSON keys are fixed; a failure here cannot be recovered in the page.
        }
    }

    private static void closeQuietly(ParcelFileDescriptor descriptor) {
        if (descriptor == null) return;
        try {
            descriptor.close();
        } catch (IOException ignored) {
            // Nothing else owns the descriptor.
        }
    }

    void close() {
        Runnable finish = () -> {
            closed = true;
            CancellationSignal cancel = activeCancel;
            if (cancel != null) cancel.cancel();
            if (activeFile != null) {
                activeFile.delete();
                activeFile = null;
            }
            WebView view = releasePrintView();
            destroyLater(view);
        };
        if (Looper.myLooper() == Looper.getMainLooper()) finish.run();
        else main.post(finish);
    }
}
