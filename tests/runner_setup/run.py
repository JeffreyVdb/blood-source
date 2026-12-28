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
CUSTOM_BASES = set()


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


def mount_unit(path):
    return command(["systemd-escape", "--path", "--suffix=mount", str(path)], capture_output=True, text=True, check=True).stdout.strip()


def custom_bases():
    bases = set(CUSTOM_BASES)
    if CHANGES and os.path.lexists(f"{ETC}/setup.json"):
        said = sudo("cat", f"{ETC}/setup.json")
        if said.returncode == 0:
            with contextlib.suppress(ValueError, TypeError):
                data_dir = json.loads(said.stdout).get("data_dir") or ""
                if data_dir and data_dir != BASE:
                    bases.add(data_dir)
    return sorted(bases)


def left():
    """Everything on this machine with our name, including custom data directories."""
    bases = custom_bases()
    mounts = Path("/proc/mounts").read_text().splitlines()
    loops = sudo("losetup", "--all").stdout.splitlines()
    units = list(Path("/etc/systemd/system").rglob("*"))
    custom_units = set()
    if bases and shutil.which("systemd-escape"):
        for base in bases:
            for sub in ("home", "state"):
                custom_units.add(mount_unit(f"{base}/{sub}"))
    out = [line for f in ("/etc/passwd", "/etc/group", "/etc/subuid", "/etc/subgid") for line in Path(f).read_text().splitlines() if NAME in line]
    out += [line for line in mounts if NAME in line or any(base in line for base in bases)]
    out += [p for p in (BASE, ETC, GROUP, *bases) if os.path.lexists(p)]
    out += [str(p) for p in units if NAME in p.name.replace("\\x2d", "-") or TABLE in p.name or p.name in custom_units]
    out += [line for line in sudo("nft", "list", "tables").stdout.splitlines() if TABLE in line]
    out += [line for line in loops if NAME in line or any(base in line for base in bases)]
    out += [line for line in command(["ps", "-eo", "user:32,args"], capture_output=True, text=True).stdout.splitlines() if line.startswith(NAME)]
    return out


class Server(FakeServer):
    """Also knows how machines join, and gives jobs to those that are approved."""

    def __init__(self, *more):
        self.runners = {}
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
        setup_help = self.ask("setup", "--help").stdout
        for word in ("setup", "check", "remove", "run"):
            self.assertRegex(said, rf"\n  {word}\b")
        self.assertIn("--data-dir", setup_help)
        for word in ("probe", "fence", "as-name"):
            self.assertNotIn(word, said + setup_help)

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
    def set_up(cls, *more, code=True, check=True):
        usual = [word for i in range(0, len(cls.options), 2) if cls.options[i] not in more for word in cls.options[i:i + 2]]
        words = ["setup", "--server", cls.server.url, *usual, *(["--code", CODE] if code else []), "--yes", "--no-wait", *more]
        return runner(*words, check=check)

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

    def test_f_the_rules_go_away_while_a_job_runs(self):
        a = f"http://{own_addresses()[0]}:{self.listener.port}/"
        attempt = f"wget -q -T1 -O /dev/null {a} 2>/dev/null || true"
        with self.running(f"while [ -e /workspace/wait ]; do {attempt}; sleep 0.2; done; {attempt}") as job:
            before = sudo("systemctl", "show", "--property=MainPID", NAME).stdout
            # As when somebody loads the firewall of the machine again.
            sudo("nft", "delete", "table", "inet", TABLE, check=True)
            self.assertTrue(self.until(lambda: sudo("nft", "list", "table", "inet", TABLE).returncode == 0), self.log())
            self.assertTrue(self.until(lambda: sudo("systemctl", "is-active", NAME).stdout.strip() == "active", 60), self.log())
            self.assertNotEqual(sudo("systemctl", "show", "--property=MainPID", NAME).stdout, before)
            self.listener.heard.clear()
            self.release(job)
        self.assertEqual((job.end["result"], job.starts), ("success", 1), job.text())
        self.assertEqual(self.listener.heard, [])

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

    def test_h_setup_again_repairs(self):
        sudo("nft", "delete", "table", "inet", TABLE)
        sudo("rm", f"/etc/systemd/system/{NAME}-jobs.service", f"{ETC}/containers.conf")
        said = self.set_up("--memory", "3g", code=False)
        self.assertIn("already", said.stderr)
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
            sudo("systemctl", "stop", NAME, check=True)
            try:
                sudo("nft", "delete", "table", "inet", TABLE, check=True)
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
        words = ["setup", "--server", f"http://{self.server.address}", *Machine.options, "--name", "shed", "--yes", "--no-wait"]
        said = runner(*words, "--code", self.admin("runner", "code").strip())
        self.assertEqual(said.returncode, 0, said.stderr)
        self.assertEqual(self.machines(), [("shed", "approved")])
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


