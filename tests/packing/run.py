#!/usr/bin/env python3
"""Packing of repositories by the server, with the real binary: tests/packing/run.py [binary] [name...]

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
from ages import trust_the_clock  # noqa: E402
from git.world import FORMATS, PAUSED, World, processes  # noqa: E402
from programs import write_program  # noqa: E402
import stops  # noqa: E402

SECONDS = float(os.environ.get("BLOOD_SOURCE_TEST_SECONDS", "20"))
SEED = int(os.environ.get("BLOOD_SOURCE_TEST_SEED", random.randrange(1 << 32)))
CI = bool(os.environ.get("CI"))
# Only the cases of a test with this in their name.
ONLY = os.environ.get("BLOOD_SOURCE_TEST_ONLY", "")

# The commands that make new packs, in their order. A gate is one of them, and a side.
STAGES = ("for-each-ref", "pack-objects", "multi-pack-index", "commit-graph")
# Commands of the server itself in a repository, for the gates that `Shop.shut` closes.
# The last matching word counts. The server writes a commit with hash-object -t commit.
OWN = ("for-each-ref", "update-ref", "fetch", "merge-tree", "hash-object", "commit", "mktag", "rev-list", "merge-base", "commit-graph", "multi-pack-index")
BETWEEN = """#!/bin/sh
# Only what works in <data>/packing is looked at, and what the server does in a repository while a gate for that is shut.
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
    *"--git-dir={data}/packing/"*) gates=gate words="{stages}" ;;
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


class Shop(World):
    """A server with one person, a repository, and a gate in front of Git."""

    def __init__(self, top, format="sha1", people=("bob",)):
        Path(top).mkdir(exist_ok=True)
        between = Path(top) / "git"
        super().__init__(top, people=people, ssh=False, config=f'[git]\nprogram = "{between}"\n')
        write_program(between, BETWEEN.format(top=self.top, data=self.data, git=shutil.which("git"), stages=" ".join(STAGES), own=" ".join(OWN)))
        self.n, self.confirmed = 0, {}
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
        """How often Git was run with it to make new packs."""
        path = self.top / "commands"
        return path.read_text().split().count(word) if path.exists() else 0

    def jobs(self):
        """The repositories for which packs are being made, or are ready."""
        return sorted(p.name for p in (self.data / "packing").iterdir() if p.is_dir()) if (self.data / "packing").exists() else []

    def job(self, repository=None):
        return self.data / "packing" / self.directory(repository or self.id).name.removesuffix(".git")

    def ready(self, order=None):
        """At a closed gate: lets the packs become ready, and ends the server before it has done anything with them."""
        self.shut("ready", "for-each-ref|multi-pack-index", "before", self.id)
        self.open_gate()
        self.wait_at("ready")
        assert (self.job() / "done").exists(), self.state()
        self.server.kill()
        self.let_through("ready")
        # It had moved the files to where it checks them. Here they are as they were a moment before.
        taken = self.directory(self.id) / "objects/from-work"
        for below, to in (("pack", "pack"), ("graphs", "info/commit-graphs")):
            for path in (taken / below).iterdir():
                path.rename(self.job() / "git/objects" / to / path.name)
        if order:
            order.communicate(timeout=60)
        return self.job()

    def state(self):
        def short(lines):
            return [" ".join([e["msg"], *(f"{k}={v}" for k, v in e.get("fields", {}).items() if k in ("job", "reason", "repository", "pid", "kind"))]) for e in lines]

        said = [e for e in (self.server.lines if self.server else []) if e and e["msg"] != "request"]
        return f"jobs {self.jobs()}, server {short(said[-8:])}"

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
        wait(lambda: not self.jobs(), 120, lambda: f"an empty directory for packing. {self.state()}")
        pack = self.directory(self.id) / "objects/pack"
        assert not [p.name for p in pack.iterdir() if p.suffix == ".keep"], sorted(pack.iterdir())

    def check_refs(self):
        """Without a server: everything that was confirmed can be read."""
        refs = self.refs(self.id)
        for name, target in self.confirmed.items():
            assert refs[name] == target, (name, refs[name], target)
        self.git(None, f"--git-dir={self.directory(self.id)}", "fsck", "--full", "--strict", "--no-dangling")

    # Processes

    def everything(self):
        """All processes that have to do with this data directory: servers and Git."""
        found = set(processes(self))
        for p in Path("/proc").iterdir():
            with contextlib.suppress(OSError):
                if p.name.isdigit() and (words := (p / "cmdline").read_bytes()) and str(self.top).encode() in words:
                    found.add(int(p.name))
        return found

    def close(self):
        self.open_gate()
        self.let_through(*(p.name[5:] for p in self.top.glob("gate-*")))
        super().close()
        for pid in self.everything():
            with contextlib.suppress(ProcessLookupError):
                os.kill(pid, signal.SIGKILL)


