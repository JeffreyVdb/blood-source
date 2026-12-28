#!/usr/bin/env python3
"""Files at issues, merge requests, comments and reviews: tests/attachments/run.py [binary] [name...]

docs/ISSUES-AND-MERGE-REQUESTS.md says how it should be. That a kill or a full disk loses nothing is in tests/lfs/kills.py
and tests/lfs/full_disk.py, because the store of files is the same. Python's standard library and git.
"""

import concurrent.futures
import contextlib
import fcntl
import http.client
import json
import os
import re
import socket
import subprocess
import sys
import termios
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from lfs import world as lfs  # noqa: E402
from lfs.pictures import png, size_of  # noqa: E402
from lfs.world import DAY, sha  # noqa: E402
from limits.run import Watch  # noqa: E402
from repos.run import differences  # noqa: E402

PEOPLE = ("ada", "bob", "carol", "dave", "erin")
ONE = "repos/bob/tool"
OWN = f"api/blood-source/v1/{ONE}"
PAGE = b"<!doctype html><script>alert(1)</script>"


def form(data, name="a.png", field="attachment", boundary="b-1-2"):
    """A body as a browser sends it, and its type."""
    name = name.replace('"', "%22")
    head = f'--{boundary}\r\nContent-Disposition: form-data; name="{field}"; filename="{name}"\r\nContent-Type: image/png\r\n\r\n'
    return head.encode() + data + f"\r\n--{boundary}--\r\n".encode(), {"Content-Type": f"multipart/form-data; boundary={boundary}"}


class Case(lfs.Case):
    def setUp(self):
        self.w = self.world(people=PEOPLE, ssh=False, config=self.config)
        self.repository = self.w.create("tool", private=False)["id"]
        self.w.ask("bob", "PUT", f"{ONE}/collaborators/dave", {"permission": "read"}, 204)
        self.w.ask("bob", "PUT", f"{ONE}/collaborators/erin", {"permission": "write"}, 204)

    config = ""

    def send(self, who, data=b"text", name="a.txt", at="issues/1/assets", want=201, api=f"api/v1/{ONE}", query="", **more):
        """Uploads a file as a form does. The attachment, or the code of the refusal."""
        body, headers = form(data, name, **more)
        return self.say(who, "POST", f"{api}/{at}{query}", body, want, headers)

    def loose(self, who, data=b"text", name="a.txt", want=201):
        """Uploads a file that no text has yet, as the pages do."""
        return self.say(who, "POST", f"{OWN}/attachments?name={name}", data, want, {"Content-Type": "application/octet-stream"})

    def say(self, who, method, path, body=None, want=200, headers=None):
        if isinstance(body, dict):
            body, headers = json.dumps(body), {"Content-Type": "application/json"}
        status, text, self.headers = self.w.call(method, path, body, who, headers=headers or {})
        self.assertEqual(status, want, (method, path, text[:300], self.w.server.problems()[-3:]))
        found = json.loads(text) if text else None
        self.said = found["message"] if status >= 400 else ""
        if status == 201 and isinstance(found, dict) and "browser_download_url" in found:
            self.assertEqual(differences(found, "Attachment"), [])
        return found["code"] if status >= 400 else found

    def ask(self, who, method, path, body=None, want=200):
        return self.say(who, method, f"api/v1/{ONE}/{path}", body, want)

    def issue(self, body="", who="bob"):
        return self.ask(who, "POST", "issues", {"title": "One", "body": body}, 201)

    def comment(self, body, who="bob", number=1):
        return self.ask(who, "POST", f"issues/{number}/comments", {"body": body}, 201)

    def get(self, who, a, headers=None, query=""):
        return self.w.call("GET", f"attachments/{a if isinstance(a, str) else a['uuid']}{query}", None, who, headers=headers or {})

    def sees(self, a, *people):
        """Exactly these get the file, and the others hear what they hear about one that does not exist."""
        nothing = "0a1b2c3d-0000-4000-8000-000000000000"
        for who in (*PEOPLE, None):
            for place in ("attachments", "bob/tool/attachments", f"{OWN}/attachments"):
                got = self.w.call("GET", f"{place}/{a['uuid']}", None, who)
                if who in people:
                    self.assertEqual(got[0], 200, (who, place, got[1][:200]))
                else:
                    never = self.w.call("GET", f"{place}/{nothing}", None, who)
                    self.assertEqual((got[0], got[1]), (404, never[1]), (who, place))

    def stopped(self, *changes):
        self.w.server.stop()
        for change in changes:
            self.w.change(*change)
        self.w.start()

    def uses(self, a):
        return self.w.query("SELECT i.number, u.place FROM attachment_uses u JOIN issues i ON i.id = u.issue_id JOIN attachments a ON a.id = u.attachment_id WHERE a.uuid = ? ORDER BY i.number", a["uuid"])

    def tidy(self):
        self.w.run_task("attachments")

    def rows(self):
        return self.w.query("SELECT count(*) FROM attachments")[0][0]


