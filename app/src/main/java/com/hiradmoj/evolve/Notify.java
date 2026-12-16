package com.hiradmoj.evolve;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.media.AudioAttributes;
import android.media.AudioManager;
import android.media.RingtoneManager;
import android.net.Uri;
import android.os.Build;
import android.util.Base64;

/** Everything about showing a notification on the phone. */
final class Notify {
    static final String CH_ALARM = "mission_alarm";
    static final String CH_REMIND = "reminders";
    static final long[] BUZZ = {0, 500, 300, 500, 300, 800};

    private Notify() {
    }

    static void ensureChannels(Context c) {
        if (Build.VERSION.SDK_INT < 26) return;
        NotificationManager nm = c.getSystemService(NotificationManager.class);
        NotificationChannel alarm = new NotificationChannel(CH_ALARM, "Mission alarm", NotificationManager.IMPORTANCE_HIGH);
        alarm.setDescription("Rings when the time of a mission is over");
        alarm.setSound(alarmSound(), new AudioAttributes.Builder()
                .setUsage(AudioAttributes.USAGE_ALARM)
                .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build());
        alarm.enableVibration(true);
        alarm.setVibrationPattern(BUZZ);
        nm.createNotificationChannel(alarm);
        NotificationChannel remind = new NotificationChannel(CH_REMIND, "Reminders", NotificationManager.IMPORTANCE_DEFAULT);
        remind.setDescription("A few messages from your characters");
        nm.createNotificationChannel(remind);
    }

    static Uri alarmSound() {
        Uri u = RingtoneManager.getDefaultUri(RingtoneManager.TYPE_ALARM);
        return u != null ? u : RingtoneManager.getDefaultUri(RingtoneManager.TYPE_NOTIFICATION);
    }

    static boolean enabled(Context c) {
        return c.getSystemService(NotificationManager.class).areNotificationsEnabled();
    }

    static PendingIntent openApp(Context c) {
        Intent i = new Intent(c, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        return PendingIntent.getActivity(c, 0, i, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
    }

    static Bitmap icon(String b64) {
        if (b64 == null || b64.isEmpty()) return null;
        try {
            byte[] raw = Base64.decode(b64, Base64.DEFAULT);
            return BitmapFactory.decodeByteArray(raw, 0, raw.length);
        } catch (RuntimeException e) {
            return null;
        }
    }

    /** Shows one notification. Returns false when the phone does not allow it. */
    @SuppressWarnings("deprecation")
    static boolean post(Context c, int id, boolean alarm, String title, String text, String iconB64) {
        if (!enabled(c)) return false;
        ensureChannels(c);
        Notification.Builder b = Build.VERSION.SDK_INT >= 26
                ? new Notification.Builder(c, alarm ? CH_ALARM : CH_REMIND)
                : new Notification.Builder(c);
        b.setSmallIcon(R.drawable.ic_stat)
                .setContentTitle(title)
                .setContentText(text)
                .setStyle(new Notification.BigTextStyle().bigText(text))
                .setContentIntent(openApp(c))
                .setAutoCancel(true)
                .setColor(0xFF7A5CFF);
        Bitmap big = icon(iconB64);
        if (big != null) b.setLargeIcon(big);
        if (alarm) {
            b.setCategory(Notification.CATEGORY_ALARM);
            if (Build.VERSION.SDK_INT >= 26) {
                b.setTimeoutAfter(60000);
            } else {
                b.setPriority(Notification.PRIORITY_MAX).setSound(alarmSound(), AudioManager.STREAM_ALARM)
                        .setVibrate(BUZZ);
            }
        } else {
            b.setCategory(Notification.CATEGORY_RECOMMENDATION);
        }
        Notification n = b.build();
        if (alarm) n.flags |= Notification.FLAG_INSISTENT;
        c.getSystemService(NotificationManager.class).notify(id, n);
        return true;
    }
}
