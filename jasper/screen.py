"""JASPER on a pygame screen: the glowing border while he's listening, a card with what he heard and his answer,
and the full-screen "introduce yourself" intro. For hosts like Field Station on the Pi, which has a screen but no
speaker, so every answer is shown instead of spoken. Spec: docs/DESIGN.md, "JASPER on the Pi".

    ov = Overlay()
    ov.event(kind, data)      # feed it the Listener's events (on the pygame thread)
    ov.draw(surface)          # last thing each frame; keep redrawing while ov.active
    ov.tap(pos)               # closes the intro (any tap) or the card (a tap on it). True if it used the tap.

pygame is only needed by the host; this module imports it when an Overlay is made.
"""
import math
import time

BG = (11, 18, 32)
PANEL = (18, 28, 46)
INK = (230, 241, 255)
MID = (143, 179, 217)
LINE = (42, 59, 85)
ACCENT = (79, 209, 255)
WARN = (255, 200, 87)

# The border's sweep, as on the phone: cyan, a faint part, cyan, an amber streak, cyan, faint, cyan
_FAINT = ACCENT + (85,)
_STOPS = [(0.0, ACCENT + (255,)), (0.18, _FAINT), (0.33, ACCENT + (255,)), (0.44, WARN + (255,)),
          (0.56, WARN + (255,)), (0.67, ACCENT + (255,)), (0.82, _FAINT), (1.0, ACCENT + (255,))]

OFF, LISTENING, THINKING, ANSWER = "off", "listening", "thinking", "answer"
_SPIN = {OFF: 40, LISTENING: 70, THINKING: 220, ANSWER: 35}       # degrees a second

INTRO_LEN = 9.4
WORDS = ["Just", "Another", "Smart", "Personal", "Errand", "Robot"]


def _sweep(t):
    t %= 1.0
    for (a, ca), (b, cb) in zip(_STOPS, _STOPS[1:]):
        if t <= b:
            k = (t - a) / (b - a)
            return tuple(int(x + (y - x) * k) for x, y in zip(ca, cb))
    return _STOPS[-1][1]


def _clamp(x, lo=0.0, hi=1.0):
    return lo if x < lo else hi if x > hi else x


def _ease_out(x):
    x = _clamp(x)
    return 1 - (1 - x) ** 3


def _back_out(x):
    # overshoots a little, like the drop-in on the phone
    x = _clamp(x)
    c = 2.2
    return 1 + (c + 1) * (x - 1) ** 3 + c * (x - 1) ** 2


def _wrap(font, text, width, max_lines):
    words, lines, cur = text.split(), [], ""
    for w in words:
        test = (cur + " " + w).strip()
        if font.size(test)[0] <= width or not cur:
            cur = test
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        while lines[-1] and font.size(lines[-1] + "...")[0] > width:
            lines[-1] = lines[-1][:-1]
        lines[-1] = lines[-1].rstrip() + "..."
    return lines


