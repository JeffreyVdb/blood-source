"""The part of tests/install that runs as root inside a system: inside.py GROUP RELEASES

It installs, breaks and removes Blood Source on the machine it runs on. Only run it in a disposable guest or on a machine of GitHub. Never run it on a machine that you need.
"""

import contextlib
import http.server
import json
import os
import pwd
import random
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
import traceback
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
RELEASES = Path(sys.argv[2]) if len(sys.argv) > 2 else None
# The versions in the two signed archives.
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
WORK = Path("/tmp/install-test")
CLIENT = {
    "PATH": os.environ["PATH"], "HOME": str(WORK), "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C.UTF-8",
    "GIT_AUTHOR_NAME": "Ada", "GIT_AUTHOR_EMAIL": "ada@example.org", "GIT_COMMITTER_NAME": "Ada", "GIT_COMMITTER_EMAIL": "ada@example.org",
}


def run(*words, ok=True, stderr=subprocess.STDOUT, **more):
    """Runs a program. `ok=None` takes any exit code. Answers the result, by default with both outputs together."""
    r = subprocess.run([str(w) for w in words], stdin=None if "input" in more else subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=stderr,
                       encoding="utf-8", errors="replace", timeout=300, **more)
    assert ok is None or (r.returncode == 0) == ok, f"{words} ended with {r.returncode}:\n{r.stdout[-4000:]}\n{(r.stderr or '')[-4000:]}"
    return r


def words(release, *more):
    # The old version has a script of its own, which knows of one service only.
    script = RELEASES / "install-old.sh" if release == "old" else INSTALL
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
        print("Worker restarts on initial installation:", unit("NRestarts", WORKER), flush=True)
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


def is_new():
    return PROGRAM.read_bytes() == (RELEASES / "new.bin").read_bytes()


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


def restart(*names):
    """As install.sh does it. systemd allows five starts in ten seconds, and a fast machine gets through more of these tests than that."""
    names = names or ("blood-source",)
    run("systemctl", "reset-failed", *names, ok=None)
    run("systemctl", "restart", *names)


def wipe():
    """Back to a machine that never had it. Only the tests do this; the script has no such option."""
    if PROGRAM.exists() or UNIT.exists():
        run("bash", INSTALL, "--uninstall")
    for path in (DATA, BACKUPS, CONFIG.parent, OWN):
        shutil.rmtree(path, ignore_errors=True)
    for name in ("blood-source", "git"):
        # A session of SSH that just ended can still be there for a moment.
        wait_until(lambda: run("userdel", name, ok=None).returncode in (0, 6))


def wait_until(true, seconds=90):
    end = time.monotonic() + seconds
    while not true():
        assert time.monotonic() < end, "waited in vain. " + run("journalctl", "-u", "blood-source", "-n", "20", "--no-pager", "-o", "cat").stdout
        time.sleep(0.05)


# --- The tests ---


def refusals():
    standalone = WORK / "blood-source"
    shutil.copy(RELEASES / "new.bin", standalone)
    assert "not a version" in install("new", "--version", "1..0", ok=False)
    (WORK / "SHA256SUMS").symlink_to(RELEASES / "new/SHA256SUMS")
    assert "not a regular file" in install(WORK, ok=False)
    wrong = "signature of this release is wrong"
    for name, why in [("wrong-signer", wrong), ("changed-sums", wrong), ("unsigned", "SHA256SUMS.sig"),
                      ("damaged", "is damaged"), ("no-hash", "nothing for"), ("bad-elf", "is not an ELF")]:
        said = install(name, ok=False)
        assert why in said and "Nothing was changed." in said, (name, said)
        assert not PROGRAM.exists() and not DATA.exists()
        said = run(standalone, "update", "--yes", "--force", *words(name)[2:], ok=False).stdout
        expected = "not made by the trusted release key" if name == "wrong-signer" else why
        assert expected in said, (name, said)
        assert standalone.read_bytes() == (RELEASES / "new.bin").read_bytes()
        assert not Path("/run/bs-unverified-program-ran").exists(), name


