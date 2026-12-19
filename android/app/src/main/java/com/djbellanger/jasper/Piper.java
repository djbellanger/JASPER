package com.djbellanger.jasper;

import android.content.Context;
import android.media.AudioAttributes;
import android.media.AudioFormat;
import android.media.AudioTrack;
import android.speech.tts.UtteranceProgressListener;

import com.k2fsa.sherpa.onnx.OfflineTts;
import com.k2fsa.sherpa.onnx.OfflineTtsConfig;
import com.k2fsa.sherpa.onnx.OfflineTtsModelConfig;
import com.k2fsa.sherpa.onnx.OfflineTtsVitsModelConfig;

import org.apache.commons.compress.archivers.tar.TarArchiveEntry;
import org.apache.commons.compress.archivers.tar.TarArchiveInputStream;
import org.apache.commons.compress.compressors.bzip2.BZip2CompressorInputStream;

import java.io.BufferedInputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** JASPER's ten Piper voices on the phone: the same voices, in the same order, as on the Pi (jasper/speaker.py
 *  VOICES), so "use voice 9" sounds the same everywhere. They run offline through sherpa-onnx. Each voice
 *  downloads the first time it's picked (about 65 MB), then stays in the app's files. Spec: docs/DESIGN.md,
 *  "Voices". */
final class Piper {
    /** number - 1: name, language, quality, what it sounds like. Keep in step with jasper/speaker.py. */
    static final String[][] VOICES = {
            {"alan", "en_GB", "low", "British man"},
            {"ryan", "en_US", "low", "American man"},
            {"lessac", "en_US", "low", "American woman"},
            {"amy", "en_US", "low", "American woman, brighter"},
            {"joe", "en_US", "medium", "American man, deeper"},
            {"kristin", "en_US", "medium", "American woman, calm"},
            {"northern_english_male", "en_GB", "medium", "Northern English man"},
            {"jenny_dioco", "en_GB", "medium", "British woman"},
            {"cori", "en_GB", "medium", "British woman, clear"},
            {"danny", "en_US", "low", "American man, quick"},
    };
    static final int COUNT = VOICES.length;
    private static final String URL_FMT = "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/vits-piper-%s.tar.bz2";

    private static final ExecutorService talk = Executors.newSingleThreadExecutor();
    private static final ExecutorService fetcher = Executors.newSingleThreadExecutor();
    private static volatile int turn;           // bumped by stop() and each new answer: older sound stops
    private static OfflineTts tts;              // the loaded voice, kept so the next answer starts quickly
    private static int ttsFor;
    static volatile int getting;                // the voice downloading now, or 0
    static volatile int percent;

    private Piper() { }

    static String describe(int n) { return VOICES[n - 1][3]; }

    private static String id(int n) {
        String[] v = VOICES[n - 1];
        return v[1] + "-" + v[0] + "-" + v[2];
    }

    private static File root(Context c) { return new File(c.getFilesDir(), "voices"); }

    private static File dir(Context c, int n) { return new File(root(c), id(n)); }

    private static File espeak(Context c) { return new File(root(c), "espeak-ng-data"); }

    /** Voice n is downloaded and ready to use offline. */
    static boolean have(Context c, int n) {
        if (n < 1 || n > COUNT) return false;
        File d = dir(c, n);
        return new File(d, id(n) + ".onnx").isFile() && new File(d, "tokens.txt").isFile()
                && new File(espeak(c), "phontab").isFile();
    }

    /** Downloads voice n in the background, one voice at a time. Quiet if it fails: the next pick tries again. */
    static void fetch(Context c, int n) {
        Context app = c.getApplicationContext();
        if (n < 1 || n > COUNT || have(app, n) || getting == n) return;
        fetcher.execute(() -> {
            if (have(app, n)) return;
            getting = n;
            percent = 0;
            try {
                download(app, n);
            } catch (Exception ignored) {
                // no internet, or the download broke: nothing half-done is kept
            } finally {
                getting = 0;
            }
        });
    }

