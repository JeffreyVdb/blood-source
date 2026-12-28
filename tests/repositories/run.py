#!/usr/bin/env python3
"""Kill a program that creates, changes and purges repositories: tests/repositories/run.py

It drives the services with the real git, in the program bs.testing.repository_writer, which is
built here. After every kill the next start puts things in order, and then the database, the
directories and Git have to agree, with everything in them that was acknowledged. That is looked
at with Python's own SQLite and with git, not with our code.

This proves that a crash of the process loses nothing. It says nothing about a power cut.

BLOOD_SOURCE_TEST_PROGRAMS   the built test_programs to use instead of building it
BLOOD_SOURCE_TEST_SECONDS    how long the random kills go on, 10 by default
BLOOD_SOURCE_TEST_SEED       repeat the choices of an earlier run
"""

import collections
import concurrent.futures
import os
import random
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import waiting  # noqa: E402
from programs import helper  # noqa: E402
SECONDS = float(os.environ.get("BLOOD_SOURCE_TEST_SECONDS", "10"))
SIDE_BY_SIDE = 4
SEED = int(os.environ.get("BLOOD_SOURCE_TEST_SEED", str(random.randrange(1 << 32))))
GIT = {"PATH": os.environ["PATH"], "HOME": "/nonexistent", "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"}


