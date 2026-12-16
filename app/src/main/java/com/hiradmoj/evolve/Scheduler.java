package com.hiradmoj.evolve;

import android.app.AlarmManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import org.json.JSONArray;
import org.json.JSONObject;

/** Plans the mission alarm and the few reminders with the system alarm service. */
final class Scheduler {
    private static final int MAX = 6;

    private Scheduler() {
    }

    private static AlarmManager am(Context c) {
        return c.getSystemService(AlarmManager.class);
    }

    private static PendingIntent missionIntent(Context c, Intent extras, int flags) {
        Intent i = new Intent(c, AlarmReceiver.class).putExtra(AlarmReceiver.KIND, "mission");
        if (extras != null) i.putExtras(extras);
        return PendingIntent.getBroadcast(c, 4001, i, PendingIntent.FLAG_IMMUTABLE | flags);
    }

    private static PendingIntent remindIntent(Context c, int n, int flags) {
        Intent i = new Intent(c, AlarmReceiver.class).putExtra(AlarmReceiver.KIND, "remind").putExtra("n", n);
        i.setAction("evolve.remind." + n);
        return PendingIntent.getBroadcast(c, 4100 + n, i, PendingIntent.FLAG_IMMUTABLE | flags);
    }

    /** The alarm of a running mission. It also wakes the phone from sleep. */
    static void mission(Context c, long at, String title, String text, String icon) {
        Intent extra = new Intent().putExtra("title", title).putExtra("text", text).putExtra("icon", icon);
        PendingIntent fire = missionIntent(c, extra, PendingIntent.FLAG_UPDATE_CURRENT);
        am(c).setAlarmClock(new AlarmManager.AlarmClockInfo(at, Notify.openApp(c)), fire);
    }

    static void cancelMission(Context c) {
        PendingIntent p = missionIntent(c, null, PendingIntent.FLAG_NO_CREATE);
        if (p != null) {
            am(c).cancel(p);
            p.cancel();
        }
    }

    /** Replaces all planned reminders with the given list. */
    static void reminders(Context c, String json) {
        SharedPreferences prefs = c.getSharedPreferences("evolve", Context.MODE_PRIVATE);
        cancelReminders(c);
        JSONArray keep = new JSONArray();
        try {
            JSONArray in = new JSONArray(json);
            for (int k = 0; k < in.length() && keep.length() < MAX; k++) {
                JSONObject o = in.getJSONObject(k);
                if (o.optLong("at") > System.currentTimeMillis()) keep.put(o);
            }
        } catch (Exception ignored) {
        }
        prefs.edit().putString("rem", keep.toString()).apply();
        restore(c);
    }

    /** Sets the alarms for everything saved that is still in the future. */
    static void restore(Context c) {
        SharedPreferences prefs = c.getSharedPreferences("evolve", Context.MODE_PRIVATE);
        try {
            JSONArray a = new JSONArray(prefs.getString("rem", "[]"));
            for (int n = 0; n < a.length() && n < MAX; n++) {
                JSONObject o = a.getJSONObject(n);
                if (o.optBoolean("sent") || o.optLong("at") <= System.currentTimeMillis()) continue;
                am(c).setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, o.getLong("at"),
                        remindIntent(c, n, PendingIntent.FLAG_UPDATE_CURRENT));
            }
        } catch (Exception ignored) {
        }
    }

    static void cancelReminders(Context c) {
        for (int n = 0; n < MAX; n++) {
            PendingIntent p = remindIntent(c, n, PendingIntent.FLAG_NO_CREATE);
            if (p != null) {
                am(c).cancel(p);
                p.cancel();
            }
        }
        c.getSharedPreferences("evolve", Context.MODE_PRIVATE).edit().remove("rem").apply();
    }
}
