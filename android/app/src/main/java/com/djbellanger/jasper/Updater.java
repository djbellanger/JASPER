package com.djbellanger.jasper;

import android.content.Context;
import android.content.pm.PackageInfo;
import android.os.Build;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.text.SimpleDateFormat;
import java.util.Locale;
import java.util.TimeZone;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Finds the newest JASPER app build on GitHub Releases and downloads it. Test builds count; the early preview builds (other signing keys) are skipped. */
class Updater {
    static final String RELEASES = "https://api.github.com/repos/djbellanger/JASPER/releases?per_page=60";   // phone and watch
    static final Pattern TAG = Pattern.compile("^android-v(\\d+)\\.(\\d+)\\.(\\d+)(?:-dev\\.(\\d+))?$");

    interface Progress { void update(int percent); }

    static PackageInfo self(Context c) throws Exception {
        return c.getPackageManager().getPackageInfo(c.getPackageName(), 0);
    }

    @SuppressWarnings("deprecation")
    static long code(PackageInfo p) {
        return Build.VERSION.SDK_INT >= Build.VERSION_CODES.P ? p.getLongVersionCode() : p.versionCode;
    }

    /** "1.1.0 (build 39)" */
    static String version(Context c) {
        try {
            PackageInfo p = self(c);
            return p.versionName + " (build " + code(p) + ")";
        } catch (Exception e) {
            return "";
        }
    }

    static int[] semver(String v) {
        int[] out = new int[3];
        String[] parts = v.split("[^0-9]+");
        for (int i = 0, j = 0; i < parts.length && j < 3; i++) {
            if (parts[i].isEmpty()) continue;
            try { out[j++] = Integer.parseInt(parts[i]); } catch (NumberFormatException e) { j++; }
        }
        return out;
    }

    static int compare(int[] a, int[] b) {
        for (int i = 0; i < 3; i++) if (a[i] != b[i]) return Integer.compare(a[i], b[i]);
        return 0;
    }

    static long parseTime(String iso) {
        try {
            SimpleDateFormat f = new SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss'Z'", Locale.US);
            f.setTimeZone(TimeZone.getTimeZone("UTC"));
            return f.parse(iso).getTime();
        } catch (Exception e) {
            return 0;
        }
    }

    static String get(String url) throws Exception {
        HttpURLConnection h = (HttpURLConnection) new URL(url).openConnection();
        h.setConnectTimeout(10000);
        h.setReadTimeout(15000);
        h.setRequestProperty("Accept", "application/vnd.github+json");
        h.setRequestProperty("User-Agent", "JASPER-Android");
        try {
            int code = h.getResponseCode();
            if (code != 200) throw new Exception("GitHub answered " + code);
            try (InputStream in = h.getInputStream()) {
                return readAll(in);
            }
        } finally {
            h.disconnect();
        }
    }

    /**
     * Returns JSON for the page: {current, available, version, tag, url, test, notes, error}.
     * A test build (android-vX.Y.Z-dev.N) is newer when N is above this app's build number.
     * A full release is newer when its version is higher, or the same version published after this app was installed.
     */
    static String check(Context c, boolean includeTest) {
        JSONObject out = new JSONObject();
        try {
            PackageInfo me = self(c);
            long myCode = code(me);
            int[] myVer = semver(me.versionName);
            out.put("current", me.versionName + " (build " + myCode + ")");

            JSONArray rels = new JSONArray(get(RELEASES));
            JSONObject best = null;
            long bestTime = 0;
            for (int i = 0; i < rels.length(); i++) {
                JSONObject r = rels.getJSONObject(i);
                if (r.optBoolean("draft")) continue;
                Matcher m = TAG.matcher(r.optString("tag_name"));
                if (!m.matches()) continue;
                boolean test = m.group(4) != null;
                if (test && !includeTest) continue;
                if (apkUrl(r) == null) continue;
                long t = parseTime(r.optString("published_at"));
                if (best == null || t > bestTime) { best = r; bestTime = t; }
            }
            if (best == null) { out.put("available", false); return out.toString(); }

            Matcher m = TAG.matcher(best.getString("tag_name"));
            m.matches();
            int[] ver = {Integer.parseInt(m.group(1)), Integer.parseInt(m.group(2)), Integer.parseInt(m.group(3))};
            boolean test = m.group(4) != null;
            boolean newer;
            if (test) newer = Long.parseLong(m.group(4)) > myCode;
            else newer = compare(ver, myVer) > 0 || (compare(ver, myVer) == 0 && bestTime > me.lastUpdateTime);

            out.put("available", newer);
            out.put("tag", best.getString("tag_name"));
            out.put("version", ver[0] + "." + ver[1] + "." + ver[2] + (test ? " test build " + m.group(4) : ""));
            out.put("test", test);
            out.put("url", apkUrl(best));
            String notes = best.optString("body");
            out.put("notes", notes.length() > 600 ? notes.substring(0, 600) + "..." : notes);
        } catch (Exception e) {
            try { out.put("error", friendly(e)); } catch (Exception ignored) { }
        }
        return out.toString();
    }

