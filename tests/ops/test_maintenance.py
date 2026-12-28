"""Maintenance beside everything else that uses repositories, and what is left when it is cut short."""

import os
import subprocess
import time

import harness as h
import ops
import repos
from ages import trust_the_clock


def with_data(test, names=("one", "two"), commits=3, format=None):
    with h.scratch() as top:
        data = top + "/data"
        repos.installation(data)
        return test(top, data, [repos.Repository(data, name, commits, format) for name in names] if format else repos.mixed(data, names, commits))


def maintain(data, *words, code=0):
    return ops.answer("maintenance", "run", *words, "--data", data, code=code)["repositories"]


@repos.in_each_format
def packs_vanish_under_a_clone(format):
    """A client reads slowly, and meanwhile all packs that its `upload-pack` uses are replaced."""

    def test(top, data, there):
        r = there[0]
        for n in range(4):
            r.commit(50 + n, 3_000_000)
            r.push()
        tip = repos.refs(r.path)["refs/heads/main"]
        old = repos.packs(r.path)
        p = subprocess.Popen(["git", "upload-pack", r.path], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=repos.GIT)

        def line():
            size = int(p.stdout.read(4), 16)
            return p.stdout.read(size - 4) if size else None

        while line() is not None:
            pass
        want = f"want {tip} ofs-delta no-progress object-format={format}\n"
        p.stdin.write(f"{len(want) + 4:04x}{want}00000009done\n".encode())
        p.stdin.flush()
        assert line() == b"NAK\n"
        pack = p.stdout.read(100_000)
        for full in ([], ["--full"]):
            r.commit(60 + len(full))
            r.push()
            assert maintain(data, *full)[0]["result"] == "done"
        assert not set(old) & set(repos.packs(r.path)), "the old packs are still there, so this proves nothing"
        pack += p.stdout.read()
        p.stdin.close()
        p.stdout.close()
        assert p.wait() == 0
        new = top + "/new.git"
        repos.git("init", "-q", "--bare", f"--object-format={format}", new)
        subprocess.run(["git", "-C", new, "index-pack", "--stdin"], input=pack, check=True, capture_output=True, env=repos.GIT)
        repos.git("-C", new, "update-ref", "refs/heads/main", tip)
        repos.fsck(new)
        return f"{len(pack) >> 20} MiB"

    return with_data(test, ("one",), format=format)


@repos.in_each_format
def what_expired_goes_and_the_rest_stays(format):
    def test(top, data, there):
        r = there[0]
        ids = {}
        for name, days in (("old", 31), ("young", 29)):
            r.commit(300 + days)
            ids[name] = r.push(name)
            repos.git("-C", r.work, "reset", "-q", "--hard", "HEAD~1")
            r.push(name, source="")
            when = int((time.time() - days * 86400) * 1000)
            repos.git("-C", r.path, "update-ref", f"refs/blood-source/kept/{when}-1-0", ids[name])
        # Git takes the age of an object from its pack. This makes them all older than both.
        for n in os.listdir(r.path + "/objects/pack"):
            os.utime(f"{r.path}/objects/pack/{n}", (1_600_000_000, 1_600_000_000))
        trust_the_clock(data)
        assert maintain(data, "ann/one", "--full")[0]["result"] == "done"
        kept = [n for n in repos.refs(r.path) if n.startswith("refs/blood-source/")]
        assert len(kept) == 1 and repos.refs(r.path)[kept[0]] == ids["young"], kept
        repos.git("-C", r.path, "cat-file", "-e", ids["young"])
        repos.git("-C", r.path, "cat-file", "-e", ids["old"], code=1)
        repos.fsck(r.path)

    return with_data(test, ("one",), format=format)


if __name__ == "__main__":
    h.main([packs_vanish_under_a_clone, what_expired_goes_and_the_rest_stays])
