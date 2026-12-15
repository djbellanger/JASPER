"""Everyday answers that need no internet: math, unit conversion and days until a date.
Spec: docs/DESIGN.md, "Everyday commands". Everything here reads words; nothing is ever run as code."""
from __future__ import annotations

import datetime
import math
import re

# ---------------------------------------------------------------- text

_WAKE = ("hey jasper", "ok jasper", "okay jasper", "jasper")


def loose(text: str) -> str:
    """Like words.clean, but keeps what math needs: digits with decimal points, % + - * / ^ and x."""
    t = (text or "").lower()
    t = re.sub(r"(?<=[a-z])-(?=[a-z])", " ", t)                 # twenty-five
    t = t.replace("×", "*").replace("÷", "/").replace("−", "-").replace(",", "")
    t = re.sub(r"[^a-z0-9.%+\-*/^' ]+", " ", t)
    t = re.sub(r"(?<=\d)(?=[%+*/^])|(?<=[%+*/^])(?=\d)", " ", t)  # 12*8 -> 12 * 8
    t = re.sub(r"(?<=\d)-(?=\d)", " - ", t)
    t = re.sub(r"\.(?!\d)", " ", t)                              # sentence dots, not decimal points
    t = re.sub(r"\s+", " ", t).strip()
    for w in _WAKE:
        if t == w:
            return ""
        if t.startswith(w + " "):
            t = t[len(w) + 1:]
            break
    return t


_LEADS = ("what's", "whats", "what is", "calculate", "compute", "how much is", "convert", "tell me", "work out",
          "figure out", "solve", "can you", "please", "what are", "how many", "how much")


def strip_leads(t: str) -> str:
    changed = True
    while changed:
        changed = False
        for lead in sorted(_LEADS, key=len, reverse=True):
            if t == lead:
                return ""
            if t.startswith(lead + " "):
                t, changed = t[len(lead) + 1:], True
    return t.rstrip("? ").strip()


# ---------------------------------------------------------------- numbers

_SMALL = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
    "seventeen eighteen nineteen".split())}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80,
         "ninety": 90}
_SCALES = {"hundred": 100, "thousand": 1000, "million": 10 ** 6, "billion": 10 ** 9}


def _read_number(words, i):
    """(value, next index) for a number at words[i] in digits or words ("three point five", "a hundred"),
    or (None, i)."""
    w = words[i] if i < len(words) else ""
    neg = False
    if w in ("negative", "minus") and i + 1 < len(words) and i == 0:
        neg, i = True, i + 1
        w = words[i]
    if re.fullmatch(r"\d+(\.\d+)?|\.\d+", w):
        v, i = float(w), i + 1
        if i < len(words) and words[i] in _SCALES:
            v, i = v * _SCALES[words[i]], i + 1
        return (-v if neg else v), i
    total, cur, seen, j = 0.0, 0.0, False, i
    while j < len(words):
        w = words[j]
        if w in _SMALL:
            cur += _SMALL[w]
        elif w in _TENS:
            cur += _TENS[w]
        elif w in ("a", "an") and j + 1 < len(words) and words[j + 1] in _SCALES and not seen:
            cur = 1
        elif w == "hundred" and seen or w == "hundred" and cur:
            cur = (cur or 1) * 100
        elif w in _SCALES and (seen or cur):
            total += (cur or 1) * _SCALES[w]
            cur = 0
        elif w == "and" and seen and j + 1 < len(words) and (words[j + 1] in _SMALL or words[j + 1] in _TENS):
            pass
        elif w == "point" and seen and j + 1 < len(words) and words[j + 1] in _SMALL:
            digits = ""
            j += 1
            while j < len(words) and words[j] in _SMALL and _SMALL[words[j]] < 10:
                digits += str(_SMALL[words[j]])
                j += 1
            v = total + cur + float("0." + digits)
            return (-v if neg else v), j
        else:
            break
        seen = True
        j += 1
    if not seen:
        return None, i
    v = total + cur
    return (-v if neg else v), j


def say_number(v: float) -> str:
    if v != v or abs(v) == float("inf"):
        return "too big"
    if abs(v - round(v)) < 1e-9:
        n = int(round(v))
        return f"{n:,}" if abs(n) >= 10000 else str(n)
    r = round(v, 2)
    if r == 0:
        return f"{v:.2g}"
    s = f"{r:,.2f}" if abs(r) >= 10000 else f"{r:.2f}"
    return s.rstrip("0").rstrip(".")


# ---------------------------------------------------------------- math

