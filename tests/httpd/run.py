#!/usr/bin/env python3
"""Checks pkg/httpd over real sockets.

Builds the site in tests/httpd/site, starts it once per case with the settings that the case needs,
and exits with 1 if a case fails. Needs `blood` and Python, nothing else.

    tests/httpd/run.py                  all cases
    tests/httpd/run.py headers         cases whose name contains headers
    tests/httpd/run.py --tsan           with a sanitizer (or --asan)
"""

import argparse
import concurrent.futures
import hashlib
import os
import pathlib
import re
import resource
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

ROOT = HERE.parent.parent
CASES = []
OPTIONS = None
BINARY = None


def case(f):
    CASES.append(f)
    return f


def build():
    """Builds the site in a directory of its own, because the workspace shouldn't have it."""
    flags = ["--asan"] if OPTIONS.asan else ["--tsan"] if OPTIONS.tsan else ["--release"]
    name = "blood-source-httpd-" + hashlib.sha256(str(ROOT).encode()).hexdigest()[:12] + flags[0]
    work = pathlib.Path(tempfile.gettempdir()) / name
    for source, target in ((HERE / "site", work / "site"), (ROOT / "pkg/httpd", work / "httpd")):
        shutil.rmtree(target, ignore_errors=True)
        shutil.copytree(source, target, ignore=shutil.ignore_patterns(".blood"))
    for f in ("workspace.blood", "package.lock"):
        shutil.copy(HERE / f, work / f)
    binary = work / "site.bin"
    done = subprocess.run(["blood", "build", "httpd_site.main", "-o", binary, *flags], cwd=work, capture_output=True, text=True)
    if done.returncode != 0:
        sys.exit(done.stdout + done.stderr + "the site doesn't build")
    return binary


class Server:
    """A running site. As a context it must still be alive at the end, unless it was stopped."""

    def __init__(self, address="127.0.0.1:0", files=None, **settings):
        self.lines = []
        self.ended = False
        limit = (lambda: resource.setrlimit(resource.RLIMIT_NOFILE, (files, files))) if files else None
        self.process = subprocess.Popen(
            [BINARY, address, *(f"{k}={v}" for k, v in settings.items())],
            stderr=subprocess.PIPE, text=True, preexec_fn=limit,
            # As blood-source sets it for itself. Otherwise each thread keeps what it had, and memory says little.
            env={**os.environ, "MALLOC_MMAP_THRESHOLD_": "131072"},
        )
        first = self.process.stderr.readline()
        found = re.search(r"listening on (.*):(\d+)", first)
        assert found, f"no address in {first!r}"
        self.port = int(found[2])
        self.reader = threading.Thread(target=self.read, daemon=True)
        self.reader.start()

    def read(self):
        for line in self.process.stderr:
            self.lines.append(line.rstrip("\n"))

    def __enter__(self):
        return self

    def __exit__(self, kind, *_):
        try:
            if kind is None and not self.ended:
                assert self.process.poll() is None, f"the server died: {self.lines[-5:]}"
                self.signal()
                assert self.wait() == 0, f"bad end: {self.process.returncode} {self.lines[-5:]}"
        finally:
            self.process.kill()
            self.process.wait()
        self.reader.join()
        reports = [l for l in self.lines if "Sanitizer" in l or "trap" in l]
        assert not reports, "\n".join(self.lines[-60:])

    def signal(self, which=signal.SIGTERM):
        self.ended = True
        self.process.send_signal(which)

    def wait(self, seconds=15):
        code = self.process.wait(seconds)
        # The last lines of the log can still be on their way here.
        self.reader.join(seconds)
        return code


    def client(self, host="127.0.0.1", timeout=20, source=None, buffer=None):
        return Client(host, self.port, timeout, source, buffer)

    def get(self, path):
        with self.client() as c:
            c.send(f"GET {path} HTTP/1.1\r\nHost: a\r\nConnection: close\r\n\r\n")
            return c.reply()


