"""On main, also interrupt each filesystem operation of backup, retention, restore and first start."""

import concurrent.futures
import os
import shutil
import subprocess

import harness as h
import ops
import stops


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


def at_every_step(fail):
    """Stops backup, with and without deleting old ones, restore and the first start at every call that changes a file, one after another."""
    with h.scratch() as top:
        backup, original = prepared(top, 20)
        library = stops.build(top)
        assert library, "install a C compiler"

        def cut_off():
            """What a first start leaves that is killed while it makes the database."""
            for n in range(1, 1000):
                place = f"{top}/cut{n}"
                subprocess.run([h.binary(), "start", place], capture_output=True, env=stops.at(library, h.binary(), n), timeout=60)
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
            env = stops.at(library, words[0], n, fail)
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
            return kind, done.returncode == 0 and stops.HIT not in done.stderr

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
    # Exercise every sync call without waiting for physical writes. The shim must be executable.
    if not os.getenv("TMPDIR") and os.access("/dev/shm", os.W_OK):
        disk = os.statvfs("/dev/shm")
        if not disk.f_flag & os.ST_NOEXEC and disk.f_bavail * disk.f_frsize >= 1024**3:
            os.environ["TMPDIR"] = "/dev/shm"
    h.main([killed_at_every_step, every_step_can_fail])
