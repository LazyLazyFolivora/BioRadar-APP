package cn.bioradar.mobile;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.Color;
import android.graphics.drawable.GradientDrawable;
import android.graphics.pdf.PdfRenderer;
import android.net.Uri;
import android.os.Bundle;
import android.os.ParcelFileDescriptor;
import android.util.DisplayMetrics;
import android.view.Gravity;
import android.view.View;
import android.view.WindowInsets;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import java.io.File;
import java.io.IOException;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** In-app PDF preview with a system document share action. */
@SuppressLint("SetTextI18n")
public final class ReportPdfActivity extends Activity {
    static final String EXTRA_PATH = "pdf_path";
    static final String EXTRA_TITLE = "pdf_title";
    static final String EXTRA_TOKEN = "pdf_token";
    private static final int MAX_PREVIEW_PAGES = 40;
    private static final int BLUE = Color.rgb(9, 110, 175);
    private static final int INK = Color.rgb(26, 35, 50);
    private static final int MUTED = Color.rgb(82, 100, 119);
    private static final int PAGE_BACKGROUND = Color.rgb(243, 245, 248);

    private final ExecutorService renderer = Executors.newSingleThreadExecutor();
    private final List<Bitmap> previewBitmaps = new ArrayList<>();
    private FrameLayout previewFrame;
    private LinearLayout pages;
    private LinearLayout loading;
    private TextView loadingText;
    private ProgressBar loadingBar;
    private TextView info;
    private Button shareButton;
    private Uri shareUri;
    private String reportTitle = "专题报告";
    private boolean destroyed;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        File pdf;
        String token;
        try {
            String path = getIntent().getStringExtra(EXTRA_PATH);
            if (path == null) throw new IOException("Missing path");
            pdf = new File(path).getCanonicalFile();
            File directory = new File(getCacheDir(), "reports").getCanonicalFile();
            token = getIntent().getStringExtra(EXTRA_TOKEN);
            if (!directory.equals(pdf.getParentFile()) || !pdf.getName().matches("[a-f0-9]{32}\\.pdf")
                || token == null || !pdf.getName().equals(token + ".pdf") || !pdf.isFile()) {
                throw new IOException("Invalid PDF path");
            }
        } catch (IOException error) {
            finish();
            return;
        }
        String requestedTitle = getIntent().getStringExtra(EXTRA_TITLE);
        if (requestedTitle != null && !requestedTitle.trim().isEmpty()) {
            reportTitle = requestedTitle.trim();
        }
        shareUri = new Uri.Builder().scheme("content")
            .authority(getPackageName() + ".reports")
            .appendPath("reports")
            .appendPath(pdf.getName())
            .build();

