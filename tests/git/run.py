#!/usr/bin/env python3
"""Clone, fetch and push with the real git, over HTTP and over SSH with a real sshd.

    tests/git/run.py [binary] [name...]    the tests whose name contains one of the names

Every test has a directory, a server and an sshd of its own (see world.py), and they run side by
side. Python's standard library, git and OpenSSH only.

BLOOD_SOURCE_TEST_LARGE_MB    the size of the large file, 300 by default
"""

import concurrent.futures
import gzip
import os
import re
import select
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from programs import write_program  # noqa: E402
from git import measure_slow  # noqa: E402
from git.world import FORMATS, ME, SSHD, WAYS, ZERO, World, processes  # noqa: E402

LARGE = int(os.environ.get("BLOOD_SOURCE_TEST_LARGE_MB", "300")) * 1_000_000


def until(what, seconds=60, state=lambda: ""):
    """Waits until `what()` is true, and answers it. `state()` says how things are if that takes too long."""
    end = time.monotonic() + seconds
    while not (value := what()):
        assert time.monotonic() < end, f"waited in vain {state()}"
        time.sleep(0.02)
    return value


def pkt(text):
    data = text if isinstance(text, bytes) else text.encode()
    return b"%04x" % (len(data) + 4) + data


class Case(accounts.unittest.TestCase):
    maxDiff = None

    def world(self, start=True, **more):
        temporary = tempfile.TemporaryDirectory(prefix="bs-git-", ignore_cleanup_errors=True)
        self.addCleanup(temporary.cleanup)
        w = World(Path(temporary.name).resolve(), **more)
        self.addCleanup(w.close)
        if start:
            w.start()
        return w


