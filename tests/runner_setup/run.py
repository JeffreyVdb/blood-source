#!/usr/bin/env python3
"""Making a machine a runner, what jobs then reach, and taking it back: tests/runner_setup/run.py [binary] [name...]

Most of it changes the machine: an account, units of systemd, a table of nftables, all called bs-runner-test. So it only does
that on a machine of CI, which is thrown away, or if BLOOD_SOURCE_TEST_ROOT says so:

    1     everything with that name, with sudo. What is there already with that name goes
    all   also a second machine: a network namespace with a pair of interfaces

Jobs come from tests/runner/fake_server.py, and run in real containers. Python's standard library only.
"""

import contextlib
import hashlib
import json
import re
import os
import pty
import resource
import select
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tests" / "runner"), str(ROOT / "tests")]
import waiting  # noqa: E402
from accounts import run as accounts  # noqa: E402
from fake_server import SECRET, FakeServer  # noqa: E402

NAME = "bs-runner-test"
TABLE = "bs_runner_test"
BASE, ETC = f"/var/lib/{NAME}", f"/etc/{NAME}"
GROUP = f"/sys/fs/cgroup/{TABLE}.slice"
CODE = "bs_code_" + "c" * 43
IMAGE = "localhost/test-alpine"
CHANGES = "all" if os.environ.get("GITHUB_ACTIONS") == "true" else os.environ.get("BLOOD_SOURCE_TEST_ROOT", "")
BINARY = ROOT / "build" / "blood-source"


def command(words, timeout=30, **more):
    # Take the process state before subprocess.run kills it. Arguments can include a code.
    name = Path(words[2] if words[:2] == ["sudo", "-n"] else words[0]).name
    with waiting.deadline(name, timeout):
        return subprocess.run(words, **more)


def sudo(*words, check=False, **more):
    done = command(["sudo", "-n", *map(str, words)], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=300, **more)
    if check and done.returncode:
        raise AssertionError(f"{' '.join(map(str, words))}: {done.returncode}\n{done.stdout}\n{done.stderr}")
    return done


def runner(*words, **more):
    return sudo(BINARY, "runner", *words, "--as-name", NAME, **more)


def left():
    """Everything on this machine with our name."""
    out = [line for f in ("/etc/passwd", "/etc/group", "/etc/subuid", "/etc/subgid", "/proc/mounts") for line in Path(f).read_text().splitlines() if NAME in line]
    out += [p for p in (BASE, ETC, GROUP) if os.path.lexists(p)]
    out += [str(p) for p in Path("/etc/systemd/system").rglob("*") if NAME in p.name.replace("\\x2d", "-") or TABLE in p.name]
    out += [line for line in sudo("nft", "list", "tables").stdout.splitlines() if TABLE in line]
    out += [line for line in sudo("losetup", "--all").stdout.splitlines() if NAME in line]
    out += [line for line in command(["ps", "-eo", "user:32,args"], capture_output=True, text=True).stdout.splitlines() if line.startswith(NAME)]
    return out


class Server(FakeServer):
    """Also knows how machines join, and gives jobs to those that are approved."""

    def __init__(self, *more):
        self.runners = {}
        self.pause = None
        self.refused = 0
        super().__init__(*more)

    @waiting.deadline("stopping the test server", 30)
    def down(self):
        super().down()

    def do(self, path, secret, said):
        status, answer = self.apply(path, secret, said)
        if status == 200 and self.pause and path.endswith("/" + self.pause):
            self.accepted.set()
            self.resume.wait(30)
        return status, answer

    def apply(self, path, secret, said):
        what = path.rsplit("/", 1)[1]
        known = hashlib.sha256(secret.removeprefix("Bearer ").encode()).hexdigest()
        with self.lock:
            if what == "join":
                if said.get("code") not in (None, CODE):
                    return self.no(422, "bad-code")
                one = self.runners.setdefault(said["secret_hash"], {"uuid": f"r-{len(self.runners)}", "state": "approved" if said.get("code") else "waiting", **said})
                return 200, {"uuid": one["uuid"], "state": one["state"]}
            if what in ("self", "leave", "claim"):
                if known not in self.runners:
                    return self.no(401, "bad-credentials")
                if what == "self":
                    return 200, self.runners[known]
                if what == "leave":
                    del self.runners[known]
                    return 200, {}
                if self.runners[known]["state"] != "approved":
                    self.refused += 1
                    self.lock.notify_all()
                    return self.no(403, "runner-not-approved")
                secret = f"Bearer {SECRET}"
        return super().do(path, secret, said)

    def serve_git(self, call, body):
        if call.path.endswith("/runner/self"):
            status, said = self.do(call.path, call.headers.get("Authorization", ""), {})
            return self.answer(call, status, said)
        return super().serve_git(call, body)


def given(steps, **more):
    github = {
        "repository": "erin/orchard", "repository_owner": "erin", "ref": "refs/heads/main", "ref_name": "main", "ref_type": "branch", "sha": "a" * 40, "event_name": "push",
        "run_id": "7", "run_number": "3", "run_attempt": "1", "actor": "erin", "job": "build", "workflow": "CI", "server_url": "http://127.0.0.1:1", "api_url": "http://127.0.0.1:1", "event": {},
    }
    return dict({
        "name": "build", "key": "build", "labels": ["small"], "timeout_ms": 600_000, "body": dict({"runs-on": ["small"], "steps": steps}, **more.pop("body", {})), "env": {},
        "defaults": {"shell": "sh", "directory": ""}, "github": github, "vars": {}, "inputs": {}, "needs": {}, "matrix": None, "strategy": {}, "secrets": {}, "outputs": {},
    }, **more)


class Listener:
    """Hears connections and datagrams at every address of this machine."""

    def __init__(self):
        self.heard, self.open = [], True
        self.tcp = socket.create_server(("::", 0), family=socket.AF_INET6, dualstack_ipv6=True)
        self.port = self.tcp.getsockname()[1]
        self.udp = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
        self.udp.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        self.udp.bind(("::", 0))
        self.udp_port = self.udp.getsockname()[1]
        for target in (self.accept, self.receive):
            threading.Thread(target=target, daemon=True).start()

    def accept(self):
        while self.open:
            try:
                link, who = self.tcp.accept()
            except OSError:
                return
            self.heard.append(("tcp", who[0]))
            link.close()

    def receive(self):
        while self.open:
            try:
                self.heard.append(("udp", self.udp.recvfrom(100)[1][0]))
            except OSError:
                return

    def close(self):
        self.open = False
        self.tcp.close()
        self.udp.close()


def own_addresses():
    said = json.loads(command(["ip", "-json", "address"], capture_output=True, text=True, check=True).stdout)
    return [a["local"] for i in said for a in i["addr_info"] if a["scope"] != "link" and a["local"] not in ("127.0.0.1", "::1")]


def knock(places, udp_port=None):
    """A script for a container: which of these answer a connection, and a datagram to each."""
    return "\n".join(f"echo x | nc -u -w1 {a} {udp_port or p} >/dev/null 2>&1 & (nc -w3 {a} {p} </dev/null >/dev/null 2>&1 && echo open {a} {p}) &" for a, p in places) + "\nwait; echo tried"


