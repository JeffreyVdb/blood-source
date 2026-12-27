#!/usr/bin/env python3
"""Everything at once, with the real program and the real git: tests/whole/run.py [binary] [name...]

A server with issues, boards, merge requests, reviews, forks, webhooks and checks, one part of it private.

- Nothing private is told: every address that the tables in server/src/web/*_tests.blood know is asked, by a
  stranger and by somebody who runs a public repository beside the private one. No answer holds a word of it.
- A backup, made while people write, holds all of it, and what is restored answers as the server did.
- A database of the version before issues is brought up to date, and everything works on it. So does one of the version before 0010.
"""

import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[1]))
import older  # noqa: E402
from accounts import run as accounts  # noqa: E402
from git.world import World  # noqa: E402

# Every private text begins with it, in every case.
WORD = "zqx"
BEFORE_ISSUES = 5
BEFORE_RIGHTS = 9
# A program of the version before, for data that it made itself. Without it the layout of its tables is made here.
OLDER = os.environ.get("BLOOD_SOURCE_OLDER")


def routes():
    """The addresses for GET. Unit tests make sure that the tables name every one that there is."""
    found = set()
    for file in sorted((HERE.parents[2] / "server/src/web").glob("*_tests.blood")):
        for kind, path in re.findall(r'\("(GET|OUR GET|PAGE) ([^" ]*)"', file.read_text(encoding="utf-8")):
            if kind == "GET" and path.startswith(("/api/", "/{owner}/", "/healthz", "/readyz", "/user/")):
                found.add(path)
            elif kind == "PAGE":
                found.add("/api/blood-source/v1/page/{owner}/{repo}" + path)
            else:
                # Which of the two it belongs to is not in the table. The other one answers 404.
                found |= {base + "/repos/{owner}/{repo}" + path for base in ("/api/v1", "/api/blood-source/v1")}
    return sorted(path.replace("$what", "{what}") for path in found)


