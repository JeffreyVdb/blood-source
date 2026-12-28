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
import sqlite3
import subprocess
import sys
import threading
import time
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from git.world import FORMATS, SSHD, WAYS  # noqa: E402
from lfs.world import CLIENTS, DAY, KIND, PEOPLE, Case, Clocked, pointer, sha, until  # noqa: E402
from programs import helper  # noqa: E402


def said(answer):
    """The message of an answer of the protocol, which is JSON with the right type."""
    status, text, headers = answer
    assert headers["Content-Type"] == KIND, (status, text, headers["Content-Type"])
    return json.loads(text)["message"]


def code_of(answer):
    """How one object of a batch was refused, or None."""
    [o] = answer[1]["objects"]
    return o.get("error", {}).get("code")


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
                    w.git("bob", "pull", "-q", cwd=there)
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

    def test_a_deploy_key_hears_what_everybody_hears(self):
        """Before the first byte of an upload, with the same answers as people, and again at its end."""
        w = self.world(people=PEOPLE, config="[large_files]\nuploads = 8\nuploads_per_person = 2\n")
        r = w.create("tool")["id"]
        w.create("other")
        w.ask("bob", "PUT", "repos/bob/tool/collaborators/carol", {"permission": "admin"}, 204)
        w.ask("bob", "PUT", "repos/bob/tool/collaborators/dave", {"permission": "read"}, 204)
        made = {}
        for name, reads in (("writer", False), ("reader", True)):
            w.add_key(name, known=False)
            made[name] = w.ask("carol", "POST", "repos/bob/tool/keys", {"key": Path(f"{w.key(name)}.pub").read_text(), "read_only": reads}, 201)["id"]
        proof = {who: f"Bearer {w.tokens[who]}" for who in ("bob", "carol", "dave")}
        # A credential from SSH is for one repository and one way only. Dave's is one of a person who may only read.
        for name, what in (("writer", "upload"), ("reader", "download"), ("dave", "download")):
            proof[name] = w.pass_for(name, "bob/tool", what)["header"]["Authorization"]

        def begin(who, data, repo="tool", sent=0):
            s = socket.create_connection(w.server.address.split(":"), timeout=15)
            self.addCleanup(s.close)
            s.sendall(f"PUT /bob/{repo}.git/info/lfs/objects/{sha(data)}/{len(data)} HTTP/1.1\r\nHost: x\r\nAuthorization: {proof[who]}\r\nContent-Length: {len(data)}\r\n\r\n".encode() + data[:sent])
            return s

        def answer(s):
            got = http.client.HTTPResponse(s)
            got.begin()
            text = got.read()
            return got.status, json.loads(text)["message"] if text else ""

        # Nothing of the body is sent here, and the answer comes all the same.
        file = os.urandom(300_000)
        self.assertEqual(answer(begin("reader", file)), answer(begin("dave", file)))
        self.assertEqual(answer(begin("reader", file))[0], 401)
        self.assertEqual(answer(begin("writer", file, "other")), answer(begin("writer", file, "nothing")))
        self.assertEqual(answer(begin("writer", file, "other"))[0], 401)
        w.ask_site("PUT", "api/blood-source/v1/repos/bob/tool/large-files", {"on": False}, "bob")
        off = answer(begin("writer", file))
        self.assertEqual(off, answer(begin("bob", file)))
        self.assertGreaterEqual(off[0], 400)
        w.ask_site("PUT", "api/blood-source/v1/repos/bob/tool/large-files", {"on": True}, "bob")
        # The places are those of whoever answers for the key.
        going = [os.urandom(300_000) for _ in range(2)]
        links = []
        for n, data in enumerate(going):
            links.append(begin("writer", data, sent=len(data) - 1))
            until(lambda n=n: len(list((w.data / "large-files" / "tmp").iterdir())) == n + 1)
        self.assertEqual(answer(begin("writer", file)), answer(begin("carol", file)))
        self.assertEqual(answer(begin("carol", file))[0], 429)
        # One ends well. Then the key goes, and the other one is refused at its end.
        links[0].sendall(going[0][-1:])
        self.assertEqual(answer(links[0])[0], 200)
        w.ask("carol", "DELETE", f"repos/bob/tool/keys/{made['writer']}", None, 204)
        links[1].sendall(going[1][-1:])
        self.assertEqual(answer(links[1])[0], 401)
        self.assertEqual(w.has(r), {sha(going[0])})
        until(lambda: not list((w.data / "large-files" / "tmp").iterdir()))
        self.assertEqual(answer(begin("writer", file))[0], 401)
        self.assertEqual(w.server.problems(), [])

    def test_ssh_without_an_address(self):
        """Without public_url the server cannot say where its HTTP is. git-lfs guesses, and people can name it."""
        w = self.world(public=False)
        w.create("tool")
        here = w.make()
        w.track(here, "*.bin")
        w.lfs_commit(here, {"a.bin": b"a" * 5000})
        url = w.url("bob/tool.git", "bob", "ssh")
        found = w.pass_for("bob", "bob/tool", "upload")
        self.assertNotIn("href", found)
        w.git("bob", "-c", f"lfs.url=http://{w.server.address}/bob/tool.git/info/lfs", "-c", f"http.http://{w.server.address}/.extraHeader=Authorization: Bearer {w.tokens['bob']}", "push", url, "main", cwd=here)
        self.assertEqual(w.large(b"a" * 5000).stat().st_size, 5000)

    def test_ssh_alone_is_refused_well(self):
        """git-lfs first asks for a protocol that works over SSH alone. It goes on when the server does not know it."""
        w = self.world()
        w.create("tool")
        here = w.make()
        w.track(here, "*.bin")
        w.lfs_commit(here, {"a.bin": b"a" * 5000})
        r = w.git("bob", "push", w.url("bob/tool.git", "bob", "ssh"), "main", cwd=here, GIT_TRACE="1")
        self.assertIn("git-lfs-transfer", r.stderr)
        self.assertIn("git-lfs-authenticate", r.stderr)
        self.assertEqual(w.large(b"a" * 5000).stat().st_size, 5000)

    def test_a_cut_download_goes_on(self):
        w = self.world()
        w.create("tool")
        here = w.make()
        w.track(here, "*.bin")
        data = os.urandom(3_000_000)
        w.lfs_commit(here, {"a.bin": data})
        url = w.url("bob/tool.git", "bob", "http")
        w.git("bob", "push", url, "main", cwd=here)
        path = f"/bob/tool.git/info/lfs/objects/{sha(data)}"
        with contextlib.closing(socket.create_connection(w.server.address.split(":"))) as s:
            s.sendall(f"GET {path} HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer {w.tokens['bob']}\r\n\r\n".encode())
            got = b""
            while len(got) < 100_000:
                got += s.recv(65536)
        body = got.partition(b"\r\n\r\n")[2]
        status, rest, headers = w.call("GET", path[1:], who="bob", headers={"Range": f"bytes={len(body)}-", "If-Range": f'"{sha(data)}"'})
        self.assertEqual((status, headers["Content-Range"]), (206, f"bytes {len(body)}-{len(data) - 1}/{len(data)}"))
        self.assertEqual(sha(body + rest), sha(data))
        # The real one keeps what it has in a file, and asks for the rest.
        there = w.work / "clone"
        w.git("bob", "clone", "-q", url, there, GIT_LFS_SKIP_SMUDGE="1")
        part = there / ".git" / "lfs" / "incomplete" / f"{sha(data)}.part"
        part.parent.mkdir(parents=True, exist_ok=True)
        part.write_bytes(data[:1_234_567])
        r = w.git("bob", "lfs", "pull", cwd=there, GIT_TRACE="1", GIT_CURL_VERBOSE="1")
        self.assertEqual((there / "a.bin").read_bytes(), data)
        self.assertIn("206", r.stderr)

    def test_one_way_to_write_a_size(self):
        w = self.world(ssh=False)
        w.create("tool")
        data = b"0123456789"
        for size in ("+10", "0010", "%2B10", "1_0", "10.0"):
            self.assertEqual(w.put("bob/tool", data, "bob", size=size)[0], 422, size)
        w.upload("bob/tool", data)

    def test_ranges(self):
        w = self.world(ssh=False)
        w.create("tool")
        data = os.urandom(200_000)
        w.upload("bob/tool", data)
        tag = f'"{sha(data)}"'
        for wanted, status, body, about in [
            (None, 200, data, None),
            ("bytes=0-0", 206, data[:1], f"bytes 0-0/{len(data)}"),
            ("bytes=100-199", 206, data[100:200], f"bytes 100-199/{len(data)}"),
            ("bytes=-5", 206, data[-5:], f"bytes {len(data) - 5}-{len(data) - 1}/{len(data)}"),
            ("bytes=199999-9999999", 206, data[-1:], f"bytes 199999-199999/{len(data)}"),
            ("bytes=200000-", 416, b"", f"bytes */{len(data)}"),
            ("bytes=0-1,5-6", 200, data, None),
            ("bytes=9-3", 200, data, None),
            ("lines=1-2", 200, data, None),
        ]:
            with self.subTest(wanted=wanted):
                got = w.get("bob/tool", data, "bob", headers={"Range": wanted} if wanted else {})
                self.assertEqual((got[0], got[1], got[2]["Content-Range"], got[2]["Accept-Ranges"] if status != 416 else "bytes"), (status, body, about, "bytes"))
        self.assertEqual(w.get("bob/tool", data, "bob", headers={"Range": "bytes=5-", "If-Range": '"other"'})[0], 200)
        self.assertEqual(w.get("bob/tool", data, "bob", headers={"If-None-Match": tag})[:2], (304, b""))
        for bad in ("bytes=18446744073709551615-", "bytes=18446744073709551615-18446744073709551615"):
            self.assertEqual(w.get("bob/tool", data, "bob", headers={"Range": bad})[0], 416, bad)

    def test_what_arrives_is_checked(self):
        w = self.world(ssh=False)
        r = w.create("tool")["id"]
        data = os.urandom(300_000)
        for what, status, sent, oid, size in [
            ("other bytes", 422, data[:-1] + b"x" if data[-1:] != b"x" else data[:-1] + b"y", sha(data), None),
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

    def test_batch(self):
        w = self.world(ssh=False, config="[lfs]\nbatch = 5\n")
        w.create("tool")
        data = b"x" * 1000
        path = "bob/tool.git/info/lfs/objects/batch"
        good = {"operation": "upload", "objects": [{"oid": sha(data), "size": 1000}]}
        status, text, headers = w.call("POST", path, good, "bob")
        answer = json.loads(text)
        self.assertEqual((status, headers["Content-Type"], answer["transfer"], answer["hash_algo"]), (200, KIND, "basic", "sha256"))
        [o] = answer["objects"]
        self.assertEqual((o["oid"], o["size"], sorted(o["actions"])), (sha(data), 1000, ["upload", "verify"]))
        self.assertNotIn("header", o["actions"]["upload"], "a token goes nowhere but where the client sends it")
        self.assertEqual(o["actions"]["upload"]["href"], f"http://127.0.0.1:{w.port}/bob/tool.git/info/lfs/objects/{sha(data)}/1000")
        for what, body, status in [
            ("another operation", {**good, "operation": "delete"}, 422),
            ("another hash", {**good, "hash_algo": "sha512"}, 409),
            ("the hash", {**good, "hash_algo": "sha256", "ref": {"name": "refs/heads/main"}}, 200),
            ("another transfer", {**good, "transfers": ["tus"]}, 422),
            ("several transfers", {**good, "transfers": ["ssh", "basic"]}, 200),
            ("no objects", {"operation": "upload"}, 422),
            ("nothing in the list", {**good, "objects": []}, 200),
            ("too many", {**good, "objects": [{"oid": sha(data), "size": 1000}] * 6}, 413),
            ("a negative size", {**good, "objects": [{"oid": sha(data), "size": -1}]}, 422),
            ("no JSON", "x", 422),
        ]:
            with self.subTest(what=what):
                got = w.call("POST", path, body, "bob", headers={"Content-Type": KIND})
                self.assertEqual(got[0], status, got[1])
                if status >= 400:
                    said(got)
        # Without `.git`, and with the type that some proxies make of it.
        self.assertEqual(w.call("POST", "bob/tool/info/lfs/objects/batch", good, "bob", headers={"Content-Type": "application/json; charset=utf-8"})[0], 200)
        self.assertEqual(w.call("POST", path, good, "bob", headers={"Content-Type": "text/plain"})[0], 415)
        # Bad ones do not keep the others from an answer.
        status, answer = w.batch("bob/tool", "upload", ("x", 5), data, (sha(data).upper(), 5), (sha(b"y"), 1 << 62), who="bob")
        self.assertEqual([o.get("error", {}).get("code") for o in answer["objects"]], [422, None, 422, 422])
        # What is there needs nothing, and comes back.
        w.upload("bob/tool", data)
        status, answer = w.batch("bob/tool", "upload", data, who="bob")
        self.assertNotIn("actions", answer["objects"][0])
        self.assertNotIn("error", answer["objects"][0])
        status, answer = w.batch("bob/tool", "download", data, (sha(data), 999), b"other", who="bob")
        self.assertEqual([sorted(o.get("actions", {"error": 1})) for o in answer["objects"]], [["download"], ["error"], ["error"]])
        self.assertEqual({json.dumps(o["error"]) for o in answer["objects"][1:]}.__len__(), 1, "another size sounds like no file")
        verify = lambda **o: w.call("POST", "bob/tool.git/info/lfs/objects/verify", o, "bob")[0]  # noqa: E731
        self.assertEqual([verify(oid=sha(data), size=1000), verify(oid=sha(data), size=1), verify(oid=sha(b"z"), size=1)], [200, 404, 404])

    def test_a_long_batch(self):
        """As many as the settings allow by default."""
        w = self.world(ssh=False)
        w.create("tool")
        files = [b"%d" % n * 50 for n in range(1000)]
        for data in files[::100]:
            w.upload("bob/tool", data)
        status, answer = w.batch("bob/tool", "upload", *files, who="bob")
        self.assertEqual((status, [o["oid"] for o in answer["objects"]]), (200, [sha(data) for data in files]))
        self.assertEqual([n for n, o in enumerate(answer["objects"]) if "actions" not in o], list(range(0, 1000, 100)))
        self.assertEqual(w.batch("bob/tool", "upload", *files, b"more", who="bob")[0], 413)

    def test_locks(self):
        w = self.world(people=PEOPLE, config="[lfs]\nlocks = 5\n")
        w.create("tool")
        for who, permission in (("carol", "write"), ("dave", "read")):
            w.ask("bob", "PUT", f"repos/bob/tool/collaborators/{who}", {"permission": permission}, 204)
        here = w.make()
        w.track(here, "*.bin", "--lockable")
        w.git(None, "config", "lfs.locksverify", "true", cwd=here)
        w.lfs_commit(here, {"a.bin": b"a" * 5000, "b.bin": b"b" * 5000})
        for way in WAYS:
            with self.subTest(way=way):
                url = w.url("bob/tool.git", "bob", way)
                w.git(None, "remote", "remove", "origin", cwd=here, ok=None)
                w.git(None, "remote", "add", "origin", url, cwd=here)
                w.git("bob", "push", "-qu", "origin", "main", cwd=here)
                w.git("bob", "lfs", "lock", "a.bin", cwd=here)
                self.assertRegex(w.git("bob", "lfs", "locks", cwd=here).stdout, r"a\.bin\s+bob\s+ID:\d+")
                r = w.git("carol", "lfs", "lock", "a.bin", cwd=here, ok=False) if way == "ssh" else None
                if r:
                    self.assertIn("bob has locked this file already", r.stderr + r.stdout)
                    self.assertIn("a.bin", w.git("carol", "lfs", "locks", "--verify", cwd=here).stdout)
                    # git-lfs keeps carol from pushing a change of it.
                    w.lfs_commit(here, {"a.bin": b"c" * 5000})
                    self.assertIn("Cannot update locked files", w.git("carol", "push", "origin", "main", cwd=here, ok=False).stderr)
                    w.git("bob", "push", "-q", "origin", "main", cwd=here)
                w.git("bob", "lfs", "unlock", "a.bin", cwd=here)
                self.assertEqual(w.git("bob", "lfs", "locks", cwd=here).stdout, "")

        locks = "bob/tool.git/info/lfs/locks"
        made = {}
        for n, who in enumerate(["bob", "carol", "bob", "carol", "bob"]):
            status, text, _ = w.call("POST", locks, {"path": f"dir/{n}", "ref": {"name": "refs/heads/main"}}, who)
            self.assertEqual(status, 201, text)
            made[n] = json.loads(text)["lock"]
            self.assertEqual((made[n]["path"], made[n]["owner"]), (f"dir/{n}", {"name": who}))
            self.assertRegex(made[n]["locked_at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertEqual(w.call("POST", locks, {"path": "dir/5"}, "bob")[0], 403)
        status, text, _ = w.call("POST", locks, {"path": "dir/1"}, "bob")
        self.assertEqual((status, json.loads(text)["lock"]), (409, made[1]))
        for bad in ("", "/a", "../a", "a/../b", "a\0b", "x" * 5000):
            self.assertEqual(w.call("POST", locks, {"path": bad}, "bob")[0], 422, bad[:20])

        def listed(who="dave", **query):
            status, text, _ = w.call("GET", locks + "?" + "&".join(f"{k}={v}" for k, v in query.items()), who=who)
            self.assertEqual(status, 200, text)
            return json.loads(text)

        all_ = [made[n] for n in range(5)]
        self.assertEqual(listed()["locks"], all_)
        self.assertEqual(listed(path="dir/3")["locks"], [made[3]])
        self.assertEqual(listed(id=made[2]["id"])["locks"], [made[2]])
        self.assertEqual((listed(id="x")["locks"], listed(path="dir")["locks"]), ([], []))
        found, cursor = [], ""
        while cursor is not None:
            page = listed(limit=2, cursor=cursor)
            found += page["locks"]
            self.assertLessEqual(len(page["locks"]), 2)
            cursor = page.get("next_cursor")
        self.assertEqual(found, all_)
        ours, theirs, cursor = [], [], None
        while True:
            status, text, _ = w.call("POST", locks + "/verify", {"limit": 2, **({"cursor": cursor} if cursor else {})}, "carol")
            page = json.loads(text)
            ours += page["ours"]
            theirs += page["theirs"]
            if not (cursor := page.get("next_cursor")):
                break
        self.assertEqual((ours, theirs), ([made[1], made[3]], [made[0], made[2], made[4]]))

        # Whose it is, and by force. Dave only reads.
        unlock = lambda n, who, **body: w.call("POST", f"{locks}/{made[n]['id']}/unlock", body, who)[0]  # noqa: E731
        self.assertEqual(w.call("POST", locks + "/verify", {}, "dave")[0], 403)
        self.assertEqual([unlock(0, "dave", force=True), unlock(0, "carol"), unlock(0, "carol", force=True), unlock(1, "bob"), unlock(1, "bob", force=True), unlock(1, "bob"), unlock(0, "bob")],
                         [403, 403, 403, 403, 200, 404, 200])
        status, text, _ = w.call("POST", locks, {"path": "dir/5"}, "bob")
        self.assertEqual(status, 201)
        # No body at all, without saying so before.
        with contextlib.closing(socket.create_connection(w.server.address.split(":"))) as s:
            s.sendall(f"POST /{locks}/{json.loads(text)['lock']['id']}/unlock HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer {w.tokens['bob']}\r\nTransfer-Encoding: chunked\r\n\r\n0\r\n\r\n".encode())
            self.assertRegex(s.recv(100), rb"^HTTP/1.1 200")

    def test_files_for_people(self):
        """`media` has the file and `raw` the pointer, as with Forgejo and Gitea."""
        w = self.world(ssh=False)
        r = w.create("tool", private=False, auto_init=True)["id"]
        png = bytes.fromhex("89504e470d0a1a0a0000000d49484452") + os.urandom(2_000_000)
        text = b"some words\n" * 2000
        for name, data in (("a b.png", png), ("page.html", b"<script>1</script>\n" * 100), ("words", text)):
            w.contents("bob/tool", name.replace(" ", "%20"), pointer(data))
            path = name.replace(" ", "%20")
            page, api = f"bob/tool/media/branch/main/{path}", f"api/v1/repos/bob/tool/media/{path}"
            for where in (page, api):
                # Not uploaded yet, so there is nothing but the pointer.
                status, got, headers = w.call("GET", where)
                self.assertEqual((status, got), (200, pointer(data)))
                tag = headers["ETag"]
            w.upload("bob/tool", data)
            for where in (page, api):
                status, got, headers = w.call("GET", where, headers={"If-None-Match": tag})
                self.assertEqual((status, sha(got)), (200, sha(data)), where)
                self.assertEqual((headers["X-Content-Type-Options"], "sandbox" in headers["Content-Security-Policy"]), ("nosniff", True))
                self.assertEqual(w.call("GET", where, headers={"If-None-Match": headers["ETag"]})[0], 304)
                self.assertEqual(w.call("GET", where, headers={"Range": "bytes=10-19"})[:2], (206, data[10:20]))
                want = {"a b.png": "image/png" if where == page else "application/octet-stream"}.get(name, "text/plain; charset=utf-8")
                self.assertEqual(headers["Content-Type"], want)
                self.assertEqual(w.call("GET", where.replace("/media/", "/raw/"))[1], pointer(data))
            shown = w.ask("bob", "GET", f"repos/bob/tool/contents/{path}")
            self.assertEqual((base64.b64decode(shown["content"]), shown["size"], shown["lfs_oid"], shown["lfs_size"]), (pointer(data), len(pointer(data)), sha(data), len(data)))
        self.assertNotIn("lfs_oid", w.ask("bob", "GET", "repos/bob/tool/contents/README.md"))
        # Without a line in .gitattributes, an archive has the pointer, as a clone has. tests/lfs/pages.py has the rest.
        status, archive, _ = w.call("GET", "bob/tool/archive/main.tar.gz")
        packed = subprocess.run(["tar", "-xzO", "tool/words"], input=archive, capture_output=True, check=True).stdout
        self.assertEqual(packed, pointer(text))
        listed = w.ask_site("GET", "api/blood-source/v1/repos/bob/tool/large-files?limit=2", who="bob")
        self.assertEqual((listed["on"], listed["count"], listed["bytes"]), (True, 3, len(png) + len(text) + 1900))
        self.assertEqual([(f["sha256"], f["size"], f["came_by"], f["unused_since"]) for f in listed["files"]], [(sha(png), len(png), "upload", None), (sha(text), len(text), "upload", None)])
        # What is lost on the disk is said, and can be brought back by anybody who has it.
        w.large(text).unlink()
        self.assertEqual(w.call("GET", "bob/tool/media/branch/main/words")[0], 500)
        self.assertEqual(w.get("bob/tool", text)[0], 500)
        self.assertIn("actions", w.batch("bob/tool", "upload", text, who="bob")[1]["objects"][0])
        verify = lambda: w.call("POST", "bob/tool.git/info/lfs/objects/verify", {"oid": sha(text), "size": len(text)}, "bob")[0]  # noqa: E731
        self.assertEqual(verify(), 404)
        w.large(text).write_bytes(text[:-1])
        self.assertEqual(verify(), 404)
        w.upload("bob/tool", text)
        self.assertEqual(verify(), 200)
        self.assertEqual(w.get("bob/tool", text)[1], text)
        self.assertEqual(w.has(r), {sha(png), sha(text), sha(b"<script>1</script>\n" * 100)})

    def test_turned_off(self):
        w = self.world(people=PEOPLE, ssh=False)
        w.create("tool", private=False)
        old, new = b"old" * 100, b"new" * 100
        w.upload("bob/tool", old)
        w.ask_site("PUT", "api/blood-source/v1/repos/bob/tool/large-files", {"on": False}, "bob")
        self.assertEqual(code_of(w.batch("bob/tool", "upload", new, who="bob")), 403)
        self.assertEqual(said(w.put("bob/tool", new, "bob")), "This repository takes no files of Git LFS. Whoever administers it can turn that on.")
        self.assertEqual(w.get("bob/tool", old)[:2], (200, old))
        self.assertFalse(w.ask_site("GET", "api/blood-source/v1/repos/bob/tool/large-files", who="carol")["on"])
        w.ask_site("PUT", "api/blood-source/v1/repos/bob/tool/large-files", {"on": True}, "bob")
        w.upload("bob/tool", new)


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
        # The time says nothing either: the median of many questions, in turn. A busy machine gets more than one try.
        w.create("third", who="carol")
        for attempt in range(5):
            took = {data: [], other: []}
            for _ in range(40):
                for what in took:
                    begin = time.perf_counter()
                    w.batch("carol/third", "upload", what, who="carol")
                    took[what].append(time.perf_counter() - begin)
            middle = [sorted(t)[len(t) // 2] for t in took.values()]
            if max(middle) < 1.5 * min(middle):
                break
        else:
            self.fail(f"one takes longer than the other: {middle}")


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

    def test_forks_and_merge_requests(self):
        w = self.world()
        tool, fork, old = self.shared(w)
        self.assertEqual(w.get("carol/tool", old)[1], old)
        self.assertEqual(w.query("SELECT came_by FROM lfs_files WHERE repository_id = ?", fork), [("fork",)])
        new, forged, lost = b"new" * 1000, b"of bob's vault" * 100, b"never uploaded"
        w.create("vault")
        w.upload("bob/vault", forged)
        w.upload("carol/tool", new, "carol")
        w.contents("carol/tool", "new.bin", pointer(new), who="carol")
        w.contents("carol/tool", "forged.bin", pointer(forged), who="carol")
        w.contents("carol/tool", "lost.bin", pointer(lost), who="carol")
        self.assertEqual(w.get("bob/tool", new)[0], 404)
        number = w.ask("carol", "POST", "repos/bob/tool/pulls", {"title": "t", "head": "carol:main", "base": "main"}, 201)["number"]
        # The commits are in bob/tool now, and what they need with them. The rest is as missing as before.
        self.assertEqual(w.has(tool), {sha(old), sha(new)})
        self.assertEqual(w.get("bob/tool", new)[1], new)
        # One more commit, and one whose file comes later than itself.
        more, late = b"more" * 1000, b"late" * 1000
        w.upload("carol/tool", more, "carol")
        w.contents("carol/tool", "more.bin", pointer(more), who="carol")
        w.contents("carol/tool", "late.bin", pointer(late), who="carol")
        until(lambda: sha(more) in w.has(tool))
        head = w.query("SELECT target FROM refs WHERE repository_id = ? AND name = 'refs/heads/main'", fork)[0][0]
        until(lambda: w.query("SELECT head_commit FROM merge_requests") == [(head,)])
        self.assertNotIn(sha(late), w.has(tool))
        w.upload("carol/tool", late, "carol")
        w.ask("bob", "POST", f"repos/bob/tool/pulls/{number}/merge", {"Do": "squash"}, 200)
        self.assertEqual(w.has(tool), {sha(old), sha(new), sha(more), sha(late)})
        # The fork goes, and nothing is lost.
        w.ask("carol", "DELETE", "repos/carol/tool", None, 204)
        there = w.work / "there"
        w.git("bob", "clone", "-q", w.url("bob/tool.git", "bob", "http"), there, GIT_LFS_SKIP_SMUDGE="1")
        (there / ".gitattributes").write_text("*.bin filter=lfs diff=lfs merge=lfs -text\n")
        w.git("bob", "lfs", "pull", "--exclude", "forged.bin,lost.bin", cwd=there)
        self.assertEqual((there / "late.bin").read_bytes(), late)
        self.assertNotIn("forged", "".join(json.dumps(p) for p in w.server.problems()))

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

    def test_updates_go_the_other_way(self):
        """A fork that follows its original, and a branch that is brought up to date."""
        w = self.world()
        tool, fork, old = self.shared(w)
        new = b"new" * 1000
        w.upload("bob/tool", new)
        w.contents("bob/tool", "new.bin", pointer(new))
        w.ask("carol", "POST", "repos/carol/tool/sync_fork")
        self.assertEqual(w.get("carol/tool", new)[1], new)
        w.contents("carol/tool", "readme", b"x", who="carol")
        number = w.ask("carol", "POST", "repos/bob/tool/pulls", {"title": "t", "head": "carol:main", "base": "main"}, 201)["number"]
        more = b"more" * 1000
        w.upload("bob/tool", more)
        w.contents("bob/tool", "more.bin", pointer(more))
        self.assertNotIn(sha(more), w.has(fork))
        w.ask("carol", "POST", f"repos/bob/tool/pulls/{number}/update")
        self.assertEqual(w.get("carol/tool", more)[1], more)

    def test_a_pointer_that_the_base_had_before(self):
        """The base has the pointer in its history, but never got the file."""
        w = self.world()
        tool, fork, old = self.shared(w)
        known = b"known" * 1000
        w.contents("bob/tool", "known.bin", pointer(known))
        w.ask("carol", "POST", "repos/carol/tool/sync_fork")
        w.upload("carol/tool", known, "carol")
        w.contents("carol/tool", "again.bin", pointer(known), who="carol")
        number = w.ask("carol", "POST", "repos/bob/tool/pulls", {"title": "t", "head": "carol:main", "base": "main"}, 201)["number"]
        self.assertEqual(w.has(tool), {sha(old), sha(known)})
        self.assertEqual(w.get("bob/tool", known)[1], known)
        w.ask("bob", "POST", f"repos/bob/tool/pulls/{number}/merge", {"Do": "merge"}, 200)

    def on_other_branches(self):
        """bob/tool, and a merge request from carol/tool to it."""
        w = self.world()
        tool, fork, old = self.shared(w)
        w.contents("carol/tool", "readme", b"x", who="carol")
        number = w.ask("carol", "POST", "repos/bob/tool/pulls", {"title": "t", "head": "carol:main", "base": "main"}, 201)["number"]
        return w, tool, fork, number

    def test_opening_with_commits_that_another_branch_has(self):
        w = self.world()
        tool, fork, old = self.shared(w)
        new = b"new" * 1000
        self.on_another_branch(w, "new", new)
        w.upload("carol/tool", new, "carol")
        w.ask("carol", "POST", "repos/bob/tool/pulls", {"title": "t", "head": "carol:main", "base": "main"}, 201)
        self.assertEqual(w.get("bob/tool", new)[1], new)

    def test_pages_are_kept_and_files_are_not(self):
        """The server keeps finished pages in memory. What it says about a file has to be true at every moment all the same."""
        w = self.world()
        w.create("tool", private=False, auto_init=True)
        data = b"data" * 1000
        w.contents("bob/tool", "a.bin", pointer(data))
        page = "api/blood-source/v1/page/bob/tool/src/branch/main/a.bin?patient=1"
        shown = [w.call("GET", page) for _ in range(2)]
        self.assertEqual([s for s, _, _ in shown], [200, 200])
        self.assertEqual(json.loads(shown[0][1])["file"]["pointer"], {"sha256": sha(data), "size": len(data)}, shown[0][1])
        media = lambda who=None: w.call("GET", "bob/tool/media/branch/main/a.bin", headers={"Authorization": "token " + w.tokens[who]} if who else {})  # noqa: E731
        self.assertEqual(media()[1], pointer(data))
        w.upload("bob/tool", data)
        self.assertEqual(media()[1], data)
        after = [json.loads(w.call("GET", page)[1])["file"] for _ in range(2)]
        self.assertEqual([(f["what"], f["size"]) for f in after], [("text", len(data))] * 2, "the page shows the file as soon as it is there")
        w.ask("bob", "PATCH", "repos/bob/tool", {"private": True}, 200)
        self.assertEqual([w.call("GET", page)[0], media()[0], media("carol")[0], w.get("bob/tool", data, "carol")[0]], [404] * 4)
        self.assertEqual(media("bob")[1], data)

    def test_a_push_of_commits_that_another_branch_has(self):
        w, tool, fork, number = self.on_other_branches()
        new = b"new" * 1000
        w.upload("carol/tool", new, "carol")
        self.on_another_branch(w, "new", new)
        self.follows(w, fork)
        self.assertEqual(w.get("bob/tool", new)[1], new)

    def test_another_base_that_lacks_a_file(self):
        """The merge request is to go into another branch, after the file came."""
        w, tool, fork, number = self.on_other_branches()
        new = b"new" * 1000
        w.ask("bob", "POST", "repos/bob/tool/branches", {"new_branch_name": "other", "old_branch_name": "main"}, 201)
        self.on_another_branch(w, "new", new)
        self.follows(w, fork)
        self.assertNotIn(sha(new), w.has(tool))
        w.upload("carol/tool", new, "carol")
        w.ask("bob", "PATCH", f"repos/bob/tool/pulls/{number}", {"base": "other"}, 201)
        self.assertEqual(w.get("bob/tool", new)[1], new)

    def follows(self, w, fork):
        """Waits until the merge request has the last commit of the fork."""
        head = w.query("SELECT target FROM refs WHERE repository_id = ? AND name = 'refs/heads/main'", fork)[0][0]
        until(lambda: w.query("SELECT head_commit FROM merge_requests") == [(head,)])

    def on_another_branch(self, w, name, data):
        """Carol's next commit has a pointer. Before her main leads to it, a branch of bob/tool does that is not the base."""
        here = w.work / name
        w.git("bob", "clone", "-q", w.url("carol/tool.git", "bob", "http"), here, GIT_LFS_SKIP_SMUDGE="1")
        (here / f"{name}.bin").write_bytes(pointer(data))
        w.commit(here, name)
        w.git("bob", "push", "-q", "--no-verify", w.url("bob/tool.git", "bob", "http"), f"HEAD:refs/heads/copy-{name}", cwd=here)
        w.git("carol", "push", "-q", "--no-verify", w.url("carol/tool.git", "carol", "http"), "HEAD:refs/heads/main", cwd=here)

    def test_an_update_from_a_base_that_another_branch_has(self):
        """The fork has the commits of the base on another branch, but not the file."""
        w = self.world()
        tool, fork, old = self.shared(w)
        w.contents("carol/tool", "readme", b"x", who="carol")
        number = w.ask("carol", "POST", "repos/bob/tool/pulls", {"title": "t", "head": "carol:main", "base": "main"}, 201)["number"]
        new = b"new" * 1000
        w.contents("bob/tool", "new.bin", pointer(new))
        here = w.work / "copy"
        w.git("carol", "clone", "-q", w.url("bob/tool.git", "carol", "http"), here, GIT_LFS_SKIP_SMUDGE="1")
        w.git("carol", "push", "-q", "--no-verify", w.url("carol/tool.git", "carol", "http"), "HEAD:refs/heads/copy", cwd=here)
        w.upload("bob/tool", new)
        self.assertNotIn(sha(new), w.has(fork))
        w.ask("carol", "POST", f"repos/bob/tool/pulls/{number}/update")
        self.assertEqual(w.get("carol/tool", new)[1], new)

    def bring(self, w, files):
        """Pushes `files` to carol/tool as they are, and opens a merge request with them."""
        here = w.work / "given"
        w.git("carol", "clone", "-q", w.url("carol/tool.git", "carol", "http"), here, GIT_LFS_SKIP_SMUDGE="1")
        for name, data in files.items():
            (here / name).write_bytes(data)
        w.commit(here, "given")
        w.git("carol", "push", "-q", "--no-verify", w.url("carol/tool.git", "carol", "http"), "HEAD:refs/heads/main", cwd=here)
        return w.ask("carol", "POST", "repos/bob/tool/pulls", {"title": "t", "head": "carol:main", "base": "main"}, 201)["number"]

    def test_pointers_with_much_behind_them(self):
        """git-lfs reads 1024 bytes of a file and no more, so these are pointers. They come along, and are shown so."""
        w = self.world()
        tool, fork, old = self.shared(w)
        files = {"lines": (b"lines" * 1000, b"\n" * 2000), "more": (b"more" * 1000, b"\n" * 5000), "text": (b"text" * 1000, b"\n" * 1000 + b"text" * 50_000)}
        for data, _ in files.values():
            w.upload("carol/tool", data, "carol")
        number = self.bring(w, {name: pointer(data) + behind for name, (data, behind) in files.items()})
        self.assertEqual(w.has(tool), {sha(old), *(sha(data) for data, _ in files.values())})
        w.ask("bob", "POST", f"repos/bob/tool/pulls/{number}/merge", {"Do": "merge"}, 200)
        there = w.work / "there"
        w.git("bob", "clone", "-q", w.url("bob/tool.git", "bob", "http"), there, GIT_LFS_SKIP_SMUDGE="1")
        for name, (data, behind) in files.items():
            self.assertEqual(w.call("GET", f"bob/tool/media/branch/main/{name}")[1], data, name)
            # The program says the same.
            r = subprocess.run([CLIENTS / "git-lfs", "pointer", "--check", "--file", there / name], cwd=there, env=w.env("bob"), capture_output=True)
            self.assertEqual(r.returncode, 0, name)

    def test_many_files_that_are_no_pointers(self):
        """More than anybody would keep in memory. The merge request takes them, and the one pointer among them brings its file."""
        w = self.world()
        tool, fork, old = self.shared(w)
        new = b"new" * 1000
        w.upload("carol/tool", new, "carol")
        files = {f"{n}.txt": (b"%d sha256: " % n).ljust(4096, b"x") for n in range(4097)}
        number = self.bring(w, {**files, "zzz": pointer(new)})
        self.assertEqual(w.has(tool), {sha(old), sha(new)})
        self.assertFalse(w.ask_site("GET", "api/blood-source/v1/repos/bob/tool/large-files", who="bob")["incomplete"])
        w.ask("bob", "POST", f"repos/bob/tool/pulls/{number}/merge", {"Do": "merge"}, 200)

    def test_what_takes_too_long_comes_later(self):
        """A file that nobody can wait for does not hold up the merge request. A task looks at it, and until then that is said."""
        w = self.world()
        tool, fork, old = self.shared(w)
        new, late = b"new" * 1000, b"late" * 1000
        for data in (new, late):
            w.upload("carol/tool", data, "carol")
        self.bring(w, {"new": pointer(new), "late": pointer(late) + b"\n" * 150_000_000})
        self.assertIn(sha(new), w.has(tool))
        until(lambda: "large files of a merge request come later" in "".join(p["msg"] for p in w.server.problems()))
        until(lambda: sha(late) in w.has(tool), 60)
        until(lambda: w.query("SELECT count(*) FROM tasks WHERE kind = 'merge.files'") == [(0,)])
        self.assertEqual(w.get("bob/tool", late)[1], late)
        state = lambda: w.ask_site("GET", "api/blood-source/v1/repos/bob/tool/large-files", who="bob")["incomplete"]  # noqa: E731
        self.assertFalse(state())
        # As long as the task is there, also after it failed.
        w.server.stop()
        w.change("INSERT INTO tasks (kind, subject, state, due_at, created_at, failed_at, attempts, last_error) VALUES ('merge.files', ?, 'failed', 1, 1, 1, 1, 'x')", f"{tool} a b 1 0")
        w.start()
        self.assertTrue(state())
        self.assertFalse(w.ask_site("GET", "api/blood-source/v1/repos/carol/tool/large-files", who="bob")["incomplete"])

    def test_a_fork_that_is_level_gets_late_files(self):
        w = self.world()
        tool, fork, old = self.shared(w)
        late, secret = b"late" * 1000, b"secret" * 1000
        w.contents("bob/tool", "late.bin", pointer(late))
        w.ask("carol", "POST", "repos/carol/tool/sync_fork")
        w.upload("bob/tool", late)
        self.assertEqual(w.get("carol/tool", late)[0], 404)
        w.ask("carol", "POST", "repos/carol/tool/sync_fork")
        self.assertEqual(w.get("carol/tool", late)[1], late)
        # Not from an original that is private now, though Carol may read it: anybody could get it from her fork.
        w.ask("bob", "PATCH", "repos/bob/tool", {"private": True}, 200)
        w.ask("bob", "PUT", "repos/bob/tool/collaborators/carol", {"permission": "read"}, 204)
        w.upload("bob/tool", secret)
        w.raw("POST", "/api/v1/repos/carol/tool/sync_fork", "", Authorization="token " + w.tokens["carol"])
        self.assertEqual(w.has(fork), {sha(old), sha(late)})

    def test_a_merge_request_within_one_repository(self):
        w = self.world()
        tool, _, old = self.shared(w)
        new = b"new" * 1000
        w.ask("bob", "POST", "repos/bob/tool/branches", {"new_branch_name": "topic"}, 201)
        w.upload("bob/tool", new)
        w.contents("bob/tool", "new.bin", pointer(new), branch="topic")
        number = w.ask("bob", "POST", "repos/bob/tool/pulls", {"title": "t", "head": "topic", "base": "main"}, 201)["number"]
        w.ask("bob", "POST", f"repos/bob/tool/pulls/{number}/merge", {"Do": "merge"}, 200)
        self.assertEqual(w.has(tool), {sha(old), sha(new)})

    def test_whoever_may_push_to_the_head_may_upload_there(self):
        """Maintainers may push to the branch of a merge request from a fork, so their files have to get there, too."""
        w = self.world()
        tool, fork, _ = self.shared(w)
        w.contents("carol/tool", "x", b"x", who="carol")
        new = b"new" * 1000
        self.assertEqual(w.put("carol/tool", new, "bob")[0], 403)
        w.ask("carol", "POST", "repos/bob/tool/pulls", {"title": "t", "head": "carol:main", "base": "main", "maintainer_can_modify": True, "allow_maintainer_edit": True}, 201)
        w.ask("carol", "PATCH", "repos/bob/tool/pulls/1", {"allow_maintainer_edit": True}, 201)
        self.assertEqual(w.put("carol/tool", new, "bob")[0], 200)
        self.assertIn(sha(new), w.has(fork))
        self.assertEqual(w.put("carol/tool", b"dave's", "dave")[0], 403)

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

    def test_moving_and_deleting(self):
        w = self.world()
        w.ask("bob", "POST", "orgs", {"username": "acme"}, 201)
        tool, fork, old = self.shared(w)
        w.ask("bob", "PATCH", "repos/bob/tool", {"name": "machine"})
        # The old name leads there, also for git-lfs, and the addresses in the answer have the new one.
        _, answer = w.batch("bob/tool", "download", old)
        self.assertIn("/bob/machine.git/", answer["objects"][0]["actions"]["download"]["href"])
        self.assertEqual(w.get("bob/tool", old)[1], old)
        w.ask("bob", "POST", "repos/bob/machine/transfer", {"new_owner": "acme"}, 202)
        self.assertEqual(w.get("acme/machine", old)[1], old)
        w.ask("bob", "DELETE", "repos/acme/machine", None, 204)
        self.assertEqual(w.get("acme/machine", old, "bob")[0], 404)
        self.assertEqual(w.has(tool), {sha(old)})
        [there] = w.ask_site("GET", "api/blood-source/v1/deleted-repositories?owner=acme", who="bob")
        w.ask_site("POST", f"api/blood-source/v1/deleted-repositories/{there['id']}/undelete", {}, "bob")
        self.assertEqual(w.get("acme/machine", old, "bob")[1], old)


class Limits(Case):
    """Nobody takes all of the disk, the places or the memory."""

    def test_sizes(self):
        w = self.world(people=PEOPLE, ssh=False, config="[lfs]\nfile_mb = 1\nowner_mb = 2\n")
        for name in ("a", "b"):
            w.create(name, private=False)
        w.create("c", who="carol")
        big, one, two = os.urandom(1_000_001), os.urandom(900_000), os.urandom(900_000)
        self.assertEqual(code_of(w.batch("bob/a", "upload", big, who="bob")), 422)
        self.assertIn("at most 1.0 MB", said(w.put("bob/a", big, "bob")))
        w.upload("bob/a", one)
        # In all repositories of one owner, each file once.
        w.upload("bob/b", one)
        w.upload("bob/b", two)
        three = os.urandom(900_000)
        self.assertEqual(code_of(w.batch("bob/a", "upload", three, who="bob")), 507)
        self.assertEqual(w.put("bob/a", three, "bob")[0], 507)
        # Two in one question that only fit alone.
        status, answer = w.batch("carol/c", "upload", big[:990_000], big[1:990_001], big[2:990_002], who="carol")
        self.assertEqual([o.get("error", {}).get("code") for o in answer["objects"]], [None, None, 507])
        # git-lfs says it in words.
        here = w.make()
        w.track(here, "*.bin")
        w.lfs_commit(here, {"a.bin": three})
        r = w.git("bob", "push", w.url("bob/a.git", "bob", "http"), "main", cwd=here, ok=False)
        self.assertIn("There is no room for this file: the repositories of one owner can have 2.0 MB of large files here.", r.stderr)
        # A fork of Bob's files counts for Carol, and is never refused for that.
        w.ask("carol", "POST", "repos/bob/b/forks", {"name": "forked"}, 202)
        self.assertEqual(w.put("carol/c", three, "carol")[0], 507)

    def test_free_space(self):
        free = os.statvfs("/tmp").f_bavail * os.statvfs("/tmp").f_bsize
        w = self.world(ssh=False, config=f"[large_files]\nkeep_free_mb = {free // 1_000_000 * 2}\n")
        w.create("tool")
        self.assertEqual(code_of(w.batch("bob/tool", "upload", b"x", who="bob")), 507)
        self.assertIn("disk of the server is full", said(w.put("bob/tool", b"x", "bob")))

    def begin(self, w, who, repo, data, source="127.0.0.1"):
        """Sends all of a file but its last byte."""
        s = socket.create_connection(w.server.address.split(":"), source_address=(source, 0))
        self.addCleanup(s.close)
        s.sendall(f"PUT /{repo}.git/info/lfs/objects/{sha(data)}/{len(data)} HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer {w.tokens[who]}\r\nContent-Length: {len(data)}\r\n\r\n".encode() + data[:-1])
        return s

    def test_places(self):
        """One person cannot take all places for uploads, slow ones give way, and everything else goes on."""
        w = self.world(people=PEOPLE, ssh=False, config="[http]\nexchanges = 1\n[large_files]\nuploads = 4\nuploads_per_person = 2\n")
        for who in ("bob", "carol", "dave"):
            w.create("tool", who=who)
        going = lambda: len(list((w.data / "large-files" / "tmp").iterdir()))  # noqa: E731
        slow = []
        for n, who in enumerate(["bob", "bob", "carol", "carol"]):
            data = bytes([n]) * 100_000
            slow.append((self.begin(w, who, f"{who}/tool", data, f"127.0.0.{n // 2 + 2}"), data))
            until(lambda n=n: going() == n + 1)
            if n == 1:
                status, text, headers = w.put("bob/tool", b"third", "bob")
                self.assertEqual((status, headers["Retry-After"]), (429, "15"), text)
                self.assertIn("You have 2 uploads going already", json.loads(text)["message"])
        # No place is left. Batches, pages and pushes of Git need none of them.
        self.assertEqual(w.batch("dave/tool", "upload", b"fifth", who="dave")[0], 200)
        here = w.make()
        w.git("dave", "push", w.url("dave/tool.git", "dave", "http"), "main", cwd=here)
        # Dave gets the place of one that does not move, and the others can still end.
        w.upload("dave/tool", b"fifth", "dave")
        until(lambda: going() < 4)
        ended = 0
        for s, data in slow:
            with contextlib.suppress(OSError):
                s.sendall(data[-1:])
                ended += s.recv(100).startswith(b"HTTP/1.1 200")
        self.assertGreaterEqual(ended, 2)
        until(lambda: going() == 0)

    def test_an_upload_that_hardly_moves_ends(self):
        """Also when nobody waits for its place. Its bytes go with it. A thin line gets through."""
        w = self.world(ssh=False)
        r = w.create("tool")["id"]
        silent, trickle, thin = (os.urandom(400_000) for _ in range(3))
        # The server opens a file when 64 KiB of it are there.
        going = {}
        for data in (silent, trickle, thin):
            s = going[data] = socket.create_connection(w.server.address.split(":"))
            self.addCleanup(s.close)
            s.sendall(f"PUT /bob/tool.git/info/lfs/objects/{sha(data)}/{len(data)} HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer {w.tokens['bob']}\r\nContent-Length: {len(data)}\r\n\r\n".encode() + data[:70_000])
        new = w.data / "large-files" / "tmp"
        until(lambda: len(list(new.iterdir())) == 3)
        # A byte or 20 kB every 5 seconds, until the first two have ended.
        at = 70_000
        while len(list(new.iterdir())) > 1:
            self.assertLess(at, len(thin), "they are still there")
            time.sleep(5)
            with contextlib.suppress(OSError):
                going[trickle].sendall(trickle[at:at + 1])
            going[thin].sendall(thin[at:at + 20_000])
            at += 20_000
        for data in (silent, trickle):
            self.assertRegex(going[data].recv(100), rb"^HTTP/1.1 408")
        going[thin].sendall(thin[at:])
        self.assertRegex(going[thin].recv(100), rb"^HTTP/1.1 200")
        self.assertEqual(w.has(r), {sha(thin)})

    def test_a_push_with_many_files(self):
        """git-lfs sends eight at once. There are fewer places, so some wait, and all arrive."""
        w = self.world(ssh=False, config="[large_files]\nuploads = 4\n")
        r = w.create("tool")["id"]
        here = w.make()
        w.track(here, "*.bin")
        files = {f"{n}.bin": os.urandom(400_000) for n in range(40)}
        w.lfs_commit(here, files)
        w.git("bob", "push", w.url("bob/tool.git", "bob", "http"), "main", cwd=here)
        self.assertEqual(w.has(r), {sha(d) for d in files.values()})

    def test_together_not_more_than_the_owner_may(self):
        w = self.world(people=PEOPLE, ssh=False, config="[lfs]\nowner_mb = 1\n")
        w.create("tool")
        first = self.begin(w, "bob", "bob/tool", b"a" * 700_000)
        until(lambda: list((w.data / "large-files" / "tmp").iterdir()))
        self.assertEqual(w.put("bob/tool", b"b" * 700_000, "bob")[0], 507)
        # The same file for another repository of the same owner takes no more room.
        w.create("more")
        second = self.begin(w, "bob", "bob/more", b"a" * 700_000)
        until(lambda: len(list((w.data / "large-files" / "tmp").iterdir())) == 2)
        for s in (first, second):
            s.sendall(b"a")
            self.assertRegex(s.recv(100), rb"^HTTP/1.1 200")
        # What was free at the beginning can be gone at the end.
        w.create("other", who="carol", private=False)
        last = self.begin(w, "carol", "carol/other", b"c" * 700_000)
        until(lambda: list((w.data / "large-files" / "tmp").iterdir()))
        w.ask("bob", "PATCH", "repos/bob/tool", {"private": False}, 200)
        fork = w.ask("carol", "POST", "repos/bob/tool/forks", {}, 202)["id"]
        until(lambda: w.has(fork))
        last.sendall(b"c")
        self.assertRegex(last.recv(100), rb"^HTTP/1.1 507")
        self.assertFalse(w.large(b"c" * 700_000).exists())
        self.assertEqual(w.query("SELECT count(*) FROM large_files"), [(1,)])

    def test_whoever_is_done_first_gets_the_room_of_an_owner(self):
        """An upload that goes on takes nothing from other people's, however long it lasts. At the end the limit holds."""
        w = self.world(people=PEOPLE, ssh=False, config="[lfs]\nowner_mb = 1\n")
        w.create("tool")
        w.ask("bob", "PUT", "repos/bob/tool/collaborators/carol", {"permission": "write"}, 204)
        slow, mine = os.urandom(700_000), os.urandom(700_000)
        s = self.begin(w, "carol", "bob/tool", slow)
        until(lambda: list((w.data / "large-files" / "tmp").iterdir()))
        # Her own do count for her.
        self.assertEqual(w.put("bob/tool", os.urandom(700_000), "carol")[0], 507)
        w.upload("bob/tool", mine)
        s.sendall(slow[-1:])
        self.assertRegex(s.recv(100), rb"^HTTP/1.1 507")
        self.assertEqual((w.large(slow).exists(), w.large(mine).exists()), (False, True))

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

    def test_a_file_that_the_owner_has_is_free(self):
        w = self.world(people=PEOPLE, ssh=False, config="[lfs]\nowner_mb = 1\n")
        data, new = os.urandom(900_000), os.urandom(900_000)
        for name in ("tool", "vault", "third"):
            w.create(name)
        w.upload("bob/vault", data)
        # Damage heals although nothing else fits any more, in the same repository and in another one.
        w.large(data).write_bytes(b"damaged")
        self.assertIn("actions", w.batch("bob/vault", "upload", data, who="bob")[1]["objects"][0])
        w.upload("bob/vault", data)
        self.assertEqual(w.large(data).read_bytes(), data)
        self.assertIsNone(code_of(w.batch("bob/third", "upload", data, who="bob")))
        w.upload("bob/third", data)
        # Whoever may write to one repository learns nothing of what the owner has in others.
        w.ask("bob", "PUT", "repos/bob/tool/collaborators/carol", {"permission": "write"}, 204)
        answers = []
        for one in (data, new):
            status, text, _ = w.put("bob/tool", one, "carol")
            answers.append((code_of(w.batch("bob/tool", "upload", one, who="carol")), status, json.loads(text)["message"]))
        self.assertEqual((answers[0][:2], answers[0]), ((507, 507), answers[1]))
        w.ask("bob", "PUT", "repos/bob/vault/collaborators/carol", {"permission": "read"}, 204)
        self.assertEqual(w.put("bob/tool", data, "carol")[0], 200)
        # Bob deletes all of them and begins again.
        for name in ("tool", "vault", "third"):
            w.ask("bob", "DELETE", f"repos/bob/{name}", None, 204)
        w.create("again")
        self.assertEqual(w.put("bob/again", new, "bob")[0], 507)
        w.upload("bob/again", data)

    def test_healing_takes_no_room_from_others(self):
        """A file that a merge brought is not for its owner to pay, also not while somebody uploads it again."""
        w = self.world(people=PEOPLE, ssh=False, config="[lfs]\nowner_mb = 1\n")
        tool = w.create("tool", private=False, auto_init=True)["id"]
        given, own = os.urandom(900_000), os.urandom(900_000)
        fork = w.ask("carol", "POST", "repos/bob/tool/forks", {}, 202)["id"]
        until(lambda: w.query("SELECT count(*) FROM refs WHERE repository_id = ?", fork)[0][0])
        w.upload("carol/tool", given, "carol")
        w.contents("carol/tool", "a.bin", pointer(given), who="carol")
        w.ask("carol", "POST", "repos/bob/tool/pulls", {"title": "t", "head": "carol:main", "base": "main"}, 201)
        self.assertEqual(w.query("SELECT came_by FROM lfs_files WHERE repository_id = ?", tool), [("merge",)])
        w.large(given).write_bytes(b"damaged")
        healing = self.begin(w, "bob", "bob/tool", given)
        until(lambda: list((w.data / "large-files" / "tmp").iterdir()))
        w.upload("bob/tool", own)
        healing.sendall(given[-1:])
        self.assertRegex(healing.recv(100), rb"^HTTP/1.1 200")
        self.assertEqual(w.large(given).read_bytes(), given)
        self.assertEqual(w.put("bob/tool", os.urandom(900_000), "bob")[0], 507)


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

    def test_what_saves_a_file(self):
        w = self.world()
        r = w.create("tool", auto_init=True)["id"]
        other = w.create("other", who="carol")["id"]
        files = {name: name.encode() * 500 for name in ("asked", "pushed", "uploaded", "elsewhere", "alone")}
        for data in files.values():
            w.upload("bob/tool", data)
        self.pass_days(1)
        w.run_task()
        self.assertEqual(set(self.marks(w, r).values()), {1})
        self.pass_days(29.5)
        # git-lfs asks before a push, somebody uploads it again, a pointer comes without either, or somebody else has it.
        self.assertNotIn("actions", w.batch("bob/tool", "upload", files["asked"], who="bob")[1]["objects"][0])
        w.upload("bob/tool", files["uploaded"])
        w.contents("bob/tool", "pushed.bin", pointer(files["pushed"]))
        w.upload("carol/other", files["elsewhere"], "carol")
        w.contents("carol/other", "a.bin", pointer(files["elsewhere"]), who="carol")
        self.pass_days(1)
        w.run_task()
        marks = self.marks(w, r)
        self.assertEqual((sorted(marks), marks[sha(files["pushed"])]), (sorted(sha(files[n]) for n in ("asked", "pushed", "uploaded")), 0))
        self.assertEqual(w.has(other), {sha(files["elsewhere"])})
        for _ in range(2):
            self.pass_days(31)
            w.run_task()
        self.assertEqual([w.large(files[n]).exists() for n in ("pushed", "elsewhere", "alone")], [True, True, False])
        self.assertEqual(w.get("carol/other", files["elsewhere"], "carol")[1], files["elsewhere"])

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

    def test_damaged_objects(self):
        """One object that is gone or cannot be read, and nothing of the repository is marked."""
        w = self.world()
        used, never = b"used" * 500, b"never" * 500
        places = {}
        for number, (what, how) in enumerate([(what, how) for what in ("blob", "tree", "commit") for how in ("gone", "empty", "garbage", "half")]):
            name = f"tool-{number}"
            r = w.create(name, auto_init=True)["id"]
            for data in (used, never):
                w.upload(f"bob/{name}", data)
            w.contents(f"bob/{name}", "a.bin", pointer(used))
            w.contents(f"bob/{name}", "b", b"b")
            place = w.directory(r)
            of = {"blob": "main:a.bin", "tree": "main~1^{tree}", "commit": "main~1"}[what]
            oid = subprocess.run(["git", "-C", place, "rev-parse", of], capture_output=True, encoding="ascii", check=True).stdout.strip()
            file = place / "objects" / oid[:2] / oid[2:]
            whole = file.read_bytes()
            file.unlink()
            if how != "gone":
                file.write_bytes({"empty": b"", "garbage": b"x" * 50, "half": whole[:len(whole) // 2]}[how])
            places[r] = (f"{what} {how}", file, whole)
        for days in (1, 31, 31):
            self.pass_days(days)
            w.run_task(result="failed")
        self.assertEqual({places[r][0]: self.marks(w, r) for r in places}, {name: {sha(used): 0, sha(never): 0} for name, _, _ in places.values()})
        for _, file, whole in places.values():
            file.unlink(missing_ok=True)
            file.write_bytes(whole)
        w.run_task()
        self.assertEqual([self.marks(w, r) for r in places], [{sha(used): 0, sha(never): 1}] * len(places))

    def loose(self, w, repository, of):
        """The file of an object, and what Git calls it."""
        place = w.directory(repository)
        oid = subprocess.run(["git", "-C", place, "rev-parse", of], capture_output=True, encoding="ascii", check=True).stdout.strip()
        return place / "objects" / oid[:2] / oid[2:]

    def test_a_large_file_that_names_one_keeps_it(self):
        """The regular look reads small files only. Before anything goes, all of every file is searched."""
        w = self.world()
        r = w.create("tool", auto_init=True)["id"]
        files = {name: name.encode() * 500 for name in ("lines", "deep", "never")}
        for data in files.values():
            w.upload("bob/tool", data)
        w.contents("bob/tool", "lines", pointer(files["lines"]) + b"\n" * 5000)
        w.contents("bob/tool", "deep", b"x" * 3_000_000 + sha(files["deep"]).upper().encode() + b"y" * 1_000_000)
        for days in (1, 31, 31, 31, 1):
            self.pass_days(days)
            w.run_task()
        self.assertEqual({name: sha(data) in w.has(r) for name, data in files.items()}, {"lines": True, "deep": True, "never": False})
        self.assertEqual({name: w.large(data).exists() for name, data in files.items()}, {"lines": True, "deep": True, "never": False})
        self.assertEqual(w.get("bob/tool", files["lines"], "bob")[1], files["lines"])

    def test_an_object_that_is_another_one(self):
        """The pointer's object has the content of another file, whole and well compressed. Only comparing it with its id shows that."""
        w = self.world()
        r = w.create("tool", auto_init=True)["id"]
        used = b"used" * 500
        w.upload("bob/tool", used)
        w.contents("bob/tool", "a.bin", pointer(used))
        file = self.loose(w, r, "main:a.bin")
        whole = file.read_bytes()
        file.unlink()
        file.write_bytes(zlib.compress(b"blob 5\0other"))
        self.pass_days(1)
        w.run_task()
        for days in (31, 31):
            self.pass_days(days)
            w.run_task(result="failed")
        self.assertEqual((w.has(r), w.large(used).exists()), ({sha(used)}, True))
        file.unlink()
        file.write_bytes(whole)
        w.run_task()
        self.assertEqual(self.marks(w, r), {sha(used): 0})

    def test_a_look_that_finds_everything_is_short(self):
        """Following all refs takes long in a large repository. If nothing would get a mark, that is left out."""
        w = self.world()
        r = w.create("tool", auto_init=True)["id"]
        used, never = b"used" * 500, b"never" * 500
        w.upload("bob/tool", used)
        w.contents("bob/tool", "a.bin", pointer(used))
        w.contents("bob/tool", "b", b"b")
        # Only following the refs shows that this is missing.
        file = self.loose(w, r, "main:b")
        whole = file.read_bytes()
        file.unlink()
        self.pass_days(1)
        w.run_task()
        self.assertEqual(self.marks(w, r), {sha(used): 0})
        w.upload("bob/tool", never)
        self.pass_days(1)
        w.run_task(result="failed")
        self.assertEqual(self.marks(w, r), {sha(used): 0, sha(never): 0})
        file.write_bytes(whole)
        w.run_task()
        self.assertEqual(self.marks(w, r), {sha(used): 0, sha(never): 1})

    def test_a_deleted_repository_keeps_its_files(self):
        w = self.world()
        r = w.create("tool", auto_init=True)["id"]
        data = b"x" * 5000
        w.upload("bob/tool", data)
        self.pass_days(1)
        w.run_task()
        self.assertEqual(self.marks(w, r), {sha(data): 1})
        self.pass_days(20)
        w.ask("bob", "DELETE", "repos/bob/tool", None, 204)
        self.pass_days(20)
        w.run_task()
        self.assertEqual(w.has(r), {sha(data)})
        w.ask_site("POST", f"api/blood-source/v1/deleted-repositories/{r}/undelete", {}, "bob")
        self.assertEqual(w.get("bob/tool", data, "bob")[1], data)

    def test_a_question_during_the_clean_up(self):
        """Another connection is just deleting the row. Who asks meanwhile must not hear that the file is there."""
        w = self.world()
        r = w.create("tool", auto_init=True)["id"]
        data = b"x" * 5000
        w.upload("bob/tool", data)
        self.pass_days(1)
        w.run_task()
        self.assertEqual(self.marks(w, r), {sha(data): 1})
        # The time at which a token was last used is written once in a while, and that would wait for the lock below.
        w.batch("bob/tool", "download", data, who="bob")
        answers = []
        with contextlib.closing(sqlite3.connect(w.data / "blood-source.db", isolation_level=None, timeout=20)) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM lfs_files WHERE repository_id = ?", (r,))
            asking = threading.Thread(target=lambda: answers.append(w.batch("bob/tool", "upload", data, who="bob")))
            asking.start()
            # Long enough for the server to look at the row as it was. If it is slower, it sees the end and is right as well.
            time.sleep(1)
            db.execute("COMMIT")
            asking.join()
        self.assertIn("actions", answers[0][1]["objects"][0], answers)

    def test_a_repository_that_goes(self):
        w = self.world()
        w.create("tool", auto_init=True)
        data, both = b"x" * 5000, b"y" * 5000
        w.create("other", who="carol")
        w.upload("bob/tool", data)
        w.upload("bob/tool", both)
        w.upload("carol/other", both, "carol")
        w.contents("bob/tool", "a.bin", pointer(data))
        w.contents("carol/other", "a.bin", pointer(both), who="carol")
        w.ask("bob", "DELETE", "repos/bob/tool", None, 204)
        self.pass_days(31)
        w.run_task("cleanup")
        until(lambda: w.query("SELECT count(*) FROM repositories WHERE name = 'tool'") == [(0,)])
        w.run_task()
        self.assertTrue(w.large(data).exists())
        self.pass_days(31)
        w.run_task()
        self.assertEqual((w.large(data).exists(), w.large(both).exists()), (False, True))

    def test_thousands_of_pointers(self):
        """In packs, as a push brings them, and with other small files between them."""
        w = self.world()
        for format in FORMATS:
            with self.subTest(format=format):
                r = w.create(f"tool-{format}", object_format_name=format)["id"]
                used = [b"%d" % n * 1000 for n in range(1, 4)]
                unused = f"unused {format}".encode()
                for data in (*used, unused):
                    w.upload(f"bob/tool-{format}", data)
                here = w.make(f"work-{format}", format=format)
                for n in range(6000):
                    (here / f"{n}").write_bytes(pointer(used[n // 2000]) if n % 2000 == 1999 else pointer(b"%d" % n) if n % 2 else b"version %d" % n)
                w.commit(here)
                w.git("bob", "push", "-q", w.url(f"bob/tool-{format}.git", "bob", "http"), "main", cwd=here)
                self.pass_days(1)
                w.run_task()
                self.assertEqual(self.marks(w, r), {**{sha(d): 0 for d in used}, sha(unused): 1})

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

    def test_a_pass_ends(self):
        self.addCleanup(setattr, accounts, "BINARY", accounts.BINARY)
        self.w = w = Case.world(self, start=False, people=("ada", "bob"), binary=Path(helper("test_server")))
        self.clock, self.ahead = w.top / "clock", 0
        w.start(BS_TEST_CLOCK=str(self.clock))
        w.create("tool")
        up = w.pass_for("bob", "bob/tool", "upload")["header"]["Authorization"]
        self.assertEqual(w.put("bob/tool", b"x", None, auth=up)[0], 200)
        self.pass_days(1700 / 86400)
        self.assertEqual(w.put("bob/tool", b"y", None, auth=up)[0], 200)
        _, answer = w.batch("bob/tool", "upload", b"z", auth=up)
        self.assertLessEqual(answer["objects"][0]["actions"]["upload"]["expires_in"], 100)
        self.pass_days(101 / 86400)
        got = w.put("bob/tool", b"z", None, auth=up)
        self.assertEqual((got[0], said(got)), (401, "The credential from SSH is not valid for this, or not any more. Try again."))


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

    def test_during_uploads(self):
        """Every backup is whole while people upload, and has all that was confirmed before it began."""
        w = self.world(people=PEOPLE, ssh=False)
        done, stop, problems = [], threading.Event(), []

        def work(who):
            try:
                w.create("tool", who=who)
                while not stop.is_set():
                    data = os.urandom(150_000)
                    w.upload(f"{who}/tool", data, who)
                    done.append((who, data))
            except BaseException as e:
                problems.append(e)
                raise

        people = [threading.Thread(target=work, args=(who,)) for who in ("bob", "carol", "dave")]
        for p in people:
            p.start()
        there = w.top / "backups"
        there.mkdir()
        backups = []
        try:
            for n in range(4):
                until(lambda n=n: len(done) >= 5 * (n + 1) or problems)
                before = list(done)
                backups.append((self.backup(w, there), before))
        finally:
            stop.set()
            for p in people:
                p.join()
        self.assertEqual(problems, [])
        for made, before in backups:
            self.assertEqual(made["damaged"], [])
            self.tool(w, "backup", "verify", made["path"])
        made, before = backups[-1]
        w.server.stop()
        w.data = w.top / "back"
        self.tool(w, "restore", made["path"], "--data", w.data)
        w.start()
        for who, data in before:
            self.assertEqual(w.get(f"{who}/tool", data, who)[1], data)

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
