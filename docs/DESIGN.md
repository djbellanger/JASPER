# JASPER engine design

Status: **phase 1 engine core built (v0.2.0)**: text in, action and reply out, with tests. Speech in and out come after the Field Station voice spike (field-station #17) picks the speech setup.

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

## How the phone app uses it (decided Dec 14)

- **Same engine, not a copy.** The Android app runs this Python package inside the app (Chaquopy). Its build
  pulls this repo, so a new command here reaches the phone with the next app build. No second version to keep
  in step.
- **Storage:** the phone can't give the engine a folder path, so it passes a small store object
  (`names`, `read`, `write`) that goes through the folder the app already has permission for.
- **Clock:** the phone passes the current local time in, so times match the phone's clock and time zone.
- **What the phone adds:** a JASPER tab (type or talk, replies shown and spoken aloud), a JASPER home screen
  tile that goes straight to listening, and `start timer` uses the same alarm as Spin.

## JASPER as the phone's assistant (spec, Dec 14)

**Goal:** JASPER replaces the phone's built-in assistant. Long-press power (or swipe up from a bottom
corner) opens JASPER over whatever app is on screen, and saying "Jasper" anywhere in a sentence works
hands-free. No tab or button needed.

### How Android allows it

Android has a setting for this: **Settings > Apps > Default apps > Digital assistant app**. An app is listed
there when it provides a voice interaction service (Android's assistant API). Choosing JASPER there:

- long-press power, the home button or the corner swipe opens JASPER instead of Google
- JASPER opens as a panel over the current app, works on the lock screen, and can see what's on screen if
  you allow it (useful later: "Jasper, save this")
- Google Assistant / Gemini stop answering those gestures (they can be switched back any time)

What a third-party assistant can't do: use the phone's built-in low-power "Hey Google" chip. That's kept for
apps that come with the phone. So the wake word needs our own listener (below).

### Parts

| Part | What it does | Stage |
|---|---|---|
| Engine | Already inside the app (Chaquopy), same as the Pi | Done |
| Speaking | Phone text-to-speech, Speak replies ON/OFF | Done |
| **Assistant panel** | The default-assistant service. Opens a small panel at the bottom: "Listening...", what was heard, the answer, spoken out loud. Closes itself a few seconds later | A |
| **Wake word** | A listening service with an offline model (Vosk, same choice as the Pi voice spike, field-station #17) that only waits for "Jasper". When it hears it, it opens the assistant panel | B |
| **Jasper anywhere in the sentence** | The listener keeps the last ~8 seconds of sound in memory only. When it hears "Jasper", it works out the whole sentence, so "what's next, Jasper" works too | C |
| **Phone commands** | To truly replace the built-in assistant: set an alarm, set a timer in the clock app, call or text someone, open an app, turn on the flashlight, play/pause music. Each one is a new allow-list command, done by the phone through Android's standard requests | D |

### Rules

- **Offline.** The wake word and engine run on the phone. Audio is never saved or sent anywhere. The rolling
  8 seconds is overwritten in memory.
- **Visible.** While the wake word is on, Android shows a notification ("JASPER is listening") and the green
  mic dot. A **Pause listening** button on the notification, and it pauses itself while a call is on.
- **Allow-list still applies.** Phone commands are new allow-list entries, not open control of the phone.
  Calling or texting reads back who and what before doing it.
- **Same everywhere.** The Pi uses the same wake word model and the same "Jasper anywhere" rule, so it
  behaves the same on both. Laptop and others follow through the hub (stage 2 above).

### Limits to know

- Android requires the listening service to be started from the app once after each phone restart.
- Battery: an always-on listener costs some battery. To be measured on the real phone in stage B.
- The wake word model is a one-time ~40-80 MB download inside the app.
- Android Auto and watches don't let other assistants replace Google there.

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

## JASPER everywhere (direction, not built)

**Goal:** one JASPER on every personal device (Pi, phone, laptop, later a robot and more), with the same memory everywhere, so the assistant is always with you.

### Who does what

| Layer | Job | Today |
|---|---|---|
| **Engine** | Understands a request and picks an action from the allow-list | This repo |
| **Hosts** | Devices with a screen, mic or speaker. They show and speak results | Field Station Pi, Field Station phone app |
| **Hub** | One always-on JASPER that every host talks to. Holds the shared state and decides which device acts | Not built |
| **Transport** | Moves files between devices | Syncthing |

JASPER coordinates, the transport only delivers. Syncthing knows files changed; JASPER knows what they mean ("this loop is open", "this reminder was already shown"). Keeping them apart means the transport can be swapped later without rebuilding JASPER.

### Why not write our own sync

Copying files is the solved part. The hard parts (two devices editing the same note offline, devices finding each other across networks, encryption, deletes coming back, Android stopping background apps) took Syncthing years. JASPER's value is the coordination on top, so effort goes there.

### Stages

1. **Engine in each host (now).** Each device runs the engine against its own copy of the notes; Syncthing keeps the copies in step. The Pi gets it first (field-station #37).
2. **The hub.** The engine also runs as a small service (`python3 -m jasper serve`) on an always-on device at home: the Pi to start, a small home computer later. Hosts send what was heard and get a result back over a simple local API:
   ```
   POST /handle   {"text": "what's next", "device": "phone"}   ->  Result
   GET  /state                                                  ->  loops, schedule, pending nudges
   ```
   Every device then answers the same way from the same state. If the hub can't be reached, a host falls back to its own engine and files (stage 1), so nothing stops working offline.
3. **Coordination.** The hub decides which device should act:
   - one reminder pings one device (the one in use), not all of them
   - hand off ("send this to my phone")
   - knows which devices are around and what each can do (screen, speaker, camera)
4. **Smarter answers (phase 3)** plug into the hub, still limited to the allow-list.

### Privacy

- The hub runs at home on your own hardware. No public cloud by default.
- Reaching it away from home uses a private network between your own devices (for example Tailscale or WireGuard), not an open port.
- Notes stay plain Markdown files, readable without JASPER.

### Open questions

- Which device is the first hub (the Pi 3B+ may be too small once voice and TTS run on it)
- How hosts sign in to the hub (per-device keys)
- How "the device in use" is detected (last touched, screen on, nearby)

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
- Hub design: see JASPER everywhere above