class Town:
    """Bob has `open`, which Carol helps to run, and the private repository and organisation of which she knows nothing."""

    def __init__(self, top):
        self.w = w = World(top, people=("ada", "bob", "carol"), ssh=False, config='[webhooks]\nallowed_hosts = "127.0.0.1"\n')
        w.start()
        self.here = w.make("here")
        w.create("open", private=False)
        w.git("bob", "push", "-q", w.url("bob/open", "bob", "http"), "main", cwd=self.here)
        w.ask("bob", "PUT", "repos/bob/open/collaborators/carol", {"permission": "admin"})
        w.ask("bob", "POST", "orgs", {"username": f"{WORD}-org", "visibility": "private", "full_name": f"{WORD} org"}, 201)
        w.ask("bob", "POST", f"orgs/{WORD}-org/labels", {"name": f"{WORD}-org-label", "color": "#00aabb"}, 201)
        # A private fork, so that it has something to do with the public one.
        self.secret = f"{WORD}-org/{WORD}-vault"
        w.ask("bob", "POST", "repos/bob/open/forks", {"name": f"{WORD}-vault", "organization": f"{WORD}-org"}, 202)
        w.ask("bob", "PATCH", f"repos/{self.secret}", {"private": True, "description": f"{WORD} description", "website": f"https://{WORD}.example"})
        # Only now, because until then the fork of a public repository is public, and everybody was told.
        self.fill("bob/open", "plain")
        self.fill(self.secret, WORD)
        # It speaks of the public one, in every way there is.
        w.ask("bob", "POST", f"repos/{self.secret}/issues", {"title": f"{WORD} speaks of it", "body": "See bob/open#1, bob/open#2 and @carol"}, 201)
        self.commit(f"{WORD}-more", f"{WORD}: closes bob/open#1")
        w.git("bob", "push", "-q", w.url(self.secret, "bob", "http"), f"{WORD}-more:main", cwd=self.here)
        # The next checks use both the commit references and the delivery UUIDs of this push.
        end = time.monotonic() + 30
        while w.query("""SELECT count(*) FROM event_consumers WHERE name IN ('references', 'hooks')
                         AND position >= (SELECT max(id) FROM events WHERE kind = 'push')""") != [(2,)]:
            assert time.monotonic() < end, w.server.problems()[-3:]
            time.sleep(0.02)

    def offer(self):
        """A merge request from the private fork into the public repository. Its branch and its commits are public then."""
        head = self.commit("offer", "plain offer")
        self.w.git("bob", "push", "-q", self.w.url(self.secret, "bob", "http"), "offer", cwd=self.here)
        # Only our own API can say that this is wanted.
        self.ours("POST", "repos/bob/open/pulls", {"title": "plain offer", "head": f"{WORD}-org:offer", "base": "main", "share_head": True})
        return head

    def commit(self, branch, text):
        g = lambda *words: self.w.git(None, *words, cwd=self.here).stdout.strip()
        g("checkout", "-q", "-B", branch, "main")
        (self.here / f"{branch}.txt").write_text(text + "\n")
        g("add", "-A")
        g("commit", "-q", "-m", text)
        head = g("rev-parse", "HEAD")
        g("checkout", "-q", "main")
        return head

    def fill(self, repo, word):
        """One of everything, with `word` in every text."""
        w, r = self.w, f"repos/{repo}"
        label = w.ask("bob", "POST", f"{r}/labels", {"name": f"{word}-label", "color": "#aa0000", "description": f"{word} label"}, 201)["id"]
        milestone = w.ask("bob", "POST", f"{r}/milestones", {"title": f"{word} milestone", "description": f"{word} text"}, 201)["id"]
        about = {"body": f"{word} body", "labels": [label], "milestone": milestone, "assignees": ["bob"]}
        issue = w.ask("bob", "POST", f"{r}/issues", {"title": f"{word} issue", **about}, 201)["number"]
        w.ask("bob", "POST", f"{r}/issues/{issue}/comments", {"body": f"{word} comment"}, 201)
        head = self.commit(f"{word}-topic", f"{word} commit")
        w.git("bob", "push", "-q", w.url(repo, "bob", "http"), f"{word}-topic", cwd=self.here)
        pull = w.ask("bob", "POST", f"{r}/pulls", {"title": f"{word} merge request", "head": f"{word}-topic", "base": "main", **about}, 201)["number"]
        w.ask("bob", "POST", f"{r}/statuses/{head}", {"state": "success", "context": f"{word}/check", "description": f"{word} passed", "target_url": f"https://{word}.example/1"}, 201)
        w.ask("bob", "POST", f"{r}/pulls/{pull}/reviews", {"event": "COMMENT", "body": f"{word} review", "comments": [{"path": f"{word}-topic.txt", "new_position": 1, "body": f"{word} line"}]})
        w.ask("bob", "POST", f"{r}/branch_protections", {"rule_name": f"{word}-rule", "enable_status_check": True, "status_check_contexts": [f"{word}/check"]}, 201)
        w.ask("bob", "POST", f"{r}/hooks", {"type": "forgejo", "active": True, "events": ["push", "issues", "pull_request", "fork", "issue_comment"],
                                           "config": {"url": f"http://127.0.0.1:9/{word}", "content_type": "json", "secret": f"{word}-secret"}}, 201)
        self.ours("POST", f"{r}/board/columns", {"name": f"{word} column"})
        self.ours("PUT", f"{r}/board/cards/{issue}", {"column": -1})
        return issue, pull

    def ours(self, method, path, body):
        status, text, _ = self.w.raw(method, "/api/blood-source/v1/" + path, json.dumps(body), Authorization="token " + self.w.tokens["bob"])
        assert status < 300, (path, status, text)

    def all_ids(self):
        """Numbers of things of both repositories: those of the private one are also asked for below the public one."""
        q, p = self.w.query, "(SELECT id FROM repositories)"
        ids = lambda text: [str(i) for (i,) in q(text)]
        some = {
            "repositories": ids(f"SELECT id FROM repositories WHERE id IN {p}"), "labels": ids(f"SELECT id FROM labels"),
            "milestones": ids(f"SELECT id FROM milestones WHERE repository_id IN {p}"), "issues": ids(f"SELECT id FROM issues WHERE repository_id IN {p}"),
            "comments": ids(f"SELECT t.id FROM timeline t JOIN issues i ON i.id = t.issue_id WHERE i.repository_id IN {p}"),
            "hooks": ids(f"SELECT id FROM webhooks WHERE repository_id IN {p}"),
        }
        assert all(some.values()), some
        return sorted({i for group in some.values() for i in group}, key=int)

    def ask(self, who, path):
        status, text, headers = self.w.raw("GET", path, **({"Authorization": "token " + self.w.tokens[who]} if who else {}))
        return status, text.decode(errors="replace"), "\n".join(f"{k}: {v}" for k, v in headers.items())


