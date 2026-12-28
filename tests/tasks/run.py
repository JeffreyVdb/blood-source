#!/usr/bin/env python3
"""Tasks and schedules, from outside: tests/tasks/run.py [binary] [name...]

Builds a server with some more kinds of tasks and a clock that a file sets
(server/src/testing/server.blood), kills it while it works, and compares what it did with what
was committed. The commands and the API are tested with the real binary.

BLOOD_SOURCE_TEST_PROGRAMS   the built test_programs to use instead of building it
BLOOD_SOURCE_TEST_SECONDS    how long the server is killed at random, 25 by default
BLOOD_SOURCE_TEST_SEED       repeat the choices of an earlier run. Its timing cannot be repeated
"""

import collections
import concurrent.futures
import contextlib
import json
import os
import platform
import random
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
from accounts import run as accounts  # noqa: E402
from git.world import World as GitWorld  # noqa: E402
from ages import trust_the_clock  # noqa: E402
import waiting  # noqa: E402
from programs import helper, write_program  # noqa: E402

SECONDS = float(os.environ.get("BLOOD_SOURCE_TEST_SECONDS", "25"))
SEED = int(os.environ.get("BLOOD_SOURCE_TEST_SEED", random.randrange(1 << 32)))
HOUR = 3_600_000
DAY = 24 * HOUR
BINARY = TASK_SERVER = ""


class World:
    """A data directory, the server on it, and what its tasks said."""

    def __init__(self, top, program=None):
        self.top, self.data, self.said = Path(top), Path(top) / "data", Path(top) / "said"
        self.clock, self.log = self.top / "clock", self.top / "log"
        self.program = program or TASK_SERVER
        self.process = None
        self.clock.write_text("0")

    def set_clock(self, ahead):
        temporary = self.clock.with_suffix(".new")
        temporary.write_text(str(ahead))
        temporary.replace(self.clock)

    def start(self, ready=True, hold=""):
        # What a server that is gone said last must not run into the next line.
        with self.said.open("ab") as out, self.log.open("ab") as log:
            out.write(b"start\n")
            out.flush()
            at = log.tell()
            self.process = subprocess.Popen([self.program, "serve", "--data", self.data, "--listen", "127.0.0.1:0", "--log-format", "json", "--log-level", "debug"],
                                            env={"PATH": os.environ["PATH"], "BS_TEST_CLOCK": str(self.clock), "BS_TEST_KINDS": "1",
                                                 "BS_TEST_HOLD": hold}, stdin=subprocess.DEVNULL, stdout=out, stderr=log)
        if ready:
            wait(lambda: b'"msg":"listening"' in self.log.read_bytes()[at:], what=lambda: self.log.read_text()[-2000:])

    def stop(self, how=signal.SIGTERM):
        """Answers the exit code and how long it took."""
        began = time.monotonic()
        self.process.send_signal(how)
        return self.process.wait(60), time.monotonic() - began

    def kill(self):
        self.stop(signal.SIGKILL)

    def close(self):
        if self.process and self.process.poll() is None:
            self.kill()

    def lines(self):
        """All whole lines. Only the last one can be cut off, when the server was killed."""
        return [line for line in self.said.read_text().split("\n")[:-1] if line]

    def lives(self, word):
        """The lines that begin with a word, for each start of the server."""
        out = []
        for line in self.lines():
            if line == "start":
                out.append([])
            elif line.split()[0] == word:
                out[-1].append(line)
        return out

    def query(self, sql, *values):
        db = sqlite3.connect(self.data / "blood-source.db", timeout=20)
        try:
            return db.execute(sql, values).fetchall()
        finally:
            db.close()

    def change(self, sql, *values):
        """Only while no server runs."""
        assert self.process is None or self.process.poll() is not None
        db = sqlite3.connect(self.data / "blood-source.db", isolation_level=None)
        try:
            db.execute(sql, values)
        finally:
            db.close()

    def make(self):
        """An empty database, in which the schedules have run once."""
        self.start()
        wait(lambda: "test.hourly 1" in self.lines() and not self.query("SELECT 1 FROM tasks"))
        assert self.stop()[0] == 0

    def add(self, kind, subject=""):
        """What a commit just before the end of a server leaves."""
        self.change("INSERT INTO tasks (kind, subject, due_at, created_at) VALUES (?, ?, 0, 0)", kind, subject)

    def task(self, kind):
        """State, attempts, step and reason."""
        found = self.query("SELECT state, attempts, step, last_error FROM tasks WHERE kind = ?", kind)
        return found[0] if found else None

    def command(self, *words, code=0):
        """Runs a command on this data directory. Answers its JSON, or its text if it has none."""
        done = subprocess.run([self.program, *map(str, words), "--data", str(self.data)], env={"PATH": os.environ["PATH"], "BS_TEST_CLOCK": str(self.clock), "BS_TEST_KINDS": "1"},
                              capture_output=True, encoding="utf-8", timeout=60)
        assert done.returncode == code, (words, done.returncode, done.stdout, done.stderr)
        return json.loads(done.stdout) if "--json" in words else done.stdout + done.stderr

    def errors(self):
        return [line for line in self.log.read_text().splitlines() if '"level":"error"' in line]

    def refusals(self):
        """How often a thread said that the database did not work."""
        return self.log.read_text().count('"target":"tasks","msg":"could not ')

    def check_sound(self):
        assert self.query("PRAGMA integrity_check") == [("ok",)]
        assert self.query("PRAGMA foreign_key_check") == []