@contextlib.contextmanager
def shop(**more):
    with tempfile.TemporaryDirectory(prefix="bs-packing-", ignore_cleanup_errors=True) as top:
        s = Shop(top, **more)
        try:
            yield s
        except BaseException:
            print(s.state(), s.server.state() if s.server else "", flush=True)
            raise
        finally:
            s.close()


# --- While it goes on ---


def the_end_of_the_server_ends_it():
    """Soon, also in the middle, and the next server does it. No worker is there for any of this."""
    with shop() as s:
        s.pushes()
        assert s.maintain()["result"] == "done"
        s.pushes()
        assert s.maintain("--full")["result"] == "done" and len(s.packs()) == 1
        s.check_all()
        s.pushes()
        s.close_gate("pack-objects")
        order = s.order()
        at_gate = s.reached()
        assert os.getpriority(os.PRIO_PROCESS, at_gate) == 19, "it does not stand behind the others"
        began = time.monotonic()
        assert s.server.stop() == 0
        took = time.monotonic() - began
        order.communicate(timeout=60)
        assert took < 10, took
        wait(lambda: not s.everything(), why=lambda: f"the end of {s.everything()}")
        s.open_gate()
        s.start()
        s.wait_until_packed()
        s.check_all()
        assert not s.server_said("started a worker")
        return f"the end of the server took {took:.1f} s"


def packing_everything_holds_up_no_search():
    """`pack-all` takes hours with many repositories. Somebody who asks for a look has the answer meanwhile."""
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


# --- Ends and beginnings ---


def a_restart_repeats_nothing():
    """The server is killed when the packs are ready. The next one uses them, also after another push."""
    notes = []
    for n, format in enumerate(FORMATS):
        with shop(format=format) as s:
            s.pushes(8)
            s.wait_until_packed()
            before, made = s.packs(), s.commands("for-each-ref")
            s.close_gate("commit-graph", "after")
            order = s.order("--full")
            s.reached()
            s.ready(order)
            assert set(before) <= set(s.packs())
            s.start()
            if n:
                s.push("new")
            s.wait_until_packed()
            assert s.commands("for-each-ref") == made + 1, "the packs were made again"
            assert not set(before) & set(s.packs())
            s.check_all()
            assert len(s.heard("packed a repository as a whole")) == 1
            notes.append(f"{len(before)} packs became {len(s.packs())}")
    return ", ".join(notes)


def killed(stage, side, victims, format):
    with shop(format=format) as s:
        s.pushes(3)
        s.close_gate(stage, side)
        order = s.order("--full")
        at_gate = s.reached()
        if "server" in victims:
            s.server.kill()
        if "git" in victims:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(os.getpgid(at_gate), signal.SIGKILL)
        if "server" in victims:
            order.communicate(timeout=60)
            # Its Git goes on, until the next server ends it: two must not work at the same thing.
            s.start()
            wait(lambda: not Path(f"/proc/{at_gate}").exists(), why="the end of the Git of the first server")
        s.open_gate()
        s.push()
        s.wait_until_packed()
        order.communicate(timeout=60)
        # It works as if nothing had been.
        assert s.maintain("--full")["result"] == "done"
        assert len(s.packs()) == 1, s.packs()
        s.check_all()


def killed_at_each_stage():
    victims = (("server",), ("git",), ("server", "git"))
    cases = [(stage, side, who) for stage in STAGES for side in ("before", "after") for who in victims]
    if CI:
        cases = random.sample(cases, 16)
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        for job in [pool.submit(killed, *case, FORMATS[n % 2]) for n, case in enumerate(cases)]:
            job.result()
    return f"{len(cases)} kills"


# --- Other versions ---


def other_versions():
    """What another version left is not read, or at least not believed, and the work is done again."""
    with shop() as s:
        s.pushes()
        s.close_gate("commit-graph", "after")
        order = s.order()
        s.reached()
        done = s.ready(order) / "done"
        done.write_text(json.dumps({**json.loads(done.read_text()), "format": 99}))
        # An older version had a worker that packed. A named pipe would stop whoever reads it.
        for name in ("1-7", f"2-{s.id}"):
            old = s.data / "work" / name
            (old / "git").mkdir(parents=True)
            (old / "job.json").write_text(json.dumps({"format": 1, "kind": "pack", "repository": s.id}))
            os.mkfifo(old / "done")
        made = s.commands("for-each-ref")
        s.start()
        s.wait_until_packed()
        assert not list((s.data / "work").glob("[0-9]*")), sorted((s.data / "work").iterdir())
        assert s.maintain()["result"] == "done" and s.commands("for-each-ref") > made
        s.check_all()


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
        trust_the_clock(s.data)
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
        assert not list(to.rglob("packing")) and not list(to.rglob("work")), "the work is in the backup"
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
    """Waits until everything is done that the server does by itself with a new repository."""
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
    trust_the_clock(s.data)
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
            trust_the_clock(s.data)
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
            trust_the_clock(s.data)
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