class Client:
    def __init__(self, host, port, timeout, source=None, buffer=None):
        self.socket = socket.socket(socket.AF_INET6 if ":" in host else socket.AF_INET)
        self.socket.settimeout(timeout)
        if buffer:
            # Set before connecting, or the system promises more than this.
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, buffer)
        if source:
            self.socket.bind((source, 0))
        self.socket.connect((host, port))
        self.socket.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.rest = b""

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.socket.close()

    def send(self, data):
        self.socket.sendall(data.encode() if isinstance(data, str) else data)

    def get(self, path, headers=None):
        extra = "".join(f"{k}: {v}\r\n" for k, v in (headers or {}).items())
        self.send(f"GET {path} HTTP/1.1\r\nHost: a\r\n{extra}\r\n")
        return self.reply()

    def more(self):
        got = self.socket.recv(1 << 18)
        self.rest += got
        return len(got)

    def until(self, mark):
        while mark not in self.rest:
            if not self.more():
                raise EOFError(self.rest[-200:])
        found, _, self.rest = self.rest.partition(mark)
        return found

    def head(self):
        lines = self.until(b"\r\n\r\n").decode("latin-1").split("\r\n")
        headers = {}
        for line in lines[1:]:
            name, _, value = line.partition(":")
            headers[name.lower()] = value.strip()
        return int(lines[0].split()[1]), headers

    def reply(self, sink=None):
        """Status, headers and body. A `sink` gets the body in pieces instead."""
        status, headers = self.head()
        body = []
        sink = sink or body.append
        if headers.get("transfer-encoding") == "chunked":
            while True:
                size = int(self.until(b"\r\n"), 16)
                self.take(size, sink)
                assert self.until(b"\r\n") == b""
                if size == 0:
                    break
        elif "content-length" in headers:
            self.take(int(headers["content-length"]), sink)
        elif status not in (204, 304):
            while self.more():
                pass
            sink(self.rest)
        return status, headers, b"".join(body)

    def take(self, n, sink):
        while n > 0:
            if not self.rest and not self.more():
                raise EOFError(f"{n} bytes missing")
            piece, self.rest = self.rest[:n], self.rest[n:]
            n -= len(piece)
            sink(piece)

    def closed(self, seconds=5):
        """Whether the server closes the connection within this time without saying more."""
        self.socket.settimeout(seconds)
        try:
            return self.rest == b"" and self.socket.recv(1) == b""
        except ConnectionResetError:
            return True
        except TimeoutError:
            return False


@case
def keep_alive():
    with Server() as s, s.client() as c:
        for _ in range(100):
            status, headers, body = c.get("/hello")
            assert (status, body) == (200, b"hello\n") and "connection" not in headers
        assert c.get("/nope")[0] == 404
        assert c.get("/empty")[0] == 204
        c.send("HEAD /sized/1000 HTTP/1.1\r\nHost: a\r\n\r\n")
        assert c.head()[1]["content-length"] == "1000"
        name, query, peer = c.get("/who/a%20b?q=1")[2].decode().rsplit(" ", 2)
        assert (name, query) == ("a b", "1") and peer.strip() == "%s:%d" % c.socket.getsockname()
        c.send("GET /hello HTTP/1.1\r\nHost: a\r\nConnection: close\r\n\r\n")
        assert c.reply()[1]["connection"] == "close" and c.closed()


@case
def expect_continue():
    with Server() as s, s.client() as c:
        c.send("POST /count HTTP/1.1\r\nHost: a\r\nContent-Length: 3\r\nExpect: 100-continue\r\n\r\n")
        assert c.until(b"\r\n\r\n") == b"HTTP/1.1 100 Continue"
        c.send("abc")
        assert c.reply()[2].startswith(b"3 ")
        # This handler starts its reply before it reads. The client is told to go on before that.
        c.send("POST /echo HTTP/1.1\r\nHost: a\r\nContent-Length: 3\r\nExpect: 100-continue\r\n\r\n")
        assert c.until(b"\r\n\r\n") == b"HTTP/1.1 100 Continue"
        c.send("abc")
        status, _, body = c.reply()
        assert (status, body) == (200, b"abc") and c.get("/hello")[0] == 200
    with Server() as s, s.client() as c:
        # Too long is said before the client sends anything.
        c.send("POST /small HTTP/1.1\r\nHost: a\r\nContent-Length: 5000\r\nExpect: 100-continue\r\n\r\n")
        assert c.reply()[0] == 413 and c.closed()


@case
def what_stands_around_chunks_has_a_limit():
    """The limit of a body is for what is in its chunks. What is written around them cannot be many times as much."""
    with Server() as s:
        with s.client() as c:
            c.send("POST /small HTTP/1.1\r\nHost: a\r\nTransfer-Encoding: chunked\r\n\r\n" + "1\r\nx\r\n" * 1000 + "0\r\n\r\n")
            assert c.reply()[2] == b"1000\n"
        with s.client() as c:
            line = "1;" + "e" * 4000 + "\r\nx\r\n"
            c.send("POST /small HTTP/1.1\r\nHost: a\r\nTransfer-Encoding: chunked\r\n\r\n" + line * 400)
            assert c.reply()[0] == 413
        with s.client() as c:
            assert c.get("/hello")[0] == 200


