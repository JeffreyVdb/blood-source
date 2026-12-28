#!/usr/bin/env python3
"""Protected branches and checks of commits, with the real git over HTTP and SSH, and through the API.

    tests/protection/run.py [binary] [name...]    the tests whose name contains one of the names

Every test has a directory and a server of its own (see tests/git/world.py). Python's standard library,
git and OpenSSH only.
"""

import concurrent.futures
import os
import select
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import stops  # noqa: E402
from accounts import run as accounts  # noqa: E402
from git.world import SSHD, World  # noqa: E402
from repos.run import differences  # noqa: E402

ONE = "repos/bob/tool"
RULES = f"{ONE}/branch_protections"


class Case(accounts.unittest.TestCase):
    maxDiff = None

    def world(self, people=("ada", "bob", "carol", "dave"), **more):
        temporary = tempfile.TemporaryDirectory(prefix="bs-prot-", ignore_cleanup_errors=True)
        self.addCleanup(temporary.cleanup)
        w = World(Path(temporary.name).resolve(), people=people, **more)
        self.addCleanup(w.close)
        w.start()
        return w

    def tool(self, w):
        """`bob/tool` with one commit on `main`. Carol may write to it and Dave read it."""
        made = w.create("tool")["id"]
        here = w.make()
        w.git("bob", "push", "-q", w.url("bob/tool", "bob", "http"), "main", cwd=here)
        w.ask("bob", "PUT", f"{ONE}/collaborators/carol", {"permission": "write"}, 204)
        w.ask("bob", "PUT", f"{ONE}/collaborators/dave", {"permission": "read"}, 204)
        return made, here

    def shaped(self, value, shape):
        self.assertEqual(differences(value, shape), [])
        return value

    def refused(self, w, who, method, path, body, status, code):
        answer = w.ask(who, method, path, body, status)
        self.assertEqual(answer["code"], code, answer)
        return answer["message"]


class Pushing(Case):
    def push(self, w, who, way, here, *words, says=None):
        """Pushes, and expects a refusal with `says` in what the terminal shows, or else success."""
        r = w.git(who, "push", w.url("bob/tool", who, way), *words, cwd=here, ok=says is None)
        if says:
            self.assertIn(says, " ".join(line.removeprefix("remote:").strip() for line in r.stderr.splitlines()))

    def rules(self, way):
        w = self.world(ssh=way == "ssh")
        made, here = self.tool(w)
        first = w.git(None, "rev-parse", "HEAD", cwd=here).stdout.strip()
        rule = self.shaped(w.ask("bob", "POST", RULES, {"rule_name": "main", "enable_push": False}, 201), "BranchProtection")
        self.assertEqual((rule["rule_name"], rule["enable_push"], rule["enable_force_push"], rule["enable_deletion"]), ("main", False, False, False))
        change = lambda **wish: w.ask("bob", "PATCH", f"{RULES}/main", wish, 200)  # noqa: E731

        # Pushing: not even the owner and the administrator of the site. Other branches are free.
        second = w.commit(here, "second")
        for who in ("bob", "ada", "carol"):
            self.push(w, who, way, here, "main", says='The branch "main" is protected, and you may not push to it.')
        self.assertEqual(w.check(made)["refs/heads/main"], first)
        self.push(w, "carol", way, here, "main:topic")
        # One refusal refuses all.
        self.push(w, "carol", way, here, "main:other", "main:main", says="is protected")
        self.assertNotIn("refs/heads/other", w.check(made))

        # Only those in the list.
        change(enable_push=True, enable_push_whitelist=True, push_whitelist_usernames=["carol"])
        self.push(w, "bob", way, here, "main", says="you may not push to it")
        self.push(w, "carol", way, here, "main")
        self.assertEqual(w.check(made)["refs/heads/main"], second)

        # Rewriting.
        w.git(None, "commit", "-q", "--amend", "-m", "again", cwd=here)
        third = w.git(None, "rev-parse", "HEAD", cwd=here).stdout.strip()
        self.push(w, "carol", way, here, "--force", "main", says="its history cannot be rewritten")
        change(enable_force_push=True, enable_force_push_allowlist=True, force_push_allowlist_usernames=["bob"])
        self.push(w, "carol", way, here, "--force", "main", says="its history cannot be rewritten")
        change(enable_force_push_allowlist=False)
        self.push(w, "carol", way, here, "--force", "main")
        self.assertEqual(w.check(made)["refs/heads/main"], third)

        # Creating and deleting, with a pattern.
        w.ask("bob", "POST", RULES, {"rule_name": "release/*", "enable_push": True, "enable_push_whitelist": True, "push_whitelist_usernames": ["bob"]}, 201)
        self.push(w, "carol", way, here, "main:release/1", says="you may not create this branch")
        self.push(w, "bob", way, here, "main:release/1")
        self.push(w, "carol", way, here, "main:release/1/deeper-is-no-match-but-in-the-way", says="")
        self.push(w, "bob", way, here, ":release/1", says="you may not delete it")
        w.ask("bob", "PATCH", f"{RULES}/release%2F%2A", {"enable_deletion": True, "enable_deletion_allowlist": True, "deletion_allowlist_usernames": ["carol"]})
        self.push(w, "bob", way, here, ":release/1", says="you may not delete it")
        self.push(w, "carol", way, here, ":release/1")
        self.assertNotIn("refs/heads/release/1", w.check(made))

        # Files.
        change(protected_file_patterns="secret/**;*.lock")
        (here / "secret").mkdir()
        (here / "secret" / "key").write_text("x")
        w.commit(here, "with a secret")
        self.push(w, "carol", way, here, "main", says='these files cannot be changed in it: "secret/key"')
        self.push(w, "carol", way, here, "main:elsewhere")
        w.git(None, "reset", "-q", "--hard", "HEAD~1", cwd=here)
        w.commit(here, "without")
        self.push(w, "carol", way, here, "main")
        change(protected_file_patterns="", unprotected_file_patterns="docs/**", enable_push=False)
        (here / "docs").mkdir()
        (here / "docs" / "a").write_text("x")
        w.git(None, "add", "-A", cwd=here)
        w.git(None, "commit", "-q", "-m", "docs", cwd=here)
        self.push(w, "carol", way, here, "main")
        w.commit(here, "not only docs")
        self.push(w, "carol", way, here, "main", says="you may not push to it")

        # Without the rule, everything goes again.
        w.ask("bob", "DELETE", f"{RULES}/main", None, 204)
        self.push(w, "carol", way, here, "main")
        w.check(made)

    def test_over_http(self):
        self.rules("http")

    def test_over_ssh(self):
        self.rules("ssh")

    def test_through_the_api(self):
        w = self.world(ssh=False)
        made, _ = self.tool(w)
        w.ask("bob", "POST", f"{ONE}/branches", {"new_branch_name": "release/1"}, 201)
        w.ask("bob", "POST", f"{ONE}/branches", {"new_branch_name": "free"}, 201)
        for name in ("main", "release/*"):
            w.ask("bob", "POST", RULES, {"rule_name": name}, 201)
        before = w.check(made)
        protected = "branch-protected"
        self.assertIn("protected", self.refused(w, "bob", "POST", f"{ONE}/contents/new", {"content": "eA==", "branch": "main"}, 403, protected))
        self.refused(w, "bob", "POST", f"{ONE}/contents", {"files": [{"operation": "create", "path": "n", "content": ""}], "branch": "release/1"}, 403, protected)
        self.refused(w, "ada", "POST", f"{ONE}/branches", {"new_branch_name": "release/2"}, 403, protected)
        self.refused(w, "bob", "DELETE", f"{ONE}/branches/release%2F1", None, 403, protected)
        # Renaming deletes one name and creates another.
        self.refused(w, "bob", "PATCH", f"{ONE}/branches/release%2F1", {"name": "loose"}, 403, protected)
        self.refused(w, "bob", "PATCH", f"{ONE}/branches/free", {"name": "release/3"}, 403, protected)
        self.refused(w, "bob", "PATCH", f"{ONE}/branches/main", {"name": "trunk"}, 403, protected)
        self.assertEqual(w.check(made), before)
        self.assertEqual(w.ask("bob", "GET", ONE)["default_branch"], "main")
        w.ask("bob", "PATCH", f"{ONE}/branches/free", {"name": "freer"}, 204)
        # The new name of the default branch can be protected too.
        w.ask("bob", "PATCH", f"{RULES}/main", {"enable_deletion": True})
        w.ask("bob", "POST", RULES, {"rule_name": "trunk"}, 201)
        self.refused(w, "bob", "PATCH", f"{ONE}/branches/main", {"name": "trunk"}, 403, protected)
        w.ask("bob", "PATCH", f"{ONE}/branches/main", {"name": "stem"}, 204)
        self.assertEqual(w.ask("bob", "GET", ONE)["default_branch"], "stem")
        # Making another branch the default changes no branch, so no rule is in the way.
        w.ask("bob", "PATCH", ONE, {"default_branch": "release/1"})
        w.check(made)


