#!/usr/bin/env python3
"""The worker and what it packs, with the real binary: tests/worker/run.py [binary] [name...]

A small program stands between Blood Source and Git. It holds one command of the work for as long as a file is
there. Each kill comes at a known step. Git checks the acknowledged pushes after recovery.

BLOOD_SOURCE_TEST_SEED       repeat the choices of an earlier run
"""

import concurrent.futures
import contextlib
import json
import os
import random
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from git.world import FORMATS, World, processes  # noqa: E402
from programs import write_program  # noqa: E402

SEED = int(os.environ.get("BLOOD_SOURCE_TEST_SEED", 42))
CI = bool(os.environ.get("CI"))
# Only the cases of a test with this in their name.
ONLY = os.environ.get("BLOOD_SOURCE_TEST_ONLY", "")

# The commands that a worker runs for a job, in their order. A gate is one of them, and a side.
STAGES = ("for-each-ref", "pack-objects", "multi-pack-index", "commit-graph")
# Commands of the server itself in a repository, for the gates that `Shop.shut` closes.
OWN = ("for-each-ref", "update-ref", "fetch", "merge-tree", "commit-tree", "hash-object", "mktag", "rev-list", "merge-base", "commit-graph")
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


# --- Ends and beginnings ---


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
    cases = [
        ("for-each-ref", "before", ("worker",)),
        ("pack-objects", "after", ("git",)),
        ("multi-pack-index", "before", ("server",)),
        ("commit-graph", "after", ("server", "worker")),
    ]
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        for job in [pool.submit(killed, *case, FORMATS[n % 2]) for n, case in enumerate(cases)]:
            job.result()
    return f"{len(cases)} kills"


# --- Other versions ---


# --- What happens to a repository meanwhile ---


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
                s.server.wait_for(("could not maintain a repository", "gave up work that this server cannot use"))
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


def a_full_disk():
    """In a process of its own, because it needs a namespace in which it may mount."""
    done = subprocess.run([sys.executable, Path(__file__).with_name("full_disk.py"), accounts.BINARY], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", timeout=600)
    assert done.returncode == 0, done.stdout[-6000:]
    return "\n" + done.stdout.rstrip()


TESTS = [
    killed_at_each_stage,
    named_by_the_database_only,
    an_old_result,
    a_damaged_result,
    no_way_into_the_repository,
    not_ours,
    a_full_disk,
]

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
    print(f"seed {SEED}", flush=True)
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
