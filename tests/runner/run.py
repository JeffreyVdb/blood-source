#!/usr/bin/env python3
"""The runner with real containers, against tests/runner/fake_server.py.

    tests/runner/run.py [binary] [name...]    the tests whose name contains one of the names

It needs rootless Podman 4.9 or newer. Without it the suite is skipped and says so, or fails if PODMAN=required. It uses
an isolated store in build/runner-store. Populate it with scripts/prepare-runner.
Python's standard library only.
"""

import concurrent.futures
import fcntl
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(1, str(Path(__file__).resolve().parents[1]))
import waiting  # noqa: E402
from fake_server import FORWARD, SECRET, FakeServer, bridge  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
BINARY = ROOT / "build" / "blood-source"
PODMAN = shutil.which("podman") or ""
NODE_IMAGE = "docker.io/library/node:24-bookworm"
SMALL_IMAGE = "docker.io/library/alpine:3.22"
# Of 2026-12-28, for all architectures.
DIGESTS = {
    NODE_IMAGE: "sha256:94e2ee3f505eff24c7ce2b866a6df9285f9652c42c9beefd1070ec3effc13e1f",
    SMALL_IMAGE: "sha256:49340b346798875b5592e5d420241f2f9cfba5f47e62ebb1446a1b34734e898f",
}
# The real ones, by the hash of the commit, which Git checks: v6.1.0, v7.0.1, v7.0.2 and v8.0.2.
ACTIONS = {
    "cache": "55cc8345863c7cc4c66a329aec7e433d2d1c52a9",
    "checkout": "3d3c42e5aac5ba805825da76410c181273ba90b1",
    "upload-artifact": "cf430e030ddbb5b0abf93d22962f4752f3646cd9",
    "download-artifact": "9000827ccba6bdab643e8b6fd33ac0654aef8333",
}
# Kept between runs if somebody names a place, because fetching images takes longest.
STORE = os.environ.get("RUNNER_TEST_STORE", ROOT / "build/runner-store")
WORLD = None


def storage():
    out = [f"--root={WORLD.store / 'images'}", f"--runroot={WORLD.runroot}"]
    return out + ["--cgroup-manager=cgroupfs"] if WORLD.cgroupfs else out


def podman(*words, check=True, text=None):
    done = subprocess.run([PODMAN, *storage(), *words], capture_output=True, text=True, input=text)
    if check and done.returncode:
        raise AssertionError(f"podman {' '.join(words)}: {done.stderr}")
    return done.stdout.strip()


