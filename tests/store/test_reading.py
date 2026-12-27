"""Another process reads and copies the database while the server writes."""

import os

import harness as h


def reading_and_copying_beside_a_server():
    with h.scratch() as top:
        data = top + "/data"
        assert h.run("start", data) == (0, [f"open from 0 to {h.newest()}"])
        w = h.Writer("write", data, "a", 4)
        copies = 0
        end = h.time.monotonic() + h.SECONDS / 2
        while h.time.monotonic() < end:
            seen = len(w.lines)
            w.wait_for(lambda lines: len(lines) > seen + 20)
            acked = h.acknowledged(list(w.lines))
            os.mkdir(f"{top}/copy{copies}")
            status, lines = h.run("copy", data, h.database(f"{top}/copy{copies}"))
            assert status == 0, lines
            # What was acknowledged before the copy began is in it, and nothing by halves.
            h.check_ledger(f"{top}/copy{copies}", acked)
            assert os.listdir(f"{top}/copy{copies}") == ["blood-source.db"]
            copies += 1
            # The writer migrated further than this program would, so it only reports that.
            status, lines = h.run("look", data)
            assert status == 1 and f"status current={h.newest('base')} known={h.newest()} pending=0 problem=true" in lines[0], lines
            status, lines = h.run("open", data, "base")
            assert status == 1 and "Locked" in lines[0], "a reader made the server lose its lock"
        w.kill()
        assert not any(line.startswith("E ") for line in w.lines), w.lines[-3:]
        h.check_ledger(data, h.acknowledged(w.lines))
        return f"{copies} copies, {sum(map(len, h.acknowledged(w.lines).values()))} commits beside them"


def looking_changes_nothing():
    with h.scratch() as top:
        data = top + "/data"
        status, lines = h.run("look", data)
        assert status == 1 and "NoDatabase" in lines[0] and not os.path.exists(data), lines
        assert h.run("start", data)[0] == 0
        before = h.digest(h.database(data))
        status, lines = h.run("look", data)
        assert status == 0 and f"open for reading at version {h.newest()}" in lines and "Usage" in lines[-1], lines
        assert h.digest(h.database(data)) == before
        assert h.run("start", data) == (0, [f"open from {h.newest()} to {h.newest()}"])


if __name__ == "__main__":
    h.main([reading_and_copying_beside_a_server, looking_changes_nothing])
