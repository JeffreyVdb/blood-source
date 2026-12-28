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
from programs import write_program  # noqa: E402

SECONDS = float(os.environ.get("BLOOD_SOURCE_TEST_SECONDS", "20"))
SEED = int(os.environ.get("BLOOD_SOURCE_TEST_SEED", random.randrange(1 << 32)))
CI = bool(os.environ.get("CI"))
# Only the cases of a test with this in their name.
ONLY = os.environ.get("BLOOD_SOURCE_TEST_ONLY", "")

# The commands that a worker runs for a job, in their order. A gate is one of them, and a side.
STAGES = ("for-each-ref", "pack-objects", "multi-pack-index", "commit-graph")
# Commands of the server itself in a repository, for the gates that `Shop.shut` closes. Of several words the last one counts,
# and `commit` is how it writes one: `hash-object -t commit`.
OWN = ("for-each-ref", "update-ref", "fetch", "merge-tree", "hash-object", "commit", "mktag", "rev-list", "merge-base", "commit-graph")
BETWEEN = """#!/bin/sh
# Only what works in <data>/work is looked at, and what the server does in a repository while a gate for that is shut.
side() {{
    for gate in {top}/$gates; do
        read -r when what where 2> /dev/null < "$gate" || continue
        if [ "$when" = "$1" ] && case "|$what| $all" in *"|$word|"*" "*"$where"*) ;; *) false ;; esac; then
            echo $$ > "$gate.by.$$" && mv "$gate.by.$$" "{top}/reached${{gate#{top}/gate}}"
            while [ -e "$gate" ]; do sleep 0.02; done
        fi
    done
}}
all="$*"
case "$all" in
    *"--git-dir={data}/work/"*) gates=gate words="{stages}" ;;
    *"--git-dir={data}/repositories/"*)
        ls {top}/gate-* > /dev/null 2>&1 || exec {git} "$@"
        gates="gate-*" words="{own}" ;;
    *) exec {git} "$@" ;;
esac
word=
for w in $words; do case " $* " in *" $w "*) word=$w ;; esac; done
[ "$gates" = gate ] && echo "$word" >> {top}/commands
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
        write_program(between, BETWEEN.format(top=self.top, data=self.data, git=shutil.which("git"), stages=" ".join(STAGES), own=" ".join(OWN)))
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
        return subprocess.Popen([str(self.program()), "maintenance", "run", name, *words, "--json", "--data", str(self.data), "--config", str(self.config)], env={"PATH": os.environ["PATH"]},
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

    def shut(self, name, stage, side="after", repository=None):
        """A gate for what the server itself does, in this repository or in any. Several can be shut."""
        where = f"--git-dir={self.directory(repository)}" if repository else ""
        (self.top / f"reached-{name}").unlink(missing_ok=True)
        (self.top / f"{name}.new").write_text(f"{side} {stage} {where}\n")
        (self.top / f"{name}.new").rename(self.top / f"gate-{name}")

    def is_at(self, name):
        return (self.top / f"reached-{name}").exists()

    def wait_at(self, name):
        wait(lambda: self.is_at(name), why=lambda: f"the gate {name}. {self.state()}")

    def let_through(self, *names):
        for name in names:
            (self.top / f"gate-{name}").unlink(missing_ok=True)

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
        worked = [json.loads(line) for line in log.read_text().splitlines(keepends=True) if line.startswith("{") and line.endswith("\n")] if log.exists() else []
        return f"jobs {self.jobs()}, server {short(said[-8:])}, worker {short(worked[-8:])}"

    def packs(self, repository=None):
        return sorted(p.stem for p in (self.directory(repository or self.id) / "objects/pack").glob("pack-*.pack"))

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
        # After a start the server does by itself what is due.
        self.wait_until_packed()
        refs = self.check(self.id)
        for name, target in self.confirmed.items():
            assert refs.get(name) == target, f"{name} is {refs.get(name)}, and {target} was confirmed"
        # The server can also have begun with something since then: a moment after its start, or after a push.
        work = self.data / "work"
        wait(lambda: not [p for p in work.iterdir() if p.is_dir()], 120, lambda: f"an empty directory of the work: {sorted(p.name for p in work.iterdir())}. {self.state()}")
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
        assert {"none": "none now", "server": "started by the server", "service": "running as its own service"}[whose] in words, words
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
        self.let_through(*(p.name[5:] for p in self.top.glob("gate-*")))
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
            print(s.state(), s.server.state() if s.server else "", flush=True)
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


def packing_everything_holds_up_no_search():
    """`pack-all` waits for the worker, for hours with many repositories. Somebody who asks for a look has the answer meanwhile."""
    with shop() as s:
        s.pushes()
        everything = {"Authorization": "token " + s.tokens["bob"]}
        s.close_gate("pack-objects")
        assert s.raw("POST", "/api/blood-source/v1/admin/schedules/pack-all/run", **everything)[0] in (200, 202)
        s.reached()
        address = "/api/blood-source/v1/repos/bob/tool/large-files/history"
        assert s.raw("POST", address, **everything)[0] == 202
        wait(lambda: (h := json.loads(s.raw("GET", address, **everything)[1]))["ended_at"] and not h["looking"], why=lambda: f"the end of the look. {s.state()}")
        assert s.query("SELECT state FROM tasks WHERE kind = 'pack-all'") == [("running",)]
        s.open_gate()
        wait(lambda: s.query("SELECT last_result FROM schedules WHERE kind = 'pack-all'") == [("done",)], why=lambda: f"the end of pack-all. {s.state()}")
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
        old = s.top / "old"
        write_program(old, program.replace(version, version[:-1] + (b"8" if version[-1:] != b"8" else b"7")))
        s.pushes()
        worker = Worker(s, program=old)
        worker.wait_for("stopped, because it is not needed here any more")
        assert worker.process.wait(30) == 0
        # One that has a job first does that, and the server takes it: the format is the same.
        s.server.stop()
        s.start()
        s.check_all()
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
        assert said["result"] == "done" or said["result"] == "postponed" and "not those that were there before" in said["reason"], said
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


# --- What may be deleted ---


def settle(s, *names):
    """Starts a worker, and waits until everything is done that the server does by itself with a new repository."""
    s.serve_worker()
    for name in names or ("bob/tool",):
        assert s.result(s.order("--full", name=name))["result"] == "done"


def lay_old(s, repository, source, commit):
    """Puts `commit` into the repository, from the one at `source`, as something that nothing has led to for 40 days."""
    where = s.directory(repository)
    before = set((where / "objects/pack").iterdir())
    s.git(None, f"--git-dir={where}", "-c", "fetch.unpackLimit=1", "fetch", "-q", "--no-auto-maintenance", "--no-tags", "--no-write-fetch-head", source, commit)
    fresh = set((where / "objects/pack").iterdir()) - before
    assert fresh, "it was there already"
    for p in fresh:
        os.utime(p, (time.time() - 40 * 86400,) * 2)
    return next(p.stem for p in fresh if p.suffix == ".pack")


def lay_new(s):
    """The same with a commit that is nowhere else. Answers it and its pack."""
    other = s.make("other", format=s.format(s.id))
    s.git(None, "fetch", "-q", s.here, "HEAD", cwd=other)
    s.git(None, "reset", "-q", "--hard", "FETCH_HEAD", cwd=other)
    commit = s.commit(other, "old", 3000)
    return commit, lay_old(s, s.id, other, commit)


def is_whole(s, repository):
    done = s.git(None, f"--git-dir={s.directory(repository)}", "fsck", "--full", "--strict", "--no-dangling", ok=None)
    assert done.returncode == 0, f"objects are missing: {done.stdout[-800:]}{done.stderr[-800:]}"


def with_a_fork(s):
    """A fork of `ada`, and in it two commits on a branch that the base does not have."""
    s.fork = s.ask("ada", "POST", "repos/bob/tool/forks", {}, 202)["id"]
    there = s.work / "ada"
    s.git("ada", "clone", "-q", s.url("ada/tool", "ada", "http"), there)
    s.git(None, "checkout", "-q", "-b", "topic", cwd=there)
    s.there, s.first, s.second = there, other(s, there, "first"), other(s, there, "second")


def other(s, there, name):
    """A commit with a file that the base does not have, so that both go together."""
    (there / name).write_bytes(os.urandom(3000))
    s.git(None, "add", "-A", cwd=there)
    s.git(None, "commit", "-q", "-m", name, cwd=there)
    return s.git(None, "rev-parse", "HEAD", cwd=there).stdout.strip()


def push_topic(s, commit):
    s.git("ada", "push", "-q", s.url("ada/tool", "ada", "http"), f"{commit}:refs/heads/topic", cwd=s.there)


def propose(s):
    return s.ask("ada", "POST", "repos/bob/tool/pulls", {"title": "one", "head": "ada:topic", "base": "main"}, 201)["number"]


def nothing_goes_under_an_operation():
    """Whatever makes objects or a ref outside of a push stops between the two, or just before the ref. A whole pack
    that would delete what it counts on has to wait, also if it has looked at the refs already."""

    def opening(s):
        push_topic(s, s.first)
        lay_old(s, s.id, s.there, s.first)
        return "bob/tool", "update-ref", "before", lambda: propose(s)

    def following(s):
        push_topic(s, s.first)
        propose(s)
        lay_old(s, s.id, s.there, s.second)

        def act():
            push_topic(s, s.second)
            # Not by asking for it: that brings the commits as well, and two at once leave no place for a third long command.
            wait(lambda: s.query("SELECT head_commit FROM merge_requests") == [(s.second,)], why="the new head")

        return "bob/tool", "fetch", "after", act

    def restoring(s):
        s.ask("bob", "PUT", "repos/bob/tool/collaborators/ada", {"permission": "write"}, 204)
        push_topic(s, s.first)
        n = propose(s)
        s.git("ada", "push", "-q", s.url("ada/tool", "ada", "http"), ":refs/heads/topic", cwd=s.there)
        # The fork forgets the commit, and has it as something old.
        where = s.directory(s.fork)
        for line in s.git(None, f"--git-dir={where}", "for-each-ref", "--format=%(refname)", "refs/blood-source/kept/").stdout.split():
            s.git(None, f"--git-dir={where}", "update-ref", "-d", line)
        s.git(None, f"--git-dir={where}", "repack", "-q", "-a", "-d")
        s.git(None, f"--git-dir={where}", "prune", "--expire=now")
        lay_old(s, s.fork, s.there, s.first)
        path = f"/api/blood-source/v1/repos/bob/tool/pulls/{n}/branch"

        def act():
            status, text, _ = s.raw("POST", path, Authorization="token " + s.tokens["ada"])
            assert status < 300, (status, text, s.state(), s.server.problems())

        # Whatever it looks with, whether the fork still has it.
        return "ada/tool", "rev-list|merge-base", "after", act

    def updating(s):
        push_topic(s, s.first)
        n = propose(s)
        head = s.push()
        lay_old(s, s.fork, s.here, head)
        return "ada/tool", "fetch", "after", lambda: s.ask("ada", "POST", f"repos/bob/tool/pulls/{n}/update", want=200)

    def merging(s):
        push_topic(s, s.first)
        n = propose(s)
        return "bob/tool", "commit", "after", lambda: s.ask("bob", "POST", f"repos/bob/tool/pulls/{n}/merge", {"Do": "merge"}, 200)

    def editing(s):
        return "bob/tool", "commit", "after", lambda: s.ask("bob", "POST", "repos/bob/tool/contents/new", {"content": "eA==", "branch": "main"}, 201)

    def tagging(s):
        return "bob/tool", "mktag", "after", lambda: s.ask("bob", "POST", "repos/bob/tool/tags", {"tag_name": "v1", "target": "main", "message": "one"}, 201)

    def syncing(s):
        head = s.push()
        lay_old(s, s.fork, s.here, head)
        return "ada/tool", "fetch", "after", lambda: s.ask("ada", "POST", "repos/ada/tool/sync_fork", None, 204)

    def one(what, format):
        with shop(format=format, people=("bob", "ada")) as s, concurrent.futures.ThreadPoolExecutor(1) as pool:
            with_a_fork(s)
            settle(s, "bob/tool", "ada/tool")
            s.pushes(4)
            name, word, side, act = what(s)
            repository = s.id if name == "bob/tool" else s.fork
            old = set(s.packs(repository))
            # The work is done, and the server looks at the refs for the first time.
            s.close_gate("commit-graph", "after")
            order = s.order("--full", name=name)
            s.reached()
            s.shut("act", word, side, repository)
            acting = pool.submit(act)
            wait(lambda: s.is_at("act") or acting.done(), why=lambda: f"{what.__name__}. {s.state()}")
            assert s.is_at("act"), (what.__name__, "it never ran", word, acting.result())
            s.shut("first", "for-each-ref", repository=repository)
            s.open_gate()
            s.wait_at("first")
            # It has looked for the second time, and would delete next.
            s.shut("last", "for-each-ref", repository=repository)
            s.let_through("first")
            # A server that waits never comes there, and there is nothing to see of that. So this has a limit: on a machine
            # that is slower than that the test sees less, and still finds nothing wrong.
            with contextlib.suppress(AssertionError):
                wait(lambda: s.is_at("last") or order.poll() is not None, 3)
            waited = not s.is_at("last") and order.poll() is None
            s.let_through("act")
            if not waited:
                # The ref is made between the look and the end of the old packs.
                with contextlib.suppress(concurrent.futures.TimeoutError):
                    acting.exception(3)
            s.let_through("last")
            said = s.result(order)
            acting.result(60)
            is_whole(s, repository)
            assert waited, f"it did not wait for {what.__name__}"
            assert said["result"] in ("done", "postponed"), said
            s.wait_until_packed()
            assert s.maintain("--full")["result"] == "done"
            assert not old & set(s.packs(repository)) or name != "bob/tool"
            for r in (s.id, s.fork):
                # In one of them the test itself has deleted what the server keeps.
                if what is not restoring or r != s.fork:
                    s.check(r)
                s.pulls(r)
        return what.__name__

    cases = [c for c in (opening, following, restoring, updating, merging, editing, tagging, syncing) if ONLY in c.__name__]
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        return ", ".join(pool.map(one, cases, (FORMATS[n % 2] for n in range(len(cases)))))


def named_by_the_database_only():
    """The server ends after the database has a new merge request, and before Git has its refs. All that leads to its head then
    is a ref with a date. A whole pack drops those after 30 days, and must not lose the head."""

    def offline(s):
        done = s.result(s.order("--full"))
        assert done["result"] == "done", done

    def after_a_start(s):
        """Whatever comes first: the maintenance that is due, or the look at the merge requests."""
        with contextlib.closing(sqlite3.connect(s.data / "blood-source.db", isolation_level=None)) as db:
            db.execute("UPDATE maintenance SET last_full_at = 1, last_repack_at = 1, pushes_since = 1")
        s.start()
        s.heard("packed a repository as a whole")

    def one(case):
        pack, format = case
        with shop(format=format, people=("bob", "ada")) as s, concurrent.futures.ThreadPoolExecutor(1) as pool:
            with_a_fork(s)
            settle(s, "bob/tool", "ada/tool")
            push_topic(s, s.first)
            head, where = s.first, s.directory(s.id)
            s.shut("kept", "update-ref", "after", s.id)
            acting = pool.submit(propose, s)
            s.wait_at("kept")
            s.shut("refs", "update-ref", "before", s.id)
            s.let_through("kept")
            s.wait_at("refs")
            assert (head,) in s.query("SELECT head_commit FROM merge_requests"), "the database does not have it yet"
            s.server.kill()
            # The Git at the gate would go on by itself.
            with contextlib.suppress(ProcessLookupError):
                os.kill(int((s.top / "reached-refs").read_text()), signal.SIGKILL)
            s.let_through("refs")
            assert acting.exception(60)
            wait(lambda: not processes(s), why=lambda: processes(s))

            def leading():
                lines = s.git(None, f"--git-dir={where}", "for-each-ref", "--format=%(objectname) %(refname)").stdout.splitlines()
                return [name for target, name in (line.split(" ") for line in lines) if target == head]

            # Forty days go by.
            [kept] = leading()
            assert kept.startswith("refs/blood-source/kept/"), kept
            at, rest = kept.rsplit("/", 1)[1].split("-", 1)
            s.git(None, f"--git-dir={where}", "update-ref", f"refs/blood-source/kept/{int(at) - 40 * 86400_000}-{rest}", head)
            s.git(None, f"--git-dir={where}", "update-ref", "-d", kept)
            long_ago = (time.time() - 40 * 86400,) * 2
            for path in (where / "objects").rglob("*"):
                if path.is_file():
                    os.utime(path, long_ago)
            pack(s)
            s.git(None, f"--git-dir={where}", "rev-list", "--objects", "--quiet", head)
            if s.server.process.poll() is not None:
                s.start()
            wait(lambda: len(leading()) >= 2, why=lambda: f"the refs of the merge request. {leading()}")
            assert s.maintain("--full")["result"] == "done"
            s.check_all()
            s.pulls(s.id)
        return pack.__name__.replace("_", " ")

    cases = [c for c in (offline, after_a_start) if ONLY in c.__name__]
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        return ", ".join(all_of(pool, one, [(c, FORMATS[n % 2]) for n, c in enumerate(cases)]))


def a_run_that_waits():
    """No ref leads to the commit of a run any more, and no runner has come yet. Once the run is over, the commit may go."""
    with shop() as s:
        s.server.stop()
        with contextlib.closing(sqlite3.connect(s.data / "blood-source.db", isolation_level=None)) as db:
            db.execute("UPDATE repositories SET has_actions = 1")
        s.start()
        before = s.git(None, "rev-parse", "HEAD", cwd=s.here).stdout.strip()
        (s.here / ".forgejo/workflows").mkdir(parents=True)
        (s.here / ".forgejo/workflows/ci.yml").write_text("on: push\njobs:\n  a: {runs-on: nobody, steps: [{run: make}]}\n")
        commit = s.push("side")
        wait(lambda: s.query("SELECT commit_id FROM runs WHERE state = 'waiting'") == [(commit,)], why=lambda: s.query("SELECT commit_id, state, mistake FROM runs"))
        s.git(None, "reset", "-q", "--hard", before, cwd=s.here)
        s.push("side", force=True)
        settle(s, "bob/tool")
        where = s.directory(s.id)

        def forty_days_go_by():
            s.server.stop()
            for line in s.git(None, f"--git-dir={where}", "for-each-ref", "--format=%(objectname) %(refname)", "refs/blood-source/kept/").stdout.splitlines():
                target, name = line.split(" ")
                at, rest = name.rsplit("/", 1)[1].split("-", 1)
                s.git(None, f"--git-dir={where}", "update-ref", f"refs/blood-source/kept/{int(at) - 40 * 86400_000}-{rest}", target)
                s.git(None, f"--git-dir={where}", "update-ref", "-d", name)
            shutil.rmtree(where / "logs", ignore_errors=True)
            for path in (where / "objects").rglob("*"):
                if path.is_file():
                    os.utime(path, (time.time() - 40 * 86400,) * 2)

        def is_there():
            return s.git(None, f"--git-dir={where}", "rev-list", "--objects", "--quiet", commit, ok=None).returncode == 0

        forty_days_go_by()
        assert s.maintain("--full")["result"] == "done"
        assert is_there(), "the run has lost its commit"
        with contextlib.closing(sqlite3.connect(s.data / "blood-source.db", isolation_level=None)) as db:
            db.execute("UPDATE jobs SET state = 'done', result = 'cancelled'")
            db.execute("UPDATE runs SET state = 'done', result = 'cancelled'")
        forty_days_go_by()
        assert s.maintain("--full")["result"] == "done"
        assert not is_there(), "it is still there"
        s.check_refs()


def an_old_result():
    """The packs are ready, and the server is away for a while. What was true when the work began may not be true any more."""

    def ready(s):
        settle(s)
        s.pushes()
        s.old, s.pack = lay_new(s)
        s.close_gate("commit-graph", "after")
        order = s.order("--full")
        s.reached()
        s.server.kill()
        order.communicate(timeout=60)
        s.open_gate()
        job = s.data / "work" / s.jobs()[0]
        wait((job / "done").exists, why=s.state)

    def borrowed(s):
        """Somebody made a repository that borrows the objects of this one, and has a branch with one of them."""
        where = s.directory(s.id)
        key = "f0" * 16
        other = where.parents[1] / key[:2] / f"{key}.git"
        s.git(None, "init", "-q", "--bare", f"--object-format={s.kind}", other)
        (other / "objects/info/alternates").write_text(f"{where}/objects\n")
        s.git(None, f"--git-dir={other}", "update-ref", "refs/heads/main", s.old)
        s.start()
        s.wait_until_packed()
        s.git(None, f"--git-dir={other}", "fsck", "--full", "--strict", "--no-dangling")
        assert any("borrows objects" in str(e["fields"]) for e in s.heard("could not maintain a repository"))
        shutil.rmtree(other)

    def marked(s):
        """Somebody marked a pack: it has to stay."""
        pack = s.directory(s.id) / f"objects/pack/{s.pack}"
        pack.with_suffix(".keep").write_text("mine\n")
        s.start()
        s.wait_until_packed()
        assert pack.with_suffix(".pack").exists(), "it was deleted"
        s.git(None, f"--git-dir={s.directory(s.id)}", "cat-file", "-e", f"{s.old}^{{tree}}")
        # It stays the next time as well.
        assert s.maintain("--full")["result"] == "done" and pack.with_suffix(".pack").exists()
        pack.with_suffix(".keep").unlink()

    def one(what, format):
        with shop(format=format) as s:
            s.kind = format
            ready(s)
            what(s)
            assert s.maintain("--full")["result"] == "done"
            assert len(s.packs()) == 1, s.packs()
            s.check_all()
        return what.__name__

    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        return ", ".join(pool.map(one, [c for c in (borrowed, marked) if ONLY in c.__name__], FORMATS))


def a_damaged_result():
    """The work is done, and somebody or a disk changes the result before the server takes it. Nothing is deleted for that."""

    def files(s, job):
        """The largest new pack of the result: its path without an ending."""
        [*names] = json.loads((job / "done").read_text())["packed"]["new"]
        return max((job / "git/objects/pack" / name for name in names), key=lambda p: p.with_suffix(".pack").stat().st_size)

    def foreign(s):
        """A pack without a fault, of another repository. Its path without an ending."""
        there = s.make("foreign", format=s.kind)
        s.commit(there, "foreign", 3000)
        s.git(None, "repack", "-q", "-a", "-d", cwd=there)
        [pack] = (there / ".git/objects/pack").glob("*.pack")
        return pack.with_suffix("")

    def put(source, target):
        target.unlink(missing_ok=True)
        shutil.copyfile(source, target)

    def missing_pack(s, job):
        for path in files(s, job).parent.glob(files(s, job).name + ".*"):
            path.unlink()

    def missing_index(s, job):
        files(s, job).with_suffix(".idx").unlink()

    def shortened_pack(s, job):
        path = files(s, job).with_suffix(".pack")
        whole = path.read_bytes()
        path.unlink()
        path.write_bytes(whole[: len(whole) // 2])

    def exchanged_pack(s, job):
        """Pack and index fit each other, and lack what is needed."""
        other = foreign(s)
        for ending in (".pack", ".idx", ".rev"):
            put(other.with_suffix(ending), files(s, job).with_suffix(ending))

    def renamed_pack(s, job):
        """The same, and the result says so."""
        other, done = foreign(s), json.loads((job / "done").read_text())
        for ending in (".pack", ".idx", ".rev"):
            put(other.with_suffix(ending), (job / "git/objects/pack" / other.name).with_suffix(ending))
        done["packed"]["new"] = [other.name]
        (job / "done").write_text(json.dumps(done))

    def exchanged_index(s, job):
        put(foreign(s).with_suffix(".idx"), files(s, job).with_suffix(".idx"))

    def linked_pack(s, job):
        path = files(s, job).with_suffix(".pack")
        path.rename(s.top / "elsewhere.pack")
        path.symlink_to(s.top / "elsewhere.pack")

    def linked_directory(s, job):
        """The directory of the packs is another one, with the same in it."""
        (job / "git/objects/pack").rename(s.top / "elsewhere")
        (job / "git/objects/pack").symlink_to(s.top / "elsewhere")

    def changed_tips(s, job):
        """A push needs again what was left out, and the job says that this was known."""
        s.git("bob", "push", "-q", s.url("bob/tool", "bob", "http"), f"{s.old}:refs/heads/again", cwd=s.work / "other")
        s.confirmed["refs/heads/again"] = s.old
        with (job / "tips").open("a") as f:
            f.write(f"{s.old}\n")

    def changed_refs(s, job):
        """The worker sees one ref, to the first commit, and all else is old."""
        first = s.git(None, "rev-list", "--max-parents=0", "HEAD", cwd=s.here).stdout.strip()
        (job / "git/packed-refs").write_text(f"{first} refs/held/1000000000001\n")

    def damaged_list(s, job):
        path = job / "git/objects/pack/multi-pack-index"
        whole = bytearray(path.read_bytes())
        whole[len(whole) // 2] ^= 255
        path.unlink()
        path.write_bytes(whole)

    def damaged_graph(s, job):
        [path] = (job / "git/objects/info/commit-graphs").glob("graph-*.graph")
        whole = bytearray(path.read_bytes())
        whole[-40] ^= 255
        path.unlink()
        path.write_bytes(whole)

    def said_to_stay(s, job):
        """The result says that the packs which go stay as well, so whatever they have would be there."""
        done = json.loads((job / "done").read_text())
        done["packed"]["stay"] += done["packed"]["old"]
        (job / "done").write_text(json.dumps(done))
        renamed_pack(s, job)

    def one(case):
        (change, *words), format = case
        with shop(format=format) as s:
            s.kind = format
            settle(s)
            s.pushes()
            s.old, _ = lay_new(s)
            early = change in (changed_tips, changed_refs)
            if change is changed_refs:
                # Young objects stay in any case.
                for path in (s.directory(s.id) / "objects/pack").iterdir():
                    os.utime(path, (time.time() - 40 * 86400,) * 2)
            s.close_gate(*(("for-each-ref", "before") if change is changed_refs else ("commit-graph", "after")))
            order = s.order(*words)
            s.reached()
            job = s.data / "work" / s.jobs()[0]
            if early:
                change(s, job)
            s.server.kill()
            order.communicate(timeout=60)
            s.open_gate()
            wait((job / "done").exists, why=s.state)
            if not early:
                change(s, job)
            before = s.packs()
            s.start()
            wait(lambda: not job.exists(), why=s.state)
            s.wait_until_packed()
            s.check_refs()
            assert set(before) <= set(s.packs()), "old packs were deleted"
            if change is not changed_tips:
                assert s.server_said("could not maintain a repository") or s.server_said("gave up work that this server cannot use"), s.state()
            assert s.maintain("--full")["result"] == "done"
            assert len(s.packs()) == 1, s.packs()
            assert not (s.directory(s.id) / "objects/from-work").exists(), "what was taken out of the job is still there"
            s.check_all()
        return " ".join([change.__name__.replace("_", " "), *words])

    everything = (missing_pack, missing_index, shortened_pack, exchanged_pack, renamed_pack, exchanged_index, linked_pack, linked_directory, changed_tips, changed_refs, damaged_list, damaged_graph)
    cases = [*((c, "--full") for c in everything), *((c,) for c in (missing_pack, exchanged_pack, renamed_pack, exchanged_index, said_to_stay))]
    cases = [c for c in cases if ONLY in c[0].__name__]
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        return ", ".join(all_of(pool, one, [(c, FORMATS[n % 2]) for n, c in enumerate(cases)]))


def all_of(pool, one, cases):
    """What `one` answers for each case. All of them run, and then every failure is told."""
    jobs = [pool.submit(one, c) for c in cases]
    concurrent.futures.wait(jobs)
    failed = [(c, j.exception()) for c, j in zip(cases, jobs, strict=True) if j.exception()]
    for case, e in failed:
        print(f"--- {case}", "".join(traceback.format_exception(e))[-1500:], flush=True)
    assert not failed, f"{len(failed)} of {len(cases)} cases failed"
    return [j.result() for j in jobs]


def no_way_into_the_repository():
    """What the worker reads are symbolic links, so that a repository it may only read stays as it is. What it made has no
    second name in `work` once it is in the repository."""
    with shop() as s:
        s.serve_worker()
        for words in ([], ["--full"]):
            s.pushes()
            s.commit(s.here, "loose", 100)
            where = s.directory(s.id) / "objects"
            s.close_gate("pack-objects")
            order = s.order(*words)
            s.reached()
            [job] = [s.data / "work" / name for name in s.jobs()]
            theirs = {(p.stat().st_dev, p.stat().st_ino) for p in where.rglob("*") if p.is_file()}
            files = [p for p in (job / "git").rglob("*") if p.is_file()]
            links = [p for p in files if p.is_symlink()]
            assert len(links) >= 5 and not [p for p in files if not p.is_symlink() and (p.stat().st_dev, p.stat().st_ino) in theirs], files
            s.open_gate()
            assert s.result(order)["result"] == "done"
            for p in where.rglob("*"):
                assert p.is_symlink() or not p.is_file() or p.stat().st_nlink == 1, f"{p} has another name"
        s.check_all()


def not_while_it_may_not():
    """While the worker packs, the maintenance of the repository gets left out: it ended the server too often. The result waits."""
    with shop() as s:
        settle(s)
        s.pushes()
        before = s.packs()
        s.close_gate("commit-graph", "after")
        order = s.order("--full")
        s.reached()
        with contextlib.closing(sqlite3.connect(s.data / "blood-source.db", isolation_level=None, timeout=20)) as db:
            db.execute("INSERT INTO careful_steps (name, subject, is_running, cut_short, at) VALUES ('maintenance', ?, 0, 9, 1) "
                       "ON CONFLICT (name, subject) DO UPDATE SET is_running = 0, cut_short = 9, at = 1", (s.id,))
        s.open_gate()
        said = s.result(order)
        assert said["result"] == "postponed" and "left out" in said["reason"], said
        assert s.packs() == before and len(s.jobs()) == 1, (s.packs(), s.jobs())
        assert s.query("SELECT cut_short FROM careful_steps WHERE name = 'maintenance'") == [(9,)], "it was forgotten"
        # Whoever asks for it now means it, and the packs are not made again.
        made = s.commands("for-each-ref")
        assert s.maintain("--full")["result"] == "done"
        assert s.commands("for-each-ref") == made and len(s.packs()) == 1
        s.check_all()


def brought_in_twice():
    """The server ends after it wrote down what was done, and before it deleted the job. The next one brings the same in again."""
    with shop() as s:
        settle(s)
        s.pushes(8)
        s.close_gate("commit-graph", "after")
        order = s.order("--full")
        s.reached()
        s.server.kill()
        order.communicate(timeout=60)
        s.open_gate()
        job = s.data / "work" / s.jobs()[0]
        wait((job / "done").exists, why=s.state)
        shutil.copytree(job, s.top / "job", symlinks=True)
        s.start()
        s.wait_until_packed()
        s.heard("packed a repository as a whole")
        s.pushes(3)
        since = "SELECT pushes_since FROM maintenance WHERE repository_id = ?"
        assert s.query(since, s.id) == [(3,)]
        s.server.kill()
        # As the disk was between the two steps.
        (s.top / "job").rename(job)
        s.start()
        s.wait_until_packed()
        assert s.query(since, s.id) == [(3,)], "pushes were counted twice"
        s.check_all()


def not_ours():
    """What somebody else put into the directory of the work stays there, and `doctor` names it."""
    with shop() as s:
        s.pushes()
        assert s.maintain()["result"] == "done"
        work = s.data / "work"
        s.server.stop()
        ours = ("7-1", "7-2.new", "8-1.gone")
        others = ("lost+found", "notes", "7-1.old", "a-1", "2026-12-28", "-7")
        for name in (*ours, *others):
            (work / name).mkdir()
            (work / name / "file").write_text("x")
        s.start()
        wait(lambda: not any((work / name).exists() for name in ours), why=lambda: sorted(p.name for p in work.iterdir()))
        assert s.maintain("--full")["result"] == "done"
        assert all((work / name / "file").exists() for name in others), sorted(p.name for p in work.iterdir())
        done = subprocess.run([str(s.program()), "doctor", "--json", "--data", str(s.data)], capture_output=True)
        [found] = [f for f in json.loads(done.stdout)["findings"] if f["check"] == "worker"]
        assert found["level"] == "note" and "lost+found" in found["what"], found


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
            assert time.monotonic() < until + 120, (kills, s.state())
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
            # The server verifies the graph in the repository after taking the files out of the job.
            # Alternate a kill there with a random one that can also hit the earlier linking and syncing.
            made = s.commands("for-each-ref")
            s.shut("verify", "commit-graph", random.choice(("before", "after")), s.id)
            s.start()
            if rounds % 2:
                s.wait_at("verify")
            else:
                time.sleep(random.random() * 0.8)
            assert job.exists(), s.state()
            s.server.kill()
            s.let_through("verify")
            kills += 1
            s.check_refs()
            # Keep the random kills during recovery. If a kill landed during backoff,
            # restart when maintenance is due. An earlier start sleeps until its next
            # one-minute scan, so repeated short runs would starve the same job.
            for _ in range(3):
                s.start()
                time.sleep(random.random() * 0.8)
                if not job.exists():
                    assert s.server.process.poll() is None, s.state()
                    break
                s.server.kill()
                kills += 1
                s.check_refs()
                resting = s.query("SELECT at FROM careful_steps WHERE name = 'maintenance' AND subject = ? AND is_running = 0", s.id)
                if resting:
                    wait(lambda: time.time_ns() // 1_000_000 >= resting[0][0], why=s.state)
                    break
            if s.server.process.poll() is not None:
                s.start()
            s.wait_until_packed()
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
        settle(s)
        s.pushes()
        s.close_gate("pack-objects")
        order = s.order("--full")
        s.reached()
        s.server.kill()
        order.communicate(timeout=60)
        at_gate = int((s.top / "reached").read_text())
        (s.top / "reached").unlink()
        s.worker.kill()
        # What comes after the job was made is not in it, and whoever gives an order now means that as well.
        lay_new(s)
        # The Git of the worker goes on without it. Two of them must not work at the same thing.
        order = s.order("--full")
        s.reached()
        assert not Path(f"/proc/{at_gate}").exists(), "the Git of the worker still runs beside the new one"
        s.open_gate()
        assert s.result(order)["result"] == "done"
        assert len(s.packs()) == 1
        s.check_refs()
        s.start()
        s.check_all()


def a_full_disk():
    """In a process of its own, because it needs a namespace in which it may mount."""
    done = subprocess.run([sys.executable, Path(__file__).with_name("full_disk.py"), accounts.BINARY], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", timeout=600)
    assert done.returncode == 0, done.stdout[-6000:]
    return "\n" + done.stdout.rstrip()


TESTS = [the_server_starts_one_and_ends_it, only_one_works, packing_everything_holds_up_no_search, a_service_takes_over_from_a_child,
         a_restart_repeats_nothing, killed_at_each_stage, a_job_that_always_ends_its_worker, other_versions,
         another_program, changed_meanwhile, nothing_goes_under_an_operation, named_by_the_database_only, a_run_that_waits,
         an_old_result, a_damaged_result, no_way_into_the_repository, not_while_it_may_not,
         brought_in_twice, not_ours, hammered, killed_while_it_comes_in, data_in_another_place,
         without_a_server, a_full_disk]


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
