"""The part of tests/install that runs as root inside a system: inside.py GROUP RELEASES

It installs, breaks and removes Blood Source on the machine it runs on. run.py starts it in containers
that are thrown away, and on a machine of GitHub. Never run it on a machine that you need.
"""

import base64
import contextlib
import hashlib
import http.server
import json
import os
import pwd
import random
import re
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tarfile
import threading
import time
import traceback
import urllib.error
import urllib.request
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
RELEASES = Path(sys.argv[2]) if len(sys.argv) > 2 else None
# What run.py called the releases: "new", "old", "older" and so on, to versions.
VERSION = json.loads((RELEASES / "versions.json").read_text()) if RELEASES else {}
INSTALL = RELEASES / "install.sh" if RELEASES else None
PROGRAM = Path("/usr/bin/blood-source")
DATA = Path("/var/lib/blood-source")
BACKUPS = Path("/var/backups/blood-source")
CONFIG = Path("/etc/blood-source/config.toml")
OWN = Path("/usr/lib/blood-source")
UNIT = Path("/usr/lib/systemd/system/blood-source.service")
WORKER = "blood-source-worker"
WORKER_UNIT = UNIT.with_name(WORKER + ".service")
WEB = "http://127.0.0.1:3000"
# Where the script can be stopped, in this order.
FRESH_STEPS = ["fetched", "staged", "user", "config", "unit", "swapped", "started", "ready"]
UPGRADE_STEPS = ["fetched", "staged", "backup", "verified", "kept", "stopped", "stopped-backup", "unit", "swapped", "started", "ready"]
WORK = Path("/tmp/install-test")
CLIENT = {
    "PATH": os.environ["PATH"], "HOME": str(WORK), "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C.UTF-8",
    "GIT_AUTHOR_NAME": "Ada", "GIT_AUTHOR_EMAIL": "ada@example.org", "GIT_COMMITTER_NAME": "Ada", "GIT_COMMITTER_EMAIL": "ada@example.org",
}


def run(*words, ok=True, **more):
    """Runs a program. `ok=None` takes any exit code. Answers the result, with both outputs together."""
    r = subprocess.run([str(w) for w in words], stdin=None if "input" in more else subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       encoding="utf-8", errors="replace", timeout=300, **more)
    assert ok is None or (r.returncode == 0) == ok, f"{words} ended with {r.returncode}:\n{r.stdout[-4000:]}"
    return r


def words(release, *more):
    # Older versions have scripts of their own. That of the old one knows of one service only.
    script = RELEASES / f"install-{release}.sh" if release in ("old", "before") else INSTALL
    return ["bash", str(script), "--from", str(RELEASES / release), "--test-key", str(RELEASES / "key.pub"), *more]


def install(release="new", *more, ok=True):
    return run(*words(release, *more), ok=ok).stdout


def owner(*command, **more):
    return run("runuser", "-u", "blood-source", "--", *command, cwd="/", **more)


def served(path="/readyz", token=None, body=None, origin=None):
    """Status and text of an answer, or None if nobody answers."""
    request = urllib.request.Request(WEB + path, data=None if body is None else json.dumps(body).encode())
    if origin:
        request.add_header("Origin", origin)
    if token:
        request.add_header("Authorization", "token " + token)
    try:
        with urllib.request.urlopen(request, timeout=10) as answer:
            return answer.status, answer.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()
    except OSError:
        return None, ""


def unit(name, of="blood-source"):
    return run("systemctl", "show", "-p", name, "--value", of).stdout.strip()


def states(what="is-active"):
    """Of the server and the worker."""
    return [run("systemctl", what, name, ok=None).stdout.strip().splitlines()[-1] for name in ("blood-source", WORKER)]


def pids():
    return unit("MainPID"), unit("MainPID", WORKER)


def the_worker_works(data=DATA):
    """The service has the post, as a user of its own, and talks to the server."""
    def is_there():
        with contextlib.suppress(FileNotFoundError, ValueError):
            said = json.loads((data / "work/results/worker.lock").read_text())
            return not said["is_child"] and str(said["pid"]) == unit("MainPID", WORKER)

    wait_until(is_there)
    who = pwd.getpwnam(WORKER)
    status = Path(f"/proc/{unit('MainPID', WORKER)}/status").read_text()
    assert f"Uid:\t{who.pw_uid}\t{who.pw_uid}\t{who.pw_uid}\t{who.pw_uid}\n" in status and f"Groups:\t{who.pw_gid} \n" in status, status


def as_worker():
    """Runs a command as the worker, and in its view of the files. Root is not stopped by the mode of a file."""
    who = pwd.getpwnam(WORKER)
    return ("nsenter", "--target", unit("MainPID", WORKER), "--mount", "--setuid", who.pw_uid, "--setgid", who.pw_gid, "--", "env", "LC_ALL=C")


CONNECT = "import socket, sys; socket.socket(socket.AF_UNIX).connect(sys.argv[1])"


def the_worker_is_locked_in(data=DATA, first=False):
    """It writes only its results, and sees nothing else of the data but its orders. Not only what was there when it started:
    what appears later is out of its reach as well. `first` says that no other worker ran here before it."""
    wait_until(lambda: states()[1] == "active" and unit("MainPID", WORKER) != "0")
    the_worker_works(data)
    if first:
        assert run("journalctl", "-u", WORKER, "--no-pager", "-o", "cat").stdout.count(" ready ") == 1
    inside = as_worker()
    late = [data / name for name in ("blood-source.db-late", "late-key", "snapshots/late")]
    # Whatever the server makes is for its user only.
    owner("mkdir", "-p", "-m", "700", data / "snapshots", data / "repositories/zz/late.git")
    for path in late:
        owner("touch", path)
    try:
        assert run(*inside, "ls", "-A", data).stdout.split() == ["repositories", "work"]
        for path in (data / "blood-source.db", data / "secret-key", data / "control.sock", *late):
            assert path.exists(), path
            run(*inside, "stat", path, ok=False)
        run(*inside, "touch", data / "work/results/x")
        run(*inside, "rm", data / "work/results/x")
        # No job is about a repository, so all of them are closed.
        repositories = list(data.glob("repositories/*/*.git"))
        for path in repositories:
            assert "Permission denied" in run(*inside, "ls", path, ok=False).stdout
            run(*inside, "head", "-c", "1", path / "HEAD", ok=False)
        for path in (data, data / "work", data / "work/orders", data / "repositories", data / "repositories/zz", *repositories):
            run(*inside, "touch", path / "x", ok=False)
        run(*inside, "touch", data / "work/settings.json", ok=False)
        # It may ask the server for work, and nothing else.
        run(*inside, "python3", "-c", CONNECT, data / "work/server.sock")
        for path in (data / "control.sock", "/run/blood-source/ssh.sock"):
            run(*inside, "python3", "-c", CONNECT, path, ok=False)
        run(*inside, "cat", CONFIG, ok=False)
        run(*inside, "ls", f"/proc/{unit('MainPID')}/", ok=False)
        run(*inside, "kill", "-0", unit("MainPID"), ok=False)
        # Also by the rights of the files alone, without what systemd hides.
        for path in (data / "blood-source.db", data / "secret-key", data / "control.sock", *repositories):
            run("runuser", "-u", WORKER, "--", "stat", path, ok=False, cwd="/")
        for name in ("environ", "maps", "fd/", "root/"):
            run("runuser", "-u", WORKER, "--", "ls" if name.endswith("/") else "cat", f"/proc/{unit('MainPID')}/{name}", ok=False, cwd="/")
    finally:
        for path in late:
            path.unlink()
        shutil.rmtree(data / "repositories/zz")


def directory_of(world, name):
    """The one with the branches that the server shows. The SQLite of some distributions is too old to read the database."""
    shown = {tuple(line.split()) for line in world.git("ls-remote", "--heads", world.url(name), cwd="/").stdout.splitlines()}
    list_them = ("for-each-ref", "--format=%(objectname) %(refname)", "refs/heads")
    found = [path for path in DATA.glob("repositories/*/*.git")
             if {tuple(line.split()) for line in run("runuser", "-u", "blood-source", "--", "git", f"--git-dir={path}", *list_them, cwd="/").stdout.splitlines()} == shown]
    assert shown and len(found) == 1, (name, shown, found)
    return found[0]


