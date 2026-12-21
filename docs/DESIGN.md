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
- After a wake, if what it hears next isn't a command, JASPER says he doesn't know it. Nothing is saved.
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
- The mascot (decided Dec 15): the A of JASPER as a square A with smooth, continuous corners, wearing a
  white collar and an amber tie, no face. Near the end of the intro the J mark shrinks away and he pops in
  its place with a little bounce, then his tie swings. Drawn once in `jasper/mascot.py`; the phone's
  `intro.html` carries a copy of its SVG (a test checks they match) and the Pi draws the same shapes.
- Pi: Field Station shows it full screen (`jasper/screen.py`, see JASPER on the Pi).

## JASPER on the watch (decided Dec 21)

JASPER instead of Bixby or Gemini on the watch (a Galaxy Watch4 Classic), with no "Hey Jasper" listening all
day: a watch button opens him. On a Galaxy Watch the Home key's **double press** can open any app
(Settings, Advanced features, Customize keys); press and hold only offers Bixby, Gemini or the power menu.

- **The watch app** (`android/wear`, app id `com.djbellanger.jasper`, the same id and signing key as the phone
  app, or the two can't talk). Opening it starts listening at once with the watch's own speech typing. Pressing
  the button again asks a new question; tapping the circle does too.
- **The phone answers.** The watch sends what it heard to the phone (`/jasper/ask`, `{id, text}`); the JASPER
  app's engine answers (`WatchService`) and sends it back (`/jasper/answer`, `{id, answer, open}`). If the
  phone can't be reached or doesn't answer in 30 s, the watch says so.
- **Shown and said on the watch**, with the watch's own voice, the words appearing as the voice starts (at most
  3 s late). "Be quiet" / Speak replies on the phone quiets the watch too.
- **Timers, alarms and calls happen on the watch:** the phone runs its usual actions but starts nothing itself;
  a timer, alarm or call it would have started is passed over (`open`) and the watch starts it. Opening phone
  apps from the watch isn't possible: JASPER says so. Web searches give the engine's short answer.
- **Updates from the phone:** the phone app's menu has **Update watch** under Update app. Watch builds are their
  own releases (`watch-v*`); the phone downloads one and streams it to the watch, which installs it itself or
  asks for one tap (the same way as Field Station's watch app). The first install goes through the Field Station phone app: Setup > Watch > **Install JASPER on the watch** sends the newest `watch-v*` build to the Field Station watch app, which checks the JASPER signing key and asks for one tap. No computer needed.
- Later: JASPER's own Piper voice on the watch (the phone would make the sound and stream it over).

## JASPER on the Pi (decided Dec 14)

Hands-free on the Pi: "Hey Jasper, what's next" and the answer shows on the Pi's screen. The Pi has no
speaker, so nothing is spoken there. Field Station hosts it: it owns the Pi's screen and mic, so JASPER
runs inside it instead of as a program of its own.

### Parts (in this repo, used by any host with pygame)

- `jasper/listener.py`, `Listener`: holds the mic (the first USB mic through `arecord`, skipping the
  keyboard dongle, same as Field Station) and waits for "Hey Jasper" with the same keyword spotter as the
  phone (`models/kws/`, sherpa-onnx). After a wake it hears the command with the Vosk small model already
  on the Pi (`~/models/vosk-model-small-en-us-0.15`), runs the engine on the FieldNotes folder and reports
  events: `status`, `wake`, `heard` (words so far), `answer` (heard, reply, action, data) and `nothing`.
  "Hey Jasper, what's next" works in one breath: the last half second before the wake goes in too.
  Up to 15 seconds for a command. A short pause doesn't end it: it's done 0.8 s after the last word, or 2.5 s
  when it stops mid-phrase ("set my location to..."), and gives up after 4 quiet seconds with nothing said.
- First start: if sherpa-onnx isn't installed it installs it for this user in the background (about
  30 MB) and uses Vosk to hear "Hey Jasper" until the next start. Vosk is looser, so the next start is
  better.
- `jasper/screen.py`, `Overlay`: draws JASPER on top of the host's screen.
  - The glowing border, as on the phone: cyan with an amber streak that spins. Slow while listening,
    pulsing while the answer is up, fades out after.
  - A card along the bottom: the J mark, "LISTENING...", the words heard so far, then the reply in large
    text. It stays 6 seconds plus a bit for long replies. Tap to close.
  - The intro for "introduce yourself", drawn with pygame to match `intro.html`, full screen, about
    9 seconds. Tap to close.

### In Field Station (field-station #37)

- On by default whenever the JASPER add-on is there. SETTINGS has "Hey Jasper: On/Off".
- VOICE NOTE pauses the listener while it records (one program holds the mic at a time), then hands it back.
- SYSTEM shows the listener's status ("Say Hey Jasper", "No mic found", ...).
- If anything in JASPER fails, Field Station carries on without it.
- Updates: UPDATE already pulls `~/jasper`.

