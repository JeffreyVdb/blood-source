#!/usr/bin/env python3
"""Deploy keys and protected tags with the real git and a real sshd: tests/keys/run.py [binary] [name...]

What a key opens and what it never does, by every way that there is; what the record and webhooks say of a push that
nobody made; what the rules for branches and tags do with it; and that a kill in the middle of such a push loses nothing.
"""

import json
import re
import sys
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from git.world import ME, SSHD, World  # noqa: E402
from hooks.run import LOCAL, Receiver  # noqa: E402
from repos.run import SHAPES, differences  # noqa: E402

ONE = "repos/bob/tool"
OURS = f"/api/blood-source/v1/{ONE}"
MISSING = "There is no such repository, or this key may not read it."
SHAPES["DeployKey"] = {
    "created_at": "string", "fingerprint": "string", "id": "integer", "key": "string", "key_id": "integer", "read_only": "boolean", "repository": "Repository",
    "title": "string", "url": "string",
}
SHAPES["TagProtection"] = {
    "created_at": "string", "id": "integer", "name_pattern": "string", "updated_at": "string", "whitelist_teams": ["string"], "whitelist_usernames": ["string"],
}
TAGS = f"{ONE}/tag_protections"


class Case(accounts.unittest.TestCase):
    maxDiff = None

    def world(self, people=("ada", "bob", "carol"), config="", **more):
        temporary = tempfile.TemporaryDirectory(prefix="bs-keys-", ignore_cleanup_errors=True)
        self.addCleanup(temporary.cleanup)
        w = World(Path(temporary.name).resolve(), people=people, config=config, **more)
        self.addCleanup(w.close)
        w.start()
        return w

    def tool(self, w, name="tool", **more):
        """The repository bob/tool with a commit on main, and a clone."""
        made = w.create(name, **more)["id"]
        here = w.make(name)
        w.git("bob", "push", "-q", w.url(f"bob/{name}", "bob", "http"), "main", cwd=here)
        return made, here

    def public(self, w, name):
        """A new key that nobody has. `World` finds the private half by this name."""
        w.add_key(name, known=False)
        return Path(f"{w.key(name)}.pub").read_text().strip()

    def deploy(self, w, name, repo=ONE, read_only=True, who="bob"):
        return w.ask(who, "POST", f"{repo}/keys", {"title": name, "key": self.public(w, name), "read_only": read_only}, 201)

    def until(self, w, what, seconds=60):
        """Waits for a state. The time is only for a server that hangs."""
        end = time.monotonic() + seconds
        while not (found := what()):
            if time.monotonic() > end:
                self.fail(w.server.state())
            time.sleep(0.02)
        return found

    def said(self, r):
        return " ".join(line.removeprefix("remote:").strip() for line in r.stderr.splitlines())


