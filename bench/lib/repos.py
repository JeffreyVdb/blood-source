"""The repositories that all three get: git/git at a fixed commit, and three that are made here.

The made ones come from a fixed seed, and the commit they end at is in bench/lock.json. If this
program makes anything else, it stops.
"""

import os
import random
import shutil
import struct
import subprocess
import zlib

from .products import LOCK, ROOT

PLACE = ROOT / "build" / "bench" / "repositories"
WORDS = "valve pump gauge vessel flow pressure sample signal buffer branch merge node queue reader writer index table cell limit count".split()
WHO = "Ada Example <ada@example.org>"


class Stream:
    """Commits for `git fast-import`, a day apart, from 2024-01-01 on."""

    def __init__(self, git):
        self.git, self.time = git, 1_704_067_200

    def commit(self, message, files):
        self.time += 86_400
        text = message.encode()
        self.git.write(f"commit refs/heads/main\nauthor {WHO} {self.time} +0000\ncommitter {WHO} {self.time} +0000\ndata {len(text)}\n".encode() + text + b"\n")
        for path, data in files:
            self.git.write(f"M 100644 inline {path}\ndata {len(data)}\n".encode() + data + b"\n")


def prose(dice, lines):
    return "".join(" ".join(dice.choices(WORDS, k=dice.randint(4, 11))) + "\n" for _ in range(lines))


def code(dice, name, functions):
    parts = [f"/* {name} */\n#include <stdint.h>\n\n"]
    for n in range(functions):
        a, b = dice.sample(WORDS, 2)
        parts.append(f"static uint32_t {name}_{a}_{n}(uint32_t {b})\n{{\n\t/* {prose(dice, 1).strip()} */\n\tif ({b} > {dice.randint(1, 9999)})\n\t\treturn {b} - {n};\n\treturn {b} * {dice.randint(2, 99)};\n}}\n\n")
    return "".join(parts).encode()