def a_job_sees_one_repository(world):
    """With a worker that knows a kind of job for tests, in the real unit, and a program that gives orders as a server does."""
    trial = Path("/usr/local/bin/worker_trial")
    shutil.copy(RELEASES / "worker_trial", trial)
    trial.chmod(0o755)
    drop = Path(f"/run/systemd/system/{WORKER}.service.d/trial.conf")
    drop.parent.mkdir(exist_ok=True)
    drop.write_text(f"[Service]\nExecStart=\nExecStart={trial} --data {DATA} worker\n")
    named, other = (directory_of(world, name) for name in ("engine", "notes"))
    run("systemctl", "daemon-reload")
    run("systemctl", "stop", WORKER, "blood-source")
    # As if the server were there: anybody could connect to these if there were nothing but their mode.
    hidden = [DATA / "control.sock", Path("/run/blood-source/ssh.sock")]
    hidden[1].parent.mkdir(exist_ok=True)
    held = []
    for path in hidden:
        path.unlink(missing_ok=True)
        held.append(socket.socket(socket.AF_UNIX))
        held[-1].bind(str(path))
        held[-1].listen()
        path.chmod(0o777)
    asked = [DATA / "blood-source.db", DATA / "secret-key", CONFIG, *hidden, named / "HEAD", other / "HEAD", other, DATA / "work/orders", DATA / "work/results", named, f"/proc/{os.getpid()}/environ"]
    run("systemctl", "start", WORKER, ok=None)
    done = subprocess.run(["runuser", "-u", "blood-source", "--", trial, "order", DATA, WORKER, named.name[:-4], "look " + " ".join(map(str, asked)), "git", "die", "say here"],
                          cwd="/", stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=200)
    seen, refs, dead, after = (json.loads(line) for line in done.stdout.splitlines())
    lines = seen["made"].splitlines()
    assert lines[0] == f"user {pwd.getpwnam(WORKER).pw_uid}", lines
    can = {path: what for path, what in (line.rsplit(":", 1) for line in lines if line.startswith("/"))}
    want = {str(path): "" for path in asked} | {str(named / "HEAD"): "read", str(named): "read", str(DATA / "work/orders"): "read", str(DATA / "work/results"): "read write"}
    assert {k: v.strip() for k, v in can.items()} == want, can
    assert not [line for line in lines if line.startswith("variable BLOOD_SOURCE")], lines
    assert refs["made"].split() == run("runuser", "-u", "blood-source", "--", "git", f"--git-dir={named}", "for-each-ref", "--format=%(objectname) %(refname)", cwd="/").stdout.split()
    assert not dead["made"] and "was ended" in dead["failed"] and after["made"] == "here", (dead, after)
    # The kernel ends the worker in the middle of a job. The next one does it from the start, and then what comes after it.
    gate = DATA / "work/results/gate"
    order = subprocess.Popen(["runuser", "-u", "blood-source", "--", trial, "order", DATA, WORKER, named.name[:-4], f"hold {gate}", "say after"],
                             cwd="/", stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    # Each attempt writes its child's PID. Clear the first line while the worker is still held:
    # removing the file after the restart could already release the second attempt.
    def started():
        return gate.exists() and gate.read_bytes().endswith(b"\n")

    wait_until(started, 60)
    before = unit("MainPID", WORKER)
    gate.write_bytes(b"")
    os.kill(int(before), signal.SIGKILL)
    wait_until(lambda: unit("MainPID", WORKER) not in ("0", before), 60)
    wait_until(started, 60)
    gate.unlink()
    said = [json.loads(line) for line in order.communicate(timeout=120)[0].splitlines()]
    assert [s["made"] for s in said] == ["held", "after"], said
    # After the last job, nobody but the server can enter it.
    assert named.stat().st_mode & 0o077 == 0
    for one in held:
        one.close()
    for path in hidden:
        path.unlink()
    drop.unlink()
    trial.unlink()
    run("systemctl", "daemon-reload")
    run("systemctl", "start", "blood-source")
    restart(WORKER)
    wait_until(lambda: served()[0] == 200)
    the_worker_works()


def commit_of(program=PROGRAM):
    return json.loads(run(program, "version", "--json").stdout)["commit"]


def is_new():
    return PROGRAM.read_bytes() == (RELEASES / "new.bin").read_bytes()


# Where programs of the system write at any time. A real machine runs more of them than a container.
OTHERS = ("/tmp/systemd-private", "/tmp/snap", *(f"/var/lib/{name}" for name in (
    "private", "dbus", "waagent", "snapd", "docker", "containerd", "containers", "cloud", "logrotate", "ubuntu-advantage", "ubuntu-release-upgrader", "update-notifier")))


def fingerprint():
    """Every file where the script could leave something. Of directories the names count, not the times."""
    found = {}
    for top in ("/etc", "/usr/bin", "/usr/sbin", "/usr/lib/systemd", str(OWN), "/var/backups", "/var/lib", "/tmp", "/run/blood-source"):
        for where, dirs, files in os.walk(top):
            dirs[:] = [d for d in dirs if f"{where}/{d}" not in ("/var/lib/systemd", str(WORK), str(DATA))]
            for name in files + dirs:
                path = f"{where}/{name}"
                with contextlib.suppress(FileNotFoundError):
                    s = os.lstat(path)
                    found[path] = (s.st_mode, s.st_uid, s.st_gid) + ((s.st_size, s.st_mtime_ns, s.st_ino) if name in files else ())
    return found


def unchanged(before):
    after = fingerprint()
    changed = sorted(p for p in before.keys() | after.keys() if before.get(p) != after.get(p))
    # What systemd and others do by themselves meanwhile.
    changed = [p for p in changed if not p.startswith(OTHERS)]
    assert not changed, f"something changed: {changed[:20]}"


# --- People and their repositories ---


class World:
    """An account with repositories, and what was acknowledged to somebody who pushes to them."""

    def __init__(self):
        self.tokens, self.acknowledged, self.open, self.count = {}, {}, {}, 0
        for name in ("ada", "bob"):
            admin("person", "create", name, *(["--admin"] if name == "ada" else []), "--email", f"{name}@example.org", "--password-stdin", input="a good long password")
            self.tokens[name] = admin("token", "create", name, "--name", "t", "--scopes", "all").strip().splitlines()[-1]
        for name, private in (("engine", True), ("notes", True), ("site", False)):
            status, text = served("/api/v1/user/repos", self.tokens["ada"], {"name": name, "private": private})
            assert status == 201, (status, text)
        shutil.rmtree(WORK / "clone", ignore_errors=True)
        self.git("init", "-q", "-b", "main", WORK / "clone", cwd="/")
        (WORK / "clone" / "file").write_bytes(random.Random(1).randbytes(200_000))
        self.git("add", ".")
        self.git("commit", "-q", "-m", "First")
        for name in ("engine", "notes", "site"):
            assert self.push(name)
        self.about = self.look()

    def git(self, *command, cwd=None, ok=True):
        return run("git", *command, cwd=cwd or WORK / "clone", env=CLIENT, ok=ok)

    def url(self, name, who="ada"):
        return f"http://x:{self.tokens[who]}@127.0.0.1:3000/ada/{name}"

    def push(self, name, timeout=300):
        """Pushes a new commit. True if Git was told that it worked; otherwise nobody knows."""
        self.count += 1
        ref = f"refs/heads/{'main' if name not in self.acknowledged else f'b{self.count % 5}'}"
        tree = self.git("write-tree").stdout.strip()
        new = self.git("commit-tree", "-p", "HEAD", "-m", f"Commit {self.count}", tree).stdout.strip()
        # All of them count, not only the last: one can have arrived and lost its answer, and the next
        # ones found nobody.
        self.open.setdefault((name, ref), []).append(new)
        # A stuck push can leave remote-http and send-pack waiting for one another.
        command = ["git", "push", "-q", "--force", self.url(name), f"{new}:{ref}"]
        with subprocess.Popen(command, cwd=WORK / "clone", env=CLIENT, start_new_session=True,
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as client:
            try:
                if client.wait(timeout) != 0:
                    return False
            except subprocess.TimeoutExpired:
                os.killpg(client.pid, signal.SIGKILL)
                raise AssertionError(f"push to {name} did not finish in {timeout} seconds") from None
        self.acknowledged.setdefault(name, {})[ref] = new
        del self.open[name, ref]
        return True

    def look(self):
        """What people see of accounts and repositories, without what changes with every push."""
        seen = {}
        for path in ("/api/v1/users/ada", "/api/v1/users/bob", "/api/v1/repos/ada/engine", "/api/v1/repos/ada/notes", "/api/v1/repos/ada/site"):
            for who in ("ada", "bob", None):
                status, text = served(path, self.tokens.get(who))
                answer = json.loads(text) if status == 200 else {}
                kept = ("id", "login", "email", "is_admin", "created", "full_name", "private", "default_branch", "object_format_name", "created_at", "clone_url", "permissions")
                seen[path, who] = (status, {k: answer[k] for k in kept if k in answer})
        assert seen["/api/v1/repos/ada/engine", None][0] == seen["/api/v1/repos/ada/engine", "bob"][0] == 404, "a private repository is not private"
        assert seen["/api/v1/repos/ada/site", None][0] == 200
        return seen

    def check(self):
        """Everything that was acknowledged is there, and nothing is damaged."""
        now = self.look()
        assert now == self.about, [(k, now[k], self.about[k]) for k in now if now[k] != self.about[k]]
        said = owner(PROGRAM, "doctor", "--full", ok=None)
        assert said.returncode == 0 and "PROBLEM" not in said.stdout, said.stdout
        # The directories are not named after the repositories. The first commit on main tells which is which.
        places = {owner("git", "-C", p, "rev-parse", "refs/heads/main").stdout.strip(): p for p in (DATA / "repositories").glob("*/*.git")}
        for name, refs in self.acknowledged.items():
            place = places[refs["refs/heads/main"]]
            owner("git", "-C", place, "fsck", "--full", "--no-dangling")
            there = dict(reversed(line.split()) for line in owner("git", "-C", place, "for-each-ref", "--format=%(objectname) %(refname)", "refs/heads").stdout.splitlines())
            for ref, new in refs.items():
                assert there.get(ref) in (new, *self.open.get((name, ref), [])), f"{ref} of {name} is {there.get(ref)}, and {new} was acknowledged"
            cloned = dict(reversed(line.split()) for line in self.git("ls-remote", self.url(name), "refs/heads/*").stdout.splitlines())
            assert cloned == there


def admin(*command, **more):
    return owner(PROGRAM, "admin", *command, **more).stdout


class Pushing:
    """Pushes all the time while something else happens, and notes for how long nobody answered."""

    def __init__(self, world):
        self.world, self.stop, self.told, self.longest, self.failed = world, threading.Event(), 0, 0.0, None

    def __enter__(self):
        self.thread = threading.Thread(target=self.work)
        self.thread.start()
        return self

    def work(self):
        last = time.monotonic()
        try:
            while not self.stop.is_set():
                if self.world.push(random.choice(("engine", "notes", "site"))):
                    self.told += 1
                    self.longest = max(self.longest, time.monotonic() - last)
                    last = time.monotonic()
                else:
                    time.sleep(0.05)
        except Exception as e:  # shown by whoever waits for this
            self.failed = e

    def __exit__(self, *_):
        self.stop.set()
        self.thread.join()
        if self.failed:
            raise self.failed


# --- Stopping the script in the middle ---


class Paused:
    """The script, stopped when it got to a step. It stays there until it is killed or goes on."""

    def __init__(self, step, release="new", *more):
        self.out = open(WORK / "paused.log", "w+", encoding="utf-8")
        self.process = subprocess.Popen(words(release, "--test-pause-at", step, *more), stdin=subprocess.DEVNULL, stdout=self.out, stderr=subprocess.STDOUT)
        end = time.monotonic() + 60
        while time.monotonic() < end:
            state = Path(f"/proc/{self.process.pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
            if state == "T":
                return
            assert state != "Z", f"it ended before {step}: {Path(self.out.name).read_text()}"
            time.sleep(0.02)
        raise AssertionError(f"it never got to {step}")

    def kill(self):
        self.process.kill()
        self.process.wait()
        self.out.close()

    def go_on(self):
        self.process.send_signal(signal.SIGCONT)
        self.process.wait()
        self.out.close()
        return self.process.returncode


def restart(*names):
    """As install.sh does it. systemd allows five starts in ten seconds, and a fast machine gets through more of these tests than that."""
    names = names or ("blood-source",)
    run("systemctl", "reset-failed", *names, ok=None)
    run("systemctl", "restart", *names)


def kill_server():
    pid = int(unit("MainPID"))
    if pid:
        with contextlib.suppress(ProcessLookupError):
            os.kill(pid, signal.SIGKILL)


def wipe():
    """Back to a machine that never had it. Only the tests do this; the script has no such option."""
    if PROGRAM.exists() or UNIT.exists():
        run("bash", INSTALL, "--uninstall")
    for path in (DATA, BACKUPS, CONFIG.parent, OWN):
        shutil.rmtree(path, ignore_errors=True)
    for name in ("blood-source", "git"):
        # A session of SSH that just ended can still be there for a moment.
        wait_until(lambda: run("userdel", name, ok=None).returncode in (0, 6))


class OldState:
    """An installation of the old version with people and pushes, that can be brought back."""

    def __init__(self):
        install("old")
        self.world = World()
        run("systemctl", "stop", "blood-source")
        run("cp", "-a", DATA, WORK / "saved")

    def bring_back(self):
        run("systemctl", "stop", "blood-source")
        if WORKER_UNIT.exists():
            run("systemctl", "disable", "--now", WORKER)
            WORKER_UNIT.unlink()
            run("systemctl", "daemon-reload")
        for path in (DATA, BACKUPS, OWN):
            shutil.rmtree(path, ignore_errors=True)
        run("cp", "-a", WORK / "saved", DATA)
        run("install", "-m", "755", RELEASES / "old.bin", PROGRAM)
        run("systemctl", "reset-failed", "blood-source", ok=None)
        run("systemctl", "start", "blood-source")
        wait_until(lambda: served()[0] == 200)
        self.world.acknowledged = {k: {"refs/heads/main": v["refs/heads/main"]} for k, v in self.world.acknowledged.items()}
        self.world.open = {}


def wait_until(true, seconds=20):
    end = time.monotonic() + seconds
    while not true():
        assert time.monotonic() < end, "waited in vain. " + run("journalctl", "-u", "blood-source", "-n", "20", "--no-pager", "-o", "cat").stdout
        time.sleep(0.05)


# --- The tests ---


def it_refuses_what_is_wrong_and_changes_nothing():
    before = fingerprint()
    for release, reason in {
        "no-signature": "has no file SHA256SUMS.sig", "wrong-signer": "signature of this release is wrong", "wrong-purpose": "signature of this release is wrong",
        "changed-sums": "signature of this release is wrong", "damaged": "is damaged", "wrong-sum": "is damaged", "cut-short": "is damaged",
        "missing": "has no file blood-source-", "other-machine": "has nothing for", "other-processor": "is for another processor", "not-running": "does not run on this machine",
    }.items():
        said = install(release, ok=False)
        assert reason in said and "Nothing was changed." in said, (release, said)
        unchanged(before)
    # Without a key of its own the script knows of no release, whatever it is given.
    said = run("bash", INSTALL, "--from", RELEASES / "new", ok=False).stdout
    assert "There is no release of Blood Source yet" in said and "Nothing was changed." in said, said
    said = run("bash", INSTALL, ok=False).stdout
    assert "There is no release of Blood Source yet" in said, said
    said = install("new", "--version", VERSION["none"], ok=False)
    assert "has nothing for" in said and f"in version {VERSION['none']}" in said, said
    unchanged(before)


def it_refuses_a_machine_that_is_too_old():
    # /usr/sbin comes before /usr/bin in the script, so these take the place of the real ones there.
    fakes = {
        "getconf": ("echo glibc 2.31", "needs glibc 2.34 or later. This system has 2.31"),
        "git": ("echo git version 2.39.5", "needs Git 2.43 or later. This is 2.39.5"),
        "ldconfig": ("echo libssl.so.1.1", "OpenSSL 3 is missing"),
        "uname": ("echo Linux riscv64", "This is Linux riscv64"),
    }
    for name, (script, reason) in fakes.items():
        path = Path("/usr/sbin") / name
        real = path.with_name("real-" + name)
        if path.exists() or path.is_symlink():
            path.rename(real)
        path.write_text(f"#!/bin/sh\n{script}\n")
        path.chmod(0o755)
        try:
            before = fingerprint()
            said = install(ok=False)
            assert reason in said, (name, said)
            unchanged(before)
        finally:
            path.unlink()
            if real.exists() or real.is_symlink():
                real.rename(path)


def half_a_script_does_nothing():
    whole = INSTALL.read_bytes()
    before = fingerprint()
    cuts = [len(whole) - n for n in (2, 3, 8, 12, 20)] + random.Random(3).sample(range(len(whole)), 25)
    for cut in cuts:
        half = WORK / "half.sh"
        half.write_bytes(whole[:cut])
        said = run("bash", half, "--from", RELEASES / "new", "--test-key", RELEASES / "key.pub", ok=None).stdout
        assert "==>" not in said, (cut, said)
    unchanged(before)
    said = run("sh", "-c", f"exec sh {INSTALL}", ok=None).stdout
    if os.path.realpath("/bin/sh").endswith("dash"):
        assert "Run it as: sudo bash install.sh" in said, said


class Releases(http.server.BaseHTTPRequestHandler):
    """Answers as GitHub does for a project with releases, or without."""

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        if self.path == "/releases/latest":
            self.send_response(302)
            tag = f"/tag/v{self.server.newest}" if self.server.newest else ""
            self.send_header("Location", f"http://127.0.0.1:{self.server.server_port}/releases{tag}")
            self.end_headers()
            return
        found = re.fullmatch(r"/releases/download/v([^/]+)/([^/]+)", self.path)
        file = RELEASES / f"web-{found[1]}" / found[2] if found else None
        if file and not file.exists():
            self.send_error(404)
            return
        data = file.read_bytes() if file else b"a page"
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        # One release breaks off in the middle of the file.
        self.wfile.write(data[:len(data) // 2] if file and found[1] == VERSION["cut"] and file.name.endswith(".gz") else data)

    def log_message(self, *_):
        pass


def it_downloads_the_newest_release():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Releases)
    server.newest = None
    threading.Thread(target=server.serve_forever, daemon=True).start()
    download = ["bash", INSTALL, "--test-source", f"http://127.0.0.1:{server.server_port}", "--test-key", RELEASES / "key.pub"]
    try:
        before = fingerprint()
        assert "There is no release of Blood Source yet" in run(*download, ok=False).stdout
        assert f"Could not download SHA256SUMS of version {VERSION['none']}" in run(*download, "--version", "v" + VERSION["none"], ok=False).stdout
        said = run(*download, "--version", VERSION["cut"], ok=False).stdout
        assert f"Could not download blood-source-{VERSION['cut']}" in said, said
        unchanged(before)
        # Signed files of another version, under the address of this one.
        assert "has nothing for" in run(*download, "--version", VERSION["foreign"], ok=False).stdout
        unchanged(before)
        server.newest = VERSION["new"]
        run(*download)
        assert is_new() and served()[0] == 200
    finally:
        server.shutdown()
        server.server_close()
        wipe()


def a_fresh_install():
    began = time.monotonic()
    said = install("new", "--public-url", "https://git.example.com")
    took = time.monotonic() - began
    print(f"        from nothing to ready in {took:.1f} s")
    assert took < 60, took
    assert served()[0] == 200 and f"Blood Source {VERSION['new']} runs at http://127.0.0.1:3000" in said, said
    assert 'public_url = "https://git.example.com"' in CONFIG.read_text()
    who = pwd.getpwnam("blood-source")
    assert (DATA.stat().st_uid, DATA.stat().st_mode & 0o7777) == (who.pw_uid, 0o700)
    assert (PROGRAM.stat().st_uid, PROGRAM.stat().st_mode & 0o7777) == (0, 0o755)
    assert (CONFIG.stat().st_uid, CONFIG.stat().st_gid, CONFIG.stat().st_mode & 0o7777) == (0, who.pw_gid, 0o640)
    assert unit("UnitFileState") == "enabled" and unit("FragmentPath") == str(UNIT)
    memory = int(next(line.split()[1] for line in Path("/proc/meminfo").read_text().splitlines() if line.startswith("MemTotal"))) * 1024
    assert unit("OOMPolicy") == "continue" and 0 < int(unit("MemoryMax")) < memory, (unit("OOMPolicy"), unit("MemoryMax"), memory)
    assert states() == ["active", "active"] and states("is-enabled") == ["enabled", "enabled"]
    the_worker_is_locked_in(first=True)
    assert unit("OOMPolicy", WORKER) == "continue" and int(unit("MemoryMax", WORKER)) + int(unit("MemoryMax")) < memory
    assert not list(Path("/usr/bin").glob(".blood*")) and not list(Path("/tmp").glob("blood-source-install*")) and not OWN.exists()
    # The link in the answer creates the first administrator, once.
    link = re.search(r"^  (https://git\.example\.com/setup#(\S+))$", said, re.M)
    assert link, said
    body = {"code": link[2], "name": "owner", "password": "a good long password"}
    status, text = served("/api/blood-source/v1/setup", body=body, origin="https://git.example.com")
    assert status == 201 and json.loads(text)["name"] == "owner", (status, text)
    print(f"        from nothing to the first administrator in {time.monotonic() - began:.1f} s")
    assert served("/api/blood-source/v1/setup", body=body, origin="https://git.example.com")[0] == 403
    restart()
    wait_until(lambda: served()[0] == 200)
    assert "/setup#" not in install()
    for name in ("blood-source", WORKER):
        shown = run("systemd-analyze", "security", "--no-pager", name).stdout.strip().splitlines()[-1]
        print("        systemd-analyze security:", shown.lstrip("→ "))


def installing_twice_changes_nothing():
    CONFIG.write_text(CONFIG.read_text() + "# a line of the owner\n")
    before, had = fingerprint(), pids()
    install()
    unchanged(before)
    assert pids() == had, "a service was restarted for nothing"
    assert not BACKUPS.exists()


def packing_steps_back(world):
    """Observe the actual Git that packs, with the system call filter of the server."""
    probe = Path("/usr/local/bin/measure-git")
    result = DATA / "priority"
    probe.write_text("""#!/usr/bin/python3
import ctypes
import os
import resource
import select
import sys
if "pack-objects" in sys.argv:
    # The priority is lowered before the refs are written.
    assert select.select([0], [], [], 30)[0]
    get_io = {"x86_64": 252, "aarch64": 31}[os.uname().machine]
    priority = ctypes.CDLL(None).syscall(get_io, 1, 0)
    with open("/var/lib/blood-source/priority", "a") as out:
        print(os.getpriority(os.PRIO_PROCESS, 0), priority >> 13, resource.getrlimit(resource.RLIMIT_DATA)[0], resource.getrlimit(resource.RLIMIT_CPU)[0], file=out)
os.execv("/usr/bin/git", ["git", *sys.argv[1:]])
""")
    probe.chmod(0o755)
    before = CONFIG.read_text()
    limit = Path("/run/systemd/system/blood-source.service.d/room.conf")
    limit.parent.mkdir(exist_ok=True)
    limit.write_text("[Service]\nMemoryMax=1600M\n")
    run("systemctl", "daemon-reload")
    CONFIG.write_text(before + f'[git]\nprogram = "{probe}"\n')
    restart("blood-source")
    wait_until(lambda: served()[0] == 200)
    assert served("/api/v1/admin/cron/git_gc_repos", world.tokens["ada"], {})[0] == 204
    wait_until(lambda: result.exists() and result.read_text().strip())
    nice, io, memory, seconds = map(int, result.read_text().splitlines()[0].split())
    assert nice == 19 and io == 3 and 0 < memory <= 800 * 1024 * 1024 and 0 < seconds <= 4 * 3600, (nice, io, memory, seconds)
    print(f"        packing under systemd: nice {nice}, I/O class {io}, data limit {memory}, {seconds} s of processor time")
    CONFIG.write_text(before)
    limit.unlink()
    run("systemctl", "daemon-reload")
    restart("blood-source")
    wait_until(lambda: served()[0] == 200)
    probe.unlink()
    result.unlink()


def the_service_does_all_its_work():
    """Hooks, sockets, maintenance and backup work with everything that the unit takes away."""
    world = World()
    for name in ("engine", "engine", "notes"):
        assert world.push(name)
    world.git("clone", "-q", world.url("engine"), WORK / "cloned", cwd="/")
    shutil.rmtree(WORK / "cloned")
    merging_and_webhooks_work(world)
    small_pictures_and_archives_work(world)
    packing_steps_back(world)
    owner(PROGRAM, "maintenance", "run", "--full")
    owner(PROGRAM, "activity", "rebuild")
    run("install", "-d", "-m", "700", "-o", "blood-source", BACKUPS)
    made = json.loads(owner(PROGRAM, "backup", BACKUPS, "--json").stdout)
    owner(PROGRAM, "backup", "verify", made["path"])
    # Without this file, nobody can read the secrets of webhooks after a restore.
    kept = list(Path(made["path"]).rglob("secret-key"))
    assert [k.read_bytes() for k in kept] == [(DATA / "secret-key").read_bytes()] and kept[0].stat().st_mode & 0o077 == 0
    world.check()
    the_worker_is_locked_in()
    a_job_sees_one_repository(world)
    world.check()
    log = run("journalctl", "-u", "blood-source", "-u", WORKER, "--no-pager", "-o", "cat").stdout
    bad = [line for line in log.splitlines() if re.search(r" (ERROR|WARN) |[Pp]ermission denied|not permitted", line) and " setup: " not in line]
    assert not bad, bad[:10]
    # It really is locked in: what it starts cannot write elsewhere.
    for pid in pids():
        for path in ("/etc/x", "/usr/bin/x", "/home/x", "/var/lib/x"):
            run("nsenter", "--target", pid, "--mount", "--", "touch", path, ok=False)
        status = Path(f"/proc/{pid}/status").read_text()
        assert "CapBnd:\t0000000000000000" in status and "NoNewPrivs:\t1" in status and "Seccomp:\t2" in status
    the_worker_is_locked_in()
    return world


def small_pictures_and_archives_work(world):
    """For these the server, or its Git, starts this program once more: for a picture, and as the filter of Git LFS."""
    def ask(method, path, data=None, kind="application/octet-stream"):
        # As Git and git-lfs sign in. The API takes it too.
        who = "Basic " + base64.b64encode(f"ada:{world.tokens['ada']}".encode()).decode()
        request = urllib.request.Request(WEB + path, data=data, method=method, headers={"Authorization": who, "Content-Type": kind})
        with urllib.request.urlopen(request, timeout=30) as answer:
            return answer.read()

    def chunk(name, data):
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))

    picture = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1200, 600, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress((b"\0" + b"\xc8\x1e\x1e" * 1200) * 600)) + chunk(b"IEND", b"")
    file = json.loads(ask("POST", "/api/blood-source/v1/repos/ada/engine/attachments?name=shot.png", picture))
    small = ask("GET", f"/ada/engine/attachments/{file['uuid']}?preview=320")
    # The whole picture comes instead if no small one could be made.
    assert small.startswith(b"\xff\xd8") and len(small) != len(picture), small[:60]

    large = random.Random(2).randbytes(300_000)
    name = hashlib.sha256(large).hexdigest()
    ask("PUT", f"/ada/engine.git/info/lfs/objects/{name}/{len(large)}", large)
    pointer = f"version https://git-lfs.github.com/spec/v1\noid sha256:{name}\nsize {len(large)}\n".encode()
    for path, data in ((".gitattributes", b"*.blob filter=lfs diff=lfs merge=lfs -text\n"), ("large.blob", pointer)):
        words = {"content": base64.b64encode(data).decode(), "message": f"Add {path}", "branch": "release"}
        ask("POST", f"/api/v1/repos/ada/engine/contents/{path}", json.dumps(words).encode(), "application/json")
    (WORK / "archive.tar.gz").write_bytes(ask("GET", "/ada/engine/archive/release.tar.gz"))
    with tarfile.open(WORK / "archive.tar.gz") as archive:
        found = {m.name.split("/", 1)[-1]: archive.extractfile(m).read() for m in archive if m.isfile()}
    assert found["large.blob"] == large, found["large.blob"][:200]


def merging_and_webhooks_work(world):
    """A merge request that is merged, and a webhook whose secret is encrypted with the key beside the database."""
    def ask(path, body, wanted=(200, 201)):
        status, text = served("/api/v1/repos/ada/engine/" + path, world.tokens["ada"], body)
        assert status in wanted, (path, status, text)
        return json.loads(text) if text else None

    # Beside main, because the world knows where that has to be.
    ask("branches", {"new_branch_name": "release", "old_ref_name": "main"})
    ask("contents/merged.txt", {"content": "bWVyZ2VkCg==", "message": "Add a file", "branch": "release", "new_branch": "topic"})
    issue = ask("issues", {"title": "A file is missing"})["number"]
    number = ask("pulls", {"head": "topic", "base": "release", "title": "Add a file", "body": f"Closes #{issue}"})["number"]
    ask(f"pulls/{number}/merge", {"Do": "merge"})
    status, text = served("/api/v1/repos/ada/engine/raw/merged.txt?ref=release", world.tokens["ada"])
    assert (status, text) == (200, "merged\n"), (status, text)
    secret = "a secret of a webhook"
    ask("hooks", {"type": "forgejo", "active": False, "events": ["push"], "config": {"url": "https://example.org/hook", "content_type": "json", "secret": secret}})
    key = DATA / "secret-key"
    assert (key.stat().st_mode & 0o777, key.owner()) == (0o600, "blood-source")
    assert not any(secret.encode() in f.read_bytes() for f in DATA.glob("blood-source.db*"))


def uninstalling_keeps_the_data(world):
    run("systemctl", "stop", "blood-source")
    before = {p: p.stat().st_mtime_ns for p in DATA.rglob("*") if p.is_file()}
    said = run("bash", INSTALL, "--uninstall").stdout
    assert str(DATA) in said and str(BACKUPS) in said and "/etc/blood-source" in said, said
    assert states() == ["inactive", "inactive"] and not list(UNIT.parent.glob("blood-source*"))
    assert not list(Path("/etc/systemd/system/multi-user.target.wants").glob("blood-source*"))
    assert not PROGRAM.exists() and not UNIT.exists() and not OWN.exists() and served()[0] is None
    assert unit("LoadState") == "not-found" and not Path("/etc/systemd/system/multi-user.target.wants/blood-source.service").is_symlink()
    assert before == {p: p.stat().st_mtime_ns for p in DATA.rglob("*") if p.is_file()}
    assert "a line of the owner" in CONFIG.read_text() and list(BACKUPS.iterdir())
    run("bash", INSTALL, "--uninstall")  # once more does no harm
    install()
    world.check()


def fresh():
    a_fresh_install()
    installing_twice_changes_nothing()
    uninstalling_keeps_the_data(the_service_does_all_its_work())
    wipe()


def a_killed_first_install_is_finished_by_the_next():
    for step in FRESH_STEPS:
        Paused(step).kill()
        said = install()
        assert is_new() and served()[0] == 200 and states("is-enabled") == ["enabled", "enabled"] and states() == ["active", "active"], step
        assert "http://127.0.0.1:3000/setup#" in said and "ssh -L 3000:127.0.0.1:3000" in said, (step, said)
        assert not list(Path("/usr/bin").glob(".blood*")), step
        wipe()


def data_without_a_program_is_backed_up_and_taken_over():
    """Removed with the old version, installed again with the new one."""
    install("old")
    world = World()
    run("bash", INSTALL, "--uninstall")
    said = install()
    assert "There is data in /var/lib/blood-source but no program" in said, said
    assert len(list(BACKUPS.glob("blood-source-*Z"))) == 2
    world.check()
    wipe()


def the_upgrade_with_people_pushing():
    install("old")
    assert not WORKER_UNIT.exists()
    world = World()
    with Pushing(world) as pushing:
        wait_until(lambda: pushing.told > 3)
        before = pushing.told
        began = time.monotonic()
        said = install()
        took = time.monotonic() - began
        after = pushing.told
        wait_until(lambda: pushing.told > after + 3)
    print(f"        {took:.1f} s, {pushing.told} pushes acknowledged, {after - before} of them during it, longest wait for one {pushing.longest:.1f} s")
    assert is_new(), said
    world.check()
    made = sorted(BACKUPS.glob("blood-source-*Z"))
    assert len(made) == 2 and all(str(m) in said for m in made), (made, said)
    for one in made:
        owner(PROGRAM, "backup", "verify", one)
    # Before the update the server makes a snapshot of its own.
    assert list((DATA / "snapshots").iterdir())
    kept = list(OWN.glob("previous/*/blood-source"))
    assert [k.read_bytes() for k in kept] == [(RELEASES / "old.bin").read_bytes()] and not (OWN / "upgrade").exists()
    merging_and_webhooks_work(world)
    # The old version had no worker.
    assert states() == ["active", "active"] and states("is-enabled") == ["enabled", "enabled"]
    the_worker_works()
    world.check()
    return world


def no_way_back_by_accident(world):
    """An older version is refused, by its number and by the database."""
    before, pid = fingerprint(), unit("MainPID")
    said = install("older", ok=False)
    assert f"Version {VERSION['new']} is installed, and this is the older version {VERSION['older']}" in said, said
    said = install("old", ok=False)
    assert ("is newer than this program" if VERSION["old"] == VERSION["new"] else "is the older version") in said and "Nothing was changed." in said, said
    unchanged(before)
    assert unit("MainPID") == pid
    world.check()


def one_at_a_time():
    """Two at once: the second waits, gives up and changes nothing. Here the first one holds still."""
    first = Paused("fetched")
    try:
        said = install(ok=False)
        assert "Another install.sh is running" in said, said
    finally:
        assert first.go_on() == 0


def upgrade():
    world = the_upgrade_with_people_pushing()
    no_way_back_by_accident(world)
    wipe()


def a_backup_that_fails_stops_the_upgrade():
    old = OldState()
    old.bring_back()
    small = WORK / "small"
    small.mkdir()
    for size, reason in ((200_000, "There is no good backup"), (20_000_000, "The second backup failed")):
        run("mount", "-t", "tmpfs", "-o", f"size={size},mode=700,uid={pwd.getpwnam('blood-source').pw_uid}", "tmpfs", small)
        try:
            pid = unit("MainPID")
            if size == 200_000:
                said = install("new", "--backup-dir", small, ok=False)
            else:
                # The disk fills up after the first backup, when the server has just stopped.
                paused = Paused("stopped", "new", "--backup-dir", str(small))
                run("sh", "-c", f"cat /dev/zero > {small}/full", ok=None)
                assert paused.go_on() != 0
                said = (WORK / "paused.log").read_text()
            assert reason in said and "nothing was upgraded" in said, said
            assert PROGRAM.read_bytes() == (RELEASES / "old.bin").read_bytes()
            wait_until(lambda: served()[0] == 200)
            assert (unit("MainPID") == pid) == (size == 200_000), "restarted for nothing, or not at all"
            assert old.world.push("engine")
            old.world.check()
        finally:
            run("umount", small)
    said = install("new", "--backup-dir", small / "not-mounted" / "x", ok=False)
    assert "Could not create" in said, said
    # With enough room it goes through.
    install()
    assert is_new()
    old.world.check()


def commands_to_go_back(said, last="systemctl enable --now blood-source"):
    """What somebody pastes, as one piece. An old version without a worker gets none."""
    lines = said[said.index("To go back:"):said.index("Paste all of it")].splitlines()[1:]
    block = [line for line in lines if line.startswith("  ")]
    assert [line.strip() for line in block[:3]] == ["(", "set -e", f"systemctl disable --now blood-source {WORKER}"], block
    assert [line.strip() for line in block[-2:]] == [last, ")"], block
    return "\n".join(block) + "\n"


def go_back(said, ok=True, **more):
    """As in a terminal: the shell reads the lines, and goes on after a mistake."""
    return run("bash", input=commands_to_go_back(said, **more), cwd="/root", ok=ok).stdout


def a_new_version_that_does_not_start_can_be_undone():
    """The commands that the script prints are run as they stand there, from the home of root."""
    old = OldState()
    for release, reason in (("broken-early", "has not changed the database"), ("broken-late", "has already updated the database")):
        old.bring_back()
        assert old.world.push("notes")
        said = install(release, "--wait", "20", ok=False)
        assert "is not ready" in said and reason in said, said
        # Installing the old version over it is no way back once the database is updated.
        go_back(said)
        wait_until(lambda: served()[0] == 200)
        assert PROGRAM.read_bytes() == (RELEASES / "old.bin").read_bytes()
        old.world.check()
        assert bool(list(DATA.parent.glob("blood-source.moved-away-*"))) == (release == "broken-late")
        # After that, or straight from the broken version, a good one goes in.
        install()
        assert is_new()
        old.world.check()
    old.bring_back()
    install("broken-late", "--wait", "20", ok=False)
    install("fixed")
    assert served()[0] == 200
    old.world.check()
    for path in DATA.parent.glob("blood-source.moved-away-*"):
        shutil.rmtree(path)


def going_back_puts_everything_back_or_stops():
    """The unit of the old version comes back as well, and after a command that fails, nothing starts."""
    old = OldState()
    old.bring_back()
    UNIT.write_text(UNIT.read_text() + "# of the old version\n")
    run("systemctl", "daemon-reload")
    said = install("broken-late", "--wait", "20", ok=False)
    assert "of the old version" not in UNIT.read_text()
    backup = re.search(r"restore --data \S+ (\S+)", said)[1]
    os.rename(backup, backup + ".elsewhere")
    go_back(said, ok=False)
    assert served()[0] is None and unit("ActiveState") != "active"
    assert unit("UnitFileState") == "disabled", "it would start at boot"
    assert (DATA / "blood-source.db").exists() and not list(DATA.parent.glob("blood-source.moved-away-*")), "the data is not in its place"
    os.rename(backup + ".elsewhere", backup)
    go_back(said)
    assert unit("UnitFileState") == "enabled" and not list(DATA.parent.glob("blood-source.restored-*"))
    wait_until(lambda: served()[0] == 200)
    assert "of the old version" in UNIT.read_text() and unit("NeedDaemonReload") == "no"
    old.world.check()
    for path in DATA.parent.glob("blood-source.moved-away-*"):
        shutil.rmtree(path)

    # Data in a directory whose name a shell would take apart, and a database that no program can read.
    old.bring_back()
    place = Path("/srv/of ada & bob")
    run("systemctl", "stop", "blood-source")
    shutil.move(DATA, place)
    text = CONFIG.read_text()
    CONFIG.write_text(f'data = "{place}"\n' + text)
    drop = Path("/etc/systemd/system/blood-source.service.d")
    drop.mkdir()
    (drop / "own.conf").write_text('[Service]\nReadWritePaths="/srv/of ada & bob"\n')
    run("systemctl", "daemon-reload")
    run("systemctl", "start", "blood-source")
    wait_until(lambda: served()[0] == 200)
    paused = Paused("swapped", "broken-early", "--wait", "20")
    (place / "blood-source.db").write_bytes(b"no database " * 1000)
    assert paused.go_on() != 0
    said = (WORK / "paused.log").read_text()
    assert "has already updated" not in said and "not because of an update" in said and "is not a database" in said, said
    go_back(said)
    wait_until(lambda: served()[0] == 200)
    owner(PROGRAM, "doctor", "--full")
    # The worker finds that directory as well.
    install()
    the_worker_works(place)
    before = fingerprint()
    install()
    unchanged(before)
    assert owner("git", "-C", next((place / "repositories").glob("*/*.git")), "rev-parse", "refs/heads/main").stdout
    shutil.rmtree(drop)
    CONFIG.write_text(text)
    wipe()
    for path in place.parent.glob(place.name + "*"):
        shutil.rmtree(path)


def failures():
    a_backup_that_fails_stops_the_upgrade()
    wipe()
    shutil.rmtree(WORK / "saved")
    a_new_version_that_does_not_start_can_be_undone()
    wipe()
    shutil.rmtree(WORK / "saved")
    going_back_puts_everything_back_or_stops()


def backups_at(place=BACKUPS):
    return sorted(p for p in place.iterdir() if re.fullmatch(r"blood-source-\d{8}T\d{9}Z", p.name))


def backups_are_never_deleted():
    """Not by an upgrade that failed, not by one that was cut short when it was nearly done, and not on request."""
    install("old")
    world = World()
    install("broken-late", "--wait", "20", ok=False)
    paused = Paused("ready", "fixed")
    paused.kill()
    # The new version runs. People push, and somebody makes a backup in the same directory.
    assert world.push("engine")
    newest = Path(json.loads(owner(PROGRAM, "backup", BACKUPS, "--json").stdout)["path"])
    before = backups_at()
    assert len(before) == 5 and before[-1] == newest
    # Nor is anything written through a link that the user of the service can make there.
    other = DATA / "of-somebody"
    other.write_text("of somebody\n")
    shutil.chown(other, "blood-source")
    lock = BACKUPS / ".blood-source-backup.lock"
    lock.unlink(missing_ok=True)
    lock.symlink_to(other)
    install("fixed")
    assert set(before) <= set(backups_at()), f"deleted: {set(before) - set(backups_at())}"
    assert other.read_text() == "of somebody\n", "it wrote through the link"
    other.unlink()
    lock.unlink()
    owner(PROGRAM, "backup", "verify", newest)
    world.check()
    assert "There is no option --keep" in install("fixed", "--keep", "1", ok=False)
    wipe()


def the_script_removes_only_what_it_made():
    install("old")
    world = World()
    before = fingerprint()
    pid = unit("MainPID")
    link = Path("/var/backups/elsewhere")
    link.symlink_to("/usr/lib")
    before = fingerprint()
    for place in ("/usr/lib/blood-source/previous/backups", "/usr/lib/blood-source", "/usr/lib", "/var/backups/elsewhere/blood-source/x", "/var/lib/blood-source/backups",
                  "/var/lib/../lib", "/var/lib", "/usr/bin/backups", "/etc/blood-source"):
        said = install("new", "--backup-dir", place, ok=False)
        assert "Backups cannot go to" in said and "Nothing was changed." in said, (place, said)
        unchanged(before)
    link.unlink()
    assert unit("MainPID") == pid
    # Beside the data is fine.
    beside = Path("/var/lib/blood-source-backups")
    install("new", "--backup-dir", beside)
    assert backups_at(beside)
    # Something in the directory of the script that it does not know, with names as it gives them too.
    mine = [OWN / "previous/backups/a", OWN / "previous/1.0.0-0123456789ab/blood-source", OWN / "previous/1.0.0-ba9876543210/of-somebody", OWN / "note",
            OWN / "previous/1.0.0-aaaaaaaaaaaa/blood-source.service"]
    for path in mine:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("of somebody\n")
    install("fixed")
    assert all(p.exists() for p in mine) and len(list(OWN.glob("previous/*/blood-source"))) == 2
    said = run("bash", INSTALL, "--uninstall").stdout
    assert all(p.exists() for p in mine) and f"other      {OWN}" in said and len(list(OWN.glob("previous/*/blood-source"))) == 1, said
    install("fixed")
    world.check()
    shutil.rmtree(beside)
    wipe()


def settings_that_nobody_loaded_yet():
    """What counts is what the next start will use, and that has to lead to the data of now."""
    install("old")
    world = World()
    drop = Path("/etc/systemd/system/blood-source.service.d")
    drop.mkdir()
    other = Path("/srv/other")
    run("install", "-d", "-m", "700", "-o", "blood-source", other)
    text = CONFIG.read_text()

    def still_as_before(pid):
        CONFIG.write_text(text)
        assert unit("MainPID") == pid and PROGRAM.read_bytes() == (RELEASES / "old.bin").read_bytes() and not list(other.iterdir())
        world.check()

    pid = unit("MainPID")
    (drop / "own.conf").write_text(f"[Service]\nEnvironment=BLOOD_SOURCE_DATA={other}\nReadWritePaths={other}\n")
    # Older versions of systemd do not even say that they would have to read this.
    assert "BLOOD_SOURCE_DATA" not in unit("Environment")
    said = install(ok=False)
    assert "gets BLOOD_SOURCE_DATA from its unit" in said and "Nothing was changed." in said, said
    still_as_before(pid)

    # An empty directory in the settings, while the server runs with the real one.
    (drop / "own.conf").write_text(f"[Service]\nReadWritePaths={other}\n")
    CONFIG.write_text(f'data = "{other}"\n' + text)
    said = install(ok=False)
    assert "has its data in /var/lib/blood-source, but" in said and "Nothing was changed." in said, said
    still_as_before(pid)
    # The same when it does not run.
    run("systemctl", "stop", "blood-source")
    CONFIG.write_text(f'data = "{other}"\n' + text)
    said = install(ok=False)
    assert "but there is in /var/lib/blood-source" in said and "Nothing was changed." in said and served()[0] is None, said
    # And another installation.
    CONFIG.write_text(text)
    run("systemctl", "start", "blood-source")
    wait_until(lambda: served()[0] == 200)
    CONFIG.write_text(f'data = "{other}"\n' + text)
    owner(PROGRAM, "migrate", "--data", other)
    said = install(ok=False)
    assert "has its data in /var/lib/blood-source, but" in said, said
    CONFIG.write_text(text)
    shutil.rmtree(other)
    run("install", "-d", "-m", "700", "-o", "blood-source", other)
    still_as_before(unit("MainPID"))

    # Changed in the middle of an upgrade, when everything had been checked.
    for where, wrong in ((drop / "own.conf", f"[Service]\nEnvironment=BLOOD_SOURCE_DATA={other}\nReadWritePaths={other}\n"), (CONFIG, f'data = "{other}"\n' + text)):
        right = where.read_text()
        for step in ("staged", "kept", "stopped", "stopped-backup"):
            pid = unit("MainPID")
            paused = Paused(step)
            where.write_text(wrong)
            assert paused.go_on() != 0
            said = (WORK / "paused.log").read_text()
            assert "nothing was upgraded" in said, said
            if step in ("staged", "kept"):
                assert "The server was not touched" in said and unit("MainPID") == pid and not list(other.iterdir()), said
                where.write_text(right)
                still_as_before(pid)
                continue
            assert "The settings changed while this ran" in said and "The server is stopped" in said, said
            assert served()[0] is None and PROGRAM.read_bytes() == (RELEASES / "old.bin").read_bytes() and not list(other.iterdir())
            assert not WORKER_UNIT.exists(), "the old version has no worker"
            # Again with the wrong ones: still nothing starts.
            assert "Nothing was changed." in install(ok=False)
            assert served()[0] is None and not list(other.iterdir())
            where.write_text(right)
            install("old")
            wait_until(lambda: served()[0] == 200)
            assert PROGRAM.read_bytes() == (RELEASES / "old.bin").read_bytes()
            world.check()
    install()
    assert is_new()
    world.check()
    shutil.rmtree(drop)
    shutil.rmtree(other)
    wipe()


def ssh_works(world):
    if not (WORK / "key").exists():
        run("ssh-keygen", "-q", "-N", "", "-t", "ed25519", "-f", WORK / "key")
        shutil.copy(WORK / "key.pub", "/run/key.pub")
        os.chmod("/run/key.pub", 0o644)
        admin("key", "add", "ada", "/run/key.pub")
    CLIENT["GIT_SSH_COMMAND"] = f"ssh -F none -i {WORK}/key -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR"
    return world.git("ls-remote", "git@127.0.0.1:ada/engine", ok=None).returncode == 0


def setting_up_ssh_can_be_killed():
    snippet = Path("/etc/ssh/sshd_config.d/40-blood-source.conf")
    service = "sshd" if run("systemctl", "show", "-p", "LoadState", "--value", "sshd").stdout.strip() == "loaded" else "ssh"
    run("ssh-keygen", "-A")
    run("systemctl", "start", service)
    install()
    world = World()
    text = CONFIG.read_text()
    socket = '\n[ssh]\nsocket = "/run/blood-source/ssh.sock"\n'

    # The settings have the socket, and the server never heard of it.
    CONFIG.write_text(text + socket)
    install("new", "--ssh")
    assert ssh_works(world), "it said that all is well, but there is no socket"
    CONFIG.write_text(text)
    snippet.unlink()
    restart()
    wait_until(lambda: served()[0] == 200)
    # The script itself, killed at the same place.
    Paused("ssh-written", "new", "--ssh").kill()
    install("new", "--ssh")
    assert ssh_works(world) and CONFIG.read_text().count("[ssh]") == 1

    # A snippet that was there before, and ours, which this sshd refuses.
    for before in ("# of the owner\n" + snippet.read_text(), None):
        snippet.unlink(missing_ok=True)
        if before:
            snippet.write_text(before)
        paused = Paused("snippet", "new", "--ssh")
        snippet.write_text("NoSuchSetting yes\n")
        paused.kill()
        run("sshd", "-t", ok=False)
        said = install()  # any run puts it right, also one without --ssh
        assert (snippet.read_text() if snippet.exists() else None) == before, said
        run("sshd", "-t")
        restart(service)
        assert not OWN.exists()
    install("new", "--ssh")
    assert ssh_works(world)
    # The files cannot be put back: then what was saved stays, and sshd is left alone, until it works.
    before = snippet.read_text()
    paused = Paused("snippet", "new", "--ssh")
    snippet.write_text("NoSuchSetting yes\n")
    run("mount", "--bind", snippet.parent, snippet.parent)
    run("mount", "-o", "remount,bind,ro", snippet.parent)
    try:
        paused.process.send_signal(signal.SIGHUP)
        assert paused.go_on() != 0
        said = (WORK / "paused.log").read_text()
        assert (OWN / "sshd.before").exists() and (OWN / "sshd.before").read_text() == before, "what was saved is gone"
        assert "could not be put back" in said and ssh_works(world), said
        assert "could not be put back" in install(ok=False) and (OWN / "sshd.before").exists() and ssh_works(world)
    finally:
        run("umount", snippet.parent)
    # Somebody else's mistake: the same, although our file is right again.
    bad = snippet.with_name("10-bad.conf")
    bad.write_text("NoSuchSetting yes\n")
    assert "a mistake that is not from Blood Source" in install(ok=False) and (OWN / "sshd.before").exists() and ssh_works(world)
    bad.unlink()
    install()
    assert snippet.read_text() == before and not (OWN / "sshd.before").exists()
    run("sshd", "-t")
    assert ssh_works(world)
    # Told to stop, such as by a lost connection, it puts everything back itself.
    paused = Paused("snippet", "new", "--ssh")
    snippet.write_text("NoSuchSetting yes\n")
    paused.process.send_signal(signal.SIGHUP)
    assert paused.go_on() != 0
    run("sshd", "-t")
    assert ssh_works(world)
    # A release with a snippet that sshd refuses never gets into its settings.
    before = snippet.read_text()
    said = install("bad-snippet", "--ssh", ok=False)
    assert "would not accept the new settings" in said and snippet.read_text() == before, said
    assert ssh_works(world)
    wipe()


def killed_at(old, step, server_too):
    old.bring_back()
    assert old.world.push("engine") and old.world.push("notes")
    paused = Paused(step)
    # Somebody pushes until the very end, if the server still runs.
    old.world.push("engine")
    if server_too:
        kill_server()
    paused.kill()
    said = install()
    assert is_new() and served()[0] == 200 and states() == ["active", "active"], said
    old.world.check()
    assert not (OWN / "upgrade").exists() and not list(Path("/usr/bin").glob(".blood*"))
    assert old.world.push("site")


def killed_script():
    old = OldState()
    for step in UPGRADE_STEPS:
        killed_at(old, step, server_too=False)
    # Between making the directory for backups and giving it to the user of the service.
    old.bring_back()
    BACKUPS.mkdir(mode=0o700)
    (BACKUPS / "of somebody").touch()
    assert "cannot write to" in install(ok=False) and BACKUPS.stat().st_uid == 0 and served()[0] == 200
    (BACKUPS / "of somebody").unlink()
    install()
    assert is_new() and list(BACKUPS.glob("blood-source-*Z"))
    old.world.check()


def killed_both():
    old = OldState()
    for step in UPGRADE_STEPS:
        killed_at(old, step, server_too=True)


def killed_anywhere():
    """At a random moment, with everything the script started, while somebody pushes. Then once more."""
    seed = int(os.environ.get("BLOOD_SOURCE_TEST_SEED") or random.randrange(1 << 32))
    print(f"        BLOOD_SOURCE_TEST_SEED={seed}")
    rng = random.Random(seed)
    old = OldState()
    old.bring_back()
    began = time.monotonic()
    install()
    whole = time.monotonic() - began
    for _ in range(10):
        old.bring_back()
        with Pushing(old.world):
            for _ in range(2):
                process = subprocess.Popen(words("new"), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
                with contextlib.suppress(subprocess.TimeoutExpired):
                    process.wait(rng.uniform(0, whole))
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(process.pid, signal.SIGKILL)
                process.wait()
                if rng.random() < 0.5:
                    kill_server()
            install()
        assert is_new() and served()[0] == 200
        old.world.check()


def the_server_outlives_a_child_without_memory():
    """The kernel ends a program that Git started, because the service has no memory left for it.

    By itself the server gives Git less than the service has, and then Git is refused memory before that."""
    install()
    world = World()
    drop = Path("/etc/systemd/system/blood-source.service.d")
    hook = DATA / "hooks" / "reference-transaction"

    def starve(more=""):
        drop.mkdir(exist_ok=True)
        (drop / "memory.conf").write_text(f"[Service]\nMemoryMax=300M\nMemorySwapMax=0\nEnvironment=BLOOD_SOURCE_GIT_MEMORY_MB=1024\n{more}")
        run("systemctl", "daemon-reload")
        restart()
        wait_until(lambda: served()[0] == 200)
        # After a start the server looks after its repositories. If the kernel ended a Git of that as well, `doctor` would name
        # the repository, and rightly. This waits until nothing is left to do.
        owner(PROGRAM, "maintenance", "run")
        events = Path("/sys/fs/cgroup" + unit("ControlGroup")) / "memory.events"
        before = dict(line.split() for line in events.read_text().splitlines())["oom_kill"]
        # Git runs this one of its hooks by itself. There is no end of a line, so tail keeps everything.
        hook.write_text("#!/bin/sh\ntail /dev/zero\n")
        hook.chmod(0o755)
        os.chown(hook, DATA.stat().st_uid, DATA.stat().st_gid)
        pid = unit("MainPID")
        ended = deaths()
        answers = []
        stop = threading.Event()

        def asking():
            while not stop.is_set():
                answers.append(served()[0])
                time.sleep(0.02)

        asker = threading.Thread(target=asking)
        asker.start()
        try:
            world.push("engine", timeout=60)
            if more:
                wait_until(lambda: unit("MainPID") != pid)
            else:
                # Keep sampling after the push. If the kernel also took the server,
                # wait for the journal entry that distinguishes a kill from a stop.
                at = len(answers)
                wait_until(lambda: len(answers) > at + 10 or unit("MainPID") != pid)
                if unit("MainPID") != pid:
                    wait_until(lambda: deaths() > ended)
        finally:
            stop.set()
            asker.join()
            hook.unlink(missing_ok=True)
        # With the server its group went as well, and the new one counts from zero. Then deaths() shows what was ended.
        if deaths() == ended and events.exists():
            assert int(dict(line.split() for line in events.read_text().splitlines())["oom_kill"]) > int(before) or more, "nothing was ended, so this shows nothing"
        return pid, unit("MainPID"), answers, deaths() - ended

    def deaths():
        """How often the server itself was killed, and not stopped by systemd."""
        return run("journalctl", "-u", "blood-source", "--no-pager", "-o", "cat").stdout.count("Main process exited, code=killed, status=9/KILL")

    survived = tries = 0
    # On the machines of CI the kernel took the server as well in 9 of 30 tries.
    while tries < 5 or (not survived and tries < 15):
        tries += 1
        before, after, answers, killed = starve()
        if killed:
            # The kernel chooses, and at times it takes the server as well. Then it has to come back.
            wait_until(lambda: unit("MainPID") not in ("0", before) and served()[0] == 200)
        else:
            assert before == after and set(answers) == {200} and len(answers) > 10, (before, after, answers)
            survived += 1
        assert world.push("engine")
        world.check()
    print(f"        the same process went on answering {survived} times of {tries}" + (", and came back after the kernel had ended it too" if survived < tries else ""))
    assert survived, "the server never outlived it"
    # Without the line in the unit it would not be so.
    before, after, answers, _ = starve("OOMPolicy=stop\n")
    assert before != after, "OOMPolicy= makes no difference here"
    shutil.rmtree(drop)
    run("systemctl", "daemon-reload")
    restart()
    wait_until(lambda: served()[0] == 200)
    # And if it is the server that has to go, systemd brings it back.
    before = unit("MainPID")
    kill_server()
    wait_until(lambda: unit("MainPID") not in ("0", before) and served()[0] == 200)
    assert world.push("engine")
    world.check()


def each_of_them_stops_and_starts_alone():
    """The other one goes on, nothing has to be killed, and `doctor` finds nothing in the way they stand beside each other."""
    names = ("blood-source", WORKER)
    for name, other in (names, names[::-1]):
        goes_on = unit("MainPID", other)
        restart(name)
        wait_until(lambda: served()[0] == 200)
        the_worker_works()
        run("systemctl", "stop", name)
        assert [unit(what, name) for what in ("ActiveState", "Result", "ExecMainCode", "ExecMainStatus")] == ["inactive", "success", "1", "0"], run("systemctl", "status", name, ok=None).stdout
        assert unit("MainPID", other) == goes_on, f"{other} did not go on"
        run("systemctl", "start", name)
        wait_until(lambda: served()[0] == 200)
        the_worker_works()
    server = (DATA / "work/server.sock").stat()
    who = pwd.getpwnam(WORKER)
    assert (server.st_uid, server.st_gid, server.st_mode & 0o777) == (pwd.getpwnam("blood-source").pw_uid, who.pw_gid, 0o660)
    # The user appears only after the server has begun. No restart is needed to open the worker socket.
    override = Path("/run/systemd/system/blood-source.service.d/late-worker.conf")
    override.parent.mkdir(exist_ok=True, parents=True)
    override.write_text("[Service]\nEnvironment=BLOOD_SOURCE_WORKER_USER=bs-late-worker\n")
    run("systemctl", "daemon-reload")
    restart()
    wait_until(lambda: served()[0] == 200)
    pid = unit("MainPID")
    assert (DATA / "work/server.sock").stat().st_mode & 0o777 == 0o600
    run("useradd", "-M", "-g", WORKER, "bs-late-worker")
    wait_until(lambda: (DATA / "work/server.sock").stat().st_mode & 0o777 == 0o660, 45)
    assert unit("MainPID") == pid
    run("userdel", "bs-late-worker")
    override.unlink()
    run("systemctl", "daemon-reload")
    restart()
    wait_until(lambda: served()[0] == 200)
    # Somebody who is neither of them.
    run("runuser", "-u", "nobody", "--", "python3", "-c", CONNECT, DATA / "work/server.sock", ok=False, cwd="/")
    # The server has opened these to the worker for a job, and that is how it should be.
    [run("chgrp", WORKER, path) and path.chmod(0o710) for path in (DATA / "repositories", *DATA.glob("repositories/*"))]
    found = json.loads(owner(PROGRAM, "doctor", "--full", "--json").stdout)["findings"]
    bad = [f for f in found if f["level"] != "ok" and f["check"] != "backups"]
    assert not bad, bad


def the_worker_comes_and_goes_with_the_server():
    """The version that brings it: added, stopped and started with the server, and removed."""
    old = OldState()
    old.bring_back()
    # Two upgrades in a row that do not work: going back takes the worker away again, each time.
    for release in ("broken-late", "broken-early"):
        said = install(release, "--wait", "10", ok=False)
        assert WORKER_UNIT.exists(), "the new version did not bring it"
        go_back(said)
        wait_until(lambda: served()[0] == 200)
        assert states() == ["active", "inactive"] and not WORKER_UNIT.exists()
        assert not list(Path("/etc/systemd/system").glob("*.wants/blood-source-worker*"))
        assert not list(OWN.glob(f"previous/*/{WORKER}.service")), "it was kept as if it were of the old version"
        old.world.check()
    install()
    assert states() == ["active", "active"] and states("is-enabled") == ["enabled", "enabled"]
    the_worker_works()
    the_worker_is_locked_in()
    had = pids()
    install()
    assert pids() == had, "restarted for nothing"
    # The next one that does not work: now both of them come back.
    said = install("broken-later", "--wait", "10", ok=False)
    go_back(said, last=f"systemctl enable --now blood-source {WORKER}")
    wait_until(lambda: served()[0] == 200)
    assert is_new() and states() == ["active", "active"] and states("is-enabled") == ["enabled", "enabled"]
    the_worker_works()
    each_of_them_stops_and_starts_alone()
    install("fixed")
    assert states() == ["active", "active"]
    for pid in pids():
        # The process is there a moment before it becomes this program. The old one would end in " (deleted)".
        wait_until(lambda pid=pid: os.readlink(f"/proc/{pid}/exe") == str(PROGRAM))
    the_worker_works()
    # The kernel ends either of them, and the server restarts: the worker comes back, or stays.
    before = unit("MainPID", WORKER)
    os.kill(int(before), signal.SIGKILL)
    wait_until(lambda: unit("MainPID", WORKER) not in ("0", before))
    before = unit("MainPID", WORKER)
    kill_server()
    wait_until(lambda: served()[0] == 200)
    the_worker_works()
    assert unit("MainPID", WORKER) == before, "it did not go on without the server"
    # The real units, a private repository and the sign-in handed over the socket.
    override = Path("/run/systemd/system/blood-source.service.d/mirror.conf")
    override.parent.mkdir(exist_ok=True, parents=True)
    override.write_text("[Service]\nEnvironment=BLOOD_SOURCE_MIRRORS_ALLOW_HTTP=yes BLOOD_SOURCE_WEBHOOKS_ALLOWED_HOSTS=127.0.0.1\n")
    run("systemctl", "daemon-reload")
    restart()
    wait_until(lambda: served()[0] == 200)
    the_worker_works()
    token = old.world.tokens["ada"]
    status, text = served("/api/v1/repos/migrate", token, {
        "clone_addr": WEB + "/ada/engine", "repo_name": "copy", "mirror": True, "mirror_interval": "0", "auth_token": token,
    })
    assert status == 201, (status, text)
    wait_until(lambda: json.loads(served("/api/blood-source/v1/repos/ada/copy/mirrors", token)[1])[0]["synced_at"], 90)
    for name in ("engine", "copy"):
        refs = old.world.git("ls-remote", "--heads", old.world.url(name)).stdout.splitlines()
        assert dict(reversed(line.split()) for line in refs) == old.world.acknowledged["engine"]
    override.unlink()
    run("systemctl", "daemon-reload")
    restart()
    wait_until(lambda: served()[0] == 200)
    # Without it, everything else goes on, and the script only says so.
    drop = Path(f"/etc/systemd/system/{WORKER}.service.d")
    drop.mkdir()
    (drop / "own.conf").write_text("[Service]\nExecStart=\nExecStart=/bin/false\nRestart=no\nType=oneshot\n")
    run("systemctl", "daemon-reload")
    run("systemctl", "stop", WORKER)
    said = install("fixed")
    assert "The server is ready, but blood-source-worker is not running. What it is for has to wait until it does" in said and served()[0] == 200, said
    owner(PROGRAM, "maintenance", "run", "--full")
    old.world.check()
    shutil.rmtree(drop)
    run("systemctl", "daemon-reload")
    said = run("bash", INSTALL, "--uninstall").stdout
    assert states() == ["inactive", "inactive"] and not WORKER_UNIT.exists(), said
    assert not list(Path("/etc/systemd/system/multi-user.target.wants").glob("blood-source*"))


def an_upgrade_from_a_worker_of_the_same_user():
    """In the version before, the worker was the user of the server, and packed. A pack is held in its middle while the
    program is replaced: that worker ends, nobody reads what it made, and the new one is another user. Back again, too."""
    install("before")
    world = World()
    for name in ("engine", "notes"):
        assert world.push(name)
    gate, program, text = CONFIG.parent / "gate", Path("/usr/local/bin/held-git"), CONFIG.read_text()
    program.write_text(f"""#!/bin/sh
case "$*" in *"--git-dir={DATA}/work/"*" pack-objects "*) while [ -e {gate} ]; do sleep 0.1; done ;; esac
exec {shutil.which("git")} "$@"
""")
    program.chmod(0o755)
    CONFIG.write_text(text + f'\n[git]\nprogram = "{program}"\n')

    def hold():
        """Answers the worker, while it holds a pack."""
        restart("blood-source", WORKER)
        wait_until(lambda: served()[0] == 200)
        gate.touch()
        order = subprocess.Popen(["runuser", "-u", "blood-source", "--", PROGRAM, "maintenance", "run", "--full"], cwd="/", stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        wait_until(lambda: list(DATA.glob("work/*/begun")))
        return unit("MainPID", WORKER), order

    def is_over(pid):
        assert not Path(f"/proc/{pid}").exists(), "the worker of the version before goes on"

    # An upgrade that fails, and the way back. The old one starts from the beginning and does all it could do.
    pid, order = hold()
    said = install("broken-late", "--wait", "10", ok=False)
    order.wait(60)
    gate.unlink()
    is_over(pid)
    go_back(said, last=f"systemctl enable --now blood-source {WORKER}")
    wait_until(lambda: served()[0] == 200 and states() == ["active", "active"])
    assert unit("User", WORKER) == "blood-source"
    owner(PROGRAM, "maintenance", "run", "--full")
    world.check()
    pid, order = hold()
    install()
    order.wait(60)
    is_over(pid)
    assert not [p.name for p in (DATA / "work").iterdir() if p.name[0].isdigit()], "its work is still there"
    # The gate is still shut, but it is only for Gits of a worker.
    owner(PROGRAM, "maintenance", "run", "--full")
    gate.unlink()
    assert states() == ["active", "active"] and is_new()
    the_worker_is_locked_in()
    world.check()
    CONFIG.write_text(text)
    for path in DATA.parent.glob("blood-source.moved-away-*"):
        shutil.rmtree(path)


def git_over_ssh():
    snippet = Path("/etc/ssh/sshd_config.d/40-blood-source.conf")
    service = "sshd" if run("systemctl", "show", "-p", "LoadState", "--value", "sshd").stdout.strip() == "loaded" else "ssh"
    run("ssh-keygen", "-A")
    run("systemctl", "start", service)
    others = "sshd -T -C user=root,host=localhost,addr=127.0.0.1"
    before = run("sh", "-c", others).stdout

    # A mistake that is there already is not ours to hide.
    bad = Path("/etc/ssh/sshd_config.d/10-bad.conf")
    bad.write_text("NoSuchSetting yes\n")
    said = install("new", "--ssh", ok=False)
    assert "have a mistake already" in said and not snippet.exists() and served()[0] == 200, said
    bad.unlink()
    # One that appears only with our file: it goes again, and sshd is as before.
    first = Paused("snippet", "new", "--ssh")
    snippet.write_text("NoSuchSetting yes\n")
    assert first.go_on() != 0
    said = (WORK / "paused.log").read_text()
    assert "so they were removed again" in said and not snippet.exists(), said
    run("sshd", "-t")
    # A file that sshd does not read would do nothing.
    main = Path("/etc/ssh/sshd_config")
    text = main.read_text()
    main.write_text(re.sub(r"(?m)^Include.*", "", text))
    said = install("new", "--ssh", ok=False)
    assert "sshd does not read" in said and not snippet.exists(), said
    main.write_text(text)

    said = install("new", "--ssh")
    assert snippet.exists() and 'socket = "/run/blood-source/ssh.sock"' in CONFIG.read_text(), said
    assert run("sh", "-c", others).stdout == before, "it changed something for others"
    install("new", "--ssh")
    assert CONFIG.read_text().count("[ssh]") == 1
    world = World()
    run("ssh-keygen", "-q", "-N", "", "-t", "ed25519", "-f", WORK / "key")
    shutil.copy(WORK / "key.pub", "/run/key.pub")
    os.chmod("/run/key.pub", 0o644)
    admin("key", "add", "ada", "/run/key.pub")
    CLIENT["GIT_SSH_COMMAND"] = f"ssh -F none -i {WORK}/key -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR"
    world.git("clone", "-q", "git@127.0.0.1:ada/engine", WORK / "over-ssh", cwd="/")
    world.git("push", "-q", "git@127.0.0.1:ada/engine", "HEAD:refs/heads/over-ssh")
    world.check()

    run("bash", INSTALL, "--uninstall")
    assert not snippet.exists() and run("sh", "-c", others).stdout == before
    run("sshd", "-t")
    # Its settings still name the socket and the user git, so both have to be there.
    install()
    world.check()
    wipe()
    # Somebody else's user git stays as it is.
    run("useradd", "--system", "--home-dir", "/srv/other-forge", "--shell", "/bin/bash", "git")
    said = install("new", "--ssh", ok=False)
    assert "has a user git already" in said and not snippet.exists() and served()[0] == 200, said


def settings_that_the_script_cannot_see_stop_it():
    """If the data were elsewhere without the script knowing, there would be an upgrade without a backup."""
    install("old")
    drop = Path("/etc/systemd/system/blood-source.service.d")
    drop.mkdir()
    for text in ("[Service]\nEnvironment=BLOOD_SOURCE_DATA=/var/lib/blood-source\n", f"[Service]\nEnvironmentFile={WORK}/env\n",
                 "[Service]\nExecStart=\nExecStart=/usr/bin/blood-source serve --data /srv\n", "[Service]\nUser=nobody\n"):
        (WORK / "env").write_text("BLOOD_SOURCE_CONFIG=/etc/other.toml\n")
        (drop / "own.conf").write_text(text)
        run("systemctl", "daemon-reload")
        before = fingerprint()
        said = install(ok=False)
        assert "Nothing was changed." in said, said
        unchanged(before)
    shutil.rmtree(drop)
    run("systemctl", "daemon-reload")
    # Settings that the new version refuses are found before anything stops.
    text = CONFIG.read_text()
    CONFIG.write_text(text + "[no]\nsuch = 1\n")
    said = install(ok=False)
    assert "does not accept the settings" in said and "Nothing was changed." in said and served()[0] == 200, said
    CONFIG.write_text(text)
    # Data elsewhere, named in the file, is found and backed up.
    run("systemctl", "stop", "blood-source")
    shutil.move(DATA, "/srv/blood-source")
    CONFIG.write_text('data = "/srv/blood-source"\n' + text)
    drop.mkdir()
    (drop / "own.conf").write_text("[Service]\nReadWritePaths=/srv/blood-source\n")
    run("systemctl", "daemon-reload")
    said = install()
    assert "/var/backups/blood-source/blood-source-" in said and served()[0] == 200 and is_new(), said
    the_worker_is_locked_in(Path("/srv/blood-source"))
    shutil.rmtree(drop)
    shutil.rmtree("/srv/blood-source")
    wipe()


GROUPS = {
    "refusals": [it_refuses_what_is_wrong_and_changes_nothing, it_refuses_a_machine_that_is_too_old, half_a_script_does_nothing, it_downloads_the_newest_release],
    "fresh": [fresh, a_killed_first_install_is_finished_by_the_next, data_without_a_program_is_backed_up_and_taken_over],
    "upgrade": [upgrade, settings_that_the_script_cannot_see_stop_it],
    "two-at-once": [one_at_a_time],
    "failures": [failures],
    "killed-script": [killed_script],
    "killed-both": [killed_both],
    "killed-anywhere": [killed_anywhere],
    "ssh": [git_over_ssh],
    "memory": [the_server_outlives_a_child_without_memory],
    "worker": [the_worker_comes_and_goes_with_the_server],
    "worker-before": [an_upgrade_from_a_worker_of_the_same_user],
    "keep": [backups_are_never_deleted, the_script_removes_only_what_it_made],
    "settings": [settings_that_nobody_loaded_yet],
    "ssh-killed": [setting_up_ssh_can_be_killed],
}
# What runs on the machine of GitHub itself, one after the other.
GROUPS["machine"] = [fresh, upgrade]


def main():
    failed = False
    WORK.mkdir(mode=0o755, exist_ok=True)
    for test in GROUPS[sys.argv[1]]:
        began = time.monotonic()
        try:
            test()
            print(f"ok      {test.__name__} ({time.monotonic() - began:.1f} s)", flush=True)
        except Exception:  # what comes after it depends on it
            traceback.print_exc()
            print(f"FAILED  {test.__name__}", flush=True)
            print(run("journalctl", "-u", "blood-source", "-u", WORKER, "-n", "40", "--no-pager", "-o", "cat", ok=None).stdout)
            failed = True
            break
    sys.exit(failed)


if __name__ == "__main__":
    main()
