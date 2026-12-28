#!/usr/bin/env python3
"""Issues, privacy and repository settings checked against published API descriptions.

    tests/issues/run.py [binary] [name...]    the tests whose name contains one of the names


The shapes are in tests/repos/shapes.json. Python's standard library only.
"""

import json
import re
import sqlite3
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from repos import run as repos  # noqa: E402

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


class Settings(Case):
    def test_settings_are_in_the_repository(self):
        made = self.create()
        on = ["has_issues", "has_pull_requests", "has_projects", "allow_merge_commits", "allow_rebase", "allow_rebase_explicit", "allow_squash_merge", "allow_fast_forward_only_merge",
              "allow_rebase_update", "allow_merge_update", "has_code", "default_allow_maintainer_edit"]
        off = ["allow_manual_merge", "autodetect_manual_merge", "default_delete_branch_after_merge", "ignore_whitespace_conflicts", "has_wiki", "has_wiki_contents", "globally_editable_wiki", "has_actions"]
        self.assertEqual(([made[k] for k in on], [made[k] for k in off]), ([True] * len(on), [False] * len(off)))
        self.assertEqual([made[k] for k in ("default_merge_style", "default_update_style", "projects_mode", "issues_creation_restriction", "pull_requests_creation_restriction")],
                         ["merge", "merge", "repo", "reader", "reader"])
        self.assertEqual([made[k] for k in ("branch_count", "default_target_branch", "licenses", "squash_merge_commit_message", "mirror_last_sync_at")], [0, "", None, "", "0001-01-01T00:00:00Z"])
        self.assertFalse(any(made["internal_tracker"][k] for k in ("enable_time_tracker", "enable_issue_dependencies", "allow_only_contributors_to_track_time")))

        turn = {k: False for k in on if k not in ("allow_merge_update", "has_code", "allow_squash_merge", "has_issues")} | {k: True for k in off if "wiki" not in k}
        turn |= {"default_merge_style": "squash", "description": "new"}
        changed = self.ask("bob", "PATCH", ONE, turn, 200, "Repository")
        self.assertEqual({k: changed[k] for k in turn}, turn)
        self.assertEqual(self.ask(None, "GET", ONE), {**changed, "permissions": {"admin": False, "push": False, "pull": True}})

        # What we would not keep to is refused, and then nothing else changes either.
        for body, code in [({"allow_squash_merge": False}, "no-merge-method"), ({"default_merge_style": "rebase"}, "usual-method-off"), ({"default_merge_style": "octopus"}, "bad-merge-style"),
                           ({"default_update_style": "rebase"}, "update-method-off"), ({"default_update_style": "x"}, "bad-update-style"), ({"has_code": False}, "not-possible-yet"),
                           ({"allow_merge_update": False}, "not-possible-yet"), ({"projects_mode": "all"}, "not-possible-yet"), ({"squash_merge_commit_message": "x"}, "not-possible-yet"),
                           ({"pull_requests_creation_restriction": "writer"}, "not-possible-yet"), ({"internal_tracker": {"enable_time_tracker": True}}, "not-possible-yet"),
                           ({"internal_tracker": {"enable_issue_dependencies": True}}, "not-possible-yet"), ({"external_tracker": {"external_tracker_url": "x"}}, "not-possible-yet"),
                           ({"has_wiki": True}, "not-there-yet"), ({"globally_editable_wiki": True}, "not-there-yet"), ({"mirror_token": "x"}, "no-mirrors"), ({"has_packages": True}, "not-there-yet")]:
            self.assertEqual(self.ask("bob", "PATCH", ONE, {**body, "description": "lost", "has_projects": True}, 422)["code"], code, body)
        self.assertEqual(self.ask("bob", "GET", ONE), changed)
        self.ask("bob", "PATCH", ONE, {"internal_tracker": {"enable_time_tracker": False}, "has_wiki": False, "projects_mode": "repo", "external_wiki": None})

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
                  "issues/1/labels", "issues/1/assets", "issues/1/assignees/bob", "times", "issues?created_by=bob"]
        others = [None, "carol"]
        before = {(who, p): answer(who, p) for who in others for p in paths}

        hidden = "repos/bob/hidden"
        wide = {"color": "ee0701"}
        label = self.ask("bob", "POST", f"{hidden}/labels", {"name": "secret", **wide}, 201)["id"]
        mile = self.ask("bob", "POST", f"{hidden}/milestones", {"title": "secret"}, 201)["id"]
        self.open("Secret and public", repo=hidden, body="for @carol", labels=[label], milestone=mile)
        said = self.ask("bob", "POST", f"{hidden}/issues/1/comments", {"body": "secret @carol, bob/open#1"}, 201)["id"]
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


# Written once for all runs, so that the numbers can be compared.
if __name__ == "__main__":
    accounts.main(__name__)
