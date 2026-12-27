#!/usr/bin/env python3
"""Reviews of merge requests and comments at lines from outside: every answer compared with the published
descriptions of Forgejo's and Gitea's API, what others learn of them, and `kill -9` while they are submitted.

    tests/reviews/run.py [binary] [name...]    the tests whose name contains one of the names

shapes.json has the fields that the two descriptions name together, and nothing else of them. The merge requests
are written into the database, between commits that the real git made. Python's standard library and git only.
"""

import concurrent.futures
import json
import random
import re
import signal
import sqlite3
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from repos import run as repos  # noqa: E402

repos.SHAPES.update(json.loads((Path(__file__).parent / "shapes.json").read_text())["shapes"])
OWN = "/api/blood-source/v1/repos"
LINES = [f"line {i}\n" for i in range(1, 21)]
# One that nobody ever has. The real ones begin after 1000000000000.
NO_LINE = 1999999999999


class Case(repos.Case):
    def database(self, *statements):
        """Runs these and returns the rows of the last one."""
        link = sqlite3.connect(self.data / "blood-source.db", timeout=30)
        try:
            with link:
                for words, *values in statements:
                    rows = link.execute(words, values).fetchall()
            return rows
        finally:
            link.close()

    def merge_request(self, name="tool", author="erin", **more):
        """A repository of Bob where Dave reads and Erin writes, with a merge request by `author`."""
        self.create(name, **more)
        for who, permission in [("dave", "read"), ("erin", "write")]:
            self.ask("bob", "PUT", f"repos/bob/{name}/collaborators/{who}", {"permission": permission}, 204)
        self.write("a.txt", "".join(LINES), repo=f"bob/{name}")
        base = self.write("old.txt", "".join(f"moved {i}\n" for i in range(20)), repo=f"bob/{name}")["commit"]["sha"]
        self.ask("bob", "POST", f"repos/bob/{name}/branches", {"new_branch_name": "topic"}, 201)
        head = self.change(name, "a.txt", "".join(LINES).replace("line 3\n", "third\n"))
        link = sqlite3.connect(self.data / "blood-source.db", timeout=30)
        with link:
            one = lambda words, *values: link.execute(words, values).fetchone()[0]
            repository = one("SELECT id FROM repositories WHERE name = ? AND deleted_at IS NULL", name)
            person = one("SELECT id FROM accounts WHERE name = ?", author)
            link.execute("INSERT INTO issue_numbers (repository_id, last) VALUES (?, 1) ON CONFLICT DO UPDATE SET last = last + 1", (repository,))
            number = one("SELECT last FROM issue_numbers WHERE repository_id = ?", repository)
            issue = link.execute("INSERT INTO issues (repository_id, number, is_merge, title, author_id, created_at, updated_at) VALUES (?, ?, 1, 't', ?, 1, 1)",
                                 (repository, number, person)).lastrowid
            link.execute("INSERT INTO merge_requests (issue_id, base_branch, head_repository_id, head_branch, merge_base, head_commit) VALUES (?, 'main', ?, 'topic', ?, ?)",
                         (issue, repository, base, head))
        link.close()
        self.issue, self.base, self.head = issue, base, head
        return f"repos/bob/{name}/pulls/{number}"

    def change(self, name, path, text):
        """A commit on `topic`."""
        there = self.ask("bob", "GET", f"repos/bob/{name}/contents/{path}?ref=topic")
        return self.ask("bob", "PUT", f"repos/bob/{name}/contents/{path}", {"content": repos.b64(text), "sha": there["sha"], "branch": "topic"})["commit"]["sha"]

    def move_head(self, head):
        self.database(("UPDATE merge_requests SET head_commit = ?, head_version = head_version + 1 WHERE issue_id = ?", head, self.issue))

    def own(self, who, method, path, body=None, want=200):
        """As `ask`, for our own addresses."""
        status, text, _ = self.raw(who, method, f"/api/blood-source/v1/{path}", body)
        self.assertEqual(status, want, f"{method} {path}: {text[:500]}")
        return json.loads(text) if text else None

    def counted(self):
        return self.database(("SELECT comments FROM issues WHERE id = ?", self.issue))[0][0]


