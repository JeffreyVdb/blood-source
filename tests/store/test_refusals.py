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
    """The start is refused, and every file is as it was. Only the index of the log, which SQLite makes
    anew from the log whenever it reads, may differ."""
    def tree():
        return {name: was for name, was in h.state(data).items() if not name.endswith("-shm")}

    before = tree(), os.stat(data).st_mode
    status, lines = h.run("open", data, which)
    assert status == 1 and wanted in lines[0], lines
    after = tree(), os.stat(data).st_mode
    assert before == after, f"changed: {before[0].items() ^ after[0].items()}"
    return lines[1]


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
        # Work that was cut short stays as well while the start is refused.
        for name in ("new.db", "snapshot.db", "mine"):
            with open(f"{data}/tmp/{name}", "w") as f:
                f.write(name)
        assert "Nothing was changed" in refused_untouched(data, "older", "Newer")
        assert h.run("write", data, "more", 1, 3)[0] == 0
        assert os.listdir(data + "/tmp") == ["mine"]


def directories_of_others_stay_as_they_are():
    """A mistyped path. Not even a lock file is left there."""
    with h.scratch() as top:
        def fresh(name):
            path = f"{top}/{name}"
            os.makedirs(path, 0o700)
            return path

        def put(path, text="mine"):
            os.makedirs(os.path.dirname(path), 0o700, exist_ok=True)
            with open(path, "w") as f:
                f.write(text)

        for n, name in enumerate(["photo.jpg", ".hidden", "tmp/work", "tmp/new.db.mine", "snapshots/holiday.png", "lock", "lock/x", "installation.txt"]):
            data = fresh(f"d{n}")
            put(f"{data}/{name}")
            text = refused_untouched(data, "base", "BadLock" if name == "lock/x" else "NotAnInstallation")
            assert name.split("/")[-1] in text or name.split("/")[0] in text, text
        data = fresh("bytes")
        with open(os.fsencode(data) + b"/\xff", "w"):
            pass
        refused_untouched(data, "base", "NotAnInstallation")
        # tmp is where things get deleted. Through a link that would be somewhere else.
        data = fresh("linked")
        put(top + "/elsewhere/new.db")
        os.symlink(top + "/elsewhere", data + "/tmp")
        refused_untouched(data, "base", "NotADirectory")
        assert os.listdir(top + "/elsewhere") == ["new.db"]
        # What a start leaves that was cut off early is no obstacle.
        data = fresh("early")
        put(data + "/lock", "")
        put(data + "/tmp/new.db-wal", "half")
        assert h.run("open", data, "base")[0] == 0


def a_lock_that_is_none_is_never_written():
    with h.scratch() as top:
        data, precious = top + "/data", top + "/precious"
        prepared(data)
        with open(precious, "w") as f:
            f.write("the only copy")
        os.remove(data + "/lock")
        for make in (os.link, os.symlink, lambda _, path: os.mkfifo(path), lambda _, path: os.mkdir(path)):
            make(precious, data + "/lock")
            refused_untouched(data, "base", "BadLock")
            os.rmdir(data + "/lock") if os.path.isdir(data + "/lock") else os.remove(data + "/lock")
        with open(precious) as f:
            assert f.read() == "the only copy"
        assert h.run("open", data, "base")[0] == 0


def directories_that_others_can_change_are_refused():
    with h.scratch() as top:
        data = top + "/data"
        prepared(data)
        for path in (data, data + "/tmp", data + "/snapshots"):
            for mode in (0o720, 0o702, 0o770):
                os.chmod(path, mode)
                text = refused_untouched(data, "base", "WritableByOthers")
                assert f"{path} (mode 0{mode:o})" in text, text
            os.chmod(path, 0o755)
            assert h.run("open", data, "base")[0] == 0
            os.chmod(path, 0o700)


def a_lost_database_is_not_replaced():
    with h.scratch() as top:
        data = top + "/data"
        acked = prepared(data)
        ids = h.instance(data)
        assert ids[0] == ids[1] and len(ids[0]) == 32, ids
        os.rename(h.database(data), top + "/kept.db")
        assert "keep it" in refused_untouched(data, "base", "DatabaseGone")
        assert not os.path.exists(h.database(data))
        # Empty, or a new one without tables: that is as bad.
        open(h.database(data), "w").close()
        refused_untouched(data, "base", "DatabaseGone")
        os.remove(h.database(data))
        h.sqlite3.connect(h.database(data)).execute("PRAGMA user_version = 1").connection.close()
        refused_untouched(data, "base", "DatabaseGone")
        os.replace(top + "/kept.db", h.database(data))
        assert h.run("open", data, "base")[0] == 0
        # A start that was killed right before it wrote the file, or an older version without it.
        os.remove(data + "/installation")
        assert h.run("open", data, "base")[0] == 0
        assert h.instance(data) == ids
        h.check_ledger(data, acked)
        # What the message advises without a backup: the newest snapshot in a new directory.
        assert h.run("open", data, "bigger")[0] == 0
        new = top + "/new"
        os.mkdir(new, 0o700)
        h.shutil.copyfile(h.snapshots(data)[-1], h.database(new))
        assert h.run("open", new, "base")[0] == 0
        assert h.instance(new) == ids
        h.check_ledger(new, acked)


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
    h.main([
        a_failing_migration_is_rolled_back,
        newer_and_changed_databases_stay_as_they_are,
        directories_of_others_stay_as_they_are,
        a_lock_that_is_none_is_never_written,
        directories_that_others_can_change_are_refused,
        a_lost_database_is_not_replaced,
        one_server_at_a_time,
    ])
