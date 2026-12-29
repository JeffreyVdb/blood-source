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

SLOT_GB = 7
VM_GB = 5
RESERVE_GB = 9
TWO_GUEST_MIN_GB = 36

# Only paths that provably never affect the installed server binary, helper binary, scripts, or VM tests
# may skip the disposable guest in full `scripts/check`. Everything else (and clean `origin/main`) runs it.
VM_SKIP_EXACT = {
    "AGENTS.md", "CONTRIBUTING.md", "DESIGN.md", "LICENSE", "PRODUCT.md", "README.md", "SECURITY.md",
}
VM_SKIP_PREFIXES = ("docs/", "locales/", "web/src/", "ui/", "bench/", "design/")
WEB_PREFIXES = ("web/", "ui/", "locales/", "design/", "scripts/pack-web", "scripts/pack-i18n", "scripts/pack-notices")
HELPER_SUITES = {"link", "oidc", "ops", "repositories", "ssh", "store", "worker"}


def mem_available_gb():
    """Live available RAM in GiB from /proc/meminfo, or None if unreadable."""
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) / (1024 * 1024)
    except OSError:
        return None
    return None


def memory_budget(total_gb, cpus):
    """Unified RAM budget across check slots (7 GiB each) and Podman VM guests (5 GiB each)."""
    vm_slots = 2 if total_gb >= TWO_GUEST_MIN_GB else 1
    slots = max(1, min(3, (total_gb - RESERVE_GB - vm_slots * VM_GB) // SLOT_GB, cpus // 4))
    return slots, SLOT_GB, vm_slots


def changed_files():
    """Files changed relative to origin/main (plus untracked files), or None if git cannot tell."""
    base = subprocess.run(["git", "merge-base", "origin/main", "HEAD"], capture_output=True, text=True)
    if base.returncode != 0 or not base.stdout.strip():
        return None
    diff = subprocess.run(["git", "diff", "--name-only", base.stdout.strip()], capture_output=True, text=True)
    untracked = subprocess.run(["git", "ls-files", "--others", "--exclude-standard"], capture_output=True, text=True)
    if diff.returncode != 0 or untracked.returncode != 0:
        return None
    return sorted({line.strip() for line in (diff.stdout + "\n" + untracked.stdout).splitlines() if line.strip()})


def needs_vm(changed):
    if os.getenv("CHECK_DATE") or os.getenv("CHECK_VM") == "1" or not changed:
        return True
    return not all(p in VM_SKIP_EXACT or p.startswith(VM_SKIP_PREFIXES) for p in changed)


def parse_args(argv):
    inside = False
    mode = "full"
    vm_mode = "auto"
    for arg in argv:
        if arg == "--inside":
            inside = True
        elif arg == "--fast":
            mode = "fast"
        elif arg in ("--vm", "--all"):
            vm_mode = "on"
        elif arg == "--no-vm":
            vm_mode = "off"
        else:
            sys.exit(f"unknown option {arg!r}. Use --fast, --vm, --all, or --no-vm.")
    return inside, mode, vm_mode


def limited(argv):
    if os.getuid() == 0 or platform.machine() != "x86_64":
        sys.exit("Local checks need a non-root account on x86-64 Linux.")
    inside, mode, vm_mode = parse_args(argv)
    required = ["systemd-run", "cc", "taskset", "node", "openssl"]
    if mode != "fast":
        required += ["podman", "ssh-keygen", "ssh", "sshd"]
    for tool in required:
        if not shutil.which(tool):
            sys.exit(f"Install {tool} before running local checks. See docs/CI.md.")
    if mode != "fast":
        if vm_mode != "off" and not os.access("/dev/kvm", os.R_OK | os.W_OK):
            sys.exit("Local runner installation needs permission to use /dev/kvm.")
        if subprocess.call(["unshare", "--user", "--map-root-user", "--mount", "true"]):
            sys.exit("Full disk tests need unprivileged user namespaces. See docs/CI.md.")
    cache = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "blood-source"
    cache.mkdir(parents=True, exist_ok=True)
    # Reserve room for disposable guests, the desktop, and other active threads. Every checkout shares the same slots.
    memory = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") // 2**30
    slots, limit_gb, _ = memory_budget(memory, os.cpu_count() or 1)
    need_avail = (limit_gb + 1) if mode != "fast" else 5
    available = sorted(os.sched_getaffinity(0))
    warned = False
    while True:
        avail = mem_available_gb()
        if avail is not None and avail < need_avail:
            if not warned:
                print(f"Waiting for free memory ({avail:.1f} GiB available, need {need_avail} GiB)...", flush=True)
                warned = True
            time.sleep(2)
            continue
        for index in range(slots):
            with (cache / f"slot-{index}").open("a") as lock:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    continue
                cores = available[index::slots][:8] if len(available) >= slots * 4 else available[:8]
                print(f"Local checks ({mode}), slot {index + 1}/{slots}, cores {cores}, mem {limit_gb}G, load {os.getloadavg()}", flush=True)
                return subprocess.call(["systemd-run", "--user", "--scope", "-q", "-p", f"MemoryMax={limit_gb}G", "-p", "MemorySwapMax=0",
                                        "nice", "taskset", "-c", ",".join(map(str, cores)), sys.executable, "-I", __file__, "--inside", *argv])
        time.sleep(1)


def run(*words, **env):
    subprocess.run(words, check=True, env={**os.environ, **env})


def fast_targets(changed):
    """Map changed files to Blood test targets, external suites, and whether web/build are needed."""
    all_suites = {p.parent.name for p in Path("tests").glob("*/run.py") if p.parent.name not in ("smoke", "install", "runner_setup")}
    if changed is None:
        return True, [], sorted(all_suites), True
    need_web = any(p.startswith(WEB_PREFIXES) or p == "THIRD-PARTY-NOTICES.md" for p in changed)
    need_blood = any(p.endswith((".blood", ".c", ".h")) or p in ("workspace.blood", "package.lock", "server/package.blood") for p in changed)
    targets = set()
    suites = set()
    full_unit = False
    for path in changed:
        parts = Path(path).parts
        if parts[:2] == ("tests",) or (len(parts) >= 2 and parts[0] == "tests"):
            if parts[1] in all_suites:
                suites.add(parts[1])
        elif parts[0] == "scripts" or path.startswith(".forgejo/workflows/"):
            suites.add("scripts")
        elif parts[0] == "pkg" and len(parts) >= 2:
            targets.add(f"pkg/{parts[1]}")
            if parts[1] in ("httpd", "http"):
                suites.add("httpd")
            elif parts[1] == "csqlite":
                suites.add("store")
        elif parts[:2] == ("server", "src") and len(parts) >= 3:
            mod = parts[2]
            if (Path("server/src") / mod).is_dir():
                targets.add(f"server/src/{mod}")
            else:
                full_unit = True
            if mod in ("web", "images"):
                suites.add("repos")
            elif mod in all_suites:
                suites.add(mod)
            elif mod in ("runners", "runner"):
                suites.add("runner")
            elif mod in ("browse", "vcs"):
                suites.add("git")
            elif mod == "access":
                suites.add("accounts")
            elif mod == "cli":
                suites.add("server")
            elif mod in ("large", "files"):
                suites.add("lfs")
        elif path.startswith("web/") or path.startswith("ui/"):
            suites.add("web")
    if env_suites := os.getenv("EXTERNAL_SUITES"):
        suites = set(env_suites.split())
    if "web" in suites or "whole" in suites or "server" in suites:
        need_web = True
    blood_targets = [] if full_unit else sorted(targets)
    return need_web, blood_targets, sorted(suites), need_blood


def check_fast():
    began = time.monotonic()
    for key in ("CI", "GITHUB_ACTIONS", "BLOOD_SOURCE_TEST_ROOT", "RUNNER_TEST_STORE"):
        os.environ.pop(key, None)
    os.environ.update(BLOOD_NO_VERDICT_CACHE="1", LANG="C.UTF-8", LC_ALL="C.UTF-8")
    changed = changed_files()
    need_web, blood_targets, suites, need_blood = fast_targets(changed)
    print(f"Fast check: {len(changed) if changed is not None else 'all'} changed files, web={need_web}, blood_targets={blood_targets or ('all' if need_blood else 'none')}, suites={suites}", flush=True)
    run("scripts/setup", "--tools", "--no-web")
    run("scripts/check", "parts", "format", "shell", "workflows", "vendor", "lock", "colors", "texts")
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        type_lint = pool.submit(run, "scripts/check", "check", "lint") if need_blood else None
        if need_web:
            run("scripts/check", "web", "notices")
        if type_lint is not None:
            type_lint.result()
    if need_blood:
        if blood_targets:
            run("scripts/check", "test", BLOOD_TEST_TARGETS=" ".join(blood_targets))
        else:
            run("scripts/check", "test")
    if suites:
        need_bin = any(s not in ("httpd", "store", "repositories", "scripts") for s in suites)
        binary = Path("build/linux-x64-dev/blood-source")
        if need_bin:
            web_flag = "--packed-web" if need_web and Path("web/dist/index.html").is_file() else "--no-web"
            run("scripts/build", "--dev", web_flag)
        if any(s in ("clients", "lfs", "actions") for s in suites):
            run("scripts/fetch-clients")
        if "ssh" in suites:
            run("python3", "tests/ssh/run.py", "--prepare")
        if any(s in ("runner", "actions_whole") for s in suites):
            run("scripts/prepare-runner")
        extra_env = dict(TMPDIR="/dev/shm", CHECK_PARALLEL="4", EXTERNAL_SUITES=" ".join(suites))
        if need_bin:
            extra_env["BINARY"] = str(binary.resolve())
        if any(s in HELPER_SUITES for s in suites):
            run("scripts/build-helpers")
            extra_env["BLOOD_SOURCE_TEST_PROGRAMS"] = str(Path("build/helpers/test_programs").resolve())
        run("scripts/check", "external", **extra_env)
    print(f"Fast checks passed in {time.monotonic() - began:.1f} s")


def check(vm_mode):
    began = time.monotonic()
    for key in ("CI", "GITHUB_ACTIONS", "BLOOD_SOURCE_TEST_ROOT", "EXTERNAL_SUITES", "RUNNER_TEST_STORE"):
        os.environ.pop(key, None)
    os.environ.update(BLOOD_NO_VERDICT_CACHE="1", PODMAN="required", LANG="C.UTF-8", LC_ALL="C.UTF-8")
    changed = changed_files()
    use_vm = vm_mode == "on" or (vm_mode == "auto" and needs_vm(changed))
    if not use_vm:
        print("Skipping VM guest checks (only docs/locales/web/ui/bench/design files changed vs origin/main; pass --vm to force).", flush=True)
    el9 = "quay.io/almalinuxorg/9-minimal@sha256:3e24285c7341003c4448ce0a9c3295e3736bcb1a21c47220b32a87cd3716b621"
    machine = "scripts/lib/check_vm.py"
    suites = [p.parent.name for p in sorted(Path("tests").glob("*/run.py")) if p.parent.name not in ("smoke", "runner_setup")]
    if seed := os.getenv("CHECK_SEED"):
        random.Random(seed).shuffle(suites)
        print(f"Suite order for seed {seed}: {suites}", flush=True)
    run("scripts/setup", "--tools", "--no-web")
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        # Fail fast (~10-15 s) before compiling release binaries, running unit tests, or booting a VM.
        run("scripts/check", "parts", "format", "shell", "workflows", "vendor", "lock", "colors", "texts")
        type_lint = pool.submit(run, "scripts/check", "check", "lint")
        prepare = pool.submit(run, "python3", "-I", machine, "--prepare") if use_vm else None
        runners = pool.submit(run, "scripts/prepare-runner")
        ssh = pool.submit(run, "python3", "tests/ssh/run.py", "--prepare")
        clients = pool.submit(run, "scripts/fetch-clients")
        el9_pull = pool.submit(run, "scripts/pull-test-image", el9)
        machine_img = pool.submit(run, "scripts/prepare-runner", "--machine") if use_vm else None
        old_bin = pool.submit(run, "scripts/prepare-install") if use_vm else None
        run("scripts/check", "web", "notices")
        type_lint.result()

        # Finish release build and helpers before starting blood test so peak RSS stays below the slot limit.
        run("scripts/build", "--release", "--packed-web")
        run("scripts/build-helpers")
        installed = None
        if use_vm:
            prepare.result()
            machine_img.result()
            old_bin.result()
            installed = pool.submit(run, "python3", "-I", machine)
        el9_pull.result()
        run("scripts/check", "binary", "smoke")
        run("tests/smoke/run.py", "--container", el9, "build/linux-x64/blood-source")
        clients.result()
        ssh.result()
        runners.result()
        small = len(os.sched_getaffinity(0)) <= 2
        units = pool.submit(run, "scripts/check", "test")
        if small:
            # Give the access tables a processor before starting more servers.
            units.result()
        run("scripts/check", "external", CI="true", TMPDIR="/dev/shm", CHECK_PARALLEL="2" if small else "4",
            EXTERNAL_SUITES=" ".join(suites), BLOOD_SOURCE_TEST_PROGRAMS=str(Path("build/helpers/test_programs").resolve()))
        units.result()
        if installed is not None:
            installed.result()
    print(f"Local checks passed in {time.monotonic() - began:.1f} s")


if __name__ == "__main__":
    inside, mode, vm_mode = parse_args(sys.argv[1:])
    if inside:
        if mode == "fast":
            check_fast()
        else:
            check(vm_mode)
    else:
        sys.exit(limited(sys.argv[1:]))
