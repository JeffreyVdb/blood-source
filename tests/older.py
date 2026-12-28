"""Takes a database back to an earlier version, for tests that then update it.

What to undo is read from the migrations themselves, so a new one needs nothing here, unless it does
more than make tables, indexes and columns. Migration 12 also writes the account in whose name jobs act.
"""

import pathlib
import re
import sqlite3

HERE = pathlib.Path(__file__).resolve().parent.parent / "server" / "src" / "store" / "migrations"


def _shape(db):
    names = {(kind, name) for kind, name in db.execute("SELECT type, name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'")}
    columns = {(t, c) for kind, t in names if kind == "table" for (c,) in db.execute("SELECT name FROM pragma_table_info(?)", (t,))}
    return names, columns


def go_back(db, version):
    """`db` is an open connection. What was in later tables and columns is gone."""
    then = sqlite3.connect(":memory:")
    for file in sorted(HERE.glob("0*.blood")):
        if int(file.name[:4]) <= version:
            then.executescript(re.search(r'r#"(.*?)"#', file.read_text(encoding="utf-8"), re.S).group(1))
    names, columns = _shape(then)
    # Migration 21 changes the columns of an index and keeps its name. Restore the earlier
    # definition before dropping a column that the new one still needs.
    indexes = "SELECT name, sql FROM sqlite_master WHERE type = 'index' AND sql IS NOT NULL"
    previous = dict(then.execute(indexes))
    then.close()
    have, there = _shape(db)
    ours = {name for (name,) in db.execute("SELECT name FROM sqlite_master WHERE name = 'schema_migrations'")}
    db.execute("PRAGMA foreign_keys = OFF")
    for name, sql in dict(db.execute(indexes)).items():
        if name in previous and previous[name] != sql:
            db.execute(f'DROP INDEX "{name}"')
            db.execute(previous[name])
    for kind in ("trigger", "view", "index", "table"):
        for what, name in sorted(have - names):
            if what == kind and name not in ours:
                db.execute(f'DROP {kind} "{name}"')
    kept = {name for kind, name in names if kind == "table"}
    for table, column in sorted(there - columns):
        if table in kept:
            db.execute(f'ALTER TABLE "{table}" DROP COLUMN "{column}"')
    if version < 12:
        db.execute("DELETE FROM accounts WHERE id = -2")
    db.execute("DELETE FROM schema_migrations WHERE version > ?", (version,))
