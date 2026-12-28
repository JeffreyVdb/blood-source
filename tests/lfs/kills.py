#!/usr/bin/env python3
"""Kill the server before each step of an upload and of the clean-up: tests/lfs/kills.py [binary]

A small library between the server and the system counts the steps that change something under
`large-files` or in the log of the database: a write, a sync, a file that is made, moved or removed. It
kills the server right before step 1, then before step 2, and so on until the work gets done. After each
kill the server starts again, and then:

- every upload that was answered with 200 is there, whole,
- every row in the database has its file, with the right content,
- nothing half is left, and the same upload or clean-up works.

The same count shows that the server does the same whether similar files are here or not.

Python's standard library, git and a C compiler.
"""

import collections
import concurrent.futures
import contextlib
import http.client
import json
import mmap
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from lfs.world import World, sha, until  # noqa: E402

SHIM = r"""
#define _GNU_SOURCE
#include <dlfcn.h>
#include <fcntl.h>
#include <signal.h>
#include <stdarg.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <unistd.h>
/* Shared with the test: how many steps are left, the name of the one before which the server died, and the server.
   SHIM_PART is the directory that counts. A Git with SHIM_CHILD counts too, and its steps kill it with the server. */
static struct { atomic_int left; char name[200]; atomic_int written; atomic_int server; } *state;
static pid_t self;
static int git_child;
static const char *place;
__attribute__((constructor)) static void begin(void) {
    const char *path = getenv("SHIM_STATE");
    int fd = path ? open(path, O_RDWR) : -1;
    if (fd < 0) return;
    void *at = mmap(0, 4096, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    close(fd);
    if (at == MAP_FAILED) return;
    place = getenv("SHIM_PART") ? getenv("SHIM_PART") : "/large-files";
    state = at;
    self = getpid();
    git_child = getenv("SHIM_CHILD") != NULL;
}
static void step(const char *what, const char *path) {
    if (!state || getpid() != self || atomic_load(&state->left) <= 0) return;
    /* A maintenance worker inherits LD_PRELOAD too. Only the server and the Git under test count. */
    pid_t server = atomic_load(&state->server);
    if (server <= 1 || (self != server && !git_child)) return;
    const char *part = strstr(path, place), *log = strstr(path, ".db-wal");
    if (!part && !log) return;
    /* Of the writes to the log between two syncs only the first counts: a transaction that is cut short anywhere in between never was. */
    if (!part && atomic_exchange(&state->written, *what == 'w') && *what == 'w') return;
    if (atomic_fetch_sub(&state->left, 1) != 1) return;
    snprintf(state->name, sizeof state->name, "%s %s", what, part ? part : log);
    kill(server, SIGKILL);
    kill(self, SIGKILL);
    for (;;) pause();
}
static void step_fd(const char *what, int fd) {
    if (!state || atomic_load(&state->left) <= 0) return;
    char link[64], path[4096];
    snprintf(link, sizeof link, "/proc/self/fd/%d", fd);
    ssize_t n = readlink(link, path, sizeof path - 1);
    if (n <= 0) return;
    path[n] = 0;
    step(what, path);
}
static void step_at(const char *what, int dir, const char *name) {
    char link[64], path[8192];
    if (!state || atomic_load(&state->left) <= 0) return;
    snprintf(link, sizeof link, "/proc/self/fd/%d", dir);
    ssize_t n = *name == '/' || dir == AT_FDCWD ? 0 : readlink(link, path, 4096);
    snprintf(path + (n > 0 ? n : 0), 4096, "%s%s", n > 0 ? "/" : "", name);
    step(what, path);
}
#define REAL(name) ((__typeof__(&name))dlsym(RTLD_NEXT, #name))
int fsync(int fd) { step_fd("fsync", fd); return REAL(fsync)(fd); }
int fdatasync(int fd) { step_fd("fdatasync", fd); return REAL(fdatasync)(fd); }
ssize_t write(int fd, const void *p, size_t n) { step_fd("write", fd); return REAL(write)(fd, p, n); }
ssize_t pwrite(int fd, const void *p, size_t n, off_t at) { step_fd("write", fd); return REAL(pwrite)(fd, p, n, at); }
ssize_t pwrite64(int fd, const void *p, size_t n, off64_t at) { step_fd("write", fd); return REAL(pwrite64)(fd, p, n, at); }
int link(const char *a, const char *b) { step("link", b); return REAL(link)(a, b); }
int mkdir(const char *path, mode_t mode) { step("mkdir", path); return REAL(mkdir)(path, mode); }
int mkdirat(int d, const char *path, mode_t mode) { step_at("mkdir", d, path); return REAL(mkdirat)(d, path, mode); }
int rename(const char *a, const char *b) { step("rename", b); return REAL(rename)(a, b); }
int renameat(int d, const char *a, int e, const char *b) { step_at("rename", e, b); return REAL(renameat)(d, a, e, b); }
int renameat2(int d, const char *a, int e, const char *b, unsigned f) { step_at("rename", e, b); return REAL(renameat2)(d, a, e, b, f); }
int unlink(const char *path) { step("unlink", path); return REAL(unlink)(path); }
int remove(const char *path) { step("unlink", path); return REAL(remove)(path); }
int unlinkat(int d, const char *path, int f) { step_at("unlink", d, path); return REAL(unlinkat)(d, path, f); }
"""

