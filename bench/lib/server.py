"""One of the three programs in its container, and what its control group says about it."""

import http.client
import json
import os
import re
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path

from . import machine
from .products import LOCK, NO_CACHE, OURS, ROOT, VARIANTS, binary, ini

STATE = ROOT / "build" / "bench" / "state"
# Two runs on one machine need another name, port and processors each: BENCH_NAME, BENCH_PORT, BENCH_CPUS.
NAME = os.environ.get("BENCH_NAME", "bs3b-bench")
IMAGE = f"{NAME}-image"
PORT, SSH_PORT = int(os.environ.get("BENCH_PORT", 3400)), int(os.environ.get("BENCH_PORT", 3400)) + 1
LIMIT = "4g"
PASSWORD = "only-for-the-benchmark"


def podman(*words, ok=True, **more):
    done = subprocess.run(["podman", *map(str, words)], capture_output=True, text=True, **more)
    if ok and done.returncode:
        raise RuntimeError(f"podman {' '.join(map(str, words))[:300]}: {done.stdout[-1500:]}{done.stderr[-1500:]}")
    return done


def build_image():
    lock = LOCK["image"]
    words = {"BASE": lock["base"], "SNAPSHOT": lock["snapshot"], "GIT_VERSION": lock["git"], "GIT_SHA256": lock["git_sha256"]}
    podman("build", "-q", "-t", IMAGE, *(w for k, v in words.items() for w in ("--build-arg", f"{k}={v}")), ROOT / "bench" / "image")


def remove(path):
    """The files belong to users of the container, so only podman can delete them."""
    if Path(path).exists():
        podman("unshare", "rm", "-rf", path)