class Killed(Machine):
    """Interrupt each change at a known point, including changes shorter than starting sudo."""

    SETUP = ("directory", "account", "ids", "disk", "program", "configuration", "units", "checks", "join", "start")
    REMOVE = ("service", "units", "rules", "disk", "account", "configuration")

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.program = helper("test_server")

    def cut(self, command, step):
        where = f"{command} {step}"
        options = ["--server", self.server.url, *self.options, "--code", CODE, "--no-wait"] if command == "setup" else []
        said = sudo("env", f"BS_TEST_HOLD={where}", self.program, "runner", command, *options, "--yes", "--as-name", NAME)
        self.assertIn(f"Reached: {where}", said.stderr.splitlines(), said.stderr)
        self.assertEqual(said.returncode, -signal.SIGKILL, said.stderr)

    def test_setup_and_then_remove(self):
        for step in self.SETUP:
            self.cut("setup", step)
            said = runner("remove", "--yes")
            self.assertEqual((said.returncode, left(), self.server.runners), (0, [], {}), f"after {step}\n{said.stderr}")

    def test_setup_and_then_setup_again(self):
        for step in self.SETUP:
            self.cut("setup", step)
        self.set_up()
        self.assertEqual(json.loads(runner("check", "--json").stdout)["good"], True)

    def test_remove_and_then_remove_again(self):
        """Resume from each interruption, then start again with the first half uninterrupted."""
        for steps in (self.REMOVE, self.REMOVE[3:]):
            self.set_up()
            for step in steps:
                self.cut("remove", step)
            said = runner("remove", "--yes")
            self.assertEqual((said.returncode, left(), self.server.runners), (0, [], {}), said.stderr)


class AllResources(Machine):
    """Using the whole machine with --memory all --cpus all, then switching back to bounded limits."""

    def test_unlimited_then_bounded(self):
        self.set_up("--memory", "all", "--cpus", "all", "--jobs", "2")
        mark = json.loads(sudo("cat", f"{ETC}/setup.json", check=True).stdout)
        self.assertIs(mark.get("memory_all"), True, mark)
        self.assertIs(mark.get("processors_all"), True, mark)
        slice_text = sudo("cat", f"/etc/systemd/system/{TABLE}.slice", check=True).stdout
        self.assertRegex(slice_text, r"(?m)^MemoryMax=infinity$")
        self.assertNotIn("CPUQuota=", slice_text)
        config_text = sudo("cat", f"{ETC}/runner.toml", check=True).stdout
        self.assertRegex(config_text, r'(?m)^memory\s*=\s*"all"$')
        self.assertRegex(config_text, r'(?m)^processors\s*=\s*"all"$')
        said = runner("check", "--json")
        found = json.loads(said.stdout)
        self.assertEqual((said.returncode, found["good"]), (0, True), said.stdout)
        self.assertEqual(Path(f"{GROUP}/memory.max").read_text().strip(), "max")
        self.assertTrue(Path(f"{GROUP}/cpu.max").read_text().strip().startswith("max"), Path(f"{GROUP}/cpu.max").read_text())
        self.use_small_image()
        job = self.job("echo unlimited")
        self.assertEqual(job.end["result"], "success", job.text())
        self.assertRegex(job.text(), r"(?m)^unlimited$")
        # Switching back to bounded limits updates the slice while preserving runner.toml edits.
        self.set_up("--memory", "2g", "--cpus", "1", code=False)
        mark = json.loads(sudo("cat", f"{ETC}/setup.json", check=True).stdout)
        self.assertFalse(mark.get("memory_all"), mark)
        self.assertFalse(mark.get("processors_all"), mark)
        self.assertEqual((mark.get("memory"), mark.get("processors")), (2 << 30, 1000), mark)
        slice_text = sudo("cat", f"/etc/systemd/system/{TABLE}.slice", check=True).stdout
        self.assertRegex(slice_text, rf"(?m)^MemoryMax={2 << 30}$")
        self.assertRegex(slice_text, r"(?m)^CPUQuota=100%$")
        self.assertEqual(Path(f"{GROUP}/memory.max").read_text().strip(), str(2 << 30))
        self.assertFalse(Path(f"{GROUP}/cpu.max").read_text().strip().startswith("max"), Path(f"{GROUP}/cpu.max").read_text())
        said = runner("check", "--json")
        found = json.loads(said.stdout)
        self.assertEqual((said.returncode, found["good"]), (0, True), said.stdout)
        self.assertIn(IMAGE, sudo("cat", f"{ETC}/runner.toml", check=True).stdout)
        self.assertEqual(self.job("echo bounded").end["result"], "success")
        # Switching back to unlimited clears the live cgroup limits again.
        self.set_up("--memory", "all", "--cpus", "all", code=False)
        mark = json.loads(sudo("cat", f"{ETC}/setup.json", check=True).stdout)
        self.assertIs(mark.get("memory_all"), True, mark)
        self.assertIs(mark.get("processors_all"), True, mark)
        slice_text = sudo("cat", f"/etc/systemd/system/{TABLE}.slice", check=True).stdout
        self.assertRegex(slice_text, r"(?m)^MemoryMax=infinity$")
        self.assertNotIn("CPUQuota=", slice_text)
        self.assertEqual(Path(f"{GROUP}/memory.max").read_text().strip(), "max")
        self.assertTrue(Path(f"{GROUP}/cpu.max").read_text().strip().startswith("max"), Path(f"{GROUP}/cpu.max").read_text())
        said = runner("check", "--json")
        found = json.loads(said.stdout)
        self.assertEqual((said.returncode, found["good"]), (0, True), said.stdout)


