#!/usr/bin/env python3
"""Merge with a disk that is full, or nearly: tests/merges/full_disk.py [binary]

The data directory is on a small tmpfs with a file that takes up space. Before each step a little more is
free, from nothing at all, page by page, until merging works. So the disk gets full while Git writes the
merge, while the merge is written down, after Git moved the branch, and when the server notes what
happened. Each time the merge is either there as a whole or not at all, and with room again it can be made,
sometimes with the same server and sometimes after a `kill -9`. The same for opening merge requests.
"""

import base64
import collections
import concurrent.futures
import errno
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from git.world import FORMATS, World  # noqa: E402

PAGE = 4096
METHODS = ("merge", "squash", "rebase")
# With this much room everything works. The steps in between are pages, first single ones and then more.
STEPS = [*range(0, 56), *range(56, 96, 8), *range(96, 224, 32)]


class Disk:
    def __init__(self, path, size="120m"):
        self.path, self.ballast = path, path / "ballast"
        path.mkdir()
        subprocess.run(["mount", "-t", "tmpfs", "-o", f"size={size},mode=700", "tmpfs", path], check=True)

    def leave(self, wanted):
        """Fills the disk up to `wanted` bytes."""
        while True:
            self.free()
            now = os.statvfs(self.path)
            try:
                with self.ballast.open("wb") as f:
                    os.posix_fallocate(f.fileno(), 0, now.f_bavail * now.f_bsize - wanted)
                return
            except OSError as e:
                # The server took a page meanwhile.
                assert e.errno == errno.ENOSPC, e

    def free(self):
        self.ballast.unlink(missing_ok=True)

    def close(self):
        subprocess.run(["umount", "-l", self.path], check=True)


