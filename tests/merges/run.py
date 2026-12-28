#!/usr/bin/env python3
"""Merge requests with the real program and the real git, over HTTP and SSH: tests/merges/run.py [binary] [name...]

Every way of merging, in both object formats, compared with what git itself makes of the same branches;
conflicts, races, forks, what strangers learn, merging automatically, and what a `kill -9` leaves.
Without a name also torment.py, which kills the server hundreds of times while it merges, and full_disk.py,
which fills its disk.

    tests/merges/run.py [binary] [name...]    the tests whose name contains one of the names
"""

import concurrent.futures
import http.client
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from ages import trust_the_clock  # noqa: E402
from git.world import FORMATS, SSHD, WAYS, World  # noqa: E402
from programs import write_program  # noqa: E402

SIDE_BY_SIDE = 4
METHODS = ("merge", "rebase", "rebase-merge", "squash", "fast-forward-only")


class Place:
    """A repository on the server, and a clone of it in which git does the same."""

    def __init__(self, w, name, format="sha1", who="bob", private=False):
        self.w, self.who, self.name, self.path = w, who, name, f"repos/{who}/{name}"
        self.id = w.create(name, who, private=private, object_format_name=format)["id"]
        self.here = w.make(f"work-{who}-{name}", format=format)
        self.write("main", {"a.txt": lines(9), "b.txt": "b\n"}, start=None)
        w.git(who, "push", "-q", self.url(), "main", cwd=self.here)

    def url(self, who=None, way="http"):
        return self.w.url(f"{self.who}/{self.name}", who or self.who, way)

    def git(self, *words, **more):
        return self.w.git(None, *words, cwd=self.here, **more).stdout.strip()

    def write(self, branch, files, start="main", message=None, author="Zoë", push=False):
        """A commit on `branch`, which begins at `start` if that is given."""
        if start:
            self.git("checkout", "-q", "-B", branch, start)
        else:
            self.git("checkout", "-q", branch)
        for name, text in files.items():
            if text is None:
                (self.here / name).unlink()
            else:
                (self.here / name).write_text(text)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message or f"change {' '.join(files)}", GIT_AUTHOR_NAME=author, GIT_AUTHOR_EMAIL=f"{author.encode().hex()}@example.org",
                 GIT_AUTHOR_DATE=f"{1700000000 + len(files)} +0130")
        if push:
            self.push(branch)
        return self.git("rev-parse", "HEAD")

    def push(self, *branches, who=None, way="http", ok=True):
        return self.w.git(who or self.who, "push", "-q", "--force", self.url(who, way), *branches, cwd=self.here, ok=ok)

    def ask(self, method, path, body=None, want=None, who=None):
        return self.w.ask(who or self.who, method, f"{self.path}/{path}", body, want)

    def open(self, head, base="main", want=201, who=None, **more):
        return self.ask("POST", "pulls", {"title": f"Merge {head}", "base": base, "head": head, **more}, want, who)

    def pull(self, number, who=None):
        return self.ask("GET", f"pulls/{number}", who=who)

    def merge(self, number, method="merge", want=200, who=None, **more):
        return self.ask("POST", f"pulls/{number}/merge", {"Do": method, **more}, want, who)

    def tip(self, branch="main"):
        """What a client gets, and brings it into the clone."""
        self.w.git(self.who, "fetch", "-q", self.url(), f"+refs/heads/{branch}:refs/remotes/there/{branch}", cwd=self.here)
        return self.git("rev-parse", f"refs/remotes/there/{branch}")

    def timeline(self, number):
        rows = self.w.query("""SELECT t.kind, a.name, t.detail FROM timeline t JOIN issues i ON i.id = t.issue_id LEFT JOIN accounts a ON a.id = t.actor_id
                               WHERE i.repository_id = ? AND i.number = ? ORDER BY t.id""", self.id, number)
        return [(kind, who, json.loads(detail)) for kind, who, detail in rows]

    def kinds(self, number):
        return [kind for kind, _, _ in self.timeline(number)]

    def events(self, start="merge."):
        rows = self.w.query("SELECT kind, detail FROM events WHERE repository_id = ? AND kind LIKE ? ORDER BY id", self.id, start + "%")
        return [(kind, json.loads(detail)) for kind, detail in rows]

    def settings(self, **values):
        names = {
            "ignore_blanks": "ignore_whitespace_conflicts", "allow_update_rebase": "allow_rebase_update", "allow_by_hand": "allow_manual_merge",
            "find_merged_by_hand": "autodetect_manual_merge", "has_merge_requests": "has_pull_requests",
        }
        self.w.ask(self.who, "PATCH", self.path, {names[name]: bool(value) for name, value in values.items()})

    def check(self):
        self.w.check(self.id)
        assert self.w.query("SELECT count(*) FROM merge_intents") == [(0,)]
        return self.w.pulls(self.id)


def lines(n, **changed):
    """`n` lines, some of them other ones: lines(9, l3="x")."""
    return "".join(changed.get(f"l{i}", f"line {i}") + "\n" for i in range(1, n + 1))


def wait(what, seconds=60):
    end = time.monotonic() + seconds
    while not (found := what()):
        assert time.monotonic() < end, "it did not happen in time"
        time.sleep(0.05)
    return found


def followed(w):
    """Whether the thread has done what all events so far ask for."""
    return w.query("SELECT (SELECT max(id) FROM events) <= (SELECT position FROM event_consumers WHERE name = 'merges')") == [(1,)]


def execute(w, text, *values):
    import sqlite3
    db = sqlite3.connect(w.data / "blood-source.db", timeout=20)
    try:
        with db:
            return db.execute(text, values).lastrowid
    finally:
        db.close()


def make_fork(w, place, who, name="fork", private=False):
    """A fork as the part for forks will make it: a repository with the same commits, and the link."""
    fork = Place.__new__(Place)
    fork.w, fork.who, fork.name, fork.path = w, who, name, f"repos/{who}/{name}"
    fork.id = w.create(name, who, private=private, object_format_name=w.query("SELECT object_format FROM repositories WHERE id = ?", place.id)[0][0])["id"]
    fork.here = w.work / f"work-{who}-{name}"
    w.git(None, "clone", "-q", place.here, fork.here)
    fork.git("checkout", "-q", "main")
    fork.push("main")
    execute(w, "UPDATE repositories SET fork_of = ? WHERE id = ?", place.id, fork.id)
    return fork


# What git makes of it


def every_method(w, format):
    """The files, parents, authors, dates and messages are those that git makes itself."""
    p = Place(w, "ways", format)
    # The base moves on, so that nothing can be fast-forwarded, except where it has to be.
    for n, method in enumerate(METHODS, 1):
        start = p.tip()
        p.git("checkout", "-q", "-B", "main", start)
        branch = f"topic/{method}"
        p.write(branch, {f"new-{n}.txt": "1\n"}, message=f"First of {method}\n\nA body.", author="Zoë")
        p.write(branch, {f"new-{n}.txt": "2\n", "a.txt": (p.here / "a.txt").read_text().replace("line 2\n", f"line 2 {method}\n").replace("line 2 x", "x")},
                start=None, message=f"Second of {method}", author="Ann")
        if method != "fast-forward-only":
            p.write("main", {f"base-{n}.txt": "base\n"}, start=None, push=True)
        p.push(branch)
        made = p.open(branch, body="What it is for")
        assert made["number"] == n and made["mergeable"] and not made["merged"] and made["state"] == "open", made
        assert (made["changed_files"], made["additions"], made["deletions"]) == (2, 2, 1) or method != "merge", made
        head, base = p.git("rev-parse", branch), p.git("rev-parse", "main")
        assert made["head"]["sha"] == head and made["base"]["sha"] == base and made["merge_base"] == start
        # What git itself makes, in the clone.
        p.git("checkout", "-q", "-B", "ours", "main")
        if method in ("rebase", "rebase-merge"):
            p.git("checkout", "-q", "-B", "moved", branch)
            p.git("rebase", "-q", "main")
            p.git("checkout", "-q", "ours")
            p.git("merge", "-q", *(["--ff-only"] if method == "rebase" else ["--no-ff", "-m", "x"]), "moved")
        elif method == "squash":
            p.git("merge", "-q", "--squash", branch)
            p.git("commit", "-q", "-m", "x")
        else:
            p.git("merge", "-q", *(["--ff-only"] if method == "fast-forward-only" else ["--no-ff", "-m", "x"]), branch)
        p.merge(n, method, head_commit_id=head)
        tip = p.tip()
        assert p.git("rev-parse", tip + "^{tree}") == p.git("rev-parse", "ours^{tree}"), f"{method} makes other files than git"
        shape = lambda c: p.git("log", "--topo-order", "--format=%T %an %ae %ad %s", "--no-merges", f"{base}..{c}").splitlines()
        if method == "squash":
            assert p.git("rev-list", "--parents", "-1", tip).split()[1:] == [base]
            assert p.git("log", "-1", "--format=%an|%cn|%s", tip) == f"Zoë|bob|Merge {branch} (!{n})"
            text = p.git("log", "-1", "--format=%b", tip)
            assert text.startswith(f"* First of {method}\n* Second of {method}\n\nCo-authored-by: Ann <"), text
        else:
            assert shape(tip) == shape("ours") and len(shape(tip)) == 2, method
        if method in ("merge", "rebase-merge"):
            parents = p.git("rev-list", "--parents", "-1", tip).split()[1:]
            assert parents[0] == base and (parents[1] == head) == (method == "merge") and len(parents) == 2
            assert p.git("log", "-1", "--format=%an|%cn|%B", tip) == f"bob|bob|Merge !{n}: Merge {branch}\n\nMerge-request: bob/ways!{n}"
        if method == "fast-forward-only":
            assert tip == head
        now = p.pull(n)
        assert now["merged"] and now["state"] == "closed" and now["merge_commit_sha"] == tip and now["merged_by"]["login"] == "bob" and now["merged_at"] and now["closed_at"]
        assert not now["mergeable"] and now["head"]["sha"] == head
        assert p.timeline(n) == [("merged", "bob", {"method": method, "commit": tip, "onto": base, "by_hand": False})], p.timeline(n)
        p.ask("GET", f"pulls/{n}/merge", want=204)
        # Once is enough.
        assert p.merge(n, method, want=405)["code"] == "merge-request-merged"
    assert [kind for kind, _ in p.events()] == ["merge.opened", "merge.merged"] * len(METHODS)
    assert p.check().keys() == set(range(1, len(METHODS) + 1))


def what_git_refuses(w, format):
    """Conflicts with their files, histories that cannot be rebased, and a base that went on."""
    p = Place(w, "refuse", format)
    p.write("left", {"a.txt": lines(9, l3="left"), "only.txt": "x\n"})
    p.write("two", {"a.txt": lines(9, l7="two")})
    p.git("merge", "-q", "--no-ff", "-m", "a merge", "left")
    p.push("left", "two")
    assert p.open("left")["mergeable"]
    p.write("main", {"a.txt": lines(9, l3="right"), "b.txt": "c\n"}, start=None, push=True)
    before = p.tip()
    assert not p.pull(1)["mergeable"]
    [(result, conflicts)] = w.query("SELECT checked_result, conflicts FROM merge_requests")
    assert result == "conflict" and json.loads(conflicts) == ["a.txt"]
    for method in ("merge", "squash", "rebase", "rebase-merge"):
        said = p.merge(1, method, want=405)
        assert said["code"] == "merge-conflicts" and said["values"] == {"count": 1}, said
    assert p.merge(1, "fast-forward-only", want=405)["code"] == "not-fast-forward"
    assert p.open("two")["number"] == 2
    assert p.merge(2, "rebase", want=405)["code"] == "rebase-has-merges"
    assert p.merge(1, "octopus", want=422)["code"] == "bad-merge-method"
    assert p.merge(1, "merge", want=409, head_commit_id="1" * len(before))["code"] == "outdated"
    # Only the amount of blanks differs, which counts unless the repository says otherwise.
    p.write("blanks", {"b.txt": "b\n\nmore  blanks\n"}, start="main~1")
    p.write("blanks", {"b.txt": "b\n\nmore blanks\n"}, start=None, push=True)
    assert p.tip() == before
    # The branch gets the change of the base, and then it fits.
    p.git("checkout", "-q", "left")
    p.git("merge", "-q", "-X", "ours", "-m", "solve", "main")
    p.push("left")
    assert p.pull(1)["mergeable"]
    p.merge(1)
    assert w.query("SELECT count(*) FROM pushes WHERE state = 'open'") == [(0,)]
    p.check()


