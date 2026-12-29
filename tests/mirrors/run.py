#!/usr/bin/env python3
"""Mirrors, with the real binary and the real git: tests/mirrors/run.py [binary] [name...]

The other side is most often a second Blood Source, and otherwise a small server in here that misbehaves. A small
program stands between Blood Source and Git. It holds a command for as long as a file is there, so each kill comes at a
known place, however fast the machine is.
"""

import base64
import concurrent.futures
import contextlib
import http.server
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from git.world import World as Base  # noqa: E402
from programs import write_program  # noqa: E402
from worker.run import wait  # noqa: E402

OWN = "/api/blood-source/v1/repos/"
SETTINGS = '[webhooks]\nallowed_hosts = "127.0.0.1, 127.0.0.3"\n[mirrors]\nallow_http = "yes"\n'
# A gate is a file `gate-<name>` with a side, a word and a directory: `after fetch /data/work`.
BETWEEN = """#!/bin/sh
side() {{
    for gate in {top}/gate-*; do
        read -r when what where 2> /dev/null < "$gate" || continue
        if [ "$when" = "$1" ] && case " $all " in *"--git-dir=$where"*" $what "*) ;; *) false ;; esac; then
            echo $$ > "$gate.by" && mv "$gate.by" "{top}/reached-${{gate#{top}/gate-}}"
            while [ -e "$gate" ]; do sleep 0.02; done
        fi
    done
}}
all="$*"
case "$all" in *"--git-dir={data}/work/"*) for w in fetch push; do case " $all " in *" $w "*) echo "$w" >> {top}/commands ;; esac; done ;; esac
case "$all" in *"--git-dir={data}/work/"*) export GIT_TRACE_PACKET={top}/packets ;; esac
side before
{extra}{git} "$@"
code=$?
side after
exit $code
"""


class World(Base):
    def close(self):
        if self.server and self.server.process.poll() is None:
            self.server.stop()
        if self.sshd:
            self.sshd.stop()


class Here(World):
    """The server that has the mirrors."""

    def __init__(self, top, more="", people=("root", "ada", "bob"), git="", ssh=False, **settings):
        Path(top).mkdir(exist_ok=True)
        between = Path(top) / "git"
        super().__init__(top, people=people, ssh=ssh, config=f'[git]\nprogram = "{between}"\n{SETTINGS}{more}')
        write_program(between, BETWEEN.format(top=self.top, data=self.data, git=shutil.which("git"), extra=git))
        self.settings, self.worker = settings, None
        self.start(**settings)

    def start(self, **settings):
        # The other servers listen on 127.0.0.1 too. Each forge advertises its own name.
        settings.setdefault("BLOOD_SOURCE_SSH_HOST", "ssh.here.test")
        return super().start(**settings)

    def restart(self):
        return self.start(**self.settings)

    def own(self, who, method, path, body=None, want=None):
        status, text, _ = self.raw(method, OWN + path, None if body is None else json.dumps(body), Authorization="token " + self.tokens[who])
        assert (status < 400) if want is None else status == want, (method, path, status, text[:500], self.server.problems()[-5:])
        return json.loads(text) if text else None

    def pull(self, address, name="copy", who="bob", want=201, **more):
        """A repository that follows another one. Nothing runs by itself, unless `mirror_interval` says so."""
        return self.ask(who, "POST", "repos/migrate", {"clone_addr": address, "repo_name": name, "mirror": True, "mirror_interval": "0", **more}, want)

    def mirror(self, repository, who="bob", direction="pull"):
        return next(m for m in self.own(who, "GET", f"{repository}/mirrors") if m["direction"] == direction)

    def is_busy(self):
        return bool(self.query("SELECT 1 FROM tasks WHERE kind = 'mirror.sync' AND state IN ('running', 'waiting')"))

    def settled(self, repository, seconds=60, direction="pull"):
        """Waits until the sync that was asked for has ended. Answers the row."""
        def ended():
            # The task may end between two reads. Take the result and the task state from one snapshot.
            rows = self.query("""SELECT m.synced_at, m.tried_at, m.failures, m.last_error, m.id FROM mirrors m
                                 WHERE m.repository_id = ? AND m.direction = ? AND NOT EXISTS (
                                     SELECT 1 FROM tasks WHERE kind = 'mirror.sync' AND subject = CAST(m.id AS TEXT)
                                     AND state IN ('running', 'waiting'))""", repository, direction)
            return rows and rows[0]

        return wait(ended, seconds, self.state)

    def synced(self, repository, direction="pull", seconds=60):
        row = self.settled(repository, seconds, direction)
        assert row[0] and not row[2] and not row[3], (row, self.state())
        return row

    def sync(self, repository, who="bob"):
        self.ask(who, "POST", f"repos/{repository}/mirror-sync")

    def close_gate(self, name, side, word, where=None):
        (self.top / f"reached-{name}").unlink(missing_ok=True)
        (self.top / f"{name}.new").write_text(f"{side} {word} {where or self.data / 'work'}\n")
        (self.top / f"{name}.new").rename(self.top / f"gate-{name}")

    def reached(self, name):
        wait((self.top / f"reached-{name}").exists, why=lambda: f"the gate {name}. {self.state()}")

    def open_gate(self, name):
        (self.top / f"gate-{name}").unlink(missing_ok=True)

    def commands(self, word):
        path = self.top / "commands"
        return path.read_text().split().count(word) if path.exists() else 0

    def jobs(self):
        return [p.name for p in (self.data / "work/orders").glob("[0-9]*") if p.is_dir()]

    def state(self):
        said = [e for e in (self.server.lines if self.server else []) if e and e["msg"] != "request"][-8:]
        worked = (self.top / "worker.log").read_text()[-1500:] if (self.top / "worker.log").exists() else ""
        return f"mirrors {self.query('SELECT id, address, synced_at, failures, last_error, is_active, off_because FROM mirrors')}, tasks " \
               f"{self.query('SELECT kind, subject, state, due_at, last_error FROM tasks')}, jobs {self.jobs()}, log {said}, worker {worked}"

    def serve_worker(self):
        with (self.top / "worker.log").open("ab") as log:
            self.worker = subprocess.Popen([self.program(), "--data", self.data, "worker"], stderr=log)
        def ready():
            with contextlib.suppress(ValueError, OSError):
                return json.loads((self.data / "work/results/worker.lock").read_text())["pid"] == self.worker.pid
        wait(ready, why=self.state)

    def close(self):
        for gate in self.top.glob("gate-*"):
            gate.unlink(missing_ok=True)
        if self.worker and self.worker.poll() is None:
            self.worker.kill()
            self.worker.wait()
        super().close()


