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
import random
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
from programs import copy_program, helper, write_program  # noqa: E402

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


def a_session_passes_everything_through():
    with place() as p:
        p.desk()
        data = random.randbytes(5_000_000)
        done = visit(p, "git-upload-pack 'test/echo.git'", data)
        assert done.returncode == 0 and done.stdout == data and done.stderr == b"done\n", (done.returncode, len(done.stdout), done.stderr)
        done = visit(p, "git-upload-pack 'test/exit-7'")
        assert (done.returncode, done.stdout, done.stderr) == (7, b"out\n", b"err\n"), done
        done = visit(p, "", number=2, SSH_CONNECTION="192.0.2.7 51234 192.0.2.1 22")
        assert (done.returncode, done.stdout) == (0, b"") and b"key 2 at 192.0.2.7" in done.stderr, done
        for bad in ("ls", "sh", "git-upload-pack 'a/b'; ls", "git-upload-pack 'a'", "git-upload-pack a/b", "scp -t /", "\x1b[2J", "x" * 100_000):
            done = visit(p, bad)
            assert done.returncode == 128 and done.stdout == b"" and b"git@HOST" in done.stderr or b"OWNER/REPO" in done.stderr, (bad[:50], done)
            assert b"\x1b" not in done.stderr


def git_works_through_it():
    with place() as p:
        p.desk()
        home = p.top + "/home"
        os.makedirs(home)
        write_program(p.top + "/ssh", f'#!/bin/sh\nwhile [ "$1" = -o ]; do shift 2; done\nshift\nSSH_ORIGINAL_COMMAND="$*" exec {BINARY} ssh session --socket {p.ssh} --key 1\n')
        env = {**CLEAN, "HOME": home, "GIT_SSH": p.top + "/ssh", "GIT_SSH_VARIANT": "ssh", "GIT_CONFIG_NOSYSTEM": "1"}
        for who in ("AUTHOR", "COMMITTER"):
            env |= {f"GIT_{who}_NAME": "Ada", f"GIT_{who}_EMAIL": "ada@example.com"}

        def git(*words, ok=True):
            done = subprocess.run(["git", *words], capture_output=True, text=True, env=env, timeout=60)
            assert (done.returncode == 0) == ok, (words, done)
            return done.stdout + done.stderr

        git("init", "-q", "--bare", "-b", "main", p.repositories + "/ada/engine.git")
        git("init", "-q", "-b", "main", p.top + "/work")
        with open(p.top + "/work/big", "wb") as f:
            f.write(random.randbytes(3_000_000))
        git("-C", p.top + "/work", "add", ".")
        git("-C", p.top + "/work", "commit", "-qm", "One")
        git("-C", p.top + "/work", "push", "-q", "git@example.com:ada/engine.git", "main")
        for version in ("0", "2"):
            git("-c", f"protocol.version={version}", "clone", "-q", "ssh://git@example.com/ada/engine", f"{p.top}/clone{version}")
            with open(p.top + "/work/big", "rb") as a, open(f"{p.top}/clone{version}/big", "rb") as b:
                assert a.read() == b.read()
        with open(p.top + "/out.tar", "wb") as f:
            subprocess.run(["git", "archive", "--remote=git@example.com:ada/engine.git", "main"], stdout=f, env=env, check=True, timeout=30)
        assert os.path.getsize(p.top + "/out.tar") > 3_000_000
        assert "git@HOST" not in git("clone", "git@example.com:ada/missing.git", p.top + "/no", ok=False)


def a_client_that_vanishes_ends_its_session():
    with place() as p:
        d = p.desk(2)
        for name in ("quiet", "hold", "flood", "quiet", "hold", "flood"):
            c = subprocess.Popen(
                [BINARY, "ssh", "session", "--socket", p.ssh, "--key", "1"],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env={**CLEAN, "SSH_ORIGINAL_COMMAND": f"git-upload-pack 'test/{name}'"},
            )
            if name == "flood":
                c.stdout.read(1000)
            else:
                assert c.stderr.readline() == name.encode() + b"\n"
            if name == "quiet":
                c.stdin.close()  # The end of the input is not the end of the client.
                time.sleep(0.3)
                assert c.poll() is None
                c.stdout.close()  # That sshd has gone is.
                assert c.wait(5) == 1
            c.kill()
            c.wait()
            end = time.monotonic() + 5
            while sum("session" in line and "client left" in line for line in d.lines) == getattr(d, "seen", 0):
                assert time.monotonic() < end, (name, d.lines[-5:])
                time.sleep(0.01)
            d.seen = sum("session" in line and "client left" in line for line in d.lines)