KILLS_AT_MOST = 200
OLD = 1  # A time long ago, in milliseconds.


def build_shim(top):
    compiler = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
    if not compiler:
        sys.exit("These tests need a C compiler.")
    (top / "shim.c").write_text(SHIM)
    subprocess.run([compiler, "-O1", "-shared", "-fPIC", "-o", top / "shim.so", top / "shim.c", "-ldl"], check=True)
    return top / "shim.so"


class Killed:
    def __init__(self, top, shim):
        top.mkdir()
        self.shim, self.state = shim, top / "state"
        self.state.write_bytes(bytes(4096))
        with self.state.open("r+b") as f:
            self.shared = mmap.mmap(f.fileno(), 4096)
        self.w = World(top, people=("ada", "bob", "carol"), ssh=False)
        self.start()
        self.ids = {who: self.w.create("tool", who=who)["id"] for who in ("bob", "carol")}
        self.kept = b"kept" * 5000
        self.w.upload("bob/tool", self.kept)
        self.steps = collections.Counter()
        self.done = {("bob", self.kept)}

    def start(self):
        self.arm(0)
        if self.w.server:
            # What was going on when a server ended begins again after a minute. Here it is asked for.
            self.w.change("DELETE FROM careful_steps")
            self.w.change("DELETE FROM tasks WHERE kind = 'large-files'")
        self.w.start(LD_PRELOAD=str(self.shim), SHIM_STATE=str(self.state))

    def arm(self, n):
        # An earlier sample may have stopped between the WAL write and its sync.
        self.shared[0:4] = bytes(4)
        self.shared[4:208] = bytes(204)
        # Only the test knows which process it started and will wait for. Publish that PID before arming.
        if n:
            struct.pack_into("i", self.shared, 208, self.w.server.process.pid)
        self.shared[0:4] = struct.pack("i", n)

    def died(self):
        """The step before which the server died, or None."""
        name = self.shared[4:204].rstrip(b"\0").decode()
        if name:
            self.w.server.process.wait(timeout=20)
            what, _, path = name.partition(" ")
            self.steps[f"{what} {'the database' if '-wal' in path else 'the new file' if '/tmp/' in path else 'the directory for new files' if path.endswith('/tmp') else 'the file or its directory'}"] += 1
        return name or None

    def upload(self, who, data):
        """Whether the server said that it has it."""
        try:
            status = self.w.put(f"{who}/tool", data, who)[0]
        except (OSError, http.client.HTTPException):
            return False
        if status == 200:
            self.done.add((who, data))
        return status == 200

    def check(self):
        w = self.w
        for who, data in self.done:
            assert w.get(f"{who}/tool", data, who)[:2] == (200, data), f"an upload of {who} is lost"
        for sha256, size in w.query("SELECT sha256, size FROM large_files"):
            data = w.large(sha256).read_bytes()
            assert (sha(data), len(data)) == (sha256, size), "a row without its file"
        assert not list((w.data / "large-files" / "tmp").iterdir()), "something half is left"
        assert w.query("PRAGMA integrity_check") == [("ok",)] and w.query("PRAGMA foreign_key_check") == []

    def close(self):
        self.w.close()
        self.shared.close()

    def every_step(self, prepare, act, check):
        """Runs `act` again and again, and kills the server one step later each time, until it gets to the end."""
        for n in range(1, KILLS_AT_MOST):
            given = prepare(n)
            self.arm(n)
            ended = act(given)
            self.arm(0) if not (name := self.died()) else None
            if name:
                assert self.w.server.process.returncode == -9, self.w.server.process.returncode
                self.start()
            self.check()
            check(given, ended, name)
            self.check()
            if not name:
                return n - 1
        raise AssertionError("it never got to the end")


