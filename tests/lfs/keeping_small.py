#!/usr/bin/env python3
"""Keeping a repository small: hints and the limit for pushes, the setup, and what the settings say: tests/lfs/keeping_small.py [binary] [name...]. run.py runs them too."""

import base64
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from git.world import WAYS  # noqa: E402
from programs import write_program  # noqa: E402
from lfs.world import DAY, PEOPLE, Case, Clocked, pointer, sha, until  # noqa: E402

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
    def test_a_hint(self):
        w = self.world()
        w.create("tool")
        here = w.make("here")
        w.lfs_commit(here, {"a.txt": b"text\n", "small.png": noise(900_000)})
        for way in WAYS:
            with self.subTest(way=way):
                self.assertNotIn("large", self.push(w, here, way))
                w.lfs_commit(here, {f"{way}/one.png": noise(3 * MB), f"{way}/two.psd": noise(3 * MB), f"{way}/words.txt": b"many words\n" * 500_000}, way)
                said = self.push(w, here, way)
                self.assertIn("2 large files came in ordinary commits, 6.0 MB: ", said)
                self.assertIn(f"{way}/one.png", said)
                self.assertIn("Every clone gets them, for good.", said)
                self.assertRegex(said, r'git lfs track "\*\.(png|psd)" "\*\.(png|psd)"')
                self.assertNotIn("words.txt", said)
        # The same files again are nothing new, also where Git sends others as differences to them.
        big = (here / "http/one.png").read_bytes()
        w.lfs_commit(here, {"http/one.png": big + b"!", "copy.png": big}, "again")
        self.assertNotIn("large", self.push(w, here))
        # What git-lfs takes is no reason for a hint, and neither is a repository that takes nothing of it.
        w.track(here, "*.bin")
        w.lfs_commit(here, {"c.bin": noise(6 * MB)}, "lfs")
        self.assertNotIn("ordinary", self.push(w, here))
        self.own(w, "PUT", "", {"on": False}, status=204)
        w.lfs_commit(here, {"d.png": noise(6 * MB)}, "off")
        self.assertNotIn("ordinary", self.push(w, here))

    def test_names_in_a_hint_are_harmless(self):
        w = self.world(ssh=False)
        w.create("tool")
        here = w.make("here")
        w.lfs_commit(here, {'a $(reboot) `x`.p"n\x1b[31mg': noise(3 * MB), "-x": noise(3 * MB), "big": noise(3 * MB)})
        said = self.push(w, here)
        self.assertIn('git lfs track "big"', said)
        self.assertNotIn("\x1b", said)
        self.assertNotIn("$(reboot)", said.split("git lfs track")[1])

    def test_the_limit(self):
        w = self.world(people=PEOPLE)
        r = w.create("tool")["id"]
        for body, status in (({"most_in_commit": 5}, 422), ({}, 422), ({"most_in_commit": -1}, 422), ({"most_in_commit": 2 * MB}, 204)):
            self.own(w, "PUT", "", body, status=status)
        self.assertEqual(self.own(w, "GET", "")["most_in_commit"], 2 * MB)
        here = w.make("here")
        w.lfs_commit(here, {"a.txt": b"text\n", "fits.bin": noise(2 * MB)})
        self.push(w, here)
        before = w.refs(r)
        # Zeros are small on the way, and large in every working copy.
        w.lfs_commit(here, {"art/a.psd": noise(3 * MB), "art/zeros.raw": bytes(4 * MB)}, "large")
        w.lfs_commit(here, {"later.txt": b"more\n"}, "later")
        for way in WAYS:
            said = self.push(w, here, way, ok=False)
            self.assertIn('"art/zeros.raw" is too large: it is 4.0 MB, and a file in an ordinary commit can be at most 2.0 MB here. 1 more is too large as well.', said)
            self.assertIn("Nothing was pushed.", said)
            self.assertIn('git lfs migrate import --include="*.raw,*.psd"', said)
        self.assertEqual(w.refs(r), before)
        # The command does what it says.
        w.git(None, "remote", "add", "origin", w.url("bob/tool.git", "bob", "http"), cwd=here)
        w.git("bob", "fetch", "-q", "origin", cwd=here)
        w.git("bob", "lfs", "migrate", "import", "--include=*.raw,*.psd", cwd=here)
        self.push(w, here)
        self.assertIn(b"git-lfs", w.git(None, "show", "HEAD:art/a.psd", cwd=here).stdout.encode())
        # On the server too, where somebody writes through the API.
        content = {"content": base64.b64encode(noise(2 * MB + 1)).decode(), "message": "x"}
        status, text, _ = w.call("POST", "api/v1/repos/bob/tool/contents/api.bin", json.dumps(content), "bob", headers={"Content-Type": "application/json", "X-Blood-Source": "1"})
        self.assertEqual(status, 422, text)
        self.assertIn(b"at most 2.0 MB", text)
        self.own(w, "PUT", "", {"most_in_commit": 0}, status=204)
        w.lfs_commit(here, {"free.bin": noise(3 * MB)}, "free")
        self.push(w, here)

    def test_an_existing_file_does_not_count_again(self):
        """Only what is new is weighed, also when a limit comes later."""
        w = self.world(ssh=False)
        w.create("tool")
        here = w.make("here")
        old = noise(3 * MB)
        w.lfs_commit(here, {"old.bin": old})
        self.push(w, here)
        self.own(w, "PUT", "", {"most_in_commit": MB}, status=204)
        w.lfs_commit(here, {"copy.bin": old, "a.txt": b"a\n"}, "copy")
        self.push(w, here)
        w.lfs_commit(here, {"old.bin": old + b"one more byte"}, "changed")
        self.assertIn('"old.bin" is too large', self.push(w, here, ok=False))


    def test_a_new_file_among_many_old_ones(self):
        """Git adds the old versions, as what new ones are a difference to. They are larger, and more than a message names."""
        w = self.world(ssh=False)
        w.create("tool")
        here = w.make("here")
        # Git looks for a base among names that are alike, and tells these apart, so it finds the old version of each.
        old = {"old/" + "x".join(f"{n:03}"): noise(110_000) for n in range(260)}
        w.lfs_commit(here, old)
        self.push(w, here)
        self.own(w, "PUT", "", {"most_in_commit": 100_000}, status=204)
        w.lfs_commit(here, {**{name: data[:50_000] for name, data in old.items()}, "new.bin": noise(100_001)}, "smaller")
        self.assertIn('"new.bin" is too large', self.push(w, here, ok=False))
        w.git(None, "rm", "-q", "--cached", "new.bin", cwd=here)
        w.git(None, "commit", "-q", "--amend", "-m", "without", cwd=here)
        self.push(w, here)

    def test_a_slow_git_does_not_hold_up_a_push(self):
        """A hint gives up. A limit cannot, so the push is refused."""
        for limit in (None, MB):
            # All that came, what was there before, and the beginning of a file. That one is only for the words, not for the limit.
            for asked in ("--batch-all-objects *", "--batch-command *", "--batch -Z *"):
                with self.subTest(limit=limit, asked=asked):
                    w = self.world(start=False, ssh=False)
                    slow, on, seen = w.top / "git", w.top / "on", w.top / "seen"
                    # With a limit it fails at once, because the test cannot wait for the minute that it has.
                    act = "sleep 60" if limit is None else "exit 1"
                    write_program(slow, f'#!/bin/sh\nif [ -e {on} ]; then case "$* " in *"cat-file {asked[:-1]}"*) echo "$*" >> {seen}; {act};; esac; fi\nexec git "$@"\n')
                    with w.config.open("a") as f:
                        f.write(f'\n[git]\nprogram = "{slow}"\n')
                    w.start()
                    w.create("tool")
                    here = w.make("here")
                    if limit:
                        self.own(w, "PUT", "", {"most_in_commit": 9 * MB}, status=204)
                    w.lfs_commit(here, {"one.png": noise(3 * MB), "two.png": noise(3 * MB)})
                    on.touch()
                    began = time.monotonic()
                    said = self.push(w, here, ok=not limit or asked.startswith("--batch -Z"))
                    self.assertLess(time.monotonic() - began, 30)
                    self.assertTrue(seen.exists(), "that was never asked")
                    self.assertNotIn("Every clone gets them", said)

    def test_a_look_that_is_not_complete(self):
        """Git ends well when it cannot read an object, and only says so in its line. Nobody knows how large that one is."""
        ways = {"missing": "sed 's/^blob [0-9]* \\(.*\\)$/\\1 missing/'", "cut short": "head -c -1", "garbled": "sed 's/^blob /blob x/'",
                "with a word about it": "{ cat; echo 'error: index file x.idx is too small' >&2; }"}
        for limit in (None, 9 * MB):
            for name, change in ways.items():
                if name == "with a word about it" and not limit:
                    # A hint is worth less than that.
                    continue
                with self.subTest(limit=limit, name=name):
                    w = self.world(start=False, ssh=False)
                    program, on, seen = w.top / "git", w.top / "on", w.top / "seen"
                    write_program(program, f'#!/bin/sh\nif [ -e {on} ]; then case "$* " in *"cat-file --batch-all-objects "*) echo "$*" >> {seen}; git "$@" | {change}; exit;; esac; fi\nexec git "$@"\n')
                    with w.config.open("a") as f:
                        f.write(f'\n[git]\nprogram = "{program}"\n')
                    w.start()
                    r = w.create("tool")["id"]
                    here = w.make("here")
                    if limit:
                        self.own(w, "PUT", "", {"most_in_commit": limit}, status=204)
                    w.lfs_commit(here, {"one.png": noise(3 * MB), "two.png": noise(3 * MB)})
                    on.touch()
                    before = w.refs(r)
                    said = self.push(w, here, ok=not limit)
                    self.assertTrue(seen.exists(), "that was never asked")
                    self.assertNotIn("Every clone gets them", said)
                    on.unlink()
                    if limit:
                        self.assertEqual(w.refs(r), before)
                        self.push(w, here)


