"""Maintenance beside everything else that uses repositories, and what is left when it is cut short."""

import json
import os
import random
import shutil
import signal
import subprocess
import threading
import time

import harness as h
import ops
import repos
import waiting
from ages import trust_the_clock


class Server:
    """The real server, on a free port. Its log goes to a file."""

    def __init__(self, data):
        self.data, self.log = data, data + "-log"
        with open(self.log, "w") as f:
            self.process = subprocess.Popen(ops.command("serve", "--data", data, "--listen", "127.0.0.1:0"), stdout=subprocess.DEVNULL, stderr=f,
                                            env={"PATH": os.environ["PATH"]}, start_new_session=True)
        try:
            self.wait_for("listening")
        except BaseException:
            self.kill()
            raise

    def text(self):
        with open(self.log) as f:
            return f.read()

    def wait_for(self, wanted, seconds=60):
        end = time.monotonic() + seconds
        while wanted not in self.text():
            if self.process.poll() is not None or time.monotonic() >= end:
                raise AssertionError(f"no {wanted!r} in the log:\n{self.text()[-3000:]}\n{waiting.state(self.data, self.process)}")
            time.sleep(0.02)

    def stop(self):
        begin = time.monotonic()
        self.process.send_signal(signal.SIGTERM)
        code = self.process.wait(30)
        assert code == 0 and "trap" not in self.text(), (code, self.text()[-3000:])
        return time.monotonic() - begin

    def kill(self):
        if self.process.poll() is None:
            os.killpg(self.process.pid, signal.SIGKILL)
            self.process.wait()


def with_data(test, names=("one", "two"), commits=3, format=None):
    with h.scratch() as top:
        data = top + "/data"
        repos.installation(data)
        return test(top, data, [repos.Repository(data, name, commits, format) for name in names] if format else repos.mixed(data, names, commits))


def with_server(test, *names, commits=3):
    def inner(top, data, there):
        s = Server(data)
        try:
            note = test(top, data, there, s)
            s.stop()
            return note
        finally:
            s.kill()

    return with_data(inner, names, commits)


def maintain(data, *words, code=0):
    return ops.answer("maintenance", "run", *words, "--data", data, code=code)["repositories"]


def beside_pushes_and_clones():
    def test(top, data, there, s):
        stop, failed, counts = threading.Event(), [], {"push": 0, "clone": 0}

        def work(kind, r, step):
            try:
                while not stop.is_set():
                    step(r, counts[kind])
                    counts[kind] += 1
            except Exception as e:
                failed.append(e)

        def push(r, n):
            if n % 5 == 4:
                r.push("side", source="HEAD~1", force=True)
            else:
                r.commit(100 + n)
                r.push()

        def clone(r, n):
            to = f"{top}/clone-{r.name}-{threading.get_ident()}"
            done = subprocess.run(["git", "clone", "-q", "--no-local", "--bare", r.path, to], capture_output=True, text=True, env=repos.GIT, timeout=60)
            assert done.returncode == 0, f"a clone failed: {done.stderr}"
            repos.fsck(to)
            shutil.rmtree(to)

        threads = [threading.Thread(target=work, args=(kind, r, step)) for r in there for kind, step in (("push", push), ("clone", clone), ("clone", clone))]
        for t in threads:
            t.start()
        runs, end = 0, time.monotonic() + h.SECONDS
        while time.monotonic() < end or runs < 4:
            for r in maintain(data, *(["--full"] if runs % 2 else [])):
                assert r["result"] == "done", r
            runs += 1
        stop.set()
        for t in threads:
            t.join()
        assert not failed, failed[0]
        # What was pushed during the last round is for the next one.
        assert all(r["result"] == "done" for r in maintain(data))
        for r in there:
            repos.fsck(r.path)
            assert repos.refs(r.path)["refs/heads/main"] == repos.git("-C", r.work, "rev-parse", "HEAD")
            assert len(repos.packs(r.path)) < 12, repos.packs(r.path)
        return f"{runs} rounds, {counts['push']} pushes, {counts['clone']} clones"

    return with_server(test, "one", "two")


@repos.in_each_format
def packs_vanish_under_a_clone(format):
    """A client reads slowly, and meanwhile all packs that its `upload-pack` uses are replaced."""

    def test(top, data, there):
        r = there[0]
        for n in range(4):
            r.commit(50 + n, 3_000_000)
            r.push()
        tip = repos.refs(r.path)["refs/heads/main"]
        old = repos.packs(r.path)
        p = subprocess.Popen(["git", "upload-pack", r.path], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=repos.GIT)

        def line():
            size = int(p.stdout.read(4), 16)
            return p.stdout.read(size - 4) if size else None

        while line() is not None:
            pass
        want = f"want {tip} ofs-delta no-progress object-format={format}\n"
        p.stdin.write(f"{len(want) + 4:04x}{want}00000009done\n".encode())
        p.stdin.flush()
        assert line() == b"NAK\n"
        pack = p.stdout.read(100_000)
        for full in ([], ["--full"]):
            r.commit(60 + len(full))
            r.push()
            assert maintain(data, *full)[0]["result"] == "done"
        assert not set(old) & set(repos.packs(r.path)), "the old packs are still there, so this proves nothing"
        pack += p.stdout.read()
        p.stdin.close()
        p.stdout.close()
        assert p.wait() == 0
        new = top + "/new.git"
        repos.git("init", "-q", "--bare", f"--object-format={format}", new)
        subprocess.run(["git", "-C", new, "index-pack", "--stdin"], input=pack, check=True, capture_output=True, env=repos.GIT)
        repos.git("-C", new, "update-ref", "refs/heads/main", tip)
        repos.fsck(new)
        return f"{len(pack) >> 20} MiB"

    return with_data(test, ("one",), format=format)


