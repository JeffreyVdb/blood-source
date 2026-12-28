#!/usr/bin/env python3
"""What texts and commits speak of, from outside: tests/references/run.py [binary] [name...]

The real git pushes over HTTP, and the server reads the commits: which issues they name, and which they close.
Some pushes are cut short with `kill -9`. Texts are rendered for people who may see different things.

BLOOD_SOURCE_TEST_SECONDS    how long the server is killed, 25 by default
BLOOD_SOURCE_TEST_SEED       repeat the choices of an earlier run. Its timing cannot be repeated
"""

import json
import os
import random
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from board import run as board  # noqa: E402

SECONDS = float(os.environ.get("BLOOD_SOURCE_TEST_SECONDS", "25"))
SEED = int(os.environ.get("BLOOD_SOURCE_TEST_SEED", random.randrange(1 << 32)))
OURS = "/api/blood-source/v1/repos/"
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"


class Case(board.Case):
    def setUp(self):
        super().setUp()
        self.here = self.w.work / "here"
        self.w.git(None, "init", "-q", "-b", "main", self.here)
        self.w.git(None, "hash-object", "-t", "tree", "-w", "/dev/null", cwd=self.here)

    def commit(self, message, *parents):
        words = [word for p in parents for word in ("-p", p)]
        return self.w.git(None, "commit-tree", *words, "-F", "-", EMPTY_TREE, cwd=self.here, stdin=message).stdout.strip()

    def push(self, name, commit, branch="main", who="bob", **more):
        return self.w.git(who, "push", "-q", "--force", self.w.url(name, who, "http"), f"{commit}:refs/heads/{branch}", cwd=self.here, **more)

    def read(self, seconds=60):
        """Waits until the server has read all that was pushed."""
        end = time.monotonic() + seconds
        while True:
            [(last,)] = self.w.query("SELECT COALESCE(MAX(id), 0) FROM events WHERE kind = 'push'")
            position = self.w.query("SELECT position FROM event_consumers WHERE name = 'references'")
            if position and position[0][0] >= last:
                return
            if time.monotonic() >= end:
                self.fail(f"references at {position}, waiting for {last}: {self.w.server.state()}")
            time.sleep(0.05)

    def commits_of(self, issue):
        return self.w.query("SELECT commit_id, closes FROM issue_references WHERE target_id = ? AND commit_id IS NOT NULL ORDER BY id", issue)

    def closed(self, issue):
        return [json.loads(d) for (d,) in self.w.query("SELECT detail FROM timeline WHERE issue_id = ? AND kind = 'closed' ORDER BY id", issue)]

    def render(self, who, text, path="bob/x"):
        return self.call(who, "POST", f"{OURS}{path}/rendered", {"text": text})["html"]


