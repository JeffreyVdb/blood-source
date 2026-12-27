#!/usr/bin/env python3
"""How slow pages are while a large repository is packed as a whole, for docs/PERFORMANCE.md.

    tests/tasks/measure_repack.py --pages /path/of/git.git --packed /path/of/large.git BINARY...

Server and Git run on two cores, and Git believes that there are no more, as on a small machine. These
have to be two real cores: two threads of one core slow each other down whatever their priority is. The
questions come from other cores, from several readers at once: the page of one commit after the other,
each only once, so that each needs Git. First without anything else, then during a full repack, then
the repack alone. The binaries take turns, because a machine that others use too is not equally busy all
the time.
"""

import argparse
import concurrent.futures
import http.client
import json
import os
import random
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from git.world import World  # noqa: E402

WRAPPER = """#!/bin/sh
exec {git} -c pack.threads={cores} "$@"
"""


class Place:
    """A data directory with both repositories, and the binary that serves it."""

    def __init__(self, top, binary, said):
        self.binary, self.cpus, self.readers = Path(binary).resolve(), said.cpus, said.readers
        top.mkdir()
        self.use()
        program = top / "git"
        program.write_text(WRAPPER.format(git=shutil.which("git"), cores=len(said.cpus.split(","))))
        program.chmod(0o755)
        self.w = World(top, people=("ada",), config=f'[git]\nprogram = "{program}"\n', ssh=False)
        self.sources = (("pages", said.pages, said.pages_branch), ("packed", said.packed, said.packed_branch))

    def fill(self):
        self.w.start()
        for name, source, branch in self.sources:
            self.w.create(name, who="ada", private=False)
            self.w.git("ada", "push", "-q", self.w.url(f"ada/{name}", "ada", "http"), f"refs/heads/{branch}:refs/heads/main", cwd=Path(source).resolve(), timeout=900)
        # The first maintenance of both.
        self.maintain("--full")
        self.w.server.stop()

    def use(self):
        """The next server and command are of this binary."""
        accounts.BINARY = self.binary

    def maintain(self, *words):
        """Answers the seconds that the server says it took."""
        done = subprocess.run([str(self.binary), "maintenance", "run", *words, "--json", "--data", str(self.w.data)], capture_output=True, encoding="utf-8", check=True)
        return sum(r["milliseconds"] for r in json.loads(done.stdout)["repositories"]) / 1000

    def ask(self, commits, until):
        with concurrent.futures.ThreadPoolExecutor(self.readers) as pool:
            return [t for times in pool.map(lambda _: self.read(commits, until), range(self.readers)) for t in times]

    def read(self, commits, until):
        """Pages one after the other until `until()`. Answers the milliseconds of each."""
        link = http.client.HTTPConnection(self.w.server.address, timeout=60)
        times = []
        while not until():
            begin = time.perf_counter()
            link.request("GET", f"/api/blood-source/v1/page/ada/pages/commit/{commits.pop()}?patient=1")
            answer = link.getresponse()
            body = answer.read()
            assert answer.status == 200, body[:300]
            times.append((time.perf_counter() - begin) * 1000)
            # A person reads for longer than this, but several of them ask.
            time.sleep(0.005)
        link.close()
        return times

    def round(self, commits, seconds):
        self.use()
        self.w.start("taskset", "-c", self.cpus)
        end = time.monotonic() + seconds
        quiet = self.ask(commits, lambda: time.monotonic() >= end)
        took = []
        packing = threading.Thread(target=lambda: took.append(self.maintain("ada/packed", "--full")))
        packing.start()
        busy = self.ask(commits, lambda: not packing.is_alive())
        packing.join()
        alone = self.maintain("ada/packed", "--full")
        self.w.server.stop()
        return quiet, busy, took[0], alone


def threads_of(cpu):
    """All threads of the core that this one belongs to."""
    out = set()
    for part in Path(f"/sys/devices/system/cpu/cpu{cpu}/topology/thread_siblings_list").read_text().strip().split(","):
        first, _, last = part.partition("-")
        out.update(range(int(first), int(last or first) + 1))
    return frozenset(out)


def row(times):
    times = sorted(times)
    return f"{statistics.median(times):6.1f} ms median, {times[int(len(times) * .99)]:6.1f} ms 99%, {times[-1]:6.1f} ms worst, {len(times)} pages"


def main():
    parse = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parse.add_argument("binaries", nargs="+")
    parse.add_argument("--pages", required=True, help="a bare repository whose commits are asked for; it is only read")
    parse.add_argument("--pages-branch", default="master")
    parse.add_argument("--packed", required=True, help="the large one that is packed; it is only read")
    parse.add_argument("--packed-branch", default="main")
    parse.add_argument("--cpus", default="0,2", help="one thread each of different cores")
    parse.add_argument("--readers", type=int, default=4)
    parse.add_argument("--rounds", type=int, default=2)
    parse.add_argument("--seconds", type=float, default=10, help="how long to ask without anything else")
    said = parse.parse_args()
    ours = {int(c) for c in said.cpus.split(",")}
    cores = [threads_of(c) for c in ours]
    if len(set(cores)) < len(ours):
        sys.exit("--cpus names two threads of the same core. See /sys/devices/system/cpu/cpu*/topology/thread_siblings_list.")
    os.sched_setaffinity(0, os.sched_getaffinity(0) - frozenset().union(*cores))
    listed = subprocess.run(["git", "-C", said.pages, "rev-list", "--no-merges", said.pages_branch], capture_output=True, encoding="utf-8", check=True).stdout.split()
    random.Random(1).shuffle(listed)
    with tempfile.TemporaryDirectory(prefix="blood-source-repack-", dir=os.environ.get("BLOOD_SOURCE_MEASURE_DIR")) as top:
        places = [Place(Path(top).resolve() / str(n), b, said) for n, b in enumerate(said.binaries)]
        with concurrent.futures.ThreadPoolExecutor(len(places)) as pool:
            for _ in pool.map(Place.fill, places):
                pass
        print("ready", flush=True)
        found = [([], [], [], []) for _ in places]
        try:
            for n in range(said.rounds):
                for place, sums in zip(places, found):
                    commits = listed[:]
                    quiet, busy, beside, alone = place.round(commits, said.seconds)
                    sums[0].extend(quiet)
                    sums[1].extend(busy)
                    sums[2].append(beside)
                    sums[3].append(alone)
                    print(f"round {n + 1}, {place.binary}: {beside:.1f} s beside pages, {alone:.1f} s alone", flush=True)
        finally:
            for place in places:
                place.w.close()
        for place, (quiet, busy, beside, alone) in zip(places, found):
            print(f"{place.binary}\n  nothing else:   {row(quiet)}\n  during repack:  {row(busy)}")
            print(f"  full repack:    {statistics.median(beside):.1f} s beside the pages, {statistics.median(alone):.1f} s alone", flush=True)


if __name__ == "__main__":
    main()
