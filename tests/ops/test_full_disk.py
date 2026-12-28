"""Backup and restore on a disk that is full, or fills up while they work. Uses a small tmpfs."""

import contextlib
import glob
import os
import random
import shutil
import subprocess
import sys

import harness as h
import ops
import repos

MB = 1 << 20
PAGE = 4096


class Disk:
    """A tmpfs with a file that takes up space."""

    def __init__(self, path, megabytes=64):
        self.path = path
        os.mkdir(path)
        subprocess.run(["mount", "-t", "tmpfs", "-o", f"size={megabytes}m,mode=700", "tmpfs", path], check=True)

    def leave(self, wanted):
        """Fills the disk up to `wanted` bytes."""
        self.free()
        now = os.statvfs(self.path)
        with open(self.path + "/ballast", "wb") as f:
            os.posix_fallocate(f.fileno(), 0, now.f_bavail * now.f_bsize - wanted)

    def free(self):
        if os.path.exists(self.path + "/ballast"):
            os.remove(self.path + "/ballast")

    def close(self):
        subprocess.run(["umount", "-l", self.path], check=True)


def with_disk(test, megabytes=64):
    with h.scratch() as top:
        ops.filled(top + "/data", 300)
        disk = Disk(top + "/disk", megabytes)
        try:
            return test(top, disk)
        finally:
            disk.close()