class Exchange(Case):
    """What people do every day, over both ways."""

    def test_clone_fetch_and_push(self):
        self.clone_fetch_and_push("sha1")

    def test_clone_fetch_and_push_in_sha256(self):
        self.clone_fetch_and_push("sha256")

    def clone_fetch_and_push(self, format):
        w = self.world()
        for way in WAYS:
            for version in ("0", "1", "2"):
                with self.subTest(way=way, version=version):
                    name = f"{way}{version}"
                    v = ("-c", f"protocol.version={version}")
                    r = w.create(name, object_format_name=format)["id"]
                    url = w.url(f"bob/{name}.git", "bob", way)
                    # An empty one can be cloned, and has the right first branch.
                    said = w.git("bob", *v, "clone", url, f"{name}-empty").stderr
                    self.assertIn("empty repository", said)
                    if version == "2":
                        self.assertEqual(w.git(None, "symbolic-ref", "HEAD", cwd=w.work / f"{name}-empty").stdout, "refs/heads/main\n")
                        self.assertEqual(w.git(None, "rev-parse", "--show-object-format", cwd=w.work / f"{name}-empty").stdout, f"{format}\n")
                    here = w.make(name, commits=3, size=100_000, format=format)
                    w.git(None, "tag", "-a", "v1", "-m", "One", cwd=here)
                    w.git("bob", *v, "push", "-q", url, "main", "v1", cwd=here)
                    # Without ".git" as well.
                    w.git("bob", *v, "clone", "-q", url.removesuffix(".git"), f"{name}-clone")
                    there = w.work / f"{name}-clone"
                    self.assertEqual((here / "blob").read_bytes(), (there / "blob").read_bytes())
                    self.assertEqual(w.git(None, "describe", cwd=there).stdout, "v1\n")
                    # Back and forth.
                    new = w.commit(there, "from the clone")
                    w.git("bob", *v, "push", "-q", cwd=there)
                    w.git("bob", *v, "pull", "-q", "--ff-only", url, "main", cwd=here)
                    self.assertEqual(w.git(None, "rev-parse", "HEAD", cwd=here).stdout.strip(), new)
                    self.assertEqual(w.check(r)["refs/heads/main"], new)
                    self.assertEqual(w.format(r), format)
        w.server.stop()
        self.assertEqual(w.server.problems(), [])

    def test_kinds_of_pushes(self):
        self.kinds_of_pushes("sha1")

    def test_kinds_of_pushes_in_sha256(self):
        self.kinds_of_pushes("sha256")

    def kinds_of_pushes(self, format):
        w = self.world()
        for way in WAYS:
            with self.subTest(way=way):
                r = w.create(way, object_format_name=format)["id"]
                url = w.url(f"bob/{way}.git", "bob", way)
                here = w.make(way, format=format)
                first = w.commit(here, "one")

                def push(*words, ok=True):
                    return w.git("bob", "push", url, *words, cwd=here, ok=ok).stderr

                push("main", "main:refs/heads/dev", "main:refs/heads/old", "main:refs/notes/x")
                # Forced: only with --force, and what it replaced is kept.
                w.git(None, "commit", "-q", "--amend", "-m", "other", cwd=here)
                self.assertIn("non-fast-forward", push("main", ok=False))
                push("--force", "main")
                self.assertIn(first, w.kept(r))
                # Only deletions, one and many.
                push(":dev")
                push("--delete", "old", "refs/notes/x")
                self.assertEqual(list(w.check(r)), ["refs/heads/main"])
                # The default branch stays.
                self.assertIn("remote rejected", push(":main", ok=False))
                self.assertIn("refs/heads/main", w.refs(r))
                # Nothing here reads options, so they are refused and not ignored.
                self.assertIn("does not support push options", push("-o", "ci.skip", "main:refs/heads/option", ok=False))
                # Everything or nothing.
                out = push("--atomic", "main:refs/heads/a", "main:refs/pull/1/head", ok=False)
                self.assertIn("rejected", out)
                self.assertNotIn("refs/heads/a", w.refs(r))
                push("--atomic", "main:refs/heads/a", "main:refs/tags/b")
                self.assertTrue({"refs/heads/a", "refs/tags/b"} <= set(w.check(r)))
                # Names that belong to the server.
                for name in ("refs/pull/1/head", "refs/blood-source/kept/1-1-1", "refs/blood-source/x"):
                    self.assertIn("rejected", push(f"main:{name}", ok=False))
                self.assertNotIn("blood-source", w.git("bob", "ls-remote", url).stdout)
                # A mirror: all refs, and those that are not here go.
                w.git(None, "branch", "mirrored", cwd=here)
                push("--mirror")
                self.assertEqual(sorted(w.check(r)), ["refs/heads/main", "refs/heads/mirrored"])
                # Nothing to do.
                self.assertIn("up-to-date", push("main"))
        w.server.stop()
        self.assertEqual(w.server.problems(), [])

    def test_the_first_push_chooses_the_default_branch(self):
        w = self.world()
        cases = [(["trunk"], "trunk"), (["dev", "master"], "master"), (["dev", "other"], "main"), (["main", "dev"], "main")]
        here = w.make()
        for way in WAYS:
            for n, (branches, default) in enumerate(cases):
                with self.subTest(way=way, branches=branches):
                    w.create(f"{way}{n}")
                    url = w.url(f"bob/{way}{n}.git", "bob", way)
                    w.git("bob", "push", "-q", url, *(f"main:refs/heads/{b}" for b in branches), cwd=here)
                    self.assertEqual(w.ask("bob", "GET", f"repos/bob/{way}{n}")["default_branch"], default)
                    if default in branches:
                        self.assertIn(f"ref: refs/heads/{default}\tHEAD", w.git("bob", "ls-remote", "--symref", url, "HEAD").stdout)

    def test_parts_of_a_repository(self):
        self.parts_of_a_repository("sha1")

    def test_parts_of_a_repository_in_sha256(self):
        self.parts_of_a_repository("sha256")

    def parts_of_a_repository(self, format):
        w = self.world()
        here = w.make(commits=20, size=20_000, format=format)
        r = w.create("deep", object_format_name=format)["id"]
        w.git("bob", "push", "-q", w.url("bob/deep", "bob", "http"), "main", cwd=here)
        w.check(r)
        for way in WAYS:
            for version in ("0", "2"):
                with self.subTest(way=way, version=version):
                    v = ("-c", f"protocol.version={version}")
                    url, there = w.url("bob/deep", "bob", way), w.work / f"shallow-{way}{version}"

                    def count():
                        return int(w.git(None, "rev-list", "--count", "HEAD", cwd=there).stdout)

                    w.git("bob", *v, "clone", "-q", "--depth=2", url, there)
                    self.assertEqual(count(), 2)
                    w.git("bob", *v, "fetch", "-q", "--deepen=3", cwd=there)
                    self.assertEqual(count(), 5)
                    # A push from a shallow clone.
                    w.commit(there, "from a shallow clone")
                    w.git("bob", *v, "push", "-q", "origin", f"HEAD:refs/heads/{way}{version}", cwd=there)
                    w.git("bob", *v, "fetch", "-q", "--unshallow", cwd=there)
                    self.assertEqual(count(), 21)
                    # Without the contents of files, which come when they are looked at.
                    there = w.work / f"partial-{way}{version}"
                    w.git("bob", *v, "clone", "-q", "--filter=blob:none", "--no-checkout", url, there)
                    missing = w.git(None, "rev-list", "--objects", "--all", "--missing=print", cwd=there).stdout.count("\n?")
                    self.assertGreaterEqual(missing, 20)
                    if version == "2":
                        self.assertEqual(w.git("bob", *v, "show", "HEAD~5:file", cwd=there).stdout, "commit 14\n")
                    # Only small files, and no directories either.
                    for n, (filter, least) in enumerate((("blob:limit=5", 20), ("blob:limit=1m", 0), ("tree:0", 20))):
                        there = w.work / f"partial-{way}{version}-{n}"
                        w.git("bob", *v, "clone", "-q", f"--filter={filter}", "--no-checkout", url, there)
                        missing = w.git(None, "rev-list", "--objects", "--all", "--missing=print", cwd=there).stdout.count("\n?")
                        self.assertTrue(missing >= least if least else missing == 0, (filter, missing))
                        # The older protocol cannot fetch what is missing: nobody may ask for objects without a name.
                        if version == "2":
                            w.git("bob", *v, "checkout", "-q", "main", cwd=there)
                            self.assertTrue((there / "file").exists())
                    # Those that nobody uses and that cost much are refused.
                    for n, filter in enumerate(("tree:1", "tree:3", "object:type=blob", "sparse:oid=main:file", "combine:blob:none+tree:3")):
                        refused = w.git("bob", *v, "clone", "-q", f"--filter={filter}", "--no-checkout", url, w.work / f"refused-{way}{version}-{n}", ok=False)
                        reason = "not supported" if "tree" not in filter or "combine" in filter else "tree filter allows max depth 0"
                        self.assertGreater(refused.returncode, 0, (filter, refused.stderr))
                        self.assertIn(reason, refused.stderr, (filter, refused.returncode))
        w.check(r)

    def test_filter_refused_before_done(self):
        """In protocol 0 Git writes 'done' separately, before it reads the answer to 'want'."""
        w = self.world()
        r = w.create("deep", object_format_name="sha256")["id"]
        w.git("bob", "push", "-q", w.url("bob/deep", "bob", "http"), "main", cwd=w.make(format="sha256"))
        head = w.refs(r)["refs/heads/main"]
        [(key,)] = w.query("SELECT id FROM ssh_keys WHERE account_id = (SELECT id FROM accounts WHERE name = 'bob')")
        # Take sshd's place so we can see exactly when the forced command closes each pipe.
        command = [w.program(), "ssh", "session", "--socket", w.top / "run/ssh.sock", "--key", str(key)]
        env = w.env("bob", SSH_ORIGINAL_COMMAND="git-upload-pack 'bob/deep'")
        # Keep a copy of the read end so that we can check what the helper left unread.
        reader, writer = os.pipe()
        with (
            os.fdopen(reader, "rb") as remaining,
            os.fdopen(writer, "wb", buffering=0) as client,
            subprocess.Popen(command, env=env, stdin=remaining, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as session,
        ):
            client.write(pkt(f"want {head} filter\n") + pkt("filter tree:3") + b"0000")
            # Leave the whole answer in the pipe until the last write, even if Git has already exited.
            poll = select.poll()
            poll.register(session.stdout, select.POLLHUP)
            if not poll.poll(30_000):
                session.kill()
                self.fail("no end of the answer to the filter request")
            client.write(pkt("done\n"))
            client.close()
            self.assertIn(b"ERR tree filter allows max depth 0", session.stdout.read())
            self.assertEqual(session.wait(10), 128)
            self.assertEqual(remaining.read(), b"", "closing the input before done would kill Git with SIGPIPE")

    def test_submodules_with_relative_addresses(self):
        w = self.world()
        for name in ("part", "whole"):
            w.create(name)
        part, whole = w.make("part"), w.make("whole")
        w.git("bob", "push", "-q", w.url("bob/part.git", "bob", "http"), "main", cwd=part)
        w.git("bob", "remote", "add", "origin", w.url("bob/whole.git", "bob", "http"), cwd=whole)
        w.git("bob", "submodule", "add", "-q", "../part.git", "part", cwd=whole)
        w.commit(whole, "with a part")
        w.git("bob", "push", "-q", "origin", "main", cwd=whole)
        for way in WAYS:
            w.git("bob", "clone", "-q", "--recurse-submodules", w.url("bob/whole.git", "bob", way), f"sub-{way}")
            self.assertEqual((w.work / f"sub-{way}/part/file").read_text(), "commit 0\n")

    def test_archived(self):
        w = self.world()
        r = w.create("done", private=False)["id"]
        here = w.make()
        for way in WAYS:
            w.git("bob", "push", "-q", w.url("bob/done", "bob", way), f"main:refs/heads/{'main' if way == 'http' else way}", cwd=here)
        w.ask("bob", "PATCH", "repos/bob/done", {"archived": True})
        for way in WAYS:
            url = w.url("bob/done", "bob", way)
            self.assertIn("archived", w.git("bob", "push", url, "main:refs/heads/late", cwd=here, ok=False).stderr)
            w.git("bob", "clone", "-q", url, f"clone-{way}")
        self.assertEqual(len(w.check(r)), 2)

    def test_after_a_rename_and_a_transfer(self):
        w = self.world(people=("ada", "bob", "eve"))
        r = w.create("before")["id"]
        here = w.make()
        old = {way: w.url("bob/before.git", "bob", way) for way in WAYS}
        w.git("bob", "push", "-q", old["http"], "main", cwd=here)
        w.ask("bob", "POST", "orgs", {"username": "acme"}, 201)

        def works(now):
            for way in WAYS:
                with self.subTest(way=way, now=now):
                    done = w.git("bob", "clone", old[way], f"{way}-{now.replace('/', '-')}")
                    self.assertIn(now, done.stderr)
                    new = w.commit(here, f"{way} {now}")
                    self.assertIn(now, w.git("bob", "push", old[way], "main", cwd=here).stderr)
                    self.assertEqual(w.check(r)["refs/heads/main"], new)
                    # Who may not see it learns nothing.
                    secret = w.git("eve", "ls-remote", w.url("bob/before.git", "eve", way), ok=False).stderr
                    self.assertNotIn("after", secret)
                    self.assertEqual(secret.replace("before", "NAME"), w.git("eve", "ls-remote", w.url("bob/nothing.git", "eve", way), ok=False).stderr.replace("nothing", "NAME"))

        w.ask("bob", "PATCH", "repos/bob/before", {"name": "after"})
        works("bob/after")
        w.ask("bob", "POST", "repos/bob/after/transfer", {"new_owner": "acme"}, 202)
        works("acme/after")
        # A new repository takes the name.
        w.create("before")
        self.assertIn("empty", w.git("bob", "clone", old["http"], "taken").stderr)


class Formats(Case):
    """A repository to which nothing was ever pushed takes the object format of the first push."""

    def directories(self, w):
        return {p.name for p in (w.data / "repositories").glob("*/*.git")}

    def clean_up_at_the_start(self, w):
        """The clean-up comes every hour. With this it comes when the server starts, which has to be stopped now."""
        db = sqlite3.connect(w.data / "blood-source.db")
        with db:
            db.execute("UPDATE schedules SET next_at = 0 WHERE kind = 'cleanup'")
        db.close()

    def purges(self, w):
        return [f"{key}.git" for (key,) in w.query("SELECT storage_key FROM purges")]

    def test_the_first_push_chooses_sha256(self):
        self.the_first_push_chooses("sha1", "sha256")

    def test_the_first_push_chooses_sha1(self):
        self.the_first_push_chooses("sha256", "sha1")

    def the_first_push_chooses(self, is_, comes):
        w = self.world()
        # A new server cleans up at once, beside everything else. That may not take what this looks for.
        until(lambda: w.query("SELECT 1 FROM schedules WHERE kind = 'cleanup' AND last_finished_at IS NOT NULL"))
        left = 0
        # More than git sends over HTTP in one piece. Before that it asks with an empty request, which decides nothing.
        here = w.make(comes, commits=3, size=1_500_000, format=comes)
        w.git(None, "tag", "-a", "v1", "-m", "One", cwd=here)
        for way in WAYS:
            for version in ("0", "1", "2"):
                with self.subTest(comes=comes, way=way, version=version):
                    name = f"{comes}-{way}{version}"
                    v = ("-c", f"protocol.version={version}")
                    r = w.create(name, object_format_name=is_)["id"]
                    url, old = w.url(f"bob/{name}", "bob", way), w.directory(r).name
                    w.git("bob", *v, "push", url, "main", "v1", cwd=here)
                    left += 1
                    self.assertEqual(sorted(w.check(r)), ["refs/heads/main", "refs/tags/v1"])
                    self.assertEqual(w.format(r), comes)
                    self.assertEqual(w.ask("bob", "GET", f"repos/bob/{name}")["object_format_name"], comes)
                    self.assertEqual(w.query("SELECT p.state, a.name, p.via FROM pushes p JOIN accounts a ON a.id = account_id WHERE repository_id = ?", r),
                                     [("done", "bob", way)])
                    # The directory from before has nothing in it, and goes as that of a deleted repository does.
                    self.assertNotEqual(w.directory(r).name, old)
                    self.assertIn(old, self.purges(w))
                    w.git("bob", *v, "clone", "-q", url, f"{name}-clone")
                    there = w.work / f"{name}-clone"
                    self.assertEqual((here / "blob").read_bytes(), (there / "blob").read_bytes())
                    new = w.commit(there, "more")
                    w.git("bob", *v, "push", "-q", cwd=there)
                    self.assertEqual(w.check(r)["refs/heads/main"], new)
        self.assertEqual(len(self.purges(w)), left)
        w.server.stop()
        self.assertEqual(w.server.problems(), [])
        self.clean_up_at_the_start(w)
        w.start()
        # Each of them is several writes that wait for the disk, which other tests fill meanwhile.
        until(lambda: not self.purges(w), 90, lambda: (self.purges(w), w.server.lines[-20:]))
        until(lambda: len(self.directories(w)) == left)

    def test_a_used_one_keeps_its_format(self):
        """Also if every ref is gone again, because what was deleted is kept for a while."""
        w = self.world()
        for is_, other in (FORMATS, FORMATS[::-1]):
            here, wrong = w.make(is_, format=is_), w.make(f"wrong-{is_}", format=other)
            for way in WAYS:
                for state in ("full", "emptied", "refused"):
                    with self.subTest(is_=is_, way=way, state=state):
                        r = w.create(f"{is_}-{way}-{state}", object_format_name=is_)["id"]
                        url = w.url(f"bob/{is_}-{way}-{state}", "bob", way)
                        if state == "refused":
                            # This push changed nothing, so the repository is as new.
                            w.git("bob", "push", url, "main:refs/pull/1/head", cwd=here, ok=False)
                            w.git("bob", "push", "-q", url, "main", cwd=wrong)
                            self.assertEqual((w.format(r), len(w.check(r))), (other, 1))
                            continue
                        w.git("bob", "push", "-q", url, "main:refs/tags/x", cwd=here)
                        if state == "emptied":
                            w.git("bob", "push", "-q", url, ":refs/tags/x", cwd=here)
                        before, where = w.check(r), w.directory(r)
                        said = w.git("bob", "push", url, "main", cwd=wrong, ok=False).stderr
                        self.assertIn("does not support this repository's hash algorithm", said)
                        self.assertEqual((w.check(r), w.directory(r), w.format(r)), (before, where, is_))
                        w.git("bob", "push", "-q", url, "main", cwd=here)
                        w.check(r)
        self.assertEqual(w.server.problems(), [])

    def test_who_may_not_push_changes_nothing(self):
        w = self.world(people=("ada", "bob", "eve"))
        r = w.create("tool", private=False)["id"]
        here, before = w.make(format="sha256"), w.directory(r)
        for way in WAYS:
            w.git("eve", "push", w.url("bob/tool", "eve", way), "main", cwd=here, ok=False)
        w.ask("bob", "PATCH", "repos/bob/tool", {"archived": True})
        for way in WAYS:
            self.assertIn("archived", w.git("bob", "push", w.url("bob/tool", "bob", way), "main", cwd=here, ok=False).stderr)
        self.assertEqual((w.format(r), w.directory(r), self.purges(w), w.query("SELECT count(*) FROM pushes")), ("sha1", before, [], [(0,)]))

    def test_many_first_pushes(self):
        """In both formats at once. One format wins, whoever is told yes is in it, and nobody else is."""
        w = self.world()
        made = [w.make(f"p{n}", format=FORMATS[n % 2]) for n in range(8)]
        won = set()
        for turn in range(6):
            r = w.create(f"r{turn}", object_format_name=FORMATS[turn % 2])["id"]

            def push(n):
                url = w.url(f"bob/r{turn}", "bob", WAYS[n // 2 % 2])
                return w.git("bob", "push", url, f"main:refs/heads/b{n}", cwd=made[n], ok=None).returncode == 0

            with concurrent.futures.ThreadPoolExecutor(8) as pool:
                told = [n for n, yes in enumerate(pool.map(push, range(8))) if yes]
            self.assertTrue(told)
            self.assertEqual(sorted(w.check(r)), [f"refs/heads/b{n}" for n in told])
            [n] = {n % 2 for n in told}
            self.assertEqual(w.format(r), FORMATS[n])
            won.add(FORMATS[n])
        print(f"        won: {sorted(won)}", flush=True)
        self.assertEqual([line for line in w.server.problems() if line["level"].lower() == "error"], [])

    def test_a_kill_between_the_steps(self):
        """The server dies when the other directory is half made, when it is there and the table does not know it, and
        when the table knows it and Git has not begun."""
        for way in WAYS:
            for stage in ("init", "table", "receive"):
                with self.subTest(way=way, stage=stage):
                    self.kill_at(way, stage)

    def kill_at(self, way, stage):
        w = self.world(start=False)
        there, slow, go = w.top / "there", w.top / "git", w.top / "on"
        words = {"init": "init", "table": "init", "receive": "receive-pack"}[stage]
        # What Git is asked for shows how far the server is. `on` arms it.
        write_program(slow, f'#!/bin/sh\ncase " $* " in *--advertise-refs* | *info-refs*) ;; *" {words} "*) if [ -e {go} ]; then touch {there}; sleep {1 if stage == "table" else 30}; fi;; esac\nexec git "$@"\n')
        with w.config.open("a") as f:
            f.write(f'\n[git]\nprogram = "{slow}"\n')
        w.start()
        r = w.create("tool")["id"]
        here, old = w.make(format="sha256"), w.directory(r)
        go.touch()
        job = w.start_git("bob", "push", w.url("bob/tool", "bob", way), "main", cwd=here)
        until(there.exists)
        if stage == "table":
            # Nobody else can write to the database now, so it stops right before that.
            lock = sqlite3.connect(w.data / "blood-source.db", timeout=20, isolation_level=None)
            lock.execute("BEGIN IMMEDIATE")
            until(lambda: len(self.directories(w)) == 2)
            time.sleep(0.2)
        w.server.kill()
        if stage == "table":
            lock.close()
        self.assertNotEqual(job.wait(30), 0)
        job.stdout.close()
        # Before the next start: either all of it, or nothing that anybody can see.
        moved = stage == "receive"
        self.assertEqual(w.format(r), "sha256" if moved else "sha1")
        self.assertEqual(w.directory(r) != old, moved)
        self.assertEqual(self.purges(w), [old.name] if moved else [])
        go.unlink()
        w.start()
        self.assertEqual(w.check(r), {})
        self.assertEqual(os.listdir(w.data / "tmp"), [])
        self.assertEqual(w.query("SELECT count(*) FROM pushes WHERE state = 'open'"), [(0,)])
        w.git("bob", "push", "-q", w.url("bob/tool", "bob", way), "main", cwd=here)
        self.assertEqual((w.format(r), len(w.check(r))), ("sha256", 1))
        if moved:
            w.server.stop()
            self.clean_up_at_the_start(w)
            w.start()
            until(lambda: not self.purges(w) and not old.exists())
        w.server.stop()


class Rights(Case):
    def test_everybody(self):
        """Every role, on a public and a private repository of a person and of an organisation, by both ways."""
        people = ("ada", "bob", "reader", "writer", "keeper", "other", "gone")
        w = self.world(people=people)
        w.ask("bob", "POST", "orgs", {"username": "acme"}, 201)
        here = w.make()
        for name, role in (("reader", "read"), ("writer", "write")):
            path = f"/api/blood-source/v1/organisations/acme/members/{name}"
            status, text, _ = w.raw("PUT", path, accounts.json.dumps({"role": f"{role}er" if role == "read" else "writer"}), Authorization="token " + w.tokens["bob"])
            self.assertLess(status, 400, text)
        for private in (False, True):
            word = "private" if private else "public"
            for owner, path in (("bob", "user/repos"), ("acme", "orgs/acme/repos")):
                w.ask("bob", "POST", path, {"name": word, "private": private}, 201)
                w.git("bob", "push", "-q", w.url(f"{owner}/{word}", "bob", "http"), "main", cwd=here)
            for name, role in (("reader", "read"), ("writer", "write"), ("keeper", "admin")):
                w.ask("bob", "PUT", f"repos/bob/{word}/collaborators/{name}", {"permission": role})
        w.admin("person", "disable", "gone")
        # A token that may only read. SSH keys have no scopes.
        w.tokens["limited"] = w.admin("token", "create", "bob", "--name", "limited", "--scopes", "read:repository")
        w.tokens["useless"] = w.admin("token", "create", "bob", "--name", "useless", "--scopes", "read:user")
        w.add_key("nobody", known=False)
        w.tokens["nobody"] = "bs_pat_" + "A" * 43

        # Who: what they may do with public and private, as R(ead), W(rite) or - (nothing).
        table = {
            "bob": ("W", "W"), "ada": ("W", "W"), "writer": ("W", "W"), "reader": ("R", "R"), "other": ("R", "-"),
            "keeper": {"bob": ("W", "W"), "acme": ("R", "-")},
            "gone": ("-", "-"), "nobody": ("-", "-"), "limited": ("R", "R"), "useless": ("-", "-"), None: ("R", "-"),
        }
        cases = []
        for who, rights in table.items():
            for owner in ("bob", "acme"):
                for word, right in zip(("public", "private"), rights[owner] if isinstance(rights, dict) else rights):
                    for way in WAYS:
                        # git shows its token only when it is asked for one, so there it is a stranger.
                        expected = "R" if way == "http" and word == "public" and right == "-" else right
                        # Without a key nobody gets as far as our server.
                        if way == "http" or who in w.tokens and w.key(who).exists():
                            cases.append((who, owner, word, expected, way))

        def look(case):
            who, owner, word, right, way = case
            url = w.url(f"{owner}/{word}.git", who, way)
            can_read = w.git(who, "ls-remote", url, ok=None).returncode == 0
            branch = f"{who}-{way}"
            can_write = w.git(who, "push", "-q", url, f"main:refs/heads/{branch}", cwd=here, ok=None).returncode == 0
            return "W" if can_read and can_write else "R" if can_read else "write only!" if can_write else "-"

        with concurrent.futures.ThreadPoolExecutor(8) as pool:
            found = list(pool.map(look, cases))
        wrong = [(case, got) for case, got in zip(cases, found) if got != case[3]]
        self.assertEqual(wrong, [])
        self.assertGreaterEqual(len(cases), 70)

    def test_private_reads_like_missing(self):
        w = self.world(people=("ada", "bob", "eve"))
        w.create("secret")
        here = w.make()
        w.git("bob", "push", "-q", w.url("bob/secret", "bob", "http"), "main", cwd=here)
        asked = [("GET", "/info/refs?service=git-upload-pack", None, None), ("GET", "/info/refs?service=git-receive-pack", None, None), ("GET", "/info/refs", None, None),
                 ("POST", "/git-upload-pack", b"0000", "application/x-git-upload-pack-request"),
                 ("POST", "/git-receive-pack", b"0000", "application/x-git-receive-pack-request"),
                 ("GET", "/HEAD", None, None), ("GET", "/objects/info/packs", None, None)]
        for who in (None, "eve"):
            for method, rest, body, kind in asked:
                seen = []
                for name in ("bob/secret", "bob/missing", "nobody/missing", "bob/secret.git"):
                    headers = {"Content-Type": kind} if kind else {}
                    if who:
                        headers["Authorization"] = accounts.basic("x", w.tokens[who])
                    status, text, got = w.raw(method, f"/{name}{rest}", body, **headers)
                    seen.append((status, text, sorted((k.lower(), v) for k, v in got.items() if k.lower() not in ("date", "x-request-id"))))
                with self.subTest(who=who, asked=rest):
                    self.assertEqual(seen[1:], seen[:-1])
                    if "service" in rest:
                        self.assertEqual(seen[0][0], 404 if who else 401)
        # Over SSH.
        said = {w.git("eve", *words, w.url(name, "eve", "ssh"), *more, cwd=here, ok=False).stderr.replace(name, "NAME")
                for name in ("bob/secret", "bob/missing", "nobody/missing") for words, more in ((["ls-remote"], []), (["push"], ["main"]))}
        self.assertEqual(len({line for text in said for line in text.splitlines() if "repository" in line.lower() and "NAME" not in line}), len({
            line for line in next(iter(said)).splitlines() if "repository" in line.lower()}), said)

    def test_what_lets_nobody_in(self):
        """An account's password, a cookie, two headers, rubbish. And a stranger is asked for a password."""
        w = self.world(passwords=True)
        w.create("open", private=False)
        w.create("secret")
        path = "/bob/secret.git/info/refs?service=git-upload-pack"
        status, text, headers = w.raw("GET", path)
        self.assertEqual((status, headers["WWW-Authenticate"].split(" ")[0]), (401, "Basic"))
        status, text, headers = w.raw("GET", path, Authorization=accounts.basic("bob"))
        self.assertEqual(status, 401)
        self.assertIn(b"token", text)
        # The person sees that sentence.
        r = w.git("bob", "ls-remote", f"http://bob:{accounts.PASSWORD.replace(' ', '%20')}@{w.server.address}/bob/secret", ok=False)
        self.assertIn("remote: Git needs a token here", r.stderr)
        # A cookie of a session is not looked at.
        status, _, headers = w.raw("POST", "/api/blood-source/v1/session", accounts.json.dumps({"name": "bob", "password": accounts.PASSWORD}),
                                   Content_Type="application/json", Origin=f"http://{w.server.address}", Sec_Fetch_Site="same-origin")
        self.assertLess(status, 300)
        cookie = headers["Set-Cookie"].split(";")[0]
        self.assertEqual(w.raw("GET", path, Cookie=cookie)[0], 401)
        self.assertEqual(w.raw("POST", "/bob/open.git/git-receive-pack", b"0000", Cookie=cookie, Content_Type="application/x-git-receive-pack-request")[0], 401)
        for value in ("Bearer " + w.tokens["bob"], "token " + w.tokens["bob"], accounts.basic(w.tokens["bob"], w.tokens["bob"])):
            self.assertEqual(w.raw("GET", path, Authorization=value)[0], 200)
        for value in ("Bearer x", "Basic !!!", "Digest a=b", "", "Bearer " + w.tokens["bob"][:-1]):
            self.assertIn(w.raw("GET", path, Authorization=value)[0], (400, 401), value)


class Limits(Case):
    def test_requests_by_hand(self):
        w = self.world()
        w.create("tool", private=False)
        here = w.make(size=1000)
        w.git("bob", "push", "-q", w.url("bob/tool", "bob", "http"), "main", cwd=here)
        head = w.git(None, "rev-parse", "HEAD", cwd=here).stdout.strip()
        auth = {"Authorization": accounts.basic("x", w.tokens["bob"])}
        fetch = {"Content-Type": "application/x-git-upload-pack-request"}
        # What a proxy or browser could keep or misread.
        status, text, headers = w.raw("GET", "/bob/tool.git/info/refs?service=git-upload-pack")
        self.assertEqual((status, headers["Content-Type"]), (200, "application/x-git-upload-pack-advertisement"))
        self.assertIn("no-cache", headers["Cache-Control"])
        self.assertTrue(text.startswith(b"001e# service=git-upload-pack\n0000"))
        # The files of a repository are not to be had.
        for path in ("info/refs", "info/refs?service=git-upload-archive", "HEAD", "objects/info/packs", "config", "info/refs?service="):
            status, text, _ = w.raw("GET", f"/bob/tool.git/{path}")
            self.assertTrue(status in (403, 404) or b"<html" in text.lower(), (path, status, text[:80]))
            self.assertNotIn(head.encode(), text)
            self.assertNotIn(b"[core]", text)
        self.assertIn(b"smart", w.raw("GET", "/bob/tool.git/info/refs")[1])
        # A fetch, plain and packed.
        body = pkt(f"want {head} ofs-delta\n") + b"0000" + pkt("done\n")
        plain = w.raw("POST", "/bob/tool.git/git-upload-pack", body, **fetch)
        self.assertEqual((plain[0], plain[1][:12]), (200, b"0008NAK\nPACK"))
        self.assertEqual(w.raw("POST", "/bob/tool.git/git-upload-pack", gzip.compress(body), Content_Encoding="gzip", **fetch)[1], plain[1])
        self.assertEqual(w.raw("POST", "/bob/tool.git/git-upload-pack", body)[0], 415)
        self.assertEqual(w.raw("POST", "/bob/tool.git/git-upload-pack", body, Content_Encoding="br", **fetch)[0], 415)
        for bad in (gzip.compress(body)[:-9], b"rubbish", gzip.compress(body)[:-8] + bytes(8)):
            status = 0
            try:
                status = w.raw("POST", "/bob/tool.git/git-upload-pack", bad, Content_Encoding="gzip", **fetch)[0]
            except (OSError, accounts.http.client.HTTPException):
                pass  # cut
            self.assertIn(status, (0, 400, 500))
        # 500 MB of what Git expects in 2 MB. Neither the memory of the server nor that of Git follows.
        before = memory(w.server.process.pid)
        lines = {"git-upload-pack": pkt(f"want {head}\n"), "git-receive-pack": pkt(f"{ZERO} {head} refs/heads/{'b' * 60}")}
        for service, line in lines.items():
            bomb = gzip.compress(line * (100_000_000 // len(line)), 9) * 5
            self.assertLess(len(bomb), 3_000_000)
            try:
                status, _, _ = w.raw("POST", f"/bob/tool.git/{service}", bomb, Content_Encoding="gzip",
                                     **{**auth, "Content-Type": f"application/x-{service}-request"})
            except (OSError, accounts.http.client.HTTPException):
                status = 0  # cut
            self.assertIn(status, (0, 413), service)
        self.assertEqual(w.raw("POST", "/bob/tool.git/git-upload-pack", b"rubbish", **fetch)[0], 400)
        self.assertLess(memory(w.server.process.pid) - before, 60_000_000)
        # curl's way of asking first.
        s = socket.create_connection(w.server.address.split(":"), 20)
        with s:
            s.sendall(f"POST /bob/tool.git/git-upload-pack HTTP/1.1\r\nHost: x\r\nContent-Type: {fetch['Content-Type']}\r\n"
                      "Expect: 100-continue\r\nTransfer-Encoding: chunked\r\nConnection: close\r\n\r\n".encode())
            self.assertTrue(s.recv(100).startswith(b"HTTP/1.1 100"))
            for piece in (body[:7], body[7:], b""):
                s.sendall(b"%x\r\n%s\r\n" % (len(piece), piece))
            answer = b""
            while piece := s.recv(65536):
                answer += piece
            self.assertTrue(answer.startswith(b"HTTP/1.1 200") and b"PACK" in answer)

    def test_a_large_file(self):
        """Hundreds of megabytes over both ways. The server holds none of it."""
        w = self.world()
        here = w.make()
        with (here / "large").open("wb") as f:
            for _ in range(LARGE // 1_000_000):
                f.write(os.urandom(1_000_000))
        w.git(None, "-c", "core.compression=0", "add", ".", cwd=here)
        w.git(None, "commit", "-q", "-m", "large", cwd=here)
        before, peaks = memory(w.server.process.pid), {}
        for way in WAYS:
            r = w.create(way)["id"]
            url = w.url(f"bob/{way}", "bob", way)
            w.git("bob", "-c", "core.compression=0", "push", "-q", url, "main", cwd=here, timeout=300)
            peaks[f"push {way}"] = memory(w.server.process.pid)
            w.git("bob", "clone", "-q", "--bare", url, f"{way}.git", timeout=300)
            peaks[f"clone {way}"] = memory(w.server.process.pid)
            self.assertEqual(w.git(None, "rev-parse", "main", cwd=w.work / f"{way}.git").stdout, w.git(None, "rev-parse", "main", cwd=here).stdout)
            self.assertIn("refs/heads/main", w.check(r))
        print(f"        {LARGE // 1_000_000} MB, peak memory of the server: before {before / 1e6:.0f} MB, " + ", ".join(f"{k} {v / 1e6:.0f} MB" for k, v in peaks.items()), flush=True)
        self.assertLess(max(peaks.values()) - before, 50_000_000)

    def test_many_refs(self):
        w = self.world()
        here = w.make(commits=2)
        refs = "".join(f"create refs/heads/b{n} HEAD~{n % 2}\n" for n in range(1500))
        w.git(None, "update-ref", "--stdin", cwd=here, stdin=refs)
        for way, count in (("http", 1500), ("ssh", 300)):
            with self.subTest(way=way):
                r = w.create(way)["id"]
                url = w.url(f"bob/{way}", "bob", way)
                names = [f"refs/heads/b{n}" for n in range(count)]
                began = time.monotonic()
                w.git("bob", "push", "-q", url, "main", *names, cwd=here, timeout=300)
                print(f"        {count} new refs over {way} in {time.monotonic() - began:.1f} s", flush=True)
                self.assertEqual(len(w.check(r)), count + 1)
                w.git("bob", "clone", "-q", "--mirror", url, f"{way}.git")
                w.git("bob", "push", "-q", url, *(f":{n}" for n in names[:100]), cwd=here, timeout=300)
                self.assertEqual(len(w.check(r)), count - 99)

    def test_many_at_once(self):
        w = self.world()
        r = w.create("busy")["id"]
        here = w.make(size=200_000)
        w.git("bob", "push", "-q", w.url("bob/busy", "bob", "http"), "main", cwd=here)

        def one(n):
            way = WAYS[n % 2]
            url, there = w.url("bob/busy", "bob", way), w.work / f"c{n}"
            w.git("bob", "clone", "-q", url, there)
            for turn in range(3):
                new = w.commit(there, f"{n} {turn}")
                w.git("bob", "push", "-q", url, f"HEAD:refs/heads/b{n}", cwd=there)
            return f"refs/heads/b{n}", new

        with concurrent.futures.ThreadPoolExecutor(16) as pool:
            pushed = dict(pool.map(one, range(24)))
        refs = w.check(r)
        self.assertEqual({k: v for k, v in refs.items() if k != "refs/heads/main"}, pushed)
        # All want the same ref. Whoever is told yes, was.
        base = w.git(None, "rev-parse", "HEAD", cwd=here).stdout.strip()

        def race(n):
            there = w.work / f"c{n}"
            new = w.git(None, "commit-tree", "-p", base, "-m", f"race {n}", "HEAD^{tree}", cwd=there).stdout.strip()
            done = w.git("bob", "push", w.url("bob/busy", "bob", WAYS[n % 2]), f"{new}:refs/heads/main", cwd=there, ok=None)
            return new if done.returncode == 0 else None

        with concurrent.futures.ThreadPoolExecutor(12) as pool:
            winners = [new for new in pool.map(race, range(12)) if new]
        self.assertEqual(winners, [w.check(r)["refs/heads/main"]])

    def test_a_git_that_takes_its_time(self):
        """While Git counts objects nothing is sent. This must not look like a dead client or server."""
        w = self.world(start=False)
        slow = w.top / "git"
        write_program(slow, '#!/bin/sh\ncase "$*" in *--advertise-refs* | *-info-refs*) ;; *upload-pack*) sleep 35;; esac\nexec git "$@"\n')
        with w.config.open("a") as f:
            f.write(f'\n[git]\nprogram = "{slow}"\n')
        w.start()
        w.create("slow")
        here = w.make()
        w.git("bob", "push", "-q", w.url("bob/slow", "bob", "http"), "main", cwd=here)
        jobs = {way: w.start_git("bob", "-c", "protocol.version=0", "clone", "-q", w.url("bob/slow", "bob", way), f"slow-{way}") for way in WAYS}
        for way, job in jobs.items():
            out, _ = job.communicate(timeout=100)
            self.assertEqual(job.returncode, 0, (way, out))

    def test_a_client_that_pauses(self):
        """A clone that is stopped for longer than a request may wait, and goes on."""
        w = self.world()
        w.create("paused")
        here = w.make(size=60_000_000)
        w.git("bob", "push", "-q", w.url("bob/paused", "bob", "http"), "main", cwd=here)
        jobs = {}
        for way in WAYS:
            jobs[way] = w.start_git("bob", "clone", "-q", "--bare", w.url("bob/paused", "bob", way), f"{way}.git")
            until(lambda: any(f.stat().st_size > 1_000_000 for f in (w.work / f"{way}.git").rglob("tmp_pack_*")))
            os.killpg(jobs[way].pid, signal.SIGSTOP)
        time.sleep(35)
        for way, job in jobs.items():
            os.killpg(job.pid, signal.SIGCONT)
        for way, job in jobs.items():
            out, _ = job.communicate(timeout=60)
            self.assertEqual(job.returncode, 0, (way, out))

    def test_slow_clients_keep_nobody_waiting(self):
        """More of them than there are threads, of every kind, all from one address and without an account."""
        w = self.world()
        w.create("pub", private=False)
        here = w.make(size=8_000_000)
        w.git("bob", "push", "-q", w.url("bob/pub", "bob", "http"), "main", cwd=here)
        (here / "big.bin").write_bytes(os.urandom(8_000_000))
        w.commit(here)
        w.git("bob", "push", "-q", w.url("bob/pub", "bob", "http"), "main", cwd=here)
        commit = w.git(None, "rev-parse", "main", cwd=here).stdout.strip()
        address, asks = w.server.address, measure_slow.requests(commit)
        # Of archives there can be few at a time, by the memory of the machine: 4 with 8 GB. So a handful of slow ones
        # is enough to have all places, without anybody else in the way.
        few = measure_slow.slow(address, asks["archive"], 8, 1)
        # Observe the first response without taking any data out of its receive buffer.
        self.assertEqual(len(few), 8)
        readable, _, _ = select.select(few, [], [], 60)
        if not readable:
            self.fail(w.server.state())
        self.assertTrue(any(s.recv(1, socket.MSG_PEEK) for s in readable), w.server.address)
        with urllib.request.urlopen(f"http://{address}/bob/pub/archive/main.tar.gz", timeout=40) as answer:
            self.assertGreater(len(answer.read()), 15_000_000)
        for s in few:
            s.close()
        # Somebody with a slow line, who began before them: some 200 KB a second.
        line = socket.socket()
        line.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 65536)
        line.settimeout(20)
        line.connect((address.split(":")[0], int(address.split(":")[1])))
        line.sendall(asks["clone"].replace(b"\r\n\r\n", b"\r\nConnection: close\r\n\r\n", 1))
        crowd = []
        for kind, ask in asks.items():
            crowd += measure_slow.slow(address, ask, 100, 1)
            for path in ("/healthz", "/api/blood-source/v1/page/bob/pub"):
                began = time.monotonic()
                self.assertTrue(measure_slow.get(address, path), (kind, path))
                self.assertLess(time.monotonic() - began, 3, (kind, path))
        got = w.git(None, "ls-remote", w.url("bob/pub", None, "http"), timeout=10).stdout
        self.assertIn(commit, got)
        # What needs a place gets one too, also from the address that has the most of them.
        end = time.monotonic() + 15
        clone = w.start_git("bob", "clone", "-q", w.url("bob/pub", "bob", "http"), "fresh")
        got = 0
        while time.monotonic() < end or clone.poll() is None:
            got += len(line.recv(20_000))
            time.sleep(0.1)
            self.assertLess(time.monotonic(), end + 25)
        self.assertEqual(clone.returncode, 0, clone.communicate())
        w.git(None, "fsck", "--strict", cwd=w.work / "fresh")
        while piece := line.recv(1 << 20):
            got += len(piece)
        self.assertGreater(got, 16_000_000)
        for s in (line, *crowd):
            s.close()


def memory(pid):
    """The most memory that a process ever had, in bytes."""
    return int(re.search(r"VmHWM:\s+(\d+) kB", Path(f"/proc/{pid}/status").read_text())[1]) * 1024


class Trouble(Case):
    """Something goes away in the middle."""

    def slow_push(self, w, way, name):
        """A push of 60 MB that takes a few seconds, because its client is stopped after a part. Answers its process."""
        r = w.create(name)["id"]
        here = w.make(name, size=60_000_000)
        job = w.start_git("bob", "push", "-q", w.url(f"bob/{name}", "bob", way), "main", cwd=here)
        where = w.directory(r)
        until(lambda: any(f.stat().st_size > 1_000_000 for f in where.rglob("tmp_pack_*")))
        os.killpg(job.pid, signal.SIGSTOP)
        return r, job

    def test_a_client_that_leaves(self):
        w = self.world()
        for way in WAYS:
            with self.subTest(way=way):
                r, job = self.slow_push(w, way, way)
                os.killpg(job.pid, signal.SIGKILL)
                job.communicate()
                until(lambda: w.query("SELECT count(*) FROM pushes WHERE state = 'open'") == [(0,)] and not processes(w))
                self.assertEqual(w.check(r), {})
                # Nothing of it stays on the disk.
                self.assertEqual([p for p in w.directory(r).rglob("*") if "tmp" in p.name and p.is_file()], [])
                w.git("bob", "push", "-q", w.url(f"bob/{way}", "bob", way), "main", cwd=w.work / way)
                self.assertEqual(len(w.check(r)), 1)

    def test_rights_that_end_during_a_push(self):
        """Who pushes is looked up again when everything has arrived, also what they came in with."""
        w = self.world(passwords=True)
        w.add_person("ann")

        def change(text, *values):
            db = sqlite3.connect(w.data / "blood-source.db", timeout=20)
            with db:
                db.execute(text, values)
            db.close()

        of = lambda name: w.query("SELECT id FROM accounts WHERE name = ?", name)[0][0]
        ways = {
            "nothing": lambda who, way: None,
            "credential": lambda who, way: change(f"DELETE FROM {'tokens' if way == 'http' else 'ssh_keys'} WHERE account_id = ?", of(who)),
            "expiry": lambda who, way: change("UPDATE tokens SET expires_at = 1 WHERE account_id = ?", of(who)),
            "scopes": lambda who, way: change("UPDATE tokens SET scopes = 'read:repository' WHERE account_id = ?", of(who)),
            "account": lambda who, way: w.admin("person", "disable", who),
            "administrator": lambda who, way: w.admin("person", "unset-admin", who),
            "collaborator": lambda who, way: w.ask("bob", "DELETE", f"repos/bob/{who}/collaborators/{who}", want=204),
        }
        here = w.make("late", size=20_000_000)
        jobs = []
        for way in WAYS:
            for what in ways:
                if way == "ssh" and what in ("expiry", "scopes"):
                    continue
                who = f"{what}-{way}"
                w.add_person(who, password=False)
                r = w.create(who)["id"]
                if what == "administrator":
                    w.admin("person", "set-admin", who)
                else:
                    w.ask("bob", "PUT", f"repos/bob/{who}/collaborators/{who}", {"permission": "write"}, 204)
                job = w.start_git(who, "push", "-q", w.url(f"bob/{who}", who, way), "main", cwd=here)
                where = w.directory(r)
                until(lambda: any(f.stat().st_size > 200_000 for f in where.rglob("tmp_pack_*")))
                os.killpg(job.pid, signal.SIGSTOP)
                jobs.append((what, way, who, r, job))
        for what, way, who, _, _ in jobs:
            ways[what](who, way)
        for what, way, who, r, job in jobs:
            with self.subTest(what=what, way=way):
                os.killpg(job.pid, signal.SIGCONT)
                out, _ = job.communicate(timeout=60)
                self.assertEqual(job.returncode == 0, what == "nothing", out)
                until(lambda: w.query("SELECT count(*) FROM pushes WHERE state = 'open' AND repository_id = ?", r) == [(0,)])
                self.assertEqual(len(w.check(r)), int(what == "nothing"))

    def test_a_server_that_stops(self):
        for way in WAYS:
            with self.subTest(way=way):
                w = self.world(config="[http]\ndrain_seconds = 2\n")
                r, job = self.slow_push(w, way, way)
                began = time.monotonic()
                w.server.process.terminate()
                w.server.process.wait(30)
                self.assertLess(time.monotonic() - began, 20)
                os.killpg(job.pid, signal.SIGCONT)
                job.communicate(timeout=30)
                self.assertNotEqual(job.returncode, 0)
                self.assertEqual(processes(w), [])
                w.start()
                self.assertEqual(w.check(r), {})
                w.git("bob", "push", "-q", w.url(f"bob/{way}", "bob", way), "main", cwd=w.work / way)

    def test_a_push_finishes_before_the_stop(self):
        w = self.world()
        for way in WAYS:
            r, job = self.slow_push(w, way, way)
            w.server.process.terminate()
            time.sleep(0.5)
            os.killpg(job.pid, signal.SIGCONT)
            out, _ = job.communicate(timeout=30)
            self.assertEqual(job.returncode, 0, (way, out))
            self.assertEqual(w.server.process.wait(30), 0)
            w.start()
            self.assertEqual(len(w.check(r)), 1)

    def test_a_push_that_ends_after_progress(self):
        """Git spoke to the client but stopped before it could report what became of the refs."""
        w = self.world(ssh=False)
        r = w.create("tool")["id"]
        here = w.make()
        url = w.url("bob/tool", "bob", "http")
        w.git("bob", "push", "-q", url, "main", cwd=here)
        before = w.check(r)
        hooks = w.data / "hooks"
        pre = hooks / "pre-receive"
        pre.write_text("#!/bin/sh\necho checking >&2\n" + pre.read_text())
        hook = hooks / "reference-transaction"
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o755)
        job = w.start_git("bob", "push", "-q", url, "main:other", cwd=here)
        try:
            out, _ = job.communicate(timeout=20)
        except subprocess.TimeoutExpired:
            os.killpg(job.pid, signal.SIGKILL)
            job.communicate()
            raise AssertionError("git push still waits for the report") from None
        self.assertNotEqual(job.returncode, 0)
        self.assertIn("checking", out)
        self.assertEqual(w.check(r), before)
        hook.unlink()
        sent = w.git("bob", "push", "-q", url, "main:other", cwd=here)
        self.assertNotIn("error:", sent.stderr)
        self.assertEqual(w.check(r)["refs/heads/other"], before["refs/heads/main"])

    def test_a_hook_that_cannot_ask(self):
        """Without an answer to the hook, nothing changes."""
        w = self.world()
        r = w.create("tool")["id"]
        here = w.make()
        control = w.data / "control.sock"
        control.rename(w.data / "away")
        for way in WAYS:
            out = w.git("bob", "push", w.url("bob/tool", "bob", way), "main", cwd=here, ok=False).stderr
            self.assertIn("pre-receive hook declined", out)
            self.assertIn("not running", out)
        self.assertEqual(w.check(r), {})
        (w.data / "away").rename(control)
        # A hook that is gone is no hook that says yes.
        hook = w.data / "hooks" / "pre-receive"
        for spoil in (lambda: hook.chmod(0o644), lambda: hook.unlink()):
            spoil()
            for way in WAYS:
                w.git("bob", "push", w.url("bob/tool", "bob", way), "main", cwd=here, ok=False)
        self.assertEqual(w.check(r), {})
        w.server.stop()
        w.start()
        w.git("bob", "push", "-q", w.url("bob/tool", "bob", "ssh"), "main", cwd=here)

    def test_a_full_disk(self):
        """A file system of 60 MB. What was confirmed stays, what was not leaves nothing broken."""
        w = self.world(start=False)
        if subprocess.run(["unshare", "-rm", "true"], capture_output=True).returncode != 0:
            self.assertFalse(os.environ.get("CI"), "user namespaces do not work here")
            self.skipTest("user namespaces do not work here")
        moved = w.top / "before"
        w.data.rename(moved)
        w.data.mkdir()
        # Everything that looks at the disk has to do so inside.
        w.start("unshare", "-rm", "--propagation=private", "sh", "-c", f'mount -t tmpfs -o size=60m none {w.data} && cp -a {moved}/. {w.data}/ && exec "$@"', "sh")
        inside = Path(f"/proc/{w.server.process.pid}/root{w.data}")
        outside, w.data = w.data, inside
        done = {}
        for way in WAYS:
            r = w.create(way)["id"]
            url = w.url(f"bob/{way}", "bob", way)
            here = w.make(way, format="sha256")
            # Without room for another directory, the repository stays as it is, and takes the next push.
            with (w.data / "filler").open("wb", buffering=0) as f:
                try:
                    while True:
                        f.write(bytes(4096))
                except OSError:
                    pass
            w.git("bob", "push", "-q", url, "main", cwd=here, ok=False)
            (w.data / "filler").unlink()
            self.assertEqual((w.format(r), w.refs(r)), ("sha1", {}))
            w.git("bob", "push", "-q", url, "main", cwd=here)
            self.assertEqual(w.format(r), "sha256")
            done[r] = w.refs(r)
            w.commit(here, "too much", size=70_000_000)
            w.git("bob", "push", "-q", url, "main", cwd=here, ok=False)
            until(lambda: not list(w.directory(r).rglob("tmp_objdir*")))
            self.assertEqual(w.refs(r), done[r])
            # Smaller and smaller pieces, until not even the database has room.
            filler = w.data / "filler"
            with filler.open("wb", buffering=0) as f:
                try:
                    while True:
                        f.write(bytes(4096))
                except OSError:
                    pass
            w.git(None, "reset", "-q", "--hard", "HEAD~1", cwd=here)
            for n in range(8):
                new = w.commit(here, f"small {n}")
                if w.git("bob", "push", "-q", url, "main", cwd=here, ok=None).returncode == 0:
                    done[r] = {"refs/heads/main": new}
                with filler.open("ab") as f:
                    f.truncate(max(0, filler.stat().st_size - 4096 * 2 ** n))
            filler.unlink()
            # With room again, pushes work, without a restart.
            new = w.commit(here, "at last")
            w.git("bob", "push", "-q", url, "main", cwd=here)
            self.assertEqual(w.check(r), {"refs/heads/main": new})
        # Every state that was confirmed is in the history.
        for r, refs in done.items():
            seen = {row[0] for row in w.query("SELECT new_target FROM ref_changes c JOIN events e ON e.id = event_id WHERE repository_id = ?", r)}
            self.assertLessEqual(set(refs.values()), seen)
        w.data = outside

    def test_a_data_directory_behind_a_link(self):
        w = self.world(start=False)
        w.data.rename(w.top / "real")
        w.data.symlink_to(w.top / "real")
        w.start()
        r = w.create("tool")["id"]
        for way in WAYS:
            here = w.make(way)
            w.commit(here, way)
            w.git("bob", "push", "-q", "--force", w.url("bob/tool", "bob", way), "main", cwd=here)
        w.check(r)
        self.assertEqual(len(w.kept(r)), 1)


class Backup(Case):
    """Backups and maintenance of a server at work, and a restored one."""

    def tool(self, *words, **more):
        r = subprocess.run([str(accounts.BINARY), *map(str, words)], env={"PATH": os.environ["PATH"]}, capture_output=True, encoding="utf-8", timeout=120, **more)
        self.assertEqual(r.returncode, 0, (words, r.stdout, r.stderr))
        return r.stdout

    def test_beside_pushes_and_back(self):
        w = self.world()
        # Each way with each format.
        places = [(n, WAYS[n % 2], w.create(f"tool{n}", object_format_name=FORMATS[n // 2])["id"], w.make(f"work{n}", format=FORMATS[n // 2])) for n in range(4)]
        told = {n: [] for n, *_ in places}
        stop = threading.Event()

        def push(place):
            n, way, _, here = place
            url = w.url(f"bob/tool{n}", "bob", way)
            while not stop.is_set():
                # Half of them replace the commit before, so that there is something to keep.
                if len(told[n]) % 2:
                    w.git(None, "reset", "-q", "--hard", "HEAD~1", cwd=here)
                made = w.commit(here, f"{n} {len(told[n])}")
                w.git("bob", "push", "-q", "--force", url, f"HEAD:refs/heads/b{len(told[n])}", "HEAD:refs/heads/main", cwd=here)
                told[n].append(made)

        backups = []
        (w.top / "backups").mkdir()
        with concurrent.futures.ThreadPoolExecutor() as pool:
            pushing = [pool.submit(push, p) for p in places]
            try:
                for n in range(3):
                    until(lambda n=n: min(map(len, told.values())) > n * 2 + 1 or any(p.done() for p in pushing), 60)
                    before = {k: list(v) for k, v in told.items()}
                    self.tool("backup", w.top / "backups", "--data", w.data)
                    backups.append((sorted((w.top / "backups").iterdir())[-1], before))
                    self.tool("maintenance", "run", *(["--full"] if n else []), "--data", w.data)
            finally:
                stop.set()
            for p in pushing:
                p.result()
        for _, _, r, _ in places:
            w.check(r)
        for path, _ in backups:
            self.tool("backup", "verify", path)
        w.server.stop()
        # The oldest is the one that was made with the most still to come.
        path, before = backups[0]
        w.data = w.top / "restored"
        self.tool("restore", path, "--data", w.data)
        w.start()
        for n, way, r, here in places:
            until(lambda r=r: w.query("SELECT count(*) FROM refs WHERE repository_id = ?", r)[0][0] == len(w.refs(r)))
            refs = w.check(r)
            for i, commit in enumerate(before[n]):
                self.assertEqual(refs[f"refs/heads/b{i}"], commit)
            w.git("bob", "push", "-q", "--force", w.url(f"bob/tool{n}", "bob", way), "HEAD:refs/heads/after", cwd=here)
            w.check(r)


class Shell(Case):
    def test_greeting_and_refusals(self):
        w = self.world()
        w.create("tool")

        def ssh(command, who="bob"):
            return subprocess.run([*w.env(who)["GIT_SSH_COMMAND"].split(" "), "-T", "-p", str(w.sshd.port), f"{ME}@127.0.0.1", *([command] if command else [])],
                                  capture_output=True, encoding="utf-8", timeout=30, stdin=subprocess.DEVNULL)

        hello = ssh("")
        self.assertIn("bob", hello.stderr)
        self.assertIn(f"git clone ssh://{ME}@127.0.0.1:{w.sshd.port}/", hello.stderr)
        self.assertEqual(hello.stdout, "")
        for command in ("ls", "git-upload-pack", "git-upload-pack 'bob/tool' x", "git-upload-pack '../../etc'", "git-shell 'bob/tool'"):
            refused = ssh(command)
            self.assertEqual((refused.returncode, refused.stdout), (128, ""), command)
            self.assertTrue(refused.stderr.strip(), command)
        # An archive, over the way that has one.
        here = w.make()
        w.git("bob", "push", "-q", w.url("bob/tool", "bob", "ssh"), "main", cwd=here)
        w.git("bob", "archive", "-o", w.work / "a.tar", f"--remote={w.url('bob/tool', 'bob', 'ssh')}", "main")
        self.assertIn(b"commit 0", (w.work / "a.tar").read_bytes())
        # What is in it can grow it to any size, up to what this server allows.
        (here / ".gitattributes").write_text("*.txt export-subst\nhidden export-ignore\n")
        (here / "hidden").write_text("x")
        (here / "a.txt").write_text("$Format:%H$\n")
        w.git("bob", "add", ".", cwd=here)
        w.git("bob", "commit", "-qm", "words " * 20_000, cwd=here)
        w.git("bob", "tag", "fine", cwd=here)
        (here / "b.txt").write_text("$Format:%B$" * 100)
        w.git("bob", "add", ".", cwd=here)
        w.git("bob", "commit", "-qm", "words " * 20_000, cwd=here)
        w.git("bob", "push", "-q", w.url("bob/tool", "bob", "ssh"), "main", "fine", cwd=here)
        w.server.stop()
        w.config.write_text(w.config.read_text() + "\n[git]\narchive_mb = 1\n")
        w.start()
        remote = f"--remote={w.url('bob/tool', 'bob', 'ssh')}"
        w.git("bob", "archive", "-o", w.work / "b.tar", remote, "fine")
        listed = subprocess.run(["tar", "-xOf", w.work / "b.tar", "a.txt"], capture_output=True, encoding="ascii", check=True).stdout
        self.assertEqual(listed.strip(), w.git(None, "rev-parse", "fine", cwd=here).stdout.strip())
        self.assertNotIn(b"hidden", (w.work / "b.tar").read_bytes().replace(b"hidden export-ignore", b""))
        said = w.git("bob", "archive", "-o", w.work / "c.tar", remote, "main", ok=False).stderr
        self.assertIn("larger than the server makes them", said)
        self.assertLess((w.work / "c.tar").stat().st_size, 3 << 20)
        # The key of a disabled account opens nothing.
        w.admin("person", "disable", "bob")
        self.assertEqual(ssh("").returncode, 255)


if __name__ == "__main__":
    if not SSHD:
        sys.exit("These tests need sshd: install openssh-server.")
    accounts.main(__name__, first=(
        "Limits.test_a_client_that_pauses",
        "Limits.test_slow_clients_keep_nobody_waiting",
        "Limits.test_a_git_that_takes_its_time",
        "Limits.test_a_large_file",
        "Trouble.test_a_server_that_stops",
        "Trouble.test_a_client_that_leaves",
        "Trouble.test_a_full_disk",
        "Limits.test_many_refs",
        "Trouble.test_a_push_finishes_before_the_stop",
        "Formats.test_the_first_push_chooses_sha256",
        "Formats.test_the_first_push_chooses_sha1",
        "Formats.test_a_kill_between_the_steps",
        "Formats.test_a_used_one_keeps_its_format",
    ))
