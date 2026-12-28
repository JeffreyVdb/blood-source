#!/usr/bin/env python3
"""Accounts from outside: `blood-source admin`, the API with curl-like requests, and Forgejo's `fj`.

    tests/accounts/run.py [binary] [name...]    the tests whose name contains one of the names

Every test has a directory, a home and a port of its own, and they run side by side. The tests of
`fj` need fj 0.7 and are skipped without it, or fail if FJ=required. Python's standard library only.
"""

import base64
import concurrent.futures
import http.client
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import waiting  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
BINARY = ROOT / "build" / "blood-source"
FJ = shutil.which("fj")
PASSWORD = "a good long password"
KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIAABAgMEBQYHCAkKCwwNDg8QERITFBUWFxgZGhscHR4f ada@laptop"


class Server:
    """A running server. Its log is JSON, one line for each request."""

    def __init__(self, data, **settings):
        self.data = data
        self.lines, self.changed = [], threading.Condition()
        self.process = subprocess.Popen(
            [str(BINARY), "serve", "--data", str(data), "--listen", "127.0.0.1:0", "--log-format", "json"],
            env=settings, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, encoding="utf-8")
        threading.Thread(target=self._read, daemon=True).start()
        self.address = self.wait_for("listening")["fields"]["address"]

    def _read(self):
        for line in self.process.stderr:
            with self.changed:
                # Why it refuses to start is a sentence for people.
                try:
                    entry = json.loads(line) if line.startswith("{") else None
                except json.JSONDecodeError:
                    # A kill can cut a line in two. Keep the error and still wake everybody at EOF.
                    entry = None
                self.lines.append(entry or {"level": "error", "msg": line.rstrip(), "fields": {}})
                self.changed.notify_all()
        with self.changed:
            self.lines.append(None)
            self.changed.notify_all()

    def state(self):
        return waiting.state(self.data, self.process, self.lines)

    def wait_for(self, msg, seconds=60):
        """Wait for a message or the first of several given as a tuple."""
        messages = (msg,) if isinstance(msg, str) else msg
        with self.changed:
            end = time.monotonic() + seconds
            while True:
                for entry in self.lines:
                    if entry and entry["msg"] in messages:
                        return entry
                if None in self.lines or not self.changed.wait(end - time.monotonic()):
                    break
        details = self.state()
        if self.process.poll() is None:
            self.stop(signal.SIGKILL)
        raise AssertionError(f"no {msg!r} in the log: {self.lines[-12:]}\n{details}")

    def asked(self):
        """What was asked for so far: method, path and status."""
        with self.changed:
            return [(e["fields"]["method"], e["fields"]["path"], e["fields"]["status"])
                    for e in self.lines if e and e["msg"] == "request"]

    def ask(self, method, path, body=None, **headers):
        """Sends JSON. Returns status, body and headers."""
        link = http.client.HTTPConnection(self.address, timeout=20)
        try:
            data = None if body is None else json.dumps(body)
            link.request(method, path, body=data, headers={k.replace("_", "-"): v for k, v in headers.items()})
            answer = link.getresponse()
            text = answer.read()
            return answer.status, json.loads(text) if text else None, answer.headers
        finally:
            link.close()

    def stop(self, how=signal.SIGTERM):
        if self.process.returncode is None:
            self.process.send_signal(how)
        return self.process.wait(30)


def basic(name, password=PASSWORD):
    return "Basic " + base64.b64encode(f"{name}:{password}".encode()).decode()


def remove(temporary):
    """Removes the directory of a test. A Git of a server that was just killed can still write there for a moment."""
    end = time.monotonic() + 20
    while True:
        try:
            return temporary.cleanup()
        except OSError:
            if time.monotonic() > end:
                raise
            time.sleep(0.1)


