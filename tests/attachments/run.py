#!/usr/bin/env python3
"""Files at issues, merge requests, comments and reviews: tests/attachments/run.py [binary] [name...]

docs/ISSUES-AND-MERGE-REQUESTS.md says how it should be. That a kill or a full disk loses nothing is in tests/lfs/kills.py
and tests/lfs/full_disk.py, because the store of files is the same. Python's standard library and git.
"""

import contextlib
import http.client
import json
import os
import socket
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from lfs import world as lfs  # noqa: E402
from lfs.pictures import png  # noqa: E402
from lfs.world import DAY, sha  # noqa: E402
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


class ClockGoesBack(lfs.Clocked):
    """What is deleted while the clock is back waits as long as everything else. The server remembers when waits can begin."""

    def test_delays_survive_a_backward_jump_and_restart(self):
        by = 40 * DAY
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
        self.clock.write_text(f"={seen - by}")
        w.start(**self.settings)
        # The server looks at the wrong time before the first deletion.
        w.run_task("cleanup")
        lfs.until(lambda: w.query("SELECT seen_at, wait_from FROM clock") == [(seen - by, seen)], 90, lambda: w.query("SELECT * FROM clock"))
        for path in (f"{ONE}/issues/comments/{comment}", f"{ONE}/issues/2/assets/{files[0]}", f"{ONE}/issues/3", f"{ONE}/branches/lost", "repos/bob/gone"):
            w.ask("bob", "DELETE", path, None, 204)
        self.assertEqual(w.call("DELETE", f"{OWN}/pulls/1/line-comments/{line}", None, "bob")[0], 204)
        w.ask("ada", "DELETE", "admin/users/carol", None, 204)
        w.run_task("attachments")
        w.server.kill()
        self.clock.write_text(f"={seen}")
        w.start(**self.settings)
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

    def strangers(self):
        """The addresses that take more than a page of text, each with its method and what a stranger hears there. A repository that is
        private is as missing as one that is not there."""
        out = []
        for repo, here in (("tool", 401), ("hidden", 404), ("nothing", 404)):
            out += [("POST", path, here) for path in self.places(repo)]
            out += [(method, f"api/v1/repos/bob/{repo}/contents{file}", here) for method, file in (("POST", "/a"), ("PUT", "/a"), ("DELETE", "/a"), ("POST", ""))]
            out.append(("PUT", f"bob/{repo}.git/info/lfs/objects/{'1' * 64}/5000000", 401))
        return out + [("POST", f"api/blood-source/v1/runner/jobs/1/{step}", 401) for step in ("steps", "finish", "lines")]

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


if __name__ == "__main__":
    accounts.main(__name__)
