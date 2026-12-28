#!/usr/bin/env python3
"""Issues, labels, milestones and the settings of a repository from outside: every answer compared with the
published descriptions of Forgejo's and Gitea's API, several people at once, `kill -9`, and Forgejo's `fj`.

    tests/issues/run.py [binary] [name...]    the tests whose name contains one of the names

BLOOD_SOURCE_TEST_SECONDS    how long the server is killed again and again, 20 by default
BLOOD_SOURCE_TEST_SEED       repeat the choices of an earlier run. Its timing cannot be repeated

The shapes are in tests/repos/shapes.json. Python's standard library only.
"""

import concurrent.futures
import http.client
import json
import os
import random
import re
import signal
import sqlite3
import statistics
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from repos import run as repos  # noqa: E402

SECONDS = float(os.environ.get("BLOOD_SOURCE_TEST_SECONDS", "20"))
SEED = int(os.environ.get("BLOOD_SOURCE_TEST_SEED", random.randrange(1 << 32)))
OWN = "/api/blood-source/v1/repos/bob/tool"
ONE = "repos/bob/tool"
HOUR = 3_600_000


class Case(repos.Case):
    def own(self, who, method, path, body=None, want=200):
        """The JSON of an answer at an address that only we have."""
        status, text, self.headers = self.raw(who, method, OWN + path, body)
        self.assertEqual(status, want, text[:300])
        return json.loads(text)

    def open(self, title, who="bob", repo=ONE, **more):
        return self.ask(who, "POST", f"{repo}/issues", {"title": title, **more}, 201, "Issue")

    def numbers(self, who, query="", repo=ONE):
        """Which issues a list has, and that its header counts them."""
        found = self.ask(who, "GET", f"{repo}/issues{query}", shape=["Issue"])
        self.assertEqual(self.headers["X-Total-Count"], str(len(found)))
        return [i["number"] for i in found]

    def database(self):
        link = sqlite3.connect(self.data / "blood-source.db", timeout=20, isolation_level=None)
        self.addCleanup(link.close)
        link.execute("PRAGMA foreign_keys = ON")
        return link


