package com.djbellanger.jasper;

import android.content.Context;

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

    /** One request: what was typed or heard in, the answer out as JSON (action, reply, ok, data, ...). */
    static String ask(Context c, String text, String app) {
        try {
            long offset = TimeZone.getDefault().getOffset(System.currentTimeMillis());
            String log = new File(c.getFilesDir(), "log.jsonl").getPath();
            return glue(c).callAttr("handle", text, new Folder.Store(c), offset, log, config(c), app).toString();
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