class Rules(Case):
    def test_branches_say_what_holds(self):
        w = self.world(ssh=False)
        self.tool(w)
        free = w.ask("carol", "GET", f"{ONE}/branches/main")
        self.assertEqual((free["protected"], free["user_can_push"], free["user_can_merge"], free["effective_branch_protection_name"]), (False, True, True, ""))
        w.ask("bob", "POST", RULES, {"rule_name": "ma*", "enable_push": True, "enable_push_whitelist": True, "push_whitelist_usernames": ["bob"],
                                     "required_approvals": 2, "enable_status_check": True, "status_check_contexts": ["ci/*"]}, 201)
        for who, push, merge, name in (("bob", True, True, "ma*"), ("carol", False, True, "ma*"), ("dave", False, False, "")):
            for b in (w.ask(who, "GET", f"{ONE}/branches/main"), w.ask(who, "GET", f"{ONE}/branches")[0]):
                self.shaped(b, "Branch")
                self.assertEqual((b["protected"], b["user_can_push"], b["user_can_merge"], b["effective_branch_protection_name"]), (True, push, merge, name), who)
                self.assertEqual((b["required_approvals"], b["enable_status_check"], b["status_check_contexts"]), (2, True, ["ci/*"]))

    def test_order(self):
        w = self.world(ssh=False)
        self.tool(w)
        ids = [w.ask("bob", "POST", RULES, {"rule_name": name, "enable_push": push}, 201)["id"] for name, push in (("m*", False), ("*n", True), ("priority", False))]
        names = lambda: [(r["rule_name"], r["priority"]) for r in w.ask("bob", "GET", RULES)]  # noqa: E731
        self.assertEqual(names(), [("priority", 3), ("m*", 1), ("*n", 2)], "names come before patterns")
        self.assertFalse(w.ask("bob", "GET", f"{ONE}/branches/main")["user_can_push"])
        w.ask("bob", "POST", f"{RULES}/priority", {"ids": [ids[1], ids[0], ids[2]]}, 204)
        self.assertEqual(names(), [("priority", 3), ("*n", 1), ("m*", 2)])
        self.assertTrue(w.ask("bob", "GET", f"{ONE}/branches/main")["user_can_push"])
        self.refused(w, "bob", "POST", f"{RULES}/priority", {"ids": [ids[0], ids[0]]}, 422, "bad-rule-order")
        self.refused(w, "carol", "POST", f"{RULES}/priority", {"ids": ids}, 403, "no-permission")
        # A rule can be called like that address.
        self.assertEqual(w.ask("bob", "GET", f"{RULES}/priority")["rule_name"], "priority")

    def test_nothing_is_stored_that_does_not_hold(self):
        w = self.world(ssh=False)
        self.tool(w)
        w.ask("bob", "POST", RULES, {"rule_name": "kept", "required_approvals": 1}, 201)
        kept = w.ask("bob", "GET", f"{RULES}/kept")
        for field, on in (("block_on_codeowner_reviews", True), ("require_merge_queue", True), ("merge_queue", {"max_entries_to_build": 5})):
            for method, path, more in (("POST", RULES, {"rule_name": "new"}), ("PATCH", f"{RULES}/kept", {})):
                message = self.refused(w, "bob", method, path, {**more, "required_approvals": 5, field: on}, 422, "rule-not-enforced")
                self.assertIn(field, message)
            # Off is fine, as clients send it that read a rule and write it back.
            w.ask("bob", "PATCH", f"{RULES}/kept", {field: None if field == "merge_queue" else False})
        one, other = {"apply_to_admins": True}, {"block_admin_merge_override": True}
        self.refused(w, "bob", "PATCH", f"{RULES}/kept", {**one, "block_admin_merge_override": False}, 422, "fields-contradict")
        for body, code in (({"rule_name": "kept"}, "rule-exists"), ({"rule_name": "a?"}, "bad-pattern"), ({"rule_name": "x", "protected_file_patterns": "[a]"}, "bad-file-patterns"),
                           ({"rule_name": "x", "push_whitelist_teams": ["Owners"]}, "no-roles-here"), ({"rule_name": "x", "push_whitelist_usernames": ["nobody"]}, "no-such-account"),
                           ({"rule_name": "x", "required_approvals": -1}, "bad-field")):
            status, text, _ = w.raw("POST", f"/api/v1/{RULES}", accounts.json.dumps(body), Authorization="token " + w.tokens["bob"])
            self.assertIn(status, (409, 422), text)
            self.assertEqual(accounts.json.loads(text)["code"], code)
        left = w.ask("bob", "GET", RULES)
        self.assertEqual([r["rule_name"] for r in left], ["kept"])
        self.assertEqual({k: v for k, v in left[0].items() if k != "updated_at"}, {k: v for k, v in kept.items() if k != "updated_at"})
        # Both names of the one switch.
        for wish in (one, other, {**one, **other}):
            r = w.ask("bob", "PATCH", f"{RULES}/kept", wish)
            self.assertEqual((r["apply_to_admins"], r["block_admin_merge_override"]), (True, True))
            w.ask("bob", "PATCH", f"{RULES}/kept", {k: False for k in wish})
        r = w.ask("bob", "PATCH", f"{RULES}/kept", {"enable_bypass_allowlist": True, "bypass_allowlist_usernames": ["carol"]})
        self.assertEqual((r["enable_bypass_allowlist"], r["bypass_allowlist_usernames"]), (True, ["carol"]))

    def test_roles_of_an_organisation(self):
        w = self.world(ssh=False)
        w.ask("bob", "POST", "orgs", {"username": "acme"}, 201)
        teams = {t["name"]: t["id"] for t in w.ask("bob", "GET", "orgs/acme/teams")}
        w.ask("bob", "PUT", f"teams/{teams['Writers']}/members/carol", None, 204)
        w.ask("bob", "POST", "orgs/acme/repos", {"name": "tool", "private": True, "auto_init": True}, 201)
        rule = w.ask("bob", "POST", "repos/acme/tool/branch_protections", {"rule_name": "main", "enable_push": True, "enable_push_whitelist": True, "push_whitelist_teams": ["Owners"]}, 201)
        self.assertEqual(rule["push_whitelist_teams"], ["Owners"])
        body = {"content": "eA==", "branch": "main"}
        self.refused(w, "carol", "POST", "repos/acme/tool/contents/a", body, 403, "branch-protected")
        w.ask("bob", "POST", "repos/acme/tool/contents/b", body, 201)
        w.ask("bob", "PATCH", "repos/acme/tool/branch_protections/main", {"push_whitelist_teams": ["Writers"]})
        w.ask("carol", "POST", "repos/acme/tool/contents/a", body, 201)
        w.ask("bob", "POST", "repos/acme/tool/contents/c", body, 201)


    def test_roles_after_a_transfer(self):
        """A rule names the roles of one organisation. In another one they mean nobody, and never everybody."""
        w = self.world(ssh=False)
        for name in ("acme", "guild"):
            w.ask("bob", "POST", "orgs", {"username": name}, 201)
        teams = {t["name"]: t["id"] for t in w.ask("bob", "GET", "orgs/guild/teams")}
        w.ask("bob", "PUT", f"teams/{teams['Writers']}/members/carol", None, 204)
        w.ask("bob", "POST", "orgs/acme/repos", {"name": "tool", "private": True, "auto_init": True}, 201)
        w.ask("bob", "PUT", "repos/acme/tool/collaborators/dave", {"permission": "write"}, 204)
        lists = {"enable_push": True, "enable_push_whitelist": True, "push_whitelist_teams": ["Writers"], "enable_merge_whitelist": True, "merge_whitelist_teams": ["Writers"]}
        w.ask("bob", "POST", "repos/acme/tool/branch_protections", {"rule_name": "main", **lists}, 201)
        w.ask("bob", "POST", "repos/acme/tool/branch_protections", {"rule_name": "both", **lists, "push_whitelist_usernames": ["dave"]}, 201)
        w.ask("bob", "POST", "repos/acme/tool/transfer", {"new_owner": "guild"}, 202)
        rules = {r["rule_name"]: r for r in w.ask("bob", "GET", "repos/guild/tool/branch_protections")}
        for name, people in (("main", []), ("both", ["dave"])):
            rule = rules[name]
            self.assertEqual((rule["enable_push_whitelist"], rule["push_whitelist_teams"], rule["push_whitelist_usernames"]), (True, [], people))
            self.assertEqual((rule["enable_merge_whitelist"], rule["merge_whitelist_teams"]), (True, []))
        body = {"content": "eA==", "branch": "main"}
        for who in ("carol", "dave", "bob"):
            self.refused(w, who, "POST", "repos/guild/tool/contents/a", body, 403, "branch-protected")


