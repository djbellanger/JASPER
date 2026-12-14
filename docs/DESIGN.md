# JASPER engine design

Status: **phase 1 engine core and first node built (v0.3.0)**: text in, action and reply out, with tests. Speech in and out come after the Field Station voice spike (field-station #17) picks the speech setup.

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

## How apps use it (decided Dec 14, replaces the add-on plan)

JASPER is its own program on every device (a **node**), and apps talk to it through one API instead of
carrying it. New JASPER skills then reach every app without updating the apps. The full spec is
[NODE.md](NODE.md).

- **Pi:** JASPER runs as a background service (`python3 -m jasper serve`, started at boot). Field Station on
  the Pi asks it over `127.0.0.1:5277`. Until Field Station is switched over (NODE.md step 4), it still loads
  JASPER from `~/jasper` directly.
- **Phone:** a separate **JASPER app** (this repo, `android/`) runs the engine, the assistant panel and later
  the wake word. Field Station on the phone becomes a client. Until then, test builds of Field Station carry
  the engine inside (Chaquopy), which is how the assistant panel is being tried out.
- **Storage:** a node reads and writes the notes through a store object (`names`, `read`, `write`), so it
  works on a plain folder (Pi, computer) and on Android's folder access (phone).
- Speech-to-text and text-to-speech sit behind small adapters, so Vosk, Piper or espeak-ng can be swapped
  without touching the parser.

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
| **Wake word** | A listening service with an offline model (Vosk, same choice as the Pi voice spike, field-station #17) that only waits for "Hey Jasper" (details below). When it hears it, it opens the assistant panel | B |
| **Jasper anywhere in the sentence** | The listener keeps the last ~8 seconds of sound in memory only. When it hears "Jasper", it works out the whole sentence, so "what's next, Jasper" works too | C |
| **Phone commands** | To truly replace the built-in assistant: set an alarm, set a timer in the clock app, call or text someone, open an app, turn on the flashlight, play/pause music. Each one is a new allow-list command, done by the phone through Android's standard requests | D |

### Assistant panel layout

- A floating rounded card, 24 dp above the gesture bar or navigation buttons.
- Header: J mark, JASPER, status on the right ("Listening...", "Thinking...").
- What was heard, then JASPER's answer.
- Three pill buttons. The first one changes with what JASPER is doing:
  - Listening or speaking: **Stop**, **Open app**, **Close**
  - Otherwise: **Talk again**, **Open app**, **Close**
- **Portal border** (decided Dec 14): whenever the panel opens (Hey Jasper or long-press), a glowing border
  runs around the very edge of the screen (behind the clock, bars and camera cutout), so it's obvious JASPER is on. Cyan with an amber streak that spins:
  - listening: spins, and glows brighter as you talk (follows the mic level)
  - thinking: spins faster
  - speaking: slow spin with a gentle pulse
  - done: fades out
  - a small ring also circles the front camera cutout, spinning the other way
- **Stop** while listening ends listening and acts on nothing ("Stopped. Tap Talk again."). Stop while
  speaking cuts the reply short. Either way the panel stays open and closes itself after 6 seconds.

### Phone commands (stage D, decided Dec 14)

Five new allow-list commands. The engine works out what was asked. The phone does it and writes the final
reply, because only the phone knows if it worked. On a host that can't do them (the Pi, a laptop), the
engine's own reply is "That only works on the phone."

| Command | Say | What the phone does | Reply |
|---|---|---|---|
| `set_alarm` | "set an alarm for 6:30", "wake me up at 7 am", "alarm 5 45" | Sets an alarm in the clock app, no screen in between | "Alarm set for 6:30 AM." |
| `call` | "call Sam", "phone Sam", "call 555 1234" | Finds the contact and opens the phone app with the number ready. You tap the green button | "Sam, mobile. Tap call." |
| `open_app` | "open Spotify", "launch camera", "start Maps" | Opens the app. The panel closes | "Opening Spotify." |
| `flashlight` | "flashlight on", "turn off the flashlight", "torch", "flashlight" | Turns the phone's light on or off. Just "flashlight" switches it | "Flashlight on." |
| `music` | "play music", "pause music", "resume", "next song", "skip", "previous song" | Play, pause, next or previous for whatever music app played last | "Paused." |

Details:
- **Alarm time.** "7", "7:30", "7 30", "seven thirty", with or without am/pm. No am/pm means the next time
  that clock time comes up, so "alarm for 7" at 10 pm is 7 am. No time heard: "What time?" Labeled "JASPER".
- **Call.** Calls always stop at the phone app with the number filled in, so you see who before it rings.
  Contact names are matched loosely ("Sam" finds "Sam Lee"). Two matches: "Which one: Sam Lee or Sam Ortiz?"
  A contact with several numbers uses mobile first. Needs the contacts permission, asked the first time you
  say "call" in the app. From the panel: "Open JASPER once to allow contacts."
- **Open app.** Matched against the apps on the home screen: exact name, then starts-with, then close
  spelling. Not found: "I couldn't find an app called X."
- **Flashlight.** Only the words flashlight or torch. "Turn on the lights" is never the flashlight
  (lights belong to Avanic later, and are a quick note for now). Android may switch the light off if it
  closes JASPER in the background; to check on the real phone.
- **Music.** Uses the phone's media buttons, so it works with Spotify, YouTube Music and the rest with no
  setup. Playing a named song or playlist is not in this step. When the command is play, next or previous,
  the panel shows the reply but doesn't speak it, so it doesn't talk over the music.
- `help` lists the new commands. The engine gets tests for each phrase and for the alarm times.

Not in this step: texting, cancelling alarms, named songs.

### Wake word (stage B, decided Dec 14)

Say **"Hey Jasper"**, the panel opens and listens, then everything works as if you long-pressed power.
The main goal: never wake up from ordinary talk, TV or music.

**How it listens** (changed Dec 14: Vosk in grammar mode never woke on the real phone)
- A keyword spotter, sherpa-onnx, offline: a tiny speech model (about 5 MB, inside the app, no download)
  built only to catch set phrases. It doesn't follow conversation, and nothing it hears goes anywhere.
- Phrases are in `assets/kws/keywords.txt`, as the model's word pieces, with a few spellings of each.
- Runs in a foreground service with the notification "JASPER is listening" and **Pause** / **Stop** buttons.
- The Phone assistant screen has a checklist (assistant, microphone, listening service), a live mic level,
  and the last wake phrase it caught, so it's clear where it's stuck.

**What counts as a wake (all must be true)**
1. Both words: "hey jasper" (also "okay jasper"). "Jasper" on its own never wakes it in this stage.
2. The spotter is sure enough, set by **Sensitivity** (Low, Normal, High; Normal to start). High wakes
   more easily. The "pause before hey" rule was dropped with the switch; the spotter only fires on the
   whole two-word phrase. To be checked on the real phone.
3. JASPER isn't the one talking. It ignores itself while speaking a reply.
4. Not within 3 seconds of the last wake.

**When it doesn't listen**
- During phone and video calls, while the panel is already open (the panel needs the mic), and while
  another app is recording.
- Listening mode in Phone assistant settings: **Off** (default), **Always**, or **While charging**.

**If it wakes by mistake**
- The panel opens, hears nothing, and closes in 4 seconds without saying anything. Nothing is saved.
- After a wake, if what it hears next isn't a command, it is still saved as a note, as now.
- Phone assistant settings show a count, kept on the phone: "Woke 6 times today, 1 with nothing said".
  That's how we tune Sensitivity on the real phone. No audio is kept, only the count.

**Not in this step**
- Stage C, "Jasper" anywhere in a sentence ("what's next, Jasper"). It's the one most likely to trigger
  from random sentences. When we get there, the rule will be: "Jasper" must be at the very start or very
  end with a pause, and the sentence must be a known command. Never a note, never "call" or "open".
- A custom-trained wake word model. Only if the spotter misses or wakes by mistake too often.

**Sounds:** the phone's speech recognizer beeps when the panel starts and stops listening. Until JASPER has
its own sounds, the panel mutes the music, notification and system sounds while the recognizer starts and
stops (only the ones that weren't already muted), then puts them back.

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

## Introduce yourself (easter egg, decided Dec 14)

"Hey Jasper, introduce yourself" (also "who are you", "what does Jasper stand for") plays a full-screen
animated introduction on the device that heard it, if it has a screen, over whatever app is open.

- Engine: action `introduce`, reply "I'm JASPER. Just Another Smart Personal Errand Robot.",
  data `{"show": "intro"}`. Any host with a screen shows the intro when it sees `show: intro`; hosts
  without one just say or show the reply.
- The animation (`android/app/src/main/assets/intro.html`, one file used by the app and the panel):
  the J mark draws itself, J.A.S.P.E.R. drops in letter by letter, then each letter grows into its word,
  one line each: Just, Another, Smart, Personal, Errand, Robot. Then "At your service." About 9 seconds,
  in JASPER's colors. The reply is spoken over it when Speak replies is on. Tap anywhere to close early.
- A spot is kept in the animation for the mascot, once it's designed.
- Pi: Field Station owns the Pi's screen, so it shows the intro there (Field Station chat, later).

## JASPER voice on the Pi (spec, Proposed)

Talk to the Pi hands-free: "Hey Jasper, what's next" and it answers out loud. It's part of JASPER, not
Field Station: a program of its own, `python3 -m jasper voice`, next to the node, running at every login.

### How it works

1. **Listens for "Hey Jasper"** with the Vosk small model already on the Pi
   (`~/models/vosk-model-small-en-us-0.15`), in grammar mode. Same rules as the phone: "hey jasper" or
   "okay jasper", first thing said, both words above the Sensitivity setting, not while JASPER is talking,
   3 seconds between wakes.
2. **Hears the command in the same breath.** On the Pi, JASPER owns the whole sound stream, so
   "Hey Jasper, what's next" works without a pause. The words after "jasper" go to a second, free-speech
   Vosk recognizer. If you do pause, a short beep says it's listening, and it waits up to 5 seconds.
3. **Runs the engine** on the FieldNotes folder, same as the node.
4. **Speaks the reply** with Piper (offline, natural voices). If Piper isn't ready, espeak-ng.
   Nothing heard after a wake: a low beep, nothing saved.

### Setup on the Pi

- One line, once: `cd ~/jasper && python3 -m jasper voice setup`. It checks
  the mic, the Vosk model and the speaker, downloads Piper (from its GitHub releases) and the first voice,
  says "JASPER is ready", and installs the `jasper-voice` login service. It prints what it did and what's
  missing. Nothing else to type.
- Updates: at each start, `jasper-voice` pulls the newest JASPER into `~/jasper` (skipped when offline),
  and restarts itself when its code changes, like the node. So a reboot is the whole update.
- Mic: the first USB mic (skips the keyboard dongle, same as Field Station). Picking the best of the two
  mics is the voice spike, field-station #17, later.
- Speaker: the Pi's default sound output (the USB audio adapter or HDMI).
- **Sharing the mic with Field Station.** Only one program can hold a USB mic at a time. Setup adds a
  shared mic device to the Pi's sound settings and JASPER listens through it. Field Station's VOICE NOTE
  then needs a one-line change to use the same shared device (done in the Field Station chat). Until
  then, VOICE NOTE says "no mic" while JASPER listens; "Hey Jasper, note ..." does the same job.
- "Hey Jasper, stop listening" pauses it for an hour. Rebooting turns it back on.

### Limits to know

- Pi 3B+: the wake listener uses about a third of one CPU core. Piper's voices take about a second to
  start speaking a short reply. Both to be measured on the real Pi.
- Phone and Pi both hear "Hey Jasper" when they're in the same room, and both answer. Later the hub
  decides which one answers.

## Voices (spec, Proposed)

Ten voices to pick from on each device, numbered 1 to 10. Swap by saying **"Hey Jasper, use voice 4"**.
JASPER answers in the new voice: "This is voice 4."

| Command | Say |
|---|---|
| `set_voice` | "use voice 4", "switch to voice 4", "change voice to 4", "voice number 4" |
| `list_voices` | "list voices", "what voices are there", "which voice is this" |
| `stop_listening` | "stop listening" (Pi: pause an hour; phone: same as Pause on the notification) |

- The engine works out the number (1 to 10, digits or words) and the device does the swap. Anything
  else: "Say use voice and a number from 1 to 10."
- Each device remembers its own choice. "Next voice" and "previous voice" step through them, handy for
  trying them all.

**On the Pi (Piper voices):** each one downloads the first time it's picked (about 30 to 60 MB, from the
Piper voice library), then works offline. "Getting voice 4, one moment."

| # | Voice | Sounds like |
|---|---|---|
| 1 | alan | British man (the default) |
| 2 | ryan | American man |
| 3 | lessac | American woman |
| 4 | amy | American woman, brighter |
| 5 | joe | American man, deeper |
| 6 | kristin | American woman, calm |
| 7 | northern_english_male | Northern English man |
| 8 | jenny_dioco | British woman |
| 9 | cori | British woman, clear |
| 10 | danny | American man, fastest on the Pi |

Low-quality versions where Piper has them (faster on a Pi 3B+), medium otherwise.

**On the phone (Android voices):** the first ten English voices installed on the phone that work offline,
in a fixed order. Phone assistant settings list them with a **Try** button next to each. They differ
from the Pi's ten because each device has its own voices.

Later, optional: the same Piper voices on the phone, so voice 4 sounds the same everywhere.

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

See [NODE.md](NODE.md) for the node and API spec that builds this.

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
