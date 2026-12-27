#!/usr/bin/env python3
"""Measures how fast pages are, for docs/PERFORMANCE.md.

    scripts/build && tests/web/measure.py --repository /path/of/git.git build/linux-x64/blood-source

It pushes the branch `--branch` of a bare repository to a server of its own, beside ada/atlas with
60,000 files, and asks for pages over one connection on this machine. Cold is the first question
after a start of the server: nothing is in its memory. The files are in the memory of the system.
Warm is every later one, once the browser has fetched what took too long at first: the last commits
of the entries and the count of commits. It then opens and follows links in Chrome.
"""

import argparse
import http.client
import json
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[0]))
from web import example, measure_history  # noqa: E402

V1 = "/api/blood-source/v1"


def ask(link, path):
    begin = time.perf_counter()
    link.request("GET", path, headers={"Accept-Encoding": "gzip"})
    answer = link.getresponse()
    body = answer.read()
    assert answer.status == 200, (path, answer.status, body)
    return (time.perf_counter() - begin) * 1000, len(body)


def connect(w):
    link = http.client.HTTPConnection(w.server.address, timeout=60)
    ask(link, V1 + "/status")
    return link


def restart(w):
    w.server.stop()
    w.start()


def measure(w, name, path, cold_times, warm_times, late=()):
    cold = []
    for _ in range(cold_times):
        restart(w)
        ms, size = ask(connect(w), path)
        cold.append(ms)
    link = connect(w)
    ask(link, path)
    for one in late:
        print(f"| {name}: {one.split('?')[0].split('/')[-1]} | {ask(link, one)[0]:.0f} ms, once |", file=sys.stderr, flush=True)
    _, size = ask(link, path)
    warm = sorted(ask(link, path)[0] for _ in range(warm_times))
    print(f"| {name} | {statistics.median(cold):.1f} ms | {max(cold):.1f} ms | {statistics.median(warm):.2f} ms | {warm[int(len(warm) * .95)]:.2f} ms | {size / 1024:.1f} KB |", flush=True)


def main():
    parse = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parse.add_argument("binary", type=Path)
    parse.add_argument("--repository", type=Path, required=True, help="a bare repository; it is only read")
    parse.add_argument("--branch", default="master")
    parse.add_argument("--directory", default="t", help="a large directory in it")
    parse.add_argument("--small", default="xdiff", help="an ordinary directory in it")
    parse.add_argument("--part", choices=["all", "files", "history"], default="all")
    parse.add_argument("--releases", nargs=2, default=["v2.40.0", "v2.50.0"], help="two tags to compare, the older one first")
    said = parse.parse_args()
    example.accounts.BINARY = said.binary.resolve()
    with tempfile.TemporaryDirectory(prefix="blood-source-measure-") as top:
        w = example.Example(Path(top).resolve(), big=0 if said.part == "history" else 60_000)
        try:
            w.add("ada", "measured", "A public repository", False, None)
            ref = f"refs/heads/{said.branch}"
            w.git("ada", "push", "-q", w.url("ada/measured.git", "ada", "http"), f"{ref}:refs/heads/main", cwd=said.repository.resolve())
            if said.part == "history":
                return measure_history.measure(w, said.repository.resolve(), *said.releases, example.accounts.BINARY)
            link = connect(w)
            commits = {}
            for name in ("measured", "atlas"):
                link.request("GET", f"{V1}/page/ada/{name}")
                commits[name] = json.loads(link.getresponse().read())["point"]["commit"]
            facts = f"{V1}/repos/ada/measured"
            count = f"{facts}/commit-count?commit={commits['measured']}"
            last = f"{facts}/last-commits?ref={commits['measured']}&path="
            print("| Answer | Cold, median | Cold, worst | Warm, median | Warm, 95% | Size |\n|---|---|---|---|---|---|")
            measure(w, "`home`", f"{V1}/page/ada/measured", 5, 300, [count, last])
            measure(w, "`dir` at the top", f"{V1}/page/ada/measured/src/branch/main", 5, 300, [last])
            measure(w, f"`dir` of `{said.directory}/`", f"{V1}/page/ada/measured/src/branch/main/{said.directory}", 5, 300, [last + said.directory])
            measure(w, "`files`", f"{V1}/repos/ada/measured/files?commit={commits['measured']}", 5, 300)
            measure(w, "`files` of 60,000", f"{V1}/repos/ada/atlas/files?commit={commits['atlas']}", 5, 300)
            restart(w)
            server = {"address": f"http://{w.server.address}", "directory": said.directory, "small": said.small}
            failed = subprocess.run(["node", str(HERE / "measure.mjs"), json.dumps(server)], timeout=120).returncode
            if said.part == "all":
                failed = measure_history.measure(w, said.repository.resolve(), *said.releases, example.accounts.BINARY) or failed
            return failed
        finally:
            w.close()


if __name__ == "__main__":
    sys.exit(main())
