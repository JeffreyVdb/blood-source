#!/usr/bin/env python3
"""Checks pkg/copenssl and bs.oidc against a real provider over TLS.

    tests/oidc/run.py [BINARY]           every case
    tests/oidc/run.py [BINARY] tls keys  cases whose name contains one of these
    tests/oidc/run.py --asan             the client with a sanitizer (or --tsan)

Needs `blood`, Python and the `openssl` program. BINARY is a built blood-source: with it, one case
checks what `serve` says when OpenSSL is missing. provider.py is the provider, and other tests may
use it too.

BLOOD_SOURCE_OIDC_CLIENT   a built bs.testing.oidc_client to use instead
"""

import concurrent.futures
import json
import os
import re
import secrets
import shutil
import socket
import ssl
import struct
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import warnings
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
NATIVE = os.path.join(ROOT, "pkg", "copenssl", "native")
sys.path.insert(0, HERE)

from provider import ALGORITHMS, Authority, Provider  # noqa: E402

CALLBACK = "https://git.example.com/-/sign-in/callback?a=b"
CLIENT_ID = "forge:1"
SECRET = "p%w +é/=&s3cret"
CASES = []
SKIPPED = []
CLIENT = None
BINARY = None


def case(f):
    CASES.append(f)
    return f


def skip(why):
    SKIPPED.append(why)


def build(flags):
    path = os.path.join(ROOT, "build", "oidc_client" + "".join(flags))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    subprocess.run(["blood", "build", "bs.testing.oidc_client.main", "-o", path, *flags], cwd=ROOT, check=True)
    return path


class Client:
    """A running oidc_client. When it ends, nothing secret may be in its log or its failures."""

    def __init__(self, provider=None, issuer=None, ca_file=None, client_id=CLIENT_ID, secret=SECRET):
        self.provider = provider
        self.log = tempfile.TemporaryFile("w+")
        self.failures = []
        ca = ca_file or (provider.authority.file if provider else "-")
        self.process = subprocess.Popen(
            [CLIENT, issuer or (provider.issuer if provider else "https://localhost"), client_id, secret, ca],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.log, text=True, bufsize=1,
        )  # fmt: skip

    def __enter__(self):
        return self

    def __exit__(self, kind, *_):
        self.process.stdin.close()
        status = self.process.wait(20)
        self.process.stdout.close()
        self.log.seek(0)
        log = self.log.read()
        self.log.close()
        if kind is None:
            assert status == 0, f"the client ended with {status}: {log}"
            for word in [SECRET, *(self.provider.secrets if self.provider else [])]:
                assert word not in log and not any(word in f for f in self.failures), f"a secret is in the log: {log}"

    def ask(self, *words):
        self.process.stdin.write(" ".join(map(str, words)) + "\n")
        line = self.process.stdout.readline().rstrip("\n")
        assert line, "the client is gone"
        if line.startswith("failure "):
            self.failures.append(line)
        return line

    def start(self):
        """Begins a sign-in and answers the address for the browser and what the caller keeps."""
        kept = {name: secrets.token_urlsafe(32) for name in ("state", "nonce", "verifier")}
        return self.ask("start", CALLBACK, kept["state"], kept["nonce"], kept["verifier"]), kept

    def finish(self, code, kept):
        return self.ask("finish", code, CALLBACK, kept["nonce"], kept["verifier"])

    def sign_in(self):
        """A whole sign-in. Answers the person, or the line with the failure."""
        line, kept = self.start()
        if not line.startswith("url "):
            return line
        back = urllib.parse.urlsplit(self.provider.authorize(line[4:]))
        query = dict(urllib.parse.parse_qsl(back.query))
        assert query["state"] == kept["state"] and query["a"] == "b"
        line = self.finish(query["code"], kept)
        return json.loads(line[7:]) if line.startswith("person ") else line


def provider(**options):
    p = Provider(**options)
    p.register(CLIENT_ID, SECRET, [CALLBACK])
    return p


