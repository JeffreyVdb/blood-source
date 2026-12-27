"""Backups beside a server that writes, and places that a backup must not go to."""

import os
import stat
import time

import harness as h
import ops


def beside_a_busy_server():
    with h.scratch() as top:
        data, there = top + "/data", top + "/backups"
        os.mkdir(there)
        w = ops.server(data, "a")
        count = 0
        end = time.monotonic() + h.SECONDS
        while time.monotonic() < end:
            seen = len(w.lines)
            w.wait_for(lambda lines: len(lines) > seen + 20)
            acked = h.acknowledged(list(w.lines))
            made = ops.answer("backup", there, "--data", data)
            assert made["notes"] == [] and made["path"] in ops.finished(there), made
            assert ops.answer("backup", "verify", made["path"])["ok"]
            restored = f"{top}/restored{count}"
            ops.run("restore", made["path"], "--data", restored)
            # What was acknowledged before the backup began is in it, and nothing by halves.
            h.check_ledger(restored, acked)
            count += 1
        assert w.process.poll() is None, "the server stopped"
        w.kill()
        assert not any(line.startswith("E ") for line in w.lines), "a backup disturbed the server"
        h.check_ledger(data, h.acknowledged(w.lines))
        # A server can go on with what was restored.
        status, lines = h.run("serve", restored, "later", 1, 9)
        assert status == 0, lines
        return f"{count} backups, {sum(map(len, h.acknowledged(w.lines).values()))} commits beside them"


def only_the_owner_can_read_it():
    with h.scratch() as top:
        ops.filled(top + "/data", 3)
        os.mkdir(top + "/b", 0o755)
        before = os.umask(0)
        try:
            path = ops.answer("backup", top + "/b", "--data", top + "/data")["path"]
            ops.run("restore", path, "--data", top + "/new")
        finally:
            os.umask(before)
        for start in (path, top + "/new"):
            for where, dirs, files in os.walk(start):
                assert stat.S_IMODE(os.stat(where).st_mode) == 0o700, where
                for name in files:
                    if name != "lock":  # holds a process id and a time
                        assert stat.S_IMODE(os.stat(f"{where}/{name}").st_mode) == 0o600, name


def places_that_are_refused():
    with h.scratch() as top:
        data = top + "/data"
        assert "There is no database" in ops.run("backup", top, "--data", data, code=1)
        assert not os.path.exists(data)
        ops.filled(data, 3)
        before = ops.state(data)
        os.symlink(data + "/snapshots", top + "/link")
        for place in (data, data + "/tmp", data + "/../data/snapshots", top + "/link"):
            assert "inside the data directory" in ops.run("backup", place, "--data", data, code=1)
        assert "does not exist" in ops.run("backup", "verfy", "--data", data, code=1)
        assert "backup verify" in ops.run("backup", "verfy", "--data", data, code=1)
        with open(top + "/file", "w"):
            pass
        assert "not a directory" in ops.run("backup", top + "/file", "--data", data, code=1)
        assert ops.state(data) == before, "a refused backup changed the data directory"
        if os.geteuid() != 0:
            os.mkdir(top + "/closed", 0o500)
            assert "Permission denied" in ops.run("backup", top + "/closed", "--data", data, code=1)
            os.mkdir(top + "/b")
            os.chmod(h.database(data), 0)
            assert "No backup was made" in ops.run("backup", top + "/b", "--data", data, code=1)
            assert os.listdir(top + "/b") == []


def a_damaged_database_makes_no_backup():
    with h.scratch() as top:
        data = top + "/data"
        ops.filled(data, 300)
        os.mkdir(top + "/b")
        with open(h.database(data), "r+b") as f:
            f.seek(4096 * 5)
            f.write(b"\xa5" * 4096 * 20)
        assert "damaged" in ops.run("backup", top + "/b", "--data", data, code=1)
        assert os.listdir(top + "/b") == []


if __name__ == "__main__":
    h.main([beside_a_busy_server, only_the_owner_can_read_it, places_that_are_refused, a_damaged_database_makes_no_backup])
