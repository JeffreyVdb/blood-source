#!/usr/bin/env python3
"""The board of a repository, from outside: tests/board/run.py [binary] [name...]

Many clients move cards at once while the server is killed with `kill -9`, and the board is compared with a
second implementation here in Python. Everything that was acknowledged has to be there: no card lost, none
twice, and the order is what the server says.

BLOOD_SOURCE_TEST_SECONDS    how long the server is killed, 25 by default
BLOOD_SOURCE_TEST_SEED       repeat the choices of an earlier run. Its timing cannot be repeated
"""

import collections
import concurrent.futures
import http.client
import json
import os
import random
import sqlite3
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from git.world import World  # noqa: E402

SECONDS = float(os.environ.get("BLOOD_SOURCE_TEST_SECONDS", "25"))
SEED = int(os.environ.get("BLOOD_SOURCE_TEST_SEED", random.randrange(1 << 32)))
OURS = "/api/blood-source/v1/repos/"
THEIRS = "/api/v1/repos/"
MANY = 10_000


class Case(accounts.Case):
    people = ("ada", "bob", "dave", "erin", "mallory")

    def setUp(self):
        super().setUp()
        self.w = World(self.dir, people=self.people, ssh=False)
        self.addCleanup(self.w.close)
        self.w.start()

    def call(self, who, method, path, body=None, want=200):
        """`who` is a name, or None for a stranger. Answers the JSON, or the bytes of an error."""
        headers = {"Authorization": "token " + self.w.tokens[who]} if who else {}
        status, text, self.headers = self.w.raw(method, path, None if body is None else json.dumps(body), **headers)
        self.assertEqual(status, want, (method, path, text[:600], self.w.server.problems()[-3:]))
        return text if status >= 400 else json.loads(text) if text else None

    def refused(self, who, method, path, body, status, code):
        answer = json.loads(self.call(who, method, path, body, status))
        self.assertEqual(answer["code"], code, answer)
        self.assertTrue(answer["message"])

    def sql(self, *statements):
        """Changes the database, as long as there is no way to make issues from outside in this suite."""
        db = sqlite3.connect(self.w.data / "blood-source.db", isolation_level=None, timeout=20)
        try:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE")
            for text, *values in statements:
                db.execute(text, values)
            db.execute("COMMIT")
        finally:
            db.close()

    def issues(self, repository, count, merges=(), owner="bob"):
        """Issues 1 to `count`. Answers the id of each number."""
        [(author,)] = self.w.query("SELECT id FROM accounts WHERE name = ?", owner)
        self.sql(("INSERT INTO issue_numbers (repository_id, last) VALUES (?, ?)", repository, count),
                 *(("""INSERT INTO issues (repository_id, number, is_merge, title, body, author_id, created_at, updated_at)
                       VALUES (?, ?, ?, ?, '', ?, ?, ?)""", repository, n, n in merges, f"Issue number {n}", author, n * 1000, n * 1000)
                   for n in range(1, count + 1)))
        return dict(self.w.query("SELECT number, id FROM issues WHERE repository_id = ?", repository))

    def board(self, path="bob/x", who="bob", limit=100):
        return self.call(who, "GET", f"{OURS}{path}/board?limit={limit}")

    def cards(self, column, path="bob/x"):
        """The numbers in a column, read in parts."""
        out, after = [], ""
        while True:
            answer = self.call("bob", "GET", f"{OURS}{path}/board/columns/{column}/cards?limit=7{after}")
            out += [c["number"] for c in answer["cards"]]
            if not answer["more"]:
                return out
            after = f"&after={out[-1]}"

    def whole(self, path="bob/x"):
        return {c["id"]: self.cards(c["id"], path) for c in self.board(path)["columns"]}

    def in_database(self, repository):
        out = {i: [] for (i,) in self.w.query("SELECT id FROM board_columns WHERE repository_id = ?", repository)}
        for column, number in self.w.query("""SELECT c.column_id, i.number FROM board_cards c JOIN issues i ON i.id = c.issue_id
                                              WHERE i.repository_id = ? ORDER BY c.column_id, c.place""", repository):
            out[column].append(number)
        return out


def moved(columns, number, to, after, before):
    """What a move does, written a second time after docs/ISSUES-AND-MERGE-REQUESTS.md."""
    for cards in columns.values():
        if number in cards:
            cards.remove(number)
    cards = columns[to]
    if after in cards:
        cards.insert(cards.index(after) + 1, number)
    elif before in cards:
        cards.insert(cards.index(before), number)
    else:
        cards.append(number)