def nothing_private_is_told(top):
    town = Town(top)
    try:
        town.offer()
        ids = town.all_ids()
        heads = [target for (target,) in town.w.query(f"SELECT DISTINCT target FROM refs WHERE repository_id IN (SELECT id FROM repositories WHERE name LIKE '{WORD}%') AND name <> 'refs/heads/main'")]
        words = {
            "index": ["1", "2", "3", "4"], "number": ["1", "2", "3"], "username": ["bob", "carol", f"{WORD}-org"], "collaborator": ["bob"], "kind": ["branch", "commit"], "section": ["repos", "general", "hooks", "people", "issues"],
            "sha": [*heads, "main"], "ref": [*heads, "main", "heads/main"], "branch": ["main"], "head": ["main", f"{WORD}-topic"], "filepath": ["file"], "rest": ["main", *heads], "range": [f"main...{h}" for h in heads],
            "basehead": [f"main...bob:{WORD}-topic", *(f"main...{h}" for h in heads)], "archive": [f"{h}.zip" for h in heads], "uuid": [u for (u,) in town.w.query("SELECT uuid FROM webhook_deliveries")],
            "column": ["-1", "-2", *ids], "column_id": ["-1", *ids], "what": ["labels", "comments", "timeline"], "assignee": ["bob"],
            "task": ["git_gc_repos"], "tag": ["none"], "name": ["plain-rule"], "token": ["1"], "file": ["1"], "workflow_id": ["1"],
        }
        more = ["", f"?q={WORD}&state=all&type=all&limit=50", "?state=all&limit=50"]
        asked = []
        for route in routes():
            places = [{"owner": "bob", "repo": "open", "org": f"{WORD}-org"}]
            if "{repo}" in route:
                places.append({"owner": f"{WORD}-org", "repo": f"{WORD}-vault"})
            for place in places:
                paths = [route]
                for name in dict.fromkeys(re.findall(r"\{(\w+)\}", route)):
                    values = [place[name]] if name in place else words.get(name, ids)
                    paths = [p.replace("{" + name + "}", urllib.parse.quote(v, safe="./" if name in ("rest", "range", "filepath") else ".")) for p in paths for v in values]
                asked += [(who, route, p + m) for p in paths for m in (more if len(paths) < 40 else [""]) for who in (None, "carol")]
        assert len(asked) > 5000, len(asked)
        # The other half of the check: the words can be found by whoever may see them.
        for path in (f"/api/v1/repos/{town.secret}/issues", "/api/v1/repos/search?q=" + WORD, "/api/blood-source/v1/page/issues?state=all", "/api/v1/repos/issues/search?state=all"):
            assert WORD in town.ask("bob", path)[1], path
        told, seen, fruitful = [], {}, set()

        def look(one):
            who, route, path = one
            status, text, headers = town.ask(who, path)
            # What somebody asks for may come back, so that is no news.
            for said in {urllib.parse.unquote(path), path}:
                headers = headers.replace(said, "")
                text = text.replace(said, "")
            if "?q=" in path:
                text = text.replace(f'"{WORD}"', "")
            seen[status] = seen.get(status, 0) + 1
            if status < 400 and len(text) > 3:
                fruitful.add(route)
            if WORD in (text + headers).lower() or status >= 500:
                told.append(f"{who} {path}: {status} {[text[max(0, m.start() - 80):m.end() + 60] for m in re.finditer(WORD, text)][:2] or headers[:300]}")

        with ThreadPoolExecutor(12) as pool:
            list(pool.map(look, asked))
        assert not told, f"{len(told)} answers of {len(asked)}:\n" + "\n".join(sorted(told)[:40])
        assert len(fruitful) > 80, f"only {len(fruitful)} addresses said anything, so this shows little"
        return f"{len(asked)} answers, {len(fruitful)} addresses with something to say, {seen.get(200, 0)} of them 200"
    finally:
        town.w.close()


