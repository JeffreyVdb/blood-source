"""Backup and restore on a disk that is full, or fills up while they work. Uses a small tmpfs."""

import os
import shutil
import subprocess
import sys

import harness as h
import ops

MB = 1 << 20
PAGE = 4096


class Disk:
    """A tmpfs with a file that takes up space."""

    def __init__(self, path):
        self.path = path
        os.mkdir(path)
        subprocess.run(["mount", "-t", "tmpfs", "-o", "size=64m,mode=700", "tmpfs", path], check=True)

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


def with_disk(test):
    with h.scratch() as top:
        ops.filled(top + "/data", 300)
        disk = Disk(top + "/disk")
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
    h.main([a_full_disk_leaves_no_backup, a_full_disk_leaves_no_half_restore])