@case
def stalled_body_releases_the_worker():
    with Server(workers=1, exchanges=1, body_ms=100) as s, s.client() as c:
        c.send("POST /count HTTP/1.1\r\nHost: a\r\nContent-Length: 1000\r\n\r\nx")
        assert c.reply()[0] == 408
        assert s.get("/hello")[0] == 200


@case
def reused_buffers_isolate_clients():
    """Nothing of one client's request or reply reaches another through reused worker buffers."""
    def check_clean(s, markers):
        with s.client() as clean:
            status, headers, body = clean.get("/reflect")
            assert status == 200, (status, body)
            assert "x-client-only" not in headers and "x-leak" not in headers, headers
            assert body == b"m=GET|p=/reflect|r=/reflect|q=|h=|b=", body
            wire = repr(headers).encode() + body
            for m in markers:
                assert m.encode() not in wire, (m, headers, body)

    # Single worker guarantees every client reuses the exact same WorkerScratch buffers.
    with Server(workers=1, exchanges=1, downloads=1, costly=1, head_ms=500, body_ms=500) as s:
        # 1. Large request + custom common header followed by a clean client.
        sec_a = "SECRETA_" + ("A" * 4000)
        with s.client() as a:
            a.send(
                f"POST /reflect?set=1&q=SECRETA_Q HTTP/1.1\r\nHost: a\r\n"
                f"X-Secret: {sec_a}\r\nContent-Length: {len(sec_a)}\r\nConnection: close\r\n\r\n"
                f"{sec_a}"
            )
            st, hdrs, body = a.reply()
            assert st == 200 and hdrs.get("x-client-only") == sec_a and sec_a.encode() in body
        check_clean(s, ["SECRETA_"])

        # 2. Handler fails mid-reply after writing secret headers and body bytes.
        with s.client() as b:
            b.send("GET /reflect?fail=mid HTTP/1.1\r\nHost: a\r\nX-Secret: SECRETB_MID\r\n\r\n")
            raw = b.socket.recv(4096)
            assert b"SECRETB_MID" in raw
        check_clean(s, ["SECRETA_", "SECRETB_"])

        # 3. Client disconnects mid-chunked body with secret payload.
        with s.client() as c:
            c.send(
                "POST /reflect HTTP/1.1\r\nHost: a\r\nX-Secret: SECRETC_HDR\r\n"
                "Transfer-Encoding: chunked\r\n\r\n20\r\nSECRETC_BODY"
            )
        with s.client() as clean_post:
            clean_post.send(
                "POST /reflect HTTP/1.1\r\nHost: a\r\nContent-Length: 5\r\nConnection: close\r\n\r\nclean"
            )
            st, hdrs, body = clean_post.reply()
            assert st == 200 and body == b"m=POST|p=/reflect|r=/reflect|q=|h=|b=clean", (st, body)
        check_clean(s, ["SECRETA_", "SECRETB_", "SECRETC_"])

        # 4. Malformed request and oversized body refusals leave no residue.
        with s.client() as d:
            d.send("GET /reflect HTTP/1.1\r\nBad Header: SECRETD_BAD\r\n\r\n")
            assert d.reply()[0] == 400
        with s.client() as e:
            big = "SECRETD_OVER_" + ("D" * 2000)
            e.send(
                f"POST /small HTTP/1.1\r\nHost: a\r\nX-Secret: SECRETD_HDR\r\n"
                f"Content-Length: {len(big)}\r\n\r\n{big}"
            )
            assert e.reply()[0] == 413
        check_clean(s, ["SECRETA_", "SECRETB_", "SECRETC_", "SECRETD_"])

        # 5. Pipelined trailing bytes after Connection: close leave no residue.
        with s.client() as f:
            f.send(
                "GET /hello HTTP/1.1\r\nHost: a\r\nConnection: close\r\n\r\n"
                "GET /reflect HTTP/1.1\r\nHost: a\r\nX-Secret: SECRETE_PIPE\r\n\r\n"
            )
            assert f.reply()[0] == 200
        check_clean(s, ["SECRETA_", "SECRETB_", "SECRETC_", "SECRETD_", "SECRETE_"])


SMUGGLED = "GET /hello HTTP/1.1\r\nHost: a\r\n\r\n"


