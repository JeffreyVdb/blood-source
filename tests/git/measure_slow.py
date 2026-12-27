#!/usr/bin/env python3
"""How long others wait while many clients without an account send or read slowly.

    tests/git/measure_slow.py [--kinds body,clone] [--counts 70,300,1000] [--addresses N] BINARY...

For each kind and number of slow connections it asks for /healthz, for the data of a page and for the refs of a
repository with git, three times each, and prints the slowest, then for a clone of a small repository, once.
`-` is no answer within 10 seconds, or 30 for the clone. The slow
connections come from one address of this machine, or from N with `--addresses`. The numbers in
docs/PERFORMANCE.md are from here.

    head     half a head
    body     a head that promises a body, and one byte of it
    gitbody  the same for a fetch
    raw      asks for a file of 30 MB and reads nothing
    archive  asks for an archive of the same and reads nothing
    clone    asks for all objects and reads nothing
"""

import argparse
import http.client
import os
import resource
import socket
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from git.world import World  # noqa: E402

GIVE_UP = 10
KINDS = ("head", "body", "gitbody", "raw", "archive", "clone")


def packet(text):
    return b"%04x" % (len(text) + 4) + text


def requests(commit):
    """The bytes that a slow client sends, for each kind."""
    want = packet(b"command=fetch\n") + b"0001" + packet(b"ofs-delta\n") + packet(b"want " + commit.encode() + b"\n") + packet(b"done\n") + b"0000"
    fetch = b"POST /bob/pub/git-upload-pack HTTP/1.1\r\nHost: x\r\nGit-Protocol: version=2\r\nContent-Type: application/x-git-upload-pack-request\r\n"
    return {
        "head": b"GET /healthz HTTP/1.1\r\nHost: x\r\nX: ",
        "body": b"POST /api/blood-source/v1/session HTTP/1.1\r\nHost: x\r\nContent-Type: application/json\r\nContent-Length: 1000\r\n\r\n{",
        "gitbody": fetch + b"Content-Length: 1000\r\n\r\n0",
        "raw": b"GET /bob/pub/raw/branch/main/big.bin HTTP/1.1\r\nHost: x\r\n\r\n",
        "archive": b"GET /bob/pub/archive/main.zip HTTP/1.1\r\nHost: x\r\n\r\n",
        "clone": fetch + b"Content-Length: %d\r\n\r\n" % len(want) + want,
    }


def slow(server, data, count, addresses):
    host, port = server.split(":")
    out = []
    for i in range(count):
        s = socket.socket()
        s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
        s.settimeout(5)
        if addresses > 1:
            s.bind((f"127.0.{1 + i % addresses // 250}.{1 + i % addresses % 250}", 0))
        try:
            s.connect((host, int(port)))
            s.sendall(data)
        except OSError:
            s.close()
            continue
        out.append(s)
    return out


def timed(act):
    began = time.monotonic()
    try:
        ok = act()
    except (OSError, http.client.HTTPException, subprocess.TimeoutExpired):
        ok = False
    return time.monotonic() - began if ok else None


def get(server, path):
    link = http.client.HTTPConnection(server, timeout=GIVE_UP)
    try:
        link.request("GET", path)
        answer = link.getresponse()
        answer.read()
        return answer.status == 200
    finally:
        link.close()


def look(world):
    server = world.server.address
    ways = [
        lambda: get(server, "/healthz"),
        lambda: get(server, "/api/blood-source/v1/page/bob/pub"),
        lambda: world.git(None, "ls-remote", world.url("bob/pub", None, "http"), ok=None, timeout=GIVE_UP).returncode == 0,
    ]
    out = []
    for way in ways:
        took = []
        for _ in range(3):
            took.append(timed(way))
            if took[-1] is None:
                break
        out.append("-" if None in took else f"{max(took) * 1000:.0f} ms")
    world.clones = getattr(world, "clones", 0) + 1
    took = timed(lambda: world.git(None, "clone", "-q", world.url("bob/small", None, "http"), f"small-{world.clones}", ok=None, timeout=30).returncode == 0)
    return [*out, "-" if took is None else f"{took * 1000:.0f} ms"]


def prepare(top):
    world = World(top, ssh=False)
    world.start()
    world.create("pub", private=False)
    here = world.make()
    (here / "big.bin").write_bytes(os.urandom(30_000_000))
    world.commit(here)
    world.git("bob", "push", "-q", world.url("bob/pub", "bob", "http"), "main", cwd=here)
    world.create("small", private=False)
    small = world.make()
    world.git("bob", "push", "-q", world.url("bob/small", "bob", "http"), "main", cwd=small)
    return world, world.git(None, "rev-parse", "main", cwd=here).stdout.strip()


def load(world):
    """What a page and a clone cost without any of this: the median of 2000 and of 12."""
    link = http.client.HTTPConnection(world.server.address, timeout=30)
    pages = []
    for _ in range(2000):
        began = time.perf_counter()
        link.request("GET", "/api/blood-source/v1/page/bob/pub")
        link.getresponse().read()
        pages.append(time.perf_counter() - began)
    clones = []
    for n in range(12):
        began = time.perf_counter()
        world.git(None, "clone", "-q", "--bare", world.url("bob/pub", None, "http"), f"clone-{n}")
        clones.append(time.perf_counter() - began)
    return f"page {statistics.median(pages) * 1000:.2f} ms, clone of 30 MB {statistics.median(clones) * 1000:.0f} ms"


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("binaries", nargs="+", metavar="BINARY")
    p.add_argument("--kinds", default=",".join(KINDS))
    p.add_argument("--counts", default="70,300,1000")
    p.add_argument("--addresses", type=int, default=1)
    o = p.parse_args()
    _, most = resource.getrlimit(resource.RLIMIT_NOFILE)
    resource.setrlimit(resource.RLIMIT_NOFILE, (min(most, 65536), most))
    for binary in o.binaries:
        accounts.BINARY = Path(binary).resolve()
        with tempfile.TemporaryDirectory(prefix="bs-slow-", ignore_cleanup_errors=True) as top:
            world, commit = prepare(Path(top).resolve())
            try:
                print(f"\n{binary}: nobody else, {load(world)}")
                print("| Slow connections | `/healthz` | Page | `git ls-remote` | `git clone` |\n|---|---|---|---|---|", flush=True)
                print("| none |", " | ".join(look(world)), "|", flush=True)
                for kind in o.kinds.split(","):
                    for count in map(int, o.counts.split(",")):
                        sockets = slow(world.server.address, requests(commit)[kind], count, o.addresses)
                        time.sleep(1)
                        print(f"| {count} {kind} |", " | ".join(look(world)), "|", flush=True)
                        for s in sockets:
                            s.close()
                        time.sleep(2)
            finally:
                world.close()


if __name__ == "__main__":
    main()
