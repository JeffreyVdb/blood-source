#!/usr/bin/env python3
"""Restart while Git holds reference locks or has just committed a push.
The first push was acknowledged. It must still be there after the restart.
"""

import concurrent.futures
import fcntl
import os
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "store"))
from test_durability import SHIM, build_shim  # noqa: E402
from ages import trust_the_clock  # noqa: E402
from programs import write_program  # noqa: E402
from accounts import run as accounts  # noqa: E402
from git.world import SSHD, WAYS, World, processes  # noqa: E402


PACK_SHIM = SHIM + r"""
int linkat(int from, const char *old, int to, const char *name, int flags) {
    int (*real)(int, const char *, int, const char *, int) = dlsym(RTLD_NEXT, "linkat");
    // Quick maintenance removed the old pack between linkat and opening it for comparison.
    if (strncmp(name, "pack-", 5) == 0 && strstr(name, ".pack") && unlink(getenv("VANISH")) == 0) {
        note("gone", name);
        errno = EEXIST;
        return -1;
    }
    if (strncmp(name, "pack-", 5) == 0 && strstr(name, ".idx") && unlink(getenv("FAIL_LINK")) == 0) {
        note("full", name);
        errno = ENOSPC;
        return -1;
    }
    int rc = real(from, old, to, name, flags);
    if (rc == 0) note("linked", name);
    return rc;
}
"""


def pushed_pack(top):
    """Git gets a clean environment. Give the recorder to receive-pack and the hook it starts."""
    top = Path(top) / "push"
    top.mkdir()
    w = World(top, people=("bob",), ssh=False)
    try:
        log, full, program = top / "log", top / "full", top / "git"
        vanish = top / "vanish"
        env = dict(build_shim(str(top), PACK_SHIM), FAIL_LINK=str(full), VANISH=str(vanish))
        exports = " ".join(f"{key}={shlex.quote(value)}" for key, value in env.items())
        write_program(program, f'#!/bin/sh\nexport {exports}\nexec {shlex.quote(shutil.which("git"))} "$@"\n')
        w.start(BLOOD_SOURCE_GIT_PROGRAM=str(program))
        r = w.create("tool")["id"]
        repo = w.directory(r)
        here = w.make()
        url = w.url("bob/tool", "bob", "http")
        with w.unmaintained():
            log.write_text("")
            vanish.touch()
            w.git("bob", "push", "-q", url, "main", cwd=here)
            events = log.read_text().splitlines()
            before = events[:events.index(f"synced {repo}/refs/heads/main.lock")]
            packs = repo / "objects/pack"
            assert before.count(f"synced {packs}") == 1, events
            linked = [line for line in before[:before.index(f"synced {packs}")] if line.startswith("linked ")]
            [pack] = packs.glob("*.pack")
            assert f"gone {pack.name}" in before, events
            assert linked == [f"linked {pack.stem}{ext}" for ext in (".pack", ".rev", ".idx") if pack.with_suffix(ext).exists()], events
            first = w.refs(r)
            lost = w.commit(here, "full")
            full.touch()
            refused = w.git("bob", "push", url, "main", cwd=here, ok=False)
            assert "full pack" in log.read_text() and "could not store the incoming pack" in refused.stderr, refused.stderr
            [partial] = set(packs.glob("*.pack")) - {pack}
            assert not partial.with_suffix(".idx").exists()
            w.server.kill()
        # A pack without its index is repaired first, then expires like any other unreachable pack.
        trust_the_clock(w.data)
        os.utime(partial, (1_600_000_000,) * 2)
        subprocess.run([w.program(), "maintenance", "run", "--full", "bob/tool", "--data", w.data], check=True, stdout=subprocess.PIPE)
        assert not partial.exists()
        w.git(None, "cat-file", "-e", lost, cwd=repo, ok=False)
        w.start()
        assert w.check(r) == first
    finally:
        w.close()


def edit_objects(top):
    """Stop just before update-ref. Every object of this edit must already be on disk, even on reuse."""
    top = Path(top) / "edits"
    top.mkdir()
    w = World(top, people=("bob",), ssh=False)
    gate = w.gate()
    try:
        w.start(**build_shim(str(top)), **gate.before_update_ref())
        r = w.create("tool")["id"]
        repo = w.directory(r)
        path = "repos/bob/tool/contents/a/b/c"
        log = top / "log"
        # Keep maintenance from removing loose files while checking their names.
        with (w.data / "repositories/maintenance.lock").open("a") as lock, concurrent.futures.ThreadPoolExecutor(1) as pool:
            fcntl.flock(lock, fcntl.LOCK_SH)
            sha = None
            for method, count in [("POST", 5), ("DELETE", 2), ("POST", 5)]:
                body = {"content": "eA=="} if method == "POST" else {"sha": sha}
                start = log.stat().st_size
                gate.close()
                try:
                    request = pool.submit(w.ask, "bob", method, path, body)
                    gate.until_reached(request.done)
                    synced = log.read_bytes()[start:].decode().splitlines()
                finally:
                    gate.open()
                answer = request.result()
                tip = answer["commit"]["sha"]
                if method == "POST":
                    sha = answer["content"]["sha"]
                tree = w.git(None, "rev-parse", tip + "^{tree}", cwd=repo).stdout.strip()
                children = w.git(None, "ls-tree", "-rt", "--format=%(objectname)", tip, cwd=repo).stdout.splitlines()
                ids = [tip, tree, *children]
                assert len(ids) == count, ids
                for oid in ids:
                    file = repo / "objects" / oid[:2] / oid[2:]
                    assert f"synced {file}" in synced, (method, file, synced)
                    at = synced.index(f"synced {file}")
                    directory = synced.index(f"synced {file.parent}", at + 1)
                    assert f"synced {repo}/objects" in synced[directory + 1:], synced
            w.server.kill()
        w.start()
        assert w.check(r)["refs/heads/main"] == tip
    finally:
        w.close()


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
        pushed_pack(top)
        print("ok      the pack is durable before Git moves a branch, or the push fails", flush=True)
        edit_objects(top)
        print("ok      edit, deletion and reuse sync all objects before moving the branch", flush=True)
        with concurrent.futures.ThreadPoolExecutor(5) as pool:
            for job in [pool.submit(half_a_repository, top), *(pool.submit(orphans, top, way, stage) for way in WAYS for stage in ("prepared", "committed"))]:
                job.result()
            print("ok      a Git that outlives its server changes nothing after the next start", flush=True)
    finally:
        shutil.rmtree(top, ignore_errors=True)


if __name__ == "__main__":
    main()
