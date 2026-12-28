#!/usr/bin/env python3
"""When somebody made commits, from outside: tests/activity/run.py [binary] [name...]

The real git pushes over HTTP. What the server counted is compared with what `git log` says, counted
again here in Python: after pushes, forced pushes, changes of the default branch, deletion, a start with
a database from before there were counts, and `kill -9` at random moments of pushes.

BLOOD_SOURCE_TEST_SECONDS    how long the server is killed, 25 by default
BLOOD_SOURCE_TEST_SEED       repeat the choices of an earlier run. Its timing cannot be repeated
"""

import collections
import contextlib
import datetime
import json
import os
import random
import signal
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import older  # noqa: E402
from accounts import run as accounts  # noqa: E402
from git.world import World, processes  # noqa: E402
from programs import helper  # noqa: E402

SECONDS = float(os.environ.get("BLOOD_SOURCE_TEST_SECONDS", "25"))
SEED = int(os.environ.get("BLOOD_SOURCE_TEST_SEED", random.randrange(1 << 32)))
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
EPOCH = datetime.date(1970, 1, 1)
TODAY = datetime.datetime.now(datetime.timezone.utc).date()
COUNTS = """SELECT a.address_key, c.day, c.commits FROM commit_counts c JOIN commit_addresses a ON a.id = c.address_id
            JOIN commit_tallies t ON t.id = c.tally_id WHERE t.repository_id = ?"""


def noon(day):
    return (day - EPOCH).days * 86400 + 43200


def from_git(world, repository, commit):
    """How many commits each address made on each day, as Git and Python say."""
    out = world.git(None, f"--git-dir={world.directory(repository)}", "log", "--format=%at %ad%x09%ae", "--date=format:%z", commit).stdout
    counts = collections.Counter()
    for line in out.splitlines():
        date, address = line.split("\t", 1)
        seconds, zone = date.split(" ")
        minutes = int(zone[0] + "1") * (int(zone[1:3]) * 60 + int(zone[3:5]))
        days = (int(seconds) + (minutes if abs(minutes) < 1440 else 0) * 60) // 86400
        if int(seconds) <= 0 or days < 0 or days > (datetime.date(2099, 12, 31) - EPOCH).days:
            continue
        counts[address.lower(), int((EPOCH + datetime.timedelta(days)).strftime("%Y%m%d"))] += 1
    return counts


