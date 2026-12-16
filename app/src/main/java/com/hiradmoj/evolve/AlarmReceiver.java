package com.hiradmoj.evolve;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.media.Ringtone;
import android.media.RingtoneManager;
import android.os.Handler;
import android.os.Looper;
import android.os.VibrationEffect;
import android.os.Vibrator;
import org.json.JSONArray;
import org.json.JSONObject;

/** Fires when a mission ends or a reminder is due, also when the app is closed. */
public class AlarmReceiver extends BroadcastReceiver {
    static final String KIND = "kind";
    static final int MISSION_ID = 4001;

    @Override
    public void onReceive(Context c, Intent i) {
        String kind = i.getStringExtra(KIND);
        // Someone looking at the app does not need a notification about it.
        if (MainActivity.visible) return;
        if ("mission".equals(kind)) {
            String title = i.getStringExtra("title");
            String text = i.getStringExtra("text");
            boolean shown = Notify.post(c, MISSION_ID, true, title, text, i.getStringExtra("icon"));
            if (!shown) ring(goAsync(), c);
        } else if ("remind".equals(kind)) {
            int n = i.getIntExtra("n", -1);
            SharedPreferences p = c.getSharedPreferences("evolve", Context.MODE_PRIVATE);
            try {
                JSONArray a = new JSONArray(p.getString("rem", "[]"));
                if (n >= 0 && n < a.length()) {
                    JSONObject o = a.getJSONObject(n);
                    if (!o.optBoolean("sent")) {
                        Notify.post(c, 4100 + n, false, o.optString("title"), o.optString("text"), o.optString("icon"));
                        o.put("sent", true);
                        p.edit().putString("rem", a.toString()).apply();
                    }
                }
            } catch (Exception ignored) {
            }
        }
    }

    /** Notifications are switched off: ring and buzz for a while instead. */
    @SuppressWarnings("deprecation")
    private static void ring(final PendingResult result, Context c) {
        final Ringtone tone = RingtoneManager.getRingtone(c, Notify.alarmSound());
        final Vibrator vib = (Vibrator) c.getSystemService(Context.VIBRATOR_SERVICE);
        if (tone != null) tone.play();
        if (vib != null) {
            if (android.os.Build.VERSION.SDK_INT >= 26) vib.vibrate(VibrationEffect.createWaveform(Notify.BUZZ, 0));
            else vib.vibrate(Notify.BUZZ, 0);
        }
        new Handler(Looper.getMainLooper()).postDelayed(() -> {
            if (tone != null) tone.stop();
            if (vib != null) vib.cancel();
            result.finish();
        }, 20000);
    }
}
