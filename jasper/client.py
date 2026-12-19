"""Talk to a JASPER node from a Python app (the Field Station Pi app, scripts, other projects).

Every call returns None if no node answers in time, so the app can carry on without JASPER:

    from jasper.client import Client
    jasper = Client(app="field-station", device="pi")
    r = jasper.handle("what's next")
    print(r["reply"] if r else "JASPER isn't running")

Only standard library. Apps can also copy this file instead of installing JASPER.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request

DEFAULT_URL = "http://127.0.0.1:5277"


class Client:
    def __init__(self, url: str = DEFAULT_URL, timeout: float = 2.0, app: str = None, device: str = None,
                 token: str = None):
        self.url = url.rstrip("/")
        self.timeout = timeout
        self.app, self.device, self.token = app, device, token

    def _call(self, method, path, body=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(self.url + path, data=data, method=method)
        req.add_header("Accept", "application/json")
        if data is not None:
            req.add_header("Content-Type", "application/json")
        if self.token:
            req.add_header("Authorization", "Bearer " + self.token)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:   # the node answered with an error, e.g. {"error": "text is missing"}
            try:
                return json.loads(e.read().decode("utf-8"))
            except (OSError, ValueError):
                return None
        except (urllib.error.URLError, OSError, ValueError):
            return None

    def info(self):
        """The node's name, version and skills, or None if no node is running."""
        return self._call("GET", "/v1/info")

    def handle(self, text: str, confidence: float = None):
        """JASPER's answer to something said or typed: {action, reply, ok, data, ...}, or None."""
        body = {"text": text}
        if self.app:
            body["app"] = self.app
        if self.device:
            body["device"] = self.device
        if confidence is not None:
            body["confidence"] = confidence
        return self._call("POST", "/v1/handle", body)

    def state(self):
        """Today's schedule (now/next) and the open loops, or None."""
        return self._call("GET", "/v1/state")

    # ----- the hub (docs/HUB.md)
    def apps(self):
        """The apps connected to the hub and whether each answers, or None."""
        return self._call("GET", "/v1/apps")

    def mic(self, hold: bool):
        """Asks the hub to let go of the mic (hold=True), or to take it back. {"held": bool} or None."""
        return self._call("POST", "/v1/mic", {"hold": hold, "app": self.app or ""})

    def events(self, timeout: float = 60.0):
        """Yields the hub's events ({kind, t, data}) as they happen. Ends when the hub goes away, or when
        nothing at all (not even the hub's keep-alive) arrives within timeout seconds."""
        req = urllib.request.Request(self.url + "/v1/events", headers={"Accept": "text/event-stream"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                for raw in r:
                    line = raw.decode("utf-8", "replace").rstrip("\r\n")
                    if line.startswith("data: "):
                        try:
                            yield json.loads(line[6:])
                        except ValueError:
                            continue
        except (urllib.error.URLError, OSError, ValueError):
            return
