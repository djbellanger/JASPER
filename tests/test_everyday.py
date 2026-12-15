import datetime
import json
import os
import tempfile
import unittest

from jasper import Engine
from jasper.online import Offline, first_sentences


class FakeOnline:
    def __init__(self):
        self.down = False
        self.asked = []

    def _check(self):
        if self.down:
            raise Offline("no network")

    def wiki(self, q):
        self._check()
        self.asked.append(("wiki", q))
        pages = {
            "abraham lincoln": {"title": "Abraham Lincoln", "kind": "standard",
                                "summary": "Abraham Lincoln was the 16th president of the United States, serving "
                                           "from 1861 until his assassination in 1865. He led the U.S. through the "
                                           "Civil War. He was born in Kentucky."},
            "mercury": {"title": "Mercury", "kind": "disambiguation", "summary": "Mercury may refer to:"},
        }
        return pages.get(q)

    def geocode(self, name):
        self._check()
        self.asked.append(("geo", name))
        if name.lower() == "columbus, ohio":
            return {"name": "Columbus, Ohio", "lat": 39.96, "lon": -83.0}
        return None

    def weather(self, lat, lon, fahrenheit=True):
        self._check()
        self.asked.append(("weather", lat, lon, fahrenheit))
        return {"now": {"temp": 41.3, "code": 3, "wind": 5},
                "days": [{"high": 47.2, "low": 33.0, "rain": 60, "code": 61},
                         {"high": 38.0, "low": 25.4, "rain": 10, "code": 73}]}


class EverydayTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.net = FakeOnline()
        self.now = datetime.datetime(2026, 12, 15, 15, 42)    # a Tuesday
        self.eng = self.make()

    def make(self, **kw):
        return Engine(os.path.join(self.tmp, "notes"), log_path=os.path.join(self.tmp, "log"),
                      now=lambda: self.now, settings_path=os.path.join(self.tmp, "settings.json"),
                      online=self.net, **kw)

    def say(self, t):
        return self.eng.handle_text(t)

    def reply(self, t):
        return self.say(t).reply

    # ----- offline
    def test_time_and_date(self):
        for t in ["what time is it", "hey jasper what's the time", "time"]:
            self.assertEqual(self.reply(t), "It's 3:42 PM.", t)
        for t in ["what's the date", "what day is it", "what's today's date"]:
            self.assertEqual(self.reply(t), "It's Tuesday, December 15.", t)
        self.assertEqual(self.say("start a timer for 5 minutes").action, "start_timer")   # not the time

    def test_math(self):
        cases = {
            "what's 12 times 8": "12 times 8 is 96.",
            "12 x 8": "12 times 8 is 96.",
            "what is 15 percent of 80": "15 percent of 80 is 12.",
            "15% of 80": "15 percent of 80 is 12.",
            "100 divided by 7": "100 divided by 7 is 14.29.",
            "square root of 81": "The square root of 81 is 9.",
            "what's twenty five plus seventeen": "25 plus 17 is 42.",
            "calculate 2 plus 3 times 4": "2 plus 3 times 4 is 14.",
            "what is three point five times two": "3.5 times 2 is 7.",
            "how much is one hundred twenty minus 20": "120 minus 20 is 100.",
            "2 to the power of 10": "2 to the power of 10 is 1024.",
            "what's 7 squared": "7 squared is 49.",
            "12*8": "12 times 8 is 96.",
            "1.5 + 2.25": "1.5 plus 2.25 is 3.75.",
        }
        for t, want in cases.items():
            r = self.say(t)
            self.assertEqual((r.action, r.reply), ("calculate", want), t)
        self.assertEqual(self.reply("what's 5 divided by 0"), "You can't divide by zero.")

    def test_conversions(self):
        cases = {
            "convert 5 miles to kilometers": "5 miles is 8.05 kilometers.",
            "how many cups in a liter": "1 liter is 4.23 cups.",
            "70 fahrenheit in celsius": "70 degrees Fahrenheit is 21.11 degrees Celsius.",
            "what's 100 degrees celsius in fahrenheit": "100 degrees Celsius is 212 degrees Fahrenheit.",
            "how many ounces in a pound": "1 pound is 16 ounces.",
            "how many ounces in a cup": "1 cup is 8 fluid ounces.",
            "convert 60 miles per hour to kilometers per hour": "60 miles per hour is 96.56 kilometers per hour.",
            "how many feet in a mile": "1 mile is 5280 feet.",
            "convert 2 kilos to pounds": "2 kilograms is 4.41 pounds.",
            "how many teaspoons in a tablespoon": "1 tablespoon is 3 teaspoons.",
        }
        for t, want in cases.items():
            r = self.say(t)
            self.assertEqual((r.action, r.reply), ("convert", want), t)
        self.assertIn("can't turn", self.reply("convert 5 miles to pounds"))

    def test_days_until(self):
        cases = {
            "how many days until christmas": "10 days until Christmas.",
            "days until new year's": "17 days until New Year's Day.",
            "how long until friday": "3 days until Friday.",
            "how many days until march 3rd": "78 days until March 3, 2027.",
            "how many days until the 20th of december": "5 days until December 20.",
            "days until thanksgiving": "345 days until Thanksgiving.",
            "how many days until tuesday": "7 days until Tuesday.",
            "days until halloween": "320 days until Halloween.",
        }
        for t, want in cases.items():
            self.assertEqual(self.reply(t), want, t)
        self.now = datetime.datetime(2026, 12, 24, 9, 0)
        self.assertEqual(self.reply("how many days until christmas"), "Christmas is tomorrow.")
        self.now = datetime.datetime(2026, 12, 25, 9, 0)
        self.assertEqual(self.reply("how many days until christmas"), "Christmas is today!")
        self.assertFalse(self.say("days until whenever").ok)

    def test_old_commands_still_win(self):
        self.assertEqual(self.say("what's next").action, "what_next")
        self.assertEqual(self.say("who are you").action, "introduce")
        self.assertEqual(self.say("what is your name").action, "introduce")
        self.assertEqual(self.say("how many loops").action, "read_loops")
        self.assertEqual(self.say("the garage light is flickering").action, "unknown")
        self.assertEqual(self.net.asked, [])

    # ----- online
    def test_look_up(self):
        r = self.say("who was abraham lincoln")
        self.assertEqual(r.action, "look_up")
        self.assertEqual(r.reply, "Abraham Lincoln was the 16th president of the United States, serving from 1861 "
                                  "until his assassination in 1865. He led the U.S. through the Civil War. "
                                  "From Wikipedia.")
        self.assertEqual(self.say("tell me about abraham lincoln").data["title"], "Abraham Lincoln")
        self.assertEqual(self.say("what is abraham lincoln").action, "look_up")
        self.assertIn("could mean a few things", self.reply("what is mercury"))
        self.assertIn("couldn't find", self.reply("look up blorbo"))

    def test_web_search(self):
        r = self.say("search for abraham lincoln")
        self.assertEqual((r.action, r.data["query"], r.data["phone"]), ("web_search", "abraham lincoln", True))
        self.assertIn("16th president", r.reply)
        self.assertEqual(self.say("google abraham lincoln").data["query"], "abraham lincoln")

    def test_weather_needs_a_place(self):
        r = self.say("what's the weather")
        self.assertEqual((r.ok, r.data), (False, {"needs_location": True}))
        self.assertEqual(self.reply("set my location to columbus ohio"), "Weather is for Columbus, Ohio now.")
        with open(os.path.join(self.tmp, "settings.json")) as f:
            self.assertEqual(json.load(f)["location"]["name"], "Columbus, Ohio")
        self.assertEqual(self.reply("what's the weather"),
                         "Right now it's 41 and cloudy. Today: high 47, low 33, 60% chance of rain.")

    def test_weather_kinds(self):
        eng = self.eng = self.make(device_location=(40.0, -83.0))    # the phone knows where it is
        self.assertEqual(self.reply("will it rain today"), "Yes, 60% chance of rain today.")
        self.assertEqual(self.reply("will it rain tomorrow"), "Probably not, 10% chance of rain tomorrow.")
        self.assertEqual(self.reply("will it snow tomorrow"), "Yes, snow is likely tomorrow.")
        self.assertEqual(self.reply("weather tomorrow"), "Tomorrow: snowing, high 38, low 25.")
        self.assertEqual(self.reply("is it cold outside"), "It's 41 right now. Today: high 47, low 33.")
        self.reply("use celsius")
        eng.handle_text("weather")
        self.assertEqual(self.net.asked[-1], ("weather", 40.0, -83.0, False))

    def test_offline_switch_and_no_internet(self):
        self.reply("stay offline")
        self.assertIn("I'm offline", self.reply("who was abraham lincoln"))
        self.assertEqual(self.net.asked, [])
        self.reply("go online")
        self.net.down = True
        self.assertEqual(self.reply("who was abraham lincoln"), "Couldn't reach the internet.")
        self.assertEqual(self.reply("what's 2 plus 2"), "2 plus 2 is 4.")       # math never needs it

    def test_first_sentences(self):
        self.assertEqual(first_sentences("Dr. Who is a show. It is long. Very long."),
                         "Dr. Who is a show. It is long.")
