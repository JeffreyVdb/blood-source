#!/usr/bin/env python3
"""Publish and upload on a disk that is full, or nearly: tests/releases/full_disk.py [binary]

The data directory is on a small tmpfs, and before each step a little more of it is free, from nothing at all, in steps, until
everything works. Each time a release is either published with its tag or it is what it was, a file is there as a whole or not at
all, and with room again the same works, with the same server or after a `kill -9`.
"""

import collections
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from lfs.world import World, sha, until  # noqa: E402
from merges.full_disk import PAGE, STEPS, Disk, enter_namespace  # noqa: E402

PLACE = "api/v1/repos/bob/tool/releases"


def publishing(top, counts):
    disk = Disk(top / "data")
    w = World(top, ssh=False, config="[large_files]\nkeep_free_mb = 0\n")

    def ask(method, path="", body=None):
        raw = isinstance(body, bytes)
        status, text, _ = w.call(method, PLACE + path, body if raw or body is None else json.dumps(body), "bob",
                                 headers={"Content-Type": "application/octet-stream" if raw else "application/json"})
        return status, json.loads(text) if text else None

    def agree():
        tags = {name for name in w.check(repository) if name.startswith("refs/tags/")}
        assert tags == {f"refs/tags/{t}" for (t,) in w.query("SELECT tag FROM releases WHERE is_draft = 0")}, tags
    try:
        w.start()
        repository = w.create("tool")["id"]
        w.git("bob", "push", "-q", w.url("bob/tool", "bob", "http"), "main", cwd=w.make())
        for step, pages in enumerate(STEPS):
            data = os.urandom(10 * PAGE)
            status, draft = ask("POST", "", {"tag_name": f"v{step}", "draft": True})
            assert status == 201, (pages, status, draft)
            here = f"/{draft['id']}"
            # A server that stops shortens the log of the database, so every page that it needs has to be found.
            w.restart()
            disk.leave(pages * PAGE)
            uploaded, said = ask("POST", f"{here}/assets?name=a", data)
            assert uploaded in (201, 500, 503, 507), (pages, uploaded, said)
            counts["uploaded" if uploaded == 201 else f"uploading: {uploaded} {said['message']}"] += 1
            published, said = ask("PATCH", here, {"draft": False})
            assert published in (200, 500, 503, 507), (pages, published, said)
            counts["published" if published == 200 else f"publishing: {published} {said['message']}"] += 1
            if step % 3 == 2:
                w.server.kill()
                disk.free()
                w.start()
                ask("GET", here)
                counts["restarts"] += 1
            else:
                disk.free()
            # A full disk can leave the publication announced but its outcome unknown. Until the
            # server has checked the tag and settled it, the release and its files cannot change.
            until(lambda: w.query("SELECT count(*) FROM release_intents") == [(0,)], 60)
            files = w.query("SELECT a.name, a.sha256 FROM attachments a JOIN attachment_uses u ON u.attachment_id = a.id WHERE u.release_id = ?", draft["id"])
            assert files == ([("a", sha(data))] if uploaded == 201 else []), files
            assert not list((w.data / "large-files" / "tmp").iterdir()), "something half is left"
            if uploaded != 201:
                status, said = ask("POST", f"{here}/assets?name=a", data)
                assert status == 201, (pages, status, said)
            status, now = ask("GET", here)
            assert status == 200, (pages, status, now)
            assert published != 200 or not now["draft"], "a publication that was confirmed is lost"
            if now["draft"]:
                status, said = ask("PATCH", here, {"draft": False})
                assert status == 200, (pages, status, said)
            assert w.call("GET", f"bob/tool/releases/download/v{step}/a", None, "bob")[1] == data
            agree()
    except BaseException:
        print(json.dumps(w.server.problems()[-5:], indent=1), flush=True)
        raise
    finally:
        w.close()
        disk.close()


def main():
    if len(sys.argv) > 1:
        accounts.BINARY = Path(sys.argv[1]).resolve()
    if not accounts.BINARY.is_file():
        sys.exit(__doc__)
    if sys.argv[2:] != ["inside"]:
        enter_namespace(__file__)
        sys.exit("This test needs unprivileged user and mount namespaces.")
    top, counts = Path(tempfile.mkdtemp(prefix="bs-release-full-")), collections.Counter()
    publishing(top, counts)
    shutil.rmtree(top, ignore_errors=True)
    for word, count in sorted(counts.items()):
        print(f"        {count:5} {word}")
    for done, not_done in (("uploaded", "uploading"), ("published", "publishing")):
        assert counts[done] > 0 and sum(n for word, n in counts.items() if word.startswith(not_done)) > 0, "the disk was not full at the right moments"
    print("ok      a full disk leaves no half release")


if __name__ == "__main__":
    main()
