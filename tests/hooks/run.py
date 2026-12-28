#!/usr/bin/env python3
"""Webhooks with real receivers, the real git and kills at random: tests/hooks/run.py [binary] [name...]

Most tests use a server that waits less between its tries (server/src/testing/server.blood).
The binary itself is for what must not be there: that way to wait less. The signatures are checked with
Python's own HMAC. Python's standard library and git only.

BLOOD_SOURCE_TEST_PROGRAMS   the built test_programs to use instead of building it
BLOOD_SOURCE_TEST_SECONDS    how long the server is killed at random, 25 by default
BLOOD_SOURCE_TEST_SEED       repeat the choices of an earlier run. Its timing cannot be repeated
"""

import base64
import concurrent.futures
import contextlib
import hashlib
import hmac
import http.server
import json
import os
import random
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from git.world import World  # noqa: E402
from hooks.compare import Ours  # noqa: E402
from hooks.steps import Play  # noqa: E402
from programs import helper  # noqa: E402
from repos.run import SHAPES, differences  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SECONDS = float(os.environ.get("BLOOD_SOURCE_TEST_SECONDS", "25"))
SEED = int(os.environ.get("BLOOD_SOURCE_TEST_SEED", random.randrange(1 << 32)))
REAL = None
ONE = "repos/bob/tool"
HOOKS = f"{ONE}/hooks"
OURS = "/api/blood-source/v1/repos/bob/tool/hooks"
SECRET = "a secret, naïve 🩸"
TOKEN = "Bearer of-the-receiver"
LOCAL = '[webhooks]\nallowed_hosts = "127.0.0.1, localhost"\n'
SHAPES.update(json.loads((ROOT / "tests" / "reviews" / "shapes.json").read_text())["shapes"])
# The fields of both descriptions. Those of the first exist in Forgejo's, those of the second in Gitea's.
SHAPES["Hook"] = {
    "active": "boolean", "authorization_header": "string", "branch_filter": "string", "config": "any", "content_type": "string", "created_at": "string",
    "events": ["string"], "id": "integer", "metadata": "any", "type": "string", "updated_at": "string", "url": "string", "name": "string",
}
SHAPES["HookDelivery"] = {
    "delivered_at": "string", "event_type": "string", "is_delivered": "boolean", "is_succeeded": "boolean", "request": "HookDeliveryRequest",
    "response": "HookDeliveryResponse", "uuid": "string",
}
SHAPES["HookDeliveryRequest"] = {"body": "string", "headers": "any", "http_method": "string", "url": "string"}
SHAPES["HookDeliveryResponse"] = {"body": "string", "headers": "any", "status": "integer"}


class Got:
    """A request that arrived."""

    def __init__(self, method, target, headers, body):
        self.method, self.target, self.headers, self.body, self.at = method, target, headers, body, time.monotonic()
        self.uuid, self.event, self.type = headers["X-Gitea-Delivery"], headers["X-Gitea-Event"], headers["X-Gitea-Event-Type"]

    @property
    def text(self):
        """The JSON as it was signed, however it was sent."""
        if self.method == "GET":
            return urllib.parse.parse_qs(urllib.parse.urlsplit(self.target).query)["payload"][0].encode()
        if self.headers["Content-Type"] == "application/x-www-form-urlencoded":
            return urllib.parse.parse_qs(self.body.decode(), strict_parsing=True)["payload"][0].encode()
        assert self.headers["Content-Type"] == "application/json"
        return self.body

    @property
    def json(self):
        return json.loads(self.text)


