"""What the store tests share: running the writer program, killing it, and looking at its files.

The files are checked with Python's own SQLite, on a copy. So the check does not depend on our
code, and the next round finds the files exactly as the killed process left them.
"""

import contextlib
import functools
import hashlib
import os
import random
import shutil
import signal
import sqlite3
import stat
import subprocess
import sys
import tempfile
import threading
import time

PARTS = 4  # rows of one batch or transaction, as in store_writer.blood
SECONDS = float(os.environ.get("BLOOD_SOURCE_TEST_SECONDS", "6"))
SEED = int(os.environ.get("BLOOD_SOURCE_TEST_SEED", str(random.randrange(1 << 32))))


def binary():
    """The path of store_writer, given as the first argument by run.py."""
    return os.path.abspath(sys.argv[1])


@contextlib.contextmanager
def scratch():
    path = tempfile.mkdtemp(prefix="blood-source-store-")
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


class Writer:
    """A running store_writer whose lines are collected by a thread."""

    def __init__(self, *args, env=None):
        self.process = subprocess.Popen(
            [binary(), *map(str, args)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env={**os.environ, **(env or {})}
        )
        self.lines = []
        self.thread = threading.Thread(target=self._read, daemon=True)
        self.thread.start()

    def _read(self):
        for raw in self.process.stdout:
            # A line without its end was cut off by the kill. It proves nothing.
            if raw.endswith(b"\n"):
                self.lines.append(raw.decode(errors="replace").rstrip("\n"))

    def wait_for(self, wanted, seconds=20):
        """Wait until `wanted(lines)` is true. Fail if the program ends or time runs out."""
        end = time.monotonic() + seconds
        while not wanted(self.lines):
            alive = self.process.poll() is None
            if not alive:
                self.thread.join()
                if wanted(self.lines):
                    return
            assert alive and time.monotonic() < end, f"waited in vain; last lines: {self.lines[-5:]}"
            time.sleep(0.002)

    def kill(self):
        self.process.send_signal(signal.SIGKILL)
        return self.finish()

    def finish(self, seconds=60):
        self.process.wait(seconds)
        self.thread.join()
        self.process.stdout.close()
        return self.process.returncode


def run(*args, env=None):
    """Run the program to its end. Returns its exit status and its lines."""
    w = Writer(*args, env=env)
    return w.finish(), w.lines


def acknowledged(lines):
    """The ids whose commit returned, by kind: S, B or T."""
    out = {"S": set(), "B": set(), "T": set()}
    for line in lines:
        kind, _, rest = line.partition(" ")
        if kind in out:
            out[kind].add(rest)
    return out


def merge(total, more):
    for kind, ids in more.items():
        total.setdefault(kind, set()).update(ids)


def database(directory):
    return os.path.join(directory, "blood-source.db")


@contextlib.contextmanager
def copy_of(directory):
    """A connection to a copy of the database with its log."""
    with scratch() as there:
        for suffix in ("", "-wal"):
            if os.path.exists(database(directory) + suffix):
                shutil.copyfile(database(directory) + suffix, database(there) + suffix)
        db = sqlite3.connect(database(there))
        try:
            yield db
        finally:
            db.close()


def check_sound(db):
    assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "integrity_check found damage"
    assert db.execute("PRAGMA foreign_key_check").fetchall() == [], "foreign_key_check found something"


def check_ledger(directory, acked):
    """Everything acknowledged is there, and nothing is there by halves."""
    with copy_of(directory) as db:
        check_sound(db)
        single = {row[0] for row in db.execute("SELECT id FROM single")}
        groups = dict(db.execute("SELECT grp, count(*) FROM part GROUP BY grp"))
        half = {g: n for g, n in groups.items() if n != PARTS}
        assert not half, f"half transactions: {half}"
        lost = (acked.get("S", set()) - single) | ((acked.get("B", set()) | acked.get("T", set())) - set(groups))
        assert not lost, f"{len(lost)} acknowledged ids are lost, such as {sorted(lost)[:5]}"


def version_of(data):
    """The version that the next start finds: 0 without a database or without tables."""
    if not os.path.exists(database(data)):
        return 0
    with copy_of(data) as db:
        if not db.execute("SELECT 1 FROM sqlite_schema WHERE name = 'schema_migrations'").fetchone():
            return 0
        return db.execute("SELECT coalesce(max(version), 0) FROM schema_migrations").fetchone()[0]


@functools.cache
def newest(which="shipped"):
    """The newest migration that is shipped, or of a set of the writer."""
    with scratch() as top:
        status, lines = run("start", top + "/data") if which == "shipped" else run("open", top + "/data", which)
        assert status == 0, lines
        return version_of(top + "/data")


def digest(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def snapshots(directory):
    path = os.path.join(directory, "snapshots")
    return sorted(os.path.join(path, name) for name in os.listdir(path)) if os.path.isdir(path) else []


def state(top):
    """Every path below `top` with its mode, size, time and content."""
    out = {}
    for path, dirs, files in os.walk(top):
        for name in dirs + files:
            full = os.path.join(path, name)
            st = os.lstat(full)
            out[os.path.relpath(full, top)] = (st.st_mode, st.st_mtime_ns, stat.S_ISREG(st.st_mode) and digest(full))
    return out


def instance(directory):
    """The id of the installation in the database, and the one in the file `installation`."""
    with copy_of(directory) as db:
        inside = db.execute("SELECT id FROM instance").fetchone()[0]
    try:
        with open(directory + "/installation") as f:
            return inside, f.readline().removeprefix("instance ").rstrip("\n")
    except FileNotFoundError:
        return inside, None


class Skipped(Exception):
    """Raised by a test that this machine cannot run. It is reported loudly."""


def main(tests):
    """Run the functions in `tests`, and report each."""
    part = os.environ.get("BLOOD_SOURCE_TEST_PART")
    if part:
        index, total = map(int, part.split("/"))
        tests = tests[index - 1::total]
    print(f"seed {SEED}, about {SECONDS:g} seconds for each random test", flush=True)
    failed = 0
    for test in tests:
        random.seed(SEED)
        began = time.monotonic()
        try:
            note = test() or ""
            print(f"ok      {test.__name__} ({time.monotonic() - began:.1f} s) {note}", flush=True)
        except Skipped as why:
            print(f"SKIPPED {test.__name__}: {why}", flush=True)
        except Exception as error:  # every test gets its turn
            failed += 1
            print(f"FAILED  {test.__name__}: {type(error).__name__}: {error}", flush=True)
    sys.exit(1 if failed else 0)
