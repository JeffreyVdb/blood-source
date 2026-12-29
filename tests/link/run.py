#!/usr/bin/env python3
"""Tests the local sockets and the commands of sshd and Git: tests/link/run.py BINARY [NAME...]

Most tests talk to bs.testing.link_desk, which answers with stand-ins for accounts and repositories.
sshd itself is in tests/ssh.

BLOOD_SOURCE_TEST_PROGRAMS   the built test_programs to use instead of building it
"""

import base64
import concurrent.futures
import contextlib
import getpass
import json
import os
import shutil
import signal
import select
import socket
import stat
import struct
import subprocess
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from programs import copy_program, helper  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
USER = getpass.getuser()
CLEAN = {"PATH": os.environ["PATH"], "LC_ALL": "C"}
REQUEST, ANSWER, REFUSED, INPUT, INPUT_END, OUTPUT, ERRORS, EXIT = range(1, 9)
BINARY = DESK = None


def key(n):
    """A key that is well-formed. No program here checks a signature."""
    name = b"ssh-ed25519"
    raw = struct.pack(">I", len(name)) + name + struct.pack(">I", 32) + bytes([n]) * 32
    return "ssh-ed25519", base64.b64encode(raw).decode()


def frame(kind, content=b""):
    return struct.pack(">BI", kind, len(content)) + content


def ask(**request):
    return frame(REQUEST, json.dumps(request).encode())


def session(name, number=1):
    return ask(op="session", key=number, command=f"git-upload-pack 'test/{name}'", protocol="", connection="")


class Process:
    """A server whose standard error is collected."""

    def __init__(self, words):
        self.process = subprocess.Popen(words, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, env=CLEAN)
        self.lines = []
        self.thread = threading.Thread(target=self._read, daemon=True)
        self.thread.start()

    def _read(self):
        for line in self.process.stderr:
            self.lines.append(line.rstrip("\n"))

    def wait_for(self, text, seconds=10):
        end = time.monotonic() + seconds
        while not any(text in line for line in list(self.lines)):
            assert time.monotonic() < end, f"waited for {text!r} in vain: {self.lines[-8:]}"
            if self.process.poll() is not None:
                self.thread.join(5)
                assert any(text in line for line in self.lines), f"ended without {text!r}: {self.lines[-8:]}"
            time.sleep(0.005)
        return next(line for line in list(self.lines) if text in line)

    def stop(self, seconds=15):
        if self.process.poll() is None:
            self.process.send_signal(signal.SIGTERM)
        code = self.process.wait(seconds)
        self.thread.join(5)
        return code


class Place:
    """A temporary place with a data directory, a socket and a key for the numbers 1 and 2."""

    def __init__(self, deep=""):
        self.top = tempfile.mkdtemp(prefix="bs-link-")
        self.data = os.path.join(self.top, deep, "data")
        self.run = os.path.join(self.top, deep, "run")
        os.makedirs(self.data, 0o700)
        os.makedirs(self.run, 0o755)
        self.ssh = self.run + "/ssh.sock"
        self.control = self.data + "/control.sock"
        self.keys = self.top + "/keys"
        self.repositories = self.top + "/repositories"
        with open(self.keys, "w") as f:
            f.write("".join(f"{n} {' '.join(key(n))}\n" for n in (1, 2)))
        self.servers = []

    def desk(self, *limits):
        """link_desk with [SESSIONS, DRAIN_MS, FIRST_MS, IDLE_MS, WAITING]."""
        d = Process([DESK, self.data, self.ssh, USER, self.keys, self.repositories, *map(str, limits)])
        self.servers.append(d)
        d.wait_for("ready")
        return d

    def serve(self, *words):
        s = Process([BINARY, "serve", "--data", self.data, "--listen", "127.0.0.1:0", "--config", self.config(), *words])
        self.servers.append(s)
        return s

    def config(self, **settings):
        path = self.top + "/config.toml"
        if settings or not os.path.exists(path):
            settings = {"socket": self.ssh, "user": USER, "sessions": 4, **settings}
            with open(path, "w") as f:
                f.write("[ssh]\n" + "".join(f"{k} = {json.dumps(v)}\n" for k, v in settings.items()))
        return path

    def connect(self, path=None):
        c = socket.socket(socket.AF_UNIX)
        c.settimeout(10)
        c.connect(path or self.ssh)
        return Client(c)

    def close(self):
        for s in self.servers:
            if s.process.poll() is None:
                s.process.kill()
                s.process.wait()
        for s in self.servers:
            assert not any("trap" in line for line in s.lines), s.lines[-5:]
        shutil.rmtree(self.top)


