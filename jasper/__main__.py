"""JASPER from a terminal.

    python3 -m jasper "what's next"         ask once
    python3 -m jasper                       type several, empty line to quit
    python3 -m jasper serve                 run a JASPER node (the API apps talk to, docs/NODE.md)
    python3 -m jasper serve --hub           run it as the hub: connected apps own the notes (docs/HUB.md)
    python3 -m jasper notes-app             offer a notes folder's abilities to the hub (a stand-in for Field Station)
    python3 -m jasper service install       run the node at every login (Linux); add --hub --listen on the Pi
    python3 -m jasper service remove|status

Uses ~/FieldNotes unless --notes says otherwise.
"""
import argparse
import json
import sys

from . import Engine, __version__


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["serve"]:
        from .node import PORT, serve
        ap = argparse.ArgumentParser(prog="jasper serve", description="Run a JASPER node")
        ap.add_argument("--notes", default="~/FieldNotes")
        ap.add_argument("--port", type=int, default=PORT)
        ap.add_argument("--name", help="this node's name (default: the computer's name)")
        ap.add_argument("--no-reload", action="store_true", help="don't restart when JASPER's code changes")
        ap.add_argument("--hub", action="store_true",
                        help="be the hub: ask connected apps for notes, loops and the schedule (docs/HUB.md)")
        ap.add_argument("--listen", action="store_true", help="with --hub: run Hey Jasper on this device's mic")
        a = ap.parse_args(argv[1:])
        serve(a.notes, a.port, name=a.name, reload=not a.no_reload, hub=a.hub, listen=a.hub and a.listen)
        return
    if argv[:1] == ["notes-app"]:
        from .app import APP_PORT, DEFAULT_HUB, run_notes_app
        ap = argparse.ArgumentParser(prog="jasper notes-app", description="Offer a notes folder to the JASPER hub")
        ap.add_argument("--notes", default="~/FieldNotes")
        ap.add_argument("--port", type=int, default=APP_PORT)
        ap.add_argument("--hub", default=DEFAULT_HUB, help="the hub's address")
        a = ap.parse_args(argv[1:])
        run_notes_app(a.notes, a.port, a.hub)
        return
    if argv[:1] == ["service"]:
        from . import service
        ap = argparse.ArgumentParser(prog="jasper service", description="JASPER node as a login service")
        ap.add_argument("what", choices=["install", "remove", "status"])
        ap.add_argument("--notes", default="~/FieldNotes")
        ap.add_argument("--hub", action="store_true", help="run it as the hub (docs/HUB.md)")
        ap.add_argument("--listen", action="store_true", help="with --hub: run Hey Jasper on this device's mic")
        a = ap.parse_args(argv[1:])
        ok = {"install": lambda: service.install(a.notes, hub=a.hub, listen=a.listen), "remove": service.remove,
              "status": service.status}[a.what]()
        sys.exit(0 if ok else 1)

    ap = argparse.ArgumentParser(prog="jasper", description="JASPER " + __version__)
    ap.add_argument("text", nargs="*", help="what you'd say; leave out to type several")
    ap.add_argument("--notes", default="~/FieldNotes", help="notes folder (default ~/FieldNotes)")
    ap.add_argument("--json", action="store_true", help="print the full result as JSON")
    a = ap.parse_args(argv)
    eng = Engine(a.notes)

    def run(t):
        r = eng.handle_text(t)
        print(json.dumps(r.__dict__, indent=2) if a.json else r.reply)

    if a.text:
        run(" ".join(a.text))
        return
    while True:
        try:
            t = input("> ")
        except EOFError:
            break
        if not t.strip():
            break
        run(t)


if __name__ == "__main__":
    main()
