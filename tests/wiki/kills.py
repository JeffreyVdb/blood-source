#!/usr/bin/env python3
"""Kill the server and its Git before each step of creating a page or deleting a wiki: tests/wiki/kills.py [binary] [name...]

The library of tests/lfs/kills.py counts every change below `repositories` and in the log of the database, those of Git too, and kills
the server together with that Git right before step 1, then before step 2, and so on until the work gets done. Each time the
server starts again, and then

- every page is as the last answer said, or, if there was no answer, as it was before or as it was meant to be, and never half,
- Git, the table of refs and the history agree, and `git fsck` finds nothing,
- there is one wiki at most, and a directory that no row knows, which `doctor` names, holds no page,
- the same thing works now,
- the webhook got each change of a page exactly once, also those that nobody was told of.
"""

import base64
import collections
import concurrent.futures
import http.client
import json
import mmap
import shutil
import sys
import tempfile
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from git.world import World  # noqa: E402
from lfs import kills  # noqa: E402
from programs import write_program  # noqa: E402

ONE = "repos/bob/tool"
OWN = "/api/blood-source/v1/repos/bob/tool"


class Killed(kills.Killed):
    def __init__(self, top, shim):  # noqa: super is for large files
        top.mkdir()
        self.shim, self.state = shim, top / "state"
        self.state.write_bytes(bytes(4096))
        with self.state.open("r+b") as f:
            self.shared = mmap.mmap(f.fileno(), 4096)
        self.w = World(top, people=("bob",), ssh=False)
        self.git = top / "git"
        write_program(self.git, f'#!/bin/sh\nLD_PRELOAD="{shim}" SHIM_CHILD=1 SHIM_PART=/repositories/ SHIM_STATE="{self.state}" exec {shutil.which("git")} "$@"\n')
        self.steps, self.done = collections.Counter(), set()
        self.start()
        self.id = self.w.create("tool")["id"]
        # Nothing listens there. What waits to be sent is what counts.
        self.w.ask("bob", "POST", f"{ONE}/hooks", {"type": "forgejo", "active": True, "events": ["wiki"], "config": {"url": "http://hooks.example/", "content_type": "json"}}, 201)

    def start(self):
        self.arm(0)
        if self.w.server:
            # Work that is cut short twice waits for a person. Here it is cut again and again on purpose.
            self.change("DELETE FROM careful_steps")
        self.w.start(LD_PRELOAD=str(self.shim), SHIM_STATE=str(self.state), SHIM_PART="/repositories/", BLOOD_SOURCE_GIT_PROGRAM=str(self.git))

    def change(self, text, *values):
        import sqlite3
        db = sqlite3.connect(self.w.data / "blood-source.db", timeout=20)
        with db:
            db.execute(text, values)
        db.close()

    def died(self):
        name = self.shared[4:204].rstrip(b"\0").decode()
        if name:
            self.w.server.process.wait(timeout=20)
            what, _, path = name.partition(" ")
            self.steps[f"{what} {'the database' if '-wal' in path else 'objects' if '/objects/' in path else 'a ref' if '/refs/' in path else 'the rest of the repository'}"] += 1
        return name or None

    def call(self, method, path, body=None):
        """The status and the answer. 0 if there was none."""
        path = path if path.startswith("/") else f"/api/v1/{ONE}/wiki/{path}"
        try:
            status, text, _ = self.w.raw(method, path, None if body is None else json.dumps(body), Authorization="token " + self.w.tokens["bob"], Content_Type="application/json")
        except (OSError, http.client.HTTPException):
            return 0, None
        return status, json.loads(text) if text else None

    def write(self, title, text, page=None):
        body = {"title": title, "content_base64": base64.b64encode(text.encode()).decode()}
        return self.call("PATCH", f"page/{page}", body)[0] if page else self.call("POST", "new", body)[0]

    def wikis(self):
        return [id for (id,) in self.w.query("SELECT id FROM repositories WHERE wiki_of = ? AND deleted_at IS NULL", self.id)]

    def pages(self):
        """What Git has, without asking the server."""
        out = {}
        for id in self.wikis():
            git = f"--git-dir={self.w.directory(id)}"
            if not self.w.refs(id):
                continue
            for name in self.w.git(None, git, "ls-tree", "--name-only", "main").stdout.split("\n")[:-1]:
                out[name.removesuffix(".md")] = self.w.git(None, git, "cat-file", "blob", f"main:{name}").stdout
        return out

    def check(self):
        w = self.w
        assert len(self.wikis()) <= 1, "there are two wikis"
        # The repository, its wiki, and the one before that.
        for id in {self.id, *(id for (id,) in w.query("SELECT id FROM repositories ORDER BY id DESC LIMIT 2"))}:
            w.check(id)
        assert w.query("PRAGMA integrity_check") == [("ok",)] and w.query("PRAGMA foreign_key_check") == []
        assert w.query("SELECT count(*) FROM pushes WHERE state = 'open'") == [(0,)]

    def no_strays(self):
        """Directories without a row that hold something."""
        there = {p.name.removesuffix(".git") for p in (self.w.data / "repositories").glob("??/*.git")}
        known = {k for (k,) in self.w.query("SELECT storage_key FROM repositories")} | {k for (k,) in self.w.query("SELECT storage_key FROM purges")}
        return {k for k in there - known if any((self.w.data / f"repositories/{k[:2]}/{k}.git/objects").glob("??/*"))}

    def told(self):
        """The webhook has one delivery for each commit that was made here, and no other."""
        def counts():
            [(made,)] = self.w.query("""SELECT count(*) FROM events e JOIN pushes p ON p.id = e.push_id JOIN ref_changes c ON c.event_id = e.id
                WHERE e.kind = 'wiki.push' AND p.via = 'api' AND c.name = 'refs/heads/main'""")
            [(sent, different)] = self.w.query("SELECT count(*), count(DISTINCT event_id) FROM webhook_deliveries WHERE event = 'wiki'")
            return made, sent, different
        end = time.monotonic() + 30
        while len(set(counts())) != 1:
            assert time.monotonic() < end, f"commits, deliveries, events: {counts()}"
            time.sleep(0.05)
        return counts()[0]


