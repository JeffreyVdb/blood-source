"""More examples for the pages that show files, called by example.py.

ada/showcase has one of everything that a file can be: pictures, drawings with a script in them, links,
a submodule, odd encodings and names, long files, a README that uses all of Markdown, and hostile text.
ada/seal is the same with SHA-256. ada/album has 300 pictures in a folder, 60 of them in its README, and
one of which the repository has only a pointer of Git LFS. bo/patchwork has several licences, and one that nobody knows.
"""

import struct
import subprocess
import zlib
from concurrent.futures import ThreadPoolExecutor

XSS = "<script>window.hacked=1</script><img src=x onerror=window.hacked=1>"
SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 120" width="320" height="120" onload="window.hacked=1">
<style>.vessel{fill:none;stroke:#8f0a20;stroke-width:26;stroke-linecap:round}</style>
<script>window.hacked = 1; document.title = "hacked"; document.documentElement.setAttribute("data-ran", "1")</script>
<path class="vessel" d="M20 60h280M110 60c40 0 40-36 80-36h60"/>
<circle cx="70" cy="60" r="9" fill="#ff5257"/><circle cx="230" cy="24" r="9" fill="#ff5257"/>
</svg>
"""

README = """# Showcase

An example repository with one of everything. ![The circuit](art/circuit.svg)

[![build](https://ci.example.org/badge.svg)](https://ci.example.org) ![tracker](https://tracker.example.org/pixel.png)

- [Set up](#set-up) and [the footnote](#user-content-fn-1)
- [The guide](docs/guide.md), [its second part](docs/guide.md#second-part), [the folder](docs) and [a picture](art/plate.png)
- [x] Read the notes
- [ ] Measure the pressure

> [!NOTE]
> The pump has to stand below the valve.

> [!WARNING]
> Never open a valve under pressure.

## Set up

```blood
/// Keeps the pressure between two limits.
pub fn keep(s: State) -> State {
    let level = std.num.clamp(s.level, 10, 120)
    State { level, limit: s.limit }
}
```

| Part | Size | What it does and when it was last looked at by somebody who knows |
|:---|---:|---|
| `pump` | 12 | Keeps the pressure |
| `valve` | 96 | Opens and closes[^1] |

### Names

![A plate](art/plate.png)

HTML of others: <b onclick="window.hacked=1">bold</b> <script>window.hacked=1</script> <a href="javascript:window.hacked=1">a link</a>
<iframe src="/user/settings"></iframe> <img src="x" onerror="window.hacked=1">

[^1]: The spring wins when the power goes.
"""

GUIDE = "# Guide\n\n" + "How to look after a circuit, in more words than fit on a screen.\n\n" * 30 + "## Second part\n\nBack to [the start](../README.md), or to [the set up](../README.md#set-up).\n"


def png(width, height):
    """A picture with a few bands of colour."""
    a, b = bytes((255, 225, 218)), bytes((207, 15, 39))
    even = b"\0" + b"".join((b if (x // 40) % 2 else a) * min(40, width - x) for x in range(0, width, 40))
    odd = b"\0" + b"".join((a if (x // 40) % 2 else b) * min(40, width - x) for x in range(0, width, 40))
    rows = b"".join((odd if (y // 40) % 2 else even) * min(40, height - y) for y in range(0, height, 40))
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


def showcase(e, id_length=40):
    ada, bo, cleo = e.PEOPLE["ada"], e.PEOPLE["bo"], e.PEOPLE["cleo"]
    h = e.History()
    code = e.source("circuit", 40)
    h.commit("main", ada, "Draw a circuit", [("README.md", "# Showcase\n"), ("LICENSE", e.LICENCE), ("art/circuit.svg", SVG), ("art/plate.png", png(640, 360)), ("src/old_name.blood", code)])
    h.commit("main", bo, "Write the guide", [("README.md", README), ("docs/README.md", "# Notes\n\nThe README of a folder. See [the guide](guide.md) and [the top](../README.md).\n"), ("docs/guide.md", GUIDE)], wait=40 * e.DAY)
    code = code.replace("* The circuit", "").replace("level: std.num.min(level, s.limit)", "level: std.num.min(level, s.limit - 1)", 6)
    h.commit("main", cleo, "Leave some room below the limit", [("src/old_name.blood", code)], wait=90 * e.DAY)
    h.commit("main", ada, "Give the circuit its own name", [("src/circuit.blood", code)], gone=["src/old_name.blood"], wait=60 * e.DAY)
    h.commit("main", bo, f"Say {XSS} in a subject, and go on for so long that no line of any list has room for all of it", [("src/circuit.blood", code.replace("Step 7 of", "The seventh step of"))], wait=20 * e.DAY)
    h.commit("main", ("Ada \u202eFox\u202c " + "Featherstonehaugh " * 4, "long@elsewhere.example"), "Add what is strange", [
        ("strange/empty", ""), ("strange/binary.bin", bytes(range(256)) * 20), ("strange/latin.txt", "Caf\xe9 cr\xe8me, 5 \xb0C\n".encode("latin-1")),
        ("strange/wide.txt", "\ufeffPressure: 120 \u20ac \U0001f600\r\nValve: open\r\n".encode("utf-16-le")), ("strange/no-end.txt", "one\ntwo"), ("strange/windows.ini", "[pump]\r\nlevel=3\r\n"),
        ("strange/long-line.js", "let a = [" + "1,2,3," * 60_000 + "];\n"), ("strange/page.html", f"<!doctype html><title>x</title>{XSS}\n"), ("strange/" + "a-name-that-goes-on-" * 8 + ".txt", "long\n"),
        ("strange/\u0645\u0631\u062d\u0628\u0627 \U0001fa78 & %41 #?.txt", "right to left\n"), ('strange/<img src=x onerror="window.hacked=1">.txt', "a name\n"), ("strange/large.txt", "0123456789abcde\n" * 330_000),
        ("many/" + "deep/" * 12 + "end.txt", "the end\n"), ("src/long.blood", e.source("long", 8_400)),
    ], wait=e.DAY)
    # What History does not know: links, a submodule and a name that is not UTF-8.
    h.count += 1
    h.time += e.DAY
    person = f"{ada[0]} <{ada[1]}> {h.time} +0100"
    lines = [f"commit refs/heads/main\nmark :{h.count}\nauthor {person}\ncommitter {person}\ndata 9\nAdd links\nfrom :{h.heads['main']}\n".encode()]
    for path, target in [("links/guide", "../docs/guide.md"), ("links/folder", "../docs"), ("links/out", "/etc/passwd"), ("links/broken", "nowhere")]:
        lines.append(f"M 120000 inline {path}\ndata {len(target)}\n{target}\n".encode())
    modules = '[submodule "pump"]\n\tpath = lib/pump\n\turl = https://example.org/ada/pump.git\n'
    lines.append(f"M 100644 inline .gitmodules\ndata {len(modules)}\n{modules}\n".encode())
    lines.append(b"M 160000 " + b"3" * id_length + b" lib/pump\n")
    lines.append(b'M 100644 inline "strange/caf\\351.txt"\ndata 5\nname\n\n')
    h.out.append(b"".join(lines))
    h.heads["main"] = h.count
    h.commit("main", ada, "Bring 1,200 tests over", [(f"tests/t{n:04}-{('pump', 'valve', 'gauge')[n % 3]}.blood", f"test \"{n}\" {{ assert true }}\n") for n in range(1200)])
    h.commit("feature/x/y", bo, "Try something on a branch with a long name", [("src/only_here.blood", e.source("here", 2))], base="main", wait=e.HOUR)
    h.tag("v1.0.0", ada, "One of everything\n")
    return h.stream()


ISC = """ISC License

Copyright (c) 2025 Bo Lind

Permission to use, copy, modify, and/or distribute this software for any
purpose with or without fee is hereby granted, provided that the above
copyright notice and this permission notice appear in all copies.

THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES WITH
REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF MERCHANTABILITY
AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR ANY SPECIAL, DIRECT,
INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES WHATSOEVER RESULTING FROM
LOSS OF USE, DATA OR PROFITS, WHETHER IN AN ACTION OF CONTRACT, NEGLIGENCE OR
OTHER TORTIOUS ACTION, ARISING OUT OF OR IN CONNECTION WITH THE USE OR
PERFORMANCE OF THIS SOFTWARE.
"""


def patchwork(e):
    return e.small("Patchwork", e.PEOPLE["bo"], [("LICENSE-MIT", e.LICENCE), ("LICENSE-ISC", ISC), ("COPYING.pictures", f"Ask Bo before you print a picture. {XSS}\n")])


POINTER = "version https://git-lfs.github.com/spec/v1\noid sha256:4d7a214614ab2935c943f9e0ff69d22eadbb8f32b1258daaa5e2ca24d17e2393\nsize 7340032\n"


def album(e):
    shots = [(f"shots/shot-{n:03}.png", png(320 + n, 200 + n % 90)) for n in range(300)]
    readme = "# Album\n\n![A large photo](photos/large.png)\n\n" + "\n\n".join(f"![Shot {n}](shots/shot-{n:03}.png)" for n in range(60)) + "\n\n## The end\n"
    return e.small("Album", e.PEOPLE["ada"], [("README.md", readme), ("photos/large.png", POINTER), *shots])


def add(w, e):
    tasks = (
        lambda: w.add("ada", "showcase", "One of everything that a file can be", False, showcase(e, 40)),
        lambda: w.add("ada", "album", "Many pictures", False, album(e)),
        lambda: w.add("bo", "patchwork", "Parts under several licences", False, patchwork(e)),
        lambda: add_sha256(w, "ada", "seal", "The showcase, with SHA-256", showcase(e, 64)),
    )
    with ThreadPoolExecutor(4) as pool:
        for job in [pool.submit(task) for task in tasks]:
            job.result()


def add_sha256(w, owner, name, about, commits):
    w.ask(owner, "POST", "user/repos", {"name": name, "description": about, "private": True, "object_format_name": "sha256"}, 201)
    work = w.work / f"{owner}-{name}"
    w.git(None, "init", "-q", "--bare", "--object-format=sha256", "-b", "main", work)
    subprocess.run(["git", "-C", str(work), "fast-import", "--quiet", "--done"], input=commits, env=w.env(None, GIT_CEILING_DIRECTORIES=str(w.top)), check=True, timeout=120)
    address = w.url(f"{owner}/{name}.git", owner, "http")
    w.git(owner, "push", "-q", address, "refs/heads/main:refs/heads/main", cwd=work)
    w.git(owner, "push", "-q", address, "refs/heads/*:refs/heads/*", "refs/tags/*:refs/tags/*", cwd=work)
