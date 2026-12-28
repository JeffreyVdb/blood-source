#!/usr/bin/env python3
"""Forks: that they are whole, that they tell nothing, and bringing them up to date. And repositories made from a template.

    tests/forks/run.py [binary] [name...]    the tests whose name contains one of the names

Every test has a directory and a server of its own (see tests/git/world.py). Python's standard library,
git and OpenSSH only.
"""

import base64
import concurrent.futures
import hashlib
import http.client
import json
import os
import random
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from ages import trust_the_clock  # noqa: E402
from git.world import FORMATS, SSHD, WAYS, World  # noqa: E402
from repos.run import differences  # noqa: E402

ONE = "repos/bob/tool"
FORK = "repos/carol/tool"
# In seconds. Only for something that hangs.
PATIENCE = 600


class Case(accounts.unittest.TestCase):
    maxDiff = None

    def world(self, people=("ada", "bob", "carol", "dave", "eve"), **more):
        temporary = tempfile.TemporaryDirectory(prefix="bs-forks-", ignore_cleanup_errors=True)
        self.addCleanup(temporary.cleanup)
        w = World(Path(temporary.name).resolve(), people=people, **more)
        self.addCleanup(w.close)
        w.start()
        return w

    def tool(self, w, format="sha1", private=False, commits=3, size=0):
        """`bob/tool` with branches, tags, and something that only the server keeps."""
        made = w.create("tool", private=private, object_format_name=format)["id"]
        here = w.make(commits=commits, size=size, format=format)
        w.git(None, "tag", "-a", "-m", "the first", "v1", cwd=here)
        w.git(None, "tag", "light", "HEAD~1", cwd=here)
        w.git(None, "branch", "side/x", "HEAD~1", cwd=here)
        url = w.url("bob/tool", "bob", "http")
        lost = w.commit(here, "lost again")
        w.git("bob", "push", "-q", url, "main", cwd=here)
        w.git(None, "reset", "-q", "--hard", "HEAD~1", cwd=here)
        w.git("bob", "push", "-q", "--force", url, "--all", cwd=here)
        w.git("bob", "push", "-q", url, "--tags", cwd=here)
        self.assertEqual(w.kept(made), {lost})
        return made, here, lost

    def shaped(self, value, shape):
        self.assertEqual(differences(value, shape), [])
        return value

    def refused(self, w, who, method, path, body, status, code):
        answer = w.ask(who, method, path, body, status)
        self.assertEqual(answer["code"], code, answer)

    def program(self, w, *words):
        r = subprocess.run([str(accounts.BINARY), *map(str, words)], env={"PATH": os.environ["PATH"]}, capture_output=True, encoding="utf-8", timeout=120)
        self.assertEqual(r.returncode, 0, (words, r.stdout, r.stderr))
        return r.stdout

    def change(self, w, *text):
        """Changes the database of a server that is stopped."""
        db = sqlite3.connect(w.data / "blood-source.db")
        for one in text:
            db.execute(one)
        db.commit()
        db.close()


