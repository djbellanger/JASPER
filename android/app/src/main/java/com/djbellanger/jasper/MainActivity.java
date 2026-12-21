package com.djbellanger.jasper;

import android.Manifest;
import android.app.Activity;
import android.app.role.RoleManager;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Insets;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.provider.Settings;
import android.speech.RecognizerIntent;
import android.speech.tts.TextToSpeech;
import android.speech.tts.UtteranceProgressListener;
import android.view.WindowInsets;
import android.webkit.JavascriptInterface;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.Toast;

import org.json.JSONObject;

import java.util.ArrayList;

/** JASPER's own screen (assets/index.html): set up, chat, talk. The page calls window.J (Bridge below). */
public class MainActivity extends Activity {
    static final int REQ_FOLDER = 1, REQ_VOICE = 2, REQ_MIC = 3, REQ_CONTACTS = 4, REQ_WAKE = 5, REQ_LOCATION = 6;
    static final String RELEASES = "https://github.com/djbellanger/JASPER/releases";

    WebView web;
    boolean pageReady;
    TextToSpeech tts;
    boolean ttsReady;
    String ttsWaiting;
    boolean pendingInstall;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        Actions.watchTorch(getApplicationContext());
        Panel.restoreSound(this);
        getWindow().setStatusBarColor(Look.BG);
        getWindow().setNavigationBarColor(Look.BG);
        web = new WebView(this);
        web.setBackgroundColor(Look.BG);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setAllowFileAccess(false);
        web.addJavascriptInterface(new Bridge(), "J");
        web.setWebViewClient(new WebViewClient() {
            @Override
            public void onPageFinished(WebView v, String url) { pageReady = true; }
        });
        web.loadUrl("file:///android_asset/index.html");
        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(Look.BG);
        root.addView(web, new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT,
                FrameLayout.LayoutParams.MATCH_PARENT));
        setContentView(root);
        // Android 15 draws apps edge to edge: keep the page clear of the status bar, nav bar and keyboard
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            root.setOnApplyWindowInsetsListener((v, insets) -> {
                Insets i = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout()
                        | WindowInsets.Type.ime());
                v.setPadding(i.left, i.top, i.right, i.bottom);
                return WindowInsets.CONSUMED;
            });
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        Voices.sync(this);      // a voice picked on a Pi
        if (pageReady) js("window.onResume && onResume()");
        WakeService.start(this);   // after a restart, "Hey Jasper" comes back when the app is opened
        if (pendingInstall) {
            if (getPackageManager().canRequestPackageInstalls()) installUpdate();
            else {
                pendingInstall = false;
                js("window.onUpdateError && onUpdateError('Installs from JASPER are still off. Tap Update again to retry.')");
            }
        }
    }

    /** Opens Android's installer on the downloaded update. The first time, Android asks to allow installs from JASPER. */
    void installUpdate() {
        if (!getPackageManager().canRequestPackageInstalls()) {
            pendingInstall = true;
            Toast.makeText(this, "Allow JASPER to install updates, then go back", Toast.LENGTH_LONG).show();
            try {
                startActivity(new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:" + getPackageName())));
            } catch (ActivityNotFoundException e) {
                pendingInstall = false;
                js("window.onUpdateError && onUpdateError('Open Settings and allow JASPER to install apps')");
            }
            return;
        }
        pendingInstall = false;
        Intent i = new Intent(Intent.ACTION_VIEW);
        i.setDataAndType(UpdateProvider.uri(), UpdateProvider.APK);
        i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK);
        try {
            startActivity(i);
            js("window.onUpdateReady && onUpdateReady()");
        } catch (ActivityNotFoundException e) {
            js("window.onUpdateError && onUpdateError('No installer found on this phone')");
        }
    }

    @Override
    public void onBackPressed() {
        // The page closes its menu or goes back to chat first; only then does Back leave the app
        web.evaluateJavascript("window.nativeBack ? nativeBack() : false", r -> {
            if (!"true".equals(r)) super.onBackPressed();
        });
    }

    @Override
    protected void onDestroy() {
        if (tts != null) { Voices.gone(tts); tts.shutdown(); }
        super.onDestroy();
    }

    void js(String code) {
        runOnUiThread(() -> web.evaluateJavascript(code, null));
    }

    void speak(String text) {
        runOnUiThread(() -> {
            if (tts == null) {
                if (text != null) ttsWaiting = text;
                tts = new TextToSpeech(this, st -> {
                    ttsReady = st == TextToSpeech.SUCCESS;
                    if (ttsReady) Voices.ready(tts);
                    Voices.listen(tts, new UtteranceProgressListener() {   // "Hey Jasper" ignores JASPER
                        // the chat shows a spoken answer as the voice starts (or right away if it can't)
                        @Override public void onStart(String id) { Wake.talking(); spoke(); }
                        @Override public void onDone(String id) { Wake.doneTalking(); spoke(); }
                        @Override public void onError(String id) { Wake.doneTalking(); spoke(); }
                        @Override public void onStop(String id, boolean interrupted) { Wake.doneTalking(); spoke(); }
                    });
                    if (ttsReady && ttsWaiting != null) Voices.speak(MainActivity.this, tts, ttsWaiting);
                    ttsWaiting = null;
                });
            } else if (ttsReady) {
                if (text != null) Voices.speak(this, tts, text);
            } else if (text != null) {
                ttsWaiting = text;
            }
        });
    }

    private void spoke() {
        js("window.onSpeakStart && onSpeakStart()");
    }

    void openAssistantSettings() {
        Intent[] tries = {
                new Intent(Settings.ACTION_VOICE_INPUT_SETTINGS),
                new Intent("android.settings.MANAGE_DEFAULT_APPS_SETTINGS"),
                new Intent(Settings.ACTION_SETTINGS)};
        for (Intent i : tries) {
            try {
                startActivity(i);
                Toast.makeText(this, "Pick JASPER under Digital assistant app", Toast.LENGTH_LONG).show();
                return;
            } catch (ActivityNotFoundException e) {
                // try the next one
            }
        }
    }

    @Override
    public void onRequestPermissionsResult(int req, String[] perms, int[] results) {
        super.onRequestPermissionsResult(req, perms, results);
        if (req == REQ_WAKE) {   // Hey Jasper: start once the mic is allowed
            WakeService.start(this);
            js("window.onWake && onWake()");
            return;
        }
        if (req != REQ_MIC) return;
        if (results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED) openAssistantSettings();
        else Toast.makeText(this, "JASPER needs the microphone to listen.", Toast.LENGTH_LONG).show();
    }

    @Override
    protected void onActivityResult(int req, int result, Intent data) {
        super.onActivityResult(req, result, data);
        if (req == REQ_FOLDER) {
            if (result == RESULT_OK && data != null && data.getData() != null) {
                try {
                    Folder.setTree(this, data.getData());
                } catch (SecurityException e) {
                    Toast.makeText(this, "Couldn't keep access to that folder", Toast.LENGTH_LONG).show();
                }
            }
            js("window.onFolder && onFolder()");
        } else if (req == REQ_VOICE) {
            String text = "";
            if (result == RESULT_OK && data != null) {
                ArrayList<String> r = data.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS);
                if (r != null && !r.isEmpty()) text = r.get(0);
            }
            js("window.onVoice && onVoice(" + JSONObject.quote(text) + ")");
        }
    }

    /** What the page can call as window.J. */
    class Bridge {
        @JavascriptInterface public String appVersion() {
            try {
                return getPackageManager().getPackageInfo(getPackageName(), 0).versionName;
            } catch (Exception e) {
                return "";
            }
        }

        @JavascriptInterface public String folder() { return Folder.name(MainActivity.this); }

        @JavascriptInterface public void pickFolder() {
            runOnUiThread(() -> {
                try {
                    startActivityForResult(new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE)
                            .addFlags(Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION
                                    | Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_GRANT_WRITE_URI_PERMISSION), REQ_FOLDER);
                } catch (ActivityNotFoundException e) {
                    Toast.makeText(MainActivity.this, "No folder picker on this phone", Toast.LENGTH_LONG).show();
                }
            });
        }

        /** Starts the engine in the background, then calls onReady(info json). */
        @JavascriptInterface public void start() {
            new Thread(() -> js("window.onReady && onReady(" + JSONObject.quote(Brain.info(MainActivity.this)) + ")")).start();
        }

        /** One request. The answer comes back through onAnswer(json, note). */
        @JavascriptInterface public void ask(String text) {
            new Thread(() -> {
                String json = Brain.ask(MainActivity.this, text, "jasper-app");
                String note = "";
                try {
                    JSONObject r = new JSONObject(json);
                    note = Actions.run(MainActivity.this, r, MainActivity.this::startActivity);
                    if (r.optBoolean("needs_location")) {
                        r.put("reply", "Allow location, then ask again. Only your rough area is used, for the weather.");
                        runOnUiThread(() -> requestPermissions(new String[]{Manifest.permission.ACCESS_COARSE_LOCATION}, REQ_LOCATION));
                    }
                    if (r.optBoolean("needs_contacts")) {
                        r.put("reply", "Allow contacts, then ask again.");
                        runOnUiThread(() -> requestPermissions(new String[]{Manifest.permission.READ_CONTACTS}, REQ_CONTACTS));
                    }
                    json = r.toString();
                } catch (Exception ignored) { }
                js("window.onAnswer && onAnswer(" + JSONObject.quote(json) + "," + JSONObject.quote(note) + ")");
            }).start();
        }

        @JavascriptInterface public void listen() {
            runOnUiThread(() -> {
                Voices.stop(tts);
                Intent i = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
                i.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
                i.putExtra(RecognizerIntent.EXTRA_PROMPT, "Talk to JASPER");
                try {
                    startActivityForResult(i, REQ_VOICE);
                } catch (ActivityNotFoundException e) {
                    Toast.makeText(MainActivity.this, "No voice typing app found", Toast.LENGTH_LONG).show();
                }
            });
        }

        @JavascriptInterface public void say(String text) { speak(text); }

        @JavascriptInterface public void hush() { runOnUiThread(() -> { Voices.stop(tts); }); }

        @JavascriptInterface public boolean speakOn() { return Panel.speakOn(MainActivity.this); }

        /** Answers from the internet (look up, search, weather) on or off. */
        @JavascriptInterface public boolean onlineOn() { return !"true".equals(Brain.option(MainActivity.this, "offline")); }

        @JavascriptInterface public void setOnline(boolean on) {
            Brain.setOption(MainActivity.this, "offline", on ? "false" : "true");
        }

        /** Voices for the Phone assistant screen. Starts the speech engine if it isn't yet. */
        @JavascriptInterface public String voices() {
            if (tts == null) speak(null);
            return Voices.state(MainActivity.this);
        }

        /** Picks voice n (0: the phone's usual voice) and says so in it. */
        @JavascriptInterface public void setVoice(int n) {
            String said = Voices.pick(MainActivity.this, n);
            speak(said);
        }

        @JavascriptInterface public void setSpeak(boolean on) {
            Folder.prefs(MainActivity.this).edit().putBoolean("speak", on).apply();
        }

        @JavascriptInterface public boolean isAssistant() {
            if (Build.VERSION.SDK_INT < 29) return false;
            RoleManager rm = getSystemService(RoleManager.class);
            return rm != null && rm.isRoleHeld(RoleManager.ROLE_ASSISTANT);
        }

        @JavascriptInterface public void makeAssistant() {
            runOnUiThread(() -> {
                if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
                    requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, REQ_MIC);
                } else {
                    openAssistantSettings();
                }
            });
        }

        @JavascriptInterface public void openReleases() {
            runOnUiThread(() -> {
                try {
                    startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(RELEASES)));
                } catch (ActivityNotFoundException e) {
                    Toast.makeText(MainActivity.this, "No browser found", Toast.LENGTH_LONG).show();
                }
            });
        }

        /** Looks for devices on the home network for `seconds`, then calls onDevices(json). */
        @JavascriptInterface public void findDevices(int seconds) {
            runOnUiThread(() -> new Scan(MainActivity.this).run(Math.max(3, Math.min(seconds, 20)),
                    json -> js("window.onDevices && onDevices(" + JSONObject.quote(json) + ")")));
        }

        /** Checks a JASPER node at an address, then calls onHub(json). */
        @JavascriptInterface public void checkHub(String address) {
            new Thread(() -> js("window.onHub && onHub(" + JSONObject.quote(Hub.info(address)) + ")")).start();
        }

        // ----- Hey Jasper (docs/DESIGN.md, "Wake word")

        /** {mode, sens, ready, progress, error, running, status, woke, empty} */
        @JavascriptInterface public String wakeState() { return Wake.state(MainActivity.this); }

        @JavascriptInterface public void allowMic() {
            runOnUiThread(() -> requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, REQ_WAKE));
        }

        @JavascriptInterface public void setWakeSens(String s) {
            Wake.setSensitivity(MainActivity.this, s);
            if (WakeService.running) {   // the spotter reads Sensitivity when it starts
                WakeService.stop(MainActivity.this);
                WakeService.start(MainActivity.this);
            }
        }

        /** off, always or charging. Returns "" or a short reason it can't be turned on yet. */
        @JavascriptInterface public String setWakeMode(String m) {
            if ("off".equals(m)) {
                Wake.setMode(MainActivity.this, "off");
                WakeService.stop(MainActivity.this);
                return "";
            }
            if (!isAssistant()) return "Make JASPER your phone's assistant first (Set up, above).";
            Wake.setMode(MainActivity.this, m);
            runOnUiThread(() -> {
                ArrayList<String> need = new ArrayList<>();
                if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
                    need.add(Manifest.permission.RECORD_AUDIO);
                }
                if (Build.VERSION.SDK_INT >= 33
                        && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
                    need.add(Manifest.permission.POST_NOTIFICATIONS);
                }
                if (!need.isEmpty()) requestPermissions(need.toArray(new String[0]), REQ_WAKE);
            });
            WakeService.stop(MainActivity.this);   // restart so the new mode is picked up at once
            WakeService.start(MainActivity.this);
            return "";
        }

        /** "0.1.0 (build 5)" */
        @JavascriptInterface public String buildVersion() { return Updater.version(MainActivity.this); }

        /** Answers through onUpdateInfo(info): {current, available, version, url, notes, error}. */
        @JavascriptInterface public void checkUpdate() {
            new Thread(() -> js("window.onUpdateInfo && onUpdateInfo(" + Updater.check(MainActivity.this, true) + ")")).start();
        }

        /** Downloads with onUpdateProgress(percent), then opens the installer. */
        @JavascriptInterface public void downloadUpdate(String url) {
            new Thread(() -> {
                try {
                    Updater.download(MainActivity.this, url, p -> js("window.onUpdateProgress && onUpdateProgress(" + p + ")"));
                    runOnUiThread(MainActivity.this::installUpdate);
                } catch (Exception e) {
                    js("window.onUpdateError && onUpdateError(" + JSONObject.quote(Updater.friendly(e)) + ")");
                }
            }).start();
        }

        // ----- the watch app: answers come back through window.onWatch* because they block

        @JavascriptInterface public void watchState() {
            new Thread(() -> js("window.onWatchState && onWatchState(" + WatchUpdate.state(MainActivity.this) + ")")).start();
        }

        @JavascriptInterface public void watchCheck() {
            new Thread(() -> js("window.onWatchInfo && onWatchInfo(" + WatchUpdate.check(MainActivity.this, true) + ")")).start();
        }

        /** Downloads the watch APK and streams it to the watch: onWatchProgress(phase, percent), then onWatchSent(). */
        @JavascriptInterface public void watchSend(String url) {
            new Thread(() -> {
                try {
                    WatchUpdate.send(MainActivity.this, url, (phase, p) ->
                            js("window.onWatchProgress && onWatchProgress(" + JSONObject.quote(phase) + "," + p + ")"));
                    js("window.onWatchSent && onWatchSent()");
                } catch (Exception e) {
                    js("window.onWatchError && onWatchError(" + JSONObject.quote(Updater.friendly(e)) + ")");
                }
            }).start();
        }

        @JavascriptInterface public void toast(String msg) {
            runOnUiThread(() -> Toast.makeText(MainActivity.this, msg, Toast.LENGTH_SHORT).show());
        }
    }
}