class Columns(Case):
    def test_changes(self):
        r = self.w.create("x")["id"]
        self.issues(r, 12, merges=(11, 12))
        at = f"{OURS}bob/x/board"
        first = self.board()
        self.assertEqual([(c["id"], c["name"], c["done"], c["count"]) for c in first["columns"]],
                         [(-1, "To do", False, 0), (-2, "In progress", False, 0), (-3, "Done", True, 0)])
        self.assertEqual((first["unplaced"], first["stored"], first["editable"]), (10, False, True))
        self.assertEqual(self.w.query("SELECT COUNT(*) FROM board_columns"), [(0,)], "looking at a board writes nothing")
        # Two people who both have the board from before the first change.
        self.call("bob", "PUT", f"{at}/cards/1", {"column": -2, "after": None, "before": None})
        self.call("bob", "PUT", f"{at}/cards/2", {"column": -2, "after": None, "before": 1})
        columns = {c["name"]: c["id"] for c in self.board()["columns"]}
        self.assertTrue(all(i > 0 for i in columns.values()))
        self.assertEqual(self.cards(columns["In progress"]), [2, 1])

        made = self.call("bob", "POST", f"{at}/columns", {"name": " Review ", "color": "#1D76DB", "limit": 3}, 201)
        self.assertEqual((made["name"], made["color"], made["limit"], made["done"], made["count"]), ("Review", "1d76db", 3, False, 0))
        self.assertEqual([c["name"] for c in self.board()["columns"]], ["To do", "In progress", "Done", "Review"])
        for body, code in [({"name": ""}, "bad-text"), ({"name": "a\nb"}, "bad-text"), ({"name": "x" * 51}, "bad-text"), ({"name": "x", "color": "red"}, "bad-color"),
                           ({"name": "x", "color": "#ä1234"}, "bad-color"), ({"name": "x", "limit": -1}, "field-missing"), ({"name": "x", "limit": 1 << 62}, "field-missing")]:
            answer = json.loads(self.call("bob", "POST", f"{at}/columns", body, 422))
            self.assertTrue(answer["code"] == code or code == "field-missing", answer)
        changed = self.call("bob", "PATCH", f"{at}/columns/{made['id']}", {"name": "Checking", "limit": 0, "done": True, "color": ""})
        self.assertEqual((changed["name"], changed["limit"], changed["done"], changed["color"]), ("Checking", None, True, ""))
        self.assertEqual([c["name"] for c in self.board()["columns"] if c["done"]], ["Checking"], "one column at most is for what is done")
        self.call("bob", "PATCH", f"{at}/columns/{columns['Done']}", {"done": True})

        order = [made["id"], columns["Done"], columns["To do"], columns["In progress"]]
        self.assertEqual([c["id"] for c in self.call("bob", "PUT", f"{at}/columns", {"order": order})], order)
        for wrong, status in [(order[:3], 409), ([*order, 99999], 409), ([*order, order[0]], 422), ([], 409), (list(range(1000)), 409)]:
            self.call("bob", "PUT", f"{at}/columns", {"order": wrong}, status)
        self.assertEqual([c["id"] for c in self.board()["columns"]], order)

        # Deleting one needs a place for its cards.
        self.refused("bob", "DELETE", f"{at}/columns/{columns['In progress']}", None, 409, "cards-need-column")
        self.refused("bob", "DELETE", f"{at}/columns/{columns['In progress']}?to={columns['In progress']}", None, 422, "cards-need-column")
        self.refused("bob", "DELETE", f"{at}/columns/{columns['In progress']}?to=77777", None, 409, "outdated")
        self.call("bob", "PUT", f"{at}/cards/3", {"column": made["id"]})
        self.call("bob", "DELETE", f"{at}/columns/{columns['In progress']}?to={made['id']}", None, 204)
        self.assertEqual(self.cards(made["id"]), [3, 2, 1])
        # Into the column for what is done: the issues close, the merge request does not.
        self.call("bob", "PUT", f"{at}/cards/11", {"column": made["id"]})
        # Somebody opened an issue again that was done, and that stays as it is.
        self.call("bob", "PUT", f"{at}/cards/5", {"column": columns["Done"]})
        self.sql(("UPDATE issues SET closed_at = NULL, closed_by = NULL, close_reason = NULL WHERE number = 5",))
        self.call("bob", "DELETE", f"{at}/columns/{made['id']}?to={columns['Done']}", None, 204)
        self.assertEqual([(c["number"], c["state"]) for c in self.board()["columns"][0]["cards"]], [(5, "open"), (3, "closed"), (2, "closed"), (1, "closed"), (11, "open")])
        self.call("bob", "DELETE", f"{at}/columns/{columns['To do']}", None, 204)
        self.refused("bob", "DELETE", f"{at}/columns/{columns['Done']}", None, 409, "last-column")
        for n in range(49):
            self.call("bob", "POST", f"{at}/columns", {"name": str(n)}, 201)
        self.refused("bob", "POST", f"{at}/columns", {"name": "one more"}, 409, "too-many")

    def test_an_issue_says_that_it_is_on_the_board(self):
        r = self.w.create("x")["id"]
        self.issues(r, 2)
        self.call("bob", "PUT", f"{OURS}bob/x/board/cards/1", {"column": -1})
        for path in ("bob/x/issues?state=all", "issues/search?state=all"):
            there = {i["number"]: [(p["id"], p["title"]) for p in i["projects"]] for i in self.call("bob", "GET", THEIRS + path)}
            self.assertEqual(there, {1: [(r, "Board")], 2: []})
        self.assertEqual(self.call("bob", "GET", f"{THEIRS}bob/x/issues/1")["projects"][0]["num_open_issues"], 1)
        # And the other way round, with the whole shape.
        column = self.board()["columns"][0]["id"]
        self.assertEqual(self.call("bob", "GET", f"{THEIRS}bob/x/projects/{r}/columns/{column}/issues"), [self.call("bob", "GET", f"{THEIRS}bob/x/issues/1")])

    def test_done_closes_once(self):
        r = self.w.create("x")["id"]
        ids = self.issues(r, 4, merges=(4,))
        at = f"{OURS}bob/x/board/cards"
        for _ in range(2):
            self.assertEqual(self.call("bob", "PUT", f"{at}/1", {"column": -3})["state"], "closed")
        self.assertEqual(self.call("bob", "PUT", f"{at}/4", {"column": -3})["state"], "open")
        [(actor,)] = self.w.query("SELECT id FROM accounts WHERE name = 'bob'")
        self.assertEqual(self.w.query("SELECT kind, actor_id, detail FROM timeline WHERE issue_id = ?", ids[1]), [("closed", actor, '{"reason":"done"}')])
        self.assertEqual(self.w.query("SELECT close_reason, closed_by, closed_at IS NOT NULL FROM issues WHERE number = 1"), [("done", actor, 1)])
        [(kind, repository, by, detail)] = self.w.query("SELECT kind, repository_id, account_id, detail FROM events WHERE kind LIKE 'issue%'")
        self.assertEqual((kind, repository, by, json.loads(detail)), ("issue.closed", r, actor, {"issue": ids[1], "number": 1, "reason": "done"}))
        # Taking the card away keeps the issue as it is.
        self.call("bob", "DELETE", f"{at}/1", None, 204)
        self.call("bob", "DELETE", f"{at}/1", None, 204)
        self.assertEqual(self.w.query("SELECT closed_at IS NOT NULL FROM issues WHERE number = 1"), [(1,)])

    def test_without_a_card(self):
        r = self.w.create("x")["id"]
        self.issues(r, 40, merges=(39, 40))
        at = f"{OURS}bob/x/board"
        self.call("bob", "PUT", f"{at}/cards/38", {"column": -1})
        self.sql(("UPDATE issues SET closed_at = 1 WHERE number = 37",), ("UPDATE issues SET deleted_at = 1, purge_after = 2 WHERE number = 36",),
                 ("UPDATE issues SET title = '100% of_it #7' WHERE number = 5",))
        found = self.call("bob", "GET", f"{at}/unplaced?limit=10")
        self.assertEqual([c["number"] for c in found], list(range(35, 25, -1)))
        self.assertEqual(self.headers["X-Total-Count"], "35")
        self.assertIn('rel="next"', self.headers["Link"])
        self.assertEqual(self.board()["unplaced"], 35)
        for query, want in [("q=100%25", [5]), ("q=f_i", [5]), ("q=%2330", [30]), ("q=30", [30]), ("q=nothing", []), ("type=pulls", [40, 39]),
                            ("type=all&limit=3", [40, 39, 35]), ("limit=10&page=4", [5, 4, 3, 2, 1]), ("page=99999999999999999999", None), ("q='--", [])]:
            got = [c["number"] for c in self.call("bob", "GET", f"{at}/unplaced?{query}")]
            if want is not None:
                self.assertEqual(got, want, query)

    def test_page(self):
        r = self.w.create("x")["id"]
        ids = self.issues(r, 40, merges=(40,))
        address = "/api/blood-source/v1/page/bob/x"
        page = self.call("bob", "GET", f"{address}/board")
        self.assertEqual((page["page"], page["repo"]["name"], page["unplaced"], page["stored"], page["editable"]), ("board", "x", 39, False, True))
        self.assertEqual(page["repo"]["has"], {"code": True, "issues": True, "merge_requests": True, "board": True, "releases": True, "wiki": True, "actions": False, "tracker": None})
        for n in range(1, 36):
            self.call("bob", "PUT", f"{OURS}bob/x/board/cards/{n}", {"column": -1})
        first = self.call("bob", "GET", f"{address}/board")["columns"][0]
        self.assertEqual(([c["number"] for c in first["cards"]], first["more"], first["count"]), (list(range(1, 31)), True, 35))

        def versions():
            return [c["version"] for c in self.call("bob", "GET", f"{address}/board")["columns"]]

        # Only the column where something happened has another version, also if that is behind the first cards.
        before = versions()
        self.assertEqual(before, versions())
        self.call("bob", "PUT", f"{OURS}bob/x/board/cards/34", {"column": first["id"], "after": 35})
        moved = versions()
        self.assertEqual([a == b for a, b in zip(before, moved)], [False, True, True])
        self.sql(("UPDATE issues SET title = 'x', updated_at = ? WHERE id = ?", int(time.time() * 1000) + 5000, ids[33]))
        self.assertEqual([a == b for a, b in zip(moved, versions())], [False, True, True])
        # Forgejo's addresses lead to the board, and tell nobody else about it.
        for path in ("projects", "projects/7", "projects/new"):
            self.call("bob", "GET", f"{address}/{path}", None, 307)
            self.assertEqual(self.headers["Location"], f"{address}/board")
            self.assertEqual(self.call("mallory", "GET", f"{address}/{path}", None, 404), self.call("mallory", "GET", f"{address}/board", None, 404))
        self.sql(("INSERT INTO repository_settings (repository_id, has_board) VALUES (?, 0)", r))
        for path in ("board", "projects"):
            self.call("bob", "GET", f"{address}/{path}", None, 404)
        self.assertEqual(self.call("bob", "GET", f"{address}/branches")["repo"]["has"], {"code": True, "issues": True, "merge_requests": True, "board": False, "releases": True, "wiki": True, "actions": False, "tracker": None})

    def test_many_issues(self):
        r = self.w.create("x")["id"]
        ids = self.issues(r, MANY)
        self.call("bob", "PUT", f"{OURS}bob/x/board/cards/1", {"column": -1})
        columns = [c["id"] for c in self.board()["columns"]]
        self.sql(*(("INSERT INTO board_cards VALUES (?, ?, ?, 0)", ids[n], columns[n % 3], n * 10) for n in range(2, MANY - 999)))
        took = []
        for path in ["board", "board/unplaced?q=number+9", f"board/columns/{columns[0]}/cards?after=6000&limit=100"] * 5:
            began = time.monotonic()
            answer = self.call("bob", "GET", f"{OURS}bob/x/{path}")
            took.append(time.monotonic() - began)
            if path == "board":
                self.assertEqual([len(c["cards"]) for c in answer["columns"]], [30] * 3)
                self.assertTrue(all(c["more"] for c in answer["columns"]))
                self.assertEqual((sum(c["count"] for c in answer["columns"]), answer["unplaced"]), (MANY - 1000, 1000))
        began = time.monotonic()
        self.call("bob", "PUT", f"{OURS}bob/x/board/cards/9999", {"column": columns[1], "after": 4})
        write = time.monotonic() - began
        print(f"        {MANY} issues: the slowest answer took {max(took) * 1000:.0f} ms, a move {write * 1000:.0f} ms", flush=True)
        self.assertLess(max(took), 1)
        self.assertLess(write, 1)


