#!/usr/bin/env python3
"""Kill the server and its Git at random moments of merges: tests/merges/torment.py [binary]

Several people open merge requests that close an issue, push to them, and merge them in every way, also by
themselves when a check passes. In the middle of it `kill -9` hits the server alone (its Git lives on), or
processes of Git alone, or all of them. Sometimes the next start is killed too. Half of the kills wait for
the moment when a merge is written down as under way, which is the narrow part. Then the server starts
again, and right after that, before anybody asks for anything,

- a merge request is merged in the table exactly if the base branch has its commits,
- every merge that a client was told of is there, and what nobody was told of happened as a whole or not at all,
- the timeline and the events have each merge exactly once, and so does the base branch,
- the issue of a merge request is closed exactly if that is merged, once, and by whoever merged it,
- no merge is left as under way, and `git fsck --full` is clean, with refs/pull as the table says.

BLOOD_SOURCE_TEST_SECONDS    how long, 50 by default
BLOOD_SOURCE_TEST_SEED       repeat the choices of an earlier run. Its timing cannot be repeated
"""

import collections
import concurrent.futures
import http.client
import json
import os
import random
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from crash.run import end  # noqa: E402
from git.world import FORMATS, World, processes  # noqa: E402

SECONDS = float(os.environ.get("BLOOD_SOURCE_TEST_SECONDS", "50"))
SEED = int(os.environ.get("BLOOD_SOURCE_TEST_SEED", random.randrange(1 << 32)))
SIDE_BY_SIDE = 4
PEOPLE = 4
METHODS = ("merge", "rebase", "rebase-merge", "squash")
BRANCHES = ("main", "stable")


class Failed(Exception):
    """A request had no good answer."""


class Pull:
    def __init__(self, number, base, file, issue, text):
        self.number, self.base, self.file, self.issue, self.text = number, base, file, issue, text
        self.told = None  # how it was merged, if a client was told so


class Person:
    def __init__(self, torment, number):
        self.t, self.number, self.made = torment, number, 0
        self.rng = random.Random(f"{torment.seed} {number}")

    def work(self):
        while not self.t.stop.is_set():
            try:
                self.once()
            except (OSError, http.client.HTTPException, Failed) as e:
                # Also a 500, if only its Git was killed. Without a kill nothing fails.
                if not self.t.killed.wait(0.5):
                    raise AssertionError(f"failed although nothing was killed: {e!r}, {self.t.w.server.problems()[-3:]}") from e
                self.t.stop.wait()

    def ask(self, method, path, body=None, fine=()):
        status, text, _ = self.t.w.raw(method, f"/api/v1/repos/bob/tool/{path}", None if body is None else json.dumps(body), Authorization="token " + self.t.w.tokens["bob"])
        if status >= 400 and status not in fine:
            raise Failed(method, path, status, text[:300])
        # A server that stops turns people away in plain text.
        return status, json.loads(text) if text and status != 503 else None

    def once(self):
        left = [p for p in self.t.pulls if not p.told and p.number % PEOPLE == self.number]
        if left and self.rng.random() < 0.7:
            return self.merge(self.rng.choice(left))
        self.open()

    def open(self):
        """A branch with one or two commits, made by the server itself, which is quick."""
        self.made += 1
        name = f"p{self.number}-{self.made}-{self.rng.randrange(1 << 30)}"
        base = self.rng.choice((BRANCHES[0], BRANCHES[0], BRANCHES[1]))
        self.write(name, "1", {"branch": base, "new_branch": name}, "POST")
        text = "1"
        with self.t.lock:
            issue = self.t.next_issue()
        try:
            _, made = self.ask("POST", "pulls", {"title": f"Merge {name}", "head": name, "base": base, "body": f"closes #{issue}"})
        except Exception:
            # Nobody knows whether it is open. The checks look at the tables for this one.
            raise
        pull = Pull(made["number"], base, name, issue, text)
        with self.t.lock:
            self.t.pulls.append(pull)
        self.t.counts["opened"] += 1

    def write(self, name, text, more, method):
        import base64
        return self.ask(method, f"contents/{name}", {"content": base64.b64encode(text.encode()).decode(), **more})[1]

    def merge(self, pull):
        method = self.rng.choice(METHODS)
        body = {"Do": method, "delete_branch_after_merge": self.rng.random() < 0.3}
        if self.rng.random() < 0.15:
            body["merge_when_checks_succeed"] = True
        status, said = self.ask("POST", f"pulls/{pull.number}/merge", body, fine=(405, 409, 503))
        if status in (200, 201):
            pull.told = method
            self.t.counts[f"merged by {method}"] += 1
        elif status == 405:
            # A kill came between the merge and its answer, or it was found at the start.
            assert said["code"] in ("merge-request-merged",), said
            pull.told = "unknown"
        else:
            self.t.counts["somebody was faster ten times"] += 1