class Shared(Case):
    """The operations that both servers have."""

    def test_a_review_with_comments(self):
        pull = self.merge_request()
        # As T3 Code sends it.
        made = self.ask("dave", "POST", f"{pull}/reviews", {"event": "REQUEST_CHANGES", "body": "Look.", "commit_id": self.head, "comments": [
            {"path": "a.txt", "body": "New side", "old_position": 0, "new_position": 3}, {"path": "a.txt", "body": "Old side", "old_position": 3, "new_position": 0}]}, 200, "PullReview")
        self.assertEqual((made["state"], made["body"], made["user"]["login"], made["comments_count"], made["commit_id"]), ("REQUEST_CHANGES", "Look.", "dave", 2, self.head))
        self.assertEqual((made["dismissed"], made["stale"], made["official"], made["team"]), (False, False, False, None))
        site = f"http://{self.server.address}/bob/tool/pulls/1"
        self.assertRegex(made["html_url"], f"^{site}#issuecomment-[0-9]+$")
        self.assertEqual(made["pull_request_url"], site)
        self.assertEqual(self.ask(None, "GET", f"{pull}/reviews", shape=["PullReview"]), [made])
        self.assertEqual(self.headers["X-Total-Count"], "1")
        one = f"{pull}/reviews/{made['id']}"
        self.assertEqual(self.ask(None, "GET", one, shape="PullReview"), made)
        new, old = self.ask(None, "GET", f"{one}/comments", shape=["PullReviewComment"])
        self.assertEqual((new["position"], new["original_position"], new["path"], new["body"], new["resolver"]), (3, 0, "a.txt", "New side", None))
        self.assertEqual((old["position"], old["original_position"], old["body"]), (0, 3, "Old side"))
        self.assertEqual((new["commit_id"], new["original_commit_id"], new["pull_request_review_id"], new["extra_lines_count"]), (self.head, self.head, made["id"], 0))
        # It ends with the line that the comment is about.
        self.assertEqual(new["diff_hunk"], "@@ -1,3 +1,3 @@\n line 1\n line 2\n-line 3\n+third")
        self.assertEqual(old["diff_hunk"], "@@ -1,3 +1,2 @@\n line 1\n line 2\n-line 3")
        self.assertEqual(new["html_url"], f"{site}#issuecomment-{new['id']}")
        self.assertEqual(self.ask(None, "GET", f"{one}/comments/{new['id']}", shape="PullReviewComment"), new)
        self.assertEqual(self.counted(), 2)

        # Several lines, as Forgejo has them, and one more comment for the same review.
        more = self.ask("dave", "POST", f"{one}/comments", {"path": "a.txt", "body": "Three", "new_position": 2, "extra_lines_count": 2}, 200, "PullReviewComment")
        self.assertEqual((more["position"], more["extra_lines_count"], more["pull_request_review_id"]), (2, 2, made["id"]))
        self.assertTrue(more["diff_hunk"].endswith("+third\n line 4"))
        self.ask("erin", "POST", f"{one}/comments", {"path": "a.txt", "body": "x", "new_position": 2}, 403)
        self.ask("carol", "DELETE", f"{one}/comments/{more['id']}", want=403)
        self.ask("dave", "DELETE", f"{one}/comments/{more['id']}", want=204)
        for gone in (f"{one}/comments/{more['id']}", f"{one}/comments/{NO_LINE}", f"{pull}/reviews/{made['id'] + 9}/comments", f"{pull}/reviews/x", f"{pull}9/reviews"):
            self.ask("dave", "GET", gone, want=404)
        self.assertEqual(self.counted(), 2)

        for body, want in [({"event": "SHIP_IT"}, 422), ({"event": "COMMENT"}, 422), ({"event": "COMMENT", "body": " "}, 422), ({"event": "REQUEST_CHANGES"}, 422),
                           ({"event": "COMMENT", "body": "x", "commit_id": "0" * 40}, 422), ({"event": "COMMENT", "body": "x" * 70000}, 422), (b"{", 422),
                           *(({"event": "COMMENT", "comments": [{"path": "a.txt", "body": "x", **place}]}, 422) for place in (
                               {}, {"new_position": 0}, {"new_position": 99}, {"new_position": -1}, {"new_position": 3, "old_position": 3}, {"new_position": 1, "extra_lines_count": 2**62},
                               {"new_position": 2**63 - 1, "extra_lines_count": 2**63 - 1}, {"new_position": 1, "extra_lines_count": -1}, {"new_position": 1, "path": "old.txt"},
                               {"new_position": 1, "path": "../a.txt"}, {"new_position": 1, "path": ""}, {"new_position": 1, "body": ""})),
                           ({"event": "COMMENT", "comments": [{"path": "a.txt", "body": "x", "new_position": 1}] * 201}, 422)]:
            self.ask("dave", "POST", f"{pull}/reviews", body, want)
        self.assertEqual((len(self.ask(None, "GET", f"{pull}/reviews")), self.counted()), (1, 2))
        self.ask(None, "POST", f"{pull}/reviews", {"event": "APPROVED"}, 401)

    def test_pending_and_submitted(self):
        pull = self.merge_request()
        made = self.ask("dave", "POST", f"{pull}/reviews", {"body": "Draft", "comments": [{"path": "a.txt", "body": "One", "new_position": 3}]}, 200, "PullReview")
        self.assertEqual((made["state"], made["comments_count"]), ("PENDING", 1))
        one = f"{pull}/reviews/{made['id']}"
        self.ask("dave", "POST", f"{one}/comments", {"path": "a.txt", "body": "Two", "new_position": 4}, 200, "PullReviewComment")
        self.assertEqual([r["state"] for r in self.ask("dave", "GET", f"{pull}/reviews")], ["PENDING"])
        self.assertEqual(self.ask("bob", "GET", f"{pull}/reviews"), [])
        self.ask("bob", "POST", one, {"event": "APPROVED"}, 404)
        self.ask("dave", "POST", one, {"event": "PENDING"}, 422)
        done = self.ask("dave", "POST", one, {"event": "APPROVED", "body": ""}, 200, "PullReview")
        self.assertEqual((done["state"], done["body"], done["comments_count"], done["id"]), ("APPROVED", "Draft", 2, made["id"]))
        self.assertEqual((self.ask("bob", "GET", f"{pull}/reviews"), self.counted()), ([done], 2))
        self.ask("dave", "POST", one, {"event": "APPROVED"}, 422)
        self.ask("dave", "DELETE", one, want=403)
        other = self.ask("dave", "POST", f"{pull}/reviews", {"event": "PENDING", "body": "x"})
        self.ask("dave", "DELETE", f"{pull}/reviews/{other['id']}", want=204)
        self.ask("dave", "GET", f"{pull}/reviews/{other['id']}", want=404)

    def test_own_work_and_dismissing(self):
        pull = self.merge_request()
        for event in ("APPROVED", "REQUEST_CHANGES"):
            self.assertEqual(self.ask("erin", "POST", f"{pull}/reviews", {"event": event, "body": "Mine"}, 422)["code"], "own-merge-request")
        yes = self.ask("bob", "POST", f"{pull}/reviews", {"event": "APPROVED"}, 200, "PullReview")
        self.assertTrue(yes["official"])
        # Not told to those who cannot write.
        self.assertFalse(self.ask("dave", "GET", f"{pull}/reviews/{yes['id']}")["official"])
        one = f"{pull}/reviews/{yes['id']}"
        self.ask("dave", "POST", f"{one}/dismissals", {"message": "No"}, 403)
        gone = self.ask("bob", "POST", f"{one}/dismissals", {"message": "Too early", "priors": False}, 200, "PullReview")
        self.assertEqual((gone["dismissed"], gone["official"], gone["state"]), (True, False, "APPROVED"))
        back = self.ask("bob", "POST", f"{one}/undismissals", None, 200, "PullReview")
        self.assertEqual((back["dismissed"], back["official"]), (False, True))
        kinds = [k for k, in self.database(("SELECT kind FROM timeline WHERE issue_id = ? ORDER BY id", self.issue))]
        self.assertEqual(kinds, ["review", "review-dismissed", "review-restored"])
        remark = self.ask("dave", "POST", f"{pull}/reviews", {"event": "COMMENT", "body": "Hm"})
        self.ask("bob", "POST", f"{pull}/reviews/{remark['id']}/dismissals", {}, 422)

    def test_asking_for_reviews(self):
        pull = self.merge_request()
        path = f"{pull}/requested_reviewers"
        asked = self.ask("erin", "POST", path, {"reviewers": ["dave", "bob"]}, 201, ["PullReview"])
        self.assertEqual([(r["user"]["login"], r["state"]) for r in asked], [("bob", "REQUEST_REVIEW"), ("dave", "REQUEST_REVIEW")])
        # Who was asked is in the list of reviews too, where gt and T3 Code look for it.
        listed = self.ask(None, "GET", f"{pull}/reviews", shape=["PullReview"])
        self.assertEqual([(r["id"], r["user"]["login"], r["state"]) for r in listed], [(r["id"], r["user"]["login"], r["state"]) for r in asked])
        self.assertEqual(self.ask(None, "GET", f"{pull}/reviews/{listed[0]['id']}", shape="PullReview"), listed[0])
        self.assertEqual(self.ask(None, "GET", f"{pull}/reviews/{listed[0]['id']}/comments"), [])
        self.ask(None, "GET", f"{pull}/reviews/{listed[0]['id'] + 1000}", want=404)
        self.ask("dave", "POST", path, {"reviewers": ["carol"]}, 403)
        for body in ({"reviewers": ["nobody"]}, {"reviewers": ["erin"]}, {"team_reviewers": ["owners"]}, {"reviewers": ["dave"] * 101}, {"reviewers": "dave"}):
            self.ask("erin", "POST", path, body, 422)
        self.ask("dave", "POST", f"{pull}/reviews", {"event": "APPROVED"})
        asked = lambda: [n for n, in self.database(("SELECT a.name FROM review_requests r JOIN accounts a ON a.id = r.account_id WHERE r.issue_id = ?", self.issue))]
        self.assertEqual(asked(), ["bob"])
        self.ask("erin", "DELETE", path, {"reviewers": ["bob"], "team_reviewers": []}, 204)
        self.assertEqual(asked(), [])
        self.assertEqual([u["login"] for u in self.ask("erin", "GET", "repos/bob/tool/reviewers", shape=["User"])], ["bob", "erin"])

    def test_the_head_moves(self):
        pull = self.merge_request()
        comments = [{"path": "a.txt", "body": "x", "new_position": 3}, {"path": "a.txt", "body": "y", "new_position": 10, "extra_lines_count": 1}]
        review = self.ask("dave", "POST", f"{pull}/reviews", {"event": "APPROVED", "comments": comments})
        one, first = f"{pull}/reviews/{review['id']}", self.head
        places = lambda: [(c["position"], c["commit_id"]) for c in self.ask(None, "GET", f"{one}/comments", shape=["PullReviewComment"])]
        self.assertEqual(places(), [(3, first), (10, first)])
        text = "".join(LINES).replace("line 3\n", "third\n")
        second = self.change("tool", "a.txt", "new\nnew too\n" + text.replace("third", "3rd"))
        self.move_head(second)
        # The first one is outdated: it keeps its line, in the commit that has it.
        self.assertEqual(places(), [(3, first), (12, second)])
        self.assertTrue(self.ask(None, "GET", one)["stale"])
        self.move_head(first)
        self.assertEqual(places(), [(3, first), (10, first)])
        self.assertFalse(self.ask(None, "GET", one)["stale"])


