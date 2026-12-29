#!/usr/bin/env python3
"""Upload large files to a disk that is full, or nearly: tests/lfs/full_disk.py [binary]

The data directory is on a small tmpfs, and before each upload a little more of it is free, from nothing
at all, page by page, until uploads work. So the disk gets full while the file arrives, while it gets its
place, and while the database writes it down. What was confirmed is there, everything else is not there at
all, the message is one for people, and with room again the same upload works, with the same server or
after a `kill -9`. The clean-up works on a full disk or leaves everything as it is.
"""

import collections
import concurrent.futures
import contextlib
import json
import os
import shutil
import socket
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from lfs.world import World, sha, until  # noqa: E402
from merges.full_disk import PAGE, Disk, enter_namespace  # noqa: E402

STEPS = [*range(0, 40), *range(40, 120, 8)]
ATTACHMENT_STEPS = [*range(0, 40, 2), *range(40, 120, 16)]
SIZE = 10 * PAGE


def there(w, repository, data):
    """Whether the repository has it, and that nothing is half."""
    has = sha(data) in w.has(repository)
    rows = w.query("SELECT size FROM large_files WHERE sha256 = ?", sha(data))
    assert has == bool(rows), "a row without a repository"
    if has:
        assert w.large(data).read_bytes() == data, "a row without its file"
    return has


def uploads(top, indexed_steps, cleanup_pages):
    counts = collections.Counter()
    disk = Disk(top / "data", size="40m")
    w = World(top, ssh=False, config="[large_files]\nkeep_free_mb = 0\n")
    try:
        w.start()
        r = w.create("tool")["id"]
        kept = []
        for step, pages in indexed_steps:
            data = os.urandom(SIZE)
            # A server that stops shortens the log of the database, so every page that it needs has to be found.
            w.restart()
            disk.leave(pages * PAGE)
            status, text, _ = w.put("bob/tool", data, "bob")
            has = there(w, r, data)
            assert has or status != 200, "a client was told of a file that is not there"
            if status != 200:
                assert status in (507, 503), (status, text)
                message = json.loads(text)["message"]
                counts[f"{status} {message}"] += 1
            else:
                counts["taken"] += 1
            if step % 3 == 2:
                w.server.kill()
                disk.free()
                w.start()
                counts["restarts"] += 1
            else:
                disk.free()
            assert not list((w.data / "large-files" / "tmp").iterdir()), "something half is left"
            w.upload("bob/tool", data)
            kept.append(data)
            for old in kept[-3:]:
                assert w.get("bob/tool", old, "bob")[1] == old
        for data in kept:
            assert there(w, r, data)
        # The clean-up needs room for the database only.
        for pages in cleanup_pages:
            w.server.stop()
            for data in kept[:3]:
                w.change("DELETE FROM lfs_files WHERE sha256 = ?", sha(data))
                w.change("UPDATE large_files SET unused_since = 1 WHERE sha256 = ?", sha(data))
            w.start()
            disk.leave(pages * PAGE)
            try:
                w.start_task()
                w.run_task(result=None)
            except AssertionError:
                counts["no room to begin the clean-up"] += 1
            disk.free()
            for (sha256,) in w.query("SELECT sha256 FROM large_files"):
                assert w.large(sha256).exists(), "a file went before its row"
            w.server.kill()
            w.start()
            w.run_task()
            for data in kept[:3]:
                assert not w.large(data).exists()
            kept = kept[3:]
            for data in kept:
                assert there(w, r, data)
            counts["clean-ups"] += 1
        return counts
    except BaseException:
        print(json.dumps(w.server.problems()[-5:], indent=1), flush=True)
        raise
    finally:
        w.close()
        disk.close()


def attachments(top, pages_list):
    """The same for files at an issue."""
    counts = collections.Counter()
    disk = Disk(top / "data", size="40m")
    w = World(top, ssh=False, config="[large_files]\nkeep_free_mb = 0\n")

    def attach(data):
        return w.call("POST", "api/v1/repos/bob/tool/issues/1/assets?name=a", data, "bob", headers={"Content-Type": "application/octet-stream"})
    try:
        w.start()
        w.create("tool")
        w.ask("bob", "POST", "repos/bob/tool/issues", {"title": "One"}, 201)
        for pages in pages_list:
            data = os.urandom(SIZE)
            w.restart()
            disk.leave(pages * PAGE)
            status, text, _ = attach(data)
            rows = w.query("SELECT uuid FROM attachments WHERE sha256 = ?", sha(data))
            assert len(rows) == (status == 201), (status, text, rows)
            disk.free()
            if status == 201:
                counts["attached"] += 1
            else:
                assert status in (507, 503, 500), (status, text)
                counts[f"attaching: {status} {json.loads(text)['message']}"] += 1
                assert not w.large(data).exists(), "a file that nobody refers to"
                assert attach(data)[0] == 201
            [(uuid,)] = w.query("SELECT uuid FROM attachments WHERE sha256 = ?", sha(data))
            assert w.call("GET", f"attachments/{uuid}", None, "bob")[1] == data
            assert not list((w.data / "large-files" / "tmp").iterdir()), "something half is left"
        return counts
    except BaseException:
        print(json.dumps(w.server.problems()[-5:], indent=1), flush=True)
        raise
    finally:
        w.close()
        disk.close()


