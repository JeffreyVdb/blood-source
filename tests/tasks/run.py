#!/usr/bin/env python3
"""Tasks and schedules, from outside: tests/tasks/run.py [binary] [name...]

Builds a server with some more kinds of tasks and a clock that a file sets
(server/src/tasks/testing/task_server.blood), kills it while it works, and compares what it did with what
was committed. The commands and the API are tested with the real binary.

BLOOD_SOURCE_TASK_SERVER     a built bs.testing.task_server to use instead of building one
BLOOD_SOURCE_TEST_SECONDS    how long the server is killed at random, 25 by default
BLOOD_SOURCE_TEST_SEED       repeat the choices of an earlier run. Its timing cannot be repeated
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
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SECONDS = float(os.environ.get("BLOOD_SOURCE_TEST_SECONDS", "25"))
SEED = int(os.environ.get("BLOOD_SOURCE_TEST_SEED", random.randrange(1 << 32)))
HOUR = 3_600_000
DAY = 24 * HOUR
BINARY = TASK_SERVER = ""


def build():
    path = ROOT / "build" / "task_server"
    # A store of its own, so that it can be built beside the other programs.
    store = ROOT / "build" / "db" / "task_server"
    store.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["blood", "--db", store, "build", "bs.testing.task_server.main", "-o", path], cwd=ROOT, check=True)
    return str(path)


class World:
    """A data directory, the server on it, and what its tasks said."""

    def __init__(self, top, program=None):
        self.top, self.data, self.said = Path(top), Path(top) / "data", Path(top) / "said"
        self.clock, self.log = self.top / "clock", self.top / "log"
        self.program = program or TASK_SERVER
        self.process = None
        self.clock.write_text("0")

    def start(self, ready=True):
        # What a server that is gone said last must not run into the next line.
        with self.said.open("ab") as out, self.log.open("ab") as log:
            out.write(b"start\n")
            out.flush()
            at = log.tell()
            self.process = subprocess.Popen([self.program, "serve", "--data", self.data, "--listen", "127.0.0.1:0", "--log-format", "json", "--log-level", "debug"],
                                            env={"PATH": os.environ["PATH"], "BLOOD_SOURCE_TEST_CLOCK": str(self.clock)}, stdin=subprocess.DEVNULL, stdout=out, stderr=log)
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

    def errors(self):
        return [line for line in self.log.read_text().splitlines() if '"level":"error"' in line]

    def check_sound(self):
        assert self.query("PRAGMA integrity_check") == [("ok",)]
        assert self.query("PRAGMA foreign_key_check") == []


def wait(until, seconds=20, what=lambda: ""):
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


def finish_marks(world):
    """The last start: nothing new comes, and what is left is done."""
    world.change("DELETE FROM tasks WHERE kind = 'test.feed'")
    world.start()
    wait(lambda: not world.query("SELECT 1 FROM tasks"), what=lambda: world.query("SELECT * FROM tasks"))
    assert world.stop()[0] == 0
    world.check_sound()
    assert not world.errors(), world.errors()[:3]
    return check_marks(world)


# The tests


def test_random_kills(world):
    """kill -9 at random moments, while tasks are added all the time, also for work that runs."""
    choose = random.Random(SEED)
    world.make()
    world.add("test.feed")
    kills, states = 0, collections.Counter()
    end = time.monotonic() + SECONDS
    while time.monotonic() < end:
        world.start(ready=choose.random() < 0.8)
        time.sleep(choose.uniform(0, 0.7))
        world.kill()
        kills += 1
        for state, again, n in world.query("SELECT state, again_at IS NOT NULL, count(*) FROM tasks WHERE kind = 'test.mark' GROUP BY 1, 2"):
            states[state + (" and wanted again" if again else "")] += n
    added, done = finish_marks(world)
    assert kills >= SECONDS / 3 and states["running"] and states["running and wanted again"], (kills, states)
    return f"{kills} kills, {added} tasks asked for, {done} times done; found after the kills: {dict(states)}"


def test_kills_at_each_step(world):
    """Right after the claim, in the middle, and when the work is done but not written down."""
    world.make()
    world.add("test.slow", "6")
    for n, line in enumerate(["slow begins at 0, try 1", "slow step 3", "slow done"]):
        world.start(ready=False)
        wait(lambda: line in world.lines())
        world.kill()
        state, attempts, step, _ = world.task("test.slow")
        assert (state, attempts) == ("running", n + 1), (state, attempts)
        # A step is kept before its line is written.
        assert int(step or 0) in ((0, 1), (3, 4), (6,))[n], (line, step)
    world.start()
    wait(lambda: world.task("test.slow") is None)
    begins = [line for line in world.lines() if line.startswith("slow begins")]
    assert re.fullmatch(r"slow begins at 0, try 1\|slow begins at [01], try 2\|slow begins at [34], try 3\|slow begins at 6, try 4", "|".join(begins)), begins
    assert world.lines().count("slow done") == 2
    assert world.stop()[0] == 0


def test_a_task_that_ends_the_server(world):
    """It gets its tries and no more. Then the server stays up."""
    world.make()
    world.add("test.crash")
    for n in range(3):
        world.start(ready=False)
        assert world.process.wait(30) != 0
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
    longest = 0
    for n in range(5):
        world.start()
        time.sleep(0.3 + n / 10)
        code, seconds = world.stop()
        assert code == 0 and seconds < 2, (code, seconds)
        longest = max(longest, seconds)
        state, attempts, step, _ = world.task("test.slow")
        assert (state, attempts) == ("waiting", 0) and int(step) > n, (state, attempts, step)
    assert all(line.endswith("try 1") for life in world.lives("slow") for line in life if "begins" in line)
    # An idle one too: its threads sleep for up to a minute.
    world.change("DELETE FROM tasks")
    world.start()
    time.sleep(2)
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

    world.make()
    # A second start within the hour.
    world.start()
    time.sleep(1)
    assert ran() == {"test.hourly": 1}, ran()
    world.stop()
    for ahead, wanted in [(HOUR + 1000, (2, 0)), (10 * DAY, (3, 1)), (10 * DAY + 60_000, (3, 1)), (11 * DAY + 2000, (4, 2))]:
        world.clock.write_text(str(ahead))
        world.start()
        wait(lambda: (ran()["test.hourly"], ran()["test.nightly"]) == wanted and not world.query("SELECT 1 FROM tasks"), what=ran)
        time.sleep(0.3)
        assert (ran()["test.hourly"], ran()["test.nightly"]) == wanted, ran()
        assert world.stop()[0] == 0
    # The clock was wrong and is set right.
    world.clock.write_text("0")
    now = time.time() * 1000
    world.start()
    latest = world.query("SELECT max(next_at) FROM schedules WHERE kind LIKE '%hourly' OR kind = 'cleanup'")[0][0]
    assert latest <= now + HOUR + 60_000, latest - now
    assert world.stop()[0] == 0


def test_a_clock_that_jumps_ahead(world):
    """While the server runs. It looks once a minute."""
    world.make()
    world.start()
    world.clock.write_text(str(HOUR + 5000))
    seconds = wait(lambda: repeated(world)["test.hourly"] == 2, seconds=65)
    assert world.stop()[0] == 0
    return f"noticed after {seconds:.0f} s"


def test_a_clock_that_jumps_back(world):
    def next_at():
        return world.query("SELECT next_at FROM schedules WHERE kind = 'test.hourly'")[0][0]

    world.clock.write_text(str(30 * DAY))
    world.make()
    world.start()
    assert next_at() > time.time() * 1000 + 29 * DAY
    world.clock.write_text("0")
    seconds = wait(lambda: next_at() <= time.time() * 1000 + HOUR + 1000, seconds=65)
    assert world.stop()[0] == 0
    return f"noticed after {seconds:.0f} s"


TESTS = [value for name, value in list(globals().items()) if name.startswith("test_")]


def run(test):
    top = tempfile.mkdtemp(prefix="blood-source-tasks-")
    world = World(top)
    began = time.monotonic()
    try:
        note = test(world) or ""
        ok = True
    except Exception:
        note, ok = traceback.format_exc() + "".join(world.log.read_text().splitlines(True)[-15:] if world.log.exists() else []), False
    finally:
        world.close()
        shutil.rmtree(top, ignore_errors=True)
    return ok, f"{'ok    ' if ok else 'FAILED'}  {test.__name__} ({time.monotonic() - began:.1f} s) {note}"


def main():
    global BINARY, TASK_SERVER
    if len(sys.argv) < 2 or not os.path.isfile(sys.argv[1]):
        sys.exit(__doc__)
    BINARY = os.path.abspath(sys.argv[1])
    TASK_SERVER = os.path.abspath(os.environ.get("BLOOD_SOURCE_TASK_SERVER") or build())
    tests = [t for t in TESTS if len(sys.argv) == 2 or any(word in t.__name__ for word in sys.argv[2:])]
    print(f"seed {SEED}, {SECONDS:g} seconds of random kills", flush=True)
    failed = not tests
    # They mostly wait.
    with concurrent.futures.ThreadPoolExecutor(len(TESTS)) as pool:
        for job in concurrent.futures.as_completed([pool.submit(run, t) for t in tests]):
            ok, text = job.result()
            print(text, flush=True)
            failed = failed or not ok
    if failed:
        sys.exit(f"FAILED. Repeat with BLOOD_SOURCE_TEST_SEED={SEED}")


if __name__ == "__main__":
    main()
