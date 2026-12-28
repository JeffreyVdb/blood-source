#!/usr/bin/env python3
"""The worker and what it packs, with the real binary: tests/worker/run.py [binary] [name...]

A small program stands between Blood Source and Git. It holds one command of the work for as long as a file is
there, so each kill comes at a known place, however fast the machine is. In between, everything is killed at random
while people push and clone. After all of it every push that was confirmed has to be there, Git has to find nothing
wrong, and nothing may be left over.

BLOOD_SOURCE_TEST_SECONDS    how long each random test runs, 20 by default
BLOOD_SOURCE_TEST_SEED       repeat the choices of an earlier run. Its timing cannot be repeated
"""

import collections
import concurrent.futures
import contextlib
import errno
import json
import os
import random
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from git.world import FORMATS, World, processes  # noqa: E402
from programs import copy_program, write_program  # noqa: E402

SECONDS = float(os.environ.get("BLOOD_SOURCE_TEST_SECONDS", "20"))
SEED = int(os.environ.get("BLOOD_SOURCE_TEST_SEED", random.randrange(1 << 32)))
CI = bool(os.environ.get("CI"))

# The commands that a worker runs for a job, in their order. A gate is one of them, and a side.
STAGES = ("for-each-ref", "pack-objects", "multi-pack-index", "commit-graph")
BETWEEN = """#!/bin/sh
# Only what works in <data>/work is looked at.
side() {{
    if [ -e {top}/gate ] && [ "$(cat {top}/gate 2> /dev/null)" = "$1 $word" ]; then
        echo $$ > {top}/reached.new && mv {top}/reached.new {top}/reached
        while [ -e {top}/gate ]; do sleep 0.02; done
    fi
}}
case "$*" in *"--git-dir={data}/work/"*) ;; *) exec {git} "$@" ;; esac
word=
for w in {stages}; do case " $* " in *" $w "*) word=$w ;; esac; done
echo "$word" >> {top}/commands
side before
{git} "$@"
code=$?
side after
exit $code
"""


def wait(what, seconds=60, why=""):
    """For something to become true. The time is only for when it never does."""
    until = time.monotonic() + seconds
    while not (found := what()):
        assert time.monotonic() < until, f"this never came: {why() if callable(why) else why}"
        time.sleep(0.02)
    return found


class Worker:
    """`blood-source worker` as a service of its own."""

    def __init__(self, world, program=None, before=()):
        self.log = world.top / "worker.log"
        self.at = self.log.stat().st_size if self.log.exists() else 0
        with self.log.open("ab") as log:
            self.process = subprocess.Popen([*before, str(program or world.program()), "worker", "--data", str(world.data), "--config", str(world.config), "--log-format", "json"],
                                            env={"PATH": os.environ["PATH"]}, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=log)

    def said(self, msg):
        with self.log.open() as log:
            log.seek(self.at)
            return [e for e in (json.loads(line) for line in log if line.startswith("{") and line.endswith("\n")) if e["msg"] == msg]

    def wait_for(self, msg):
        def there():
            found = self.said(msg)
            assert found or self.process.poll() is None or self.said(msg), f"it ended before {msg!r}: {self.log.read_text()[-2000:]}"
            return found

        return wait(there, why=lambda: f"{msg!r} in {self.log.read_text()[-2000:]}")[0]

    def stop(self, how=signal.SIGTERM):
        if self.process.poll() is None:
            self.process.send_signal(how)
        return self.process.wait(60)

    def kill(self):
        self.stop(signal.SIGKILL)


