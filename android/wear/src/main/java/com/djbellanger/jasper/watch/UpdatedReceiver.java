package com.djbellanger.jasper.watch;

import android.app.NotificationManager;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/** Runs right after this app is updated: tells the phone the new version and clears the used update file. */
public class UpdatedReceiver extends BroadcastReceiver {
    @Override
    public void onReceive(Context c, Intent i) {
        if (!Intent.ACTION_MY_PACKAGE_REPLACED.equals(i.getAction())) return;
        UpdateService.ready(c).delete();
        UpdateService.incoming(c).delete();
        c.getSharedPreferences("update", Context.MODE_PRIVATE).edit().remove("ready").apply();
        NotificationManager nm = c.getSystemService(NotificationManager.class);
        if (nm != null) nm.cancel(UpdateService.NOTE_ID);
        c.getSharedPreferences("update", Context.MODE_PRIVATE).edit().remove("deferred").apply();
        WatchInfo.publish(c);
        WatchInfo.update(c, "installed", "The watch is on " + WatchInfo.version(c) + ".");
    }
}
