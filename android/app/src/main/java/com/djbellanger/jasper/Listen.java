package com.djbellanger.jasper;

import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ResolveInfo;
import android.content.pm.ServiceInfo;
import android.os.Build;
import android.speech.RecognitionService;
import android.speech.SpeechRecognizer;

import java.util.List;

/** Picks the phone's speech-to-text for JASPER. Once JASPER is the phone's assistant, Android makes JASPER's own
 *  recognizer the default, so we always ask for another one by name (Google's if it's there). */
final class Listen {
    private Listen() {}

    static ComponentName pick(Context c) {
        List<ResolveInfo> list = c.getPackageManager().queryIntentServices(new Intent(RecognitionService.SERVICE_INTERFACE), 0);
        ComponentName best = null;
        for (ResolveInfo r : list) {
            ServiceInfo s = r.serviceInfo;
            if (s == null || s.packageName.equals(c.getPackageName())) continue;
            ComponentName cn = new ComponentName(s.packageName, s.name);
            if (s.packageName.startsWith("com.google")) return cn;
            if (best == null) best = cn;
        }
        return best;
    }

    /** A speech recognizer that isn't JASPER's own, or null if the phone has none. Call on the main thread. */
    static SpeechRecognizer make(Context c) {
        ComponentName cn = pick(c);
        if (cn != null) return SpeechRecognizer.createSpeechRecognizer(c, cn);
        if (Build.VERSION.SDK_INT >= 33 && SpeechRecognizer.isOnDeviceRecognitionAvailable(c)) {
            return SpeechRecognizer.createOnDeviceSpeechRecognizer(c);
        }
        return null;
    }
}