class Downloads(accounts.Case):
    def test_other_architecture_is_pinned_and_checked_at_restart(self):
        # A header fixture, never executed. Only the matching deployment may supply the other target.
        commit = json.loads(command([BINARY, "version", "--json"], capture_output=True, check=True).stdout)["commit"]
        self.assertTrue(commit)
        root = self.dir / "downloads"
        other, arch = ("linux-arm64", 183) if os.uname().machine == "x86_64" else ("linux-x64", 62)
        path = root / commit / other
        path.parent.mkdir(parents=True)
        data = b"\x7fELF\x02\x01" + bytes(12) + bytes([arch, 0]) + b"example"
        path.write_bytes(data)
        digest = hashlib.sha256(data).hexdigest()
        path.with_suffix(".sha256").write_text(digest + "\n")
        server = self.serve(BLOOD_SOURCE_RUNNERS_BINARIES=str(root))
        base = "/api/blood-source/v1/runner/binary"
        headers = {"Authorization": "Bearer " + self.admin("runner", "code").strip()}
        self.assertEqual(server.ask("GET", base + "/" + other)[0], 401)
        self.assertEqual(server.ask("GET", base, **headers)[1]["targets"][1], {"target": other, "sha256": digest, "size": len(data)})
        path.unlink()
        path.write_bytes(data + b"changed")
        request = urllib.request.Request(f"http://{server.address}{base}/{other}", headers=headers)
        with urllib.request.urlopen(request, timeout=10) as response:
            self.assertEqual(response.read(), data)
        server.stop(signal.SIGKILL)
        restarted = self.serve(BLOOD_SOURCE_RUNNERS_BINARIES=str(root))
        self.assertEqual(restarted.ask("GET", base + "/" + other, **headers)[0], 404)


@unittest.skipUnless(CHANGES, "installs a runner in the disposable guest")
class Installer(accounts.Case):
    def test_terminal_code_needs_only_enter(self):
        server = self.serve()
        code = self.admin("runner", "code").strip().encode()
        url = f"http://{server.address}"
        script = self.dir / "install.sh"
        with urllib.request.urlopen(url + "/api/blood-source/v1/runner/install.sh", timeout=10) as response:
            script.write_bytes(response.read())
        flags = ["--as-name", NAME, "--server", url, "--code-file", "-", *Machine.options]
        for setup in ([BINARY, "runner", "setup"], ["bash", script, "--runner", "--from-server"]):
            with self.subTest(program=setup[0]):
                self.decline_at_terminal(["sudo", "-n", *setup, *flags], code)

    def decline_at_terminal(self, args, code):
        # A terminal stays open while setup asks the next question. Decline the plan.
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        with subprocess.Popen(args, stdin=slave, stdout=slave, stderr=slave) as child:
            try:
                output = b""
                for prompt, answer in ((b"input hidden", code), (b"Do this?", b"n")):
                    while prompt not in output:
                        self.assertTrue(select.select([master], [], [], 30)[0], output.replace(code, b"[code]"))
                        output += os.read(master, 8192)
                    os.write(master, answer + b"\n")
                self.assertTrue(code not in output, "the terminal echoed the code")
                self.assertNotEqual(child.wait(timeout=30), 0)
            finally:
                if child.poll() is None:
                    child.kill()

    def test_from_the_running_server(self):
        # The path now holds something else. Only the running executable may be offered.
        program = self.dir / "server"
        shutil.copy(BINARY, program)
        accounts.BINARY = program
        try:
            server = self.serve(BLOOD_SOURCE_HTTP_DOWNLOADS="1")
        finally:
            accounts.BINARY = BINARY
        program.unlink()
        program.write_text("a replacement")
        url = f"http://{server.address}"
        base = "/api/blood-source/v1/runner"
        code = self.admin("runner", "code").strip()
        headers = {"Authorization": f"Bearer {code}"}
        info = server.ask("GET", base + "/binary", **headers)[1]
        target = info["targets"][0]["target"]
        self.assertEqual(server.ask("GET", base + "/binary/unknown", **headers)[0], 404)
        # Leave the only download place occupied while we ask for headers and a second copy.
        path = base + "/binary/" + target
        with urllib.request.urlopen(urllib.request.Request(url + path, headers=headers), timeout=20) as first:
            self.assertEqual(server.ask("HEAD", path, **headers)[0], 200)
            self.assertEqual(server.ask("GET", path, **headers)[0], 503)
            self.assertEqual(len(first.read()), info["targets"][0]["size"])
        with urllib.request.urlopen(url + base + "/install.sh", timeout=10) as response:
            installer = response.read()
        script = self.dir / "install.sh"
        script.write_bytes(installer)
        self.assertFalse(left())
        self.addCleanup(Machine.clear)
        if b'\nRELEASE_KEY=""\n' in installer:
            refused = sudo("bash", script, "--runner", "--server", url, "--as-name", NAME, "--yes")
            self.assertTrue(refused.returncode and "--from-server" in refused.stderr, refused.stderr)
        # /mnt may be reserved in fstab for an absent optional drive.
        data = "/srv/runner-store"
        self.assertFalse(os.path.lexists(data))
        args = ["sudo", "-n", "bash", str(script), "--runner", "--from-server", "--server", url, "--data-dir", data,
                "--as-name", NAME, "--yes", "--no-wait", *Machine.options, "--code-file", "-"]
        done = command(args, input=code.encode() + b"\n", timeout=300, capture_output=True)
        self.assertEqual(done.returncode, 0, (done.stdout + done.stderr).decode(errors="replace").replace(code, "[code]"))
        self.assertTrue(code.encode() not in done.stdout + done.stderr and code not in str(server.lines))
        self.assertEqual(json.loads(self.admin("runner", "list", "--json"))["runners"][0]["state"], "approved")
        self.assertEqual(server.ask("GET", base + "/binary/" + target, **headers)[0], 401)
        installed = f"{data}/program/blood-source"
        self.assertEqual(sudo("sha256sum", installed, check=True).stdout.split()[0], hashlib.sha256(BINARY.read_bytes()).hexdigest())
        # The approved machine can check for updates with its saved secret after the code is spent.
        checked = sudo(installed, "update", "--check", "--json", "--from-server", url, check=True)
        self.assertFalse(json.loads(checked.stdout)["update_available"])
        # The updater passes the same installation lock to setup, even when the path does not contain NAME.
        updated = sudo(installed, "update", "--yes", "--force", "--json", "--from-server", url, check=True)
        self.assertEqual(json.loads(updated.stdout)["mode"], "runner")
        self.assertEqual(sudo("stat", "-c", "%a", f"/run/blood-source-update-{NAME}.lock", check=True).stdout.strip(), "600")
        refused = sudo("bash", script, "--binary", "--uninstall", "--dir", f"{data}/program")
        self.assertTrue(refused.returncode and "--runner" in refused.stderr, refused.stderr)
        sudo("bash", script, "--runner", "--uninstall", "--as-name", NAME, "--yes", check=True)
        self.assertFalse(os.path.lexists(data))


