"""The JASPER engine: text in, one action and a short reply out.

Phase 1 of docs/DESIGN.md. No screen, no microphone: a host (the Field Station, later a robot) passes in
what was heard and shows or speaks the reply. The engine can only do what is in COMMANDS, its allow-list.
"""
from __future__ import annotations

import datetime
import difflib
import json
import os
import random
import re
import time
from dataclasses import dataclass, field

from . import everyday, words
from .everyday import MathError
from .hub import AppError, AppMissing
from .notes import DAYS, Notes


@dataclass
class Result:
    action: str            # which command ran, e.g. "read_loops"; "none" if nothing was heard
    reply: str             # one or two short sentences, ready to show or speak
    data: dict = field(default_factory=dict)   # details the host can draw on screen
    heard: str = ""        # the text as received
    ok: bool = True        # False when the command couldn't be done (the reply says why)


# The allow-list. Each command: its action name and the phrases that start it.
# Phrases are matched at the start of the cleaned text; anything after the phrase is the command's subject.
COMMANDS = [
    ("what_next", ["what's next", "whats next", "what is next", "what now", "what should i do",
                   "what do i do now", "what do i do", "next up", "what's now", "what am i doing"]),
    ("read_loops", ["read my loops", "read loops", "open loops", "my loops", "how many loops",
                    "what's open", "whats open", "read my open loops", "open my loops", "open my open loops"]),
    ("new_problem", ["new problem", "problem note", "new problem note", "log a problem", "problem"]),
    ("quick_note", ["quick note", "new note", "take a note", "note that", "note", "remember that", "remember"]),
    ("close_loop", ["close loop", "close the loop", "close", "mark done", "finished", "done with"]),
    ("spin", ["spin", "give me something", "give me a task", "pick something", "one thing"]),
    ("start_timer", ["start timer", "start a timer", "set a timer", "set timer", "timer"]),
    # Phone commands (docs/DESIGN.md, stage D): the engine works out what was asked, the phone does it.
    ("set_alarm", ["set an alarm", "set alarm", "set the alarm", "set my alarm", "alarm", "wake me up", "wake me"]),
    ("call", ["call", "phone", "dial"]),
    ("open_app", ["open", "launch", "start", "open the app", "open app"]),
    ("flashlight", ["flashlight", "torch", "turn on the flashlight", "turn off the flashlight",
                    "turn on flashlight", "turn off flashlight", "turn the flashlight on", "turn the flashlight off",
                    "turn on the torch", "turn off the torch", "turn on torch", "turn off torch",
                    "switch on the flashlight", "switch off the flashlight"]),
    ("music", ["play music", "play", "pause", "pause music", "pause the music", "stop music", "stop the music",
               "resume", "resume music", "unpause", "next song", "next track", "skip", "skip song",
               "skip this song", "previous song", "previous track", "last song", "go back a song"]),
    ("introduce", ["introduce yourself", "who are you", "what are you", "what's your name", "whats your name",
                   "what is your name", "what does jasper stand for", "tell me about yourself"]),
    # Voices (docs/DESIGN.md, "Voices"): the engine works out which one, each device does the swap.
    ("set_voice", ["use voice", "use voice number", "switch to voice", "switch voice to", "switch voices",
                   "change voice to", "change the voice to", "change your voice to", "change voice",
                   "change your voice", "set voice to", "set the voice to", "voice number", "next voice",
                   "previous voice", "last voice", "different voice", "try another voice", "another voice",
                   "new voice", "try a different voice"]),
    ("list_voices", ["list voices", "list the voices", "list your voices", "what voices are there",
                     "what voices do you have", "which voice is this", "what voice is this",
                     "which voice are you using", "what voice are you using", "how many voices"]),
    ("speak_replies", ["talk out loud", "speak out loud", "answer out loud", "speak replies", "speak answers",
                       "turn on speaking", "start talking", "talk to me", "be quiet", "stay quiet",
                       "stop talking", "turn off speaking", "quiet mode", "mute yourself", "silent mode"]),
    # Everyday commands (docs/DESIGN.md, "Everyday commands"). Offline:
    ("time", ["time", "what time", "what time is it", "what's the time", "whats the time", "what is the time",
              "tell me the time", "the time", "current time", "got the time"]),
    ("date", ["date", "the date", "what's the date", "whats the date", "what is the date", "what day is it",
              "what day is today", "what's today's date", "whats todays date", "what is today's date",
              "today's date", "todays date", "what's today", "whats today", "what is today", "what's the day",
              "what is the day"]),
    ("calculate", ["calculate", "compute", "how much is", "work out", "what's", "whats", "what is", "what are",
                   "how many", "how much", "convert"]),
    ("days_until", ["how many days until", "how many days till", "how many days to", "how many days left until",
                    "days until", "days till", "how long until", "how long till", "how long is it until",
                    "how many more days until", "how many more days till"]),
    # Online extras:
    ("look_up", ["look up", "lookup", "tell me about", "who is", "who was", "who's", "whos", "who are",
                 "who were", "what was", "what were", "where is", "define", "what does the word"]),
    ("web_search", ["search", "search for", "search the web for", "google", "search online for",
                    "look online for"]),
    ("weather", ["weather", "the weather", "what's the weather", "whats the weather", "what is the weather",
                 "how's the weather", "hows the weather", "weather today", "weather tomorrow", "forecast",
                 "what's the forecast", "whats the forecast", "will it rain", "is it going to rain",
                 "is it raining", "will it snow", "is it going to snow", "is it cold outside",
                 "is it hot outside", "is it warm outside", "how cold is it", "how hot is it", "how warm is it",
                 "what's the temperature", "whats the temperature", "what is the temperature", "temperature",
                 "do i need an umbrella", "do i need a jacket", "do i need a coat"]),
    ("set_location", ["set my location to", "set my location", "set location to", "set the location to",
                      "my location is", "i live in", "set weather location to", "weather location"]),
    ("set_option", ["use celsius", "use fahrenheit", "switch to celsius", "switch to fahrenheit",
                    "stay offline", "go offline", "work offline", "go online", "work online"]),
    ("help", ["help", "what can you do", "what can i say", "commands"]),
]

