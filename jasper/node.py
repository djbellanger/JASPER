"""A JASPER node: the engine behind a small HTTP API, so apps talk to JASPER instead of carrying it.

Spec: docs/NODE.md. Run one with `python3 -m jasper serve`. Only standard library, so it runs anywhere
Python 3.10+ does (Pi, computer, inside the phone app).
"""
from __future__ import annotations

import json
import os
import socket
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import __version__
from .engine import COMMANDS, Engine

PORT = 5277          # J-A-S-P on a phone keypad
API = 1
MAX_BODY = 64 * 1024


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


class Node:
    """The node's logic, separate from HTTP so it's easy to test and to reuse (e.g. inside the phone app)."""

    def __init__(self, engine: Engine, identity: dict, role: str = "node"):
        self.engine = engine
        self.identity = identity
        self.role = role
        self._lock = threading.Lock()   # one request at a time touches the notes

    def info(self) -> dict:
        return {"name": "jasper", "version": __version__, "api": API,
                "node": {"id": self.identity["id"], "name": self.identity["name"], "role": self.role},
                "skills": [a for a, _ in COMMANDS]}

    def handle(self, body: dict) -> tuple:
        """(status, answer) for a /v1/handle request body."""
        text = body.get("text") if isinstance(body, dict) else None
        if not isinstance(text, str) or not text.strip():
            return 400, {"error": "text is missing"}
        conf = body.get("confidence")
        conf = conf if isinstance(conf, (int, float)) else None
        with self._lock:
            r = self.engine.handle_text(text, conf)
        return 200, {"action": r.action, "reply": r.reply, "ok": r.ok, "data": r.data, "heard": r.heard,
                     "node": self.identity["id"]}

    def state(self) -> tuple:
        with self._lock:
            return 200, self.engine.state()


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
        else:
            self._send(404, {"error": "no such endpoint"})

    def do_POST(self):
        path = self.path.split("?", 1)[0].rstrip("/")
        if path != "/v1/handle":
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
        self._send(*self.node.handle(body))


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
          reload: bool = True):
    """Runs a node until stopped. With reload, it restarts itself when its code changes (after a git pull),
    so updating JASPER never needs the apps or the service touched."""
    import sys
    import time
    node = Node(Engine(notes), load_identity(config_dir, name))
    srv = make_server(node, "127.0.0.1", port)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    print(f"JASPER {__version__} node '{node.identity['name']}' on http://127.0.0.1:{port}  (notes: {notes})",
          flush=True)
    stamp = _code_stamp()
    try:
        while True:
            time.sleep(5)
            if reload and _code_stamp() != stamp:
                print("JASPER code changed, restarting", flush=True)
                srv.shutdown()
                srv.server_close()
                os.execv(sys.executable, [sys.executable, "-m", "jasper"] + sys.argv[1:])
    except KeyboardInterrupt:
        srv.shutdown()