class World:
    """The storage for all tests, with the images they use."""

    def __init__(self):
        self.temporary = Path(tempfile.mkdtemp(prefix="bs-runner."))
        self.store = Path(STORE) if STORE else self.temporary / "store"
        self.store.mkdir(exist_ok=True)
        # The end removes every container in it, also those of somebody who uses the same one.
        self.lock = open(self.store / "lock", "a")
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            shutil.rmtree(self.temporary)
            sys.exit(f"{self.store} is in use by another run")
        # Podman 4 limits the run root to 50 bytes. Its database remembers that path
        # across preparation and both suites, even though its contents are temporary.
        key = hashlib.sha256(os.fsencode(self.store.resolve())).hexdigest()[:20]
        self.runroot = Path(f"/tmp/bs-pod-{os.getuid()}-{key}")
        if len(os.fsencode(self.runroot)) > 50:
            sys.exit(f"Podman needs a run root of at most 50 bytes: {self.runroot}")
        self.runroot.mkdir(mode=0o700, exist_ok=True)
        info = self.runroot.lstat()
        if info.st_uid != os.getuid() or info.st_mode & 0o077 or self.runroot.is_symlink() or not self.runroot.is_dir():
            sys.exit(f"Expected a private Podman directory at {self.runroot}")
        self.lock.truncate(0)
        if suite := os.environ.get("BLOOD_SOURCE_SUITE"):
            self.lock.write(Path(suite).name)
            self.lock.flush()
            (Path(suite) / "store").symlink_to(self.store.resolve())
            (Path(suite) / "runroot").symlink_to(self.runroot)
        self.cgroupfs = False
        self.missing = []

    def prepare(self, fetch=False):
        said = json.loads(podman("info", "--format=json"))
        self.version = said["version"]["Version"]
        self.missing = [c for c in ("cpu", "memory", "pids") if c not in said["host"]["cgroupControllers"]]
        for image in (SMALL_IMAGE, NODE_IMAGE):
            exact = f"{image.rsplit(':', 1)[0]}@{DIGESTS[image]}"
            if subprocess.run([PODMAN, *storage(), "image", "exists", exact]).returncode:
                if not fetch:
                    sys.exit(f"Missing {exact}. Run scripts/prepare-runner.")
                subprocess.run([ROOT / "scripts/pull-test-image", exact, *storage()], check=True)
            podman("tag", exact, image)
            podman("tag", exact, "localhost/test-" + image.split("/")[-1].split(":")[0])
        # What Podman says it can do is not always what then happens.
        if not self.missing and podman("run", "--rm", "--memory=100m", "--entrypoint=cat", SMALL_IMAGE, "/sys/fs/cgroup/memory.max", check=False) != "104857600":
            self.missing = ["everything"]

        self.actions = self.store / "actions"
        for name, commit in ACTIONS.items():
            place = self.actions / name
            if subprocess.run(["git", "-C", str(place), "cat-file", "-e", commit + "^{tree}"], capture_output=True).returncode:
                if not fetch:
                    sys.exit(f"Missing {name} at {commit}. Run scripts/prepare-runner.")
                subprocess.run(["git", "init", "--quiet", "--bare", str(place)], check=True)
                for attempt in range(4):
                    done = subprocess.run(["git", "-C", str(place), "fetch", "--quiet", "--depth=1", f"https://github.com/actions/{name}", commit])
                    if not done.returncode:
                        break
                done.check_returncode()

    def end(self):
        podman("rm", "--all", "--force", "--time=0", check=False)
        subprocess.run([PODMAN, *storage(), "unshare", "rm", "-rf", str(self.temporary)], capture_output=True)
        shutil.rmtree(self.temporary, ignore_errors=True)
        shutil.rmtree(self.runroot)


def step(run, **more):
    return dict({"run": run}, **more)


def given(steps, labels=("small",), **more):
    """What the server says about a job."""
    body = dict({"runs-on": list(labels), "steps": steps}, **more.pop("body", {}))
    github = {
        "repository": "erin/orchard", "repository_owner": "erin", "ref": "refs/heads/main", "ref_name": "main", "ref_type": "branch", "sha": "a" * 40,
        "event_name": "push", "run_id": "7", "run_number": "3", "run_attempt": "1", "actor": "erin", "job": "build", "workflow": "CI",
        "server_url": more.pop("server_url", "http://127.0.0.1:1"), "api_url": "http://127.0.0.1:1/api/v1", "event": {"head_commit": {"message": "Prune the trees"}},
    }
    github.update(more.pop("github", {}))
    return dict({
        "name": "build", "key": "build", "labels": list(labels), "timeout_ms": 600_000, "body": body, "env": {}, "defaults": {"shell": "", "directory": ""},
        "github": github, "vars": {}, "inputs": {}, "needs": {}, "matrix": None, "strategy": {}, "secrets": {}, "outputs": {},
    }, **more)