def a_fresh_install():
    said = install("new", "--public-url", "https://git.example.com")
    assert served()[0] == 200 and f"Blood Source {VERSION['new']} runs at http://127.0.0.1:3000" in said, said
    assert 'public_url = "https://git.example.com"' in CONFIG.read_text()
    who = pwd.getpwnam("blood-source")
    assert (DATA.stat().st_uid, DATA.stat().st_mode & 0o7777) == (who.pw_uid, 0o700)
    assert (PROGRAM.stat().st_uid, PROGRAM.stat().st_mode & 0o7777) == (0, 0o755)
    assert (CONFIG.stat().st_uid, CONFIG.stat().st_gid, CONFIG.stat().st_mode & 0o7777) == (0, who.pw_gid, 0o640)
    assert unit("UnitFileState") == "enabled" and unit("FragmentPath") == str(UNIT)
    assert states() == ["active", "active"] and states("is-enabled") == ["enabled", "enabled"]
    the_worker_is_locked_in(first=True)
    assert unit("OOMPolicy", WORKER) == "continue" and 0 < int(unit("MemoryMax", WORKER)) < int(unit("MemoryMax"))
    assert not list(Path("/usr/bin").glob(".blood*")) and not list(Path("/var/lib").glob("blood-source-install.*")) and not OWN.exists()
    # The link in the answer creates the first administrator, once.
    link = re.search(r"^  (https://git\.example\.com/setup#(\S+))$", said, re.M)
    assert link, said
    body = {"code": link[2], "name": "owner", "password": "a good long password"}
    status, text = served("/api/blood-source/v1/setup", body=body, origin="https://git.example.com")
    assert status == 201 and json.loads(text)["name"] == "owner", (status, text)
    assert served("/api/blood-source/v1/setup", body=body, origin="https://git.example.com")[0] == 403
    restart()
    wait_until(lambda: served()[0] == 200)
    assert "/setup#" not in install()


def installing_twice_changes_nothing():
    CONFIG.write_text(CONFIG.read_text() + "# a line of the owner\n")
    before = CONFIG.read_bytes()
    install()
    assert CONFIG.read_bytes() == before
    assert not BACKUPS.exists()


def the_service_does_all_its_work():
    """Hooks, sockets, maintenance and backup work with everything that the unit takes away."""
    world = World()
    for name in ("engine", "engine", "notes"):
        assert world.push(name)
    world.git("clone", "-q", world.url("engine"), WORK / "cloned", cwd="/")
    shutil.rmtree(WORK / "cloned")
    merging_and_webhooks_work(world)
    a_job_sees_one_repository(world)
    mirror_as_worker(world)
    run("install", "-d", "-m", "700", "-o", "blood-source", BACKUPS)
    made = json.loads(owner(PROGRAM, "backup", BACKUPS, "--json").stdout)
    owner(PROGRAM, "backup", "verify", made["path"])
    # Without this file, nobody can read the secrets of webhooks after a restore.
    kept = list(Path(made["path"]).rglob("secret-key"))
    assert [k.read_bytes() for k in kept] == [(DATA / "secret-key").read_bytes()] and kept[0].stat().st_mode & 0o077 == 0
    world.check()
    return world


