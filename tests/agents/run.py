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
        # The last page is the one that is read first, and the answer says that there is more.
        talk = brief["comments"]
        self.assertEqual((talk["total"], talk["pages"]), (25, 2))
        self.assertTrue(any("comments" in c for c in brief["cut"]), brief["cut"])
        pages = [self.own("dave", f"{path}/issues/1/brief?page={n}")["comments"]["items"] for n in (1, 2)]
        self.assertEqual(sorted(c["body"] for p in pages for c in p), sorted(f"Comment {i}" for i in range(25)))
        self.assertEqual(len(self.own("dave", f"{path}/issues/1/brief?limit=3")["comments"]["items"]), 3)
        self.own("dave", f"{path}/issues/2/brief", 404)
        self.own("dave", f"{path}/issues/99/brief", 404)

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

    def test_publish_after_another_writer_adds_a_file(self):
        draft = self.ask("bob", "POST", f"{self.path}/releases", {"tag_name": "v1", "draft": True}, 201)

        def upload(method, path, text):
            if method == "GET" and path.endswith("/releases/tags/v1"):
                assets = f"/api/v1/{self.path}/releases/{draft['id']}/assets"
                self.assertEqual(self.raw("erin", "POST", f"{assets}?name=extra", b"private", **{"Content-Type": "application/octet-stream"})[0], 201)

        with Between(self.server.address, upload) as url:
            self.run_it("bob", "release", "publish", "v1", code=6, BLOOD_SOURCE_URL=url)
        now = self.ask("bob", "GET", f"{self.path}/releases/tags/v1")
        self.assertEqual((now["draft"], [a["name"] for a in now["assets"]]), (True, ["extra"]))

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

    def test_words_from_others_do_nothing_to_a_terminal(self):
        self.ask("dave", "POST", f"{self.path}/issues/1/comments", {"body": "a\x1b]0;title\x07b\x1b[2Jc"}, 201)
        self.assertNotIn("\x1b", self.run_it("bob", "issue", "show", 1))


if __name__ == "__main__":
    accounts.main(__name__)