class Words(unittest.TestCase):
    """What needs no root."""

    def ask(self, *words):
        return command([str(BINARY), "runner", *words], capture_output=True, text=True, stdin=subprocess.DEVNULL)

    def test_probe_with_fewer_descriptors_than_places(self):
        def check(places, reset=None):
            task = dict(places=places, own=[], port=0, sign="", paths=[], uid=1, first=1, count=1, processes=0, memory=0)
            with subprocess.Popen([BINARY, "runner", "probe", json.dumps(task)], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  text=True, preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))) as limited:
                if reset:
                    for _ in range(2):
                        if reset not in select.select([reset, limited.stdout], [], [], 10)[0]:
                            break
                        with reset.accept()[0] as link:
                            link.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
                text, errors = limited.communicate(timeout=20)
                self.assertEqual(limited.returncode, 0, errors)
                return json.loads(text)["checks"][0]

        # A bound socket without listen refuses every connection. A listener
        # beyond the descriptor limit must still be found.
        with socket.socket() as closed, socket.create_server(("127.0.0.1", 0)) as opened:
            closed.bind(("127.0.0.1", 0))
            places = [f"127.0.0.1@{closed.getsockname()[1]}"] * 72
            self.assertTrue(check(places)["good"])
            port = opened.getsockname()[1]
            result = check([*places, f"127.0.0.1@{port}"])
            self.assertFalse(result["good"])
            self.assertIn(f"127.0.0.1 port {port} stayed open", result["what"])
            # Reset the first connection while the probe opens the remaining
            # sockets. A reset counts as an opening in both rounds.
            with socket.create_server(("127.0.0.1", 0)) as reset:
                port = reset.getsockname()[1]
                result = check([f"127.0.0.1@{port}", *places], reset)
                self.assertFalse(result["good"])
                self.assertIn(f"127.0.0.1 port {port} opened twice", result["what"])
            # Fill the accept queue. The next connections get no answer, so
            # the last batch starts only once the first has had its full wait.
            closed.listen(0)
            with socket.create_connection(closed.getsockname(), timeout=5):
                self.assertTrue(check(places)["good"])

    @unittest.skipIf(os.geteuid() == 0, "this is root")
    def test_only_root_can_do_it(self):
        for words in (["setup", "--yes"], ["remove", "--yes"], ["check"]):
            said = self.ask(*words, "--as-name", NAME)
            self.assertEqual(said.returncode, 5, said.stderr)
            self.assertIn(f"sudo {BINARY.resolve()} runner {words[0]}", said.stderr)