def blanks_can_be_ignored(w, format):
    p = Place(w, "blanks", format)
    p.write("side", {"a.txt": lines(9, l3="line   3", l5="new")})
    p.write("main", {"a.txt": lines(9, l3="line 3 x")}, start=None)
    p.write("main", {"a.txt": lines(9, l3="  line 3")}, start=None)
    p.push("side", "main")
    p.open("side")
    was = p.pull(1)["mergeable"]
    p.settings(ignore_blanks=1)
    wait(lambda: p.pull(1)["mergeable"])
    p.merge(1)
    assert "new\n" in p.git("show", f"{p.tip()}:a.txt")
    assert not was, "git took the blanks for the same already, so this shows nothing"
    p.check()


def blanks_change_during_a_look(w):
    """Whoever looks while the setting changes must not write down what was true before."""
    slow, begun, hold = w.top / "slow-git", w.top / "begun", w.top / "hold"
    write_program(slow, f"""#!/bin/sh
case "$*" in
    *ignore-space*) ;;
    *merge-tree*) touch "{begun}"; while [ -e "{hold}" ]; do sleep 0.02; done ;;
esac
exec git "$@"
""")
    p = Place(w, "blanks")
    p.write("side", {"a.txt": lines(9, l3="line   3", l5="new")})
    p.write("main", {"a.txt": lines(9, l3="  line 3")}, start=None)
    p.push("side", "main")
    p.open("side")
    assert not p.pull(1)["mergeable"]
    w.server.stop()
    with w.config.open("a") as f:
        f.write(f'\n[git]\nprogram = "{slow}"\n')
    w.start()
    hold.touch()
    try:
        p.write("main", {"new.txt": "new\n"}, start=None, push=True)
        wait(begun.exists)
        p.settings(ignore_blanks=1)
        wait(lambda: p.pull(1)["mergeable"])
    finally:
        hold.unlink()
    settled(w)
    assert p.pull(1)["mergeable"], "a look from before the change had the last word"
    p.check()


# Opening and changing


def opening(w):
    p = Place(w, "opening")
    p.write("fix", {"a.txt": lines(9, l1="fix")}, push=True)
    p.write("same", {"x": "x\n"}, push=True)
    p.git("branch", "-f", "nothing", "main")
    p.push("nothing")
    for body, status, code in [
        ({"head": "main"}, 422, "same-branches"), ({"head": "nothing"}, 422, "nothing-to-merge"), ({"head": "no"}, 422, "no-head-branch"),
        ({"head": "fix", "base": "no"}, 422, "no-base-branch"), ({"head": "nobody:fix"}, 422, "not-a-related-fork"), ({"head": "ada:fix"}, 422, "not-a-related-fork"),
        ({"head": "fix", "title": " "}, 422, "title-missing"), ({"head": "fix", "title": "x" * 256}, 422, "bad-text"), ({"head": "fix", "body": "x" * 70_000}, 422, "text-too-long"),
        ({"head": "fix", "labels": [77]}, 422, "no-such-label"), ({"head": "fix", "assignees": ["nobody"]}, 422, "no-such-account"), ({"head": "fix", "milestone": 9}, 422, "no-such-milestone"),
        ({"head": "fix", "reviewers": ["nobody"]}, 422, "bad-reviewer"),
    ]:
        said = p.ask("POST", "pulls", {"title": "x", "base": "main", **body}, status)
        assert said["code"] == code, (body, said)
    assert w.query("SELECT count(*) FROM issues") == [(0,)]
    label = execute(w, "INSERT INTO labels (repository_id, name, color, created_at) VALUES (?, 'bug', 'ff0000', 1)", p.id)
    made = p.open("bob:fix", title="WIP: Fix it", body="Zoë", labels=[label], assignees=["bob"], due_date="2030-01-02T03:04:05Z", allow_maintainer_edit=True)
    assert p.ask("GET", "issues/1")["title"] == "WIP: Fix it", "a draft has the same title among the issues"
    assert made["draft"] and made["title"] == "WIP: Fix it" and not made["mergeable"] and made["body"] == "Zoë"
    assert [x["name"] for x in made["labels"]] == ["bug"] and made["assignee"]["login"] == "bob" and made["due_date"] == "2030-01-02T03:04:05Z" and made["allow_maintainer_edit"]
    assert p.kinds(1) == ["labelled", "assigned", "due"], "as for an issue"
    assert p.open("fix", want=409)["values"] == {"number": 1}
    assert p.merge(1, want=405)["code"] == "merge-draft"
    # Texts, with a version for those who send one.
    version = made["content_version"]
    now = p.ask("PATCH", "pulls/1", {"title": "Fix that", "body": "Now", "content_version": version}, 201)
    assert now["title"] == "Fix that" and not now["draft"] and now["body"] == "Now" and now["content_version"] == version + 1 and now["mergeable"]
    assert p.ask("PATCH", "pulls/1", {"title": "Lost", "state": "closed", "content_version": version}, 409)["code"] == "outdated"
    assert p.pull(1)["title"] == "Fix that" and p.pull(1)["state"] == "open"
    assert w.query("SELECT title, body FROM revisions") == [("Fix it", "Zoë")]
    p.ask("PATCH", "pulls/1", {"unset_due_date": True, "labels": [], "assignees": []}, 201)
    assert [k for k in p.kinds(1)] == ["labelled", "assigned", "due", "renamed", "ready", "unlabelled", "due", "unassigned"]
    # gt sends these with every change. They clear nothing, as at Forgejo and Gitea.
    milestone = p.ask("POST", "milestones", {"title": "1.0"}, 201)["id"]
    p.ask("PATCH", "issues/1", {"milestone": milestone, "assignees": ["bob"]}, 201)
    kept = p.ask("PATCH", "pulls/1", {"title": "", "milestone": 0, "assignee": "", "assignees": None}, 201)
    assert (kept["title"], kept["milestone"]["title"], [a["login"] for a in kept["assignees"]]) == ("Fix that", "1.0", ["bob"]), kept
    p.ask("PATCH", "issues/1", {"milestone": 0}, 201)
    assert p.pull(1)["milestone"] is None
    # Another base.
    p.write("stable", {"s": "s\n"}, push=True)
    assert p.ask("PATCH", "pulls/1", {"base": "no"}, 422)["code"] == "no-base-branch"
    assert p.ask("PATCH", "pulls/1", {"base": "fix"}, 422)["code"] == "same-branches"
    assert p.ask("PATCH", "pulls/1", {"base": "stable"}, 201)["base"]["ref"] == "stable"
    assert p.open("fix")["number"] == 2
    assert p.ask("PATCH", "pulls/1", {"base": "main"}, 409)["code"] == "merge-request-exists"
    # Closing, and opening again.
    assert p.ask("PATCH", "pulls/2", {"state": "closed"}, 201)["state"] == "closed"
    assert p.ask("PATCH", "pulls/1", {"base": "main"}, 201)["base"]["ref"] == "main"
    assert p.ask("PATCH", "pulls/2", {"state": "open"}, 409)["code"] == "merge-request-exists"
    assert p.merge(2, want=405)["code"] == "merge-request-closed"
    p.ask("PATCH", "pulls/1", {"state": "closed"}, 201)
    new = p.write("fix", {"a.txt": lines(9, l1="again")}, start=None, push=True)
    assert p.pull(1)["head"]["sha"] != new, "a closed one follows its branch"
    p.push(":fix")
    gone = p.pull(1)
    assert gone["head"]["ref"] == "refs/pull/1/head"
    back = p.ask("PATCH", "pulls/1", {"state": "open"}, 201)
    assert back["state"] == "open" and back["head"]["sha"] == gone["head"]["sha"] and back["mergeable"], "the commits stay when the branch goes"
    assert p.kinds(1)[-5:] == ["base-changed", "base-changed", "closed", "head-deleted", "reopened"], p.kinds(1)
    w.git("bob", "fetch", "-q", p.url(), "refs/pull/1/head", cwd=p.here)
    p.merge(1)
    assert p.ask("PATCH", "pulls/1", {"state": "open"}, 422)["code"] == "merge-request-merged"
    p.check()


def lists_and_reading(w):
    p = Place(w, "lists")
    for n in range(1, 6):
        p.write(f"b{n}", {f"dir ü/{n}.txt".replace("dir ü/", ""): f"{n}\n", "b.txt": None if n == 2 else f"{n}\n"})
    p.push(*(f"b{n}" for n in range(1, 6)))
    for n in range(1, 6):
        p.open(f"b{n}", who="ada" if n == 3 else None)
    p.ask("PATCH", "pulls/4", {"state": "closed"}, 201)
    numbers = lambda query, who=None: [x["number"] for x in p.ask("GET", f"pulls?{query}", who=who)]
    assert numbers("") == [5, 3, 2, 1] and numbers("state=closed") == [4] and numbers("state=all") == [5, 4, 3, 2, 1]
    assert numbers("sort=oldest&limit=2&page=2") == [3, 5] and numbers("poster=ada") == [3] and numbers("poster=nobody") == []
    assert numbers("head=b2") == [2] and numbers("head=bob:b2") == [2] and numbers("head=nobody:b2") == [] and numbers("base=main") == numbers("base_branch=main") == [5, 3, 2, 1]
    assert numbers("base=other") == [] and numbers("labels=1,2") == [] and numbers("milestone=7") == [] and p.ask("GET", "pulls/pinned") == []
    status, _, headers = w.raw("GET", f"/api/v1/{p.path}/pulls?limit=2", Authorization="token " + w.tokens["bob"])
    assert status == 200 and headers["X-Total-Count"] == "4" and 'rel="next"' in headers["Link"]
    assert p.ask("GET", "pulls/main/b2")["number"] == 2 and p.ask("GET", "pulls/main/no", want=404)["code"] == "not-found"
    p.write("b1", {"b.txt": "again\n"}, start=None, push=True)
    assert [c["commit"]["message"].strip() for c in p.ask("GET", "pulls/1/commits")] == ["change b.txt", "change 1.txt b.txt"]
    files = {f["filename"]: f for f in p.ask("GET", "pulls/2/files")}
    assert {n: f["status"] for n, f in files.items()} == {"2.txt": "added", "b.txt": "deleted"} and files["2.txt"]["changes"] == 1
    assert w.raw("GET", urllib.parse.urlparse(files["2.txt"]["raw_url"]).path)[1] == b"2\n"
    base = p.git("merge-base", "main", "b2")
    text = lambda end: w.raw("GET", f"/api/v1/{p.path}/pulls/2.{end}")[1].decode()
    assert text("diff").splitlines()[1:] and text("patch").startswith("From ")
    p.git("checkout", "-q", "-B", "applied", base)
    w.git(None, "am", "-q", cwd=p.here, stdin=text("patch"))
    assert p.git("rev-parse", "HEAD^{tree}") == p.git("rev-parse", "b2^{tree}")
    p.git("checkout", "-q", "-B", "applied", base)
    w.git(None, "apply", "--index", cwd=p.here, stdin=text("diff"))
    assert p.git("write-tree") == p.git("rev-parse", "b2^{tree}")
    for bad in ("0", "99", "x", "99999999999999999999", "2.zip"):
        p.ask("GET", f"pulls/{bad}", want=404)
    # Real git gets the head, and sees no refs of the server.
    for way in WAYS:
        there = w.git("ada", "ls-remote", p.url("ada", way)).stdout
        assert f"{p.git('rev-parse', 'b2')}\trefs/pull/2/head" in there and "blood-source" not in there
        w.git("ada", "fetch", "-q", p.url("ada", way), "refs/pull/2/head", cwd=p.here)
        assert p.git("rev-parse", "FETCH_HEAD") == p.git("rev-parse", "b2")
        r = p.push("b1:refs/pull/2/head", way=way, ok=False)
        assert "Only the server itself changes" in r.stderr, r.stderr
    p.check()


