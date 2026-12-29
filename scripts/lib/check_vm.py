"""Run privileged installation checks in a disposable Ubuntu guest. Only Podman runs on the host."""

import contextlib
import fcntl
import hashlib
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

CACHE = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "blood-source/vm"
IMAGE = "localhost/bs-check-vm:1"
DISK = CACHE / "noble-20261213.img"
URL = "https://cloud-images.ubuntu.com/releases/noble/release-20261213/ubuntu-24.04-server-cloudimg-amd64.img"
SHA = "ce8aacfc51dca2628edf87901336f21d0443bb9961d8523e727f33d76c2c77e2"
BASE = CACHE / "ready-1.img"

# Ubuntu signs the package index, which pins the checksums in this snapshot.
SETUP = """set -eu
sudo rm -f /etc/apt/sources.list.d/ubuntu.sources
echo 'deb http://snapshot.ubuntu.com/ubuntu/20261213T000000Z/ noble main universe' | sudo tee /etc/apt/sources.list
sudo apt-get -o Acquire::Retries=4 update -qq
sudo env DEBIAN_FRONTEND=noninteractive apt-get -o Acquire::Retries=4 install -qqy --no-install-recommends \
    podman netavark aardvark-dns passt uidmap slirp4netns git nftables iptables
sudo systemctl disable --now apt-daily.timer apt-daily-upgrade.timer
echo kernel.apparmor_restrict_unprivileged_userns=0 | sudo tee /etc/sysctl.d/90-tests.conf
sudo cloud-init clean
sudo poweroff
"""

# The backing file stays read-only. Only provisioning saves its overlay.
BOOT = """set -eu
cd /work
echo "$CONFIG" >user
echo "instance-id: $INSTANCE" >meta
cloud-localds seed.img user meta
qemu-img create -q -f qcow2 -b "/base/$DISK" -F qcow2 changes.img 24G
exec qemu-system-x86_64 -enable-kvm -cpu host -smp 4 -m 4G -display none -serial file:console -no-reboot \
    -drive file=changes.img,if=virtio,format=qcow2,discard=unmap,cache=$MODE -drive file=seed.img,if=virtio,format=raw \
    -nic user,model=virtio-net-pci,hostfwd=tcp::22-:22 -device virtio-rng-pci
"""


def run(*words, **kwargs):
    return subprocess.run(words, check=True, **kwargs)


def output(*words):
    return subprocess.check_output(words, text=True).strip()


@contextlib.contextmanager
def guest(disk):
    with tempfile.TemporaryDirectory(dir=CACHE) as name:
        work = Path(name)
        key = work / "key"
        run("ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", key)
        config = "#cloud-config\nssh_authorized_keys:\n  - " + key.with_suffix(".pub").read_text()
        cid = output("podman", "run", "-d", "--device=/dev/kvm", "--memory=5g", "-p", "127.0.0.1::22",
                     "-v", f"{CACHE}:/base:ro", "-v", f"{work}:/work", "-e", f"CONFIG={config}", "-e", f"DISK={disk.name}",
                     "-e", f"MODE={'unsafe' if disk == BASE else 'writeback'}", "-e", f"INSTANCE={work.name}", IMAGE, "sh", "-c", BOOT)
        try:
            port = output("podman", "port", cid, "22/tcp").rsplit(":", 1)[1]
            ssh = ["ssh", "-p", port, "-i", key, "-oIdentitiesOnly=yes", "-oBatchMode=yes", "-oConnectTimeout=5",
                   "-oStrictHostKeyChecking=accept-new", f"-oUserKnownHostsFile={work}/hosts", "ubuntu@127.0.0.1"]
            end = time.monotonic() + 180
            while subprocess.call([*ssh, "true"], stderr=subprocess.DEVNULL):
                if time.monotonic() > end or output("podman", "inspect", "-f", "{{.State.Running}}", cid) != "true":
                    subprocess.run(["podman", "logs", cid])
                    sys.exit("Ubuntu did not start. Check Podman and access to /dev/kvm.")
                time.sleep(1)
            run(*ssh, "cloud-init status --wait")
            yield ssh, work, cid
        finally:
            run("podman", "rm", "--force", "--time=0", cid, stdout=subprocess.DEVNULL)