class Using(Case):
    def test_the_addresses_of_the_api(self):
        self.issue()
        whole = png(400, 300)
        a = self.send("bob", whole, "a picture.png")
        self.assertEqual([a[k] for k in ("name", "size", "download_count", "type", "uploader", "format", "width", "height")],
                         ["a picture.png", len(whole), 0, "attachment", "bob", "PNG", 400, 300])
        self.assertRegex(a["uuid"], r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
        self.assertTrue(a["browser_download_url"].endswith(f"/attachments/{a['uuid']}"))
        named = self.send("bob", b"more", "b.txt", query="?name=other.txt")
        self.assertEqual(named["name"], "other.txt")
        found = self.ask("bob", "GET", "issues/1/assets")
        self.assertEqual([x["id"] for x in found], [a["id"], named["id"]])
        for place in ("issues/1", "issues"):
            i = self.ask("bob", "GET", place)
            i = i[0] if isinstance(i, list) else i
            self.assertEqual([x["uuid"] for x in i["assets"]], [a["uuid"], named["uuid"]])
            self.assertEqual(differences(i, "Issue"), [])
        self.assertEqual(self.ask("bob", "GET", f"issues/1/assets/{a['id']}"), a)
        self.assertEqual(self.ask("bob", "PATCH", f"issues/1/assets/{a['id']}", {"name": "new.png"}, 201)["name"], "new.png")
        self.assertEqual(self.ask("bob", "PATCH", f"issues/1/assets/{a['id']}", {"name": "a\nb"}, 422), "bad-file-name")
        self.assertIsNone(self.ask("bob", "DELETE", f"issues/1/assets/{named['id']}", None, 204))
        self.assertEqual(self.ask("bob", "GET", f"issues/1/assets/{named['id']}", None, 404), "not-found")
        self.assertEqual(len(self.ask("bob", "GET", "issues")[0]["assets"]), 1)
        # A comment has the same.
        c = self.comment("text")
        b = self.send("bob", b"%PDF-1.7 x", "c.pdf", f"issues/comments/{c['id']}/assets")
        self.assertEqual([x["uuid"] for x in self.ask("bob", "GET", f"issues/comments/{c['id']}")["assets"]], [b["uuid"]])
        self.assertEqual([x["uuid"] for x in self.ask("bob", "GET", "issues/1/comments")[0]["assets"]], [b["uuid"]])
        self.assertEqual(self.ask("bob", "PATCH", f"issues/comments/{c['id']}/assets/{b['id']}", {"name": "d.pdf"}, 201)["name"], "d.pdf")
        # Neither knows the files of the other.
        self.ask("bob", "GET", f"issues/1/assets/{b['id']}", None, 404)
        self.ask("bob", "DELETE", f"issues/comments/{c['id']}/assets/{a['id']}", None, 404)
        self.ask("bob", "DELETE", f"issues/comments/{c['id']}/assets/{b['id']}", None, 204)
        # A merge request is an issue here too.
        self.w.ask("bob", "POST", f"{ONE}/contents/a", {"content": "", "branch": "main", "message": "a"}, 201)
        self.w.ask("bob", "POST", f"{ONE}/contents/b", {"content": "", "branch": "main", "new_branch": "more", "message": "b"}, 201)
        m = self.ask("bob", "POST", "pulls", {"title": "Two", "head": "more", "base": "main"}, 201)["number"]
        self.send("bob", b"x", "x", f"issues/{m}/assets")
        self.assertEqual(len(self.ask("bob", "GET", f"issues/{m}/assets")), 1)

    def test_an_address_in_a_text(self):
        self.issue()
        a = self.loose("bob", png(30, 20), "shot.png")
        self.sees(a, "bob")
        c = self.comment(f"Look: ![shot](/attachments/{a['uuid']})")
        self.assertEqual([x["uuid"] for x in c["assets"]], [a["uuid"]])
        self.sees(a, *PEOPLE, None)
        page = self.say("bob", "GET", "api/blood-source/v1/page/bob/tool/issues/1")
        text = json.dumps(page)
        self.assertIn(f"/attachments/{a['uuid']}", text)
        self.assertIn("<img", text)
        [entry] = [e for part in page["timeline"]["parts"] for e in part["items"] if e["kind"] == "comment"]
        [shown] = entry["text"]["files"]
        self.assertEqual((shown["uuid"], shown["listed"], shown["width"], shown["height"], shown["uploader"]), (a["uuid"], False, 30, 20, "bob"))
        # An earlier version of the text still has it, and so does the comment.
        self.ask("bob", "PATCH", f"issues/comments/{c['id']}", {"body": "Nothing"})
        self.assertEqual(self.ask("bob", "GET", f"issues/comments/{c['id']}")["assets"], [])
        self.sees(a, *PEOPLE, None)
        self.stopped(("UPDATE attachments SET created_at = 1",))
        self.tidy()
        self.tidy()
        self.sees(a, *PEOPLE, None)
        self.assertEqual(self.w.query("SELECT unused_since FROM attachments"), [(None,)])

    def test_reviews(self):
        self.w.ask("bob", "POST", f"{ONE}/contents/a", {"content": "", "branch": "main", "message": "a"}, 201)
        self.w.ask("bob", "POST", f"{ONE}/contents/b", {"content": "YQo=", "branch": "main", "new_branch": "more", "message": "b"}, 201)
        self.ask("bob", "POST", "pulls", {"title": "Two", "head": "more", "base": "main"}, 201)
        one, two = self.loose("erin", b"1"), self.loose("erin", b"2")
        r = self.ask("erin", "POST", "pulls/1/reviews", {"body": f"/attachments/{one['uuid']}", "comments": [{"path": "b", "new_position": 1, "body": f"/attachments/{two['uuid']}"}]}, 200)
        # A review that is not sent yet is seen by its author only, and so is the file.
        self.sees(two, "erin")
        self.ask("erin", "POST", f"pulls/1/reviews/{r['id']}", {"event": "COMMENT", "body": f"/attachments/{one['uuid']}"})
        self.sees(one, *PEOPLE, None)
        self.sees(two, *PEOPLE, None)

    def test_what_was_taken_out_of_a_draft(self):
        """Nobody but its author ever saw it there, and sending the review must not show it."""
        self.w.ask("bob", "POST", f"{ONE}/contents/a", {"content": "", "branch": "main", "message": "a"}, 201)
        self.w.ask("bob", "POST", f"{ONE}/contents/b", {"content": "YQo=", "branch": "main", "new_branch": "more", "message": "b"}, 201)
        self.ask("bob", "POST", "pulls", {"title": "Two", "head": "more", "base": "main"}, 201)
        said, line, kept = (self.loose("erin", data) for data in (b"by mistake", b"at a line", b"meant"))
        text = lambda a: f"/attachments/{a['uuid']}"  # noqa: E731
        r = self.ask("erin", "POST", "pulls/1/reviews", {"body": text(said), "comments": [{"path": "b", "new_position": 1, "body": f"{text(line)} {text(kept)}"}]}, 200)
        self.sees(line, "erin")
        [(at,)] = self.w.query("SELECT id FROM line_comments")
        self.say("erin", "PATCH", f"{OWN}/pulls/1/line-comments/{at}", {"body": f"Only {text(kept)}"})
        self.ask("erin", "POST", f"pulls/1/reviews/{r['id']}", {"event": "COMMENT", "body": "Nothing"})
        self.sees(kept, *PEOPLE, None)
        for a in (said, line):
            self.sees(a, "erin")
            self.assertEqual(self.uses(a), [])

    def test_an_empty_place_stays_empty(self):
        """A comment that was deleted in a draft and has an answer there says where the conversation is, and nothing else."""
        self.ask("bob", "POST", "contents/a", {"content": "", "branch": "main", "message": "a"}, 201)
        self.ask("bob", "POST", "contents/b", {"content": "YQo=", "branch": "main", "new_branch": "more", "message": "b"}, 201)
        self.ask("bob", "POST", "pulls", {"title": "Two", "head": "more", "base": "main"}, 201)
        pull = f"{OWN}/pulls/1"
        a = self.loose("erin", b"by mistake")
        self.say("erin", "POST", f"{pull}/conversations", {"path": "b", "side": "new", "first": 1, "body": f"Taken back /attachments/{a['uuid']}", "pending": True}, 201)
        [(at,)] = self.w.query("SELECT id FROM line_comments")
        self.say("erin", "POST", f"{pull}/conversations/{at}/replies", {"body": "Stays", "pending": True}, 201)
        # Until it is submitted, its author can change their mind.
        for _ in range(2):
            self.say("erin", "DELETE", f"{pull}/line-comments/{at}", None, 204)
            self.say("erin", "POST", f"{pull}/line-comments/{at}/restore")
        self.sees(a, "erin")
        self.say("erin", "DELETE", f"{pull}/line-comments/{at}", None, 204)
        self.say("erin", "POST", f"{pull}/pending-review", {"verdict": "comment"})
        for who in ("bob", "ada", "erin"):
            self.say(who, "POST", f"{pull}/line-comments/{at}/restore", None, 404)
            [talk] = self.say(who, "GET", f"{pull}/conversations")["conversations"]
            self.assertEqual([(c["body"], c["can_restore"]) for c in talk["comments"]], [("", False), ("Stays", False)])
        self.assertEqual(self.w.query("SELECT body FROM line_comments ORDER BY id"), [("",), ("Stays",)])
        self.assertEqual(self.uses(a), [])
        self.sees(a, "erin")

    def test_how_it_is_served(self):
        self.issue()
        for data, kind, shown in ((png(30, 20), "image/png", True), (PAGE, "text/plain; charset=utf-8", True), (b"\0\1\2", "application/octet-stream", False),
                                  (b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>', "image/svg+xml", True)):
            a = self.send("bob", data, 'x";\u00e9' + (".svg" if "svg" in kind else ".html"))
            status, text, headers = self.get("carol", a)
            self.assertEqual((status, text, headers["Content-Type"]), (200, data, kind))
            self.assertIn("sandbox", headers["Content-Security-Policy"])
            self.assertIn("default-src 'none'", headers["Content-Security-Policy"])
            self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
            self.assertTrue((headers["Content-Disposition"] or "inline").startswith("inline" if shown else "attachment"), headers["Content-Disposition"])
        whole = png(1000, 500)
        a = self.send("bob", whole)
        status, part, headers = self.get("bob", a, {"Range": "bytes=10-19"})
        self.assertEqual((status, part), (206, whole[10:20]))
        self.assertEqual(self.get("bob", a, {"If-None-Match": headers["ETag"]})[0], 304)
        self.assertEqual(size_of(self.get("bob", a, query="?preview=320")[1]), ("jpeg", 320, 160))
        # Only whole ones that somebody asked for count, and not a picture in a page.
        self.get("bob", a, {"Sec-Fetch-Dest": "image"})
        self.assertEqual(self.ask("bob", "GET", f"issues/1/assets/{a['id']}")["download_count"], 0)
        self.get("carol", a)
        self.assertEqual(self.ask("bob", "GET", f"issues/1/assets/{a['id']}")["download_count"], 1)


class Privacy(Case):
    def test_who_may_see_it(self):
        self.issue()
        a = self.send("bob", b"secret")
        self.sees(a, *PEOPLE, None)
        self.w.ask("bob", "PATCH", ONE, {"private": True}, 200)
        self.sees(a, "ada", "bob", "dave", "erin")
        # Nor does another repository know it, whoever asks.
        self.w.create("other")
        self.assertEqual(self.w.call("GET", f"bob/other/attachments/{a['uuid']}", None, "bob")[0], 404)
        # A text of somebody who may not see it brings it to nobody.
        self.w.create("mine", who="carol")
        self.w.ask("carol", "POST", "repos/carol/mine/issues", {"title": "x", "body": f"/attachments/{a['uuid']}"}, 201)
        self.sees(a, "ada", "bob", "dave", "erin")
        # Without the issues, their files are not there either.
        self.w.ask("bob", "PATCH", ONE, {"has_issues": False}, 200)
        self.sees(a)

    def test_a_token_with_few_rights(self):
        self.issue()
        self.w.ask("bob", "PATCH", ONE, {"private": True}, 200)
        a = self.send("bob", b"secret")
        for scopes, reads, writes in (("read:user", 404, 403), ("read:repository", 404, 403), ("read:issue", 200, 403), ("write:issue", 200, 201)):
            token = self.w.admin("token", "create", "bob", "--name", scopes, "--scopes", scopes)
            with self.subTest(scopes=scopes):
                self.w.tokens["few"] = token
                self.assertEqual(self.get("few", a)[0], reads)
                body, headers = form(b"x")
                for path in (f"api/v1/{ONE}/issues/1/assets", f"{OWN}/attachments?name=x"):
                    self.assertEqual(self.w.call("POST", path, body, "few", headers=headers)[0], writes, path)

    def test_each_text_needs_its_own_right(self):
        """Reviews belong to the repository, comments to its issues, and both show the text of a merge request."""
        self.issue()
        self.ask("bob", "POST", "contents/a", {"content": "", "branch": "main", "message": "a"}, 201)
        self.ask("bob", "POST", "contents/b", {"content": "YQo=", "branch": "main", "new_branch": "more", "message": "b"}, 201)
        files = {name: self.loose("bob", png(700 + n, 400)) for n, name in enumerate(("merge", "review", "line", "comment", "both", "loose"))}
        text = {name: f"![x](/attachments/{a['uuid']})" for name, a in files.items()}
        self.ask("bob", "POST", "pulls", {"title": "Two", "body": text["merge"], "head": "more", "base": "main"}, 201)
        self.ask("bob", "POST", "pulls/2/reviews", {"event": "COMMENT", "body": text["review"] + text["both"], "comments": [{"path": "b", "new_position": 1, "body": text["line"]}]}, 200)
        self.comment(text["comment"] + text["both"], number=2)
        files["issue"] = self.send("bob", png(800, 400))
        self.w.ask("bob", "PATCH", ONE, {"private": True}, 200)
        for scopes, seen in (("read:repository", {"merge", "review", "line", "both", "loose"}), ("read:issue", {"merge", "comment", "both", "issue", "loose"}),
                             ("read:repository,read:issue", set(files)), ("read:user", set())):
            self.w.tokens["few"] = self.w.admin("token", "create", "bob", "--name", scopes, "--scopes", scopes)
            for name, a in files.items():
                with self.subTest(scopes=scopes, name=name):
                    want = 200 if name in seen else 404
                    for path in (f"attachments/{a['uuid']}", f"attachments/{a['uuid']}?preview=320"):
                        self.assertEqual(self.w.call("GET", path, None, "few")[0], want, path)
                    if seen:
                        for path in (f"bob/tool/attachments/{a['uuid']}", f"bob/tool/attachments/{a['uuid']}?preview=320", f"{OWN}/attachments/{a['uuid']}"):
                            self.assertEqual(self.w.call("GET", path, None, "few")[0], want, path)
        # Lists have the files of texts that belong to issues, for a token that reads those.
        self.w.tokens["few"] = self.w.admin("token", "create", "bob", "--name", "lists", "--scopes", "write:issue")
        self.assertEqual([x["id"] for x in self.ask("few", "GET", "issues/1/assets")], [files["issue"]["id"]])
        # Such a token cannot bring what it does not see to people either.
        self.ask("few", "POST", "issues/1/comments", {"body": text["review"] + text["merge"]}, 201)
        self.assertEqual(self.uses(files["review"]), [(2, "text")])
        self.assertEqual(self.uses(files["merge"]), [(1, "text"), (2, "text")])
        self.w.tokens["few"] = self.w.admin("token", "create", "bob", "--name", "code", "--scopes", "read:repository")
        self.assertNotEqual(self.w.call("GET", f"api/v1/{ONE}/issues/1/assets", None, "few")[0], 200)

    def test_who_may_attach_and_delete(self):
        self.issue(who="dave")
        c = self.comment("mine", "dave")
        self.send(None, want=401)
        self.send("carol", want=403)
        a = self.send("dave", b"by its author")
        self.send("carol", at=f"issues/comments/{c['id']}/assets", want=403)
        self.ask("carol", "DELETE", f"issues/1/assets/{a['id']}", None, 403)
        self.ask("carol", "PATCH", f"issues/1/assets/{a['id']}", {"name": "x"}, 403)
        # Whoever writes the text may take a file of somebody else out of it, but not from other texts.
        self.ask("carol", "POST", "issues", {"title": "x", "body": f"/attachments/{a['uuid']}"}, 201)
        self.ask("carol", "PATCH", f"issues/2/assets/{a['id']}", {"name": "x"}, 403)
        # As long as the text names it, the text has to change, and its earlier version keeps the file.
        self.assertEqual(self.ask("carol", "DELETE", f"issues/2/assets/{a['id']}", None, 422), "attachment-in-text")
        self.assertEqual([x["id"] for x in self.ask("carol", "GET", "issues/2/assets")], [a["id"]])
        self.ask("carol", "PATCH", "issues/2", {"body": "without"}, 201)
        self.ask("carol", "DELETE", f"issues/2/assets/{a['id']}", None, 404)
        self.assertEqual(self.uses(a), [(1, "listed"), (2, "earlier")])
        self.assertEqual(self.ask("dave", "GET", "issues/1/assets")[0]["id"], a["id"])
        self.sees(a, *PEOPLE, None)
        # Who manages the issues may delete everything, and only they bring that back.
        self.ask("erin", "DELETE", f"issues/1/assets/{a['id']}", None, 204)
        self.sees(a)
        for who, want in ((None, 401), ("carol", 404), ("dave", 404), ("erin", 200)):
            self.say(who, "POST", f"{OWN}/attachments/{a['uuid']}/undelete", None, want)
        self.sees(a, *PEOPLE, None)

    def test_a_file_that_somebody_else_listed(self):
        self.issue(who="carol")
        never, named = self.send("erin", b"never in the text"), self.send("erin", b"in it for a while")
        self.ask("erin", "DELETE", f"issues/1/assets/{named['id']}", None, 204)
        self.ask("carol", "PATCH", "issues/1", {"body": f"See /attachments/{named['uuid']}"}, 201)
        self.say("erin", "POST", f"{OWN}/attachments/{named['uuid']}/undelete")
        # The text named it while it was deleted.
        self.assertEqual(self.uses(named), [(1, "text")])
        self.assertEqual(self.ask("carol", "DELETE", f"issues/1/assets/{named['id']}", None, 422), "attachment-in-text")
        # Now only an earlier version has it, and whoever reads that sees it.
        self.stopped(("UPDATE issues SET body = 'without'",), ("INSERT INTO revisions (issue_id, body, edited_at) SELECT id, 'See /attachments/' || ?, 1 FROM issues", named["uuid"]))
        self.ask("carol", "DELETE", f"issues/1/assets/{named['id']}", None, 204)
        self.assertEqual(self.uses(named), [(1, "earlier")])
        self.sees(named, *PEOPLE, None)
        # One that no version has goes from the text, and is its author's alone again.
        self.ask("carol", "DELETE", f"issues/1/assets/{never['id']}", None, 204)
        self.assertEqual(self.uses(never), [])
        self.sees(never, "erin")

    def test_a_text_that_changes_while_its_file_is_deleted(self):
        self.ask("bob", "POST", "contents/a", {"content": "", "branch": "main", "message": "a"}, 201)
        self.ask("bob", "POST", "contents/b", {"content": "YQo=", "branch": "main", "new_branch": "more", "message": "b"}, 201)
        self.ask("bob", "POST", "pulls", {"title": "Two", "head": "more", "base": "main"}, 201)
        stays, leaves, draft = (self.loose("erin", data) for data in (b"stays", b"leaves", b"draft"))
        text = lambda *all: " ".join(f"/attachments/{a['uuid']}" for a in all)  # noqa: E731
        c = self.comment(text(stays, leaves), "erin")
        r = self.ask("erin", "POST", "pulls/1/reviews", {"body": text(draft)}, 200)
        # Only the text of an issue lists files that can be deleted here.
        i = self.issue(text(stays, leaves, draft), "erin")["number"]
        for a in (stays, leaves, draft):
            self.ask("erin", "DELETE", f"issues/{i}/assets/{a['id']}", None, 204)
        self.ask("erin", "PATCH", f"issues/comments/{c['id']}", {"body": "Still " + text(stays)})
        self.say("erin", "PATCH", f"{OWN}/pulls/1/reviews/{r['id']}", {"body": "Still " + text(draft)})
        for a in (stays, leaves, draft):
            self.say("erin", "POST", f"{OWN}/attachments/{a['uuid']}/undelete")
        self.assertEqual(self.uses(stays), [(1, "text"), (i, "text")])
        self.assertEqual(self.uses(leaves), [(1, "earlier"), (i, "text")])
        self.assertEqual(self.uses(draft), [(1, "text"), (i, "text")])

    def test_deleted_and_back(self):
        self.issue()
        self.comment("one")
        c = self.comment("two")
        a, b = self.send("bob", b"issue"), self.send("bob", b"comment", at=f"issues/comments/{c['id']}/assets")
        self.ask("bob", "DELETE", f"issues/comments/{c['id']}", None, 204)
        self.sees(b)
        self.say("bob", "POST", f"{OWN}/issues/comments/{c['id']}/undelete")
        self.sees(b, *PEOPLE, None)
        self.ask("bob", "DELETE", "issues/1", None, 204)
        self.sees(a)
        self.sees(b)
        self.say("bob", "POST", f"{OWN}/issues/1/undelete")
        self.sees(a, *PEOPLE, None)
        self.w.ask("bob", "DELETE", ONE, None, 204)
        self.sees(a)
        self.sees(b)
        self.assertEqual(self.rows(), 2)


class Limits(Case):
    config = "[attachments]\nfile_mb = 1\nperson_mb = 3\n"

    def test_sizes(self):
        self.issue()
        big = os.urandom(1_000_000)
        self.send("bob", big)
        self.assertEqual(self.send("bob", big + b"1", want=413), "attachment-too-large")
        self.assertEqual(self.loose("bob", big + b"1", want=413), "attachment-too-large")
        # The same without saying how much comes.
        link = http.client.HTTPConnection(self.w.server.address, timeout=30)
        self.addCleanup(link.close)
        body, headers = form(big + b"1")
        link.request("POST", f"/api/v1/{ONE}/issues/1/assets", iter([body[:500_000], body[500_000:]]), {**headers, "Authorization": "Bearer " + self.w.tokens["bob"]}, encode_chunked=True)
        self.assertEqual(link.getresponse().status, 413)
        self.assertEqual(self.w.query("SELECT count(*) FROM large_files"), [(1,)])
        self.assertEqual(list((self.w.data / "large-files" / "tmp").iterdir()), [])
        # Each file counts for the person, also if it is the same one again.
        self.send("bob", big, "again")
        self.send("bob", b"small")
        self.assertEqual(self.send("bob", big, want=507), "attachments-full")
        self.send("erin", b"others can", at="issues/1/assets")

    def test_too_large_is_one_answer(self):
        """However the bytes come: in pieces of any size, as a form or not, with a length or without. For Git LFS too."""
        self.issue()

        def one(given):
            path, method, data, kind, piece, counted = given
            link = socket.create_connection(self.w.server.address.split(":"), timeout=30)
            with contextlib.closing(link):
                how = f"Content-Length: {len(data)}" if counted else "Transfer-Encoding: chunked"
                link.sendall(f"{method} /{path} HTTP/1.1\r\nHost: a\r\nAuthorization: Bearer {self.w.tokens['bob']}\r\nContent-Type: {kind}\r\n{how}\r\n\r\n".encode())
                # A server that has refused need not take the rest.
                with contextlib.suppress(OSError):
                    for at in range(0, len(data), piece):
                        part = data[at:at + piece]
                        link.sendall(part if counted else b"%x\r\n" % len(part) + part + b"\r\n")
                    if not counted:
                        link.sendall(b"0\r\n\r\n")
                answer = http.client.HTTPResponse(link)
                answer.begin()
                text = json.loads(answer.read())
                return answer.status, text.get("code", text["message"])
        asked = []
        for more in (1, 1000, 80_000, 400_000):
            data = bytes(1_000_000 + more)
            body, headers = form(data)
            for piece in (997, 8191, 65_535, 65_536, 65_537, 100_000, 262_144, 262_145, 1_000_000, 1_000_001, 2_000_000):
                for counted in (True, False):
                    asked.append((f"{OWN}/attachments?name=a", "POST", data, "application/octet-stream", piece, counted))
                    asked.append((f"{OWN}/attachments", "POST", body, headers["Content-Type"], piece, counted))
                    asked.append((f"bob/tool.git/info/lfs/objects/{sha(data[:1_000_000])}/1000000", "PUT", data, "application/octet-stream", piece, counted))
        # Two at once, as many as one person may have.
        with concurrent.futures.ThreadPoolExecutor(2) as two:
            said = list(two.map(one, asked))
        for given, got in zip(asked, said, strict=True):
            want = (422, "The file does not have the size that was announced. Nothing was stored.") if "/lfs/" in given[0] else (413, "attachment-too-large")
            self.assertEqual(got, want, (given[0], len(given[2]), *given[3:]))
        self.assertEqual(self.w.query("SELECT count(*) FROM large_files"), [(0,)])

    def test_an_agent_counts_as_its_person(self):
        self.issue()
        # Erin, who may write here, becomes an agent of Bob.
        self.stopped(("UPDATE accounts SET kind = 'agent', owner_id = (SELECT id FROM accounts WHERE name = 'bob') WHERE name = 'erin'",))
        for n in range(3):
            self.send("erin", os.urandom(1_000_000))
        self.assertEqual(self.send("bob", b"x" * 1000, want=507), "attachments-full")

    def test_many_at_once_stay_below_the_limit(self):
        self.issue()
        answers = []

        def one():
            body, headers = form(os.urandom(900_000))
            answers.append(self.w.call("POST", f"api/v1/{ONE}/issues/1/assets", body, "bob", headers=headers)[0])
        people = [threading.Thread(target=one) for _ in range(12)]
        for p in people:
            p.start()
        for p in people:
            p.join()
        self.assertLessEqual(answers.count(201), 3)
        self.assertTrue(set(answers) <= {201, 507, 429, 503}, answers)
        [(total,)] = self.w.query("SELECT COALESCE(sum(f.size), 0) FROM attachments a JOIN large_files f USING (sha256)")
        self.assertLessEqual(total, 3_000_000)

    def test_how_many(self):
        self.issue()
        one = self.loose("bob", b"x")
        copy = "INSERT INTO attachments (uuid, repository_id, sha256, name, uploader_id, person_id, created_at) SELECT printf('00000000-0000-4000-8000-%012x', i), repository_id, sha256, name, uploader_id, person_id, created_at FROM attachments, n WHERE id = 1"
        count = "WITH RECURSIVE n (i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 199) "
        self.stopped((count + copy,))
        self.assertEqual(self.loose("bob", b"x", want=422), "too-many")
        self.assertIn("200", self.said)
        names = [u for (u,) in self.w.query("SELECT uuid FROM attachments")]
        text = " ".join(f"/attachments/{u}" for u in names[:51])
        self.assertEqual(self.ask("bob", "POST", "issues/1/comments", {"body": text}, 422), "too-many")
        self.ask("bob", "PATCH", "issues/1", {"body": " ".join(f"/attachments/{u}" for u in names[:50])}, 201)
        self.assertEqual(self.send("bob", want=422), "too-many")
        self.assertIn(one["uuid"], names)
        # Those that stand beside the text count too, whichever way they come.
        c = self.comment("text")["id"]
        ids = [self.send("bob", b"x", at=f"issues/comments/{c}/assets")["id"] for _ in range(3)]
        change = lambda n, want: self.ask("bob", "PATCH", f"issues/comments/{c}", {"body": " ".join(f"/attachments/{u}" for u in names[50:50 + n])}, want)  # noqa: E731
        self.assertEqual(change(48, 422), "too-many")
        change(47, 200)
        gone = self.w.query("SELECT uuid FROM attachments WHERE id = ?", ids[0])[0][0]
        self.ask("bob", "DELETE", f"issues/comments/{c}/assets/{ids[0]}", None, 204)
        change(48, 200)
        self.assertEqual(self.say("bob", "POST", f"{OWN}/attachments/{gone}/undelete", None, 422), "too-many")
        change(47, 200)
        self.say("bob", "POST", f"{OWN}/attachments/{gone}/undelete")


class ClockGoesBack(lfs.Clocked):
    """What is deleted while the clock is back waits as long as everything else. The server remembers when waits can begin."""

    def test_by_weeks_and_a_restart(self):
        self.delete_while_it_is_back(40 * DAY, restarts=True)

    def test_by_hours_and_a_restart(self):
        self.delete_while_it_is_back(DAY // 2, restarts=True)

    def test_by_hours_while_the_server_runs(self):
        self.delete_while_it_is_back(DAY // 2, restarts=False)

    def delete_while_it_is_back(self, by, restarts):
        w = self.world(config="")
        for name in ("tool", "gone"):
            w.create(name, private=False)
        w.ask("bob", "POST", f"{ONE}/contents/a", {"content": "", "branch": "main", "message": "a"}, 201)
        w.ask("bob", "POST", f"{ONE}/contents/b", {"content": "YQo=", "branch": "main", "new_branch": "more", "message": "b"}, 201)
        w.ask("bob", "POST", f"{ONE}/contents/c", {"content": "YQo=", "branch": "main", "new_branch": "lost", "message": "c"}, 201)
        w.ask("bob", "POST", f"{ONE}/pulls", {"title": "Two", "head": "more", "base": "main"}, 201)
        for _ in range(2):
            w.ask("bob", "POST", f"{ONE}/issues", {"title": "One"}, 201)
        comment = w.ask("bob", "POST", f"{ONE}/issues/1/comments", {"body": "Two"}, 201)["id"]
        body, kind = form(b"text")
        files = [json.loads(w.call("POST", f"api/v1/{ONE}/issues/2/assets", body, "bob", headers=kind)[1])["id"] for _ in range(2)]
        text = json.dumps({"path": "b", "side": "new", "first": 1, "body": "Three"})
        self.assertEqual(w.call("POST", f"{OWN}/pulls/1/conversations", text, "bob", headers={"Content-Type": "application/json"})[0], 201)
        [(line,)] = w.query("SELECT id FROM line_comments")

        def kept():
            repo = w.readable(w.ask("bob", "GET", ONE)["id"])
            return set(w.git(None, f"--git-dir={repo}", "for-each-ref", "--format=%(refname)", "refs/blood-source/kept/").stdout.split())

        before = kept()
        w.server.stop()
        w.change("DELETE FROM attachment_uses WHERE attachment_id = ?", files[1])
        w.change("UPDATE attachments SET created_at = 1 WHERE id = ?", files[1])
        [(seen,)] = w.query("SELECT seen_at FROM clock")
        if not restarts:
            self.clock.write_text(f"={seen}")
            w.start(BS_TEST_CLOCK=str(self.clock))
        self.clock.write_text(f"={seen - by}")
        if restarts:
            w.start(BS_TEST_CLOCK=str(self.clock))
        # The server looks at the wrong time before the first deletion.
        w.run_task("cleanup")
        lfs.until(lambda: w.query("SELECT seen_at, wait_from FROM clock") == [(seen - by, seen)], 90, lambda: w.query("SELECT * FROM clock"))
        for path in (f"{ONE}/issues/comments/{comment}", f"{ONE}/issues/2/assets/{files[0]}", f"{ONE}/issues/3", f"{ONE}/branches/lost", "repos/bob/gone"):
            w.ask("bob", "DELETE", path, None, 204)
        self.assertEqual(w.call("DELETE", f"{OWN}/pulls/1/line-comments/{line}", None, "bob")[0], 204)
        w.ask("ada", "DELETE", "admin/users/carol", None, 204)
        w.run_task("attachments")
        if restarts:
            w.server.kill()
        self.clock.write_text(f"={seen}")
        if restarts:
            w.start(BS_TEST_CLOCK=str(self.clock))
        w.run_task("cleanup")
        w.run_task("attachments")
        for table in ("repositories", "issues", "timeline", "line_comments", "attachments", "deleted_accounts"):
            [(count, first)] = w.query(f"SELECT count(*), min(purge_after) FROM {table} WHERE purge_after IS NOT NULL")
            self.assertTrue(count == 1 and first == seen + 30 * DAY, (table, count, first))
        [(count, first)] = w.query("SELECT count(*), min(unused_since) FROM attachments WHERE unused_since IS NOT NULL")
        self.assertTrue(count == 1 and first == seen, (count, first))
        added = kept() - before
        self.assertTrue(added and all(int(name.split("/")[-1].split("-")[0]) == seen for name in added), added)


class Bodies(Case):
    """What happens while a body arrives. Nobody but the disk ever has more than a piece of it."""
    config = "[attachments]\nfile_mb = 60\n[large_files]\nuploads = 4\nuploads_per_person = 2\n"
    # The parts of a repository that take a file: without a text, at an issue, and at a comment.
    PLACES = ("{own}/attachments", "{api}/issues/1/assets", "{api}/issues/comments/1/assets")

    def begin(self, path, who=None, length=None, kind="application/octet-stream", method="POST", source="127.0.0.1", expect=False, seconds=15):
        """A request whose head is sent and whose body is not. Without a length it comes in chunks. An answer has to come long before the
        server gives up on a client that is silent, which is after half a minute."""
        link = socket.create_connection(self.w.server.address.split(":"), timeout=seconds, source_address=(source, 0))
        self.addCleanup(link.close)
        how = "Transfer-Encoding: chunked" if length is None else f"Content-Length: {length}"
        proof = f"Authorization: Bearer {self.w.tokens[who]}\r\n" if who else ""
        if expect:
            how += "\r\nExpect: 100-continue"
        link.sendall(f"{method} /{path} HTTP/1.1\r\nHost: a\r\nContent-Type: {kind}\r\n{proof}{how}\r\n\r\n".encode())
        return link

    def answer(self, link):
        """The status and the JSON of an answer. A server that refuses need not read the rest."""
        got = http.client.HTTPResponse(link)
        got.begin()
        text = got.read()
        return got.status, json.loads(text) if text else None

    def chunks(self, link, data, end=True):
        """Sends `data`, or as much as the server takes before it answers."""
        try:
            for at in range(0, len(data), 1 << 16):
                piece = data[at:at + (1 << 16)]
                link.sendall(b"%x\r\n" % len(piece) + piece + b"\r\n")
            if end:
                link.sendall(b"0\r\n\r\n")
        except OSError:
            pass

    def places(self, repo="tool"):
        return [p.format(own=f"api/blood-source/v1/repos/bob/{repo}", api=f"api/v1/repos/bob/{repo}") for p in self.PLACES]

    def test_a_file_is_never_in_memory(self):
        self.issue()
        data = os.urandom(50_000_000)
        with Watch(self.w) as watch:
            before = watch.now()
            self.loose("bob", data)
            self.send("bob", data)
            link = self.begin(self.places()[0] + "?name=a", "bob")
            self.chunks(link, data)
            status, made = self.answer(link)
        self.assertEqual((status, made["size"]), (201, len(data)))
        self.assertEqual(self.get("bob", made["uuid"])[1], data)
        self.assertLess(watch.server - before, 25_000_000)

    def strangers(self):
        """The addresses that take more than a page of text, each with its method and what a stranger hears there. A repository that is
        private is as missing as one that is not there."""
        out = []
        for repo, here in (("tool", 401), ("hidden", 404), ("nothing", 404)):
            out += [("POST", path, here) for path in self.places(repo)]
            out += [(method, f"api/v1/repos/bob/{repo}/contents{file}", here) for method, file in (("POST", "/a"), ("PUT", "/a"), ("DELETE", "/a"), ("POST", ""))]
            out.append(("PUT", f"bob/{repo}.git/info/lfs/objects/{'1' * 64}/5000000", 401))
            out.append(("POST", f"api/v1/repos/bob/{repo}/releases/1/assets", here))
        return out + [("POST", f"api/blood-source/v1/runner/jobs/1/{step}", 401) for step in ("steps", "finish", "lines")]

    def test_many_strangers_take_no_memory(self):
        """Also at addresses that take whole bodies: whoever may not send one hears it early, and need not come to an end."""
        self.issue()
        self.comment("one")
        self.w.create("hidden")
        data = bytes(30_000_000)

        def one(given):
            method, path, _ = given
            link = self.begin(path, kind="application/json", method=method, seconds=25)
            self.chunks(link, data, end=False)
            return self.answer(link)[0]
        asked = self.strangers() * 2
        with Watch(self.w) as watch:
            before = watch.now()
            with concurrent.futures.ThreadPoolExecutor(len(asked)) as crowd:
                said = list(crowd.map(one, asked))
        for given, status in zip(asked, said, strict=True):
            self.assertEqual(status, given[2], given)
        # At most the first MiB of each, and what the server has in its hands beside that.
        self.assertLess(watch.server - before, 100_000_000)

    def test_strangers_hear_it_before_they_send(self):
        self.issue()
        self.comment("one")
        self.w.create("hidden")
        for method, path, want in self.strangers():
            is_stream = "contents" not in path and "runner" not in path
            whole = self.w.call(method, path, b"{}", None, headers={"Content-Type": "application/json", **({"Content-Length": "2"} if method == "DELETE" else {})}) if not is_stream else None
            for expect in (False, True):
                for length in (5_000_000, None):
                    for kind in ("application/json", "multipart/form-data; boundary=x"):
                        with self.subTest(method=method, path=path, length=length, kind=kind, expect=expect):
                            link = self.begin(path, length=length, kind=kind, method=method, expect=expect)
                            # Not a byte of the body is sent. Only where nobody said that it is long, a route that collects it has to see that.
                            if length is None and not is_stream and not expect:
                                self.chunks(link, bytes(1_200_000), end=False)
                            status, text = self.answer(link)
                            self.assertEqual(status, want)
                            if whole:
                                self.assertEqual((status, text["message"]), (whole[0], json.loads(whole[1])["message"]))
        self.assertEqual(self.w.server.problems(), [])

    def test_who_has_no_place_hears_it_before_they_send(self):
        self.issue()
        path = self.places()[0] + "?name=a"
        size = 2_000_000
        held = [self.begin(path, "bob", size) for _ in range(2)]
        for link in held:
            link.sendall(b"x" * 500_000)
        temporary = self.w.data / "large-files" / "tmp"
        lfs.until(lambda: len(list(temporary.iterdir())) == 2)
        for who, want in (("bob", 429), ("erin", 201)):
            link = self.begin(path, who, size)
            if want == 201:
                link.sendall(b"x" * size)
            self.assertEqual(self.answer(link)[0], want, who)
        lfs_path = f"bob/tool.git/info/lfs/objects/{'1' * 64}/{size}"
        self.assertEqual(self.answer(self.begin(lfs_path, "bob", size, method="PUT"))[0], 429)
        for link in held:
            link.sendall(b"x" * (size - 500_000))
            self.assertEqual(self.answer(link)[0], 201)

    def test_one_that_does_not_move_gives_way(self):
        """All places are taken, and still the next one gets through."""
        self.issue()
        path = self.places()[0] + "?name=a"
        temporary = self.w.data / "large-files" / "tmp"
        for n, who in enumerate(["bob", "bob", "erin", "erin"]):
            self.begin(path, who, 2_000_000, source=f"127.0.0.{n // 2 + 2}").sendall(b"x" * 500_000)
            lfs.until(lambda n=n: len(list(temporary.iterdir())) == n + 1)
        # A place is free once somebody was silent for long enough.
        link = self.begin(path, "carol", 100_000, seconds=90)
        link.sendall(b"x" * 100_000)
        self.assertEqual(self.answer(link)[0], 201)

    def test_the_limit_holds_while_it_arrives(self):
        """Nobody waits for the end of what is too long already."""
        self.issue()
        data = bytes(61_000_000)
        link = self.begin(self.places()[0] + "?name=a", "bob")
        self.chunks(link, data, end=False)
        status, text = self.answer(link)
        self.assertEqual((status, text["code"]), (413, "attachment-too-large"))
        self.assertEqual(self.answer(self.begin(self.places()[0] + "?name=a", "bob", len(data)))[0], 413)
        # A file has no more room than that, to the byte. Only what stands around it in a form does not count.
        most = 60_000_000
        self.assertEqual(self.answer(self.begin(self.places()[0] + "?name=a", "bob", most + 1))[1]["code"], "attachment-too-large")
        link = self.begin(self.places()[0] + "?name=a", "bob")
        self.chunks(link, bytes(most + 1), end=False)
        status, text = self.answer(link)
        self.assertEqual((status, text["code"]), (413, "attachment-too-large"))
        for size, want in ((most, 201), (most + 1, 413)):
            body, head = form(bytes(size))
            link = self.begin(self.places()[0], "bob", len(body), kind=head["Content-Type"])
            with contextlib.suppress(OSError):
                link.sendall(body)
            self.assertEqual(self.answer(link)[0], want)
        # What stands before the file in a form is not the file.
        link = self.begin(self.places()[1], "bob", kind="multipart/form-data; boundary=x")
        self.chunks(link, b'--x\r\nContent-Disposition: form-data; name="other"\r\n\r\n' + bytes(2_000_000), end=False)
        self.assertEqual(self.answer(link)[0], 400)
        lfs.until(lambda: list((self.w.data / "large-files" / "tmp").iterdir()) == [])
        self.assertEqual(self.w.query("SELECT count(*) FROM large_files"), [(1,)])

    def test_what_stands_before_a_file_has_one_limit(self):
        """However it arrives: in one piece, or in two with a wait between them."""
        self.issue()
        head = b'--x\r\nContent-Disposition: form-data; name="other"\r\n\r\n'
        file = b'\r\n--x\r\nContent-Disposition: form-data; name="attachment"; filename="a"\r\n\r\n'
        for before, want in ((65_536, 201), (65_537, 400)):
            body = head + b"o" * (before - len(head) - len(file)) + file + b"x" * 200_000 + b"\r\n--x--\r\n"
            for cut in (0, 65_536, 65_537):
                with self.subTest(before=before, cut=cut):
                    link = self.begin(self.places()[0], "bob", len(body), kind="multipart/form-data; boundary=x")
                    link.sendall(body[:cut])
                    if cut:
                        # Until the server has read it. Then the rest is another piece.
                        lfs.until(lambda link=link: fcntl.ioctl(link, termios.TIOCOUTQ, b"\0" * 4) == b"\0" * 4)
                    with contextlib.suppress(OSError):
                        link.sendall(body[cut:])
                    self.assertEqual(self.answer(link)[0], want)

    def test_rights_that_go_while_it_arrives(self):
        self.issue()
        link = self.begin(self.places()[1], "erin", 1_000_000)
        link.sendall(b"x" * 500_000)
        lfs.until(lambda: list((self.w.data / "large-files" / "tmp").iterdir()))
        self.w.ask("bob", "PATCH", ONE, {"private": True})
        self.w.ask("bob", "DELETE", f"{ONE}/collaborators/erin", None, 204)
        link.sendall(b"x" * 500_000)
        self.assertEqual(self.answer(link)[0], 404)
        self.assertEqual(self.w.query("SELECT count(*) FROM large_files"), [(0,)])


class Cleaning(Case):
    def test_an_upload_that_nobody_uses(self):
        self.issue()
        loose, used = self.loose("bob", b"loose"), self.send("bob", b"used")
        self.tidy()
        self.assertEqual(self.w.query("SELECT count(*) FROM attachments WHERE unused_since IS NOT NULL"), [(0,)])
        # After a day it is marked. A text that uses it saves it.
        self.stopped((f"UPDATE attachments SET created_at = created_at - {DAY + 1000}",))
        self.tidy()
        self.assertEqual(self.w.query("SELECT uuid FROM attachments WHERE unused_since IS NOT NULL"), [(loose["uuid"],)])
        c = self.comment(f"/attachments/{loose['uuid']}")
        self.assertEqual(self.w.query("SELECT count(*) FROM attachments WHERE unused_since IS NOT NULL"), [(0,)])
        # A mark that is old does not count when something uses it after all.
        self.stopped(("UPDATE attachments SET unused_since = 1",))
        self.tidy()
        self.assertEqual(self.rows(), 2)
        # When the comment is gone for good, nothing uses it.
        self.ask("bob", "DELETE", f"issues/comments/{c['id']}", None, 204)
        self.stopped(("UPDATE timeline SET purge_after = 1 WHERE purge_after IS NOT NULL",))
        self.w.run_task("cleanup")
        self.tidy()
        self.assertEqual(self.w.query("SELECT uuid FROM attachments WHERE unused_since IS NOT NULL"), [(loose["uuid"],)])
        self.stopped(("UPDATE attachments SET unused_since = 1 WHERE unused_since IS NOT NULL",))
        self.tidy()
        self.assertEqual(self.w.query("SELECT uuid FROM attachments"), [(used["uuid"],)])
        # The file itself waits in the store, like every other, and then goes.
        self.assertTrue(self.w.large(b"loose").exists())
        self.w.run_task()
        self.stopped(("UPDATE large_files SET unused_since = 1 WHERE unused_since IS NOT NULL",))
        self.w.run_task()
        self.assertFalse(self.w.large(b"loose").exists())
        self.assertEqual(self.get("bob", used)[1], b"used")

    def test_what_was_deleted_goes_after_a_month(self):
        self.issue()
        a = self.send("bob", b"gone")
        self.ask("bob", "DELETE", f"issues/1/assets/{a['id']}", None, 204)
        self.tidy()
        self.assertEqual(self.rows(), 1)
        self.stopped(("UPDATE attachments SET purge_after = 1",))
        self.say("bob", "POST", f"{OWN}/attachments/{a['uuid']}/undelete", None, 404)
        self.tidy()
        self.assertEqual(self.rows(), 0)

    def test_a_repository_that_is_gone_for_good(self):
        self.issue()
        self.send("bob", b"gone")
        self.w.ask("bob", "DELETE", ONE, None, 204)
        self.tidy()
        self.assertEqual(self.rows(), 1)
        self.stopped(("UPDATE repositories SET purge_after = 1 WHERE deleted_at IS NOT NULL",))
        self.w.run_task("cleanup")
        self.assertEqual(self.rows(), 0)
        self.assertTrue(self.w.large(b"gone").exists())

    def test_backup_and_doctor(self):
        self.issue()
        a, there = self.send("bob", os.urandom(50_000), "a.bin"), self.w.top / "backups"
        there.mkdir()
        whole = self.get("bob", a)[1]

        def tool(*words, ok=True):
            r = subprocess.run([str(self.w.program()), *map(str, words)], env={}, capture_output=True, encoding="utf-8", timeout=120)
            self.assertTrue(not ok or r.returncode == 0, r.stdout + r.stderr)
            return r.stdout + r.stderr
        tool("doctor", "--data", self.w.data, "--full")
        made = json.loads(tool("backup", there, "--data", self.w.data, "--json"))
        tool("backup", "verify", made["path"])
        self.w.server.stop()
        back = self.w.top / "back"
        tool("restore", made["path"], "--data", back)
        self.w.data = back
        self.w.start()
        self.assertEqual(self.get("bob", a)[1], whole)
        self.w.large(whole).unlink()
        self.assertIn(sha(whole), tool("doctor", "--data", back, ok=False))
        self.assertEqual(self.get("bob", a)[0], 500)


class Hostile(Case):
    def test_forms(self):
        self.issue()
        body, headers = form(b"x" * 1000)
        path = f"api/v1/{ONE}/issues/1/assets"
        no = lambda b, h: self.w.call("POST", path, b, "bob", headers=h)[0]  # noqa: E731
        for bad in (b"", body[:-10], body[:60], body.replace(b'"attachment"', b'"other"'), b"--b-1-2\r\n" + b"a" * 20_000, os.urandom(5000)):
            self.assertEqual(no(bad, headers), 400, bad[:80])
        for kind in ("multipart/form-data", "multipart/form-data; boundary=", "multipart/form-data; boundary=" + "x" * 100):
            self.assertEqual(no(body, {"Content-Type": kind}), 400, kind)
        self.assertEqual(no(body, {**headers, "Content-Encoding": "gzip"}), 415)
        self.assertEqual(self.w.query("SELECT count(*) FROM large_files"), [(0,)])
        self.assertEqual(list((self.w.data / "large-files" / "tmp").iterdir()), [])

    def test_names(self):
        self.issue()
        for given, kept in (("../../etc/passwd", "passwd"), ("C:\\Users\\a.png", "a.png"), ("..", "attachment"), ("", "attachment"), ("\u00e9\u65e5.png", "\u00e9\u65e5.png"), ("a%22b", 'a"b')):
            self.assertEqual(self.send("bob", b"x", given)["name"], kept)
        for bad in ("a" * 256, "a\tb", "a\x7fb"):
            self.assertEqual(self.send("bob", b"x", bad, want=422), "bad-file-name")

    def test_names_are_read_as_they_are_written(self):
        """Nothing in a name turns the direction of the rest around, or drives a terminal."""
        self.issue()
        for given in ("a\u202egnp.exe", "\u2066a\u2069gnp.exe", "\u200fagnp.\u200eexe", "agnp\u061c.exe", "agnp.\u009bexe\u0085"):
            a = self.send("bob", b"x", given)
            self.assertEqual(a["name"], "agnp.exe")
            self.assertIn('"agnp.exe"', self.get("bob", a)[2]["Content-Disposition"])
            self.assertEqual(self.ask("bob", "PATCH", f"issues/1/assets/{a['id']}", {"name": given}, 201)["name"], "agnp.exe")
        self.assertEqual(self.send("bob", b"x", "\u202e")["name"], "attachment")

    def test_addresses(self):
        for name in ("x", "0", "0A1B2C3D-0000-4000-8000-000000000000", "%00" * 36, "'" * 36, "\u00e9".encode().hex() * 9, "a" * 5000):
            status, text, _ = self.get("bob", name)
            # Control characters lead to the page that says that there is nothing.
            self.assertTrue(status in (400, 404, 414) or text.startswith(b"<!doctype html>"), (name[:50], status, text[:100]))
        self.issue()
        a = self.send("bob", b"x")
        self.assertEqual(self.get("bob", a["uuid"].upper())[0], 200)


def main():
    if len(sys.argv) > 1 and os.sep in sys.argv[1]:
        accounts.BINARY = Path(sys.argv.pop(1)).resolve()
    if not accounts.BINARY.is_file():
        sys.exit(__doc__)
    tests = [t for c in (Using, Privacy, Limits, Bodies, ClockGoesBack, Cleaning, Hostile) for t in accounts.unittest.defaultTestLoader.loadTestsFromTestCase(c)]
    if sys.argv[1:]:
        tests = [t for t in tests if any(re.search(word, t.id()) for word in sys.argv[1:])]
    if not tests:
        sys.exit("No test has such a name.")
    result = accounts.unittest.TextTestRunner(verbosity=2).run(accounts.unittest.TestSuite(tests))
    sys.exit(not result.wasSuccessful())


if __name__ == "__main__":
    main()
