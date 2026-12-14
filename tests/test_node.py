import json
import os
import random
import tempfile
import threading
import unittest
import urllib.request

from jasper import Engine, __version__
from jasper.client import Client
from jasper.node import Node, load_identity, make_server

from test_engine import MON_0755, setup_notes


class NodeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = tmp.name
        notes = os.path.join(self.d, "notes")
        os.makedirs(notes)
        setup_notes(notes)
        eng = Engine(notes, log_path=os.path.join(self.d, "log.jsonl"), now=lambda: MON_0755, rng=random.Random(1))
        self.node = Node(eng, load_identity(os.path.join(self.d, "cfg"), "testnode"))
        self.srv = make_server(self.node, "127.0.0.1", 0)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"
        self.c = Client(self.url, app="tests", device="pc")

    def raw(self, method, path, data=None):
        req = urllib.request.Request(self.url + path, data=data, method=method)
        try:
            with urllib.request.urlopen(req, timeout=2) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_info(self):
        i = self.c.info()
        self.assertEqual(i["version"], __version__)
        self.assertEqual(i["api"], 1)
        self.assertEqual(i["node"]["name"], "testnode")
        self.assertIn("close_loop", i["skills"])

    def test_handle(self):
        r = self.c.handle("what's next")
        self.assertEqual(r["action"], "what_next")
        self.assertEqual(r["reply"], "Now: Wake up, meds, water. Next at 8 AM: Work, in 5 minutes.")
        self.assertEqual(r["node"], self.node.identity["id"])
        r = self.c.handle("close loop car")
        self.assertTrue(r["ok"])
        with open(os.path.join(self.d, "log.jsonl")) as f:
            self.assertEqual(len(f.readlines()), 2)

    def test_state(self):
        s = self.c.state()
        self.assertEqual(s["now"], "2026-12-14 07:55")
        self.assertEqual(s["today"]["next"]["what"], "Work")
        self.assertEqual(len(s["loops"]), 2)
        self.assertFalse(os.path.exists(os.path.join(self.d, "log.jsonl")))   # reading state isn't logged

    def test_errors(self):
        self.assertEqual(self.raw("POST", "/v1/handle", b"{}"), (400, {"error": "text is missing"}))
        self.assertEqual(self.raw("POST", "/v1/handle", b"not json")[0], 400)
        self.assertEqual(self.raw("GET", "/v1/nope")[0], 404)
        self.assertEqual(self.raw("POST", "/v1/info", b"{}")[0], 404)
        self.assertEqual(self.c.handle("   "), {"error": "text is missing"})

    def test_identity_is_kept(self):
        again = load_identity(os.path.join(self.d, "cfg"))
        self.assertEqual(again["id"], self.node.identity["id"])

    def test_no_node_means_none(self):
        dead = Client("http://127.0.0.1:9", timeout=0.5)
        self.assertIsNone(dead.info())
        self.assertIsNone(dead.handle("what's next"))
        self.assertIsNone(dead.state())
