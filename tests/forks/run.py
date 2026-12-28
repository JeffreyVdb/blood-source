#!/usr/bin/env python3
"""Forks: that they are whole, that they tell nothing, and bringing them up to date.

    tests/forks/run.py [binary] [name...]    the tests whose name contains one of the names

Every test has a directory and a server of its own (see tests/git/world.py). Python's standard library,
git and OpenSSH only.
"""

import concurrent.futures
import http.client
import json
import os
import random
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from ages import trust_the_clock  # noqa: E402
from git.world import FORMATS, SSHD, WAYS, World  # noqa: E402
from repos.run import differences  # noqa: E402

ONE = "repos/bob/tool"
FORK = "repos/carol/tool"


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
        w = self.world(ssh=False)
        made, here, _ = self.tool(w, commits=20, size=100_000)
        for n in range(8):
            w.ask("carol", "POST", "orgs", {"username": f"org{n}"}, 201)
        url = w.url("bob/tool", "bob", "http")
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            forks = [pool.submit(w.ask, "carol", "POST", f"{ONE}/forks", {"organization": f"org{n}"}, 202) for n in range(8)]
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
            self.assertEqual(list((w.data / "tmp").glob("*.git")), [], "half a copy was left")
            for (r,) in rows:
                told += 1
                self.assertEqual(w.check(r), original)
                self.assertEqual(w.query("SELECT fork_of FROM repositories WHERE id = ?", r), [(made,)])
        self.assertEqual(w.check(made), original)
        # A copy that got its place and no row is only named.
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


if __name__ == "__main__":
    if not SSHD:
        sys.exit("These tests need sshd: install openssh-server.")
    accounts.main(__name__)
