#!/usr/bin/env python3
"""Opens the interface of the real server in the installed Chrome: `tests/web/run.py BINARY`.

pages.mjs has the tests, source.mjs those of the pages that show files, and people.mjs those of the
pages about people. speed.mjs follows alone, because it measures. There is no Chrome for Linux on
arm64, so they are skipped there. Anywhere else a missing browser is an error: set CHROME to one that
is not in a usual place.
"""

import json
import os
import platform
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[0]))
from web import example  # noqa: E402

FIND = "import { findChrome } from './browser.mjs'; console.log(findChrome() ?? '')"


def main():
    if platform.machine() in ("aarch64", "arm64") and "CHROME" not in os.environ:
        print("Skipped: there is no Chrome for Linux on arm64. The tests in the browser run on x86-64.")
        return 0
    if not (HERE.parents[1] / "web/node_modules/playwright-core").is_dir():
        sys.exit("The packages of web/ are missing. Run scripts/setup first.")
    found = subprocess.run(["node", "--input-type=module", "-e", FIND], cwd=HERE, stdout=subprocess.PIPE, encoding="utf-8", check=True)
    if not found.stdout.strip():
        sys.exit("No Chrome found. Install google-chrome-stable, or set CHROME to the path of one.")
    example.accounts.BINARY = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory(prefix="blood-source-web-") as top:
        w = example.Example(Path(top).resolve(), big=60_000)
        try:
            server = {"address": f"http://{w.server.address}", "people": w.people_for_browsers()}
            env = {**os.environ, "EXAMPLE": json.dumps(server)}
            failed = False
            for files in (("pages.mjs", "source.mjs", "people.mjs"), ("speed.mjs",)):
                words = ["node", "--test", "--test-reporter=spec", *sys.argv[2:], *(str(HERE / f) for f in files)]
                failed |= subprocess.run(words, env=env, timeout=300).returncode != 0
            problems = w.server.problems()
        finally:
            w.close()
    if problems:
        print("The server logged problems:", *problems, sep="\n    ")
    return failed or bool(problems)


if __name__ == "__main__":
    sys.exit(main())