# Commands only a phone can do. Other hosts (the Pi, a computer) answer them with "That only works on the
# phone", and their help leaves them out.
PHONE_ACTIONS = {"set_alarm", "call", "open_app", "flashlight", "music", "web_search"}

VOICE_COUNT = 10
_VOICE_WORDS = {"one": 1, "won": 1, "two": 2, "to": 2, "too": 2, "three": 3, "four": 4, "for": 4, "five": 5,
                "six": 6, "seven": 7, "eight": 8, "ate": 8, "nine": 9, "ten": 10, "first": 1, "second": 2,
                "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9,
                "tenth": 10}


def _match(text: str):
    """(action, subject) for the longest phrase that starts the text, or (None, text)."""
    best = None
    for action, phrases in COMMANDS:
        for p in phrases:
            if text == p or text.startswith(p + " "):
                if best is None or len(p) > len(best[1]):
                    best = (action, p)
    if not best:
        return _near_match(text)
    subject = text[len(best[1]):].strip()
    for filler in ("about ", "for ", "called ", "on ", "that ", "with ", "the "):   # "close loop for the car" -> "car"
        while subject.startswith(filler):
            subject = subject[len(filler):]
    return best[0], subject


_LOCATION = re.compile(r"^(?:[\w']+ ){0,2}locations? (?:to|in|is|as|at|for) (.+)$")


def _near_match(text: str):
    """When nothing matches exactly, allow for a misheard first word: speech-to-text often gets it wrong
    ("that my location to boise" for "set my location to boise"). A command of three or more words matches when
    everything after its first word does. "... location to <place>" is always setting the location."""
    m = _LOCATION.match(text)
    if m:
        return "set_location", m.group(1).strip()
    words = text.split()
    if len(words) < 3:
        return None, text
    tail = " ".join(words[1:])
    best = None
    for action, phrases in COMMANDS:
        for p in phrases:
            pw = p.split()
            if len(pw) < 3:
                continue
            rest = " ".join(pw[1:])
            if tail == rest or tail.startswith(rest + " "):
                if best is None or len(rest) > len(best[1]):
                    best = (action, rest)
    if not best:
        return None, text
    return best[0], tail[len(best[1]):].strip()


