#!/usr/bin/env python3
"""Sets up new servers with the real blood-source binary, as their owner and as a stranger would.

    tests/setup/run.py [binary] [name...]    the tests whose name contains one of the names

Every test has servers, directories and ports of its own, and they run side by side. Python's standard
library only. The pages in a browser are in tests/web/setup.mjs.
"""

import concurrent.futures
import http.client
import json
import os
import re
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
from programs import helper  # noqa: E402
import waiting  # noqa: E402

BINARY = ROOT / "build" / "blood-source"
API = "/api/blood-source/v1/"
PASSWORD = "correct horse battery"
WRONG = "0000-0000-0000-0000-0000-0000"
LINK = re.compile(r"(https?://\S+?)/setup#((?:[0-9A-Z]{4}-){5}[0-9A-Z]{4})(?![0-9A-Za-z-])")
LINE = "this server has no account yet; open the address to create the administrator"


class Reply:
    def __init__(self, answer):
        self.status, self.body, self.headers = answer.status, answer.read(), answer.headers

    def json(self):
        return json.loads(self.body)

    def code(self):
        return self.json()["code"]


class Server:
    """A running server on the directory `data`."""

    def __init__(self, data, *options, level="trace", clock=None, ready='"msg":"listening"'):
        self.data = data
        self.lines, self.changed = [], threading.Condition()
        program = helper("test_server") if clock else str(BINARY)
        self.process = subprocess.Popen(
            [program, "serve", "--data", str(data), "--listen", "127.0.0.1:0", "--log-format", "json", "--log-level", level, *options],
            env={"BS_TEST_CLOCK": str(clock)} if clock else {}, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, encoding="utf-8")
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()
        try:
            said = self.wait_for(ready)
        except AssertionError:
            # Nobody has this server yet who could end it.
            self.process.kill()
            self.process.wait()
            raise
        self.port = int(said["fields"].get("address", ":0").rsplit(":", 1)[1])

    def _read(self):
        for line in self.process.stderr:
            with self.changed:
                self.lines.append(line)
                self.changed.notify_all()
        with self.changed:
            self.lines.append(None)
            self.changed.notify_all()

    def wait_for(self, text, seconds=30):
        with self.changed:
            end = time.monotonic() + seconds
            while True:
                for line in self.lines:
                    if line and text in line:
                        return json.loads(line)
                if None in self.lines or not self.changed.wait(end - time.monotonic()):
                    raise AssertionError(f"no {text} in the log:\n{self.log()}\n{waiting.state(self.data, self.process)}")

    def log(self):
        return "".join(line for line in self.lines if line)

    def codes(self):
        """The setup codes in the log so far. The line comes before the server listens."""
        return [found[1] for found in LINK.findall(self.log())]

    def ask(self, method, path, body=None, **headers):
        link = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
        try:
            if body is not None and not isinstance(body, bytes):
                body = json.dumps(body)
            link.request(method, path, body=body, headers={k.replace("_", "-"): v for k, v in headers.items() if v is not None})
            return Reply(link.getresponse())
        finally:
            link.close()

    def create(self, code, name="ada", password=PASSWORD, **headers):
        """Sends the form of the page, from an address of its own if `X_Forwarded_For` says one."""
        return self.ask("POST", API + "setup", {"code": code, "name": name, "password": password}, **{"Sec_Fetch_Site": "same-origin", **headers})

    def is_open(self):
        return self.ask("GET", API + "setup").json() == {"open": True}

    def sign_in(self, name, password=PASSWORD):
        return self.ask("POST", API + "session", {"name": name, "password": password}, Sec_Fetch_Site="same-origin").status

    def end(self, how=signal.SIGTERM):
        if self.process.returncode is None:
            self.process.send_signal(how)
        code = self.process.wait(60)
        self.reader.join(10)
        self.process.stderr.close()
        return code


def together(*jobs):
    """Runs them at the same moment, each in a thread. Answers what each answered."""
    gate = threading.Barrier(len(jobs))

    def run(job):
        gate.wait(30)
        return job()

    with concurrent.futures.ThreadPoolExecutor(len(jobs)) as pool:
        return list(pool.map(run, jobs))


def spellings(code):
    """The code as anybody could have written it down."""
    plain = code.replace("-", "")
    return [code, plain, code.lower(), plain.lower()]