_OPS = [  # longest first
    ("multiplied by", "*"), ("divided by", "/"), ("to the power of", "^"), ("to the power", "^"),
    ("percent of", "%of"), ("% of", "%of"), ("times", "*"), ("plus", "+"), ("minus", "-"), ("over", "/"),
    ("x", "*"), ("*", "*"), ("/", "/"), ("+", "+"), ("-", "-"), ("^", "^"), ("add", "+"), ("less", "-"),
]
_SAY = {"+": "plus", "-": "minus", "*": "times", "/": "divided by", "^": "to the power of"}
_PREC = {"+": 1, "-": 1, "*": 2, "/": 2, "^": 3}


class MathError(Exception):
    pass


def calculate(text: str):
    """("12 times 8", 96.0) for a sum said in words or symbols, or None if it isn't one."""
    t = strip_leads(loose(text))
    t = re.sub(r"^(?:the )?square root of ", "sqrt ", t)
    t = re.sub(r"\bpercent\b(?! of)", "%", t)
    w = t.split()
    if not w:
        return None
    # tokens: numbers and operators only; anything else means it isn't a sum
    toks, i = [], 0
    while i < len(w):
        if w[i] == "sqrt":
            v, j = _read_number(w, i + 1)
            if v is None:
                return None
            if v < 0:
                raise MathError("I can't take the square root of a negative number.")
            toks.append(("num", math.sqrt(v), f"the square root of {say_number(v)}"))
            i = j
            continue
        v, j = _read_number(w, i) if not (toks and toks[-1][0] == "num") else (None, i)
        if v is not None:
            if j < len(w) and w[j] == "squared":
                toks.append(("num", v * v, f"{say_number(v)} squared"))
                j += 1
            elif j < len(w) and w[j] == "cubed":
                toks.append(("num", v ** 3, f"{say_number(v)} cubed"))
                j += 1
            elif j < len(w) and w[j] == "%" and not (j + 1 < len(w) and w[j + 1] == "of"):
                toks.append(("num", v / 100, f"{say_number(v)} percent"))
                j += 1
            else:
                toks.append(("num", v, say_number(v)))
            i = j
            continue
        rest = " ".join(w[i:])
        for phrase, op in _OPS:
            if rest == phrase or rest.startswith(phrase + " "):
                if op == "%of":
                    toks.append(("op", "%of", "percent of"))
                else:
                    toks.append(("op", op, _SAY[op]))
                i += len(phrase.split())
                break
        else:
            return None
    if len([x for x in toks if x[0] == "op"]) == 0 and not any("square root" in x[2] or "squared" in x[2]
                                                                or "cubed" in x[2] for x in toks):
        return None
    # percent of: "15 percent of 80" -> 15 / 100 * 80
    out = []
    for k, tok in enumerate(toks):
        if tok[1] == "%of":
            if not out or out[-1][0] != "num":
                return None
            n = out.pop()
            out.append(("num", n[1] / 100, n[2] + " percent of"))
            out.append(("op", "*", ""))
        else:
            out.append(tok)
    if out[0][0] != "num" or out[-1][0] != "num":
        return None
    for a, b in zip(out, out[1:]):
        if a[0] == b[0]:
            return None
    value = _evaluate(out)
    said = " ".join(x[2] for x in out if x[2])
    return said, value


def _evaluate(toks):
    nums, ops = [], []

    def apply():
        op = ops.pop()
        b, a = nums.pop(), nums.pop()
        if op == "/" and b == 0:
            raise MathError("You can't divide by zero.")
        if op == "^" and abs(b) > 1000:
            raise MathError("That number is too big.")
        nums.append({"+": a + b, "-": a - b, "*": a * b, "/": a / b if b else 0, "^": a ** b}[op])

    for kind, v, _ in toks:
        if kind == "num":
            nums.append(v)
        else:
            while ops and (_PREC[ops[-1]] > _PREC[v] or (_PREC[ops[-1]] == _PREC[v] and v != "^")):
                apply()
            ops.append(v)
    while ops:
        apply()
    return nums[0]


# ---------------------------------------------------------------- units

