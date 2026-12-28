#!/usr/bin/env python3
"""Save pages of a wiki on a disk that is full, or nearly: tests/wiki/full_disk.py [binary]

As in tests/merges/full_disk.py, a little more is free before each step, from nothing at all, page by page, until saving works. Each time
a page that was confirmed is there, any other is as it was or as it was meant to be, and with room again saving works, sometimes
with the same server and sometimes after a `kill -9`. The same for the first page, which makes the wiki.
"""

import base64
import collections
import concurrent.futures
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from git.world import FORMATS, World  # noqa: E402
from lfs.world import until  # noqa: E402
from merges.full_disk import PAGE, STEPS, Disk, enter_namespace  # noqa: E402


class Full:
    def __init__(self, top, format):
        top.mkdir()
        self.format, self.counts = format, collections.Counter()
        self.disk = Disk(top / "data")
        self.w = World(top, people=("bob",), ssh=False)
        self.w.start()
        self.w.ask("bob", "POST", "user/hooks", {"type": "forgejo", "active": True, "events": ["wiki"],
                   "config": {"url": "http://hooks.example/", "content_type": "json"}}, 201)

    def deliveries(self, expected):
        """One delivery for each change in Git, including those made when the disk filled."""
        def counts():
            return self.w.query("SELECT count(*), count(DISTINCT event_id) FROM webhook_deliveries WHERE event = 'wiki'")[0]
        until(lambda: counts()[0] >= expected, state=counts)
        assert counts() == (expected, expected), counts()

    def save(self, repository, title, text, page=None):
        body = json.dumps({"title": title, "content_base64": base64.b64encode(text.encode()).decode()})
        path = f"/api/v1/repos/bob/{repository}/wiki/" + (f"page/{page}" if page else "new")
        try:
            return self.w.raw("PATCH" if page else "POST", path, body, Authorization="token " + self.w.tokens["bob"], Content_Type="application/json")[0]
        except OSError:
            return 0

    def text(self, id, title):
        """What Git has, or None."""
        r = self.w.git(None, f"--git-dir={self.w.directory(id)}", "cat-file", "blob", f"refs/heads/main:{title}.md", ok=None)
        return r.stdout if r.returncode == 0 else None

    def wiki(self, repository):
        rows = self.w.query("SELECT w.id FROM repositories w JOIN repositories r ON r.id = w.wiki_of WHERE r.name = ?", repository)
        assert len(rows) <= 1, "there are two wikis"
        return rows[0][0] if rows else None

    def again(self, step):
        """Room again: for the same server, or for the next one after a kill."""
        if step % 3 == 2:
            self.w.server.kill()
            self.disk.free()
            self.w.start()
            self.counts["restarts"] += 1
        else:
            self.disk.free()
        assert self.w.server.process.poll() is None, "the server ended"

    def changes(self):
        self.w.create("tool", object_format_name=self.format)
        assert self.save("tool", "Home", "text 0") == 201
        id, now = self.wiki("tool"), "text 0"
        for step, pages in enumerate(STEPS):
            # The log of the database keeps the room it once had, so that is taken away first.
            self.w.server.stop()
            self.w.start()
            self.disk.leave(pages * PAGE)
            wanted = f"text {step + 1}"
            status = self.save("tool", "Home", wanted, "Home")
            there = self.text(id, "Home")
            assert there in (now, wanted) and (status != 200 or there == wanted), (pages, status, there)
            self.counts["saved" if status == 200 else "saved, and the answer was an error" if there == wanted else "refused, nothing changed"] += 1
            self.again(step)
            status = self.save("tool", "Home", wanted, "Home")
            assert status == 200, (pages, status, self.w.server.problems()[-3:])
            now = wanted
            assert self.text(id, "Home") == now
        self.w.check(id)
        self.deliveries(1 + len(STEPS))

    def firsts(self):
        for step, pages in enumerate(STEPS[::2]):
            name = f"r{step}"
            self.w.create(name, object_format_name=self.format)
            self.disk.leave(pages * PAGE)
            status = self.save(name, "Home", "home")
            id = self.wiki(name)
            assert status != 201 or (id and self.text(id, "Home") == "home"), pages
            self.counts["made" if status == 201 else "not made"] += 1
            self.again(step)
            status = self.save(name, "Home", "home")
            assert status in (201, 400), (pages, status, self.w.server.problems()[-3:])
            assert self.text(self.wiki(name), "Home") == "home"
            self.w.check(self.wiki(name))
            assert self.save(name, "Home", "more", "Home") == 200
            self.w.check(self.wiki(name))
        self.deliveries(2 * len(STEPS[::2]))
        # What a full disk left half made is gone at the next start.
        self.w.server.stop()
        self.w.start()
        known = {k for (k,) in self.w.query("SELECT storage_key FROM repositories UNION SELECT storage_key FROM purges")}
        assert {p.name.removesuffix(".git") for p in (self.w.data / "repositories").glob("??/*.git")} <= known

    def close(self):
        self.w.close()
        self.disk.close()


def main():
    if len(sys.argv) > 1:
        accounts.BINARY = Path(sys.argv[1]).resolve()
    if not accounts.BINARY.is_file():
        sys.exit(__doc__)
    if sys.argv[2:] != ["inside"]:
        enter_namespace(__file__)
        if os.environ.get("CI"):
            sys.exit("This test needs `unshare -Urm` or sudo without a password.")
        print("SKIPPED the tests of a full disk: they need `unshare -Urm` or sudo without a password", flush=True)
        return
    top, counts = Path(tempfile.mkdtemp(prefix="bs-wiki-full-")), collections.Counter()

    def run(job):
        n, what = job
        full = Full(top / str(n), FORMATS[n % 2])
        try:
            what(full)
            return full.counts
        except BaseException:
            print(json.dumps(full.w.server.problems()[-5:], indent=1), flush=True)
            raise
        finally:
            full.close()

    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        for one in pool.map(run, enumerate((Full.changes, Full.firsts))):
            counts += one
    shutil.rmtree(top, ignore_errors=True)
    for word, count in sorted(counts.items()):
        print(f"        {count:5} {word}")
    assert counts["refused, nothing changed"] > 5 and counts["saved"] > 10 and counts["not made"] > 3, "the disk was not full at the right moments"
    print("ok      a full disk leaves no half page")


if __name__ == "__main__":
    main()