@contextlib.contextmanager
def worlds(*makers):
    """Some servers in a directory of their own: functions that get the path of one."""
    made = []
    with tempfile.TemporaryDirectory(prefix="bs-mirrors-", ignore_cleanup_errors=True) as top:
        try:
            for n, maker in enumerate(makers):
                made.append(maker(Path(top) / str(n)))
            yield made
        except BaseException:
            for w in made:
                if isinstance(w, Here):
                    with contextlib.suppress(Exception):
                        print(w.state(), flush=True)
            raise
        finally:
            for w in reversed(made):
                w.close()


def plain(top, **more):
    top.mkdir(exist_ok=True)
    w = World(top, people=("ada", "eve"), ssh=more.pop("ssh", False), **more)
    w.start()
    return w


def source(there, name="src", format="sha1", commits=3, private=False):
    """A repository with two branches and two tags at the other server. Answers its number and a clone."""
    number = there.create(name, "ada", object_format_name=format, private=private)["id"]
    work = there.make(f"{name}-work", commits, 2000, format)
    there.git(None, "branch", "side/one", "HEAD~1", cwd=work)
    there.git(None, "tag", "plain", cwd=work)
    there.git(None, "tag", "-a", "-m", "annotated", "v1", "HEAD~1", cwd=work)
    push(there, work, name, "--all")
    push(there, work, name, "--tags")
    return number, work


def push(there, work, name, *words, who="ada", ok=True):
    flags = [w for w in words if w.startswith("--")]
    return there.git(who, "push", "-q", *flags, there.url(f"{who}/{name}", who, "http"), *(w for w in words if w not in flags), cwd=work, ok=ok)


def address(w, path):
    return f"http://{w.server.address}/{path}"


