#!/usr/bin/env python3
"""Signs in to the real blood-source server, with passwords and through a provider over TLS.

    tests/signin/run.py [binary] [name...]    the tests whose name contains one of the names

The provider is tests/oidc/provider.py. Every test has a server, a directory and a port of its own,
and they run side by side. Needs Python and the `openssl` program. When a server ends, none of the
passwords, codes, tokens and cookies of its test may be in its log.
"""

import collections
import concurrent.futures
import hashlib
import http.client
import http.cookies
import json
import os
import re
import random
import secrets
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "tests" / "oidc"))

import waiting  # noqa: E402

from provider import Provider  # noqa: E402

BINARY = ROOT / "build" / "blood-source"
API = "/api/blood-source/v1/"
BEGIN = "/user/oauth2/oidc"
CALLBACK = BEGIN + "/callback"
PUBLIC = "https://git.example.com"
PASSWORD = "correct horse battery"


class Reply:
    def __init__(self, answer):
        self.status, self.body, self.headers = answer.status, answer.read(), answer.headers

    def json(self):
        return json.loads(self.body)

    def __getitem__(self, name):
        return self.headers.get(name)

    def cookies(self):
        """Every Set-Cookie line, by name."""
        out = {}
        for line in self.headers.get_all("Set-Cookie") or []:
            out.update(http.cookies.SimpleCookie(line))
        return out


