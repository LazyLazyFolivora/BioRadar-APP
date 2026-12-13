package cn.bioradar.mobile;

import android.text.Html;
import android.util.Base64;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.UnsupportedEncodingException;
import java.net.CookieManager;
import java.net.CookiePolicy;
import java.net.HttpURLConnection;
import java.net.URI;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;

final class CampusSso {
    static final class LoginError extends IOException {
        LoginError(String message) { super(message); }
    }
    private static final String ID = "id.cpu.edu.cn";
    private static final String PORTAL = "i.cpu.edu.cn";
    private static final String SERVICE = "http://" + PORTAL + "/";
    private static final URI LOGIN = URI.create("https://" + ID + "/sso/login?service=" + encode(SERVICE));
    private static final String CAPTCHA_PATH = "https://" + ID + "/sso/authImg?refresh=1&authCodeKey=authCodeKeySSO&now=";
    private static final Pattern FORM = Pattern.compile("<form\\b([^>]*)>(.*?)</form\\s*>", Pattern.CASE_INSENSITIVE | Pattern.DOTALL);
    private static final Pattern INPUT = Pattern.compile("<input\\b([^>]*)>", Pattern.CASE_INSENSITIVE);
    private static final Pattern ATTRIBUTE = Pattern.compile("([\\w:-]+)\\s*=\\s*(?:\"([^\"]*)\"|'([^']*)'|([^\\s>]+))");
    private static final Pattern COOKIE_JWT = Pattern.compile("[A-Za-z0-9_-]+\\.[A-Za-z0-9_-]+\\.[A-Za-z0-9_-]+");
    private static final Set<String> HIDDEN = Set.of("lt", "execution", "_eventId", "useVCode",
        "isUseVCode", "sessionVcode", "errorCount", "geolocation");
    private final CookieManager cookies = new CookieManager(null, CookiePolicy.ACCEPT_ORIGINAL_SERVER);
    private Map<String, String> pendingForm;
    private boolean captchaRequired;

    private record Page(int status, URI uri, String body) {}

    boolean prepare() throws IOException {
        Page start = request(LOGIN, null);
        if (start.status() != 200 || !ID.equals(start.uri().getHost())) throw changed();
        var forms = FORM.matcher(start.body());
        Map<String, String> fields = new LinkedHashMap<>();
        while (forms.find()) {
            var attributes = attributes(forms.group(1));
            if (!"loginForm".equals(attributes.get("id"))) continue;
            URI action = start.uri().resolve(attributes.getOrDefault("action", ""));
            if (!loginEndpoint(action)) throw changed();
            var inputs = INPUT.matcher(forms.group(2));
            while (inputs.find()) {
                var input = attributes(inputs.group(1));
                String name = input.getOrDefault("name", "");
                if ("vCode".equalsIgnoreCase(name) && !"hidden".equalsIgnoreCase(input.get("type"))) {
                    captchaRequired = true;
                }
                if ("hidden".equalsIgnoreCase(input.get("type")) && HIDDEN.contains(name)) {
                    fields.put(name, input.getOrDefault("value", ""));
                }
            }
            if (!fields.keySet().containsAll(Set.of("lt", "execution", "_eventId"))
                    || fields.get("lt").isBlank() || fields.get("execution").isBlank()) throw changed();
            pendingForm = fields;
            return captchaRequired;
        }
        throw changed();
    }

    String captchaImage() throws IOException {
        if (!captchaRequired || pendingForm == null) throw changed();
        URI uri = URI.create(CAPTCHA_PATH + System.currentTimeMillis());
        HttpURLConnection connection = (HttpURLConnection) uri.toURL().openConnection();
        try {
            connection.setInstanceFollowRedirects(false);
            connection.setConnectTimeout(9000);
            connection.setReadTimeout(9000);
            connection.setRequestProperty("Referer", LOGIN.toString());
            attachCookies(uri, connection);
            int status = connection.getResponseCode();
            cookies.put(uri, connection.getHeaderFields());
            String type = connection.getContentType();
            String mime = type == null ? "" : type.split(";", 2)[0];
            if (status != 200 || !Set.of("image/png", "image/jpeg", "image/gif").contains(mime)) throw changed();
            try (var body = connection.getInputStream()) {
                return "data:" + mime + ";base64," + Base64.encodeToString(readBytes(body, 128_000), Base64.NO_WRAP);
            }
        } finally {
            connection.disconnect();
        }
    }

    String login(String username, String password, String captcha) throws IOException {
        if (username == null || !username.matches("[A-Za-z0-9._-]{1,64}") || password == null
                || password.isEmpty() || password.length() > 256) {
            throw new LoginError("请输入有效的学工号和密码");
        }
        if (pendingForm == null) throw changed();
        Map<String, String> fields = pendingForm;
        pendingForm = null;
        if (captchaRequired) {
            if (captcha == null || !captcha.matches("[A-Za-z0-9]{1,16}")) throw new LoginError("请输入学校验证码");
            fields.put("vCode", captcha);
        }
        fields.put("username", encodePassword(username));
        fields.put("password", encodePassword(password));
        fields.put("service", SERVICE);
        String form = fields.entrySet().stream().map(e -> encode(e.getKey()) + "=" + encode(e.getValue()))
            .collect(java.util.stream.Collectors.joining("&"));
        Page result = request(LOGIN, form.getBytes(StandardCharsets.UTF_8));
        if (result.status() == 200 && PORTAL.equals(result.uri().getHost())) {
            for (var cookie : cookies.getCookieStore().get(URI.create("https://" + PORTAL + "/"))) {
                if ("_sop_session_".equals(cookie.getName()) && PORTAL.equalsIgnoreCase(
                    cookie.getDomain() == null ? "" : cookie.getDomain().replaceFirst("^\\.", ""))
                    && !cookie.hasExpired() && cookie.getValue().length() <= 16384
                    && COOKIE_JWT.matcher(cookie.getValue()).matches()) {
                    return cookie.getValue();
                }
            }
        }
        throw new LoginError("学校尚未确认登录。请核对账号密码，或在学校认证页面完成二次验证");
    }

