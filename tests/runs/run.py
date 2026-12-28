#!/usr/bin/env python3
"""What Actions make of pushes, with the real git and kills at random: tests/runs/run.py [binary] [name...]

There is no runner here. Jobs whose `if` is false end without one, so whole runs can be seen from the
event to the last check. Python's standard library and git only.

BLOOD_SOURCE_TEST_SECONDS    how long the server is killed at random, 25 by default
BLOOD_SOURCE_TEST_SEED       repeat the choices of an earlier run. Its timing cannot be repeated
"""

import os
import random
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from git.world import World  # noqa: E402

SECONDS = float(os.environ.get("BLOOD_SOURCE_TEST_SECONDS", "25"))
SEED = int(os.environ.get("BLOOD_SOURCE_TEST_SEED", random.randrange(1 << 32)))
WAITS = """name: CI
on: [push, pull_request]
jobs:
  build:
    runs-on: linux
    strategy: {matrix: {x: [1, 2]}}
    steps: [{run: make}]
  after:
    needs: build
    runs-on: linux
    steps: [{run: make}]
"""
# Each run ends by itself. The group keeps later pushes from replacing it.
ENDS = """name: CI
on: push
concurrency: {group: "${{ github.sha }}"}
jobs:
  a: {runs-on: linux, if: false, steps: [{run: make}]}
  b: {runs-on: linux, needs: a, if: "${{ always() && github.ref == 'nowhere' }}", steps: [{run: make}]}
"""


class Case(accounts.unittest.TestCase):
    maxDiff = None

    def world(self, workflow, people=("ada", "bob")):
        """`ada/tool` with Actions on and a workflow on `main` that nobody has pushed yet."""
        temporary = tempfile.TemporaryDirectory(prefix="bs-runs-", ignore_cleanup_errors=True)
        self.addCleanup(temporary.cleanup)
        w = World(Path(temporary.name).resolve(), people=people, ssh=False)
        self.addCleanup(w.close)
        w.start()
        w.create("tool", who="ada", private=False)
        w.server.stop()
        db = sqlite3.connect(w.data / "blood-source.db")
        with db:
            db.execute("UPDATE repositories SET has_actions = 1")
        db.close()
        w.start()
        here = w.make()
        (here / ".forgejo" / "workflows").mkdir(parents=True)
        (here / ".forgejo" / "workflows" / "ci.yml").write_text(workflow)
        w.commit(here, "with a workflow")
        return w, here

    def wait(self, w, sql, want, seconds=30):
        until = time.monotonic() + seconds
        while (got := w.query(sql)) != want:
            self.assertLess(time.monotonic(), until, f"{got}, not {want}: {w.server.problems()[-5:]}")
            time.sleep(0.05)

    def push(self, w, here, who="ada", to="ada/tool", ref="main", ok=True):
        return w.git(who, "push", "-q", w.url(to, who, "http"), f"HEAD:{ref}", cwd=here, ok=ok).returncode == 0


class Runs(Case):
    def test_a_push_makes_a_run_and_its_checks(self):
        w, here = self.world(WAITS)
        self.push(w, here)
        jobs = "SELECT j.name, j.state FROM jobs j JOIN runs r ON r.id = j.run_id WHERE r.number = {} ORDER BY place"
        self.wait(w, jobs.format(1), [("build (1)", "waiting"), ("after", "blocked"), ("build (2)", "waiting")])
        head = w.git(None, "rev-parse", "HEAD", cwd=here).stdout.strip()
        found = w.ask("bob", "GET", f"repos/ada/tool/commits/{head}/status")
        self.assertEqual(("pending", {"CI / build (1) (push)", "CI / build (2) (push)", "CI / after (push)"}), (found["state"], {s["context"] for s in found["statuses"]}))
        # The next push replaces the run, and one that says so starts none.
        w.commit(here, "more")
        self.push(w, here)
        self.wait(w, "SELECT number, state, result FROM runs ORDER BY number", [(1, "done", "cancelled"), (2, "waiting", None)])
        w.commit(here, "words only [skip ci]")
        self.push(w, here)
        self.wait(w, "SELECT position = (SELECT max(id) FROM events WHERE kind = 'push') FROM event_consumers WHERE name = 'actions'", [(1,)])
        self.assertEqual([(2,)], w.query("SELECT count(*) FROM runs"))

    def test_what_a_stranger_proposes_waits(self):
        w, here = self.world(WAITS)
        self.push(w, here)
        w.ask("bob", "POST", "repos/ada/tool/forks", {}, 202)
        (here / ".forgejo" / "workflows" / "ci.yml").write_text(WAITS.replace("make", "evil"))
        w.commit(here, "change")
        self.push(w, here, "bob", "bob/tool", "new")
        w.ask("bob", "POST", "repos/ada/tool/pulls", {"title": "Change", "head": "bob:new", "base": "main"}, 201)
        self.wait(w, "SELECT state, is_outside, approved_at IS NULL, (SELECT count(*) FROM jobs WHERE run_id = r.id) FROM runs r WHERE event = 'pull_request'", [("blocked", 1, 1, 0)])


class Kills(Case):
    def test_every_push_has_one_run_whenever_the_server_dies(self):
        print(f"BLOOD_SOURCE_TEST_SEED={SEED}", file=sys.stderr)
        dice = random.Random(SEED)
        w, here = self.world(ENDS)
        until, kills = time.monotonic() + SECONDS, 0
        while time.monotonic() < until:
            for n in range(dice.randrange(1, 4)):
                w.commit(here, f"change {kills} {n}")
                self.push(w, here)
            # Often in the middle of the steps, sometimes when all is over.
            time.sleep(dice.choice([0, 0.01, 0.03, 0.1, 0.4]) * dice.random())
            w.server.kill()
            kills += 1
            w.start()
        self.assertGreater(kills, 3)
        # Whatever is not over has a task that takes it further, so none waits for the look once a minute at what got lost.
        self.assertEqual([], w.query("SELECT id FROM runs r WHERE state <> 'done' AND NOT EXISTS (SELECT 1 FROM tasks WHERE kind = 'actions.advance' AND subject = CAST(r.id AS TEXT))"))
        # A task that the server ended in four times in a row waits 64 seconds.
        self.wait(w, "SELECT count(*) FROM runs WHERE state <> 'done'", [(0,)], 120)
        pushes = w.query("SELECT new_target FROM ref_changes ORDER BY event_id")
        self.wait(w, "SELECT commit_id FROM runs ORDER BY number", pushes, 60)
        self.wait(w, "SELECT DISTINCT state, result, attempt FROM runs", [("done", "skipped", 1)], 60)
        self.assertEqual([(len(pushes) * 2,)], w.query("SELECT count(*) FROM jobs WHERE state = 'done' AND result = 'skipped'"))
        self.assertEqual([], w.query("SELECT kind, subject FROM tasks WHERE state = 'failed'"))
        # Numbers have no gaps, and nothing of a check is left open.
        self.assertEqual([(len(pushes), len(pushes))], w.query("SELECT count(*), max(number) FROM runs"))
        self.assertEqual([(0,)], w.query("""SELECT count(*) FROM commit_statuses s WHERE state = 'pending' AND id = (SELECT max(id) FROM commit_statuses n
            WHERE n.commit_id = s.commit_id AND n.context = s.context)"""))


if __name__ == "__main__":
    accounts.main(__name__)
