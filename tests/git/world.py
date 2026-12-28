"""A server with people, a real sshd in front of it, and the real git: for tests/git and tests/crash.

The sshd runs as the user of the test, on a free port of 127.0.0.1, with settings and keys of its own
in the directory of the test. The one of this machine is not involved. sshd runs only a program that
belongs to root as `AuthorizedKeysCommand`, so /usr/bin/env starts ours; everything else is as in
docs/SSH.md, which tests/ssh tests in a container.
"""

import concurrent.futures
import contextlib
import fcntl
import getpass
import http.client
import json
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from ports import reserve  # noqa: E402
from programs import write_program  # noqa: E402

ME = getpass.getuser()
WAYS = ("http", "ssh")
FORMATS = ("sha1", "sha256")
SSHD = shutil.which("sshd", path=os.environ["PATH"] + ":/usr/sbin:/usr/local/sbin:/sbin")
SSH = ("ssh -F none -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR "
       "-o IdentitiesOnly=yes -o IdentityAgent=none")
ZERO = "0" * 40
PAUSED = "paused automatic maintenance after four interruptions"


def environment(home, **more):
    return {
        "PATH": os.environ["PATH"], "HOME": str(home), "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C",
        "GIT_AUTHOR_NAME": "Ada", "GIT_AUTHOR_EMAIL": "ada@example.org", "GIT_COMMITTER_NAME": "Ada", "GIT_COMMITTER_EMAIL": "ada@example.org",
        **more,
    }


class Sshd:
    """An sshd for the user of the test."""

    def __init__(self, top, program, ssh_socket):
        self.dir = Path(top) / "sshd"
        self.dir.mkdir()
        subprocess.run(["ssh-keygen", "-q", "-N", "", "-t", "ed25519", "-f", self.dir / "host"], check=True)
        # Before OpenSSH 9.8 there are none, and not the setting either.
        with reserve() as held:
            self.port = held.getsockname()[1]
            penalties = "PerSourcePenalties no"
            (self.dir / "config").write_text(f"""
Port {self.port}
ListenAddress 127.0.0.1
HostKey {self.dir}/host
PidFile none
UsePAM no
StrictModes no
AuthorizedKeysFile none
AuthorizedKeysCommand /usr/bin/env {program} ssh keys --socket {ssh_socket} %u %t %k
AuthorizedKeysCommandUser {ME}
AuthenticationMethods publickey
PermitTTY no
DisableForwarding yes
AcceptEnv GIT_PROTOCOL
MaxStartups 500
{penalties}
""")
            config = self.dir / "config"
            check = subprocess.run([SSHD, "-t", "-f", config], capture_output=True, text=True)
            if "Bad configuration option: PerSourcePenalties" in check.stderr:
                config.write_text(config.read_text().replace(penalties, ""))
            else:
                assert check.returncode == 0, check.stderr
            self.log = self.dir / "log"
            with self.log.open("wb") as log:
                self.process = subprocess.Popen([SSHD, "-D", "-e", "-f", config], stdin=subprocess.DEVNULL, stdout=log, stderr=log)
            end = time.monotonic() + 60
            while self.process.poll() is None and time.monotonic() < end:
                if "Server listening" in self.log.read_text():
                    return
                time.sleep(0.01)
            self.stop()
            raise AssertionError(f"sshd does not start: {self.log.read_text()}")

    def stop(self):
        self.process.kill()
        self.process.wait()


