import datetime
import json
import os
import random
import tempfile
import unittest

from jasper import Engine
from jasper import words

MON_0755 = datetime.datetime(2026, 12, 14, 7, 55)   # a Monday


def setup_notes(d):
    os.makedirs(os.path.join(d, "settings"))
    with open(os.path.join(d, "settings", "today.md"), "w") as f:
        f.write("# Today\nOne line per block.\n\n07:00 Wake up, meds, water !now\n"
                "08:00 [Mon Tue Wed Thu Fri] Work !10\n09:00 [Sat] Market\n17:30 Home, eat\n")
    with open(os.path.join(d, "settings", "microtasks.md"), "w") as f:
        f.write("# Micro tasks\n\n- Drink a glass of water\n")
    notes = {
        "2026-12-13_0730_dock-4-belt.md": "# Dock 4 belt squeal\nNoticed: 2026-12-13 07:30\nWho: dock team\n"
                                          "What: Belt squeals\nWhere: dock 4 conveyor\nFix done:\nTags: conveyor\n",
        "2026-12-12_0900_car-low-beams.md": "# Car low beams\nNoticed: 2026-12-12 09:00\nWhere: driveway\nFix done: \n",
        "2026-12-11_1400_sensor-12.md": "# Sensor 12 dirty\nNoticed: 2026-12-11 14:00\nFix done: cleaned 2026-12-11 15:00\n",
        "2026-12-10_0700_buy-milk.md": "# Buy milk\nNoticed: 2026-12-10 07:00\n\nBuy milk\n",
    }
    for n, t in notes.items():
        with open(os.path.join(d, n), "w") as f:
            f.write(t)


class EngineTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        setup_notes(self.d)
        self.log = os.path.join(self.d, "log.jsonl")
        self.eng = Engine(self.d, log_path=self.log, now=lambda: MON_0755, rng=random.Random(1))

    def tearDown(self):
        self.tmp.cleanup()

    def say(self, t):
        return self.eng.handle_text(t)

    def read(self, name):
        with open(os.path.join(self.d, name)) as f:
            return f.read()

    def files(self):
        return sorted(f for f in os.listdir(self.d) if f.endswith(".md"))

    def test_whats_next(self):
        r = self.say("Jasper, what's next?")
        self.assertEqual(r.action, "what_next")
        self.assertEqual(r.reply, "Now: Wake up, meds, water. Next at 8 AM: Work, in 5 minutes.")
        self.assertEqual(r.data["next"]["in_minutes"], 5)

    def test_whats_next_skips_other_days_and_end_of_day(self):
        eng = Engine(self.d, log_path=self.log, now=lambda: datetime.datetime(2026, 12, 14, 18, 0))
        self.assertEqual(eng.handle_text("what's next").reply, "Now: Home, eat. Nothing else today.")

    def test_read_loops(self):
        r = self.say("read my loops")
        self.assertEqual(r.reply, "You have 2 open loops. Oldest is Car low beams, 2 days.")

    def test_quick_note_and_unknown(self):
        r = self.say("quick note call the vet tomorrow")
        self.assertEqual(r.action, "quick_note")
        body = self.read(r.data["file"])
        self.assertEqual(body, "# Call the vet tomorrow\nNoticed: 2026-12-14 07:55\n\nCall the vet tomorrow\n")
        self.assertTrue(r.data["file"].startswith("2026-12-14_0755_call-the-vet-tomorrow"))
        before = len(self.files())
        r = self.say("the garage light is flickering")       # not a command: nothing is saved
        self.assertEqual((r.action, r.ok), ("unknown", False))
        self.assertIn("note", r.reply)
        self.assertEqual(len(self.files()), before)

    def test_quick_note_without_text_asks_host(self):
        r = self.say("quick note")
        self.assertEqual(r.data, {"open": "quick"})
        self.assertEqual(len(self.files()), 4)

    def test_new_problem_is_an_open_loop(self):
        r = self.say("new problem about the jammed conveyor at dock two")
        body = self.read(r.data["file"])
        self.assertIn("What: Jammed conveyor at dock two\n", body)
        self.assertIn("Fix done: \n", body)
        self.assertEqual(len(self.eng.notes.open_loops()), 3)

    def test_close_loop_by_name(self):
        r = self.say("close loop for the car")
        self.assertEqual(r.reply, "Closed: Car low beams. Nice.")
        self.assertIn("Fix done: done 2026-12-14 07:55", self.read(r.data["file"]))
        self.assertEqual([lp["title"] for lp in self.eng.notes.open_loops()], ["Dock 4 belt squeal"])

    def test_close_loop_by_place_and_misheard(self):
        self.assertEqual(self.say("close loop dock four conveyer").reply, "Closed: Dock 4 belt squeal. Nice.")

    def test_close_loop_unclear(self):
        r = self.say("close loop")
        self.assertFalse(r.ok)
        self.assertIn("Which one", r.reply)
        r = self.say("close loop banana")
        self.assertFalse(r.ok)
        self.assertEqual(len(self.eng.notes.open_loops()), 2)

    def test_spin(self):
        r = self.say("spin")
        self.assertEqual(r.action, "spin")
        self.assertTrue(r.reply.startswith("Try this: "))

    def test_timer(self):
        self.assertEqual(self.say("start timer twenty five minutes").data["minutes"], 25)
        self.assertEqual(self.say("set a timer for 5 minutes").data["minutes"], 5)
        self.assertEqual(self.say("start timer").data["minutes"], 10)
        self.assertEqual(self.say("timer one hour").reply, "Timer set for 1 hour.")

    def test_alarm(self):
        def at(t):
            r = self.say(t)
            self.assertEqual(r.action, "set_alarm", t)
            return (r.data["hour"], r.data["minute"]) if r.ok else None
        self.assertEqual(at("set an alarm for 6:30"), (18, 30))     # 7:55 am now, so 6:30 next is pm
        self.assertEqual(at("set an alarm for 6:30 am"), (6, 30))
        self.assertEqual(at("wake me up at 7 a.m."), (7, 0))
        self.assertEqual(at("alarm 5 45 pm"), (17, 45))
        self.assertEqual(at("set alarm 630"), (18, 30))
        self.assertEqual(at("set an alarm for seven thirty pm"), (19, 30))
        self.assertEqual(at("set an alarm for six forty five in the morning"), (6, 45))
        self.assertEqual(at("alarm for seven oh five"), (19, 5))
        self.assertEqual(at("alarm 8"), (8, 0))      # 8 am comes up first
        self.assertEqual(at("alarm for 17:15"), (17, 15))
        self.assertEqual(at("alarm 12 pm"), (12, 0))
        self.assertEqual(at("alarm 12 am"), (0, 0))
        self.assertEqual(at("alarm at noon"), (12, 0))
        self.assertIsNone(at("set an alarm"))
        self.assertEqual(self.say("set an alarm").reply, "What time?")
        r = self.say("set an alarm for 6:30 am")
        self.assertEqual((r.reply, r.data["say"], r.data["phone"]), ("That only works on the phone.", "6:30 AM", True))

    def test_alarm_without_am_pm_at_night(self):
        eng = Engine(self.d, log_path=self.log, now=lambda: datetime.datetime(2026, 12, 14, 22, 0))
        self.assertEqual(eng.handle_text("alarm for 7").data["hour"], 7)
        self.assertEqual(eng.handle_text("alarm for 11").data["hour"], 23)

    def test_call(self):
        r = self.say("call Sam")
        self.assertEqual((r.action, r.data["who"]), ("call", "sam"))
        self.assertNotIn("number", r.data)
        self.assertEqual(self.say("phone 555 1234").data["number"], "5551234")
        self.assertFalse(self.say("call").ok)
        self.assertEqual(len(self.files()), 4)

    def test_open_app(self):
        self.assertEqual(self.say("open Spotify").data["app"], "spotify")
        self.assertEqual(self.say("launch the camera app").data["app"], "camera")
        self.assertEqual(self.say("open loops").action, "read_loops")
        self.assertEqual(self.say("open my loops").action, "read_loops")
        self.assertEqual(self.say("start timer").action, "start_timer")
        self.assertFalse(self.say("open").ok)

    def test_flashlight(self):
        st = lambda t: self.say(t).data["state"]
        self.assertEqual(st("flashlight on"), "on")
        self.assertEqual(st("turn off the flashlight"), "off")
        self.assertEqual(st("turn the flashlight on"), "on")
        self.assertEqual(st("torch"), "toggle")
        self.assertEqual(st("flashlight"), "toggle")
        r = self.say("turn on the lights")         # lights are not the flashlight
        self.assertEqual(r.action, "unknown")

    def test_music(self):
        key = lambda t: (self.say(t).action, self.say(t).data["key"])
        self.assertEqual(key("play music"), ("music", "play"))
        self.assertEqual(key("pause"), ("music", "pause"))
        self.assertEqual(key("stop the music"), ("music", "pause"))
        self.assertEqual(key("resume"), ("music", "play"))
        self.assertEqual(key("next song"), ("music", "next"))
        self.assertEqual(key("skip"), ("music", "next"))
        self.assertEqual(key("previous song"), ("music", "previous"))
        self.assertEqual(key("go back a song"), ("music", "previous"))

    def test_introduce(self):
        for t in ["introduce yourself", "hey jasper introduce yourself", "who are you", "what does jasper stand for"]:
            r = self.say(t)
            self.assertEqual((r.action, r.data), ("introduce", {"show": "intro"}), t)
        self.assertIn("Just Another Smart Personal Errand Robot", r.reply)

    def test_set_voice(self):
        cases = {"use voice 4": 4, "hey jasper use voice number three": 3, "switch to voice ten": 10,
                 "change voice to 2": 2, "use voice for": 4, "voice number one": 1, "change your voice to seven": 7}
        for t, n in cases.items():
            r = self.say(t)
            self.assertEqual((r.action, r.data, r.ok), ("set_voice", {"voice": n}, True), t)
        self.assertEqual(self.say("next voice").data, {"step": "next"})
        self.assertEqual(self.say("try a different voice").data, {"step": "next"})
        self.assertEqual(self.say("previous voice").data, {"step": "previous"})
        self.assertFalse(self.say("use voice 11").ok)
        self.assertFalse(self.say("use voice").ok)
        self.assertEqual(self.say("voice note buy milk").action, "unknown")   # not a voice command

    def test_list_voices_and_speaking(self):
        self.assertEqual(self.say("which voice is this").action, "list_voices")
        self.assertEqual(self.say("be quiet").data, {"speak": False})
        self.assertEqual(self.say("stop talking").data, {"speak": False})
        self.assertEqual(self.say("talk out loud").data, {"speak": True})

    def test_nothing_heard(self):
        self.assertEqual(self.say("  jasper ").action, "none")
        self.assertEqual(len(self.files()), 4)

    def test_log(self):
        self.say("what's next")
        self.eng.handle_text("spin", confidence=0.91)
        with open(self.log) as f:
            lines = [json.loads(ln) for ln in f]
        self.assertEqual([(x["action"], x["confidence"]) for x in lines], [("what_next", None), ("spin", 0.91)])

    def test_missing_folder_does_not_crash(self):
        eng = Engine(os.path.join(self.d, "nope"), log_path=self.log, now=lambda: MON_0755)
        for t in ["what's next", "read my loops", "spin", "close loop car"]:
            self.assertFalse(eng.handle_text(t).reply == "")
        self.assertFalse(os.path.exists(os.path.join(self.d, "nope", "settings")))

    def test_grammar(self):
        g = self.eng.grammar()
        self.assertIn("what's next", g)
        self.assertIn("read my loops", g)


