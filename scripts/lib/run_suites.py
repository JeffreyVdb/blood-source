"""Runs external suites for scripts/check: two at a time, sharing a lock for the runner store.

    python3 -I scripts/lib/run_suites.py BINARY suite...

Each line of a suite appears while it runs, with the name of the suite before it. All of them run, also when
one fails, and the last lines say which did. Python's standard library only.
"""

import contextlib
import ctypes
import fcntl
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SIDE_BY_SIDE = int(os.getenv("CHECK_PARALLEL", "2"))
LIMIT = 12 * 60

# Only these suites own the same Podman store. Give them one lock and let others run beside them.
RUNNERS = {"actions_whole", "runner", "runner_setup"}

# Only these suites need privileges unavailable inside our CI image.
SKIPPED = 77
IN_JOB = os.getenv("BLOOD_SOURCE_CI_IMAGE") == "1" and os.getenv("GITHUB_SERVER_URL") != "https://github.com"

printing = threading.Lock()


def say(*words):
    print(*words, flush=True)


def end_children(can_sudo):
    # As a subreaper we inherit even grandchildren that changed session and lost their
    # parent before the timeout. Each pid stays ours until we reap it.
    remaining = set()
    while children := set(map(int, Path("/proc/thread-self/children").read_text().split())) - remaining:
        for pid in children:
            try:
                os.kill(pid, signal.SIGKILL)
            except PermissionError:
                # Processes under a subordinate uid have to go through Podman.
                if not can_sudo or subprocess.run(["sudo", "-n", "kill", "-KILL", str(pid)], timeout=5).returncode:
                    remaining.add(pid)
        for pid in children - remaining:
            os.waitpid(pid, 0)


def end_containers(suite, directory):
    # systemd starts these outside our process tree. Only the test installation has this slice.
    if suite == "runner_setup" and (directory / "machine").exists() and Path("/sys/fs/cgroup/bs_runner_test.slice").exists():
        subprocess.run(["sudo", "-n", "systemctl", "stop", "bs_runner_test.slice"], timeout=30, check=True)
    store = directory / "store"
    if suite in ("runner", "actions_whole") and store.is_dir():
        # World records its own storage after locking it. A later suite may already have taken over.
        with (store / "lock").open() as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            runroot = directory / "runroot"
            if lock.read() == directory.name and runroot.is_dir():
                subprocess.run(["podman", f"--root={store.resolve()}/images", f"--runroot={runroot.resolve()}",
                                "rm", "--all", "--force", "--time=0"], timeout=20, check=True)


def watch(suite, binary):
    # One single-threaded parent per suite. A subreaper shared by two suites could kill the other's children.
    pr_set_child_subreaper = 36
    if ctypes.CDLL(None, use_errno=True).prctl(pr_set_child_subreaper, 1, 0, 0, 0):
        raise OSError(ctypes.get_errno(), "cannot become a child subreaper")
    words = [sys.executable, "-u", f"tests/{suite}/run.py"]
    if os.access(binary, os.X_OK):
        words.append(binary)
    if suite == "web":
        words += os.environ.get("WEB_FILES", "").split()

    def expired(*_):
        raise TimeoutError

    with tempfile.TemporaryDirectory(prefix="bs-suite-") as directory:
        signal.signal(signal.SIGALRM, expired)
        signal.alarm(LIMIT)
        try:
            leader = os.posix_spawn(words[0], words, {**os.environ, "BLOOD_SOURCE_SUITE": directory})
            # Suites kill hundreds of processes. Reap orphans as they exit.
            while True:
                pid, status = os.wait()
                if pid == leader:
                    code = os.waitstatus_to_exitcode(status)
                    break
        except TimeoutError:
            say(f"\n{suite} timed out after {LIMIT} s")
            code = 124
        finally:
            signal.alarm(0)
            signal.signal(signal.SIGALRM, signal.SIG_DFL)
        if code:
            # Cleanup must not hold up the remaining suites either.
            signal.alarm(45)
            try:
                changes_machine = os.environ.get("GITHUB_ACTIONS") == "true" or os.environ.get("BLOOD_SOURCE_TEST_ROOT")
                end_children(suite == "runner_setup" and changes_machine)
            finally:
                end_containers(suite, Path(directory))
        return code


def follow(suite, process, output):
    """Prints what the process writes into the file, line by line, until it is over."""
    at, rest, over = 0, b"", False
    while not over:
        with contextlib.suppress(subprocess.TimeoutExpired):
            process.wait(0.5)
        # Asked before the last look, so that nothing is missed that came between.
        over = process.poll() is not None
        # What a suite left running may go on writing. Only what is there now counts.
        end = os.fstat(output.fileno()).st_size
        while at < end and (part := os.pread(output.fileno(), min(1 << 16, end - at), at)):
            at += len(part)
            *lines, rest = (rest + part).split(b"\n")
            tell(suite, lines)
    if rest:
        tell(suite, [rest])


def tell(suite, lines):
    with printing:
        sys.stdout.buffer.write(b"".join(suite.encode() + b" | " + line + b"\n" for line in lines))
        sys.stdout.buffer.flush()


def run(suite, binary):
    began = time.monotonic()
    with printing:
        say(f"--- tests/{suite}/run.py")
    # A file: a child that inherited stderr can keep a pipe open long after the suite has exited.
    with tempfile.TemporaryFile() as output:
        process = subprocess.Popen([sys.executable, "-I", __file__, "--watch", suite, binary], cwd=ROOT,
                                   stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT)
        follow(suite, process, output)
    code, seconds = process.returncode, time.monotonic() - began
    if code == SKIPPED and IN_JOB and suite in RUNNERS:
        result = "SKIPPED"
    else:
        result = "ok" if code == 0 else f"FAILED with exit code {code}"
    with printing:
        say(f"    {suite}: {result} in {seconds:.0f} s")
    return result


def main():
    binary, *suites = sys.argv[1:]
    if not suites:
        sys.exit("run_suites: no suites")
    def check(suite):
        if suite not in RUNNERS:
            return run(suite, binary)
        # check_vm.py runs runner_setup on another machine during a local check.
        with (ROOT / "build/check-runner.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            return run(suite, binary)

    with ThreadPoolExecutor(SIDE_BY_SIDE) as pool:
        results = list(pool.map(check, suites))
    failed = [s for s, result in zip(suites, results) if result.startswith("FAILED")]
    skipped = [s for s, result in zip(suites, results) if result == "SKIPPED"]
    say(f"{len(suites)} suites, " + (f"{len(skipped)} skipped: {' '.join(skipped)}, " if skipped else "")
        + f"{len(failed)} failed" + (f": {' '.join(failed)}" if failed else ""))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--watch"]:
        sys.exit(watch(*sys.argv[2:]))
    main()
