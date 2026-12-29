#!/usr/bin/env python3
"""Runs the real blood-source server and talks to it over real sockets.

    tests/server/run.py [binary] [name...]    the tests whose name contains one of the names

Every test has a directory and a port of its own, and they run side by side. Python's standard
library only.
"""

import base64
import concurrent.futures
import gzip
import hashlib
import hmac
import http.client
import http.server
import json
import os
import re
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ports import reserve  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
BINARY = ROOT / "build" / "blood-source"
STATUS = "/api/blood-source/v1/status"
CODES = (ROOT / "server" / "src" / "errors" / "codes.txt").read_text()


def run(*words, cwd):
    """Runs a command to its end, with nothing in its environment."""
    return subprocess.run([str(BINARY), *map(str, words)], cwd=cwd, env={}, stdin=subprocess.DEVNULL,
                          capture_output=True, encoding="utf-8", timeout=30)


class Reply:
    def __init__(self, answer):
        self.status, self.body, self.headers = answer.status, answer.read(), answer.headers

    def json(self):
        return json.loads(self.body)

    def __getitem__(self, name):
        return self.headers.get(name)


class Server:
    """A running server with a JSON log. Every line it wrote is checked when it ends."""

    def __init__(self, data, *options, listen="127.0.0.1:0"):
        self.lines = []
        self.changed = threading.Condition()
        self.process = subprocess.Popen(
            [str(BINARY), "serve", "--data", str(data), "--listen", listen, "--log-format", "json", *options],
            env={}, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()

    def _read(self):
        for raw in self.process.stderr:
            with self.changed:
                self.lines.append(raw.decode("utf-8", "strict"))
                self.changed.notify_all()
        with self.changed:
            self.lines.append(None)
            self.changed.notify_all()

    def text(self):
        with self.changed:
            return "".join(line for line in self.lines if line)

    def log(self):
        return [json.loads(line) for line in self.text().splitlines()]

    def wait_for(self, msg, seconds=20):
        """The first entry with this message."""
        with self.changed:
            end = time.monotonic() + seconds
            while True:
                for line in self.lines:
                    if line and f'"msg":"{msg}' in line:
                        return json.loads(line)
                if None in self.lines or not self.changed.wait(end - time.monotonic()):
                    raise AssertionError(f"no {msg!r} in the log:\n" + "".join(filter(None, self.lines)))

    @property
    def port(self):
        return int(self.wait_for("listening")["fields"]["address"].rsplit(":", 1)[1])

    def requests(self):
        return [entry["fields"] for entry in self.log() if entry["msg"] == "request"]

    def ask(self, path, method="GET", headers=None, body=None):
        link = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        try:
            link.request(method, path, body=body, headers=headers or {})
            return Reply(link.getresponse())
        finally:
            link.close()

    def raw(self, data, receive=None):
        """Sends bytes as they are, and returns everything that comes back."""
        with socket.create_connection(("127.0.0.1", self.port), timeout=20) as s:
            got = b""
            try:
                s.sendall(data)
                s.shutdown(socket.SHUT_WR)
                while part := s.recv(65536):
                    got += part
            except ConnectionError:
                pass
            return got

    def proc(self, field):
        found = re.search(rf"^{field}:\s+(\d+)", Path(f"/proc/{self.process.pid}/status").read_text(), re.M)
        return int(found[1])

    def files(self):
        return len(os.listdir(f"/proc/{self.process.pid}/fd"))

    def signal(self, which=signal.SIGTERM):
        self.process.send_signal(which)

    def end(self, seconds=30):
        """Waits for the end and returns the exit code."""
        code = self.process.wait(seconds)
        self.reader.join(10)
        self.process.stderr.close()
        return code


class Case(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="blood-source-server-")
        self.addCleanup(temporary.cleanup)
        self.dir = Path(temporary.name).resolve()
        self.data = self.dir / "data"

    def serve(self, *options, data=None, **settings):
        server = Server(data or self.data, *options, **settings)

        def stop():
            if server.process.returncode is None:
                server.process.kill()
                server.end()
        self.addCleanup(stop)
        self.assertGreater(server.port, 0)
        return server

    def lived_in(self, *options, **settings):
        """A server with an account. The start page of a new one leads to its setup (tests/setup)."""
        server = self.serve(*options, **settings)
        r = run("admin", "person", "create", "ada", "--data", self.data, cwd=self.dir)
        self.assertEqual(r.returncode, 0, r.stderr)
        return server

    def stop(self, server):
        """A clean end: exit code 0, whole log lines, and nothing left in SQLite's own log."""
        server.signal()
        self.assertEqual(server.end(), 0, server.text())
        self.assertEqual(server.log()[-1]["msg"], "stopped")
        self.assertFalse((self.data / "blood-source.db-wal").exists(), "the database was not closed")

    def refused(self, *words, code=1):
        """Runs a command that has to fail, and returns what it said."""
        r = run(*words, cwd=self.dir)
        self.assertEqual((r.returncode, r.stdout), (code, ""), r.stderr)
        self.assertNotIn("trap", r.stderr)
        return r.stderr

    def is_error(self, reply, status):
        """An error as the API gives it."""
        self.assertEqual((reply.status, reply["Content-Type"]), (status, "application/json"))
        self.assertEqual(set(reply.json()), {"message", "url", "code", "values"})
        self.assertIn("\n%s {" % reply.json()["code"], CODES)
        self.assertIsInstance(reply.json()["values"], dict)
        self.assertTrue(reply.json()["message"])

    def tree(self):
        """Every file of the data directory with its content."""
        return {str(p.relative_to(self.data)): p.read_bytes() if p.is_file() else None for p in self.data.rglob("*")}


class Start(Case):
    def test_first_start(self):
        for name, make in [("missing/deeper", False), ("empty", True)]:
            with self.subTest(directory=name):
                self.data = self.dir / name
                if make:
                    self.data.mkdir(mode=0o700)
                server = self.serve()
                entry = server.log()[0]
                self.assertEqual((entry["msg"], entry["fields"]["data"]), ("starting", str(self.data)))
                self.assertTrue(entry["fields"]["version"])
                created = server.wait_for("created the database")["fields"]
                self.assertEqual((created["from"], created["snapshot"]), (0, "none"))
                self.assertEqual(server.ask("/readyz").status, 200)
                self.assertEqual(self.data.stat().st_mode & 0o777, 0o700)
                self.stop(server)
                again = self.serve()
                self.assertEqual(again.wait_for("the database is up to date")["fields"]["schema"], created["schema"])
                self.stop(again)

    def test_second_server_on_one_directory(self):
        first = self.serve()
        said = self.refused("serve", "--data", self.data, "--listen", "127.0.0.1:0")
        self.assertIn(f"in use by process {first.process.pid}", said)
        self.assertEqual(first.ask("/readyz").status, 200)
        self.stop(first)

    def test_newer_database(self):
        self.stop(self.serve())
        with sqlite3.connect(self.data / "blood-source.db") as db:
            columns = [row[1] for row in db.execute("PRAGMA table_info(schema_migrations)")]
            values = ", ".join({"version": "999", "name": "'later'"}.get(c, c) for c in columns)
            db.execute(f"INSERT INTO schema_migrations ({', '.join(columns)}) SELECT {values} FROM schema_migrations LIMIT 1")
        db.close()
        before = (self.data / "blood-source.db").read_bytes()
        for words in (["serve", "--listen", "127.0.0.1:0"], ["migrate"], ["migrate", "--status", "--json"]):
            self.assertIn("newer than this program", self.refused(*words, "--data", self.data))
        self.assertEqual((self.data / "blood-source.db").read_bytes(), before)


class Answers(Case):
    def test_health_ready_status(self):
        server = self.serve()
        ids = set()
        for path in ("/healthz", "/readyz", STATUS):
            reply = server.ask(path, headers={"Origin": "https://example.org", "X-Request-Id": "mine"})
            self.assertEqual((reply.status, reply["Content-Type"]), (200, "application/json"))
            self.assertEqual((reply["Cache-Control"], reply["X-Content-Type-Options"]), ("no-store", "nosniff"))
            self.assertIn("default-src 'none'", reply["Content-Security-Policy"])
            self.assertFalse([name for name in reply.headers if name.lower().startswith("access-control")])
            self.assertRegex(reply["X-Request-Id"], r"^[0-9a-f]{32}$")
            ids.add(reply["X-Request-Id"])
            head = server.ask(path, "HEAD")
            self.assertEqual((head.status, head.body, head["Content-Length"]), (200, b"", str(len(reply.body))))
            wrong = server.ask(path, "DELETE")
            self.is_error(wrong, 405)
            self.assertEqual(wrong["Allow"], "GET, HEAD")
        self.assertEqual(len(ids), 3)
        status = server.ask(STATUS).json()
        version = json.loads(run("version", "--json", cwd=self.dir).stdout)
        self.assertEqual(status, {**version, "ready": True, "schema": status["schema"]})
        self.assertGreater(status["schema"], 0)
        self.stop(server)

        routes = [entry["route"] for entry in server.requests() if entry["status"] == 200]
        self.assertEqual(routes, [STATUS] * 3, "health checks do not belong in the log")
        self.assertTrue(ids & {entry["request_id"] for entry in server.requests()})

    def test_page(self):
        server = self.lived_in()
        page = server.ask("/")
        self.assertEqual((page.status, page["Content-Type"]), (200, "text/html; charset=utf-8"))
        self.assertIn("script-src 'self'", page["Content-Security-Policy"])
        self.assertEqual(len(page.headers.get_all("Content-Security-Policy")), 1)
        self.assertEqual(page["Cache-Control"], "no-cache")
        self.assertEqual(server.ask("/ada/engine/src/branch/main?x=1", headers={"Accept": "text/html"}).body, page.body)
        head = server.ask("/", "HEAD")
        self.assertEqual((head.body, head["Content-Length"]), (b"", str(len(page.body))))

        files = re.findall(r'(?:src|href)="(/assets/[^"]+)"', page.body.decode())
        self.assertTrue(files)
        for path in ["/", *(path for path in files if path.endswith((".js", ".css")))]:
            plain = server.ask(path, headers={"Accept-Encoding": "identity"})
            self.assertEqual((plain.status, plain["Content-Encoding"]), (200, None))
            zipped = server.ask(path, headers={"Accept-Encoding": "gzip"})
            if len(plain.body) < 1000 and zipped["Content-Encoding"] is None:
                # Some chunks are so small that packing makes them larger.
                self.assertEqual(zipped.body, plain.body)
                continue
            self.assertEqual(zipped["Content-Encoding"], "gzip")
            self.assertEqual(gzip.decompress(zipped.body), plain.body)
            brotli = server.ask(path, headers={"Accept-Encoding": "gzip, deflate, br"})
            self.assertEqual(brotli["Content-Encoding"], "br")
            self.assertLess(len(brotli.body), len(plain.body))
            self.assertIn("Accept-Encoding", brotli["Vary"])
            self.assertEqual(len({plain["ETag"], zipped["ETag"], brotli["ETag"]}), 3)
            known = server.ask(path, headers={"Accept-Encoding": "br", "If-None-Match": brotli["ETag"]})
            self.assertEqual((known.status, known.body, known["Content-Length"]), (304, b"", None))
            self.assertEqual(known["Content-Security-Policy"], plain["Content-Security-Policy"])
            if path != "/":
                self.assertIn("immutable", plain["Cache-Control"])
        script = next(path for path in files if path.endswith(".js"))
        self.assertTrue(server.ask(script)["Content-Type"].startswith("text/javascript"))
        self.assertEqual(server.ask("/", "POST").status, 405)
        self.stop(server)

    def test_no_way_out_of_the_files(self):
        server = self.lived_in()
        page = server.ask("/").body
        ups = ["..", "%2e%2e", "%2E%2e", ".%2e", "..%2f..", "..%5c..", "..\\..", "%252e%252e", "%c0%ae%c0%ae", "..%00"]
        for up in ups:
            for path in (f"/assets/{up}/{up}/{up}/etc/passwd", f"/{up}/{up}/{up}/{up}/etc/passwd", f"//{up}/blood-source.db"):
                got = server.raw(f"GET {path} HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n".encode())
                head, _, body = got.partition(b"\r\n\r\n")
                self.assertRegex(head, rb"^HTTP/1.1 (200|400|404) ", path)
                self.assertNotIn(b"root:", got)
                self.assertNotIn(b"SQLite format", got)
                if head.startswith(b"HTTP/1.1 200"):
                    self.assertEqual(body, page, path)
                    self.assertFalse(path.startswith("/assets/"), path)
        self.stop(server)

    def test_hostile_requests_do_not_end_the_process(self):
        server = self.serve()
        start = b"GET " + STATUS.encode() + b" HTTP/1.1\r\nHost: x\r\n"
        for data in (
            b"\0" * 5000, b"\r\n\r\n\r\n", b"GET\r\n\r\n", b"GET  HTTP/1.1\r\n\r\n", b"GET / HTTP/9.9\r\nHost: x\r\n\r\n",
            b"GET " + b"/" * 40000 + b" HTTP/1.1\r\nHost: x\r\n\r\n", b"GET /\xff\xfe%ff%zz%\x80 HTTP/1.1\r\nHost: x\r\n\r\n",
            b"GET /api/%ff%zz% HTTP/1.1\r\nHost: x\r\n\r\n", b"GET http://user:pass@x/api/v1/a HTTP/1.1\r\nHost: x\r\n\r\n",
            b"OPTIONS * HTTP/1.1\r\nHost: x\r\n\r\n", b"CONNECT x:1 HTTP/1.1\r\nHost: x\r\n\r\n", b"PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n",
            start + b"Accept-Encoding: ;;q=,,br;q=9999999999999999999999\r\nAccept: ;q=\xff,/;\r\nIf-None-Match: \xff\"\r\n\r\n",
            start + b"X: y\r\n" * 5000 + b"\r\n", start + b"Content-Length: 99999999999999999999999\r\n\r\n",
            start + b"Content-Length: 18446744073709551615\r\n\r\nx", start + b"Content-Length: -1\r\n\r\n",
            start + b"Transfer-Encoding: chunked\r\n\r\nffffffffffffffff\r\nx", start + b"Transfer-Encoding: chunked\r\n\r\nzz\r\n",
            b"GET / HTTP/1.1\r\nHost: x\r\nAccept: text/html;q=0.99999999999,*/*;q=\r\nAccept-Encoding: br;q=0.9;q=\xe2\x82\xac\r\n\r\n",
        ):
            server.raw(data)
            self.assertIsNone(server.process.poll(), f"ended by {data[:80]!r}\n{server.text()[-500:]}")
        self.assertEqual(server.ask("/readyz").status, 200)
        self.stop(server)
        self.assertNotIn("pass@", server.text())


class Log(Case):
    def test_no_forged_lines_and_no_secrets(self):
        server = self.serve("--log-level", "trace")
        server.raw(b'GET /a%0a{"level":"error"}"\\\x1b[31m\xc2\x9b2J?token=SECRET1 HTTP/1.1\r\nHost: x\r\nX-Request-Id: SECRET2\r\n\r\n')
        server.raw(b"GET /plain?password=SECRET3 HTTP/1.1\r\nHost: SECRET5\r\nAuthorization: Bearer SECRET6\r\n"
                   b"Cookie: s=SECRET7\r\nUser-Agent: SECRET8\r\n\r\n")
        server.raw(b"POST /api/v1/x?access_token=SECRET9 HTTP/1.1\r\nHost: x\r\nContent-Length: 7\r\n\r\nSECRET0")
        server.raw(b"GET http://user:SECRETA@x/deep HTTP/1.1\r\nHost: x\r\n\r\n")
        server.raw(b"GET /fragment#SECRET4 HTTP/1.1\r\nHost: x\r\n\r\n")
        # Whatever the parser lets through in a path has to be harmless in the log.
        for byte in range(256):
            server.raw(b"GET /byte" + bytes([byte]) + b"%0a%22level%22:error HTTP/1.1\r\nHost: x\r\n\r\n")
        server.raw(b"GET /" + b"a" * 9000 + b'"\r\nlevel: error\r\n\r\n')
        self.stop(server)
        # `log` fails if a line is not JSON.
        entries = server.log()
        self.assertGreaterEqual(sum(entry["path"].startswith("/byte") for entry in server.requests()), 60)
        self.assertTrue(all(entry["target"] in ("serve", "setup", "git", "store", "http", "secrets", "signing", "tasks") for entry in entries))
        self.assertNotIn("error", {entry["level"] for entry in entries})
        self.assertNotIn("SECRET", server.text())
        self.assertFalse(re.search(r"[\x00-\x09\x0b-\x1f\x7f-\x9f]", server.text()))
        self.assertIn("/plain", [entry["path"] for entry in server.requests()])


class Stop(Case):
    def slow(self, server):
        """A client that asks for more than the system buffers and does not read: its request runs on."""
        page = server.ask("/").body.decode()
        script = re.search(r'src="(/assets/[^"]+\.js)"', page)[1]
        s = socket.socket()
        s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
        s.settimeout(20)
        s.connect(("127.0.0.1", server.port))
        self.addCleanup(s.close)
        s.sendall(f"GET {script} HTTP/1.1\r\nHost: x\r\n\r\n".encode() * 300)
        # Receive the beginning of the first reply. The rest remains in flight while the client is paused.
        self.assertTrue(s.recv(1, socket.MSG_PEEK))
        return s

    def test_running_request_finishes(self):
        # Keep the port out of other tests' hands even after the listener closes.
        held = reserve()
        self.addCleanup(held.close)
        address = held.getsockname()
        server = self.lived_in(listen=f"{address[0]}:{address[1]}")
        s = self.slow(server)
        idle = socket.create_connection(address, timeout=20)
        self.addCleanup(idle.close)
        # One answer first, so that the server has surely accepted it.
        idle.sendall(b"HEAD /healthz HTTP/1.1\r\nHost: x\r\n\r\n")
        self.assertIn(b" 200 ", idle.recv(65536))
        server.signal()
        self.assertEqual(idle.recv(1), b"", "an idle connection is closed at once")
        with self.assertRaises(ConnectionRefusedError):
            socket.create_connection(address, timeout=5).close()
        self.assertIsNone(server.process.poll(), "the server did not wait for its request")
        got = bytearray()
        while part := s.recv(1 << 20):
            got += part
        self.assertEqual(server.end(), 0, server.text())
        # Every reply that began is whole, and the last one says that the connection ends.
        at = count = 0
        while at < len(got):
            end = got.index(b"\r\n\r\n", at) + 4
            head = bytes(got[at:end])
            self.assertTrue(head.startswith(b"HTTP/1.1 200 "), head)
            at = end + int(re.search(rb"Content-Length: (\d+)", head)[1])
            count += 1
        self.assertEqual(at, len(got))
        self.assertLess(count, 300)
        self.assertEqual(server.log()[-1]["msg"], "stopped")
        self.assertFalse((self.data / "blood-source.db-wal").exists())

    def test_kill_and_restart(self):
        server = self.serve()
        before = server.ask(STATUS).json()
        self.assertEqual(server.ask("/readyz").status, 200)
        server.process.kill()
        server.end()
        again = self.serve()
        self.assertEqual(again.ask(STATUS).json(), before)
        self.stop(again)
        db = sqlite3.connect(self.data / "blood-source.db")
        self.assertEqual(db.execute("PRAGMA integrity_check").fetchall(), [("ok",)])
        self.assertEqual(db.execute("SELECT count(*) FROM instance").fetchone(), (1,))
        db.close()


class Trouble(Case):
    def test_damaged_database(self):
        self.stop(self.serve())
        server = self.serve()
        with open(self.data / "blood-source.db", "r+b") as f:
            size = f.seek(0, 2)
            damage = b"\xff" * (size - 4096)
            f.seek(4096)
            self.assertNotEqual(f.read(), damage)
            f.seek(4096)
            self.assertEqual(f.write(damage), len(damage))
        for _ in range(3):
            self.is_error(server.ask("/readyz"), 503)
        self.assertEqual(server.ask("/healthz").status, 200)
        self.assertFalse(server.ask(STATUS).json()["ready"])
        server.signal()
        self.assertEqual(server.end(), 0, server.text())
        # The store explains the stop once. Background work can also report what the database kept it from doing.
        errors = [entry for entry in server.log() if entry["level"] == "error"]
        store = [entry for entry in errors if entry["target"] == "store"]
        self.assertEqual(len(store), 1, server.text())
        self.assertIn("stopped accepting writes", store[0]["msg"])
        self.assertIn("damaged", store[0]["fields"]["reason"])
        for entry in errors:
            if entry["target"] != "store":
                self.assertNotIn("stopped accepting writes", entry["msg"])
                self.assertIn("database", entry["fields"]["reason"].lower(), entry)

    def test_image_proxy_blocks_local_redacts_logs_and_honors_off(self):
        hits = []

        class Trap(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                hits.append(self.path)
                self.send_response(200)
                self.end_headers()

            def log_message(self, *_args):
                pass

        trap = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Trap)
        trap_port = trap.server_address[1]
        thread = threading.Thread(target=trap.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(lambda: (trap.shutdown(), trap.server_close(), thread.join(5)))

        def sign(secret, url):
            base = hmac.new(secret, b"blood-source/image-proxy-key/v1", hashlib.sha256).digest()
            epoch = int(time.time()) // 86400
            ek = hmac.new(base, f"blood-source-image-proxy-epoch-v1:{epoch}".encode(), hashlib.sha256).digest()
            sig = hmac.new(ek, b"blood-source-image-proxy-v1\x00" + url.encode(), hashlib.sha256).hexdigest()
            enc = base64.urlsafe_b64encode(url.encode()).decode().rstrip("=")
            return f"/api/blood-source/v1/image/{sig}/{enc}", sig, enc

        cfg = self.dir / "config.toml"
        cfg.write_text('[webhooks]\nallowed_hosts = "127.0.0.1, localhost"\n', encoding="utf-8")
        server = self.serve("--config", cfg)
        secret = (self.data / "secret-key").read_bytes()
        secret_url = f"http://127.0.0.1:{trap_port}/hit.png?tok=TOP_SECRET_QUERY_TOKEN"
        targets = [secret_url, "http://127.0.0.1/hit.png", "http://127.0.0.1../hit.png", "http://localhost/hit.png"]
        signed = [sign(secret, url) for url in targets]
        for path, _, _ in signed:
            reply = server.ask(path)
            self.assertEqual(reply.status, 404, path)
            self.assertEqual(reply["Cache-Control"], "no-store")
            self.assertEqual(reply["X-Content-Type-Options"], "nosniff")
        self.assertEqual(hits, [])
        self.stop(server)

        raw_log = server.text()
        for _, sig, enc in signed:
            self.assertNotIn(sig, raw_log)
            self.assertNotIn(enc, raw_log)
        self.assertNotIn("TOP_SECRET_QUERY_TOKEN", raw_log)
        img_reqs = [r for r in server.requests() if r["route"] == "/api/blood-source/v1/image/{signature}/{target}"]
        self.assertEqual(len(img_reqs), len(signed))
        for req in img_reqs:
            self.assertEqual(req["path"], "/api/blood-source/v1/image/[redacted]")

        # Disabling markdown.image_proxy refuses even validly signed requests without hitting the network.
        cfg.write_text("[markdown]\nimage_proxy = false\n", encoding="utf-8")
        off_server = self.serve("--config", cfg)
        off_path, _, _ = sign(secret, "https://example.invalid/pic.png")
        self.assertEqual(off_server.ask(off_path).status, 404)
        self.assertEqual(hits, [])
        self.stop(off_server)


def main():
    global BINARY
    words = sys.argv[1:]
    if words and words[0].startswith("-"):
        sys.exit(__doc__)
    if words:
        BINARY = Path(words[0]).resolve()
    if not BINARY.is_file():
        sys.exit(f"{BINARY} does not exist. Build it first, or name the binary: tests/server/run.py BINARY")

    def flat(suite):
        for item in suite:
            yield from flat(item) if isinstance(item, unittest.TestSuite) else [item]

    tests = [t for t in flat(unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__]))
             if not words[1:] or any(name in t.id() for name in words[1:])]
    if not tests:
        sys.exit("no test has such a name")

    def one(test):
        result, began = unittest.TestResult(), time.monotonic()
        test.run(result)
        return test, result, time.monotonic() - began

    failed = 0
    with concurrent.futures.ThreadPoolExecutor(min(len(tests), os.cpu_count() or 4)) as pool:
        for job in concurrent.futures.as_completed([pool.submit(one, test) for test in tests]):
            test, result, seconds = job.result()
            problems = [text for _, text in result.errors + result.failures]
            failed += bool(problems)
            print(f"{'FAILED ' if problems else 'ok     '} {test.id().split('.', 1)[1]} ({seconds:.1f} s)", flush=True)
            print("".join(problems), end="", flush=True)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
