# JASPER nodes and the JASPER API (spec, Dec 14)

JASPER is its own program, not a library inside each app. Every device runs a **JASPER node**. Apps and
devices talk to a node through one small API. When JASPER gets new skills, only the nodes update. The apps
don't change.

## Words

| Word | Meaning | Examples |
|---|---|---|
| **Node** | A running JASPER. Holds the engine, answers requests, knows the other nodes | JASPER service on the Pi, the JASPER phone app, JASPER on a computer |
| **Hub** | The node that's always on. Other nodes sync with it and it decides which device acts. Any node can be the hub; the first one is the Pi | Pi, later a home computer |
| **Client app** | An app that uses JASPER but doesn't contain it | Field Station (Pi and phone), future projects |
| **Device endpoint** | Something JASPER can ask to do things. It says what it can do | Lights, the computer, the phone's alarm and notifications |

```
   Field Station (Pi)      Field Station (phone)      other apps
          |                        |                      |
   JASPER node (Pi)  <----->  JASPER node (phone)  <----->  JASPER node (computer)
          \                        |                      /
           \------- hub ----------/            lights, speakers, ...
```

Apps only ever talk to the node on their own device. Nodes talk to each other. Devices can also talk
directly when that's simpler (Field Station Pi and phone already share files through Syncthing).

## Rules

1. **One API everywhere.** The same requests and answers on the Pi, the phone and a computer.
2. **Stable.** The API has a version in the path (`/v1/...`). Within v1, things are only added, never renamed
   or removed. Clients ignore fields they don't know. A breaking change would be `/v2`, with `/v1` kept.
3. **Apps never need JASPER.** If no node answers within 2 seconds, the app works on its own and hides or
   greys out its JASPER parts ("JASPER isn't running").
4. **Nodes work alone.** If the hub can't be reached, a node answers from its own copy of the notes. When the
   hub comes back, they catch up.
5. **Private by default.** A node only listens on its own device until you choose otherwise. Anything coming
   from another device needs a pairing token. Nothing goes to the internet.

## Transport

- HTTP with JSON. Plain, works from Python, Java, JavaScript and a terminal (`curl`).
- Port **5277** (J-A-S-P on a phone keypad).
- Text is UTF-8. Times are local time, `"YYYY-MM-DD HH:MM"`, like the notes.

## Endpoints

### Built in this step

`GET /v1/info`: who this node is. Never needs a token.
```json
{"name": "jasper", "version": "0.3.0", "api": 1,
 "node": {"id": "6f1c...", "name": "fieldstation", "role": "node"},
 "skills": ["what_next", "read_loops", "new_problem", "quick_note", "close_loop", "spin", "start_timer", "help"]}
```

`POST /v1/handle`: the main one. Something was said or typed; what should happen?
```json
request:  {"text": "close loop car", "app": "field-station", "device": "pi", "confidence": 0.92}
answer:   {"action": "close_loop", "reply": "Closed: Car low beams. Nice.", "ok": true,
           "data": {"file": "2026-12-12_0900_car.md"}, "heard": "close loop car", "node": "6f1c..."}
```
`app`, `device` and `confidence` are optional. They go in JASPER's log, so it can learn where it's used.

`GET /v1/state`: what JASPER knows right now, for screens that show it without asking.
```json
{"now": "2026-12-14 07:55", "today": {"now": {"time": "07:00", "what": "Wake up"},
 "next": {"time": "08:00", "what": "Work", "in_minutes": 5}},
 "loops": [{"file": "...", "title": "Car low beams", "where": "driveway", "date": "2026-12-12"}]}
```

Errors are plain JSON with an HTTP status: `{"error": "text is missing"}` (400), `{"error": "not paired"}`
(401), `{"error": "no such endpoint"}` (404).

### Later steps (planned, same style)