class Setup(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="blood-source-setup-")
        self.addCleanup(temporary.cleanup)
        self.dir = Path(temporary.name).resolve()
        self.data = self.dir / "data"

    def serve(self, *options, data=None, **more):
        server = Server(data or self.data, *options, **more)
        self.addCleanup(lambda: server.process.returncode is None and server.end(signal.SIGKILL))
        return server

    def run_it(self, *words, data=None, stdin=""):
        return subprocess.run([str(BINARY), *map(str, words), "--data", str(data or self.data)], cwd=self.dir, env={}, input=stdin,
                              capture_output=True, encoding="utf-8", timeout=60)

    def sql(self, statement, data=None):
        db = sqlite3.connect((data or self.data) / "blood-source.db", timeout=20)
        try:
            with db:
                return db.execute(statement).fetchall()
        finally:
            db.close()

    # What works

    def test_the_owner_sets_the_server_up(self):
        s = self.serve()
        (code,) = s.codes()
        self.assertTrue(s.is_open())
        r = s.create(code)
        self.assertEqual((r.status, r.json()), (201, {"name": "ada", "return_to": "/"}))
        cookie = r.headers["Set-Cookie"]
        for word in ("HttpOnly", "SameSite=Lax", "Path=/"):
            self.assertIn(word, cookie)
        who = s.ask("GET", API + "session", Cookie=cookie.split(";")[0])
        self.assertEqual(who.json(), {"name": "ada", "full_name": "", "is_admin": True})
        self.assertEqual(who.headers["Blood-Source-Account"], "1")
        self.assertEqual(s.sign_in("ada"), 200)
        # Once. The same code opens nothing any more, now and after a start, which makes no new one.
        self.assertFalse(s.is_open())
        for _ in range(2):
            again = s.create(code, "eve")
            self.assertEqual((again.status, again.code()), (403, "setup-closed"))
            self.assertEqual(s.end(), 0)
            s = self.serve()
            self.assertEqual(s.codes(), [])
        self.assertEqual(self.sql("SELECT name, is_admin FROM accounts WHERE id > 0"), [("ada", 1)])

    def test_a_code_can_be_typed_in_any_way(self):
        s = self.serve()
        (code,) = s.codes()
        typed = " " + code.lower().replace("0", "o").replace("1", "l").replace("-", " ")
        self.assertEqual(s.create(typed).status, 201)

    def test_the_line_is_there_at_every_level(self):
        for level in ("info", "warn", "error"):
            # Without the line that says where it listens, there is nothing else to wait for.
            s = self.serve("--public-url", "https://git.example.com", level=level, ready="/setup#")
            entry = s.wait_for("/setup#")
            self.assertEqual((entry["level"], entry["target"], entry["msg"]), ("warn", "setup", LINE))
            self.assertEqual(entry["fields"], {"url": f"https://git.example.com/setup#{s.codes()[0]}"})
            self.assertEqual(s.end(), 0)
            self.assertEqual(len(s.codes()), 1)
            # As text it ends with the link, for scripts that look for it.
            process = subprocess.Popen([str(BINARY), "serve", "--data", str(self.data), "--listen", "0.0.0.0:0", "--log-level", level],
                                       env={}, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, encoding="utf-8")
            line = next(line for line in process.stderr if "/setup#" in line)
            process.terminate()
            process.communicate(timeout=60)
            self.assertRegex(line, r"^\S+Z WARN  setup: " + LINE + r" url=http://localhost:\d+/setup#([0-9A-Z]{4}-){5}[0-9A-Z]{4}\n$")

    def test_the_start_page_leads_to_the_setup(self):
        s = self.serve()
        for method in ("GET", "HEAD"):
            for path in ("/", "/user/login", "/user/login?redirect_to=/ada"):
                r = s.ask(method, path, Accept="text/html")
                self.assertEqual((r.status, r.headers["Location"], r.headers["Cache-Control"]), (303, "/setup", "no-store"), path)
        for path in ("/setup", "/explore/repos", "/licences"):
            self.assertEqual(s.ask("GET", path).status, 200, path)
        self.assertEqual(s.create(s.codes()[0]).status, 201)
        for path in ("/", "/user/login", "/setup"):
            self.assertEqual(s.ask("GET", path).status, 200, path)

    # When it is closed

    def test_every_way_to_an_account_closes_it(self):
        def command(s, data):
            return self.run_it("admin", "person", "create", "bo", "--password-stdin", data=data, stdin=PASSWORD)

        def command_alone(s, data):
            s.end()
            return command(s, data)

        def invitation(s, data):
            made = json.loads(self.run_it("admin", "invite", "--json", data=data).stdout)
            self.assertTrue(s.is_open())
            r = s.ask("POST", API + "invitation/accept", {"code": made["code"], "name": "bo", "password": PASSWORD}, Sec_Fetch_Site="same-origin")
            self.assertEqual(r.status, 201)

        for n, way in enumerate((command, command_alone, invitation)):
            data = self.dir / f"way{n}"
            s = self.serve(data=data)
            (code,) = s.codes()
            done = way(s, data)
            self.assertTrue(done is None or done.returncode == 0, done)
            if s.process.returncode is not None:
                s = self.serve(data=data)
                self.assertEqual(s.codes(), [])
            r = s.create(code)
            self.assertEqual((r.status, r.code()), (403, "setup-closed"), way.__name__)
            self.assertFalse(s.is_open())
            self.assertEqual(self.sql("SELECT name FROM accounts WHERE id > 0", data), [("bo",)])

    def test_deleted_accounts_count(self):
        s = self.serve()
        self.assertEqual(s.create(s.codes()[0]).status, 201)
        s.end()
        self.sql("UPDATE accounts SET deleted_at = created_at")
        s = self.serve()
        self.assertEqual((s.codes(), s.is_open(), s.ask("GET", "/").status), ([], False, 200))

    def test_every_start_makes_a_new_code(self):
        seen = set()
        for _ in range(4):
            s = self.serve()
            (code,) = s.codes()
            for old in seen:
                self.assertEqual(s.create(old).code(), "bad-setup-code")
            seen.add(code)
            s.end()
        self.assertEqual(len(seen), 4)

    # Strangers

    def test_a_wrong_code_learns_nothing(self):
        s = self.serve()
        (code,) = s.codes()
        answers = set()
        almost = code[:-1] + ("0" if code[-1] != "0" else "1")
        tries = [(WRONG, "ada", PASSWORD), (WRONG, "setup", "x"), (WRONG, "", ""), ("", "ada", PASSWORD), (almost, "ada", PASSWORD),
                 (code[:-1], "ada", PASSWORD), (code + "0", "a b", PASSWORD), ("é" * 24, "ada", PASSWORD), (code * 100, "ada", PASSWORD)]
        for wrong, name, password in tries:
            r = s.create(wrong, name, password)
            headers = {k: v for k, v in r.headers.items() if k not in ("X-Request-Id", "Date")}
            answers.add((r.status, r.body, json.dumps(headers, sort_keys=True)))
        self.assertEqual(len(answers), 1, answers)
        self.assertEqual((next(iter(answers))[0], json.loads(next(iter(answers))[1])["code"]), (403, "bad-setup-code"))
        # With the right one, one learns what is wrong with the rest, and the code stays good.
        self.assertEqual(s.create(code, "setup").code(), "name-reserved")
        self.assertEqual(s.create(code, password="too short").code(), "bad-password")
        self.assertEqual(s.create(code).status, 201)

    def test_only_pages_of_this_server_and_small_bodies(self):
        s = self.serve()
        (code,) = s.codes()
        for headers in ({"Sec_Fetch_Site": None}, {"Sec_Fetch_Site": "cross-site"}, {"Sec_Fetch_Site": None, "Origin": "https://evil.example"}):
            r = s.create(code, **headers)
            self.assertEqual((r.status, r.code()), (403, "other-site"), headers)
        self.assertEqual(s.create(code, "a" * 70_000).status, 413)
        self.assertEqual(s.ask("POST", API + "setup", b"{", Sec_Fetch_Site="same-origin").status, 422)
        self.assertEqual(s.ask("PUT", API + "setup", b"{}", Sec_Fetch_Site="same-origin").status, 405)
        self.assertEqual(self.sql("SELECT count(*) FROM accounts WHERE id > 0"), [(0,)])
        self.assertTrue(s.is_open())

    def test_the_code_is_in_the_log_once_and_nowhere_else(self):
        s = self.serve()
        (code,) = s.codes()
        backups = self.dir / "backups"
        backups.mkdir()
        said = []
        # Everything that a stranger can ask for, before, during and after.
        for path in ("/", "/setup", "/user/login", "/licences", "/healthz", "/readyz", API + "setup", API + "status", API + "sign-in", API + "session",
                     API + "page/", "/api/v1/version", "/api/v1/settings/api", "/nobody", "/api/none"):
            r = s.ask("GET", path)
            said.append(r.body + str(r.headers).encode())
        for name in ("ada", "setup"):
            r = s.create(WRONG, name)
            said.append(r.body + str(r.headers).encode())
        said.append(s.create(code, "setup").body)
        for words in (("doctor",), ("doctor", "--json"), ("serve", "--check"), ("serve", "--check", "--json"), ("backup", backups)):
            done = self.run_it(*words)
            self.assertEqual(done.returncode, 0, done.stderr)
            said.append((done.stdout + done.stderr).encode())
        while_open = [p for top in (self.data, backups) for p in top.rglob("*") if p.is_file()]
        self.assertGreater(len(while_open), 3)
        said += [p.read_bytes() for p in while_open]
        r = s.create(code)
        self.assertEqual(r.status, 201)
        said.append(r.body + str(r.headers).encode())
        s.end()
        said += [p.read_bytes() for p in self.data.rglob("*") if p.is_file()]
        for form in spellings(code):
            for text in said:
                self.assertNotIn(form.encode(), text)
        log = s.log()
        self.assertEqual(sum(log.count(form) for form in {code, code.lower()}), 1)
        self.assertNotIn(code.replace("-", ""), log)
        self.assertNotIn(PASSWORD, log)
        self.assertGreater(log.count('"msg":"request"'), 15)

    def test_wrong_codes_are_limited(self):
        # The first wait lasts one second, even when the 150 other requests take longer.
        clock = self.dir / "clock"
        now = time.time_ns() // 1_000_000
        clock.write_text(f"={now}")
        s = self.serve(clock=clock)
        (code,) = s.codes()
        here, neighbour = {"X_Forwarded_For": "2001:db8:1:1::1"}, {"X_Forwarded_For": "2001:db8:1:1::2"}
        replies = together(*[lambda: s.create(WRONG, **here).status] * 20)
        self.assertEqual((replies.count(403), replies.count(429)), (10, 10), replies)
        # The right one is not looked at either, also not from the same network.
        for who in (here, neighbour):
            r = s.create(code, "setup", **who)
            self.assertEqual((r.status, r.code()), (429, "too-many-attempts"))
            self.assertTrue(1 <= int(r.headers["Retry-After"]) <= 2)
        # Nobody else waits, not even after many strangers failed.
        for n in range(150):
            self.assertEqual(s.create(WRONG, X_Forwarded_For=f"198.51.{n}.7").status, 403)
        self.assertEqual(s.create(WRONG, X_Forwarded_For="198.51.7.7").status, 429)
        self.assertEqual(s.create(code, "setup", X_Forwarded_For="203.0.113.9").code(), "name-reserved")
        # Whoever waits gets in afterwards.
        clock.with_suffix(".new").write_text(f"={now + 1100}")
        clock.with_suffix(".new").replace(clock)
        r = s.create(WRONG, X_Forwarded_For="198.51.7.7")
        self.assertEqual(r.status, 403)
        self.assertEqual(s.create(code, X_Forwarded_For="203.0.113.9").status, 201)

    # Several at once. Each test is a part of the rounds, so that they run side by side.

    def race(self, rounds, other=None):
        """Many send the right code at the same moment. `other` begins another way to an account."""
        first = []
        for n in range(rounds):
            data = self.dir / f"race{n}"
            s = self.serve(data=data)
            (code,) = s.codes()
            # Hashing a password takes most of the time, so a small head start decides who is first.
            ahead = (n % 4 - 2) * 0.12 if other else 0
            jobs = [lambda i=i: (time.sleep(max(-ahead, 0)), s.create(code, f"user{i}"))[1] for i in range(3 if other else 8)]
            if other:
                more = other(s, data)
                jobs.append(lambda: (time.sleep(max(ahead, 0)), more())[1])
            replies = together(*jobs)
            pages, made = (replies[:-1], replies[-1]) if other else (replies, False)
            won = [r for r in pages if r.status == 201]
            for r in pages:
                self.assertTrue(r.status in (201, 503) or r.code() == "setup-closed", (r.status, r.body))
            rows = self.sql("SELECT id, name, is_admin FROM accounts WHERE id > 0 ORDER BY id", data)
            # Whoever comes through the page is the first account of all, or nobody.
            self.assertLessEqual(len(won), 1)
            self.assertEqual(len(rows), len(won) + bool(made), rows)
            self.assertTrue(rows)
            if won:
                self.assertEqual(rows[0], (1, won[0].json()["name"], 1))
            self.assertEqual(len([r for r in rows if r[1].startswith("user")]), len(won))
            self.assertEqual(self.sql("SELECT count(*) FROM passwords", data), [(len(rows),)])
            first.append(rows[0][1])
            self.assertFalse(s.is_open())
            self.assertEqual(s.end(), 0)
        return first

    def beside_a_command(self, rounds):
        def command(s, data):
            def run():
                done = self.run_it("admin", "person", "create", "boss", "--admin", "--password-stdin", data=data, stdin=PASSWORD)
                self.assertTrue(done.returncode == 0 or "Try again" in done.stderr, done.stderr)
                return done.returncode == 0
            return run
        return self.race(rounds, command)

    def beside_an_invitation(self, rounds):
        def invitation(s, data):
            code = json.loads(self.run_it("admin", "invite", "--admin", "--json", data=data).stdout)["code"]
            body = {"code": code, "name": "guest", "password": PASSWORD}

            def run():
                r = s.ask("POST", API + "invitation/accept", body, Sec_Fetch_Site="same-origin")
                self.assertIn(r.status, (201, 503), r.body)
                return r.status == 201
            return run
        return self.race(rounds, invitation)

    def test_many_at_once_1(self):
        self.race(10)

    def test_many_at_once_2(self):
        self.race(10)

    def test_at_once_with_a_command_1(self):
        self.beside_a_command(12)

    def test_at_once_with_a_command_2(self):
        self.beside_a_command(12)

    def test_at_once_with_an_invitation_1(self):
        self.beside_an_invitation(12)

    def test_at_once_with_an_invitation_2(self):
        self.beside_an_invitation(12)

    # Killed in the middle

    def killed(self, delays):
        """Kills the server that many seconds after the form was sent, or after the answer for None. A negative
        number counts from the moment when the log of the database began to grow."""
        outcomes = []
        for n, delay in enumerate(delays):
            data = self.dir / f"killed{n}"
            s = self.serve(data=data)
            (code,) = s.codes()
            answer = []

            def send():
                try:
                    answer.append(s.create(code).status)
                except (http.client.HTTPException, OSError):
                    pass

            size = (data / "blood-source.db-wal").stat().st_size
            sender = threading.Thread(target=send)
            sender.start()
            if delay is None:
                sender.join(60)
            elif delay < 0:
                log, end = data / "blood-source.db-wal", time.monotonic() + 30
                while log.stat().st_size == size and time.monotonic() < end:
                    pass
                time.sleep(-delay)
            else:
                time.sleep(delay)
            s.end(signal.SIGKILL)
            sender.join(60)
            s = self.serve(data=data)
            rows = self.sql("SELECT a.name, a.is_admin, (SELECT count(*) FROM passwords), (SELECT count(*) FROM sessions), "
                            "(SELECT count(*) FROM events) FROM accounts a WHERE a.id > 0", data)
            if rows:
                self.assertEqual(rows, [("ada", 1, 1, 1, 1)])
                self.assertEqual((s.codes(), s.is_open(), s.sign_in("ada")), ([], False, 200))
            else:
                self.assertEqual(answer, [], "it was answered, and it is gone")
                (new,) = s.codes()
                self.assertNotEqual(new, code)
                self.assertEqual(s.create(code).code(), "bad-setup-code")
                self.assertEqual(s.create(new).status, 201)
            outcomes.append(bool(rows))
            self.assertEqual(s.end(), 0)
        return outcomes

    def how_long(self):
        """The seconds that creating the administrator takes on this machine."""
        s = self.serve(data=self.dir / "measured")
        began = time.monotonic()
        self.assertEqual(s.create(s.codes()[0]).status, 201)
        took = time.monotonic() - began
        s.end()
        return took

    def test_killed_anywhere(self):
        took = self.how_long()
        outcomes = self.killed([0, *[took * n / 10 for n in range(1, 13)], None])
        self.assertEqual((outcomes[0], outcomes[-1]), (False, True))

    def test_killed_while_the_database_writes(self):
        self.killed([-0.00001 - n * 0.0001 for n in range(14)])


def main():
    global BINARY
    words = sys.argv[1:]
    if words and words[0].startswith("-"):
        sys.exit(__doc__)
    if words:
        BINARY = Path(words[0]).resolve()
    if not BINARY.is_file():
        sys.exit(f"{BINARY} does not exist. Build it first, or name the binary: tests/setup/run.py BINARY")
    tests = [t for t in unittest.defaultTestLoader.loadTestsFromTestCase(Setup) if not words[1:] or any(name in t.id() for name in words[1:])]
    if not tests:
        sys.exit("no test has such a name")

    def one(test):
        result, began = unittest.TestResult(), time.monotonic()
        test.run(result)
        return test, result, time.monotonic() - began

    failed = 0
    with concurrent.futures.ThreadPoolExecutor(min(len(tests), 12, len(os.sched_getaffinity(0)))) as pool:
        for job in concurrent.futures.as_completed([pool.submit(one, test) for test in tests]):
            test, result, seconds = job.result()
            problems = [text for _, text in result.errors + result.failures]
            failed += bool(problems)
            print(f"{'FAILED ' if problems else 'ok     '} {test.id().split('.', 1)[1]} ({seconds:.1f} s)", flush=True)
            print("".join(problems), end="", flush=True)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