class Overlay:
    def __init__(self, size=(800, 480)):
        import pygame
        self.pg = pygame
        pygame.font.init()
        self.size = size
        self.state = OFF
        self.shown = 0.0            # the border's fade, 0 to 1
        self.angle = 0.0
        self.card = None            # {"title", "heard", "reply", "until"}
        self.intro_t0 = None        # when the intro started
        self.intro_out = None       # when its fade out started
        self.status = ""            # the listener's last status line, for a settings or system screen
        self._last = None
        self._fonts = {}
        self._intro_cache = None
        self._card_rect = None

    # ---- input ----

    def event(self, kind, data=None):
        data = data or {}
        now = time.monotonic()
        if kind == "status":
            self.status = data.get("text", "")
        elif kind == "wake":
            self.state = LISTENING
            self.card = {"title": "Listening...", "heard": "", "reply": "", "until": now + 12}
        elif kind == "heard":
            self.state = LISTENING
            if self.card is None:
                self.card = {"title": "Listening...", "heard": "", "reply": "", "until": now + 12}
            self.card["heard"] = data.get("text", "")
            self.card["until"] = now + 12
        elif kind == "thinking":
            self.state = THINKING
        elif kind == "answer":
            reply = data.get("reply", "")
            if (data.get("data") or {}).get("show") == "intro":
                self.card = None
                self.state = OFF
                self.show_intro()
                return
            self.state = ANSWER
            self.card = {"title": "JASPER", "heard": data.get("heard", ""), "reply": reply,
                         "until": now + 6 + min(10, len(reply) / 18)}
        elif kind == "nothing":
            self.state = ANSWER
            self.card = {"title": "JASPER", "heard": "", "reply": "I didn't catch that.", "until": now + 2.5}

    def show_intro(self):
        self.intro_t0 = time.monotonic()
        self.intro_out = None

    def tap(self, pos=None):
        """The intro takes any tap. The card takes a tap on it (or any tap if pos isn't given)."""
        now = time.monotonic()
        if self.intro_t0 is not None:
            if self.intro_out is None:
                self.intro_out = now
            return True
        if self.card is not None and (pos is None or self._card_rect is None or self._card_rect.collidepoint(pos)):
            self.card["until"] = now
            return True
        return False

    @property
    def active(self):
        return self.intro_t0 is not None or self.card is not None or self.shown > 0.01

    # ---- drawing ----

    def draw(self, surface, now=None):
        now = time.monotonic() if now is None else now
        dt = 0.05 if self._last is None else _clamp(now - self._last, 0, 0.2)
        self._last = now
        if self.card is not None and now >= self.card["until"]:
            self.card = self._card_rect = None
            self.state = OFF
        want = 0.0 if self.state == OFF else 1.0
        self.shown += (want - self.shown) * _clamp(dt * (6 if want else 3))
        if self.shown < 0.01 and want == 0:
            self.shown = 0.0
        self.angle = (self.angle + _SPIN[self.state] * dt) % 360

        if self.intro_t0 is not None:
            self._draw_intro(surface, now)
            return
        if self.shown > 0:
            self._draw_border(surface, now)
        if self.card is not None:
            self._draw_card(surface, now)

    def _font(self, size, mono=False, bold=False):
        key = (size, mono, bold)
        if key not in self._fonts:
            names = "dejavusansmono,liberationmono,monospace" if mono else "dejavusans,liberationsans,sans"
            self._fonts[key] = self.pg.font.SysFont(names, size, bold=bold)
        return self._fonts[key]

    def _border_points(self, w, h, inset, step=10):
        pts = []
        x0, y0, x1, y1 = inset, inset, w - 1 - inset, h - 1 - inset
        for a, b in (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))):
            n = max(1, int(math.hypot(b[0] - a[0], b[1] - a[1]) / step))
            for i in range(n):
                pts.append((a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n))
        return pts

    def _draw_border(self, surface, now):
        pg = self.pg
        w, h = surface.get_size()
        if self.state == ANSWER:
            level = 0.75 + 0.25 * math.sin(now * 4)
        elif self.state == LISTENING:
            level = 0.85 + 0.15 * math.sin(now * 2.2)
        else:
            level = 1.0
        base = max(2, round(min(w, h) / 120))
        layer = pg.Surface((w, h), pg.SRCALPHA)
        pts = self._border_points(w, h, base * 0.5)
        cx, cy = w / 2, h / 2
        turn = self.angle / 360
        cols = [_sweep(math.atan2(y - cy, x - cx) / (2 * math.pi) - turn) for x, y in pts]
        for i in range(4, -1, -1):          # wide faint strokes underneath, a thin bright one on top
            width = max(1, int(base * (1 + i * 1.1) * (0.7 + 0.5 * level)))
            alpha = (1.0 if i == 0 else 0.3 / i) * level * self.shown
            for j, (x, y) in enumerate(pts):
                c = cols[j]
                nx, ny = pts[(j + 1) % len(pts)]
                pg.draw.line(layer, (c[0], c[1], c[2], int(c[3] * _clamp(alpha))), (x, y), (nx, ny), width)
        surface.blit(layer, (0, 0))

    def _draw_card(self, surface, now):
        pg = self.pg
        w, h = surface.get_size()
        c = self.card
        pad = 16
        cw = min(w - 40, 640)
        big, small = self._font(24), self._font(18)
        reply_lines = _wrap(big, c["reply"], cw - pad * 2 - 64, 4) if c["reply"] else []
        heard = ('"' + c["heard"] + '"') if c["heard"] else ""
        heard_lines = _wrap(small, heard, cw - pad * 2 - 64, 2) if heard else []
        ch = pad * 2 + 30 + len(heard_lines) * 24 + len(reply_lines) * 30 + (6 if reply_lines and heard_lines else 0)
        ch = max(ch, 84)
        fade = _clamp((c["until"] - now) / 0.4)
        card = pg.Surface((cw, ch), pg.SRCALPHA)
        pg.draw.rect(card, PANEL + (240,), card.get_rect(), border_radius=18)
        pg.draw.rect(card, LINE + (255,), card.get_rect(), width=1, border_radius=18)
        # the J mark
        mx, my = pad + 24, pad + 24
        pg.draw.circle(card, ACCENT, (mx, my), 22, width=2)
        j = self._font(24, bold=True).render("J", True, INK)
        card.blit(j, j.get_rect(center=(mx + 1, my + 1)))
        x = pad + 64
        y = pad
        title = self._font(16, mono=True, bold=True).render(c["title"].upper(), True, ACCENT)
        card.blit(title, (x, y + 4))
        y += 30
        for line in heard_lines:
            card.blit(small.render(line, True, MID), (x, y))
            y += 24
        if reply_lines and heard_lines:
            y += 6
        for line in reply_lines:
            card.blit(big.render(line, True, INK), (x, y))
            y += 30
        card.set_alpha(int(255 * fade))
        self._card_rect = surface.blit(card, ((w - cw) // 2, h - ch - 22))

    # ---- the intro ----

    def _intro_assets(self, w, h):
        if self._intro_cache and self._intro_cache["size"] == (w, h):
            return self._intro_cache
        pg = self.pg
        vmin = min(w, h) / 100
        # faint grid that fades out from the middle
        grid = pg.Surface((w, h), pg.SRCALPHA)
        step = max(8, int(6 * vmin))
        for gx in range(0, w, step):
            pg.draw.line(grid, LINE + (255,), (gx, 0), (gx, h))
        for gy in range(0, h, step):
            pg.draw.line(grid, LINE + (255,), (0, gy), (w, gy))
        mask = pg.Surface((w, h), pg.SRCALPHA)
        cx, cy, far = w // 2, int(h * 0.45), int(math.hypot(w, h) * 0.5)
        for r in range(far, 0, -6):
            k = _clamp((0.75 - r / far) / 0.55)
            mask_alpha = int(255 * 0.18 * k)
            pg.draw.circle(mask, (255, 255, 255, mask_alpha), (cx, cy), r)
        grid.blit(mask, (0, 0), special_flags=pg.BLEND_RGBA_MULT)
        # the scan band
        band_h = max(10, int(18 * vmin))
        band = pg.Surface((w, band_h), pg.SRCALPHA)
        for y in range(band_h):
            a = int(18 * (1 - abs(y / band_h * 2 - 1)))
            pg.draw.line(band, ACCENT + (a,), (0, y), (w, y))
        acro_font = self._font(max(28, min(64, int(10 * vmin))), mono=True, bold=True)
        word_font = self._font(max(22, min(46, int(6.6 * vmin))), bold=True)
        lead_font = self._font(int(word_font.get_height() * 1.1), mono=True, bold=True)
        tag_font = self._font(max(15, min(22, int(4.2 * vmin))), mono=True)
        letters = []
        for wd in WORDS:
            s = acro_font.render(wd[0], True, ACCENT)
            letters.append((s, self._glow(s)))
        dot = acro_font.render(".", True, MID)
        leads = []
        for wd in WORDS:
            s = lead_font.render(wd[0], True, ACCENT)
            leads.append((s, self._glow(s)))
        self._intro_cache = {
            "size": (w, h), "vmin": vmin, "grid": grid, "band": band, "letters": letters, "dot": dot,
            "leads": leads, "word_font": word_font,
            "rests": [word_font.render(wd[1:], True, INK) for wd in WORDS],
            "tag": self._spaced(tag_font, "AT YOUR SERVICE", 0.18, MID),
            "cursor": tag_font.render("_", True, ACCENT),
            "hint": self._spaced(self._font(13), "TAP TO CLOSE", 0.1, LINE),
            "jfont": self._font(10, bold=True),
        }
        return self._intro_cache

    def _glow(self, s):
        # a cheap soft glow: shrink and blow back up
        pg = self.pg
        w, h = s.get_size()
        pad = 12
        g = pg.Surface((w + pad * 2, h + pad * 2), pg.SRCALPHA)
        g.blit(s, (pad, pad))
        small = pg.transform.smoothscale(g, (max(1, g.get_width() // 6), max(1, g.get_height() // 6)))
        g = pg.transform.smoothscale(small, g.get_size())
        g.set_alpha(150)
        return g

    def _spaced(self, font, text, em, color):
        gap = int(font.get_height() * em)
        parts = [font.render(ch, True, color) for ch in text]
        w = sum(p.get_width() for p in parts) + gap * (len(parts) - 1)
        out = self.pg.Surface((max(1, w), font.get_height()), self.pg.SRCALPHA)
        x = 0
        for p in parts:
            out.blit(p, (x, 0))
            x += p.get_width() + gap
        return out

    def _draw_intro(self, surface, now):
        pg = self.pg
        t = now - self.intro_t0
        if self.intro_out is None and t >= INTRO_LEN:
            self.intro_out = now
        if self.intro_out is not None and now - self.intro_out >= 0.6:
            self.intro_t0 = self.intro_out = None
            return
        w, h = surface.get_size()
        a = self._intro_assets(w, h)
        vmin = a["vmin"]
        scene = pg.Surface((w, h))
        scene.fill(BG)
        scene.blit(a["grid"], (0, 0))
        if t > 0.3:
            band = a["band"]
            span = h * 1.3
            y = -0.2 * h + ((t - 0.3) % 3.2) / 3.2 * span
            scene.blit(band, (0, int(y)))

        # Layout: the J mark shrinks from 1.7 s; the letters give way to the words at 4.1 s
        mark = (34 - 16 * _ease_out((t - 1.7) / 0.7)) * vmin
        mark = base = min(mark, 220)
        mark += 4 * vmin * _back_out((t - 6.55) / 0.5)
        swap = _ease_out((t - 4.1) / 0.4)
        acro_h = a["letters"][0][0].get_height()
        row_h = int(a["word_font"].get_height() * 1.12)
        words_h = 6 * row_h + 5 * int(1.2 * vmin)
        tag_h = a["tag"].get_height() + int(5 * vmin)
        top_h = mark + 4 * vmin + acro_h
        bottom_h = mark + 2 * vmin + words_h + tag_h
        total = top_h + (bottom_h - top_h) * swap
        y0 = (h - total) / 2
        cx = w / 2
        gone = _clamp((t - 6.5) / 0.35)            # the J mark gives way to the mascot
        if gone < 1:
            self._draw_mark(scene, (cx, y0 + mark / 2), base, t, gone)
        self._draw_mascot(scene, (cx, y0 + mark / 2), mark, t)

        # J.A.S.P.E.R. drops in from 2.1 s
        if swap < 1:
            parts = []
            for i, (s, g) in enumerate(a["letters"]):
                parts.append((s, g, 2.1 + i * 0.25))
                parts.append((a["dot"], None, 2.2 + i * 0.25))
            total_w = sum(p[0].get_width() for p in parts)
            x = cx - total_w / 2
            ay = y0 + mark + 4 * vmin
            for s, g, start in parts:
                k = (t - start) / 0.35
                if k > 0:
                    e = _back_out(k)
                    scale = 1.4 - 0.4 * e
                    sw, sh = int(s.get_width() * scale), int(s.get_height() * scale)
                    piece = pg.transform.smoothscale(s, (max(1, sw), max(1, sh)))
                    alpha = int(255 * _clamp(k * 2) * (1 - swap))
                    px = x + s.get_width() / 2 - sw / 2
                    py = ay - 0.4 * s.get_height() * (1 - e) + s.get_height() / 2 - sh / 2
                    if g is not None:
                        g.set_alpha(int(150 * alpha / 255))
                        scene.blit(g, (px - 12 * scale, py - 12 * scale))
                    piece.set_alpha(alpha)
                    scene.blit(piece, (px, py))
                x += s.get_width()

        # then each letter grows into its word, from 4.4 s
        if t > 4.4:
            wy = y0 + mark + 2 * vmin
            block_w = max(l.get_width() + r.get_width() for (l, _), r in zip(a["leads"], a["rests"]))
            bx = cx - block_w / 2
            for i, ((lead, glow), rest) in enumerate(zip(a["leads"], a["rests"])):
                k = (t - 4.4 - i * 0.32) / 0.45
                if k <= 0:
                    continue
                e = _ease_out(k)
                rx = bx - 6 * vmin * (1 - e)
                ry = wy + i * (row_h + int(1.2 * vmin))
                alpha = int(255 * e)
                ly = ry + row_h - lead.get_height() - (row_h - a["word_font"].get_height()) / 2 + 3
                glow.set_alpha(int(150 * e))
                scene.blit(glow, (rx - 12, ly - 12))
                lead.set_alpha(alpha)
                scene.blit(lead, (rx, ly))
                # the rest of the word types in, 8 steps over 0.6 s
                typed = int(_clamp((t - 4.6 - i * 0.32) / 0.6) * 8) / 8
                if typed > 0:
                    show = int(rest.get_width() * typed)
                    part = rest.subsurface((0, 0, show, rest.get_height())).copy()
                    part.set_alpha(alpha)
                    scene.blit(part, (rx + lead.get_width() + 1, ry + (row_h - rest.get_height()) / 2))
            # sign-off at 7 s, with a blinking cursor
            k = _clamp((t - 7.0) / 0.8)
            if k > 0:
                tag = a["tag"]
                ty = wy + words_h + int(5 * vmin)
                tx = cx - (tag.get_width() + a["cursor"].get_width()) / 2
                tag.set_alpha(int(255 * k))
                scene.blit(tag, (tx, ty))
                if t < 7.6 or (t - 7.6) % 1.0 < 0.5:
                    cur = a["cursor"]
                    cur.set_alpha(int(255 * k))
                    scene.blit(cur, (tx + tag.get_width() + 4, ty))

        k = _clamp((t - 2.5) / 0.6) * (1 - _clamp((t - 6.4) / 0.5))     # gone before the sign-off
        if k > 0:
            hint = a["hint"]
            hint.set_alpha(int(255 * k))
            scene.blit(hint, (cx - hint.get_width() / 2, h - 18 - hint.get_height()))

        fade = _clamp(t / 0.4)
        if self.intro_out is not None:
            fade *= 1 - _clamp((now - self.intro_out) / 0.6)
        scene.set_alpha(int(255 * fade))
        surface.blit(scene, (0, 0))

    def _draw_mascot(self, scene, center, size, t):
        """The A in a collar and tie (jasper/mascot.py) pops in where the mark was, then the tie swings."""
        k = (t - 6.6) / 0.6
        if k <= 0:
            return
        pg = self.pg
        e = _back_out(k)
        h = max(8, int(size * 0.95 * (0.6 + 0.4 * e)))
        body, tie, glow = self._mascot_art(h)
        cx, cy = center[0], center[1] - 0.3 * h * (1 - min(1, e))
        alpha = int(255 * _clamp(k * 2))
        swing = 0.0
        if t > 7.1:
            tau = t - 7.1
            swing = 14 * math.exp(-2.2 * tau) * math.sin(2 * math.pi * tau * 1.4)
        rect = body.get_rect(center=(int(cx), int(cy)))
        glow.set_alpha(int(alpha * 0.6))
        scene.blit(glow, glow.get_rect(center=rect.center))
        body.set_alpha(alpha)
        scene.blit(body, rect)
        # rotate the tie around its knot
        from .mascot import BOX, TIE_PIVOT
        sc = h / BOX[1]
        pivot = (rect.x + TIE_PIVOT[0] * sc, rect.y + TIE_PIVOT[1] * sc)
        rot = pg.transform.rotate(tie, swing) if abs(swing) > 0.2 else tie
        off = pg.math.Vector2(tie.get_width() / 2 - TIE_PIVOT[0] * sc, tie.get_height() / 2 - TIE_PIVOT[1] * sc)
        off = off.rotate(-swing)
        rot.set_alpha(alpha)
        scene.blit(rot, rot.get_rect(center=(pivot[0] + off.x, pivot[1] + off.y)))

    def _mascot_art(self, h):
        cache = self.__dict__.setdefault("_mascot_cache", {})
        if h in cache:
            return cache[h]
        from .mascot import BOX, COLORS, shapes
        pg = self.pg
        ss = 3                                   # draw big and shrink, for smooth edges
        sc = h * ss / BOX[1]
        size = (int(BOX[0] * sc), int(BOX[1] * sc))
        rgb = lambda hx: tuple(int(hx[i:i + 2], 16) for i in (1, 3, 5))
        pts = lambda p: [(x * sc, y * sc) for x, y in p]
        sh = shapes()
        body = pg.Surface(size, pg.SRCALPHA)
        pg.draw.polygon(body, rgb(COLORS["a"]), pts(sh["a"][0]))
        pg.draw.polygon(body, (0, 0, 0, 0), pts(sh["a"][1]))
        for c in sh["collar"]:
            pg.draw.polygon(body, rgb(COLORS["collar"]), pts(c))
        tie = pg.Surface(size, pg.SRCALPHA)
        pg.draw.polygon(tie, rgb(COLORS["tie"]), pts(sh["tie"][0]))
        pg.draw.polygon(tie, rgb(COLORS["knot"]), pts(sh["knot"][0]))
        out = (int(BOX[0] * h / BOX[1]), h)
        body = pg.transform.smoothscale(body, out)
        tie = pg.transform.smoothscale(tie, out)
        if len(cache) > 40:
            cache.clear()
        cache[h] = (body, tie, self._glow(body))
        return cache[h]

    def _draw_mark(self, scene, center, size, t, gone=0.0):
        if gone > 0:
            # draw it on its own layer so it can fade and shrink away
            pg = self.pg
            n = int(size) + 24
            layer = pg.Surface((n, n), pg.SRCALPHA)
            self._draw_mark(layer, (n / 2, n / 2), size, t)
            k = 1 - 0.4 * gone
            layer = pg.transform.smoothscale(layer, (max(1, int(n * k)), max(1, int(n * k))))
            layer.set_alpha(int(255 * (1 - gone)))
            scene.blit(layer, layer.get_rect(center=(int(center[0]), int(center[1]))))
            return
        pg = self.pg
        cx, cy = center
        r = size * 0.25            # the ring is 27 of 108 in the phone's drawing
        k = _ease_out((t - 0.3) / 1.1)
        if k > 0:
            width = max(2, int(size * 3 / 108))
            rect = pg.Rect(0, 0, int(r * 2), int(r * 2))
            rect.center = (int(cx), int(cy))
            start = math.pi / 2
            glow = pg.Surface(scene.get_size(), pg.SRCALPHA)
            for extra, alpha in ((6, 40), (3, 90)):
                gr = rect.inflate(extra * 2, extra * 2)
                pg.draw.arc(glow, ACCENT + (alpha,), gr, start, start + 2 * math.pi * k, width + extra)
            scene.blit(glow, (0, 0))
            pg.draw.arc(scene, ACCENT, rect, start, start + 2 * math.pi * k, width)
        j = _clamp((t - 1.15) / 0.5)
        if j > 0:
            font = self._font(max(10, int(r * 1.3)), bold=True)
            s = font.render("J", True, INK)
            s.set_alpha(int(255 * j))
            scene.blit(s, s.get_rect(center=(int(cx + r * 0.05), int(cy + r * 0.05))))