class Copies(Case):
    def whole(self, format):
        w = self.world(ssh=True)
        made, here, lost = self.tool(w, format, commits=30, size=20_000)
        original = w.check(made)
        fork = self.shaped(w.ask("carol", "POST", f"{ONE}/forks", {}, 202), "Repository")
        self.assertEqual((fork["full_name"], fork["fork"], fork["parent"]["full_name"], fork["object_format_name"], fork["empty"], fork["private"]),
                         ("carol/tool", True, "bob/tool", format, False, False))
        self.shaped(fork["parent"], "Repository")
        self.assertEqual((fork["parent"]["forks_count"], fork["parent"]["parent"]), (1, None))
        number = fork["id"]
        self.assertEqual(w.check(number), original)
        self.assertEqual(w.format(number), format)
        where = w.directory(number)
        # Nothing is shared, and what the server keeps for the original stays there.
        self.assertFalse((where / "objects/info/alternates").exists())
        self.assertEqual([p for p in where.rglob("*") if p.is_file() and p.stat().st_nlink > 1], [])
        self.assertEqual(w.kept(number), set())
        self.assertNotEqual(w.git(None, f"--git-dir={where}", "cat-file", "-e", lost, ok=None).returncode, 0)
        kinds = [k for (k,) in w.query("SELECT kind FROM events WHERE kind LIKE 'repository.%' ORDER BY id")]
        self.assertEqual(kinds, ["repository.created", "repository.created", "repository.forked"])

        # Everything that can happen to the original.
        w.git("bob", "push", "-q", w.url("bob/tool", "bob", "http"), ":side/x", ":v1", cwd=here)
        self.program(w, "maintenance", "run", "--full", "--data", w.data)
        w.ask("bob", "PATCH", ONE, {"private": True})
        self.assertEqual((lambda r: (r["fork"], r["parent"], r["private"]))(w.ask("carol", "GET", FORK)), (False, None, False))
        self.assertEqual(w.ask("bob", "GET", FORK)["parent"]["full_name"], "bob/tool")
        w.ask("bob", "DELETE", ONE, None, 204)
        self.assertEqual(w.ask("bob", "GET", FORK)["parent"], None)
        gone = w.directory(made)
        w.server.stop()
        self.change(w, f"UPDATE repositories SET purge_after = 1 WHERE id = {made}")
        trust_the_clock(w.data)
        # The clean-up comes every hour, and here at once.
        self.change(w, "UPDATE schedules SET next_at = 0 WHERE kind = 'cleanup'")
        w.start()
        end = time.monotonic() + 30
        while gone.exists() or w.query("SELECT 1 FROM repositories WHERE id = ?", made):
            self.assertLess(time.monotonic(), end, "the original is not purged")
            time.sleep(0.05)
        self.assertEqual(w.query("SELECT fork_of FROM repositories WHERE id = ?", number), [(None,)])
        self.assertEqual(w.check(number), original)
        for way in WAYS:
            w.git("carol", "clone", "-q", "--mirror", w.url("carol/tool", "carol", way), f"copy-{way}")
            copy = w.work / f"copy-{way}"
            w.git(None, "fsck", "--full", "--strict", cwd=copy)
            refs = dict(line.split(" ") for line in w.git(None, "for-each-ref", "--format=%(refname) %(objectname)", cwd=copy).stdout.splitlines())
            self.assertEqual(refs, original)
        w.commit(here, "for the fork")
        w.git("carol", "push", "-q", w.url("carol/tool", "carol", "ssh"), "main", cwd=here)
        w.check(number)

    def test_whole_in_sha1(self):
        self.whole(FORMATS[0])

    def test_whole_in_sha256(self):
        self.whole(FORMATS[1])

    def test_empty(self):
        w = self.world(ssh=False)
        w.create("tool", private=False)
        fork = w.ask("carol", "POST", f"{ONE}/forks", None, 202)
        self.assertEqual((fork["empty"], fork["fork"]), (True, True))
        here = w.make()
        w.git("bob", "push", "-q", w.url("bob/tool", "bob", "http"), "main", cwd=here)
        self.assertEqual(w.ask("carol", "POST", f"{FORK}/merge-upstream", {"branch": "main"}, 200), {"merge_type": "fast-forward"})
        w.check(fork["id"])

    def test_backup_and_back(self):
        w = self.world(ssh=False)
        made, here, _ = self.tool(w)
        fork = w.ask("carol", "POST", f"{ONE}/forks", {}, 202)["id"]
        other = w.ask("dave", "POST", f"{FORK}/forks", {"name": "third"}, 202)["id"]
        w.ask("carol", "POST", f"{FORK}/branches", {"new_branch_name": "mine"}, 201)
        before = {r: w.check(r) for r in (made, fork, other)}
        (w.top / "backups").mkdir()
        self.program(w, "backup", w.top / "backups", "--data", w.data)
        path = sorted((w.top / "backups").iterdir())[-1]
        self.program(w, "backup", "verify", path)
        w.server.stop()
        w.data = w.top / "restored"
        self.program(w, "restore", path, "--data", w.data)
        w.start()
        self.assertEqual({r: w.check(r) for r in before}, before)
        self.assertEqual(w.ask("dave", "GET", "repos/dave/third")["parent"]["full_name"], "carol/tool")
        self.assertEqual(w.ask("dave", "GET", FORK)["parent"]["full_name"], "bob/tool")
        self.program(w, "doctor", "--data", w.data)

    def test_beside_maintenance_and_pushes(self):
        people = [f"maker{n}" for n in range(8)]
        w = self.world(people=["bob", "dave", *people], ssh=False)
        made, here, _ = self.tool(w, commits=20, size=100_000)
        for n, who in enumerate(people):
            w.ask(who, "POST", "orgs", {"username": f"org{n}"}, 201)
        url = w.url("bob/tool", "bob", "http")
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            forks = [pool.submit(w.ask, who, "POST", f"{ONE}/forks", {"organization": f"org{n}"}, 202) for n, who in enumerate(people)]
            while not all(f.done() for f in forks):
                w.commit(here, "meanwhile")
                w.git("bob", "push", "-q", "--force", url, "main", cwd=here)
                r = subprocess.run([str(accounts.BINARY), "maintenance", "run", "--full", "bob/tool", "--data", str(w.data)], env={}, capture_output=True, encoding="utf-8", timeout=60)
                self.assertTrue(r.returncode == 0 or "postponed" in r.stdout, r.stdout + r.stderr)
        for f in forks:
            refs = w.check(f.result()["id"])
            self.assertEqual(set(refs), set(w.refs(made)))
        self.assertEqual(w.ask("dave", "GET", ONE)["forks_count"], 8)

    def test_kills(self):
        """`kill -9` in the middle of forking. What was answered is there, and nothing is there by half."""
        w = self.world(ssh=False)
        made, _, _ = self.tool(w, commits=40, size=250_000)
        original = w.check(made)
        rounds, told, half = 16, 0, 0
        begin = time.monotonic()
        w.ask("eve", "POST", f"{ONE}/forks", {}, 202)
        usual = time.monotonic() - begin
        for n in range(rounds):
            w.ask("carol", "POST", "orgs", {"username": f"org{n}"}, 201)
        for n in range(rounds):
            def fork(n=n):
                try:
                    return w.raw("POST", f"/api/v1/{ONE}/forks", json.dumps({"organization": f"org{n}"}), Authorization="token " + w.tokens["carol"])[0]
                except (OSError, http.client.HTTPException):
                    return None
            with concurrent.futures.ThreadPoolExecutor() as pool:
                job = pool.submit(fork)
                if n % 4 == 1:
                    # Right after the answer, whenever that comes.
                    concurrent.futures.wait([job], 60)
                elif n % 2:
                    # From before the copy to after the answer.
                    time.sleep(random.uniform(0, 3) * usual)
                else:
                    # Soon after the copy began, however busy this machine is.
                    late = time.monotonic() + 30
                    while not list((w.data / "tmp").glob("*.git")) and not job.done() and time.monotonic() < late:
                        time.sleep(0.001)
                    time.sleep(random.uniform(0, 0.3) * usual)
                left = list((w.data / "tmp").glob("*.git"))
                w.server.kill()
                answered = job.result() == 202
            half += bool(left)
            w.start()
            rows = w.query("SELECT r.id FROM repositories r JOIN accounts o ON o.id = r.owner_id WHERE o.name = ?", f"org{n}")
            self.assertTrue(rows or not answered, "a fork that was answered is missing")
            self.assertEqual({d.stem for d in (w.data / "repositories").glob("*/*.git")}, {key for key, in w.query("SELECT storage_key FROM repositories")})
            self.assertEqual(list((w.data / "tmp").glob("*.git")), [], "half a copy was left")
            for (r,) in rows:
                told += 1
                self.assertEqual(w.check(r), original)
                self.assertEqual(w.query("SELECT fork_of FROM repositories WHERE id = ?", r), [(made,)])
        self.assertEqual(w.check(made), original)
        self.program(w, "doctor", "--data", w.data)
        # And nothing is in the way of trying again.
        w.ask("dave", "POST", f"{ONE}/forks", {}, 202)
        self.assertGreater(half, 0, "no kill came during a copy")
        self.assertGreater(told, 0, "no fork was fast enough")
        print(f"        {rounds} kills, {half} during the copy, {told} forks were made", flush=True)