def a_question_that_takes_long():
    """While the server asks Git whether the old packs can go, others wait for the repository. That ends soon, and nothing goes."""
    with shop() as s:
        settle(s)
        s.pushes()
        before = set(s.packs())
        s.shut("checked", "commit-graph", "after", s.id)
        order = s.order("--full")
        s.wait_at("checked")
        # A new ref, so that there is something to ask.
        s.push("fresh")
        before |= set(s.packs())
        s.shut("held", "rev-list", "before", s.id)
        s.let_through("checked")
        s.wait_at("held")
        said = s.result(order)
        assert said["result"] == "postponed" and "too long" in said["reason"], said
        assert before <= set(s.packs()), "an old pack went"
        s.let_through("held")
        s.push("after")
        assert s.maintain("--full")["result"] == "done"
        s.check_all()


def an_old_result():
    """The packs are ready, and the server is away for a while. What was true when the work began may not be true any more."""

    def ready(s):
        settle(s)
        s.pushes()
        s.old, s.pack = lay_new(s)
        s.close_gate("commit-graph", "after")
        order = s.order("--full")
        s.reached()
        s.ready(order)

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

    def changed_tips(s, job):
        """A push needs again what was left out, and the job says that this was known."""
        s.git("bob", "push", "-q", s.url("bob/tool", "bob", "http"), f"{s.old}:refs/heads/again", cwd=s.work / "other")
        s.confirmed["refs/heads/again"] = s.old
        with (job / "tips").open("a") as f:
            f.write(f"{s.old}\n")

    def changed_refs(s, job):
        """The work sees one ref, to the first commit, and all else is old."""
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
                trust_the_clock(s.data)
                # Young objects stay in any case.
                for path in (s.directory(s.id) / "objects/pack").iterdir():
                    os.utime(path, (time.time() - 40 * 86400,) * 2)
            s.close_gate(*(("for-each-ref", "before") if change is changed_refs else ("commit-graph", "after")))
            order = s.order(*words)
            s.reached()
            if early:
                change(s, s.job())
            job = s.ready(order)
            if not early:
                change(s, job)
            before = s.packs()
            s.start()
            wait(lambda: not job.exists(), why=s.state)
            s.wait_until_packed()
            s.check_refs()
            assert set(before) <= set(s.packs()), "old packs were deleted"
            if change is not changed_tips:
                s.server.wait_for(("could not maintain a repository", "deleted unfinished packs, which are made again"))
            assert s.maintain("--full")["result"] == "done"
            assert len(s.packs()) == 1, s.packs()
            assert not (s.directory(s.id) / "objects/from-work").exists(), "what was taken out of the job is still there"
            s.check_all()
        return " ".join([change.__name__.replace("_", " "), *words])

    everything = (missing_pack, missing_index, shortened_pack, exchanged_pack, renamed_pack, exchanged_index, linked_pack, changed_tips, changed_refs, damaged_list, damaged_graph)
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
    """What Git reads there are symbolic links, so that a mistake cannot change the repository. What it made has no second
    name beside once it is in the repository."""
    with shop() as s:
        for words in ([], ["--full"]):
            s.pushes()
            s.commit(s.here, "loose", 100)
            where = s.directory(s.id) / "objects"
            s.close_gate("pack-objects")
            order = s.order(*words)
            s.reached()
            job = s.job()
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
    """The maintenance of the repository ended the server too often, so it is left out. What was made waits for somebody who asks."""
    with shop() as s:
        settle(s)
        s.pushes()
        before = s.packs()
        s.close_gate("commit-graph", "after")
        order = s.order("--full")
        s.reached()
        s.ready(order)
        with contextlib.closing(sqlite3.connect(s.data / "blood-source.db", isolation_level=None, timeout=20)) as db:
            db.execute("INSERT INTO careful_steps (name, subject, is_running, cut_short, at) VALUES ('maintenance', ?, 0, 4, 1) "
                       "ON CONFLICT (name, subject) DO UPDATE SET is_running = 0, cut_short = 4, at = 1", (s.id,))
        s.start()
        s.heard(PAUSED)
        assert s.packs() == before and s.jobs() == [s.job().name], (s.packs(), s.jobs())
        # Whoever asks for it now means it, and the packs are not made again.
        made = s.commands("for-each-ref")
        assert s.maintain("--full")["result"] == "done"
        assert not s.query("SELECT * FROM careful_steps WHERE name = 'maintenance' AND subject = ?", s.id)
        assert s.commands("for-each-ref") == made and len(s.packs()) == 1
        s.check_all()


