#!/usr/bin/env python3
"""Kill the server before each step of publishing, uploading and deleting for good: tests/releases/kills.py [binary]

The small library of tests/lfs/kills.py kills the server right before step 1, then before step 2, and so on until the work gets
done. A step is something that changes the files of releases or the log of the database. After each kill the server starts again,
and then:

- a release is published exactly if its tag was made, and Git, the table of refs and the history agree about the tag,
- a draft that was to be published is a draft still, with its text and its files, or it is published,
- a public release that gets another tag has all of what is new, or nothing of it, and `edited` is told once or never,
- every release and file that was confirmed is there, and doing the same again works.
"""

import concurrent.futures
import http.client
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from lfs.kills import Killed, build_shim, clean_up  # noqa: E402
from lfs.world import sha  # noqa: E402

PLACE = "api/v1/repos/bob/tool/releases"


class Publishing(Killed):
    def __init__(self, top, shim):
        super().__init__(top, shim)
        here = self.w.make()
        self.w.git("bob", "push", "-q", self.w.url("bob/tool", "bob", "http"), "main", cwd=here)
        self.head = self.w.git(None, "rev-parse", "main", cwd=here).stdout.strip()

    def ask(self, method, path="", body=None):
        """The status and the answer. 0 if the server gave none."""
        try:
            raw = isinstance(body, bytes)
            status, text, _ = self.w.call(method, PLACE + path, body if raw or body is None else json.dumps(body), "bob",
                                          headers={"Content-Type": "application/octet-stream" if raw else "application/json"})
        except (OSError, http.client.HTTPException):
            return 0, None
        return status, json.loads(text) if text else None

    def tags(self):
        return {name.removeprefix("refs/tags/") for name in self.w.check(self.ids["bob"]) if name.startswith("refs/tags/")}

    def agrees(self):
        """Every published release has its tag, and every tag a published release: nobody else makes tags here."""
        self.ask("GET")  # The first question to a repository finishes what was cut short.
        published = {tag for (tag,) in self.w.query("SELECT tag FROM releases WHERE is_draft = 0 AND deleted_at IS NULL")}
        assert self.tags() == published, (self.tags(), published)
        assert self.w.query("SELECT * FROM release_intents") == []
        assert self.w.query("SELECT count(*) FROM events WHERE kind = 'release.published'")[0][0] >= len(published)


def new_ones(k):
    """A release that is made with its tag."""
    def act(tag):
        return k.ask("POST", "", {"tag_name": tag, "name": tag, "body": "Text"})[0] == 201

    def again(tag, ended, name):
        assert ended or name, "the server refused it without a reason"
        k.agrees()
        there = [r["tag_name"] for r in k.ask("GET", "?limit=50")[1]]
        assert not ended or tag in there, "a release that was confirmed is lost"
        assert k.w.query("SELECT count(*) FROM releases WHERE is_draft = 1") == [(0,)], "a new one that was not published is still there"
        assert tag in there or act(tag)
        k.agrees()
    return k.every_step(lambda n: f"v{n}", act, again)


def drafts(k):
    """A draft with a file, whose text changes when it is published."""
    data = os.urandom(20_000)

    def prepare(n):
        status, r = k.ask("POST", "", {"tag_name": f"v{n}", "name": "Before", "draft": True, "tag_message": "Words"})
        assert status == 201 and k.ask("POST", f"/{r['id']}/assets?name=a", data)[0] == 201
        return r["id"]

    def act(id):
        return k.ask("PATCH", f"/{id}", {"draft": False, "name": "After"})[0] == 200

    def again(id, ended, name):
        assert ended or name
        k.agrees()
        status, r = k.ask("GET", f"/{id}")
        assert status == 200, "a draft is lost"
        assert not ended or not r["draft"], "a publication that was confirmed is lost"
        assert r["name"] == "After" if not r["draft"] else r["name"] in ("Before", "After"), r["name"]
        assert k.w.call("GET", f"attachments/{r['assets'][0]['uuid']}", None, "bob")[1] == data
        assert not r["draft"] or act(id)
        k.agrees()
    return k.every_step(prepare, act, again)


def moves(k):
    """A public release that gets another tag, another text and another picture, all at once or not at all."""
    def prepare(n):
        put = lambda name: json.loads(k.w.call("POST", f"api/blood-source/v1/repos/bob/tool/attachments?name={name}", name.encode(), "bob",  # noqa: E731
                                               headers={"Content-Type": "application/octet-stream"})[1])["uuid"]
        old, new = put(f"old{n}"), put(f"new{n}")
        status, r = k.ask("POST", "", {"tag_name": f"v{n}", "name": "Before", "body": f"/attachments/{old}"})
        assert status == 201
        return r["id"], n, old, new

    def act(given):
        id, n, _, new = given
        return k.ask("PATCH", f"/{id}", {"tag_name": f"w{n}", "name": "After", "body": f"/attachments/{new}", "prerelease": True})[0] == 200

    def again(given, ended, name):
        assert ended or name
        id, n, old, new = given
        k.ask("GET")
        status, r = k.ask("GET", f"/{id}")
        assert status == 200 and not r["draft"], "a public release is hidden or lost"
        now = (r["tag_name"], r["name"], r["body"], r["prerelease"])
        before, after = (f"v{n}", "Before", f"/attachments/{old}", False), (f"w{n}", "After", f"/attachments/{new}", True)
        assert now in (before, after), now
        assert not ended or now == after, "a change that was confirmed is lost"
        assert (f"w{n}" in k.tags()) == (now == after), "the tag and the release say different things"
        used = k.w.query("SELECT a.uuid FROM attachments a JOIN attachment_uses u ON u.attachment_id = a.id WHERE u.release_id = ?", id)
        assert used == [(old if now == before else new,)], used
        told = k.w.query("SELECT count(*) FROM events WHERE kind = 'release.edited' AND json_extract(detail, '$.release') = ?", id)
        assert told == [(int(now == after),)], told
        assert k.w.query("SELECT * FROM release_intents") == []
        assert now == after or act(given)
    return k.every_step(prepare, act, again)