class Rights(Case):
    OWN = [("GET", "board", None), ("GET", "board/unplaced", None), ("GET", "board/columns/{column}/cards", None), ("POST", "board/columns", {"name": "x"}),
           ("PUT", "board/columns", {"order": [1]}), ("PATCH", "board/columns/{column}", {"name": "x"}), ("DELETE", "board/columns/{column}", None),
           ("PUT", "board/cards/1", {"column": -1}), ("DELETE", "board/cards/1", None)]
    GITEA = [("GET", "projects", None), ("POST", "projects", {"title": "x"}), ("GET", "projects/{id}", None), ("PATCH", "projects/{id}", {"title": "x"}),
             ("DELETE", "projects/{id}", None), ("GET", "projects/{id}/columns", None), ("POST", "projects/{id}/columns", {"title": "x"}),
             ("POST", "projects/{id}/columns/move", {"column_ids": [1]}), ("GET", "projects/{id}/columns/{column}", None),
             ("PATCH", "projects/{id}/columns/{column}", {"title": "x"}), ("DELETE", "projects/{id}/columns/{column}", None),
             ("POST", "projects/{id}/columns/{column}/default", None), ("GET", "projects/{id}/columns/{column}/issues", None),
             ("POST", "projects/{id}/columns/{column}/issues/{issue}", None), ("DELETE", "projects/{id}/columns/{column}/issues/{issue}", None),
             ("POST", "projects/{id}/issues/{issue}/move", {"column_id": -1}), ("GET", "projects/{id}/workflows", None),
             ("POST", "projects/{id}/workflows", {"event": "item_closed"}), ("GET", "projects/{id}/workflows/1", None),
             ("PATCH", "projects/{id}/workflows/1", {}), ("DELETE", "projects/{id}/workflows/1", None)]

    def test_the_board_tells_nobody(self):
        """A private repository and one that does not exist: the same bytes, whoever asks and whatever the ids."""
        r = self.w.create("secret")["id"]
        ids = self.issues(r, 2)
        self.call("bob", "PUT", f"{OURS}bob/secret/board/cards/1", {"column": -1})
        column = self.board("bob/secret")["columns"][0]["id"]
        before = self.w.query("SELECT * FROM board_columns"), self.w.query("SELECT * FROM board_cards")
        for who in (None, "mallory", "erin"):
            for base, addresses in ((OURS, self.OWN), (THEIRS, self.GITEA)):
                for method, path, body in addresses:
                    path = path.format(id=r, column=column, issue=ids[1])
                    there = self.call(who, method, f"{base}bob/secret/{path}", body, 404)
                    missing = self.call(who, method, f"{base}bob/nothing/{path}", body, 404)
                    self.assertEqual(there, missing, (who, method, path))
                    self.assertNotIn(b"secret", there)
        self.assertEqual(before, (self.w.query("SELECT * FROM board_columns"), self.w.query("SELECT * FROM board_cards")))

        # Its ids say nothing either, to somebody with a repository of their own.
        mine = self.w.create("own", who="mallory")["id"]
        its = self.issues(mine, 1, owner="mallory")[1]
        own = f"{THEIRS}mallory/own/projects"
        for method, there, missing, body in [
            ("GET", f"{r}", "999999", None), ("GET", f"{r}/columns", "999999/columns", None), ("DELETE", f"{r}", "999999", None),
            ("GET", f"{mine}/columns/{column}", f"{mine}/columns/999999", None), ("PATCH", f"{mine}/columns/{column}", f"{mine}/columns/999999", {"title": "x"}),
            ("DELETE", f"{mine}/columns/{column}", f"{mine}/columns/999999", None), ("GET", f"{mine}/columns/{column}/issues", f"{mine}/columns/999999/issues", None),
            ("POST", f"{mine}/columns/{column}/default", f"{mine}/columns/999999/default", None),
            ("POST", f"{mine}/columns/{column}/issues/{its}", f"{mine}/columns/999999/issues/{its}", None),
            ("POST", f"{mine}/columns/-1/issues/{ids[1]}", f"{mine}/columns/-1/issues/999999", None),
            ("DELETE", f"{mine}/columns/-1/issues/{ids[1]}", f"{mine}/columns/-1/issues/999999", None),
            ("POST", f"{mine}/issues/{ids[1]}/move", f"{mine}/issues/999999/move", {"column_id": -1}),
        ]:
            self.assertEqual(self.call("mallory", method, f"{own}/{there}", body, 404), self.call("mallory", method, f"{own}/{missing}", body, 404), (method, there))
        for method, there, missing, body, status in [
            ("POST", f"{mine}/issues/{its}/move", f"{mine}/issues/{its}/move", (column, 999999), 409),
            ("POST", f"{mine}/columns/move", f"{mine}/columns/move", None, 409),
        ]:
            answers = [self.call("mallory", method, f"{own}/{there}", {"column_id": c} if body else {"column_ids": [c]}, status) for c in (column, 999999)]
            self.assertEqual(answers[0], answers[1])
        at = f"{OURS}mallory/own/board"
        self.assertEqual(self.call("mallory", "PUT", f"{at}/cards/1", {"column": column}, 409), self.call("mallory", "PUT", f"{at}/cards/1", {"column": 999999}, 409))
        self.assertEqual(self.call("mallory", "GET", f"{at}/columns/{column}/cards", None, 404), self.call("mallory", "GET", f"{at}/columns/999999/cards", None, 404))
        self.assertEqual(self.call("mallory", "GET", f"{at}/columns/-1/cards?after=2", None, 409), self.call("mallory", "GET", f"{at}/columns/-1/cards?after=77", None, 409))
        self.assertEqual(before[1], self.w.query("SELECT * FROM board_cards"))

    def test_readers_look_and_writers_move(self):
        r = self.w.create("x")["id"]
        ids = self.issues(r, 1)
        for who, permission in (("dave", "read"), ("erin", "write")):
            self.w.ask("bob", "PUT", f"repos/bob/x/collaborators/{who}", {"permission": permission}, 204)
        self.call("erin", "PUT", f"{OURS}bob/x/board/cards/1", {"column": -1})
        columns = [c["id"] for c in self.board()["columns"]]
        self.assertFalse(self.board(who="dave")["editable"])
        self.assertTrue(self.board(who="erin")["editable"])
        for base, addresses in ((OURS, self.OWN), (THEIRS, self.GITEA)):
            for method, path, body in addresses:
                if method != "GET":
                    self.call("dave", method, f"{base}bob/x/{path.format(id=r, column=columns[0], issue=ids[1])}", body, 403)
        self.assertEqual(self.cards(columns[0]), [1])

    def test_switched_off(self):
        r = self.w.create("x")["id"]
        ids = self.issues(r, 3, merges=(3,))
        for n in (1, 2, 3):
            self.call("bob", "PUT", f"{OURS}bob/x/board/cards/{n}", {"column": -1})
        column = self.board()["columns"][0]["id"]
        self.sql(("INSERT INTO repository_settings (repository_id, has_merge_requests) VALUES (?, 0)", r), ("UPDATE issues SET deleted_at = 1, purge_after = 2 WHERE number = 2",))
        answer = self.board()["columns"][0]
        self.assertEqual((answer["count"], [c["number"] for c in answer["cards"]]), (1, [1]))
        self.assertEqual([i["number"] for i in self.call("bob", "GET", f"{THEIRS}bob/x/projects/{r}/columns/{column}/issues")], [1])
        self.assertEqual(self.call("bob", "GET", f"{THEIRS}bob/x/projects/{r}")["num_issues"], 1)
        for n in (2, 3):
            self.call("bob", "PUT", f"{OURS}bob/x/board/cards/{n}", {"column": -1}, 404)
        # Their cards are kept, also when the column goes.
        self.call("bob", "DELETE", f"{OURS}bob/x/board/cards/1", None, 204)
        self.call("bob", "DELETE", f"{OURS}bob/x/board/columns/{column}", None, 204)
        self.assertEqual(self.w.query("SELECT issue_id FROM board_cards ORDER BY place"), [(ids[2],), (ids[3],)])
        self.sql(("UPDATE repository_settings SET has_board = 0",))
        for base, addresses in ((OURS, self.OWN), (THEIRS, self.GITEA)):
            for method, path, body in addresses:
                self.call("bob", method, f"{base}bob/x/{path.format(id=r, column=-1, issue=ids[1])}", body, 404)