class World:
    """A data directory, its server and its people. `people` get a token and an SSH key each."""

    def __init__(self, top, people=("ada", "bob"), config="", ssh=True, passwords=False, binary=None):
        self.top = Path(top)
        # Another program than the one under test, for data of an older version.
        self.binary = binary
        self.data, self.home, self.work = self.top / "data", self.top / "home", self.top / "work"
        self.home.mkdir()
        self.work.mkdir()
        run = self.top / "run"
        run.mkdir(mode=0o700)  # The socket directory must be private even with a group-writable umask.
        self.server, self.sshd, self.tokens, self.passwords = None, None, {}, passwords
        self.config = self.top / "config.toml"
        port = 22
        if ssh:
            self.sshd = Sshd(self.top, self.program(), run / "ssh.sock")
            port = self.sshd.port
        self.config.write_text(f'[ssh]\nsocket = "{run}/ssh.sock"\nuser = "{ME}"\nhost = "127.0.0.1"\nport = {port}\nsessions = 32\n{config}')
        for name in people:
            self.add_person(name)

    def program(self):
        return self.binary or accounts.BINARY

    # People

    def admin(self, *words, stdin="", ok=True):
        r = subprocess.run([str(self.program()), "admin", *map(str, words), "--data", str(self.data)], env={}, input=stdin,
                           capture_output=True, encoding="utf-8", timeout=30)
        assert not ok or r.returncode == 0, (words, r.stderr)
        return r.stdout.strip()

    def add_person(self, name, password=None):
        words = ["person", "create", name, *(["--admin"] if not self.tokens else []), "--email", f"{name}@example.org"]
        if self.passwords if password is None else password:
            self.admin(*words, "--password-stdin", stdin=accounts.PASSWORD)
        else:
            self.admin(*words)
        self.tokens[name] = self.admin("token", "create", name, "--name", "t", "--scopes", "all")
        self.add_key(name)

    def key(self, name):
        return self.home / f"key-{name}"

    def add_key(self, name, known=True):
        subprocess.run(["ssh-keygen", "-q", "-N", "", "-t", "ed25519", "-C", name, "-f", self.key(name)], check=True)
        if known:
            self.admin("key", "add", name, f"{self.key(name)}.pub")

    # The server

    def start(self, *before, **settings):
        """`before` is a program that runs the server, with its arguments."""
        self.server = Server(self, before, settings)
        return self.server

    def check_restart(self, *, repairs=False, repeated_kills=False):
        """Check what the server reported after a kill and count the changes it repaired."""
        changes = 0
        for line in self.server.problems():
            event = line["level"], line.get("target"), line["msg"]
            if event in (("warn", "tasks", "the last server ended during this task, so it is done again later"),
                         ("warn", "tasks", "the last server ended during some work, so it is done again later")):
                continue
            if repairs and event == ("warn", "pushes", "repaired the record of pushes that were cut short"):
                changes += line["fields"]["missing_changes"]
                continue
            if repeated_kills and event == ("error", "maintenance", PAUSED):
                # The fourth interruption sets cut_short to 4. Reporting it once advances it to 5.
                fields = line["fields"]
                paused = self.query("""SELECT a.name || '/' || r.name FROM careful_steps s JOIN repositories r ON r.id = s.subject
                                       JOIN accounts a ON a.id = r.owner_id WHERE s.name = 'maintenance' AND s.subject = ?
                                       AND s.is_running = 0 AND s.cut_short = 5""", fields["number"])
                assert paused == [(fields["repository"],)], line
                continue
            raise AssertionError(f"the start had a problem: {line}")
        return changes

    def kill_during_read(self, arguments, push):
        """Hold the background reader of a push until the client has heard yes, then kill the server."""
        assert self.server.stop() == 0
        between, reached, gate = self.top / "git", self.top / "reading", self.top / "hold"
        gate.touch()
        write_program(between, f"""#!/bin/sh
case " $* " in
    *" {arguments} "*)
        echo $$ > "{reached}"
        while [ -e "{gate}" ]; do sleep 0.02; done
        exit 1 ;;
esac
exec {shutil.which("git")} "$@"
""")
        self.start(BLOOD_SOURCE_GIT_PROGRAM=str(between))
        try:
            push()
            end = time.monotonic() + 60
            while not reached.exists():
                assert self.server.process.poll() is None and time.monotonic() < end, (arguments, self.server.state())
                time.sleep(0.01)
            self.server.kill()
        finally:
            gate.unlink(missing_ok=True)

    def gate(self, name="gate"):
        return Gate(self.top, self.data, name)

    def interrupted_twice(self, name):
        """After a kill, before starting again. Four cuts of the same step deliberately quarantine it."""
        return self.query("SELECT subject FROM careful_steps WHERE name = ? AND cut_short + is_running >= 2", name)

    def command(self):
        """How to run the server, for Popen."""
        return [str(self.program()), "serve", "--data", str(self.data), "--config", str(self.config), "--listen", "127.0.0.1:0", "--log-format", "json"]

    def close(self):
        if self.server and self.server.process.poll() is None:
            self.server.kill()
        # A Git that outlives its server would still write while the directory is removed.
        until = time.monotonic() + 10
        while (left := processes(self)) and time.monotonic() < until:
            for pid in left:
                with contextlib.suppress(ProcessLookupError):
                    os.kill(pid, signal.SIGKILL)
            time.sleep(0.01)
        if self.sshd:
            self.sshd.stop()

    def ask(self, who, method, path, body=None, want=None):
        """The API: the JSON of the answer. `want` is the status, or else anything that is no error."""
        status, text, _ = self.raw(method, "/api/v1/" + path, None if body is None else json.dumps(body), Authorization="token " + self.tokens[who])
        assert (status < 400) if want is None else status == want, (method, path, status, text[:500], self.server.problems()[-5:])
        return json.loads(text) if text else None

    def raw(self, method, path, body=None, **headers):
        link = http.client.HTTPConnection(self.server.address, timeout=60)
        try:
            link.request(method, path, body=body, headers={k.replace("_", "-"): v for k, v in headers.items()})
            answer = link.getresponse()
            return answer.status, answer.read(), answer.headers
        finally:
            link.close()

    def create(self, name, who="bob", **more):
        return self.ask(who, "POST", "user/repos", {"name": name, "private": True, **more}, 201)

    # Git

    def url(self, path, who, way):
        """`who` is a name with a token and a key, or None for a stranger, who has neither."""
        if way == "ssh":
            return f"ssh://{ME}@127.0.0.1:{self.sshd.port}/{path}"
        return f"http://{'x:' + self.tokens[who] + '@' if who else ''}{self.server.address}/{path}"

    def env(self, who, **more):
        return environment(self.home, GIT_SSH_COMMAND=f"{SSH} -i {self.key(who) if who else '/dev/null'}", **more)

    def git(self, who, *words, cwd=None, ok=True, stdin=None, timeout=120, **more):
        """Runs git as somebody. `ok=None` takes any exit code. Answers the whole result."""
        r = subprocess.run(["git", *map(str, words)], cwd=cwd or self.work, env=self.env(who, **more), input=stdin, capture_output=True,
                           encoding="utf-8", errors="replace", timeout=timeout)
        assert ok is None or (r.returncode == 0) == ok, f"git {words} ended with {r.returncode}: {r.stdout[-1500:]}{r.stderr[-3000:]}"
        return r

    def start_git(self, who, *words, cwd=None, **more):
        """Runs git in a group of its own, so that all of it can be killed."""
        return subprocess.Popen(["git", *map(str, words)], cwd=cwd or self.work, env=self.env(who, **more), stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", errors="replace", start_new_session=True)

    def make(self, name="work", commits=1, size=0, format="sha1"):
        """A new repository with some commits on `main`."""
        where = self.work / name
        self.git(None, "init", "-q", "-b", "main", f"--object-format={format}", where)
        for n in range(commits):
            self.commit(where, f"commit {n}", size)
        return where

    def commit(self, where, text="more", size=0):
        (where / "file").write_text(text + "\n")
        if size:
            (where / "blob").write_bytes(os.urandom(size))
        self.git(None, "add", "-A", cwd=where)
        self.git(None, "commit", "-q", "--allow-empty", "-m", text, cwd=where)
        return self.git(None, "rev-parse", "HEAD", cwd=where).stdout.strip()

    # What is there

    def query(self, text, *values):
        where = self.data
        if where.is_relative_to("/proc"):
            # The file system of another process. SQLite follows that link to the wrong place, so it gets a copy.
            where = self.top / "copy"
            shutil.rmtree(where, ignore_errors=True)
            where.mkdir()
            for name in ("blood-source.db", "blood-source.db-wal"):
                if (self.data / name).exists():
                    shutil.copyfile(self.data / name, where / name)
        db = sqlite3.connect(f"file:{where}/blood-source.db{'' if where != self.data else '?mode=ro'}", uri=True, timeout=20)
        try:
            return db.execute(text, values).fetchall()
        finally:
            db.close()

    def directory(self, repository):
        """Where a repository is on the disk. `repository` is its number."""
        [(key,)] = self.query("SELECT storage_key FROM repositories WHERE id = ?", repository)
        return self.data / "repositories" / key[:2] / f"{key}.git"

    def readable(self, repository):
        """The same, or a copy if git could not find its way there."""
        where = self.directory(repository)
        if where.is_relative_to("/proc"):
            copy = self.top / "copy.git"
            shutil.rmtree(copy, ignore_errors=True)
            # What a worker brought lies in from-work until it is checked. That needs no lock, and Git never looks there.
            with self.unmaintained():
                shutil.copytree(where, copy, ignore=shutil.ignore_patterns("from-work"))
            return copy
        return where

    @contextlib.contextmanager
    def unmaintained(self):
        """Take the same shared lock as a backup. No pack that another one replaces can disappear meanwhile."""
        path = self.data / "repositories/maintenance.lock"
        with os.fdopen(os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600), "r+") as lock:
            end = time.monotonic() + 60
            while True:
                try:
                    fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    assert time.monotonic() < end, (path, self.server.state() if self.server else "")
                    time.sleep(0.02)
            yield

    def format(self, repository):
        """The object format of a repository, in which the table, the disk and all ids agree."""
        [(name,)] = self.query("SELECT object_format FROM repositories WHERE id = ?", repository)
        there = self.git(None, f"--git-dir={self.readable(repository)}", "rev-parse", "--show-object-format").stdout.strip()
        assert there == name, f"the table says {name}, and the directory is {there}"
        length = {"sha1": 40, "sha256": 64}[name]
        assert {len(target) for target in self.refs(repository).values()} <= {length}
        return name

    def refs(self, repository):
        """The refs that people push, as Git has them. The server alone writes those of merge requests, see `pulls`."""
        out = self.git(None, f"--git-dir={self.readable(repository)}", "for-each-ref", "--format=%(refname) %(objectname)").stdout
        refs = dict(line.split(" ") for line in out.splitlines())
        return {name: target for name, target in refs.items() if not name.startswith(("refs/blood-source/", "refs/pull/"))}

    def pulls(self, repository):
        """The heads of the merge requests by their numbers. Git and the table agree about them, and the commit is there."""
        out = self.git(None, f"--git-dir={self.readable(repository)}", "for-each-ref", "--format=%(refname) %(objectname) %(objecttype)", "refs/pull/", "refs/blood-source/heads/").stdout
        there = {name: (target, kind) for name, target, kind in (line.split(" ") for line in out.splitlines())}
        rows = self.query("SELECT number, head_commit, head_version FROM merge_requests JOIN issues ON id = issue_id WHERE repository_id = ?", repository)
        for number, head, version in rows:
            for name in (f"refs/pull/{number}/head", f"refs/blood-source/heads/{number}/{version}"):
                assert there.get(name) == (head, "commit"), f"{name} is {there.get(name)}, not {head}"
        assert {name for name in there if name.startswith("refs/pull/")} == {f"refs/pull/{number}/head" for number, *_ in rows}, "there are refs of merge requests that nobody knows"
        return {number: head for number, head, _ in rows}

    def kept(self, repository):
        """What was kept of refs that were deleted or forced."""
        out = self.git(None, f"--git-dir={self.readable(repository)}", "for-each-ref", "--format=%(objectname)", "refs/blood-source/kept/").stdout
        return set(out.split())

    def check(self, repository):
        """Git, the table and the history of a repository agree, and Git finds nothing wrong. Answers the refs."""
        refs = self.refs(repository)
        assert refs == dict(self.query("SELECT name, target FROM refs WHERE repository_id = ?", repository)), "Git and the table differ"
        now, kept = {}, self.kept(repository)
        changes = self.query("""SELECT c.name, old_target, new_target, is_forced FROM ref_changes c JOIN events e ON e.id = event_id
                                WHERE repository_id = ? ORDER BY e.id""", repository)
        for name, old, new, forced in changes:
            assert now.get(name) == old, f"the history of {name} has a gap"
            assert old in kept or not (forced or (old and not new)), f"{old} of {name} was not kept"
            now[name] = new
        assert {k: v for k, v in now.items() if v} == refs, "the history does not lead to the refs"
        with self.unmaintained():
            where = self.readable(repository)
            self.git(None, f"--git-dir={where}", "fsck", "--full", "--strict", "--no-dangling")
        # The server maintains repositories meanwhile, which takes locks too. Those go again.
        until = time.monotonic() + 20
        while left := [*where.rglob("*.lock"), *where.rglob("*.keep")]:
            assert time.monotonic() < until, f"a lock or the mark on a pack was left: {left}"
            time.sleep(0.05)
        return refs