class Runner:
    """`runner run` in a directory of its own."""

    def __init__(self, server, directory, slots=2, extra="", **settings):
        self.server, self.directory = server, Path(directory)
        self.directory.mkdir(exist_ok=True)
        self.data = self.directory / "data"
        self.config = self.directory / "runner.toml"
        (self.directory / "secret").write_text(settings.get("secret", SECRET) + "\n")
        manager = 'cgroup_manager = "cgroupfs"\n' if WORLD.cgroupfs else ""
        self.config.write_text(f'''name = "bench"
server = "{server.url}"
secret_file = "{self.directory}/secret"
directory = "{self.data}"
slots = {slots}
{extra}
[labels]
small = "localhost/test-alpine"
node = "localhost/test-node"
[limits]
memory = "1g"
enforce = {"false" if WORLD.missing else "true"}
[podman]
program = "{settings.get("program", PODMAN)}"
root = "{WORLD.store / 'images'}"
runroot = "{WORLD.runroot}"
{manager}[actions]
default_url = "{settings.get("actions_url", server.url)}"
{settings.get("tables", "")}''')
        self.log = open(self.directory / "log", "ab")
        self.process = None
        self.start()

    def start(self):
        env = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS")}
        self.process = subprocess.Popen([str(BINARY), "runner", "run", "--config", str(self.config)], stdin=subprocess.DEVNULL, stdout=self.log, stderr=self.log, env=env)

    def said(self):
        return (self.directory / "log").read_text(errors="replace")

    def stop(self, how=signal.SIGTERM):
        if self.process.poll() is None:
            self.process.send_signal(how)
        return self.process.wait(20)

    def job_processes(self):
        """The processes of jobs of this runner, by the number of the job."""
        out = {}
        for one in Path("/proc").iterdir():
            if not one.name.isdigit():
                continue
            try:
                words = (one / "cmdline").read_bytes().decode(errors="replace").split("\0")
            except OSError:
                continue
            if len(words) > 3 and words[1:3] == ["runner", "job"] and words[3].startswith(str(self.data)):
                out[int(words[3].rsplit("/", 1)[1])] = int(one.name)
        return out

    def end(self):
        self.stop(signal.SIGKILL)
        for pid in self.job_processes().values():
            os.kill(pid, signal.SIGKILL)
        self.log.close()

    def identity(self):
        return (self.data / "identity").read_text().strip()

    def left(self):
        """Everything in Podman that belongs to this runner."""
        label = f"label=org.blood-source.runner={self.identity()}"
        found = [podman("ps", "--all", "--quiet", "--filter", label), podman("volume", "ls", "--quiet", "--filter", label), podman("network", "ls", "--quiet", "--filter", label)]
        found += [s for s in podman("secret", "ls", "--format={{.Name}}").split() if s.startswith(f"bs-{self.identity()}-")]
        return [f for f in found if f]

    def assert_clean(self, test):
        """Nothing of any job is left, in Podman or on the disk."""
        end = time.monotonic() + 30
        while time.monotonic() < end and (any((self.data / "jobs").iterdir()) or self.left()):
            time.sleep(0.1)
        test.assertEqual([p.name for p in (self.data / "jobs").iterdir()], [])
        test.assertEqual(self.left(), [])


def reach(test, port):
    """Lets containers reach what listens at this port of the machine, until the test is over. Answers its address for them."""
    # Without any container in a network, Podman 4.9 takes its own away.
    name = f"way-{port}"
    podman("network", "create", name)
    test.addCleanup(podman, "network", "rm", "--force", "--time=0", name)
    podman("run", "--detach", f"--network={name}", f"--name={name}", "localhost/test-alpine", "tail", "-f", "/dev/null")
    path = Path(tempfile.mkdtemp(dir=WORLD.temporary)) / "way"
    listener = bridge(path, port)
    test.addCleanup(listener.close)
    words = [PODMAN, *storage(), "unshare", "--rootless-netns", sys.executable, str(Path(__file__).with_name("fake_server.py")), str(path), str(port)]
    there = subprocess.Popen(words, stdout=subprocess.PIPE, stdin=subprocess.PIPE)
    test.addCleanup(there.communicate)
    test.assertEqual(there.stdout.readline(), b"ready\n")
    return f"http://{FORWARD}:{port}"


