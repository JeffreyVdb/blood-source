#!/usr/bin/env python3
"""Git LFS with the real git and git-lfs, over HTTP and over SSH: tests/lfs/run.py [binary] [name...]

docs/LARGE-FILES.md says how it should be. Every test has a directory, a server and an sshd of its own.
Without a name also kills.py, which kills the server before each step, full_disk.py, which fills a disk, previews.py, pages.py and keeping_small.py.
Python's standard library, git, OpenSSH, and git-lfs from scripts/fetch-clients.
"""

import base64
import contextlib
import http.client
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from git.world import FORMATS, SSHD, WAYS  # noqa: E402
from lfs.world import KIND, PEOPLE, Case, Clocked, pointer, sha, until  # noqa: E402


def said(answer):
    """The message of an answer of the protocol, which is JSON with the right type."""
    status, text, headers = answer
    assert headers["Content-Type"] == KIND, (status, text, headers["Content-Type"])
    return json.loads(text)["message"]


class Exchange(Case):
    """What people do every day."""

    def test_push_clone_and_pull(self):
        w = self.world()
        for way in WAYS:
            for format in FORMATS:
                with self.subTest(way=way, format=format):
                    name = f"{way}-{format}"
                    r = w.create(name, object_format_name=format)["id"]
                    url = w.url(f"bob/{name}.git", "bob", way)
                    here = w.make(f"work-{name}", format=format)
                    w.track(here, "*.bin")
                    files = {f"{n}.bin": os.urandom(1000 * n) for n in range(12)}
                    w.lfs_commit(here, files)
                    w.git("bob", "push", url, "main", cwd=here)
                    # git-lfs makes no pointer of an empty file.
                    self.assertEqual(w.has(r), {sha(d) for d in files.values() if d})
                    for data in files.values():
                        if data:
                            self.assertEqual(w.large(data).read_bytes(), data)
                    there = w.work / f"clone-{name}"
                    w.git("bob", "clone", "-q", url, there)
                    for file, data in files.items():
                        self.assertEqual((there / file).read_bytes(), data)
                    w.lfs_commit(here, {"new.bin": b"new" * 1000})
                    w.git("bob", "push", url, "main", cwd=here)
                    # The filter of git-lfs can miss the end of a small download and wait forever.
                    # Its own pull does not. See docs/LARGE-FILES.md, "A pull that never ends".
                    w.git("bob", "pull", "-q", cwd=there, GIT_LFS_SKIP_SMUDGE="1")
                    self.assertLess((there / "new.bin").stat().st_size, 200)
                    w.git("bob", "lfs", "pull", cwd=there)
                    self.assertEqual((there / "new.bin").read_bytes(), b"new" * 1000)
                    self.assertEqual(w.git(None, "lfs", "fsck", cwd=there).stdout.strip(), "Git LFS fsck OK")
        self.assertEqual(w.server.problems(), [])

    def test_deploy_keys(self):
        """A machine brings and fetches files with a key of the repository, and has no locks."""
        w = self.world(people=PEOPLE)
        r = w.create("tool")["id"]
        w.create("other")
        w.ask("bob", "PUT", "repos/bob/tool/collaborators/carol", {"permission": "admin"}, 204)
        for name, reads in (("writer", False), ("reader", True)):
            w.add_key(name, known=False)
            w.ask("carol", "POST", "repos/bob/tool/keys", {"key": Path(f"{w.key(name)}.pub").read_text(), "read_only": reads}, 201)
        url = w.url("bob/tool.git", None, "ssh")
        here = w.make()
        w.track(here, "*.bin")
        w.lfs_commit(here, {"a.bin": b"a" * 5000})
        w.git("writer", "push", "-q", url, "main", cwd=here)
        self.assertEqual(w.has(r), {sha(b"a" * 5000)})
        self.assertEqual(w.query("SELECT added_by FROM lfs_files"), [(None,)])
        there = w.work / "there"
        w.git("reader", "clone", "-q", url, there)
        self.assertEqual((there / "a.bin").read_bytes(), b"a" * 5000)
        w.git(None, "remote", "add", "origin", url, cwd=here)
        self.assertIn("permission", w.git("writer", "lfs", "lock", "a.bin", cwd=here, ok=False).stderr)
        for key, repo, what in (("reader", "tool", "upload"), ("writer", "other", "download")):
            self.assertIsInstance(w.pass_for(key, f"bob/{repo}", what), tuple, (key, repo))
        # A credential ends with the key, and the key with the rights of who added it.
        found = w.pass_for("writer", "bob/tool", "download")
        path = f"/bob/tool.git/info/lfs/objects/{sha(b'a' * 5000)}"
        self.assertEqual(w.raw("GET", path, **found["header"])[0], 200)
        w.ask("bob", "DELETE", "repos/bob/tool/collaborators/carol", None, 204)
        self.assertEqual(w.raw("GET", path, **found["header"])[0], 401)
        self.assertEqual(w.server.problems(), [])

    def test_what_arrives_is_checked(self):
        w = self.world(ssh=False)
        r = w.create("tool")["id"]
        data = b"abc" * 100_000
        self.assertNotEqual(sha(data), sha(data).upper())
        for what, status, sent, oid, size in [
            ("other bytes", 422, data[:-1] + b"x", sha(data), None),
            ("another size", 422, data, sha(data), len(data) - 1),
            ("too few", 422, data[:-1], sha(data), len(data)),
            ("no hash", 422, data, "x" * 64, None),
            ("large digits", 422, data, sha(data).upper(), None),
            ("a path", 422, data, "..%2F" * 12 + "abcd", None),
            ("no size", 422, data, sha(data), "-1"),
        ]:
            with self.subTest(what=what):
                got = w.put("bob/tool", sent, "bob", oid=oid, size=size)
                self.assertIn(got[0], (status, 400, 404, 405), got)
                if got[0] == status:
                    said(got)
        self.assertEqual((w.has(r), w.query("SELECT * FROM large_files"), list((w.data / "large-files").rglob("*"))), (set(), [], [w.data / "large-files" / "tmp"]))
        # Without a length, more bytes than announced. The server stops reading at the first one.
        with contextlib.closing(socket.create_connection(w.server.address.split(":"))) as s:
            s.sendall(f"PUT /bob/tool.git/info/lfs/objects/{sha(data)}/10 HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer {w.tokens['bob']}\r\nTransfer-Encoding: chunked\r\n\r\n".encode())
            with contextlib.suppress(OSError):
                for _ in range(200):
                    s.sendall(b"10000\r\n" + bytes(65536) + b"\r\n")
            with contextlib.suppress(OSError):
                self.assertRegex(s.recv(100), rb"^HTTP/1.1 4(13|22)")
        # The same without a length, and right.
        with contextlib.closing(socket.create_connection(w.server.address.split(":"))) as s:
            s.sendall(f"PUT /bob/tool.git/info/lfs/objects/{sha(data)}/{len(data)} HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer {w.tokens['bob']}\r\nTransfer-Encoding: chunked\r\n\r\n".encode()
                      + b"%x\r\n" % len(data) + data + b"\r\n0\r\n\r\n")
            self.assertRegex(s.recv(100), rb"^HTTP/1.1 200")
        self.assertEqual(w.has(r), {sha(data)})
        # Once more is fine, and an empty file is one, too.
        w.upload("bob/tool", data)
        w.upload("bob/tool", b"")
        self.assertEqual(w.get("bob/tool", b"", "bob")[:2], (200, b""))
        until(lambda: not list((w.data / "large-files" / "tmp").iterdir()))