def pull_and_push():
    """A private import, a push on change, a forced branch, a deletion and the snapshot of both."""
    with worlds(plain, Here) as (there, here):
        src, work = source(there, private=True)
        dst = there.create("dst", "ada")["id"]
        made = here.pull(address(there, "ada/src"), auth_username="ada", auth_password=there.tokens["ada"])
        assert made["private"] and made["mirror"]
        copy = made["id"]
        here.synced(copy)
        assert here.check(copy) == there.refs(src)
        here.ask("bob", "POST", "repos/bob/copy/push_mirrors", {
            "remote_address": address(there, "ada/dst"), "remote_username": "ada", "remote_password": there.tokens["ada"],
            "interval": "0", "sync_on_commit": True,
        }, 200)
        here.synced(copy, "push")
        assert there.check(dst) == there.refs(src)
        here.git("bob", "push", here.url("bob/copy", "bob", "http"), "main:refs/heads/new", cwd=work, ok=False)
        here.ask("bob", "PATCH", "repos/bob/copy", {"enable_prune": True, "description": "local"})
        # The lending repository has another commit that the other side knows nothing about.
        repo = here.directory(copy)
        hidden = here.git(None, "commit-tree", "main^{tree}", "-m", "private", cwd=repo).stdout.strip()
        here.git(None, "update-ref", "refs/blood-source/kept/private", hidden, cwd=repo)
        trace = here.top / "packets"
        trace.write_text("")
        there.commit(work, "more")
        push(there, work, "src", "main")
        push(there, work, "src", "--delete", "plain")
        push(there, work, "src", "--force", "main:refs/tags/v1")
        here.sync("bob/copy")
        here.synced(copy)
        here.synced(copy, "push")
        assert here.check(copy) == there.check(dst) == there.refs(src)
        assert "want " in trace.read_text() and hidden not in trace.read_text()
        assert here.ask("bob", "POST", "repos/bob/copy/convert", want=200)["mirror"] is False
        push(here, work, "copy", "main:refs/heads/new", who="bob")


def ssh_and_rights():
    """The host changes keys. Only the exact replacement confirmed by an administrator can be used."""
    with worlds(lambda top: plain(top, ssh=True), lambda top: Here(top, BLOOD_SOURCE_MIRRORS_SILENCE_SECONDS="12", **lookup(top))) as (there, here):
        src, work = source(there, private=True)
        # sshd listens on the second checked address only.
        (here.top / "names").write_text("ssh.test 127.0.0.3 127.0.0.1\n")
        copy = here.pull(there.url("ada/src", "ada", "ssh").replace("127.0.0.1", "ssh.test"))["id"]
        mirror = here.mirror("bob/copy")
        there.ask("ada", "POST", "repos/ada/src/keys", {"title": "mirror", "key": mirror["public_key"], "read_only": True}, 201)
        # The first address accepts a connection but never sends an SSH greeting.
        with socket.socket() as quiet:
            quiet.bind(("127.0.0.3", there.sshd.port))
            quiet.listen()
            quiet.settimeout(45)
            here.sync("bob/copy")
            connection, _ = quiet.accept()
        with connection:
            here.synced(copy)
        assert here.check(copy) == there.refs(src)
        assert (here.top / "asked-ssh.test").read_text() == "x"
        old = here.mirror("bob/copy")["host_key"]["key"]
        sshd = there.sshd
        sshd.stop()
        (sshd.dir / "host").unlink()
        subprocess.run(["ssh-keygen", "-q", "-N", "", "-t", "ed25519", "-f", sshd.dir / "host"], check=True)
        with sshd.log.open("wb") as log:
            sshd.process = subprocess.Popen([sshd.process.args[0], "-D", "-e", "-f", sshd.dir / "config"], stdout=log, stderr=log)
        wait(lambda: "Server listening" in sshd.log.read_text(), why=sshd.log.read_text)
        here.sync("bob/copy")
        assert here.settled(copy)[2]
        changed = here.mirror("bob/copy")
        new = changed["offered_key"]["key"]
        assert changed["host_key"]["key"] == old != new
        path = f"bob/copy/mirrors/{mirror['id']}/host-key"
        here.own("bob", "POST", path, {"key": old}, 409)
        here.own("bob", "POST", path, {"key": new}, 200)
        here.synced(copy)
        assert here.mirror("bob/copy")["host_key"]["key"] == new

        # A filtered push may delete only matching branches. Its maker must retain administration.
        dst = there.create("dst", "ada")["id"]
        push(there, work, "dst", "main:refs/heads/outside", "main:refs/tags/untouched")
        before = there.refs(dst)
        member = "repos/bob/copy/collaborators/ada"
        here.ask("bob", "PUT", member, {"permission": "admin"}, 204)
        here.ask("ada", "POST", "repos/bob/copy/push_mirrors", {
            "remote_address": address(there, "ada/dst"), "remote_username": "ada", "remote_password": there.tokens["ada"],
            "interval": "0", "branch_filter": "main",
        }, 200)
        here.synced(copy, "push")
        now = there.check(dst)
        assert before.items() <= now.items() and now["refs/heads/main"] == there.refs(src)["refs/heads/main"]
        assert "refs/heads/side/one" not in now
        here.ask("bob", "DELETE", member, want=204)
        assert not here.mirror("bob/copy", direction="push")["is_active"]