def refused(got, kind, words):
    assert isinstance(got, str) and got.startswith(f"failure {kind} ") and words in got, f"expected {kind} with {words!r}, got {got!r}"


# Signing in


@case
def sign_in_with_every_algorithm():
    for algorithm in ALGORITHMS:
        with provider(algorithm=algorithm) as p, Client(p) as c:
            got = c.sign_in()
            assert got == {"issuer": p.issuer, "subject": "u1", "email": "ada@example.com", "email_verified": True, "preferred_username": "ada", "name": "Ada Lovelace"}, got
            p.wrong.foreign = True
            refused(c.sign_in(), "Untrusted", "signature of the ID token is wrong")


@case
def sign_in_through_the_address():
    """The way of a browser: the endpoint redirects at once."""

    class Stay(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *_):
            return None

    with provider(path="/realms/a b".replace(" ", "-")) as p, Client(p) as c:
        line, kept = c.start()
        context = ssl.create_default_context(cafile=p.authority.file)
        opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=context), Stay)
        try:
            opener.open(line[4:], timeout=10)
            raise AssertionError("no redirect")
        except urllib.error.HTTPError as e:
            assert e.code == 302, e.read()
            back = e.headers["Location"]
        assert back.startswith(CALLBACK + "&")
        code = urllib.parse.parse_qs(urllib.parse.urlsplit(back).query)["code"][0]
        assert c.finish(code, kept).startswith("person ")


@case
def secret_in_header_or_body():
    with provider() as p:
        for methods, header in ((["client_secret_basic"], True), (["client_secret_post"], False), (["private_key_jwt", "client_secret_post"], False)):
            p.auth_methods = methods
            with Client(p) as c:
                assert c.sign_in()["subject"] == "u1"
            sent = [r for r in p.requests if r[1] == "/token"][-1]
            assert ("Authorization" in sent[3]) == header and ("client_secret" in sent[4]) != header
        p.wrong.metadata = {"token_endpoint_auth_methods_supported": None}
        p.auth_methods = ["client_secret_basic"]
        with Client(p) as c:
            assert c.sign_in()["subject"] == "u1"
        p.wrong.metadata = {"token_endpoint_auth_methods_supported": ["private_key_jwt"]}
        with Client(p) as c:
            refused(c.sign_in(), "Misconfigured", "client_secret_basic")


@case
def tokens_with_wrong_claims():
    now = int(time.time())
    with provider() as p, Client(p) as c:
        for claims, words in (
            ({"iss": "https://evil.example"}, "not from oidc.issuer"),
            ({"iss": p.issuer + "/"}, "not from oidc.issuer"),
            ({"aud": "another"}, "another client"),
            ({"aud": [CLIENT_ID, "another"]}, "several clients"),
            ({"azp": "another"}, "issued to another client"),
            ({"nonce": "another"}, "another sign-in"),
            ({"nonce": None}, "another sign-in"),
            ({"exp": now - 61}, "has expired"),
            ({"exp": None}, "when it expires"),
            ({"iat": now + 300}, "in the future"),
            ({"iat": None}, "when it was issued"),
            ({"sub": None}, "who signed in"),
        ):
            p.wrong.claims = claims
            refused(c.sign_in(), "Untrusted", words)
        p.wrong.claims = {"aud": [CLIENT_ID, "another"], "azp": CLIENT_ID, "exp": now - 30, "iat": now + 30}
        assert c.sign_in()["subject"] == "u1"


