"""Backups beside a server that writes, and places that a backup must not go to."""

import fcntl
import hashlib
import json
import os
import shutil
import stat
import subprocess

import harness as h
import ops
from test_durability import build_shim


def only_the_owner_can_read_it():
    with h.scratch() as top:
        ops.filled(top + "/data", 3)
        os.mkdir(top + "/b", 0o755)
        before = os.umask(0)
        try:
            path = ops.answer("backup", top + "/b", "--data", top + "/data")["path"]
            ops.run("restore", path, "--data", top + "/new")
        finally:
            os.umask(before)
        for start in (path, top + "/new"):
            for where, dirs, files in os.walk(start):
                assert stat.S_IMODE(os.stat(where).st_mode) == 0o700, where
                for name in files:
                    if name != "lock":  # holds a process id and a time
                        assert stat.S_IMODE(os.stat(f"{where}/{name}").st_mode) == 0o600, name


def places_that_are_refused():
    with h.scratch() as top:
        data = top + "/data"
        assert "There is no database" in ops.run("backup", top, "--data", data, code=1)
        assert not os.path.exists(data)
        ops.filled(data, 3)
        before = ops.state(data)
        os.symlink(data + "/snapshots", top + "/link")
        for place in (data, data + "/tmp", data + "/../data/snapshots", top + "/link"):
            assert "inside the data directory" in ops.run("backup", place, "--data", data, code=1)
        assert "does not exist" in ops.run("backup", "verfy", "--data", data, code=1)
        assert "backup verify" in ops.run("backup", "verfy", "--data", data, code=1)
        with open(top + "/file", "w"):
            pass
        assert "not a directory" in ops.run("backup", top + "/file", "--data", data, code=1)
        assert ops.state(data) == before, "a refused backup changed the data directory"
        if os.geteuid() != 0:
            os.mkdir(top + "/closed", 0o500)
            assert "Permission denied" in ops.run("backup", top + "/closed", "--data", data, code=1)
            os.mkdir(top + "/b")
            os.chmod(h.database(data), 0)
            assert "No backup was made" in ops.run("backup", top + "/b", "--data", data, code=1)
            assert os.listdir(top + "/b") == []


def a_damaged_database_makes_no_backup():
    with h.scratch() as top:
        data = top + "/data"
        ops.filled(data, 300)
        os.mkdir(top + "/b")
        with open(h.database(data), "r+b") as f:
            damage = b"\xa5" * 4096 * 20
            f.seek(4096 * 5)
            assert f.read(len(damage)) != damage
            f.seek(4096 * 5)
            written = f.write(damage)
            assert written == len(damage)
        assert "damaged" in ops.run("backup", top + "/b", "--data", data, code=1)
        assert os.listdir(top + "/b") == []


def a_name_that_is_not_synced_is_a_failure():
    """The backup is complete, but a power cut could lose it. Scripts have to hear of that too."""
    with h.scratch() as top:
        data, there = top + "/data", top + "/b"
        ops.filled(data, 1)
        os.mkdir(there)
        env = {"PATH": os.environ["PATH"], **build_shim(top), "SHIM_FAIL": top + "/fail", "SHIM_FAIL_END": there}
        with open(top + "/fail", "w"):
            pass
        done = subprocess.run(ops.command("backup", there, "--data", data), capture_output=True, text=True, env=env, timeout=60)
        assert not os.path.exists(top + "/fail"), "no sync of the directory was tried"
        made = ops.finished(there)
        assert done.returncode == 1 and not done.stdout and len(made) == 1, done
        assert f"The backup {made[0]} is complete, but" in done.stderr and "make another backup" in done.stderr, done
        assert "No backup was made" not in done.stderr and ops.answer("backup", "verify", made[0])["ok"], done


# Leave a successful lock alone. On real contention, make the first refusal final
# so the test does not have to wait through the command's 20 seconds of retries.
LOCK = r"""
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
int flock(int fd, int how) {
    int (*lock)(int, int) = dlsym(RTLD_NEXT, "flock");
    int rc = lock(fd, how);
    if (rc < 0 && errno == EWOULDBLOCK) errno = ENOLCK;
    return rc;
}
"""


def keep_needs_the_lock():
    with h.scratch() as top:
        data, there = top + "/data", top + "/b"
        ops.filled(data, 1)
        os.mkdir(there)
        earlier = ops.answer("backup", there, "--data", data)["path"]
        lock = f"{there}/{ops.LOCK}"
        args = ("backup", there, "--data", data, "--keep", "1")
        with open(lock, "r+") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            env = {"PATH": os.environ["PATH"], **build_shim(top, LOCK)}
            result = subprocess.run(ops.command(*args, "--json"), capture_output=True, env=env, check=True, timeout=60)
            made = json.loads(result.stdout)
            assert not made["deleted"] and "Could not lock" in made["notes"][-1], made
        os.remove(lock)
        os.symlink(earlier + "/manifest.json", lock)
        before = os.lstat(lock)
        again = ops.answer(*args)
        assert not again["deleted"] and "not an ordinary file" in again["notes"][-1], again
        assert os.lstat(lock).st_ino == before.st_ino and ops.answer("backup", "verify", earlier)["ok"]
        assert ops.finished(there) == sorted([earlier, made["path"], again["path"]])


