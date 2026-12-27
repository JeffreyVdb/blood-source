"""An example server for tasks.mjs: one with work in the background that waits, runs and failed.

The tasks are written into the database, because a server that works leaves none. What runs only says so.
Run it to look around: `tests/web/tasks.py BINARY`.
"""

import contextlib
import json
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from git.world import World  # noqa: E402
from web import example  # noqa: E402

MINUTE = 60_000
HOUR = 60 * MINUTE
SCRIPT = "<img src=x onerror=alert(1)><script>alert(2)</script>"
LONG = "Averyveryverylongwordthatdoesnotendandhasnoplacewhereitcouldbebrokenintotwolines" * 3
SECRET = "hooks.example.org/in?token=not-for-this-page"


class Working(example.Example):
    def __init__(self, top):
        World.__init__(self, top, people=("ada", "bo"), ssh=False, passwords=True)
        self.start()
        self.sessions = {name: self.sign_in(name) for name in ("ada", "bo")}
        for name in ("engine", "pumps", "valves"):
            self.add("ada", name, f"An example with work to do: {name}", False, None)
        self.wait_for_the_first_round()
        with contextlib.closing(sqlite3.connect(self.data / "blood-source.db", isolation_level=None, timeout=20)) as db:
            self.fill(db)

    def wait_for_the_first_round(self):
        """What repeats runs once by itself after the first start. The rest is about what comes later."""
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            said = self.overview()
            if not said["tasks"] and all(s["runs"] for s in said["schedules"] if s["rule"]):
                return
            time.sleep(0.1)
        raise AssertionError(said)

    def overview(self):
        status, text, _ = self.raw("GET", "/api/blood-source/v1/admin/tasks", None, Cookie="blood_source=" + self.sessions["ada"])
        assert status == 200, text
        return json.loads(text)

    def fill(self, db):
        now = int(time.time() * 1000)
        ids = dict(db.execute("SELECT name, id FROM repositories"))
        db.execute("BEGIN IMMEDIATE")
        issue = db.execute("INSERT INTO issues (repository_id, number, is_merge, title, author_id, created_at, updated_at) VALUES (?, 12, 1, 'Close valves in order', 1, ?, ?)",
                           (ids["engine"], now, now)).lastrowid
        hook = db.execute("INSERT INTO webhooks (repository_id, kind, url, events, created_at, updated_at) VALUES (?, 'forgejo', ?, '[]', ?, ?)",
                          (ids["valves"], "https://" + SECRET, now, now)).lastrowid
        payload = db.execute("INSERT INTO webhook_payloads (content) VALUES ('{}')").lastrowid
        delivery = db.execute("INSERT INTO webhook_deliveries (webhook_id, uuid, event, payload_id, state, created_at, url) VALUES (?, 'example', 'push', ?, 'waiting', ?, ?)",
                              (hook, payload, now, "https://" + SECRET)).lastrowid
        tasks = [
            # The two that the tests run again. Both can be done.
            ("merge.hold", ids["pumps"], "failed", now - 3 * HOUR, 10, "error: unable to write file: No space left on device\nfatal: update-ref failed", None, now - 2 * HOUR),
            ("merge.follow", ids["engine"], "failed", now - 26 * HOUR, 10, "The repository is busy.", None, now - 25 * HOUR),
            ("merge.auto", issue, "running", now - MINUTE, 2, "", now - MINUTE, None),
            ("webhook.deliver", delivery, "waiting", now + 25 * MINUTE, 3, "The other server did not answer in 10 seconds.", now - MINUTE, None),
            ("merge.follow", ids["valves"], "waiting", now + 3 * HOUR, 0, "", None, None),
            # Those of another version, with words that are as strange as words can be.
            (SCRIPT, "1", "waiting", now + 5 * HOUR, 1, SCRIPT, now - MINUTE, None),
            (LONG, "", "waiting", now + 6 * HOUR, 1, LONG, now - MINUTE, None),
        ]
        db.executemany("INSERT INTO tasks (kind, subject, state, due_at, attempts, last_error, started_at, failed_at, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                       [(*task[:1], str(task[1]), *task[2:], now - 26 * HOUR) for task in tasks])
        db.execute("COMMIT")


def main():
    example.accounts.BINARY = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory(prefix="blood-source-tasks-") as top:
        w = Working(Path(top).resolve())
        try:
            print(json.dumps({"address": f"http://{w.server.address}", "people": w.people_for_browsers(), "slow": ""}), flush=True)
            w.server.process.wait()
        except KeyboardInterrupt:
            pass
        finally:
            w.close()


if __name__ == "__main__":
    main()