_HOURS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())}
_MIN_ONES = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve "
                                        "thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split())}
_MIN_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50}


def _alarm_time(subject: str, now: datetime.datetime):
    """(hour, minute) in 24 h for "6 30", "630", "7 am", "seven thirty pm", "noon". None if there's no time.
    Without am/pm it's the next time that clock time comes up: "7" at 10 pm is 7 am."""
    w = subject.replace("a m", "am").replace("p m", "pm").replace("o'clock", "").replace("oclock", "").split()
    ampm = None
    if "am" in w or "morning" in w:
        ampm = "am"
    elif "pm" in w or any(x in w for x in ("tonight", "evening", "afternoon")):
        ampm = "pm"
    if "noon" in w or "midday" in w:
        return 12, 0
    if "midnight" in w:
        return 0, 0
    nums = [x for x in w if x.isdigit()]
    if nums:
        first = nums[0]
        if len(first) in (3, 4):
            h, m = int(first) // 100, int(first) % 100
        else:
            h, m = int(first), int(nums[1]) if len(nums) > 1 else 0
    else:
        hours = [i for i, x in enumerate(w) if x in _HOURS]
        if not hours:
            return None
        i = hours[0]
        h, m = _HOURS[w[i]], 0
        rest = w[i + 1:]
        if rest and rest[0] in ("oh", "o") and len(rest) > 1 and rest[1] in _MIN_ONES:
            m = _MIN_ONES[rest[1]]
        elif rest and rest[0] in _MIN_TENS:
            m = _MIN_TENS[rest[0]] + (_MIN_ONES[rest[1]] if len(rest) > 1 and rest[1] in _MIN_ONES
                                      and _MIN_ONES[rest[1]] < 10 else 0)
        elif rest and rest[0] in _MIN_ONES:
            m = _MIN_ONES[rest[0]]
    if not (0 <= h <= 23 and 0 <= m <= 59):
        return None
    if ampm:
        if not 1 <= h <= 12:
            return None
        h = h % 12 + (12 if ampm == "pm" else 0)
        return h, m
    if h > 12 or h == 0:
        return h, m
    # No am/pm: whichever of the two comes up next
    mins_now = now.hour * 60 + now.minute
    best = None
    for cand in (h % 12, h % 12 + 12):
        wait = (cand * 60 + m - mins_now - 1) % (24 * 60)
        if best is None or wait < best[0]:
            best = (wait, cand)
    return best[1], m


