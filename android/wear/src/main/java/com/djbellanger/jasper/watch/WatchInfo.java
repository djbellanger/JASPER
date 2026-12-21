package com.djbellanger.jasper.watch;

import android.content.Context;
import android.content.pm.PackageInfo;

import com.google.android.gms.wearable.PutDataMapRequest;
import com.google.android.gms.wearable.Wearable;

/**
 * What the phone knows about this watch app. Two data items the phone reads:
 *   /watch/info   {code, name, updated}  the installed version, so the phone can offer an update
 *   /watch/update {state, msg, at}       where an update is, shown on the phone's Watch card
 */
final class WatchInfo {
    private WatchInfo() { }

    static PackageInfo self(Context c) throws Exception {
        return c.getPackageManager().getPackageInfo(c.getPackageName(), 0);
    }

    static String version(Context c) {
        try {
            PackageInfo p = self(c);
            return p.versionName + " (build " + p.getLongVersionCode() + ")";
        } catch (Exception e) {
            return "";
        }
    }

    static void publish(Context c) {
        try {
            PackageInfo p = self(c);
            PutDataMapRequest r = PutDataMapRequest.create("/watch/info");
            r.getDataMap().putLong("code", p.getLongVersionCode());
            r.getDataMap().putString("name", p.versionName);
            r.getDataMap().putLong("updated", p.lastUpdateTime);
            Wearable.getDataClient(c).putDataItem(r.asPutDataRequest().setUrgent());
        } catch (Exception ignored) { }
    }

    static void update(Context c, String state, String msg) {
        c.getSharedPreferences("update", Context.MODE_PRIVATE).edit()
                .putString("state", state).putString("msg", msg).apply();
        PutDataMapRequest r = PutDataMapRequest.create("/watch/update");
        r.getDataMap().putString("state", state);
        r.getDataMap().putString("msg", msg);
        r.getDataMap().putLong("at", System.currentTimeMillis());
        Wearable.getDataClient(c).putDataItem(r.asPutDataRequest().setUrgent());
    }
}
