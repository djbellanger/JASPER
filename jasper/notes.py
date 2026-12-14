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


class FolderStore:
    """The notes folder as a plain folder on disk (the Pi, a computer).

    A host that can't hand over a folder path (the phone, where the folder is an Android document tree)
    passes its own object with the same three methods instead.
    """

    def __init__(self, folder: str):
        self.folder = os.path.expanduser(folder)

    def names(self) -> list:
        """File names in the top of the folder."""
        if not os.path.isdir(self.folder):
            return []
        return [f for f in os.listdir(self.folder) if os.path.isfile(os.path.join(self.folder, f))]

    def read(self, path: str) -> str:
        """Text of a file, e.g. "2026-12-14_0900_car.md" or "settings/today.md". "" if it isn't there."""
        try:
            with open(os.path.join(self.folder, path), encoding="utf-8") as f:
                return f.read()
        except OSError:
            return ""

    def write(self, name: str, text: str) -> bool:
        """Creates or replaces a file in the top of the folder."""
        try:
            os.makedirs(self.folder, exist_ok=True)
            with open(os.path.join(self.folder, name), "w", encoding="utf-8") as f:
                f.write(text)
            return True
        except OSError:
            return False


class Notes:
    def __init__(self, folder):
        """folder: a path, or a store object with names(), read(path) and write(name, text)."""
        self.store = FolderStore(folder) if isinstance(folder, (str, os.PathLike)) else folder

    # ----- files
    def note_files(self) -> list:
        """Note file names, newest first (names start with the date)."""
        return sorted((f for f in self.store.names() if f.endswith(".md") and f[:4].isdigit()
                       and ".sync-conflict" not in f), reverse=True)

    def read(self, name: str) -> str:
        return self.store.read(name) or ""

    def setting(self, name: str) -> str:
        """A file from settings/, or "" if it isn't there."""
        return self.read("settings/" + name)

    def _write_new(self, title: str, body: str, now: datetime.datetime) -> str:
        """Saves a new note and returns its file name, or "" if it couldn't be saved."""
        taken = set(self.store.names())
        base = f"{now:%Y-%m-%d_%H%M}_{slug(title)}"
        name, n = base + ".md", 2
        while name in taken:
            name, n = f"{base}-{n}.md", n + 1
        return name if self.store.write(name, body) else ""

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
        return bool(self.store.write(name, new))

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