class DeployKeys(Case):
    def test_it_opens_one_repository_and_nothing_else(self):
        w = self.world()
        made, here = self.tool(w)
        self.tool(w, "other")
        w.create("open", private=False)
        w.git("bob", "push", "-q", w.url("bob/open", "bob", "http"), "main", cwd=here)
        reads, writes = self.deploy(w, "reader"), self.deploy(w, "writer", read_only=False)
        self.assertEqual(differences(reads, "DeployKey"), [])
        self.assertEqual((reads["read_only"], writes["read_only"], reads["repository"]["full_name"]), (True, False, "bob/tool"))
        one, other, open_ = (w.url(f"bob/{n}", None, "ssh") for n in ("tool", "other", "open"))
        w.git("reader", "clone", "-q", one, "cloned")
        w.git("reader", "archive", "-o", w.work / "a.tar", f"--remote={one}", "main")
        # The same words for what is not there, for what is private, and for what everybody may read.
        said = {self.said(w.git(key, *words, ok=False)).replace(n, "NAME")
                for key in ("reader", "writer") for n in ("other", "open", "nothing") for words in (["ls-remote", w.url(f"bob/{n}", None, "ssh")],)}
        self.assertEqual(len(said), 1, said)
        self.assertIn(MISSING, said.pop())
        for url in (other, open_):
            self.assertIn(MISSING, self.said(w.git("writer", "push", url, "main:x", cwd=here, ok=False)))
        # Reading is not writing.
        refused = w.git("reader", "push", one, "main:topic", cwd=here, ok=False)
        self.assertIn("You do not have the permission for this.", self.said(refused))
        w.git("writer", "push", "-q", one, "main:topic", cwd=here)
        w.git("writer", "push", "-q", one, ":topic", cwd=here)
        self.assertEqual(set(w.check(made)), {"refs/heads/main"})
        # The record knows the key and no person.
        pushes = w.query("SELECT account_id, via, ssh_key_id FROM pushes WHERE via = 'ssh' ORDER BY id")
        self.assertEqual(pushes, [(None, "ssh", 1_000_000_000_000 + writes["id"])] * 2)
        hello = w.git("reader", "ls-remote", f"ssh://{ME}@127.0.0.1:{w.sshd.port}/", ok=False)
        self.assertNotIn("tool", hello.stderr)
        got = w.ask("bob", "GET", f"{ONE}/keys/{writes['id']}")
        self.assertEqual({k: got[k] for k in ("key", "fingerprint", "title")}, {k: writes[k] for k in ("key", "fingerprint", "title")})
        self.assertTrue(w.query("SELECT last_used_at FROM deploy_keys WHERE id = ?", writes["id"])[0][0])
        w.ask("bob", "DELETE", f"{ONE}/keys/{writes['id']}", None, 204)
        self.assertIn("Permission denied", w.git("writer", "ls-remote", one, ok=False).stderr)

    def test_the_api_has_the_fields_and_filters_of_the_others(self):
        w = self.world(ssh=False)
        self.tool(w)
        self.assertEqual(w.ask("bob", "GET", f"{ONE}/keys"), [])
        a, b = self.deploy(w, "a"), self.deploy(w, "b", read_only=False)
        self.assertEqual([k["id"] for k in w.ask("bob", "GET", f"{ONE}/keys")], [b["id"], a["id"]])
        quoted = a["fingerprint"].replace("+", "%2B").replace("/", "%2F")
        for query, want in ((f"key_id={a['id']}", [a]), (f"fingerprint={quoted}", [a]), ("key_id=99", []), (f"fingerprint={quoted}&key_id={b['id']}", []), ("limit=1&page=2", [a])):
            self.assertEqual([k["id"] for k in w.ask("bob", "GET", f"{ONE}/keys?{query}")], [k["id"] for k in want], query)
        # One that belongs to an account, one that is there, and none.
        theirs = Path(f"{w.key('carol')}.pub").read_text()
        for body, code in (({"title": "x", "key": theirs}, "deploy-key-taken"), ({"title": "x", "key": a["key"]}, "deploy-key-exists"), ({"title": "x", "key": "x"}, "key-type")):
            self.assertEqual(w.ask("bob", "POST", f"{ONE}/keys", body, 422)["code"], code)
        status, text, _ = w.raw("POST", "/api/v1/user/keys", json.dumps({"title": "x", "key": a["key"]}), Authorization="token " + w.tokens["carol"])
        self.assertIn(status, (403, 409, 422), text)
        # Nobody else hears of them.
        w.ask("carol", "GET", f"{ONE}/keys", None, 404)
        w.ask("bob", "PUT", f"{ONE}/collaborators/carol", {"permission": "write"}, 204)
        for method, path, body in (("GET", "keys", None), ("POST", "keys", {"title": "x", "key": "x"}), ("DELETE", f"keys/{a['id']}", None), ("GET", f"keys/{a['id']}", None)):
            w.ask("carol", method, f"{ONE}/{path}", body, 403)
        # A token without the scope gets no further than its person said.
        w.tokens["low"] = w.admin("token", "create", "bob", "--name", "low", "--scopes", "read:repository")
        w.ask("low", "POST", f"{ONE}/keys", {"title": "x", "key": self.public(w, "c")}, 403)

    def test_it_ends_with_the_rights_of_its_maker(self):
        w = self.world()
        made, here = self.tool(w)
        url = w.url("bob/tool", None, "ssh")
        w.ask("bob", "PUT", f"{ONE}/collaborators/carol", {"permission": "admin"}, 204)
        key = self.deploy(w, "ci", read_only=False, who="carol")
        w.git("ci", "push", "-q", url, "main:one", cwd=here)
        w.ask("bob", "PUT", f"{ONE}/collaborators/carol", {"permission": "write"}, 204)
        self.assertIn("Permission denied", w.git("ci", "push", url, "main:two", cwd=here, ok=False).stderr)
        self.assertEqual(w.query("SELECT is_active, off_because FROM deploy_keys"), [(0, "maker")])
        switch = lambda who, on: w.raw("PATCH", f"{OURS}/keys/{key['id']}", json.dumps({"is_active": on}), Authorization="token " + w.tokens[who])  # noqa: E731
        self.assertEqual(switch("carol", True)[0], 403)
        self.assertEqual(json.loads(switch("bob", True)[1])["maker"], "bob")
        w.git("ci", "push", "-q", url, "main:two", cwd=here)
        # An archived repository can be read, and a deleted one is gone until it is back.
        w.ask("bob", "PATCH", ONE, {"archived": True})
        w.git("ci", "ls-remote", url)
        self.assertIn("archived", w.git("ci", "push", url, "main:three", cwd=here, ok=False).stderr)
        # What a key that got lost needs works there too, and nothing that opens anything.
        self.assertEqual(json.loads(switch("bob", True)[1])["code"], "repository-archived")
        self.assertFalse(json.loads(switch("bob", False)[1])["is_active"])
        self.assertIn("Permission denied", w.git("ci", "ls-remote", url, ok=False).stderr)
        self.assertEqual(json.loads(switch("bob", True)[1])["code"], "repository-archived")
        self.assertEqual(switch("carol", False)[0], 403)
        w.ask("carol", "DELETE", f"{ONE}/keys/{key['id']}", None, 403)
        w.ask("bob", "DELETE", f"{ONE}/keys/{key['id']}", None, 204)
        self.assertEqual(w.query("SELECT * FROM deploy_keys"), [])
        self.assertEqual(w.ask("bob", "POST", f"{ONE}/keys", {"title": "x", "key": self.public(w, "late")}, 423)["code"], "repository-archived")
        w.ask("bob", "PATCH", ONE, {"archived": False})
        w.ask("bob", "POST", f"{ONE}/keys", {"title": "ci", "key": Path(f"{w.key('ci')}.pub").read_text()}, 201)
        w.check(made)
        w.ask("bob", "DELETE", ONE, None, 204)
        self.assertIn(MISSING, self.said(w.git("ci", "ls-remote", url, ok=False)))
        # Whoever gets the repository did not choose who may write to it.
        self.tool(w, "gift")
        w.ask("bob", "POST", "orgs", {"username": "club"}, 201)
        self.deploy(w, "given", repo="repos/bob/gift", read_only=False)
        w.ask("bob", "POST", "repos/bob/gift/transfer", {"new_owner": "club"}, 202)
        w.git("given", "ls-remote", w.url("club/gift", None, "ssh"))
        # The earlier address leads there, and tells other keys nothing.
        w.git("given", "ls-remote", w.url("bob/gift", None, "ssh"))
        self.assertIn(MISSING, self.said(w.git("ci", "ls-remote", w.url("bob/gift", None, "ssh"), ok=False)))
        # A fork begins without.
        w.ask("bob", "POST", "repos/club/gift/forks", {"name": "copy"}, 202)
        self.assertIn(MISSING, self.said(w.git("given", "ls-remote", w.url("bob/copy", None, "ssh"), ok=False)))
        # An offer to somebody else changes nothing, and their yes ends the keys of whoever had it before.
        w.ask("bob", "POST", "repos/club/gift/transfer", {"new_owner": "carol"}, 201)
        w.git("given", "ls-remote", w.url("club/gift", None, "ssh"))
        w.ask("carol", "POST", "repos/club/gift/transfer/accept", None, 202)
        self.assertIn("Permission denied", w.git("given", "ls-remote", w.url("carol/gift", None, "ssh"), ok=False).stderr)
        self.assertEqual(w.query("SELECT is_active, off_because FROM deploy_keys WHERE title = 'given'"), [(0, "maker")])

    def test_a_revoked_key_does_not_finish_its_push(self):
        w = self.world()
        made, here = self.tool(w)
        key = self.deploy(w, "ci", read_only=False)
        url = w.url("bob/tool", None, "ssh")
        w.commit(here, "large", size=30_000_000)
        # The key goes while the objects arrive, so the hook hears of it.
        slow = w.start_git("ci", "-c", "pack.compression=0", "push", url, "main:late", cwd=here)
        self.until(w, lambda: slow.poll() is not None or w.query("SELECT 1 FROM pushes WHERE via = 'ssh' AND state = 'open'"))
        self.assertIsNone(slow.poll(), "the push ended before the key was gone")
        w.ask("bob", "DELETE", f"{ONE}/keys/{key['id']}", None, 204)
        out, _ = slow.communicate(timeout=60)
        refs = w.check(made)
        if slow.returncode:
            self.assertNotIn("refs/heads/late", refs, out)
        else:  # the push was announced before the key went
            self.assertIn("refs/heads/late", refs, out)

    def test_protected_branches_know_keys(self):
        w = self.world()
        made, here = self.tool(w)
        self.deploy(w, "ci", read_only=False)
        url, rules = w.url("bob/tool", None, "ssh"), f"{ONE}/branch_protections"
        change = lambda **wish: w.ask("bob", "PATCH", f"{rules}/main", wish, 200)  # noqa: E731
        rule = w.ask("bob", "POST", rules, {"rule_name": "main", "enable_push": True, "enable_push_whitelist": True, "push_whitelist_usernames": ["bob"]}, 201)
        self.assertFalse(rule["push_whitelist_deploy_keys"])
        w.commit(here, "two")
        self.assertIn("you may not push to it", self.said(w.git("ci", "push", url, "main", cwd=here, ok=False)))
        self.assertTrue(change(push_whitelist_deploy_keys=True)["push_whitelist_deploy_keys"])
        w.git("ci", "push", "-q", url, "main", cwd=here)
        w.git(None, "commit", "-q", "--amend", "-m", "again", cwd=here)
        self.assertIn("cannot be rewritten", self.said(w.git("ci", "push", "--force", url, "main", cwd=here, ok=False)))
        change(enable_force_push=True, enable_force_push_allowlist=True, force_push_allowlist_deploy_keys=True)
        w.git("ci", "push", "-q", "--force", url, "main", cwd=here)
        self.assertIn("you may not delete it", self.said(w.git("ci", "push", url, ":main", cwd=here, ok=False)))
        # Everybody who may write: that includes a key that may.
        self.assertFalse(change(enable_push_whitelist=False)["push_whitelist_deploy_keys"])
        w.commit(here, "three")
        w.git("ci", "push", "-q", url, "main", cwd=here)
        w.check(made)

    def test_what_nobody_did_has_no_name(self):
        room = Receiver()
        self.addCleanup(room.close)
        w = self.world(config=LOCAL)
        made, here = self.tool(w)
        number = w.ask("bob", "POST", f"{ONE}/issues", {"title": "stays"}, 201)["number"]
        w.ask("bob", "POST", f"{ONE}/hooks", {"type": "forgejo", "active": True, "events": ["push"], "config": {"url": room.url(), "content_type": "json"}}, 201)
        self.deploy(w, "ci", read_only=False)
        w.commit(here, f"closes #{number}")
        w.git("ci", "push", "-q", w.url("bob/tool", None, "ssh"), "main", cwd=here)
        [got] = room.wait(1)
        self.assertEqual((got.json["pusher"]["login"], got.json["sender"]["login"]), ("Ghost", "Ghost"))
        self.assertIn(f"closes #{number}", got.json["head_commit"]["message"])
        read = "SELECT position >= (SELECT max(id) FROM events WHERE kind = 'push') FROM event_consumers WHERE name = 'references'"
        self.until(w, lambda: w.query(read) == [(1,)])
        self.assertEqual(w.ask("bob", "GET", f"{ONE}/issues/{number}")["state"], "open")
        w.check(made)

    def test_a_key_stands_behind_its_runs(self):
        w = self.world()
        made, here = self.tool(w)
        w.ask("bob", "PATCH", ONE, {"has_actions": True})
        key = self.deploy(w, "ci", read_only=False)
        (here / ".forgejo/workflows").mkdir(parents=True)
        (here / ".forgejo/workflows/ci.yml").write_text("on: push\njobs: {a: {runs-on: linux, steps: [{run: x}]}}\n")
        w.commit(here, "workflow")
        w.git("ci", "push", "-q", w.url("bob/tool", None, "ssh"), "main", cwd=here)
        runs = self.until(w, lambda: w.query("SELECT event, actor_id, deploy_key_id FROM runs"))
        self.assertEqual(runs, [("push", None, key["id"])])
        w.check(made)

    def test_kills_lose_nothing(self):
        """The server ends at some moment of a push with a key: the ref is there and recorded, or neither."""
        w = self.world()
        made, here = self.tool(w)
        self.deploy(w, "ci", read_only=False)
        url = w.url("bob/tool", None, "ssh")
        done = {}
        for n, wait in enumerate((0.0, 0.03, 0.06, 0.1, 0.15, 0.2, 0.3)):
            head = w.commit(here, f"kill {n}", size=200_000)
            push = w.start_git("ci", "push", url, f"main:k{n}", cwd=here)
            timer = threading.Timer(wait, w.server.kill)
            timer.start()
            out, _ = push.communicate(timeout=60)
            timer.join()
            w.server.process.wait()
            w.start()
            if push.returncode == 0:
                done[f"refs/heads/k{n}"] = head
            refs = w.check(made)
            for name, target in done.items():
                self.assertEqual(refs.get(name), target, f"{name} was confirmed: {out}")
            self.assertEqual(w.query("SELECT count(*) FROM deploy_keys"), [(1,)])


