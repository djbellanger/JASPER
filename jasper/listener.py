"""Hey Jasper on the Pi: listens through a USB mic, hears the command, runs the engine.

No screen, no speaker of its own: the host (Field Station) gets events and shows them, for example with
jasper.screen.Overlay. Spec: docs/DESIGN.md, "JASPER voice on the Pi".

    from jasper.listener import Listener
    lis = Listener(engine, on_event=lambda kind, data: ...)   # called from the listener's thread
    lis.start()
    lis.pause(True)     # let go of the mic (another program needs it)
    lis.pause(False)
    lis.stop()

Events (kind, data):
    "status"  {"text"}                          what it's doing, for a settings screen
    "wake"    {}                                heard "Hey Jasper"
    "heard"   {"text"}                          words so far, while you talk
    "answer"  {"heard", "reply", "action", "ok", "data"}   the engine's answer
    "nothing" {}                                woke, but nothing was said

Wake word: the sherpa-onnx keyword spotter with the model in models/kws (same as the phone). If sherpa-onnx
isn't installed, it installs it for this user in the background (needs internet once) and uses Vosk until
the next start. Commands: Vosk, the small English model Field Station already has.
"""
from __future__ import annotations

import array
import collections
import json
import math
import os
import re
import subprocess
import sys
import threading
import time

RATE = 16000
CHUNK = RATE // 10                       # 0.1 s of samples
MODELS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "models", "kws")
VOSK_MODEL = os.path.expanduser("~/models/vosk-model-small-en-us-0.15")
WAKE_TEXT = ("hey jasper", "okay jasper", "ok jasper", "hi jasper")
COMMAND_MAX = 15.0                       # seconds to listen after a wake, at most
COMMAND_QUIET = 4.0                      # give up if nothing is said for this long
END_QUIET = 0.8                          # quiet this long after the last word: the command is done
END_QUIET_MID = 2.5                      # ...unless it stopped mid-phrase ("set my location to"): wait for the rest
MID_PHRASE = {"to", "for", "at", "in", "on", "of", "about", "with", "the", "a", "an", "my", "and", "is", "set",
              "add", "note", "remind", "me", "called", "named", "say", "from", "until", "by", "into", "it's"}
COOLDOWN = 3.0
VOICE_WAIT = 3.0                         # longest the answer's words wait for JASPER's voice to start
# Sensitivity: keyword spotter {boost score, threshold}. Same values as the phone.
SENSITIVITY = {"low": (1.0, 0.3), "normal": (1.5, 0.2), "high": (2.5, 0.1)}


def find_mic():
    """ALSA card number of the first USB mic, skipping a keyboard dongle's fake one. None if there isn't one."""
    try:
        out = subprocess.run(["arecord", "-l"], capture_output=True, text=True, timeout=5).stdout
    except Exception:
        return None
    for m in re.finditer(r"card (\d+): .*?\[(.*?)\]", out):
        if "Composite" not in m.group(2):
            return m.group(1)
    return None


