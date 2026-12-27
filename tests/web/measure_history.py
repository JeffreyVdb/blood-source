"""How fast the pages of history are, for docs/PERFORMANCE.md. measure.py calls `measure` on its repository.

Cold is the first question after a start of the server. A page gives what takes long some tens of
milliseconds, and leaves it out if that is not enough. "Whole, cold" is the first answer that has
everything, from a server that knows nothing either.
"""

import http.client
import json
import statistics
import subprocess
import time
from pathlib import Path

PAGE = "/api/blood-source/v1/page"
COLD, WARM = 5, 200


def ask(link, path):
    begin = time.perf_counter()
    link.request("GET", path, headers={"Accept-Encoding": "gzip"})
    answer = link.getresponse()
    body = answer.read()
    assert answer.status == 200, (path, answer.status, body[:300])
    return (time.perf_counter() - begin) * 1000, len(body)


def connect(w):
    link = http.client.HTTPConnection(w.server.address, timeout=60)
    ask(link, "/api/blood-source/v1/status")
    return link


def after_a_start(w, path, times):
    found = []
    for _ in range(times):
        w.server.stop()
        w.start()
        found.append(ask(connect(w), path)[0])
    return statistics.median(found)


def row(w, name, path, has_patience=False):
    cold = after_a_start(w, path, COLD)
    whole = None
    if has_patience:
        whole = after_a_start(w, path + ("&" if "?" in path else "?") + "patient=1", 3)
    link = connect(w)
    ask(link, path)
    if has_patience:
        ask(link, path + ("&" if "?" in path else "?") + "patient=1")
    warm = sorted(ask(link, path)[0] for _ in range(WARM))
    size = ask(link, path)[1]
    print(f"| {name} | {cold:.1f} ms | {f'{whole:.0f} ms' if whole else ''} | {statistics.median(warm):.2f} ms | {warm[int(WARM * .95)]:.2f} ms | {size / 1024:.1f} KB |", flush=True)


def measure(w, repository, old, new, binary):
    """`old` and `new` are two releases, tags of the repository."""
    def git(*args):
        return subprocess.run(["git", "-C", str(repository), *args], stdout=subprocess.PIPE, encoding="utf-8", check=True).stdout.split()

    for refs in ("refs/tags/v*", "refs/heads/next", "refs/heads/seen", "refs/heads/maint"):
        w.git("ada", "push", "-q", w.url("ada/measured.git", "ada", "http"), f"{refs}:{refs}", cwd=repository)
    ordinary, = git("rev-list", "--no-merges", "-1", f"{new}~50")
    here = f"{PAGE}/ada/measured"
    tip = f"{here}/commits/branch/main"
    fresh = [after_a_start(w, address, 3) for address in (tip, f"{here}/commit/{ordinary}?patient=1")]
    print(f"\nBefore the first maintenance: `commits` cold {fresh[0]:.0f} ms, all of `commit` {fresh[1]:.0f} ms")
    # The server does the same within a minute after a first push. It writes Git's commit graph.
    begin = time.perf_counter()
    subprocess.run([str(binary), "maintenance", "run", "ada/measured", "--data", str(w.data)], check=True, stdout=subprocess.DEVNULL)
    print(f"The maintenance took {time.perf_counter() - begin:.1f} s")
    link = connect(w)
    link.request("GET", tip + "?patient=1")
    following = json.loads(link.getresponse().read())["next"]
    print("\n| Answer | Cold | Whole, cold | Warm, median | Warm, 95% | Size |\n|---|---|---|---|---|---|")
    row(w, "`commits`, page 1", tip, True)
    row(w, "`commits`, after 60,000", f"{tip}?at={following['at']}&skip=60000&order=graph", True)
    row(w, "`/graph`, page 1", f"{here}/graph", True)
    row(w, "`commits` of `Makefile`", f"{tip}/Makefile", True)
    row(w, "`commits` of `xdiff/`", f"{tip}/xdiff", True)
    row(w, "`commit`, an ordinary one", f"{here}/commit/{ordinary}", True)
    row(w, f"`compare` {old} and {new}", f"{here}/compare/{old}...{new}", True)
    row(w, "`branches`", f"{here}/branches")
    row(w, "`tags`", f"{here}/tags")
    w.server.stop()
    w.start()
    server = {"address": f"http://{w.server.address}", "commit": ordinary, "old": old, "new": new}
    return subprocess.run(["node", str(Path(__file__).with_name("measure_history.mjs")), json.dumps(server)], timeout=240).returncode
