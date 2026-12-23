# Changelog

Engine and node versions are in `jasper/__init__.py`. The phone app's version is `versionName` in
`android/app/build.gradle.kts`. A section called `## Android vX.Y.Z (date)` here makes the next app build a
full release; without one, app builds are test pre-releases.

## Watch: unreleased (v0.1.0)

### Added
- JASPER on the watch, instead of Bixby or Gemini: set the watch's Home key double press to open JASPER, and he starts listening straight away (no "Hey Jasper"). The JASPER app on the phone answers; the answer shows and is spoken on the watch. Timers, alarms and calls happen on the watch
- Updates come from the phone app (menu, Update watch): the watch installs them itself, or asks for one tap
- First install with no computer: in the Field Station phone app, Setup > Watch > **Install JASPER on the watch**, then tap Install on the watch

## Android: unreleased (v0.1.0)

### Added
- Answers JASPER's watch app: what you say to the watch is answered here and sent back
- **Update watch** in the menu, under Update app: checks for a newer JASPER watch app and sends it to the watch
- JASPER's words and voice arrive together on the phone too: in the panel and the chat, a spoken answer shows as the voice starts. The picked voice is loaded ahead, and a long first sentence starts from its first comma, so the voice comes sooner
- JASPER's voices on the phone are the same ten Piper voices as on the Pi, so voice 9 sounds the same everywhere. Each downloads once when first needed (about 65 MB) and then works offline; the phone's usual voice speaks until it's here. A pick on the phone or any Pi is followed by all of them (synced through the notes folder). Voice 0 is still the phone's usual voice
- JASPER phone app, separate from Field Station. Type or tap **Talk to JASPER**; answers show as a chat and are spoken out loud (**Speak replies** ON/OFF)
- Setup on first open: pick the FieldNotes folder, then **Make JASPER your assistant** (asks for the microphone, then opens the setting)
- Phone assistant: long-press power (or swipe up from a bottom corner) opens a JASPER panel over any app. It listens, answers out loud and closes itself. Voice typing in other apps keeps using the phone's usual speech service
- "start timer" sets a timer in the phone's clock app
- **Update app** in the sidebar: finds the newest JASPER build (test builds included), downloads it with a progress bar and opens Android's installer. For quick testing; it goes away once JASPER is finished
- **Hub** tab: this phone's JASPER node, the home hub's address with a **Check hub** button, the apps using JASPER, and what's coming for network watch
- **Devices** tab: **Find devices** lists what's on your home network that announces itself (JASPER nodes, speakers, TVs, printers, smart home gear, computers) with their addresses. A JASPER node found there can be made the hub in one tap
- Builds are signed with JASPER's own key (kept in GitHub secrets), so each new build installs over the last. Update app skips the early preview builds
- Chat-first design: conversation fills the screen, message box at the bottom with mic and send, quick suggestions on a new chat. A sidebar (tap the menu button or swipe from the left edge) holds New chat, Chat, Hub, Devices, Command center (later) and settings
- The app stays clear of the status bar, navigation bar and keyboard. Back closes the sidebar, then returns to chat
- Assistant panel redesigned: a floating rounded card above the gesture bar, with the J mark, what you said, JASPER's answer, and pill buttons (Talk again, Open app, Close). No empty gaps while it listens
- Assistant panel sits a bit higher above the gesture bar. While it listens or talks, the first button is **Stop**: it stops listening without doing anything, or cuts the spoken answer short
- Phone commands: "set an alarm for 6:30", "call Sam", "open Spotify", "flashlight on" or off, and "play", "pause", "next song" or "previous song" for whatever music app played last. Calls open the phone app with the number ready; you tap call. JASPER asks to see your contacts the first time you say "call"
- **Hey Jasper**: say "Hey Jasper" and the panel opens and listens. Turn it on in the sidebar under **Phone assistant**: Off, Always or While charging, with Sensitivity Low, Normal or High. Listens offline, only for "hey Jasper" at the start of what you say, and never keeps audio. A notification shows while it's on, with Pause and Stop. Pauses during calls and while JASPER is talking. The speech model (about 40 MB) downloads once when you first turn it on. A wake with nothing said closes in 4 seconds without speaking, and the screen counts today's wakes so we can tune it
- **Phone assistant** in the sidebar now opens its own screen
- Hey Jasper rebuilt on a keyword spotter made for wake words (sherpa-onnx). It's inside the app (about 5 MB), so there's no 40 MB download, and it catches "hey jasper" far more readily. "Okay Jasper" works too. Sensitivity changes take effect right away
- **Voices**: say "Hey Jasper, use voice 3" (1 to 10) to change JASPER's voice, or "next voice". Up to ten of the phone's offline English voices, mixing American, British, Australian and Indian. Phone assistant has a Voice card: tap a number to hear it. "Be quiet" turns Speak replies off, "talk out loud" turns it on
- The intro now ends with JASPER's mascot: a square A in a collar and tie pops in where the J was, and his tie swings
- Ask the time, the date, the weather, math, conversions and days until a date. "Who is" and "what is" answer from Wikipedia; "search for" opens your browser. The weather uses the phone's rough location (JASPER asks once). An **Online / Offline** button next to Voice on turns the internet answers off
- The Phone assistant screen shows a live mic level while Hey Jasper is on, so you can see it hearing you
- No more beeps when the panel starts and stops listening (they also used to play together after the panel closed). Sound comes back right after
- The app is built for arm64 phones only now, to keep it small
- Phone assistant screen: a Hey Jasper checklist (assistant, microphone, speech model, listening service) with a fix button where one is missing, what it's doing now, and the last "hey jasper" it heard with how sure it was
- Fixed: the message box's bottom row (Voice on/off and the mic button) was squashed flat since the Hey Jasper build
- Portal border: whenever the assistant panel opens (Hey Jasper or long-press power), a glowing cyan border with a spinning amber streak runs around the whole screen. It glows brighter as you talk, spins faster while JASPER thinks, pulses while it speaks, then fades out. It runs along the very edge of the screen, behind the clock and camera, with a small ring around the front camera
- Easter egg: "introduce yourself" (or "who are you") plays a full-screen animated introduction of J.A.S.P.E.R. over whatever app is open, or over the chat. Tap to close