class Case(accounts.Case):
    def setUp(self):
        super().setUp()
        self.w = World(self.dir, ssh=False)
        self.addCleanup(self.w.close)
        self.here = self.w.work / "here"
        self.w.git(None, "init", "-q", "-b", "main", self.here)
        self.w.git(None, "hash-object", "-t", "tree", "-w", "/dev/null", cwd=self.here)
        self.made = 0

    def commit(self, parent=None, day=TODAY, email="ada@example.org", zone="+0000", seconds=None):
        """A commit that no branch leads to yet."""
        self.made += 1
        words = ["commit-tree", *(["-p", parent] if parent else []), "-m", f"commit {self.made}", EMPTY_TREE]
        when = noon(day) if seconds is None else seconds
        return self.w.git(None, *words, cwd=self.here, GIT_AUTHOR_EMAIL=email, GIT_AUTHOR_DATE=f"@{when} {zone}").stdout.strip()

    def push(self, name, commit, branch="main", who="ada"):
        self.w.git(who, "push", "-q", "--force", self.w.url(name, who, "http"), f"{commit}:refs/heads/{branch}", cwd=self.here)

    def right(self, repository):
        """What is counted of a repository is what Git has on the default branch."""
        tip = self.w.query("""SELECT f.target FROM repositories r JOIN refs f ON f.repository_id = r.id AND f.name = 'refs/heads/' || r.default_branch
                              WHERE r.id = ?""", repository)
        counted = self.w.query("SELECT counted_to FROM commit_tallies WHERE repository_id = ?", repository)
        return tip == counted and self.counted(repository) == (from_git(self.w, repository, tip[0][0]) if tip else {})

    def counted(self, repository):
        return {(address, day): n for address, day, n in self.w.query(COUNTS, repository)}

    def wait(self, *repositories, seconds=20):
        """Until everything is counted. Answers how long that took."""
        began = time.monotonic()
        while not all(self.right(r) for r in repositories):
            if time.monotonic() >= began + seconds:
                self.fail(f"seed {SEED}, waiting for {repositories}: {self.w.server.state()}")
            time.sleep(0.05)
        return time.monotonic() - began

    def activity(self, account, who=None, query="", want=200):
        headers = {"Authorization": "token " + self.w.tokens[who]} if who else {}
        status, text, _ = self.w.raw("GET", f"/api/blood-source/v1/accounts/{account}/activity{query}", **headers)
        self.assertEqual(status, want, text)
        return json.loads(text)

    def run_activity(self, *words, code=0):
        r = subprocess.run([str(accounts.BINARY), "activity", "rebuild", *words, "--data", str(self.w.data)], env={"PATH": os.environ["PATH"]},
                           capture_output=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, code, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def change(self, statement):
        """Changes the database while no server runs."""
        db = sqlite3.connect(self.w.data / "blood-source.db", isolation_level=None)
        try:
            db.executescript(statement)
        finally:
            db.close()


class Numbers(Case):
    def test_answers(self):
        # The default interval ends today. Keep the server at noon UTC even across midnight.
        self.w.binary = Path(helper("test_server"))
        clock = self.dir / "clock"
        clock.write_text(f"={noon(TODAY) * 1000}")
        self.w.start(BS_TEST_CLOCK=str(clock))
        r = self.w.create("site", who="ada", private=False)["id"]
        yesterday, old = TODAY - datetime.timedelta(1), datetime.date(2020, 2, 29)
        tip = self.commit(day=old)
        for more in [dict(day=yesterday), dict(day=yesterday, email="ADA@Example.org"), {}, dict(email="bob@example.org"), dict(email="ada@noreply.127.0.0.1"),
                     dict(seconds=0), dict(seconds=1), dict(seconds=253402300799), dict(seconds=4102444800), dict(day=old, zone="+9959"),
                     dict(seconds=noon(old) + 43199, zone="-0100"), dict(seconds=noon(old) + 43199, zone="+0100"), dict(email=""), dict(email="ä\t'\"@x")]:
            tip = self.commit(tip, **more)
        self.push("ada/site", tip)
        self.assertLess(self.wait(r), 5)
        days = [{"date": str(yesterday), "commits": 2}, {"date": str(TODAY), "commits": 2}]
        years = sorted({TODAY.year, yesterday.year, 2020, 1970}, reverse=True)
        self.assertEqual(self.activity("ada"), {
            "account": "ada", "from": str(TODAY - datetime.timedelta(370)), "to": str(TODAY), "year": None, "days": days, "total": 4,
            "longest_streak": {"days": 2, "from": str(yesterday), "to": str(TODAY)}, "years": years})
        # The one with +0100 was made on the day after.
        self.assertEqual(self.activity("ada", query="?year=2020"), {
            "account": "ada", "from": "2020-01-01", "to": "2020-12-31", "year": 2020, "total": 4, "years": years,
            "days": [{"date": "2020-02-29", "commits": 3}, {"date": "2020-03-01", "commits": 1}],
            "longest_streak": {"days": 2, "from": "2020-02-29", "to": "2020-03-01"}})
        self.assertEqual(self.activity("ada", query="?day=2020-02-29"), {
            "account": "ada", "day": "2020-02-29", "total": 3, "more": False,
            "repositories": [{"owner": "ada", "name": "site", "full_name": "ada/site", "private": False, "commits": 3}]})
        self.assertEqual(self.activity("bob")["total"], 1)
        for wrong in ("?year=1969", "?year=2100", "?year=", "?year=x", "?day=2021-02-29", "?day=yesterday", "?year=2020&day=2020-02-29"):
            self.activity("ada", query=wrong, want=422)
        self.activity("nobody", want=404)
        self.assertEqual(self.w.ask("ada", "GET", "users/ada/heatmap"), [{"timestamp": noon(yesterday), "contributions": 2}, {"timestamp": noon(TODAY), "contributions": 2}])
        # An address counts as soon as it is confirmed, also for the past.
        self.w.ask("bob", "POST", "user/emails", {"emails": ["second@example.org"]}, 201)
        self.push("ada/site", self.commit(tip, day=old, email="Second@example.org"))
        self.wait(r)
        self.assertEqual(self.activity("bob", query="?year=2020")["total"], 0)
        self.w.admin("person", "verify-email", "bob", "second@example.org")
        self.assertEqual(self.activity("bob", query="?year=2020")["total"], 1)
        self.assertEqual(self.w.server.problems(), [])

    def test_private_work_is_for_those_who_see_it(self):
        self.w.add_person("eve")
        self.w.start()
        self.w.ask("bob", "POST", "orgs", {"username": "acme"}, 201)
        open_, closed = self.w.create("open", private=False)["id"], self.w.create("closed")["id"]
        shared = self.w.ask("bob", "POST", "orgs/acme/repos", {"name": "shared", "private": True}, 201)["id"]
        for n, name in enumerate(("bob/open", "bob/closed", "acme/shared")):
            tip = None
            for _ in range(10**n):
                tip = self.commit(tip, email="bob@example.org")
            self.push(name, tip, who="bob")
        self.wait(open_, closed, shared, seconds=30)
        self.assertEqual([self.activity("bob", who)["total"] for who in (None, "eve", "bob", "ada")], [1, 1, 111, 111])
        self.assertEqual([self.activity("acme", who)["total"] for who in (None, "eve", "bob")], [0, 0, 100])
        stranger = self.activity("bob", query=f"?day={TODAY}")
        self.assertEqual((stranger["total"], [r["full_name"] for r in stranger["repositories"]], stranger["more"]), (1, ["bob/open"], False))
        self.assertEqual([r["full_name"] for r in self.activity("bob", "bob", f"?day={TODAY}")["repositories"]], ["acme/shared", "bob/closed", "bob/open"])
        # A right that is given counts at once.
        self.w.ask("bob", "PUT", "repos/bob/closed/collaborators/eve", {"permission": "read"}, 204)
        self.assertEqual(self.activity("bob", "eve")["total"], 11)
        # A token has to be allowed to read repositories, and is told so.
        self.w.tokens["narrow"] = self.w.admin("token", "create", "bob", "--name", "n", "--scopes", "read:user")
        self.assertIn("read:repository", self.activity("bob", "narrow", want=403)["message"])

    def test_branches_and_deletion(self):
        self.w.start()
        r = self.w.create("site", who="ada")["id"]
        one = self.commit(day=TODAY - datetime.timedelta(9))
        two, side = self.commit(one), self.commit(one, email="bob@example.org")
        self.push("ada/site", two)
        self.wait(r)
        self.push("ada/site", side, "next")
        self.push("ada/site", side)
        self.wait(r)
        self.assertEqual(self.activity("ada", "ada")["total"], 1)
        self.push("ada/site", self.commit(two), "next")
        self.w.ask("ada", "PATCH", "repos/ada/site", {"default_branch": "next"})
        self.wait(r)
        self.assertEqual(self.activity("ada", "ada")["total"], 3)
        self.w.ask("ada", "PATCH", "repos/ada/site", {"name": "renamed"})
        self.w.ask("ada", "DELETE", "repos/ada/renamed")
        self.assertEqual(self.activity("ada", "ada")["total"], 0)
        status, text, _ = self.w.raw("POST", f"/api/blood-source/v1/deleted-repositories/{r}/undelete", "{}", Authorization="token " + self.w.tokens["ada"])
        self.assertLess(status, 300, text)
        self.wait(r)
        self.assertEqual(self.activity("ada", "ada")["total"], 3)
        self.assertEqual(self.w.server.problems(), [])


class Rebuilding(Case):
    def doctor(self):
        r = subprocess.run([str(accounts.BINARY), "doctor", "--data", str(self.w.data)], env={"PATH": os.environ["PATH"]}, capture_output=True, encoding="utf-8", timeout=60)
        return r.returncode, r.stdout + r.stderr

    def test_rebuild(self):
        self.w.start()
        there = [self.w.create(name, who="ada")["id"] for name in ("one", "two")]
        for name in ("one", "two"):
            self.push(f"ada/{name}", self.commit(self.commit()))
        self.wait(*there)
        self.w.server.stop()
        self.change("UPDATE commit_counts SET commits = 77")
        self.assertIn("1 repository", self.run_activity("ada/one"))
        self.assertEqual([self.right(r) for r in there], [True, False])
        self.assertIn("no repository", self.run_activity("ada/three", code=2))

        self.w.start()
        self.assertFalse(self.right(there[1]))
        self.assertIn("2 repositories", self.run_activity())
        self.assertTrue(all(self.right(r) for r in there))
        self.assertIn("no repository", self.run_activity("ada/three", code=2))

        # One that cannot be read does not keep the others from being counted.
        where = self.w.directory(there[0])
        where.rename(self.dir / "away")
        answer = json.loads(self.run_activity("--json", code=3))
        self.assertEqual((answer["repositories"], [p["repository"] for p in answer["problems"]]), (2, ["ada/one"]))
        code, text = self.doctor()
        self.assertEqual(code, 3)
        self.assertIn("activity rebuild ada/one", text)
        (self.dir / "away").rename(where)
        self.run_activity("ada/one")
        self.assertTrue(all(self.right(r) for r in there))
        self.assertNotIn("activity rebuild", self.doctor()[1])

    def test_a_database_from_before_there_were_counts(self):
        self.w.start()
        there = [self.w.create(name, who="ada")["id"] for name in ("one", "two")]
        for name in ("one", "two"):
            self.push(f"ada/{name}", self.commit(self.commit()))
        self.w.create("empty", who="ada")
        self.w.server.stop()
        with contextlib.closing(sqlite3.connect(self.w.data / "blood-source.db", isolation_level=None)) as db:
            older.go_back(db, 3)
            db.execute("DELETE FROM event_consumers")
        self.w.start()
        self.wait(*there)
        self.w.server.stop()
        self.assertNotIn("not counted", self.doctor()[1])
        self.change("DELETE FROM commit_counts; DELETE FROM commit_tallies;")
        code, text = self.doctor()
        self.assertEqual(code, 0, text)
        self.assertIn("2 repositories are not counted yet", text)
        self.w.start()
        self.wait(*there)


class Killed(Case):
    """Three people push to two repositories, forward and forced, and change the default branch, while the
    server is killed. Whatever a killed server left counts exactly the commits up to where it says."""

    def test_kill(self):
        rng, stop, died, failed = random.Random(SEED), threading.Event(), threading.Event(), []
        self.w.start()
        there = [self.w.create(name, who="ada")["id"] for name in ("one", "two")]
        first = self.commit()
        self.push("ada/one", first)
        self.wait(there[0])
        next_tip = self.commit(first)
        self.w.kill_during_read("rev-list --no-commit-header", lambda: self.push("ada/one", next_tip))
        self.assertEqual(self.w.query("SELECT counted_to FROM commit_tallies WHERE repository_id = ?", there[0]), [(first,)])
        self.assertEqual(self.counted(there[0]), from_git(self.w, there[0], first))
        self.assertFalse(self.right(there[0]))
        self.w.start()
        self.wait(there[0], seconds=90)
        tips, lock, seen = {("one", "main"): next_tip}, threading.Lock(), collections.Counter(kills=1, behind=1, compared=1, pushes=2)

        def work(number):
            mine = random.Random(f"{SEED} {number}")
            try:
                while not stop.is_set():
                    name, branch = mine.choice(("one", "two")), mine.choice(("main", "main", f"b{number}"))
                    with lock:
                        parent = tips.get((name, branch)) if mine.random() < 0.8 else None
                        for _ in range(mine.choice((1, 1, 2, 5))):
                            parent = self.commit(parent, TODAY - datetime.timedelta(mine.randrange(5)), mine.choice(("ada@example.org", "bob@example.org")))
                        tips[name, branch] = parent
                    words = ["push", "-q", "--force", self.w.url(f"ada/{name}", "ada", "http"), f"{parent}:refs/heads/{branch}"]
                    pushed = self.w.git("ada", *words, cwd=self.here, ok=None)
                    seen["pushes"] += pushed.returncode == 0
                    if mine.random() < 0.1:
                        status, _, _ = self.w.raw("PATCH", f"/api/v1/repos/ada/{name}", json.dumps({"default_branch": branch}), Authorization="token " + self.w.tokens["ada"])
                        seen["default branches"] += status == 200
            except (OSError, accounts.http.client.HTTPException) as e:
                if not died.wait(1):
                    failed.append(repr(e))
            except Exception as e:
                failed.append(repr(e))

        end = time.monotonic() + SECONDS
        while time.monotonic() < end:
            stop.clear()
            died.clear()
            people = [threading.Thread(target=work, args=(n,)) for n in range(3)]
            for p in people:
                p.start()
            time.sleep(rng.uniform(0.2, 2.5))
            self.w.server.process.send_signal(signal.SIGKILL)
            died.set()
            stop.set()
            for p in people:
                p.join(60)
            self.w.server.process.wait()
            for pid in processes(self.w):
                try:
                    os.kill(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            self.assertEqual(failed, [], f"seed {SEED}")
            for repository in there:
                for (commit,) in self.w.query("SELECT counted_to FROM commit_tallies WHERE repository_id = ?", repository):
                    self.assertEqual(self.counted(repository), from_git(self.w, repository, commit), f"seed {SEED}, {commit}")
                    seen["compared"] += 1
                    seen["behind"] += not self.right(repository)
            recover = self.w.interrupted_twice("activity")
            self.w.start()
            if recover:
                self.wait(*there, seconds=120)
            seen["kills"] += 1
        # Work during which the server ended rests before it is tried again, longer each time.
        self.wait(*there, seconds=120)
        end = time.monotonic() + 20
        while self.w.query("SELECT 1 FROM commit_tallies WHERE repository_id IS NULL"):
            self.assertLess(time.monotonic(), end, "what was replaced is still there")
            time.sleep(0.1)
        # An event that brought nothing to count moves the position after the counts are right. Long before the
        # comparison of every minute, or the server slept through an event.
        end = time.monotonic() + 5
        [(last,)], position = self.w.query("SELECT MAX(id) FROM events"), None
        while position != last:
            if time.monotonic() >= end:
                self.fail(f"the last event is {last}, and it stays at {position}: {self.w.server.state()}")
            [(position,)] = self.w.query("SELECT position FROM event_consumers WHERE name = 'activity'")
            if position != last:
                time.sleep(0.01)
        self.w.server.stop()
        self.assertGreater(seen["behind"], 0, f"no kill was between a push and its count: {dict(seen)}")
        print(f"        seed {SEED}: {dict(seen)}", flush=True)


if __name__ == "__main__":
    accounts.main("__main__")
