#!/usr/bin/env python3
"""Can a full repack be made in a directory of its own, and brought in later? tests/tasks/probe_work.py [SECONDS]

Plain git and nothing of ours. This was the question before `blood-source worker` was built: a full repack
leaves objects out, and people push while it runs. The answer was yes, in this way:

1. The server drops kept refs and entries of logs that are old. It writes down where every ref is, and what
   the logs name, and links the packs and the loose objects into a repository of its own, in that order.
2. There, `git pack-objects` makes the new packs, and Git the index over them with its bitmap and the graph of
   the commits. The real repository is not touched.
3. While no push is under way, the server asks Git whether all that refs lead to by now would be there without
   the old packs. If so, it links the new packs in, index last, then the index over all, then the graph, and
   deletes the old packs.

Meanwhile others push, force, delete, clone, and point new refs at what is about to go. The process that builds
or installs is killed with SIGKILL after each of its steps, by turns, and then does it again. After each round:

- every ref is where whoever pushed it was told, and what was replaced a moment ago is still held,
- `git fsck --full --connectivity-only` finds nothing missing, and the bitmap and the index are right,
- every clone that was made was whole.

For both formats of objects, and with symbolic links in place of hard ones, as on two file systems.
"""

import os
import random
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ENV = {
    "PATH": os.environ["PATH"], "HOME": "/nonexistent", "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1", "LC_ALL": "C",
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.org", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.org",
}
SERVER = ["-c", "receive.unpackLimit=1", "-c", "gc.auto=0", "-c", "receive.autogc=false", "-c", "core.logAllRefUpdates=always", "-c", "transfer.hideRefs=refs/kept/"]
# What was replaced longer ago than this may go. The server says 30 days.
KEEP_S = 3
STEPS = {"build": 0, "install": 0}


def git(*words, stdin=None, code=0, env=None):
    done = subprocess.run(["git", *map(str, words)], input=stdin, capture_output=True, text=True, env={**ENV, **(env or {})}, timeout=300)
    assert code is None or done.returncode == code, f"git {words}: {done.returncode}: {done.stdout[-500:]}{done.stderr[-2000:]}"
    return done.stdout.strip()


def refs(path):
    return dict(line.split(" ") for line in git("-C", path, "for-each-ref", "--format=%(refname) %(objectname)").splitlines())


def names(path, ending):
    return {n[: -len(ending)] for n in os.listdir(path) if n.startswith("pack-") and n.endswith(ending)}


def sync(path):
    fd = os.open(path, os.O_RDONLY)
    os.fsync(fd)
    os.close(fd)


class Steps:
    """Counts the steps of a process, and ends it after the one that it was told."""

    def __init__(self, die_at):
        self.at, self.die_at = 0, die_at

    def __call__(self):
        self.at += 1
        if self.at == self.die_at:
            os.kill(os.getpid(), signal.SIGKILL)


# --- What the server does before ---


def prepare(repo, work, symbolic):
    """The lock is not needed: whatever comes meanwhile is new, and nothing goes."""
    since = int(time.time()) - KEEP_S
    old = [n for n in refs(repo) if n.startswith("refs/kept/") and int(n.split("/")[2].split("-")[0]) < since * 1000]
    for name in old:
        git("-C", repo, "update-ref", "-d", name)
    git("-C", repo, "reflog", "expire", f"--expire=@{since}", f"--expire-unreachable=@{since}", "--all")
    # First where the refs are, then the objects. So all that they lead to is among these.
    held = refs(repo)
    logged = set()
    for top, _, files in os.walk(f"{repo}/logs"):
        for f in files:
            for line in Path(top, f).read_text().splitlines():
                logged.update(line.split(" ")[:2])
    there = git("-C", repo, "cat-file", "--batch-check", stdin="\n".join(sorted(logged)) + "\n").splitlines()
    logged = [line.split(" ")[0] for line in there if not line.endswith(" missing")]
    git("init", "-q", "--bare", "--template=", f"--object-format={git('-C', repo, 'rev-parse', '--show-object-format')}", f"{work}/git")
    link = os.symlink if symbolic else os.link
    packs = names(f"{repo}/objects/pack", ".idx")
    os.makedirs(f"{work}/git/objects/pack", exist_ok=True)
    for name in packs:
        for ending in ("pack", "rev", "mtimes", "idx"):
            if os.path.exists(f"{repo}/objects/pack/{name}.{ending}"):
                link(f"{repo}/objects/pack/{name}.{ending}", f"{work}/git/objects/pack/{name}.{ending}")
    for d in os.listdir(f"{repo}/objects"):
        if re.fullmatch("[0-9a-f]{2}", d):
            os.makedirs(f"{work}/git/objects/{d}", exist_ok=True)
            for f in os.listdir(f"{repo}/objects/{d}"):
                if not f.startswith("tmp"):
                    link(f"{repo}/objects/{d}/{f}", f"{work}/git/objects/{d}/{f}")
    lines = {**held, **{f"refs/logged/{n:06}": i for n, i in enumerate(logged)}}
    Path(f"{work}/git/packed-refs").write_text("".join(f"{lines[n]} {n}\n" for n in sorted(lines)))
    Path(f"{work}/old").write_text("\n".join(sorted(packs)))
    Path(f"{work}/since").write_text(str(since))


