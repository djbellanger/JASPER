package com.djbellanger.jasper;

import android.content.Intent;
import android.provider.AlarmClock;

import com.google.android.gms.wearable.MessageEvent;
import com.google.android.gms.wearable.Wearable;
import com.google.android.gms.wearable.WearableListenerService;

import org.json.JSONObject;

import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;

/** JASPER on the watch: the watch hears you and sends the words here (/jasper/ask); the engine on this phone
 *  answers, and the answer goes back (/jasper/answer) to be shown and spoken on the watch. Timers, alarms and
 *  calls happen on the watch: the phone passes them over instead of starting them here. Spec: docs/DESIGN.md,
 *  "JASPER on the watch". */
public class WatchService extends WearableListenerService {
    static final String ASK = "/jasper/ask";
    static final String ANSWER = "/jasper/answer";

    @Override
    public void onMessageReceived(MessageEvent e) {
        if (!ASK.equals(e.getPath())) return;
        String from = e.getSourceNodeId();
        String body = new String(e.getData(), StandardCharsets.UTF_8);
        new Thread(() -> answer(from, body), "jasper-watch").start();
    }

    private void answer(String node, String body) {
        JSONObject out = new JSONObject();
        try {
            JSONObject q = new JSONObject(body);
            out.put("id", q.optString("id"));
            JSONObject r = new JSONObject(Brain.ask(this, q.optString("text"), "watch"));
            String engineReply = r.optString("reply");
            List<Intent> started = new ArrayList<>();
            Actions.run(this, r, started::add);       // nothing opens on the phone: we see what would have
            for (Intent i : started) {
                String a = i.getAction() == null ? "" : i.getAction();
                if (a.equals(AlarmClock.ACTION_SET_TIMER) || a.equals(AlarmClock.ACTION_SET_ALARM)
                        || a.equals(Intent.ACTION_DIAL)) {
                    out.put("open", i.toUri(Intent.URI_INTENT_SCHEME));     // the watch does it
                    if (a.equals(AlarmClock.ACTION_SET_TIMER)) r.put("reply", engineReply);
                } else if ("web_search".equals(r.optString("action"))) {
                    r.put("reply", engineReply);         // the short answer the engine found
                } else {
                    r.put("reply", "That opens on your phone. Ask me there.");
                }
                break;
            }
            r.put("speak", Panel.speakOn(this));      // "be quiet" on the phone quiets the watch too
            out.put("answer", r);
        } catch (Exception ex) {
            try {
                out.put("answer", new JSONObject().put("reply", "I hit a problem on the phone.").put("ok", false));
            } catch (Exception ignored) { }
        }
        Wearable.getMessageClient(this).sendMessage(node, ANSWER, out.toString().getBytes(StandardCharsets.UTF_8));
    }
}