# kind, size in the base unit (m, g, ml, m/s), singular, plural, other names
_UNITS = [
    ("length", 0.001, "millimeter", "millimeters", "mm millimetre millimetres"),
    ("length", 0.01, "centimeter", "centimeters", "cm centimetre centimetres"),
    ("length", 1, "meter", "meters", "m metre metres"),
    ("length", 1000, "kilometer", "kilometers", "km kilometre kilometres k klick"),
    ("length", 0.0254, "inch", "inches", "inchs"),
    ("length", 0.3048, "foot", "feet", "ft foots"),
    ("length", 0.9144, "yard", "yards", "yd yds"),
    ("length", 1609.344, "mile", "miles", "mi"),
    ("weight", 0.001, "milligram", "milligrams", "mg"),
    ("weight", 1, "gram", "grams", "g gs gramme grammes"),
    ("weight", 1000, "kilogram", "kilograms", "kg kgs kilo kilos"),
    ("weight", 28.349523, "ounce", "ounces", "oz"),
    ("weight", 453.59237, "pound", "pounds", "lb lbs"),
    ("weight", 6350.293, "stone", "stone", "stones"),
    ("weight", 907184.74, "ton", "tons", "tonne tonnes"),
    ("volume", 1, "milliliter", "milliliters", "ml millilitre millilitres"),
    ("volume", 1000, "liter", "liters", "l litre litres"),
    ("volume", 4.928922, "teaspoon", "teaspoons", "tsp tsps"),
    ("volume", 14.786765, "tablespoon", "tablespoons", "tbsp tbsps tablespoonful"),
    ("volume", 29.573530, "fluid ounce", "fluid ounces", "floz"),
    ("volume", 236.588237, "cup", "cups", ""),
    ("volume", 473.176473, "pint", "pints", "pt"),
    ("volume", 946.352946, "quart", "quarts", "qt"),
    ("volume", 3785.411784, "gallon", "gallons", "gal"),
    ("speed", 0.44704, "mile per hour", "miles per hour", "mph"),
    ("speed", 1 / 3.6, "kilometer per hour", "kilometers per hour", "kph kmh"),
    ("speed", 1, "meter per second", "meters per second", "mps"),
    ("speed", 0.514444, "knot", "knots", ""),
    ("temp", None, "degree Celsius", "degrees Celsius", "celsius centigrade c"),
    ("temp", None, "degree Fahrenheit", "degrees Fahrenheit", "fahrenheit f"),
    ("temp", None, "kelvin", "kelvin", "kelvins k"),
]
_UNIT_NAMES = {}
for _u in _UNITS:
    for _n in [_u[2], _u[3]] + _u[4].split():
        _UNIT_NAMES.setdefault(_n.lower(), _u)
_UNIT_NAMES["k"] = _UNITS[3]          # "k" is kilometers unless it's a temperature (handled below)
_MULTI = {"miles per hour": "mph", "mile per hour": "mph", "kilometers per hour": "kph",
          "kilometres per hour": "kph", "km per hour": "kph", "km h": "kph", "meters per second": "mps",
          "metres per second": "mps", "fluid ounces": "floz", "fluid ounce": "floz", "fl oz": "floz",
          "degrees celsius": "celsius", "degrees fahrenheit": "fahrenheit", "degrees c": "celsius",
          "degrees f": "fahrenheit", "degree celsius": "celsius", "degree fahrenheit": "fahrenheit"}


def _unit(word):
    return _UNIT_NAMES.get(word)


def _temp(v, frm, to):
    c = {"degree Celsius": v, "degree Fahrenheit": (v - 32) * 5 / 9, "kelvin": v - 273.15}[frm]
    return {"degree Celsius": c, "degree Fahrenheit": c * 9 / 5 + 32, "kelvin": c + 273.15}[to]


def convert(text: str):
    """("5 miles is 8.05 kilometers.", value) or None if it isn't a conversion. Raises MathError for
    things like "miles to pounds"."""
    t = loose(text)
    for a, b in sorted(_MULTI.items(), key=lambda x: -len(x[0])):
        t = re.sub(r"\b" + re.escape(a) + r"\b", b, t)
    t = re.sub(r"\bdegrees? ", "", t)
    m = re.match(r"^(?:how many|how much) (\w+) (?:are |is )?(?:in|per) (?:a |an |one )?(.+?)\??$", t)
    if m:
        to_w, rest = m.group(1), m.group(2).split()
        amount, j = _read_number(rest, 0)
        if amount is None:
            amount, j = 1.0, 0
        frm_w = " ".join(rest[j:])
    else:
        t = strip_leads(t)
        m = re.match(r"^(.+?) (?:to|in|into|as) (\w+)$", t)
        if not m:
            return None
        left = m.group(1).split()
        amount, j = _read_number(left, 0)
        if amount is None:
            return None
        frm_w, to_w = " ".join(left[j:]), m.group(2)
    frm, to = _unit(frm_w), _unit(to_w)
    if not frm or not to:
        if frm or to:
            raise MathError("I don't know that unit.")
        return None
    # "k" means kelvin next to a temperature, "oz" means fluid ounces next to a volume
    if frm[0] == "temp" and to_w == "k":
        to = _UNITS[-1]
    if to[0] == "temp" and frm_w == "k":
        frm = _UNITS[-1]
    if frm[0] != to[0]:
        if frm[2] == "ounce" and to[0] == "volume":
            frm = _unit("floz")
        elif to[2] == "ounce" and frm[0] == "volume":
            to = _unit("floz")
        else:
            raise MathError(f"I can't turn {frm[3]} into {to[3]}.")
    if frm[0] == "temp":
        v = _temp(amount, frm[2], to[2])
    else:
        v = amount * frm[1] / to[1]
    name_f = frm[2] if amount == 1 else frm[3]
    name_t = to[2] if abs(v - 1) < 1e-9 else to[3]
    return f"{say_number(amount)} {name_f} is {say_number(v)} {name_t}.", v