class Making(Case):
    def test_who_and_where(self):
        w = self.world(ssh=False)
        self.tool(w)
        forks = f"{ONE}/forks"
        self.refused(w, "bob", "POST", forks, {}, 422, "own-fork")
        self.refused(w, "bob", "POST", forks, {"name": "other"}, 422, "own-fork")
        w.create("mine", "carol")
        self.refused(w, "carol", "POST", forks, {"name": "mine"}, 409, "name-taken")
        self.refused(w, "carol", "POST", forks, {"name": "a/b"}, 422, "name-characters")
        self.refused(w, "carol", "POST", forks, {"organization": "nowhere"}, 404, "no-such-account")
        w.ask("dave", "POST", "orgs", {"username": "acme"}, 201)
        self.assertGreaterEqual(w.raw("POST", f"/api/v1/{forks}", '{"organization": "acme"}', Authorization="token " + w.tokens["carol"])[0], 403)
        self.assertEqual(w.raw("POST", f"/api/v1/{forks}", "{}")[0], 401)
        self.assertEqual(w.ask("carol", "GET", forks), [])
        self.assertEqual(list((w.data / "tmp").glob("*.git")), [])

        self.assertEqual(w.ask("dave", "POST", forks, {"organization": "acme", "name": "ours"}, 202)["full_name"], "acme/ours")
        w.ask("dave", "POST", forks, {}, 202)
        self.refused(w, "dave", "POST", forks, {"name": "again"}, 409, "already-forked")
        # After deleting it, one can fork again.
        w.ask("dave", "DELETE", "repos/dave/tool", None, 204)
        w.ask("dave", "POST", forks, {"name": "again"}, 202)

        status, text, headers = w.raw("GET", f"/api/v1/{forks}?limit=1")
        self.assertEqual((status, headers["X-Total-Count"]), (200, "2"))
        self.shaped(json.loads(text), ["Repository"])
        find = lambda who, words: {r["full_name"] for r in w.ask(who, "GET", f"repos/search?{words}")["data"]}  # noqa: E731
        self.assertEqual(find("eve", "mode=fork"), {"acme/ours", "dave/again"})
        self.assertEqual(find("eve", "mode=source"), {"bob/tool"})
        self.assertEqual([r["full_name"] for r in w.ask("eve", "GET", "repos/search?sort=forks&order=desc")["data"]][0], "bob/tool")

    def test_private_for_ever(self):
        w = self.world(ssh=False)
        self.tool(w, private=True)
        w.ask("bob", "PUT", f"{ONE}/collaborators/carol", {"permission": "read"}, 204)
        fork = w.ask("carol", "POST", f"{ONE}/forks", {}, 202)
        self.assertEqual((fork["private"], fork["parent"]["full_name"]), (True, "bob/tool"))
        self.refused(w, "carol", "PATCH", FORK, {"private": False}, 422, "fork-stays-private")
        # Neither another owner, nor another fork, nor a public original changes that.
        w.ask("carol", "PUT", f"{FORK}/collaborators/dave", {"permission": "read"}, 204)
        w.ask("dave", "POST", f"{FORK}/forks", {}, 202)
        self.refused(w, "dave", "PATCH", "repos/dave/tool", {"private": False}, 422, "fork-stays-private")
        w.ask("bob", "PATCH", ONE, {"private": False})
        w.ask("carol", "POST", "orgs", {"username": "acme"}, 201)
        w.ask("carol", "POST", f"{FORK}/transfer", {"new_owner": "acme"}, 202)
        self.refused(w, "carol", "PATCH", "repos/acme/tool", {"private": False}, 422, "fork-stays-private")
        self.assertEqual(w.ask("carol", "PATCH", "repos/acme/tool", {"description": "x"})["private"], True)
        # What is already public may go on being so.
        public = w.ask("eve", "POST", f"{ONE}/forks", {}, 202)
        self.assertFalse(public["private"])
        w.ask("eve", "PATCH", "repos/eve/tool", {"private": True})
        w.ask("eve", "PATCH", "repos/eve/tool", {"private": False})

    def test_tells_nobody(self):
        w = self.world(ssh=False, passwords=True)
        self.tool(w, private=True)
        w.ask("bob", "PUT", f"{ONE}/collaborators/carol", {"permission": "read"}, 204)
        w.ask("carol", "POST", f"{ONE}/forks", {}, 202)
        # Each address, for a private original and a private fork.
        for path in ("forks", "sync_fork", "sync_fork/main", "sync_fork/side%2Fx", "merge-upstream", ""):
            for method in ("GET", "POST"):
                if (path == "merge-upstream" and method == "GET") or (path == "" and method == "POST"):
                    continue
                for who in ("dave", None):
                    headers = {"Authorization": "token " + w.tokens[who]} if who else {}
                    body = None if method == "GET" else "{}"
                    never = w.raw(method, f"/api/v1/repos/bob/never/{path}".rstrip("/"), body, **headers)
                    for owner in ("bob", "carol"):
                        there = w.raw(method, f"/api/v1/repos/{owner}/tool/{path}".rstrip("/"), body, **headers)
                        self.assertEqual((there[0], there[1]), (404, never[1]), (who, method, owner, path))
        # Dave may see the fork and not the original.
        w.ask("carol", "PUT", f"{FORK}/collaborators/dave", {"permission": "write"}, 204)
        seen = w.ask("dave", "GET", FORK)
        self.assertEqual((seen["fork"], seen["parent"]), (False, None))
        for answer in (seen, w.ask("dave", "GET", "user/repos"), w.ask("dave", "GET", "repos/search?q=tool"), w.ask("dave", "GET", f"{FORK}/commits/main/status")):
            self.assertNotIn("bob/tool", json.dumps(answer))
        self.assertEqual(w.ask("dave", "GET", "repos/search?mode=fork")["data"], [])
        self.assertEqual(len(w.ask("dave", "GET", "repos/search?mode=source")["data"]), 1)
        self.assertEqual(len(w.ask("carol", "GET", "repos/search?mode=fork")["data"]), 1)
        # Bringing it up to date sounds as if it were no fork.
        plain = w.ask("dave", "POST", "user/repos", {"name": "plain", "auto_init": True}, 201)["full_name"]
        for method, path in (("GET", "sync_fork"), ("POST", "sync_fork"), ("POST", "merge-upstream")):
            answers = [w.raw(method, f"/api/v1/repos/{r}/{path}", None if method == "GET" else "{}", Authorization="token " + w.tokens["dave"])[:2] for r in ("carol/tool", plain)]
            self.assertEqual(answers[0], answers[1])
            self.assertEqual(answers[0][0], 400)
        # Bob does not hear of the fork that he may not see, neither in the list nor in the number.
        self.assertEqual((w.ask("bob", "GET", f"{ONE}/forks"), w.ask("bob", "GET", ONE)["forks_count"]), ([], 0))
        self.assertEqual(w.ask("carol", "GET", ONE)["forks_count"], 1)
        # A token for one repository neither.
        number = w.ask("carol", "GET", FORK)["id"]
        _, _, headers = w.raw("POST", "/api/blood-source/v1/session", json.dumps({"name": "carol", "password": accounts.PASSWORD}), Sec_Fetch_Site="same-origin")
        cookie = headers["Set-Cookie"].split(";")[0]
        status, text, _ = w.raw("POST", "/api/blood-source/v1/accounts/carol/tokens", json.dumps({"name": "narrow", "scopes": ["read:repository"], "repositories": [number]}),
                                Cookie=cookie, Sec_Fetch_Site="same-origin")
        self.assertEqual(status, 201, text)
        narrow = json.loads(text)["token"]
        status, text, _ = w.raw("GET", f"/api/v1/{FORK}", Authorization="token " + narrow)
        self.assertEqual((status, json.loads(text)["parent"]), (200, None))


