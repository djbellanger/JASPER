"""Reads and writes the Field Station's files in the notes folder (normally ~/FieldNotes).

Same formats and rules as the Field Station apps (pi/run.py there), so notes made here look exactly
like notes made on the Pi or the phone. Settings files are only read, never created or changed.
"""
from __future__ import annotations

import datetime
import os
import re

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]   # index = datetime.weekday()
PROBLEM_LABELS = ["Who", "What", "Started", "Where", "Why", "Fix idea", "Fix done", "Tags"]


def slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:40] or "note"


class Notes:
    def __init__(self, folder: str):
        self.folder = os.path.expanduser(folder)

    # ----- files
    def note_files(self) -> list:
        """Note file names, newest first (names start with the date)."""
        if not os.path.isdir(self.folder):
            return []
        return sorted((f for f in os.listdir(self.folder) if f.endswith(".md") and f[:4].isdigit()), reverse=True)

    def read(self, name: str) -> str:
        try:
            with open(os.path.join(self.folder, name), encoding="utf-8") as f:
                return f.read()
        except OSError:
            return ""

    def setting(self, name: str) -> str:
        """A file from settings/, or "" if it isn't there."""
        return self.read(os.path.join("settings", name))

    def _write_new(self, title: str, body: str, now: datetime.datetime) -> str:
        os.makedirs(self.folder, exist_ok=True)
        base = f"{now:%Y-%m-%d_%H%M}_{slug(title)}"
        name, n = base + ".md", 2
        while os.path.exists(os.path.join(self.folder, name)):
            name, n = f"{base}-{n}.md", n + 1
        with open(os.path.join(self.folder, name), "w", encoding="utf-8") as f:
            f.write(body)
        return name

    # ----- notes
    def add_quick(self, text: str, now: datetime.datetime) -> str:
        text = text.strip()
        title = text.split("\n")[0][:40] or "Quick note"
        return self._write_new(title, f"# {title}\nNoticed: {now:%Y-%m-%d %H:%M}\n\n{text}\n", now)

    def add_problem(self, what: str, now: datetime.datetime) -> str:
        """A problem note with only What filled in. Its empty Fix done makes it an open loop."""
        what = what.strip()
        title = what[:60] or "Problem note"
        lines = [f"# {title}", f"Noticed: {now:%Y-%m-%d %H:%M}"]
        lines += [f"{label}: {what if label == 'What' else ''}" for label in PROBLEM_LABELS]
        return self._write_new(title, "\n".join(lines) + "\n", now)

    def open_loops(self) -> list:
        """Problem notes whose 'Fix done:' line is still empty. Newest first."""
        out = []
        for fn in self.note_files():
            txt = self.read(fn)
            m = re.search(r"^Fix done:[ \t]*(.*)$", txt, re.M)
            if m and not m.group(1).strip():
                title = txt.split("\n", 1)[0].lstrip("# ").strip() or fn[:-3]
                where = re.search(r"^Where:[ \t]*(.*)$", txt, re.M)
                out.append({"file": fn, "title": title, "where": where.group(1).strip() if where else "",
                            "date": fn[:10]})
        return out

    def mark_done(self, name: str, now: datetime.datetime, how: str = "done") -> bool:
        txt = self.read(name)
        new = re.sub(r"^Fix done:[ \t]*$", f"Fix done: {how} {now:%Y-%m-%d %H:%M}", txt, count=1, flags=re.M)
        if new == txt:
            return False
        with open(os.path.join(self.folder, name), "w", encoding="utf-8") as f:
            f.write(new)
        return True

    # ----- settings
    def micro_tasks(self) -> list:
        return [ln[2:].strip() for ln in self.setting("microtasks.md").splitlines()
                if ln.startswith("- ") and ln[2:].strip()]

    def today_blocks(self, day: str) -> list:
        """Blocks of settings/today.md for one day ("Mon".."Sun") as (minutes, "HH:MM", what), sorted.
        "[Mon Thu]" limits a block to those days; a reminder marker like "!10" at the end is ignored."""
        blocks = []
        for ln in self.setting("today.md").splitlines():
            m = re.match(r"^\s*(\d{1,2}):(\d{2})\s+(.+)$", ln)
            if not m:
                continue
            what = re.sub(r"\s*!(now|\d{1,3})$", "", m.group(3).strip()).strip()
            days = set(DAYS)
            tag = re.match(r"^\[([^\]]*)\]\s*(.*)$", what)
            if tag:
                days = {d for d in (t[:3].capitalize() for t in re.split(r"[\s,]+", tag.group(1)) if t) if d in DAYS} \
                    or set(DAYS)
                what = tag.group(2).strip()
            if day in days and what:
                h = int(m.group(1))
                blocks.append((h * 60 + int(m.group(2)), f"{h:02d}:{m.group(2)}", what))
        return sorted(blocks)
