"""A database that the program of phase 1 made is brought up to date by this one."""

import os
import shutil
import signal
import sqlite3
import subprocess
import time

import harness as h
import older
import ops
import repos
from test_kill import PATIENCE, killed, side_by_side

OLD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "phase1")
ROWS = 500  # with the filler about 3 MB, so that making the snapshot takes long enough to be killed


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


def a_killed_update_keeps_memberships():
    """Migration 26 replaces the table. Stop after the copy starts writing to the log, before it commits."""
    with h.scratch() as top:
        data = top + "/data"
        installed(data)
        # Use the old table, with its old constraints, and the checksums of the shipped migrations.
        ops.run("migrate", "--data", top + "/new")
        db = sqlite3.connect(h.database(data))
        older.apply_through(db, 25, after=1)
        db.execute("ATTACH DATABASE ? AS fresh", (h.database(top + "/new"),))
        db.execute("INSERT INTO schema_migrations SELECT * FROM fresh.schema_migrations WHERE version BETWEEN 2 AND 25")
        # Enough rows that SQLite spills pages to the log while the transaction is still open.
        db.executemany("INSERT INTO accounts (id, kind, name, name_key, created_at, updated_at) VALUES (?, ?, ?, ?, 1, 1)",
                       [(n, "person" if n <= 1000 else "organisation", f"a{n}", f"a{n}") for n in range(1, 1201)])
        db.execute("""INSERT INTO organisation_members
                      SELECT o.id, p.id, CASE p.id % 3 WHEN 0 THEN 'owner' WHEN 1 THEN 'writer' ELSE 'reader' END,
                             p.id % 2, o.id * 1000 + p.id
                      FROM accounts o, accounts p WHERE o.kind = 'organisation' AND p.kind = 'person' AND p.id > 0""")
        assert db.execute("SELECT count(*) FROM organisation_members").fetchone() == (200_000,)
        db.commit()
        db.close()

        wal = h.database(data) + "-wal"
        assert not os.path.exists(wal)
        with subprocess.Popen(ops.command("migrate", "--data", data), env={"PATH": os.environ["PATH"]}) as process:
            end = time.monotonic() + 60
            try:
                while process.poll() is None and time.monotonic() < end:
                    if os.path.exists(wal) and os.path.getsize(wal) > 32768:
                        break
                    time.sleep(0.001)
                else:
                    raise AssertionError("did not see the membership copy in the log")
            finally:
                process.kill()
                process.wait()
            assert process.returncode == -signal.SIGKILL

        [snapshot] = h.snapshots(data)
        assert snapshot.endswith("-v25.db"), snapshot

        def check_memberships(version):
            with h.copy_of(data) as db:
                h.check_sound(db)
                assert db.execute("SELECT max(version) FROM schema_migrations").fetchone() == (version,)
                db.execute("ATTACH DATABASE ? AS old", (snapshot,))
                query = "SELECT * FROM {}.organisation_members ORDER BY organisation_id, account_id"
                before = db.execute(query.format("old"))
                after = db.execute(query.format("main"))
                for previous, current in zip(before, after, strict=True):
                    assert current == previous, (previous, current)

        check_memberships(25)
        ops.run("migrate", "--data", data)
        check_memberships(h.newest())


def deleting_waits_after_an_update_only_if_the_server_was_off():
    """The database of a server as it was before migration 20, which writes down what the clock says."""
    now, day = int(time.time() * 1000), 86_400_000
    kills = 0
    with h.scratch() as top:
        repos.installation(top + "/old")
        repos.Repository(top + "/old", "one")
        db = repos.connect(top + "/old")
        older.go_back(db, 19)
        db.execute("DELETE FROM schedules")
        db.commit()
        db.close()
        for last in (None, now - 3 * day, now - 3_600_000):
            data = f"{top}/{last}"
            shutil.copytree(top + "/old", data)
            db = repos.connect(data)
            db.execute("INSERT INTO schedules (kind, rule, next_at, last_finished_at) VALUES ('cleanup', '', 0, ?)", (last,))
            db.commit()
            db.close()
            for n in range(12):
                kills += killed(["migrate", "--data", data], n * 0.004)
            ops.run("migrate", "--data", data)
            with h.copy_of(data) as db:
                assert db.execute("SELECT * FROM clock").fetchall() == [(1, last or 0, 0, 0)]
            ops.run("maintenance", "run", "--data", data)
            with h.copy_of(data) as db:
                [(seen, settled)] = db.execute("SELECT seen_at, settled_at FROM clock").fetchall()
            waits = last is None or last < now - day
            assert (settled >= now and seen >= now) if waits else settled == 0, (last, seen, settled)
    return f"{kills} kills"


def the_old_program_refuses_it_afterwards():
    old = os.environ.get("BLOOD_SOURCE_PHASE1")
    if not old:
        raise h.Skipped("BLOOD_SOURCE_PHASE1 does not name the program of phase 1, see tests/ops/phase1/README.md")
    with h.scratch() as top:
        data = top + "/data"
        installed(data)
        ops.run("migrate", "--data", data)
        before = h.state(data)
        for words in (["serve", "--listen", "127.0.0.1:0"], ["migrate"], ["migrate", "--status"]):
            done = subprocess.run([old, *words, "--data", data], capture_output=True, text=True, timeout=20, env={"PATH": os.environ["PATH"]})
            assert done.returncode == 1 and "is newer than this program" in done.stderr, (words, done)
        assert h.state(data) == before, "the old program changed something"


def a_killed_update_is_repaired():
    with h.scratch() as top:
        before = installed(top + "/old")
        identity = h.instance(top + "/old")
        shutil.copytree(top + "/old", top + "/trial")
        began = time.monotonic()
        ops.run("migrate", "--data", top + "/trial")
        usual = time.monotonic() - began
        wanted = schema(top + "/trial")

        def work(who, rng, end):
            kills = halfway = rounds = 0
            while time.monotonic() < end or (not halfway and time.monotonic() < end + PATIENCE):
                data = f"{top}/{who}-{rounds}"
                rounds += 1
                shutil.copytree(top + "/old", data)
                for _ in range(rng.randint(1, 4)):
                    kills += killed(["migrate", "--data", data], rng.random() * usual * 1.1)
                    version = h.version_of(data)
                    halfway += version == 1
                    # Each migration is there as a whole or not at all, and so is what was there before.
                    assert contents(data) == before
                    assert version > 1 or "accounts" not in {name for _, name, _ in schema(data)}, "half an update"
                ops.run("migrate", "--data", data)
                assert h.version_of(data) == h.newest() and schema(data) == wanted
                assert contents(data) == before and h.instance(data) == identity
                assert any(path.endswith("-v1.db") for path in h.snapshots(data)), "an update without a snapshot"
                for path in h.snapshots(data):
                    check_snapshot(path, before, range(1, h.newest()))
                assert os.listdir(data + "/tmp") == []
                shutil.rmtree(data)
            return kills, halfway, rounds

        kills, halfway, rounds = side_by_side(work)
        assert halfway > 0, "no kill came in time"
        return f"{kills} kills, {halfway} of them before the update was done, {rounds} databases"


if __name__ == "__main__":
    h.main([
        an_update_keeps_everything, repositories_from_before_object_formats, deleting_waits_after_an_update_only_if_the_server_was_off,
        the_old_program_refuses_it_afterwards,
        a_killed_update_is_repaired, a_killed_update_keeps_memberships,
    ])
