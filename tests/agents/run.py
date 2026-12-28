#!/usr/bin/env python3
"""What agents read in one request, and the commands `issue`, `mr` and `waiting` against a running server.

    tests/agents/run.py [binary] [name...]    the tests whose name contains one of the names

Python's standard library and git only.
"""

import json
import os
import subprocess
import sys
import time
import threading
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from lfs.pictures import png, size_of  # noqa: E402
from repos import run as repos  # noqa: E402

OWN = "/api/blood-source/v1"
TEXT = "".join(f"line {i}\n" for i in range(1, 21))


class Case(repos.Case):
    def own(self, who, path, want=200, method="GET"):
        status, text, _ = self.raw(who, method, f"{OWN}/{path}")
        self.assertEqual(status, want, f"{path}: {text[:500]}")
        return json.loads(text)

    def until(self, what, seconds=20):
        """Waits for what the server does by itself."""
        end = time.monotonic() + seconds
        while not (found := what()):
            self.assertLess(time.monotonic(), end, "it did not happen in time")
            time.sleep(0.05)
        return found

    def fill(self, name="tool", **more):
        """A repository of Bob where Dave reads and Erin writes, with an issue and a merge request by Erin that
        closes it."""
        self.create(name, **more)
        path = f"repos/bob/{name}"
        for who, permission in [("dave", "read"), ("erin", "write")]:
            self.ask("bob", "PUT", f"{path}/collaborators/{who}", {"permission": permission}, 204)
        made = self.write("a.txt", TEXT, repo=f"bob/{name}")
        self.ask("bob", "POST", f"{path}/branches", {"new_branch_name": "topic"}, 201)
        self.head = self.write_on("topic", name, "a.txt", TEXT.replace("line 3\n", "third\n"), made["content"]["sha"])
        self.ask("bob", "POST", f"{path}/issues", {"title": "It breaks", "body": "- [x] seen\n- [ ] mended"}, 201)
        self.ask("erin", "POST", f"{path}/pulls", {"title": "Mend it", "body": "Closes #1", "head": "topic", "base": "main"}, 201)
        return path

    def write_on(self, branch, name, path, text, sha):
        return self.ask("erin", "PUT", f"repos/bob/{name}/contents/{path}", {"content": repos.b64(text), "sha": sha, "branch": branch}, 200)["commit"]["sha"]

    def protect(self, path):
        self.ask("bob", "POST", f"{path}/branch_protections", {"rule_name": "main", "required_approvals": 1, "enable_status_check": True, "status_check_contexts": ["build"]}, 201)

    def report(self, path, state, context="build"):
        self.ask("bob", "POST", f"{path}/statuses/{self.head}", {"state": state, "context": context, "description": "It ran"}, 201)


