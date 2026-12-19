"""JASPER's voice on a Linux host such as the Pi: ten Piper voices, picked by number ("Hey Jasper, use voice 4").
Each device remembers its own pick and whether it talks at all. Picking a voice turns talking on; "be quiet"
turns it off. Piper and each voice download the first time they're needed, then work offline. If Piper can't
run, espeak-ng is used when it's installed. With no speaker plugged in, nothing is heard and nothing breaks.
Spec: docs/DESIGN.md, "Voices".

    sp = Speaker(on_status=print)
    reply = sp.handle(result)    # a jasper Result: swaps the voice if asked, rewrites the reply, speaks it
    sp.talking                   # True while it's speaking (the listener ignores the mic then)

Quick to answer: Piper keeps running with the voice loaded, and its sound streams to the speaker sentence by
sentence while it's being made, so JASPER starts talking about when his answer shows on screen. busy() covers
every bit of sound sent to the speaker, so the mic is ignored until he's done.

The same voice everywhere: the voice number is also kept in the notes folder,
FieldNotes/settings/jasper-voice.json, which syncs like the notes do. Pick voice 9 on one device and every Pi and
the phone use voice 9 (the same ten Piper voices on each). Whether a device talks out loud stays its own.

Every voice on hand: once Piper and the first voice are here, the other voices download one at a time in the
background, so "switch to voice 9" later is instant and works offline.
"""
import json
import os
import platform
import queue
import shutil
import subprocess
import tarfile
import tempfile
import threading
import time
import urllib.request

# number: (name, language, quality, what it sounds like). Low quality where Piper has it: faster on a Pi.
VOICES = {
    1: ("alan", "en_GB", "low", "British man"),
    2: ("ryan", "en_US", "low", "American man"),
    3: ("lessac", "en_US", "low", "American woman"),
    4: ("amy", "en_US", "low", "American woman, brighter"),
    5: ("joe", "en_US", "medium", "American man, deeper"),
    6: ("kristin", "en_US", "medium", "American woman, calm"),
    7: ("northern_english_male", "en_GB", "medium", "Northern English man"),
    8: ("jenny_dioco", "en_GB", "medium", "British woman"),
    9: ("cori", "en_GB", "medium", "British woman, clear"),
    10: ("danny", "en_US", "low", "American man, quick"),
}
PIPER_URL = "https://github.com/rhasspy/piper/releases/download/2023.11.14-2/piper_linux_{arch}.tar.gz"
VOICE_URL = "https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/en/{lang}/{name}/{q}/{lang}-{name}-{q}.onnx"
DATA = os.path.expanduser("~/.local/share/jasper")
SETTINGS = os.path.expanduser("~/.config/jasper/voice.json")
SHARED = os.path.expanduser("~/FieldNotes/settings/jasper-voice.json")   # the voice pick every device follows
AFTER_TALK = 0.6     # seconds the mic stays ignored after speaking, so JASPER doesn't hear himself
GAP = 0.6            # silence from Piper that means the answer is finished (sentences inside it come faster)
FIRST_WORDS = 6      # a first sentence longer than this is spoken from its first comma on, so sound starts sooner


def _pieces(text):
    """The lines to hand Piper. Piper makes a whole line's first sentence before any sound comes out, so a long
    first sentence is cut at its first comma: "Your next block is Gym, at 6, then dinner." -> "Your next block is
    Gym," + "at 6, then dinner." The comma's pause is there either way."""
    text = " ".join(text.split())
    end = len(text)
    for mark in (". ", "? ", "! "):
        i = text.find(mark)
        if i >= 0:
            end = min(end, i)
    comma = text.find(", ", 0, end)
    if comma > 0 and len(text[:end].split()) > FIRST_WORDS and len(text[:comma].split()) >= 2:
        return [text[:comma + 1], text[comma + 2:]]
    return [text]


