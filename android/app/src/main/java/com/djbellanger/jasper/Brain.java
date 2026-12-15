package com.djbellanger.jasper;

import android.Manifest;
import android.content.Context;
import android.content.pm.PackageManager;
import android.location.Location;
import android.location.LocationManager;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

import org.json.JSONObject;

import java.io.File;
import java.util.TimeZone;

/** The JASPER engine (Python, src/main/python) run against the notes folder. Call from a background thread:
 *  the first call starts Python, which takes a moment. */
final class Brain {
    private Brain() {}

    private static synchronized PyObject glue(Context c) {
        if (!Python.isStarted()) Python.start(new AndroidPlatform(c.getApplicationContext()));
        return Python.getInstance().getModule("jasper_app");
    }

    private static String config(Context c) {
        return new File(c.getFilesDir(), "config").getPath();
    }

    /** {"version", "node": {"id", "name"}} as JSON, or an "error" if the engine won't start. */
    static String info(Context c) {
        try {
            return glue(c).callAttr("info", config(c)).toString();
        } catch (Throwable e) {
            return "{\"error\":" + JSONObject.quote(e.getClass().getSimpleName()) + "}";
        }
    }

    /** The phone's last known approximate location {lat, lon}, for the weather, or null when location isn't
     *  allowed or the phone doesn't know yet. Never turns on GPS. */
    static double[] roughLocation(Context c) {
        if (c.checkSelfPermission(Manifest.permission.ACCESS_COARSE_LOCATION) != PackageManager.PERMISSION_GRANTED)
            return null;
        try {
            LocationManager lm = (LocationManager) c.getSystemService(Context.LOCATION_SERVICE);
            Location best = null;
            for (String p : lm.getProviders(true)) {
                Location l = lm.getLastKnownLocation(p);
                if (l != null && (best == null || l.getTime() > best.getTime())) best = l;
            }
            return best == null ? null : new double[]{best.getLatitude(), best.getLongitude()};
        } catch (SecurityException | IllegalArgumentException e) {
            return null;
        }
    }

    /** One of the engine's settings for this phone, as JSON ("null" if unset). */
    static String option(Context c, String key) {
        try {
            return glue(c).callAttr("option", config(c), key).toString();
        } catch (Throwable e) {
            return "null";
        }
    }

    static void setOption(Context c, String key, String valueJson) {
        try {
            glue(c).callAttr("set_option", config(c), key, valueJson);
        } catch (Throwable ignored) { }
    }

    /** One request: what was typed or heard in, the answer out as JSON (action, reply, ok, data, ...). */
    static String ask(Context c, String text, String app) {
        try {
            long offset = TimeZone.getDefault().getOffset(System.currentTimeMillis());
            String log = new File(c.getFilesDir(), "log.jsonl").getPath();
            double[] here = roughLocation(c);
            return glue(c).callAttr("handle", text, new Folder.Store(c), offset, log, config(c), app,
                    here == null ? null : here[0], here == null ? null : here[1]).toString();
        } catch (Throwable e) {
            try {
                return new JSONObject().put("action", "none").put("ok", false).put("heard", text)
                        .put("reply", "I hit a problem: " + e.getClass().getSimpleName()).toString();
            } catch (Exception never) {
                return "{}";
            }
        }
    }
}