class Case(unittest.TestCase):
    slots, extra, tables = 2, "", ""
    WAIT = "while [ ! -f /workspace/go ]; do sleep 0.1; done"

    def podman_program(self):
        return PODMAN

    def setUp(self):
        self.directory = Path(tempfile.mkdtemp(dir=WORLD.temporary))
        self.server = FakeServer(self.directory / "git")
        self.addCleanup(self.server.close)
        self.runner = Runner(self.server, self.directory / "runner", slots=self.slots, extra=self.extra, tables=self.tables, program=self.podman_program())
        self.addCleanup(self.runner.end)

    def running(self, steps, **more):
        """A job that has printed `now`."""
        job = self.server.add(given(steps, **more))
        self.assertTrue(self.server.wait(lambda: any(line[2] == "now" for line in job.lines), 60), self.runner.said() + job.text())
        return job

    def let_go(self, job):
        """Release a step that is waiting in its workspace."""
        (self.runner.data / "rooms" / str(job.id) / "work" / "go").touch()

    def done(self, job, seconds=120):
        if not self.server.wait(lambda: job.end is not None, seconds):
            self.fail(f"the job did not end\n{waiting.state(None, self.runner.process)}\n{job.text()}\n{self.runner.said()}")
        self.assertEqual(self.server.wrong, [])
        self.assertEqual(job.starts, 1)
        return job

    def do(self, steps, result="success", **more):
        job = self.done(self.server.add(given(steps, **more)))
        self.assertEqual(job.end["result"], result, job.text())
        return job

    def assert_clean(self):
        self.runner.assert_clean(self)


class Steps(Case):

    def test_secrets_are_hidden(self):
        secret = "s3cr3t-Value/+x"
        job = self.do([
            step('echo "it is $S"; echo -n "$S" | base64; for c in s 3 c r 3 t -V alue/+x; do printf %s "$c"; done; echo; echo "::add-mask::extra-one"; echo "extra-one"', env={"S": "${{ secrets.S }}"}, id="a"),
            step('echo "out=$S" >> $GITHUB_OUTPUT; echo "::error::with $S"', env={"S": "${{ secrets.S }}"}, id="b", name="uses ${{ secrets.S }}"),
        ], secrets={"S": secret}, unreadable=["LOST"], outputs={"leak": "${{ steps.b.outputs.out }}", "fine": "yes"})
        import base64
        everything = json.dumps([job.lines, job.steps, job.end])
        self.assertNotIn(secret, everything)
        self.assertNotIn(base64.b64encode(secret.encode()).decode(), everything)
        self.assertNotIn("\nextra-one", job.text())
        self.assertIn("it is ***", job.text())
        self.assertIn("LOST", job.text())
        self.assertEqual(job.end["outputs"], {"fine": "yes"})
        self.assertNotIn(job.token, everything)


SHOW = """const fs = require('fs');
console.log(process.argv[1].split('/').pop(), JSON.stringify(process.env.INPUT_NAME), process.env['INPUT_WITH-DASH'], process.env.STATE_seen || 'no state');
fs.appendFileSync(process.env.GITHUB_STATE, `seen=${process.env.STATE_seen || ''}+${process.argv[1].split('/').pop()}\\n`);
fs.appendFileSync(process.env.GITHUB_OUTPUT, 'greeting=hello ' + process.env.INPUT_NAME + '\\n');
"""


class Actions(Case):
    def node_action(self, name="tools/show", private=False):
        return self.server.add_repository(name, {
            "action.yml": """
name: Show
inputs:
  name: {description: x, default: "${{ github.actor }}"}
  with-dash: {default: dash}
runs: {using: node20, pre: pre.js, main: main.js, post: post.js}
""", "pre.js": SHOW, "main.js": SHOW, "post.js": SHOW}, private=private)

    def test_private_actions_need_the_right_to_see_them(self):
        self.node_action("tools/hidden", private=True)
        steps = [{"uses": "tools/hidden@v1"}]
        self.do(steps, labels=("node",), may_see="tools/hidden")
        # It is in the store of this machine now, and that changes nothing for others.
        job = self.do(steps, labels=("node",), result="failure")
        self.assertIn("cannot be found", job.text())

    def test_hostile_repository(self):
        self.server.add_repository("tools/evil", {
            "action.yml": ("/etc/hostname", "link"), ".gitattributes": "* filter=evil\n", ".gitmodules": '[submodule "x"]\npath = x\nurl = ext::sh -c touch% /tmp/bad\n', "link": ("/", "link")})
        job = self.do([{"uses": "tools/evil@v1"}], result="failure")
        self.assertIn("There is no action.yml", job.text())