class CustomDataDir(Machine):
    """Installing runner disks, root and program under a custom --data-dir, and rejecting bad paths."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.custom_parent = None
        cls.custom_dir = None
        if not CHANGES:
            return
        made = sudo("mktemp", "-d", "/var/lib/bs-runner-test-dir-XXXXXX", check=True).stdout.strip()
        cls.custom_parent = Path(made)
        sudo("chmod", "0755", str(cls.custom_parent), check=True)
        cls.custom_dir = cls.custom_parent / "bs-runner-custom"
        CUSTOM_BASES.add(str(cls.custom_dir))
        cls.addClassCleanup(cls.cleanup_custom)

    @classmethod
    def cleanup_custom(cls):
        """Force-unmount and clean any custom data directory even when a test failed early."""
        reload_systemd = False
        remove_error = None
        try:
            if left():
                said = runner("remove", "--yes")
                if said.returncode:
                    remove_error = said.stderr
            if cls.custom_dir is not None and shutil.which("systemd-escape"):
                for sub in ("home", "state"):
                    target = cls.custom_dir / sub
                    unit = mount_unit(target)
                    unit_file = Path("/etc/systemd/system") / unit
                    wants_link = Path("/etc/systemd/system/multi-user.target.wants") / unit
                    if unit_file.exists() or os.path.lexists(wants_link):
                        sudo("systemctl", "disable", "--now", unit)
                        sudo("rm", "-f", str(unit_file), str(wants_link))
                        reload_systemd = True
                    if any(str(target) in line for line in Path("/proc/mounts").read_text().splitlines()):
                        sudo("umount", str(target))
            if cls.custom_dir is not None and os.path.lexists(cls.custom_dir):
                sudo("rm", "-rf", "--one-file-system", str(cls.custom_dir))
            if reload_systemd:
                sudo("systemctl", "daemon-reload")
        finally:
            if cls.custom_dir is not None:
                CUSTOM_BASES.discard(str(cls.custom_dir))
            if cls.custom_parent is not None and os.path.lexists(cls.custom_parent):
                sudo("rm", "-rf", "--one-file-system", str(cls.custom_parent))
        if remove_error:
            raise AssertionError(remove_error)

    def test_a_bad_data_dir(self):
        symlink_parent = self.custom_parent / "symlink-parent"
        sudo("ln", "-sfn", "/var/lib", str(symlink_parent), check=True)
        self.addCleanup(sudo, "rm", "-f", str(symlink_parent))
        existing = self.custom_parent / "existing-dir"
        sentinel = existing / "keep-me"
        sudo("install", "-d", "-m", "755", "-o", "0", "-g", "0", str(existing), check=True)
        command(["sudo", "-n", "tee", str(sentinel)], input="keep\n", text=True, check=True, stdout=subprocess.DEVNULL)
        self.addCleanup(sudo, "rm", "-rf", str(existing))
        cases = [
            ("/etc/runner", 2, r"--data-dir"),
            ("/home/runner", 2, r"--data-dir"),
            ("/tmp/runner", 2, r"--data-dir"),
            ("/", 2, r"--data-dir"),
            ("data/runner", 2, r"--data-dir"),
            ("/nonexistent-parent-bs-test/runner", 2, r"--data-dir.*does not exist"),
            (str(symlink_parent / "runner"), 2, r"--data-dir.*symbolic link"),
            (str(existing), 1, r"did not make it"),
        ]
        for bad, code, pattern in cases:
            said = runner("setup", "--server", self.server.url, "--disk", "3g", "--data-dir", bad, "--yes", "--no-wait")
            self.assertEqual(said.returncode, code, f"{bad}: {said.stderr}")
            self.assertRegex(said.stderr, pattern, f"{bad}: {said.stderr}")
        self.assertEqual(sudo("cat", str(sentinel), check=True).stdout.strip(), "keep")
        self.assertEqual(left(), [])

    def test_b_custom_data_dir(self):
        self.set_up("--data-dir", str(self.custom_dir))
        mark = json.loads(sudo("cat", f"{ETC}/setup.json", check=True).stdout)
        self.assertEqual(mark.get("data_dir"), str(self.custom_dir), mark)
        for rel in ("home.disk", "state.disk", "root", "program/blood-source", ".blood-source-runner"):
            self.assertEqual(sudo("test", "-e", str(self.custom_dir / rel)).returncode, 0, rel)
        owner_mark = self.custom_dir / ".blood-source-runner"
        self.assertEqual(sudo("stat", "--format=%a %U %G", str(owner_mark), check=True).stdout.strip(), "600 root root")
        self.assertEqual(sudo("cat", str(owner_mark), check=True).stdout, f"{NAME}\n")
        self.assertFalse(os.path.lexists(BASE))
        mounts = Path("/proc/mounts").read_text().splitlines()
        for sub in ("home", "state"):
            target = str(self.custom_dir / sub)
            unit = mount_unit(target)
            self.assertTrue(Path("/etc/systemd/system", unit).exists(), unit)
            self.assertEqual(sudo("systemctl", "is-active", unit).stdout.strip(), "active", unit)
            self.assertTrue(any(line.split(" ")[1] == target for line in mounts), target)
        self.assertIn(str(self.custom_dir), sudo("cat", f"{ETC}/runner.toml", check=True).stdout)
        said = runner("check", "--json")
        found = json.loads(said.stdout)
        self.assertEqual((said.returncode, found["good"]), (0, True), said.stdout)
        other = str(self.custom_parent / "other-dir")
        said = runner("setup", "--server", self.server.url, "--data-dir", other, "--yes", "--no-wait")
        self.assertEqual(said.returncode, 2, said.stderr)
        self.assertRegex(said.stderr, r"data-dir|remove")
        self.assertFalse(os.path.lexists(other))
        self.assertEqual(sudo("test", "-e", str(self.custom_dir / "home.disk")).returncode, 0)
        runner("remove", "--yes", check=True)
        self.assertFalse(os.path.lexists(self.custom_dir))
        self.assertTrue(self.custom_parent.is_dir())
        self.assertEqual((left(), self.server.runners), ([], {}))


def main():
    global BINARY
    words = sys.argv[1:]
    if words and os.path.isfile(words[0]):
        BINARY = Path(words.pop(0)).resolve()
    accounts.BINARY = BINARY
    loader = unittest.TestLoader()
    every = [t for c in (Words, Tailnet, Installed, SecondMachine, Approval, RealServer, Killed, AllResources, CustomDataDir) for t in loader.loadTestsFromTestCase(c)]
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
