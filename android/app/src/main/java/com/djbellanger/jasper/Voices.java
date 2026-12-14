package com.djbellanger.jasper;

import android.content.Context;
import android.content.SharedPreferences;
import android.speech.tts.TextToSpeech;
import android.speech.tts.Voice;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;

/** JASPER's voices on the phone: up to ten English voices that work offline, numbered 1 to 10 in a fixed order
 *  (American, British, Australian, Indian, then others, taking turns so the first few differ). "Hey Jasper, use
 *  voice 4" picks one; 0 means the phone's default. Picking a voice turns Speak replies on. Spec: docs/DESIGN.md,
 *  "Voices". */
final class Voices {
    static final int MAX = 10;
    private static TextToSpeech last;           // the most recent ready speech engine, for commands
    private static List<Voice> cache;
    private static TextToSpeech cacheFor;

    private Voices() { }

    static SharedPreferences prefs(Context c) {
        return c.getSharedPreferences("jasper", Context.MODE_PRIVATE);
    }

    /** Call when a TextToSpeech is ready. */
    static void ready(TextToSpeech t) {
        last = t;
    }

    static void gone(TextToSpeech t) {
        if (last == t) last = null;
        if (cacheFor == t) { cache = null; cacheFor = null; }
    }

    static int current(Context c) {
        return prefs(c).getInt("voice_num", 0);
    }

    static synchronized List<Voice> list(TextToSpeech t) {
        if (t == null) return new ArrayList<>();
        if (cacheFor == t && cache != null && !cache.isEmpty()) return cache;
        Map<String, List<Voice>> byLocale = new LinkedHashMap<>();
        for (String tag : Arrays.asList("en-US", "en-GB", "en-AU", "en-IN")) byLocale.put(tag, new ArrayList<>());
        List<Voice> legacy = new ArrayList<>();
        Set<Voice> all;
        try {
            all = t.getVoices();
        } catch (Exception e) {
            all = null;
        }
        if (all == null) return new ArrayList<>();
        List<Voice> sorted = new ArrayList<>(all);
        sorted.sort((a, b) -> a.getName().compareTo(b.getName()));
        for (Voice v : sorted) {
            Locale l = v.getLocale();
            if (l == null || !"en".equals(l.getLanguage()) || v.isNetworkConnectionRequired()) continue;
            Set<String> f = v.getFeatures();
            if (f != null && f.contains(TextToSpeech.Engine.KEY_FEATURE_NOT_INSTALLED)) continue;
            if (v.getName().contains("#")) { legacy.add(v); continue; }   // older duplicates of the same voices
            String tag = l.getLanguage() + "-" + l.getCountry();
            byLocale.computeIfAbsent(tag, k -> new ArrayList<>()).add(v);
        }
        List<Voice> out = new ArrayList<>();
        for (int round = 0; out.size() < MAX; round++) {
            boolean any = false;
            for (List<Voice> vs : byLocale.values()) {
                if (round < vs.size() && out.size() < MAX) { out.add(vs.get(round)); any = true; }
            }
            if (!any) break;
        }
        for (Voice v : legacy) if (out.size() < MAX) out.add(v);
        cache = out;
        cacheFor = t;
        return out;
    }

    static String describe(Voice v) {
        String country = v.getLocale().getCountry();
        switch (country) {
            case "US": return "American";
            case "GB": return "British";
            case "AU": return "Australian";
            case "IN": return "Indian";
            default: return v.getLocale().getDisplayCountry(Locale.ENGLISH);
        }
    }

    /** Use the picked voice (or the phone's default), then speak. */
    static void speak(Context c, TextToSpeech t, String text) {
        try {
            int n = current(c);
            List<Voice> vs = list(t);
            if (n >= 1 && n <= vs.size()) t.setVoice(vs.get(n - 1));
            else if (t.getDefaultVoice() != null) t.setVoice(t.getDefaultVoice());
        } catch (Exception ignored) { }
        t.speak(text, TextToSpeech.QUEUE_FLUSH, null, "jasper");
    }

    /** Picks voice n (0 for the phone's default) and turns Speak replies on. Returns the reply. */
    static String pick(Context c, int n) {
        List<Voice> vs = list(last);
        if (vs.isEmpty()) return "My voices are still loading. Try again in a second.";
        if (n > vs.size()) return "This phone has " + vs.size() + " voices. Pick 1 to " + vs.size() + ".";
        prefs(c).edit().putInt("voice_num", n).putBoolean("speak", true).apply();
        return n == 0 ? "This is the phone's usual voice." : "This is voice " + n + ", " + describe(vs.get(n - 1)) + ".";
    }

    /** The phone side of set_voice, list_voices and speak_replies. Rewrites r's reply. */
    static void handle(Context c, String action, JSONObject r, JSONObject d) throws Exception {
        switch (action) {
            case "set_voice": {
                int count = list(last).size();
                int n = d.optInt("voice", -1);
                String step = d.optString("step", "");
                if (!step.isEmpty() && count > 0) {
                    int cur = Math.max(1, Math.min(current(c), count));
                    n = "next".equals(step) ? cur % count + 1 : (cur + count - 2) % count + 1;
                }
                r.put("reply", pick(c, Math.max(0, n)));
                break;
            }
            case "list_voices": {
                int count = list(last).size();
                int n = current(c);
                String s = count == 0 ? "My voices are still loading." : "This phone has " + count + " voices. "
                        + (n >= 1 && n <= count ? "This is voice " + n + "." : "This is the phone's usual voice.")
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

    /** For the Phone assistant screen: {count, current, labels[]}. */
    static String state(Context c) {
        JSONObject o = new JSONObject();
        try {
            List<Voice> vs = list(last);
            JSONArray labels = new JSONArray();
            for (Voice v : vs) labels.put(describe(v));
            o.put("count", vs.size()).put("current", current(c)).put("labels", labels).put("ready", last != null);
        } catch (Exception ignored) { }
        return o.toString();
    }
}