class OnlyGitea(Case):
    def test_replies_resolving_and_new_words(self):
        pull = self.merge_request()
        review = self.ask("dave", "POST", f"{pull}/reviews", {"event": "COMMENT", "body": "One", "comments": [{"path": "a.txt", "body": "Hm", "new_position": 3}]})
        line = self.ask(None, "GET", f"{pull}/reviews/{review['id']}/comments")[0]["id"]
        reply = self.ask("bob", "POST", f"{pull}/comments/{line}/replies", {"body": "Why?"}, 201, "PullReviewComment")
        self.assertEqual((reply["body"], reply["position"], reply["pull_request_review_id"]), ("Why?", 3, review["id"]))
        self.assertEqual([c["body"] for c in self.ask(None, "GET", f"{pull}/reviews/{review['id']}/comments", shape=["PullReviewComment"])], ["Hm", "Why?"])
        for body in ({}, {"body": ""}):
            self.ask("bob", "POST", f"{pull}/comments/{line}/replies", body, 422)

        # T3 Code edits them, and reads their reactions, where other comments are.
        there = f"repos/bob/tool/issues/comments/{reply['id']}"
        self.assertEqual(self.ask(None, "GET", there)["body"], "Why?")
        self.ask("dave", "PATCH", there, {"body": "x"}, 403)
        self.assertEqual(self.ask("bob", "PATCH", there, {"body": "Why so?"})["body"], "Why so?")
        self.assertEqual(self.ask("dave", "POST", f"{there}/reactions", {"content": "heart"}, 201)["user"]["login"], "dave")
        self.ask("dave", "POST", f"{there}/reactions", {"content": "heart"}, 200)
        self.assertEqual([(r["content"], r["user"]["login"]) for r in self.ask(None, "GET", f"{there}/reactions")], [("heart", "dave")])
        self.ask("dave", "DELETE", f"{there}/reactions", {"content": "heart"}, 200)
        self.assertEqual(self.ask(None, "GET", f"{there}/reactions"), [])
        self.ask("dave", "DELETE", there, want=403)
        for gone in (f"repos/bob/tool/issues/comments/{NO_LINE}", f"repos/bob/tool/issues/comments/{10 ** 15 + 1}"):
            for method, path, body in (("GET", gone, None), ("PATCH", gone, {"body": "x"}), ("DELETE", gone, None), ("GET", f"{gone}/reactions", None), ("POST", f"{gone}/reactions", {"content": "heart"})):
                self.ask("bob", method, path, body, 404)
        last = self.ask("bob", "POST", f"{pull}/comments/{line}/replies", {"body": "Never mind"}, 201)["id"]
        self.ask("bob", "DELETE", f"repos/bob/tool/issues/comments/{last}", want=204)
        self.ask("bob", "GET", f"repos/bob/tool/issues/comments/{last}", want=404)
        self.ask("bob", "PATCH", there, {"body": "Why?"})

        lines = "repos/bob/tool/pulls/comments"
        self.ask("carol", "POST", f"{lines}/{line}/resolve", want=403)
        self.ask(None, "POST", f"{lines}/{line}/resolve", want=401)
        # Also by the number of an answer, and twice.
        for number in (line, reply["id"]):
            self.ask("dave", "POST", f"{lines}/{number}/resolve", want=204)
        self.assertEqual({c["resolver"]["login"] for c in self.ask(None, "GET", f"{pull}/reviews/{review['id']}/comments")}, {"dave"})
        self.ask("erin", "POST", f"{lines}/{line}/unresolve", want=204)
        self.assertIsNone(self.ask(None, "GET", f"{pull}/reviews/{review['id']}/comments")[0]["resolver"])

        one = f"{pull}/reviews/{review['id']}"
        self.assertEqual(self.ask("dave", "PUT", one, {"body": "Two"}, 200, "PullReview")["body"], "Two")
        self.ask("dave", "PUT", one, {}, 422)
        self.ask("carol", "PUT", one, {"body": "x"}, 403)
        self.assertEqual([r["body"] for r in self.own(None, "GET", f"{one}/revisions")], ["One"])

    def test_numbers_of_other_repositories(self):
        """The number of a comment that the caller may not see answers exactly like one that does not exist."""
        hidden = self.merge_request("hidden", private=True)
        review = self.ask("dave", "POST", f"{hidden}/reviews", {"event": "COMMENT", "comments": [{"path": "a.txt", "body": "Hm", "new_position": 3}]})
        line = self.ask("dave", "GET", f"{hidden}/reviews/{review['id']}/comments")[0]["id"]
        pull = self.merge_request("open")
        for who in ("carol", "bob"):
            for path, body in [("repos/bob/open/pulls/comments/{}/resolve", None), ("repos/bob/open/pulls/comments/{}/unresolve", None), (pull + "/comments/{}/replies", {"body": "x"}),
                               (pull + "/reviews/{}", {"event": "COMMENT", "body": "x"})]:
                there, never = (self.raw(who, "POST", "/api/v1/" + path.format(n), body)[:2] for n in (line if "comments" in path else review["id"], NO_LINE))
                self.assertEqual((there, there[0]), (never, 404), path)
        self.assertIsNone(self.ask("dave", "GET", f"{hidden}/reviews/{review['id']}/comments")[0]["resolver"])


