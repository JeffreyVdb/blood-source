#!/usr/bin/env python3
"""The worker as a process, and the server beside it: tests/worker/run.py [binary] [name...]

No kind of job of `blood-source` is needed for this: `worker_trial` is a worker that knows one for tests, and the side of the
server that gives such orders, see server/src/worker/testing/worker_trial.blood. What a server reads from a worker that lies is
in server/src/worker/jobs_tests.blood. A worker with a user of its own needs the units, so tests/install has that.
"""

import concurrent.futures
import contextlib
import fcntl
import functools
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from git.world import World  # noqa: E402
from programs import helper, write_program  # noqa: E402

KEY = "0123456789abcdef0123456789abcdef"


# It can be built each time that somebody asks for it, and then a running one is not at its path any more.
trial = functools.cache(lambda: helper("worker_trial"))


def wait(what, seconds=60, why=""):
    """For something to become true. The time is only for when it never does."""
    until = time.monotonic() + seconds
    while not (found := what()):
        assert time.monotonic() < until, f"this never came: {why() if callable(why) else why}"
        time.sleep(0.02)
    return found


class Place:
    """A data directory with one repository, and nobody at work."""

    def __init__(self, top):
        self.top, self.data = Path(top), Path(top) / "data"
        self.program = trial()
        self.repository = self.data / "repositories" / KEY[:2] / f"{KEY}.git"
        self.repository.mkdir(parents=True)
        self.data.chmod(0o700)
        subprocess.run(["git", "init", "-q", "--bare", self.repository], check=True)
        self.started = []

    def start(self, *words, env=None, **more):
        p = subprocess.Popen([self.program, *words], env={"PATH": os.environ["PATH"], **(env or {})}, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=(self.top / "log").open("ab"), encoding="utf-8", start_new_session=True, **more)
        self.started.append(p)
        return p

    def order(self, *asked, **more):
        """The side of the server. Answers the process."""
        return self.start("order", str(self.data), "-", KEY, *asked, **more)

    def lines(self, order):
        out, _ = order.communicate(timeout=120)
        return [json.loads(line) for line in out.splitlines()]

    def did(self, *asked, **more):
        said = self.lines(self.order(*asked, **more))
        assert len(said) == len(asked) and all(s["ended"] == "done" and not s["failed"] for s in said), (said, self.log())
        return [s["made"] for s in said]

    def service(self):
        return self.start("--data", str(self.data), "worker", "--log-format", "json")

    def present(self):
        """The process that says that it is the worker."""
        with contextlib.suppress(OSError, ValueError):
            return json.loads((self.data / "work/results/worker.lock").read_text())["pid"]

    def log(self):
        return (self.top / "log").read_text()

    def count(self, text):
        return self.log().count(text)

    def close(self):
        for p in self.started:
            if p.poll() is None:
                p.kill()
            p.wait()


@contextlib.contextmanager
def place():
    with tempfile.TemporaryDirectory(prefix="bs-worker-", ignore_cleanup_errors=True) as top:
        p = Place(top)
        try:
            yield p
        except BaseException:
            print(p.log()[-3000:] if (p.top / "log").exists() else "", flush=True)
            raise
        finally:
            p.close()


def the_server_starts_one():
    """When there is work, one for all of it. It ends with the server, and leaves nothing."""
    with place() as p:
        assert p.did("say a b", "say c", "git") == ["a b", "c", ""]
        assert p.count("started a worker") == 1
        wait(lambda: not running(p), why=lambda: running(p))
        assert not list((p.data / "work/orders").glob("[0-9]*")) and not list((p.data / "work/results").glob("[0-9]*"))


def running(p):
    found = []
    for q in Path("/proc").iterdir():
        with contextlib.suppress(OSError):
            if q.name.isdigit() and str(p.data).encode() in (q / "cmdline").read_bytes():
                found.append((q / "cmdline").read_bytes())
    return found