class Server:
    def __init__(self, variant, cycles=False, ssh=False, old_git=False, state=None):
        self.variant, self.cycles, self.ssh, self.old_git = variant, cycles, ssh, old_git
        self.program, self.extra = VARIANTS[variant]
        self.place = STATE / (state or variant)
        self.name = f"{NAME}-{variant}"
        self.group = None
        self.cookie = None

    # Its data

    @property
    def facts(self):
        return json.loads((self.place / "bench.json").read_text())

    def lay_out(self):
        """An empty data directory with its settings."""
        remove(self.place)
        for name in ("data", "home", "ssh"):
            (self.place / name).mkdir(parents=True)
        self.settings()

    def settings(self):
        """Writes the settings, and keeps the secrets that a program has added to its file."""
        self.write_sshd()
        owner = "blood-source" if self.program == OURS else "git"
        script = f"chown -R {owner}: /state/data; chown -R git: /state/home; ssh-keygen -q -t ed25519 -N '' -f /state/ssh/host 2> /dev/null < /dev/null || true; "
        if self.program != OURS:
            secrets = {}
            old = self.place / "app.ini"
            if old.exists():
                section = ""
                for line in podman("unshare", "cat", old).stdout.splitlines():
                    if found := re.match(r"\[(.*)\]", line):
                        section = found[1]
                    elif found := re.match(r"(INTERNAL_TOKEN|JWT_SECRET|LFS_JWT_SECRET)\s*=\s*(.*)", line):
                        secrets.setdefault(section, {})[found[1]] = found[2]
                podman("unshare", "rm", old)
            old.write_text(ini(self.extra, secrets, {"port": PORT, "ssh_port": SSH_PORT}))
            script += "chown git: /state/app.ini; chmod 600 /state/app.ini"
        podman("run", "--rm", "--network", "none", "-v", f"{self.place}:/state", IMAGE, "sh", "-c", script)

    def write_sshd(self):
        lines = [f"Port {SSH_PORT}", "ListenAddress 127.0.0.1", "HostKey /state/ssh/host", "PerSourcePenalties no", "UsePAM no", "PasswordAuthentication no", "PidFile none", "MaxStartups 100", "Match User git", "    AcceptEnv GIT_PROTOCOL"]
        if self.program == OURS:
            # From docs/SSH.md.
            lines += ["    AuthorizedKeysCommand /usr/bin/blood-source ssh keys --socket /run/blood-source/ssh.sock %u %t %k", "    AuthorizedKeysCommandUser git", "    AuthorizedKeysFile none"]
        (self.place / "ssh" / "sshd_config.off").write_text("\n".join(lines) + "\n")

    def command(self):
        if self.program == OURS:
            return ["blood-source", "serve", "--data", "/state/data", "--listen", f"127.0.0.1:{PORT}"]
        return [self.program, "web", "--config", "/state/app.ini"]

    # Its life

    def create(self):
        podman("rm", "-f", "-t", "0", self.name, ok=False)
        for port in (PORT, SSH_PORT):
            # Another server there would answer in the place of this one.
            with socket.socket() as there:
                assert there.connect_ex(("127.0.0.1", port)), f"something else listens on port {port}"
        (self.place / "ready").unlink(missing_ok=True)
        go = self.place / "go"
        go.unlink(missing_ok=True)
        os.mkfifo(go)
        on, off = self.place / "ssh" / "sshd_config", self.place / "ssh" / "sshd_config.off"
        on.unlink(missing_ok=True)
        if self.ssh:
            shutil.copy(off, on)
        env = {}
        if self.program == OURS:
            env["BLOOD_SOURCE_PUBLIC_URL"] = f"http://127.0.0.1:{PORT}"
            if self.variant == NO_CACHE:
                env["BLOOD_SOURCE_CACHE_MEMORY_MB"] = "0"
            if self.ssh:
                env |= {"BLOOD_SOURCE_SSH_SOCKET": "/run/blood-source/ssh.sock", "BLOOD_SOURCE_SSH_HOST": "127.0.0.1", "BLOOD_SOURCE_SSH_PORT": str(SSH_PORT)}
        words = ["run", "-d", "--name", self.name, "--network", "host", "--memory", LIMIT, "--memory-swap", LIMIT, "--pids-limit", "4096"]
        if self.cycles:
            words += ["--security-opt", "seccomp=unconfined"]
            env |= {"CYCLES": "1", "PMU_TYPE": os.environ.get("PMU_TYPE", "0")}
        for key, value in env.items():
            words += ["-e", f"{key}={value}"]
        where = "/usr/bin" if self.program == OURS else "/usr/local/bin"
        words += ["-v", f"{self.place}:/state", "-v", f"{self.place}/home:/home/git", "-v", f"{binary(self.program, machine.ARCH)}:{where}/{self.program}:ro", "-v", f"{ROOT}/bench/image/enter.sh:/enter.sh:ro"]
        user = "blood-source" if self.program == OURS else "git"
        git = "/usr/bin" if self.old_git else "/usr/local/bin"
        podman(*words, IMAGE, "/enter.sh", ",".join(map(str, machine.SERVER)), user, git, *self.command())
        self.wait(lambda: (self.place / "ready").exists(), 30, "the container")
        self.whole = {}
        self.group = Path("/sys/fs/cgroup" + podman("inspect", "-f", "{{.State.CgroupPath}}", self.name).stdout.strip())
        self.cookie = None

    def start(self):
        """Starts it, and gives the milliseconds until the first answer."""
        self.create()
        begin = time.perf_counter()
        with open(self.place / "go", "w") as go:
            go.write("go\n")
        times = {"first_answer_ms": self.poll("/api/v1/version", begin)}
        version = json.loads(self.ask("GET", "/api/v1/version", expect=200)[1])["version"]
        fits = "blood-source" in version if self.program == OURS else version.startswith(LOCK[self.program]["version"]) and "blood-source" not in version
        assert fits, f"{self.variant} answers as {version}"
        return times

    def poll(self, path, begin):
        while True:
            assert time.perf_counter() - begin < 120, f"{self.variant} does not answer: {self.log()}"
            try:
                link = http.client.HTTPConnection("127.0.0.1", PORT, timeout=60)
                link.request("GET", path)
                answer = link.getresponse()
                answer.read()
                if answer.status == 200:
                    return (time.perf_counter() - begin) * 1000
            except (ConnectionError, socket.timeout, http.client.HTTPException):
                pass
            time.sleep(0.0005)

    def stop(self):
        podman("stop", "-t", "60", self.name, ok=False)
        podman("rm", "-f", "-t", "0", self.name, ok=False)

    def log(self):
        return podman("unshare", "tail", "-n", "20", self.place / "log", ok=False).stdout

    @staticmethod
    def wait(what, seconds, name):
        end = time.monotonic() + seconds
        while not what():
            assert time.monotonic() < end, f"waited {seconds} s in vain for {name}"
            time.sleep(0.05)

    def inside(self, *words, user=None, **more):
        user = user or ("blood-source" if self.program == OURS else "git")
        return podman("exec", *(["-i"] if "input" in more else []), "-u", user, "-e", "HOME=/home/git", self.name, *words, **more).stdout

    # What it answers

    def ask(self, method, path, body=None, token=None, head=(), expect=None):
        link = http.client.HTTPConnection("127.0.0.1", PORT, timeout=300)
        headers = {"Accept": "application/json", **dict(head)}
        if token:
            headers["Authorization"] = f"token {token}"
        if body is not None:
            body = json.dumps(body)
            headers["Content-Type"] = "application/json"
        link.request(method, path, body=body, headers=headers)
        answer = link.getresponse()
        data = answer.read()
        if expect and answer.status not in (expect if isinstance(expect, tuple) else (expect,)):
            raise RuntimeError(f"{self.variant}: {method} {path} gave {answer.status}: {data[:500]}")
        self.headers = answer.headers
        return answer.status, data

    def visitor(self):
        """The cookie that a browser would have got with its first page."""
        if self.cookie is None:
            self.ask("GET", "/", head={"Accept": "text/html"})
            self.cookie = "; ".join(c.split(";")[0] for c in self.headers.get_all("Set-Cookie") or [])
        return self.cookie

    # What its control group says

    def read(self, name):
        return (self.group / name).read_text()

    def table(self, name):
        return {k: int(v) for k, v in (line.split() for line in self.read(name).splitlines())}

    def cpu(self):
        """Milliseconds of CPU so far."""
        return self.table("cpu.stat")["usage_usec"] / 1000

    def disk(self):
        """Bytes read and written so far, or None where the machine does not count them."""
        if not (self.group / "io.stat").exists():
            return None
        # A disk made of another one shows up twice, so the one with the most counts.
        rows = [dict(p.split("=") for p in line.split()[1:] if "=" in p) for line in self.read("io.stat").splitlines()]
        return {k: max((int(r.get(k, 0)) for r in rows), default=0) for k in ("rbytes", "wbytes")}

    def memory(self):
        stat = self.table("memory.stat")
        return {k: stat[k] for k in ("anon", "file", "file_mapped", "kernel")} | {"current": int(self.read("memory.current"))}

    def peak(self):
        return int(self.read("memory.peak"))

    def settle(self, limit=120):
        """Waits until it used less than 1% of a processor for 1 second."""
        end = time.monotonic() + limit
        while True:
            before = self.cpu()
            time.sleep(1)
            if self.cpu() - before < 10:
                return True
            if time.monotonic() > end:
                return False

    def counters(self):
        """Cycles and instructions of the program and its children so far, in user space."""
        name = f"count-{time.monotonic_ns()}"
        path = self.place / "data" / name
        podman("exec", self.name, "sh", "-c", f"echo /state/data/{name} > /state/data/cycles; while ! [ -e /state/data/{name} ]; do sleep 0.01; done; cat /state/data/{name} > /state/{name}; rm /state/data/{name}")
        found = json.loads((self.place / name).read_text())
        (self.place / name).unlink()
        assert "cycles" in found, f"the processor's counters cannot be read: {found}"
        assert found["cycles_running"] >= 0.99 * found["cycles_enabled"], "the counters were shared with somebody else"
        return found


class Sampler:
    """Looks at the memory every 20 ms, for the largest value of each part."""

    def __init__(self, server):
        self.server, self.most, self.count = server, {}, 0

    def __enter__(self):
        self.ended = threading.Event()
        self.thread = threading.Thread(target=self.run)
        self.thread.start()
        return self

    def run(self):
        while not self.ended.wait(0.02):
            for key, value in self.server.memory().items():
                self.most[key] = max(value, self.most.get(key, 0))
            self.count += 1

    def __exit__(self, *_):
        self.ended.set()
        self.thread.join()
