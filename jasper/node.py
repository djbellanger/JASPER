"""A JASPER node: the engine behind a small HTTP API, so apps talk to JASPER instead of carrying it.

Spec: docs/NODE.md. Run one with `python3 -m jasper serve`. Only standard library, so it runs anywhere
Python 3.10+ does (Pi, computer, inside the phone app).
"""
from __future__ import annotations

import json
import os
import queue
import socket
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import __version__
from .engine import COMMANDS, Engine, Result
from .hub import AppError, AppMissing, Events, HubNotes, Registry, Router

PORT = 5277          # J-A-S-P on a phone keypad
API = 1
MAX_BODY = 64 * 1024
MIC_APP = "hub-mic"     # the "from" of everything Hey Jasper hears on the hub


def load_identity(config_dir: str, name: str = None) -> dict:
    """This node's id and name from node.json, made the first time and kept after that."""
    config_dir = os.path.expanduser(config_dir)
    path = os.path.join(config_dir, "node.json")
    try:
        with open(path, encoding="utf-8") as f:
            ident = json.load(f)
        if ident.get("id"):
            if name and ident.get("name") != name:
                ident["name"] = name
                _save(path, ident)
            return ident
    except (OSError, ValueError):
        pass
    ident = {"id": uuid.uuid4().hex[:12], "name": name or socket.gethostname()}
    _save(path, ident)
    return ident


def _save(path, data):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except OSError:
        pass


def hub_engine(registry: Registry, **engine_args) -> Engine:
    """An engine whose notes, loops, schedule and tasks are asked of connected apps (docs/HUB.md)."""
    return Engine(HubNotes(Router(registry)), **engine_args)


