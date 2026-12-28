#!/usr/bin/env python3
"""Who last changed what, kept in files, from outside: tests/answers/run.py [binary] [name...]

A Git that takes a while for the whole search makes every directory worth a file. What pages say is
compared with `git log`, after pushes, forced pushes, restarts, damage, `kill -9` at random moments and
the deletion of the repository. Backups and `doctor` have to pass by the files.

BLOOD_SOURCE_TEST_SECONDS    how long the server is killed, 12 by default
BLOOD_SOURCE_TEST_SEED       repeat the choices of an earlier run. Its timing cannot be repeated
"""

import concurrent.futures
import contextlib
import http.client
import json
import os
import random
import shutil
import subprocess
import sqlite3
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from ages import trust_the_clock  # noqa: E402
from git.world import World  # noqa: E402

SECONDS = float(os.environ.get("BLOOD_SOURCE_TEST_SECONDS", "12"))
SEED = int(os.environ.get("BLOOD_SOURCE_TEST_SEED", random.randrange(1 << 32)))
PAGE = "/api/blood-source/v1/page/ada/r"
MOST = 8 * 1024 * 1024


class Case(accounts.Case):
    # What a Git does before and after some commands, as lines of a shell. `$log` is a file for notes.
    # Only the whole searches are slow. Both begin with these words.
    GIT = 'case " $* " in *" last-modified "*|*" --first-parent "*) sleep 0.05 ;; esac'
    PROCESSES = 0

    def setUp(self):
        super().setUp()
        git = self.dir / "slow-git"
        self.log = self.dir / "git-log"
        git.write_text(f"""#!/bin/sh
real="{shutil.which("git")}"
log="{self.log}"
{self.GIT}
exec "$real" "$@"
""")
        git.chmod(0o755)
        config = f'[git]\nprogram = "{git}"\nprocesses = {self.PROCESSES}\n[cache]\nmemory_mb = 0\n'
        self.w = World(self.dir, people=("ada",), config=config, ssh=False)
        self.addCleanup(self.w.close)
        self.w.start()
        self.number = self.w.create("r", "ada", private=False)["id"]
        self.here = self.w.make("here", 0)
        self.answers = self.w.data / "cache" / "last-commits"

    def commit(self, *names, text=None):
        for name in names:
            path = self.here / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"{text or random.random()}\n")
        self.w.git(None, "add", "-A", cwd=self.here)
        self.w.git(None, "commit", "-q", "-m", "x", cwd=self.here)
        return self.w.git(None, "rev-parse", "HEAD", cwd=self.here).stdout.strip()

    def push(self):
        self.w.git("ada", "push", "-q", "--force", self.w.url("ada/r", "ada", "http"), "HEAD:refs/heads/main", cwd=self.here)

    def said(self, commit, path=""):
        """What the page of a directory says, by the names of the entries."""
        status, body, _ = self.w.raw("GET", f"{PAGE}/src/commit/{commit}/{path}?patient=1")
        self.assertEqual(status, 200, body)
        d = json.loads(body)
        self.assertTrue(d["last_commits"]["complete"])
        return {e["name"]: d["last_commits"]["commits"][e["last"]]["id"] for e in d["entries"]}

    def right(self, commit, path=""):
        self.assertEqual(self.said(commit, path), self.wanted(commit, path), f"{commit}:{path}, seed {SEED}")

    def wanted(self, commit, path=""):
        """The same, asked of Git for each entry by itself."""
        names = self.w.git(None, "ls-tree", "--name-only", f"{commit}:{path}", cwd=self.here).stdout.split()
        return {n: self.w.git(None, "log", "-1", "--format=%H", commit, "--", f"{path}/{n}".lstrip("/"), cwd=self.here).stdout.strip() for n in names}

    def files(self):
        return sorted(p for p in self.answers.glob("*/*") if p.is_file())

    def key(self):
        return self.w.directory(self.number).name.removesuffix(".git")