class Full:
    def __init__(self, top, format, method):
        top.mkdir()
        self.method, self.counts, self.next = method, collections.Counter(), 0
        self.disk = Disk(top / "data")
        self.w = World(top, people=("bob",), ssh=False)
        self.w.start()
        self.id = self.w.create("tool", object_format_name=format)["id"]
        here = self.w.make(format=format)
        self.w.git("bob", "push", "-q", self.w.url("bob/tool", "bob", "http"), "main", cwd=here)

    def ask(self, method, path, body=None):
        """The status and the answer. 0 if the server gave none."""
        try:
            status, text, _ = self.w.raw(method, f"/api/v1/repos/bob/tool/{path}", None if body is None else json.dumps(body), Authorization="token " + self.w.tokens["bob"])
        except OSError:
            return 0, {}
        return status, json.loads(text) if text else {}

    def branch(self):
        self.next += 1
        name = f"f{self.next}"
        status, said = self.ask("POST", f"contents/{name}", {"content": base64.b64encode(name.encode()).decode(), "branch": "main", "new_branch": name})
        assert status == 201, said
        return name

    def open(self, name):
        return self.ask("POST", "pulls", {"title": name, "head": name, "base": "main"})

    def merge(self, number):
        return self.ask("POST", f"pulls/{number}/merge", {"Do": self.method})

    def again(self, step):
        """Room again: for the same server, or for the next one after a kill."""
        if step % 3 == 2:
            self.w.server.kill()
            self.disk.free()
            self.w.start()
            self.counts["restarts"] += 1
        else:
            self.disk.free()
        assert self.w.server.process.poll() is None, "the server ended"

    def is_merged(self, number):
        """What the branch says and what the table says, at this moment."""
        [(name, merged)] = self.w.query("SELECT head_branch, merged_at IS NOT NULL FROM merge_requests JOIN issues ON id = issue_id WHERE number = ?", number)
        files = self.w.git(None, f"--git-dir={self.w.directory(self.id)}", "ls-tree", "--name-only", "refs/heads/main").stdout.split()
        return name in files, bool(merged)

    def merges(self):
        for step, pages in enumerate(STEPS):
            number = self.open(self.branch())[1]["number"]
            # The log of the database keeps the room that it once had, and with it all that a merge writes there. A
            # server that stops removes it, so now every page has to be found.
            self.w.server.stop()
            self.w.start()
            self.disk.leave(pages * PAGE)
            status, said = self.merge(number)
            there, noted = self.is_merged(number)
            assert there or not noted, f"!{number} is noted as merged, and the branch does not have it"
            if status == 200:
                assert there and noted, f"!{number}: a client was told of a merge that is not there"
            self.counts["merged" if status == 200 else "cut between Git and the record" if there and not noted else "merged, and the answer was an error" if there else "refused, nothing changed"] += 1
            self.again(step)
            if there and not noted and step % 3 != 2 and not self.counts["finished without being asked"]:
                until = time.monotonic() + 30
                while self.is_merged(number) != (True, True):
                    assert time.monotonic() < until, "nobody finished a merge that was cut short"
                    time.sleep(0.1)
                self.counts["finished without being asked"] += 1
            # The same request once more: it is made now, or was made before, and never twice.
            status, said = self.merge(number)
            assert status == 200 or (status == 405 and said["code"] == "merge-request-merged"), (pages, status, said, self.w.server.problems()[-3:])
            assert self.is_merged(number) == (True, True)
            if step % 9 == 8:
                self.check()
        self.check()

    def opens(self):
        for step, pages in enumerate(STEPS):
            name = self.branch()
            self.disk.leave(pages * PAGE)
            status, said = self.open(name)
            self.counts["opened" if status == 201 else "not opened"] += 1
            self.again(step)
            again, said = self.open(name)
            assert again in (201, 409), said
            assert status != 201 or again == 409, "a client was told of a merge request that is not there"
            assert self.w.query("SELECT count(*) FROM merge_requests WHERE head_branch = ?", name) == [(1,)]
        self.check()

    def check(self):
        self.w.check(self.id)
        assert self.w.query("SELECT count(*) FROM merge_intents") == [(0,)]
        # The thread makes the refs that the disk had no room for, and tries that every few seconds.
        until = time.monotonic() + 20
        while True:
            try:
                self.w.pulls(self.id)
                break
            except AssertionError:
                if time.monotonic() > until:
                    raise
                time.sleep(0.2)
        # Each merge is there once: one commit on the line of the branch, one entry, one event.
        [(merged,)] = self.w.query("SELECT count(*) FROM merge_requests WHERE merged_at IS NOT NULL")
        line = self.w.git(None, f"--git-dir={self.w.directory(self.id)}", "rev-list", "--first-parent", "refs/heads/main").stdout.split()
        assert len(line) == merged + 1, (len(line), merged)
        assert self.w.query("SELECT count(*), count(DISTINCT issue_id) FROM timeline WHERE kind = 'merged'") == [(merged, merged)]
        assert self.w.query("SELECT count(*), count(DISTINCT json_extract(detail, '$.number')) FROM events WHERE kind = 'merge.merged'") == [(merged, merged)]

    def close(self):
        self.w.close()
        self.disk.close()


def enter_namespace(program=__file__):
    """Start `program` again where mounting is allowed. Returns only if that is impossible."""
    for prefix in (["unshare", "-Urm"], ["sudo", "-n", "unshare", "-m"]):
        try:
            if subprocess.run([*prefix, "true"], capture_output=True).returncode == 0:
                sys.exit(subprocess.run([*prefix, sys.executable, os.path.abspath(program), str(accounts.BINARY), "inside"]).returncode)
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
    top = Path(tempfile.mkdtemp(prefix="bs-full-"))
    counts = collections.Counter()

    def run(job):
        n, (what, method) = job
        full = Full(top / str(n), FORMATS[n % 2], method)
        try:
            what(full)
            return full.counts
        except BaseException:
            print(json.dumps(full.w.server.problems()[-5:], indent=1), flush=True)
            raise
        finally:
            full.close()

    jobs = [(Full.opens, None), *((Full.merges, method) for method in METHODS)]
    with concurrent.futures.ThreadPoolExecutor(len(jobs)) as pool:
        for one in pool.map(run, enumerate(jobs)):
            counts += one
    shutil.rmtree(top, ignore_errors=True)
    for word, count in sorted(counts.items()):
        print(f"        {count:5} {word}")
    assert counts["refused, nothing changed"] > 10 and counts["merged"] > 10 and counts["not opened"] > 5 and counts["finished without being asked"] == len(METHODS), "the disk was not full at the right moments"
    print("ok      a full disk leaves no half merge")


if __name__ == "__main__":
    main()