class Issues(Case):
    def setUp(self):
        super().setUp()
        self.create()
        self.ask("bob", "PUT", f"{ONE}/collaborators/erin", {"permission": "write"}, 204)

    def test_an_issue_has_the_fields_of_both(self):
        label = self.ask("bob", "POST", f"{ONE}/labels", {"name": "kind/bug", "color": "#EE0701", "exclusive": True, "description": "It breaks"}, 201, "Label")
        self.assertEqual((label["color"], label["exclusive"], label["is_archived"]), ("ee0701", True, False))
        site = f"http://{self.server.address}"
        self.assertEqual(label["url"], f"{site}/api/v1/{ONE}/labels/{label['id']}")
        mile = self.ask("bob", "POST", f"{ONE}/milestones", {"title": "1.0", "due_on": "2030-05-06T07:08:09+09:00"}, 201, "Milestone")
        self.assertEqual((mile["state"], mile["due_on"]), ("open", "2030-05-06T23:59:59Z"))
        i = self.open("It breaks", body="When I press **here**.", labels=[label["id"]], milestone=mile["id"], assignees=["erin"], due_date="2030-01-02T00:00:00Z")
        self.assertEqual((i["number"], i["state"], i["url"], i["html_url"]), (1, "open", f"{site}/api/v1/{ONE}/issues/1", f"{site}/bob/tool/issues/1"))
        self.assertEqual((i["assignee"]["login"], i["assignees"][0]["login"], i["due_date"], i["milestone"]["open_issues"]), ("erin", "erin", "2030-01-02T23:59:59Z", 1))
        self.assertEqual(i["repository"]["full_name"], "bob/tool")
        # What there is not.
        self.assertEqual([i[k] for k in ("content_version", "projects", "time_estimate", "original_author", "original_author_id", "assets", "ref", "pin_order")], [1, [], 0, "", 0, [], "", 0])
        self.assertEqual((i["pull_request"], i["closed_at"], self.open("Bare")["assignees"]), (None, None, None))

        for body, code in [({}, "title-missing"), ({"title": "x", "milestone": 99}, "no-such-milestone"), ({"title": "x", "labels": [99]}, "no-such-label"),
                           ({"title": "x", "assignee": "carol"}, "not-assignable"), ({"title": "x", "due_date": "soon"}, "bad-date"), ({"title": "x", "labels": "bug"}, "bad-field"),
                           ({"title": "x", "ref": "main"}, "not-possible-yet"), ({"title": "x", "projects": [1]}, "not-possible-yet")]:
            self.assertEqual(self.ask("bob", "POST", f"{ONE}/issues", body, 422)["code"], code)
        self.ask("bob", "POST", f"{ONE}/issues", {"title": "x", "body": "y" * 70_000}, 422)
        self.assertEqual(self.raw("bob", "POST", f"/api/v1/{ONE}/issues", {"title": "x", "body": "y" * 600_000})[0], 413)
        # A text in which JSON has to escape each byte still fits.
        self.assertEqual(self.open("long", body="\x01" * 65_536)["number"], 3)

    def test_changing_with_the_bodies_of_both(self):
        self.open("first", body="one")
        path = f"{ONE}/issues/1"
        changed = self.ask("bob", "PATCH", path, {"title": "second", "content_version": 1}, 201, "Issue")
        self.assertEqual((changed["title"], changed["content_version"]), ("second", 2))
        self.assertEqual(self.ask("erin", "PATCH", path, {"title": "third", "state": "closed", "content_version": 1}, 409)["code"], "outdated")
        self.assertEqual(self.ask("bob", "GET", path), changed)
        closed = self.ask("bob", "PATCH", path, {"state": "closed", "assignees": ["bob", "erin"], "due_date": "2031-01-01T00:00:00Z"}, 201, "Issue")
        self.assertEqual((closed["state"], len(closed["assignees"]), closed["content_version"]), ("closed", 2, 2))
        again = self.ask("bob", "PATCH", path, {"state": "open", "assignees": [], "unset_due_date": True}, 201, "Issue")
        self.assertEqual((again["state"], again["assignees"], again["due_date"], again["closed_at"]), ("open", None, None, None))
        self.assertEqual(self.ask("bob", "PATCH", path, {"state": "gone"}, 422)["code"], "bad-issue-state")
        self.assertEqual(self.ask("bob", "PATCH", path, {"updated_at": "2020-01-01T00:00:00Z"}, 422)["code"], "not-possible-yet")
        self.ask("dave", "PATCH", path, {"title": "mine"}, 403)

        # Gitea's addresses for assignees.
        self.assertEqual(self.ask("bob", "POST", f"{path}/assignees", {"assignees": ["erin"]}, 201, "Issue")["assignee"]["login"], "erin")
        self.ask("bob", "GET", f"{path}/assignees/erin", want=204)
        self.ask("bob", "GET", f"{path}/assignees/carol", want=404)
        self.assertIsNone(self.ask("bob", "DELETE", f"{path}/assignees", {"assignees": ["erin"]}, 200, "Issue")["assignees"])
        self.assertEqual(self.ask("bob", "POST", f"{path}/deadline", {"due_date": "2032-02-03T10:00:00Z"}, 201, "IssueDeadline"), {"due_date": "2032-02-03T23:59:59Z"})
        self.assertEqual(self.ask("bob", "POST", f"{path}/deadline", {"due_date": None}, 201), {"due_date": None})

        # Forgejo and Gitea have different names for the reason.
        for body in ({"reason": "loud"}, {"lock_reason": "loud"}, None):
            self.ask("bob", "PUT", f"{path}/lock", body, 204)
            self.assertEqual(self.own("bob", "GET", "/issues/1")["lock_reason"], "loud" if body else "")
            self.ask("bob", "PUT", f"{path}/lock", body, 409)
            self.ask("dave", "POST", f"{path}/comments", {"body": "but"}, 403)
            self.ask("bob", "DELETE", f"{path}/lock", want=204)

        self.ask("bob", "POST", f"{path}/pin", want=204)
        self.assertEqual([i["pin_order"] for i in self.ask(None, "GET", f"{ONE}/issues/pinned", shape=["Issue"])], [1])
        self.assertEqual(self.ask(None, "GET", f"{ONE}/new_pin_allowed", shape="NewIssuePinsAllowed"), {"issues": True, "pull_requests": True})
        self.ask("bob", "PATCH", f"{path}/pin/1", want=204)
        self.ask("bob", "DELETE", f"{path}/pin", want=204)

    def test_labels_on_an_issue(self):
        self.open("one")
        path = f"{ONE}/issues/1/labels"
        ids = [self.ask("bob", "POST", f"{ONE}/labels", {"name": n, "color": "00f", "exclusive": "/" in n}, 201)["id"] for n in ("bug", "size/s", "size/m", "ä/b,c")]
        names = lambda answer: [one["name"] for one in answer]
        self.assertEqual(names(self.ask("bob", "POST", path, {"labels": [ids[0], "size/s"]}, 200, ["Label"])), ["bug", "size/s"])
        self.assertEqual(names(self.ask("bob", "POST", path, {"labels": [ids[2]]})), ["bug", "size/m"])
        self.ask("bob", "DELETE", f"{path}/{ids[0]}", want=204)
        self.ask("bob", "DELETE", f"{path}/size%2Fm", want=204)
        self.assertEqual(self.ask("bob", "GET", path, shape=["Label"]), [])
        self.assertEqual(names(self.ask("bob", "PUT", path, {"labels": [ids[3], ids[0]]})), ["bug", "ä/b,c"])
        self.ask("bob", "DELETE", f"{path}/%C3%A4%2Fb,c", want=204)
        self.ask("bob", "DELETE", path, want=204)
        self.assertEqual(self.ask("bob", "PUT", path, {"labels": [{}]}, 422)["code"], "bad-field")
        self.assertEqual(self.ask("bob", "POST", f"{ONE}/labels", {"name": "BUG", "color": "000000"}, 422)["code"], "name-taken")
        changed = self.ask("bob", "PATCH", f"{ONE}/labels/{ids[0]}", {"is_archived": True}, 200, "Label")
        self.assertEqual((changed["is_archived"], changed["name"]), (True, "bug"))
        self.assertEqual(self.ask("bob", "POST", path, {"labels": [ids[0]]}, 422)["code"], "label-archived")
        self.ask("bob", "DELETE", f"{ONE}/labels/{ids[0]}", want=204)
        self.ask("bob", "GET", f"{ONE}/labels/{ids[0]}", want=404)
        self.assertEqual(names(self.ask(None, "GET", f"{ONE}/labels?limit=2&page=2", shape=["Label"])), ["ä/b,c"])
        self.assertEqual(self.headers["X-Total-Count"], "3")

        self.ask("bob", "POST", "orgs", {"username": "acme"}, 201)
        shared = self.ask("bob", "POST", "orgs/acme/labels", {"name": "wide", "color": "123456"}, 201, "Label")
        self.assertEqual(shared["url"], f"http://{self.server.address}/api/v1/orgs/acme/labels/{shared['id']}")
        self.ask("bob", "POST", "orgs/acme/repos", {"name": "engine", "private": False}, 201)
        self.assertEqual(self.open("x", repo="repos/acme/engine", labels=[shared["id"]])["labels"], [shared])
        self.ask("carol", "POST", "orgs/acme/labels", {"name": "x", "color": "123456"}, 403)
        self.assertEqual(self.ask(None, "GET", "orgs/acme/labels", shape=["Label"]), [shared])

    def test_comments_reactions_and_the_timeline(self):
        self.open("one", body="hello")
        path = f"{ONE}/issues/1"
        c = self.ask("dave", "POST", f"{path}/comments", {"body": "I have it too"}, 201, "Comment")
        site = f"http://{self.server.address}/bob/tool/issues/1"
        self.assertEqual((c["html_url"], c["issue_url"], c["pull_request_url"], c["original_author"]), (f"{site}#issuecomment-{c['id']}", site, "", ""))
        one = f"{ONE}/issues/comments/{c['id']}"
        self.assertEqual(self.ask(None, "GET", one, shape="Comment"), c)
        self.assertEqual(self.ask("dave", "PATCH", one, {"body": "Me too"}, 200, "Comment")["body"], "Me too")
        self.ask("carol", "PATCH", one, {"body": "x"}, 403)
        self.ask("dave", "POST", f"{path}/comments", {"body": " "}, 422)
        for n in range(3):
            self.ask("bob", "POST", f"{path}/comments", {"body": f"{n}"}, 201)
        self.assertEqual([x["body"] for x in self.ask(None, "GET", f"{path}/comments", shape=["Comment"])], ["Me too", "0", "1", "2"])
        self.assertEqual(self.headers["X-Total-Count"], "4")
        self.assertEqual([x["body"] for x in self.ask(None, "GET", f"{ONE}/issues/comments?limit=3&page=2", shape=["Comment"])], ["2"])
        self.assertEqual(self.ask(None, "GET", f"{path}/comments?since=2999-01-01T00:00:00Z"), [])
        self.ask(None, "GET", f"{path}/comments?since=yesterday", want=422)
        self.assertEqual(self.ask(None, "GET", path)["comments"], 4)

        for where in (path, one):
            self.assertEqual(self.ask("erin", "POST", f"{where}/reactions", {"content": "+1"}, 201, "Reaction")["user"]["login"], "erin")
            self.ask("erin", "POST", f"{where}/reactions", {"content": "+1"}, 200, "Reaction")
            self.ask("erin", "POST", f"{where}/reactions", {"content": "poop"}, 403)
            self.assertEqual(len(self.ask(None, "GET", f"{where}/reactions", shape=["Reaction"])), 1)
            self.ask("erin", "DELETE", f"{where}/reactions", {"content": "+1"}, 200)
            self.assertEqual(self.ask(None, "GET", f"{where}/reactions"), [])

        # Deleted, found again, and what it said before.
        self.ask("dave", "DELETE", one, want=204)
        self.ask("dave", "GET", one, want=404)
        gone = self.own("dave", "GET", "/issues/1/deleted-comments")
        self.assertEqual(([g["comment"]["id"] for g in gone], gone[0]["purge_after"] is not None), ([c["id"]], True))
        self.assertEqual(self.own("dave", "POST", f"/issues/comments/{c['id']}/undelete")["comment"]["body"], "Me too")
        self.assertEqual([r["body"] for r in self.own(None, "GET", f"/issues/comments/{c['id']}/revisions")], ["I have it too"])
        self.own("bob", "PATCH", f"/issues/comments/{c['id']}", {"body": "x", "content_version": 1}, 409)

        label = self.ask("bob", "POST", f"{ONE}/labels", {"name": "bug", "color": "ee0701"}, 201)
        mile = self.ask("bob", "POST", f"{ONE}/milestones", {"title": "1.0"}, 201)
        self.ask("bob", "PATCH", path, {"title": "two", "milestone": mile["id"], "assignee": "erin", "due_date": "2030-01-02T00:00:00Z"}, 201)
        self.ask("bob", "POST", f"{path}/labels", {"labels": [label["id"]]})
        self.ask("bob", "DELETE", f"{path}/labels", want=204)
        self.ask("bob", "PATCH", path, {"state": "closed"}, 201)
        all = self.ask(None, "GET", f"{path}/timeline", shape=["TimelineComment"])
        kinds = [e["type"] for e in all]
        self.assertEqual(kinds, ["comment"] * 4 + ["change_title", "milestone", "added_deadline", "assignees", "label", "label", "close"])
        self.assertEqual((all[4]["old_title"], all[4]["new_title"], all[5]["milestone"]["title"], all[6]["body"]), ("one", "two", "1.0", "2030-01-02"))
        self.assertEqual((all[7]["assignee"]["login"], all[8]["label"]["name"], all[8]["body"], all[9]["body"]), ("erin", "bug", "1", ""))
        self.assertEqual([e["type"] for e in self.ask(None, "GET", f"{path}/timeline?limit=2&page=6")], ["close"])
        self.assertEqual(self.headers["X-Total-Count"], "11")

    def test_deleting_keeps_it_for_a_while(self):
        self.open("precious", body="words")
        self.ask("erin", "DELETE", f"{ONE}/issues/1", want=403)
        self.ask("bob", "DELETE", f"{ONE}/issues/1", want=204)
        self.ask("bob", "GET", f"{ONE}/issues/1", want=404)
        self.assertEqual(self.numbers("bob"), [])
        self.own("erin", "GET", "/deleted-issues", want=403)
        self.assertEqual([i["issue"]["title"] for i in self.own("bob", "GET", "/deleted-issues")], ["precious"])
        self.assertEqual(self.own("bob", "POST", "/issues/1/undelete")["issue"]["body"], "words")
        self.assertEqual(self.numbers("bob"), [1])
        self.own("bob", "PATCH", "/issues/1", {"state": "closed", "close_reason": "not-planned"})
        self.assertEqual((self.own(None, "GET", "/issues/1")["close_reason"], self.own(None, "GET", "/issues/1")["closed_by"]["login"]), ("not-planned", "bob"))
        self.assertEqual(self.open("next")["number"], 2)

    def test_milestones(self):
        a = self.ask("bob", "POST", f"{ONE}/milestones", {"title": "later", "description": "x", "state": "closed"}, 201, "Milestone")
        self.ask("bob", "POST", f"{ONE}/milestones", {"title": "2.0", "due_on": "2030-01-01T00:00:00Z"}, 201)
        # Without a state all of them, as Forgejo does and fj expects.
        self.assertEqual([m["title"] for m in self.ask(None, "GET", f"{ONE}/milestones", shape=["Milestone"])], ["2.0", "later"])
        self.assertEqual([m["title"] for m in self.ask(None, "GET", f"{ONE}/milestones?state=open")], ["2.0"])
        self.assertEqual([m["title"] for m in self.ask(None, "GET", f"{ONE}/milestones?state=all&name=LAT")], ["later"])
        self.assertEqual(self.ask(None, "GET", f"{ONE}/milestones/later", shape="Milestone")["id"], a["id"])
        self.assertEqual(self.ask("bob", "PATCH", f"{ONE}/milestones/{a['id']}", {"state": "open"}, 200, "Milestone")["description"], "x")
        self.assertEqual(self.ask("bob", "PATCH", f"{ONE}/milestones/{a['id']}", {"title": ""})["title"], "later")
        self.ask("bob", "POST", f"{ONE}/milestones", {}, 422)
        self.open("in it", milestone=a["id"])
        self.ask("bob", "DELETE", f"{ONE}/milestones/later", want=204)
        self.assertIsNone(self.ask(None, "GET", f"{ONE}/issues/1")["milestone"])

    def test_what_command_lines_leave_empty(self):
        """gt sends every field, and an empty one means that nobody gave it."""
        self.open("Kept", assignees=["bob"])
        self.assertEqual(self.ask("bob", "PATCH", f"{ONE}/issues/1", {"title": "", "body": "new"}, 201)["title"], "Kept")
        self.assertIsNone(self.ask("bob", "PATCH", f"{ONE}/issues/1", {"assignee": ""}, 201)["assignees"])
        self.assertEqual([i["number"] for i in self.ask(None, "GET", f"{ONE}/issues?type=all")], [1])
        self.ask(None, "GET", f"{ONE}/issues?type=some", want=422)

    def test_lists_and_their_pages(self):
        for n in range(1, 6):
            self.open(f"number {n}", body="needle" if n == 2 else "")
        self.ask("bob", "PATCH", f"{ONE}/issues/3", {"state": "closed"}, 201)
        self.ask("bob", "POST", f"{ONE}/issues/4/comments", {"body": "a needle, @erin"}, 201)
        self.assertEqual(self.numbers(None), [5, 4, 2, 1])
        self.assertEqual((self.numbers(None, "?state=closed"), self.numbers(None, "?state=all&sort=oldest")), ([3], [1, 2, 3, 4, 5]))
        self.assertEqual((self.numbers(None, "?q=NEEDLE"), self.numbers(None, "?mentioned_by=erin"), self.numbers(None, "?type=pulls")), ([4, 2], [4], []))
        self.assertEqual((self.numbers(None, "?created_by=bob&type=issues"), self.numbers(None, "?created_by=erin")), ([5, 4, 2, 1], []))
        self.assertEqual(self.numbers(None, "?since=2000-01-01T00:00:00+02:00&before=2000-01-02T00:00:00Z"), [])
        for query, want in [("?created_by=nobody", 404), ("?type=x", 422), ("?sort=x", 422), ("?before=x", 422)]:
            self.ask(None, "GET", f"{ONE}/issues{query}", want=want)
        self.assertEqual([i["number"] for i in self.ask(None, "GET", f"{ONE}/issues?q=number&limit=2&page=2")], [2, 1])
        self.assertEqual(self.headers["X-Total-Count"], "4")
        site = f"http://{self.server.address}/api/v1/{ONE}/issues?q=number&limit=2&page=1"
        self.assertEqual(self.headers["Link"], f'<{site}>; rel="first",<{site}>; rel="prev"')

        everywhere = lambda who, query: [i["title"] for i in self.ask(who, "GET", f"repos/issues/search?{query}", shape=["Issue"])]
        self.assertEqual(everywhere(None, "q=needle"), ["number 4", "number 2"])
        self.assertEqual((everywhere("erin", "mentioned=true"), everywhere("bob", "created=true&state=closed"), everywhere("bob", "assigned=true")), (["number 4"], ["number 3"], []))
        self.ask(None, "GET", "repos/issues/search?created=true", want=401)
        for nothing in ("reviewed=true", "review_requested=true", "owner=nobody", "labels=x", "milestones=y"):
            self.assertEqual(everywhere("bob", nothing), [], nothing)

    def test_what_is_not_there_yet(self):
        self.open("one")
        c = self.ask("bob", "POST", f"{ONE}/issues/1/comments", {"body": "x"}, 201)["id"]
        for path in [f"{ONE}/issues/1/{what}" for what in ("assets", "subscriptions")] + [f"{ONE}/issues/comments/{c}/assets"]:
            self.assertEqual(self.ask("bob", "GET", path), [])
        self.assertFalse(self.ask("bob", "GET", f"{ONE}/issues/1/subscriptions/check", shape="WatchInfo")["subscribed"])
        self.ask("bob", "GET", f"{ONE}/issues/1/assets/1", want=404)
        for method, path, body in [("PUT", "subscriptions/bob", None)]:
            self.assertEqual(self.ask("bob", method, f"{ONE}/issues/1/{path}", body, 422)["code"], "not-possible-yet")
        self.ask("bob", "GET", f"{ONE}/issues/9/assets", want=404)

    def test_time_that_was_spent(self):
        self.open("roof")
        self.open("walls")
        self.ask("bob", "PUT", f"{ONE}/collaborators/erin", {"permission": "write"}, 204)
        one = f"{ONE}/issues/1"
        first = self.ask("bob", "POST", f"{one}/times", {"time": 3665, "created": "2020-01-02T03:04:05Z"}, 200, "TrackedTime")
        self.assertEqual((first["time"], first["created"], first["user_name"], first["issue"]["number"]), (3665, "2020-01-02T03:04:05Z", "bob", 1))
        self.assertEqual(self.ask("bob", "POST", f"{one}/times", {"time": 7, "user_name": "erin"}, shape="TrackedTime")["user_name"], "erin")
        self.ask("erin", "POST", f"{one}/times", {"time": 7, "user_name": "bob"}, 403)
        # gt sends that for no date at all.
        now = self.ask("bob", "POST", f"{ONE}/issues/2/times", {"time": 7, "created": "0001-01-01T00:00:00Z"})
        self.assertGreater(now["created"], "2026")
        self.ask("bob", "DELETE", f"{ONE}/issues/2/times/{now['id']}", want=204)
        for body, code in [({}, "bad-time"), ({"time": 0}, "bad-time"), ({"time": -5}, "bad-time"), ({"time": 2**63 - 1}, "bad-time"), ({"time": 5, "created": "2999-01-01T00:00:00Z"}, "bad-date"),
                           ({"time": 5, "user_name": "nobody"}, "no-such-account")]:
            self.assertEqual(self.ask("bob", "POST", f"{one}/times", body, 422)["code"], code, body)
        spent = lambda path, who=None: [(x["user_name"], x["time"]) for x in self.ask(who, "GET", path, shape=["TrackedTime"])]
        both = [("bob", 3665), ("erin", 7)]
        self.assertEqual((spent(f"{one}/times"), spent(f"{ONE}/times"), spent(f"{ONE}/times/erin"), spent(f"{ONE}/issues/2/times")), (both, both, both[1:], []))
        self.assertEqual((spent(f"{one}/times?user=bob"), spent(f"{one}/times?before=2020-02-01T00:00:00Z"), spent(f"{one}/times?limit=1&page=2")), (both[:1], both[:1], both[1:]))
        self.assertEqual(self.headers["X-Total-Count"], "2")
        self.assertEqual(spent("user/times", "erin"), both[1:])

        self.assertEqual(self.ask("erin", "GET", "user/stopwatches"), [])
        self.assertEqual(self.ask("erin", "POST", f"{one}/stopwatch/stop", want=409)["code"], "no-stopwatch")
        self.ask("erin", "POST", f"{one}/stopwatch/start", want=201)
        self.assertEqual(self.ask("erin", "POST", f"{one}/stopwatch/stop?began=1", want=409)["code"], "outdated")
        self.assertEqual(self.ask("erin", "POST", f"{one}/stopwatch/start", want=409)["code"], "stopwatch-runs")
        [watch] = self.ask("erin", "GET", "user/stopwatches", shape=["StopWatch"])
        self.assertEqual((watch["issue_index"], watch["issue_title"], watch["repo_owner_name"], watch["repo_name"]), (1, "roof", "bob", "tool"))
        self.ask("erin", "POST", f"{ONE}/issues/2/stopwatch/start", want=201)
        self.assertEqual(len(spent(f"{one}/times?user=erin")), 2)
        self.ask("erin", "DELETE", f"{ONE}/issues/2/stopwatch/delete", want=204)
        self.assertEqual((spent(f"{ONE}/issues/2/times"), self.ask("erin", "GET", "user/stopwatches")), ([], []))

        self.assertEqual(self.ask("bob", "PATCH", one, {"time_estimate": 5400}, 201)["time_estimate"], 5400)
        self.ask("erin", "DELETE", f"{one}/times/{first['id']}", want=403)
        self.ask("erin", "DELETE", f"{one}/times", want=204)
        self.ask("erin", "DELETE", f"{one}/times", want=404)
        self.ask("bob", "DELETE", f"{one}/times/{first['id']}", want=204)
        self.assertEqual(spent(f"{one}/times"), [])
        events = self.ask(None, "GET", f"{one}/timeline", shape=["TimelineComment"])
        self.assertEqual([e["type"] for e in events], ["add_time_manual", "add_time_manual", "stop_tracking", "change_time_estimate", "delete_time_manual", "delete_time_manual"])
        self.assertEqual((events[0]["body"], events[0]["tracked_time"]["time"], events[3]["body"]), ("1 hour 1 minute 5 seconds", 3665, "1 hour 30 minutes"))

        self.ask("carol", "POST", f"{one}/times", {"time": 5}, 403)
        self.ask("bob", "PATCH", ONE, {"internal_tracker": {"allow_only_contributors_to_track_time": False}})
        self.ask("carol", "POST", f"{one}/times", {"time": 5})
        self.ask("bob", "PATCH", ONE, {"internal_tracker": {"enable_time_tracker": False}})
        for method, path in [("GET", f"{one}/times"), ("POST", f"{one}/times"), ("GET", f"{ONE}/times"), ("POST", f"{one}/stopwatch/start")]:
            self.ask("bob", method, path, {"time": 5} if method == "POST" and path.endswith("times") else None, 404)
        self.assertEqual(self.ask("carol", "GET", "user/times"), [])
        self.ask("bob", "PATCH", ONE, {"internal_tracker": {"enable_time_tracker": True}})
        self.assertEqual(spent("user/times", "carol"), [("carol", 5)])

    def test_what_waits_for_what(self):
        self.open("roof")
        self.open("walls")
        self.create("other")
        self.open("ground", repo="repos/bob/other")
        numbers = lambda path, who="bob": [(i["repository"]["full_name"], i["number"]) for i in self.ask(who, "GET", f"{ONE}/issues/{path}", shape=["Issue"])]
        self.assertEqual(self.ask("bob", "POST", f"{ONE}/issues/1/dependencies", {"index": 2, "owner": "bob", "repo": "tool"}, 201, "Issue")["number"], 1)
        self.ask("bob", "POST", f"{ONE}/issues/1/dependencies", {"index": 1, "owner": "bob", "repo": "other"}, 201)
        self.assertEqual((numbers("1/dependencies"), numbers("2/blocks"), numbers("2/dependencies")), ([("bob/tool", 2), ("bob/other", 1)], [("bob/tool", 1)], []))
        self.ask("bob", "GET", f"{ONE}/issues/1/dependencies?limit=1&page=2")
        self.assertEqual(self.headers["X-Total-Count"], "2")
        self.assertEqual(self.ask("bob", "POST", f"{ONE}/issues/1/blocks", {"index": 2}, 422)["code"], "dependency-circle")
        self.assertEqual(self.ask("bob", "POST", f"{ONE}/issues/2/blocks", {"index": 1}, 409)["code"], "dependency-there")
        for body in ({}, {"index": 9}, {"index": 1, "owner": "bob", "repo": "never"}):
            self.ask("bob", "POST", f"{ONE}/issues/1/dependencies", body, 404 if body else 422)
        events = self.ask(None, "GET", f"{ONE}/issues/1/timeline", shape=["TimelineComment"])
        self.assertEqual([(e["type"], e["dependent_issue"]["title"], e["ref_issue"]) for e in events], [("add_dependency", "walls", None), ("add_dependency", "ground", None)])

        no = self.ask("bob", "PATCH", f"{ONE}/issues/1", {"state": "closed"}, 412)
        self.assertEqual((no["code"], no["values"]), ("dependencies-open", {"count": 2}))
        self.ask("bob", "PATCH", f"{ONE}/issues/2", {"state": "closed"}, 201)
        # What is made private from now on is not told of any more, and holds back only those who see it.
        self.ask("bob", "PUT", f"{ONE}/collaborators/erin", {"permission": "write"}, 204)
        self.ask("bob", "PATCH", "repos/bob/other", {"private": True})
        self.assertEqual((numbers("1/dependencies", "erin"), len(self.ask("erin", "GET", f"{ONE}/issues/1/timeline"))), ([("bob/tool", 2)], 1))
        self.assertEqual(self.ask("bob", "PATCH", f"{ONE}/issues/1", {"state": "closed"}, 412)["values"], {"count": 1})
        self.ask("erin", "PATCH", f"{ONE}/issues/1", {"state": "closed"}, 201)

        self.ask("bob", "DELETE", f"{ONE}/issues/1/dependencies", {"index": 2}, 201)
        self.assertEqual(numbers("1/dependencies"), [("bob/other", 1)])
        self.ask("bob", "PATCH", ONE, {"internal_tracker": {"enable_issue_dependencies": False}})
        self.ask("bob", "GET", f"{ONE}/issues/1/dependencies", want=404)
        self.assertFalse(self.ask("bob", "GET", ONE)["internal_tracker"]["enable_issue_dependencies"])