def following(w):
    """The thread brings a merge request up to date without anybody looking at it."""
    p = Place(w, "follow")
    first = p.write("fix", {"a.txt": lines(9, l1="1")}, push=True)
    p.open("fix")
    second = p.write("fix", {"a.txt": lines(9, l1="2")}, start=None, push=True)
    entry = wait(lambda: p.timeline(1))
    assert entry == [("pushed", "bob", {"old": first, "new": second, "forced": False, "version": 2, "commits": 1})], entry
    third = p.write("fix", {"a.txt": lines(9, l1="3")})
    p.push("fix")
    wait(lambda: len(p.timeline(1)) == 2)
    assert p.timeline(1)[1] == ("pushed", "bob", {"old": second, "new": third, "forced": True, "version": 3, "commits": None})
    p.write("main", {"a.txt": lines(9, l1="other")}, start=None, push=True)
    wait(lambda: w.query("SELECT checked_result FROM merge_requests") == [("conflict",)])
    p.push(":fix")
    wait(lambda: p.kinds(1)[-1] == "head-deleted")
    p.push("fix")
    wait(lambda: p.kinds(1)[-1] == "head-restored")
    # Each head stays, whatever happens to the branch.
    kept = w.git(None, f"--git-dir={w.directory(p.id)}", "for-each-ref", "--format=%(objectname)", "refs/blood-source/heads/1/").stdout.split()
    assert kept == [first, second, third]
    assert [k for k, _ in p.events()] == ["merge.opened", "merge.pushed", "merge.pushed"]
    wait(lambda: followed(w))
    p.check()


def branches(w):
    """Updating, deleting and restoring the branch."""
    p = Place(w, "branch")
    p.write("fix", {"a.txt": lines(9, l1="fix")}, push=True)
    p.write("fix2", {"b.txt": "fix2\n"}, push=True)
    p.write("main", {"c": "c\n"}, start=None, push=True)
    p.open("fix")
    p.open("fix2")
    p.ask("POST", "pulls/1/update", want=200)
    tip = p.tip("fix")
    assert p.git("rev-list", "--parents", "-1", tip).split()[1:] == [p.git("rev-parse", "fix"), p.git("rev-parse", "main")]
    assert p.git("log", "-1", "--format=%an %s", tip) == "bob Merge branch 'main' into fix"
    assert p.pull(1)["head"]["sha"] == tip
    p.ask("POST", "pulls/1/update", want=200)
    assert p.tip("fix") == tip, "there was nothing to bring"
    p.ask("POST", "pulls/2/update?style=rebase", want=200)
    assert p.git("rev-parse", p.tip("fix2") + "~") == p.git("rev-parse", "main")
    assert p.ask("POST", "pulls/2/update?style=no", want=422)["code"] == "bad-field"
    p.settings(allow_update_rebase=0)
    assert p.ask("POST", "pulls/2/update?style=rebase", want=403)["code"] == "merge-method-off"
    p.merge(1, delete_branch_after_merge=True)
    assert "refs/heads/fix" not in w.refs(p.id) and p.kinds(1) == ["pushed", "merged", "head-deleted"]
    own = f"/api/blood-source/v1/{p.path}/pulls/1/branch"
    send = lambda method: w.raw(method, own, Authorization="token " + w.tokens["bob"])[0]
    assert send("DELETE") == 409 and send("POST") == 204 and w.refs(p.id)["refs/heads/fix"] == tip and send("POST") == 409
    assert p.kinds(1)[-1] == "head-restored" and send("DELETE") == 204
    # Another branch of the same name is not that branch.
    p.write("fix", {"z": "z\n"}, push=True)
    assert p.pull(1)["head"]["ref"] == "refs/pull/1/head" and send("DELETE") == 409
    # What another one needs stays.
    p.write("low", {"low": "1\n"}, push=True)
    p.write("high", {"high": "1\n"}, start="low", push=True)
    low, high = p.open("low")["number"], p.open("high", base="low")["number"]
    p.merge(low, delete_branch_after_merge=True)
    assert "refs/heads/low" in w.refs(p.id) and p.pull(high)["state"] == "open"
    p.check()


def merged_by_hand(w):
    p = Place(w, "hand")
    p.write("fix", {"a.txt": lines(9, l1="fix")}, push=True)
    p.open("fix")
    p.git("checkout", "-q", "main")
    p.git("merge", "-q", "--no-ff", "-m", "by hand", "fix")
    merged = p.git("rev-parse", "HEAD")
    assert p.merge(1, "manually-merged", want=405, MergeCommitID=merged)["code"] == "merge-method-off"
    p.settings(allow_by_hand=1)
    assert p.merge(1, "manually-merged", want=405, MergeCommitID="1" * 40)["code"] == "not-in-base"
    p.push("main")
    wait(lambda: w.query("SELECT checked_result FROM merge_requests") == [("nothing",)])
    assert p.pull(1)["state"] == "open" and p.merge(1, want=405)["code"] == "nothing-to-merge"
    p.merge(1, "manually-merged", MergeCommitID=merged)
    assert p.timeline(1) == [("merged", "bob", {"method": "manually-merged", "commit": merged, "onto": None, "by_hand": True})]
    # Found by the server, which names the commit that did it and not the last one.
    p.settings(find_merged_by_hand=1)
    p.write("fix2", {"b.txt": "fix2\n"}, push=True)
    onto = p.git("rev-parse", "main")
    p.open("fix2")
    p.git("checkout", "-q", "main")
    p.git("merge", "-q", "--no-ff", "-m", "by hand", "fix2")
    merged = p.git("rev-parse", "HEAD")
    p.write("main", {"later": "x\n"}, start=None, push=True)
    wait(lambda: p.timeline(2))
    assert p.timeline(2) == [("merged", "bob", {"method": "manually-merged", "commit": merged, "onto": onto, "by_hand": True})], p.timeline(2)
    # In one push with commits of others before and after it.
    p.write("fix3", {"c.txt": "fix3\n"}, push=True)
    p.open("fix3")
    p.git("checkout", "-q", "main")
    onto = p.git("rev-parse", "main")
    p.write("main", {"before-1": "x\n"}, start=None)
    p.write("main", {"before-2": "x\n"}, start=None)
    p.git("merge", "-q", "--no-ff", "-m", "by hand", "fix3")
    merged = p.git("rev-parse", "HEAD")
    for n in range(3):
        p.write("main", {f"after-{n}": "x\n"}, start=None)
    p.push("main")
    wait(lambda: p.timeline(3))
    assert p.timeline(3) == [("merged", "bob", {"method": "manually-merged", "commit": merged, "onto": onto, "by_hand": True})], p.timeline(3)
    # The branch was only moved up.
    head = p.write("fix4", {"d.txt": "fix4\n"}, push=True)
    p.open("fix4")
    p.git("checkout", "-q", "main")
    p.git("merge", "-q", "--ff-only", "fix4")
    p.push("main")
    wait(lambda: p.timeline(4))
    assert p.timeline(4)[0][2]["commit"] == head, p.timeline(4)

    # Far behind the last commit, and long after the branch began.
    def many(message):
        begin = p.git("rev-parse", "main")
        stream = "".join(f"commit refs/heads/main\ncommitter t <t@example.org> 1700000000 +0000\ndata {len(message)}\n{message}\n" + (f"from {begin}\n" if n == 0 else "") for n in range(1100))
        p.git("checkout", "-q", "--detach")
        subprocess.run(["git", "-C", p.here, "fast-import", "--quiet"], input=stream, text=True, check=True)
        p.git("checkout", "-q", "main")

    p.write("fix5", {"e.txt": "fix5\n"}, push=True)
    p.open("fix5")
    p.git("checkout", "-q", "main")
    many("before")
    p.git("merge", "-q", "--no-ff", "-m", "by hand", "fix5")
    merged = p.git("rev-parse", "HEAD")
    many("after")
    p.push("main")
    wait(lambda: p.timeline(5))
    assert p.timeline(5)[0][2]["commit"] == merged, p.timeline(5)
    assert [k for k, _ in p.events()].count("merge.merged") == 5
    p.check()


def closing_issues(w):
    """An issue is closed exactly when what says so is merged into the default branch."""
    p = Place(w, "closing")
    for number in (1, 2, 3):
        execute(w, "INSERT INTO issues (repository_id, number, is_merge, title, body, author_id, created_at, updated_at) VALUES (?, ?, 0, 'i', '', (SELECT id FROM accounts WHERE name = 'bob'), 1, 1)", p.id, number)
    execute(w, "INSERT INTO issue_numbers (repository_id, last) VALUES (?, 3)", p.id)
    p.write("stable", {"s": "s\n"}, push=True)
    p.write("one", {"1": "1\n"}, push=True)
    p.write("two", {"2": "2\n"}, start="stable", push=True)
    one, two = p.open("one", body="closes #1, and speaks of #2\n\n`fixes #3`")["number"], p.open("two", base="stable", body="fixes #2")["number"]
    assert (one, two) == (4, 5), "they share the numbers"
    p.merge(two)
    p.merge(one)
    assert w.query("SELECT number, closed_at IS NOT NULL, close_reason FROM issues WHERE is_merge = 0") == [(1, 1, "done"), (2, 0, None), (3, 0, None)]
    [(kind, who, detail)] = p.timeline(1)
    assert (kind, who, detail["reason"]) == ("closed", "bob", "done") and len(p.events("issue.closed")) == 1
    p.check()


def waiting_for_others(w):
    """A merge request that depends on others is merged after them, and by itself as soon as the last one is closed."""
    p = Place(w, "waits")
    for branch in ("one", "two", "three"):
        p.write(branch, {branch: "x\n"}, push=True)
        p.open(branch)
    issue = w.ask("bob", "POST", f"{p.path}/issues", {"title": "i"}, 201)["number"]
    for number in (2, issue):
        p.ask("POST", "issues/1/dependencies", {"index": number}, 201)
    wait(lambda: w.query("SELECT count(*) FROM merge_requests WHERE checked_result = 'clean'") == [(3,)])
    # Closing is no way around it, and merging waits like for a check.
    assert p.ask("PATCH", "pulls/1", {"state": "closed"}, 412)["code"] == "dependencies-open"
    no = p.merge(1, want=405)
    assert no["code"] == "dependencies-open" and no["values"] == {"count": 2}, no
    p.merge(1, "squash", want=201, merge_when_checks_succeed=True)
    p.merge(2)
    wait(lambda: followed(w))
    assert not p.pull(1)["merged"]
    p.ask("PATCH", f"issues/{issue}", {"state": "closed"}, 201)
    wait(lambda: p.pull(1)["merged"])
    # A text that closes an issue does not close one that still waits.
    p.ask("PATCH", f"issues/{issue}", {"state": "open"}, 201)
    other = w.ask("bob", "POST", f"{p.path}/issues", {"title": "o"}, 201)["number"]
    p.ask("POST", f"issues/{issue}/dependencies", {"index": other}, 201)
    p.ask("PATCH", "pulls/3", {"body": f"closes #{issue}"}, 201)
    p.merge(3)
    wait(lambda: followed(w))
    assert w.ask("bob", "GET", f"{p.path}/issues/{issue}")["state"] == "open"
    p.check()


