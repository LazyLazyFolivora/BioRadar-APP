package cn.bioradar.mobile;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.content.pm.Signature;
import android.net.Uri;
import android.os.SystemClock;
import android.provider.Settings;
import android.security.NetworkSecurityPolicy;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONObject;

import java.io.File;
import java.io.ByteArrayOutputStream;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.net.HttpURLConnection;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.Arrays;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicBoolean;

/** Native streaming updater: the WebView never receives APK bytes or an install URI. */
final class AppUpdater {
    private static final long MAX_BYTES = 256L * 1024 * 1024;
    private final Activity activity;
    private final ExecutorService executor = Executors.newSingleThreadExecutor();
    private final AtomicBoolean busy = new AtomicBoolean();
    private final AtomicBoolean cancelled = new AtomicBoolean();
    private volatile boolean closed;
    private volatile HttpURLConnection activeConnection;
    private long lastCheck;
    private String lastOrigin = "";
    private AlertDialog dialog;
    private Toast feedback;
    // UI-thread state: a manual tap can subscribe to an automatic check in flight.
    private boolean checking;
    private boolean manualCheck;
    private File pendingInstall;
    private Release pendingRelease;

    AppUpdater(Activity activity) { this.activity = activity; }

    String versionName() {
        try { return installed().versionName; } catch (Exception error) { return "未知"; }
    }

    private PackageInfo installed() throws PackageManager.NameNotFoundException {
        return activity.getPackageManager().getPackageInfo(activity.getPackageName(), PackageManager.GET_SIGNING_CERTIFICATES);
    }

    void check(String base, boolean manual) {
        if (closed) return;
        if (busy.get()) {
            if (manual) {
                if (checking) manualCheck = true;
                toast(checking ? "正在检查更新…" : "正在处理更新，请稍候");
            }
            return;
        }
        long now = SystemClock.elapsedRealtime();
        if (!manual && base.equals(lastOrigin) && now - lastCheck < 300000) return;
        final URI origin;
        try {
            origin = URI.create(base);
            boolean permitted = "https".equals(origin.getScheme()) || ("http".equals(origin.getScheme())
                && origin.getHost() != null && NetworkSecurityPolicy.getInstance().isCleartextTrafficPermitted(origin.getHost()));
            if (!permitted || origin.getHost() == null || origin.getUserInfo() != null || origin.getQuery() != null
                || origin.getFragment() != null || !(origin.getPath().isEmpty() || origin.getPath().equals("/"))) {
                throw new IllegalArgumentException();
            }
        } catch (Exception error) { if (manual) toast("更新服务器地址无效，请检查我的 → 配置"); return; }
        lastCheck = now; lastOrigin = base;
        if (!busy.compareAndSet(false, true)) return;
        checking = true;
        manualCheck = manual;
        if (manual) toast("正在检查更新…");
        executor.execute(() -> {
            try {
                long current = installed().getLongVersionCode();
                HttpURLConnection connection = connect(origin.resolve("/api/v1/mobile/app/update?version_code=" + current));
                byte[] bytes;
                try (var stream = connection.getInputStream()) {
                    var buffer = new ByteArrayOutputStream();
                    byte[] chunk = new byte[4096];
                    for (int count; (count = stream.read(chunk)) != -1;) {
                        if (buffer.size() + count > 65536) throw new IOException("版本信息过大");
                        buffer.write(chunk, 0, count);
                    }
                    bytes = buffer.toByteArray();
                } finally { connection.disconnect(); activeConnection = null; }
                JSONObject result = new JSONObject(new String(bytes, StandardCharsets.UTF_8)).getJSONObject("data");
                if (!result.optBoolean("update_available")) {
                    ui(() -> finishCheck(result.isNull("latest") ? "服务器暂未发布更新版本" : "当前已是最新版本"));
                    return;
                }
                Release release = new Release(result.getJSONObject("latest"));
                if (release.code <= current) { ui(() -> finishCheck("当前已是最新版本")); return; }
                ui(() -> offer(origin, release));
            } catch (Exception error) {
                ui(() -> finishCheck("检查更新失败，请检查网络或服务器版本配置"));
            }
        });
    }

    private void finishCheck(String message) {
        checking = false;
        busy.set(false);
        if (manualCheck) toast(message);
        manualCheck = false;
    }

