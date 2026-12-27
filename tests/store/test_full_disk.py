"""Fill the disk under the program. Uses a small tmpfs in a mount namespace of its own."""

import os
import subprocess
import sys

import harness as h

MB = 1 << 20
SIZE = 192


class Disk:
    """A tmpfs that can be filled up and freed again."""

    def __init__(self, path):
        self.path = path
        subprocess.run(["mount", "-t", "tmpfs", "-o", f"size={SIZE}m,mode=700", "tmpfs", path], check=True)

    def fill(self, leave):
        free = os.statvfs(self.path)
        size = free.f_bavail * free.f_bsize - leave
        with open(self.path + "/ballast", "wb") as f:
            os.posix_fallocate(f.fileno(), 0, size)

    def free(self):
        os.remove(self.path + "/ballast")

    def close(self):
        subprocess.run(["umount", "-l", self.path], check=True)


def with_disk(test):
    with h.scratch() as top:
        disk = Disk(top)
        try:
            return test(disk, top + "/data")
        finally:
            disk.close()


def writes_fail_cleanly_and_work_again():
    def test(disk, data):
        assert h.run("open", data, "base")[0] == 0
        disk.fill(6 * MB)
        w = h.Writer("write", data, "full", 3)
        w.wait_for(lambda lines: sum(line.startswith("E ") for line in lines) >= 12)
        errors = [line for line in w.lines if line.startswith("E ")]
        assert all("full=true" in line for line in errors), errors[:3]
        during = len(errors)
        disk.free()
        at = len(w.lines)
        w.wait_for(lambda lines: sum(line[:2] in ("S ", "B ", "T ") for line in lines[at:]) >= 60)
        w.kill()
        assert not any("stopped=true" in line for line in w.lines), "the pool stopped for good"
        acked = h.acknowledged(w.lines)
        h.check_ledger(data, acked)
        return f"{during} writes refused, {sum(map(len, acked.values()))} acknowledged"

    return with_disk(test)


def no_snapshot_no_migration():
    def test(disk, data):
        status, lines = h.run("write", data, "old", 2, 600)
        assert status == 0, lines[-2:]
        acked = h.acknowledged(lines)
        size = os.path.getsize(h.database(data))
        disk.fill(size // 2)
        before = h.digest(h.database(data))
        status, lines = h.run("open", data, "bigger")
        assert status == 1 and "SnapshotFailed" in lines[0] and "the disk is full" in lines[1], lines
        assert h.digest(h.database(data)) == before and h.snapshots(data) == []
        assert os.listdir(data + "/tmp") == []
        disk.free()
        status, lines = h.run("open", data, "bigger")
        assert status == 0 and len(h.snapshots(data)) == 1, lines
        h.check_ledger(data, acked)

    return with_disk(test)


def a_first_start_on_a_full_disk_can_be_repeated():
    def test(disk, data):
        disk.fill(0)
        status, lines = h.run("open", data, "base")
        assert status == 1 and lines[0].startswith("refused"), lines
        disk.free()
        status, lines = h.run("open", data, "base")
        assert status == 0, lines

    return with_disk(test)


def enter_namespace():
    """Start again where mounting is allowed. Returns only if that is impossible."""
    script = [sys.executable, os.path.abspath(__file__), h.binary(), "inside"]
    env = {**os.environ, "BLOOD_SOURCE_TEST_SEED": str(h.SEED)}
    for prefix in (["unshare", "-Urm"], ["sudo", "-n", "unshare", "-m"]):
        try:
            if subprocess.run([*prefix, "true"], capture_output=True).returncode == 0:
                sys.exit(subprocess.run([*prefix, *script], env=env).returncode)
        except FileNotFoundError:
            continue


if __name__ == "__main__":
    if sys.argv[2:] != ["inside"]:
        enter_namespace()
        print("SKIPPED every test of a full disk: they need `unshare -Urm` or sudo without a password", flush=True)
        sys.exit(0)
    h.main([writes_fail_cleanly_and_work_again, no_snapshot_no_migration, a_first_start_on_a_full_disk_can_be_repeated])