class Settings(Keeping):
    def test_where_files_are_used(self):
        w = self.world(ssh=False)
        w.create("tool")
        one, two, three = b"1" * 5000, b"2" * 4000, b"3" * 3000
        for n, data in enumerate((one, two, three)):
            w.upload("bob/tool", data)
        for name in ("a", "b/c", "b/d", "e", "f"):
            w.contents("bob/tool", name, pointer(one))
        w.contents("bob/tool", "two", pointer(two))
        page = w.ask_site("GET", "api/blood-source/v1/page/bob/tool/settings/large-files", who="bob")
        files = page["large_files"]["files"]
        self.assertEqual([(f["sha256"], f["paths"], f["places"]) for f in files], [(sha(one), ["a", "b/c", "b/d"], 5), (sha(two), ["two"], 1), (sha(three), [], 0)])
        self.assertEqual((page["large_files"]["count"], page["large_files"]["bytes"], page["large_files"]["unused"]), (3, 12000, 0))
        self.assertEqual((page["history"]["looking"], page["history"]["largest"], page["setup"]["branch"]), (False, [], "main"))
        self.assertIn("large-files", page["sections"])

    def test_locks(self):
        w = self.world(people=PEOPLE, ssh=False)
        r = w.create("tool", private=False)["id"]
        w.ask("bob", "PUT", "repos/bob/tool/collaborators/carol", {"permission": "write"}, 204)
        for who, path in (("bob", "a"), ("carol", "b"), ("carol", "c")):
            self.assertEqual(w.call("POST", "bob/tool.git/info/lfs/locks", {"path": path}, who)[0], 201)
        locks = self.own(w, "GET", "/locks", who="dave")["locks"]
        self.assertEqual([(k["path"], k["owner"]) for k in locks], [("a", "bob"), ("b", "carol"), ("c", "carol")])
        self.own(w, "DELETE", f"/locks/{locks[1]['id']}", who="dave", status=403)
        self.own(w, "DELETE", f"/locks/{locks[0]['id']}", who="carol", status=403)
        self.own(w, "DELETE", f"/locks/{locks[1]['id']}", who="carol", status=204)
        self.own(w, "DELETE", f"/locks/{locks[2]['id']}", status=204)
        self.own(w, "DELETE", f"/locks/{locks[2]['id']}", status=404)
        self.assertEqual(w.query("SELECT path FROM lfs_locks WHERE repository_id = ?", r), [("a",)])

    def test_the_largest_files_in_history(self):
        w = self.world(people=PEOPLE, ssh=False)
        w.create("tool")
        here = w.make("here")
        first, second = noise(2 * MB), noise(1 * MB)
        w.lfs_commit(here, {"old/a.bin": first, "b.bin": second, "c.txt": b"c\n"})
        w.git(None, "rm", "-q", "old/a.bin", cwd=here)
        w.git(None, "commit", "-qm", "gone", cwd=here)
        self.push(w, here)
        # What only a replaced commit had is still there for a while, and no name leads to it.
        w.git(None, "checkout", "-qb", "side", cwd=here)
        w.lfs_commit(here, {"side.bin": noise(3 * MB)}, "side")
        self.push(w, here, branch="side")
        self.assertEqual(self.own(w, "GET", "/history")["looking"], False)
        self.own(w, "POST", "/history", who="dave", status=404)
        self.assertTrue(self.own(w, "POST", "/history", status=202)["looking"])
        found = until(lambda: (h := self.own(w, "GET", "/history"))["ended_at"] and not h["looking"] and h, 60)
        self.assertEqual([(f["path"], f["size"]) for f in found["largest"][:3]], [("side.bin", 3 * MB), ("old/a.bin", 2 * MB), ("b.bin", MB)])
        self.assertEqual((found["files"], found["bytes"], found["failed"]), (5, 6 * MB + 2 + len("commit 0\n"), False))
        self.assertEqual(found["largest"][0]["id"], w.git(None, "rev-parse", "side:side.bin", cwd=here).stdout.strip())