class Tests(Case):
    def test_answers_outlive_a_restart_and_are_right(self):
        first = self.commit("a", "b", "d/x", "d/y")
        self.push()
        self.right(first)
        self.right(first, "d")
        self.assertEqual(len(self.files()), 2)
        self.assertEqual({p.stat().st_mode & 0o777 for p in self.files()}, {0o600})
        self.assertEqual({p.stat().st_mode & 0o777 for p in (self.answers, self.answers.parent, self.files()[0].parent)}, {0o700})
        self.w.server.kill()
        self.w.start()
        for names in (["a"], ["d/x"], ["e/f"], ["d/x", "b"]):
            head = self.commit(*names)
            self.push()
            self.right(head)
            self.right(head, "d")
        self.right(first)
        # A forced push: nothing that the files say leads to the new commit.
        self.w.git(None, "reset", "-q", "--hard", first, cwd=self.here)
        forced = self.commit("other")
        self.push()
        self.right(forced)
        # Damage of every file, one after the other in another way.
        for damage in (lambda b: b"", lambda b: b[:-1], lambda b: b[:len(b) // 2], lambda b: b.replace(b" f ", b" d ", 1), lambda b: b"\0" * len(b), lambda b: b + b):
            for file in self.files():
                file.write_bytes(damage(file.read_bytes()))
            self.right(forced)
            self.right(forced, "d")
        # Something else in the place of the directory: slower, and as right.
        shutil.rmtree(self.answers.parent)
        self.answers.parent.write_text("not a directory")
        self.right(forced)
        # The one that was killed may have been counting commits.
        self.assertEqual([line for line in self.w.server.problems() if not line["msg"].startswith("the last server ended during")], [])

    def test_a_stranger_cannot_fill_the_disk(self):
        """Thousands of directories, each with a name so long that the files are large, and old commits."""
        names = [f"dir-{n}/{'n' * 200}-{k}" for n in range(1500) for k in range(20)]
        lines = ["commit refs/heads/main\ncommitter A <a@x> 1700000000 +0000\ndata 1\nx\n"]
        lines += [f"M 100644 inline {name}\ndata 1\n{k % 10}\n" for k, name in enumerate(names)]
        for n in range(30):
            lines.append(f"commit refs/heads/main\ncommitter A <a@x> {1700000001 + n} +0000\ndata 1\nx\nM 100644 inline new-{n}\ndata 1\nx\n")
        self.w.git(None, "fast-import", "--quiet", "--force", cwd=self.here, stdin="".join(lines) + "\n")
        self.push_ref()
        commits = self.w.git(None, "rev-list", "main", cwd=self.here).stdout.split()
        # Old commits leave nothing behind.
        for c in commits[1:]:
            self.said(c)
            self.said(c, "dir-1")
        self.assertEqual(self.files(), [])
        with concurrent.futures.ThreadPoolExecutor(12) as pool:
            answers = list(pool.map(lambda n: self.w.raw("GET", f"{PAGE}/src/branch/main/dir-{n}?patient=1")[0], range(1500)))
        self.assertEqual(set(answers), {200})
        files = self.files()
        taken = sum((p.stat().st_size + 4095) // 4096 * 4096 for p in files)
        self.assertLessEqual(taken, MOST)
        self.assertGreater(taken, MOST * 3 // 4, "the test did not reach the limit")
        self.assertLess(len(files), 1500)

    def push_ref(self):
        self.w.git("ada", "push", "-q", "--force", self.w.url("ada/r", "ada", "http"), "main:refs/heads/main", cwd=self.here)

    def test_backups_and_doctor_pass_by_and_purging_takes_them_along(self):
        head = self.commit("a", "d/x")
        self.push()
        self.right(head)
        self.assertEqual(len(self.files()), 1)
        run = lambda *words: subprocess.run([str(accounts.BINARY), *map(str, words)], env={"PATH": os.environ["PATH"]}, capture_output=True, text=True, timeout=60)  # noqa: E731
        doctor = run("doctor", "--data", self.w.data)
        self.assertNotIn("cache", doctor.stdout + doctor.stderr)
        self.assertNotIn("PROBLEM", doctor.stdout)
        (self.dir / "backup").mkdir()
        made = run("backup", self.dir / "backup", "--data", self.w.data)
        self.assertEqual(made.returncode, 0, made.stderr)
        [backup] = (self.dir / "backup").glob("blood-source-*")
        self.assertEqual([p for p in backup.rglob("*") if "last-commits" in str(p)], [])
        self.assertEqual(run("backup", "verify", backup).returncode, 0)
        restored = self.dir / "restored"
        self.assertEqual(run("restore", backup, "--data", restored).returncode, 0)
        self.assertFalse((restored / "cache").exists())
        # Deleted, it can still come back. Gone for good, nothing of it stays.
        key = self.key()
        self.w.ask("ada", "DELETE", "repos/ada/r", want=204)
        self.w.server.stop()
        stray = self.answers / ("0" * 32)
        stray.mkdir()
        (self.answers / "unfinished").write_text("half")
        self.set_purge()
        self.w.start()
        end = time.monotonic() + 20
        while (self.answers / key).exists() or stray.exists() or (self.answers / "unfinished").exists():
            self.assertLess(time.monotonic(), end, "something of a repository that is gone is still there")
            time.sleep(0.05)
        self.assertEqual(self.w.query("SELECT count(*) FROM purges"), [(0,)])

    def set_purge(self):
        db = sqlite3.connect(self.w.data / "blood-source.db")
        with db:
            db.execute("UPDATE repositories SET purge_after = 1 WHERE deleted_at IS NOT NULL")
        db.close()
        trust_the_clock(self.w.data)
        self.make_clean_up_due()

    def make_clean_up_due(self):
        """It comes every hour, and then right after the next start. Only while no server runs."""
        db = sqlite3.connect(self.w.data / "blood-source.db")
        with db:
            [(self.cleaned,)] = db.execute("SELECT runs FROM schedules WHERE kind = 'cleanup'")
            db.execute("UPDATE schedules SET next_at = 0 WHERE kind = 'cleanup'")
        db.close()

    def wait_for_clean_up(self):
        end = time.monotonic() + 20
        while self.w.query("SELECT runs FROM schedules WHERE kind = 'cleanup' AND last_result IS NOT NULL")[:1] <= [(self.cleaned,)]:
            self.assertLess(time.monotonic(), end, "nothing was cleaned up")
            time.sleep(0.05)

    def test_a_private_repository_stays_private(self):
        head = self.commit("a", "d/x")
        self.push()
        self.right(head)
        self.assertEqual(len(self.files()), 1)
        self.w.ask("ada", "PATCH", "repos/ada/r", {"private": True}, want=200)
        for path in (f"src/commit/{head}/", "src/branch/main/", ""):
            status, body, _ = self.w.raw("GET", f"{PAGE}/{path}?patient=1")
            self.assertEqual(status, 404, body)
            self.assertNotIn(head, str(body))

    def test_killed_while_writing(self):
        """The server is killed while pages are read, their answers written, and commits pushed. Every page is
        right, and every push that was accepted is there."""
        dice, pauses = random.Random(SEED), random.Random(SEED)
        heads = [self.commit("a", "b", "d/x", "d/y")]
        self.push()
        # Every file that somebody saw between a start and a kill.
        written = set()
        kills, pushes, pages = 0, 0, 0
        end = time.monotonic() + SECONDS

        def read(path, stop):
            done = 0
            while not stop.is_set():
                # Answers are only kept for the newest commit. Without a file one is written, with one it goes on from there.
                if done % 2 == 0:
                    for file in self.files():
                        file.unlink(missing_ok=True)
                head = heads[-1]
                try:
                    said = self.said(head, path)
                except (OSError, ValueError, http.client.HTTPException):
                    continue  # it was killed
                self.assertEqual(said, self.wanted(head, path), f"{head}:{path}, seed {SEED}")
                for file in self.files():
                    with contextlib.suppress(FileNotFoundError):
                        about = file.stat()
                        written.add((file, about.st_ino, about.st_mtime_ns))
                done += 1
            return done

        def write(stop):
            done = 0
            while not stop.is_set():
                head = self.commit(*self.some(dice))
                if self.try_push():
                    heads.append(head)
                    done += 1
                    # An answer is only kept if its commit is still the newest when the search ends. Where pushes
                    # are quicker than searches, that would never be so.
                    stop.wait(pauses.uniform(0, 0.4))
            return done

        with concurrent.futures.ThreadPoolExecutor(5) as pool:
            # A busy machine may take longer than one round for a push.
            while time.monotonic() < end or (not pushes and time.monotonic() < end + 60):
                stop = threading.Event()
                jobs = [pool.submit(read, path, stop) for path in ("", "d", "", "d")]
                pushing = pool.submit(write, stop)
                time.sleep(random.Random(SEED + kills).uniform(0.1, 0.6 if pushes or kills < 5 else 3))
                self.w.server.kill()
                stop.set()
                # What went wrong in a thread comes out here.
                pages += sum(job.result(60) for job in jobs)
                pushes += pushing.result(60)
                kills += 1
                self.w.start()
                there = json.loads(self.w.raw("GET", PAGE)[1])["point"]["commit"]
                self.w.git(None, "merge-base", "--is-ancestor", heads[-1], there, cwd=self.here)
                self.push()
                now = self.w.git(None, "rev-parse", "HEAD", cwd=self.here).stdout.strip()
                heads.append(now)
                for path in ("", "d"):
                    self.right(now, path)
        self.assertGreater(kills, 5)
        self.assertGreater(pushes, 0)
        self.assertGreater(pages, 0)
        self.assertGreater(len(written), kills, "hardly anything was written while the server was killed")
        print(f"        seed {SEED}: {kills} kills, {pages} pages, {pushes} pushes, {len(written)} files written", flush=True)

    def some(self, dice):
        return dice.sample(["a", "b", "d/x", "d/z", "new"], dice.randint(1, 3))

    def try_push(self):
        return self.w.git("ada", "push", "-q", "--force", self.w.url("ada/r", "ada", "http"), "HEAD:refs/heads/main", cwd=self.here, ok=None).returncode == 0

    def test_links_lead_nowhere(self):
        """Tidying, purging and making room never leave the directory, whatever is a link there."""
        head = self.commit("a", "d/x")
        self.push()
        self.right(head)
        key = self.key()
        outside = self.dir / "outside"
        gone = "0" * 32
        for at in ("cache", "last-commits", key):
            shutil.rmtree(outside, ignore_errors=True)
            # As the directories of the answers, for wherever the link points to.
            theirs = [outside / "last-commits" / gone / "1", outside / gone / ("1" * 32), outside / ("2" * 32), outside / "last-commits" / "unfinished", outside / "unfinished"]
            for file in theirs:
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_text("theirs")
            self.w.server.stop()
            for place in (self.answers, self.answers.parent):
                if place.is_symlink():
                    place.unlink()
            shutil.rmtree(self.answers.parent, ignore_errors=True)
            link = {"cache": self.answers.parent, "last-commits": self.answers, key: self.answers / key}[at]
            link.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            link.symlink_to(outside)
            # The clean-up tidies, and pages are asked for, which would be kept.
            self.make_clean_up_due()
            self.w.start()
            self.wait_for_clean_up()
            self.right(head)
            time.sleep(1)
            self.assertEqual([file for file in theirs if not file.is_file()], [], f"{at} is a link")
            self.assertEqual(len([p for p in outside.rglob("*") if p.is_file()]), len(theirs), f"{at} is a link")
        # And while a repository goes for good, with its own directory as the link.
        self.w.ask("ada", "DELETE", "repos/ada/r", want=204)
        self.w.server.stop()
        self.set_purge()
        self.w.start()
        end = time.monotonic() + 20
        while self.w.query("SELECT count(*) FROM repositories") != [(0,)]:
            self.assertLess(time.monotonic(), end)
            time.sleep(0.05)
        time.sleep(0.5)
        self.assertEqual([file for file in theirs if not file.is_file()], [])


class Merges(Case):
    """What merges drop and bring back, with the search of this Git."""

    def tree(self, *parents, **files):
        """Commits exactly these files, and answers the id."""
        self.w.git(None, "read-tree", "--empty", cwd=self.here)
        for name, text in files.items():
            blob = self.w.git(None, "hash-object", "-w", "--stdin", cwd=self.here, stdin=text).stdout.strip()
            self.w.git(None, "update-index", "--add", "--cacheinfo", f"100644,{blob},{name}", cwd=self.here)
        tree = self.w.git(None, "write-tree", cwd=self.here).stdout.strip()
        words = [word for p in parents for word in ("-p", p)]
        return self.w.git(None, "commit-tree", tree, *words, "-m", "x", cwd=self.here).stdout.strip()

    def move(self, to):
        self.w.git(None, "update-ref", "refs/heads/main", to, cwd=self.here)
        self.push_ref()

    push_ref = Tests.push_ref

    def test_a_change_that_was_dropped_is_not_named(self):
        root = self.tree(f="1", g="1", h="1")
        kept = self.tree(root, f="2", g="1", h="1")
        back = self.tree(kept, f="1", g="1", h="1")
        other = self.tree(kept, f="2", g="2", h="1")
        dropped = self.tree(other, back, f="2", g="2", h="1")
        old = self.tree(root, f="1", g="1", h="2")
        end = self.tree(dropped, old, f="1", g="2", h="2")
        self.move(kept)
        self.assertEqual(self.said(kept), {"f": kept, "g": root, "h": root})
        self.assertEqual(len(self.files()), 1)
        self.move(end)
        self.assertEqual(self.said(end), {"f": root, "g": other, "h": old})

    def test_a_merge_that_is_as_before_both_sides_is_named(self):
        root = self.tree(f="1", g="1")
        one = self.tree(root, f="2", g="1")
        two = self.tree(root, f="3", g="1")
        merge = self.tree(one, two, f="1", g="1")
        self.move(merge)
        for _ in range(2):
            self.assertEqual(self.said(merge), {"f": merge, "g": root})


class MergesWithAnOlderGit(Merges):
    GIT = f'[ "$*" = version ] && {{ echo "git version 2.43.0"; exit; }}\n{Case.GIT}'


class OneProcess(Case):
    """The only slot for short questions is free while pages are prepared."""
    PROCESSES = 1
    GIT = 'case " $* " in *" last-modified "*) echo started >> "$log"; [ -e "$log-slow" ] && sleep 8 ;; esac'

    def test_a_push_does_not_wait_for_preparation(self):
        self.commit("a", "d/x")
        self.push()
        Path(f"{self.log}-slow").touch()
        # It is due for its first maintenance, which prepares the first page.
        self.w.server.stop()
        self.w.start()
        end = time.monotonic() + 30
        while not self.log.exists():
            self.assertLess(time.monotonic(), end, "nothing was prepared")
            time.sleep(0.05)
        self.commit("b")
        begin = time.monotonic()
        self.push()
        self.assertLess(time.monotonic() - begin, 5)
        # Nor does a stop.
        begin = time.monotonic()
        self.w.server.stop()
        self.assertLess(time.monotonic() - begin, 5)


class Together(Case):
    GIT = 'case " $* " in *" last-modified "*|*" --first-parent "*) echo started >> "$log"; sleep 1 ;; esac'

    def test_one_search_is_enough_for_many(self):
        old = self.commit("a", "d/x")
        self.commit("a")
        self.push()
        # Nothing is kept for an old commit, so each would search by itself.
        with concurrent.futures.ThreadPoolExecutor(12) as pool:
            answers = list(pool.map(lambda _: json.dumps(self.said(old), sort_keys=True), range(12)))
        self.assertEqual(set(answers), {json.dumps({"a": old, "d": old})})
        self.assertEqual(self.log.read_text().count("started"), 1)
        # Afterwards it is over, and nobody is given an old answer for something else.
        self.right(self.w.git(None, "rev-parse", "HEAD", cwd=self.here).stdout.strip())


class Lingering(Case):
    """A Git that says everything at once and then does not end."""
    GIT = 'case " $* " in *" last-modified "*|*" diff-tree "*|*" --topo-order "*) "$real" "$@"; r=$?; exec >&-; sleep 1; exit $r ;; esac'

    def test_a_page_does_not_fail_for_it(self):
        head = self.commit("a", "d/x")
        self.push()
        for path in ("", f"/src/commit/{head}/d"):
            status, body, _ = self.w.raw("GET", PAGE + path)
            self.assertEqual(status, 200, body)
        self.right(head)
        # From the kept answer on.
        head = self.commit("a")
        self.push()
        status, body, _ = self.w.raw("GET", PAGE)
        self.assertEqual(status, 200, body)
        self.right(head)


class LingeringOlderGit(Lingering):
    GIT = f'[ "$*" = version ] && {{ echo "git version 2.43.0"; exit; }}\n{Lingering.GIT}'


if __name__ == "__main__":
    accounts.main("__main__")