TRACKER = {"external_tracker_url": "https://t.example/{x}", "external_tracker_format": "https://t.example/{user}/{repo}/{index}", "external_tracker_style": "numeric",
           "external_tracker_regexp_pattern": ""}


class Settings(Case):
    def test_issues_somewhere_else(self):
        """Changes and answers as clients of both servers know them."""
        self.create()
        self.open("one")
        there = self.ask("bob", "PATCH", ONE, {"has_issues": True, "external_tracker": TRACKER}, 200, "Repository")
        self.assertEqual([there[k] for k in ("has_issues", "internal_tracker", "external_tracker", "open_issues_count")], [True, None, TRACKER, 0])
        for path in ("issues", "issues/1", "issues/1/comments", "issues/pinned"):
            self.ask("bob", "GET", f"{ONE}/{path}", want=404)
        self.ask("bob", "POST", f"{ONE}/issues", {"title": "x"}, 404)
        self.assertEqual(self.ask("bob", "GET", "repos/issues/search"), [])
        for path in ("labels", "milestones", "issues?type=pulls"):
            self.ask("bob", "GET", f"{ONE}/{path}")
        # Only what says so changes it.
        self.assertEqual(self.ask("bob", "PATCH", ONE, {"description": "new", "has_issues": True})["external_tracker"], TRACKER)
        self.ask(None, "PATCH", ONE, {"has_issues": False}, 401)
        back = self.ask("bob", "PATCH", ONE, {"has_issues": True, "internal_tracker": {"enable_time_tracker": True}}, 200, "Repository")
        self.assertEqual((back["external_tracker"], back["has_issues"], back["open_issues_count"]), (None, True, 1))
        self.assertEqual(self.ask("bob", "GET", f"{ONE}/issues/1")["title"], "one")
        # What nobody says is empty.
        short = self.ask("bob", "PATCH", ONE, {"external_tracker": {"external_tracker_url": "http://t.example"}})["external_tracker"]
        self.assertEqual(short, {"external_tracker_url": "http://t.example", "external_tracker_format": "", "external_tracker_style": "numeric", "external_tracker_regexp_pattern": ""})
        off = self.ask("bob", "PATCH", ONE, {"has_issues": False})
        self.assertEqual([off[k] for k in ("has_issues", "internal_tracker", "external_tracker")], [False, None, None])

    def test_settings_are_in_the_repository(self):
        made = self.create()
        on = ["has_issues", "has_pull_requests", "has_projects", "allow_merge_commits", "allow_rebase", "allow_rebase_explicit", "allow_squash_merge", "allow_fast_forward_only_merge",
              "allow_rebase_update", "allow_merge_update", "has_code", "default_allow_maintainer_edit", "has_wiki"]
        off = ["allow_manual_merge", "autodetect_manual_merge", "default_delete_branch_after_merge", "ignore_whitespace_conflicts", "has_wiki_contents", "globally_editable_wiki", "has_actions"]
        self.assertEqual(([made[k] for k in on], [made[k] for k in off]), ([True] * len(on), [False] * len(off)))
        self.assertEqual([made[k] for k in ("default_merge_style", "default_update_style", "projects_mode", "issues_creation_restriction", "pull_requests_creation_restriction")],
                         ["merge", "merge", "repo", "reader", "reader"])
        self.assertEqual([made[k] for k in ("branch_count", "default_target_branch", "licenses", "squash_merge_commit_message", "mirror_last_sync_at")], [0, "", None, "", "0001-01-01T00:00:00Z"])
        self.assertEqual({k: made["internal_tracker"][k] for k in ("enable_time_tracker", "enable_issue_dependencies", "allow_only_contributors_to_track_time")},
                         {"enable_time_tracker": True, "enable_issue_dependencies": True, "allow_only_contributors_to_track_time": True})

        turn = {k: False for k in on if k not in ("allow_merge_update", "has_code", "allow_squash_merge", "has_issues", "has_wiki")} | {k: True for k in off if "wiki" not in k}
        turn |= {"default_merge_style": "squash", "description": "new"}
        changed = self.ask("bob", "PATCH", ONE, turn, 200, "Repository")
        self.assertEqual({k: changed[k] for k in turn}, turn)
        self.assertEqual(self.ask(None, "GET", ONE), {**changed, "permissions": {"admin": False, "push": False, "pull": True}})

        # What we would not keep to is refused, and then nothing else changes either.
        for body, code in [({"allow_squash_merge": False}, "no-merge-method"), ({"default_merge_style": "rebase"}, "usual-method-off"), ({"default_merge_style": "octopus"}, "bad-merge-style"),
                           ({"default_update_style": "rebase"}, "update-method-off"), ({"default_update_style": "x"}, "bad-update-style"), ({"has_code": False}, "not-possible-yet"),
                           ({"allow_merge_update": False}, "not-possible-yet"), ({"projects_mode": "all"}, "not-possible-yet"), ({"squash_merge_commit_message": "x"}, "not-possible-yet"),
                           ({"pull_requests_creation_restriction": "writer"}, "not-possible-yet"),
                           ({"external_tracker": {"external_tracker_url": "x"}}, "bad-tracker-url"), ({"external_tracker": {}}, "bad-tracker-url"),
                           ({"external_tracker": {**TRACKER, "external_tracker_format": "javascript:{index}"}}, "bad-tracker-format"),
                           ({"external_tracker": {**TRACKER, "external_tracker_style": "x"}}, "bad-tracker-style"),
                           ({"external_tracker": {**TRACKER, "external_tracker_style": "regexp", "external_tracker_regexp_pattern": "("}}, "bad-tracker-pattern"),
                           ({"external_wiki": {"external_wiki_url": "ftp://x.example"}}, "bad-wiki-address"), ({"mirror_token": "x"}, "no-mirrors"), ({"has_packages": True}, "not-there-yet")]:
            self.assertEqual(self.ask("bob", "PATCH", ONE, {**body, "description": "lost", "has_projects": True}, 422)["code"], code, body)
        self.assertEqual(self.ask("bob", "GET", ONE), changed)
        self.ask("bob", "PATCH", ONE, {"has_wiki": True, "projects_mode": "repo", "external_wiki": None})

        # Archiving is the last thing that happens, and bringing it back the first.
        archived = self.ask("bob", "PATCH", ONE, {"archived": True, "has_projects": True}, 200)
        self.assertEqual((archived["archived"], archived["has_projects"]), (True, True))
        self.ask("bob", "PATCH", ONE, {"has_projects": False}, 423)
        self.ask("bob", "POST", f"{ONE}/issues", {"title": "x"}, 423)
        back = self.ask("bob", "PATCH", ONE, {"archived": False, "has_projects": False})
        self.assertEqual((back["archived"], back["has_projects"]), (False, False))

    def test_parts_that_are_off_do_not_exist(self):
        self.create()
        self.open("one")
        self.assertEqual(self.ask(None, "GET", ONE)["open_issues_count"], 1)
        off = self.ask("bob", "PATCH", ONE, {"has_issues": False})
        self.assertEqual((off["open_issues_count"], off["internal_tracker"]), (0, None))
        for path in ("issues", "issues/1", "issues/1/comments", "issues/pinned"):
            self.ask("bob", "GET", f"{ONE}/{path}", want=404)
        self.ask("bob", "POST", f"{ONE}/issues", {"title": "x"}, 404)
        self.assertEqual(self.ask("bob", "GET", "repos/issues/search"), [])
        # Merge requests have labels too.
        self.ask("bob", "GET", f"{ONE}/labels")
        self.assertEqual(self.ask("bob", "GET", f"{ONE}/issues?type=pulls"), [])
        self.ask("bob", "PATCH", ONE, {"has_pull_requests": False})
        for path in ("labels", "milestones", "issues?type=pulls", "issues/comments"):
            self.ask("bob", "GET", f"{ONE}/{path}", want=404)
        self.ask("bob", "PATCH", ONE, {"has_issues": True})
        self.assertEqual(self.ask("bob", "GET", f"{ONE}/issues/1")["title"], "one")