class Client:
    """The other end of a socket, by hand."""

    def __init__(self, c):
        self.socket = c

    def send(self, *frames):
        with contextlib.suppress(BrokenPipeError, ConnectionResetError):
            self.socket.sendall(b"".join(frames))
        return self

    def exactly(self, n):
        out = b""
        while len(out) < n:
            with contextlib.suppress(ConnectionResetError):
                more = self.socket.recv(n - len(out))
                if more:
                    out += more
                    continue
            return None
        return out

    def frame(self):
        head = self.exactly(5)
        if head is None:
            return None
        kind, length = struct.unpack(">BI", head)
        return kind, self.exactly(length)

    def rest(self):
        out = []
        while (f := self.frame()) is not None:
            out.append(f)
        return out

    def close(self):
        self.socket.close()


@contextlib.contextmanager
def place(**how):
    p = Place(**how)
    try:
        yield p
    finally:
        p.close()


def run(*words, input=b"", env=None, timeout=20, binary=None):
    return subprocess.run([binary or BINARY, *words], input=input, capture_output=True, env={**CLEAN, **(env or {})}, timeout=timeout)


def visit(p, command, input=b"", number=1, **env):
    return run("ssh", "session", "--socket", p.ssh, "--key", str(number), input=input, env={"SSH_ORIGINAL_COMMAND": command, **env})


def the_line_for_sshd_has_only_checked_parts():
    with place() as p:
        p.desk()
        kind, content = key(1)
        done = run("ssh", "keys", "--socket", p.ssh, USER, kind, content)
        real = os.path.realpath(BINARY)
        wanted = f'restrict,command="{real} ssh session --socket {p.ssh} --key 1" {kind} {content}\n'
        assert (done.returncode, done.stdout.decode(), done.stderr) == (0, wanted, b""), done
        nothing = [
            key(3), ("ssh-rsa", content), ("ssh-dss", content), ("ssh-ed25519-cert-v01@openssh.com", content), (kind, content[:-4]), (kind, content + "\n"),
            (kind, content + '\nssh-ed25519 AAAA'), (kind, ""), (kind, "%k"), ("%t", "%k"), (kind + " ", content), (kind, "A" * 60000),
        ]
        for k, c in nothing:
            done = run("ssh", "keys", "--socket", p.ssh, USER, k, c)
            assert (done.returncode, done.stdout, done.stderr) == (0, b"", b""), (k, c[:50], done)
        # sshd without a "Match User" would ask for everybody.
        done = run("ssh", "keys", "--socket", p.ssh, "root", kind, content)
        assert done.returncode == 1 and done.stdout == b"" and b"ssh.user" in done.stderr, done
        # A path that a shell or sshd could misread never gets into the line.
        os.mkdir(p.top + '/a "b')
        strange = copy_program(BINARY, p.top + '/a "b/blood-source')
        done = run("ssh", "keys", "--socket", p.ssh, USER, kind, content, binary=strange)
        assert done.returncode == 1 and done.stdout == b"" and b"not safe" in done.stderr, done
        os.unlink(p.keys)
        done = run("ssh", "keys", "--socket", p.ssh, USER, kind, content)
        assert done.returncode == 1 and done.stdout == b"" and b"cannot be read now" in done.stderr, done


def hook(p, *names, input=None, secret="secret", **more):
    lines = "".join(f"{'0' * 40} {'a' * 40} {name}\n" for name in names)
    env = {"BLOOD_SOURCE_HOOK_SOCKET": p.control, "BLOOD_SOURCE_HOOK_PUSH": "12", "BLOOD_SOURCE_HOOK_SECRET": secret, **more}
    return run("hook", "pre-receive", input=lines.encode() if input is None else input, env=env)


