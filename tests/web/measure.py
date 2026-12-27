#!/usr/bin/env python3
"""Measures how fast pages are, for docs/PERFORMANCE.md.

    scripts/build && tests/web/measure.py --repository /path/of/git.git build/linux-x64/blood-source

It pushes the branch `--branch` of a bare repository to a server of its own, beside ada/atlas with
60,000 files, and asks for pages over one connection on this machine. Cold is the first question
after a start of the server: nothing is in its memory. The files are in the memory of the system.
Warm is every later one, once the browser has fetched what took too long at first: the last commits
of the entries and the count of commits. It then opens and follows links in Chrome.

    scripts/build && tests/web/measure.py --people build/linux-x64/blood-source

measures the start page, exploring and a profile instead, on a server with 5,000 repositories, and `--issues` the pages of a repository with 10,000 issues.
"""

import argparse
import http.client
import json
import random
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[0]))
from web import example, measure_history, measure_issues  # noqa: E402

V1 = "/api/blood-source/v1"


def ask(link, path, **headers):
    begin = time.perf_counter()
    link.request("GET", path, headers={"Accept-Encoding": "gzip", **headers})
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


def measure(w, name, path, cold_times, warm_times, late=(), **headers):
    cold = []
    for _ in range(cold_times):
        restart(w)
        ms, size = ask(connect(w), path, **headers)
        cold.append(ms)
    link = connect(w)
    ask(link, path, **headers)
    for one in late:
        print(f"| {name}: {one.split('?')[0].split('/')[-1]} | {ask(link, one)[0]:.0f} ms, once |", file=sys.stderr, flush=True)
    _, size = ask(link, path, **headers)
    warm = sorted(ask(link, path, **headers)[0] for _ in range(warm_times))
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
    for name in ("convert.c", "diff.c"):
        address = f"{page}/measured/blame/branch/main/{name}"
        measure(w, f"`blame` of `{name}`", address, 3, 100, [address + "?patient=1"])
    measure(w, "`dir` of 10,000 files", f"{page}/wide/src/branch/main/all", 3, 50, [f"{V1}/repos/ada/wide/last-commits?ref={json.loads(ask_whole(w, page + '/wide'))['point']['commit']}&path=all"])
    server = {"address": f"http://{w.server.address}"}
    return subprocess.run(["node", str(HERE / "measure_files.mjs"), json.dumps(server)], timeout=120).returncode


def ask_whole(w, path):
    link = http.client.HTTPConnection(w.server.address, timeout=60)
    link.request("GET", path)
    return link.getresponse().read()


# The people part: many accounts and repositories, as rows only. These pages never open a repository.
MANY = {"accounts": 1000, "repositories": 5000, "pushes": 100_000}


