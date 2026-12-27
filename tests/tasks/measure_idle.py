#!/usr/bin/env python3
"""How often an idle server wakes, and what that costs: tests/tasks/measure_idle.py [--seconds N] BINARY...

Each binary serves an empty data directory of its own, all at the same time. After ten seconds of
settling, the switches of every thread and the processor time are read, and once more at the end.
"""

import argparse
import os
import shutil
import signal
import subprocess
import tempfile
import time
from pathlib import Path


def reading(pid):
    """Voluntary switches of each thread, and the processor time of the process in milliseconds."""
    switches = {}
    for task in Path(f"/proc/{pid}/task").iterdir():
        for line in (task / "status").read_text().splitlines():
            if line.startswith("voluntary_ctxt_switches"):
                switches[task.name] = int(line.split()[1])
    # The run time in nanoseconds, more exact than the ticks in stat.
    spent = sum(int((t / "schedstat").read_text().split()[0]) for t in Path(f"/proc/{pid}/task").iterdir())
    return switches, spent / 1e6


def main():
    arguments = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    arguments.add_argument("--seconds", type=int, default=60)
    arguments.add_argument("binaries", nargs="+")
    a = arguments.parse_args()
    top = Path(tempfile.mkdtemp(prefix="blood-source-idle-"))
    servers = []
    try:
        for n, binary in enumerate(a.binaries):
            command = [os.path.abspath(binary), "serve", "--data", str(top / str(n)), "--listen", "127.0.0.1:0"]
            servers.append(subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=open(top / f"{n}.log", "w")))
        time.sleep(10)
        before = [reading(s.pid) for s in servers]
        time.sleep(a.seconds)
        for binary, server, (old, spent) in zip(a.binaries, servers, before):
            new, now = reading(server.pid)
            rows = sorted((new[t] - old.get(t, 0) for t in new), reverse=True)
            print(f"{binary}: {sum(rows)} switches in {a.seconds} s ({sum(rows) / a.seconds:.2f} a second), {now - spent:.1f} ms of processor time")
            print(f"  by thread: {[r for r in rows if r]}, and {rows.count(0)} threads that never woke")
    finally:
        for s in servers:
            s.send_signal(signal.SIGTERM)
        for s in servers:
            s.wait(30)
        shutil.rmtree(top)


if __name__ == "__main__":
    main()