class Server:
    """A running server with its data, whose log is searched for secrets when it ends."""

    def __init__(self, provider=None, public_url=PUBLIC, more=None, directory=None):
        self.directory = tempfile.TemporaryDirectory(prefix="blood-source-signin-", dir=directory)
        self.data = Path(self.directory.name) / "data"
        self.public_url = public_url
        self.secrets = [PASSWORD]
        self.provider = provider
        env = dict(more or {})
        if public_url:
            env["BLOOD_SOURCE_PUBLIC_URL"] = public_url
        if provider:
            secret = "a secret for the client"
            provider.register("forge", secret, [public_url + CALLBACK])
            env.update(BLOOD_SOURCE_OIDC_ISSUER=provider.issuer, BLOOD_SOURCE_OIDC_CLIENT_ID="forge", BLOOD_SOURCE_OIDC_CLIENT_SECRET=secret,
                       BLOOD_SOURCE_OIDC_NAME="Example ID", BLOOD_SOURCE_OIDC_CA_FILE=provider.authority.file)
        self.lines, self.env = [], env
        self.start()

    def start(self):
        self.port = None
        self.process = subprocess.Popen(
            [str(BINARY), "serve", "--data", str(self.data), "--listen", "127.0.0.1:0", "--log-format", "json", "--log-level", "trace"],
            env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        for line in self.process.stderr:
            self.lines.append(line)
            if '"msg":"listening"' in line:
                self.port = int(json.loads(line)["fields"]["address"].rsplit(":", 1)[1])
                break
        if not self.port:
            raise AssertionError("the server did not start:\n" + "".join(self.lines))
        self.reader = threading.Thread(target=lambda: self.lines.extend(self.process.stderr), daemon=True)
        self.reader.start()

    def kill(self):
        """Ends the server as a power cut would, and starts it again on the same data."""
        self.process.kill()
        self.process.wait(30)
        self.reader.join(10)
        self.process.stderr.close()
        self.start()

    def __enter__(self):
        return self

    def __exit__(self, kind, *_):
        self.process.terminate()
        code = self.process.wait(30)
        self.reader.join(10)
        self.process.stderr.close()
        self.directory.cleanup()
        if kind is None:
            assert code == 0, f"the server ended with {code}:\n" + "".join(self.lines)
            log = "".join(self.lines)
            assert log.count('"msg":"request"') > 0
            for word in self.secrets + (self.provider.secrets if self.provider else []):
                for form in {word, urllib.parse.quote(word), urllib.parse.quote_plus(word)}:
                    assert form not in log, f"{word!r} is in the log"

    def sql(self, statement, *values):
        """Changes or reads the database beside the server, for what would take minutes or days."""
        db = sqlite3.connect(self.data / "blood-source.db", timeout=20)
        try:
            with db:
                return db.execute(statement, values).fetchall()
        finally:
            db.close()

    def invite(self, email=None, is_admin=False):
        """The code of a new invitation, as the command line would make it."""
        code = secrets.token_urlsafe(32)
        now = int(time.time() * 1000)
        self.sql("INSERT INTO invitations(code_hash, email_key, is_admin, created_at, expires_at) VALUES(?, ?, ?, ?, ?)",
                 hashlib.sha256(code.encode()).digest(), email, int(is_admin), now, now + 86_400_000)
        self.secrets.append(code)
        return code

    def browser(self):
        return Browser(self)

    def person(self, name):
        """A new account with a password, and the browser that is signed in to it."""
        b = self.browser()
        r = b.accept(self.invite(), name)
        assert r.status == 201, r.body
        return b


class Browser:
    """Keeps cookies and sends what a browser sends from a page of the server."""

    def __init__(self, server):
        self.server = server
        self.cookies = {}
        self.origin = {"Origin": server.public_url or f"http://127.0.0.1:{server.port}"}

    def ask(self, method, path, body=None, headers=None):
        link = http.client.HTTPConnection("127.0.0.1", self.server.port, timeout=40)
        try:
            all_headers = {**(self.origin if method != "GET" else {}), **(headers or {})}
            if self.cookies:
                all_headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
            if body is not None:
                body = json.dumps(body)
                all_headers["Content-Type"] = "application/json"
            link.request(method, path, body=body, headers={k: v for k, v in all_headers.items() if v is not None})
            reply = Reply(link.getresponse())
        finally:
            link.close()
        for name, c in reply.cookies().items():
            if c["max-age"] == "0":
                self.cookies.pop(name, None)
            else:
                self.cookies[name] = c.value
                self.server.secrets.append(c.value)
        return reply

    def api(self, method, path, body=None, headers=None):
        return self.ask(method, API + path, body, headers)

    def accept(self, code, name, password=PASSWORD):
        return self.api("POST", "invitation/accept", {"code": code, "name": name, "password": password})

    def sign_in(self, name, password=PASSWORD, **more):
        return self.api("POST", "session", {"name": name, "password": password, **more})

    def name(self):
        """Who is signed in, or None."""
        r = self.api("GET", "session")
        assert r.status in (200, 401), r.status
        return r.json()["name"] if r.status == 200 else None

    def leave(self, redirect_to=None, invitation=None):
        """Goes to the provider. Answers its address."""
        if invitation:
            r = self.api("POST", "sign-in", {"invitation": invitation, "return_to": redirect_to or "/"})
            assert r.status == 200, r.body
            address = r.json()["address"]
        else:
            r = self.ask("GET", BEGIN + ("?" + urllib.parse.urlencode({"redirect_to": redirect_to}) if redirect_to else ""))
            assert r.status == 303 and r["Referrer-Policy"] == "no-referrer", (r.status, r["Location"])
            address = r["Location"]
        assert address.startswith(self.server.provider.issuer + "/authorize?"), address
        query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(address).query))
        self.server.secrets += [query["state"], query["nonce"]]
        return address

    def connect(self, password=None):
        """Goes to the provider to connect it to the account. Answers its address."""
        r = self.api("POST", "identities", {"password": password})
        assert r.status == 200, r.body
        address = r.json()["address"]
        query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(address).query))
        self.server.secrets += [query["state"], query["nonce"]]
        return address

    def back(self, address):
        """Follows the provider back to the server. Answers where that leads."""
        assert address.startswith(self.server.public_url + CALLBACK + "?"), address
        r = self.ask("GET", address[len(self.server.public_url):])
        assert r.status == 303 and r["Referrer-Policy"] == "no-referrer" and r.body == b""
        return r["Location"]

    def through_provider(self, **options):
        return self.back(self.server.provider.authorize(self.leave(**options)))


