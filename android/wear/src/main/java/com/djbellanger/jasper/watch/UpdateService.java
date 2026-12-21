package com.djbellanger.jasper.watch;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.content.pm.Signature;
import android.net.Uri;

import com.google.android.gms.wearable.ChannelClient;
import com.google.android.gms.wearable.Wearable;
import com.google.android.gms.wearable.WearableListenerService;

import java.io.File;
import java.io.FileInputStream;
import java.io.InputStream;
import java.security.MessageDigest;
import java.util.Arrays;

/**
 * Receives a watch update from the phone. The phone opens a channel at /apk/<sha256>
 * and streams the APK. Once it is all here, this checks it (hash, package, signing key, newer build), keeps it as
 * ready.apk and installs it straight away. If Android wants a tap, or installs aren't allowed yet, a notification asks.
 */
public class UpdateService extends WearableListenerService {
    static final int NOTE_ID = 1;

    static File dir(Context c) {
        File d = new File(c.getFilesDir(), "update");
        d.mkdirs();
        return d;
    }

    static File incoming(Context c) { return new File(dir(c), "incoming.apk"); }
    static File ready(Context c) { return new File(dir(c), "ready.apk"); }

    @Override
    public void onChannelOpened(ChannelClient.Channel ch) {
        if (!ch.getPath().startsWith("/apk/")) return;
        File f = incoming(this);
        f.delete();
        WatchInfo.update(this, "receiving", "The watch is receiving the update...");
        Wearable.getChannelClient(this).receiveFile(ch, Uri.fromFile(f), false)
                .addOnFailureListener(e -> WatchInfo.update(this, "error", "The watch couldn't save the update."));
    }

    @Override
    public void onInputClosed(ChannelClient.Channel ch, int reason, int appError) {
        if (!ch.getPath().startsWith("/apk/")) return;
        Wearable.getChannelClient(this).close(ch);
        if (reason != ChannelClient.ChannelCallback.CLOSE_REASON_NORMAL) {
            WatchInfo.update(this, "error", "Sending to the watch was cut off. Keep it near the phone and try again.");
            return;
        }
        String problem = check(this, incoming(this), ch.getPath().substring(5));
        if (problem != null) {
            incoming(this).delete();
            WatchInfo.update(this, "error", problem);
            return;
        }
        File ready = ready(this);
        ready.delete();
        if (!incoming(this).renameTo(ready)) {
            WatchInfo.update(this, "error", "The watch couldn't save the update.");
            return;
        }
        PackageInfo p = getPackageManager().getPackageArchiveInfo(ready.getPath(), 0);
        String v = p == null ? "" : p.versionName + " (build " + p.getLongVersionCode() + ")";
        getSharedPreferences("update", MODE_PRIVATE).edit().putString("ready", v).apply();
        WatchInfo.update(this, "ready", "Update " + v + " is on the watch.");
        if (getPackageManager().canRequestPackageInstalls()) {
            Installer.commit(this, ready);   // auto-update: installs now, or asks for one tap (InstallReceiver)
        } else {
            notifyReady(this, v);   // installs from JASPER not allowed yet: the app walks you through it
        }
    }

    /** Null if the file is a good update for this app, else what is wrong, in words for the phone's screen. */
    static String check(Context c, File f, String sha) {
        try {
            if (!f.exists() || f.length() == 0) return "The update didn't arrive. Try again.";
            if (!sha.equalsIgnoreCase(sha256(f))) return "The update arrived damaged. Try again.";
            PackageManager pm = c.getPackageManager();
            PackageInfo mine = pm.getPackageInfo(c.getPackageName(), PackageManager.GET_SIGNING_CERTIFICATES);
            PackageInfo got = pm.getPackageArchiveInfo(f.getPath(), PackageManager.GET_SIGNING_CERTIFICATES);
            if (got == null) return "That file isn't an app.";
            if (!c.getPackageName().equals(got.packageName)) return "That file isn't the JASPER watch app.";
            if (got.signingInfo != null && mine.signingInfo != null) {
                Signature[] a = mine.signingInfo.getApkContentsSigners(), b = got.signingInfo.getApkContentsSigners();
                if (!Arrays.equals(a, b)) return "That update is signed with a different key.";
            }
            if (got.getLongVersionCode() <= mine.getLongVersionCode())
                return "The watch already has this version or newer.";
            return null;
        } catch (Exception e) {
            return "The watch couldn't check the update.";
        }
    }

    static void notifyReady(Context c, String v) {
        NotificationManager nm = c.getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel("updates", "Updates", NotificationManager.IMPORTANCE_HIGH));
        Intent open = new Intent(c, WatchActivity.class).putExtra("install", true)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        PendingIntent pi = PendingIntent.getActivity(c, 1, open, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        Notification n = new Notification.Builder(c, "updates")
                .setSmallIcon(android.R.drawable.stat_sys_download_done)
                .setContentTitle("JASPER update")
                .setContentText("Tap to install " + v)
                .setContentIntent(pi)
                .setAutoCancel(true)
                .build();
        try { nm.notify(NOTE_ID, n); } catch (SecurityException ignored) { }   // notifications off: the app shows it too
    }

    static String sha256(File f) throws Exception {
        MessageDigest md = MessageDigest.getInstance("SHA-256");
        byte[] buf = new byte[16384];
        try (InputStream in = new FileInputStream(f)) {
            int r;
            while ((r = in.read(buf)) > 0) md.update(buf, 0, r);
        }
        StringBuilder sb = new StringBuilder();
        for (byte b : md.digest()) sb.append(String.format("%02x", b));
        return sb.toString();
    }
}
