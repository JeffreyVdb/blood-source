"""The part of measure.py about issues: a repository with 10,000 of them, written straight into the database."""

import json
import random
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

ISSUES = 10_000
LONG = 1_000  # comments of issue 5000
WORDS = "valve pump pressure gauge circuit spring steam boiler whistle leak bolt pipe drops rises again under load when the second one starts".split()
TEXT = """What happened: {words}.

1. Start `circuits/large.toml`
2. Wait until the gauge shows **{n}**

```sh
./engine --circuit circuits/large.toml --watch valve-{n}
```

- [x] Find out which spring it is
- [ ] Try a stronger one, see #{other}
"""


def fill(db):
    dice = random.Random(4)
    now = int(time.time() * 1000)
    minute = 60_000
    one = lambda sql, *values: db.execute(sql, values).fetchone()[0]  # noqa: E731
    repository = one("SELECT id FROM repositories WHERE name = 'many'")
    people = [row[0] for row in db.execute("SELECT id FROM accounts WHERE name IN ('ada', 'bo', 'cleo', 'finn') ORDER BY name")]
    say = lambda count: " ".join(dice.choice(WORDS) for _ in range(count))  # noqa: E731

    def next_id(table):
        return one(f"SELECT coalesce(max(id), 0) FROM {table}") + 1

    label, milestone, issue, entry = (next_id(table) for table in ("labels", "milestones", "issues", "timeline"))
    db.executemany("INSERT INTO labels (id, repository_id, name, color, created_at) VALUES (?, ?, ?, ?, ?)",
                   [(label + n, repository, f"part/{WORDS[n % len(WORDS)]}-{n}", f"{dice.randrange(1 << 24):06x}", now) for n in range(40)])
    db.executemany("INSERT INTO milestones (id, repository_id, title, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                   [(milestone + n, repository, f"Version 0.{n}", now, now) for n in range(20)])
    issues, labels, assignees, comments = [], [], [], []
    for n in range(1, ISSUES + 1):
        begun = now - (ISSUES - n + 1) * 60 * minute
        closed = begun + 30 * minute if n % 5 < 2 else None
        count = LONG if n == ISSUES // 2 else dice.randrange(6)
        ident = issue + n
        issues.append((ident, repository, n, f"{say(6).capitalize()} {n}", TEXT.format(words=say(40), n=n, other=max(1, n - 7)),
                       dice.choice(people), milestone + dice.randrange(20) if n % 3 else None, begun, begun + count * minute,
                       closed, people[0] if closed else None, "done" if closed else None, count))
        labels += [(ident, label + which) for which in dice.sample(range(40), dice.randrange(4))]
        if n % 2:
            assignees.append((ident, dice.choice(people), begun))
        comments += [(entry + len(comments) + k, ident, dice.choice(people), TEXT.format(words=say(15), n=k, other=n), begun + k * minute, begun + k * minute) for k in range(count)]
    db.executemany("INSERT INTO issues (id, repository_id, number, title, body, author_id, milestone_id, created_at, updated_at, closed_at, closed_by, close_reason, comments) "
                   "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", issues)
    db.executemany("INSERT INTO issue_labels (issue_id, label_id) VALUES (?, ?)", labels)
    db.executemany("INSERT INTO issue_assignees (issue_id, account_id, assigned_at) VALUES (?, ?, ?)", assignees)
    db.executemany("INSERT INTO timeline (id, issue_id, kind, actor_id, body, created_at, updated_at) VALUES (?, ?, 'comment', ?, ?, ?, ?)", comments)
    db.execute("INSERT INTO issue_numbers (repository_id, last) VALUES (?, ?) ON CONFLICT DO UPDATE SET last = excluded.last", (repository, ISSUES))
    return label, len(comments)


def measure(top, example, measure, restart, v1):
    w = example.Example(top)
    try:
        w.add("ada", "many", "A repository with many issues", False, None)
        w.server.stop()
        db = sqlite3.connect(w.data / "blood-source.db")
        with db:
            label, comments = fill(db)
        db.close()
        print(f"{ISSUES} issues with {comments} comments\n", file=sys.stderr, flush=True)
        w.start()
        page = f"{v1}/page/ada/many"
        cookie = {"Cookie": w.people_for_browsers()["ada"]["cookie"]}
        print("| Answer | Cold, median | Cold, worst | Warm, median | Warm, 95% | Size |\n|---|---|---|---|---|---|")
        for name, path, times in (
            ("The list, signed in", f"{page}/issues", 200),
            ("The last page of the open ones", f"{page}/issues?page=200", 100),
            ("With a label and a milestone", f"{page}/issues?labels={label}&milestone=Version+0.3", 100),
            ("Assigned to ada, by the last change", f"{page}/issues?assignee=ada&sort=recentupdate", 100),
            ("Open and closed, by the number of comments", f"{page}/issues?state=all&sort=mostcomment", 100),
            ("A search for a word that is in many", f"{page}/issues?q=whistle", 50),
            ("A search for a word that is in none", f"{page}/issues?q=nowhere", 50),
            ("An issue with a few comments", f"{page}/issues/9999", 200),
            (f"An issue with {LONG:,} comments", f"{page}/issues/{ISSUES // 2}", 100),
            ("A new issue", f"{page}/issues/new", 100),
            ("Labels", f"{page}/labels", 100),
            ("Milestones", f"{page}/milestones", 100),
            ("`/issues`, assigned to ada", f"{v1}/page/issues?type=assigned", 100),
            ("`#` and a word, the suggestions", f"{v1}/repos/ada/many/find-issues?q=whistle", 100),
        ):
            measure(w, name, path, 3, times, **cookie)
        restart(w)
        server = {"address": f"http://{w.server.address}", "cookie": cookie["Cookie"]}
        return subprocess.run(["node", str(Path(__file__).with_suffix(".mjs")), json.dumps(server)], timeout=120).returncode
    finally:
        w.close()
