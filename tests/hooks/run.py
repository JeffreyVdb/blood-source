#!/usr/bin/env python3
"""Webhooks with real local receivers and Git. Run tests/hooks/run.py [binary] [name...].
Python's HMAC verifies the signatures.
"""

import hashlib
import hmac
import http.server
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import sqlite3
import base64
import contextlib
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from git.world import World  # noqa: E402
from repos.run import SHAPES, differences  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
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
    """Record local deliveries, with optional replies for the service and echo tests."""

    daemon_threads = True
    request_queue_size = 100

    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.got, self.changed = [], threading.Condition()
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
            room.changed.notify_all()
        words = urllib.parse.urlsplit(self.path).path.split("/")[1:]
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
        self.send_response(200)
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
class Case(accounts.unittest.TestCase):
    maxDiff = None

    def world(self, people=("ada", "bob"), config=LOCAL, start=True, **more):
        temporary = tempfile.TemporaryDirectory(prefix="bs-hooks-", ignore_cleanup_errors=True)
        self.addCleanup(temporary.cleanup)
        w = World(Path(temporary.name).resolve(), people=people, config=config, ssh=False, **more)
        self.addCleanup(w.close)
        if start:
            w.start()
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
        w.start()
        w.commit(here)
        self.push(w, here)
        [d] = self.settled(w, id)
        self.assertEqual((d["state"], d["response"], r.at()), ("failed", None, []))
        self.assertIn("internal address", d["problem"])


class Events(Case):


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


class Rules(Case):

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


class Safety(Case):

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
        w.start()
        w.commit(here)
        self.push(w, here)
        [got] = r.wait(1)
        self.signed(got)
        self.assertEqual(got.headers["Authorization"], TOKEN)

        # Without the key nothing is sent, the log says why, and there is no new key that hides it.
        w.server.stop()
        (w.data / "secret-key").unlink()
        w.start()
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

    def test_what_a_receiver_repeats(self):
        """Whatever comes back, and in whatever form: nothing of it is kept if the request had something secret in it."""
        w, r = self.world(), self.receiver()
        _, here = self.tool(w)
        (here / ".build.yml").write_text("image: alpine/edge\n")
        w.git("bob", "add", "-A", cwd=here)
        ids = {}
        for status in (200, 400):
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
    accounts.main(__name__)
