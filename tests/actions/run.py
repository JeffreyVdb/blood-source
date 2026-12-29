#!/usr/bin/env python3
"""Actions from outside: secrets and variables, who becomes a runner, what a job's token may do, and that no
secret shows up anywhere, and whole runs from a push to the last check, with a machine that is played by this test.

    tests/actions/run.py [binary] [name...]    the tests whose name contains one of the names


The shapes are in tests/repos/shapes.json. Python's standard library and git only.
"""

import base64
import hashlib
import http.client
import json
import os
import secrets
import signal
import sqlite3
import subprocess
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from lfs import world as lfs  # noqa: E402
from lfs.pictures import png  # noqa: E402
from repos import run as repos  # noqa: E402

CLIENTS = accounts.ROOT / "build" / "clients"
OWN = "/api/blood-source/v1"
ONE = "repos/bob/tool"
LIFE = """name: CI
on: [push, pull_request]
concurrency: {group: "${{ github.sha }} ${{ github.event_name }}"}
jobs:
  build:
    runs-on: ubuntu-latest
    outputs: {version: "${{ steps.a.outputs.v }}"}
    steps: [{id: a, run: make}]
  test:
    needs: build
    runs-on: ubuntu-latest
    strategy: {matrix: {x: [1, 2]}}
    steps: [{run: "echo ${{ needs.build.outputs.version }}"}]
"""


class Machine:
    """What a runner does: it makes its secret, asks to join, claims jobs and reports."""

    def __init__(self, test, name="one", labels=("ubuntu-latest",)):
        self.test, self.name, self.labels = test, name, list(labels)
        self.secret = "bs_run_" + secrets.token_urlsafe(32)
        test.private.append(self.secret)

    def call(self, method, path, body=None, token=None):
        """Status and JSON of an answer under /api/blood-source/v1/runner."""
        status, text, self.headers = self.test.raw(None, method, f"{OWN}/runner/{path}", body, Authorization=f"Bearer {token or self.secret}")
        return status, json.loads(text) if text else None

    def join(self, code=None, want=200, **more):
        body = {"secret_hash": hashlib.sha256(self.secret.encode()).hexdigest(), "name": self.name, "labels": self.labels, "system": "linux", "processor": "x86_64", "version": "1.0", **more}
        if code:
            body["code"] = code
        status, text, _ = self.test.raw(None, "POST", f"{OWN}/runner/join", body)
        self.test.assertEqual(status, want, text)
        return json.loads(text)

    def claim(self, number=None, want=200, **more):
        self.number = number or str(uuid.uuid4())
        status, given = self.call("POST", "claim", {"claim": self.number, "free": 1, "wait": 0, **more})
        # Without `want` it is a job or nothing.
        self.test.assertIn(status, (want,) if want else (200, 204), given)
        return given


class Case(repos.Case):
    PLACE = ".forgejo/workflows"

    def setUp(self):
        super().setUp()
        # What must not be in any log, answer or file at the end.
        self.private = []

    def tearDown(self):
        with self.server.changed:
            log = json.dumps(self.server.lines)
        for text in self.private:
            self.assertNotIn(text, log)
        super().tearDown()

    def ours(self, who, method, path, body=None, want=200):
        status, text, self.headers = self.raw(who, method, f"{OWN}/{path}", body)
        self.assertEqual(status, want, f"{method} {path}: {text[:500]}")
        return json.loads(text) if text else None

    def database(self):
        link = sqlite3.connect(self.data / "blood-source.db", timeout=20, isolation_level=None)
        self.addCleanup(link.close)
        link.execute("PRAGMA foreign_keys = ON")
        return link

    def with_actions(self, name="tool", **more):
        made = self.create(name, auto_init=True, **more)
        self.assertFalse(made["has_actions"])
        self.assertTrue(self.ask("bob", "PATCH", f"repos/bob/{name}", {"has_actions": True})["has_actions"])
        return made["id"]

    def until(self, look, why, seconds=30):
        """What `look` answers once that is something."""
        end = time.monotonic() + seconds
        while not (found := look()):
            if time.monotonic() >= end:
                reason = why() if callable(why) else why
                self.fail(f"{reason}\n{self.server.state()}")
            time.sleep(0.02)
        return found

    def rows(self, sql, *values):
        link = sqlite3.connect(self.data / "blood-source.db", timeout=20)
        try:
            return link.execute(sql, values).fetchall()
        finally:
            link.close()

    def waiting_job(self, run):
        return self.until(lambda: self.rows("SELECT id FROM jobs WHERE run_id = ? AND state = 'waiting' ORDER BY place DESC", run), "no job waits")[0][0]

    def add_run(self, repository, permissions=None, labels=("ubuntu-latest",), who="bob"):
        """Starts a run with one job by hand. Answers the numbers of both."""
        name = self.rows("SELECT name FROM repositories WHERE id = ?", repository)[0][0]
        text = (f"name: CI\nrun-name: A change\non: workflow_dispatch\npermissions: {json.dumps(permissions or 'write-all')}\n"
                f"jobs:\n  build:\n    runs-on: {json.dumps(list(labels))}\n    steps: [{{run: make}}]\n")
        file = hashlib.sha256(text.encode()).hexdigest()[:8] + ".yml"
        if not self.rows("SELECT 1 FROM workflows WHERE repository_id = ? AND path = ?", repository, f"{self.PLACE}/{file}"):
            self.write(f"{self.PLACE}/{file}", text.encode(), repo=f"bob/{name}")
            self.until(lambda: self.rows("SELECT 1 FROM workflows WHERE repository_id = ? AND path = ?", repository, f"{self.PLACE}/{file}"), "the workflow is not known")
        run = self.ask(who, "POST", f"repos/bob/{name}/actions/workflows/{file}/dispatches?return_run_details=true", {"ref": "main"})["workflow_run_id"]
        # A machine that waits can have the job before anybody sees it wait.
        return run, self.until(lambda: self.rows("SELECT id FROM jobs WHERE run_id = ? AND state <> 'blocked'", run), "no job can begin")[0][0]

    def runner(self, name="one", **more):
        """A machine for the whole server that has been let in."""
        machine = Machine(self, name, **more)
        machine.join(self.admin("runner", "code").strip())
        return machine

    def run_it(self, who, *words, code=0, stdin="", **env):
        """The program as a client of the server."""
        settings = {"PATH": os.environ["PATH"], "HOME": str(self.dir), "BLOOD_SOURCE_URL": f"http://{self.server.address}", "BLOOD_SOURCE_REPOSITORY": "bob/tool"}
        if who:
            settings["BLOOD_SOURCE_TOKEN"] = self.tokens[who]
        r = subprocess.run([str(accounts.BINARY), *map(str, words)], env={**settings, **env}, input=stdin, cwd=self.dir, capture_output=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, code, f"{words}: {r.stdout}{r.stderr}")
        for text in self.private:
            self.assertNotIn(text, r.stdout + r.stderr)
        return r.stdout if code in (0, 3, 8) else r.stderr