def code_switch():
    """Switch off while fetching. Neither direction runs again before code comes back."""
    with worlds(plain, Here) as (there, here):
        src, work = source(there)
        here.create("original", "ada", private=False)
        copy = here.pull(address(there, "ada/src"))["id"]
        here.synced(copy)
        here.ask("bob", "POST", "repos/bob/copy/push_mirrors", {"remote_address": address(there, "ada/src"), "interval": "0"}, 200)
        here.settled(copy, direction="push")
        before = here.refs(copy)
        there.commit(work, "more")
        push(there, work, "src", "main")
        here.close_gate("off", "after", "fetch")
        here.sync("bob/copy")
        here.reached("off")
        results = "SELECT tried_at, synced_at, failures, last_error FROM mirrors ORDER BY id"
        recorded = here.query(results)
        here.ask("bob", "PATCH", "repos/bob/copy", {"has_code": False}, 200)
        here.open_gate("off")
        for path in ["mirror-sync", "push_mirrors-sync"]:
            here.ask("bob", "POST", f"repos/bob/copy/{path}", want=404)
        here.own("bob", "GET", "bob/copy/mirrors", want=404)
        here.ask("bob", "GET", "repos/bob/copy/keys", want=404)
        for path in ["mirrors", "mirrors/pull", "keys"]:
            status, _, _ = here.raw("GET", f"/api/blood-source/v1/page/bob/copy/settings/{path}", Authorization="token " + here.tokens["bob"])
            assert status == 404, (path, status)
        wait(lambda: not here.is_busy(), why=here.state)
        assert here.refs(copy) == before and here.query(results) == recorded
        here.close_gate("local", "before", "update-ref", here.directory(copy))
        here.ask("bob", "PATCH", "repos/bob/copy", {"has_code": True}, 200)
        here.reached("local")
        # Even the person whose sync is applying refs can still make a fork.
        here.ask("bob", "POST", "repos/ada/original/forks", {}, 202)
        here.open_gate("local")
        here.synced(copy)
        assert here.check(copy) == there.refs(src)


def interrupted_fetch():
    with worlds(plain, Here) as (there, here):
        number, work = source(there)
        here.serve_worker()
        copy = here.pull(address(there, "ada/src"))["id"]
        here.synced(copy)
        for side, word in (("after", "fetch"), ("after", "update-ref")):
            there.commit(work, word)
            push(there, work, "src", "main")
            here.close_gate("kill", side, word, here.directory(copy) if word == "update-ref" else None)
            here.sync("bob/copy")
            here.reached("kill")
            if word == "fetch":
                here.worker.kill()
                here.worker.wait()
                here.serve_worker()
            else:
                here.server.kill()
                here.restart()
            here.open_gate("kill")
            here.synced(copy)
            assert here.check(copy) == there.refs(number)


def untrusted_result():
    """Neither an invalid ref nor a pack the server cannot verify can cause pruning."""
    with worlds(plain, Here) as (there, here):
        _, work = source(there, private=True)
        secret = there.tokens["ada"]
        basic = base64.b64encode(f"ada:{secret}".encode()).decode()
        here.serve_worker()
        copy = here.pull(address(there, "ada/src"), auth_username="ada", auth_password=secret)["id"]
        here.synced(copy)
        before = here.check(copy)
        there.commit(work, "another")
        push(there, work, "src", "main")
        push(there, work, "src", "--delete", "plain")
        for damage in ("ref", "pack", "message"):
            here.close_gate("lie", "after", "fetch")
            here.sync("bob/copy")
            here.reached("lie")
            [job] = here.jobs()
            here.server.kill()
            here.open_gate("lie")
            result = here.data / "work/results" / job
            done = result / "done"
            wait(done.exists, why=here.state)
            if damage != "pack":
                answer = json.loads(done.read_text())
                made = json.loads(answer["made"])
                if damage == "ref":
                    tips = result / "tips"
                    tips.write_text(tips.read_text().replace("refs/heads/main", "refs/blood-source/kept/bad"))
                else:
                    made["failed"] = f"{secret}\n{basic}"
                answer["made"] = json.dumps(made)
                done.write_text(json.dumps(answer))
            else:
                pack = next((result / "git/objects/pack").glob("*.pack"))
                pack.unlink()
                pack.write_bytes(b"broken")
            here.restart()
            assert here.settled(copy)[2] and here.check(copy) == before
            shown = json.dumps(here.mirror("bob/copy")) + json.dumps(here.server.lines)
            assert secret not in shown and basic not in shown


