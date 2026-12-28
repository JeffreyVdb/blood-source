#!/usr/bin/env python3
"""Pictures of people, organisations and repositories: tests/avatars/run.py [binary] [name...]

What is served is made anew, small and square, and never what somebody sent. Those of private things are private. A kill before each
step of the database leaves the old picture or the new one, and what was confirmed stays. A full disk is in full_disk.py. Python's standard library.
"""

import base64
import concurrent.futures
import http.client
import json
import os
import select
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from lfs import kills, world as lfs  # noqa: E402
from lfs.pictures import gif, noise, png, size_of, turned  # noqa: E402

PEOPLE = ("ada", "bob", "carol", "dave")
API = "api/v1"
OWN = "api/blood-source/v1"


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

    def versions(self, who, *names):
        return json.loads(self.say(who, "GET", f"api/blood-source/v1/avatars?names={','.join(names)}"))

    def test_a_person(self):
        # Without one there is a cell, the same each time, and the API says where it is.
        cell = self.say("carol", "GET", "avatars/bob")
        self.assertEqual((size_of(cell), self.say(None, "GET", "avatars/BOB")), (("png", 96, 96), cell))
        self.assertNotEqual(cell, self.say(None, "GET", "avatars/carol"))
        self.assertEqual(self.versions("carol", "bob", "carol", "nobody"), {})
        self.assertTrue(json.loads(self.say("bob", "GET", f"{API}/user"))["avatar_url"].endswith("/avatars/bob"))

        self.put("bob", "user", png(1600, 1200))
        mine = self.say(None, "GET", "avatars/bob")
        self.assertEqual((size_of(mine), self.headers["Content-Type"]), (("jpeg", 320, 320), "image/jpeg"))
        self.assertIn("sandbox", self.headers["Content-Security-Policy"])
        self.assertIn("no-cache", self.headers["Cache-Control"])
        tag = self.headers["ETag"]
        self.say("carol", "GET", "avatars/bob", want=304, headers={"If-None-Match": tag})
        # Its version is in the address of the web interface, which browsers keep.
        version = self.versions(None, "Bob", "carol")
        self.assertEqual(version, {"bob": tag.strip('"')})
        self.say(None, "GET", f"avatars/bob?v={version['bob']}")
        self.assertIn("immutable", self.headers["Cache-Control"])
        self.say(None, "GET", "avatars/bob?v=0123456789abcdef")
        self.assertIn("no-cache", self.headers["Cache-Control"])

        # What shows through stays so. The same picture is a new version, so that no browser keeps the one between.
        self.put("bob", "user", png(400, 900, alpha=100))
        self.assertEqual(size_of(self.say(None, "GET", "avatars/bob")), ("png", 320, 320))
        self.put("bob", "user", png(1600, 1200))
        self.assertNotEqual(self.versions(None, "bob"), version)
        for _ in range(2):
            self.say("bob", "DELETE", f"{API}/user/avatar", want=204)
        self.assertEqual((self.say(None, "GET", "avatars/bob"), self.versions(None, "bob")), (cell, {}))

        # Another name takes it along, and the old one leads there.
        self.put("bob", "user", png(50, 50))
        mine = self.say(None, "GET", "avatars/bob")
        self.w.ask("ada", "POST", "admin/users/bob/rename", {"new_username": "robert"}, 204)
        self.assertEqual(self.say(None, "GET", "avatars/robert"), mine)
        self.say(None, "GET", "avatars/bob?v=1", want=307)
        self.assertTrue(self.headers["Location"].endswith("/avatars/robert?v=1"))
        self.say(None, "GET", "avatars/nobody", want=404)

    def test_what_is_no_picture(self):
        self.put("bob", "user", png(200, 200))
        before = self.say(None, "GET", "avatars/bob")
        svg = b'<svg xmlns="http://www.w3.org/2000/svg" width="9" height="9"><script>alert(1)</script></svg>'
        page = b"<!doctype html><script>alert(1)</script>"
        for bad in (b"", b"hello", svg, page, png(300, 300)[:200], png(10, 10, claims=(30000, 30000)), b"GIF89a" + page):
            self.assertEqual(self.put("bob", "user", bad, 422), "not-a-picture", bad[:40])
        # More pixels than there is memory for, in few bytes.
        self.assertEqual(self.put("bob", "user", png(9000, 9000), 422), "not-a-picture")
        self.assertEqual(self.put("bob", "user", noise(2000, 1700), 413), "too-large-picture")
        for body, want, code in (('{"image":"data:image/png;base64,AAAA"}', 400, "not-base64"), ('{"image":"%"}', 400, "not-base64"), ("{}", 422, None), ("[", 422, None)):
            said = json.loads(self.say("bob", "POST", f"{API}/user/avatar", body, want))
            self.assertIn(code, (None, said["code"]))
        self.say("bob", "POST", f"{API}/user/avatar", b" " * 15_000_000, want=413)
        self.assertEqual(self.say(None, "GET", "avatars/bob"), before)
        # Whatever follows the picture in its file is gone, and so is what a camera wrote.
        self.assertEqual(self.put("bob", "user", png(300, 300) + page, 422), "not-a-picture")
        self.put("bob", "user", turned(before, 6) + page)
        self.assertNotIn(b"Exif", self.say(None, "GET", "avatars/bob"))
        self.assertNotIn(b"script", self.say(None, "GET", "avatars/bob"))
        self.put("bob", "user", gif(500, 400))
        self.assertEqual(size_of(self.say(None, "GET", "avatars/bob")), ("jpeg", 320, 320))
        self.assertEqual(self.w.server.process.poll(), None)

    def test_organisations(self):
        for name, visibility in (("open", "public"), ("hidden", "private")):
            self.w.ask("bob", "POST", "orgs", {"username": name, "visibility": visibility}, 201)
            self.say("bob", "PUT", f"{OWN}/organisations/{name}/members/dave", '{"role": "writer"}', 200)
            self.put("bob", f"orgs/{name}", png(300, 300))
        missing = self.say("carol", "GET", "avatars/nobody", want=404)
        token = self.w.admin("token", "create", "bob", "--name", "few", "--scopes", "read:user")
        few = {"Authorization": "token " + token}
        self.assertEqual(self.say(None, "GET", "avatars/hidden", want=404, headers=few), missing)
        self.assertEqual(json.loads(self.say(None, "GET", f"{OWN}/avatars?names=hidden,nobody", headers=few)), {})
        for who, sees in ((None, False), ("carol", False), ("dave", True), ("bob", True), ("ada", True)):
            self.say(who, "GET", "avatars/open")
            text = self.say(who, "GET", "avatars/hidden", want=200 if sees else 404)
            self.assertTrue(sees or text == missing, text)
            self.assertEqual(set(self.versions(who, "open", "hidden", "nobody")), {"open", "hidden"} if sees else {"open"})
        # Rights to a private one can end, so a browser asks each time.
        self.say("dave", "GET", "avatars/hidden?v=" + self.versions("dave", "hidden")["hidden"])
        self.assertIn("no-cache", self.headers["Cache-Control"])
        for of, want in (("open", 403), ("hidden", 403)):
            self.put("dave", f"orgs/{of}", png(9, 9), want)
            self.say("dave", "DELETE", f"{API}/orgs/{of}/avatar", want=want)
        self.assertEqual(self.say("carol", "POST", f"{API}/orgs/hidden/avatar", coded(png(9, 9)), 404), self.say("carol", "POST", f"{API}/orgs/nobody/avatar", coded(png(9, 9)), 404))
        self.assertTrue(json.loads(self.say("bob", "GET", f"{API}/orgs/open"))["avatar_url"].endswith("/avatars/open"))
        # A person is no organisation.
        self.say("bob", "POST", f"{API}/orgs/bob/avatar", coded(png(9, 9)), 404)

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
        # The page that shows it is another one afterwards.
        page = lambda name="tool": json.loads(self.say("bob", "GET", f"api/blood-source/v1/page/bob/{name}"))["repo"].get("picture")  # noqa: E731
        first = page()
        self.assertRegex(first, "^[0-9a-f]{16}$")
        self.put("bob", "repos/bob/tool", png(30, 20))
        self.assertNotIn(page(), (first, None))
        # It goes where its repository goes, and comes back with it.
        self.w.ask("bob", "PATCH", "repos/bob/tool", {"name": "tools"}, 200)
        self.say(None, "GET", "repo-avatars/bob/tools")
        self.say("bob", "DELETE", f"{API}/repos/bob/tools/avatar", want=204)
        self.assertEqual((shape("tools"), page("tools")), ("", None))
        self.w.ask("bob", "PATCH", "repos/bob/vault", {"archived": True}, 200)
        self.assertEqual(self.put("bob", "repos/bob/vault", png(9, 9), 423), "repository-archived")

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

    def test_an_account_that_is_deleted(self):
        self.put("carol", "user", png(300, 300))
        self.w.ask("ada", "DELETE", "admin/users/carol", None, 204)
        self.say(None, "GET", "avatars/carol", want=404)
        self.assertEqual(self.versions("bob", "carol"), {})
        self.assertEqual(self.w.query("SELECT count(*) FROM avatars"), [(1,)])
        self.w.admin("person", "create", "carol", "--email", "new@example.org")
        self.assertEqual(self.versions(None, "carol"), {})
        self.assertEqual(size_of(self.say(None, "GET", "avatars/carol")), ("png", 96, 96))

    def test_room_for_another_person(self):
        # Four people are still sending. A second request by each has to give way, and a fifth person can finish.
        self.w.add_person("erin")
        data = coded(png(200, 200)).encode() + b" " * 150_000
        sending = []
        for who in PEOPLE:
            links = []
            for _ in range(2):
                link = socket.create_connection(self.w.server.address.split(":"), timeout=15)
                self.addCleanup(link.close)
                links.append(link)
                head = (f"POST /{API}/user/avatar HTTP/1.1\r\nHost: a\r\nAuthorization: Bearer {self.w.tokens[who]}\r\n"
                        f"Content-Type: application/json\r\nContent-Length: {len(data)}\r\n\r\n")
                link.sendall(head.encode() + data[:100_000])
            ready, _, _ = select.select(links, [], [], 15)
            self.assertEqual(len(ready), 1)
            refused = http.client.HTTPResponse(ready[0])
            refused.begin()
            self.assertEqual(refused.status, 503)
            links.remove(ready[0])
            sending.append(links[0])
        self.put("erin", "user", png(300, 300))
        for link in sending:
            link.sendall(data[100_000:])
            saved = http.client.HTTPResponse(link)
            saved.begin()
            self.assertEqual(saved.status, 204)

    def test_many_at_once(self):
        """Busy uploads can be tried again once a decoder is free."""
        big = png(5000, 5000)
        with concurrent.futures.ThreadPoolExecutor(12) as pool:
            jobs = [pool.submit(self.w.call, "POST", f"{API}/user/avatar", coded(big), who, headers={"Content-Type": "application/json"}) for who in PEOPLE * 3]
            answers = [j.result()[0] for j in jobs]
        self.assertTrue(set(answers) <= {204, 503} and 204 in answers, answers)
        for who in PEOPLE:
            if who not in self.versions(None, *PEOPLE):
                self.put(who, "user", big)
        self.assertEqual(set(self.versions(None, *PEOPLE)), set(PEOPLE))
        self.assertEqual(size_of(self.say(None, "GET", "avatars/bob")), ("jpeg", 320, 320))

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
            self.assertIn(there(), (200,) if status else (100, 200))
            self.assertEqual(ask("POST", coded(png(200, 200))), 204)

        def removed(n, status, name):
            self.assertIn(there(), (None,) if status else (100, None))
        return k.every_step(prepare, lambda n: ask("POST", coded(png(200, 200))), replaced) + k.every_step(prepare, lambda n: ask("DELETE"), removed)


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
