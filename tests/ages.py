"""Lets things in a test be old. The server deletes nothing for its age until its clock went on for that long without a jump."""

import contextlib
import sqlite3
import time
from pathlib import Path


def trust_the_clock(data, ahead=0):
    """As if the server of this data directory had been running since 1970. Its clock is `ahead` by so many milliseconds."""
    with contextlib.closing(sqlite3.connect(Path(data) / "blood-source.db", timeout=20)) as db, db:
        db.execute("UPDATE clock SET seen_at = ?, settled_at = 0", (int(time.time() * 1000) + ahead,))
