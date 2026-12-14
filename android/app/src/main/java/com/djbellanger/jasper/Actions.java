package com.djbellanger.jasper;

import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.provider.AlarmClock;

import org.json.JSONObject;

/** What the phone does with an answer, beyond showing and saying it. */
final class Actions {
    private Actions() {}

    interface Starter {
        void start(Intent i);
    }

    /** Runs the phone side of an answer. Returns a short note for the screen, or "". */
    static String run(JSONObject r, Starter s) {
        if (r == null || !r.optBoolean("ok")) return "";
        JSONObject d = r.optJSONObject("data");
        if ("start_timer".equals(r.optString("action")) && d != null) {
            int min = d.optInt("minutes", 0);
            if (min <= 0) return "";
            Intent i = new Intent(AlarmClock.ACTION_SET_TIMER)
                    .putExtra(AlarmClock.EXTRA_LENGTH, min * 60)
                    .putExtra(AlarmClock.EXTRA_MESSAGE, "JASPER timer")
                    .putExtra(AlarmClock.EXTRA_SKIP_UI, true)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            try {
                s.start(i);
                return "Timer is in your clock app.";
            } catch (ActivityNotFoundException | SecurityException e) {
                return "Couldn't reach the clock app.";
            }
        }
        if (d != null && d.has("file")) return "File: " + d.optString("file");
        return "";
    }
}