class History(Keeping):
    def test_the_way_out_of_history(self):
        """The commands that docs/LARGE-FILES.md and the settings give."""
        w = self.world(ssh=False)
        w.create("tool")
        here = w.make("here")
        big = noise(MB)
        w.lfs_commit(here, {"a.psd": big, "a.txt": b"a\n"})
        w.git(None, "tag", "v1", cwd=here)
        w.git(None, "rm", "-q", "a.psd", cwd=here)
        w.git(None, "commit", "-qm", "gone", cwd=here)
        w.git(None, "branch", "side", cwd=here)
        url = w.url("bob/tool.git", "bob", "http")
        w.git("bob", "push", "-q", url, "main", "side", "v1", cwd=here)
        w.git("bob", "clone", "-q", "--bare", url, "tool.git")
        bare = w.work / "tool.git"
        w.git("bob", "lfs", "migrate", "import", "--everything", "--include=*.psd", cwd=bare)
        w.git("bob", "lfs", "push", "--all", "origin", cwd=bare)
        w.git("bob", "push", "-q", "--force", "--all", cwd=bare)
        w.git("bob", "push", "-q", "--force", "--tags", cwd=bare)
        w.git("bob", "clone", "-q", url, "fresh")
        for ref in ("origin/main", "origin/side", "v1"):
            self.assertEqual(w.git(None, "log", "--format=%s", ref, "--", "a.txt", cwd=w.work / "fresh").stdout, "files\n")
        self.assertEqual(w.git(None, "show", "v1:a.psd", cwd=w.work / "fresh").stdout.encode(), pointer(big))
        self.assertEqual(w.get("bob/tool", big, "bob")[1], big)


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
        w.start(BS_TEST_CLOCK=str(self.clock))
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

    def test_objects_that_git_does_not_say_are_missing(self):
        """In a pack that the server cannot read, and in another repository."""
        w = self.world()
        r = w.create("tool")["id"]
        repository = w.directory(r)
        w.contents("bob/tool", "a", b"a\n")
        only = b"only" * 1000
        w.upload("bob/tool", only)
        # No ref leads to its pointer, as after a push that replaced a branch. So it comes into a pack of its own.
        run = lambda *words, **more: subprocess.run(["git", *words], cwd=repository, env=w.env(None), capture_output=True, check=True, **more).stdout.decode().strip()  # noqa: E731
        lost = run("hash-object", "-w", "--stdin", input=pointer(only))
        run("repack", "-a", "-d", "--cruft", "-q")
        index = next(p for p in repository.glob("objects/pack/*.idx") if lost in run("verify-pack", "-v", p))
        self.pass_days(1)
        for one in (index, index.with_suffix(".pack")):
            with self.subTest(one.suffix):
                if os.geteuid() == 0:
                    self.skipTest("root can read everything")
                one.chmod(0)
                self.assertIn("ermission", self.a_look_in_vain(w))
                self.assertIn("ermission", self.a_removal_in_vain(w))
                one.chmod(0o444)
        with self.subTest("no index"):
            index.rename(index.with_suffix(".away"))
            self.assertIn("has no index", self.a_look_in_vain(w))
            index.with_suffix(".away").rename(index)
        with self.subTest("another repository"):
            other = w.top / "other.git"
            w.git(None, "clone", "-q", "--bare", repository, other)
            link = repository / "objects/info/alternates"
            link.write_text(f"{other}/objects\n")
            for said in (self.a_look_in_vain(w), self.a_removal_in_vain(w)):
                self.assertIn("borrows objects from another repository", said)
                self.assertIn("repack -ad", said)
            link.unlink()
        self.assertEqual(self.remove(w), (0, 0))
        w.run_task(result=None)
        self.assertEqual(self.marks(w), set())

    def test_no_place_for_git(self):
        """That is something else than packs that went, and nothing goes either."""
        w, _, _, _, _ = self.racing("processes = 1\n[http]\nexchanges = 1\nworkers = 16\n")
        data = b"data" * 1000
        w.upload("bob/tool", data)
        w.contents("bob/tool", "a", b"a\n")
        fetches = w.top / "fetches"
        fetches.touch()
        # Every copy of a repository has one of the places while it goes on: one for the client, and eight for the server.
        copies = []
        for n in range(9):
            w.ask("bob", "POST", "orgs", {"username": f"o{n}"}, 201)
        for n in range(9):
            copies.append(threading.Thread(target=w.call, args=("POST", "api/v1/repos/bob/tool/forks", {"organization": f"o{n}"}, "bob", {"Content-Type": "application/json"})))
            copies[-1].start()
        try:
            until(lambda: len(fetches.read_text().split()) == 9, 60, fetches.read_text)
            self.own(w, "DELETE", "/unused", status=202)
            self.assertIn("no place for Git was free", self.a_look_in_vain(w))
            problem = until(lambda: (found := w.query("SELECT problem FROM lfs_removals WHERE problem IS NOT NULL")) and found[0][0], 60)
            self.assertEqual(problem, "No place for Git was free. Nothing was removed.")
        finally:
            fetches.unlink()
            for c in copies:
                c.join()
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

    def test_a_clock_that_is_back_for_a_part_of_a_look(self):
        """It is right again when the look ends. Marks then begin no earlier than without that, and nothing goes before its time."""
        w, _, _, wait, seen = self.racing()
        clock = lambda: w.query("SELECT seen_at, wait_from FROM clock")[0]  # noqa: E731
        since = lambda: dict(w.query("SELECT sha256, unused_since FROM lfs_files"))  # noqa: E731

        def look_while_it_is_back(saved, noticed):
            """The daily look. In the middle of it the clock is back by 12 hours, and somebody uploads a file. With `noticed`, that is after the
            server has written down what the clock says, which takes up to a minute."""
            before = self.ahead
            runs = lambda: w.query("SELECT runs FROM schedules WHERE kind = 'large-files'")[0][0]  # noqa: E731
            count = runs()
            seen.unlink(missing_ok=True)
            wait.touch()
            w.start_task("large-files")
            until(seen.exists, 60)
            [last, _] = clock()
            for ahead in (before - DAY // 2, before):
                # A jump, unlike `pass_days`.
                temporary = self.clock.with_suffix(".new")
                temporary.write_text(str(ahead))
                temporary.rename(self.clock)
                w.run_task("cleanup")
                if ahead != before:
                    if noticed:
                        until(lambda: clock()[0] < last and clock()[1] >= last, 90, clock)
                    w.upload("bob/tool", saved)
            right = int(time.time() * 1000) + before
            wait.unlink()
            until(lambda: runs() > count, 60)
            self.assertIsNotNone(w.query("SELECT ended_at FROM lfs_looks")[0][0], "the look said nothing")
            return right

        old, first, second = b"old" * 1000, b"first" * 1000, b"second" * 1000
        w.upload("bob/tool", old)
        w.contents("bob/tool", "a", b"a\n")
        self.pass_days(1)
        right = look_while_it_is_back(first, noticed=True)
        marks = since()
        self.assertGreaterEqual(marks[sha(old)], right)
        self.assertIsNone(marks[sha(first)])
        # Almost its whole time later. Something new has to be there, or nothing would be looked at.
        self.pass_days(29.9)
        w.contents("bob/tool", "b", b"b\n")
        look_while_it_is_back(second, noticed=False)
        self.assertEqual(since()[sha(old)], marks[sha(old)])
        self.assertIsNone(since()[sha(second)])
        self.assertEqual(w.get("bob/tool", old, "bob")[:2], (200, old))
        self.pass_days(0.2)
        w.contents("bob/tool", "c", b"c\n")
        w.run_task(result=None)
        self.assertEqual(set(since()), {sha(first), sha(second)})

    def test_packing_goes_on_while_objects_are_listed(self):
        """Nothing is taken from a repository meanwhile, and the others do not wait for it."""
        w, r, _, wait, seen = self.racing()
        other = w.create("other")["id"]
        named = b"named" * 1000
        w.upload("bob/tool", named)
        w.contents("bob/tool", "log.txt", b"words\n" * 2000 + pointer(named))
        for full in (False, True):
            with self.subTest(full=full):
                self.pass_days(1)
                for name in ("tool", "other"):
                    w.contents(f"bob/{name}", f"new-{full}", b"new\n")
                here, packs = self.loose(w, r), set(w.directory(r).glob("objects/pack/*.idx"))
                self.assertTrue(here)
                seen.unlink(missing_ok=True)
                wait.touch()
                self.own(w, "DELETE", "/unused", status=202)
                until(seen.exists, 60)
                pack = [str(accounts.BINARY), "maintenance", "run", *(["--full"] if full else []), "--data", str(w.data)]
                # It ends while the list goes on, long before the minute that it would wait for a push or a backup.
                done = subprocess.run(pack, capture_output=True, encoding="utf-8", timeout=50)
                self.assertEqual(done.returncode, 3, done.stdout + done.stderr)
                self.assertRegex(done.stdout, r"bob/tool: postponed\. The server is searching all of its objects")
                self.assertEqual(self.loose(w, other), set())
                self.assertEqual(self.loose(w, r), here)
                self.assertTrue(packs <= set(w.directory(r).glob("objects/pack/*.idx")))
                wait.unlink()
                until(lambda: not self.own(w, "GET", "")["removal"]["looking"], 60)
                # The packs from before are still good.
                done = subprocess.run(pack, capture_output=True, encoding="utf-8", timeout=60)
                self.assertEqual((done.returncode, self.loose(w, r)), (0, set()), done.stdout + done.stderr)
                self.assertEqual(w.get("bob/tool", named, "bob")[:2], (200, named))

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
        one.write_bytes(b"damaged")
        self.own(w, "DELETE", "/unused", status=202)
        found = until(lambda: (p := self.own(w, "GET", ""))["removal"]["failed"] and p, 60)
        self.assertEqual((found["count"], found["removal"]["count"], found["removal"]["ended_at"]), (1, 0, None))


class Setup(Keeping):
    def test_images_stay_out_of_clones(self):
        w = self.world(ssh=False)
        w.create("tool", auto_init=True)
        w.contents("bob/tool", ".gitattributes", b"*.txt text\n*.png filter=lfs diff=lfs merge=lfs -text\n")
        w.contents("bob/tool", "old.jpg", noise(5000))
        state = self.own(w, "GET", "/setup")
        kinds = {k["name"]: k for k in state["kinds"]}
        self.assertEqual((kinds["images"]["on"], kinds["images"]["ordinary"], kinds["images"]["bytes"]), (False, 1, 5000))
        self.assertEqual((state["left_out"], state["may_push"], state["empty"], state["others"]), (False, True, False, []))
        for bad in ({}, {"kinds": ["everything"]}, {"patterns": ["*"]}, {"patterns": ["*.git*"]}, {"patterns": ["a b"]}, {"kinds": []}):
            self.own(w, "POST", "/setup", bad, status=422)
        made = self.own(w, "POST", "/setup", {"kinds": ["images"], "patterns": ["*.blob"], "leave_out": True}, status=201)
        self.assertEqual((made["branch"], made["merge_request"]), ("main", None))
        self.own(w, "POST", "/setup", {"kinds": ["images"], "patterns": ["*.blob"], "leave_out": True}, status=422)
        state = self.own(w, "GET", "/setup")
        self.assertEqual(([k["name"] for k in state["kinds"] if k["on"]], state["others"], state["left_out"]), (["images"], ["*.blob"], True))
        attributes = w.call("GET", "bob/tool/raw/branch/main/.gitattributes", headers={"Authorization": "Bearer " + w.tokens["bob"]})[1].decode()
        self.assertTrue(attributes.startswith("*.txt text\n*.png filter=lfs diff=lfs merge=lfs -text\n*.PNG filter=lfs"), attributes)
        # With the real git-lfs: a push takes an image there, and a clone leaves it out until somebody wants it.
        url = w.url("bob/tool.git", "bob", "http")
        w.git("bob", "clone", "-q", url, "one", cwd=w.work)
        picture = noise(200_000)
        w.lfs_commit(w.work / "one", {"art/new.png": picture, "x.blob": noise(3000)})
        w.git("bob", "push", "-q", "origin", "main", cwd=w.work / "one")
        self.assertTrue(w.large(picture).exists())
        w.git("bob", "clone", "-q", url, "two", cwd=w.work)
        self.assertEqual((w.work / "two/art/new.png").read_bytes(), pointer(picture))
        self.assertEqual(w.git("bob", "status", "--porcelain", cwd=w.work / "two").stdout.replace(" M old.jpg\n", ""), "")
        w.git("bob", "lfs", "pull", "--include=art/*", "--exclude=", cwd=w.work / "two")
        self.assertEqual((w.work / "two/art/new.png").read_bytes(), picture)

    def test_what_somebody_leaves_out_already(self):
        w = self.world(ssh=False)
        w.create("tool", auto_init=True)
        own = b'[lfs]\n\tfetchexclude = "raw/**, *.mov"  # too large\n'
        w.contents("bob/tool", ".lfsconfig", own)
        state = self.own(w, "GET", "/setup")
        self.assertEqual((state["left_out"], state["own_left_out"]), (False, "raw/**,*.mov"))
        self.assertIn("raw/**", self.own(w, "POST", "/setup", {"leave_out": True}, status=422)["message"])
        made = self.own(w, "POST", "/setup", {"kinds": ["images"], "leave_out": True}, status=201)
        self.assertEqual(made["kept"], "raw/**,*.mov")
        self.assertEqual(w.call("GET", "bob/tool/raw/branch/main/.lfsconfig", who="bob")[1], own)

    def test_an_empty_repository(self):
        w = self.world(ssh=False)
        w.create("tool")
        self.assertTrue(self.own(w, "GET", "/setup")["empty"])
        self.own(w, "POST", "/setup", {"kinds": ["images", "video"]}, status=201)
        self.assertEqual([e["name"] for e in w.ask("bob", "GET", "repos/bob/tool/contents")], [".gitattributes"])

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

    def test_nothing_to_merge_into(self):
        """Without a commit there is no merge request, and no branch is left behind either."""
        w = self.world(ssh=False)
        w.create("tool")
        self.assertEqual(self.own(w, "POST", "/setup", {"kinds": ["images"], "propose": True}, status=422)["code"], "no-base-branch")
        self.assertEqual(w.git(None, "for-each-ref", cwd=next((w.data / "repositories").rglob("HEAD")).parent).stdout, "")
        self.own(w, "POST", "/setup", {"kinds": ["images"]}, status=201)

    def test_what_is_there_is_not_written_over(self):
        w = self.world(ssh=False)
        w.create("tool", auto_init=True)
        w.contents("bob/tool", ".gitattributes", b"\xff\xfe*.x")
        self.own(w, "GET", "/setup", status=422)
        self.own(w, "POST", "/setup", {"kinds": ["images"]}, status=422)


if __name__ == "__main__":
    accounts.main(__name__)
