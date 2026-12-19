"""Run the JASPER node at login on Linux (the Pi, a computer) as a systemd user service.

    python3 -m jasper service install    (starts it now and at every login)
    python3 -m jasper service remove
    python3 -m jasper service status
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys

UNIT = "jasper.service"


def unit_path() -> str:
    return os.path.expanduser("~/.config/systemd/user/" + UNIT)


def unit_text(notes: str, hub: bool = False, listen: bool = False) -> str:
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # the folder that holds jasper/
    return f"""[Unit]
Description=JASPER {"hub" if hub else "node"} (answers apps on http://127.0.0.1:5277)
After=network.target

[Service]
WorkingDirectory={repo}
ExecStart={sys.executable} -m jasper serve --notes {notes}{" --hub" if hub else ""}{" --listen" if hub and listen else ""}
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
"""


def _systemctl(*args) -> tuple:
    try:
        p = subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True, timeout=20)
        return p.returncode == 0, (p.stdout + p.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, str(e)


def install(notes: str = "~/FieldNotes", hub: bool = False, listen: bool = False) -> bool:
    if not shutil.which("systemctl"):
        print("No systemd here. Run `python3 -m jasper serve` yourself instead.")
        return False
    path = unit_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(unit_text(os.path.expanduser(notes), hub, listen))
    ok1, out1 = _systemctl("daemon-reload")
    ok2, out2 = _systemctl("enable", UNIT)
    if ok2:
        ok2, out2 = _systemctl("restart", UNIT)    # a node already running picks up the new settings
    if ok1 and ok2:
        print("JASPER is running and will start at every login. Check: python3 -m jasper service status")
        print("To also start before anyone logs in: sudo loginctl enable-linger $USER")
        return True
    print("Couldn't start the service:\n" + "\n".join(x for x in (out1, out2) if x))
    return False


def remove() -> bool:
    _systemctl("disable", "--now", UNIT)
    try:
        os.remove(unit_path())
    except FileNotFoundError:
        pass
    _systemctl("daemon-reload")
    print("JASPER service removed.")
    return True


def status() -> bool:
    from .client import Client
    info = Client(timeout=1).info()
    if info:
        n = info["node"]
        print(f"JASPER {info['version']} is running: node '{n['name']}' ({n['id']}), api v{info['api']}")
    else:
        print("JASPER isn't answering on http://127.0.0.1:5277")
    ok, out = _systemctl("is-enabled", UNIT)
    print("Service: " + (out or "not installed"))
    return bool(info)
