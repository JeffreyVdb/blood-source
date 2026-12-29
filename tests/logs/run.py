#!/usr/bin/env python3
"""Logs and artifacts of jobs while the server is killed, a backup is made, and the disk is full: tests/logs/run.py [binary]

Several jobs send lines in batches, as a runner does: after a failure each goes on where the last answer was, or before
that, or it sends the same again, sometimes twice at the same time. Others send artifacts in blocks. After every job has acknowledged data
we take a backup, kill the server and check that

- every line that was acknowledged is in the log exactly once, in order and as it was sent,
- nothing is there that nobody sent, and every other line is one that was on its way,
- every artifact that was confirmed is there whole, and what was not confirmed can be sent again,
- a backup from the middle has all of that up to its beginning, and the restored server serves it,
- `doctor --full` finds nothing, and nothing of unfinished uploads stays for ever.

With a full disk a request fails, and nothing that was acknowledged before is lost. With room again the job goes on.
Lines leave as much room to the repositories as artifacts do. A waiting reader loses access when their rights are revoked.
It proves nothing about a power cut.

BLOOD_SOURCE_TEST_SEED       repeat the choices of an earlier run. the threads own separate generators
"""

import hashlib
import http.client
import json
import os
import random
import select
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from ages import trust_the_clock  # noqa: E402
from logs import s3  # noqa: E402
from logs.jobs import Jobs, wait_until  # noqa: E402
from merges.full_disk import Disk  # noqa: E402

SEED = int(os.environ.get("BLOOD_SOURCE_TEST_SEED", 42))
WRITERS, SENDERS = 6, 3
# What neither logs nor artifacts take from the others on the disk.
SPARE = 200_000_000
# What a server that dies, or is not there, looks like to a client.
GONE = (OSError, http.client.HTTPException, json.JSONDecodeError)


def line(job, n):
    """Line `n` of a job. Its text says which one it is, and its length differs."""
    return [1_000_000 + n, n % 5, f"job {job} line {n} " + "é" * (n * 7919 % 97)]


class Writer(threading.Thread):
    """A runner that sends lines."""

    def __init__(self, torment, job):
        super().__init__(daemon=True)
        self.t, self.job, self.rng = torment, job, random.Random(f"{SEED} writer {job.id}")
        self.acknowledged = self.sent = self.answers = self.repeated = 0

    def run(self):
        with self.t.catching():
            # Even with one frame per line these fit in the 256 MiB of a job.
            while not self.t.is_over.is_set() and self.acknowledged < 500_000:
                # Sometimes from before the last answer, as a runner does that lost it.
                back = 1 if self.acknowledged and not self.repeated else self.rng.choice((0, 0, 0, self.rng.randrange(1, 40)))
                first = max(self.acknowledged - back, 0)
                repeated = first < self.acknowledged
                count = self.rng.choice((1, 3, 50, 50, 400)) + self.acknowledged - first
                batch = [line(self.job.id, n) for n in range(first, first + count)]
                self.sent = max(self.sent, first + count)
                twins = [self.job.again() for _ in range(self.rng.choice((1, 1, 1, 2)))]
                answers = []
                threads = [threading.Thread(target=self.send, args=(t, first, batch, answers)) for t in twins]
                for t in threads:
                    t.start()
                for t in threads:
                    t.join()
                for status, body in answers:
                    assert status == 200 and body["next"] >= first + count, (self.job.id, first, count, status, body)
                    self.acknowledged = max(self.acknowledged, body["next"])
                    self.answers += 1
                self.repeated += bool(answers) and repeated
                if not answers:
                    time.sleep(0.02)

    @staticmethod
    def send(job, first, batch, answers):
        try:
            answers.append(job.lines(first, batch))
        except GONE:
            pass

    def check(self, world, at_least, at_most):
        """The log has the first lines of this job, and so many of them."""
        self.job.world = world
        log = self.job.log()
        assert [n for n, *_ in log] == list(range(len(log))), f"the numbers of job {self.job.id} have a gap or come twice"
        for n, *rest in log:
            assert rest == line(self.job.id, n), f"line {n} of job {self.job.id} is {rest}"
        assert at_least <= len(log) <= at_most, f"job {self.job.id} has {len(log)} lines, and not {at_least} to {at_most}"


