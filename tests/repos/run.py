#!/usr/bin/env python3
"""The API for repositories from outside: every answer compared with the published description of
Forgejo's API, real Git beside it, and Forgejo's `fj`.

    tests/repos/run.py [binary] [name...]    the tests whose name contains one of the names

shapes.json has the fields that the description names, and nothing else of it. It is there so that
the test needs no network. Python's standard library and git only.
"""

import base64
import hashlib
import http.client
import io
import json
import os
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import tarfile
import threading
import time
import unittest
import urllib.parse
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402

SHAPES = json.loads((Path(__file__).parent / "shapes.json").read_text())["shapes"]
GIT = {"PATH": os.environ["PATH"], "HOME": "/nonexistent", "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1",
       "GIT_AUTHOR_NAME": "Zoë", "GIT_AUTHOR_EMAIL": "zoe@example.org", "GIT_COMMITTER_NAME": "Zoë", "GIT_COMMITTER_EMAIL": "zoe@example.org",
       "GIT_AUTHOR_DATE": "1700000000 +0130", "GIT_COMMITTER_DATE": "1700000000 +0130"}
# Forgejo sends it too, although its description does not say so.
# `id` is what the address for the order of rules takes. Of an attachment we say more than others.
NOT_DESCRIBED = {"User.username", "BranchProtection.id", "BranchProtection.ignore_pusher_approvals",
                 *(f"Attachment.{k}" for k in ("uploader", "format", "width", "height"))}


def b64(data):
    return base64.b64encode(data if isinstance(data, bytes) else data.encode()).decode()


def git(where, *words, stdin=b"", **more):
    r = subprocess.run(["git", "-C", str(where), *words], env={**GIT, **more}, input=stdin, capture_output=True, timeout=30)
    if r.returncode:
        raise AssertionError(f"git {words}: {r.stderr.decode()}")
    return r.stdout.decode(errors="replace").strip()


def differences(value, shape, where=""):
    """Where `value` is not what the description says. Null is allowed: Forgejo sends it too."""
    if value is None or shape == "any":
        return []
    if isinstance(shape, list):
        if not isinstance(value, list):
            return [f"{where} is no list"]
        return [d for i, one in enumerate(value) for d in differences(one, shape[0], f"{where}[{i}]")]
    if shape in SHAPES:
        if not isinstance(value, dict):
            return [f"{where} is no object"]
        fields = SHAPES[shape]
        out = [f"{where}.{k} is missing" for k in fields if k not in value]
        out += [f"{where}.{k} is not in the description" for k in value if k not in fields and f"{shape}.{k}" not in NOT_DESCRIBED]
        return out + [d for k, v in value.items() if k in fields for d in differences(v, fields[k], f"{where}.{k}")]
    kinds = {"string": str, "boolean": bool, "integer": int}
    if shape not in kinds:
        return [f"{where} is a {shape}, which nobody checks"]
    fits = isinstance(value, kinds[shape]) and not (shape == "integer" and isinstance(value, bool))
    return [] if fits else [f"{where} is {type(value).__name__}, not {shape}"]


class Case(accounts.Case):
    FORMAT = "sha1"

    def setUp(self):
        super().setUp()
        self.tokens = {}
        for name in ["ada", "bob", "carol", "dave", "erin"]:
            admin = ["--admin"] if name == "ada" else []
            self.admin("person", "create", name, *admin, "--email", f"{name}@example.com")
            self.tokens[name] = self.admin("token", "create", name, "--name", "t", "--scopes", "all").strip()
        self.server = self.serve()

    def raw(self, who, method, path, body=None, **headers):
        """Status, bytes and headers."""
        if who:
            headers["Authorization"] = "token " + self.tokens.get(who, who)
        link = http.client.HTTPConnection(self.server.address, timeout=30)
        try:
            data = None if body is None else body if isinstance(body, bytes) else json.dumps(body)
            link.request(method, path, body=data, headers={k.replace("_", "-"): v for k, v in headers.items()})
            answer = link.getresponse()
            return answer.status, answer.read(), answer.headers
        finally:
            link.close()

    def ask(self, who, method, path, body=None, want=200, shape=None):
        """The JSON of an answer under /api/v1, which has to have the status `want` and the shape."""
        status, text, self.headers = self.raw(who, method, "/api/v1/" + path, body)
        self.assertEqual(status, want, f"{method} {path}: {text[:500]}")
        value = json.loads(text) if text else None
        if status >= 400:
            self.assertEqual(sorted(value), ["code", "message", "url", "values"], path)
        if shape:
            self.assertIsNotNone(value)
            self.assertEqual(differences(value, shape), [], path)
        return value

    def create(self, name="tool", who="bob", **more):
        made = self.ask(who, "POST", "user/repos", {"name": name, "private": False, "object_format_name": self.FORMAT, **more}, 201, "Repository")
        self.assertEqual(made["object_format_name"], more.get("object_format_name", self.FORMAT))
        return made

    def blob(self, content):
        """The id that Git gives a file with this content."""
        return hashlib.new(self.FORMAT, b"blob %d\0" % len(content) + content).hexdigest()

    def no_id(self, digit="0"):
        """An id of the right length that nothing has."""
        return digit * len(self.blob(b""))

    def write(self, path, text, who="bob", repo="bob/tool", want=201, **more):
        return self.ask(who, "POST", f"repos/{repo}/contents/{path}", {"content": b64(text), **more}, want, "FileResponse" if want == 201 else None)

    def directory(self):
        """Where the files of the only repository are."""
        found = [p.parent for p in self.data.glob("repositories/**/objects")]
        self.assertEqual(len(found), 1)
        return found[0]

    def bring(self, source):
        """Puts everything of another repository into the only one here, as somebody with access to the
        disk could. The next change through the API compares the record with Git."""
        where = self.directory()
        git(where, "fetch", "-q", str(source), "+refs/*:refs/*")
        self.ask("bob", "POST", "repos/bob/tool/branches", {"new_branch_name": "for-a-moment"}, 201)
        self.ask("bob", "DELETE", "repos/bob/tool/branches/for-a-moment", want=204)
        self.assertFalse(self.ask("bob", "GET", "repos/bob/tool")["empty"])
        return where


