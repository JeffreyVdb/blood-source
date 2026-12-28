#!/usr/bin/env python3
"""Packing with a disk that is full, or nearly: tests/worker/full_disk.py [binary]

`tests/worker/run.py` starts it, in a namespace in which it may mount. Before each round the disk gets a little more
room than before, from almost none until packing works, so that it is full at another place each time: while the packs are
made in `work`, and while they are brought into the repository. That is once one disk and once two, for then the packs
are copied. A round ends with everything that was confirmed, and with room again the next one packs.
"""

import collections
import concurrent.futures
import ctypes
import errno
import os
import random
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from worker.run import FORMATS, Shop, wait  # noqa: E402

KB = 1024
LIBC = ctypes.CDLL(None, use_errno=True)
MS_REMOUNT = 32


class Disk:
    def __init__(self, path, size):
        self.path, self.ballast = path, path / "ballast"
        path.mkdir(mode=0o700, exist_ok=True)
        subprocess.run(["mount", "-t", "tmpfs", "-o", f"size={size},mode=700", "tmpfs", path], check=True)

    def leave(self, wanted):
        while True:
            self.free()
            now = os.statvfs(self.path)
            try:
                with self.ballast.open("wb") as f:
                    os.posix_fallocate(f.fileno(), 0, max(now.f_bavail * now.f_bsize - wanted, 1))
                return
            except OSError as e:
                assert e.errno == errno.ENOSPC, e

    def free(self):
        self.ballast.unlink(missing_ok=True)

    def resize(self, size):
        """At once, which a file that takes up space is not. `False` if more than that is there already."""
        # The program `mount` repeats all options, and in a namespace some of them are refused.
        if LIBC.mount(b"tmpfs", os.fsencode(self.path), None, MS_REMOUNT, f"size={size}".encode()) == 0:
            return True
        assert ctypes.get_errno() == errno.EINVAL, os.strerror(ctypes.get_errno())
        return False

    def shrink(self):
        """Leaves next to nothing."""
        while True:
            now = os.statvfs(self.path)
            if self.resize((now.f_blocks - now.f_bfree) * now.f_bsize + 4096 * KB):
                return

    def close(self):
        subprocess.run(["umount", "-l", self.path], check=True)


def rounds(top, two_disks, stage, format):
    """The disk gets full at the gate: before the packs are made, or when they are ready to come in."""
    counts = collections.Counter()
    top.mkdir()
    data = Disk(top / "data", "400m")
    disks = [data]
    s = Shop(top, format=format)
    try:
        if two_disks:
            # A running server has its socket for the worker in there.
            assert s.server.stop() == 0
            shutil.rmtree(s.data / "work", ignore_errors=True)
            disks.append(Disk(s.data / "work", "400m"))
            s.start()
        s.serve_worker()
        # What a round makes: about 600 kB of packs, and indexes.
        room = [*range(0, 128, 16), *range(128, 1024, 96), 1500, 2500]
        for n, kb in enumerate(room):
            for _ in range(2):
                s.commit(s.here, f"big {n} {_}", 300 * KB)
                s.push(random.choice(("main", "side")), force=True)
            s.close_gate(stage, "before" if stage == "pack-objects" else "after")
            order = s.order(*(["--full"] if n % 2 else []))
            s.reached()
            job = s.data / "work" / s.jobs()[0]
            full = disks[-1] if stage == "pack-objects" else data
            full.leave(kb * KB)
            s.open_gate()
            said = s.result(order)
            counts[f"{said['result']}"] += 1
            assert s.server.process.poll() is None and s.worker.process.poll() is None, "a process ended"
            if said["result"] != "done":
                s.check_refs()
                counts["failed: " + said["reason"].split(":")[0].split(".")[0][:60]] += 1
            full.free()
            again = s.maintain(*(["--full"] if n % 2 else []))
            assert again["result"] == "done", (kb, said, again)
            wait(lambda: not job.exists() and not s.jobs(), why=s.state)
            s.check_all()
            # Half of a copy would be left here.
            objects = s.directory(s.id) / "objects"
            left = [p.name for p in (*objects.rglob("tmp_*"), *objects.glob("from-work"))]
            assert not left, left
        assert s.worker.stop() == 0 and s.server.stop() == 0
        return counts
    except BaseException:
        print(s.state(), flush=True)
        raise
    finally:
        s.close()
        for d in reversed(disks):
            d.close()


