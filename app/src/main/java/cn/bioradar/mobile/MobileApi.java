package cn.bioradar.mobile;

import android.util.Base64;
import android.content.ContentValues;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.provider.CalendarContract;
import android.widget.Toast;
import java.time.LocalDate;
import java.time.ZoneOffset;
import java.time.DateTimeException;
import android.provider.MediaStore;
import android.webkit.JavascriptInterface;
import android.webkit.WebResourceResponse;
import android.webkit.WebView;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.FilterInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.regex.Pattern;

final class MobileApi {
    private static final Set<String> IMAGE_TYPES = Set.of("image/png", "image/jpeg", "image/svg+xml", "image/webp", "image/gif");
    private static final int MAX_RESPONSE_BYTES = 8 * 1024 * 1024;
    private static final Pattern MEDIA_ROUTE = Pattern.compile("/api/v1/mobile/media/(?:[a-f0-9]{64}|m-[0-9]{1,18})");
    private static final Pattern PDF_REQUEST_ID = Pattern.compile("[a-z0-9-]{8,64}");
    private static final int MAX_PDF_HTML_CHARS = 16 * 1024 * 1024;
    private final WebView webView;
    private final AppUpdater updater;
    private final ReportPdfExporter pdfExporter;
    private final CampusDevice campus;
    private final String apiOrigin;
    private final ExecutorService executor = Executors.newFixedThreadPool(3);
    private final Map<String, PendingRequest> requests = new ConcurrentHashMap<>();
    private final Map<String, PdfDraft> pdfDrafts = new ConcurrentHashMap<>();
    private volatile boolean closed;
    private volatile MediaSession mediaSession;

    private record MediaSession(URI origin, String token, String key, Set<HttpURLConnection> connections) {}
    private static final class PendingRequest { volatile HttpURLConnection connection; }
    private static final class PdfDraft {
        final String title;
        final StringBuilder html = new StringBuilder();
        PdfDraft(String title) { this.title = title; }
    }

    MobileApi(WebView webView, AppUpdater updater) {
        this.webView = webView;
        this.updater = updater;
        this.pdfExporter = new ReportPdfExporter((android.app.Activity) webView.getContext(), webView);
        this.campus = new CampusDevice(webView.getContext());
        this.apiOrigin = webView.getContext().getString(R.string.api_origin);
    }

    @JavascriptInterface
    public void setCalendarAlert(String id, String date, boolean enabled) {
        webView.post(() -> {
            if (!closed) CalendarAlerts.update((android.app.Activity) webView.getContext(), id, date, enabled);
        });
    }

    @JavascriptInterface
    public void clearCalendarAlerts() {
        CalendarAlerts.clear(webView.getContext());
    }

    private void launchPanel(Intent intent, String unavailable) {
        webView.post(() -> {
            if (closed) return;
            try {
                webView.getContext().startActivity(intent);
            } catch (ActivityNotFoundException | SecurityException error) {
                Toast.makeText(webView.getContext(), unavailable, Toast.LENGTH_SHORT).show();
            }
        });
    }

