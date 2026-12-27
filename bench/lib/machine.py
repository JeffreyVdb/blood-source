"""The machine: which processors serve and which ask, and whether anybody else is using them."""

import os
import platform
import re
import statistics
import subprocess
import time
from pathlib import Path

ARCH = {"x86_64": "amd64", "aarch64": "arm64"}[platform.machine()]


def read(path):
    return Path(path).read_text()


def siblings(cpu):
    """The threads that share a core with this one, itself included."""
    out = []
    for part in read(f"/sys/devices/system/cpu/cpu{cpu}/topology/thread_siblings_list").strip().split(","):
        a, _, b = part.partition("-")
        out += range(int(a), int(b or a) + 1)
    return out


def split():
    """Two processors for the server and two for the client, which share no core."""
    cpus = sorted(os.sched_getaffinity(0))
    given = os.environ.get("BENCH_CPUS")
    if given:
        server, client = ([int(c) for c in part.split(",")] for part in given.split("/"))
        return server, client
    server = sorted({*siblings(cpus[0]), cpus[0]})
    for cpu in cpus:
        if len(server) < 2 and cpu not in server:
            server.append(cpu)
    client = [c for c in cpus if c not in server][:2]
    assert len(server) == 2 and len(client) == 2, "four processors are needed"
    return server, client


# What this program may use while nothing is measured.
ALL = os.sched_getaffinity(0)
SERVER, CLIENT = split()


def ticks():
    """For each processor: all time, idle time and stolen time, in ticks."""
    out = {}
    for line in read("/proc/stat").splitlines():
        found = re.match(r"cpu(\d*) (.*)", line)
        if found:
            v = [int(n) for n in found[2].split()]
            out[int(found[1]) if found[1] else "all"] = (sum(v[:8]), v[3] + v[4], v[7])
    return out


def used(before, after, cpus):
    """The part of the time in which these processors did something."""
    whole = sum(after[c][0] - before[c][0] for c in cpus)
    return 1 - sum(after[c][1] - before[c][1] for c in cpus) / whole if whole else 0.0


def stolen(before, after):
    whole = after["all"][0] - before["all"][0]
    return (after["all"][2] - before["all"][2]) / whole if whole else 0.0


def sync_ms(place, times=200):
    """How long the disk needs until it says that 4 KB are written: the median of some tries, in milliseconds."""
    path, took = Path(place) / "sync", []
    file = os.open(path, os.O_WRONLY | os.O_CREAT, 0o600)
    try:
        for n in range(times):
            os.pwrite(file, b"x" * 4096, n * 4096)
            begin = time.perf_counter()
            os.fsync(file)
            took.append((time.perf_counter() - begin) * 1000)
    finally:
        os.close(file)
        path.unlink()
    return round(statistics.median(took), 3)


def drop_caches():
    """Empties the page cache where we may (GitHub's machines). Never on a machine of somebody."""
    if os.environ.get("GITHUB_ACTIONS") == "true":
        subprocess.run(["sudo", "-n", "sh", "-c", "sync; echo 3 > /proc/sys/vm/drop_caches"], check=True)


def about():
    """What a reader has to know about the machine, and nothing that says whose it is."""
    cpu = re.search(r"^model name\s*: (.*)$", read("/proc/cpuinfo"), re.M)
    name = cpu[1] if cpu else next((line.split(":")[1].strip() for line in subprocess.run(["lscpu"], capture_output=True, text=True).stdout.splitlines() if line.startswith("Model name")), "unknown")
    system = dict(line.split("=", 1) for line in read("/etc/os-release").splitlines() if "=" in line)
    return {
        "arch": ARCH,
        "processor": name,
        "processors": os.cpu_count(),
        "memory_gib": round(int(re.search(r"MemTotal:\s+(\d+)", read("/proc/meminfo"))[1]) / 1048576, 1),
        # On a machine of somebody only the version: the rest can say whose it is.
        "kernel": platform.release() if os.environ.get("GITHUB_ACTIONS") == "true" else platform.release().split("-")[0],
        "system": system.get("PRETTY_NAME", "").strip('"'),
        "github_image": os.environ.get("ImageVersion"),
        "server_cpus": SERVER,
        "client_cpus": CLIENT,
        "server_cores": len({tuple(siblings(c)) for c in SERVER}),
    }