class Tightening(Case):
    """Once the change of a rule has its answer, nothing changes that it forbids, on whatever way."""

    def held(self, w, gate, made, change, tighten):
        answer, at_the_answer, after = gate.tightened(change, tighten, lambda: w.refs(made))
        self.assertEqual(at_the_answer, after)
        return answer, after

    def test_what_the_server_changes_itself(self):
        w = self.world(ssh=False)
        gate = w.gate()
        self.assertEqual(w.server.stop(), 0)
        w.start(**gate.before_update_ref())
        made, here = self.tool(w)
        w.git(None, "checkout", "-q", "-b", "topic", cwd=here)
        w.commit(here, "topic")
        w.git("carol", "push", "-q", w.url("bob/tool", "carol", "http"), "topic", cwd=here)
        n = w.ask("carol", "POST", f"{ONE}/pulls", {"title": "t", "base": "main", "head": "topic"}, 201)["number"]
        tags = lambda pattern: lambda: w.ask("bob", "POST", f"{ONE}/tag_protections", {"name_pattern": pattern}, 201)  # noqa: E731
        branches = lambda name: lambda: w.ask("bob", "POST", RULES, {"rule_name": name}, 201)  # noqa: E731

        tag = lambda name: ("POST", f"{ONE}/tags", {"tag_name": name, "target": "main"})  # noqa: E731
        _, refs = self.held(w, gate, made, lambda: w.ask("carol", *tag("v1"), 201), tags("v*"))
        self.assertIn("refs/tags/v1", refs)
        self.refused(w, "carol", *tag("v2"), 403, "tag-protected")

        branch = lambda name: ("POST", f"{ONE}/branches", {"new_branch_name": name, "old_ref_name": "main"})  # noqa: E731
        self.held(w, gate, made, lambda: w.ask("carol", *branch("release/1"), 201), branches("release/*"))
        self.refused(w, "carol", *branch("release/2"), 403, "branch-protected")

        # A rule that is there and gets stricter, with a merge and then with a file.
        w.ask("bob", "POST", RULES, {"rule_name": "main", "enable_push": True}, 201)
        stricter = lambda wish: lambda: w.ask("bob", "PATCH", f"{RULES}/main", wish, 200)  # noqa: E731
        self.held(w, gate, made, lambda: w.ask("carol", "POST", f"{ONE}/pulls/{n}/merge", {"Do": "merge"}, 200), stricter({"required_approvals": 1}))
        file = lambda name: ("POST", f"{ONE}/contents/{name}", {"content": "eA==", "branch": "main"})  # noqa: E731
        self.held(w, gate, made, lambda: w.ask("carol", *file("one"), 201), stricter({"enable_push": False}))
        self.refused(w, "carol", *file("two"), 403, "branch-protected")

        # A kill with both of them waiting. The rule has no answer and is not there. The Git that waits is ended by the
        # next server at the latest, before that one changes any rule.
        before = w.check(made)
        gate.close()
        asked = [tag("x1"), ("POST", f"{ONE}/tag_protections", {"name_pattern": "x*"})]
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            try:
                first = pool.submit(w.ask, "carol", *asked[0])
                gate.until_reached(first.done)
                second = pool.submit(w.ask, "bob", *asked[1])
                concurrent.futures.wait([second], timeout=0.5)
                self.assertFalse(second.done())
                w.server.kill()
                for one in (first, second):
                    self.assertIsNotNone(one.exception(timeout=30))
                w.start(**gate.before_update_ref())
                self.assertEqual([r["name_pattern"] for r in w.ask("bob", "GET", f"{ONE}/tag_protections")], ["v*"])
                w.ask("bob", *asked[1], 201)
            finally:
                gate.open()
        self.assertEqual(w.check(made), before)
        self.refused(w, "carol", *asked[0], 403, "tag-protected")

    def test_rights_that_end_between_the_question_and_the_answer(self):
        """Taking a right away waits for nobody. So it is asked for again when the change is written down."""
        w = self.world(ssh=False)
        gate = w.gate()
        self.assertEqual(w.server.stop(), 0)
        w.start(**gate.before_update_ref())
        made, _ = self.tool(w)
        w.ask("bob", "POST", f"{ONE}/tags", {"tag_name": "v1", "target": "main"}, 201)
        before = w.check(made)
        # What is deleted is kept under another name first. That is a call of Git between the two.
        gate.close()
        with concurrent.futures.ThreadPoolExecutor(1) as pool:
            try:
                deleting = pool.submit(w.ask, "carol", "DELETE", f"{ONE}/tags/v1", None, 403)
                gate.until_reached(deleting.done)
                w.ask("bob", "PUT", f"{ONE}/collaborators/carol", {"permission": "read"}, 204)
            finally:
                gate.open()
            self.assertEqual(deleting.result()["code"], "no-permission")
        self.assertEqual(w.check(made), before)

    def pushes(self, way):
        w = self.world(ssh=way == "ssh")
        gate = w.gate()
        gate.after_the_hook()
        made, here = self.tool(w)
        push = lambda ref, ok=True: lambda: w.git("carol", "push", w.url("bob/tool", "carol", way), f"main:{ref}", cwd=here, ok=ok)  # noqa: E731
        _, refs = self.held(w, gate, made, push("refs/tags/v1"), lambda: w.ask("bob", "POST", f"{ONE}/tag_protections", {"name_pattern": "v*"}, 201))
        self.assertIn("refs/tags/v1", refs)
        self.assertIn("may not", push("refs/tags/v2", ok=False)().stderr)
        w.commit(here, "more")
        _, refs = self.held(w, gate, made, push("main"), lambda: w.ask("bob", "POST", RULES, {"rule_name": "main", "enable_push": False}, 201))
        w.commit(here, "even more")
        self.assertIn("may not push to it", push("main", ok=False)().stderr)
        self.assertEqual(w.check(made), refs)

        # Killed while a push waits. Its Git is ended by the next server at the latest, so nothing of it comes after the rule.
        gate.close()
        job = w.start_git("carol", "push", w.url("bob/tool", "carol", way), "main:refs/tags/x1", cwd=here)
        try:
            gate.until_reached(lambda: job.poll() is not None)
            w.server.kill()
            w.start()
            w.ask("bob", "POST", f"{ONE}/tag_protections", {"name_pattern": "x*"}, 201)
        finally:
            gate.open()
            job.communicate(timeout=60)
        self.assertEqual(w.check(made), refs)
        self.assertIn("may not", push("refs/tags/x1", ok=False)().stderr)

    def test_pushes_over_http(self):
        self.pushes("http")

    def test_pushes_over_ssh(self):
        self.pushes("ssh")