class Torment:
    def __init__(self, top, number):
        self.seed = f"{SEED}-{number}"
        self.rng = random.Random(self.seed)
        self.format = FORMATS[number % 2]
        top = Path(top) / str(number)
        top.mkdir()
        self.w = World(top, people=("bob",), ssh=False)
        self.counts = collections.Counter()
        self.lock, self.stop, self.killed = threading.Lock(), threading.Event(), threading.Event()
        self.pulls, self.issues = [], 0
        self.people = [Person(self, n) for n in range(PEOPLE)]
        self.checked = set()
        self.merged = 0
        self.all = [self]

    def next_issue(self):
        """An issue, as the part for issues will make it."""
        self.issues += 1
        db = sqlite3.connect(self.w.data / "blood-source.db", timeout=20)
        try:
            with db:
                [(number,)] = db.execute("INSERT INTO issue_numbers (repository_id, last) VALUES (?, 1) ON CONFLICT DO UPDATE SET last = last + 1 RETURNING last", (self.id,)).fetchall()
                db.execute("""INSERT INTO issues (repository_id, number, is_merge, title, body, author_id, created_at, updated_at)
                              VALUES (?, ?, 0, 'i', '', (SELECT id FROM accounts WHERE name = 'bob'), 1, 1)""", (self.id, number))
            return number
        finally:
            db.close()

    def run(self):
        w = self.w
        try:
            w.start()
            self.id = w.create("tool", object_format_name=self.format)["id"]
            here = w.make(format=self.format)
            w.git("bob", "push", "-q", w.url("bob/tool", "bob", "http"), "main", "main:stable", cwd=here)
            w.server.kill()
            until = time.monotonic() + SECONDS
            # A busy machine takes longer to get to as many.
            while time.monotonic() < until or (not is_enough(self.all) and time.monotonic() < until + 120):
                self.round()
            self.start()
            self.check()
            # Whatever was left open can still be merged.
            for (number,) in w.query("SELECT number FROM merge_requests JOIN issues ON id = issue_id WHERE closed_at IS NULL")[:3]:
                w.ask("bob", "POST", f"repos/bob/tool/pulls/{number}/merge", {"Do": "merge"}, 200)
            self.check()
        finally:
            w.close()
        return self.counts

    def start(self):
        server = self.w.start()
        for line in server.problems():
            assert line["msg"].startswith(("repaired the record", "the last server ended during")), f"the start had a problem: {line}"
            self.counts["changes that a start wrote down"] += line["fields"].get("missing_changes", 0)
        # A start that was cut short several times in a row leaves the repair to the background.
        until = time.monotonic() + 60
        while self.w.query("SELECT count(*) FROM careful_steps WHERE name = 'pushes'") != [(0,)]:
            assert time.monotonic() < until, self.w.query("SELECT * FROM careful_steps")
            time.sleep(0.05)

    def round(self):
        self.stop.clear()
        self.killed.clear()
        self.start()
        self.check()
        with concurrent.futures.ThreadPoolExecutor(PEOPLE) as pool:
            jobs = [pool.submit(p.work) for p in self.people]
            try:
                time.sleep(self.rng.random() * 0.5)
                for job in jobs:
                    if job.done():
                        job.result()
                self.kill()
            finally:
                self.killed.set()
                self.stop.set()
            for job in jobs:
                job.result()
        if self.rng.random() < 0.3:
            p = subprocess.Popen(self.w.command(), env={"PATH": os.environ["PATH"]}, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            time.sleep(self.rng.random() * 0.2)
            p.kill()
            p.wait()
            self.counts["kills of a start"] += 1

    def kill(self):
        kind = self.rng.choices(("server", "git", "all"), (6, 2, 3))[0]
        server = self.w.server
        if self.rng.random() < 0.6:
            self.await_intent()
        if kind == "git":
            tries = time.monotonic() + 1
            while not (found := processes(self.w)) and time.monotonic() < tries:
                time.sleep(0.002)
            self.killed.set()
            for pid in found if self.rng.random() < 0.5 else self.rng.sample(found, min(1, len(found))):
                end(pid)
            self.stop.set()
            time.sleep(self.rng.random() * 0.2)
            assert server.stop() == 0, "the server did not stop in order"
        else:
            self.killed.set()
            server.process.kill()
            if kind == "all":
                for pid in processes(self.w):
                    end(pid)
            server.process.wait()
            self.stage()
        self.counts[f"kills of {kind}"] += 1

    def await_intent(self):
        """Until a merge is under way, and then a moment that is as long as what follows takes."""
        db = sqlite3.connect(f"file:{self.w.data}/blood-source.db?mode=ro", uri=True, timeout=5, isolation_level=None)
        try:
            until = time.monotonic() + 1
            while time.monotonic() < until and db.execute("SELECT count(*) FROM merge_intents").fetchone() == (0,):
                time.sleep(0.0005)
        finally:
            db.close()
        time.sleep(self.rng.random() * 0.012)

    def stage(self):
        """How far the merges were that this kill interrupted. Looks at a copy, so that SQLite repairs nothing."""
        copy = self.w.top / "stage"
        shutil.rmtree(copy, ignore_errors=True)
        copy.mkdir()
        # Without the server, closing the connection of next_issue would write the log back and remove it meanwhile.
        with self.lock:
            for name in ("blood-source.db", "blood-source.db-wal"):
                if (self.w.data / name).exists():
                    shutil.copyfile(self.w.data / name, copy / name)
        db = sqlite3.connect(copy / "blood-source.db")
        for target, name in db.execute("SELECT merge_intents.new_target, name FROM merge_intents JOIN proposed_changes USING (push_id)").fetchall():
            moved = self.w.refs(self.id).get(name) == target
            self.counts["merges cut between Git and the record" if moved else "merges cut before Git moved the branch"] += 1
        db.close()

    def check(self):
        """Right after a start, against the tables and the files, while nobody works."""
        w, r = self.w, self.id
        assert w.query("SELECT count(*) FROM merge_intents") == [(0,)], "a merge was left as under way"
        assert w.query("SELECT count(*) FROM pushes WHERE state IN ('open', 'repaired')") == [(0,)]
        refs = w.check(r)
        self.hold(r)
        git = lambda *words: w.git(None, f"--git-dir={w.directory(r)}", *words).stdout.split()
        files = {b: set(git("ls-tree", "--name-only", refs[f"refs/heads/{b}"])) for b in BRANCHES}
        lines = {b: git("rev-list", "--first-parent", refs[f"refs/heads/{b}"]) for b in BRANCHES}
        rows = w.query("""SELECT i.number, i.id, m.base_branch, m.head_branch, m.merged_at IS NOT NULL, m.merge_commit, i.closed_at IS NOT NULL, i.body, m.merge_method, a.name
                          FROM merge_requests m JOIN issues i ON i.id = m.issue_id LEFT JOIN accounts a ON a.id = m.merged_by""")
        closed = dict(w.query("SELECT number, closed_at IS NOT NULL FROM issues WHERE is_merge = 0"))
        notes = collections.Counter(w.query("SELECT issue_id, kind FROM timeline"))
        events = collections.Counter(w.query("SELECT json_extract(detail, '$.number'), kind FROM events WHERE kind IN ('merge.merged', 'issue.closed', 'merge.opened')"))
        issues = dict(w.query("SELECT number, id FROM issues"))
        commits = collections.Counter()
        for number, id, base, head, merged, commit, is_closed, body, method, by in rows:
            assert (head in files[base]) == bool(merged), f"!{number} is {'' if merged else 'not '}merged, and {base} says something else"
            assert bool(is_closed) == bool(merged)
            assert notes[id, "merged"] == merged and events[number, "merge.merged"] == merged and events[number, "merge.opened"] == 1, f"!{number} is not there once"
            issue = int(body.split("#")[1])
            done = bool(merged) and base == "main"
            assert bool(closed[issue]) == done and notes[issues[issue], "closed"] == done and events[issue, "issue.closed"] == done, f"#{issue} of !{number}"
            if merged:
                assert commit in lines[base] and by == "bob", f"!{number}"
                commits[commit] += 1
        assert max(commits.values(), default=1) == 1
        # Each merge made one commit on the line of its base, because each branch has one.
        for base in BRANCHES:
            assert len(lines[base]) - 1 == sum(1 for row in rows if row[2] == base and row[4]), f"{base} has a commit that belongs to no merge"
        there = {row[0]: row for row in rows}
        for pull in self.pulls:
            row = there[pull.number]
            if pull.told:
                assert row[4] or w.query("SELECT count(*) FROM auto_merges WHERE issue_id = ?", row[1]) == [(1,)], f"!{pull.number} was merged, a client was told"
                assert pull.told == "unknown" or not row[4] or row[8] == pull.told or row[1] in self.checked, f"!{pull.number}"
            elif row[4]:
                self.counts["unknown, happened"] += 1
                pull.told = "unknown"
        self.merged = sum(1 for row in rows if row[4])

    def hold(self, r):
        """The task `merge.hold` writes refs that a crash cut off. Never is a row there whose commits are gone.

        A task that kills cut short waits longer each time, 16 seconds after the third (docs/BACKGROUND-WORK.md), so as long as it is
        there it can still come. Without it nobody makes them any more."""
        begun = asked = time.monotonic()
        while True:
            try:
                return self.w.pulls(r)
            except AssertionError:
                for (head,) in self.w.query("SELECT head_commit FROM merge_requests"):
                    self.w.git(None, f"--git-dir={self.w.directory(r)}", "cat-file", "-e", head)
                self.counts["refs that the thread had to make"] += 1
                task = self.w.query("SELECT state, due_at, attempts, cut_short, last_error FROM tasks WHERE kind = 'merge.hold'")
                if task and task[0][0] != "failed":
                    asked = time.monotonic()
                if time.monotonic() > min(asked + 10, begun + 150):
                    print(f"the task: {task}, careful steps: {self.w.query('SELECT * FROM careful_steps')}, problems: {self.w.server.problems()[-3:]}", flush=True)
                    raise
                time.sleep(0.05)


def is_enough(torments):
    """Whether the kills of all together hit what they were meant for."""
    def count(*words):
        return sum(n for t in torments for word, n in t.counts.copy().items() if word.startswith(words))
    return sum(t.merged for t in torments) > 5 and count("kills") > 5 and count("merges cut between Git and the record", "merges cut before Git moved the branch") > 0


def main():
    if len(sys.argv) > 1:
        accounts.BINARY = Path(sys.argv[1]).resolve()
    if not accounts.BINARY.is_file():
        sys.exit(__doc__)
    print(f"BLOOD_SOURCE_TEST_SEED={SEED}", flush=True)
    top = tempfile.mkdtemp(prefix="bs-torment-")
    counts, merged = collections.Counter(), 0
    try:
        with concurrent.futures.ThreadPoolExecutor(SIDE_BY_SIDE) as pool:
            torments = [Torment(top, n) for n in range(SIDE_BY_SIDE)]
            for t in torments:
                t.all = torments
            for one in [pool.submit(t.run) for t in torments]:
                counts += one.result()
            merged = sum(t.merged for t in torments)
    except BaseException:
        print(f"FAILED. The data is in {top}. Repeat with BLOOD_SOURCE_TEST_SEED={SEED}", flush=True)
        raise
    shutil.rmtree(top, ignore_errors=True)
    for word, count in sorted(counts.items()):
        print(f"        {count:5} {word}")
    kills = sum(n for word, n in counts.items() if word.startswith("kills"))
    assert is_enough(torments), "too little happened to prove anything"
    print(f"ok      {kills} kills, {merged} merges, each of them whole and once")


if __name__ == "__main__":
    main()
