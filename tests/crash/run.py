#!/usr/bin/env python3
"""Kill the server, its Git, and everything at random moments of pushes: tests/crash/run.py [binary]

Several people push over HTTP and SSH with the real git: new commits, forced ones, deletions, a few
refs at once, and they create repositories, whose object format is often not that of the first push, so
that the server has to change it. In the middle of it `kill -9` hits the server alone (its
Git lives on), or processes of Git alone, or all of them with the clients. Sometimes the next start
is killed too. Then the server starts again, and

- every push that a client was told of is in Git, in the table `refs`, and exactly once in `events`,
- what nobody was told of happened as a whole for each ref, or not at all, and is recorded if it did,
- every change has the account that made it, and none has to be guessed,
- a repository has one object format, in the table, on the disk and in all of its ids,
- `git fsck --full` is clean, no ref is locked, and nothing that was replaced is lost.

All this is looked at with git and Python's own SQLite. It proves nothing about a power cut.

BLOOD_SOURCE_TEST_SECONDS    how long, 40 by default
BLOOD_SOURCE_TEST_SEED       repeat the choices of an earlier run. Its timing cannot be repeated
"""

import collections
import concurrent.futures
import os
import random
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from git.world import FORMATS, SSHD, WAYS, World, processes  # noqa: E402

SECONDS = float(os.environ.get("BLOOD_SOURCE_TEST_SECONDS", "40"))
SEED = int(os.environ.get("BLOOD_SOURCE_TEST_SEED", random.randrange(1 << 32)))
SIDE_BY_SIDE = 4
PEOPLE = 4


class Person:
    """Somebody who pushes to refs of their own, and knows what they were told."""

    def __init__(self, torment, number):
        self.t, self.number = torment, number
        self.rng = random.Random(f"{torment.seed} {number}")
        self.where = {f: torment.w.make(f"person-{number}-{f}", format=f) for f in FORMATS}
        self.empty_tree = {}
        self.made = 0
        self.known = {}  # (repository, ref): what it is, after the last answer
        self.unsure = {}  # (repository, ref): what it can be instead, without an answer

    def commit(self, parent, format):
        self.made += 1
        message = f"{self.t.seed} {self.number} {self.made}"
        words = ["commit-tree", *(["-p", parent] if parent else []), "-m", message, self.empty_tree[format]]
        return self.t.w.git(None, *words, cwd=self.where[format]).stdout.strip()

    def work(self):
        for f in FORMATS:
            self.empty_tree[f] = self.t.w.git(None, "hash-object", "-t", "tree", "-w", "/dev/null", cwd=self.where[f]).stdout.strip()
        while not self.t.stop.is_set():
            if not self.t.repositories or self.rng.random() < 0.08:
                self.create()
            else:
                self.push()

    def create(self):
        name = f"r{self.number}-{self.made}-{self.rng.randrange(1 << 30)}"
        created, format = self.rng.choice(FORMATS), self.rng.choice(FORMATS)
        try:
            made = self.t.w.create(name, object_format_name=created)
        except (OSError, accounts.http.client.HTTPException, AssertionError) as e:
            # Also a 500, if only its Git was killed.
            return self.failed(e)
        self.t.counts["created"] += 1
        # The first branch becomes the default one, which cannot be deleted.
        ref = "refs/heads/main"
        self.send(made["id"], name, format, [(made["id"], ref, None, self.commit(None, format), "new")])
        if self.known.get((made["id"], ref)):
            self.t.repositories.append((made["id"], name, format))
            self.t.counts["took the format of the first push"] += created != format

    def push(self):
        repository, name, format = self.rng.choice(self.t.repositories[-12:])
        refs = self.rng.sample([f"refs/heads/p{self.number}/{n}" for n in range(3)] + [f"refs/tags/p{self.number}"], self.rng.choice((1, 1, 1, 2, 4)))
        changes = []
        for ref in refs:
            old = self.known.get((repository, ref))
            kind = self.rng.choice(("forward", "forward", "force", "delete")) if old else "new"
            new = None if kind == "delete" else self.commit(old if kind == "forward" else None, format)
            changes.append((repository, ref, old, new, kind))
        self.send(repository, name, format, changes)

    def send(self, repository, name, format, changes):
        way = self.rng.choice(WAYS)
        words = [f"{new or ''}:{ref}" for _, ref, _, new, _ in changes]
        for repository, ref, old, new, _ in changes:
            self.unsure[repository, ref] = (old, new)
        job = self.t.w.start_git("bob", "push", "--force", self.t.w.url(f"bob/{name}", "bob", way), *words, cwd=self.where[format])
        self.t.clients.add(job)
        out, _ = job.communicate(timeout=60)
        self.t.clients.discard(job)
        if job.returncode != 0:
            return self.failed(out)
        for repository, ref, old, new, kind in changes:
            self.known[repository, ref] = new
            del self.unsure[repository, ref]
            self.t.told.append((repository, ref, old, new))
            self.t.counts[f"{kind} {way}"] += 1

    def failed(self, why):
        """Without a kill nothing fails. After one, there is nothing to do until the next start."""
        if not self.t.killed.wait(0.5):
            raise AssertionError(f"failed although nothing was killed: {why}")
        self.t.stop.wait()

    def settle(self, refs):
        """After a start: learns what became of what they were not told of."""
        for (repository, ref), allowed in self.unsure.items():
            now = refs[repository].get(ref)
            assert now in allowed, f"{ref} of {repository} is {now}, which is none of {allowed}"
            self.t.counts["unknown, happened" if now == allowed[1] else "unknown, did not happen"] += 1
            self.known[repository, ref] = now
        self.unsure.clear()