def wait(until, seconds=60, what=lambda: ""):
    began = time.monotonic()
    while not until():
        assert time.monotonic() < began + seconds, f"waited in vain {what()}"
        time.sleep(0.005)
    return time.monotonic() - began


def versions(world):
    """For each subject: what was acknowledged, what was seen by work that came to its end, in order."""
    added, done = collections.defaultdict(list), collections.defaultdict(list)
    for line in world.lines():
        word, *rest = line.split()
        if word in ("added", "done"):
            (added if word == "added" else done)[rest[0]].append(int(rest[1]))
    return added, done


def check_marks(world):
    """Everything that was acknowledged was done for at least that version, and no two did the same at once."""
    added, done = versions(world)
    for subject, wanted in added.items():
        assert max(wanted) <= max(done[subject], default=0), f"subject {subject}: {max(wanted)} was committed, and {done[subject][-3:]} done"
    # What was committed and never acknowledged counts too.
    for subject, version in world.query("SELECT subject, version FROM test_wanted"):
        assert done[subject][-1] == version, (subject, version, done[subject][-3:])
    running = set()
    for line in world.lines():
        word, *rest = line.split()
        if word == "start":
            running.clear()
        elif word == "begin":
            assert rest[0] not in running, f"{rest[0]} runs twice at the same time"
            running.add(rest[0])
        elif word == "done":
            # The end is written down some milliseconds after this line, before the next one can begin.
            running.discard(rest[0])
    return sum(map(len, added.values())), sum(map(len, done.values()))


def finish_marks(world, quiet=True):
    """The last start: nothing new comes, and what is left is done."""
    world.change("DELETE FROM tasks WHERE kind = 'test.feed'")
    world.start()
    wait(lambda: not world.query("SELECT 1 FROM tasks"), what=lambda: world.query("SELECT * FROM tasks"))
    assert world.stop()[0] == 0
    world.check_sound()
    assert not quiet or not (world.errors() or world.refusals()), (world.errors()[:3], world.refusals(), world.log.read_text()[-3000:])
    return check_marks(world)


# The tests


