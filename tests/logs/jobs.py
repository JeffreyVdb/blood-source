"""Runs and jobs for tests that have no engine and no runner: rows in the database, and what a runner does over HTTP."""

import base64
import hashlib
import http.client
import json
import secrets
import sqlite3
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from git.world import World  # noqa: E402

SERVICE = "/twirp/github.actions.results.api.v1.ArtifactService/"


class Jobs(World):
    """A server with one repository `ada/r`, whose run has the number 7."""

    def __init__(self, top, **more):
        super().__init__(top, people=("ada", "bob"), ssh=False, **more)
        self.links = {}

    def furnish(self, jobs):
        """Makes the repository and so many jobs that run, and answers them. The server does not run afterwards."""
        self.start()
        self.create("r", who="ada")
        self.server.stop()
        [(repository, owner)] = self.query("SELECT id, owner_id FROM repositories")
        with self.write() as db:
            db.execute("""INSERT INTO runs (id, repository_id, number, path, name, title, content, workflow_commit, event, payload, commit_id, ref, is_outside, state, approved_at, created_at)
                          VALUES (1, ?2, 7, 'a.yml', 'a', 'a', '', '', 'push', '{}', '', '', 0, 'running', ?1, ?1)""", (int(time.time() * 1000), repository))
            db.execute("UPDATE repositories SET has_actions = 1 WHERE id = ?", (repository,))
            made = [Job(self, n + 1) for n in range(jobs)]
            for job in made:
                db.execute("""INSERT INTO jobs (id, run_id, repository_id, owner_id, attempt, place, key, name, state, claim, token_hash, timeout_ms)
                              VALUES (?, 1, ?, ?, 1, ?, ?, 'j', 'running', ?, ?, 21600000)""",
                           (job.id, repository, owner, job.id, f"j{job.id}", f"c{job.id}", hashlib.sha256(job.token.encode()).digest()))
        db.close()
        return made

    def ours(self, method, path):
        """An address that only Blood Source has, asked as Ada, who administers the site."""
        status, text, _ = self.raw(method, "/api/blood-source/v1/" + path, Authorization="token " + self.tokens["ada"])
        assert status < 400, (method, path, status, text[:500], self.server.problems()[-5:])
        return json.loads(text) if text else None

    def write(self):
        db = sqlite3.connect(self.data / "blood-source.db", timeout=20)
        db.execute("PRAGMA foreign_keys = ON")
        return db


class Job:
    """What the runner of a job does. Each thread needs one of its own: see `again`."""

    def __init__(self, world, number, token=None):
        self.world, self.id, self.token = world, number, token or "bs_job_" + secrets.token_urlsafe(32)

    def again(self):
        return Job(self.world, self.id, self.token)

    def runtime_token(self):
        """The value of ACTIONS_RUNTIME_TOKEN, as docs/ACTIONS.md describes it."""
        def part(value):
            return base64.urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip("=")
        return f"{part({'alg': 'none', 'typ': 'JWT'})}.{part({'scp': f'Actions.Results:1:{self.id}'})}.{self.token}"

    def send(self, method, path, body=None, timeout=60, **headers):
        """The status and the body. A server that dies meanwhile is an OSError or an HTTPException."""
        link = http.client.HTTPConnection(self.world.server.address, timeout=timeout)
        try:
            link.request(method, path, body=body, headers=headers)
            answer = link.getresponse()
            return answer.status, answer.read()
        finally:
            link.close()

    def lines(self, first, lines):
        """Sends lines of `(time, step, text)`. Answers the status and the JSON."""
        status, text = self.send("POST", f"/api/blood-source/v1/runner/jobs/{self.id}/lines", json.dumps({"first": first, "lines": lines}), Authorization=f"Bearer {self.token}")
        return status, json.loads(text)

    def ask(self, function, **asked):
        status, text = self.send("POST", SERVICE + function, json.dumps(asked), Authorization=f"Bearer {self.runtime_token()}", Content_Type="application/json")
        return status, json.loads(text)

    def upload(self, name, content, blocks=2):
        """Sends an artifact as the client does. Answers its number, or the first answer that is no success."""
        status, made = self.ask("CreateArtifact", name=name, version=7)
        if status != 200:
            return status, made
        place = made["signed_upload_url"].split("/", 3)[3]
        size, names = len(content) // blocks + 1, []
        for n in range(blocks):
            names.append(base64.b64encode(b"%08d" % n).decode())
            status, text = self.send("PUT", f"/{place}&comp=block&blockid={names[-1].replace('=', '%3D').replace('+', '%2B')}", content[n * size:(n + 1) * size])
            if status != 201:
                return status, text
        listed = "".join(f"<Latest>{n}</Latest>" for n in names)
        status, text = self.send("PUT", f"/{place}&comp=blocklist", f"<BlockList>{listed}</BlockList>")
        if status != 201:
            return status, text
        status, done = self.ask("FinalizeArtifact", name=name, size=str(len(content)), hash="sha256:" + hashlib.sha256(content).hexdigest())
        return (200, int(done["artifact_id"])) if status == 200 else (status, done)

    def log(self):
        """All lines, as people get them: `(number, time, step, text)`."""
        out, at = [], 0
        while True:
            piece = self.world.ours("GET", f"repos/ada/r/actions/jobs/{self.id}/lines?limit=10000&from={at}")
            out += [(n["number"], n["time"], n["step"], n["text"]) for n in piece["lines"]]
            if piece["next"] == at:
                return out
            at = piece["next"]


def wait_until(world, what, why, seconds=30):
    end = time.monotonic() + seconds
    while not what():
        assert time.monotonic() < end, f"{why}\n{world.server.state()}"
        time.sleep(0.02)
