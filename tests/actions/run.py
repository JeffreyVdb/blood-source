#!/usr/bin/env python3
"""Actions from outside: secrets and variables, who becomes a runner, what a job's token may do, and that no
secret shows up anywhere, and whole runs from a push to the last check, with a machine that is played by this test.

    tests/actions/run.py [binary] [name...]    the tests whose name contains one of the names

BLOOD_SOURCE_TEST_SECONDS    how long the server is killed again and again, 10 by default

The shapes are in tests/repos/shapes.json. Python's standard library and git only.
"""

import base64
import concurrent.futures
import hashlib
import http.client
import json
import os
import secrets
import signal
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from lfs import world as lfs  # noqa: E402
from lfs.pictures import png  # noqa: E402
from repos import run as repos  # noqa: E402

CLIENTS = accounts.ROOT / "build" / "clients"
SECONDS = float(os.environ.get("BLOOD_SOURCE_TEST_SECONDS", "10"))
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
        return r.stdout if code == 0 else r.stderr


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

    def test_variables(self):
        for home in (f"{ONE}/actions", "user/actions", "orgs/acme/actions"):
            self.ask("bob", "POST", f"{home}/variables/stage", {"value": "test"}, 201)
            self.ask("bob", "POST", f"{home}/variables/STAGE", {"value": "test"}, 409)
            self.ask("bob", "PUT", f"{home}/variables/NONE", {"value": "test"}, 404)
            self.assertEqual(self.ask("bob", "GET", f"{home}/variables/stage", shape="ActionVariable")["data"], "test")
            self.ask("bob", "PUT", f"{home}/variables/stage", {"value": "live", "name": "WHERE"}, 204)
            self.assertEqual([(v["name"], v["data"]) for v in self.ask("bob", "GET", f"{home}/variables", shape=["ActionVariable"])], [("WHERE", "live")])
            self.ask("bob", "DELETE", f"{home}/variables/WHERE", want=204)
            self.assertEqual(self.ask("bob", "GET", f"{home}/variables"), [])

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


class Commands(Case):
    def setUp(self):
        super().setUp()
        self.create(private=True)
        self.ask("bob", "POST", "orgs", {"username": "acme"}, 201)

    def test_secret(self):
        self.private.append("Tr0ub4dor-and-the-horse")
        run = lambda *words, **how: self.run_it("bob", "secret", *words, **how)
        self.assertIn("no secrets in bob/tool", run("list"))
        self.assertIn("KEY in bob/tool set", run("set", "KEY", "--description", "For the site", stdin=self.private[0] + "\n"))
        self.assertIn("For the site", run("list"))
        self.assertEqual([s["name"] for s in json.loads(run("list", "--json"))["items"]], ["KEY"])
        for where in (["--org", "acme"], ["--mine"]):
            self.assertIn("no secrets", run("list", *where))
            run("set", "KEY", *where, stdin="x")
            self.assertIn("KEY", run("list", *where))
        # The value cannot be an argument, and the token does not take its place on standard input.
        run("set", "KEY", "as-an-argument", code=2)
        run("set", "KEY", "--token-stdin", stdin="x", code=2)
        run("list", "--org", "acme", "--mine", code=2)
        run("set", "KEY", "--file", "nothing-there", code=2)
        run("set", "GITHUB_KEY", stdin="x", code=2)
        run("set", "KEY", stdin="", code=2)
        self.run_it("carol", "secret", "list", code=4)
        self.run_it("carol", "secret", "list", "--org", "acme", code=5)
        run("delete", "KEY")
        run("delete", "KEY", code=4)

    def test_variable(self):
        run = lambda *words, **how: self.run_it("bob", "variable", *words, **how)
        run("set", "STAGE", stdin="test\n")
        run("set", "STAGE", stdin="live\n")
        self.assertEqual(run("get", "STAGE"), "live\n")
        self.assertIn("live", run("list"))
        self.assertEqual(json.loads(run("get", "STAGE", "--json"))["data"], "live")
        run("set", "LINES", stdin="a\nb\n")
        self.assertEqual(json.loads(run("get", "LINES", "--json"))["data"], "a\nb\n")
        run("delete", "STAGE")
        run("get", "STAGE", code=4)

    def test_admin_runner(self):
        """The same with a server and without one."""
        def everything(number):
            self.assertIn(f"runner-{number}", self.admin("runner", "list"))
            row = json.loads(self.admin("runner", "list", "--json"))["runners"][0]
            self.assertEqual((row["name"], row["state"], row["whose"]), (f"runner-{number}", "waiting", None))
            self.assertIn("jobs of bob/tool", self.admin("runner", "approve", row["id"], "--for", "bob/tool"))
            self.assertEqual(json.loads(self.admin("runner", "list", "--json"))["runners"][0]["whose"], "bob/tool")
            self.refused("runner", "refuse", row["id"])
            self.refused("runner", "approve", 999)
            self.refused("runner", "code", "--for", "nobody")
            self.assertRegex(self.admin("runner", "code", "--for", "acme"), r"\Abs_code_[A-Za-z0-9_-]{43}\n\Z")
            self.assertIn("no runner any more", self.admin("runner", "remove", row["id"]))
            self.assertIn("no runners", self.admin("runner", "list"))
        self.assertIn("no runners", self.admin("runner", "list"))
        Machine(self, "runner-1").join()
        everything(1)
        Machine(self, "runner-2").join()
        self.server.stop()
        everything(2)


