#!/usr/bin/env python3
"""Who last changed what, kept in files, from outside: tests/answers/run.py [binary] [name...]

A Git that takes a while for the whole search makes every directory worth a file. What pages say is
compared with `git log`, after pushes, forced pushes, restarts, damage, `kill -9` at random moments and
the deletion of the repository. Backups and `doctor` have to pass by the files.

BLOOD_SOURCE_TEST_SECONDS    how long the server is killed, 12 by default
BLOOD_SOURCE_TEST_SEED       repeat the choices of an earlier run. Its timing cannot be repeated
"""

import json
import os
import random
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from git.world import World  # noqa: E402

SECONDS = float(os.environ.get("BLOOD_SOURCE_TEST_SECONDS", "12"))
SEED = int(os.environ.get("BLOOD_SOURCE_TEST_SEED", random.randrange(1 << 32)))
PAGE = "/api/blood-source/v1/page/ada/r"
MOST = 8 * 1024 * 1024


class Case(accounts.Case):
    def setUp(self):
        super().setUp()
        git = self.dir / "slow-git"
        # Only the whole searches are slow. Both begin with these words.
        git.write_text(f"""#!/bin/sh
case " $* " in *" last-modified "*|*" log -z --raw -t --no-abbrev "*) sleep 0.05 ;; esac
exec "{shutil.which("git")}" "$@"
""")
        git.chmod(0o755)
        self.w = World(self.dir, people=("ada",), config=f'[git]\nprogram = "{git}"\n[cache]\nmemory_mb = 0\n', ssh=False)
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
        names = self.w.git(None, "ls-tree", "--name-only", f"{commit}:{path}", cwd=self.here).stdout.split()
        want = {n: self.w.git(None, "log", "-1", "--format=%H", commit, "--", f"{path}/{n}".lstrip("/"), cwd=self.here).stdout.strip() for n in names}
        self.assertEqual(self.said(commit, path), want, f"{commit}:{path}, seed {SEED}")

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
        self.assertEqual(self.w.server.problems(), [])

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
        left = list(range(1500))
        failed = []

        def visit():
            while left:
                try:
                    n = left.pop()
                    status, _, _ = self.w.raw("GET", f"{PAGE}/src/branch/main/dir-{n}?patient=1")
                    assert status == 200
                except (IndexError, AssertionError) as e:
                    failed.append(e)

        threads = [threading.Thread(target=visit) for _ in range(12)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual([e for e in failed if isinstance(e, AssertionError)], [])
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
        import sqlite3
        db = sqlite3.connect(self.w.data / "blood-source.db")
        with db:
            db.execute("UPDATE repositories SET purge_after = 1 WHERE deleted_at IS NOT NULL")
        db.close()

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
        """Readers of two directories and pushes go on while the server is killed. Every answer is right."""
        dice = random.Random(SEED)
        heads = [self.commit("a", "b", "d/x", "d/y")]
        self.push()
        end, kills, wrong = time.monotonic() + SECONDS, 0, []
        while time.monotonic() < end:
            stop = threading.Event()

            def read(path):
                while not stop.is_set():
                    # So that each answer is written again.
                    for file in self.files():
                        file.unlink(missing_ok=True)
                    try:
                        self.said(heads[-1], path)
                    except (OSError, ValueError):
                        pass  # it was killed
                    except Exception as e:  # noqa: BLE001
                        if not stop.is_set():
                            wrong.append(e)
                    except AssertionError as e:
                        wrong.append(e)

            readers = [threading.Thread(target=read, args=(p,)) for p in ("", "d", "", "d")]
            for r in readers:
                r.start()
            time.sleep(dice.uniform(0.05, 0.4))
            self.w.server.kill()
            stop.set()
            for r in readers:
                r.join()
            kills += 1
            self.w.start()
            self.right(heads[-1])
            self.right(heads[-1], "d")
            heads.append(self.commit(dice.choice(["a", "b", "d/x", "d/z", "new"])))
            self.push()
            self.right(heads[-1])
        self.assertEqual(wrong, [], f"seed {SEED}")
        self.assertGreater(kills, 5)
        print(f"        seed {SEED}: {kills} kills", flush=True)


if __name__ == "__main__":
    accounts.main("__main__")