def waiting_for_another_repository(w):
    """What it waited for is merged, or deleted, somewhere else, and nothing tells the repository of the one that waits."""
    p, q = Place(w, "waits-here"), Place(w, "waited-for")
    for branch in ("one", "two"):
        p.write(branch, {branch: "x\n"}, push=True)
        p.open(branch)
    q.write("one", {"one": "x\n"}, push=True)
    q.open("one")
    issue = w.ask("bob", "POST", f"{q.path}/issues", {"title": "i"}, 201)["number"]
    for n, other in ((1, 1), (2, issue)):
        p.ask("POST", f"issues/{n}/dependencies", {"index": other, "owner": "bob", "repo": q.name}, 201)
        p.merge(n, "squash", want=201, merge_when_checks_succeed=True)
    wait(lambda: followed(w))
    assert not p.pull(1)["merged"] and not p.pull(2)["merged"]
    q.merge(1)
    wait(lambda: p.pull(1)["merged"])
    assert not p.pull(2)["merged"]
    q.ask("DELETE", f"issues/{issue}", want=204)
    wait(lambda: p.pull(2)["merged"])
    p.check(), q.check()


# Forks, and what others may know and do


def forks(w):
    p = Place(w, "origin", private=True)
    w.ask("bob", "PUT", f"{p.path}/collaborators/carol", {"permission": "read"}, 204)
    fork = make_fork(w, p, "carol", private=True)
    head = fork.write("fix", {"a.txt": lines(9, l1="carol")}, push=True)
    made = p.open("carol/fork:fix", who="carol", title="From elsewhere", allow_maintainer_edit=True)
    assert made["number"] == 1 and made["head"]["repo"]["full_name"] == "carol/fork" and made["mergeable"] and made["head"]["sha"] == head
    assert p.open("carol:fix", who="carol", want=409)["code"] == "merge-request-exists"
    # Bob may not read the fork. He sees the commits, and not where they are from.
    seen = p.pull(1)
    assert seen["head"]["repo"] is None and seen["head"]["repo_id"] == 0 and seen["head"]["sha"] == head and "carol/fork" not in json.dumps(seen)
    assert p.ask("GET", "pulls?head=carol:fix") == [] and p.ask("GET", "pulls/main/carol:fix", want=404)
    # What the author allowed does not make it readable.
    for way in WAYS:
        assert fork.push("fix", who="bob", way=way, ok=False).returncode
    assert p.ask("POST", "pulls/1/update", want=403)["code"] == "no-permission"
    # Carol may not merge, change what belongs to the writers, or let others push elsewhere.
    assert p.merge(1, want=403, who="carol")["code"] == "no-permission"
    assert p.ask("PATCH", "pulls/1", {"labels": []}, 403, who="carol")["code"] == "no-permission"
    assert p.ask("PATCH", "pulls/1", {"title": "Mine"}, 201, who="carol")["title"] == "Mine"
    # Now he may read it, and so push to this one branch and update it.
    w.ask("carol", "PUT", f"{fork.path}/collaborators/bob", {"permission": "read"}, 204)
    assert p.pull(1)["head"]["repo"]["full_name"] == "carol/fork"
    p.write("main", {"base": "1\n"}, start=None, push=True)
    p.ask("POST", "pulls/1/update", want=200)
    fork.git("fetch", "-q", str(p.here), "main")
    w.git("carol", "fetch", "-q", fork.url(), "fix", cwd=fork.here)
    fork.git("checkout", "-q", "-B", "fix", "FETCH_HEAD")
    for n, way in enumerate(WAYS):
        head = fork.write("fix", {f"bob-{n}": "1\n"}, start=None)
        fork.push("fix", who="bob", way=way)
        # The server follows it although nobody looks, and the fork has no merge request of its own.
        wait(lambda: w.query("SELECT head_commit FROM merge_requests") == [(head,)])
        for refused in ("fix:other", "fix:main", ":fix", "fix:refs/tags/t"):
            assert fork.push(refused, who="bob", way=way, ok=False).returncode, refused
    assert p.pull(1)["head"]["sha"] == head and p.timeline(1)[-1][1] == "bob"
    p.ask("PATCH", "pulls/1", {"allow_maintainer_edit": False}, 201, who="carol")
    assert p.ask("PATCH", "pulls/1", {"allow_maintainer_edit": True}, 403)["code"] == "no-permission", "only the author can give that away"
    assert fork.push("fix~1:fix", who="bob", ok=False).returncode
    # The fork goes, and everything is still there.
    w.ask("carol", "DELETE", fork.path, want=204)
    assert p.pull(1)["head"]["repo"] is None and p.pull(1)["mergeable"]
    p.merge(1, "squash")
    assert p.git("show", f"{p.tip()}:bob-1") == "1"
    assert w.git("bob", "ls-remote", p.url(), "refs/pull/1/head").stdout.split()[0] == head
    p.check()


def nobody_gives_away_what_is_not_theirs(w):
    """Whoever only reads a repository cannot use a merge request to let somebody push to it."""
    p = Place(w, "public")
    p.write("side", {"side": "1\n"}, push=True)
    fork = make_fork(w, p, "carol", "public")
    # Carol opens one in her own fork, from a branch of Bob.
    made = fork.open("bob/public:side", allow_maintainer_edit=True)
    assert not made["allow_maintainer_edit"]
    execute(w, "UPDATE merge_requests SET maintainers_may_edit = 1")
    for way in WAYS:
        assert p.push("side~1:side", who="carol", way=way, ok=False).returncode
    fork.merge(1)
    p.check()
    fork.check()


def strangers_learn_nothing(w):
    p = Place(w, "secret", private=True)
    p.write("fix", {"a.txt": lines(9, l1="secret words")}, push=True)
    p.write("more", {"m": "m\n"}, push=True)
    p.open("fix", title="Secret title")
    addresses = [
        ("GET", "pulls"), ("GET", "pulls?state=all"), ("POST", "pulls"), ("GET", "pulls/pinned"), ("GET", "pulls/1"), ("GET", "pulls/1.diff"), ("GET", "pulls/1.patch"),
        ("PATCH", "pulls/1"), ("GET", "pulls/main/fix"), ("GET", "pulls/1/commits"), ("GET", "pulls/1/files"), ("GET", "pulls/1/merge"), ("POST", "pulls/1/merge"),
        ("DELETE", "pulls/1/merge"), ("POST", "pulls/1/update"), ("OWN DELETE", "pulls/1/branch"), ("OWN POST", "pulls/1/branch"),
    ]

    def answer(who, method, path, repository):
        start = "/api/blood-source/v1" if method.startswith("OWN ") else "/api/v1"
        headers = {"Authorization": "token " + w.tokens[who]} if who else {}
        status, text, more = w.raw(method.split()[-1], f"{start}/repos/bob/{repository}/{path}", None if method == "GET" else json.dumps({"title": "x", "base": "main", "head": "more", "state": "closed"}), **headers)
        return status, text, {k: v for k, v in more.items() if k not in ("Date", "X-Request-Id")}

    # Somebody with access fills what caches there are.
    for method, path in addresses:
        if method == "GET":
            assert answer("bob", method, path, "secret")[0] in (200, 404)
    for who in (None, "carol"):
        for method, path in addresses:
            assert answer(who, method, path, "secret") == answer(who, method, path, "nothing") and answer(who, method, path, "secret")[0] == 404, (who, method, path)
        for ref in ("HEAD", "refs/pull/1/head"):
            for way in WAYS if who else ("http",):
                assert "secret" not in re.sub("bob/secret", "", w.git(who, "ls-remote", p.url(who, way) if who else w.url("bob/secret", None, way), ref, ok=False).stdout)
    # Whoever may read it and no more. Nothing here may change anything.
    w.ask("bob", "PUT", f"{p.path}/collaborators/carol", {"permission": "read"}, 204)
    before = w.query("SELECT * FROM issues"), w.query("SELECT * FROM merge_requests"), w.refs(p.id)
    for method, path in addresses:
        if method not in ("GET", "POST") or path in ("pulls/1/merge", "pulls/1/update"):
            assert answer("carol", method, path, "secret")[0] == (404 if method == "GET" else 403), (method, path)
    assert before == (w.query("SELECT * FROM issues"), w.query("SELECT * FROM merge_requests"), w.refs(p.id))
    # The part is off: it is missing for everybody, also for Bob.
    p.settings(has_merge_requests=0)
    for method, path in addresses:
        assert answer("bob", method, path, "secret")[0] == 404, (method, path)
    p.settings(has_merge_requests=1)
    # An archived one can be read.
    w.ask("bob", "PATCH", p.path, {"archived": True}, 200)
    assert p.pull(1)["title"] == "Secret title" and p.merge(1, want=423) and p.open("more", want=423) and p.ask("PATCH", "pulls/1", {"title": "x"}, 423)
    p.check()


# Who may read which commits, and with whose rights something happens later


OURS = "/api/blood-source/v1"


def ours(w, who, method, path, body=None, want=200, token=None):
    """The JSON of an answer at an address that only we have."""
    status, text, _ = w.raw(method, f"{OURS}/{path}", None if body is None else json.dumps(body), Authorization="token " + (token or w.tokens[who]))
    assert status == want, (method, path, status, text[:500])
    return json.loads(text) if text else None


def make_token(w, who, scopes="all", only=None):
    """Another token, and its number. `only` limits it to these repositories."""
    text = w.admin("token", "create", who, "--name", f"more-{time.monotonic_ns()}", "--scopes", scopes)
    [(number,)] = w.query("SELECT max(id) FROM tokens")
    if only is not None:
        execute(w, "UPDATE tokens SET is_limited = 1 WHERE id = ?", number)
        for repository in only:
            execute(w, "INSERT INTO token_repositories (token_id, repository_id) VALUES (?, ?)", number, repository)
    return text, number


def with_token(w, token, method, path, body=None, want=None):
    status, text, _ = w.raw(method, "/api/v1/" + path, None if body is None else json.dumps(body), Authorization="token " + token)
    assert (status < 400) if want is None else status == want, (method, path, status, text[:500])
    return json.loads(text) if text else None


def of_the_server(w, repository):
    """The refs that only the server writes."""
    out = w.git(None, f"--git-dir={w.directory(repository)}", "for-each-ref", "--format=%(refname) %(objectname)", "refs/pull", "refs/blood-source").stdout
    return sorted(out.splitlines())


def paused(w, p, number, who="bob"):
    """Why it does not follow its branch, or None."""
    now = ours(w, who, "GET", f"{p.path}/pulls/{number}/brief")["head"]["paused"]
    return now and now["code"]


