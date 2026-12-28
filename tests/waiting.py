"""What can be seen without asking a stuck server for an answer."""

import collections
import contextlib
import os
import signal
import sqlite3
import subprocess
from pathlib import Path


class Expired(AssertionError):
    """The test or a program it runs did not make progress."""


@contextlib.contextmanager
def deadline(what, seconds):
    """Bound a blocking call in the main thread. A poll and the commands it runs share one timer."""
    def stuck(*_):
        raise Expired(f"{what} timed out after {seconds} s\n{state(None, os.getpid())}")

    if signal.getitimer(signal.ITIMER_REAL)[0]:
        yield
        return
    previous = signal.signal(signal.SIGALRM, stuck)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def operation(proc):
    """Only known command words. URLs, paths and other arguments can contain secrets."""
    words = {b"pull", b"fetch", b"merge", b"clone", b"push", b"checkout", b"filter-process", b"smudge",
             b"clean", b"maintenance", b"gc", b"post-merge", b"git-lfs-authenticate"}
    with contextlib.suppress(OSError):
        return " ".join(arg.decode() for arg in (proc / "cmdline").read_bytes().split(b"\0")[1:] if arg in words)
    return ""


def sockets(pids):
    """Only the TCP connections of this process group."""
    try:
        table = subprocess.run(["ss", "-Htnp"], capture_output=True, timeout=3, check=True, text=True, errors="replace")
    except (OSError, subprocess.SubprocessError) as error:
        return [f"ss: {error}"]
    return [line for line in table.stdout.splitlines() if any(f"pid={pid}," in line for pid in pids)][:30]


def state(data, process, lines=()):
    """Bound the output and the database wait. Never print credentials."""
    report = []
    if process:
        if isinstance(process, int):
            pending = [process]
        else:
            report.append(f"pid {process.pid}, exit {process.poll()}")
            pending = [process.pid]
        seen = set()
        while pending and len(seen) < 30:
            pid = pending.pop()
            if pid in seen:
                continue
            seen.add(pid)
            proc = Path("/proc", str(pid))
            with contextlib.suppress(OSError):
                name = (proc / "comm").read_text().strip()
                waits = collections.Counter()
                for thread in (proc / "task").iterdir():
                    with contextlib.suppress(OSError):
                        waits[(thread / "wchan").read_text().strip()] += 1
                        pending.extend(map(int, (thread / "children").read_text().split()))
                report.append(f"{name} {operation(proc)} pid {pid} waits {dict(waits)}")
        report.extend(sockets(seen))
    if data:
        try:
            with contextlib.closing(sqlite3.connect(f"file:{data}/blood-source.db?mode=ro", uri=True, timeout=0.1)) as db:
                for name, query in [
                    ("tasks", "SELECT id, kind, state, attempts, due_at, cut_short FROM tasks ORDER BY due_at LIMIT 12"),
                    ("interrupted work", "SELECT * FROM careful_steps LIMIT 12"),
                    ("events", "SELECT name, position FROM event_consumers LIMIT 12"),
                ]:
                    report.append(f"{name}: {db.execute(query).fetchall()}")
        except sqlite3.Error as error:
            report.append(f"database: {error}")
    if lines:
        report.append(f"last messages: {[line['msg'] for line in lines[-12:] if line]}")
        for line in lines[-30:]:
            if line and line.get("msg") in ("request", "session"):
                fields = line.get("fields", {})
                safe = {key: fields[key] for key in ("method", "route", "status", "bytes", "ms", "cut_short", "result") if key in fields}
                report.append(f"{line.get('ts')} {line['msg']} {safe}")
    return "\n".join(report)