class Merging(Case):
    """What approvals are good for."""

    def branch(self, w, here, name, files, start="main", who="carol"):
        w.git(None, "checkout", "-q", "-B", name, start, cwd=here)
        for path in files:
            (here / path).write_text(f"{path}\n")
            w.git(None, "add", "-A", cwd=here)
            w.git(None, "commit", "-q", "-m", path, cwd=here)
        w.git(who, "push", "-q", "--force", w.url("bob/tool", who, "http"), name, cwd=here)

    def test_an_approval_is_for_one_base(self):
        w = self.world(ssh=False)
        _, here = self.tool(w)
        w.ask("bob", "PUT", f"{ONE}/collaborators/dave", {"permission": "write"}, 204)
        w.ask("bob", "POST", RULES, {"rule_name": "main", "required_approvals": 1, "block_on_rejected_reviews": True, "apply_to_admins": True}, 201)
        self.branch(w, here, "dev", ["large"])
        self.branch(w, here, "fix", ["small"], "dev")
        n = w.ask("carol", "POST", f"{ONE}/pulls", {"title": "t", "base": "dev", "head": "fix"}, 201)["number"]
        one = f"{ONE}/pulls/{n}"
        w.ask("dave", "POST", f"{one}/reviews", {"event": "APPROVED", "body": "ok"}, 200)
        stale = lambda: [r["stale"] for r in w.ask("bob", "GET", f"{one}/reviews")]
        self.assertEqual(stale(), [False])
        w.ask("carol", "PATCH", one, {"base": "main"}, 201)
        self.assertEqual(stale(), [True])
        self.refused(w, "carol", "POST", f"{one}/merge", {"Do": "merge"}, 405, "approvals-missing")
        # Back where it was given for, it counts again. A wish for changes goes along everywhere.
        w.ask("carol", "PATCH", one, {"base": "dev"}, 201)
        self.assertEqual(stale(), [False])
        w.ask("dave", "POST", f"{one}/reviews", {"event": "REQUEST_CHANGES", "body": "no"}, 200)
        w.ask("carol", "PATCH", one, {"base": "main"}, 201)
        w.ask("bob", "POST", f"{one}/reviews", {"event": "APPROVED"}, 200)
        self.refused(w, "carol", "POST", f"{one}/merge", {"Do": "merge"}, 405, "changes-asked")
        w.ask("dave", "POST", f"{one}/reviews", {"event": "APPROVED"}, 200)
        w.ask("carol", "POST", f"{one}/merge", {"Do": "merge"}, 200)

    def test_whoever_pushed_last(self):
        w = self.world(ssh=False)
        _, here = self.tool(w)
        w.ask("bob", "PUT", f"{ONE}/collaborators/dave", {"permission": "write"}, 204)
        rule = w.ask("bob", "POST", RULES, {"rule_name": "main", "required_approvals": 1}, 201)
        self.assertIs(rule["ignore_pusher_approvals"], False)
        self.branch(w, here, "fix", ["one"])
        self.branch(w, here, "own", ["two"], who="dave")
        for head in ("fix", "own"):
            n = w.ask("carol", "POST", f"{ONE}/pulls", {"title": head, "base": "main", "head": head}, 201)["number"]
            if head == "fix":
                # Dave adds something to it, and approves that.
                self.branch(w, here, "fix", ["more"], "fix", who="dave")
            w.ask("bob", "GET", f"{ONE}/pulls/{n}")
            w.ask("dave", "POST", f"{ONE}/pulls/{n}/reviews", {"event": "APPROVED"}, 200)
        self.assertIs(w.ask("bob", "PATCH", f"{RULES}/main", {"ignore_pusher_approvals": True}, 200)["ignore_pusher_approvals"], True)
        for n in (1, 2):
            self.refused(w, "carol", "POST", f"{ONE}/pulls/{n}/merge", {"Do": "merge"}, 405, "approvals-missing")
        w.ask("bob", "POST", f"{ONE}/pulls/1/reviews", {"event": "APPROVED"}, 200)
        w.ask("carol", "POST", f"{ONE}/pulls/1/merge", {"Do": "merge"}, 200)
        w.ask("bob", "PATCH", f"{RULES}/main", {"ignore_pusher_approvals": False}, 200)
        w.ask("carol", "POST", f"{ONE}/pulls/2/merge", {"Do": "merge"}, 200)


