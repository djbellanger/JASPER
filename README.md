# JASPER

**Just Another Smart Personal Errand Robot.** An offline-first voice assistant engine: speech in, actions and spoken replies out.

Its first body is the [Field Station](https://github.com/djbellanger/field-station), a DIY wearable field-notes computer (Raspberry Pi 3B+, 5" touchscreen). Later, the same engine is meant to run a robot.

**Status:** phase 1 engine core (v0.1.0): typed or recognized text in, one action and a short reply out. No microphone or speaker code yet. See [docs/DESIGN.md](docs/DESIGN.md).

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
| help | Lists the commands |

Anything else is saved as a quick note, so nothing you say is lost. Every command is logged on the device in `~/.local/share/jasper/log.jsonl`.

## Use it from a host app

```python
from jasper import Engine

engine = Engine(notes_dir="~/FieldNotes")
r = engine.handle_text("read my loops")
r.action   # "read_loops"
r.reply    # "You have 2 open loops. Oldest is Car low beams, 2 days."
r.data     # details to draw on screen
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
