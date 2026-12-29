#!/usr/bin/env python3
"""Releases with their files, and topics: tests/releases/run.py [binary] [name...]

docs/RELEASES-AND-TOPICS.md says how it should be. Without a name also kills.py, which kills the server before each step of
publishing and uploading, and full_disk.py, which fills a disk. Python's standard library and git.
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from attachments.run import form  # noqa: E402
from lfs import world as lfs  # noqa: E402
from lfs.pictures import png  # noqa: E402
from repos.run import differences  # noqa: E402

PEOPLE = ("ada", "bob", "carol", "dave", "erin")
ONE = "repos/bob/tool"
API = f"api/v1/{ONE}"
OWN = f"api/blood-source/v1/{ONE}"


class Case(lfs.Case):
    """Bob's public repository, where Dave reads and Erin writes. Ada administers the site, and Carol is nobody."""
    config = ""

    def setUp(self):
        self.w = self.world(people=PEOPLE, ssh=False, config=self.config)
        self.id = self.w.create("tool", private=False)["id"]
        self.w.ask("bob", "PUT", f"{ONE}/collaborators/dave", {"permission": "read"}, 204)
        self.w.ask("bob", "PUT", f"{ONE}/collaborators/erin", {"permission": "write"}, 204)
        self.here = self.w.make("work", commits=2)
        self.url = self.w.url("bob/tool", "bob", "http")
        self.push("main")
        self.last = self.w.git(None, "rev-parse", "main", cwd=self.here).stdout.strip()

    def push(self, *words, ok=True):
        return self.w.git("bob", "push", "-q", self.url, *words, cwd=self.here, ok=ok)

    def say(self, who, method, path, body=None, want=200, headers=None):
        if isinstance(body, dict):
            body, headers = json.dumps(body), {"Content-Type": "application/json"}
        status, text, self.headers = self.w.call(method, path, body, who, headers=headers or {})
        self.assertEqual(status, want, (method, path, text[:300], self.w.server.problems()[-3:]))
        found = json.loads(text) if text and "json" in self.headers.get("Content-Type", "") else None
        return found["code"] if status >= 400 and found else found

    def api(self, who, method, path="", body=None, want=200):
        found = self.say(who, method, f"{API}/releases{path}", body, want)
        if status_is_good(want) and isinstance(found, dict) and "tag_name" in found:
            self.assertEqual(differences(found, "Release"), [])
        return found

    def release(self, tag="v1", want=201, who="bob", **more):
        return self.api(who, "POST", "", {"tag_name": tag, **more}, want)

    def send(self, r, data=b"text", name="a.txt", who="bob", want=201):
        body, headers = form(data, name)
        return self.say(who, "POST", f"{API}/releases/{r['id']}/assets", body, want, headers)

    def file(self, who, tag, name, headers=None):
        return self.w.call("GET", f"bob/tool/releases/download/{tag}/{name}", None, who, headers=headers or {})

    def tags(self):
        return {name.removeprefix("refs/tags/"): at for name, at in self.w.check(self.id).items() if name.startswith("refs/tags/")}

    def left(self):
        """Nothing waits for a tag any more."""
        self.assertEqual(self.w.query("SELECT * FROM release_intents"), [])


def status_is_good(status):
    return 200 <= status < 300


class Using(Case):

    def test_a_draft_that_is_published(self):
        r = self.release(draft=True, name="Soon", target_commitish="main")
        self.assertEqual(self.tags(), {})
        a = self.send(r, b"the program", "tool.bin")
        self.api("bob", "PATCH", f"/{r['id']}", {"tag_name": "v1.0"})
        self.assertEqual(self.file("carol", "v1.0", "tool.bin")[0], 404)
        self.assertEqual(self.w.call("GET", f"attachments/{a['uuid']}", None, "dave")[0], 404)
        done = self.api("bob", "PATCH", f"/{r['id']}", {"draft": False})
        self.assertEqual((done["id"], done["draft"], done["assets"][0]["id"]), (r["id"], False, a["id"]))
        self.assertEqual(self.tags(), {"v1.0": self.last})
        self.assertEqual(self.file(None, "v1.0", "tool.bin")[1], b"the program")
        self.left()

    def test_topics(self):
        topics = lambda who=None, repo="bob/tool": self.say(who, "GET", f"api/v1/repos/{repo}/topics")["topics"]  # noqa: E731
        put = lambda names, want=204: self.say("bob", "PUT", f"{API}/topics", {"topics": names}, want)  # noqa: E731
        put(["Git", "tools", "git", " c.x-1 "])
        self.assertEqual(topics(), ["c.x-1", "git", "tools"])
        self.assertEqual(self.w.ask("bob", "GET", ONE)["topics"], ["c.x-1", "git", "tools"])
        for who, want in (("dave", 403), ("erin", 403), ("carol", 403), (None, 401)):
            self.say(who, "PUT", f"{API}/topics", {"topics": []}, want)
        self.assertEqual(topics(), ["c.x-1", "git", "tools"])

    def test_topics_of_what_is_hidden(self):
        self.say("bob", "PUT", f"{API}/topics", {"topics": ["seen", "both"]}, 204)
        self.w.create("secret", private=True)
        self.say("bob", "PUT", "api/v1/repos/bob/secret/topics", {"topics": ["hidden", "both"]}, 204)

        def found(who, q=""):
            all_ = self.say(who, "GET", f"api/v1/topics/search?q={q}")["topics"]
            return {t["topic_name"]: t["repo_count"] for t in all_}
        self.assertEqual(found("bob"), {"seen": 1, "both": 2, "hidden": 1})
        for who in ("carol", None):
            self.assertEqual(found(who), {"seen": 1, "both": 1})
            self.assertEqual(found(who, "hid"), {})
            self.assertEqual([r["name"] for r in self.say(who, "GET", "api/v1/repos/search?q=both&topic=true")["data"]], ["tool"])
            self.assertEqual(self.say(who, "GET", "api/v1/repos/search?q=hidden&topic=true")["data"], [])
        self.assertEqual(len(self.say("bob", "GET", "api/v1/repos/search?q=both&topic=true")["data"]), 2)
        self.w.ask("bob", "DELETE", ONE, None, 204)
        self.assertEqual(found(None), {})