class Rights(Case):
    """Who gets what, on every address."""

    def requests(self, data):
        """Every address of the protocol: a name, whether it changes something, and the request."""
        one = {"oid": sha(data), "size": len(data)}
        yield "batch down", False, "POST", "objects/batch", {"operation": "download", "objects": [one]}
        yield "batch up", True, "POST", "objects/batch", {"operation": "upload", "objects": [one]}
        yield "get", False, "GET", f"objects/{sha(data)}", None
        yield "head", False, "HEAD", f"objects/{sha(data)}", None
        yield "put", True, "PUT", f"objects/{sha(data)}/{len(data)}", data
        yield "verify", True, "POST", "objects/verify", one
        yield "locks", False, "GET", "locks", None
        yield "lock", True, "POST", "locks", {"path": f"file-{time.monotonic_ns()}"}
        yield "locks verify", True, "POST", "locks/verify", {}
        yield "unlock", True, "POST", "locks/999/unlock", {}

    def answer(self, w, repo, method, path, body, **who):
        status, text, headers = w.call(method, f"{repo}.git/info/lfs/{path}", body, **who)
        text = re.sub(rb'"request_id":"[^"]*"', b"", text).replace(repo.encode(), b"REPO")
        kept = {k: v for k, v in headers.items() if k.lower() not in ("date", "x-request-id", "content-length", "server-timing")}
        return status, text, kept

    def test_private_is_missing(self):
        w = self.world(people=PEOPLE, ssh=False)
        w.create("vault")
        data = b"secret" * 100
        w.upload("bob/vault", data)
        w.tokens["narrow"] = w.admin("token", "create", "carol", "--name", "read", "--scopes", "read:repository")
        for name, _, method, path, body in self.requests(data):
            for who in (None, "carol", "narrow"):
                with self.subTest(name=name, who=who):
                    here = self.answer(w, "bob/vault", method, path, body, who=who)
                    self.assertEqual(here, self.answer(w, "bob/never", method, path, body, who=who))
                    self.assertEqual(here, self.answer(w, "nobody/vault", method, path, body, who=who))
                    self.assertEqual(here[0], 404 if who else 401)
                    self.assertEqual("LFS-Authenticate" in here[2], who is None)
        # A password is never looked at, right or wrong.
        for word in ("bob:wrong", "bob:" + accounts.PASSWORD):
            auth = "Basic " + base64.b64encode(word.encode()).decode()
            self.assertIn("needs a token", said(w.get("bob/vault", data, auth=auth)))
        for auth in ("Bearer wrong", "Basic !!!", "Digest x", "Bearer bslfs_wrong"):
            self.assertEqual(w.get("bob/vault", data, auth=auth)[0], 401, auth)

    def test_who_may_what(self):
        w = self.world(people=PEOPLE, ssh=False)
        w.create("tool", private=False)
        w.create("vault")
        data = b"secret" * 100
        for name in ("tool", "vault"):
            w.upload(f"bob/{name}", data)
            w.ask("bob", "PUT", f"repos/bob/{name}/collaborators/dave", {"permission": "read"}, 204)
            w.ask("bob", "PUT", f"repos/bob/{name}/collaborators/carol", {"permission": "write"}, 204)
        w.tokens["reads"] = w.admin("token", "create", "carol", "--name", "read", "--scopes", "read:repository")
        w.tokens["useless"] = w.admin("token", "create", "carol", "--name", "none", "--scopes", "read:user")
        for repo in ("bob/tool", "bob/vault"):
            for name, writes, method, path, body in self.requests(data):
                for who, reads, may_write in (("dave", True, False), ("carol", True, True), ("reads", True, False), ("useless", False, False), (None, repo == "bob/tool", False)):
                    with self.subTest(repo=repo, name=name, who=who):
                        status, text, _ = w.call(method, f"{repo}.git/info/lfs/{path}", body, who)
                        if may_write if writes else reads:
                            self.assertIn(status, (404,) if name == "unlock" else (200, 201), text)
                        else:
                            self.assertEqual(status, 401 if who is None else 403, text)
        # An archived repository is read only.
        w.ask("bob", "PATCH", "repos/bob/tool", {"archived": True})
        self.assertEqual(w.get("bob/tool", data)[0], 200)
        self.assertEqual(w.put("bob/tool", b"new", "bob")[0], 403)
        self.assertEqual(w.call("PUT", "api/blood-source/v1/repos/bob/tool/large-files", {"on": False}, "bob", headers={"Content-Type": "application/json"})[0], 423)

    def test_passes_from_ssh(self):
        w = self.world(people=PEOPLE)
        w.create("tool")
        w.create("other")
        w.ask("bob", "PUT", "repos/bob/tool/collaborators/dave", {"permission": "read"}, 204)
        data = b"x" * 1000
        up, down = w.pass_for("bob", "bob/tool", "upload"), w.pass_for("bob", "bob/tool", "download")
        self.assertEqual((up["href"], 1700 < up["expires_in"] <= 1800), (f"http://127.0.0.1:{w.port}/bob/tool.git/info/lfs", True))
        up, down = up["header"]["Authorization"], down["header"]["Authorization"]
        # The answers carry it on, and nobody else's address gets it.
        _, answer = w.batch("bob/tool", "upload", data, auth=up)
        self.assertEqual(answer["objects"][0]["actions"]["upload"]["header"], {"Authorization": up})
        self.assertEqual(w.put("bob/tool", data, None, auth=up)[0], 200)
        self.assertEqual(w.get("bob/tool", data, auth=down)[0], 200)
        for name, writes, method, path, body in self.requests(data):
            right, wrong = (up, down) if writes else (down, up)
            with self.subTest(name=name):
                self.assertIn(self.answer(w, "bob/tool", method, path, body, auth=right)[0], (200, 201, 404 if name == "unlock" else 200))
                self.assertEqual(self.answer(w, "bob/tool", method, path, body, auth=wrong)[0], 401)
                # Bob may do all of it there, but not with this.
                elsewhere = self.answer(w, "bob/other", method, path, body, auth=right)
                self.assertEqual((elsewhere[0], elsewhere), (401, self.answer(w, "bob/never", method, path, body, auth=right)))
        for auth in (up, down):
            changed = auth[:-5] + ("AAAAA" if auth[-5:] != "AAAAA" else "BBBBB")
            self.assertEqual(w.get("bob/tool", data, auth=changed)[0], 401)
            # Good for nothing else.
            self.assertEqual(w.call("GET", "api/v1/user", auth=auth)[0], 401)
            self.assertEqual(w.call("GET", "api/v1/repos/bob/tool", auth=auth)[0], 401)
            self.assertEqual(w.call("GET", "bob/tool.git/info/refs?service=git-upload-pack", auth=auth)[0], 401)
            basic = "Basic " + base64.b64encode(f"x:{auth.split()[1]}".encode()).decode()
            self.assertEqual(w.call("GET", "bob/tool.git/info/refs?service=git-upload-pack", auth=basic)[0], 401)
        # Dave may only read, Carol nothing, and neither learns more than that.
        self.assertIn("header", w.pass_for("dave", "bob/tool", "download"))
        self.assertIn("permission", w.pass_for("dave", "bob/tool", "upload")[1])
        self.assertEqual(w.pass_for("carol", "bob/tool", "download"), w.pass_for("carol", "bob/never", "download"))
        self.assertNotEqual(w.pass_for("bob", "bob/tool", "both")[0], 0)
        # The rights of the moment count, and the key of the moment.
        dave = w.pass_for("dave", "bob/tool", "download")["header"]["Authorization"]
        self.assertEqual(w.get("bob/tool", data, auth=dave)[0], 200)
        w.ask("bob", "DELETE", "repos/bob/tool/collaborators/dave", None, 204)
        self.assertEqual(w.get("bob/tool", data, auth=dave)[0], 401)
        w.server.stop()
        w.change("DELETE FROM ssh_keys WHERE account_id = (SELECT id FROM accounts WHERE name = 'bob')")
        w.start()
        self.assertEqual([w.get("bob/tool", data, auth=down)[0], w.put("bob/tool", b"y", None, auth=up)[0]], [401, 401])

    def test_rights_lost_during_an_upload(self):
        w = self.world(people=PEOPLE, ssh=False)
        r = w.create("tool")["id"]
        w.ask("bob", "PUT", "repos/bob/tool/collaborators/carol", {"permission": "write"}, 204)
        data = os.urandom(500_000)
        with contextlib.closing(socket.create_connection(w.server.address.split(":"))) as s:
            s.sendall(f"PUT /bob/tool.git/info/lfs/objects/{sha(data)}/{len(data)} HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer {w.tokens['carol']}\r\nContent-Length: {len(data)}\r\n\r\n".encode() + data[:-1])
            until(lambda: list((w.data / "large-files" / "tmp").iterdir()))
            w.ask("bob", "DELETE", "repos/bob/tool/collaborators/carol", None, 204)
            s.sendall(data[-1:])
            self.assertRegex(s.recv(1000), rb"^HTTP/1.1 40[34]")
        self.assertEqual((w.has(r), w.query("SELECT * FROM large_files")), (set(), []))

    def test_nobody_learns_of_a_file(self):
        """The same file in two repositories of people who know nothing of each other."""
        w = self.world(people=PEOPLE, ssh=False)
        w.create("vault")
        mine = w.create("mine", who="carol")["id"]
        data = os.urandom(100_000)
        w.upload("bob/vault", data)
        # A pointer to it gives Carol nothing, on any address.
        w.contents("carol/mine", "a.bin", pointer(data), who="carol")
        other = b"nobody has this"
        shape = lambda answer: json.dumps(answer).replace(sha(data), "OID").replace(sha(other), "OID").replace(str(len(data)), "SIZE").replace(str(len(other)), "SIZE")  # noqa: E731
        for operation in ("upload", "download"):
            self.assertEqual(shape(w.batch("carol/mine", operation, data, who="carol")), shape(w.batch("carol/mine", operation, other, who="carol")))
        there, missing = w.get("carol/mine", data, "carol"), w.get("carol/mine", other, "carol")
        self.assertEqual((there[0], said(there)), (404, said(missing)))
        self.assertEqual(w.call("GET", "api/v1/repos/carol/mine/media/a.bin", who="carol")[1], pointer(data))
        self.assertEqual(w.has(mine), set())
        # She has to send all of it, and only the right bytes count.
        self.assertEqual(w.put("carol/mine", data[:-1] + bytes([data[-1] ^ 1]), "carol", oid=sha(data))[0], 422)
        self.assertEqual(w.get("carol/mine", data, "carol")[0], 404)
        inode = w.large(data).stat().st_ino
        w.upload("carol/mine", data, "carol")
        self.assertEqual(w.get("carol/mine", data, "carol")[1], data)
        # It is there once.
        self.assertEqual(w.query("SELECT sha256 FROM large_files"), [(sha(data),)])
        self.assertEqual([p for p in (w.data / "large-files").rglob("*") if p.is_file()], [w.large(data)])
        self.assertTrue(inode)
