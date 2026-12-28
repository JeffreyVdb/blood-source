"""A server, people and the real git with the real git-lfs, for tests/lfs."""

import base64
import hashlib
import http.client
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from ages import trust_the_clock  # noqa: E402
from git import world  # noqa: E402
from programs import clock_environment  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
CLIENTS = Path(os.environ.get("BLOOD_SOURCE_TEST_CLIENTS", ROOT / "build" / "clients"))
KIND = "application/vnd.git-lfs+json"
DAY = 86_400_000
PEOPLE = ("ada", "bob", "carol", "dave")


def need_git_lfs():
    if not (CLIENTS / "git-lfs").exists():
        sys.exit("Run scripts/fetch-clients to get git-lfs.")
    assert (CLIENTS / "git-lfs").exists(), f"no git-lfs for {platform.machine()}"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def pointer(data):
    return f"version https://git-lfs.github.com/spec/v1\noid sha256:{sha(data)}\nsize {len(data)}\n".encode()


def until(what, seconds=30, state=lambda: ""):
    """Waits until `what()` is true, and answers it."""
    end = time.monotonic() + seconds
    while not (value := what()):
        assert time.monotonic() < end, f"waited in vain {state()}"
        time.sleep(0.02)
    return value


class World(world.World):
    """Its git has git-lfs beside it."""

    def __init__(self, top, public=True, **more):
        need_git_lfs()
        super().__init__(top, **more)
        # Over SSH the server has to name its address, so it is known before the start.
        self.held = world.reserve()
        self.port = self.held.getsockname()[1]
        if public:
            self.config.write_text(f'public_url = "http://127.0.0.1:{self.port}"\n' + self.config.read_text())
        subprocess.run([CLIENTS / "git-lfs", "install", "--skip-repo"], env=super().env(None), check=True, capture_output=True)

    def close(self):
        try:
            super().close()
        finally:
            self.held.close()

    def env(self, who, **more):
        env = super().env(who, **more)
        # As a person has it who gave git a token: git-lfs asks git for it.
        return {**env, "PATH": f"{CLIENTS}:{env['PATH']}", "GIT_TRACE": more.get("GIT_TRACE", "0")}

    def command(self):
        return [word.replace("127.0.0.1:0", f"127.0.0.1:{self.port}") for word in super().command()]

    # The protocol by hand

    def call(self, method, path, body=None, who=None, headers=(), auth=None):
        """One request to `/<path>`: the status, the bytes and the headers of the answer."""
        given = dict(headers)
        if who:
            given["Authorization"] = "Bearer " + self.tokens[who]
        if auth:
            given["Authorization"] = auth
        if isinstance(body, (dict, list)):
            body = json.dumps(body)
            given.setdefault("Content-Type", KIND)
            given.setdefault("Accept", KIND)
        link = http.client.HTTPConnection(self.server.address, timeout=60)
        try:
            link.request(method, "/" + path, body=body, headers=given)
            answer = link.getresponse()
            return answer.status, answer.read(), answer.headers
        finally:
            link.close()

    def batch(self, repo, operation, *objects, who=None, auth=None, **more):
        """`objects` are bytes, or pairs of a hash and a size. The status and the answer."""
        all_ = [{"oid": sha(o), "size": len(o)} if isinstance(o, bytes) else {"oid": o[0], "size": o[1]} for o in objects]
        status, text, _ = self.call("POST", f"{repo}.git/info/lfs/objects/batch", {"operation": operation, "transfers": ["basic"], "objects": all_, **more}, who, auth=auth)
        return status, json.loads(text)

    def put(self, repo, data, who, oid=None, size=None, auth=None, headers=()):
        return self.call("PUT", f"{repo}.git/info/lfs/objects/{oid or sha(data)}/{len(data) if size is None else size}", data, who, auth=auth, headers=headers)

    def get(self, repo, data, who=None, auth=None, headers=()):
        return self.call("GET", f"{repo}.git/info/lfs/objects/{data if isinstance(data, str) else sha(data)}", None, who, auth=auth, headers=headers)

    def upload(self, repo, data, who="bob"):
        status, text, _ = self.put(repo, data, who)
        assert status == 200, (status, text, self.server.problems()[-3:])

    def pass_for(self, who, repo, operation):
        """What git-lfs-authenticate answers over SSH."""
        r = subprocess.run([*f"{world.SSH} -i {self.key(who)} -p {self.sshd.port} {world.ME}@127.0.0.1".split(), f"git-lfs-authenticate {repo}.git {operation}"],
                           env=self.env(who), capture_output=True, encoding="utf-8", timeout=30)
        return json.loads(r.stdout) if r.returncode == 0 else (r.returncode, r.stderr)

    # Repositories with large files

    def track(self, where, *patterns):
        self.git(None, "lfs", "track", *patterns, cwd=where)

    def lfs_commit(self, where, files, text="files"):
        for name, data in files.items():
            (where / name).parent.mkdir(parents=True, exist_ok=True)
            (where / name).write_bytes(data)
        self.git(None, "add", "-A", cwd=where)
        self.git(None, "commit", "-q", "-m", text, cwd=where)

    def contents(self, repo, name, data, branch="main", who="bob"):
        """Commits a file through the API."""
        self.ask(who, "POST", f"repos/{repo}/contents/{name}", {"content": base64.b64encode(data).decode(), "branch": branch, "message": name}, 201)

    # The disk and the database

    def large(self, data):
        name = data if isinstance(data, str) else sha(data)
        return self.data / "large-files" / name[:2] / name[2:4] / name

    def has(self, repository):
        return {oid for (oid,) in self.query("SELECT sha256 FROM lfs_files WHERE repository_id = ?", repository)}

    def change(self, text, *values):
        """Changes the database of a server that is not running. What is made old here goes: see `ages`."""
        import sqlite3
        assert self.server is None or self.server.process.poll() is not None
        trust_the_clock(self.data)
        db = sqlite3.connect(self.data / "blood-source.db", timeout=20)
        try:
            with db:
                db.execute("PRAGMA foreign_keys = ON")
                db.execute(text, values)
        finally:
            db.close()

    def restart(self):
        self.server.stop()
        return self.start()

    def first_look(self):
        """Waits for the look that a new server begins by itself. One that goes on while a test uploads says nothing about these files."""
        until(lambda: self.query("SELECT runs FROM schedules WHERE kind = 'large-files'")[0][0] > 0, 60)

    def start_task(self, kind="large-files"):
        if kind == "large-files":
            self.first_look()
        self.ask_site("POST", f"api/blood-source/v1/admin/schedules/{kind}/run")

    def run_task(self, kind="large-files", result="done"):
        """Runs a task of the server and waits for its end."""
        def runs():
            [(n, last, error)] = self.query("SELECT runs, last_result, last_error FROM schedules WHERE kind = ?", kind)
            return n, last, error
        if kind == "large-files":
            self.first_look()
        before = runs()[0]
        self.start_task(kind)
        def state():
            rows = self.query("SELECT state, attempts, due_at, again_at, last_error FROM tasks WHERE kind = ?", kind)
            return before, runs(), rows, self.server.process.poll()
        until(lambda: runs()[0] > before, 60, state)
        assert result is None or runs()[1] == result, runs()

    def ask_site(self, method, path, body=None, who="ada"):
        status, text, _ = self.call(method, path, body, headers={"Authorization": "token " + self.tokens[who], "Content-Type": "application/json"})
        assert status < 400, (status, text)
        return json.loads(text) if text else None


class Case(accounts.unittest.TestCase):
    maxDiff = None

    def world(self, start=True, **more):
        temporary = tempfile.TemporaryDirectory(prefix="bs-lfs-", ignore_cleanup_errors=True)
        self.addCleanup(temporary.cleanup)
        w = World(Path(temporary.name).resolve(), **more)
        self.addCleanup(w.close)
        if start:
            w.start()
        return w


class Clocked(Case):
    """The clock of the server is set."""

    def world(self, **more):
        self.addCleanup(setattr, accounts, "BINARY", accounts.BINARY)
        self.w = w = super().world(start=False, people=PEOPLE, ssh=False, **more)
        self.clock = w.top / "clock"
        self.ahead = 0
        self.settings = clock_environment(self.clock)
        w.start(**self.settings)
        return w

    def pass_days(self, days):
        self.ahead += int(days * DAY)
        temporary = self.clock.with_suffix(".new")
        temporary.write_text(str(self.ahead))
        temporary.rename(self.clock)
        # They pass one after the other, and not as a jump.
        trust_the_clock(self.w.data, self.ahead)