class Gate:
    """Holds a change of refs between the question whether the rules allow it and the change itself."""

    def __init__(self, top, data, name="gate"):
        self.reached, self.closed, self.program = top / f"{name}-reached", top / f"{name}-closed", top / f"{name}-git"
        self.hooks = data / "hooks"
        self.wait = f"""if [ -e "{self.closed}" ]; then
    echo $$ > "{self.reached}"
    while [ -e "{self.closed}" ]; do sleep 0.02; done
fi"""

    def before_update_ref(self):
        return self.before_git("update-ref")

    def before_git(self, command):
        """A Git to start the server with, for what the server changes by itself."""
        write_program(self.program, f"""#!/bin/sh
case " $* " in *" {command} "*)
{self.wait} ;;
esac
exec {shutil.which("git")} "$@"
""")
        return {"BLOOD_SOURCE_GIT_PROGRAM": str(self.program)}

    def after_the_hook(self):
        """For pushes: the server has answered the hook, and Git has not changed anything yet. After every start."""
        hook, own = self.hooks / "pre-receive", self.hooks / "answered-by-the-server"
        own.unlink(missing_ok=True)
        hook.rename(own)
        write_program(hook, f"""#!/bin/sh
"{own}" "$@" || exit
{self.wait}
""")

    def close(self):
        self.reached.unlink(missing_ok=True)
        self.closed.touch()

    def open(self):
        self.closed.unlink(missing_ok=True)

    def until_reached(self, is_over, seconds=60):
        end = time.monotonic() + seconds
        while not self.reached.exists():
            assert not is_over() and time.monotonic() < end, "the change never came to the gate"
            time.sleep(0.01)

    def tightened(self, change, tighten, refs):
        """Holds `change`, calls `tighten` meanwhile, and lets go. What `change` answered, and `refs()` twice: when
        `tighten` had its answer, and when both were over. The two are equal if the rule held from its answer on."""
        self.close()
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            try:
                changing = pool.submit(change)
                self.until_reached(changing.done)
                ruling = pool.submit(lambda: (tighten(), refs())[1])
                # An answer that comes too early comes within this time. One that waits is let go after it.
                concurrent.futures.wait([ruling], timeout=1)
            finally:
                self.open()
            return changing.result(), ruling.result(), refs()


def processes(world):
    """The processes of Git that work in the data directory of a world, wherever they come from."""
    found, data = [], str(world.data)
    for p in Path("/proc").iterdir():
        try:
            if p.name.isdigit() and (p / "comm").read_text().startswith("git") and (data in os.readlink(p / "cwd") or data.encode() in (p / "cmdline").read_bytes()):
                found.append(int(p.name))
        except OSError:
            pass  # it ended meanwhile
    return found


class Server(accounts.Server):
    """`blood-source serve` with the settings of the world."""

    def __init__(self, world, before, settings):
        self.data = world.data
        self.lines, self.changed = [], threading.Condition()
        self.process = subprocess.Popen(
            [*before, *world.command()],
            env={"PATH": os.environ["PATH"], **settings}, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
            encoding="utf-8")
        threading.Thread(target=self._read, daemon=True).start()
        self.address = self.wait_for("listening")["fields"]["address"]

    def kill(self):
        self.stop(signal.SIGKILL)

    def problems(self):
        """What the log says went wrong."""
        with self.changed:
            return [line for line in self.lines if line and line["level"].lower() in ("error", "warn")]
