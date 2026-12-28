#!/usr/bin/env python3
"""Keeping a repository small: hints and the limit for pushes, the setup, and what the settings say: tests/lfs/keeping_small.py [binary] [name...]. run.py runs them too."""

import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from programs import write_program  # noqa: E402
from lfs.world import PEOPLE, Case, Clocked, pointer, sha, until  # noqa: E402

MB = 1_000_000


def noise(size):
    """Bytes that do not get smaller."""
    return b"\0" + os.urandom(size - 1)


class Keeping(Case):
    def own(self, w, method, path, body=None, who="bob", status=200, repo="bob/tool"):
        got, text, _ = w.call(method, f"api/blood-source/v1/repos/{repo}/large-files{path}", body, headers={"Authorization": "token " + w.tokens[who], "Content-Type": "application/json", "Accept": "application/json"})
        self.assertEqual(got, status, text)
        return json.loads(text) if text else None

    def push(self, w, where, way="http", branch="main", repo="bob/tool", ok=True):
        r = subprocess.run(["git", "push", w.url(f"{repo}.git", "bob", way), branch], cwd=where, env=w.env("bob"), capture_output=True, encoding="utf-8", timeout=120)
        self.assertEqual(r.returncode == 0, ok, r.stderr)
        # A terminal shows what the server says behind "remote:".
        return "\n".join(line.removeprefix("remote:").strip() for line in r.stderr.split("\n") if line.startswith("remote:"))


class Pushes(Keeping):

    def test_names_in_a_hint_are_harmless(self):
        w = self.world(ssh=False)
        w.create("tool")
        here = w.make("here")
        w.lfs_commit(here, {'a $(reboot) `x`.p"n\x1b[31mg': noise(3 * MB), "-x": noise(3 * MB), "big": noise(3 * MB)})
        said = self.push(w, here)
        self.assertIn('git lfs track "big"', said)
        self.assertNotIn("\x1b", said)
        self.assertNotIn("$(reboot)", said.split("git lfs track")[1])


