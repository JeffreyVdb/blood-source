#!/usr/bin/env python3
"""Wikis: their Git repository over HTTP and SSH, their pages, and what happens to them with their repository.

    tests/wiki/run.py [binary] [name...]    the tests whose name contains one of the names

Python's standard library, git and OpenSSH only.
"""

import http.server
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from git.world import FORMATS, SSHD, WAYS, World  # noqa: E402
from lfs.world import World as LargeWorld, until  # noqa: E402


class Case(accounts.unittest.TestCase):
    maxDiff = None

    def world(self, start=True, kind=World, **more):
        temporary = tempfile.TemporaryDirectory(prefix="bs-wiki-", ignore_cleanup_errors=True)
        self.addCleanup(temporary.cleanup)
        w = kind(Path(temporary.name).resolve(), **more)
        self.addCleanup(w.close)
        if start:
            w.start()
        return w

    def tool(self, w, *words, ok=True):
        r = subprocess.run([str(accounts.BINARY), *map(str, words)], capture_output=True, encoding="utf-8", timeout=120, env={"PATH": os.environ["PATH"]})
        if ok:
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def pages(self, w, name="site", files=None, format="sha1", branch="main"):
        """A clone with pages in it."""
        here = w.work / name
        w.git(None, "init", "-q", "-b", branch, f"--object-format={format}", here)
        self.write(w, here, files or {"Home.md": "# Home\n"})
        return here

    def write(self, w, here, files, text="by git"):
        for path, data in files.items():
            (here / path).parent.mkdir(parents=True, exist_ok=True)
            (here / path).write_text(data)
        w.git(None, "add", "-A", cwd=here)
        w.git(None, "commit", "-qm", text, cwd=here)
        return w.git(None, "rev-parse", "HEAD", cwd=here).stdout.strip()

    def wiki(self, w, repository):
        """The number of the wiki of a repository, or None."""
        rows = w.query("SELECT id FROM repositories WHERE wiki_of = ? AND deleted_at IS NULL", repository)
        return rows[0][0] if rows else None

    def change(self, w, text, *values):
        """Changes the database behind the back of a server that is stopped."""
        import sqlite3
        db = sqlite3.connect(w.data / "blood-source.db")
        with db:
            db.execute(text, values)
        db.close()