def new_files(k):
    """A file that nobody has."""
    def again(data, ended, name):
        assert ended or name, "the server refused it without a reason"
        assert k.upload("bob", data)
    return k.every_step(lambda n: os.urandom(40_000), lambda data: k.upload("bob", data), again)


def files_of_others(k):
    """A file that is there already, for somebody else. It is put in the place of itself."""
    def prepare(n):
        data = os.urandom(40_000)
        assert k.upload("bob", data)
        return data

    def again(data, ended, name):
        assert ended or name
        assert ended or sha(data) not in k.w.has(k.ids["carol"]) or k.w.get("carol/tool", data, "carol")[1] == data
        assert k.upload("carol", data)
    return k.every_step(prepare, lambda data: k.upload("carol", data), again)


def attachments(k):
    """A file at an issue. Its store is the same, but its row is another one, and nobody says its hash before."""
    w = k.w
    w.ask("bob", "POST", "repos/bob/tool/issues", {"title": "One"}, 201)
    confirmed = {}

    def attach(data):
        try:
            status, text, _ = w.call("POST", "api/v1/repos/bob/tool/issues/1/assets?name=a", data, "bob", headers={"Content-Type": "application/octet-stream"})
        except (OSError, http.client.HTTPException):
            return False
        if status == 201:
            confirmed[json.loads(text)["uuid"]] = data
        return status == 201

    def again(data, ended, name):
        assert ended or name, "the server refused it without a reason"
        for uuid, sha256 in w.query("SELECT uuid, sha256 FROM attachments"):
            assert sha(w.call("GET", f"attachments/{uuid}", None, "bob")[1]) == sha256, "an attachment without its file"
        for uuid, whole in confirmed.items():
            assert w.call("GET", f"attachments/{uuid}", None, "bob")[1] == whole, "an attachment is lost"
        assert w.query("SELECT count(*) FROM attachments a WHERE NOT EXISTS (SELECT 1 FROM attachment_uses u WHERE u.attachment_id = a.id)") == [(0,)]
        # Not more than one answer that got lost on its way.
        assert w.query("SELECT count(*) FROM attachments")[0][0] <= len(confirmed) + 1
        # It counts for its person, also what they did not hear of, and there is a limit to how many one text has.
        w.server.stop()
        w.change("DELETE FROM attachments")
        confirmed.clear()
        k.start()
        assert attach(data)
    return k.every_step(lambda n: os.urandom(40_000), attach, again)


def attachments_that_go(k):
    """The clean-up of attachments: one that a text uses, one whose time is over, and one that somebody deleted a month ago."""
    w = k.w
    w.ask("bob", "POST", "repos/bob/tool/issues", {"title": "One"}, 201)

    def prepare(n):
        headers = {"Content-Type": "application/octet-stream"}
        w.server.stop()
        w.change("DELETE FROM attachments")
        k.start()
        uuids = []
        for path in ("api/v1/repos/bob/tool/issues/1/assets", "api/blood-source/v1/repos/bob/tool/attachments", "api/v1/repos/bob/tool/issues/1/assets"):
            status, text, _ = w.call("POST", f"{path}?name=a", os.urandom(100), "bob", headers=headers)
            assert status == 201, text
            uuids.append(json.loads(text)["uuid"])
        w.server.stop()
        w.change("UPDATE attachments SET unused_since = 1 WHERE uuid <> ?", uuids[2])
        w.change("UPDATE attachments SET deleted_at = 1, purge_after = 1 WHERE uuid = ?", uuids[2])
        w.change("DELETE FROM tasks WHERE kind = 'attachments'")
        k.start()
        return uuids

    def again(uuids, ended, name):
        w.run_task("attachments")
        assert w.query("SELECT uuid, unused_since FROM attachments") == [(uuids[0], None)], "the wrong ones went"
        assert w.call("GET", f"attachments/{uuids[0]}", None, "bob")[0] == 200
    return k.every_step(prepare, lambda uuids: clean_up(k, uuids, "attachments"), again)


