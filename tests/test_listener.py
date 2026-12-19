import os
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
