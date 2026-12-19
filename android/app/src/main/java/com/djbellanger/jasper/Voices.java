package com.djbellanger.jasper;

import android.content.Context;
import android.content.SharedPreferences;
import android.speech.tts.TextToSpeech;
import android.speech.tts.UtteranceProgressListener;

import org.json.JSONArray;
import org.json.JSONObject;

import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;
import java.util.Map;
import java.util.WeakHashMap;

/** JASPER's voices on the phone: the same ten Piper voices as on the Pi (see Piper), numbered 1 to 10. "Hey
 *  Jasper, use voice 9" picks one; 0 means the phone's own text-to-speech voice. Picking a voice turns Speak
 *  replies on.
 *
 *  The same voice everywhere: a pick of 1 to 10 is written to the notes folder, settings/jasper-voice.json, which
 *  syncs like the notes do, and every Pi and phone follows it. A pick made on a Pi reaches the phone the same
 *  way. Voice 0 and Speak replies stay this phone's own. Until a voice has downloaded, the phone's own voice
 *  speaks for it. Spec: docs/DESIGN.md, "Voices". */
final class Voices {
    static final int MAX = Piper.COUNT;
    static final String SHARED = "jasper-voice.json";       // in the notes folder's settings/
    private static final Map<TextToSpeech, UtteranceProgressListener> listeners = new WeakHashMap<>();
    private static volatile long lastSync;

    private Voices() { }

    static SharedPreferences prefs(Context c) {
        return c.getSharedPreferences("jasper", Context.MODE_PRIVATE);
    }

    /** Call when a TextToSpeech is ready. */
    static void ready(TextToSpeech t) { }

    static void gone(TextToSpeech t) {
        synchronized (listeners) { listeners.remove(t); }
    }

    /** Sets t's progress listener; JASPER's Piper voices report to the same one. */
    static void listen(TextToSpeech t, UtteranceProgressListener l) {
        synchronized (listeners) { listeners.put(t, l); }
        t.setOnUtteranceProgressListener(l);
    }

    /** Stops talking, in either voice. */
    static void stop(TextToSpeech t) {
        Piper.stop();
        if (t != null) t.stop();
    }

    static int current(Context c) {
        int n = prefs(c).getInt("voice_num", 0);
        return n >= 0 && n <= MAX ? n : 0;
    }

    /** Follows the shared pick in the notes folder, in the background (at most every few seconds). Call when
     *  JASPER is about to be used, so a voice picked on the Pi is ready by the time he answers. */
    static void sync(Context c) {
        Piper.warm(c, current(c));
        long now = System.currentTimeMillis();
        if (now - lastSync < 3000) return;
        lastSync = now;
        Context app = c.getApplicationContext();
        new Thread(() -> {
            try {
                String text = new Folder.Store(app).read("settings/" + SHARED);
                // only a new pick is followed, so "use the phone's voice" here lasts until someone picks again
                if (text.isEmpty() || text.equals(prefs(app).getString("voice_shared", null))) return;
                prefs(app).edit().putString("voice_shared", text).apply();
                int n = new JSONObject(text).optInt("voice", -1);
                if (n >= 1 && n <= MAX && n != current(app)) {
                    prefs(app).edit().putInt("voice_num", n).apply();
                }
                if (n >= 1 && n <= MAX && current(app) == n) {
                    Piper.fetch(app, n);
                    Piper.warm(app, n);
                }
            } catch (Exception ignored) {
                // no notes folder, or a broken file: keep this phone's pick
            }
        }, "jasper-voice-sync").start();
    }

    private static void share(Context c, int n) {
        Context app = c.getApplicationContext();
        new Thread(() -> {
            try {
                String text = new JSONObject().put("voice", n).put("name", Piper.VOICES[n - 1][0])
                        .put("set", new SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss", Locale.US).format(new Date()))
                        .toString();
                if (new Folder.Store(app).writeSetting(SHARED, text)) prefs(app).edit().putString("voice_shared", text).apply();
            } catch (Exception ignored) { }
        }, "jasper-voice-share").start();
    }

    /** Speaks in the picked voice: a Piper voice when it's here, else the phone's own (and the Piper voice
     *  starts downloading). Progress goes to t's listener either way. */
    static void speak(Context c, TextToSpeech t, String text) {
        sync(c);
        int n = current(c);
        UtteranceProgressListener l;
        synchronized (listeners) { l = listeners.get(t); }
        if (n >= 1 && Piper.have(c, n)) {
            t.stop();
            Piper.speak(c, n, text, l);
            return;
        }
        if (n >= 1) Piper.fetch(c, n);
        Piper.stop();
        try {
            if (t.getDefaultVoice() != null) t.setVoice(t.getDefaultVoice());
        } catch (Exception ignored) { }
        t.speak(text, TextToSpeech.QUEUE_FLUSH, null, "jasper");
    }

    /** Picks voice n (0 for the phone's own) and turns Speak replies on. Returns the reply. */
    static String pick(Context c, int n) {
        if (n < 0 || n > MAX) return "There are " + MAX + " voices. Pick 1 to " + MAX + ".";
        prefs(c).edit().putInt("voice_num", n).putBoolean("speak", true).apply();
        if (n == 0) return "This is the phone's usual voice.";
        share(c, n);
        Piper.warm(c, n);
        if (Piper.have(c, n)) return "This is voice " + n + ", " + Piper.describe(n) + ".";
        Piper.fetch(c, n);
        return "Getting voice " + n + ", " + Piper.describe(n)
                + ". It downloads once, about 65 megabytes. Until then you'll hear the phone's voice.";
    }

    /** The phone side of set_voice, list_voices and speak_replies. Rewrites r's reply. */
    static void handle(Context c, String action, JSONObject r, JSONObject d) throws Exception {
        switch (action) {
            case "set_voice": {
                int n = d.optInt("voice", -1);
                String step = d.optString("step", "");
                if (!step.isEmpty()) {
                    int cur = Math.max(1, current(c));
                    n = "next".equals(step) ? cur % MAX + 1 : (cur + MAX - 2) % MAX + 1;
                }
                r.put("reply", pick(c, Math.max(0, n)));
                break;
            }
            case "list_voices": {
                int n = current(c);
                String s = "There are " + MAX + " voices. "
                        + (n >= 1 ? "This is voice " + n + ", " + Piper.describe(n) + "." : "This is the phone's usual voice.")
                        + (n >= 1 && Piper.getting == n ? " It's still downloading." : "")
                        + " Say use voice and a number.";
                if (!Panel.speakOn(c)) s += " Speak replies is off.";
                r.put("reply", s);
                break;
            }
            case "speak_replies":
                prefs(c).edit().putBoolean("speak", d.optBoolean("speak", true)).apply();
                break;
            default:
                break;
        }
    }

    /** For the Phone assistant screen: {count, current, labels[], have[], getting, percent}. Cheap: it's asked
     *  for several times a second. */
    static String state(Context c) {
        JSONObject o = new JSONObject();
        try {
            JSONArray labels = new JSONArray(), have = new JSONArray();
            for (int n = 1; n <= MAX; n++) {
                labels.put(Piper.describe(n));
                have.put(Piper.have(c, n));
            }
            o.put("count", MAX).put("current", current(c)).put("labels", labels).put("have", have)
                    .put("getting", Piper.getting).put("percent", Piper.percent).put("ready", true);
        } catch (Exception ignored) { }
        return o.toString();
    }
}
