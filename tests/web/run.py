#!/usr/bin/env python3
"""Opens the interface of the real server in the installed Chrome: `tests/web/run.py BINARY`.

Every .mjs here with tests in it is run: pages.mjs, and one for each part of the interface.
history.mjs has a server of its own, with the repositories of example_history.py, patience.mjs has one
with a slow Git, see patience.py, board.mjs has one with boards, see board.py, tasks.mjs one with
work in the background, see tasks.py, merges.mjs one with merge requests, see merges.py, hooks.mjs
one with webhooks and what receives them, see hooks.py, large.mjs one with files in Git LFS, see large.py, and actions.mjs one with runs and their machines, see actions.py. setup.mjs has a new one, without anybody. They run beside the others. speed.mjs follows
alone, because it measures. There is no Chrome for Linux on arm64, so they are skipped there. Anywhere else a missing browser is an error: set CHROME to one that is not in a usual
place. Names after BINARY, such as people.mjs, run only those files.
"""

import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[0]))
from web import actions, board, example, history, hooks, large, merges, new_server, patience, tasks  # noqa: E402

FIND = "import { findChrome } from './browser.mjs'; console.log(findChrome() ?? '')"

SPEED = str(HERE / "speed.mjs")
HISTORY = str(HERE / "history.mjs")
PATIENCE = str(HERE / "patience.mjs")
BOARD = str(HERE / "board.mjs")
TASKS = str(HERE / "tasks.mjs")
MERGES = str(HERE / "merges.mjs")
HOOKS = str(HERE / "hooks.mjs")
LARGE = str(HERE / "large.mjs")
ACTIONS = str(HERE / "actions.mjs")
SETUP = str(HERE / "setup.mjs")
TESTS = sorted({str(file) for file in HERE.glob("*.mjs") if '"node:test"' in file.read_text()} - {SPEED, HISTORY, PATIENCE, BOARD, TASKS, MERGES, HOOKS, LARGE, ACTIONS, SETUP})


# Not --test-name-pattern: a file in which it leaves no test never ends, because Node skips the `after`.
ONLY = sys.argv[2:]


def main():
    if platform.machine() in ("aarch64", "arm64") and "CHROME" not in os.environ:
        print("Skipped: there is no Chrome for Linux on arm64. The tests in the browser run on x86-64.")
        return 0
    if not (HERE.parents[1] / "web/node_modules/playwright-core").is_dir():
        sys.exit("The packages of web/ are missing. Run scripts/setup first.")
    found = subprocess.run(["node", "--input-type=module", "-e", FIND], cwd=HERE, stdout=subprocess.PIPE, encoding="utf-8", check=True)
    if not found.stdout.strip():
        sys.exit("No Chrome found. Install google-chrome-stable, or set CHROME to the path of one.")
    known = {Path(file).name for file in [*TESTS, HISTORY, PATIENCE, BOARD, TASKS, MERGES, HOOKS, LARGE, ACTIONS, SETUP, SPEED]}
    if not set(ONLY) <= known:
        sys.exit(f"There are only these files with tests: {', '.join(sorted(known))}.")
    example.accounts.BINARY = Path(sys.argv[1]).resolve()
    if not ONLY or "languages.mjs" in ONLY:
        build_made_up()
    with ThreadPoolExecutor(2) as pool:
        beside = [
            pool.submit(on_an_example, [[HISTORY]], history.check, None, history=True, extras=False),
            pool.submit(on_an_example, [[PATIENCE]], patience.check, None, patience.Forgetful),
            pool.submit(on_an_example, [[SETUP]], None, None, new_server.NewServer),
            pool.submit(on_an_example, [[BOARD]], None, None, board.Boards),
            pool.submit(on_an_example, [[TASKS]], None, None, tasks.Working),
            pool.submit(on_an_example, [[MERGES]], None, None, merges.Merges),
            pool.submit(on_an_example, [[HOOKS]], None, None, hooks.Hooked),
            pool.submit(on_an_example, [[ACTIONS]], None, None, actions.Acting),
            pool.submit(on_an_example, [[LARGE]], None, None, large.Large),
        ]
        # Machines of CI have four cores. A browser and a server more would only make everything wait.
        if processors() < 8:
            wait(beside)
        big = 60_000 if not ONLY or set(ONLY) & {"pages.mjs", "speed.mjs"} else 0
        failed = on_an_example([TESTS, [SPEED]], None, lambda: [one.result() for one in beside], big=big)
        results = [one.result() for one in beside]
        return int(failed or any(results))


def processors():
    """Those of the machine, or as many of them as the control group of a job on our own runner allows."""
    here = len(os.sched_getaffinity(0))
    try:
        most, period = Path("/sys/fs/cgroup/cpu.max").read_text().split()
        return here if most == "max" else min(here, -(-int(most) // int(period)))
    except (OSError, ValueError):
        return here


def scratch_dir():
    """Browser tests prove nothing about disk durability, so tmpfs avoids slow fsyncs when roomy."""
    shm = Path("/dev/shm")
    if shm.is_dir() and os.access(shm, os.W_OK) and shutil.disk_usage(shm).free >= 1 << 30:
        return str(shm)
    return None


def build_made_up():
    """The interface with the texts of a made-up language, for languages.mjs."""
    web = HERE.parents[1] / "web"
    subprocess.run(["node", str(HERE.parents[1] / "scripts/pack-i18n"), "--made-up"], check=True)
    subprocess.run(["node", "node_modules/vite/bin/vite.js", "build", "--logLevel", "warn", "--outDir", "../build/web-en-XA", "--emptyOutDir"], cwd=web,
                   env={**os.environ, "BLOOD_SOURCE_TEXTS": "../build/texts-en-XA"}, check=True)


def on_an_example(groups, check, before_last, kind=example.Example, **example_of):
    """Starts an example, of `kind`, and runs one group of files after the other. `check` asks its server first, and
    `before_last` is waited for before the last group. Says whether something failed."""
    failed = False
    groups = [[file for file in files if not ONLY or Path(file).name in ONLY] for files in groups]
    if not any(groups):
        return False
    with tempfile.TemporaryDirectory(prefix="blood-source-web-", dir=scratch_dir()) as top:
        w = kind(Path(top).resolve(), **example_of)
        try:
            if check:
                check(w)
            server = {"address": f"http://{w.server.address}", "people": w.people_for_browsers(), "slow": str(getattr(w, "slow", "")), "link": getattr(w, "link", "")}
            env = {**os.environ, "EXAMPLE": json.dumps(server)}
            for files in groups:
                if before_last and files is groups[-1]:
                    before_last()
                if not files:
                    continue
                # Run one browser test file at a time against this server (each file already runs
                # multiple tabs concurrently); overlapping two files on 4-vCPU runners can starve
                # browse's 500 ms image-sizing budget in source.mjs.
                words = ["node", "--test", "--test-concurrency=1", "--test-reporter=spec", *files]
                done = subprocess.run(words, env=env, timeout=300 * len(files), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8")
                print(done.stdout, flush=True)
                if done.returncode:
                    print(w.server.state(), flush=True)
                    failed = True
            problems = w.server.problems()
        finally:
            w.close()
    if problems:
        print("The server logged problems:", *problems, sep="\n    ")
    return failed or bool(problems)


if __name__ == "__main__":
    sys.exit(main())