class Values(Case):
    def setUp(self):
        super().setUp()
        self.create(private=True)
        self.ask("bob", "PUT", f"{ONE}/collaborators/erin", {"permission": "write"}, 204)
        self.ask("bob", "PUT", f"{ONE}/collaborators/dave", {"permission": "read"}, 204)
        self.ask("bob", "POST", "orgs", {"username": "acme"}, 201)

    def test_secrets(self):
        for home in (f"{ONE}/actions", "user/actions", "orgs/acme/actions"):
            self.assertEqual(self.ask("bob", "PUT", f"{home}/secrets/deploy_key", {"data": "first of all"}, 201), None)
            self.assertEqual(self.ask("bob", "PUT", f"{home}/secrets/DEPLOY_KEY", {"data": "second of all", "description": "For the site"}, 204), None)
            found = self.ask("bob", "GET", f"{home}/secrets", shape=["Secret"])
            self.assertEqual([(s["name"], s["description"]) for s in found], [("DEPLOY_KEY", "For the site")])
            for name in ("GITHUB_X", "forgejo_x", "GITEA_X", "1A", "A-B", "A%20B", "%C3%A9", "A" * 256):
                self.ask("bob", "PUT", f"{home}/secrets/{name}", {"data": "x"}, 400)
            for body, want in [({}, 422), ({"data": "x" * 65_537}, 400), ({"data": "x" * 1_000_000}, 413), ({"data": 1}, 422)]:
                self.ask("bob", "PUT", f"{home}/secrets/A", body, want)
            self.ask("bob", "PUT", f"{home}/secrets/LARGE", {"data": "\x01" * 65_536}, 201)
            self.ask("bob", "GET", f"{home}/secrets/LARGE", want=405)
            self.ask("bob", "DELETE", f"{home}/secrets/LARGE", want=204)
            self.ask("bob", "DELETE", f"{home}/secrets/LARGE", want=404)

    def test_who_may_see_and_change_them(self):
        self.ask("bob", "PUT", f"{ONE}/actions/secrets/KEY", {"data": "something long"}, 201)
        ways = [("GET", "secrets", None), ("PUT", "secrets/KEY", {"data": "mine"}), ("DELETE", "secrets/KEY", None), ("GET", "variables", None),
                ("POST", "variables/V", {"value": "mine"}), ("GET", "runners", None), ("POST", "runners/registration-token", None)]
        # Carol learns nothing at all, also not that the repository is there. Whoever may only write is told that they may not.
        for who, want in [("carol", 404), (None, 404), ("dave", 403), ("erin", 403)]:
            for method, path, body in ways:
                answer = self.ask(who, method, f"{ONE}/actions/{path}", body, want)
                self.assertNotIn("KEY", json.dumps(answer))
        same = self.ask("carol", "GET", "repos/bob/nothing/actions/secrets", want=404)
        self.assertEqual(self.ask("carol", "GET", f"{ONE}/actions/secrets", want=404)["code"], same["code"])
        for who, want in [("erin", 403), (None, 401)]:
            for method, path, body in ways:
                self.ask(who, method, f"orgs/acme/actions/{path}", body, want)
        # A token needs the scope as well.
        reading = self.admin("token", "create", "bob", "--name", "r", "--scopes", "read:repository").strip()
        self.assertEqual(self.raw(reading, "PUT", f"/api/v1/{ONE}/actions/secrets/KEY", {"data": "x"})[0], 403)
        self.assertEqual([s["name"] for s in self.ask("bob", "GET", f"{ONE}/actions/secrets")], ["KEY"])

    def test_a_secret_is_nowhere_in_clear(self):
        self.private += ["Tr0ub4dor-and-the-horse", "another\\nsecret-of-two-lines"]
        self.ask("bob", "PUT", f"{ONE}/actions/secrets/KEY", {"data": self.private[0]}, 201)
        (self.dir / "value").write_text("another\nsecret-of-two-lines\n")
        self.run_it("bob", "secret", "set", "OTHER", "--file", "value")
        # Mistakes do not repeat what was sent.
        for path, body in [("secrets/GITHUB_KEY", {"data": self.private[0]}), ("secrets/KEY", {"data": [self.private[0]]}), ("secrets/KEY", [self.private[0]])]:
            status, text, _ = self.raw("bob", "PUT", f"/api/v1/{ONE}/actions/{path}", body)
            self.assertGreaterEqual(status, 400)
            self.assertNotIn(self.private[0].encode(), text)
        for path in ("secrets", "variables", "runners"):
            self.assertNotIn(self.private[0].encode(), self.raw("bob", "GET", f"/api/v1/{ONE}/actions/{path}")[1])
        (self.dir / "backup").mkdir()
        subprocess.run([str(accounts.BINARY), "backup", str(self.dir / "backup"), "--data", str(self.data)], check=True, capture_output=True, timeout=60)
        looked = 0
        for top in (self.data, self.dir / "backup"):
            for path in top.rglob("*"):
                if path.is_file():
                    content = path.read_bytes()
                    looked += 1
                    self.assertNotIn(self.private[0].encode(), content, path)
                    self.assertNotIn(b"secret-of-two-lines", content, path)
        self.assertGreater(looked, 10)