    private Page request(URI uri, byte[] form) throws IOException {
        for (int i = 0; i < 8; i++) {
            if (!schoolHttps(uri) || (form != null && !loginEndpoint(uri))) throw changed();
            HttpURLConnection connection = (HttpURLConnection) uri.toURL().openConnection();
            try {
                connection.setInstanceFollowRedirects(false);
                connection.setConnectTimeout(9000);
                connection.setReadTimeout(9000);
                connection.setRequestProperty("Accept", "text/html,application/json");
                connection.setRequestProperty("Accept-Language", "zh-CN");
                attachCookies(uri, connection);
                if (form != null) {
                    connection.setRequestMethod("POST");
                    connection.setDoOutput(true);
                    connection.setRequestProperty("Content-Type", "application/x-www-form-urlencoded");
                    connection.setRequestProperty("Origin", "https://" + ID);
                    connection.setRequestProperty("Referer", LOGIN.toString());
                    try (var output = connection.getOutputStream()) { output.write(form); }
                }
                int status = connection.getResponseCode();
                cookies.put(uri, connection.getHeaderFields());
                if (status == 301 || status == 302 || status == 303 || status == 307 || status == 308) {
                    String location = connection.getHeaderField("Location");
                    if (location == null || (form != null && (status == 307 || status == 308))) throw changed();
                    URI next = uri.resolve(location);
                    // CAS registers the legacy HTTP service URL, but send its ticket only over HTTPS.
                    if ("http".equals(next.getScheme()) && PORTAL.equals(next.getHost())
                            && next.getPort() == -1 && next.getRawUserInfo() == null) {
                        next = URI.create("https:" + next.toString().substring(5));
                    }
                    uri = next;
                    form = null;
                    continue;
                }
                try (var stream = status < 400 ? connection.getInputStream() : connection.getErrorStream()) {
                    return new Page(status, uri, read(stream, 1_000_000));
                }
            } finally {
                connection.disconnect();
            }
        }
        throw changed();
    }

    static String read(InputStream stream, int limit) throws IOException {
        return new String(readBytes(stream, limit), StandardCharsets.UTF_8);
    }

    private static byte[] readBytes(InputStream stream, int limit) throws IOException {
        if (stream == null) return new byte[0];
        var output = new ByteArrayOutputStream();
        byte[] buffer = new byte[4096];
        for (int size; (size = stream.read(buffer)) != -1;) {
            if (output.size() + size > limit) throw new IOException("服务响应超出预期大小");
            output.write(buffer, 0, size);
        }
        return output.toByteArray();
    }

    private void attachCookies(URI uri, HttpURLConnection connection) throws IOException {
        for (var header : cookies.get(uri, Map.of()).entrySet()) {
            connection.setRequestProperty(header.getKey(), String.join("; ", header.getValue()));
        }
    }

    private static boolean schoolHttps(URI url) {
        return "https".equals(url.getScheme()) && (ID.equals(url.getHost()) || PORTAL.equals(url.getHost()))
            && url.getRawUserInfo() == null && url.getPort() == -1 && url.getRawFragment() == null;
    }

    private static boolean loginEndpoint(URI url) {
        return schoolHttps(url) && ID.equals(url.getHost()) && "/sso/login".equals(url.getPath());
    }

    private static Map<String, String> attributes(String html) {
        var values = new HashMap<String, String>();
        var matcher = ATTRIBUTE.matcher(html);
        while (matcher.find()) {
            String value = matcher.group(2) != null ? matcher.group(2)
                : matcher.group(3) != null ? matcher.group(3) : matcher.group(4);
            values.put(matcher.group(1).toLowerCase(Locale.ROOT),
                value.contains("&") ? Html.fromHtml(value, Html.FROM_HTML_MODE_LEGACY).toString() : value);
        }
        return values;
    }

    private static String encodePassword(String value) {
        var bytes = new ByteArrayOutputStream();
        // Match the campus page's helper, which processes UTF-16 units separately.
        for (char unit : value.replace("\r\n", "\n").toCharArray()) {
            if (unit < 128) bytes.write(unit);
            else if (unit < 2048) {
                bytes.write((unit >> 6) | 192);
                bytes.write((unit & 63) | 128);
            } else {
                bytes.write((unit >> 12) | 224);
                bytes.write(((unit >> 6) & 63) | 128);
                bytes.write((unit & 63) | 128);
            }
        }
        return Base64.encodeToString(Base64.encode(bytes.toByteArray(), Base64.NO_WRAP), Base64.NO_WRAP);
    }

    private static String encode(String value) {
        try {
            return URLEncoder.encode(value, StandardCharsets.UTF_8.name());
        } catch (UnsupportedEncodingException impossible) {
            throw new AssertionError(impossible);
        }
    }

    private static LoginError changed() { return new LoginError("学校登录流程暂不可用，请稍后重试"); }
}