@case
def tokens_with_wrong_signatures():
    with provider() as p, Client(p) as c:
        assert c.sign_in()["subject"] == "u1"
        for wrong, words in (
            ({"unsigned": True}, 'signed with "none"'),
            ({"confused": True}, 'signed with "HS256"'),
            ({"confused": True, "header": {"alg": "RS256"}}, "signature of the ID token"),
            ({"unsigned": True, "header": {"alg": "RS256"}}, "cannot be read"),
            ({"foreign": True}, "signature of the ID token is wrong"),
            ({"header": {"alg": "PS256"}}, "does not list"),
            ({"header": {"alg": "ES256"}}, "does not list"),
            ({"header": {"kid": "unknown"}}, "does not list"),
            ({"header": {"crit": ["b64"], "b64": False}}, "rules that are not known"),
            ({"signature": lambda s: s[:-1] + bytes([s[-1] ^ 1])}, "signature of the ID token is wrong"),
            ({"signature": lambda s: s[:-1]}, "signature of the ID token"),
            ({"signature": lambda s: b"\0" * len(s)}, "signature of the ID token"),
        ):
            p.reset()
            for name, value in wrong.items():
                setattr(p.wrong, name, value)
            refused(c.sign_in(), "Untrusted", words)
        p.reset()
        # With one key there is no doubt which it is.
        p.wrong.header = {"kid": None}
        assert c.sign_in()["subject"] == "u1"


@case
def small_rsa_keys():
    with provider() as p, Client(p) as c:
        p.key = p.add_key("RS256", bits=1024)
        refused(c.sign_in(), "Untrusted", "cannot be checked")


# What is remembered


@case
def keys_that_change():
    with provider() as p, Client(p) as c:
        assert c.sign_in()["subject"] == "u1" and c.sign_in()["subject"] == "u1"
        assert p.count("/jwks") == 1 and p.count("/.well-known/openid-configuration") == 1
        c.ask("later", 61)
        old, p.key = p.key, p.add_key("RS256")
        assert c.sign_in()["subject"] == "u1"
        assert p.count("/jwks") == 2
        # A key that nobody knows makes us ask again, but once a minute only.
        p.wrong.header = {"kid": "unknown"}
        for _ in range(3):
            refused(c.sign_in(), "Untrusted", "does not list")
        assert p.count("/jwks") == 2
        c.ask("later", 61)
        for _ in range(3):
            refused(c.sign_in(), "Untrusted", "does not list")
        assert p.count("/jwks") == 3
        # A key that was withdrawn is forgotten after an hour.
        p.reset()
        del p.keys[old.id]
        p.key = old
        c.ask("later", 3601)
        refused(c.sign_in(), "Untrusted", "does not list")
        assert p.count("/jwks") == 4 and p.count("/.well-known/openid-configuration") == 2


@case
def a_provider_that_is_down_for_a_while():
    with provider() as p, Client(p) as c:
        p.replies["/.well-known/openid-configuration"] = lambda h: h.reply(503, {})
        for _ in range(3):
            refused(c.sign_in(), "Unreachable", "status 503")
        assert p.count("/.well-known/openid-configuration") == 1
        p.reset()
        c.ask("later", 6)
        assert c.sign_in()["subject"] == "u1"
        # The keys fail although the list is fresh: once a minute as well.
        p.wrong.header = {"kid": "unknown"}
        p.replies["/jwks"] = lambda h: h.reply(500, {})
        c.ask("later", 61)
        refused(c.sign_in(), "Unreachable", "status 500")
        c.ask("later", 6)
        refused(c.sign_in(), "Untrusted", "does not list")
        assert p.count("/jwks") == 2


@case
def many_at_the_same_time():
    with provider() as p, Client(p) as c:
        assert c.ask("together", 16, "start", CALLBACK, "s", "n", "v") == "16"
        assert p.count("/.well-known/openid-configuration") == 1
        assert c.ask("together", 16, "get", "localhost", p.port, "/jwks", p.authority.file, 5000, 10000) == "16"
        # Nobody waits for a provider that has just failed.
        c.ask("later", 3601)
        p.replies["/.well-known/openid-configuration"] = lambda h: (time.sleep(0.5), h.reply(503, {}))
        begin = time.monotonic()
        assert c.ask("together", 16, "start", CALLBACK, "s", "n", "v") == "0"
        assert time.monotonic() - begin < 4 and p.count("/.well-known/openid-configuration") == 2


# What else the provider answers