    /** Streams the voice's archive and unpacks just what's needed: the model, tokens.txt and (once, shared by
     *  every voice) espeak-ng-data. Files land in a temporary folder and move into place when complete. */
    private static void download(Context c, int n) throws Exception {
        File out = dir(c, n), tmp = new File(root(c), id(n) + ".part");
        File sharedTmp = new File(root(c), "espeak-ng-data.part");
        deleteAll(tmp);
        deleteAll(sharedTmp);
        boolean needEspeak = !new File(espeak(c), "phontab").isFile();
        HttpURLConnection h = (HttpURLConnection) new URL(String.format(URL_FMT, id(n))).openConnection();
        h.setConnectTimeout(15000);
        h.setReadTimeout(30000);
        long size = h.getContentLengthLong();
        String top = "vits-piper-" + id(n) + "/";
        try (Counting counted = new Counting(new BufferedInputStream(h.getInputStream()), size);
             TarArchiveInputStream tar = new TarArchiveInputStream(new BZip2CompressorInputStream(counted))) {
            TarArchiveEntry e;
            while ((e = tar.getNextEntry()) != null) {
                String name = e.getName();
                if (!name.startsWith(top) || e.isDirectory() || name.contains("..")) continue;
                String rest = name.substring(top.length());
                File dest;
                if (rest.startsWith("espeak-ng-data/")) {
                    if (!needEspeak) continue;
                    dest = new File(sharedTmp, rest.substring("espeak-ng-data/".length()));
                } else if (rest.equals(id(n) + ".onnx") || rest.equals("tokens.txt")) {
                    dest = new File(tmp, rest);
                } else {
                    continue;
                }
                File parent = dest.getParentFile();
                if (parent != null && !parent.isDirectory() && !parent.mkdirs()) throw new Exception("can't write");
                try (OutputStream o = new FileOutputStream(dest)) {
                    byte[] buf = new byte[65536];
                    int k;
                    while ((k = tar.read(buf)) > 0) o.write(buf, 0, k);
                }
            }
        } finally {
            h.disconnect();
        }
        if (!new File(tmp, id(n) + ".onnx").isFile() || !new File(tmp, "tokens.txt").isFile())
            throw new Exception("incomplete");
        if (needEspeak) {
            if (!new File(sharedTmp, "phontab").isFile()) throw new Exception("incomplete");
            deleteAll(espeak(c));
            if (!sharedTmp.renameTo(espeak(c))) throw new Exception("can't move");
        }
        deleteAll(out);
        if (!tmp.renameTo(out)) throw new Exception("can't move");
    }

