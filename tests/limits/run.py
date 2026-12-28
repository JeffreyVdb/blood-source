#!/usr/bin/env python3
"""How much memory and time Git and the server may use for what a repository holds, and that odd history never hides the rest.

    tests/limits/run.py [binary] [name...]    the tests whose name contains one of the names

Everything here is small to push. Python's standard library and git only.
"""

import contextlib
import http.client
import json
import os
import signal
import sys
import tempfile
import threading
import time
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from git.world import World, processes  # noqa: E402
from hooks.run import LOCAL, Receiver  # noqa: E402

WHO = "Ada <ada@example.org> 1700000000 +0000"
MIB = 1 << 20
OWN, API = "/api/blood-source/v1", "/api/v1"


def written_by(pid):
    """How much memory a process has written itself, without the files that it maps."""
    with contextlib.suppress(OSError):
        for line in Path(f"/proc/{pid}/status").read_text().splitlines():
            if line.startswith("RssAnon:"):
                return int(line.split()[1]) * 1024
    return 0


class Watch:
    """The most memory that any one Git of a world, and its server, had written meanwhile."""

    def __init__(self, world):
        self.world, self.git, self.server, self.over = world, 0, 0, threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True)

    def run(self):
        while not self.over.wait(0.02):
            self.git = max([self.git, *map(written_by, processes(self.world))])
            self.server = max(self.server, written_by(self.world.server.process.pid))

    def now(self):
        """What the server has written now."""
        return written_by(self.world.server.process.pid)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.over.set()
        self.thread.join()


class Case(accounts.unittest.TestCase):
    maxDiff = None

    def world(self, config=""):
        temporary = tempfile.TemporaryDirectory(prefix="bs-limits-", ignore_cleanup_errors=True)
        self.addCleanup(temporary.cleanup)
        w = World(Path(temporary.name).resolve(), people=("ada",), config=config, ssh=False)
        self.addCleanup(w.close)
        w.start()
        return w

    def repository(self, w, name="odd"):
        """A repository on the server and one here, each with the same two commits on `main`."""
        w.create(name, "ada", private=False)
        here = w.make(name, commits=2)
        w.git("ada", "push", "-q", w.url(f"ada/{name}", "ada", "http"), "main", cwd=here)
        return here

    # Objects as git itself would not write them.

    def add(self, w, here, kind, data):
        return w.git(None, "-c", "core.bigFileThreshold=1m", "hash-object", "-w", "-t", kind, "--literally", "--stdin", cwd=here,
                     stdin=data.decode("latin-1") if isinstance(data, bytes) else data).stdout.strip()

    def file(self, w, here, content):
        """The id of a file. `content` is bytes."""
        (w.work / "content").write_bytes(content)
        return w.git(None, "-c", "core.bigFileThreshold=1m", "hash-object", "-w", w.work / "content", cwd=here).stdout.strip()

    def tree(self, w, here, *entries):
        """`entries` are (mode, name, id), in the order of git."""
        (w.work / "tree").write_bytes(b"".join(f"{mode} {name}\0".encode() + bytes.fromhex(i) for mode, name, i in entries))
        return w.git(None, "hash-object", "-w", "-t", "tree", "--literally", w.work / "tree", cwd=here).stdout.strip()

    def head(self, w, here, name="HEAD"):
        return w.git(None, "rev-parse", name, cwd=here).stdout.strip()

    def commit(self, w, here, tree=None, parents=None, author=WHO, committer=WHO, more="", message="odd\n"):
        parents = [self.head(w, here, "main")] if parents is None else parents
        lines = [f"tree {tree or self.head(w, here, 'main^{tree}')}", *(f"parent {p}" for p in parents), f"author {author}", f"committer {committer}"]
        return self.add(w, here, "commit", "\n".join(lines) + "\n" + more + "\n" + message)

    def push(self, w, here, *what, name="odd", ok=True):
        return w.git("ada", "push", "-q", w.url(f"ada/{name}", "ada", "http"), *what, cwd=here, ok=ok)

    def get(self, w, path, want=200):
        status, text, _ = w.raw("GET", path, Authorization="token " + w.tokens["ada"])
        self.assertEqual(status, want, (path, text[:300], w.server.problems()[-3:]))
        return json.loads(text) if text[:1] in (b"{", b"[") else text