class Shop(World):
    """A server with one person, a repository, and a gate in front of Git."""

    def __init__(self, top, format="sha1", people=("bob",)):
        Path(top).mkdir(exist_ok=True)
        between = Path(top) / "git"
        super().__init__(top, people=people, ssh=False, config=f'[git]\nprogram = "{between}"\n')
        write_program(between, BETWEEN.format(top=self.top, data=self.data, git=shutil.which("git"), stages=" ".join(STAGES)))
        self.worker, self.n, self.confirmed = None, 0, {}
        self.id = None
        self.start()
        self.id = self.create("tool", object_format_name=format, private=False)["id"]
        self.here = self.make(format=format)
        self.push()

    # People

    def push(self, branch="main", force=False):
        """A commit, and a push that has to be confirmed."""
        self.n += 1
        head = self.commit(self.here, f"commit {self.n}", 3000)
        self.git("bob", "push", "-q", *(["--force"] if force else []), self.url("bob/tool", "bob", "http"), f"HEAD:refs/heads/{branch}", cwd=self.here)
        self.confirmed[f"refs/heads/{branch}"] = head
        return head

    def pushes(self, count=5):
        for n in range(count):
            self.push("main" if n % 2 else "side", force=True)

    # Packing

    def order(self, *words, name="bob/tool"):
        """`maintenance run`, which tells the server to. Answers the process."""
        return subprocess.Popen([str(self.program()), "maintenance", "run", name, *words, "--json", "--data", str(self.data)], env={"PATH": os.environ["PATH"]},
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8", start_new_session=True)

    def result(self, order):
        out, err = order.communicate(timeout=120)
        assert out, err
        return json.loads(out)["repositories"][0]

    def maintain(self, *words):
        return self.result(self.order(*words))

    def close_gate(self, stage, side="before"):
        (self.top / "reached").unlink(missing_ok=True)
        (self.top / "gate.new").write_text(f"{side} {stage}\n")
        (self.top / "gate.new").rename(self.top / "gate")

    def reached(self):
        """Waits until the work is at the gate. Answers the process there."""
        path = self.top / "reached"
        wait(path.exists, why=lambda: f"the gate. {self.state()}")
        return int(path.read_text())

    def open_gate(self):
        (self.top / "gate").unlink(missing_ok=True)

    def commands(self, word):
        """How often Git was run with it for a job."""
        path = self.top / "commands"
        return path.read_text().split().count(word) if path.exists() else 0

    def jobs(self):
        return sorted(p.name for p in (self.data / "work").glob("[0-9]*") if p.is_dir()) if (self.data / "work").exists() else []

    def present(self):
        return json.loads((self.data / "work/worker.lock").read_text())

    def state(self):
        def short(lines):
            return [" ".join([e["msg"], *(f"{k}={v}" for k, v in e.get("fields", {}).items() if k in ("job", "reason", "repository", "pid", "kind"))]) for e in lines]

        said = [e for e in (self.server.lines if self.server else []) if e and e["msg"] != "request"]
        log = self.top / "worker.log"
        worked = [json.loads(line) for line in log.read_text().splitlines() if line.startswith("{")] if log.exists() else []
        return f"jobs {self.jobs()}, server {short(said[-8:])}, worker {short(worked[-8:])}"

    def packs(self):
        return sorted(p.stem for p in (self.directory(self.id) / "objects/pack").glob("pack-*.pack"))

    def server_said(self, msg):
        with self.server.changed:
            return [e for e in self.server.lines if e and e["msg"] == msg]

    def heard(self, msg, count=1):
        """The same for lines that have to come. A thread of the server writes them, a moment after what they tell of."""
        return wait(lambda: len(found := self.server_said(msg)) >= count and found, why=lambda: f"{msg!r}. {self.state()}")

    def wait_until_packed(self):
        """Until no job is open and none of the pushes waits for its packing."""
        wait(lambda: not self.jobs(), 120, lambda: f"the end of the work. {self.state()}")

    def check_all(self):
        """What was confirmed is there, and nothing is left of the work."""
        refs = self.check(self.id)
        for name, target in self.confirmed.items():
            assert refs.get(name) == target, f"{name} is {refs.get(name)}, and {target} was confirmed"
        left = [p.name for p in (self.data / "work").iterdir() if p.is_dir()]
        assert not left, f"left in work: {left}"
        pack = self.directory(self.id) / "objects/pack"
        assert not [p.name for p in pack.iterdir() if p.suffix == ".keep"], sorted(pack.iterdir())

    def check_refs(self):
        """Without a server: everything that was confirmed can be read."""
        refs = self.refs(self.id)
        for name, target in self.confirmed.items():
            assert refs[name] == target, (name, refs[name], target)
        self.git(None, f"--git-dir={self.directory(self.id)}", "fsck", "--full", "--strict", "--no-dangling")

    def check_words(self, whose, packs=None):
        """What administrators see, in each of the places. `packs` is the repository that is being packed."""
        said = json.loads(self.raw("GET", "/api/blood-source/v1/admin/tasks", Authorization="token " + self.tokens["bob"])[1])["worker"]
        assert said["whose"] == whose and (said["version"] is None) == (whose == "none"), said
        assert (said["doing"] and "{owner}/{name}".format(**said["doing"]["repository"])) == packs, said
        page = json.loads(self.raw("GET", "/api/blood-source/v1/page/admin/tasks", Authorization="token " + self.tokens["bob"])[1])
        assert page["worker"] == said, page
        tool = [str(self.program()), "tasks", "list", "--data", str(self.data)]
        words = subprocess.run(tool, capture_output=True, encoding="utf-8", check=True).stdout
        assert {"none": "none now", "server": "started by the server", "service": "a service of its own"}[whose] in words, words
        listed = json.loads(subprocess.run([*tool, "--json"], capture_output=True, check=True).stdout)["worker"]
        assert listed["whose"] == whose and (listed["doing"] is not None) == (packs is not None), listed
        doctor = json.loads(subprocess.run([str(self.program()), "doctor", "--json", "--data", str(self.data)], capture_output=True).stdout)["findings"]
        found = [f for f in doctor if f["check"] == "worker"]
        assert all(f["level"] == "ok" for f in found) and (found or whose == "none"), found

    # Processes

    def serve_worker(self, **more):
        self.worker = Worker(self, **more)
        self.worker.wait_for("ready")
        return self.worker

    def everything(self):
        """All processes that have to do with this data directory: servers, workers and Git."""
        found = set(processes(self))
        for p in Path("/proc").iterdir():
            with contextlib.suppress(OSError):
                if p.name.isdigit() and (words := (p / "cmdline").read_bytes()) and str(self.top).encode() in words:
                    found.add(int(p.name))
        return found

    def close(self):
        self.open_gate()
        if self.worker:
            self.worker.kill()
        super().close()
        for pid in self.everything():
            with contextlib.suppress(ProcessLookupError):
                os.kill(pid, signal.SIGKILL)


@contextlib.contextmanager
def shop(**more):
    with tempfile.TemporaryDirectory(prefix="bs-worker-", ignore_cleanup_errors=True) as top:
        s = Shop(top, **more)
        try:
            yield s
        except BaseException:
            print(s.state(), flush=True)
            raise
        finally:
            s.close()


# --- One worker, and whose ---


def the_server_starts_one_and_ends_it():
    with shop() as s:
        s.pushes()
        assert not s.server_said("started a worker"), "nobody needs one yet"
        s.check_words("none")
        assert s.maintain()["result"] == "done"
        child = s.heard("started a worker")[0]["fields"]["pid"]
        assert s.present()["pid"] == child and s.present()["is_child"]
        s.check_words("server")
        s.pushes()
        assert s.maintain("--full")["result"] == "done"
        assert len(s.heard("started a worker")) == 1, "it did not use the one that was there"
        assert len(s.packs()) == 1
        s.check_all()
        # It dies with nothing to do, and the next job gets another one.
        os.kill(child, signal.SIGKILL)
        s.pushes()
        assert s.maintain()["result"] == "done"
        # In the middle of a job, the end of the server ends both of them, and soon.
        s.pushes()
        s.close_gate("pack-objects")
        order = s.order()
        s.reached()
        began = time.monotonic()
        assert s.server.stop() == 0
        took = time.monotonic() - began
        order.communicate(timeout=60)
        assert took < 10, took
        wait(lambda: not s.everything(), why=lambda: f"the end of {s.everything()}")
        s.open_gate()
        # The next server has the job done, although nobody asks again.
        s.start()
        s.wait_until_packed()
        s.check_all()
        return f"the end of the server took {took:.1f} s"


def only_one_works():
    with shop() as s:
        s.pushes()
        first = s.serve_worker()
        second = Worker(s)
        second.wait_for("another worker is there, so this one waits")
        s.close_gate("pack-objects")
        order = s.order()
        at_gate = s.reached()
        assert s.present()["pid"] == first.process.pid
        s.check_words("service", "bob/tool")
        # The Git of the first one goes on, until the second one ends it: nobody would use what it makes.
        first.kill()
        second.wait_for("ready")
        wait(lambda: not Path(f"/proc/{at_gate}").exists(), why="the end of the Git of the first worker")
        s.open_gate()
        assert s.result(order)["result"] == "done"
        assert s.present()["pid"] == second.process.pid and not s.server_said("started a worker")
        assert second.stop() == 0
        s.check_all()


def a_service_takes_over_from_a_child():
    with shop() as s:
        s.pushes()
        assert s.maintain()["result"] == "done"
        child = s.present()["pid"]
        service = Worker(s)
        service.wait_for("another worker is there, so this one waits")
        os.kill(child, signal.SIGTERM)
        service.wait_for("ready")
        s.pushes()
        assert s.maintain()["result"] == "done"
        assert s.present()["pid"] == service.process.pid
        assert len(s.heard("started a worker")) == 1
        service.stop()
        s.check_all()


# --- Ends and beginnings ---


def a_restart_repeats_nothing():
    """The server ends, in either way, and the worker goes on. The next server uses what it made."""
    notes = []
    for n, how in enumerate((signal.SIGTERM, signal.SIGKILL)):
        with shop(format=FORMATS[n]) as s:
            s.pushes(8)
            before = s.packs()
            s.serve_worker()
            s.close_gate("pack-objects", "after")
            order = s.order("--full")
            s.reached()
            s.server.stop(how)
            order.communicate(timeout=60)
            # Both orders: the result is there before the next server, and after it.
            if n:
                s.open_gate()
                job = wait(s.jobs)[0]
                wait((s.data / "work" / job / "done").exists, why=s.state)
                s.start()
            else:
                s.start()
                s.push("new")
                s.open_gate()
            s.wait_until_packed()
            assert s.commands("for-each-ref") == 1, "the packs were made again"
            assert not set(before) & set(s.packs())
            s.check_all()
            assert s.worker.stop() == 0
            assert len(s.heard("packed a repository as a whole")) == 1
            notes.append(f"{len(before)} packs became {len(s.packs())}")
    return ", ".join(notes)


def killed(stage, side, victims, format):
    with shop(format=format) as s:
        s.pushes(3)
        s.serve_worker()
        s.close_gate(stage, side)
        order = s.order("--full")
        at_gate = s.reached()
        if "server" in victims:
            s.server.kill()
        if "worker" in victims:
            s.worker.kill()
        if "git" in victims:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(os.getpgid(at_gate), signal.SIGKILL)
        order.communicate(timeout=60) if "server" in victims else None
        s.open_gate()
        if "server" in victims:
            s.start()
        s.push()
        if "worker" in victims:
            s.serve_worker()
        s.wait_until_packed()
        if order.poll() is None:
            order.communicate(timeout=60)
        # It works as if nothing had been.
        assert s.maintain("--full")["result"] == "done"
        assert len(s.packs()) == 1, s.packs()
        s.check_all()


def killed_at_each_stage():
    victims = (("worker",), ("server",), ("git",), ("server", "worker"), ("server", "worker", "git"))
    cases = [(stage, side, who) for stage in STAGES for side in ("before", "after") for who in victims]
    if CI:
        cases = random.sample(cases, 20)
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        for job in [pool.submit(killed, *case, FORMATS[n % 2]) for n, case in enumerate(cases)]:
            job.result()
    return f"{len(cases)} kills"


def a_job_that_always_ends_its_worker():
    """It is given up after some tries, and the others get their turn."""
    with shop() as s:
        s.create("other")
        s.git("bob", "push", "-q", s.url("bob/other", "bob", "http"), "HEAD:refs/heads/main", cwd=s.here)
        s.pushes()
        s.close_gate("pack-objects")
        s.serve_worker()
        order = s.order()
        for n in range(4):
            s.reached()
            s.worker.kill()
            (s.top / "reached").unlink()
            s.serve_worker()
        said = s.result(order)
        assert said["result"] == "failed" and "was ended 4 times" in said["reason"], said
        s.open_gate()
        assert s.query("SELECT failures FROM maintenance WHERE repository_id = ?", s.id) == [(1,)]
        assert s.result(s.order(name="bob/other"))["result"] == "done"
        assert s.maintain()["result"] == "done"
        s.check_all()


# --- Other versions ---


def other_versions():
    with shop() as s:
        s.pushes()
        s.serve_worker()
        work = s.data / "work"
        # A job that this version does not know. It is the oldest, so the worker sees it first, and leaves it alone.
        strange = work / "1-7"
        strange.mkdir(0o700, parents=True)
        (strange / "job.json").write_text(json.dumps({"format": 2, "kind": "index", "what": ["ever"]}))
        s.close_gate("commit-graph", "after")
        order = s.order()
        s.reached()
        s.server.kill()
        order.communicate(timeout=60)
        s.open_gate()
        [job] = [j for j in s.jobs() if j != "1-7"]
        done = work / job / "done"
        wait(done.exists, why=s.state)
        assert sorted(p.name for p in strange.iterdir()) == ["job.json"], "it was touched"
        # And a result that says nothing to the next server: the work is done again.
        done.write_text(json.dumps({**json.loads(done.read_text()), "format": 99}))
        s.start()
        s.wait_until_packed()
        assert {e["fields"]["job"] for e in s.heard("gave up work that this server cannot use", 2)} == {"1-7", job}
        assert s.maintain()["result"] == "done"
        s.check_all()


def another_program():
    """The worker of another version ends when the server says so, and a service manager starts the new one."""
    program = accounts.BINARY.read_bytes()
    version = json.loads(subprocess.run([str(accounts.BINARY), "version", "--json"], capture_output=True, check=True).stdout)["version"].encode()
    assert program.count(version), version
    with shop() as s:
        old = copy_program(accounts.BINARY, s.top / "old")
        Path(old).write_bytes(program.replace(version, version[:-1] + (b"8" if version[-1:] != b"8" else b"7")))
        s.pushes()
        worker = Worker(s, program=old)
        worker.wait_for("stopped, because it is not needed here any more")
        assert worker.process.wait(30) == 0
        # One that has a job first does that, and the server takes it: the format is the same.
        s.server.stop()
        s.start()
        s.check_all() if (s.data / "work").exists() else None
        return version.decode()


# --- What happens to a repository meanwhile ---


def changed_meanwhile():
    def renamed(s, order):
        s.ask("bob", "PATCH", "repos/bob/tool", {"name": "device"})
        s.open_gate()
        assert s.result(order)["result"] == "done"
        s.check_all()

    def forked(s, order):
        fork = s.ask("ada", "POST", "repos/bob/tool/forks", {"name": "second"}, 202)["id"]
        s.open_gate()
        assert s.result(order)["result"] in ("done", "postponed")
        s.wait_until_packed()
        s.check_all()
        assert s.check(fork) == s.refs(s.id)

    def deleted_and_restored(s, order):
        s.ask("bob", "DELETE", "repos/bob/tool", want=204)
        s.open_gate()
        order.communicate(timeout=120)
        status, text, _ = s.raw("POST", f"/api/blood-source/v1/deleted-repositories/{s.id}/undelete", "{}", Authorization="token " + s.tokens["bob"], Content_Type="application/json")
        assert status == 200, (status, text)
        assert s.maintain("--full")["result"] == "done"
        s.wait_until_packed()
        s.check_all()

    def purged(s, order):
        s.ask("bob", "DELETE", "repos/bob/tool", want=204)
        where = s.directory(s.id)
        s.server.stop()
        order.communicate(timeout=60)
        with contextlib.closing(sqlite3.connect(s.data / "blood-source.db", isolation_level=None)) as db:
            db.execute("UPDATE repositories SET purge_after = 1 WHERE id = ?", (s.id,))
            db.execute("UPDATE schedules SET next_at = 0 WHERE kind = 'cleanup'")
        s.start()
        wait(lambda: not where.exists(), why=s.state)
        s.open_gate()
        s.wait_until_packed()
        assert not where.exists(), "it came back"

    def packed_by_somebody_else(s, order):
        where = s.directory(s.id)
        s.git(None, f"--git-dir={where}", "repack", "-q", "-a", "-d")
        s.open_gate()
        said = s.result(order)
        # Git often makes the very same pack out of the same objects. Then it fits.
        assert said["result"] == "done" or "not those that were there before" in said["reason"], said
        assert s.maintain("--full")["result"] == "done"
        s.check_all()

    def needed_again(s, order):
        """A push makes a ref for a commit that nothing led to when the work began."""
        s.git(None, f"--git-dir={s.directory(s.id)}", "cat-file", "-e", s.old)
        s.git("bob", "push", "-q", s.url("bob/tool", "bob", "http"), f"{s.old}:refs/heads/again", cwd=s.here)
        s.confirmed["refs/heads/again"] = s.old
        s.open_gate()
        assert s.result(order)["result"] in ("done", "postponed")
        s.check_all()

    def backed_up(s, order):
        to = s.top / "backups"
        to.mkdir()
        done = subprocess.run([str(s.program()), "backup", str(to), "--json", "--data", str(s.data)], capture_output=True, encoding="utf-8", timeout=120)
        assert done.returncode == 0, done.stderr
        made = json.loads(done.stdout)
        assert not made["damaged"]
        assert not list(to.rglob("work")) and not list(to.rglob("worker.lock")), "the work is in the backup"
        s.open_gate()
        assert s.result(order)["result"] == "done"
        subprocess.run([str(s.program()), "backup", "verify", made["path"]], check=True, capture_output=True)
        s.check_all()

    def one(what, format):
        with shop(format=format, people=("ada", "bob")) as s:
            s.pushes()
            s.old = s.push("old")
            s.git("bob", "push", "-q", s.url("bob/tool", "bob", "http"), ":refs/heads/old", cwd=s.here)
            del s.confirmed["refs/heads/old"]
            s.serve_worker()
            s.close_gate("multi-pack-index")
            order = s.order("--full")
            s.reached()
            what(s, order)
        return what.__name__.replace("_", " ")

    cases = (renamed, forked, deleted_and_restored, purged, packed_by_somebody_else, needed_again, backed_up)
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        return ", ".join(pool.map(one, cases, (FORMATS[n % 2] for n in range(len(cases)))))


# --- At random ---


def hammered():
    """Server, worker and Git are killed at random while people push and clone and the repository is packed."""
    with shop(format=random.choice(FORMATS)) as s:
        s.serve_worker()
        stop, counts, failed = threading.Event(), collections.Counter(), []
        lock = threading.Lock()

        def url():
            return s.url("bob/tool", "bob", "http")

        def started():
            """`maintenance run` holds the data directory if it began while no server was there."""
            try:
                return s.start()
            except AssertionError as e:
                assert "is in use by process" in str(e), e
                return None

        def push(who):
            here = s.work / f"push-{who}"
            s.git(None, "init", "-q", "-b", "main", f"--object-format={s.format(s.id)}", here)
            n = 0
            while not stop.is_set():
                n += 1
                head = s.commit(here, f"{who} {n}", 2000)
                done = s.git("bob", "push", "-q", "--force", url(), f"HEAD:refs/heads/{who}", cwd=here, ok=None)
                if done.returncode == 0:
                    counts["pushes"] += 1
                    with lock:
                        s.confirmed[f"refs/heads/{who}"] = head
                else:
                    counts["pushes cut"] += 1
                    # It may have been taken all the same. The next one that is confirmed says what is true.
                    with lock:
                        s.confirmed.pop(f"refs/heads/{who}", None)
                if n % 7 == 0:
                    s.git(None, "commit", "-q", "--amend", "--allow-empty", "-m", "another", cwd=here)

        def clone(who):
            while not stop.is_set():
                to = s.work / f"clone-{who}"
                shutil.rmtree(to, ignore_errors=True)
                done = s.git("bob", "clone", "-q", "--bare", url(), to, ok=None)
                if done.returncode == 0:
                    s.git(None, "-C", to, "fsck", "--full", "--strict", "--no-dangling")
                counts["clones" if done.returncode == 0 else "clones cut"] += 1

        def pack():
            while not stop.is_set():
                out, _ = s.order(*random.choice(([], ["--full"]))).communicate(timeout=120)
                counts["packed" if '"done"' in out else "not packed"] += 1

        def guarded(what, *words):
            try:
                what(*words)
            except BaseException as e:
                failed.append(e)
                stop.set()

        threads = [threading.Thread(target=guarded, args=a) for a in ((push, "a"), (push, "b"), (clone, "c"), (pack,))]
        for t in threads:
            t.start()
        until = time.monotonic() + SECONDS
        try:
            while (time.monotonic() < until or counts["kills"] < 6 or counts["packed"] < 3) and not stop.is_set():
                assert time.monotonic() < until + 120, counts
                stop.wait(random.random() * 2.5)
                victim = random.choice(("server", "worker", "worker", "git"))
                if victim == "server":
                    s.server.kill()
                    wait(started, why=s.state)
                elif victim == "worker":
                    s.worker.kill()
                    s.serve_worker()
                else:
                    for pid in processes(s)[:1]:
                        with contextlib.suppress(ProcessLookupError):
                            os.kill(pid, signal.SIGKILL)
                counts["kills"] += 1
        finally:
            stop.set()
            for t in threads:
                t.join(120)
        if failed:
            raise failed[0]
        s.wait_until_packed()
        wait(lambda: s.maintain("--full")["result"] == "done", 90, s.state)
        s.push()
        # A push whose Git was killed leaves its quarantine, which goes at the next start. Outside of that nothing may be left.
        objects = s.directory(s.id) / "objects"
        left = [p for p in objects.rglob("*.keep") if not p.relative_to(objects).parts[0].startswith("tmp_objdir-")]
        assert not left, left
        assert s.server.stop() == 0
        s.start()
        s.check_all()
        assert not list(objects.glob("tmp_objdir-*")), "the start did not clear it"
        return ", ".join(f"{n} {what}" for what, n in sorted(counts.items()))


def killed_while_it_comes_in():
    """The new packs are ready, and the server that brings them in is killed again and again."""
    with shop(format=random.choice(FORMATS)) as s:
        s.serve_worker()
        kills, rounds, until = 0, 0, time.monotonic() + SECONDS
        while time.monotonic() < until or kills < 5:
            assert time.monotonic() < until + 120, kills
            rounds += 1
            s.pushes(3)
            s.close_gate("commit-graph", "after")
            order = s.order(*(["--full"] if rounds % 2 else []))
            s.reached()
            job = s.data / "work" / s.jobs()[0]
            s.server.kill()
            order.communicate(timeout=60)
            s.open_gate()
            wait((job / "done").exists, why=s.state)
            # From here a server only links, syncs and deletes files.
            made = s.commands("for-each-ref")
            while job.exists():
                s.start()
                time.sleep(random.random() * 0.8)
                if job.exists():
                    s.server.kill()
                    kills += 1
                    s.check_refs()
                else:
                    break
            assert s.commands("for-each-ref") == made, "the packs were made again"
            s.check_all()
        return f"{kills} kills in {rounds} rounds"


def data_in_another_place():
    """The data is moved away and a copy put in its place, as after a backup. The worker does not go on there with its old lock."""
    with shop() as s:
        s.pushes()
        first = s.serve_worker()
        assert s.server.stop() == 0
        s.data.rename(s.top / "moved-away")
        shutil.copytree(s.top / "moved-away", s.data, symlinks=True)
        first.wait_for("another data directory is in the place of the one this worker began with")
        assert first.process.wait(30) == 0
        # What a service manager does then.
        second = s.serve_worker()
        s.start()
        assert s.maintain("--full")["result"] == "done"
        assert s.present()["pid"] == second.process.pid and not s.server_said("started a worker")
        s.check_all()


def without_a_server():
    """`maintenance run` alone does the same, and takes over a job that a server began."""
    with shop() as s:
        s.pushes()
        s.serve_worker()
        s.close_gate("pack-objects")
        order = s.order("--full")
        s.reached()
        s.server.kill()
        s.worker.kill()
        order.communicate(timeout=60)
        s.open_gate()
        assert s.maintain("--full")["result"] == "done"
        assert len(s.packs()) == 1
        s.check_refs()
        s.start()
        s.check_all()


def a_full_disk():
    """In a process of its own, because it needs a namespace in which it may mount."""
    done = subprocess.run([sys.executable, Path(__file__).with_name("full_disk.py"), accounts.BINARY], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", timeout=600)
    assert done.returncode == 0, done.stdout[-6000:]
    return "\n" + done.stdout.rstrip()


TESTS = [the_server_starts_one_and_ends_it, only_one_works, a_service_takes_over_from_a_child, a_restart_repeats_nothing, killed_at_each_stage,
         a_job_that_always_ends_its_worker, other_versions, another_program, changed_meanwhile, hammered, killed_while_it_comes_in, data_in_another_place, without_a_server, a_full_disk]


def run(test):
    began = time.monotonic()
    try:
        note = test()
    except BaseException:
        return False, f"FAILED  {test.__name__}\n{traceback.format_exc()}"
    return True, f"ok      {test.__name__} ({time.monotonic() - began:.0f} s){': ' + note if note else ''}"


def main():
    if len(sys.argv) > 1:
        accounts.BINARY = Path(sys.argv[1]).resolve()
    if not accounts.BINARY.is_file():
        sys.exit(__doc__)
    random.seed(SEED)
    tests = [t for t in TESTS if len(sys.argv) < 3 or any(word in t.__name__ for word in sys.argv[2:])]
    print(f"seed {SEED}, about {SECONDS:g} seconds for each random test", flush=True)
    failed = not tests
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        for job in concurrent.futures.as_completed([pool.submit(run, t) for t in tests]):
            ok, text = job.result()
            print(text, flush=True)
            failed = failed or not ok
    if failed:
        sys.exit(f"FAILED. Repeat with BLOOD_SOURCE_TEST_SEED={SEED}")


if __name__ == "__main__":
    main()