class Own(Case):
    def test_conversations(self):
        pull = self.merge_request()
        start = {"path": "a.txt", "side": "new", "first": 2, "last": 3, "body": "**Both** <b>of</b> them", "commit": self.head}
        talk = self.own("dave", "POST", f"{pull}/conversations", start, 201)
        self.assertEqual((talk["now"], talk["outdated"], talk["resolved"], talk["pending"], talk["can_resolve"]), ({"path": "a.txt", "first": 2, "last": 3}, False, False, False, True))
        self.assertIn("<strong>Both</strong>", talk["comments"][0]["html"])
        self.assertTrue(talk["hunk"].endswith(" line 4\n line 5\n line 6"))
        one = f"{pull}/conversations/{talk['id']}"
        talk = self.own("erin", "POST", f"{one}/replies", {"body": "Yes"}, 201)
        self.assertEqual([(c["author"], c["body"], c["can_edit"]) for c in talk["comments"]], [("dave", start["body"], True), ("erin", "Yes", True)])
        answer = f"{pull}/line-comments/{talk['comments'][1]['id']}"
        self.own("dave", "PATCH", answer, {"body": "No"}, 403)
        self.own("erin", "PATCH", answer, {"body": "Maybe", "version": 1})
        self.assertEqual(self.own("erin", "PATCH", answer, {"body": "No", "version": 1}, 409)["code"], "outdated")
        self.assertEqual([(r["body"], r["edited_by"]) for r in self.own(None, "GET", f"{answer}/revisions")], [("Yes", "erin")])
        self.own("dave", "POST", f"{answer}/reactions", {"content": "heart"}, 204)
        self.own("dave", "POST", f"{answer}/reactions", {"content": "tada"}, 422)
        self.assertTrue(self.own("erin", "POST", f"{one}/resolve")["resolved"])
        self.own("carol", "POST", f"{one}/unresolve", want=403)
        everything = self.own(None, "GET", f"{pull}/conversations")
        self.assertEqual((everything["head"], everything["base"], everything["version"], everything["pending_review"]), (self.head, self.base, 1, None))
        self.assertEqual([(r["author"], r["state"], r["comments"]) for r in everything["reviews"]], [("dave", "comment", 2)])
        [talk] = everything["conversations"]
        self.assertEqual((talk["resolved_by"], talk["can_resolve"], talk["comments"][1]["can_edit"], talk["comments"][1]["reactions"]), ("erin", False, False, [{"content": "heart", "accounts": ["dave"]}]))
        self.own("dave", "DELETE", f"{answer}/reactions", {"content": "heart"}, 204)
        self.own("erin", "DELETE", answer, want=204)
        gone = self.own("erin", "GET", f"{pull}/conversations")["conversations"][0]["comments"][1]
        self.assertEqual((gone["deleted"], gone["body"], gone["author"], gone["can_restore"], self.counted()), (True, "", None, True, 1))
        self.own("erin", "POST", f"{answer}/restore")
        self.assertEqual(self.counted(), 2)
        self.move_head(self.change("tool", "a.txt", "all is new\n"))
        [talk] = self.own(None, "GET", f"{pull}/conversations")["conversations"]
        self.assertEqual((talk["now"], talk["outdated"], talk["first"], talk["commit"]), (None, True, 2, self.head))
        for bad in ({"side": "left"}, {"first": 0}, {"last": 1}, {"path": "nope"}, {"body": ""}, {"commit": "1" * 40}):
            self.own("dave", "POST", f"{pull}/conversations", {**start, **bad}, 422)

    def test_the_pending_review(self):
        pull = self.merge_request()
        path = f"{pull}/pending-review"
        self.assertEqual(self.own("dave", "GET", path), {"pending_review": None})
        self.own("dave", "PUT", path, {"body": "So far"})
        self.own("dave", "POST", f"{pull}/conversations", {"path": "a.txt", "side": "old", "first": 3, "body": "Was good", "pending": True}, 201)
        mine = self.own("dave", "GET", path)["pending_review"]
        self.assertEqual((mine["body"], mine["state"], mine["comments"]), ("So far", "pending", 1))
        self.assertEqual(self.own("dave", "GET", f"{pull}/conversations")["pending_review"], mine)
        self.own("dave", "POST", path, {"verdict": "pending"}, 422)
        done = self.own("dave", "POST", path, {"verdict": "changes"})
        self.assertEqual((done["id"], done["state"], done["body"]), (mine["id"], "changes", "So far"))
        # Without a draft it is a review all the same.
        self.assertEqual(self.own("dave", "POST", path, {"verdict": "approve"})["state"], "approve")
        self.own("dave", "PUT", path, {"body": "x"})
        self.own("dave", "DELETE", path, want=204)
        self.own("dave", "DELETE", path, want=204)
        self.assertEqual(len(self.own("dave", "GET", f"{pull}/conversations")["reviews"]), 2)

    def test_two_windows_with_one_review(self):
        """Neither the text nor a comment of another window is sent, replaced or thrown away unseen."""
        pull = self.merge_request()
        path, start = f"{pull}/pending-review", {"path": "a.txt", "side": "old", "first": 3, "body": "Was good", "pending": True}

        def seen(now):
            return f"{path}?review={now['id']}&version={now['version']}" if now else f"{path}?review=0&version=0"

        def pending():
            return self.own("dave", "GET", path)["pending_review"]

        def refused(before):
            now = pending()
            for method, body in (("PUT", {"body": "other"}), ("POST", {"verdict": "approve", "body": "other"}), ("DELETE", None)):
                self.assertEqual(self.own("dave", method, seen(before), body, 409)["code"], "outdated")
            self.assertEqual(pending(), now)
            return now

        self.own("dave", "PUT", seen(None), {"body": "one"})
        first = refused(None)
        self.own("dave", "PUT", seen(first), {"body": "two"})
        second = refused(first)
        talk = self.own("dave", "POST", f"{pull}/conversations", start, 201)
        third = refused(second)
        line = f"{pull}/line-comments/{talk['comments'][0]['id']}"
        self.own("dave", "PATCH", line, {"body": "Is good"})
        fourth = refused(third)
        self.own("dave", "DELETE", line, want=204)
        fifth = refused(fourth)
        self.own("dave", "POST", seen(fifth), {"verdict": "comment"})
        self.assertIsNone(pending())
        refused(fifth)
        for bad in ("review=x", "review=1&version=x", "review=99999999999999999999"):
            self.own("dave", "DELETE", f"{path}?{bad}", want=422)
        self.own("dave", "DELETE", seen(None), want=204)