def test_random_kills(world):
    """kill -9 at random moments, while tasks are added all the time, also for work that runs."""
    choose = random.Random(SEED)
    world.make()
    kills, ahead, states = 0, 0, collections.Counter()

    def advance():
        # Advance recovery backoff by an hour, without also starting hourly housekeeping
        # on every kill. Otherwise five interrupted cleanups correctly exhaust their tries.
        nonlocal ahead
        ahead += HOUR
        world.change("UPDATE schedules SET next_at = next_at + ?", HOUR)
        world.set_clock(ahead)

    def cut():
        nonlocal kills
        world.kill()
        kills += 1
        for state, again, n in world.query("SELECT state, again_at IS NOT NULL, count(*) FROM tasks WHERE kind = 'test.mark' GROUP BY 1, 2"):
            states[state + (" and wanted again" if again else "")] += n
        advance()

    def recover():
        # Only a start finds out what the last kill cut short, and from then on that waits.
        world.start()
        assert world.stop()[0] == 0
        advance()
        return finish_marks(world)

    world.add("test.feed")
    end = time.monotonic() + SECONDS
    while time.monotonic() < end or kills < SECONDS / 3:
        assert time.monotonic() < end + 120, (kills, states)
        world.start(ready=choose.random() < 0.8)
        time.sleep(choose.uniform(0, 0.7))
        cut()
    added, done = recover()

    # Cover both interruption points even when random kills all landed elsewhere.
    for again, name, hold in [(False, "running", "one mark"), (True, "running and wanted again", "mark again")]:
        if not states[name]:
            world.add("test.feed")
            world.start(hold=hold)
            wait(lambda: world.query("SELECT 1 FROM tasks WHERE kind = 'test.mark' AND state = 'running' AND (again_at IS NOT NULL) = ?", again))
            cut()
            assert states[name], states
            added, done = recover()
    assert kills >= SECONDS / 3 and states["running"] and states["running and wanted again"], (kills, states)
    return f"{kills} kills, {added} tasks asked for, {done} times done; found after the kills: {dict(states)}"


def test_kills_at_each_step(world):
    """Right after the claim, in the middle, and when the work is done but not written down."""
    world.make()
    world.add("test.slow", "6")
    for n, line in enumerate(["slow begins at 0, try 1", "slow step 3", "slow done"]):
        world.start(ready=False, hold=line)
        wait(lambda: line in world.lines(), seconds=90, what=lambda: (line, world.lines()[-10:]))
        world.kill()
        state, attempts, step, _ = world.task("test.slow")
        assert (state, attempts) == ("running", n + 1), (state, attempts)
        # A step is kept before its line is written.
        assert int(step or 0) == (0, 3, 6)[n], (line, step)
    world.start()
    wait(lambda: world.task("test.slow") is None)
    begins = [line for line in world.lines() if line.startswith("slow begins")]
    assert re.fullmatch(r"slow begins at 0, try 1\|slow begins at 0, try 2\|slow begins at 3, try 3\|slow begins at 6, try 4", "|".join(begins)), begins
    assert world.lines().count("slow done") == 2
    assert world.stop()[0] == 0


def test_a_task_that_ends_the_server(world):
    """It gets its tries and no more, and waits longer before each of them. In between the server is there."""
    world.make()
    world.add("test.crash")
    for n, wait_s in enumerate((0, 1, 4)):
        began = time.monotonic()
        world.start(ready=n > 0)
        if n:
            assert world.task("test.crash")[:2] == ("waiting", n)
        assert world.process.wait(30) != 0
        assert time.monotonic() - began >= wait_s, (n, time.monotonic() - began)
        assert world.task("test.crash")[:2] == ("running", n + 1)
    world.start()
    wait(lambda: world.task("test.crash")[0] == "failed")
    time.sleep(0.5)
    assert world.process.poll() is None and world.lines().count("crash 3") == 1 and "crash 4" not in world.lines()
    assert world.task("test.crash") == ("failed", 3, "", "The server ended while it did this.")
    assert any("a task failed" in line for line in world.errors()), world.errors()
    # Another start does not begin it again.
    assert world.stop()[0] == 0
    world.start()
    time.sleep(0.5)
    assert world.stop()[0] == 0 and "crash 4" not in world.lines()


