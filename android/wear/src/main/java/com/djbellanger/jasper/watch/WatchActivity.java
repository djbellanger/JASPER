package com.djbellanger.jasper.watch;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.AlarmClock;
import android.speech.RecognizerIntent;
import android.speech.tts.TextToSpeech;
import android.speech.tts.UtteranceProgressListener;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.WindowManager;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import com.google.android.gms.wearable.CapabilityClient;
import com.google.android.gms.wearable.CapabilityInfo;
import com.google.android.gms.wearable.MessageClient;
import com.google.android.gms.wearable.MessageEvent;
import com.google.android.gms.wearable.Node;
import com.google.android.gms.wearable.Wearable;

import org.json.JSONObject;

import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.UUID;

/** JASPER on the watch. Opening it (set a watch button to open JASPER) starts listening at once: no "Hey
 *  Jasper" needed. What you say goes to the JASPER app on the phone, which answers; the answer shows here and
 *  is said out loud, the words appearing as the voice starts. Timers, alarms and calls happen on the watch.
 *  Tap the circle to ask again. Spec: docs/DESIGN.md, "JASPER on the watch". */
public class WatchActivity extends Activity implements MessageClient.OnMessageReceivedListener {
    static final int CYAN = Color.rgb(79, 209, 255);
    static final int GOLD = Color.rgb(255, 200, 87);
    static final int DIM = Color.rgb(120, 140, 170);
    static final String ASK = "/jasper/ask", ANSWER = "/jasper/answer", PHONE = "jasper_phone";
    private static final int REQ_SPEECH = 1;
    private static final long PHONE_WAIT_MS = 30000;      // the phone's engine can take a while on its first answer
    private static final long VOICE_WAIT_MS = 3000;       // the words never wait longer than this for the voice

    private final Handler main = new Handler(Looper.getMainLooper());
    private TextView status, heard, reply, talk;
    private TextToSpeech tts;
    private boolean ttsReady;
    private String waitingFor;            // id of the question the phone is answering
    private String held;                  // answer words waiting for the voice to start
    private boolean waitingOnSettings;    // sent to Settings to allow installing an update
    private final Runnable showHeld = this::showHeld;
    private final Runnable phoneTimeout = () -> {
        if (waitingFor == null) return;
        waitingFor = null;
        done("Your phone didn't answer. Is JASPER installed and Bluetooth on?", false);
    };

    @Override
    protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        int w = getResources().getDisplayMetrics().widthPixels;
        int pad = (int) (w * 0.14);                       // inside the round screen
        LinearLayout col = new LinearLayout(this);
        col.setOrientation(LinearLayout.VERTICAL);
        col.setGravity(Gravity.CENTER_HORIZONTAL);
        col.setPadding(pad, pad / 2, pad, pad);
        TextView title = text("JASPER", 13, CYAN, true);
        title.setLetterSpacing(0.2f);
        col.addView(title);
        status = text("", 12, DIM, false);
        col.addView(status);
        heard = text("", 13, DIM, false);
        col.addView(heard);
        reply = text("", 16, Color.WHITE, false);
        reply.setPadding(0, pad / 6, 0, pad / 6);
        col.addView(reply);
        talk = text("TALK", 14, Color.BLACK, true);
        GradientDrawable dot = new GradientDrawable();
        dot.setShape(GradientDrawable.OVAL);
        dot.setColor(CYAN);
        talk.setBackground(dot);
        int size = (int) (w * 0.28);
        LinearLayout.LayoutParams tl = new LinearLayout.LayoutParams(size, size);
        tl.topMargin = pad / 4;
        col.addView(talk, tl);
        talk.setOnClickListener(v -> listen());
        ScrollView scroll = new ScrollView(this);
        scroll.addView(col);
        FrameLayout root = new FrameLayout(this);
        root.addView(scroll, new FrameLayout.LayoutParams(-1, -1));
        setContentView(root);