class Limited(Case):
    def test_a_token_for_other_repositories(self):
        """One that is for repositories only reads who wrote what there. None reads a private repository that it does not name."""
        pull = self.merge_request(private=True)
        self.ask("dave", "POST", f"{pull}/reviews", {"event": "COMMENT", "body": "One", "comments": [{"path": "a.txt", "body": "Hm", "new_position": 3}]})
        review = self.ask("dave", "GET", f"{pull}/reviews")[0]["id"]
        line = self.ask("dave", "GET", f"{pull}/reviews/{review}/comments")[0]["id"]
        self.create("other", private=True)
        self.tokens["narrow"] = self.admin("token", "create", "bob", "--name", "narrow", "--scopes", "all").strip()
        self.database(("UPDATE tokens SET is_limited = 1 WHERE name = 'narrow'",),
                      ("INSERT INTO token_repositories (token_id, repository_id) SELECT t.id, r.id FROM tokens t, repositories r WHERE t.name = 'narrow' AND r.name = 'other'",))
        self.tokens["fitting"] = self.admin("token", "create", "bob", "--name", "fitting", "--scopes", "write:repository,write:issue").strip()
        self.database(("UPDATE tokens SET is_limited = 1 WHERE name = 'fitting'",),
                      ("INSERT INTO token_repositories (token_id, repository_id) SELECT t.id, r.id FROM tokens t, repositories r WHERE t.name = 'fitting' AND r.name = 'tool'",))
        self.assertEqual([r["user"]["login"] for r in self.ask("fitting", "GET", f"{pull}/reviews")], ["dave"])
        self.assertEqual([c["user"]["login"] for c in self.ask("fitting", "GET", f"{pull}/reviews/{review}/comments")], ["dave"])
        self.assertIn('"author":"dave"', json.dumps(self.own("fitting", "GET", f"{pull}/conversations"), separators=(",", ":")))
        self.assertEqual(self.ask("fitting", "POST", f"{pull}/comments/{line}/replies", {"body": "Yes"}, 201)["user"]["login"], "bob")
        for who in ("narrow", "carol"):
            for method, path, body in [
                ("GET", f"{pull}/reviews", None), ("GET", f"{pull}/reviews/{review}", None), ("GET", f"{pull}/reviews/{review}/comments", None),
                ("POST", f"{pull}/reviews", {"event": "COMMENT", "body": "x"}), ("POST", f"{pull}/requested_reviewers", {"reviewers": ["dave"]}),
                ("POST", f"repos/bob/tool/pulls/comments/{line}/resolve", None), ("POST", f"{pull}/comments/{line}/replies", {"body": "x"}),
            ]:
                self.ask(who, method, path, body, 404)
            self.own(who, "GET", f"{pull}/conversations", want=404)

    def test_reactions_where_it_is_locked(self):
        pull = self.merge_request()
        comment = self.ask("dave", "POST", "repos/bob/tool/issues/1/comments", {"body": "x"}, 201)["id"]
        places = ["repos/bob/tool/issues/1/reactions", f"repos/bob/tool/issues/comments/{comment}/reactions"]
        for place in places:
            self.ask("dave", "POST", place, {"content": "heart"}, 201)
        self.database(("UPDATE issues SET locked_at = 1 WHERE id = ?", self.issue))
        for place in places:
            self.assertEqual(self.ask("dave", "POST", place, {"content": "+1"}, 403)["code"], "conversation-locked", place)
            self.ask("erin", "POST", place, {"content": "+1"}, 201)
            # Taking back one's own says nothing new.
            self.ask("dave", "DELETE", place, {"content": "heart"}, 200)
            self.assertEqual([r["user"]["login"] for r in self.ask(None, "GET", place)], ["erin"])
        self.assertTrue(pull)

    def test_who_can_be_asked(self):
        """Asking for a review tells nobody who else can read a private repository, or who runs the server."""
        self.merge_request(private=True, author="dave")
        path = "repos/bob/tool/pulls/1/requested_reviewers"
        self.ask("bob", "PUT", "repos/bob/tool/collaborators/carol", {"permission": "read"}, 204)
        # Dave only reads. Ada runs the server, and Carol reads too: neither shows anywhere.
        answers = {name: self.ask("dave", "POST", path, {"reviewers": [name]}, 422) for name in ("ada", "carol", "nobody")}
        self.assertEqual({a["code"] for a in answers.values()}, {"bad-reviewer"}, answers)
        self.ask("dave", "POST", path, {"reviewers": ["bob"]}, 201)
        self.ask("carol", "POST", "repos/bob/tool/issues/1/comments", {"body": "Here"}, 201)
        self.ask("dave", "POST", path, {"reviewers": ["carol"]}, 201)
        # Whoever writes there knows whom to ask, but not who runs the server.
        self.ask("erin", "POST", path, {"reviewers": ["carol"]}, 201)
        self.assertEqual(self.ask("erin", "POST", path, {"reviewers": ["ada"]}, 422)["code"], "bad-reviewer")
        self.assertEqual(self.ask("bob", "PATCH", "repos/bob/tool/issues/1", {"assignees": ["ada"]}, 422)["code"], "not-assignable")
        self.ask("ada", "PATCH", "repos/bob/tool/issues/1", {"assignees": ["ada"]}, 201)