def deadly_git(top, repository):
    """A Git that ends the server whenever it is to look into one repository, while the file `deadly` is there."""
    write_program(top / "git", f"""#!/bin/sh
if [ -e '{top}/deadly' ]; then
    case "$*" in *{repository}*) kill -9 $PPID; exit 1;; esac
fi
exec {shutil.which("git")} "$@"
""")
    return top / "git"


def test_a_repository_that_ends_the_server(world):
    """Whatever the server does with it by itself after a start: each of that is left out after a few times."""
    accounts.BINARY = Path(BINARY)
    w = GitWorld(world.top, people=("ada", "bob"), ssh=False)
    text = w.config.read_text()
    try:
        w.start()
        w.create("good")
        w.create("bad")
        w.ask("bob", "POST", "repos/bob/good/issues", {"title": "one"}, 201)
        w.ask("bob", "POST", "user/hooks", {"type": "gitea", "config": {"url": "https://hooks.example.org/", "content_type": "json"}, "events": ["push"], "active": True}, 201)
        here = w.make("here", commits=2)
        for name in ("bad", "good"):
            w.git("bob", "push", "-q", w.url(f"bob/{name}", "bob", "http"), "main", cwd=here)
        assert w.server.stop() == 0
        [(key,)] = w.query("SELECT storage_key FROM repositories WHERE name = 'bad'")
        w.config.write_text(text + f'\n[git]\nprogram = "{deadly_git(world.top, key)}"\n')
        # As if all of it was still to be done when the server ended.
        db = sqlite3.connect(w.data / "blood-source.db", isolation_level=None)
        for change in ("UPDATE event_consumers SET position = 0", "DELETE FROM webhook_deliveries", "DELETE FROM commit_counts", "DELETE FROM commit_tallies",
                       "UPDATE pushes SET state = 'open' WHERE repository_id = (SELECT id FROM repositories WHERE name = 'bad')"):
            db.execute(change)
        db.close()
        (world.top / "deadly").touch()
        ends, began, longest = 0, time.monotonic(), 0
        while longest < 25:
            assert ends < 40 and time.monotonic() < began + 200, (ends, w.query("SELECT * FROM careful_steps"))
            up = time.monotonic()
            try:
                w.start()
                while time.monotonic() < up + 25 and w.server.process.poll() is None:
                    time.sleep(0.05)
            except AssertionError:
                assert w.server.process.poll() is not None
            longest = time.monotonic() - up
            ends += w.server.process.poll() is not None
        assert ends >= 4, ends
        # The other repository has everything it should have.
        assert w.raw("GET", "/healthz")[0] == 200
        w.git("bob", "clone", "-q", w.url("bob/good", "bob", "http"), w.work / "clone")
        [(good,)] = w.query("SELECT id FROM repositories WHERE name = 'good'")
        assert w.query("SELECT count(*) FROM webhook_deliveries") == [(1,)], w.query("SELECT * FROM webhook_deliveries")
        assert (good,) in w.query("SELECT repository_id FROM commit_tallies")
        left = {name for name, _ in w.query("SELECT DISTINCT name, 1 FROM careful_steps")}
        # And once its cause is gone, so does this one.
        (world.top / "deadly").unlink()
        w.git("bob", "clone", "-q", w.url("bob/bad", "bob", "http"), w.work / "clone2")
        assert w.server.stop() == 0
        return f"the server ended {ends} times in {time.monotonic() - began:.0f} s, left out: {sorted(left)}"
    finally:
        w.close()


def test_tries(world):
    world.make()
    world.add("test.third")
    world.add("test.never")
    world.start()
    wait(lambda: world.task("test.third") is None and world.task("test.never")[0] == "failed")
    assert [line for line in world.lines() if line.startswith("third")] == ["third 1", "third 2", "third 3"]
    assert [line for line in world.lines() if line.startswith("never")] == ["never 1", "never 2"]
    assert world.task("test.never") == ("failed", 2, "", "It never works.")
    assert world.stop()[0] == 0