def orphans(top, way, stage):
    """The server dies while Git holds the locks of refs ("prepared") or has just moved them ("committed"),
    and Git goes on long after the next server has started. Random kills hardly ever leave it that long."""
    top = Path(top) / f"{way}-{stage}"
    top.mkdir()
    w = World(top)
    try:
        w.start()
        r = w.create("tool")["id"]
        here = w.make()
        url = w.url("bob/tool", "bob", way)
        w.git("bob", "push", "-q", url, "main", "main:refs/heads/old", cwd=here)
        before = w.check(r)
        # Git runs this one of its hooks by itself. It leaves a sign when it was allowed to go on.
        hook = w.data / "hooks" / "reference-transaction"
        hook.write_text(f'#!/bin/sh\n[ "$1" = {stage} ] || exit 0\ntouch {top}/there\nsleep 3\ntouch {top}/late\n')
        hook.chmod(0o755)
        new = w.commit(here, "new")
        w.start_git("bob", "push", url, "main", "main:refs/heads/new", ":refs/heads/old", cwd=here)
        end = time.monotonic() + 20
        while not (top / "there").exists():
            assert time.monotonic() < end, "Git never got there"
            time.sleep(0.01)
        w.server.kill()
        lived_on = set(processes(w))
        assert lived_on, "Git did not outlive the server, so this shows nothing"
        hook.unlink()
        w.start()
        # The new server may have started a Git of its own by now, to count the commits of a push.
        assert not lived_on & set(processes(w)), "a Git of the dead server was still alive after a restart"
        refs = w.check(r)
        if stage == "prepared":
            assert refs == before
        assert w.query("SELECT count(*) FROM pushes WHERE state IN ('open', 'repaired')") == [(0,)]
        time.sleep(3.5)
        assert w.check(r) == refs and not (top / "late").exists(), "a Git of the dead server went on"
        # The same refs can be changed at once.
        w.git("bob", "push", "-q", "--force", w.url("bob/tool", "bob", way), "main", "main:refs/heads/new", "main:refs/heads/old", cwd=here)
        assert set(w.check(r).values()) == {new}
    finally:
        w.close()


