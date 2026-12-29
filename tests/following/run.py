#!/usr/bin/env python3
"""Following discussions, losing access, and a crash between batches. Run tests/following/run.py [binary] [name...]."""

import json
import sqlite3
import sys
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from git.world import World  # noqa: E402
from programs import clock_environment  # noqa: E402

REPO = "repos/bob/tool"
ONE = f"{REPO}/issues/1"


class Following(unittest.TestCase):
    def setUp(self):
        top = tempfile.TemporaryDirectory()
        self.addCleanup(top.cleanup)
        self.w = World(top.name, ("ada", "bob", "carol"), ssh=False)
        self.addCleanup(self.w.close)
        self.w.start()
        self.ask = self.w.ask

    def wait(self, condition, reason):
        end = time.monotonic() + 30
        while not self.w.query("SELECT 1 WHERE " + condition):
            if time.monotonic() >= end:
                self.fail(f"{reason}\n{self.w.server.state()}")
            time.sleep(0.01)

    def caught_up(self):
        self.wait("""NOT EXISTS (SELECT 1 FROM notice_work)
            AND (SELECT position FROM event_consumers WHERE name = 'following') = (SELECT max(id) FROM events)""", "waiting for notifications")

    def poll(self, **headers):
        return self.w.raw("GET", "/api/v1/notifications/new", Authorization="token " + self.w.tokens["carol"], **headers)

    def test_poll_after_restart(self):
        self.w.server.stop()
        clock = self.w.top / "clock"
        clock.write_text(f"={int(time.time() * 1000)}")
        self.w.start(**clock_environment(clock))
        self.w.create("tool", private=False)
        self.ask("carol", "PUT", REPO + "/subscription")
        date = self.poll()[2]["Last-Modified"]
        self.ask("bob", "POST", REPO + "/issues", {"title": "Door"})
        self.caught_up()
        self.w.server.stop()
        self.w.start(**clock_environment(clock))
        self.assertEqual(self.poll(If_Modified_Since=date)[:2], (200, b'{"new":1}'))

    def test_follow(self):
        self.w.create("tool", private=False)
        watch = f"{REPO}/subscription"
        self.assertFalse(self.ask("ada", "PUT", watch, {"subscribed": False})["subscribed"])
        self.assertTrue(self.ask("ada", "PUT", watch, {"subscribed": True})["subscribed"])
        self.ask("bob", "POST", f"{REPO}/issues", {"title": "Door", "body": "Hello @carol"})
        self.caught_up()
        why = {who: self.ask(who, "GET", ONE + "/subscriptions/check")["reason"] for who in ("ada", "bob", "carol")}
        self.assertEqual(why, {"ada": "watching", "bob": "author", "carol": "mention"})
        self.assertEqual(self.ask("bob", "GET", "notifications"), [])
        self.assertEqual(self.ask("ada", "GET", "notifications")[0]["reason"], "watching")
        [notice] = self.ask("carol", "GET", "notifications")
        self.assertEqual((notice["reason"], notice["subject"]["title"]), ("mention", "Door"))
        thread = "notifications/threads/" + str(notice["id"])
        self.ask("carol", "PATCH", thread + "?to-status=pinned", want=205)
        self.assertTrue(self.ask("carol", "GET", thread)["pinned"])
        auth = {"Authorization": "token " + self.w.tokens["carol"]}
        _, _, headers = self.w.raw("GET", "/api/v1/notifications", **auth)
        self.ask("bob", "POST", ONE + "/comments", {"body": "More"})
        self.caught_up()
        self.ask("carol", "PUT", "notifications?through=" + headers["Blood-Source-Through"], want=205)
        [again] = self.ask("carol", "GET", "notifications")
        self.assertEqual((again["id"], again["unread"], again["pinned"]), (notice["id"], True, True))
        self.ask("carol", "PATCH", thread + "?to-status=unpinned", want=205)
        self.assertTrue(self.ask("carol", "GET", thread)["unread"])
        for count in ("1", "0"):
            status, _, headers = self.w.raw("PUT", f"/api/v1/{REPO}/notifications?all=true", **auth)
            self.assertEqual((status, headers["X-Total-Count"]), (205, count))
        self.ask("carol", "DELETE", ONE + "/subscriptions/carol", want=201)
        self.assertEqual(self.ask("carol", "GET", ONE + "/subscriptions/check")["reason"], "left")
        self.ask("bob", "POST", ONE + "/comments", {"body": "Again @carol"})
        self.caught_up()
        self.assertEqual(self.ask("carol", "GET", "notifications/new"), {"new": 0})

    def test_rights_when_read(self):
        self.w.create("tool")
        self.ask("bob", "PUT", REPO + "/collaborators/carol", {"permission": "read"})
        self.ask("carol", "PUT", "user/starred/bob/tool", want=204)
        self.ask("carol", "PUT", REPO + "/subscription")
        self.ask("bob", "POST", REPO + "/issues", {"title": "Secret"})
        self.caught_up()
        [notice] = self.ask("carol", "GET", "notifications")
        status, body, headers = self.poll()
        self.assertEqual((status, body), (200, b'{"new":1}'))
        self.assertEqual(self.poll(If_None_Match=headers["ETag"])[0], 304)
        self.assertEqual(self.poll(If_Modified_Since=headers["Last-Modified"])[0], 304)

        def hidden():
            self.assertEqual(self.poll(If_None_Match=headers["ETag"])[:2], (200, b'{"new":0}'))
            self.assertEqual(self.ask("carol", "GET", "notifications?all=true"), [])
            self.ask("carol", "GET", "notifications/threads/" + str(notice["id"]), want=404)

        self.ask("bob", "PATCH", REPO, {"has_issues": False})
        hidden()
        self.ask("bob", "PATCH", REPO, {"has_issues": True})
        self.assertEqual(self.ask("carol", "GET", "notifications"), [notice])
        self.ask("bob", "DELETE", REPO + "/collaborators/carol")
        hidden()
        for path in ("user/starred", "user/subscriptions"):
            self.assertEqual(self.ask("carol", "GET", path), [])

    def test_agent_and_scopes(self):
        self.w.create("tool")
        self.w.server.stop()
        with closing(sqlite3.connect(self.w.data / "blood-source.db")) as db, db:
            db.execute("""INSERT INTO accounts(kind, name, name_key, owner_id, created_at, updated_at)
                SELECT 'agent', 'robot', 'robot', id, 1, 1 FROM accounts WHERE name='carol'""")
        for key, scopes in (("robot", "all"), ("limited", "read:repository,read:notification")):
            self.w.tokens[key] = self.w.admin("token", "create", "robot", "--name", key, "--scopes", scopes)
        self.w.start()
        for name in ("carol", "robot"):
            self.ask("bob", "PUT", REPO + "/collaborators/" + name, {"permission": "read"})
        self.ask("robot", "PUT", REPO + "/subscription")
        self.ask("bob", "POST", REPO + "/issues", {"title": "Secret"})
        self.caught_up()
        self.assertEqual(self.ask("robot", "GET", "notifications/new"), {"new": 1})
        self.assertEqual(self.ask("limited", "GET", "notifications"), [])
        self.ask("bob", "DELETE", REPO + "/collaborators/carol")
        self.ask("bob", "POST", REPO + "/issues", {"title": "While away"})
        self.caught_up()
        self.assertEqual(self.ask("robot", "GET", "notifications/new"), {"new": 0})
        self.ask("bob", "PUT", REPO + "/collaborators/carol", {"permission": "read"})
        [notice] = self.ask("robot", "GET", "notifications")
        self.assertEqual(notice["subject"]["title"], "Secret")

    def test_own_lists(self):
        self.w.create("tool", private=False)
        self.ask("carol", "PUT", "user/starred/bob/tool", want=204)
        self.ask("carol", "PUT", REPO + "/subscription")
        self.assertEqual(self.ask("ada", "GET", "users/carol")["starred_repos_count"], 1)
        self.assertEqual(self.ask("ada", "GET", REPO)["stars_count"], 1)

        def page(who, tab):
            _, text, _ = self.w.raw("GET", "/api/blood-source/v1/page/carol?tab=" + tab, Authorization="token " + self.w.tokens[who])
            answer = json.loads(text)
            return answer["tab"], [one["name"] for one in answer["repositories"]["items"]]

        self.assertEqual([page("carol", "stars"), page("carol", "watching")], [("stars", ["tool"]), ("watching", ["tool"])])
        self.assertEqual([page("ada", "stars"), page("ada", "watching")], [("stars", ["tool"]), ("", [])])
        self.w.server.stop()
        with closing(sqlite3.connect(self.w.data / "blood-source.db")) as db, db:
            db.execute("UPDATE accounts SET is_private = 1 WHERE name = 'carol'")
        self.w.start()
        self.assertEqual(page("carol", "stars"), ("stars", ["tool"]))
        self.assertEqual([one["name"] for one in self.ask("carol", "GET", "user/subscriptions")], ["tool"])
        self.assertEqual(self.ask("ada", "GET", REPO + "/stargazers"), [])
        self.assertEqual(self.ask("ada", "GET", REPO)["stars_count"], 0)
        self.assertEqual(self.ask("ada", "GET", "users/carol/starred"), [])

    def test_opt_out_at_capacity(self):
        self.w.create("tool", private=False)
        self.ask("bob", "POST", REPO + "/issues", {"title": "Door"})
        self.caught_up()
        self.w.server.stop()
        with closing(sqlite3.connect(self.w.data / "blood-source.db")) as db, db:
            db.execute("INSERT INTO following_totals(account_id, watches, subscriptions) SELECT id, 10000, 10000 FROM accounts WHERE name='carol'")
            db.execute("UPDATE following_size SET watches=10000000, subscriptions=10000000")
        self.w.start()
        self.ask("carol", "DELETE", ONE + "/subscriptions/carol", want=200)
        self.assertEqual(self.ask("carol", "GET", ONE + "/subscriptions/check")["reason"], "left")
        self.ask("carol", "PUT", REPO + "/subscription", {"ignored": True})
        self.assertTrue(self.ask("carol", "GET", REPO + "/subscription")["ignored"])
        self.ask("carol", "DELETE", REPO + "/subscription", want=204)
        self.assertFalse(self.w.query("SELECT 1 FROM watches"))

    def test_delivery_continues(self):
        repo = self.w.create("tool", private=False)["id"]
        self.w.create("other", private=False)
        self.w.server.stop()
        with closing(sqlite3.connect(self.w.data / "blood-source.db")) as db, db:
            db.execute(f"""CREATE TRIGGER broken BEFORE INSERT ON notifications WHEN new.repository_id = {repo}
                BEGIN SELECT raise(ABORT, 'cannot deliver'); END""")
        self.w.start()
        for name in ("tool", "other"):
            self.ask("carol", "PUT", f"repos/bob/{name}/subscription")
            self.ask("bob", "POST", f"repos/bob/{name}/issues", {"title": name})
        self.wait("EXISTS (SELECT 1 FROM notice_work WHERE attempts = 4) AND EXISTS (SELECT 1 FROM notifications)", "leave only the failed event aside")
        [notice] = self.ask("carol", "GET", "notifications")
        self.assertEqual(notice["subject"]["title"], "other")

    def test_restart(self):
        repo = self.w.create("tool", private=False)["id"]
        self.w.server.stop()
        with closing(sqlite3.connect(self.w.data / "blood-source.db")) as db, db:
            db.executemany("INSERT INTO accounts (kind, name, name_key, created_at, updated_at) VALUES ('person', ?, ?, 1, 1)",
                           [(f"person{i}", f"person{i}") for i in range(600)])
            db.execute("INSERT INTO watches SELECT ?, id, 'all', 0, 1 FROM accounts WHERE name LIKE 'person%'", (repo,))
            # Let the first batch commit and hold the next at its first write, however fast the machine is.
            db.execute("""CREATE TRIGGER stop_batch BEFORE INSERT ON notifications WHEN EXISTS (SELECT 1 FROM notice_work WHERE after_account > 0)
                BEGIN SELECT raise(ABORT, 'wait for restart'); END""")
        self.w.start()
        self.ask("bob", "POST", REPO + "/issues", {"title": "Door"})
        self.wait("EXISTS (SELECT 1 FROM notice_work WHERE after_account > 0)", "waiting for the first batch")
        self.w.server.kill()
        with closing(sqlite3.connect(self.w.data / "blood-source.db")) as db, db:
            db.execute("DROP TRIGGER stop_batch")
        self.w.start()
        self.caught_up()
        self.assertEqual(self.w.query("SELECT count(*), count(DISTINCT account_id), sum(unread) FROM notifications"), [(600, 600, 600)])


if __name__ == "__main__":
    accounts.main(__name__)
