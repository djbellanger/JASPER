"""JASPER's voice on a Linux host such as the Pi: ten Piper voices, picked by number ("Hey Jasper, use voice 4").
Each device remembers its own pick and whether it talks at all. Picking a voice turns talking on; "be quiet"
turns it off. Piper and each voice download the first time they're needed, then work offline. If Piper can't
run, espeak-ng is used when it's installed. With no speaker plugged in, nothing is heard and nothing breaks.
Spec: docs/DESIGN.md, "Voices".

    sp = Speaker(on_status=print)
    reply = sp.handle(result)    # a jasper Result: swaps the voice if asked, rewrites the reply, speaks it
    sp.talking                   # True while it's speaking (the listener ignores the mic then)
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
AFTER_TALK = 0.6     # seconds the mic stays ignored after speaking, so JASPER doesn't hear himself


class Speaker:
    def __init__(self, on_status=None, data_dir=DATA, settings=SETTINGS, run=None, fetch=None, speak_default=False):
        """run(cmd, stdin_text) -> returncode and fetch(url, path) are for tests. speak_default: talk until told
        "be quiet" (the hub, a home speaker); otherwise silent until a voice is picked or "talk out loud"."""
        self.on_status = on_status or (lambda text: None)
        self.data_dir = data_dir
        self.settings_path = settings
        self._run = run or _run
        self._fetch = fetch or _fetch
        self.voice, self.speak = 1, bool(speak_default)
        self._load()
        self.talking = False
        self._quiet_until = 0.0
        self._q = queue.Queue()
        threading.Thread(target=self._worker, name="jasper-speaker", daemon=True).start()

    # ----- settings
    def _load(self):
        try:
            with open(self.settings_path) as f:
                s = json.load(f)
            self.voice = s.get("voice", 1) if s.get("voice") in VOICES else 1
            self.speak = bool(s.get("speak", self.speak))
        except (OSError, ValueError):
            pass

    def _save(self):
        try:
            os.makedirs(os.path.dirname(self.settings_path), exist_ok=True)
            with open(self.settings_path, "w") as f:
                json.dump({"voice": self.voice, "speak": self.speak}, f)
        except OSError:
            pass

    def busy(self) -> bool:
        """Speaking, or just finished."""
        return self.talking or time.time() < self._quiet_until

    # ----- answers
    def handle(self, r) -> str:
        """Do the voice side of a Result and return the reply to show (and speak, when talking is on)."""
        reply = r.reply
        d = r.data or {}
        if r.action == "set_voice" and r.ok:
            n = d.get("voice")
            step = d.get("step")
            if step:
                n = (self.voice % len(VOICES)) + 1 if step == "next" else (self.voice - 2) % len(VOICES) + 1
            if n in VOICES:
                self.voice, self.speak = n, True
                self._save()
                reply = f"This is voice {n}, {VOICES[n][3]}."
        elif r.action == "list_voices":
            reply = f"There are {len(VOICES)} voices. This is voice {self.voice}, {VOICES[self.voice][3]}."
            if not self.speak:
                reply += " I'm not talking out loud right now. Say talk out loud."
        elif r.action == "speak_replies":
            self.speak = bool(d.get("speak"))
            self._save()
        if self.speak and reply:
            self.say(reply)
        return reply

    def say(self, text):
        self._q.put((text, self.voice))

    # ----- speaking, one thing at a time
    def _worker(self):
        while True:
            text, n = self._q.get()
            try:
                self._speak(text, n)
            except Exception as e:      # never take the host down
                self.on_status(f"Couldn't speak: {e.__class__.__name__}")
            finally:
                self.talking = False
                self._quiet_until = time.time() + AFTER_TALK

    def _speak(self, text, n):
        piper, model = self._piper(), self._voice_model(n)
        wav = os.path.join(tempfile.gettempdir(), "jasper-say.wav")
        self.talking = True
        if piper and model:
            if self._run([piper, "--model", model, "--output_file", wav], text) == 0:
                self._run(["aplay", "-q", wav], None)
                return
        if shutil.which("espeak-ng"):
            self._run(["espeak-ng", "-v", "en-gb" if VOICES[n][1] == "en_GB" else "en-us", text], None)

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
        name, lang, q, _ = VOICES[n]
        base = os.path.join(self.data_dir, "voices", f"{lang}-{name}-{q}.onnx")
        if os.path.exists(base) and os.path.exists(base + ".json"):
            return base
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