@case
def userinfo_when_the_token_has_no_email():
    with provider() as p, Client(p) as c:
        assert c.sign_in()["email"] == "ada@example.com" and p.count("/userinfo") == 0
        p.claims_in_token = []
        got = c.sign_in()
        assert (got["email"], got["email_verified"], got["name"]) == ("ada@example.com", True, "Ada Lovelace") and p.count("/userinfo") == 1
        p.wrong.userinfo = {"email_verified": "true"}
        assert c.sign_in()["email_verified"] is False
        # Never the address of one answer with the word of the other.
        p.claims_in_token = ["email_verified"]
        p.wrong.userinfo = {"email_verified": None}
        got = c.sign_in()
        assert got["email"] == "ada@example.com" and got["email_verified"] is False
        for sub in ("u2", None):
            p.wrong.userinfo = {"sub": sub}
            refused(c.sign_in(), "Untrusted", "another person")
        p.replies["/userinfo"] = lambda h: h.reply(500, {})
        refused(c.sign_in(), "Unreachable", "status 500")
    with provider() as p, Client(p) as c:
        p.claims_in_token = []
        p.wrong.metadata = {"userinfo_endpoint": None}
        got = c.sign_in()
        assert got["subject"] == "u1" and got["email"] is None and got["email_verified"] is False


@case
def codes_and_secrets_that_are_refused():
    with provider() as p, Client(p) as c:
        line, kept = c.start()
        code = urllib.parse.parse_qs(urllib.parse.urlsplit(p.authorize(line[4:])).query)["code"][0]
        assert c.finish(code, kept).startswith("person ")
        refused(c.finish(code, kept), "Refused", "used before")
        line, kept = c.start()
        code = urllib.parse.parse_qs(urllib.parse.urlsplit(p.authorize(line[4:])).query)["code"][0]
        refused(c.finish(code, {**kept, "verifier": secrets.token_urlsafe(32)}), "Refused", "does not accept the code")
        refused(c.finish("x" * 5000, kept), "Refused", "without a code")
        with Client(p, secret="wrong") as other:
            refused(other.sign_in(), "Misconfigured", "oidc.client_secret")


@case
def strange_answers_for_the_code():
    huge = b'{"id_token":"' + b"a" * 1_000_000 + b'"}'
    with provider() as p, Client(p) as c:
        for reply, kind, words in (
            (lambda h: h.reply(500, {"error": "x"}), "Unreachable", "status 500"),
            (lambda h: h.reply(403, {"error": "x"}), "Misconfigured", "status 403"),
            (lambda h: h.redirect(p.issuer + "/elsewhere"), "Misconfigured", "status 302"),
            (lambda h: h.reply_bytes(200, b"<html>"), "Misconfigured", "not a JSON object"),
            (lambda h: h.reply_bytes(200, b"[" * 100_000), "Misconfigured", "not a JSON object"),
            (lambda h: h.reply_bytes(200, b""), "Misconfigured", "not a JSON object"),
            (lambda h: h.reply_bytes(200, huge), "Unreachable", "too large"),
            (lambda h: h.reply(200, {"access_token": "x"}), "Untrusted", "no ID token"),
            (lambda h: h.reply(200, {"id_token": "a.b.c"}), "Untrusted", "cannot be read"),
        ):
            p.replies = {"/token": reply}
            refused(c.sign_in(), kind, words)
        assert p.count("/elsewhere") == 0


@case
def strange_descriptions():
    with provider() as p:
        for metadata, words in (
            ({"issuer": "https://evil.example"}, "letter by letter"),
            ({"issuer": None}, "names no issuer"),
            ({"token_endpoint": f"http://localhost:{p.port}/token"}, "token_endpoint"),
            ({"jwks_uri": f"http://localhost:{p.port}/jwks"}, "jwks_uri"),
            ({"authorization_endpoint": "javascript:alert(1)"}, "authorization_endpoint"),
            ({"userinfo_endpoint": "http://localhost/"}, "userinfo_endpoint"),
        ):
            p.wrong.metadata = metadata
            with Client(p) as c:
                refused(c.start()[0], "Misconfigured", words)
        p.reset()
        p.replies["/.well-known/openid-configuration"] = lambda h: h.redirect(p.issuer + "/elsewhere")
        with Client(p) as c:
            refused(c.start()[0], "Misconfigured", "status 302")
        assert p.count("/elsewhere") == 0
        with Client(p, issuer=p.issuer + "/") as c:
            p.reset()
            refused(c.start()[0], "Misconfigured", "letter by letter")


