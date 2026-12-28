#!/usr/bin/env python3
"""What the pages say about large files: tests/lfs/pages.py [binary] [name...]. run.py runs them too."""

import http.client
import io
import json
import os
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from lfs.pictures import png  # noqa: E402
from lfs.world import Case, pointer, sha  # noqa: E402
from programs import write_program  # noqa: E402

PEOPLE = ("ada", "bob", "carol", "dave")


class Reading(Case):
    def page(self, w, path, who="bob", status=200):
        got, text, _ = w.call("GET", f"api/blood-source/v1/page/{path}", who=who)
        self.assertEqual(got, status, text)
        return json.loads(text)

    def test_the_file_and_not_its_pointer(self):
        w = self.world(ssh=False)
        w.create("tool")
        picture, words, noise, lost = png(1600, 1200), b"def f():\n    return 1\n" * 50, bytes(range(256)) * 40, png(900, 700)
        for name, data in (("art/a.png", picture), ("art/f.py", words), ("art/noise", noise), ("art/lost.png", lost), ("art/none", b"")):
            w.contents("bob/tool", name, pointer(data) if data else b"plain\n")
            if data and data != lost:
                w.upload("bob/tool", data)
        shown = {name: self.page(w, f"bob/tool/src/branch/main/art/{name}")["file"] for name in ("a.png", "f.py", "noise", "lost.png", "none")}
        self.assertEqual({name: (f["what"], f["size"]) for name, f in shown.items()},
                         {"a.png": ("picture", len(picture)), "f.py": ("text", len(words)), "noise": ("binary", len(noise)), "lost.png": ("pointer", len(pointer(lost))), "none": ("text", 6)})
        self.assertEqual(shown["a.png"]["picture"], {"format": "PNG", "width": 1600, "height": 1200})
        self.assertEqual(shown["f.py"]["language"], "Python")
        self.assertIn("return", json.dumps(shown["f.py"]["code"]))
        for name, data in (("a.png", picture), ("f.py", words), ("noise", noise), ("lost.png", lost)):
            self.assertEqual(shown[name]["pointer"], {"sha256": sha(data), "size": len(data)})
        self.assertIsNone(shown["none"]["pointer"])
        # The list says the size of the file, and which ones are not here.
        entries = {e["name"]: (e["size"], e.get("large")) for e in self.page(w, "bob/tool/src/branch/main/art")["entries"]}
        self.assertEqual(entries, {"a.png": (len(picture), "here"), "f.py": (len(words), "here"), "noise": (len(noise), "here"), "lost.png": (len(lost), "missing"), "none": (6, None)})
        listed = {e["name"]: (e["size"], e.get("lfs_oid"), e.get("lfs_size")) for e in w.ask("bob", "GET", "repos/bob/tool/contents/art")}
        self.assertEqual(listed["a.png"], (len(pointer(picture)), sha(picture), len(picture)))
        self.assertEqual(listed["none"], (6, None, None))
        # It is shown as soon as it comes, and as missing when the disk has lost it.
        w.upload("bob/tool", lost)
        self.assertEqual(self.page(w, "bob/tool/src/branch/main/art/lost.png")["file"]["what"], "picture")
        w.large(noise).unlink()
        self.assertEqual(self.page(w, "bob/tool/src/branch/main/art/noise")["file"]["what"], "pointer")
        self.assertEqual(self.page(w, "bob/tool/src/branch/main/art/a.png")["file"]["what"], "picture")

    def test_a_kept_page_does_not_hide_a_file_that_comes(self):
        """Whole pages are kept in memory by their commit, and a large file comes and goes without one."""
        w = self.world(ssh=False)
        w.create("tool")
        one, two = png(1600, 1200), png(900, 700)
        w.contents("bob/tool", "one.png", pointer(one))
        w.contents("bob/tool", "sub/two.png", pointer(two))
        w.contents("bob/tool", "README.md", b"![one](one.png)\n")
        addresses = {"home": "bob/tool", "sub": "bob/tool/src/branch/main/sub", "one": "bob/tool/src/branch/main/one.png", "text": "bob/tool/src/branch/main/README.md"}

        def check(entries, what):
            # Check both the first answer and the ones that could come from the cache.
            for _ in range(3):
                pages = {k: self.page(w, f"{path}?patient=1") for k, path in addresses.items()}
                large = {e["name"]: e.get("large") for k in ("home", "sub") for e in pages[k]["entries"] if e["name"].endswith(".png")}
                self.assertEqual(large, entries)
                self.assertEqual(pages["one"]["file"]["what"], what)
                for image in (pages["home"]["readme"]["images"][0], pages["text"]["images"][0]):
                    if what == "picture":
                        self.assertEqual((image["width"], image["height"], image.get("pointer")), (1600, 1200, None))
                    else:
                        self.assertEqual(image["pointer"], {"sha256": sha(one), "size": len(one)})

        check({"one.png": None, "two.png": None}, "pointer")
        w.upload("bob/tool", two)
        check({"one.png": "missing", "two.png": "here"}, "pointer")
        w.upload("bob/tool", one)
        check({"one.png": "here", "two.png": "here"}, "picture")

    def test_images_in_a_readme(self):
        w = self.world(ssh=False)
        w.create("tool")
        here, lost = png(1600, 1200), png(900, 700)
        w.upload("bob/tool", here)
        w.contents("bob/tool", "here.png", pointer(here))
        w.contents("bob/tool", "lost.png", pointer(lost))
        w.contents("bob/tool", "README.md", b"# Tool\n\n![one](here.png) ![two](lost.png)\n")
        images = self.page(w, "bob/tool?patient=1")["readme"]["images"]
        one, two = images
        self.assertEqual((one["width"], one["height"], one.get("pointer")), (1600, 1200, None))
        self.assertEqual(two["pointer"], {"sha256": sha(lost), "size": len(lost)})
        # One that the disk has lost is as missing, whatever the cache still knows of it.
        w.large(here).unlink()
        self.assertEqual(self.page(w, "bob/tool?patient=1")["readme"]["images"][0]["pointer"], {"sha256": sha(here), "size": len(here)})
        # A README that is itself a large file is not shown as three odd lines.
        readme = b"# Long\n" * 200
        w.create("odd")
        w.upload("bob/odd", readme)
        w.contents("bob/odd", "README.md", pointer(readme))
        self.assertIsNone(self.page(w, "bob/odd")["readme"]["html"])

    def test_nobody_learns_of_files_elsewhere(self):
        """A pointer to a file that only another repository has is as missing as any."""
        w = self.world(people=PEOPLE, ssh=False)
        w.create("vault")
        w.create("open", who="carol", private=False)
        data = png(800, 600)
        w.upload("bob/vault", data)
        w.contents("bob/vault", "a.png", pointer(data))
        w.contents("carol/open", "a.png", pointer(data), who="carol")
        w.upload("carol/open", b"one of its own", "carol")
        self.assertEqual(self.page(w, "bob/vault/src/branch/main/a.png")["file"]["what"], "picture")
        for who in ("carol", "bob", "dave", None):
            self.assertEqual(self.page(w, "carol/open/src/branch/main/a.png", who)["file"]["what"], "pointer")
            self.assertEqual([e["large"] for e in self.page(w, "carol/open", who)["entries"]], ["missing"])
        for who in ("carol", None):
            self.page(w, "bob/vault/src/branch/main/a.png", who, 404)


