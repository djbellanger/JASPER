import os
import time
import unittest

try:
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    import pygame
except ImportError:
    pygame = None


@unittest.skipUnless(pygame, "pygame not installed")
class OverlayTest(unittest.TestCase):
    def setUp(self):
        from jasper.screen import Overlay
        self.s = pygame.Surface((800, 480))
        self.ov = Overlay()

    def test_wake_then_answer_then_tap(self):
        self.ov.event("wake")
        self.ov.draw(self.s)
        self.assertTrue(self.ov.active)
        self.ov.event("answer", {"heard": "what's next", "reply": "Nothing on the list.", "data": {}})
        self.ov.draw(self.s)
        self.assertEqual(self.ov.card["reply"], "Nothing on the list.")
        self.assertTrue(self.ov.tap())
        later = time.monotonic() + 1
        for i in range(30):                       # the border fades out over a second or so
            self.ov.draw(self.s, later + i * 0.1)
        self.assertFalse(self.ov.active)

    def test_intro_plays_every_frame_and_ends(self):
        self.ov.event("answer", {"reply": "I'm JASPER.", "data": {"show": "intro"}})
        t0 = self.ov.intro_t0
        for i in range(0, 100, 3):
            self.ov.draw(self.s, t0 + i / 10)
        self.ov.draw(self.s, t0 + 10.6)
        self.assertIsNone(self.ov.intro_t0)

    def test_tap_beside_the_card_is_left_for_the_host(self):
        self.ov.event("answer", {"heard": "x", "reply": "y", "data": {}})
        self.ov.draw(self.s)
        self.assertFalse(self.ov.tap((5, 5)))
        self.assertTrue(self.ov.tap((400, 440)))

    def test_tap_does_nothing_when_idle(self):
        self.assertFalse(self.ov.tap())


class MascotTest(unittest.TestCase):
    def test_shapes_fit_the_box(self):
        from jasper.mascot import BOX, shapes, svg
        for part in shapes().values():
            for poly in part:
                for x, y in poly:
                    self.assertTrue(0 <= x <= BOX[0] and 0 <= y <= BOX[1])
        self.assertIn('class="tie"', svg())

    def test_phone_intro_has_the_same_mascot(self):
        from jasper.mascot import svg
        here = os.path.dirname(__file__)
        with open(os.path.join(here, "..", "android", "app", "src", "main", "assets", "intro.html")) as f:
            self.assertIn(svg(), f.read(), "run python3 -m jasper.mascot and paste it into intro.html")