def test_stopping(world):
    """A server that is told to stop ends soon. What it was doing waits, and that was no try."""
    world.make()
    world.add("test.slow", "600")
    world.add("test.feed")
    longest, before = 0, 0
    for _ in range(5):
        world.start()
        wait(lambda: int(world.task("test.slow")[2] or 0) > before, what=lambda: world.task("test.slow"))
        code, seconds = world.stop()
        assert code == 0 and seconds < 2, (code, seconds)
        longest = max(longest, seconds)
        state, attempts, step, _ = world.task("test.slow")
        # Each start saved another step. A stop never counts as a failed try.
        assert (state, attempts) == ("waiting", 0) and int(step or 0) > before, (state, attempts, step, before)
        before = int(step or 0)
    assert before > 0
    assert all(line.endswith("try 1") for life in world.lives("slow") for line in life if "begins" in line)
    # An idle one too: its threads sleep for up to a minute.
    world.change("DELETE FROM tasks")
    world.add("test.slow", "0")
    world.start()
    wait(lambda: "slow done" in world.lines() and not world.query("SELECT 1 FROM tasks"))
    code, seconds = world.stop()
    assert code == 0 and seconds < 1, (code, seconds)
    return f"at most {longest:.2f} s at work, {seconds:.2f} s idle"


def repeated(world):
    """How often each kind that repeats was done."""
    return collections.Counter(line.split()[0] for line in world.lines() if line.startswith("test."))


