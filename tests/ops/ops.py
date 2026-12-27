"""What the tests of backup, restore and doctor share. The writer and the checks of its data come
from tests/store/harness.py."""

import json
import os
import sqlite3
import stat
import subprocess
import sys

import harness as h


def program():
    """The path of blood-source, given as the second argument by run.py."""
    return os.path.abspath(sys.argv[2])


def command(*words):
    return [program(), *map(str, words)]


def run(*words, code=0):
    """Runs blood-source to its end and expects this exit code. Returns what it wrote."""
    done = subprocess.run(command(*words), capture_output=True, text=True, env={"PATH": os.environ["PATH"]}, timeout=60)
    assert done.returncode == code, f"{words}: exit code {done.returncode}, not {code}: {done.stdout}{done.stderr}"
    assert code not in (1, 2) or not done.stdout, f"{words} failed, and still answered {done.stdout}"
    assert "trap" not in done.stderr, done.stderr
    return done.stderr if code in (1, 2) else done.stdout


def answer(*words, code=0):
    return json.loads(run(*words, "--json", code=code))


def filled(data, rounds=30, prefix="old"):
    """A data directory with commits in it and no server. Returns what was acknowledged.

    The program makes the database. Python fills it, in one transaction, because a sync for each of
    many commits takes long and is not what these tests are about."""
    status, lines = h.run("serve", data, prefix, 1, 3)
    assert status == 0, lines[-3:]
    acked = h.acknowledged(lines)
    db = sqlite3.connect(h.database(data))
    for n in range(rounds):
        db.execute("INSERT INTO single VALUES(?)", (f"{prefix}-s{n}",))
        db.executemany("INSERT INTO part VALUES(?, ?, zeroblob(1500))", [(f"{prefix}-t{n}", part) for part in range(h.PARTS)])
        acked["S"].add(f"{prefix}-s{n}")
        acked["T"].add(f"{prefix}-t{n}")
    db.commit()
    db.close()
    return acked


def server(data, prefix, threads=4):
    """A process that writes without a pause, with the lock held as a server holds it."""
    w = h.Writer("serve", data, prefix, threads)
    w.wait_for(lambda lines: len(lines) > 20)
    return w


def finished(directory):
    """The backups that have their final name."""
    return sorted(os.path.join(directory, n) for n in os.listdir(directory) if not n.endswith(".partial"))


def partial(directory):
    return sorted(os.path.join(directory, n) for n in os.listdir(directory) if n.endswith(".partial"))


def dump(data):
    with h.copy_of(data) as db:
        h.check_sound(db)
        return list(db.iterdump())


def state(top):
    """Every path below `top` with its mode, size, time and content."""
    out = {}
    for path, dirs, files in os.walk(top):
        for name in dirs + files:
            full = os.path.join(path, name)
            st = os.lstat(full)
            out[os.path.relpath(full, top)] = (st.st_mode, st.st_mtime_ns, stat.S_ISREG(st.st_mode) and h.digest(full))
    return out