class Syncing(Case):
    def info(self, w, path="sync_fork", who="carol"):
        return self.shaped(w.ask(who, "GET", f"{FORK}/{path}"), "SyncForkInfo")

    def follow(self, format):
        w = self.world(ssh=False)
        made, here, _ = self.tool(w, format)
        url = w.url("bob/tool", "bob", "http")
        fork = w.ask("carol", "POST", f"{ONE}/forks", {}, 202)["id"]
        old = w.check(fork)["refs/heads/main"]
        self.assertEqual(self.info(w), {"allowed": False, "base_commit": old, "commits_behind": 0, "fork_commit": old})
        self.assertEqual(w.ask("carol", "POST", f"{FORK}/merge-upstream", {"branch": "main"}), {"merge_type": "up-to-date"})
        w.commit(here, "one")
        new = w.commit(here, "two")
        w.git(None, "branch", "later/on", cwd=here)
        w.git("bob", "push", "-q", url, "main", "later/on", cwd=here)
        self.assertEqual(self.info(w), {"allowed": True, "base_commit": new, "commits_behind": 2, "fork_commit": old})
        self.assertEqual(w.check(fork)["refs/heads/main"], old, "asking changes nothing")
        w.ask("carol", "POST", f"{FORK}/sync_fork", None, 204)
        self.assertEqual(w.check(fork)["refs/heads/main"], new)
        w.ask("carol", "POST", f"{FORK}/sync_fork", None, 204)
        # It is in the record as a push of whoever asked.
        [(by,)] = w.query("SELECT a.name FROM pushes p JOIN accounts a ON a.id = p.account_id WHERE p.repository_id = ? ORDER BY p.id DESC LIMIT 1", fork)
        self.assertEqual(by, "carol")

        # A branch that the fork does not have yet, with a slash in its name.
        for path in ("sync_fork/later%2Fon", "sync_fork/later/on"):
            self.assertEqual((lambda i: (i["allowed"], i["fork_commit"], i["base_commit"]))(self.info(w, path)), (True, "", new))
        w.ask("carol", "POST", f"{FORK}/sync_fork/later%2Fon", None, 204)
        self.assertEqual(w.check(fork)["refs/heads/later/on"], new)
        self.refused(w, "carol", "POST", f"{FORK}/sync_fork/nowhere", None, 404, "no-such-branch")
        self.refused(w, "carol", "GET", f"{ONE}/sync_fork", None, 400, "not-a-fork")
        self.refused(w, "bob", "POST", f"{ONE}/merge-upstream", {"branch": "main"}, 400, "not-a-fork")

        # Whoever reads may ask, and not do it.
        w.commit(here, "three")
        w.git("bob", "push", "-q", url, "main", cwd=here)
        self.assertTrue(self.info(w, who="dave")["allowed"])
        self.assertEqual(w.ask("dave", "POST", f"{FORK}/sync_fork", None, 403)["code"], "no-permission")

        # The rules of the fork hold.
        w.ask("carol", "POST", f"{FORK}/branch_protections", {"rule_name": "main", "enable_push": False}, 201)
        for path in ("sync_fork", "merge-upstream"):
            self.refused(w, "carol", "POST", f"{FORK}/{path}", {}, 403, "branch-protected")
        w.ask("carol", "DELETE", f"{FORK}/branch_protections/main", None, 204)

        # Work of its own is never lost.
        mine = w.ask("carol", "POST", f"{FORK}/contents/mine", {"content": "eA==", "branch": "main"}, 201)["commit"]["sha"]
        self.assertEqual((lambda i: (i["allowed"], i["commits_behind"], i["fork_commit"]))(self.info(w)), (False, 1, mine))
        self.refused(w, "carol", "POST", f"{FORK}/sync_fork", None, 400, "fork-diverged")
        self.refused(w, "carol", "POST", f"{FORK}/merge-upstream", {"branch": "main", "ff_only": False}, 409, "fork-diverged")
        self.assertEqual(w.check(fork)["refs/heads/main"], mine)
        w.check(made)

    def test_in_sha1(self):
        self.follow(FORMATS[0])

    def test_in_sha256(self):
        self.follow(FORMATS[1])

    def test_commits_of_a_private_original(self):
        w = self.world(ssh=False)
        _, here, _ = self.tool(w)
        fork = w.ask("carol", "POST", f"{ONE}/forks", {}, 202)["id"]
        w.ask("bob", "PUT", f"{ONE}/collaborators/carol", {"permission": "read"}, 204)
        w.ask("bob", "PATCH", ONE, {"private": True})
        secret = w.commit(here, "secret")
        w.git("bob", "push", "-q", w.url("bob/tool", "bob", "http"), "main", cwd=here)
        self.refused(w, "carol", "POST", f"{FORK}/sync_fork", None, 400, "original-private")
        self.assertNotEqual(w.git(None, f"--git-dir={w.directory(fork)}", "cat-file", "-e", secret, ok=None).returncode, 0, "it was copied")
        # A private fork gets them, and can never be public again.
        w.ask("carol", "PATCH", FORK, {"private": True})
        w.ask("carol", "POST", f"{FORK}/sync_fork", None, 204)
        self.assertEqual(w.check(fork)["refs/heads/main"], secret)
        self.refused(w, "carol", "PATCH", FORK, {"private": False}, 422, "fork-stays-private")


PLAN = """# What is filled in
*.md
docs/**
[mM]akefile
run
link-$REPO_NAME
{one,two}/$REPO_NAME_SNAKE.txt
[exclude]
private/**
**.log
"""