class Between(Case):
    """Files that come with a fork or a merge request, and what becomes of them when repositories move."""

    def world(self, **more):
        return super().world(people=PEOPLE, ssh=False, **more)

    def shared(self, w, private=False):
        """bob/tool with a file, and carol/tool, a fork of it."""
        tool = w.create("tool", private=private, auto_init=True)["id"]
        old = b"old" * 1000
        w.upload("bob/tool", old)
        w.contents("bob/tool", "old.bin", pointer(old))
        fork = w.ask("carol", "POST", "repos/bob/tool/forks", {}, 202)["id"]
        until(lambda: w.has(fork))
        return tool, fork, old

    def test_a_fork_that_became_private(self):
        """What its owner uploads there from then on goes nowhere, also not with a merge of what was public."""
        w = self.world()
        tool, fork, old = self.shared(w)
        late = b"late" * 1000
        w.contents("carol/tool", "late.bin", pointer(late), who="carol")
        number = w.ask("carol", "POST", "repos/bob/tool/pulls", {"title": "t", "head": "carol:main", "base": "main"}, 201)["number"]
        w.ask("carol", "PATCH", "repos/carol/tool", {"private": True}, 200)
        w.upload("carol/tool", late, "carol")
        w.raw("POST", f"/api/v1/repos/bob/tool/pulls/{number}/merge", json.dumps({"Do": "merge"}), Authorization="token " + w.tokens["bob"])
        self.assertEqual(w.has(tool), {sha(old)})
        self.assertEqual(w.get("bob/tool", late, "bob")[0], 404)


    def follows(self, w, fork):
        """Waits until the merge request has the last commit of the fork."""
        head = w.query("SELECT target FROM refs WHERE repository_id = ? AND name = 'refs/heads/main'", fork)[0][0]
        until(lambda: w.query("SELECT head_commit FROM merge_requests") == [(head,)])


    def bring(self, w, files):
        """Pushes `files` to carol/tool as they are, and opens a merge request with them."""
        here = w.work / "given"
        w.git("carol", "clone", "-q", w.url("carol/tool.git", "carol", "http"), here, GIT_LFS_SKIP_SMUDGE="1")
        for name, data in files.items():
            (here / name).write_bytes(data)
        w.commit(here, "given")
        w.git("carol", "push", "-q", "--no-verify", w.url("carol/tool.git", "carol", "http"), "HEAD:refs/heads/main", cwd=here)
        return w.ask("carol", "POST", "repos/bob/tool/pulls", {"title": "t", "head": "carol:main", "base": "main"}, 201)["number"]

    def test_the_right_to_upload_to_a_fork_ends_with_the_merge_request(self):
        for how in ("closed", "merged", "not allowed any more"):
            with self.subTest(how=how):
                w = self.world()
                tool, fork, _ = self.shared(w)
                w.contents("carol/tool", "x", b"x", who="carol")
                number = w.ask("carol", "POST", "repos/bob/tool/pulls", {"title": "t", "head": "carol:main", "base": "main"}, 201)["number"]
                w.ask("carol", "PATCH", f"repos/bob/tool/pulls/{number}", {"allow_maintainer_edit": True}, 201)
                lock = lambda path: w.call("POST", "carol/tool.git/info/lfs/locks", {"path": path}, "bob")[0]  # noqa: E731
                self.assertEqual((w.put("carol/tool", b"during", "bob")[0], lock("a")), (200, 201))
                if how == "closed":
                    w.ask("carol", "PATCH", f"repos/bob/tool/pulls/{number}", {"state": "closed"}, 201)
                elif how == "merged":
                    w.ask("bob", "POST", f"repos/bob/tool/pulls/{number}/merge", {"Do": "merge"}, 200)
                else:
                    w.ask("carol", "PATCH", f"repos/bob/tool/pulls/{number}", {"allow_maintainer_edit": False}, 201)
                self.assertEqual((w.put("carol/tool", b"after", "bob")[0], lock("b")), (403, 403))
                self.assertEqual(w.batch("carol/tool", "upload", b"after", who="bob")[0], 403)
                self.assertNotIn(sha(b"after"), w.has(fork))


