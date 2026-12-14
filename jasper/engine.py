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

from . import words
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
    ("help", ["help", "what can you do", "what can i say", "commands"]),
]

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
        return None, text
    subject = text[len(best[1]):].strip()
    for filler in ("about ", "for ", "called ", "on ", "that ", "with ", "the "):   # "close loop for the car" -> "car"
        while subject.startswith(filler):
            subject = subject[len(filler):]
    return best[0], subject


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
    def __init__(self, notes_dir="~/FieldNotes", log_path: str = None, now=None, rng=None):
        """notes_dir: the notes folder, or a store object (see notes.FolderStore) for hosts without a plain folder.
        now: a function returning the current datetime (tests pass a fixed one). rng: a random.Random."""
        self.notes = Notes(notes_dir)
        self.log_path = os.path.expanduser(log_path or "~/.local/share/jasper/log.jsonl")
        self.now = now or datetime.datetime.now
        self.rng = rng or random.Random()

    # ----- entry point
    def handle_text(self, text: str, confidence: float = None) -> Result:
        heard = text or ""
        t = words.clean(heard)
        if not t:
            r = Result("none", "I didn't catch that.", heard=heard, ok=False)
        else:
            action, subject = _match(t)
            self._said = t
            if action is None:
                # anything that isn't a command becomes a quick note, so nothing said is lost
                r = self.quick_note(heard.strip(), fallback=True)
            else:
                r = getattr(self, action)(subject)
            r.heard = heard
        self._log(r, confidence)
        return r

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

    def quick_note(self, subject="", fallback=False) -> Result:
        if not subject:
            return Result("quick_note", "Go ahead.", {"open": "quick"})
        text = subject[:1].upper() + subject[1:]
        name = self.notes.add_quick(text, self.now())
        if not name:
            return Result("quick_note", "I couldn't save that. Check the notes folder.", {"fallback": fallback}, ok=False)
        return Result("quick_note", "Saved as a note." if fallback else "Noted.", {"file": name, "fallback": fallback})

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

    def help(self, subject="") -> Result:
        return Result("help", "Try: what's next, read my loops, new problem, quick note, close loop, spin, "
                              "or start timer. On the phone: set an alarm, call, open an app, flashlight, "
                              "and play, pause or skip music. Say use voice 3 to change my voice. "
                              "Anything else I'll save as a note.",
                      {"commands": [a for a, _ in COMMANDS]})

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
