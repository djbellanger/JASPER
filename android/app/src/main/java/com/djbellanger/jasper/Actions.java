package com.djbellanger.jasper;

import android.Manifest;
import android.app.SearchManager;
import android.content.ActivityNotFoundException;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.database.Cursor;
import android.hardware.camera2.CameraCharacteristics;
import android.hardware.camera2.CameraManager;
import android.media.AudioManager;
import android.net.Uri;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.provider.AlarmClock;
import android.provider.ContactsContract.CommonDataKinds.Phone;
import android.view.KeyEvent;

import org.json.JSONObject;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

/** What the phone does with an answer, beyond showing and saying it. Phone commands (docs/DESIGN.md, stage D)
 *  rewrite the answer's "reply" with what really happened, and may set:
 *  "leave": another app opened, so the panel closes; "quiet": show the reply but don't speak it;
 *  "needs_contacts": the contacts permission is missing. "needs_location": the weather needs the phone's
 *  approximate location (the app asks for it). */
final class Actions {
    private Actions() {}

    interface Starter {
        void start(Intent i);
    }

    private static volatile Boolean torchOn;   // last known flashlight state, from the camera service
    private static String torchId;

    /** Keeps track of the flashlight, so "flashlight" on its own can switch it. Safe to call more than once. */
    static synchronized void watchTorch(Context c) {
        if (torchId != null) return;
        CameraManager cm = c.getSystemService(CameraManager.class);
        if (cm == null) return;
        try {
            String any = null;
            for (String id : cm.getCameraIdList()) {
                CameraCharacteristics ch = cm.getCameraCharacteristics(id);
                if (!Boolean.TRUE.equals(ch.get(CameraCharacteristics.FLASH_INFO_AVAILABLE))) continue;
                Integer facing = ch.get(CameraCharacteristics.LENS_FACING);
                if (facing != null && facing == CameraCharacteristics.LENS_FACING_BACK) { any = id; break; }
                if (any == null) any = id;
            }
            if (any == null) return;
            torchId = any;
            cm.registerTorchCallback(new CameraManager.TorchCallback() {
                @Override public void onTorchModeChanged(String id, boolean on) {
                    if (id.equals(torchId)) torchOn = on;
                }
            }, new Handler(Looper.getMainLooper()));
        } catch (Exception ignored) { }
    }

    /** Runs the phone side of an answer. Returns a short note for the screen, or "". */
    static String run(Context c, JSONObject r, Starter s) {
        if (r == null) return "";
        weatherNeedsPlace(c, r);
        if (!r.optBoolean("ok")) return "";
        JSONObject d = r.optJSONObject("data");
        if (d == null) d = new JSONObject();
        String action = r.optString("action");
        try {
            switch (action) {
                case "start_timer": return timer(d, s);
                case "set_alarm": return alarm(r, d, s);
                case "call": return call(c, r, d, s);
                case "open_app": return openApp(c, r, d, s);
                case "flashlight": return flashlight(c, r, d);
                case "music": return music(c, r, d);
                case "web_search": return webSearch(r, d, s);
                case "set_voice": case "list_voices": case "speak_replies":
                    Voices.handle(c, action, r, d);
                    return "";
                default: break;
            }
        } catch (Exception e) {
            reply(r, "That didn't work on this phone.", false);
            return "";
        }
        if (d.has("file")) return "File: " + d.optString("file");
        return "";
    }