class Private(Case):
    def test_nothing_tells_of_a_private_repository(self):
        """No list, count, search, timeline or header changes for somebody who may not see it, whatever is in it."""
        self.create("open")
        self.create("hidden", private=True)
        self.create("tool")
        self.open("Public", repo="repos/bob/open")
        lasting = lambda text: re.sub(rb'"\d{4}-\d\d-\d\dT[^"]*"', b"TIME", text)

        def answer(who, path):
            status, text, headers = self.raw(who, "GET", "/api/v1/" + path)
            return status, lasting(text), headers["X-Total-Count"], headers["Link"]

        search = "repos/issues/search?state=all"
        paths = [search] + [f"{search}&{q}" for q in (
            "q=secret", "q=public", "labels=secret", "labels=secret,bug", "milestones=secret", "owner=bob", "created_by=bob", "type=pulls", "sort=mostcomment", "sort=relevance&q=secret",
            "limit=1", "limit=1&page=2", "since=2000-01-01T00:00:00Z")]
        paths += [f"repos/bob/open/issues{q}" for q in ("?state=all", "?q=secret", "?labels=secret", "?mentioned_by=carol")]
        paths += ["repos/bob/open/issues/1", "repos/bob/open/issues/1/timeline", "repos/bob/open/issues/1/timeline?limit=1", "repos/bob/open/labels", "repos/bob/open", "repos/search", "users/bob/repos"]
        # As if there were none, for each address of the hidden one.
        inside = ["issues", "issues/1", "issues/99", "issues/1/comments", "issues/comments", "issues/1/timeline", "issues/1/reactions", "issues/pinned", "new_pin_allowed", "labels", "milestones",
                  "issues/1/labels", "issues/1/assets", "issues/1/assignees/bob", "times", "issues/1/times", "times/bob", "issues?created_by=bob"]
        others = [None, "carol"]
        before = {(who, p): answer(who, p) for who in others for p in paths}

        hidden = "repos/bob/hidden"
        wide = {"color": "ee0701"}
        label = self.ask("bob", "POST", f"{hidden}/labels", {"name": "secret", **wide}, 201)["id"]
        mile = self.ask("bob", "POST", f"{hidden}/milestones", {"title": "secret"}, 201)["id"]
        self.open("Secret and public", repo=hidden, body="for @carol", labels=[label], milestone=mile)
        said = self.ask("bob", "POST", f"{hidden}/issues/1/comments", {"body": "secret @carol, bob/open#1"}, 201)["id"]
        self.ask("bob", "POST", f"{hidden}/issues/1/times", {"time": 60})
        self.ask("bob", "POST", f"{hidden}/issues/1/stopwatch/start", want=201)
        # The comment refers to it already. The same from an issue and a commit, as `bs.references` writes them.
        db = self.database()
        target, source = [db.execute("SELECT i.id, i.repository_id FROM issues i JOIN repositories r ON r.id = i.repository_id WHERE r.name = ?", (n,)).fetchone()
                          for n in ("open", "hidden")]
        now = int(time.time() * 1000)
        for issue, entry, commit in [(source[0], None, None), (None, None, "a" * 40)]:
            db.execute("INSERT INTO issue_references (target_id, from_repository_id, from_issue_id, from_timeline_id, commit_id, actor_id, created_at) VALUES (?, ?, ?, ?, ?, 2, ?)",
                       (target[0], source[1], issue, entry, commit, now))
        seen = self.ask("bob", "GET", "repos/bob/open/issues/1/timeline", shape=["TimelineComment"])
        self.assertEqual(sorted(e["type"] for e in seen if e["type"].endswith("_ref")), ["comment_ref", "commit_ref", "issue_ref"])

        for (who, path), was in before.items():
            self.assertEqual(answer(who, path), was, f"{path} for {who}")
        for path in inside:
            self.assertEqual(self.raw("bob", "GET", f"/api/v1/{hidden}/{path}")[0], 404 if path == "issues/99" else 200 if "assignees/" not in path else 204, path)
            for who in others:
                self.assertEqual(self.raw(who, "GET", f"/api/v1/{hidden}/{path}")[:2], self.raw(who, "GET", f"/api/v1/repos/bob/never/{path}")[:2], path)
        # The number of a comment does not work through another repository.
        for who in ("bob", "carol"):
            self.ask(who, "GET", f"repos/bob/open/issues/comments/{said}", want=404)