        var window = getWindow();
        window.setStatusBarColor(Color.TRANSPARENT);
        window.setNavigationBarColor(Color.WHITE);
        window.getDecorView().setSystemUiVisibility(
            View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);
        window.setDecorFitsSystemWindows(false);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(PAGE_BACKGROUND);
        root.setOnApplyWindowInsetsListener((view, insets) -> {
            var safe = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout());
            view.setPadding(safe.left, safe.top, safe.right, safe.bottom);
            return WindowInsets.CONSUMED;
        });
        setContentView(root);
        buildToolbar(root);
        buildContent(root, pdf);
    }

    private void buildToolbar(LinearLayout root) {
        LinearLayout toolbar = new LinearLayout(this);
        toolbar.setOrientation(LinearLayout.HORIZONTAL);
        toolbar.setGravity(Gravity.CENTER_VERTICAL);
        toolbar.setBackgroundColor(Color.rgb(248, 249, 252));
        toolbar.setPadding(dp(4), 0, dp(8), 0);
        toolbar.setMinimumHeight(dp(56));

        TextView back = new TextView(this);
        back.setText("‹");
        back.setTextColor(INK);
        back.setTextSize(30);
        back.setGravity(Gravity.CENTER);
        back.setContentDescription("返回专题");
        back.setOnClickListener(view -> finish());
        toolbar.addView(back, new LinearLayout.LayoutParams(dp(48), dp(48)));

        TextView heading = new TextView(this);
        heading.setText("PDF 预览");
        heading.setTextColor(INK);
        heading.setTextSize(17);
        heading.setGravity(Gravity.CENTER);
        heading.setSingleLine(true);
        toolbar.addView(heading, new LinearLayout.LayoutParams(0, dp(48), 1));

        shareButton = new Button(this);
        shareButton.setText("转发");
        shareButton.setAllCaps(false);
        shareButton.setTextColor(Color.WHITE);
        shareButton.setTextSize(14);
        shareButton.setTypeface(shareButton.getTypeface(), android.graphics.Typeface.BOLD);
        shareButton.setMinWidth(0);
        shareButton.setMinimumWidth(0);
        shareButton.setPadding(dp(12), 0, dp(12), 0);
        shareButton.setStateListAnimator(null);
        GradientDrawable pill = new GradientDrawable();
        pill.setColor(BLUE);
        pill.setCornerRadius(dp(22));
        shareButton.setBackground(pill);
        shareButton.setContentDescription("转发 PDF");
        shareButton.setOnClickListener(view -> sharePdf());
        toolbar.addView(shareButton, new LinearLayout.LayoutParams(dp(68), dp(40)));
        root.addView(toolbar, new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT));

        info = new TextView(this);
        info.setText(reportTitle);
        info.setTextColor(MUTED);
        info.setTextSize(12);
        info.setSingleLine(true);
        info.setEllipsize(android.text.TextUtils.TruncateAt.END);
        info.setPadding(dp(14), 0, dp(14), dp(8));
        info.setBackgroundColor(Color.rgb(248, 249, 252));
        root.addView(info, new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT));
    }

    private void buildContent(LinearLayout root, File pdf) {
        previewFrame = new FrameLayout(this);
        root.addView(previewFrame, new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, 0, 1));

        ScrollView scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        scroll.setClipToPadding(false);
        scroll.setBackgroundColor(PAGE_BACKGROUND);
        pages = new LinearLayout(this);
        pages.setOrientation(LinearLayout.VERTICAL);
        pages.setPadding(dp(12), dp(10), dp(12), dp(18));
        scroll.addView(pages, new ScrollView.LayoutParams(
            ScrollView.LayoutParams.MATCH_PARENT, ScrollView.LayoutParams.WRAP_CONTENT));
        previewFrame.addView(scroll, new FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));

        loading = new LinearLayout(this);
        loading.setOrientation(LinearLayout.VERTICAL);
        loading.setGravity(Gravity.CENTER);
        loading.setPadding(dp(22), dp(18), dp(22), dp(18));
        GradientDrawable card = new GradientDrawable();
        card.setColor(Color.WHITE);
        card.setCornerRadius(dp(16));
        card.setStroke(dp(1), Color.rgb(226, 232, 240));
        loading.setBackground(card);
        loading.setElevation(dp(3));
        loadingBar = new ProgressBar(this);
        loading.addView(loadingBar, new LinearLayout.LayoutParams(dp(34), dp(34)));
        loadingText = new TextView(this);
        loadingText.setText("正在生成 PDF 预览…");
        loadingText.setTextColor(INK);
        loadingText.setTextSize(14);
        loadingText.setGravity(Gravity.CENTER);
        loadingText.setPadding(0, dp(10), 0, 0);
        loading.addView(loadingText);
        FrameLayout.LayoutParams loadingParams = new FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.WRAP_CONTENT, FrameLayout.LayoutParams.WRAP_CONTENT, Gravity.CENTER);
        previewFrame.addView(loading, loadingParams);
        loadPages(pdf);
    }

    private void loadPages(File pdf) {
        DisplayMetrics metrics = getResources().getDisplayMetrics();
        int screenWidth = metrics.widthPixels;
        renderer.execute(() -> {
            List<Bitmap> bitmaps = new ArrayList<>();
            int totalPages = 0;
            try (ParcelFileDescriptor input = ParcelFileDescriptor.open(pdf, ParcelFileDescriptor.MODE_READ_ONLY);
                 PdfRenderer document = new PdfRenderer(input)) {
                totalPages = document.getPageCount();
                int previewCount = Math.min(totalPages, MAX_PREVIEW_PAGES);
                float scale = previewCount <= 8 ? .85f
                    : previewCount <= 16 ? .70f
                    : previewCount <= 30 ? .55f : .45f;
                int bitmapWidth = Math.max(420, Math.min(1200, Math.round(screenWidth * scale)));
                for (int index = 0; index < previewCount; index++) {
                    if (destroyed || Thread.currentThread().isInterrupted()) throw new InterruptedException();
                    PdfRenderer.Page page = document.openPage(index);
                    try {
                        int height = Math.max(1, Math.round((float) bitmapWidth * page.getHeight() / page.getWidth()));
                        Bitmap bitmap = Bitmap.createBitmap(bitmapWidth, height, Bitmap.Config.ARGB_8888);
                        bitmap.eraseColor(Color.WHITE);
                        page.render(bitmap, null, null, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY);
                        bitmaps.add(bitmap);
                    } finally {
                        page.close();
                    }
                }
            } catch (InterruptedException | IOException | RuntimeException error) {
                for (Bitmap bitmap : bitmaps) bitmap.recycle();
                bitmaps.clear();
                int finalTotal = totalPages;
                runOnUiThread(() -> showPreviewError(finalTotal, error));
                return;
            }
            int finalTotal = totalPages;
            runOnUiThread(() -> showPages(bitmaps, finalTotal));
        });
    }

    private void showPages(List<Bitmap> bitmaps, int totalPages) {
        if (destroyed) {
            for (Bitmap bitmap : bitmaps) bitmap.recycle();
            return;
        }
        previewBitmaps.addAll(bitmaps);
        loading.setVisibility(View.GONE);
        if (bitmaps.isEmpty()) {
            showPreviewError(totalPages, new IOException("Empty PDF"));
            return;
        }
        DisplayMetrics metrics = getResources().getDisplayMetrics();
        int pageWidth = Math.max(dp(200), metrics.widthPixels - dp(24));
        for (int index = 0; index < bitmaps.size(); index++) {
            Bitmap bitmap = bitmaps.get(index);
            int height = Math.max(dp(180), Math.round((float) pageWidth * bitmap.getHeight() / bitmap.getWidth()));
            ImageView image = new ImageView(this);
            image.setImageBitmap(bitmap);
            image.setAdjustViewBounds(true);
            image.setScaleType(ImageView.ScaleType.FIT_CENTER);
            image.setBackgroundColor(Color.WHITE);
            image.setElevation(dp(2));
            image.setContentDescription("PDF 第 " + (index + 1) + " 页");
            LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, height);
            params.bottomMargin = dp(10);
            pages.addView(image, params);
        }
        info.setText(reportTitle + " · 共 " + totalPages + " 页"
            + (totalPages > MAX_PREVIEW_PAGES ? "（预览前 " + MAX_PREVIEW_PAGES + " 页）" : ""));
    }

    private void showPreviewError(int totalPages, Throwable error) {
        if (destroyed) return;
        loadingBar.setVisibility(View.GONE);
        loadingText.setText(error instanceof InterruptedException
            ? "PDF 预览已取消。" : "当前无法显示内嵌预览，仍可点击右上角“转发”发送 PDF。");
        if (totalPages > 0) info.setText(reportTitle + " · 共 " + totalPages + " 页");
    }

    private void sharePdf() {
        if (shareUri == null) return;
        Intent send = new Intent(Intent.ACTION_SEND)
            .setType("application/pdf")
            .putExtra(Intent.EXTRA_STREAM, shareUri)
            .putExtra(Intent.EXTRA_SUBJECT, reportTitle)
            .putExtra(Intent.EXTRA_TEXT, reportTitle);
        send.setClipData(ClipData.newUri(getContentResolver(), reportTitle, shareUri));
        send.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        Intent chooser = Intent.createChooser(send, "转发 PDF");
        chooser.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        try {
            startActivity(chooser);
        } catch (ActivityNotFoundException error) {
            Toast.makeText(this, "未找到可用于转发 PDF 的应用", Toast.LENGTH_SHORT).show();
        }
    }

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }

    @Override
    protected void onDestroy() {
        destroyed = true;
        renderer.shutdownNow();
        for (Bitmap bitmap : previewBitmaps) {
            if (!bitmap.isRecycled()) bitmap.recycle();
        }
        previewBitmaps.clear();
        super.onDestroy();
    }
}
