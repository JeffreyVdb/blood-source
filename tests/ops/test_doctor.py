"""doctor on healthy, broken and running data directories."""

import os
import threading

import harness as h
import ops


def findings(data, *more, code=0):
    """What doctor found, as {check: [(level, text)]}."""
    seen = ops.answer("doctor", "--data", data, *more, code=code)
    assert seen["ok"] == (code == 0), seen
    out = {}
    for f in seen["findings"]:
        assert f["what"] and f["level"] in ("ok", "note", "problem"), f
        out.setdefault(f["check"], []).append((f["level"], f["what"] + " " + f["next"]))
    return out


def problem(found, check, text):
    assert any(level == "problem" and text in what for level, what in found[check]), found


def healthy():
    with h.scratch() as top:
        data = top + "/data"
        ops.filled(data)
        before = ops.state(data)
        found = findings(data)
        assert {level for all in found.values() for level, _ in all} == {"ok"}, found
        assert {"configuration", "data directory", "disk", "server", "database", "snapshots"} <= set(found)
        assert "No problems found." in ops.run("doctor", "--data", data)
        assert ops.state(data) == before, "doctor changed something"
        assert "git version" in found["git"][0][1]
        # With backups, finished and not.
        os.mkdir(top + "/b")
        problem(findings(data, "--backups", top + "/b", code=3), "backups", "There is no backup")
        path = ops.answer("backup", top + "/b", "--data", data)["path"]
        os.mkdir(top + "/b/blood-source-1.partial")
        found = findings(data, "--backups", top + "/b")["backups"]
        assert os.path.basename(path) in found[0][1] and found[1][0] == "note" and "1.partial" in found[1][1], found


def beside_a_server():
    with h.scratch() as top:
        data = top + "/data"
        w = ops.server(data, "a")
        for _ in range(5):
            found = findings(data)
            assert f"Process {w.process.pid} " in found["server"][0][1], found
            assert "leftovers" not in found, found
        w.kill()
        assert not any(line.startswith("E ") for line in w.lines)
        # What the killed server left does not alarm doctor, and doctor does not harm it.
        assert found.keys() == findings(data).keys()
        h.check_ledger(data, h.acknowledged(w.lines))


def a_server_can_start_while_doctor_looks():
    with h.scratch() as top:
        data = top + "/data"
        ops.filled(data, 1)
        done = threading.Event()

        def look():
            while not done.is_set():
                ops.run("doctor", "--data", data)

        lookers = [threading.Thread(target=look) for _ in range(3)]
        for t in lookers:
            t.start()
        try:
            for _ in range(20):
                status, lines = h.run("start", data)
                assert status == 0, lines
        finally:
            done.set()
            for t in lookers:
                t.join()


def broken():
    with h.scratch() as top:
        data = top + "/data"
        problem(findings(data, code=3), "data directory", "does not exist")
        assert not os.path.exists(data)
        os.mkdir(data, 0o700)
        problem(findings(data, code=3), "database", "There is no database")
        ops.filled(data, 300)
        os.chmod(data, 0o777)
        problem(findings(data, code=3), "data directory", "chmod 700")
        os.chmod(data, 0o755)
        assert findings(data)["data directory"][0][0] == "note"
        os.chmod(data, 0o700)

        with open(data + "/tmp/left", "w"):
            pass
        assert findings(data)["leftovers"][0][0] == "note"
        with open(data + "/restore-unfinished", "w"):
            pass
        problem(findings(data, code=3), "restore", "did not finish")
        os.remove(data + "/restore-unfinished")

        snapshot = data + "/snapshots/20260101T000000000Z-v1.db"
        with open(snapshot, "wb") as f:
            f.write(b"nonsense" * 1000)
        problem(findings(data, code=3), "snapshots", "damaged")
        os.remove(snapshot)

        # A database that is newer than this program.
        other = top + "/newer"
        assert h.run("open", other, "base")[0] == 0
        problem(findings(other, code=3), "database", "newer than this program")

        with open(h.database(data), "r+b") as f:
            f.seek(4096 * 5)
            f.write(b"\xa5" * 4096 * 20)
        problem(findings(data, code=3), "database", "damaged")
        with open(h.database(data), "wb") as f:
            f.write(b"This is no database." * 500)
        problem(findings(data, code=3), "database", "")
        with open(h.database(data), "wb"):
            pass
        problem(findings(data, code=3), "database", "There is no database")
        if os.geteuid() != 0:
            os.chmod(data, 0)
            problem(findings(data, code=3), "data directory", "Permission denied")
            os.chmod(data, 0o700)


if __name__ == "__main__":
    h.main([healthy, beside_a_server, a_server_can_start_while_doctor_looks, broken])
