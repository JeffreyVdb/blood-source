"""Kill the program while it migrates. Starting again has to finish the work."""

import os
import random
import re
import sqlite3
import time

import harness as h

SLOW = 5  # migrations in the set "slow", after the two of "base"
ROWS = 20000


def check_migrated(data):
    with h.copy_of(data) as db:
        h.check_sound(db)
        versions = [row[0] for row in db.execute("SELECT version FROM schema_migrations ORDER BY version")]
        assert versions == list(range(1, 3 + SLOW)), versions
        for n in range(SLOW):
            assert db.execute(f"SELECT count(*) FROM slow_{n}").fetchone() == (ROWS,)
        assert db.execute("SELECT count(*) FROM instance").fetchone() == (1,)


def version_of(data):
    """The version that the next start finds: 0 without a database or without tables."""
    if not os.path.exists(h.database(data)):
        return 0
    with h.copy_of(data) as db:
        if not db.execute("SELECT 1 FROM sqlite_schema WHERE name = 'schema_migrations'").fetchone():
            return 0
        return db.execute("SELECT coalesce(max(version), 0) FROM schema_migrations").fetchone()[0]


def check_new_snapshots(data, had, version):
    """A start makes one snapshot at most, of the version from before it, or none of an empty database."""
    new = sorted(set(h.snapshots(data)) - set(had))
    assert len(new) <= (1 if version > 0 else 0), (new, version)
    for path in new:
        assert path.endswith(f"-v{version}.db"), (path, version)
    return len(new)


def check_snapshots(data):
    for path in h.snapshots(data):
        version = int(re.search(r"-v(\d+)\.db$", path)[1])
        db = sqlite3.connect(f"file:{path}?mode=ro&immutable=1", uri=True)
        try:
            h.check_sound(db)
            assert db.execute("SELECT max(version) FROM schema_migrations").fetchone() == (version,)
        finally:
            db.close()
    return len(h.snapshots(data))


def kill_and_repeat(prepare):
    """Kill at random moments of a migration, some directories more than once."""
    kills = hits = copies = 0
    with h.scratch() as top:
        trial = top + "/trial"
        prepare(trial)
        began = time.monotonic()
        h.run("open", trial, "slow")
        full = time.monotonic() - began
        end = time.monotonic() + h.SECONDS
        n = 0
        while time.monotonic() < end:
            data = f"{top}/{n}"
            n += 1
            before = prepare(data)
            for _ in range(random.randint(1, 3)):
                had, version = h.snapshots(data), version_of(data)
                w = h.Writer("open", data, "slow")
                time.sleep(random.random() * full * (0.1 if random.random() < 0.3 else 1.0))
                w.kill()
                kills += 1
                hits += not any(line.startswith("open") for line in w.lines)
                assert not any(line.startswith("refused") for line in w.lines), w.lines
                check_new_snapshots(data, had, version)
            had, version = h.snapshots(data), version_of(data)
            status, lines = h.run("open", data, "slow")
            assert status == 0, lines
            made = check_new_snapshots(data, had, version)
            assert made == (0 < version < 2 + SLOW), "an update without a snapshot, or one without an update"
            assert len(set(h.instance(data))) == 1, h.instance(data)
            check_migrated(data)
            copies += check_snapshots(data)
            assert os.listdir(data + "/tmp") == []
            if before:
                h.check_ledger(data, before)
            h.shutil.rmtree(data)
    assert hits > 0, "no kill came in time"
    return f"{kills} kills, {hits} of them during the migration, {copies} snapshots checked"


def a_first_start_can_be_repeated():
    return kill_and_repeat(lambda data: None)


def an_update_can_be_repeated():
    def prepare(data):
        status, lines = h.run("write", data, "old", 2, 6)
        assert status == 0, lines
        return h.acknowledged(lines)

    return kill_and_repeat(prepare)


if __name__ == "__main__":
    h.main([a_first_start_can_be_repeated, an_update_can_be_repeated])