def taken(top, without=()):
    """The bytes of the disk that the files under `top` take."""
    sum_ = 0
    for path in top.rglob("*"):
        if not any(path.is_relative_to(w) for w in without):
            with contextlib.suppress(FileNotFoundError):
                sum_ += path.lstat().st_blocks * 512
    return sum_


def two_people(top):
    """One person announces more than there is room for and sends next to nothing. Others notice nothing of it."""
    disk = Disk(top / "data")
    w = World(top, people=("ada", "bob", "carol"), ssh=False, config="[large_files]\nkeep_free_mb = 10\n")
    try:
        w.start()
        for who in ("bob", "carol"):
            w.create("tool", who=who)
        disk.leave(40_000_000)
        others = lambda: taken(disk.path, (w.data / "large-files", disk.ballast))  # noqa: E731
        before = others()
        slow = []
        for n in range(8):
            data = bytes([n]) * 3_500_000
            s = socket.create_connection(w.server.address.split(":"))
            s.sendall(f"PUT /bob/tool.git/info/lfs/objects/{sha(data)}/{len(data)} HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer {w.tokens['bob']}\r\nContent-Length: {len(data)}\r\n\r\n".encode() + data[:70_000])
            slow.append((s, data))
        until(lambda: len(list((w.data / "large-files" / "tmp").iterdir())) == 8 or None)
        w.upload("carol/tool", os.urandom(20_000_000), "carol")
        # The same file twice in one question needs its room once.
        mine = os.urandom(6_000_000)
        _, answer = w.batch("carol/tool", "upload", mine, mine, who="carol")
        assert ["actions" in o for o in answer["objects"]] == [True, True], answer
        # What does not fit any more ends, and the room that uploads have to leave is still there.
        ended = 0
        for s, data in slow:
            with contextlib.suppress(OSError):
                s.sendall(data[70_000:])
            with contextlib.suppress(OSError):
                ended += s.recv(100).startswith(b"HTTP/1.1 200")
            s.close()
        # Uploads leave 10 MB to the byte. Only what everything else has taken since, the database above all, is missing from it:
        # that is what this room is for.
        now, grown = os.statvfs(disk.path), others() - before
        free = now.f_bavail * now.f_bsize
        assert 0 < ended < 8 and free + max(grown, 0) >= 10_000_000, (ended, free, grown)
        until(lambda: not list((w.data / "large-files" / "tmp").iterdir()))
        w.upload("carol/tool", b"small", "carol")
    except BaseException:
        print(json.dumps(w.server.problems()[-5:], indent=1), flush=True)
        raise
    finally:
        w.close()
        disk.close()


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
    top, counts = Path(tempfile.mkdtemp(prefix="bs-lfs-full-")), collections.Counter()
    indexed = list(enumerate(STEPS))
    jobs = (
        ("one-a", lambda at: uploads(at, indexed[:25], (0, 1, 2))),
        ("one-b", lambda at: uploads(at, indexed[25:], (4, 8, 40))),
        ("two", two_people),
        ("three", lambda at: attachments(at, ATTACHMENT_STEPS)),
    )

    def run_job(item):
        name, test = item
        place = top / name
        place.mkdir()
        return test(place)

    try:
        with concurrent.futures.ThreadPoolExecutor(len(jobs)) as pool:
            for part in pool.map(run_job, jobs):
                if part:
                    counts += part
    finally:
        shutil.rmtree(top, ignore_errors=True)
    for word, count in sorted(counts.items()):
        print(f"        {count:5} {word}")
    assert counts["attached"] > 3 and sum(n for word, n in counts.items() if word.startswith("attaching")) > 3, "the disk was not full at the right moments"
    assert counts["taken"] > 5 and sum(n for word, n in counts.items() if word[:3] in ("507", "503")) > 10, "the disk was not full at the right moments"
    print("ok      a full disk leaves no half file")


if __name__ == "__main__":
    main()
