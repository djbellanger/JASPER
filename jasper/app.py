"""The app side of the hub: offer what an app can do to JASPER, and do it when JASPER asks.

Spec: docs/HUB.md. An app gives a dict of abilities (name -> function taking the details and returning data),
starts a small API on this device, and connects to the hub. It keeps reconnecting by itself, so the hub and
the app can start in any order.

    from jasper.app import App, notes_abilities
    app = App("field-station", "Field Station", notes_abilities("~/FieldNotes"), port=5278)
    app.start()

`python3 -m jasper notes-app` runs the notes abilities on their own (a stand-in for Field Station, for tests
and for trying the hub). Only standard library; apps can copy this file instead of installing JASPER.
"""
from __future__ import annotations

import datetime
import json
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DEFAULT_HUB = "http://127.0.0.1:5277"
APP_PORT = 5278
MAX_BODY = 64 * 1024


class AbilityError(Exception):
    """Raise from an ability to tell JASPER it couldn't be done. The message is said to the user."""


class App:
    def __init__(self, app: str, name: str, abilities: dict, port: int = APP_PORT, hub: str = DEFAULT_HUB,
                 device: str = "", version: str = "", retry: float = 30.0, on_connect=None):
        """abilities: {"notes.create": fn, ...}; each fn(details: dict) -> dict. port 0 picks a free one.
        on_connect: called after every successful connect (a hub that restarted forgot things like mic holds)."""
        self.app, self.name, self.abilities = app, name, dict(abilities)
        self.port, self.hub = port, hub.rstrip("/")
        self.device, self.version, self.retry = device, version, retry
        self.connected = False
        self.on_connect = on_connect
        self._srv = None
        self._stop = threading.Event()
        self._lock = threading.Lock()   # one ability at a time, like the app's own buttons

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/jasper/v1"

    # ----- doing things
    def do(self, body) -> tuple:
        """(status, answer) for a /jasper/v1/do request."""
        if not isinstance(body, dict) or not isinstance(body.get("ability"), str):
            return 400, {"ok": False, "error": "ability is missing"}
        fn = self.abilities.get(body["ability"])
        if fn is None:
            return 404, {"ok": False, "error": f"this app can't do {body['ability']}"}
        details = body.get("details") if isinstance(body.get("details"), dict) else {}
        try:
            with self._lock:
                data = fn(details)
        except AbilityError as e:
            return 200, {"ok": False, "error": str(e)}
        except Exception as e:      # an app bug must not take the app's API down
            return 500, {"ok": False, "error": f"something went wrong ({type(e).__name__})"}
        return 200, {"ok": True, "data": data if isinstance(data, dict) else {}}

    # ----- the API and the connection
    def start(self, connect: bool = True):
        """Starts the API in the background and, with connect, keeps it connected to the hub."""
        handler = type("Handler", (_Handler,), {"app": self})
        self._srv = ThreadingHTTPServer(("127.0.0.1", self.port), handler)
        self._srv.daemon_threads = True
        self.port = self._srv.server_address[1]
        threading.Thread(target=self._srv.serve_forever, daemon=True).start()
        if connect:
            threading.Thread(target=self._keep_connected, daemon=True).start()
        return self

    def stop(self):
        self._stop.set()
        if self._srv:
            self._srv.shutdown()
            self._srv.server_close()

    def connect(self) -> bool:
        """Tells the hub what this app can do. True when the hub took it."""
        body = {"app": self.app, "name": self.name, "url": self.url, "abilities": sorted(self.abilities),
                "device": self.device, "version": self.version}
        req = urllib.request.Request(self.hub + "/v1/connect", data=json.dumps(body).encode("utf-8"),
                                     method="POST", headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=2) as r:
                self.connected = bool(json.loads(r.read().decode("utf-8")).get("ok"))
        except (urllib.error.URLError, OSError, ValueError):
            self.connected = False
        if self.connected and self.on_connect:
            try:
                self.on_connect()
            except Exception:
                pass
        return self.connected

    def disconnect(self):
        req = urllib.request.Request(self.hub + "/v1/disconnect", data=json.dumps({"app": self.app}).encode(),
                                     method="POST", headers={"Content-Type": "application/json"})
        try:
            urllib.request.urlopen(req, timeout=2).close()
        except (urllib.error.URLError, OSError):
            pass
        self.connected = False

    def _keep_connected(self):
        # Connecting again is harmless, so do it every so often: a hub that restarted picks the app up again.
        while not self._stop.is_set():
            self.connect()
            self._stop.wait(self.retry if self.connected else min(self.retry, 5.0))