class Node:
    """The node's logic, separate from HTTP so it's easy to test and to reuse (e.g. inside the phone app).

    With a registry it's a hub: apps connect and do the work they own (docs/HUB.md). The engine should then
    be made with hub_engine(registry), so it asks them instead of touching the notes folder."""

    def __init__(self, engine: Engine, identity: dict, role: str = "node", registry: Registry = None):
        self.engine = engine
        self.identity = identity
        self.role = "hub" if registry is not None else role
        self.registry = registry
        self.router = getattr(engine.notes, "router", None)
        self.events = Events()
        self.mic_holders = set()        # apps that asked the hub to let go of the mic
        self.listener = None            # Hey Jasper, when this hub owns the mic (serve --listen)
        self._lock = threading.Lock()   # one request at a time touches the notes

    @property
    def hub(self) -> bool:
        return self.registry is not None

    def info(self) -> dict:
        out = {"name": "jasper", "version": __version__, "api": API,
               "node": {"id": self.identity["id"], "name": self.identity["name"], "role": self.role},
               "skills": [a for a, _ in COMMANDS]}
        if self.hub:
            out["abilities"] = self.registry.abilities()
        if self.listener is not None:
            out["listener"] = {"status": self.listener.status, "held": self.mic_held,
                               "wake": getattr(self.listener, "wake_engine", "")}
        return out

    def handle(self, body: dict, publish: bool = True) -> tuple:
        """(status, answer) for a /v1/handle request body. publish: also send it to /v1/events."""
        text = body.get("text") if isinstance(body, dict) else None
        if not isinstance(text, str) or not text.strip():
            return 400, {"error": "text is missing"}
        conf = body.get("confidence")
        conf = conf if isinstance(conf, (int, float)) else None
        frm = str(body.get("app") or "")[:40]
        device = body.get("device") if body.get("device") in ("phone", "pi") else None
        with self._lock:
            if self.router is not None:
                self.router.used = []
            was = self.engine.device
            self.engine.device = device or was
            try:
                r = self.engine.handle_text(text, conf)
            finally:
                self.engine.device = was
            by = list(self.router.used) if self.router is not None else []
        ans = {"action": r.action, "reply": r.reply, "ok": r.ok, "data": r.data, "heard": r.heard,
               "node": self.identity["id"], "by": by[0] if by else "jasper"}
        if publish:
            self.events.publish("answer", {"from": frm, "device": device or "", **ans})
        return 200, ans

    def state(self) -> tuple:
        with self._lock:
            try:
                return 200, self.engine.state()
            except (AppMissing, AppError) as e:
                return 200, {"now": f"{self.engine.now():%Y-%m-%d %H:%M}", "today": None, "loops": None,
                             "missing": str(e)}

    # ----- hub only
    def connect(self, body) -> tuple:
        if not self.hub:
            return 404, {"error": "this node isn't a hub"}
        status, ans = self.registry.connect(body)
        if status == 200:
            self.events.publish("apps", {"connected": ans["app"], "abilities": ans["abilities"]})
        return status, ans

    def disconnect(self, body) -> tuple:
        if not self.hub:
            return 404, {"error": "this node isn't a hub"}
        app = body.get("app") if isinstance(body, dict) else None
        if not isinstance(app, str) or not self.registry.disconnect(app):
            return 404, {"error": "no such app"}
        self.mic_holders.discard(app)
        self.events.publish("apps", {"disconnected": app})
        return 200, {"ok": True}

    def apps(self) -> tuple:
        if not self.hub:
            return 404, {"error": "this node isn't a hub"}
        out = []
        for e in self.registry.listing():
            e["answers"] = self.router.answers(e) if self.router is not None else False
            out.append(e)
        return 200, {"apps": out}

    @property
    def mic_held(self) -> bool:
        return bool(self.mic_holders)

    def mic(self, body) -> tuple:
        """An app asks the hub to let go of the mic (hold) or to take it back."""
        if not isinstance(body, dict) or not isinstance(body.get("hold"), bool):
            return 400, {"error": "hold must be true or false"}
        who = str(body.get("app") or "someone")[:40]
        before = self.mic_held
        (self.mic_holders.add if body["hold"] else self.mic_holders.discard)(who)
        if self.mic_held != before:
            if self.listener is not None:
                self.listener.pause(self.mic_held)
            self.events.publish("mic", {"held": self.mic_held, "by": who})
        return 200, {"held": self.mic_held}

    def listen(self, listener_class=None, **listener_args):
        """Hey Jasper on this hub: the hub owns the mic. What it hears goes through handle() like any other
        request (from "hub-mic"), and everything the listener does is published on /v1/events."""
        if listener_class is None:
            from .listener import Listener as listener_class
        node = self

        class _ThroughHub:
            def handle_text(self, text, confidence=None):
                _, a = node.handle({"text": text, "app": MIC_APP, "device": "pi", "confidence": confidence},
                                   publish=False)
                return Result(a["action"], a["reply"], a["data"], a["heard"], a["ok"])

        def on_event(kind, data):
            if kind == "answer":     # screens skip their own answer chime when JASPER says the answer out loud
                sp = getattr(self.listener, "speaker", None)
                data = {**data, "spoken": bool(getattr(sp, "speak", False))}
            self.events.publish(kind, {"from": MIC_APP, **data})

        if "speaker" not in listener_args:
            # the hub is the home's voice: it talks out loud unless told "be quiet"
            try:
                from .speaker import Speaker
                listener_args["speaker"] = Speaker(on_status=lambda text: on_event("status", {"text": text}),
                                                   speak_default=True)
            except Exception:
                listener_args["speaker"] = None
        self.listener = listener_class(_ThroughHub(), on_event=lambda k, d: on_event(k, d), **listener_args)
        self.listener.pause(self.mic_held)
        self.listener.start()
        return self.listener


