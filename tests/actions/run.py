#!/usr/bin/env python3
"""Actions from outside: secrets and variables, who becomes a runner, what a job's token may do, and that no
secret shows up anywhere, with a machine that is played by this test.

    tests/actions/run.py [binary] [name...]    the tests whose name contains one of the names

BLOOD_SOURCE_TEST_SECONDS    how long the server is killed again and again, 10 by default

The shapes are in tests/repos/shapes.json. Python's standard library and git only.
"""

import concurrent.futures
import hashlib
import http.client
import json
import os
import secrets
import signal
import sqlite3
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from repos import run as repos  # noqa: E402

CLIENTS = accounts.ROOT / "build" / "clients"
SECONDS = float(os.environ.get("BLOOD_SOURCE_TEST_SECONDS", "10"))
OWN = "/api/blood-source/v1"
ONE = "repos/bob/tool"
WORKFLOW = "on: push\njobs:\n  build:\n    runs-on: ubuntu-latest\n    steps:\n      - run: make\n"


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
        self.test.assertEqual(status, want, given)
        return given


class Case(repos.Case):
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

    def add_run(self, repository, outside=False, approved=True, permissions=None, labels=("ubuntu-latest",)):
        """A run with one job, as the engine writes them. Answers their numbers."""
        db = self.database()
        now = int(time.time() * 1000)
        owner, bob = db.execute("SELECT owner_id, (SELECT id FROM accounts WHERE name = 'bob') FROM repositories WHERE id = ?", (repository,)).fetchone()
        number = db.execute("SELECT COALESCE(max(number), 0) + 1 FROM runs WHERE repository_id = ?", (repository,)).fetchone()[0]
        commit = "1" * 40
        run = db.execute(
            "INSERT INTO runs (repository_id, number, path, name, title, content, workflow_commit, event, payload, commit_id, ref, actor_id, is_outside, approved_at, state, created_at)"
            " VALUES (?, ?, '.forgejo/workflows/ci.yml', 'CI', 'A change', ?, ?, 'push', '{\"after\":\"x\"}', ?, 'refs/heads/main', ?, ?, ?, ?, ?)",
            (repository, number, WORKFLOW, commit, commit, bob, outside, now if approved else None, "waiting" if approved else "blocked", now)).lastrowid
        job = db.execute(
            "INSERT INTO jobs (run_id, repository_id, owner_id, attempt, key, name, labels, state, may_write, permissions, timeout_ms, ready_at)"
            " VALUES (?, ?, ?, 1, 'build', 'build', ?, ?, ?, ?, 3600000, ?)",
            (run, repository, owner, json.dumps(list(labels)), "waiting" if approved else "blocked", not outside, json.dumps(permissions), now)).lastrowid
        return run, job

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
        self.assertEqual((given["github"]["event"], given["labels"]), ({"after": "x"}, ["ubuntu-latest"]))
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

        self.assertEqual(job("beat"), (200, {"cancel": False}))
        self.ask("bob", "POST", f"{ONE}/actions/runs/{self.run_id}/cancel")
        self.assertEqual(job("beat"), (200, {"cancel": True}))
        end = {"result": "cancelled", "reason": "", "summary": "", "annotations": [], "outputs": {"Version": "1.0", "empty": ""}, "steps": [{**step, "state": "done", "result": "cancelled", "finished_at": now}], "lines": 0}
        self.assertEqual(job("finish", end)[0], 200)
        self.assertEqual(json.loads(self.database().execute("SELECT outputs FROM jobs WHERE id = ?", (self.job,)).fetchone()[0]), {"Version": "1.0", "empty": ""})
        # The answer may have been lost. After that, only this address knows the token.
        self.assertEqual(job("finish", end)[0], 200)
        self.assertEqual((job("beat")[0], job("beat")[1]["code"]), (409, "job-done"))
        self.assertEqual(self.as_job("GET", ONE), 401)
        run = self.ask("bob", "GET", f"{ONE}/actions/runs/{self.run_id}", shape="ActionRun")
        self.assertEqual((run["status"], run["conclusion"]), ("completed", "cancelled"))
        self.ask("bob", "GET", f"{ONE}/actions/runs", shape="ActionRunsResponse")
        self.ask("bob", "GET", f"{ONE}/actions/tasks", shape="ActionTaskResponse")
        self.ask("bob", "GET", "user/actions/runs", shape="ActionRunsResponse")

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
            ("GET", f"{ONE}/hooks", None), ("POST", f"{ONE}/branch_protections", {"rule_name": "x"}), ("PUT", f"{ONE}/collaborators/carol", {"permission": "admin"}),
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

    def test_a_run_from_outside_gets_no_secrets(self):
        self.ask("bob", "PUT", f"{ONE}/actions/secrets/KEY", {"data": "a secret of bob"}, 201)
        self.ask("bob", "POST", f"{ONE}/actions/variables/V", {"value": "seen"}, 201)
        run, job = self.add_run(self.repository, outside=True, approved=False)
        self.machine.claim(want=204)
        self.ask("erin", "POST", f"{ONE}/actions/runs/{run}/approve", want=404)
        self.ask("bob", "POST", f"{ONE}/actions/runs/{run}/approve")
        given = self.machine.claim()
        self.token = given["token"]
        self.assertEqual((given["id"], sorted(given["secrets"])), (job, ["FORGEJO_TOKEN", "GITEA_TOKEN", "GITHUB_TOKEN"]))
        self.assertNotIn("a secret of bob", json.dumps(given))
        self.assertEqual(given["vars"], {"V": "seen"})
        self.assertTrue(given["cache"]["write"].startswith("outside/"), given["cache"])
        self.assertEqual(self.as_job("GET", ONE), 200)
        for path, body in [("contents/new", {"content": "eA=="}), ("issues", {"title": "x"}), ("branches", {"new_branch_name": "x"})]:
            self.assertEqual(self.as_job("POST", f"{ONE}/{path}", body), 403)

    def test_where_actions_are_off_there_is_nothing(self):
        self.claimed()
        self.ask("bob", "PATCH", ONE, {"has_actions": False})
        self.assertEqual(self.as_job("GET", ONE), 401)
        self.ask("bob", "GET", f"{ONE}/actions/runs/{self.run_id}", want=404)

    def test_what_is_not_there_yet(self):
        for path in ("artifacts", f"runs/{self.add_run(self.repository)[0]}/logs", "artifacts/1/zip"):
            self.ask("bob", "GET", f"{ONE}/actions/{path}", want=404)


class Clients(Case):
    """Gitea's gt and Forgejo's fj at runs, jobs and runners. tests/clients has what they do with secrets and variables."""

    fetching, why = threading.Lock(), None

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
        report("finish", {"result": "failure", "steps": [{"number": 0, "name": "make", "state": "done", "result": "failure", "started_at": now, "finished_at": now + 5}]})
        self.assertIn("make", gt("run", "view", run, "--json", "jobs"))
        gt("run", "view", run, "--exit-status", code=5)
        gt("run", "watch", run, code=5)
        self.assertIn("A change", self.client("fj", "actions", "--repo", "bob/tool", "tasks"))
        waiting, _ = self.add_run(self.repository, labels=["none"])
        gt("run", "cancel", waiting)
        self.assertEqual(self.ask("bob", "GET", f"{ONE}/actions/runs/{waiting}")["conclusion"], "cancelled")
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
