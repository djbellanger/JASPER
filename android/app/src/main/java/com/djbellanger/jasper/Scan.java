package com.djbellanger.jasper;

import android.content.Context;
import android.net.nsd.NsdManager;
import android.net.nsd.NsdServiceInfo;
import android.os.Handler;
import android.os.Looper;

import org.json.JSONArray;
import org.json.JSONObject;

import java.net.InetAddress;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** Finds devices on the home network that announce themselves (mDNS / DNS-SD): JASPER nodes, speakers,
 *  TVs, printers, smart home hubs, computers. Same way phones find printers. Nothing is sent outside the home. */
final class Scan {
    interface Done {
        void done(String json);
    }

    /** What we listen for, and a plain name for each. */
    static final String[][] TYPES = {
            {"_jasper._tcp.", "JASPER node"},
            {"_googlecast._tcp.", "Chromecast / Google speaker or TV"},
            {"_airplay._tcp.", "AirPlay (Apple TV, speaker)"},
            {"_raop._tcp.", "AirPlay speaker"},
            {"_spotify-connect._tcp.", "Spotify speaker"},
            {"_hap._tcp.", "HomeKit smart home device"},
            {"_matter._tcp.", "Matter smart home device"},
            {"_ipp._tcp.", "Printer"},
            {"_printer._tcp.", "Printer"},
            {"_smb._tcp.", "Computer (shared folders)"},
            {"_workstation._tcp.", "Computer"},
            {"_ssh._tcp.", "Computer or Pi (SSH)"},
            {"_companion-link._tcp.", "Apple device"},
            {"_http._tcp.", "Web page (router, camera, hub...)"},
    };

    private final NsdManager nsd;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final List<NsdManager.DiscoveryListener> listeners = new ArrayList<>();
    private final ArrayDeque<NsdServiceInfo> toResolve = new ArrayDeque<>();
    private final Map<String, JSONObject> found = new LinkedHashMap<>();
    private boolean resolving, finished;

    Scan(Context c) {
        nsd = (NsdManager) c.getApplicationContext().getSystemService(Context.NSD_SERVICE);
    }

    private static String label(String type) {
        String t = type.endsWith(".") ? type : type + ".";
        for (String[] k : TYPES) if (k[0].equals(t)) return k[1];
        return type;
    }

    /** Listens for `seconds`, then calls done with [{name, kind, type, host, port}]. */
    void run(int seconds, Done done) {
        for (String[] t : TYPES) {
            NsdManager.DiscoveryListener l = new NsdManager.DiscoveryListener() {
                @Override public void onStartDiscoveryFailed(String s, int e) { }
                @Override public void onStopDiscoveryFailed(String s, int e) { }
                @Override public void onDiscoveryStarted(String s) { }
                @Override public void onDiscoveryStopped(String s) { }
                @Override public void onServiceFound(NsdServiceInfo info) {
                    main.post(() -> {
                        String key = info.getServiceName() + "|" + info.getServiceType();
                        if (finished || found.containsKey(key)) return;
                        try {
                            found.put(key, new JSONObject().put("name", info.getServiceName())
                                    .put("type", info.getServiceType()).put("kind", label(info.getServiceType())));
                        } catch (Exception ignored) { }
                        toResolve.add(info);
                        next();
                    });
                }
                @Override public void onServiceLost(NsdServiceInfo info) { }
            };
            try {
                nsd.discoverServices(t[0], NsdManager.PROTOCOL_DNS_SD, l);
                listeners.add(l);
            } catch (Exception ignored) { }
        }
        main.postDelayed(() -> {
            finished = true;
            for (NsdManager.DiscoveryListener l : listeners) {
                try { nsd.stopServiceDiscovery(l); } catch (Exception ignored) { }
            }
            JSONArray out = new JSONArray();
            for (JSONObject o : found.values()) out.put(o);
            done.done(out.toString());
        }, seconds * 1000L);
    }

    /** Android resolves one at a time: find the address and port of each found service in turn. */
    @SuppressWarnings("deprecation")
    private void next() {
        if (resolving || finished || toResolve.isEmpty()) return;
        resolving = true;
        NsdServiceInfo info = toResolve.poll();
        try {
            nsd.resolveService(info, new NsdManager.ResolveListener() {
                @Override public void onResolveFailed(NsdServiceInfo i, int e) { main.post(() -> { resolving = false; next(); }); }
                @Override public void onServiceResolved(NsdServiceInfo i) {
                    main.post(() -> {
                        JSONObject o = found.get(i.getServiceName() + "|" + info.getServiceType());
                        InetAddress a = i.getHost();
                        try {
                            if (o != null && a != null) o.put("host", a.getHostAddress()).put("port", i.getPort());
                        } catch (Exception ignored) { }
                        resolving = false;
                        next();
                    });
                }
            });
        } catch (Exception e) {
            resolving = false;
            next();
        }
    }
}