# ---------------------------------------------------------------- days until

_MONTHS = {m: i + 1 for i, m in enumerate("january february march april may june july august september october "
                                          "november december".split())}
_MONTHS.update({m[:3]: i for m, i in list(_MONTHS.items())})
_MONTHS["sept"] = 9
_DAYS = "monday tuesday wednesday thursday friday saturday sunday".split()
_ORD = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8,
        "ninth": 9, "tenth": 10, "eleventh": 11, "twelfth": 12, "thirteenth": 13, "fourteenth": 14,
        "fifteenth": 15, "sixteenth": 16, "seventeenth": 17, "eighteenth": 18, "nineteenth": 19,
        "twentieth": 20, "thirtieth": 30}


def _holiday(name, year):
    if name in ("new year's", "new years", "new year", "new year's day", "new years day"):
        return datetime.date(year, 1, 1), "New Year's Day"
    if name in ("new year's eve", "new years eve"):
        return datetime.date(year, 12, 31), "New Year's Eve"
    if name in ("valentine's", "valentines", "valentine's day", "valentines day"):
        return datetime.date(year, 2, 14), "Valentine's Day"
    if name in ("halloween",):
        return datetime.date(year, 10, 31), "Halloween"
    if name in ("christmas", "christmas day", "xmas"):
        return datetime.date(year, 12, 25), "Christmas"
    if name in ("christmas eve",):
        return datetime.date(year, 12, 24), "Christmas Eve"
    if name in ("the fourth of july", "fourth of july", "july fourth", "july 4th", "the 4th of july",
                "4th of july", "independence day"):
        return datetime.date(year, 7, 4), "the Fourth of July"
    if name in ("thanksgiving", "thanksgiving day"):
        d = datetime.date(year, 11, 1)
        d += datetime.timedelta(days=(3 - d.weekday()) % 7 + 21)
        return d, "Thanksgiving"
    return None


def _day_number(w):
    w = w.rstrip(",")
    m = re.fullmatch(r"(\d{1,2})(?:st|nd|rd|th)?", w)
    if m:
        return int(m.group(1))
    return _ORD.get(w)


def target_date(text: str, today: datetime.date):
    """(date, name) for "christmas", "friday", "march 3rd", "the 3rd of march", "2027-03-03", or None."""
    t = re.sub(r"^(?:the |next |this )", "", text.strip().rstrip("?"))
    for year in (today.year, today.year + 1):
        h = _holiday(t, year)
        if h and h[0] >= today:
            return h
    if t in _DAYS:
        ahead = (_DAYS.index(t) - today.weekday()) % 7 or 7
        return today + datetime.timedelta(days=ahead), t.title()
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", t)
    if m:
        try:
            d = datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            return d, f"{d:%B} {d.day}, {d.year}"
        except ValueError:
            return None
    w = t.replace("of ", "").split()
    month = day = year = None
    for x in w:
        if x in _MONTHS and month is None:
            month = _MONTHS[x]
        elif re.fullmatch(r"\d{4}", x):
            year = int(x)
        elif day is None and _day_number(x):
            day = _day_number(x)
    if not month or not day:
        return None
    for y in ([year] if year else [today.year, today.year + 1]):
        try:
            d = datetime.date(y, month, day)
        except ValueError:
            return None
        if d >= today or year:
            return d, f"{d:%B} {d.day}" + (f", {d.year}" if d.year != today.year else "")
    return None
