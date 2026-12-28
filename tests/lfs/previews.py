#!/usr/bin/env python3
"""Small pictures in place of large ones: tests/lfs/previews.py [binary] [name...]. run.py runs them too."""

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from lfs.pictures import png, size_of, turned  # noqa: E402
from lfs.world import Case, until  # noqa: E402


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

    def at_work(self, w):
        """The processes of this server that make a picture small."""
        out = []
        for p in Path("/proc").iterdir():
            try:
                if p.name.isdigit() and b"\0preview\0" in (p / "cmdline").read_bytes() and f"PPid:\t{w.server.process.pid}\n" in (p / "status").read_text():
                    out.append(int(p.name))
            except OSError:
                pass
        return out

    def test_the_process_is_shut_in(self):
        """It gets no more rights, and can open, write and start nothing."""
        p = subprocess.Popen([accounts.BINARY, "preview", "--edge", "320"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.addCleanup(p.kill)
        state = lambda pid=p.pid: dict(line.split(":\t", 1) for line in Path(f"/proc/{pid}/status").read_text().splitlines())  # noqa: E731
        # Its own filter is the last thing, on top of those that this test may run under.
        until(lambda: int(state()["Seccomp_filters"]) > int(state("self")["Seccomp_filters"]), 10, state)
        self.assertEqual(state()["Seccomp"], "2")
        self.assertEqual(state()["NoNewPrivs"], "1")
        limits = Path(f"/proc/{p.pid}/limits").read_text()
        for name, most in (("Max file size", "0"), ("Max core file size", "0"), ("Max processes", "0"), ("Max open files", "16")):
            [line] = [x for x in limits.splitlines() if x.startswith(name)]
            self.assertEqual(line[len(name):].split()[:2], [most, most], line)
        self.assertEqual(int(Path(f"/proc/{p.pid}/oom_score_adj").read_text()), 1000)
        small, errors = p.communicate(png(1000, 1000))
        self.assertEqual(errors, b"")
        self.assertEqual((p.returncode, size_of(small)), (0, ("jpeg", 320, 320)))

    def is_running(self, pid):
        """Not one that has ended and is only still in the list."""
        try:
            return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] not in "ZX"
        except OSError:
            return False


    def is_stopped(self, pid):
        try:
            return "\nState:\tT" in Path(f"/proc/{pid}/status").read_text()
        except OSError:
            return False


if __name__ == "__main__":
    accounts.main(__name__)
