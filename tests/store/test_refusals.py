"""A migration that fails, databases that must not be touched, and a second server."""

import os
import re
import signal

import harness as h


def prepared(data):
    status, lines = h.run("write", data, "old", 2, 9)
    assert status == 0, lines
    return h.acknowledged(lines)


def a_failing_migration_is_rolled_back():
    with h.scratch() as top:
        data = top + "/data"
        acked = prepared(data)
        status, lines = h.run("open", data, "failing")
        assert status == 1 and "MigrationFailed" in lines[0] and "no such table: nowhere" in lines[1], lines
        assert len(h.snapshots(data)) == 1 and h.snapshots(data)[0] in lines[1], lines
        with h.copy_of(data) as db:
            h.check_sound(db)
            # The good one before it stays. Of the bad one there is no trace.
            assert db.execute("SELECT x FROM good").fetchall() == [(1,)]
            assert db.execute("SELECT count(*) FROM sqlite_schema WHERE name = 'half'").fetchone() == (0,)
            assert db.execute("SELECT max(version) FROM schema_migrations").fetchone() == (3,)
        h.check_ledger(data, acked)
        # It fails the same way again, and an update that works still goes through from the snapshot.
        assert h.run("open", data, "failing")[0] == 1
        os.replace(h.snapshots(data)[0], h.database(data))
        assert h.run("open", data, "bigger")[0] == 0
        h.check_ledger(data, acked)


def refused_untouched(data, which, wanted):
    before = {name: h.digest(os.path.join(data, name)) for name in ("blood-source.db", "blood-source.db-wal") if os.path.exists(os.path.join(data, name))}
    copies = h.snapshots(data)
    status, lines = h.run("open", data, which)
    assert status == 1 and wanted in lines[0], lines
    for name, was in before.items():
        assert h.digest(os.path.join(data, name)) == was, f"{name} was changed"
    assert h.snapshots(data) == copies


def newer_and_changed_databases_stay_as_they_are():
    with h.scratch() as top:
        data = top + "/data"
        prepared(data)
        refused_untouched(data, "older", "Newer")
        refused_untouched(data, "tampered", "ChangedMigration")
        # Also when the last server crashed and its log is still there.
        w = h.Writer("write", data, "more", 2)
        w.wait_for(lambda lines: len(lines) > 20)
        w.kill()
        assert os.path.getsize(h.database(data) + "-wal") > 0
        refused_untouched(data, "older", "Newer")
        refused_untouched(data, "tampered", "ChangedMigration")
        # A database of another program, in SQLite's usual journal mode.
        other = top + "/other"
        os.mkdir(other, 0o700)
        db = h.sqlite3.connect(h.database(other))
        db.executescript("CREATE TABLE theirs(x); INSERT INTO theirs VALUES(1); PRAGMA application_id = 5;")
        db.close()
        refused_untouched(other, "base", "NotOurs")


def one_server_at_a_time():
    with h.scratch() as top:
        data = top + "/data"
        first = h.Writer("hold", data)
        first.wait_for(lambda lines: any(line.startswith("open") for line in lines))
        status, lines = h.run("open", data, "base")
        assert status == 1 and "Locked" in lines[0], lines
        assert re.search(rf"in use by process {first.process.pid}, running since 20\d\d-", lines[1]), lines
        assert first.kill() == -signal.SIGKILL
        status, lines = h.run("open", data, "base")
        assert status == 0, lines


if __name__ == "__main__":
    h.main([a_failing_migration_is_rolled_back, newer_and_changed_databases_stay_as_they_are, one_server_at_a_time])
