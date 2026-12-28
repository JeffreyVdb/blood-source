#!/usr/bin/env python3
"""What the pages say about large files: tests/lfs/pages.py [binary] [name...]. run.py runs them too."""

import io
import json
import os
import sys
import tarfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from lfs.pictures import png  # noqa: E402
from lfs.world import Case, pointer, sha  # noqa: E402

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

        def seen():
            # Twice, with all the time it needs: a page is only kept if nothing is left out.
            pages = [{k: self.page(w, f"{path}?patient=1") for k, path in addresses.items()} for _ in range(3)][-1]
            large = {e["name"]: e.get("large") for k in ("home", "sub") for e in pages[k]["entries"] if e["name"].endswith(".png")}
            images = [pages["home"]["readme"]["images"][0].get("pointer") is None, pages["text"]["images"][0].get("pointer") is None]
            return large, images, pages["one"]["file"]["what"]

        self.assertEqual(seen(), ({"one.png": None, "two.png": None}, [False, False], "pointer"))
        w.upload("bob/tool", two)
        self.assertEqual(seen(), ({"one.png": "missing", "two.png": "here"}, [False, False], "pointer"))
        w.upload("bob/tool", one)
        self.assertEqual(seen(), ({"one.png": "here", "two.png": "here"}, [True, True], "picture"))

    def test_images_in_a_readme(self):
        w = self.world(ssh=False)
        w.create("tool")
        here, lost = png(1600, 1200), png(900, 700)
        w.upload("bob/tool", here)
        w.contents("bob/tool", "here.png", pointer(here))
        w.contents("bob/tool", "lost.png", pointer(lost))
        w.contents("bob/tool", "README.md", b"# Tool\n\n![one](here.png) ![two](lost.png)\n")
        images = self.page(w, "bob/tool")["readme"]["images"]
        one, two = images
        self.assertEqual((one["width"], one["height"], one.get("pointer")), (1600, 1200, None))
        self.assertEqual(two["pointer"], {"sha256": sha(lost), "size": len(lost)})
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


if __name__ == "__main__":
    accounts.main(__name__)
