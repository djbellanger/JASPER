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

## Network watch on the phone (spec, Proposed Dec 15: first, before the Pi hub)

Dennis: run it from the phone app for now, on until he stops it. The Pi hub version below comes later.

### What the phone can and can't see

- **Every device on the home Wi-Fi:** yes.
- **This phone's own traffic, per app:** yes: which sites each app talks to, and how much data each app uses.
- **Other devices' traffic** (the TV, the speakers): no. A phone can't see that; it needs the router or the
  Pi hub answering the home's lookups (below). Android also hides other devices' network card IDs, so the
  maker comes from what devices announce about themselves, not their card.

### Start and stop

- **Network** screen in the sidebar: a big **Start watching** / **Stop** button. While on, a notification
  says "JASPER is watching your network", with Stop. It keeps running with the app closed, until you stop it
  or the phone restarts.
- Two parts, each with its own switch: **Devices** (on by default) and **This phone's traffic** (off until
  you turn it on, because it needs Android's VPN permission).

### Devices

- Every 2 minutes on Wi-Fi: a quick knock on every address on the home network, plus what devices announce
  (the speakers, TVs and printers that Devices already finds, and UPnP, which many TVs, consoles and routers
  answer with their maker and model), plus the names the router gives them.
- For each device: name, maker and model when it says, address, first seen, last seen, online now. Rename
  one by tapping it ("Living room TV"). Kept on the phone.
- **New device:** a notification "New device on your Wi-Fi: Roku Ultra (192.168.1.44)" and New at the top of
  the list. The first scan learns what's already there without alerting.
- Only on the home Wi-Fi it first ran on; on other networks it pauses ("Not on your home Wi-Fi").

### This phone's traffic

- A local VPN that never leaves the phone: Android routes only the phone's lookups through JASPER, which
  passes them on to the normal DNS and notes which app asked for which site. Nothing else goes through it, so
  speed is unchanged. Android shows a key icon while it's on. It can't run alongside another VPN (Tailscale,
  work VPNs): the switch says so.
- Data used per app (today, this week) from Android's own counters. Android asks once for Usage access.
- Per app: sites it talked to today, busiest first, with the last time, and its data use. Whole phone: busiest
  apps and sites.
- Kept 7 days on the phone, then deleted. **Delete history** clears it now. Nothing is sent anywhere.
- Android's Private DNS set to a specific provider skips the VPN; JASPER says so.

### By voice

"Who's on my network", "anything new on the network", "what's using the most data", "what has Instagram been
talking to". Phone only for now.

### Build order

1. Network screen, Start / Stop, the watching service and notification.
2. Devices: the scan, the list, renaming, new device alerts.
3. This phone's traffic: the lookup VPN, per-app sites, data use.
4. Voice answers.

## Hub mode and network watch (spec, later, after the phone version)

Goal (Dennis): see the traffic on the home network from the JASPER app. The Pi is the hub: it's always on and
on the home network, so it watches, and the phone app shows what it saw.

### What "traffic" can mean here, honestly

- **Which devices are on the network:** yes, all of them.
- **Which sites and services each device talks to, and when:** yes, for almost everything, by having the Pi
  answer the home's name lookups (DNS). Every device asks "where is netflix.com?" before connecting, so the Pi
  sees each device's lookups. Smart TVs, speakers, plugs and cameras show up very clearly.
- **Not seen:** what's inside the traffic (pages, messages, video), and how much data each device uses. That
  would need the router itself or the Pi sitting between every device and the internet, which slows the
  whole house down and breaks easily. Not planned.
- **Gaps:** browsers or phones set to private DNS ("DNS over HTTPS", "Private DNS" on Android) skip the Pi.
  JASPER can show which devices go quiet that way.

### Hub mode

- **JASPER runs on its own on the Pi first** (this is NODE.md step 4). Today Field Station loads JASPER inside
  itself, and Hey Jasper listens inside Field Station. Instead, the JASPER node service runs at boot whether
  Field Station is open or not: it holds the mic, hears Hey Jasper, answers, and does network watch. Field
  Station becomes a client: it asks the node over the API (`127.0.0.1:5277`) and gets a live stream of
  JASPER's events (wake, heard, answer) so it can still draw the border, the answer card and the intro on
  the Pi's screen. VOICE NOTE asks the node to let go of the mic while it records. If the node isn't running,
  Field Station works as it did before JASPER.
- `python3 -m jasper serve --lan` makes the Pi's node answer on the home network, not just on the Pi. The
  node service (`python3 -m jasper service install`) runs it at every boot.
- **Pairing** (NODE.md step 3, needed first): on the Pi say "Hey Jasper, pair a phone" (or tap PAIR on
  SYSTEM). The Pi shows a 6-digit code for 5 minutes. In the JASPER app: Hub, Pair, type the code. The app
  gets a token; every request from the home network needs it. Tokens are listed on both and can be removed.
- The app finds the Pi by itself (it already lists JASPER nodes under Devices) or by address.

### Network watch on the Pi

1. **Device list.** Every 5 minutes the Pi checks who's on the network (its address table, a quick ping of the
   home addresses, and the names devices announce). For each device: a name, the maker (from the network
   card's maker list, downloaded once), its address, first seen, last seen, online now. You can rename
   devices in the app ("Living room TV"). Phones and laptops that use a private random Wi-Fi address show as
   "private address".
2. **New device alerts.** A device never seen before shows at the top as **New** and in "anything new".
3. **Lookups (the traffic view).** A small DNS service on the Pi (`jasper-dns`) passes every lookup on to the
   normal internet DNS (Cloudflare and Google, changeable) and writes down which device asked for which name.
   Per device: the sites it talked to in the last day, busiest first, with the time last seen. A whole-house
   view: busiest devices and sites. Kept 7 days on the Pi, then deleted. Never sent anywhere.
4. **Flags and blocking** (last step): names on public block lists (ads, trackers, malware) are flagged in
   the lists; a switch turns on blocking them for the whole house, like Pi-hole.

### Seeing it

- **Phone, Network screen** (in the sidebar): devices, New at the top, tap one for its sites; the whole
  house view; flagged lookups. Pull down to refresh.
- **Voice, anywhere:** "who's on my network", "anything new on the network", "what's the TV been talking to",
  "what's the busiest device". Answers come from the Pi.
- Pi screen: answers show in JASPER's card. A full Network screen in Field Station can come later.

### Setup (once)

1. On the Pi, Field Station's SYSTEM screen gets **SET UP NETWORK WATCH**: it installs the node service and
   `jasper-dns`. DNS needs the Pi's admin rights once, so it asks for the Pi's password (you type it).
2. In your router's settings (you log in): give the Pi a fixed address (often "DHCP reservation"), then set
   the router's DNS server to the Pi's address. The app shows the Pi's address and step-by-step help, since
   every router names these differently.
3. **Safety net:** if the Pi is off, name lookups fail and the internet seems down for the whole house. So the
   router's second DNS server stays a public one (1.1.1.1). Some lookups then skip the Pi now and then, but
   nothing breaks when the Pi is off. The Pi on Ethernet, not Wi-Fi, is best.

### Privacy

Everyone in the house shows up in the lookups, so they should know it's on. The data stays on the Pi. The app
has **Pause watching** and **Delete history**.

### Build order

1. Hub mode: JASPER as its own service on the Pi with Field Station as a client, the node on the home
   network, pairing with a code, the app connecting to the Pi.
2. Device list and new device alerts, on the Network screen and by voice.
3. `jasper-dns` and the lookups view.
4. Block lists and blocking.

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