# --- The process that works beside, which never writes to the repository ---


def build(work, die_at):
    step, repo = Steps(die_at), f"{work}/git"
    since, pack = Path(f"{work}/since").read_text(), f"{repo}/objects/pack"
    old = Path(f"{work}/old").read_text().split()
    # What an earlier try left.
    for n in os.listdir(pack):
        if n.startswith(("tmp_", ".tmp-", "multi-pack-index")) or (n.startswith("pack-") and n.split(".")[0] not in old):
            os.unlink(f"{pack}/{n}")
    step()
    objects = ["-C", repo, "pack-objects", "-q", "--non-empty", "--delta-base-offset"]
    new = git(*objects, "--all", "--reflog", "--indexed-objects", "--keep-true-parents", f"{pack}/pack", stdin="").split()
    step()
    lists = "".join(f"pack-{i}.pack\n" for i in new) + "".join(f"-{n}.pack\n" for n in old if n[5:] not in new)
    new += [i for i in git(*objects, "--cruft", f"--cruft-expiration=@{since}", f"{pack}/pack", stdin=lists).split() if i not in new]
    step()
    Path(f"{work}/tips").write_text("\n".join(sorted(set(refs(repo).values()))) + "\n")
    git("-C", repo, "multi-pack-index", "write", "--no-progress", "--stdin-packs", "--bitmap", f"--refs-snapshot={work}/tips",
        f"--preferred-pack=pack-{new[0]}.pack", stdin="".join(f"pack-{i}.idx\n" for i in new))
    step()
    git("-C", repo, "commit-graph", "write", "--reachable", "--changed-paths", "--split=replace", "--no-progress")
    step()
    Path(f"{work}/new").write_text("\n".join(f"pack-{i}" for i in new))
    for d in (f"{repo}/objects/pack", f"{repo}/objects/info/commit-graphs", f"{repo}/objects/info", f"{repo}/objects", work):
        sync(d)
    step()
    Path(f"{work}/result").write_text("ok")
    os.rename(f"{work}/result", f"{work}/done")
    sync(work)
    step()


# --- The server again, with the lock and while no push is under way ---


def is_whole(repo, work, old, new):
    """Whether all that refs lead to now would be there without the old packs."""
    tips = set(Path(f"{work}/tips").read_text().split())
    fresh = [i for i in set(refs(repo).values()) if i not in tips]
    if not fresh:
        return True
    place = Path(f"{work}/check")
    shutil.rmtree(place, ignore_errors=True)
    (place / "pack").mkdir(parents=True)
    for d in os.listdir(f"{repo}/objects"):
        if re.fullmatch("[0-9a-f]{2}", d):
            os.symlink(f"{repo}/objects/{d}", place / d)
    for where in (f"{repo}/objects/pack", f"{work}/git/objects/pack"):
        for n in os.listdir(where):
            name = n.split(".")[0]
            if n.startswith("pack-") and (name not in old or name in new) and not os.path.lexists(place / "pack" / n):
                os.symlink(f"{where}/{n}", place / "pack" / n)
    asked = "\n".join(fresh) + "\n--not\n" + "\n".join(tips) + "\n"
    done = subprocess.run(["git", "-C", repo, "rev-list", "--objects", "--quiet", "--stdin"], input=asked, text=True, capture_output=True,
                          env={**ENV, "GIT_OBJECT_DIRECTORY": str(place)})
    return done.returncode == 0