class Briefs(Case):
    def test_an_issue(self):
        path = self.fill()
        for i in range(25):
            self.ask("dave", "POST", f"{path}/issues/1/comments", {"body": f"Comment {i}"}, 201)
        brief = self.until(lambda: (b := self.own("dave", f"{path}/issues/1/brief"))["references"] and b)
        self.assertEqual((brief["title"], brief["state"], brief["author"]), ("It breaks", "open", "bob"))
        self.assertEqual((brief["open"]["tasks"], brief["open"]["tasks_done"]), (["mended"], 1))
        self.assertEqual([(m["number"], m["title"], m["closes"]) for m in brief["open"]["merge_requests"]], [(2, "Mend it", True)])
        self.assertEqual(brief["open"]["waits_for"], [])
        first = self.ask("bob", "POST", f"{path}/issues", {"title": "Find out why"}, 201)["number"]
        self.ask("bob", "POST", f"{path}/issues/1/dependencies", {"index": first}, 201)
        waits = self.own("dave", f"{path}/issues/1/brief")["open"]["waits_for"]
        self.assertEqual([(w["number"], w["title"], w["merge_request"]) for w in waits], [(first, "Find out why", False)])
        # The last page is the one that is read first, and the answer says that there is more.
        talk = brief["comments"]
        self.assertEqual((talk["total"], talk["pages"]), (25, 2))
        self.assertTrue(any("comments" in c for c in brief["cut"]), brief["cut"])
        pages = [self.own("dave", f"{path}/issues/1/brief?page={n}")["comments"]["items"] for n in (1, 2)]
        self.assertEqual(sorted(c["body"] for p in pages for c in p), sorted(f"Comment {i}" for i in range(25)))
        self.assertEqual(len(self.own("dave", f"{path}/issues/1/brief?limit=3")["comments"]["items"]), 3)
        self.own("dave", f"{path}/issues/2/brief", 404)
        self.own("dave", f"{path}/issues/99/brief", 404)

    def test_what_is_cut_is_said(self):
        path = self.fill()
        long = "ä" * 9000
        number = self.ask("bob", "POST", f"{path}/issues", {"title": "Long", "body": long}, 201)["number"]
        self.ask("bob", "POST", f"{path}/issues/{number}/comments", {"body": long}, 201)
        short, full = (self.own("dave", f"{path}/issues/{number}/brief{q}") for q in ("", "?full=true"))
        self.assertLessEqual(len(short["body"].encode()), 8100)
        self.assertLessEqual(len(short["comments"]["items"][0]["body"].encode()), 2100)
        self.assertEqual(len(short["cut"]), 2, short["cut"])
        self.assertEqual((full["body"], full["comments"]["items"][0]["body"], full["cut"]), (long, long, []))

    def test_a_merge_request(self):
        path = self.fill()
        self.protect(path)
        self.report(path, "failure")
        self.report(path, "success", "lint")
        line = {"path": "a.txt", "body": "Why?", "new_position": 3}
        self.ask("bob", "POST", f"{path}/pulls/2/reviews", {"event": "REQUEST_CHANGES", "body": "Not yet", "comments": [line]})
        # The server looks at it by itself whether it fits.
        brief = self.until(lambda: (b := self.own("erin", f"{path}/pulls/2/brief"))["merge"]["reasons"][0]["code"] != "busy" and b)
        merge = brief["merge"]
        self.assertEqual((merge["ready"], merge["can_override"], merge["conflicts"], merge["checks_missing"]), (False, False, [], ["build"]))
        self.assertEqual([r["code"] for r in merge["reasons"]], ["approvals-missing", "checks-missing"])
        self.assertEqual((brief["checks"]["state"], brief["checks"]["total"]), ("failure", 2))
        self.assertEqual([(r["author"], r["state"], r["body"]) for r in brief["reviews"]], [("bob", "changes", "Not yet")])
        talk = brief["conversations"]
        self.assertEqual((talk["open"], talk["resolved"]), (1, 0))
        one = talk["items"][0]
        self.assertEqual((one["path"], one["first"], one["side"], one["comments"][0]["body"]), ("a.txt", 3, "new", "Why?"))
        self.assertTrue(one["code"].endswith("+third"))
        self.assertEqual((brief["head"]["commit"], brief["changed"]), (self.head, {"files": 1, "additions": 1, "deletions": 1}))
        # Who cannot write learns that they may not merge, and not what the rules are.
        self.assertEqual([r["code"] for r in self.own("dave", f"{path}/pulls/2/brief")["merge"]["reasons"]], ["may-not-merge"])

        # A conflict, by the names of its files.
        there = self.ask("bob", "GET", f"{path}/contents/a.txt")["sha"]
        self.ask("bob", "DELETE", f"{path}/branch_protections/main", want=204)
        self.ask("bob", "PUT", f"{path}/contents/a.txt", {"content": repos.b64(TEXT.replace("line 3\n", "3rd\n")), "sha": there}, 200)
        self.until(lambda: self.own("erin", f"{path}/pulls/2/brief")["merge"]["conflicts"] == ["a.txt"])
        self.own("erin", f"{path}/pulls/1/brief", 404)

    def test_what_waits(self):
        path = self.fill()
        self.ask("bob", "PATCH", f"{path}/issues/1", {"assignees": ["erin"]}, 201)
        self.ask("erin", "POST", f"{path}/pulls/2/requested_reviewers", {"reviewers": ["bob"]}, 201)
        count = lambda who: {k: v["total"] for k, v in self.own(who, "waiting").items() if k != "cut"}
        none = {"assigned": 0, "review_asked": 0, "changes_asked": 0, "checks_failed": 0}
        self.assertEqual(count("bob"), {**none, "review_asked": 1})
        self.assertEqual(count("erin"), {**none, "assigned": 1})
        self.report(path, "failure")
        self.ask("bob", "POST", f"{path}/pulls/2/reviews", {"event": "REQUEST_CHANGES", "body": "No"})
        self.assertEqual(count("erin"), {**none, "assigned": 1, "changes_asked": 1, "checks_failed": 1})
        self.assertEqual((count("bob"), count("dave")), (none, none))
        self.assertEqual(self.own("erin", "waiting")["assigned"]["items"][0]["url"], f"http://{self.server.address}/bob/tool/issues/1")
        self.own(None, "waiting", 401)
        # What was asked for before somebody lost access does not wait for them.
        self.ask("bob", "PATCH", path, {"private": True})
        self.ask("bob", "DELETE", f"{path}/collaborators/erin", want=204)
        self.assertEqual(count("erin"), none)

    def test_a_private_repository_tells_nobody(self):
        """Neither its addresses, nor titles and counts in what others can see."""
        shown = self.fill("open")
        hidden = self.fill("hidden", private=True)
        self.ask("bob", "POST", f"{hidden}/issues", {"title": "A secret plan", "body": "See bob/open#1"}, 201)
        self.until(lambda: any(r["title"] == "A secret plan" for r in self.own("bob", f"{shown}/issues/1/brief")["references"]))
        for who in ("carol", None):
            text = json.dumps(self.own(who, f"{shown}/issues/1/brief"))
            self.assertNotIn("secret", text)
            self.assertNotIn("hidden", text)
            self.assertEqual(len(json.loads(text)["references"]), 1)
            for path in ("issues/1/brief", "pulls/2/brief", "pulls/2/brief?full=true", "issues/99/brief"):
                there, never = (self.raw(who, "GET", f"{OWN}/repos/bob/{name}/{path}") for name in ("hidden", "never"))
                self.assertEqual(there[:2], never[:2], path)
                self.assertEqual(there[0], 404)
        self.assertNotIn("hidden", json.dumps(self.own("carol", "waiting")))