class Secrets(Case):
    def requests(self, pull, review, line):
        """Every address with something to read or to change, for this review and this comment."""
        own, api, repo = f"/api/blood-source/v1/{pull}", f"/api/v1/{pull}", pull.split("/pulls/")[0]
        words = {"body": "x", "event": "COMMENT", "verdict": "comment", "content": "eyes", "reviewers": ["dave"], "path": "a.txt", "side": "new", "first": 3, "new_position": 3}
        reading = [f"{api}/reviews", f"{api}/reviews/{review}", f"{api}/reviews/{review}/comments", f"{api}/reviews/{review}/comments/{line}", f"{own}/conversations", f"{own}/pending-review",
                   f"{own}/line-comments/{line}/revisions", f"{own}/reviews/{review}/revisions",
                   f"/api/v1/{repo}/issues/comments/{line}", f"/api/v1/{repo}/issues/comments/{line}/reactions"]
        writing = [("PATCH", f"/api/v1/{repo}/issues/comments/{line}"), ("DELETE", f"/api/v1/{repo}/issues/comments/{line}"),
                   ("POST", f"/api/v1/{repo}/issues/comments/{line}/reactions"), ("DELETE", f"/api/v1/{repo}/issues/comments/{line}/reactions"),
                   ("POST", f"{api}/reviews/{review}"), ("DELETE", f"{api}/reviews/{review}"), ("PUT", f"{api}/reviews/{review}"), ("POST", f"{api}/reviews/{review}/comments"),
                   ("DELETE", f"{api}/reviews/{review}/comments/{line}"), ("POST", f"{api}/reviews/{review}/dismissals"), ("POST", f"{api}/reviews/{review}/undismissals"),
                   ("POST", f"{api}/comments/{line}/replies"), ("POST", f"/api/v1/{repo}/pulls/comments/{line}/resolve"), ("POST", f"/api/v1/{repo}/pulls/comments/{line}/unresolve"),
                   ("POST", f"{own}/conversations/{line}/replies"), ("POST", f"{own}/conversations/{line}/resolve"), ("POST", f"{own}/conversations/{line}/unresolve"),
                   ("PATCH", f"{own}/line-comments/{line}"), ("DELETE", f"{own}/line-comments/{line}"), ("POST", f"{own}/line-comments/{line}/restore"),
                   ("POST", f"{own}/line-comments/{line}/reactions"), ("DELETE", f"{own}/line-comments/{line}/reactions"), ("PATCH", f"{own}/reviews/{review}")]
        general = [("POST", f"{api}/reviews"), ("POST", f"{api}/requested_reviewers"), ("DELETE", f"{api}/requested_reviewers"), ("POST", f"{own}/conversations"), ("PUT", f"{own}/pending-review"),
                   ("POST", f"{own}/pending-review"), ("DELETE", f"{own}/pending-review")]
        return [("GET", path, None) for path in reading], [(m, p, words) for m, p in writing], [(m, p, words) for m, p in general]

    def answer(self, who, method, path, body):
        status, text, headers = self.raw(who, method, path, body)
        return status, text, {k: v for k, v in headers.items() if k not in ("Date", "X-Request-Id")}

    def everything(self):
        """All rows that a request could have changed."""
        tables = ["issues", "reviews", "line_comments", "timeline", "events", "reactions", "revisions", "review_requests"]
        return [self.database((f"SELECT * FROM {t}",)) for t in tables]

    def test_a_private_repository_tells_nobody(self):
        pull = self.merge_request("hidden", private=True)
        review = self.ask("dave", "POST", f"{pull}/reviews", {"event": "COMMENT", "comments": [{"path": "a.txt", "body": "Hm", "new_position": 3}]})["id"]
        line = self.ask("dave", "GET", f"{pull}/reviews/{review}/comments")[0]["id"]
        reading, writing, general = self.requests(pull, review, line)
        for method, path, body in reading:
            self.assertEqual(self.raw("dave", method, path)[0], 200, path)
        before = self.everything()
        for method, path, body in [*reading, *writing, *general, ("GET", "/api/v1/repos/bob/hidden/reviewers", None)]:
            for who in (None, "carol"):
                hidden, never = self.answer(who, method, path, body), self.answer(who, method, path.replace("bob/hidden", "bob/absent"), body)
                self.assertEqual((hidden, hidden[0]), (never, 404), f"{method} {path} for {who}")
        self.assertEqual(self.everything(), before)

    def test_a_pending_review_tells_nobody(self):
        pull = self.merge_request()
        self.ask("dave", "POST", f"{pull}/reviews", {"event": "COMMENT", "body": "Public", "comments": [{"path": "a.txt", "body": "Hm", "new_position": 3}]})
        others = [None, "carol", "erin", "bob", "ada"]
        lists = [f"/api/v1/{pull}/reviews", f"/api/blood-source/v1/{pull}/conversations", f"/api/blood-source/v1/{pull}/pending-review"]
        before = {(who, path): self.answer(who, "GET", path, None) for who in others for path in lists}
        kept = self.everything()
        draft = self.ask("dave", "POST", f"{pull}/reviews", {"event": "PENDING", "body": "Secret", "comments": [{"path": "a.txt", "body": "Secret line", "new_position": 4}]})["id"]
        line = self.ask("dave", "GET", f"{pull}/reviews/{draft}/comments")[0]["id"]
        self.own("dave", "POST", f"{pull}/line-comments/{line}/reactions", {"content": "eyes"}, 204)
        self.own("dave", "POST", f"{pull}/conversations/{line}/replies", {"body": "To myself"}, 201)
        for (who, path), was in before.items():
            self.assertEqual(self.answer(who, "GET", path, None), was, f"{path} for {who}")
        # The rows of the merge request, its timeline and the events: nothing about it, not even that something changed.
        now = self.everything()
        for table in (0, 3, 4, 6, 7):
            self.assertEqual(now[table], kept[table])
        there, never = self.requests(pull, draft, line), self.requests(pull, 999999, NO_LINE)
        for a, b in zip(there[0] + there[1], never[0] + never[1]):
            if str(draft) not in a[1].split("/") and str(line) not in a[1].split("/"):
                continue
            for who in others:
                self.assertEqual(self.answer(who, *a), self.answer(who, *b), f"{a[0]} {a[1]} for {who}")
        self.assertEqual(self.everything(), now)
        self.ask("dave", "POST", f"{pull}/reviews/{draft}", {"event": "APPROVED"})
        self.assertEqual([r["body"] for r in self.ask(None, "GET", f"{pull}/reviews")], ["Public", "Secret"])