def tables(data):
    """Every row that is not about what the server did by itself."""
    db = sqlite3.connect(f"file:{data}/blood-source.db", uri=True)
    try:
        names = [n for (n,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' AND name NOT LIKE '%fts%'")]
        own = {"tasks", "schedules", "event_consumers", "maintenance", "sign_in_failures", "webhook_deliveries", "tokens", "sessions", "purges"}
        return {n: sorted(map(repr, db.execute(f'SELECT * FROM "{n}"'))) for n in names if n not in own}
    finally:
        db.close()


def command(*words, code=0):
    r = subprocess.run([str(accounts.BINARY), *map(str, words)], capture_output=True, encoding="utf-8", timeout=120, env={})
    assert r.returncode == code, (words, r.returncode, r.stdout[-2000:], r.stderr[-2000:])
    return r.stdout


PAGES = [f"/api/v1/repos/{{repo}}/{p}" for p in (
    "", "issues?state=all&type=all", "issues/1/comments", "issues/1/timeline", "pulls?state=all", "pulls/2/reviews", "pulls/2/files", "labels", "milestones", "branch_protections", "hooks", "projects",
)] + [f"/api/blood-source/v1/repos/{{repo}}/{p}" for p in ("board", "pulls/2/conversations", "issues/1/brief", "pulls/2/brief")]


def answers(town):
    # Maintenance measures repositories whenever it comes to that.
    lasting = lambda text: re.sub(r'"size":\d+', '"size":0', re.sub(r"127\.0\.0\.1:\d+", "HERE", text))
    found = {}
    for repo in ("bob/open", town.secret):
        for path in PAGES:
            path = path.format(repo=repo).rstrip("/")
            status, text, _ = town.ask("bob", path)
            assert status == 200, (path, status, text)
            found[path] = lasting(text)
    return found


def a_backup_holds_everything(top):
    town = Town(top)
    w = town.w
    try:
        stop, ready, told = threading.Event(), threading.Event(), []

        def write():
            while not stop.is_set():
                told.append(w.ask("bob", "POST", "repos/bob/open/issues", {"title": f"busy {len(told)}"}, 201)["number"])
                ready.set()

        (top / "busy").mkdir()
        (top / "quiet").mkdir()
        with ThreadPoolExecutor(1) as pool:
            writer = pool.submit(write)
            try:
                assert ready.wait(30), "no issue was acknowledged before the backup"
                before = len(told)
                command("backup", top / "busy", "--data", w.data)
            finally:
                stop.set()
                writer.result()
        [busy] = [p for p in (top / "busy").iterdir() if p.is_dir()]
        command("backup", "verify", busy)
        command("restore", busy, "--data", top / "early")
        rows = tables(top / "early")["issues"]
        assert all(any(f"busy {n}'" in row for row in rows) for n in range(before)), "an issue from before the backup is not in it"
        command("doctor", "--data", top / "early", "--json")

        w.server.stop()
        was = tables(w.data)
        command("backup", top / "quiet", "--data", w.data)
        [quiet] = [p for p in (top / "quiet").iterdir() if p.is_dir()]
        # What the server says before, and what the restored one says.
        w.start()
        then = answers(town)
        w.server.stop()
        shutil.rmtree(w.data)
        command("restore", quiet, "--data", w.data)
        there = tables(w.data)
        for name, rows in was.items():
            assert there[name] == rows, f"{name} differs: {len(rows)} rows, and {len(there[name])}"
        w.start()
        now = answers(town)
        for path, text in then.items():
            at = next((n for n, (a, b) in enumerate(zip(text, now[path])) if a != b), 0)
            assert now[path] == text, (path, text[max(0, at - 100):at + 300], now[path][max(0, at - 100):at + 300])
        # Merging needs the objects, the refs and the settings.
        for repo, word in (("bob/open", "plain"), (town.secret, WORD)):
            [(repository,)] = w.query("SELECT id FROM repositories WHERE name = ?", repo.split("/")[1])
            w.ask("bob", "POST", f"repos/{repo}/pulls/2/merge", {"Do": "merge"}, 200)
            w.check(repository)
            w.pulls(repository)
        # The secret of a webhook can still be read, or else nothing would be sent.
        assert w.query("SELECT count(*) FROM webhooks WHERE secret IS NOT NULL") == [(2,)]
        w.server.stop()
        command("doctor", "--data", w.data, "--json")
        return f"{len(was)} tables with {sum(map(len, was.values()))} rows, and {len(then)} answers are the same"
    finally:
        w.close()


def an_older_database_is_updated(top):
    w = World(top, people=("ada", "bob", "carol"), ssh=False)
    try:
        w.start()
        here = w.make("here", commits=3)
        numbers = []
        for name in ("one", "two"):
            numbers.append(w.create(name)["id"])
            w.git("bob", "push", "-q", w.url(f"bob/{name}", "bob", "http"), "main", cwd=here)
        w.server.stop()
        db = sqlite3.connect(w.data / "blood-source.db")
        with db:
            older.go_back(db, BEFORE_ISSUES)
        db.close()
        old = tables(w.data)
        w.start()
        assert (w.data / "snapshots").is_dir() or any("snapshot" in str(p) for p in w.data.rglob("*")), "there is no copy from before the update"
        kept = tables(w.data)
        for name in ("accounts", "refs", "events", "ref_changes"):
            assert len(kept[name]) >= len(old[name]), name
        for number, name in zip(numbers, ("one", "two")):
            assert w.ask("bob", "GET", f"repos/bob/{name}")["has_issues"]
            assert w.ask("bob", "POST", f"repos/bob/{name}/issues", {"title": "first"}, 201)["number"] == 1
            w.git(None, "checkout", "-q", "-B", f"topic-{name}", "main", cwd=here)
            w.commit(here, f"for {name}")
            w.git("bob", "push", "-q", w.url(f"bob/{name}", "bob", "http"), f"topic-{name}", cwd=here)
            assert w.ask("bob", "POST", f"repos/bob/{name}/pulls", {"title": "second", "head": f"topic-{name}", "base": "main", "body": "closes #1"}, 201)["number"] == 2
            w.ask("bob", "POST", f"repos/bob/{name}/pulls/2/merge", {"Do": "squash"}, 200)
            end = time.monotonic() + 20
            while w.ask("bob", "GET", f"repos/bob/{name}/issues/1")["state"] != "closed":
                assert time.monotonic() < end, "the merge closed nothing"
                time.sleep(0.1)
            w.check(number)
        w.server.stop()
        command("doctor", "--data", w.data, "--json")
        return "with its repositories"
    finally:
        w.close()


def merge_requests_of_the_version_before_go_on(top):
    """What was open before rights were asked for again at the moment when they matter works as it did, except where they are missing."""
    w = World(top, people=("ada", "bob", "carol", "dave"), ssh=False, config='[webhooks]\nallowed_hosts = "127.0.0.1"\n', binary=OLDER)
    one = "repos/bob/tool"
    try:
        w.start()
        here = w.make("here")
        number = w.create("tool", private=False)["id"]
        w.git("bob", "push", "-q", w.url("bob/tool", "bob", "http"), "main", "main:stable", cwd=here)
        w.ask("bob", "PUT", f"{one}/collaborators/dave", {"permission": "write"}, 204)
        w.ask("bob", "PUT", f"{one}/collaborators/carol", {"permission": "admin"}, 204)
        hook = w.ask("carol", "POST", f"{one}/hooks", {"type": "forgejo", "config": {"url": "http://127.0.0.1:9/", "content_type": "json"}, "events": ["push"], "active": True}, 201)["id"]
        w.ask("carol", "POST", f"{one}/forks", {"name": "fork"}, 202)
        w.ask("bob", "POST", f"{one}/branch_protections", {"rule_name": "main", "enable_push": True, "required_approvals": 1, "apply_to_admins": True}, 201)

        def write(branch, repo="bob/tool", who="bob"):
            w.git(None, "checkout", "-q", "-B", branch, "main", cwd=here)
            (here / branch).write_text(f"{branch}\n")
            w.git(None, "add", "-A", cwd=here)
            w.git(None, "commit", "-q", "-m", branch, cwd=here)
            w.git(who, "push", "-q", w.url(repo, who, "http"), branch, cwd=here)
            return w.git(None, "rev-parse", "HEAD", cwd=here).stdout.strip()

        heads = [write("approved"), write("elsewhere"), write("waits"), write("forked", "carol/fork", "carol")]
        for branch, base, who in (("approved", "main", "bob"), ("elsewhere", "stable", "bob"), ("waits", "stable", "bob"), ("carol/fork:forked", "stable", "carol")):
            w.ask(who, "POST", f"{one}/pulls", {"title": branch, "base": base, "head": branch}, 201)
        for n in (1, 2):
            w.ask("dave", "POST", f"{one}/pulls/{n}/reviews", {"event": "APPROVED", "body": "ok"}, 200)
        w.ask("bob", "PATCH", f"{one}/pulls/2", {"base": "main"}, 201)
        w.ask("bob", "POST", f"{one}/statuses/{heads[2]}", {"context": "test", "state": "pending"}, 201)
        w.ask("dave", "POST", f"{one}/pulls/3/merge", {"Do": "merge", "merge_when_checks_succeed": True}, 201)
        w.ask("carol", "PATCH", "repos/carol/fork", {"private": True}, 200)
        w.ask("bob", "PUT", f"{one}/collaborators/carol", {"permission": "read"}, 204)
        for n in range(1, 5):
            w.ask("bob", "GET", f"{one}/pulls/{n}")
        w.server.stop()
        db = sqlite3.connect(w.data / "blood-source.db")
        with db:
            if not OLDER:
                older.go_back(db, BEFORE_RIGHTS)
            # So the version before left it.
            db.execute("UPDATE reviews SET is_stale = 0")
            db.execute("UPDATE webhooks SET is_active = 1")
        db.close()
        old = tables(w.data)
        w.binary = None
        w.start()
        kept = tables(w.data)
        for name, rows in old.items():
            assert name in kept and len(kept[name]) >= len(rows), name
        for n, head in enumerate(heads, 1):
            now = w.ask("bob", "GET", f"{one}/pulls/{n}")
            assert (now["state"], now["mergeable"], now["head"]["sha"]) == ("open", True, head), (n, now)
        # An approval counts where it was given for. The order stands, with its token or without one.
        assert [r["stale"] for n in (1, 2) for r in w.ask("bob", "GET", f"{one}/pulls/{n}/reviews")] == [False, True]
        assert w.ask("bob", "POST", f"{one}/pulls/2/merge", {"Do": "merge"}, 405)["code"] == "approvals-missing"
        w.ask("bob", "POST", f"{one}/pulls/1/merge", {"Do": "merge"}, 200)
        w.ask("bob", "POST", f"{one}/statuses/{heads[2]}", {"context": "test", "state": "success"}, 201)
        end = time.monotonic() + 20
        while not w.ask("bob", "GET", f"{one}/pulls/3")["merged"]:
            assert time.monotonic() < end, "what was asked for before the update did not merge"
            time.sleep(0.1)
        # Nobody agreed to more of the private fork, and what is there can be merged.
        w.git(None, "checkout", "-q", "forked", cwd=here)
        more = w.commit(here, "more")
        w.git("carol", "push", "-q", w.url("carol/fork", "carol", "http"), "forked", cwd=here)
        assert w.ask("bob", "GET", f"{one}/pulls/4")["head"]["sha"] == heads[3] != more
        w.ask("bob", "POST", f"{one}/pulls/4/merge", {"Do": "merge"}, 200)
        end = time.monotonic() + 20
        while w.query("SELECT is_active, off_because FROM webhooks WHERE id = ?", hook) != [(0, "maker")]:
            assert time.monotonic() < end, "a webhook of somebody without rights goes on"
            time.sleep(0.1)
        w.check(number)
        w.server.stop()
        command("doctor", "--data", w.data, "--json")
        return "made by the older program" if OLDER else "of an older layout"
    finally:
        w.close()


TESTS = [nothing_private_is_told, a_backup_holds_everything, an_older_database_is_updated, merge_requests_of_the_version_before_go_on]


def run(test):
    top = Path(tempfile.mkdtemp(prefix=f"bs-whole-{test.__name__[:12]}-"))
    begin = time.monotonic()
    try:
        said, good = test(top), True
        shutil.rmtree(top, ignore_errors=True)
    except Exception:  # noqa: BLE001
        said, good = traceback.format_exc() + f"\nIts data is in {top}", False
    return test.__name__, good, said, time.monotonic() - begin


def main():
    names = sys.argv[1:]
    if names and Path(names[0]).exists():
        accounts.BINARY = Path(names.pop(0)).resolve()
    tests = [t for t in TESTS if not names or any(n in t.__name__ for n in names)]
    with ThreadPoolExecutor(3) as pool:
        results = list(pool.map(run, tests))
    for name, good, said, seconds in results:
        print(f"{'ok    ' if good else 'FAILED'} {name} ({seconds:.1f} s) {said or ''}")
    return 0 if all(r[1] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