# TLS


@case
def tls_certificates():
    with provider() as p:
        with Client(p, issuer=f"https://127.0.0.1:{p.port}") as c:
            # The address is in the certificate, so only the issuer is wrong.
            refused(c.start()[0], "Misconfigured", "letter by letter")
        with Client(p, ca_file="-") as c:
            refused(c.start()[0], "Unreachable", "is not trusted")
        with tempfile.TemporaryDirectory() as directory, Client(p, ca_file=Authority(directory).file) as c:
            refused(c.start()[0], "Unreachable", "is not trusted")
        with Client(p, ca_file="/nowhere/ca.pem") as c:
            refused(c.start()[0], "Misconfigured", "oidc.ca_file")
        assert p.requests == [] or all(r[1].startswith("/.well-known") for r in p.requests)
    for names in (("DNS:id.example.com",), ("DNS:localhost.example.com",), ("DNS:*",), ("IP:127.0.0.2",), ("DNS:local*",)):
        with provider(names=names) as p, Client(p) as c:
            refused(c.start()[0], "Unreachable", "is not trusted")
            assert p.requests == []
    # The name in the subject does not count, and neither does an address written as a name.
    with provider(names=("DNS:127.0.0.1",), host="127.0.0.1") as p, Client(p) as c:
        refused(c.start()[0], "Unreachable", "is not trusted")
    with provider(host="127.0.0.1") as p, Client(p) as c:
        assert c.sign_in()["subject"] == "u1"


@case
def tls_or_nothing():
    with provider(tls=False) as p, Client(p) as c:
        refused(c.start()[0], "Unreachable", "failed")
        assert p.requests == []
    with Client(issuer="https://nowhere.invalid") as c:
        refused(c.start()[0], "Unreachable", "has no address")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        with Client(issuer=f"https://127.0.0.1:{s.getsockname()[1]}") as c:
            refused(c.start()[0], "Unreachable", "No connection")


class Raw:
    """A TLS server that hands each connection to a function. Without `tls` it stays silent."""

    def __init__(self, authority, talk, tls=True, versions=None):
        self.talk = talk
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER) if tls else None
        if tls:
            self.context.load_cert_chain(authority.certificate(["DNS:localhost"]))
            if versions:
                versions(self.context)
        self.ca = authority.file
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.port = self.listener.getsockname()[1]
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        while True:
            try:
                s, _ = self.listener.accept()
            except OSError:
                return
            threading.Thread(target=self.serve, args=(s,), daemon=True).start()

    def serve(self, s):
        try:
            s.settimeout(10)
            if self.context:
                s = self.context.wrap_socket(s, server_side=True)
                s.recv(65536)
            self.talk(s)
        except OSError:
            pass
        finally:
            s.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.listener.close()