class Sender(threading.Thread):
    """A job that sends artifacts."""

    def __init__(self, torment, job):
        super().__init__(daemon=True)
        self.t, self.job, self.rng = torment, job, random.Random(f"{SEED} sender {job.id}")
        self.confirmed, self.deleted, self.again, self.cut = {}, 0, 0, 0

    def run(self):
        with self.t.catching():
            n = 0
            # A run remembers 1000 rows, including deleted artifacts. Each lost answer to
            # FinalizeArtifact can cost another row even while we are still on the same name.
            budget = 1000 // SENDERS
            while not self.t.is_over.is_set() and n + self.cut < budget:
                n += 1
                name = f"artifact {self.job.id} {n}"
                content = self.rng.randbytes(self.rng.choice((0, 1, 70_000, 3_000_000)))
                while not self.t.is_over.is_set() and n + self.cut <= budget:
                    if self.send(name, content):
                        break
                    self.again += 1
                    time.sleep(0.02)
                # A run can have 100, so some of them go.
                if len(self.confirmed) > 20:
                    self.delete(self.rng.choice(sorted(self.confirmed)))

    def send(self, name, content):
        try:
            status, answer = self.job.upload(name, content, self.rng.choice((1, 2, 5)))
            if status == 200:
                self.confirmed[name] = (answer, hashlib.sha256(content).hexdigest())
                return True
            # It exists: from the last try, whole or not. The client of GitHub is told the same, and `overwrite` deletes it.
            assert status == 409, (name, status, answer)
            self.cut += 1
            status, answer = self.job.ask("DeleteArtifact", name=name)
            assert status in (200, 404), (name, status, answer)
        except GONE:
            pass
        return False

    def delete(self, name):
        # From here on nobody can say whether it is there.
        del self.confirmed[name]
        while not self.t.is_over.is_set():
            try:
                status, _ = self.job.ask("DeleteArtifact", name=name)
                # 404: the answer to the first try was lost.
                assert status in (200, 404), (name, status)
                self.deleted += 1
                return
            except GONE:
                time.sleep(0.02)

    def check(self, world, confirmed):
        there = {}
        for page in range(1, 100):
            rows = world.ask("ada", "GET", f"repos/ada/r/actions/artifacts?limit=50&page={page}")
            there.update((r["name"], r) for r in rows)
            if not rows:
                break
        for name, (number, sha256) in confirmed.items():
            assert name in there and there[name]["id"] == number, f"{name} is lost: {there.get(name)}"
            status, content, _ = world.raw("GET", f"/api/v1/repos/ada/r/actions/artifacts/{number}/zip", Authorization="token " + world.tokens["ada"])
            assert status == 200 and hashlib.sha256(content).hexdigest() == sha256, f"{name} is damaged: {status}"