def turns():
    """An owner with many large mirrors cannot take the whole worker. A retry alone survives a restart."""
    refuse = """case " $all " in
        *" ls-remote "*"/big/"*)
            root=$(dirname "$0")
            for arg in "$@"; do
                case "$arg" in
                    */big/*)
                        if ! mkdir "$root/first-${arg##*/}" 2>/dev/null; then
                            touch "$root/exclusive"
                            while [ -e "$root/gate-alone" ]; do sleep 0.05; done
                        fi ;;
                esac
            done
            touch "$root/started"
            while [ -e "$(dirname "$0")/gate-big" ]; do sleep 0.05; done
            echo 'fatal: Out of memory' >&2
            exit 1 ;;

    esac
    """
    with worlds(plain, lambda top: Here(top, git=refuse)) as (there, here):
        number, _ = source(there)
        here.serve_worker()
        here.close_gate("big", "before", "unused")
        large = [here.pull(address(there, f"big/{n}"), f"large{n}")["id"] for n in range(5)]
        wait((here.top / "started").exists, why=here.state)
        small = here.pull(address(there, "ada/src"), "small", "ada")["id"]
        here.synced(small)
        assert here.check(small) == there.refs(number)
        assert len(here.jobs()) == 1
        here.close_gate("alone", "before", "unused")
        here.open_gate("big")
        wait((here.top / "exclusive").exists, why=here.state)
        here.sync("ada/small", "ada")
        # Wait until another owner's request actually tried and yielded its turn.
        wait(lambda: here.query("""SELECT 1 FROM tasks t JOIN mirrors m ON t.subject = CAST(m.id AS TEXT)
                                  WHERE m.repository_id = ? AND t.kind = 'mirror.sync' AND t.state = 'waiting' AND t.due_at > t.created_at""", small), why=here.state)
        [only] = here.jobs()
        assert json.loads(json.loads((here.data / "work/orders" / only / "order.json").read_text())["asked"])["alone"]
        here.open_gate("alone")
        here.synced(small)
        for copy in large:
            assert here.settled(copy)[2]
        times = here.query("SELECT alone_since FROM mirrors WHERE repository_id = ?", large[0])
        assert times[0][0] and here.query("SELECT count(*) FROM mirrors WHERE alone_since IS NOT NULL") == [(len(large),)]
        here.server.kill()
        here.restart()
        here.sync("bob/large0")
        assert here.settled(large[0])[2] == 2
        assert times == here.query("SELECT alone_since FROM mirrors WHERE repository_id = ?", large[0])


class Odd(http.server.ThreadingHTTPServer):
    """A server that does what the first word of the path says, and writes down who came."""

    daemon_threads = True
    request_queue_size = 100

    def __init__(self, host="127.0.0.1", port=0):
        super().__init__((host, port), OddHandler)
        self.got, self.shut = [], threading.Event()
        self.host, self.elsewhere = host, ""
        threading.Thread(target=self.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def handle_error(self, *_):
        pass

    def url(self, path):
        return f"http://{self.host}:{self.server_port}/{path}"

    def close(self):
        self.shut.set()
        self.shutdown()
        self.server_close()


class OddHandler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def do_GET(self):
        s = self.server
        s.got.append((self.command, self.path, self.headers.get("Authorization")))
        if self.path.startswith("/never/"):
            s.shut.wait(120)
        elif self.path.startswith("/echo/"):
            secret = base64.b64decode(self.headers["Authorization"].split()[-1]).split(b":", 1)[1]
            # Make Git echo the sign-in across both cuts in its diagnostics.
            text = b"x" * 1980 + secret + b"\nAuthorization: Basic header-only\n" + secret + b"\n"
            text += (secret + b"\n") * 1800 + b"end of reply\n"
            self.send_response(400)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(text)))
            self.end_headers()
            self.wfile.write(text)
        elif s.elsewhere:
            self.send_response(302)
            self.send_header("Location", s.elsewhere)
            self.send_header("Content-Length", "0")
            self.end_headers()
        else:
            self.send_error(401)