class Unused(Clocked, Keeping):
    def remove(self, w):
        """Asks for the unused files to go, and answers what became of that."""
        asked = self.own(w, "DELETE", "/unused", status=202)
        self.assertEqual((asked["looking"], asked["failed"]), (True, False))
        done = until(lambda: (r := self.own(w, "GET", "")["removal"]) and not r["looking"] and r, 60)
        self.assertFalse(done["failed"])
        self.assertIsNotNone(done["ended_at"])
        return done["count"], done["bytes"]

    def test_by_hand(self):
        w = self.world()
        w.create("tool")
        used, pushed, hidden, wanted, other = (word * 1000 for word in (b"used", b"pushed", b"hidden", b"wanted", b"other"))
        for data in (used, pushed, hidden, wanted, other):
            w.upload("bob/tool", data)
        w.contents("bob/tool", "a", pointer(used))
        # The daily look does not read files over 4 KiB, so it marks a file that only such a one names.
        w.contents("bob/tool", "log.txt", b"words\n" * 2000 + pointer(hidden) + b"words\n" * 2000)
        self.assertIsNone(self.own(w, "GET", "")["removal"])
        self.assertEqual(self.remove(w), (0, 0))
        self.pass_days(1)
        w.run_task()
        self.assertEqual(self.own(w, "GET", "")["unused"], 4)
        self.own(w, "DELETE", "/unused", who="dave", status=404)
        # A push since then brought a pointer to one, and an upload says that somebody needs another.
        w.contents("bob/tool", "b", pointer(pushed))
        w.upload("bob/tool", wanted)
        self.assertEqual(self.remove(w), (1, len(other)))
        for data in (used, pushed, hidden, wanted):
            self.assertEqual(w.get("bob/tool", data, "bob")[1], data)
        self.assertEqual(w.get("bob/tool", other, "bob")[0], 404)
        page = w.ask_site("GET", "api/blood-source/v1/page/bob/tool/settings/large-files", who="bob")
        self.assertEqual((page["large_files"]["removal"]["count"], page["large_files"]["count"]), (1, 4))
        # The disk keeps it for another 30 days, and an upload brings it back.
        self.assertTrue(w.large(other).exists())
        w.upload("bob/tool", other)
        self.assertEqual(w.get("bob/tool", other, "bob")[1], other)

    def racing(self, config=""):
        """A server with a Git that can be told what it does while it lists all objects. Each time it writes a line to `seen`. If there is a
        file `wait`, it lists nothing until that is gone. If there is a file `act`, that is a script to run in place of the list."""
        w = self.world()
        r = w.create("tool", private=False)["id"]
        program, act, wait, seen = (w.top / name for name in ("git", "act", "wait", "seen"))
        write_program(program, f"""#!/bin/sh
case "$* " in *"cat-file --batch-all-objects "*)
    echo list >> {seen}
    while [ -e {wait} ]; do sleep 0.05; done
    if [ -e {act} ]; then . {act}; exit 0; fi;;
*" fetch "*)
    if [ -e {w.top}/fetches ]; then
        echo fetch >> {w.top}/fetches
        while [ -e {w.top}/fetches ]; do sleep 0.05; done
    fi;;
esac
exec git "$@"
""")
        w.first_look()
        w.server.stop()
        text = f'\n[git]\nprogram = "{program}"\n'
        if config:
            w.config.write_text(text + config)
        else:
            with w.config.open("a") as f:
                f.write(text)
        w.start(**self.settings)
        return w, r, act, wait, seen

    def loose(self, w, r):
        return {p.name for p in w.directory(r).glob("objects/??/*")}

    def marks(self, w, repository=None):
        """The files with a mark, of all repositories or of one."""
        return {oid for (oid,) in w.query("SELECT sha256 FROM lfs_files WHERE unused_since IS NOT NULL AND repository_id = coalesce(?, repository_id)", repository)}

    def kept(self, w):
        """How often the log says that a repository keeps all of its files, and why."""
        return [line for line in list(w.server.lines) if line and "keeps all of them" in line["msg"]]

    def a_look_in_vain(self, w):
        """A daily look that has to end without a result: nothing gets a mark. Answers what the log says of it."""
        before, marks = len(self.kept(w)), self.marks(w)
        w.start_task("large-files")
        until(lambda: self.marks(w) != marks or len(self.kept(w)) > before, 60)
        self.assertEqual(self.marks(w), marks)
        self.assertEqual(w.query("SELECT ended_at FROM lfs_looks"), [(None,)])
        return json.dumps(self.kept(w)[before])

    def a_removal_in_vain(self, w):
        """The same for somebody who does not want to wait. Answers the reason."""
        task = lambda: (w.query("SELECT state, attempts FROM tasks WHERE kind = 'unused-files'") or [("gone", 0)])[0]  # noqa: E731
        state, tries = task()
        ends = w.query("SELECT ended_at FROM lfs_removals")
        self.own(w, "DELETE", "/unused", status=202)
        # One that has failed for good begins at 0.
        tries = 0 if state == "failed" else tries
        until(lambda: (now := task())[0] in ("gone", "failed") or (now[0] == "waiting" and now[1] > tries), 60, task)
        [(problem, end)] = w.query("SELECT problem, ended_at FROM lfs_removals")
        self.assertIn((end,), ends or [(None,)])
        self.assertIsNotNone(problem)
        return problem

    def test_a_list_that_may_not_be_whole(self):
        """What Git leaves out of its list without failing is not unused: neither for the daily look nor for whoever does not want to wait."""
        w, r, act, _, seen = self.racing()
        objects = w.directory(r) / "objects"
        named, hidden = b"named" * 1000, b"hidden" * 1000
        for data in (named, hidden):
            w.upload("bob/tool", data)
        w.contents("bob/tool", "a", pointer(named))
        w.contents("bob/tool", "log.txt", b"words\n" * 2000 + pointer(hidden))
        self.pass_days(1)
        w.run_task()
        self.assertEqual(self.marks(w), {sha(hidden)})
        some = 'git "$@" | grep "^commit "\n'
        again = 'for f in {}; do cp -p "$f" "$f.new" && mv -f "$f.new" "$f"; done\n'
        cases = {
            # Somebody packs by hand.
            "loose objects went": (f"git --git-dir={w.directory(r)} repack -d -q\n{some}", "went"),
            # The same names again, and other files.
            "loose objects came back": (again.format(f"{objects}/??/*") + some, "changed meanwhile"),
            "an index came back": (again.format(f"{objects}/pack/*.idx") + some, "changed meanwhile"),
            "a pack came back": (again.format(f"{objects}/pack/*.pack") + some, "changed meanwhile"),
            "Git says something": (f"{some}echo 'error: index file x.idx is too small' >&2\n", "is too small"),
        }
        for n, (name, (script, reason)) in enumerate(cases.items()):
            with self.subTest(name):
                w.git(None, "repack", "-d", "-q", cwd=w.directory(r))
                w.contents("bob/tool", f"new-{n}", b"new\n")
                self.assertTrue(self.loose(w, r))
                seen.unlink()
                act.write_text(script)
                self.assertIn(reason, self.a_look_in_vain(w))
                w.contents("bob/tool", f"newer-{n}", b"newer\n")
                self.assertIn(reason, self.a_removal_in_vain(w))
                self.assertGreaterEqual(len(seen.read_text().split()), 2)
                act.unlink()
                # The thorough look finds the hidden one, and the daily one does not.
                self.assertEqual((self.remove(w), self.marks(w)), ((0, 0), set()))
                w.contents("bob/tool", f"newest-{n}", b"newest\n")
                w.run_task(result=None)
                self.assertEqual(self.marks(w), {sha(hidden)})
        for data in (named, hidden):
            self.assertEqual(w.get("bob/tool", data, "bob")[:2], (200, data))

    def test_what_is_saved_during_a_look(self):
        """Whoever uploads a file, hears that it is there, or gets it with a fork, can count on it: the look that goes on says nothing about it."""
        w, _, _, wait, seen = self.racing()
        uploaded, asked, shared, late, gone = (word * 1000 for word in (b"uploaded", b"asked", b"shared", b"late", b"gone"))
        w.upload("bob/tool", shared)
        w.contents("bob/tool", "a", b"a\n")
        fork = w.ask("carol", "POST", "repos/bob/tool/forks", {}, 202)["id"]
        for data in (uploaded, asked, gone):
            w.upload("carol/tool", data, "carol")
        ask = lambda: self.own(w, "DELETE", "/unused", who="carol", repo="carol/tool", status=202)  # noqa: E731
        ended = lambda: until(lambda: (r := self.own(w, "GET", "", who="carol", repo="carol/tool")["removal"]) and not r["looking"] and r, 60)  # noqa: E731
        for has_marks in (True, False):
            with self.subTest(has_marks=has_marks):
                if has_marks:
                    self.pass_days(1)
                    w.run_task()
                    self.assertEqual(self.marks(w, fork), {sha(x) for x in (uploaded, asked, shared, gone)})
                seen.unlink()
                wait.touch()
                ask()
                until(seen.exists, 60)
                w.upload("carol/tool", uploaded, "carol")
                self.assertNotIn("actions", w.batch("carol/tool", "upload", asked, who="carol")[1]["objects"][0])
                w.ask("carol", "POST", "repos/carol/tool/sync_fork", None, 204)
                # The clock was back for a moment, so this one seems to be older than the look.
                self.pass_days(-1 / 24)
                late += b"!"
                w.upload("carol/tool", late, "carol")
                self.pass_days(1 / 24)
                wait.unlink()
                self.assertEqual(ended()["count"], 1 if has_marks else 0)
                # Nobody saved the one of the first time again.
                self.assertEqual(self.marks(w, fork), set() if has_marks else {sha(late[:-1])})
                self.assertEqual(w.get("carol/tool", gone, "carol")[0], 404)
                for data in (uploaded, asked, shared, late):
                    self.assertEqual(w.get("carol/tool", data, "carol")[:2], (200, data))
        # The next look decides anew.
        self.pass_days(8)
        w.run_task()
        self.assertEqual(self.marks(w, fork), {sha(x) for x in (uploaded, asked, shared, late, late[:-1])})

    def set_clock(self, at):
        temporary = self.clock.with_suffix(".new")
        temporary.write_text(f"={at}")
        temporary.rename(self.clock)

    def test_a_clock_that_goes_back_during_a_look(self):
        w, _, _, wait, seen = self.racing()
        old, new = b"old" * 1000, b"new" * 1000
        w.upload("bob/tool", old)
        w.contents("bob/tool", "a", b"a\n")
        # Stay within a minute so that no second daily look is due.
        now = int(time.time() * 1000) + 1000
        self.set_clock(now)
        w.run_task()
        w.upload("bob/tool", new)
        self.set_clock(now + 30_000)
        seen.unlink()
        wait.touch()
        self.own(w, "DELETE", "/unused", status=202)
        until(seen.exists, 60)
        self.set_clock(now + 10_000)
        wait.unlink()

        def failed_task():
            return until(lambda: w.query("SELECT id FROM tasks WHERE kind = 'unused-files' AND state = 'failed'"), 60)

        [(task,)] = failed_task()
        failed = self.own(w, "GET", "")["removal"]
        self.assertFalse(failed["looking"])
        self.assertIn("Ask again", failed["message"])
        self.assertEqual((failed["failed"], failed["clock_ahead"], failed["ended_at"], failed["count"]), (True, True, None, 0))
        self.assertEqual(self.marks(w), {sha(old)})
        # A later mark now looks older than the request. Even after a restart and a retry of the task,
        # only a new request can take either file.
        w.contents("bob/tool", "b", b"b\n")
        w.run_task()
        self.assertEqual(self.marks(w), {sha(old), sha(new)})
        w.server.kill()
        self.set_clock(now + 40_000)
        w.start(BS_TEST_CLOCK=str(self.clock))
        w.ask_site("POST", f"api/blood-source/v1/admin/tasks/{task}/run")
        failed_task()
        self.assertEqual(self.own(w, "GET", "")["removal"], failed)
        self.assertEqual(self.marks(w), {sha(old), sha(new)})
        self.assertEqual(self.remove(w), (2, len(old) + len(new)))

    def test_the_clock_catches_up_before_removal(self):
        """The daily search marks a file after the request, while the clock says it is earlier."""
        w, r, _, wait, seen = self.racing()
        data = b"new" * 1000
        w.upload("bob/tool", data)
        w.contents("bob/tool", "a", b"a\n")
        now = int(time.time() * 1000) + 1000
        self.set_clock(now)
        wait.touch()
        w.start_task()
        until(seen.exists, 60)
        # Both tasks have the same thread. A change of less than a minute leaves the due time alone.
        self.set_clock(now + 30_000)
        self.own(w, "DELETE", "/unused", status=202)
        self.set_clock(now)
        wait.unlink()
        until(lambda: self.marks(w) == {sha(data)}, 60)
        self.assertTrue(self.own(w, "GET", "")["removal"]["looking"])
        self.set_clock(now + 40_000)
        w.start_task("cleanup")
        done = until(lambda: (x := self.own(w, "GET", "")["removal"]) and not x["looking"] and x, 60)
        self.assertEqual((done["failed"], done["count"]), (False, 0))
        self.assertEqual(w.has(r), {sha(data)})

    def test_when_git_is_damaged(self):
        """Nothing goes, and the settings say that it did not work."""
        w = self.world()
        r = w.create("tool")["id"]
        w.upload("bob/tool", b"unused" * 1000)
        w.contents("bob/tool", "a", b"a\n" * 50)
        self.pass_days(1)
        w.run_task()
        name = subprocess.run(["git", "rev-parse", "main:a"], cwd=w.directory(r), env=w.env(None), capture_output=True, encoding="ascii", check=True).stdout.strip()
        one = w.directory(r) / "objects" / name[:2] / name[2:]
        one.chmod(0o600)
        self.assertNotEqual(one.read_bytes(), b"damaged")
        one.write_bytes(b"damaged")
        self.own(w, "DELETE", "/unused", status=202)
        found = until(lambda: (p := self.own(w, "GET", ""))["removal"]["failed"] and p, 60)
        self.assertEqual((found["count"], found["removal"]["count"], found["removal"]["ended_at"]), (1, 0, None))