class WordsTest(unittest.TestCase):
    def test_numbers(self):
        self.assertEqual([words.number(t) for t in ["twenty five", "15", "fifteen minutes", "half an hour", "none"]],
                         [25, 15, 15, 30, None])

    def test_say(self):
        self.assertEqual(words.say_time("17:30"), "5:30 PM")
        self.assertEqual(words.duration(75), "1 hour 15 minutes")
        self.assertEqual(words.duration(1), "1 minute")


if __name__ == "__main__":
    unittest.main()


class DictStore:
    """Stands in for a host that isn't a plain folder (the phone). read() returns None for missing files,
    like a Java null would."""

    def __init__(self, files, can_write=True):
        self.files, self.can_write = dict(files), can_write

    def names(self):
        return [n for n in self.files if "/" not in n]

    def read(self, path):
        return self.files.get(path)

    def write(self, name, text):
        if self.can_write:
            self.files[name] = text
        return self.can_write


class StoreTest(unittest.TestCase):
    def make(self, can_write=True):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        setup_notes(tmp.name)
        files = {}
        for root, _, names in os.walk(tmp.name):
            for n in names:
                p = os.path.join(root, n)
                with open(p) as f:
                    files[os.path.relpath(p, tmp.name)] = f.read()
        self.store = DictStore(files, can_write)
        return Engine(self.store, log_path=os.path.join(tmp.name, "log.jsonl"), now=lambda: MON_0755,
                      rng=random.Random(1))

    def test_reads_through_store(self):
        eng = self.make()
        self.assertEqual(eng.handle_text("what's next").reply,
                         "Now: Wake up, meds, water. Next at 8 AM: Work, in 5 minutes.")
        self.assertIn("2 open loops", eng.handle_text("read my loops").reply)

    def test_writes_through_store(self):
        eng = self.make()
        r = eng.handle_text("quick note buy bread")
        self.assertTrue(r.ok)
        self.assertIn("Noticed: 2026-12-14 07:55", self.store.files[r.data["file"]])
        r = eng.handle_text("close loop car")
        self.assertTrue(r.ok)
        self.assertIn("Fix done: done 2026-12-14 07:55", self.store.files["2026-12-12_0900_car-low-beams.md"])

    def test_missing_settings_are_fine(self):
        eng = self.make()
        del self.store.files[os.path.join("settings", "today.md")]
        self.assertTrue(eng.handle_text("what's next").reply)

    def test_failed_save_says_so(self):
        eng = self.make(can_write=False)
        for t in ("quick note buy bread", "new problem gate stuck", "remember the bins"):
            r = eng.handle_text(t)
            self.assertFalse(r.ok, t)
            self.assertIn("couldn't save", r.reply)
        self.assertFalse(eng.handle_text("close loop car").ok)