class Pushes(Case):
    def test_commits(self):
        r = self.w.create("x")["id"]
        ids = self.issues(r, 8, merges=(5,))
        base = self.commit("start\n\nSee #1 and `#2`.")
        self.push("bob/x", base)
        side = self.commit("Work\n\ncloses #3, #4\nFixes !5\n\n    closes #6\n", base)
        self.push("bob/x", side, "side")
        self.push("bob/x", side, "other")
        self.read()
        self.assertEqual(self.commits_of(ids[1]), [(base, 0)])
        self.assertEqual(self.commits_of(ids[2]) + self.commits_of(ids[6]), [], "nothing in code counts")
        self.assertEqual((self.commits_of(ids[3]), self.commits_of(ids[4]), self.commits_of(ids[5])), ([(side, 1)], [(side, 0)], [(side, 1)]))
        self.assertEqual(self.w.query("SELECT COUNT(*) FROM issues WHERE closed_at IS NOT NULL"), [(0,)], "only the default branch closes")
        merge = self.commit("Merge branch 'side'", base, side)
        self.push("bob/x", merge)
        self.read()
        [(bob,)] = self.w.query("SELECT id FROM accounts WHERE name = 'bob'")
        self.assertEqual(self.closed(ids[3]), [{"reason": "done", "commit": side, "repository": r}])
        self.assertEqual(self.w.query("SELECT number, closed_by, close_reason FROM issues WHERE closed_at IS NOT NULL"), [(3, bob, "done")])
        self.assertEqual(self.commits_of(ids[3]), [(side, 1)])
        # Opened again, it stays open, whatever happens to the branches with that commit.
        self.sql(("UPDATE issues SET closed_at = NULL, closed_by = NULL, close_reason = NULL",),
                 ("INSERT INTO timeline (issue_id, kind, created_at, updated_at) VALUES (?, 'reopened', 1, 1)", ids[3]))
        self.push("bob/x", base)
        self.push("bob/x", merge)
        self.read()
        self.assertEqual(len(self.closed(ids[3])), 1)
        # Another commit closes it again.
        more = self.commit("Resolves: bob/x#3", merge)
        self.push("bob/x", more)
        self.read()
        self.assertEqual([d["commit"] for d in self.closed(ids[3])], [side, more])
        found = self.call("bob", "GET", f"{OURS}bob/x/issues/3/mentions")
        self.assertEqual([(m["kind"], m["commit"], m["closes"], m["repository"], m["by"]) for m in found],
                         [("commit", side, True, "bob/x", "bob"), ("commit", more, True, "bob/x", "bob")])

    def test_other_repositories(self):
        """A commit closes elsewhere only what whoever pushed it may close there."""
        r = {name: self.w.create(name)["id"] for name in ("x", "mine", "hidden")}
        theirs = self.w.create("theirs", who="erin", private=False)["id"]
        secret = self.w.create("secret", who="erin")["id"]
        targets = {name: self.issues(i, 3)[1] for name, i in r.items()} | {"theirs": self.issues(theirs, 2, owner="erin")[1], "secret": self.issues(secret, 1, owner="erin")[1]}
        tip = self.commit("Closes bob/mine#1, closes erin/theirs#1, closes erin/secret#1, closes erin/nothing#1")
        self.push("bob/x", tip)
        self.read()
        self.assertEqual({n: self.commits_of(i) for n, i in targets.items()}, {"x": [], "mine": [(tip, 1)], "hidden": [], "theirs": [(tip, 1)], "secret": []})
        self.assertEqual({n: len(self.closed(i)) for n, i in targets.items()}, {"x": 0, "mine": 1, "hidden": 0, "theirs": 0, "secret": 0})
        # With a token for one repository, a push reaches no other, and closes in its own.
        self.w.tokens["narrow"] = self.w.admin("token", "create", "bob", "--name", "narrow", "--scopes", "write:repository")
        self.sql(("UPDATE tokens SET is_limited = 1 WHERE name = 'narrow'",),
                 ("INSERT INTO token_repositories (token_id, repository_id) SELECT id, ? FROM tokens WHERE name = 'narrow'", r["x"]))
        tip = self.commit("Closes #1, closes bob/hidden#1", tip)
        self.w.git("bob", "push", "-q", f"http://x:{self.w.tokens['narrow']}@{self.w.server.address}/bob/x", f"{tip}:refs/heads/main", cwd=self.here)
        self.read()
        self.assertEqual((len(self.closed(targets["x"])), len(self.closed(targets["hidden"])), self.commits_of(targets["hidden"])), (1, 0, []))
        # Who sees that a commit of a private repository speaks of a public issue.
        path = f"{OURS}erin/theirs/issues/1/mentions"
        self.assertEqual([m["commit"] for m in self.call("bob", "GET", path)], [self.commits_of(targets["theirs"])[0][0]])
        for who in ("erin", "mallory", None):
            self.assertEqual(self.call(who, "GET", path), [])
            self.assertEqual(self.headers["X-Total-Count"], "0")

    def test_many_commits(self):
        r = self.w.create("x")["id"]
        ids = self.issues(r, 3)
        lines, count = [], 3000
        for n in range(count):
            text = f"commit {n}\n\n#1 closes #2 #3 {'#1 ' * 200}" if n else "closes #3"
            lines.append(f"commit refs/heads/main\ncommitter A <a@example.org> {1700000000 + n} +0000\ndata {len(text)}\n{text}\n")
        subprocess.run(["git", "fast-import", "--quiet"], input="".join(lines), cwd=self.here, env=self.w.env(None), check=True, encoding="utf-8", timeout=60)
        tip = self.w.git(None, "rev-parse", "main", cwd=self.here).stdout.strip()
        began = time.monotonic()
        self.push("bob/x", tip)
        pushed = time.monotonic()
        self.read(60)
        print(f"        {count} commits: pushed in {pushed - began:.1f} s, read {time.monotonic() - pushed:.1f} s later", flush=True)
        self.assertEqual(len(self.commits_of(ids[1])), 1000, "the newest ones")
        self.assertEqual((len(self.closed(ids[2])), len(self.closed(ids[3]))), (1, 0))

    def test_kills(self):
        """The server dies at random moments. In the end every commit that was pushed counts once, and each issue was closed once."""
        choose = random.Random(SEED)
        r = self.w.create("x")["id"]
        most = 800
        ids = self.issues(r, most)

        def pending():
            return self.w.query("SELECT MAX(e.id) > COALESCE((SELECT position FROM event_consumers WHERE name = 'references'), 0) FROM events e WHERE kind = 'push'")[0][0]

        tip = self.commit("start")
        self.push("bob/x", tip)
        self.read()
        tip = self.commit("Work 1\n\ncloses #1", tip)
        self.w.kill_during_read("rev-list --max-count=1001 --skip=0", lambda: self.push("bob/x", tip))
        behind = pending()
        self.assertTrue(behind, "the push was already read")
        self.w.start()
        self.read()
        self.assertEqual(self.commits_of(ids[1]), [(tip, 1)])
        wanted, n, kills = {1: tip}, 1, 1
        end, took = time.monotonic() + SECONDS, 0.05
        # Keep killing at random for the full duration, and until enough pushes were acknowledged.
        while (time.monotonic() < end or len(wanted) <= 20 and time.monotonic() < end + 120) and n < most - 10:
            # Every second kill aims at the end of the first push, where its reading begins.
            aimed = kills % 2 == 1
            killer = threading.Timer(took * choose.uniform(0.5, 1.2) if aimed else choose.uniform(0.05, 0.8), self.w.server.kill)
            if not aimed:
                killer.start()
            while self.w.server.process.poll() is None and n < most - 10:
                n += 1
                following = self.commit(f"Work {n}\n\ncloses #{n}, #{choose.randrange(1, 400)}", tip)
                if aimed and not killer.is_alive() and not killer.finished.is_set():
                    killer.start()
                began = time.monotonic()
                done = self.push("bob/x", following, ok=None)
                if done.returncode == 0:
                    took = time.monotonic() - began
                    tip = following
                    wanted[n] = tip
            killer.join()
            self.w.server.process.wait()
            behind += pending()
            kills += 1
            recover = self.w.interrupted_twice("references")
            self.w.start()
            if recover:
                self.read()
        self.read()
        main = set(self.w.git(None, f"--git-dir={self.w.directory(r)}", "rev-list", "main").stdout.split())
        for number, commit in wanted.items():
            # A push whose answer was lost may have happened all the same, and a later forced one takes it away.
            self.assertIn(commit, main)
            self.assertEqual([c for c, closes in self.commits_of(ids[number]) if closes], [commit], f"seed {SEED}, issue {number}")
            self.assertEqual([d["commit"] for d in self.closed(ids[number])], [commit], f"seed {SEED}, issue {number}")
        twice = self.w.query("SELECT detail, COUNT(*) FROM events WHERE kind = 'issue.closed' GROUP BY detail HAVING COUNT(*) > 1")
        self.assertEqual(twice, [], f"seed {SEED}")
        self.assertGreater(len(wanted), 20)
        self.assertGreater(behind, 0, "no kill was between a push and its reading")
        print(f"        seed {SEED}: {len(wanted)} pushes, {kills} kills, {behind} of them before all was read", flush=True)