class Runners(Case):
    def state(self, name):
        return next((r for r in self.ours("ada", "GET", "admin/runners") if r["name"] == name), None)

    def test_only_managers_see_resource_readings(self):
        self.with_actions()
        machine = self.runner()
        machine.claim(want=204, free=0, resources={"slots": 2, "cpus": 8, "busy_percent": 92, "disk": 8192, "disk_used": 4096})
        managed, = self.ours("ada", "GET", "page/admin/runners")["machines"]["list"]
        shared, = self.ours("bob", "GET", "page/bob/tool/settings/runners")["machines"]["list"]
        self.assertEqual((managed["id"], managed["resources"]["busy_percent"]), (shared["id"], 92))
        self.assertTrue(managed["sampled_at"])
        self.assertIsNone(shared["resources"])
        self.assertIsNone(shared["sampled_at"])

    def test_nobody_becomes_a_runner_by_asking(self):
        machine = Machine(self)
        self.assertEqual(machine.call("GET", "self")[0], 401)
        joined = machine.join()
        self.assertEqual((sorted(joined), joined["state"]), (["state", "uuid"], "waiting"))
        self.assertEqual(machine.join(), joined)
        self.assertEqual((machine.call("GET", "self")[0], machine.claim(want=403)["code"]), (200, "runner-not-approved"))
        shown = self.state("one")
        self.assertEqual((shown["state"], shown["address"], shown["labels"]), ("waiting", "127.0.0.1", ["ubuntu-latest"]))
        for who in ("bob", None):
            self.ours(who, "POST", f"admin/runners/{shown['id']}/approve", {}, 403 if who else 401)
        self.assertEqual(machine.call("GET", "self")[1]["state"], "waiting")
        self.assertEqual(self.ours("ada", "POST", f"admin/runners/{shown['id']}/approve", {})["approver"], "ada")
        self.assertEqual(machine.join()["state"], "approved")
        machine.claim(want=204)
        self.assertEqual(machine.headers["Retry-After"], "5")

        # Refused is final, for this secret.
        other = Machine(self, "two")
        other.join()
        self.ours("ada", "POST", f"admin/runners/{self.state('two')['id']}/refuse", {})
        self.assertEqual(other.join()["state"], "refused")
        other.claim(want=403)

    def test_a_code_works_once_and_for_its_place(self):
        repository = self.with_actions()
        self.create("other", auto_init=True)
        code = self.ask("bob", "GET", f"{ONE}/actions/runners/registration-token")["token"]
        self.private.append(code)
        machine = Machine(self)
        self.assertEqual(machine.join(code)["state"], "approved")
        # The answer may have been lost, so the same machine may ask again. Another one may not.
        self.assertEqual(machine.join(code)["state"], "approved")
        Machine(self, "two").join(code, want=403)
        Machine(self, "two").join("bs_code_" + "x" * 43, want=403)
        shown = self.ours("bob", "GET", f"{ONE}/runners")
        self.assertEqual([(r["name"], r["home"], r["home_id"]) for r in shown], [("one", "repository", repository)])
        self.assertEqual(self.ask("bob", "GET", f"{ONE}/actions/runners", shape="ActionRunnersResponse")["total_count"], 1)
        self.ours("bob", "GET", "repos/bob/other/runners", want=200)
        for path in ("repos/bob/other/runners", "user/runners"):
            self.ours("bob", "PATCH", f"{path}/{shown[0]['id']}", {"is_paused": True}, 404)

        # It does jobs of its repository only, and only with its labels.
        elsewhere = self.ask("bob", "PATCH", "repos/bob/other", {"has_actions": True})["id"]
        self.add_run(elsewhere)
        self.add_run(repository, labels=["windows"])
        machine.claim(want=204)
        _, job = self.add_run(repository)
        self.ours("bob", "PATCH", f"{ONE}/runners/{shown[0]['id']}", {"is_paused": True})
        machine.claim(want=204)
        self.ours("bob", "PATCH", f"{ONE}/runners/{shown[0]['id']}", {"is_paused": False, "name": "renamed"})
        self.assertEqual(machine.claim()["id"], job)

        self.ask("bob", "DELETE", f"{ONE}/actions/runners/{shown[0]['id']}", want=204)
        self.assertEqual(machine.call("GET", "self")[0], 401)
        self.assertEqual(self.ask("bob", "GET", f"{ONE}/actions/jobs/{job}")["conclusion"], "failure")


