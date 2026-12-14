# JASPER engine design

Status: **phase 1 engine core built (v0.1.0)**: text in, action and reply out, with tests. Speech in and out come after the Field Station voice spike (field-station #17) picks the speech setup.

## What the engine is

A Python library that turns speech into actions and spoken replies. It has no screen of its own. The Field Station is its first host; a robot body can be a later host using the same library.

```
mic -> [STT] -> text -> [parser] -> command -> [actions] -> result -> [TTS] -> speaker
                                                    |
                                               FieldNotes files
```

## Rules

1. **Code is public, personal data is private.** No names, routines or personal settings in this repo. The engine reads them from local files at runtime.
2. **No UI in the engine.** Hosts (Field Station, later the robot) draw screens. The engine only takes text or audio in and gives results out.
3. **Allow-list actions.** The engine can only do what's in its action registry. Phase 3 AI answers can pick from that list, nothing else.
4. **Offline first.** Phases 1 and 2 work with no internet.
5. **Log every command.** Text heard, command matched, result, confidence. Stored locally, used to measure accuracy over time.
6. **Works with old files.** Reads the Field Station note and settings formats as they are. Never changes them.

## How the Field Station uses it (decided Dec 14)

- **Optional add-on.** The Field Station tries `import jasper`. If it isn't installed, voice features stay hidden and the app works exactly as today.
- **Install on the Pi:** clone this repo to `~/jasper` (public, so no keys needed). The Field Station UPDATE button pulls both repos.
- **Host API (sketch):**

```python
from jasper import Engine

engine = Engine(notes_dir="~/FieldNotes")
result = engine.handle_text("read my loops")
result.action   # "read_loops"
result.reply    # "You have 3 open loops. Oldest is the car low beams, 2 days."
result.data     # structured data the host can show on screen
```

- Speech-to-text and text-to-speech sit behind small adapter classes (`Listener`, `Speaker`), so Vosk, Piper or espeak-ng can be swapped without touching the parser.

## Personal settings (decided Dec 14)

- Runtime settings (personality, nudge rules) live in `FieldNotes/settings/jasper/`, synced by Syncthing like the other Field Station settings. Editable from the phone.
- The private notes about Dennis live in a separate private repo and are for planning, not for the running engine.
- This repo defines the file formats and ships safe defaults.

## Phases

**Phase 1: commands (offline)**. Engine core done: `jasper/engine.py`, allow-list in `COMMANDS`. Left: hook into the Field Station (field-station #37) and hold-to-talk.
- Hold-to-talk now, wake word later
- Vosk grammar mode with a fixed command list: "new problem", "quick note", "close loop", "what's next", "read my loops", "spin", "start timer"
- Anything that isn't a command becomes a quick note
- Reads existing files: notes (open loops = empty `Fix done:`), `settings/today.md`, `settings/microtasks.md`

**Phase 2: spoken replies**
- Offline TTS (Piper or espeak-ng) through a USB audio adapter
- Short, factual replies

**Phase 3: smarter answers (optional, online)**
- An AI model answers free-form questions, can only act through the allow-list
- Notes stay local unless the user says otherwise

## Design principles for behavior

- Comes to you: nudges and check-ins, not something to remember to open
- One next action, not a list
- Zero-friction capture, sort later
- A bridge to people, not a replacement: point out waiting messages and commitments, draft replies, break hard calls into steps
- No guilt: missed items get rescheduled, no totals or streaks

## Open questions

- Wake word engine, speaker hardware, voice and personality
- Mic setup (decided by field-station #17)
- How UPDATE pulls two repos without hand-run commands
