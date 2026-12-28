"""A server that speaks the protocol between runner and server, and nothing else of Blood Source.

docs/ACTIONS.md has the protocol. This one keeps everything in memory, so a test can look at what arrived, and it can
misbehave on request: be away, cut a connection before or after it did what was asked, or lose what it knew.
"""

import base64
import gzip
import http.client
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SECRET = "bs_run_" + "r" * 43
API = "/api/blood-source/v1/runner/"
# What goes to a real server, if there is one behind this.
PASSED_ON = ("/twirp/", "/api/blood-source/v1/artifacts/")


def new_token():
    return "bs_job_" + uuid.uuid4().hex + "abcdefghijk"


class Job:
    def __init__(self, number, given, token):
        self.id = number
        self.token = token or new_token()
        self.given = dict(given, id=number, token=self.token)
        self.claim = None
        self.starts = 0
        self.lines = []
        self.steps = {}
        self.annotations = []
        self.end = None
        self.finishes = 0
        self.cancel = False
        self.unwanted = False
        # The log takes no more.
        self.is_full = False
        self.beats = 0

    def text(self):
        return "\n".join(line[2] for line in self.lines)


class FakeServer:
    def __init__(self, git_root):
        from ports import reserve
        self.lock = threading.Condition()
        self.jobs = {}
        self.most_running = 0
        self.waiting = []
        self.claims = {}
        self.asked = []
        self.git_root = git_root
        self.git_asked = []
        self.private = set()
        self.wrong = []
        # What to do to requests whose path has this in it: a list of (pattern, how, count).
        self.troubles = []
        # The address of a real server that keeps logs and artifacts, if there is one.
        self.behind = None
        self.held = reserve()
        self.port = self.held.getsockname()[1]
        self.http = None
        self.up()

    # Being there, and not

    def up(self):
        owner = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *_):
                pass

            def do_POST(self):
                owner.handle(self)

            def do_GET(self):
                if owner.behind and self.path.startswith(PASSED_ON):
                    owner.pass_on(self, b"")
                else:
                    owner.serve_git(self, b"")

            do_PUT = do_POST

        self.http = ThreadingHTTPServer(self.held.getsockname(), Handler)
        threading.Thread(target=self.http.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def close(self):
        self.down()
        self.held.close()

    def down(self):
        self.http.shutdown()
        self.http.server_close()
        with self.lock:
            self.lock.notify_all()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}"

    def trouble(self, pattern, how, count=1):
        """`how`: "before" cuts the connection before anything is done, "after" when it is done, "busy" answers 503."""
        with self.lock:
            self.troubles.append([re.compile(pattern), how, count])

    def take_trouble(self, path):
        with self.lock:
            for one in self.troubles:
                if one[2] > 0 and one[0].search(path):
                    one[2] -= 1
                    return one[1]
        return None

    # Repositories, for actions

    def add_repository(self, name, files, tag="v1", private=False):
        """A repository with one commit. `files`: name to text, or to (text, mode). Answers the hash."""
        place = Path(self.git_root) / name
        work = Path(self.git_root) / "work" / name
        env = {"PATH": os.environ["PATH"], "HOME": "/nonexistent", "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null"}
        env.update({f"GIT_{who}_{what}": value for who in ("AUTHOR", "COMMITTER") for what, value in (("NAME", "t"), ("EMAIL", "t@example.com"))})

        def git(*words):
            return subprocess.run(["git", "-C", str(work), *words], check=True, capture_output=True, text=True, env=env).stdout.strip()

        if not work.exists():
            work.mkdir(parents=True)
            git("init", "--quiet", "--initial-branch=main")
        for path, text in files.items():
            text, mode = text if isinstance(text, tuple) else (text, None)
            (work / path).parent.mkdir(parents=True, exist_ok=True)
            if mode == "link":
                (work / path).symlink_to(text)
                continue
            (work / path).write_bytes(text if isinstance(text, bytes) else text.encode())
            if mode:
                (work / path).chmod(mode)
        git("add", "--all")
        git("commit", "--quiet", "--allow-empty", "-m", "One")
        git("tag", "--force", tag)
        if not place.exists():
            subprocess.run(["git", "init", "--quiet", "--bare", str(place)], check=True, env=env)
        git("push", "--quiet", "--force", str(place), "main", "--tags")
        if private:
            self.private.add(name)
        return git("rev-parse", "HEAD")

    def use_repository(self, name, place):
        """One that is on the disk already."""
        there = Path(self.git_root) / name
        there.parent.mkdir(parents=True, exist_ok=True)
        there.symlink_to(place)

    def serve_git(self, call, body):
        path, _, query = call.path.partition("?")
        found = re.fullmatch(r"/([\w.-]+/[\w.-]+)/(info/refs|git-upload-pack)", path)
        if not found or not (Path(self.git_root) / found[1]).is_dir():
            return self.answer(call, 404, "")
        name = found[1]
        said = call.headers.get("Authorization", "")
        secret = base64.b64decode(said[6:]).decode() if said[:6].lower() == "basic " else ""
        self.git_asked.append((name, found[2], secret))
        if name in self.private and secret not in [f"x-access-token:{j.token}" for j in self.jobs.values() if j.given.get("may_see") == name]:
            return self.answer(call, 401, "", {"WWW-Authenticate": "Basic"})
        words = ["git", "upload-pack", "--stateless-rpc"] + (["--advertise-refs"] if found[2] == "info/refs" else []) + [str(Path(self.git_root) / name)]
        env = {"PATH": os.environ["PATH"], "GIT_PROTOCOL": call.headers.get("Git-Protocol", "")}
        if call.headers.get("Content-Encoding") == "gzip":
            body = gzip.decompress(body)
        out = subprocess.run(words, input=body, capture_output=True, env=env).stdout
        kind = "advertisement" if found[2] == "info/refs" else "result"
        if kind == "advertisement" and "version=2" not in env["GIT_PROTOCOL"]:
            out = b"001e# service=git-upload-pack\n0000" + out
        call.send_response(200)
        call.send_header("Content-Type", f"application/x-git-upload-pack-{kind}")
        call.send_header("Content-Length", str(len(out)))
        call.end_headers()
        call.wfile.write(out)

    def pass_on(self, call, body):
        """Asks the real server the same, and answers what it says."""
        link = http.client.HTTPConnection(self.behind, timeout=60)
        try:
            headers = {k: v for k, v in call.headers.items() if k.lower() not in ("connection", "transfer-encoding", "content-length")}
            link.request(call.command, call.path, body=body, headers=headers)
            got = link.getresponse()
            text = got.read()
            call.send_response(got.status)
            for name, value in got.getheaders():
                if name.lower() not in ("connection", "transfer-encoding", "content-length", "date", "server"):
                    call.send_header(name, value)
            call.send_header("Content-Length", str(len(text)))
            call.end_headers()
            call.wfile.write(text)
            return got.status
        finally:
            link.close()

    # What tests ask

    def add(self, given, token=None):
        with self.lock:
            job = Job(len(self.jobs) + 1, given, token)
            self.jobs[job.id] = job
            self.waiting.append(job)
            self.lock.notify_all()
            return job

    def wait(self, what, seconds=120):
        """Until `what()` is true."""
        end = time.monotonic() + seconds
        with self.lock:
            while not what():
                left = end - time.monotonic()
                if left <= 0:
                    return False
                self.lock.wait(min(left, 0.5))
            return True

    # The protocol

    def handle(self, call):
        length = int(call.headers.get("Content-Length") or 0)
        body = call.rfile.read(length)
        if len(body) != length:
            call.close_connection = True
            return
        if self.behind and "chunked" in call.headers.get("Transfer-Encoding", ""):
            while size := int(call.rfile.readline().split(b";")[0], 16):
                body += call.rfile.read(size)
                call.rfile.readline()
            call.rfile.readline()
        if self.behind and call.path.startswith(PASSED_ON):
            self.pass_on(call, body)
            return
        if self.behind and call.path.endswith("/lines"):
            # The real one says how it went. This one only wants to know them too.
            if self.pass_on(call, body) == 200:
                self.do(call.path, call.headers.get("Authorization", ""), json.loads(body))
            return
        if call.path.endswith("/git-upload-pack"):
            self.serve_git(call, body)
            return
        how = self.take_trouble(call.path)
        if how == "before":
            call.close_connection = True
            return
        if how == "busy":
            self.answer(call, 503, None, {"Retry-After": "1"})
            return
        if how == "proxy":
            self.answer(call, 404, "<html>not here</html>")
            return
        status, said = self.do(call.path, call.headers.get("Authorization", ""), json.loads(body or b"{}"))
        if how == "after":
            call.close_connection = True
            return
        self.answer(call, status, said)

    @staticmethod
    def answer(call, status, said, headers=None):
        body = b"" if said is None else (said if isinstance(said, str) else json.dumps(said)).encode()
        try:
            call.send_response(status)
            for name, value in (headers or {}).items():
                call.send_header(name, value)
            call.send_header("Content-Length", str(len(body)))
            call.end_headers()
            call.wfile.write(body)
        except OSError:
            pass

    @staticmethod
    def no(status, code, **values):
        return status, {"code": code, "message": code, "values": values}

    def do(self, path, secret, said):
        if not path.startswith(API):
            return self.no(404, "not-found")
        path = path[len(API):]
        with self.lock:
            self.asked.append((path, said))
            self.lock.notify_all()
            if path == "claim":
                if secret != f"Bearer {SECRET}":
                    return self.no(401, "bad-credentials")
                return self.do_claim(said)
            found = re.fullmatch(r"jobs/(\d+)/(\w+)", path)
            job = self.jobs.get(int(found[1])) if found else None
            if not job or secret != f"Bearer {job.token}":
                return self.no(401, "bad-credentials")
            if job.unwanted:
                return self.no(401, "bad-credentials")
            if job.end is not None and found[2] != "finish":
                self.wrong.append(f"{path} after finish")
                return self.no(409, "job-done")
            return getattr(self, "do_" + found[2])(job, said)

    def do_claim(self, said):
        claim = said["claim"]
        end = time.monotonic() + min(said.get("wait", 0), 50)
        http = self.http
        has_waited = False
        while True:
            if claim in self.claims and has_waited:
                # The same runner asked again meanwhile, after a restart, and has the job. Another token would take it away.
                return 204, None
            if claim in self.claims:
                job = self.claims[claim]
                if job.starts or job.end is not None:
                    return self.no(409, "job-done")
                # Another token, and the first one stops working.
                job.token = job.given["token"] = new_token()
                return 200, job.given
            if self.waiting:
                job = self.waiting.pop(0)
                job.claim = claim
                self.claims[claim] = job
                return 200, job.given
            left = end - time.monotonic()
            if left <= 0 or http is not self.http:
                return 204, None
            self.lock.wait(min(left, 0.5))
            has_waited = True

    def do_start(self, job, _):
        job.starts += 1
        self.most_running = max(self.most_running, sum(j.starts > 0 and j.end is None for j in self.jobs.values()))
        return 200, {"cancel": job.cancel}

    def do_lines(self, job, said):
        first, lines = said["first"], said["lines"]
        have = len(job.lines)
        # As the real one, which takes no more at once.
        if len(lines) > 10_000:
            return self.no(422, "bad-body")
        if job.is_full:
            return self.no(413, "log-full")
        if first > have:
            return self.no(409, "log-gap", want=have)
        job.lines.extend(lines[have - first:])
        self.lock.notify_all()
        return 200, {"next": len(job.lines), "cancel": job.cancel}

    def do_steps(self, job, said):
        for step in said["steps"]:
            job.steps[step["number"]] = step
        job.annotations = said["annotations"]
        self.lock.notify_all()
        return 200, {"cancel": job.cancel}

    def do_beat(self, job, _):
        job.beats += 1
        return 200, {"cancel": job.cancel}

    def do_finish(self, job, said):
        if said["lines"] != len(job.lines):
            return self.no(409, "log-gap", want=len(job.lines))
        job.finishes += 1
        if job.end is not None and job.end != said:
            self.wrong.append(f"job {job.id} finished in two ways")
        job.end = said
        for step in said["steps"]:
            job.steps[step["number"]] = step
        self.lock.notify_all()
        return 200, {}


