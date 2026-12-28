"""What doctor says about repositories, broken ones and those that are in use."""

import os
import random
import shutil
import sqlite3
import subprocess
import threading
import time

import harness as h
import ops
import repos
from test_doctor import findings, problem
from test_maintenance import Server, with_data


def said(data, *more, code=0):
    return findings(data, *more, code=code).get("repositories", [])


def counted(test, format=None):
    """With the commits counted, as a server that ran for a moment has done it."""
    def inner(top, data, there):
        ops.run("activity", "rebuild", "--data", data)
        return test(top, data, there)

    return with_data(inner, format=format)


def sound_ones():
    def test(top, data, there):
        before = ops.state(data)
        assert [level for level, _ in said(data)] == ["ok"]
        assert "read every object" in said(data, "--full")[0][1]
        assert ops.state(data) == before, "doctor changed something"

    return counted(test)


@repos.in_each_format
def what_is_wrong(format):
    def test(top, data, there):
        one, two = there
        all = lambda *more: {"repositories": said(data, *more, code=3)}
        # A directory without a row, and what the server is about to remove.
        stray = f"{data}/repositories/ab/ab{'0' * 30}.git"
        shutil.copytree(one.path, stray)
        note = said(data)
        assert note[0][0] == "note" and stray in note[0][1], note
        db = repos.connect(data)
        db.execute("INSERT INTO purges VALUES (?, 1)", ("ab" + "0" * 30,))
        assert "that no repository uses any more" in said(data)[0][1]
        db.execute("DELETE FROM purges")
        shutil.rmtree(stray)
        # Settings that the server did not write, and files that change how Git works.
        with open(one.path + "/config") as f:
            settings = f.read()
        with open(one.path + "/config", "a") as f:
            f.write('[filter "x"]\n\tsmudge = true\n')
        problem(all(), "repositories", one.path + "/config. Git obeys them")
        # Their order is no difference.
        with open(one.path + "/config", "w") as f:
            f.write("".join("[" + part for part in reversed(settings.split("[")[1:])))
        assert said(data)[0][0] == "ok"
        with open(one.path + "/config", "w") as f:
            f.write(settings)
        for name in ("hooks", "info/attributes", "objects/info/alternates"):
            os.makedirs(f"{one.path}/{name}")
            problem(all(), "repositories", f"change how Git works: {one.path}/{name}")
            os.rmdir(f"{one.path}/{name}")
        # A row without a directory.
        os.rename(one.path, top + "/away")
        problem(all(), "repositories", "ann/one")
        os.rename(top + "/away", one.path)
        # Git is ahead, as after a crash: with the open push, and with refs.
        db.execute("INSERT INTO pushes (repository_id, via, started_at, state) VALUES (?, 'http', 1, 'open')", (one.id,))
        one.commit(70)
        one.push(record=False)
        notes = said(data)
        assert [level for level, _ in notes] == ["note", "note"] and "interrupted pushes" in notes[0][1] and "differ" in notes[1][1], notes
        db.execute("UPDATE pushes SET state = 'done'")
        # The database knows something that Git does not have.
        db.execute("UPDATE refs SET target = ? WHERE repository_id = ?", ("12" * (len(repos.refs(one.path)["refs/heads/main"]) // 2), one.id))
        problem(all(), "repositories", '"refs/heads/main"')
        db.execute("UPDATE refs SET target = ? WHERE repository_id = ?", (repos.refs(one.path)["refs/heads/main"], one.id))
        assert said(data)[0][0] == "ok"
        # A lock, and maintenance that does not work.
        lock = two.path + "/refs/heads/main.lock"
        with open(lock, "w"):
            pass
        problem(all(), "repositories", lock)
        os.remove(lock)
        db.execute("UPDATE maintenance SET failures = 3, last_error = 'The moon is full.', last_error_at = 1 WHERE repository_id = ?", (two.id,))
        problem(all(), "repositories", "3 times in a row. The last reason: The moon is full.")
        db.execute("UPDATE maintenance SET failures = 0")
        # Modes.
        os.chmod(two.path, 0o755)
        assert said(data)[0][0] == "note" and "chmod -R go=" in said(data)[0][1]
        os.chmod(two.path, 0o770)
        problem(all(), "repositories", "could change")
        os.chmod(two.path, 0o700)
        # With a user for the worker, the server opens some of them to that group, and doctor does not say to close these.
        orders, shard = data + "/work/orders", os.path.dirname(two.path)
        os.makedirs(orders, exist_ok=True)
        os.chmod(orders, 0o750)
        os.chmod(shard, 0o710)
        os.chmod(two.path, 0o750)
        assert "chmod" not in str(said(data)), said(data)
        os.chmod(shard, 0o711)
        assert "find " in str(said(data)) and "chmod -R go=" not in str(said(data)), said(data)
        for path in (orders, shard, two.path):
            os.chmod(path, 0o700)
        # Damage that only --full finds, and damage that nobody can miss.
        pack = f"{one.path}/objects/pack/{repos.packs(one.path)[0]}"
        os.chmod(pack, 0o600)
        size = os.path.getsize(pack)
        with open(pack, "r+b") as f:
            f.seek(size // 2)
            f.write(b"\xa5" * 8)
        assert said(data)[0][0] == "ok"
        problem(all("--full"), "repositories", "ann/one")
        with open(two.path + "/HEAD", "w") as f:
            f.write("nonsense")
        problem(all(), "repositories", "cannot be read")
        db.close()

    return counted(test, format=format)


def the_programs():
    with h.scratch() as top:
        data = top + "/data"
        repos.installation(data)
        for path, wanted in ((None, "Could not find the program"), ("#!/bin/sh\necho git version 2.30.1\n", "too old"), ("#!/bin/sh\necho hello\n", "does not work as Git")):
            env = {"PATH": top}
            if path:
                with open(top + "/git", "w") as f:
                    f.write(path)
                os.chmod(top + "/git", 0o755)
            done = subprocess.run(ops.command("doctor", "--data", data), capture_output=True, text=True, env=env)
            assert done.returncode == 3 and f"PROBLEM  git: " in done.stdout and wanted in done.stdout, done.stdout


def beside_a_server_that_works():
    """Pushes, new repositories, maintenance and purges go on, and doctor finds nothing wrong with that."""

    def test(top, data, there):
        s = Server(data)
        stop, failed = threading.Event(), []

        def guarded(step):
            def run():
                n = 0
                try:
                    while not stop.is_set():
                        n += 1
                        step(n)
                except Exception as e:
                    failed.append(e)
            return run

        def push(n):
            there[0].commit(600 + n)
            there[0].push()

        def create(n):
            r = repos.Repository(data, f"new{n}", 1)
            db = repos.connect(data)
            db.execute("DELETE FROM repositories WHERE id = ?", (r.id,))
            db.execute("INSERT INTO purges VALUES (?, 1)", (r.key,))
            while os.path.exists(r.path):  # the server may be packing it
                shutil.rmtree(r.path, ignore_errors=True)
            db.execute("DELETE FROM purges")
            db.close()

        def maintain(n):
            ops.run("maintenance", "run", "ann/two", "--data", data, *(["--full"] if n % 2 else []))

        threads = [threading.Thread(target=guarded(step)) for step in (push, create, maintain)]
        # It counts the commits that were there before it, and doctor says so until that is done.
        settled = time.monotonic() + 30
        while any("not counted yet" in text for _, text in said(data)):
            assert time.monotonic() < settled, "the server does not count the commits"
            time.sleep(0.1)
        try:
            for t in threads:
                t.start()
            looks, end = 0, time.monotonic() + h.SECONDS
            while time.monotonic() < end or looks < 5:
                for level, text in said(data, *(["--full"] if looks % 2 else [])):
                    # True of a repository that `create` made a moment ago.
                    assert level == "ok" or "The commits of 1 repository are not counted yet" in text, text
                looks += 1
        finally:
            stop.set()
            for t in threads:
                t.join()
            assert not failed, failed[0]
            s.stop()
            s.kill()
        return f"{looks} looks"

    return with_data(test)


if __name__ == "__main__":
    h.main([sound_ones, what_is_wrong, the_programs, beside_a_server_that_works])