class Signing(Case):
    """Branches that only take signed commits, and the commits that the server signs."""

    def sign(self, w, here, who, address=None, key=None, **more):
        """From here on, commits in this clone are by `who` and signed with their key."""
        address = address or f"{who}@example.org"
        for name, value in {"user.name": who, "user.email": address, "gpg.format": "ssh", "user.signingkey": key or w.key(who), "commit.gpgsign": "true", **more}.items():
            w.git(None, "config", name, value, cwd=here)
        # The helper of these tests names the people in the environment, which would win.
        self.names = {f"GIT_{role}_{part}": value for role in ("AUTHOR", "COMMITTER") for part, value in (("NAME", who), ("EMAIL", address))}

    def commit(self, w, here, text, **more):
        (here / text).write_text(text)
        w.git(None, "add", "-A", cwd=here)
        w.git(None, "commit", "-q", "-m", text, cwd=here, **{**self.names, **more})
        return w.git(None, "rev-parse", "HEAD", cwd=here).stdout.strip()

    def push(self, w, who, here, *words, says=None, way="http"):
        r = w.git(who, "push", w.url("bob/tool", who, way), *words, cwd=here, ok=says is None)
        if says:
            self.assertIn(says, " ".join(line.removeprefix("remote:").strip() for line in r.stderr.splitlines()))

    def verification(self, w, id, who="dave"):
        return self.shaped(w.ask(who, "GET", f"{ONE}/git/commits/{id}"), "Commit")["commit"]["verification"]

    def by_git(self, w, here, id):
        """What the real Git says of a commit of the server, with the keys that the server gives everybody."""
        status, keys, _ = w.raw("GET", "/api/v1/signing-key.ssh")
        self.assertEqual(status, 200, keys)
        allowed = w.top / "allowed"
        allowed.write_text("".join(f'* namespaces="git" {line}\n' for line in keys.decode().splitlines()))
        w.git("bob", "fetch", "-q", w.url("bob/tool", "bob", "http"), id, cwd=here)
        return w.git(None, "-c", f"gpg.ssh.allowedSignersFile={allowed}", "verify-commit", id, cwd=here, ok=None)

    def test_pushing(self):
        w = self.world()
        made, here = self.tool(w)
        rule = self.shaped(w.ask("bob", "POST", RULES, {"rule_name": "main", "enable_push": True, "enable_force_push": True, "require_signed_commits": True}, 201), "BranchProtection")
        self.assertIs(rule["require_signed_commits"], True)
        self.sign(w, here, "carol")
        # What was there stays, also without a signature. For people and administrators the rule is the same.
        one = self.commit(w, here, "one")
        self.push(w, "carol", here, "main")
        v = self.verification(w, one)
        self.assertEqual((v["verified"], v["signer"]), (True, {"name": "carol", "email": "carol@example.org", "username": "carol"}))
        self.assertIn("BEGIN SSH SIGNATURE", v["signature"])

        def refused(says, who="carol", way="http", undo=1):
            head = w.git(None, "rev-parse", "HEAD", cwd=here).stdout.strip()
            self.push(w, who, here, "main", says=says, way=way)
            self.assertEqual(w.check(made)["refs/heads/main"], one)
            # Any other branch takes it.
            self.push(w, who, here, "--force", "main:free")
            answer = self.verification(w, head)
            w.git(None, "reset", "-q", "--hard", f"HEAD~{undo}", cwd=here)
            return answer["verified"], answer["reason"]

        self.commit(w, here, "plain", GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="commit.gpgsign", GIT_CONFIG_VALUE_0="false")
        self.assertEqual(refused("only takes signed commits", "ada", "ssh"), (False, "gpg.error.not_signed_commit"))
        # One in the middle is enough, although the last is good.
        bad = self.commit(w, here, "bad", GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="commit.gpgsign", GIT_CONFIG_VALUE_0="false")
        self.commit(w, here, "good")
        self.assertTrue(refused(f"{bad[:10]} is not signed", undo=2)[0])
        # With the key of Bob in the name of Carol, and with a key that nobody has here.
        self.sign(w, here, "carol", key=w.key("bob"))
        self.commit(w, here, "borrowed")
        self.assertFalse(refused("does not have the address of its committer")[0])
        accounts.subprocess.run(["ssh-keygen", "-q", "-N", "", "-t", "ecdsa", "-f", w.home / "strange"], check=True)
        self.sign(w, here, "carol", key=w.home / "strange")
        self.commit(w, here, "strange")
        self.assertFalse(refused("a key that no account here has")[0])
        # An address that Carol does not have, and the one that every account has here.
        self.sign(w, here, "carol", "carol@else.example")
        self.commit(w, here, "elsewhere")
        self.assertFalse(refused("does not have the address of its committer")[0])
        self.sign(w, here, "carol", "carol@noreply.127.0.0.1")
        one = self.commit(w, here, "at home")
        self.push(w, "carol", here, "main")

        # The signature of another commit.
        raw = w.git(None, "cat-file", "commit", one, cwd=here).stdout
        forged = w.git(None, "hash-object", "-t", "commit", "-w", "--stdin", cwd=here, stdin=raw.replace("at home", "at work")).stdout.strip()
        w.git(None, "reset", "-q", "--hard", forged, cwd=here)
        self.push(w, "carol", here, "--force", "main", says="has a signature that does not fit it")

        # What the rule let in before does not count any more when the account is gone, and nobody has to rewrite it.
        w.git(None, "reset", "-q", "--hard", one, cwd=here)
        w.admin("person", "disable", "carol")
        self.assertIs(self.verification(w, one)["verified"], False)
        self.sign(w, here, "bob")
        one = self.commit(w, here, "by bob")
        self.push(w, "bob", here, "main")

        # A new branch is asked for what the default branch does not have, and nobody gets in by deleting and making it again.
        w.ask("bob", "POST", RULES, {"rule_name": "release", "enable_push": True, "enable_deletion": True, "require_signed_commits": True}, 201)
        self.push(w, "bob", here, "main:release")
        self.push(w, "bob", here, ":release")
        self.commit(w, here, "sly", GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="commit.gpgsign", GIT_CONFIG_VALUE_0="false")
        self.push(w, "bob", here, "main:release", says="is not signed")
        self.refused(w, "bob", "POST", f"{ONE}/branches", {"new_branch_name": "release", "old_ref_name": "free"}, 403, "branch-protected")
        w.check(made)

    def test_many_commits(self):
        w = self.world(ssh=False)
        made, here = self.tool(w)
        w.ask("bob", "POST", RULES, {"rule_name": "main", "enable_push": True, "require_signed_commits": True}, 201)
        base = w.git(None, "rev-parse", "HEAD", cwd=here).stdout.strip()
        # Two branches share a commit, then bring different ones. Only distinct commits count.
        self.push(w, "bob", here, "main:also")
        w.ask("bob", "POST", RULES, {"rule_name": "also", "enable_push": True, "require_signed_commits": True}, 201)
        self.sign(w, here, "bob")
        shared = self.commit(w, here, "shared")
        other = self.commit(w, here, "other")
        # 1,000 unsigned commits after the shared one.
        lines = [f"commit refs/heads/many\nmark :{n}\ncommitter bob <bob@example.org> 1700000000 +0000\ndata 1\nx{f'\nfrom {shared}' if n == 1 else ''}\n\n" for n in range(1, 1001)]
        w.git(None, "fast-import", "--quiet", cwd=here, stdin="".join(lines))
        self.push(w, "bob", here, f"{shared}:refs/heads/also", "many~1:main", says="is not signed")
        self.push(w, "bob", here, f"{other}:refs/heads/also", "many~1:main", says="exceed the limit")
        self.push(w, "bob", here, "many:main", says="exceed the limit")
        self.push(w, "bob", here, "many~1:main", says="is not signed")
        self.assertEqual(w.check(made)["refs/heads/main"], base)
        self.push(w, "bob", here, "many")
        n = w.ask("bob", "POST", f"{ONE}/pulls", {"title": "many", "base": "main", "head": "many"}, 201)["number"]
        self.refused(w, "bob", "POST", f"{ONE}/pulls/{n}/merge", {"Do": "squash"}, 405, "too-many-to-check")

    def test_large_signed_commits(self):
        w = self.world(ssh=False)
        _, here = self.tool(w)
        self.sign(w, here, "bob")
        w.ask("bob", "POST", RULES, {"rule_name": "main", "enable_push": True, "require_signed_commits": True}, 201)
        # More than one batch of valid signatures must pass.
        for _ in range(68):
            w.git(None, "commit", "-q", "--allow-empty", "-F", "-", stdin="x" * 1_000_000, cwd=here, **self.names)
        self.push(w, "bob", here, "main")
        w.git(None, "commit", "-q", "--allow-empty", "-F", "-", stdin="x" * 1_048_576, cwd=here, **self.names)
        self.push(w, "bob", here, "main", says="exceed the limit")

    def test_what_the_server_makes(self):
        w = self.world(ssh=False)
        made, here = self.tool(w)
        fresh = w.ask("bob", "POST", "user/repos", {"name": "fresh", "auto_init": True}, 201)
        self.assertEqual(fresh["default_branch"], "main")
        self.assertIs(w.ask("bob", "GET", "repos/bob/fresh/commits?limit=1")[0]["commit"]["verification"]["verified"], True)

        w.ask("bob", "POST", RULES, {"rule_name": "main", "enable_push": True, "require_signed_commits": True, "enable_deletion": True}, 201)
        body = {"content": "eA==", "branch": "main"}
        id = w.ask("carol", "POST", f"{ONE}/contents/a", body, 201)["commit"]["sha"]
        v = self.verification(w, id)
        self.assertEqual((v["verified"], v["signer"]["name"]), (True, "Blood Source"))
        said = w.ask("carol", "POST", f"{ONE}/contents/a2", body, 201)
        self.assertEqual(said["verification"]["verified"], True)
        said = self.by_git(w, here, id)
        self.assertEqual(said.returncode, 0, said.stderr)
        self.assertIn('Good "git" signature for * with ED25519 key', said.stderr)
        # The server signs for the committer that it knows, and for nobody whom a client names. The author is free.
        w.ask("carol", "POST", f"{ONE}/contents/b", {**body, "author": {"name": "Eve", "email": "eve@example.org"}, "committer": {"name": "carol", "email": "carol@example.org"}}, 201)
        for who in ({"committer": {"name": "Bob", "email": "bob@example.org"}}, {"author": {"name": "Bob", "email": "bob@example.org"}}):
            self.refused(w, "carol", "POST", f"{ONE}/contents/c", {**body, **who}, 403, "branch-protected")
        off = w.ask("carol", "POST", f"{ONE}/contents/c", {**body, "new_branch": "off", "committer": {"name": "Bob", "email": "bob@example.org"}}, 201)["commit"]["sha"]
        self.assertEqual(self.verification(w, off)["reason"], "gpg.error.not_signed_commit")

        # Each way to merge. Those of the merge request are signed, and so is what the server makes of them.
        w.git("bob", "fetch", "-q", w.url("bob/tool", "bob", "http"), "main", cwd=here)
        w.git(None, "reset", "-q", "--hard", "FETCH_HEAD", cwd=here)
        self.sign(w, here, "carol")
        w.ask("bob", "PATCH", ONE, {"allow_fast_forward_only_merge": True})
        for way in ("merge", "rebase", "rebase-merge", "squash", "fast-forward-only"):
            w.git("bob", "fetch", "-q", w.url("bob/tool", "bob", "http"), "main", cwd=here)
            w.git(None, "checkout", "-q", "-B", way, "FETCH_HEAD" if way == "fast-forward-only" else "FETCH_HEAD~1", cwd=here)
            for part in ("x", "y"):
                self.commit(w, here, f"{way}-{part}")
            self.push(w, "carol", here, way)
            n = w.ask("carol", "POST", f"{ONE}/pulls", {"title": way, "base": "main", "head": way}, 201)["number"]
            w.ask("bob", "POST", f"{ONE}/pulls/{n}/merge", {"Do": way}, 200)
            for c in w.ask("dave", "GET", f"{ONE}/commits?sha=main&limit=2"):
                v = c["commit"]["verification"]
                self.assertIs(v["verified"], True, (way, c["commit"]["message"], v["reason"]))
                if v["signer"]["name"] == "Blood Source":
                    self.assertEqual(self.by_git(w, here, c["sha"]).returncode, 0)
        # Bringing a branch up to date is signed too.
        w.git(None, "checkout", "-q", "-B", "late", "main", cwd=here)
        self.commit(w, here, "late")
        self.push(w, "carol", here, "late")
        n = w.ask("carol", "POST", f"{ONE}/pulls", {"title": "late", "base": "main", "head": "late"}, 201)["number"]
        w.ask("carol", "POST", f"{ONE}/pulls/{n}/update", None, 200)
        head = w.ask("carol", "GET", f"{ONE}/branches/late")["commit"]
        self.assertEqual((head["verification"]["verified"], head["verification"]["signer"]["name"]), (True, "Blood Source"))
        w.check(made)

        # One without a signature, and no method helps. Whoever may pass the rules may do it, and then it is their decision.
        self.sign(w, here, "carol", **{"commit.gpgsign": "false"})
        w.git("bob", "fetch", "-q", w.url("bob/tool", "bob", "http"), "main", cwd=here)
        w.git(None, "checkout", "-q", "-B", "plain", "FETCH_HEAD", cwd=here)
        self.commit(w, here, "plain")
        self.push(w, "carol", here, "plain")
        n = w.ask("carol", "POST", f"{ONE}/pulls", {"title": "plain", "base": "main", "head": "plain"}, 201)["number"]
        for way in ("merge", "rebase", "rebase-merge", "squash", "fast-forward-only"):
            self.refused(w, "carol", "POST", f"{ONE}/pulls/{n}/merge", {"Do": way}, 405, "commits-unsigned")
        w.ask("bob", "POST", f"{ONE}/pulls/{n}/merge", {"Do": "merge", "force_merge": True}, 200)
        w.check(made)

    def test_killed_while_making_the_signing_key(self):
        with tempfile.TemporaryDirectory(prefix="bs-sign-") as top:
            w = World(Path(top), people=("bob",), ssh=False)
            library = stops.build(w.top)
            if not library:
                self.assertNotIn("CI", os.environ)
                self.skipTest("no C compiler")
            # No server has run here yet. Stop before each file change up to the commit of the signing key.
            before = w.data.rename(w.top / "before")
            self.assertFalse((before / "secret-key").exists())
            here = w.make(commits=0)
            made = b"made a key to sign commits with"
            for n in range(1, 1000):
                accounts.shutil.copytree(before, w.data)
                env = {"PATH": os.environ["PATH"], **stops.at(library, w.program(), n)}
                with subprocess.Popen(w.command(), env=env, stderr=subprocess.PIPE) as process:
                    log = bytearray()
                    try:
                        while made not in log:
                            self.assertNotIn(b'"msg":"listening"', log, n)
                            self.assertTrue(select.select([process.stderr], [], [], 60)[0], n)
                            part = os.read(process.stderr.fileno(), 8192)
                            if not part:
                                break
                            log.extend(part)
                    finally:
                        process.kill()
                        process.wait()
                    self.assertEqual(process.returncode, -signal.SIGKILL, (n, log[-1000:]))
                key = w.data / "secret-key"
                previous = key.read_bytes() if key.exists() else None
                committed = w.query("SELECT public FROM signing_keys")
                try:
                    w.start()
                    self.assertEqual((key.stat().st_mode & 0o777, key.stat().st_size), (0o600, 32))
                    if previous is not None:
                        self.assertTrue(key.read_bytes() == previous, n)
                    self.assertFalse((w.data / "tmp/secret-key").exists())
                    keys = w.query("SELECT public FROM signing_keys")
                    self.assertEqual(len(keys), 1)
                    if committed:
                        self.assertEqual(keys, committed)
                    w.create("tool", auto_init=True)
                    sha = w.ask("bob", "GET", f"{ONE}/commits?limit=1")[0]["sha"]
                    self.assertEqual(self.by_git(w, here, sha).returncode, 0, n)
                finally:
                    w.close()
                if made in log:
                    self.assertTrue(committed)
                    return
                accounts.shutil.rmtree(w.data)
            self.fail("the first start never finished making its key")

    def test_the_key_of_the_server(self):
        w = self.world(ssh=False)
        made, here = self.tool(w)
        keys = lambda: w.raw("GET", "/api/v1/signing-key.ssh")[1].decode().splitlines()  # noqa: E731
        first = keys()
        self.assertEqual(len(first), 1)
        self.assertRegex(first[0], r"^ssh-ed25519 [A-Za-z0-9+/]+=*$")
        body = lambda name: {"content": "eA==", "branch": "main", "message": name}  # noqa: E731
        old = w.ask("bob", "POST", f"{ONE}/contents/a", body("a"), 201)["commit"]["sha"]
        # Killed and started again it is the same, and so it is in a backup.
        w.server.kill()
        w.start()
        self.assertEqual(keys(), first)
        (w.top / "backups").mkdir()
        run = lambda *words: accounts.subprocess.run([str(w.program()), *map(str, words)], env={"PATH": "/usr/bin:/bin"}, capture_output=True, encoding="utf-8", timeout=60, check=True).stdout  # noqa: E731
        backup = accounts.json.loads(run("backup", w.top / "backups", "--data", w.data, "--json"))["path"]
        w.server.stop()
        accounts.shutil.rmtree(w.data)
        run("restore", backup, "--data", w.data)
        w.start()
        self.assertEqual(keys(), first)
        self.assertEqual(self.by_git(w, here, w.ask("bob", "POST", f"{ONE}/contents/b", body("b"), 201)["commit"]["sha"]).returncode, 0)

        # The key for secrets is lost while nothing else needs it: both are made anew, and what the old one signed still counts.
        w.server.stop()
        (w.data / "secret-key").unlink()
        w.start()
        self.assertEqual((len(keys()), keys()[1]), (2, first[0]))
        new = w.ask("bob", "POST", f"{ONE}/contents/c", body("c"), 201)["commit"]["sha"]
        for id in (old, new):
            self.assertIs(self.verification(w, id)["verified"], True)
            self.assertEqual(self.by_git(w, here, id).returncode, 0)

        # An existing key that cannot be read is not a missing key.
        w.server.stop()
        key = w.data / "secret-key"
        previous = key.read_bytes()
        key.chmod(0)
        try:
            w.start()
            self.assertIn("commits that the server makes are not signed", [p["msg"] for p in w.server.problems()])
            self.assertEqual(len(keys()), 2)
        finally:
            key.chmod(0o600)
        self.assertTrue(key.read_bytes() == previous)

        # Damaged, it is not replaced. Then nothing is signed, the log says so, and a branch that asks for it stays as it is.
        w.server.stop()
        (w.data / "secret-key").write_bytes(b"x")
        w.start()
        self.assertIn("commits that the server makes are not signed", [p["msg"] for p in w.server.problems()])
        self.assertEqual(self.verification(w, w.ask("bob", "POST", f"{ONE}/contents/d", body("d"), 201)["commit"]["sha"])["verified"], False)
        w.ask("bob", "POST", RULES, {"rule_name": "main", "enable_push": True, "require_signed_commits": True}, 201)
        self.refused(w, "bob", "POST", f"{ONE}/contents/e", body("e"), 403, "branch-protected")
        self.sign(w, here, "bob")
        w.git("bob", "fetch", "-q", w.url("bob/tool", "bob", "http"), "main", cwd=here)
        w.git(None, "checkout", "-q", "-B", "topic", "FETCH_HEAD", cwd=here)
        self.commit(w, here, "topic")
        self.push(w, "bob", here, "topic")
        n = w.ask("bob", "POST", f"{ONE}/pulls", {"title": "t", "base": "main", "head": "topic"}, 201)["number"]
        self.refused(w, "bob", "POST", f"{ONE}/pulls/{n}/merge", {"Do": "merge"}, 405, "cannot-sign")
        w.ask("bob", "PATCH", ONE, {"allow_fast_forward_only_merge": True})
        w.ask("bob", "POST", f"{ONE}/pulls/{n}/merge", {"Do": "fast-forward-only"}, 200)
        w.check(made)


