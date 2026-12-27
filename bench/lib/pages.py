"""The pages of bench/TASKS.md: their addresses, and the texts by which one sees that they are drawn."""

import json
import random
import subprocess

from . import machine
from .products import ROOT
from .repos import git
from .server import PORT

SMALL_DIFF = "7ae23630c3ed012180edc88f0a9615a0d570a77c"
# Of 20 page views, how many are of which page.
MIX = {"home": 4, "home-small": 4, "file": 4, "history": 2, "diff": 2, "dir": 1, "history-file": 1, "blame": 1, "home-images": 1}


def pages(sources):
    """`first` is on the first screen. `last` is the name of the last entry, and `times` how many entries have a date."""
    def entries(name, path=""):
        found = git(sources[name], "ls-tree", f"main:{path}").splitlines()
        return {"last": max(line.split("\t")[1] for line in found if " blob " in line), "times": len(found)}
    code = git(sources["git"], "show", "main:convert.c").splitlines()[3]
    commits = git(sources["git"], "log", "-50", "--format=%h", "main").split()
    # Blood Source leaves merges out of the history of a file, so the last of 50 is not the same everywhere.
    makefile = git(sources["git"], "log", "-1", "--no-merges", "--format=%h", "main", "--", "Makefile")
    return [
        {"name": "home", "path": "/ada/git", "first": "block-sha1", **entries("git")},
        {"name": "home-small", "path": "/ada/small", "first": "Makefile", **entries("small")},
        {"name": "home-images", "path": "/ada/images", "first": "README.md", **entries("images")},
        {"name": "dir", "path": "/ada/git/src/branch/main/t", "first": "lib-httpd", **entries("git", "t")},
        {"name": "dir-many", "path": "/ada/many/src/branch/main/all", "first": "item-00005.txt", **entries("many", "all")},
        {"name": "file", "path": "/ada/git/src/branch/main/convert.c", "first": code.split('"')[1]},
        {"name": "history", "path": "/ada/git/commits/branch/main", "first": commits[4][:8], "last": commits[-1][:8], "times": 50},
        {"name": "history-file", "path": "/ada/git/commits/branch/main/Makefile", "first": makefile[:8], "last": makefile[:8], "times": 50},
        {"name": "diff", "path": f"/ada/git/commit/{SMALL_DIFF}", "first": "void parse_alternates"},
        {"name": "blame", "path": "/ada/git/blame/branch/main/convert.c", "first": code.split('"')[1]},
    ]


def browser(which, mode):
    words = {"address": f"http://127.0.0.1:{PORT}", "pages": which, "mode": mode}
    done = subprocess.run(["taskset", "-c", ",".join(map(str, machine.CLIENT)), "node", str(ROOT / "bench" / "browser.mjs"), json.dumps(words)], capture_output=True, text=True, timeout=900)
    assert done.returncode == 0, done.stderr[-3000:]
    return json.loads(done.stdout)


def requests(which):
    """The requests of each page, as Chromium makes them: on a server that has seen the page before, and
    on one that has not. Forgejo and Gitea then let the browser ask for the last commits of a directory
    by themselves. Only after that they are in their cache."""
    found = browser(which, "requests")["pages"]
    return {name: one["warm"] for name, one in found.items()}, {name: one["cold"] for name, one in found.items()}


def lines(requests_of, names):
    """Page views as bench/load.c reads them."""
    return [name + "\t" + " ".join(f"{status}:{path}" for status, path in requests_of[name]) for name in names]


def mix():
    names = [name for name, count in MIX.items() for _ in range(count)] * 10
    random.Random("bench mix").shuffle(names)
    return names


AGENT = "Mozilla/5.0 (X11; Linux) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"


def load_lines(server, views_of, connections, seconds=0, views=0):
    """Runs the load generator on the processors of the client."""
    place = ROOT / "build" / "bench"
    cookie = server.visitor()
    (place / "plan.txt").write_text("\n".join(views_of) + "\n")
    (place / "headers.txt").write_text(f"User-Agent: {AGENT}\r\nAccept: text/html,application/xhtml+xml,*/*;q=0.8\r\nAccept-Encoding: gzip, deflate, br, zstd\r\nAccept-Language: en-GB\r\n" + (f"Cookie: {cookie}\r\n" if cookie else ""), newline="")
    words = [PORT, connections, seconds, views, place / "plan.txt", place / "headers.txt"]
    done = subprocess.run(["taskset", "-c", ",".join(map(str, machine.CLIENT)), str(place / "bin" / "load"), *map(str, words)], capture_output=True, text=True, timeout=600)
    assert done.returncode == 0, f"{server.variant}: {done.stderr}"
    return json.loads(done.stdout)
