"""The x86-64 pull request checks on this Linux workstation, from an ordinary user account."""

import concurrent.futures
import fcntl
import os
import platform
import random
import shutil
import subprocess
import sys
import time
from pathlib import Path


def limited():
    if os.getuid() == 0 or platform.machine() != "x86_64":
        sys.exit("Local checks need a non-root account on x86-64 Linux.")
    for tool in ("systemd-run", "podman", "ssh-keygen", "ssh", "sshd", "cc", "taskset", "node", "openssl"):
        if not shutil.which(tool):
            sys.exit(f"Install {tool} before running local checks. See docs/CI.md.")
    if not os.access("/dev/kvm", os.R_OK | os.W_OK):
        sys.exit("Local runner installation needs permission to use /dev/kvm.")
    if subprocess.call(["unshare", "--user", "--map-root-user", "--mount", "true"]):
        sys.exit("Full disk tests need unprivileged user namespaces. See docs/CI.md.")
    cache = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "blood-source"
    cache.mkdir(parents=True, exist_ok=True)
    # Reserve 5 GiB for one guest and room for the desktop. Every checkout uses the same slots.
    memory = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") // 2**30
    slots = max(1, min(3, (memory - 9) // 7, (os.cpu_count() or 1) // 4))
    available = sorted(os.sched_getaffinity(0))
    while True:
        for index in range(slots):
            with (cache / f"slot-{index}").open("a") as lock:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    continue
                cores = available[index::slots][:8] if len(available) >= slots * 4 else available[:8]
                print(f"Local checks, slot {index + 1}/{slots}, cores {cores}, load {os.getloadavg()}", flush=True)
                return subprocess.call(["systemd-run", "--user", "--scope", "-q", "-p", "MemoryMax=7G", "-p", "MemorySwapMax=0",
                                        "nice", "taskset", "-c", ",".join(map(str, cores)), sys.executable, "-I", __file__, "--inside"])
        time.sleep(1)


def run(*words, **env):
    subprocess.run(words, check=True, env={**os.environ, **env})


def check():
    began = time.monotonic()
    for key in ("CI", "GITHUB_ACTIONS", "BLOOD_SOURCE_TEST_ROOT", "BLOOD_SOURCE_INSTALL_OLD", "EXTERNAL_SUITES", "RUNNER_TEST_STORE"):
        os.environ.pop(key, None)
    os.environ.update(BLOOD_NO_VERDICT_CACHE="1", PODMAN="required", LANG="C.UTF-8", LC_ALL="C.UTF-8")
    el9 = "quay.io/almalinuxorg/9-minimal@sha256:3e24285c7341003c4448ce0a9c3295e3736bcb1a21c47220b32a87cd3716b621"
    machine = "scripts/lib/check_vm.py"
    suites = [p.parent.name for p in sorted(Path("tests").glob("*/run.py")) if p.parent.name not in ("smoke", "runner_setup")]
    if seed := os.getenv("CHECK_SEED"):
        random.Random(seed).shuffle(suites)
        print(f"Suite order for seed {seed}: {suites}", flush=True)
    run("scripts/setup", "--tools", "--no-web")
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        prepare = pool.submit(run, "python3", "-I", machine, "--prepare")
        runners = pool.submit(run, "scripts/prepare-runner")
        ssh = pool.submit(run, "python3", "tests/ssh/run.py", "--prepare")
        run("scripts/pull-test-image", el9)
        run("scripts/prepare-runner", "--machine")
        run("scripts/prepare-install")
        run("scripts/fetch-clients")
        run("scripts/check", "parts", "format", "shell", "workflows", "vendor", "lock", "colors", "texts", "web", "notices")
        units = pool.submit(run, "scripts/check", "check", "lint", "test")
        run("scripts/build", "--release", "--packed-web")
        prepare.result()
        installed = pool.submit(run, "python3", "-I", machine)
        run("scripts/check", "binary", "smoke")
        run("tests/smoke/run.py", "--container", el9, "build/linux-x64/blood-source")
        run("scripts/build-helpers")
        ssh.result()
        runners.result()
        small = len(os.sched_getaffinity(0)) <= 2
        if small:
            # Give the access tables a processor before starting more servers.
            units.result()
        run("scripts/check", "external", TMPDIR="/dev/shm", CHECK_PARALLEL="2" if small else "4", EXTERNAL_SUITES=" ".join(suites), BLOOD_SOURCE_TEST_PROGRAMS=str(Path("build/helpers/test_programs").resolve()))
        units.result()
        installed.result()
    print(f"Local checks passed in {time.monotonic() - began:.1f} s")


if __name__ == "__main__":
    if sys.argv[1:] == ["--inside"]:
        check()
    else:
        sys.exit(limited())
