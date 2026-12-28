#!/usr/bin/env python3
"""Small pictures in place of large ones: tests/lfs/previews.py [binary] [name...]. run.py runs them too."""

import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from lfs.pictures import png, size_of, turned  # noqa: E402
from lfs.world import Case, pointer  # noqa: E402


PEOPLE = ("ada", "bob", "carol", "dave")


class Previews(Case):
    def media(self, w, name, edge=320, who="bob", repo="bob/tool", **more):
        return w.call("GET", f"api/v1/repos/{repo}/media/{name}?preview={edge}", who=who, **more)

    def kept(self, w):
        return sorted(p for p in (w.data / "cache" / "previews").rglob("*") if p.is_file())

    def test_a_small_picture(self):
        w = self.world(ssh=False)
        w.create("tool")
        whole = png(1600, 1200)
        w.contents("bob/tool", "a.png", whole)
        for edge, long in ((1, 160), (160, 160), (300, 320), (640, 640), (99999, 1280), ("many", 640)):
            status, small, headers = self.media(w, "a.png", edge)
            self.assertEqual((status, size_of(small), headers["Content-Type"]), (200, ("jpeg", long, long * 3 // 4), "image/jpeg"))
            self.assertIn("sandbox", headers["Content-Security-Policy"])
        self.assertEqual(len(self.kept(w)), 4)
        # The page has the same, and a client that knows it does not get it twice.
        status, again, headers = w.call("GET", "bob/tool/media/branch/main/a.png?preview=320", headers={"Authorization": "Bearer " + w.tokens["bob"]})
        self.assertEqual((status, size_of(again)), (200, ("jpeg", 320, 240)))
        self.assertEqual(self.media(w, "a.png", headers={"If-None-Match": headers["ETag"]})[:2], (304, b""))
        self.assertEqual(w.call("GET", "api/v1/repos/bob/tool/media/a.png", who="bob")[1], whole)
        # What shows through stays so, and small ones stay as they are.
        w.contents("bob/tool", "clear.png", png(800, 400, alpha=100))
        w.contents("bob/tool", "tiny.png", png(20, 10))
        self.assertEqual(size_of(self.media(w, "clear.png")[1]), ("png", 320, 160))
        self.assertEqual(self.media(w, "tiny.png")[1], png(20, 10))
        # A camera that was held upright.
        w.contents("bob/tool", "up.jpg", turned(self.media(w, "a.png", 640)[1], 6))
        self.assertEqual(size_of(self.media(w, "up.jpg")[1]), ("jpeg", 240, 320))

    def test_large_files(self):
        w = self.world(ssh=False)
        w.create("tool")
        whole = png(3000, 2000)
        w.upload("bob/tool", whole)
        w.contents("bob/tool", "a.png", pointer(whole))
        self.assertEqual(size_of(self.media(w, "a.png")[1]), ("jpeg", 320, 213))
        lost = png(3001, 2000)
        w.contents("bob/tool", "lost.png", pointer(lost))
        self.assertEqual(self.media(w, "lost.png")[1], pointer(lost))

    def test_who_may_see_it(self):
        w = self.world(people=PEOPLE, ssh=False)
        w.create("tool")
        w.create("other", who="carol")
        whole = png(1000, 1000)
        w.contents("bob/tool", "a.png", whole)
        w.contents("carol/other", "a.png", whole, who="carol")
        self.assertEqual(self.media(w, "a.png")[0], 200)
        for who in ("dave", None):
            here, nowhere = (self.media(w, name, who=who, repo=repo) for name, repo in (("a.png", "bob/tool"), ("a.png", "bob/none")))
            self.assertEqual(here[0], 404)
            self.assertEqual(here[:2], nowhere[:2])
        # What one repository has made does not tell the other one anything.
        before = len(self.kept(w))
        self.assertEqual(self.media(w, "a.png", who="carol", repo="carol/other")[0], 200)
        self.assertEqual(len(self.kept(w)), before + 1)

    def test_hostile_pictures(self):
        w = self.world(ssh=False)
        w.create("tool")
        good = png(1000, 1000)
        start = good[:len(good) - 60]
        bad = {
            "cut.png": start,
            "claims.png": png(8, 8, claims=(30000, 30000)),
            "claims-less.png": png(4000, 4000, claims=(6000, 6000)),
            "bomb.png": png(20000, 20000),
            "head.jpg": b"\xff\xd8\xff\xe1\xff\xff" + bytes(1000),
            "gif.gif": b"GIF89a\xff\xff\xff\xff\xf7\0\0" + bytes(2000),
            "webp.webp": b"RIFF\xff\xff\xff\x7fWEBPVP8L" + b"\xff" * 2000,
        }
        for name, data in bad.items():
            w.contents("bob/tool", name, data)
        for _ in range(2):
            for name, data in bad.items():
                with self.subTest(name=name):
                    status, got, headers = self.media(w, name)
                    self.assertEqual((status, got), (200, data))
        self.assertEqual({p.stat().st_size for p in self.kept(w)}, {0})
        # Larger ones are not sent instead.
        w.contents("bob/tool", "text.png", b"no picture" * 400_000)
        w.contents("bob/tool", "behind.png", good + bytes(3_100_000))
        self.assertEqual(self.media(w, "behind.png")[0], 404)
        self.assertEqual(self.media(w, "text.png")[0], 404)
        self.assertEqual(w.server.problems(), [])

    def test_a_cache_that_is_gone_or_damaged(self):
        w = self.world(ssh=False)
        w.create("tool")
        w.contents("bob/tool", "a.png", png(1000, 1000))
        first = self.media(w, "a.png")[1]
        [file] = self.kept(w)
        for damage in (lambda: file.write_bytes(bytes(file.stat().st_size)), lambda: file.write_bytes(b"x"), file.unlink):
            damage()
            self.assertEqual(self.media(w, "a.png")[1], first)
            self.assertEqual(self.kept(w), [file])
        # A link in its place is not followed.
        outside = w.work / "outside"
        outside.write_bytes(b"mine")
        file.unlink()
        file.symlink_to(outside)
        self.assertEqual(self.media(w, "a.png")[1], first)
        self.assertEqual(outside.read_bytes(), b"mine")

    def test_many_at_once(self):
        """Everybody gets theirs, and nobody waits for them who wants something else."""
        w = self.world(ssh=False)
        w.create("tool")
        names = [f"{n}.png" for n in range(12)]
        for n, name in enumerate(names):
            w.contents("bob/tool", name, png(2000, 2000 + n))
        got = {}
        threads = [threading.Thread(target=lambda name=name: got.update({name: self.media(w, name)[0]})) for name in names]
        for t in threads:
            t.start()
        self.assertEqual(w.call("GET", "api/v1/version")[0], 200)
        for t in threads:
            t.join()
        self.assertEqual(got, {name: 200 for name in names})
        self.assertEqual(w.server.problems(), [])


if __name__ == "__main__":
    accounts.main(__name__)