def run_and_kill(binary, data, threads, after, rng, missing=None):
    """The whole lines that the program printed, killed `after` seconds after its start was over."""
    # A group of its own, so that git dies with it, as it does with the server.
    p = subprocess.Popen([binary, "work", data, str(threads)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
    lines, ready = [], threading.Event()

    def read():
        for raw in p.stdout:
            if raw.endswith(b"\n"):
                line = raw.decode(errors="replace").rstrip("\n")
                lines.append(line)
                if missing and line[:1] in missing:
                    missing[line[0]] -= 1
                    if not missing[line[0]]:
                        del missing[line[0]]
                if not missing:
                    ready.set()
        ready.set()  # An unexpected exit should report what the program said.

    reader = threading.Thread(target=read)
    reader.start()
    try:
        if missing is not None:
            assert ready.wait(60), f"still waiting for {missing}\n{waiting.state(data, p)}"
        elif after is not None:
            assert ready.wait(30), f"the program does not start\n{waiting.state(data, p)}"
            time.sleep(after)
        else:
            time.sleep(rng.random() * 0.2)
    finally:
        if p.returncode is None:
            os.killpg(p.pid, signal.SIGKILL)
        p.wait()
        reader.join()
        p.stdout.close()
    wrong = [line for line in lines if not re.match(r"ready$|[CARDPOTd] ", line)]
    assert not wrong, wrong[:3]
    assert not missing, f"writer ended before {missing}"
    return lines


def git(path, *words):
    return subprocess.run(["git", f"--git-dir={path}", *words], env=GIT, capture_output=True, text=True, check=True).stdout


def git_refs(path):
    refs = dict(line.split(" ") for line in git(path, "for-each-ref", "--format=%(refname) %(objectname)").splitlines())
    return {name: target for name, target in refs.items() if not name.startswith("refs/blood-source/")}


def check(data, acked, doomed):
    """Compares what is there with itself and with what was acknowledged."""
    db = sqlite3.connect(f"file:{data}/blood-source.db?mode=ro", uri=True)
    rows = {i: (key, name) for i, key, name in db.execute("SELECT id, storage_key, name FROM repositories")}
    formats = dict(db.execute("SELECT id, object_format FROM repositories"))
    assert db.execute("SELECT count(*) FROM pushes WHERE state = 'open'").fetchone() == (0,)
    assert db.execute("SELECT count(*) FROM pushes WHERE state = 'repaired'").fetchone() == (0,), "a change without its author"
    assert db.execute("SELECT count(*) FROM purges").fetchone() == (0,)
    for i, (key, name) in rows.items():
        path = f"{data}/repositories/{key[:2]}/{key}.git"
        table = dict(db.execute("SELECT name, target FROM refs WHERE repository_id = ?", (i,)))
        assert git_refs(path) == table, i
        # The directory is of the format that the table says, also after a kill while it was exchanged.
        assert git(path, "rev-parse", "--show-object-format").strip() == formats[i], i
        assert {len(target) for target in table.values()} <= {{"sha1": 40, "sha256": 64}[formats[i]]}, i
        # The changes lead from nothing to there, without a gap.
        now = {}
        changes = db.execute("SELECT c.name, old_target, new_target FROM ref_changes c JOIN events e ON e.id = event_id WHERE repository_id = ? ORDER BY e.id", (i,))
        for ref, old, new in changes:
            assert now.get(ref) == old, (i, ref)
            now[ref] = new
        assert {k: v for k, v in now.items() if v} == table, i
    # A transfer is there with all that belongs to it, or not at all. One that is offered changed nothing.
    offered = {i for i, in db.execute("SELECT repository_id FROM transfers")}
    owners = dict(db.execute("SELECT id, owner_id FROM repositories"))
    moved = {i for i, in db.execute("SELECT repository_id FROM events WHERE kind = 'repository.transferred'")}
    led = {i for i, in db.execute("SELECT repository_id FROM repository_redirects WHERE owner_id = 1 AND name_key LIKE '%-done'")}
    assert {i for i, owner in owners.items() if owner == 2} == moved & rows.keys() == led & rows.keys()
    assert not offered & moved
    pushed = {}
    for push, ref, new in db.execute("SELECT push_id, c.name, new_target FROM ref_changes c JOIN events e ON e.id = event_id"):
        assert (push, ref) not in pushed, "recorded twice"
        pushed[push, ref] = new or "-"
    for line in acked:
        kind, i, *rest = line.split(" ")
        i = int(i)
        if kind == "C":
            assert i in rows or i in doomed, line
        if kind == "A":
            assert i in doomed or formats[i] == "sha256", line
        if kind == "R":
            assert i in doomed or rows[i][1].endswith("-done"), line
        if kind == "O":
            assert i in doomed or i in offered or owners[i] == 2, line
        if kind == "T":
            assert i in doomed or owners[i] == 2, line
        if kind == "D":
            assert i not in rows, line
        for change in rest[1:]:
            ref, new = change.split("=")
            assert pushed[int(rest[0]), ref] == new, line
    db.close()
    on_disk = {n[:-4] for shelf in os.scandir(f"{data}/repositories") if shelf.is_dir() for n in os.listdir(shelf.path)}
    known = {key for key, _ in rows.values()}
    assert known <= on_disk and os.listdir(f"{data}/tmp") == []
    return len(on_disk - known)


def torment(binary, top, number):
    """Kills the program again and again in a directory of its own."""
    rng = random.Random(SEED + number)
    data = f"{top}/{number}"
    acked, doomed, kills, left = [], set(), 0, 0
    end = time.monotonic() + SECONDS
    # After the random kills, let a slow writer finish the operations that were always cut short.
    while True:
        missing = None
        if time.monotonic() >= end:
            missing = collections.Counter("CAPRDOT" * 4) - collections.Counter(line[0] for line in acked)
            if not missing:
                break
        # Now and then the kill hits the start, with its repairs.
        after = None if kills % 5 == 4 else rng.random() * 1.2
        lines = run_and_kill(binary, data, rng.randint(1, 6), after, rng, missing)
        kills += 1
        doomed |= {int(line.split(" ")[1]) for line in lines if line.startswith("d ")}
        acked += [line for line in lines if line[0] in "CARDPOT"]
        done = subprocess.run([binary, "settle", data], capture_output=True, text=True, timeout=60)
        assert (done.returncode, done.stdout) == (0, "ready\n"), done.stdout + done.stderr
        left = check(data, acked, doomed)
    # A create that was cut short leaves at most one directory for each thread.
    assert left <= kills * 6
    return kills, acked, left


def main():
    binary = helper("repository_writer")
    top = tempfile.mkdtemp(prefix="blood-source-repositories-")
    try:
        with concurrent.futures.ThreadPoolExecutor(SIDE_BY_SIDE) as pool:
            results = list(pool.map(lambda n: torment(binary, top, n), range(SIDE_BY_SIDE)))
        kinds = {kind: sum(line[0] == kind for _, acked, _ in results for line in acked) for kind in "CAPRDOT"}
        assert min(kinds.values()) > 3, f"too little happened to prove anything: {kinds}"
        print(f"ok      {sum(r[0] for r in results)} kills, acknowledged {kinds}, {sum(r[2] for r in results)} directories without a row")
    except BaseException:
        print(f"FAILED. Repeat with BLOOD_SOURCE_TEST_SEED={SEED}")
        raise
    finally:
        shutil.rmtree(top, ignore_errors=True)


if __name__ == "__main__":
    main()