def bring(source, target):
    """A hard link where that works, else a copy that is whole before it has its name."""
    fresh = os.path.join(os.path.dirname(target), "tmp_work_" + os.path.basename(target))
    if os.path.lexists(fresh):
        os.unlink(fresh)
    try:
        os.link(source, fresh)
    except OSError:
        shutil.copy2(source, fresh)
        sync(fresh)
    os.rename(fresh, target)


def install(repo, work, die_at):
    step = Steps(die_at)
    old, new = (set(Path(f"{work}/{n}").read_text().split()) for n in ("old", "new"))
    here, there = f"{work}/git/objects", f"{repo}/objects"
    is_again = new <= names(f"{there}/pack", ".idx")
    if not is_again and not old <= names(f"{there}/pack", ".idx"):
        sys.exit(4)
    if not is_whole(repo, work, old, new):
        sys.exit(3)
    step()
    for ending in (".pack", ".rev", ".mtimes", ".idx"):
        for name in sorted(new):
            if os.path.exists(f"{here}/pack/{name}{ending}") and not os.path.exists(f"{there}/pack/{name}{ending}"):
                bring(f"{here}/pack/{name}{ending}", f"{there}/pack/{name}{ending}")
                step()
    sync(f"{there}/pack")
    step()
    ours = sorted((n for n in os.listdir(f"{here}/pack") if n.startswith("multi-pack-index")), key=lambda n: n == "multi-pack-index")
    for n in ours:
        bring(f"{here}/pack/{n}", f"{there}/pack/{n}")
        step()
    sync(f"{there}/pack")
    os.makedirs(f"{there}/info/commit-graphs", exist_ok=True)
    graphs = sorted(os.listdir(f"{here}/info/commit-graphs"), key=lambda n: n == "commit-graph-chain")
    for n in graphs:
        bring(f"{here}/info/commit-graphs/{n}", f"{there}/info/commit-graphs/{n}")
        step()
    for d in (f"{there}/info/commit-graphs", f"{there}/info", there):
        sync(d)
    step()
    for name in sorted(old - new):
        for ending in (".idx", ".pack", ".rev", ".mtimes"):
            if os.path.exists(f"{there}/pack/{name}{ending}"):
                os.unlink(f"{there}/pack/{name}{ending}")
                step()
    git("-C", repo, "prune-packed", "-q")
    step()
    for where, keep in ((f"{there}/pack", ours), (f"{there}/info/commit-graphs", graphs)):
        for n in os.listdir(where):
            if n.startswith(("multi-pack-index", "graph-")) and n not in keep:
                os.unlink(f"{where}/{n}")
    step()


# --- Everybody else ---