class Together(Case):
    def setUp(self):
        super().setUp()
        self.create()
        self.ask("bob", "PUT", f"{ONE}/collaborators/erin", {"permission": "write"}, 204)

    def test_two_editors_at_once(self):
        """Of several who changed the same version, one gets through, and all others hear of it."""
        self.open("text", body="0")
        comment = self.ask("bob", "POST", f"{ONE}/issues/1/comments", {"body": "0"}, 201)["id"]
        with concurrent.futures.ThreadPoolExecutor(6) as pool:
            for path, own in [("/api/v1/" + ONE + "/issues/1", "/issues/1"), (f"{OWN}/issues/comments/{comment}", f"/issues/comments/{comment}")]:
                for version in range(1, 13):
                    body = lambda n: {"body": f"{version} {n}", "content_version": version}
                    tries = [pool.submit(self.raw, ("bob", "erin")[n % 2], "PATCH", path, body(n)) for n in range(6)]
                    answers = [t.result() for t in tries]
                    won = [n for n, a in enumerate(answers) if a[0] in (200, 201)]
                    self.assertEqual((len(won), sorted(a[0] for a in answers if a[0] >= 300)), (1, [409] * 5))
                    now = self.own("bob", "GET", own)
                    self.assertEqual((now["version"], (now.get("issue") or now["comment"])["body"]), (version + 1, f"{version} {won[0]}"))
                # Nothing of what was there is lost.
                kept = [r["body"].split(" ")[0] for r in self.own("bob", "GET", f"{own}/revisions")]
                self.assertEqual(kept, [str(n) for n in range(11, -1, -1)])

    def test_numbers_under_parallel_creation(self):
        with concurrent.futures.ThreadPoolExecutor(8) as pool:
            jobs = [pool.submit(self.raw, ("bob", "erin")[n % 2], "POST", f"/api/v1/{ONE}/issues", {"title": f"t{n}"} if n % 5 else {"title": ""}) for n in range(200)]
            answers = [j.result() for j in jobs]
        made = [json.loads(a[1]) for a in answers if a[0] == 201]
        self.assertEqual({a[0] for a in answers}, {201, 422})
        # Without gaps, also for those that were refused.
        self.assertEqual(sorted(i["number"] for i in made), list(range(1, 161)))
        for i in made[::20]:
            self.assertEqual(self.ask(None, "GET", f"{ONE}/issues/{i['number']}")["title"], i["title"])


