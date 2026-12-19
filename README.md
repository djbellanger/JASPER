# JASPER

**Just Another Smart Personal Errand Robot.** An offline-first voice assistant engine: speech in, actions and spoken replies out.

Its first body is the [Field Station](https://github.com/djbellanger/field-station), a DIY wearable field-notes computer (Raspberry Pi 3B+, 5" touchscreen). Later, the same engine is meant to run a robot.

**Status:** v0.3.0. The engine (text in, one action and a short reply out) and the first JASPER **node**: JASPER runs as its own program and apps talk to it through a small API, so JASPER can grow without updating the apps. See [docs/NODE.md](docs/NODE.md) and [docs/DESIGN.md](docs/DESIGN.md).

## Try it

Needs Python 3.10 or newer, nothing else.

```bash
git clone https://github.com/djbellanger/JASPER ~/jasper
cd ~/jasper
python3 -m jasper "what's next"
```

Leave out the words to type several commands. It reads and writes the Field Station notes folder, `~/FieldNotes` (change it with `--notes`).

| Say | What happens |
|---|---|
| what's next | Current schedule block and the next one, from `settings/today.md` |
| read my loops | How many problem notes are still open, and the oldest |
| new problem *jammed conveyor* | Saves a problem note; it stays an open loop until it's fixed |
| quick note *call the vet* | Saves a quick note |
| close loop *car* | Fills in Fix done on the open loop that matches |
| spin | Picks one small thing from your micro tasks and open loops |
| start timer *25 minutes* | Tells the host to start a timer (10 minutes if no number) |
| help | Lists the commands this device can do (the phone's alarm, call, music and so on only on the phone) |

Anything else is saved as a quick note, so nothing you say is lost. Every command is logged on the device in `~/.local/share/jasper/log.jsonl`.

## JASPER on your phone

The JASPER Android app is in [`android/`](android/). Install `JASPER.apk` from the
[releases page](https://github.com/djbellanger/JASPER/releases). It runs this same engine on the phone and can be
the phone's assistant (long-press power).

## Run a JASPER node

```bash
python3 -m jasper serve                  # JASPER on http://127.0.0.1:5277 until you stop it
python3 -m jasper service install        # or: start it now and at every login (Linux, e.g. the Pi)
python3 -m jasper service status
```

The node restarts itself when its code changes, so `git pull` in this folder is all an update takes.

Ask it from anywhere on the same device:

```bash
curl -s -X POST localhost:5277/v1/handle -d '{"text": "what'\''s next"}'
```

From a Python app (returns `None` if JASPER isn't running, so the app can carry on without it):

```python
from jasper.client import Client

jasper = Client(app="my-app")
r = jasper.handle("read my loops")
print(r["reply"] if r else "JASPER isn't running")
```

The API (`/v1/info`, `/v1/handle`, `/v1/state`) is in [docs/NODE.md](docs/NODE.md).

## Use the engine directly

```python
from jasper import Engine

engine = Engine(notes_dir="~/FieldNotes")
r = engine.handle_text("read my loops")
r.action   # "read_loops"
r.reply    # "You have 2 open loops. Oldest is Car low beams, 2 days."
r.data     # details to draw on screen
```

If the host can't hand over a folder path (on Android the notes folder is a document tree, not a path), pass
any object with these three methods instead of the path:

```python
class MyStore:
    def names(self): ...             # file names in the top of the notes folder
    def read(self, path): ...        # text of "a-note.md" or "settings/today.md", "" or None if missing
    def write(self, name, text): ... # create or replace a file in the top of the folder, True if it worked

engine = Engine(notes_dir=MyStore())
```

## Tests

```bash
python3 -m unittest discover -s tests
```

## Goals

- Capture a thought the moment it happens
- Track open loops and bring them back before they're forgotten
- Answer "what do I do right now?" with one small next step
- Work offline; keep notes local
