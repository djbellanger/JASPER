"""Small text helpers: cleaning up what was heard, number words, and saying durations."""
from __future__ import annotations

import re

WAKE = ("hey jasper", "ok jasper", "okay jasper", "jasper")
_ONES = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
    "sixteen seventeen eighteen nineteen".split())}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60}
_EXTRA = {"a": 1, "an": 1, "half": 30, "quarter": 15}


def clean(text: str) -> str:
    """Lowercase, no punctuation, single spaces, without a leading 'jasper' / 'hey jasper'."""
    t = re.sub(r"[^a-z0-9' ]+", " ", text.lower().replace("-", " "))
    t = re.sub(r"\s+", " ", t).strip()
    for w in WAKE:
        if t == w:
            return ""
        if t.startswith(w + " "):
            return t[len(w) + 1:]
    return t


def number(text: str):
    """First number in the text, from digits or words ("25", "twenty five"). None if there isn't one."""
    m = re.search(r"\d+", text)
    if m:
        return int(m.group())
    total, seen = 0, False
    for w in text.split():
        if w in _TENS:
            total, seen = total + _TENS[w], True
        elif w in _ONES:
            total, seen = total + _ONES[w], True
        elif seen:
            break
    if seen:
        return total
    for w in text.split():
        if w in _EXTRA:
            return _EXTRA[w]
    return None


def duration(minutes: int) -> str:
    """75 -> '1 hour 15 minutes', spoken style."""
    h, m = divmod(max(0, int(minutes)), 60)
    parts = []
    if h:
        parts.append(f"{h} hour" + ("s" if h != 1 else ""))
    if m or not h:
        parts.append(f"{m} minute" + ("s" if m != 1 else ""))
    return " ".join(parts)


def say_time(hhmm: str) -> str:
    """'17:30' -> '5:30 PM', '08:00' -> '8 AM'."""
    h, m = (int(x) for x in hhmm.split(":"))
    suffix = "AM" if h < 12 else "PM"
    h12 = h % 12 or 12
    return f"{h12}:{m:02d} {suffix}" if m else f"{h12} {suffix}"