class Projects(Case):
    """Gitea's addresses for the same board. The names and types of the fields are those of its description."""

    PROJECT = {"id": int, "title": str, "description": str, "owner_id": int, "repo_id": int, "creator_id": int, "state": str, "is_closed": bool,
               "template_type": str, "card_type": str, "type": str, "num_issues": int, "num_open_issues": int, "num_closed_issues": int, "created_at": str,
               "html_url": str, "creator": type(None), "updated_at": type(None), "closed_at": type(None)}
    COLUMN = {"id": int, "title": str, "default": bool, "sorting": int, "color": str, "project_id": int, "creator": type(None), "created_at": str,
              "updated_at": type(None)}

    def shape(self, value, shape):
        self.assertEqual({k: type(v) for k, v in value.items()}, shape)

    def test_one_project(self):
        r = self.w.create("x")["id"]
        ids = self.issues(r, 6, merges=(6,))
        at = f"{THEIRS}bob/x/projects"
        [project] = self.call("bob", "GET", at)
        self.shape(project, self.PROJECT)
        self.assertEqual((project["id"], project["repo_id"], project["title"], project["state"], project["type"]), (r, r, "Board", "open", "repository"))
        self.assertTrue(project["html_url"].endswith("/bob/x/board"))
        self.assertEqual(self.headers["X-Total-Count"], "1")
        self.assertEqual(self.call("bob", "GET", f"{at}?state=closed"), [])
        self.assertEqual(len(self.call("bob", "GET", f"{at}?state=all")), 1)
        self.assertEqual(self.call("bob", "GET", f"{at}?page=2"), [])
        self.assertEqual(self.call("bob", "GET", f"{at}/{r}"), project)
        for method, path, body in [("POST", at, {"title": "Another"}), ("DELETE", f"{at}/{r}", None), ("PATCH", f"{at}/{r}", {"state": "closed"}),
                                   ("PATCH", f"{at}/{r}", {"title": "Other"})]:
            self.refused("bob", method, path, body, 409, "one-board")
        self.assertEqual(self.call("bob", "PATCH", f"{at}/{r}", {"title": "Board", "state": "open"}), project)
        self.assertEqual(self.call("bob", "GET", f"{at}/{r}/workflows"), [])
        self.refused("bob", "POST", f"{at}/{r}/workflows", {"event": "item_closed"}, 409, "no-project-workflows")
        self.refused("bob", "DELETE", f"{at}/{r}/workflows/1", None, 409, "no-project-workflows")
        self.call("bob", "GET", f"{at}/{r}/workflows/1", None, 404)

        at = f"{at}/{r}"
        columns = self.call("bob", "GET", f"{at}/columns")
        for c in columns:
            self.shape(c, self.COLUMN)
        self.assertEqual([(c["title"], c["default"], c["sorting"]) for c in columns], [("To do", True, 0), ("In progress", False, 1), ("Done", False, 2)])
        made = self.call("bob", "POST", f"{at}/columns", {"title": "Review", "color": "#1D76DB"}, 201)
        self.shape(made, self.COLUMN)
        self.assertEqual((made["title"], made["color"], made["sorting"], made["default"]), ("Review", "#1d76db", 3, False))
        self.assertEqual(self.call("bob", "GET", f"{at}/columns/{made['id']}"), made)
        # A client that knows the columns from before the first change.
        self.assertEqual(self.call("bob", "GET", f"{at}/columns/-3")["title"], "Done")
        self.call("bob", "POST", f"{at}/columns/-2/issues/{ids[1]}", None, 201)
        changed = self.call("bob", "PATCH", f"{at}/columns/{made['id']}", {"title": "Checking", "sorting": 1})
        self.assertEqual((changed["title"], changed["sorting"], changed["color"]), ("Checking", 1, "#1d76db"))
        self.call("bob", "PATCH", f"{at}/columns/{made['id']}", {"sorting": 128}, 422)
        self.call("bob", "POST", f"{at}/columns/{made['id']}/default", None, 204)
        columns = self.call("bob", "GET", f"{at}/columns")
        self.assertEqual([c["title"] for c in columns], ["Checking", "To do", "In progress", "Done"])
        self.assertEqual([c["default"] for c in columns], [True, False, False, False])
        by = {c["title"]: c["id"] for c in columns}
        order = [by[n] for n in ("To do", "In progress", "Checking", "Done")]
        self.call("bob", "POST", f"{at}/columns/move", {"column_ids": order}, 204)
        self.call("bob", "POST", f"{at}/columns/move", {"column_ids": order[1:]}, 409)
        self.assertEqual([c["id"] for c in self.call("bob", "GET", f"{at}/columns")], order)
        self.assertEqual([c["id"] for c in self.call("bob", "GET", f"{at}/columns?limit=3&page=2")], order[3:])

        # Issues have their id here. Both doors show the same.
        for n in (2, 3, 4):
            self.call("bob", "POST", f"{at}/columns/{by['To do']}/issues/{ids[n]}", None, 201)
        numbers = lambda name: [i["number"] for i in self.call("bob", "GET", f"{at}/columns/{by[name]}/issues")]
        self.assertEqual(numbers("To do"), [2, 3, 4])
        for sorting, want in [(0, [4, 2, 3]), (1, [2, 4, 3]), (-5, [4, 2, 3]), (None, [2, 3, 4]), (99, [2, 3, 4]), (1 << 62, [2, 3, 4])]:
            self.call("bob", "POST", f"{at}/issues/{ids[4]}/move", {"column_id": by["To do"], **({} if sorting is None else {"sorting": sorting})}, 204)
            self.assertEqual(numbers("To do"), want, sorting)
            self.assertEqual(self.cards(by["To do"]), want)
        self.assertEqual(self.headers["Content-Type"], "application/json")
        page = self.call("bob", "GET", f"{at}/columns/{by['To do']}/issues?limit=2&page=2")
        self.assertEqual(([i["id"] for i in page], self.headers["X-Total-Count"]), ([ids[4]], "3"))
        self.call("bob", "POST", f"{at}/issues/{ids[2]}/move", {"column_id": by["Done"]}, 204)
        self.call("bob", "POST", f"{at}/columns/{by['Done']}/issues/{ids[6]}", None, 201)
        self.assertEqual([i["state"] for i in self.call("bob", "GET", f"{at}/columns/{by['Done']}/issues")], ["closed", "open"])
        project = self.call("bob", "GET", at)
        self.assertEqual((project["num_issues"], project["num_open_issues"], project["num_closed_issues"]), (5, 4, 1))
        # Only from the column that it is in.
        self.call("bob", "DELETE", f"{at}/columns/{by['Done']}/issues/{ids[3]}", None, 404)
        self.call("bob", "DELETE", f"{at}/columns/{by['To do']}/issues/{ids[3]}", None, 204)
        self.assertEqual(numbers("To do"), [4])
        self.refused("bob", "DELETE", f"{at}/columns/{by['To do']}", None, 409, "cards-need-column")
        self.call("bob", "DELETE", f"{at}/columns/{by['Checking']}", None, 204)

    def test_owners_have_none(self):
        self.w.ask("bob", "POST", "orgs", {"username": "acme"}, 201)
        self.w.ask("bob", "POST", "orgs", {"username": "hidden", "visibility": "private"}, 201)
        for who, path in [("bob", "orgs/acme"), (None, "orgs/acme"), ("bob", "orgs/hidden"), ("bob", "user"), ("mallory", "users/bob"), (None, "users/bob")]:
            self.assertEqual(self.call(who, "GET", f"/api/v1/{path}/projects"), [])
        self.call(None, "GET", "/api/v1/user/projects", None, 401)
        for path in ("orgs/{}/projects", "users/{}/projects"):
            self.assertEqual(self.call("mallory", "GET", "/api/v1/" + path.format("hidden"), None, 404), self.call("mallory", "GET", "/api/v1/" + path.format("nobody"), None, 404))