### Limits to know

- Pi 3B+: the keyword spotter uses part of one CPU core. To be measured on the real Pi.
- Phone and Pi both hear "Hey Jasper" in the same room, and both answer. Later the hub decides.
- Answers that need the phone (calls, alarms, the flashlight) say "That only works on the phone."

## Voices (decided Dec 14)

Up to ten voices on each device, numbered 1 to 10. Swap by saying **"Hey Jasper, use voice 4"**. JASPER
answers in the new voice: "This is voice 4, British." Built into JASPER itself, so any device that can talk
gets it, and a device that can't talk yet (the Pi with no speaker) keeps the choice for when it can.

| Command | Say |
|---|---|
| `set_voice` | "use voice 4", "switch to voice 4", "change voice to 4", "voice number 4", "next voice", "previous voice" |
| `list_voices` | "which voice is this", "list voices", "how many voices" |
| `speak_replies` | "talk out loud", "speak answers" / "be quiet", "stop talking", "quiet mode" |

- The engine works out the number (digits or words, and "for"/"to" heard for 4/2) or next/previous, with
  data `{"voice": n}` or `{"step": "next"}`. The device does the swap and writes the reply. Outside 1 to 10:
  "Pick a voice from 1 to 10."
- **The same voice everywhere (Dec 19):** every device has the same ten Piper voices (table below), and the
  pick syncs through the notes folder: `FieldNotes/settings/jasper-voice.json`, `{"voice": 9, "name": "cori",
  "set": "2026-12-19T22:10:00"}`. Picking a voice on any Pi or phone writes it; every other device follows the
  next time it speaks (the phone checks when the panel opens or the app comes up). The newest pick wins.
  Talking out loud ("be quiet", Speak replies) stays each device's own, and so does the phone's voice 0.
  Picking a voice also turns talking on, on that device.

**On the phone (Piper voices through sherpa-onnx, `Piper.java` and `Voices.java`):** the same ten voices,
run offline by sherpa-onnx (already in the app for "Hey Jasper"; v1.13.8, as 2.0 no longer turns text into
Piper's sounds by itself). Each voice downloads the first time it's needed, from sherpa-onnx's GitHub release
of the Piper voices (about 65 MB; the 19 MB `espeak-ng-data` that every voice uses is kept once), into the
app's own files. Until it's there the phone's usual voice speaks, and the Voice card shows the download.
Speech streams to the speaker sentence by sentence. 0 is the phone's usual voice. Phone assistant has a Voice
card with a button per voice: tap to hear it.

**On the Pi (Piper voices, `jasper/speaker.py`):** used by the listener, so Field Station needs nothing new.
Talks out loud by default (every Pi has sound now, speaker or not); "be quiet" turns it off and is remembered,
"talk out loud" turns it back on. Every answer is spoken through the Pi's sound output with `aplay`, and the mic is ignored while it talks. Piper (from its
GitHub release, for the Pi's chip) and each voice (from the Piper voice library, about 63 MB, so all ten take
about 600 MB) download the
first time they're needed, then work offline; once the first voice is there, the rest download in the
background, so switching voices is instant later. Piper stays running with the current voice loaded and streams
its sound to `aplay` as each sentence is ready (a long first sentence is spoken from its first comma, so sound
starts sooner). The answer's words and the voice arrive together: when JASPER speaks, the answer is sent to the
screen as his first sound plays (at most 3 s late, e.g. while a voice downloads). The phone does the same in
the panel and the chat. No internet or no Piper: espeak-ng if it's installed, else
silent. Choice saved in `~/.config/jasper/voice.json`, and followed from the shared file above.

| # | Voice | Sounds like |
|---|---|---|
| 1 | alan (low) | British man (the default) |
| 2 | ryan (low) | American man |
| 3 | lessac (low) | American woman |
| 4 | amy (low) | American woman, brighter |
| 5 | joe (medium) | American man, deeper |
| 6 | kristin (medium) | American woman, calm |
| 7 | northern_english_male (medium) | Northern English man |
| 8 | jenny_dioco (medium) | British woman |
| 9 | cori (medium) | British woman, clear |
| 10 | danny (low) | American man, quick |


## Everyday commands (decided Dec 15, built in engine v0.8.0)

The basics people expect from a smart assistant. Built into the engine, so the phone, the Pi and any
later device get them at once. The ones marked offline work with no internet (rule 4). The online ones
are extras: with no internet they say so and nothing else breaks.

### Offline

| Command | Say | Answer |
|---|---|---|
| `time` | "what time is it", "what's the time", "time" | "It's 3:42 PM." |
| `date` | "what's the date", "what day is it", "what's today's date" | "It's Tuesday, December 15." |
| `calculate` | "what's 12 times 8", "15 percent of 80", "100 divided by 7", "square root of 81" | "12 times 8 is 96." |
| `convert` | "convert 5 miles to kilometers", "how many cups in a liter", "70 fahrenheit in celsius" | "5 miles is 8.05 kilometers." |
| `days_until` | "how many days until Christmas", "days until Friday", "how long until March 3" | "10 days until Christmas." |

