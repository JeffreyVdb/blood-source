"""The pages of bench/TASKS.md: their addresses, and the texts by which one sees that they are drawn."""

import http.client
import json
import random
import re
import subprocess
import zlib

from . import machine
from .products import OURS, ROOT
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
    without = git(sources["git"], "log", "-50", "--no-merges", "--format=%h", "main", "--", "Makefile").split()
    merges = git(sources["git"], "log", "-50", "--format=%h", "main", "--", "Makefile").split()
    makefile, last_of = without[0], {OURS: without[-1][:8], "forgejo": merges[-1][:8], "gitea": merges[-1][:8]}
    return [
        {"name": "home", "path": "/ada/git", "first": "block-sha1", **entries("git")},
        {"name": "home-small", "path": "/ada/small", "first": "Makefile", **entries("small")},
        {"name": "home-images", "path": "/ada/images", "first": "README.md", **entries("images")},
        {"name": "dir", "path": "/ada/git/src/branch/main/t", "first": "lib-httpd", **entries("git", "t")},
        {"name": "dir-many", "path": "/ada/many/src/branch/main/all", "first": "item-00005.txt", **entries("many", "all")},
        {"name": "file", "path": "/ada/git/src/branch/main/convert.c", "first": code.split('"')[1]},
        {"name": "history", "path": "/ada/git/commits/branch/main", "first": commits[4][:8], "last": commits[-1][:8], "times": 50},
        {"name": "history-file", "path": "/ada/git/commits/branch/main/Makefile", "first": makefile[:8], "last_of": last_of, "times": 50},
        {"name": "diff", "path": f"/ada/git/commit/{SMALL_DIFF}", "first": "source-files.c"},
        {"name": "blame", "path": "/ada/git/blame/branch/main/convert.c", "first": code.split('"')[1]},
    ]


def browser(server, which, mode):
    which = [{**page, "last": page["last_of"][server.program]} if "last_of" in page else page for page in which]
    words = {"address": f"http://127.0.0.1:{PORT}", "pages": which, "mode": mode}
    done = subprocess.run(["taskset", "-c", ",".join(map(str, machine.CLIENT)), "node", str(ROOT / "bench" / "browser.mjs"), json.dumps(words)], capture_output=True, text=True, timeout=900)
    assert done.returncode == 0, done.stderr[-3000:]
    return json.loads(done.stdout)["pages"]


def requests(server, which):
    """The requests of each page, as Chromium makes them: on a server that has seen the page before, and
    on one that has not. Forgejo and Gitea then let the browser ask for the last commits of a directory
    by themselves. Only after that they are in their cache."""
    found = browser(server, which, "requests")
    # Whether ours has to be asked with patience is seen at each page view: see `with_lengths`.
    warm = {name: [r for r in one["warm"] if server.program != OURS or not r[1].endswith("patient=1")] for name, one in found.items()}
    return warm, {name: one["cold"] for name, one in found.items()}


def with_lengths(server, views_of):
    """Our pages may come without what took too long, and the interface then asks once more with `?patient=1`.
    The load generator does the same. So that it need not unpack every answer, it gets the length of a whole
    one, which is asked for here. Views that always ask with patience stay as they are."""
    if server.program != OURS:
        return views_of

    def length(path):
        if path not in server.whole:
            link = http.client.HTTPConnection("127.0.0.1", PORT, timeout=300)
            link.request("GET", path + ("&" if "?" in path else "?") + "patient=1", headers=HEADERS)
            answer = link.getresponse()
            assert answer.status == 200, f"{path} with patience gave {answer.status}"
            data = answer.read()
            text = zlib.decompress(data, 31).decode()
            # The same texts as in bench/load.c. If a whole page has one, they are the wrong ones.
            assert not (found := re.search(LATE, text)), f"{path} with patience still has {found[0]}"
            server.whole[path] = len(data)
        return server.whole[path]

    out = []
    for line in views_of:
        name, asked = line.split("\t")
        if "patient=1" not in asked:
            asked = " ".join(f"{status}/{length(path)}:{path}" if path.startswith(DATA) else f"{status}:{path}" for status, path in (one.split(":", 1) for one in asked.split(" ")))
        out.append(f"{name}\t{asked}")
    return out


def lines(requests_of, names):
    """Page views as bench/load.c reads them."""
    return [name + "\t" + " ".join(f"{status}:{path}" for status, path in requests_of[name]) for name in names]


def mix():
    """Blocks of 20 views, each with all pages in their shares and shuffled by itself. So a server that gets
    through 100 views in its time is asked for the same mix as one that gets through 10,000."""
    dice, names = random.Random("bench mix"), []
    for _ in range(10):
        block = [name for name, count in MIX.items() for _ in range(count)]
        dice.shuffle(block)
        names += block
    return names


AGENT = "Mozilla/5.0 (X11; Linux) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
HEADERS = {"User-Agent": AGENT, "Accept": "text/html,application/xhtml+xml,*/*;q=0.8", "Accept-Encoding": "gzip, deflate, br, zstd", "Accept-Language": "en-GB"}
DATA = "/api/blood-source/v1/page/"
LATE = r'"(last|last_commits|commits|diff|branches|tags|blame)":null|"complete":false'


def load_lines(server, views_of, connections, seconds=0, views=0):
    """Runs the load generator on the processors of the client."""
    place = ROOT / "build" / "bench"
    cookie = server.visitor()
    (place / "plan.txt").write_text("\n".join(with_lengths(server, views_of)) + "\n")
    (place / "headers.txt").write_text("".join(f"{k}: {v}\r\n" for k, v in HEADERS.items()) + (f"Cookie: {cookie}\r\n" if cookie else ""), newline="")
    words = [PORT, connections, seconds, views, place / "plan.txt", place / "headers.txt"]
    done = subprocess.run(["taskset", "-c", ",".join(map(str, machine.CLIENT)), str(place / "bin" / "load"), *map(str, words)], capture_output=True, text=True, timeout=600)
    assert done.returncode == 0, f"{server.variant}: {done.stderr}"
    out = json.loads(done.stdout)
    # Rule 5: a request that had to be sent twice is a request that failed.
    assert not out["repeated"], f"{server.variant}: {out['repeated']} requests had to be sent again"
    if out["refused"]:
        print(f"{server.variant} refused {out['refused']} page views:", done.stderr.strip(), flush=True)
    return out