class Limits(Case):
    """Nobody takes all of the disk, the places or the memory."""

    def begin(self, w, who, repo, data, source="127.0.0.1"):
        """Sends all of a file but its last byte."""
        s = socket.create_connection(w.server.address.split(":"), source_address=(source, 0))
        self.addCleanup(s.close)
        s.sendall(f"PUT /{repo}.git/info/lfs/objects/{sha(data)}/{len(data)} HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer {w.tokens[who]}\r\nContent-Length: {len(data)}\r\n\r\n".encode() + data[:-1])
        return s

    def test_the_end_of_an_upload_tells_nothing(self):
        """The room of an owner can go while somebody uploads. Whether the file is in a private repository of theirs makes no
        difference to those who may not read that."""
        w = self.world(people=PEOPLE, ssh=False, config="[lfs]\nowner_mb = 3\n")
        for name in ("tool", "vault"):
            w.create(name)
        w.ask("bob", "PUT", "repos/bob/tool/collaborators/carol", {"permission": "write"}, 204)
        hidden, new = os.urandom(900_000), os.urandom(900_000)
        w.upload("bob/vault", hidden)
        w.create("large", who="carol", private=False, auto_init=True)
        big = os.urandom(1_500_000)
        w.upload("carol/large", big, "carol")
        w.contents("carol/large", "big.bin", pointer(big), who="carol")
        going = []
        for n, data in enumerate((hidden, new)):
            going.append((self.begin(w, "carol", "bob/tool", data), data))
            until(lambda n=n: len(list((w.data / "large-files" / "tmp").iterdir())) == n + 1)
        # A fork is never refused, so it can take the room.
        fork = w.ask("bob", "POST", "repos/carol/large/forks", {}, 202)["id"]
        until(lambda: w.has(fork))
        answers = []
        for s, data in going:
            s.sendall(data[-1:])
            answer = http.client.HTTPResponse(s)
            answer.begin()
            self.assertEqual(answer.status, 507, data is hidden)
            answers.append(json.loads(answer.read())["message"])
        self.assertEqual(*answers)
        self.assertEqual(w.get("bob/vault", hidden, "bob")[1], hidden)
        # For those who may read it, it costs nothing.
        w.upload("bob/tool", hidden)


