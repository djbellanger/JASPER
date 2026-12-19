import json
import os
import tempfile
import time
import unittest

from jasper import Engine
from jasper.speaker import Speaker, VOICES


class SpeakerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.ran, self.fetched = [], []

        def run(cmd, stdin_text):
            self.ran.append((cmd, stdin_text))
            return 0

        def fetch(url, path):
            self.fetched.append(url)
            with open(path, "w") as f:
                f.write("x")

        self.make = lambda: Speaker(data_dir=os.path.join(self.tmp, "data"),
                                    settings=os.path.join(self.tmp, "voice.json"), run=run, fetch=fetch)
        self.sp = self.make()
        self.eng = Engine(notes_dir=os.path.join(self.tmp, "notes"), log_path=os.path.join(self.tmp, "log"))
        os.makedirs(os.path.join(self.tmp, "data", "piper"))
        open(os.path.join(self.tmp, "data", "piper", "piper"), "w").close()   # Piper already there

    def ask(self, text):
        return self.sp.handle(self.eng.handle_text(text))

    def wait(self):
        for _ in range(100):
            if self.sp._q.empty() and not self.sp.talking:
                return
            time.sleep(0.02)

    def test_silent_until_a_voice_is_picked(self):
        self.assertFalse(self.sp.speak)
        self.ask("what's next")
        self.wait()
        self.assertEqual(self.ran, [])

    def test_speak_by_default_until_told_quiet(self):
        sp = Speaker(data_dir=os.path.join(self.tmp, "data"), settings=os.path.join(self.tmp, "hub.json"),
                     run=lambda c, t: self.ran.append((c, t)) or 0, fetch=lambda u, p: None, speak_default=True)
        self.assertTrue(sp.speak)
        sp.handle(self.eng.handle_text("be quiet"))
        again = Speaker(data_dir=os.path.join(self.tmp, "data"), settings=os.path.join(self.tmp, "hub.json"),
                        run=lambda c, t: 0, fetch=lambda u, p: None, speak_default=True)
        self.assertFalse(again.speak)      # a "be quiet" is remembered

    def test_use_voice_downloads_it_and_speaks_in_it(self):
        reply = self.ask("hey jasper use voice 4")
        self.assertEqual(reply, "This is voice 4, American woman, brighter.")
        self.wait()
        self.assertTrue(self.fetched[0].endswith("en_US-amy-low.onnx.json"))
        piper_cmd, said = self.ran[0]
        self.assertIn("en_US-amy-low.onnx", piper_cmd[2])
        self.assertEqual(said, reply)
        self.assertEqual(self.ran[1][0][0], "aplay")
        # remembered across restarts, and not downloaded twice
        with open(os.path.join(self.tmp, "voice.json")) as f:
            self.assertEqual(json.load(f), {"voice": 4, "speak": True})
        self.sp = self.make()
        self.assertEqual(self.sp.voice, 4)
        self.ask("what's next")
        self.wait()
        self.assertEqual(len(self.fetched), 2)

    def test_next_and_previous_wrap_around(self):
        self.ask("use voice 10")
        self.ask("next voice")
        self.assertEqual(self.sp.voice, 1)
        self.ask("previous voice")
        self.assertEqual(self.sp.voice, len(VOICES))

    def test_be_quiet_and_talk(self):
        self.ask("use voice 2")
        self.ask("be quiet")
        self.assertFalse(self.sp.speak)
        self.assertIn("not talking out loud", self.ask("which voice is this"))
        self.ask("talk out loud")
        self.assertTrue(self.sp.speak)

    def test_no_internet_doesnt_break(self):
        def fetch(url, path):
            raise OSError("offline")
        self.sp._fetch = fetch
        self.ask("use voice 3")
        self.wait()
        self.assertFalse(any(c[0] == "aplay" for c, _ in self.ran))


FAKE_PIPER = """#!/usr/bin/env python3
import os, sys, time
with open(os.environ["FAKE_LOG"], "a") as f:
    f.write("start\\n")
for line in sys.stdin:
    with open(os.environ["FAKE_LOG"], "a") as f:
        f.write("say " + line)
    for _ in range(2):                       # two sentences, 0.2 s of sound each at 16 kHz
        sys.stdout.buffer.write(b"\\0" * 6400)
        sys.stdout.buffer.flush()
        time.sleep(0.1)
"""
FAKE_APLAY = """#!/usr/bin/env python3
import os, sys
n = len(sys.stdin.buffer.read())
with open(os.environ["FAKE_LOG"], "a") as f:
    f.write("played %d\\n" % n)
"""


