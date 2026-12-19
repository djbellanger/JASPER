package com.djbellanger.jasper;

import android.Manifest;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Build;
import android.os.Bundle;
import android.media.AudioManager;
import android.os.Handler;
import android.os.Looper;
import android.speech.RecognitionListener;
import android.speech.RecognizerIntent;
import android.speech.SpeechRecognizer;
import android.speech.tts.TextToSpeech;
import android.speech.tts.UtteranceProgressListener;
import android.service.voice.VoiceInteractionSession;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.Window;
import android.view.WindowInsets;
import android.view.WindowManager;
import android.webkit.JavascriptInterface;
import android.webkit.WebView;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.json.JSONObject;

import java.util.ArrayList;

/** The JASPER panel: opens at the bottom of the screen over any app (long-press power once JASPER is the
 *  phone's assistant). Listens, shows what was heard, answers on screen and out loud, then closes itself. */
public class Panel extends VoiceInteractionSession {
    private static final long CLOSE_AFTER_MS = 6000;

    private final Handler main = new Handler(Looper.getMainLooper());
    private final Runnable autoClose = this::hide;
    private SpeechRecognizer rec;
    private TextToSpeech tts;
    private boolean ttsReady;
    private String ttsPending;   // a reply that came in before text-to-speech finished starting
    private TextView status, heard, reply, again;
    private boolean busy;        // listening or speaking: the first button is Stop
    private boolean wake;        // opened by "Hey Jasper": a wake with nothing said closes quietly
    private static final long WAKE_CLOSE_MS = 4000;
    private FrameLayout frame;   // holds the card, and the intro on top when it plays
    private WebView intro;       // "introduce yourself": full-screen animation (assets/intro.html)
    private Portal portal;       // glowing border around the whole screen while JASPER is on
    // The phone's speech recognizer beeps when it starts and stops listening, and Android has no switch for
    // it. Until JASPER has its own sounds, we mute these streams around it, and only the ones we muted.
    private static final int[] BEEP_STREAMS = {AudioManager.STREAM_MUSIC, AudioManager.STREAM_NOTIFICATION,
            AudioManager.STREAM_SYSTEM};
    private final java.util.List<Integer> mutedByUs = new java.util.ArrayList<>();
    private final Runnable unmute = this::unmuteBeeps;

    Panel(Context c) {
        super(c);
    }

    static boolean speakOn(Context c) {
        return c.getSharedPreferences("jasper", Context.MODE_PRIVATE).getBoolean("speak", true);
    }

    @Override
    public void onCreate() {
        super.onCreate();
        edgeToEdge();
        Actions.watchTorch(getContext().getApplicationContext());
        restoreSound(getContext());
        tts = new TextToSpeech(getContext(), s -> main.post(() -> {
            ttsReady = s == TextToSpeech.SUCCESS;
            if (ttsReady) Voices.ready(tts);
            if (ttsPending != null) {
                if (ttsReady) Voices.speak(getContext(), tts, ttsPending);
                else { busy(false); main.postDelayed(autoClose, CLOSE_AFTER_MS); }
                ttsPending = null;
            }
        }));
        Voices.listen(tts, new UtteranceProgressListener() {
            @Override public void onStart(String id) {
                Wake.talking();
                main.post(() -> { showHeld(); busy(true); glow(Portal.SPEAKING); });
            }
            @Override public void onDone(String id) {
                Wake.doneTalking();
                main.post(() -> {
                    showHeld();
                    busy(false);
                    glow(Portal.OFF);
                    if (intro == null) main.postDelayed(autoClose, 2500);   // the intro closes itself
                });
            }
            @Override public void onError(String id) {
                Wake.doneTalking();
                main.post(() -> { showHeld(); busy(false); });
                main.postDelayed(autoClose, CLOSE_AFTER_MS);
            }
            @Override public void onStop(String id, boolean interrupted) { Wake.doneTalking(); }
        });
    }

