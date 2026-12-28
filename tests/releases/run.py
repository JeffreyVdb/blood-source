#!/usr/bin/env python3
"""Releases with their files, and topics: tests/releases/run.py [binary] [name...]

docs/RELEASES-AND-TOPICS.md says how it should be. Without a name also kills.py, which kills the server before each step of
publishing and uploading, and full_disk.py, which fills a disk. Python's standard library and git.
"""

import http.client
import json
import os
import re
import subprocess
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from attachments.run import form  # noqa: E402
from lfs import world as lfs  # noqa: E402
from lfs.pictures import png  # noqa: E402
from lfs.world import DAY, sha  # noqa: E402
from repos.run import differences  # noqa: E402

PEOPLE = ("ada", "bob", "carol", "dave", "erin")
WRITERS = ("ada", "bob", "erin")
ONE = "repos/bob/tool"
API = f"api/v1/{ONE}"
OWN = f"api/blood-source/v1/{ONE}"
RAW = {"Content-Type": "application/octet-stream"}


def at_once(*jobs):
    """Runs them side by side and answers what each said."""
    out, gate = [None] * len(jobs), threading.Barrier(len(jobs))

    def run(i, job):
        gate.wait()
        out[i] = job()
    all_ = [threading.Thread(target=run, args=(i, job)) for i, job in enumerate(jobs)]
    for t in all_:
        t.start()
    for t in all_:
        t.join()
    return out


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
        self.first, self.last = (self.w.git(None, "rev-parse", f"main{back}", cwd=self.here).stdout.strip() for back in ("~1", ""))

    def push(self, *words, ok=True):
        return self.w.git("bob", "push", "-q", self.url, *words, cwd=self.here, ok=ok)

    def tag(self, name, at="main"):
        self.push(f"{at}^{{commit}}:refs/tags/{name}")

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

    def own(self, who, method, path="", body=None, want=200):
        return self.say(who, method, f"{OWN}/releases{path}", body, want)

    def release(self, tag="v1", want=201, who="bob", **more):
        return self.api(who, "POST", "", {"tag_name": tag, **more}, want)

    def send(self, r, data=b"text", name="a.txt", who="bob", want=201):
        body, headers = form(data, name)
        return self.say(who, "POST", f"{API}/releases/{r['id']}/assets", body, want, headers)

    def file(self, who, tag, name, headers=None):
        return self.w.call("GET", f"bob/tool/releases/download/{tag}/{name}", None, who, headers=headers or {})

    def tags(self):
        return {name.removeprefix("refs/tags/"): at for name, at in self.w.check(self.id).items() if name.startswith("refs/tags/")}

    def stopped(self, *changes):
        self.w.server.stop()
        for change in changes:
            self.w.change(*change)
        self.w.start()

    def left(self):
        """Nothing waits for a tag any more."""
        self.assertEqual(self.w.query("SELECT * FROM release_intents"), [])


def status_is_good(status):
    return 200 <= status < 300


