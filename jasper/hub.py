"""JASPER as the hub: connected apps, the router that sends work to them, and live events.

Spec: docs/HUB.md. Each app owns its own data and tells the hub what it can do (its abilities). The hub
understands what was said, asks the app that owns the ability, and words the answer. JASPER itself never
reads or writes the app's data.

Only standard library.
"""
from __future__ import annotations

import datetime
import json
import os
import queue
import re
import threading
import time
import urllib.error
import urllib.request

# What connected apps can do for the hub. The name of each app that usually owns it, for "isn't running".
ABILITIES = {
    "notes.create": "Field Station",       # {text, time}           -> {file}
    "problems.create": "Field Station",    # {text, time}           -> {file}
    "loops.list": "Field Station",         # {}                     -> {loops: [{file, title, where, date}]}
    "loops.close": "Field Station",        # {file, time}           -> {file}
    "schedule.today": "Field Station",     # {day: "Mon".."Sun"}    -> {blocks: [{minutes, time, what}]}
    "tasks.list": "Field Station",         # {}                     -> {tasks: ["..."]}
}

# What the hub can't do without them, for the reply when nobody who can is running.
_NEEDED_FOR = {"notes.create": "save notes", "problems.create": "save problems", "loops.list": "check your loops",
               "loops.close": "close loops", "schedule.today": "check your schedule", "tasks.list": "pick a task"}

CALL_TIMEOUT = 3.0     # seconds the hub waits for an app to do something
PING_TIMEOUT = 1.0
_APP_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
_LOCAL_URL = re.compile(r"^http://(127\.0\.0\.1|localhost)(:\d{1,5})?(/[\w\-./]*)?$")


class AppMissing(Exception):
    """No connected app can do this right now (none connected for it, or it didn't answer)."""

    def __init__(self, ability: str, name: str = None):
        self.ability = ability
        self.name = name or ABILITIES.get(ability, "The app")
        super().__init__(f"{self.name} isn't running, so I can't {_NEEDED_FOR.get(ability, 'do that')} right now.")


class AppError(Exception):
    """The app answered but couldn't do it. The message is the app's own reason."""

    def __init__(self, ability: str, name: str, error: str):
        self.ability, self.name, self.error = ability, name, error
        error = error.strip().rstrip(".") or "no reason given"
        super().__init__(f"{name} couldn't do that: {error}.")


class Registry:
    """The apps connected to this hub. Kept in apps.json so the hub remembers them after a restart."""

    def __init__(self, path: str = None):
        self.path = os.path.expanduser(path) if path else None
        self._lock = threading.Lock()
        self.apps = {}
        if self.path:
            try:
                with open(self.path, encoding="utf-8") as f:
                    saved = json.load(f)
                self.apps = {k: v for k, v in saved.items() if isinstance(v, dict) and v.get("url")}
            except (OSError, ValueError, AttributeError):
                self.apps = {}

    def connect(self, body: dict) -> tuple:
        """(status, answer) for a /v1/connect request."""
        if not isinstance(body, dict):
            return 400, {"error": "body must be an object"}
        app, url, abilities = body.get("app"), body.get("url"), body.get("abilities")
        if not isinstance(app, str) or not _APP_ID.match(app):
            return 400, {"error": "app must be a short id like field-station"}
        if not isinstance(url, str) or not _LOCAL_URL.match(url):
            return 400, {"error": "url must be on this device (http://127.0.0.1:port/...)"}
        if not isinstance(abilities, list) or not all(isinstance(a, str) for a in abilities):
            return 400, {"error": "abilities must be a list of names"}
        known = [a for a in dict.fromkeys(abilities) if a in ABILITIES]
        ignored = [a for a in dict.fromkeys(abilities) if a not in ABILITIES]
        name = body.get("name") if isinstance(body.get("name"), str) and body["name"].strip() else app
        entry = {"app": app, "name": name.strip()[:40], "url": url.rstrip("/"), "abilities": known,
                 "device": str(body.get("device") or "")[:40], "version": str(body.get("version") or "")[:20],
                 "connected": f"{datetime.datetime.now():%Y-%m-%d %H:%M}"}
        with self._lock:
            # newest wins: an ability belongs to one app at a time
            for other in self.apps.values():
                if other["app"] != app:
                    other["abilities"] = [a for a in other["abilities"] if a not in known]
            self.apps[app] = entry
            self._save()
        return 200, {"ok": True, "app": app, "abilities": known, "ignored": ignored}

    def disconnect(self, app: str) -> bool:
        with self._lock:
            gone = self.apps.pop(app, None) is not None
            if gone:
                self._save()
        return gone

    def owner(self, ability: str):
        """The app entry that does this ability, or None."""
        with self._lock:
            for entry in self.apps.values():
                if ability in entry["abilities"]:
                    return dict(entry)
        return None

    def abilities(self) -> dict:
        """{ability: app id} for everything someone connected can do."""
        with self._lock:
            return {a: e["app"] for e in self.apps.values() for a in e["abilities"]}

    def listing(self) -> list:
        with self._lock:
            return [dict(e) for e in self.apps.values()]

    def _save(self):
        if not self.path:
            return
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.apps, f, indent=2)
            os.replace(tmp, self.path)
        except OSError:
            pass