class Size(Case):
    def many(self, w, here):
        """A tree with a million files, of which only a few are different."""
        tree = self.tree(w, here, *(("100644", f"f{n}", self.file(w, here, b"x\n")) for n in range(10)))
        for _ in range(5):
            tree = self.tree(w, here, *(("40000", f"d{n}", tree) for n in range(10)))
        return tree

    def test_a_commit_of_very_many_files(self):
        w = self.world()
        here = self.repository(w)
        many = self.commit(w, here, self.many(w, here))
        self.push(w, here, f"{many}:refs/heads/many")
        with Watch(w) as seen:
            shown = self.get(w, f"{OWN}/page/ada/odd/commit/{many}?patient=1")
            self.assertIn('"too_large":true', json.dumps(shown, separators=(",", ":")))
            for ending in ("diff", "patch"):
                self.get(w, f"/ada/odd/commit/{many}.{ending}", 413)
            # What does not compare works as with any other.
            self.get(w, f"{OWN}/page/ada/odd/commits/branch/many")
            self.get(w, f"{OWN}/page/ada/odd/src/branch/many/d1/d2")
            self.get(w, f"{API}/repos/ada/odd/contents/d1?ref=many")
        self.assertLess(seen.git, 100 * MIB)
        self.assertLess(seen.server, 300 * MIB)

    def test_mail_counts_the_whole_series(self):
        w = self.world()
        here = self.repository(w)
        main = self.head(w, here)
        trees = [self.head(w, here, "main^{tree}"), self.head(w, here, "main~1^{tree}")]
        last = main
        for n in range(1, 130):
            last = self.commit(w, here, trees[n % 2], [last], message=f"Change {n}\n")
            if n in (40, 129):
                name = f"series-{n}"
                self.push(w, here, f"{last}:refs/heads/{name}")
                pr = w.ask("ada", "POST", "repos/ada/odd/pulls", {"title": name, "head": name, "base": "main"}, 201)
                url = f"{API}/repos/ada/odd/pulls/{pr['number']}"
                status, body, _ = w.raw("GET", url + ".patch")
                if n == 40:
                    self.assertEqual((status, body.count(b"Subject: [PATCH")), (200, n))
                else:
                    self.assertEqual(status, 413)
                    self.assertNotIn(b"Subject: [PATCH", body)
                self.assertEqual(w.raw("HEAD", url + ".patch")[0], status)
                self.assertEqual(w.raw("GET", url + ".diff")[0], 200)

    def test_a_webhook_for_it(self):
        w, listener = self.world(LOCAL), Receiver()
        self.addCleanup(listener.close)
        here = self.repository(w)
        w.ask("ada", "POST", "repos/ada/odd/hooks", {"type": "forgejo", "active": True, "events": ["push"], "config": {"url": listener.url("/ok"), "content_type": "json"}}, 201)
        many, after = self.commit(w, here, self.many(w, here)), self.commit(w, here, message="after it\n")
        self.push(w, here, f"{many}:refs/heads/many")
        self.push(w, here, f"{after}:refs/heads/after")
        # Each comes once, and only the lists of files are missing.
        got = {g.json["ref"]: g.json for g in listener.wait(2)}
        self.assertEqual(set(got), {"refs/heads/many", "refs/heads/after"})
        time.sleep(1)
        self.assertEqual(len(listener.at()), 2)
        [commit] = got["refs/heads/many"]["commits"]
        self.assertEqual((commit["id"], commit["added"] or [], commit["modified"] or [], commit["removed"] or []), (many, [], [], []))

    def test_large_files(self):
        w = self.world()
        here = self.repository(w)
        lines = self.tree(w, here, ("100644", "lines", self.file(w, here, b"a\n" * (6 * MIB))))
        large = self.commit(w, here, lines)
        zeros = self.tree(w, here, ("100644", "zeros", self.file(w, here, bytes(450 * MIB))))
        larger = self.commit(w, here, zeros)
        self.push(w, here, f"{large}:refs/heads/large", f"{larger}:refs/heads/larger")
        back = self.commit(w, here, lines, [larger])
        self.push(w, here, f"{back}:refs/heads/back")
        pr = w.ask("ada", "POST", "repos/ada/odd/pulls", {"title": "Revised", "head": "back", "base": "main"}, 201)
        with Watch(w) as seen:
            self.get(w, f"{API}/repos/ada/odd/pulls/{pr['number']}.patch", 413)
            for commit in (large, larger):
                self.get(w, f"{OWN}/page/ada/odd/commit/{commit}?patient=1")
            self.get(w, f"{OWN}/repos/ada/odd/blame?ref={large}&path=lines", 413)
            self.get(w, f"/ada/odd/commit/{larger}.diff", 413)
        # That of Ubuntu 24.04 loads a file before it says that it is binary. Then it is one of the few that may use much.
        is_old = w.git(None, "version", cwd=here).stdout.startswith("git version 2.43.")
        self.assertLess(seen.git, (500 if is_old else 100) * MIB)

    def test_many_large_answers(self):
        w = self.world()
        here = self.repository(w)
        large = self.commit(w, here, self.tree(w, here, ("100644", "large", self.file(w, here, os.urandom(5_900_000)))))
        self.push(w, here, f"{large}:refs/heads/large")
        got = []

        def ask():
            for _ in range(2):
                got.append(w.raw("GET", f"{API}/repos/ada/odd/contents/large?ref=large")[0])

        with Watch(w) as seen:
            threads = [threading.Thread(target=ask) for _ in range(48)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
        self.assertLessEqual(set(got), {200, 503})
        self.assertGreaterEqual(got.count(200), 48)
        # Each is 6 MB, and several times that until it is sent. Neither they nor what they leave add up.
        self.assertLess(seen.server, 500 * MIB)

    def test_many_long_listings(self):
        w = self.world()
        here = self.repository(w)
        self.repository(w, "calm")
        many = self.commit(w, here, self.many(w, here))
        self.push(w, here, f"{many}:refs/heads/many")
        got, over = [], threading.Event()

        def ask():
            while not over.is_set():
                got.append(w.raw("GET", f"{API}/repos/ada/odd/git/trees/{many}?recursive=1")[0])

        threads = [threading.Thread(target=ask) for _ in range(64)]
        for t in threads:
            t.start()
        try:
            time.sleep(2)
            for _ in range(6):
                self.get(w, f"{OWN}/page/ada/calm")
        finally:
            over.set()
            for t in threads:
                t.join()
        self.assertLessEqual(set(got), {200, 503})
        self.assertIn(200, got)

    def test_a_list_of_long_messages(self):
        w = self.world()
        here = self.repository(w)
        last = self.head(w, here)
        for n in range(30):
            last = self.commit(w, here, parents=[last], message=f"number {n}\n\n" + "word " * 200_000)
        self.push(w, here, f"{last}:refs/heads/long")
        status, text, _ = w.raw("GET", f"{API}/repos/ada/odd/commits?sha=long&limit=50", Authorization="token " + w.tokens["ada"])
        self.assertEqual(status, 200)
        self.assertLess(len(text), 10 * MIB)
        commits = json.loads(text)
        self.assertEqual(len(commits), 32)
        self.assertEqual([c["commit"]["message"].split("\n")[0] for c in commits[:30]], [f"number {n}" for n in reversed(range(30))])
        self.assertTrue(commits[29]["commit"].get("message_cut") or commits[29].get("message_cut"), list(commits[29]))
        self.assertFalse("message_cut" in json.dumps(commits[30]))

    def test_a_push_that_takes_too_long(self):
        w = self.world("[git]\npush_cpu_seconds = 1\n")
        here = self.repository(w)
        before = w.check(1)
        slow = self.commit(w, here, self.tree(w, here, ("100644", "zeros", self.file(w, here, bytes(1500 * MIB)))))
        said = self.push(w, here, f"{slow}:refs/heads/slow", ok=False).stderr
        self.assertIn("more processor time than this server allows (git.push_cpu_seconds)", said)
        self.assertEqual(w.check(1), before)
        self.push(w, here, f"{self.commit(w, here)}:refs/heads/quick")
        self.assertEqual(set(w.check(1)), {"refs/heads/main", "refs/heads/quick"})


class Odd(Case):
    """Git takes this history, and people bring it from elsewhere."""

    PAGES = (f"{OWN}/page/ada/odd", f"{OWN}/page/ada/odd/branches", f"{OWN}/page/ada/odd/tags", f"{OWN}/page/ada/odd/commits/branch/main",
             f"{OWN}/page/ada/odd/graph", f"{API}/repos/ada/odd/branches", f"{API}/repos/ada/odd/tags", f"{API}/repos/ada/odd/commits",
             f"{OWN}/page/ada/odd/commits/branch/odd", f"{API}/repos/ada/odd/commits?sha=odd", f"{OWN}/repos/ada/odd/refs?kind=branch&q=")

    def all_there(self, w):
        for page in self.PAGES:
            self.get(w, page)
        self.assertEqual({b["name"] for b in self.get(w, f"{API}/repos/ada/odd/branches")}, {"main", "odd"})

    def test_dates(self):
        w = self.world()
        here = self.repository(w)
        for n, date in enumerate(("0 -2359", "9223372036854775806 +1400", "72057594037927936 +0000", "99999999999999999999999 +0000")):
            with self.subTest(date):
                who = f"Ada <ada@example.org> {date}"
                odd = self.commit(w, here, author=who, committer=who)
                tag = self.add(w, here, "tag", f"object {odd}\ntype commit\ntag v{n}\ntagger {who}\n\nodd\n")
                pushed = self.push(w, here, f"+{odd}:refs/heads/odd", f"{tag}:refs/tags/v{n}", ok=None)
                if pushed.returncode != 0:
                    # Git itself refuses numbers that it cannot hold. Then nothing may have changed.
                    self.assertIn("date", pushed.stderr.lower())
                    continue
                self.all_there(w)
                self.get(w, f"{OWN}/page/ada/odd/commit/{odd}")
                self.get(w, f"/ada/odd/commit/{odd}.diff")
                self.assertIn(w.raw("GET", f"/ada/odd/commit/{odd}.patch")[0], (200, 422))
                # The files of an archive get a date that every format can hold.
                self.get(w, f"/ada/odd/archive/{odd}.zip")

    def test_commits(self):
        w = self.world()
        here = self.repository(w)
        main = self.head(w, here)
        for name, odd in {
            "a header called parent behind the others": dict(more="parent xyz\n"),
            "very many parents": dict(parents=[main] * 25_000),
            "a header of 2 MiB": dict(more="gpgsig " + "x" * (2 * MIB) + "\n"),
        }.items():
            with self.subTest(name):
                commit = self.commit(w, here, message="what it says\n", **odd)
                self.push(w, here, f"+{commit}:refs/heads/odd")
                self.all_there(w)
                self.assertIn(w.raw("GET", f"/ada/odd/commit/{commit}.patch")[0], (200, 422))
                rows = self.get(w, f"{API}/repos/ada/odd/commits?sha=odd")
                self.assertEqual([r["sha"] for r in rows][0], commit)
                self.assertIn(main, [r["sha"] for r in rows])
                self.assertEqual(rows[0]["commit"]["message"].strip(), "what it says")

    def test_paths(self):
        w = self.world()
        here = self.repository(w)
        file = self.file(w, here, b"x\n")
        long = self.tree(w, here, ("100644", "a-name-of-its-own", file))
        odd = self.commit(w, here, self.tree(w, here, ("100644", "file", file), ("40000", "n" * 4090, long)))
        self.push(w, here, f"{odd}:refs/heads/odd")
        self.all_there(w)
        shown = json.dumps(self.get(w, f"{OWN}/page/ada/odd/commit/{odd}?patient=1"), separators=(",", ":"))
        self.assertIn('"left_out":1', shown)
        self.assertIn('"path":"file"', shown)
        self.get(w, f"{OWN}/repos/ada/odd/files?commit={odd}")


class Locks(Case):
    def test_a_killed_push_leaves_no_lock(self):
        w = self.world()
        here = self.repository(w)
        before = w.check(1)
        lock = w.directory(1) / "refs" / "heads" / "main.lock"
        # A push of which only the beginning arrives: the server starts Git once it has 64 KiB of one. The pack has one
        # file of 1.9 MB, so Git waits for the rest of it.
        head = self.head(w, here)
        line = f"{head} {'1' * 40} refs/heads/main\0 report-status object-format=sha1".encode()
        link = http.client.HTTPConnection(w.server.address, timeout=30)
        self.addCleanup(link.close)
        link.putrequest("POST", "/ada/odd.git/git-receive-pack")
        for name, value in {"Authorization": accounts.basic("x", w.tokens["ada"]), "Content-Type": "application/x-git-receive-pack-request", "Content-Length": "2000000"}.items():
            link.putheader(name, value)
        link.endheaders()
        size = 1_900_000
        kind = bytes([0xB0 | size & 15, 0x80 | size >> 4 & 127, 0x80 | size >> 11 & 127, size >> 18])
        pack = b"PACK" + (2).to_bytes(4, "big") + (1).to_bytes(4, "big") + kind + zlib.compress(os.urandom(size))
        link.send(b"%04x" % (len(line) + 4) + line + b"0000" + pack[:100_000])
        until = time.monotonic() + 20
        while not (running := [p for p in processes(w) if b"receive-pack" in Path(f"/proc/{p}/cmdline").read_bytes()]):
            self.assertLess(time.monotonic(), until, "Git did not start")
            time.sleep(0.02)
        # As if it had been in the middle of changing the branch.
        lock.touch()
        for pid in running:
            with contextlib.suppress(ProcessLookupError):
                os.kill(pid, signal.SIGKILL)
        link.close()
        while w.query("SELECT 1 FROM pushes WHERE state = 'open'"):
            self.assertLess(time.monotonic(), until, "the push did not end")
            time.sleep(0.02)
        w.commit(here)
        self.push(w, here, "main")
        self.assertFalse(lock.exists())
        self.assertNotEqual(w.check(1), before)


if __name__ == "__main__":
    accounts.main(__name__)