class Moves(Case):
    def test_order(self):
        """One client after another, with neighbours that are right, old, elsewhere, missing or the card itself."""
        choose = random.Random(SEED)
        r = self.w.create("x")["id"]
        self.issues(r, 30)
        at = f"{OURS}bob/x/board"
        self.call("bob", "PATCH", f"{at}/columns/-3", {"done": False})
        columns = {c["id"]: [] for c in self.board()["columns"]}
        seen = collections.Counter()
        for step in range(700):
            number = choose.randrange(1, 31)
            if choose.random() < 0.03:
                self.call("bob", "DELETE", f"{at}/cards/{number}", None, 204)
                for cards in columns.values():
                    if number in cards:
                        cards.remove(number)
                continue
            to = choose.choice(list(columns))
            pair = [choose.choice([None, choose.randrange(1, 40), choose.choice(columns[to] or [None])]) for _ in range(2)]
            if step > 500:
                # Always into the same gap, until there is no room.
                to = list(columns)[0]
                number = choose.choice([n for n in range(1, 31) if n != 1])
                pair = [1, None]
                if 1 not in columns[to]:
                    number, pair = 1, [None, None]
            after, before = pair
            answer = self.call("bob", "PUT", f"{at}/cards/{number}", {"column": to, "after": after, "before": before})
            moved(columns, number, to, after if after != number else None, before if before != number else None)
            here = columns[to].index(number)
            want = {"number": number, "column": to, "state": "open", "after": columns[to][here - 1] if here else None,
                    "before": columns[to][here + 1] if here + 1 < len(columns[to]) else None}
            self.assertEqual(answer, want, f"seed {SEED}, step {step}")
            seen["moves"] += 1
        self.assertEqual(self.whole(), columns, f"seed {SEED}")
        self.assertEqual(self.in_database(r), columns, f"seed {SEED}")
        # One card into a gap without room.
        rows = self.w.query("SELECT issue_id, ROW_NUMBER() OVER (PARTITION BY column_id ORDER BY place) FROM board_cards")
        self.sql(("UPDATE board_cards SET place = -place",), *(("UPDATE board_cards SET place = ? WHERE issue_id = ?", place, issue) for issue, place in rows))
        self.assertEqual(self.in_database(r), columns)
        full = max(columns, key=lambda c: len(columns[c]))
        number, after = columns[full][-1], columns[full][0]
        self.call("bob", "PUT", f"{at}/cards/{number}", {"column": full, "after": after})
        moved(columns, number, full, after, None)
        self.assertEqual(self.in_database(r), columns)
        self.assertGreater(self.w.query("SELECT MIN(place) FROM board_cards WHERE column_id = ?", full)[0][0], 1000, "the column was not numbered anew")
        print(f"        seed {SEED}: {dict(seen)}", flush=True)

    def test_many_at_once_with_kills(self):
        """Each client owns some cards, so that it knows what has to be there: what was acknowledged last, or what
        it asked for when the server died."""
        choose = random.Random(SEED)
        r = self.w.create("x")["id"]
        clients, each = 8, 6
        self.issues(r, clients * each)
        self.call("bob", "PATCH", f"{OURS}bob/x/board/columns/-3", {"done": False})
        columns = [c["id"] for c in self.board()["columns"]]
        may, failed, seen = {n: {None} for n in range(1, clients * each + 1)}, [], collections.Counter()
        token = {"Authorization": "token " + self.w.tokens["bob"]}

        def work(mine, address, seed):
            random_ = random.Random(seed)
            link = http.client.HTTPConnection(address, timeout=30)
            while True:
                number = random_.choice(mine)
                to = random_.choice([*columns, *columns, *columns, None])
                others = [random_.choice([None, random_.randrange(1, clients * each + 1)]) for _ in range(2)]
                may[number].add(to)
                try:
                    if to is None:
                        link.request("DELETE", f"{OURS}bob/x/board/cards/{number}", headers=token)
                    elif random_.random() < 0.2:
                        link.request("POST", f"{THEIRS}bob/x/projects/{r}/issues/{ids[number]}/move",
                                     json.dumps({"column_id": to, "sorting": random_.randrange(-1, 20)}), token)
                    else:
                        link.request("PUT", f"{OURS}bob/x/board/cards/{number}", json.dumps({"column": to, "after": others[0], "before": others[1]}), token)
                    answer = link.getresponse()
                    text = answer.read()
                except (OSError, http.client.HTTPException):
                    return  # The server is dead. Both are possible.
                if answer.status == 503:
                    seen["busy"] += 1
                    return
                if answer.status not in (200, 204):
                    failed.append((answer.status, text[:300]))
                    return
                may[number].intersection_update({to})
                seen["acknowledged"] += 1

        ids = dict(self.w.query("SELECT number, id FROM issues WHERE repository_id = ?", r))
        end = time.monotonic() + SECONDS
        while time.monotonic() < end or seen["acknowledged"] <= 100:
            self.assertLess(time.monotonic(), end + 60, seen)
            with concurrent.futures.ThreadPoolExecutor(clients) as pool:
                people = [pool.submit(work, [n for n in may if n % clients == i], self.w.server.address, choose.random()) for i in range(clients)]
                time.sleep(choose.uniform(0.1, 1.2))
                self.w.server.kill()
                for p in people:
                    p.result(timeout=60)
            self.w.server.process.wait()
            self.assertEqual(failed, [], f"seed {SEED}")
            there = self.in_database(r)
            numbers = [n for cards in there.values() for n in cards]
            self.assertEqual(len(numbers), len(set(numbers)), f"seed {SEED}: a card is there twice")
            for number, places in may.items():
                now = next((c for c, cards in there.items() if number in cards), None)
                self.assertIn(now, places, f"seed {SEED}: card {number}")
                seen["open"] += len(places) > 1
                may[number] = {now}
            self.assertEqual(self.w.query("PRAGMA integrity_check"), [("ok",)])
            self.w.start()
            self.assertEqual(self.whole(), there, f"seed {SEED}: the order differs from the table")
            answer = self.board()
            self.assertEqual((sum(c["count"] for c in answer["columns"]), answer["unplaced"]), (len(numbers), clients * each - len(numbers)))
            seen["kills"] += 1
        self.assertGreater(seen["acknowledged"], 100)
        print(f"        seed {SEED}: {dict(seen)}", flush=True)


if __name__ == "__main__":
    accounts.main("__main__")