def settled(w):
    """The reader queues tasks and moves its position together. Check both in the same snapshot."""
    wait(lambda: w.query("""
        SELECT (SELECT max(id) FROM events) <= (SELECT position FROM event_consumers WHERE name = 'merges')
            AND NOT EXISTS (SELECT 1 FROM tasks WHERE kind LIKE 'merge.%')
    """) == [(1,)])


def private_commits_stay_private(w):
    """Commits of a private repository reach a public one only after somebody who may write there said yes."""
    p = Place(w, "open", private=False)
    fork = make_fork(w, p, "carol", private=True)
    w.ask("carol", "PUT", f"{fork.path}/collaborators/bob", {"permission": "read"}, 204)
    first = fork.write("fix", {"a.txt": lines(9, l1="one")}, push=True)
    before = of_the_server(w, p.id)
    wish = {"title": "x", "base": "main", "head": "carol/fork:fix"}
    # Programs for other forges do not know the question, so there the answer is always no.
    for body in (wish, {**wish, "share_head": True}):
        assert p.ask("POST", "pulls", body, 403, who="carol")["code"] == "head-private"
    assert ours(w, "carol", "POST", f"{p.path}/pulls", wish, 403)["code"] == "head-private"
    # Reading it is not enough to show it to everybody.
    assert ours(w, "bob", "POST", f"{p.path}/pulls", {**wish, "share_head": True}, 403)["code"] == "head-private"
    assert of_the_server(w, p.id) == before and w.query("SELECT count(*) FROM issues") == [(0,)]
    p.ask("GET", f"git/commits/{first}", want=404)
    assert ours(w, "carol", "POST", f"{p.path}/pulls", {**wish, "share_head": True}, 201)["number"] == 1
    assert p.pull(1)["head"]["sha"] == first and paused(w, p, 1) is None
    second = fork.write("fix", {"a.txt": lines(9, l1="two")}, start=None, push=True)
    wait(lambda: p.pull(1)["head"]["sha"] == second)
    # Taken back: what is there stays, and nothing new comes.
    for who in ("bob", "ada"):
        w.raw("DELETE", f"{OURS}/{p.path}/pulls/1/shared-head", Authorization="token " + w.tokens[who])
    ours(w, "carol", "DELETE", f"{p.path}/pulls/1/shared-head", want=204)
    third = fork.write("fix", {"a.txt": lines(9, l1="three")}, start=None, push=True)
    settled(w)
    assert p.pull(1)["head"]["sha"] == second and paused(w, p, 1) == "head-private"
    p.ask("GET", f"git/commits/{third}", want=404)
    assert ours(w, "bob", "PUT", f"{p.path}/pulls/1/shared-head", want=403)["code"] == "no-permission"
    ours(w, "carol", "PUT", f"{p.path}/pulls/1/shared-head", want=204)
    wait(lambda: p.pull(1)["head"]["sha"] == third)
    assert paused(w, p, 1) is None
    # Whoever agreed cannot write there any more, so nobody agrees.
    w.ask("carol", "PUT", f"{fork.path}/collaborators/bob", {"permission": "write"}, 204)
    ours(w, "carol", "DELETE", f"{p.path}/pulls/1/shared-head", want=204)
    ours(w, "bob", "PUT", f"{p.path}/pulls/1/shared-head", want=204)
    assert paused(w, p, 1) is None
    w.ask("carol", "PUT", f"{fork.path}/collaborators/bob", {"permission": "read"}, 204)
    fork.write("fix", {"a.txt": lines(9, l1="four")}, start=None, push=True)
    settled(w)
    assert p.pull(1)["head"]["sha"] == third and paused(w, p, 1) == "head-private"
    # What everybody can see already can be merged.
    p.merge(1)
    p.check()


def made_private(w):
    """A fork that becomes private shows nothing new from that moment on, and goes on when it is public again."""
    p = Place(w, "open", private=False)
    fork = make_fork(w, p, "carol", private=False)
    first = fork.write("fix", {"a.txt": lines(9, l1="one")}, push=True)
    p.open("carol/fork:fix", who="carol")
    # Shared once, private again: becoming private takes the yes back.
    w.ask("carol", "PATCH", fork.path, {"private": True}, 200)
    ours(w, "carol", "PUT", f"{p.path}/pulls/1/shared-head", want=204)
    w.ask("carol", "PATCH", fork.path, {"private": False}, 200)
    w.ask("carol", "PATCH", fork.path, {"private": True}, 200)
    secret = fork.write("fix", {"a.txt": lines(9, l1="secret")}, start=None, push=True)
    settled(w)
    seen = p.pull(1)
    assert seen["head"]["sha"] == first and seen["head"]["repo"] is None and seen["state"] == "open"
    # Bob may not learn that there is a private repository. Carol may.
    assert paused(w, p, 1) == "head-not-followed" and paused(w, p, 1, "carol") == "head-private"
    p.ask("GET", f"git/commits/{secret}", want=404)
    assert secret not in " ".join(of_the_server(w, p.id))
    w.server.stop()
    w.start()
    settled(w)
    assert p.pull(1)["head"]["sha"] == first, "a start brings nothing either"
    w.ask("carol", "PATCH", fork.path, {"private": False}, 200)
    wait(lambda: p.pull(1)["head"]["sha"] == secret)
    assert paused(w, p, 1) is None
    # The other way: a base that became private does not go into a public fork.
    p.write("main", {"base": "secret\n"}, start=None, push=True)
    w.ask("bob", "PUT", f"{p.path}/collaborators/carol", {"permission": "write"}, 204)
    w.ask("bob", "PATCH", p.path, {"private": True}, 200)
    kept = w.refs(fork.id)
    for style in ("merge", "rebase"):
        assert p.ask("POST", f"pulls/1/update?style={style}", want=403, who="carol")["code"] == "base-private"
    assert w.refs(fork.id) == kept
    p.check()
    fork.check()


def without_the_author(w):
    """New commits come for the author. Without their right to read them, none come."""
    p = Place(w, "base", private=True)
    w.ask("bob", "PUT", f"{p.path}/collaborators/carol", {"permission": "read"}, 204)
    source = make_fork(w, p, "ada", "source", private=True)
    w.ask("ada", "PUT", f"{source.path}/collaborators/carol", {"permission": "read"}, 204)
    first = source.write("fix", {"a.txt": lines(9, l1="one")}, push=True)
    p.open("ada/source:fix", who="carol")
    second = source.write("fix", {"a.txt": lines(9, l1="two")}, start=None, push=True)
    wait(lambda: p.pull(1)["head"]["sha"] == second)
    w.ask("ada", "DELETE", f"{source.path}/collaborators/carol", want=204)
    third = source.write("fix", {"a.txt": lines(9, l1="three")}, start=None, push=True)
    settled(w)
    assert p.pull(1)["head"]["sha"] == second != first and paused(w, p, 1, "ada") == "head-unreadable" and paused(w, p, 1) == "head-not-followed"
    w.ask("ada", "PUT", f"{source.path}/collaborators/carol", {"permission": "read"}, 204)
    wait(lambda: p.pull(1)["head"]["sha"] == third)
    p.check()


def secret_from_one_moment_on(w):
    """Pushes, merges and updates while the fork changes who may read it, moves, and goes."""
    p = Place(w, "open", private=False)
    fork = make_fork(w, p, "carol", private=False)
    fork.write("fix", {"n": "0\n"}, push=True)
    p.open("carol/fork:fix", who="carol")
    secrets, stop = [], threading.Event()

    def look():
        # Every look brings the merge request up to date, and so does the thread.
        while not stop.is_set():
            w.raw("GET", f"/api/v1/{p.path}/pulls/1", Authorization="token " + w.tokens["bob"])
            w.raw("POST", f"/api/v1/{p.path}/pulls/1/update", Authorization="token " + w.tokens["carol"])

    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        looking = [pool.submit(look) for _ in range(3)]
        try:
            for n in range(1, 13):
                fork.push(f"{fork.write('fix', {'n': f'{n}'}, start=None)}:refs/heads/fix")
                time.sleep(n % 4 * 0.01)
                w.ask("carol", "PATCH", fork.path, {"private": True}, 200)
                secrets.append(fork.write("fix", {"n": f"secret {n}"}, start=None))
                fork.push("fix")
                time.sleep(n % 3 * 0.02)
                assert p.pull(1)["head"]["sha"] not in secrets
                # Public again with something that everybody may see.
                fork.git("reset", "-q", "--hard", "HEAD~1")
                fork.push("fix")
                w.ask("carol", "PATCH", fork.path, {"private": False}, 200)
        finally:
            stop.set()
        for one in looking:
            one.result()
    settled(w)
    there = " ".join(of_the_server(w, p.id))
    for one in secrets:
        assert one not in there, "a commit from the time when the fork was private is in the public repository"
        p.ask("GET", f"git/commits/{one}", want=404)
    p.check()
    # It goes to somebody else, and then for good, while it is followed.
    w.ask("carol", "POST", "orgs", {"username": "guild"}, 201)
    pushed = [p.pull(1)["head"]["sha"]]
    for n, (method, path, body) in enumerate([("POST", f"{fork.path}/transfer", {"new_owner": "guild"}), ("DELETE", "repos/guild/fork", None)]):
        head = fork.write("fix", {"n": f"last {n}"}, start=None)
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            url = w.url("carol/fork" if n == 0 else "guild/fork", "carol", "http")
            pushing = pool.submit(lambda: w.git("carol", "push", "-q", "--force", url, "fix", cwd=fork.here, ok=None))
            w.ask("carol", method, path, body)
            pushing.result()
        settled(w)
        assert p.pull(1)["head"]["sha"] in (head, *pushed)
        pushed.append(head)
    assert p.pull(1)["head"]["repo"] is None
    p.merge(1)
    p.check()


def orders_end_with_their_token(w):
    """Nothing merges with a token that is gone, too old or too narrow, or for somebody who may not sign in."""
    p = Place(w, "auto")
    w.ask("bob", "PUT", f"{p.path}/collaborators/carol", {"permission": "write"}, 204)

    def ordered(token=None, who="carol", **more):
        branch = f"b{w.query('SELECT count(*) FROM issues')[0][0]}"
        head = p.write(branch, {branch: "1\n"}, push=True)
        n = p.open(branch, **more)["number"]
        p.ask("POST", f"statuses/{head}", {"context": "test", "state": "pending"}, 201)
        with_token(w, token or w.tokens[who], "POST", f"{p.path}/pulls/{n}/merge", {"Do": "merge", "merge_when_checks_succeed": True}, 201)
        return n, head

    def passes(n, head):
        p.ask("POST", f"statuses/{head}", {"context": "test", "state": "success"}, 201)
        wait(lambda: p.kinds(n)[-1] in ("merged", "auto-merge-ended"))
        return p.timeline(n)[-1][2].get("reason", "merged")

    token, _ = make_token(w, "carol")
    assert passes(*ordered(token)) == "merged"
    token, number = make_token(w, "carol")
    order = ordered(token)
    execute(w, "DELETE FROM tokens WHERE id = ?", number)
    assert passes(*order) == "token"
    token, number = make_token(w, "carol")
    order = ordered(token)
    execute(w, "UPDATE tokens SET expires_at = 1 WHERE id = ?", number)
    assert passes(*order) == "token"
    token, number = make_token(w, "carol", only=[p.id])
    assert passes(*ordered(token)) == "merged"
    order = ordered(token)
    execute(w, "DELETE FROM token_repositories WHERE token_id = ?", number)
    assert passes(*order) == "rights"
    token, number = make_token(w, "carol")
    order = ordered(token)
    execute(w, "UPDATE tokens SET scopes = 'read:repository' WHERE id = ?", number)
    assert passes(*order) == "rights"
    token, _ = make_token(w, "carol")
    order = ordered(token)
    w.admin("person", "disable", "carol")
    assert passes(*order) == "rights"
    w.admin("person", "enable", "carol")
    assert w.query("SELECT count(*) FROM auto_merges") == [(0,)]
    p.check()


