"""Runs external suites for scripts/check: two at a time, and those that need the machine for themselves alone.

    python3 -I scripts/lib/run_suites.py BINARY suite...

The output of a suite comes in one piece when it is over. All of them run, also when one fails, and the
last lines say which did. WEB_FILES names files for tests/web. Python's standard library only.
"""

import os
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SIDE_BY_SIDE = 2

# Suites that nothing may run beside. Everything else mostly waits: for kills, time limits and its own server.
ALONE = {
    "actions_whole": "has eight jobs in containers at a time, kills everything, and has to get enough done meanwhile",
    "answers": "kills without a pause, and counts what it got done",
    "crash": "commits and kills without a pause, and counts what it got done",
    "git": "moves hundreds of megabytes, and has limits on time and memory",
    "httpd": "opens a thousand connections and measures",
    "logs": "kills while lines and artifacts are synced without a pause, fills a disk, and counts what it got done",
    "merges": "kills hundreds of times, fills a disk, and counts what it got done",
    "ops": "kills and backs up without a pause, eight files at once, and counts what it got done",
    "runner": "has four jobs in containers at a time, and limits on time",
    "runner_setup": "changes the firewall and units of the machine, fills a disk, and measures what containers reach",
    "store": "kills in the middle of commits and updates, and got to a fifth of that beside another suite",
    "web": "has a browser, and limits on time",
}

if os.environ.get("BLOOD_SOURCE_CI_IMAGE"):
    # A job of our own runner: contrib/ci/containers.conf.
    ALONE["ssh"] = "ends every server that it sees, and its container sees the processes of the whole job"

# What a suite ends with that cannot be tested inside of such a job. From any other suite, and anywhere else, it is a failure.
SKIPPED = 77
MAY_SKIP = {"actions_whole", "runner", "runner_setup"} if os.environ.get("BLOOD_SOURCE_CI_IMAGE") else set()

printing = threading.Lock()


def say(*words):
    print(*words, flush=True)


def run(suite, binary):
    words = [sys.executable, f"tests/{suite}/run.py"]
    if os.access(binary, os.X_OK):
        words.append(binary)
    if suite == "web":
        words += os.environ.get("WEB_FILES", "").split()
    began = time.monotonic()
    done = subprocess.run(words, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    seconds = time.monotonic() - began
    skipped = done.returncode == SKIPPED and suite in MAY_SKIP
    how = "skipped" if skipped else "ok" if done.returncode == 0 else f"FAILED with exit code {done.returncode}"
    with printing:
        say(f"--- tests/{suite}/run.py")
        sys.stdout.buffer.write(done.stdout)
        if done.stdout and not done.stdout.endswith(b"\n"):
            sys.stdout.buffer.write(b"\n")
        say(f"    {suite}: {how} in {seconds:.0f} s")
    return how.split()[0]


def main():
    binary, *suites = sys.argv[1:]
    if not suites:
        sys.exit("run_suites: no suites")
    alone = [s for s in suites if s in ALONE]
    beside = [s for s in suites if s not in ALONE]
    ends = {s: run(s, binary) for s in alone}
    with ThreadPoolExecutor(SIDE_BY_SIDE) as pool:
        ends.update(zip(beside, pool.map(lambda s: run(s, binary), beside)))
    failed = [s for s, how in ends.items() if how == "FAILED"]
    skipped = [s for s, how in ends.items() if how == "skipped"]
    say(f"{len(suites)} suites, " + (f"{len(skipped)} skipped: {' '.join(skipped)}, " if skipped else "")
        + f"{len(failed)} failed" + (f": {' '.join(failed)}" if failed else ""))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