class Statuses(Case):
    def test_reporting_and_reading(self):
        w = self.world(ssh=False)
        _, here = self.tool(w)
        sha = w.git(None, "rev-parse", "HEAD", cwd=here).stdout.strip()
        at = f"{ONE}/statuses/{sha}"
        none = self.shaped(w.ask("dave", "GET", f"{ONE}/commits/main/status"), "CombinedStatus")
        self.assertEqual((none["total_count"], none["statuses"], none["sha"]), (0, [], sha))
        made = self.shaped(w.ask("carol", "POST", at, {"state": "pending", "context": "ci/a", "target_url": "https://ci.example.org/1", "description": "it runs"}, 201), "CommitStatus")
        self.assertEqual((made["status"], made["context"], made["creator"]["login"]), ("pending", "ci/a", "carol"))
        w.ask("carol", "POST", at, {"state": "success", "context": "ci/a"}, 201)
        w.ask("carol", "POST", at, {"state": "failure", "context": "ci/b"}, 201)
        for name in ("main", sha, sha[:10]):
            now = self.shaped(w.ask("dave", "GET", f"{ONE}/commits/{name}/status"), "CombinedStatus")
            self.assertEqual((now["state"], now["total_count"], {s["context"]: s["status"] for s in now["statuses"]}), ("failure", 2, {"ci/a": "success", "ci/b": "failure"}))
        for path in (f"{at}?sort=recentupdate", f"{ONE}/commits/main/statuses?sort=recentupdate"):
            self.assertEqual([s["status"] for s in self.shaped(w.ask("dave", "GET", path), ["CommitStatus"])], ["failure", "success", "pending"])
            status, text, headers = w.raw("GET", f"/api/v1/{path}&limit=1&page=2", Authorization="token " + w.tokens["dave"])
            self.assertEqual((status, [s["status"] for s in accounts.json.loads(text)], headers["X-Total-Count"]), (200, ["success"], "3"))
            self.assertIn('rel="next"', headers["Link"])
        events = w.query("SELECT kind FROM events WHERE kind = 'status.created'")
        self.assertEqual(len(events), 3)

        self.refused(w, "dave", "POST", at, {"state": "success"}, 403, "no-permission")
        self.refused(w, "carol", "POST", f"{ONE}/statuses/{'1' * 40}", {"state": "success"}, 404, "not-found")
        self.refused(w, "carol", "POST", f"{ONE}/statuses/main", {"state": "success"}, 404, "not-found")
        self.refused(w, "carol", "POST", at, {"state": "fine"}, 422, "bad-check-state")
        for url in ("javascript:alert(1)", "ftp://a/", "data:text/html,x", "//a.example", "https://a b"):
            self.refused(w, "carol", "POST", at, {"state": "success", "target_url": url}, 422, "bad-check-address")
        self.assertEqual(w.query("SELECT count(*) FROM commit_statuses"), [(3,)])


