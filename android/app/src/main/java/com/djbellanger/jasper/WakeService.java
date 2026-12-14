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

import com.k2fsa.sherpa.onnx.FeatureConfig;
import com.k2fsa.sherpa.onnx.KeywordSpotter;
import com.k2fsa.sherpa.onnx.KeywordSpotterConfig;
import com.k2fsa.sherpa.onnx.OnlineModelConfig;
import com.k2fsa.sherpa.onnx.OnlineStream;
import com.k2fsa.sherpa.onnx.OnlineTransducerModelConfig;

/** Listens for "Hey Jasper" with a keyword spotter (sherpa-onnx), offline, and opens the assistant panel. A foreground service with a
 *  notification and Pause / Stop buttons. Audio is never saved or sent. Spec: docs/DESIGN.md, "Wake word". */
public class WakeService extends Service {
    static final String PAUSE = "pause", RESUME = "resume", STOP = "stop";
    private static final String CHANNEL = "listening";
    private static final int NOTE_ID = 7;
    private static final int RATE = 16000;
    private static final long COOLDOWN_MS = 3000;

    static volatile boolean running;
    static volatile String status = "";
    static volatile String lastHeard = "";   // the last wake phrase it caught and when, for the settings screen
    static volatile int level;               // mic level 0-100, so the settings screen shows it hears you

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

    /** The keyword spotter, from the model in assets/kws. Sensitivity sets how easily it fires. */
    private KeywordSpotter makeSpotter() {
        OnlineTransducerModelConfig t = new OnlineTransducerModelConfig();
        t.setEncoder("kws/encoder.int8.onnx");
        t.setDecoder("kws/decoder.int8.onnx");
        t.setJoiner("kws/joiner.int8.onnx");
        OnlineModelConfig m = new OnlineModelConfig();
        m.setTransducer(t);
        m.setTokens("kws/tokens.txt");
        m.setNumThreads(1);
        m.setProvider("cpu");
        FeatureConfig f = new FeatureConfig();
        f.setSampleRate(RATE);
        f.setFeatureDim(80);
        KeywordSpotterConfig c = new KeywordSpotterConfig();
        c.setFeatConfig(f);
        c.setModelConfig(m);
        c.setKeywordsFile("kws/keywords.txt");
        float[] k = Wake.spotter(this);
        c.setKeywordsScore(k[0]);
        c.setKeywordsThreshold(k[1]);
        c.setNumTrailingBlanks(1);
        c.setMaxActivePaths(4);
        return new KeywordSpotter(getAssets(), c);
    }

    private void listen() {
        KeywordSpotter kws = null;
        OnlineStream stream = null;
        AudioRecord mic = null;
        try {
            setStatus("Getting ready...");
            kws = makeSpotter();
            stream = kws.createStream("");
            short[] buf = new short[RATE / 10];   // 0.1 s
            float[] samples = new float[buf.length];
            boolean skipping = false;
            while (alive) {
                String why = blocked();
                if (why != null) {
                    if (mic != null) {
                        closeMic(mic);
                        mic = null;
                        kws.reset(stream);
                    }
                    level = 0;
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
                    kws.reset(stream);
                }
                setStatus("Say \u201cHey Jasper\u201d");
                int n = mic.read(buf, 0, buf.length);
                if (n <= 0) continue;
                double sum = 0;
                for (int i = 0; i < n; i++) {
                    samples[i] = buf[i] / 32768f;
                    sum += samples[i] * samples[i];
                }
                double db = 10 * Math.log10(sum / n + 1e-10);   // about -90 (silence) to 0 (loudest)
                level = (int) Math.max(0, Math.min(100, (db + 65) * 2));
                long now = SystemClock.elapsedRealtime();
                if (now < Wake.quietUntil || now - lastWake < COOLDOWN_MS) {
                    skipping = true;   // JASPER is talking, or it just woke: don't listen to this
                    continue;
                }
                if (skipping) {
                    kws.reset(stream);
                    skipping = false;
                }
                stream.acceptWaveform(n == samples.length ? samples : java.util.Arrays.copyOf(samples, n), RATE);
                while (kws.isReady(stream)) {
                    kws.decode(stream);
                    String k = kws.getResult(stream).getKeyword();
                    if (k != null && !k.isEmpty()) {
                        kws.reset(stream);
                        woke(k);
                    }
                }
            }
        } catch (InterruptedException ignored) {
            // stopping
        } catch (Throwable e) {
            setStatus("Stopped: " + e.getClass().getSimpleName() + (e.getMessage() == null ? "" : ": " + e.getMessage()));
        } finally {
            closeMic(mic);
            level = 0;
            if (stream != null) stream.release();
            if (kws != null) kws.release();
        }
    }

    /** The spotter heard a wake phrase: count it and open the panel. */
    private void woke(String keyword) {
        lastHeard = keyword.toLowerCase(java.util.Locale.US).replace('_', ' ') + " at "
                + new java.text.SimpleDateFormat("h:mm:ss a", java.util.Locale.US).format(new java.util.Date());
        lastWake = SystemClock.elapsedRealtime();
        Wake.countWake(this);
        main.post(() -> {
            if (!VoiceService.open(true)) setStatus("Make JASPER your phone's assistant to use Hey Jasper");
        });
    }
}