    static String apkUrl(JSONObject release) {
        JSONArray assets = release.optJSONArray("assets");
        if (assets == null) return null;
        for (int i = 0; i < assets.length(); i++) {
            JSONObject a = assets.optJSONObject(i);
            if (a != null && a.optString("name").endsWith(".apk")) return a.optString("browser_download_url");
        }
        return null;
    }

    static File apkFile(Context c) {
        File dir = new File(c.getCacheDir(), "update");
        dir.mkdirs();
        return new File(dir, "JASPER.apk");
    }

    /** Downloads the APK into the cache, following GitHub's redirect to its file host. */
    static File download(Context c, String url, Progress progress) throws Exception {
        return download(url, apkFile(c), progress);
    }

    /** Downloads a JASPER release file to f (the watch app's updates use this too). */
    static File download(String url, File f, Progress progress) throws Exception {
        if (!url.startsWith("https://github.com/djbellanger/JASPER/releases/download/"))
            throw new Exception("Not a JASPER download");
        File part = new File(f.getPath() + ".part");
        HttpURLConnection h = (HttpURLConnection) new URL(url).openConnection();
        h.setConnectTimeout(10000);
        h.setReadTimeout(30000);
        h.setInstanceFollowRedirects(true);
        h.setRequestProperty("User-Agent", "JASPER-Android");
        try {
            int code = h.getResponseCode();
            if (code != 200) throw new Exception("Download failed (" + code + ")");
            long total = h.getContentLengthLong();
            long done = 0;
            int last = -1;
            byte[] buf = new byte[16384];
            try (InputStream in = h.getInputStream(); OutputStream out = new FileOutputStream(part)) {
                int n;
                while ((n = in.read(buf)) > 0) {
                    out.write(buf, 0, n);
                    done += n;
                    if (total > 0) {
                        int pct = (int) (done * 100 / total);
                        if (pct != last) { last = pct; progress.update(pct); }
                    }
                }
            }
            if (total > 0 && done != total) throw new Exception("Download was cut off");
        } finally {
            h.disconnect();
        }
        if (f.exists()) f.delete();
        if (!part.renameTo(f)) throw new Exception("Couldn't save the download");
        return f;
    }

    static String readAll(InputStream in) throws Exception {
        java.io.ByteArrayOutputStream b = new java.io.ByteArrayOutputStream();
        byte[] buf = new byte[16384];
        int n;
        while ((n = in.read(buf)) > 0) b.write(buf, 0, n);
        return b.toString("UTF-8");
    }

    static String friendly(Exception e) {
        if (e instanceof java.net.UnknownHostException || e instanceof java.net.SocketTimeoutException
                || e instanceof java.net.ConnectException) return "No internet. Check Wi-Fi or data.";
        String m = e.getMessage();
        return m == null || m.isEmpty() ? "Update check failed" : m;
    }
}
