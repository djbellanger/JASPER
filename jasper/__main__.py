"""Try the engine from a terminal:

    python3 -m jasper "what's next"
    python3 -m jasper            (type commands, empty line to quit)

Uses ~/FieldNotes unless --notes says otherwise.
"""
import argparse
import json

from . import Engine, __version__


def main():
    ap = argparse.ArgumentParser(prog="jasper", description="JASPER " + __version__)
    ap.add_argument("text", nargs="*", help="what you'd say; leave out to type several")
    ap.add_argument("--notes", default="~/FieldNotes", help="notes folder (default ~/FieldNotes)")
    ap.add_argument("--json", action="store_true", help="print the full result as JSON")
    a = ap.parse_args()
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