class _Voice:
    """One Piper that stays running with its voice loaded. say() hands it a line of text; its sound streams
    to aplay as each sentence is ready. end is when the last sound sent will have finished playing."""

    def __init__(self, piper, model, rate, aplay="aplay"):
        self.model, self.rate, self.aplay = model, rate, aplay
        self.end = self.last = 0.0
        self.player = None
        self._lock = threading.Lock()
        self.proc = subprocess.Popen([piper, "--model", model, "--output-raw"], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        threading.Thread(target=self._pump, name="jasper-voice", daemon=True).start()

    def alive(self):
        return self.proc.poll() is None

    def _pump(self):
        out = self.proc.stdout
        read = getattr(out, "read1", out.read)
        while True:
            data = read(4096)
            if not data:
                return
            try:
                player = self._open_player()
                player.stdin.write(data)       # blocks while the speaker catches up, so timing stays real
                player.stdin.flush()
            except (OSError, ValueError):
                pass
            now = time.time()
            self.end = max(now, self.end) + len(data) / (2 * self.rate)
            self.last = now

    def _open_player(self):
        with self._lock:
            if self.player is None or self.player.poll() is not None:
                self.player = subprocess.Popen([self.aplay, "-q", "-r", str(self.rate), "-f", "S16_LE", "-t",
                                                "raw", "-c", "1"], stdin=subprocess.PIPE,
                                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return self.player

    def say(self, text, first_wait=30, on_start=None):
        """Speak one answer; returns when its sound has played. False if Piper gave no sound at all.
        on_start() runs as the first sound goes to the speaker."""
        start = time.time()
        self.proc.stdin.write("".join(p + "\n" for p in _pieces(text)).encode())
        self.proc.stdin.flush()
        try:
            self._open_player()              # the player starts up while Piper makes the first sound
        except OSError:
            pass
        got = False
        while True:
            time.sleep(0.01)
            now = time.time()
            if not got and self.last >= start:
                got = True
                if on_start:
                    on_start()
            if got and now >= self.end and now - self.last > GAP:
                break
            if not got and (now - start > first_wait or not self.alive()):
                return False
        with self._lock:                      # let this answer's player finish; the next answer opens its own
            player, self.player = self.player, None
        if player:
            try:
                player.stdin.close()
                player.wait(timeout=3)
            except Exception:
                player.kill()
        return True

    def close(self):
        for p in (self.proc, self.player):
            try:
                if p:
                    p.kill()
            except Exception:
                pass


class Speaker:
    def __init__(self, on_status=None, data_dir=DATA, settings=SETTINGS, run=None, fetch=None, speak_default=False,
                 stream=None, aplay="aplay", all_voices=None, shared="auto"):
        """run(cmd, stdin_text) -> returncode and fetch(url, path) are for tests. speak_default: talk until told
        "be quiet" (the hub, a home speaker); otherwise silent until a voice is picked or "talk out loud".
        stream: keep Piper running and stream its sound. all_voices: download every voice in the background.
        Both default to yes, unless run is a test's fake. shared: the synced voice file every device follows
        (FieldNotes/settings/jasper-voice.json; None for none); "auto" is that file, unless run is a test's fake."""
        self.on_status = on_status or (lambda text: None)
        self.data_dir = data_dir
        self.settings_path = settings
        self.shared_path = (SHARED if run is None else None) if shared == "auto" else shared
        self._shared_seen = None        # (mtime, size) of the shared file when last read
        self._run = run or _run
        self._fetch = fetch or _fetch
        self.stream = (run is None) if stream is None else stream
        self.all_voices = (run is None) if all_voices is None else all_voices
        self._aplay = aplay
        self._v = None                  # the running Piper (_Voice), when streaming
        self._dl_lock = threading.Lock()
        self._getting_all = False
        self.voice, self.speak = 1, bool(speak_default)
        self.talking = False
        self._quiet_until = 0.0
        self._q = queue.Queue()
        self._load()
        threading.Thread(target=self._worker, name="jasper-speaker", daemon=True).start()
        if self.speak and self.stream and self._q.empty():
            self._q.put((None, self.voice, None))   # load the voice now, so the first answer is quick too
        self._get_all_voices()

    # ----- settings
    def _load(self):
        try:
            with open(self.settings_path) as f:
                s = json.load(f)
            self.voice = s.get("voice", 1) if s.get("voice") in VOICES else 1
            self.speak = bool(s.get("speak", self.speak))
        except (OSError, ValueError):
            pass
        self._sync()

    def _sync(self):
        """Follow the shared voice pick when it changed (another device picked a voice). True if it did."""
        if not self.shared_path:
            return False
        try:
            st = os.stat(self.shared_path)
            seen = (st.st_mtime, st.st_size)
            if seen == self._shared_seen:
                return False
            self._shared_seen = seen
            with open(self.shared_path) as f:
                n = json.load(f).get("voice")
        except (OSError, ValueError, AttributeError):
            return False
        if n in VOICES and n != self.voice:
            self.voice = n
            self._save()
            if self.speak and self.stream:
                self._q.put((None, n, None))        # load it now, so the next answer is quick
            return True
        return False

    def _share(self):
        """Write this device's pick to the shared file, for every other device."""
        if not self.shared_path:
            return
        try:
            os.makedirs(os.path.dirname(self.shared_path), exist_ok=True)
            tmp = self.shared_path + ".tmp"
            with open(tmp, "w") as f:
                json.dump({"voice": self.voice, "name": VOICES[self.voice][0],
                           "set": time.strftime("%Y-%m-%dT%H:%M:%S")}, f)
            os.replace(tmp, self.shared_path)
            st = os.stat(self.shared_path)
            self._shared_seen = (st.st_mtime, st.st_size)
        except OSError:
            pass

    def _save(self):
        try:
            os.makedirs(os.path.dirname(self.settings_path), exist_ok=True)
            with open(self.settings_path, "w") as f:
                json.dump({"voice": self.voice, "speak": self.speak}, f)
        except OSError:
            pass

    def busy(self) -> bool:
        """Speaking, or just finished: until every bit of sound sent to the speaker has played."""
        now = time.time()
        end = self._v.end if self._v else 0.0
        return self.talking or now < self._quiet_until or now < end + AFTER_TALK

    # ----- answers
    def handle(self, r, on_start=None) -> str:
        """Do the voice side of a Result and return the reply to show (and speak, when talking is on).
        on_start() runs once, as JASPER's voice starts, or right away when he won't speak: show the reply then,
        so the words and the voice arrive together."""
        reply = r.reply
        d = r.data or {}
        self._sync()
        if r.action == "set_voice" and r.ok:
            n = d.get("voice")
            step = d.get("step")
            if step:
                n = (self.voice % len(VOICES)) + 1 if step == "next" else (self.voice - 2) % len(VOICES) + 1
            if n in VOICES:
                self.voice, self.speak = n, True
                self._save()
                self._share()
                reply = f"This is voice {n}, {VOICES[n][3]}."
        elif r.action == "list_voices":
            reply = f"There are {len(VOICES)} voices. This is voice {self.voice}, {VOICES[self.voice][3]}."
            if not self.speak:
                reply += " I'm not talking out loud right now. Say talk out loud."
        elif r.action == "speak_replies":
            self.speak = bool(d.get("speak"))
            self._save()
        if self.speak and reply:
            self.say(reply, on_start)
        elif on_start:
            on_start()
        return reply

    def say(self, text, on_start=None):
        self._sync()
        self._q.put((text, self.voice, on_start))

    # ----- speaking, one thing at a time
    def _worker(self):
        while True:
            text, n, on_start = self._q.get()
            started = []

            def start():
                if not started:
                    started.append(1)
                    if on_start:
                        try:
                            on_start()
                        except Exception:
                            pass
            if text is None:                    # warm up: start Piper if it and the voice are already here
                try:
                    self._warm(n)
                except Exception:
                    pass
                continue
            try:
                self._speak(text, n, start)
            except Exception as e:      # never take the host down
                self.on_status(f"Couldn't speak: {e.__class__.__name__}")
            finally:
                start()                         # no sound at all: show the words anyway
                self.talking = False
                self._quiet_until = time.time() + AFTER_TALK

    def _speak(self, text, n, start=lambda: None):
        piper, model = self._piper(), self._voice_model(n)
        wav = os.path.join(tempfile.gettempdir(), "jasper-say.wav")
        self.talking = True
        if piper and model:
            self._get_all_voices()
        if piper and model and self.stream:
            v = self._voice_for(piper, model)
            if v and v.say(text, on_start=start):
                return
            self._close_voice()                 # it didn't work: the one-file-at-a-time way below
        if piper and model:
            if self._run([piper, "--model", model, "--output_file", wav], text) == 0:
                start()
                self._run(["aplay", "-q", wav], None)
                return
        if shutil.which("espeak-ng"):
            start()
            self._run(["espeak-ng", "-v", "en-gb" if VOICES[n][1] == "en_GB" else "en-us", text], None)

    def _voice_for(self, piper, model):
        """The running Piper for this voice, started (or swapped) if needed. None if it can't run."""
        if self._v and self._v.model == model and self._v.alive():
            return self._v
        self._close_voice()
        try:
            with open(model + ".json") as f:
                rate = int(json.load(f).get("audio", {}).get("sample_rate", 22050))
        except (OSError, ValueError, TypeError, AttributeError):
            rate = 22050
        try:
            self._v = _Voice(piper, model, rate, self._aplay)
        except OSError:
            self._v = None
        return self._v

    def _close_voice(self):
        if self._v:
            self._v.close()
            self._v = None

    def _model_path(self, n):
        name, lang, q, _ = VOICES[n]
        return os.path.join(self.data_dir, "voices", f"{lang}-{name}-{q}.onnx")

    def _have(self, n):
        base = self._model_path(n)
        return os.path.exists(base) and os.path.exists(base + ".json")

    def _warm(self, n):
        exe = os.path.join(self.data_dir, "piper", "piper")
        if os.path.exists(exe) and self._have(n):
            self._voice_for(exe, self._model_path(n))

    def voices_on_hand(self):
        """How many of the voices are downloaded."""
        return sum(self._have(n) for n in VOICES)

    def _get_all_voices(self):
        """Once Piper and a voice are here, fetch the rest one at a time in the background (quietly: no status
        messages, and a failure just waits for the next start). Only one fetcher runs."""
        if not self.all_voices or self._getting_all:
            return
        if not os.path.exists(os.path.join(self.data_dir, "piper", "piper")) or not self.voices_on_hand():
            return
        missing = [n for n in VOICES if not self._have(n)]
        if not missing:
            return
        self._getting_all = True

        def work():
            try:
                for n in missing:
                    if not self._have(n):
                        self._download(n, quiet=True)
            finally:
                self._getting_all = False
        threading.Thread(target=work, name="jasper-voices", daemon=True).start()

    def _piper(self):
        exe = os.path.join(self.data_dir, "piper", "piper")
        if os.path.exists(exe):
            return exe
        arch = {"aarch64": "aarch64", "arm64": "aarch64", "armv7l": "armv7l", "x86_64": "x86_64"}.get(platform.machine())
        if not arch:
            return None
        self.on_status("Getting my voice, one moment...")
        tgz = os.path.join(self.data_dir, "piper.tar.gz")
        try:
            os.makedirs(self.data_dir, exist_ok=True)
            self._fetch(PIPER_URL.format(arch=arch), tgz)
            with tarfile.open(tgz) as t:
                if hasattr(tarfile, "data_filter"):
                    t.extractall(self.data_dir, filter="data")
                else:
                    t.extractall(self.data_dir)
            os.remove(tgz)
        except Exception:
            self.on_status("Couldn't get my voice. Check the internet.")
            return None
        return exe if os.path.exists(exe) else None

    def _voice_model(self, n):
        if self._have(n):
            return self._model_path(n)
        return self._download(n)

    def _download(self, n, quiet=False):
        """Fetch voice n (model and its settings). Returns its path, or None."""
        with self._dl_lock:                   # the background fetcher and an answer never fetch the same voice
            base = self._model_path(n)
            if self._have(n):
                return base
            name, lang, q, _ = VOICES[n]
            if not quiet:
                self.on_status(f"Getting voice {n}, one moment...")
            url = VOICE_URL.format(lang=lang, name=name, q=q)
            try:
                os.makedirs(os.path.dirname(base), exist_ok=True)
                self._fetch(url + ".json", base + ".json")
                self._fetch(url, base)
            except Exception:
                for p in (base, base + ".json"):
                    if os.path.exists(p):
                        os.remove(p)
                if not quiet:
                    self.on_status(f"Couldn't get voice {n}. Check the internet.")
                return None
            return base


def _run(cmd, stdin_text):
    try:
        return subprocess.run(cmd, input=stdin_text, text=True, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=120).returncode
    except (OSError, subprocess.TimeoutExpired):
        return 1


def _fetch(url, path):
    part = path + ".part"
    with urllib.request.urlopen(url, timeout=60) as r, open(part, "wb") as f:
        shutil.copyfileobj(r, f)
    os.replace(part, path)
