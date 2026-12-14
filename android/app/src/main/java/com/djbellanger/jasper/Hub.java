package com.djbellanger.jasper;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;

/** Talks to another JASPER node (the home hub) over the JASPER API (docs/NODE.md). */
final class Hub {
    private Hub() {}

    /** GET /v1/info on a node, e.g. "192.168.1.20" or "fieldstation.local". Always returns JSON:
     *  the node's info plus "ok": true, or {"ok": false, "error": "..."}. Call off the main thread. */
    static String info(String address) {
        try {
            String a = address.trim();
            if (!a.contains("://")) a = "http://" + a;
            URL u = new URL(a);
            if (u.getPort() < 0) u = new URL(u.getProtocol(), u.getHost(), 5277, "");
            HttpURLConnection c = (HttpURLConnection) new URL(u, "/v1/info").openConnection();
            c.setConnectTimeout(2500);
            c.setReadTimeout(2500);
            try (InputStream in = c.getInputStream()) {
                ByteArrayOutputStream b = new ByteArrayOutputStream();
                byte[] buf = new byte[4096];
                int n;
                while ((n = in.read(buf)) > 0) b.write(buf, 0, n);
                return new JSONObject(b.toString("UTF-8")).put("ok", true).put("url", u.toString()).toString();
            } finally {
                c.disconnect();
            }
        } catch (Exception e) {
            try {
                return new JSONObject().put("ok", false).put("error", e.getClass().getSimpleName()).toString();
            } catch (Exception never) {
                return "{\"ok\":false}";
            }
        }
    }
}