class Ends(Case):
    """How a job ends that does not go to its last step."""

    def test_cancel(self):
        job = self.running([
            step("trap 'echo asked to stop; exit 1' INT; echo now; while true; do sleep 0.1; done"),
            step("echo never"), step("echo tidy", **{"if": "always()"}), step("echo it was ${{ job.status }}", **{"if": "cancelled()"}), step("echo not me", **{"if": "failure()"})])
        job.cancel = True
        self.done(job)
        self.assertEqual(job.end["result"], "cancelled")
        for wanted in ("asked to stop", "\ntidy", "\nit was cancelled"):
            self.assertIn(wanted, job.text())
        self.assertNotIn("\nnever", job.text())
        self.assertNotIn("\nnot me", job.text())
        self.assertEqual([job.steps[i]["result"] for i in range(1, 6)], ["cancelled", "skipped", "success", "success", "skipped"])
        self.assert_clean()


class Crashes(Case):
    """Processes that are killed, and connections that are cut. No job begins twice, and no line is missing or twice."""

    COUNT = "i=0; while [ $i -lt 60 ]; do echo count $i; i=$((i+1)); done"
    COUNTING = f"echo now; {COUNT}"
    WAIT_THEN_COUNT = f"echo now; {Case.WAIT}; {COUNT}"

    def assert_counted(self, job):
        self.assertEqual([line[2] for line in job.lines if line[2].startswith("count ")], [f"count {i}" for i in range(60)])

    def test_service_killed_while_two_jobs_run(self):
        # Keep both jobs inside their containers until the new service has cleaned up.
        container = {"image": "localhost/test-alpine", "volumes": ["kept:/cache"]}
        wait = f"touch /cache/kept; echo now; {self.WAIT}"
        jobs = [self.running([step(wait), step("test -f /cache/kept"), step(self.COUNT), step("echo to the end")],
                             body={"container": container}) for _ in range(2)]
        owner = self.runner.identity()
        if Path("/sys/fs/selinux/enforce").exists():
            labels = set()
            for job in jobs:
                prefix = f"bs-{owner}-{job.id}"
                label = podman("inspect", "--type=container", "--format={{.MountLabel}}", f"{prefix}-job")
                path = podman("volume", "inspect", "--format={{.Mountpoint}}", f"{prefix}-nkept")
                self.assertEqual(os.getxattr(path, "security.selinux").rstrip(b"\0").decode(), label)
                labels.add(label)
            self.assertEqual(len(labels), 2)
        self.runner.stop(signal.SIGKILL)
        left = f"bs-{owner}-12-old"
        podman("volume", "create", f"--label=org.blood-source.runner={owner}", "--label=org.blood-source.job=12", left)
        self.runner.start()
        self.assertTrue(self.server.wait(lambda: self.runner.said().count("The runner is ready") == 2, 60), self.runner.said())
        self.assertNotIn(left, "\n".join(self.runner.left()).splitlines())
        for job in jobs:
            self.let_go(job)
        for job in jobs:
            self.done(job)
            self.assertEqual(job.end["result"], "success", job.text())
            self.assert_counted(job)
        self.assert_clean()