class Privacy(Case):
    def test_tells_nobody(self):
        """Every address about a private repository answers what it answers for one that does not exist."""
        w = self.world(ssh=False)
        _, here = self.tool(w)
        sha = w.git(None, "rev-parse", "HEAD", cwd=here).stdout.strip()
        w.ask("bob", "POST", RULES, {"rule_name": "main"}, 201)
        w.ask("bob", "POST", f"{ONE}/statuses/{sha}", {"state": "success"}, 201)
        for method, path in (("GET", "branch_protections"), ("POST", "branch_protections"), ("POST", "branch_protections/priority"), ("GET", "branch_protections/main"),
                             ("PATCH", "branch_protections/main"), ("DELETE", "branch_protections/main"), ("GET", f"statuses/{sha}"), ("POST", f"statuses/{sha}"),
                             ("GET", "commits/main/status"), ("GET", "commits/main/statuses"), ("GET", f"commits/{sha}/status")):
            for who in ("eve", None):
                if who and who not in w.tokens:
                    w.add_person(who)
                headers = {"Authorization": "token " + w.tokens[who]} if who else {}
                body = None if method == "GET" else '{"rule_name": "x", "state": "success", "ids": [1]}'
                there = w.raw(method, f"/api/v1/repos/bob/tool/{path}", body, **headers)
                never = w.raw(method, f"/api/v1/repos/bob/never/{path}", body, **headers)
                self.assertEqual((there[0], there[1]), (404, never[1]), (who, method, path))
                self.assertEqual(sorted(k for k in there[2] if k != "X-Request-Id"), sorted(k for k in never[2] if k != "X-Request-Id"))
        # Whoever reads may not see the rules, but what holds for a branch.
        self.refused(w, "dave", "GET", RULES, None, 403, "no-permission")
        self.refused(w, "carol", "GET", RULES, None, 403, "no-permission")


if __name__ == "__main__":
    if not SSHD:
        sys.exit("These tests need sshd: install openssh-server.")
    accounts.main(__name__)