@case
def tls_answers_with_limits():
    def drip(s):
        s.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 1000\r\n\r\n")
        for _ in range(100):
            time.sleep(0.05)
            s.sendall(b"x")

    def drip_head(s):
        for _ in range(100):
            time.sleep(0.05)
            s.sendall(b"H")

    def slam(s):
        s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))

    def send(data):
        return lambda s: s.sendall(data)

    def end(data):
        def talk(s):
            s.sendall(data)
            s.unwrap()

        return talk

    ok = b"HTTP/1.1 200 OK\r\n"
    with tempfile.TemporaryDirectory() as directory, Client() as c:
        authority = Authority(directory)
        for talk, wanted in (
            (send(ok + b"Content-Length: 2\r\n\r\nhi"), "reply 200 2"),
            (send(ok + b"Transfer-Encoding: chunked\r\n\r\n1\r\nh\r\n1;a=b\r\ni\r\n0\r\n\r\n"), "reply 200 2"),
            (end(ok + b"\r\nhello"), "reply 200 5"),
            (send(b"HTTP/1.1 100 Continue\r\n\r\n" + ok + b"Content-Length: 0\r\n\r\n"), "reply 200 0"),
            (send(ok + b"Content-Length: 1000\r\n\r\n" + b"x" * 1000), "reply 200 1000"),
            (send(ok + b"Content-Length: 1001\r\n\r\n" + b"x" * 1001), "failure TooLarge"),
            (send(ok + b"Content-Length: 99999999999999999999\r\n\r\n"), "failure Reply"),
            (send(ok + b"Transfer-Encoding: chunked\r\n\r\n" + b"1ff\r\n" + b"x" * 511 + b"\r\n" + b"1ff\r\n" + b"x" * 511 + b"\r\n0\r\n\r\n"), "failure TooLarge"),
            (end(ok + b"\r\n" + b"x" * 5000), "failure TooLarge"),
            (send(ok + b"X: " + b"x" * 40000 + b"\r\n\r\n"), "failure TooLarge"),
            # Cut in the middle, and an end that nobody confirmed.
            (send(ok + b"Content-Length: 5\r\n\r\nhi"), "failure Cut"),
            (send(ok + b"\r\nhello"), "failure Cut"),
            (send(ok + b"Transfer-Encoding: chunked\r\n\r\n5\r\nhello\r\n"), "failure Cut"),
            (send(b""), "failure Cut"),
            (slam, "failure Cut"),
            (send(b"SSH-2.0-x\r\n\r\n\r\n"), "failure Reply"),
            (drip, "failure Timeout"),
            (drip_head, "failure Timeout"),
        ):
            with Raw(authority, talk) as s:
                begin = time.monotonic()
                got = c.ask("get", "localhost", s.port, "/", s.ca, 700, 1000)
                assert got.startswith(wanted), f"expected {wanted}, got {got}"
                assert time.monotonic() - begin < 2.5
        with Raw(authority, lambda s: time.sleep(3), tls=False) as s:
            assert c.ask("get", "localhost", s.port, "/", s.ca, 500, 1000).startswith("failure Timeout")


@case
def tls_versions():
    def old(context):
        warnings.simplefilter("ignore", DeprecationWarning)
        context.set_ciphers("ALL:@SECLEVEL=0")
        context.minimum_version = ssl.TLSVersion.TLSv1
        context.maximum_version = ssl.TLSVersion.TLSv1_1

    def twelve(context):
        context.maximum_version = ssl.TLSVersion.TLSv1_2

    def answer(s):
        s.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\n\r\n")

    with tempfile.TemporaryDirectory() as directory, Client() as c:
        authority = Authority(directory)
        with Raw(authority, answer, versions=twelve) as s:
            assert c.ask("get", "localhost", s.port, "/", s.ca, 5000, 10) == "reply 200 0"
        with Raw(authority, answer, versions=old) as s:
            got = c.ask("get", "localhost", s.port, "/", s.ca, 5000, 10)
            assert got.startswith("failure Tls"), got


@case
def tls_certificate_that_expired():
    with provider(expired=True) as p, Client(p) as c:
        refused(c.start()[0], "Unreachable", "expired")


# The C code


def compiler():
    return shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")


