package com.djbellanger.jasper;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.pm.PackageManager;
import android.content.pm.ServiceInfo;
import android.media.AudioFormat;
import android.media.AudioManager;
import android.media.AudioRecord;
import android.media.MediaRecorder;
import android.os.BatteryManager;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.SystemClock;

import org.json.JSONArray;
import org.json.JSONObject;
import org.vosk.LibVosk;
import org.vosk.LogLevel;
import org.vosk.Model;
import org.vosk.Recognizer;

/** Listens for "Hey Jasper" with Vosk, offline, and opens the assistant panel. A foreground service with a
 *  notification and Pause / Stop buttons. Audio is never saved or sent. Spec: docs/DESIGN.md, "Wake word". */
public class WakeService extends Service {
    static final String PAUSE = "pause", RESUME = "resume", STOP = "stop";
    private static final String CHANNEL = "listening";
    private static final int NOTE_ID = 7;
    private static final int RATE = 16000;
    private static final long COOLDOWN_MS = 3000;
    // Vosk only knows these. "[unk]" soaks up every other sound, so ordinary talk can't be bent into a wake.
    private static final String GRAMMAR = "[\"hey jasper\", \"okay jasper\", \"[unk]\"]";

    static volatile boolean running;
    static volatile String status = "";
    static volatile String lastHeard = "";   // the last "hey"/"jasper" it picked up and how sure, for the settings screen

    private final Handler main = new Handler(Looper.getMainLooper());
    private volatile boolean alive, paused;
    private Thread loop;
    private long lastWake, lastCheck;
    private String blockedWhy;
    private String shown;

    /** Starts listening if it's turned on and ready. Call from the app while it's on screen: Android only lets
     *  a microphone service start then. */
    static void start(Context c) {
        if ("off".equals(Wake.mode(c)) || !Wake.modelReady(c)) return;
        if (c.checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) return;
        try {
            c.startForegroundService(new Intent(c, WakeService.class));
        } catch (Exception ignored) { }
    }

    static void stop(Context c) {
        c.stopService(new Intent(c, WakeService.class));
    }

    @Override
    public IBinder onBind(Intent i) {
        return null;
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        String a = intent == null ? null : intent.getAction();
        if (STOP.equals(a)) {
            Wake.setMode(this, "off");
            stopSelf();
            return START_NOT_STICKY;
        }
        if (PAUSE.equals(a)) paused = true;
        if (RESUME.equals(a)) paused = false;
        try {
            if (Build.VERSION.SDK_INT >= 29) {
                startForeground(NOTE_ID, note(status), ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE);
            } else {
                startForeground(NOTE_ID, note(status));
            }
        } catch (Exception e) {
            // Android won't start a microphone service from the background; the app starts it next time it opens
            stopSelf();
            return START_NOT_STICKY;
        }
        running = true;
        if (loop == null) {
            alive = true;
            loop = new Thread(this::listen, "jasper-wake");
            loop.start();
        }
        shown = null;
        setStatus(status);
        return START_NOT_STICKY;
    }

    @Override
    public void onDestroy() {
        alive = false;
        running = false;
        status = "";
        if (loop != null) loop.interrupt();
        loop = null;
        super.onDestroy();
    }

    // ----- notification

    private Notification note(String text) {
        NotificationManager nm = getSystemService(NotificationManager.class);
        if (nm != null && nm.getNotificationChannel(CHANNEL) == null) {
            NotificationChannel ch = new NotificationChannel(CHANNEL, "Hey Jasper listening", NotificationManager.IMPORTANCE_LOW);
            ch.setShowBadge(false);
            nm.createNotificationChannel(ch);
        }
        int flags = PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT;
        PendingIntent open = PendingIntent.getActivity(this, 0,
                new Intent(this, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK), flags);
        PendingIntent toggle = PendingIntent.getService(this, 1,
                new Intent(this, WakeService.class).setAction(paused ? RESUME : PAUSE), flags);
        PendingIntent stop = PendingIntent.getService(this, 2,
                new Intent(this, WakeService.class).setAction(STOP), flags);
        return new Notification.Builder(this, CHANNEL)
                .setSmallIcon(R.drawable.ic_listen)
                .setContentTitle(paused ? "JASPER is paused" : "JASPER is listening")
                .setContentText(text == null || text.isEmpty() ? "Say “Hey Jasper”" : text)
                .setContentIntent(open)
                .setOngoing(true)
                .setShowWhen(false)
                .addAction(new Notification.Action.Builder(null, paused ? "Resume" : "Pause", toggle).build())
                .addAction(new Notification.Action.Builder(null, "Stop", stop).build())
                .build();
    }

    private void setStatus(String s) {
        status = s;
        String key = s + paused;
        if (key.equals(shown)) return;
        shown = key;
        NotificationManager nm = getSystemService(NotificationManager.class);
        if (nm != null && running) nm.notify(NOTE_ID, note(s));
    }

    // ----- when not to listen

