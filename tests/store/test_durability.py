"""Settings of every connection, and whether a commit is synced before it is acknowledged.

A small library put in front of libc writes down each fsync, each new directory and each line of
output. It can make one fsync fail and let later ones succeed, as Linux does after losing the data. Or
it fails each sync of a directory while it holds the database log or a file named by SHIM_FULL_IF.
"""

import os
import shutil
import subprocess

import harness as h

SHIM = r"""
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <signal.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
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
    const char *stop = getenv("SHIM_KILL");
    static unsigned seen;
    if (stop && strstr(path, stop) && __atomic_add_fetch(&seen, 1, __ATOMIC_RELAXED) == atoi(getenv("SHIM_AT")))
        raise(SIGKILL);
    const char *fail = getenv("SHIM_FAIL"), *end = getenv("SHIM_FAIL_END");
    size_t len = strlen(path), tail = end ? strlen(end) : 0;
    if (fail && end && len >= tail && strcmp(path + len - tail, end) == 0 && unlink(fail) == 0) {
        note("failed", path);
        errno = EIO;
        return -1;
    }
    const char *dir = getenv("SHIM_FAIL_DIR");
    if (dir && strcmp(path, dir) == 0) {
        const char *full = getenv("SHIM_FULL_IF");
        snprintf(path, sizeof path, "%s/%s", dir, full ? full : "blood-source.db-wal");
        if (access(path, F_OK) == 0) {
            note("failed", dir);
            errno = full ? ENOSPC : EIO;
            return -1;
        }
        snprintf(path, sizeof path, "%s", dir);
    }
    int (*real)(int) = dlsym(RTLD_NEXT, name);
    int rc = real(fd);
    note(rc == 0 ? "synced" : "failed", path);
    return rc;
}
int mkdir(const char *path, mode_t mode) {
    int (*real)(const char *, mode_t) = dlsym(RTLD_NEXT, "mkdir");
    int rc = real(path, mode);
    if (rc == 0) note("made", path);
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


def build_shim(top, source=SHIM):
    compiler = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
    if not compiler:
        raise RuntimeError("no C compiler for the test library")
    with open(top + "/shim.c", "w") as f:
        f.write(source)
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


def no_start_if_the_name_of_the_log_may_get_lost():
    """SQLite syncs the directory after it creates the log, and ignores a failure."""
    with h.scratch() as top:
        env = build_shim(top)
        data = top + "/data"
        assert h.run("open", data, "base")[0] == 0
        assert not os.path.exists(h.database(data) + "-wal")
        status, lines = h.run("write", data, "a", 1, 3, env={**env, "SHIM_FAIL_DIR": data})
        with open(top + "/log") as f:
            assert f"failed {data}" in f.read().splitlines(), "no sync of the directory was tried"
        assert status == 1 and "syncing the directory failed" in lines[0] and "os_error: 5" in lines[0], lines
        assert not any(line[:2] in ("S ", "B ", "T ") for line in lines), lines
        # Nothing is wrong with the data, so the next start works.
        assert h.run("write", data, "a", 1, 3)[0] == 0


def each_new_directory_is_synced_before_the_next():
    with h.scratch() as top:
        env = build_shim(top)
        data = top + "/one/two/three/data"
        assert h.run("open", data, "base", env=env)[0] == 0
        with open(top + "/log") as f:
            log = f.read().splitlines()
        path = top
        for name in ("one", "two", "three", "data"):
            at = log.index(f"made {path}/{name}")
            assert log[at + 1] == f"synced {path}", log[at:at + 3]
            path += "/" + name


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
        # Each writer prints its result before attempting the next write.
        # Another writer can print one earlier commit after the stop, however
        # many lines the writer that saw the failure has printed meanwhile.
        def writer(line):
            return line.split()[1].rsplit("-", 1)[0]

        first = writer(w.lines[at])
        w.wait_for(lambda lines: sum("stopped=true" in line and writer(line) == first for line in lines[at:]) >= 4, 60)
        w.kill()
        seen = set()
        for line in w.lines[at:]:
            if line[:2] not in ("S ", "B ", "T ", "E "):
                continue
            who = writer(line)
            if who in seen:
                assert line.startswith("E ") and "stopped=true" in line, f"{who} wrote after the stop: {w.lines[at:at+20]}"
            seen.add(who)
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
        no_start_if_the_name_of_the_log_may_get_lost,
        each_new_directory_is_synced_before_the_next,
        a_failed_sync_of_the_log_stops_writing,
        a_failed_sync_of_the_database_stops_writing,
    ])
