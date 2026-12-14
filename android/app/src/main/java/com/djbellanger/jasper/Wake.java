package com.djbellanger.jasper;

import android.content.Context;
import android.Manifest;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.os.SystemClock;

import org.json.JSONObject;

import java.io.BufferedInputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;

/** "Hey Jasper" settings, the speech model download, today's wake count, and the flags the listener checks
 *  (panel open, JASPER talking). Spec: docs/DESIGN.md, "Wake word". */
final class Wake {
    private Wake() {}

    static final String MODEL = "vosk-model-small-en-us-0.15";
    static final String MODEL_URL = "https://alphacephei.com/vosk/models/" + MODEL + ".zip";

    // Set by the panel and by text-to-speech, read by the listener thread
    static volatile boolean held;            // the panel is open and needs the mic
    static volatile long quietUntil;         // JASPER is talking (or just finished): ignore what's heard

    static volatile int progress = -1;       // model download, 0-100, or -1 when not downloading
    static volatile String error = "";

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

    /** How sure Vosk must be of both words. */
    static double threshold(Context c) {
        switch (sensitivity(c)) {
            case "low": return 0.97;
            case "high": return 0.75;
            default: return 0.9;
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

    // ----- the speech model: one-time download into the app's storage

    static File modelDir(Context c) {
        return new File(c.getFilesDir(), MODEL);
    }

    static boolean modelReady(Context c) {
        return new File(modelDir(c), ".ok").exists();
    }

    interface Progress {
        void update();
    }

    /** Downloads and unpacks the model. Blocking: call on a background thread. */
    static synchronized boolean download(Context c, Progress p) {
        if (modelReady(c)) return true;
        error = "";
        progress = 0;
        p.update();
        File tmp = new File(c.getFilesDir(), MODEL + ".part");
        File out = modelDir(c);
        try {
            deleteAll(tmp);
            deleteAll(out);
            HttpURLConnection con = (HttpURLConnection) new URL(MODEL_URL).openConnection();
            con.setConnectTimeout(15000);
            con.setReadTimeout(30000);
            if (con.getResponseCode() != 200) throw new IOException("HTTP " + con.getResponseCode());
            long total = con.getContentLengthLong();
            String root = tmp.getCanonicalPath() + File.separator;
            try (InputStream raw = con.getInputStream();
                 Counting counting = new Counting(new BufferedInputStream(raw));
                 ZipInputStream zip = new ZipInputStream(counting)) {
                byte[] buf = new byte[65536];
                ZipEntry e;
                int last = 0;
                while ((e = zip.getNextEntry()) != null) {
                    // the zip holds one folder, MODEL/...; drop that first part
                    String name = e.getName();
                    int slash = name.indexOf('/');
                    name = slash >= 0 ? name.substring(slash + 1) : name;
                    if (name.isEmpty()) continue;
                    File f = new File(tmp, name);
                    if (!f.getCanonicalPath().startsWith(root)) throw new IOException("bad zip");
                    if (e.isDirectory()) {
                        f.mkdirs();
                        continue;
                    }
                    File parent = f.getParentFile();
                    if (parent != null) parent.mkdirs();
                    try (OutputStream o = new FileOutputStream(f)) {
                        int n;
                        while ((n = zip.read(buf)) > 0) {
                            o.write(buf, 0, n);
                            if (total > 0) {
                                int pct = (int) Math.min(99, counting.count * 100 / total);
                                if (pct != last) {
                                    last = pct;
                                    progress = pct;
                                    p.update();
                                }
                            }
                        }
                    }
                }
            }
            if (!new File(tmp, "am/final.mdl").exists()) throw new IOException("model incomplete");
            if (!new File(tmp, ".ok").createNewFile() || !tmp.renameTo(out)) throw new IOException("couldn't save");
            progress = -1;
            p.update();
            return true;
        } catch (Exception e) {
            deleteAll(tmp);
            progress = -1;
            error = "Download failed (" + (e.getMessage() == null ? e.getClass().getSimpleName() : e.getMessage())
                    + "). Check the internet and try again.";
            p.update();
            return false;
        }
    }

    private static void deleteAll(File f) {
        File[] kids = f.listFiles();
        if (kids != null) for (File k : kids) deleteAll(k);
        //noinspection ResultOfMethodCallIgnored
        f.delete();
    }

    /** Counts the compressed bytes read, for the progress bar. */
    private static final class Counting extends java.io.FilterInputStream {
        volatile long count;

        Counting(InputStream in) {
            super(in);
        }

        @Override public int read() throws IOException {
            int b = super.read();
            if (b >= 0) count++;
            return b;
        }

        @Override public int read(byte[] b, int off, int len) throws IOException {
            int n = super.read(b, off, len);
            if (n > 0) count += n;
            return n;
        }
    }

    /** For the Phone assistant screen. */
    static String state(Context c) {
        try {
            int[] t = todayCounts(c);
            return new JSONObject()
                    .put("mode", mode(c)).put("sens", sensitivity(c))
                    .put("ready", modelReady(c)).put("progress", progress).put("error", error)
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