## Engine v0.15.1 (2026-12-23)

### Changed
- The hub's Hey Jasper answers say whether JASPER said them out loud (`spoken`), so a screen can leave out its own answer chime then

## Engine v0.15.0 (2026-12-20)

### Fixed
- On the Pi, JASPER stopped listening at the first short pause, so "set my location to... Salt Lake City, Utah" reached him as just "set my location to". He now listens until you've been quiet for 0.8 s, or 2.5 s when you stop mid-phrase (on "to", "for", "at"...), up to 15 s for a long command
- A misheard first word no longer loses the command: "that my location to Boise" or "semi location to Boise" still sets the location

## Engine v0.14.0 (2026-12-19)

### Changed
- JASPER's words and voice arrive together: when he speaks an answer, it shows on screen as his voice starts (never more than 3 s late). His voice also starts sooner: a long first sentence is spoken from its first comma, and the speaker opens while the sound is being made

## Engine v0.13.0 (2026-12-19)

### Added
- The same voice everywhere: picking a voice ("use voice 9") on a Pi writes it to `FieldNotes/settings/jasper-voice.json`, and every Pi follows a pick written there by another Pi or the phone. Talking out loud stays each device's own

## Engine v0.12.0 (2026-12-19)

### Changed
- JASPER starts talking about when his answer shows on screen. Piper stays running on the Pi with the voice already loaded, and its sound streams to the speaker sentence by sentence while it's being made, instead of loading the voice and making a whole sound file for every answer. The voice loads when JASPER starts, so the first answer is quick too
- The mic is ignored until every bit of JASPER's answer has played, so he never hears himself, however long the answer is
- Every voice on the Pi: once Piper and the first voice are there, the other nine download one at a time in the background (quietly; a failure just waits for the next start). "Switch to voice 9" is then instant and works offline
- JASPER talks out loud on the Pi by default, not only on the hub: Hey Jasper started by Field Station speaks every answer too. "Be quiet" turns it off and is remembered; "talk out loud" turns it back on. A Pi that was told "be quiet" before stays quiet

## Engine v0.11.0 (2026-12-19)

### Added
- The hub can run Hey Jasper itself: `python3 -m jasper serve --hub --listen`. What it hears goes through the hub like any other request, and the wake, what was heard and the answer go out on the event stream for screens
- On the hub, JASPER talks out loud by default, so "introduce yourself" and every answer are spoken. "Be quiet" turns it off and is remembered
- Asking the hub to let go of the mic now pauses Hey Jasper; it takes the mic back when nobody holds it
- `python3 -m jasper service install --hub --listen` installs it as the hub; installing again restarts it with the new settings
- Apps get a call after every connect (`on_connect`), to send things the hub forgets when it restarts

## Engine v0.10.0 (2026-12-19)