- Math is read word by word (plus, minus, times, divided by, over, percent of, squared, square root of),
  never run as code. Answers round to 2 decimal places.
- Units: length, weight, volume (cooking too), temperature, speed. Anything else: "I don't know that unit."
- Holidays it knows by name: New Year's, Valentine's, Halloween, Thanksgiving, Christmas, the Fourth of July.

### Online

| Command | Say | Answer |
|---|---|---|
| `look_up` | "who is ...", "what is ...", "tell me about ...", "look up ..." | the first two sentences of the Wikipedia article, and "From Wikipedia." |
| `weather` | "what's the weather", "will it rain today", "weather tomorrow", "is it cold outside" | "Right now it's 41 and cloudy. Today: high 47, low 33, 60% chance of rain." |
| `set_location` | "set my location to Columbus, Ohio" | "Weather is for Columbus, Ohio now." |
| `web_search` | "search for ...", "google ..." | Phone: opens the search in the browser. Pi: same as look_up. |

- **Where answers come from:** Wikipedia's page summaries and Open-Meteo's weather. Both are free and
  need no account or key. Only the words of the question (or the weather location) are sent; nothing
  else about you. Everything is still logged only on the device.
- "What is" questions that are really math ("what is 12 times 8") or already commands ("what is next")
  stay offline.
- **Weather location:** said once per device with "set my location to ...", kept in that device's own
  settings file, not in this repo. The phone uses its own location instead (asks once, approximate
  location only) until a location is set. Until then the Pi asks for one.
- Fahrenheit and miles per hour by default. "Use celsius" switches.
- **Off switch:** "stay offline" / "go online" (and a switch on the phone's settings screen). Offline,
  these say "I'm offline right now."
- Answers show on screen and are spoken when talking is on, like every other reply. Up to 4 seconds to
  answer; slower than that: "Couldn't reach the internet."

### How it's built

- `jasper/everyday.py`: math, units and dates (offline). `jasper/online.py`: Wikipedia and Open-Meteo, with a
  4 second limit per request. The engine takes `settings_path` (this device's settings: `location`,
  `units`, `offline`), `online` (tests pass a fake) and `device_location` (the phone's rough location).
- "What is", "what's", "how many" and "how much" go through `calculate` first: math and units are answered
  offline, anything else is looked up. A sum or conversion said on its own ("12 x 8") works too.
- Phone: `Brain` passes the last known approximate location (never turns on GPS). The message bar has an
  Online / Offline button. "Search for" opens the browser's search.

## Themes (spec, shelved Dec 15: not now)

JASPER gets his own themes, picked in JASPER and separate from Field Station's (changing one doesn't change
the other). The default stays JASPER's own look.

- **The list:** JASPER (the default, cyan and amber) plus Field Station's looks to start: Wasteland,
  Cyberpsychosis, Medic, Amber Terminal, Bunker, Arctic, Tactical, Blueprint, Hazard and Night Shift. Each in
  Dark or Light. More JASPER-only themes can be added to the list later.
- **Phone:** a **Theme** card in the sidebar's settings with a swatch per theme and Dark / Light, like Field
  Station's Style tab. The change shows right away.
- **By voice, on any device:** "use the cyber theme", "switch to light mode", "dark mode".
- **Pi:** the JASPER answer card and the intro use JASPER's theme. Field Station's screens keep their own.
- What changes: the chat, sidebar and cards, the assistant panel's card, the intro's colors, the Pi's answer
  card. Themes with scanlines get faint scanlines.
- **Stays JASPER's on every theme:** the glowing border (cyan with the amber streak) and the mascot.
- Each theme has seven colors (background, panel, text, mid, lines, warning, alert). Body text is the text
  color lightened (dark) or darkened (light) so long answers stay easy to read. The palettes live in one
  file, `jasper/themes.py`, so the phone and the Pi always agree. The choice is saved per device.

## Personal settings (decided Dec 14)

- Runtime settings (personality, nudge rules) live in `FieldNotes/settings/jasper/`, synced by Syncthing like the other Field Station settings. Editable from the phone.
- The private notes about Dennis live in a separate private repo and are for planning, not for the running engine.
- This repo defines the file formats and ships safe defaults.

## Phases

**Phase 1: commands (offline)**. Engine core done: `jasper/engine.py`, allow-list in `COMMANDS`. Left: hook into the Field Station (field-station #37) and hold-to-talk.
- Hold-to-talk now, wake word later
- Vosk grammar mode with a fixed command list: "new problem", "quick note", "close loop", "what's next", "read my loops", "spin", "start timer"
- Anything that isn't a command gets "I don't know that one", and nothing is saved (changed Dec 15: typos were turning into notes). To save a note, start with "note"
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