class Templates(Case):
    """Making a repository from another one. The names are filled in as `$REPO_NAME` and so on."""

    def template(self, w, format="sha1", private=False, plan=PLAN, name="tool", files=None, size=0):
        made = w.create(name, private=private, object_format_name=format)["id"]
        here = w.make(name, commits=5, size=size, format=format)
        files = files or {
            "README.md": "# $REPO_NAME\n\n${REPO_DESCRIPTION}, by $REPO_OWNER, from $TEMPLATE_OWNER/$TEMPLATE_NAME. $$REPO_NAME $PATH\n",
            "docs/a/deep": "${REPO_NAME_PASCAL}", "Makefile": "$REPO_HTTPS_URL $TEMPLATE_HTTPS_URL $REPO_SSH_URL\r\n", "other": "$REPO_NAME", "sub/x.md": "$REPO_NAME",
            "run": "#!/bin/sh\necho $REPO_NAME_UPPER\n", "docs/picture": b"\x89\0$REPO_NAME", "one/$REPO_NAME_SNAKE.txt": "1", "two/$REPO_NAME_SNAKE.txt": "$REPO_LINK",
            "private/key": "SECRET-ONE", "a/b.log": "SECRET-TWO", "docs/latin": b"\xff $REPO_NAME", "big.png": bytes(range(256)) * 800,
        }
        for path, content in files.items():
            (here / path).parent.mkdir(parents=True, exist_ok=True)
            (here / path).write_bytes(content if isinstance(content, bytes) else content.encode())
        if (here / "run").exists():
            (here / "run").chmod(0o755)
            (here / "link-$REPO_NAME").symlink_to("$REPO_NAME")
        for where in (".gitea", ".forgejo"):
            if plan is not None:
                (here / where).mkdir(exist_ok=True)
                # Only the first one counts.
                (here / where / "template").write_text(plan if where == ".forgejo" else "**\n")
        w.git(None, "add", "-A", cwd=here)
        w.git(None, "commit", "-q", "-m", "SECRET-THREE", cwd=here)
        w.git("bob", "push", "-q", w.url(f"bob/{name}", "bob", "http"), "main", cwd=here)
        w.ask("bob", "PATCH", f"repos/bob/{name}", {"template": True})
        return made, here

    def generate(self, w, who="carol", status=201, path=f"{ONE}/generate", **body):
        return w.ask(who, "POST", path, {"owner": who, "name": "My-app", "private": False, "git_content": True, **body}, status)

    def tree(self, w, number, ref="main"):
        """Path -> (mode, content)."""
        where = f"--git-dir={w.directory(number)}"
        out = {}
        for line in w.git(None, where, "ls-tree", "-r", "-z", ref).stdout.split("\0"):
            if line:
                (mode, _, blob), path = line.split("\t")[0].split(" "), line.split("\t")[1]
                out[path] = (mode, subprocess.run(["git", where, "cat-file", "blob", blob], capture_output=True, check=True).stdout if mode != "160000" else blob)
        return out

    def whole(self, format):
        w = self.world(ssh=True)
        made, here = self.template(w, format, size=20_000)
        w.git(None, "update-index", "--add", "--cacheinfo", f"160000,{w.git(None, 'rev-parse', 'HEAD', cwd=here).stdout.strip()},docs/other-repository", cwd=here)
        w.git(None, "commit", "-q", "-m", "a submodule", cwd=here)
        w.git("bob", "push", "-q", w.url("bob/tool", "bob", "http"), "main", cwd=here)
        before = w.check(made)
        self.assertTrue(w.ask("carol", "GET", ONE)["template"])
        r = self.shaped(self.generate(w, description="Does $REPO_OWNER things"), "Repository")
        self.assertEqual((r["full_name"], r["template"], r["fork"], r["empty"], r["private"], r["default_branch"], r["object_format_name"], r["description"]),
                         ("carol/My-app", False, False, False, False, "main", format, "Does $REPO_OWNER things"))
        number = r["id"]
        refs = w.check(number)
        self.assertEqual(set(refs), {"refs/heads/main"})
        old, new = self.tree(w, made), self.tree(w, number)
        link, site = "link-$REPO_NAME", r["clone_url"].removesuffix("/carol/My-app.git")
        want = {p: v for p, v in old.items() if p not in (".gitea/template", ".forgejo/template", "private/key", "a/b.log", link) and not p.endswith("_SNAKE.txt")}
        want |= {
            "README.md": ("100644", b"# My-app\n\nDoes $REPO_OWNER things, by carol, from bob/tool. $REPO_NAME $PATH\n"),
            "docs/a/deep": ("100644", b"MyApp"), "run": ("100755", b"#!/bin/sh\necho MY-APP\n"), "one/my_app.txt": ("100644", b"1"), "two/my_app.txt": ("100644", b"/carol/My-app"),
            "Makefile": ("100644", f"{site}/carol/My-app.git {site}/bob/tool.git {r['ssh_url']}\r\n".encode()), "link-My-app": ("120000", b"$REPO_NAME"),
            "docs/latin": ("100644", b"\xff My-app"),
        }
        self.assertEqual(new, want)
        self.assertEqual((new["other"][1], new["sub/x.md"][1], new["docs/picture"][1]), (b"$REPO_NAME", b"$REPO_NAME", b"\x89\0$REPO_NAME"))
        # One commit of whoever asked, signed by the server, and nothing else from the template: not what was left out, and not its history.
        [commit] = w.ask("carol", "GET", "repos/carol/My-app/commits")
        self.assertEqual((commit["commit"]["message"].strip(), commit["parents"], commit["commit"]["author"]["email"], commit["author"]["login"]),
                         ("Initial commit", [], "carol@example.org", "carol"))
        self.assertTrue(commit["commit"]["verification"]["verified"], commit["commit"]["verification"])
        where = w.directory(number)
        everything = w.git(None, f"--git-dir={where}", "cat-file", "--batch-all-objects", "--batch", encoding="latin-1").stdout
        for words in ("SECRET-ONE", "SECRET-TWO", "SECRET-THREE"):
            self.assertNotIn(words, everything)
        self.assertFalse((where / "objects/info/alternates").exists())
        self.assertEqual([p for p in where.rglob("*") if p.is_file() and p.stat().st_nlink > 1], [])
        kinds = [k for (k,) in w.query("SELECT kind FROM events WHERE repository_id = ? ORDER BY id", number)]
        self.assertEqual(kinds, ["repository.created", "repository.made-from-template"])
        self.assertEqual(w.check(made), before)
        # It lives without the template, and goes on as any other.
        w.ask("bob", "DELETE", ONE, None, 204)
        for way in WAYS:
            w.git("carol", "clone", "-q", w.url("carol/My-app", "carol", way), f"copy-{way}")
            w.git(None, "fsck", "--full", "--strict", cwd=w.work / f"copy-{way}")
        w.commit(w.work / "copy-http", "more")
        w.git("carol", "push", "-q", w.url("carol/My-app", "carol", "ssh"), "main", cwd=w.work / "copy-http")
        self.program(w, "maintenance", "run", "--full", "--data", w.data)
        w.check(number)
        self.program(w, "doctor", "--data", w.data)

    def test_whole_in_sha1(self):
        self.whole(FORMATS[0])

    def test_whole_in_sha256(self):
        self.whole(FORMATS[1])

    def test_without_a_plan(self):
        """Without the file, everything is copied as it is. An empty template gives an empty repository."""
        w = self.world(ssh=False)
        made, _ = self.template(w, plan=None)
        r = self.generate(w, default_branch="trunk")
        self.assertEqual((r["default_branch"], self.tree(w, r["id"], "trunk")), ("trunk", self.tree(w, made)))
        w.check(r["id"])
        w.create("nothing", private=False, template=True)
        empty = self.generate(w, path="repos/bob/nothing/generate", name="blank")
        self.assertEqual((empty["empty"], empty["template"]), (True, False))
        w.check(empty["id"])
        # What nobody says is private, as with every new repository.
        self.assertTrue(w.ask("carol", "POST", f"{ONE}/generate", {"name": "quiet", "git_content": True}, 201)["private"])
        self.assertEqual([r["full_name"] for r in w.ask("eve", "GET", "repos/search?template=true")["data"]], ["bob/nothing", "bob/tool"])

    def test_what_else_is_copied(self):
        w = self.world(ssh=False)
        self.template(w)
        w.ask("bob", "POST", f"{ONE}/labels", {"name": "kind/bug", "color": "#aa0000", "description": "Broken", "exclusive": True}, 201)
        for name, more in (("plain", {}), ("signed", {"secret": "HOOK-SECRET"})):
            w.ask("bob", "POST", f"{ONE}/hooks", {"type": "forgejo", "active": True, "events": ["push"], "config": {"url": f"https://example.org/{name}", "content_type": "json", **more}}, 201)
        w.ask("bob", "POST", f"{ONE}/hooks", {"type": "forgejo", "active": True, "events": ["push"], "authorization_header": "Bearer HEADER-SECRET",
                                              "config": {"url": "https://example.org/header", "content_type": "json"}}, 201)
        w.ask("bob", "POST", f"{ONE}/branch_protections", {"rule_name": "main", "enable_push": True, "enable_push_whitelist": True, "push_whitelist_usernames": ["bob"],
                                                           "required_approvals": 2, "require_signed_commits": True, "enable_status_check": True, "status_check_contexts": ["test/*"]}, 201)
        w.ask("bob", "PATCH", f"{ONE}/branch_protections/main", {"push_whitelist_deploy_keys": True})
        w.ask("bob", "POST", f"{ONE}/hooks", {"type": "discord", "active": True, "events": ["push"], "config": {
            "url": "https://hooks.example.org/chat", "content_type": "json", "thread_id": "77"}}, 201)
        w.ask("bob", "POST", f"{ONE}/tag_protections", {"name_pattern": "v*", "whitelist_usernames": ["bob"]}, 201)
        w.ask("bob", "POST", f"{ONE}/tag_protections", {"name_pattern": "/^old-/"}, 201)
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", w.top / "machine"], check=True)
        w.ask("bob", "POST", f"{ONE}/keys", {"title": "a machine", "key": (w.top / "machine.pub").read_text(), "read_only": True}, 201)
        w.ask("bob", "PUT", f"{ONE}/actions/secrets/DEPLOY", {"data": "ACTION-SECRET"}, 201)
        w.ask("bob", "PUT", f"{ONE}/collaborators/dave", {"permission": "write"}, 204)

        only = self.generate(w, labels=True, git_content=False)
        self.assertTrue(only["empty"])
        [label] = w.ask("carol", "GET", "repos/carol/My-app/labels")
        self.assertEqual((label["name"], label["color"], label["description"], label["exclusive"]), ("kind/bug", "aa0000", "Broken", True))
        self.assertEqual((w.ask("carol", "GET", "repos/carol/My-app/hooks"), w.ask("carol", "GET", "repos/carol/My-app/branch_protections")), ([], []))

        # Webhooks and rules are for those who administer the template. The addresses alone can be secret.
        for one in ("webhooks", "protected_branch"):
            for who in ("carol", "dave"):
                self.assertEqual(self.generate(w, who, 403, name="no", **{one: True})["code"], "no-permission")
        r = self.generate(w, "bob", name="mine", labels=True, webhooks=True, protected_branch=True)
        hooks = {h["config"]["url"].rsplit("/")[-1]: h for h in w.ask("bob", "GET", "repos/bob/mine/hooks")}
        self.assertEqual({name: h["active"] for name, h in hooks.items()}, {"plain": True, "signed": False, "header": False, "chat": True})
        self.assertEqual(hooks["chat"]["type"], "discord")
        [(options,), (same,)] = w.query("SELECT options FROM webhooks WHERE service = 'discord'")
        self.assertEqual((options, json.loads(options)["thread"]), (same, "77"))
        self.assertEqual(w.query("SELECT count(*) FROM webhooks WHERE repository_id = ? AND (secret IS NOT NULL OR authorization IS NOT NULL)", r["id"]), [(0,)])
        [rule] = w.ask("bob", "GET", "repos/bob/mine/branch_protections")
        [first] = w.ask("bob", "GET", f"{ONE}/branch_protections")
        for one in (rule, first):
            for its_own in ("id", "created_at", "updated_at"):
                one.pop(its_own)
        self.assertEqual(rule, first)
        self.assertTrue(rule["push_whitelist_deploy_keys"])
        tags = lambda repository: [(t["name_pattern"], t["whitelist_usernames"]) for t in w.ask("bob", "GET", f"repos/{repository}/tag_protections")]
        self.assertEqual(tags("bob/mine"), [("v*", ["bob"]), ("/^old-/", [])])
        for path in ("actions/secrets", "collaborators", "keys"):
            self.assertEqual(w.ask("bob", "GET", f"repos/bob/mine/{path}"), [])
        # Nobody who is listed for one owner has a place with another one.
        w.ask("bob", "POST", "orgs", {"username": "acme"}, 201)
        self.generate(w, "bob", owner="acme", protected_branch=True)
        [there] = w.ask("bob", "GET", "repos/acme/My-app/branch_protections")
        self.assertEqual((there["enable_push_whitelist"], there["push_whitelist_usernames"], there["required_approvals"]), (True, [], 2))
        self.assertFalse(there["push_whitelist_deploy_keys"])
        self.assertEqual(tags("acme/My-app"), [("v*", []), ("/^old-/", [])])

    def test_who_and_where(self):
        w = self.world(ssh=False, passwords=True)
        made, here = self.template(w, private=True)
        path = f"{ONE}/generate"
        body = json.dumps({"name": "x", "git_content": True})
        for who in ("dave", None):
            headers = {"Authorization": "token " + w.tokens[who]} if who else {}
            answers = [w.raw("POST", f"/api/v1/repos/bob/{name}/generate", body, **headers)[:2] for name in ("tool", "never")]
            self.assertEqual(answers[0], answers[1])
            self.assertEqual(answers[0][0], 404)
        w.ask("bob", "PUT", f"{ONE}/collaborators/carol", {"permission": "read"}, 204)
        # Whoever only reads a private template cannot publish what is in it, neither now nor later.
        self.refused(w, "carol", "POST", path, {"name": "x", "private": False, "git_content": True}, 422, "fork-stays-private")
        w.ask("carol", "POST", path, {"name": "x", "git_content": True}, 201)
        self.refused(w, "carol", "PATCH", "repos/carol/x", {"private": False}, 422, "fork-stays-private")
        w.ask("carol", "PATCH", "repos/carol/x", {"template": True})
        self.refused(w, "carol", "POST", "repos/carol/x/generate", {"name": "y", "private": False, "git_content": True}, 422, "fork-stays-private")
        # Whoever writes to it may.
        self.assertFalse(w.ask("bob", "POST", path, {"name": "open", "private": False, "git_content": True}, 201)["private"])

        for body, status, code in (
            ({"name": "z"}, 422, "nothing-to-copy"), ({"name": "z", "topics": True}, 422, "nothing-to-copy"), ({"name": "z", "git_content": True, "git_hooks": True}, 422, "no-git-hooks"),
            ({"name": "x", "git_content": True}, 409, "name-taken"), ({"name": "a/b", "git_content": True}, 422, "name-characters"),
            ({"name": "z", "git_content": True, "default_branch": "a..b"}, 422, "bad-branch-name"), ({"name": "z", "git_content": True, "owner": "nobody"}, 404, "no-such-account"),
            ({"name": "z", "git_content": True, "owner": "eve"}, 403, "no-permission"),
        ):
            self.refused(w, "carol", "POST", path, body, status, code)
        # Only the parts of a template that one may read. Issues are not the code.
        w.ask("bob", "PATCH", ONE, {"template": False})
        self.refused(w, "carol", "POST", path, {"name": "z", "git_content": True}, 422, "not-a-template")
        self.assertEqual(w.ask("carol", "PATCH", ONE, {"template": True}, 403)["code"], "no-permission")
        # An archived one is still a template.
        w.ask("bob", "PATCH", ONE, {"template": True})
        w.ask("bob", "PATCH", ONE, {"archived": True})
        w.ask("carol", "POST", path, {"name": "z", "git_content": True}, 201)
        self.refused(w, "carol", "POST", path, {"name": "zz", "git_content": True, "webhooks": True}, 403, "no-permission")
        w.ask("bob", "POST", path, {"name": "z", "git_content": True, "webhooks": True}, 201)
        self.assertEqual(list((w.data / "tmp").glob("*.git")), [])

    def test_templates_that_need_repair(self):
        w = self.world(ssh=False)
        many = {f"f/{n}.md": "$YEAR" for n in range(1001)}
        pointers = {f"p/{n}": f"version https://git-lfs.github.com/spec/v1\noid sha256:{n:064x}\nsize 10\n" for n in range(1001)}
        for n, (plan, files, code, values) in enumerate((
            ("a\n\n[b", {"a": "1"}, "template-line", {"line": 3}), ("a\n" * 101, {"a": "1"}, "too-many", {"what": "template-patterns", "most": 100}),
            ("#" * 70_000, {"a": "1"}, "template-file-long", {"path": ".forgejo/template", "most": 65_536}),
            ("*", {"a": "x" * 1_100_000}, "template-file-long", {"path": "a", "most": 1_048_576}), ("*", {"a": "$REPO_DESCRIPTION" * 1000}, "template-file-long", {"path": "a", "most": 1_048_576}),
            ("**", many, "too-many", {"what": "template-files", "most": 1000}), ("[exclude]\n**", many, "too-many", {"what": "template-files", "most": 1000}),
            ("**", {"x/$REPO_DESCRIPTION": "1"}, "template-path", {"path": "x/$REPO_DESCRIPTION"}), ("**", {"$REPO_NAME": "1", "My-app": "2"}, "template-path", {"path": "My-app"}),
            (None, pointers, "too-many", {"what": "template-pointers", "most": 1000}),
        )):
            self.template(w, name=f"t{n}", plan=plan, files=files)
            # A long description, and one that leads out of the repository.
            answer = self.generate(w, status=422, path=f"repos/bob/t{n}/generate", description="d" * 1900 if n == 4 else "../../.git/hooks/pre-commit")
            self.assertEqual((answer["code"], answer["values"]), (code, values), answer)
        # As many as there may be.
        self.template(w, name="most", plan="**.md\n[exclude]\n**.txt", files={**dict(list(many.items())[:900]), **{f"g/{n}.txt": "" for n in range(100)}})
        most = self.generate(w, "bob", path="repos/bob/most/generate")
        self.assertRegex(self.tree(w, most["id"])["f/899.md"][1].decode(), r"^20\d\d$")
        self.assertEqual(w.query("SELECT count(*) FROM repositories r JOIN accounts a ON a.id = r.owner_id WHERE a.name = 'carol'"), [(0,)])
        self.assertEqual(list((w.data / "tmp").glob("*.git")), [])
        self.program(w, "doctor", "--data", w.data)

    def test_the_most_work(self):
        """Close to every limit at once, and more than one of them allows."""
        w = self.world(ssh=False)
        # No path is ruled out before its end: every letter can be at every star.
        line = "**a*" * 60 + "b"
        deep = "/".join(["a" * 200] * 4)
        files = {f"{deep}/{n}.md": "$YEAR " * 10_800 for n in range(995)}
        self.template(w, name="most", plan="**.md\n" + "\n".join([line] * 99), files=files)
        begin = time.monotonic()
        made = self.generate(w, path="repos/bob/most/generate")
        print(f"        {time.monotonic() - begin:.1f} s for the most that is filled in", flush=True)
        self.assertEqual(sum(path.endswith(".md") for path in self.tree(w, made["id"])), 995)
        # The patterns that fit come last, so each path is compared with all of them.
        self.template(w, name="more", plan="\n".join([line] * 99) + "\n**.md", files=files)
        begin = time.monotonic()
        answer = self.generate(w, status=422, path="repos/bob/more/generate", name="more")
        print(f"        {time.monotonic() - begin:.1f} s until more is refused", flush=True)
        self.assertEqual((answer["code"], answer["values"]), ("too-many", {"what": "template-steps", "most": 1_000_000_000}), answer)
        self.assertEqual(w.query("SELECT count(*) FROM repositories WHERE name = 'more' AND owner_id <> (SELECT id FROM accounts WHERE name = 'bob')"), [(0,)])
        self.assertEqual(list((w.data / "tmp").glob("*.git")), [])

    def test_kills(self):
        """`kill -9` at any moment. What was answered is there with everything, and nothing is there by half."""
        w = self.world(ssh=False)
        made, _ = self.template(w, size=200_000)
        w.ask("bob", "POST", f"{ONE}/labels", {"name": "bug", "color": "#aa0000"}, 201)
        before = w.check(made)
        begin = time.monotonic()
        first = self.generate(w, "bob", name="first", labels=True, protected_branch=True)
        usual = time.monotonic() - begin
        want = self.tree(w, first["id"])
        rounds, told, half = 0, 0, 0
        end = time.monotonic() + PATIENCE
        # Until enough of them came during a copy, however fast the machine is.
        while rounds < 14 or half < 3:
            n, rounds = rounds, rounds + 1
            self.assertLess(time.monotonic(), end, f"only {half} of {rounds} kills came during a copy")
            def make(n=n):
                try:
                    body = json.dumps({"name": f"n{n}", "git_content": True, "labels": True})
                    return w.raw("POST", f"/api/v1/{ONE}/generate", body, Authorization="token " + w.tokens["bob"])[0]
                except (OSError, http.client.HTTPException):
                    return None
            with concurrent.futures.ThreadPoolExecutor() as pool:
                job = pool.submit(make)
                if n % 4 == 1:
                    concurrent.futures.wait([job], 60)
                elif n % 2:
                    time.sleep(random.uniform(0, 3) * usual)
                else:
                    late = time.monotonic() + 30
                    while not list((w.data / "tmp").glob("*.git")) and not job.done() and time.monotonic() < late:
                        time.sleep(0.001)
                    time.sleep(random.uniform(0, 0.3) * usual)
                left = list((w.data / "tmp").glob("*.git"))
                w.server.kill()
                answered = job.result() == 201
            half += bool(left)
            w.start()
            rows = w.query("SELECT id FROM repositories WHERE name = ?", f"n{n}")
            self.assertTrue(rows or not answered, "a repository that was answered is missing")
            self.assertEqual(list((w.data / "tmp").glob("*.git")), [], "half a copy was left")
            for (r,) in rows:
                told += 1
                self.assertEqual(set(w.check(r)), {"refs/heads/main"})
                self.assertEqual({p: m for p, (m, _) in self.tree(w, r).items()}, {p.replace("first", f"n{n}"): m for p, (m, _) in want.items()})
                self.assertEqual(w.query("SELECT count(*) FROM labels WHERE repository_id = ?", r), [(1,)])
        self.assertEqual(w.check(made), before)
        self.program(w, "doctor", "--data", w.data)
        self.assertGreater(told, 0, "none was fast enough")
        print(f"        {rounds} kills, {half} during the copy, {told} repositories were made", flush=True)

    def test_a_full_disk(self):
        """With a little more room each time, until it works. Each failure leaves nothing."""
        w = self.world(ssh=False)
        made, _ = self.template(w, size=300_000)
        w.server.stop()
        if subprocess.run(["unshare", "-rm", "true"], capture_output=True).returncode != 0:
            self.assertFalse(os.environ.get("CI"), "user namespaces do not work here")
            self.skipTest("user namespaces do not work here")
        moved = w.top / "before"
        w.data.rename(moved)
        w.data.mkdir()
        w.start("unshare", "-rm", "--propagation=private", "sh", "-c", f'mount -t tmpfs -o size=150m none {w.data} && cp -a {moved}/. {w.data}/ && exec "$@"', "sh")
        w.data = Path(f"/proc/{w.server.process.pid}/root{w.data}")
        before = w.check(made)
        room = lambda: os.statvfs(w.data).f_bavail * os.statvfs(w.data).f_frsize  # noqa: E731
        filler = w.data / "filler"
        failed = n = 0
        end = time.monotonic() + PATIENCE
        # The server wants 100 MB free besides. What takes them away meanwhile is somebody else.
        with filler.open("wb", buffering=0) as f:
            while room() > 60_000_000:
                f.write(bytes(1_000_000))
        self.refused(w, "carol", "POST", f"{ONE}/generate", {"name": "none", "git_content": True}, 507, "disk-full")
        filler.unlink()
        # The disk may only fill up while the server works, so on a fast machine some rounds come too late.
        while n < 12 or failed < 3:
            self.assertLess(time.monotonic(), end, f"the disk was full in {failed} of {n} rounds")
            with concurrent.futures.ThreadPoolExecutor() as pool:
                job = pool.submit(lambda n=n: w.raw("POST", f"/api/v1/{ONE}/generate", json.dumps({"name": f"d{n}", "git_content": True}), Authorization="token " + w.tokens["carol"])[0])
                with filler.open("wb", buffering=0) as f:
                    while not list((w.data / "tmp").glob("*.git")) and not job.done():
                        time.sleep(0.0005)
                    try:
                        # All but a little, from nothing to more than it takes.
                        os.posix_fallocate(f.fileno(), 0, max(4096, room() - n % 12 * 60_000))
                    except OSError:
                        pass
                    status = job.result()
            filler.unlink()
            rows = w.query("SELECT id FROM repositories WHERE name = ?", f"d{n}")
            self.assertEqual(bool(rows), status == 201, status)
            failed += status != 201
            for (r,) in rows:
                self.assertEqual(set(w.check(r)), {"refs/heads/main"})
            self.assertEqual(list((w.data / "tmp").glob("*.git")), [], "half a copy was left")
            n += 1
        self.assertEqual(w.check(made), before)
        w.ask("carol", "POST", f"{ONE}/generate", {"name": "last", "git_content": True}, 201)
        print(f"        {failed} of {n} failed", flush=True)

    def test_large_files(self):
        """Files in Git LFS come along if they are in the files, and only those."""
        w = self.world(ssh=False)
        made, here = self.template(w, plan="docs/*\n")
        rows = {}
        for name, content in (("in", b"the content"), ("old", b"only in history")):
            sha = hashlib.sha256(content).hexdigest()
            rows[name] = sha
            basic = "Basic " + base64.b64encode(f"bob:{w.tokens['bob']}".encode()).decode()
            batch = w.raw("POST", "/bob/tool.git/info/lfs/objects/batch", json.dumps({"operation": "upload", "transfers": ["basic"], "objects": [{"oid": sha, "size": len(content)}]}),
                          Authorization=basic, Accept="application/vnd.git-lfs+json", Content_Type="application/vnd.git-lfs+json")
            self.assertEqual(batch[0], 200, batch[1])
            action = json.loads(batch[1])["objects"][0]["actions"]["upload"]
            request = urllib.request.Request(action["href"], data=content, method="PUT", headers={"Content-Type": "application/octet-stream", "Authorization": basic, **action.get("header", {})})
            self.assertEqual(urllib.request.urlopen(request, timeout=30).status, 200)
            (here / "docs" / "large").write_text(f"version https://git-lfs.github.com/spec/v1\noid sha256:{sha}\nsize {len(content)}\n")
            w.git(None, "add", "-A", cwd=here)
            w.git(None, "commit", "-q", "-m", name, cwd=here)
            if name == "in":
                w.git(None, "mv", "docs/large", "kept", cwd=here)
                w.git(None, "commit", "-q", "-m", "moved", cwd=here)
        w.git(None, "rm", "-q", "docs/large", cwd=here)
        w.git(None, "commit", "-q", "-m", "gone", cwd=here)
        w.git("bob", "push", "-q", w.url("bob/tool", "bob", "http"), "main", cwd=here)
        r = self.generate(w)["id"]
        self.assertEqual(w.query("SELECT sha256 FROM lfs_files WHERE repository_id = ?", r), [(rows["in"],)])
        self.assertEqual(w.raw("GET", "/api/v1/repos/carol/My-app/media/kept", None, Authorization="token " + w.tokens["carol"])[1], b"the content")


if __name__ == "__main__":
    if not SSHD:
        sys.exit("These tests need sshd: install openssh-server.")
    accounts.main(__name__)
