"""What can be seen without asking a stuck server for an answer."""

import collections
import contextlib
import os
import re
import select
import signal
import sqlite3
import subprocess
import time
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


def identity(pid):
    fields = Path(f"/proc/{pid}/stat").read_bytes().rsplit(b") ", 1)[1].split()
    return int(fields[1]), int(fields[19])  # parent and start time


def lfs_stacks(job, descendants):
    """Ask just the timed-out Git command's own LFS children for Go stacks."""
    sent = []
    for pid in descendants.keys() - {job.pid}:
        with contextlib.suppress(OSError, ValueError, IndexError):
            # Pin the target before checking its executable and ancestry.
            fd = os.pidfd_open(pid)
            try:
                if Path(os.readlink(f"/proc/{pid}/exe")).name != "git-lfs":
                    continue
                parent = pid
                for _ in range(30):
                    current = identity(parent)
                    if current != descendants.get(parent):
                        break
                    parent = current[0]
                    if parent == job.pid and job.poll() is None and identity(parent) == descendants.get(parent):
                        signal.pidfd_send_signal(fd, signal.SIGQUIT)
                        sent.append(pid)
                        break
                    if parent not in descendants:
                        break
            finally:
                os.close(fd)
    if not sent:
        return []
    # Git passes the filter's stderr through. Drain while Go exits. A
    # retry of communicate() would also include all earlier Git messages.
    report = [f"git-lfs SIGQUIT sent to {sent}"]
    end = time.monotonic() + 1
    buf = bytearray()
    while len(buf) < 256 * 1024 and time.monotonic() < end:
        if not select.select([job.stderr], [], [], max(0, end - time.monotonic()))[0]:
            break
        chunk = os.read(job.stderr.fileno(), 8192)
        if not chunk:
            break
        buf.extend(chunk)
    # Only goroutine numbers and Go symbols. No arguments, source paths,
    # registers, URLs, credentials or other output from Git.
    for line in buf.splitlines():
        if len(report) >= 300:
            break
        if header := re.match(rb"goroutine ([0-9]{1,12}) ", line):
            report.append("goroutine " + header[1].decode())
        elif len(report) > 1 and (frame := re.match(rb"((?:[\w.-]+/)*[\w-]+(?:\.\(\*?\w+\))?(?:\.\w+)+)\(", line)):
            report.append("  " + frame[1][:144].decode())
    return report


def state(data, process, lines=(), *, git_timeout=False):
    """Bound the output and the database wait. Never print credentials."""
    report = []
    if process:
        if isinstance(process, int):
            pending = [process]
        else:
            report.append(f"pid {process.pid}, exit {process.poll()}")
            pending = [process.pid]
        seen = set()
        chain = {}
        while pending and len(seen) < 30:
            pid = pending.pop()
            if pid in seen:
                continue
            seen.add(pid)
            proc = Path("/proc", str(pid))
            with contextlib.suppress(OSError, IndexError, ValueError):
                if git_timeout:
                    chain[pid] = identity(pid)
                name = (proc / "comm").read_text().strip()
                waits = collections.Counter()
                for thread in (proc / "task").iterdir():
                    with contextlib.suppress(OSError):
                        waits[(thread / "wchan").read_text().strip()] += 1
                        pending.extend(map(int, (thread / "children").read_text().split()))
                report.append(f"{name} {operation(proc)} pid {pid} waits {dict(waits)}")
        report.extend(sockets(seen))
        if git_timeout:
            with contextlib.suppress(OSError, ValueError):
                report.extend(lfs_stacks(process, chain))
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
