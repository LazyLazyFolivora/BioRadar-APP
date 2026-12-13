package cn.bioradar.mobile;

import android.content.Context;
import android.content.SharedPreferences;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;

import org.json.JSONObject;

import java.io.IOException;
import java.net.HttpURLConnection;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;

import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

final class CampusDevice {
    private static final String ALIAS = "bioradar.campus.device.v1";
    private final SharedPreferences storage;
    private final String origin;
    private final String apiOrigin;
    private CampusSso pendingLogin;
    private String pendingUser;
    private long pendingUntil;

    CampusDevice(Context context) {
        apiOrigin = context.getString(R.string.api_origin);
        origin = context.getString(R.string.campus_auth_origin);
        storage = context.getSharedPreferences("campus-device", Context.MODE_PRIVATE);
    }

    String origin() { return origin; }

    synchronized JSONObject login(String username, String password, String captcha) throws Exception {
        if (origin.isEmpty()) throw new CampusSso.LoginError("此版本尚未配置校园登录的 HTTPS 服务地址");
        CampusSso school = pendingLogin;
        boolean challenge = school != null && username != null && username.equals(pendingUser)
            && android.os.SystemClock.elapsedRealtime() < pendingUntil;
        pendingLogin = null;
        pendingUser = null;
        if (!challenge || captcha == null || captcha.isEmpty()) {
            school = new CampusSso();
            if (school.prepare()) {
                String image = school.captchaImage();
                pendingLogin = school;
                pendingUser = username;
                pendingUntil = android.os.SystemClock.elapsedRealtime() + 120_000;
                return new JSONObject().put("status", 409).put("captcha", image);
            }
        }
        String portalToken = school.login(username, password, captcha);
        return exchange("/auth/school", new JSONObject().put("portal_token", portalToken));
    }

    synchronized void rememberLocal(String body) throws Exception {
        JSONObject envelope = new JSONObject(body);
        JSONObject data = envelope.getJSONObject("data");
        if (!"normal".equals(envelope.optString("status")) || data.getString("token").isEmpty()
                || data.getJSONObject("user").getString("user_id").isEmpty()) {
            throw new IOException("登录信息不完整");
        }
        long ttl = data.getLong("expires_in");
        if (ttl <= 0) throw new IOException("登录会话已过期");
        data.put("expires_at", System.currentTimeMillis() / 1000 + ttl);
        saveSession(new JSONObject().put("local", true).put("origin", apiOrigin).put("data", data));
    }

    synchronized JSONObject restore() throws Exception {
        JSONObject saved = readSession();
        JSONObject data = saved.optJSONObject("data");
        boolean local = saved.optBoolean("local");
        long now = System.currentTimeMillis() / 1000;
        if (data != null && data.optLong("expires_at") > now + (local ? 0 : 60)
                && (!local || apiOrigin.equals(saved.optString("origin")))) {
            data.put("local_session", local);
            JSONObject envelope = new JSONObject().put("status", "normal").put("data", data);
            return new JSONObject().put("status", 200).put("body", envelope.toString());
        }
        String refresh = saved.optString("refresh");
        if (local || origin.isEmpty() || refresh.isEmpty()) {
            if (saved.length() > 0) forget();
            return new JSONObject().put("status", 204);
        }
        JSONObject result = exchange("/auth/refresh", new JSONObject().put("refresh_token", refresh));
        if (result.getInt("status") == 401) forget();
        return result;
    }

    synchronized JSONObject logout() throws Exception {
        pendingLogin = null;
        pendingUser = null;
        String saved = readSession().optString("refresh");
        forget();
        if (origin.isEmpty() || saved.isEmpty()) return new JSONObject().put("status", 204);
        return exchange("/auth/logout", new JSONObject().put("refresh_token", saved));
    }

    private JSONObject exchange(String path, JSONObject payload) throws Exception {
        URI destination = URI.create(origin).resolve("/api/v1/mobile" + path);
        if (!"https".equals(destination.getScheme())) throw new IOException("校园登录需要 HTTPS");
        HttpURLConnection connection = (HttpURLConnection) destination.toURL().openConnection();
        try {
            connection.setInstanceFollowRedirects(false);
            connection.setRequestMethod("POST");
            connection.setConnectTimeout(12_000);
            connection.setReadTimeout(25_000);
            connection.setDoOutput(true);
            connection.setRequestProperty("Content-Type", "application/json; charset=utf-8");
            try (var stream = connection.getOutputStream()) {
                stream.write(payload.toString().getBytes(StandardCharsets.UTF_8));
            }
            int status = connection.getResponseCode();
            if (status != 200) {
                String hint = status == 401 ? "校园登录或设备会话已失效，请重新登录"
                    : status == 503 ? "校园认证暂不可用，请稍后重试" : "校园认证服务连接失败";
                return new JSONObject().put("status", status).put("error", hint);
            }
            JSONObject envelope;
            try (var stream = connection.getInputStream()) {
                envelope = new JSONObject(CampusSso.read(stream, 65536));
            }
            if (!"/auth/logout".equals(path)) {
                JSONObject data = envelope.getJSONObject("data");
                if (!"normal".equals(envelope.optString("status")) || data.optString("token").isEmpty()) {
                    throw new IOException("认证服务未返回有效会话");
                }
                String refresh = data.getString("refresh_token");
                if (!refresh.matches("[A-Za-z0-9_-]{30,100}")) throw new IOException("设备会话格式无效");
                data.remove("refresh_token");
                saveSession(new JSONObject().put("refresh", refresh).put("data", data));
            }
            return new JSONObject().put("status", 200).put("body", envelope.toString());
        } finally {
            connection.disconnect();
        }
    }

    private SecretKey key() throws Exception {
        KeyStore keyStore = KeyStore.getInstance("AndroidKeyStore");
        keyStore.load(null);
        if (keyStore.getKey(ALIAS, null) instanceof SecretKey existing) return existing;
        KeyGenerator generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore");
        generator.init(new KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setKeySize(256).build());
        return generator.generateKey();
    }

    private void saveSession(JSONObject session) throws Exception {
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.ENCRYPT_MODE, key());
        cipher.updateAAD(origin.getBytes(StandardCharsets.UTF_8));
        String iv = Base64.encodeToString(cipher.getIV(), Base64.NO_WRAP);
        String data = Base64.encodeToString(cipher.doFinal(session.toString().getBytes(StandardCharsets.UTF_8)), Base64.NO_WRAP);
        if (!storage.edit().putString("session", iv + "." + data).commit()) {
            throw new IOException("未能保存此设备的登录会话");
        }
    }

    private JSONObject readSession() {
        String[] saved = storage.getString("session", "").split("\\.", 2);
        if (saved.length != 2) return new JSONObject();
        try {
            Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
            cipher.init(Cipher.DECRYPT_MODE, key(), new GCMParameterSpec(128, Base64.decode(saved[0], Base64.NO_WRAP)));
            cipher.updateAAD(origin.getBytes(StandardCharsets.UTF_8));
            String plain = new String(cipher.doFinal(Base64.decode(saved[1], Base64.NO_WRAP)), StandardCharsets.UTF_8);
            // Earlier builds stored only the encrypted campus refresh token.
            if (plain.matches("[A-Za-z0-9_-]{30,100}")) return new JSONObject().put("refresh", plain);
            return new JSONObject(plain);
        } catch (Exception invalidStorage) {
            forget();
            return new JSONObject();
        }
    }

    synchronized void forget() { storage.edit().remove("session").commit(); }
}