def sessions_have_a_limit_and_accounts_a_share():
    with place() as p:
        p.desk(4)
        mine = [p.connect().send(session("hold", 1)) for _ in range(3)]
        for c in mine:
            assert c.frame() == (ERRORS, b"hold\n")
        refused = p.connect().send(session("hold", 1)).rest()
        assert len(refused) == 1 and refused[0][0] == REFUSED and b"Too many" in refused[0][1], refused
        other = p.connect().send(session("hold", 2))
        assert other.frame() == (ERRORS, b"hold\n")
        assert p.connect().send(session("hold", 2)).frame()[0] == REFUSED
        done = visit(p, "git-upload-pack 'test/hold'", number=2)
        assert done.returncode == 1 and b"Too many" in done.stderr and done.stdout == b"", done
        # Keys and hooks have threads of their own.
        assert run("ssh", "keys", "--socket", p.ssh, USER, *key(1)).stdout
        assert hook(p, "refs/heads/a").returncode == 0
        mine.pop().close()
        time.sleep(0.5)
        # The last quarter is for people who have none.
        assert p.connect().send(session("hold", 1)).frame()[0] == REFUSED
        third = p.connect().send(session("hold", 3))
        assert third.frame() == (ERRORS, b"hold\n")
        third.close()
        mine.pop().close()
        time.sleep(0.5)
        again = p.connect().send(session("hold", 1))
        assert again.frame() == (ERRORS, b"hold\n")
        # Another key of the same account is no way around it.
        assert p.connect().send(session("hold", 11)).frame()[0] == REFUSED
        # Whoever ends the input ends the session, and everything before that arrives.
        assert other.send(frame(INPUT, b"x" * 1000), frame(INPUT_END)).rest() == [(EXIT, b"\0")]


def sessions_that_stand_still_give_way():
    """Those that only hold places keep out nobody, neither their own account nor others."""
    with place() as p:
        d = p.desk(8)
        # Four accounts have all of them. The last one works.
        still = [p.connect().send(session("hold", n)) for n in (1, 11, 21, 31, 2, 12, 3)]
        busy = p.connect().send(session("hold", 4))
        for c in (*still, busy):
            assert c.frame() == (ERRORS, b"hold\n")
        assert p.connect().send(session("hold", 5)).frame()[0] == REFUSED
        end = time.monotonic() + 9
        while time.monotonic() < end:
            busy.send(frame(INPUT, bytes(60_000)))
            time.sleep(0.1)
        other = p.connect().send(session("hold", 5))
        assert other.frame() == (ERRORS, b"hold\n")
        # The first one was there for longest, and is told why it ended.
        told = still[0].rest()
        assert len(told) == 1 and told[0][0] == REFUSED and b"stood still" in told[0][1], told
        d.wait_for("stood still while others waited")
        # Not more than are needed end, and never one that works.
        for c in (busy, other, still[-1]):
            assert c.send(frame(INPUT_END)).rest() == [(EXIT, b"\0")]


def hook(p, *names, input=None, secret="secret", **more):
    lines = "".join(f"{'0' * 40} {'a' * 40} {name}\n" for name in names)
    env = {"BLOOD_SOURCE_HOOK_SOCKET": p.control, "BLOOD_SOURCE_HOOK_PUSH": "12", "BLOOD_SOURCE_HOOK_SECRET": secret, **more}
    return run("hook", "pre-receive", input=lines.encode() if input is None else input, env=env)


def hooks_ask_the_server():
    with place() as p:
        d = p.desk()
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