def orders_end_with_the_words(w):
    """Whoever asked for a merge has read the title, the text and that it was ready."""
    p = Place(w, "words", private=False)
    fork = make_fork(w, p, "carol", private=False)

    def ordered(n):
        head = fork.write(f"b{n}", {f"b{n}": "1\n"}, push=True)
        p.open(f"carol/fork:b{n}", who="carol")
        p.ask("POST", f"statuses/{head}", {"context": "test", "state": "pending"}, 201)
        p.merge(n, want=201, merge_when_checks_succeed=True)
        return head

    for n, (who, change, reason) in enumerate([
        ("carol", {"title": "Another"}, "edited"), ("carol", {"body": "closes #1"}, "edited"), ("carol", {"title": "WIP: Merge carol/fork:b3"}, "draft"),
        ("bob", {"title": "WIP: Merge carol/fork:b4"}, "draft"), ("bob", {"title": "Better"}, None), ("carol", {"title": "Merge carol/fork:b6"}, None),
    ], 1):
        if n == 2:
            w.ask("bob", "PUT", f"{p.path}/collaborators/carol", {"permission": "write"}, 204)
        head = ordered(n)
        p.ask("PATCH", f"pulls/{n}", change, 201, who=who)
        ended = [detail for kind, _, detail in p.timeline(n) if kind == "auto-merge-ended"]
        assert ended == ([{"reason": reason}] if reason else []), (n, p.timeline(n))
        p.ask("POST", f"statuses/{head}", {"context": "test", "state": "success"}, 201)
        if reason:
            settled(w)
            assert not p.pull(n)["merged"]
        else:
            wait(lambda: p.pull(n)["merged"])
    p.check()


def orders_end_with_another_token(w):
    """A token that may do little must not choose what a merge does with the rights of another token or of the person."""
    p = Place(w, "tokens")
    small, _ = make_token(w, "bob", only=[p.id])
    large, _ = make_token(w, "bob")
    # Who orders, who changes the text or pushes afterwards, and whether the order stays.
    cases = [(None, small, False), (None, None, True), (large, small, False), (small, small, True), (small, None, True)]
    for by, then, stays in cases:
        for change in ("text", "push") if then else ("push",):
            branch = f"b{w.query('SELECT count(*) FROM issues')[0][0]}"
            head = p.write(branch, {branch: "1\n"}, push=True)
            n = p.open(branch)["number"]
            p.ask("POST", f"statuses/{head}", {"context": "test", "state": "pending"}, 201)
            with_token(w, by or w.tokens["bob"], "POST", f"{p.path}/pulls/{n}/merge", {"Do": "merge", "merge_when_checks_succeed": True}, 201)
            if not by:
                execute(w, "UPDATE auto_merges SET token_id = NULL")  # as if in person
            if change == "text":
                with_token(w, then, "PATCH", f"{p.path}/pulls/{n}", {"title": "Other"}, 201)
            else:
                p.write(branch, {branch: "2\n"}, start=None)
                url = f"http://x:{then}@{w.server.address}/bob/tokens" if then else p.url(way="ssh")
                w.git("bob", "push", "-q", url, branch, cwd=p.here)
                wait(lambda: p.pull(n)["head"]["sha"] != head)
            reason = [{"reason": "edited" if change == "text" else "pushed"}]
            ended = [detail for kind, _, detail in p.timeline(n) if kind == "auto-merge-ended"]
            assert ended == ([] if stays else reason), (cases.index((by, then, stays)), change, p.timeline(n))
    p.check()


def add_issue(w, repository, number, who="bob"):
    execute(w, "INSERT INTO issues (repository_id, number, is_merge, title, body, author_id, created_at, updated_at) VALUES (?, ?, 0, 'i', '', (SELECT id FROM accounts WHERE name = ?), 1, 1)",
            repository, number, who)
    execute(w, "INSERT INTO issue_numbers (repository_id, last) VALUES (?, ?) ON CONFLICT DO UPDATE SET last = ?", repository, number, number)


def tokens_close_what_they_may(w):
    """A merge closes issues with the token that merged, also when the server dies between Git and its record."""
    p, other = Place(w, "closing"), Place(w, "other")
    for number in range(1, 6):
        add_issue(w, p.id, number)
        add_issue(w, other.id, number)
    is_open = lambda repository, number: w.query("SELECT closed_at IS NULL FROM issues WHERE repository_id = ? AND number = ?", repository, number) == [(1,)]
    tokens = [make_token(w, "bob", "write:repository"), make_token(w, "bob", only=[p.id]), make_token(w, "bob"), make_token(w, "bob", "write:repository"), make_token(w, "bob")]
    expected = [(False, False), (True, False), (True, True), (False, False), (True, True)]
    for n, ((token, number), (here, there)) in enumerate(zip(tokens, expected), 1):
        head = p.write(f"b{n}", {f"b{n}": "1\n"}, start="main", push=True)
        made = p.open(f"b{n}", body=f"closes #{n} and closes bob/other#{n}")["number"]
        if n <= 3:
            with_token(w, token, "POST", f"{p.path}/pulls/{made}/merge", {"Do": "fast-forward-only"}, 200)
        else:
            # What a kill leaves after Git moved the branch and before the database knows.
            settled(w)
            p.pull(made)
            w.server.kill()
            [(issue,)] = w.query("SELECT id FROM issues WHERE repository_id = ? AND number = ?", p.id, made)
            old = p.git("rev-parse", "main")
            push = execute(w, "INSERT INTO pushes (repository_id, account_id, via, token_id, started_at, state) VALUES (?, (SELECT id FROM accounts WHERE name = 'bob'), 'api', ?, 1, 'open')", p.id, number)
            execute(w, "INSERT INTO proposed_changes (push_id, name, old_target, new_target, is_forced) VALUES (?, 'refs/heads/main', ?, ?, 0)", push, old, head)
            execute(w, "INSERT INTO merge_intents (push_id, issue_id, method, head_commit, new_target) VALUES (?, ?, 'fast-forward-only', ?, ?)", push, issue, head, head)
            w.git(None, f"--git-dir={w.directory(p.id)}", "update-ref", "refs/heads/main", head)
            w.start()
        wait(lambda: p.pull(made)["merged"])
        assert (not is_open(p.id, n), not is_open(other.id, n)) == (here, there), n
        p.git("checkout", "-q", "-B", "main", head)
    p.check()


def nobody_closes_what_they_cannot_see(w):
    """A text can keep a reference to something its editor may not read. It cannot begin to close it."""
    p, secret = Place(w, "seen"), Place(w, "secret", private=True)
    w.ask("bob", "PUT", f"{p.path}/collaborators/carol", {"permission": "write"}, 204)
    for number in (1, 2):
        add_issue(w, secret.id, number)
    p.write("fix", {"f": "1\n"}, push=True)
    n = p.open("fix", body="See bob/secret#1, and closes bob/secret#2")["number"]
    closing = lambda: w.query("SELECT i.number, f.closes FROM issue_references f JOIN issues i ON i.id = f.target_id WHERE i.repository_id = ? ORDER BY i.number", secret.id)
    assert closing() == [(1, 0), (2, 1)]
    p.ask("PATCH", f"pulls/{n}", {"body": "closes bob/secret#1, closes bob/secret#2"}, 201, who="carol")
    assert closing() == [(1, 0), (2, 1)]
    p.merge(n)
    assert w.query("SELECT number, closed_at IS NULL FROM issues WHERE repository_id = ? ORDER BY number", secret.id) == [(1, 1), (2, 0)]


def handed_over(w):
    """After a transfer nothing happens that the earlier owner's people were trusted with."""
    w.ask("bob", "POST", "orgs", {"username": "club"}, 201)
    p = Place(w, "moving", private=False)
    fork = make_fork(w, p, "carol", private=False)
    head = fork.write("fix", {"f": "1\n"}, push=True)
    n = p.open("carol/fork:fix", who="carol", allow_maintainer_edit=True)["number"]
    p.ask("POST", f"statuses/{head}", {"context": "test", "state": "pending"}, 201)
    p.merge(n, want=201, merge_when_checks_succeed=True)
    [(issue, may)] = w.query("SELECT issue_id, maintainers_may_edit FROM merge_requests")
    assert may == 1
    w.ask("bob", "POST", f"{p.path}/transfer", {"new_owner": "club"})
    assert w.query("SELECT count(*) FROM auto_merges") == [(0,)] and p.timeline(n)[-1][2] == {"reason": "transferred"}, p.timeline(n)
    assert w.query("SELECT maintainers_may_edit FROM merge_requests WHERE issue_id = ?", issue) == [(0,)]
    w.check(p.id)


def merged_by_hand_by_the_rules(w):
    """Saying that something was merged needs what merging needs, and a commit that can have done it."""
    p = Place(w, "hand")
    p.settings(allow_by_hand=1)
    w.ask("bob", "PUT", f"{p.path}/collaborators/carol", {"permission": "write"}, 204)
    old = p.write("main", {"old": "1\n"}, start=None, push=True)
    p.write("main", {"old": "2\n"}, start=None, push=True)
    add_issue(w, p.id, 1)
    p.write("fix", {"f": "1\n"}, push=True)
    n = p.open("fix", who="carol", body="closes #1")["number"]
    parted = p.git("rev-parse", "main")
    for commit in (old, parted):
        assert p.merge(n, "manually-merged", want=405, who="carol", MergeCommitID=commit)["code"] == "commit-too-old"
    p.write("main", {"later": "1\n"}, start=None, push=True)
    squashed = p.git("rev-parse", "main")
    p.ask("POST", "branch_protections", {"rule_name": "main", "enable_push": True, "required_approvals": 1}, 201)
    assert p.merge(n, "manually-merged", want=405, who="carol", MergeCommitID=squashed)["code"] == "approvals-missing"
    p.ask("PATCH", "branch_protections/main", {"required_approvals": 0, "enable_merge_whitelist": True, "merge_whitelist_usernames": ["bob"]}, 200)
    assert p.merge(n, "manually-merged", want=405, who="carol", MergeCommitID=squashed)["code"] == "may-not-merge"
    assert w.query("SELECT closed_at FROM issues WHERE number = 1 AND repository_id = ?", p.id) == [(None,)] and p.pull(n)["state"] == "open"
    p.merge(n, "manually-merged", MergeCommitID=squashed)
    assert p.pull(n)["merged"]
    p.check()


def nothing_is_kept_in_vain(w):
    """An opening that is refused leaves nothing in Git."""
    p = Place(w, "vain", private=False)
    fork = make_fork(w, p, "carol", private=False)
    head = fork.write("fix", {"f": "1\n"}, push=True)
    p.write("own", {"o": "1\n"}, push=True)
    before = of_the_server(w, p.id)
    for who, more, status in [
        ("carol", {"reviewers": ["nobody"]}, 422), ("carol", {"reviewers": ["carol"]}, 422), ("ada", {"labels": [77]}, 422),
        ("ada", {"assignees": ["nobody"]}, 422), ("ada", {"milestone": 9}, 422),
    ]:
        for name in ("carol/fork:fix", "own") if who == "ada" else ("carol/fork:fix",):
            p.ask("POST", "pulls", {"title": "x", "base": "main", "head": name, **more}, status, who=who)
            assert of_the_server(w, p.id) == before, (who, more)
    p.ask("GET", f"git/commits/{head}", want=404)
    # Two at once: one is refused after its commits came, and what the other needs stays.
    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        send = lambda _: w.raw("POST", f"/api/v1/{p.path}/pulls", json.dumps({"title": "x", "base": "main", "head": "carol/fork:fix"}), Authorization="token " + w.tokens["carol"])[0]
        answers = sorted(pool.map(send, range(6)))
    assert answers == [201] + [409] * 5, answers
    kept = [line for line in of_the_server(w, p.id) if line not in before]
    assert sorted(line.split()[0].split("/")[1] for line in kept if "/kept/" not in line) == ["blood-source", "pull"]
    assert len([line for line in kept if "/kept/" in line]) == 1, kept
    p.check()


