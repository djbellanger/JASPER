package com.djbellanger.jasper;

import android.Manifest;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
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
    private TextView status, heard, reply;

    Panel(Context c) {
        super(c);
    }

    static boolean speakOn(Context c) {
        return c.getSharedPreferences("jasper", Context.MODE_PRIVATE).getBoolean("speak", true);
    }

    @Override
    public void onCreate() {
        super.onCreate();
        tts = new TextToSpeech(getContext(), s -> main.post(() -> {
            ttsReady = s == TextToSpeech.SUCCESS;
            if (ttsPending != null) {
                if (ttsReady) tts.speak(ttsPending, TextToSpeech.QUEUE_FLUSH, null, "jasper");
                else main.postDelayed(autoClose, CLOSE_AFTER_MS);
                ttsPending = null;
            }
        }));
        tts.setOnUtteranceProgressListener(new UtteranceProgressListener() {
            @Override public void onStart(String id) { }
            @Override public void onDone(String id) { main.postDelayed(autoClose, 2500); }
            @Override public void onError(String id) { main.postDelayed(autoClose, CLOSE_AFTER_MS); }
        });
    }

    private int dp(float v) {
        return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, getContext().getResources().getDisplayMetrics());
    }

    private TextView text(float sp, int color, boolean bold) {
        TextView t = new TextView(getContext());
        t.setTextSize(TypedValue.COMPLEX_UNIT_SP, sp);
        t.setTextColor(color);
        t.setTypeface(Typeface.MONOSPACE, bold ? Typeface.BOLD : Typeface.NORMAL);
        return t;
    }

    private TextView button(String label) {
        TextView b = text(15, Look.INK, true);
        b.setText(label);
        b.setGravity(Gravity.CENTER);
        b.setPadding(dp(8), dp(10), dp(8), dp(10));
        GradientDrawable g = new GradientDrawable();
        g.setCornerRadius(dp(10));
        g.setStroke(dp(2), Look.LINE);
        b.setBackground(g);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1);
        lp.setMargins(dp(4), 0, dp(4), 0);
        b.setLayoutParams(lp);
        return b;
    }

    @Override
    public View onCreateContentView() {
        FrameLayout root = new FrameLayout(getContext());
        root.setOnClickListener(v -> hide());   // tap outside the panel to close

        LinearLayout panel = new LinearLayout(getContext());
        panel.setOrientation(LinearLayout.VERTICAL);
        panel.setPadding(dp(18), dp(14), dp(18), dp(18));
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(Look.BG);
        bg.setStroke(dp(2), Look.LINE);
        bg.setCornerRadii(new float[]{dp(22), dp(22), dp(22), dp(22), 0, 0, 0, 0});
        panel.setBackground(bg);
        panel.setClickable(true);   // taps on the panel don't close it
        panel.setOnClickListener(v -> main.removeCallbacks(autoClose));

        TextView name = text(13, Look.MID, true);
        name.setText("JASPER");
        name.setLetterSpacing(0.12f);
        status = text(15, Look.ACCENT, false);
        heard = text(17, Look.MID, false);
        reply = text(22, Look.INK, true);
        reply.setPadding(0, dp(6), 0, dp(12));

        LinearLayout row = new LinearLayout(getContext());
        row.setOrientation(LinearLayout.HORIZONTAL);
        TextView again = button("Talk again");
        again.setOnClickListener(v -> listen());
        TextView open = button("Open app");
        open.setOnClickListener(v -> {
            Intent i = new Intent(getContext(), MainActivity.class)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
            startAssistantActivity(i);
            hide();
        });
        TextView close = button("Close");
        close.setOnClickListener(v -> hide());
        row.addView(again);
        row.addView(open);
        row.addView(close);

        panel.addView(name);
        panel.addView(status);
        panel.addView(heard);
        panel.addView(reply);
        panel.addView(row);

        FrameLayout.LayoutParams lp = new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT,
                FrameLayout.LayoutParams.WRAP_CONTENT, Gravity.BOTTOM);
        root.addView(panel, lp);
        return root;
    }

    @Override
    public void onShow(Bundle args, int showFlags) {
        super.onShow(args, showFlags);
        heard.setText("");
        reply.setText("");
        listen();
    }

    @Override
    public void onHide() {
        main.removeCallbacks(autoClose);
        stopListening();
        if (tts != null) tts.stop();
        super.onHide();
    }

    @Override
    public void onDestroy() {
        stopListening();
        if (tts != null) tts.shutdown();
        super.onDestroy();
    }

    private void stopListening() {
        if (rec != null) {
            rec.cancel();
            rec.destroy();
            rec = null;
        }
    }

    private void listen() {
        main.removeCallbacks(autoClose);
        if (tts != null) tts.stop();
        stopListening();
        if (getContext().checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            status.setText("I need the microphone.");
            reply.setText("Open the JASPER app and tap \"Make JASPER your phone's assistant\" once.");
            return;
        }
        rec = Listen.make(getContext());
        if (rec == null) {
            status.setText("This phone has no speech recognizer.");
            return;
        }
        status.setText("Listening...");
        rec.setRecognitionListener(new RecognitionListener() {
            @Override public void onReadyForSpeech(Bundle b) { }
            @Override public void onBeginningOfSpeech() { }
            @Override public void onRmsChanged(float v) { }
            @Override public void onBufferReceived(byte[] b) { }
            @Override public void onEndOfSpeech() { status.setText("Thinking..."); }
            @Override public void onEvent(int t, Bundle b) { }
            @Override public void onPartialResults(Bundle b) {
                String s = first(b);
                if (s != null) heard.setText("“" + s + "”");
            }
            @Override public void onResults(Bundle b) {
                String s = first(b);
                stopListening();
                if (s == null || s.trim().isEmpty()) { didntCatch(); return; }
                heard.setText("“" + s + "”");
                ask(s);
            }
            @Override public void onError(int e) {
                stopListening();
                didntCatch();
            }
        });
        Intent i = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
        i.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
        i.putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true);
        i.putExtra(RecognizerIntent.EXTRA_CALLING_PACKAGE, getContext().getPackageName());
        rec.startListening(i);
    }

    private static String first(Bundle b) {
        ArrayList<String> r = b == null ? null : b.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION);
        return r == null || r.isEmpty() ? null : r.get(0);
    }

    private void didntCatch() {
        status.setText("");
        reply.setText("I didn't catch that. Tap Talk again.");
        main.postDelayed(autoClose, CLOSE_AFTER_MS);
    }

    private void ask(String text) {
        status.setText("Thinking...");
        Context app = getContext().getApplicationContext();
        new Thread(() -> {
            String json = Brain.ask(app, text, "panel");
            main.post(() -> answer(json));
        }).start();
    }

    private void answer(String json) {
        String say = "Something went wrong.";
        try {
            JSONObject r = new JSONObject(json);
            say = r.optString("reply", say);
            Actions.run(r, this::startAssistantActivity);
        } catch (Exception ignored) { }
        status.setText("");
        reply.setText(say);
        if (speakOn(getContext()) && ttsReady) {
            tts.speak(say, TextToSpeech.QUEUE_FLUSH, null, "jasper");   // closes 2.5 s after it finishes
        } else if (speakOn(getContext()) && tts != null) {
            ttsPending = say;
        } else {
            main.postDelayed(autoClose, CLOSE_AFTER_MS);
        }
    }
}
