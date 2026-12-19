"""Glue between the JASPER Android app (Brain.java) and the engine (the jasper/ package of this repo,
copied in at build time)."""
import datetime
import json
import os

import jasper
from jasper.node import load_identity


class _Store:
    """Wraps the Java store (Folder.Store) so the engine only ever sees Python strings."""

    def __init__(self, j):
        self.j = j

    def names(self):
        return [str(n) for n in (self.j.names() or [])]

    def read(self, path):
        t = self.j.read(path)
        return "" if t is None else str(t)

    def write(self, name, text):
        return bool(self.j.write(name, text))


def info(config_dir):
    ident = load_identity(str(config_dir), "phone")
    return json.dumps({"version": jasper.__version__, "node": ident})


def _settings_path(config_dir):
    return os.path.join(str(config_dir), "settings.json")


def option(config_dir, key):
    """One of the engine's own settings for this phone (offline, units, location), as JSON."""
    try:
        with open(_settings_path(config_dir), encoding="utf-8") as f:
            return json.dumps(json.load(f).get(str(key)))
    except (OSError, ValueError):
        return "null"


def set_option(config_dir, key, value_json):
    path = _settings_path(config_dir)
    try:
        with open(path, encoding="utf-8") as f:
            s = json.load(f)
    except (OSError, ValueError):
        s = {}
    s[str(key)] = json.loads(str(value_json))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(s, f, indent=1)


def handle(text, store, offset_ms, log_path, config_dir, app=None, lat=None, lon=None):
    text = "" if text is None else str(text)
    off = datetime.timedelta(milliseconds=int(offset_ms))

    def now():
        # The phone's local time, passed in, so it matches the phone's clock and time zone
        return (datetime.datetime.now(datetime.timezone.utc) + off).replace(tzinfo=None, microsecond=0)

    ident = load_identity(str(config_dir), "phone")
    here = (float(lat), float(lon)) if lat is not None and lon is not None else None
    r = jasper.Engine(_Store(store), log_path=str(log_path), now=now, settings_path=_settings_path(config_dir),
                      device_location=here, device="phone").handle_text(text)
    return json.dumps({"action": r.action, "reply": r.reply, "ok": r.ok, "data": r.data, "heard": r.heard,
                       "node": ident["id"], "version": jasper.__version__}, default=str)
