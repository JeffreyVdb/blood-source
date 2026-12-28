#!/usr/bin/env python3
"""Making a machine a runner, what jobs then reach, and taking it back: tests/runner_setup/run.py [binary] [name...]

Most of it changes the machine: an account, units of systemd, a table of nftables, all called bs-runner-test. So it only does
that on a machine of CI, which is thrown away, or if BLOOD_SOURCE_TEST_ROOT says so:

    1     everything with that name, with sudo. What is there already with that name goes
    all   also a second machine: a network namespace with a pair of interfaces

Jobs come from tests/runner/fake_server.py and in one test from the real server, and run in real containers. Python's standard library only.
"""

import contextlib
import hashlib
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tests" / "runner"), str(ROOT / "tests")]
import waiting  # noqa: E402
from accounts import run as accounts  # noqa: E402
from actions import run as actions  # noqa: E402
from fake_server import SECRET, FakeServer  # noqa: E402
import programs  # noqa: E402

NAME = "bs-runner-test"
TABLE = "bs_runner_test"
BASE, ETC = f"/var/lib/{NAME}", f"/etc/{NAME}"
GROUP = f"/sys/fs/cgroup/{TABLE}.slice"
CODE = "bs_code_" + "c" * 43
IMAGE = "docker.io/library/alpine:3.22"
CHANGES = "all" if os.environ.get("GITHUB_ACTIONS") == "true" else os.environ.get("BLOOD_SOURCE_TEST_ROOT", "")
BINARY = ROOT / "build" / "blood-source"


@waiting.deadline("building the test server", 300)
def helper(name):
    return programs.helper(name)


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


UNITS = tuple(f"/etc/systemd/system/{u}" for u in (f"{NAME}.service", f"{NAME}-jobs.service", f"{NAME}-fence.service", f"{TABLE}.slice", *(f"var-lib-{NAME.replace('-', chr(92) + 'x2d')}-{d}.mount" for d in ("home", "state"))))

LOOK = """if True:
    import hashlib, os, stat, sys
    def tell(path):
        s = os.lstat(path)
        what = os.readlink(path) if stat.S_ISLNK(s.st_mode) else hashlib.sha256(open(path, "rb").read()).hexdigest() if stat.S_ISREG(s.st_mode) and s.st_size < 1 << 20 else ""
        print(path, oct(s.st_mode), s.st_uid, s.st_gid, what)
    for path in sys.argv[1:]:
        if os.path.lexists(path): tell(path)
        for at, directories, files in os.walk(path):
            for name in sorted(directories + files): tell(os.path.join(at, name))
"""


def world(*, running=False):
    """What a setup could change and does not own: content, mode and owner of files, and all rules of nftables."""
    paths = [f"/etc/{f}" for f in ("passwd", "group", "shadow", "gshadow", "subuid", "subgid")]
    # Other services make directories of their own in /etc and /var/lib while the tests run.
    for file in ("/etc/subuid", "/etc/subgid"):
        paths += [f"{file}.lock", f"{file}.blood-source-new", f"{file}.lock.blood-source-new"]
    if not running:
        paths.append(BASE)
    paths += ["/etc/systemd", "/run/systemd/system", ETC, *(str(p) for d in ("/etc", "/var/lib") for p in Path(d).glob(f"{NAME}*") if str(p) not in (ETC, BASE))]
    said = sudo(sys.executable, "-c", LOOK, *paths, check=True).stdout
    return (said + sudo("nft", "--stateless", "--handle", "list", "ruleset", check=True).stdout).splitlines()


def killed(test, command, options=(), step=0, hold="", full=""):
    """Kills a setup or removal at a step, by number or by name. Whether there was such a step. From the step `full` on, no file
    can grow, as on a full disk: then it has to fail by itself, and this answers what it said."""
    words = [helper("test_server"), "runner", command, *options, "--yes", "--as-name", NAME]
    said = sudo("env", "--ignore-signal=XFSZ", f"BS_TEST_STEP={step}", f"BS_TEST_HOLD={hold}", f"BS_TEST_FULL={full}", *words)
    if full:
        test.assertEqual(said.returncode, 1, said.stderr)
        test.assertIn(f"Full at: {full}\n", said.stderr)
        return said.stderr
    if said.returncode == 0 and step:
        return False
    test.assertEqual(said.returncode, -signal.SIGKILL, said.stderr)
    test.assertRegex(said.stderr, r"(?m)^Reached: ")
    return True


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
        # The hashes of those that were removed. As the real server, it takes none of these again.
        self.gone = set()
        self.refused = 0
        super().__init__(*more)

    @waiting.deadline("stopping the test server", 30)
    def down(self):
        super().down()

    def do(self, path, secret, said):
        what = path.rsplit("/", 1)[1]
        known = hashlib.sha256(secret.removeprefix("Bearer ").encode()).hexdigest()
        with self.lock:
            if what == "join":
                if said.get("code") not in (None, CODE):
                    return self.no(422, "bad-code")
                if said["secret_hash"] in self.gone:
                    return self.no(403, "no-permission")
                one = self.runners.setdefault(said["secret_hash"], {"uuid": f"r-{len(self.runners) + len(self.gone)}", "state": "approved" if said.get("code") else "waiting", **said})
                return 200, {"uuid": one["uuid"], "state": one["state"]}
            if what in ("self", "leave", "claim"):
                if known not in self.runners:
                    return self.no(401, "bad-credentials")
                if what == "self":
                    return 200, self.runners[known]
                if what == "leave":
                    self.remove(known)
                    return 200, {}
                if self.runners[known]["state"] != "approved":
                    self.refused += 1
                    self.lock.notify_all()
                    return self.no(403, "runner-not-approved")
                secret = f"Bearer {SECRET}"
        return super().do(path, secret, said)

    def remove(self, known):
        del self.runners[known]
        self.gone.add(known)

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