class Setup(Keeping):

    def test_a_protected_branch(self):
        w = self.world(people=PEOPLE, ssh=False)
        w.create("tool", auto_init=True)
        w.ask("bob", "PUT", "repos/bob/tool/collaborators/carol", {"permission": "write"}, 204)
        w.ask("bob", "PUT", "repos/bob/tool/collaborators/dave", {"permission": "read"}, 204)
        w.ask("bob", "POST", "repos/bob/tool/branch_protections", {"rule_name": "main", "enable_push": False}, 201)
        self.assertFalse(self.own(w, "GET", "/setup", who="carol")["may_push"])
        self.own(w, "POST", "/setup", {"kinds": ["images"]}, who="carol", status=403)
        self.own(w, "POST", "/setup", {"kinds": ["images"], "propose": True}, who="dave", status=403)
        made = self.own(w, "POST", "/setup", {"kinds": ["images"], "propose": True}, who="carol", status=201)
        self.assertEqual((made["branch"], made["merge_request"]), ("large-files", 1))
        files = w.ask("bob", "GET", "repos/bob/tool/pulls/1/files")
        self.assertEqual([f["filename"] for f in files], [".gitattributes"])
        self.assertEqual(self.own(w, "POST", "/setup", {"kinds": ["images"], "propose": True}, who="carol", status=201)["branch"], "large-files-2")

    def test_what_is_there_is_not_written_over(self):
        w = self.world(ssh=False)
        w.create("tool", auto_init=True)
        w.contents("bob/tool", ".gitattributes", b"\xff\xfe*.x")
        self.own(w, "GET", "/setup", status=422)
        self.own(w, "POST", "/setup", {"kinds": ["images"]}, status=422)


if __name__ == "__main__":
    accounts.main(__name__)