def hooks_ask_the_server():
    with place() as p:
        d = p.desk()
        # Worker calls have bounded space of their own, also after the first frame.
        busy = os.path.join(p.data, "busy")
        open(busy, "w").close()
        try:
            calls = [p.connect(p.data + "/worker.sock").send(ask(op="worker", version="1", is_child=False)) for _ in range(24)]
            ready, _, _ = select.select([c.socket for c in calls], [], [], 10)
            assert ready and Client(ready[0]).frame()[0] == REFUSED
            assert hook(p, "refs/heads/a").returncode == 0
        finally:
            os.unlink(busy)
        for c in calls:
            c.close()
        done = hook(p, "refs/heads/main", "refs/tags/v1")
        assert (done.returncode, done.stdout, done.stderr) == (0, b"", b""), done
        done = hook(p, "refs/heads/main", "refs/heads/refuse")
        assert (done.returncode, done.stdout, done.stderr) == (1, b"", b"refs/heads/refuse is one of 2 and refused.\n"), done
        assert b"push 12" in hook(p, "refs/heads/a", secret="guess").stderr
        many = [f"refs/tags/{'x' * 80}{n}" for n in range(30_000)]
        assert hook(p, *many).returncode == 0
        assert b"one of 30001" in hook(p, *many, "refs/tags/refuse").stderr
        for bad in (b"x\n", b"a b c\n", b"0" * 40 + b" " + b"a" * 40 + b" refs/heads/half", b"0" * 40 + b" " + b"a" * 40 + b" refs/heads/\xff\n"):
            done = hook(p, input=bad)
            assert done.returncode == 1 and done.stderr and not done.stdout, done
        for env in ({}, {"BLOOD_SOURCE_HOOK_SOCKET": p.control}, {"BLOOD_SOURCE_HOOK_SOCKET": p.control, "BLOOD_SOURCE_HOOK_PUSH": "x"}):
            done = run("hook", "pre-receive", env=env)
            assert done.returncode == 1 and b"only inside a push" in done.stderr, done
        d.stop()
        done = hook(p, "refs/heads/main")
        assert done.returncode == 1 and b"not running" in done.stderr and not done.stdout, done


def what_a_crash_leaves_is_replaced_and_nothing_else():
    with place() as p:
        d = p.desk()
        assert stat.S_IMODE(os.stat(p.ssh).st_mode) == 0o666 and stat.S_IMODE(os.stat(p.control).st_mode) == 0o600
        d.process.kill()
        d.process.wait()
        assert os.path.exists(p.ssh) and os.path.exists(p.control)
        d = p.desk()
        # A second one does not take the sockets of the first.
        other = Process([DESK, p.data, p.ssh, USER, p.keys, p.repositories])
        other.wait_for("InUse")
        assert other.process.wait(5) == 1
        assert visit(p, "git-upload-pack 'test/echo'", b"fine").stdout == b"fine"
        assert d.stop() == 0
        assert not os.path.exists(p.ssh) and not os.path.exists(p.control) and os.listdir(p.run) == []
        # What is no socket stays.
        with open(p.top + "/precious", "w") as f:
            f.write("precious")
        for make in (lambda: shutil.copy(p.top + "/precious", p.ssh), lambda: os.symlink(p.top + "/precious", p.ssh), lambda: os.mkfifo(p.ssh), lambda: os.mkdir(p.ssh)):
            make()
            before = os.lstat(p.ssh)
            other = Process([DESK, p.data, p.ssh, USER, p.keys, p.repositories])
            other.wait_for("NotASocket")
            other.process.wait(5)
            assert os.lstat(p.ssh).st_ino == before.st_ino and open(p.top + "/precious").read() == "precious"
            os.rmdir(p.ssh) if os.path.isdir(p.ssh) else os.unlink(p.ssh)
        # Somebody who can write there could answer in our place.
        os.chmod(p.run, 0o777)
        other = Process([DESK, p.data, p.ssh, USER, p.keys, p.repositories])
        other.wait_for("OpenDirectory")
        other.process.wait(5)
        os.chmod(p.run, 0o755)
        # A socket that is not ours any more stays when we stop.
        d = p.desk()
        os.unlink(p.ssh)
        theirs = socket.socket(socket.AF_UNIX)
        theirs.bind(p.ssh)
        assert d.stop() == 0 and os.path.exists(p.ssh)


