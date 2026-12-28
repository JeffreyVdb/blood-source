"""Wikis for the pages about them, in a server of example.py.

`ada/engine` has one in which everybody may write. `wim` is there for these pages alone, with private
repositories, so that the other tests count what they counted before: `drafts` has no
page yet, `elsewhere` has its wiki on another server, `rules` is for the tests of the settings, and `large` has a page
that is too large to be shown.
"""

import base64
import struct
import zlib

from . import example_settings

EVIL = "<img src=x onerror=alert(1)>"
RIGHT_TO_LEFT = "دليل الصمامات"

HOME = """How the pump is kept running, by those who keep it running.

## Where to begin

- [[Bleed a valve]] before the first start
- [[What if? 50% less|What if? 50% less]] pressure is there
- [The noises it makes](Noises), and what each one means
- [[Not written yet]]

| Part | Look at it | Who |
|---|---|---|
| Ball valve | every week | Bo |
| Seal | every month | Ada |

![The circuit](images/circuit.png)

```sh
pump --dry-run --minutes 5
```
"""
PAGES = [
    ("ada", "Home", "# Welcome\n", "Begin the wiki"),
    ("ada", "Bleed a valve", "1. Close the inlet.\n2. Open the valve a quarter turn.\n", "How to bleed a valve"),
    ("bo", "What if? 50% less", "Stop it. Then read [[Bleed a valve]].\n", "The pressure falls"),
    ("bo", "Noises", "**Knocking** is air. **Whistling** is a seal.\n", ""),
    ("cleo", RIGHT_TO_LEFT, "الصمام الكروي أولاً.\n", "In Arabic"),
    ("cleo", EVIL, f"{EVIL}\n\n<script>alert(2)</script>\n", EVIL),
    ("ada", "Thrown away", "It was here.\n", "A page to be deleted"),
    ("ada", "_Sidebar", "**On call:** Bo\n\n- [[Home]]\n- [[Noises]]\n", "What stands beside every page"),
    ("ada", "_Footer", "Something wrong? Say so in the [issues](/ada/engine/issues).\n", "What stands below every page"),
]


def picture(width, height):
    """A PNG of one colour."""
    def part(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    row = b"\0" + bytes((207, 15, 39)) * width
    return b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) + part(b"IDAT", zlib.compress(row * height)) + part(b"IEND", b"")


def write(w, who, repo, title, text, message=""):
    """Gives how the address of the new page ends."""
    body = {"title": title, "content_base64": base64.b64encode(text.encode()).decode(), "message": message}
    return example_settings.ask(w, who, "POST", f"/api/v1/repos/{repo}/wiki/new", body)["sub_url"]


def change(w, who, repo, link, text, message=""):
    body = {"content_base64": base64.b64encode(text.encode()).decode(), "message": message}
    example_settings.ask(w, who, "PATCH", f"/api/v1/repos/{repo}/wiki/page/{link}", body)


def add(w):
    ask = example_settings.ask
    engine = "/api/v1/repos/ada/engine"
    ask(w, "ada", "PATCH", engine, {"globally_editable_wiki": True})
    links = {title: write(w, who, "ada/engine", title, text, message) for who, title, text, message in PAGES}
    work = w.work / "engine-wiki"
    w.git(None, "clone", "-q", w.url("ada/engine.wiki.git", "ada", "http"), work)
    (work / "images").mkdir()
    (work / "images/circuit.png").write_bytes(picture(640, 160))
    who = ("-c", "user.name=Ada Fox", "-c", "user.email=ada@example.org")
    w.git("ada", "-C", work, "add", "images")
    w.git("ada", "-C", work, *who, "commit", "-q", "-m", "A picture of the circuit")
    w.git("ada", "-C", work, "push", "-q", "origin", "HEAD")
    change(w, "ada", "ada/engine", links["Home"], HOME, "Say where to begin")
    ask(w, "ada", "DELETE", f"{engine}/wiki/page/{links['Thrown away']}")

    example_settings.join(w, "wim", full_name="Wim Page")
    for name in ("drafts", "elsewhere", "rules", "large"):
        ask(w, "wim", "POST", "/api/v1/user/repos", {"name": name, "private": True})
    ask(w, "wim", "PATCH", "/api/v1/repos/wim/elsewhere", {"external_wiki": {"external_wiki_url": "https://wiki.example/pump"}})
    write(w, "wim", "wim/rules", "Home", "The rules.\n")
    write(w, "wim", "wim/large", "Home", "Small.\n")
    work = w.work / "large-wiki"
    w.git(None, "clone", "-q", w.url("wim/large.wiki.git", "wim", "http"), work)
    (work / "Everything.md").write_text("A line of a very long page.\n" * 200_000)
    (work / "Bytes.md").write_bytes(bytes(range(256)) * 8)
    w.git("wim", "-C", work, "add", ".")
    w.git("wim", "-C", work, *who, "commit", "-q", "-m", "Large pages")
    w.git("wim", "-C", work, "push", "-q", "origin", "HEAD")