class _Handler(BaseHTTPRequestHandler):
    node: Node = None
    server_version = "jasper/" + __version__

    def log_message(self, fmt, *args):   # quiet; the engine keeps its own log
        pass

    def _send(self, status, obj):
        data = json.dumps(obj, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?", 1)[0].rstrip("/")
        if path == "/v1/info":
            self._send(200, self.node.info())
        elif path == "/v1/state":
            self._send(*self.node.state())
        elif path == "/v1/apps":
            self._send(*self.node.apps())
        elif path == "/v1/events":
            self._stream()
        else:
            self._send(404, {"error": "no such endpoint"})

    def _stream(self):
        """Server-sent events: one "event:" and "data:" pair per thing that happened, until the app hangs up."""
        events = self.node.events
        q = events.subscribe()
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(b": hello\n\n")
            self.wfile.flush()
            while not events.closed:
                try:
                    ev = q.get(timeout=15)
                except queue.Empty:
                    self.wfile.write(b": still here\n\n")     # keeps the line open and spots apps that left
                    self.wfile.flush()
                    continue
                if ev is None:
                    break
                line = json.dumps(ev, default=str)
                self.wfile.write(f"event: {ev['kind']}\ndata: {line}\n\n".encode("utf-8"))
                self.wfile.flush()
        except OSError:
            pass
        finally:
            events.unsubscribe(q)
            self.close_connection = True

    _POSTS = {"/v1/handle": "handle", "/v1/connect": "connect", "/v1/disconnect": "disconnect", "/v1/mic": "mic"}

    def do_POST(self):
        path = self.path.split("?", 1)[0].rstrip("/")
        if path not in self._POSTS:
            self._send(404, {"error": "no such endpoint"})
            return
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if n < 0 or n > MAX_BODY:
            self._send(413 if n > MAX_BODY else 400, {"error": "body too big" if n > MAX_BODY else "bad length"})
            return
        try:
            body = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
        except (ValueError, UnicodeDecodeError):
            self._send(400, {"error": "body isn't JSON"})
            return
        self._send(*getattr(self.node, self._POSTS[path])(body))


def make_server(node: Node, host: str = "127.0.0.1", port: int = PORT) -> ThreadingHTTPServer:
    """An HTTP server for the node (not started). Port 0 picks a free port (tests)."""
    handler = type("Handler", (_Handler,), {"node": node})
    srv = ThreadingHTTPServer((host, port), handler)
    srv.daemon_threads = True
    return srv


def _code_stamp() -> float:
    """Newest change time of JASPER's own files, to notice when an update pulled new code."""
    here = os.path.dirname(os.path.abspath(__file__))
    return max((os.path.getmtime(os.path.join(here, f)) for f in os.listdir(here) if f.endswith(".py")), default=0)


def serve(notes: str = "~/FieldNotes", port: int = PORT, config_dir: str = "~/.config/jasper", name: str = None,
          reload: bool = True, hub: bool = False, listen: bool = False):
    """Runs a node until stopped. With reload, it restarts itself when its code changes (after a git pull),
    so updating JASPER never needs the apps or the service touched. With hub, connected apps own the notes
    and the notes folder isn't touched (docs/HUB.md). With listen, the hub runs Hey Jasper on this
    device's mic."""
    import sys
    import time
    ident = load_identity(config_dir, name)
    if hub:
        registry = Registry(os.path.join(os.path.expanduser(config_dir), "apps.json"))
        node = Node(hub_engine(registry), ident, registry=registry)
        where = f"hub, {len(registry.listing())} app(s) known"
    else:
        node = Node(Engine(notes), ident)
        where = f"notes: {notes}"
    srv = make_server(node, "127.0.0.1", port)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    if listen:
        try:
            node.listen()
            where += ", Hey Jasper on"
        except Exception as e:      # no mic support here: the hub still answers apps
            where += f", Hey Jasper failed ({e.__class__.__name__})"
    print(f"JASPER {__version__} node '{node.identity['name']}' on http://127.0.0.1:{port}  ({where})",
          flush=True)
    stamp = _code_stamp()
    try:
        while True:
            time.sleep(5)
            if reload and _code_stamp() != stamp:
                print("JASPER code changed, restarting", flush=True)
                if node.listener is not None:
                    node.listener.stop()
                    node.listener.pause(True, wait=2)    # let go of the mic before the new copy starts
                node.events.close()
                srv.shutdown()
                srv.server_close()
                os.execv(sys.executable, [sys.executable, "-m", "jasper"] + sys.argv[1:])
    except KeyboardInterrupt:
        node.events.close()
        srv.shutdown()
