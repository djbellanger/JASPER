package com.djbellanger.jasper.watch;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageInstaller;

/** Android's answer to an install. Opens its Install screen when it needs you, and reports the rest to the phone. */
public class InstallReceiver extends BroadcastReceiver {
    static void notifyTap(Context c, Intent confirm) {
        NotificationManager nm = c.getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel("updates", "Updates", NotificationManager.IMPORTANCE_HIGH));
        PendingIntent pi = PendingIntent.getActivity(c, 3, confirm, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        Notification n = new Notification.Builder(c, "updates")
                .setSmallIcon(android.R.drawable.stat_sys_download_done)
                .setContentTitle("JASPER update")
                .setContentText("Tap to install")
                .setContentIntent(pi)
                .setAutoCancel(true)
                .build();
        try { nm.notify(UpdateService.NOTE_ID, n); } catch (SecurityException ignored) { }
    }

    @Override
    @SuppressWarnings("deprecation")   // getParcelableExtra(name, class) is API 33; this watch app runs on API 30 and up
    public void onReceive(Context c, Intent i) {
        int status = i.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE);
        String msg = i.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE);
        if (status == PackageInstaller.STATUS_PENDING_USER_ACTION) {
            Intent confirm = i.getParcelableExtra(Intent.EXTRA_INTENT);
            if (confirm == null) {
                WatchInfo.update(c, "error", "The watch asked for a tap but showed no Install screen.");
                return;
            }
            confirm.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            WatchInfo.update(c, "installing", "Android wants a tap: tap Install on the watch.");
            // Opens straight away when the app is on screen. When it isn't (an auto-update), Android blocks that,
            // so the notification is the way in.
            notifyTap(c, confirm);
            try { c.startActivity(confirm); } catch (Exception ignored) { }
        } else if (status == PackageInstaller.STATUS_SUCCESS) {
            UpdateService.ready(c).delete();
            WatchInfo.update(c, "installed", "Installed on the watch.");
            WatchInfo.publish(c);
        } else if (status == PackageInstaller.STATUS_FAILURE_ABORTED) {
            WatchInfo.update(c, "error", "Install cancelled on the watch. Tap the update on the watch to try again.");
        } else {
            WatchInfo.update(c, "error", "The watch refused the install (" + status + ")" + (msg == null ? "" : ": " + msg));
        }
    }
}