def rights_survive_kills(w):
    """The server dies while somebody changes who may read, shows commits, opens and hands over. Each is whole or not there."""
    rng = random.Random(seed := random.randrange(1 << 32))
    print(f"        seed {seed}", flush=True)
    for name in ("acme", "guild"):
        w.ask("bob", "POST", "orgs", {"username": name}, 201)
    p = Place(w, "open", private=False)
    fork = make_fork(w, p, "carol", private=True)
    say = lambda who, method, path, body=None: w.raw(method, path, None if body is None else json.dumps(body), Authorization="token " + w.tokens[who])[0]
    share = f"{OURS}/{p.path}/pulls"
    secrets, opened, moved = [], {}, {}

    def play(n):
        """One round. Answers what was told before the server died."""
        try:
            branch = f"b{n}"
            wish = {"title": branch, "base": "main", "head": f"carol/fork:{branch}", "share_head": True}
            opened[branch] = say("carol", "POST", share, wish)
            number = next((x["number"] for x in p.ask("GET", "pulls?state=open&limit=50") if x["title"] == branch), None)
            if number and opened[branch] == 201 and say("carol", "DELETE", f"{share}/{number}/shared-head") == 204:
                secrets.append(fork.git("rev-parse", f"secret{n}"))
                fork.push(f"secret{n}:refs/heads/{branch}", ok=None)
                p.pull(number)
        except (OSError, http.client.HTTPException, AssertionError):
            pass

    def hand_over(n, after):
        time.sleep(after)
        try:
            moved[n] = say("bob", "POST", f"/api/v1/repos/acme/box{n}/transfer", {"new_owner": "guild"})
        except (OSError, http.client.HTTPException):
            pass

    rounds = 10
    for n in range(rounds):
        fork.write(f"b{n}", {f"b{n}": "1\n"}, push=True)
        fork.write(f"secret{n}", {f"b{n}": "2\n"}, start=f"b{n}")
        w.ask("bob", "POST", "orgs/acme/repos", {"name": f"box{n}", "private": True, "auto_init": True}, 201)
        w.ask("bob", "POST", f"repos/acme/box{n}/branch_protections", {"rule_name": "main", "enable_push": True, "enable_push_whitelist": True, "push_whitelist_teams": ["Writers"]}, 201)
    for n in range(rounds):
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            begin, until = time.monotonic(), 0.05 + rng.random() * 0.6
            playing = [pool.submit(play, n), pool.submit(hand_over, n, max(0, until - rng.random() * 0.02))]
            time.sleep(max(0, begin + until - time.monotonic()))
            w.server.kill()
            for one in playing:
                one.result()
        w.start()
        settled(w)
        there = " ".join(of_the_server(w, p.id))
        for one in secrets:
            assert one not in there, "a commit came after its owner took the yes back"
        for branch, status in opened.items():
            rows = w.query("SELECT m.shared_by IS NOT NULL, m.head_commit FROM merge_requests m JOIN issues i ON i.id = m.issue_id WHERE i.title = ?", branch)
            assert len(rows) <= 1 and (rows or status != 201), (branch, status)
            assert not rows or rows[0][1] == fork.git("rev-parse", branch)
        for number in range(n + 1):
            [(owner, roles)] = w.query("""SELECT a.name, (SELECT count(*) FROM protected_branch_lists l JOIN protected_branches b ON b.id = l.protection_id WHERE b.repository_id = r.id)
                                          FROM repositories r JOIN accounts a ON a.id = r.owner_id WHERE r.name = ?""", f"box{number}")
            assert (owner, roles) in (("acme", 1), ("guild", 0)) and (owner == "guild" or moved.get(number) != 202), (number, owner, roles)
        p.check()
        fork.check()
    print(f"        {sum(s == 201 for s in opened.values())} opened, {len(secrets)} taken back, {sum(s == 202 for s in moved.values())} handed over before the kill", flush=True)


def copying_goes_one_way(w):
    """Only `bs.repositories.pass` may let commits go from one repository into another, besides making a fork."""
    root = Path(__file__).resolve().parents[2] / "server" / "src"
    found, files = [], []
    for file in sorted(root.rglob("*.blood")):
        if file.name.endswith("_tests.blood"):
            continue
        for line in file.read_text(encoding="utf-8").splitlines():
            if re.search(r"VersionControl\.(fetch|copy_branch)\(|Copies\.bring\(|\bbeside = ", line) and not line.strip().startswith("//"):
                found.append((str(file.relative_to(root)), "pass(" in line))
        # Large files count from the moment that their rows are there, so this has to be asked in the same transaction.
        text = file.read_text(encoding="utf-8")
        for call in re.finditer(r"bs\.lfs\.(share_all|bring_files|begin_with)\(", text):
            before = text[:call.start()]
            begun = before.rfind("sql.InTx(tx)")
            files.append((str(file.relative_to(root)), begun >= 0 and re.search(r"\badmit(ted)?\(", before[begun:]) is not None))
    # Making a fork, asking Git about two repositories without copying anything, and the two that pass.
    assert found == [("forks/forks.blood", True), ("merges/opening.blood", False), ("merges/passing.blood", True), ("repositories/forking.blood", False)], found
    # Making a fork and filling a repository from a template are transactions of their own, which read anew who may see the original.
    assert files == [("forks/forks.blood", True), ("merges/passing.blood", True), ("repositories/forking.blood", False), ("repositories/generating.blood", False)], files
    for name, function, asks, brings in (("forking", "insert_fork", "allowed(who, copied.id, .ReadRepository)", "bs.lfs.share_all("),
                                         ("generating", "insert_made", "usable_template(who, copied.id, w)", "bs.lfs.begin_with(")):
        text = (root / "repositories" / f"{name}.blood").read_text(encoding="utf-8")
        body = text.split(f"priv fn {function}(")[1].split("\n}\n")[0]
        assert 0 <= body.find(asks) < body.find(brings), (name, "brings large files without asking anew")


# At the same moment


def races(w, format):
    """Many merge at once, and somebody pushes meanwhile. What was answered with 200 is there, once."""
    p = Place(w, "race", format)
    many = 6
    for n in range(1, many + 1):
        p.write(f"r{n}", {f"r{n}.txt": "1\n"})
    p.push(*(f"r{n}" for n in range(1, many + 1)))
    for n in range(1, many + 1):
        p.open(f"r{n}")
    start = p.tip()

    def merge(n, method):
        return n, w.raw("POST", f"/api/v1/{p.path}/pulls/{n}/merge", json.dumps({"Do": method}), Authorization="token " + w.tokens["bob"])

    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        # Two for each, in different ways.
        answers = list(pool.map(lambda job: merge(*job), [(n, m) for n in range(1, many + 1) for m in ("squash", "merge")]))
    done = [n for n, (status, *_) in answers if status == 200]
    assert len(done) == len(set(done)) and done, answers
    for n, (status, text, _) in answers:
        assert status in (200, 405, 409, 503), (n, status, text)
    while left := [n for n in range(1, many + 1) if n not in done]:
        p.merge(left[0])
        done.append(left[0])
    tip = p.tip()
    assert {f"r{n}.txt" for n in range(1, many + 1)} <= set(p.git("ls-tree", "--name-only", tip).split())
    assert len(p.git("rev-list", "--first-parent", f"{start}..{tip}").split()) == many, "something was merged twice"
    for n in range(1, many + 1):
        assert p.kinds(n) == ["merged"]
    # A push to the head while it is merged: either the merge had the old one, and the push is not in the base, or it fails.
    for round in range(6):
        branch = f"moving{round}"
        first = p.write(branch, {branch: "1\n"}, push=True)
        n = p.open(branch)["number"]
        second = p.write(branch, {branch: "2\n"}, start=None)
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            merging = pool.submit(lambda: w.raw("POST", f"/api/v1/{p.path}/pulls/{n}/merge", json.dumps({"Do": "merge", "head_commit_id": first}), Authorization="token " + w.tokens["bob"]))
            time.sleep(round * 0.012)
            p.push(branch)
            status = merging.result()[0]
        assert status in (200, 409), status
        text = w.git(None, "show", f"{p.tip()}:{branch}", cwd=p.here, ok=None).stdout.strip()
        assert text == ("1" if status == 200 else ""), (status, text)
        now = p.pull(n)
        assert now["merged"] == (status == 200) and now["head"]["sha"] == (first if status == 200 else second)
    p.check()


# By itself


def automatically(w):
    p = Place(w, "auto")
    head = p.write("fix", {"a.txt": lines(9, l1="fix")}, push=True)
    p.open("fix")

    def status(state, commit):
        p.ask("POST", f"statuses/{commit}", {"context": "test", "state": state}, 201)

    status("pending", head)
    p.ask("DELETE", "pulls/1/merge", want=404)
    p.merge(1, "squash", want=201, merge_when_checks_succeed=True, MergeTitleField="By itself", delete_branch_after_merge=True)
    asked = p.pull(1)
    assert not asked["merged"] and asked["auto_merge"]["merge_method"] == "squash" and asked["auto_merge"]["enabled_by"]["login"] == "bob" and asked["auto_merge"]["commit_title"] == "By itself"
    assert p.merge(1, merge_when_checks_succeed=True, want=409)["code"] == "merge-asked"
    p.ask("DELETE", "pulls/1/merge", want=204)
    assert p.pull(1)["auto_merge"] is None
    # A push by somebody else ends it, and one by the same person does not.
    w.ask("bob", "PUT", f"{p.path}/collaborators/carol", {"permission": "write"}, 204)
    p.merge(1, "squash", want=201, merge_when_checks_succeed=True)
    head = p.write("fix", {"a.txt": lines(9, l1="carol")}, start=None)
    p.push("fix", who="carol")
    wait(lambda: p.kinds(1)[-1] == "auto-merge-ended")
    assert p.timeline(1)[-1] == ("auto-merge-ended", "carol", {"reason": "pushed"})
    status("pending", head)
    p.merge(1, "squash", want=201, merge_when_checks_succeed=True, MergeTitleField="By itself", delete_branch_after_merge=True)
    head = p.write("fix", {"a.txt": lines(9, l1="bob")}, start=None)
    p.push("fix")
    wait(lambda: p.kinds(1)[-1] == "pushed" and followed(w))
    settled(w)
    assert not p.pull(1)["merged"], "the last head had checks, so this one waits for them"
    status("failure", head)
    settled(w)
    assert not p.pull(1)["merged"]
    status("success", head)
    wait(lambda: p.kinds(1)[-1] == "head-deleted")
    assert p.kinds(1)[-2:] == ["merged", "head-deleted"] and p.git("log", "-1", "--format=%s|%cn", p.tip()) == "By itself|bob"
    assert "refs/heads/fix" not in w.refs(p.id)
    # Whoever lost the right does not merge any more.
    head = p.write("fix2", {"b.txt": "2\n"}, push=True)
    status("pending", head)
    p.open("fix2")
    p.merge(2, want=201, merge_when_checks_succeed=True, who="carol")
    w.ask("bob", "PUT", f"{p.path}/collaborators/carol", {"permission": "read"}, 204)
    status("success", head)
    wait(lambda: p.kinds(2)[-1] == "auto-merge-ended")
    assert p.timeline(2)[-1][2] == {"reason": "rights"} and not p.pull(2)["merged"]
    # A way to merge that was switched off does not wait for the day when it is switched on again.
    status("pending", head)
    p.merge(2, "rebase", want=201, merge_when_checks_succeed=True)
    w.ask("bob", "PATCH", p.path, {"allow_rebase": False}, 200)
    status("success", head)
    wait(lambda: p.kinds(2)[-1] == "auto-merge-ended")
    assert p.timeline(2)[-1][2] == {"reason": "method"} and not p.pull(2)["merged"] and w.query("SELECT count(*) FROM auto_merges") == [(0,)]
    p.check()


