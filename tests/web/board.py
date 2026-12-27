"""An example server for board.mjs: repositories with boards, small ones to move things in, one with a
thousand cards, and one whose words are as strange as words can be.

Every name, title and label is made up. Run it to look around: `tests/web/board.py BINARY`. The issues are
written into the database, because that is quick and this is not about making them.
"""

import json
import sqlite3
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from git.world import World  # noqa: E402
from web import example  # noqa: E402

DAY = 86_400_000
LONG = "Averyveryverylongwordthatdoesnotendandhasnoplacewhereitcouldbebrokenintotwolines" * 3
SCRIPT = "<img src=x onerror=alert(1)><script>alert(2)</script>"
LABELS = {
    "bug": "cf0f27", "wish": "17568c", "question": "ffc24d", "docs": "1f6f63", "first-timers": "ff5257", "safety": "3a0510",
}
MANY = 1_200

WORK = """The pressure drops when two valves close at once|bug safety|ada bo|v0.3|5|4
Show the temperature of each heater in the list|wish|cleo|||2
Ring only the alarm that is nearest||bo|v0.3|-3|
Describe how to change a filter while the pump runs|docs first-timers||||1
Which unit does the gauge use?|question||||
Read the circuit from a file given on the command line|wish|ada|||12
Let the spring win against the highest pressure|bug|bo|v0.3|12|3
Close valves in the order in which they were opened|safety|ada bo cleo mender||
Name every pump|wish||||
Keep the last ten measurements|||v0.4||7
A gauge that shows nothing counts as zero|bug|cleo|||1
Explain what a circuit is|docs||||
Warn before a filter is full|wish safety|ada|v0.3|2|
Start with the valves closed||||
Stop asking for the limit twice|bug||||""".split("\n")


