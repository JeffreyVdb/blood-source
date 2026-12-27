"""Kill the writer at random moments. Nothing that was acknowledged may be missing.

This proves that a crash of the process loses nothing. It says nothing about a power cut: the
kernel keeps what was written. test_durability.py checks that every commit is synced.
"""

import random
import time

import harness as h


def random_kills_lose_nothing():
    acked = {}
    rounds = 0
    with h.scratch() as top:
        data = top + "/data"
        end = time.monotonic() + h.SECONDS
        # On a slow disk it goes on until there is enough to prove something.
        while time.monotonic() < end or (sum(map(len, acked.values())) <= 100 and time.monotonic() < end + 60):
            w = h.Writer("write", data, f"r{rounds}", random.randint(1, 8))
            # Now and then the kill hits the start, with its recovery of the log.
            if random.random() < 0.8:
                w.wait_for(lambda lines: any(line.startswith("open") for line in lines))
            time.sleep(random.random() ** 2 * 0.4)
            w.kill()
            assert not any(line.startswith(("E ", "refused")) for line in w.lines), w.lines[-3:]
            h.merge(acked, h.acknowledged(w.lines))
            if h.os.path.exists(h.database(data)) and any(acked.values()):
                h.check_ledger(data, acked)
            rounds += 1
        # The server's own way of opening accepts it too.
        status, lines = h.run("open", data, "base")
        assert status == 0, lines
        h.check_ledger(data, acked)
    total = sum(map(len, acked.values()))
    assert total > 100, f"only {total} commits, that proves little"
    return f"{rounds} kills, {total} acknowledged commits"


if __name__ == "__main__":
    h.main([random_kills_lose_nothing])
