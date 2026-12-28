"""The heads of merge requests: nothing but refs/pull and refs/blood-source/heads leads to some of them."""

import json
import os
import shutil

import harness as h
import ops
import repos
from test_doctor import findings, problem
from test_maintenance import maintain, with_data


def said(data, *more, code=0):
    return findings(data, *more, code=code).get("repositories", [])


def counted(test, format=None):
    """With the commits counted, as a server that ran for a moment has done it."""
    def inner(top, data, there):
        ops.run("activity", "rebuild", "--data", data)
        return test(top, data, there)

    return with_data(inner, format=format)


def propose(data, r, number, heads):
    """A merge request with a head for each version, as the server leaves it."""
    db = repos.connect(data)
    issue = db.execute("INSERT INTO issues (repository_id, number, is_merge, title, author_id, created_at, updated_at) VALUES (?, ?, 1, 'm', 1, 1, 1)", (r.id, number)).lastrowid
    db.execute("INSERT INTO merge_requests (issue_id, base_branch, head_repository_id, head_branch, merge_base, head_commit, head_version) VALUES (?, 'main', ?, 'gone', ?, ?, ?)",
               (issue, r.id, heads[0], heads[-1], len(heads)))
    for n in range(1, len(heads)):
        db.execute("INSERT INTO timeline (issue_id, kind, actor_id, created_at, updated_at, detail) VALUES (?, 'pushed', 1, 1, 1, ?)",
                   (issue, json.dumps({"old": heads[n - 1], "new": heads[n], "forced": True, "version": n + 1, "commits": None})))
    db.close()
    for n, head in enumerate(heads):
        repos.git("-C", r.path, "update-ref", f"refs/blood-source/heads/{number}/{n + 1}", head)
    repos.git("-C", r.path, "update-ref", f"refs/pull/{number}/head", heads[-1])


def loose_heads(r, count):
    """Commits that are in the repository and on no branch of it."""
    out = []
    main = repos.git("-C", r.work, "rev-parse", "HEAD")
    for n in range(count):
        repos.git("-C", r.work, "reset", "-q", "--hard", main)
        out.append(r.commit(60 + n))
        repos.git("-C", r.path, "fetch", "-q", r.work, out[-1])
    repos.git("-C", r.work, "reset", "-q", "--hard", main)
    return out


@repos.in_each_format
def heads_are_kept_copied_and_missed(format):
    def test(top, data, there):
        r = there[0]
        heads = loose_heads(r, 3)
        propose(data, r, 1, heads[:2])
        propose(data, r, 2, heads[2:])
        before = repos.refs(r.path)
        assert [level for level, _ in said(data)] == ["ok"], said(data)
        # Maintenance keeps them, however old they are.
        for folder, _, names in os.walk(r.path + "/objects"):
            for name in names:
                os.utime(f"{folder}/{name}", (1, 1))
        assert maintain(data, "--full")[0]["result"] == "done" and maintain(data, "--full")[0]["result"] == "done"
        assert repos.refs(r.path) == before
        for head in heads:
            repos.git("-C", r.path, "cat-file", "-e", head)
        repos.fsck(r.path)
        # A backup has them, and so has what is restored from it.
        os.mkdir(top + "/b")
        good = ops.answer("backup", top + "/b", "--data", data)
        assert not good["damaged"] and ops.answer("backup", "verify", good["path"])["ok"]
        ops.run("restore", good["path"], "--data", top + "/new")
        assert repos.refs(repos.copy_checked(r, top + "/new")) == before
        # So does the one that a push replaced, and nothing else knows of it.
        repos.git("-C", r.path, "update-ref", "-d", "refs/blood-source/heads/1/1")
        problem({"repositories": said(data, code=3)}, "repositories", '"refs/blood-source/heads/1/1"')
        made = ops.answer("backup", top + "/b", "--data", data, code=3)
        assert '"refs/blood-source/heads/1/1"' in made["damaged"][0]["reason"], made
        repos.git("-C", r.path, "update-ref", "refs/blood-source/heads/1/1", heads[0])
        # The ref that people fetch is gone, and the commit is not: the server makes it again.
        repos.git("-C", r.path, "update-ref", "-d", "refs/pull/1/head")
        notes = said(data)
        assert [level for level, _ in notes] == ["note"] and "ann/one" in notes[0][1] and "Start the server" in notes[0][1], notes
        assert not ops.answer("backup", top + "/b", "--data", data)["damaged"]
        # Nothing leads to it any more.
        repos.git("-C", r.path, "update-ref", "-d", "refs/blood-source/heads/1/2")
        problem({"repositories": said(data, code=3)}, "repositories", '"refs/pull/1/head"')
        made = ops.answer("backup", top + "/b", "--data", data, code=3)
        assert [d["name"] for d in made["damaged"]] == ["ann/one"] and '"refs/pull/1/head"' in made["damaged"][0]["reason"], made
        shutil.rmtree(top + "/new")

    return counted(test, format=format)


def a_replaced_commit_is_no_difference():
    """A push that forced a branch leaves the old commit in a ref of the server. That is no news for doctor."""

    def test(top, data, there):
        r = there[0]
        r.commit(50)
        r.push("side")
        repos.git("-C", r.work, "reset", "-q", "--hard", "HEAD~1")
        r.push("side", source="HEAD", force=True)
        assert [level for level, _ in said(data)] == ["ok"], said(data)

    return counted(test)


if __name__ == "__main__":
    h.main([heads_are_kept_copied_and_missed, a_replaced_commit_is_no_difference])