def prepare():
    if BASE.exists() and not subprocess.call(["podman", "image", "exists", IMAGE]):
        return
    run("podman", "build", "--tag", IMAGE, "--file", "scripts/lib/Containerfile.vm", "scripts/lib")
    if not DISK.exists():
        run("curl", "--retry", "4", "-fsSL", "-o", CACHE / "download", URL)
        with (CACHE / "download").open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != SHA:
                sys.exit("Ubuntu image checksum mismatch")
        (CACHE / "download").replace(DISK)
    with guest(DISK) as (ssh, work, cid):
        run(*ssh, SETUP)
        run("podman", "wait", cid, timeout=90)
        (work / "changes.img").replace(BASE)


VM_GB = 5
TWO_GUEST_MIN_GB = 36


def mem_available_gb():
    """Live available RAM in GiB from /proc/meminfo, or None if unreadable."""
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) / (1024 * 1024)
    except OSError:
        return None
    return None


def vm_slot_count(total_gb):
    return 2 if total_gb >= TWO_GUEST_MIN_GB else 1


@contextlib.contextmanager
def vm_slot():
    """Allow up to two disposable guests within the shared host RAM budget, waiting if live RAM is low."""
    memory = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") // 2**30
    slots = vm_slot_count(memory)
    need_gb = VM_GB + 2
    warned = False
    while True:
        avail = mem_available_gb()
        if avail is not None and avail < need_gb:
            if not warned:
                print(f"Waiting for free memory before booting VM guest ({avail:.1f} GiB available, need {need_gb} GiB)...", flush=True)
                warned = True
            time.sleep(2)
            continue
        for index in range(slots):
            lock = (CACHE / f"vm-slot-{index}").open("a")
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                lock.close()
                continue
            try:
                yield index + 1, slots
            finally:
                lock.close()
            return
        time.sleep(1)


def main():
    if not os.access("/dev/kvm", os.R_OK | os.W_OK):
        sys.exit("Runner installation needs access to /dev/kvm on Linux x86-64.")
    CACHE.mkdir(parents=True, exist_ok=True)
    if not (BASE.exists() and not subprocess.call(["podman", "image", "exists", IMAGE])):
        with (CACHE / "lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            prepare()
    if sys.argv[1:] == ["--prepare"]:
        return
    with vm_slot() as (slot, slots):
        print(f"VM guest, slot {slot}/{slots}", flush=True)
        with guest(BASE) as (ssh, work, cid), tempfile.TemporaryDirectory(dir="build") as releases:
            releases = Path(releases).resolve().relative_to(Path.cwd())
            if date := os.getenv("CHECK_DATE"):
                import datetime
                day = datetime.date.fromisoformat(date)
                run(*ssh, f"sudo timedatectl set-ntp false && sudo date --utc -s '{day} 12:00:00'")
            run("python3", "tests/install/run.py", "build/linux-x64/blood-source", "--old", "build/install-old", "--prepare", releases)
            files = [releases, "tests/install/inside.py", "tests/runner_setup", "tests/runner/fake_server.py", "tests/accounts/run.py", "tests/waiting.py",
                     "tests/ports.py", "build/helpers/test_programs", "build/linux-x64/blood-source", "build/runner-alpine.tar"]
            with subprocess.Popen(["tar", "cf", "-", *files], stdout=subprocess.PIPE) as archive:
                run(*ssh, "tar xf -", stdin=archive.stdout)
                if archive.wait():
                    sys.exit("Could not send installation tests to the guest")
            run(*ssh, f"sudo python3 tests/install/inside.py machine $PWD/{releases}")
            run(*ssh, "BLOOD_SOURCE_TEST_ROOT=all python3 tests/runner_setup/run.py build/linux-x64/blood-source")


if __name__ == "__main__":
    main()