class Case(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="blood-source-accounts-")
        self.addCleanup(remove, temporary)
        self.dir = Path(temporary.name).resolve()
        self.data = self.dir / "data"

    def serve(self, **settings):
        server = Server(self.data, **settings)
        self.addCleanup(lambda: server.process.returncode is None and server.stop(signal.SIGKILL))
        return server

    def run_admin(self, *words, stdin="", env=None):
        return subprocess.run([str(BINARY), "admin", *map(str, words), "--data", str(self.data)], cwd=self.dir, env=env or {},
                              input=stdin, capture_output=True, encoding="utf-8", timeout=30)

    def admin(self, *words, stdin="", env=None):
        r = self.run_admin(*words, stdin=stdin, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def refused(self, *words, stdin="", code=2):
        r = self.run_admin(*words, stdin=stdin)
        self.assertEqual((r.returncode, r.stdout), (code, ""), r.stderr)
        self.assertTrue(r.stderr.startswith("error: "), r.stderr)
        self.assertNotIn(PASSWORD, r.stderr)
        return r.stderr


class Admin(Case):
    def everything(self, reach):
        """The same commands with and without a server. `reach` runs after each change."""
        made = json.loads(self.admin("person", "create", "ada", "--admin", "--email", "ada@example.com", "--password-stdin", "--json",
                                     stdin=PASSWORD + "\n"))
        self.assertEqual((made["name"], made["is_admin"], made["email"], made["email_verified"]), ("ada", True, "ada@example.com", True))
        (self.dir / "password").write_text(PASSWORD)
        self.admin("person", "create", "bob", "--password-file", self.dir / "password")
        self.assertIn("taken", self.refused("person", "create", "bob"))
        self.assertIn("12 characters", self.refused("person", "create", "eve", "--password-stdin", stdin="short"))
        reach("bob", 200)

        self.assertIn("disabled", self.admin("person", "disable", "bob"))
        reach("bob", 401)
        self.admin("person", "enable", "bob")
        self.admin("person", "set-admin", "bob")
        self.admin("person", "unset-admin", "bob")
        self.assertIn("last administrator", self.refused("person", "unset-admin", "ada"))
        self.admin("person", "set-password", "bob", "--password-stdin", stdin="something else entirely")
        reach("bob", 401)
        self.assertIn("--password-stdin", self.refused("person", "set-password", "bob"))
        self.admin("person", "verify-email", "ada", "ADA@example.com")
        self.refused("person", "verify-email", "ada", "other@example.com")

        token = self.admin("token", "create", "ada", "--name", "ci", "--scopes", "read:user, write:admin", "--days", "7")
        self.assertRegex(token, r"\Abs_pat_[A-Za-z0-9_-]+\n\Z")
        self.assertIn("scope", self.refused("token", "create", "ada", "--name", "x", "--scopes", "everything"))
        shown = json.loads(self.admin("token", "create", "ada", "--name", "json", "--scopes", "all", "--json"))
        self.assertEqual((shown["scopes"], shown["expires_at"]), (["all"], None))
        (self.dir / "id.pub").write_text(KEY + "\n")
        self.assertIn("SHA256:", self.admin("key", "add", "ada", "id.pub"))
        self.assertIn("already in use", self.refused("key", "add", "bob", "id.pub"))
        (self.dir / "id").write_text("-----BEGIN OPENSSH PRIVATE KEY-----\n")
        self.assertIn(".pub", self.refused("key", "add", "ada", "id"))

        people = json.loads(self.admin("person", "list", "--json"))["people"]
        self.assertEqual([(p["name"], p["is_admin"], p["disabled"]) for p in people], [("ada", True, False), ("bob", False, False)])
        self.assertIn("administrator", self.admin("person", "list"))
        self.assertIn("no such account", self.refused("person", "disable", "nobody"))
        return token.strip()

    def test_without_a_server(self):
        token = self.everything(lambda name, status: None)
        server = self.serve()
        self.assertEqual(server.ask("GET", "/api/v1/user", Authorization=f"token {token}")[1]["login"], "ada")

    def test_with_a_server(self):
        server = self.serve()

        def reach(name, status):
            self.assertEqual(server.ask("GET", "/api/v1/user", Authorization=basic(name))[0], status)
        token = self.everything(reach)
        self.assertEqual(server.ask("GET", "/api/v1/admin/users", Authorization=f"Bearer {token}")[0], 200)
        with server.changed:
            self.assertNotIn(token, json.dumps(server.lines))
            self.assertNotIn(PASSWORD, json.dumps(server.lines))

    def test_invitations(self):
        env = {"BLOOD_SOURCE_PUBLIC_URL": "https://git.example.com"}
        self.assertRegex(self.admin("invite", env=env), r"\Ahttps://git\.example\.com/invite#[A-Za-z0-9_-]{43}\n")
        code = self.admin("invite", "--admin", "--days", "1")
        self.assertRegex(code, r"\A[A-Za-z0-9_-]{43}\n")
        self.assertIn("public_url", code)
        made = json.loads(self.admin("invite", "--email", "ada@example.com", "--json", env=env))
        self.assertEqual((made["email"], made["url"].split("#")[1]), ("ada@example.com", made["code"]))
        self.assertIn("30 days", self.refused("invite", "--days", "31"))
        # The server knows its own address, whatever the command was told.
        self.serve(**env)
        self.assertTrue(self.admin("invite").startswith("https://git.example.com/invite#"))

    def test_a_wrong_directory_does_not_become_an_installation(self):
        for words in [("person", "list"), ("person", "disable", "ada"), ("token", "create", "ada", "--name", "x", "--scopes", "all")]:
            self.refused(*words, code=1)
        self.assertFalse(self.data.exists())
        self.assertIn("a new one was created", self.run_admin("person", "create", "ada").stderr)

    def test_a_server_that_is_killed_keeps_what_it_confirmed(self):
        """Every account that a command confirmed is there with its password, and none is there without."""
        self.admin("person", "create", "first", "--admin")
        confirmed, tried = [], []
        for round_ in range(3):
            server = self.serve()

            def create(n):
                name = f"p{round_}-{n}"
                tried.append(name)
                r = self.run_admin("person", "create", name, "--password-stdin", stdin=PASSWORD)
                if r.returncode == 0:
                    confirmed.append(name)
            with concurrent.futures.ThreadPoolExecutor(4) as pool:
                jobs = [pool.submit(create, n) for n in range(4)]
                # Not before one is through, so that every round has something to lose.
                concurrent.futures.wait(jobs, return_when=concurrent.futures.FIRST_COMPLETED)
                time.sleep(0.05 * round_)
                server.stop(signal.SIGKILL)
        self.assertGreaterEqual(len(confirmed), 3)
        there = [p["name"] for p in json.loads(self.admin("person", "list", "--json"))["people"]]
        self.assertLessEqual(set(confirmed), set(there))
        self.assertLessEqual(set(there), {*tried, "first"})
        server = self.serve()
        for name in there:
            if name != "first":
                self.assertEqual(server.ask("GET", "/api/v1/user", Authorization=basic(name))[0], 200, name)


class Deleted(Case):
    """Deleting an account over the API, and bringing it back with the command."""

    def setUp(self):
        super().setUp()
        self.admin("person", "create", "root", "--admin", "--password-stdin", stdin=PASSWORD)
        self.admin("person", "create", "ada", "--email", "ada@example.com", "--password-stdin", stdin=PASSWORD)
        self.token = "token " + self.admin("token", "create", "ada", "--name", "ci", "--scopes", "read:user").strip()
        (self.dir / "id.pub").write_text(KEY)
        self.admin("key", "add", "ada", "id.pub")

    def delete(self, server, name="ada"):
        self.assertEqual(server.ask("DELETE", f"/api/v1/admin/users/{name}", Authorization=basic("root"))[0], 204)

    def works(self, server, name="ada"):
        """Password, token, address and SSH key are those of the account."""
        for credential in [basic(name), self.token]:
            status, user, _ = server.ask("GET", "/api/v1/user", Authorization=credential)
            self.assertEqual((status, user["login"], user["email"]), (200, name, "ada@example.com"))
        keys = server.ask("GET", "/api/v1/user/keys", Authorization=self.token)[1]
        self.assertEqual([k["key"] for k in keys], [" ".join(KEY.split()[:2])])

    def gone(self, server):
        for credential in [basic("ada"), self.token]:
            self.assertEqual(server.ask("GET", "/api/v1/user", Authorization=credential)[0], 401)

    def listed(self):
        return [(d["name"], d["deleted_by"]) for d in json.loads(self.admin("deleted", "--json"))["accounts"]]

    def test_there_and_back(self):
        server = self.serve()
        self.works(server)
        self.assertIn("no deleted accounts", self.admin("deleted"))
        self.assertIn("No deleted account", self.refused("restore", "ada"))
        self.delete(server)
        self.gone(server)
        self.assertEqual(self.listed(), [("ada", "root")])
        self.assertRegex(self.admin("deleted"), r"ada +person +\S+Z +\S+Z +deleted by root")
        self.assertEqual(self.admin("restore", "ada"), "ada is back.\n")
        self.works(server)
        self.refused("restore", "ada")
        # The same without a server.
        self.delete(server)
        server.stop()
        self.assertEqual(self.listed(), [("ada", "root")])
        back = json.loads(self.admin("restore", "ada", "--json"))
        self.assertEqual((back["account"]["name"], back["account"]["is_admin"], back["missing"]), ("ada", False, []))
        self.works(self.serve())

    def test_the_name_is_taken(self):
        server = self.serve()
        self.delete(server)
        self.admin("person", "create", "ada", "--password-stdin", stdin="somebody else's password")
        self.assertIn("--as", self.refused("restore", "ada"))
        self.assertIn("--as", self.refused("restore", "ada", "--as", "root"))
        self.assertIn("ada is back as lovelace.", self.admin("restore", "ada", "--as", "lovelace"))
        self.works(server, "lovelace")
        self.assertEqual(server.ask("GET", "/api/v1/user", Authorization=basic("ada"))[0], 401)

    def test_a_server_that_is_killed_right_after_the_answer(self):
        for _ in range(3):
            server = self.serve()
            self.delete(server)
            server.stop(signal.SIGKILL)
            server = self.serve()
            self.gone(server)
            self.assertEqual(self.listed(), [("ada", "root")])
            self.admin("restore", "ada")
            server.stop(signal.SIGKILL)
            server = self.serve()
            self.works(server)
            self.assertEqual(self.listed(), [])
            server.stop()


class Api(Case):
    def test_tokens_with_a_password(self):
        self.admin("person", "create", "ada", "--password-stdin", stdin=PASSWORD)
        server = self.serve(BLOOD_SOURCE_PUBLIC_URL="https://git.example.com")
        status, made, _ = server.ask("POST", "/api/v1/users/ada/tokens", {"name": "x", "scopes": ["write:user"]}, Authorization=basic("ada"))
        self.assertEqual(status, 201)
        token = "token " + made["sha1"]
        self.assertEqual(server.ask("GET", "/api/v1/users/ada/tokens", Authorization=token)[0], 403)
        self.assertEqual(server.ask("GET", "/api/v1/user", Authorization=basic("ada", "wrong"))[0], 401)
        # Absolute addresses are the public ones.
        self.assertEqual(server.ask("GET", "/api/v1/user", Authorization=token)[1]["html_url"], "https://git.example.com/ada")
        status, _, headers = server.ask("GET", "/api/v1/users/search?limit=1&page=2", Authorization=token)
        self.assertEqual((status, headers["X-Total-Count"]), (200, "1"))
        self.assertIn('<https://git.example.com/api/v1/users/search?limit=1&page=1>; rel="first"', headers["Link"])

    def test_two_authorizations(self):
        server = self.serve()
        link = http.client.HTTPConnection(server.address, timeout=20)
        link.putrequest("GET", "/api/v1/version")
        for value in ["token a", "token b"]:
            link.putheader("Authorization", value)
        link.endheaders()
        self.assertEqual(link.getresponse().status, 400)
        link.close()


class Names(Case):
    def test_asking_for_names_has_a_limit(self):
        for name in ("ada", "bob"):
            self.admin("person", "create", name)
        tokens = {name: "token " + self.admin("token", "create", name, "--name", "t", "--scopes", "all").strip() for name in ("ada", "bob")}
        server = self.serve()
        make = lambda who, name: server.ask("POST", "/api/v1/orgs", {"username": name}, Authorization=tokens[who])
        # The count begins anew with each minute of the clock.
        if (left := 60 - time.time() % 60) < 20:
            time.sleep(left + 0.1)
        answers = [make("ada", "bob")[0] for _ in range(60)]
        self.assertEqual(set(answers), {422})
        status, said, headers = make("ada", "bob")
        self.assertEqual((status, said["code"]), (429, "asked-too-often"))
        self.assertLessEqual(1, int(headers["Retry-After"]) if headers["Retry-After"] else 1)
        # A name that is free says as much.
        self.assertEqual(make("ada", "free")[0], 429)
        self.assertEqual((make("bob", "ada")[0], make("bob", "club")[0]), (422, 201))


class Fj(Case):
    """What Forgejo's command line does, and which addresses it needs for that."""

    def setUp(self):
        super().setUp()
        if not FJ:
            if os.environ.get("FJ") == "required":
                self.fail("fj is not installed")
            self.skipTest("fj is not installed")
        self.admin("person", "create", "ada", "--email", "ada@example.com")
        self.admin("person", "create", "bob")
        token = self.admin("token", "create", "ada", "--name", "fj", "--scopes", "all").strip()
        self.server = self.serve()
        self.fj("auth", "add-token", token)

    def fj(self, *words, code=0, stdin="", **more):
        """Runs fj with a home of its own, so that it never sees the logins of whoever runs this."""
        home = self.dir / "home"
        home.mkdir(exist_ok=True)
        env = {"HOME": str(home), "XDG_DATA_HOME": str(home / "data"), "XDG_CONFIG_HOME": str(home / "config"), "PATH": os.environ["PATH"], **more}
        before = len(self.server.asked())
        r = subprocess.run([FJ, "--host", f"http://{self.server.address}", *words], cwd=self.dir, env=env, input=stdin,
                           capture_output=True, encoding="utf-8", timeout=30)
        self.assertEqual(r.returncode, code, f"fj {words}: {r.stdout}{r.stderr}")
        # The server writes its log after the answer.
        until, count = time.monotonic() + 3, -1
        while time.monotonic() < until and (len(self.server.asked()) == before or len(self.server.asked()) != count):
            count = len(self.server.asked())
            time.sleep(0.05)
        self.calls = self.server.asked()[before:]
        return r.stdout + r.stderr

    def test_account(self):
        self.assertIn("ada@", self.fj("whoami"))
        self.assertEqual(self.calls, [("GET", "/api/v1/user", 200)])
        self.assertIn("ada@example.com", self.fj("user", "view"))
        self.assertIn("bob", self.fj("user", "view", "bob"))
        self.assertIn("1 of 1", self.fj("user", "search", "bo").replace("—", "-"))
        self.fj("user", "edit", "bio", "I compute")
        self.assertEqual(self.calls, [("PATCH", "/api/v1/user/settings", 200)])
        self.assertIn("I compute", self.fj("user", "view"))
        self.fj("user", "edit", "email", "--add", "second@example.com")
        self.fj("user", "edit", "email", "--rm", "second@example.com")
        self.assertEqual(self.calls, [("DELETE", "/api/v1/user/emails", 204)])

    def test_keys(self):
        (self.dir / "id.pub").write_text(KEY)
        # A token cannot let anybody else in, so the key comes another way.
        self.assertIn("Sign in", self.fj("user", "key", "upload", "id.pub", "--title", "laptop", code=1))
        self.admin("key", "add", "ada", "id.pub", "--title", "laptop")
        self.assertIn("laptop", self.fj("user", "key", "list"))
        self.assertEqual(self.calls, [("GET", "/api/v1/user/keys", 200)])

    def test_organisations(self):
        self.fj("org", "create", "acme", "--full-name", "Acme")
        self.assertIn("acme", self.fj("org", "list"))
        self.assertIn("acme", self.fj("org", "list", "--only-member-of"))
        self.fj("org", "edit", "acme", "--description", "We make it")
        text = self.fj("org", "view", "acme")
        self.assertIn("We make it", text)
        self.assertEqual({path for _, path, _ in self.calls}, {"/api/v1/orgs/acme", "/api/v1/orgs/acme/members", "/api/v1/orgs/acme/teams"})
        self.assertIn("ada", self.fj("org", "members", "acme"))
        self.assertIn("private", self.fj("org", "visibility", "acme"))
        self.assertIn("Writers", self.fj("org", "team", "list", "acme"))
        self.fj("org", "team", "member", "add", "acme", "Writers", "bob")
        self.assertIn("bob", self.fj("org", "team", "member", "list", "acme", "Writers"))
        self.fj("org", "team", "member", "rm", "acme", "Writers", "bob")
        self.assertNotIn("bob", self.fj("org", "members", "acme"))


def main(module=__name__, first=()):
    """Runs the tests of `module`. Other files that take `Case` from here call it with their own."""
    global BINARY
    words = sys.argv[1:]
    if words and words[0].startswith("-"):
        sys.exit(sys.modules[module].__doc__)
    if words:
        BINARY = Path(words[0]).resolve()
    if not BINARY.is_file():
        sys.exit(f"{BINARY} does not exist. Build it first, or name the binary as the first word")

    def flat(suite):
        for item in suite:
            yield from flat(item) if isinstance(item, unittest.TestSuite) else [item]

    tests = [t for t in flat(unittest.defaultTestLoader.loadTestsFromModule(sys.modules[module]))
             if not words[1:] or any(name in t.id() for name in words[1:])]
    if not tests:
        sys.exit("no test has such a name")
    if first:
        rank = {name: i for i, name in enumerate(first)}
        tests.sort(key=lambda t: rank.get(t.id().split(".", 1)[1], len(rank)))

    def one(test):
        result, began = unittest.TestResult(), time.monotonic()
        test.run(result)
        return test, result, time.monotonic() - began

    failed = 0
    with concurrent.futures.ThreadPoolExecutor(min(len(tests), 8)) as pool:
        for job in concurrent.futures.as_completed([pool.submit(one, test) for test in tests]):
            test, result, seconds = job.result()
            problems = [text if case is test else f"{case.id()}\n{text}" for case, text in result.errors + result.failures]
            failed += bool(problems)
            word = "FAILED " if problems else "skipped" if result.skipped else "ok     "
            print(f"{word} {test.id().split('.', 1)[1]} ({seconds:.1f} s)", flush=True)
            print("".join(problems), end="", flush=True)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