class Tailnet(unittest.TestCase):
    """Finding the server, in a network of its own with an address as Tailscale gives them out, and a program that says what
    Tailscale would. Nothing here asks the real one."""

    OWN, OTHER = "100.101.1.1", "100.101.1.2"
    TOOL = """#!/bin/sh
        case "$1 $2" in
            "status --json") cat {0}/status ;;
            "whois --json") cat {0}/whois ;;
            *) exit 1 ;;
        esac"""

    @classmethod
    def setUpClass(cls):
        print(f"Setting up {cls.__name__}", file=sys.stderr)
        for how in (["sudo", "-n"],) if CHANGES else ([],):
            words = [*how, "unshare", *([] if how else ["--user", "--map-root-user"]), "--net", "sh", "-c", f"ip link set lo up && ip address add {cls.OWN}/32 dev lo && ip address add {cls.OTHER}/32 dev lo && echo $$ && exec cat"]
            cls.holder = subprocess.Popen(words, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            cls.addClassCleanup(cls.close_holder)
            with waiting.deadline("starting the network namespace", 10):
                pid = cls.holder.stdout.readline().strip()
            if pid:
                break
        else:
            if CHANGES:
                raise AssertionError("runner setup requires a network namespace")
            raise unittest.SkipTest("a network of its own needs user namespaces here")
        cls.inside = [*how, "nsenter", f"--target={pid}", "--net", *([] if how else ["--user", "--preserve-credentials"])]
        cls.directory = Path(tempfile.mkdtemp(prefix="bs-runner-tailnet."))
        cls.addClassCleanup(command, [*how, "rm", "-rf", str(cls.directory)], check=True)
        cls.directory.chmod(0o755)
        tool = cls.directory / "tailscale"
        tool.write_text(cls.TOOL.format(cls.directory))
        tool.chmod(0o755)
        (cls.directory / "status").write_text(json.dumps(cls.status()))
        (cls.directory / "whois").write_text(json.dumps(cls.whois(cls.OWN)))
        env = [f"BLOOD_SOURCE_{k}={v}" for k, v in (("RUNNERS_DISCOVERY", "tailscale"), ("RUNNERS_TAILSCALE", tool), ("PUBLIC_URL", "http://127.0.0.1:3456"), ("HTTP_LISTEN", "127.0.0.1:0"))]
        cls.log = open(cls.directory / "log", "w+")
        cls.addClassCleanup(cls.log.close)
        cls.server = subprocess.Popen([*cls.inside, "env", *env, str(BINARY), "serve", "--data", str(cls.directory / "data")], stdin=subprocess.DEVNULL, stdout=cls.log, stderr=cls.log)
        cls.addClassCleanup(cls.stop_server)
        end = time.monotonic() + 30
        while "can find this server" not in (cls.directory / "log").read_text():
            if time.monotonic() > end or cls.server.poll() is not None:
                raise AssertionError(((cls.directory / "log").read_text(), waiting.state(None, cls.server)))
            time.sleep(0.1)

    @classmethod
    def close_holder(cls):
        cls.holder.stdin.close()
        cls.holder.stdout.close()
        with waiting.deadline("closing the network namespace", 10):
            cls.holder.wait()

    @classmethod
    def stop_server(cls):
        # The signal goes to the server itself: sudo passes it on.
        cls.server.terminate()
        with waiting.deadline("stopping the discovery server", 20):
            stopped = cls.server.wait()
        if stopped:
            raise AssertionError(f"the server ended with {stopped}")

    @classmethod
    def status(cls, **peers):
        def machine(name, ip, user=8765432109876543):
            return {"HostName": name, "DNSName": f"{name}.example.ts.net.", "OS": "linux", "UserID": user, "TailscaleIPs": [ip], "Online": True}
        return {"BackendState": "Running", "Self": machine("shed\u001b[31m", cls.OWN), "Peer": {"nodekey:1": machine("attic", cls.OTHER)}, "User": {"8765432109876543": {"LoginName": "erin@example.com"}}}

    @staticmethod
    def whois(ip):
        return {"Node": {"Name": "attic.example.ts.net.", "Addresses": [f"{ip}/32"]}, "UserProfile": {"LoginName": "erin@example.com"}}

    def ask(self, path, body=None, **headers):
        code = """if True:
            import sys, json, urllib.request, urllib.error
            url, body, headers = json.loads(sys.argv[1])
            r = urllib.request.Request(url, data=body and body.encode(), headers=headers)
            try: a = urllib.request.urlopen(r, timeout=10); print(a.status, a.read().decode())
            except urllib.error.HTTPError as e: print(e.code, e.read().decode())"""
        said = command([*self.inside, sys.executable, "-c", code, json.dumps([f"http://{self.OWN}:3417{path}", body, headers])], capture_output=True, text=True, check=True).stdout
        status, text = said.split(" ", 1)
        return int(status), json.loads(text) if text.startswith("{") else {}

    def setup(self, *words, answer=None):
        """`runner setup` without --server. With an answer there is a terminal."""
        words = [*self.inside, str(BINARY), "runner", "setup", "--as-name", "bs-runner-none", "--tailscale", str(self.directory / "tailscale"), *words]
        if answer is None:
            done = command(words, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60)
            return done.returncode, done.stderr
        ours, theirs = os.openpty()
        try:
            os.write(ours, answer.encode())
            done = command(words, stdin=theirs, stderr=subprocess.PIPE, text=True, timeout=60)
        finally:
            os.close(ours)
            os.close(theirs)
        return done.returncode, done.stderr

    def test_setup_finds_it_and_does_not_trust_it(self):
        code, said = self.setup("--yes")
        if "cannot be a runner yet" in said and not CHANGES:
            self.skipTest("Podman does not say its version without root in a namespace")
        self.assertEqual(code, 2, said)
        self.assertRegex(said, r"1\. http://127\.0\.0\.1:3456, .* on the machine shed.*\.example\.ts\.net of erin@example\.com")
        self.assertNotIn("2. ", said)
        # The name of the machine wants to change the terminal.
        self.assertNotIn("\x1b", said)
        code, said = self.setup(answer="\n")
        self.assertEqual(code, 2, said)
        self.assertIn("Is this your server?", said)
        self.assertIn("Nothing was changed", said)


@unittest.skipUnless(CHANGES, "changes this machine: set BLOOD_SOURCE_TEST_ROOT=1")
class Machine(unittest.TestCase):
    """One installation for all tests of a class."""

    options = ("--disk", "3g", "--memory", "2g", "--cpus", "2", "--jobs", "2")

    @classmethod
    def setUpClass(cls):
        if not CHANGES:
            return
        print(f"Setting up {cls.__name__}", file=sys.stderr)
        cls.clear()
        if suite := os.environ.get("BLOOD_SOURCE_SUITE"):
            (Path(suite) / "machine").touch()
        cls.directory = Path(tempfile.mkdtemp(prefix="bs-runner-setup."))
        cls.server = Server(cls.directory / "git")
        cls.listener = Listener()
        cls.addClassCleanup(cls.clean_machine)

    @classmethod
    def clean_machine(cls):
        cls.clear()
        cls.server.close()
        cls.listener.close()
        shutil.rmtree(cls.directory, ignore_errors=True)
        if left():
            raise AssertionError(f"something is left: {left()}")

    @staticmethod
    def clear():
        """Also when a test left things half done."""
        if not left():
            return
        said = runner("remove", "--yes")
        if said.returncode:
            raise AssertionError(said.stderr)

    def cut_setup(self, setup, point):
        trial = self.directory / "setup_trial"
        if not trial.exists():
            shutil.copyfile(os.environ.get("BLOOD_SOURCE_TEST_PROGRAMS", ROOT / "build/helpers/test_programs"), trial)
            trial.chmod(0o755)
        said = sudo("env", f"BS_TEST_STEP={point}", trial, "runner", *setup, "--yes", "--as-name", NAME)
        self.assertIn(f"Reached: {point}", said.stderr.splitlines(), said.stderr)
        self.assertEqual(said.returncode, -signal.SIGKILL, said.stderr)

    def interrupted(self, event, *words):
        """Kill the command after the server changes its records, before it sends its reply."""
        server = self.server
        server.accepted, server.resume = threading.Event(), threading.Event()
        server.pause = event
        args = ["sudo", "-n", "sh", "-c", 'echo $$; exec "$@"', "sh", BINARY, "runner", *words, "--yes", "--as-name", NAME]
        with waiting.deadline(f"interrupting {event}", 180), subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as process:
            try:
                pid = int(process.stdout.readline())
                while not server.accepted.wait(0.1):
                    if process.poll() is not None:
                        self.fail(f"did not reach {event}: {process.stderr.read()}")
                sudo("kill", "-KILL", pid, check=True)
                _, errors = process.communicate()
                self.assertEqual(process.returncode, -signal.SIGKILL, errors)
                return errors
            finally:
                server.pause = None
                server.resume.set()

    @classmethod
    def use_small_image(cls, base=BASE):
        """Names a small image for the jobs, as an administrator would: in runner.toml."""
        # An active systemd unit may still be opening its Podman store. Wait for
        # the enrolled runner to ask for work before changing its configuration.
        if not cls.server.wait(lambda: any(path == "claim" for path, _ in cls.server.asked)):
            raise AssertionError(f"runner did not claim work after setup\n{cls.log()}")
        sudo("systemctl", "stop", NAME, check=True)
        text = sudo("cat", f"{ETC}/runner.toml", check=True).stdout.replace("[limits]", f'[labels]\nsmall = "{IMAGE}"\n\n[limits]')
        text = text.replace("[actions]", f'[actions]\ndefault_url = "{cls.server.url}"')
        command(["sudo", "-n", "tee", f"{ETC}/runner.toml"], input=text, text=True, check=True, stdout=subprocess.DEVNULL)
        # Load the pinned archive in the service's own mount namespace, without a registry.
        with tarfile.open(ROOT / "build/runner-alpine.tar") as source:
            config = json.load(source.extractfile("manifest.json"))[0]["Config"]
        image = Path(config).stem
        assert re.fullmatch("[a-f0-9]{64}", image), image
        archive = f"{base}/home/alpine.tar"
        sudo("install", "-o", NAME, "-m", "600", ROOT / "build/runner-alpine.tar", archive, check=True)
        drop = f"/run/systemd/system/{NAME}.service.d"
        sudo("mkdir", "-p", drop, check=True)
        command(["sudo", "-n", "tee", f"{drop}/image.conf"], input=f"[Service]\nExecStartPre=/usr/bin/podman load -i {BASE}/home/alpine.tar\nExecStartPre=/usr/bin/podman tag {image} {IMAGE}\n",
                text=True, check=True, stdout=subprocess.DEVNULL)
        try:
            sudo("systemctl", "daemon-reload", check=True)
            started = sudo("systemctl", "start", NAME)
            if started.returncode:
                raise AssertionError(f"runner with local image failed to start: {started.stderr}\n{cls.log()}")
        finally:
            sudo("rm", "-r", drop, check=True)
            sudo("systemctl", "daemon-reload", check=True)
            sudo("rm", "-f", archive, check=True)

    def job(self, script, seconds=90, **more):
        job = self.server.add(given([{"run": script}], **more))
        self.finish(job, seconds)
        return job

    @contextlib.contextmanager
    def running(self, script):
        """Keep a job here until we have finished changing the machine."""
        job = self.server.add(given([{"run": f"touch /workspace/wait; echo begins; {script}"}]))
        try:
            self.begun(job)
            yield job
        except BaseException:
            job.cancel = True
            raise
        finally:
            self.finish(job, 120)

    def release(self, job, name="wait"):
        sudo("-u", NAME, "rm", f"{BASE}/home/runner/rooms/{job.id}/work/{name}", check=True)

    def finish(self, job, seconds=90):
        if not self.server.wait(lambda: job.end is not None, seconds):
            self.fail(f"the job did not end\n{job.text()}\n{self.log()}")

    def begun(self, job):
        """Waits until its first step runs."""
        if not self.server.wait(lambda: "begins" in [line[2] for line in job.lines], 60):
            self.fail(f"the job did not begin: {job.text()!r}\n{self.log()}")

    @staticmethod
    @waiting.deadline("reading the journal", 10)
    def log():
        return sudo("journalctl", f"--unit={NAME}", "--unit", f"{NAME}-jobs", "--since=-3min", "--no-pager", "--output=cat").stdout[-6000:]

    def until(self, what, seconds=30):
        try:
            with waiting.deadline("waiting for the machine", seconds):
                while not what():
                    time.sleep(0.1)
                return True
        except waiting.Expired as error:
            self.fail(f"{error}\n{self.log()}")


class Installed(Machine):
    """One installation from enrollment through removal."""

    def test_install_run_and_remove(self):
        setup = ["setup", "--server", self.server.url, *self.options, "--no-wait", "--name", "shed"]
        self.interrupted("join", *setup, "--code", CODE)
        registration, = self.server.runners
        self.said = runner(*setup, "--yes", check=True)
        self.assertEqual(list(self.server.runners), [registration])
        self.check_account()
        self.use_small_image()
        self.check_isolation()
        self.check_upgrade(registration)
        self.check_changed_limits(registration)
        self.check_full_disk()
        self.check_private_addresses()
        if CHANGES == "all":
            self.check_network()
        self.check_removal()

    def check_upgrade(self, registration):
        # Put the installed runner back in the layout of 8644cf1c. Keep the disks, image, account and edited runner.toml.
        fixture = Path(__file__).with_name("v1")
        state, home = f"{BASE}/state", f"{BASE}/home"
        units = "/etc/systemd/system"
        self.until(lambda: not sudo("ls", "-A", f"{state}/runner/jobs", check=True).stdout)
        sudo("systemctl", "stop", NAME, f"{NAME}-jobs", check=True)
        sudo("systemctl", "stop", f"{NAME}-fence", f"{TABLE}.slice", check=True)
        sudo("rm", f"{BASE}/made-by-blood-source-runner-setup", f"{units}/{NAME}-fence.service", f"{units}/{NAME}-storage.service", check=True)
        sudo("install", "-m644", fixture / "runner.service", f"{units}/{NAME}.service", check=True)
        sudo("systemctl", "daemon-reload", check=True)
        record = (fixture / "setup.json").read_text().replace("SERVER", self.server.url).replace("UUID", self.server.runners[registration]["uuid"])
        old = (fixture / "runner.toml").read_text().replace("SERVER", self.server.url)
        command(["sudo", "-n", "tee", f"{ETC}/setup.json"], input=record.replace("HASH", hashlib.sha256(old.encode()).hexdigest()), text=True, check=True, stdout=subprocess.DEVNULL)
        for name in ("boot", "check.json"):
            sudo("mv", f"{state}/runner/{name}", state, check=True)
        boot = sudo("stat", "-c%i", f"{state}/boot", check=True).stdout
        sudo("chown", f"{NAME}:{NAME}", home, state, check=True)
        sudo("chmod", "700", home, state, check=True)

        # Leave the old sign, then the new one, with only the intent in /etc.
        for point in ("record", "storage signed"):
            self.cut_setup(["setup", "--no-wait"], point)
        runner("setup", "--yes", "--no-wait", check=True)
        current = json.loads(sudo("cat", f"{ETC}/setup.json", check=True).stdout)
        self.assertRegex(current["storage_id"], "^[a-f0-9]{32}$")
        sign = sudo("cat", f"{BASE}/made-by-blood-source-runner-setup", check=True).stdout
        self.assertEqual(sign, f"Made by blood-source runner setup {current['storage_id']}\n")
        self.assertEqual((current["version"], current["uuid"]), (2, self.server.runners[registration]["uuid"]))
        self.assertEqual(list(self.server.runners), [registration])
        self.assertEqual(sudo("stat", "-c%i", f"{state}/runner/boot", check=True).stdout, boot)
        self.assertNotIn("check.json", sudo("ls", "-A", state, check=True).stdout.splitlines())
        pid = sudo("systemctl", "show", NAME, "-p", "MainPID", "--value", check=True).stdout.strip()
        for root in (home, state):
            self.assertEqual(sudo("stat", "-c%U:%G %a", root, check=True).stdout.strip(), "root:root 755")
        for path, target in [(f"{home}/tmp", "/tmp"), (f"{state}/shm", "/dev/shm"), (f"{state}/run", f"/run/{NAME}")]:
            ids = sudo("stat", "-Lc%d:%i", path, f"/proc/{pid}/root{target}", check=True).stdout.split()
            self.assertEqual(ids[0], ids[1], target)
            self.assertNotEqual(sudo("-u", NAME, "mv", path, path + ".saved").returncode, 0, path)

    def check_changed_limits(self, registration):
        # The edited settings stay. The slice of the running installation changes in both directions.
        settings = sudo("cat", f"{ETC}/runner.toml", check=True).stdout
        memory, cpu = Path(GROUP, "memory.max"), Path(GROUP, "cpu.max")
        runner("setup", "--yes", "--memory", "all", "--cpus", "all", check=True)
        total = int(Path("/proc/meminfo").read_text().split()[1]) * 1024
        self.assertEqual(int(memory.read_text()), (total - max(total // 10, 512 << 20)) // 2**20 * 2**20)
        self.assertEqual(cpu.read_text().split()[0], "max")
        runner("setup", "--yes", "--memory", "2g", "--cpus", "1.5", "--jobs", "2", check=True)
        self.assertEqual(int(memory.read_text()), 2 << 30)
        quota, period = map(int, cpu.read_text().split())
        self.assertEqual(quota * 2, period * 3)
        self.assertEqual(sudo("cat", f"{ETC}/runner.toml", check=True).stdout, settings)
        self.assertEqual(list(self.server.runners), [registration])

    def check_full_disk(self):
        home = f"{BASE}/home/runner"
        reserve = f"{home}/reserve"
        def reserved():
            return int(sudo("stat", "-c%b", reserve, check=True).stdout) * 512 >= 128 << 20

        # Allocate most of the disk without writing gigabytes, then use the last blocks and hold them.
        with self.running("""
            set -- $(stat -f -c '%a %S' .)
            fallocate -l $(($1 * $2 - 16777216)) /large
            # A larger write can get ENOSPC while smaller writes still fit.
            dd if=/dev/zero bs="$2" of=/workspace/rest || echo full
            while [ -e /workspace/wait ]; do sleep 0.1; done""") as job:
            self.assertTrue(self.server.wait(lambda: job.end or "full" in job.text().splitlines(), 60), job.text())
            self.assertIn("No space left on device", job.text())
            # The runner and Podman write and remove small files on this disk meanwhile.
            self.assertLess(int(sudo("stat", "-f", "-c%a", home, check=True).stdout), 256)
            self.assertTrue(reserved())
            self.release(job)
        self.assertEqual(job.end["result"], "success", job.text())
        self.until(lambda: sudo("test", "!", "-e", f"{BASE}/state/runner/jobs/{job.id}").returncode == 0)
        self.assertTrue(reserved())
        self.assertNotEqual(sudo("test", "-e", f"{home}/rooms/{job.id}").returncode, 0)
        self.assertGreater(int(sudo("stat", "-f", "-c%a", home, check=True).stdout), 131072)

    def check_account(self):
        line = next(p for p in Path("/etc/passwd").read_text().splitlines() if p.startswith(NAME)).split(":")
        self.assertRegex(line[6], "nologin|false")
        self.assertEqual(sudo("getent", "shadow", NAME).stdout.split(":")[1][:1], "!")
        self.assertEqual(sudo("id", "-nG", NAME).stdout.split(), [NAME])
        for path, want in ((f"{ETC}/secret", f"640 root {NAME}"), (f"{ETC}/runner.toml", f"640 root {NAME}"), (f"{BASE}/program/blood-source", "755 root root"), (f"{BASE}/home.disk", "600 root root"), (ETC, "755 root root")):
            self.assertEqual(sudo("stat", "--format=%a %U %G", path).stdout.strip(), want, path)
        secret = sudo("cat", f"{ETC}/secret").stdout.strip()
        self.assertIn(hashlib.sha256(secret.encode()).hexdigest(), self.server.runners)
        self.assertNotIn(secret, json.dumps(self.server.asked) + self.said.stdout + self.said.stderr)
        ours = [line.split(":") for line in Path("/etc/subuid").read_text().splitlines()]
        spans = sorted((int(first), int(first) + int(count), who) for who, first, count in ours)
        for one, two in zip(spans, spans[1:]):
            self.assertTrue(one[1] <= two[0] or NAME not in (one[2], two[2]), "the subordinate ids overlap")

    def places(self):
        return [(a, self.listener.port) for a in [*own_addresses(), "127.0.0.1", "::1", "host.containers.internal", "169.254.1.1", "169.254.1.2", "10.0.2.2"]]

    def check_isolation(self):
        self.listener.heard.clear()
        home = os.path.expanduser("~")
        job = self.job(f"""{knock(self.places(), self.listener.udp_port)}
            for p in {home} /etc/{NAME} {BASE} /run/user /run/systemd/private /var/run/docker.sock; do [ -e $p ] && echo there $p; done
            cat /sys/fs/cgroup/memory.max /sys/fs/cgroup/pids.max; cat /proc/self/uid_map
            true""")
        self.assertEqual(job.end["result"], "success", job.text())
        text = job.text()
        self.assertIn("tried", text)
        self.assertNotIn("open ", text.replace("echo open", ""))
        self.assertNotRegex(text, r"(?m)^there ")
        self.assertRegex(text, r"(?m)^1073741824$")
        self.assertRegex(text, r"(?m)^2048$")
        self.assertEqual(self.listener.heard, [])

    def check_private_addresses(self):
        for address in (f"docker://127.0.0.1:{self.listener.port}/x:1", f"http://127.0.0.1:{self.listener.port}/a/b@v1"):
            job = self.server.add(given([{"uses": address}]))
            self.finish(job, 150)
            self.assertEqual(job.end["result"], "failure", f"{address}\n{job.text()}")
        self.assertEqual(self.listener.heard, [])

    def check_removal(self):
        job = self.server.add(given([{"run": "echo begins; read line < /dev/null || tail -f /dev/null"}]))
        self.begun(job)
        self.assertEqual(runner("remove").returncode, 2, "it did not ask")
        if not Path("/sys/fs/selinux/enforce").exists():
            # The machine booted without SELinux after setup installed file contexts.
            mark = f"{ETC}/setup.json"
            original = sudo("cat", mark, check=True).stdout
            recorded = json.dumps(dict(json.loads(original), selinux=True), separators=(",", ":"))
            try:
                command(["sudo", "-n", "tee", mark], input=recorded, text=True, check=True, stdout=subprocess.DEVNULL)
                refused = runner("remove", "--yes")
                self.assertNotEqual(refused.returncode, 0)
                self.assertIn("Enable SELinux", refused.stderr)
                self.assertEqual(sudo("cat", mark, check=True).stdout, recorded)
                self.assertTrue(self.server.runners)
                self.assertIsNone(job.end)
            finally:
                command(["sudo", "-n", "tee", mark], input=original, text=True, check=True, stdout=subprocess.DEVNULL)
        path = f"{ETC}/containers.conf"
        command(["sudo", "-n", "tee", path], input="# administrator's file\n", text=True, check=True, stdout=subprocess.DEVNULL)
        def file():
            return sudo("stat", "-c%i %a %u %g %z", path, check=True).stdout, sudo("cat", path, check=True).stdout

        before = file()
        refused = runner("setup", "--yes", "--no-wait")
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn(path, refused.stderr)
        self.assertEqual(file(), before)
        self.assertIn("Jobs still run", self.interrupted("leave", "remove"))
        self.assertEqual(self.server.runners, {})
        said = runner("remove", "--yes", check=True)
        self.assertIn(path, said.stderr)
        self.assertEqual(file(), before)
        sudo("rm", path, check=True)
        sudo("rmdir", ETC, check=True)
        self.assertEqual((left(), self.server.runners), ([], {}))
        self.assertIn("nothing to remove", runner("remove", "--yes", check=True).stderr)


    FAR, CABLE = "bs-runner-far", ("bs-rt0", "bs-rt1")
    PLACES = (("10.77.3.1/24", "10.77.3.2"), ("fd77:3::1/64", "fd77:3::2"), ("2a10:77:3::1/64", "2a10:77:3::2"), ("198.41.77.1/24", "198.41.77.2"))
    LISTEN = """if True:
        import select, socket, sys
        s = socket.create_server(("::", 7777), family=socket.AF_INET6, dualstack_ipv6=True)
        while sys.stdin not in select.select([s, sys.stdin], [], [])[0]:
            link, who = s.accept()
            link.sendall(b"far")
            print(who[0], flush=True)
            link.close()"""
    CONNECT = """if True:
        import socket, sys
        for a in sys.argv[1:]:
            try: print(a, socket.create_connection((a, 7777), 5).recv(3).decode())
            except OSError as e: print(a, e.errno)"""

    @classmethod
    def network(cls):
        cls.apart()
        cls.addClassCleanup(cls.apart)
        here, there = cls.CABLE
        sudo("ip", "netns", "add", cls.FAR, check=True)
        sudo("ip", "link", "add", here, "type", "veth", "peer", "name", there, "netns", cls.FAR, check=True)
        for own, far in cls.PLACES:
            more = ["nodad"] if ":" in own else []
            sudo("ip", "address", "add", own, "dev", here, *more, check=True)
            sudo("ip", "-n", cls.FAR, "address", "add", f"{far}/{own.split('/')[1]}", "dev", there, *more, check=True)
        sudo("ip", "link", "set", here, "up", check=True)
        sudo("ip", "-n", cls.FAR, "link", "set", there, "up", check=True)
        # setUpClass can fail after starting this listener. Never give it the suite's output pipe.
        log = cls.enterClassContext(tempfile.TemporaryFile())
        cls.far = subprocess.Popen(["sudo", "-n", "ip", "netns", "exec", cls.FAR, sys.executable, "-c", cls.LISTEN], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=log)
        cls.addClassCleanup(cls.stop_listener, log)

    @classmethod
    def stop_listener(cls, log):
        cls.far.stdin.close()
        with waiting.deadline("stopping the second machine", 10):
            if cls.far.wait():
                log.seek(0)
                raise AssertionError(log.read().decode(errors="replace"))

    @classmethod
    def apart(cls):
        sudo("ip", "link", "delete", cls.CABLE[0])
        sudo("ip", "netns", "delete", cls.FAR)

    def check_network(self):
        self.network()
        sudo("systemctl", "reload", NAME, check=True)
        places = [far for _, far in self.PLACES]
        ask = [sys.executable, "-c", self.CONNECT, *places]
        everybody = lambda: command(ask, capture_output=True, text=True).stdout.splitlines()
        open_ = [f"{a} far" for a in places]
        self.assertTrue(self.until(lambda: everybody() == open_), everybody())
        # EPERM or ECONNREFUSED: the rule answers.
        said = sudo("-u", NAME, *ask).stdout.splitlines()
        self.assertEqual([line.split()[0] for line in said if line.split()[1] in ("1", "13", "111")], places, said)
        job = self.job(knock([(a, 7777) for a in places]))
        self.assertEqual(job.end["result"], "success", job.text())
        self.assertNotIn("open ", job.text().replace("echo open", ""))
        # The watcher must notice a change even when no rule disappeared.
        sudo("nft", "add", "chain", "inet", TABLE, "unexpected", check=True)
        self.until(lambda: "unexpected" not in sudo("nft", "list", "table", "inet", TABLE, check=True).stdout)


class DataDirectory(Machine):
    @unittest.skipUnless(Path("/sys/fs/selinux/enforce").exists(), "needs SELinux")
    def test_interrupted_labels(self):
        contexts = ("semanage", "fcontext", "-l", "-C", "-n")
        before = sudo(*contexts, check=True).stdout
        self.addCleanup(self.clear)
        self.cut_setup(["setup", "--server", self.server.url, *self.options, "--no-wait"], "SELinux labels")
        self.assertIn(f"{BASE}/state/run(?#blood-source-", sudo(*contexts, check=True).stdout)
        runner("remove", "--yes", check=True)
        self.assertEqual(sudo(*contexts, check=True).stdout, before)

    def test_refused_parents(self):
        parent = Path(sudo("mktemp", "-d", "/mnt/ci-XXXXXX", check=True).stdout.strip())
        self.addCleanup(sudo, "rmdir", parent, check=True)
        sub = parent / "sub"
        sudo("mkdir", sub, check=True)
        self.addCleanup(sudo, "rmdir", sub, check=True)
        link = parent / "link"
        sudo("ln", "-s", sub, link, check=True)
        self.addCleanup(sudo, "unlink", link, check=True)
        for directory, why in ((link, "symbolic link"), (sub, "writable only by root"), (sub, "belong to root")):
            if why == "writable only by root":
                sudo("chmod", "775", parent, check=True)
            elif why == "belong to root":
                sudo("chmod", "755", parent, check=True)
                sudo("chown", "1", sub, check=True)
            said = runner("setup", "--data-dir", directory / "runner", "--yes", "--server", self.server.url, *self.options)
            self.assertEqual(said.returncode, 2, said.stderr)
            self.assertIn(why, said.stderr)
            self.assertEqual(left(), [])

    def test_skipped_mount(self):
        # A parent drop-in applies to a whole family of mounts. A skipped start
        # returns zero and the unit is gone by the time setup reports the error.
        parent = Path(sudo("mktemp", "-d", "/srv/bsciXXXXXX", check=True).stdout.strip())
        self.addCleanup(sudo, "rmdir", parent, check=True)
        drop = Path(f"/run/systemd/system/srv-{parent.name}-.mount.d")
        sudo("mkdir", drop, check=True)
        self.addCleanup(sudo, "systemctl", "daemon-reload", check=True)
        self.addCleanup(sudo, "rmdir", drop, check=True)
        condition = f"ConditionPathExists={parent}/absent"
        command(["sudo", "-n", "tee", drop / "condition.conf"], input=f"[Unit]\n{condition}\n", text=True, check=True, stdout=subprocess.DEVNULL)
        self.addCleanup(sudo, "unlink", drop / "condition.conf", check=True)
        self.addCleanup(self.clear)
        refused = runner("setup", "--server", self.server.url, *self.options, "--data-dir", parent / "runner", "--yes", "--no-wait")
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn(condition, refused.stderr)
        self.assertEqual(left(), [])
        sudo("test", "!", "-e", parent / "runner", check=True)

    def test_custom_directory(self):
        # A separate disk in a part of the host that must remain invisible to the service.
        drive = Path(sudo("mktemp", "-d", "/home/ci-XXXXXX", check=True).stdout.strip())
        self.addCleanup(sudo, "rmdir", drive, check=True)
        disk = self.directory / "data.ext4"
        command(["truncate", "-s", "7G", disk], check=True)
        command(["mkfs.ext4", "-q", "-m0", "-E", "root_owner=0:0", disk], check=True)
        mount = ("mount", "-o", "loop", disk, drive)
        sudo(*mount, check=True)
        self.addCleanup(sudo, "umount", drive, check=True)
        data = drive / "ci-runner"
        sudo("mkdir", "-m700", data, check=True)
        self.addCleanup(sudo, "rmdir", data, check=True)
        before = sudo("stat", "-c%i %a %u %g", data, check=True).stdout
        self.addCleanup(self.clear)
        setup = ["setup", "--server", self.server.url, "--disk", "3g", "--data-dir", str(data), "--memory", "all", "--cpus", "all", "--no-wait"]
        self.cut_setup(setup, "staged sign")
        runner("remove", "--yes", check=True)
        self.assertEqual(sudo("ls", "-A", data, check=True).stdout, "")
        # Removal can give up the sign before setup finished recording its ID.
        self.cut_setup(setup, "storage signed")
        self.cut_setup(["remove"], "disks removed")
        self.assertTrue(json.loads(sudo("cat", f"{ETC}/setup.json", check=True).stdout)["storage_released"])
        runner("remove", "--yes", check=True)
        self.assertEqual(sudo("ls", "-A", data, check=True).stdout, "")
        for path in ("root.new", "home.disk.new", "state.disk.new", "program.new"):
            self.cut_setup(setup, f"created {data}/{path}")
        self.interrupted("join", *setup, "--code", CODE)
        sentinel = data / "keep"
        sudo("install", "-m644", "/etc/os-release", sentinel, check=True)
        self.addCleanup(sudo, "unlink", sentinel, check=True)
        runner("setup", "--yes", "--no-wait", check=True)
        nested = sudo(BINARY, "runner", "setup", "--as-name", "bs-ci-second", "--data-dir", data / "root/second", "--yes", "--server", self.server.url)
        self.assertEqual(nested.returncode, 2, nested.stderr)
        self.assertIn("another runner", nested.stderr)
        sudo("test", "!", "-e", data / "root/second", check=True)
        mark = Path(ETC) / "setup.json"
        saved = mark.with_suffix(".saved")
        sudo("mv", mark, saved, check=True)
        try:
            refused = runner("remove", "--yes")
            self.assertNotEqual(refused.returncode, 0)
            self.assertIn(str(data), refused.stderr)
        finally:
            sudo("mv", saved, mark, check=True)
        self.assertFalse(os.path.lexists(BASE))
        refused = runner("setup", "--yes", "--data-dir", f"/srv/{NAME}")
        self.assertEqual(refused.returncode, 2, refused.stderr)
        self.assertIn("runner remove", refused.stderr)
        units = []
        for name in ("home", "state"):
            target = data / name
            unit = command(["systemd-escape", "--path", "--suffix=mount", str(target)], capture_output=True, text=True, check=True).stdout.strip()
            units.append(unit)
            self.assertEqual(sudo("systemctl", "is-active", unit, check=True).stdout.strip(), "active")
            self.assertEqual(sudo("stat", "-c%U:%G %a", target, target / "runner", check=True).stdout.splitlines(), ["root:root 755", f"{NAME}:{NAME} 700"])
        self.assertTrue(json.loads(runner("check", "--json", check=True).stdout)["good"])
        self.use_small_image(data)
        pid = sudo("systemctl", "show", NAME, "-p", "MainPID", "--value", check=True).stdout.strip()
        self.assertNotEqual(pid, "0")
        self.assertEqual(sudo("test", "!", "-e", f"/proc/{pid}/root{sentinel}").returncode, 0)
        job = self.job(f"test ! -e {data} && test ! -e {BASE} && echo private")
        self.assertEqual(job.end["result"], "success", job.text())
        self.assertRegex(job.text(), r"(?m)^private$")
        program = data / "program"
        saved = data / "saved"
        sudo("mv", program, saved, check=True)
        try:
            sudo("mkdir", program, check=True)
            refused = runner("remove", "--yes")
            self.assertNotEqual(refused.returncode, 0)
            self.assertIn(str(program), refused.stderr)
            sudo("rmdir", program, check=True)
        finally:
            sudo("mv", "-T", saved, program, check=True)
        sudo("systemctl", "stop", NAME, f"{NAME}-jobs", f"{NAME}-fence", *units, check=True)
        sudo("systemctl", "stop", f"{TABLE}.slice", check=True)
        record = sudo("cat", mark, check=True).stdout

        def missing():
            self.assertNotEqual(sudo("systemctl", "start", NAME).returncode, 0)
            for name in (NAME, f"{NAME}-fence", *units):
                self.assertNotEqual(sudo("systemctl", "is-active", name).returncode, 0, name)
            for action in ("setup", "remove"):
                refused = runner(action, "--yes")
                self.assertNotEqual(refused.returncode, 0)
                self.assertIn("missing", refused.stderr)
            self.assertEqual(sudo("cat", mark, check=True).stdout, record)

        # After systemd unmounts the inner disks, the kernel can still have
        # their backing files open until the last loop-device user goes away.
        self.until(lambda: all(not sudo("losetup", "--associated", data / f"{name}.disk", check=True).stdout for name in ("home", "state")))
        sudo("umount", drive, check=True)
        missing()
        self.assertEqual(sudo("ls", "-A", drive, check=True).stdout, "")
        # A block copy retains the runner's files even when the device and UUID change.
        copy = self.directory / "copy.ext4"
        command(["cp", "--sparse=always", disk, copy], check=True)
        # Without a check since the last mount, tune2fs refuses to change the UUID.
        command(["e2fsck", "-f", "-p", copy], check=True, stdout=subprocess.DEVNULL)
        command(["tune2fs", "-U", "random", copy], check=True, stdout=subprocess.DEVNULL)
        sudo("mount", "-o", "loop", copy, drive, check=True)
        sign = data / "made-by-blood-source-runner-setup"
        saved = data / "original"
        sudo("mv", sign, saved, check=True)
        try:
            missing()
            other = json.loads(record)["storage_id"].translate(str.maketrans("0123456789abcdef", "123456789abcdef0"))
            command(["sudo", "-n", "tee", sign], input=f"Made by blood-source runner setup {other}\n", text=True, check=True, stdout=subprocess.DEVNULL)
            missing()
        finally:
            sudo("mv", "-T", saved, sign, check=True)
        extra = data / "other"
        sudo("touch", extra, check=True)
        self.addCleanup(sudo, "unlink", extra, check=True)
        # Stopping all three leaves an empty, frozen slice. The fence has to
        # thaw it before systemd starts a new holder there.
        sudo("systemctl", "start", NAME, check=True)
        sudo("systemctl", "stop", NAME, f"{NAME}-jobs", f"{NAME}-fence", check=True)
        # No job may survive the stop. systemd can prune the empty delegated
        # cgroup after it reports the stop complete.
        self.assertIn("populated 0", sudo("cat", f"{GROUP}/cgroup.events", check=True).stdout.splitlines())
        self.until(lambda: sudo("test", "!", "-e", f"{GROUP}/{NAME}-jobs.service/launch").returncode == 0)
        self.assertEqual(sudo("cat", f"{GROUP}/cgroup.freeze", check=True).stdout.strip(), "1")
        sudo("systemctl", "start", NAME, check=True)
        self.assertEqual(sudo("cat", f"{GROUP}/cgroup.freeze", check=True).stdout.strip(), "0")
        self.assertEqual(sudo("systemctl", "is-active", NAME, check=True).stdout.strip(), "active")
        runner("setup", "--yes", "--no-wait", check=True)
        removed = runner("remove", "--yes", check=True)
        self.assertIn(str(extra), removed.stderr)
        self.assertIn(str(sentinel), removed.stderr)
        self.assertEqual((left(), self.server.runners), ([], {}))
        self.assertEqual(sudo("ls", "-A", data, check=True).stdout.splitlines(), ["keep", "other"])
        self.assertEqual(sudo("stat", "-c%i %a %u %g", data, check=True).stdout, before)
        sudo("cmp", "/etc/os-release", sentinel, check=True)


def main():
    if os.getenv("BLOOD_SOURCE_CI_IMAGE") == "1" and os.getenv("GITHUB_SERVER_URL") != "https://github.com":
        print("::warning::SKIPPED " + Path(sys.argv[0]).parent.name + " because installation needs a disposable machine with systemd. GitHub runs it.")
        sys.exit(77)
    global BINARY
    words = sys.argv[1:]
    if words and os.path.isfile(words[0]):
        BINARY = Path(words.pop(0)).resolve()
    accounts.BINARY = BINARY
    loader = unittest.TestLoader()
    every = [t for c in (Words, Tailnet, Downloads, Installer, Installed, DataDirectory) for t in loader.loadTestsFromTestCase(c)]
    chosen = [t for t in every if not words or any(w in t.id() for w in words)]
    if not chosen or (os.getenv("CI") and (not CHANGES or os.geteuid() == 0)):
        sys.exit("Choose runner setup tests. CI needs an unprivileged user on a disposable machine with BLOOD_SOURCE_TEST_ROOT=all.")
    if not CHANGES:
        print("What changes the machine is left out. BLOOD_SOURCE_TEST_ROOT=1 runs it, with sudo.")

    class Result(unittest.TextTestResult):
        def startTest(self, test):
            super().startTest(test)
            self.begun = time.monotonic()

        def stopTest(self, test):
            print(f"      {time.monotonic() - self.begun:.1f} s", file=sys.stderr, flush=True)
            super().stopTest(test)

    done = unittest.TextTestRunner(verbosity=2, resultclass=Result).run(unittest.TestSuite(chosen))
    sys.exit(0 if done.wasSuccessful() else 1)


if __name__ == "__main__":
    main()