def nobody_can_block_or_break_the_sockets():
    with place() as p:
        d = p.desk(2, 2000, 1000, 1500, 8)
        cases = [
            b"\0", b"\xff" * 100, b"GET / HTTP/1.1\r\n\r\n", struct.pack(">BI", 1, 1 << 20), struct.pack(">BI", 1, 0xFFFFFFFF), frame(INPUT, b"x"), frame(REQUEST),
            frame(REQUEST, b"[]"), frame(REQUEST, b"{}"), frame(REQUEST, b"\xff\xfe"), frame(REQUEST, b"[" * 60000), ask(op="nothing"), ask(op="keys"), ask(op="session"),
            ask(op="session", key="1", command="", protocol="", connection=""), ask(op="session", key=1 << 70, command="", protocol="", connection=""),
            ask(op="admin"), ask(op="hook", push=1, secret="secret", quarantine=""),
        ]
        for case in cases:
            c = p.connect().send(case)
            got = c.rest()
            assert len(got) == 1 and got[0][0] == REFUSED and got[0][1].endswith(b"."), (case[:50], got)
        for op in (ask(op="keys", user=USER, kind="a", content="b"), session("echo")):
            assert p.connect(p.control).send(op).rest()[0][0] == REFUSED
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
        # Frames that do not belong into a session.
        for case in (frame(EXIT, b"\0"), b"\x63", struct.pack(">BI", INPUT, 1 << 30)):
            assert p.connect().send(session("hold"), case).rest()[-1][0] == REFUSED, case
        # Byte by byte works as well.
        c = p.connect()
        for b in session("exit-7") + frame(INPUT_END):
            c.send(bytes([b]))
        assert c.rest() == [(OUTPUT, b"out\n"), (ERRORS, b"err\n"), (EXIT, b"\x07")]
        # Those who say nothing, or half a thing, are told to go.
        began = time.monotonic()
        silent = [p.connect() for _ in range(4)] + [p.connect().send(session("echo")[:-1]) for _ in range(4)]
        ninth = p.connect().rest()
        assert ninth[0][0] == REFUSED and b"busy" in ninth[0][1] and time.monotonic() - began < 0.9, ninth
        assert hook(p, "refs/heads/a").returncode == 0, "the control socket suffers from the other one"
        for c in silent:
            got = c.rest()
            assert got[0][0] == REFUSED and b"too long" in got[0][1], got
        assert 0.9 < time.monotonic() - began < 3
        # So is a session in which nothing moves, also when the client does not read.
        assert p.connect().send(session("hold")).rest() == [(ERRORS, b"hold\n")]
        c = p.connect().send(session("flood"))
        d.wait_for("flood ended by Lost.Idle")
        rng = random.Random(7)
        for _ in range(300):
            c = p.connect(rng.choice([p.ssh, p.control]))
            good = rng.choice(cases + [session("echo"), session("exit-7")])
            bad = bytearray(good[:rng.randrange(1, 200)])
            for _ in range(rng.randrange(3)):
                bad[rng.randrange(len(bad))] = rng.randrange(256)
            c.send(bytes(bad))
            c.close()
        time.sleep(1.2)
        assert visit(p, "git-upload-pack 'test/echo'", b"fine").stdout == b"fine"
        assert d.stop() == 0


def the_log_says_a_refusal_once():
    with place() as p:
        d = p.desk()
        for _ in range(200):
            assert p.connect().send(ask(op="keys", user="somebody", kind="ssh-ed25519", content="b")).rest()[0][0] == REFUSED
        assert visit(p, "git-upload-pack 'test/echo'", b"fine").stdout == b"fine"
        assert d.stop() == 0
        said = [line for line in d.lines if "keys of another user" in line]
        assert len(said) == 1, (len(said), said[:2])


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
        # A program that the killed server was just starting still has the socket for a moment.
        with socket.socket(socket.AF_UNIX) as held:
            held.bind(p.ssh)
            held.listen()
            d = Process([DESK, p.data, p.ssh, USER, p.keys, p.repositories])
            time.sleep(0.3)
            assert d.process.poll() is None
        d.wait_for("ready")
        assert d.stop() == 0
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


def many_starts_at_once_give_one_server():
    with place() as p:
        for _ in range(5):
            old = p.desk()
            old.process.kill()
            old.process.wait()
            # Different data, one socket: only the socket itself can decide.
            for n in range(4):
                os.makedirs(f"{p.top}/data{n}", 0o700, exist_ok=True)
            all_of_them = [Process([DESK, f"{p.top}/data{n}", p.ssh, USER, p.keys, p.repositories]) for n in range(4)]
            for s in all_of_them:
                p.servers.append(s)
            end = time.monotonic() + 10
            while sum(any("ready" in x or "refused" in x for x in list(s.lines)) for s in all_of_them) < 4:
                assert time.monotonic() < end, [s.lines for s in all_of_them]
                time.sleep(0.01)
            living = [s for s in all_of_them if any("ready" in x for x in s.lines)]
            assert len(living) == 1, [s.lines for s in all_of_them]
            assert visit(p, "git-upload-pack 'test/echo'", b"fine").stdout == b"fine"
            assert living[0].stop() == 0