def files(k):
    """A file of a release."""
    release = k.ask("POST", "", {"tag_name": "v1"})[1]["id"]
    [(version,)] = k.w.query("SELECT version FROM releases WHERE id = ?", release)
    confirmed = {}

    def act(given):
        name, data = given
        done = k.ask("POST", f"/{release}/assets?name={name}", data)[0] == 201
        if done:
            confirmed[name] = data
        return done

    def again(given, ended, step):
        assert ended or step
        there = {a["name"]: a for a in k.ask("GET", f"/{release}/assets")[1]}
        assert k.w.query("SELECT version FROM releases WHERE id = ?", release) == [(version + len(there),)]
        for name in there:
            [(sha256,)] = k.w.query("SELECT sha256 FROM attachments WHERE name = ?", name)
            assert sha(k.w.call("GET", f"bob/tool/releases/download/v1/{name}", None, "bob")[1]) == sha256, "a file of a release without its contents"
        for name, data in confirmed.items():
            assert k.w.call("GET", f"bob/tool/releases/download/v1/{name}", None, "bob")[1] == data, "a file is lost"
        assert given[0] in there or act(given)
    return k.every_step(lambda n: (f"f{n}", os.urandom(40_000)), act, again)


def gone(k):
    """The clean-up of a release that somebody deleted a month ago, and one that they deleted today."""
    def prepare(n):
        ids = []
        # A file in the notes of the one that goes, which an issue uses too.
        shared = json.loads(k.w.call("POST", "api/blood-source/v1/repos/bob/tool/attachments?name=s", b"shared", "bob", headers={"Content-Type": "application/octet-stream"})[1])["uuid"]
        assert k.w.call("POST", "api/v1/repos/bob/tool/issues", json.dumps({"title": "i", "body": f"/attachments/{shared}"}), "bob", headers={"Content-Type": "application/json"})[0] == 201
        for tag in ("old", "new", "kept"):
            status, r = k.ask("POST", "", {"tag_name": f"{tag}{n}", "body": f"/attachments/{shared}" if tag == "old" else ""})
            assert status == 201 and k.ask("POST", f"/{r['id']}/assets?name=a", tag.encode() * 100)[0] == 201
            ids.append(r["id"])
        for id in ids[:2]:
            assert k.ask("DELETE", f"/{id}")[0] == 204
        k.w.server.stop()
        k.w.change("UPDATE releases SET purge_after = 1 WHERE id = ?", ids[0])
        k.w.change("DELETE FROM tasks WHERE kind = 'cleanup'")
        k.start()
        return ids

    def again(ids, ended, name):
        k.w.run_task("cleanup")
        left = {id: files for id, files in k.w.query("SELECT r.id, (SELECT count(*) FROM attachment_uses u WHERE u.release_id = r.id) FROM releases r")}
        assert ids[0] not in left and left[ids[1]] == 1 and left[ids[2]] == 1, (ids, left)
        # Its file waits for the clean-up of attachments, and the issue has lost nothing.
        assert k.w.query("SELECT DISTINCT is_asset FROM attachments a WHERE NOT EXISTS (SELECT 1 FROM attachment_uses u WHERE u.attachment_id = a.id)") == [(1,)]
        assert k.w.query("SELECT count(*) FROM issues i WHERE NOT EXISTS (SELECT 1 FROM attachment_uses u WHERE u.issue_id = i.id)") == [(0,)]
        assert k.w.call("POST", f"api/blood-source/v1/repos/bob/tool/releases/{ids[1]}/undelete", None, "bob")[0] == 200
    return k.every_step(prepare, lambda ids: clean_up(k, ids, "cleanup"), again)


def main():
    if len(sys.argv) > 1:
        accounts.BINARY = Path(sys.argv[1]).resolve()
    if not accounts.BINARY.is_file():
        sys.exit(__doc__)
    top = Path(tempfile.mkdtemp(prefix="bs-release-kills-")).resolve()
    shim = build_shim(top)
    jobs = [j for j in (new_ones, drafts, moves, files, gone) if not sys.argv[2:] or j.__name__ in sys.argv[2:]]

    def run(job):
        k = Publishing(top / job.__name__, shim)
        began = time.monotonic()
        try:
            kills = job(k)
            print(f"ok      {job.__doc__.splitlines()[0]} {kills} kills in {time.monotonic() - began:.0f} s", flush=True)
            for what, n in sorted(k.steps.items()):
                print(f"        {n:5} before {what}")
            return kills > 0
        except BaseException:
            print(f"FAILED  {job.__name__} {k.steps} {k.w.server.problems()[-3:]}", flush=True)
            raise
        finally:
            k.close()
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        good = all(list(pool.map(run, jobs)))
    shutil.rmtree(top, ignore_errors=True)
    sys.exit(not good)


if __name__ == "__main__":
    main()