@contextlib.contextmanager
def odd(host="127.0.0.1", port=0):
    s = Odd(host, port)
    try:
        yield s
    finally:
        s.close()


LOOKUP = r"""
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <dlfcn.h>
#include <fcntl.h>
#include <netdb.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
/* Just before the server discards a job whose result it has committed. */
static void discard(const char *to) {
    if (getenv("BS_TEST_DISCARD") && strstr(to, "/work/orders/") && strstr(to, ".gone")) raise(SIGKILL);
}
int rename(const char *from, const char *to) {
    discard(to);
    return ((__typeof__(&rename))dlsym(RTLD_NEXT, "rename"))(from, to);
}
int renameat(int a, const char *from, int b, const char *to) {
    discard(to);
    return ((__typeof__(&renameat))dlsym(RTLD_NEXT, "renameat"))(a, from, b, to);
}
/* Names that end with .test are in the file NAMES, as "name first then": the first question about one gets the first
 * address, and every later one the other. Each question is written down. */
int getaddrinfo(const char *name, const char *service, const struct addrinfo *hints, struct addrinfo **out) {
    static int (*real)(const char *, const char *, const struct addrinfo *, struct addrinfo **);
    if (!real) real = (int (*)(const char *, const char *, const struct addrinfo *, struct addrinfo **))dlsym(RTLD_NEXT, "getaddrinfo");
    size_t n = name ? strlen(name) : 0;
    if (n < 5 || strcmp(name + n - 5, ".test") != 0) return real(name, service, hints, out);
    const char *dir = getenv("NAMES");
    char path[4096], line[1024], want[256], first[64], then[64];
    snprintf(path, sizeof path, "%s/asked-%s", dir, name);
    int fd = open(path, O_WRONLY | O_CREAT | O_APPEND | O_CLOEXEC, 0600);
    if (fd < 0) return EAI_FAIL;
    int before = lseek(fd, 0, SEEK_END) > 0;
    if (write(fd, "x", 1) != 1) return EAI_FAIL;
    close(fd);
    snprintf(path, sizeof path, "%s/names", dir);
    FILE *f = fopen(path, "re");
    if (!f) return EAI_FAIL;
    int found = EAI_NONAME;
    while (fgets(line, sizeof line, f))
        if (sscanf(line, "%255s %63s %63s", want, first, then) == 3 && strcmp(want, name) == 0) {
            if (!strcmp(name, "ssh.test")) {
                found = real(first, service, hints, out);
                if (!found) {
                    struct addrinfo *last = *out;
                    while (last->ai_next) last = last->ai_next;
                    found = real(then, service, hints, &last->ai_next);
                }
            } else found = real(before ? then : first, service, hints, out);
            break;
        }
    fclose(f);
    return found;
}
"""


def lookup(top):
    """A library that answers for names, in front of the one of the system. Answers what a server needs to use it."""
    top.mkdir(exist_ok=True)
    (top / "lookup.c").write_text(LOOKUP)
    subprocess.run(["cc", "-shared", "-fPIC", "-O1", "-o", top / "lookup.so", top / "lookup.c", "-ldl"], check=True)
    return {"LD_PRELOAD": str(top / "lookup.so"), "NAMES": str(top)}