def nothing_is_inherited():
    """A worker that the server starts gets a few variables by name, and no open file of the server but where the log goes."""
    with place() as p:
        secret = p.top / "secret"
        secret.write_text("x")
        with secret.open() as f:
            os.set_inheritable(f.fileno(), True)
            [said] = p.did("look", env={"LANG": "C", "BLOOD_SOURCE_SMTP_PASSWORD": "x", "LD_PRELOAD": "", "TZ": "UTC"}, pass_fds=[f.fileno()])
        variables = {line.split()[1] for line in said.splitlines() if line.startswith("variable")}
        assert {"PATH", "TZ"} <= variables and variables <= {"PATH", "LANG", "LC_ALL", "TZ", "TMPDIR", "NO_COLOR", "TERM", "PWD", "SHLVL", "_"}, variables
        files = [line.split(" ", 2)[2] for line in said.splitlines() if line.startswith("open")]
        ours = (str(p.data / "work/results"), str(p.data / "work/orders"), "/dev/null", str(p.top / "log"), "/proc", "-")
        assert files and all(f.startswith(ours) for f in files), files


def nobody_looks_into_it():
    """Another process of the same user can neither see what server and worker have open, nor read their memory."""
    with place() as p:
        gate = p.top / "gate"
        order = p.order(f"hold {gate}")
        wait(gate.exists, why=p.log)
        worker = json.loads((p.data / "work/results/worker.lock").read_text())["pid"]
        wanted = max(200, int(Path("/proc/self/oom_score_adj").read_text()))
        assert int(Path(f"/proc/{worker}/oom_score_adj").read_text()) == wanted
        for name in ("fd", "mem", "environ", "root", "cwd"):
            path = Path(f"/proc/{worker}") / name
            try:
                list(path.iterdir()) if name in ("fd", "root", "cwd") else path.open("rb").close()
            except PermissionError:
                continue
            raise AssertionError(f"{path} can be read")
        gate.unlink()
        assert p.lines(order)[0]["made"] == "held"


def the_server_hides_too():
    with tempfile.TemporaryDirectory(prefix="bs-worker-", ignore_cleanup_errors=True) as top:
        w = World(top, people=("bob",), ssh=False)
        try:
            w.start()
            pid = w.server.process.pid
            for name in ("fd", "mem", "environ"):
                try:
                    os.listdir(f"/proc/{pid}/{name}") if name == "fd" else open(f"/proc/{pid}/{name}", "rb").close()  # noqa: SIM115
                except PermissionError:
                    continue
                raise AssertionError(f"{name} of the server can be read")
            # A hidden server sets its child's score *after* exec. Observe the actual
            # upload-pack advertisement, which uses the long Git allowance.
            seen = w.top / "score"
            wanted = max(500, int(Path("/proc/self/oom_score_adj").read_text()))
            write_program(w.top / "git", f"""#!{sys.executable}
import os, sys, time
from pathlib import Path
if "--http-backend-info-refs" in sys.argv:
    end = time.monotonic() + 60
    while (score := int(Path("/proc/self/oom_score_adj").read_text())) != {wanted}:
        assert time.monotonic() < end, ("upload-pack score", score, "expected", {wanted})
        time.sleep(0.02)
    Path({str(seen)!r}).write_text(str(score))
os.execvp("git", ["git", *sys.argv[1:]])
""")
            w.server.stop()
            w.config.write_text(w.config.read_text() + f'\n[git]\nprogram = "{w.top / "git"}"\n')
            seen.unlink(missing_ok=True)
            w.start()
            w.create("tool")
            w.git("bob", "ls-remote", w.url("bob/tool", "bob", "http"))
            assert int(seen.read_text()) == wanted
        finally:
            w.close()


def killed_at_work():
    """The worker is killed in the middle. Another one does the job, and not while a program that the first one had started
    still works at it."""
    with place() as p:
        gate = p.top / "gate"
        order = p.order(f"hold {gate}", "say after")
        for n in range(2):
            wait(lambda: gate.exists() and gate.read_text().strip(), why=p.log)
            at_work = int(gate.read_text())
            os.kill(p.present(), signal.SIGKILL)
            gate.unlink()
            wait(lambda n=n: p.count("started a worker") == n + 2, why=p.log)
            wait(lambda n=n: p.count('"ready"') == n + 2, why=p.log)
            assert not is_gone(at_work) and not gate.exists()
            os.kill(at_work, signal.SIGKILL)
        wait(gate.exists, why=p.log)
        gate.unlink()
        assert [s["made"] for s in p.lines(order)] == ["held", "after"], p.log()


def is_gone(pid):
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] == "Z"
    except OSError:
        return True


