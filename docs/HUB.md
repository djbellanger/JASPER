# JASPER as the hub (spec, approved Dec 19; stage 1 built in engine v0.10.0, stage 2 in v0.11.0)

Goal (Dennis): JASPER is the control hub. Each app does its own job and keeps its own data. When an app or
device connects to JASPER, JASPER can use what it can do, and the app can ask JASPER things. Saving a note by
voice means JASPER calls Field Station, and Field Station saves the note. Field Station asking JASPER a
question means calling JASPER and getting the answer back.

This replaces "Pairing and connecting" in [NODE.md](NODE.md). Pairing becomes one part of this plan.

## How it works today (honest)

- The engine is a library that each app carries inside itself. Field Station on the Pi imports `~/jasper`
  and writes note files straight into FieldNotes. The JASPER phone app runs its own copy of the engine and
  writes into FieldNotes through Android's folder access.
- The copies never talk to each other. Syncthing copies the files between the Pi and the phone.
- The node server (`python3 -m jasper serve`, port 5277) exists and works, but nothing uses it yet.
- So JASPER knows how Field Station stores notes and writes them itself. That is the part that changes.

## The three roles

| Role | What it is | Examples |
|---|---|---|
| **Hub** | The one JASPER brain. Always on. Understands what was said, decides who should do it, words the answer | JASPER on the Pi |
| **Connected app** | Does its own job and owns its data. Tells the hub what it can do. Does it when asked | Field Station (notes, loops, schedule), the phone (alarms, calls, flashlight, music) |
| **Surface** | Where you talk to JASPER and see or hear answers | The Pi's mic, screen and speaker; the JASPER phone app and panel |

One app can be more than one role. Field Station on the Pi is a connected app (it owns the notes) and a
surface (its screen shows the answer card).

## What JASPER keeps, and what moves out

**JASPER keeps:**
- Understanding: phrases become an ability plus details. "note buy tape" becomes `notes.create` with
  `{"text": "buy tape"}`. "close loop car" becomes `loops.close` with `{"match": "car"}`.
- Wording the answers, voices, the log, the wake word and listening.
- Its own built-in abilities, which need no app: time, date, math, units, days until, look up, weather,
  voices, help.

**Moves out to the app that owns it:**
- Notes, problems, loops, the schedule and "what's next" belong to Field Station. JASPER stops reading and
  writing FieldNotes itself. It asks Field Station.
- Phone things (alarm, timer, call, text, flashlight, music, open an app, web search) stay done by the
  phone, as now: the hub's answer says what to do and the phone does it.

## Abilities

When an app connects it sends a short list of what it can do. JASPER only offers what someone connected can
actually do.

```json
{"app": "field-station", "device": "pi", "version": "1.4.0",
 "url": "http://127.0.0.1:5278/jasper/v1",
 "abilities": ["notes.create", "problems.create", "loops.list", "loops.close", "schedule.today", "schedule.next"]}
```

First ability names (more get added the same way). JASPER keeps the language side, so the app only gets
plain jobs: JASPER works out which loop you meant and what's next, the app only lists and changes its notes.

| Ability | Details sent | App answers | Owner |
|---|---|---|---|
| `notes.create` | `text`, `time` | `file` | Field Station |
| `problems.create` | `text`, `time` | `file` | Field Station |
| `loops.list` | | `loops`: `file`, `title`, `where`, `date` | Field Station |
| `loops.close` | `file`, `time` | `file` | Field Station |
| `schedule.today` | `day` (`Mon`..`Sun`) | `blocks`: `minutes`, `time`, `what` | Field Station |
| `tasks.list` | | `tasks` (for SPIN) | Field Station |
| `phone.alarm`, `phone.timer`, `phone.call`, `phone.text`, `phone.light`, `phone.music`, `phone.open`, `phone.search` | as today | the phone that asked |

## One request, start to finish

"Hey Jasper, note buy tape", said to the Pi:

1. The hub hears it (it owns the mic) and understands `notes.create {"text": "buy tape"}`.
2. The hub looks up who can do `notes.create`: Field Station on the Pi.
3. The hub calls Field Station: `POST http://127.0.0.1:5278/jasper/v1/do`
   `{"ability": "notes.create", "details": {"text": "buy tape"}, "from": "pi-mic"}`
4. Field Station saves the note its own way and answers `{"ok": true, "data": {"file": "...", "title": "Buy tape"}}`.
5. The hub words it ("Saved: Buy tape."), says it if a voice is on, and sends an event.
6. Field Station's screen shows the answer card from that event.

Typed into Field Station instead: Field Station sends the text to the hub (`POST /v1/handle`), and the same
steps run from 1. Field Station never needs to know how JASPER understands things.

Asked in the JASPER phone app at home: the app sends it to the hub the same way. If it's a phone ability,
the answer comes back with what to do and the phone does it.

## The hub's API

The node API stays, with these additions:

| Endpoint | What it's for |
|---|---|
| `POST /v1/handle` | As now: something was said or typed. Answer includes what happened and which app did it |
| `POST /v1/connect` | An app joins: sends its abilities and where to reach it. Local apps on the Pi need no code; a phone needs a pairing code once (stage 3). The newest app to offer an ability gets it |
| `POST /v1/disconnect` | `{"app": "..."}`: an app leaves |
| `GET /v1/apps` | Who is connected, what each can do, whether each answers |
| `GET /v1/events` | Live stream (server-sent events) for screens: wake, heard, answer, status, reminders |
| `POST /v1/mic` | `{"hold": true}` / `{"hold": false}`: an app asks the hub to let go of the mic (Field Station's VOICE NOTE) |

Each connected app serves one endpoint for the hub: `POST <url>/do` with `{ability, details, from}`, answering
`{ok, data}` or `{ok: false, error}`. Plus `GET <url>/abilities`, so the hub can check after a restart.

## The Pi

- **JASPER runs on its own** as a service that starts at boot: the hub, the mic, the wake word and the
  speaker. Today the listener runs inside Field Station; it moves into the hub.
- **Field Station** starts a small local API on port 5278 (Pi only, not on the network) for its abilities,
  connects to the hub at start, and shows the answer card from the hub's events. Its screen code for the
  card and the intro stays as it is.
- **If the hub is off,** Field Station works as it does without JASPER: buttons work, no voice.
- **If Field Station is off,** the hub says so: "Field Station isn't running, so I can't save notes right
  now." No silent saving somewhere else.

## The phone

- **At home:** the JASPER phone app connects to the hub on the Pi and sends what you say there. Same brain,
  same answers.
- **Away from home:** the Pi can't be reached (nothing is open to the internet). The phone app keeps a
  **backup brain**: its own copy of the engine for built-in and phone abilities. For notes it asks the
  Field Station phone app directly, the Android way (one app asking another, with a one-time "allow JASPER
  to save notes?" prompt). Syncthing carries the note to the Pi later, as now.
- **Later, optional:** Tailscale, so the phone reaches the hub from anywhere and the backup brain is only
  for no signal.

## Connecting (this is what pairing becomes)

- **An app on the Pi:** connects by itself at start. Nothing to do.
- **A phone:** JASPER phone app, sidebar, **Connect to a hub**: pick the Pi from the list (found on the
  home Wi-Fi by name), type the 6-digit code the Pi shows, done. The phone gets a token; every request from
  the network needs one.
- **Note sync** stays Field Station's job with Syncthing. The setup guide covers it right after connecting,
  because both are needed for the full result.
- The Pi setup command, the written guide (`docs/SETUP.md`) and Dennis's test from scratch carry over from
  the pairing spec in NODE.md unchanged, apart from the words "pair" becoming "connect".

## How stage 1 is built

- `python3 -m jasper serve --hub` runs JASPER as the hub. It never opens the notes folder; it remembers
  connected apps in `~/.config/jasper/apps.json`. Without `--hub`, JASPER works exactly as before, so
  Field Station and the phone app keep working untouched until their own stages.
- `jasper/app.py` is the app side, for any Python app (or to copy): give it the abilities, it serves
  `/jasper/v1/do` and `/jasper/v1/abilities` on port 5278 and keeps itself connected, so the hub and the
  app can start in any order. `notes_abilities(folder)` is Field Station's abilities over a FieldNotes
  folder, written with JASPER's own note code, so stage 2 can use it as is.
- `python3 -m jasper notes-app` runs those abilities on their own: the stand-in for Field Station.
- Tests ask the same phrases with and without the hub and check the answers and files are the same.
- Answers say who did the work (`"by": "field-station"` or `"jasper"`), and the hub publishes each answer,
  mic change and app change on `/v1/events`.

## How stage 2 is built

- `serve --hub --listen` runs Hey Jasper inside the hub. The listener sends what it heard through the
  hub's own `/v1/handle` path (as `hub-mic`), so notes it hears are saved by Field Station like any other.
  Wake, heard, status and answer go out on `/v1/events` with `from: hub-mic`.
- `/v1/mic` holds pause the listener. Each reason is its own holder, so Hey Jasper OFF and a voice note
  don't undo each other. The hub forgets holds when it restarts, so apps send them again on every connect.
- The hub talks out loud by default (a home speaker needs a voice); "be quiet" turns it off and stays off.
- Field Station (branch `feature/jasper-hub`): `pi/jasper_hub.py` offers the notes abilities, starts the
  hub as a service when it isn't running (`service install --hub --listen`, or a plain process without
  systemd), shows the hub's Hey Jasper on its screen, and holds the mic for VOICE NOTE and Hey Jasper OFF.
  With JASPER older than 0.11 it keeps the old in-process listener.

## Build order

Each stage works on its own and ships before the next starts.

1. **Hub inside JASPER:** abilities, the app list, `/v1/connect`, `/v1/apps`, `/v1/events`, `/v1/mic`, the
   router, and a test app that fakes Field Station. Built-in abilities move behind the router.
2. **Field Station as a connected app (Pi):** its local API with the note, problem, loop and schedule
   abilities; it connects at start and becomes a screen for the hub. The listener moves into the hub's
   service. On a branch until Dennis OKs it.
3. **Phone connects to the hub:** Connect to a hub, the code, the token, sending requests to the Pi at home,
   the backup brain away.
4. **Field Station phone app answers JASPER** the Android way, for notes away from home.
5. **Setup guide and the test:** `pi/setup.sh`, `docs/SETUP.md`, then Dennis disconnects and follows it
   from scratch.

## Decided (Dec 19)

1. The Pi is the hub; the phone keeps a backup brain for away from home.
2. When Field Station is off, JASPER says so and saves nothing.
3. The phone stays a surface and backup for now, not a hub for other devices.