def the_server_does_it_by_itself():
    def test(top, data, there):
        # Both work, each in its own format.
        quiet, busy, gone = there
        for n in range(20):
            busy.push("b%d" % n, source=f"HEAD~{n % 3}")
        for n in range(20):
            busy.commit(200 + n)
            busy.push()
        left = f"{busy.path}/refs/heads/main.lock"
        with open(left, "w"):
            pass
        os.utime(left, (1, 1))
        db = repos.connect(data)
        hour = int(time.time() * 1000) - 3_600_000
        db.execute("UPDATE repositories SET pushed_at = ?", (hour,))
        db.execute("UPDATE repositories SET created_at = ?", (hour,))
        db.execute("UPDATE maintenance SET pushes_since = 1, last_repack_at = ? WHERE repository_id = ?", (hour, quiet.id))
        db.execute("UPDATE repositories SET deleted_at = 1, purge_after = 1 WHERE id = ?", (gone.id,))
        db.execute("INSERT INTO sessions (secret_hash, account_id, created_at, last_seen_at, expires_at) VALUES (zeroblob(32), 1, 1, 1, 1)")
        db.close()
        trust_the_clock(data)
        repos.git("-C", quiet.path, "multi-pack-index", "write")
        before = (len(repos.packs(busy.path)), len(repos.packs(quiet.path)))
        assert before[0] > 20
        s = Server(data)
        try:
            s.wait_for("packed what was new in a repository")
            s.wait_for("removed deleted repositories for good")
            s.stop()
        finally:
            s.kill()
        assert len(repos.packs(busy.path)) < 5 and len(repos.packs(quiet.path)) == before[1], "it was not due yet"
        assert not os.path.exists(gone.path) and not os.path.exists(left)
        assert all(os.path.exists(f"{busy.path}/objects/{n}") for n in ("pack/multi-pack-index", "info/commit-graphs/commit-graph-chain"))
        assert any(n.endswith(".bitmap") for n in os.listdir(busy.path + "/objects/pack"))
        repos.fsck(busy.path)
        with h.copy_of(data) as db:
            assert db.execute("SELECT count(*) FROM sessions").fetchone() == (0,)
            assert db.execute("SELECT count(*) FROM repositories").fetchone() == (2,)
            assert db.execute("SELECT pushes_since, last_error FROM maintenance WHERE repository_id = ?", (busy.id,)).fetchone() == (0, None)
            on_disk = sum(os.path.getsize(f"{w}/{f}") for w, _, files in os.walk(busy.path + "/objects/pack") for f in files)
            assert 0 < db.execute("SELECT size FROM repositories WHERE id = ?", (busy.id,)).fetchone()[0] < on_disk * 2
        return f"{before[0]} packs became {len(repos.packs(busy.path))}"

    return with_data(test, ("quiet", "busy", "gone"))


@repos.in_each_format
def what_expired_goes_and_the_rest_stays(format):
    def test(top, data, there):
        r = there[0]
        ids = {}
        for name, days in (("old", 31), ("young", 29)):
            r.commit(300 + days)
            ids[name] = r.push(name)
            repos.git("-C", r.work, "reset", "-q", "--hard", "HEAD~1")
            r.push(name, source="")
            when = int((time.time() - days * 86400) * 1000)
            repos.git("-C", r.path, "update-ref", f"refs/blood-source/kept/{when}-1-0", ids[name])
        # Git takes the age of an object from its pack. This makes them all older than both.
        for n in os.listdir(r.path + "/objects/pack"):
            os.utime(f"{r.path}/objects/pack/{n}", (1_600_000_000, 1_600_000_000))
        trust_the_clock(data)
        assert maintain(data, "ann/one", "--full")[0]["result"] == "done"
        kept = [n for n in repos.refs(r.path) if n.startswith("refs/blood-source/")]
        assert len(kept) == 1 and repos.refs(r.path)[kept[0]] == ids["young"], kept
        repos.git("-C", r.path, "cat-file", "-e", ids["young"])
        repos.git("-C", r.path, "cat-file", "-e", ids["old"], code=1)
        repos.fsck(r.path)

    return with_data(test, ("one",), format=format)