    private HttpURLConnection connect(URI uri) throws IOException {
        HttpURLConnection connection = (HttpURLConnection) uri.toURL().openConnection();
        activeConnection = connection;
        connection.setInstanceFollowRedirects(false);
        connection.setConnectTimeout(15000);
        connection.setReadTimeout(30000);
        connection.setRequestProperty("Accept-Encoding", "identity");
        try {
            if (connection.getResponseCode() != 200) throw new IOException("服务器返回错误");
            return connection;
        } catch (IOException error) { connection.disconnect(); activeConnection = null; throw error; }
    }

    private void offer(URI origin, Release release) {
        checking = false;
        manualCheck = false;
        clearFeedback();
        dialog = new AlertDialog.Builder(activity).setTitle("发现新版本 " + release.name)
            .setMessage(String.format(java.util.Locale.CHINA, "安装包 %.1f MB\n\n%s", release.size / 1048576.0, release.notes))
            .setNegativeButton("稍后再说", (d, which) -> busy.set(false))
            .setPositiveButton("下载更新", (d, which) -> download(origin, release))
            .setOnCancelListener(d -> busy.set(false)).create();
        dialog.show();
    }

    private void download(URI origin, Release release) {
        cancelled.set(false);
        ProgressBar progress = new ProgressBar(activity, null, android.R.attr.progressBarStyleHorizontal);
        progress.setMax(100);
        TextView label = new TextView(activity); label.setText("正在下载 0%");
        LinearLayout layout = new LinearLayout(activity); layout.setOrientation(LinearLayout.VERTICAL);
        int padding = Math.round(24 * activity.getResources().getDisplayMetrics().density);
        layout.setPadding(padding, padding, padding, padding); layout.addView(label); layout.addView(progress);
        dialog = new AlertDialog.Builder(activity).setTitle("下载更新 " + release.name).setView(layout)
            .setNegativeButton("取消", (d, which) -> cancelDownload())
            .setOnCancelListener(d -> cancelDownload()).create();
        dialog.show();
        final AlertDialog downloadDialog = dialog;
        executor.execute(() -> {
            File directory = new File(activity.getCacheDir(), "updates");
            File target = new File(directory, release.sha + ".apk");
            File partial = new File(directory, release.sha + ".part");
            try {
                if (!directory.isDirectory() && !directory.mkdirs()) throw new IOException("无法创建下载目录");
                File[] stale = directory.listFiles();
                if (stale != null) for (File file : stale) if (!file.equals(target) && !file.equals(partial)
                    && file.getName().matches("[a-f0-9]{64}\\.(apk|part)")) file.delete();
                if (!target.exists()) {
                    HttpURLConnection connection = connect(origin.resolve(release.path));
                    long declared = connection.getContentLengthLong();
                    if (declared != -1 && declared != release.size) { connection.disconnect(); throw new IOException("安装包大小与发布信息不一致"); }
                    try (var input = connection.getInputStream(); var output = new FileOutputStream(partial)) {
                        byte[] buffer = new byte[65536]; long total = 0; int previous = -1;
                        for (int count; (count = input.read(buffer)) != -1;) {
                            if (cancelled.get() || closed) throw new IOException("下载已取消");
                            total += count;
                            if (total > release.size || total > MAX_BYTES) throw new IOException("安装包大小异常");
                            output.write(buffer, 0, count);
                            int percent = (int)(total * 100 / release.size);
                            if (percent != previous) { previous = percent; ui(() -> {progress.setProgress(percent); label.setText("正在下载 " + percent + "%");}); }
                        }
                        if (total != release.size) throw new IOException("安装包下载不完整，请重试");
                        output.getFD().sync();
                    } finally { connection.disconnect(); activeConnection = null; }
                    verify(partial, release);
                    if (!partial.renameTo(target)) throw new IOException("无法保存安装包");
                } else {
                    try { verify(target, release); }
                    catch (Exception error) { target.delete(); throw error; }
                }
                ui(() -> {
                    downloadDialog.dismiss(); busy.set(false);
                    if (!cancelled.get()) install(target, release);
                });
            } catch (Exception error) {
                ui(() -> {
                    downloadDialog.dismiss(); busy.set(false);
                    if (!cancelled.get()) new AlertDialog.Builder(activity).setTitle("更新未完成")
                        .setMessage(error instanceof IOException ? error.getMessage() : "安装包校验失败，请联系管理员重新发布")
                        .setPositiveButton("知道了", null).show();
                });
            } finally { partial.delete(); }
        });
    }