def interrupted_four_times():
    """Four kills during automatic packing pause it for a week. After cleanup the server packs by itself."""
    with shop() as s:
        settle(s)
        s.push()
        assert s.server.stop() == 0
        step = "FROM careful_steps WHERE name = 'maintenance' AND subject = ?"
        with contextlib.closing(sqlite3.connect(s.data / "blood-source.db", isolation_level=None, timeout=20)) as db:
            db.execute("UPDATE maintenance SET last_repack_at = NULL WHERE repository_id = ?", (s.id,))
            for cuts in range(4):
                # Move only the end of the wait. The server counts the interruptions.
                db.execute("UPDATE careful_steps SET at = 0 WHERE name = 'maintenance' AND subject = ?", (s.id,))
                s.close_gate("pack-objects")
                s.start()
                s.reached()
                assert s.query(f"SELECT cut_short, is_running {step}", s.id) == [(cuts, 1)]
                s.server.kill()
                s.start()
                if cuts < 3:
                    assert s.server.stop() == 0
            s.open_gate()
            [line] = s.heard(PAUSED)
            assert "blood-source maintenance run" in line["fields"]["next"]
            s.check_restart(repeated_kills=True)
            assert s.server.stop() == 0
            assert s.query("SELECT pushes_since FROM maintenance WHERE repository_id = ?", s.id) == [(1,)]
            trust_the_clock(s.data)
            db.execute("UPDATE careful_steps SET at = at - ? WHERE name = 'maintenance' AND subject = ?", (7 * 86400000, s.id))
            db.execute("UPDATE schedules SET next_at = 0 WHERE kind = 'cleanup'")
        s.start()
        wait(lambda: not s.query(f"SELECT 1 {step}", s.id), why=s.state)
        # Cleanup and the first scan can run in either order. Start the next scan now.
        assert s.server.stop() == 0
        s.start()
        wait(lambda: s.query("SELECT pushes_since FROM maintenance WHERE repository_id = ?", s.id) == [(0,)], why=s.state)
        s.check_all()


def brought_in_twice():
    """The server ends after it wrote down what was done, and before it deleted the job. The next one brings the same in again."""
    with shop() as s:
        settle(s)
        s.pushes(8)
        s.close_gate("commit-graph", "after")
        order = s.order("--full")
        s.reached()
        job = s.ready(order)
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
    """What somebody else put into the directory for packing stays there."""
    with shop() as s:
        s.pushes()
        assert s.maintain()["result"] == "done"
        packing = s.data / "packing"
        s.server.stop()
        ours = ("ab" * 16, s.job().name)
        others = ("lost+found", "notes", "ab", "g" * 32)
        for name in (*ours, *others):
            (packing / name).mkdir()
            (packing / name / "file").write_text("x")
        s.start()
        wait(lambda: not any((packing / name).exists() for name in ours), why=lambda: sorted(p.name for p in packing.iterdir()))
        assert s.maintain("--full")["result"] == "done"
        assert all((packing / name / "file").exists() for name in others), sorted(p.name for p in packing.iterdir())


# --- At random ---


def hammered():
    """Server and Git are killed at random while people push and clone and the repository is packed."""
    with shop(format=random.choice(FORMATS)) as s:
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
                victim = random.choice(("server", "git", "git"))
                if victim == "server":
                    s.server.kill()
                    wait(started, why=s.state)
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
        kills, rounds, until = 0, 0, time.monotonic() + SECONDS
        while time.monotonic() < until or kills < 5:
            assert time.monotonic() < until + 120, (kills, s.state())
            rounds += 1
            s.pushes(3)
            s.close_gate("commit-graph", "after")
            order = s.order(*(["--full"] if rounds % 2 else []))
            s.reached()
            job = s.ready(order)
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