    /** Why the mic should be off right now, or null to listen. Cheap checks every time, the rest once a second. */
    private String blocked() {
        if (paused) return "Paused. Tap Resume to listen again.";
        if (Wake.held) return "The panel is open";
        long now = SystemClock.elapsedRealtime();
        if (now - lastCheck < 1000) return blockedWhy;
        lastCheck = now;
        blockedWhy = slowChecks();
        return blockedWhy;
    }

    private String slowChecks() {
        String mode = Wake.mode(this);
        if ("off".equals(mode)) {
            main.post(this::stopSelf);
            return "Off";
        }
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            return "Needs the microphone. Open JASPER.";
        }
        AudioManager am = getSystemService(AudioManager.class);
        if (am != null && am.getMode() != AudioManager.MODE_NORMAL) return "Paused during a call";
        if ("charging".equals(mode) && !charging()) return "Waiting for the charger";
        return null;
    }

    private boolean charging() {
        Intent b = registerReceiver(null, new IntentFilter(Intent.ACTION_BATTERY_CHANGED));
        return b != null && b.getIntExtra(BatteryManager.EXTRA_PLUGGED, 0) != 0;
    }

    // ----- the listener

    @SuppressLint("MissingPermission")   // checked in blocked() before every open
    private AudioRecord openMic() {
        int min = AudioRecord.getMinBufferSize(RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT);
        try {
            AudioRecord r = new AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, RATE,
                    AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, Math.max(min, RATE));
            if (r.getState() != AudioRecord.STATE_INITIALIZED) {
                r.release();
                return null;
            }
            r.startRecording();
            return r;
        } catch (Exception e) {
            return null;
        }
    }

    private static void closeMic(AudioRecord r) {
        if (r == null) return;
        try {
            r.stop();
        } catch (Exception ignored) { }
        r.release();
    }

    private void listen() {
        Model model = null;
        Recognizer rec = null;
        AudioRecord mic = null;
        try {
            setStatus("Getting ready...");
            LibVosk.setLogLevel(LogLevel.WARNINGS);
            model = new Model(Wake.modelDir(this).getPath());
            rec = new Recognizer(model, RATE, GRAMMAR);
            rec.setWords(true);
            short[] buf = new short[RATE / 10];   // 0.1 s
            while (alive) {
                String why = blocked();
                if (why != null) {
                    if (mic != null) {
                        closeMic(mic);
                        mic = null;
                        rec.reset();
                    }
                    setStatus(why);
                    Thread.sleep(300);
                    continue;
                }
                if (mic == null) {
                    mic = openMic();
                    if (mic == null) {
                        setStatus("Can't use the microphone right now");
                        Thread.sleep(2000);
                        continue;
                    }
                    rec.reset();
                }
                setStatus("Say “Hey Jasper”");
                int n = mic.read(buf, 0, buf.length);
                if (n <= 0) continue;
                long now = SystemClock.elapsedRealtime();
                if (now < Wake.quietUntil || now - lastWake < COOLDOWN_MS) {
                    rec.reset();   // JASPER is talking, or it just woke: drop what's heard
                    continue;
                }
                if (rec.acceptWaveForm(buf, n)) {
                    check(rec.getResult());
                } else if (startsWithWake(field(rec.getPartialResult(), "partial"))) {
                    check(rec.getFinalResult());   // don't wait for the end of the sentence
                }
            }
        } catch (InterruptedException ignored) {
            // stopping
        } catch (Throwable e) {
            setStatus("Stopped: " + e.getClass().getSimpleName());
        } finally {
            closeMic(mic);
            if (rec != null) rec.close();
            if (model != null) model.close();
        }
    }

    private static String field(String json, String key) {
        try {
            return new JSONObject(json).optString(key, "");
        } catch (Exception e) {
            return "";
        }
    }

    private static boolean startsWithWake(String s) {
        return s.startsWith("hey jasper") || s.startsWith("okay jasper");
    }

    /** A wake only if "hey"/"okay" is the first thing said (nothing before it, not even "[unk]"), "jasper" comes
     *  right after, and Vosk is sure enough of both. */
    private void check(String json) {
        try {
            JSONArray words = new JSONObject(json).optJSONArray("result");
            if (words == null || words.length() < 2) return;
            JSONObject a = words.getJSONObject(0), b = words.getJSONObject(1);
            String w0 = a.optString("word"), w1 = b.optString("word");
            lastHeard = w0 + " " + w1 + " (" + Math.round(Math.min(a.optDouble("conf", 0), b.optDouble("conf", 0)) * 100)
                    + "% sure, " + new java.text.SimpleDateFormat("h:mm a", java.util.Locale.US).format(new java.util.Date()) + ")";
            if (!("hey".equals(w0) || "okay".equals(w0)) || !"jasper".equals(w1)) return;
            double need = Wake.threshold(this);
            if (a.optDouble("conf", 0) < need || b.optDouble("conf", 0) < need) return;
        } catch (Exception e) {
            return;
        }
        lastWake = SystemClock.elapsedRealtime();
        Wake.countWake(this);
        main.post(() -> {
            if (!VoiceService.open(true)) setStatus("Make JASPER your phone's assistant to use Hey Jasper");
        });
    }
}