class _Handler(BaseHTTPRequestHandler):
    app: App = None

    def log_message(self, fmt, *args):
        pass

    def _send(self, status, obj):
        data = json.dumps(obj, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path.split("?", 1)[0].rstrip("/") == "/jasper/v1/abilities":
            self._send(200, {"app": self.app.app, "name": self.app.name, "abilities": sorted(self.app.abilities)})
        else:
            self._send(404, {"error": "no such endpoint"})

    def do_POST(self):
        if self.path.split("?", 1)[0].rstrip("/") != "/jasper/v1/do":
            self._send(404, {"error": "no such endpoint"})
            return
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if n < 0 or n > MAX_BODY:
            self._send(400, {"ok": False, "error": "bad length"})
            return
        try:
            body = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
        except (ValueError, UnicodeDecodeError):
            self._send(400, {"ok": False, "error": "body isn't JSON"})
            return
        self._send(*self.app.do(body))


# ----- the notes abilities, over a FieldNotes folder (same files and formats as Field Station)
def _when(details) -> datetime.datetime:
    try:
        return datetime.datetime.strptime(str(details.get("time")), "%Y-%m-%d %H:%M")
    except ValueError:
        return datetime.datetime.now().replace(second=0, microsecond=0)


def notes_abilities(folder) -> dict:
    """Field Station's abilities over a notes folder (a path or a notes store object)."""
    from .notes import DAYS, Notes
    notes = Notes(folder)

    def text_of(details):
        text = str(details.get("text") or "").strip()
        if not text:
            raise AbilityError("there was nothing to save")
        return text

    def create_note(details):
        name = notes.add_quick(text_of(details), _when(details))
        if not name:
            raise AbilityError("the notes folder can't be written")
        return {"file": name}

    def create_problem(details):
        name = notes.add_problem(text_of(details), _when(details))
        if not name:
            raise AbilityError("the notes folder can't be written")
        return {"file": name}

    def close_loop(details):
        name = str(details.get("file") or "")
        if name not in {lp["file"] for lp in notes.open_loops()}:
            raise AbilityError("that loop isn't open")
        if not notes.mark_done(name, _when(details)):
            raise AbilityError("the note can't be changed")
        return {"file": name}

    def today(details):
        day = str(details.get("day") or DAYS[datetime.date.today().weekday()])[:3].capitalize()
        if day not in DAYS:
            raise AbilityError("that isn't a day")
        return {"blocks": [{"minutes": m, "time": t, "what": w} for m, t, w in notes.today_blocks(day)]}

    return {"notes.create": create_note, "problems.create": create_problem,
            "loops.list": lambda d: {"loops": notes.open_loops()}, "loops.close": close_loop,
            "schedule.today": today, "tasks.list": lambda d: {"tasks": notes.micro_tasks()}}


def run_notes_app(folder: str = "~/FieldNotes", port: int = APP_PORT, hub: str = DEFAULT_HUB):
    """Runs the notes abilities until stopped, connected to the hub."""
    import time
    app = App("notes", "Notes", notes_abilities(folder), port=port, hub=hub, device="this computer").start()
    print(f"Notes app on {app.url}  (notes: {folder}), connecting to {hub}", flush=True)
    try:
        was = None
        while True:
            time.sleep(1)
            if app.connected != was:
                was = app.connected
                print("Connected to JASPER" if was else "Waiting for JASPER", flush=True)
    except KeyboardInterrupt:
        app.disconnect()
        app.stop()
