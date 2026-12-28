#!/usr/bin/env python3
"""Keeping a repository small: hints and the limit for pushes, the setup, and what the settings say: tests/lfs/keeping_small.py [binary] [name...]. run.py runs them too."""

import base64
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from git.world import WAYS  # noqa: E402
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
            self.assertIn('"art/zeros.raw" is too large: it has 4.0 MB, and this repository takes 2.0 MB for a file in an ordinary commit. 1 more is too large as well.', said)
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
    def test_by_hand(self):
        w = self.world()
        w.create("tool")
        used, unused, other = b"used" * 1000, b"unused" * 1000, b"other" * 1000
        for data in (used, unused, other):
            w.upload("bob/tool", data)
        w.contents("bob/tool", "a", pointer(used))
        # Nobody has looked yet, so nothing is certain.
        self.own(w, "DELETE", "/unused", status=409)
        self.pass_days(1)
        w.run_task()
        self.assertEqual(self.own(w, "GET", "")["unused"], 2)
        self.own(w, "DELETE", "/unused", who="dave", status=404)
        # A push since then can have brought a pointer to it.
        w.contents("bob/tool", "b", pointer(unused))
        self.own(w, "DELETE", "/unused", status=409)
        self.assertEqual(self.own(w, "GET", "")["count"], 3)
        w.run_task()
        self.assertEqual(self.own(w, "GET", "")["unused_bytes"], len(other))
        # An upload says that somebody needs it.
        w.upload("bob/tool", other)
        self.assertEqual(self.own(w, "DELETE", "/unused"), {"count": 0, "bytes": 0})
        self.pass_days(1)
        w.contents("bob/tool", "c", b"c")
        w.run_task()
        self.assertEqual(self.own(w, "GET", "")["unused"], 1)
        self.assertEqual(self.own(w, "DELETE", "/unused"), {"count": 1, "bytes": len(other)})
        self.assertEqual(w.get("bob/tool", other, "bob")[0], 404)
        # The disk keeps it for another 30 days, and an upload brings it back.
        self.assertTrue(w.large(other).exists())
        w.upload("bob/tool", other)
        self.assertEqual(w.get("bob/tool", other, "bob")[1], other)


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

    def test_what_is_there_is_not_written_over(self):
        w = self.world(ssh=False)
        w.create("tool", auto_init=True)
        w.contents("bob/tool", ".gitattributes", b"\xff\xfe*.x")
        self.own(w, "GET", "/setup", status=422)
        self.own(w, "POST", "/setup", {"kinds": ["images"]}, status=422)


if __name__ == "__main__":
    accounts.main(__name__)