def names_change():
    """A name that leads to a good address when it is checked and to a bad one afterwards, and the other way round."""
    with odd() as redirect, tempfile.TemporaryDirectory(prefix="bs-names-") as names, worlds(plain) as (there,):
        names = Path(names)
        settings = lookup(names)
        port = int(there.server.address.rpartition(":")[2])
        number, _ = source(there)
        # At the same port, so that only the address tells them apart.
        with odd("127.0.0.2", port) as twin, worlds(lambda top: Here(top, BLOOD_SOURCE_PUBLIC_URL=twin.url(""), **settings)) as (here,):
            (names / "names").write_text("good.test 127.0.0.1 127.0.0.2\nbad.test 127.0.0.2 127.0.0.1\n")
            copy = here.pull(f"http://good.test:{port}/ada/src")["id"]
            here.synced(copy)
            assert here.check(copy) == there.refs(number)
            # Git talks to the other side at least twice, and nobody asked for the name again.
            assert (names / "asked-good.test").read_text() == "x", "the name was looked up again"
            assert not twin.got, twin.got
            bad = here.pull(f"http://bad.test:{port}/ada/src", "bad")["id"]
            assert here.settled(bad)[2] and not twin.got
            # A redirect to the public name of the forge itself must never be followed.
            redirect.elsewhere = twin.url("ada/src")
            moved = here.pull(redirect.url("src"), "moved")["id"]
            assert here.settled(moved)[2] and redirect.got and not twin.got


def own_names():
    """Compare names at setup and again at sync, even after the forge moves."""
    with worlds(plain, lambda top: Here(top, BLOOD_SOURCE_PUBLIC_URL="https://127.0.0.1", **lookup(top))) as (there, here):
        src, _ = source(there)
        # Another name on the same address still works.
        (here.top / "names").write_text("old.test 127.0.0.1 127.0.0.1\n")
        remote = address(there, "ada/src").replace("127.0.0.1", "old.test")
        copy = here.pull(remote)["id"]
        here.synced(copy)
        mirror = here.mirror("bob/copy")
        path = f"bob/copy/mirrors/{mirror['id']}"
        assert here.server.stop() == 0
        here.start(**lookup(here.top), BLOOD_SOURCE_PUBLIC_URL="https://Old.TEST.:8443", BLOOD_SOURCE_SSH_HOST="Git.Here.Test.")
        for url in ("http://OLD.test:8000/a/b", "https://git.here.test./a/b", "ssh://git@old.test.:2222/a/b", "git@GIT.here.test:a/b"):
            for follow in (True, False):
                error = here.pull(url, "another", mirror=follow, want=422)
                assert error["code"] == "mirror-here", error
            assert here.own("bob", "POST", "bob/copy/mirrors", {"address": url}, 422)["code"] == "mirror-here"
            assert here.own("bob", "PATCH", path, {"address": url}, 422)["code"] == "mirror-here"
        here.sync("bob/copy")
        result = here.settled(copy)
        assert result[2] == 1 and result[3] == error["message"], result
        assert (here.top / "asked-old.test").read_text() == "x"
        assert here.check(copy) == there.refs(src) and here.mirror("bob/copy")["address"] == remote
        here.own("bob", "PATCH", path, {"is_active": False}, 200)
        assert here.own("bob", "PATCH", path, {"is_active": True}, 422)["code"] == "mirror-here"


def secrets_stay_secret():
    secret = "s3cret-Of-The-Mirror"
    basic = base64.b64encode(f"ada:{secret}".encode()).decode()
    with odd() as bad, worlds(Here) as (here,):
        here.serve_worker()
        here.pull(bad.url("never/x"), auth_username="ada", auth_password=secret)
        wait(lambda: bad.got, why=here.state)
        assert bad.got[0][2] == f"Basic {basic}", bad.got

        def family(pid):
            yield Path(f"/proc/{pid}")
            for task in Path(f"/proc/{pid}/task").glob("*/children"):
                with contextlib.suppress(OSError):
                    for child in task.read_text().split():
                        yield from family(child)
        seen = []
        for proc in family(here.worker.pid):
            with contextlib.suppress(OSError):
                seen.append((proc / "comm").read_text().strip())
                for file in ("cmdline", "environ"):
                    data = (proc / file).read_bytes()
                    assert secret.encode() not in data and basic.encode() not in data
        assert "git-remote-http" in seen, seen

        def look():
            for f in here.top.rglob("*"):
                with contextlib.suppress(OSError):
                    if f.is_file():
                        data = f.read_bytes()
                        assert secret.encode() not in data and basic.encode() not in data, f"it is in {f}"

        look()
        said = json.dumps(here.mirror("bob/copy")) + json.dumps(here.ask("bob", "GET", "repos/bob/copy"))
        assert secret not in said and basic not in said and here.mirror("bob/copy")["has_secret"]
        # It ends with the mirror, and leaves nothing behind.
        here.ask("bob", "DELETE", "repos/bob/copy", want=204)
        wait(lambda: not here.jobs() and not here.is_busy(), why=here.state)
        look()
        echoed = here.pull(bad.url("echo/x"), "echo", auth_username="ada", auth_password=secret)["id"]
        failure = here.settled(echoed)[3]
        assert "s3cret" not in failure and "Mirror" not in failure and "header-only" not in failure, failure
        assert "***" in failure, failure
        # A new address does not get the password of the old one.
        here.pull(bad.url("status/401/x"), "second", auth_username="ada", auth_password=secret)
        second = here.query("SELECT id FROM repositories WHERE name = 'second'")[0][0]
        assert here.settled(second)[2]
        m = here.mirror("bob/second")
        count = len(bad.got)
        now = here.own("bob", "PATCH", f"bob/second/mirrors/{m['id']}", {"address": bad.url("status/401/y")})
        assert not now["has_secret"] and now["login"] == "", now
        assert here.settled(second)[2]
        assert all(g[2] is None for g in bad.got[count:]) and len(bad.got) > count, bad.got[count:]
        look()
        log = "".join(json.dumps(e) for e in here.server.lines if e) + (here.top / "worker.log").read_text()
        assert secret not in log and basic not in log