class SignIn(unittest.TestCase):
    maxDiff = None

    def test_from_invitation_to_signing_out(self):
        with Provider() as p, Server(p) as s:
            code = s.invite(is_admin=True)
            b = s.browser()
            self.assertEqual(b.api("GET", "sign-in").json(), {"provider": {"name": "Example ID", "address": BEGIN}, "password": False})
            seen = b.api("POST", "invitation", {"code": code}).json()
            self.assertEqual((seen["email"], seen["is_admin"]), (None, True))
            self.assertEqual(sorted(seen), ["email", "expires_at", "is_admin"])

            self.assertEqual(b.through_provider(invitation=code), "/")
            self.assertEqual(b.api("GET", "session").json(), {"name": "ada", "full_name": "Ada Lovelace", "is_admin": True})
            self.assertEqual(b.api("DELETE", "session").status, 204)
            self.assertEqual(b.cookies, {})
            self.assertIsNone(b.name())
            # The invitation is used up.
            self.assertEqual(s.browser().api("POST", "invitation", {"code": code}).status, 403)

            # The provider has another name and address for the same person: still the same account.
            p.person.update(preferred_username="countess", email="countess@example.com")
            other = s.browser()
            self.assertEqual(other.through_provider(redirect_to="/ada/engine?tab=a&b=1"), "/ada/engine?tab=a&b=1")
            self.assertEqual(other.name(), "ada")
            self.assertEqual(s.sql("SELECT count(*) FROM accounts WHERE id > 0"), [(1,)])

    def test_nobody_gets_in_without_an_invitation(self):
        with Provider() as p, Server(p) as s:
            b = s.browser()
            self.assertEqual(b.through_provider(redirect_to="/x"), "/user/login?error=needs-invitation&redirect_to=%2Fx")
            self.assertIsNone(b.name())
            # The same address as an account proves nothing about who somebody is.
            p.person = {"sub": "owner", "email": "ada@example.com", "email_verified": True, "preferred_username": "ada"}
            self.assertEqual(b.through_provider(invitation=s.invite()), "/")
            p.person = {**p.person, "sub": "somebody else"}
            thief = s.browser()
            self.assertEqual(thief.through_provider(), "/user/login?error=needs-invitation")
            # With an invitation they get an account of their own, never the one with the address.
            self.assertNotEqual(thief.through_provider(invitation=s.invite()), "")
            self.assertNotEqual(thief.name(), "ada")
            self.assertEqual(b.name(), "ada")

    def test_invitation_for_one_address(self):
        with Provider() as p, Server(p) as s:
            code = s.invite(email="ada@example.com")
            b = s.browser()
            self.assertEqual(b.api("POST", "invitation", {"code": code}).json()["email"], "ada@example.com")
            self.assertEqual(b.accept(code, "ada").status, 403)
            p.person["email_verified"] = False
            self.assertEqual(b.through_provider(invitation=code), "/user/login?error=other-email")
            p.person.update(email="eve@example.com", email_verified=True)
            self.assertEqual(b.through_provider(invitation=code), "/user/login?error=other-email")
            p.person["email"] = "Ada@Example.com"
            self.assertEqual(b.through_provider(invitation=code), "/")
            self.assertEqual(b.api("POST", "sign-in", {"invitation": code}).status, 403)

    def test_state_is_good_once_in_one_browser_for_ten_minutes(self):
        expired = "/user/login?error=expired"
        with Provider() as p, Server(p) as s:
            b = s.browser()
            self.assertEqual(b.through_provider(invitation=s.invite()), "/")
            b.api("DELETE", "session")

            address = b.leave()
            kept = dict(b.cookies)
            back = p.authorize(address)
            self.assertEqual(b.back(back), "/")
            replayed = s.browser()
            replayed.cookies = kept
            self.assertEqual(replayed.back(back), expired)
            self.assertIsNone(replayed.name())

            # Somebody is sent a link that would sign them in to the account of another.
            victim = s.browser()
            attacker = p.authorize(s.browser().leave())
            self.assertEqual(victim.back(attacker), expired)
            victim.leave()
            self.assertEqual(victim.back(attacker), expired)
            self.assertIsNone(victim.name())

            late = s.browser()
            back = p.authorize(late.leave())
            s.sql("UPDATE sign_ins SET expires_at = ?", int(time.time() * 1000) - 1)
            self.assertEqual(late.back(back), expired)
            self.assertEqual(s.browser().back(PUBLIC + CALLBACK + "?"), expired)

    def test_answers_that_prove_nothing(self):
        with Provider() as p, Server(p) as s:
            code = s.invite()
            b = s.browser()
            p.wrong.claims = {"nonce": "another"}
            self.assertEqual(b.through_provider(invitation=code), "/user/login?error=provider-untrusted")
            p.reset()
            p.wrong.foreign = True
            self.assertEqual(b.through_provider(invitation=code), "/user/login?error=provider-untrusted")
            p.reset()
            back = p.authorize(b.leave())
            self.assertEqual(b.back(re.sub("code=[^&]*", "code=made-up", back)), "/user/login?error=provider-refused")
            state = re.search("state=([^&]*)", b.leave())[1]
            told = b.back(f"{PUBLIC}{CALLBACK}?state={state}&error=access_denied&error_description=evil")
            self.assertEqual(told, "/user/login?error=cancelled")
            self.assertIsNone(b.name())
            self.assertEqual(s.sql("SELECT count(*) FROM accounts WHERE id > 0"), [(0,)])

    def test_provider_that_is_down(self):
        with Provider() as p, Server(p) as s:
            s.person("ada")
            p.replies["/.well-known/openid-configuration"] = lambda h: h.reply(500, {"error": "secret details"})
            b = s.browser()
            self.assertEqual(b.ask("GET", BEGIN + "?redirect_to=/x")["Location"], "/user/login?error=provider-down&redirect_to=%2Fx")
            r = b.api("POST", "sign-in", {"invitation": s.invite()})
            self.assertEqual(r.status, 503)
            self.assertNotIn(b"secret details", r.body)
            # Whoever has a password still gets in.
            self.assertEqual(b.sign_in("ada").status, 200)
            self.assertEqual(b.name(), "ada")

    def test_sessions_go_on_without_the_provider(self):
        p = Provider()
        with p, Server(p) as s:
            b = s.browser()
            self.assertEqual(b.through_provider(invitation=s.invite()), "/")
            p.server.shutdown()
            p.server.server_close()
            self.assertEqual(b.name(), "ada")

    def test_disabled_account(self):
        with Provider() as p, Server(p) as s:
            b = s.browser()
            b.through_provider(invitation=s.invite())
            s.person("bob")
            s.sql("UPDATE accounts SET disabled_at = 1")
            self.assertIsNone(b.name())
            # Said after the provider vouched for the person. A password gets the usual answer.
            self.assertEqual(s.browser().through_provider(), "/user/login?error=disabled")
            wrong, right = s.browser().sign_in("bob", "wrong password here"), s.browser().sign_in("bob")
            self.assertEqual((right.status, right.body), (wrong.status, wrong.body))
            self.assertEqual(right.status, 401)

    def test_an_invitation_with_everything_optional(self):
        with Server() as s:
            b = s.browser()
            r = b.api("POST", "invitation/accept", {
                "code": s.invite(), "name": "ada", "password": PASSWORD, "full_name": "Ada Lovelace", "email": "ada@example.com"})
            self.assertEqual((r.status, r.json()["name"]), (201, "ada"))
            self.assertEqual(b.api("GET", "session").json(), {"name": "ada", "full_name": "Ada Lovelace", "is_admin": False})
            # Nobody has shown that the address is theirs.
            self.assertEqual(s.sql("SELECT address, verified_at FROM emails"), [("ada@example.com", None)])

    def test_passwords(self):
        with Server() as s:
            ada = s.person("ada")
            b = s.browser()
            self.assertEqual(b.api("GET", "sign-in").json(), {"provider": None, "password": True})
            self.assertEqual(b.ask("GET", BEGIN)["Location"], "/user/login?error=provider-setup")
            wrong, unknown = b.sign_in("ada", "wrong password here"), b.sign_in("nobody", "wrong password here")
            self.assertEqual((wrong.status, wrong.body), (401, unknown.body))
            self.assertEqual(unknown.status, 401)
            self.assertEqual(b.cookies, {})
            r = b.sign_in("ADA")
            self.assertEqual((r.status, r.json()), (200, {"name": "ada", "return_to": "/"}))

            # A new password ends the other sessions, and needs the old one.
            change = {"current": "not the old one", "password": "another horse battery"}
            s.secrets.append(change["password"])
            self.assertEqual(b.api("PUT", "password", change).status, 401)
            change["current"] = PASSWORD
            self.assertEqual(b.api("PUT", "password", {**change, "password": "short"}).status, 422)
            self.assertEqual(ada.name(), "ada")
            self.assertEqual(b.api("PUT", "password", change).status, 204)
            self.assertEqual((ada.name(), b.name()), (None, "ada"))
            self.assertEqual(s.browser().sign_in("ada").status, 401)

    def test_guessing_gets_slow(self):
        with Server() as s:
            s.person("ada")
            s.sql("DELETE FROM sessions")
            guesses = s.browser()
            for _ in range(10):
                self.assertEqual(guesses.sign_in("ada", "wrong password here").status, 401)
            # The first wait is a second, and on a busy machine that is over before the next answer. So the failures are a minute younger.
            s.sql("UPDATE sign_in_failures SET last_at = last_at + 60000")
            # The right password has to wait as well, or the waiting would tell which one it is.
            replies = [guesses.sign_in("ada", "wrong password here"), guesses.sign_in("ada")]
            self.assertEqual(replies[-1].status, 429, [r.status for r in replies])
            self.assertGreaterEqual(int(replies[-1]["Retry-After"]), 1)
            self.assertIn("Try again in", replies[-1].json()["message"])

    def test_many_guesses_from_many_addresses(self):
        """Whoever is at an address where somebody is signed in goes first, and nobody else has to wait for the guesses."""
        def ask(s, method, path, address, body=None):
            link = http.client.HTTPConnection("127.0.0.1", s.port, timeout=30)
            try:
                began = time.monotonic()
                link.request(method, path, None if body is None else json.dumps(body), {
                    "X-Forwarded-For": address, "Content-Type": "application/json", "Origin": PUBLIC})
                answer = link.getresponse()
                answer.read()
                return answer.status, time.monotonic() - began
            finally:
                link.close()

        with Server(more={"BLOOD_SOURCE_HTTP_TRUSTED_PROXIES": "127.0.0.1"}, directory=waiting.latency_directory()) as s:
            s.person("ada")
            s.sql("UPDATE sessions SET address = '192.0.2.7'")
            stop, busy = threading.Event(), threading.Event()
            seen, changed, ready = collections.Counter(), threading.Condition(), set()

            def guess(n):
                while not stop.is_set():
                    status, _ = ask(s, "POST", API + "session", f"198.51.{n}.{random.randrange(250)}",
                                    {"name": f"n{random.random()}", "password": "wrong password here"})
                    with changed:
                        seen[status] += 1
                        # Let the initial burst of TCP connections settle before measuring the queue.
                        ready.add(n)
                        if len(ready) == len(threads) and seen[401] and seen[503]:
                            busy.set()
                        if status == 401:
                            changed.notify()
                        elif status == 503:
                            # The queue is full. One rejected guess may rejoin when a check finishes.
                            finished = seen[401]
                            changed.wait_for(lambda: stop.is_set() or seen[401] > finished, 30)
            threads = [threading.Thread(target=guess, args=(n,), daemon=True) for n in range(60)]
            for t in threads:
                t.start()
            try:
                if not busy.wait(60):
                    self.fail(f"the queue did not fill: {seen}, {waiting.state(s.data, s.process)}")
                mine, passed = [], []
                for _ in range(5):
                    before = seen[401]
                    mine.append(ask(s, "POST", API + "session", "192.0.2.7", {"name": "ada", "password": PASSWORD}))
                    passed.append(seen[401] - before)
                pages = [ask(s, "GET", "/healthz", "198.51.100.200") for _ in range(20)]
            finally:
                with changed:
                    stop.set()
                    changed.notify_all()
                for t in threads:
                    t.join(30)
            self.assertEqual([status for status, _ in mine], [200] * 5, (mine, seen))
            # Two passwords are checked at once. So only those being checked already are done before, and one or
            # two more beside it, and not the dozens that wait. How long it takes says more about the machine.
            self.assertLessEqual(max(passed), 10, (passed, mine, seen))
            self.assertEqual({status for status, _ in pages}, {200})
            self.assertLess(max(took for _, took in pages), 1, pages)
            # The others are told to come back later, and leave nothing behind.
            self.assertGreater(seen[503], 0, seen)
            self.assertLess(s.sql("SELECT count(*) FROM sign_in_failures")[0][0], 2 * seen[401] + 130)

    def test_cookies(self):
        session = "blood_source"
        for public_url in (PUBLIC, "http://git.example.com:3000"):
            with self.subTest(public_url), Provider() as p, Server(p, public_url) as s:
                secure = public_url.startswith("https")
                prefix = "__Host-" if secure else ""
                b = s.browser()
                begun = b.api("POST", "sign-in", {"invitation": s.invite()})
                address = begun.json()["address"]
                # Its name comes from the state, and does not say it.
                state = re.search("state=([^&]*)", address)[1]
                away = "blood_source_sign_in_" + hashlib.sha256(state.encode()).hexdigest()[:16]
                r = b.ask("GET", p.authorize(address)[len(public_url):])
                for name, reply, seconds in ((away, begun, "600"), (session, r, "7776000"), (away, r, "0")):
                    c = reply.cookies()[prefix + name]
                    self.assertEqual((c["path"], c["samesite"], c["max-age"], c["httponly"], c["domain"]), ("/", "Lax", seconds, True, ""))
                    self.assertEqual(bool(c["secure"]), secure)
                self.assertEqual(list(b.cookies), [prefix + session])

    def test_a_new_session_gets_a_new_secret(self):
        with Server() as s:
            b = s.person("ada")
            name, first = next(iter(b.cookies.items()))
            b.sign_in("ada")
            self.assertNotEqual(b.cookies[name], first)
            # The one before is over, and one that somebody planted is not taken up.
            old = s.browser()
            old.cookies = {name: first}
            self.assertIsNone(old.name())
            planted = s.browser()
            planted.cookies = {name: "A" * 43}
            self.assertEqual(planted.sign_in("ada").status, 200)
            self.assertNotEqual(planted.cookies[name], "A" * 43)

    def test_other_sites_change_nothing(self):
        with Provider() as p, Server(p) as s:
            code = s.invite()
            b = s.person("ada")
            requests = [
                ("POST", "session", {"name": "ada", "password": PASSWORD}), ("DELETE", "session", None),
                ("POST", "invitation/accept", {"code": code, "name": "eve", "password": PASSWORD}),
                ("POST", "sign-in", {"invitation": code}), ("PUT", "password", {"current": PASSWORD, "password": PASSWORD + "2"}),
                ("POST", "identities", {"password": PASSWORD}), ("DELETE", "identities", {"issuer": "x", "subject": "y", "password": PASSWORD}),
            ]
            for method, path, body in requests:
                for headers in ({"Origin": "https://evil.example"}, {"Origin": "null"}, {"Origin": None},
                                {"Sec-Fetch-Site": "cross-site"}, {"Sec-Fetch-Site": "same-site"}):
                    r = b.api(method, path, body, headers)
                    self.assertEqual(r.status, 403, (method, path, headers))
                    self.assertIsNone(r["Set-Cookie"])
            self.assertEqual(b.name(), "ada")
            self.assertEqual(s.sql("SELECT count(*) FROM accounts WHERE id > 0"), [(1,)])

    def test_never_on_to_another_server(self):
        bad = ["//evil.example", "/\\evil.example", "https://evil.example", "/\t/evil.example", "javascript:alert(1)", "/a\r\nX-Evil: 1",
               "evil", "/user/login?x", BEGIN, "/" + "x" * 3000]
        with Provider() as p, Server(p) as s:
            s.person("ada")
            b = s.browser()
            b.through_provider(invitation=s.invite())
            for address in bad:
                self.assertEqual(b.through_provider(redirect_to=address), "/", address)
            self.assertEqual(b.through_provider(redirect_to="/ä b"), "/%C3%A4%20b")
            for address in bad[:4]:
                self.assertEqual(s.browser().sign_in("ada", return_to=address).json()["return_to"], "/", address)

    def test_connecting_a_provider(self):
        page = "/user/settings/sign-in"
        with Provider() as p, Server(p) as s:
            ada = s.person("ada")
            other = s.browser()
            other.sign_in("ada")
            s.person("bob")
            p.person = {"sub": "u9", "email": "Ada@Example.com", "email_verified": True, "preferred_username": "somebody"}
            self.assertEqual(s.browser().through_provider(), "/user/login?error=needs-invitation")

            # An open browser is not enough, and nor is a guess.
            for password in (None, "", "wrong password here"):
                r = ada.api("POST", "identities", {"password": password})
                self.assertEqual((r.status, r["Set-Cookie"]), (401, None))
            self.assertEqual(s.browser().api("POST", "identities", {}).status, 401)
            self.assertEqual(s.sql("SELECT count(*) FROM sign_ins"), [(0,)])

            back = p.authorize(ada.connect(PASSWORD))
            kept = dict(ada.cookies)
            self.assertEqual(ada.back(back), page)
            self.assertEqual(s.sql("SELECT i.subject, a.name FROM identities i JOIN accounts a ON a.id = i.account_id"), [("u9", "ada")])
            self.assertEqual(s.sql("SELECT address, verified_at IS NOT NULL FROM emails"), [("Ada@Example.com", 1)])
            # No new session, and nobody is thrown out: nothing was taken away.
            self.assertEqual((ada.name(), other.name()), ("ada", "ada"))
            self.assertEqual(list(ada.cookies), ["__Host-blood_source"])
            # Once more with the same address of the callback, and the cookie it had.
            ada.cookies = kept
            self.assertEqual(ada.back(back), "/user/login?error=expired")

            fresh = s.browser()
            self.assertEqual(fresh.through_provider(redirect_to="/x"), "/x")
            self.assertEqual(fresh.name(), "ada")

            # Bob cannot have it too, and is told so.
            bob = s.browser()
            bob.sign_in("bob")
            self.assertEqual(bob.back(p.authorize(bob.connect(PASSWORD))), page + "?error=identity-taken")
            self.assertEqual(s.sql("SELECT count(*) FROM identities"), [(1,)])

            identity = {"issuer": p.issuer, "subject": "u9"}
            self.assertEqual(ada.api("DELETE", "identities", identity).status, 401)
            self.assertEqual(bob.api("DELETE", "identities", {**identity, "password": PASSWORD}).status, 404)
            self.assertEqual(ada.api("DELETE", "identities", {**identity, "password": PASSWORD}).status, 204)
            # Whoever came in through the provider is out.
            self.assertEqual((ada.name(), other.name(), fresh.name()), ("ada", None, None))
            self.assertEqual(s.browser().through_provider(), "/user/login?error=needs-invitation")

    def test_connecting_belongs_to_one_session(self):
        page = "/user/settings/sign-in"
        with Provider() as p, Server(p) as s:
            ada, eve = s.person("ada"), s.person("eve")
            # Eve sends Ada the address with which Eve's identity would open Ada's account.
            back = p.authorize(eve.connect(PASSWORD))
            self.assertEqual(ada.back(back), "/user/login?error=expired")
            # Even with Eve's cookie planted in Ada's browser, it is Ada's session that comes back.
            planted = {k: v for k, v in eve.cookies.items() if "sign_in" in k}
            ada.cookies.update(planted)
            self.assertEqual(ada.back(back), page + "?error=expired")
            # The same person in another session, and after signing out and in again.
            back = p.authorize(ada.connect(PASSWORD))
            ada.sign_in("ada")
            self.assertIn("error=expired", ada.back(back))
            back = p.authorize(ada.connect(PASSWORD))
            ada.api("DELETE", "session")
            self.assertEqual(ada.back(back), "/user/login?error=expired")
            ada.sign_in("ada")
            back = p.authorize(ada.connect(PASSWORD))
            s.sql("UPDATE sign_ins SET expires_at = ?", int(time.time() * 1000) - 1)
            self.assertEqual(ada.back(back), "/user/login?error=expired")
            back = p.authorize(ada.connect(PASSWORD))
            s.sql("UPDATE accounts SET disabled_at = 1 WHERE name = 'ada'")
            self.assertIn("error=", ada.back(back))
            self.assertEqual(s.sql("SELECT count(*) FROM identities"), [(0,)])

    def test_without_a_password_the_session_has_to_be_new(self):
        with Provider() as p, Server(p) as s:
            b = s.browser()
            self.assertEqual(b.through_provider(invitation=s.invite()), "/")
            old = {"issuer": p.issuer, "subject": p.person["sub"]}
            self.assertEqual(b.api("DELETE", "identities", old).status, 409)
            s.sql("UPDATE sessions SET created_at = created_at - 601000")
            for method, path, body in (("POST", "identities", {}), ("DELETE", "identities", old), ("PUT", "password", {"password": PASSWORD})):
                r = b.api(method, path, body)
                self.assertEqual((r.status, "Sign in again" in r.json()["message"]), (403, True), path)
            self.assertEqual(b.through_provider(redirect_to="/user/settings/sign-in"), "/user/settings/sign-in")
            self.assertEqual(b.api("PUT", "password", {"password": PASSWORD}).status, 204)
            self.assertEqual(s.browser().sign_in("ada").status, 200)
            self.assertEqual(b.api("DELETE", "identities", {**old, "password": PASSWORD}).status, 204)

    def test_two_at_once_in_one_browser(self):
        with Provider() as p, Server(p) as s:
            ada = s.person("ada")
            first, second = p.authorize(ada.connect(PASSWORD)), p.authorize(ada.leave(redirect_to="/second"))
            self.assertEqual(ada.back(first), "/user/settings/sign-in")
            self.assertEqual(ada.back(second), "/second")
            b = s.browser()
            back = [p.authorize(b.leave(redirect_to=f"/{i}")) for i in range(4)]
            self.assertEqual([b.back(address) for address in back], ["/0", "/1", "/2", "/3"])

    def test_killed_while_somebody_is_at_the_provider(self):
        with Provider() as p, Server(p) as s:
            ada = s.person("ada")
            back = p.authorize(ada.connect(PASSWORD))
            s.kill()
            self.assertEqual(ada.back(back), "/user/settings/sign-in")
            s.kill()
            # What was told to the browser is on disk, and the state is used up.
            self.assertEqual(s.sql("SELECT count(*) FROM identities"), [(1,)])
            self.assertEqual(ada.back(back), "/user/login?error=expired")
            self.assertEqual(s.browser().through_provider(redirect_to="/x"), "/x")

            # Killed while it talks to the provider: nothing happened, and one can start again.
            bob = s.person("bob")
            p.person = {"sub": "b1", "email": "bob@example.com", "email_verified": True}
            back = p.authorize(bob.connect(PASSWORD))
            asked, release = threading.Event(), threading.Event()

            def wait(handler):
                asked.set()
                release.wait(90)
                handler.reply(500, {})

            p.replies["/token"] = wait
            result = []
            thread = threading.Thread(target=lambda: result.append(self.cut(bob, back)))
            thread.start()
            try:
                if not asked.wait(60):
                    self.fail(waiting.state(s.data, s.process))
                s.kill()
            finally:
                release.set()
                thread.join(20)
            self.assertEqual(result, [True])
            p.reset()
            self.assertEqual(s.sql("SELECT count(*) FROM identities"), [(1,)])
            self.assertEqual(bob.back(back), "/user/login?error=expired")
            self.assertEqual(bob.back(p.authorize(bob.connect(PASSWORD))), "/user/settings/sign-in")

    def cut(self, browser, address):
        try:
            browser.back(address)
            return False
        except (http.client.HTTPException, OSError):
            return True

    def test_many_accept_one_invitation(self):
        with Server() as s:
            code = s.invite()
            with concurrent.futures.ThreadPoolExecutor(6) as pool:
                replies = list(pool.map(lambda i: s.browser().accept(code, f"user{i}").status, range(6)))
            # 503: only a few passwords are hashed at a time.
            self.assertEqual(replies.count(201), 1, replies)
            self.assertLessEqual(set(replies), {201, 403, 503})
            self.assertEqual(s.sql("SELECT count(*) FROM accounts WHERE id > 0"), [(1,)])


def main():
    global BINARY
    words = sys.argv[1:]
    if words and words[0].startswith("-"):
        sys.exit(__doc__)
    if words:
        BINARY = Path(words[0]).resolve()
    if not BINARY.is_file():
        sys.exit(f"{BINARY} does not exist. Build it first, or name the binary: tests/signin/run.py BINARY")
    tests = [t for t in unittest.defaultTestLoader.loadTestsFromTestCase(SignIn) if not words[1:] or any(name in t.id() for name in words[1:])]
    if not tests:
        sys.exit("no test has such a name")

    def one(test):
        result, began = unittest.TestResult(), time.monotonic()
        test.run(result)
        return test, result, time.monotonic() - began

    failed = 0
    with concurrent.futures.ThreadPoolExecutor(min(len(tests), 6, len(os.sched_getaffinity(0)))) as pool:
        for job in concurrent.futures.as_completed([pool.submit(one, test) for test in tests]):
            test, result, seconds = job.result()
            problems = [text for _, text in result.errors + result.failures]
            failed += bool(problems)
            print(f"{'FAILED ' if problems else 'ok     '} {test.id().split('.', 1)[1]} ({seconds:.1f} s)", flush=True)
            print("".join(problems), end="", flush=True)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