# Containers cannot reach what listens on 127.0.0.1 of the machine, and nothing here should listen for the whole network.
# So a program in the network of rootless Podman passes connections on, through a socket on the disk.

FORWARD = "10.213.77.1"


class Registry:
    """Images as a registry has them: those in the directory of an OCI image, under every name that somebody asks for."""

    def __init__(self, image):
        blobs = Path(image) / "blobs"
        first = json.loads((Path(image) / "index.json").read_text())["manifests"][0]
        self.asked = []
        owner = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *_):
                pass

            def do_GET(self):
                owner.asked.append(self.path)
                parts = self.path.split("/")
                kind, wanted = parts[-2], parts[-1]
                is_manifest = kind == "manifests"
                digest = first["digest"] if is_manifest and ":" not in wanted else wanted
                file = blobs / digest.replace(":", "/")
                known = kind in ("manifests", "blobs") and re.fullmatch(r"sha256:[0-9a-f]{64}", digest) and file.is_file()
                body = file.read_bytes() if known else b"{}"
                self.send_response(200 if known or self.path == "/v2/" else 404)
                self.send_header("Content-Type", first["mediaType"] if is_manifest else "application/octet-stream")
                self.send_header("Content-Length", str(len(body)))
                if known:
                    self.send_header("Docker-Content-Digest", digest)
                self.end_headers()
                if self.command == "GET":
                    self.wfile.write(body)

            do_HEAD = do_GET

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.address = f"127.0.0.1:{self.http.server_port}"
        threading.Thread(target=self.http.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def close(self):
        self.http.shutdown()
        self.http.server_close()


def pipe(one, other):
    """Copies both ways until both ends are done."""
    def copy(a, b):
        try:
            while piece := a.recv(65536):
                b.sendall(piece)
            b.shutdown(socket.SHUT_WR)
        except OSError:
            pass
    threads = [threading.Thread(target=copy, args=pair, daemon=True) for pair in ((one, other), (other, one))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    one.close()
    other.close()


def accept_all(listener, connect):
    while True:
        try:
            link, _ = listener.accept()
        except OSError:
            return

        def work(link=link):
            try:
                pipe(link, connect())
            except OSError:
                link.close()
        threading.Thread(target=work, daemon=True).start()


def bridge(path, port):
    """On the machine: from the socket to the server. Answers what ends it."""
    listener = socket.socket(socket.AF_UNIX)
    listener.bind(str(path))
    listener.listen(64)
    threading.Thread(target=accept_all, args=(listener, lambda: socket.create_connection(("127.0.0.1", port))), daemon=True).start()
    return listener


def forward(path, port):
    """In the network of Podman: from there to the socket."""
    subprocess.run(["ip", "address", "replace", FORWARD + "/32", "dev", "lo"], check=True)
    listener = socket.create_server((FORWARD, port), backlog=64)

    def connect():
        s = socket.socket(socket.AF_UNIX)
        s.connect(path)
        return s
    print("ready", flush=True)
    threading.Thread(target=accept_all, args=(listener, connect), daemon=True).start()
    # Until the test closes this, or is gone.
    sys.stdin.read()


if __name__ == "__main__":
    forward(sys.argv[1], int(sys.argv[2]))