class Git(Case):
    """The repository of Git behind a wiki."""

    def test_clone_and_push(self):
        w = self.world()
        for way in WAYS:
            for format in FORMATS:
                with self.subTest(way=way, format=format):
                    name = f"{way}-{format}"
                    r = w.create(name)["id"]
                    url = w.url(f"bob/{name}.wiki.git", "bob", way)
                    # Nobody has written anything, so there is none yet, and looking makes none.
                    w.git("bob", "clone", url, f"{name}-none", ok=False)
                    self.assertIsNone(self.wiki(w, r))
                    here = self.pages(w, name, format=format)
                    w.git("bob", "push", "-q", url, "main", cwd=here)
                    wiki = self.wiki(w, r)
                    w.check(wiki)
                    self.assertEqual(w.format(wiki), format)
                    # Its format is its own.
                    self.assertEqual(w.format(r), "sha1")
                    w.git("bob", "clone", "-q", url.removesuffix(".git"), f"{name}-clone")
                    there = w.work / f"{name}-clone"
                    self.assertEqual((there / "Home.md").read_text(), "# Home\n")
                    new = self.write(w, there, {"Home.md": "# Changed\n"})
                    w.git("bob", "push", "-q", cwd=there)
                    self.assertEqual(w.check(wiki)["refs/heads/main"], new)
                    self.assertEqual(w.refs(r), {})
                    # A push that is no fast-forward keeps what it replaces, as everywhere.
                    w.git(None, "commit", "-q", "--amend", "-m", "other", cwd=there)
                    w.git("bob", "push", "-q", cwd=there, ok=False)
                    w.git("bob", "push", "-q", "--force", cwd=there)
                    self.assertIn(new, w.kept(wiki))
        self.assertEqual(len(w.ask("bob", "GET", "user/repos")), 4)
        self.assertEqual(w.ask("ada", "GET", "repos/search?q=wiki")["data"], [])
        w.server.stop()
        self.assertEqual(w.server.problems(), [])

    def test_the_first_push_chooses_the_branch(self):
        w = self.world()
        for way in WAYS:
            r = w.create(way)["id"]
            here = self.pages(w, way, branch="master")
            w.git("bob", "push", "-q", w.url(f"bob/{way}.wiki.git", "bob", way), "master", cwd=here)
            self.assertEqual(w.query("SELECT default_branch FROM repositories WHERE id = ?", self.wiki(w, r)), [("master",)])
            w.git("bob", "clone", "-q", w.url(f"bob/{way}.wiki", "bob", way), f"{way}-clone")
            self.assertTrue((w.work / f"{way}-clone/Home.md").exists())

    def test_two_first_pushes_at_once(self):
        w = self.world()
        r = w.create("tool")["id"]
        clones = [self.pages(w, f"site{i}", {f"Page{i}.md": str(i)}) for i in range(6)]
        started = [w.start_git("bob", "push", "-q", w.url("bob/tool.wiki.git", "bob", WAYS[i % 2]), f"main:refs/heads/b{i}", cwd=c) for i, c in enumerate(clones)]
        for p in started:
            out, _ = p.communicate(timeout=60)
            self.assertEqual(p.returncode, 0, out)
        self.assertEqual(w.query("SELECT count(*) FROM repositories WHERE wiki_of = ?", r), [(1,)])
        self.assertEqual(len(w.check(self.wiki(w, r))), 6)

    def test_who_may_and_who_learns_nothing(self):
        w = self.world(people=("ada", "bob", "carol", "dave", "eve"))
        for name, private in (("secret", True), ("open", False), ("bare", True)):
            w.create(name, private=private)
        here = self.pages(w)
        for name in ("secret", "open"):
            w.git("bob", "push", "-q", w.url(f"bob/{name}.wiki", "bob", "http"), "main", cwd=here)
            w.ask("bob", "PUT", f"repos/bob/{name}/collaborators/carol", {"permission": "read"}, 204)
            w.ask("bob", "PUT", f"repos/bob/{name}/collaborators/dave", {"permission": "write"}, 204)

        def said(who, name, way, *words):
            r = w.git(who, *words, w.url(f"bob/{name}.wiki.git", who, way), *(["main"] if words[0] == "push" else []), cwd=here, ok=None)
            return r.returncode, (r.stdout + r.stderr).replace(name, "NAME")
        for way in WAYS:
            for who in (None, "eve"):
                if who or way == "http":
                    for words in (("ls-remote",), ("push",)):
                        with self.subTest(way=way, who=who, words=words):
                            missing = said(who, "nothing", way, *words)
                            self.assertNotEqual(missing[0], 0)
                            self.assertEqual(said(who, "secret", way, *words), missing)
                            self.assertEqual(said(who, "bare", way, *words), missing)
            self.assertEqual(said("carol", "secret", way, "ls-remote")[0], 0)
            self.assertNotEqual(said("carol", "secret", way, "push")[0], 0)
            self.assertEqual(said("dave", "secret", way, "push")[0], 0)
            self.assertEqual(said("eve", "open", way, "ls-remote")[0], 0)
            self.assertNotEqual(said("eve", "open", way, "push")[0], 0)
        self.assertEqual(said(None, "open", "http", "ls-remote")[0], 0)
        # To the byte, for whoever asks without git.
        for service in ("git-upload-pack", "git-receive-pack"):
            for who in (None, "eve"):
                auth = {"Authorization": "token " + w.tokens[who]} if who else {}
                answers = [w.raw("GET", f"/bob/{name}.wiki.git/info/refs?service={service}", **auth) for name in ("nothing", "secret", "bare")]
                bodies = {(status, body.replace(name.encode(), b"NAME")) for (status, body, _), name in zip(answers, ("nothing", "secret", "bare"))}
                self.assertEqual(len(bodies), 1, bodies)

    def test_with_its_repository(self):
        w = self.world(people=("ada", "bob", "eve"))
        r = w.create("before")["id"]
        old = {way: w.url("bob/before.wiki.git", "bob", way) for way in WAYS}
        here = self.pages(w)
        w.git("bob", "push", "-q", old["http"], "main", cwd=here)
        wiki = self.wiki(w, r)
        w.ask("bob", "PATCH", "repos/bob/before", {"name": "after"})
        w.ask("bob", "POST", "orgs", {"username": "acme"}, 201)

        def works(now):
            for way in WAYS:
                self.assertIn(now, w.git("bob", "ls-remote", old[way]).stderr)
                w.git("bob", "ls-remote", w.url(f"{now}.wiki.git", "bob", way))
                self.assertNotIn("after", w.git("eve", "ls-remote", w.url("bob/before.wiki.git", "eve", way), ok=False).stderr)
        works("bob/after")
        w.ask("bob", "POST", "repos/bob/after/transfer", {"new_owner": "acme"}, 202)
        works("acme/after")
        url = w.url("acme/after.wiki.git", "bob", "http")
        w.ask("bob", "PATCH", "repos/acme/after", {"archived": True})
        self.write(w, here, {"New.md": "new"})
        self.assertIn("archived", w.git("bob", "push", url, "main", cwd=here, ok=False).stderr)
        w.git("bob", "ls-remote", url)
        w.ask("bob", "PATCH", "repos/acme/after", {"archived": False})
        w.git("bob", "push", "-q", url, "main", cwd=here)
        # Gone with it, and back with it.
        w.ask("bob", "DELETE", "repos/acme/after", want=204)
        for way in WAYS:
            w.git("bob", "ls-remote", w.url("acme/after.wiki.git", "bob", way), ok=False)
        self.assertEqual(w.raw("POST", f"/api/blood-source/v1/deleted-repositories/{r}/undelete", "{}", Authorization="token " + w.tokens["bob"], Content_Type="application/json")[0], 200)
        w.git("bob", "clone", "-q", url, "back")
        self.assertEqual((w.work / "back/New.md").read_text(), "new")
        w.check(wiki)
        # For good.
        key = w.directory(wiki)
        w.ask("bob", "DELETE", "repos/acme/after", want=204)
        w.server.stop()
        self.change(w, "UPDATE repositories SET purge_after = 1 WHERE deleted_at IS NOT NULL")
        self.change(w, "UPDATE schedules SET next_at = 0 WHERE kind = 'cleanup'")
        w.start()
        until(lambda: not key.exists() and not w.query("SELECT 1 FROM repositories") and not w.query("SELECT 1 FROM purges"))

    def test_a_push_does_nothing_else(self):
        """No workflow, no issue closed, no webhook for a push, and nothing in what people did."""
        w = self.world(config='[webhooks]\nallowed_hosts = "127.0.0.1"\n')
        got = []

        class Take(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                got.append(self.headers["X-Gitea-Event"])
                self.send_response(200)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *_):
                pass
        hook = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Take)
        threading.Thread(target=hook.serve_forever, daemon=True).start()
        self.addCleanup(hook.server_close)
        self.addCleanup(hook.shutdown)
        r = w.create("tool")["id"]
        w.ask("bob", "PATCH", "repos/bob/tool", {"has_actions": True})
        w.ask("bob", "POST", "repos/bob/tool/issues", {"title": "One"}, 201)
        events = ["push", "create", "delete", "issues", "repository"]
        w.ask("bob", "POST", "repos/bob/tool/hooks", {"type": "forgejo", "active": True, "events": events, "config": {"url": f"http://127.0.0.1:{hook.server_port}/", "content_type": "json"}}, 201)
        here = self.pages(w, files={"Home.md": "x", ".forgejo/workflows/a.yml": "on: push\njobs:\n  a:\n    runs-on: x\n    steps:\n      - run: 'true'\n"})
        self.write(w, here, {"Home.md": "y"}, "Fixes #1, closes bob/tool#1")
        w.git("bob", "push", "-q", w.url("bob/tool.wiki.git", "bob", "http"), "main", "main:refs/heads/other", cwd=here)
        # What follows it in the same queue has arrived, so what it caused would have too.
        w.git("bob", "push", "-q", w.url("bob/tool.git", "bob", "http"), "main:refs/heads/last", cwd=self.pages(w, "code", {"a": "a"}))
        until(lambda: "push" in got)
        self.assertEqual(sorted(got), ["create", "push"])
        self.assertEqual(w.ask("bob", "GET", "repos/bob/tool/issues/1")["state"], "open")
        self.assertEqual(w.query("SELECT count(*) FROM runs"), [(0,)])
        kinds = {kind for (kind,) in w.query("SELECT kind FROM events WHERE repository_id = ?", self.wiki(w, r))}
        self.assertTrue(kinds and all(k.startswith("wiki.") for k in kinds), kinds)

    def test_packing_backup_and_checks(self):
        w = self.world()
        r = w.create("tool")["id"]
        here = self.pages(w)
        url = w.url("bob/tool.wiki.git", "bob", "http")
        w.git("bob", "push", "-q", url, "main", cwd=here)
        for i in range(12):
            self.write(w, here, {f"Page-{i}.md": f"# {i}\n"})
            w.git("bob", "push", "-q", url, "main", cwd=here)
        wiki = self.wiki(w, r)
        self.tool(w, "maintenance", "run", "--full", "--data", w.data)
        refs = w.check(wiki)
        packs = [*(w.directory(wiki) / "objects/pack").glob("*.pack")]
        self.assertEqual(len(packs), 1, packs)
        there = w.top / "backups"
        there.mkdir()
        made = json.loads(self.tool(w, "backup", there, "--data", w.data, "--config", w.config, "--json"))["path"]
        self.tool(w, "backup", "verify", made)
        self.assertEqual(w.server.stop(), 0)
        self.tool(w, "doctor", "--data", w.data, "--full")
        w.data = w.top / "restored"
        self.tool(w, "restore", made, "--data", w.data)
        w.start()
        until(lambda: w.query("SELECT count(*) FROM refs WHERE repository_id = ?", wiki)[0][0] == len(refs))
        self.assertEqual(w.check(wiki), refs)
        w.git("bob", "clone", "-q", w.url("bob/tool.wiki.git", "bob", "http"), "restored-clone")
        self.assertTrue((w.work / "restored-clone/Page-11.md").exists())

    def test_large_files(self):
        w = self.world(kind=LargeWorld)
        r = w.create("tool")["id"]
        data = os.urandom(200_000)
        for way in WAYS:
            here = self.pages(w, way)
            w.track(here, "*.bin")
            w.lfs_commit(here, {"a.bin": data})
            w.git("bob", "push", "-q", w.url("bob/tool.wiki.git", "bob", way), f"main:refs/heads/{'main' if way == 'http' else way}", cwd=here)
            w.git("bob", "clone", "-q", w.url("bob/tool.wiki.git", "bob", way), f"clone-{way}")
            self.assertEqual((w.work / f"clone-{way}/a.bin").read_bytes(), data)
        self.assertEqual({x for (x,) in w.query("SELECT repository_id FROM lfs_files")}, {self.wiki(w, r)})


if __name__ == "__main__":
    if not SSHD:
        sys.exit("These tests need sshd: install openssh-server.")
    accounts.main(__name__)
