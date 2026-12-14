package com.djbellanger.jasper;

import android.content.Context;
import android.Manifest;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.os.SystemClock;

import org.json.JSONObject;

import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;

/** "Hey Jasper" settings, today's wake count, and the flags the listener checks
 *  (panel open, JASPER talking). Spec: docs/DESIGN.md, "Wake word". */
final class Wake {
    private Wake() {}


    // Set by the panel and by text-to-speech, read by the listener thread
    static volatile boolean held;            // the panel is open and needs the mic
    static volatile long quietUntil;         // JASPER is talking (or just finished): ignore what's heard


    static SharedPreferences prefs(Context c) {
        return c.getSharedPreferences("jasper", Context.MODE_PRIVATE);
    }

    /** off, always or charging */
    static String mode(Context c) {
        return prefs(c).getString("wake_mode", "off");
    }

    static void setMode(Context c, String m) {
        prefs(c).edit().putString("wake_mode", m).apply();
    }

    /** low, normal or high. High wakes more easily. */
    static String sensitivity(Context c) {
        return prefs(c).getString("wake_sens", "normal");
    }

    static void setSensitivity(Context c, String s) {
        prefs(c).edit().putString("wake_sens", s).apply();
    }

    /** Keyword spotter {boost score, threshold}. A higher score and a lower threshold wake more easily. */
    static float[] spotter(Context c) {
        switch (sensitivity(c)) {
            case "low": return new float[]{1.0f, 0.3f};
            case "high": return new float[]{2.5f, 0.1f};
            default: return new float[]{1.5f, 0.2f};
        }
    }

    // ----- JASPER's own voice

    static void talking() {
        quietUntil = SystemClock.elapsedRealtime() + 60_000;   // cleared when it finishes; 60 s at most
    }

    static void doneTalking() {
        quietUntil = SystemClock.elapsedRealtime() + 1000;
    }

    // ----- today's count, kept on the phone

    private static String today() {
        return new SimpleDateFormat("yyyy-MM-dd", Locale.ROOT).format(new Date());
    }

    private static void bump(Context c, String key) {
        SharedPreferences p = prefs(c);
        String d = today();
        SharedPreferences.Editor e = p.edit();
        if (!d.equals(p.getString("wake_day", ""))) {
            e.putString("wake_day", d).putInt("wake_count", 0).putInt("wake_empty", 0);
            e.putInt(key, 1);
        } else {
            e.putInt(key, p.getInt(key, 0) + 1);
        }
        e.apply();
    }

    static void countWake(Context c) { bump(c, "wake_count"); }

    static void countEmpty(Context c) { bump(c, "wake_empty"); }

    static int[] todayCounts(Context c) {
        SharedPreferences p = prefs(c);
        if (!today().equals(p.getString("wake_day", ""))) return new int[]{0, 0};
        return new int[]{p.getInt("wake_count", 0), p.getInt("wake_empty", 0)};
    }

    // ----- the keyword model ships inside the app (assets/kws), so there's nothing to download

    static boolean modelReady(Context c) {
        return true;
    }

    /** For the Phone assistant screen. */
    static String state(Context c) {
        try {
            int[] t = todayCounts(c);
            return new JSONObject()
                    .put("mode", mode(c)).put("sens", sensitivity(c))
                    .put("ready", true).put("progress", -1).put("error", "").put("level", WakeService.level)
                    .put("running", WakeService.running).put("status", WakeService.status)
                    .put("woke", t[0]).put("empty", t[1])
                    .put("mic", c.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED)
                    .put("voiceService", VoiceService.ready())
                    .put("heard", WakeService.lastHeard).toString();
        } catch (Exception e) {
            return "{}";
        }
    }
}