class StreamTest(unittest.TestCase):
    """Piper stays running with the voice loaded, and its sound streams to the speaker."""
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.log = os.path.join(self.tmp, "log")
        os.environ["FAKE_LOG"] = self.log
        data = os.path.join(self.tmp, "data")
        os.makedirs(os.path.join(data, "piper"))
        os.makedirs(os.path.join(data, "voices"))
        for path, text in ((os.path.join(data, "piper", "piper"), FAKE_PIPER),
                           (os.path.join(self.tmp, "aplay"), FAKE_APLAY)):
            with open(path, "w") as f:
                f.write(text)
            os.chmod(path, 0o755)
        name, lang, q, _ = VOICES[1]
        model = os.path.join(data, "voices", f"{lang}-{name}-{q}.onnx")
        open(model, "w").close()
        with open(model + ".json", "w") as f:
            json.dump({"audio": {"sample_rate": 16000}}, f)
        self.sp = Speaker(data_dir=data, settings=os.path.join(self.tmp, "voice.json"), speak_default=True,
                          stream=True, all_voices=False, aplay=os.path.join(self.tmp, "aplay"),
                          fetch=lambda u, p: None)

    def tearDown(self):
        self.sp._close_voice()

    def lines(self):
        with open(self.log) as f:
            return f.read().splitlines()

    def wait_quiet(self, secs=5):
        end = time.time() + secs
        while time.time() < end and (self.sp.busy() or not self.sp._q.empty()):
            time.sleep(0.02)

    def test_voice_is_loaded_before_the_first_answer(self):
        for _ in range(100):
            if os.path.exists(self.log):
                break
            time.sleep(0.02)
        self.assertEqual(self.lines(), ["start"])

    def test_streams_and_stays_busy_until_the_sound_has_played(self):
        t0 = time.time()
        self.sp.say("Now: Work. Next at 5:30: Home, eat.")
        time.sleep(0.15)
        self.assertTrue(self.sp.busy())         # the mic is ignored while he talks
        self.wait_quiet()
        self.assertGreater(time.time() - t0, 0.4)    # 0.4 s of sound, all of it covered
        self.sp.say("Saved: Buy tape.")
        self.wait_quiet()
        lines = self.lines()
        self.assertEqual(lines.count("start"), 1)    # one Piper for both answers: the voice stays loaded
        self.assertIn("say Now: Work. Next at 5:30: Home, eat.", lines)
        self.assertEqual(lines.count("played 12800"), 2)   # every sentence reached the speaker

    def test_on_start_runs_as_the_sound_starts(self):
        self.wait_quiet()
        started = []
        t0 = time.time()
        self.sp.say("Saved: Buy tape.", on_start=lambda: started.append(time.time()))
        self.wait_quiet()
        self.assertEqual(len(started), 1)
        self.assertLess(started[0] - t0, 0.4)       # long before the 0.4 s of sound has finished


class VoiceStartsTest(unittest.TestCase):
    def test_a_long_first_sentence_starts_from_its_first_comma(self):
        from jasper.speaker import _pieces
        self.assertEqual(_pieces("Your next block is Gym at the gym, at 6, then dinner."),
                         ["Your next block is Gym at the gym,", "at 6, then dinner."])
        self.assertEqual(_pieces("Saved: Buy tape."), ["Saved: Buy tape."])
        self.assertEqual(_pieces("Now: Work, then Home. Next at 5:30: Home, eat."),
                         ["Now: Work, then Home. Next at 5:30: Home, eat."])     # short first sentence: as is


class SharedVoiceTest(unittest.TestCase):
    """The voice pick syncs through FieldNotes/settings/jasper-voice.json; talking out loud stays per device."""
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.shared = os.path.join(self.tmp, "FieldNotes", "settings", "jasper-voice.json")
        self.eng = Engine(notes_dir=os.path.join(self.tmp, "notes"), log_path=os.path.join(self.tmp, "log"))

    def make(self, name, speak=False):
        return Speaker(data_dir=os.path.join(self.tmp, "data"), settings=os.path.join(self.tmp, name + ".json"),
                       run=lambda c, t: 0, fetch=lambda u, p: open(p, "w").close(), shared=self.shared,
                       speak_default=speak)

    def test_a_pick_on_one_device_is_followed_by_the_others(self):
        kitchen, desk = self.make("kitchen", speak=True), self.make("desk")
        kitchen.handle(self.eng.handle_text("switch to voice 9"))
        with open(self.shared) as f:
            self.assertEqual(json.load(f)["voice"], 9)
        reply = desk.handle(self.eng.handle_text("what voice is this"))
        self.assertEqual(desk.voice, 9)
        self.assertIn("voice 9", reply)
        self.assertFalse(desk.speak)                        # talking out loud is still the desk's own choice
        self.assertEqual(self.make("garage").voice, 9)      # a device starting up follows it too

    def test_a_pick_written_elsewhere_is_followed(self):
        sp = self.make("pi")
        os.makedirs(os.path.dirname(self.shared))
        with open(self.shared, "w") as f:
            json.dump({"voice": 4, "name": "amy"}, f)        # e.g. the phone picked voice 4
        sp.say("hello")
        self.assertEqual(sp.voice, 4)
        with open(os.path.join(self.tmp, "pi.json")) as f:
            self.assertEqual(json.load(f)["voice"], 4)      # remembered here too, for when the file's away

    def test_a_bad_shared_file_is_ignored(self):
        os.makedirs(os.path.dirname(self.shared))
        for text in ("not json", '{"voice": 42}', "[]"):
            with open(self.shared, "w") as f:
                f.write(text)
            sp = self.make("pi")
            sp.say("hi")
            self.assertEqual(sp.voice, 1)


class AllVoicesTest(unittest.TestCase):
    def test_other_voices_download_in_the_background(self):
        tmp = tempfile.mkdtemp()
        data = os.path.join(tmp, "data")
        os.makedirs(os.path.join(data, "piper"))
        open(os.path.join(data, "piper", "piper"), "w").close()
        got = []

        def fetch(url, path):
            got.append(url)
            with open(path, "w") as f:
                f.write("x")
        sp = Speaker(data_dir=data, settings=os.path.join(tmp, "voice.json"), run=lambda c, t: 0, fetch=fetch,
                     all_voices=True)
        self.assertEqual(sp.voices_on_hand(), 0)   # nothing until Piper and a first voice are here
        self.assertEqual(got, [])
        sp._voice_model(1)                         # the first voice, as the first answer would
        sp._get_all_voices()
        for _ in range(200):
            if sp.voices_on_hand() == len(VOICES) and not sp._getting_all:
                break
            time.sleep(0.02)
        self.assertEqual(sp.voices_on_hand(), len(VOICES))
        self.assertEqual(len(got), 2 * len(VOICES))   # each voice and its settings, once
