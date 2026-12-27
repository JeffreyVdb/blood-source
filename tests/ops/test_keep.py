"""Several backups into one directory at the same time, and what counts as an old backup.

Whatever happens at the same moment: as many complete backups are left as was asked for."""

import fcntl
import hashlib
import json
import os
import random
import shutil
import subprocess
import time

import harness as h
import ops


def begin(there, data, *more):
    return subprocess.Popen(ops.command("backup", there, "--data", data, "--json", *more), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def end(process):
    out, err = process.communicate(timeout=60)
    assert process.returncode == 0, err
    return json.loads(out), err


def old(there, backup, stamp):
    """A complete backup with a name from another time."""
    path = f"{there}/blood-source-{stamp}T000000000Z"
    shutil.copytree(backup, path)
    return path


def with_backup(test):
    with h.scratch() as top:
        data, there = top + "/data", top + "/b"
        ops.filled(data, 3)
        os.mkdir(there)
        os.mkdir(top + "/good")
        return test(top, data, there, ops.answer("backup", top + "/good", "--data", data)["path"])


def many_at_once_leave_enough():
    def test(top, data, there, _):
        rounds = most = deleted = 0
        stop = time.monotonic() + h.SECONDS
        while time.monotonic() < stop or rounds < 20:
            keep, before = random.randint(1, 3), len(ops.finished(there))
            # Some come without --keep, and some a little later.
            running = []
            for n in range(random.randint(2, 8)):
                running.append(begin(there, data, *(("--keep", str(keep)) if n < 2 or random.random() < 0.8 else ())))
                time.sleep(random.choice((0, 0, 0.005, 0.03)))
            made = [end(p)[0] for p in running]
            left = ops.finished(there)
            assert len(left) >= min(keep, before + len(made)), f"round {rounds}: --keep {keep} left {len(left)} of {before + len(made)}"
            assert ops.partial(there) == [], left
            gone = [path for m in made for path in m["deleted"]]
            assert len(gone) == len(set(gone)) and not set(gone) & set(left), gone
            assert all("Could not" not in note and "No old backup" not in note for m in made for note in m["notes"]), made
            assert ops.answer("backup", "verify", random.choice(left))["ok"]
            most, deleted, rounds = max(most, len(left)), deleted + len(gone), rounds + 1
        # With nobody else there, it is the exact number.
        ops.run("backup", there, "--data", data, "--keep", "2")
        assert len(ops.finished(there)) == 2
        return f"{rounds} rounds, {deleted} deleted, at most {most} left"

    return with_backup(test)


def wait_for_manifest(there):
    """Until a backup is written and needs only its name."""
    stop = time.monotonic() + 30
    while not any(os.path.exists(path + "/manifest.sha256") for path in ops.partial(there)):
        assert time.monotonic() < stop, os.listdir(there)
        time.sleep(0.005)
    time.sleep(0.2)


def a_backup_made_in_the_meantime_counts_and_stays():
    def test(top, data, there, good):
        first, second = old(there, good, "20200101"), old(there, good, "20200102")
        with open(f"{there}/{ops.LOCK}", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            one, two = begin(there, data, "--keep", "1"), None
            wait_for_manifest(there)
            assert not any("2020" not in path for path in ops.finished(there)), "published without the lock"
            # By its name it is the oldest of all, and still nobody can have meant this one.
            meantime = old(there, good, "20190101")
        made, _ = end(one)
        assert made["deleted"] == [first, second] and ops.finished(there) == [meantime, made["path"]], made
        # It also counts: with it and the new one there are two.
        with open(f"{there}/{ops.LOCK}", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            two = begin(there, data, "--keep", "2")
            wait_for_manifest(there)
            later = old(there, good, "20180101")
        again, _ = end(two)
        assert again["deleted"] == [meantime, made["path"]] and ops.finished(there) == [later, again["path"]], again

    return with_backup(test)


def without_the_lock_nothing_is_deleted():
    def test(top, data, there, good):
        first = old(there, good, "20200101")
        with open(f"{there}/{ops.LOCK}", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            began = time.monotonic()
            jobs = begin(there, data, "--keep", "1"), begin(there, data)
            (made, err), (plain, quiet) = end(jobs[0]), end(jobs[1])
        assert 15 < time.monotonic() - began < 40
        assert made["deleted"] == [] and "No old backup was deleted" in made["notes"][-1] and "No old backup was deleted" in err, made
        # Who did not ask for that does not have to hear of it.
        assert not any("deleted" in note for note in plain["notes"]) and "deleted" not in quiet, plain
        assert ops.finished(there) == sorted([first, made["path"], plain["path"]])

    return with_backup(test)


def a_lock_that_is_none_is_left_alone():
    def test(top, data, there, good):
        first, precious, lock = old(there, good, "20200101"), top + "/precious", f"{there}/{ops.LOCK}"
        with open(precious, "w") as f:
            f.write("the only copy")
        makers = (lambda: os.symlink(precious, lock), lambda: os.symlink(top + "/nowhere", lock), lambda: os.link(precious, lock),
                  lambda: os.mkfifo(lock), lambda: os.mkdir(lock))
        for n, make in enumerate(makers):
            make()
            before = os.lstat(lock)
            made, _ = end(begin(there, data, "--keep", "1"))
            assert made["deleted"] == [] and "is not an ordinary file" in made["notes"][-1], made
            assert os.path.exists(first) and len(ops.finished(there)) == n + 2
            assert os.lstat(lock).st_ino == before.st_ino and os.lstat(lock).st_mtime_ns == before.st_mtime_ns
            os.rmdir(lock) if os.path.isdir(lock) else os.remove(lock)
        assert not os.path.exists(top + "/nowhere")
        with open(precious) as f:
            assert f.read() == "the only copy"
        assert len(end(begin(there, data, "--keep", "1"))[0]["deleted"]) == len(makers) + 1

    return with_backup(test)


def a_file_system_without_locks():
    compiler = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
    if not compiler:
        raise h.Skipped("no C compiler to build the library that refuses locks")

    def test(top, data, there, good):
        first = old(there, good, "20200101")
        with open(top + "/shim.c", "w") as f:
            f.write("#include <errno.h>\nint flock(int fd, int how) { (void)fd; (void)how; errno = EOPNOTSUPP; return -1; }\n")
        subprocess.run([compiler, "-shared", "-fPIC", "-o", top + "/shim.so", top + "/shim.c"], check=True)
        done = subprocess.run(ops.command("backup", there, "--keep", "1", "--data", data), capture_output=True, text=True, env={"LD_PRELOAD": top + "/shim.so"}, timeout=15)
        assert done.returncode == 0 and "--keep needs a file system with locks" in done.stderr, done
        assert first in ops.finished(there) and len(ops.finished(there)) == 2

    return with_backup(test)


def the_lock_is_no_backup():
    def test(top, data, there, _):
        path = ops.answer("backup", there, "--data", data)["path"]
        lock = f"{there}/{ops.LOCK}"
        assert os.path.getsize(lock) == 0 and os.stat(lock).st_mode & 0o777 == 0o600
        assert ops.answer("backup", "verify", path)["ok"]
        assert ops.answer("backup", there, "--data", data)["notes"] == []
        assert "not a directory" in ops.run("backup", "verify", lock, code=1)
        text = ops.run("doctor", "--data", data, "--backups", there)
        assert ops.LOCK not in text and "No problems found." in text, text
        for backup in ops.finished(there):
            shutil.rmtree(backup)
        assert "There is no backup" in ops.run("doctor", "--data", data, "--backups", there, code=3)

    return with_backup(test)


def what_verify_rejects_is_neither_counted_nor_deleted():
    """Their hashes are right and their files are there. Still nobody could restore them with this
    program, so they do not stand in for a good backup."""
    def test(top, data, there, good):
        with open(good + "/manifest.json") as f:
            manifest = json.load(f)
        entry = {"path": "", "size": 1, "sha256": hashlib.sha256(b"x").hexdigest()}
        cases = {
            "names no database": ({"files": []}, []),
            "does not belong to any backup part": ({"files": manifest["files"] + [{**entry, "path": "elsewhere/x"}]}, ["elsewhere/x"]),
            "is not a database file": ({"files": manifest["files"] + [{**entry, "path": "database/y"}]}, ["database/y"]),
            "newer than this program": ({"schema": 99}, []),
            "no valid time": ({"created": "yesterday"}, []),
        }
        first = old(there, good, "20200101")
        strange = []
        for n, (wanted, (change, files)) in enumerate(cases.items()):
            path = old(there, good, f"2020020{n + 1}")
            strange.append(path)
            if change.get("files") == []:
                shutil.rmtree(path + "/database")
            for name in files:
                os.makedirs(os.path.dirname(f"{path}/{name}"), exist_ok=True)
                with open(f"{path}/{name}", "w") as f:
                    f.write("x")
            text = json.dumps({**manifest, **change})
            with open(path + "/manifest.json", "w") as f:
                f.write(text)
            with open(path + "/manifest.sha256", "w") as f:
                f.write(f"{hashlib.sha256(text.encode()).hexdigest()}  manifest.json\n")
            assert any(wanted in p for p in ops.answer("backup", "verify", path, code=3)["problems"]), wanted
        before = [ops.state(path) for path in strange]
        made = ops.answer("backup", there, "--keep", "2", "--data", data)
        assert made["deleted"] == [] and os.path.exists(first), made
        again = ops.answer("backup", there, "--keep", "1", "--data", data)
        assert again["deleted"] == [first, made["path"]], again
        assert [ops.state(path) for path in strange] == before

    return with_backup(test)


if __name__ == "__main__":
    h.main([many_at_once_leave_enough, without_the_lock_nothing_is_deleted, a_backup_made_in_the_meantime_counts_and_stays,
            a_lock_that_is_none_is_left_alone, a_file_system_without_locks, the_lock_is_no_backup, what_verify_rejects_is_neither_counted_nor_deleted])
