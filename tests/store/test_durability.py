"""Settings of every connection, and whether a commit is synced before it is acknowledged.

A small library put in front of libc writes down each fsync and each line of output, and can make
one fsync fail. Afterwards it lets them succeed again, as Linux does after losing the data.
"""

import os
import shutil
import subprocess
import time

import harness as h

SHIM = r"""
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static void note(const char *what, const char *path) {
    char line[600];
    int n = snprintf(line, sizeof line, "%s %s\n", what, path);
    int fd = open(getenv("SHIM_LOG"), O_WRONLY | O_CREAT | O_APPEND | O_CLOEXEC, 0600);
    ssize_t (*real)(int, const void *, size_t) = dlsym(RTLD_NEXT, "write");
    if (fd >= 0) { if (real(fd, line, n) < 0) abort(); close(fd); }
}
static int synced(const char *name, int fd) {
    char link[64], path[512] = "";
    snprintf(link, sizeof link, "/proc/self/fd/%d", fd);
    ssize_t n = readlink(link, path, sizeof path - 1);
    path[n < 0 ? 0 : n] = 0;
    const char *fail = getenv("SHIM_FAIL"), *end = getenv("SHIM_FAIL_END");
    size_t len = strlen(path), tail = end ? strlen(end) : 0;
    if (fail && end && len >= tail && strcmp(path + len - tail, end) == 0 && unlink(fail) == 0) {
        note("failed", path);
        errno = EIO;
        return -1;
    }
    int (*real)(int) = dlsym(RTLD_NEXT, name);
    int rc = real(fd);
    note("synced", path);
    return rc;
}
int fsync(int fd) { return synced("fsync", fd); }
int fdatasync(int fd) { return synced("fdatasync", fd); }
ssize_t write(int fd, const void *data, size_t n) {
    ssize_t (*real)(int, const void *, size_t) = dlsym(RTLD_NEXT, "write");
    if (fd == 1) note("said", "a line");
    return real(fd, data, n);
}
"""


def build_shim(top):
    compiler = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
    if not compiler:
        raise h.Skipped("no C compiler to build the library that watches fsync")
    with open(top + "/shim.c", "w") as f:
        f.write(SHIM)
    subprocess.run([compiler, "-O1", "-shared", "-fPIC", "-o", top + "/shim.so", top + "/shim.c", "-ldl"], check=True)
    return {"LD_PRELOAD": top + "/shim.so", "SHIM_LOG": top + "/log"}


def every_connection_has_the_settings():
    with h.scratch() as top:
        status, lines = h.run("settings", top + "/data")
        found = [line for line in lines if line.startswith("connection")]
        assert status == 0 and len(found) == 4, lines
        common = "wal: true, synchronous: 2, foreign_keys: true, trusted_schema: false, cell_size_check: true"
        for i, line in enumerate(found):
            assert common in line, line
            assert ("writer: true" in line) == (i == 0) and ("query_only: true" in line) == (i > 0), line


def a_commit_is_synced_before_it_is_acknowledged():
    with h.scratch() as top:
        env = build_shim(top)
        status, lines = h.run("write", top + "/data", "a", 1, 60, env=env)
        assert status == 0, lines
        with open(top + "/log") as f:
            log = f.read().splitlines()
        said = [i for i, line in enumerate(log) if line == "said a line"]
        # The first line is "open", the last one "closed".
        assert len(said) == 62, len(said)
        for before, after in zip(said[:-2], said[1:-1]):
            between = log[before:after]
            assert any(line.startswith("synced") and line.endswith("-wal") for line in between), between
        return "60 commits, each with a sync of the log before its answer"


def the_same_with_strace():
    if not shutil.which("strace"):
        raise h.Skipped("strace is not installed")
    with h.scratch() as top:
        out = top + "/trace"
        command = ["strace", "-f", "-y", "-e", "trace=fsync,fdatasync", "-o", out, h.binary(), "write", top + "/data", "a", "1", "60"]
        subprocess.run(command, check=True, stdout=subprocess.DEVNULL)
        with open(out) as f:
            count = sum("-wal>" in line and "= 0" in line for line in f)
        assert count >= 60, count


def after_a_failed_sync(end):
    """One fsync fails and later ones succeed. The writer has to stop all the same."""
    with h.scratch() as top:
        env = build_shim(top)
        fail = top + "/fail"
        data = top + "/data"
        w = h.Writer("write", data, "a", 3, env={**env, "SHIM_FAIL": fail, "SHIM_FAIL_END": end})
        w.wait_for(lambda lines: len(lines) > 30)
        open(fail, "w").close()
        w.wait_for(lambda lines: any("stopped=true" in line for line in lines), 40)
        at = next(i for i, line in enumerate(w.lines) if "stopped=true" in line)
        time.sleep(0.3)
        w.kill()
        # A commit that had returned before may still get its line printed after.
        late = [line for line in w.lines[at + 3:] if line[:2] in ("S ", "B ", "T ")]
        assert not late, f"it went on writing: {late[:3]}"
        acked = h.acknowledged(w.lines)
        h.check_ledger(data, acked)
        status, lines = h.run("write", data, "b", 1, 9)
        assert status == 0 and not any(line.startswith("E ") for line in lines), lines
        h.merge(acked, h.acknowledged(lines))
        h.check_ledger(data, acked)


def a_failed_sync_of_the_log_stops_writing():
    return after_a_failed_sync("-wal")


def a_failed_sync_of_the_database_stops_writing():
    return after_a_failed_sync("/blood-source.db")


if __name__ == "__main__":
    h.main([
        every_connection_has_the_settings,
        a_commit_is_synced_before_it_is_acknowledged,
        the_same_with_strace,
        a_failed_sync_of_the_log_stops_writing,
        a_failed_sync_of_the_database_stops_writing,
    ])