def space_steps(size):
    """From nothing at all to nearly enough."""
    return [0, PAGE, size // 2 // PAGE * PAGE, size - PAGE, size, size + PAGE, size + 2 * PAGE]


def a_full_disk_leaves_no_backup():
    def test(top, disk):
        there = disk.path + "/b"
        os.mkdir(there)
        failed = 0
        for space in space_steps(os.path.getsize(h.database(top + "/data"))):
            disk.leave(space)
            done = subprocess.run(ops.command("backup", there, "--data", top + "/data"), capture_output=True, text=True)
            if done.returncode == 0:
                path = done.stdout.splitlines()[0]
                assert ops.answer("backup", "verify", path, "--tmp", top)["ok"]
                shutil.rmtree(path)
                continue
            assert done.returncode == 1 and "disk is full" in done.stderr and not done.stdout, done
            # Not even an unfinished one, which would keep the disk full.
            assert ops.finished(there) + ops.partial(there) == [], os.listdir(there)
            failed += 1
        assert failed >= 5, failed
        disk.free()
        ops.run("backup", there, "--data", top + "/data")
        return f"{failed} backups refused"

    return with_disk(test)


def a_full_disk_leaves_no_half_restore():
    def test(top, disk):
        os.mkdir(top + "/b")
        made = ops.answer("backup", top + "/b", "--data", top + "/data")
        new = disk.path + "/new"
        early = late = 0
        for space in space_steps(made["bytes"]):
            disk.leave(space)
            done = subprocess.run(ops.command("restore", made["path"], "--data", new), capture_output=True, text=True)
            if done.returncode == 0:
                assert ops.dump(new) == ops.dump(top + "/data")
            elif "not enough space" in done.stderr:
                assert not os.path.exists(new)
                early += 1
            else:
                assert done.returncode == 1 and "disk is full" in done.stderr, done
                if os.path.exists(new) and os.listdir(new):
                    disk.free()
                    assert "RestoreUnfinished" in h.run("start", new)[1][0]
                late += 1
            shutil.rmtree(new, ignore_errors=True)
        assert early >= 4 and late >= 1, (early, late)
        disk.leave(MB)
        assert "not enough space" in ops.run("backup", "verify", made["path"], "--tmp", disk.path, code=1)
        assert os.listdir(disk.path) == ["ballast"]
        disk.free()
        ops.run("restore", made["path"], "--data", new)
        return f"{early} refused before anything was written, {late} while writing"

    return with_disk(test)


def with_repositories():
    """The database is small, so the disk fills up among the packs."""

    def test(top, disk):
        data, there, new = top + "/with", disk.path + "/b", disk.path + "/new"
        repos.installation(data)
        r = repos.Repository(data, "one", 0, "sha256")
        for n in range(3):
            r.commit(n, 400_000)
            r.push()
        os.mkdir(there)
        os.mkdir(top + "/b")
        size = ops.answer("backup", top + "/b", "--data", data)["bytes"]
        made = ops.finished(top + "/b")[0]
        refused = [0, 0]
        for space in range(0, size + 200_000, size // 9):
            disk.leave(space)
            done = subprocess.run(ops.command("backup", there, "--data", data), capture_output=True, text=True)
            if done.returncode == 0:
                assert ops.answer("backup", "verify", ops.finished(there)[0], "--tmp", top)["ok"]
                shutil.rmtree(ops.finished(there)[0])
            else:
                assert done.returncode == 1 and "disk is full" in done.stderr and ops.finished(there) + ops.partial(there) == [], done
                refused[0] += 1
            disk.leave(space)
            done = subprocess.run(ops.command("restore", made, "--data", new), capture_output=True, text=True)
            if done.returncode == 0:
                repos.copy_checked(r, new)
            else:
                assert done.returncode == 1 and ("disk is full" in done.stderr or "not enough space" in done.stderr), done
                assert not os.path.exists(h.database(new)) or os.path.exists(new + "/restore-unfinished")
                refused[1] += 1
            shutil.rmtree(new, ignore_errors=True)
        assert min(refused) > 4, refused
        repos.fsck(r.path)
        return f"refused backups and restores: {refused}"

    return with_disk(test)


def maintenance_fills_no_disk():
    """It does not begin if the disk could become full, and loses nothing if somebody else fills it meanwhile."""

    def test(top, disk):
        data = disk.path + "/data"
        repos.installation(data)
        r = repos.Repository(data, "one", 0)
        for n in range(4):
            r.commit(n, 4_000_000)
            r.push()
        words = ("maintenance", "run", "--full", "--data", data)
        disk.leave(110 * MB)
        report = ops.answer(*words, code=3)["repositories"][0]
        assert report["result"] == "failed" and "not enough space" in report["reason"], report
        assert "tried again" not in ops.run(*words, code=3)
        full = 0
        for n in range(24):
            if n >= 8 and full:
                break
            r.commit(10 + n, 100_000)
            r.push()
            disk.leave(130 * MB)
            p = subprocess.Popen(ops.command(*words), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            # The check of the space is over when Git writes. Then somebody else is faster.
            while p.poll() is None and not glob.glob(data + "/packing/*/git/objects/pack/*tmp*") and not glob.glob(data + "/packing/*/git/objects/pack/.tmp*"):
                pass
            with contextlib.suppress(OSError):
                disk.leave(random.choice([0, PAGE, MB]))
            text = p.communicate()[0]
            full += "failed" in text and "not enough space" not in text
            disk.free()
            # The commit graph can lack a file now. It only makes Git faster, and the last run writes it anew.
            repos.git("-c", "core.commitGraph=false", "-C", r.path, "fsck", "--full", "--strict", "--no-dangling")
        assert full > 0, "the disk was never full in time"
        assert ops.answer(*words)["repositories"][0]["result"] == "done"
        assert len(repos.packs(r.path)) == 1 and not [n for n in os.listdir(r.path + "/objects/pack") if "tmp" in n]
        repos.fsck(r.path)
        return f"full {full} times"

    return with_disk(test, 250)


def enter_namespace():
    """Start again where mounting is allowed. Returns only if that is impossible."""
    script = [sys.executable, os.path.abspath(__file__), h.binary(), ops.program(), "inside"]
    env = {**os.environ, "BLOOD_SOURCE_TEST_SEED": str(h.SEED)}
    for prefix in (["unshare", "-Urm"], ["sudo", "-n", "--preserve-env=PYTHONPATH,PYTHONDONTWRITEBYTECODE", "unshare", "-m"]):
        try:
            if subprocess.run([*prefix, "true"], capture_output=True).returncode == 0:
                sys.exit(subprocess.run([*prefix, *script], env=env).returncode)
        except FileNotFoundError:
            continue


if __name__ == "__main__":
    if sys.argv[3:] != ["inside"]:
        enter_namespace()
        print("SKIPPED every test of a full disk: they need `unshare -Urm` or sudo without a password", flush=True)
        sys.exit(0)
    h.main([a_full_disk_leaves_no_backup, a_full_disk_leaves_no_half_restore, with_repositories, maintenance_fills_no_disk])