class CleaningUp(Case):
    slots = 1

    def podman_program(self):
        # Only this runner loses Podman, while the step is already running.
        self.stuck = self.directory / "stuck"
        program = self.directory / "podman"
        program.write_text(f"""#!/bin/sh
if [ -e '{self.stuck}' ]; then echo 'Podman unavailable' >&2; exit 1; fi
exec '{PODMAN}' "$@"
""")
        program.chmod(0o755)
        return program

    def test_failed_cleanup_keeps_the_only_slot(self):
        job = self.running([step(f"echo now; {self.WAIT}")])
        self.stuck.touch()
        later = self.server.add(given([step("echo later")]))
        self.let_go(job)
        self.assertEqual(self.done(job).end["result"], "success", job.text())
        why = f"Job {job.id} is over and keeps its place"
        self.assertTrue(self.server.wait(lambda: why in self.runner.said(), 60), self.runner.said())
        self.assertIn("Podman unavailable", self.runner.said())
        self.assertTrue((self.runner.data / "jobs" / str(job.id) / "job.json").exists())
        self.assertTrue(self.runner.left())
        self.assertIsNone(later.claim)
        self.stuck.unlink()
        self.assertEqual(self.done(later).end["result"], "success", later.text())
        self.assert_clean()


class Hostile(Case):
    def test_jobs_and_their_name_servers_are_private(self):
        # Both networks have the same local name. Keep both services alive until each job has checked the other.
        service = {"image": "localhost/test-alpine", "entrypoint": ["nc"], "cmd": ["-lk", "-p", "18888", "-e", "hostname", "-i"]}
        script = f"""
            until peer=$(nc -w2 peer 18888 </dev/null); do sleep 0.1; done
            dns=$(awk '/^nameserver /{{print $2; exit}}' /etc/resolv.conf)
            nslookup -type=A peer "$dns"
            echo local "$peer" "$dns"
            echo now
            {self.WAIT}
            read peer dns < /workspace/go
            if nc -w3 "$peer" 18888 </dev/null; then exit 1; fi
            if nc -w3 "$dns" 53 </dev/null; then exit 1; fi
            nslookup -type=A peer "$dns" 2>&1 | grep 'no servers could be reached'
            echo checked
            while [ ! -f /workspace/end ]; do sleep 0.1; done"""
        jobs = [self.running([step(script)], github={"actor": owner, "repository_owner": owner, "repository": f"{owner}/fruit"},
                             body={"services": {"peer": service}}) for owner in ("erin", "bob")]
        addresses = [re.search(r"^local ([0-9.]+) ([0-9.]+)$", job.text(), re.M).groups() for job in jobs]
        for pair in zip(*addresses):
            self.assertNotEqual(*pair)
        rooms = [self.runner.data / "rooms" / str(job.id) / "work" for job in jobs]
        for room, other in zip(rooms, reversed(addresses)):
            (room / "addresses").write_text(" ".join(other) + "\n")
            (room / "addresses").rename(room / "go")
        for job in jobs:
            self.assertTrue(self.server.wait(lambda: job.end or "checked" in job.text().splitlines(), 60), job.text())
            self.assertIsNone(job.end, job.text())
        for room in rooms:
            (room / "end").touch()
        for job in jobs:
            self.assertEqual(self.done(job).end["result"], "success", job.text())
        self.assert_clean()

    def test_what_a_job_puts_in_the_place_of_its_files(self):
        for do, says in (
            ("rm $GITHUB_OUTPUT; ln -s /etc/hostname $GITHUB_OUTPUT", "GITHUB_OUTPUT cannot be used"),
            ("rm $GITHUB_ENV; mkfifo $GITHUB_ENV", "GITHUB_ENV cannot be used"),
            ("head -c 3000000 /dev/zero | tr '\\0' x > $GITHUB_OUTPUT", "is larger than"),
            ("rm -rf $GITHUB_PATH; mkdir $GITHUB_PATH", "GITHUB_PATH cannot be used"),
            ("echo 'x<<END' > $GITHUB_ENV", "has no end"),
        ):
            job = self.do([step(do), step("echo after")], result="failure")
            self.assertIn(says, job.text())
            self.assertNotIn("\nafter", job.text())

    def test_the_runner_is_out_of_reach(self):
        job = self.do([step("""
            ls /blood-source; touch /blood-source/helper && echo BAD; touch /blood-source/room/x && echo BAD
            env | grep -c TOKEN; cat /proc/1/environ | tr '\\0' '\\n' | grep -i token && echo BAD
            ls /blood-source/room; true""", shell="sh {0}")])
        self.assertNotIn("\nBAD", job.text())
        self.assertNotIn(SECRET, job.text())

    def test_nothing_of_a_workflow_is_an_argument_on_the_machine(self):
        job = self.running([step(f"echo now; {self.WAIT}", env={"S": "${{ secrets.S }}", "PLAIN": "visible-word"})], secrets={"S": "deep-secret"})
        everything = b""
        for one in Path("/proc").iterdir():
            if one.name.isdigit():
                try:
                    words = (one / "cmdline").read_bytes()
                    if b"podman" in words or b"conmon" in words or b"crun" in words:
                        everything += words
                except OSError:
                    pass
        self.let_go(job)
        self.assertIn(b"exec", everything)
        for word in (b"deep-secret", b"visible-word", job.token.encode()):
            self.assertNotIn(word, everything)
        self.done(job)