def killed_at_every_step_of_bringing_in():
    """The new packs are ready. Whoever brings them in is killed before each of its calls that change a file, one after another."""
    with shop(format=random.choice(FORMATS)) as s:
        library = stops.build(s.top)
        if not library:
            assert not CI, "no C compiler"
            return "skipped, there is no C compiler"
        settle(s)
        for _ in range(2):
            s.pushes(4)
            assert s.maintain()["result"] == "done"
        s.pushes(4)
        s.close_gate("commit-graph", "after")
        order = s.order("--full")
        s.reached()
        s.ready(order)
        old = set(s.packs())
        below = s.directory(s.id).relative_to(s.data)
        # The sockets of the server that was killed cannot be copied.
        for path in s.data.rglob("*.sock"):
            path.unlink()

        def at(n):
            """Answers what the kill before call `n` left, or `None` if there was none."""
            data = s.top / f"step-{n}"
            shutil.copytree(s.data, data, symlinks=True)
            repository = data / below
            words = [str(s.program()), "maintenance", "run", "bob/tool", "--full", "--json", "--data", str(data), "--config", str(s.config)]

            def whole():
                refs = dict(reversed(line.split()) for line in s.git(None, f"--git-dir={repository}", "for-each-ref", "--format=%(objectname) %(refname)").stdout.splitlines())
                for name, target in s.confirmed.items():
                    assert refs.get(name) == target, (n, name, refs.get(name), target)
                done = s.git(None, f"--git-dir={repository}", "fsck", "--full", "--strict", "--no-dangling", ok=None)
                assert done.returncode == 0, (n, done.stdout[-800:], done.stderr[-800:])

            done = subprocess.run(words, env={"PATH": os.environ["PATH"], **stops.at(library, s.program(), n)}, stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", timeout=120)
            assert done.returncode in (0, -signal.SIGKILL), (n, done)
            whole()
            there = {p.stem for p in (repository / "objects/pack").glob("pack-*.pack")}
            left = None if done.returncode == 0 else (len(old & there), len(there - old))
            done = subprocess.run(words, env={"PATH": os.environ["PATH"]}, stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", timeout=120)
            assert done.returncode == 0 and json.loads(done.stdout)["repositories"][0]["result"] == "done", (n, done)
            whole()
            assert len(list((repository / "objects/pack").glob("*.pack"))) == 1, (n, sorted((repository / "objects/pack").iterdir()))
            assert not (repository / "objects/from-work").exists() and not any(p.is_dir() for p in (data / "packing").iterdir()), n
            shutil.rmtree(data)
            return left

        left = []
        with concurrent.futures.ThreadPoolExecutor(8) as pool:
            while not left or left[-1] is not None:
                assert len(left) < 5000, "it never ends"
                left += pool.map(at, range(len(left) + 1, len(left) + 17))
        kills = [x for x in left if x]
        # Before the new packs came, beside the old ones, while those went, and after it.
        assert {(len(old), 0), (len(old), 1), (0, 1)} <= set(kills) and any(0 < a < len(old) for a, _ in kills), collections.Counter(kills)
        return f"{len(kills)} kills, {len(old)} old packs"


def nothing_is_for_others():
    """Whoever starts the server may have set that others can write what it makes. Then they cannot, whether it or Git made it."""
    with shop() as s:
        s.server.stop()
        loose = ("sh", "-c", 'umask 0; exec "$@"', "sh")
        s.start(*loose)
        s.create("later")
        s.pushes()
        s.maintain("--full")
        s.server.stop()
        subprocess.run([*loose, s.program(), "maintenance", "run", "--full", "--data", s.data, "--config", s.config], check=True, capture_output=True)
        # What is in the directory from before is not made anew. The lock and the database are.
        found = [(oct(p.lstat().st_mode & 0o777), str(p.relative_to(s.data))) for p in s.data.rglob("*") if not p.is_symlink() and p.lstat().st_mode & 0o077]
        assert not found, found[:20]


def without_a_server():
    """`maintenance run` alone does the same, and goes on with what a server had begun."""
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
        # What comes after the work began is not in it, and whoever gives an order now means that as well.
        lay_new(s)
        # The Git of the server goes on without it. Two of them must not work at the same thing.
        order = s.order("--full")
        s.reached()
        assert not Path(f"/proc/{at_gate}").exists(), "the Git of the server still runs beside the new one"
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


TESTS = [the_end_of_the_server_ends_it, packing_everything_holds_up_no_search, a_restart_repeats_nothing, killed_at_each_stage,
         other_versions, changed_meanwhile, nothing_goes_under_an_operation, named_by_the_database_only, a_run_that_waits, a_question_that_takes_long,
         an_old_result, a_damaged_result, no_way_into_the_repository, not_while_it_may_not, interrupted_four_times, brought_in_twice, not_ours,
         hammered, killed_while_it_comes_in, killed_at_every_step_of_bringing_in, nothing_is_for_others, without_a_server, a_full_disk]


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