class ProtectedTags(Case):
    def protect(self, w, pattern, *people, status=201, repo=ONE, teams=()):
        return w.ask("bob", "POST", f"{repo}/tag_protections", {"name_pattern": pattern, "whitelist_usernames": list(people), "whitelist_teams": list(teams)}, status)

    def test_who_may_create_move_and_delete(self):
        w = self.world()
        made, here = self.tool(w)
        w.ask("bob", "PUT", f"{ONE}/collaborators/carol", {"permission": "write"}, 204)
        self.deploy(w, "ci", read_only=False)
        ways = {"bob": w.url("bob/tool", "bob", "http"), "carol": w.url("bob/tool", None, "ssh"), "ci": w.url("bob/tool", None, "ssh")}
        w.git(None, "tag", "v1", cwd=here)
        rule = self.protect(w, "v*", "carol")
        self.assertEqual(differences(rule, "TagProtection"), [])
        # Nobody else: not who owns the repository, and no key.
        for who in ("bob", "ci"):
            self.assertIn("you may not create this one", self.said(w.git(who, "push", ways[who], "v1", cwd=here, ok=False)))
        refused = w.ask("bob", "POST", f"{ONE}/tags", {"tag_name": "v1", "target": "main"}, 403)
        self.assertEqual(refused["code"], "tag-protected")
        w.git("carol", "push", "-q", ways["carol"], "v1", cwd=here)
        w.ask("carol", "POST", f"{ONE}/tags", {"tag_name": "v/1", "target": "main"}, 201)
        w.commit(here, "two")
        w.git(None, "tag", "-f", "v1", cwd=here)
        self.assertIn("you may not move it", self.said(w.git("bob", "push", "--force", ways["bob"], "v1", cwd=here, ok=False)))
        self.assertIn("you may not delete it", self.said(w.git("bob", "push", ways["bob"], ":refs/tags/v1", cwd=here, ok=False)))
        w.ask("bob", "DELETE", f"{ONE}/tags/v1", None, 403)
        w.git("carol", "push", "-q", "--force", ways["carol"], "v1", cwd=here)
        # A branch of such a name, and a tag of another one, are free. The case counts.
        w.git("ci", "push", "-q", ways["ci"], "main:v2", "main:refs/tags/V1", "main:refs/tags/x", cwd=here)
        # One refused tag takes nothing with it that Git would do without it, and nothing is half done.
        w.git("bob", "push", "--atomic", ways["bob"], "main:refs/heads/whole", "main:refs/tags/v9", cwd=here, ok=False)
        self.assertNotIn("refs/heads/whole", w.check(made))
        w.ask("carol", "DELETE", f"{ONE}/tags/v1", None, 204)
        w.ask("bob", "DELETE", f"{TAGS}/{rule['id']}", None, 204)
        w.git("ci", "push", "-q", ways["ci"], "main:refs/tags/v3", cwd=here)
        self.assertEqual(set(w.check(made)), {"refs/heads/main", "refs/heads/v2", "refs/tags/V1", "refs/tags/x", "refs/tags/v/1", "refs/tags/v3"})

    def test_a_key_and_the_tag_of_a_release(self):
        """A key has no part in releases, but it could take their tag away."""
        w = self.world()
        made, here = self.tool(w)
        self.deploy(w, "ci", read_only=False)
        url = w.url("bob/tool", None, "ssh")
        w.git("ci", "push", "-q", url, "main:refs/tags/v1", cwd=here)
        r = w.ask("bob", "POST", f"{ONE}/releases", {"tag_name": "v1"}, 201)
        self.protect(w, "v*", "bob")
        w.commit(here, "two")
        for to, words in (("+main:refs/tags/v1", "you may not move it"), (":refs/tags/v1", "you may not delete it"), ("main:refs/tags/v2", "you may not create this one")):
            self.assertIn(words, self.said(w.git("ci", "push", url, to, cwd=here, ok=False)))
        page = json.loads(w.raw("GET", "/api/blood-source/v1/page/bob/tool/releases/tag/v1", None, Authorization="token " + w.tokens["bob"])[1])["release"]
        self.assertEqual((page["id"], page["tag_state"]), (r["id"], "there"))
        w.check(made)

    def test_one_of_several_rules_is_enough(self):
        w = self.world(ssh=False)
        self.tool(w)
        self.protect(w, "v*")
        self.protect(w, "/^v[0-9]+$/", "bob")
        w.ask("bob", "POST", f"{ONE}/tags", {"tag_name": "v1", "target": "main"}, 201)
        w.ask("bob", "POST", f"{ONE}/tags", {"tag_name": "v1x", "target": "main"}, 403)

    def test_the_api_has_the_fields_of_the_others(self):
        w = self.world(ssh=False)
        self.tool(w)
        self.assertEqual(w.ask("bob", "GET", TAGS), [])
        rule = self.protect(w, "v*", "bob")
        path = f"{TAGS}/{rule['id']}"
        self.assertEqual(w.ask("bob", "GET", path), rule)
        for pattern, status in (("v*", 409), ("", 422), ("a b", 422), ("/(/", 422), ("//", 422), ("/\\bv/", 422), ("v[12]", 422), ("x" * 256, 422)):
            self.protect(w, pattern, status=status)
        self.assertEqual(self.protect(w, "w", "nobody-here", status=422)["code"], "no-such-account")
        self.assertEqual(self.protect(w, "w", teams=["Writers"], status=422)["code"], "no-roles-here")
        changed = w.ask("bob", "PATCH", path, {"name_pattern": "/^w/"}, 200)
        self.assertEqual((changed["name_pattern"], changed["whitelist_usernames"]), ("/^w/", ["bob"]))
        self.assertEqual(w.ask("bob", "PATCH", path, {"whitelist_usernames": []}, 200)["whitelist_usernames"], [])
        w.ask("carol", "GET", TAGS, None, 404)
        w.ask("bob", "PUT", f"{ONE}/collaborators/carol", {"permission": "write"}, 204)
        for method, where in (("GET", TAGS), ("POST", TAGS), ("GET", path), ("PATCH", path), ("DELETE", path)):
            w.ask("carol", method, where, {"name_pattern": "z"} if method in ("POST", "PATCH") else None, 403)
        # In an organisation, roles can be listed. They mean its people, so they do not come along to another owner.
        w.ask("bob", "POST", "orgs", {"username": "club"}, 201)
        w.ask("bob", "POST", f"{ONE}/transfer", {"new_owner": "club"}, 202)
        there = "repos/club/tool"
        self.assertEqual(self.protect(w, "v*", teams=["owners"], repo=there)["whitelist_teams"], ["Owners"])
        w.ask("bob", "POST", f"{there}/tags", {"tag_name": "v1", "target": "main"}, 201)
        w.ask("bob", "POST", f"{there}/transfer", {"new_owner": "bob"}, 202)
        self.assertEqual([r["whitelist_teams"] for r in w.ask("bob", "GET", TAGS)], [[], []])
        w.ask("bob", "POST", f"{ONE}/tags", {"tag_name": "v2", "target": "main"}, 403)

    def test_expressions_mean_what_they_mean_elsewhere(self):
        """Tags against Python's `re`, which has the same meaning for the parts that we know."""
        w = self.world(ssh=False)
        self.tool(w)
        tags = ["v1", "v1.2.3", "rel/1", "über", "a-b", "aab"]
        for x in ("^a{02}$", "a{,3}", "a{", "a{1, 2}", "a\u202eb", "\u2066"):
            # Text in Go, and a count elsewhere. And what nobody could read as it is.
            self.assertEqual(self.protect(w, f"/{x}/", status=422)["code"], "bad-tag-pattern")
        expressions = [r"^v\d+(\.\d+){1,2}$", "^(rel|x)/?", r"^[^\w]", "^(a|ab)*$", "[a-c]-|^ü"]
        for x in expressions:
            rule = self.protect(w, f"/{x}/")
            for tag in tags:
                status, text, _ = w.raw("POST", f"/api/v1/{ONE}/tags", json.dumps({"tag_name": tag, "target": "main"}), Authorization="token " + w.tokens["bob"])
                self.assertEqual(status, 403 if re.search(x, tag, re.ASCII) else 201, (x, tag, text))
                if status == 201:
                    w.ask("bob", "DELETE", f"{ONE}/tags/{quote(tag, safe='')}", None, 204)
            w.ask("bob", "DELETE", f"{TAGS}/{rule['id']}", None, 204)

    def test_nobody_makes_the_rules_slow(self):
        """The most expensive expressions and very many tags: the push hears so, and the server goes on."""
        w = self.world(ssh=False)
        made, here = self.tool(w)
        for n in range(50):
            self.protect(w, f"/({'a?' * 80}|b{n}){{4}}c$/")
        self.assertEqual(self.protect(w, "more", status=422)["code"], "too-many")
        head = w.git(None, "rev-parse", "HEAD", cwd=here).stdout.strip()
        lines = "".join(f"create refs/tags/{'a' * 150}{n} {head}\n" for n in range(1000))
        w.git(None, "update-ref", "--stdin", cwd=here, stdin=lines)
        begun = time.monotonic()
        push = w.start_git("bob", "push", w.url("bob/tool", "bob", "http"), "--tags", cwd=here)
        said, slowest = [], 0
        reader = threading.Thread(target=lambda: said.append(push.communicate(timeout=60)[0]))
        reader.start()
        while reader.is_alive():
            at = time.monotonic()
            w.ask("bob", "GET", ONE)
            slowest = max(slowest, time.monotonic() - at)
            time.sleep(0.02)
        self.assertIn("Push fewer tags at once", said[0])
        print(f"  refused after {time.monotonic() - begun:.2f} s, the slowest other answer took {slowest:.3f} s", file=sys.stderr)
        self.assertEqual(set(w.check(made)), {"refs/heads/main"})


if __name__ == "__main__":
    if SSHD is None:
        sys.exit("These tests need sshd: install openssh-server.")
    accounts.main(__name__)