class Texts(Case):
    def test_links(self):
        r = self.w.create("x", private=False)["id"]
        self.issues(r, 3, merges=(2,))
        self.sql(("UPDATE issues SET title = 'A <b>\"title\"' WHERE number = 1",))
        tip = self.commit("The first line <i>\n\nmore")
        self.push("bob/x", tip)
        site = f"http://{self.w.server.address}"
        for text, want in [
            ("See #1.", '<p>See <a class="reference" href="/bob/x/issues/1" title="A &lt;b&gt;&quot;title&quot;">#1</a>.</p>'),
            ("!2 BOB/X#2", '<p><a class="reference" href="/bob/x/pulls/2" title="Issue number 2">!2</a> <a class="reference" href="/bob/x/pulls/2" title="Issue number 2">BOB/X#2</a></p>'),
            ("@Bob @nobody", '<p><a class="mention" href="/bob">@Bob</a> @nobody</p>'),
            (tip[:8], f'<p><a class="commit" href="/bob/x/commit/{tip}" title="The first line &lt;i&gt;">{tip[:8]}</a></p>'),
            (f"{'0' * 40} {EMPTY_TREE}", f"<p>{'0' * 40} {EMPTY_TREE}</p>"),
            (f"{site}/bob/x/issues/1#comment-7", '<p><a class="reference" href="/bob/x/issues/1#comment-7" title="A &lt;b&gt;&quot;title&quot;">#1</a></p>'),
            (f"[there]({site}/bob/x/issues/1)", f'<p><a href="{site}/bob/x/issues/1" rel="nofollow noopener noreferrer">there</a></p>'),
            ("[a](docs/a.md) ![b](b.png)", '<p><a href="/bob/x/src/branch/main/docs/a.md">a</a> <img src="/bob/x/media/branch/main/b.png" alt="b" loading="lazy"></p>'),
            ("`#1 @bob`", "<p><code>#1 @bob</code></p>"),
            ("- [x] a", '<ul>\n<li class="task"><input type="checkbox" disabled data-task="0" checked aria-label="Done"> a\n</li></ul>'),
        ]:
            self.assertEqual(self.render("bob", text).strip(), want)
        self.call("bob", "POST", f"{OURS}bob/x/rendered", {"text": "x" * 65_537}, 422)
        self.call(None, "POST", f"{OURS}bob/x/rendered", {"text": "x"}, 401)
        began = time.monotonic()
        self.render("bob", "#1 " * 21_000)
        self.render("bob", " ".join(f"{n:07x}" for n in range(1, 8000)))
        self.assertLess(time.monotonic() - began, 5)

    def test_issues_of_another_tracker(self):
        """They are links in texts, titles and commits, for whoever may know the issues, and never more than links."""
        self.w.create("x", private=False)
        base = self.commit("start")
        self.push("bob/x", base)
        side = self.commit("Fix #7 <i>\n\nAs BUG-1 said, https://a.example/#8 and #9.\n\"#10\"", base)
        self.push("bob/x", side, "side")
        api = "/api/v1/repos/bob/x"
        tracker = lambda style, pattern="": self.call("bob", "PATCH", api, {"external_tracker": {
            "external_tracker_url": "https://t.example", "external_tracker_format": "https://t.example/{user}/{repo}?i={index}&x", "external_tracker_style": style,
            "external_tracker_regexp_pattern": pattern}})
        page = lambda path, who="bob": self.call(who, "GET", f"/api/blood-source/v1/page/bob/x/{path}")
        link = lambda text, index: f'<a class="reference" href="https://t.example/bob/x?i={index}&amp;x" rel="nofollow noopener noreferrer">{text}</a>'
        self.call("bob", "POST", f"{api}/pulls", {"title": "Work on #7", "head": "side", "base": "main", "body": "closes #1"}, 201)
        self.assertNotIn("subject_parts", page(f"commit/{side}")["commit"])

        self.assertEqual(tracker("numeric")["external_tracker"]["external_tracker_style"], "numeric")
        self.assertEqual(self.render("bob", "#1, !1 `#2` <b title='#3'>#4</b>").strip(),
                         f'<p>{link("#1", 1)}, <a class="reference" href="/bob/x/pulls/1" title="Work on #7">!1</a> <code>#2</code> <b title="#3">{link("#4", 4)}</b></p>')
        # Emphasis splits one Markdown text into many stretches, all with one allowance of links.
        self.assertEqual(self.render("bob", "#7 *#7* " * 300).count(link("#7", 7)), 500)
        piece = lambda text, index: {"text": text, "href": f"https://t.example/bob/x?i={index}&x"}
        for who in ("bob", None):
            commit = page(f"commit/{side}", who)["commit"]
            self.assertEqual(commit["subject_parts"], [{"text": "Fix "}, piece("#7", 7), {"text": " <i>"}])
            self.assertEqual(commit["body_parts"], [{"text": "As BUG-1 said, https://a.example/#8 and "}, piece("#9", 9), {"text": '.\n"'}, piece("#10", 10), {"text": '"'}])
            merge = page("pulls/1", who)
            self.assertEqual((merge["merge"]["title_parts"], merge["repo"]["has"]["tracker"]), ([{"text": "Work on "}, piece("#7", 7)], "https://t.example"))

        # The page was kept, and what is in the texts is found anew: another tracker, and then none.
        tracker("regexp", "BUG-(\\d+)|\"[^\"]*\"")
        self.assertEqual(self.render("bob", 'BUG-5 #1 "&"').strip(),
                         f'<p>{link("BUG-5", 5)} <a class="reference" href="/bob/x/pulls/1" title="Work on #7">#1</a> &quot;&amp;&quot;</p>')
        self.assertEqual(page(f"commit/{side}")["commit"]["body_parts"][1], piece("BUG-1", 1))
        self.call("bob", "PATCH", api, {"has_issues": False})
        self.assertNotIn("body_parts", page(f"commit/{side}")["commit"])

        # A pattern that would keep others busy for ages, on as much text as there can be.
        tracker("regexp", "(a|aa)+(a|b|ab)*c?$")
        began = time.monotonic()
        self.render("bob", ("a" * 1_900 + "!\n") * 34)
        self.assertLess(time.monotonic() - began, 5)

    def test_hidden_is_missing(self):
        """Names of what is hidden look like names of what never was, in every kind of text and list."""
        public = self.w.create("x", private=False)["id"]
        secret = self.w.create("secret")["id"]
        ids, hidden = self.issues(public, 3), self.issues(secret, 4, merges=(3,))
        self.w.ask("bob", "POST", "orgs", {"username": "closedclub", "visibility": "private"}, 201)
        tip = self.commit("hidden work")
        self.push("bob/secret", tip)
        # One that has gone, and one in a part that is switched off, are missing too.
        self.sql(("UPDATE issues SET deleted_at = 1, purge_after = 2 WHERE id = ?", ids[3]), ("UPDATE issues SET deleted_at = 1, purge_after = 2 WHERE id = ?", hidden[4]))
        site = f"http://{self.w.server.address}"
        for there, missing in [
            ("bob/secret#1", "bob/nothing#1"), ("bob/secret!3", "bob/nothing!3"), ("closes bob/secret#2", "closes bob/nothing#2"), ("bob/secret#4", "bob/nothing#4"),
            (f"{site}/bob/secret/issues/1", f"{site}/bob/nothing/issues/1"), (f"<{site}/bob/secret/pulls/3>", f"<{site}/bob/nothing/pulls/3>"),
            (f"[a]({site}/bob/secret/issues/1)", f"[a]({site}/bob/nothing/issues/1)"), ("@closedclub", "@closedklub"), ("#3", "#9"),
            (tip, "f" * 40), (tip[:9], "f" * 9),
        ]:
            for who in ("mallory", "erin"):
                a, b = self.render(who, there), self.render(who, missing)
                for x, y in (("secret", "nothing"), ("closedclub", "closedklub"), ("#3", "#9"), (tip, "f" * 40), (tip[:9], "f" * 9)):
                    a, b = a.replace(x, "?"), b.replace(y, "?")
                self.assertEqual(a, b)
                self.assertNotIn('class="reference"', a)
                self.assertNotIn("title=", a)
        self.assertIn('title="Issue number 1"', self.render("bob", "bob/secret#1"))
        self.assertIn('class="commit"', self.render("bob", tip, "bob/secret"))
        # The repository itself, and an issue that is not there.
        for who in (None, "mallory"):
            for path, body in (("issues/1/mentions", None), ("rendered", {"text": "#1"})):
                method = "POST" if body else "GET"
                self.assertEqual(self.call(who, method, f"{OURS}bob/secret/{path}", body, 404), self.call(who, method, f"{OURS}bob/nothing/{path}", body, 404))
        self.assertEqual(self.call("bob", "GET", f"{OURS}bob/x/issues/3/mentions", None, 404), self.call("bob", "GET", f"{OURS}bob/x/issues/99/mentions", None, 404))

    def test_mentions_are_for_who_looks(self):
        public, secret = self.w.create("x", private=False)["id"], self.w.create("secret")["id"]
        ids, hidden = self.issues(public, 4, merges=(4,)), self.issues(secret, 2)
        [(bob,)] = self.w.query("SELECT id FROM accounts WHERE name = 'bob'")
        add = "INSERT INTO issue_references (target_id, from_repository_id, from_issue_id, from_timeline_id, closes, actor_id, created_at) VALUES (?, ?, ?, ?, ?, ?, 5000)"
        self.sql(("INSERT INTO timeline (id, issue_id, kind, body, created_at, updated_at) VALUES (900, ?, 'comment', '#1', 1, 1)", ids[2]),
                 ("INSERT INTO timeline (id, issue_id, kind, body, created_at, updated_at, deleted_at, purge_after) VALUES (901, ?, 'comment', '#1', 1, 1, 1, 2)", ids[3]),
                 (add, ids[1], secret, hidden[1], None, 0, bob), (add, ids[1], public, ids[2], None, 0, bob), (add, ids[1], public, ids[2], 900, 1, bob),
                 (add, ids[1], public, ids[3], 901, 0, bob), (add, ids[1], public, ids[4], None, 1, bob))
        path = f"{OURS}bob/x/issues/1/mentions"
        see = lambda who, more="": [(m["kind"], m["repository"], m["number"], m["closes"]) for m in self.call(who, "GET", path + more)]
        rest = [("issue", "bob/x", 2, True), ("merge", "bob/x", 4, True)]
        self.assertEqual(see("bob"), [("issue", "bob/secret", 1, False), *rest])
        for who in (None, "mallory"):
            self.assertEqual(see(who), rest)
            self.assertEqual(self.headers["X-Total-Count"], "2")
        self.assertEqual(see("bob", "?limit=1&page=2"), rest[:1])
        self.assertEqual(self.call("bob", "GET", path)[0], {"kind": "issue", "repository": "bob/secret", "number": 1, "title": "Issue number 1", "state": "open",
                                                            "commit": None, "closes": False, "by": "bob", "at": "1970-01-01T00:00:05Z"})
        self.sql(("INSERT INTO repository_settings (repository_id, has_merge_requests) VALUES (?, 0)", public))
        self.assertEqual(see("mallory"), rest[:1])


if __name__ == "__main__":
    accounts.main("__main__")
