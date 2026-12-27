"""Takes a database back to an older schema, for tests of what an update does with one."""

import re
from pathlib import Path

MIGRATIONS = Path(__file__).resolve().parents[1] / "server/src/store/migrations"


def without_phase_4():
    """SQL that undoes migrations 6 to 8: their tables, newest first, and what they added to `repositories`."""
    tables = [name for file in ("0006_issues", "0007_merge_requests", "0008_webhooks")
              for name in re.findall(r"^CREATE TABLE (\w+)", (MIGRATIONS / f"{file}.blood").read_text(encoding="utf-8"), re.M)]
    return "".join(f"DROP TABLE {name};\n" for name in reversed(tables)) + """
        DROP INDEX repositories_by_origin;
        ALTER TABLE repositories DROP COLUMN fork_of;
        ALTER TABLE repositories DROP COLUMN stays_private;
        DELETE FROM schema_migrations WHERE version >= 6;
    """