### Added
- JASPER can run as the hub: `python3 -m jasper serve --hub`. Apps connect and do the work they own; JASPER
  asks them instead of writing notes itself. Notes, problems, loops, the schedule and SPIN go to whichever
  app connected for them.
- If no app is connected for it, JASPER says so ("Field Station isn't running, so I can't save notes right
  now.") and saves nothing.
- New hub endpoints: connect, disconnect, apps, a live event stream, and asking JASPER to let go of the mic.
- `python3 -m jasper notes-app` offers a notes folder to the hub, for trying it without Field Station.
- Help on the hub follows the device that asked.

## Engine v0.9.0 (2026-12-19)

### Changed
- "Help" lists only what the device you ask can do. On the Pi it leaves out the phone commands (alarm, call, open an app, flashlight, music, search); on the phone it lists everything. Its `data` has the same `commands` list, plus `device`
- Engine takes `device`: `"phone"`, or another name such as `"pi"` for a host without the phone commands. Left out, it's `"phone"` on Android and `"pi"` everywhere else. The phone app passes `"phone"`

## Engine v0.8.0 (2026-12-15)

### Added
- Everyday commands, offline: the time, the date, math ("what's 15 percent of 80"), unit conversions ("how many cups in a liter", "70 fahrenheit in celsius") and days until a date or holiday ("how many days until Christmas")
- Online extras: "who is", "what is", "tell me about" answer with the start of the Wikipedia article; "search for" and "google"; the weather now, today and tomorrow ("will it rain tomorrow"), from Open-Meteo. "Set my location to ..." picks the weather's town, "use celsius" switches units, "stay offline" and "go online" turn the internet answers off and on. Only the question or the place is sent; no account or key
- `jasper.everyday` and `jasper.online`; Engine takes `settings_path`, `online` and `device_location`

## Engine v0.7.0 (2026-12-15)

### Changed
- Anything that isn't a command no longer becomes a note. JASPER says "I don't know that one" and saves nothing, so typos don't pile up as notes. To save a note, start with "note" (action `unknown`, `ok` false)

## Engine v0.6.1 (2026-12-15)

### Added
- JASPER's mascot, a square A in a collar and tie (`jasper.mascot`), appears at the end of the intro on the Pi

## Engine v0.6.0 (2026-12-14)

### Added
- Voices: "use voice 4" (1 to 10), "next voice", "previous voice", "which voice is this", and "be quiet" / "talk out loud". The engine works out which; each device swaps
- `jasper.speaker`: ten Piper voices for Linux hosts like the Pi. Silent until a voice is picked or "talk out loud" is said, then speaks every answer. Downloads Piper and each voice the first time. The listener uses it, so the Pi talks as soon as it has a speaker

## Engine v0.5.0 (2026-12-14)

### Added
- `jasper.listener`: "Hey Jasper" for hosts with a USB mic, like Field Station on the Pi. Same wake word spotter as the phone, then Vosk hears the command and the engine answers. Installs the spotter itself the first time
- `jasper.screen`: draws JASPER on a pygame screen: the glowing border while listening, a card with what was heard and the answer, and the full-screen intro for "introduce yourself"

### Changed
- The wake word model moved to `models/kws/`, shared by the phone and the Pi

## Engine v0.4.1 (2026-12-14)

### Added
- "introduce yourself", "who are you", "what does Jasper stand for": JASPER introduces itself. Hosts with a screen play the intro animation (`show: intro`)

## Engine v0.4.0 (2026-12-14)

### Added
- Phone commands: `set_alarm`, `call`, `open_app`, `flashlight`, `music`. The engine works out the time, name, app, on/off or play/pause; the phone does it. Other hosts answer "That only works on the phone."
- "open my loops" reads your loops

## Engine v0.3.0 (2026-12-14)

### Added
- JASPER node: `python3 -m jasper serve` runs JASPER as its own program with a small API (`/v1/info`, `/v1/handle`, `/v1/state`) on port 5277. Spec in docs/NODE.md
- Python client (`jasper.client.Client`) that returns `None` after 2 seconds if no node answers, so apps carry on without JASPER
- `python3 -m jasper service install|remove|status` runs the node at every login on Linux
- The node restarts itself when its code changes, so a `git pull` is the whole update

## Engine v0.2.0 (2026-12-14)

### Added
- The engine reads and writes notes through a store object (`names`, `read`, `write`), so hosts without a plain folder (the phone) can use it

## Engine v0.1.0 (2026-12-14)

### Added
- Engine core: text in, one action and a short reply out. Commands: what's next, read my loops, new problem, quick note, close loop, spin, start timer, help. Anything else is saved as a quick note
