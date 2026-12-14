"""JASPER from a terminal.

    python3 -m jasper "what's next"         ask once
    python3 -m jasper                       type several, empty line to quit
    python3 -m jasper serve                 run a JASPER node (the API apps talk to, docs/NODE.md)
    python3 -m jasper service install       run the node at every login (Linux)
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
        a = ap.parse_args(argv[1:])
        serve(a.notes, a.port, name=a.name, reload=not a.no_reload)
        return
    if argv[:1] == ["service"]:
        from . import service
        ap = argparse.ArgumentParser(prog="jasper service", description="JASPER node as a login service")
        ap.add_argument("what", choices=["install", "remove", "status"])
        ap.add_argument("--notes", default="~/FieldNotes")
        a = ap.parse_args(argv[1:])
        ok = {"install": lambda: service.install(a.notes), "remove": service.remove, "status": service.status}[a.what]()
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
