import os
import threading
import time
import unittest
import wave

from jasper import listener
from jasper.listener import Listener, _strip_wake

CLIPS = os.environ.get("JASPER_TEST_CLIPS")   # a folder of 16 kHz wavs, for a manual check with sherpa-onnx


class StripTest(unittest.TestCase):
    def test_strip_wake(self):
        self.assertEqual(_strip_wake("hey jasper what's next"), "what's next")
        self.assertEqual(_strip_wake("jasper introduce yourself"), "introduce yourself")
        self.assertEqual(_strip_wake("per use voice four"), "use voice four")
        self.assertEqual(_strip_wake("hey jasper"), "")
        self.assertEqual(_strip_wake(""), "")
        self.assertEqual(_strip_wake("note buy milk"), "note buy milk")


class FakeMic:
    def __init__(self, raw):
        self.raw, self.pos = raw, 0

    def read(self):
        b = self.raw[self.pos:self.pos + listener.CHUNK * 2]
        self.pos += len(b)
        return b

    def close(self):
        pass


class FakeRec:
    """Stands in for Vosk: says it heard `text` once it has had a second of audio."""
    def __init__(self, text):
        self.text, self.n = text, 0

    def AcceptWaveform(self, raw):
        self.n += 1
        return self.n == 10

    def Result(self):
        return '{"text": "%s"}' % self.text

    def PartialResult(self):
        return '{"partial": "%s"}' % (self.text if self.n > 3 else "")

    def FinalResult(self):
        return self.Result()


class FakeEngine:
    def __init__(self):
        self.asked = []

    def handle_text(self, t):
        self.asked.append(t)
        from jasper import Result
        return Result("what_next", "Next: lunch.", {}, heard=t)


@unittest.skipUnless(CLIPS, "set JASPER_TEST_CLIPS to a folder of wavs to run")
class WakeTest(unittest.TestCase):
    def run_clip(self, path):
        with wave.open(path) as w:
            assert w.getframerate() == 16000 and w.getsampwidth() == 2
            raw = b"\0" * 16000 + w.readframes(w.getnframes()) + b"\0" * 64000
        events, eng = [], FakeEngine()
        lis = Listener(eng, on_event=lambda k, d: events.append(k), mic=lambda: FakeMic(raw), auto_install=False,
                       speaker=None)
        lis._new_vosk = lambda: FakeRec("hey jasper what's next")
        lis._alive = True
        kws = lis._spotter()
        # run until the fake mic runs dry
        orig = FakeMic.read
        lis._loop_done = False
        lis._alive = True
        mic = lis.open_mic()
        lis.open_mic = lambda: mic if not lis._loop_done else None

        def stop_when_dry(self_):
            b = orig(self_)
            if not b:
                lis._alive = False
            return b
        FakeMic.read = stop_when_dry
        try:
            lis._loop(kws)
        finally:
            FakeMic.read = orig
        return events, eng.asked

    def test_clips(self):
        hits = misses = falses = 0
        for f in sorted(os.listdir(CLIPS)):
            if not f.endswith(".wav"):
                continue
            events, asked = self.run_clip(os.path.join(CLIPS, f))
            woke = "wake" in events
            if f.startswith("pos"):
                hits += woke
                misses += not woke
                if woke:
                    self.assertEqual(asked, ["what's next"])
                    self.assertIn("answer", events)
            else:
                falses += woke
        print(f"\nwake clips: {hits} caught, {misses} missed, {falses} false wakes")
        self.assertEqual(falses, 0)
        self.assertGreater(hits, 0)


class AutoSpeakerTest(unittest.TestCase):
    def test_auto_speaker_talks_out_loud_by_default(self):
        """On the Pi, Hey Jasper speaks its answers unless told "be quiet"."""
        import jasper.speaker as speaker_mod
        made = []

        class FakeSpeaker:
            def __init__(self, **kw):
                made.append(kw)

        real = speaker_mod.Speaker
        speaker_mod.Speaker = FakeSpeaker
        try:
            lis = Listener(object(), auto_install=False)
        finally:
            speaker_mod.Speaker = real
        self.assertIsInstance(lis.speaker, FakeSpeaker)
        self.assertTrue(made[0].get("speak_default"))