def nothing_changes_during_a_merge(w):
    """Git may have merged it already, and only the database does not know yet."""
    p = Place(w, "during")
    head = p.write("fix", {"a": "1\n"}, push=True)
    p.open("fix")
    p.ask("POST", f"statuses/{head}", {"context": "test", "state": "pending"}, 201)
    p.merge(1, want=201, merge_when_checks_succeed=True)
    wait(lambda: followed(w))
    [(issue,)] = w.query("SELECT issue_id FROM merge_requests")
    [(by,)] = w.query("SELECT id FROM accounts WHERE name = 'bob'")
    # As a merge leaves it between Git and the database.
    push = execute(w, "INSERT INTO pushes (repository_id, account_id, via, started_at, state) VALUES (?, ?, 'api', 1, 'done')", p.id, by)
    execute(w, "INSERT INTO merge_intents (push_id, issue_id, method, head_commit, new_target) VALUES (?, ?, 'merge', ?, ?)", push, issue, head, head)
    assert p.ask("DELETE", "issues/1", want=409) and p.ask("DELETE", "pulls/1/merge", want=409)
    assert w.query("SELECT deleted_at FROM issues WHERE id = ?", issue) == [(None,)] and w.query("SELECT count(*) FROM auto_merges") == [(1,)]
    execute(w, "DELETE FROM merge_intents WHERE push_id = ?", push)
    execute(w, "DELETE FROM pushes WHERE id = ?", push)
    p.ask("DELETE", "pulls/1/merge", want=204)
    p.ask("DELETE", "issues/1", want=204)
    p.check()


def taken_back_in_time(w):
    """Whoever is told that it does not merge by itself any more can rely on it, however close it was."""
    p = Place(w, "back")
    kept = 0
    for n in range(1, 13):
        head = p.write(f"b{n}", {f"b{n}": "1\n"}, push=True)
        p.open(f"b{n}")
        p.ask("POST", f"statuses/{head}", {"context": "test", "state": "pending"}, 201)
        p.merge(n, want=201, merge_when_checks_succeed=True)
        p.ask("POST", f"statuses/{head}", {"context": "test", "state": "success"}, 201)
        time.sleep(n * 0.02)
        status, _, _ = w.raw("DELETE", f"/api/v1/{p.path}/pulls/{n}/merge", None, Authorization="token " + w.tokens["bob"])
        assert status in (204, 404, 409), status
        if status == 204:
            kept += 1
            settled(w)
            assert p.kinds(n)[-1] == "auto-merge-ended" and not p.pull(n)["merged"], (n, p.kinds(n))
        else:
            wait(lambda: p.kinds(n)[-1] == "merged")
    print(f"        {kept} of 12 taken back", flush=True)
    p.check()


def earlier_heads_come_back(w):
    """What a push replaced is still shown, so the refs that keep it are made again after a disk lost them."""
    p = Place(w, "earlier")
    first = p.write("fix", {"a": "1\n"}, push=True)
    p.open("fix")
    p.git("checkout", "-q", "main")
    p.git("branch", "-q", "-D", "fix")
    second = p.write("fix", {"a": "2\n"})
    p.push("+fix")
    wait(lambda: w.query("SELECT head_version FROM merge_requests") == [(2,)])
    git = ("git", f"--git-dir={w.directory(p.id)}")
    w.server.stop()
    subprocess.run([*git, "update-ref", "-d", "refs/blood-source/heads/1/1"], check=True)
    w.start()
    wait(lambda: subprocess.run([*git, "rev-parse", "-q", "--verify", "refs/blood-source/heads/1/1"], capture_output=True, text=True).stdout.strip() == first)
    assert subprocess.run([*git, "rev-parse", "refs/pull/1/head"], capture_output=True, text=True, check=True).stdout.strip() == second
    # Also those of one that was deleted, as long as it can come back.
    p.ask("DELETE", "issues/1", want=204)
    w.server.stop()
    names = {"refs/blood-source/heads/1/1": first, "refs/blood-source/heads/1/2": second, "refs/pull/1/head": second}
    for name in names:
        subprocess.run([*git, "update-ref", "-d", name], check=True)
    w.start()
    for name, head in names.items():
        wait(lambda: subprocess.run([*git, "rev-parse", "-q", "--verify", name], capture_output=True, text=True).stdout.strip() == head)
    p.check()


def a_killed_server_still_merges_by_itself(w):
    """The check turns green, the server dies before it merges, and the next one merges exactly once."""
    p = Place(w, "green")
    for n in range(1, 7):
        head = p.write(f"g{n}", {f"g{n}": "1\n"}, push=True)
        p.open(f"g{n}")
        execute(w, "INSERT INTO commit_statuses (repository_id, commit_id, context, state, created_at) VALUES (?, ?, 'test', 'pending', 1)", p.id, head)
        p.merge(n, "squash", want=201, merge_when_checks_succeed=True)
        wait(lambda: followed(w))
        assert not p.pull(n)["merged"]
        # First without a server at all, then while it works on it: kills after more and more time.
        if n == 1:
            w.server.kill()
            execute(w, "INSERT INTO commit_statuses (repository_id, commit_id, context, state, created_at) VALUES (?, ?, 'test', 'success', 2)", p.id, head)
            execute(w, "INSERT INTO events (kind, repository_id, happened_at, detail) VALUES ('status.created', ?, 1, '{}')", p.id)
        else:
            p.ask("POST", f"statuses/{head}", {"context": "test", "state": "success"}, 201)
            time.sleep((n - 2) * 0.08)
            w.server.kill()
        w.start()
        wait(lambda: p.kinds(n)[-1] == "merged")
        settled(w)
        assert p.kinds(n) == ["auto-merge", "merged"] and w.query("SELECT count(*) FROM auto_merges") == [(0,)]
        assert len(p.git("log", "--format=%H", "--fixed-strings", f"--grep=(!{n})", p.tip()).split()) == 1
    assert [k for k, _ in p.events()].count("merge.merged") == 6
    p.check()


def deleted_for_good(w):
    """With a merge request that is purged go the refs that lead to its commits, and no others."""
    p = Place(w, "purged")
    for name in ("one", "two"):
        p.write(name, {name: "1\n"}, push=True)
        p.open(name)
    git = ("git", f"--git-dir={w.directory(p.id)}")
    head = subprocess.run([*git, "rev-parse", "refs/pull/1/head"], capture_output=True, text=True, check=True).stdout.strip()
    # A number that this database never gave: the Git of a backup can be newer.
    subprocess.run([*git, "update-ref", "refs/pull/99/head", head], check=True)
    p.ask("DELETE", "issues/1", want=204)

    def refs():
        out = subprocess.run([*git, "for-each-ref", "--format=%(refname)", "refs/pull", "refs/blood-source/heads"], capture_output=True, text=True, check=True).stdout
        return sorted(out.split())

    left = ["refs/blood-source/heads/2/1", "refs/pull/2/head", "refs/pull/99/head"]
    assert refs() == sorted([*left, "refs/blood-source/heads/1/1", "refs/pull/1/head"]), "it can still come back"
    w.server.stop()
    execute(w, "UPDATE issues SET purge_after = 1 WHERE number = 1 AND repository_id = ?", p.id)
    trust_the_clock(w.data)
    execute(w, "UPDATE schedules SET next_at = 0 WHERE kind = 'cleanup'")
    w.start()
    wait(lambda: refs() == left)
    p.ask("GET", "pulls/1", want=404)
    subprocess.run([*git, "update-ref", "-d", "refs/pull/99/head"], check=True)
    p.check()


def both_formats(test):
    return [(f"{test.__name__} ({f})", lambda w, f=f: test(w, f)) for f in FORMATS]


def main():
    words = sys.argv[1:]
    if words and Path(words[0]).is_file():
        accounts.BINARY = Path(words.pop(0)).resolve()
    if not accounts.BINARY.is_file():
        sys.exit(__doc__)
    if not SSHD:
        sys.exit("This test needs sshd: install openssh-server.")
    tests = [*both_formats(every_method), *both_formats(what_git_refuses), *both_formats(blanks_can_be_ignored), *both_formats(races)]
    tests += [(t.__name__, t) for t in (opening, lists_and_reading, following, branches, merged_by_hand, closing_issues, waiting_for_others, waiting_for_another_repository, forks, blanks_change_during_a_look,
                                        nobody_gives_away_what_is_not_theirs,
                                        strangers_learn_nothing, automatically, nothing_changes_during_a_merge, taken_back_in_time,
                                        earlier_heads_come_back, deleted_for_good, a_killed_server_still_merges_by_itself,
                                        private_commits_stay_private, made_private, without_the_author, secret_from_one_moment_on, orders_end_with_their_token,
                                        orders_end_with_the_words, orders_end_with_another_token, tokens_close_what_they_may, nobody_closes_what_they_cannot_see, handed_over,
                                        merged_by_hand_by_the_rules, nothing_is_kept_in_vain, rights_survive_kills, copying_goes_one_way)]
    tests = [(name, test) for name, test in tests if not words or any(word in name for word in words)]
    top = Path(tempfile.mkdtemp(prefix="bs-merges-"))

    def run(number, name, test):
        place = top / str(number)
        place.mkdir()
        begin = time.monotonic()
        w = World(place, people=("ada", "bob", "carol"))
        try:
            w.start()
            test(w)
            w.check_restart(repairs=True, repeated_kills=test in (rights_survive_kills, a_killed_server_still_merges_by_itself))
        except BaseException:
            print(f"FAILED  {name}\n{traceback.format_exc()}", flush=True)
            if w.server:
                print(w.server.state(), flush=True)
                print("        " + "\n        ".join(json.dumps(line) for line in w.server.problems()[-5:]), flush=True)
            return False
        finally:
            w.close()
        print(f"ok      {name.replace('_', ' ')} ({time.monotonic() - begin:.1f} s)", flush=True)
        shutil.rmtree(place, ignore_errors=True)
        return True

    with concurrent.futures.ThreadPoolExecutor(SIDE_BY_SIDE) as pool:
        results = list(pool.map(lambda job: run(job[0], *job[1]), enumerate(tests)))
    if not all(results) or not results:
        sys.exit(f"{results.count(False)} of {len(results)} tests failed. Their data is in {top}")
    shutil.rmtree(top, ignore_errors=True)
    print(f"ok      {len(results)} tests", flush=True)
    if not words:
        others = [subprocess.Popen([sys.executable, Path(__file__).with_name(name), accounts.BINARY]) for name in ("full_disk.py", "torment.py")]
        if any([other.wait() for other in others]):
            sys.exit("A full disk or a kill did harm, see above.")


if __name__ == "__main__":
    main()
