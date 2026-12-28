#!/usr/bin/env python3
"""Small pictures in place of large ones: tests/lfs/previews.py [binary] [name...]. run.py runs them too."""

import fcntl
import http.client
import os
import signal
import subprocess
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from lfs.pictures import noise, png, size_of, turned  # noqa: E402
from lfs.world import Case, pointer, until  # noqa: E402
from limits.run import Watch  # noqa: E402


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

    def test_the_server_never_has_the_picture(self):
        w = self.world(ssh=False)
        w.create("tool")
        names = []
        for n in range(4):
            small, large = noise(1900 + n, 1900), noise(3400 + n, 3400)
            w.contents("bob/tool", f"git{n}.png", small)
            w.upload("bob/tool", large)
            w.contents("bob/tool", f"large{n}.png", pointer(large))
        for kind, most in (("large", 15_000_000), ("git", 15_000_000)):
            names = [f"{kind}{n}.png" for n in range(4)]
            got = []
            with Watch(w) as watch:
                before = watch.now()
                threads = [threading.Thread(target=lambda name=name: got.append(self.media(w, name)[0])) for name in names]
                for t in threads:
                    t.start()
                for t in threads:
                    t.join()
            self.assertEqual(got, [200] * 4)
            self.assertLess(watch.server - before, most, kind)

    def test_the_process_is_shut_in(self):
        """It gets no more rights, and can open, write and start nothing."""
        p = subprocess.Popen([accounts.BINARY, "preview", "--edge", "320"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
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
        small, _ = p.communicate(png(1000, 1000))
        self.assertEqual((p.returncode, size_of(small)), (0, ("jpeg", 320, 320)))

    def test_the_next_server_does_not_wait_for_it(self):
        """It has nothing to do with repositories, so it does not hold their lock."""
        w = self.world(ssh=False)
        w.create("tool")
        # As many pixels as one may have, so that it takes a while.
        w.contents("bob/tool", "a.png", png(7000, 5700))

        def ask():
            try:
                self.media(w, "a.png")
            except OSError:
                pass
        asking = threading.Thread(target=ask)
        asking.start()
        [child] = until(lambda: self.at_work(w), 10)
        w.server.process.kill()
        w.server.process.wait()
        with open(w.data / "git.lock", "rb+") as lock:
            until(lambda: self.is_free(lock) or not self.is_running(child), 10)
            self.assertTrue(self.is_running(child), "it held the lock until its end")
        asking.join()
        w.start()
        self.assertEqual(size_of(self.media(w, "a.png")[1]), ("jpeg", 320, 261))

    def is_running(self, pid):
        """Not one that has ended and is only still in the list."""
        try:
            return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] not in "ZX"
        except OSError:
            return False

    def test_only_the_picture_itself_is_remembered(self):
        """A process that somebody ended says nothing about the picture: the log has it, and the next one who asks has it tried again."""
        w = self.world(ssh=False)
        w.create("tool")
        w.contents("bob/tool", "a.png", png(6000, 6000))
        got = []
        asking = threading.Thread(target=lambda: got.append(self.media(w, "a.png")[0]))
        asking.start()
        [child] = until(lambda: self.at_work(w), 10)
        os.kill(child, signal.SIGKILL)
        asking.join()
        self.assertEqual((got, self.kept(w)), ([500], []))
        error = w.server.wait_for("a request failed inside")
        self.assertEqual(error["level"], "error")
        self.assertIn("ended with signal 9", error["fields"]["reason"])
        self.assertEqual(size_of(self.media(w, "a.png")[1]), ("jpeg", 320, 320))
        # What the process says itself: one code for the picture, and others for what it could not read or write.
        ask = lambda **more: subprocess.run([accounts.BINARY, "preview", "--edge", "320"], stderr=subprocess.DEVNULL, **more).returncode  # noqa: E731
        self.assertEqual(ask(input=b"no picture", stdout=subprocess.DEVNULL), 3)
        with open("/dev/full", "wb") as full:
            self.assertEqual(ask(input=png(1000, 1000), stdout=full), 1)
        directory = os.open("/", os.O_RDONLY)
        self.addCleanup(os.close, directory)
        self.assertEqual(ask(stdin=directory, stdout=subprocess.DEVNULL), 1)

    def is_free(self, lock):
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        return True

    def hold_a_maker(self, w):
        """Stops a process that makes a picture small, so that it goes on only when it is told to. Its number, or `None` if none was caught."""
        for pid in self.at_work(w):
            try:
                process = os.pidfd_open(pid)
            except ProcessLookupError:
                continue
            try:
                # The number may belong to somebody else by now, but the open process stays the same.
                if pid not in self.at_work(w):
                    continue
                signal.pidfd_send_signal(process, signal.SIGSTOP)
                until(lambda pid=pid: self.is_stopped(pid) or not self.is_running(pid), 10)
                if self.is_stopped(pid):
                    return pid
            except ProcessLookupError:
                pass
            finally:
                os.close(process)
        return None

    def is_stopped(self, pid):
        try:
            return "\nState:\tT" in Path(f"/proc/{pid}/status").read_text()
        except OSError:
            return False

    def test_asking_for_the_head_keeps_no_page_waiting(self):
        """The one worker for pages answers while a picture cannot get done. It depends on no time: whoever waits for the picture waits for its end."""
        w = self.world(ssh=False, config="[http]\nworkers = 1\n")
        w.create("tool")
        names = [f"{n}.png" for n in range(8)]
        for n, name in enumerate(names):
            w.contents("bob/tool", name, png(5000, 5000 + n))
        links = []
        for name in names:
            link = http.client.HTTPConnection(w.server.address, timeout=60)
            self.addCleanup(link.close)
            link.request("HEAD", f"/api/v1/repos/bob/tool/media/{name}?preview=320", headers={"Authorization": "Bearer " + w.tokens["bob"]})
            links.append(link)
        maker = until(lambda: self.hold_a_maker(w), 10)
        try:
            for _ in range(5):
                self.assertEqual(w.call("GET", "api/v1/version")[0], 200)
            # The server ends a maker that takes too long. An answer that came only then does not count.
            self.assertTrue(self.is_stopped(maker), "a page waited until the picture was given up")
        finally:
            if self.is_stopped(maker):
                os.kill(maker, signal.SIGCONT)
        self.assertEqual([link.getresponse().status for link in links], [200] * 8)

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