class Killed(Case):
    def test_what_was_acknowledged_survives(self):
        """The server is killed again and again while people write. What they were told of is there."""
        self.create()
        rng = random.Random(SEED)
        told, unsure, lock = {}, set(), threading.Lock()
        said, refused = {}, []
        end = time.monotonic() + SECONDS
        kills = 0
        while time.monotonic() < end or kills < 5 or len(told) <= 20:
            self.assertLess(time.monotonic(), end + 60, (kills, len(told)))
            stop = threading.Event()

            def write(n):
                mine = 0
                while not stop.is_set():
                    title = f"{kills}-{n}-{mine}"
                    mine += 1
                    try:
                        status, text, _ = self.raw("bob", "POST", f"/api/v1/{ONE}/issues", {"title": title, "body": title})
                        self.assertEqual(status, 201, text)
                        number = json.loads(text)["number"]
                        with lock:
                            self.assertNotIn(number, told)
                            told[number] = title
                        status, text, _ = self.raw("bob", "POST", f"/api/v1/{ONE}/issues/{number}/comments", {"body": title})
                        self.assertEqual(status, 201, text)
                        with lock:
                            said[json.loads(text)["id"]] = title
                        status, text, _ = self.raw("bob", "PATCH", f"/api/v1/{ONE}/issues/{number}", {"title": title + "!", "state": "closed"})
                        if status == 429:
                            # One account changes only so many texts in an hour. Then nothing of the change is there.
                            self.assertEqual(json.loads(text)["code"], "edited-too-often")
                            refused.append(number)
                            continue
                        self.assertEqual(status, 201, text)
                        with lock:
                            told[number] = title + "!"
                    except (OSError, http.client.HTTPException):
                        with lock:
                            unsure.add(title)
                        return

            with concurrent.futures.ThreadPoolExecutor(4) as pool:
                jobs = [pool.submit(write, n) for n in range(4)]
                time.sleep(rng.uniform(0.05, 0.8))
                self.server.stop(signal.SIGKILL)
                stop.set()
                for j in jobs:
                    j.result()
            kills += 1
            self.server = self.serve()
        db = self.database()
        self.assertEqual(db.execute("PRAGMA integrity_check").fetchall(), [("ok",)])
        self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
        rows = {n: (t, c, k) for n, t, c, k in db.execute("SELECT number, title, closed_at IS NOT NULL, comments FROM issues")}
        for number, title in told.items():
            found = rows[number][0]
            # The last change may have arrived without its answer.
            self.assertIn(found, (title, title + "!") if title in unsure else (title,))
            self.assertEqual(rows[number][1], found.endswith("!"))
        for title in {t[0].rstrip("!") for n, t in rows.items() if n not in told}:
            self.assertIn(title, unsure)
        self.assertEqual(sorted(rows), list(range(1, len(rows) + 1)))
        comments = dict(db.execute("SELECT id, body FROM timeline WHERE kind = 'comment'"))
        self.assertEqual({i: comments.get(i) for i in said}, said)
        # Each change is there as a whole: with its event, its count, its revision and its entry.
        count = lambda q: db.execute(q).fetchone()[0]
        self.assertEqual(count("SELECT count(*) FROM events WHERE kind = 'issue.opened'"), len(rows))
        self.assertEqual(count("SELECT count(*) FROM events WHERE kind = 'issue.commented'"), len(comments))
        self.assertEqual(sum(r[2] for r in rows.values()), len(comments))
        closed = sum(r[1] for r in rows.values())
        for query in ("SELECT count(*) FROM revisions", "SELECT count(*) FROM timeline WHERE kind = 'closed'", "SELECT count(*) FROM events WHERE kind = 'issue.closed'"):
            self.assertEqual(count(query), closed, query)
        self.assertGreater(len(told), 20)
        print(f"  {kills} kills with seed {SEED}: {len(told)} issues and {len(said)} comments were acknowledged, and all are there. {len(refused)} edits were refused")