class World:
    def __init__(self, top, kind, symbolic):
        self.top, self.repo, self.symbolic = top, f"{top}/r.git", symbolic
        self.lock, self.underway, self.stop = threading.Lock(), 0, threading.Event()
        self.told, self.failed, self.counts = {}, [], dict.fromkeys(("push", "force", "delete", "revive", "refused", "clone", "raced", "round", "kill", "left out", "again"), 0)
        self.replaced = []
        git("init", "-q", "--bare", "--template=", "-b", "main", f"--object-format={kind}", self.repo)
        self.kind = kind

    def keep(self, old):
        git("-C", self.repo, "update-ref", f"refs/kept/{int(time.time() * 1000)}-{random.randrange(1 << 30)}", old)
        self.replaced.append((time.time(), old))

    def pusher(self, number):
        """Pushes to branches of its own. The server knows of a push from its beginning to its end."""
        work, rng, n = f"{self.top}/p{number}", random.Random(number), 0
        git("init", "-q", "-b", "main", f"--object-format={self.kind}", work)
        while not self.stop.is_set():
            n += 1
            Path(work, f"f{n % 7}").write_bytes(rng.randbytes(3000))
            git("-C", work, "add", "-A")
            git("-C", work, "commit", "-q", "-m", f"{number}/{n}")
            branch = f"refs/heads/p{number}-{rng.randrange(3)}"
            what = rng.choice(("push", "force", "delete", "force"))
            old = self.told.get(branch)
            if what == "force":
                git("-C", work, "reset", "-q", "--hard", f"HEAD~{min(n - 1, rng.randrange(3))}", code=None)
            source = "" if what == "delete" and old else git("-C", work, "rev-parse", "HEAD")
            with self.lock:
                self.underway += 1
            try:
                if old:
                    with self.lock:
                        self.keep(old)
                git("-C", work, "push", "-q", "--force", f"--receive-pack=git {' '.join(SERVER)} receive-pack", self.repo, f"{source}:{branch}")
                self.told[branch] = source or None
                self.counts[what] += 1
            finally:
                with self.lock:
                    self.underway -= 1

    def reviver(self):
        """Points refs at what was replaced long ago, as the API can. With the lock, and only at what is whole."""
        n = 0
        while not self.stop.is_set():
            time.sleep(random.random() * 0.05)
            if not self.replaced:
                continue
            # Half of them are old enough to be left out by the next round, or are being left out right now.
            now = time.time()
            old = [t for at, t in self.replaced if KEEP_S < now - at < 4 * KEEP_S] if n % 2 else []
            target = random.choice(old or [t for _, t in self.replaced[-60:]])
            n += 1
            with self.lock:
                done = subprocess.run(["git", "-C", self.repo, "rev-list", "--objects", "--quiet", target, "--not", "--all"], capture_output=True, env=ENV)
                if done.returncode:
                    self.counts["refused"] += 1
                    continue
                name = f"refs/heads/r{n % 9}"
                if self.told.get(name):
                    self.keep(self.told[name])
                git("-C", self.repo, "update-ref", name, target)
                self.told[name] = target
                self.counts["revive"] += 1

    def cloner(self, number):
        while not self.stop.is_set():
            to = f"{self.top}/clone{number}"
            shutil.rmtree(to, ignore_errors=True)
            done = subprocess.run(["git", "clone", "-q", "--bare", "--no-local", self.repo, to], capture_output=True, text=True, env=ENV)
            # Git itself can read a ref as zeros while somebody replaces it: this comes without any maintenance too.
            if done.returncode and re.search("not our ref 0+\\n", done.stderr):
                self.counts["raced"] += 1
                continue
            assert done.returncode == 0, done.stderr
            git("-C", to, "fsck", "--full", "--connectivity-only")
            shutil.rmtree(to)
            self.counts["clone"] += 1

    def guard(self, work):
        try:
            work()
        except Exception as e:  # noqa: BLE001
            self.failed.append(e)
            self.stop.set()

    def child(self, *words):
        code = subprocess.run([sys.executable, __file__, *map(str, words)], env=ENV).returncode
        assert code in (0, 3, 4, -signal.SIGKILL), f"{words}: {code}"
        return code

    def quiet(self):
        """Takes the lock in a moment without a push."""
        while True:
            self.lock.acquire()
            if self.underway == 0:
                return
            self.lock.release()
            time.sleep(0.002)

    def round(self, n):
        work = f"{self.top}/work"
        os.mkdir(work)
        prepare(self.repo, work, self.symbolic)
        before = set(git("-C", self.repo, "cat-file", "--batch-all-objects", "--batch-check=%(objectname)").split())
        # Each step in turn, then one round without a kill.
        for_build, for_install = n % 8, n % 23
        while (code := self.child("build", work, for_build)) != 0:
            assert code == -signal.SIGKILL, code
            self.counts["kill"] += 1
            for_build = 0
        # As if the server had been away.
        time.sleep(random.random() * 0.5)
        while True:
            self.quiet()
            try:
                code = self.child("install", self.repo, work, for_install)
                for_install = 0
                if code == -signal.SIGKILL:
                    self.counts["kill"] += 1
                    self.check()
                    continue
                if code == 0:
                    after = set(git("-C", self.repo, "cat-file", "--batch-all-objects", "--batch-check=%(objectname)").split())
                    self.counts["left out"] += len(before - after)
                elif code == 3:
                    self.counts["again"] += 1
                else:
                    raise AssertionError("the old packs were not there")
                self.check()
                break
            finally:
                self.lock.release()
        shutil.rmtree(work)
        self.counts["round"] += 1

    def check(self):
        """With the lock."""
        now = refs(self.repo)
        for name, target in list(self.told.items()):
            assert now.get(name) == target, f"{name} is at {now.get(name)}, and {target} was acknowledged"
        held = set(now.values())
        for at, target in self.replaced:
            assert at < time.time() - KEEP_S or target in held, f"{target} was replaced just now, and nothing holds it"
        git("-C", self.repo, "fsck", "--full", "--connectivity-only", "--no-dangling")
        if os.path.exists(f"{self.repo}/objects/pack/multi-pack-index"):
            git("-C", self.repo, "multi-pack-index", "verify")
        if os.path.exists(f"{self.repo}/objects/info/commit-graphs/commit-graph-chain"):
            git("-C", self.repo, "commit-graph", "verify")

    def run(self, seconds):
        jobs = [lambda n=n: self.pusher(n) for n in range(3)] + [self.reviver] + [lambda n=n: self.cloner(n) for n in range(2)]
        threads = []
        self.guard(lambda: self.first())
        for j in jobs:
            threads.append(threading.Thread(target=self.guard, args=(j,)))
            threads[-1].start()

        def rounds():
            end, n = time.monotonic() + seconds, 0
            while time.monotonic() < end and not self.stop.is_set():
                self.round(n)
                n += 1

        self.guard(rounds)
        self.stop.set()
        for t in threads:
            t.join()
        if self.failed:
            raise self.failed[0]
        # Once more while nothing moves, so that the bitmap knows where the refs are.
        self.round(0)
        git("-C", self.repo, "fsck", "--full", "--strict", "--no-dangling")
        # Git chooses which commits get a bitmap. Those that have one have to agree with a walk.
        right = 0
        for target in {t for t in self.told.values() if t}:
            done = subprocess.run(["git", "-C", self.repo, "rev-list", "--test-bitmap", target], capture_output=True, text=True, env=ENV)
            assert done.returncode == 0 or "have an indexed bitmap" in done.stderr, done.stderr
            right += done.returncode == 0
        assert right, "no commit has a bitmap"
        return self.counts

    def first(self):
        """Something to begin with, also an object in a file of its own."""
        work = f"{self.top}/first"
        git("init", "-q", "-b", "main", f"--object-format={self.kind}", work)
        for n in range(20):
            Path(work, "a").write_text(f"{n}\n" * n)
            git("-C", work, "add", "-A")
            git("-C", work, "commit", "-q", "-m", str(n))
        git("-C", work, "push", "-q", f"--receive-pack=git {' '.join(SERVER)} receive-pack", self.repo, "HEAD:refs/heads/main")
        self.told["refs/heads/main"] = git("-C", work, "rev-parse", "HEAD")
        git("-C", self.repo, "hash-object", "-w", "--stdin", stdin="nobody needs this")


def main():
    if sys.argv[1:2] == ["build"]:
        return build(sys.argv[2], int(sys.argv[3]))
    if sys.argv[1:2] == ["install"]:
        return install(sys.argv[2], sys.argv[3], int(sys.argv[4]))
    seconds = float(sys.argv[1]) if len(sys.argv) > 1 else 30
    # A hard link needs one file system, so all of it is below one directory.
    for kind in ("sha1", "sha256"):
        for symbolic in (False, True):
            with tempfile.TemporaryDirectory(prefix="blood-source-probe-") as top:
                counts = World(top, kind, symbolic).run(seconds)
            print(f"{kind}, {'symbolic' if symbolic else 'hard'} links: {', '.join(f'{v} {k}' for k, v in counts.items())}", flush=True)
            assert counts["left out"] > 0 and counts["kill"] > 0, "this proves nothing"


if __name__ == "__main__":
    main()