class Receiver(http.server.ThreadingHTTPServer):
    """Answers by the first word of the path: /ok, /status/500, /later/3 (fails three times), /to?..., /slow, /never, /headers, /body, /drip."""

    daemon_threads = True
    request_queue_size = 100

    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.got, self.changed, self.open = [], threading.Condition(), threading.Event()
        self.says = {}  # What to answer below a path, as (status, text). It wins over the first word.
        threading.Thread(target=self.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def handle_error(self, *_):
        pass  # The server hung up, as it should.

    def url(self, path="/ok"):
        return f"http://127.0.0.1:{self.server_port}{path}"

    def at(self, path=""):
        with self.changed:
            return [g for g in self.got if g.target.startswith(path)]

    def wait(self, count, path="", seconds=20):
        with self.changed:
            fine = self.changed.wait_for(lambda: sum(g.target.startswith(path) for g in self.got) >= count, seconds)
        assert fine, f"only {len(self.at(path))} of {count} arrived at {path}"
        return self.at(path)

    def close(self):
        self.open.set()
        self.shutdown()
        self.server_close()


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        room = self.server
        with room.changed:
            room.got.append(Got(self.command, self.path, self.headers, body))
            before = sum(g.target == self.path for g in room.got) - 1
            room.changed.notify_all()
        words = urllib.parse.urlsplit(self.path).path.split("/")[1:]
        status = {"status": lambda: int(words[1]), "later": lambda: 503 if before < int(words[1]) else 200, "to": lambda: 302}.get(words[0], lambda: 200)()
        if words[0] == "slow":
            room.open.wait(0.15)  # A kill in here makes it arrive twice.
        if words[0] == "never":
            room.open.wait(60)
            return
        if words[0] == "echo":
            # Everything that it got, in some of the forms in which programs write it.
            got = "\n".join([self.path, str(self.headers), body.decode()])
            text = "\n".join([got, urllib.parse.unquote(got), json.dumps(got), base64.b64encode(got.encode()).decode(), got[::-1]]).encode()
            self.send_response(int(words[1]))
            self.send_header("X-Echo", json.dumps(got)[:3000])
            self.send_header("Location", room.url(f"/ok?{urllib.parse.quote(got[:500])}"))
            self.send_header("Content-Length", str(len(text)))
            self.end_headers()
            self.wfile.write(text)
            return
        for start, (status, text) in room.says.items():
            if self.path.startswith(start):
                self.send_response(status)
                self.send_header("Content-Length", str(len(text)))
                self.end_headers()
                self.wfile.write(text.encode())
                return
        self.send_response(status)
        if words[0] == "to":
            self.send_header("Location", room.url("/ok/redirected"))
        if words[0] == "headers":
            for n in range(100_000):
                self.send_header(f"X-{n}", "x" * 1000)
                self.flush_headers()
        if words[0] == "drip":
            self.end_headers()
            for _ in range(600):
                self.wfile.write(b"x")
                if room.open.wait(0.1):
                    return
        if words[0] == "body":
            self.end_headers()
            for _ in range(10_000):
                self.wfile.write(b"x" * 100_000)
            return
        answer = b"thanks \xff<script>"
        self.send_header("Content-Length", str(len(answer)))
        self.end_headers()
        self.wfile.write(answer)

    do_POST = do_PUT = do_GET


def rewrite(w, text, *values):
    """Writes into the database beside the server, for what only older versions wrote."""
    with contextlib.closing(sqlite3.connect(w.data / "blood-source.db", timeout=20)) as db, db:
        db.execute(text, values)


def strange(test, head, body):
    """The address of a receiver that answers with `head`, which is not looked at, and `body`."""
    listener = socket.create_server(("127.0.0.1", 0))
    test.addCleanup(listener.close)

    def serve():
        while True:
            try:
                with listener.accept()[0] as s:
                    s.settimeout(5)
                    s.recv(65536)
                    s.sendall(head.encode() + b"Content-Length: %d\r\nConnection: close\r\n\r\n" % len(body) + body)
                    s.shutdown(socket.SHUT_WR)
                    while s.recv(65536):
                        pass
            except TimeoutError:
                pass
            except OSError:
                if listener.fileno() < 0:
                    return
    threading.Thread(target=serve, daemon=True).start()
    return f"http://127.0.0.1:{listener.getsockname()[1]}/"


# As a resolver that waits for a name server that never answers.
SLOW_NAMES = """
#define _GNU_SOURCE
#include <dlfcn.h>
#include <netdb.h>
#include <string.h>
#include <unistd.h>
int getaddrinfo(const char *name, const char *port, const struct addrinfo *hints, struct addrinfo **out) {
    int (*real)(const char *, const char *, const struct addrinfo *, struct addrinfo **) = dlsym(RTLD_NEXT, "getaddrinfo");
    if (name && strncmp(name, "slow", 4) == 0 && !(hints && hints->ai_flags & AI_NUMERICHOST)) sleep(60);
    return real(name, port, hints, out);
}
"""


def slow_names(where):
    """What makes a server wait a minute for every name that begins with `slow`."""
    (where / "names.c").write_text(SLOW_NAMES)
    subprocess.run([shutil.which("cc") or "gcc", "-shared", "-fPIC", "-o", where / "names.so", where / "names.c", "-ldl"], check=True)
    return {"LD_PRELOAD": str(where / "names.so")}


class Case(accounts.unittest.TestCase):
    maxDiff = None

    def world(self, people=("ada", "bob"), config=LOCAL, pace=600, start=True, **more):
        temporary = tempfile.TemporaryDirectory(prefix="bs-hooks-", ignore_cleanup_errors=True)
        self.addCleanup(temporary.cleanup)
        w = World(Path(temporary.name).resolve(), people=people, config=config, ssh=False, **more)
        w.pace = {"BS_TEST_PACE": str(pace)}
        self.addCleanup(w.close)
        if start:
            w.start(**w.pace)
        return w

    def receiver(self):
        r = Receiver()
        self.addCleanup(r.close)
        return r

    def tool(self, w, push=True):
        """`bob/tool` with one commit on `main`."""
        made = w.create("tool")["id"]
        here = w.make()
        if push:
            self.push(w, here)
        return made, here

    def push(self, w, here, *what, who="bob", **more):
        return w.git(who, "push", "-q", w.url("bob/tool", who, "http"), *(what or ["main"]), cwd=here, **more)

    def hook(self, w, url, where=HOOKS, who="bob", events=("push",), secret=SECRET, kind="forgejo", **more):
        config = {"url": url, "content_type": more.pop("content_type", "json"), "secret": secret}
        if "http_method" in more:
            config["http_method"] = more.pop("http_method")
        made = w.ask(who, "POST", where, {"type": kind, "config": config, "events": list(events), "active": True, **more}, 201)
        self.assertEqual(differences(made, "Hook"), [])
        return made["id"]

    def own(self, w, method, path="", body=None, want=200, who="bob"):
        headers = {"Authorization": "token " + w.tokens[who]} if who else {}
        status, text, _ = w.raw(method, OURS + path, None if body is None else json.dumps(body), **headers)
        self.assertEqual(status, want, (method, path, text))
        return json.loads(text) if text else None

    def log(self, w, hook):
        return self.own(w, "GET", f"/{hook}/deliveries?limit=50")

    def drained(self, w):
        """One snapshot: the last push has been read and every delivery and its task are over."""
        # A faster producer can leave hundreds more deliveries. Bound the time without progress.
        best = None
        while True:
            [(events, deliveries, tasks, due)] = w.query("""
                SELECT (SELECT max(id) FROM events) - coalesce((SELECT position FROM event_consumers WHERE name = 'hooks'), 0),
                       (SELECT count(*) FROM webhook_deliveries WHERE state = 'waiting'),
                       count(*), min(CASE WHEN state = 'waiting' THEN due_at ELSE 0 END)
                FROM tasks WHERE kind = 'webhook.deliver'""")
            left = events, deliveries, tasks
            if left == (0, 0, 0):
                return
            if best is None or left < best:
                best, until = left, time.monotonic() + 40
                # A kill can fall between recording the answer and removing the task.
                # After four cuts it rests for 64 seconds. When all remaining work
                # is waiting, count the 40 seconds from the earliest due time.
                # Only progress can move this deadline again.
                if not events and due:
                    delay = max(0, due - time.time_ns() // 1_000_000)
                    if delay > 3_600_000:
                        self.fail(f"webhook task resting for more than an hour: {delay} ms, {w.server.state()}")
                    until += delay / 1000
            if time.monotonic() >= until:
                pending = w.query("""SELECT t.id, t.state, t.cut_short, t.due_at - ?, d.state, d.attempts
                                     FROM tasks t LEFT JOIN webhook_deliveries d ON d.id = CAST(t.subject AS INTEGER)
                                     WHERE t.kind = 'webhook.deliver' ORDER BY t.due_at LIMIT 10""", time.time_ns() // 1_000_000)
                self.fail(f"events, deliveries and tasks left: {left}, task, state, cuts, ms until due, delivery, attempts: {pending}\n{w.server.state()}")
            time.sleep(0.05)

    def settled(self, w, hook, count=1, seconds=30):
        """The log of a webhook, newest first, once so many are over and none waits."""
        until = time.monotonic() + seconds
        while True:
            log = self.log(w, hook)
            if len(log) >= count and all(d["state"] != "waiting" for d in log):
                return log
            self.assertLess(time.monotonic(), until, log)
            time.sleep(0.05)

    def signed(self, got, secret=SECRET):
        """Every signature that the documentation names is right."""
        long, short = (hmac.new(secret.encode(), got.text, how).hexdigest() for how in (hashlib.sha256, hashlib.sha1))
        for name in ("X-Forgejo-Signature", "X-Gitea-Signature", "X-Gogs-Signature"):
            self.assertEqual(got.headers[name], long)
        self.assertEqual(got.headers["X-Hub-Signature-256"], f"sha256={long}")
        self.assertEqual(got.headers["X-Hub-Signature"], f"sha1={short}")
        for brand in ("Forgejo", "Gitea", "Gogs", "GitHub"):
            self.assertEqual((got.headers[f"X-{brand}-Delivery"], got.headers[f"X-{brand}-Event"]), (got.uuid, got.event))
        self.assertRegex(got.uuid, r"\A[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\Z")

    def refused(self, w, who, method, path, body, status, code):
        answer = w.ask(who, method, path, body, status)
        self.assertEqual(answer["code"], code, answer)
        return answer["message"]


class Sending(Case):
    def test_push(self):
        w, r = self.world(), self.receiver()
        self.tool(w)
        id = self.hook(w, r.url("/ok/push?a=b"), authorization_header=TOKEN, name="CI")
        plain = self.hook(w, r.url("/ok/plain"), name="Plain")
        here = w.work / "work"
        old = w.git(None, "rev-parse", "HEAD", cwd=here).stdout.strip()
        (here / "new file").write_text("x")
        (here / "file").unlink()
        w.git(None, "add", "-A", cwd=here)
        w.git(None, "commit", "-q", "-m", "second é", cwd=here)
        new = w.commit(here, "third")
        self.push(w, here)
        [got] = [g for g in r.wait(2) if g.target != "/ok/plain"]
        self.signed(got)
        self.assertEqual((got.method, got.target, got.event, got.type), ("POST", "/ok/push?a=b", "push", "push"))
        self.assertEqual((got.headers["Authorization"], got.headers["X-Gitea-Hook-Installation-Target-Type"]), (TOKEN, "repository"))
        p = got.json
        self.assertEqual((p["ref"], p["before"], p["after"], p["total_commits"]), ("refs/heads/main", old, new, 2))
        self.assertEqual([c["message"].strip() for c in p["commits"]], ["third", "second é"])
        self.assertEqual((p["commits"][1]["added"], p["commits"][1]["removed"], p["commits"][1]["modified"]), (["new file"], ["file"], []))
        self.assertEqual(p["head_commit"], p["commits"][0])
        self.assertTrue(p["compare_url"].endswith(f"/bob/tool/compare/{old}...{new}"), p["compare_url"])
        self.assertEqual((p["repository"]["full_name"], p["repository"]["private"], p["sender"]["login"], p["pusher"]["login"]), ("bob/tool", True, "bob", "bob"))
        self.assertEqual(differences(p["repository"], "Repository"), [])
        for commit in p["commits"]:
            self.assertEqual(differences(commit, "PayloadCommit"), [])

        # The log shows all of it, and not what is secret.
        [d] = self.settled(w, id)
        self.assertEqual((d["uuid"], d["state"], d["attempts"], d["problem"], d["repeats"], d["next_at"]), (got.uuid, "done", 1, "", None, None))
        self.assertEqual((d["request"]["body"], d["request"]["http_method"], d["request"]["url"]), (got.body.decode(), "POST", r.url("/ok/push?a=b")))
        # What was sent had a secret in it, so nothing of the answer is there but its status and its size.
        self.assertEqual(d["response"], {"status": 200, "headers": {}, "body": "", "size": 16, "is_hidden": True})
        self.assertEqual(d["request"]["headers"]["X-Gitea-Signature"], got.headers["X-Gitea-Signature"])
        gitea = w.ask("bob", "GET", f"{HOOKS}/{id}/deliveries", want=200)
        self.assertEqual(differences(gitea, ["HookDelivery"]), [])
        self.assertEqual(w.ask("bob", "GET", f"{HOOKS}/{id}/deliveries/{got.uuid}", want=200), gitea[0])
        self.assertEqual((gitea[0]["is_delivered"], gitea[0]["is_succeeded"]), (True, True))
        for text in (json.dumps(d), json.dumps(gitea), json.dumps(w.ask("bob", "GET", HOOKS)), json.dumps(self.own(w, "GET")), json.dumps(w.server.lines)):
            self.assertNotIn(TOKEN, text)
            self.assertNotIn(SECRET, text.encode().decode("unicode_escape", "ignore"))
            self.assertNotIn("a secret, na", text)
        # Without one, the log shows the answer.
        [d] = self.settled(w, plain)
        self.assertEqual((d["response"]["status"], d["response"]["is_hidden"], d["response"]["body"]), (200, False, "thanks \ufffd<script>"))
        # The database does not have the secrets either.
        for path in w.data.glob("blood-source.db*"):
            self.assertNotIn(TOKEN.encode(), path.read_bytes())
            self.assertNotIn(SECRET.encode(), path.read_bytes())

    def test_ways_to_send(self):
        w, r = self.world(), self.receiver()
        _, here = self.tool(w)
        self.hook(w, r.url("/ok/form"), content_type="form")
        self.hook(w, r.url("/ok/get?a=b"), http_method="get", kind="gitea")
        self.hook(w, r.url("/ok/plain"), secret="", kind="gogs")
        w.commit(here, "a & b = c + d % é\n\n#")
        self.push(w, here)
        for path in ("form", "get"):
            [got] = r.wait(1, f"/ok/{path}")
            self.signed(got)
            self.assertEqual(got.json["commits"][0]["message"].splitlines()[0], "a & b = c + d % é")
        self.assertEqual((got.method, got.body), ("GET", b""))
        self.assertIn("a=b", got.target)
        [got] = r.wait(1, "/ok/plain")
        self.assertFalse([k for k in got.headers if "Signature" in k])
        self.assertIsNone(got.headers["Authorization"])

    def test_branches_and_tags(self):
        w, r = self.world(), self.receiver()
        _, here = self.tool(w)
        all_of = self.hook(w, r.url("/ok/all"), events=["push", "create", "delete"])
        some = self.hook(w, r.url("/ok/some"), events=["push", "create", "delete"], branch_filter="{v*,release/**}")
        fresh = self.hook(w, r.url("/ok/made"), events=["create"])
        w.git(None, "tag", "v1", cwd=here)
        self.push(w, here, "main:release/a/b", "main:side", "v1")
        self.settled(w, all_of, 6)
        self.push(w, here, ":side", ":v1")
        self.settled(w, all_of, 9)
        self.settled(w, some, 6)
        self.settled(w, fresh, 3)
        seen = lambda path: sorted((g.type, g.json["ref"]) for g in r.at(path))  # noqa: E731
        made = [("create", "refs/heads/release/a/b"), ("create", "refs/heads/side"), ("create", "refs/tags/v1")]
        pushed = [("push", "refs/heads/release/a/b"), ("push", "refs/heads/side"), ("push", "refs/tags/v1")]
        self.assertEqual(seen("/ok/all"), sorted(made + pushed + [("delete", "refs/heads/side"), ("delete", "refs/tags/v1"), ("push", "refs/tags/v1")]))
        self.assertEqual(seen("/ok/some"), sorted([made[0], made[2], pushed[0], pushed[2], ("delete", "refs/tags/v1"), ("push", "refs/tags/v1")]))
        self.assertEqual(seen("/ok/made"), made)
        kinds = {g.json["ref"]: g.json["ref_type"] for g in r.at("/ok/all") if g.type != "push"}
        self.assertEqual(kinds, {"refs/heads/release/a/b": "branch", "refs/heads/side": "branch", "refs/tags/v1": "tag"})
        # A branch that begins where main is brings no commits, and says where it is.
        [side] = [g.json for g in r.at("/ok/all") if (g.type, g.json["ref"]) == ("push", "refs/heads/side")]
        self.assertEqual((side["commits"], side["before"], side["head_commit"]["id"]), ([], "0" * 40, side["after"]))

    def test_retries(self):
        w, r = self.world(), self.receiver()
        _, here = self.tool(w)
        better, worse, moved = (self.hook(w, r.url(path)) for path in ("/later/2", "/status/500", "/to/x"))
        w.commit(here)
        self.push(w, here)
        [d] = self.settled(w, better)
        self.assertEqual((d["state"], d["attempts"], d["problem"], d["response"]["status"]), ("done", 3, "", 200))
        self.assertEqual({g.uuid for g in r.at("/later")}, {d["uuid"]})
        self.assertEqual(len({g.body for g in r.at("/later")}), 1)

        # 1, 5, 30, 120, 360 and 720 minutes, here 600 times faster.
        end = time.monotonic() + 10
        while not (d := self.log(w, worse)[0])["next_at"]:  # not while it is being sent
            self.assertLess(time.monotonic(), end)
        self.assertEqual((d["state"], d["finished_at"]), ("waiting", None))
        times = [g.at for g in r.wait(4, "/status/500")]
        for (one, two), want in zip(zip(times, times[1:]), (0.1, 0.5, 3)):
            self.assertTrue(want <= two - one < want + 2, (two - one, want))

        # A redirect is not followed, and the log says where it would have led. Another try would only hear the same.
        [d] = self.settled(w, moved)
        self.assertEqual((d["response"]["status"], d["state"], d["attempts"]), (302, "failed", 1))
        self.assertIn(f"redirect to {r.url('/ok/redirected')}", d["problem"])
        self.assertEqual(r.at("/ok"), [])

    def test_gives_up_and_repeats(self):
        w, r = self.world(pace=20_000), self.receiver()
        _, here = self.tool(w)
        id = self.hook(w, r.url("/later/7"))
        w.commit(here)
        self.push(w, here)
        [first] = self.settled(w, id)
        self.assertEqual((first["state"], first["attempts"], first["problem"], len(r.at())), ("failed", 7, "The answer had the status 503.", 7))
        shape = self.own(w, "GET", f"/{id}")
        self.assertEqual(shape["last_state"], "failed")
        # A person has it sent again: a new one, of the same, that names the first. Also when repeating the repeat.
        again = self.own(w, "POST", f"/{id}/deliveries/{first['uuid']}/repeat", want=201)
        self.assertEqual((again["repeats"], again["request"]["body"], again["state"]), (first["uuid"], first["request"]["body"], "waiting"))
        self.assertNotEqual(again["uuid"], first["uuid"])
        self.settled(w, id, 2)
        third = self.own(w, "POST", f"/{id}/deliveries/{again['uuid']}/repeat", want=201)
        self.assertEqual(third["repeats"], first["uuid"])
        self.assertEqual([d["state"] for d in self.settled(w, id, 3)], ["done", "done", "failed"])
        self.assertEqual([g.uuid for g in r.at()[7:]], [again["uuid"], third["uuid"]])
        self.assertEqual(w.query("SELECT count(*) FROM webhook_payloads"), [(1,)])

    def test_the_test(self):
        w, r = self.world(), self.receiver()
        self.tool(w)
        id = self.hook(w, r.url("/ok"), events=["issues"], active=False)
        w.ask("bob", "POST", f"{HOOKS}/{id}/tests", want=204)
        self.own(w, "POST", f"/{id}/tests?ref=main", want=201)
        self.settled(w, id, 2)
        for got in r.at():
            self.signed(got)
            self.assertEqual((got.type, got.json["ref"], len(got.json["commits"])), ("push", "refs/heads/main", 1))
        self.refused(w, "bob", "POST", f"{HOOKS}/{id}/tests?ref=nowhere", None, 422, "no-such-branch")
        # An empty repository can be tested too.
        w.create("empty")
        other = self.hook(w, r.url("/ok/empty"), "repos/bob/empty/hooks")
        w.ask("bob", "POST", f"repos/bob/empty/hooks/{other}/tests", want=204)
        self.assertEqual(r.wait(1, "/ok/empty")[0].json["commits"], [])

    def test_switched_off_and_deleted(self):
        w, r = self.world(), self.receiver()
        _, here = self.tool(w)
        off, gone = self.hook(w, r.url("/status/500/off")), self.hook(w, r.url("/status/500/gone"))
        w.commit(here)
        self.push(w, here)
        r.wait(1, "/status/500/off")
        r.wait(1, "/status/500/gone")
        w.ask("bob", "PATCH", f"{HOOKS}/{off}", {"active": False}, 200)
        w.ask("bob", "DELETE", f"{HOOKS}/{gone}", want=204)
        [d] = self.settled(w, off)
        self.assertEqual(d["state"], "failed")
        self.assertIn("switched off", d["problem"])
        self.assertEqual(w.query("SELECT count(*) FROM webhook_deliveries WHERE webhook_id = ?", gone), [(0,)])
        # Neither is what it had not sent before it was switched off and on again.
        back = self.hook(w, r.url("/status/500/back"))
        w.commit(here)
        self.push(w, here)
        r.wait(3, "/status/500/back")
        for active in (False, True):
            w.ask("bob", "PATCH", f"{HOOKS}/{back}", {"active": active}, 200)
        [d] = self.settled(w, back)
        self.assertEqual((d["state"], len(r.at("/status/500/back"))), ("failed", 3))
        self.assertIn("switched off", d["problem"])
        w.ask("bob", "DELETE", f"{HOOKS}/{back}", want=204)
        # What happens while it is off is not sent afterwards.
        w.commit(here)
        self.push(w, here)
        w.ask("bob", "PATCH", f"{HOOKS}/{off}", {"active": True, "config": {"url": r.url("/ok/on")}}, 200)
        last = w.commit(here)
        self.push(w, here)
        self.assertEqual([g.json["after"] for g in r.wait(1, "/ok/on")], [last])
        self.drained(w)
        self.assertEqual((len(r.at("/ok/on")), w.query("SELECT count(*) FROM tasks WHERE kind = 'webhook.deliver'")), (1, [(0,)]))


class Makers(Case):
    """A webhook tells what its maker may hear, for as long as they may."""

    def off(self, w, hook, where=OURS, who="bob"):
        status, text, _ = w.raw("GET", where, Authorization="token " + w.tokens[who])
        self.assertEqual(status, 200, text)
        [one] = [h for h in json.loads(text) if h["id"] == hook]
        return one["is_active"], one.get("off_because"), one.get("maker")

    def test_removed(self):
        w, r = self.world(people=("ada", "bob", "carol")), self.receiver()
        _, here = self.tool(w)
        w.ask("bob", "PUT", f"{ONE}/collaborators/carol", {"permission": "admin"}, 204)
        hers, his = self.hook(w, r.url("/ok/hers"), who="carol"), self.hook(w, r.url("/ok/his"))
        w.commit(here)
        self.push(w, here)
        r.wait(1, "/ok/hers")
        w.ask("bob", "PUT", f"{ONE}/collaborators/carol", {"permission": "write"}, 204)
        self.assertEqual((self.off(w, hers), self.off(w, his)), ((False, "maker", "carol"), (True, None, "bob")))
        w.commit(here)
        self.push(w, here)
        r.wait(2, "/ok/his")
        self.drained(w)
        self.assertEqual(len(r.at("/ok/hers")), 1)
        # A test by hand goes nowhere either: the address is still the one that Carol chose.
        self.own(w, "POST", f"/{hers}/tests", None, 201)
        self.drained(w)
        self.assertEqual((len(r.at("/ok/hers")), self.log(w, hers)[0]["state"]), (1, "failed"))
        self.assertIn("may no longer administer", self.log(w, hers)[0]["problem"])
        # Bob answers for it from now on.
        w.ask("bob", "PATCH", f"{HOOKS}/{hers}", {"active": True}, 200)
        self.assertEqual(self.off(w, hers), (True, None, "bob"))
        w.commit(here)
        self.push(w, here)
        r.wait(2, "/ok/hers")

    def test_what_still_waits(self):
        """Nothing is sent after the right is gone, also not what was to be sent before."""
        w, r = self.world(people=("ada", "bob", "carol")), self.receiver()
        _, here = self.tool(w)
        w.ask("bob", "PUT", f"{ONE}/collaborators/carol", {"permission": "admin"}, 204)
        hers = self.hook(w, r.url("/status/500/hers"), who="carol")
        w.commit(here)
        self.push(w, here)
        r.wait(1, "/status/500/hers")
        w.admin("person", "disable", "carol")
        [d] = self.settled(w, hers)
        sent = len(r.at("/status/500/hers"))
        self.assertEqual((d["state"], self.off(w, hers)[:2]), ("failed", (False, "maker")))
        self.drained(w)
        self.assertEqual(len(r.at("/status/500/hers")), sent)

    def test_who_shows_commits_is_not_sent(self):
        """The line that a private fork shows its commits, or does not any more, stays on the page."""
        w, r = self.world(people=("ada", "bob", "carol")), self.receiver()
        self.tool(w)
        w.ask("bob", "PATCH", ONE, {"private": False})
        w.ask("carol", "POST", f"{ONE}/forks", {"name": "fork"}, 202)
        give_up = time.monotonic() + 20
        while w.ask("carol", "GET", "repos/carol/fork")["empty"] and time.monotonic() < give_up:
            time.sleep(0.05)
        w.ask("carol", "POST", "repos/carol/fork/contents/new.txt", {"content": "MQ==", "branch": "main", "new_branch": "fix", "message": "one"}, 201)
        number = w.ask("carol", "POST", f"{ONE}/pulls", {"title": "From elsewhere", "base": "main", "head": "carol:fix"}, 201)["number"]
        w.ask("carol", "PATCH", "repos/carol/fork", {"private": True})
        self.hook(w, r.url("/ok"), events=["pull_request"])
        for method in ("PUT", "DELETE"):
            status, text, _ = w.raw(method, f"/api/blood-source/v1/{ONE}/pulls/{number}/shared-head", None, Authorization="token " + w.tokens["carol"])
            self.assertEqual(status, 204, text)
        w.ask("bob", "PATCH", f"{ONE}/pulls/{number}", {"title": "Another title"}, 201)
        r.wait(1, "/ok")
        self.assertEqual([g.json["action"] for g in r.at("/ok")], ["edited"])

    def test_transferred_and_organisations(self):
        w, r = self.world(people=("ada", "bob", "carol")), self.receiver()
        self.tool(w)
        for who, name in (("bob", "acme"), ("bob", "guild")):
            w.ask(who, "POST", "orgs", {"username": name}, 201)
        teams = {t["name"]: t["id"] for t in w.ask("bob", "GET", "orgs/acme/teams")}
        w.ask("bob", "PUT", f"teams/{teams['Owners']}/members/carol", None, 204)
        w.ask("bob", "POST", "orgs/acme/repos", {"name": "one"}, 201)
        there = "/api/blood-source/v1/repos/{}/one/hooks"
        hers, his = (self.hook(w, r.url(f"/ok/{who}"), "repos/acme/one/hooks", who=who, events=["repository"]) for who in ("carol", "bob"))
        whole = self.hook(w, r.url("/ok/whole"), "orgs/acme/hooks", who="carol", events=["repository"])
        # Whoever administers the new place too keeps theirs.
        w.ask("bob", "POST", "repos/acme/one/transfer", {"new_owner": "guild"}, 202)
        self.assertEqual((self.off(w, hers, there.format("guild")), self.off(w, his, there.format("guild"))), ((False, "maker", "carol"), (True, None, "bob")))
        # And that of an organisation ends with the role of whoever made it.
        self.assertTrue(w.ask("bob", "GET", f"orgs/acme/hooks/{whole}")["active"])
        w.ask("bob", "DELETE", f"teams/{teams['Owners']}/members/carol", None, 204)
        self.assertFalse(w.ask("bob", "GET", f"orgs/acme/hooks/{whole}")["active"])


class Guard(Case):
    def test_refuses_internal_addresses(self):
        w = self.world(config="")
        self.tool(w)
        for host in ("127.0.0.1", "localhost", "127.1", "2130706433", "0x7f000001", "0177.0.0.1", "0", "[::1]", "[::ffff:127.0.0.1]", "[::ffff:7f00:1]", "[::]", "10.0.0.1",
                     "172.16.0.1", "192.168.1.1", "100.64.0.1", "169.254.169.254", "[fe80::1]", "[fd00::1]", "[64:ff9b::7f00:1]", "[2002:7f00:1::]", "224.0.0.1",
                     "255.255.255.255"):
            for port in ("", ":8080"):
                said = self.refused(w, "bob", "POST", HOOKS, {"type": "gitea", "config": {"url": f"http://{host}{port}/", "content_type": "json"}}, 422, "webhook-internal")
            self.assertIn("internal", said)
        for url in ("", "ftp://example.com/", "http://user:pass@example.com/", "http://example.com@127.0.0.1/", "http://a b/", "javascript:x", "http://example.com/\r\nX: y"):
            self.refused(w, "bob", "POST", HOOKS, {"type": "gitea", "config": {"url": url, "content_type": "json"}}, 422, "bad-webhook-url")
        self.assertEqual(w.ask("bob", "GET", HOOKS), [])
        # An address that can be reached is one thing; changing it to an internal one is refused as well.
        id = self.hook(w, "http://192.0.32.10/")
        self.refused(w, "bob", "PATCH", f"{HOOKS}/{id}", {"config": {"url": "http://127.0.0.1/"}}, 422, "webhook-internal")

    def test_looks_again_at_every_delivery(self):
        w, r = self.world(), self.receiver()
        _, here = self.tool(w)
        id = self.hook(w, r.url("/ok"))
        w.server.kill()
        w.config.write_text(w.config.read_text().replace(LOCAL, ""))
        w.start(**w.pace)
        w.commit(here)
        self.push(w, here)
        [d] = self.settled(w, id)
        self.assertEqual((d["state"], d["response"], r.at()), ("failed", None, []))
        self.assertIn("internal address", d["problem"])

    def test_wild_receivers(self):
        """One that never ends does not keep the others waiting, and costs no memory."""
        # Shorten the rest after a silent host. The request deadlines and the limit per host stay the same.
        w, r = self.world(pace=10), self.receiver()
        _, here = self.tool(w)
        wild = {path: self.hook(w, r.url(path)) for path in ("/never", "/drip", "/headers", "/body")}
        # Another host, as far as the server knows.
        good = self.hook(w, f"http://localhost:{r.server_port}/ok")
        for _ in range(5):
            w.commit(here)
            self.push(w, here)
        began = time.monotonic()
        r.wait(5, "/ok", seconds=9)
        self.assertLess(time.monotonic() - began, 9)
        self.settled(w, good, 5)
        # They are one host, which gets few turns, and chance says whose is next. So whoever had one stops.
        until, left = time.monotonic() + 120, dict(wild)
        while left:
            self.assertLess(time.monotonic(), until, {p: self.log(w, id) for p, id in left.items()})
            for path, id in list(left.items()):
                if any(d["tried_at"] and (d["problem"] or d["state"] == "done") for d in self.log(w, id)):
                    w.ask("bob", "PATCH", f"{HOOKS}/{id}", {"active": False})
                    del left[path]
            time.sleep(0.2)
        for path, id in wild.items():
            for d in self.log(w, id):
                if d["took_ms"]:
                    self.assertLess(d["took_ms"], 11_500, path)
                self.assertLess(len(json.dumps(d["response"])), 60_000)
        memory = int(re.search(r"VmHWM:\s+(\d+) kB", Path(f"/proc/{w.server.process.pid}/status").read_text())[1])
        self.assertLess(memory, 600_000)
        # At the end nobody waits for them either.
        began = time.monotonic()
        w.server.stop()
        self.assertLess(time.monotonic() - began, 15)

    def test_answers_with_strange_bytes(self):
        """What a receiver answers is kept and shown, whatever it is, and never ends the server."""
        w = self.world()
        _, here = self.tool(w)
        far = "http://example.com/" + "é" * 600
        answers = {
            # Cut to 500 bytes, once before and once inside a character.
            "even": f"HTTP/1.1 302 Found\r\nLocation: {far}\r\n", "odd": f"HTTP/1.1 302 Found\r\nLocation: {far[:18]}x{far[18:]}\r\n",
            "tight": "HTTP/1.1 200 OK\r\nX-Tight:é\r\nX-None:\r\n",
            # A line break inside a value: the answer is not valid.
            "broken": "HTTP/1.1 200 OK\r\nX-Broken: a\n:é\r\n", "body": "HTTP/1.1 500 No\r\n",
        }
        hooks = {name: self.hook(w, strange(self, head, b"" if name != "body" else ("x" + "é" * 9000).encode())) for name, head in answers.items()}
        w.commit(here)
        self.push(w, here)
        until = time.monotonic() + 30
        while not all(self.log(w, id) and self.log(w, id)[0]["tried_at"] and (self.log(w, id)[0]["problem"] or self.log(w, id)[0]["state"] == "done") for id in hooks.values()):
            self.assertLess(time.monotonic(), until)
            time.sleep(0.1)
        for name, id in hooks.items():
            for path in ("", "/" + self.log(w, id)[0]["uuid"]):
                w.ask("bob", "GET", f"{HOOKS}/{id}/deliveries{path}", want=200)
        for name, text in [("even", "redirect to http://example.com/é"), ("odd", "redirect to http://example.comx/é")]:
            # While it is sent again, there is no problem.
            while text not in self.log(w, hooks[name])[0]["problem"]:
                self.assertLess(time.monotonic(), until, self.log(w, hooks[name])[0])
                time.sleep(0.02)
        [tight] = w.ask("bob", "GET", f"{HOOKS}/{hooks['tight']}/deliveries", want=200)
        self.assertEqual({k: v for k, v in tight["response"]["headers"].items() if k.startswith("x-")}, {"x-tight": "é", "x-none": ""})
        self.assertIsNone(self.log(w, hooks["broken"])[0]["response"])
        self.assertIsNone(w.server.process.poll())

    def test_slow_names_keep_nobody_from_signing_in(self):
        """Names that nobody answers for take neither the place of the sign-in nor those of other people's webhooks."""
        provider = socket.create_server(("127.0.0.1", 0), backlog=50)
        self.addCleanup(provider.close)
        config = LOCAL + f'[oidc]\nissuer = "https://localhost:{provider.getsockname()[1]}"\nclient_id = "x"\nclient_secret = "y"\n'
        w, r = self.world(people=("ada", "bob", "eve"), config=config, start=False), self.receiver()
        w.config.write_text('public_url = "http://127.0.0.1"\n' + w.config.read_text())
        w.start(**w.pace, **slow_names(w.data.parent))
        self.tool(w, push=False)
        theirs = w.ask("eve", "POST", "user/repos", {"name": "slow"}, 201)["full_name"]

        def make(n):
            return self.hook(w, f"http://slow-{n}.example.com/", where=f"repos/{theirs}/hooks", who="eve")
        with concurrent.futures.ThreadPoolExecutor(12) as pool:
            list(pool.map(make, range(48)))
        # Whoever wants to sign in is sent to the provider, whose name has to be looked up first.
        began = time.monotonic()
        provider.settimeout(8)
        asker = threading.Thread(target=lambda: w.raw("GET", "/user/oauth2/oidc"), daemon=True)
        asker.start()
        came, _ = provider.accept()
        came.close()
        self.assertLess(time.monotonic() - began, 3)
        asker.join(15)
        # A webhook of somebody else still arrives.
        id = self.hook(w, f"http://localhost:{r.server_port}/ok")
        self.own(w, "POST", f"/{id}/tests", {}, 201)
        r.wait(1, "/ok", seconds=8)


class Events(Case):
    def test_repositories_forks_and_checks(self):
        w, r = self.world(people=("ada", "bob", "carol")), self.receiver()
        id = self.hook(w, r.url("/ok/bob"), "user/hooks", events=["repository", "fork", "status", "create", "push"])
        self.hook(w, r.url("/ok/all"), "admin/hooks", who="ada", events=["repository", "fork"])
        self.assertEqual(id, w.ask("bob", "GET", f"user/hooks/{id}")["id"])
        _, here = self.tool(w)
        w.ask("bob", "PATCH", ONE, {"private": False}, 200)
        sha = w.git(None, "rev-parse", "HEAD", cwd=here).stdout.strip()
        w.ask("bob", "POST", f"{ONE}/statuses/{sha}", {"state": "success", "context": "ci", "description": "fine", "target_url": "https://ci.example.org/1"}, 201)
        r.wait(4, "/ok/bob")
        status = [g.json for g in r.at("/ok/bob") if g.type == "status"]
        self.assertEqual([(s["sha"], s["state"], s["context"], s["description"], s["commit"]["id"]) for s in status], [(sha, "success", "ci", "fine", sha)])
        # A fork that everybody may see is told of, and a private one is not.
        w.ask("carol", "POST", f"{ONE}/forks", {"name": "open"}, 202)
        w.ask("carol", "PATCH", "repos/carol/open", {"description": "x"}, 200)
        got = next(g for g in r.wait(1, "/ok/all") if g) and [g.json for g in self.until(r, "/ok/bob", "fork", 1)]
        self.assertEqual([(p["repository"]["full_name"], p["forkee"]["full_name"], p["sender"]["login"]) for p in got], [("carol/open", "bob/tool", "carol")])
        w.ask("bob", "PATCH", ONE, {"name": "tool2"}, 200)
        [renamed] = [g.json for g in self.until(r, "/ok/bob", "repository", 2) if g.json["action"] == "renamed"]
        self.assertEqual((renamed["changes"]["name"]["from"], renamed["repository"]["name"]), ("tool", "tool2"))
        w.ask("bob", "DELETE", "repos/bob/tool2", want=204)
        self.assertEqual([g.json["action"] for g in self.until(r, "/ok/bob", "repository", 3)], ["created", "renamed", "deleted"])
        for g in r.at("/ok/bob"):
            self.assertEqual(g.headers["X-Gitea-Hook-Installation-Target-Type"], "user")
            self.signed(g)
        self.assertEqual({g.headers["X-Gitea-Hook-Installation-Target-Type"] for g in r.at("/ok/all")}, {"system"})
        self.assertIn("carol", {g.json["repository"]["owner"]["login"] for g in r.at("/ok/all")})

    def until(self, r, path, kind, count):
        end = time.monotonic() + 15
        while len(found := [g for g in r.at(path) if g.type == kind]) < count:
            self.assertLess(time.monotonic(), end, [(g.type, g.target) for g in r.at()])
            time.sleep(0.02)
        return found

    def test_a_private_fork_is_not_named(self):
        w, r = self.world(people=("ada", "bob", "carol")), self.receiver()
        self.tool(w)
        w.ask("bob", "PUT", f"{ONE}/collaborators/carol", {"permission": "read"}, 204)
        id = self.hook(w, r.url("/ok"), events=["fork", "push"])
        w.ask("carol", "POST", f"{ONE}/forks", {"name": "hidden-name"}, 202)
        w.commit(w.work / "work")
        self.push(w, w.work / "work")
        self.settled(w, id)
        self.assertEqual([g.type for g in r.at()], ["push"])
        self.assertNotIn("hidden-name", "".join(g.text.decode() for g in r.at()))
        self.assertEqual(r.at()[0].json["repository"]["forks_count"], 0)

    def test_organisations(self):
        w, r = self.world(people=("ada", "bob", "carol")), self.receiver()
        w.ask("bob", "POST", "orgs", {"username": "acme"}, 201)
        id = self.hook(w, r.url("/ok"), "orgs/acme/hooks", events=["repository"])
        w.ask("bob", "POST", "orgs/acme/repos", {"name": "one"}, 201)
        w.create("other")
        [got] = r.wait(1)
        self.assertEqual((got.json["repository"]["full_name"], got.json["organization"]["login"], got.json["action"]), ("acme/one", "acme", "created"))
        self.assertEqual(got.headers["X-Gitea-Hook-Installation-Target-Type"], "organization")
        end = time.monotonic() + 10
        while not (log := w.ask("bob", "GET", f"orgs/acme/hooks/{id}/deliveries", want=200)) or not log[0]["is_succeeded"]:
            self.assertLess(time.monotonic(), end)
        self.assertEqual(differences(log, ["HookDelivery"]), [])
        self.assertEqual(w.ask("bob", "GET", f"orgs/acme/hooks/{id}/deliveries/{got.uuid}", want=200), log[0])
        for method, path in (("GET", ""), ("POST", ""), ("GET", f"/{id}"), ("PATCH", f"/{id}"), ("DELETE", f"/{id}"), ("GET", f"/{id}/deliveries")):
            w.ask("carol", method, f"orgs/acme/hooks{path}", None if method in ("GET", "DELETE") else {}, 403)
            w.ask("bob", method, f"admin/hooks{path}" if "deliveries" not in path else "admin/hooks", None if method in ("GET", "DELETE") else {}, 403)
        # Nor does another place have it.
        self.assertEqual((w.ask("bob", "GET", f"user/hooks/{id}", want=404)["code"], w.ask("ada", "GET", f"admin/hooks/{id}", want=404)["code"]), ("not-found", "not-found"))
        w.ask("bob", "DELETE", f"orgs/acme/hooks/{id}", want=204)
        self.assertEqual(w.ask("bob", "GET", "orgs/acme/hooks"), [])

    def test_every_step(self):
        """What people really do, over the API and with git, and all that comes of it. compare.py plays the same on a Forgejo."""
        w, r = self.world(people=("ada", "bob", "carol", "dave")), self.receiver()
        where = w.top / "clone"
        where.mkdir()
        play = Play(Ours(w), r, where)
        steps = play.all()
        came = {name: [(g.type, g.json.get("action", "")) for g in got] for name, got in steps.items()}
        want = {
            "repository created": [("repository", "created")], "first push": [("create", ""), ("push", "")], "tag": [("create", ""), ("push", "")],
            "release drafted": [], "release draft edited": [], "release published": [("create", ""), ("push", ""), ("release", "published")],
            "release edited": [("release", "updated")], "release withdrawn": [], "release published again": [("release", "published")],
            "release deleted": [("release", "deleted")], "tag of a release deleted": [("push", ""), ("delete", "")],
            "tag deleted": [("push", ""), ("delete", "")], "branches made": [("create", ""), ("push", "")] * 2, "issue deleted": [("issues", "deleted")],
            "issue opened with everything": [("issues", "opened"), ("issue_label", "label_updated"), ("issue_assign", "assigned"), ("issue_milestone", "milestoned")],
            "merge base edited": [("pull_request", "edited")], "merge base edited back": [("pull_request", "edited")],
            "review asked": [("pull_request_review_request", "review_requested")], "review not asked": [("pull_request_review_request", "review_request_removed")],
            "merge pushed to": [("push", ""), ("pull_request_sync", "synchronized")], "comment at a line": [("pull_request_review_comment", "reviewed")],
            "review with words and a line": [("pull_request_review_comment", "reviewed")], "line comment edited": [("pull_request_comment", "edited")],
            "changes wanted": [("pull_request_review_rejected", "reviewed")], "review dismissed": [("pull_request_review_comment", "dismissed")],
            "review restored": [("pull_request_review_rejected", "undismissed")], "approved": [("pull_request_review_approved", "reviewed")],
            "conversation resolved": [("pull_request_comment", "resolved")], "conversation taken up again": [("pull_request_comment", "unresolved")],
            "status": [("status", "")], "merged": [("push", ""), ("pull_request", "closed")], "branch deleted": [("delete", "")], "asked to merge by itself": [],
            "merged by itself": [("status", ""), ("push", ""), ("pull_request", "closed")], "forked": [("fork", "")],
            "merge opened from a fork": [("pull_request", "opened")], "merge edited from a private fork": [("pull_request", "edited")],
            "file written on the server": [("push", "")], "transferred": [("repository", "transferred")], "renamed": [("repository", "renamed")],
            "page made": [("wiki", "created")], "page edited": [("wiki", "edited")], "page renamed": [("wiki", "edited")], "page deleted": [("wiki", "deleted")],
            "repository deleted": [("repository", "deleted")], "repository restored": [("repository", "restored")],
        }
        for start, event, part, comment in (("issue", "issues", "issue", "issue_comment"), ("merge", "pull_request", "pull_request", "pull_request_comment")):
            for name, kind, action in (
                ("opened", event, "opened"), ("title edited", event, "edited"), ("body edited", event, "edited"), ("closed", event, "closed"), ("reopened", event, "reopened"),
                ("milestone set", f"{part}_milestone", "milestoned"), ("milestone removed", f"{part}_milestone", "demilestoned"), ("assigned", f"{part}_assign", "assigned"),
                ("unassigned", f"{part}_assign", "unassigned"), ("labelled", f"{part}_label", "label_updated"), ("label removed", f"{part}_label", "label_updated"),
                ("labels cleared", f"{part}_label", "label_cleared"), ("commented", comment, "created"), ("comment edited", comment, "edited"), ("comment deleted", comment, "deleted"),
            ):
                want[f"{start} {name}"] = [(kind, action)]
        # Of several at once, the order is not promised.
        self.assertEqual({k: sorted(v) for k, v in came.items()}, {k: sorted(v) for k, v in want.items()})
        one = lambda step, kind=None: next(g for g in steps[step] if kind in (None, g.type))  # noqa: E731
        self.check_words(play, one)
        self.check_merges(play, one)
        self.check_repositories(play, one)

        for got in r.at():
            p = got.json
            self.assertEqual(differences(p["repository"], "Repository"), [])
            for name, shape in (("issue", "Issue"), ("comment", "Comment"), ("review_comment", "PullReviewComment"), ("dismissed_review", "PullReview"), ("release", "Release")):
                if p.get(name) and got.type != "wiki":  # Its comment is a text.
                    self.assertEqual(differences(p[name], shape), [], (got.type, name))

    def check_words(self, play, one):
        """Edits say what was there before, and what was deleted comes without its words."""
        for start, event in (("issue", "issues"), ("merge", "pull_request")):
            self.assertEqual(one(f"{start} title edited").json["changes"], {"title": {"from": "A title" if start == "issue" else "A merge"}})
            self.assertEqual(one(f"{start} body edited").json["changes"], {"body": {"from": "Words"}})
            key = "issue" if start == "issue" else "pull_request"
            self.assertEqual([x["login"] for x in one(f"{start} assigned").json[key]["assignees"]], ["dave"])
            self.assertEqual(sorted(x["name"] for x in one(f"{start} labelled").json[key]["labels"]), ["bug", "later"])
            self.assertEqual([x["name"] for x in one(f"{start} label removed").json[key]["labels"]], ["later"])
            self.assertEqual(one(f"{start} milestone set").json[key]["milestone"]["title"], "1.0")
            self.assertEqual((one(f"{start} closed").json[key]["state"], one(f"{start} reopened").json[key]["state"]), ("closed", "open"))
            p = one(f"{start} commented").json
            self.assertEqual((p["comment"]["body"], p["sender"]["login"], p["is_pull"], p["issue"]["number"]), ("A comment", "carol", start == "merge", p["number"]))
            self.assertEqual(one(f"{start} comment edited").json["changes"], {"body": {"from": "A comment"}})
            self.assertEqual(one(f"{start} comment deleted").json["comment"]["body"], "")
            self.assertNotIn(b"A better comment", one(f"{start} comment deleted").text)
        self.assertEqual(one("issue deleted").json["issue"]["title"], "All of it")

    def check_merges(self, play, one):
        opened = one("merge opened").json
        pull = opened["pull_request"]
        self.assertEqual((pull["base"]["ref"], pull["head"]["ref"], pull["head"]["sha"], pull["mergeable"], pull["changed_files"]), ("main", "topic", play.old, True, 1))
        self.assertEqual((opened["commit_id"], opened["requested_reviewer"], opened["review"]), ("", None, None))
        self.assertTrue(pull["url"].endswith("/api/v1/repos/bob/tool/pulls/3"), pull["url"])
        self.assertEqual((one("merge base edited").json["changes"], one("merge base edited back").json["changes"]), ({"ref": {"from": "main"}}, {"ref": {"from": "other"}}))
        self.assertEqual(one("review asked").json["requested_reviewer"]["login"], "dave")
        p = one("merge pushed to", "pull_request_sync").json
        self.assertEqual((p["before"], p["after"], p["pull_request"]["head"]["sha"]), (play.old, play.head, play.head))
        p = one("line comment edited").json
        self.assertEqual((p["changes"], p["comment"]["body"], p["review_comment"]["path"], p["review_comment"]["position"]), ({"body": {"from": "At a line"}}, "Better at a line", "a.txt", 3))
        self.assertEqual(one("changes wanted").json["review"], {"type": "pull_request_review_rejected", "content": "Not yet"})
        # A verdict that does not count any more must not look like one, whatever a receiver looks at.
        gone = one("review dismissed")
        self.assertEqual((gone.event, gone.json["review"]["type"], gone.json["sender"]["login"]), ("pull_request_comment", "pull_request_review_comment", "bob"))
        self.assertEqual((gone.json["dismissed_review"]["state"], gone.json["dismissed_review"]["dismissed"], gone.json["requested_reviewer"]["login"]), ("REQUEST_CHANGES", True, "dave"))
        self.assertFalse(one("review restored").json["dismissed_review"]["dismissed"])
        self.assertEqual((one("approved").event, one("approved").json["review"]["content"]), ("pull_request_approved", "Good"))
        self.assertEqual((one("conversation resolved").json["review_comment"]["resolver"]["login"], one("conversation taken up again").json["review_comment"]["resolver"]), ("bob", None))
        for step, who in (("merged", "bob"), ("merged by itself", "bob")):
            p, push = one(step, "pull_request").json["pull_request"], one(step, "push").json
            self.assertEqual((p["merged"], p["state"], p["merged_by"]["login"], p["merge_commit_sha"]), (True, "closed", who, push["after"]))
        p = one("merge opened from a fork").json["pull_request"]
        self.assertEqual((p["head"]["repo"]["full_name"], p["base"]["repo"]["full_name"]), ("carol/fork", "bob/tool"))
        hidden = one("merge edited from a private fork")
        self.assertEqual((hidden.json["pull_request"]["head"]["repo"], hidden.json["pull_request"]["head"]["repo_id"]), (None, 0))
        self.assertNotIn(b"carol/fork", hidden.text)

    def check_repositories(self, play, one):
        self.assertEqual((one("tag", "create").json["ref"], one("tag deleted", "delete").json["ref"]), ("refs/tags/v1", "refs/tags/v1"))
        self.assertEqual(one("tag deleted", "push").json["after"], "0" * 40)
        self.assertEqual((one("status").json["sha"], one("status").json["state"]), (play.head, "success"))
        self.assertEqual((one("forked").json["forkee"]["full_name"], one("forked").json["repository"]["full_name"]), ("bob/tool", "carol/fork"))
        # Whom it belongs to now hears of a transfer, and not whom it belonged to.
        moved = one("transferred")
        self.assertEqual((moved.target, moved.json["repository"]["full_name"]), ("/ok/acme", "acme/tool"))
        self.assertEqual(moved.json["changes"], {"owner": {"from": "bob"}, "full_name": {"from": "bob/tool"}})
        self.assertEqual(one("renamed").json["changes"], {"name": {"from": "tool"}})
        self.assertEqual(one("repository restored").json["repository"]["full_name"], "acme/machine")

    def test_unknown_events(self):
        """An event that nobody has a word for, or that is damaged, stops nothing."""
        w, r = self.world(), self.receiver()
        number, here = self.tool(w)
        self.hook(w, r.url("/ok"), events=["issues", "push"])
        w.server.stop()
        db = sqlite3.connect(w.data / "blood-source.db", isolation_level=None)
        for kind, detail in (("issue.unheard-of", {"issue": 1}), ("issue.opened", {}), ("issue.opened", {"issue": 999}), ("merge.reviewed", {"issue": "x"}), ("repository.transferred", {})):
            db.execute("INSERT INTO events (kind, repository_id, happened_at, detail) VALUES (?, ?, 1, ?)", (kind, number, json.dumps(detail)))
        db.close()
        w.start(**w.pace)
        w.commit(here)
        self.push(w, here)
        r.wait(1)
        self.assertEqual([g.type for g in r.at()], ["push"])


class Rules(Case):
    def test_wishes(self):
        w, r = self.world(), self.receiver()
        self.tool(w)
        good = {"type": "gitea", "config": {"url": r.url(), "content_type": "json"}}
        self.assertEqual(w.ask("bob", "POST", HOOKS, good, 201)["active"], False)
        for change, code in (
            ({"type": "irc"}, "webhook-kind-unknown"), ({"type": "wechat"}, "webhook-kind-unknown"), ({"events": ["push", "package"]}, "webhook-event-unknown"),
            ({"branch_filter": "a["}, "bad-webhook-filter"), ({"authorization_header": "a\r\nX: y"}, "bad-webhook-header"), ({"name": "x" * 300}, "bad-webhook-name"), ({"name": "a\u202eb"}, "bad-webhook-name"),
            ({"config": {"url": r.url(), "content_type": "xml"}}, "bad-webhook-content-type"), ({"config": {"url": r.url(), "content_type": "json", "http_method": "PUT"}}, "bad-webhook-method"),
            ({"config": {"url": r.url(), "content_type": "json", "secret": "x" * 1001}}, "bad-webhook-secret"), ({"config": None}, "bad-field"), ({"type": None}, "bad-field"),
        ):
            said = self.refused(w, "bob", "POST", HOOKS, {**good, **change}, 422, code)
            for word in ("irc", "wechat", "release"):
                if word in json.dumps(change):
                    self.assertIn(word, said)
        self.assertEqual(len(w.ask("bob", "GET", HOOKS)), 1)

        id = self.hook(w, r.url(), authorization_header=TOKEN, name="one", events=["push", "issues", "push"])
        shown = self.own(w, "GET", f"/{id}")
        self.assertEqual((shown["has_secret"], shown["has_authorization"], shown["events"], shown["kind"], shown["last_state"]), (True, True, ["push", "issues"], "forgejo", None))
        # A name from before that turns the direction can be read, and the rest changed, until somebody gives another one.
        rewrite(w, "UPDATE webhooks SET name = ? WHERE id = ?", "a\u202eb", id)
        self.assertEqual(self.own(w, "PATCH", f"/{id}", {"is_active": True})["name"], "a\u202eb")
        self.own(w, "PATCH", f"/{id}", {"name": "b\u202ea"}, 422)
        self.assertEqual(self.own(w, "PATCH", f"/{id}", {"name": "one"})["name"], "one")
        # What is not mentioned stays. The authorization was meant for this address only.
        w.ask("bob", "PATCH", f"{HOOKS}/{id}", {"events": []}, 200)
        self.assertEqual({k: v for k, v in self.own(w, "GET", f"/{id}").items() if k != "updated_at"}, {k: v for k, v in shown.items() if k != "updated_at"})
        # The compatible API says one by one what that stands for.
        self.assertEqual(w.ask("bob", "GET", f"{HOOKS}/{id}")["events"], ["push", "issues", "issue_assign", "issue_label", "issue_milestone", "issue_comment"])
        self.assertEqual(w.ask("bob", "PATCH", f"{HOOKS}/{id}", {"events": ["issues_only", "pull_request_review"]}, 200)["events"],
                         ["issues", "pull_request_review_approved", "pull_request_review_rejected", "pull_request_review_comment", "pull_request_review"])
        moved = self.own(w, "PATCH", f"/{id}", {"url": r.url("/other")})
        self.assertEqual((moved["has_secret"], moved["has_authorization"], moved["url"]), (True, False, r.url("/other")))
        self.assertEqual(self.own(w, "PATCH", f"/{id}", {"secret": ""})["has_secret"], False)
        made = self.own(w, "POST", "", {"url": r.url("/mine")}, want=201)
        self.assertEqual((made["is_active"], made["events"], made["kind"], made["branch_filter"], made["method"], made["content_type"]), (True, ["push"], "gitea", "*", "POST", "json"))
        for _ in range(50 - len(w.ask("bob", "GET", f"{HOOKS}?limit=50"))):
            w.ask("bob", "POST", HOOKS, good, 201)
        self.refused(w, "bob", "POST", HOOKS, good, 409, "too-many")

    def test_tells_nobody(self):
        """Every address about a private repository answers what it answers for one that does not exist."""
        w, r = self.world(people=("ada", "bob", "carol", "dave", "eve")), self.receiver()
        self.tool(w)
        w.ask("bob", "PUT", f"{ONE}/collaborators/carol", {"permission": "write"}, 204)
        w.ask("bob", "PUT", f"{ONE}/collaborators/dave", {"permission": "admin"}, 204)
        id = self.hook(w, r.url())
        uuid = self.own(w, "POST", f"/{id}/tests", want=201)["uuid"]
        one = [("GET", ""), ("POST", ""), ("GET", f"/{id}"), ("PATCH", f"/{id}"), ("DELETE", f"/{id}"), ("POST", f"/{id}/tests"), ("GET", f"/{id}/deliveries"),
               ("GET", f"/{id}/deliveries/{uuid}")]
        for base, paths in (("/api/v1", one), ("/api/blood-source/v1", [*one, ("POST", f"/{id}/deliveries/{uuid}/repeat")])):
            for method, path in paths:
                body = None if method in ("GET", "DELETE") else "{}"
                for who in ("eve", None):
                    headers = {"Authorization": "token " + w.tokens[who]} if who else {}
                    there, never = (w.raw(method, f"{base}/repos/bob/{name}/hooks{path}", body, **headers) for name in ("tool", "never"))
                    self.assertEqual((there[0], there[1]), (404, never[1]), (who, method, path))
                    self.assertEqual(sorted(k for k in there[2] if k != "X-Request-Id"), sorted(k for k in never[2] if k != "X-Request-Id"))
                # Who writes may not administer.
                status, text, _ = w.raw(method, f"{base}/repos/bob/tool/hooks{path}", body, Authorization="token " + w.tokens["carol"])
                self.assertEqual((status, json.loads(text)["code"]), (403, "no-permission"), (method, path))
        self.assertEqual(len(self.own(w, "GET", who="dave")), 1)
        # A webhook of one repository is none of another.
        w.create("other")
        for path in (f"/{id}", f"/{id}/deliveries", f"/{id}/deliveries/{uuid}"):
            w.ask("bob", "GET", f"repos/bob/other/hooks{path}", want=404)


    def test_everywhere(self):
        """Organisations, people and the server have the same operations at our own addresses, and nobody else learns of them."""
        w, r = self.world(people=("ada", "bob", "carol")), self.receiver()
        w.ask("bob", "POST", "orgs", {"username": "acme", "visibility": "private"}, 201)
        places = {"organisations/acme": "bob", "user": "bob", "admin": "ada"}

        def own(who, method, path, body=None, want=200):
            headers = {"Authorization": "token " + w.tokens[who]} if who else {}
            status, text, _ = w.raw(method, f"/api/blood-source/v1/{path}", None if body is None else json.dumps(body), **headers)
            self.assertEqual(status, want, (who, method, path, text))
            return json.loads(text) if text else None

        hooks = {}
        for place, who in places.items():
            made = own(who, "POST", f"{place}/hooks", {"url": r.url(f"/ok/{place}"), "secret": SECRET, "events": ["repository"]}, 201)
            hooks[place] = made["id"]
            self.assertEqual((made["has_secret"], made["events"], made["last_state"]), (True, ["repository"], None))
            self.assertEqual(own(who, "GET", f"{place}/hooks"), [made])
            self.assertEqual(own(who, "POST", f"{place}/hooks/{made['id']}/tests", want=422)["code"], "webhook-nothing-to-test")
        here = w.make()
        w.ask("bob", "POST", "orgs/acme/repos", {"name": "one", "private": True}, 201)
        w.create("mine")
        for path in ("bob/mine", "acme/one"):  # this one last
            w.git("bob", "push", "-q", w.url(path, "bob", "http"), "main", cwd=here)
        for place, name in (("organisations/acme", "acme/one"), ("user", "bob/mine"), ("admin", "acme/one")):
            who, one = places[place], f"{place}/hooks/{hooks[place]}"
            sent = own(who, "POST", f"{one}/tests", want=201)
            self.assertEqual((sent["event"], json.loads(sent["request"]["body"])["repository"]["full_name"]), ("push", name))
            self.assertEqual(own(who, "POST", f"{one}/tests?ref=main", want=422)["code"], "no-such-branch")
            again = own(who, "POST", f"{one}/deliveries/{sent['uuid']}/repeat", want=201)
            self.assertEqual((again["repeats"], again["request"]["body"]), (sent["uuid"], sent["request"]["body"]))
            for g in r.wait(3, f"/ok/{place}"):  # that the repository was created, and these two
                self.signed(g)
            self.assertIn(again["uuid"], [d["uuid"] for d in own(who, "GET", f"{one}/deliveries")])
            self.assertEqual(own(who, "GET", f"{one}/deliveries/{sent['uuid']}")["event"], "push")
            self.assertEqual(own(who, "PATCH", one, {"name": "CI"})["name"], "CI")
            # No place has the webhooks of another.
            for other, whose in places.items():
                if other != place:
                    own(whose, "GET", f"{other}/hooks/{hooks[place]}", want=404)
                    own(whose, "GET", f"{other}/hooks/{hooks[place]}/deliveries/{sent['uuid']}", want=404)

        uuid = sent["uuid"]
        paths = [("GET", ""), ("POST", ""), *((m, "/{id}" + p) for m, p in (
            ("GET", ""), ("PATCH", ""), ("DELETE", ""), ("POST", "/tests"), ("GET", "/deliveries"), ("GET", f"/deliveries/{uuid}"), ("POST", f"/deliveries/{uuid}/repeat")))]
        for method, path in paths:
            body = None if method in ("GET", "DELETE") else {}
            fill = lambda place: path.replace("{id}", str(hooks[place]))  # noqa: E731,B023
            for who in ("carol", None):
                answers = []
                for name in ("acme", "never"):
                    headers = {"Authorization": "token " + w.tokens[who]} if who else {}
                    status, text, _ = w.raw(method, f"/api/blood-source/v1/organisations/{name}/hooks{fill('organisations/acme')}", None if body is None else "{}", **headers)
                    answers.append((status, text))
                self.assertEqual((answers[0], answers[0][0]), (answers[1], 404), (who, method, path))
            own("bob", method, f"admin/hooks{fill('admin')}", body, 403)
            own(None, method, f"admin/hooks{fill('admin')}", body, 401)
            own(None, method, f"user/hooks{fill('user')}", body, 401)
            if path:
                own("carol", method, f"user/hooks{fill('user')}", body, 404)
        self.assertEqual(own("carol", "GET", "user/hooks"), [])
        # A member who does not own the organisation knows that it is there, and may not look.
        own("bob", "PUT", "organisations/acme/members/carol", {"role": "writer"})
        own("carol", "GET", "organisations/acme/hooks", want=403)
        for place, who in places.items():
            own(who, "DELETE", f"{place}/hooks/{hooks[place]}", want=204)
            self.assertEqual(own(who, "GET", f"{place}/hooks"), [])


class Safety(Case):
    def test_kills(self):
        """The server is killed at random. Every push whose client heard yes arrives, and what arrives twice has the same id."""
        chance = random.Random(SEED)
        w, r = self.world(pace=3000), self.receiver()
        number, here = self.tool(w)
        always, sometimes = self.hook(w, r.url("/slow")), self.hook(w, r.url("/later/20"))
        yes, kills, end = [], 0, time.monotonic() + SECONDS
        while time.monotonic() < end or kills <= 5 or len(yes) <= 5:
            self.assertLess(time.monotonic(), end + 60, (kills, len(yes)))
            killer = threading.Timer(chance.random() * 1.5, w.server.kill)
            killer.start()
            while killer.is_alive():
                new = w.commit(here, f"{len(yes)} {chance.random()}")
                if self.push(w, here, ok=None).returncode == 0:
                    yes.append(new)
            killer.join()
            kills += 1
            w.server.process.wait()
            recover = w.interrupted_twice("hooks")
            w.start(**w.pace)
            # Four kills during preparation of the same event deliberately skip it.
            # Let that event reach the delivery queue before the next random kill.
            for (event,) in recover:
                until = time.monotonic() + 40
                while not w.query("SELECT 1 FROM event_consumers WHERE name = 'hooks' AND position >= ?", event):
                    if time.monotonic() >= until:
                        self.fail(f"hooks have not processed event {event}, {w.server.state()}")
                    time.sleep(0.05)
        # Only the kills need a pause between receiving and answering. Otherwise the faster
        # pushes are, the longer the two slots for this host take to clear the backlog.
        r.open.set()
        w.commit(here, "the last")
        self.push(w, here)
        self.drained(w)
        arrived = {}
        for g in r.at("/slow"):
            arrived.setdefault(g.json["after"], set()).add(g.uuid)
            self.signed(g)
        self.assertEqual([c for c in yes if c not in arrived], [])
        # One id for each event, however often it came.
        self.assertEqual([c for c, ids in arrived.items() if len(ids) != 1], [])
        pushes = w.query("SELECT count(*) FROM events WHERE kind = 'push' AND id > (SELECT since_event FROM webhooks WHERE id = ?)", always)
        for id, path in ((always, "/slow"), (sometimes, "/later")):
            rows = w.query("SELECT uuid, event_id, state FROM webhook_deliveries WHERE webhook_id = ? ORDER BY id DESC", id)
            self.assertEqual((len(rows), len({e for _, e, _ in rows})), (pushes[0][0], pushes[0][0]))
            came = {g.uuid for g in r.at(path)}
            self.assertEqual([u for u, _, state in rows if state == "done" and u not in came], [])
        self.assertEqual(w.query("PRAGMA foreign_key_check"), [])
        w.check(number)
        self.assertTrue(kills > 5 and len(yes) > 5, (kills, len(yes)))
        print(f"        {kills} kills, {len(yes)} pushes, {len(r.at('/slow'))} arrivals, {len(r.at('/slow')) - len(arrived)} of them twice", flush=True)

    def test_full_disk(self):
        """Nothing is lost while the disk is full, and all of it is sent when there is room again."""
        if subprocess.run(["unshare", "-rm", "true"], capture_output=True).returncode != 0:
            self.skipTest("unshare is not allowed here")
        w, r = self.world(start=False), self.receiver()
        moved = w.top / "moved"
        w.data.rename(moved)
        w.data.mkdir()
        w.start("unshare", "-rm", "--propagation=private", "sh", "-c", f'mount -t tmpfs -o size=60m none {w.data} && cp -a {moved}/. {w.data}/ && exec "$@"', "sh", **w.pace)
        inside = Path(f"/proc/{w.server.process.pid}/root{w.data}")
        _, here = self.tool(w)
        id = self.hook(w, r.url("/later/3"))
        w.data = inside
        yes = [w.commit(here)]
        self.push(w, here)
        r.wait(1)
        with (inside / "ballast").open("wb", buffering=0) as f:
            try:
                while True:
                    f.write(bytes(4096))
            except OSError:
                pass
        for _ in range(5):
            new = w.commit(here, size=20_000)
            if self.push(w, here, ok=None).returncode == 0:
                yes.append(new)
            time.sleep(0.2)
        os.remove(inside / "ballast")
        new = w.commit(here)
        end = time.monotonic() + 30
        while self.push(w, here, ok=None).returncode != 0:
            self.assertLess(time.monotonic(), end, w.server.problems()[-5:])
            time.sleep(0.3)
        yes.append(new)
        end = time.monotonic() + 90
        while not set(yes) <= {g.json["after"] for g in r.at()[3:]}:
            self.assertLess(time.monotonic(), end, (len(yes), len(r.at()), w.server.problems()[-5:]))
            time.sleep(0.1)
        log = self.settled(w, id, len(yes), seconds=70)
        self.assertEqual({d["state"] for d in log}, {"done"})

    def test_backup_and_restore(self):
        w, r = self.world(), self.receiver()
        _, here = self.tool(w)
        id = self.hook(w, r.url("/ok"), authorization_header=TOKEN)

        def command(*words, code=0):
            done = subprocess.run([str(accounts.BINARY), *map(str, words)], env={"PATH": os.environ["PATH"]}, capture_output=True, encoding="utf-8", timeout=60)
            self.assertEqual(done.returncode, code, done.stdout + done.stderr)
            return done.stdout

        (w.top / "backups").mkdir()
        made = json.loads(command("backup", w.top / "backups", "--data", w.data, "--json"))
        command("backup", "verify", made["path"])
        w.server.stop()
        shutil.rmtree(w.data)
        command("restore", made["path"], "--data", w.data)
        w.start(**w.pace)
        w.commit(here)
        self.push(w, here)
        [got] = r.wait(1)
        self.signed(got)
        self.assertEqual(got.headers["Authorization"], TOKEN)

        # Without the key nothing is sent, the log says why, and there is no new key that hides it.
        w.server.stop()
        (w.data / "secret-key").unlink()
        w.start(**w.pace)
        self.assertTrue([p for p in w.server.problems() if p["msg"] == "webhooks with a secret are not sent"])
        w.commit(here)
        self.push(w, here)
        d = self.settled(w, id, 2)[0]
        self.assertEqual((d["state"], len(r.at()), (w.data / "secret-key").exists()), ("failed", 1, False))
        self.assertIn("key", d["problem"])
        self.refused(w, "bob", "PATCH", f"{HOOKS}/{id}", {"config": {"secret": "new"}}, 409, "secret-key-unusable")
        # One without a secret needs none.
        self.hook(w, r.url("/ok/plain"), secret="")
        w.commit(here)
        self.push(w, here)
        r.wait(1, "/ok/plain")

    def test_the_program_does_not_hurry(self):
        """The way to wait less is not in blood-source."""
        accounts_binary, r = accounts.BINARY, self.receiver()
        w = self.world(start=False)
        w.command = lambda: [str(REAL), *World.command(w)[1:]]
        w.start(**w.pace)
        _, here = self.tool(w)
        id = self.hook(w, r.url("/status/500"))
        w.commit(here)
        self.push(w, here)
        r.wait(1)
        until = time.monotonic() + 10
        while not (due := w.query("SELECT due_at FROM tasks WHERE kind = 'webhook.deliver' AND state = 'waiting'")):
            self.assertLess(time.monotonic(), until, self.log(w, id))
            time.sleep(0.02)
        [d] = self.log(w, id)
        self.assertEqual((len(r.at()), d["state"], accounts_binary), (1, "waiting", accounts.BINARY))
        [(tried,)] = w.query("SELECT tried_at FROM webhook_deliveries")
        self.assertTrue(tried + 60_000 <= due[0][0] <= int(time.time() * 1000) + 60_000, due)


NASTY = '@everyone <!channel> <@U1> [a](http://evil) **b** & <b>"c"</b>'
JOINED = "\u2060"
# What each service answers, by its documentation, when all is well.
WELL = {
    "slack": (200, "ok"), "discord": (200, '{"id":"1","content":"x"}'), "telegram": (200, '{"ok":true,"result":{}}'), "msteams": (202, ""), "matrix": (200, '{"event_id":"$1"}'),
    "dingtalk": (200, '{"errcode":0,"errmsg":"ok"}'), "feishu": (200, '{"code":0,"msg":"success","data":{}}'), "wechatwork": (200, '{"errcode":0,"errmsg":"ok"}'),
    "packagist": (202, '{"status":"success"}'), "sourcehut_builds": (200, '{"data":{"submit":{"id":7}}}'),
}
NEEDS = {
    "telegram": {"token": "12:the-Token_1", "chat_id": "-100", "thread_id": "7"}, "matrix": {"token": "matrix-token", "room_id": "!r:example.org"},
    "discord": {"thread_id": "77"}, "dingtalk": {"secret": "SEC-of-dingtalk"}, "feishu": {"secret": "SEC-of-feishu"},
    "packagist": {"token": "packagist-token", "username": "ada"}, "sourcehut_builds": {"token": "sourcehut-token"},
}


class Services(Case):
    """Chats, Packagist and SourceHut. The receivers here answer what the public documentation says: no real service was asked."""

    def service(self, w, r, kind, events=("push", "issues"), **config):
        r.says.setdefault(f"/{kind}", WELL[kind])
        config = {"url": r.url(f"/{kind}"), "content_type": "json", **NEEDS.get(kind, {}), **config}
        made = w.ask("bob", "POST", HOOKS, {"type": kind, "config": config, "events": list(events), "active": True}, 201)
        self.assertEqual((differences(made, "Hook"), made["type"], made["authorization_header"]), ([], kind, ""))
        return made["id"]

    def test_every_service(self):
        w, r = self.world(), self.receiver()
        _, here = self.tool(w)
        (here / ".build.yml").write_text("image: alpine/edge\ntasks:\n  - all: make\n")
        w.git("bob", "add", "-A", cwd=here)
        ids = {kind: self.service(w, r, kind, ("push",) if kind in ("packagist", "sourcehut_builds") else ("push", "issues")) for kind in WELL}
        commit = w.commit(here, NASTY)
        self.push(w, here)
        w.ask("bob", "POST", f"{ONE}/issues", {"title": NASTY, "body": "@here"}, 201)
        got = {kind: r.wait(1 if kind in ("packagist", "sourcehut_builds") else 2, f"/{kind}") for kind in WELL}
        self.drained(w)
        for kind, id in ids.items():
            log = self.settled(w, id)
            self.assertEqual({(d["state"], d["problem"]) for d in log}, {("done", "")}, log)
            self.assertEqual(len(log), len(got[kind]))
            for g in got[kind]:
                self.assertEqual((g.uuid, g.headers["X-Hub-Signature"], g.headers["Content-Type"]), (None, None, "application/json"))
            # What the log shows is what went out, but for a signature.
            if kind != "feishu":
                self.assertEqual(sorted(json.dumps(json.loads(d["request"]["body"])) for d in log), sorted(json.dumps(json.loads(g.body)) for g in got[kind]))
        said = {kind: "\n".join(json.dumps(json.loads(g.body), ensure_ascii=False) for g in got[kind]) for kind in WELL}
        for kind in set(WELL) - {"packagist", "sourcehut_builds"}:
            self.assertIn("bob/tool", said[kind].replace("\\", ""), kind)
            self.assertNotIn("@everyone", said[kind], kind)
            self.assertNotIn("@here", said[kind], kind)
            self.assertIn("@" + JOINED + "everyone", said[kind], kind)
        self.assertNotIn("<!", said["slack"])
        self.assertNotIn("<@", said["slack"])
        self.assertNotIn("<@U1", said["wechatwork"])
        self.assertIn("\\[a\\]\\(", json.loads(got["discord"][0].body)["content"])
        for g in got["discord"]:
            self.assertEqual((g.target, json.loads(g.body)["allowed_mentions"]), ("/discord?wait=true&thread_id=77", {"parse": []}))
        for g in got["telegram"]:
            body = json.loads(g.body)
            self.assertEqual((g.target, body["chat_id"], body["message_thread_id"], body["parse_mode"]), ("/telegram/bot12:the-Token_1/sendMessage", -100, 7, "HTML"))
            self.assertNotIn("<b>", body["text"])
        for g in got["matrix"]:
            self.assertEqual((g.method, g.headers["Authorization"], json.loads(g.body)["m.mentions"]), ("PUT", "Bearer matrix-token", {}))
            self.assertRegex(g.target, r"\A/matrix/_matrix/client/v3/rooms/%21r%3Aexample\.org/send/m\.room\.message/[0-9a-f-]{36}\Z")
            self.assertNotIn("<b>", json.loads(g.body)["formatted_body"])
        for g in got["dingtalk"]:
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(g.target).query)
            want = hmac.digest(b"SEC-of-dingtalk", f"{q['timestamp'][0]}\nSEC-of-dingtalk".encode(), "sha256")
            self.assertEqual(q["sign"], [base64.b64encode(want).decode()])
            self.assertLess(abs(int(q["timestamp"][0]) / 1000 - time.time()), 600)
        for g in got["feishu"]:
            body = json.loads(g.body)
            self.assertEqual(body["sign"], base64.b64encode(hmac.digest(f"{body['timestamp']}\nSEC-of-feishu".encode(), b"", "sha256")).decode())
        [g] = got["packagist"]
        self.assertEqual((g.target, g.headers["Authorization"]), ("/packagist/api/update-package", "Bearer ada:packagist-token"))
        self.assertTrue(json.loads(g.body)["repository"].endswith("/bob/tool.git"))
        [g] = got["sourcehut_builds"]
        sent = json.loads(g.body)["variables"]
        manifest = json.loads(sent["manifest"])
        self.assertEqual((g.target, g.headers["Authorization"], sent["visibility"], sent["secrets"]), ("/sourcehut_builds/query", "Bearer sourcehut-token", "PRIVATE", False))
        # It is private and the manifest does not name it, so only a key for SSH can open it.
        about = w.ask("bob", "GET", ONE)
        self.assertEqual((about["private"], manifest["sources"]), (True, [f"{about['ssh_url']}#{commit}"]))
        self.assertEqual((manifest["image"], manifest["tasks"], manifest["environment"]), ("alpine/edge", [{"all": "make"}], {"GIT_REF": "refs/heads/main"}))

        # What is secret is in no answer, no log and not in the clear in the database.
        secrets = [v for more in NEEDS.values() for k, v in more.items() if k in ("token", "secret")]
        shown = json.dumps([self.own(w, "GET")] + [self.log(w, id) for id in ids.values()] + [w.ask("bob", "GET", HOOKS)] + [w.ask("bob", "GET", f"{HOOKS}/{id}/deliveries") for id in ids.values()])
        stored = str(w.query("SELECT * FROM webhooks")) + str(w.query("SELECT * FROM webhook_deliveries"))
        for one in secrets:
            for place in (shown, stored, urllib.parse.unquote(shown)):
                self.assertNotIn(one, place)
            self.assertNotIn(base64.b64encode(one.encode()).decode(), shown)
        self.assertIn("/bot(hidden)/sendMessage", shown)
        self.assertIn("sign=(hidden)", shown)
        # A tag that goes away is nothing to talk about, and a file that is not there nothing to build.
        w.git("bob", "tag", "v1", cwd=here)
        self.push(w, here, "v1")
        self.push(w, here, ":v1")
        self.drained(w)
        self.assertEqual([len(self.log(w, ids[kind])) for kind in ("slack", "sourcehut_builds", "packagist")], [3, 2, 3])
        w.git("bob", "rm", "-q", ".build.yml", cwd=here)
        w.commit(here, "no build")
        self.push(w, here)
        self.drained(w)
        last = self.log(w, ids["sourcehut_builds"])[0]
        self.assertEqual((last["state"], last["attempts"], last["response"], len(r.at("/sourcehut_builds"))), ("done", 0, None, 2))
        self.assertIn("no file .build.yml", last["problem"])

    def test_answers_and_tries(self):
        w, r = self.world(), self.receiver()
        _, here = self.tool(w)
        r.says = {
            "/dingtalk": (200, '{"errcode":130101,"errmsg":"token 12:the-Token_1 is no friend"}'), "/telegram": (400, '{"ok":false,"description":"chat not found /bot12:the-Token_1/"}'),
            "/matrix": (503, ""), "/slack": (404, "no_service"),
        }
        ids = {kind: self.service(w, r, kind) for kind in ("dingtalk", "telegram", "matrix", "slack")}
        w.commit(here)
        self.push(w, here)
        for kind in ("telegram", "slack"):
            [d] = self.settled(w, ids[kind])
            self.assertEqual((d["state"], d["attempts"]), ("failed", 1), d)
        [d] = self.log(w, ids["telegram"])
        self.assertEqual((d["problem"], d["response"]["status"], d["response"]["is_hidden"], d["response"]["body"]), ("The answer had the status 400.", 400, True, ""))
        self.assertEqual(d["response"]["size"], len(r.says["/telegram"][1]))
        self.assertNotIn("the-Token", json.dumps(d))
        r.wait(2, "/dingtalk")
        # Killed between two tries: the next one has the same id, so that Matrix shows one message.
        r.wait(1, "/matrix")
        w.server.kill()
        w.server.process.wait()
        w.start(**w.pace)
        many = r.wait(len(r.at("/matrix")) + 1, "/matrix")
        self.assertEqual(len({g.target for g in many}), 1)
        self.assertEqual(len({json.loads(g.body)["msgUuid"] for g in r.at("/dingtalk")}), 1)
        for kind in ("matrix", "dingtalk"):
            r.says[f"/{kind}"] = WELL[kind]
            [d] = self.settled(w, ids[kind], seconds=60)
            self.assertEqual((d["state"], d["problem"]), ("done", ""))
            self.assertGreater(d["attempts"], 1)

    def test_what_a_receiver_repeats(self):
        """Whatever comes back, and in whatever form: nothing of it is kept if the request had something secret in it."""
        w, r = self.world(), self.receiver()
        _, here = self.tool(w)
        (here / ".build.yml").write_text("image: alpine/edge\n")
        w.git("bob", "add", "-A", cwd=here)
        ids = {}
        for status in (200, 302, 400):
            for kind in WELL:
                ids[kind, status] = self.service(w, r, kind, ("push",), **({"url": r.url(f"/echo/{status}")}))
            for name, more in (("header", {"authorization_header": "Bearer plain-secret"}), ("nothing", {})):
                ids[name, status] = self.hook(w, r.url(f"/echo/{status}"), secret="signing-secret", **more)
            ids["query", status] = self.hook(w, r.url(f"/echo/{status}?key=query-secret"))
        w.commit(here)
        self.push(w, here)
        r.wait(len(ids))
        until = time.monotonic() + 30
        while w.query("SELECT count(*) FROM webhook_deliveries WHERE status IS NOT NULL") != [(len(ids),)]:
            self.assertLess(time.monotonic(), until, w.query("SELECT state, problem FROM webhook_deliveries"))
            time.sleep(0.05)
        for (name, status), id in ids.items():
            [d] = self.log(w, id)
            [theirs] = w.ask("bob", "GET", f"{HOOKS}/{id}/deliveries")
            [row] = w.query("SELECT answer_headers, answer_body, problem FROM webhook_deliveries WHERE webhook_id = ?", id)
            answer = d["response"]
            self.assertEqual((answer["status"], answer["is_hidden"], theirs["response"]["body"]), (status, name != "nothing", answer["body"]), name)
            self.assertGreater(answer["size"], 100)
            if name == "nothing":
                # The signature is good for this payload alone, which is in the log beside it.
                self.assertIn("X-Hub-Signature-256", answer["body"])
                continue
            self.assertEqual((answer["headers"], answer["body"], theirs["response"]["headers"], row[:2]), ({}, "", {}, ("(hidden)", str(answer["size"]))), name)
            self.assertNotIn("/ok", d["problem"])
            self.assertEqual(row[2], d["problem"])
        # Rows as the version before wrote them are not shown either, also after the webhook has changed.
        id = ids["header", 400]
        rewrite(w, "UPDATE webhook_deliveries SET answer_headers = 'X: plain-secret', answer_body = 'plain-secret', problem = 'The answer had the status 400. It says: plain-secret' WHERE webhook_id = ?", id)
        self.own(w, "PATCH", f"/{id}", {"authorization": ""})
        [d] = self.log(w, id)
        self.assertEqual((d["response"], d["problem"]), ({"status": 400, "headers": {}, "body": "", "size": 12, "is_hidden": True}, "The answer had the status 400."))
        self.assertNotIn("plain-secret", json.dumps(w.ask("bob", "GET", f"{HOOKS}/{id}/deliveries")))

    def test_a_manifest_that_grows(self):
        """Aliases can make a small file large. The limit holds while they are read, and nothing is sent."""
        w, r = self.world(), self.receiver()
        _, here = self.tool(w)
        id = self.service(w, r, "sourcehut_builds", ("push",))
        line = "x" * 100
        (here / ".build.yml").write_text(f"a: &a [{', '.join([line] * 50)}]\nb: &b [{', '.join(['*a'] * 10)}]\nc: [{', '.join(['*b'] * 10)}]\n")
        w.git("bob", "add", "-A", cwd=here)
        w.commit(here)
        self.push(w, here)
        [d] = self.settled(w, id)
        self.assertEqual((d["state"], d["response"], r.at("/sourcehut_builds")), ("failed", None, []))
        self.assertIn("the aliases repeat too much text", d["problem"])

    def test_what_the_log_keeps_and_what_is_sent_again(self):
        """The log shows the beginning of what is very long. A repeat sends all of it."""
        w, r = self.world(), self.receiver()
        _, here = self.tool(w)
        id = self.service(w, r, "sourcehut_builds", ("push",))
        (here / ".build.yml").write_text("a: '" + '"' * 60_000 + "'\n")
        w.git("bob", "add", "-A", cwd=here)
        w.commit(here)
        self.push(w, here)
        [d] = self.settled(w, id)
        [first] = r.wait(1, "/sourcehut_builds")
        self.assertEqual((d["state"], len(first.body) > 200_000), ("done", True))
        [(kept,)] = w.query("SELECT sent FROM webhook_deliveries")
        self.assertLess(len(kept), 66_000)
        self.assertTrue(kept.endswith(f"\n(The log has the first 65536 of {len(first.body)} bytes.)"))
        self.own(w, "POST", f"/{id}/deliveries/{d['uuid']}/repeat", None, 201)
        self.assertEqual(r.wait(2, "/sourcehut_builds")[1].body, first.body)

    def test_settings(self):
        w, r = self.world(), self.receiver()
        self.tool(w)
        token = "12:the-Token_1"
        # The address as other forges want it, with the token inside.
        made = w.ask("bob", "POST", HOOKS, {"type": "telegram", "config": {"url": r.url(f"/bot{token}/sendMessage?chat_id=-5"), "content_type": "json"}, "active": True}, 201)
        shown = self.own(w, "GET", f"/{made['id']}")
        self.assertEqual((shown["url"], shown["target"], shown["has_secret"], shown["kind"]), (r.url(""), "-5", True, "telegram"))
        self.assertNotIn(token, json.dumps([made, shown]))
        # In whatever case it is written.
        for url in (f"/BOT{token}/sendMessage?chat_id=-5", f"/Bot{token}/SENDMESSAGE?chat_id=-5"):
            loud = w.ask("bob", "POST", HOOKS, {"type": "telegram", "config": {"url": r.url(url), "content_type": "json"}, "active": True}, 201)
            self.assertEqual(self.own(w, "GET", f"/{loud['id']}")["url"], r.url(""))
            self.assertNotIn(token, json.dumps(loud))
            w.ask("bob", "DELETE", f"{HOOKS}/{loud['id']}", None, 204)
        # A token does not go along to another server, and nothing is changed if it is missing.
        for change in ({"url": r.url("/elsewhere")}, {"secret": ""}, {"kind": "matrix", "url": r.url(), "target": "!a:b"}):
            answer = self.own(w, "PATCH", f"/{made['id']}", change, 422)
            self.assertEqual((answer["code"], answer["values"]), ("bad-webhook-part", {"what": "token" if "kind" in change else "bot-token"}), change)
        self.assertEqual({k: v for k, v in self.own(w, "GET", f"/{made['id']}").items()}, shown)
        changed = self.own(w, "PATCH", f"/{made['id']}", {"thread": "9", "name": "News"})
        self.assertEqual((changed["thread"], changed["target"], changed["has_secret"]), ("9", "-5", True))
        # Another kind takes nothing along.
        other = self.own(w, "PATCH", f"/{made['id']}", {"kind": "slack", "url": r.url("/slack")})
        self.assertEqual((other["kind"], other["has_secret"], other["target"], other["thread"], other["method"]), ("slack", False, "", "", "POST"))
        self.assertEqual(w.query("SELECT secret, authorization FROM webhooks"), [(None, None)])
        back = self.own(w, "PATCH", f"/{made['id']}", {"kind": "gitea", "url": r.url()})
        self.assertEqual((back["kind"], w.query("SELECT kind, service, options FROM webhooks")), ("gitea", [("gitea", None, "{}")]))
        # The checks of the address are those of every webhook.
        said = self.own(w, "POST", "", {"kind": "slack", "url": "http://10.0.0.1/services/x"}, 422)
        self.assertEqual(said["code"], "webhook-internal")
        for body, what in (
            ({"kind": "slack", "url": r.url(), "method": "GET"}, "format"), ({"kind": "slack", "url": r.url(), "secret": "x"}, "no-secret"),
            ({"kind": "discord", "url": r.url(), "thread": "1&x=2"}, "thread"), ({"kind": "packagist", "secret": "x", "login": "a", "events": ["issues"]}, "events"),
            ({"kind": "sourcehut_builds", "secret": "x", "manifest": "/etc/passwd"}, "manifest"), ({"kind": "telegram", "secret": "1:a/../b", "target": "5"}, "bot-token"),
        ):
            answer = self.own(w, "POST", "", body, 422)
            self.assertEqual((answer["code"], answer["values"]), ("bad-webhook-part", {"what": what}), body)


if __name__ == "__main__":
    words = sys.argv[1:]
    if words and words[0].startswith("-"):
        sys.exit(__doc__)
    REAL = Path(words[0]).resolve() if words else accounts.BINARY
    if not REAL.is_file():
        sys.exit(f"{REAL} does not exist. Build it first, or name the binary as the first word")
    faster = Path(helper("test_server"))
    sys.argv[1:] = [str(faster), *words[1:]]
    print(f"seed {SEED}, {SECONDS:g} seconds of random kills", flush=True)
    accounts.main(__name__)