class Privacy(Case):
    PLACES = ("releases", "releases/latest", "releases/tags/v1", "releases/{id}", "releases/{id}/assets", "releases/{id}/assets/{file}")

    def addresses(self, r, a, repo="bob/tool"):
        out = [f"api/v1/repos/{repo}/{p.format(id=r['id'], file=a['id'])}" for p in self.PLACES]
        out += [f"{repo}/releases/download/v1/a.txt", f"{repo}/releases/download/latest/a.txt", f"{repo}/releases/latest", f"{repo}/releases/latest/download/a.txt"]
        out += [f"attachments/{a['uuid']}", f"{repo}/attachments/{a['uuid']}", f"attachments/{a['uuid']}?preview=320"]
        page = f"api/blood-source/v1/page/{repo}/releases"
        return [*out, page, f"{page}/tag/v1"]

    def test_a_private_repository(self):
        r = self.release()
        a = self.send(r, png(700, 400))
        self.w.ask("bob", "PATCH", ONE, {"private": True})
        for who in PEOPLE:
            want = 404 if who == "carol" else 200
            for path in self.addresses(r, a):
                self.assertEqual(self.w.call("GET", path, None, who)[0], 303 if want == 200 and path.endswith("tool/releases/latest") and not path.startswith("api") else want, (who, path))
        for who in ("carol", None):
            for path, missing in zip(self.addresses(r, a), self.addresses(r, a, "bob/nothing")):
                self.assertEqual(self.w.call("GET", path, None, who)[:2], self.w.call("GET", missing, None, who)[:2], (who, path))

    def test_tokens_with_few_rights(self):
        r = self.release(draft=True)
        a = self.send(r)
        self.w.ask("bob", "PATCH", ONE, {"private": True})
        for scopes, reads, writes in (("read:repository", 404, 403), ("read:issue", 403, 403), ("write:issue", 403, 403), ("write:repository", 200, 200)):
            self.w.tokens["few"] = self.w.admin("token", "create", "bob", "--name", scopes, "--scopes", scopes)
            with self.subTest(scopes=scopes):
                self.api("few", "GET", f"/{r['id']}", want=reads)
                self.api("few", "PATCH", f"/{r['id']}", {"name": "x"}, writes)
                self.assertEqual(self.w.call("GET", f"attachments/{a['uuid']}", None, "few")[0], 200 if reads == 200 else 404)
                self.assertEqual(self.w.call("GET", "bob/tool/releases/download/v1/a.txt", None, "few")[0], reads)
                body, headers = form(b"x", scopes)
                self.assertEqual(self.w.call("POST", f"{API}/releases/{r['id']}/assets", body, "few", headers=headers)[0], 201 if writes == 200 else 403)
                self.assertEqual(self.w.call("PUT", f"{API}/topics/x", None, "few")[0], 204 if writes == 200 else 403)


def main():
    if len(sys.argv) > 1 and os.sep in sys.argv[1]:
        accounts.BINARY = Path(sys.argv.pop(1)).resolve()
    if not accounts.BINARY.is_file():
        sys.exit(__doc__)
    others = []
    if not sys.argv[1:]:
        others = [subprocess.Popen([sys.executable, Path(__file__).with_name(name), str(accounts.BINARY)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT) for name in ("kills.py", "full_disk.py")]
    tests = [t for c in (Using, Privacy) for t in accounts.unittest.defaultTestLoader.loadTestsFromTestCase(c)]
    if sys.argv[1:]:
        tests = [t for t in tests if any(re.search(word, t.id()) for word in sys.argv[1:])]
    if not tests:
        sys.exit("No test has such a name.")
    good = accounts.unittest.TextTestRunner(verbosity=2).run(accounts.unittest.TestSuite(tests)).wasSuccessful()
    for job in others:
        out, _ = job.communicate()
        print(out.decode(errors="replace"), flush=True)
        good = good and job.returncode == 0
    sys.exit(not good)


if __name__ == "__main__":
    main()
