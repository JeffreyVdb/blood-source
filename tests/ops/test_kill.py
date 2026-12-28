"""Kill backup and restore at any moment. A backup with its final name is complete, and a data
directory is untouched, refused or complete."""

import concurrent.futures
import os
import random
import shutil
import subprocess
import time

import harness as h
import ops

WORKERS = 4
PATIENCE = 60  # seconds that a busy machine gets on top, for as many kills as a test asks for


def killed(words, seconds):
    """Runs blood-source and kills it after a while. Returns whether it was still running."""
    process = subprocess.Popen(ops.command(*words), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        process.wait(seconds)
        return False
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()
        return True


def duration(words, before=lambda: None):
    """How long the command takes when nobody kills it, in this moment's load."""
    before()
    begin = time.monotonic()
    ops.run(*words)
    return time.monotonic() - begin


def side_by_side(work):
    """Runs `work(who, random numbers, end)` in a few threads and adds up what they return."""
    end = time.monotonic() + h.SECONDS
    with concurrent.futures.ThreadPoolExecutor(WORKERS) as pool:
        jobs = [pool.submit(work, who, random.Random(f"{h.SEED}-{who}"), end) for who in range(WORKERS)]
        return [sum(numbers) for numbers in zip(*(job.result() for job in jobs))]


def a_backup_with_its_name_is_complete():
    with h.scratch() as top:
        data = top + "/data"
        acked = ops.filled(data, 300)
        w = ops.server(data, "b", 1)

        def work(who, rng, end):
            there = f"{top}/backups{who}"
            os.mkdir(there)
            words = ("backup", there, "--data", data)
            usual = duration(words)
            kills = 0
            while time.monotonic() < end or (kills < 3 and time.monotonic() < end + PATIENCE):
                kills += killed(words, rng.random() * usual * 1.2)
            for path in ops.finished(there):
                assert ops.answer("backup", "verify", path)["ok"]
            left = ops.partial(there)
            if left:
                notes = ops.answer("backup", there, "--data", data)["notes"]
                assert len(notes) == 1 and all(p in notes[0] for p in left), notes
                assert ops.partial(there) == left, "somebody deleted an unfinished backup"
                assert "never finished" in ops.run("backup", "verify", left[0], code=3)
                assert "never finished" in ops.run("restore", left[0], "--data", f"{top}/no{who}", code=1)
            return kills, len(ops.finished(there)), len(left)

        kills, whole, left = side_by_side(work)
        w.kill()
        h.merge(acked, h.acknowledged(w.lines))
        h.check_ledger(data, acked)
        assert kills > 10, f"only {kills} kills, that proves little"
        return f"{kills} kills, {left} unfinished and {whole} finished backups"


def check_restored(data, backup, original):
    """Whatever state a killed restore left: says which, and that it is a safe one."""
    entries = os.listdir(data) if os.path.exists(data) else []
    if entries in ([], ["lock"]):
        kind = 0
    elif "restore-unfinished" in entries:
        kind = 1
        before = ops.state(data).keys() | {"lock"}
        status, lines = h.run("start", data)
        assert status == 1 and "RestoreUnfinished" in lines[0], lines
        assert "did not finish" in ops.run("restore", backup, "--data", data, code=1)
        assert "did not finish" in ops.run("doctor", "--data", data, code=3)
        assert "did not finish" in ops.run("backup", os.path.dirname(data), "--data", data, code=1)
        assert ops.state(data).keys() | {"lock"} == before
    else:
        kind = 2
        assert ops.dump(data) == original, "a restore that looks complete is not"
        status, lines = h.run("start", data)
        assert status == 0, lines
    shutil.rmtree(data, ignore_errors=True)
    return kind


def prepared(top, rounds=600):
    data = top + "/data"
    ops.filled(data, rounds)
    os.mkdir(top + "/b")
    backup = ops.answer("backup", top + "/b", "--data", data)["path"]
    return backup, ops.dump(data)


def a_restore_is_refused_or_complete():
    with h.scratch() as top:
        backup, original = prepared(top)
        before = ops.state(backup)

        def work(who, rng, end):
            data = f"{top}/new{who}"
            words = ("restore", backup, "--data", data)
            usual = duration(words)
            shutil.rmtree(data)
            kills = 0
            seen = [0, 0, 0]
            while time.monotonic() < end or ((kills < 3 or not seen[1]) and time.monotonic() < end + PATIENCE):
                if rng.random() < 0.5:
                    os.mkdir(data, 0o700)
                kills += killed(words, rng.random() * usual * 1.2)
                seen[check_restored(data, backup, original)] += 1
            return kills, *seen

        kills, untouched, refused, complete = side_by_side(work)
        assert ops.state(backup) == before, "a restore changed the backup"
        assert kills > 10 and refused > 0, f"{kills} kills, {refused} refused: that proves little"
        return f"{kills} kills: {untouched} untouched, {refused} refused, {complete} complete"


def a_start_and_a_restore_at_the_same_moment():
    """One of them gets the directory. The other one refuses, or finds the finished work of the first.
    Kills at any moment change nothing about that."""
    with h.scratch() as top:
        backup, original = prepared(top, 60)
        id_there = h.instance(top + "/data")[0]

        def work(who, rng, end):
            data = f"{top}/both{who}"
            commands = {"start": [h.binary(), "start", data], "restore": ops.command("restore", backup, "--data", data)}
            usual = duration(("restore", backup, "--data", data))
            shutil.rmtree(data)
            seen = [0, 0, 0, 0]
            while time.monotonic() < end or (not (seen[1] and seen[2]) and time.monotonic() < end + PATIENCE):
                if rng.random() < 0.5:
                    os.mkdir(data, 0o700)
                names = ["start", "restore"]
                rng.shuffle(names)
                running = {}
                for name in names:
                    running[name] = subprocess.Popen(commands[name], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
                    time.sleep(rng.random() ** 2 * usual)
                killed_one = rng.random() < 0.5
                if killed_one:
                    time.sleep(rng.random() * usual)
                    running[rng.choice(names)].kill()
                said = {name: p.communicate(timeout=60)[0] for name, p in running.items()}
                codes = {name: p.returncode for name, p in running.items()}
                assert all(code in (0, 1, -9) and "trap" not in said[name] for name, code in codes.items()), (codes, said)
                assert killed_one or 0 in codes.values(), f"both refused: {said}"
                finished = os.path.exists(h.database(data)) and not os.path.exists(data + "/restore-unfinished")
                status, lines = h.run("start", data)
                if os.path.exists(data + "/restore-unfinished"):
                    assert status == 1 and "RestoreUnfinished" in lines[0] and 0 not in codes.values(), (codes, said, lines)
                    seen[0] += 1
                else:
                    assert status == 0, (codes, said, lines)
                    inside, written = h.instance(data)
                    assert inside == written, (codes, said)
                    restored = inside == id_there
                    assert not restored or (finished and ops.dump(data) == original), "a restore that looks complete is not"
                    assert codes["restore"] != 0 or restored, "a restore that was reported is gone"
                    seen[1 if restored else 2] += 1
                seen[3] += killed_one
                shutil.rmtree(data)
            return seen

        unfinished, restored, fresh, kills = side_by_side(work)
        assert restored > 0 and fresh > 0, (unfinished, restored, fresh)
        return f"{kills} kills: {unfinished} unfinished, {restored} restored, {fresh} new"


SHIM = r"""
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdarg.h>
#include <stdatomic.h>
#include <stdlib.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>

/* Counts the calls that change files. Before call number SHIM_AT it kills the process, or with
 * SHIM_FAIL that call fails and does nothing. */
static atomic_long calls;
static int stop(void) {
    if (atomic_fetch_add(&calls, 1) + 1 != atol(getenv("SHIM_AT"))) return 0;
    if (!getenv("SHIM_FAIL")) kill(getpid(), SIGKILL);
    /* A call can fail without the command failing. Do not count this write. */
    static const char hit[] = "SHIM_HIT\n";
    syscall(SYS_write, STDERR_FILENO, hit, sizeof(hit) - 1);
    errno = EIO;
    return 1;
}
#define REAL(name) ((__typeof__(&name))dlsym(RTLD_NEXT, #name))
#define WRAP(type, name, args, pass) type name args { return stop() ? -1 : REAL(name) pass; }
WRAP(int, mkdir, (const char *p, mode_t m), (p, m))
WRAP(int, mkdirat, (int d, const char *p, mode_t m), (d, p, m))
WRAP(int, rename, (const char *a, const char *b), (a, b))
WRAP(int, unlink, (const char *p), (p))
WRAP(int, unlinkat, (int d, const char *p, int f), (d, p, f))
WRAP(int, fsync, (int fd), (fd))
WRAP(int, fdatasync, (int fd), (fd))
WRAP(int, ftruncate, (int fd, off_t n), (fd, n))
WRAP(int, ftruncate64, (int fd, off64_t n), (fd, n))
WRAP(ssize_t, write, (int fd, const void *b, size_t n), (fd, b, n))
WRAP(ssize_t, pwrite, (int fd, const void *b, size_t n, off_t at), (fd, b, n, at))
WRAP(ssize_t, pwrite64, (int fd, const void *b, size_t n, off64_t at), (fd, b, n, at))
#define MODE(flags) mode_t m = 0; if (flags & O_CREAT) { va_list l; va_start(l, flags); m = va_arg(l, mode_t); va_end(l); if (stop()) return -1; }
int open(const char *p, int flags, ...) { MODE(flags) return REAL(open)(p, flags, m); }
int open64(const char *p, int flags, ...) { MODE(flags) return REAL(open64)(p, flags, m); }
int openat(int d, const char *p, int flags, ...) { MODE(flags) return REAL(openat)(d, p, flags, m); }
"""


def at_every_step(fail):
    """Stops backup, with and without deleting old ones, restore and the first start at every call that changes a file, one after another."""
    compiler = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
    if not compiler:
        raise h.Skipped("no C compiler to build the library that stops the program")
    with h.scratch() as top:
        backup, original = prepared(top, 20)
        with open(top + "/shim.c", "w") as f:
            f.write(SHIM)
        subprocess.run([compiler, "-O1", "-shared", "-fPIC", "-o", top + "/shim.so", top + "/shim.c", "-ldl"], check=True)

        def cut_off():
            """What a first start leaves that is killed while it makes the database."""
            for n in range(1, 1000):
                place = f"{top}/cut{n}"
                subprocess.run([h.binary(), "start", place], capture_output=True, env={"LD_PRELOAD": top + "/shim.so", "SHIM_AT": str(n)}, timeout=60)
                if os.path.exists(place + "/tmp/new.db") and os.path.getsize(place + "/tmp/new.db") > 0:
                    assert not os.path.exists(h.database(place))
                    # Longer than what the next start writes, so that a part of it could be left over.
                    with open(place + "/lock", "w") as f:
                        f.write("pid 99999999999\nsince 2026-12-27T09:30:00Z\n")
                    return place
            raise AssertionError("no start made a file in tmp")

        half = cut_off()

        def at(what, n):
            """Stops the command at call number `n`. Returns how it ended and what it left."""
            place = f"{top}/{what}{n}"
            if what in ("backup", "keep"):
                os.mkdir(place)
            if what == "keep":
                for day in (1, 2):
                    shutil.copytree(backup, f"{place}/blood-source-2020010{day}T000000000Z")
            if what == "start again":
                shutil.copytree(half, place)
            words = {
                "restore": ops.command("restore", backup, "--data", place),
                "backup": ops.command("backup", place, "--data", top + "/data"),
                "keep": ops.command("backup", place, "--keep", "1", "--data", top + "/data"),
                "start": [h.binary(), "start", place],
                "start again": [h.binary(), "start", place],
            }[what]
            env = {"LD_PRELOAD": top + "/shim.so", "SHIM_AT": str(n), **({"SHIM_FAIL": "1"} if fail else {})}
            done = subprocess.run(words, capture_output=True, text=True, env=env, timeout=60)
            assert done.returncode in ((0, 1) if fail else (0, -9)) and "trap" not in done.stderr, done
            if what == "restore":
                kind = check_restored(place, backup, original)
            elif what in ("start", "start again"):
                had = h.instance(place)[0] if done.returncode == 0 else None
                # Whatever was missing, also the file that names the installation, comes by itself.
                # There is no live output to follow here. Collect it at exit without a reader thread.
                restarted = subprocess.run([h.binary(), "start", place], capture_output=True, timeout=60)
                assert restarted.returncode == 0, restarted
                inside, written = h.instance(place)
                assert inside == written and had in (None, inside), (had, inside, written)
                kind = 2 if had else 0
                shutil.rmtree(place)
            elif what == "keep":
                # Whatever has a final name is whole, and nothing goes before the new one is there.
                there = ops.finished(place)
                old = [path for path in there if "/blood-source-2020" in path]
                for path in there:
                    assert ops.answer("backup", "verify", path)["ok"], path
                assert len(there) > len(old) or len(old) == 2, there
                kind = 0 if len(old) == len(there) else 2 if not old and not ops.partial(place) else 1
                if fail and done.returncode == 0 and kind == 1:
                    assert "Could not delete the old backup" in done.stderr or "No old backup was deleted" in done.stderr, done
                    kind = 2
                shutil.rmtree(place)
            else:
                kind = 1 if ops.partial(place) else 2 if ops.finished(place) else 0
                for path in ops.finished(place):
                    assert ops.answer("backup", "verify", path)["ok"]
                shutil.rmtree(place)
            assert done.returncode != 0 or kind == 2, f"{what} answered that all is well, and it is not"
            return kind, done.returncode == 0 and "SHIM_HIT" not in done.stderr

        # A first start has over a thousand calls. Queue several groups together so that
        # one slow sync does not hold up the next group. Each start still gets its own disk files.
        with concurrent.futures.ThreadPoolExecutor(12) as pool:
            notes = []
            for what in ("backup", "keep", "restore", "start", "start again"):
                # The first number that no call has is found by looking for it.
                kinds = []
                batch = 48 if what in ("start", "start again") else 8
                while True:
                    first = len(kinds) + 1
                    results = list(pool.map(at, [what] * batch, range(first, first + batch)))
                    kinds += [kind for kind, _ in results]
                    # Only against a loop without an end: each migration makes a first start longer, by some 50 calls.
                    assert len(kinds) < 10_000, f"{what} never ends: {''.join(map(str, kinds[-100:]))}"
                    # Some calls are optional. Eight successes can still be eight injected errors.
                    if all(beyond for _, beyond in results[-8:]):
                        break
                assert set(kinds) >= {0, 2}, kinds
                notes.append(f"{what}: {''.join(map(str, kinds))}")
        return ", ".join(notes)


def killed_at_every_step():
    return at_every_step(fail=False)


def every_step_can_fail():
    return at_every_step(fail=True)


if __name__ == "__main__":
    h.main([killed_at_every_step, a_backup_with_its_name_is_complete, a_start_and_a_restore_at_the_same_moment, every_step_can_fail, a_restore_is_refused_or_complete])