def one_that_always_ends():
    """The job is given up after some tries, and the next one gets its turn."""
    with place() as p:
        said = p.lines(p.order("die", "say after"))
        assert "ended 4 times" in (said[0]["failed"] or "") or "ends at once" in said[0]["ended"], said
        assert said[1]["made"] == "after", said


def only_one_works():
    """Of two workers one waits, and takes over when the first one is gone. The server starts none beside a service."""
    with place() as p:
        # The first server makes the directories.
        assert p.did("say x") == ["x"]
        first = p.service()
        wait(lambda: p.present() == first.pid, why=p.log)
        second = p.service()
        wait(lambda: "another worker is there, so this one waits" in p.log(), why=p.log)
        before = p.count("started a worker")
        gate = p.top / "gate"
        order = p.order(f"hold {gate}", "say after")
        wait(gate.exists, why=p.log)
        # A long job must leave the worker listening for a change of version or settings.
        before_call = p.count("worker asked")
        wait(lambda: p.count("worker asked") > before_call, why=p.log)
        assert p.present() == first.pid
        first.kill()
        os.kill(int(gate.read_text()), signal.SIGKILL)
        first.wait()
        gate.unlink()
        wait(gate.exists, why=p.log)
        gate.unlink()
        assert [s["made"] for s in p.lines(order)] == ["held", "after"], p.log()
        assert p.present() == second.pid
        assert p.count("started a worker") == before
        second.terminate()
        assert second.wait(30) == 0


def another_version():
    """A worker of another version ends when the server says so, and a service manager starts the new one."""
    program = accounts.BINARY.read_bytes()
    version = json.loads(subprocess.run([str(accounts.BINARY), "version", "--json"], capture_output=True, check=True).stdout)["version"].encode()
    assert program.count(version), version
    with tempfile.TemporaryDirectory(prefix="bs-worker-", ignore_cleanup_errors=True) as top:
        w = World(top, people=("bob",), ssh=False)
        w.start()
        old = Path(top) / "old"
        old.write_bytes(program.replace(version, version[:-1] + (b"8" if version[-1:] != b"8" else b"7")))
        subprocess.run(["chmod", "755", str(old)], check=True)
        copy = Path(top) / "copy"
        subprocess.run(["cp", "--", str(old), str(copy)], check=True)
        try:
            done = subprocess.run([str(copy), "--data", str(w.data), "worker", "--log-format", "json"], env={"PATH": os.environ["PATH"]}, capture_output=True, encoding="utf-8", timeout=60)
            assert done.returncode == 0 and "stopped, because it is not needed here any more" in done.stderr, done.stderr
        finally:
            w.close()


def data_in_another_place():
    """The data is moved away and a copy put in its place, as after a backup. The worker does not go on there with its old lock."""
    with place() as p:
        assert p.did("say x") == ["x"]
        first = p.service()
        wait(lambda: p.present() == first.pid, why=p.log)
        lock = p.data / "work/results/worker.lock"
        replacement = lock.with_suffix(".new")
        replacement.write_bytes(lock.read_bytes())
        with replacement.open() as other:
            fcntl.flock(other, fcntl.LOCK_EX)
            replacement.replace(lock)
            assert first.wait(60) == 0 and "another data directory is in the place" in p.log(), p.log()


TESTS = [the_server_starts_one, nothing_is_inherited, nobody_looks_into_it, the_server_hides_too, killed_at_work, one_that_always_ends, only_one_works,
         another_version, data_in_another_place]


def run(test):
    began = time.monotonic()
    try:
        test()
    except BaseException:
        return False, f"FAILED  {test.__name__}\n{traceback.format_exc()}"
    return True, f"ok      {test.__name__} ({time.monotonic() - began:.0f} s)"


def main():
    if len(sys.argv) > 1:
        accounts.BINARY = Path(sys.argv[1]).resolve()
    if not accounts.BINARY.is_file():
        sys.exit(__doc__)
    tests = [t for t in TESTS if len(sys.argv) < 3 or any(word in t.__name__ for word in sys.argv[2:])]
    failed = not tests
    trial()
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        for job in concurrent.futures.as_completed([pool.submit(run, t) for t in tests]):
            ok, text = job.result()
            print(text, flush=True)
            failed = failed or not ok
    if failed:
        sys.exit("FAILED")


if __name__ == "__main__":
    main()