# Written once for all runs, so that the numbers can be compared.
WORDS = "the quick brown server answers every question about branches merges reviews tokens labels and milestones before anybody can ask it twice".split()


class Fast(Case):
    COUNT = 10_000

    def fill(self):
        """10,000 issues with about 800 bytes of text each and 20,000 comments, and as many again elsewhere."""
        rng = random.Random(1)
        db = self.database()
        now = int(time.time() * 1000) - 400 * 24 * HOUR
        text = lambda n: " ".join(rng.choices(WORDS, k=n))
        repositories = dict(db.execute("SELECT name, id FROM repositories"))
        db.execute("BEGIN IMMEDIATE")
        first = 1
        for name, count in (("tool", self.COUNT), ("other", self.COUNT)):
            r = repositories[name]
            db.executemany("INSERT INTO labels (id, repository_id, name, color, created_at) VALUES (?, ?, ?, '000000', 1)", [(r * 100 + n, r, f"label {n}") for n in range(20)])
            db.executemany("INSERT INTO milestones (id, repository_id, title, created_at, updated_at) VALUES (?, ?, ?, 1, 1)", [(r * 100 + n, r, f"m{n}") for n in range(10)])
            issues, labels, comments = [], [], []
            for n in range(1, count + 1):
                i, at = first + n, now + n * HOUR // 2
                closed = at + HOUR if n % 4 else None
                issues.append((i, r, n, text(6), text(130), rng.choice((2, 3, 5)), r * 100 + n % 10 if n % 3 == 0 else None, at, at + rng.randrange(HOUR), closed))
                labels += [(i, r * 100 + k) for k in rng.sample(range(20), 2)]
                comments += [(i, text(50), at + 1, at + 1) for _ in range(2)]
            first += count
            db.executemany("INSERT INTO issues (id, repository_id, number, title, body, author_id, milestone_id, created_at, updated_at, closed_at, close_reason, comments) "
                           "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'done', 2)", issues)
            db.executemany("INSERT INTO issue_labels (issue_id, label_id) VALUES (?, ?)", labels)
            db.executemany("INSERT INTO timeline (issue_id, kind, actor_id, body, created_at, updated_at) VALUES (?, 'comment', 2, ?, ?, ?)", comments)
            db.execute("INSERT INTO issue_numbers (repository_id, last) VALUES (?, ?)", (r, count))
        db.execute("INSERT INTO issue_assignees (issue_id, account_id, assigned_at) SELECT id, 2, 1 FROM issues WHERE id % 50 = 0")
        db.execute("COMMIT")

    def test_ten_thousand_issues(self):
        self.create()
        self.create("other")
        self.fill()
        slow = []
        link = http.client.HTTPConnection(self.server.address, timeout=30)
        everywhere = "repos/issues/search?limit=50"
        for what, path, total in [
            ("list", f"{ONE}/issues?limit=50", 2500), ("closed", f"{ONE}/issues?state=closed&limit=50", 7500), ("all", f"{ONE}/issues?state=all&limit=50", 10_000),
            ("last page", f"{ONE}/issues?state=all&limit=50&page=200", 10_000), ("by change", f"{ONE}/issues?state=all&sort=recentupdate&limit=50", 10_000),
            ("by comments", f"{ONE}/issues?state=all&sort=mostcomment&limit=50", 10_000), ("one label", f"{ONE}/issues?labels=label%203&limit=50", None),
            ("milestone", f"{ONE}/issues?milestones=m3&state=all&limit=50", None), ("author", f"{ONE}/issues?created_by=bob&limit=50", None), ("assignee", f"{ONE}/issues?assigned_by=bob&state=all&limit=50", None),
            ("mentioned", f"{ONE}/issues?mentioned_by=bob&limit=50", 0), ("two words", f"{ONE}/issues?q=quick+tokens&state=all&limit=50", None), ("no such word", f"{ONE}/issues?q=zebra&state=all", 0),
            ("one issue", f"{ONE}/issues/5000", None), ("comments", f"{ONE}/issues/5000/comments", 2), ("timeline", f"{ONE}/issues/5000/timeline", 2), ("all comments", f"{ONE}/issues/comments?limit=50", 20_000),
            ("labels", f"{ONE}/labels", 20), ("milestones", f"{ONE}/milestones", 10), ("repository", ONE, None),
            ("everywhere", everywhere, 5000), ("everywhere, all", f"{everywhere}&state=all", 20_000), ("everywhere, mine", f"{everywhere}&assigned=true&state=all", 400),
            ("everywhere, no such word", f"{everywhere}&q=zebra&state=all", 0),
        ]:
            times = []
            for _ in range(15):
                began = time.perf_counter()
                link.request("GET", "/api/v1/" + path, headers={"Authorization": "token " + self.tokens["bob"]})
                answer = link.getresponse()
                text = answer.read()
                times.append((time.perf_counter() - began) * 1000)
            self.assertEqual(answer.status, 200, text[:300])
            if total is not None:
                self.assertEqual(answer.headers["X-Total-Count"], str(total), what)
            middle = statistics.median(times)
            print(f"  {what:25} {middle:7.1f} ms   {len(text):7} bytes")
            # Far more than it takes, because this may be a debug build on a busy machine.
            if middle > 250:
                slow.append(f"{what}: {middle:.0f} ms")
        link.close()
        self.assertEqual(slow, [])