def filled_while_copying(top, format):
    """Two disks, and that of the repository gets full while a large pack is copied there."""
    counts = collections.Counter()
    top.mkdir()
    disks = [Disk(top / "data", "800m")]
    s = Shop(top, format=format)
    try:
        # A running server has its socket for the worker in there.
        assert s.server.stop() == 0
        shutil.rmtree(s.data / "work", ignore_errors=True)
        disks.append(Disk(s.data / "work", "800m"))
        s.start()
        s.serve_worker()
        s.commit(s.here, "large", 80_000 * KB)
        s.push()
        packs = s.directory(s.id) / "objects/pack"
        taken = s.directory(s.id) / "objects/from-work/pack"
        for n in range(3):
            s.push()
            order = s.order("--full")
            while order.poll() is None:
                if any(taken.glob("*.new")):
                    disks[0].shrink()
                    break
            said = s.result(order)
            counts["cut" if said["result"] == "failed" else said["result"]] += 1
            if said["result"] == "failed":
                assert "no space" in said["reason"].lower() or "disk" in said["reason"].lower(), said
                s.check_refs()
            assert disks[0].resize("800m")
            assert s.maintain("--full")["result"] == "done"
            s.check_all()
            assert len(s.packs()) == 1 and not list(packs.glob("tmp_*")), sorted(packs.iterdir())
        return counts
    except BaseException:
        print(s.state(), flush=True)
        raise
    finally:
        s.close()
        for d in reversed(disks):
            d.close()


def enter_namespace():
    """Starts again where mounting is allowed. Returns only if that is impossible."""
    for prefix in (["unshare", "-Urm"], ["sudo", "-n", "unshare", "-m"]):
        try:
            if subprocess.run([*prefix, "true"], capture_output=True).returncode == 0:
                sys.exit(subprocess.run([*prefix, sys.executable, os.path.abspath(__file__), str(accounts.BINARY), "inside"]).returncode)
        except FileNotFoundError:
            continue


def main():
    if len(sys.argv) > 1:
        accounts.BINARY = Path(sys.argv[1]).resolve()
    if not accounts.BINARY.is_file():
        sys.exit(__doc__)
    if sys.argv[2:] != ["inside"]:
        enter_namespace()
        if os.environ.get("CI"):
            sys.exit("This test needs `unshare -Urm` or sudo without a password.")
        print("SKIPPED the tests of a full disk: they need `unshare -Urm` or sudo without a password", flush=True)
        return
    top = Path(tempfile.mkdtemp(prefix="bs-worker-full-"))
    cases = [(two, stage) for two in (False, True) for stage in ("pack-objects", "commit-graph")]
    try:
        with concurrent.futures.ThreadPoolExecutor(len(cases) + 1) as pool:
            copying = pool.submit(filled_while_copying, top / "copying", random.choice(FORMATS))
            jobs = [pool.submit(rounds, top / str(n), *case, FORMATS[n % 2]) for n, case in enumerate(cases)]
            for (two, stage), job in zip(cases, jobs):
                counts = job.result()
                print(f"        {'two disks' if two else 'one disk'}, full {'while packs are made' if stage == 'pack-objects' else 'while they come in'}: "
                      + ", ".join(f"{n} {what}" for what, n in sorted(counts.items())), flush=True)
                if stage == "pack-objects":
                    assert counts["done"] > 1 and counts["failed"] > 1, "the disk was not full at the right moments"
                else:
                    # On one disk the new packs are only moved. That needs next to nothing, but not nothing.
                    assert (two and counts["done"] == 0) or (counts["done"] > 1 and counts["failed"] < 5), counts
            counts = copying.result()
            print(f"        two disks, full while a pack is copied: {dict(counts)}", flush=True)
            assert counts["cut"], "the disk was not full at the right moment"
    finally:
        shutil.rmtree(top, ignore_errors=True)
    print("ok      a full disk loses nothing, and the next round packs")


if __name__ == "__main__":
    main()