class Unused(Clocked):
    """Files go 30 days after the last pointer to them, and never earlier. The clock of the server is set."""

    def marks(self, w, repository):
        return dict(w.query("SELECT sha256, unused_since IS NOT NULL FROM lfs_files WHERE repository_id = ?", repository))

    def test_life_of_a_file(self):
        for format in FORMATS:
            with self.subTest(format=format):
                self.life(format)

    def life(self, format):
        w = self.world()
        r = w.create("tool", auto_init=True, object_format_name=format)["id"]
        used, dropped, never = b"used" * 500, b"dropped" * 500, b"never" * 500
        for data in (used, dropped, never):
            w.upload("bob/tool", data)
        w.contents("bob/tool", "used.bin", pointer(used))
        w.ask("bob", "POST", "repos/bob/tool/branches", {"new_branch_name": "topic"}, 201)
        w.contents("bob/tool", "dropped.bin", pointer(dropped), branch="topic")
        # Nearly the hash is not the hash.
        w.contents("bob/tool", "near.bin", pointer(never).replace(sha(never).encode(), sha(never)[:63].encode() + b"g"))
        self.pass_days(1)
        w.run_task()
        self.assertEqual(self.marks(w, r), {sha(used): 0, sha(dropped): 0, sha(never): 1})
        # The branch goes. Git keeps its commits for 30 days, so the file is in use until maintenance has dropped them.
        w.ask("bob", "DELETE", "repos/bob/tool/branches/topic", None, 204)
        self.pass_days(20)
        w.run_task()
        self.assertEqual(self.marks(w, r), {sha(used): 0, sha(dropped): 0, sha(never): 1})
        self.pass_days(11)
        w.run_task()
        self.assertEqual(self.marks(w, r), {sha(used): 0, sha(dropped): 0})
        # The store keeps it for as long again, and an upload brings it back at once.
        self.assertEqual(w.large(never).read_bytes(), never)
        self.assertEqual(w.get("bob/tool", never, "bob")[0], 404)
        self.pass_days(29)
        w.run_task()
        self.assertTrue(w.large(never).exists())
        self.pass_days(3)
        w.run_task()
        w.run_task()
        self.assertEqual((w.large(never).exists(), w.large(used).exists()), (False, True))
        self.assertEqual(w.query("SELECT count(*) FROM large_file_removals"), [(0,)])
        self.assertEqual(w.get("bob/tool", used, "bob")[1], used)
        self.assertEqual([p for p in w.server.problems() if "TEST_CLOCK" not in p["msg"]], [])

    def test_whatever_names_a_file_keeps_it(self):
        """Pointers as git-lfs has written them at some time, and small files that are none but have a hash."""
        w = self.world()
        r = w.create("tool", auto_init=True)["id"]
        now = "version https://git-lfs.github.com/spec/v1\n"
        forms = {
            "hawser": "version https://hawser.github.com/spec/v1\noid sha256:{}\nsize 1000\n",
            "media": "version http://git-media.io/v/2\noid sha256:{}\nsize 1000\n",
            "extended": now + "ext-0-foo sha256:" + "a" * 64 + "\noid sha256:{}\nsize 1000\n",
            "windows": now.replace("\n", "\r\n") + "oid sha256:{}\r\nsize 1000\r\n",
            "padded": now + "oid sha256:{}\nsize 1000\n" + "\n" * 2000,
            "colonless": now + "oid sha256 {}\nsize 1000\n",
            "future": "version https://git-lfs.github.com/spec/v9\nmore 1\noid sha256:{}\n",
            "conflict": "<<<<<<< ours\noid sha256:{}\n=======\n",
        }
        files = {name: (name.encode() * 1000)[:1000] for name in forms}
        for name, form in forms.items():
            w.upload("bob/tool", files[name])
            w.contents("bob/tool", name, form.format(sha(files[name])).encode())
        for days in (1, 31, 31, 1):
            self.pass_days(days)
            w.run_task()
        marks = self.marks(w, r)
        # Only the search of everything finds this one, so the look after it marks it again.
        self.assertEqual(marks.pop(sha(files["colonless"])), 1)
        self.assertEqual(marks, {sha(data): 0 for name, data in files.items() if name != "colonless"})
        self.assertEqual([name for name, data in files.items() if not w.large(data).exists()], [])
        # Those that git-lfs understands are shown with their file as well.
        for name in ("hawser", "media", "extended", "windows", "padded"):
            self.assertEqual(w.call("GET", f"bob/tool/media/branch/main/{name}", headers={"Authorization": "token " + w.tokens["bob"]})[1], files[name], name)

    def loose(self, w, repository, of):
        """The file of an object, and what Git calls it."""
        place = w.directory(repository)
        oid = subprocess.run(["git", "-C", place, "rev-parse", of], capture_output=True, encoding="ascii", check=True).stdout.strip()
        return place / "objects" / oid[:2] / oid[2:]

    def test_what_cannot_be_read_stays(self):
        """A repository that Git cannot read loses nothing, and the others are looked at all the same."""
        w = self.world()
        broken, fine = w.create("broken", auto_init=True)["id"], w.create("fine", auto_init=True)["id"]
        data, never = b"x" * 5000, b"never" * 500
        for name in ("broken", "fine"):
            w.upload(f"bob/{name}", data)
            w.contents(f"bob/{name}", "a.bin", pointer(data))
        w.upload("bob/fine", never)
        objects = w.directory(broken) / "objects"
        self.pass_days(1)
        objects.rename(objects.with_name("gone"))
        for _ in range(3):
            w.run_task(result="failed")
            self.pass_days(31)
        self.assertEqual(self.marks(w, broken), {sha(data): 0})
        self.assertEqual(self.marks(w, fine), {sha(data): 0})
        objects.with_name("gone").rename(objects)
        w.run_task()
        self.assertEqual(self.marks(w, broken), {sha(data): 0})


