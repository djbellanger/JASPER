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