def the_server_has_both_sockets():
    with place() as p:
        s = p.serve()
        s.wait_for("listening")
        assert stat.S_IMODE(os.stat(p.ssh).st_mode) == 0o666 and stat.S_IMODE(os.stat(p.control).st_mode) == 0o600
        done = run("ssh", "keys", "--socket", p.ssh, USER, *key(1))
        assert (done.returncode, done.stdout, done.stderr) == (0, b"", b""), done
        done = visit(p, "git-upload-pack 'ada/engine'")
        assert done.returncode == 128 and b"belongs to nobody" in done.stderr, done
        assert "admin" not in p.connect(p.control).send(ask(op="admin", do="x")).rest()[0][1].decode()
        again = p.serve()
        again.wait_for("Another server")
        assert again.process.wait(5) == 1
        assert s.stop() == 0 and not os.path.exists(p.ssh) and not os.path.exists(p.control)
        # Without the setting there is only the other one.
        with open(p.top + "/config.toml", "w") as f:
            f.write("")
        s = p.serve()
        s.wait_for("listening")
        assert not os.path.exists(p.ssh) and os.path.exists(p.control)
        s.process.kill()
        s.process.wait()
        # A leftover does not stop doctor, backup and the next start.
        for words in (["doctor"], ["migrate"], ["serve", "--check"]):
            done = run(*words, "--data", p.data)
            assert done.returncode == 0, (words, done)
        s = p.serve()
        s.wait_for("listening")
        assert s.stop() == 0


def wrong_settings_stop_the_start_before_the_database():
    with place() as p:
        cases = [
            ({"user": "nobody-has-this-name"}, "no user nobody-has-this-name", 2), ({"user": "root"}, "ssh.user", 2), ({"socket": "relative"}, "ssh.socket", 2),
            ({"socket": "/run/a b"}, "ssh.socket", 2), ({"socket": "/ssh.sock"}, "directory of its own", 2), ({"socket": p.top + "/missing/ssh.sock"}, "Could not make the socket", 1),
            ({"sessions": 0}, "ssh.sessions", 2), ({"port": 70000}, "ssh.port", 2), ({"host": "a b"}, "ssh.host", 2),
        ]
        for settings, words, code in cases:
            p.config(**settings)
            s = Process([BINARY, "serve", "--data", p.top + "/new", "--listen", "127.0.0.1:0", "--config", p.top + "/config.toml"])
            assert s.process.wait(10) == code, (settings, s.lines)
            s.thread.join()
            assert any(words in line for line in s.lines), (settings, s.lines)
            assert not os.path.exists(p.top + "/new"), settings


TESTS = [
    the_line_for_sshd_has_only_checked_parts,
    hooks_ask_the_server,
    what_a_crash_leaves_is_replaced_and_nothing_else,
    the_server_has_both_sockets,
    wrong_settings_stop_the_start_before_the_database,
]

def attempt(test):
    began = time.monotonic()
    try:
        note = test() or ""
        return True, f"ok      {test.__name__} ({time.monotonic() - began:.1f} s) {note}"
    except Exception as error:  # every test gets its turn
        import traceback
        where = traceback.extract_tb(error.__traceback__)
        line = next((f.lineno for f in where if f.name == test.__name__), 0)
        return False, f"FAILED  {test.__name__}, line {line}: {type(error).__name__}: {error}"


def main():
    global BINARY, DESK
    if len(sys.argv) < 2 or not os.path.isfile(sys.argv[1]):
        sys.exit(__doc__)
    BINARY = os.path.realpath(sys.argv[1])
    DESK = helper("link_desk")
    tests = [t for t in TESTS if len(sys.argv) == 2 or any(word in t.__name__ for word in sys.argv[2:])]
    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        results = list(pool.map(attempt, tests))
    for _, text in results:
        print(text)
    sys.exit(0 if tests and all(ok for ok, _ in results) else 1)


if __name__ == "__main__":
    main()