def long_paths_work():
    with place(deep="/".join(["long" * 12] * 4)) as p:
        assert len(p.control) > 200
        d = p.desk()
        assert hook(p, "refs/heads/a").returncode == 0
        assert visit(p, "git-upload-pack 'test/echo'", b"fine").stdout == b"fine"
        d.process.kill()
        d.process.wait()
        d = p.desk()
        assert hook(p, "refs/heads/refuse").returncode == 1
        assert d.stop() == 0 and not os.path.exists(p.control)


def stopping_waits_for_sessions_and_not_for_ever():
    with place() as p:
        d = p.desk(4, 3000)
        c = p.connect().send(session("echo"), frame(INPUT, b"one"))
        assert c.frame() == (OUTPUT, b"one")
        silent = p.connect()
        d.process.send_signal(signal.SIGTERM)
        time.sleep(0.5)
        assert not os.path.exists(p.ssh)
        done = visit(p, "git-upload-pack 'test/echo'")
        assert done.returncode == 1 and b"not running" in done.stderr, done
        # A push that is under way still gets its hook.
        done = hook(p, "refs/heads/a")
        assert done.returncode == 0, (done, d.lines)
        c.send(frame(INPUT, b"two"), frame(INPUT_END))
        assert c.rest() == [(OUTPUT, b"two"), (ERRORS, b"done\n"), (EXIT, b"\0")]
        assert d.process.wait(5) == 0
        assert silent.rest()[0][0] == REFUSED

        d = p.desk(4, 1000)
        waiting = [p.connect().send(session("hold")), p.connect().send(session("quiet"), frame(INPUT_END)), p.connect().send(session("flood", 2))]
        waiting[0].frame(), waiting[1].frame(), waiting[2].frame()
        began = time.monotonic()
        d.process.send_signal(signal.SIGTERM)
        got = waiting[0].rest()
        assert got[-1][0] == REFUSED and b"stopping" in got[-1][1], got
        waiting[2].rest()
        assert d.process.wait(5) == 0 and 0.8 < time.monotonic() - began < 3

        d = p.desk(4, 500)
        assert p.connect().send(session("stubborn")).frame() == (ERRORS, b"stubborn\n")
        began = time.monotonic()
        assert d.stop() == 1 and time.monotonic() - began < 5
        d.wait_for("did not end in time")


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
            ({"sessions": 0}, "ssh.sessions", 2), ({"port": 70000}, "ssh.port", 2), ({"host": "a b"}, "ssh.host", 2), ({"sessions": 1024}, "", None),
        ]
        for settings, words, code in cases:
            p.config(**settings)
            s = Process([BINARY, "serve", "--data", p.top + "/new", "--listen", "127.0.0.1:0", "--config", p.top + "/config.toml"])
            if code is None:
                # Few machines can have that many threads, and then the server says so.
                time.sleep(0.5)
                assert s.process.poll() in (None, 2)
                s.stop()
                continue
            assert s.process.wait(10) == code, (settings, s.lines)
            s.thread.join()
            assert any(words in line for line in s.lines), (settings, s.lines)
            assert not os.path.exists(p.top + "/new"), settings


def without_a_server_there_is_a_clear_word():
    with place() as p:
        for done in (run("ssh", "keys", "--socket", p.ssh, USER, *key(1)), visit(p, ""), hook(p, "refs/heads/a")):
            assert done.returncode == 1 and done.stdout == b"" and b"Blood Source is not running" in done.stderr, done
        # The commands are for a user who may not read the configuration, so they do not look.
        done = run("ssh", "keys", "--socket", p.ssh, USER, *key(1), env={"BLOOD_SOURCE_CONFIG": "/nonexistent"})
        assert b"nonexistent" not in done.stderr
        began = time.monotonic()
        for _ in range(20):
            run("ssh", "keys", "--socket", p.ssh, USER, *key(1))
        each = (time.monotonic() - began) / 20
        assert each < 0.2, f"{each * 1000:.0f} ms"
        return f"{each * 1000:.1f} ms for each start"


TESTS = [
    the_line_for_sshd_has_only_checked_parts, a_session_passes_everything_through, git_works_through_it, a_client_that_vanishes_ends_its_session,
    sessions_have_a_limit_and_accounts_a_share, sessions_that_stand_still_give_way, hooks_ask_the_server, nobody_can_block_or_break_the_sockets, what_a_crash_leaves_is_replaced_and_nothing_else,
    many_starts_at_once_give_one_server, long_paths_work, stopping_waits_for_sessions_and_not_for_ever, the_server_has_both_sockets,
    wrong_settings_stop_the_start_before_the_database, without_a_server_there_is_a_clear_word,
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