def killed_while_pushing_out():
    with worlds(plain, Here) as (there, here):
        target = there.create("target", "ada")["id"]
        mine = here.create("own")["id"]
        work = here.make("own-work", 3, 2000)
        here.git("bob", "push", "-q", here.url("bob/own", "bob", "http"), "main", cwd=work)
        here.serve_worker()
        here.close_gate("kill", "after", "push")
        here.ask("bob", "POST", "repos/bob/own/push_mirrors", {"remote_address": address(there, "ada/target"), "remote_username": "ada", "remote_password": there.tokens["ada"], "interval": "0"}, 200)
        here.reached("kill")
        here.server.kill()
        here.open_gate("kill")
        here.start(**lookup(here.top), BS_TEST_DISCARD="1")
        assert here.server.process.wait(timeout=60) == -signal.SIGKILL
        assert here.jobs() and here.query("SELECT synced_at FROM mirrors")[0][0]
        # Queue the next push before any worker can consume the outstanding task.
        here.start(BLOOD_SOURCE_WORKER_USER="no-such-mirror-worker")
        assert here.commands("push") == 1 and there.check(target) == here.refs(mine)
        here.commit(work, "after restart")
        push(here, work, "own", "main", who="bob")
        here.ask("bob", "POST", "repos/bob/own/push_mirrors-sync")
        assert here.server.stop() == 0
        here.restart()
        here.synced(mine, "push")
        assert here.commands("push") == 2 and there.check(target) == here.refs(mine)


def the_disk_is_full():
    script = Path(__file__).with_name("full_disk.py")
    r = subprocess.run([sys.executable, script, str(accounts.BINARY)], capture_output=True, encoding="utf-8", timeout=600)
    print("".join(f"        {line}\n" for line in r.stdout.splitlines()), end="", flush=True)
    assert r.returncode == 0, r.stderr[-3000:]


TESTS = [pull_and_push, code_switch, ssh_and_rights, names_change, own_names, secrets_stay_secret, interrupted_fetch, killed_while_pushing_out, untrusted_result, turns, the_disk_is_full]


def main():
    words = sys.argv[1:]
    if words and (Path(words[0]).is_file() or "/" in words[0]):
        accounts.BINARY = Path(words.pop(0)).resolve()
    if not accounts.BINARY.is_file():
        sys.exit(__doc__)
    names = [t.__name__ for t in TESTS]
    if wrong := [w for w in words if w not in names]:
        sys.exit(f"no test {', '.join(wrong)}. There are: {', '.join(names)}")
    chosen = [t for t in TESTS if not words or t.__name__ in words]
    failed = []

    def run(test):
        began = time.monotonic()
        try:
            note = test()
            print(f"ok      {test.__name__.replace('_', ' ')} ({time.monotonic() - began:.1f} s){f': {note}' if note else ''}", flush=True)
        except BaseException:
            failed.append(test.__name__)
            print(f"FAILED  {test.__name__}\n{traceback.format_exc()}", flush=True)

    with concurrent.futures.ThreadPoolExecutor(int(os.environ.get("BS_TEST_JOBS", "3"))) as pool:
        list(pool.map(run, chosen))
    if failed:
        sys.exit(f"{len(failed)} of {len(chosen)} failed: {', '.join(failed)}")


if __name__ == "__main__":
    main()
