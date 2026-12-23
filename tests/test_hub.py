import json
import os
import random
import shutil
import tempfile
import threading
import time
import unittest
import urllib.request

from jasper import Engine
from jasper.app import App, notes_abilities
from jasper.client import Client
from jasper.hub import ABILITIES, Registry
from jasper.node import Node, hub_engine, load_identity, make_server

from test_engine import MON_0755, setup_notes

PHRASES = ["what's next", "read my loops", "note buy tape", "new problem garage door sticks",
           "close loop car", "close loop", "spin", "what time is it", "12 times 8", "help", "blorp"]


class HubTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = tmp.name
        self.notes = os.path.join(self.d, "notes")
        os.makedirs(self.notes)
        setup_notes(self.notes)
        self.registry = Registry(os.path.join(self.d, "cfg", "apps.json"))
        eng = hub_engine(self.registry, log_path=os.path.join(self.d, "log.jsonl"), now=lambda: MON_0755,
                         rng=random.Random(1), device="pi")
        self.node = Node(eng, load_identity(os.path.join(self.d, "cfg"), "hub"), registry=self.registry)
        self.srv = make_server(self.node, "127.0.0.1", 0)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.addCleanup(self.node.events.close)
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"
        self.c = Client(self.url, app="tests", device="pi")

    def start_app(self, folder=None, **kw):
        app = App("field-station", "Field Station", notes_abilities(folder or self.notes), port=0, hub=self.url,
                  **kw)
        app.start(connect=False)
        self.addCleanup(app.stop)
        self.assertTrue(app.connect())
        return app

    def post(self, path, body):
        req = urllib.request.Request(self.url + path, data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=3) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    # ----- the hub asks the app, and answers exactly like JASPER on its own
    def test_same_answers_as_without_a_hub(self):
        self.start_app()
        lib_dir = os.path.join(self.d, "lib")
        shutil.copytree(self.notes, lib_dir)
        lib = Engine(lib_dir, log_path=os.path.join(self.d, "lib.jsonl"), now=lambda: MON_0755,
                     rng=random.Random(1), device="pi")
        for p in PHRASES:
            mine, hub = lib.handle_text(p), self.c.handle(p)
            self.assertEqual((hub["action"], hub["reply"], hub["ok"]), (mine.action, mine.reply, mine.ok), p)
        # and the app wrote the same files the engine would have
        self.assertEqual(sorted(os.listdir(self.notes)), sorted(os.listdir(lib_dir)))

    def test_note_is_saved_by_the_app(self):
        self.start_app()
        r = self.c.handle("note buy tape")
        self.assertEqual((r["reply"], r["by"]), ("Noted.", "field-station"))
        with open(os.path.join(self.notes, r["data"]["file"])) as f:
            self.assertIn("Buy tape", f.read())
        self.assertEqual(self.c.handle("what time is it")["by"], "jasper")

    def test_nobody_connected_says_so_and_saves_nothing(self):
        before = sorted(os.listdir(self.notes))
        r = self.c.handle("note buy tape")
        self.assertFalse(r["ok"])
        self.assertEqual(r["reply"], "Field Station isn't running, so I can't save notes right now.")
        self.assertEqual(r["data"]["missing"], "notes.create")
        self.assertEqual(sorted(os.listdir(self.notes)), before)
        self.assertEqual(self.c.handle("read my loops")["reply"],
                         "Field Station isn't running, so I can't check your loops right now.")
        # built-in abilities still work
        self.assertTrue(self.c.handle("12 times 8")["ok"])
        self.assertIn("missing", self.c.state())

    def test_app_gone_away(self):
        app = self.start_app()
        app.stop()
        r = self.c.handle("note buy tape")
        self.assertEqual(r["reply"], "Field Station isn't running, so I can't save notes right now.")
        self.assertFalse(self.c.apps()["apps"][0]["answers"])

    def test_app_refuses(self):
        self.start_app(folder=os.path.join(self.d, "notes", "2026-12-10_0700_buy-milk.md"))   # a file, not a folder
        r = self.c.handle("note buy tape")
        self.assertFalse(r["ok"])
        self.assertEqual(r["reply"], "Field Station couldn't do that: the notes folder can't be written.")

    def test_state_through_the_app(self):
        self.start_app()
        s = self.c.state()
        self.assertEqual(s["today"]["next"]["what"], "Work")
        self.assertEqual([lp["title"] for lp in s["loops"]], ["Dock 4 belt squeal", "Car low beams"])

    # ----- connecting
    def test_connect_rules(self):
        ok = {"app": "x", "url": "http://127.0.0.1:9/jasper/v1", "abilities": ["notes.create", "fly.away"]}
        self.assertEqual(self.post("/v1/connect", ok), (200, {"ok": True, "app": "x", "abilities": ["notes.create"],
                                                              "ignored": ["fly.away"]}))
        for bad in ({**ok, "app": "Bad App!"}, {**ok, "url": "http://example.com/x"},
                    {**ok, "url": "http://192.168.1.5:80/x"}, {**ok, "abilities": "notes.create"}, []):
            self.assertEqual(self.post("/v1/connect", bad)[0], 400, bad)

    def test_newest_app_wins_an_ability(self):
        self.post("/v1/connect", {"app": "old", "url": "http://127.0.0.1:9/a", "abilities": ["notes.create",
                                                                                              "loops.list"]})
        self.post("/v1/connect", {"app": "new", "url": "http://127.0.0.1:9/b", "abilities": ["notes.create"]})
        self.assertEqual(self.registry.abilities(), {"notes.create": "new", "loops.list": "old"})
        self.assertEqual(self.c.info()["abilities"], {"notes.create": "new", "loops.list": "old"})

    def test_remembered_after_restart_and_disconnect(self):
        self.start_app()
        again = Registry(os.path.join(self.d, "cfg", "apps.json"))
        self.assertEqual(set(again.abilities()), set(ABILITIES))
        self.assertEqual(self.post("/v1/disconnect", {"app": "field-station"}), (200, {"ok": True}))
        self.assertEqual(self.registry.abilities(), {})
        self.assertEqual(Registry(os.path.join(self.d, "cfg", "apps.json")).abilities(), {})
        self.assertEqual(self.post("/v1/disconnect", {"app": "field-station"})[0], 404)

    def test_app_keeps_connecting_by_itself(self):
        app = App("field-station", "Field Station", notes_abilities(self.notes), port=0, hub=self.url, retry=0.05)
        app.start()
        self.addCleanup(app.stop)
        for _ in range(100):
            if app.connected:
                break
            time.sleep(0.02)
        self.assertTrue(app.connected)
        self.registry.disconnect("field-station")           # as if the hub forgot it
        for _ in range(100):
            if self.registry.abilities():
                break
            time.sleep(0.02)
        self.assertIn("notes.create", self.registry.abilities())

    # ----- the mic and events
    def test_mic_hold(self):
        self.assertEqual(self.c.mic(True), {"held": True})
        self.assertTrue(self.node.mic_held)
        self.assertEqual(Client(self.url, app="other").mic(False), {"held": True})   # someone else still holds it
        self.assertEqual(self.c.mic(False), {"held": False})
        self.assertEqual(self.post("/v1/mic", {"hold": "yes"})[0], 400)

    def test_events(self):
        self.start_app()
        got, ready = [], threading.Event()

        def listen():
            for ev in Client(self.url).events(timeout=5):
                got.append(ev)
                ready.set()
                if ev["kind"] == "answer":
                    break
        q_before = len(self.node.events._subs)
        threading.Thread(target=listen, daemon=True).start()
        for _ in range(100):
            if len(self.node.events._subs) > q_before:
                break
            time.sleep(0.02)
        self.c.mic(True)
        self.c.handle("note buy tape")
        for _ in range(100):
            if got and got[-1]["kind"] == "answer":
                break
            time.sleep(0.02)
        kinds = [e["kind"] for e in got]
        self.assertEqual(kinds, ["mic", "answer"])
        ans = got[-1]["data"]
        self.assertEqual((ans["from"], ans["reply"], ans["by"]), ("tests", "Noted.", "field-station"))

    # ----- Hey Jasper on the hub
    def test_hub_listener(self):
        self.start_app()

        class FakeListener:
            def __init__(self, engine, on_event=None, speaker=None):
                self.engine, self.on_event, self.speaker = engine, on_event, speaker
                self.status, self.paused, self.started = "Listening for Hey Jasper", None, False

            def start(self):
                self.started = True

            def pause(self, on, wait=1.0):
                self.paused = on

        got = []
        q = self.node.events.subscribe()
        lis = self.node.listen(FakeListener, speaker=None)
        self.assertTrue(lis.started)
        self.assertFalse(lis.paused)
        r = lis.engine.handle_text("note buy tape")          # what the listener does after a wake
        self.assertEqual((r.action, r.reply, r.ok), ("quick_note", "Noted.", True))
        lis.on_event("answer", {"heard": "note buy tape", "reply": r.reply})
        self.c.mic(True)
        self.assertTrue(lis.paused)
        self.c.mic(False)
        self.assertFalse(lis.paused)
        while not q.empty():
            got.append(q.get_nowait())
        self.assertEqual([e["kind"] for e in got], ["answer", "mic", "mic"])   # handle() itself doesn't publish
        self.assertEqual(got[0]["data"]["from"], "hub-mic")
        self.assertFalse(got[0]["data"]["spoken"])          # no speaker: nothing was said out loud
        self.assertEqual(self.c.info()["listener"]["status"], "Listening for Hey Jasper")
        self.assertTrue(os.path.exists(os.path.join(self.notes, r.data["file"])))

    def test_hub_listener_starts_paused_if_held(self):
        class FakeListener:
            status = ""

            def __init__(self, engine, on_event=None, speaker=None):
                self.paused = None

            def start(self):
                pass

            def pause(self, on, wait=1.0):
                self.paused = on
        self.c.mic(True)
        self.assertTrue(self.node.listen(FakeListener, speaker=None).paused)

    def test_app_on_connect(self):
        calls = []
        app = App("field-station", "Field Station", notes_abilities(self.notes), port=0, hub=self.url,
                  on_connect=lambda: calls.append(1))
        app.start(connect=False)
        self.addCleanup(app.stop)
        app.connect()
        app.connect()
        self.assertEqual(len(calls), 2)

    # ----- devices: help on the hub follows the device that asked
    def test_help_follows_the_asking_device(self):
        self.assertNotIn("call", self.c.handle("help")["data"]["commands"])
        phone = Client(self.url, app="jasper", device="phone")
        self.assertIn("call", phone.handle("help")["data"]["commands"])
        self.assertEqual(self.node.engine.device, "pi")

    def test_not_a_hub(self):
        node = Node(Engine(self.notes, log_path=os.path.join(self.d, "x.jsonl")), {"id": "1", "name": "n"})
        self.assertEqual(node.connect({})[0], 404)
        self.assertEqual(node.apps()[0], 404)
        self.assertNotIn("abilities", node.info())


if __name__ == "__main__":
    unittest.main()