        tts = new TextToSpeech(this, s -> ttsReady = s == TextToSpeech.SUCCESS);
        tts.setOnUtteranceProgressListener(new UtteranceProgressListener() {
            @Override public void onStart(String id) { main.post(WatchActivity.this::showHeld); }
            @Override public void onDone(String id) { main.post(() -> { showHeld(); awake(false); }); }
            @Override public void onError(String id) { main.post(() -> { showHeld(); awake(false); }); }
        });
        Wearable.getMessageClient(this).addListener(this);
        WatchInfo.publish(this);   // the phone offers watch updates by comparing this with GitHub
        if (getIntent().getBooleanExtra("install", false)) waitingOnSettings = Installer.start(this);
        else if (saved == null) listen();
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (waitingOnSettings) {      // back from allowing installs from JASPER
            waitingOnSettings = false;
            if (getPackageManager().canRequestPackageInstalls()) waitingOnSettings = Installer.start(this);
        }
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        if (intent.getBooleanExtra("install", false)) waitingOnSettings = Installer.start(this);
        else if (Intent.ACTION_MAIN.equals(intent.getAction())) listen();     // the button again: a new question
    }

    @Override
    protected void onDestroy() {
        Wearable.getMessageClient(this).removeListener(this);
        main.removeCallbacksAndMessages(null);
        if (tts != null) tts.shutdown();
        super.onDestroy();
    }

    // ----- hearing

    private void listen() {
        if (tts != null) tts.stop();
        held = null;
        waitingFor = null;
        main.removeCallbacks(phoneTimeout);
        set(status, "Listening...");
        set(heard, "");
        set(reply, "");
        Intent i = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
                .putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                .putExtra(RecognizerIntent.EXTRA_PROMPT, "Ask JASPER");
        try {
            awake(true);
            startActivityForResult(i, REQ_SPEECH);
        } catch (ActivityNotFoundException e) {
            done("This watch has no speech typing. Turn on voice input in the watch's settings.", false);
        }
    }

    @Override
    protected void onActivityResult(int req, int res, Intent data) {
        super.onActivityResult(req, res, data);
        if (req != REQ_SPEECH) return;
        ArrayList<String> got = data == null ? null : data.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS);
        String said = got == null || got.isEmpty() ? "" : got.get(0).trim();
        if (said.isEmpty()) {
            done("", true);
            set(status, "Tap to talk");
            return;
        }
        set(heard, "\u201c" + said + "\u201d");
        ask(said);
    }

    // ----- asking the phone

    private void ask(String said) {
        set(status, "Thinking...");
        String id = UUID.randomUUID().toString();
        waitingFor = id;
        main.postDelayed(phoneTimeout, PHONE_WAIT_MS);
        byte[] body;
        try {
            body = new JSONObject().put("id", id).put("text", said).toString().getBytes(StandardCharsets.UTF_8);
        } catch (Exception e) {
            return;
        }
        Wearable.getCapabilityClient(this).getCapability(PHONE, CapabilityClient.FILTER_REACHABLE)
                .addOnSuccessListener(info -> {
                    Node phone = pick(info);
                    if (phone == null) {
                        waitingFor = null;
                        done("I can't reach your phone. Update the JASPER app there, and check Bluetooth.", false);
                        return;
                    }
                    Wearable.getMessageClient(this).sendMessage(phone.getId(), ASK, body)
                            .addOnFailureListener(e -> { waitingFor = null; done("Couldn't send that to your phone.", false); });
                })
                .addOnFailureListener(e -> { waitingFor = null; done("Couldn't look for your phone.", false); });
    }

    private static Node pick(CapabilityInfo info) {
        Node any = null;
        for (Node n : info.getNodes()) {
            if (n.isNearby()) return n;
            any = n;
        }
        return any;
    }

    @Override
    public void onMessageReceived(MessageEvent e) {
        if (!ANSWER.equals(e.getPath())) return;
        String body = new String(e.getData(), StandardCharsets.UTF_8);
        main.post(() -> answered(body));
    }

    private void answered(String body) {
        JSONObject out, r;
        try {
            out = new JSONObject(body);
            r = out.optJSONObject("answer");
        } catch (Exception e) {
            return;
        }
        if (r == null || waitingFor == null || !waitingFor.equals(out.optString("id"))) return;   // an old one
        waitingFor = null;
        main.removeCallbacks(phoneTimeout);
        String open = out.optString("open", "");
        if (!open.isEmpty() && !doHere(open)) {
            try { r.put("reply", "This watch can't do that one."); } catch (Exception ignored) { }
        }
        String say = r.optString("reply", "...");
        boolean speak = r.optBoolean("speak", true) && !r.optBoolean("quiet") && ttsReady;
        if (!speak) {
            done(say, true);
            return;
        }
        set(status, "");
        held = say;                                    // shown as the voice starts, so the two arrive together
        main.postDelayed(showHeld, VOICE_WAIT_MS);
        tts.speak(say, TextToSpeech.QUEUE_FLUSH, null, "jasper");
    }

    /** Timers, alarms and calls the phone passed over, done on the watch. Only those. */
    private boolean doHere(String uri) {
        try {
            Intent i = Intent.parseUri(uri, Intent.URI_INTENT_SCHEME);
            String a = i.getAction() == null ? "" : i.getAction();
            if (!a.equals(AlarmClock.ACTION_SET_TIMER) && !a.equals(AlarmClock.ACTION_SET_ALARM)
                    && !a.equals(Intent.ACTION_DIAL)) return false;
            i.setComponent(null);
            i.setSelector(null);
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            startActivity(i);
            return true;
        } catch (Exception e) {
            return false;
        }
    }

    // ----- screen

    private void showHeld() {
        main.removeCallbacks(showHeld);
        if (held != null) set(reply, held);
        held = null;
    }

    private void done(String say, boolean ok) {
        set(status, "");
        set(reply, say);
        reply.setTextColor(ok ? Color.WHITE : GOLD);
        awake(false);
    }

    private void awake(boolean on) {
        if (on) getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        else getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
    }

    private void set(TextView v, String s) {
        v.setText(s);
        v.setVisibility(s.isEmpty() ? android.view.View.GONE : android.view.View.VISIBLE);
        if (v == reply) reply.setTextColor(Color.WHITE);
    }

    private TextView text(String s, int sp, int color, boolean bold) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(TypedValue.COMPLEX_UNIT_SP, sp);
        t.setTextColor(color);
        t.setGravity(Gravity.CENTER);
        if (bold) t.setTypeface(Typeface.DEFAULT_BOLD);
        return t;
    }
}