class Between:
    """Passes requests on to the server. `then` gets each one with its answer before the client does, and says whether the client gets it at all."""

    def __init__(self, address, then):
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def pass_on(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                link = HTTPConnection(address, timeout=60)
                try:
                    link.request(self.command, self.path, body, {k: v for k, v in self.headers.items() if k.lower() != "connection"})
                    got = link.getresponse()
                    text = got.read()
                finally:
                    link.close()
                self.close_connection = True
                if then(self.command, self.path, text) is False:
                    return
                self.send_response(got.status)
                for name, value in got.headers.items():
                    if name.lower() not in ("connection", "transfer-encoding", "content-length", "date", "server"):
                        self.send_header(name, value)
                self.send_header("Content-Length", str(len(text)))
                self.end_headers()
                self.wfile.write(text)

            do_GET = do_POST = do_PATCH = do_DELETE = pass_on

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever)

    def __enter__(self):
        self.thread.start()
        return f"http://127.0.0.1:{self.server.server_port}"

    def __exit__(self, *_):
        self.server.shutdown()
        self.thread.join()
        self.server.server_close()


class Commands(Case):
    def setUp(self):
        super().setUp()
        self.path = self.fill()

    def run_it(self, who, *words, code=0, stdin="", where=None, **env):
        settings = {"PATH": os.environ["PATH"], "HOME": str(self.dir), "BLOOD_SOURCE_URL": f"http://{self.server.address}", "BLOOD_SOURCE_REPOSITORY": "bob/tool"}
        if who:
            settings["BLOOD_SOURCE_TOKEN"] = self.tokens[who]
        settings = {k: v for k, v in {**settings, **env}.items() if v is not None}
        r = subprocess.run([str(accounts.BINARY), *map(str, words)], env=settings, input=stdin, cwd=where or self.dir, capture_output=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, code, f"{words}: {r.stdout}{r.stderr}")
        for token in self.tokens.values():
            self.assertNotIn(token, r.stdout + r.stderr)
        if code not in (0, 3, 8):
            self.assertTrue(r.stderr.startswith("error: "), r.stderr)
            # Every error ends with what to do next.
            self.assertGreaterEqual(len(r.stderr.strip().split("\n\n")), 2, r.stderr)
        return r.stdout if code in (0, 3, 8) else r.stderr

    def test_issues(self):
        run = lambda *words, **how: self.run_it("bob", "issue", *words, **how)
        self.assertIn("#1  It breaks", run("list"))
        self.assertIn("opened", run("open", "--title", "Two", "--body-file", "-", stdin="From a pipe\n"))
        self.assertEqual(self.ask("bob", "GET", f"{self.path}/issues/3")["body"].strip(), "From a pipe")
        shown = run("show", 1)
        for part in ("bob/tool#1 It breaks", "mended", "bob/tool!2" if "bob/tool!2" in shown else "bob/tool#2"):
            self.assertIn(part, shown)
        self.assertEqual(json.loads(run("show", 1, "--json"))["title"], "It breaks")
        run("comment", 1, "--body", "Seen")
        self.assertIn("Seen", run("show", 1))
        self.assertIn("closed", run("close", 1))
        self.assertEqual([i["number"] for i in json.loads(run("list", "--json"))["items"]], [3])
        self.assertIn("reopened", run("reopen", 1))
        self.assertIn("does not exist", run("show", 99, code=4))

    def test_releases(self):
        run = lambda who, *words, **how: self.run_it(who, *words, **how)
        data = {"tool linux.tar.gz": os.urandom(300_000), "SHA256SUMS": b"abc  tool\n"}
        for name, content in data.items():
            (self.dir / name).write_bytes(content)
        (self.dir / "notes.md").write_text("What is *new*\n")
        files = [word for name in data for word in ("--file", name)]
        self.assertIn("There are no releases in bob/tool.", run("bob", "release", "list"))
        run("bob", "release", "show", code=4)

        self.assertIn("Release rel/1.0 of bob/tool published. http://", run("erin", "release", "create", "rel/1.0", "--title", "One", "--body-file", "notes.md", "--tag-message", "The first", *files))
        shown = json.loads(run("dave", "release", "show", "--json"))
        self.assertEqual((shown["tag"], shown["name"], shown["state"], shown["notes"]), ("rel/1.0", "One", "published", "What is *new*\n"))
        self.assertEqual({f["name"]: f["size"] for f in shown["files"]}, {name: len(content) for name, content in data.items()})
        there = self.dir / "there"
        there.mkdir()
        self.assertIn("SHA256SUMS written, 10 bytes.", run("dave", "release", "download", "--name", "SHA256SUMS", where=there))
        # What is there is never overwritten.
        self.assertIn("is there already", run("dave", "release", "download", "rel/1.0", "--name", "SHA256SUMS", code=2, where=there))
        got = json.loads(run("dave", "release", "download", "rel/1.0", "--to", "there", "--name", "tool linux.tar.gz", "--json"))["files"]
        self.assertEqual((there / "tool linux.tar.gz").read_bytes(), data["tool linux.tar.gz"])
        self.assertEqual(len(got), 1)
        run("dave", "release", "download", "--name", "nothing", code=4)

        # A draft is not there for those who only read, and not told apart from nothing.
        run("erin", "release", "create", "v2", "--draft", "--file", "SHA256SUMS")
        self.assertEqual(run("dave", "release", "show", "v2", code=4), run("dave", "release", "show", "v2-never", code=4).replace("v2-never", "v2"))
        self.assertNotIn("v2", run("dave", "release", "list"))
        self.assertRegex(run("erin", "release", "list"), r"v2 +v2 +draft .* 1 file(\n|$)")
        self.assertRegex(run("dave", "release", "show"), r"linux.tar.gz +300000 bytes +1 download\n")
        run("erin", "release", "upload", "v2", "notes.md")
        self.assertIn("of this name already", run("erin", "release", "upload", "v2", "notes.md", code=6))
        run("dave", "release", "publish", "v2", code=4)
        run("dave", "release", "delete", "rel/1.0", code=5)
        run("erin", "release", "edit", "v2", "--title", "Two")
        self.assertIn("published", run("erin", "release", "publish", "v2"))
        run("erin", "release", "publish", "v2", code=6)
        self.assertIn("Two (v2), published", run("dave", "release", "show"))

        # A file that is missing leaves a draft, and says how to go on.
        said = run("erin", "release", "create", "v3", "--file", "notes.md", "--file", "missing", code=2)
        self.assertIn("The release is saved as a draft, with 1 file of 2.", said)
        self.assertIn("release publish", said)
        self.assertNotIn("release publish", run("erin", "release", "create", "v4", "--draft", "--file", "missing", code=2))
        self.assertIn("draft", run("erin", "release", "show", "v3"))
        run("dave", "release", "show", "v3", code=4)

        self.assertIn("Its tag is still there", run("erin", "release", "delete", "v2"))
        run("erin", "release", "show", "v2", code=4)
        run("erin", "release", "undelete", "v2")
        self.assertIn("SHA256SUMS", run("erin", "release", "show", "v2"))
        self.assertIn("release list --deleted", run("erin", "release", "undelete", "v2", code=4))
        # One that lies behind many others, and an older one of the same tag.
        self.assertIn("There are no deleted releases", run("erin", "release", "list", "--deleted"))
        for name in ("first", "second", *[f"n{i}" for i in range(52)]):
            r = self.ask("erin", "POST", f"{self.path}/releases", {"tag_name": "twice" if name in ("first", "second") else name, "name": name, "draft": True}, 201)
            self.ask("erin", "DELETE", f"{self.path}/releases/{r['id']}", None, 204)
        last = json.loads(run("erin", "release", "list", "--deleted", "--limit", 50, "--page", 2, "--json"))
        self.assertEqual((last["total"], [r["name"] for r in last["items"]][-2:]), (54, ["second", "first"]))
        self.assertRegex(run("erin", "release", "list", "--deleted", "--page", 2), r"twice +first +draft +deleted .*, gone after ")
        run("dave", "release", "list", "--deleted", code=5)
        run("erin", "release", "undelete", "twice", "--id", last["items"][-1]["id"])
        self.assertIn("first (twice), draft", run("erin", "release", "show", "twice"))

        # A protected tag. What was uploaded stays in the draft.
        self.ask("bob", "POST", f"{self.path}/tag_protections", {"name_pattern": "safe*", "whitelist_usernames": ["bob"]}, 201)
        said = run("erin", "release", "create", "safe1", "--file", "notes.md", code=5)
        self.assertIn("A rule protects tags of this name, and you may not create one.", said)
        self.assertIn("draft", run("erin", "release", "show", "safe1"))
        self.assertIn("A rule protects tags of this name", run("erin", "release", "publish", "safe1", code=5))
        self.assertIn("published", run("bob", "release", "publish", "safe1"))
        self.assertIn("A rule protects tags of this name", run("erin", "release", "create", "safe2", code=5))
        run("erin", "release", "show", "safe2", code=4)

    def test_a_release_that_somebody_else_changes_meanwhile(self):
        """A command never publishes or replaces what it did not read."""
        (self.dir / "a.txt").write_text("mine\n")
        for words, more in ((("publish", "v1"), ()), (("edit", "v1", "--title", "Mine"), ()), (("create", "v2", "--file", "a.txt"), ("v2",))):
            with self.subTest(words):
                if not more:
                    self.ask("bob", "POST", f"{self.path}/releases", {"tag_name": "v1", "name": "Read", "draft": True}, 201)
                tag, done = words[1], []

                def then(method, path, text):
                    # Right after the command read the release, or after its file arrived.
                    if not done and (method == "POST" and "/assets" in path if more else method == "GET" and "/releases" in path):
                        done.append(1)
                        found = self.ask("erin", "GET", f"{self.path}/releases/tags/{tag}")
                        self.ask("erin", "PATCH", f"{self.path}/releases/{found['id']}", {"name": "Not for the public"}, 200)
                with Between(self.server.address, then) as url:
                    said = self.run_it("bob", "release", *words, code=6, BLOOD_SOURCE_URL=url)
                self.assertIn(f'Somebody else changed the release "{tag}"', said)
                now = self.ask("bob", "GET", f"{self.path}/releases/tags/{tag}")
                self.assertEqual((now["draft"], now["name"]), (True, "Not for the public"))
                if more:
                    self.assertIn("saved as a draft, with 1 file of 1.", said)
                else:
                    self.ask("bob", "DELETE", f"{self.path}/releases/{now['id']}", None, 204)
        # Whoever looks again publishes what is there now.
        self.assertIn("published", self.run_it("bob", "release", "publish", "v2"))

    def test_publish_after_another_writer_adds_a_file(self):
        draft = self.ask("bob", "POST", f"{self.path}/releases", {"tag_name": "v1", "draft": True}, 201)

        def upload(method, path, text):
            if method == "GET" and path.endswith("/releases/tags/v1"):
                assets = f"/api/v1/{self.path}/releases/{draft['id']}/assets"
                self.assertEqual(self.raw("erin", "POST", f"{assets}?name=extra", b"private", **{"Content-Type": "application/octet-stream"})[0], 201)

        with Between(self.server.address, upload) as url:
            said = self.run_it("bob", "release", "publish", "v1", code=6, BLOOD_SOURCE_URL=url)
        self.assertIn('Somebody else changed the release "v1"', said)
        now = self.ask("bob", "GET", f"{self.path}/releases/tags/v1")
        self.assertEqual((now["draft"], [a["name"] for a in now["assets"]]), (True, ["extra"]))

    def test_what_is_said_of_files_after_a_failure(self):
        """The names, sizes and contents count, and not how many there are."""
        for name, text in (("a.txt", "mine\n"), ("b.txt", "too\n")):
            (self.dir / name).write_text(text)
        create = ("release", "create", "--draft", "--file", "a.txt", "--file", "b.txt")

        def upload(tag, name, data):
            found = self.ask("erin", "GET", f"{self.path}/releases/tags/{tag}")
            self.assertEqual(self.raw("erin", "POST", f"/api/v1/{self.path}/releases/{found['id']}/assets?name={name}", data, **{"Content-Type": "application/octet-stream"})[0], 201)

        def others(method, path, text):
            # Two files of other people with the same names and sizes, before the first one of the command.
            if method == "POST" and path.endswith("/releases"):
                upload("v1", "a.txt", b"hers\n")
                upload("v1", "b.txt", b"two\n")
        with Between(self.server.address, others) as url:
            said = self.run_it("bob", *create, "v1", code=6, BLOOD_SOURCE_URL=url)
        self.assertIn("with 0 files of 2.", said)
        self.assertIn('not the file of this command: "a.txt", "b.txt".', said)
        self.assertNotIn("Nothing is missing", said)

        # The last file arrives, and its answer does not.
        with Between(self.server.address, lambda method, path, _: not (method == "POST" and "b.txt" in path)) as url:
            said = self.run_it("bob", *create, "v2", code=7, BLOOD_SOURCE_URL=url)
        self.assertIn("with 2 files of 2.", said)
        self.assertIn("Nothing is missing.", said)
        # The first one arrives, and the second one was never sent.
        with Between(self.server.address, lambda method, path, _: not (method == "POST" and "a.txt" in path)) as url:
            said = self.run_it("bob", *create, "v3", code=7, BLOOD_SOURCE_URL=url)
        self.assertIn("with 1 file of 2.", said)
        self.assertIn('Not there: "b.txt".', said)

    def test_files(self):
        """A screenshot goes into a comment without a commit, and comes back without a clone."""
        run = lambda who, *words, **how: self.run_it(who, *words, **how)
        picture, notes = png(1600, 1200), "what happened\n" * 50
        (self.dir / "shot [1].png").write_bytes(picture)
        (self.dir / "notes.txt").write_text(notes)
        there = self.dir / "there"
        there.mkdir()

        made = json.loads(run("dave", "file", "upload", "shot [1].png", "notes.txt", "--json"))["files"]
        self.assertEqual([(f["name"], f["size"], f.get("type")) for f in made], [("shot [1].png", len(picture), "PNG"), ("notes.txt", len(notes), None)])
        self.assertTrue(made[0]["markdown"].startswith("![shot \\[1\\].png](/attachments/"), made[0])
        self.assertTrue(made[1]["markdown"].startswith("[notes.txt](/attachments/"))
        # Nobody else sees it until a text shows it.
        run("bob", "file", "get", made[1]["url"], code=4, where=there)
        self.assertIn("written", run("dave", "issue", "comment", 1, "--body", "Look", "--attach", "shot [1].png", "--attach", "notes.txt"))
        shown = json.loads(run("bob", "issue", "show", 1, "--json"))["comments"]["items"][0]
        self.assertTrue(shown["body"].startswith("Look\n\n![shot"), shown["body"])
        self.assertEqual([(f["name"], f.get("type"), f.get("width")) for f in shown["files"]], [("shot [1].png", "PNG", 1600), ("notes.txt", None, None)])
        words = run("bob", "issue", "show", 1)
        self.assertIn("File: shot [1].png (%d bytes, PNG, 1600 x 1200) http://" % len(picture), words)

        address = shown["files"][0]["url"]
        self.assertIn("image/png", run("bob", "file", "get", address, where=there, BLOOD_SOURCE_REPOSITORY=None))
        self.assertEqual((there / "shot [1].png").read_bytes(), picture)
        # What is there stays, unless its name was given.
        self.assertIn("--to", run("bob", "file", "get", address, code=2, where=there))
        got = json.loads(run("bob", "file", "get", address[address.index("/attachments/"):], "--preview", 320, "--json", where=there))
        small = (there / got["file"]).read_bytes()
        self.assertEqual((size_of(small)[1:], got["size"]), ((320, 240), len(small)))
        self.assertTrue(got["file"].startswith("shot [1]-320."), got)
        self.assertEqual(run("bob", "file", "get", shown["files"][1]["url"].rsplit("/", 1)[1], "--to", "-"), notes)
        run("bob", "file", "get", shown["files"][1]["url"], "--to", "shot [1].png", where=there)
        self.assertEqual((there / "shot [1].png").read_text(), notes)

        # A path in the repository, at a branch.
        self.assertIn("a.txt written", run("dave", "file", "get", "a.txt", "--ref", "topic", where=there))
        self.assertIn("third", (there / "a.txt").read_text())
        self.assertEqual(run("dave", "file", "get", "a.txt", "--to", "-"), TEXT)
        # With the token from a pipe, which can be read only once.
        self.assertEqual(run(None, "file", "get", "a.txt", "--to", "-", "--token-stdin", stdin=self.tokens["bob"] + "\n"), TEXT)
        for words, code in [(("get", "none.txt"), 4), (("get", "https://elsewhere.example/attachments/x"), 2), (("get", address, "--ref", "main"), 2), (("upload", "none.png"), 2), (("upload",), 2),
                            (("upload", "a", "b", "--name", "c"), 2), (("get", "a.txt", "--to", "-", "--json"), 2), (("get", "a.txt", "--to", "no/where"), 1)]:
            run("bob", "file", *words, code=code, where=there)
        # A file at a merge request, in its text and in a review.
        run("bob", "mr", "review", 2, "--comment", "--attach", "notes.txt")
        self.assertIn("[notes.txt](/attachments/", run("erin", "mr", "show", 2))
        run("erin", "mr", "comment", 2, "--at", "a.txt:3", "--attach", "notes.txt")
        self.assertIn("[notes.txt](/attachments/", json.loads(run("bob", "mr", "show", 2, "--json"))["conversations"]["items"][0]["comments"][0]["body"])
        # What somebody may not see is as missing as what never was.
        self.ask("bob", "PATCH", self.path, {"private": True})
        self.assertEqual(run("carol", "file", "get", address, code=4), run("carol", "file", "get", address[:-12] + "0" * 12, code=4))

    def test_a_merge_request_from_open_to_merged(self):
        run = lambda who, *words, **how: self.run_it(who, "mr", *words, **how)
        self.protect(self.path)
        self.assertIn("#2  Mend it", run("erin", "list"))
        self.assertIn("+third", run("dave", "diff", 2))
        self.assertIn("Subject:", run("dave", "diff", 2, "--patch"))
        self.assertIn("build", run("erin", "checks", 2, code=8))
        self.report(self.path, "failure")
        self.assertEqual(json.loads(run("erin", "checks", 2, "--json", code=3))["state"], "failure")
        run("bob", "review", 2, "--request-changes", "--body", "Not yet")
        self.assertIn("asks for changes", run("erin", "show", 2))
        run("bob", "comment", 2, "--at", "a.txt:3", "--body", "Why?")
        talk = json.loads(run("erin", "show", 2, "--json"))["conversations"]["items"][0]
        run("erin", "comment", 2, "--reply", talk["id"], "--body", "Because")
        self.assertIn("erin: Because", run("bob", "show", 2))
        said = self.until(lambda: "approvals" in (text := run("erin", "merge", 2, code=6)) and text)
        self.assertIn("mr show 2", said)
        self.assertFalse(self.ask("bob", "GET", f"{self.path}/pulls/2")["merged"])
        # Nobody approves their own, and Dave may not merge.
        run("erin", "review", 2, "--approve", code=2)
        run("dave", "merge", 2, code=5)

        run("bob", "review", 2, "--approve")
        run("erin", "merge", 2, "--when-ready", code=8)
        self.report(self.path, "success")
        self.until(lambda: self.ask("bob", "GET", f"{self.path}/pulls/2")["merged"])
        self.assertIn("merged", run("erin", "show", 2))
        run("erin", "checks", 2)
        run("erin", "merge", 2, code=6)
        self.assertEqual(json.loads(run("bob", "list", "--json"))["items"], [])

    def test_opening_and_another_head(self):
        self.ask("bob", "POST", f"{self.path}/branches", {"new_branch_name": "more", "old_ref_name": "topic"}, 201)
        self.assertIn("opened", self.run_it("erin", "mr", "open", "--title", "More", "--head", "more", "--base", "main"))
        self.run_it("erin", "mr", "merge", 3, "--head", "0" * 40, code=6)
        self.assertFalse(self.ask("bob", "GET", f"{self.path}/pulls/3")["merged"])
        self.until(lambda: self.ask("bob", "GET", f"{self.path}/pulls/3")["mergeable"])
        self.run_it("erin", "mr", "merge", 3, "--method", "squash", "--delete-branch")
        self.assertTrue(self.ask("bob", "GET", f"{self.path}/pulls/3")["merged"])
        self.ask("bob", "GET", f"{self.path}/branches/more", want=404)

    def test_what_waits(self):
        self.ask("bob", "PATCH", f"{self.path}/issues/1", {"assignees": ["erin"]}, 201)
        self.assertIn("bob/tool#1  It breaks", self.run_it("erin", "waiting", BLOOD_SOURCE_REPOSITORY=None))
        self.assertEqual(json.loads(self.run_it("erin", "waiting", "--json"))["assigned"]["total"], 1)

    def test_where_the_token_comes_from(self):
        (self.dir / "token").write_text(self.tokens["bob"] + "\n")
        self.ask("bob", "PATCH", self.path, {"private": True})
        self.run_it(None, "issue", "list", "--token-file", "token")
        self.run_it(None, "issue", "list", BLOOD_SOURCE_TOKEN_FILE=str(self.dir / "token"))
        self.run_it(None, "issue", "list", "--token-stdin", stdin=self.tokens["bob"] + "\n")
        self.run_it(None, "issue", "list", code=4)
        self.run_it("carol", "issue", "list", code=4)
        self.run_it(None, "waiting", code=5)
        self.run_it(None, "issue", "list", code=5, BLOOD_SOURCE_TOKEN="bs_pat_wrong")
        # There is no way to write it on the command line, where others could read it.
        self.assertIn("--token", self.run_it(None, "issue", "list", "--token", "x", code=2))
        with self.server.changed:
            self.assertNotIn(self.tokens["bob"], json.dumps(self.server.lines))

    def test_the_repository_of_a_clone(self):
        """Remotes on the server that was named count, and others never do."""
        for name, remote in [("clone", f"http://{self.server.address}/bob/tool.git"), ("elsewhere", "https://git.example.com/bob/tool.git")]:
            repos.git(self.dir, "init", "-q", name)
            repos.git(self.dir / name, "remote", "add", "origin", remote)
        self.assertIn("It breaks", self.run_it("bob", "issue", "list", where=self.dir / "clone", BLOOD_SOURCE_REPOSITORY=None))
        self.assertIn("--repo", self.run_it("bob", "issue", "list", where=self.dir / "elsewhere", BLOOD_SOURCE_REPOSITORY=None, code=2))
        self.assertIn("BLOOD_SOURCE_URL", self.run_it("bob", "issue", "list", where=self.dir / "clone", BLOOD_SOURCE_URL=None, code=2))

    def test_no_server(self):
        self.run_it("bob", "issue", "list", BLOOD_SOURCE_URL="http://127.0.0.1:1", code=7)

    def test_words_from_others_do_nothing_to_a_terminal(self):
        self.ask("dave", "POST", f"{self.path}/issues/1/comments", {"body": "a\x1b]0;title\x07b\x1b[2Jc"}, 201)
        self.assertNotIn("\x1b", self.run_it("bob", "issue", "show", 1))


if __name__ == "__main__":
    accounts.main(__name__)
