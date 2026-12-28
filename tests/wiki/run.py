#!/usr/bin/env python3
"""Wikis: their Git repository over HTTP and SSH, their pages, and what happens to them with their repository.

    tests/wiki/run.py [binary] [name...]    the tests whose name contains one of the names

Python's standard library, git and OpenSSH only.
"""

import base64
import http.server
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from ages import trust_the_clock  # noqa: E402
from git.world import FORMATS, SSHD, WAYS, World  # noqa: E402
from hooks.run import Receiver  # noqa: E402
from lfs.world import World as LargeWorld, until  # noqa: E402

ONE = "repos/bob/tool"
PAGES = f"{ONE}/wiki"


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
        db = sqlite3.connect(w.data / "blood-source.db")
        with db:
            db.execute(text, values)
        db.close()


def packed(text):
    return base64.b64encode(text if isinstance(text, bytes) else text.encode()).decode()


def text_of(page):
    return base64.b64decode(page["content_base64"]).decode()


class Pages(Case):
    """Pages through the API of Forgejo and Gitea."""

    def new(self, w, title, text="text", who="bob", want=201, **more):
        return w.ask(who, "POST", f"{PAGES}/new", {"title": title, "content_base64": packed(text), **more}, want)

    def save(self, w, name, text=None, who="bob", want=200, **more):
        return w.ask(who, "PATCH", f"{PAGES}/page/{name}", {**({} if text is None else {"content_base64": packed(text)}), **more}, want)

    def test_a_page_and_its_life(self):
        for format in FORMATS:
            with self.subTest(format=format):
                w = self.world()
                r = w.create("tool", object_format_name=format)["id"]
                w.ask("bob", "GET", f"{PAGES}/pages", want=404)
                self.assertIsNone(self.wiki(w, r))
                made = self.new(w, "First steps", "# Hello\n", message="Begin")
                self.assertEqual((made["title"], made["sub_url"], made["commit_count"], made["last_commit"]["message"].strip(), text_of(made)), ("First steps", "First-steps", 1, "Begin", "# Hello\n"))
                wiki = self.wiki(w, r)
                self.assertEqual(w.format(wiki), format)
                self.new(w, "_Sidebar", "side")
                self.new(w, "_Footer", "foot")
                changed = self.save(w, "First-steps", "# Changed\n", sha=made["sha"])
                self.assertEqual((changed["commit_count"], base64.b64decode(changed["sidebar"]), base64.b64decode(changed["footer"])), (2, b"side", b"foot"))
                # Another name: the history of both is there, and only the new one is a page.
                renamed = self.save(w, "First-steps", title="Zweite Seite: ä/b?")
                self.assertEqual((text_of(renamed), renamed["title"]), ("# Changed\n", "Zweite Seite: ä/b?"))
                w.ask("bob", "GET", f"{PAGES}/page/First-steps", want=404)
                self.assertEqual(w.ask("bob", "GET", f"{PAGES}/page/{renamed['sub_url']}")["sha"], renamed["sha"])
                self.assertEqual(sorted(p["title"] for p in w.ask("bob", "GET", f"{PAGES}/pages")), sorted(["_Sidebar", "_Footer", "Zweite Seite: ä/b?"]))
                w.ask("bob", "DELETE", f"{PAGES}/page/{renamed['sub_url']}", want=204)
                w.ask("bob", "DELETE", f"{PAGES}/page/{renamed['sub_url']}", want=404)
                # Git has the same, with everything that was.
                w.git("bob", "clone", "-q", w.url("bob/tool.wiki.git", "bob", "http"), "clone")
                self.assertEqual(sorted(p.name for p in (w.work / "clone").iterdir()), [".git", "_Footer.md", "_Sidebar.md"])
                self.assertEqual(w.git(None, "show", "HEAD~4:First-steps.md", cwd=w.work / "clone").stdout, "# Hello\n")
                w.check(wiki)
                self.assertEqual(w.server.problems(), [])

    def test_names_of_files_that_others_made(self):
        w = self.world()
        w.create("tool")
        here = self.pages(w, files={"Home.md": "h", "With Blank.md": "blank", "With-Dash.md": "dash", "a%2Fb.md": "slash", "notes.txt": "no page", "dir/Deep.md": "no page either"})
        w.git("bob", "push", "-q", w.url("bob/tool.wiki", "bob", "http"), "main", cwd=here)
        listed = {p["title"]: p["sub_url"] for p in w.ask("bob", "GET", f"{PAGES}/pages")}
        self.assertEqual(set(listed), {"Home", "With Blank", "With Dash", "a/b"})
        for title, text in (("With Blank", "blank"), ("With Dash", "dash"), ("a/b", "slash")):
            self.assertEqual(text_of(w.ask("bob", "GET", f"{PAGES}/page/{listed[title]}")), text)
        # The file keeps its name when its text changes.
        self.save(w, listed["With Blank"], "new")
        w.git("bob", "pull", "-q", w.url("bob/tool.wiki", "bob", "http"), "main", cwd=here)
        self.assertEqual((here / "With Blank.md").read_text(), "new")

    def test_what_is_refused(self):
        w = self.world(people=("ada", "bob", "carol"))
        w.create("tool", private=False)
        self.new(w, "Home")
        self.new(w, "Other")
        for title in ("", "Home", "_pages", "_new", "raw"):
            w.ask("bob", "POST", f"{PAGES}/new", {"title": title, "content_base64": ""}, 400)
        self.new(w, "x" * 300, want=422)
        self.new(w, "Big", "x" * (1 << 20) + "x", want=422)
        w.ask("bob", "POST", f"{PAGES}/new", {"title": "Bad", "content_base64": "!"}, 400)
        # A page never takes the place of another one.
        self.assertEqual(self.save(w, "Home", title="Other", want=400)["code"], "page-exists")
        self.assertEqual(self.save(w, "None", "x", want=404)["code"], "no-such-page")
        self.new(w, "Mine", who="carol", want=403)
        self.save(w, "Home", "x", who="carol", want=403)
        w.ask("carol", "DELETE", f"{PAGES}/page/Home", want=403)
        w.ask("bob", "PATCH", ONE, {"globally_editable_wiki": True}, 200)
        self.new(w, "Hers", who="carol")
        self.assertEqual(w.raw("DELETE", f"/api/blood-source/v1/{PAGES}", Authorization="token " + w.tokens["carol"])[0], 403)
        w.ask("bob", "PATCH", ONE, {"archived": True}, 200)
        self.new(w, "Late", want=423)
        self.assertEqual(text_of(w.ask("carol", "GET", f"{PAGES}/page/Home")), "text")
        w.ask("bob", "PATCH", ONE, {"archived": False}, 200)
        # Off, or somewhere else: there is nothing, and nothing is lost.
        for off, on in (({"has_wiki": False}, {"has_wiki": True}), ({"external_wiki": {"external_wiki_url": "https://wiki.example/"}}, {"has_wiki": True})):
            w.ask("bob", "PATCH", ONE, off, 200)
            w.ask("bob", "GET", f"{PAGES}/page/Home", want=404)
            self.new(w, "Off", want=404)
            w.git("bob", "ls-remote", w.url("bob/tool.wiki", "bob", "http"), ok=False)
            w.ask("bob", "PATCH", ONE, on, 200)
            self.assertEqual(text_of(w.ask("bob", "GET", f"{PAGES}/page/Home")), "text")
        for bad in ("javascript:alert(1)", "ftp://wiki.example", "https://a@wiki.example/"):
            w.ask("bob", "PATCH", ONE, {"external_wiki": {"external_wiki_url": bad}}, 422)

    def test_two_people_and_one_page(self):
        w = self.world(people=("ada", "bob", "carol"))
        r = w.create("tool", private=False)["id"]
        w.ask("bob", "PUT", f"{ONE}/collaborators/carol", {"permission": "write"}, 204)
        read = self.new(w, "Home", "one")["sha"]
        first = self.save(w, "Home", "two", sha=read)
        said = self.save(w, "Home", "three", who="carol", sha=read, want=409)
        self.assertEqual(said["code"], "outdated")
        w.ask("carol", "DELETE", f"{PAGES}/page/Home?sha={read}", want=409)
        self.save(w, "Home", who="carol", title="House", sha=read, want=409)
        self.assertEqual(text_of(w.ask("carol", "GET", f"{PAGES}/page/Home")), "two")
        self.save(w, "Home", "three", who="carol", sha=first["sha"])
        # All at once, on the same version: one is told yes, and the others know that they were late.
        read = w.ask("bob", "GET", f"{PAGES}/page/Home")["sha"]
        got = self.together([lambda i=i: w.raw("PATCH", f"/api/v1/{PAGES}/page/Home", json.dumps({"content_base64": packed(f"at once {i}"), "sha": read}),
                                               Authorization="token " + w.tokens["bob" if i % 2 else "carol"], Content_Type="application/json")[0] for i in range(8)])
        self.assertEqual(sorted(got), [200] + [409] * 7)
        self.assertEqual(text_of(w.ask("bob", "GET", f"{PAGES}/page/Home")), f"at once {got.index(200)}")
        w.check(self.wiki(w, r))

    def together(self, jobs):
        out, gate = [None] * len(jobs), threading.Barrier(len(jobs))

        def run(i):
            gate.wait()
            out[i] = jobs[i]()
        threads = [threading.Thread(target=run, args=(i,)) for i in range(len(jobs))]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        return out

    def test_the_first_pages_at_once(self):
        """Also those of a repository that has no wiki yet. Other pages do not get in each other's way."""
        w = self.world()
        r = w.create("tool")["id"]
        ask = lambda title: w.raw("POST", f"/api/v1/{PAGES}/new", json.dumps({"title": title, "content_base64": packed(title)}),  # noqa: E731
                                  Authorization="token " + w.tokens["bob"], Content_Type="application/json")[0]
        got = self.together([lambda i=i: ask(f"Page {i}") for i in range(3)])
        self.assertEqual(got, [201] * 3)
        self.assertEqual(w.query("SELECT count(*) FROM repositories WHERE wiki_of = ?", r), [(1,)])
        got = self.together([lambda: ask("Same") for _ in range(4)])
        self.assertEqual((got.count(201), set(got) - {201}), (1, {400}))
        self.assertEqual(len(w.ask("bob", "GET", f"{PAGES}/pages")), 4)
        w.check(self.wiki(w, r))

    def test_a_push_at_the_same_moment(self):
        """Somebody saves a page while somebody else pushes. Nobody undoes anything, and whoever is late is told."""
        w = self.world()
        r = w.create("tool")["id"]
        self.new(w, "Home", "0")
        url = w.url("bob/tool.wiki", "bob", "http")
        w.git("bob", "clone", "-q", url, "site")
        here, saved, pushed, told = w.work / "site", [], [], {"late push": 0, "late page": 0}
        for i in range(12):
            w.git("bob", "pull", "-q", "--rebase", cwd=here)
            read = w.ask("bob", "GET", f"{PAGES}/page/Home")["sha"]
            # Half of the time it is the same page.
            self.write(w, here, {"Home.md" if i % 2 else f"Git-{i}.md": f"git {i}"}, f"git {i}")

            def save():
                time.sleep(i % 4 * 0.01)  # So that each of them is first at some time.
                return w.raw("PATCH", f"/api/v1/{PAGES}/page/Home", json.dumps({"content_base64": packed(f"web {i}"), "sha": read, "message": f"web {i}"}),
                             Authorization="token " + w.tokens["bob"], Content_Type="application/json")[0]
            status, push = self.together([save, lambda: w.git("bob", "push", "-q", cwd=here, ok=None)])
            self.assertIn(status, (200, 409))
            self.assertTrue(status == 200 or push.returncode == 0, "both were refused")
            (saved.append(f"web {i}") if status == 200 else None)
            told["late page"] += status == 409
            if push.returncode == 0:
                pushed.append(f"git {i}")
            else:
                told["late push"] += 1
                w.git("bob", "fetch", "-q", cwd=here)
                w.git(None, "reset", "-q", "--hard", "origin/main", cwd=here)
        w.git("bob", "pull", "-q", "--rebase", cwd=here)
        log = w.git(None, "log", "--format=%s", cwd=here).stdout.split("\n")
        self.assertEqual(sorted(x for x in log if x[:4] in ("web ", "git ")), sorted(saved + pushed))
        w.check(self.wiki(w, r))
        print(f"        {len(saved)} pages saved, {len(pushed)} pushes, {told}", flush=True)

    def test_who_may_and_who_learns_nothing(self):
        w = self.world(people=("ada", "bob", "carol", "eve"))
        w.create("tool")
        w.create("bare")
        self.new(w, "Home", "secret words")
        w.ask("bob", "PUT", f"{ONE}/collaborators/carol", {"permission": "read"}, 204)
        shown = [("GET", "/api/v1/repos/bob/{}/wiki/pages"), ("GET", "/api/v1/repos/bob/{}/wiki/page/Home"), ("GET", "/api/v1/repos/bob/{}/wiki/revisions/Home"),
                 ("GET", "/bob/{}/wiki/raw/Home.md"), ("GET", "/bob/{}/wiki"), ("GET", "/bob/{}/wiki/Home"), ("GET", "/bob/{}/wiki/_pages"), ("GET", "/bob/{}.wiki"),
                 ("POST", "/api/v1/repos/bob/{}/wiki/new"), ("PATCH", "/api/v1/repos/bob/{}/wiki/page/Home"), ("DELETE", "/api/v1/repos/bob/{}/wiki/page/Home"),
                 ("DELETE", "/api/blood-source/v1/repos/bob/{}/wiki"), ("GET", "/api/blood-source/v1/repos/bob/{}/deleted-wikis")]
        for who in ("eve", None):
            for method, path in shown:
                with self.subTest(who=who, method=method, path=path):
                    answers = set()
                    for name in ("tool", "bare", "none"):
                        head = {"Authorization": "token " + w.tokens[who]} if who else {}
                        status, body, _ = w.raw(method, path.format(name), None if method in ("GET", "DELETE") else json.dumps({"title": "x"}), Content_Type="application/json", **head)
                        self.assertNotIn("secret words", str(body))
                        answers.add((status, re.sub(rf"\b{name}\b", "NAME", body if isinstance(body, str) else body.decode())))
                    self.assertEqual(len(answers), 1, answers)
        self.assertEqual(text_of(w.ask("carol", "GET", f"{PAGES}/page/Home")), "secret words")
        w.ask("carol", "DELETE", f"{PAGES}/page/Home", want=403)

    def test_a_team_can_have_the_wiki_alone(self):
        w = self.world(people=("ada", "bob", "carol", "eve"))
        w.ask("bob", "POST", "orgs", {"username": "acme"}, 201)
        w.ask("bob", "POST", "orgs/acme/repos", {"name": "tool", "private": True}, 201)
        for who, part in (("carol", "wiki"), ("eve", "code")):
            team = w.ask("bob", "POST", "orgs/acme/teams", {"name": who, "units_map": {f"repo.{part}": "write"}}, 201)
            self.assertEqual(team["units_map"][f"repo.{part}"], "write")
            w.ask("bob", "PUT", f"teams/{team['id']}/members/{who}", None, 204)
            w.ask("bob", "PUT", f"teams/{team['id']}/repos/acme/tool", None, 204)
        w.ask("carol", "POST", "repos/acme/tool/wiki/new", {"title": "Home", "content_base64": packed("Words")}, 201)
        for who, sees in (("carol", True), ("eve", False)):
            [repo] = w.ask(who, "GET", "repos/search?q=tool")["data"]
            self.assertEqual((repo["has_wiki"], repo["has_wiki_contents"], repo["has_code"]), (sees, sees, not sees))
            w.ask(who, "GET", "repos/acme/tool/wiki/pages", want=200 if sees else 404)
            status, _, _ = w.raw("GET", "/api/blood-source/v1/page/acme/tool/wiki", Authorization="token " + w.tokens[who])
            self.assertEqual(status, 200 if sees else 404)
            for way in WAYS:
                w.git(who, "ls-remote", w.url("acme/tool.wiki.git", who, way), ok=sees)
                w.git(who, "ls-remote", w.url("acme/tool.git", who, way), ok=not sees)

    def test_webhooks(self):
        """`wiki` for each page that is saved, renamed or deleted here, with what the servers say. Not for a push."""
        w, got = self.world(config='[webhooks]\nallowed_hosts = "127.0.0.1"\n'), Receiver()
        self.addCleanup(got.close)
        w.create("tool")
        for where, events, path in ((f"{ONE}/hooks", ["wiki"], "/ok/tool"), ("user/hooks", ["wiki", "repository"], "/ok/bob"), (f"{ONE}/hooks", ["push", "create"], "/ok/not")):
            w.ask("bob", "POST", where, {"type": "forgejo", "active": True, "events": events, "config": {"url": got.url(path), "content_type": "json"}}, 201)
        self.new(w, "First steps", message="Begin")
        w.git("bob", "clone", "-q", w.url("bob/tool.wiki", "bob", "http"), "site")
        self.write(w, w.work / "site", {"Pushed.md": "x"})
        w.git("bob", "push", "-q", cwd=w.work / "site")
        self.save(w, "First-steps", "changed")
        self.save(w, "First-steps", "changed")  # Nothing changes, so nobody hears of it.
        self.save(w, "First-steps", title="Last steps")
        w.ask("bob", "DELETE", f"{PAGES}/page/Last-steps", want=204)
        sent = [g.json for g in got.wait(4, "/ok/tool")]
        self.assertEqual([(s["action"], s["page"], s["comment"].strip()) for s in sent],
                         [("created", "First-steps", "Begin"), ("edited", "First-steps", 'Update "First steps"'), ("edited", "Last-steps", 'Update "Last steps"'), ("deleted", "Last-steps", "")])
        for s in sent:
            self.assertEqual((set(s), s["repository"]["full_name"], s["sender"]["login"]), ({"action", "page", "comment", "repository", "sender"}, "bob/tool", "bob"))
        self.assertEqual([g.json for g in got.wait(4, "/ok/bob")], sent)
        self.assertEqual({(g.event, g.type) for g in got.at("/ok/tool")}, {("wiki", "wiki")})
        self.assertEqual(got.at("/ok/not"), [])

    def test_deleting_the_wiki_and_back(self):
        w = self.world()
        r, own = w.create("tool")["id"], "/api/blood-source/v1/repos/bob/tool"

        def ours(method, path, want):
            status, text, _ = w.raw(method, own + path, "{}" if method == "POST" else None, Authorization="token " + w.tokens["bob"], Content_Type="application/json")
            self.assertEqual(status, want, text)
            return json.loads(text) if text else None
        ours("DELETE", "/wiki", 404)
        self.new(w, "Home", "old")
        first = self.wiki(w, r)
        ours("DELETE", "/wiki", 204)
        w.ask("bob", "GET", f"{PAGES}/page/Home", want=404)
        self.assertEqual([d["id"] for d in ours("GET", "/deleted-wikis", 200)], [first])
        self.new(w, "Home", "new")
        ours("POST", f"/deleted-wikis/{first}/undelete", 204)
        self.assertEqual(text_of(w.ask("bob", "GET", f"{PAGES}/page/Home")), "old")
        [other] = ours("GET", "/deleted-wikis", 200)
        ours("POST", f"/deleted-wikis/{other['id']}/undelete", 204)
        self.assertEqual(text_of(w.ask("bob", "GET", f"{PAGES}/page/Home")), "new")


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

    def test_a_deploy_key_opens_the_code_and_no_wiki(self):
        """However much it may do with the code, and whatever everybody else may do with the wiki."""
        w = self.world(people=("ada", "bob"))
        here = self.pages(w)
        for name, private in (("tool", True), ("shown", False), ("bare", True), ("off", True), ("other", True)):
            w.create(name, private=private)
            if name != "bare":
                w.git("bob", "push", "-q", w.url(f"bob/{name}.wiki", "bob", "http"), "main", cwd=here)
        w.ask("bob", "PATCH", "repos/bob/shown", {"globally_editable_wiki": True})
        w.ask("bob", "PATCH", "repos/bob/off", {"has_wiki": False})
        before = {name: w.refs(self.wiki(w, w.ask("bob", "GET", f"repos/bob/{name}")["id"])) for name in ("tool", "shown", "other")}
        for name in ("tool", "shown", "bare", "off"):
            for read_only in (True, False):
                key = f"{name}-{'reads' if read_only else 'writes'}"
                w.add_key(key, known=False)
                public = Path(f"{w.key(key)}.pub").read_text()
                w.ask("bob", "POST", f"repos/bob/{name}/keys", {"title": key, "key": public, "read_only": read_only}, 201)
                # It does open the code.
                w.git(key, "ls-remote", w.url(f"bob/{name}", None, "ssh"))
                said = {}
                for of in ("tool", "shown", "bare", "off", "other", "nothing"):
                    ways = [("ls-remote",), ("push",)] + ([("clone", "-q"), ("archive", "main", "--remote")] if of == name else [])
                    for words in ways:
                        for end in (".wiki", ".wiki.git") if of == name else (".wiki.git",):
                            url = w.url(f"bob/{of}{end}", None, "ssh")
                            call = [*words, url] if words[0] != "push" else ["push", url, "main:x"]
                            r = w.git(key, *call, cwd=here, ok=None)
                            self.assertNotEqual(r.returncode, 0, (key, of, words))
                            text = " ".join(line.removeprefix("remote:").strip() for line in r.stderr.splitlines()).replace(of, "NAME")
                            said.setdefault(of, set()).add(text.split("fatal:")[0].split("Cloning into")[0].strip())
                # Its own repository says why, and all others are as if there were none, also public ones.
                for of, texts in said.items():
                    if of != name or name == "off":
                        self.assertEqual(texts, said["nothing"], (key, of))
                    else:
                        self.assertFalse(texts & said["nothing"], (key, of, texts))
        for name, refs in before.items():
            self.assertEqual(w.refs(self.wiki(w, w.ask("bob", "GET", f"repos/bob/{name}")["id"])), refs)
        bare = w.ask("bob", "GET", "repos/bob/bare")["id"]
        self.assertIsNone(self.wiki(w, bare))
        w.server.stop()
        self.assertEqual(w.server.problems(), [])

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
        trust_the_clock(w.data)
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
    if sys.argv[2:]:
        accounts.main(__name__)
    try:
        accounts.main(__name__)
    except SystemExit as end:
        if end.code:
            raise
    others = [subprocess.Popen([sys.executable, Path(__file__).with_name(name), accounts.BINARY]) for name in ("kills.py", "full_disk.py")]
    if any([other.wait() for other in others]):
        sys.exit("A kill or a full disk did harm, see above.")