class Torment:
    def __init__(self, top):
        self.top = top
        self.is_over, self.failures = threading.Event(), []

    def catching(self):
        torment = self

        class Catching:
            def __enter__(self):
                pass

            def __exit__(self, _, error, __):
                if error:
                    torment.failures.append(error)
                    torment.is_over.set()
        return Catching()

    def run(self):
        world = Jobs(self.top)
        other = None
        try:
            jobs = world.furnish(WRITERS + SENDERS)
            writers = [Writer(self, j) for j in jobs[:WRITERS]]
            senders = [Sender(self, j) for j in jobs[WRITERS:]]
            world.start()
            for t in writers + senders:
                t.start()
            # Give every job something to lose before the first kill, even on a busy machine.
            wait_until(world, lambda: self.is_over.is_set() or (all(w.answers >= 10 and w.repeated for w in writers)
                                                                and all(len(s.confirmed) >= 2 for s in senders)),
                       "not every writer and sender has an answer")
            backup = self.back_up(world, writers, senders)
            world.server.kill()
            world.start()
            self.is_over.set()
            for t in writers + senders:
                t.join(60)
                assert not t.is_alive(), "a thread did not end"
            if self.failures:
                raise self.failures[0]
            self.check(world, [(w, w.acknowledged, w.sent) for w in writers], [(s, s.confirmed) for s in senders])
            # The last kill can have come in the middle of some work.
            world.check_restart()
            self.examine(world.data)
            self.finish(world, writers)

            path, lines, artifacts = backup
            other = self.restored(world, path)
            self.check(other, [(w, n, w.sent) for (w, n) in lines], artifacts)
            answers, repeated = sum(w.answers for w in writers), sum(w.repeated for w in writers)
            confirmed, deleted, again = sum(len(s.confirmed) for s in senders), sum(s.deleted for s in senders), sum(s.again for s in senders)
            print(f"After restart: {sum(w.acknowledged for w in writers)} lines in {answers} batches, {repeated} of them partly sent before; "
                  f"{confirmed + deleted} artifacts, {again} tries more", flush=True)
        except BaseException:
            for w in (world, other):
                if w and w.server:
                    print(json.dumps(w.server.problems()[-5:], indent=1), flush=True)
            raise
        finally:
            self.is_over.set()
            world.close()
            if other:
                other.close()

    @staticmethod
    def check(world, lines, artifacts):
        for writer, at_least, at_most in lines:
            writer.check(world, at_least, at_most)
        for sender, confirmed in artifacts:
            sender.check(world, confirmed)

    def back_up(self, world, writers, senders):
        """Makes a backup while everything goes on. Answers what has to be in it at least."""
        target = self.top / "backups"
        target.mkdir()
        lines = [(w, w.acknowledged) for w in writers]
        before = [(s, dict(s.confirmed)) for s in senders]
        made = json.loads(self.program("backup", target, "--data", world.data, "--json"))
        assert made["damaged"] == [], made
        checked = json.loads(self.program("backup", "verify", made["path"], "--json"))
        assert checked["ok"], checked
        # What was deleted since then may or may not be in it.
        return made["path"], lines, [(s, {n: v for n, v in had.items() if n in s.confirmed}) for s, had in before]

    @staticmethod
    def program(*words):
        done = subprocess.run([str(accounts.BINARY), *map(str, words)], env={"PATH": os.environ["PATH"]}, capture_output=True, encoding="utf-8", timeout=120)
        assert done.returncode == 0, (words, done.stdout[-3000:], done.stderr[-3000:])
        return done.stdout

    def examine(self, data):
        seen = json.loads(self.program("doctor", "--full", "--data", data, "--json"))
        wrong = [f for f in seen["findings"] if f["check"] == "jobs" and f["level"] != "ok"]
        assert not wrong and any(f["check"] == "jobs" for f in seen["findings"]), seen["findings"]

    def finish(self, world, writers):
        """The jobs end, and nothing of unfinished uploads or of what was deleted stays. Then a repository takes everything along."""
        world.server.stop()
        with world.write() as db:
            db.execute("UPDATE jobs SET state = 'done', result = 'success', finished_at = 1")
            db.execute("UPDATE artifacts SET created_at = 1 WHERE state IN ('open', 'stored')")
        db.close()
        trust_the_clock(world.data)
        world.start()
        # The logs of jobs that ended so long ago are over too.
        world.ours("POST", "admin/schedules/cleanup/run")
        ready = {str(i) for (i,) in world.query("SELECT id FROM artifacts WHERE state = 'ready'")}

        def is_clean():
            files = [p for top in ("logs", "artifacts") for p in (world.data / top).rglob("*") if p.is_file()]
            # The files of an unfinished artifact go before its directory.
            return {p.name for p in files} == ready and not list((world.data / "artifacts" / "unfinished").iterdir())
        wait_until(world, is_clean, "cleanup left logs or unfinished artifacts")
        status, _, _ = world.raw("GET", f"/api/v1/repos/ada/r/actions/jobs/{writers[0].job.id}/logs", Authorization="token " + world.tokens["ada"])
        assert status == 410, status
        world.server.stop()
        self.examine(world.data)

    def restored(self, world, path):
        top = self.top / "restored"
        top.mkdir()
        other = Jobs.__new__(Jobs)
        other.__dict__.update(world.__dict__)
        other.top, other.data, other.server = top, top / "data", None
        self.program("restore", path, "--data", other.data)
        self.examine(other.data)
        other.start()
        return other