def the_first_page(k):
    """The page that makes the wiki."""
    def prepare(n):
        for id in k.wikis():
            assert k.call("DELETE", f"{OWN}/wiki")[0] == 204
        assert k.wikis() == []

    def again(_, status, name):
        assert status in (0, 201), status
        now = k.pages()
        assert now == {"Home": "home"} if status else now in ({}, {"Home": "home"}), now
        assert not k.no_strays(), k.no_strays()
        if not now:
            assert k.write("Home", "home") == 201
        assert k.pages() == {"Home": "home"}
        k.done.add(k.wikis()[0])
    n = k.every_step(prepare, lambda _: k.write("Home", "home"), again)
    assert k.told() > 0
    # Those that were deleted meanwhile are all still there.
    for id in k.done:
        assert "refs/heads/main" in k.w.check(id)
    return n


def deleting(k):
    """The whole wiki, and bringing it back."""
    assert k.write("Home", "home") == 201
    [one] = k.wikis()

    def back():
        return k.call("POST", f"{OWN}/deleted-wikis/{one}/undelete", {})

    def there(n=None):
        if not k.wikis():
            status, answer = back()
            assert status == 204, (status, answer, n)
        assert k.pages() == {"Home": "home"}

    def gone(n=None):
        if k.wikis():
            assert k.call("DELETE", f"{OWN}/wiki")[0] == 204

    def deleted(_, status, name):
        assert status in (0, 204) and (not status or not k.wikis()), status
        assert "refs/heads/main" in k.w.refs(one)

    def restored(_, status, name):
        assert status in (0, 204) and (not status or k.wikis() == [one]), status
        there(name)
    return k.every_step(there, lambda _: k.call("DELETE", f"{OWN}/wiki")[0], deleted) + k.every_step(gone, lambda _: back()[0], restored)


def main():
    if len(sys.argv) > 1:
        accounts.BINARY = Path(sys.argv[1]).resolve()
    if not accounts.BINARY.is_file():
        sys.exit(__doc__)
    top = Path(tempfile.mkdtemp(prefix="bs-wiki-kills-")).resolve()
    shim = kills.build_shim(top)
    jobs = [j for j in (the_first_page, deleting) if not sys.argv[2:] or j.__name__ in sys.argv[2:]]

    def run(job):
        k = Killed(top / job.__name__, shim)
        began = time.monotonic()
        try:
            return job, job(k), k.steps, time.monotonic() - began
        except BaseException:
            traceback.print_exc()
            print(f"{job.__name__}: the last step was {k.shared[4:204]}", k.w.server.problems()[-5:], flush=True)
            raise
        finally:
            k.close()

    steps = collections.Counter()
    try:
        with concurrent.futures.ThreadPoolExecutor(len(jobs)) as pool:
            for job, count, seen, seconds in pool.map(run, jobs):
                print(f"ok      {job.__name__}: {count} kills ({seconds:.1f} s)", flush=True)
                steps += seen
                assert count >= {"the_first_page": 12, "deleting": 2}.get(job.__name__, 10), "that is too few steps"
    finally:
        shutil.rmtree(top, ignore_errors=True)
    for step, count in sorted(steps.items()):
        print(f"        {count:5} before: {step}")


if __name__ == "__main__":
    main()
