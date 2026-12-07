package cn.bioradar.mobile;

import android.util.Base64;
import android.webkit.JavascriptInterface;
import android.webkit.WebView;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.util.Locale;
import java.util.Set;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

final class MobileApi {
    private static final Set<String> LOCAL_HOSTS = Set.of("localhost", "127.0.0.1", "10.0.2.2");
    private static final Set<String> IMAGE_TYPES = Set.of("image/png", "image/jpeg", "image/svg+xml");
    private static final int MAX_RESPONSE_BYTES = 8 * 1024 * 1024;
    private final WebView webView;
    private final ExecutorService executor = Executors.newFixedThreadPool(3);
    private volatile boolean closed;

    MobileApi(WebView webView) {
        this.webView = webView;
    }

    @JavascriptInterface
    public synchronized void request(String id, String base, String route, String method, String body, String token) {
        if (!closed) executor.execute(() -> execute(id, base, route, method, body, token));
    }

    private void execute(String id, String base, String route, String method, String body, String token) {
        HttpURLConnection connection = null;
        try {
            URI origin = URI.create(base);
            URI path = URI.create(route);
            validate(origin, path, method);
            connection = (HttpURLConnection) origin.resolve(path).toURL().openConnection();
            connection.setInstanceFollowRedirects(false);
            connection.setRequestMethod(method);
            connection.setConnectTimeout(10_000);
            connection.setReadTimeout(60_000);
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
                payload = readResponse(stream);
            }
            JSONObject reply = new JSONObject().put("status", status);
            if (IMAGE_TYPES.contains(mime)) {
                reply.put("image", "data:" + mime + ";base64," + Base64.encodeToString(payload, Base64.NO_WRAP));
            } else {
                reply.put("body", new String(payload, StandardCharsets.UTF_8));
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
            if (connection != null) connection.disconnect();
        }
    }

    private static void validate(URI origin, URI route, String method) {
        boolean https = "https".equals(origin.getScheme());
        boolean localHttp = "http".equals(origin.getScheme()) && LOCAL_HOSTS.contains(origin.getHost());
        if ((!https && !localHttp) || origin.getHost() == null || origin.getUserInfo() != null
            || origin.getRawQuery() != null || origin.getRawFragment() != null
            || !(origin.getPath().isEmpty() || "/".equals(origin.getPath()))
            || route.isAbsolute() || route.getRawAuthority() != null || route.getRawFragment() != null
            || route.getPath() == null || !route.getPath().startsWith("/api/v1/mobile/")
            || !route.normalize().equals(route) || route.getPath().contains("..")
            || !("GET".equals(method) || "POST".equals(method))) {
            throw new IllegalArgumentException("Invalid API URL");
        }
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
        executor.shutdownNow();
    }
}