def same_work(k):
    """How long an upload takes tells nobody whether files with a similar hash are here: but for making a directory that is
    missing, the server does the same."""
    def steps(data):
        much = 1_000_000
        k.arm(much)
        assert k.upload("bob", data)
        left = struct.unpack("i", k.shared[0:4])[0]
        k.arm(0)
        return much - left

    shelf = lambda data: k.w.large(data).parent  # noqa: E731
    fresh, known = [], []
    # Five pairs of different uploads from a run of this test. Each pair shares a shelf,
    # and every first upload creates both directories. No pair can reuse an earlier file.
    for sample, second in [
        ("8e6933ecd1fd3b0379a2bd819a21f61ea3578a6f47d4ecd2561dd2b1aaa9c2b78cb9aab1151b32b0", b"36486"),
        ("f9a678aa1e0b713e1e713d730122ca880b8363b41c9f365d39f8947d49ef2e6d77f8461b2226f83d", b"49273"),
        ("c0c969956301b3bfb0ed2f18eb16b3a4466002e587206b07f7e1e805fff2dc5ccc26f8dd413865bc", b"21471"),
        ("afd9a0706c36746ab7b5140d885338764062d0c20d811e4354ed19fe101f600c466ec4651664aa47", b"28126"),
        ("279c791db7fa92d1b8078aae674479b70e3597152a1d37166e96c145b3f5b89cb654340fb8b6fa98", b"84491"),
    ]:
        first = bytes.fromhex(sample)
        assert shelf(first) == shelf(second) and not shelf(first).parent.exists()
        fresh.append(steps(first) - 2)
        above = [shelf(first).parent, shelf(first).parent.parent]
        for path in above:
            os.utime(path, (1, 1))
        before = [path.stat().st_mtime_ns for path in above]
        known.append(steps(second))
        # Syncing a directory in which nothing has changed takes no time, so something has to change.
        assert all(path.stat().st_mtime_ns != old for path, old in zip(above, before)), "a sync with nothing to do"
    # The time at which a token was last used is written once in a while.
    assert min(fresh) == min(known), (fresh, known)
    return 0


def unused(k):
    """Two files whose time is over: one that is still in a repository, and one that only the store has."""
    first, second = os.urandom(20_000), os.urandom(20_000)
    for data in (first, second):
        assert k.w.put("bob/tool", data, "bob")[0] == 200
    k.w.server.stop()
    k.w.change("UPDATE lfs_files SET unused_since = ? WHERE sha256 = ?", OLD, sha(first))
    k.w.change("DELETE FROM lfs_files WHERE sha256 = ?", sha(second))
    k.w.change("UPDATE large_files SET unused_since = ? WHERE sha256 = ?", OLD, sha(second))
    # So that the repository is looked at, whatever happened in it.
    k.w.change("UPDATE lfs_looks SET ended_at = NULL")
    k.start()
    return first, second


def clean_up(k, given, kind="large-files"):
    runs = lambda: k.w.query("SELECT runs FROM schedules WHERE kind = ?", kind)  # noqa: E731
    before = runs()
    with contextlib.suppress(OSError, http.client.HTTPException):
        k.w.start_task(kind)
    until(lambda: k.w.server.process.poll() is not None or runs() != before)


def deleting(k):
    """The clean-up. What is in use stays, and what is not goes, with the next one at the latest."""
    # A pointer to the file that is in use, so that every look finds it.
    from lfs.world import pointer
    k.w.contents("bob/tool", "kept.bin", pointer(k.kept))

    def again(given, ended, name):
        first, second = given
        k.w.run_task()
        assert not k.w.large(second).exists() and k.w.query("SELECT 1 FROM large_file_removals") == []
        assert k.w.large(first).exists(), "a file went without its second month"
        left = k.w.query("SELECT unused_since, seen_in, (SELECT begun_at || ' ' || ended_at || ' ' || event_id FROM lfs_looks) FROM lfs_files WHERE sha256 = ?", sha(first))
        assert left == [], left
    return k.every_step(lambda n: unused(k), lambda given: clean_up(k, given), again)