class HelpTest(unittest.TestCase):
    """Help lists only what the device it runs on can do."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        setup_notes(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def engine(self, device):
        return Engine(self.tmp.name, log_path=os.path.join(self.tmp.name, "log.jsonl"), now=lambda: MON_0755,
                      device=device)

    def test_pi_help_has_no_phone_commands(self):
        r = self.engine("pi").handle_text("help")
        for phone in ("alarm", "call", "open an app", "flashlight", "music", "search for"):
            self.assertNotIn(phone, r.reply)
        self.assertIn("what's next", r.reply)
        self.assertIn("start timer", r.reply)
        self.assertIn("weather", r.reply)
        self.assertNotIn("set_alarm", r.data["commands"])
        self.assertNotIn("web_search", r.data["commands"])
        self.assertIn("read_loops", r.data["commands"])
        self.assertEqual(r.data["device"], "pi")

    def test_phone_help_has_everything(self):
        r = self.engine("phone").handle_text("what can you do")
        for phone in ("alarm", "call", "flashlight", "music", "search for", "what's next", "weather"):
            self.assertIn(phone, r.reply)
        self.assertIn("set_alarm", r.data["commands"])
        self.assertIn("web_search", r.data["commands"])

    def test_device_defaults_to_android_or_pi(self):
        old = os.environ.pop("ANDROID_DATA", None)
        try:
            self.assertEqual(self.engine(None).device, "pi")
            os.environ["ANDROID_DATA"] = "/data"
            self.assertEqual(self.engine(None).device, "phone")
        finally:
            os.environ.pop("ANDROID_DATA", None)
            if old is not None:
                os.environ["ANDROID_DATA"] = old


class MisheardTest(unittest.TestCase):
    """Speech-to-text often gets the first word wrong; the command still counts."""
    def test_misheard_first_word(self):
        from jasper.engine import _match
        for said, place in (("that my location to salt lake city utah", "salt lake city utah"),
                            ("semi location to boise idaho", "boise idaho"),
                            ("set my locations in salt lake city", "salt lake city"),
                            ("set my location to salt lake city utah", "salt lake city utah")):
            self.assertEqual(_match(said), ("set_location", place), said)

    def test_ordinary_words_arent_taken_for_commands(self):
        from jasper.engine import _match
        for said in ("buy milk", "the location of the meeting is room four", "conveyor belt is squealing"):
            self.assertEqual(_match(said)[0], None, said)
