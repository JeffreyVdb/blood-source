#!/usr/bin/env python3
"""Mirrors with a disk that is full, or nearly: tests/mirrors/full_disk.py [binary]

`tests/mirrors/run.py` starts it, in a namespace in which it may mount. In each round the other side has something new, and
the disk gets a little more room than before, so that it is full at another place each time: while it is fetched, while it
is brought in, and while the refs move. A round ends with a repository in which nothing is broken and every ref is an
old one or a new one, and with room again the next sync brings the rest.
"""

import collections
import concurrent.futures
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from mirrors.run import Here, address, plain, push, source, wait  # noqa: E402
from merges.full_disk import Disk, enter_namespace  # noqa: E402

KB = 1024

ROOM = [0, 96, 400, 3000]


def stuck(here, before=-1):
    """How often the server could not write down how a task ended, or whether that is more often than before."""
    n = sum(1 for e in here.server.lines if e and e["msg"] == "could not write down what became of a task")
    return n if before < 0 else n > before


def rounds(top, two_disks, side, word):
    counts = collections.Counter()
    top.mkdir()
    there = plain(top / "there")
    (top / "here").mkdir()
    disks = [Disk(top / "here/data", "400m")]
    here = Here(top / "here", "[large_files]\nkeep_free_mb = 0\n")
    try:
        if two_disks:
            # A running server has its socket for the worker in there.
            assert here.server.stop() == 0
            shutil.rmtree(here.data / "work", ignore_errors=True)
            disks.append(Disk(here.data / "work", "400m"))
            here.restart()
        number, work = source(there)
        here.serve_worker()
        copy = here.pull(address(there, "ada/src"))["id"]
        here.synced(copy)
        for n, kb in enumerate(ROOM):
            old = here.refs(copy)
            there.commit(work, f"more {n}", 300 * KB)
            push(there, work, "src", "main", f"main:refs/heads/new{n}")
            new = there.refs(number)
            said = stuck(here)
            here.close_gate("full", side, word, None if word == "fetch" else here.directory(copy))
            here.sync("bob/copy")
            here.reached("full")
            full = disks[-1] if word == "fetch" and side == "before" else disks[0]
            full.leave(kb * KB)
            here.open_gate("full")
            # What cannot be written down now is tried again until it can, or in a minute. Nobody waits for that here.
            wait(lambda: not here.query("SELECT 1 FROM tasks WHERE kind = 'mirror.sync' AND state = 'running'") or stuck(here, said), why=here.state)
            assert here.server.process.poll() is None and here.worker.poll() is None, "a process ended"
            now = here.refs(copy)
            for name in {*old, *new}:
                assert now.get(name) in (old.get(name), new.get(name)), (name, now.get(name), old.get(name), new.get(name))
            counts["done" if now == new else "failed"] += 1
            full.free()
            wait(lambda: not here.query("SELECT 1 FROM tasks WHERE kind = 'mirror.sync' AND state = 'running'"), why=here.state)
            here.sync("bob/copy")
            # If not even the failure could be written down, that comes first.
            if here.settled(copy)[2]:
                here.sync("bob/copy")
            here.synced(copy)
            assert here.check(copy) == new, (kb, here.refs(copy), new)
            wait(lambda: not here.jobs(), why=here.state)
            left = [p.name for p in (here.directory(copy) / "objects").rglob("tmp_*")]
            assert not left, left
        here.worker.terminate()
        assert here.worker.wait(timeout=30) == 0 and here.server.stop() == 0
        return counts
    except BaseException:
        print(here.state(), flush=True)
        raise
    finally:
        here.close()
        there.close()
        for d in reversed(disks):
            d.close()


CASES = {
    "one disk, full while refs move": (False, "before", "update-ref"),
    "two disks, full while it comes in": (True, "after", "fetch"),
}


def main():
    if len(sys.argv) > 1:
        accounts.BINARY = Path(sys.argv[1]).resolve()
    if not accounts.BINARY.is_file():
        sys.exit(__doc__)
    if sys.argv[2:] != ["inside"]:
        enter_namespace(__file__)
        if os.environ.get("CI"):
            sys.exit("This test needs `unshare -Urm` or sudo without a password.")
        print("SKIPPED the tests of a full disk: they need `unshare -Urm` or sudo without a password", flush=True)
        return
    top = Path(tempfile.mkdtemp(prefix="bs-mirrors-full-"))
    try:
        with concurrent.futures.ThreadPoolExecutor(len(CASES)) as pool:
            jobs = {name: pool.submit(rounds, top / str(n), *case) for n, (name, case) in enumerate(CASES.items())}
            for name, job in jobs.items():
                counts = job.result()
                print(f"{name}: " + ", ".join(f"{n} {what}" for what, n in sorted(counts.items())), flush=True)
                assert counts["done"] and counts["failed"], "the disk was not full at the right moments"
    finally:
        shutil.rmtree(top, ignore_errors=True)
    print("a full disk loses nothing, and the next sync brings the rest")


if __name__ == "__main__":
    main()
