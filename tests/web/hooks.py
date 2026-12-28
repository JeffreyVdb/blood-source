"""An example server for hooks.mjs: webhooks in all four places, with a receiver on this machine that answers
them, also with things that no page may believe.

What takes hours on a real server, such as a delivery that was given up, is written into the database.
Run it to look around: `tests/web/hooks.py BINARY`.
"""

import contextlib
import http.server
import json
import sqlite3
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from git.world import World  # noqa: E402
from web import example  # noqa: E402

MINUTE = 60_000
HOUR = 60 * MINUTE
SCRIPT = "<img src=x onerror=alert(1)><script>alert(2)</script>"
LONG = "Averyveryverylongwordthatdoesnotendandhasnoplacewhereitcouldbebrokenintotwolines" * 3


class Receiver(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), Answers)
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def url(self, path):
        return f"http://127.0.0.1:{self.server_port}{path}"


class Answers(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        broken, strange = self.path.startswith("/broken"), self.path.startswith("/strange")
        self.send_response(500 if broken else 200)
        # A chat counts as told only if it says so itself. Slack says it with this word.
        body = b"ok" if self.path == "/ok/slack" else b'{"queued":true,"build":117}'
        if strange:
            self.send_header("X-Strange", SCRIPT)
            body = f"{SCRIPT}\n{LONG}\n".encode() * 40
        self.send_header("Content-Type", "text/html" if strange else "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST


class Hooked(example.Example):
    def __init__(self, top):
        self.receiver = Receiver()
        World.__init__(self, top, people=("ada", "bo"), config='[webhooks]\nallowed_hosts = "127.0.0.1"\n', ssh=False, passwords=True)
        self.start()
        self.sessions = {name: self.sign_in(name) for name in ("ada", "bo")}
        self.ask("ada", "POST", "orgs", {"username": "blood-bank", "visibility": "public"}, 201)
        for name in ("engine", "pumps", "valves", "keys", "old", "full", "left", "chats"):
            self.add("ada", name, f"An example with webhooks: {name}", False, example.engine() if name == "engine" else example.small(name, example.PEOPLE["ada"]))
        self.add("blood-bank", "fridge", "Keeps it cold", False, example.small("fridge", example.PEOPLE["ada"]))

        engine = "repos/ada/engine/hooks"
        self.builds = self.hook(engine, "/ok/builds", name="Builds", events=["push", "pull_request", "issue_comment"], secret="s3cret", authorization="Bearer s3cret")
        self.send(engine, self.builds)
        self.send(engine, self.builds)
        self.strange = self.hook(engine, f"/strange/{LONG}", name=SCRIPT)
        self.send(engine, self.strange)
        self.broken = self.hook(engine, "/broken", name="Chat", events=["issues"])
        self.off = self.hook(engine, "/ok/off", events=["fork"], is_active=False)
        self.hook("repos/ada/valves/hooks", "/ok/valves", name="Valves", secret="s3cret", authorization="Bearer s3cret")
        self.hook("repos/ada/keys/hooks", "/ok/keys", name="Keys")
        self.hook("repos/ada/old/hooks", "/ok/old", name="Old")
        # Bo set it up, and may not administer the repository any more.
        self.ask("ada", "PUT", "repos/ada/left/collaborators/bo", {"permission": "admin"}, 204)
        self.left = self.ask("bo", "POST", "repos/ada/left/hooks", {"type": "forgejo", "config": {"url": self.receiver.url("/ok/left"), "content_type": "json"}, "events": ["push"], "active": True}, 201)["id"]
        self.ask("ada", "PUT", "repos/ada/left/collaborators/bo", {"permission": "write"}, 204)
        for place in ("organisations/blood-bank/hooks", "user/hooks", "admin/hooks"):
            self.send(place, self.hook(place, "/ok", name="Everywhere", events=["push"]))
        self.ask("ada", "PATCH", "repos/ada/old", {"archived": True})
        with contextlib.closing(sqlite3.connect(self.data / "blood-source.db", isolation_level=None, timeout=20)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            self.fill(db)

    def own(self, method, path, body=None):
        status, text, _ = self.raw(method, "/api/blood-source/v1/" + path, None if body is None else json.dumps(body), Authorization="token " + self.tokens["ada"])
        assert status < 400, (path, status, text)
        return json.loads(text)

    def hook(self, place, path, **more):
        return self.own("POST", place, {"kind": "forgejo", "url": self.receiver.url(path), **more})["id"]

    def send(self, place, hook):
        """A test, and waits until it is over."""
        uuid = self.own("POST", f"{place}/{hook}/tests")["uuid"]
        deadline = time.monotonic() + 20
        while (said := self.own("GET", f"{place}/{hook}/deliveries/{uuid}"))["state"] == "waiting":
            assert time.monotonic() < deadline, said
            time.sleep(0.05)

    def fill(self, db):
        """Deliveries that failed for good, that wait for their next try, and more than one page of them."""
        now = int(time.time() * 1000)
        db.execute("BEGIN IMMEDIATE")
        payload = db.execute("INSERT INTO webhook_payloads (content) VALUES (?)", (json.dumps({"action": "opened", "issue": {"title": SCRIPT}}),)).lastrowid
        lines = "Content-Type: application/json\nX-Gitea-Delivery: x\nX-Forgejo-Event: issues"

        def delivery(hook, uuid, state, attempts, at, status, problem, event="issues"):
            return db.execute(
                "INSERT INTO webhook_deliveries (webhook_id, uuid, event, payload_id, state, attempts, created_at, tried_at, finished_at, url, method, request_headers,"
                " status, took_ms, answer_headers, answer_body, problem) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'POST', ?, ?, ?, '', ?, ?)",
                (hook, uuid, event, payload, state, attempts, at, at, None if state == "waiting" else at, self.receiver.url("/broken"), lines, status,
                 None if status is None else 31, "" if status is None else "Something broke", problem)).lastrowid

        for n in range(22):
            delivery(self.broken, f"earlier-{n}", "done", 1, now - (60 - n) * HOUR, 200, "", "issue_label")
        delivery(self.broken, "given-up", "failed", 7, now - 5 * HOUR, 500, "The answer had the status 500.")
        delivery(self.broken, "no-answer", "failed", 7, now - 4 * HOUR, None, "There was no answer in time.")
        waits = delivery(self.broken, "still-tried", "waiting", 3, now - MINUTE, 500, "The answer had the status 500.", "issue_comment")
        db.execute("INSERT INTO tasks (kind, subject, state, due_at, attempts, created_at) VALUES ('webhook.deliver', ?, 'waiting', ?, 3, ?)",
                   (str(waits), now + 25 * MINUTE, now - MINUTE))
        full = db.execute("SELECT id FROM repositories WHERE name = 'full'").fetchone()[0]
        db.executemany("INSERT INTO webhooks (repository_id, kind, url, events, created_at, updated_at) VALUES (?, 'forgejo', ?, '[\"push\"]', ?, ?)",
                       [(full, f"https://ci.example.org/{n}", now, now) for n in range(50)])
        db.execute("COMMIT")

    def close(self):
        super().close()
        self.receiver.shutdown()
        self.receiver.server_close()

    def people_for_browsers(self):
        return {**super().people_for_browsers(), "hooks": {"receiver": self.receiver.url(""), "builds": self.builds, "strange": self.strange, "broken": self.broken, "off": self.off, "left": self.left}}


def main():
    example.accounts.BINARY = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory(prefix="blood-source-hooks-") as top:
        w = Hooked(Path(top).resolve())
        try:
            print(json.dumps({"address": f"http://{w.server.address}", "people": w.people_for_browsers(), "slow": ""}), flush=True)
            w.server.process.wait()
        except KeyboardInterrupt:
            pass
        finally:
            w.close()


if __name__ == "__main__":
    main()
