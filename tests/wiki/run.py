#!/usr/bin/env python3
"""Wikis: their Git repository over HTTP and SSH, their pages, and what happens to them with their repository.

    tests/wiki/run.py [binary] [name...]    the tests whose name contains one of the names

Python's standard library, git and OpenSSH only.
"""

import base64
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from git.world import SSHD, WAYS, World  # noqa: E402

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

    def write(self, w, here, files, text="by git"):
        for path, data in files.items():
            (here / path).parent.mkdir(parents=True, exist_ok=True)
            (here / path).write_text(data)
        w.git(None, "add", "-A", cwd=here)
        w.git(None, "commit", "-qm", text, cwd=here)
        return w.git(None, "rev-parse", "HEAD", cwd=here).stdout.strip()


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

    def test_page_and_git(self):
        w = self.world(people=("ada", "bob", "carol"), ssh=False)
        w.create("tool")
        page = self.new(w, "Home", "first")
        self.save(w, "Home", "second", sha=page["sha"])
        self.save(w, "Home", "third", sha=page["sha"], want=409)
        url = w.url("bob/tool.wiki.git", "bob", "http")
        w.git("bob", "clone", "-q", url, "clone")
        here = w.work / "clone"
        self.assertEqual((here / "Home.md").read_text(), "second")
        self.write(w, here, {"Home.md": "from Git"})
        w.git("bob", "push", "-q", cwd=here)
        self.assertEqual(text_of(w.ask("bob", "GET", f"{PAGES}/page/Home")), "from Git")
        w.ask("carol", "GET", f"{PAGES}/page/Home", want=404)

    def test_deploy_key_only_opens_code(self):
        w = self.world(people=("ada", "bob"))
        w.create("tool")
        self.new(w, "Home")
        w.add_key("deploy", known=False)
        key = Path(f"{w.key('deploy')}.pub").read_text()
        w.ask("bob", "POST", f"{ONE}/keys", {"title": "deploy", "key": key, "read_only": False}, 201)
        w.git("deploy", "ls-remote", w.url("bob/tool.git", None, "ssh"))
        w.git("deploy", "ls-remote", w.url("bob/tool.wiki.git", None, "ssh"), ok=False)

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
