package com.djbellanger.jasper.watch;

import android.app.Activity;
import android.app.PendingIntent;
import android.content.ActivityNotFoundException;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageInstaller;
import android.net.Uri;
import android.os.Build;
import android.provider.Settings;

import java.io.File;
import java.io.FileInputStream;
import java.io.InputStream;
import java.io.OutputStream;

/**
 * Installs ready.apk over this app. Android shows its own Install screen; you tap it.
 * The first time, Android may ask you to allow installs from JASPER.
 * This is the part Wear OS might not allow; every outcome is reported to the phone so we can see which step failed.
 */
final class Installer {
    private Installer() { }

    /** Returns true if it is waiting on you in Settings (call again when you come back). */
    static boolean start(Activity a) {
        File f = UpdateService.ready(a);
        if (!f.exists()) {
            WatchInfo.update(a, "error", "No update on the watch. Send it again from the phone.");
            return false;
        }
        if (!a.getPackageManager().canRequestPackageInstalls()) {
            try {
                a.startActivity(new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                        Uri.parse("package:" + a.getPackageName())));
                WatchInfo.update(a, "installing", "Allow installs from JASPER on the watch, then go back.");
                return true;
            } catch (ActivityNotFoundException e) {
                // no such setting on this watch: let the installer itself ask
            }
        }
        new Thread(() -> commit(a.getApplicationContext(), f)).start();
        return false;
    }

    /** Starts the install. Blocks; call off the main thread. Asks for no tap when Android allows that (see below). */
    static void commit(Context c, File f) {
        WatchInfo.update(c, "installing", "Installing on the watch...");
        PackageInstaller pi = c.getPackageManager().getPackageInstaller();
        PackageInstaller.SessionParams params = new PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL);
        params.setAppPackageName(c.getPackageName());
        params.setSize(f.length());
        // Auto-update: since this app installed its own last update, Android 12+ can update it with no tap.
        // If Android still wants one, the receiver puts up a "tap to install" notification instead.
        if (Build.VERSION.SDK_INT >= 31) params.setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED);
        try {
            int id = pi.createSession(params);
            try (PackageInstaller.Session s = pi.openSession(id)) {
                try (InputStream in = new FileInputStream(f); OutputStream out = s.openWrite("base.apk", 0, f.length())) {
                    byte[] buf = new byte[65536];
                    int r;
                    while ((r = in.read(buf)) > 0) out.write(buf, 0, r);
                    s.fsync(out);
                }
                Intent done = new Intent(c, InstallReceiver.class);
                // mutable: Android adds the status and, when it needs you, the Install screen to this intent
                PendingIntent cb = PendingIntent.getBroadcast(c, 2, done,
                        PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_MUTABLE);
                s.commit(cb.getIntentSender());
            }
        } catch (Exception e) {
            WatchInfo.update(c, "error", "The watch couldn't start the install: " + e.getClass().getSimpleName()
                    + (e.getMessage() == null ? "" : " " + e.getMessage()));
        }
    }
}