    @JavascriptInterface
    public void shareSummary(String text) {
        if (text == null || text.isEmpty() || text.length() > 16000) return;
        Intent send = new Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, text);
        launchPanel(Intent.createChooser(send, "分享资讯"), "未找到可分享的应用");
    }

    @JavascriptInterface
    public void beginPdfDocument(String id, String title) {
        if (closed || id == null || !PDF_REQUEST_ID.matcher(id).matches()
            || title == null || title.trim().isEmpty() || title.length() > 200) return;
        pdfDrafts.put(id, new PdfDraft(title.trim()));
    }

    @JavascriptInterface
    public void appendPdfDocument(String id, String chunk) {
        if (closed || id == null || chunk == null) return;
        PdfDraft draft = pdfDrafts.get(id);
        if (draft == null) return;
        boolean overflow = false;
        synchronized (draft) {
            if (draft.html.length() + chunk.length() > MAX_PDF_HTML_CHARS) overflow = true;
            else draft.html.append(chunk);
        }
        if (overflow && pdfDrafts.remove(id, draft)) {
            pdfExporter.reject(id, "报告图表较多，暂时无法生成 PDF，请稍后重试。");
        }
    }

    @JavascriptInterface
    public void finishPdfDocument(String id) {
        if (closed || id == null) return;
        PdfDraft draft = pdfDrafts.remove(id);
        if (draft == null) return;
        String html;
        synchronized (draft) {
            html = draft.html.toString();
        }
        pdfExporter.export(id, draft.title, html);
    }

    @JavascriptInterface
    public void cancelPdfDocument(String id) {
        if (id != null) pdfDrafts.remove(id);
    }

    @JavascriptInterface
    public void addCalendarEvent(String title, String isoDate) {
        if (title == null || title.isEmpty() || title.length() > 1000 || isoDate == null) return;
        try {
            LocalDate date = LocalDate.parse(isoDate);
            Intent intent = new Intent(Intent.ACTION_INSERT, CalendarContract.Events.CONTENT_URI)
                .putExtra(CalendarContract.Events.TITLE, title)
                .putExtra(CalendarContract.EXTRA_EVENT_ALL_DAY, true)
                .putExtra(CalendarContract.EXTRA_EVENT_BEGIN_TIME, date.atStartOfDay(ZoneOffset.UTC).toInstant().toEpochMilli())
                .putExtra(CalendarContract.EXTRA_EVENT_END_TIME, date.plusDays(1).atStartOfDay(ZoneOffset.UTC).toInstant().toEpochMilli());
            launchPanel(intent, "未找到可用的日历应用");
        } catch (DateTimeException | ArithmeticException ignored) {
            // Invalid dates must never create an event on a different day.
        }
    }

    @JavascriptInterface
    public String versionName() { return updater.versionName(); }

    @JavascriptInterface
    public String campusOrigin() { return campus.origin(); }

    @JavascriptInterface
    public String apiOrigin() { return apiOrigin; }

    @JavascriptInterface
    public void campusLogin(String id, String username, String password, String captcha) {
        executeCampus(id, () -> campus.login(username, password, captcha));
    }

    @JavascriptInterface
    public void campusRestore(String id) { executeCampus(id, campus::restore); }

    @JavascriptInterface
    public void clearSavedSession() { campus.forget(); }

    @JavascriptInterface
    public void campusLogout(String id) { executeCampus(id, campus::logout); }

    private synchronized void executeCampus(String id, java.util.concurrent.Callable<JSONObject> action) {
        if (closed) return;
        executor.execute(() -> {
            try {
                deliver(id, action.call());
            } catch (Exception error) {
                String hint = error instanceof CampusSso.LoginError
                    ? error.getMessage() : "校园登录暂不可用，请检查网络后重试";
                try {
                    deliver(id, new JSONObject().put("status", 0).put("error", hint));
                } catch (org.json.JSONException impossible) {
                    throw new IllegalStateException(impossible);
                }
            }
        });
    }

    @JavascriptInterface
    public void checkForUpdate(String base, boolean manual) {
        if (!closed && isConfiguredOrigin(base)) webView.post(() -> updater.check(base, manual));
    }

    private boolean isConfiguredOrigin(String base) {
        return apiOrigin.equals(base) || (!campus.origin().isEmpty() && campus.origin().equals(base));
    }

    @JavascriptInterface
    public synchronized void request(String id, String base, String route, String method, String body, String token) {
        if (closed) return;
        PendingRequest pending = new PendingRequest();
        if (requests.putIfAbsent(id, pending) == null) {
            executor.execute(() -> execute(id, base, route, method, body, token, pending));
        }
    }

    @JavascriptInterface
    public void cancelRequest(String id) {
        PendingRequest pending = requests.remove(id);
        if (pending != null && pending.connection != null) pending.connection.disconnect();
    }

    @JavascriptInterface
    public synchronized String setMediaSession(String base, String token) {
        MediaSession previous = mediaSession;
        mediaSession = null;
        if (previous != null) previous.connections().forEach(HttpURLConnection::disconnect);
        if (closed || !isConfiguredOrigin(base) || token == null || token.isEmpty()) return "";
        try {
            URI origin = URI.create(base);
            validate(origin, URI.create("/api/v1/mobile/media/"), "GET");
            String key = UUID.randomUUID().toString();
            mediaSession = new MediaSession(origin, token, key, ConcurrentHashMap.newKeySet());
            return key;
        } catch (IllegalArgumentException ignored) {
            // Invalid origins cannot serve linked images.
            return "";
        }
    }

    WebResourceResponse linkedImage(String route, String query) {
        MediaSession session = mediaSession;
        if (closed || session == null || !("session=" + session.key()).equals(query)
            || !MEDIA_ROUTE.matcher(route).matches()) return null;
        HttpURLConnection connection = null;
        boolean streaming = false;
        try {
            connection = (HttpURLConnection) session.origin().resolve(route).toURL().openConnection();
            synchronized (this) {
                if (closed || session != mediaSession) return null;
                session.connections().add(connection);
            }
            connection.setInstanceFollowRedirects(false);
            connection.setConnectTimeout(10_000);
            connection.setReadTimeout(30_000);
            connection.setRequestProperty("Authorization", "Bearer " + session.token());
            connection.setRequestProperty("X-Client-Version", "bioradar-mobile/1.0");
            if (connection.getResponseCode() != HttpURLConnection.HTTP_OK) return null;
            if (closed || session != mediaSession) return null;
            String type = connection.getContentType();
            String mime = type == null ? "" : type.split(";", 2)[0].toLowerCase(Locale.ROOT);
            if (!IMAGE_TYPES.contains(mime) || mime.equals("image/svg+xml")
                || connection.getContentLengthLong() > MAX_RESPONSE_BYTES) return null;
            HttpURLConnection upstream = connection;
            InputStream stream = new FilterInputStream(connection.getInputStream()) {
                private int total;

                private void count(int bytes) throws IOException {
                    if (bytes > 0 && (total += bytes) > MAX_RESPONSE_BYTES) throw new IOException("Image too large");
                }

                private void ensureSession() throws IOException {
                    if (closed || session != mediaSession) throw new IOException("Image session ended");
                }

                @Override
                public int read() throws IOException {
                    ensureSession();
                    int value = super.read();
                    ensureSession();
                    if (value >= 0) count(1);
                    return value;
                }

                @Override
                public int read(byte[] buffer, int offset, int length) throws IOException {
                    ensureSession();
                    int size = super.read(buffer, offset, length);
                    ensureSession();
                    count(size);
                    return size;
                }

                @Override
                public void close() throws IOException {
                    try {
                        super.close();
                    } finally {
                        session.connections().remove(upstream);
                        upstream.disconnect();
                    }
                }
            };
            WebResourceResponse response = new WebResourceResponse(mime, null, 200, "OK", Map.of(
                "Cache-Control", "no-store", "X-Content-Type-Options", "nosniff"), stream);
            streaming = true;
            return response;
        } catch (IOException ignored) {
            return null;
        } finally {
            if (!streaming && connection != null) {
                session.connections().remove(connection);
                connection.disconnect();
            }
        }
    }

    private void execute(String id, String base, String route, String method, String body, String token,
                         PendingRequest pending) {
        HttpURLConnection connection = null;
        try {
            if (!isConfiguredOrigin(base)) throw new IllegalArgumentException("Invalid API origin");
            URI origin = URI.create(base);
            URI path = URI.create(route);
            validate(origin, path, method);
            connection = (HttpURLConnection) origin.resolve(path).toURL().openConnection();
            pending.connection = connection;
            if (closed || requests.get(id) != pending) return;
            connection.setInstanceFollowRedirects(false);
            connection.setRequestMethod(method);
            connection.setConnectTimeout(10_000);
            boolean askStream = path.getPath().equals("/api/v1/mobile/ask");
            if (askStream) connection.setRequestProperty("Accept", "text/event-stream");
            connection.setReadTimeout(askStream ? 165_000 : 60_000);
            connection.setRequestProperty("X-Client-Version", "bioradar-mobile/1.0");
            if (!token.isEmpty()) connection.setRequestProperty("Authorization", "Bearer " + token);
            if (method.equals("POST")) {
                connection.setDoOutput(true);
                connection.setRequestProperty("Content-Type", "application/json; charset=utf-8");
                try (var stream = connection.getOutputStream()) {
                    stream.write(body.getBytes(StandardCharsets.UTF_8));
                }
            }
            int status = connection.getResponseCode();
            String contentType = connection.getContentType();
            String mime = contentType == null ? "" : contentType.split(";", 2)[0].toLowerCase(Locale.ROOT);
            byte[] payload;
            try (InputStream stream = status >= 400 ? connection.getErrorStream() : connection.getInputStream()) {
                if (askStream && status == 200 && mime.equals("text/event-stream")) {
                    readAsk(id, stream);
                    return;
                }
                payload = readResponse(stream);
            }
            JSONObject reply = new JSONObject().put("status", status);
            if (status == 200 && route.matches("/api/v1/mobile/reports/[A-Za-z0-9_-]+/export\\?format=(docx|md)")
                && (mime.equals("text/markdown") || mime.equals("application/vnd.openxmlformats-officedocument.wordprocessingml.document"))) {
                String extension = mime.equals("text/markdown") ? "md" : "docx";
                var resolver = webView.getContext().getContentResolver();
                var values = new ContentValues();
                values.put(MediaStore.Downloads.DISPLAY_NAME, "BioRadar-report-" + System.currentTimeMillis() + "." + extension);
                values.put(MediaStore.Downloads.MIME_TYPE, mime);
                values.put(MediaStore.Downloads.IS_PENDING, 1);
                var saved = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values);
                if (saved == null) throw new IOException("Unable to create export");
                try {
                    try (var output = resolver.openOutputStream(saved)) {
                        if (output == null) throw new IOException("Unable to write export");
                        output.write(payload);
                    }
                    values.clear();
                    values.put(MediaStore.Downloads.IS_PENDING, 0);
                    resolver.update(saved, values, null, null);
                } catch (Exception failure) {
                    resolver.delete(saved, null, null);
                    throw failure;
                }
                reply.put("exported", true);
            } else if (IMAGE_TYPES.contains(mime)) {
                reply.put("image", "data:" + mime + ";base64," + Base64.encodeToString(payload, Base64.NO_WRAP));
            } else {
                String responseBody = new String(payload, StandardCharsets.UTF_8);
                if (status == 200 && method.equals("POST") && route.equals("/api/v1/mobile/auth/login")
                        && apiOrigin.equals(base) && requests.get(id) == pending) {
                    campus.rememberLocal(responseBody);
                }
                reply.put("body", responseBody);
            }
            deliver(id, reply);
        } catch (Exception error) {
            try {
                deliver(id, new JSONObject().put("status", 0).put("error",
                    error instanceof IllegalArgumentException ? "接口地址无效" : "连接失败或响应不可用，请重试。"));
            } catch (org.json.JSONException impossible) {
                throw new IllegalStateException(impossible);
            }
        } finally {
            requests.remove(id, pending);
            if (connection != null) connection.disconnect();
        }
    }

    private static void validate(URI origin, URI route, String method) {
        if (!"https".equals(origin.getScheme()) || origin.getHost() == null || origin.getUserInfo() != null
            || origin.getRawQuery() != null || origin.getRawFragment() != null
            || !(origin.getPath().isEmpty() || "/".equals(origin.getPath()))
            || route.isAbsolute() || route.getRawAuthority() != null || route.getRawFragment() != null
            || route.getPath() == null || !route.getPath().startsWith("/api/v1/mobile/")
            || !route.normalize().equals(route) || route.getPath().contains("..")
            || !("GET".equals(method) || "POST".equals(method))) {
            throw new IllegalArgumentException("Invalid API URL");
        }
    }

    private void readAsk(String id, InputStream stream) throws Exception {
        java.io.BufferedReader reader = new java.io.BufferedReader(
                new java.io.InputStreamReader(stream, StandardCharsets.UTF_8));
        int size = 0;
        String line;
        while ((line = reader.readLine()) != null) {
            size += line.length() + 1;
            if (size > MAX_RESPONSE_BYTES) throw new IOException("Response too large");
            if (!line.startsWith("data:")) continue;
            JSONObject item = new JSONObject(line.substring(5));
            String kind = item.getString("kind");
            if (kind.equals("result") || kind.equals("error")) {
                JSONObject body = kind.equals("result") ? item.getJSONObject("body")
                        : new JSONObject().put("message",item.optString("message")).put("status","error");
                deliver(id, new JSONObject().put("status",item.optInt("status",200)).put("body",body.toString()));
                return;
            }
            deliver(id, new JSONObject().put("partial",item));
        }
        throw new IOException("Incomplete answer");
    }

    private static byte[] readResponse(InputStream stream) throws IOException {
        if (stream == null) return new byte[0];
        var result = new ByteArrayOutputStream();
        byte[] buffer = new byte[8192];
        for (int count; (count = stream.read(buffer)) != -1;) {
            if (result.size() + count > MAX_RESPONSE_BYTES) throw new IOException("Response too large");
            result.write(buffer, 0, count);
        }
        return result.toByteArray();
    }

    private void deliver(String id, JSONObject reply) {
        webView.post(() -> {
            if (!closed) webView.evaluateJavascript(
                "window.bioNativeReply(" + JSONObject.quote(id) + "," + reply + ")", null);
        });
    }

    synchronized void close() {
        closed = true;
        pdfDrafts.clear();
        pdfExporter.close();
        setMediaSession("", "");
        for (String id : requests.keySet()) cancelRequest(id);
        executor.shutdownNow();
    }
}