def test_schedules(world):
    """What was missed runs once, however long the server was off."""

    def ran():
        return repeated(world)

    # Start the test clock at the next 12:00 UTC so advancing by an hour never crosses
    # test.nightly (02:30 UTC) regardless of the host's wall-clock time of day.
    now_ms = int(time.time() * 1000)
    base = ((now_ms + 12 * HOUR) // DAY) * DAY + 12 * HOUR - now_ms
    world.set_clock(base)
    world.make()
    # A second start within the hour. Prove the worker has run even if nothing is due.
    world.add("test.slow", "1")
    world.start()
    wait(lambda: "slow done" in world.lines() and not world.query("SELECT 1 FROM tasks"))
    assert world.stop()[0] == 0
    assert ran() == {"test.hourly": 1}, ran()
    for ahead, wanted in [(HOUR + 1000, (2, 0)), (10 * DAY, (3, 1)), (10 * DAY + 60_000, (3, 1)), (11 * DAY + 2000, (4, 2))]:
        world.set_clock(base + ahead)
        world.start()
        wait(lambda: (ran()["test.hourly"], ran()["test.nightly"]) == wanted and not world.query("SELECT 1 FROM tasks"), what=ran)
        assert world.stop()[0] == 0
        assert (ran()["test.hourly"], ran()["test.nightly"]) == wanted, ran()
    # The clock was wrong and is set right.
    world.set_clock(0)
    now = time.time() * 1000
    world.start()
    latest = world.query("SELECT max(next_at) FROM schedules WHERE kind LIKE '%hourly' OR kind = 'cleanup'")[0][0]
    assert latest <= now + HOUR + 60_000, latest - now
    assert world.stop()[0] == 0


def test_a_clock_that_jumps_ahead(world):
    """While the server runs. It looks once a minute."""
    world.make()
    world.start()
    world.set_clock(HOUR + 5000)
    seconds = wait(lambda: repeated(world)["test.hourly"] == 2, seconds=65)
    assert world.stop()[0] == 0
    return f"noticed after {seconds:.0f} s"


def test_a_clock_that_creeps_ahead(world):
    """Four minutes, and four more, while the server runs. None of them is a jump, and both together are."""
    def one(what, table):
        return world.query(f"SELECT {what} FROM {table}")[0][0]

    world.make()
    world.start()
    trust_the_clock(world.data)
    minutes = 60_000
    world.set_clock(4 * minutes)
    # It has looked once what this says is due by the new clock.
    wait(lambda: one("next_at", "schedules WHERE kind = 'actions.deadlines'") > time.time() * 1000 + 3 * minutes, seconds=65)
    assert one("settled_at", "clock") == 0
    world.set_clock(8 * minutes)
    wait(lambda: one("settled_at", "clock") > time.time() * 1000 + 7 * minutes, seconds=65)
    assert world.stop()[0] == 0


def test_a_clock_that_jumps_back(world):
    def next_at():
        return world.query("SELECT next_at FROM schedules WHERE kind = 'test.hourly'")[0][0]

    world.set_clock(30 * DAY)
    world.make()
    world.start()
    assert next_at() > time.time() * 1000 + 29 * DAY
    world.set_clock(0)
    seconds = wait(lambda: next_at() <= time.time() * 1000 + HOUR + 1000, seconds=65)
    assert world.stop()[0] == 0
    return f"noticed after {seconds:.0f} s"


def test_commands(world):
    """With a server and without one."""
    world.make()
    world.add("test.never")
    world.start()
    wait(lambda: world.task("test.never")[0] == "failed")
    listed = world.command("tasks", "list", "--json")
    assert {s["kind"]: s["rule"] for s in listed["schedules"]} == {
        "actions.deadlines": "@every 1m", "attachments": "@every 1h", "cleanup": "@every 1h", "large-files": "@every 24h",
        "merge.sweep": "@every 5m", "mirror.sweep": "@every 5m", "pack-all": None, "test.hourly": "@every 1h", "test.nightly": "30 2 * * *",
    }, listed
    assert [(t["kind"], t["state"], t["last_error"]) for t in listed["tasks"]] == [("test.never", "failed", "It never works.")]
    number = listed["tasks"][0]["id"]
    assert "It never works." in world.command("tasks", "list", "--failed") and "tasks run" in world.command("tasks", "show", number)
    found = [f for f in world.command("doctor", "--json", code=3)["findings"] if f["check"] == "tasks"]
    assert len(found) == 1 and found[0]["level"] == "problem" and "test.never failed after 2 tries" in found[0]["what"], found
    # All its tries again.
    assert "begins now" in world.command("tasks", "run", number)
    wait(lambda: sum(line.startswith("never") for line in world.lines()) == 4 and world.task("test.never")[0] == "failed")
    began = time.monotonic()
    assert world.command("tasks", "run", "test.hourly", "--json")["task"]["kind"] == "test.hourly"
    wait(lambda: repeated(world)["test.hourly"] == 2)
    quick = time.monotonic() - began
    for wrong in ("nothing", "test.never", "99999"):
        assert "no task" in world.command("tasks", "run", wrong, code=2)
    assert world.stop()[0] == 0
    # The next server does it.
    asked = world.command("tasks", "run", "test.hourly", "--json")
    assert asked["task"]["state"] == "waiting" and not asked["server_runs"]
    assert "No server runs" in world.command("tasks", "run", "test.hourly")
    world.start()
    wait(lambda: repeated(world)["test.hourly"] == 3 and world.task("test.hourly") is None)
    assert world.stop()[0] == 0
    return f"from the command to the end of the task {quick * 1000:.0f} ms"


def test_the_release(world):
    """The program that people get has none of the kinds for tests."""
    assert b"test.crash" in Path(TASK_SERVER).read_bytes() and b"test.crash" not in Path(BINARY).read_bytes()
    world.program = BINARY
    world.start()
    wait(lambda: world.query("SELECT runs FROM schedules WHERE kind = 'cleanup'") == [(1,)])
    assert [s["kind"] for s in world.command("tasks", "list", "--json")["schedules"]] == ["actions.deadlines", "attachments", "cleanup", "large-files", "merge.sweep", "mirror.sweep", "pack-all"]
    assert world.command("doctor", "--json")["ok"]
    assert world.stop()[0] == 0


IOPRIO_GET = {"x86_64": 252, "aarch64": 31}[platform.machine()]


def measure_git(top):
    """Record the priorities Git inherits. The server lowers them after spawning the child,
    before writing or closing its input. Wait for that handoff without consuming a byte."""
    program = top / "measure-git"
    write_program(program, f"""#!{sys.executable}
import os
import sys

for word in ("pack-objects", "upload-pack"):
    if word in sys.argv:
        import ctypes
        import select
        if word == "pack-objects":
            assert select.select([0], [], [], 30)[0]
        io = ctypes.CDLL(None).syscall({IOPRIO_GET}, 1, 0)
        with open(os.path.join(os.path.dirname(__file__), word), "a") as out:
            print(os.getpriority(os.PRIO_PROCESS, 0), io >> 13, file=out)
os.execvp("git", ["git", *sys.argv[1:]])
""")
    return program


def priorities(path):
    return {tuple(map(int, line.split())) for line in path.read_text().splitlines()}


def test_packing_leaves_room_for_others(world):
    """Through the address that Forgejo has for it. Git that somebody waits for keeps its place."""
    accounts.BINARY = Path(BINARY)
    w = GitWorld(world.top, people=("ada", "bob"), ssh=False, config=f'[git]\nprogram = "{measure_git(world.top)}"\n')
    try:
        w.start()
        ids = [w.create(name, who="bob")["id"] for name in ("one", "two")]
        here = w.make("here", commits=1)
        for n in range(4):
            (here / "big").write_bytes(random.randbytes(12_000_000))
            w.git(None, "add", "big", cwd=here)
            w.git(None, "commit", "-q", "-m", f"{n}", cwd=here)
            for name in ("one", "two"):
                w.git("bob", "push", "-q", w.url(f"bob/{name}", "bob", "http"), "main", cwd=here)

        def packed():
            return w.query("SELECT count(*) FROM maintenance WHERE last_full_at IS NOT NULL AND failures = 0") == [(2,)]

        def runs():
            return w.ask("ada", "GET", "admin/cron")[0]["exec_times"]

        assert w.ask("ada", "GET", "admin/cron")[0] == {"name": "git_gc_repos", "schedule": "", "next": "0001-01-01T00:00:00Z", "prev": "0001-01-01T00:00:00Z", "exec_times": 0}
        w.ask("bob", "POST", "admin/cron/git_gc_repos", want=403)
        w.ask("ada", "POST", "admin/cron/cleanup", want=404)
        w.ask("ada", "POST", "admin/cron/git_gc_repos", want=204)
        wait(packed, seconds=120)
        behind = priorities(world.top / "pack-objects")
        # The idle class is 3. A container may refuse it.
        assert behind and all(nice == 19 and io in (0, 2, 3) for nice, io in behind), behind
        wait(lambda: runs() == 1)
        w.git("bob", "clone", "-q", w.url("bob/one", "bob", "http"), w.work / "clone")
        ahead = priorities(world.top / "upload-pack")
        assert ahead and all(nice == os.getpriority(os.PRIO_PROCESS, 0) for nice, _ in ahead), ahead
        assert len(ids) == 2 and w.server.stop() == 0
        return f"nice value and class for the disk: {sorted(behind)} for packing, {sorted(ahead)} for a clone"
    finally:
        w.close()


def test_full_disk(world):
    """Nothing is lost while nothing can be written, and it goes on by itself."""
    if os.environ.get("BLOOD_SOURCE_TEST_INSIDE") != "1":
        if subprocess.run(["unshare", "-Urm", "true"], capture_output=True).returncode != 0:
            return "SKIPPED: it needs `unshare -Urm` to mount a small disk"
        done = subprocess.run(["unshare", "-Urm", sys.executable, __file__, BINARY, "test_full_disk"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8",
                              env={**os.environ, "BLOOD_SOURCE_TEST_INSIDE": "1", "BLOOD_SOURCE_TEST_PROGRAMS": TASK_SERVER, "BLOOD_SOURCE_TEST_SEED": str(SEED)}, timeout=120)
        assert done.returncode == 0, done.stdout
        return done.stdout.splitlines()[-1].split(") ", 1)[-1]
    world.data.mkdir(mode=0o700)
    subprocess.run(["mount", "-t", "tmpfs", "-o", "size=64m,mode=700", "tmpfs", world.data], check=True)
    try:
        world.make()
        world.add("test.feed")
        world.start()
        ballast = world.data / "ballast"

        def finished():
            return world.log.read_text().count('"msg":"did a task"')

        for _ in range(2):
            # After a refusal a thread rests for ten seconds, and says only once that it was refused.
            before = finished()
            wait(lambda: finished() > before + 10, seconds=30)
            refused = world.refusals()
            # Somebody who reads all the while. Without them SQLite may begin its log anew, and writes on in it.
            reader = sqlite3.connect(world.data / "blood-source.db", isolation_level=None)
            reader.execute("BEGIN")
            reader.execute("SELECT count(*) FROM tasks").fetchall()
            # The server writes too, so there is no size to ask for: write until nothing fits.
            with ballast.open("wb", buffering=0) as f, contextlib.suppress(OSError):
                while f.write(bytes(4096)):
                    pass
            # Until nothing can be committed any more.
            wait(lambda: world.refusals() > refused, what=lambda: world.log.read_text()[-3000:])
            time.sleep(1)
            assert world.process.poll() is None
            reader.close()
            ballast.unlink()
        before = finished()
        wait(lambda: finished() > before + 20, seconds=30)
        assert world.stop()[0] == 0
        added, done = finish_marks(world, quiet=False)
        return f"{added} asked for, {done} times done"
    finally:
        world.close()
        subprocess.run(["umount", "-l", world.data], check=True)


TESTS = [value for name, value in list(globals().items()) if name.startswith("test_")]


def run(test):
    directory = waiting.latency_directory() if test is test_stopping else None
    top = tempfile.mkdtemp(prefix="blood-source-tasks-", dir=directory)
    world = World(top)
    began = time.monotonic()
    try:
        note = test(world) or ""
        ok = True
    except Exception:
        log = world.log.read_text().splitlines(True)[-15:] if world.log.exists() else []
        note, ok = traceback.format_exc() + "".join(log) + waiting.state(world.data, world.process), False
    finally:
        world.close()
        shutil.rmtree(top, ignore_errors=True)
    return ok, f"{'ok    ' if ok else 'FAILED'}  {test.__name__} ({time.monotonic() - began:.1f} s) {note}"


def main():
    global BINARY, TASK_SERVER
    if len(sys.argv) < 2 or not os.path.isfile(sys.argv[1]):
        sys.exit(__doc__)
    BINARY = os.path.abspath(sys.argv[1])
    TASK_SERVER = helper("test_server")
    tests = [t for t in TESTS if len(sys.argv) == 2 or any(word in t.__name__ for word in sys.argv[2:])]
    print(f"seed {SEED}, {SECONDS:g} seconds of random kills", flush=True)
    failed = not tests
    # Start the minute-long waits first. Leave room for the servers on small machines.
    tests.sort(key=lambda t: t not in (test_stopping, test_a_clock_that_jumps_ahead, test_a_clock_that_creeps_ahead, test_a_clock_that_jumps_back))
    with concurrent.futures.ThreadPoolExecutor(min(len(TESTS), 2 * len(os.sched_getaffinity(0)))) as pool:
        for job in concurrent.futures.as_completed([pool.submit(run, t) for t in tests]):
            ok, text = job.result()
            print(text, flush=True)
            failed = failed or not ok
    if failed:
        sys.exit(f"FAILED. Repeat with BLOOD_SOURCE_TEST_SEED={SEED}")


if __name__ == "__main__":
    main()