def asked_for(k):
    """Somebody wants the unused files to go at once. Only a pointer in a long text names the second one, so its mark is wrong."""
    from lfs.world import pointer
    named = b"named" * 4000
    k.w.upload("bob/tool", named)
    k.w.contents("bob/tool", "kept.bin", pointer(k.kept))
    k.w.contents("bob/tool", "long.txt", b"words\n" * 2000 + pointer(named))

    def prepare(n):
        gone = os.urandom(20_000)
        assert k.w.put("bob/tool", gone, "bob")[0] == 200
        k.w.server.stop()
        k.w.change("UPDATE lfs_files SET unused_since = ? WHERE sha256 IN (?, ?)", OLD, sha(gone), sha(named))
        k.w.change("DELETE FROM tasks WHERE kind = 'unused-files'")
        k.w.change("DELETE FROM lfs_removals")
        k.start()
        return gone

    def ask():
        with contextlib.suppress(OSError, http.client.HTTPException):
            return k.w.call("DELETE", "api/blood-source/v1/repos/bob/tool/large-files/unused", None, "bob")[0] == 202
        return False

    def is_over():
        return k.w.server.process.poll() is not None or not k.w.query("SELECT 1 FROM tasks WHERE kind = 'unused-files' AND state IN ('waiting', 'running')")

    def act(gone):
        said = ask()
        until(is_over, 60)
        return said

    def again(gone, ended, name):
        assert ended or name, "the server refused it without a reason"
        # In one question: a server that started again may be doing it right now.
        [(there, told, waits)] = k.w.query("""SELECT EXISTS (SELECT 1 FROM lfs_files WHERE repository_id = ? AND sha256 = ?),
            (SELECT files || ' ' || bytes FROM lfs_removals WHERE ended_at IS NOT NULL),
            EXISTS (SELECT 1 FROM tasks WHERE kind = 'unused-files' AND state IN ('waiting', 'running'))""", k.ids["bob"], sha(gone))
        assert told == (None if there else f"1 {len(gone)}"), (there, told)
        # What was asked for and answered is not forgotten.
        assert not ended or not there or waits
        if there:
            # What was cut short goes on after a minute. Here somebody asks again.
            k.w.server.stop()
            k.w.change("DELETE FROM tasks WHERE kind = 'unused-files'")
            k.start()
            assert act(gone)
        assert sha(gone) not in k.w.has(k.ids["bob"]) and k.w.large(gone).exists(), "a file went without its month in the store"
        assert k.w.get("bob/tool", named, "bob")[1] == named, "a file went that something names"
    return k.every_step(prepare, act, again)


def deleting_and_uploading(k):
    """Somebody uploads a file again while it is deleted, and the server dies in between."""
    def act(given):
        first, second = given
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            up = pool.submit(k.upload, "carol", second)
            clean_up(k, given)
            return up.result()

    def again(given, ended, name):
        first, second = given
        if ended:
            # Also after the next one, which finishes what the kill cut short.
            k.w.run_task()
            assert k.w.get("carol/tool", second, "carol")[1] == second
        else:
            assert k.upload("carol", second)
    return k.every_step(lambda n: unused(k), act, again)


def at_any_moment(k):
    """Four uploads at a time, of the same files too, with a kill at some moment."""
    kills = 0
    for n in range(12):
        stop = threading.Event()
        shared = [os.urandom(30_000) for _ in range(40)]

        def work(who, own):
            for data in shared if own else reversed(shared):
                if stop.is_set() or not k.upload(who, data):
                    return

        k.arm(20 + 37 * n)
        people = [threading.Thread(target=work, args=(who, own)) for who in ("bob", "carol") for own in (True, False)]
        for p in people:
            p.start()
        for p in people:
            p.join()
        name = k.died()
        if name:
            kills += 1
            k.start()
        k.arm(0)
        k.check()
    assert kills > 8, kills
    return kills


def main():
    if len(sys.argv) > 1:
        accounts.BINARY = Path(sys.argv[1]).resolve()
    if not accounts.BINARY.is_file():
        sys.exit(__doc__)
    top = Path(tempfile.mkdtemp(prefix="bs-kills-")).resolve()
    shim = build_shim(top)
    jobs = [j for j in (new_files, files_of_others, same_work, attachments, attachments_that_go, deleting, asked_for, deleting_and_uploading, at_any_moment) if not sys.argv[2:] or j.__name__ in sys.argv[2:]]

    def run(job):
        k = Killed(top / job.__name__, shim)
        began = time.monotonic()
        try:
            kills = job(k)
            return job, kills, len(k.done), k.steps, time.monotonic() - began
        except BaseException:
            # Another job may fail too. pool.map only raises the first exception.
            traceback.print_exc()
            print(f"{job.__name__}: the last step was {k.died()}", k.w.server.problems()[-5:], flush=True)
            raise
        finally:
            k.close()

    steps = collections.Counter()
    try:
        with concurrent.futures.ThreadPoolExecutor(len(jobs)) as pool:
            for job, kills, confirmed, seen, seconds in pool.map(run, jobs):
                print(f"ok      {job.__name__}: {kills} kills, and all {confirmed} uploads that were confirmed are there ({seconds:.1f} s)", flush=True)
                steps += seen
                assert job is same_work or kills >= (2 if job is attachments_that_go else 6), "that is too few steps"
    finally:
        shutil.rmtree(top, ignore_errors=True)
    for step, count in sorted(steps.items()):
        print(f"        {count:5} before: {step}")


if __name__ == "__main__":
    main()