    /** The panel's window reaches the physical edge of the screen, behind the status bar, navigation bar and
     *  camera cutout, so the portal border runs all the way round. The card still keeps clear of the bars. */
    private void edgeToEdge() {
        Window w = getWindow() == null ? null : getWindow().getWindow();
        if (w == null) return;
        w.addFlags(WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN | WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS);
        w.setStatusBarColor(android.graphics.Color.TRANSPARENT);
        w.setNavigationBarColor(android.graphics.Color.TRANSPARENT);
        if (Build.VERSION.SDK_INT >= 30) w.setDecorFitsSystemWindows(false);
        if (Build.VERSION.SDK_INT >= 28) {
            WindowManager.LayoutParams lp = w.getAttributes();
            lp.layoutInDisplayCutoutMode = Build.VERSION.SDK_INT >= 30
                    ? WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_ALWAYS
                    : WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
            w.setAttributes(lp);
        }
    }

    private int dp(float v) {
        return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, getContext().getResources().getDisplayMetrics());
    }

    private TextView text(float sp, int color, boolean bold) {
        TextView t = new TextView(getContext());
        t.setTextSize(TypedValue.COMPLEX_UNIT_SP, sp);
        t.setTextColor(color);
        t.setTypeface(Typeface.create("sans-serif", bold ? Typeface.BOLD : Typeface.NORMAL));
        t.setLineSpacing(0, 1.15f);
        return t;
    }

    /** Sets a line's text and hides it when empty, so the card has no gaps. */
    private static void set(TextView t, CharSequence s) {
        t.setText(s);
        t.setVisibility(s == null || s.length() == 0 ? View.GONE : View.VISIBLE);
    }

    private static GradientDrawable shape(int fill, int stroke, int strokeW, float radius) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(fill);
        if (strokeW > 0) g.setStroke(strokeW, stroke);
        g.setCornerRadius(radius);
        return g;
    }

    /** A pill button. main = filled with the accent color. */
    private TextView button(String label, boolean main) {
        TextView b = text(15, main ? Look.BG : Look.INK, true);
        b.setText(label);
        b.setGravity(Gravity.CENTER);
        b.setMinHeight(dp(46));
        b.setPadding(dp(10), dp(10), dp(10), dp(10));
        b.setBackground(main ? shape(Look.ACCENT, 0, 0, dp(23)) : shape(0, Look.LINE, dp(1), dp(23)));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1);
        lp.setMargins(dp(5), 0, dp(5), 0);
        b.setLayoutParams(lp);
        return b;
    }

    @Override
    public View onCreateContentView() {
        FrameLayout root = new FrameLayout(getContext());
        root.setOnClickListener(v -> hide());   // tap outside the panel to close
        // Keep the card well above the gesture bar / navigation buttons
        root.setPadding(0, 0, 0, dp(60));
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            root.setOnApplyWindowInsetsListener((v, insets) -> {
                android.graphics.Insets i = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.ime());
                v.setPadding(i.left, i.top, i.right, i.bottom + dp(12));
                return insets;
            });
        }

        // A floating card, like the app: rounded, inset from the edges
        LinearLayout panel = new LinearLayout(getContext());
        panel.setOrientation(LinearLayout.VERTICAL);
        panel.setPadding(dp(20), dp(16), dp(20), dp(18));
        panel.setBackground(shape(Look.PANEL, Look.LINE, dp(1), dp(28)));
        panel.setElevation(dp(12));
        panel.setClickable(true);   // taps on the card don't close it
        panel.setOnClickListener(v -> main.removeCallbacks(autoClose));

        // Header: J mark, name, status on the right
        LinearLayout head = new LinearLayout(getContext());
        head.setOrientation(LinearLayout.HORIZONTAL);
        head.setGravity(Gravity.CENTER_VERTICAL);
        TextView mark = text(15, Look.INK, true);
        mark.setText("J");
        mark.setGravity(Gravity.CENTER);
        mark.setBackground(shape(Look.BG, Look.ACCENT, dp(2), dp(14)));
        head.addView(mark, new LinearLayout.LayoutParams(dp(28), dp(28)));
        TextView name = text(14, Look.ACCENT, true);
        name.setText("JASPER");
        name.setTypeface(Typeface.MONOSPACE, Typeface.BOLD);
        name.setLetterSpacing(0.14f);
        LinearLayout.LayoutParams np = new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1);
        np.setMargins(dp(10), 0, 0, 0);
        head.addView(name, np);
        status = text(14, Look.ACCENT, false);
        head.addView(status);

        heard = text(16, Look.MID, false);
        heard.setPadding(0, dp(14), 0, 0);
        reply = text(20, Look.INK, false);
        reply.setPadding(0, dp(8), 0, 0);

        LinearLayout row = new LinearLayout(getContext());
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setPadding(0, dp(18), 0, 0);
        again = button("Talk again", true);
        again.setOnClickListener(v -> {
            if (busy) {
                stop();
            } else {
                wake = false;   // you asked this time
                listen();
            }
        });
        TextView open = button("Open app", false);
        open.setOnClickListener(v -> {
            Intent i = new Intent(getContext(), MainActivity.class)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
            startAssistantActivity(i);
            hide();
        });
        TextView close = button("Close", false);
        close.setOnClickListener(v -> hide());
        row.addView(again);
        row.addView(open);
        row.addView(close);

        panel.addView(head);
        panel.addView(heard);
        panel.addView(reply);
        panel.addView(row);

        FrameLayout.LayoutParams lp = new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT,
                FrameLayout.LayoutParams.WRAP_CONTENT, Gravity.BOTTOM);
        lp.setMargins(dp(12), 0, dp(12), dp(12));
        root.addView(panel, lp);
        frame = new FrameLayout(getContext());
        frame.addView(root, new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT,
                FrameLayout.LayoutParams.MATCH_PARENT));
        portal = new Portal(getContext());
        frame.addView(portal, new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT,
                FrameLayout.LayoutParams.MATCH_PARENT));
        return frame;
    }

    @Override
    public void onShow(Bundle args, int showFlags) {
        Voices.sync(getContext());      // a voice picked on a Pi, ready by the time JASPER answers
        super.onShow(args, showFlags);
        wake = args != null && args.getBoolean("wake");
        Wake.held = true;   // "Hey Jasper" lets go of the mic while the panel listens
        set(heard, "");
        set(reply, "");
        listen();
    }

    @Override
    public void onHide() {
        main.removeCallbacks(autoClose);
        stopListening();
        Voices.stop(tts);
        dropHeld();
        Wake.doneTalking();
        Wake.held = false;
        hideIntro();
        if (portal != null) portal.stop();
        super.onHide();
    }

    @Override
    public void onDestroy() {
        Wake.held = false;
        unmuteBeeps();
        stopListening();
        if (tts != null) { Voices.gone(tts); tts.shutdown(); }
        super.onDestroy();
    }

    private void stopListening() {
        if (rec != null) {
            rec.cancel();
            rec.destroy();
            rec = null;
            unmuteSoon();
        }
    }

    private void muteBeeps() {
        main.removeCallbacks(unmute);
        AudioManager am = getContext().getSystemService(AudioManager.class);
        if (am == null) return;
        for (int st : BEEP_STREAMS) {
            if (mutedByUs.contains(st)) continue;
            try {
                if (am.isStreamMute(st)) continue;   // already muted by you: leave it alone
                am.adjustStreamVolume(st, AudioManager.ADJUST_MUTE, 0);
                mutedByUs.add(st);
                saveMuted(getContext(), mutedByUs);
            } catch (Exception ignored) {
                // Do Not Disturb can refuse; then that beep just plays
            }
        }
    }

    /** The stop beep comes a moment after listening ends, so wait it out. */
    private void unmuteSoon() {
        main.removeCallbacks(unmute);
        main.postDelayed(unmute, 900);
    }

    private void unmuteBeeps() {
        main.removeCallbacks(unmute);
        AudioManager am = getContext().getSystemService(AudioManager.class);
        if (am == null) return;
        for (int st : mutedByUs) {
            try {
                am.adjustStreamVolume(st, AudioManager.ADJUST_UNMUTE, 0);
            } catch (Exception ignored) { }
        }
        mutedByUs.clear();
        saveMuted(getContext(), mutedByUs);
    }

    private static void saveMuted(Context c, java.util.List<Integer> list) {
        StringBuilder b = new StringBuilder();
        for (int st : list) b.append(st).append(',');
        c.getSharedPreferences("jasper", Context.MODE_PRIVATE).edit().putString("muted_streams", b.toString()).apply();
    }

    /** If JASPER was closed while it had the beeps muted, put the sound back. Called when the app or panel starts. */
    static void restoreSound(Context c) {
        String saved = c.getSharedPreferences("jasper", Context.MODE_PRIVATE).getString("muted_streams", "");
        if (saved.isEmpty()) return;
        AudioManager am = c.getSystemService(AudioManager.class);
        for (String part : saved.split(",")) {
            if (part.isEmpty() || am == null) continue;
            try {
                am.adjustStreamVolume(Integer.parseInt(part), AudioManager.ADJUST_UNMUTE, 0);
            } catch (Exception ignored) { }
        }
        c.getSharedPreferences("jasper", Context.MODE_PRIVATE).edit().remove("muted_streams").apply();
    }

    private void listen() {
        main.removeCallbacks(autoClose);
        Voices.stop(tts);
        dropHeld();
        stopListening();
        busy(false);
        if (getContext().checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            status.setText("I need the microphone.");
            set(reply, "Open the JASPER app and tap \"Make JASPER your phone's assistant\" once.");
            return;
        }
        rec = Listen.make(getContext());
        if (rec == null) {
            status.setText("This phone has no speech recognizer.");
            return;
        }
        status.setText("Listening...");
        busy(true);
        glow(Portal.LISTENING);
        set(heard, "Try \u201cwhat's next\u201d or \u201cnote buy milk\u201d");
        set(reply, "");
        rec.setRecognitionListener(new RecognitionListener() {
            @Override public void onReadyForSpeech(Bundle b) { }
            @Override public void onBeginningOfSpeech() { }
            @Override public void onRmsChanged(float v) { if (portal != null) portal.level(v); }
            @Override public void onBufferReceived(byte[] b) { }
            @Override public void onEndOfSpeech() { status.setText("Thinking..."); glow(Portal.THINKING); }
            @Override public void onEvent(int t, Bundle b) { }
            @Override public void onPartialResults(Bundle b) {
                String s = first(b);
                if (s != null) set(heard, "“" + s + "”");
            }
            @Override public void onResults(Bundle b) {
                String s = first(b);
                stopListening();
                busy(false);
                if (s == null || s.trim().isEmpty()) { didntCatch(); return; }
                set(heard, "“" + s + "”");
                ask(s);
            }
            @Override public void onError(int e) {
                stopListening();
                busy(false);
                didntCatch();
            }
        });
        Intent i = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
        i.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
        i.putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true);
        i.putExtra(RecognizerIntent.EXTRA_CALLING_PACKAGE, getContext().getPackageName());
        muteBeeps();
        rec.startListening(i);
    }

    private static String first(Bundle b) {
        ArrayList<String> r = b == null ? null : b.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION);
        return r == null || r.isEmpty() ? null : r.get(0);
    }

    /** Plays the intro over the whole screen. It calls Intro.done() when it ends or is tapped. */
    private void showIntro() {
        hideIntro();
        if (frame == null) return;
        intro = new WebView(getContext());
        intro.setBackgroundColor(Look.BG);
        intro.getSettings().setJavaScriptEnabled(true);
        intro.addJavascriptInterface(new Object() {
            @JavascriptInterface public void done() { main.post(Panel.this::hide); }
        }, "Intro");
        intro.loadUrl("file:///android_asset/intro.html");
        frame.addView(intro, new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT,
                FrameLayout.LayoutParams.MATCH_PARENT));
        main.postDelayed(autoClose, 15000);   // in case the page never says it's done
    }

    private void hideIntro() {
        if (intro == null) return;
        if (frame != null) frame.removeView(intro);
        intro.destroy();
        intro = null;
    }

    private void glow(int state) {
        if (portal != null) portal.set(state);
    }

    /** Swaps the first button between Stop (listening or speaking) and Talk again. */
    private void busy(boolean b) {
        busy = b;
        if (again != null) again.setText(b ? "Stop" : "Talk again");
    }

    /** Stop button: ends listening without acting on anything, or cuts a spoken reply short. */
    private void stop() {
        main.removeCallbacks(autoClose);
        if (rec != null) {
            stopListening();
            status.setText("");
            set(heard, "");
            set(reply, "Stopped. Tap Talk again.");
        }
        ttsPending = null;
        Voices.stop(tts);
        dropHeld();
        busy(false);
        glow(Portal.OFF);
        main.postDelayed(autoClose, CLOSE_AFTER_MS);
    }

    private void didntCatch() {
        glow(Portal.OFF);
        if (wake) {   // probably woke by mistake: say nothing, save nothing, close soon
            Wake.countEmpty(getContext());
            wake = false;
            status.setText("");
            set(heard, "");
            set(reply, "");
            main.postDelayed(autoClose, WAKE_CLOSE_MS);
            return;
        }
        status.setText("");
        set(reply, "I didn't catch that. Tap Talk again.");
        main.postDelayed(autoClose, CLOSE_AFTER_MS);
    }

    private void ask(String text) {
        status.setText("Thinking...");
        glow(Portal.THINKING);
        Context app = getContext().getApplicationContext();
        new Thread(() -> {
            String json = Brain.ask(app, text, "panel");
            main.post(() -> answer(json));
        }).start();
    }

    /** A spoken answer's words wait for JASPER's voice, so the two arrive together; never longer than this. */
    private static final long VOICE_WAIT_MS = 3000;
    private String held;
    private final Runnable showHeldLate = this::showHeld;

    private void hold(String say) {
        held = say;
        main.removeCallbacks(showHeldLate);
        main.postDelayed(showHeldLate, VOICE_WAIT_MS);
    }

    private void showHeld() {
        main.removeCallbacks(showHeldLate);
        if (held != null) set(reply, held);
        held = null;
    }

    private void dropHeld() {
        main.removeCallbacks(showHeldLate);
        held = null;
    }

    private void answer(String json) {
        String say = "Something went wrong.";
        boolean leave = false, quiet = false, showIntro = false;
        try {
            JSONObject r = new JSONObject(json);
            Actions.run(getContext(), r, this::startAssistantActivity);   // phone commands rewrite the reply
            say = r.optString("reply", say);
            leave = r.optBoolean("leave");
            quiet = r.optBoolean("quiet");
            JSONObject d = r.optJSONObject("data");
            showIntro = d != null && "intro".equals(d.optString("show"));
        } catch (Exception ignored) { }
        if (leave) {   // another app opened (phone app, an app by name): get out of its way
            hide();
            return;
        }
        status.setText("");
        boolean talk = !quiet && speakOn(getContext()) && tts != null;
        if (talk) hold(say);        // shown as the voice starts (the glow stays on thinking till then)
        else { set(reply, say); glow(Portal.OFF); }
        unmuteBeeps();   // JASPER's own voice uses the music stream   // speaking turns it back on as the voice starts
        if (showIntro) {   // the intro closes the panel itself; speak over it if Speak replies is on
            showIntro();
            if (speakOn(getContext()) && ttsReady) Voices.speak(getContext(), tts, say);
            else showHeld();
            return;
        }
        if (quiet) {   // music: show it, don't talk over it
            main.postDelayed(autoClose, 3000);
        } else if (speakOn(getContext()) && ttsReady) {
            busy(true);
            Voices.speak(getContext(), tts, say);   // closes 2.5 s after it finishes
        } else if (speakOn(getContext()) && tts != null) {
            busy(true);
            ttsPending = say;
        } else {
            main.postDelayed(autoClose, CLOSE_AFTER_MS);
        }
    }
}