def fill(db):
    """finn gets 300 repositories, and commits on most days in all of them. The rest belongs to others."""
    dice = random.Random(4)
    now = int(time.time() * 1000)
    day = 24 * 3600 * 1000
    one = lambda sql, *values: db.execute(sql, values).fetchone()[0]  # noqa: E731
    finn = one("SELECT id FROM accounts WHERE name = 'finn'")
    first = one("SELECT max(id) FROM accounts") + 1
    db.executemany("INSERT INTO accounts (id, kind, name, name_key, full_name, description, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                   [(first + n, "person" if n % 10 else "organisation", f"account-{n}", f"account-{n}", f"Account {n}", "One of many", now, now) for n in range(MANY["accounts"])])
    db.executemany("INSERT INTO organisation_members (organisation_id, account_id, role, created_at) VALUES (?, ?, 'writer', ?)", [(first + n, finn, now) for n in range(0, 100, 10)])
    repository = one("SELECT max(id) FROM repositories") + 1
    rows = []
    for n in range(MANY["repositories"]):
        owner = finn if n < 300 else first + dice.randrange(MANY["accounts"])
        rows.append((repository + n, f"{n:032x}", owner, f"part-{n}", f"part-{n}", f"Number {n} of many, with a sentence about what it is for", n % 3 == 0, "main", now, now, now - dice.randrange(400 * day)))
    db.executemany("INSERT INTO repositories (id, storage_key, owner_id, name, name_key, description, is_private, default_branch, created_at, updated_at, pushed_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
    event = one("SELECT max(id) FROM events") + 1
    pushes = [(event + n, repository + n % MANY["repositories"], finn, now) for n in range(MANY["pushes"])]
    db.executemany("INSERT INTO events (id, kind, repository_id, account_id, happened_at) VALUES (?, 'push', ?, ?, ?)", pushes)
    db.executemany("INSERT INTO ref_changes (event_id, name, old_target, new_target, is_forced) VALUES (?, 'refs/heads/main', ?, ?, 0)", [(p[0], "1" * 40, "2" * 40) for p in pushes])
    # Whoever follows the events has seen these: there is nothing in Git to count.
    db.execute("UPDATE event_consumers SET position = (SELECT max(id) FROM events)")
    address = one("SELECT id FROM commit_addresses WHERE address_key = 'finn@example.org'")
    days = [int(time.strftime("%Y%m%d", time.gmtime((now - n * day) / 1000))) for n in range(365)]
    tally = one("SELECT max(id) FROM commit_tallies") + 1
    db.executemany("INSERT INTO commit_tallies (id, repository_id, counted_to) VALUES (?, ?, ?)", [(tally + n, repository + n, "2" * 40) for n in range(300)])
    counts = [(address, d, tally + n, dice.randrange(1, 9)) for n in range(300) for d in days if dice.random() < .6]
    db.executemany("INSERT INTO commit_counts (address_id, day, tally_id, commits) VALUES (?, ?, ?, ?)", counts)
    return len(counts)


def measure_people(top):
    w = example.Example(top)
    try:
        w.server.stop()
        db = sqlite3.connect(w.data / "blood-source.db")
        with db:
            counts = fill(db)
        total = {table: db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for table in ("accounts", "repositories", "events")}
        db.close()
        print(f"{total}, and {counts} counts of commits for finn\n", file=sys.stderr, flush=True)
        w.start()
        page = V1 + "/page"
        cookie = {"Cookie": w.people_for_browsers()["finn"]["cookie"]}
        print("| Answer | Cold, median | Cold, worst | Warm, median | Warm, 95% | Size |\n|---|---|---|---|---|---|")
        measure(w, "`start`, signed in", f"{page}/", 5, 200, **cookie)
        measure(w, "`start`, a stranger", f"{page}/", 5, 200)
        measure(w, "`explore`, signed in", f"{page}/explore/repos", 5, 200, **cookie)
        measure(w, "`explore`, with a search", f"{page}/explore/repos?q=part-49", 5, 200, **cookie)
        measure(w, "`explore`, the last page", f"{page}/explore/repos?page=100", 5, 200, **cookie)
        measure(w, "`account`, one's own", f"{page}/finn", 5, 200, **cookie)
        measure(w, "`account`, for a stranger", f"{page}/finn", 5, 200)
        measure(w, "suggestions for a name", f"{V1}/find/accounts?q=acc", 5, 200, **cookie)
        restart(w)
        server = {"address": f"http://{w.server.address}", "cookie": cookie["Cookie"]}
        return subprocess.run(["node", str(HERE / "measure_people.mjs"), json.dumps(server)], timeout=120).returncode
    finally:
        w.close()


def main():
    parse = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parse.add_argument("binary", type=Path)
    parse.add_argument("--repository", type=Path, help="a bare repository; it is only read")
    parse.add_argument("--people", action="store_true", help="the pages about people instead")
    parse.add_argument("--issues", action="store_true", help="the pages about issues instead")
    parse.add_argument("--branch", default="master")
    parse.add_argument("--directory", default="t", help="a large directory in it")
    parse.add_argument("--small", default="xdiff", help="an ordinary directory in it")
    parse.add_argument("--only-files", action="store_true", help="only the pages that show files")
    parse.add_argument("--only-history", action="store_true", help="only commits, diffs, branches and tags")
    parse.add_argument("--releases", nargs=2, default=["v2.40.0", "v2.50.0"], help="two tags to compare, the older one first")
    said = parse.parse_args()
    if not (said.people or said.issues or said.repository):
        parse.error("--repository, --people or --issues is needed")
    example.accounts.BINARY = said.binary.resolve()
    with tempfile.TemporaryDirectory(prefix="blood-source-measure-") as top:
        if said.people:
            return measure_people(Path(top).resolve())
        if said.issues:
            return measure_issues.measure(Path(top).resolve(), example, measure, restart, V1)
        w = example.Example(Path(top).resolve(), big=0 if said.only_history else 60_000)
        try:
            w.add("ada", "measured", "A public repository", False, None)
            ref = f"refs/heads/{said.branch}"
            w.git("ada", "push", "-q", w.url("ada/measured.git", "ada", "http"), f"{ref}:refs/heads/main", cwd=said.repository.resolve())
            if said.only_files:
                return measure_files(w)
            if said.only_history:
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
            done = subprocess.run(["node", str(HERE / "measure.mjs"), json.dumps(server)], timeout=120).returncode
            done = done or measure_files(w)
            return done or measure_history.measure(w, said.repository.resolve(), *said.releases, example.accounts.BINARY)
        finally:
            w.close()


if __name__ == "__main__":
    sys.exit(main())