class Repositories(Case):
    def test_create_change_and_delete(self):
        made = self.ask("bob", "POST", "user/repos", {"name": "tool"}, 201, "Repository")
        # Who does not say that it should be public gets a private one.
        self.assertEqual((made["private"], made["empty"], made["default_branch"], made["full_name"]), (True, True, "main", "bob/tool"))
        self.assertEqual(made["permissions"], {"admin": True, "push": True, "pull": True})
        site = f"http://{self.server.address}"
        self.assertEqual((made["html_url"], made["clone_url"]), (f"{site}/bob/tool", f"{site}/bob/tool.git"))
        self.assertEqual(made["ssh_url"], "git@127.0.0.1:bob/tool.git")
        for body, want in [({"name": "TOOL"}, 409), ({"name": "a/b"}, 422), ({}, 422), ({"name": "x", "license": "MIT"}, 422),
                           ({"name": "x", "object_format_name": "sha512"}, 422),
                           ({"name": "x", "gitignores": "Go"}, 422)]:
            self.ask("bob", "POST", "user/repos", body, want)

        one = "repos/bob/tool"
        changed = self.ask("bob", "PATCH", one, {"description": "Does it", "website": "https://t.example", "private": False}, 200, "Repository")
        self.assertEqual((changed["description"], changed["private"], changed["id"]), ("Does it", False, made["id"]))
        # Before the first push, any branch can become the default.
        for body, want in [({"default_branch": "none"}, 200), ({"has_packages": True}, 422), ({"has_wiki": True}, 200), ({"mirror_interval": "8h"}, 422), ({"has_wiki": False}, 200)]:
            self.ask("bob", "PATCH", one, body, want)
        # Everything or nothing.
        self.create("other")
        self.ask("bob", "PATCH", one, {"description": "no", "name": "other"}, 409)
        self.assertEqual(self.ask("bob", "GET", one)["description"], "Does it")

        archived = self.ask("bob", "PATCH", one, {"archived": True})
        self.assertTrue(archived["archived"])
        self.assertNotIn("1970", archived["archived_at"])
        self.ask("bob", "PATCH", one, {"description": "x"}, 423)
        self.write("a", "b", want=423)
        self.assertFalse(self.ask("bob", "PATCH", one, {"archived": False, "description": "again"})["archived"])

        self.assertEqual(self.ask("carol", "GET", f"repositories/{made['id']}", shape="Repository")["name"], "tool")
        self.ask("carol", "DELETE", one, want=403)
        self.ask("bob", "DELETE", one, want=204)
        self.ask("bob", "GET", one, want=404)
        ours = "/api/blood-source/v1/deleted-repositories"
        self.assertEqual(json.loads(self.raw("carol", "GET", ours)[1]), [])
        gone = json.loads(self.raw("bob", "GET", ours)[1])
        self.assertEqual([(g["id"], g["name"]) for g in gone], [(made["id"], "tool")])
        self.assertEqual(self.raw("carol", "POST", f"{ours}/{made['id']}/undelete", {})[0], 404)
        self.create("tool")
        self.assertEqual(self.raw("bob", "POST", f"{ours}/{made['id']}/undelete", {})[0], 409)
        self.assertEqual(self.raw("bob", "POST", f"{ours}/{made['id']}/undelete", {"name": "back"})[0], 200)
        self.assertEqual(self.ask("bob", "GET", "repos/bob/back")["id"], made["id"])

    def test_the_first_commit(self):
        made = self.create(auto_init=True, description="Does it", default_branch="trunk")
        self.assertEqual((made["empty"], made["default_branch"]), (False, "trunk"))
        readme = self.ask(None, "GET", "repos/bob/tool/contents/README.md", shape="ContentsResponse")
        self.assertEqual(base64.b64decode(readme["content"]), b"# tool\n\nDoes it\n")
        author = self.ask(None, "GET", "repos/bob/tool/commits", shape=["Commit"])[0]
        self.assertEqual((author["commit"]["author"]["email"], author["author"]["login"]), ("bob@example.com", "bob"))

    def test_a_first_commit_that_fails(self):
        """Nothing is left in the way of another try."""
        database = sqlite3.connect(self.data / "blood-source.db", timeout=30)
        try:
            database.execute("CREATE TRIGGER no_pushes BEFORE INSERT ON pushes BEGIN SELECT RAISE(ABORT, 'broken for a test'); END")
            database.commit()
            self.ask("bob", "POST", "user/repos", {"name": "tool", "auto_init": True}, 500)
            self.ask("bob", "GET", "repos/bob/tool", want=404)
            database.execute("DROP TRIGGER no_pushes")
            database.commit()
        finally:
            database.close()
        self.assertFalse(self.create(auto_init=True)["empty"])

    def test_lists_and_search(self):
        self.ask("bob", "POST", "orgs", {"username": "acme"}, 201)
        self.ask("bob", "POST", "orgs/acme/repos", {"name": "engine", "private": False, "description": "Steam"}, 201, "Repository")
        self.ask("carol", "POST", "orgs/acme/repos", {"name": "x"}, 403)
        self.create("tool")
        self.create("secret", private=True)
        self.create("hers", who="carol")
        self.ask("ada", "POST", "admin/users/dave/repos", {"name": "given"}, 201, "Repository")
        self.ask("bob", "POST", "admin/users/dave/repos", {"name": "no"}, 403)

        def names(who, path, shape=["Repository"]):  # noqa: B006
            found = self.ask(who, "GET", path, shape=shape)
            return [r["name"] for r in (found["data"] if isinstance(found, dict) else found)]
        # One's own, with those of organisations, and nothing that is only public.
        self.assertEqual(names("bob", "user/repos"), ["engine", "secret", "tool"])
        self.assertEqual(names("bob", "user/repos?order_by=newest&limit=2"), ["secret", "tool"])
        self.assertEqual(self.headers["X-Total-Count"], "3")
        self.assertIn('rel="next"', self.headers["Link"])
        self.ask("bob", "GET", "user/repos?order_by=beauty", want=422)
        self.ask(None, "GET", "user/repos", want=401)
        self.assertEqual(names(None, "users/bob/repos"), ["tool"])
        self.assertEqual(names("bob", "users/bob/repos"), ["secret", "tool"])
        self.assertEqual(names(None, "orgs/acme/repos"), ["engine"])
        self.ask(None, "GET", "users/nobody/repos", want=404)
        find = "SearchResults"
        self.assertEqual(names(None, "repos/search?q=o", find), ["tool"])
        self.assertEqual(names("carol", "repos/search?sort=created&order=desc", find), ["hers", "tool", "engine"])
        self.assertEqual(names(None, "repos/search?q=steam", find), [])
        self.assertEqual(names(None, "repos/search?q=steam&includeDesc=true", find), ["engine"])
        bob = self.ask(None, "GET", "users/bob")["id"]
        self.assertEqual(names("bob", f"repos/search?uid={bob}", find), ["secret", "tool"])
        self.assertEqual(names("bob", f"repos/search?uid={bob}&private=false", find), ["tool"])
        self.assertEqual(names("bob", "repos/search?is_private=true", find), ["secret"])
        self.assertEqual(names("bob", "repos/search?mode=fork", find), [])
        self.ask(None, "GET", "repos/search?sort=beauty", want=422)

    def test_other_names_and_owners(self):
        self.create("tool", private=True, auto_init=True)
        self.ask("bob", "POST", "orgs", {"username": "acme"}, 201)
        moved = self.ask("bob", "POST", "repos/bob/tool/transfer", {"new_owner": "acme"}, 202, "Repository")
        self.assertEqual(moved["full_name"], "acme/tool")
        self.ask("bob", "PATCH", "repos/acme/tool", {"name": "machine"})
        for old in ["bob/tool", "acme/tool"]:
            status, _, headers = self.raw("bob", "GET", f"/api/v1/repos/{old}/contents/a%2Fb?ref=x%20y")
            self.assertEqual((status, headers["Location"]), (307, "/api/v1/repos/acme/machine/contents/a%2Fb?ref=x%20y"))
            status, _, headers = self.raw("bob", "PATCH", f"/api/v1/repos/{old}", {"description": "x"})
            self.assertEqual((status, headers["Location"]), (307, "/api/v1/repos/acme/machine"))
        # The old name must not tell that there is something.
        for who in [None, "carol"]:
            old, never = self.raw(who, "GET", "/api/v1/repos/bob/tool"), self.raw(who, "GET", "/api/v1/repos/bob/never")
            self.assertEqual((old[0], old[1]), (never[0], never[1]))
            self.assertEqual(old[0], 404)
        self.ask("bob", "POST", "repos/acme/machine/transfer", {"new_owner": "nobody"}, 404)
        # Somebody else has to accept it first. tests/repositories has the rest.
        self.ask("bob", "POST", "repos/acme/machine/transfer", {"new_owner": "carol"}, 201)
        self.assertEqual(self.ask("bob", "GET", "repos/acme/machine")["full_name"], "acme/machine")

    def test_who_has_access(self):
        self.create("tool", private=True, auto_init=True)
        one = "repos/bob/tool"
        for name, body in [("dave", {"permission": "read"}), ("erin", None)]:
            self.ask("bob", "PUT", f"{one}/collaborators/{name}", body, 204)
        self.ask("bob", "PUT", f"{one}/collaborators/dave", {"permission": "owner"}, 422)
        self.ask("bob", "PUT", f"{one}/collaborators/nobody", None, 404)
        self.assertEqual([u["login"] for u in self.ask("bob", "GET", f"{one}/collaborators", shape=["User"])], ["dave", "erin"])
        self.ask("dave", "GET", f"{one}/collaborators", want=403)
        self.ask("carol", "GET", f"{one}/collaborators", want=404)
        self.ask("bob", "GET", f"{one}/collaborators/dave", want=204)
        self.ask("bob", "GET", f"{one}/collaborators/carol", want=404)
        for name, word in [("dave", "read"), ("erin", "write"), ("bob", "owner"), ("carol", "none")]:
            path = f"{one}/collaborators/{name}/permission"
            self.assertEqual(self.ask("bob", "GET", path, shape="RepoCollaboratorPermission")["permission"], word)
        self.ask("dave", "GET", f"{one}/collaborators/dave/permission")
        self.ask("dave", "GET", f"{one}/collaborators/erin/permission", want=403)
        self.assertEqual([u["login"] for u in self.ask("erin", "GET", f"{one}/assignees", shape=["User"])], ["bob", "erin"])

        # What each of them may do, and that nobody else learns that there is something.
        self.write("dave", "x", who="dave", want=403)
        self.write("erin", "x", who="erin")
        self.ask("erin", "PATCH", one, {"description": "x"}, 403)
        for path in ["", "/contents", "/branches", "/commits", "/raw/README.md", "/archive/main.zip", "/git/trees/main", "/topics", "/never"]:
            for who in [None, "carol"]:
                hidden = self.raw(who, "GET", f"/api/v1/{one}{path}")
                never = self.raw(who, "GET", f"/api/v1/repos/bob/never{path}")
                self.assertEqual(hidden[:2], never[:2], path)
                self.assertEqual(hidden[0], 404, path)
                left = [{k: v for k, v in h.items() if k not in ("Date", "X-Request-Id")} for h in (hidden[2], never[2])]
                self.assertEqual(left[0], left[1], path)
        self.ask("bob", "DELETE", f"{one}/collaborators/dave", want=204)
        self.ask("dave", "GET", one, want=404)

        # Tokens for one repository, and for reading only.
        self.create("other", private=True)
        self.tokens["narrow"] = self.admin("token", "create", "bob", "--name", "r", "--scopes", "read:repository").strip()
        self.ask("narrow", "GET", one)
        self.write("no", "x", who="narrow", want=403)

    def test_who_runs_the_server_is_not_told(self):
        self.create("tool", private=True, auto_init=True)
        of = lambda who, name: self.ask(who, "GET", f"repos/bob/tool/collaborators/{name}/permission")["permission"]
        self.assertEqual((of("bob", "ada"), of("bob", "carol")), ("none", "none"))
        self.assertEqual(of("ada", "ada"), "owner")
        self.ask("bob", "PUT", "repos/bob/tool/collaborators/dave", {"permission": "write"}, 204)
        self.assertEqual(of("bob", "dave"), "write")
        self.admin("person", "disable", "dave")
        self.assertEqual(of("bob", "dave"), "none")

    def test_a_token_for_some_repositories_only_reads_elsewhere(self):
        mine, other, theirs = self.create("mine", auto_init=True), self.create("other", auto_init=True), self.create("theirs", who="carol", auto_init=True)
        self.tokens["narrow"] = self.admin("token", "create", "bob", "--name", "narrow", "--scopes", "all").strip()
        link = sqlite3.connect(self.data / "blood-source.db", timeout=30)
        with link:
            link.execute("UPDATE tokens SET is_limited = 1 WHERE name = 'narrow'")
            link.execute("INSERT INTO token_repositories (token_id, repository_id) SELECT id, ? FROM tokens WHERE name = 'narrow'", (mine["id"],))
        link.close()
        for one in (other, theirs):
            path = f"repos/{one['full_name']}"
            self.ask("bob", "POST", f"{path}/issues", {"title": "t"}, 201)
            self.ask("narrow", "GET", path)
            self.ask("narrow", "GET", f"{path}/issues/1")
            for method, what, body in [
                ("POST", "/issues", {"title": "x"}), ("POST", "/issues/1/comments", {"body": "x"}), ("PATCH", "/issues/1", {"title": "x"}),
                ("POST", "/issues/1/reactions", {"content": "+1"}), ("POST", "/forks", {"name": "copy"}), ("POST", "/branches", {"new_branch_name": "x"}),
                ("PATCH", "", {"description": "x"}), ("POST", "/pulls", {"title": "x", "base": "main", "head": "x"}),
            ]:
                self.assertEqual(self.ask("narrow", method, path + what, body, 403)["code"], "no-permission", (method, what))
        self.ask("narrow", "POST", "repos/bob/mine/issues", {"title": "x"}, 201)
        self.ask("narrow", "POST", "repos/bob/mine/branches", {"new_branch_name": "x"}, 201)

    def test_the_web_interface_tells_nobody_of_a_private_repository(self):
        """What a page answers to somebody without access is what it answers about a repository that does not
        exist, also after somebody with access has filled the caches. And no list, count or search changes."""
        def answer(who, path):
            status, text, headers = self.raw(who, "GET", path)
            kept = {k: v for k, v in headers.items() if k not in ("Date", "X-Request-Id")}
            return status, text.decode(errors="replace"), kept

        self.create("open")
        self.write("README.md", "# Open", repo="bob/open")
        base = "/api/blood-source/v1"
        everywhere = [f"{base}/page/", f"{base}/page/bob", f"{base}/page/explore", f"{base}/page/explore?q=hidden", f"{base}/find/repositories?q=hidden",
                      f"{base}/accounts/bob/activity", "/api/v1/repos/search?q=hidden", "/api/v1/users/bob/repos", "/api/v1/users/bob/heatmap"]

        def wait_for(count):
            end = time.monotonic() + 30
            while sum(day["contributions"] for day in json.loads(answer("bob", "/api/v1/users/bob/heatmap")[1])) != count:
                self.assertLess(time.monotonic(), end, "the commits are not counted")
                time.sleep(0.1)

        wait_for(1)
        lasting = lambda text: re.sub(r'"\d{4}-\d\d-\d\dT[^"]*"', "TIME", text)
        others = [None, "carol"]
        before = {(who, path): answer(who, path) for who in others for path in everywhere}

        self.create("hidden", private=True)
        commit = self.write("README.md", "# Hidden", repo="bob/hidden")["commit"]["sha"]
        wait_for(2)
        for (who, path), was in before.items():
            now = answer(who, path)
            self.assertEqual((now[0], lasting(now[1])), (was[0], lasting(was[1])), f"{path} for {who}")
            self.assertNotIn("bob/hidden", now[1], path)

        blob = self.blob(b"# Hidden")
        page = f"{base}/page/bob/hidden"
        below = ["", "/src/branch/main", "/src/branch/main/README.md", "/blame/branch/main/README.md", "/licence", "/commits/branch/main", "/commits/branch/main/README.md",
                 "/graph", f"/commit/{commit}", "/compare/main...main", "/branches", "/tags"]
        paths = [page + one + more for one in below for more in ("", "?patient=1")]
        paths += [f"{page}/settings", f"{page}/settings/access"]
        paths += [f"{base}/repos/bob/hidden/{one}" for one in (
            "blame?ref=main&path=README.md", f"commit-count?commit={commit}", f"diff?head={commit}", f"diff-file?head={commit}&path=README.md",
            f"file-lines?blob={blob}&path=README.md&from=1&count=3", "files?ref=main", "last-commits?ref=main", "licences", "refs")]
        paths += ["/bob/hidden/raw/branch/main/README.md", "/bob/hidden/media/branch/main/README.md", "/bob/hidden/archive/main.zip", "/bob/hidden.git/info/refs?service=git-upload-pack"]
        seen = 0
        for path in paths:
            seen += answer("bob", path)[0] == 200
            for who in others:
                hidden, never = answer(who, path), answer(who, path.replace("bob/hidden", "bob/absent"))
                self.assertIn(hidden[0], (401, 404), f"{path} for {who}")
                self.assertEqual((hidden[0], hidden[1].replace("hidden", "absent"), hidden[2]), never, f"{path} for {who}")
        # Otherwise the addresses here are wrong, and this shows nothing.
        self.assertGreater(seen, len(paths) - 9)

    def test_what_gt_asks_for(self):
        """The merge request of a commit, the repositories of a team and all organisations, and to whom they say nothing."""
        self.create("hidden", private=True)
        self.write("a.txt", "1", repo="bob/hidden")
        self.ask("bob", "POST", "repos/bob/hidden/branches", {"new_branch_name": "topic"}, 201)
        head = self.write("b.txt", "2", repo="bob/hidden", branch="topic")["commit"]["sha"]
        self.ask("bob", "POST", "repos/bob/hidden/pulls", {"title": "Secret", "head": "topic", "base": "main"}, 201)
        self.ask("bob", "GET", f"repos/bob/hidden/commits/{head}/pull", want=404)
        self.ask("bob", "POST", "repos/bob/hidden/pulls/1/merge", {"Do": "merge"})
        merged = self.ask("bob", "GET", "repos/bob/hidden/pulls/1")["merge_commit_sha"]
        self.assertEqual(self.ask("bob", "GET", f"repos/bob/hidden/commits/{merged}/pull")["title"], "Secret")
        for who in (None, "carol"):
            hidden, never = (self.raw(who, "GET", f"/api/v1/repos/bob/{name}/commits/{merged}/pull") for name in ("hidden", "never"))
            self.assertEqual((hidden[0], hidden[1].replace(b"hidden", b"never")), (404, never[1]))

        self.ask("bob", "POST", "orgs", {"username": "guild", "visibility": "private"}, 201)
        self.ask("bob", "POST", "orgs/guild/repos", {"name": "plans", "private": True}, 201)
        for team in self.ask("bob", "GET", "orgs/guild/teams"):
            self.assertEqual([r["full_name"] for r in self.ask("bob", "GET", f"teams/{team['id']}/repos", shape=["Repository"])], ["guild/plans"])
            there, never = (self.raw("carol", "GET", f"/api/v1/teams/{number}/repos") for number in (team["id"], 990001))
            self.assertEqual(there[:2], never[:2])
            self.assertEqual(there[0], 404)
        self.assertEqual([o["username"] for o in self.ask("ada", "GET", "admin/orgs")], ["guild"])
        self.ask("bob", "GET", "admin/orgs", want=403)

    def test_what_cannot_be_there_yet(self):
        self.create()
        one = "repos/bob/tool"
        self.assertEqual(self.ask(None, "GET", f"{one}/topics", shape="TopicName"), {"topics": []})
        self.assertEqual(self.ask(None, "GET", f"{one}/languages"), {})
        for path in ["forks", "stargazers", "subscribers"]:
            self.assertEqual(self.ask(None, "GET", f"{one}/{path}"), [])
            self.assertEqual(self.headers["X-Total-Count"], "0")
        self.ask("bob", "GET", f"{one}/subscription", want=404)
        self.ask("carol", "GET", f"{one}/sync_fork", want=400)


