#!/usr/bin/env python3
"""Pictures of people, organisations and repositories: tests/avatars/run.py [binary] [name...]

What is served is made anew, small and square, and never what somebody sent. Those of private things are private. A kill before each
step of the database leaves the old picture or the new one, and what was confirmed stays. A full disk is in full_disk.py. Python's standard library.
"""

import base64
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from lfs import kills, world as lfs  # noqa: E402
from lfs.pictures import png, size_of  # noqa: E402

PEOPLE = ("ada", "bob", "carol", "dave")
API = "api/v1"


def coded(data):
    return json.dumps({"image": base64.b64encode(data).decode()})


class Avatars(lfs.Case):
    def setUp(self):
        self.w = self.world(people=PEOPLE, ssh=False)
        self.w.create("tool", private=False)
        self.w.create("vault")
        self.w.ask("bob", "PUT", "repos/bob/tool/collaborators/dave", {"permission": "write"}, 204)

    def say(self, who, method, path, body=None, want=200, headers=None):
        status, text, self.headers = self.w.call(method, path, body, who, headers=headers or {"Content-Type": "application/json"})
        self.assertEqual(status, want, (method, path, text[:300], self.w.server.problems()[-3:]))
        return text

    def put(self, who, of, data, want=204):
        said = self.say(who, "POST", f"{API}/{of}/avatar", coded(data), want)
        return json.loads(said)["code"] if want >= 400 else None

    def test_repositories(self):
        shape = lambda name: json.loads(self.say("bob", "GET", f"{API}/repos/bob/{name}"))["avatar_url"]  # noqa: E731
        self.assertEqual(shape("tool"), "")
        self.say("bob", "GET", "repo-avatars/bob/tool", want=404)
        for name in ("tool", "vault"):
            self.put("bob", f"repos/bob/{name}", png(300, 200))
            self.assertTrue(shape(name).endswith(f"/repo-avatars/bob/{name}"))
            self.assertEqual(size_of(self.say("bob", "GET", f"repo-avatars/bob/{name}")), ("jpeg", 200, 200))
        missing = self.say("carol", "GET", "repo-avatars/bob/nothing", want=404)
        for who in (None, "carol", "dave", "ada"):
            self.say(who, "GET", "repo-avatars/bob/tool")
            # Whoever administers the server sees every repository.
            text = self.say(who, "GET", "repo-avatars/bob/vault", want=200 if who == "ada" else 404)
            self.assertTrue(who == "ada" or text == missing, (who, text[:200]))
        self.assertEqual(self.put("dave", "repos/bob/tool", png(9, 9), 403), "no-permission")
        self.say("carol", "POST", f"{API}/repos/bob/vault/avatar", coded(png(9, 9)), 404)
        self.say(None, "POST", f"{API}/repos/bob/tool/avatar", coded(png(9, 9)), 401)
        self.say("bob", "DELETE", f"{API}/repos/bob/tool/avatar", want=204)
        self.say(None, "GET", "repo-avatars/bob/tool", want=404)

    def test_person_and_organisation(self):
        self.put("bob", "user", png(90, 90))
        self.assertEqual(size_of(self.say(None, "GET", "avatars/bob")), ("jpeg", 90, 90))
        self.w.ask("bob", "POST", "orgs", {"username": "acme", "visibility": "private"}, 201)
        self.put("bob", "orgs/acme", png(80, 80))
        self.say("bob", "GET", "avatars/acme")
        self.say("carol", "GET", "avatars/acme", want=404)
        self.put("carol", "orgs/acme", png(9, 9), 404)

    def test_agents_and_tokens(self):
        def token(account, scopes):
            secret = self.w.admin("token", "create", account, "--name", "x", "--scopes", scopes)
            return {"Authorization": "token " + secret, "Content-Type": "application/json"}

        self.w.server.stop()
        self.w.change("INSERT INTO accounts (kind, name, name_key, owner_id, created_at, updated_at) SELECT 'agent', 'robot', 'robot', id, 1, 1 FROM accounts WHERE name = 'bob'")
        self.w.start()
        self.assertEqual(json.loads(self.say(None, "POST", f"{API}/user/avatar", coded(png(9, 9)), 422, token("robot", "all")))["code"], "agent-picture")
        self.assertEqual(size_of(self.say(None, "GET", "avatars/robot")), ("png", 96, 96))
        few = token("bob", "read:user,read:repository")
        for of in ("user", "repos/bob/tool"):
            self.say(None, "POST", f"{API}/{of}/avatar", coded(png(9, 9)), 403, few)
            self.say(None, "DELETE", f"{API}/{of}/avatar", None, 403, few)

    def test_kills(self):
        """Before each step of the database, while a picture takes the place of another."""
        with tempfile.TemporaryDirectory(prefix="bs-avatars-") as top:
            shim = kills.build_shim(Path(top))
            k = kills.Killed(Path(top) / "one", shim)
            try:
                count = self.killed(k)
            finally:
                k.close()
        self.assertGreater(count, 1)

    def killed(self, k):
        def ask(method, body=None):
            try:
                return k.w.raw(method, "/api/v1/user/avatar", body, Authorization="token " + k.w.tokens["bob"], Content_Type="application/json")[0]
            except OSError:
                return 0

        def there():
            rows = k.w.query("SELECT picture FROM avatars")
            return size_of(rows[0][0])[1] if rows else None

        def prepare(n):
            assert ask("POST", coded(png(100, 100))) == 204
            return n

        def replaced(n, status, name):
            self.assertIn(status, (0, 204))
            self.assertIn(there(), (200,) if status else (100, 200))
            self.assertEqual(ask("POST", coded(png(200, 200))), 204)

        def removed(n, status, name):
            self.assertIn(status, (0, 204))
            self.assertIn(there(), (None,) if status else (100, None))
        changes = k.every_step(prepare, lambda n: ask("POST", coded(png(200, 200))), replaced)
        deletions = k.every_step(prepare, lambda n: ask("DELETE"), removed)
        self.assertGreater(min(changes, deletions), 0)
        return changes + deletions


def main():
    if len(sys.argv) > 1 and os.sep in sys.argv[1]:
        accounts.BINARY = Path(sys.argv.pop(1)).resolve()
    if not accounts.BINARY.is_file():
        sys.exit(__doc__)
    tests = [t for t in accounts.unittest.defaultTestLoader.loadTestsFromTestCase(Avatars) if not sys.argv[1:] or any(word in t.id() for word in sys.argv[1:])]
    if not tests:
        sys.exit("No test has such a name.")
    result = accounts.unittest.TextTestRunner(verbosity=2).run(accounts.unittest.TestSuite(tests))
    if not result.wasSuccessful():
        sys.exit(1)
    if not sys.argv[1:]:
        sys.exit(subprocess.run([sys.executable, Path(__file__).with_name("full_disk.py"), accounts.BINARY]).returncode)


if __name__ == "__main__":
    main()