class Words(unittest.TestCase):
    """What needs no root."""

    def ask(self, *words):
        return command([str(BINARY), "runner", *words], capture_output=True, text=True, stdin=subprocess.DEVNULL)

    @unittest.skipIf(os.geteuid() == 0, "this is root")
    def test_only_root_can_do_it(self):
        for words in (["setup", "--yes"], ["remove", "--yes"], ["check"]):
            said = self.ask(*words, "--as-name", NAME)
            self.assertEqual(said.returncode, 5, said.stderr)
            self.assertIn(f"sudo {BINARY.resolve()} runner {words[0]}", said.stderr)

    def test_help_names_what_people_type(self):
        said = self.ask("--help").stdout
        for word in ("setup", "check", "remove", "run"):
            self.assertRegex(said, rf"\n  {word}\b")
        for word in ("probe", "fence", "as-name"):
            self.assertNotIn(word, said + self.ask("setup", "--help").stdout)

    def test_what_answered_the_isolation_check(self):
        """Close the one-shot listener before its connection. Only the other can open twice."""
        with socket.create_server(("127.0.0.1", 0)) as once, socket.create_server(("127.0.0.1", 0)) as twice:
            once.settimeout(10)
            twice.settimeout(10)
            ports = [listener.getsockname()[1] for listener in (once, twice)]
            task = dict(places=[f"127.0.0.1@{p}" for p in ports], own=[], port=0, sign="", paths=[], uid=1, first=1, count=1, processes=0, memory=0)
            with subprocess.Popen([BINARY, "runner", "probe", json.dumps(task)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as process:
                try:
                    with once.accept()[0]:
                        once.close()
                    twice.accept()[0].close()
                    twice.accept()[0].close()
                    text, errors = process.communicate(timeout=10)
                finally:
                    if process.poll() is None:
                        process.kill()
            self.assertEqual(process.returncode, 0, errors)
            result = json.loads(text)
            network = result["checks"][0]
            self.assertFalse(network["good"])
            self.assertIn(f"port {ports[1]} ", network["what"])
            self.assertNotIn(f"port {ports[0]} ", network["what"])
            self.assertIn(f"port {ports[0]} ", result["notes"][0])

    def test_a_crash_leaves_no_file(self):
        """Also where systemd does not see to it. The program waits for its input meanwhile."""
        with tempfile.TemporaryDirectory(prefix="bs-runner-cores.") as directory:
            config = Path(directory, "runner.toml")
            config.write_text(f'server = "http://127.0.0.1:1"\nsecret_file = "{directory}/secret"\ndirectory = "{directory}"\n')
            words = ["sh", "-c", 'ulimit -Sc "$(ulimit -Hc)"; exec "$@"', "sh", str(BINARY), "--config", str(config), "runner", "cache", directory]
            with subprocess.Popen(words, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as process:
                try:
                    end = time.monotonic() + 30
                    limit = lambda: next(line for line in Path(f"/proc/{process.pid}/limits").read_text().splitlines() if line.startswith("Max core file size")).split()[4:6]
                    while limit() != ["0", "0"]:
                        self.assertIsNone(process.poll(), "it did not wait for its input")
                        self.assertLess(time.monotonic(), end, limit())
                        time.sleep(0.02)
                finally:
                    process.kill()

    def test_names_that_would_be_something_else(self):
        for name in ("../etc", "a b", "-x", "A", "", "x" * 40, "a;b"):
            self.assertEqual(self.ask("check", f"--as-name={name}").returncode, 2, name)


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

    def test_the_server_says_who_it_is_and_no_more(self):
        path = "/api/blood-source/v1/discovery"
        status, said = self.ask(path)
        self.assertEqual((status, said["url"], sorted(said)), (200, "http://127.0.0.1:3456", ["name", "url", "version"]))
        self.assertEqual(self.ask(path, Origin="http://evil.example")[0], 404)
        for other in ("/", "/api/v1/version", "/api/blood-source/v1/runner/claim", "/api/healthz"):
            self.assertEqual(self.ask(other)[0], 404, other)
        self.assertGreaterEqual(self.ask("/api/blood-source/v1/runner/join", "x" * 20_000)[0], 400)

    def test_an_administrator_sees_what_tailscale_says(self):
        path = "/api/blood-source/v1/runner/join"
        body = {"secret_hash": "ab" * 32, "name": "a name that anybody can choose", "labels": ["docker"], "system": "linux", "processor": "x86_64", "version": "1"}
        status, said = self.ask(path, json.dumps(body))
        self.assertEqual((status, said["state"]), (200, "waiting"))
        self.assertEqual(self.ask(path, "{")[0], 422)
        self.assertEqual(self.ask(path, json.dumps({**body, "secret_hash": "x"}))[0], 422)
        self.assertEqual(self.ask(path, json.dumps({**body, "secret_hash": "cd" * 32, "code": CODE}))[0], 403)
        said = command([*self.inside, str(BINARY), "--data", str(self.directory / "data"), "admin", "runner", "list", "--json"], capture_output=True, text=True, check=True).stdout
        only, = json.loads(said)["runners"]
        self.assertEqual((only["name"], only["address"], only["tailnet_name"]), (body["name"], self.OWN, "attic.example.ts.net (erin@example.com)"))

    def test_whom_tailscale_does_not_know(self):
        place = self.directory / "whois"
        for text in ("", "{}", "[" * 5000, json.dumps(self.whois("100.101.1.9"))):
            place.write_text(text)
            self.assertEqual(self.ask("/api/blood-source/v1/discovery")[0], 403, text[:80])
        place.write_text(json.dumps(self.whois(self.OWN)))
        self.assertEqual(self.ask("/api/blood-source/v1/discovery")[0], 200)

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

    @classmethod
    def setup_options(cls, more, code=True):
        usual = [word for i in range(0, len(cls.options), 2) if cls.options[i] not in more for word in cls.options[i:i + 2]]
        return ["--server", cls.server.url, *usual, *(["--code", CODE] if code else []), "--no-wait", *more]

    @classmethod
    def set_up(cls, *more, code=True, check=True):
        return runner("setup", *cls.setup_options(more, code), "--yes", check=check)

    @classmethod
    def use_small_image(cls):
        """Names a small image for the jobs, as an administrator would: in runner.toml."""
        text = sudo("cat", f"{ETC}/runner.toml", check=True).stdout.replace("[limits]", f'[labels]\nsmall = "{IMAGE}"\n\n[limits]')
        text = text.replace("[actions]", f'[actions]\ndefault_url = "{cls.server.url}"')
        command(["sudo", "-n", "tee", f"{ETC}/runner.toml"], input=text, text=True, check=True, stdout=subprocess.DEVNULL)
        sudo("systemctl", "restart", NAME, check=True)

    def job(self, script, seconds=90, **more):
        job = self.server.add(given([{"run": script}], **more))
        self.finish(job, seconds)
        return job

    @contextlib.contextmanager
    def running(self, script, **more):
        """Keep a job here until we have finished changing the machine."""
        job = self.server.add(given([{"run": f"touch /workspace/wait; echo begins; {script}"}], **more))
        try:
            self.begun(job)
            yield job
        except BaseException:
            job.cancel = True
            raise
        finally:
            self.finish(job, 120)

    def check_directories(self):
        for disk, names in (("home", ("runner", "tmp", ".local", ".config", ".cache")),
                            ("state", ("runner", "shm", "run", "probe", "probe-bridge", "probe-storage", "probe-bridge-storage"))):
            root = f"{BASE}/{disk}"
            self.assertEqual(sudo("stat", "-c%U:%G %a", root, check=True).stdout.strip(), "root:root 755", root)
            for name in names:
                path = f"{root}/{name}"
                self.assertEqual(sudo("stat", "-c%U:%G %a", path, check=True).stdout.strip(), f"{NAME}:{NAME} 700", path)

    def check_podman_records(self):
        store = f"{BASE}/home/.local/share/containers/storage"
        for name in ("db.sql", "overlay-containers"):
            self.assertEqual(sudo("readlink", f"{store}/{name}").stdout.strip(), f"{BASE}/state/runner/podman/{name}")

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
        return sudo("journalctl", f"--unit={NAME}", f"--unit={NAME}-fence", "--unit", f"{NAME}-jobs", "--since=-3min", "--no-pager", "--output=cat").stdout[-6000:]

    def until(self, what, seconds=30):
        try:
            with waiting.deadline("waiting for the machine", seconds):
                while not what():
                    time.sleep(0.1)
                return True
        except waiting.Expired as error:
            self.fail(f"{error}\n{self.log()}")


class Installed(Machine):
    """In the order of their names."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if CHANGES:
            cls.said = cls.set_up()
            cls.use_small_image()

    def test_a_what_is_there(self):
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

    def test_ab_only_root_can_change_the_mounts(self):
        self.check_directories()
        sudo("systemctl", "stop", NAME, check=True)
        try:
            for name in ("home/tmp", "state/shm", "state/run", "state/runner"):
                path = f"{BASE}/{name}"
                self.assertNotEqual(sudo("-u", NAME, "mv", path, path + ".saved").returncode, 0, path)
                self.assertNotEqual(sudo("-u", NAME, "ln", "-sT", "probe", path).returncode, 0, path)
        finally:
            sudo("systemctl", "start", NAME, check=True)
        pid = sudo("systemctl", "show", NAME, "-p", "MainPID", "--value", check=True).stdout.strip()
        for source, target in (("home/tmp", "/tmp"), ("home/tmp", "/var/tmp"), ("state/shm", "/dev/shm"), ("state/run", f"/run/{NAME}")):
            ids = sudo("stat", "-Lc%d:%i", f"{BASE}/{source}", f"/proc/{pid}/root{target}", check=True).stdout.split()
            self.assertEqual(ids[0], ids[1], target)

    def test_b_the_self_test(self):
        said = runner("check", "--json")
        found = json.loads(said.stdout)
        self.assertEqual((said.returncode, found["good"]), (0, True), said.stdout)
        self.assertEqual(len([c for c in found["checks"] if c["name"].endswith("(bridge)")]), 6)

    def places(self):
        return [(a, self.listener.port) for a in [*own_addresses(), "127.0.0.1", "::1", "host.containers.internal", "169.254.1.1", "169.254.1.2", "10.0.2.2"]]

    def test_c_a_job_reaches_nothing_of_this_machine(self):
        self.listener.heard.clear()
        home = os.path.expanduser("~")
        job = self.job(f"""{knock(self.places(), self.listener.udp_port)}
            for p in {home} /etc/{NAME} {BASE} /run/user /run/systemd/private /var/run/docker.sock; do [ -e $p ] && echo there $p; done
            cat /sys/fs/cgroup/memory.max /sys/fs/cgroup/pids.max; cat /proc/self/uid_map
            wget -q -O /dev/null https://example.com/ && echo internet""")
        self.assertEqual(job.end["result"], "success", job.text())
        text = job.text()
        self.assertIn("tried", text)
        self.assertNotIn("open ", text.replace("echo open", ""))
        self.assertNotRegex(text, r"(?m)^there ")
        self.assertRegex(text, r"(?m)^internet$")
        self.assertRegex(text, r"(?m)^1073741824$")
        self.assertRegex(text, r"(?m)^2048$")
        self.assertEqual(self.listener.heard, [])

    def test_d_images_and_actions_at_private_addresses(self):
        for body, steps in (({"container": "10.0.0.1/x:1"}, [{"run": "true"}]), ({}, [{"uses": "docker://10.0.0.1/x:1"}]), ({}, [{"uses": f"docker://127.0.0.1:{self.listener.port}/x:1"}]),
                            ({}, [{"uses": f"http://127.0.0.1:{self.listener.port}/a/b@v1"}]), ({}, [{"uses": "http://169.254.169.254/a/b@v1"}])):
            job = self.server.add(given(steps, body=body))
            self.finish(job, 150)
            self.assertEqual(job.end["result"], "failure", f"{body} {steps}\n{job.text()}")
        self.assertEqual(self.listener.heard, [])

    def test_e_a_job_goes_on_when_the_service_restarts(self):
        with self.running("while [ -e /workspace/wait ]; do sleep 0.1; done; echo limit $(cat /sys/fs/cgroup/memory.max)") as job:
            for how in ("restart", "reload", "restart"):
                sudo("systemctl", how, NAME, check=True)
            self.release(job)
        self.assertEqual((job.end["result"], job.starts), ("success", 1), job.text())
        self.assertIn("limit 1073741824", job.text())

    def frozen(self):
        return "frozen 1" in Path(f"{GROUP}/cgroup.events").read_text().splitlines()

    @staticmethod
    def rules(*options):
        return sudo("nft", *options, "--stateless", "list", "table", "inet", TABLE).stdout

    def without(self, chain, *words):
        """Deletes the rules of a chain that have one of these words, by their numbers."""
        numbers = [line.rsplit("# handle ", 1)[1] for line in sudo("nft", "--handle", "list", "chain", "inet", TABLE, chain, check=True).stdout.splitlines()
                   if "# handle " in line and not line.lstrip().startswith(("table", "chain")) and any(w in line for w in words)]
        self.assertTrue(numbers, words)
        sudo("nft", "; ".join(f"delete rule inet {TABLE} {chain} handle {i}" for i in numbers), check=True)

    def test_f_the_rules_go_away_while_a_job_runs(self):
        """Each part of the rules alone. Loading them again is impossible until we say so: then it can be seen that all stands still."""
        a = f"http://{own_addresses()[0]}:{self.listener.port}/"
        attempt = f"wget -q -T1 -O /dev/null {a} 2>/dev/null || true"
        nft = lambda *words: lambda: sudo("nft", *words, check=True)
        lost = {
            "all": nft("delete", "table", "inet", TABLE),
            "a firewall that is loaded again": nft("flush", "ruleset"),
            "before": nft(f"flush chain inet {TABLE} before; delete chain inet {TABLE} before"),
            "after": nft(f"flush chain inet {TABLE} after; delete chain inet {TABLE} after"),
            "what both ask": nft("flush", "chain", "inet", TABLE, "fence"),
            "IPv6": lambda: self.without("fence", "ip6"),
            "this machine": lambda: self.without("fence", "fib daddr"),
            "private networks": lambda: self.without("fence", "10.0.0.0"),
            "routers": lambda: self.without("fence", "nexthop"),
            "the rule in before": lambda: self.without("before", "jump fence"),
            "the subordinate ids": lambda: sudo("nft", f"flush chain inet {TABLE} after; add rule inet {TABLE} after meta skuid {sudo('id', '-u', NAME).stdout.strip()} jump fence", check=True),
            "one more that lets through": nft("insert", "rule", "inet", TABLE, "fence", "accept"),
            "asleep": nft("add", "table", "inet", TABLE, "{ flags dormant; }"),
        }
        record, aside = f"{ETC}/setup.json", f"{ETC}/setup.json.aside"
        whole = self.rules()
        self.assertIn("chain after", whole)
        with self.running(f"while [ -e /workspace/wait ]; do echo x >> /workspace/count; {attempt}; sleep 0.1; done; {attempt}") as job:
            pid = sudo("systemctl", "show", "--property=MainPID", "--value", NAME, check=True).stdout.strip()
            self.assertGreater(int(pid), 1)
            count = f"{BASE}/home/runner/rooms/{job.id}/work/count"
            size = lambda: int(sudo("stat", "--format=%s", count, check=True).stdout)
            for what, change in lost.items():
                with self.subTest(what):
                    before = size()
                    self.assertTrue(self.until(lambda: size() > before), "the job does not run")
                    sudo("mv", record, aside, check=True)
                    try:
                        # The runner can also notice the missing rules and restart itself. Let the watcher
                        # see them first. Only the runner waits here, the job is in a separate unit.
                        sudo("kill", "-STOP", pid, check=True)
                        try:
                            self.until(lambda: "T (stopped)" in Path(f"/proc/{pid}/status").read_text())
                            change()
                            self.assertTrue(self.until(self.frozen), f"nobody noticed\n{self.log()}")
                        finally:
                            sudo("kill", "-CONT", pid, check=True)
                        self.assertTrue(self.frozen())
                        then = size()
                        # The account opens every one that it can, and moves its processes wherever it may.
                        said = sudo("-u", NAME, "sh", "-c", f"""
                            for f in $(find {GROUP} -name cgroup.freeze); do echo 0 > $f; done
                            for p in $(find {GROUP}/{NAME}-jobs.service -name cgroup.procs -exec cat {{}} +); do
                                for f in $(find /sys/fs/cgroup -name cgroup.procs -not -path '{GROUP}/{NAME}-jobs.service/*'); do echo $p > $f && echo moved $p $f; done
                            done""").stdout
                        self.assertNotIn("moved", said)
                        self.assertTrue(self.frozen())
                        time.sleep(0.5)
                        self.assertEqual(size(), then, "the job goes on")
                    finally:
                        sudo("mv", aside, record, check=True)
                    self.assertTrue(self.until(lambda: not self.frozen()), self.log())
                    self.assertEqual(self.rules(), whole)
            self.assertEqual(sudo("systemctl", "show", "--property=MainPID", "--value", NAME).stdout.strip(), pid, f"the service ended\n{self.log()}")
            self.listener.heard.clear()
            self.release(job)
        self.assertEqual((job.end["result"], job.starts), ("success", 1), job.text())
        self.assertEqual(self.listener.heard, [])

    def test_fa_nobody_watches_the_rules(self):
        with self.running("while [ -e /workspace/wait ]; do sleep 0.1; done") as job:
            sudo("systemctl", "stop", f"{NAME}-fence", check=True)
            try:
                # The request is immediate. The kernel reports frozen once the last process has stopped.
                self.assertEqual(Path(f"{GROUP}/cgroup.freeze").read_text().strip(), "1")
                self.until(self.frozen)
            finally:
                sudo("systemctl", "start", f"{NAME}-fence", check=True)
            self.assertTrue(self.until(lambda: not self.frozen()), self.log())
            # A crash is the same. systemd starts it again.
            pid = lambda: sudo("systemctl", "show", "--property=MainPID", "--value", f"{NAME}-fence").stdout.strip()
            first = pid()
            sudo("systemctl", "kill", "--signal=KILL", f"{NAME}-fence", check=True)
            self.assertTrue(self.until(lambda: pid() not in ("0", first) and not self.frozen()), self.log())
            # It may write one file of the group above the jobs, and neither read it nor pass that on.
            self.assertEqual(sudo("stat", "--format=%a %U %G", f"{GROUP}/cgroup.procs").stdout.strip(), f"620 root {NAME}")
            self.release(job)
        self.assertEqual((job.end["result"], job.starts), ("success", 1), job.text())

    def test_fb_what_the_service_sees_and_leaves(self):
        for unit in (NAME, f"{NAME}-jobs", f"{NAME}-fence"):
            pid = sudo("systemctl", "show", "--property=MainPID", "--value", unit).stdout.strip()
            self.assertEqual(sudo("systemctl", "show", unit, "-p", "NeedDaemonReload", "--value", check=True).stdout.strip(), "no", unit)
            limits = sudo("cat", f"/proc/{pid}/limits", check=True).stdout
            self.assertRegex(limits, r"(?m)^Max core file size +0 +0 ", unit)
        self.assertRegex(self.job("ulimit -Hc").text(), r"(?m)^0$")
        pid = sudo("systemctl", "show", "--property=MainPID", "--value", NAME).stdout.strip()
        for place in ("/run", "/run/systemd/resolve"):
            seen = sudo("nsenter", f"--target={pid}", "--mount", "find", place, "-type", "s").stdout.split()
            self.assertEqual([s for s in seen if not s.startswith(f"/run/{NAME}/")], [])

    def test_fc_the_room_for_logs_is_reserved(self):
        def room(disk):
            blocks, size = map(int, sudo("stat", "--format=%b %s", f"{BASE}/{disk}.disk", check=True).stdout.split())
            return blocks * 512, size
        held, size = room("state")
        self.assertGreaterEqual(held, size)
        # The logs of two jobs at their limit, and more.
        self.assertGreater(size, 2 * (256 << 20) + (512 << 20))
        self.assertLess(*room("home"))
        # Something gives free room back to the machine. The next start takes it again.
        sudo("fallocate", "--punch-hole", "--offset", size - (8 << 20), "--length", 4 << 20, f"{BASE}/state.disk", check=True)
        self.assertLess(*room("state"))
        sudo("systemctl", "reload", NAME, check=True)
        held, size = room("state")
        self.assertGreaterEqual(held, size)

    def test_g_a_job_fills_the_disk(self):
        """The server is away meanwhile, so every line has to be kept."""
        # Reserve the blocks on ext4. Only the last 16 MiB have to pass through the
        # job's memory and the disk of the machine, and dd must still hit ENOSPC.
        with self.running("""
            while [ -e /workspace/wait ]; do sleep 0.1; done
            touch /workspace/hold
            set -- $(stat -f -c '%a %S' .)
            fallocate -l $(($1 * $2 - 16 * 1024 * 1024)) large
            if dd if=/dev/zero of=rest bs=1M count=32 2>&1; then exit 1; fi
            for i in $(seq 5000); do echo line $i; done
            df . | tail -1
            while [ -e /workspace/hold ]; do sleep 0.1; done
        """) as job:
            end = f"{BASE}/state/runner/jobs/{job.id}/end.json"
            finished = lambda: sudo("-u", NAME, "test", "-f", end).returncode == 0
            full = lambda: int(sudo("df", "-k", "--output=avail", f"{BASE}/home", check=True).stdout.split()[-1]) < 8192
            pid = sudo("systemctl", "show", "--property=MainPID", NAME).stdout
            self.server.down()
            try:
                self.release(job)
                self.assertTrue(self.until(lambda: full() or finished(), 90), self.log())
                was_full = full()
                if not finished():
                    self.release(job, "hold")
                # The job has saved its end and all its lines on the other disk.
                self.assertTrue(self.until(finished, 90), self.log())
            finally:
                self.server.up()
        self.assertTrue(was_full, job.text())
        self.assertIn("No space left on device", job.text())
        self.assertEqual(job.end["result"], "success", job.text())
        lines = [line[2] for line in job.lines]
        self.assertEqual([line for line in lines if re.fullmatch(r"line \d+", line)], [f"line {i}" for i in range(1, 5001)])
        self.assertEqual(sudo("systemctl", "show", "--property=MainPID", NAME).stdout, pid, "the service stopped")
        self.assertTrue(self.until(lambda: not full(), 60), self.log())
        self.assertEqual(self.job("echo again").end["result"], "success")

    # Leaves not one byte, in every place that a job can write to: the workspace, a volume without a name, and the
    # container's own files. It goes on trying, so whatever becomes free is taken at once.
    FILL = """
        while [ -e /workspace/wait ]; do sleep 0.1; done
        set -- $(stat -f -c '%a %S' .)
        part=$(($1 * $2 / 3))
        for f in large /data/large /large; do fallocate -l $part $f || true; done
        while [ -e /workspace/wait2 ]; do
            for f in /workspace/rest /data/rest /rest; do cat /dev/zero >> $f || true; done 2>/dev/null
            sleep 0.01
        done
        true"""
    PLACES = {"container": {"image": IMAGE, "volumes": ["/data"]}}

    @staticmethod
    def left():
        """The bytes that are free on the disk for jobs."""
        return int(sudo("df", "--block-size=1", "--output=avail", f"{BASE}/home", check=True).stdout.split()[-1])

    def nothing_is_left(self, ids):
        """No container, volume or file of these jobs, and the reserve stands again."""
        def gone():
            store = f"{BASE}/home/.local/share/containers/storage"
            lists = [sudo("cat", f"{store}/overlay-containers/{name}").stdout for name in ("containers.json", "volatile-containers.json")]
            kept = [c["names"] for text in lists for c in json.loads(text or "[]")], sudo("ls", f"{store}/volumes", check=True).stdout.split()
            rooms = [sudo("test", "-e", f"{BASE}/home/runner/rooms/{i}").returncode for i in ids]
            size = sudo("stat", "--format=%s %b", f"{BASE}/home/runner/reserve").stdout.split()
            self.seen = kept, rooms, size, self.left()
            return (not any(kept) and all(rooms) and size and int(size[0]) == 128 << 20
                    and int(size[1]) * 512 >= 128 << 20 and self.left() > 512 << 20)
        self.assertTrue(self.until(gone, 120), f"{getattr(self, 'seen', None)}\n{self.log()}")

    def test_fd_podmans_records_are_not_where_jobs_write(self):
        self.check_podman_records()

    def test_fe_a_job_cannot_fill_the_disk_for_logs(self):
        """The files that Podman makes for a container are on the disk for jobs."""
        free = lambda: int(sudo("df", "--block-size=1", "--output=avail", f"{BASE}/state", check=True).stdout.split()[-1])
        before = free()
        with self.running("""for f in /etc/hosts /etc/hostname /etc/resolv.conf /run/.containerenv; do head -c 40000000 /dev/zero >> $f; done; echo written
            touch /workspace/written; while [ -e /workspace/wait ]; do sleep 0.1; done""") as job:
            self.assertTrue(self.until(lambda: sudo("test", "-e", f"{BASE}/home/runner/rooms/{job.id}/work/written").returncode == 0, 60), self.log())
            after = free()
            self.release(job)
        self.assertLess(before - after, 40_000_000, job.text())
        self.assertEqual(job.end["result"], "success", job.text())

    def test_ga_not_one_byte_is_left(self):
        pid = sudo("systemctl", "show", "--property=MainPID", NAME).stdout
        with self.running(f"touch /workspace/wait2; {self.FILL}", body=self.PLACES) as job:
            self.release(job)
            self.assertTrue(self.until(lambda: self.left() == 0, 90), self.log())
            self.assertEqual(sudo("stat", "--format=%s", f"{BASE}/home/runner/reserve").stdout.strip(), str(128 << 20), "the reserve is not there")
            self.release(job, "wait2")
        self.nothing_is_left([job.id])
        self.assertEqual(sudo("systemctl", "show", "--property=MainPID", NAME).stdout, pid, "the service stopped")
        self.assertEqual(self.job("echo again").end["result"], "success")

    def test_gb_killed_when_not_one_byte_is_left(self):
        """The second time without a reserve, as with a runner from before there was one."""
        for has_reserve in (True, False):
            with self.subTest(has_reserve=has_reserve):
                with self.running(f"touch /workspace/wait2; {self.FILL}", body=self.PLACES) as job:
                    self.release(job)
                    self.assertTrue(self.until(lambda: self.left() == 0, 90), self.log())
                    if not has_reserve:
                        # The job takes that room too.
                        sudo("rm", f"{BASE}/home/runner/reserve", check=True)
                        self.assertTrue(self.until(lambda: self.left() == 0, 90), self.log())
                    # The service and the process of the job. The container goes on, and goes on writing.
                    pid, = sudo("fuser", f"{BASE}/state/runner/jobs/{job.id}/lock", check=True).stdout.split()
                    service = sudo("systemctl", "show", "--property=MainPID", "--value", NAME, check=True).stdout.strip()
                    self.assertTrue(int(pid) > 1 and int(service) > 1)
                    sudo("kill", "-KILL", pid, service, check=True)
                self.assertEqual((job.end["result"], job.end["reason"]), ("failure", "lost"), job.text())
                self.nothing_is_left([job.id])
                self.assertEqual(self.job("echo again").end["result"], "success", self.log())

    def test_gc_another_job_takes_what_becomes_free(self):
        with self.running(f"touch /workspace/wait2; {self.FILL}", body=self.PLACES) as greedy:
            with self.running("while [ -e /workspace/wait ]; do sleep 0.1; done", body=self.PLACES) as other:
                self.release(greedy)
                self.assertTrue(self.until(lambda: self.left() == 0, 90), self.log())
                self.release(other)
            self.release(greedy, "wait2")
        self.nothing_is_left([greedy.id, other.id])
        self.assertEqual(self.job("echo again").end["result"], "success", self.log())

    def test_h_setup_again_repairs(self):
        sudo("nft", "delete", "table", "inet", TABLE)
        sudo("rm", f"/etc/systemd/system/{NAME}-jobs.service", f"/etc/systemd/system/{NAME}-fence.service", f"{ETC}/containers.conf")
        said = self.set_up("--memory", "3g", "--jobs", "4", code=False)
        self.assertIn("already", said.stderr)
        # It names the disk for logs that is there. A new one for four jobs would be larger.
        mib = int(sudo("stat", "--format=%s", f"{BASE}/state.disk", check=True).stdout) >> 20
        self.assertEqual(mib, 512 + 4 * 320)
        self.assertIn(f"one with {mib * 10 // 1024 / 10} GiB for logs", said.stderr)
        self.assertEqual(sudo("nft", "list", "table", "inet", TABLE).returncode, 0)
        self.assertEqual(Path(f"{GROUP}/memory.max").read_text().strip(), str(3 << 30))
        self.assertIn(IMAGE, sudo("cat", f"{ETC}/runner.toml").stdout, "the changes of the administrator are gone")
        self.assertEqual(len(self.server.runners), 1)
        self.assertEqual(self.job("echo again").end["result"], "success")

    def test_i_what_cannot_be_changed(self):
        for more, word in ((["--disk", "4g"], "remove"), (["--memory", "9999g"], "--memory"), (["--server", "http://127.0.0.1:1"], "already" "|runner of")):
            said = runner("setup", "--yes", *more)
            self.assertEqual(said.returncode, 2, said.stderr)
            self.assertRegex(said.stderr, word)

    def test_y_a_removal_that_is_refused_changes_nothing(self):
        """Also not on the server, which would take the job for lost."""
        theirs = f"{NAME}:3000000:5"
        files = lambda: world(running=True)
        with self.running("while [ -e /workspace/wait ]; do sleep 0.1; done; echo to the end") as job:
            sudo("sh", "-c", f"echo {theirs} >> /etc/subuid", check=True)
            try:
                then, asked = files(), len(self.server.gone)
                said = runner("remove", "--yes")
                self.assertEqual((said.returncode, files()), (1, then), said.stderr)
                self.assertIn("Nothing was removed", said.stderr)
                self.assertEqual((len(self.server.runners), len(self.server.gone)), (1, asked))
            finally:
                sudo("sed", "--in-place", f"/^{theirs}$/d", "/etc/subuid", check=True)
            self.release(job)
        self.assertEqual((job.end["result"], job.starts), ("success", 1), job.text())
        self.assertIn("to the end", job.text())

    def test_z_remove(self):
        job = self.server.add(given([{"run": "echo begins; sleep 600"}]))
        self.begun(job)
        self.assertEqual(runner("remove").returncode, 2, "it did not ask")
        said = runner("remove", "--yes", check=True)
        self.assertIn("Jobs still run", said.stderr)
        self.assertEqual((left(), self.server.runners), ([], {}))
        self.assertIn("nothing to remove", runner("remove", "--yes", check=True).stderr)


class SecondMachine(Machine):
    """A machine in the same network, at a private address and at one of the internet that needs no router."""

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
    def setUpClass(cls):
        if CHANGES != "all":
            raise unittest.SkipTest("a second machine needs BLOOD_SOURCE_TEST_ROOT=all")
        super().setUpClass()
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
        cls.set_up()
        cls.use_small_image()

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

    def test_addresses_that_lead_elsewhere(self):
        """Behind a router: an address of IPv4 inside one of IPv6 (ISATAP). Nothing answers there, but what is refused is refused at once."""
        here = self.CABLE[0]
        sudo("ip", "-6", "route", "add", "2a10:99::/64", "via", "fe80::77", "dev", here, check=True)
        send = """if True:
            import socket, sys
            for a in sys.argv[1:]:
                try: socket.socket(socket.AF_INET6, socket.SOCK_DGRAM).sendto(b"x", (a, 9)); print("sent")
                except OSError as e: print(e.errno)"""
        said = sudo("-u", NAME, sys.executable, "-c", send, "2a10:99::1", "2a10:99::5efe:a00:1", "2a10:99::200:5efe:a00:1", "2a10:99::5efe:c0a8:101").stdout.split()
        self.assertEqual(said, ["sent", "1", "1", "1"])

    def test_the_other_end_of_an_interface_without_a_router(self):
        """As with a VPN: the way to the internet names only the interface. Who is at its other end is still not on the internet."""
        here = self.CABLE[0]
        ways = (["-4", "route", "add", "0.0.0.0/1", "dev", here, "table", "200"], ["-6", "route", "add", "2000::/3", "dev", here, "table", "200"])
        try:
            for way in ways:
                sudo("ip", *way, check=True)
            sudo("systemctl", "reload", NAME, check=True)
            self.assertIn(f'oifname "{here}" accept', sudo("nft", "list", "table", "inet", TABLE).stdout.replace("{ ", "").replace(" }", ""))
            places = [far for _, far in self.PLACES]
            said = sudo("-u", NAME, sys.executable, "-c", self.CONNECT, *places).stdout.splitlines()
            self.assertEqual([line.split()[0] for line in said if line.split()[1] in ("1", "13", "111")], places, said)
        finally:
            for way in ways:
                sudo("ip", *["delete" if w == "add" else w for w in way])
            sudo("systemctl", "reload", NAME)

    def test_neither_the_account_nor_a_container_reaches_it(self):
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
        # The same without the rules, or this test would prove nothing.
        with self.running("while [ -e /workspace/wait ]; do sleep 0.1; done\n" + knock([(a, 7777) for a in places[:1]])) as job:
            # Also whoever watches the rules, and what stands still because of that has to go on.
            sudo("systemctl", "stop", NAME, f"{NAME}-fence", check=True)
            try:
                sudo("nft", "delete", "table", "inet", TABLE, check=True)
                subprocess.run(["sudo", "-n", "tee", f"{GROUP}/cgroup.freeze"], input="0", text=True, check=True, stdout=subprocess.DEVNULL)
                self.assertEqual(sudo("-u", NAME, *ask).stdout.splitlines(), open_)
                self.release(job)
                self.finish(job)
            finally:
                sudo("systemctl", "start", NAME, check=True)
        self.assertIn(f"open {places[0]} 7777", job.text().replace("echo open", ""))


class Approval(Machine):
    def test_without_a_code_somebody_has_to_approve(self):
        said = self.set_up(code=False, check=False)
        self.assertEqual(said.returncode, 8, said.stderr)
        self.assertIn("admin runner approve", said.stderr)
        self.use_small_image()
        with self.server.lock:
            job = self.server.add(given([{"run": "echo now"}]))
            before = self.server.refused
            self.assertTrue(self.server.wait(lambda: self.server.refused > before or job.starts, 60), self.log())
            self.assertEqual(job.starts, 0)
            for one in self.server.runners.values():
                one["state"] = "approved"
        self.finish(job)

    def test_what_fails_is_taken_back(self):
        self.clear()
        said = self.set_up("--code", "bs_code_wrong", code=False, check=False)
        self.assertEqual((said.returncode, left()), (1, []), said.stderr)
        self.assertIn("bad-code", said.stderr)
        # What is not ours stays, and stops it before anything is changed.
        sudo("mkdir", ETC, check=True)
        sudo("touch", f"{ETC}/runner.toml", check=True)
        said = self.set_up(check=False)
        self.assertEqual(said.returncode, 1, said.stderr)
        self.assertIn("did not make it", said.stderr)
        self.assertIn("did not make it", runner("remove", "--yes").stderr)
        self.assertEqual(left(), [ETC])
        sudo("rm", "-r", ETC, check=True)


@unittest.skipUnless(CHANGES, "changes this machine: set BLOOD_SOURCE_TEST_ROOT=1")
class RealServer(actions.Case):
    """The whole way with the server itself: a machine joins, does a job, and takes itself away."""

    WORK = f"""on: push
jobs:
  build:
    runs-on: ubuntu-latest
    container: {IMAGE}
    steps: [{{run: "echo made on a real runner"}}]
"""

    def setUp(self):
        Machine.clear()
        self.addCleanup(Machine.clear)
        super().setUp()

    def machines(self):
        return [(one["name"], one["state"]) for one in json.loads(self.admin("runner", "list", "--json"))["runners"]]

    def test_from_joining_to_leaving(self):
        self.with_actions()
        options = ["--server", f"http://{self.server.address}", *Machine.options, "--name", "shed", "--no-wait"]
        code = lambda: ["--code", self.admin("runner", "code").strip()]
        places = lambda: [one["id"] for one in json.loads(self.admin("runner", "list", "--json"))["runners"]]
        words = ["setup", *options, "--yes"]
        said = runner(*words, *code())
        self.assertEqual(said.returncode, 0, said.stderr)
        self.assertEqual(self.machines(), [("shed", "approved")])

        # Removal ended on the server only. Kill setup at every step of forgetting that registration.
        first, = places()
        killed(self, "remove", hold="left the server")
        self.assertEqual(places(), [])
        for step in ("left before joining again", "old secret removed", "old name forgotten"):
            killed(self, "setup", options, hold=step)

        # The server then accepted the new secret, but the machine did not record its answer.
        killed(self, "setup", [*options, *code()], hold="joined")
        second, = places()
        self.assertNotEqual(first, second)
        self.assertEqual(json.loads(sudo("cat", f"{ETC}/setup.json", check=True).stdout)["uuid"], "")
        said = runner(*words)
        self.assertEqual((said.returncode, places()), (0, [second]), said.stderr)
        digest = hashlib.sha256(sudo("cat", f"{ETC}/secret", check=True).stdout.strip().encode()).digest()
        self.assertEqual(self.rows("SELECT secret_hash FROM runners WHERE id = ?", second), [(digest,)])
        self.assertEqual(sudo("systemctl", "is-active", NAME).stdout.strip(), "active")

        # An administrator can remove it too. The new secret must reach the service that does the job.
        self.admin("runner", "remove", str(second))
        config = f"{ETC}/runner.toml"
        sudo("sh", "-c", f"echo '# changed' >> {config}", check=True)
        disks = [f"{BASE}/{d}.disk" for d in ("home", "state")]
        saved = sudo("stat", "-c", "%d:%i", *disks, check=True).stdout
        self.assertEqual(runner(*words, "--code", CODE).returncode, 1)
        killed(self, "setup", options, hold="record")
        record = json.loads(sudo("cat", f"{ETC}/setup.json", check=True).stdout)
        self.assertEqual((record["uuid"], record["is_done"]), ("", True))
        said = runner(*words, *code())
        self.assertEqual((said.returncode, self.machines()), (0, [("shed", "approved")]), said.stderr)
        self.assertEqual(sudo("stat", "-c", "%d:%i", *disks, check=True).stdout, saved)
        self.assertIn("# changed", sudo("cat", config, check=True).stdout)
        third, = places()
        self.assertNotIn(third, (first, second))
        self.write(f"{self.PLACE}/ci.yml", self.WORK.encode())
        done = self.until(lambda: self.rows("SELECT id, result FROM jobs WHERE state = 'done'"), "the job did not end", 120)
        self.assertEqual([result for _, result in done], ["success"], Machine.log())
        self.assertIn(b"made on a real runner", self.raw("bob", "GET", f"/api/v1/{actions.ONE}/actions/jobs/{done[0][0]}/logs")[1])
        # A second setup keeps its place, and no new machine joins.
        said = runner(*words)
        self.assertEqual((said.returncode, self.machines()), (0, [("shed", "approved")]), said.stderr)
        # What somebody else put beside ours stays, and removal says so.
        changes = f"/etc/systemd/system/{NAME}.service.d"
        sudo("mkdir", changes)
        # Also with names that setup uses: it was not told about an authority, and does not name files like the other one.
        theirs = (f"{ETC}/notes", f"{ETC}/ca.pem", f"{ETC}/runner.toml.new", f"{changes}/mine.conf")
        for path in theirs:
            sudo("cp", "/dev/null", path)
        said = runner("remove", "--yes")
        self.assertEqual((said.returncode, sorted(left()), self.machines()), (0, sorted([str(ETC), changes]), []), said.stderr)
        self.assertIn("These stay", said.stderr)
        for path in theirs:
            sudo("unlink", path, check=True)
        sudo("rmdir", str(ETC), changes)
        self.assertEqual(left(), [])

    def test_the_server_and_the_machine_disagree(self):
        """Removal takes back a registration even if setup died before recording it."""
        words = ["--server", f"http://{self.server.address}", *Machine.options, "--name", "shed", "--no-wait"]
        killed(self, "setup", [*words, "--code", self.admin("runner", "code").strip()], hold="joined")
        self.assertEqual(self.machines(), [("shed", "approved")])
        said = runner("remove", "--yes")
        self.assertEqual((said.returncode, left(), self.machines()), (0, [], []), said.stderr)


class Before(Machine):
    """What was on the machine before stays as it was, whatever it is."""

    def setUp(self):
        # So that one test that fails does not take the others with it.
        self.clear()

    def there(self):
        """Every kind of thing that setup would make, as somebody else would: how to make it, and how to take it away."""
        def file(path, more="touch -d @1000000000"):
            return f"mkdir -p '{os.path.dirname(path)}' && echo mine > '{path}' && chmod 640 '{path}' && chown 1:1 '{path}' && {more} '{path}'", f"rm '{path}'"
        out = {
            "group": (f"groupadd --system {NAME}", f"groupdel {NAME}"),
            "account": (f"useradd --system --no-create-home {NAME}", f"userdel {NAME}"),
            "subuid": (f"echo {NAME}:400000:65536 >> /etc/subuid", f"sed -i /^{NAME}:400000:65536$/d /etc/subuid"),
            "subgid": (f"echo {NAME}:400000:65536 >> /etc/subgid", f"sed -i /^{NAME}:400000:65536$/d /etc/subgid"),
            "table": (f"nft 'table inet {TABLE} {{ chain mine {{ tcp dport 1 accept; }}; }}'", f"nft delete table inet {TABLE}"),
            "slice": (f"systemd-run --quiet --slice={TABLE}.slice --unit=bs-somebody sleep 600", f"systemctl stop bs-somebody {TABLE}.slice"),
            "settings": (f"mkdir -m 700 {ETC} && echo mine > {ETC}/custom.conf", f"rm -r {ETC}"),
            "empty settings": (f"mkdir -m 700 {ETC}", f"rmdir {ETC}"),
            "a record of something else": (f"mkdir {ETC} && echo '{{\"version\":1}}' > {ETC}/setup.json", f"rm -r {ETC}"),
            "state": (f"mkdir -m 750 {BASE} && chown 1:1 {BASE} && echo mine > {BASE}/home.disk", f"rm -r {BASE}"),
            "a link": (f"ln -s /nowhere {BASE}", f"rm {BASE}"),
            "a name that is only used for a moment": (f"mkdir {ETC}.blood-source-new && echo mine > {ETC}.blood-source-new/x", f"rm -r {ETC}.blood-source-new"),
            "a masked unit": (f"ln -s /dev/null {UNITS[0]}", f"rm {UNITS[0]}"),
            "a unit of this start": file(f"/run/systemd/system/{NAME}.service"),
            "an enabled unit": (f"ln -s /nowhere /etc/systemd/system/multi-user.target.wants/{NAME}.service", f"rm /etc/systemd/system/multi-user.target.wants/{NAME}.service"),
        }
        for name in ("subuid", "subgid", "subuid.lock", "subgid.lock"):
            out[name + " staged"] = file(f"/etc/{name}.blood-source-new")
        for unit in UNITS:
            out[unit] = file(unit)
            make, _ = file(f"{unit}.d/mine.conf")
            out[f"{unit}.d"] = make, f"rm -r '{unit}.d'"
        return out

    def test_setup_and_remove_refuse_it(self):
        before = world()
        for what, (make, away) in self.there().items():
            with self.subTest(what):
                sudo("sh", "-c", make, check=True)
                try:
                    theirs = world()
                    self.assertTrue(theirs != before or what == "slice")
                    for said in (self.set_up(check=False), runner("remove", "--yes")):
                        self.assertEqual(said.returncode, 1, said.stderr)
                        self.assertIn("did not make it", said.stderr)
                        self.assertEqual(world(), theirs)
                    if what == "slice":
                        self.assertEqual(sudo("systemctl", "is-active", "bs-somebody").stdout.strip(), "active")
                finally:
                    sudo("sh", "-c", away, check=True)
                self.assertEqual(world(), before)
        self.assertEqual(self.server.runners, {})

    def test_somebody_was_faster(self):
        """Setup looked, wrote down its plan and was killed. Then somebody else makes each of the things."""
        before = world()
        names = ("group", "account", "subuid", "table", "state", UNITS[0], UNITS[4])
        for what in names:
            make, away = self.there()[what]
            with self.subTest(what):
                Killed.cut(self, "setup", hold="record")
                sudo("sh", "-c", make, check=True)
                try:
                    theirs = [line for line in world() if ETC not in line]
                    said = self.set_up(check=False)
                    self.assertEqual(said.returncode, 1, said.stderr)
                    self.assertIn("did not make", said.stderr)
                    said = runner("remove", "--yes")
                    after = set(world())
                    self.assertEqual([line for line in theirs if line not in after], [], said.stderr)
                finally:
                    sudo("sh", "-c", away, check=True)
                self.clear()
                self.assertEqual(world(), before)

    def test_a_record_that_is_lost(self):
        before = world()
        for how in ("cut short", "gone"):
            with self.subTest(how):
                Killed.cut(self, "setup", hold="enabled")
                record = f"{ETC}/setup.json"
                sudo(*(("truncate", "--size=100", record) if how == "cut short" else ("rm", record)), check=True)
                then = world()
                said = self.set_up(check=False)
                self.assertEqual((said.returncode, world()), (1, then), said.stderr)
                self.assertIn("runner remove", said.stderr)
                # Nothing says whose the ids are, so a person has to.
                said = runner("remove", "--yes")
                self.assertEqual((said.returncode, world()), (1, then), said.stderr)
                self.assertIn("Take these lines out", said.stderr)
                sudo("sed", "--in-place", f"/^{NAME}:/d", "/etc/subuid", "/etc/subgid", check=True)
                said = runner("remove", "--yes")
                self.assertEqual(said.returncode, 1, said.stderr)
                self.assertIn(f"The group {NAME}", said.stderr)
                sudo("groupmod", "--new-name", f"{NAME}-saved", NAME, check=True)
                said = runner("remove", "--yes")
                sudo("groupdel", f"{NAME}-saved", check=True)
                if how == "gone":
                    self.assertEqual((said.returncode, left()), (1, [ETC]), said.stderr)
                    self.assertIn(ETC, said.stderr)
                    sudo("rmdir", ETC, check=True)
                self.assertEqual((left(), world()), ([], before), said.stderr)

    def test_something_else_in_the_place_of_what_setup_made(self):
        """The record says that setup made each of these. Somebody put their own there since."""
        before = world()
        ca = self.directory / "ca.pem"
        ca.write_text("no authority, and nobody looks into it before the first use of https\n")
        Killed.cut(self, "setup", hold="enabled", more=["--ca-file", ca])
        # These names have to stay free after the record is written too.
        link = f"/etc/systemd/system/multi-user.target.wants/{NAME}.service"
        mine = [f"{UNITS[1]}.d", f"/run/systemd/system/{NAME}.service", f"{UNITS[0]}.blood-source-new",
                "/etc/subuid.blood-source-new", "/etc/subgid.lock.blood-source-new"]
        sudo("mv", link, link + ".saved", check=True)
        try:
            sudo("ln", "-s", "/nowhere", link, check=True)
            sudo("mkdir", mine[0], check=True)
            for path in mine[1:]:
                sudo("cp", "/etc/group", path, check=True)
            then = world()
            said = self.set_up(check=False)
            self.assertEqual((said.returncode, world()), (1, then), said.stderr)
            for path in [link, *mine]:
                self.assertIn(path, said.stderr)
            said = runner("remove", "--yes")
            self.assertEqual((said.returncode, world()), (1, then), said.stderr)
        finally:
            sudo("rm", "-rf", *mine, link, check=True)
            sudo("mv", link + ".saved", link, check=True)
        files = [*UNITS, f"{ETC}/containers.conf", f"{ETC}/secret", f"{ETC}/ca.pem"]
        theirs = "[Unit]\nDescription=mine\n"

        def replace(path):
            sudo("mv", path, "/root/bs-runner-aside", check=True)
            subprocess.run(["sudo", "-n", "tee", path], input=theirs, text=True, check=True, stdout=subprocess.DEVNULL)
            sudo("chmod", "604", path, check=True)

        look = lambda path: (sudo("cat", path).stdout, sudo("stat", "--format=%a %u %g", path).stdout.strip())
        for path in files:
            with self.subTest(path):
                replace(path)
                then = world()
                said = self.set_up(*(["--ca-file", str(ca)] if path.endswith("ca.pem") else []), check=False)
                self.assertEqual((said.returncode, world()), (1, then), said.stderr)
                self.assertIn(path, said.stderr)
                sudo("mv", "/root/bs-runner-aside", path, check=True)
        # A link is no file of setup either, wherever it leads.
        sudo("mv", BASE, f"{BASE}-aside", check=True)
        sudo("ln", "-s", f"{BASE}-aside", BASE, check=True)
        self.assertEqual(self.set_up(check=False).returncode, 1)
        sudo("rm", BASE, check=True)
        sudo("mv", f"{BASE}-aside", BASE, check=True)
        # What is only damaged can be deleted, as the answer says, and comes back.
        sudo("rm", UNITS[0], f"{ETC}/containers.conf", check=True)
        Killed.cut(self, "setup", hold="enabled")
        self.assertIn("Written by", sudo("head", "-n1", UNITS[0], check=True).stdout)
        # Removal leaves what somebody else made, without a unit for a disk that is still mounted: that would be too late.
        disk = UNITS[4]
        replace(disk)
        then = world()
        said = runner("remove", "--yes")
        self.assertEqual((said.returncode, world()), (1, then), said.stderr)
        self.assertIn("Nothing was removed", said.stderr)
        sudo("mv", "/root/bs-runner-aside", disk, check=True)
        changed = [p for p in files if not p.endswith(".mount")]
        for path in changed:
            replace(path)
        sudo("rm", "/root/bs-runner-aside", check=True)
        said = runner("remove", "--yes")
        self.assertEqual(said.returncode, 0, said.stderr)
        self.assertIn("These stay", said.stderr)
        for path in changed:
            self.assertEqual(look(path), (theirs, "604 0 0"), path)
        link = f"/etc/systemd/system/multi-user.target.wants/{NAME}.service"
        self.assertEqual(sorted(left()), sorted([ETC, link, *(p for p in changed if not p.startswith(ETC))]))
        self.assertIn(link, said.stderr)
        sudo("rm", link, *changed, check=True)
        sudo("rmdir", ETC, check=True)
        self.assertEqual(world(), before)

    def test_another_directory_in_the_place_of_the_runners(self):
        before = world()
        Killed.cut(self, "setup", hold=f"noted directory {BASE}")
        sudo("rm", "-r", BASE, check=True)
        sudo("sh", "-c", f"mkdir -p {BASE}/home {BASE}/program && echo mine > {BASE}/home/file && echo mine > {BASE}/home.disk", check=True)
        then = world()
        said = self.set_up(check=False)
        self.assertEqual((said.returncode, world()), (1, then), said.stderr)
        self.assertIn(BASE, said.stderr)
        said = runner("remove", "--yes")
        self.assertEqual((said.returncode, left()), (0, [BASE]), said.stderr)
        self.assertEqual([line for line in then if f"{BASE}/" in line], [line for line in world() if f"{BASE}/" in line])
        sudo("rm", "-r", BASE, check=True)
        self.assertEqual(world(), before)

    def test_ids_that_somebody_added_later(self):
        Killed.cut(self, "setup", hold="enabled")
        sudo("sh", "-c", f"echo {NAME}:3000000:5 >> /etc/subuid", check=True)
        then = world()
        said = runner("remove", "--yes")
        self.assertEqual((said.returncode, world()), (1, then), said.stderr)
        self.assertIn(f"{NAME}:3000000:5", said.stderr)
        sudo("sed", "--in-place", f"/^{NAME}:3000000:5$/d", "/etc/subuid", check=True)
        self.clear()
        self.assertEqual(left(), [])

    def version_one(self):
        """Install the files from 8644cf1c. Only the server address, name, hash and registration depend on this run."""
        fixture = Path(__file__).with_name("v1")
        state = f"{BASE}/state"
        store = f"{BASE}/home/.local/share/containers/storage"
        disk = f"{state}.disk"
        mount = Path(UNITS[5]).name
        # Keep the real account, mounts, registration and Podman database of this machine. Stop their writers first.
        sudo("systemctl", "stop", NAME, f"{NAME}-jobs", check=True)
        sudo("systemctl", "stop", f"{NAME}-fence", f"{TABLE}.slice", check=True)
        sudo("rm", f"{BASE}/made-by-blood-source-runner-setup", UNITS[2], check=True)
        sudo("usermod", "--comment", "", NAME, check=True)
        for path, name in zip((*UNITS[:2], *UNITS[3:], f"{ETC}/containers.conf"),
                              ("runner.service", "jobs.service", "runner.slice", "home.mount", "state.mount", "containers.conf"), strict=True):
            sudo("install", "-m644", fixture / name, path, check=True)
        sudo("systemctl", "daemon-reload", check=True)

        def write(name, text):
            command(["sudo", "-n", "tee", f"{ETC}/{name}"], input=text, text=True, check=True, stdout=subprocess.DEVNULL)

        settings = (fixture / "runner.toml").read_text().replace("SERVER", self.server.url)
        write("runner.toml", settings)
        registration, = self.server.runners.values()
        record = (fixture / "setup.json").read_text().replace("SERVER", self.server.url).replace("UUID", registration["uuid"])
        write("setup.json", record.replace("HASH", hashlib.sha256(settings.encode()).hexdigest()))

        # Version 1 had no reserve. Podman's records were files on home, and state was a sparse 1536 MiB disk.
        for name in ("db.sql", "overlay-containers"):
            path = f"{store}/{name}"
            sudo("unlink", path, check=True)
            sudo("mv", f"{state}/runner/podman/{name}", path, check=True)
            self.assertNotEqual(sudo("test", "-L", path).returncode, 0)
        sudo("rmdir", f"{state}/runner/podman", check=True)
        sudo("rm", "-f", f"{BASE}/home/runner/reserve", check=True)
        sudo("mv", f"{state}/runner", f"{BASE}/runner", check=True)
        sudo("systemctl", "stop", mount, check=True)
        sudo("truncate", "--size=0", disk, check=True)
        sudo("truncate", "--size=1536M", disk, check=True)
        uid, gid = (sudo("id", flag, NAME, check=True).stdout.strip() for flag in ("-u", "-g"))
        sudo("mkfs.ext4", "-q", "-m", "0", "-E", f"root_owner={uid}:{gid}", disk, check=True)
        sudo("systemctl", "start", mount, check=True)
        sudo("chown", f"{NAME}:{NAME}", f"{BASE}/home", check=True)
        sudo("chmod", "700", state, f"{BASE}/home", check=True)
        sudo("mv", f"{BASE}/runner", state, check=True)
        for name in ("boot", "check.json"):
            sudo("mv", f"{state}/runner/{name}", state, check=True)
        sudo("install", "-d", "-m700", "-o", NAME, "-g", NAME, f"{state}/run", f"{state}/shm", check=True)
        self.assertLess(int(sudo("stat", "-c%b", disk, check=True).stdout) * 512, 1536 << 20)
        sudo("nft", f"delete table inet {TABLE}; table inet {TABLE} {{ chain fence {{ }}; }}", check=True)
        sudo("systemctl", "start", f"{NAME}-jobs", check=True)
        sudo("chown", f"{NAME}:{NAME}", f"{GROUP}/cgroup.procs", check=True)
        sudo("chmod", "644", f"{GROUP}/cgroup.procs", check=True)

    def test_an_installation_of_an_older_version(self):
        before = world()
        self.set_up("--name", "shed")
        def job():
            done = self.job("echo working", labels=["ubuntu-latest"], body={"container": IMAGE})
            self.assertEqual(done.end["result"], "success", done.text())
            # Podman can move its records only at a start with no jobs left.
            self.until(lambda: sudo("test", "!", "-e", f"{BASE}/state/runner/jobs/{done.id}").returncode == 0)

        job()
        secret = sudo("sha256sum", f"{ETC}/secret", check=True).stdout
        self.version_one()
        self.assertIn("need setup", runner("check").stderr)
        # Even a link to the original directory is refused. No unit may bind it on a restart.
        paths = [f"{BASE}/{name}" for name in ("home/tmp", "state/shm", "state/run", "state/runner")]
        for path in paths:
            sudo("-u", NAME, "mv", path, path + ".saved", check=True)
            sudo("-u", NAME, "ln", "-s", path + ".saved", path, check=True)
        killed(self, "setup", self.setup_options([], code=False), hold=f"mounted {BASE}/home")
        refused = self.set_up(code=False, check=False)
        self.assertEqual(refused.returncode, 1, refused.stderr)
        self.assertIn(paths[0], refused.stderr)
        self.assertNotEqual(sudo("systemctl", "start", NAME).returncode, 0)
        self.assertNotEqual(sudo("systemctl", "is-active", NAME).returncode, 0)
        for path in paths:
            self.assertEqual(sudo("readlink", path, check=True).stdout.strip(), path + ".saved")
            sudo("unlink", path, check=True)
            sudo("mv", path + ".saved", path, check=True)
        killed(self, "setup", self.setup_options([], code=False), hold="moved the boot mark")
        said = self.set_up(code=False)
        self.assertIn("already", said.stderr)
        self.assertIn("one with 1.5 GiB for logs", said.stderr)
        self.check_directories()
        self.assertEqual((sudo("sha256sum", f"{ETC}/secret").stdout, len(self.server.runners)), (secret, 1))
        self.assertTrue(json.loads(runner("check", "--json").stdout)["good"])
        self.assertIn("made by blood-source", sudo("nft", "list", "table", "inet", TABLE).stdout.lower())
        self.assertIn('log = "256m"', sudo("cat", f"{ETC}/runner.toml", check=True).stdout)
        self.assertEqual(json.loads(sudo("cat", f"{ETC}/setup.json", check=True).stdout)["version"], 2)
        self.assertEqual(sudo("stat", "-c%U %G %a", f"{GROUP}/cgroup.procs", check=True).stdout.strip(), f"root {NAME} 620")
        self.assertGreaterEqual(int(sudo("stat", "-c%b", f"{BASE}/state.disk", check=True).stdout) * 512, 1536 << 20)
        job()
        self.check_podman_records()
        # Removal also understands version 1 without an upgrade first.
        self.version_one()
        said = runner("remove", "--yes")
        self.assertEqual((said.returncode, left(), self.server.runners), (0, [], {}), said.stderr)
        self.assertEqual(world(), before)


class Killed(Machine):
    """Interrupt every change, including those that are shorter than starting sudo. The program counts its steps, so that no list
    here can be incomplete."""

    def cut(self, command, step=0, hold="", full="", more=()):
        """As [[killed]], with the usual options."""
        options = self.setup_options(more) if command == "setup" else []
        return killed(self, command, options, step, hold, full)

    def test_setup_and_then_remove(self):
        before = world()
        step = 1
        while self.cut("setup", step):
            said = runner("remove", "--yes")
            self.assertEqual((said.returncode, left(), self.server.runners), (0, [], {}), f"after step {step}\n{said.stderr}")
            self.assertEqual(world(), before, f"after step {step}")
            step += 1
        self.assertGreater(step, 30)
        self.clear()

    def test_setup_and_then_setup_again(self):
        """Each one goes on from where the last one was killed."""
        before = world()
        step = 1
        while self.cut("setup", step):
            step += 1
        # What is done already has no steps any more.
        self.assertGreater(step, 20)
        self.assertEqual(json.loads(runner("check", "--json").stdout)["good"], True)
        self.assertEqual(len(self.server.runners), 1)

        # Replacing settings on this installation, and taking its locks during removal.
        path = f"{ETC}/runner.toml"
        read = lambda: (sudo("cat", path).stdout, sudo("stat", "--format=%a %U %G", path).stdout.strip())
        whole = read()
        self.assertIn('memory = "1024m"', whole[0])
        for how in ({"hold": "hash of the settings"}, {"full": "hash of the settings"}):
            with self.subTest(how):
                self.cut("setup", more=["--memory", "1g"], **how)
                self.assertEqual(read(), whole)
        # It knows both as its own, so the next one goes on.
        self.cut("setup", hold=f"made file {path}", more=["--memory", "1g"])
        now = read()
        self.assertEqual((now[1], 'memory = "512m"' in now[0]), (whole[1], True), now)
        self.set_up("--memory", "3g")
        self.assertIn('memory = "1536m"', read()[0])

        # Neither setup nor usermod can take over an empty lock.
        locks = [f"/etc/{f}.lock" for f in ("subuid", "subgid")]
        for how in ({"hold": "staged lock of /etc/subuid"}, {"full": "disks removed"}):
            self.cut("remove", **how)
            self.assertEqual([p for p in locks if os.path.lexists(p)], [])
        said = runner("remove", "--yes")
        self.assertEqual((said.returncode, left(), world(), self.server.runners), (0, [], before, {}), said.stderr)

    def test_remove_and_then_setup_again(self):
        before = world()
        step = 1
        self.cut("setup", hold="enabled")
        while self.cut("remove", step):
            self.cut("setup", hold="enabled")
            step += 1
        self.assertGreater(step, 25)
        self.assertEqual((left(), world()), ([], before))

    def test_remove_and_then_remove_again(self):
        """Of one that works, with a job. Each one goes on from where the last one was killed."""
        before = world()
        self.set_up()
        step = 1
        while self.cut("remove", step):
            step += 1
        self.assertGreater(step, 8)
        self.assertEqual((left(), world(), self.server.runners), ([], before, {}))


def main():
    global BINARY
    words = sys.argv[1:]
    if words and os.path.isfile(words[0]):
        BINARY = Path(words.pop(0)).resolve()
    accounts.BINARY = BINARY
    loader = unittest.TestLoader()
    every = [t for c in (Words, Tailnet, Installed, SecondMachine, Approval, RealServer, Before, Killed) for t in loader.loadTestsFromTestCase(c)]
    chosen = [t for t in every if not words or any(w in t.id() for w in words)]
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
