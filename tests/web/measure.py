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
from web import example  # noqa: E402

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


def measure_files(w):
    """The pages that show files: git.git, and what tests/web/source_example.py makes."""
    history = example.History()
    history.commit("main", example.PEOPLE["ada"], "Bring 10,000 files", [(f"all/file-{n:05}.txt", f"{n}\n") for n in range(10_000)])
    w.add("ada", "wide", "A directory with 10,000 files", False, history.stream())
    page = f"{V1}/page/ada"
    print("| Answer | Cold, median | Cold, worst | Warm, median | Warm, 95% | Size |\n|---|---|---|---|---|---|")
    code = "measured/src/branch/main/convert.c"
    measure(w, "`file` of 2,062 lines, C", f"{page}/{code}", 5, 300)
    measure(w, "`file` of 50,404 lines, Blood", f"{page}/showcase/src/branch/main/src/long.blood", 3, 50)
    measure(w, "`file`, Markdown", f"{page}/measured/src/branch/main/README.md", 3, 300)
    measure(w, "`home` with 60 images in its README", f"{page}/album", 3, 300)
    commit = json.loads(ask_whole(w, f"{page}/measured"))["point"]["commit"]
    for name in ("convert.c", "diff.c"):
        late = [f"{V1}/repos/ada/measured/blame-file?ref={commit}&path={name}"]
        measure(w, f"`blame` of `{name}`", f"{page}/measured/blame/branch/main/{name}", 3, 100, late)
    measure(w, "`dir` of 10,000 files", f"{page}/wide/src/branch/main/all", 3, 50, [f"{V1}/repos/ada/wide/last-commits?ref={json.loads(ask_whole(w, page + '/wide'))['point']['commit']}&path=all"])
    server = {"address": f"http://{w.server.address}"}
    return subprocess.run(["node", str(HERE / "measure_files.mjs"), json.dumps(server)], timeout=120).returncode


def ask_whole(w, path):
    link = http.client.HTTPConnection(w.server.address, timeout=60)
    link.request("GET", path)
    return link.getresponse().read()


def main():
    parse = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parse.add_argument("binary", type=Path)
    parse.add_argument("--repository", type=Path, required=True, help="a bare repository; it is only read")
    parse.add_argument("--branch", default="master")
    parse.add_argument("--directory", default="t", help="a large directory in it")
    parse.add_argument("--small", default="xdiff", help="an ordinary directory in it")
    parse.add_argument("--only-files", action="store_true", help="only the pages that show files")
    said = parse.parse_args()
    example.accounts.BINARY = said.binary.resolve()
    with tempfile.TemporaryDirectory(prefix="blood-source-measure-") as top:
        w = example.Example(Path(top).resolve(), big=60_000)
        try:
            w.add("ada", "measured", "A public repository", False, None)
            ref = f"refs/heads/{said.branch}"
            w.git("ada", "push", "-q", w.url("ada/measured.git", "ada", "http"), f"{ref}:refs/heads/main", cwd=said.repository.resolve())
            if said.only_files:
                return measure_files(w)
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
            done = subprocess.run(["node", str(HERE / "measure.mjs"), json.dumps(server)], timeout=120).returncode
            return done or measure_files(w)
        finally:
            w.close()


if __name__ == "__main__":
    sys.exit(main())