class RunCommands(Case):
    """`run` and `workflow` of the program, with a machine that is played here."""

    TEXT = """name: Deploy
on:
  workflow_dispatch:
    inputs: {target: {required: true}, note: {default: nothing}}
  schedule: [{cron: "5 4 * * *"}]
jobs:
  build:
    runs-on: ubuntu-latest
    steps: [{run: "echo ${{ inputs.target }} ${{ inputs.note }}"}]
  after:
    needs: build
    runs-on: nowhere
    steps: [{run: make}]
"""

    def setUp(self):
        super().setUp()
        self.with_actions()
        self.write(".forgejo/workflows/deploy.yml", self.TEXT.encode())
        self.until(lambda: self.rows("SELECT 1 FROM workflows"), "the workflow is not known")

    def test_from_the_start_to_the_end(self):
        run = lambda *words, **how: self.run_it("bob", "run", *words, **how)
        self.assertIn("no such runs", run("list"))
        listed = self.run_it("bob", "workflow", "list")
        for part in ("deploy.yml", "Deploy", "can be started", "5 4 * * *"):
            self.assertIn(part, listed)
        self.run_it("bob", "workflow", "off", "deploy.yml")
        self.assertIn("paused", self.run_it("bob", "workflow", "list"))
        run("start", "deploy.yml", "--input", "target=x", code=6)
        self.run_it("bob", "workflow", "on", "deploy.yml")
        run("start", "deploy.yml", "--input", "target", code=2)
        run("start", "deploy.yml", code=2)
        run("start", "missing.yml", "--input", "target=x", code=4)
        # The value is all after the first sign.
        self.assertIn("Run 1 started", run("start", "deploy.yml", "--input", "target=a=b", "--input", 'note="quoted"'))
        self.until(lambda: "no runner" in run("show", 1), "nobody says what it waits for")

        machine = self.runner()
        given = self.until(lambda: machine.claim(want=None), "no job came")
        self.private.append(given["token"])
        self.assertEqual(given["inputs"], {"target": "a=b", "note": '"quoted"'})
        report = lambda what, body, *more: self.assertEqual(machine.call("POST", f"jobs/{given['id']}/{what}", body, given["token"])[0], 200)
        report("start", {})
        lines = [[1_700_000_000_000 + n, 0, f"line {n}" if n else "\x1b[31mred"] for n in range(80)]
        status, _ = machine.call("POST", f"jobs/{given['id']}/lines", {"first": 0, "lines": lines}, given["token"])
        self.assertEqual(status, 200)
        report("finish", {"result": "failure", "steps": [{"number": 0, "name": "make", "state": "done", "result": "failure", "first_line": 0, "lines": 80}], "lines": 80, "summary": "# It broke"})
        shown = self.until(lambda: "\nfailure, " in (text := run("show", 1)) and text, "the run does not end")
        for part in ("failure", "step 0 (make) failed", "line 79", "Deploy"):
            self.assertIn(part, shown)
        self.assertEqual(json.loads(run("show", 1, "--json"))["jobs"][0]["failed_step"]["name"], "make")
        self.assertEqual([r["state"] for r in json.loads(run("list", "--json", "--state", "failure", "--workflow", "deploy.yml", "--by", "bob"))["items"]], ["failure"])
        self.assertIn("no such runs", run("list", "--state", "success"))
        run("list", "--state", "odd", code=2)
        self.assertEqual(run("log", 1, 0, "--tail", 1).split(" ", 1)[1], "line 79\n")
        self.assertEqual(len(run("log", 1, 0, "--search", "LINE 7").splitlines()), 11)
        self.assertNotIn("\x1b", run("log", 1, 0))
        run("log", 1, 99, code=4)

        self.assertIn("was asked to run again", run("again", 1, "--failed"))
        self.assertIn("attempt 2", run("show", 1))
        self.assertIn("was asked to stop", run("cancel", 1))
        self.until(lambda: "cancelled" in run("show", 1), "it does not stop")
        self.run_it("carol", "run", "cancel", 1, code=5)
        self.run_it("carol", "run", "delete", 1, code=5)
        self.ask("bob", "PATCH", ONE, {"private": True})
        for words in (["run", "show", 1], ["run", "list"], ["workflow", "list"], ["run", "log", 1, 0]):
            self.run_it("carol", *words, code=4)
        self.assertIn("deleted", run("delete", 1))
        run("show", 1, code=4)