def killed_at_any_moment():
    def test(top, data, there):
        r = there[0]
        kills = n = 0
        words = ("maintenance", "run", "--data", data)
        begin = time.monotonic()
        ops.run(*words, "--full")
        usual = time.monotonic() - begin
        end = time.monotonic() + h.SECONDS
        # A busy machine takes longer to get to a few kills.
        while time.monotonic() < end or (kills <= 5 and time.monotonic() < end + 60):
            n += 1
            r.commit(400 + n)
            r.push()
            p = subprocess.Popen(ops.command(*words, *(["--full"] if n % 2 else [])), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            try:
                p.wait(random.random() * usual * 1.1)
            except subprocess.TimeoutExpired:
                os.killpg(p.pid, signal.SIGKILL)
                kills += 1
                p.wait()
            repos.fsck(r.path)
            found, pushed = repos.refs(r.path)["refs/heads/main"], repos.git("-C", r.work, "rev-parse", "HEAD")
            assert found == pushed, (found, pushed)
        assert kills > 5, kills
        # Git runs in a group of its own, so it survives the kill and finishes what it was doing.
        while subprocess.run(["pgrep", "-f", r.path], stdout=subprocess.DEVNULL).returncode == 0:
            assert time.monotonic() < end + 90, "a Git process does not end"
            time.sleep(0.02)
        # Whatever they left goes with the next one, once it is so old that nobody can be busy with it.
        # A kill between two deletions leaves a pack without its index, for example.
        pack = r.path + "/objects/pack"
        for name in os.listdir(pack):
            os.utime(f"{pack}/{name}", (time.time() - 3 * 86400,) * 2)
        assert maintain(data, "--full")[0]["result"] == "done"
        left = sorted(os.listdir(r.path + "/objects/pack"))
        assert len(repos.packs(r.path)) <= 2 and not [x for x in left if "tmp" in x], left
        repos.fsck(r.path)
        return f"{kills} kills in {n} runs, {r.format}"

    return with_data(test, ("one",), format=random.choice(repos.FORMATS))


def beside_backups():
    """A backup is always whole, and maintenance waits for its turn."""

    def test(top, data, there, s):
        os.mkdir(top + "/b")
        stop, failed, results = threading.Event(), [], []

        def work():
            n = 0
            try:
                while not stop.is_set():
                    n += 1
                    for r in there:
                        r.commit(500 + n)
                        r.push()
                    done = subprocess.run(ops.command("maintenance", "run", "--json", "--data", data, *(["--full"] if n % 2 else [])), capture_output=True, text=True)
                    assert done.returncode in (0, 3) and "failed" not in done.stdout, done
                    results.extend((r["result"], r["reason"]) for r in json.loads(done.stdout)["repositories"])
            except Exception as e:
                failed.append(e)

        t = threading.Thread(target=work)
        t.start()
        made, end = [], time.monotonic() + h.SECONDS
        # A round looks at each repository once, and leaves one alone if a backup is running in that moment. There is little
        # time between these backups, so on a busy machine it takes many rounds until one gets its turn.
        while time.monotonic() < end or len(made) < 3 or (not any(r == "done" for r, _ in results) and not failed and time.monotonic() < end + 60):
            made.append(ops.answer("backup", top + "/b", "--data", data))
            assert not made[-1]["damaged"], made[-1]
        stop.set()
        t.join()
        assert not failed, failed[0]
        for m in made:
            assert ops.answer("backup", "verify", m["path"])["ok"]
        for r in there:
            repos.fsck(r.path)
        assert any(r == "done" for r, _ in results), results
        return f"{len(made)} backups, {len(results)} times a repository, {sum(r == 'postponed' for r, _ in results)} times postponed"

    return with_server(test, "one", "two")


def the_command():
    def test(top, data, there):
        assert "There is no repository" in ops.run("maintenance", "run", "ann/none", "--data", data, code=2)
        s = Server(data)
        try:
            assert "There is no repository" in ops.run("maintenance", "run", "ann/none", "--data", data, code=2)
            assert [r["repository"] for r in maintain(data)] == ["ann/one", "ann/two"]
            assert [r["repository"] for r in maintain(data, "ANN/two")] == ["ann/two"]
            os.rename(there[0].path, top + "/away")
            broken = maintain(data, code=3)
            assert [r["result"] for r in broken] == ["failed", "done"] and "no usable repository" in broken[0]["reason"], broken
            maintain(data, "ann/one", code=3)
            s.wait_for("could not maintain a repository")
            os.rename(top + "/away", there[0].path)
            maintain(data, "ann/one")
            assert s.stop() < 5
            assert s.text().count("could not maintain a repository") == 1, "the same failure is in the log twice"
        finally:
            s.kill()
        with h.copy_of(data) as db:
            assert db.execute("SELECT failures, last_error FROM maintenance WHERE repository_id = ?", (there[0].id,)).fetchone() == (0, None)

    return with_data(test)


if __name__ == "__main__":
    h.main([beside_pushes_and_clones, packs_vanish_under_a_clone, the_server_does_it_by_itself, what_expired_goes_and_the_rest_stays,
            killed_at_any_moment, beside_backups, the_command])
