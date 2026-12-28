"""Another process reads and copies the database while the server writes."""

import os

import harness as h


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
    h.main([looking_changes_nothing])
