"""Glue between the JASPER Android app (Brain.java) and the engine (the jasper/ package of this repo,
copied in at build time)."""
import datetime
import json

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


def handle(text, store, offset_ms, log_path, config_dir, app=None):
    text = "" if text is None else str(text)
    off = datetime.timedelta(milliseconds=int(offset_ms))

    def now():
        # The phone's local time, passed in, so it matches the phone's clock and time zone
        return (datetime.datetime.now(datetime.timezone.utc) + off).replace(tzinfo=None, microsecond=0)

    ident = load_identity(str(config_dir), "phone")
    r = jasper.Engine(_Store(store), log_path=str(log_path), now=now).handle_text(text)
    return json.dumps({"action": r.action, "reply": r.reply, "ok": r.ok, "data": r.data, "heard": r.heard,
                       "node": ident["id"], "version": jasper.__version__}, default=str)