    /** Says text in voice n, sentence by sentence as each is ready. l hears onStart, then onDone (or onStop
     *  when stop() or a newer answer cut it off, onError if it couldn't speak). */
    static void speak(Context c, int n, String text, UtteranceProgressListener l) {
        Context app = c.getApplicationContext();
        int mine = ++turn;
        talk.execute(() -> {
            if (mine != turn) { if (l != null) l.onStop("jasper", false); return; }
            AudioTrack track = null;
            try {
                OfflineTts t = load(app, n);
                int rate = t.sampleRate();
                int min = AudioTrack.getMinBufferSize(rate, AudioFormat.CHANNEL_OUT_MONO, AudioFormat.ENCODING_PCM_FLOAT);
                track = new AudioTrack.Builder()
                        .setAudioAttributes(new AudioAttributes.Builder()
                                .setUsage(AudioAttributes.USAGE_MEDIA)          // the music stream, like the phone's own voice
                                .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
                        .setAudioFormat(new AudioFormat.Builder().setSampleRate(rate)
                                .setEncoding(AudioFormat.ENCODING_PCM_FLOAT)
                                .setChannelMask(AudioFormat.CHANNEL_OUT_MONO).build())
                        .setBufferSizeInBytes(Math.max(min, rate))   // a quarter second (4 bytes a sample)
                        .setTransferMode(AudioTrack.MODE_STREAM).build();
                track.play();
                final AudioTrack tr = track;
                final long[] frames = {0};
                for (String piece : pieces(text)) {
                    if (mine != turn) break;
                    t.generateWithCallback(piece, 0, 1.0f, samples -> {
                        if (mine != turn) return 0;                  // stopped: don't make the rest
                        if (frames[0] == 0 && l != null) l.onStart("jasper");   // the words show as he starts
                        tr.write(samples, 0, samples.length, AudioTrack.WRITE_BLOCKING);
                        frames[0] += samples.length;
                        return mine == turn ? 1 : 0;
                    });
                }
                // let what's already sent finish playing (or stop at once if cut off)
                while (mine == turn && (tr.getPlaybackHeadPosition() & 0xffffffffL) < frames[0]
                        && tr.getPlayState() == AudioTrack.PLAYSTATE_PLAYING) {
                    Thread.sleep(20);
                }
                if (l != null) {
                    if (mine == turn) l.onDone("jasper");
                    else l.onStop("jasper", true);
                }
            } catch (Throwable e) {
                if (l != null) l.onError("jasper");
            } finally {
                if (track != null) {
                    try { track.pause(); track.flush(); track.release(); } catch (Exception ignored) { }
                }
            }
        });
    }

    /** Stops talking now. */
    static void stop() { turn++; }

    /** Loads voice n now, if it's here, so the next answer starts without waiting for it. */
    static void warm(Context c, int n) {
        Context app = c.getApplicationContext();
        if (!have(app, n) || (tts != null && ttsFor == n)) return;
        talk.execute(() -> {
            try { load(app, n); } catch (Throwable ignored) { }
        });
    }

    /** The pieces to make one after another. A whole first sentence is made before any sound comes out, so a
     *  long one is cut at its first comma (the comma's pause is there either way). Same as jasper/speaker.py. */
    static String[] pieces(String text) {
        text = text.trim().replaceAll("\\s+", " ");
        int end = text.length();
        for (String mark : new String[]{". ", "? ", "! "}) {
            int i = text.indexOf(mark);
            if (i >= 0) end = Math.min(end, i);
        }
        int comma = text.indexOf(", ");
        if (comma > 0 && comma < end && words(text.substring(0, end)) > 6 && words(text.substring(0, comma)) >= 2)
            return new String[]{text.substring(0, comma + 1), text.substring(comma + 2)};
        return new String[]{text};
    }

    private static int words(String s) { return s.trim().isEmpty() ? 0 : s.trim().split(" ").length; }

    private static OfflineTts load(Context c, int n) {
        if (tts != null && ttsFor == n) return tts;
        if (tts != null) { tts.release(); tts = null; }
        File d = dir(c, n);
        OfflineTtsVitsModelConfig v = new OfflineTtsVitsModelConfig();
        v.setModel(new File(d, id(n) + ".onnx").getAbsolutePath());
        v.setTokens(new File(d, "tokens.txt").getAbsolutePath());
        v.setDataDir(espeak(c).getAbsolutePath());
        OfflineTtsModelConfig m = new OfflineTtsModelConfig();
        m.setVits(v);
        m.setNumThreads(2);
        m.setProvider("cpu");
        OfflineTtsConfig cfg = new OfflineTtsConfig();
        cfg.setModel(m);
        cfg.setMaxNumSentences(1);      // one sentence at a time, so talking starts after the first
        tts = new OfflineTts(null, cfg);
        ttsFor = n;
        return tts;
    }

    private static void deleteAll(File f) {
        File[] kids = f.listFiles();
        if (kids != null) for (File k : kids) deleteAll(k);
        //noinspection ResultOfMethodCallIgnored
        f.delete();
    }

    /** Counts bytes read, for the download's percent. */
    private static final class Counting extends java.io.FilterInputStream {
        private final long size;
        private long done;

        Counting(InputStream in, long size) { super(in); this.size = size; }

        @Override public int read() throws java.io.IOException {
            int b = super.read();
            if (b >= 0) step(1);
            return b;
        }

        @Override public int read(byte[] b, int off, int len) throws java.io.IOException {
            int k = super.read(b, off, len);
            if (k > 0) step(k);
            return k;
        }

        private void step(long k) {
            done += k;
            if (size > 0) percent = (int) Math.min(99, done * 100 / size);
        }
    }
}