def _post(url: str, body: dict, timeout: float):
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


class Router:
    """Sends an ability to the app that owns it and hands back the app's data."""

    def __init__(self, registry: Registry, timeout: float = CALL_TIMEOUT):
        self.registry = registry
        self.timeout = timeout
        self.used = []          # app ids called during the current request (the node reads and clears it)

    def call(self, ability: str, details: dict = None, frm: str = "") -> dict:
        entry = self.registry.owner(ability)
        if entry is None:
            raise AppMissing(ability)
        try:
            ans = _post(entry["url"] + "/do", {"ability": ability, "details": details or {}, "from": frm},
                        self.timeout)
        except urllib.error.HTTPError as e:
            try:
                ans = json.loads(e.read().decode("utf-8"))
            except (OSError, ValueError):
                raise AppMissing(ability, entry["name"]) from None
        except (urllib.error.URLError, OSError, ValueError):
            raise AppMissing(ability, entry["name"]) from None
        if entry["app"] not in self.used:
            self.used.append(entry["app"])
        if not isinstance(ans, dict):
            raise AppError(ability, entry["name"], "it sent back something I can't read")
        if not ans.get("ok"):
            raise AppError(ability, entry["name"], str(ans.get("error") or "no reason given"))
        data = ans.get("data")
        return data if isinstance(data, dict) else {}

    def answers(self, entry: dict) -> bool:
        """True when the app answers right now."""
        try:
            with urllib.request.urlopen(entry["url"] + "/abilities", timeout=PING_TIMEOUT) as r:
                return r.status == 200
        except (urllib.error.URLError, OSError, ValueError):
            return False


class HubNotes:
    """Stands in for notes.Notes inside the engine on a hub: same methods, but every one is asked of the
    connected app that owns it. The engine's wording and matching stay exactly as they are."""

    def __init__(self, router: Router):
        self.router = router

    def open_loops(self) -> list:
        loops = self.router.call("loops.list").get("loops")
        out = []
        for lp in loops if isinstance(loops, list) else []:
            if isinstance(lp, dict) and lp.get("file"):
                out.append({"file": str(lp["file"]), "title": str(lp.get("title") or lp["file"]),
                            "where": str(lp.get("where") or ""), "date": str(lp.get("date") or "")})
        return out

    def today_blocks(self, day: str) -> list:
        blocks = self.router.call("schedule.today", {"day": day}).get("blocks")
        out = []
        for b in blocks if isinstance(blocks, list) else []:
            try:
                out.append((int(b["minutes"]), str(b["time"]), str(b["what"])))
            except (KeyError, TypeError, ValueError):
                continue
        return sorted(out)

    def micro_tasks(self) -> list:
        tasks = self.router.call("tasks.list").get("tasks")
        return [str(t) for t in tasks if str(t).strip()] if isinstance(tasks, list) else []

    def add_quick(self, text: str, now: datetime.datetime) -> str:
        return str(self.router.call("notes.create", {"text": text, "time": f"{now:%Y-%m-%d %H:%M}"}).get("file", ""))

    def add_problem(self, what: str, now: datetime.datetime) -> str:
        return str(self.router.call("problems.create",
                                    {"text": what, "time": f"{now:%Y-%m-%d %H:%M}"}).get("file", ""))

    def mark_done(self, name: str, now: datetime.datetime, how: str = "done") -> bool:
        self.router.call("loops.close", {"file": name, "time": f"{now:%Y-%m-%d %H:%M}"})
        return True


class Events:
    """Things screens may want to show, as they happen. Each listener gets its own queue."""

    def __init__(self, keep: int = 200):
        self._lock = threading.Lock()
        self._subs = []
        self.keep = keep
        self.closed = False

    def publish(self, kind: str, data: dict = None):
        ev = {"kind": kind, "t": time.strftime("%Y-%m-%d %H:%M:%S"), "data": data or {}}
        with self._lock:
            subs = list(self._subs)
        for q in subs:
            try:
                q.put_nowait(ev)
            except queue.Full:     # a listener that stopped reading loses old events, not the hub
                pass

    def subscribe(self) -> queue.Queue:
        q = queue.Queue(self.keep)
        with self._lock:
            self._subs.append(q)
        return q

    def unsubscribe(self, q):
        with self._lock:
            if q in self._subs:
                self._subs.remove(q)

    def close(self):
        """Wakes every listener so it can hang up (server shutting down)."""
        self.closed = True
        with self._lock:
            subs = list(self._subs)
        for q in subs:
            try:
                q.put_nowait(None)
            except queue.Full:
                pass
