"""The online extras: short answers from Wikipedia and the weather from Open-Meteo. Both are free and need no
account or key. Only the words of the question, or the weather location, are sent. Standard library only.
Spec: docs/DESIGN.md, "Everyday commands".

Every call raises Offline when the internet can't be reached in time, so the engine can say so."""
from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request

TIMEOUT = 4
AGENT = "JASPER/1 (https://github.com/djbellanger/JASPER)"   # Wikipedia asks every app to name itself


class Offline(Exception):
    pass


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception as e:      # no network, slow network, odd answer: all the same to the person asking
        raise Offline(str(e)) from e


def first_sentences(text, n=2, limit=320):
    """The first n sentences, without splitting on "Dr." or "U.S."."""
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])", (text or "").strip())
    sentences = []
    for p in parts:
        if sentences and re.search(r"(?:\b[A-Z]|\bDr|\bMr|\bMrs|\bMs|\bSt|\bJr|\bSr|\bInc|\bCo|\bvs|U\.S)\.$",
                                   sentences[-1]):
            sentences[-1] += " " + p          # "Dr." or "U.S." didn't end the sentence
        else:
            sentences.append(p)
    out = ""
    for p in sentences[:n]:
        if out and len(out) + len(p) > limit:
            break
        out = (out + " " + p).strip()
    return out[:limit]


class Online:
    WIKI = "https://en.wikipedia.org"
    METEO = "https://api.open-meteo.com/v1/forecast"
    GEO = "https://geocoding-api.open-meteo.com/v1/search"

    def wiki(self, query):
        """{"title", "summary", "kind"} for the best Wikipedia match, or None if nothing matches.
        kind is "disambiguation" when the name could mean several things."""
        q = urllib.parse.urlencode({"action": "query", "list": "search", "srsearch": query, "srlimit": 1,
                                    "format": "json", "utf8": 1})
        hits = _get(f"{self.WIKI}/w/api.php?{q}").get("query", {}).get("search", [])
        if not hits:
            return None
        title = hits[0]["title"]
        s = _get(f"{self.WIKI}/api/rest_v1/page/summary/{urllib.parse.quote(title.replace(' ', '_'))}?redirect=true")
        return {"title": s.get("title", title), "summary": s.get("extract", ""), "kind": s.get("type", "standard")}

    def geocode(self, name):
        """{"name", "lat", "lon"} for a place like "Columbus, Ohio", or None."""
        place, _, region = name.partition(",")
        q = urllib.parse.urlencode({"name": place.strip(), "count": 10, "language": "en", "format": "json"})
        results = _get(f"{self.GEO}?{q}").get("results") or []
        if not results:
            return None
        region = region.strip().lower()
        pick = results[0]
        if region:
            for r in results:
                where = " ".join(str(r.get(k, "")) for k in ("admin1", "admin2", "country", "country_code")).lower()
                if region in where or (len(region) == 2 and r.get("admin1", "").lower().startswith(region)):
                    pick = r
                    break
        label = pick["name"] + (", " + pick["admin1"] if pick.get("admin1") else "")
        return {"name": label, "lat": pick["latitude"], "lon": pick["longitude"]}

    def weather(self, lat, lon, fahrenheit=True):
        """Right now plus today and tomorrow:
        {"now": {"temp", "code", "wind"}, "days": [{"high", "low", "rain", "code"}, ...]}"""
        q = urllib.parse.urlencode({
            "latitude": lat, "longitude": lon, "timezone": "auto", "forecast_days": 2,
            "current": "temperature_2m,weather_code,wind_speed_10m",
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code",
            "temperature_unit": "fahrenheit" if fahrenheit else "celsius",
            "wind_speed_unit": "mph" if fahrenheit else "kmh"})
        w = _get(f"{self.METEO}?{q}")
        cur, day = w.get("current", {}), w.get("daily", {})
        days = []
        for i in range(len(day.get("temperature_2m_max", []))):
            days.append({"high": day["temperature_2m_max"][i], "low": day["temperature_2m_min"][i],
                         "rain": (day.get("precipitation_probability_max") or [None] * 9)[i],
                         "code": (day.get("weather_code") or [None] * 9)[i]})
        return {"now": {"temp": cur.get("temperature_2m"), "code": cur.get("weather_code"),
                        "wind": cur.get("wind_speed_10m")}, "days": days}


# WMO weather codes, as Open-Meteo gives them
SKY = {0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "cloudy", 45: "foggy", 48: "foggy",
       51: "drizzling", 53: "drizzling", 55: "drizzling", 56: "freezing drizzle", 57: "freezing drizzle",
       61: "light rain", 63: "raining", 65: "heavy rain", 66: "freezing rain", 67: "freezing rain",
       71: "light snow", 73: "snowing", 75: "heavy snow", 77: "snow grains", 80: "showers", 81: "showers",
       82: "heavy showers", 85: "snow showers", 86: "heavy snow showers", 95: "thunderstorms",
       96: "thunderstorms with hail", 99: "thunderstorms with hail"}
SNOW = {71, 73, 75, 77, 85, 86}