class Killed(Case):
    def test_a_review_is_there_as_a_whole_or_not_at_all(self):
        """`kill -9` while reviews are submitted, comments answered and deleted. What was answered with success is there."""
        pull = self.merge_request()
        chance = random.Random(4)
        promised = {}
        kills, end = 0, time.monotonic() + 90
        while kills < 8 or len(promised) <= 20:
            self.assertLess(time.monotonic(), end, (kills, len(promised)))
            stop = threading.Event()

            def work(who):
                while not stop.is_set():
                    try:
                        body = {"event": "PENDING", "comments": [{"path": "a.txt", "body": "x", "new_position": n} for n in (1, 2, 3)]}
                        made = self.ask(who, "POST", f"{pull}/reviews", body)["id"]
                        self.ask(who, "POST", f"{pull}/reviews/{made}", {"event": "COMMENT"})
                        promised[made] = 3
                        line = self.ask(who, "GET", f"{pull}/reviews/{made}/comments")[0]["id"]
                        self.ask(who, "POST", f"{pull}/comments/{line}/replies", {"body": "y"}, 201)
                        promised[made] = 4
                    except (OSError, repos.http.client.HTTPException):
                        return

            with concurrent.futures.ThreadPoolExecutor(3) as pool:
                workers = [pool.submit(work, who) for who in ("bob", "dave", "carol")]
                try:
                    time.sleep(0.2 + chance.random() * 0.6)
                    self.server.stop(signal.SIGKILL)
                finally:
                    stop.set()
                for worker in workers:
                    worker.result()
            kills += 1
            self.server = self.serve()
            submitted = "SELECT id FROM reviews WHERE state <> 'pending'"
            count = lambda words: self.database((words,))[0][0]
            reviews = count(f"SELECT count(*) FROM ({submitted})")
            self.assertEqual(count("SELECT count(*) FROM events WHERE kind = 'merge.reviewed'"), reviews)
            self.assertEqual(count("SELECT count(*) FROM timeline WHERE kind = 'review'"), reviews)
            self.assertEqual(count(f"SELECT count(*) FROM line_comments WHERE deleted_at IS NULL AND review_id IN ({submitted})"), self.counted())
            self.assertEqual(count("SELECT count(*) FROM reviews WHERE state = 'pending' AND id IN (SELECT review_id FROM line_comments GROUP BY review_id HAVING count(*) % 3 <> 0)"), 0)
            there = dict(self.database((f"SELECT review_id, count(*) FROM line_comments WHERE review_id IN ({submitted}) GROUP BY review_id",)))
            for review, comments in promised.items():
                self.assertGreaterEqual(there.get(review, 0), comments)
        self.assertGreater(len(promised), 20)


if __name__ == "__main__":
    accounts.main(__name__)
