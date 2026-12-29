#!/usr/bin/env python3
"""Repository API responses checked against the published API description and real Git.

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
import signal
import sqlite3
import subprocess
import sys
import tarfile
import threading
import time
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
        for body, want in [({"default_branch": "none"}, 200), ({"has_wiki": True}, 200), ({"mirror_interval": "8h"}, 422), ({"has_wiki": False}, 200)]:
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


class Files(Case):
    def test_directory_limit_before_writing(self):
        self.create()
        tip = self.write("base", "base")["commit"]["sha"]
        repo = self.directory()
        objects = ("cat-file", "--batch-all-objects", "--batch-check=%(objectname)")
        before = git(repo, *objects)
        # 512 paths with eight directories each, plus the root, is one over the limit.
        files = [{"operation": "create", "path": f"{n}/a/b/c/d/e/f/g/file", "content": b64("new")} for n in range(512)]
        answer = self.ask("bob", "POST", "repos/bob/tool/contents", {"files": files}, 422)
        self.assertEqual(answer["code"], "too-many-directories")
        self.assertEqual(git(repo, "rev-parse", "refs/heads/main"), tip)
        self.assertEqual(git(repo, *objects), before)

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
        self.assertEqual(headers["Accept-Ranges"], "bytes")
        # Byte ranges on both API (/api/v1/repos/.../raw|media) and browser-facing (/{owner}/{repo}/raw|media/branch/...) URLs.
        big = b"0123456789" * 1000
        self.write("big.txt", big)
        for prefix in ["/api/v1/repos/bob/tool/raw", "/api/v1/repos/bob/tool/media", "/bob/tool/raw/branch/main", "/bob/tool/media/branch/main"]:
            status, body, headers = self.raw(None, "GET", f"{prefix}/a.html", Range="bytes=0-6")
            self.assertEqual((status, body, headers["Content-Range"], headers["Accept-Ranges"]), (206, b"<script", f"bytes 0-6/{len(page)}", "bytes"), prefix)
            status, body, headers = self.raw(None, "GET", f"{prefix}/big.txt", Range="bytes=9000-9009")
            self.assertEqual((status, body, headers["Content-Range"]), (206, b"0123456789", f"bytes 9000-9009/{len(big)}"), prefix)
            status, body, headers = self.raw(None, "GET", f"{prefix}/a.html", Range="bytes=999-")
            self.assertEqual((status, headers["Content-Range"]), (416, f"bytes */{len(page)}"), prefix)
        # M2: A 1-byte suffix range near the end of a >1 MiB blob traverses the full blob and must leave the
        # short-request page lane for the download lane so ordinary pages stay responsive.
        huge = b"A" * (2 * 1024 * 1024 - 1) + b"Z"
        self.write("huge.bin", huge)
        self.server.stop()
        self.server = self.serve(BLOOD_SOURCE_HTTP_WORKERS="1", BLOOD_SOURCE_HTTP_DOWNLOADS="1")
        import socket
        host, port = self.server.address.split(":")
        stalled = socket.create_connection((host, int(port)), timeout=10)
        suffix = socket.create_connection((host, int(port)), timeout=10)
        try:
            stalled.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
            stalled.sendall(b"GET /api/v1/repos/bob/tool/raw/huge.bin HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n")
            # Read just the response headers so the server's single .Download slot blocks writing the 2 MiB body.
            buf = b""
            while b"\r\n\r\n" not in buf:
                chunk = stalled.recv(256)
                self.assertTrue(chunk)
                buf += chunk
            self.assertIn(b"200 OK", buf.splitlines()[0])
            last_byte = len(huge) - 1
            suffix.sendall(f"GET /bob/tool/raw/branch/main/huge.bin HTTP/1.1\r\nHost: localhost\r\nRange: bytes={last_byte}-{last_byte}\r\nConnection: close\r\n\r\n".encode())
            # Must queue behind the busy .Download lane rather than completing in .Short.
            suffix.settimeout(0.2)
            with self.assertRaises(socket.timeout):
                suffix.recv(1)
            # Ordinary page/API requests on the single .Short worker still answer immediately while the suffix waits.
            self.assertEqual(self.raw(None, "GET", "/api/blood-source/v1/page/bob/tool")[0], 200)
            self.assertEqual(self.raw(None, "GET", "/api/v1/repos/bob/tool")[0], 200)
            # Release the stalled download; the queued suffix range now completes with 206 and the final byte.
            stalled.close()
            suffix.settimeout(10)
            reply = b""
            while True:
                part = suffix.recv(4096)
                if not part:
                    break
                reply += part
            head, body = reply.split(b"\r\n\r\n", 1)
            self.assertIn(b"206 Partial Content", head.splitlines()[0])
            self.assertIn(f"Content-Range: bytes {last_byte}-{last_byte}/{len(huge)}".encode(), head)
            self.assertEqual(body, b"Z")
        finally:
            stalled.close()
            suffix.close()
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


if __name__ == "__main__":
    accounts.main(__name__)
