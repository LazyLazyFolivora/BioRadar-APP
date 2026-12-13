package cn.bioradar.mobile;

import android.Manifest;
import android.app.Activity;
import android.app.AlarmManager;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import java.time.LocalDate;
import java.time.ZoneId;

public final class CalendarAlerts extends BroadcastReceiver {
    private static final String CHANNEL = "calendar_due";
    private static final int FLAGS = PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT;

    private static SharedPreferences records(Context context) {
        return context.getSharedPreferences(CHANNEL, Context.MODE_PRIVATE);
    }

    private static PendingIntent alarm(Context context, String id) {
        Intent intent = new Intent(context, CalendarAlerts.class).setData(Uri.fromParts("event", id, null));
        return PendingIntent.getBroadcast(context, 0, intent, FLAGS);
    }

    private static void schedule(Context context, String id, long due) {
        AlarmManager manager = context.getSystemService(AlarmManager.class);
        if (due > System.currentTimeMillis()) {
            records(context).edit().putLong(id, due).apply();
            manager.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, due, alarm(context, id));
        } else {
            records(context).edit().remove(id).apply();
            manager.cancel(alarm(context, id));
        }
    }

    static void update(Activity activity, String id, String date, boolean enabled) {
        if (id == null || !id.matches("schedule:[0-9a-f]{64}")) return;
        long due = 0;
        if (enabled) {
            try {
                due = LocalDate.parse(date).atTime(9, 0).atZone(ZoneId.of("Asia/Shanghai")).toInstant().toEpochMilli();
            } catch (java.time.DateTimeException | ArithmeticException ex) { return; }
            if (due > System.currentTimeMillis() && Build.VERSION.SDK_INT >= 33 &&
                    activity.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
                activity.requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 711);
            }
        }
        schedule(activity, id, due);
    }

    static void clear(Context context) {
        for (String id : records(context).getAll().keySet()) schedule(context, id, 0);
        context.getSystemService(NotificationManager.class).cancel(712);
    }

    @Override
    public void onReceive(Context context, Intent intent) {
        SharedPreferences prefs = records(context);
        if (Intent.ACTION_BOOT_COMPLETED.equals(intent.getAction())) {
            for (String id : prefs.getAll().keySet()) schedule(context, id, prefs.getLong(id, 0));
            return;
        }
        if (intent.getData() == null) return;
        String id = intent.getData().getSchemeSpecificPart();
        if (!prefs.contains(id)) return;
        prefs.edit().remove(id).apply();
        if (Build.VERSION.SDK_INT >= 33 &&
                context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) return;
        NotificationManager manager = context.getSystemService(NotificationManager.class);
        manager.createNotificationChannel(new NotificationChannel(CHANNEL, "日历提醒", NotificationManager.IMPORTANCE_DEFAULT));
        Intent launch = new Intent(context, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        manager.notify(712, new Notification.Builder(context, CHANNEL).setSmallIcon(R.drawable.ic_radar)
            .setContentTitle("今日关注节点").setContentText("你关注的日历节点已到期，打开药研雷达查看。")
            .setAutoCancel(true).setOnlyAlertOnce(true)
            .setContentIntent(PendingIntent.getActivity(context, 0, launch, FLAGS)).build());
    }
}