def picture(dice, side):
    """A PNG of noise, which no compression makes smaller, as with photographs. It is stored as it is."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    rows = b"".join(b"\0" + dice.randbytes(side * 3) for _ in range(side))
    blocks, at = [b"\x78\x01"], 0
    while at < len(rows):
        part = rows[at:at + 65_535]
        at += len(part)
        blocks.append(struct.pack("<BHH", at >= len(rows), len(part), len(part) ^ 0xFFFF) + part)
    blocks.append(struct.pack(">I", zlib.adler32(rows)))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", side, side, 8, 2, 0, 0, 0)) + chunk(b"IDAT", b"".join(blocks)) + chunk(b"IEND", b"")


def readme(dice, title, more=""):
    table = "".join(f"| `{a}` | {prose(dice, 1).strip()} |\n" for a in WORDS[:6])
    return f"# {title}\n\n{prose(dice, 3)}\n## Build\n\n```sh\nmake\nmake test\n```\n\n| Part | What it does |\n|---|---|\n{table}\n{more}\n{prose(dice, 5)}".encode()


def small(stream, dice):
    """40 files and 120 commits: what most repositories are."""
    names = [f"src/{a}_{b}.c" for a in WORDS[:6] for b in WORDS[6:12]]
    stream.commit("Begin", [("README.md", readme(dice, "Small")), ("LICENSE", b"Public domain.\n"), ("Makefile", b"all:\n\tcc -c src/*.c\n"), ("docs/notes.md", prose(dice, 40).encode())]
                  + [(n, code(dice, "f", 6)) for n in names])
    for n in range(119):
        stream.commit(prose(dice, 1).strip(), [(name, code(dice, f"f{n}", dice.randint(4, 12))) for name in dice.sample(names, dice.randint(1, 4))])


def many(stream, dice):
    """50,000 files. 5,000 of them are in one directory."""
    names = [f"all/item-{n:05}.txt" for n in range(5_000)] + [f"parts/{n // 900:02}/{n // 45 % 20:02}/{WORDS[n % 20]}-{n:05}.txt" for n in range(45_000)]
    stream.commit("Bring 50,000 files", [("README.md", readme(dice, "Many files"))] + [(name, f"{name} {dice.random()}\n".encode()) for name in names])
    for _ in range(200):
        stream.commit(prose(dice, 1).strip(), [(name, prose(dice, 3).encode()) for name in dice.sample(names, 10)])


def images(stream, dice):
    """200 pictures of 197 KB. A quarter of them was replaced twice. The README shows 24."""
    names = [f"images/{WORDS[n % 20]}-{n:03}.png" for n in range(200)]
    shown = "".join(f"![{name}]({name})\n" for name in names[:24])
    stream.commit("Bring the pictures", [("README.md", readme(dice, "Pictures", shown))] + [(name, picture(dice, 256)) for name in names])
    for _ in range(2):
        for at in range(0, 50, 10):
            stream.commit("Draw ten pictures again", [(name, picture(dice, 256)) for name in names[at:at + 10]])


MADE = {"small": small, "many": many, "images": images}


def git(place, *words, **more):
    return subprocess.run(["git", "-C", str(place), *words], check=True, capture_output=True, text=True, **more).stdout.strip()


def make(name):
    place = PLACE / f"{name}.git"
    if place.exists() and git(place, "rev-parse", "main") == LOCK["repositories"].get(name):
        return place
    place.mkdir(parents=True, exist_ok=True)
    git(place, "init", "-q", "--bare", "--object-format=sha1", "-b", "main")
    importer = subprocess.Popen(["git", "-C", str(place), "fast-import", "--quiet", "--force"], stdin=subprocess.PIPE)
    MADE[name](Stream(importer.stdin), random.Random(f"bench {name}"))
    importer.stdin.close()
    assert importer.wait() == 0, name
    made = git(place, "rev-parse", "main")
    assert made == LOCK["repositories"].get(name), f"{name} is {made}, not what bench/lock.json says"
    return place


def fetch_git():
    """git/git is fetched once, and from then on only read."""
    place, want = PLACE / "git.git", LOCK["repositories"]["git"]
    if not place.exists():
        part = PLACE / "git.part"
        PLACE.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "clone", "--quiet", "--bare", "--single-branch", "--no-tags", "--branch", want["tag"], want["from"], str(part)], check=True)
        git(part, "update-ref", "refs/heads/main", want["commit"])
        git(part, "symbolic-ref", "HEAD", "refs/heads/main")
        part.rename(place)
    assert git(place, "rev-parse", "main") == want["commit"], "this is not the git/git of bench/lock.json"
    return place


def small_commits(source, count):
    """Commits on top of `main`, one after the other, in a repository of their own. Each changes one line of
    convert.c and one of t/README, so the first page and t/ both change. Gives them with their subjects."""
    place = PLACE.parent / "pushes.git"
    shutil.rmtree(place, ignore_errors=True)
    subprocess.run(["git", "clone", "--quiet", "--bare", "--shared", str(source), str(place)], check=True)
    env = {**os.environ, "GIT_INDEX_FILE": str(place / "bench-index"), "GIT_AUTHOR_NAME": "Ada Example", "GIT_AUTHOR_EMAIL": "ada@example.org", "GIT_COMMITTER_NAME": "Ada Example", "GIT_COMMITTER_EMAIL": "ada@example.org"}
    git(place, "read-tree", "main", env=env)
    parent, out = git(place, "rev-parse", "main"), []
    files = {name: subprocess.run(["git", "-C", str(place), "show", f"main:{name}"], check=True, capture_output=True).stdout for name in ("convert.c", "t/README")}
    for n in range(1, count + 1):
        for name, data in files.items():
            blob = subprocess.run(["git", "-C", str(place), "hash-object", "-w", "--stdin"], input=data + f"/* {n} */\n".encode(), check=True, capture_output=True).stdout.decode().strip()
            git(place, "update-index", "--cacheinfo", f"100644,{blob},{name}", env=env)
        subject = f"Turn valve {n} of the benchmark"
        when = {"GIT_AUTHOR_DATE": f"{1_798_000_000 + n * 60} +0000", "GIT_COMMITTER_DATE": f"{1_798_000_000 + n * 60} +0000"}
        parent = git(place, "commit-tree", git(place, "write-tree", env=env), "-p", parent, "-m", subject, env=env | when)
        out.append((parent, subject))
    return place, out


def all_of_them():
    return {"git": fetch_git(), **{name: make(name) for name in MADE}}