def compile_c(*arguments):
    done = subprocess.run([compiler(), "-std=c11", *arguments], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


@case
def c_code_without_warnings():
    if not compiler():
        return skip("no C compiler, so the C code was not checked for warnings")
    with tempfile.TemporaryDirectory() as out:
        compile_c("-Wall", "-Wextra", "-Werror", "-O2", "-c", f"{NATIVE}/copenssl.c", "-o", f"{out}/copenssl.o")
        found = subprocess.run([compiler(), "-E", "-x", "c", "-"], input="#include <openssl/ssl.h>", capture_output=True, text=True)
        if found.returncode != 0:
            return skip("no headers of OpenSSL, so our declarations were not compared with them")
        # Its headers call functions deprecated that both versions still have.
        flags = ["-Wall", "-Wextra", "-Werror", "-Wno-deprecated-declarations", "-DCOPENSSL_CHECK_HEADERS"]
        compile_c(*flags, "-fsyntax-only", f"{NATIVE}/copenssl.c")


@case
def c_code_without_the_library():
    if not compiler():
        return skip("no C compiler, so a missing OpenSSL was not tried")
    program = """
        #include <stdint.h>
        #include <stdio.h>
        #include <stddef.h>
        int32_t cos_load(void);
        int32_t cos_random(uint8_t *out, size_t len);
        int64_t cos_last_error(uint8_t *out, size_t len);
        int main(void) {
            uint8_t text[512], bytes[8];
            int first = cos_load(), second = cos_random(bytes, sizeof bytes);
            int64_t len = cos_last_error(text, sizeof text);
            printf("%d %d %.*s", first, second, (int)len, (char *)text);
        }"""
    with tempfile.TemporaryDirectory() as out:
        with open(f"{out}/main.c", "w") as f:
            f.write(program)
        compile_c('-DCOPENSSL_VERSIONS="98","97"', f"{NATIVE}/copenssl.c", f"{out}/main.c", "-o", f"{out}/main", "-ldl", "-lpthread")
        said = subprocess.run([f"{out}/main"], capture_output=True, text=True).stdout
        assert said.startswith("1 1 ") and "98" in said, said


@case
def serve_without_the_library():
    """Libraries of the right name that are not OpenSSL stand in for a system without it."""
    if not BINARY or not compiler():
        return skip("no binary or no C compiler, so serve was not started without OpenSSL")
    with tempfile.TemporaryDirectory() as out:
        with open(f"{out}/empty.c", "w") as f:
            f.write("int blood_source_test_stands_in;\n")
        for name in ("crypto", "ssl"):
            for version in (3, 4):
                compile_c("-shared", "-fPIC", f"{out}/empty.c", "-o", f"{out}/lib{name}.so.{version}")
        env = {"PATH": os.environ["PATH"], "HOME": out, "LD_LIBRARY_PATH": out}
        done = subprocess.run([BINARY, "serve", "--data", f"{out}/data", "--listen", "127.0.0.1:0"], env=env, capture_output=True, text=True, timeout=20)
        assert done.returncode == 1 and "OpenSSL cannot be used" in done.stderr and "Install OpenSSL 3.0 or newer" in done.stderr, done.stderr
        assert not os.path.exists(f"{out}/data"), "the data directory was created all the same"


def run(f):
    begin = time.monotonic()
    try:
        f()
        return None, time.monotonic() - begin
    except Exception:
        return traceback.format_exc(), time.monotonic() - begin


def main():
    global CLIENT, BINARY
    flags = [a for a in sys.argv[1:] if a in ("--asan", "--tsan")]
    names = [a for a in sys.argv[1:] if a not in flags]
    if names and os.path.isfile(names[0]):
        BINARY = os.path.abspath(names.pop(0))
    CLIENT = os.path.abspath(os.environ["BLOOD_SOURCE_OIDC_CLIENT"]) if "BLOOD_SOURCE_OIDC_CLIENT" in os.environ else build(flags)
    wanted = [f for f in CASES if not names or any(re.search(n, f.__name__) for n in names)]
    if not wanted:
        sys.exit("no case has such a name")
    failed = 0
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        for f, job in [(f, pool.submit(run, f)) for f in wanted]:
            error, seconds = job.result()
            print(f"{'FAILED' if error else 'ok':7} {f.__name__} ({seconds:.1f} s)" + (f"\n{error}" if error else ""), flush=True)
            failed += bool(error)
    for why in SKIPPED:
        print(f"SKIPPED: {why}")
    print(f"{len(wanted)} cases, {failed} failed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