class Using(Case):
    def test_a_tag_that_is_there(self):
        self.tag("v1", "main~1")
        r = self.release(name="First", body="It *works*.")
        self.assertEqual([r[k] for k in ("tag_name", "target_commitish", "name", "body", "draft", "prerelease")], ["v1", "", "First", "It *works*.", False, False])
        self.assertEqual((r["author"]["login"], r["assets"]), ("bob", []))
        self.assertTrue(r["html_url"].endswith("/bob/tool/releases/tag/v1"))
        self.assertTrue(r["tarball_url"].endswith("/bob/tool/archive/refs/tags/v1.tar.gz"))
        for path in (f"/{r['id']}", "/latest", "/tags/v1"):
            self.assertEqual(self.api(None, "GET", path), r)
        self.assertEqual(self.api("carol", "GET"), [r])
        self.assertEqual(self.headers["X-Total-Count"], "1")
        self.assertEqual(self.tags(), {"v1": self.first})
        # One tag has one release.
        self.assertEqual(self.release(want=409), "release-exists")
        # An empty text means nothing to both servers, and our own way can empty it.
        e = self.api("erin", "PATCH", f"/{r['id']}", {"name": "", "body": "Other", "prerelease": True})
        self.assertEqual([e[k] for k in ("name", "body", "prerelease", "published_at")], ["First", "Other", True, r["published_at"]])
        self.api(None, "GET", "/latest", want=404)
        self.assertEqual(self.own("bob", "PATCH", f"/{r['id']}", {"title": "", "body": "", "prerelease": False})["name"], "v1")
        # Its tag stays, and it can come back.
        self.assertEqual(self.say("bob", "DELETE", f"{API}/tags/v1", want=409), "tag-has-release")
        self.api("bob", "DELETE", f"/{r['id']}", want=204)
        self.api("bob", "GET", f"/{r['id']}", want=404)
        self.assertEqual(self.tags(), {"v1": self.first})
        [gone] = self.own("bob", "GET", "/deleted")
        self.assertEqual((gone["id"], gone["tag_name"]), (r["id"], "v1"))
        self.assertEqual(self.own("bob", "POST", f"/{r['id']}/undelete")["name"], "v1")
        self.assertEqual(self.own("bob", "GET", "/deleted"), [])
        self.api("bob", "DELETE", "/tags/v1", want=204)
        self.say("bob", "DELETE", f"{API}/tags/v1", want=204)
        self.assertEqual(self.tags(), {})

    def test_a_tag_that_is_made(self):
        self.push("main~1:refs/heads/old")
        for tag, target, at in (("v1", None, self.last), ("v2", "old", self.first), ("v3", self.first, self.first), ("a/b/c", "main", self.last)):
            r = self.release(tag, target_commitish=target)
            self.assertEqual((r["draft"], r["target_commitish"]), (False, target or ""))
            self.assertEqual(self.tags()[tag], at)
        # A tag with words of its own.
        self.release("v4", tag_message="Words of its own")
        self.assertEqual(self.w.git(None, f"--git-dir={self.w.directory(self.id)}", "cat-file", "-t", "refs/tags/v4").stdout.strip(), "tag")
        self.assertIn("Words of its own", self.w.git(None, f"--git-dir={self.w.directory(self.id)}", "cat-file", "-p", "refs/tags/v4").stdout)
        # Like any push it is told and recorded.
        self.assertEqual(self.w.query("SELECT count(*) FROM pushes")[0][0], 1 + 1 + 5)
        for tag, target, want in (("v5", "none", 404), ("v5", "0" * 40, 404), ("a b", None, 422), ("-x", None, 422), ("", None, 422), ("a/b", None, 409), ("x" * 256, None, 422)):
            with self.subTest(tag=tag[:9], target=target):
                self.release(tag, want=want, target_commitish=target)
        self.api("bob", "POST", "", {"name": "x"}, 422)
        self.w.create("empty")
        self.assertEqual(self.say("bob", "POST", "api/v1/repos/bob/empty/releases", {"tag_name": "v1"}, 422), "repository-empty")
        self.assertEqual(len(self.tags()), 5)
        self.assertEqual(len(self.api("bob", "GET")), 5)
        self.left()

    def test_a_draft_that_is_published(self):
        r = self.release(draft=True, name="Soon", target_commitish="main")
        self.assertEqual(self.tags(), {})
        a = self.send(r, b"the program", "tool.bin")
        self.api("bob", "PATCH", f"/{r['id']}", {"tag_name": "v1.0"})
        self.assertEqual(self.file("carol", "v1.0", "tool.bin")[0], 404)
        done = self.api("bob", "PATCH", f"/{r['id']}", {"draft": False})
        self.assertEqual((done["id"], done["draft"], done["assets"][0]["id"]), (r["id"], False, a["id"]))
        self.assertEqual(self.tags(), {"v1.0": self.last})
        self.assertEqual(self.file(None, "v1.0", "tool.bin")[1], b"the program")
        # Back to a draft: nobody sees it, and its tag stays.
        self.api("bob", "PATCH", f"/{r['id']}", {"draft": True})
        self.assertEqual(self.file(None, "v1.0", "tool.bin")[0], 404)
        self.assertEqual(self.api(None, "GET"), [])
        self.assertEqual(self.tags(), {"v1.0": self.last})
        # A published one gets another tag.
        self.api("bob", "PATCH", f"/{r['id']}", {"draft": False})
        other = self.api("bob", "PATCH", f"/{r['id']}", {"tag_name": "v1.1", "target_commitish": self.first})
        self.assertEqual((other["tag_name"], other["draft"]), ("v1.1", False))
        self.assertEqual(self.tags(), {"v1.0": self.last, "v1.1": self.first})
        self.left()

    def test_a_publication_that_is_refused(self):
        """What somebody wrote stays, as a draft, and a new one is not there at all."""
        self.w.ask("bob", "POST", f"{ONE}/tags", {"tag_name": "v1/x"}, 201)
        r = self.release("v1", draft=True)
        self.assertEqual(self.api("bob", "PATCH", f"/{r['id']}", {"draft": False, "body": "New"}, 409), "tag-in-the-way")
        self.assertEqual(self.api("bob", "GET", f"/{r['id']}")["draft"], True)
        self.release("v1/x/y", want=409)
        self.assertEqual(len(self.api("bob", "GET")), 1)
        self.left()

    def test_what_a_push_does_to_the_tag(self):
        self.tag("v1")
        r = self.release()
        a = self.send(r)
        state = lambda: self.say("carol", "GET", "api/blood-source/v1/page/bob/tool/releases/tag/v1")["release"]["tag_state"]  # noqa: E731
        self.assertEqual(state(), "there")
        self.push("--force", "main~1:refs/tags/v1")
        self.assertEqual(state(), "moved")
        self.push("--force", "main:refs/tags/v1")
        self.assertEqual(state(), "there")
        self.push(":refs/tags/v1")
        self.assertEqual(state(), "gone")
        self.assertEqual(self.w.call("GET", "bob/tool/archive/refs/tags/v1.zip")[0], 404)
        # It stays published with its files, and changing its notes makes no tag.
        self.assertEqual(self.api("carol", "GET")[0]["assets"], [a])
        self.assertEqual(self.file(None, "v1", "a.txt")[0], 200)
        self.api("bob", "PATCH", f"/{r['id']}", {"body": "Still here"})
        self.assertEqual(self.tags(), {})
        # Publishing it again does.
        self.api("bob", "PATCH", f"/{r['id']}", {"draft": True})
        self.api("bob", "PATCH", f"/{r['id']}", {"draft": False})
        self.assertEqual((self.tags(), state()), ({"v1": self.last}, "there"))

    def test_a_branch_with_the_name_of_the_tag(self):
        """Everything that a release or a tag names is of the tag, and never of a branch that somebody calls the same."""
        self.tag("v1")
        r = self.release()
        self.push("main~1:refs/heads/v1")
        archive = lambda url: self.w.call("GET", url.split("/", 3)[3], None, "bob")  # noqa: E731
        of = {name: [archive(f"http://x/bob/tool/archive/{at}{end}")[2]["ETag"] for end in (".zip", ".tar.gz")] for name, at in (("tag", self.last), ("branch", self.first))}
        [tag] = self.say("bob", "GET", f"{API}/tags")
        for shape in (r, self.api(None, "GET", "/latest"), tag, self.say("bob", "GET", f"{API}/tags/v1")):
            got = [archive(shape[kind]) for kind in ("zipball_url", "tarball_url")]
            self.assertEqual([(status, headers["ETag"]) for status, _, headers in got], [(200, one) for one in of["tag"]], shape["zipball_url"])
            self.assertIn("tool-v1.zip", got[0][2]["Content-Disposition"])
        # The short address is the branch, as at both servers.
        self.assertEqual(archive("http://x/bob/tool/archive/v1.zip")[2]["ETag"], of["branch"][0])
        page = self.say("bob", "GET", "api/blood-source/v1/page/bob/tool/releases/tag/v1")["release"]
        self.assertEqual((page["commit"], page["tag_state"]), (self.last, "there"))

    def test_another_tag_that_is_refused(self):
        """A published release stays as it was, with all of its fields, and nobody is told anything."""
        self.w.ask("bob", "POST", f"{ONE}/tags", {"tag_name": "a/x"}, 201)
        r = self.release()
        before, told = self.api(None, "GET", f"/{r['id']}"), self.w.query("SELECT count(*) FROM events WHERE kind LIKE 'release.%'")
        change = {"tag_name": "a", "name": "New", "body": "New", "prerelease": True}
        self.assertEqual(self.api("bob", "PATCH", f"/{r['id']}", change, 409), "tag-in-the-way")
        self.assertEqual(self.api(None, "GET", f"/{r['id']}"), before)
        self.assertEqual(self.w.query("SELECT count(*) FROM events WHERE kind LIKE 'release.%'"), told)
        now = self.api("bob", "PATCH", f"/{r['id']}", {**change, "tag_name": "b"})
        self.assertEqual((now["tag_name"], now["name"], now["body"], now["prerelease"]), ("b", "New", "New", True))
        self.assertEqual(self.w.query("SELECT kind FROM events WHERE kind LIKE 'release.%' ORDER BY id"), [("release.published",), ("release.edited",)])
        self.left()

    def test_a_protected_tag(self):
        """A release makes a protected tag only for those whom the rule lists, and what is refused changes nothing."""
        protect = lambda *people: self.say("bob", "POST", f"{API}/tag_protections", {"name_pattern": "v*", "whitelist_usernames": list(people)}, 201)  # noqa: E731
        protect("erin")
        state = lambda: (self.tags(), self.api("bob", "GET"), self.w.query("SELECT count(*) FROM events"))  # noqa: E731
        before = state()
        # Not even who owns the repository. The API of both servers, and our own, which the page uses.
        said = json.loads(self.w.call("POST", f"{API}/releases", json.dumps({"tag_name": "v1"}), "bob", headers={"Content-Type": "application/json"})[1])
        self.assertEqual((said["code"], said["values"]), ("tag-protected", {"from": "create"}))
        self.assertIn("A rule protects tags of this name", said["message"])
        self.assertEqual(self.own("bob", "POST", "", {"tag": "v1"}, 403), "tag-protected")
        self.assertEqual(state(), before)
        # A draft makes no tag, so everybody who writes can prepare one. It stays as it was when publishing it is refused.
        r = self.release("v1", draft=True)
        before = state()
        self.assertEqual(self.api("bob", "PATCH", f"/{r['id']}", {"draft": False, "body": "New"}, 403), "tag-protected")
        self.assertEqual(state(), before)
        self.api("erin", "PATCH", f"/{r['id']}", {"draft": False})
        self.assertEqual(self.tags(), {"v1": self.last})
        # Moving a published release to another tag makes that one.
        self.assertEqual(self.api("bob", "PATCH", f"/{r['id']}", {"tag_name": "v2"}, 403), "tag-protected")
        # What makes no tag asks no rule: other fields, a name that no rule has, and a tag that is there.
        self.api("bob", "PATCH", f"/{r['id']}", {"body": "Changed"})
        self.release("w1")
        self.say("erin", "POST", f"{API}/tags", {"tag_name": "v3"}, 201)
        self.release("v3")
        # Deleting a release leaves its tag, and the tag has its rule still.
        self.api("bob", "DELETE", f"/{r['id']}", None, 204)
        self.say("bob", "DELETE", f"{API}/tags/v1", None, 403)
        self.assertEqual(set(self.tags()), {"v1", "v3", "w1"})
        self.left()

    def test_our_own_answers(self):
        """They say what the other two servers do not: the version, and the hash of each file."""
        r = self.release()
        self.send(r, b"text")
        for path in ("/latest", "/tags/v1", f"/{r['id']}"):
            mine, theirs = self.own("dave", "GET", path), self.api("dave", "GET", path)
            self.assertEqual((mine.pop("version"), mine["assets"][0].pop("sha256")), (3, sha(b"text")))
            self.assertEqual(mine, theirs)
        now = self.own("bob", "PATCH", f"/{r['id']}", {"title": "A", "version": 3})
        self.assertEqual(now["version"], 4)
        self.assertEqual(self.own("erin", "PATCH", f"/{r['id']}", {"title": "B", "version": 3}, 409), "outdated")
        draft = self.own("bob", "POST", "", {"tag": "side/v2", "draft": True}, 201)
        self.assertEqual(self.own("bob", "GET", "/tags/side%2Fv2"), draft)
        for path in ("/tags/side/v2", f"/{draft['id']}"):
            self.own("dave", "GET", path, want=404)

    def test_two_who_write(self):
        r = self.own("bob", "POST", "", {"tag": "v1", "draft": True}, 201)
        page = self.say("erin", "GET", f"api/blood-source/v1/page/bob/tool/releases/edit/v1")
        version = page["release"]["version"]
        self.own("erin", "PATCH", f"/{r['id']}", {"body": "Hers", "version": version})
        self.assertEqual(self.own("bob", "PATCH", f"/{r['id']}", {"body": "His", "version": version}, 409), "outdated")
        self.assertEqual(self.api("bob", "GET", f"/{r['id']}")["body"], "Hers")

    def test_lists(self):
        for tag, more in (("v1", {}), ("v2-rc", {"prerelease": True}), ("w1", {"name": "Hundred% _ok_"}), ("v3", {"draft": True})):
            self.release(tag, **more)
        names = lambda query, who="bob": [r["tag_name"] for r in self.api(who, "GET", query)]  # noqa: E731
        self.assertEqual(names(""), ["v3", "w1", "v2-rc", "v1"])
        self.assertEqual(names("", None), ["w1", "v2-rc", "v1"])
        for query, want in (("?draft=true", ["v3"]), ("?draft=false&pre-release=false", ["w1", "v1"]), ("?pre-release=true", ["v2-rc"]), ("?q=%25%20_", ["w1"]), ("?q=V", ["v3", "v2-rc", "v1"]),
                            ("?tag_filter=v*", ["v3", "v2-rc", "v1"]), ("?tag_filter=v_", []), ("?tag_filter=v1", ["v1"]), ("?limit=1&page=2", ["w1"])):
            self.assertEqual(names(query), want, query)
        self.assertEqual(names("?draft=true", None), [])
        self.assertEqual(self.headers["X-Total-Count"], "0")
        self.api(None, "GET", "?tag_filter=" + "*a" * 9, want=422)

    def test_files(self):
        r = self.release("side/v1")
        whole = png(400, 300)
        a = self.send(r, whole, "a picture.png")
        self.assertTrue(a["browser_download_url"].endswith("/bob/tool/releases/download/side/v1/a%20picture.png"), a)
        self.assertEqual(differences(a, "Attachment"), [])
        for tag in ("side/v1", "side%2Fv1", "latest"):
            status, text, headers = self.file(None, tag, "a%20picture.png")
            self.assertEqual((status, text), (200, whole), tag)
        self.assertEqual(self.w.call("GET", "bob/tool/releases/latest/download/a%20picture.png")[1], whole)
        self.assertEqual(self.w.call("GET", f"attachments/{a['uuid']}")[1], whole)
        self.assertEqual(self.w.call("GET", "bob/tool/releases/latest")[::2][0], 303)
        for tag, name in (("side", "v1"), ("side/v1", "none"), ("side/v1", "a%20picture.png/x"), ("none", "a%20picture.png"), ("side/v1", ""), ("", "")):
            self.assertEqual(self.file(None, tag, name)[0], 404, (tag, name))
        # Ranges, and the same answer again.
        status, part, headers = self.file(None, "side/v1", "a%20picture.png", {"Range": "bytes=10-19"})
        self.assertEqual((status, part), (206, whole[10:20]))
        self.assertEqual(self.file(None, "side/v1", "a%20picture.png", {"If-None-Match": headers["ETag"]})[0], 304)
        # Whole ones count: five above.
        self.assertEqual(self.api(None, "GET", f"/{r['id']}/assets/{a['id']}")["download_count"], 5)
        # Names are unique in a release.
        self.assertEqual(self.send(r, b"x", "a picture.png", want=409), "asset-exists")
        b = self.send(r, b"x", "b")
        place = f"/{r['id']}/assets/{b['id']}"
        self.assertEqual(self.api("bob", "PATCH", place, {"name": "a picture.png"}, 409), "asset-exists")
        self.assertEqual(self.api("bob", "PATCH", place, {"browser_download_url": "https://example.org/x"}, 422), "no-linked-assets")
        self.assertEqual(self.api("bob", "PATCH", place, {"name": "c"}, 201)["name"], "c")
        self.assertEqual([x["name"] for x in self.api(None, "GET", f"/{r['id']}/assets")], ["a picture.png", "c"])
        # Deleted, another one in its place, and back.
        self.api("bob", "DELETE", place, want=204)
        self.assertEqual(self.file(None, "side/v1", "c")[0], 404)
        self.assertEqual(self.w.call("GET", f"attachments/{b['uuid']}", None, "bob")[0], 404)
        c = self.send(r, b"new", "c")
        self.assertEqual(self.own("bob", "POST", f"{place}/undelete", want=409), "asset-exists")
        self.assertEqual([x["id"] for x in self.own("bob", "GET", f"/{r['id']}/deleted-assets")], [b["id"]])
        self.api("bob", "DELETE", f"/{r['id']}/assets/{c['id']}", want=204)
        self.own("bob", "POST", f"{place}/undelete")
        self.assertEqual(self.file(None, "side/v1", "c")[1], b"x")
        # An address elsewhere is no file, whatever comes with it.
        place = f"{API}/releases/{r['id']}/assets"
        parts = lambda *names: ("".join(f'--q\r\nContent-Disposition: form-data; name="{name}"{more}\r\n\r\n{text}\r\n' for name, more, text in names) + "--q--\r\n").encode()  # noqa: E731
        link, some = ("external_url", "", "https://example.org/x"), ("attachment", '; filename="with"', "text")
        kind = {"Content-Type": "multipart/form-data; boundary=q"}
        for body, headers, query in ((parts(link), kind, ""), (parts(link, some), kind, ""), (parts(some, link), kind, "?name=x"), (parts(some), kind, "?external_url=https%3A%2F%2Fexample.org")):
            self.assertEqual(self.say("bob", "POST", place + query, body, 422, headers), "no-linked-assets", (body, query))
        # A body of the type of a plain form is never a file, whatever is in it and however long it is.
        link = b"external_url=https%3A%2F%2Fexample.org"
        for body, code in ((link, "no-linked-assets"), (b"external%5Furl=x", "no-linked-assets"), (b"name=" + b"a" * 9000 + b"&" + link, "no-linked-assets"), (link + b"\n", "no-linked-assets"),
                           (b"", "form-is-no-file"), (b"external_url=", "form-is-no-file"), (b"a\nb", "form-is-no-file"), (b"a" * 70_000, "form-is-no-file")):
            for kind_of in ("application/x-www-form-urlencoded", "Application/X-WWW-Form-Urlencoded; charset=utf-8"):
                self.assertEqual(self.say("bob", "POST", f"{place}?name=x", body, 422, {"Content-Type": kind_of}), code, body[:50])
        # What it is told to do works.
        status, text, _ = self.w.call("POST", f"{place}?name=x", b"a", "bob", headers={"Content-Type": "application/x-www-form-urlencoded"})
        self.assertIn("Content-Type: application/octet-stream", json.loads(text)["message"])
        x = self.say("bob", "POST", f"{place}?name=x", link, 201, RAW)
        self.api("bob", "DELETE", f"/{r['id']}/assets/{x['id']}", want=204)
        self.assertEqual(list((self.w.data / "large-files" / "tmp").iterdir()), [])
        self.say("bob", "POST", place, parts(some, ("external_url", "", "")), 201, kind)
        # Nothing of one release answers for another.
        other = self.release("v2")
        for method, body in (("GET", None), ("PATCH", {"name": "d"}), ("DELETE", None)):
            self.api("bob", method, f"/{other['id']}/assets/{a['id']}", body, 404)

    def test_nothing_runs_in_our_page(self):
        r = self.release()
        for name, data in (("a.html", b"<!doctype html><script>alert(1)</script>"), ("a.svg", b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'), ("a.js", b"alert(1)")):
            self.send(r, data, name)
            status, text, headers = self.file(None, "v1", name)
            self.assertEqual((status, text), (200, data))
            self.assertIn("sandbox", headers["Content-Security-Policy"])
            self.assertIn("default-src 'none'", headers["Content-Security-Policy"])
            self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
            self.assertNotIn("html", headers["Content-Type"])
            self.assertNotIn("javascript", headers["Content-Type"])

    def test_files_in_the_notes(self):
        """A picture in the notes is seen by those who see the release."""
        a = self.say("bob", "POST", f"{OWN}/attachments?name=a.png", png(30, 20), 201, RAW)
        r = self.release(draft=True, body=f"![x](/attachments/{a['uuid']})")
        seen = lambda who: self.w.call("GET", f"attachments/{a['uuid']}", None, who)[0]  # noqa: E731
        self.assertEqual([seen(who) for who in (*PEOPLE, None)], [200, 200, 404, 404, 200, 404])
        self.api("bob", "PATCH", f"/{r['id']}", {"draft": False})
        self.assertEqual({seen(who) for who in (*PEOPLE, None)}, {200})
        self.assertEqual(self.api(None, "GET", "/latest")["assets"], [])
        # What the notes do not name any more is its author's alone again.
        self.api("bob", "PATCH", f"/{r['id']}", {"body": "No picture"})
        self.assertEqual([seen(who) for who in (*PEOPLE, None)], [404, 200, 404, 404, 404, 404])

    def test_a_picture_from_somebody_elses_draft(self):
        """Whoever may read a picture can use it, and then it stays for as long as their text does."""
        put = lambda name: self.say("bob", "POST", f"{OWN}/attachments?name={name}", name.encode(), 201, RAW)["uuid"]  # noqa: E731
        names = ("release", "issue", "comment", "merge", "nobody")
        pictures = {name: put(name) for name in names}
        at = lambda name: f"![x](/attachments/{pictures[name]})"  # noqa: E731
        first = self.release(draft=True, body=" ".join(map(at, names)))
        self.release("v2", who="erin", draft=True, body=at("release"))
        issue = self.w.ask("erin", "POST", f"{ONE}/issues", {"title": "i", "body": at("issue")}, 201)["number"]
        self.w.ask("erin", "POST", f"{ONE}/issues/{issue}/comments", {"body": at("comment")}, 201)
        self.w.commit(self.here, "topic")
        self.push("main:topic")
        self.w.ask("erin", "POST", f"{ONE}/pulls", {"title": "m", "head": "topic", "base": "main", "body": at("merge")}, 201)
        # Who cannot read it cannot use it either, and it shows them nothing.
        self.w.ask("dave", "POST", f"{ONE}/issues/{issue}/comments", {"body": at("nobody")}, 201)
        seen = lambda who: {name for name, uuid in pictures.items() if self.w.call("GET", f"attachments/{uuid}", None, who)[0] == 200}  # noqa: E731
        self.assertEqual((seen("erin"), seen("dave")), (set(names), {"issue", "comment", "merge"}))
        self.api("bob", "DELETE", f"/{first['id']}", want=204)
        self.stopped(("UPDATE releases SET purge_after = 1 WHERE deleted_at IS NOT NULL",), (f"UPDATE attachments SET created_at = created_at - {DAY + 1000}",))
        self.w.run_task("cleanup")
        self.w.run_task("attachments")
        self.stopped(("UPDATE attachments SET unused_since = 1 WHERE unused_since IS NOT NULL",))
        self.w.run_task("attachments")
        self.assertEqual((seen("erin"), seen("dave")), (set(names) - {"nobody"}, {"issue", "comment", "merge"}))
        self.assertEqual({name for (name,) in self.w.query("SELECT name FROM attachments")}, set(names) - {"nobody"})

    def test_an_asset_belongs_to_its_release_alone(self):
        """An issue, a comment and the notes of another release can name its address, and nothing comes of it."""
        r, other = self.release(), self.release("v2")
        a = self.send(r, b"public for now", "a.bin")
        at = f"/attachments/{a['uuid']}"
        self.w.ask("bob", "POST", f"{ONE}/issues", {"title": "i", "body": f"See {at}"}, 201)
        self.w.ask("bob", "POST", f"{ONE}/issues/1/comments", {"body": f"![x]({at})"}, 201)
        self.api("bob", "PATCH", f"/{other['id']}", {"body": f"[x]({at})"})
        uses = lambda: self.w.query("SELECT issue_id, release_id, place FROM attachment_uses")  # noqa: E731
        self.assertEqual(uses(), [(None, r["id"], "listed")])
        seen = lambda: [self.w.call("GET", at[1:], None, who)[0] for who in (*PEOPLE, None)]  # noqa: E731
        self.assertEqual(set(seen()), {200})
        self.assertEqual(self.w.ask("bob", "GET", f"{ONE}/issues/1")["assets"], [])
        for place in ("issues/1/assets", "issues/comments/1/assets"):
            for method, body in (("GET", None), ("PATCH", {"name": "b"}), ("DELETE", None)):
                self.say("bob", method, f"{API}/{place}/{a['id']}", body, 404)
        # Deleted, it comes back only through its release.
        self.api("bob", "DELETE", f"/{r['id']}/assets/{a['id']}", want=204)
        self.say("bob", "POST", f"{OWN}/attachments/{a['uuid']}/undelete", want=404)
        self.w.ask("bob", "PATCH", f"{ONE}/issues/1", {"body": f"Again {at}"}, 201)
        self.own("bob", "POST", f"/{r['id']}/assets/{a['id']}/undelete")
        self.assertEqual(uses(), [(None, r["id"], "listed")])
        # Withdrawn, only those see it who may write, and what is written now changes nothing about that.
        self.api("bob", "PATCH", f"/{r['id']}", {"draft": True})
        self.w.ask("bob", "PATCH", f"{ONE}/issues/1", {"body": f"Once more {at}"}, 201)
        self.assertEqual(seen(), [200, 200, 404, 404, 200, 404])
        self.api("bob", "PATCH", f"/{r['id']}", {"draft": False})
        self.assertEqual(set(seen()), {200})

    def test_deleted_lists_have_pages(self):
        r = self.release()
        for n in range(3):
            a = self.send(r, b"x", f"f{n}")
            self.api("bob", "DELETE", f"/{r['id']}/assets/{a['id']}", want=204)
            self.release("again", draft=True, name=f"r{n}")
            self.api("bob", "DELETE", "/tags/again", want=204)
        for path, want in ((f"/{r['id']}/deleted-assets", ["f2", "f1", "f0"]), ("/deleted", ["r2", "r1", "r0"]), ("/deleted?tag=again", ["r2", "r1", "r0"])):
            mark = "&" if "?" in path else "?"
            self.assertEqual([x["name"] for x in self.own("bob", "GET", path)], want)
            self.assertEqual([[x["name"] for x in self.own("bob", "GET", f"{path}{mark}limit=2&page={page}")] for page in (1, 2, 3)], [want[:2], want[2:], []])
            self.assertEqual(self.headers["X-Total-Count"], "3")
        self.assertEqual(self.own("bob", "GET", "/deleted?tag=v1"), [])
        page = self.say("bob", "GET", "api/blood-source/v1/page/bob/tool/releases/deleted?page=2")
        self.assertEqual((page["items"], page["number"], page["total"]), ([], 2, 3))
        self.assertEqual(self.say("bob", "GET", "api/blood-source/v1/page/bob/tool/releases/edit/v1")["deleted_total"], 3)

    def test_topics(self):
        topics = lambda who=None, repo="bob/tool": self.say(who, "GET", f"api/v1/repos/{repo}/topics")["topics"]  # noqa: E731
        put = lambda names, want=204: self.say("bob", "PUT", f"{API}/topics", {"topics": names}, want)  # noqa: E731
        put(["Git", "tools", "git", " c.x-1 "])
        self.assertEqual(topics(), ["c.x-1", "git", "tools"])
        self.assertEqual(self.w.ask("bob", "GET", ONE)["topics"], ["c.x-1", "git", "tools"])
        for bad in ("a b", "-a", ".a", "\u00e9", "x" * 36, "a_b"):
            self.assertEqual(put([bad], 422), "bad-topics", bad)
        self.assertEqual(put([f"t{n}" for n in range(26)], 422), "too-many")
        put([f"t{n}" for n in range(25)])
        self.assertEqual(self.say("bob", "PUT", f"{API}/topics/more", want=422), "too-many")
        self.say("bob", "DELETE", f"{API}/topics/t1", want=204)
        self.say("bob", "PUT", f"{API}/topics/more", want=204)
        self.say("bob", "PUT", f"{API}/topics/more", want=204)
        self.say("bob", "DELETE", f"{API}/topics/none", want=404)
        for who, want in (("dave", 403), ("erin", 403), ("carol", 403), (None, 401)):
            self.say(who, "PUT", f"{API}/topics", {"topics": []}, want)
        self.assertEqual(len(topics()), 25)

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

    def test_memory(self):
        """A file goes to the disk as it comes. The server never has all of it in memory."""
        r = self.release()
        body, headers = form(os.urandom(60_000_000), "big")

        def used():
            text = Path(f"/proc/{self.w.server.process.pid}/status").read_text()
            return int(re.search(r"^RssAnon:\s+(\d+)", text, re.M)[1]) * 1024

        before = used()
        link = http.client.HTTPConnection(self.w.server.address, timeout=60)
        self.addCleanup(link.close)
        link.putrequest("POST", f"/{API}/releases/{r['id']}/assets")
        for name, value in {**headers, "Authorization": "Bearer " + self.w.tokens["bob"], "Content-Length": str(len(body))}.items():
            link.putheader(name, value)
        link.endheaders(body[:-1])
        # All but one piece of it is on the disk.
        lfs.until(lambda: sum(f.stat().st_size for f in (self.w.data / "large-files" / "tmp").iterdir()) > 59_000_000)
        self.assertLess(used() - before, 20_000_000)
        link.send(body[-1:])
        self.assertEqual(link.getresponse().status, 201)


class Privacy(Case):
    PLACES = ("releases", "releases/latest", "releases/tags/v1", "releases/{id}", "releases/{id}/assets", "releases/{id}/assets/{file}")

    def addresses(self, r, a, repo="bob/tool"):
        out = [f"api/v1/repos/{repo}/{p.format(id=r['id'], file=a['id'])}" for p in self.PLACES]
        out += [f"{repo}/releases/download/v1/a.txt", f"{repo}/releases/download/latest/a.txt", f"{repo}/releases/latest", f"{repo}/releases/latest/download/a.txt"]
        out += [f"attachments/{a['uuid']}", f"{repo}/attachments/{a['uuid']}", f"attachments/{a['uuid']}?preview=320"]
        page = f"api/blood-source/v1/page/{repo}/releases"
        return [*out, page, f"{page}/tag/v1"]

    def test_a_draft_is_not_there(self):
        """For everybody who may not write, all is as if it had never been made."""
        others = ("carol", "dave", None)
        everywhere = ["api/v1/repos/bob/tool", "api/v1/repos/search", "api/v1/repos/bob/tool/tags", "api/v1/users/bob/activities/feeds", "api/blood-source/v1/page/bob/tool", "api/blood-source/v1/page/bob/tool/tags", "api/blood-source/v1/page/bob", "api/blood-source/v1/page/explore/repos"]

        def looks(paths):
            out = {}
            for who in others:
                for path in paths:
                    status, text, headers = self.w.call("GET", path, None, who)
                    # The clock goes on, and the server counts how long it took.
                    out[who, path] = (status, re.sub(rb'"updated_at":"[^"]*"', b"", text), {k: v for k, v in headers.items() if k not in ("Date", "ETag", "Server-Timing", "X-Request-Id")})
            return out
        before = looks(everywhere)
        nobody = {"id": 999_999, "uuid": "0a1b2c3d-0000-4000-8000-000000000000"}
        never = looks(self.addresses(nobody, nobody))
        r = self.release(draft=True, name="Secret plan")
        a = self.send(r, png(700, 400))
        self.assertEqual(looks(everywhere), before)
        now = looks(self.addresses(r, a))
        for (path, mine), missing in zip(((k, v) for k, v in now.items()), never.values()):
            self.assertEqual(mine, missing, path)
        for who in WRITERS:
            self.assertEqual(self.api(who, "GET", f"/{r['id']}")["name"], "Secret plan")
            self.assertEqual(self.w.call("GET", f"attachments/{a['uuid']}", None, who)[0], 200)
        # Nor may they do something with it. They hear the same about one that never was.
        for method, path, body in (("PATCH", "/{}", {"name": "x"}), ("DELETE", "/{}", None), ("POST", "/{}/assets", {}), ("DELETE", "/{}/assets/1", None)):
            for who in others:
                got, want = (self.w.call(method, f"{API}/releases{path.format(n)}", body, who, headers={"Content-Type": "application/json"})[:2] for n in (r["id"], 999_999))
                self.assertEqual(got, want, (who, method, path))
        # Somebody cannot find out by writing the address of its file into a text of their own.
        self.say("carol", "POST", f"{API}/issues", {"title": "x", "body": f"/attachments/{a['uuid']}"}, 201)
        self.assertEqual(self.w.call("GET", f"attachments/{a['uuid']}", None, "carol")[0], 404)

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
        self.w.tokens["never"] = "0" * 40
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

    def test_who_lost_the_right_while_uploading(self):
        r = self.release()
        body, headers = form(os.urandom(3_000_000), "late")
        link = http.client.HTTPConnection(self.w.server.address, timeout=30)
        self.addCleanup(link.close)
        link.putrequest("POST", f"/{API}/releases/{r['id']}/assets")
        for name, value in {**headers, "Authorization": "Bearer " + self.w.tokens["erin"], "Content-Length": str(len(body))}.items():
            link.putheader(name, value)
        link.endheaders(body[:-1])
        lfs.until(lambda: list((self.w.data / "large-files" / "tmp").iterdir()))
        self.w.ask("bob", "DELETE", f"{ONE}/collaborators/erin", None, 204)
        link.send(body[-1:])
        self.assertEqual(link.getresponse().status, 403)
        self.assertEqual(self.api("bob", "GET", f"/{r['id']}/assets"), [])
        self.assertEqual(list((self.w.data / "large-files" / "tmp").iterdir()), [])

    def test_switched_off(self):
        r = self.release()
        a = self.send(r)
        self.w.ask("bob", "PATCH", ONE, {"has_releases": False})
        for who in PEOPLE:
            for path in self.addresses(r, a):
                self.assertEqual(self.w.call("GET", path, None, who)[0], 404, (who, path))
        self.release("v2", want=404)
        self.assertEqual(self.w.ask("bob", "GET", ONE)["has_releases"], False)
        # Nothing is gone.
        self.w.ask("bob", "PATCH", ONE, {"has_releases": True})
        self.assertEqual(self.api(None, "GET"), [self.api("bob", "GET", f"/{r['id']}")])

    def test_archived(self):
        r = self.release()
        draft = self.release("v2", draft=True)
        self.w.ask("bob", "PATCH", ONE, {"archived": True})
        self.assertEqual(len(self.api("bob", "GET")), 2)
        self.assertEqual(self.api(None, "GET"), [r])
        for method, path, body in (("POST", "", {"tag_name": "v3"}), ("PATCH", f"/{draft['id']}", {"draft": False}), ("DELETE", f"/{r['id']}", None)):
            self.assertEqual(self.api("bob", method, path, body, 423), "repository-archived")
        self.send(r, want=423)
        self.say("bob", "PUT", f"{API}/topics/x", want=423)

    def test_with_another_owner_and_name(self):
        r = self.release()
        self.send(r)
        self.w.ask("ada", "POST", "orgs", {"username": "acme"}, 201)
        self.w.ask("bob", "PATCH", ONE, {"name": "newer"})
        self.w.ask("ada", "POST", "repos/bob/newer/transfer", {"new_owner": "acme"}, 202)
        [found] = self.say("ada", "GET", "api/v1/repos/acme/newer/releases")
        self.assertTrue(found["assets"][0]["browser_download_url"].endswith("/acme/newer/releases/download/v1/a.txt"))
        self.assertEqual(self.w.call("GET", "acme/newer/releases/download/v1/a.txt", None, "ada")[1], b"text")
        # The old address leads there.
        status, _, headers = self.w.call("GET", "bob/tool/releases/download/v1/a.txt", None, "ada")
        self.assertIn(status, (301, 302, 307, 308))
        self.assertTrue(headers["Location"].endswith("/acme/newer/releases/download/v1/a.txt"), headers["Location"])

    def test_a_deleted_repository(self):
        r = self.release()
        a = self.send(r)
        self.w.ask("bob", "DELETE", ONE, None, 204)
        for path in self.addresses(r, a):
            self.assertEqual(self.w.call("GET", path, None, "bob")[0], 404, path)
        self.stopped(("UPDATE repositories SET purge_after = 1 WHERE deleted_at IS NOT NULL",))
        self.w.run_task("cleanup")
        self.assertEqual(self.w.query("SELECT (SELECT count(*) FROM releases) + (SELECT count(*) FROM attachments)"), [(0,)])


class Together(Case):
    def test_two_publish_the_same_tag(self):
        for n in range(12):
            said = at_once(*[lambda who=who, at=at: self.w.call("POST", f"{API}/releases", json.dumps({"tag_name": f"r{n}", "name": who, "target_commitish": at}), who, headers={"Content-Type": "application/json"})
                             for who, at in (("bob", "main"), ("erin", self.first), ("ada", "main"))])
            good = [json.loads(text) for status, text, _ in said if status == 201]
            self.assertEqual(sorted(status for status, *_ in said), [201, 409, 409], [text for _, text, _ in said])
            self.assertEqual(self.api(None, "GET", f"/tags/r{n}"), good[0])
            self.assertEqual(self.tags()[f"r{n}"], self.first if good[0]["name"] == "erin" else self.last)
        self.assertEqual(len(self.api("bob", "GET")), 12)
        self.left()

    def test_a_push_of_the_tag_at_the_same_moment(self):
        for n in range(12):
            draft = self.release(f"r{n}", draft=True)
            pushed, said = at_once(lambda: self.push(f"main~1:refs/tags/r{n}", ok=None).returncode,
                                   lambda: self.w.call("PATCH", f"{API}/releases/{draft['id']}", json.dumps({"draft": False}), "bob", headers={"Content-Type": "application/json"}))
            self.assertEqual(said[0], 200, said[1])
            # Whoever was first made the tag, and the other one learned of it.
            self.assertEqual(self.tags()[f"r{n}"], self.first if pushed == 0 else self.last)
            self.assertEqual(self.say(None, "GET", f"api/blood-source/v1/page/bob/tool/releases/tag/r{n}")["release"]["tag_state"], "there")
        self.left()

    def test_a_change_of_the_draft_at_the_same_moment(self):
        """The tag is the one that the release has in the end, at the place that it says."""
        for n in range(12):
            draft = self.release(f"r{n}", draft=True, target_commitish="main")
            place = f"{API}/releases/{draft['id']}"
            patch = lambda who, body: self.w.call("PATCH", place, json.dumps(body), who, headers={"Content-Type": "application/json"})[0]  # noqa: E731
            changed, said = at_once(lambda: patch("erin", {"tag_name": f"s{n}", "target_commitish": self.first}), lambda: patch("bob", {"draft": False}))
            self.assertIn(changed, (200, 409))
            self.assertEqual(said, 200)
            now, tags = self.api("bob", "GET", f"/{draft['id']}"), self.tags()
            self.assertFalse(now["draft"])
            self.assertEqual(tags[now["tag_name"]], self.first if now["target_commitish"] == self.first else self.last)
            # Published first and changed then, it has two tags. Changed first, nobody ever asked for the old one.
            self.assertIn({t for t in tags if t[1:] == str(n)}, ({f"r{n}"}, {f"s{n}"}, {f"r{n}", f"s{n}"}))
            if f"r{n}" in tags:
                self.assertEqual(tags[f"r{n}"], self.last)
        self.left()

    def test_two_files_of_one_name(self):
        r = self.release()
        for n in range(6):
            body, headers = form(os.urandom(50_000), f"f{n}")
            said = at_once(*[lambda who=who: self.w.call("POST", f"{API}/releases/{r['id']}/assets", body, who, headers=headers)[0] for who in WRITERS])
            self.assertEqual(sorted(said), [201, 409, 409])
        self.assertEqual(len(self.api(None, "GET", f"/{r['id']}/assets")), 6)

    def test_deleting_while_it_is_published(self):
        for n in range(8):
            draft = self.release(f"r{n}", draft=True)
            place = f"{API}/releases/{draft['id']}"
            gone, said = at_once(lambda: self.w.call("DELETE", place, None, "erin")[0],
                                 lambda: self.w.call("PATCH", place, json.dumps({"draft": False}), "bob", headers={"Content-Type": "application/json"})[0])
            self.assertIn((gone, said), {(204, 200), (204, 404), (409, 200), (204, 409)})
            self.tags()
        self.left()


class Early(Case):
    config = "[releases]\nfile_mb = 2\nowner_mb = 5\n"

    def test_who_may_not_hears_it_before_they_send(self):
        """Everything that is known is decided before the first byte. Here only the head of a request is ever sent. What is shorter than a MiB is read first."""
        r, draft = self.release(), self.release("v2", draft=True)
        self.send(r, b"x", "taken")
        self.w.ask("bob", "PUT", f"{ONE}/collaborators/carol", {"permission": "write"}, 204)

        def said(who, length, name="a", release=r):
            link = http.client.HTTPConnection(self.w.server.address, timeout=30)
            self.addCleanup(link.close)
            link.putrequest("POST", f"/{API}/releases/{release['id']}/assets?name={name}")
            for key, value in {**RAW, **({"Authorization": "Bearer " + self.w.tokens[who]} if who else {}), "Content-Length": str(length)}.items():
                link.putheader(key, value)
            link.endheaders()
            answer = link.getresponse()
            return answer.status, json.loads(answer.read())["code"]
        self.assertEqual(said(None, 1_900_000)[0], 401)
        self.assertEqual(said("dave", 1_900_000)[0], 403)
        self.assertEqual(said("bob", 1_900_000, release={"id": draft["id"] + 1})[0], 404)
        self.assertEqual(said("bob", 1_900_000, "taken"), (409, "asset-exists"))
        self.assertEqual(said("bob", 2_100_000), (413, "attachment-too-large"))
        for name in ("1", "2"):
            self.send(r, os.urandom(1_900_000), name)
        self.assertEqual(said("carol", 1_900_000), (507, "assets-full"))


class Limits(Case):
    config = "[releases]\nfile_mb = 1\nowner_mb = 3\n"

    def test_sizes(self):
        r = self.release()
        big = os.urandom(1_000_000)
        self.send(r, big, "0")
        # One byte more is too much and gets one answer, as a form or not, with a length or in pieces.
        self.assertEqual(self.send(r, big + b"1", "1", want=413), "attachment-too-large")
        place = f"{API}/releases/{r['id']}/assets"
        self.assertEqual(self.say("bob", "POST", f"{place}?name=1", big + b"1", 413, RAW), "attachment-too-large")
        for query, (body, headers) in (("", form(big + b"1", "1")), ("?name=1", (big + b"1", RAW))):
            link = http.client.HTTPConnection(self.w.server.address, timeout=30)
            self.addCleanup(link.close)
            link.request("POST", f"/{place}{query}", iter([body[:500_000], body[500_000:]]), {**headers, "Authorization": "Bearer " + self.w.tokens["bob"]}, encode_chunked=True)
            answer = link.getresponse()
            self.assertEqual((answer.status, json.loads(answer.read())["code"]), (413, "attachment-too-large"))
        # The owner of the repository pays, whoever uploads it, and a deleted one counts until it is gone.
        a = self.send(r, big, "2", who="erin")
        self.send(r, os.urandom(900_000), "3")
        self.assertEqual(self.send(r, big, "4", who="erin", want=507), "assets-full")
        self.api("bob", "DELETE", f"/{r['id']}/assets/{a['id']}", want=204)
        self.assertEqual(self.send(r, big, "4", want=507), "assets-full")
        self.assertEqual(list((self.w.data / "large-files" / "tmp").iterdir()), [])
        # Files at issues have a limit of their own.
        self.say("bob", "POST", f"{OWN}/attachments?name=a", big, 201, RAW)
        self.stopped(("UPDATE attachments SET purge_after = 1 WHERE deleted_at IS NOT NULL",))
        self.w.run_task("attachments")
        self.send(r, big, "4")

    def test_the_form_around_a_file_is_free(self):
        r = self.release()
        for n in range(2):
            self.send(r, os.urandom(1_000_000), str(n))
        self.send(r, os.urandom(1_000_000), "just")
        self.assertEqual(self.send(r, b"1", "more", want=507), "assets-full")

    def test_a_transfer_brings_more_than_fits(self):
        """Nothing is refused or lost, and nothing new fits until there is room."""
        acme = self.w.ask("ada", "POST", "orgs", {"username": "acme"}, 201)
        self.assertEqual(acme["username"], "acme")
        self.w.ask("ada", "POST", "orgs/acme/repos", {"name": "own"}, 201)
        r = self.release()
        for n in range(2):
            self.send(r, os.urandom(1_000_000), str(n))
        own = self.say("ada", "POST", "api/v1/repos/acme/own/releases", {"tag_name": "v1", "draft": True}, 201)
        place = f"api/v1/repos/acme/own/releases/{own['id']}/assets"
        old = self.say("ada", "POST", f"{place}?name=0", os.urandom(1_000_000), 201, RAW)
        self.say("ada", "POST", f"{place}?name=1", os.urandom(1_000_000), 201, RAW)
        self.w.ask("ada", "POST", f"{ONE}/transfer", {"new_owner": "acme"}, 202)
        self.assertEqual(len(self.say("ada", "GET", "api/v1/repos/acme/tool/releases/latest")["assets"]), 2)
        self.assertEqual(self.say("ada", "POST", f"{place}?name=2", b"x", 507, RAW), "assets-full")
        self.say("ada", "DELETE", f"{place}/{old['id']}", want=204)
        self.say("ada", "POST", f"api/blood-source/v1/repos/acme/own/releases/{own['id']}/assets/{old['id']}/undelete")
        for id in (old["id"], old["id"] + 1):
            self.say("ada", "DELETE", f"{place}/{id}", want=204)
        self.stopped(("UPDATE attachments SET purge_after = 1 WHERE deleted_at IS NOT NULL",))
        self.w.run_task("attachments")
        self.say("ada", "POST", f"{place}?name=2", b"x", 201, RAW)

    def test_many_at_once_stay_below_the_limit(self):
        r = self.release()
        said = at_once(*[lambda n=n: self.w.call("POST", f"{API}/releases/{r['id']}/assets?name={n}", os.urandom(900_000), WRITERS[n % 3], headers=RAW)[0] for n in range(12)])
        self.assertLessEqual(said.count(201), 3)
        self.assertTrue(set(said) <= {201, 507, 429, 503}, said)
        [(total,)] = self.w.query("SELECT COALESCE(sum(f.size), 0) FROM attachments a JOIN large_files f USING (sha256)")
        self.assertLessEqual(total, 3_000_000)

    def test_how_many(self):
        r = self.release()
        self.send(r, b"x", "0")
        self.stopped(("WITH RECURSIVE n (i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 199) INSERT INTO attachments (uuid, repository_id, sha256, name, uploader_id, person_id, created_at) "
                      "SELECT printf('00000000-0000-4000-8000-%012x', i), repository_id, sha256, i, uploader_id, person_id, created_at FROM attachments, n WHERE id = 1",),
                     ("INSERT INTO attachment_uses (attachment_id, release_id, place, added_at) SELECT id, ?, 'listed', 1 FROM attachments WHERE id > 1", r["id"]))
        self.assertEqual(len(self.api(None, "GET", f"/{r['id']}")["assets"]), 200)
        self.assertEqual(self.send(r, b"x", "more", want=422), "too-many")

    def test_long_texts(self):
        self.assertEqual(self.release(body="x" * 131_073, want=422), "text-too-long")
        self.release(body="x" * 131_072)
        for text in ("a\0b",):
            self.release("v2", body=text, want=422)
        for name in ("a\nb", "x" * 256):
            self.release("v2", name=name, want=422)


class Keeping(Case):
    def test_clean_up(self):
        """What was deleted goes after 30 days, and nothing else does."""
        kept, gone = self.release("v1"), self.release("v2")
        for r in (kept, gone):
            file = self.send(r, r["tag_name"].encode())
        a = self.send(kept, b"alone", "alone")
        self.api("bob", "DELETE", f"/{gone['id']}", want=204)
        self.api("bob", "DELETE", f"/{kept['id']}/assets/{a['id']}", want=204)
        self.w.run_task("attachments")
        self.w.run_task("cleanup")
        self.assertEqual(self.w.query("SELECT count(*) FROM attachments"), [(3,)])
        [(days,)] = self.w.query("SELECT (purge_after - deleted_at) / ? FROM releases WHERE deleted_at IS NOT NULL", DAY)
        self.assertEqual(days, 30)
        self.stopped(("UPDATE releases SET purge_after = 1 WHERE deleted_at IS NOT NULL",), ("UPDATE attachments SET purge_after = 1 WHERE deleted_at IS NOT NULL",))
        self.own("bob", "POST", f"/{gone['id']}/undelete", want=404)
        self.w.run_task("attachments")
        self.w.run_task("cleanup")
        # The file of the release that is gone goes like every one that nothing uses: marked first, and a week later. Nobody sees it.
        self.assertEqual(self.w.query("SELECT name, (SELECT count(*) FROM attachment_uses u WHERE u.attachment_id = a.id) FROM attachments a ORDER BY a.id"), [("a.txt", 1), ("a.txt", 0)])
        self.assertEqual({self.w.call("GET", f"attachments/{file['uuid']}", None, who)[0] for who in PEOPLE}, {404})
        self.stopped((f"UPDATE attachments SET created_at = created_at - {DAY + 1000}",))
        self.w.run_task("attachments")
        self.stopped(("UPDATE attachments SET unused_since = 1 WHERE unused_since IS NOT NULL",))
        self.w.run_task("attachments")
        self.assertEqual(self.w.query("SELECT name FROM attachments"), [("a.txt",)])
        self.assertEqual([r["tag_name"] for r in self.api("bob", "GET")], ["v1"])
        self.assertEqual(self.file(None, "v1", "a.txt")[1], b"v1")
        self.assertEqual(set(self.tags()), {"v1", "v2"})

    def test_a_file_that_others_use_too(self):
        """A release that goes for good takes nothing from an issue, a comment or another release."""
        put = lambda name: self.say("bob", "POST", f"{OWN}/attachments?name={name}", name.encode(), 201, RAW)["uuid"]  # noqa: E731
        shared, alone, beside = put("shared"), put("alone"), put("beside")
        self.w.ask("bob", "POST", f"{ONE}/issues", {"title": "i", "body": f"/attachments/{shared}"}, 201)
        gone = self.release(body=f"/attachments/{shared} /attachments/{alone} /attachments/{beside}")
        self.release("v2", body=f"/attachments/{beside}")
        self.api("bob", "DELETE", f"/{gone['id']}", want=204)
        self.stopped(("UPDATE releases SET purge_after = 1 WHERE deleted_at IS NOT NULL",), (f"UPDATE attachments SET created_at = created_at - {DAY + 1000}",))
        self.w.run_task("cleanup")
        self.w.run_task("attachments")
        self.assertEqual(self.w.query("SELECT count(*) FROM releases"), [(1,)])
        self.assertEqual(self.w.query("SELECT uuid FROM attachments WHERE unused_since IS NOT NULL"), [(alone,)])
        self.assertEqual(self.w.query("SELECT issue_id IS NOT NULL, release_id IS NOT NULL FROM attachment_uses ORDER BY id"), [(1, 0), (0, 1)])
        self.assertEqual([self.w.call("GET", f"attachments/{one}", None, "carol")[0] for one in (shared, alone, beside)], [200, 404, 200])
        # Used once more, it stays, although it was marked long ago.
        self.w.ask("bob", "POST", f"{ONE}/issues/1/comments", {"body": f"/attachments/{alone}"}, 201)
        self.stopped(("UPDATE attachments SET unused_since = 1",))
        self.w.run_task("attachments")
        self.assertEqual(self.w.query("SELECT count(*) FROM attachments"), [(3,)])

    def test_a_file_that_comes_back_to_full_notes(self):
        """What stands in one release does not count for another: 50 is the most for one text."""
        put = lambda: self.say("bob", "POST", f"{OWN}/attachments?name=a", b"a", 201, RAW)["uuid"]  # noqa: E731
        first, many = put(), [put() for _ in range(49)]
        self.w.ask("bob", "POST", f"{ONE}/issues", {"title": "i", "body": f"/attachments/{first}"}, 201)
        names = " ".join(f"/attachments/{one}" for one in many)
        r = self.release(body=names)
        self.release("v2", body=f"/attachments/{first} {names}")
        self.send(r)
        [a] = self.w.ask("bob", "GET", f"{ONE}/issues/1")["assets"]
        self.say("bob", "DELETE", f"{API}/issues/1/assets/{a['id']}", want=204)
        self.say("bob", "POST", f"{OWN}/attachments/{first}/undelete")
        self.assertEqual(self.w.call("GET", f"attachments/{first}")[0], 200)

    def test_backup_and_doctor(self):
        r = self.release()
        whole = os.urandom(50_000)
        gone = self.release("v0", draft=True)
        self.send(gone, b"kept too", "b.bin")
        self.api("bob", "DELETE", f"/{gone['id']}", want=204)
        self.send(r, whole, "a.bin")
        self.say("bob", "PUT", f"{API}/topics/x", want=204)
        there = self.w.top / "backups"
        there.mkdir()

        def tool(*words, ok=True):
            r = subprocess.run([str(self.w.program()), *map(str, words)], env={}, capture_output=True, encoding="utf-8", timeout=120)
            self.assertTrue(not ok or r.returncode == 0, r.stdout + r.stderr)
            return r.stdout + r.stderr
        tool("doctor", "--data", self.w.data, "--full")
        made = json.loads(tool("backup", there, "--data", self.w.data, "--json"))
        tool("backup", "verify", made["path"])
        before = self.api(None, "GET")
        self.w.server.stop()
        back = self.w.top / "back"
        tool("restore", made["path"], "--data", back)
        self.w.data = back
        self.w.start()
        self.assertEqual(self.api(None, "GET"), before)
        self.assertEqual(self.file(None, "v1", "a.bin")[1], whole)
        self.assertEqual(self.w.ask("bob", "GET", ONE)["topics"], ["x"])
        # What was deleted can come back from a backup too, and what a release lists is still its own.
        self.own("bob", "POST", f"/{gone['id']}/undelete")
        self.assertEqual(self.file("bob", "v0", "b.bin")[1], b"kept too")
        self.assertEqual(self.w.query("SELECT count(*) FROM attachments WHERE is_asset = 1"), [(2,)])
        self.w.large(whole).unlink()
        self.assertIn(sha(whole), tool("doctor", "--data", back, ok=False))


def main():
    if len(sys.argv) > 1 and os.sep in sys.argv[1]:
        accounts.BINARY = Path(sys.argv.pop(1)).resolve()
    if not accounts.BINARY.is_file():
        sys.exit(__doc__)
    others = []
    if not sys.argv[1:]:
        others = [subprocess.Popen([sys.executable, Path(__file__).with_name(name), str(accounts.BINARY)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT) for name in ("kills.py", "full_disk.py")]
    tests = [t for c in (Using, Privacy, Together, Early, Limits, Keeping) for t in accounts.unittest.defaultTestLoader.loadTestsFromTestCase(c)]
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
