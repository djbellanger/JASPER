package com.djbellanger.jasper;

import android.os.Bundle;
import android.service.voice.VoiceInteractionService;

/** JASPER as the phone's assistant. Android runs this while JASPER is the Digital assistant app; the panel
 *  itself is Panel.java. "Hey Jasper" (WakeService) opens the panel through here. */
public class VoiceService extends VoiceInteractionService {
    private static volatile VoiceService me;

    @Override
    public void onReady() {
        super.onReady();
        me = this;
    }

    @Override
    public void onShutdown() {
        me = null;
        super.onShutdown();
    }

    /** True while Android runs JASPER as the phone's assistant (needed to open the panel from Hey Jasper). */
    static boolean ready() {
        return me != null;
    }

    /** Opens the panel. wake = opened by "Hey Jasper". False if JASPER isn't the phone's assistant. */
    static boolean open(boolean wake) {
        VoiceService s = me;
        if (s == null) return false;
        Bundle b = new Bundle();
        b.putBoolean("wake", wake);
        try {
            s.showSession(b, 0);
            return true;
        } catch (Exception e) {
            return false;
        }
    }
}