    private void verify(File file, Release release) throws Exception {
        if (file.length() != release.size) throw new IOException("安装包大小校验失败");
        MessageDigest digest = MessageDigest.getInstance("SHA-256");
        try (var input = new FileInputStream(file)) {
            byte[] buffer = new byte[65536];
            for (int count; (count = input.read(buffer)) != -1;) digest.update(buffer, 0, count);
        }
        if (!hex(digest.digest()).equals(release.sha)) throw new IOException("安装包完整性校验失败，请重试");
        PackageInfo info = activity.getPackageManager().getPackageArchiveInfo(file.getPath(), PackageManager.GET_SIGNING_CERTIFICATES);
        if (info == null || !activity.getPackageName().equals(info.packageName)
            || info.getLongVersionCode() != release.code || !release.name.equals(info.versionName)
            || info.getLongVersionCode() <= installed().getLongVersionCode()) throw new IOException("安装包的应用或版本不匹配");
        if (info.signingInfo == null || installed().signingInfo == null
            || !Arrays.equals(signers(info), signers(installed()))) throw new IOException("安装包签名与当前应用不同，请管理员使用同一签名重新构建");
    }

    private static String[] signers(PackageInfo info) throws Exception {
        Signature[] signatures = info.signingInfo.getApkContentsSigners();
        String[] hashes = new String[signatures.length];
        for (int i = 0; i < signatures.length; i++) hashes[i] = hex(MessageDigest.getInstance("SHA-256").digest(signatures[i].toByteArray()));
        Arrays.sort(hashes); return hashes;
    }

    private static String hex(byte[] bytes) {
        StringBuilder result = new StringBuilder(bytes.length*2);
        for (byte value : bytes) result.append(String.format(java.util.Locale.ROOT, "%02x", value & 255));
        return result.toString();
    }

    private void install(File file, Release release) {
        if (!activity.getPackageManager().canRequestPackageInstalls()) {
            new AlertDialog.Builder(activity).setTitle("允许安装更新")
                .setMessage("安装包已校验。请在系统设置中允许药研雷达安装应用，然后返回继续安装。")
                .setNegativeButton("稍后", null).setPositiveButton("去设置", (d, which) -> {
                    pendingInstall = file; pendingRelease = release;
                    try { activity.startActivity(new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                        Uri.parse("package:" + activity.getPackageName()))); }
                    catch (Exception error) { pendingInstall = null; toast("请在系统设置中允许安装未知应用后重试"); }
                }).show();
            return;
        }
        try {
            Uri uri = Uri.parse("content://" + activity.getPackageName() + ".updates/" + file.getName());
            Intent intent = new Intent(Intent.ACTION_VIEW).setDataAndType(uri, "application/vnd.android.package-archive")
                .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            activity.startActivity(intent);
        } catch (Exception error) { toast("无法打开系统安装器，请稍后重试"); }
    }

    void onResume() {
        if (pendingInstall == null) return;
        File file = pendingInstall; Release release = pendingRelease; pendingInstall = null; pendingRelease = null;
        if (activity.getPackageManager().canRequestPackageInstalls()) install(file, release);
        else toast("尚未允许安装更新，可在“我的”中再次检查更新");
    }

    private void cancelDownload() {
        cancelled.set(true);
        HttpURLConnection connection = activeConnection;
        if (connection != null) connection.disconnect();
    }

    private void ui(Runnable action) { activity.runOnUiThread(() -> {if (!closed && !activity.isFinishing()) action.run();}); }
    private void clearFeedback() {
        if (feedback != null) { feedback.cancel(); feedback = null; }
    }

    private void toast(String text) {
        clearFeedback();
        feedback = Toast.makeText(activity, text, Toast.LENGTH_LONG);
        feedback.show();
    }

    void close() {
        closed = true; cancelDownload(); executor.shutdownNow();
        clearFeedback();
        if (dialog != null) dialog.dismiss();
    }

    private static final class Release {
        final long code, size;
        final String name, sha, path, notes;
        Release(JSONObject object) throws Exception {
            code=object.getLong("version_code"); size=object.getLong("size_bytes"); name=object.getString("version_name");
            sha=object.getString("sha256"); path=object.getString("download_path"); notes=object.optString("notes", "体验改进与问题修复");
            if (!"cn.bioradar.mobile".equals(object.getString("package_name")) || !sha.matches("[a-f0-9]{64}")
                || !path.equals("/api/v1/mobile/app/releases/" + sha + ".apk") || size <= 0 || size > MAX_BYTES
                || code <= 0 || code > 2100000000 || name.length() > 80 || notes.length() > 4000) throw new IOException("版本配置无效");
        }
    }
}