def mirror_as_worker(world):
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
    # The real units, a private repository and the sign-in handed over the socket.
    override.write_text("[Service]\nEnvironment=BLOOD_SOURCE_MIRRORS_ALLOW_HTTP=yes BLOOD_SOURCE_WEBHOOKS_ALLOWED_HOSTS=127.0.0.1\n")
    run("systemctl", "daemon-reload")
    restart()
    wait_until(lambda: served()[0] == 200)
    the_worker_works()
    token = world.tokens["ada"]
    status, text = served("/api/v1/repos/migrate", token, {
        "clone_addr": WEB + "/ada/notes", "repo_name": "copy", "mirror": True, "mirror_interval": "0", "auth_token": token,
    })
    assert status == 201, (status, text)
    wait_until(lambda: json.loads(served("/api/blood-source/v1/repos/ada/copy/mirrors", token)[1])[0]["synced_at"], 90)
    for name in ("notes", "copy"):
        refs = world.git("ls-remote", "--heads", world.url(name)).stdout.splitlines()
        assert dict(reversed(line.split()) for line in refs) == world.acknowledged["notes"]
    override.unlink()
    run("systemctl", "daemon-reload")
    restart()
    wait_until(lambda: served()[0] == 200)


def merging_and_webhooks_work(world):
    """A merge request that is merged, and a webhook whose secret is encrypted with the key beside the database."""
    def ask(path, body, wanted=(200, 201)):
        status, text = served("/api/v1/repos/ada/engine/" + path, world.tokens["ada"], body)
        assert status in wanted, (path, status, text)
        return json.loads(text) if text else None

    # Beside main, because the world knows where that has to be.
    ask("branches", {"new_branch_name": "release", "old_ref_name": "main"})
    ask("contents/docs/merged.txt", {"content": "bWVyZ2VkCg==", "message": "Add a file", "branch": "release", "new_branch": "topic"})
    issue = ask("issues", {"title": "A file is missing"})["number"]
    number = ask("pulls", {"head": "topic", "base": "release", "title": "Add a file", "body": f"Closes #{issue}"})["number"]
    ask(f"pulls/{number}/merge", {"Do": "merge"})
    status, text = served("/api/v1/repos/ada/engine/raw/docs/merged.txt?ref=release", world.tokens["ada"])
    assert (status, text) == (200, "merged\n"), (status, text)
    # A directory with who last changed what: Git 2.52 of Enterprise Linux cannot be asked like others.
    status, text = served("/api/v1/repos/ada/engine/contents/docs?ref=release", world.tokens["ada"])
    assert status == 200 and [e["path"] for e in json.loads(text)] == ["docs/merged.txt"], (status, text)
    secret = "a secret of a webhook"
    ask("hooks", {"type": "forgejo", "active": False, "events": ["push"], "config": {"url": "https://example.org/hook", "content_type": "json", "secret": secret}})
    key = DATA / "secret-key"
    assert (key.stat().st_mode & 0o777, key.owner()) == (0o600, "blood-source")
    assert not any(secret.encode() in f.read_bytes() for f in DATA.glob("blood-source.db*"))


def uninstalling_keeps_the_data(world):
    # The worker can still remove a finished mirror's temporary files after the server stops.
    run("systemctl", "stop", "blood-source", WORKER)
    before = {p: p.stat().st_mtime_ns for p in DATA.rglob("*") if p.is_file()}
    said = run("bash", INSTALL, "--uninstall").stdout
    assert str(DATA) in said and str(BACKUPS) in said and "/etc/blood-source" in said, said
    assert states() == ["inactive", "inactive"] and not list(UNIT.parent.glob("blood-source*"))
    assert not list(Path("/etc/systemd/system/multi-user.target.wants").glob("blood-source*"))
    assert not PROGRAM.exists() and not UNIT.exists() and not OWN.exists() and served()[0] is None
    assert unit("LoadState") == "not-found" and not Path("/etc/systemd/system/multi-user.target.wants/blood-source.service").is_symlink()
    after = {p: p.stat().st_mtime_ns for p in DATA.rglob("*") if p.is_file()}
    assert before == after, [p for p in before.keys() | after.keys() if before.get(p) != after.get(p)]
    assert "a line of the owner" in CONFIG.read_text() and list(BACKUPS.iterdir())
    run("bash", INSTALL, "--uninstall")  # once more does no harm
    install()
    world.check()


