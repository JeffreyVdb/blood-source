"""Kill the writer after increasing numbers of commits. Nothing that was acknowledged may be missing.

This proves that a crash of the process loses nothing. It says nothing about a power cut: the
kernel keeps what was written. test_durability.py checks that every commit is synced.
"""


import os

import harness as h


def acknowledged_writes_survive_a_kill():
    acked = {}
    with h.scratch() as top:
        data = top + "/data"
        for rounds, goal in enumerate((5, 23, 41), 1):
            w = h.Writer("write", data, f"r{rounds}", 3)
            w.wait_for(lambda lines: sum(map(len, h.acknowledged(lines).values())) >= goal)
            w.kill()
            assert not any(line.startswith(("E ", "refused")) for line in w.lines), w.lines[-3:]
            h.merge(acked, h.acknowledged(w.lines))
            assert os.path.exists(h.database(data)), "the acknowledged database disappeared"
            h.check_ledger(data, acked)
        # The server's own way of opening accepts it too.
        status, lines = h.run("open", data, "base")
        assert status == 0, lines
        h.check_ledger(data, acked)
    total = sum(map(len, acked.values()))
    assert total >= 69, f"only {total} commits, that proves little"
    return f"{rounds} kills, {total} acknowledged commits"


if __name__ == "__main__":
    h.main([acknowledged_writes_survive_a_kill])
