#!/usr/bin/env python3
"""Reviews of merge requests and comments at lines from outside: every answer compared with the published
descriptions of Forgejo's and Gitea's API, and what others learn of them.

    tests/reviews/run.py [binary] [name...]    the tests whose name contains one of the names

shapes.json has the fields that the two descriptions name together, and nothing else of them. The merge requests
are written into the database, between commits that the real git made. Python's standard library and git only.
"""

import json
import sqlite3
import sys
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

    def test_the_head_moves(self):
        pull = self.merge_request()
        comments = [{"path": "a.txt", "body": "x", "new_position": 3}, {"path": "a.txt", "body": "y", "new_position": 10, "extra_lines_count": 1}]
        review = self.ask("dave", "POST", f"{pull}/reviews", {"event": "APPROVED", "comments": comments})
        one, first = f"{pull}/reviews/{review['id']}", self.head
        places = lambda: [(c["position"], c["commit_id"]) for c in self.ask(None, "GET", f"{one}/comments", shape=["PullReviewComment"])]
        self.assertEqual(places(), [(3, first), (10, first)])
        text = "".join(LINES).replace("line 3\n", "third\n")
        second = self.change("tool", "a.txt", "new\nnew too\n" + text.replace("third", "3rd"))
        # Let the merge worker see the real Git update. A synthetic head in
        # SQLite can be replaced while these requests run.
        end = time.monotonic() + 60
        while (head := self.database(("SELECT head_commit FROM merge_requests WHERE issue_id = ?", self.issue))) != [(second,)]:
            self.assertLess(time.monotonic(), end, f"expected head {second}, saw {head}")
            time.sleep(0.05)
        # The first one is outdated: it keeps its line, in the commit that has it.
        self.assertEqual(places(), [(3, first), (12, second)])
        self.assertTrue(self.ask(None, "GET", one)["stale"])


class OnlyGitea(Case):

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


if __name__ == "__main__":
    accounts.main(__name__)