class Runners(Case):
    def state(self, name):
        return next((r for r in self.ours("ada", "GET", "admin/runners") if r["name"] == name), None)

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

    def test_strangers_cannot_fill_the_list(self):
        for n in range(5):
            Machine(self, f"m{n}").join()
        self.assertEqual(Machine(self, "m5").join(want=409)["code"], "too-many")
        self.assertEqual(len(self.ours("ada", "GET", "admin/runners")), 5)
        # A code is for a machine that somebody expects.
        self.assertEqual(Machine(self, "m6").join(self.admin("runner", "code").strip())["state"], "approved")
        for body in ({"name": ""}, {"name": "x" * 101}, {"labels": ["a b"]}, {"labels": ["x"] * 21}, {"secret_hash": "00"}, {"secret_hash": "zz" * 32}, {"labels": "x"}):
            Machine(self, "m7").join(self.admin("runner", "code").strip(), want=422, **body)
        self.assertEqual(self.raw(None, "POST", f"{OWN}/runner/join", b"x" * 20_000)[0], 413)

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

    def test_made_before_its_machine(self):
        """Forgejo's way: the server makes the secret."""
        self.with_actions()
        made = self.ask("bob", "POST", f"{ONE}/actions/runners", {"name": "first", "description": "In the cellar"}, 201, "RegisterRunnerResponse")
        machine = Machine(self, "first")
        machine.secret = made["token"]
        self.private.append(made["token"])
        self.assertEqual(machine.join()["uuid"], made["uuid"])
        shown = self.ask("bob", "GET", f"{ONE}/actions/runners/{made['id']}")
        self.assertEqual((shown["description"], [one["name"] for one in shown["labels"]]), ("In the cellar", ["ubuntu-latest"]))

    def test_a_kill_loses_nothing_that_was_confirmed(self):
        """Secrets and runners that were confirmed are there and can be read, and nothing else is."""
        repository = self.with_actions()
        machine = self.runner()
        confirmed, tried, joined, rounds = {}, {}, [], 0
        end = time.monotonic() + SECONDS
        while time.monotonic() < end or rounds < 3:
            rounds += 1

            def work(n, rounds=rounds):
                name, value = f"S{rounds}_{n}", secrets.token_urlsafe(24)
                tried[name] = value
                try:
                    if self.raw("bob", "PUT", f"/api/v1/{ONE}/actions/secrets/{name}", {"data": value})[0] == 201:
                        confirmed[name] = value
                    other = Machine(self, f"{rounds}-{n}")
                    code = json.loads(self.raw("bob", "POST", f"/api/v1/{ONE}/actions/runners/registration-token")[1])["token"]
                    body = {"secret_hash": hashlib.sha256(other.secret.encode()).hexdigest(), "name": other.name, "labels": ["none"], "code": code}
                    if self.raw(None, "POST", f"{OWN}/runner/join", body)[0] == 200:
                        joined.append(other)
                except (OSError, http.client.HTTPException, ValueError):
                    pass
            with concurrent.futures.ThreadPoolExecutor(4) as pool:
                jobs = [pool.submit(work, n) for n in range(8)]
                concurrent.futures.wait(jobs, return_when=concurrent.futures.FIRST_COMPLETED)
                self.server.stop(signal.SIGKILL)
                for one in jobs:
                    one.result()
            self.server = self.serve()
        self.assertGreater(len(confirmed), 2)
        self.assertGreater(len(joined), 0)
        self.private += tried.values()
        self.add_run(repository)
        given = machine.claim()
        self.assertEqual(given["unreadable"], [])
        got = {k: v for k, v in given["secrets"].items() if k.startswith("S")}
        self.assertLessEqual(set(confirmed.items()), set(got.items()))
        self.assertLessEqual(set(got.items()), set(tried.items()))
        for other in joined:
            self.assertEqual(other.call("GET", "self")[1]["state"], "approved")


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

    def test_what_a_job_is_given(self):
        for home, value in [("user/actions", "of the account"), (f"{ONE}/actions", "of the repository")]:
            self.ask("bob", "PUT", f"{home}/secrets/BOTH", {"data": value}, 201)
            self.ask("bob", "POST", f"{home}/variables/BOTH", {"value": value}, 201)
        self.ask("bob", "PUT", "user/actions/secrets/MINE", {"data": "of the account"}, 201)
        self.ask("carol", "PUT", "user/actions/secrets/HERS", {"data": "of somebody else"}, 201)
        self.private += ["of the account", "of the repository"]
        given = self.claimed()
        self.assertRegex(given["token"], r"\Abs_job_[A-Za-z0-9_-]{43}\Z")
        token = given["token"]
        self.assertEqual(given["secrets"], {"BOTH": "of the repository", "MINE": "of the account", "GITHUB_TOKEN": token, "FORGEJO_TOKEN": token, "GITEA_TOKEN": token})
        self.assertEqual(given["vars"], {"BOTH": "of the repository"})
        self.assertEqual((given["github"]["event_name"], given["github"]["repository"], given["labels"]), ("workflow_dispatch", "bob/tool", ["ubuntu-latest"]))
        self.assertEqual(self.machine.headers["Cache-Control"], "no-store")
        # The answer may have been lost. The same claim gives the same job until it begins, with another token.
        again = self.machine.claim(self.machine.number)
        self.assertEqual(again["id"], self.job)
        self.assertNotEqual(again["token"], token)
        self.assertEqual(self.as_job("GET", ONE), 401)
        self.assertEqual(self.machine.call("POST", f"jobs/{self.job}/start", {}, again["token"]), (200, {"cancel": False}))
        self.machine.claim(self.machine.number, want=409)
        # Another machine does not get it by guessing the number of the claim.
        self.assertIn(self.runner("two").call("POST", "claim", {"claim": self.machine.number})[0], (404, 409))

    def test_from_the_claim_to_the_end(self):
        given = self.claimed()
        job = lambda what, body=None, token=None: self.machine.call("POST", f"jobs/{self.job}/{what}", body or {}, token or given["token"])
        self.assertEqual(job("start")[0], 200)
        self.assertEqual(self.ask("bob", "GET", f"{ONE}/actions/runs/{self.run_id}", shape="ActionRun")["status"], "in_progress")
        now = int(time.time() * 1000)
        step = {"number": 0, "name": "make", "state": "running", "started_at": now}
        self.assertEqual(job("steps", {"steps": [step]})[0], 200)
        jobs = self.ask("bob", "GET", f"{ONE}/actions/runs/{self.run_id}/jobs", shape="ActionJobsResponse")
        self.assertEqual([(j["id"], j["runner_name"], j["steps"][0]["name"]) for j in jobs["jobs"]], [(self.job, "one", "make")])

        # Only with the token of this job.
        _, other = self.add_run(self.repository)
        second = self.runner("two").claim()
        for token in (self.machine.secret, second["token"], self.tokens["bob"], "bs_job_" + "x" * 43):
            self.assertEqual(job("beat", token=token)[0], 401)
        self.assertEqual(second["id"], other)
        for bad in ({"steps": [{"number": -1, "state": "done"}]}, {"steps": [{"number": 1, "state": "odd"}]}, {"steps": 1}, {"steps": [{"number": n, "state": "done"} for n in range(1001)]}):
            self.assertEqual(job("steps", bad)[0], 422)

        # Each report has all annotations so far. Few of a step are kept, and no path that leads out of the repository.
        notes = [{"step": 0, "level": "warning", "title": "", "message": "é" * 5000, "path": "../x", "line": n} for n in range(60)]
        for _ in range(2):
            self.assertEqual(job("steps", {"steps": [step], "annotations": notes})[0], 200)
        self.assertEqual(self.rows("SELECT count(*), max(length(CAST(message AS BLOB))) <= 4100, max(path), max(line) FROM annotations"), [(50, 1, "", 49)])
        self.assertEqual(job("steps", {"steps": [step]})[0], 200)
        self.assertEqual(self.rows("SELECT count(*) FROM annotations"), [(50,)])

        lines = {"first": 0, "lines": [[now, 0, "one"], [now, 0, "two"]]}
        for _ in range(2):
            self.assertEqual(job("lines", lines), (200, {"next": 2, "cancel": False}))
        self.assertEqual(job("beat"), (200, {"cancel": False}))
        self.ask("bob", "POST", f"{ONE}/actions/runs/{self.run_id}/cancel")
        self.assertEqual(job("beat"), (200, {"cancel": True}))
        end = {"result": "cancelled", "reason": "", "summary": "", "annotations": [], "outputs": {"Version": "1.0", "empty": ""}, "steps": [{**step, "state": "done", "result": "cancelled", "finished_at": now}], "lines": 2}
        # Not before all lines are there.
        status, said = job("finish", {**end, "lines": 3})
        self.assertEqual((status, said["code"], said["values"]), (409, "log-gap", {"want": 2}))
        self.assertEqual(job("beat")[0], 200)
        self.assertEqual(job("finish", end)[0], 200)
        self.assertEqual(json.loads(self.database().execute("SELECT outputs FROM jobs WHERE id = ?", (self.job,)).fetchone()[0]), {"Version": "1.0", "empty": ""})
        # The answer may have been lost. After that, only this address knows the token.
        self.assertEqual(job("finish", end)[0], 200)
        self.assertEqual((job("beat")[0], job("beat")[1]["code"]), (409, "job-done"))
        self.assertEqual((job("lines", lines)[0], job("lines", lines)[1]["code"]), (409, "job-done"))
        self.assertEqual(self.rows("SELECT log_lines FROM jobs WHERE id = ?", self.job), [(2,)])
        shown = self.ours("bob", "GET", f"{ONE}/actions/jobs/{self.job}/lines")
        self.assertEqual(([one["text"] for one in shown["lines"]], shown["is_complete"]), (["one", "two"], True))

        # A job whose runner goes keeps the lines that it had.
        gone = lambda what, body: self.machine.call("POST", f"jobs/{other}/{what}", body, second["token"])
        self.assertEqual(gone("lines", lines)[0], 200)
        [(two,)] = self.rows("SELECT id FROM runners WHERE name = 'two'")
        self.ours("ada", "DELETE", f"admin/runners/{two}", want=204)
        self.assertIn(gone("lines", lines)[0], (401, 409))
        self.assertEqual(self.rows("SELECT state, reason, log_lines FROM jobs WHERE id = ?", other), [("done", "lost", 2)])
        self.assertEqual(self.as_job("GET", ONE), 401)
        # The run ends when the server has read that its last job did, a moment later.
        self.until(lambda: self.rows("SELECT count(*) FROM runs WHERE id = ? AND state = 'done'", self.run_id) == [(1,)], "the run did not end")
        run = self.ask("bob", "GET", f"{ONE}/actions/runs/{self.run_id}", shape="ActionRun")
        self.assertEqual((run["status"], run["conclusion"]), ("completed", "cancelled"))
        self.ask("bob", "GET", f"{ONE}/actions/runs", shape="ActionRunsResponse")
        self.ask("bob", "GET", f"{ONE}/actions/tasks", shape="ActionTaskResponse")
        self.ask("bob", "GET", "user/actions/runs", shape="ActionRunsResponse")

    def git(self, *words, ok=True):
        r = subprocess.run(["git", "-C", str(self.dir), *words], env={**repos.GIT, "GIT_TERMINAL_PROMPT": "0"}, capture_output=True, timeout=30)
        self.assertEqual(r.returncode == 0, ok, r.stderr)
        self.assertNotIn(self.token.encode(), r.stdout + r.stderr.replace(self.token.encode() + b"@", b""))

    def test_who_may_not_send_hears_it_before_the_body_is_there(self):
        """No body here is ever whole. An answer shows that nobody waits for the rest, or keeps it."""
        self.claimed()
        run = f"{OWN}/runner/jobs/{self.job}"
        piece = b"10000\r\n" + b" " * 65_536 + b"\r\n"

        def begins(method, path, length, token="x" * 43):
            """The status of a request whose body only begins: with its length, or in pieces without an end."""
            with socket.create_connection(self.server.address.rsplit(":", 1), timeout=30) as s:
                head = f"{method} {path} HTTP/1.1\r\nHost: a\r\nAuthorization: Bearer {token}\r\nContent-Type: application/json\r\n"
                s.sendall(f"{head}Content-Length: {length}\r\n\r\n".encode() + b" " * 65_536 if length else f"{head}Transfer-Encoding: chunked\r\n\r\n".encode() + piece * 17)
                return int(s.makefile("rb").readline().split()[1])

        for length in (3_000_000, None):
            for path in ("lines", "steps", "finish"):
                self.assertEqual(begins("POST", f"{run}/{path}", length), 401, f"{path} {length}")
            for query in ("", "&comp=block&blockid=MDA%3D", "&comp=blocklist"):
                self.assertEqual(begins("PUT", f"{OWN}/artifacts/1/content?sig={'x' * 43}{query}", length), 403, f"{query} {length}")
        # What is too long is refused while it comes, also from the machine itself.
        self.assertEqual(begins("POST", f"{run}/lines", 5_000_000, self.token), 413)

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

    def test_where_actions_are_off_there_is_nothing(self):
        self.claimed()
        self.ask("bob", "PATCH", ONE, {"has_actions": False})
        self.assertEqual(self.as_job("GET", ONE), 401)
        self.ask("bob", "GET", f"{ONE}/actions/runs/{self.run_id}", want=404)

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

    def test_what_is_not_there_yet(self):
        for path in (f"runs/{self.add_run(self.repository)[0]}/logs", "artifacts/1", "artifacts/1/zip"):
            self.ask("bob", "GET", f"{ONE}/actions/{path}", want=404)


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

    def do(self, given, result="success", outputs=None, lines=0):
        self.assertEqual(self.job(given, "start"), {"cancel": False})
        self.job(given, "finish", {"result": result, "outputs": outputs or {}, "steps": [{"number": 0, "name": "make", "state": "done", "result": result}], "lines": lines})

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

    def test_cancel_and_run_again(self):
        self.workflow(LIFE.replace("[push, pull_request]", "push"))
        run = self.run_of("push")
        given = self.take()
        self.job(given, "start")
        self.ask("bob", "POST", f"{ONE}/actions/runs/{run}/cancel")
        self.crash()
        self.assertEqual(self.job(given, "beat"), {"cancel": True})
        # Its steps failed because they were stopped.
        self.job(given, "finish", {"result": "failure", "lines": 0})
        done = lambda: self.rows("SELECT result, attempt FROM runs WHERE id = ? AND state = 'done'", run)
        self.assertEqual(self.until(done, "the run does not end"), [("cancelled", 1)])
        self.assertEqual(self.rows("SELECT count(*) FROM jobs WHERE state <> 'done'"), [(0,)])
        self.machine.claim(want=204)

        self.assertEqual(self.ask("bob", "POST", f"{ONE}/actions/runs/{run}/rerun", want=201)["run_attempt"], 2)
        self.crash()
        again = self.take()
        self.assertEqual((again["key"], again["github"]["run_attempt"]), ("build", "2"))
        self.assertNotEqual(again["id"], given["id"])
        self.assertEqual(self.raw(given["token"], "GET", f"/api/v1/{ONE}")[0], 401)
        self.job(again, "lines", {"first": 0, "lines": [[1000, 0, "built it"]]})
        self.do(again, outputs={"version": "2"}, lines=1)
        broken = self.take()
        self.job(broken, "start")
        self.job(broken, "finish", {"result": "failure", "lines": 0, "reason": "The image\nis not there", "summary": "x", "annotations": [
            {"step": 1, "level": "error", "title": "", "message": "expected ;", "path": "src/a.c", "line": 7}, {"step": 1, "level": "odd", "message": "x"}]})
        # The reason is a word that the server knows. A sentence is shown with the annotations.
        self.assertEqual(self.rows("SELECT reason FROM jobs WHERE id = ?", broken["id"]), [("",)])
        self.assertEqual(self.rows("SELECT job_id, step, level, message, path, line FROM annotations ORDER BY id"),
                         [(broken["id"], 0, "failure", "The image\nis not there", "", None), (broken["id"], 1, "failure", "expected ;", "src/a.c", 7)])
        self.assertEqual(self.rows("SELECT job_id, content FROM summaries"), [(broken["id"], "x")])
        self.assertEqual(self.until(done, "the run does not end"), [("failure", 2)])
        # Only what failed or was stopped runs again, and knows the outputs of what did not.
        self.ask("bob", "POST", f"{ONE}/actions/runs/{run}/rerun-failed-jobs", want=201)
        for _ in range(2):
            third = self.take()
            self.assertEqual((third["key"], third["needs"]["build"]["outputs"]), ("test", {"version": "2"}))
            self.do(third)
        self.assertEqual(self.until(done, "the run does not end"), [("success", 3)])
        jobs = self.ask("bob", "GET", f"{ONE}/actions/runs/{run}/jobs", shape="ActionJobsResponse")["jobs"]
        self.assertEqual([(j["conclusion"], j["steps"][0]["name"]) for j in jobs], [("success", "make")] * 3)
        # The first one was kept, and has the log that it wrote then.
        self.assertNotEqual(jobs[0]["id"], again["id"])
        self.assertIn(b"built it", self.raw("bob", "GET", f"/api/v1/{ONE}/actions/jobs/{jobs[0]['id']}/logs")[1])
        self.assertIn("built it", self.run_it("bob", "run", "log", 1, 0))
        self.assertIn("built it", self.run_it("bob", "run", "log", 1, 0, "--search", "built", "--tail", 1))
        ended = [self.ask("bob", "GET", f"{ONE}/actions/runs/{run}/attempts/{n}") for n in (1, 2, 3)]
        self.assertEqual([(r["run_attempt"], r["status"], r["conclusion"]) for r in ended], [(1, "completed", "cancelled"), (2, "completed", "failure"), (3, "completed", "success")])
        self.ask("bob", "GET", f"{ONE}/actions/runs/{run}/attempts/4", want=404)

    def test_a_search_goes_through_a_long_log_in_parts(self):
        """The log has more than one request reads. The answer says where it stopped, and the command goes on by itself."""
        self.workflow("name: CI\non: push\njobs: {a: {runs-on: ubuntu-latest, steps: [{run: make}]}}\n")
        self.run_of("push")
        given = self.take()
        self.job(given, "start")
        # 86 MiB: one line to find in each of 24 batches.
        for n in range(24):
            self.job(given, "lines", {"first": n * 61, "lines": [[1000, 0, f"hit {n}"], *([[1000, 0, "y" * 62_000]] * 60)]})
        self.job(given, "finish", {"result": "success", "lines": 24 * 61, "steps": [{"number": 0, "name": "make", "state": "done", "result": "success", "first_line": 0, "lines": 24 * 61}]})
        all_ = [f"hit {n}" for n in range(24)]
        found = lambda text: [line.split("Z ", 1)[1] for line in text.splitlines() if not line.startswith("[")]
        address = f"/api/v1/{ONE}/actions/jobs/{given['id']}/logs"

        read = lambda query: (lambda status, text, headers: (status, text.decode(), headers))(*self.raw("bob", "GET", f"{address}?{query}"))
        for more, after in (("", False), ("&tail=100", True)):
            status, text, headers = read(f"q=hit{more}")
            self.assertEqual(status, 200)
            part = found(text)
            self.assertTrue(10 < len(part) < 24, part)
            self.assertEqual(part, all_[-len(part):] if after else all_[:len(part)])
            self.assertRegex(text.splitlines()[0 if after else -1], r"^\[Lines .* were not searched\. .*\]$")
            self.assertIn('rel="next"', headers["Link"])
            following = headers["Link"].split(">")[0].split("?")[1]
            rest = read(following)
            self.assertEqual(sorted(found(rest[1]) + part), sorted(all_))
            self.assertNotIn("Link", rest[2])
        # The last ones are there without reading the rest, and JSON has no words of ours.
        status, text, headers = read("q=hit&tail=2")
        self.assertEqual((found(text), text.count("["), headers.get("Link")), (all_[-2:], 0, None))
        status, text, headers = read("q=nothing&format=ndjson")
        self.assertEqual((status, text), (200, ""))
        self.assertIn('rel="next"', headers["Link"])
        # The page asks in the same way.
        first = self.ours("bob", "GET", f"{ONE}/actions/jobs/{given['id']}/lines?q=nothing")
        self.assertEqual((first["lines"], first["is_complete"]), ([], False))
        self.assertTrue(61 * 10 < first["next"] < 61 * 24, first["next"])

        self.assertEqual(found(self.run_it("bob", "run", "log", 1, 0, "--search", "HIT")), all_)
        self.assertEqual(found(self.run_it("bob", "run", "log", 1, 0, "--search", "hit", "--tail", 20)), all_[-20:])
        self.assertEqual(self.run_it("bob", "run", "log", 1, 0, "--search", "nothing"), "")

    def test_a_job_far_down_the_list_runs_again(self):
        """One of more jobs than a page has: the answer is the new one, and an attempt without any job that failed is what it was."""
        many = "name: CI\non: push\njobs:\n  a:\n    runs-on: ubuntu-latest\n    if: %s\n    strategy: {matrix: {x: [" + ", ".join(map(str, range(60))) + "]}}\n    steps: [{run: make}]\n"
        many += many[many.index("  a:"):].replace("  a:", "  b:")
        self.workflow(many % (("true",) * 2))
        run = self.run_of("push")
        self.until(lambda: self.rows("SELECT count(*) FROM jobs") == [(120,)], "there are not all jobs")
        self.ask("bob", "POST", f"{ONE}/actions/runs/{run}/cancel")
        self.until(lambda: self.rows("SELECT 1 FROM runs WHERE id = ? AND state = 'done'", run), "the run does not end")
        [(job, name)] = self.rows("SELECT id, name FROM jobs WHERE place = 117")
        new = self.ask("bob", "POST", f"{ONE}/actions/runs/{run}/jobs/{job}/rerun", want=201)
        self.assertGreater(new["id"], job)
        self.assertEqual((new["name"], new["run_attempt"], self.rows("SELECT count(*) FROM jobs WHERE attempt = 2 AND state <> 'done'")), (name, 2, [(1,)]))

        # A run in short names 100 jobs, and the others can be chosen all the same.
        [(number,)] = self.rows("SELECT number FROM runs WHERE id = ?", run)
        self.run_it("bob", "run", "cancel", number)
        self.until(lambda: self.rows("SELECT 1 FROM runs WHERE id = ? AND state = 'done'", run), "the run does not end")
        self.assertNotIn(116, [j["place"] for j in json.loads(self.run_it("bob", "run", "show", number, "--json"))["jobs"]])
        self.assertIn("20 are not here: 20 cancelled", self.run_it("bob", "run", "show", number))
        self.assertIn("was asked to run again", self.run_it("bob", "run", "again", number, "--job", 116))
        self.assertEqual(self.rows("SELECT place FROM jobs WHERE attempt = 3 AND state <> 'done'"), [(116,)])
        self.assertIn(f"run show {number}", self.run_it("bob", "run", "again", number, "--job", 120, code=4))

        self.write(".forgejo/workflows/none.yml", (many % (("false",) * 2)).encode())
        [(last,)] = self.until(lambda: self.rows("SELECT id FROM runs WHERE path LIKE '%/none.yml' AND state = 'done'"), "the run does not end")
        self.ask("bob", "POST", f"{ONE}/actions/runs/{last}/rerun", want=201)
        self.assertEqual(self.ask("bob", "GET", f"{ONE}/actions/runs/{last}/attempts/1")["conclusion"], "skipped")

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

    def test_a_runner_that_waits(self):
        """`wait` ends as soon as there is a job, and those who wait keep nobody else waiting."""
        self.server.stop()
        self.server = self.serve(BLOOD_SOURCE_HTTP_WORKERS="2")
        machines = [self.machine, self.runner("two"), self.runner("three")]
        with concurrent.futures.ThreadPoolExecutor(3) as pool:
            def waits(machine, seconds, turns=1):
                """A job, or nothing after as long as was said. An answer at once means that somebody else had the place."""
                while turns:
                    began = time.monotonic()
                    if given := machine.claim(want=None, wait=seconds):
                        return given
                    if time.monotonic() - began > seconds * 0.8:
                        turns -= 1
                    time.sleep(0.02)

            # Nothing shows that somebody waits, except that the same machine gets no second place.
            def is_waiting(machine):
                time.sleep(0.1)
                began = time.monotonic()
                machine.claim(want=204, wait=1)
                return time.monotonic() - began < 0.8
            first = pool.submit(waits, machines[0], 20, 4)
            self.until(lambda: is_waiting(machines[0]), "the first does not wait")
            second = pool.submit(waits, machines[1], 5)
            self.until(lambda: is_waiting(machines[1]), "the second does not wait")
            third = pool.submit(waits, machines[2], 5)
            self.until(lambda: is_waiting(machines[2]), "the third does not wait")
            # More wait than there are threads for pages. All the same, a page has its answer at once.
            began = time.monotonic()
            self.assertEqual(self.ours("ada", "GET", "user/runners"), [])
            self.assertLess(time.monotonic() - began, 4)
            self.assertIsNone(second.result(40))
            self.assertIsNone(third.result(40))
            began = time.monotonic()
            _, job = self.add_run(self.repository)
            self.assertEqual(first.result(90)["id"], job)
            self.assertLess(time.monotonic() - began, 15)
            # A server that stops does not wait for them.
            last = pool.submit(waits, machines[0], 25)
            self.until(lambda: is_waiting(machines[0]), "the last does not wait")
            began = time.monotonic()
            self.server.stop()
            self.assertLess(time.monotonic() - began, 15)
            self.assertRaises((OSError, http.client.HTTPException), last.result, 40)

    def test_what_a_job_starts(self):
        text = "name: Loop\non: [push, workflow_dispatch]\npermissions: write-all\nconcurrency: {group: \"${{ github.run_id }}\"}\njobs:\n  go:\n    runs-on: ubuntu-latest\n    steps: [{run: x}]\n"
        self.workflow(text)
        given = self.take()
        head = given["github"]["sha"]
        as_job = lambda path, body: self.raw(given["token"], "POST", f"/api/v1/{ONE}/{path}", body)
        # It reports checks of its own, and none of those that the server writes.
        self.assertEqual(as_job(f"statuses/{head}", {"state": "success", "context": "size"})[0], 201)
        self.assertEqual(as_job(f"statuses/{head}", {"state": "success", "context": "Loop / go (push)"})[0], 403)
        # What it pushes starts nothing. Otherwise workflows could start each other for ever.
        self.assertEqual(as_job("contents/by-a-job", {"content": "eA=="})[0], 201)
        self.until(lambda: self.rows("SELECT 1 FROM event_consumers WHERE name = 'actions' AND position >= (SELECT max(id) FROM events WHERE kind = 'push')"), "the push is not read")
        self.assertEqual(self.rows("SELECT count(*) FROM runs"), [(1,)])
        # By hand it can, eight times in a row.
        for depth in range(1, 10):
            status, answer, _ = as_job("actions/workflows/ci.yml/dispatches", {"ref": "main"})
            self.assertEqual(status, 204 if depth < 9 else 403, answer)
            self.do(given)
            if depth < 9:
                given = self.take()
                self.assertEqual(self.rows("SELECT max(depth) FROM runs"), [(depth,)])
        self.assertEqual(json.loads(answer)["code"], "runs-too-deep")

    def test_a_release(self):
        """Publishing one starts a run at its tag, and the job adds the files. Of a draft nobody hears, neither here nor with a token that only reads."""
        self.workflow("name: Files\non: {release: {types: [published]}}\npermissions: {contents: write}\njobs:\n  build:\n    runs-on: ubuntu-latest\n    steps: [{run: make}]\n")
        read = lambda: self.until(lambda: self.rows("SELECT 1 FROM event_consumers WHERE name = 'actions' AND position >= (SELECT max(id) FROM events)"), "the events are not read")
        releases = f"{ONE}/releases"
        draft = self.ask("bob", "POST", releases, {"tag_name": "v1", "name": "One", "draft": True}, 201)["id"]
        read()
        self.assertEqual(self.rows("SELECT count(*) FROM runs"), [(0,)])
        self.ask("bob", "PATCH", f"{releases}/{draft}", {"draft": False, "body": "News"})
        given = self.take()
        told = given["github"]
        self.assertEqual((told["event_name"], told["ref"], told["ref_name"], told["event"]["action"], told["event"]["release"]["tag_name"]), ("release", "refs/tags/v1", "v1", "published", "v1"))
        as_job = lambda method, path, body=None, **more: self.raw(given["token"], method, f"/api/v1/{path}", body, **more)
        self.assertEqual(as_job("POST", f"{releases}/{draft}/assets?name=tool.bin", b"made", Content_Type="application/octet-stream")[0], 201)
        self.assertEqual([a["name"] for a in self.ask("carol", "GET", f"{releases}/latest")["assets"]], ["tool.bin"])
        # What a job publishes starts no other one, and neither does a change of the notes, which this workflow did not ask for.
        self.assertEqual(as_job("POST", releases, {"tag_name": "nightly", "prerelease": True})[0], 201)
        self.ask("bob", "PATCH", f"{releases}/{draft}", {"body": "Other news"})
        hidden = self.ask("bob", "POST", releases, {"tag_name": "v2", "draft": True}, 201)["id"]
        self.assertEqual(as_job("GET", f"{releases}/{hidden}")[0], 200)
        self.do(given)
        read()
        self.assertEqual(self.rows("SELECT count(*) FROM runs"), [(1,)])

        self.write(".forgejo/workflows/less.yml", b"on: workflow_dispatch\npermissions: {contents: read}\njobs: {build: {runs-on: ubuntu-latest, steps: [{run: make}]}}\n")
        self.until(lambda: self.rows("SELECT 1 FROM workflows WHERE path LIKE '%less.yml'"), "the workflow is not known")
        self.ask("bob", "POST", f"{ONE}/actions/workflows/less.yml/dispatches", {"ref": "main"}, 204)
        given = self.take()
        self.assertEqual(as_job("GET", f"{releases}/{draft}")[0], 200)
        self.assertEqual(as_job("GET", f"{releases}/{hidden}")[0], 404)
        self.assertNotIn(b"v2", as_job("GET", releases)[1])
        self.assertEqual(as_job("POST", releases, {"tag_name": "v3"})[0], 403)
        self.assertEqual(as_job("DELETE", f"{releases}/{draft}")[0], 403)
        self.assertIn(as_job("POST", f"{releases}/{hidden}/assets?name=x", b"x", Content_Type="application/octet-stream")[0], (403, 404))

    def test_no_check_of_actions_without_its_run(self):
        """A protected branch asks for a check of Actions. Only the run can give it, also where the run was never made."""
        self.workflow(LIFE.replace("[push, pull_request]", "[push, pull_request]").replace("name: CI", "name: Checks").replace("needs: build\n", "needs: [build]\n"))
        given = self.take()
        self.ask("bob", "POST", f"{ONE}/branch_protections", {"rule_name": "main", "enable_status_check": True, "status_check_contexts": ["Checks / build (pull_request)", "Checks / *"]}, 201)
        self.write("change", b"x", "bob", "bob/tool", new_branch="new", message="Change [skip ci]")
        proposed = self.ask("bob", "POST", f"{ONE}/pulls", {"title": "Change", "head": "new", "base": "main"}, 201)
        head = proposed["head"]["sha"]
        names = ["Checks / build (pull_request)", "checks / Build (pull_request)", "Checks / build ( pull_request )", "Checks / other", "Other (push)"]
        for who in (given["token"], "bob", "ada"):
            for name in names:
                status, text, _ = self.raw(who, "POST", f"/api/v1/{ONE}/statuses/{head}", {"state": "success", "context": name})
                self.assertEqual((status, json.loads(text)["code"]), (403, "check-of-server"), f"{who} {name}")
            for name in ["Checks\u200b / build (pull_request)", "Checks / build (pull_request)\ufe0f", "Checks\u00a0/ build", "a\u001bb", "a\u202eb"]:
                self.assertEqual(self.raw(who, "POST", f"/api/v1/{ONE}/statuses/{head}", {"state": "success", "context": name})[0], 422, ascii(name))
        # Checks of others have their own names.
        self.ask("bob", "POST", f"{ONE}/statuses/{head}", {"state": "success", "context": "size"}, 201)
        # As if somebody had reported it before the server kept these names.
        self.database().execute("INSERT INTO commit_statuses (repository_id, commit_id, context, state, creator_id, created_at) SELECT ?, ?, ?, 'success', id, 1 FROM accounts WHERE name = 'bob'",
                                (self.repository, head, names[0]))
        self.assertEqual(self.raw("bob", "POST", f"/api/v1/{ONE}/pulls/{proposed['number']}/merge", {"Do": "merge"})[0], 405)
        self.assertEqual(self.rows("SELECT count(*) FROM runs WHERE event = 'pull_request'"), [(0,)])

    def test_one_owner_cannot_take_all_places_that_wait(self):
        """The places for machines that wait: a quarter for one owner, however many machines and organisations."""
        code = lambda home: self.ask("carol", "POST", f"{home}/actions/runners/registration-token")["token"]
        homes = ["user"]
        for n in range(3):
            self.ask("carol", "POST", "orgs", {"username": f"of-carol-{n}"}, 201)
            homes.append(f"orgs/of-carol-{n}")
        machines = []
        for n in range(20):
            machines.append(Machine(self, f"m{n}", labels=("other",)))
            machines[-1].join(code(homes[n % len(homes)]))
        run, _ = self.add_run(self.repository, labels=["later"])
        self.ask("bob", "POST", f"{ONE}/actions/runs/{run}/cancel")
        late = self.runner("late", labels=("later",))
        with concurrent.futures.ThreadPoolExecutor(21) as pool:
            all_ = [pool.submit(m.claim, want=204, wait=15) for m in machines]
            # Those without a place hear it at once. Of at most 32 places one owner has 8, and fewer on a machine with fewer threads.
            self.until(lambda: sum(not f.done() for f in all_) <= 8, "too many of one owner wait", 14)
            self.assertTrue(any(not f.done() for f in all_), "nobody waits")
            # Somebody else has a place: it hears of a job that comes only now, instead of a no.
            other = pool.submit(late.claim, wait=40)
            # It may have the job before anybody else can see that it is there.
            file = self.rows("SELECT path FROM runs WHERE id = (SELECT max(id) FROM runs)")[0][0].rsplit("/", 1)[1]
            self.ask("bob", "POST", f"{ONE}/actions/workflows/{file}/dispatches", {"ref": "main"}, 204)
            given = other.result(60)
            self.assertEqual(self.rows("SELECT max(id) FROM jobs"), [(given["id"],)])
            for f in all_:
                f.result(60)

    def test_no_job_is_done_twice_whenever_the_server_dies(self):
        """Machines work as the real one does: they write down what they are about to do, and ask again until they have an answer."""
        # Otherwise one that fails cancels the other, whatever that says.
        self.workflow(LIFE.replace("[push, pull_request]", "push").replace("strategy: {", "strategy: {fail-fast: false, "))
        machines, stop, failed, said, begun, wrong = [self.machine, self.runner("two"), self.runner("three")], threading.Event(), threading.Event(), {}, [], []

        def insist(machine, method, path, body, token=None):
            # What was begun is still said after `stop`. Nobody waits for a server that does not come back, or for a test that failed.
            end = time.monotonic() + 60
            while time.monotonic() < end and not failed.is_set():
                try:
                    status, answer = machine.call(method, path, body, token)
                    if status < 500:
                        return status, answer
                except (OSError, http.client.HTTPException, ValueError):
                    pass
                time.sleep(0.01)
            raise TimeoutError(f"no answer to {path}")

        def work(machine):
            while not stop.is_set():
                status, given = insist(machine, "POST", "claim", {"claim": str(uuid.uuid4()), "free": 1, "wait": 1})
                if status != 200:
                    if status != 204:
                        wrong.append((status, given))
                    continue
                begun.append(given["id"])
                result = "success" if given["id"] % 5 else "failure"
                for what, body in [("start", {}), ("steps", {"steps": [{"number": 0, "name": "make", "state": "running"}]}),
                                   ("finish", {"result": result, "outputs": {"v": str(given["id"])}, "lines": 0})]:
                    answer = insist(machine, "POST", f"jobs/{given['id']}/{what}", body, given["token"])
                    if answer[0] != 200:
                        wrong.append((what, answer))
                said[given["id"]] = result

        pushes, kills, end = 1, 0, time.monotonic() + SECONDS
        with concurrent.futures.ThreadPoolExecutor(3) as pool:
            workers = [pool.submit(work, m) for m in machines]
            try:
                while time.monotonic() < end or kills < 3:
                    self.write(f"file-{pushes}", b"x")
                    pushes += 1
                    time.sleep(secrets.randbelow(200) / 1000)
                    self.crash()
                    kills += 1
                self.until(lambda: self.rows("SELECT count(*) = ? AND min(state = 'done') FROM runs", pushes) == [(1,)], "the runs do not end", 90)
            except BaseException:
                failed.set()
                raise
            finally:
                stop.set()
            for w in workers:
                w.result(60)
        self.assertEqual(wrong, [])
        self.assertEqual(len(begun), len(set(begun)))
        rows = self.rows("SELECT id, result, json_extract(outputs, '$.v') FROM jobs WHERE claim IS NOT NULL")
        self.assertEqual({r[0]: r[1] for r in rows}, said)
        self.assertEqual([r for r in rows if r[2] != str(r[0])], [])
        self.assertEqual(self.rows("SELECT count(*) FROM jobs WHERE result NOT IN ('success', 'failure', 'skipped', 'cancelled') OR reason = 'lost'"), [(0,)])