class VoiceWithTextTest(unittest.TestCase):
    """The answer's words go out as JASPER's voice starts, so they arrive together."""
    def make(self, speaker):
        events = []
        lis = Listener(FakeEngine(), on_event=lambda k, d: events.append((time.time(), k, d)), speaker=speaker,
                       mic=lambda: None)
        return lis, events

    def answer(self, lis):
        from jasper import Result
        t0 = time.time()
        lis._answer("what's next", Result("what_next", "Next: lunch.", {}, heard="what's next"))
        return t0

    def wait_for(self, events, secs=2):
        end = time.time() + secs
        while time.time() < end and not any(k == "answer" for _, k, _ in events):
            time.sleep(0.01)
        return [(t, d) for t, k, d in events if k == "answer"]

    def test_words_wait_for_the_voice(self):
        class Talks:
            def handle(self, r, on_start=None):
                threading.Timer(0.3, on_start).start()     # his voice starts 0.3 s later
                return "Next: lunch, then gym."            # the reply as rewritten by the speaker
        lis, events = self.make(Talks())
        t0 = self.answer(lis)
        got = self.wait_for(events)
        self.assertEqual(len(got), 1)
        self.assertGreaterEqual(got[0][0] - t0, 0.28)
        self.assertEqual(got[0][1]["reply"], "Next: lunch, then gym.")

    def test_quiet_speaker_sends_at_once_with_its_reply(self):
        class Quiet:
            def handle(self, r, on_start=None):
                on_start()                                 # not talking: right away, before handle returns
                return "This is voice 9."
        lis, events = self.make(Quiet())
        t0 = self.answer(lis)
        got = self.wait_for(events)
        self.assertLess(got[0][0] - t0, 0.1)
        self.assertEqual(got[0][1]["reply"], "This is voice 9.")

    def test_never_waits_long_for_a_voice_that_doesnt_start(self):
        class Stuck:
            def handle(self, r, on_start=None):
                return r.reply                             # e.g. the voice is still downloading
        old, listener.VOICE_WAIT = listener.VOICE_WAIT, 0.2
        try:
            lis, events = self.make(Stuck())
            self.answer(lis)
            got = self.wait_for(events)
        finally:
            listener.VOICE_WAIT = old
        self.assertEqual(len(got), 1)
        time.sleep(0.3)
        self.assertEqual(len([1 for _, k, _ in events if k == "answer"]), 1)   # only once


class WholeCommandTest(unittest.TestCase):
    """A short pause doesn't end the command: "set my location to ... salt lake city utah" is heard whole."""
    class ScriptedRec:
        """Plays a script, one step per 0.05 s of audio: ("p", text) a partial, ("f", text) a finished piece."""
        def __init__(self, script):
            self.script, self.i, self.cur = script, -1, ("p", "")

        def AcceptWaveform(self, raw):
            self.i += 1
            self.cur = self.script[self.i] if self.i < len(self.script) else ("p", "")
            return self.cur[0] == "f"

        def Result(self):
            return '{"text": "%s"}' % self.cur[1]

        def PartialResult(self):
            return '{"partial": "%s"}' % (self.cur[1] if self.cur[0] == "p" else "")

        def FinalResult(self):
            return '{"text": ""}'

    class SlowMic:
        def read(self):
            time.sleep(0.05)
            return b"\0" * 3200

        def close(self):
            pass

    def hear(self, script):
        eng = FakeEngine()
        lis = Listener(eng, on_event=lambda k, d: None, speaker=None, mic=lambda: None)
        lis._alive = True
        lis._new_vosk = lambda: self.ScriptedRec(script)
        old = listener.END_QUIET, listener.END_QUIET_MID
        listener.END_QUIET, listener.END_QUIET_MID = 0.3, 1.0
        try:
            t0 = time.time()
            lis._command(self.SlowMic(), [])
            return eng.asked, time.time() - t0
        finally:
            listener.END_QUIET, listener.END_QUIET_MID = old

    def test_a_pause_mid_phrase_waits_for_the_rest(self):
        script = ([("p", "set my")] * 4 + [("f", "set my location to")] + [("p", "")] * 12     # a 0.6 s breath
                  + [("p", "salt lake")] * 4 + [("f", "salt lake city utah")])
        asked, _ = self.hear(script)
        self.assertEqual(asked, ["set my location to salt lake city utah"])

    def test_a_finished_command_ends_soon_after_the_last_word(self):
        asked, took = self.hear([("p", "what time")] * 4 + [("f", "what time is it")])
        self.assertEqual(asked, ["what time is it"])
        self.assertLess(took, 0.25 + 0.3 + 0.3)      # speech, then the short quiet, not the long one

    def test_nothing_said_gives_up(self):
        old = listener.COMMAND_QUIET
        listener.COMMAND_QUIET = 0.3
        try:
            asked, _ = self.hear([])
        finally:
            listener.COMMAND_QUIET = old
        self.assertEqual(asked, [])