class Backups(Case):
    """Backup, restore, `backup verify` and doctor."""

    def tool(self, w, *words, ok=True):
        r = subprocess.run([str(w.program()), *map(str, words), "--config", str(w.config)], env={"PATH": os.environ["PATH"]}, capture_output=True, encoding="utf-8", timeout=120)
        assert ok is None or (r.returncode == 0) == ok, (words, r.returncode, r.stdout, r.stderr)
        return r.stdout + r.stderr

    def backup(self, w, there):
        return json.loads(self.tool(w, "backup", there, "--data", w.data, "--json"))

    def test_there_and_back(self):
        w = self.world(ssh=False)
        w.create("tool", auto_init=True)
        files = [os.urandom(200_000) for _ in range(6)]
        for n, data in enumerate(files):
            w.upload("bob/tool", data)
            w.contents("bob/tool", f"{n}.bin", pointer(data))
        there = w.top / "backups"
        there.mkdir()
        first = self.backup(w, there)
        self.assertEqual((first["damaged"], first["linked"]), ([], 0))
        self.assertIn("is good", self.tool(w, "backup", "verify", first["path"]).lower().replace("the backup is good", "is good"))
        w.upload("bob/tool", b"later")
        # The same files take no space a second time.
        second = self.backup(w, there)
        self.assertGreaterEqual(second["linked"], 6 * 200_000)
        inode = lambda b, data: (Path(b["path"]) / "large-files" / sha(data)[:2] / sha(data)[2:4] / sha(data)).stat().st_ino  # noqa: E731
        self.assertEqual(inode(first, files[0]), inode(second, files[0]))
        back = w.top / "back"
        self.tool(w, "restore", second["path"], "--data", back)
        w.server.stop()
        self.assertNotEqual(inode(second, files[0]), (back / w.large(files[0]).relative_to(w.data)).stat().st_ino, "a restored file is its own")
        w.data = back
        w.start()
        for data in (*files, b"later"):
            self.assertEqual(w.get("bob/tool", data, "bob")[1], data)
        self.assertIn("large files", self.tool(w, "doctor", "--data", w.data, "--full"))

    def test_damage(self):
        w = self.world(ssh=False)
        w.create("tool")
        good, gone, changed, short = (os.urandom(100_000) for _ in range(4))
        for data in (good, gone, changed, short):
            w.upload("bob/tool", data)
        there = w.top / "backups"
        there.mkdir()
        whole = self.backup(w, there)
        w.large(gone).unlink()
        flipped = bytearray(changed)
        flipped[50_000] ^= 1
        w.large(changed).write_bytes(flipped)
        w.large(short).write_bytes(short[:-1])
        stranger = b"a file without a row"
        w.large(stranger).parent.mkdir(parents=True, exist_ok=True)
        w.large(stranger).write_bytes(stranger)
        # doctor names each, and the changed one only if it reads them all.
        text = self.tool(w, "doctor", "--data", w.data, ok=None)
        for data, is_named in ((good, False), (gone, True), (changed, False), (short, True)):
            self.assertEqual(sha(data) in text, is_named, text)
        self.assertIn("bob/tool", text)
        self.assertIn("1 file in", text)
        self.assertIn(sha(changed), self.tool(w, "doctor", "--data", w.data, "--full", ok=None))
        # What an older backup has whole is taken from there. The others are damaged, and nothing else is.
        elsewhere = w.top / "elsewhere"
        elsewhere.mkdir()
        made = json.loads(self.tool(w, "backup", elsewhere, "--data", w.data, "--json", ok=None).splitlines()[0])
        self.assertEqual({d["path"][-64:] for d in made["damaged"]}, {sha(gone), sha(changed), sha(short)})
        self.assertIn("the large file", made["damaged"][0]["name"])
        back = w.top / "back"
        self.tool(w, "restore", made["path"], "--data", back, ok=None)
        self.assertEqual((back / w.large(good).relative_to(w.data)).read_bytes(), good)
        again = json.loads(self.tool(w, "backup", there, "--keep", 1, "--data", w.data, "--json", ok=None).splitlines()[0])
        self.assertEqual(({d["path"][-64:] for d in again["damaged"]}, again["deleted"], Path(whole["path"]).exists()), ({sha(gone), sha(short)}, [], True))
        # A backup that somebody damaged is found out.
        kept = Path(whole["path"]) / "large-files" / sha(good)[:2] / sha(good)[2:4] / sha(good)
        kept.chmod(0o600)
        shutil.copyfile(kept, kept.with_suffix(".new"))
        kept.unlink()
        kept.with_suffix(".new").rename(kept)
        with kept.open("r+b") as f:
            f.write(b"xxxx")
        self.assertIn("hash does not match", self.tool(w, "backup", "verify", whole["path"], ok=False))
        kept.unlink()
        self.assertIn("is missing", self.tool(w, "backup", "verify", whole["path"], ok=False))

    def test_a_backup_holds_the_deletion_back(self):
        w = self.world(ssh=False)
        w.create("tool")
        w.upload("bob/tool", b"x")
        w.server.stop()
        w.change("DELETE FROM lfs_files")
        w.change("UPDATE large_files SET unused_since = 1")
        w.start()
        import fcntl
        with (w.data / "repositories" / "maintenance.lock").open("a") as held:
            fcntl.flock(held, fcntl.LOCK_SH)
            w.start_task()
            until(lambda: w.query("SELECT count(*) FROM tasks WHERE kind = 'large-files' AND state = 'waiting' AND due_at > created_at + 1000") == [(1,)], 30, lambda: w.query("SELECT * FROM tasks"))
            self.assertTrue(w.large(b"x").exists())


if __name__ == "__main__":
    if not SSHD:
        sys.exit("These tests need sshd: install openssh-server.")
    others = []
    if not sys.argv[2:]:
        # They mostly wait for starts of the server, so they fit beside the tests here.
        others = [subprocess.Popen([sys.executable, Path(__file__).with_name(name), *sys.argv[1:]], stdout=subprocess.PIPE, stderr=subprocess.STDOUT) for name in ("kills.py", "full_disk.py", "previews.py", "pages.py", "keeping_small.py")]
    failed = 0
    try:
        accounts.main(__name__)
    except SystemExit as e:
        failed = e.code
    for other in others:
        print(other.communicate()[0].decode(errors="replace"), end="")
        failed = other.returncode or failed
    sys.exit(failed)
