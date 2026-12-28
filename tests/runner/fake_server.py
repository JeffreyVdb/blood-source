"""A server that speaks the protocol between runner and server, and nothing else of Blood Source.

docs/ACTIONS.md has the protocol. This one keeps everything in memory, so a test can look at what arrived, and it can
misbehave on request: be away, cut a connection before or after it did what was asked, or lose what it knew.
"""

import base64
import gzip
import json
import os
import re
import subprocess
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SECRET = "bs_run_" + "r" * 43
API = "/api/blood-source/v1/runner/"


class Job:
    def __init__(self, number, given):
        self.id = number
        self.token = "bs_job_" + uuid.uuid4().hex + "abcdefghijk"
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
        self.beats = 0

    def text(self):
        return "\n".join(line[2] for line in self.lines)


class FakeServer:
    def __init__(self, git_root, port=0):
        self.lock = threading.Condition()
        self.jobs = {}
        self.waiting = []
        self.claims = {}
        self.asked = []
        self.git_root = git_root
        self.git_asked = []
        self.private = set()
        self.wrong = []
        # What to do to requests whose path has this in it: a list of (pattern, how, count).
        self.troubles = []
        self.port = port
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
                owner.serve_git(self, b"")

        for _ in range(100):
            try:
                self.http = ThreadingHTTPServer(("127.0.0.1", self.port), Handler)
                break
            except OSError:
                time.sleep(0.1)
        self.http.daemon_threads = True
        self.port = self.http.server_address[1]
        threading.Thread(target=self.http.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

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
        secret = base64.b64decode(said[6:]).decode() if said.startswith("Basic ") else ""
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

    # What tests ask

    def add(self, given):
        with self.lock:
            job = Job(len(self.jobs) + 1, given)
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
    def no(status, code, **more):
        return status, dict({"code": code, "message": code}, **more)

    def do(self, path, secret, said):
        if not path.startswith(API):
            return self.no(404, "NOT_FOUND")
        path = path[len(API):]
        with self.lock:
            self.asked.append((path, said))
            self.lock.notify_all()
            if path == "claim":
                if secret != f"Bearer {SECRET}":
                    return self.no(401, "NOT_SIGNED_IN")
                return self.do_claim(said)
            found = re.fullmatch(r"jobs/(\d+)/(\w+)", path)
            job = self.jobs.get(int(found[1])) if found else None
            if not job or secret != f"Bearer {job.token}":
                return self.no(401, "NOT_SIGNED_IN")
            if job.unwanted:
                return self.no(409, "JOB_DONE")
            if job.end is not None and found[2] != "finish":
                self.wrong.append(f"{path} after finish")
                return self.no(409, "JOB_DONE")
            return getattr(self, "do_" + found[2])(job, said)

    def do_claim(self, said):
        claim = said["claim"]
        end = time.monotonic() + min(said.get("wait", 0), 50)
        http = self.http
        while True:
            if claim in self.claims:
                job = self.claims[claim]
                if job.starts:
                    return self.no(409, "JOB_DONE")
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

    def do_start(self, job, _):
        job.starts += 1
        return 200, {"cancel": job.cancel}

    def do_lines(self, job, said):
        first, lines = said["first"], said["lines"]
        have = len(job.lines)
        if first > have:
            return self.no(409, "LINES_MISSING", next=have)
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
            return self.no(409, "LINES_MISSING", next=len(job.lines))
        job.finishes += 1
        if job.end is not None and job.end != said:
            self.wrong.append(f"job {job.id} finished in two ways")
        job.end = said
        for step in said["steps"]:
            job.steps[step["number"]] = step
        self.lock.notify_all()
        return 200, {}