class Fj(repos.Fj):
    """What Forgejo's command line does with issues. It asks for more addresses than are of interest here."""

    def test_issues(self):
        self.create()
        self.ask("bob", "PUT", f"{ONE}/collaborators/erin", {"permission": "write"}, 204)
        issue = lambda *words, **how: self.fj("issue", *words, **how)
        self.fj("repo", "labels", "bob/tool", "create", "bug", "ee0701", "--description", "It breaks")
        self.assertIn("bug", self.fj("repo", "labels", "bob/tool", "view"))
        self.fj("milestone", "--repo", "bob/tool", "create", "--state", "open", "1.0")
        self.assertIn("1.0", self.fj("milestone", "--repo", "bob/tool", "search"))
        # fj reads the templates of a repository before it opens an issue. Until these addresses are there, it cannot do so.
        if self.raw("bob", "GET", f"/api/v1/{ONE}/issue_config")[0] == 404:
            print("  fj opened no issue, because issue_config is not there yet")
            self.ask("bob", "POST", f"{ONE}/issues", {"title": "The door squeaks", "body": "Oil it."}, 201)
        else:
            issue("create", "The door squeaks", "--body", "Oil it.", "--repo", "bob/tool", "--no-template")
        self.assertIn("The door squeaks", issue("search", "--repo", "bob/tool", "door"))
        self.assertIn("Oil it.", issue("view", "bob/tool#1"))
        issue("comment", "bob/tool#1", "With what?")
        self.assertIn("With what?", issue("view", "bob/tool#1", "comments"))
        issue("edit", "bob/tool#1", "title", "The door is loud")
        issue("edit", "bob/tool#1", "body", "Oil it soon.")
        issue("edit", "bob/tool#1", "comment", "0", "With butter?")
        issue("edit", "bob/tool#1", "labels", "--add", "bug")
        issue("edit", "bob/tool#1", "milestone", "1.0")
        issue("assign", "bob/tool#1", "erin")
        now = self.ask("bob", "GET", f"{ONE}/issues/1", shape="Issue")
        self.assertEqual((now["title"], now["body"], [x["name"] for x in now["labels"]], now["milestone"]["title"], now["assignee"]["login"]),
                         ("The door is loud", "Oil it soon.", ["bug"], "1.0", "erin"))
        self.assertIn("erin", issue("view", "bob/tool#1", "assignees"))
        issue("unassign", "bob/tool#1", "erin")
        issue("edit", "bob/tool#1", "labels", "--rm", "bug")
        issue("close", "bob/tool#1", "--with-msg", "Done")
        now = self.ask("bob", "GET", f"{ONE}/issues/1")
        self.assertEqual((now["state"], now["comments"], now["labels"], now["assignees"]), ("closed", 2, [], None))
        self.assertIn("The door is loud", issue("search", "--repo", "bob/tool", "--state", "closed"))


# The tests of repositories that came along with their classes are not run again.
for name in [n for n in dir(repos.Fj) if n.startswith("test_")]:
    setattr(Fj, name, None)


if __name__ == "__main__":
    accounts.main(__name__)