| Endpoint | What it's for | Step |
|---|---|---|
| `POST /v1/pair` | A new app or device asks to join. The node shows a 6-digit code; you confirm it once; the app gets a token | 3 |
| `GET /v1/events` | A live stream (server-sent events) of things apps may want to show: reminders, nudges, "loop closed on the phone" | 4 |
| `GET /v1/nodes` | The other JASPER nodes this one knows about, and which one is the hub | 5 |
| `GET /v1/devices`, `POST /v1/devices/{id}/do` | The capability list, and asking a device to do one of its things | 6 |

## Security

- **Pi and computer:** by default the node listens only on `127.0.0.1`, so only apps on the same device can
  reach it, and those need no token.
- **Phone:** every app on a phone shares `127.0.0.1`, so the JASPER phone app asks for a token from every app,
  even local ones. Field Station pairs once (step 3).
- **Other devices:** a node listens on the home network or Tailscale only when started with `--lan`, and then
  every request except `/v1/info` needs a pairing token.
- Tokens are stored in the node's config folder, one per app or device, and can be removed one at a time.

## Discovery

- Step 5: nodes announce themselves on the home network (mDNS, `_jasper._tcp`), the same way printers and
  speakers show up. Over Tailscale, nodes use their Tailscale names.
- Until then a node's address can be typed in by hand.

## Where things live

- **Engine, node and API:** this repo. `python3 -m jasper serve` runs a node.
- **Node config:** `~/.config/jasper/` (`node.json`: this node's id and name; later `tokens.json`).
- **Log:** `~/.local/share/jasper/log.jsonl`, as before.
- **JASPER phone app:** this repo, in `android/` (step 3). It runs the engine, the assistant panel and the
  wake word, and serves the same API on the phone.
- **Field Station:** stops carrying JASPER. It asks the node on its own device and keeps working without one.

## The JASPER app is the hub console

The JASPER phone app is where you run the whole setup, not only chat:

- **Chat:** type or talk to JASPER directly. Notes, problems and closed loops land in FieldNotes like any other.
- **Hub:** this phone's node, the home hub's address and whether it answers, the apps and devices using
  JASPER, each with an on/off switch (once pairing exists).
- **Devices:** finds devices on the home network that announce themselves (mDNS: JASPER nodes, speakers,
  TVs, printers, smart home gear, computers). A JASPER node found here can be made the hub in one tap.
- **Network watch (planned, needs the hub):** see below.

Other apps don't get JASPER screens of their own. They reach JASPER by voice (long-press power, later the wake
word), and answers show in JASPER's floating panel at the bottom of the screen, which disappears by itself.

## Network watch (planned)

JASPER becomes the home network's assistant. A phone can't see other devices' traffic, so this runs on the
hub (the Pi), and the JASPER app shows it:

- **New device alerts:** the hub keeps a list of every device it has seen (by its network address and maker)
  and tells you when an unknown one joins.
- **What talks to what:** the hub answers the home network's name lookups (DNS, like Pi-hole), so it sees
  which sites each device contacts. Lookups of known bad sites (public block lists) are flagged and can be
  blocked.
- **Plain answers:** "Jasper, anything new on the network?" reads out new devices and anything flagged.
- **Limits:** full traffic inspection would need the router itself or a managed switch. DNS and device
  lists catch most suspicious activity without that, and nothing leaves the house.

## Build order

1. This spec.
2. **Node server** (`python3 -m jasper serve`) with info, handle and state; a small Python client with the
   2-second fallback; a service so the Pi runs it at boot (`python3 -m jasper service install`).
3. **JASPER phone app** in `android/`: the engine, the assistant panel (moved from Field Station), the API on
   the phone, pairing.
4. **Field Station as a client:** the Pi app and the phone app call the node instead of carrying JASPER.
   Events stream.
5. **Nodes find and link to each other**, and choose a hub.
6. **Device endpoints:** lights, the computer, the phone's own alarms and notifications.
7. **Network watch** on the hub: device list, new device alerts, DNS lookups with block lists, shown in the
   JASPER app and answered by voice.