class Jobs(Case):
    def setUp(self):
        super().setUp()
        self.repository = self.with_actions(private=True)
        self.machine = self.runner()

    def claimed(self, **more):
        self.run_id, self.job = self.add_run(self.repository, **more)
        given = self.machine.claim()
        self.assertEqual(given["id"], self.job)
        self.private.append(given["token"])
        self.token = given["token"]
        return given

    def as_job(self, method, path, body=None):
        return self.raw(self.token, method, "/api/v1/" + path, body)[0]

    def git(self, *words, ok=True):
        r = subprocess.run(["git", "-C", str(self.dir), *words], env={**repos.GIT, "GIT_TERMINAL_PROMPT": "0"}, capture_output=True, timeout=30)
        self.assertEqual(r.returncode == 0, ok, r.stderr)
        self.assertNotIn(self.token.encode(), r.stdout + r.stderr.replace(self.token.encode() + b"@", b""))

    def test_git_with_the_token_of_a_job(self):
        self.create("private", private=True, auto_init=True)
        self.claimed()
        at = lambda name="tool", user="x-access-token": f"http://{user}:{self.token}@{self.server.address}/bob/{name}.git"
        self.git("clone", "-q", at(), "one")
        self.git("-C", "one", "push", "-q", at(user="anything"), "HEAD:refs/heads/by-a-job")
        self.git("clone", "-q", at("private"), "two", ok=False)
        self.assertEqual(self.ask("bob", "GET", f"{ONE}/branches/by-a-job")["name"], "by-a-job")
        # What it did is the work of the built-in account, and names the job.
        pushed = self.database().execute("SELECT account_id, job_id FROM pushes ORDER BY id DESC LIMIT 1").fetchone()
        self.assertEqual(pushed, (-2, self.job))
        # A protected branch takes nothing from it that is not listed.
        self.ask("bob", "POST", f"{ONE}/branch_protections", {"rule_name": "main", "enable_push": True, "enable_push_whitelist": True, "push_whitelist_usernames": ["bob"]}, 201)
        (self.dir / "one" / "new").write_text("x")
        self.git("-C", "one", "add", "new")
        self.git("-C", "one", "commit", "-qm", "New")
        self.git("-C", "one", "push", "-q", at(), "HEAD:refs/heads/main", ok=False)
        self.machine.call("POST", f"jobs/{self.job}/finish", {"result": "success"}, self.token)
        self.git("-C", "one", "fetch", "-q", at(), ok=False)

    def test_what_a_job_may_not(self):
        self.create("private", private=True, auto_init=True)
        self.create("public", auto_init=True)
        self.ask("bob", "POST", f"{ONE}/issues", {"title": "One"}, 201)
        self.ask("bob", "PUT", f"{ONE}/actions/secrets/KEY", {"data": "x"}, 201)
        self.claimed()
        for method, path, body in [("GET", ONE, None), ("GET", f"{ONE}/issues/1", None), ("GET", "repos/bob/public", None), ("GET", f"{ONE}/actions/runs/{self.run_id}", None)]:
            self.assertEqual(self.as_job(method, path, body), 200, path)
        self.assertEqual(self.as_job("POST", f"{ONE}/issues/1/comments", {"body": "Built"}), 201)
        for method, path, body in [
            ("GET", "repos/bob/private", None), ("POST", "repos/bob/public/issues", {"title": "x"}), ("POST", "user/repos", {"name": "mine"}),
            ("POST", f"{ONE}/forks", {}), ("POST", "repos/bob/public/forks", {}), ("PATCH", ONE, {"private": False}), ("DELETE", ONE, None),
            ("GET", f"{ONE}/actions/secrets", None), ("PUT", f"{ONE}/actions/secrets/KEY", {"data": "y"}), ("GET", f"{ONE}/actions/variables", None),
            ("GET", f"{ONE}/hooks", None), ("POST", f"{ONE}/branch_protections", {"rule_name": "x"}), ("POST", f"{ONE}/tag_protections", {"name_pattern": "x"}),
            ("GET", f"{ONE}/keys", None), ("POST", f"{ONE}/keys", {"title": "x", "key": "ssh-ed25519 x", "read_only": False}),
            ("PUT", f"{ONE}/collaborators/carol", {"permission": "admin"}),
            ("POST", f"{ONE}/transfer", {"new_owner": "carol"}), ("POST", f"{ONE}/actions/runners/registration-token", None), ("GET", f"{ONE}/actions/runners", None),
            ("POST", f"{ONE}/actions/runs/{self.run_id}/approve", None), ("POST", f"{ONE}/actions/runs/{self.run_id}/rerun", None), ("DELETE", f"{ONE}/actions/runs/{self.run_id}", None),
            ("GET", "admin/users", None), ("GET", "user/emails", None), ("POST", "users/bob/tokens", {"name": "x"}), ("GET", "user/actions/secrets", None),
            ("POST", "orgs", {"username": "x"}), ("POST", "user/keys", {"title": "x", "key": accounts.KEY}),
        ]:
            self.assertIn(self.as_job(method, path, body), (401, 403, 404), f"{method} {path}")
        # Of all repositories, only its own is one of its own.
        self.assertEqual([r["name"] for r in json.loads(self.raw(self.token, "GET", "/api/v1/user/repos")[1])], ["tool"])
        # Nobody signs in as that account, and it is in no list.
        name = self.database().execute("SELECT name FROM accounts WHERE id = -2").fetchone()[0]
        self.assertNotIn(name, [u["login"] for u in self.ask("ada", "GET", "admin/users?limit=50")])
        self.refused("person", "set-password", name, "--password-stdin", stdin=accounts.PASSWORD)
        self.refused("token", "create", name, "--name", "x", "--scopes", "all")
        self.refused("person", "create", name)

    def test_permissions_make_it_less(self):
        self.ask("bob", "POST", f"{ONE}/issues", {"title": "One"}, 201)
        self.claimed(permissions={"contents": "read", "issues": "write"})
        self.assertEqual(self.as_job("GET", f"{ONE}/contents/README.md"), 200)
        self.assertEqual(self.as_job("POST", f"{ONE}/contents/new", {"content": "eA=="}), 403)
        self.assertEqual(self.as_job("POST", f"{ONE}/issues/1/comments", {"body": "x"}), 201)
        self.assertIn(self.as_job("GET", f"{ONE}/pulls"), (403, 404))

    def test_files_are_only_for_reading(self):
        """A job gets the files of the texts that it may read, and changes none, whatever it may do to the texts."""
        def put(who, name):
            status, text, _ = self.raw(who, "POST", f"{OWN}/repos/bob/tool/attachments?name={name}", name.encode(), Content_Type="application/octet-stream")
            self.assertEqual(status, 201, text)
            return json.loads(text)

        files = {name: put("bob", name) for name in ("issue", "merge", "comment", "review", "loose")}
        text = {name: f"/attachments/{a['uuid']}" for name, a in files.items()}
        self.ask("bob", "POST", f"{ONE}/issues", {"title": "One", "body": text["issue"]}, 201)
        self.write("change", b"x\n", "bob", new_branch="new")
        two = self.ask("bob", "POST", f"{ONE}/pulls", {"title": "Two", "body": text["merge"], "head": "new", "base": "main"}, 201)["number"]
        self.ask("bob", "POST", f"{ONE}/issues/{two}/comments", {"body": text["comment"]}, 201)
        self.ask("bob", "POST", f"{ONE}/pulls/{two}/reviews", {"event": "COMMENT", "body": text["review"]}, 200)
        listed = f"{ONE}/issues/1/assets"
        own = f"{OWN}/repos/bob/tool"
        for permissions, seen in ((None, {"issue", "merge", "comment", "review"}), ({"contents": "write"}, set()), ({"contents": "write", "issues": "write"}, {"issue"}),
                                  ({"pull-requests": "write"}, {"merge", "comment", "review"})):
            with self.subTest(permissions=permissions):
                self.claimed(**({"permissions": permissions} if permissions else {}))
                for name, a in files.items():
                    self.assertEqual(self.raw(self.token, "GET", f"/attachments/{a['uuid']}")[0], 200 if name in seen else 404, name)
                    self.assertIn(self.raw(self.token, "GET", f"{own}/attachments/{a['uuid']}")[0], (200,) if name in seen else (403, 404), name)
                self.assertEqual(self.as_job("GET", listed) == 200, "issue" in seen)
                a = files["issue"]
                for method, path, body in [
                    ("POST", f"{own}/attachments?name=x", b"x"), ("POST", f"/api/v1/{listed}?name=x", b"x"), ("PATCH", f"/api/v1/{listed}/{a['id']}", {"name": "x"}),
                    ("DELETE", f"/api/v1/{listed}/{a['id']}", None), ("POST", f"{own}/attachments/{a['uuid']}/undelete", None),
                    ("PUT", f"{own}/large-files", {"on": False}), ("DELETE", f"{own}/large-files/unused", None), ("POST", f"{own}/large-files/history", None),
                    ("POST", f"{own}/large-files/setup", {"kinds": ["images"]}),
                ]:
                    kind = "application/octet-stream" if isinstance(body, bytes) else "application/json"
                    status, said, _ = self.raw(self.token, method, path, body, Content_Type=kind)
                    self.assertIn(status, (403, 404), f"{method} {path}: {said}")
                self.machine.call("POST", f"jobs/{self.job}/finish", {"result": "success"}, self.token)
        self.assertEqual(self.rows("SELECT count(*) FROM attachments WHERE deleted_at IS NULL"), [(5,)])
        self.ask("bob", "GET", f"{ONE}/contents/.gitattributes", want=404)

    def test_no_file_for_a_job_that_no_longer_counts(self):
        """Attachments, their small copies, archives and large files: whoever holds the token of such a job gets none of them."""
        picture, large = png(400, 200), b"large" * 1000
        status, text, _ = self.raw("bob", "POST", f"{OWN}/repos/bob/tool/attachments?name=a.png", picture, Content_Type="application/octet-stream")
        self.assertEqual(status, 201, text)
        at = f"/attachments/{json.loads(text)['uuid']}"
        self.ask("bob", "POST", f"{ONE}/issues", {"title": "One", "body": at}, 201)
        name = hashlib.sha256(large).hexdigest()
        self.assertEqual(self.raw("bob", "PUT", f"/bob/tool.git/info/lfs/objects/{name}/{len(large)}", large, Content_Type="application/octet-stream")[0], 200)
        self.write(".gitattributes", b"*.blob filter=lfs diff=lfs merge=lfs -text\n", "bob")
        self.write("large.blob", f"version https://git-lfs.github.com/spec/v1\noid sha256:{name}\nsize {len(large)}\n".encode(), "bob")
        self.ask("bob", "PUT", f"{ONE}/collaborators/carol", {"permission": "write"}, 204)
        places = [at, f"{at}?preview=320", f"/bob/tool{at}", f"{OWN}/repos/bob/tool{at}", f"/api/v1/{ONE}/issues/1/assets", "/bob/tool/archive/main.zip",
                  f"/api/v1/{ONE}/archive/main.tar.gz", f"/bob/tool.git/info/lfs/objects/{name}", f"{OWN}/repos/bob/tool/large-files"]
        for why, end in {
            "cancelled": lambda: self.ask("bob", "POST", f"{ONE}/actions/runs/{self.run_id}/cancel"),
            "over": lambda: self.assertEqual(self.machine.call("POST", f"jobs/{self.job}/finish", {"result": "success"}, self.token)[0], 200),
            # The last one, because carol starts the runs.
            "nobody behind it": lambda: self.ask("bob", "PUT", f"{ONE}/collaborators/carol", {"permission": "read"}, 204),
        }.items():
            with self.subTest(why):
                self.claimed(who="carol")
                self.assertEqual(self.machine.call("POST", f"jobs/{self.job}/start", {}, self.token), (200, {"cancel": False}))
                self.assertEqual({p: self.raw(self.token, "GET", p)[0] for p in places}, dict.fromkeys(places, 200))
                end()
                self.assertEqual({p: self.raw(self.token, "GET", p)[0] for p in places}, dict.fromkeys(places, 401))
                self.machine.call("POST", f"jobs/{self.job}/finish", {"result": "failure", "lines": 0}, self.token)

    def test_git_lfs_with_the_token_of_a_job(self):
        """The real git-lfs, with the token as the password: it gets what the job may read, and brings what it may write."""
        lfs.need_git_lfs()
        first, second, secret = (word * 20_000 for word in (b"first ", b"second ", b"secret "))
        for repo in ("tool", "private"):
            if repo == "private":
                self.create(repo, private=True, auto_init=True)
            data = secret if repo == "private" else first
            self.assertEqual(self.raw("bob", "PUT", f"/bob/{repo}.git/info/lfs/objects/{lfs.sha(data)}/{len(data)}", data, Content_Type="application/octet-stream")[0], 200)
            self.write(".gitattributes", b"*.blob filter=lfs diff=lfs merge=lfs -text\n", "bob", f"bob/{repo}")
            self.write("a.blob", lfs.pointer(data), "bob", f"bob/{repo}")
        home = self.dir / "home"
        home.mkdir()
        env = {**repos.GIT, "PATH": f"{lfs.CLIENTS}:{os.environ['PATH']}", "HOME": str(home), "GIT_CONFIG_GLOBAL": str(home / "config"), "GIT_TERMINAL_PROMPT": "0", "GIT_LFS_SKIP_SMUDGE": "1"}
        here = self.dir / "here"
        at = lambda name="tool": f"http://x:{self.token}@{self.server.address}/bob/{name}.git"

        def git(*words, ok=True):
            r = subprocess.run(["git", *words], cwd=here if here.exists() else self.dir, env=env, capture_output=True, timeout=60)
            self.assertEqual(r.returncode == 0, ok, r.stdout + r.stderr)
            return (r.stdout + r.stderr).decode()

        def asked(name, data):
            """What the server says to a client that wants this file with the token as its password."""
            basic = "Basic " + base64.b64encode(f"x:{self.token}".encode()).decode()
            body = {"operation": "download", "transfers": ["basic"], "objects": [{"oid": lfs.sha(data), "size": len(data)}]}
            status, text, _ = self.raw(None, "POST", f"/bob/{name}.git/info/lfs/objects/batch", body, Authorization=basic, Content_Type=lfs.KIND)
            # Each answer has a number of its own.
            return status, {k: v for k, v in json.loads(text).items() if k != "request_id"}

        def forget():
            """As a fresh clone without the file."""
            for path in (here / ".git/lfs/objects").glob("*/*/*"):
                path.unlink()
            (here / "a.blob").unlink()
            git("checkout", "a.blob")
            self.assertEqual((here / "a.blob").read_bytes(), lfs.pointer(first))

        stored = lambda: self.rows("SELECT count(*) FROM lfs_files WHERE repository_id = ? AND sha256 = ?", self.repository, lfs.sha(second))[0][0]
        git("lfs", "install", "--skip-repo")

        self.claimed(permissions={"contents": "read"})
        git("clone", "-q", at(), here)
        self.assertEqual((here / "a.blob").read_bytes(), lfs.pointer(first))
        git("lfs", "pull")
        self.assertEqual((here / "a.blob").read_bytes(), first)
        # A job that only reads brings no file, neither alone nor with its commit.
        (here / "b.blob").write_bytes(second)
        git("add", "b.blob")
        git("commit", "-qm", "Second")
        git("lfs", "push", "--all", "origin", ok=False)
        git("push", "-q", "origin", "HEAD:refs/heads/new", ok=False)
        self.assertEqual(stored(), 0)
        # Another repository says the same as one that is not there.
        said = [git("-c", f"lfs.url={at(name)}/info/lfs", "lfs", "fetch", "--refetch", ok=False).replace(name, "NAME") for name in ("private", "missing")]
        self.assertEqual(said[0], said[1])
        self.assertEqual(asked("private", secret), asked("missing", secret))
        self.assertEqual(asked("private", secret)[0], 404)
        self.machine.call("POST", f"jobs/{self.job}/finish", {"result": "success"}, self.token)

        self.claimed(permissions={"contents": "write"})
        git("remote", "set-url", "origin", at())
        git("push", "-q", "origin", "HEAD:refs/heads/new")
        self.assertEqual(stored(), 1)
        self.assertEqual(self.raw("bob", "GET", f"/bob/tool.git/info/lfs/objects/{lfs.sha(second)}")[1], second)
        forget()
        git("lfs", "pull")
        self.assertEqual((here / "a.blob").read_bytes(), first)
        self.assertEqual(asked("tool", first)[0], 200)
        # The runner has not ended it yet.
        self.ask("bob", "POST", f"{ONE}/actions/runs/{self.run_id}/cancel")
        forget()
        git("lfs", "pull", ok=False)
        self.assertEqual((here / "a.blob").read_bytes(), lfs.pointer(first))
        self.assertEqual(asked("tool", first)[0], 401)

    def test_the_token_ends_with_the_request_to_end_the_job(self):
        """The runner has minutes to end a job. Its token has none: whoever holds it reads and writes nothing from the answer on."""
        self.ask("bob", "POST", "orgs", {"username": "acme"}, 201)
        at = lambda name: f"repos/bob/{name}"
        events = {
            "cancelled": lambda name, run: self.ask("bob", "POST", f"{at(name)}/actions/runs/{run}/cancel"),
            "force-cancelled": lambda name, run: self.ask("bob", "POST", f"{at(name)}/actions/runs/{run}/force-cancel"),
            "transferred": lambda name, run: self.ask("bob", "POST", f"{at(name)}/transfer", {"new_owner": "acme"}, 202),
            "deleted": lambda name, run: self.ask("bob", "DELETE", at(name), want=204),
            "archived": lambda name, run: self.ask("bob", "PATCH", at(name), {"archived": True}),
            "made-private": lambda name, run: self.ask("bob", "PATCH", at(name), {"private": True}),
            "switched-off": lambda name, run: self.ask("bob", "PATCH", at(name), {"has_actions": False}),
            "read-only": lambda name, run: self.ask("bob", "PUT", f"{at(name)}/collaborators/carol", {"permission": "read"}, 204),
            "removed": lambda name, run: self.ask("bob", "DELETE", f"{at(name)}/collaborators/carol", want=204),
            # The last one, because carol does not come back.
            "disabled": lambda name, run: self.admin("person", "disable", "carol"),
        }
        for name, happens in events.items():
            with self.subTest(name):
                repository = self.with_actions(name)
                self.ask("bob", "PUT", f"{at(name)}/collaborators/carol", {"permission": "write"}, 204)
                text = "on: workflow_dispatch\njobs: {build: {runs-on: ubuntu-latest, steps: [{run: make}]}}\n"
                self.write(f"{self.PLACE}/ci.yml", text.encode(), repo=f"bob/{name}")
                self.until(lambda: self.rows("SELECT 1 FROM workflows WHERE repository_id = ?", repository), "the workflow is not known")
                run = self.ask("carol", "POST", f"{at(name)}/actions/workflows/ci.yml/dispatches?return_run_details=true", {"ref": "main"})["workflow_run_id"]
                self.waiting_job(run)
                given = self.machine.claim()
                self.token, job = given["token"], given["id"]
                self.private.append(self.token)
                self.assertEqual(self.machine.call("POST", f"jobs/{job}/start", {}, self.token), (200, {"cancel": False}))
                clone = self.dir / f"clone-{name}"
                git = f"http://x:{self.token}@{self.server.address}/bob/{name}.git"
                self.git("clone", "-q", git, clone)
                self.assertEqual((self.as_job("GET", at(name)), self.as_job("POST", f"{at(name)}/issues", {"title": "x"})), (200, 201))
                happens(name, run)
                for where in (at(name), at(name).replace("bob", "acme")):
                    for method, path, body in [("GET", "", None), ("POST", "/issues", {"title": "x"}), ("POST", "/contents/new", {"content": "eA=="}),
                                               ("POST", "/actions/workflows/ci.yml/dispatches", {"ref": "main"}), ("POST", f"/statuses/{'1' * 40}", {"state": "success"})]:
                        self.assertEqual(self.as_job(method, where + path, body), 401, f"{method} {path}")
                self.assertEqual(self.as_job("GET", "user/repos"), 401)
                self.git("-C", clone, "push", "-q", git, "HEAD:refs/heads/late", ok=False)
                self.assertEqual(self.rows("SELECT count(*) FROM refs WHERE repository_id = ? AND name LIKE '%late'", repository), [(0,)])
                # What the machine says of the job still counts, and nothing else does.
                self.assertEqual(self.machine.call("POST", f"jobs/{job}/beat", {}, self.token), (200, {"cancel": True}))
                last = {"first": 0, "lines": [[int(time.time() * 1000), 0, "tidied up"]]}
                self.assertEqual(self.machine.call("POST", f"jobs/{job}/lines", last, self.token), (200, {"next": 1, "cancel": True}))
                self.assertEqual(self.machine.call("POST", f"jobs/{job}/finish", {"result": "failure", "lines": 1}, self.token)[0], 200)
                self.assertEqual(self.machine.call("POST", f"jobs/{job}/lines", {**last, "first": 1}, self.token)[0], 409)
                self.assertEqual(self.rows("SELECT state, result FROM jobs WHERE id = ?", job), [("done", "cancelled")])