class Engine:
    def __init__(self, notes_dir="~/FieldNotes", log_path: str = None, now=None, rng=None,
                 settings_path: str = None, online=None, device_location=None, device: str = None):
        """notes_dir: the notes folder, a store object (see notes.FolderStore) for hosts without a plain folder,
        or an object with the Notes methods (hub.HubNotes on a hub, where connected apps own the notes).
        now: a function returning the current datetime (tests pass a fixed one). rng: a random.Random.
        settings_path: this device's own settings (weather location, units, offline). online: the internet
        side (jasper.online.Online; tests pass a fake). device_location: (lat, lon) when the device knows
        where it is, like the phone, used for the weather until a location is set. device: "phone", or any
        other name for a host without the phone commands ("pi"); left out, it's "phone" on Android, else "pi".
        Help lists only what this device can do."""
        self.device = device or ("phone" if "ANDROID_DATA" in os.environ else "pi")
        self.notes = notes_dir if hasattr(notes_dir, "open_loops") else Notes(notes_dir)
        self.log_path = os.path.expanduser(log_path or "~/.local/share/jasper/log.jsonl")
        self.now = now or datetime.datetime.now
        self.rng = rng or random.Random()
        self.settings_path = os.path.expanduser(settings_path or "~/.config/jasper/settings.json")
        if online is None:
            from .online import Online
            online = Online()
        self.online = online
        self.device_location = device_location

    # ----- entry point
    def handle_text(self, text: str, confidence: float = None) -> Result:
        heard = text or ""
        t = words.clean(heard)
        if not t:
            r = Result("none", "I didn't catch that.", heard=heard, ok=False)
        else:
            action, subject = _match(t)
            self._said = t
            self._raw = everyday.loose(heard)     # keeps digits, decimal points and math signs
            if action is None:
                # a sum or a conversion said on its own ("12 times 8", "70 fahrenheit in celsius")
                r = self._math_or_units()
                if r is None:
                    # not a command: say so, and save nothing (a typo shouldn't turn into a note)
                    r = Result("unknown", "I don't know that one. To save it as a note, start with \"note\".",
                               {}, ok=False)
            else:
                r = self._run(action, subject)
            r.heard = heard
        self._log(r, confidence)
        return r

    def _run(self, action: str, subject: str) -> Result:
        """Runs one command. On a hub, a connected app may be missing or may refuse: that becomes the reply."""
        try:
            return getattr(self, action)(subject)
        except AppMissing as e:
            return Result(action, str(e), {"missing": e.ability, "app": e.name}, ok=False)
        except AppError as e:
            return Result(action, str(e), {"failed": e.ability, "app": e.name, "error": e.error}, ok=False)

    def state(self) -> dict:
        """What JASPER knows right now (schedule and open loops), for screens. Not logged."""
        return {"now": f"{self.now():%Y-%m-%d %H:%M}", "today": self.what_next().data,
                "loops": self.notes.open_loops()}

    def grammar(self) -> list:
        """Every command phrase, for speech recognizers that take a fixed phrase list (Vosk grammar mode)."""
        return sorted({p for _, phrases in COMMANDS for p in phrases})

    # ----- actions (the allow-list)
    def what_next(self, subject="") -> Result:
        now = self.now()
        mins = now.hour * 60 + now.minute
        blocks = self.notes.today_blocks(DAYS[now.weekday()])
        if not blocks:
            return Result("what_next", "Nothing on today's schedule. Add blocks to today.md.", {"now": None, "next": None})
        cur = max((b for b in blocks if b[0] <= mins), default=None)
        nxt = min((b for b in blocks if b[0] > mins), default=None)
        parts = []
        if cur:
            parts.append(f"Now: {cur[2]}.")
        if nxt:
            parts.append(f"Next at {words.say_time(nxt[1])}: {nxt[2]}, in {words.duration(nxt[0] - mins)}.")
        else:
            parts.append("Nothing else today.")
        return Result("what_next", " ".join(parts), {
            "now": {"time": cur[1], "what": cur[2]} if cur else None,
            "next": {"time": nxt[1], "what": nxt[2], "in_minutes": nxt[0] - mins} if nxt else None})

    def read_loops(self, subject="") -> Result:
        loops = self.notes.open_loops()
        if not loops:
            return Result("read_loops", "No open loops. Everything's closed.", {"loops": []})
        oldest = loops[-1]
        days = self._days_ago(oldest["date"])
        age = "today" if days == 0 else "1 day" if days == 1 else f"{days} days"
        n = len(loops)
        if n == 1:
            reply = f"You have 1 open loop: {oldest['title']}, {age}."
        else:
            reply = f"You have {n} open loops. Oldest is {oldest['title']}, {age}."
        return Result("read_loops", reply, {"loops": loops})

    def new_problem(self, subject="") -> Result:
        if not subject:
            # nothing to save yet: the host opens its problem note screen
            return Result("new_problem", "What's the problem?", {"open": "problem"})
        name = self.notes.add_problem(subject[:1].upper() + subject[1:], self.now())
        if not name:
            return Result("new_problem", "I couldn't save that. Check the notes folder.", {}, ok=False)
        return Result("new_problem", "Problem saved. It's an open loop until it's fixed.", {"file": name})

    def quick_note(self, subject="") -> Result:
        if not subject:
            return Result("quick_note", "Go ahead.", {"open": "quick"})
        text = subject[:1].upper() + subject[1:]
        name = self.notes.add_quick(text, self.now())
        if not name:
            return Result("quick_note", "I couldn't save that. Check the notes folder.", {}, ok=False)
        return Result("quick_note", "Noted.", {"file": name})

    def close_loop(self, subject="") -> Result:
        loops = self.notes.open_loops()
        if not loops:
            return Result("close_loop", "There are no open loops to close.", {}, ok=False)
        if not subject:
            if len(loops) == 1:
                return self._close(loops[0])
            return Result("close_loop", f"Which one? You have {len(loops)}. Say close loop and its name.",
                          {"loops": loops}, ok=False)
        scored = sorted(((self._score(subject, lp), lp) for lp in loops), key=lambda x: -x[0])
        best_score, best = scored[0]
        if best_score < 0.5:
            return Result("close_loop", f"I couldn't find an open loop called {subject}.", {"loops": loops}, ok=False)
        if len(scored) > 1 and scored[1][0] >= best_score - 0.05:
            a, b = best["title"], scored[1][1]["title"]
            return Result("close_loop", f"Which one: {a}, or {b}?", {"loops": [best, scored[1][1]]}, ok=False)
        return self._close(best)

    def spin(self, subject="") -> Result:
        pool = [{"text": t, "file": None} for t in self.notes.micro_tasks()]
        pool += [{"text": "Close: " + lp["title"], "file": lp["file"]} for lp in self.notes.open_loops()]
        if not pool:
            return Result("spin", "Nothing to pick from. Add micro tasks to microtasks.md.", {}, ok=False)
        pick = self.rng.choice(pool)
        return Result("spin", f"Try this: {pick['text']}. Just this one thing.", {"task": pick})

    def start_timer(self, subject="") -> Result:
        n = words.number(subject)
        minutes = n if n and 0 < n <= 180 else 10
        if "hour" in subject.split() or "hours" in subject.split():
            minutes = min(180, (n or 1) * 60)
        return Result("start_timer", f"Timer set for {words.duration(minutes)}.", {"minutes": minutes})

    # ----- phone commands: the phone does them and writes the final reply. Other hosts show this one.
    PHONE_ONLY = "That only works on the phone."

    def set_alarm(self, subject="") -> Result:
        t = _alarm_time(subject, self.now())
        if not t:
            return Result("set_alarm", "What time?", {}, ok=False)
        h, m = t
        return Result("set_alarm", self.PHONE_ONLY,
                      {"phone": True, "hour": h, "minute": m, "say": words.say_time(f"{h}:{m:02d}")})

    def call(self, subject="") -> Result:
        who = re.sub(r"^(?:up |to )", "", subject).strip()
        if not who:
            return Result("call", "Who should I call?", {}, ok=False)
        digits = re.sub(r"\D", "", who)
        data = {"phone": True, "who": who}
        if re.fullmatch(r"[\d ]+", who) and len(digits) >= 3:
            data["number"] = digits
        return Result("call", self.PHONE_ONLY, data)

    def open_app(self, subject="") -> Result:
        app = re.sub(r"\s*\bapp$", "", subject).strip()
        if not app:
            return Result("open_app", "Which app?", {}, ok=False)
        return Result("open_app", self.PHONE_ONLY, {"phone": True, "app": app})

    def flashlight(self, subject="") -> Result:
        w = getattr(self, "_said", subject).split()
        state = "off" if "off" in w else "on" if "on" in w else "toggle"
        return Result("flashlight", self.PHONE_ONLY, {"phone": True, "state": state})

    def music(self, subject="") -> Result:
        w = getattr(self, "_said", subject).split()
        if w and w[0] in ("pause", "stop"):
            key = "pause"
        elif w and w[0] in ("next", "skip"):
            key = "next"
        elif w and w[0] in ("previous", "last", "go"):
            key = "previous"
        else:
            key = "play"
        return Result("music", self.PHONE_ONLY, {"phone": True, "key": key})

    def introduce(self, subject="") -> Result:
        # Hosts with a screen play the intro animation when they see show: intro
        return Result("introduce", "I'm JASPER. Just Another Smart Personal Errand Robot.", {"show": "intro"})

    def set_voice(self, subject="") -> Result:
        """data: {"voice": 1-10} or {"step": "next" / "previous"}. The device swaps and may rewrite the reply."""
        said = getattr(self, "_said", subject).split()
        if said and said[0] in ("previous", "last"):
            return Result("set_voice", "Going back a voice.", {"step": "previous"})
        nums = [int(w) for w in subject.split() if w.isdigit()]
        if not nums:
            nums = [_VOICE_WORDS[w] for w in subject.split() if w in _VOICE_WORDS]
        if not nums:
            if any(w in said for w in ("next", "different", "another", "new", "switch")):
                return Result("set_voice", "Trying the next voice.", {"step": "next"})
            return Result("set_voice", f"Say use voice and a number from 1 to {VOICE_COUNT}.", {}, ok=False)
        n = nums[0]
        if not 1 <= n <= VOICE_COUNT:
            return Result("set_voice", f"Pick a voice from 1 to {VOICE_COUNT}.", {}, ok=False)
        return Result("set_voice", f"Switching to voice {n}.", {"voice": n})

    def list_voices(self, subject="") -> Result:
        return Result("list_voices", f"There are {VOICE_COUNT} voices. Say use voice and a number.", {"list": True})

    def speak_replies(self, subject="") -> Result:
        said = getattr(self, "_said", subject)
        off = any(w in said.split() for w in ("quiet", "stop", "off", "mute", "silent"))
        return Result("speak_replies", "Okay, I'll keep quiet." if off else "Okay, I'll answer out loud.",
                      {"speak": not off})

    # ----- everyday, offline
    def time(self, subject="") -> Result:
        now = self.now()
        return Result("time", f"It's {words.say_time(f'{now.hour}:{now.minute:02d}')}.", {"time": f"{now:%H:%M}"})

    def date(self, subject="") -> Result:
        now = self.now()
        return Result("date", f"It's {now:%A}, {now:%B} {now.day}.", {"date": f"{now:%Y-%m-%d}"})

    def _math_or_units(self):
        """A Result for a sum or a unit conversion in what was said, or None if it's neither."""
        try:
            c = everyday.calculate(self._raw)
            if c:
                said, v = c
                return Result("calculate", f"{said[:1].upper()}{said[1:]} is {everyday.say_number(v)}.",
                              {"value": v})
            u = everyday.convert(self._raw)
            if u:
                return Result("convert", u[0], {"value": u[1]})
        except MathError as e:
            return Result("calculate", str(e), {}, ok=False)
        except (OverflowError, ValueError, ZeroDivisionError):
            return Result("calculate", "That number is too big.", {}, ok=False)
        return None

    def calculate(self, subject="") -> Result:
        """Also every "what is ..." and "how many ...": math and units stay offline, the rest is looked up."""
        r = self._math_or_units()
        if r:
            return r
        said = self._said
        if said.startswith(("calculate", "compute", "work out")):
            return Result("calculate", "I couldn't work that out. Try something like 12 times 8.", {}, ok=False)
        if said.startswith("convert"):
            return Result("convert", "Say convert, an amount, a unit, to, and a unit. Like convert 5 miles to "
                                     "kilometers.", {}, ok=False)
        if said.startswith(("how many", "how much")):
            return Result("unknown", "I don't know that one. To save it as a note, start with \"note\".",
                          {}, ok=False)
        return self.look_up(subject)

    def days_until(self, subject="") -> Result:
        today = self.now().date()
        found = everyday.target_date(subject, today)
        if not found:
            return Result("days_until", "Until when? Say a date like March 3, a day like Friday, or a holiday.",
                          {}, ok=False)
        day, name = found
        n = (day - today).days
        if n == 0:
            reply = f"{name} is today!"
        elif n == 1:
            reply = f"{name} is tomorrow."
        else:
            reply = f"{n} days until {name}."
        return Result("days_until", reply[:1].upper() + reply[1:], {"days": n, "date": day.isoformat()})

    # ----- everyday, online (they say so when there's no internet)
    OFFLINE = "I'm offline right now. Say go online to turn answers from the internet back on."
    NO_NET = "Couldn't reach the internet."

    def _settings(self) -> dict:
        try:
            with open(self.settings_path, encoding="utf-8") as f:
                s = json.load(f)
            return s if isinstance(s, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save_settings(self, **changes) -> bool:
        s = self._settings()
        s.update(changes)
        try:
            os.makedirs(os.path.dirname(self.settings_path), exist_ok=True)
            with open(self.settings_path, "w", encoding="utf-8") as f:
                json.dump(s, f, indent=1)
            return True
        except OSError:
            return False

    def look_up(self, subject="") -> Result:
        from .online import Offline, first_sentences
        q = re.sub(r"^(?:a|an|the) ", "", subject.strip()).strip()
        q = re.sub(r" (?:please|mean|means)$", "", q)
        if not q:
            return Result("look_up", "What should I look up?", {}, ok=False)
        if self._settings().get("offline"):
            return Result("look_up", self.OFFLINE, {"query": q}, ok=False)
        try:
            page = self.online.wiki(q)
        except Offline:
            return Result("look_up", self.NO_NET, {"query": q}, ok=False)
        if not page or not page.get("summary"):
            return Result("look_up", f"I couldn't find anything on {q}.", {"query": q}, ok=False)
        if page.get("kind") == "disambiguation":
            return Result("look_up", f"{page['title']} could mean a few things. Try saying a bit more.",
                          {"query": q, "title": page["title"]}, ok=False)
        return Result("look_up", first_sentences(page["summary"]) + " From Wikipedia.",
                      {"query": q, "title": page["title"], "source": "Wikipedia"})

    def web_search(self, subject="") -> Result:
        # The phone opens the search in the browser (data: phone, query). Hosts without a browser get a short answer.
        q = subject.strip()
        if not q:
            return Result("web_search", "What should I search for?", {}, ok=False)
        r = self.look_up(q)
        r.action = "web_search"
        r.data.update({"phone": True, "query": q})
        return r

    def _place(self):
        loc = self._settings().get("location")
        if isinstance(loc, dict) and "lat" in loc and "lon" in loc:
            return loc
        if self.device_location:
            lat, lon = self.device_location
            return {"name": "here", "lat": lat, "lon": lon}
        return None

    def weather(self, subject="") -> Result:
        from .online import Offline, SKY, SNOW
        if self._settings().get("offline"):
            return Result("weather", self.OFFLINE, {}, ok=False)
        place = self._place()
        if not place:
            return Result("weather", "Where are you? Say set my location to, and your city.",
                          {"needs_location": True}, ok=False)
        f = self._settings().get("units", "f") != "c"
        try:
            w = self.online.weather(place["lat"], place["lon"], fahrenheit=f)
        except Offline:
            return Result("weather", self.NO_NET, {}, ok=False)
        said = self._said.split()
        later = "tomorrow" in said
        days = w.get("days") or []
        if not days or (later and len(days) < 2):
            return Result("weather", self.NO_NET, {}, ok=False)
        day = days[1 if later else 0]
        when = "tomorrow" if later else "today"
        deg = lambda x: str(int(round(x))) if x is not None else "?"
        rain = day.get("rain")
        rain_txt = f", {int(rain)}% chance of rain" if rain is not None and rain >= 20 else ""
        now = w.get("now", {})
        sky_now = SKY.get(now.get("code"), "")
        sky_day = SKY.get(day.get("code"), "")
        if any(x in said for x in ("rain", "raining", "umbrella")):
            p = int(rain or 0)
            lead = "Yes" if p >= 60 else "Maybe" if p >= 30 else "Probably not"
            reply = f"{lead}, {p}% chance of rain {when}."
        elif any(x in said for x in ("snow", "snowing")):
            reply = f"Yes, snow is likely {when}." if day.get("code") in SNOW else f"No snow expected {when}."
        elif later:
            reply = f"Tomorrow: {sky_day + ', ' if sky_day else ''}high {deg(day['high'])}, low {deg(day['low'])}{rain_txt}."
        elif any(x in said for x in ("cold", "hot", "warm", "temperature", "jacket", "coat")):
            reply = f"It's {deg(now.get('temp'))} right now. Today: high {deg(day['high'])}, low {deg(day['low'])}."
        else:
            reply = (f"Right now it's {deg(now.get('temp'))}{' and ' + sky_now if sky_now else ''}. "
                     f"Today: high {deg(day['high'])}, low {deg(day['low'])}{rain_txt}.")
        return Result("weather", reply, {"place": place.get("name"), "weather": w, "units": "f" if f else "c"})

    def set_location(self, subject="") -> Result:
        from .online import Offline
        name = subject.strip()
        if not name:
            return Result("set_location", "Say set my location to, and your city.", {}, ok=False)
        if self._settings().get("offline"):
            return Result("set_location", self.OFFLINE, {}, ok=False)
        try:
            found = self.online.geocode(name)
            w = name.split()
            for k in range(len(w) - 1, 0, -1):      # "columbus ohio" -> "columbus, ohio"
                if found:
                    break
                found = self.online.geocode(" ".join(w[:k]) + ", " + " ".join(w[k:]))
        except Offline:
            return Result("set_location", self.NO_NET, {}, ok=False)
        if not found:
            return Result("set_location", f"I couldn't find {name}. Try the city and state.", {}, ok=False)
        if not self._save_settings(location=found):
            return Result("set_location", "I couldn't save that.", {}, ok=False)
        return Result("set_location", f"Weather is for {found['name']} now.", {"location": found})

    def set_option(self, subject="") -> Result:
        said = self._said
        if "celsius" in said:
            ch, reply = {"units": "c"}, "Okay, Celsius from now on."
        elif "fahrenheit" in said:
            ch, reply = {"units": "f"}, "Okay, Fahrenheit from now on."
        elif "offline" in said:
            ch, reply = {"offline": True}, "Okay, I'll stay offline. Say go online to undo it."
        else:
            ch, reply = {"offline": False}, "I'm online again."
        if not self._save_settings(**ch):
            return Result("set_option", "I couldn't save that.", {}, ok=False)
        return Result("set_option", reply, ch)

    def can(self, action: str) -> bool:
        """True when this device can do the command (phone commands only on the phone)."""
        return self.device == "phone" or action not in PHONE_ACTIONS

    def help(self, subject="") -> Result:
        """Only the commands this device can do."""
        parts = ["Try: what's next, read my loops, new problem, quick note, close loop, spin, or start timer."]
        if self.device == "phone":
            parts.append("Set an alarm, call, open an app, flashlight, and play, pause or skip music.")
        online = "the weather, or who or what something is" + (", or search for something"
                                                               if self.can("web_search") else "")
        parts.append(f"Ask the time, the date, math, conversions, days until a date, {online}.")
        parts.append("Say use voice 3 to change my voice. To save a note, start with note.")
        return Result("help", " ".join(parts), {"commands": [a for a, _ in COMMANDS if self.can(a)],
                                                "device": self.device})

    # ----- helpers
    def _close(self, loop) -> Result:
        if self.notes.mark_done(loop["file"], self.now()):
            return Result("close_loop", f"Closed: {loop['title']}. Nice.", {"file": loop["file"]})
        return Result("close_loop", f"I couldn't change {loop['title']}.", {"file": loop["file"]}, ok=False)

    @staticmethod
    def _score(query: str, loop) -> float:
        """How well what was said matches a loop: share of the spoken words found in its title or place."""
        target = words.clean(loop["title"] + " " + loop["where"]).split()
        qs = [w for w in query.split() if w not in ("the", "a", "an", "my", "loop")]
        if not qs:
            return 0.0
        hit = 0.0
        for q in qs:
            close = difflib.get_close_matches(q, target, n=1, cutoff=0.75)
            hit += 1.0 if q in target else 0.8 if close else 0.0
        return hit / len(qs)

    def _days_ago(self, date: str) -> int:
        try:
            d = datetime.date.fromisoformat(date)
        except ValueError:
            return 0
        return max(0, (self.now().date() - d).days)

    def _log(self, r: Result, confidence):
        """One line per command, kept on this device, to measure accuracy over time."""
        try:
            os.makedirs(os.path.dirname(self.log_path), exist_ok=True)
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(json.dumps({"t": time.strftime("%Y-%m-%d %H:%M:%S"), "heard": r.heard, "action": r.action,
                                    "ok": r.ok, "confidence": confidence, "reply": r.reply}) + "\n")
        except OSError:
            pass
