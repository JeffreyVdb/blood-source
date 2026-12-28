#!/usr/bin/env python3
"""Publish and upload on a disk that is full, or nearly: tests/releases/full_disk.py [binary]

The data directory is on a small tmpfs, and before each step a little more of it is free, from nothing at all, page by page, until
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
from merges.full_disk import PAGE, Disk, enter_namespace  # noqa: E402

STEPS = [*range(0, 40), *range(40, 160, 16)]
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
        """Once the server has room, and whatever was cut short is finished."""
        until(lambda: w.query("SELECT count(*) FROM release_intents") == [(0,)], 60)
        tags = {name for name in w.check(repository) if name.startswith("refs/tags/")}
        assert tags == {f"refs/tags/{t}" for (t,) in w.query("SELECT tag FROM releases WHERE is_draft = 0")}, tags
    try:
        w.start()
        repository = w.create("tool")["id"]
        w.git("bob", "push", "-q", w.url("bob/tool", "bob", "http"), "main", cwd=w.make())
        for step, pages in enumerate(STEPS):
            data = os.urandom(10 * PAGE)
            status, draft = ask("POST", "", {"tag_name": f"v{step}", "draft": True})
            assert status == 201
            here = f"/{draft['id']}"
            # A server that stops shortens the log of the database, so every page that it needs has to be found.
            w.restart()
            disk.leave(pages * PAGE)
            uploaded, said = ask("POST", f"{here}/assets?name=a", data)
            counts["uploaded" if uploaded == 201 else f"uploading: {uploaded} {said['message']}"] += 1
            assert uploaded in (201, 500, 503, 507), said
            published, said = ask("PATCH", here, {"draft": False})
            counts["published" if published == 200 else f"publishing: {published} {said['message']}"] += 1
            assert published in (200, 500, 503, 507), said
            if step % 3 == 2:
                w.server.kill()
                disk.free()
                w.start()
                ask("GET", here)
                counts["restarts"] += 1
            else:
                disk.free()
            if step == 25 and published != 200:
                # Nobody asks again, and the server finishes it by itself. That takes a while, so once is enough.
                agree()
            else:
                # Somebody tries again at once. That finishes what was cut short.
                assert ask("PATCH", here, {"draft": False})[0] == 200
            files = w.query("SELECT a.name, a.sha256 FROM attachments a JOIN attachment_uses u ON u.attachment_id = a.id WHERE u.release_id = ?", draft["id"])
            assert files == ([("a", sha(data))] if uploaded == 201 else []), files
            assert not list((w.data / "large-files" / "tmp").iterdir()), "something half is left"
            if uploaded != 201:
                assert ask("POST", f"{here}/assets?name=a", data)[0] == 201
            status, now = ask("GET", here)
            assert status == 200
            assert published != 200 or not now["draft"], "a publication that was confirmed is lost"
            if now["draft"]:
                assert ask("PATCH", here, {"draft": False})[0] == 200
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
        if os.environ.get("CI"):
            sys.exit("This test needs `unshare -Urm` or sudo without a password.")
        print("SKIPPED the test of a full disk: it needs `unshare -Urm` or sudo without a password", flush=True)
        return
    top, counts = Path(tempfile.mkdtemp(prefix="bs-release-full-")), collections.Counter()
    publishing(top, counts)
    shutil.rmtree(top, ignore_errors=True)
    for word, count in sorted(counts.items()):
        print(f"        {count:5} {word}")
    for done, not_done in (("uploaded", "uploading"), ("published", "publishing")):
        assert counts[done] > 3 and sum(n for word, n in counts.items() if word.startswith(not_done)) > 3, "the disk was not full at the right moments"
    print("ok      a full disk leaves no half release")


if __name__ == "__main__":
    main()