class Clients(Case):
    """Gitea's gt and Forgejo's fj at runs, jobs and runners. tests/clients has what they do with secrets and variables."""

    fetching, why = threading.Lock(), None
    # gt looks for the file itself before it starts one, and not where Forgejo has them.
    PLACE = ".gitea/workflows"

    def setUp(self):
        with Clients.fetching:
            if Clients.why is None:
                Clients.why = ""
                if not all((CLIENTS / name).is_file() for name in ("fj", "gt")):
                    r = subprocess.run([str(accounts.ROOT / "scripts" / "fetch-clients")], capture_output=True, encoding="utf-8", timeout=600)
                    Clients.why = "" if r.returncode == 0 else r.stderr.strip() or "scripts/fetch-clients failed"
        if Clients.why and os.environ.get("CI"):
            self.fail(Clients.why)
        if Clients.why:
            self.skipTest(Clients.why)
        super().setUp()
        self.repository = self.with_actions()

    def client(self, name, *words, code=0):
        home = self.dir / "home"
        settings = {"HOME": str(home), "PATH": os.environ["PATH"], "NO_COLOR": "1", "TERM": "dumb", "TZ": "UTC", "GITEA_TOKEN": self.tokens["bob"],
                    "GITEA_INSTANCE_URL": f"http://{self.server.address}", "GITEA_CLI_CONFIG_DIR": str(home / "gt"), "GITEA_CLI_NO_UPDATE_NOTIFIER": "1", "GITEA_CLI_NO_EXTENSIONS": "1"}
        first = [] if name == "gt" else ["--host", f"http://{self.server.address}", "--style", "minimal"]
        r = subprocess.run([str(CLIENTS / name), *first, *map(str, words)], env=settings, cwd=self.dir, stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, code, f"{name} {words}: {r.stdout}{r.stderr}")
        return r.stdout + r.stderr

    def test_runs_and_runners(self):
        gt = lambda *words, **how: self.client("gt", *words, "--repo", "bob/tool", **how)
        self.client("fj", "auth", "add-token", self.tokens["bob"])
        run, job = self.add_run(self.repository)
        machine = self.runner()
        given = machine.claim()
        report = lambda what, body: self.assertEqual(machine.call("POST", f"jobs/{job}/{what}", body, given["token"])[0], 200)
        now = int(time.time() * 1000)
        report("start", {})
        report("steps", {"steps": [{"number": 0, "name": "make", "state": "running", "started_at": now}]})
        self.assertIn("A change", gt("run", "list"))
        self.assertIn("A change", gt("run", "list", "--status", "in_progress"))
        self.assertNotIn("A change", gt("run", "list", "--status", "success"))
        self.assertIn("build", gt("run", "view", run))
        self.assertIn("build", gt("run", "jobs", run))
        ended = lambda: self.until(lambda: self.rows("SELECT 1 FROM runs WHERE id = ? AND state = 'done'", run), "the run does not end")
        report("finish", {"result": "failure", "steps": [{"number": 0, "name": "make", "state": "done", "result": "failure", "started_at": now, "finished_at": now + 5}]})
        ended()
        self.assertIn("make", gt("run", "view", run, "--json", "jobs"))
        gt("run", "view", run, "--exit-status", code=5)
        gt("run", "watch", run, code=5)
        self.assertIn("A change", self.client("fj", "actions", "--repo", "bob/tool", "tasks"))
        # By hand, and again.
        self.workflow = self.rows("SELECT path FROM workflows")[0][0].rsplit("/", 1)[1]
        self.assertIn("CI", gt("workflow", "list"))
        gt("workflow", "disable", self.workflow)
        gt("workflow", "run", self.workflow, code=1)
        gt("workflow", "enable", self.workflow)
        gt("workflow", "run", self.workflow)
        self.client("fj", "actions", "--repo", "bob/tool", "dispatch", self.workflow, "main")
        gt("run", "rerun", run)
        self.assertEqual(self.rows("SELECT number, event, attempt, state FROM runs ORDER BY number"), [(1, "workflow_dispatch", 2, "waiting"), (2, "workflow_dispatch", 1, "waiting"), (3, "workflow_dispatch", 1, "waiting")])
        waiting, _ = self.add_run(self.repository, labels=["none"])
        gt("run", "cancel", waiting)
        self.until(lambda: self.ask("bob", "GET", f"{ONE}/actions/runs/{waiting}")["conclusion"] == "cancelled", "the run does not end")
        self.until(lambda: self.rows("SELECT position >= (SELECT max(id) FROM events) FROM event_consumers WHERE name = 'actions'") == [(1,)], "nobody reads the events")
        gt("run", "delete", waiting, "--yes")
        self.ask("bob", "GET", f"{ONE}/actions/runs/{waiting}", want=404)

        own = Machine(self, "own")
        code = gt("runner", "token").strip()
        self.private.append(code)
        own.join(code)
        self.assertIn("own", gt("runner", "list"))
        number = self.ours("bob", "GET", f"{ONE}/runners")[0]["id"]
        self.assertIn("own", gt("runner", "view", number))
        gt("runner", "disable", number)
        self.assertTrue(own.call("GET", "self")[1]["is_paused"])
        gt("runner", "enable", number)
        self.assertFalse(own.call("GET", "self")[1]["is_paused"])
        gt("runner", "delete", number, "--yes")
        self.assertEqual(own.call("GET", "self")[0], 401)


if __name__ == "__main__":
    accounts.main(__name__)