class Mic:
    """Raw 16 kHz mono audio from arecord. read() gives 0.1 s of 16-bit samples, or b"" when it stops."""

    def __init__(self, card):
        self.proc = subprocess.Popen(
            ["arecord", "-q", "-D", f"plughw:{card},0", "-f", "S16_LE", "-r", str(RATE), "-c", "1", "-t", "raw"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

    def read(self):
        return self.proc.stdout.read(CHUNK * 2) or b""

    def close(self):
        try:
            self.proc.kill()
            self.proc.wait(timeout=2)
        except Exception:
            pass


def _floats(raw: bytes):
    a = array.array("h")
    a.frombytes(raw[: len(raw) // 2 * 2])
    if sys.byteorder != "little":
        a.byteswap()
    return [x / 32768.0 for x in a]


def _level(samples) -> int:
    """0-100, roughly how loud."""
    if not samples:
        return 0
    p = sum(x * x for x in samples) / len(samples)
    return int(max(0, min(100, (10 * math.log10(p + 1e-10) + 65) * 2)))


class Listener:
    def __init__(self, engine, on_event=None, sensitivity="normal", mic=None, vosk_model=VOSK_MODEL,
                 auto_install=True, speaker="auto"):
        """engine: a jasper.Engine. mic: a function returning an object with read() and close() (tests pass
        a fake); by default the first USB mic through arecord. speaker: a jasper.speaker.Speaker, None for a
        silent host, or "auto" for one that talks out loud until someone says "be quiet" (remembered)."""
        self.engine = engine
        self.on_event = on_event or (lambda kind, data: None)
        self.sensitivity = sensitivity if sensitivity in SENSITIVITY else "normal"
        self.open_mic = mic or self._open_usb_mic
        self.vosk_model_path = vosk_model
        self.auto_install = auto_install
        self.status = ""
        self.level = 0
        self.wake_engine = ""        # "keyword spotter" or "vosk"
        self._paused = False
        self._mic_open = False
        self._alive = False
        self._thread = None
        self._vosk_model = None
        if speaker == "auto":
            try:
                from .speaker import Speaker
                # JASPER talks out loud on the Pi, like the hub; "be quiet" turns it off and is remembered
                speaker = Speaker(on_status=lambda text: self._emit("status", text=text), speak_default=True)
            except Exception:
                speaker = None
        self.speaker = speaker

    # ----- control
    def start(self):
        if self._thread:
            return
        self._alive = True
        self._thread = threading.Thread(target=self._run, name="jasper-listener", daemon=True)
        self._thread.start()

    def stop(self):
        self._alive = False

    def pause(self, on: bool, wait: float = 1.0):
        """Let go of the mic (for a host's own recording) or take it back. Pausing waits up to `wait` seconds
        for the mic to be free."""
        self._paused = bool(on)
        end = time.time() + wait
        while on and self._mic_open and time.time() < end:
            time.sleep(0.05)

    # ----- internals
    def _emit(self, kind, **data):
        try:
            self.on_event(kind, data)
        except Exception:
            pass

    def _set_status(self, text):
        if text != self.status:
            self.status = text
            self._emit("status", text=text)

    @staticmethod
    def _open_usb_mic():
        card = find_mic()
        return Mic(card) if card is not None else None

    def _vosk(self):
        if self._vosk_model is None:
            import vosk
            vosk.SetLogLevel(-1)
            self._vosk_model = vosk.Model(self.vosk_model_path)
        return self._vosk_model

    def _spotter(self):
        """The sherpa-onnx keyword spotter, or None if sherpa-onnx isn't installed."""
        try:
            import sherpa_onnx
        except ImportError:
            if self.auto_install:
                threading.Thread(target=self._install_sherpa, daemon=True).start()
            return None
        score, threshold = SENSITIVITY[self.sensitivity]
        return sherpa_onnx.KeywordSpotter(
            tokens=os.path.join(MODELS, "tokens.txt"),
            encoder=os.path.join(MODELS, "encoder.int8.onnx"),
            decoder=os.path.join(MODELS, "decoder.int8.onnx"),
            joiner=os.path.join(MODELS, "joiner.int8.onnx"),
            keywords_file=os.path.join(MODELS, "keywords.txt"),
            keywords_score=score, keywords_threshold=threshold, num_trailing_blanks=1, num_threads=1,
            provider="cpu")

    @staticmethod
    def _install_sherpa():
        """One-time, for this user only. Used from the next start."""
        cmd = [sys.executable, "-m", "pip", "install", "--user", "--quiet", "sherpa-onnx"]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
        if r.returncode != 0 and "externally-managed" in (r.stderr + r.stdout):
            subprocess.run(cmd + ["--break-system-packages"], capture_output=True, text=True, timeout=900)

    def _run(self):
        try:
            self._set_status("Getting ready...")
            kws = self._spotter()
            self.wake_engine = "keyword spotter" if kws else "vosk"
            self._loop(kws)
        except Exception as e:   # never take the host down with us
            self._set_status(f"Stopped: {e.__class__.__name__}: {e}")

    def _loop(self, kws):
        mic, stream, rec = None, None, None
        recent = collections.deque(maxlen=6)     # the last 0.6 s, so words right after "jasper" aren't lost
        last_wake = 0.0
        while self._alive:
            self._mic_open = mic is not None
            if self._paused:
                if mic:
                    mic.close()
                    mic = None
                    self._mic_open = False
                self.level = 0
                self._set_status("Paused")
                time.sleep(0.3)
                continue
            if mic is None:
                mic = self.open_mic()
                if mic is None:
                    self._set_status("No mic found. Plug in the USB mic.")
                    time.sleep(5)
                    continue
                stream = kws.create_stream() if kws else None
                rec = None if kws else self._new_vosk()
                self._set_status("Say “Hey Jasper”")
            raw = mic.read()
            if not raw:
                mic.close()
                mic = None
                if self._alive and not self._paused:
                    self._set_status("The mic stopped. Trying again...")
                    time.sleep(2)
                continue
            samples = _floats(raw)
            self.level = _level(samples)
            recent.append(raw)
            if time.time() - last_wake < COOLDOWN:
                continue
            if self.speaker is not None and self.speaker.busy():    # don't hear ourselves
                if kws and stream is not None:
                    kws.reset_stream(stream)
                continue
            woke = False
            if kws:
                stream.accept_waveform(RATE, samples)
                while kws.is_ready(stream):
                    kws.decode_stream(stream)
                    if kws.get_result(stream):
                        kws.reset_stream(stream)
                        woke = True
            else:
                # Vosk fallback: free speech, wake when an utterance starts with the wake words
                done = rec.AcceptWaveform(raw)
                text = json.loads(rec.Result() if done else rec.PartialResult()).get("text" if done else "partial", "")
                if text.startswith(WAKE_TEXT):
                    rec = self._new_vosk()
                    woke = True
            if woke:
                last_wake = time.time()
                self._emit("wake")
                mic = self._command(mic, list(recent)[-4:])   # may hand back a closed mic as None
                last_wake = time.time()
                recent.clear()
                if kws and stream is not None:
                    kws.reset_stream(stream)
                if mic is not None:
                    self._set_status("Say “Hey Jasper”")
        if mic:
            mic.close()
        self._mic_open = False

    def _new_vosk(self):
        import vosk
        return vosk.KaldiRecognizer(self._vosk(), RATE)

    def _command(self, mic, lead_in):
        """After a wake: hear the command with Vosk and answer it. Returns the mic (None if it stopped)."""
        self._set_status("Listening...")
        rec = self._new_vosk()
        for raw in lead_in:
            rec.AcceptWaveform(raw)
        start = time.time()
        last_words = start
        parts, partial = [], ""         # Vosk ends a piece at every short pause; the command is all the pieces
        while self._alive and not self._paused:
            raw = mic.read()
            if not raw:
                mic.close()
                mic = None
                break
            self.level = _level(_floats(raw))
            now = time.time()
            if rec.AcceptWaveform(raw):
                piece = json.loads(rec.Result()).get("text", "")
                partial = ""
                if piece and _strip_wake(" ".join(parts + [piece])):
                    parts.append(piece)
                    last_words = now
            else:
                p = json.loads(rec.PartialResult()).get("partial", "")
                if p != partial:
                    partial = p
                    if _strip_wake(" ".join(parts + [p])):
                        last_words = now
                        self._emit("heard", text=_strip_wake(" ".join(parts + [p])))
            so_far = _strip_wake(" ".join(parts + [partial]))
            if not so_far:
                if now - start > COMMAND_QUIET:
                    break
            elif now - last_words > (END_QUIET_MID if so_far.split()[-1] in MID_PHRASE else END_QUIET):
                break
            if now - start > COMMAND_MAX:
                break
        last = json.loads(rec.FinalResult()).get("text", "")
        if last:
            parts.append(last)
        text = " ".join(parts)
        said = _strip_wake(text)
        if not said:
            self._emit("nothing")
            return mic
        self._set_status("Thinking...")
        r = self.engine.handle_text(said)
        self._answer(said, r)
        return mic

    def _answer(self, said, r):
        """Sends the answer. When JASPER speaks it, the words go out as his voice starts, so they arrive
        together (never more than VOICE_WAIT seconds late, e.g. while a voice is still downloading)."""
        st = {"reply": r.reply, "known": False, "due": False, "sent": False}
        lock = threading.Lock()

        def send(due=True):
            with lock:
                st["due"] = st["due"] or due
                if st["sent"] or not st["due"] or not st["known"]:
                    return          # not time yet, or the reply isn't known yet (send runs again once it is)
                st["sent"] = True
            self._emit("answer", heard=said, reply=st["reply"], action=r.action, ok=r.ok, data=r.data)
        if self.speaker is None:
            st["known"] = True
            send()
            return
        timer = threading.Timer(VOICE_WAIT, send)
        timer.daemon = True
        timer.start()
        try:
            reply = self.speaker.handle(r, on_start=send)   # voice swaps, and says it when talking is on
        except TypeError:                                    # an older speaker without on_start
            reply = self.speaker.handle(r)
            st["due"] = True
        except Exception:
            reply, st["due"] = r.reply, True
        with lock:
            st["reply"], st["known"] = reply, True
        send(due=False)


def _strip_wake(text: str) -> str:
    """The command without the wake words or leftover pieces of them: "hey jasper what's next" -> "what's next"."""
    t = (text or "").strip()
    t = re.sub(r"^(?:(?:hey|hi|okay|ok|a|the)\s+)?(?:jasper|casper|per)\b\s*", "", t)
    return t.strip()
