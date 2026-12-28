"""A database that the program of phase 1 made is brought up to date by this one."""

import os
import shutil
import sqlite3

import harness as h
import older
import ops
import repos
from test_durability import build_shim
from test_kill import killed

OLD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "phase1")
ROWS = 12


def installed(data):
    """A data directory as phase 1 left it, with data in it. Returns what is in its tables."""
    os.mkdir(data, 0o700)
    for name in ("blood-source.db", "installation"):
        shutil.copyfile(f"{OLD}/{name}", f"{data}/{name}")
        os.chmod(f"{data}/{name}", 0o600)
    with open(data + "/lock", "w") as f:
        f.write("pid 1\nsince 2026-12-27T09:30:00Z\n")
    db = sqlite3.connect(h.database(data))
    # Phase 1 had no tables for anything that people make. This one stands for them.
    db.execute("CREATE TABLE kept(n INTEGER PRIMARY KEY, filler BLOB NOT NULL) STRICT")
    db.executemany("INSERT INTO kept VALUES(?, randomblob(6000))", [(n,) for n in range(ROWS)])
    db.commit()
    db.close()
    return contents(data)


def rows(db):
    return [db.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall() for table in ("instance", "kept")], db.execute(
        "SELECT * FROM schema_migrations WHERE version = 1"
    ).fetchall()


def contents(data):
    with h.copy_of(data) as db:
        h.check_sound(db)
        return rows(db)


def schema(data):
    with h.copy_of(data) as db:
        return set(db.execute("SELECT type, name, sql FROM sqlite_schema WHERE name <> 'kept'"))


def check_snapshot(path, wanted, versions=(1,)):
    """The snapshot is the database from before the update, complete. One that was killed between two
    migrations is taken up at the version it had reached."""
    version = int(path.removesuffix(".db").rpartition("-v")[2])
    assert version in versions, path
    db = sqlite3.connect(f"file:{path}?mode=ro&immutable=1", uri=True)
    try:
        h.check_sound(db)
        assert rows(db) == wanted, "the snapshot is not what was there before"
        assert db.execute("SELECT max(version) FROM schema_migrations").fetchone() == (version,)
    finally:
        db.close()


def an_update_keeps_everything():
    with h.scratch() as top:
        data = top + "/data"
        before = installed(data)
        identity = h.instance(data)
        assert identity[0] == identity[1], identity
        assert h.version_of(data) == 1
        done = ops.answer("migrate", "--data", data)
        assert (done["from"], done["schema"]) == (1, h.newest()) and done["schema"] > 1, done
        assert h.snapshots(data) == [done["snapshot"]], done
        check_snapshot(done["snapshot"], before)
        assert contents(data) == before and h.instance(data) == identity
        # It has the same tables as a database that is new.
        ops.run("migrate", "--data", top + "/new")
        assert schema(data) == schema(top + "/new")
        # A second start finds nothing to do.
        again = ops.answer("migrate", "--data", data)
        assert again["from"] == again["schema"] and again["snapshot"] is None, again
        assert ops.answer("doctor", "--data", data)["ok"]


def repositories_from_before_object_formats():
    """The database of a server with repositories, as it was before migration 3."""
    with h.scratch() as top:
        data = top + "/data"
        repos.installation(data)
        there = [repos.Repository(data, name) for name in ("one", "two")]
        db = repos.connect(data)
        rows = db.execute("SELECT * FROM repositories ORDER BY id").fetchall()
        [(at,)] = db.execute("SELECT cid FROM pragma_table_info('repositories') WHERE name = 'object_format'")
        older.go_back(db, 2)
        db.close()
        before = {r.path: (h.state(r.path), repos.refs(r.path)) for r in there}
        assert h.version_of(data) == 2
        done = ops.answer("migrate", "--data", data)
        assert (done["from"], done["schema"]) == (2, h.newest()) and done["snapshot"].endswith("-v2.db"), done
        db = repos.connect(data)
        assert db.execute("SELECT * FROM repositories ORDER BY id").fetchall() == rows and {row[at] for row in rows} == {"sha1"}
        db.close()
        # No file of them was touched, and they go on.
        assert {r.path: (h.state(r.path), repos.refs(r.path)) for r in there} == before
        assert ops.answer("doctor", "--data", data, "--full")["ok"]
        there[0].commit(9)
        there[0].push()
        assert ops.answer("maintenance", "run", "--data", data)["repositories"][0]["result"] == "done"


def a_killed_update_is_repaired():
    with h.scratch() as top:
        data = top + "/old"
        before = installed(data)
        identity = h.instance(data)
        # The snapshot has been published, but SQLite has not finished syncing the new schema.
        killed(build_shim(top), h.database(data) + "-wal", "migrate", "--data", data, at=2)
        assert contents(data) == before
        assert h.version_of(data) < h.newest()
        [snapshot] = h.snapshots(data)
        check_snapshot(snapshot, before)
        ops.run("migrate", "--data", data)
        assert h.version_of(data) == h.newest()
        assert contents(data) == before and h.instance(data) == identity
        assert not os.listdir(data + "/tmp")


if __name__ == "__main__":
    h.main([an_update_keeps_everything, repositories_from_before_object_formats, a_killed_update_is_repaired])
