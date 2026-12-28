"""doctor on healthy, broken and running data directories."""

import os
import shutil

import harness as h
import ops


def findings(data, *more, code=0):
    """What doctor found, as {check: [(level, text)]}."""
    seen = ops.answer("doctor", "--data", data, *more, code=code)
    assert seen["ok"] == (code == 0), seen
    out = {}
    for f in seen["findings"]:
        assert f["what"] and f["level"] in ("ok", "note", "problem"), f
        out.setdefault(f["check"], []).append((f["level"], f["what"] + " " + f["next"]))
    return out


def problem(found, check, text):
    assert any(level == "problem" and text in what for level, what in found[check]), found


def healthy():
    with h.scratch() as top:
        data = top + "/data"
        ops.filled(data)
        before = ops.state(data)
        found = findings(data)
        assert {level for all in found.values() for level, _ in all} == {"ok"}, found
        assert {"configuration", "data directory", "disk", "server", "database", "installation", "snapshots"} <= set(found)
        assert "No problems found." in ops.run("doctor", "--data", data)
        assert ops.state(data) == before, "doctor changed something"
        assert "is Git 2." in found["git"][0][1] and "OpenSSL " in found["openssl"][0][1], found
        # With backups, finished and not.
        os.mkdir(top + "/b")
        problem(findings(data, "--backups", top + "/b", code=3), "backups", "There is no backup")
        path = ops.answer("backup", top + "/b", "--data", data)["path"]
        os.mkdir(top + "/b/blood-source-1.partial")
        found = findings(data, "--backups", top + "/b")["backups"]
        assert os.path.basename(path) in found[0][1] and found[1][0] == "note" and "1.partial" in found[1][1], found


def broken():
    with h.scratch() as top:
        data = top + "/data"
        problem(findings(data, code=3), "data directory", "does not exist")
        assert not os.path.exists(data)
        os.mkdir(data, 0o700)
        problem(findings(data, code=3), "database", "There is no database")
        ops.filled(data, 300)
        os.chmod(data, 0o777)
        problem(findings(data, code=3), "data directory", "chmod 700")
        os.chmod(data, 0o720)
        problem(findings(data, code=3), "data directory", "can change")
        os.chmod(data, 0o755)
        assert findings(data)["data directory"][0][0] == "note"
        os.chmod(data, 0o700)
        for name in ("tmp", "snapshots"):
            os.chmod(f"{data}/{name}", 0o770)
            problem(findings(data, code=3), "data directory", f"{data}/{name} (mode 0770)")
            os.chmod(f"{data}/{name}", 0o700)

        for name in ("new.db", "mine"):
            with open(f"{data}/tmp/{name}", "w"):
                pass
        ours, others = findings(data)["leftovers"]
        assert ours[0] == others[0] == "note" and "new.db" in ours[1] and '"mine"' in others[1], (ours, others)
        with open(data + "/restore-unfinished", "w"):
            pass
        problem(findings(data, code=3), "restore", "did not finish")
        os.remove(data + "/restore-unfinished")

        snapshot = data + "/snapshots/20260101T000000000Z-v1.db"
        with open(snapshot, "wb") as f:
            f.write(b"nonsense" * 1000)
        problem(findings(data, code=3), "snapshots", "damaged")
        os.remove(snapshot)

        # A database that is newer than this program.
        other = top + "/newer"
        assert h.run("open", other, "base")[0] == 0
        problem(findings(other, code=3), "database", "newer than this program")

        with open(h.database(data), "r+b") as f:
            f.seek(4096 * 5)
            f.write(b"\xa5" * 4096 * 20)
        problem(findings(data, code=3), "database", "damaged")
        with open(h.database(data), "wb") as f:
            f.write(b"This is no database." * 500)
        problem(findings(data, code=3), "database", "")
        with open(h.database(data), "wb"):
            pass
        problem(findings(data, code=3), "database", "missing or empty")
        if os.geteuid() != 0:
            os.chmod(data, 0)
            problem(findings(data, code=3), "data directory", "Permission denied")
            os.chmod(data, 0o700)


def the_installation():
    with h.scratch() as top:
        data, other = top + "/data", top + "/other"
        ops.filled(data, 1)
        ops.filled(other, 1)
        inside, written = h.instance(data)
        assert inside == written and findings(data)["installation"][0][0] == "ok"
        shutil.copyfile(h.database(other), h.database(data))
        problem(findings(data, code=3), "installation", f'names "{inside}"')
        os.remove(data + "/installation")
        assert findings(data)["installation"][0][0] == "note"
        with open(data + "/installation", "w") as f:
            f.write("something else")
        problem(findings(data, code=3), "installation", "damaged")
        # Only the file is left.
        os.remove(h.database(data))
        problem(findings(data, code=3), "database", "is still there")


NAMELESS = r"""
#define _GNU_SOURCE
#include <fcntl.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
static int look(const char *path, struct stat *st) {
    static int seen;
    int rc = fstatat(AT_FDCWD, path, st, AT_SYMLINK_NOFOLLOW);
    size_t n = strlen(path);
    if (rc == 0 && n > 4 && strcmp(path + n - 4, "-shm") == 0 && seen < atoi(getenv("SHIM_TIMES"))) {
        seen++;
        st->st_nlink = 0;
        int fd = open(getenv("SHIM_LOG"), O_WRONLY | O_CREAT | O_APPEND, 0600);
        if (write(fd, "x", 1) != 1) abort();
        close(fd);
    }
    return rc;
}
int lstat(const char *path, struct stat *st) { return look(path, st); }
int __lxstat(int v, const char *path, struct stat *st) { (void)v; return look(path, st); }
int __lxstat64(int v, const char *path, struct stat *st) { (void)v; return look(path, st); }
"""


if __name__ == "__main__":
    h.main([healthy, broken, the_installation])