def self_update():
    source = words("fixed")[2:]
    assert "install.sh" in run(PROGRAM, "update", "--yes", "--force", *source, ok=False).stdout
    assert "systemd-managed" in run(*words("new"), "--binary", "--dir", "/usr/bin", ok=False).stdout
    # The warning about the test key goes to stderr. Only stdout is JSON.
    check = run(PROGRAM, "update", "--check", "--json", *source, stderr=subprocess.PIPE)
    try:
        info = json.loads(check.stdout)
    except ValueError as error:
        raise AssertionError((check.stdout, check.stderr)) from error
    assert info["update_available"] and info["available_version"] == "9.9.9", info

    directory = WORK / "bin"
    run(*words("new"), "--binary", "--dir", directory)
    binary = directory / "blood-source"
    update = [binary, "update", "--yes", "--force", "--test-key", RELEASES / "key.pub"]
    # Stop while the updater is receiving the signed archive, before the last byte.
    class Release(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            path = RELEASES / "new" / Path(self.path).name
            self.send_response(200)
            self.send_header("Content-Length", str(path.stat().st_size))
            self.end_headers()
            if path.name.endswith(".tar.gz"):
                with path.open("rb") as archive:
                    self.wfile.write(archive.read(65536))
                self.server.busy = run(*update, "--from", RELEASES / "new", ok=False).stdout
                process.kill()
            else:
                self.wfile.write(path.read_bytes())

    with http.server.HTTPServer(("127.0.0.1", 0), Release) as server:
        server.timeout = 20
        url = f"http://127.0.0.1:{server.server_port}"
        with subprocess.Popen([*update, "--test-source", url, "--version", VERSION["new"]], stderr=subprocess.PIPE) as process:
            try:
                for _ in range(3):  # checksums, signature and archive
                    server.handle_request()
                assert process.wait(timeout=10) == -signal.SIGKILL, process.stderr.read()
                assert "installation or update is busy" in server.busy, server.busy
            finally:
                if process.poll() is None:
                    process.kill()
    assert json.loads(run(binary, "version", "--json").stdout)["version"] == VERSION["new"]
    before = binary.stat().st_ino
    run(*update, "--from", RELEASES / "new")
    assert binary.stat().st_ino != before and binary.read_bytes() == PROGRAM.read_bytes()


def fresh():
    a_fresh_install()
    installing_twice_changes_nothing()
    self_update()
    uninstalling_keeps_the_data(the_service_does_all_its_work())
    wipe()


def upgrade():
    install("old")
    world = World()
    assert world.push("engine")
    assert unit("User", WORKER) == "blood-source"
    # The installer has stopped the service and replaced its binary.
    Paused("swapped").kill()
    said = install()
    assert is_new() and served()[0] == 200 and states() == ["active", "active"], said
    assert not (OWN / "upgrade").exists()
    the_worker_is_locked_in()
    world.check()
    made = list(BACKUPS.glob("blood-source-*Z"))
    assert made
    for backup in made:
        owner(PROGRAM, "backup", "verify", backup)
    assert list((DATA / "snapshots").iterdir())
    said = install("old", ok=False)
    assert "Nothing was changed." in said, said
    world.check()
    wipe()


def a_backup_that_fails_stops_the_upgrade():
    install("old")
    world = World()
    assert world.push("engine")
    small = WORK / "small"
    small.mkdir()
    run("mount", "-t", "tmpfs", "-o", f"size=200000,mode=700,uid={pwd.getpwnam('blood-source').pw_uid}", "tmpfs", small)
    try:
        said = install("new", "--backup-dir", small, ok=False)
        assert "There is no good backup" in said and "nothing was upgraded" in said, said
        assert PROGRAM.read_bytes() == (RELEASES / "old.bin").read_bytes()
        world.check()
    finally:
        run("umount", small)
    wipe()


GROUPS = {"machine": [refusals, fresh, a_backup_that_fails_stops_the_upgrade, upgrade]}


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