class Files(Case):
    def test_changing_files(self):
        self.create()
        one = "repos/bob/tool"
        # The first commit of an empty repository.
        self.ask(None, "GET", f"{one}/commits", want=409)
        self.assertEqual(self.ask(None, "GET", f"{one}/contents"), [])
        first = self.write("docs/a%20file.txt", "one\n", message="Begin")
        self.assertEqual((first["content"]["path"], first["commit"]["message"], first["commit"]["parents"]), ("docs/a file.txt", "Begin\n", []))
        self.assertFalse(self.ask(None, "GET", one)["empty"])
        sha = first["content"]["sha"]
        path = f"{one}/contents/docs/a%20file.txt"
        self.assertEqual(self.ask(None, "GET", path, shape="ContentsResponse")["last_commit_sha"], first["commit"]["sha"])

        self.write("docs/a%20file.txt", "x", want=422)
        self.ask("bob", "PUT", path, {"content": b64("two\n")}, 422)
        self.ask("bob", "PUT", path, {"content": b64("two\n"), "sha": self.no_id()}, 409)
        self.ask("bob", "PUT", path, {"content": "%%%", "sha": sha}, 422)
        self.ask("bob", "PUT", path, {"content": b64("one\n"), "sha": sha}, 422)
        second = self.ask("bob", "PUT", path, {
            "content": b64("two\n"), "sha": sha, "signoff": True, "author": {"name": "Zoë", "email": "zoe@example.org"},
            "dates": {"author": "2020-02-03T04:05:06+01:30"}}, 200, "FileResponse")
        self.assertEqual(second["commit"]["message"], "Update docs/a file.txt\n\nSigned-off-by: Zoë <zoe@example.org>\n")
        self.assertEqual(second["commit"]["author"], {"name": "Zoë", "email": "zoe@example.org", "date": "2020-02-03T04:05:06+01:30"})
        # Somebody who still has the first version changes nothing.
        self.ask("bob", "PUT", path, {"content": b64("three\n"), "sha": sha}, 409)
        self.ask("bob", "DELETE", path, {"sha": sha}, 409)

        moved = self.ask("bob", "PUT", f"{one}/contents/b.txt", {
            "content": b64("two\n"), "sha": second["content"]["sha"], "from_path": "docs/a file.txt", "new_branch": "side/one"}, 200, "FileResponse")
        self.assertIn("ref=side%2Fone", moved["content"]["url"])
        self.ask(None, "GET", f"{one}/contents/b.txt", want=404)
        self.assertEqual([e["name"] for e in self.ask(None, "GET", f"{one}/contents?ref=side/one", shape=["ContentsResponse"])], ["b.txt"])
        again = {"content": b64("x"), "new_branch": "side/one"}
        self.ask("bob", "POST", f"{one}/contents/c", again, 422)
        self.ask("bob", "POST", f"{one}/contents/c", {**again, "force_overwrite_new_branch": True}, 201)
        self.ask(None, "GET", f"{one}/contents/b.txt?ref=side/one", want=404)
        self.write("c", "x", want=404, branch="none")

        many = self.ask("bob", "POST", f"{one}/contents", {"message": "Many", "files": [
            {"operation": "create", "path": "x/1", "content": b64(b"\x00\xff")},
            {"operation": "update", "path": "docs/a file.txt", "content": b64("four"), "sha": second["content"]["sha"]},
            {"operation": "create", "path": "x/2", "content": ""}]}, 201, "FilesResponse")
        self.assertEqual([f["path"] for f in many["files"]], ["x/1", "docs/a file.txt", "x/2"])
        # All or none.
        self.ask("bob", "POST", f"{one}/contents", {"files": [
            {"operation": "create", "path": "x/3", "content": ""}, {"operation": "delete", "path": "x/1", "sha": self.no_id("1")}]}, 409)
        self.ask(None, "GET", f"{one}/contents/x/3", want=404)
        # Two steps for one file: both answers say what it is in the end.
        step = self.blob(b"one")
        twice = self.ask("bob", "POST", f"{one}/contents", {"files": [
            {"operation": "create", "path": "x/4", "content": b64("one")},
            {"operation": "update", "path": "x/4", "content": b64("three"), "sha": step}]}, 201, "FilesResponse")["files"]
        self.assertEqual([(f["size"], base64.b64decode(f["content"])) for f in twice], [(5, b"three")] * 2)
        # A file moves away, and a directory takes its name: that has no content.
        moved = self.ask("bob", "POST", f"{one}/contents", {"files": [
            {"operation": "create", "path": "y", "content": b64("one")},
            {"operation": "update", "path": "z", "from_path": "y", "content": b64("one"), "sha": step},
            {"operation": "create", "path": "y/in", "content": b64("two")}]}, 201, "FilesResponse")["files"]
        self.assertEqual([(f["path"], f["type"], f["content"]) for f in moved], [("y", "dir", None), ("z", "file", b64("one")), ("y/in", "file", b64("two"))])
        gone = self.ask("bob", "DELETE", f"{one}/contents/x/1", {"sha": many["files"][0]["sha"]}, 200, "FileDeleteResponse")
        self.assertIsNone(gone["content"])
        for bad in ["../x", ".git/config", "a//b", "x/2/y"]:
            self.ask("bob", "POST", f"{one}/contents", {"files": [{"operation": "create", "path": bad, "content": ""}]}, 422)

        where = self.directory()
        self.assertEqual(git(where, "fsck", "--strict", "--no-dangling"), "")
        self.assertEqual(git(where, "log", "-1", "--format=%an <%ae>", "main"), "bob <bob@example.com>")

    def test_licence_files_that_nobody_reads(self):
        self.create()
        self.ask("bob", "POST", "repos/bob/tool/contents", {"files": [
            {"operation": "create", "path": f"LICENSES/{n:03}.txt", "content": b64("SPDX-License-Identifier: MIT")} for n in range(61)]}, 201, "FilesResponse")
        status, answer, _ = self.raw(None, "GET", "/api/blood-source/v1/repos/bob/tool/licences")
        self.assertEqual(status, 200)
        found = json.loads(answer)
        # 60 are read. The last one is not left out: it could say anything.
        self.assertEqual([one["id"] for one in found["licences"]], ["MIT"])
        self.assertEqual([f["reading"] for f in found["files"]], ["known"] * 60 + ["custom"])
        status, answer, _ = self.raw(None, "GET", "/api/blood-source/v1/page/bob/tool/licence")
        self.assertEqual([status, len(json.loads(answer)["files"])], [200, 61])

    def test_a_long_licence_is_cut_between_letters(self):
        self.create()
        self.ask("bob", "POST", "repos/bob/tool/contents", {"files": [
            {"operation": "create", "path": f"LICENSES/{len(start)}.txt", "content": b64(start + "\u20ac" * 90_000)} for start in ("", "x", "xx")]}, 201, "FilesResponse")
        status, answer, _ = self.raw(None, "GET", "/api/blood-source/v1/page/bob/tool/licence")
        files = json.loads(answer)["files"]
        self.assertEqual([status, len(files)], [200, 3])
        for file in files:
            self.assertFalse(file["complete"])
            self.assertEqual(set(file["text"]) - {"x"}, {"\u20ac"})
            self.assertGreater(len(file["text"]), 87_000)

    def test_an_account_without_a_confirmed_address(self):
        self.create()
        self.admin("person", "create", "nomail")
        self.tokens["nomail"] = self.admin("token", "create", "nomail", "--name", "t", "--scopes", "all").strip()
        self.create("mine", who="nomail")
        commit = self.write("a", "b", who="nomail", repo="nomail/mine")["commit"]
        self.assertEqual(commit["author"]["email"], "nomail@noreply.127.0.0.1")
        self.assertEqual(self.ask(None, "GET", "repos/nomail/mine/commits")[0]["author"]["login"], "nomail")

    def test_many_at_the_same_time(self):
        """Files that are added to one branch at once are all there, or were refused."""
        self.create(auto_init=True)
        done = []

        def add(n):
            for i in range(5):
                status, _, _ = self.raw("bob", "POST", f"/api/v1/repos/bob/tool/contents/{n}-{i}", {"content": b64(f"{n} {i}")})
                done.append((f"{n}-{i}", status))
        threads = [threading.Thread(target=add, args=[n]) for n in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertLessEqual({s for _, s in done}, {201, 409, 503})
        there = {e["name"] for e in self.ask(None, "GET", "repos/bob/tool/contents")} - {"README.md"}
        self.assertEqual(there, {name for name, status in done if status == 201})
        self.assertGreater(len(there), 4)

    def test_a_killed_server_keeps_what_it_confirmed(self):
        """Every file that was answered with 201 is there after a crash, and Git finds nothing broken."""
        self.create()
        confirmed = {}
        for round_ in range(3):
            stop = threading.Event()

            def add(n):
                for i in range(1000):
                    name, text = f"{round_}-{n}-{i}", os.urandom(20)
                    try:
                        if self.raw("bob", "POST", f"/api/v1/repos/bob/tool/contents/{name}", {"content": b64(text)})[0] == 201:
                            confirmed[name] = text
                    except (OSError, http.client.HTTPException):
                        return
                    if stop.is_set():
                        return
            threads = [threading.Thread(target=add, args=[n]) for n in range(3)]
            for t in threads:
                t.start()
            wanted, end = len(confirmed) + 3 + round_, time.monotonic() + 60
            while len(confirmed) < wanted and time.monotonic() < end:
                time.sleep(0.005)
            self.server.stop(signal.SIGKILL)
            stop.set()
            for t in threads:
                t.join()
            self.server = self.serve()
        self.assertGreaterEqual(len(confirmed), 9)
        where = self.directory()
        there = {line.split("\t")[1]: line.split()[2] for line in git(where, "ls-tree", "main").splitlines()}
        for name, text in confirmed.items():
            self.assertEqual(there.get(name), self.blob(text), name)
        self.assertEqual(git(where, "fsck", "--strict", "--no-dangling"), "")
        # And the repository still takes changes.
        self.write("after", "x")

    def test_sizes(self):
        self.create()
        big = os.urandom(6_000_001)
        made = self.ask("bob", "POST", "repos/bob/tool/contents/big", {"content": b64(big)}, 201)
        self.assertIn("/raw/", self.ask(None, "GET", "repos/bob/tool/contents/big", want=413)["message"])
        self.ask(None, "GET", f"repos/bob/tool/git/blobs/{made['content']['sha']}", want=413)
        status, body, headers = self.raw(None, "GET", "/api/v1/repos/bob/tool/raw/big")
        self.assertEqual((status, hashlib.sha1(body).digest(), headers["Content-Length"]), (200, hashlib.sha1(big).digest(), str(len(big))))
        # A body that is too large is refused, whatever comes of the connection.
        try:
            status = self.raw("bob", "POST", "/api/v1/repos/bob/tool/contents/huge", b" " * 16_777_217)[0]
        except (BrokenPipeError, ConnectionResetError):
            status = 413
        self.assertEqual(status, 413)
        # Whoever may not write is told so before sending it.
        link = http.client.HTTPConnection(self.server.address, timeout=20)
        link.putrequest("POST", "/api/v1/repos/bob/tool/contents/huge")
        link.putheader("Content-Length", "16000000")
        link.endheaders()
        self.assertEqual(link.getresponse().status, 401)
        link.close()

    def test_raw_is_not_a_page(self):
        self.create()
        page = "<script>alert(1)</script>"
        for name in ["a.html", "a.svg"]:
            self.write(name, page)
        self.write("b.bin", b"\x00\x01")
        for place in ["raw", "media"]:
            for name, kind in [("a.html", "text/plain; charset=utf-8"), ("a.svg", "text/plain; charset=utf-8"), ("b.bin", "application/octet-stream")]:
                status, body, headers = self.raw(None, "GET", f"/api/v1/repos/bob/tool/{place}/{name}")
                self.assertEqual((status, headers["Content-Type"], headers["X-Content-Type-Options"]), (200, kind, "nosniff"))
                self.assertIn("sandbox", headers["Content-Security-Policy"])
                self.assertIn(name, headers["Content-Disposition"])
        tag = headers["ETag"]
        self.assertEqual(self.raw(None, "GET", "/api/v1/repos/bob/tool/raw/b.bin", If_None_Match=tag)[:2], (304, b""))
        status, body, headers = self.raw(None, "HEAD", "/api/v1/repos/bob/tool/raw/b.bin")
        self.assertEqual((status, body, headers["Content-Length"]), (200, b"", "2"))
        self.ask("bob", "PATCH", "repos/bob/tool", {"private": True})
        # Knowing the version does not replace the right to read it.
        self.assertEqual(self.raw(None, "GET", "/api/v1/repos/bob/tool/raw/b.bin", If_None_Match=tag)[0], 404)


class Refs(Case):
    def setUp(self):
        super().setUp()
        self.create(auto_init=True)
        self.one = "repos/bob/tool"

    def test_branches(self):
        one = self.one
        made = self.ask("bob", "POST", f"{one}/branches", {"new_branch_name": "feature/x"}, 201, "Branch")
        self.assertEqual((made["name"], made["user_can_push"]), ("feature/x", True))
        for written in ["feature/x", "feature%2Fx"]:
            self.assertEqual(self.ask(None, "GET", f"{one}/branches/{written}", shape="Branch")["name"], "feature/x")
        self.assertFalse(self.ask(None, "GET", f"{one}/branches/main")["user_can_push"])
        for name, want in [("feature/x", 409), ("feature", 409), ("feature/x/y", 409), ("a..b", 422), ("-x", 422), ("", 422)]:
            self.ask("bob", "POST", f"{one}/branches", {"new_branch_name": name}, want)
        self.ask("bob", "POST", f"{one}/branches", {"new_branch_name": "y", "old_ref_name": "none"}, 404)
        self.ask("carol", "POST", f"{one}/branches", {"new_branch_name": "y"}, 403)
        self.write("new", "x", branch="feature/x")
        listed = self.ask(None, "GET", f"{one}/branches?limit=1", shape=["Branch"])
        self.assertEqual(self.headers["X-Total-Count"], "2")
        self.assertEqual(len(listed), 1)

        self.ask("bob", "PATCH", f"{one}/branches/feature/x", {"name": "main"}, 422)
        self.ask("bob", "PATCH", f"{one}/branches/feature%2Fx", {"name": "y"}, 204)
        self.ask(None, "GET", f"{one}/branches/feature/x", want=404)
        self.ask("bob", "DELETE", f"{one}/branches/main", want=403)
        self.ask("bob", "PATCH", f"{one}/branches/main", {"name": "trunk"}, 204)
        self.assertEqual(self.ask(None, "GET", one)["default_branch"], "trunk")
        self.assertEqual({b["name"] for b in self.ask(None, "GET", f"{one}/branches")}, {"trunk", "y"})
        self.assertEqual(git(self.directory(), "symbolic-ref", "HEAD"), "refs/heads/trunk")
        self.ask("bob", "DELETE", f"{one}/branches/y", want=204)
        self.ask("bob", "DELETE", f"{one}/branches/y", want=404)

    def test_tags(self):
        one = self.one
        head = self.ask(None, "GET", f"{one}/branches/main")["commit"]["id"]
        light = self.ask("bob", "POST", f"{one}/tags", {"tag_name": "v1"}, 201, "Tag")
        self.assertEqual((light["id"], light["message"]), (head, "Initial commit"))
        heavy = self.ask("bob", "POST", f"{one}/tags", {"tag_name": "rel/2", "message": "Second", "target": "main"}, 201, "Tag")
        self.assertEqual((heavy["commit"]["sha"], heavy["message"]), (head, "Second"))
        self.assertNotEqual(heavy["id"], head)
        full = self.ask(None, "GET", f"{one}/git/tags/{heavy['id']}", shape="AnnotatedTag")
        self.assertEqual((full["tag"], full["tagger"]["email"], full["object"]["sha"]), ("rel/2", "bob@example.com", head))
        self.ask(None, "GET", f"{one}/git/tags/{head}", want=400)
        self.ask("bob", "POST", f"{one}/tags", {"tag_name": "v1"}, 409)
        self.ask("bob", "POST", f"{one}/tags", {"tag_name": "v2", "target": "none"}, 404)
        self.assertEqual({t["name"] for t in self.ask(None, "GET", f"{one}/tags", shape=["Tag"])}, {"v1", "rel/2"})
        self.assertEqual(self.ask(None, "GET", f"{one}/tags/rel%2F2")["id"], heavy["id"])

        refs = self.ask(None, "GET", f"{one}/git/refs", shape=["Reference"])
        self.assertEqual([r["ref"] for r in refs], ["refs/heads/main", "refs/tags/rel/2", "refs/tags/v1"])
        self.assertEqual([r["object"]["type"] for r in refs], ["commit", "tag", "commit"])
        self.assertEqual(self.ask(None, "GET", f"{one}/git/refs/heads/main")[0]["object"]["sha"], head)
        self.assertEqual(len(self.ask(None, "GET", f"{one}/git/refs/tags")), 2)
        self.ask(None, "GET", f"{one}/git/refs/heads/none", want=404)
        self.ask(None, "GET", f"{one}/git/refs/blood-source", want=404)
        self.ask("bob", "DELETE", f"{one}/tags/rel/2", want=204)
        self.ask("bob", "DELETE", f"{one}/tags/rel/2", want=404)
        # What was deleted is kept, but only for the server.
        self.assertEqual(len(self.ask(None, "GET", f"{one}/git/refs")), 2)

        folder = "tool"
        zipped = self.raw(None, "GET", f"/api/v1/{one}/archive/v1.zip")
        self.assertEqual(zipfile.ZipFile(io.BytesIO(zipped[1])).read(f"{folder}/README.md"), b"# tool\n")
        packed = self.raw(None, "GET", f"/api/v1/{one}/archive/main.tar.gz")
        self.assertIn(f"{folder}/README.md", tarfile.open(fileobj=io.BytesIO(packed[1])).getnames())
        self.assertEqual(self.raw(None, "GET", f"/api/v1/{one}/archive/v1.zip", If_None_Match=zipped[2]["ETag"])[0], 304)
        # The folder in it has the name of the repository.
        self.ask("bob", "PATCH", one, {"name": "gadget"})
        renamed = self.raw(None, "GET", "/api/v1/repos/bob/gadget/archive/v1.zip", If_None_Match=zipped[2]["ETag"])
        self.assertIn("gadget/README.md", zipfile.ZipFile(io.BytesIO(renamed[1])).namelist())
        self.ask("bob", "PATCH", "repos/bob/gadget", {"name": "tool"})
        self.ask(None, "GET", f"{one}/archive/v9.zip", want=404)
        self.ask(None, "GET", f"{one}/archive/main.rar", want=404)


class History(Case):
    """A repository that Git made, with what the API could not make itself."""

    def setUp(self):
        super().setUp()
        self.create()
        self.one = "repos/bob/tool"
        work = self.dir / "work"
        work.mkdir()
        git(work, "init", "-q", "-b", "main", f"--object-format={self.FORMAT}")
        (work / "dir").mkdir()
        # Empty, as a submodule is that nobody has fetched.
        (work / "lib").mkdir()
        (work / "dir" / "a.txt").write_text("one\ntwo\n")
        (work / "run.sh").write_text("#!/bin/sh\n")
        (work / "run.sh").chmod(0o755)
        os.symlink("../outside", work / "link")
        (work / os.fsdecode(b"caf\xe9.txt")).write_bytes(b"caf\xe9\n")
        (work / ".gitmodules").write_text('[submodule "lib"]\n\tpath = lib\n\turl = https://example.com/lib.git\n')
        git(work, "add", "-A")
        git(work, "update-index", "--add", "--cacheinfo", "160000," + self.no_id("a") + ",lib")
        git(work, "commit", "-q", "-m", "First\n\nWith a body")
        self.first = git(work, "rev-parse", "HEAD")
        git(work, "switch", "-q", "-c", "side")
        (work / "dir" / "a.txt").write_text("one\nTWO\n")
        git(work, "commit", "-q", "-am", "Change")
        self.side = git(work, "rev-parse", "HEAD")
        git(work, "switch", "-q", "main")
        git(work, "mv", "run.sh", "go.sh")
        git(work, "commit", "-q", "-m", "Rename")
        git(work, "merge", "-q", "--no-ff", "-m", "Merge", "side")
        self.head = git(work, "rev-parse", "HEAD")
        git(work, "tag", "-a", "v1", "-m", "Version 1")
        git(work, "tag", "of-a-file", "HEAD:dir/a.txt")
        git(work, "switch", "-q", "--orphan", "alone")
        git(work, "rm", "-rq", "--cached", ".", "--ignore-unmatch")
        git(work, "commit", "-q", "--allow-empty", "-m", "Alone")
        self.work = work
        self.bring(work)

    def test_commits(self):
        one = self.one
        found = self.ask(None, "GET", f"{one}/commits", shape=["Commit"])
        self.assertEqual([c["sha"] for c in found], git(self.work, "rev-list", "main").split())
        self.assertEqual({k: self.headers[k] for k in ["X-Total-Count", "X-Total", "X-Page", "X-PageCount", "X-HasMore"]},
                         {"X-Total-Count": "4", "X-Total": "4", "X-Page": "1", "X-PageCount": "1", "X-HasMore": "false"})
        last = found[-1]
        self.assertEqual(last["commit"]["message"], "First\n\nWith a body\n")
        self.assertEqual(last["commit"]["author"], {"name": "Zoë", "email": "zoe@example.org", "date": "2023-11-14T23:43:20+01:30"})
        self.assertIsNone(last["author"])
        self.assertEqual(last["commit"]["tree"]["sha"], git(self.work, "rev-parse", f"{self.first}^{{tree}}"))
        self.assertIn({"filename": "dir/a.txt", "status": "added"}, last["files"])
        self.assertEqual(self.ask(None, "GET", f"{one}/commits?sha={self.side}&limit=1")[0]["stats"], {"total": 2, "additions": 1, "deletions": 1})
        self.assertEqual(self.headers["X-HasMore"], "true")
        self.assertEqual([c["sha"] for c in self.ask(None, "GET", f"{one}/commits?path=dir/a.txt&stat=false&files=false")], [self.side, self.first])
        bare = self.ask(None, "GET", f"{one}/commits?stat=false&files=false&verification=false&not=side", shape=["Commit"])
        self.assertEqual([(c["stats"], c["files"], c["commit"]["verification"]) for c in bare], [(None, None, None)] * 2)
        self.ask(None, "GET", f"{one}/commits?path=none", want=404)
        self.ask(None, "GET", f"{one}/commits?sha=none", want=404)

        got = self.ask(None, "GET", f"{one}/git/commits/{self.head[:10]}", shape="Commit")
        self.assertEqual((got["sha"], len(got["parents"])), (self.head, 2))
        diff = self.raw(None, "GET", f"/api/v1/{one}/git/commits/{self.side}.diff")
        self.assertIn(b"-two\n+TWO\n", diff[1])
        self.assertTrue(self.raw(None, "GET", f"/api/v1/{one}/git/commits/{self.side}.patch")[1].startswith(b"From " + self.side.encode()))
        self.ask(None, "GET", f"{one}/git/commits/{self.head}.patch", want=422)
        self.assertIn(b"TWO", self.raw(None, "GET", f"/api/v1/{one}/git/commits/{self.head}.diff")[1])
        # A tag of a file is no tag of a commit, on any page.
        for page, names in [(1, ["v1"]), (2, [])]:
            self.assertEqual([t["name"] for t in self.ask(None, "GET", f"{one}/tags?limit=1&page={page}")], names)
            self.assertEqual(self.headers["X-Total-Count"], "1")
        self.ask(None, "GET", f"{one}/git/commits/{self.no_id()}", want=404)

    def test_comparing(self):
        one = self.one
        c = self.ask(None, "GET", f"{one}/compare/{self.first}...side", shape="Compare")
        self.assertEqual((c["total_commits"], [x["sha"] for x in c["commits"]]), (1, [self.side]))
        self.assertEqual(c["files"], [{"filename": "dir/a.txt", "status": "modified"}])
        self.assertEqual(self.ask(None, "GET", f"{one}/compare/main...side")["total_commits"], 0)
        renamed = self.ask(None, "GET", f"{one}/compare/side..main")["files"]
        self.assertEqual(renamed, [{"filename": "run.sh", "status": "removed"}, {"filename": "go.sh", "status": "added"}])
        self.assertEqual(self.ask(None, "GET", f"{one}/compare/main...alone")["total_commits"], 1)
        self.ask(None, "GET", f"{one}/compare/main...none", want=404)
        self.ask(None, "GET", f"{one}/compare/main", want=404)

    def test_objects(self):
        one = self.one
        tree = self.ask(None, "GET", f"{one}/git/trees/main?recursive=true", shape="GitTreeResponse")
        want = [line.split(None, 3) for line in git(self.work, "ls-tree", "-rt", "main").splitlines()]
        self.assertEqual([(e["mode"], e["type"], e["sha"]) for e in tree["tree"]], [(m, t, s) for m, t, s, _ in want])
        self.assertEqual((tree["sha"], tree["truncated"], tree["total_count"]), (self.head, False, len(want)))
        part = self.ask(None, "GET", f"{one}/git/trees/{self.head}?per_page=2&page=2")
        self.assertEqual((len(part["tree"]), part["truncated"], part["page"]), (2, True, 2))
        sub = next(e for e in tree["tree"] if e["path"] == "dir")
        self.assertEqual([e["path"] for e in self.ask(None, "GET", f"{one}/git/trees/{sub['sha']}")["tree"]], ["a.txt"])
        file = next(e for e in tree["tree"] if e["path"] == "dir/a.txt")
        blob = self.ask(None, "GET", f"{one}/git/blobs/{file['sha']}", shape="GitBlob")
        self.assertEqual((base64.b64decode(blob["content"]), blob["size"]), (b"one\nTWO\n", 8))
        self.assertEqual(len(self.ask(None, "GET", f"{one}/git/blobs?shas={file['sha']},{file['sha']}", shape=["GitBlob"])), 2)
        self.ask(None, "GET", f"{one}/git/blobs/xyz", want=400)
        self.ask(None, "GET", f"{one}/git/blobs/{self.no_id()}", want=404)
        # The answers have addresses in them, so they are other ones after a renaming.
        for path in (f"git/blobs/{file['sha']}", "git/trees/main"):
            tag = self.raw(None, "GET", f"/api/v1/{one}/{path}")[2]["ETag"]
            self.assertEqual(self.raw(None, "GET", f"/api/v1/{one}/{path}", If_None_Match=tag)[0], 304)
            self.ask("bob", "PATCH", one, {"name": "gadget"})
            again = self.raw(None, "GET", f"/api/v1/repos/bob/gadget/{path}", If_None_Match=tag)
            self.assertEqual((again[0], b"/bob/gadget/" in again[1]), (200, True))
            self.ask("bob", "PATCH", "repos/bob/gadget", {"name": one.split("/")[-1]})
        # A tag that leads to a file has no place among those of commits.
        self.assertEqual([t["name"] for t in self.ask(None, "GET", f"{one}/tags", shape=["Tag"])], ["v1"])
        self.ask(None, "GET", f"{one}/tags/of-a-file", want=404)

    def test_every_kind_of_file(self):
        one = self.one
        entries = {e["name"]: e for e in self.ask(None, "GET", f"{one}/contents?ref=v1", shape=["ContentsResponse"])}
        self.assertEqual({n: e["type"] for n, e in entries.items()},
                         {".gitmodules": "file", "caf\ufffd.txt": "file", "dir": "dir", "go.sh": "file", "lib": "submodule", "link": "symlink"})
        self.assertEqual(entries["lib"]["submodule_git_url"], "https://example.com/lib.git")
        self.assertEqual(entries["dir"]["last_commit_sha"], self.side)
        self.assertEqual({(e["content"], e["target"]) for e in entries.values()}, {(None, None)})
        link = self.ask(None, "GET", f"{one}/contents/link", shape="ContentsResponse")
        self.assertEqual((link["target"], link["content"]), ("../outside", None))
        self.assertEqual(self.raw(None, "GET", f"/api/v1/{one}/raw/link")[1], b"../outside")
        self.assertEqual(self.ask(None, "GET", f"{one}/contents/lib", shape="ContentsResponse")["type"], "submodule")
        self.ask(None, "GET", f"{one}/raw/dir", want=404)
        self.ask(None, "GET", f"{one}/contents/dir/a.txt/x", want=404)
        # A name that is no UTF-8 can be shown only in part, but its address works.
        odd = entries["caf\ufffd.txt"]
        self.assertIn("caf%E9.txt", odd["url"])
        for url in [odd["url"], odd["download_url"], odd["git_url"], entries["dir"]["url"]]:
            self.assertEqual(self.raw(None, "GET", urllib.parse.urlsplit(url).path + "?" + urllib.parse.urlsplit(url).query)[0], 200, url)
        status, body, headers = self.raw(None, "GET", f"/api/v1/{one}/raw/caf%E9.txt")
        self.assertEqual((status, body, headers["Content-Type"]), (200, b"caf\xe9\n", "text/plain"))
        self.assertIn("filename*=UTF-8''caf%E9.txt", headers["Content-Disposition"])

    def test_our_own_addresses(self):
        ours = "/api/blood-source/v1/repos/bob/tool"
        last = json.loads(self.raw(None, "GET", f"{ours}/last-commits?path=dir")[1])
        self.assertEqual((last["entries"], last["complete"]), ([{"name": "a.txt", "sha": self.side}], True))
        self.assertEqual([differences(c, "Commit") for c in last["commits"]], [[]])
        blame = json.loads(self.raw(None, "GET", f"{ours}/blame?path=dir/a.txt&ref=main")[1])
        self.assertEqual([(r["first"], r["lines"], r["sha"]) for r in blame["ranges"]], [(1, 1, self.first), (2, 1, self.side)])
        self.assertEqual(len(blame["commits"]), 2)
        self.assertEqual(self.raw(None, "GET", f"{ours}/blame?path=dir")[0], 422)


class FilesInSha256(Files):
    FORMAT = "sha256"


class RefsInSha256(Refs):
    FORMAT = "sha256"


class HistoryInSha256(History):
    """The same, and what is different about longer ids."""

    FORMAT = "sha256"

    def test_ids(self):
        one, blob = self.one, git(self.work, "rev-parse", "main:dir/a.txt")
        self.assertEqual((len(self.head), len(blob)), (64, 64))
        self.assertEqual(self.ask(None, "GET", one)["object_format_name"], "sha256")
        # Any part of an id that Git takes, also one that is as long as a whole one of SHA-1.
        for size in (7, 39, 40, 41, 63, 64):
            self.assertEqual(self.ask(None, "GET", f"{one}/git/commits/{self.side[:size]}")["sha"], self.side, size)
            self.assertEqual(self.ask(None, "GET", f"{one}/commits?sha={self.side[:size]}")[0]["sha"], self.side, size)
            self.assertEqual(self.ask(None, "GET", f"{one}/contents/dir/a.txt?ref={self.side[:size]}")["sha"], blob, size)
        for no in (self.side + "0", "0" * 40, "0" * 64, "0" * 65):
            self.ask(None, "GET", f"{one}/git/commits/{no}", want=404)
        self.assertEqual(self.ask(None, "GET", f"{one}/compare/{self.first}...{self.side}")["total_commits"], 1)
        blame = json.loads(self.raw(None, "GET", f"/api/blood-source/v1/repos/bob/tool/blame?path=dir/a.txt&ref={self.head}")[1])
        self.assertEqual([r["sha"] for r in blame["ranges"]], [self.first, self.side])
        for name in (self.side, self.side[:40]):
            status, packed, _ = self.raw(None, "GET", f"/api/v1/{one}/archive/{name}.tar.gz")
            self.assertEqual(status, 200)
            self.assertEqual(tarfile.open(fileobj=io.BytesIO(packed)).extractfile("tool/dir/a.txt").read(), b"one\nTWO\n")
        # A whole id of the other format names nothing, and is no mistake of the server.
        path = f"{one}/contents/dir/a.txt"
        self.assertIn(self.raw("bob", "PUT", f"/api/v1/{path}", {"content": b64("x"), "sha": blob[:40]})[0], (409, 422))
        self.assertEqual(self.ask(None, "GET", path)["sha"], blob)

    def test_beside_the_other_format(self):
        """Each repository answers with its own ids."""
        self.ask("bob", "POST", "user/repos", {"name": "short", "private": False, "auto_init": True}, 201)
        short = self.ask(None, "GET", "repos/bob/short/commits")[0]["sha"]
        self.assertEqual((len(short), self.ask(None, "GET", "repos/bob/short")["object_format_name"]), (40, "sha1"))
        self.ask(None, "GET", f"repos/bob/short/git/commits/{self.head}", want=404)
        self.ask(None, "GET", f"{self.one}/git/commits/{short}", want=404)
        self.assertEqual([(r["name"], r["object_format_name"]) for r in self.ask(None, "GET", "users/bob/repos")], [("short", "sha1"), ("tool", "sha256")])


class Fj(Case):
    """What Forgejo's command line does with repositories, and which addresses it needs for that."""

    def setUp(self):
        if not accounts.FJ:
            if os.environ.get("FJ") == "required":
                self.fail("fj is not installed")
            self.skipTest("fj is not installed")
        super().setUp()
        self.fj("auth", "add-token", self.tokens["bob"])

    fj = accounts.Fj.fj

    def logged(self):
        """What was asked for, once the log is still: a line comes a moment after its answer."""
        while True:
            now = self.server.asked()
            time.sleep(0.1)
            if self.server.asked() == now:
                return now

    def runs(self, *words, asks=(), says="", **how):
        """fj does this, asks for exactly these addresses and says at least this."""
        before = self.logged()
        said = self.fj(*words, **how)
        calls = self.logged()[len(before):]
        self.assertEqual([(m, p.removeprefix("/api/v1/"), s) for m, p, s in calls], list(asks), words)
        self.assertIn(says, said, words)

    def test_repositories(self):
        one = "repos/bob/tool"
        self.runs("repo", "create", "tool", "--description", "Does it", "--private", asks=[("POST", "user/repos", 201)], says="/bob/tool")
        self.assertTrue(self.ask("bob", "GET", one)["private"])
        self.runs("repo", "view", "bob/tool", asks=[("GET", one, 200)], says="Does it")
        self.runs("repo", "readme", "bob/tool", asks=[("GET", f"{one}/contents", 200)], says="does not have a README", code=1)
        self.write("README.md", "# Hello\n")
        self.runs("repo", "readme", "bob/tool", asks=[("GET", f"{one}/contents", 200), ("GET", f"{one}/raw/README.md", 200)], says="Hello")
        edit = ("repo", "edit", "bob/tool")
        self.runs(*edit, "--description", "New", "--website", "https://t.example", "--private", "false", asks=[("PATCH", one, 200)])
        self.ask("bob", "POST", f"{one}/branches", {"new_branch_name": "next"}, 201)
        self.runs(*edit, "--default-branch", "next", asks=[("PATCH", one, 200)])
        self.assertEqual(self.ask("bob", "GET", one)["default_branch"], "next")
        self.runs(*edit, "--archived", "true", asks=[("PATCH", one, 200)])
        self.runs(*edit, "--archived", "false", "--name", "machine", asks=[("PATCH", one, 200)])
        # The earlier name still works.
        self.runs("repo", "view", "bob/tool", asks=[("GET", one, 307), ("GET", "repos/bob/machine", 200)], says="bob/machine")
        self.runs("user", "repos", asks=[("GET", "user/repos", 200)], says="bob/machine")
        self.runs("repo", "delete", "bob/machine", asks=[("DELETE", "repos/bob/machine", 204)], stdin="y\n")
        self.runs("repo", "view", "bob/machine", asks=[("GET", "repos/bob/machine", 404)], says="does not exist", code=1)

    def test_clone(self):
        """fj does not give its token to Git. For a private repository it asks the credential helper of git."""
        one = "repos/bob/tool"
        self.create()
        self.write("README.md", "# Hello\n")
        refs, pack = "/bob/tool.git/info/refs", "/bob/tool.git/git-upload-pack"
        self.runs("repo", "clone", "bob/tool", "public", asks=[("GET", one, 200), ("GET", refs, 200), ("POST", pack, 200)])
        self.ask("bob", "PATCH", one, {"private": True})
        self.runs("repo", "clone", "bob/tool", "refused", asks=[("GET", one, 200), ("GET", refs, 401)], says="authentication", code=1)
        home = self.dir / "home"
        (home / ".gitconfig").write_text("[credential]\n\thelper = store\n")
        (home / ".git-credentials").write_text(f"http://bob:{self.tokens['bob']}@{self.server.address}\n")
        self.runs("repo", "clone", "bob/tool", "private", asks=[("GET", one, 200), ("GET", refs, 401), ("GET", refs, 200), ("POST", pack, 200)])
        for name in ("public", "private"):
            self.assertEqual((self.dir / name / "README.md").read_text(), "# Hello\n")

    def test_browse(self):
        self.create()
        browser = self.dir / "browser"
        browser.write_text(f"#!/bin/sh\necho \"$1\" > {self.dir}/opened\n")
        browser.chmod(0o755)
        self.runs("repo", "browse", "bob/tool", BROWSER=str(browser))
        end = time.monotonic() + 10
        while not (self.dir / "opened").exists() and time.monotonic() < end:
            time.sleep(0.02)
        self.assertEqual((self.dir / "opened").read_text(), f"http://{self.server.address}/bob/tool\n")

    def test_tags(self):
        self.create(auto_init=True)
        tag, one = ("tag", "--repo", "bob/tool"), "repos/bob/tool/tags"
        self.runs(*tag, "create", "v1", asks=[("POST", one, 201)], says="v1")
        self.runs(*tag, "create", "v2", "--body", "Second", asks=[("POST", one, 201)])
        self.runs(*tag, "list", asks=[("GET", one, 200)], says="v2")
        self.runs(*tag, "view", "v2", asks=[("GET", f"{one}/v2", 200)], says="Second")
        self.runs(*tag, "delete", "v1", asks=[("DELETE", f"{one}/v1", 204)])

    def test_organisations(self):
        self.ask("bob", "POST", "orgs", {"username": "acme"}, 201)
        self.runs("org", "repo", "create", "acme", "engine", asks=[("POST", "orgs/acme/repos", 201)], says="/acme/engine")
        self.runs("org", "repo", "list", "acme", asks=[("GET", "orgs/acme/repos", 200)], says="acme/engine")

    def test_what_does_not_work_yet(self):
        self.create()
        one = "repos/bob/tool"
        # It is his own.
        self.runs("repo", "fork", "bob/tool", "--name", "f", asks=[("POST", f"{one}/forks", 422)], says="cannot belong to the same account", code=1)
        self.create("gear", "carol", auto_init=True)
        self.runs("repo", "fork", "carol/gear", "--name", "f", asks=[("POST", "repos/carol/gear/forks", 202)])
        self.assertEqual(self.ask("bob", "GET", "repos/bob/f")["parent"]["full_name"], "carol/gear")
        self.runs("repo", "fork", "carol/gear", asks=[("POST", "repos/carol/gear/forks", 409)], code=1)
        self.runs("repo", "edit", "bob/tool", "--template", "true", asks=[("PATCH", one, 200)])
        self.assertTrue(self.ask("bob", "GET", one)["template"])
        self.runs("repo", "watch-status", "bob/tool", asks=[("GET", f"{one}/subscription", 404)], says="not subscribed")
        self.runs("repo", "star-status", "bob/tool", asks=[("GET", "user/starred/bob/tool", 404), ("GET", one, 200)], says="not starred")


if __name__ == "__main__":
    accounts.main(__name__)
