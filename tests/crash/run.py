#!/usr/bin/env python3
"""Restart while Git holds reference locks or has just committed a push.
The first push was acknowledged. It must still be there after the restart.
"""

import concurrent.futures
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from git.world import SSHD, WAYS, World, processes  # noqa: E402

def orphans(top, way, stage):
    """The server dies while Git holds the locks of refs ("prepared") or has just moved them ("committed"),
    and Git goes on long after the next server has started. Random kills hardly ever leave it that long."""
    top = Path(top) / f"{way}-{stage}"
    top.mkdir()
    w = World(top)
    try:
        w.start()
        r = w.create("tool")["id"]
        here = w.make()
        url = w.url("bob/tool", "bob", way)
        w.git("bob", "push", "-q", url, "main", "main:refs/heads/old", cwd=here)
        before = w.check(r)
        acknowledged = before["refs/heads/main"]
        # Git runs this one of its hooks by itself. It leaves a sign when it was allowed to go on.
        hook = w.data / "hooks" / "reference-transaction"
        hook.write_text(f'#!/bin/sh\n[ "$1" = {stage} ] || exit 0\ntouch {top}/there\nwhile [ ! -e {top}/release ]; do sleep 0.02; done\ntouch {top}/late\n')
        hook.chmod(0o755)
        new = w.commit(here, "new")
        w.start_git("bob", "push", url, "main", cwd=here)
        end = time.monotonic() + 20
        while not (top / "there").exists():
            assert time.monotonic() < end, "Git never got there"
            time.sleep(0.01)
        w.server.kill()
        lived_on = set(processes(w))
        assert lived_on, "Git did not outlive the server, so this shows nothing"
        hook.unlink()
        w.start()
        # The new server may have started a Git of its own by now, to count the commits of a push.
        assert not lived_on & set(processes(w)), "a Git of the dead server was still alive after a restart"
        refs = w.check(r)

        if stage == "prepared":
            assert refs == before, refs
        else:
            assert refs == {**before, "refs/heads/main": new}, refs
        w.git("bob", "clone", "-q", w.url("bob/tool", "bob", way), "after")
        w.git(None, "merge-base", "--is-ancestor", acknowledged, "HEAD", cwd=w.work / "after")
        assert w.query("SELECT count(*) FROM pushes WHERE state IN ('open', 'repaired')") == [(0,)]
        (top / "release").touch()
        assert w.check(r) == refs and not (top / "late").exists(), "a Git of the dead server went on"
        # The same refs can be changed at once.
        w.git("bob", "push", "-q", "--force", w.url("bob/tool", "bob", way), "main", "main:refs/heads/new", "main:refs/heads/old", cwd=here)
        assert set(w.check(r).values()) == {new}
    finally:
        w.close()


def half_a_repository(top):
    """The server dies while `git init` runs, which goes on writing into `tmp` while the next one starts."""
    top = Path(top) / "init"
    top.mkdir()
    w = World(top)
    try:
        w.start()
        w.server.kill()
        place = w.data / "tmp" / ("a" * 32 + ".git")
        script = 'exec 9< "$1"; flock -s 9; n=0; while mkdir -p "$2/objects" 2> /dev/null || true; do n=$((n + 1)); : > "$2/objects/$n"; done'
        # As every Git of the server, it holds the lock by which the next server finds it.
        job = subprocess.Popen(["bash", "-c", script, "bash", w.data / "git.lock", place], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        while not (place / "objects" / "50").exists():
            assert job.poll() is None, "the writer ended by itself"
            time.sleep(0.005)
        w.start()
        assert job.wait(5) == -signal.SIGKILL, "it was not ended"
        assert not place.exists(), "half a repository was left"
        w.server.kill()
    finally:
        w.close()


def main():
    if len(sys.argv) > 1:
        accounts.BINARY = Path(sys.argv[1]).resolve()
    if not accounts.BINARY.is_file():
        sys.exit(__doc__)
    if not SSHD:
        sys.exit("This test needs sshd: install openssh-server.")
    top = tempfile.mkdtemp(prefix="bs-crash-")
    try:
        with concurrent.futures.ThreadPoolExecutor(5) as pool:
            for job in [pool.submit(half_a_repository, top), *(pool.submit(orphans, top, way, stage) for way in WAYS for stage in ("prepared", "committed"))]:
                job.result()
            print("ok      a Git that outlives its server changes nothing after the next start", flush=True)
    finally:
        shutil.rmtree(top, ignore_errors=True)


if __name__ == "__main__":
    main()
