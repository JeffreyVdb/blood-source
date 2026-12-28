#!/usr/bin/env python3
"""Keeping a repository small: hints and the limit for pushes, the setup, and what the settings say: tests/lfs/keeping_small.py [binary] [name...]. run.py runs them too."""

import base64
import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from git.world import WAYS  # noqa: E402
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
        ways = {"missing": "sed 's/^blob [0-9]* \\(.*\\)$/\\1 missing/'", "cut short": "head -c -1", "garbled": "sed 's/^blob /blob x/'"}
        for limit in (None, 9 * MB):
            for name, change in ways.items():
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

    def racing(self):
        """A server with a Git that can be told what it does while it lists all objects, and a file that only a long text names. `lost` is what
        Git answers when packs change at the wrong moment: objects are missing in its list, and it ends well. `wait` lists nothing until the
        file is gone."""
        w = self.world()
        r = w.create("tool")["id"]
        program, lost, wait, seen = (w.top / name for name in ("git", "lost", "wait", "seen"))
        write_program(program, f"""#!/bin/sh
case "$* " in *"cat-file --batch-all-objects "*)
    if [ -e {lost} ]; then
        echo lost >> {seen}
        git --git-dir={w.directory(r)} repack -d -q
        git "$@" | grep "^commit "
        exit
    fi
    if [ -e {wait} ]; then
        echo wait >> {seen}
        while [ -e {wait} ]; do sleep 0.05; done
    fi;;
esac
exec git "$@"
""")
        w.server.stop()
        with w.config.open("a") as f:
            f.write(f'\n[git]\nprogram = "{program}"\n')
        w.start(BS_TEST_CLOCK=str(self.clock))
        return w, r, lost, wait, seen

    def loose(self, w, r):
        return {p.name for p in w.directory(r).glob("objects/??/*")}

    def test_packs_that_change_while_objects_are_listed(self):
        """What Git leaves out of its list because packs changed is not unused: neither for the daily look nor for whoever does not want to wait."""
        w, r, lost, _, seen = self.racing()
        named, hidden = b"named" * 1000, b"hidden" * 1000
        for data in (named, hidden):
            w.upload("bob/tool", data)
        w.contents("bob/tool", "a", pointer(named))
        w.contents("bob/tool", "log.txt", b"words\n" * 2000 + pointer(hidden))
        self.pass_days(1)
        lost.touch()
        w.start_task("large-files")
        def marks():
            return w.query("SELECT sha256 FROM lfs_files WHERE unused_since IS NOT NULL")
        until(lambda: marks() or any("until the next look" in line["msg"] for line in list(w.server.lines) if line), 60)
        self.assertEqual(marks(), [])
        self.assertEqual(w.query("SELECT ended_at FROM lfs_looks"), [(None,)])
        lost.unlink()
        w.run_task(result=None)
        self.assertEqual(marks(), [(sha(hidden),)])
        # Now the one that is marked by mistake, and somebody who does not want to wait.
        w.contents("bob/tool", "b", b"new\n")
        self.assertTrue(self.loose(w, r))
        seen.unlink()
        lost.touch()
        self.own(w, "DELETE", "/unused", status=202)
        until(lambda: w.query("SELECT 1 FROM lfs_removals WHERE problem IS NOT NULL"), 60)
        self.assertTrue(seen.exists())
        lost.unlink()
        self.assertEqual(w.query("SELECT ended_at, files FROM lfs_removals"), [(None, 0)])
        self.assertEqual(self.remove(w), (0, 0))
        for data in (named, hidden):
            self.assertEqual(w.get("bob/tool", data, "bob")[:2], (200, data))

    def test_packing_waits_while_objects_are_listed(self):
        w, r, _, wait, seen = self.racing()
        named = b"named" * 1000
        w.upload("bob/tool", named)
        w.contents("bob/tool", "log.txt", b"words\n" * 2000 + pointer(named))
        for full in (False, True):
            with self.subTest(full=full):
                self.pass_days(1)
                w.contents("bob/tool", f"new-{full}", b"new\n")
                here = self.loose(w, r)
                self.assertTrue(here)
                seen.unlink(missing_ok=True)
                wait.touch()
                self.own(w, "DELETE", "/unused", status=202)
                w.start_task("large-files")
                until(seen.exists, 60)
                packs = set(w.directory(r).glob("objects/pack/*.idx"))
                with subprocess.Popen([str(accounts.BINARY), "maintenance", "run", *(["--full"] if full else []), "--data", str(w.data)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as packing:
                    # The new packs are there, and the old copies stay beside them.
                    until(lambda: set(w.directory(r).glob("objects/pack/*.idx")) - packs or packing.poll() is not None, 60)
                    # Deleting them would be the next step, and takes no time.
                    end = time.monotonic() + 3
                    while time.monotonic() < end:
                        self.assertIsNone(packing.poll())
                        self.assertEqual(self.loose(w, r), here)
                        self.assertTrue(packs <= set(w.directory(r).glob("objects/pack/*.idx")))
                        time.sleep(0.05)
                    wait.unlink()
                    said = packing.communicate(timeout=60)[0]
                    self.assertEqual(packing.returncode, 0, said)
                self.assertEqual(self.loose(w, r), set())
                until(lambda: not self.own(w, "GET", "")["removal"]["looking"], 60)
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