class Life(Case):
    """Runs from a push to the last check, with a machine that is played here and a server that is killed between all steps."""

    def setUp(self):
        super().setUp()
        self.repository = self.with_actions()
        self.machine = self.runner()

    def crash(self):
        self.server.stop(signal.SIGKILL)
        self.server = self.serve()

    def job(self, given, what, body=None, want=200):
        status, answer = self.machine.call("POST", f"jobs/{given['id']}/{what}", body or {}, given["token"])
        self.assertEqual(status, want, answer)
        return answer

    def take(self):
        """The next job, once there is one."""
        given = self.until(lambda: self.machine.claim(want=None, wait=20), "no job came")
        self.private.append(given["token"])
        return given

    def do(self, given, result="success", outputs=None):
        self.assertEqual(self.job(given, "start"), {"cancel": False})
        self.job(given, "finish", {"result": result, "outputs": outputs or {}, "steps": [{"number": 0, "name": "make", "state": "done", "result": result}], "lines": 0})

    def propose(self, who="bob", branch="new", text=b"x"):
        """A merge request with a workflow of its own. Answers it."""
        repo = "bob/tool"
        if who != "bob":
            repo = f"{who}/tool"
            self.ask(who, "POST", f"{ONE}/forks", {}, 202)
        self.write("change", text, who, repo, new_branch=branch)
        return self.ask(who, "POST", f"{ONE}/pulls", {"title": "Change", "head": f"{who}:{branch}", "base": "main"}, 201)

    def checks(self, commit):
        return {s["context"]: s["status"] for s in self.ask("bob", "GET", f"{ONE}/commits/{commit}/status")["statuses"]}

    def run_of(self, event):
        """The newest run of this event: its number on the server, once it is there."""
        return self.until(lambda: self.rows("SELECT id FROM runs WHERE event = ? ORDER BY id DESC", event), f"no run for {event}")[0][0]

    def workflow(self, text=LIFE):
        self.write(".forgejo/workflows/ci.yml", text.encode())

    def test_rerun_failed_checks(self):
        self.admin("person", "set-password", "bob", "--password-stdin", stdin=accounts.PASSWORD)
        status, _, _ = self.raw(None, "POST", f"{OWN}/agents", {"name": "builder"}, Authorization=accounts.basic("bob"))
        self.assertEqual(status, 201)
        self.tokens["builder"] = self.admin("token", "create", "builder", "--name", "rerun", "--scopes", "write:repository,read:issue").strip()
        self.workflow(LIFE.replace("[push, pull_request]", "pull_request"))
        mr = self.propose()
        head = mr["head"]["sha"]
        build = self.take()
        number = build["github"]["run_number"]
        self.job(build, "start")
        self.job(build, "lines", {"first": 0, "lines": [[int(time.time() * 1000), 0, "build broke"]]})
        self.job(build, "finish", {"result": "failure", "steps": [{"number": 0, "name": "make", "state": "done", "result": "failure"}], "lines": 1})

        def ended():
            return self.rows("SELECT 1 FROM runs WHERE id = ? AND state = 'done'", build["github"]["run_id"])

        self.until(ended, "the failed build did not end the run")
        # Both checks failed, but the matrix never started. One request restarts the build and its dependants.
        checks = self.run_it("builder", "mr", "checks", mr["number"], code=3)
        self.assertEqual(checks.count(f"blood-source run again {number} --failed --repo bob/tool"), 1, checks)
        self.assertIn("build broke", self.run_it("builder", "run", "log", number, 0, "--tail", 50))
        self.run_it("builder", "run", "again", number, "--failed", code=5)
        self.ask("bob", "PUT", f"{ONE}/collaborators/builder", {"permission": "write"}, 204)
        self.run_it("builder", "run", "again", number, "--failed", "--repo", "bob/tool")
        self.crash()
        attempt = json.loads(self.run_it("builder", "run", "show", number, "--json"))
        self.assertEqual((attempt["attempt"], attempt["commit"]), (2, head))
        matrix = "CI / test (pull_request)"
        self.assertEqual(self.checks(head)[matrix], "pending")
        again = self.take()
        self.assertEqual((again["key"], again["github"]["triggering_actor"]), ("build", "builder"))
        self.do(again)
        self.do(self.take())
        self.assertEqual(self.checks(head)[matrix], "pending")
        failed = self.take()
        self.do(failed, "failure")
        self.until(ended, "the matrix did not finish")
        self.assertEqual(self.checks(head)[matrix], "failure")

        # gt takes the API id. This time only the failed entry needs a runner.
        env = {"HOME": str(self.dir), "PATH": os.environ["PATH"], "GITEA_INSTANCE_URL": f"http://{self.server.address}",
               "GITEA_TOKEN": self.tokens["bob"], "GITEA_CLI_NO_UPDATE_NOTIFIER": "1", "GITEA_CLI_NO_EXTENSIONS": "1"}
        subprocess.run([CLIENTS / "gt", "run", "rerun", str(attempt["id"]), "--failed", "--repo", "bob/tool"],
                       env=env, cwd=self.dir, check=True, timeout=30)
        last = self.take()
        self.assertEqual((last["key"], last["matrix"]), ("test", failed["matrix"]))
        self.do(last)
        self.until(ended, "the last attempt did not finish")
        final = json.loads(self.run_it("bob", "mr", "checks", mr["number"], "--json"))
        self.assertEqual(final["state"], "success", final)
        self.assertEqual(self.checks(head)[matrix], "success")

    def test_a_whole_life_between_kills(self):
        self.ask("bob", "PUT", f"{ONE}/actions/secrets/KEY", {"data": "a secret of bob"}, 201)
        self.private.append("a secret of bob")
        self.workflow(LIFE.replace("[push, pull_request]", "pull_request"))
        head = self.propose()["head"]["sha"]
        self.crash()
        run = self.run_of("pull_request")
        first = self.waiting_job(run)
        self.assertEqual(self.checks(head)["CI / build (pull_request)"], "pending")
        self.crash()

        # The machine asks, and never sees the answer.
        self.machine.number = str(uuid.uuid4())
        link = http.client.HTTPConnection(self.server.address, timeout=30)
        link.request("POST", f"{OWN}/runner/claim", json.dumps({"claim": self.machine.number, "free": 1}), {"Authorization": f"Bearer {self.machine.secret}"})
        self.until(lambda: self.rows("SELECT 1 FROM jobs WHERE id = ? AND state = 'running'", first), "nobody took the job")
        link.close()
        self.crash()
        self.runner("two").claim(want=204)
        lost = self.rows("SELECT token_hash FROM jobs WHERE id = ?", first)
        given = self.machine.claim(self.machine.number)
        self.private.append(given["token"])
        self.assertEqual((given["id"], given["key"], given["secrets"]["KEY"], given["needs"]), (first, "build", "a secret of bob", {}))
        self.assertEqual((given["github"]["event_name"], given["github"]["sha"], given["outputs"]), ("pull_request", head, {"version": "${{ steps.a.outputs.v }}"}))
        self.assertNotEqual(lost, self.rows("SELECT token_hash FROM jobs WHERE id = ?", first))
        self.crash()
        self.assertEqual(self.job(given, "start"), {"cancel": False})
        self.crash()
        # It has begun, so nobody gets it any more.
        self.machine.claim(self.machine.number, want=409)
        step = {"number": 0, "name": "make", "state": "running", "started_at": int(time.time() * 1000)}
        self.job(given, "steps", {"steps": [step]})
        self.crash()
        self.assertEqual(self.job(given, "beat"), {"cancel": False})
        self.assertEqual(self.raw(given["token"], "GET", f"/api/v1/{ONE}")[0], 200)
        self.assertEqual(self.checks(head)["CI / build (pull_request)"], "pending")
        end = {"result": "success", "outputs": {"version": "1.2"}, "steps": [{**step, "state": "done", "result": "success", "finished_at": step["started_at"] + 5}], "lines": 0}
        self.job(given, "finish", end)
        self.crash()
        self.job(given, "finish", end)
        self.assertEqual(self.job(given, "beat", want=409)["code"], "job-done")
        self.job(given, "finish", {**end, "result": "failure"}, want=409)
        self.assertEqual(self.raw(given["token"], "GET", f"/api/v1/{ONE}")[0], 401)

        # What needed it goes on, and knows what it said.
        for n in (1, 2):
            after = self.take()
            self.assertEqual((after["needs"]["build"]["outputs"], after["needs"]["build"]["result"], after["matrix"]), ({"version": "1.2"}, "success", {"x": n}))
            self.crash()
            self.do(after)
            self.crash()
        self.until(lambda: self.rows("SELECT 1 FROM runs WHERE id = ? AND state = 'done' AND result = 'success' AND attempt = 1", run), "the run does not end")
        self.assertEqual(self.checks(head), {"CI / build (pull_request)": "success", "CI / test (1) (pull_request)": "success", "CI / test (2) (pull_request)": "success"})
        self.assertEqual(self.rows("SELECT count(*), count(DISTINCT claim) FROM jobs"), [(3, 3)])

    def test_what_a_stranger_proposes(self):
        self.ask("bob", "PUT", f"{ONE}/actions/secrets/KEY", {"data": "a secret of bob"}, 201)
        self.ask("bob", "POST", f"{ONE}/actions/variables/V", {"value": "seen"}, 201)
        self.private.append("a secret of bob")
        self.workflow(LIFE.replace("[push, pull_request]", "pull_request"))
        head = self.propose("carol")["head"]["sha"]
        run = self.run_of("pull_request")
        self.assertEqual(self.ask("bob", "GET", f"{ONE}/actions/runs/{run}")["status"], "waiting")
        self.assertEqual(self.rows("SELECT count(*) FROM jobs"), [(0,)])
        self.machine.claim(want=204)
        self.crash()
        self.machine.claim(want=204)
        for who, want in [("carol", 403), (None, 401)]:
            self.ask(who, "POST", f"{ONE}/actions/runs/{run}/approve", want=want)
        [(number,)] = self.rows("SELECT number FROM runs WHERE id = ?", run)
        self.run_it("carol", "run", "approve", number, "--commit", head, code=5)
        self.run_it("bob", "run", "approve", number, "--commit", "0" * 40, code=6)
        self.assertEqual(self.rows("SELECT count(*) FROM jobs"), [(0,)])
        self.assertIn("approved", self.run_it("bob", "run", "approve", number, "--commit", head))
        self.crash()
        given = self.take()
        self.assertEqual(sorted(given["secrets"]), ["FORGEJO_TOKEN", "GITEA_TOKEN", "GITHUB_TOKEN"])
        self.assertNotIn("a secret of bob", json.dumps(given))
        self.assertEqual((given["vars"], given["github"]["sha"]), ({"V": "seen"}, head))
        self.assertTrue(given["cache"]["write"].startswith("outside/"), given["cache"])
        self.assertEqual(given["results_url"], "")
        as_job = lambda method, path, body=None: self.raw(given["token"], method, f"/api/v1/{ONE}{path}", body)[0]
        self.assertEqual(as_job("GET", ""), 200)
        for path, body in [("/contents/new", {"content": "eA=="}), ("/issues", {"title": "x"}), ("/branches", {"new_branch_name": "x"}), (f"/statuses/{head}", {"state": "success", "context": "x"}),
                           ("/actions/workflows/ci.yml/dispatches", {"ref": "main"}), (f"/actions/runs/{run}/cancel", None)]:
            self.assertEqual(as_job("POST", path, body), 403, path)
        self.do(given)
        self.do(self.take())
        self.do(self.take())
        self.until(lambda: set(self.checks(head).values()) == {"success"}, "the checks do not end")

        # Approved was that commit, and not what comes later.
        self.write("more", b"x", "carol", "carol/tool", branch="new")
        self.until(lambda: self.rows("SELECT 1 FROM runs WHERE id > ? AND approved_at IS NULL AND state = 'blocked'", run), "the second push does not wait")
        self.machine.claim(want=204)
        # Somebody looks at the second one while a third arrives. Whether the server has followed that already or not, nothing begins.
        [(second, number, seen)] = self.rows("SELECT id, number, commit_id FROM runs WHERE id > ? AND state = 'blocked'", run)
        self.write("again", b"x", "carol", "carol/tool", branch="new")
        self.run_it("bob", "run", "approve", number, "--commit", seen, "--trust", code=6)
        self.ask("bob", "POST", f"{ONE}/actions/runs/{second}/approve", want=409)
        self.assertEqual(self.rows("SELECT count(*) FROM runs WHERE id >= ? AND approved_at IS NOT NULL", second), [(0,)])
        self.assertEqual(self.rows("SELECT count(*) FROM action_trust"), [(0,)])
        self.machine.claim(want=204)


if __name__ == "__main__":
    accounts.main(__name__)