def half_a_repository(top):
    """The server dies while `git init` runs, which goes on writing into `tmp` while the next one starts."""
    top = Path(top) / "init"
    top.mkdir()
    w = World(top)
    try:
        w.start()
        w.server.kill()
        place = w.data / "tmp" / ("a" * 32 + ".git")
        script = 'exec 9< "$1"; flock -s 9; n=0; while mkdir -p "$2/objects" 2> /dev/null || true; do n=$((n + 1)); : > "$2/objects/$n"; done'
        for _ in range(5):
            # As every Git of the server, it holds the lock by which the next server finds it.
            job = subprocess.Popen(["bash", "-c", script, "bash", w.data / "git.lock", place], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            while not (place / "objects" / "50").exists():
                assert job.poll() is None, "the writer ended by itself"
                time.sleep(0.005)
            w.start()
            assert job.wait(5) == -signal.SIGKILL, "it was not ended"
            assert not place.exists(), "half a repository was left"
            w.server.kill()
    finally:
        w.close()


class Torment:
    def __init__(self, top, number):
        self.seed = f"{SEED}-{number}"
        self.rng = random.Random(self.seed)
        top = Path(top) / str(number)
        top.mkdir()
        self.w = World(top)
        self.counts = collections.Counter()
        self.told, self.repositories, self.clients = [], [], set()
        self.stop, self.killed = threading.Event(), threading.Event()
        self.people = [Person(self, n) for n in range(PEOPLE)]
        self.checked = 0

    def run(self):
        end = time.monotonic() + SECONDS
        try:
            while time.monotonic() < end:
                self.round()
            # Everything once more, not only what the last rounds touched.
            self.start()
            self.check([r for r, *_ in self.repositories])
        finally:
            self.w.close()
            for job in list(self.clients):
                job.kill()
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
        self.check([r for r, *_ in self.repositories[-12:]])
        with concurrent.futures.ThreadPoolExecutor(PEOPLE) as pool:
            jobs = [pool.submit(p.work) for p in self.people]
            try:
                time.sleep(self.rng.random() * 1.5)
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
            # A start that does not come to its end.
            p = subprocess.Popen(self.w.command(), env={"PATH": os.environ["PATH"]}, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            time.sleep(self.rng.random() * 0.2)
            p.kill()
            p.wait()
            self.counts["kills of a start"] += 1

    def kill(self):
        kind = self.rng.choices(("server", "git", "all"), (6, 2, 3))[0]
        server = self.w.server
        if kind == "git":
            # One of them, or all. The server goes on, and then stops in order.
            tries = time.monotonic() + 1
            while not (found := processes(self.w)) and time.monotonic() < tries:
                time.sleep(0.005)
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
                for job in list(self.clients):
                    end(-job.pid)
            server.process.wait()
            self.stage()
        self.counts[f"kills of {kind}"] += 1

    def stage(self):
        """How far the pushes were that this kill interrupted. Looks at a copy, so that SQLite repairs nothing."""
        self.counts["Git that outlived its server"] += len(processes(self.w))
        copy = self.w.top / "stage"
        shutil.rmtree(copy, ignore_errors=True)
        copy.mkdir()
        for name in ("blood-source.db", "blood-source.db-wal"):
            if (self.w.data / name).exists():
                shutil.copyfile(self.w.data / name, copy / name)
        db = sqlite3.connect(copy / "blood-source.db")
        for push, repository in db.execute("SELECT id, repository_id FROM pushes WHERE state = 'open'").fetchall():
            wanted = db.execute("SELECT name, new_target FROM proposed_changes WHERE push_id = ?", (push,)).fetchall()
            if not wanted:
                self.counts["cut before the hook's yes"] += 1
                continue
            refs = self.w.refs(repository)
            moved = sum(refs.get(name) == new for name, new in wanted)
            self.counts["cut before Git changed a ref" if not moved else "cut between Git and the record" if moved == len(wanted) else "cut between two refs"] += 1
        db.close()

    def check(self, repositories):
        """Right after a start."""
        w = self.w
        assert w.query("SELECT count(*) FROM pushes WHERE state IN ('open', 'repaired')") == [(0,)]
        assert w.query("SELECT count(*) FROM events WHERE kind = 'push' AND account_id IS NOT (SELECT id FROM accounts WHERE name = 'bob')") == [(0,)], "a change without its author"
        assert os.listdir(w.data / "tmp") == []
        repositories = {*repositories, *(r for p in self.people for r, _ in p.unsure), *(r for r, *_ in self.told[self.checked:])}
        refs = {r: w.check(r) for r in repositories}
        for r in repositories:
            w.format(r)
            assert not [p for p in w.directory(r).rglob("tmp_objdir*")]
        for p in self.people:
            p.settle(refs)
            for (repository, ref), target in p.known.items():
                assert repository not in refs or refs[repository].get(ref) == target, f"{ref} of {repository} is not what its client was told"
        # Commits are all different, so each of these can be there only once.
        rows = collections.Counter(w.query("SELECT repository_id, c.name, old_target, new_target FROM ref_changes c JOIN events e ON e.id = event_id"))
        for told in self.told:
            assert rows[told] == 1, f"{told} is {rows[told]} times in the record"
        assert max(rows.values(), default=1) == 1
        self.checked = len(self.told)


def end(pid):
    try:
        (os.kill if pid > 0 else lambda p, s: os.killpg(-p, s))(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def main():
    if len(sys.argv) > 1:
        accounts.BINARY = Path(sys.argv[1]).resolve()
    if not accounts.BINARY.is_file():
        sys.exit(__doc__)
    if not SSHD:
        sys.exit("This test needs sshd: install openssh-server.")
    print(f"BLOOD_SOURCE_TEST_SEED={SEED}", flush=True)
    top = tempfile.mkdtemp(prefix="bs-crash-")
    counts = collections.Counter()
    try:
        with concurrent.futures.ThreadPoolExecutor(5) as pool:
            for job in [pool.submit(half_a_repository, top), *(pool.submit(orphans, top, way, stage) for way in WAYS for stage in ("prepared", "committed"))]:
                job.result()
            print("ok      a Git that outlives its server changes nothing after the next start", flush=True)
        with concurrent.futures.ThreadPoolExecutor(SIDE_BY_SIDE) as pool:
            for one in [pool.submit(lambda n: Torment(top, n).run(), n) for n in range(SIDE_BY_SIDE)]:
                counts += one.result()
    except BaseException:
        print(f"FAILED. The data is in {top}. Repeat with BLOOD_SOURCE_TEST_SEED={SEED}", flush=True)
        raise
    shutil.rmtree(top, ignore_errors=True)
    for word, count in sorted(counts.items()):
        print(f"        {count:5} {word}")
    told = sum(n for word, n in counts.items() if word.endswith(WAYS))
    kills = sum(n for word, n in counts.items() if word.startswith("kills"))
    assert told > kills > 5, "too little happened to prove anything"
    print(f"ok      {kills} kills, {told} changes of refs that clients were told of, all there and all once")


if __name__ == "__main__":
    main()
