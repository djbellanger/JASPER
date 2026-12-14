package com.djbellanger.jasper;

import android.content.Intent;
import android.os.Bundle;
import android.os.RemoteException;
import android.speech.RecognitionListener;
import android.speech.RecognitionService;
import android.speech.SpeechRecognizer;

/** Android requires an assistant to come with a speech recognizer, and makes it the phone's default while JASPER
 *  is the assistant. JASPER doesn't have its own yet, so this passes every request on to the phone's usual one
 *  (Google's), so voice typing in other apps keeps working. */
public class RecognitionRelay extends RecognitionService {
    private SpeechRecognizer inner;

    @Override
    protected void onStartListening(Intent intent, Callback cb) {
        stop();
        inner = Listen.make(this);
        if (inner == null) {
            try { cb.error(SpeechRecognizer.ERROR_CLIENT); } catch (RemoteException ignored) { }
            return;
        }
        inner.setRecognitionListener(new RecognitionListener() {
            @Override public void onReadyForSpeech(Bundle b) { try { cb.readyForSpeech(b); } catch (RemoteException ignored) { } }
            @Override public void onBeginningOfSpeech() { try { cb.beginningOfSpeech(); } catch (RemoteException ignored) { } }
            @Override public void onRmsChanged(float v) { try { cb.rmsChanged(v); } catch (RemoteException ignored) { } }
            @Override public void onBufferReceived(byte[] b) { try { cb.bufferReceived(b); } catch (RemoteException ignored) { } }
            @Override public void onEndOfSpeech() { try { cb.endOfSpeech(); } catch (RemoteException ignored) { } }
            @Override public void onError(int e) { try { cb.error(e); } catch (RemoteException ignored) { } stop(); }
            @Override public void onResults(Bundle b) { try { cb.results(b); } catch (RemoteException ignored) { } stop(); }
            @Override public void onPartialResults(Bundle b) { try { cb.partialResults(b); } catch (RemoteException ignored) { } }
            @Override public void onEvent(int t, Bundle b) { }
        });
        inner.startListening(intent);
    }

    @Override
    protected void onStopListening(Callback cb) {
        if (inner != null) inner.stopListening();
    }

    @Override
    protected void onCancel(Callback cb) {
        stop();
    }

    private void stop() {
        if (inner != null) {
            inner.cancel();
            inner.destroy();
            inner = null;
        }
    }

    @Override
    public void onDestroy() {
        stop();
        super.onDestroy();
    }
}