@case
def ambiguous_requests():
    head = "POST /count HTTP/1.1\r\nHost: a\r\n"
    chunked = head + "Transfer-Encoding: chunked\r\n"
    bad = [
        head + "Content-Length: 3\r\nTransfer-Encoding: chunked\r\n\r\n0\r\n\r\n",
        head + "Transfer-Encoding: chunked\r\nContent-Length: 3\r\n\r\n0\r\n\r\n",
        head + "Content-Length: 3\r\nContent-Length: 0\r\n\r\nabc",
        head + "Content-Length: 3, 0\r\n\r\nabc",
        head + "Content-Length: 0x3\r\n\r\nabc",
        head + "Content-Length: -1\r\n\r\n",
        head + "Content-Length : 3\r\n\r\nabc",
        head + "Transfer-Encoding: xchunked\r\n\r\n0\r\n\r\n",
        head + "Transfer-Encoding: chunked, identity\r\n\r\n0\r\n\r\n",
        head + "Transfer-Encoding:\x0bchunked\r\n\r\n0\r\n\r\n",
        head + "X: a\r\n Transfer-Encoding: chunked\r\n\r\n0\r\n\r\n",
        head + "X: a\nTransfer-Encoding: chunked\r\n\r\n0\r\n\r\n",
        head + "X: a\rTransfer-Encoding: chunked\r\n\r\n0\r\n\r\n",
        head + "X: a\0b\r\n\r\n",
        head + "Host: b\r\n\r\n",
        head.replace("\r\n", "\n") + "\n",
        "GET /hello HTTP/1.1\r\n\r\n",
        "GET  /hello HTTP/1.1\r\nHost: a\r\n\r\n",
        "GET /hello HTTP/1.1 \r\nHost: a\r\n\r\n",
        "GET /hello HTTP/2.0\r\nHost: a\r\n\r\n",
        "GET /hello\r\n\r\n",
        chunked + "\r\n3\nabc\r\n0\r\n\r\n",
        chunked + "\r\n3\r\nabcX\r\n0\r\n\r\n",
        chunked + "\r\n3 \r\nabc\r\n0\r\n\r\n",
        chunked + "\r\n0x3\r\nabc\r\n0\r\n\r\n",
        chunked + "\r\n\r\n3\r\nabc\r\n0\r\n\r\n",
        chunked + "\r\n10000000000000003\r\nabc\r\n0\r\n\r\n",
        chunked + "\r\n3;a\nb\r\nabc\r\n0\r\n\r\n",
    ]
    taken = []
    with Server() as s:
        for text in bad:
            with s.client() as c:
                c.send(text.encode("latin-1") + SMUGGLED.encode())
                status = c.reply()[0]
                if not (400 <= status < 600 and c.closed()):
                    taken.append((status, text))
        assert not taken, taken
        # Nothing follows here, so a server that waits for a proper end would wait for long.
        with s.client(timeout=2) as c:
            c.send("GET /hello HTTP/1.1\nHost: a\n\n")
            assert c.reply()[0] == 400 and c.closed()
        # Chunk extensions and trailers are allowed, and what follows is a request of its own.
        with s.client() as c:
            c.send(chunked + "\r\n3;a=b\r\nabc\r\n0\r\nX: y\r\n\r\n" + SMUGGLED)
            assert c.reply()[2].startswith(b"3 ") and c.reply()[2] == b"hello\n"


@case
def headers_cannot_be_injected():
    with Server() as s:
        status, headers, body = s.get("/inject?v=a%0d%0aX-Evil:%201")
        assert status == 200 and body == b"false\n" and "x-evil" not in headers
        status, headers, _ = s.get("/inject?v=fine")
        assert headers["x-value"] == "fine" and headers["x-reply"] == "fine"


@case
def cut_replies_look_cut():
    with Server() as s, s.client() as c:
        # Nothing was sent when the handler broke its promise, so there is still room for the truth.
        assert c.get("/broken")[0] == 500 and c.closed()


def run(f):
    began = time.monotonic()
    try:
        note = f() or ""
        failed = None
    except Exception as e:  # noqa: BLE001 - a case may fail in any way
        import traceback
        failed = traceback.format_exc()
        note = f"{type(e).__name__}"
    print(f"{'FAIL' if failed else 'ok':4} {f.__name__} {time.monotonic() - began:.1f}s {note}", flush=True)
    return failed


def main():
    global OPTIONS, BINARY
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("names", nargs="*")
    parser.add_argument("--asan", action="store_true")
    parser.add_argument("--tsan", action="store_true")
    OPTIONS = parser.parse_args()
    # scripts/check gives every run.py the path of blood-source, which is not needed here.
    OPTIONS.names = [name for name in OPTIONS.names if "/" not in name]
    BINARY = build()
    chosen = [f for f in CASES if not OPTIONS.names or any(n in f.__name__ for n in OPTIONS.names)]
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        failures = list(pool.map(run, chosen))
    failures = [f for f in failures if f]
    for f in failures:
        print("\n" + f)
    print(f"{len(chosen) - len(failures)} of {len(chosen)} cases passed")
    sys.exit(1 if failures or not chosen else 0)


if __name__ == "__main__":
    main()