    /** Weather with no place yet: ask for the phone's approximate location (the app asks; the panel can't). */
    static void weatherNeedsPlace(Context c, JSONObject r) {
        JSONObject d = r.optJSONObject("data");
        if (d == null || !d.optBoolean("needs_location")) return;
        if (c.checkSelfPermission(Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED)
            return;   // allowed, the phone just doesn't know yet: the engine's reply stands
        reply(r, "Open JASPER once to allow location, or say set my location to, and your city.", false);
        flag(r, "needs_location");
    }

    // ----- web search: opens in the browser

    private static String webSearch(JSONObject r, JSONObject d, Starter s) {
        String q = d.optString("query", "");
        if (q.isEmpty()) return "";
        Intent i = new Intent(Intent.ACTION_WEB_SEARCH).putExtra(SearchManager.QUERY, q)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        try {
            s.start(i);
        } catch (ActivityNotFoundException | SecurityException e) {
            try {
                s.start(new Intent(Intent.ACTION_VIEW, Uri.parse("https://www.google.com/search?q=" + Uri.encode(q)))
                        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            } catch (ActivityNotFoundException | SecurityException e2) {
                return "";   // no browser: the short answer the engine found stands
            }
        }
        reply(r, "Searching for " + q + ".", true);
        flag(r, "leave");
        return "";
    }

    private static void reply(JSONObject r, String text, boolean ok) {
        try {
            r.put("reply", text).put("ok", ok);
        } catch (Exception ignored) { }
    }

    private static void flag(JSONObject r, String key) {
        try {
            r.put(key, true);
        } catch (Exception ignored) { }
    }

    private static String timer(JSONObject d, Starter s) {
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

    private static String alarm(JSONObject r, JSONObject d, Starter s) {
        Intent i = new Intent(AlarmClock.ACTION_SET_ALARM)
                .putExtra(AlarmClock.EXTRA_HOUR, d.optInt("hour"))
                .putExtra(AlarmClock.EXTRA_MINUTES, d.optInt("minute"))
                .putExtra(AlarmClock.EXTRA_MESSAGE, "JASPER")
                .putExtra(AlarmClock.EXTRA_SKIP_UI, true)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        try {
            s.start(i);
            reply(r, "Alarm set for " + d.optString("say") + ".", true);
            return "Alarm is in your clock app.";
        } catch (ActivityNotFoundException | SecurityException e) {
            reply(r, "I couldn't reach the clock app.", false);
            return "";
        }
    }

    // ----- call: always stops at the phone app with the number filled in

    private static String call(Context c, JSONObject r, JSONObject d, Starter s) {
        String number = d.optString("number", "");
        String who = d.optString("who", "");
        String say;
        if (number.isEmpty()) {
            if (c.checkSelfPermission(Manifest.permission.READ_CONTACTS) != PackageManager.PERMISSION_GRANTED) {
                reply(r, "Open JASPER once to allow contacts.", false);
                flag(r, "needs_contacts");
                return "";
            }
            List<String[]> found = findContact(c, who);   // {name, number, type label}
            if (found.isEmpty()) {
                reply(r, "I couldn't find " + title(who) + " in your contacts.", false);
                return "";
            }
            if (found.size() > 1) {
                reply(r, "Which one: " + found.get(0)[0] + " or " + found.get(1)[0] + "?", false);
                return "";
            }
            String[] f = found.get(0);
            number = f[1];
            say = f[0] + (f[2].isEmpty() ? "" : ", " + f[2]) + ". Tap call.";
        } else {
            say = "Number ready. Tap call.";
        }
        try {
            s.start(new Intent(Intent.ACTION_DIAL, Uri.fromParts("tel", number, null)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        } catch (ActivityNotFoundException | SecurityException e) {
            reply(r, "This phone has no phone app.", false);
            return "";
        }
        reply(r, say, true);
        flag(r, "leave");
        return "";
    }

    /** Contacts that best match what was said, one entry per person: {name, number, type label}.
     *  Exact name beats a whole word ("Sam" in "Sam Lee"), which beats starts-with. Mobile numbers first. */
    private static List<String[]> findContact(Context c, String who) {
        String q = who.toLowerCase(Locale.ROOT).trim();
        Map<Long, String[]> best = new LinkedHashMap<>();
        Map<Long, Integer> bestScore = new LinkedHashMap<>();
        int top = 0;
        String[] cols = {Phone.CONTACT_ID, Phone.DISPLAY_NAME, Phone.NUMBER, Phone.TYPE, Phone.LABEL, Phone.IS_SUPER_PRIMARY};
        try (Cursor cur = c.getContentResolver().query(Phone.CONTENT_URI, cols, null, null, null)) {
            if (cur == null) return new ArrayList<>();
            while (cur.moveToNext()) {
                String name = cur.getString(1);
                if (name == null) continue;
                int score = nameScore(name.toLowerCase(Locale.ROOT), q);
                if (score == 0) continue;
                long id = cur.getLong(0);
                int type = cur.getInt(3);
                // within a person: primary, then mobile, then anything
                int pref = cur.getInt(5) == 1 ? 3 : type == Phone.TYPE_MOBILE ? 2 : 1;
                String label = Phone.getTypeLabel(c.getResources(), type, cur.getString(4)).toString().toLowerCase(Locale.ROOT);
                String[] old = best.get(id);
                if (old == null || pref > Integer.parseInt(old[3])) {
                    best.put(id, new String[]{name, cur.getString(2), label, String.valueOf(pref)});
                    bestScore.put(id, score);
                }
                top = Math.max(top, score);
            }
        }
        List<String[]> out = new ArrayList<>();
        for (Map.Entry<Long, String[]> e : best.entrySet()) {
            if (bestScore.get(e.getKey()) == top) out.add(e.getValue());
        }
        return out;
    }

    private static String title(String s) {
        StringBuilder b = new StringBuilder();
        for (String w : s.split(" ")) {
            if (w.isEmpty()) continue;
            if (b.length() > 0) b.append(' ');
            b.append(Character.toUpperCase(w.charAt(0))).append(w.substring(1));
        }
        return b.toString();
    }

    private static int nameScore(String name, String q) {
        if (q.isEmpty()) return 0;
        if (name.equals(q)) return 4;
        for (String w : name.split("\\s+")) if (w.equals(q)) return 3;
        if (name.startsWith(q)) return 2;
        for (String w : name.split("\\s+")) if (w.startsWith(q) && q.length() >= 3) return 1;
        return 0;
    }

    // ----- open an app from the home screen list

    private static String openApp(Context c, JSONObject r, JSONObject d, Starter s) {
        String q = d.optString("app").toLowerCase(Locale.ROOT).trim();
        PackageManager pm = c.getPackageManager();
        List<ResolveInfo> apps = pm.queryIntentActivities(
                new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER), 0);
        ResolveInfo pick = null;
        String pickName = null;
        int pickScore = 0;
        for (ResolveInfo a : apps) {
            String label = String.valueOf(a.loadLabel(pm));
            int score = appScore(label.toLowerCase(Locale.ROOT), q);
            if (score > pickScore) {
                pick = a;
                pickName = label;
                pickScore = score;
            }
        }
        if (pick == null) {
            reply(r, "I couldn't find an app called " + d.optString("app") + ".", false);
            return "";
        }
        Intent i = new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER)
                .setClassName(pick.activityInfo.packageName, pick.activityInfo.name)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_RESET_TASK_IF_NEEDED);
        try {
            s.start(i);
        } catch (ActivityNotFoundException | SecurityException e) {
            reply(r, "I couldn't open " + pickName + ".", false);
            return "";
        }
        reply(r, "Opening " + pickName + ".", true);
        flag(r, "leave");
        return "";
    }

    /** Exact name 4, starts with 3, a whole word 2, close spelling 1, else 0. */
    private static int appScore(String label, String q) {
        if (q.isEmpty()) return 0;
        String l = label.replaceAll("[^a-z0-9 ]", "").trim();
        String qq = q.replaceAll("[^a-z0-9 ]", "").trim();
        if (l.equals(qq) || l.replace(" ", "").equals(qq.replace(" ", ""))) return 4;
        if (l.startsWith(qq)) return 3;
        for (String w : l.split("\\s+")) if (w.equals(qq)) return 2;
        if (qq.length() >= 4 && distance(l, qq) <= (qq.length() >= 7 ? 2 : 1)) return 1;
        return 0;
    }

    private static int distance(String a, String b) {
        int[] prev = new int[b.length() + 1], cur = new int[b.length() + 1];
        for (int j = 0; j <= b.length(); j++) prev[j] = j;
        for (int i = 1; i <= a.length(); i++) {
            cur[0] = i;
            for (int j = 1; j <= b.length(); j++) {
                int cost = a.charAt(i - 1) == b.charAt(j - 1) ? 0 : 1;
                cur[j] = Math.min(Math.min(cur[j - 1] + 1, prev[j] + 1), prev[j - 1] + cost);
            }
            int[] t = prev; prev = cur; cur = t;
        }
        return prev[b.length()];
    }

    // ----- flashlight and music

    private static String flashlight(Context c, JSONObject r, JSONObject d) throws Exception {
        watchTorch(c);
        CameraManager cm = c.getSystemService(CameraManager.class);
        if (torchId == null || cm == null) {
            reply(r, "This phone has no flashlight.", false);
            return "";
        }
        String state = d.optString("state", "toggle");
        boolean on = "on".equals(state) || ("toggle".equals(state) && !Boolean.TRUE.equals(torchOn));
        cm.setTorchMode(torchId, on);
        torchOn = on;
        reply(r, on ? "Flashlight on." : "Flashlight off.", true);
        return "";
    }

    private static String music(Context c, JSONObject r, JSONObject d) {
        AudioManager am = c.getSystemService(AudioManager.class);
        if (am == null) {
            reply(r, "I couldn't reach the music controls.", false);
            return "";
        }
        String key = d.optString("key", "play");
        int code;
        String say;
        switch (key) {
            case "pause": code = KeyEvent.KEYCODE_MEDIA_PAUSE; say = "Paused."; break;
            case "next": code = KeyEvent.KEYCODE_MEDIA_NEXT; say = "Next song."; break;
            case "previous": code = KeyEvent.KEYCODE_MEDIA_PREVIOUS; say = "Previous song."; break;
            default: code = KeyEvent.KEYCODE_MEDIA_PLAY; say = "Playing."; break;
        }
        long t = SystemClock.uptimeMillis();
        am.dispatchMediaKeyEvent(new KeyEvent(t, t, KeyEvent.ACTION_DOWN, code, 0));
        am.dispatchMediaKeyEvent(new KeyEvent(t, t, KeyEvent.ACTION_UP, code, 0));
        reply(r, say, true);
        if (!"pause".equals(key)) flag(r, "quiet");   // don't talk over the music
        return "";
    }
}