class Boards(example.Example):
    def __init__(self, top):
        World.__init__(self, top, people=example.PEOPLE, ssh=False, passwords=True)
        self.start()
        self.sessions = {name: self.sign_in(name) for name in example.PEOPLE}
        self.post("ada", "agents", {"name": "mender", "full_name": "Mender"})
        self.db = sqlite3.connect(self.data / "blood-source.db", isolation_level=None, timeout=20)
        self.db.execute("PRAGMA foreign_keys=ON")
        self.now = int(time.time() * 1000)
        self.ids = dict(self.db.execute("SELECT name, id FROM accounts"))
        self.engine()
        for name in ("drag", "touch", "keys", "menu", "refused", "slow", "off"):
            self.simple(name)
        self.simple("together", 12)
        self.simple("columns")
        self.repository("bare")
        self.crowd()
        self.strange()
        self.db.close()

    def repository(self, name, private=False):
        self.add("ada", name, f"An example of a board: {name}", private, None)
        self.ask("ada", "PUT", f"repos/ada/{name}/collaborators/bo", {"permission": "write"}, 204)
        [(repository,)] = self.db.execute("SELECT id FROM repositories WHERE name = ?", (name,))
        return repository

    def issues(self, repository, titles, merges=()):
        """Issues with these titles, from number 1. Answers their ids."""
        self.db.execute("BEGIN IMMEDIATE")
        self.db.execute("INSERT INTO issue_numbers (repository_id, last) VALUES (?, ?)", (repository, len(titles)))
        self.db.executemany("""INSERT INTO issues (repository_id, number, is_merge, title, body, author_id, created_at, updated_at)
                               VALUES (?, ?, ?, ?, '', ?, ?, ?)""",
                            [(repository, n, n in merges, title, self.ids["ada"], self.now - DAY + n, self.now - DAY + n) for n, title in enumerate(titles, 1)])
        self.db.execute("COMMIT")
        return [i for (i,) in self.db.execute("SELECT id FROM issues WHERE repository_id = ? ORDER BY number", (repository,))]

    def columns(self, repository, columns):
        """Columns of (name, colour, limit, done, ids of the issues in it)."""
        self.db.execute("BEGIN IMMEDIATE")
        for place, (name, color, most, done, ids) in enumerate(columns, 1):
            column = self.db.execute("INSERT INTO board_columns (repository_id, name, color, place, is_done, most, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                                     (repository, name, color, place * 1024, done, most, self.now)).lastrowid
            self.db.executemany("INSERT INTO board_cards (issue_id, column_id, place, moved_at) VALUES (?, ?, ?, ?)",
                                [(issue, column, n * 1024, self.now) for n, issue in enumerate(ids, 1)])
            if done:
                self.db.executemany("UPDATE issues SET closed_at = ?, close_reason = 'done' WHERE id = ? AND is_merge = 0", [(self.now, i) for i in ids])
        self.db.execute("COMMIT")

    def labels(self, repository, labels):
        for name, color in labels.items():
            self.db.execute("INSERT INTO labels (repository_id, name, color, created_at) VALUES (?, ?, ?, ?)", (repository, name, color, self.now))
        return dict(self.db.execute("SELECT name, id FROM labels WHERE repository_id = ?", (repository,)))

    def simple(self, name, count=8):
        """Three columns: some cards in the first, one in the second, none in the last, and two issues without a card."""
        repository = self.repository(name)
        ids = self.issues(repository, [f"Task {n}" for n in range(1, count + 1)])
        self.columns(repository, [("To do", "", None, 0, ids[: count - 3]), ("Doing", "ffc24d", 2, 0, [ids[count - 3]]), ("Done", "1f6f63", None, 1, [])])

    def engine(self):
        """A board as people have it, to look at."""
        repository = self.repository("engine-room")
        labels = self.labels(repository, LABELS)
        rows = [line.split("|") for line in WORK]
        ids = self.issues(repository, [row[0] for row in rows] + ["Update the steps of the heater", "Try plasma instead of water", "Tidy the workshop", "Add a second alarm"], merges=(16, 17))
        for name in ("v0.3", "v0.4"):
            self.db.execute("INSERT INTO milestones (repository_id, title, created_at, updated_at) VALUES (?, ?, ?, ?)", (repository, name, self.now, self.now))
        milestones = dict(self.db.execute("SELECT title, id FROM milestones WHERE repository_id = ?", (repository,)))
        for issue, row in zip(ids, rows):
            _, tags, people, milestone, due, comments = [*row, "", "", "", "", ""][:6]
            for tag in tags.split():
                self.db.execute("INSERT INTO issue_labels (issue_id, label_id) VALUES (?, ?)", (issue, labels[tag]))
            for person in people.split():
                self.db.execute("INSERT INTO issue_assignees (issue_id, account_id, assigned_at) VALUES (?, ?, ?)", (issue, self.ids[person], self.now))
            if milestone:
                self.db.execute("UPDATE issues SET milestone_id = ? WHERE id = ?", (milestones[milestone], issue))
            if due:
                self.db.execute("UPDATE issues SET due_at = ? WHERE id = ?", ((self.now // DAY + int(due) + 1) * DAY - 1000, issue))
            self.db.execute("UPDATE issues SET comments = ? WHERE id = ?", (int(comments or 0), issue))
            for n in range(int(comments or 0)):
                self.db.execute("INSERT INTO timeline (issue_id, kind, actor_id, body, created_at, updated_at) VALUES (?, 'comment', ?, 'Yes.', ?, ?)", (issue, self.ids["bo"], self.now + n, self.now + n))
        # The server follows merge requests, so their commits have to be there.
        work = self.make(commits=2)
        base, head = (self.git(None, "rev-parse", what, cwd=work).stdout.strip() for what in ("main~1", "main"))
        self.git("ada", "push", "-q", self.url("ada/engine-room.git", "ada", "http"), f"{base}:refs/heads/main", *(f"{head}:refs/heads/try-{n}" for n in (0, 1)), cwd=work)
        for n, (issue, draft) in enumerate(((ids[15], 0), (ids[16], 1))):
            self.db.execute("INSERT INTO merge_requests (issue_id, base_branch, head_repository_id, head_branch, merge_base, head_commit, is_draft) VALUES (?, 'main', ?, ?, ?, ?, ?)",
                            (issue, repository, f"try-{n}", base, head, draft))
        self.columns(repository, [
            ("Ideas", "17568c", None, 0, [ids[n] for n in (1, 5, 8, 9)]),
            ("Next", "", 5, 0, [ids[n] for n in (0, 2, 3)]),
            ("In progress", "ffc24d", 3, 0, [ids[n] for n in (6, 15, 7, 16)]),
            ("Done", "1f6f63", None, 1, [ids[n] for n in (10, 11, 13, 14)]),
        ])

    def crowd(self):
        repository = self.repository("crowd")
        ids = self.issues(repository, [f"One of many: {WORK[n % len(WORK)].split('|')[0]}" for n in range(MANY)])
        self.columns(repository, [("To do", "", None, 0, ids[:600]), ("Doing", "ffc24d", 100, 0, ids[600:850]), ("Done", "1f6f63", None, 1, ids[850:1000])])

    def strange(self):
        repository = self.repository("strange")
        labels = self.labels(repository, {SCRIPT: "ffffff", LONG[:200]: "000000", "עברית": "17568c", "\u202egnirts": "ff5257", "a": "cf0f27", "b": "1f6f63"})
        ids = self.issues(repository, [SCRIPT, LONG, "إصلاح المضخة قبل أن يرتفع الضغط (v2)", "\u202eevil txt.exe", "🩸" * 40, "&amp; &lt;b&gt;", "."])
        for label in labels.values():
            self.db.execute("INSERT INTO issue_labels (issue_id, label_id) VALUES (?, ?)", (ids[0], label))
        self.columns(repository, [(SCRIPT, "ffffff", 1, 0, ids[:4]), (LONG[:120], "cf0f27", None, 0, ids[4:5]), ("קצת עברית", "", None, 1, [])])


def main():
    example.accounts.BINARY = Path(sys.argv[1]).resolve()
    import tempfile
    with tempfile.TemporaryDirectory(prefix="blood-source-board-") as top:
        w = Boards(Path(top).resolve())
        try:
            print(json.dumps({"address": f"http://{w.server.address}", "people": w.people_for_browsers(), "slow": ""}), flush=True)
            w.server.process.wait()
        except KeyboardInterrupt:
            pass
        finally:
            w.close()


if __name__ == "__main__":
    main()