def keep_deletes_only_old_complete_backups():
    with h.scratch() as top:
        data, other, there = top + "/data", top + "/other", top + "/b\n x"
        ops.filled(data, 3)
        ops.filled(other, 3)
        os.mkdir(there)

        def old(n, source=data):
            """A good backup with a name from years ago."""
            path = f"{there}/blood-source-2020010{n}T000000000Z"
            os.rename(ops.answer("backup", there, "--data", source)["path"], path)
            return path

        good = [old(n) for n in range(1, 6)]
        # Everything here looks nearly right, and must stay.
        stay = [old(6, other)]
        for name in ("blood-source-20200107T000000000Z.partial", "blood-source-20200107T000000000Zx", "blood-source-20200107T00000000Z",
                     "blood-source-20200107T000000000Z\n", "blood-source-*Z", "blood-source- -rf Z", "blood-source-2020010７T00000000Z",
                     "blood-source-mine-20200107T000000000Z", "-20200107T000000000Z"):
            shutil.copytree(good[0], f"{there}/{name}")
            stay.append(f"{there}/{name}")
        extra, cut, forged = (f"{there}/blood-source-2020020{n}T000000000Z" for n in range(1, 4))
        for path in (extra, cut, forged):
            shutil.copytree(good[0], path)
        with open(extra + "/notes.txt", "w"):
            pass
        os.truncate(cut + "/database/blood-source.db", 100)
        with open(forged + "/manifest.json", "a") as f:
            f.write(" ")
        empty, link = f"{there}/blood-source-20200301T000000000Z", f"{there}/blood-source-20200302T000000000Z"
        os.mkdir(empty)
        shutil.copytree(good[0], top + "/elsewhere")
        os.symlink(top + "/elsewhere", link)
        with open(f"{there}/blood-source-20200303T000000000Z", "w"):
            pass
        newer = f"{there}/blood-source-20200304T000000000Z"
        shutil.copytree(good[0], newer)
        with open(newer + "/manifest.json") as f:
            text = json.dumps({**json.load(f), "created": "yesterday"})
        with open(newer + "/manifest.json", "w") as f:
            f.write(text)
        with open(newer + "/manifest.sha256", "w") as f:
            f.write(f"{hashlib.sha256(text.encode()).hexdigest()}  manifest.json\n")
        assert any("no valid time" in p for p in ops.answer("backup", "verify", newer, code=3)["problems"])
        before = ops.state(there)

        # Without the option, and when no new backup is made, nothing goes.
        first = ops.answer("backup", there, "--data", data)
        assert first["deleted"] == [] and before.items() <= ops.state(there).items()
        assert "keep no backup" in ops.run("backup", there, "--keep", "0", "--data", data, code=2)
        ops.run("backup", there, "--keep", "1", "--data", top + "/nothing", code=1)
        assert before.items() <= ops.state(there).items()
        assert ops.answer("backup", there, "--keep", "9", "--data", data)["deleted"] == []
        # Seven are there and one comes. The four newest of ours stay.
        made = ops.answer("backup", there, "--keep", "4", "--data", data)
        assert made["deleted"] == good[:4], made
        left = ops.state(there)
        gone = [os.path.relpath(path, there) for path in good[:4]]
        for path, was in before.items():
            assert (path in left and left[path] == was) != (path.split("/")[0] in gone), path
        made = ops.answer("backup", there, "--keep", "1", "--data", data)
        assert len(made["deleted"]) == 4 and ops.answer("backup", "verify", made["path"])["ok"], made
        for path in (*stay, extra, cut, forged, empty, link, newer):
            assert os.path.lexists(path), path
        assert sorted(os.listdir(top + "/elsewhere")) == ["database", "manifest.json", "manifest.sha256"]
        # The clock was set back: the new one is the oldest by its name, and stays.
        future = f"{there}/blood-source-29990101T000000000Z"
        os.rename(made["path"], future)
        made = ops.answer("backup", there, "--keep", "1", "--data", data)
        assert made["deleted"] == [future] and os.path.exists(made["path"]), made


if __name__ == "__main__":
    h.main([only_the_owner_can_read_it, places_that_are_refused, a_damaged_database_makes_no_backup, a_name_that_is_not_synced_is_a_failure, keep_needs_the_lock, keep_deletes_only_old_complete_backups])