class WithoutLimits(Case):
    def test_the_runner_does_nothing_on_a_machine_that_has_no_limits(self):
        # The settings of the tests let it work there. With those that everybody has, it must not.
        if not WORLD.missing:
            self.skipTest("this machine has limits")
        self.runner.stop()
        self.runner.config.write_text(self.runner.config.read_text().replace("enforce = false", "enforce = true"))
        self.runner.start()
        job = self.server.add(given([step("echo never")]))
        self.server.wait(lambda: job.end is not None or self.runner.process.poll() is not None, 60)
        self.assertNotIn("\nnever", job.text())
        self.assertIn("limits", job.text() + self.runner.said())


def main():
    if os.getenv("BLOOD_SOURCE_CI_IMAGE") == "1" and os.getenv("GITHUB_SERVER_URL") != "https://github.com":
        print("::warning::SKIPPED " + Path(sys.argv[0]).parent.name + " because containers need networks and limits of their own. GitHub runs it.")
        sys.exit(77)
    global BINARY, WORLD
    words = sys.argv[1:]
    if words and Path(words[0]).is_file():
        BINARY = Path(words.pop(0)).resolve()
    if not PODMAN:
        if os.environ.get("CI") or os.environ.get("PODMAN") == "required":
            sys.exit("Podman is missing, and PODMAN=required")
        print("SKIPPED: the runner was not tested, because there is no podman")
        return 0
    WORLD = World()
    try:
        WORLD.prepare(fetch=words == ["--prepare"])
        if words == ["--prepare"]:
            return 0
        print(f"podman {WORLD.version}" + (f", without limits for {', '.join(WORLD.missing)}" if WORLD.missing else ""), flush=True)
        loader = unittest.TestLoader()
        names = [t.id() for group in loader.loadTestsFromModule(sys.modules["__main__"]) for t in group]
        chosen = [n for n in names if not words or any(w in n for w in words)]
        return run_all(chosen)
    finally:
        WORLD.end()


def run_all(names):
    """Side by side: most of the time is waiting for Podman."""
    if not names:
        sys.exit("no test has such a name")

    def one(name):
        result = unittest.TestResult()
        began = time.monotonic()
        unittest.defaultTestLoader.loadTestsFromName(name.split(".", 1)[1], sys.modules["__main__"]).run(result)
        return name, result, time.monotonic() - began

    failed = 0
    with concurrent.futures.ThreadPoolExecutor(int(os.environ.get("RUNNER_TEST_THREADS") or 4)) as pool:
        for name, result, seconds in pool.map(one, names):
            wrong = result.failures + result.errors
            failed += bool(wrong)
            print(f"{'FAILED' if wrong else 'skipped' if result.skipped else 'ok'}  {name.split('.', 1)[1]}  {seconds:.1f} s", flush=True)
            for _, why in wrong:
                print(why)
    print(f"{len(names) - failed} of {len(names)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
