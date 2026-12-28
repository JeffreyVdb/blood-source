#!/usr/bin/env python3
"""Checks pkg/httpd over real sockets.

Builds the site in tests/httpd/site, starts it once per case with the settings that the case needs,
and exits with 1 if a case fails. Needs `blood` and Python, nothing else.

    tests/httpd/run.py                  all cases
    tests/httpd/run.py slow fuzz        cases whose name contains one of these
    tests/httpd/run.py --tsan           with a sanitizer (or --asan)
    tests/httpd/run.py --bench          requests per second for a small reply
"""

import argparse
import concurrent.futures
import contextlib
import hashlib
import multiprocessing
import os
import pathlib
import random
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
import zlib

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from ports import reserve  # noqa: E402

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

    def log(self, text, seconds=5):
        """The first log line with `text`, waiting for it."""
        end = time.monotonic() + seconds
        while True:
            for line in list(self.lines):
                if text in line:
                    return line
            assert time.monotonic() < end, f"no {text!r} in the log: {self.lines[-5:]}"
            time.sleep(0.01)

    def log_count(self, text, count, seconds=10):
        """Waits until so many lines of the log have `text`."""
        end = time.monotonic() + seconds
        while (n := sum(text in line for line in list(self.lines))) < count:
            assert time.monotonic() < end, f"{n} of {count} lines with {text!r}: {self.lines[-5:]}"
            time.sleep(0.01)

    def has_read(self, client, seconds=10):
        """Waits until the server has taken from its socket all that `client` sent."""
        ends = [f":{port:04X}" for port in (self.port, client.socket.getsockname()[1])]
        end = time.monotonic() + seconds
        while True:
            with open("/proc/net/tcp") as table:
                rows = [line.split() for line in table]
            waiting = [r[4].split(":") for r in rows if r[1].endswith(ends[0]) and r[2].endswith(ends[1])]
            sent = [r[4].split(":") for r in rows if r[1].endswith(ends[1]) and r[2].endswith(ends[0])]
            if waiting and sent and int(waiting[0][1], 16) == 0 and int(sent[0][0], 16) == 0:
                return
            assert time.monotonic() < end, f"not read: {waiting} {sent}"
            time.sleep(0.005)

    def status(self, field):
        for line in open(f"/proc/{self.process.pid}/status"):
            if line.startswith(field + ":"):
                return int(line.split()[1])
        raise AssertionError(field)

    def cpu(self):
        fields = open(f"/proc/{self.process.pid}/stat").read().rsplit(")", 1)[1].split()
        return (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK")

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


def big():
    return OPTIONS.megabytes << 20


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
def pipelining():
    with Server() as s, s.client() as c:
        n = 500
        c.send("GET /hello HTTP/1.1\r\nHost: a\r\n\r\nPOST /count HTTP/1.1\r\nHost: a\r\nContent-Length: 3\r\n\r\nabc" * n)
        crc = zlib.crc32(b"abc")
        for _ in range(n):
            assert c.reply()[2] == b"hello\n"
            assert c.reply()[2] == b"3 %d\n" % crc


@case
def big_upload():
    block = random.Random(1).randbytes(1 << 20)
    with Server() as s, s.client(timeout=60) as c:
        c.send("POST /count HTTP/1.1\r\nHost: a\r\nTransfer-Encoding: chunked\r\n\r\n")
        crc = sent = 0
        chunk = b"%x\r\n" % len(block) + block + b"\r\n"
        while sent < big():
            c.send(chunk)
            crc = zlib.crc32(block, crc)
            sent += len(block)
        c.send("0\r\n\r\n")
        assert c.reply()[2] == b"%d %d\n" % (sent, crc)
        assert c.get("/hello")[0] == 200
        return flat_memory(s)


@case
def big_download():
    with Server() as s:
        for path in ("/stream/", "/sized/"):
            got = [0]
            def sink(piece):
                got[0] += len(piece)
            with s.client(timeout=60) as c:
                c.send(f"GET {path}{big()} HTTP/1.1\r\nHost: a\r\n\r\n")
                assert c.reply(sink)[0] == 200 and got[0] == big()
                assert c.get("/hello")[0] == 200
        return flat_memory(s)


@case
def big_echo():
    """Both ways at once, with a client that reads while it writes."""
    block = random.Random(2).randbytes(100_000)
    n = big() // 4 // len(block)
    with Server() as s, s.client(timeout=60) as c:
        c.send(f"POST /echo HTTP/1.1\r\nHost: a\r\nContent-Length: {n * len(block)}\r\n\r\n")
        writer = threading.Thread(target=lambda: [c.send(block) for _ in range(n)])
        writer.start()
        crc = [0]
        def sink(piece):
            crc[0] = zlib.crc32(piece, crc[0])
        c.reply(sink)
        writer.join()
        want = 0
        for _ in range(n):
            want = zlib.crc32(block, want)
        assert crc[0] == want
        return flat_memory(s)


def flat_memory(s):
    if OPTIONS.asan or OPTIONS.tsan:
        return
    peak = s.status("VmHWM") // 1024
    assert peak < 64, f"{peak} MiB at the peak"
    return f"at most {peak} MiB resident"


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
def refusal_reaches_a_client_that_still_sends():
    with Server() as s, s.client() as c:
        c.send("POST /small HTTP/1.1\r\nHost: a\r\nContent-Length: 50000000\r\n\r\n")
        try:
            for _ in range(40):
                c.send(bytes(100_000))
        except (BrokenPipeError, ConnectionResetError):
            pass
        assert c.reply()[0] == 413


@case
def slow_heads_hold_no_worker():
    with Server(workers=1, head_ms=1000) as s:
        slow = [s.client() for _ in range(50)]
        for c in slow:
            c.send("GET /hello HT")
        time.sleep(0.2)
        began = time.monotonic()
        assert s.get("/hello")[0] == 200 and time.monotonic() - began < 0.5
        # A byte now and then doesn't buy more time.
        for _ in range(4):
            time.sleep(0.2)
            slow[0].send("T")
        for c in slow:
            assert c.reply()[0] == 408 and c.closed()
        # One that is only a little slow is served.
        with s.client() as c:
            for b in "GET /hello HTTP/1.1\r\nHost: a\r\n\r\n":
                c.send(b)
                time.sleep(0.01)
            assert c.reply()[0] == 200


@case
def slow_bodies_give_workers_back():
    with Server(workers=2, body_ms=1000, write_ms=1000) as s:
        slow = [s.client() for _ in range(2)]
        for c in slow:
            c.send("POST /count HTTP/1.1\r\nHost: a\r\nContent-Length: 100000\r\n\r\nx")
        s_began = time.monotonic()
        time.sleep(0.2)
        slow[0].send("x")
        assert s.get("/hello")[0] == 200
        assert time.monotonic() - s_began < 3
        for c in slow:
            assert c.reply()[0] == 408
        # Clients that ask for a lot and don't read it.
        lazy = [s.client() for _ in range(2)]
        for c in lazy:
            c.send("GET /stream/1000000000 HTTP/1.1\r\nHost: a\r\n\r\n")
        assert s.get("/hello")[0] == 200
        assert "TooSlow" in s.log("/stream/1000000000")


def quick(s, path="/hello", source=None, limit=0.5):
    """One request that nobody may hold up."""
    began = time.monotonic()
    with s.client(source=source) as c:
        assert c.get(path)[0] == 200
    took = time.monotonic() - began
    assert took < limit, f"{path} took {took:.2f}s"


@case
def slow_clients_hold_no_worker():
    """Many more of each kind than there are workers, and all of them stay."""
    with Server(workers=2, exchanges=2, downloads=2, drain_ms=200) as s:
        slow = []
        for _ in range(100):
            c = s.client()
            c.send("POST /small HTTP/1.1\r\nHost: a\r\nContent-Length: 1000\r\n\r\nx")
            slow.append(c)
            c = s.client()
            c.send("POST /small HTTP/1.1\r\nHost: a\r\nTransfer-Encoding: chunked\r\n\r\n5\r\nab")
            slow.append(c)
            c = s.client(buffer=4096)
            c.send("GET /page/2000000 HTTP/1.1\r\nHost: a\r\n\r\n")
            slow.append(c)
        for _ in range(5):
            quick(s)
            time.sleep(0.1)
        # Being slow is no mistake: each still gets its answer, whole.
        slow[0].send("x" * 999)
        assert slow[0].reply()[2] == b"1000\n"
        slow[1].send("cde\r\n0\r\n\r\n")
        assert slow[1].reply()[2] == b"5\n"
        status, _, body = slow[2].reply()
        assert status == 200 and body == b"0123456789abcdef" * 125_000
        # The log has them once the client has them.
        s.log("[/page/2000000]")


@case
def who_may_not_send_hears_it_first():
    """The handler can refuse a large body before it comes, and still nobody holds a worker with one."""
    with Server(workers=1, drain_ms=200) as s:
        for how in ("Content-Length: 15000000\r\n", "Content-Length: 3\r\nExpect: 100-continue\r\n", "Transfer-Encoding: chunked\r\nExpect: 100-continue\r\n"):
            with s.client() as c:
                c.send(f"POST /upload HTTP/1.1\r\nHost: a\r\n{how}\r\n")
                assert c.reply()[0] == 403, how
        # One in pieces does not say how long it gets. It is not kept until its end either, which never comes here.
        piece = b"10000\r\n" + b"x" * 65_536 + b"\r\n"
        with s.client() as c:
            c.send(b"POST /upload HTTP/1.1\r\nHost: a\r\nTransfer-Encoding: chunked\r\n\r\n" + piece * 17)
            assert c.reply()[0] == 403
        # And who may send loses nothing of it.
        with s.client() as c:
            c.send(b"POST /upload?may=yes HTTP/1.1\r\nHost: a\r\nTransfer-Encoding: chunked\r\n\r\n" + piece * 17)
            quick(s)
            c.send(piece * 3 + b"0\r\n\r\n")
            assert c.reply()[2] == b"%d %d\n" % (20 * 65_536, zlib.crc32(b"x" * (20 * 65_536)))
        slow = [s.client() for _ in range(20)]
        for n, c in enumerate(slow):
            more = "Expect: 100-continue\r\n" if n % 2 else ""
            c.send(f"POST /upload?may=yes HTTP/1.1\r\nHost: a\r\nContent-Length: 2000000\r\n{more}\r\n" + ("" if n % 2 else "x"))
            if n == 1:
                assert c.until(b"\r\n\r\n") == b"HTTP/1.1 100 Continue"
        quick(s)
        body = random.Random(5).randbytes(2_000_000)
        slow[1].send(body)
        assert slow[1].reply()[2] == b"2000000 %d\n" % zlib.crc32(body)
        assert slow[1].get("/hello")[0] == 200
        slow[0].send(b"x" * 1_999_999)
        assert slow[0].reply()[2] == b"2000000 %d\n" % zlib.crc32(b"x" * 2_000_000)


@case
def long_requests_take_turns():
    """Slow clients in a lane neither shut out other addresses nor, for long, others of their own."""
    with Server(exchanges=4, downloads=4, workers=2, drain_ms=200) as s:
        slow = [s.client(buffer=4096) for _ in range(12)]
        for c in slow:
            c.send("GET /stream/100000000 HTTP/1.1\r\nHost: a\r\n\r\n")
        time.sleep(0.5)
        quick(s)
        quick(s, "/stream/1000", source="127.0.0.2")
        began = time.monotonic()
        quick(s, "/stream/1000", limit=15)
        took = time.monotonic() - began
        assert took > 1, "one address had the whole lane"
        s.log("TooSlow")
        return f"{took:.1f}s with one address"


@case
def costly_replies_have_a_lane_of_their_own():
    """However many wait for one of the few places, other downloads have theirs, and the places change hands."""
    with Server(costly=2, downloads=1, workers=2, drain_ms=200) as s:
        slow = [s.client(buffer=4096) for _ in range(12)]
        for c in slow:
            c.send("GET /costly/100000000 HTTP/1.1\r\nHost: a\r\n\r\n")
        time.sleep(0.5)
        quick(s)
        quick(s, "/stream/1000")
        quick(s, "/costly/1000", source="127.0.0.2")
        quick(s, "/costly/1000", limit=15)


@case
def one_address_may_have_all_places_that_wait():
    """The site counts who may wait. Whoever it lets in does not stand in line for others at the same address, who go on for ever here."""
    with contextlib.ExitStack() as clients, Server(waiting=4, exchanges=4, place_ms=5000, drain_ms=200) as s:
        # Keep every client connected until the server stops.
        for path, places in (("/events?lane=waiting", 4), ("/events", 3)):
            for _ in range(places):
                c = clients.enter_context(s.client())
                c.send(f"GET {path} HTTP/1.1\r\nHost: a\r\n\r\n")
                c.until(b"number 1\n")
        # In any other lane the last quarter is for other addresses.
        one_more = clients.enter_context(s.client())
        one_more.send("GET /events HTTP/1.1\r\nHost: a\r\n\r\n")
        assert one_more.head()[0] == 503


@case
def slow_downloads_go_on():
    """As long as nobody needs their place, slow ones keep it."""
    with Server(downloads=4) as s:
        slow = [s.client(buffer=4096) for _ in range(3)]
        for c in slow:
            c.send("GET /sized/3000000 HTTP/1.1\r\nHost: a\r\n\r\n")
        end = time.monotonic() + 12
        while time.monotonic() < end:
            for c in slow:
                c.more()
            time.sleep(0.5)
        for c in slow:
            assert len(c.reply()[2]) == 3_000_000


@case
def waiting_for_a_place_ends():
    with Server(downloads=1, place_ms=600) as s, s.client(buffer=4096) as first, s.client() as second, s.client() as gone:
        first.send("GET /stream/100000000 HTTP/1.1\r\nHost: a\r\n\r\n")
        first.head()
        gone.send("GET /stream/9 HTTP/1.1\r\nHost: a\r\n\r\n")
        gone.socket.close()
        second.send("GET /stream/10 HTTP/1.1\r\nHost: a\r\n\r\n")
        status, headers, _ = second.reply()
        assert status == 503 and headers["retry-after"] == "2" and second.closed()


@case
def kept_replies_have_a_limit():
    with Server(max_held=20_000_000, workers=4, drain_ms=200) as s:
        slow = [s.client(buffer=4096) for _ in range(40)]
        for c in slow:
            c.send("GET /page/4000000 HTTP/1.1\r\nHost: a\r\n\r\n")
        s.log("TooSlow", 10)
        other = s.client(buffer=4096, source="127.0.0.2")
        other.send("GET /page/4000000 HTTP/1.1\r\nHost: a\r\n\r\n")
        time.sleep(1)
        quick(s)
        # The one with little keeps it, whatever the others do.
        assert len(other.reply()[2]) == 4_000_000
        peak = s.status("VmHWM") // 1024
        assert peak < 200 or OPTIONS.asan or OPTIONS.tsan, f"{peak} MiB at the peak"
        return f"{peak} MiB at the peak"


@case
def quick_bodies_have_the_same_limit():
    """Bodies that come so quickly that no client is ever waited for are counted too, with a length and without."""
    chunk = b"%x\r\n" % 65_536 + b"x" * 65_536 + b"\r\n"
    plain = ("Content-Length: 19660800", b"x" * 19_660_800)
    chunked = ("Transfer-Encoding: chunked", chunk * 300 + b"0\r\n\r\n")
    peaks = []
    for how, body in plain, chunked:
        with Server(max_held=20_000_000, workers=24, drain_ms=200) as s:
            before = s.status("VmHWM") // 1024

            def send(_, s=s, how=how, body=body):
                with s.client(timeout=60) as c:
                    # Whoever is refused can hear it while it still sends. What it hears has to be there in any case.
                    with contextlib.suppress(ConnectionError):
                        c.send(f"POST /upload?may=yes HTTP/1.1\r\nHost: a\r\n{how}\r\n\r\n".encode() + body)
                    return c.reply()[0]
            with concurrent.futures.ThreadPoolExecutor(48) as crowd:
                said = list(crowd.map(send, range(48)))
            assert len(said) == 48 and set(said) <= {200, 503}, said
            assert 503 in said, "the limit was never reached"
            # Everything was given back: what fits goes through, again and again. An answer can come a moment before that.
            s.log_count("[/upload]", 48)
            for _ in range(5):
                with s.client() as c:
                    c.send(b"POST /upload?may=yes HTTP/1.1\r\nHost: a\r\nContent-Length: 9000000\r\n\r\n" + b"x" * 9_000_000)
                    status = c.reply()[0]
                    assert status == 200, status
            peaks.append(s.status("VmHWM") // 1024 - before)
    # What came, what the handlers have of it, and the room that a buffer has when it grows.
    assert max(peaks) < 60 or OPTIONS.asan or OPTIONS.tsan, f"{peaks} MiB more at the peak"
    return f"{peaks[0]} and {peaks[1]} MiB more at the peak"


@case
def the_next_request_keeps_no_large_buffer():
    """Its beginning can come together with the end of a large body. Then only that beginning stays."""
    with Server(max_held=11_000_000) as s, contextlib.ExitStack() as open_ones:
        before = s.status("VmRSS")
        waiting = []
        for _ in range(4):
            c = open_ones.enter_context(s.client())
            c.send(b"POST /upload?may=yes HTTP/1.1\r\nHost: a\r\nContent-Length: 9000000\r\n\r\n" + b"x" * 9_000_000 + b"GET /hello HT")
            assert c.reply()[0] == 200
            waiting.append(c)
        end = time.monotonic() + 10
        while (more := s.status("VmRSS") - before) > 8 * 1024 and not (OPTIONS.asan or OPTIONS.tsan):
            assert time.monotonic() < end, f"{more >> 10} MiB more for four beginnings of a request"
            time.sleep(0.02)
        for c in waiting:
            c.send("TP/1.1\r\nHost: a\r\n\r\n")
            assert c.reply()[2] == b"hello\n"
        return f"{more / 1024:.1f} MiB more for four"


@case
def the_last_piece_counts_too():
    """The limit of all together holds however the pieces of a body come, and whoever is let through does not wait for more."""
    head = "POST /upload?may=yes HTTP/1.1\r\nHost: a\r\nContent-Length: %d\r\n\r\n"
    with Server(max_held=100_000) as s:
        for cuts in ([110_000], [85_000, 25_000], [22_000] * 5):
            with s.client() as c:
                c.send(head % 110_000)
                for n in cuts:
                    with contextlib.suppress(ConnectionError):
                        c.send(b"x" * n)
                    if len(cuts) > 2:
                        s.has_read(c)
                assert c.reply()[0] == 503, cuts
        for _ in range(20):
            with s.client(source="127.0.0.2") as most, s.client(source="127.0.0.3") as c:
                most.send((head % 90_000).encode() + b"x" * 80_000)
                s.has_read(most)
                # The other one has more, so it goes. Nothing more comes from this one.
                c.send((head % 60_000).encode() + b"y" * 60_000)
                assert c.reply()[0] == 200
                assert most.reply()[0] == 503
        quick(s)


@case
def streams_are_decided_by_their_head():
    """Who may not send hears it before anything was sent, and who sends nothing has no place."""
    lengths = ("Content-Length: 5000000", "Content-Length: 10", "Transfer-Encoding: chunked")
    with Server(uploads=1, place_ms=3_000) as s:
        for how in lengths:
            for expect in ("", "Expect: 100-continue\r\n"):
                with s.client(timeout=5) as c:
                    c.send(f"POST /gate HTTP/1.1\r\nHost: a\r\n{expect}{how}\r\n\r\n")
                    assert c.reply()[0] == 403
        with s.client() as silent, s.client() as short, s.client() as other:
            silent.send("POST /gate?may=yes HTTP/1.1\r\nHost: a\r\nContent-Length: 5000000\r\n\r\n")
            short.send("POST /gate?may=yes HTTP/1.1\r\nHost: a\r\nContent-Length: 5000000\r\n\r\n" + "x" * 1000)
            s.has_read(silent)
            s.has_read(short)
            other.send(b"POST /gate?may=yes HTTP/1.1\r\nHost: a\r\nContent-Length: 3000000\r\n\r\n" + b"x" * 3_000_000)
            assert other.reply()[2] == b"3000000 %d\n" % zlib.crc32(b"x" * 3_000_000)
            silent.send(b"x" * 5_000_000)
            assert silent.reply()[2] == b"5000000 %d\n" % zlib.crc32(b"x" * 5_000_000)
    with Server(uploads=1, body_ms=300) as s, s.client() as holds, s.client() as silent:
        holds.send(b"POST /gate?may=yes HTTP/1.1\r\nHost: a\r\nContent-Length: 90000000\r\n\r\n" + b"x" * 200_000)
        silent.send("POST /gate?may=yes HTTP/1.1\r\nHost: a\r\nContent-Length: 5000000\r\n\r\n")
        assert silent.reply()[0] == 408


@case
def a_body_without_a_length_is_asked_about_early():
    """The handler can refuse a large body before it is there, also if nobody said that it is large."""
    chunk = b"%x\r\n" % 65_536 + b"x" * 65_536 + b"\r\n"
    with Server() as s:
        with s.client() as c:
            c.send("POST /upload HTTP/1.1\r\nHost: a\r\nTransfer-Encoding: chunked\r\n\r\n")
            # Two of the twenty that are allowed, and no end.
            c.send(chunk * 32)
            assert c.reply()[0] == 403
        with s.client() as c:
            c.send("POST /upload?may=yes HTTP/1.1\r\nHost: a\r\nTransfer-Encoding: chunked\r\n\r\n")
            c.send(chunk * 32)
            time.sleep(0.2)
            c.send(chunk * 32 + b"0\r\n\r\n")
            assert c.reply()[2] == b"%d %d\n" % (64 << 16, zlib.crc32(b"x" * (64 << 16)))
            assert c.get("/hello")[0] == 200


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
        quick(s)


@case
def full_of_quiet_connections():
    with Server(max_connections=50) as s:
        crowd = [s.client() for _ in range(80)]
        time.sleep(1)
        # Those that are quiet for longest make room for the others.
        with s.client(source="127.0.0.2") as c:
            assert c.get("/hello")[0] == 200
        assert crowd[0].closed()


@case
def drain_lets_clients_finish_reading():
    with Server() as s, s.client(buffer=4096) as c:
        c.send("GET /page/3000000 HTTP/1.1\r\nHost: a\r\n\r\n")
        time.sleep(0.5)
        s.signal()
        time.sleep(0.5)
        assert len(c.reply()[2]) == 3_000_000
        c.socket.close()
        assert s.wait() == 0


@case
def many_idle_connections():
    with Server(uploads=1, workers=4, exchanges=2, downloads=2) as s:
        clients = [s.client() for _ in range(2000)]
        for c in clients[::10]:
            assert c.get("/hello")[0] == 200
        assert s.status("Threads") < 16, s.status("Threads")
        before = s.cpu()
        time.sleep(1)
        assert s.cpu() - before < 0.2, "idle connections cost time"
        for c in clients:
            assert c.get("/hello")[0] == 200
        for c in clients:
            c.socket.close()
        return f"{s.status('VmHWM') // 1024} MiB at the peak"


@case
def idle_connections_time_out():
    with Server(idle_ms=500) as s, s.client() as fresh, s.client() as used:
        assert used.get("/hello")[0] == 200
        assert not used.closed(0.1)
        assert fresh.closed(2) and used.closed(2)


@case
def elastic_overflow_avoids_starvation():
    """Blocking handlers filling the hot primary pool spill to lazy overflow workers."""
    old = os.sched_getaffinity(0)
    os.sched_setaffinity(0, {min(old)})
    try:
        with Server(workers=16, exchanges=2, downloads=2) as s:
            assert s.get("/hello")[0] == 200
            idle_threads = s.status("Threads")
            # Primary pool on 1 core is 4 (+ poller + spawner + runtime); far fewer than 16+2+2+4.
            assert idle_threads < 14, idle_threads
            # Preloaded burst with zero subsequent arrivals: 4 blockers (2 s each) saturate the
            # 1-core primary pool; 2 fast requests queued in the same burst must spill to overflow
            # workers well before the blockers finish.
            burst_blockers = [s.client() for _ in range(4)]
            burst_fast = [s.client() for _ in range(2)]
            began = time.monotonic()
            for c in burst_blockers:
                c.send("GET /sleep/2000 HTTP/1.1\r\nHost: a\r\n\r\n")
            for c in burst_fast:
                c.send("GET /hello HTTP/1.1\r\nHost: a\r\n\r\n")
            for c in burst_fast:
                assert c.reply()[0] == 200
                c.socket.close()
            spill_s = time.monotonic() - began
            assert spill_s < 1.2, f"preloaded burst waited {spill_s:.3f}s (blockers are 2.0s)"
            # Additional blockers still leave room for fast follow-up work.
            more_blockers = [s.client() for _ in range(2)]
            for c in more_blockers:
                c.send("GET /sleep/2000 HTTP/1.1\r\nHost: a\r\n\r\n")
            quick(s, "/hello", limit=1.0)
            for c in burst_blockers + more_blockers:
                assert c.reply()[0] == 200
                c.socket.close()
            return f"{idle_threads} threads before burst, spill {spill_s * 1000:.1f}ms"
    finally:
        os.sched_setaffinity(0, old)


@case
def overflow_wakes_under_steady_short_blockers():
    """Steady short blocking calls (< 5 ms) must still wake overflow workers by queue age."""
    old = os.sched_getaffinity(0)
    os.sched_setaffinity(0, {min(old)})
    try:
        queue_ms = 250 if (OPTIONS.asan or OPTIONS.tsan) else 60
        with Server(workers=16, exchanges=2, downloads=2, queue_ms=queue_ms) as s:
            assert s.get("/hello")[0] == 200
            idle_threads = s.status("Threads")
            clients = [s.client(timeout=5) for _ in range(80)]
            try:
                began = time.monotonic()
                for c in clients:
                    c.send("GET /sleep/4 HTTP/1.1\r\nHost: a\r\n\r\n")
                statuses = [c.reply()[0] for c in clients]
                elapsed_ms = (time.monotonic() - began) * 1000
                after_threads = s.status("Threads")
            finally:
                for c in clients:
                    c.socket.close()
            bad = [st for st in statuses if st != 200]
            assert not bad, f"{len(bad)}/80 failed (statuses={set(bad)}, elapsed={elapsed_ms:.1f}ms, threads {idle_threads}->{after_threads})"
            assert after_threads >= idle_threads + 4, f"overflow workers did not wake: threads {idle_threads}->{after_threads}"
            return f"80/80 200 in {elapsed_ms:.1f}ms, threads {idle_threads}->{after_threads}"
    finally:
        os.sched_setaffinity(0, old)


@case
def keep_alive_updates_client_identity_for_fairness():
    """A reused keep-alive connection counts toward its latest client when making room."""
    with Server(max_connections=20, workers=4) as s:
        heavy = [s.client() for _ in range(10)]
        others = [s.client() for _ in range(6)]
        newcomers = []
        try:
            # First request: `heavy` look like 10 distinct clients; `others` all look like `dominant`.
            for i, c in enumerate(heavy):
                assert c.get("/hello", headers={"X-Forwarded-For": f"init-{i}"})[0] == 200
            for c in others:
                assert c.get("/hello", headers={"X-Forwarded-For": "dominant"})[0] == 200
            # Second request on the same keep-alive connections swaps identities: now `heavy` all
            # belong to `dominant` (10 connections) while `others` are 6 distinct clients (1 each).
            for c in heavy:
                assert c.get("/hello", headers={"X-Forwarded-For": "dominant"})[0] == 200
            for i, c in enumerate(others):
                assert c.get("/hello", headers={"X-Forwarded-For": f"present-{i}"})[0] == 200
            # Past SAFE_NS (5 s) so idle connections can be evicted when max_connections is reached.
            time.sleep(5.3)
            for i in range(6):
                c = s.client()
                newcomers.append(c)
                c.send(f"GET /hello HTTP/1.1\r\nHost: a\r\nX-Forwarded-For: newcomer-{i}\r\n\r\n")
            time.sleep(0.4)
            # Every distinct current client in `others` must survive; `dominant` (`heavy`) gives way.
            for i, c in enumerate(others):
                assert c.get("/hello", headers={"X-Forwarded-For": f"present-{i}"})[0] == 200, f"distinct client {i} was closed"
            closed_heavy = sum(1 for c in heavy if c.closed(0.05))
            assert closed_heavy > 0, "expected make_room to close connections of current dominant client"
            return f"closed {closed_heavy}/10 of dominant, kept 6/6 distinct"
        finally:
            for c in heavy + others + newcomers:
                c.socket.close()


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


@case
def no_lost_wakeups_across_cpu_counts():
    """Repeated idle/burst Dekker poller wakeups never stall on 1, 2, or 4 processors."""
    old = os.sched_getaffinity(0)
    avail = sorted(old)
    tested = [n for n in (1, 2, 4) if n <= len(avail)]
    try:
        for ncpus in tested:
            os.sched_setaffinity(0, set(avail[:ncpus]))
            with Server(workers=8, exchanges=2, downloads=2, costly=1) as s:
                def wave_client(cid):
                    with s.client(timeout=20) as c:
                        for step in range(4):
                            st, _, body = c.get(f"/who/c{cid}_{step}")
                            assert st == 200 and body.startswith(f"c{cid}_{step} ".encode()), (ncpus, st, body)
                            # Short gap lets the poller enter and exit sleep repeatedly.
                            time.sleep(0.002)

                for _ in range(6):
                    with concurrent.futures.ThreadPoolExecutor(8) as pool:
                        list(pool.map(wave_client, range(8)))
                    time.sleep(0.01)
        return f"cpus={tested}"
    finally:
        os.sched_setaffinity(0, old)


@case
def parallel_requests():
    with Server(workers=16) as s:
        gate = threading.Barrier(500)
        def one(i):
            with s.client() as c:
                gate.wait()
                body = b"%d" % i * 1000
                for _ in range(3):
                    c.send(b"POST /count HTTP/1.1\r\nHost: a\r\nContent-Length: %d\r\n\r\n" % len(body) + body)
                    if c.reply()[2] != b"%d %d\n" % (len(body), zlib.crc32(body)):
                        return False
            return True
        with concurrent.futures.ThreadPoolExecutor(500) as pool:
            assert all(pool.map(one, range(500)))


@case
def overload_is_refused():
    with Server(workers=1, max_queue=2, queue_ms=600) as s:
        clients = [s.client() for _ in range(6)]
        clients[0].send("GET /sleep/1000 HTTP/1.1\r\nHost: a\r\n\r\n")
        time.sleep(0.2)
        for c in clients[1:]:
            c.send("GET /hello HTTP/1.1\r\nHost: a\r\n\r\n")
            time.sleep(0.02)
        # Three find the queue full. Two wait, but longer than anyone should.
        for c in clients[3:]:
            status, headers, _ = c.reply()
            assert status == 503 and headers["retry-after"] == "2" and c.closed()
        assert clients[0].reply()[0] == 200
        for c in clients[1:3]:
            assert c.reply()[0] == 503
        assert s.get("/hello")[0] == 200


@case
def connection_limit():
    with Server(max_connections=10) as s:
        clients = [s.client() for _ in range(10)]
        for c in clients:
            assert c.get("/hello")[0] == 200
        late = s.client()
        late.send("GET /hello HTTP/1.1\r\nHost: a\r\n\r\n")
        assert not late.closed(0.5)
        clients[0].socket.close()
        late.socket.settimeout(5)
        assert late.reply()[0] == 200


@case
def out_of_descriptors():
    with Server(files=60, workers=4) as s:
        clients = [s.client() for _ in range(100)]
        time.sleep(0.3)
        before = s.cpu()
        time.sleep(1)
        assert s.cpu() - before < 0.3, "it spins"
        assert clients[0].get("/hello")[0] == 200
        for c in clients:
            c.socket.close()
        assert s.get("/hello")[0] == 200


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
def clients_that_leave():
    with Server(workers=4) as s:
        for _ in range(20):
            with s.client() as c:
                c.send("POST /count HTTP/1.1\r\nHost: a\r\nContent-Length: 1000000\r\n\r\nabc")
            with s.client() as c:
                c.send("GET /stream/100000000 HTTP/1.1\r\nHost: a\r\n\r\n")
                c.head()
                # A reset instead of a normal end.
                c.socket.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, b"\1\0\0\0\0\0\0\0")
        assert "ClientGone" in s.log("[/count]")
        assert "ClientGone" in s.log("[/stream/")
        for _ in range(8):
            assert s.get("/hello")[0] == 200


@case
def server_sent_events():
    with Server() as s:
        with s.client() as c:
            c.send("GET /events HTTP/1.1\r\nHost: a\r\n\r\n")
            status, headers = c.head()
            assert headers["content-type"] == "text/event-stream"
            began = time.monotonic()
            for i in range(5):
                c.until(b"data: number %d\n\n" % i)
            took = time.monotonic() - began
            assert 0.15 < took < 1.5, took
        assert "ClientGone" in s.log("[/events]", 1)
        # Bytes that nobody reads yet must not keep the wait for the next event busy.
        with s.client() as c:
            c.send("GET /events HTTP/1.1\r\nHost: a\r\n\r\n")
            c.until(b"number 1\n")
            c.send("GET /hello HTTP/1.1\r\n")
            before = s.cpu()
            c.until(b"number 21\n")
            assert s.cpu() - before < 0.3, "it spins"


@case
def cut_replies_look_cut():
    with Server() as s, s.client() as c:
        # Nothing was sent when the handler broke its promise, so there is still room for the truth.
        assert c.get("/broken")[0] == 500 and c.closed()


@case
def drain():
    with reserve() as held, Server(f"127.0.0.1:{held.getsockname()[1]}", drain_ms=5000) as s:
        with s.client() as stream, s.client() as running, s.client() as idle:
            stream.send("GET /events HTTP/1.1\r\nHost: a\r\n\r\n")
            stream.until(b"number 1\n")
            # Hold the last byte until the listener is gone.
            body = b"x" * 65_537
            running.send(f"POST /count HTTP/1.1\r\nHost: a\r\nContent-Length: {len(body)}\r\n\r\n")
            running.send(body[:-1])
            s.log("counting body")
            # Signal as soon as the reply arrives. The worker may still be returning this connection.
            assert idle.get("/hello")[0] == 200
            began = time.monotonic()
            s.signal()
            assert idle.closed(1)
            try:
                socket.create_connection(held.getsockname(), timeout=1).close()
                raise AssertionError("it still accepts")
            except ConnectionRefusedError:
                pass
            stream.until(b"event: bye")
            running.send(body[-1:])
            status, headers, reply = running.reply()
            assert (status, reply, headers["connection"]) == (200, f"{len(body)} {zlib.crc32(body)}\n".encode(), "close")
        assert s.wait() == 0 and time.monotonic() - began < 2
        s.log("stopped")


@case
def drain_starts_nothing():
    with Server(workers=1) as s:
        running = s.client()
        running.send("GET /sleep/2000 HTTP/1.1\r\nHost: a\r\n\r\n")
        time.sleep(0.2)
        waiting = [s.client() for _ in range(3)]
        for c in waiting:
            c.send("GET /who/waiting HTTP/1.1\r\nHost: a\r\n\r\n")
        time.sleep(0.2)
        began = time.monotonic()
        s.signal()
        for c in waiting:
            status, headers, _ = c.reply()
            assert (status, headers["connection"]) == (503, "close") and c.closed()
            c.socket.close()
        assert time.monotonic() - began < 1, "they waited for the running request"
        assert running.reply()[2] == b"slept\n"
        running.socket.close()
        assert s.wait() == 0
        assert not [l for l in s.lines if "/who/" in l], "a handler was started"


@case
def drain_forgets_clients_that_left():
    with Server(workers=1) as s:
        running = s.client()
        running.send("GET /sleep/1000 HTTP/1.1\r\nHost: a\r\n\r\n")
        time.sleep(0.2)
        for _ in range(2):
            s.client().socket.close()
        time.sleep(0.2)
        s.signal()
        assert running.reply()[2] == b"slept\n"
        running.socket.close()
        assert s.wait() == 0
        logged = [l for l in s.lines if l.startswith("log ")]
        assert len(logged) == 1 and "/sleep/" in logged[0], logged


@case
def drain_deadline():
    with Server(drain_ms=300) as s, s.client() as deaf, s.client() as upload:
        upload.send("POST /count HTTP/1.1\r\nHost: a\r\nContent-Length: 10\r\n\r\n")
        deaf.send("GET /sleep/60000 HTTP/1.1\r\nHost: a\r\n\r\n")
        time.sleep(0.2)
        began = time.monotonic()
        s.signal(signal.SIGINT)
        # The one that waits for its client is told; the one that doesn't look goes with the process.
        assert upload.reply()[0] == 503
        assert s.wait() == 1 and 2 < time.monotonic() - began < 5


@case
def second_signal():
    with Server() as s, s.client() as c:
        c.send("GET /sleep/60000 HTTP/1.1\r\nHost: a\r\n\r\n")
        time.sleep(0.2)
        s.signal()
        time.sleep(0.4)
        assert s.process.poll() is None
        began = time.monotonic()
        s.signal()
        assert s.wait() == 130
        # ThreadSanitizer adds a second of its own to every exit.
        assert OPTIONS.tsan or time.monotonic() - began < 1


@case
def addresses():
    with Server("[::1]:0") as s, s.client("::1") as c:
        assert c.get("/who/x")[2].decode().split()[2].startswith("[::1]:")
        taken = subprocess.run([BINARY, f"[::1]:{s.port}"], capture_output=True, text=True)
        assert taken.returncode == 1 and "Listen" in taken.stderr
    with Server("[::]:0") as s, s.client("127.0.0.1") as c:
        assert c.get("/who/x")[2].decode().split()[2].startswith("127.0.0.1:")
    for bad in ("nonsense", "127.0.0.1", "127.0.0.1:99999", "example.com:80", ""):
        r = subprocess.run([BINARY, bad], capture_output=True, text=True)
        assert r.returncode == 1 and "BadAddress" in r.stderr, (bad, r.stderr)


@case
def fuzz():
    seed = OPTIONS.seed
    rng = random.Random(seed)
    words = [b"GET ", b"POST ", b"HEAD ", b"/count", b"/echo", b"/small", b"/hello", b"/who/", b"%", b"%ff", b"?q=", b" HTTP/1.1\r\n",
             b" HTTP/1.0\r\n", b"\r\n", b"\n", b"\r", b"\0", b": ", b"Host: a\r\n", b"Content-Length: ", b"Transfer-Encoding: chunked\r\n",
             b"Connection: keep-alive\r\n", b"Expect: 100-continue\r\n", b"3", b"0", b"ffffffffffffffff", b"18446744073709551616",
             b"\r\n\r\n", b"0\r\n\r\n", b"3\r\nabc\r\n", b"\xff" * 9, b"a" * 5000]
    good = b"POST /count HTTP/1.1\r\nHost: a\r\nContent-Length: 3\r\n\r\nabcPOST /echo HTTP/1.1\r\nHost: a\r\nTransfer-Encoding: chunked\r\n\r\n3\r\nabc\r\n0\r\n\r\n"
    with Server(workers=8, head_ms=300, body_ms=300) as s:
        def one(data):
            with s.client(timeout=5) as c:
                try:
                    half = len(data) // 2
                    c.send(data[:half])
                    c.send(data[half:])
                    c.socket.shutdown(socket.SHUT_WR)
                    while c.more():
                        pass
                except (ConnectionResetError, BrokenPipeError, OSError):
                    pass
        inputs = []
        for _ in range(3000):
            if rng.random() < 0.5:
                inputs.append(b"".join(rng.choice(words) for _ in range(rng.randrange(1, 20))))
            else:
                text = bytearray(good)
                for _ in range(rng.randrange(1, 5)):
                    text[rng.randrange(len(text))] = rng.randrange(256)
                inputs.append(bytes(text))
        with concurrent.futures.ThreadPoolExecutor(32) as pool:
            list(pool.map(one, inputs))
        assert s.process.poll() is None and s.get("/hello")[0] == 200, f"seed {seed}"
        s.log("[/hello]")
        answers = [l.split("] ")[-1].split()[0] for l in s.lines if l.startswith("log ")]
        # Both kinds, or the input is too wild or too tame to test anything.
        assert answers.count("200") > 300 and answers.count("400") > 300, answers[:50]
        return f"{len(inputs)} inputs, {len(answers)} replies, {answers.count('200')} of them 200"


def hammer(port, seconds, connections, results):
    """One process of the benchmark: as many requests as fit on a few connections."""
    request = b"GET /hello HTTP/1.1\r\nHost: a\r\n\r\n"
    sockets = [socket.create_connection(("127.0.0.1", port)) for _ in range(connections)]
    sockets[0].sendall(request)
    size = len(sockets[0].recv(4096))
    done, times, end = 0, [], time.perf_counter() + seconds
    while time.perf_counter() < end:
        began = time.perf_counter()
        for c in sockets:
            c.sendall(request)
        for c in sockets:
            got = 0
            # The request number in the reply grows, so its length may too.
            while got < size:
                got += len(c.recv(4096))
        times.append(time.perf_counter() - began)
        done += connections
    results.put((done, sorted(times)[len(times) // 2]))


def bench():
    clients = min(16, max(1, (os.cpu_count() or 2) // 2))
    for connections in (1, 8):
        with subprocess.Popen([BINARY, "127.0.0.1:0"], stderr=subprocess.PIPE, text=True) as p:
            port = int(p.stderr.readline().rsplit(":", 1)[1])
            log = threading.Thread(target=lambda: [None for _ in iter(lambda: p.stderr.read(1 << 20), "")])
            log.start()
            results = multiprocessing.Queue()
            workers = [multiprocessing.Process(target=hammer, args=(port, 5, connections, results)) for _ in range(clients)]
            for w in workers:
                w.start()
            got = [results.get() for _ in workers]
            for w in workers:
                w.join()
            p.terminate()
            log.join()
        total = sum(n for n, _ in got) / 5
        print(f"{clients * connections} connections from {clients} Python processes: {total:,.0f} requests/s, "
              f"median round of {connections}: {sorted(t for _, t in got)[len(got) // 2] * 1e6:.0f} µs")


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
    parser.add_argument("--bench", action="store_true")
    parser.add_argument("--megabytes", type=int, default=1024, help="size of the big bodies")
    parser.add_argument("--seed", type=int, default=random.randrange(1 << 32), help="for the fuzz case")
    OPTIONS = parser.parse_args()
    # scripts/check gives every run.py the path of blood-source, which is not needed here.
    OPTIONS.names = [name for name in OPTIONS.names if "/" not in name]
    BINARY = build()
    if OPTIONS.bench:
        return bench()
    print(f"fuzz seed {OPTIONS.seed}")
    chosen = [f for f in CASES if not OPTIONS.names or any(n in f.__name__ for n in OPTIONS.names)]
    # Those that measure memory or time against a busy machine run by themselves.
    alone = [f for f in chosen if f.__name__ in (
        "many_idle_connections", "parallel_requests", "out_of_descriptors",
        "elastic_overflow_avoids_starvation", "overflow_wakes_under_steady_short_blockers",
        "no_lost_wakeups_across_cpu_counts",
    )]
    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        failures = list(pool.map(run, [f for f in chosen if f not in alone]))
    failures += [run(f) for f in alone]
    failures = [f for f in failures if f]
    for f in failures:
        print("\n" + f)
    print(f"{len(chosen) - len(failures)} of {len(chosen)} cases passed")
    sys.exit(1 if failures or not chosen else 0)


if __name__ == "__main__":
    main()
