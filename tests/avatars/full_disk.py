#!/usr/bin/env python3
"""Upload pictures while the disk is full, or nearly: tests/avatars/full_disk.py [binary]

As in tests/merges/full_disk.py, a little more is free before each step, until it works. Each time the picture is the one before or
the new one, whole, and the new one if the server said so.
"""

import base64
import collections
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from git.world import World  # noqa: E402
from lfs.pictures import noise, size_of  # noqa: E402
from merges.full_disk import PAGE, STEPS, Disk, enter_namespace  # noqa: E402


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
    counts = collections.Counter()
    with tempfile.TemporaryDirectory(prefix="bs-avatars-full-", ignore_cleanup_errors=True) as top:
        disk = Disk(Path(top) / "data")
        w = World(Path(top), people=("bob",), ssh=False)
        w.start()

        def send(side):
            body = json.dumps({"image": base64.b64encode(noise(side, side)).decode()})
            try:
                return w.raw("POST", "/api/v1/user/avatar", body, Authorization="token " + w.tokens["bob"], Content_Type="application/json")[0]
            except OSError:
                return 0

        def there():
            [(picture,)] = w.query("SELECT picture FROM avatars")
            return size_of(picture)[1]

        try:
            now = 200
            assert send(now) == 204
            for step, pages in enumerate(STEPS):
                # The log of the database keeps the room it once had, so that is taken away first.
                w.server.stop()
                w.start()
                wanted = 201 + step
                disk.leave(pages * PAGE)
                status = send(wanted)
                assert there() in (now, wanted) and (status != 204 or there() == wanted), (pages, status, there())
                counts["saved" if status == 204 else "saved, and the answer was an error" if there() == wanted else "refused, nothing changed"] += 1
                if step % 3 == 2:
                    w.server.kill()
                    disk.free()
                    w.start()
                    assert there() in ((wanted,) if status == 204 else (now, wanted)), (pages, status, there())
                disk.free()
                assert w.server.process.poll() is None, "the server ended"
                assert send(wanted) == 204, w.server.problems()[-3:]
                now = wanted
                assert there() == now
            assert w.query("PRAGMA integrity_check") == [("ok",)]
        finally:
            w.close()
            disk.close()
    for word, count in sorted(counts.items()):
        print(f"        {count:5} {word}")
    assert counts["refused, nothing changed"] > 3 and counts["saved"] > 5, "the disk was not full at the right moments"
    print("ok      a full disk leaves no half picture")


if __name__ == "__main__":
    main()
