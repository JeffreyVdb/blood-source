#!/usr/bin/env python3
"""Takes pictures of pages of the interface, on the example server, at desktop and phone width.

    tests/web/shoot.py /ada/engine /ada/engine/branches
    tests/web/shoot.py --as bo --press t --press type:pump /ada/engine

It starts the server of example.py with the binary that `scripts/build --dev` makes, and stops it
afterwards. To look at many versions of a page, leave one running and say so:

    tests/web/example.py build/linux-x64-dev/blood-source > /tmp/example.json &
    tests/web/shoot.py --running /tmp/example.json /ada/engine

With `npm run dev` in front of that server, add `--at http://localhost:5173`. Fails when the console
shows an error, when the content policy stops something, or when a page is wider than its window.
"""

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from web import example  # noqa: E402


def shoot(address, people, said):
    asked = {"address": said.at or address, "cookie": people[said.who]["cookie"] if said.who else None, "paths": said.paths,
             "out": str(said.out.resolve()), "full": said.full, "press": said.press, "longer": said.longer, "rtl": said.rtl, "widths": said.width or [1440, 390]}
    return subprocess.run(["node", str(HERE / "shoot.mjs"), json.dumps(asked)], timeout=300).returncode


def main():
    parse = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parse.add_argument("paths", nargs="+", metavar="ADDRESS", help="such as /ada/engine")
    parse.add_argument("--as", dest="who", metavar="NAME", help="who is signed in, such as ada, bo, cleo or dot; nobody without it")
    parse.add_argument("--out", type=Path, default=ROOT / "build/pictures", help="where the pictures go")
    parse.add_argument("--width", type=int, action="append", help="instead of 1440 and 390; can be repeated")
    parse.add_argument("--full", action="store_true", help="the whole page, not only the first screen")
    parse.add_argument("--press", action="append", default=[], metavar="KEY", help="a key, type:TEXT or click:SELECTOR before the picture; can be repeated")
    parse.add_argument("--longer", action="store_true", help="every text 40%% longer, as in some other languages")
    parse.add_argument("--rtl", action="store_true", help="written from right to left")
    parse.add_argument("--binary", type=Path, default=ROOT / "build/linux-x64-dev/blood-source")
    parse.add_argument("--history", action="store_true", help="add the repositories of example_history.py")
    parse.add_argument("--running", type=Path, metavar="FILE", help="what a running example.py has written")
    parse.add_argument("--at", metavar="URL", help="ask this address in place of the server's own")
    said = parse.parse_args()
    if said.running:
        now = json.loads(said.running.read_text())
        return shoot(now["address"], now["people"], said)
    example.accounts.BINARY = said.binary.resolve()
    with tempfile.TemporaryDirectory(prefix="blood-source-example-") as top:
        w = example.Example(Path(top).resolve(), history=said.history)
        try:
            return shoot(f"http://{w.server.address}", w.people_for_browsers(), said)
        finally:
            w.close()


if __name__ == "__main__":
    sys.exit(main())