def fill_disk(top):
    """The disk gets full, first beside lines and then in the middle of an artifact."""
    # More than what the server keeps free for everybody else, in memory only while it is used.
    disk = Disk(top, "290m")
    (top / "world").mkdir()
    world = Jobs(top / "world")
    try:
        job, other = world.furnish(2)
        world.start()
        t = Torment(top)
        writer = Writer(t, job)
        failed = 0
        for room in [0, 40, 1000, *range(SPARE // 1024, SPARE // 1024 + 80, 4), SPARE // 1024 + 1000]:
            disk.leave(room * 1024)
            for _ in range(3):
                batch = [line(job.id, n) for n in range(writer.acknowledged, writer.acknowledged + 100)]
                writer.sent = writer.acknowledged + 100
                status, body = job.lines(writer.acknowledged, batch)
                if status == 200:
                    assert room * 1024 > SPARE - 4096, f"lines took the last {room} KB"
                    writer.acknowledged = body["next"]
                else:
                    assert status == 507, (status, body)
                    failed += 1
            # Reading goes on, and a server that is killed here finds the same.
            if room % 16 == 8 or room == 0:
                disk.free()
                world.server.kill()
                world.start()
            writer.check(world, writer.acknowledged, writer.acknowledged)
        assert failed > 3 and writer.acknowledged > 0, (failed, writer.acknowledged)

        # An artifact is refused before the disk is full.
        disk.leave(150_000_000)
        status, answer = job.upload("too large", b"x" * 1000)
        assert status == 507, (status, answer)
        # Somebody else fills it while a block is on its way.
        disk.free()
        content = os.urandom(8_000_000)
        status, made = other.ask("CreateArtifact", name="half")
        place = "/" + made["signed_upload_url"].split("/", 3)[3]
        link = http.client.HTTPConnection(world.server.address, timeout=60)
        link.putrequest("PUT", place + "&comp=block&blockid=MQ%3D%3D")
        link.putheader("Content-Length", str(len(content)))
        link.endheaders()
        link.send(content[:1_000_000])
        wait_until(world, lambda: list((world.data / "artifacts").rglob("unfinished/*/*")), "no block is on its way")
        disk.leave(100_000)
        try:
            link.send(content[1_000_000:])
        except OSError:
            pass  # it answers before it has read everything
        else:
            assert link.getresponse().status == 507
        link.close()
        disk.free()
        wait_until(world, lambda: world.query("SELECT count(*) FROM artifact_blocks") == [(0,)], "a failed block stayed")
        assert not list((world.data / "artifacts").rglob("unfinished/*/*"))
        status, answer = other.upload("whole", content)
        assert status == 200, (status, answer)
        Sender(t, other).check(world, {"whole": (answer, hashlib.sha256(content).hexdigest())})
        t.examine(world.data)
        print(f"a full disk: {failed} batches refused, {writer.acknowledged} lines there", flush=True)
    except BaseException:
        if world.server:
            print(json.dumps(world.server.problems()[-5:], indent=1), flush=True)
        raise
    finally:
        world.close()
        disk.close()


class Followers:
    """Many requests at once that wait for the next line, until one hears that there is no place. Then all others that got no answer do wait."""

    def __init__(self, world, headers):
        self.world, self.answers, self.links = world, {}, []
        for n in range(40):
            link = http.client.HTTPConnection(world.server.address, timeout=60)
            self.links.append(link)
            link.request("GET", f"/api/blood-source/v1/repos/ada/r/actions/jobs/1/lines?from=0&wait=25", headers=headers)
        end = time.monotonic() + 20
        while not any(status == 200 and body["again_ms"] > 0 for status, body in self.answers.values()):
            assert time.monotonic() < end, f"nobody hears that all places are taken: {self.answers}"
            self.collect(0.1)

    def collect(self, seconds):
        open_ = {link.sock: n for n, link in enumerate(self.links) if n not in self.answers}
        for sock in select.select(list(open_), [], [], seconds)[0]:
            answer = self.links[open_[sock]].getresponse()
            self.answers[open_[sock]] = (answer.status, json.loads(answer.read()))

    def waited(self):
        """The answers of those who had a place, once all of them are there."""
        while len(self.answers) < len(self.links):
            before = len(self.answers)
            self.collect(40)
            assert len(self.answers) > before, "some have no answer"
        self.close()
        return [(status, body) for status, body in self.answers.values() if status != 200 or body["again_ms"] == 0]

    def close(self):
        for link in self.links:
            link.close()


def rights_end_while_waiting(top):
    """A right that ends while somebody waits: they are answered like anybody who asks only now, and get no line that is written afterwards."""
    top.mkdir()
    world = Jobs(top)
    try:
        [job] = world.furnish(1)
        world.start()
        one = "repos/ada/r"
        world.ask("ada", "PATCH", one, {"private": True})
        world.ask("ada", "PUT", f"{one}/collaborators/bob", {"permission": "read"})
        headers = {"Authorization": "token " + world.tokens["bob"], "X-Forwarded-For": "192.0.2.1"}
        # The first full-queue response proves another request has reached the wait.
        followers = Followers(world, headers)
        world.ask("ada", "DELETE", f"{one}/collaborators/bob")
        assert job.lines(0, [[1, 0, "written later"]])[0] == 200
        got = followers.waited()
        assert got and all(status == 404 for status, _ in got), got
        assert "written later" not in json.dumps(got), got
        print("a waiting reader loses access before the next line", flush=True)
    finally:
        world.close()


def inside_namespace():
    """Runs [[fill_disk]] where mounting is allowed. Answers the process, or None if that is impossible."""
    for prefix in (["unshare", "-Urm"], ["sudo", "-n", "unshare", "-m"]):
        try:
            if subprocess.run([*prefix, "true"], capture_output=True).returncode == 0:
                return subprocess.Popen([*prefix, sys.executable, os.path.abspath(__file__), str(accounts.BINARY), "inside"])
        except FileNotFoundError:
            continue
    if os.environ.get("CI"):
        sys.exit("This test needs `unshare -Urm` or sudo without a password.")
    print("SKIPPED the test of a full disk: it needs `unshare -Urm` or sudo without a password", flush=True)
    return None


def main():
    accounts.BINARY = Path(sys.argv[1] if len(sys.argv) > 1 else "build/linux-x64/blood-source").resolve()
    if not accounts.BINARY.is_file():
        sys.exit(__doc__)
    top = Path(tempfile.mkdtemp(prefix="bs-logs-"))
    try:
        if sys.argv[2:] == ["inside"]:
            fill_disk(top / "disk")
            return
        print(f"seed {SEED}", flush=True)
        disk = inside_namespace()
        try:
            rights_end_while_waiting(top / "rights")
            Torment(top).run()
            s3.check(top / "s3", Torment(top / "s3"))
        finally:
            status = disk.wait() if disk else 0
        assert status == 0, "the test of a full disk failed"
    finally:
        shutil.rmtree(top, ignore_errors=True)


if __name__ == "__main__":
    main()