class Archives(Case):
    def files_in(self, w, path, who="bob"):
        """What an archive holds, by path, and its ETag."""
        status, body, headers = w.call("GET", path, who=who)
        self.assertEqual(status, 200, body[:300])
        if path.endswith(".zip"):
            with zipfile.ZipFile(io.BytesIO(body)) as z:
                self.assertIsNone(z.testzip())
                return {n: z.read(n) for n in z.namelist() if not n.endswith("/")}, headers["ETag"]
        with tarfile.open(fileobj=io.BytesIO(body)) as t:
            return {m.name: t.extractfile(m).read() for m in t if m.isfile()}, headers["ETag"]

    def test_archives_have_the_files(self):
        w = self.world(ssh=False)
        w.create("tool")
        small, wide, empty_ish, lost = os.urandom(200_000), os.urandom(65_516 * 3), b"x", os.urandom(5000)
        ordinary = b"words\n" * 40_000
        long_pointer = pointer(small) + b"x-more " + b"1" * 1100 + b"\n"
        w.contents("bob/tool", ".gitattributes", b"*.bin filter=lfs diff=lfs merge=lfs -text\n")
        for name, data in (("a.bin", small), ("deep/er/w.bin", wide), ("again.bin", small), ("one.bin", empty_ish), ("lost.bin", lost)):
            w.contents("bob/tool", name, pointer(data))
        # An ordinary file in the way of git-lfs, and a pointer that no attribute names: both stay as they are, as in a clone.
        w.contents("bob/tool", "plain.bin", ordinary)
        w.contents("bob/tool", "pointer.txt", pointer(small))
        # Git needs an answer for each of these too.
        w.contents("bob/tool", "empty.bin", b"")
        w.contents("bob/tool", "long.bin", long_pointer)
        ends = (".zip", ".tar.gz")
        before = {end: self.files_in(w, f"bob/tool/archive/main{end}") for end in ends}
        for files, _ in before.values():
            self.assertEqual(files["tool/a.bin"], pointer(small))
        for data in (small, wide, empty_ish):
            w.upload("bob/tool", data)
        want = {"a.bin": small, "deep/er/w.bin": wide, "again.bin": small, "one.bin": empty_ish, "lost.bin": pointer(lost), "plain.bin": ordinary, "pointer.txt": pointer(small), "empty.bin": b"", "long.bin": long_pointer}
        for end in ends:
            files, tag = self.files_in(w, f"bob/tool/archive/main{end}")
            files.pop("tool/.gitattributes")
            self.assertEqual({k: sha(v) for k, v in files.items()}, {f"tool/{k}": sha(v) for k, v in want.items()})
            # What came later makes it another archive.
            self.assertNotEqual(tag, before[end][1])
            self.assertEqual(w.call("GET", f"bob/tool/archive/main{end}", who="bob", headers={"If-None-Match": tag})[0], 304)
            self.assertEqual(w.call("GET", f"bob/tool/archive/main{end}", who="bob", headers={"If-None-Match": before[end][1]})[0], 200)
        # One that the disk has lost, or that is damaged in its length, is a pointer again and breaks nothing.
        w.large(wide).unlink()
        w.large(empty_ish).write_bytes(b"xy")
        last = tag
        files, tag = self.files_in(w, "bob/tool/archive/main.tar.gz")
        # So it is not what somebody has who got the whole one.
        self.assertNotEqual(tag, last)
        self.assertEqual(w.call("GET", "bob/tool/archive/main.tar.gz", who="bob", headers={"If-None-Match": last})[0], 200)
        self.assertEqual((files["tool/deep/er/w.bin"], files["tool/one.bin"], files["tool/a.bin"]), (pointer(wide), pointer(empty_ish), small))

    def test_an_archive_gives_nothing_from_elsewhere(self):
        """Whoever may push can write any pointer. Only a file that the repository itself has goes into its archive."""
        w = self.world(people=PEOPLE, ssh=False)
        w.create("vault")
        w.create("open", who="carol", private=False)
        secret, own = os.urandom(3000), os.urandom(3000)
        w.upload("bob/vault", secret)
        w.upload("carol/open", own, "carol")
        w.contents("carol/open", ".gitattributes", b"*.bin filter=lfs\n", who="carol")
        w.contents("carol/open", "secret.bin", pointer(secret), who="carol")
        w.contents("carol/open", "own.bin", pointer(own), who="carol")
        # Its size is not true, so it is no file that anybody has.
        w.contents("carol/open", "lie.bin", pointer(own).replace(b"size 3000", b"size 2999"), who="carol")
        for who in ("carol", "bob", None):
            files, _ = self.files_in(w, "carol/open/archive/main.zip", who)
            self.assertEqual((files["open/secret.bin"], files["open/own.bin"]), (pointer(secret), own))
            self.assertIn(b"size 2999", files["open/lie.bin"])

    @accounts.unittest.skipIf(os.geteuid() == 0, "root can read everything")
    def test_a_file_that_cannot_be_read_breaks_it_off(self):
        """It is there when the server looks, so the archive may not end as if it were whole."""
        w = self.world(ssh=False)
        w.create("tool")
        good, bad = os.urandom(3_000_000), os.urandom(5000)
        w.contents("bob/tool", ".gitattributes", b"*.bin filter=lfs\n")
        for name, data in (("a.bin", good), ("b.bin", bad)):
            w.upload("bob/tool", data)
            w.contents("bob/tool", name, pointer(data))
        w.large(bad).chmod(0)
        for end in (".zip", ".tar.gz"):
            try:
                status = w.call("GET", f"bob/tool/archive/main{end}", who="bob")[0]
            except (http.client.HTTPException, OSError):
                status = "broken off"
            self.assertIn(status, (500, "broken off"))
        w.large(bad).chmod(0o600)
        self.assertEqual(self.files_in(w, "bob/tool/archive/main.zip")[0]["tool/b.bin"], bad)

    def test_a_filter_that_does_not_start_breaks_it_off(self):
        """Git would go on without it, and send pointers under the name of the files."""
        w = self.world(start=False, ssh=False)
        broken, on = w.top / "git", w.top / "on"
        # Without its variable the filter ends before it has said a word.
        write_program(broken, f'#!/bin/sh\nif [ -e {on} ]; then case "$* " in *" archive "*) unset BLOOD_SOURCE_LARGE_FILES;; esac; fi\nexec git "$@"\n')
        with w.config.open("a") as f:
            f.write(f'\n[git]\nprogram = "{broken}"\n')
        w.start()
        w.create("tool")
        data = os.urandom(5000)
        w.upload("bob/tool", data)
        w.contents("bob/tool", ".gitattributes", b"*.bin filter=lfs\n")
        w.contents("bob/tool", "a.bin", pointer(data))
        on.touch()
        for end in (".zip", ".tar.gz"):
            try:
                status = w.call("GET", f"bob/tool/archive/main{end}", who="bob")[0]
            except (http.client.HTTPException, OSError):
                status = "broken off"
            self.assertIn(status, (500, "broken off"))
        on.unlink()
        self.assertEqual(self.files_in(w, "bob/tool/archive/main.zip")[0]["tool/a.bin"], data)

    def test_a_version_with_many_files(self):
        """All places count for what an archive may take, however many files stand before them."""
        w = self.world(ssh=False, config="[git]\narchive_mb = 64\n")
        w.create("tool")
        large, small = os.urandom(1_000_000), os.urandom(5000)
        for data in (large, small):
            w.upload("bob/tool", data)
        files = {".gitattributes": b"*.bin filter=lfs\n", "a.bin": pointer(large), "zz/last.bin": pointer(small), **{f"y/{n:02}.bin": pointer(large) for n in range(60)}}
        out = [b"blob\nmark :1\ndata 2\nx\n\ncommit refs/heads/main\ncommitter A <a@example.com> 1700000000 +0000\ndata 4\nmany\n"]
        out += [f"M 100644 inline {name}\ndata {len(data)}\n".encode() + data + b"\n" for name, data in files.items()]
        out += [f"M 100644 :1 m/{n // 1000}/{n}\n".encode() for n in range(50_100)]
        there = w.make("there")
        subprocess.run(["git", "fast-import", "--quiet", "--force"], input=b"".join(out), cwd=there, env=w.env(None), check=True)
        w.git("bob", "push", "-q", w.url("bob/tool.git", "bob", "http"), "+main:main", cwd=there)
        found, _ = self.files_in(w, "bob/tool/archive/main.tar.gz")
        self.assertEqual(len(found), len(files) + 50_100)
        self.assertEqual({found["tool/a.bin"], *(found[f"tool/y/{n:02}.bin"] for n in range(60))}, {pointer(large)})
        self.assertEqual(found["tool/zz/last.bin"], small)

    def test_very_large_ones_stay_pointers(self):
        w = self.world(ssh=False)
        w.create("tool")
        most = 33_554_432
        fits, over = bytes(most), bytes(most + 1)
        w.contents("bob/tool", ".gitattributes", b"*.bin filter=lfs\n")
        for name, data in (("fits.bin", fits), ("over.bin", over)):
            w.upload("bob/tool", data)
            w.contents("bob/tool", name, pointer(data))
        for end in (".zip", ".tar.gz"):
            files, _ = self.files_in(w, f"bob/tool/archive/main{end}")
            self.assertEqual((sha(files["tool/fits.bin"]), files["tool/over.bin"]), (sha(fits), pointer(over)))


if __name__ == "__main__":
    accounts.main(__name__)
