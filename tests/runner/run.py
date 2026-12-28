#!/usr/bin/env python3
"""The runner with real containers, against tests/runner/fake_server.py.

    tests/runner/run.py [binary] [name...]    the tests whose name contains one of the names

It needs rootless Podman 4.9 or newer. Without it the suite is skipped and says so, or fails if PODMAN=required. It uses
storage of its own below a temporary directory, so the images and containers of whoever runs it are never touched.
Python's standard library only.
"""

import concurrent.futures
import fcntl
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(1, str(Path(__file__).resolve().parents[1]))
import waiting  # noqa: E402
from fake_server import FORWARD, SECRET, FakeServer, Registry, bridge  # noqa: E402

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
STORE = os.environ.get("RUNNER_TEST_STORE")
WORLD = None


def storage():
    return [f"--root={WORLD.store / 'root'}", f"--runroot={WORLD.store / 'run'}"]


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
        # Concurrent jobs sync Podman's database many times before the first step. Put just the disposable
        # store on the user's runtime filesystem when it has room for both images and their builds.
        runtime = os.environ.get("XDG_RUNTIME_DIR")
        if not STORE and runtime and os.access(runtime, os.W_OK) and shutil.disk_usage(runtime).free >= 3 * 2**30:
            self.store = Path(tempfile.mkdtemp(prefix="bs-store.", dir=runtime))
        self.store.mkdir(exist_ok=True)
        # The end removes every container in it, also those of somebody who uses the same one.
        self.lock = open(self.store / "lock", "a")
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            shutil.rmtree(self.temporary)
            sys.exit(f"{self.store} is in use by another run")
        self.lock.truncate(0)
        if suite := os.environ.get("BLOOD_SOURCE_SUITE"):
            self.lock.write(Path(suite).name)
            self.lock.flush()
            (Path(suite) / "store").symlink_to(self.store.resolve())
        self.missing = []

    def prepare(self):
        said = json.loads(podman("info", "--format=json"))
        self.version = said["version"]["Version"]
        self.missing = [c for c in ("cpu", "memory", "pids") if c not in said["host"]["cgroupControllers"]]
        for image in (SMALL_IMAGE, NODE_IMAGE):
            if subprocess.run([PODMAN, *storage(), "image", "exists", image]).returncode:
                exact = f"{image.rsplit(':', 1)[0]}@{DIGESTS[image]}"
                podman("pull", "--quiet", "docker://" + exact)
                podman("tag", exact, image)
            podman("tag", image, "localhost/test-" + image.split("/")[-1].split(":")[0])
        # What Podman says it can do is not always what then happens.
        if not self.missing and podman("run", "--rm", "--memory=100m", "--entrypoint=cat", SMALL_IMAGE, "/sys/fs/cgroup/memory.max", check=False) != "104857600":
            self.missing = ["everything"]

        # What a registry would have, for tests that fetch.
        self.image = self.temporary / "image"
        podman("save", "--format=oci-dir", f"--output={self.image}", "localhost/test-alpine")

        self.actions = self.store / "actions"
        for name, commit in ACTIONS.items():
            place = self.actions / name
            if subprocess.run(["git", "-C", str(place), "cat-file", "-e", commit + "^{tree}"], capture_output=True).returncode:
                subprocess.run(["git", "init", "--quiet", "--bare", str(place)], check=True)
                subprocess.run(["git", "-C", str(place), "fetch", "--quiet", "--depth=1", f"https://github.com/actions/{name}", commit], check=True)

    def end(self):
        podman("rm", "--all", "--force", "--time=0", check=False)
        paths = [self.temporary]
        if not STORE and self.store.parent != self.temporary:
            paths.append(self.store)
        subprocess.run([PODMAN, *storage(), "unshare", "rm", "-rf", *paths], capture_output=True)
        for path in paths:
            shutil.rmtree(path, ignore_errors=True)


def read(path):
    """What is in a file, or nothing if it went meanwhile."""
    try:
        return path.read_bytes().decode(errors="replace")
    except OSError:
        return ""


def processes_with(word):
    """The shells that have this in their words, in containers too."""
    return [int(p.parent.name) for p in Path("/proc").glob("[0-9]*/cmdline") if (said := read(p)).startswith("/bin/sh\0") and word in said]


def limits_of(pid):
    """What holds a process: the smallest number that any of its control groups has."""
    out = {}
    place = Path("/sys/fs/cgroup" + read(Path(f"/proc/{pid}/cgroup")).strip()[3:])
    while place != Path("/sys/fs/cgroup"):
        for name in ("memory.max", "pids.max", "cpu.max"):
            words = read(place / name).split()
            if words and words[0] != "max":
                number = int(words[0]) / int(words[1]) if name == "cpu.max" else int(words[0])
                out[name] = min(number, out.get(name, number))
        place = place.parent
    return out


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
        # Podman itself, which first writes down what it was called with.
        program = self.directory / "podman"
        registry = settings.get("registry")
        (self.directory / "registries.conf").write_text(f'[[registry]]\nlocation = "{registry}"\ninsecure = true\n' if registry else "")
        program.write_text(f"""#!/bin/sh
printf '%s\\n' "$@" >> '{self.directory}/words'
case " $* " in *' rm --force '*) if [ -e '{self.directory}/stuck' ]; then date +%s.%N >> '{self.directory}/refused'; echo 'it is stuck' >&2; exit 1; fi;; esac
export CONTAINERS_REGISTRIES_CONF='{self.directory}/registries.conf'
exec '{PODMAN}' "$@"
""")
        program.chmod(0o755)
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
{settings.get("limits", "")}
enforce = {"false" if WORLD.missing else "true"}
[podman]
program = "{program}"
{settings.get("podman", "")}
root = "{WORLD.store / 'root'}"
runroot = "{WORLD.store / 'run'}"
[actions]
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

    def words(self):
        """Everything that Podman was called with, which others on the machine can see."""
        return (self.directory / "words").read_text(errors="replace")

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
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass  # The job finished between reading /proc and sending the signal.
        self.log.close()

    def identity(self):
        return (self.data / "identity").read_text().strip()

    def left(self):
        """Everything in Podman that belongs to this runner."""
        label = f"label=org.blood-source.runner={self.identity()}"
        found = [podman("ps", "--all", "--quiet", "--filter", label), podman("volume", "ls", "--quiet", "--filter", label), podman("network", "ls", "--quiet", "--filter", label)]
        found.append(podman("images", "--all", "--quiet", "--filter", label))
        # Containers of builds have no labels.
        found += [str(f.parents[1].name) for f in (WORLD.store / "root").glob("*-containers/*/userdata/buildah.json") if f'"bs-{self.identity()}-' in read(f)]
        found += [s for s in podman("secret", "ls", "--format={{.Name}}").split() if s.startswith(f"bs-{self.identity()}-")]
        return [f for f in found if f]

    def assert_clean(self, test):
        """Nothing of any job is left, in Podman or on the disk."""
        end = time.monotonic() + 30
        while time.monotonic() < end and (any((self.data / "jobs").iterdir()) or self.left()):
            time.sleep(0.1)
        test.assertEqual([p.name for p in (self.data / "jobs").iterdir()], [])
        test.assertEqual(self.left(), [])


class Case(unittest.TestCase):
    slots, extra, tables, settings = 2, "", "", {}
    WAIT = "while [ ! -f /workspace/go ]; do sleep 0.1; done"

    def setUp(self):
        self.directory = Path(tempfile.mkdtemp(dir=WORLD.temporary))
        self.server = FakeServer(self.directory / "git")
        self.addCleanup(self.server.close)
        self.runner = Runner(self.server, self.directory / "runner", slots=self.slots, extra=self.extra, tables=self.tables, **self.settings)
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
    def test_a_job_from_first_to_last(self):
        job = self.do([step("echo hello; pwd"), step("echo again", name="Second one")])
        self.assertIn("hello", job.text())
        self.assertIn("/workspace/erin/orchard", job.text())
        self.assertEqual([s["name"] for _, s in sorted(job.steps.items())], ["Set up job", "Run echo hello; pwd", "Second one", "Complete job"])
        self.assertEqual({s["result"] for s in job.steps.values()}, {"success"})
        self.assert_clean()


    def test_files_that_a_step_writes(self):
        job = self.do([
            step("""
                echo "COLOUR=green" >> $GITHUB_ENV
                printf 'LONG<<EOF\\none\\ntwo\\nEOF\\n' >> "$FORGEJO_ENV"
                echo "NODE_OPTIONS=--inspect" >> $GITHUB_ENV
                echo "LD_PRELOAD=/tmp/x.so" >> $GITHUB_ENV
                echo "GITHUB_SHA=other" >> $GITHUB_ENV
                mkdir -p $RUNNER_TEMP/bin && printf '#!/bin/sh\\necho from the new path\\n' > $RUNNER_TEMP/bin/newtool && chmod +x $RUNNER_TEMP/bin/newtool
                echo "$RUNNER_TEMP/bin" >> $GITHUB_PATH
                echo "answer=42" >> $GITHUB_OUTPUT
                echo "## All good" >> $GITHUB_STEP_SUMMARY""", id="first"),
            step('echo "[$COLOUR] [$LONG] [${NODE_OPTIONS:-none}] [${LD_PRELOAD:-none}] [$GITHUB_SHA]"; newtool; echo "got ${{ steps.first.outputs.answer }} ${{ steps.first.outcome }} ${{ env.COLOUR }}"'),
        ], outputs={"told": "${{ steps.first.outputs.answer }}"})
        self.assertIn(f"[green] [one\ntwo] [none] [none] [{'a' * 40}]", job.text())
        self.assertIn("from the new path", job.text())
        self.assertIn("got 42 success green", job.text())
        self.assertEqual(job.end["outputs"], {"told": "42"})
        self.assertEqual(job.end["summary"].strip(), "## All good")
        self.assertIn("GITHUB_ENV did not set NODE_OPTIONS", job.text())

    def test_conditions_and_failures(self):
        job = self.do([
            step("exit 3", id="bad", **{"continue-on-error": True}),
            step("echo outcome=${{ steps.bad.outcome }} conclusion=${{ steps.bad.conclusion }}"),
            step("exit 7", id="worse"),
            step("echo never", name="skipped one"),
            step("echo cleaning", **{"if": "always()"}),
            step("echo failed as expected", **{"if": "failure() && steps.worse.outcome == 'failure'"}),
        ], result="failure")
        self.assertIn("outcome=failure conclusion=success", job.text())
        self.assertNotIn("\nnever", job.text())
        self.assertIn("\ncleaning", job.text())
        self.assertIn("\nfailed as expected", job.text())
        self.assertEqual([job.steps[i]["result"] for i in range(1, 7)], ["success", "success", "failure", "skipped", "success", "success"])

    def test_order_of_the_environment(self):
        job = self.do([
            step("echo A=$A B=$B C=$C D=$D; echo C=file >> $GITHUB_ENV; echo D=file >> $GITHUB_ENV", env={"D": "step"}),
            step("echo A=$A B=$B C=$C D=$D again", env={"D": "step"}),
            step("echo ${{ env.D }} ${{ env.WHO }}"),
        ], env={"A": "workflow", "B": "workflow", "WHO": "${{ github.actor }}"}, body={"env": {"B": "job", "C": "${{ env.A }}-job"}})
        self.assertIn("A=workflow B=job C=workflow-job D=step", job.text())
        self.assertIn("A=workflow B=job C=file D=step again", job.text())
        self.assertIn("\nfile erin", job.text())

    def test_secrets_are_hidden(self):
        secret = "s3cr3t-Value/+x"
        job = self.do([
            step('echo "it is $S"; echo -n "$S" | base64; for c in s 3 c r 3 t -V alue/+x; do printf %s "$c"; sleep 0.02; done; echo; echo "::add-mask::extra-one"; echo "extra-one"', env={"S": "${{ secrets.S }}"}, id="a"),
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

    def test_secrets_with_short_lines(self):
        """Lines of one or two characters are hidden where they stand alone, and as a whole. Elsewhere they are no secret."""
        job = self.do([step('echo "$S"; echo "a7 is a word"; echo "it is $S"; printf %s "$S" | tr -d "\\n"; echo', env={"S": "${{ secrets.S }}"})], secrets={"S": "a7\nb8\nc9\nd0"})
        lines = job.text().splitlines()
        self.assertEqual([one for one in lines if one in ("a7", "b8", "c9", "d0")], [], job.text())
        self.assertIn("a7 is a word", lines)
        for whole in ("a7b8c9d0", "a7 b8 c9 d0"):
            self.assertNotIn(whole, json.dumps([job.lines, job.steps, job.end]))

    def test_more_secrets_than_can_be_hidden(self):
        """The job does not begin, and says why. This is close to the most that a server gives a job."""
        import hashlib
        large = "\n".join(hashlib.sha256(str(i).encode()).hexdigest()[:11] for i in range(1_100_000))
        job = self.do([step("echo never")], result="failure", secrets={"SMALL": "the-small-one", "LARGE": large})
        self.assertIn("more secrets than the runner can hide", job.text())
        self.assertIn("more secrets than the runner can hide", job.end["reason"])
        self.assertNotIn("\nnever", job.text())
        self.assertEqual([(s["name"], s["result"]) for _, s in sorted(job.steps.items())], [("Set up job", "failure"), ("Complete job", "success")])
        everything = json.dumps([job.lines, job.steps, job.end])
        for word in ("the-small-one", large[:11], job.token):
            self.assertNotIn(word, everything)
        self.assertNotIn("\nrun\n", self.runner.words())
        self.assert_clean()

    def test_more_masks_than_there_is_room_for(self):
        """What a job wants hidden is hidden, or the job ends. Nothing later runs, whatever its condition is."""
        job = self.do([step("seq 1 300000 | sed 's/^/::add-mask::own-word-/'; echo own-word-300000", **{"continue-on-error": True}),
                       step("echo later", **{"if": "always()"})], result="failure", secrets={"S": "deep-secret"})
        self.assertIn("::add-mask::", job.end["reason"] + job.text())
        self.assertNotIn("own-word-", job.text().split("##[endgroup]", 1)[1])
        self.assertNotIn("\nlater", job.text())
        self.assertEqual(job.steps[2]["result"], "skipped")
        self.assert_clean()

    def test_annotations_and_commands(self):
        job = self.do([step("""
            echo "::group::Things"; echo inside; echo "::endgroup::"
            echo "::error file=src/a.c,line=12,title=Broken::It broke%0Ahere"
            echo "::set-output name=x::y"
            echo "::set-env name=EVIL::1"
            echo "::stop-commands::tok"; echo "::error::not one"; echo "::tok::"
            echo "::warning::careful" """, id="x"), step('echo "[${EVIL:-unset}] [${{ steps.x.outputs.x }}]"')])
        found = [(a["level"], a["path"], a["line"], a["title"], a["message"]) for a in job.end["annotations"]]
        self.assertEqual(found, [("failure", "src/a.c", 12, "Broken", "It broke\nhere"), ("warning", "", None, "", "careful")])
        self.assertIn("[unset] []", job.text())
        self.assertIn("The workflow command ::set-output:: is ignored", job.text())
        self.assertIn("##[group]Things", job.text())

    def test_shells_and_directories(self):
        job = self.do([
            step("mkdir -p sub/deep"),
            step("pwd", **{"working-directory": "sub"}),
            step("pwd", **{"working-directory": "/tmp"}),
            step("import os; print('python', os.getcwd())", shell="python"),
            step("print('own', 1)", shell="python3 -u {0}"),
            step("false | true; echo sh goes on", shell="sh"),
            step("false | true; echo never", shell="bash", id="b", **{"continue-on-error": True}),
            step("echo ${BASH_VERSION:+is bash}"),
            step("console.log('node', 6 * 7)", shell="node"),
        ], labels=("node",))
        for wanted in ("/workspace/erin/orchard/sub", "\n/tmp", "python /workspace/erin/orchard", "own 1", "sh goes on", "is bash", "node 42"):
            self.assertIn(wanted, job.text())
        self.assertNotIn("\nnever", job.text())
        self.assertEqual(job.steps[7]["result"], "success")

    def test_event_and_hash_files(self):
        import hashlib
        job = self.do([
            step("cat $GITHUB_EVENT_PATH; mkdir a; echo one > a/x.lock; echo two > y.lock; ln -s /etc/passwd z.lock; ln -s ../../../../../../etc/hostname a/h.lock"),
            step("echo hash=${{ hashFiles('**/*.lock') }} none=[${{ hashFiles('*.nothing') }}]; echo ${{ github.event.head_commit.message }}"),
        ])
        both = hashlib.sha256(hashlib.sha256(b"one\n").digest() + hashlib.sha256(b"two\n").digest()).hexdigest()
        self.assertIn(f"hash={both} none=[]", job.text())
        self.assertIn("Prune the trees", job.text())

    def test_hash_files_has_an_end(self):
        """A file with holes is as long as it says, whatever room it takes."""
        job = self.do([step("truncate -s 900G large.lock"), step("echo ${{ hashFiles('*.lock') }}"), step("echo never")], result="failure")
        self.assertIn("hashFiles", job.text())
        self.assertEqual([job.steps[i]["result"] for i in (2, 3)], ["failure", "skipped"])
        # No machine reads this in the time of the step.
        job = self.do([step("truncate -s 7G large.lock"), step("echo ${{ hashFiles('*.lock') }}", **{"timeout-minutes": "0.001"}), step("echo never")], result="failure")
        self.assertIn("took longer than it may", job.text())
        self.assert_clean()

    def test_mistakes_in_the_job_are_sentences(self):
        self.assertIn("nothere", self.do([step("echo ${{ nothere.x }}")], result="failure").text())
        self.assertIn("own/name@v1", self.do([{"uses": "nonsense"}], result="failure").text().replace("owner", "own"))
        self.assertIn("--privileged", self.do([step("true")], result="failure", body={"container": {"image": "localhost/test-alpine", "options": "--privileged"}}).text())
        self.assertIn("directory of the machine", self.do([step("true")], result="failure", body={"container": {"image": "localhost/test-alpine", "volumes": ["/etc:/x"]}}).text())
        self.assert_clean()

    def test_much_output_and_odd_bytes(self):
        job = self.do([step("""
            i=0; while [ $i -lt 20000 ]; do echo "line $i"; i=$((i+1)); done
            printf 'bad \\377 byte\\n'; printf 'one%%\\rtwo%%\\rdone\\n'; head -c 200000 /dev/zero | tr '\\0' x; echo; printf 'no end'""")])
        text = [line[2] for line in job.lines]
        self.assertEqual([t for t in text if t.startswith("line ")], [f"line {i}" for i in range(20000)])
        self.assertIn("bad \ufffd byte", text)
        self.assertIn("done", text)
        self.assertEqual(max(len(t) for t in text), 65536)
        self.assertIn("no end", text)
        first = job.steps[1]["first_line"]
        self.assertEqual([line[1] for line in job.lines[first:first + job.steps[1]["lines"]]], [1] * job.steps[1]["lines"])


class SmallLogs(Case):
    settings = {"limits": 'log = "300k"'}

    def test_the_limit_is_what_is_written(self):
        """A line of control characters takes six times as much on the disk as in the container."""
        for sign in ("x", "\\001"):
            job = self.do([step(f"head -c 700000 /dev/zero | tr '\\0' '{sign}' | fold -w 1000; echo never"), step("exit 0")])
            written = sum(len(json.dumps(line, separators=(",", ":"))) for line in job.lines)
            self.assertIn("The log has reached its largest size", job.text())
            self.assertGreater(written, 250_000)
            self.assertLess(written, 310_000)


class Containers(Case):
    def test_own_container_with_options(self):
        job = self.do([step('echo "$WHO $OPT"; hostname; id -u; ls -d /cache; cat /sys/fs/cgroup/memory.max; touch f && echo wrote; stat -c "owner %u" . ..')], body={
            "container": {"image": "localhost/test-alpine", "env": {"WHO": "container"}, "volumes": ["kept:/cache"], "options": "--user 1234 --hostname tree -e OPT='with blank' --memory 200m"}})
        for wanted in ("container with blank", "\ntree", "\n1234", "\n/cache", "\nwrote\nowner 1234\nowner 1234", *([] if WORLD.missing else ["\n209715200"])):
            self.assertIn(wanted, job.text())
        self.assert_clean()

    def test_services(self):
        web = {"image": "localhost/test-node", "env": {"WORD": "from the ${{ secrets.S }}", "EMPTY": ""}, "ports": ["18080:8080"],
               "options": "--health-cmd 'test -f /tmp/ready' --health-interval 1s --health-retries 30",
               "entrypoint": ["sh"], "cmd": ["-c", "node -e 'require(\"http\").createServer((q, r) => r.end(process.env.WORD + String.fromCharCode(10))).listen(8080, () => setTimeout(() => require(\"fs\").writeFileSync(\"/tmp/ready\", \"\"), 2000))'"]}
        job = self.do([step("wget -qO- http://web:8080/ | wc -c; wget -qO- http://localhost:18080/ | wc -c; echo ${{ job.services.web.ports['8080'] }}")],
                      body={"services": {"web": web, "nothing": {"image": ""}}}, secrets={"S": "well-of-water"})
        self.assertIn("\n23\n23\n18080", job.text())
        self.assertNotIn("well-of-water", job.text())
        self.assert_clean()

    def test_no_secret_in_the_words_of_podman(self):
        """Everybody on the machine can read them. Each of these fails, and says where the secret belongs."""
        secret = "deep-secret-word"
        image = "localhost/test-alpine"
        both = {"secrets": {"S": secret}, "result": "failure"}
        said = [self.do([step("echo never")], body=body, **both).text() for body in (
            {"services": {"db": {"image": image, "entrypoint": ["sh", "${{ secrets.S }}"]}}},
            {"services": {"db": {"image": image, "entrypoint": ["sh"], "cmd": ["-c", "echo ${{ secrets.S }}"]}}},
            {"services": {"db": {"image": image, "options": "--health-cmd 'test ${{ secrets.S }}'"}}},
            {"services": {"db": {"image": "localhost/${{ secrets.S }}"}}},
            {"services": {secret: {"image": image}}},
            {"services": {"db": {"image": image, "env": {secret: "x"}}}},
            {"container": {"image": image, "options": "--hostname ${{ secrets.S }}"}},
            {"container": {"image": image, "volumes": ["${{ secrets.S }}:/x"]}},
        )]
        for i, text in enumerate(said):
            with self.subTest(i):
                self.assertIn("There is a secret in", text)
                self.assertNotIn("\nnever", text)
                self.assertNotRegex(text, "deep.secret.word")
        # Everything of a step goes another way, so nothing is wrong with these.
        self.do([step("echo done", env={secret: "x"}), {"uses": f"docker://{image}", "env": {secret: "x"}, "with": {"args": "echo ${{ secrets.S }}"}}], body={"container": {"image": image, "env": {secret: "x"}}}, secrets={"S": secret})
        self.assertNotRegex(self.runner.words(), "deep.secret.word")
        self.assert_clean()

    def test_what_is_ours_is_not_covered(self):
        """However many slashes a path has."""
        for more in ({"options": "--tmpfs //blood-source/files"}, {"options": "--tmpfs ///blood-source//room"}, {"options": "--workdir //proc"}, {"volumes": ["kept://blood-source/room"]}):
            job = self.do([step("echo never")], result="failure", body={"container": {"image": "localhost/test-alpine", **more}})
            self.assertRegex(job.text(), "is no value for the option|is no volume")
            self.assertNotIn("\nnever", job.text())

    def test_a_service_that_ends(self):
        job = self.do([step("echo never")], result="failure", body={"services": {"db": {"image": "localhost/test-alpine", "entrypoint": ["sh"], "cmd": ["-c", "echo no password set; exit 1"]}}})
        self.assertIn("no password set", job.text())
        self.assertNotIn("\nnever", job.text())
        self.assert_clean()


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

    def test_javascript(self):
        self.node_action()
        job = self.do([{"uses": "tools/show@v1", "id": "a"}, {"uses": "tools/show@v1", "with": {"NAME": "ada"}, "id": "b"}, step("echo '${{ steps.a.outputs.greeting }}, ${{ steps.b.outputs.greeting }}'")], labels=("node",))
        text = job.text()
        self.assertIn('main.js "erin" dash +pre.js', text)
        self.assertIn('main.js "ada" dash +pre.js', text)
        self.assertIn("hello erin, hello ada", text)
        self.assertLess(text.index('post.js "ada" dash +pre.js+main.js'), text.index('post.js "erin" dash +pre.js+main.js'))
        self.assertEqual([job.steps[i]["name"] for i in (4, 5)], ["Post Run tools/show@v1"] * 2)

    def test_javascript_beside_an_image_without_node(self):
        self.node_action()
        # The one that is put beside is fetched if it is not here. The storage of the tests has it.
        job = self.do([{"uses": "tools/show@v1", "with": {"name": "alpine"}}])
        self.assertIn('main.js "alpine"', job.text())

    def test_by_hash_and_in_a_directory(self):
        commit = self.server.add_repository("tools/many", {"deep/er/action.yaml": "runs: {using: composite, steps: [{run: echo from $GITHUB_ACTION_PATH, shell: sh}]}"})
        job = self.do([{"uses": f"tools/many/deep/er@{commit}"}])
        self.assertIn("from /blood-source/actions/0/deep/er", job.text())
        self.assertIn(commit, job.text())
        self.assertIn("cannot be found", self.do([{"uses": "tools/many@v9"}], result="failure").text())
        self.assertIn("cannot be fetched", self.do([{"uses": f"tools/many@{'b' * 40}"}], result="failure").text())

    def test_composite(self):
        self.server.add_repository("tools/inner", {"action.yml": """
inputs: {word: {required: true}}
outputs: {loud: {value: "${{ steps.x.outputs.v }}!"}}
runs:
  using: composite
  steps:
    - {id: x, shell: sh, run: 'echo "v=${{ inputs.word }}" >> $GITHUB_OUTPUT; echo "secret [${{ github.token != 0 }}]"'}
"""})
        self.server.add_repository("tools/outer", {"action.yml": """
inputs: {word: {default: plain}}
outputs: {all: {value: "${{ steps.i.outputs.loud }}"}}
runs:
  using: composite
  steps:
    - {id: i, uses: tools/inner@v1, with: {word: "${{ inputs.word }}"}}
    - {shell: sh, run: exit 4}
    - {shell: sh, run: echo not this}
    - {shell: sh, run: echo but this, if: always()}
"""})
        job = self.do([{"uses": "tools/outer@v1", "id": "o", "with": {"word": "hey"}, "continue-on-error": True}, step("echo '${{ steps.o.outputs.all }} ${{ steps.o.outcome }}'")])
        self.assertIn("hey! failure", job.text())
        self.assertNotIn("\nnot this", job.text())
        self.assertIn("\nbut this", job.text())
        self.server.add_repository("tools/leak", {"action.yml": 'runs: {using: composite, steps: [{shell: sh, run: "echo ${{ secrets.S }}"}]}'})
        self.assertIn('"secrets" cannot be used here', self.do([{"uses": "tools/leak@v1"}], result="failure", secrets={"S": "abcdef"}).text())

    @staticmethod
    def small_system():
        """What an image needs to have a shell, taken from Alpine, so that no registry is asked."""
        out = {}
        loader = podman("run", "--rm", "localhost/test-alpine", "sh", "-c", "ls /lib/ld-musl-*.so.1")
        for path in ("/bin/busybox", loader):
            read = subprocess.run([PODMAN, *storage(), "run", "--rm", "localhost/test-alpine", "cat", path], capture_output=True, check=True)
            out["root" + path] = (read.stdout, 0o755)
        for name in ("sh", "touch", "pwd", "echo", "sleep", "cat"):
            out["root/bin/" + name] = ("busybox", "link")
        return out

    def test_docker_actions(self):
        self.server.add_repository("tools/box", {
            "action.yml": "inputs: {who: {default: world}}\noutputs: {said: {description: x}}\nruns: {using: docker, image: Dockerfile, args: ['${{ inputs.who }}', 'two words'], env: {MORE: '${{ inputs.who }}-env'}}",
            **self.small_system(), "Dockerfile": "FROM scratch\nCOPY root /\nCOPY entry.sh /entry.sh\nENTRYPOINT [\"/entry.sh\"]\n",
            "entry.sh": ('#!/bin/sh\necho "args $# $1 / $2 / $MORE / $INPUT_WHO"; pwd; touch made; echo said=$1 >> $GITHUB_OUTPUT\n', 0o755)})
        job = self.do([{"uses": "tools/box@v1", "with": {"who": "docker"}, "id": "d"}, step("ls made; echo ${{ steps.d.outputs.said }}"),
                       {"uses": "docker://localhost/test-alpine", "with": {"entrypoint": "/bin/echo", "args": "straight 'from an' image"}}])
        for wanted in ("args 2 docker / two words / docker-env / docker", "\nmade\ndocker", "straight from an image"):
            self.assertIn(wanted, job.text())
        self.assert_clean()

    def box(self, name, dockerfile):
        """An action with this Dockerfile, beside the files of a small system."""
        self.server.add_repository(name, {
            "action.yml": "runs: {using: docker, image: Dockerfile, entrypoint: /bin/echo, args: [it ran]}", **self.small_system(), "Dockerfile": dockerfile})
        return {"uses": name + "@v1"}

    # Two stages, so that one of them stays without a name, and a RUN that goes on until somebody ends it.
    STAGES = "FROM scratch AS one\nCOPY root /\nRUN touch /one\nFROM scratch\nCOPY --from=one / /\n"
    ENDLESS = STAGES + "RUN : %s; while true; do sleep 0.2; done\n"

    def building(self, word):
        """A job whose build is at a RUN that does not end, and the process of that."""
        job = self.server.add(given([self.box("tools/" + word, self.ENDLESS % word), step("echo never")]))
        if not self.server.wait(lambda: job.end is not None or processes_with(word), 90) or job.end:
            self.fail(job.text() + self.runner.said())
        return job, processes_with(word)[0]

    def assert_nothing_built(self, word):
        self.assert_clean()
        self.assertEqual(processes_with(word), [])
        units = subprocess.run(["systemctl", "--user", "list-units", "--all", "--plain", "--no-legend", f"bs_{self.runner.identity()}_*"], capture_output=True, text=True)
        self.assertEqual(units.stdout, "")
        self.assertEqual(list(Path("/sys/fs/cgroup").glob(f"**/bs-{self.runner.identity()}-*")), [])

    def test_builds_that_end(self):
        self.assertIn("it ran", self.do([self.box("tools/good", self.STAGES + "RUN touch /two\n")]).text())
        self.assert_clean()
        self.do([self.box("tools/bad", self.STAGES + "RUN echo it broke; exit 3\n")], result="failure")
        self.assert_clean()

    def test_a_build_that_is_cancelled(self):
        word = f"cancelled{self.server.port}"
        job, pid = self.building(word)
        if not WORLD.missing:
            self.assertEqual(limits_of(pid)["memory.max"], 1 << 30)
            self.assertEqual(limits_of(pid)["pids.max"], 2048)
            self.assertIn("cpu.max", limits_of(pid))
        job.cancel = True
        self.done(job)
        self.assertEqual(job.end["result"], "cancelled")
        self.assert_nothing_built(word)

    def test_a_build_whose_job_is_killed(self):
        word = f"killed{self.server.port}"
        job, _ = self.building(word)
        os.kill(self.runner.job_processes()[job.id], signal.SIGKILL)
        self.done(job)
        self.assertEqual(job.end["reason"], "lost")
        self.assert_nothing_built(word)

    def test_a_build_when_the_machine_goes_down(self):
        word = f"down{self.server.port}"
        job, _ = self.building(word)
        self.runner.stop(signal.SIGKILL)
        os.kill(self.runner.job_processes()[job.id], signal.SIGKILL)
        self.runner.start()
        self.done(job)
        self.assertEqual(job.end["reason"], "lost")
        self.assert_nothing_built(word)

    def test_images_come_from_registries_only(self):
        """Whatever way a Dockerfile takes to name something of the machine."""
        archive = self.directory / "image.tar"
        podman("save", "--format=oci-archive", f"--output={archive}", "localhost/test-alpine")
        archive.chmod(0o644)
        for i, dockerfile in enumerate((
            f"ARG KIND=oci\nARG FULL=${{KIND}}-archive\nFROM ${{FULL}}:{archive}\n",
            f"ARG KIND=oci\nFROM ${{KIND}}:{WORLD.image}\n",
            f"FROM scratch\nARG KIND=oci\nCOPY --from=${{KIND}}-archive:{archive} / /\n",
            f"FROM scratch\nCOPY root /\nARG KIND=oci\nRUN --mount=type=bind,from=${{KIND}}-archive:{archive},target=/mnt touch /x\n",
            f"FROM oci-archive:{archive}\n",
            "ARG WHERE=containers-storage\nFROM ${WHERE}:localhost/test-alpine\n",
        )):
            with self.subTest(i):
                job = self.do([self.box(f"tools/local{i}", dockerfile), step("echo never")], result="failure")
                self.assertNotIn("it ran", job.text())
        for i, line in enumerate(("RUN --network=host touch /x", "RUN --mount=type=tmpfs,target=/x \\\n # a comment\n --network=host touch /x")):
            job = self.do([self.box(f"tools/network{i}", self.STAGES + line + "\n")], result="failure")
            self.assertIn("asks for another network", job.text())
        self.assert_clean()

    def test_action_in_the_workspace(self):
        job = self.do([step("mkdir -p .github/actions/own; printf 'runs: {using: composite, steps: [{run: echo own one, shell: sh}]}' > .github/actions/own/action.yml"), {"uses": "./.github/actions/own"}])
        self.assertIn("\nown one", job.text())
        self.assertIn("check that out first", self.do([{"uses": "./missing"}], result="failure").text())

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


class BuildsInFiles(Actions):
    """Podman can make control groups through systemd or by itself. A runner after `runner setup` does the second."""
    settings = {"podman": 'cgroup_manager = "cgroupfs"'}


for name in [n for n in dir(Actions) if n.startswith("test_") and "build" not in n]:
    setattr(BuildsInFiles, name, None)


class Room(Case):
    """Images are fetched, and go when they are not needed: here always, since they may take nothing."""
    settings = {"podman": 'images_size = "1"'}

    def setUp(self):
        self.registry = Registry(WORLD.image)
        self.addCleanup(self.registry.close)
        self.settings = {**self.settings, "registry": self.registry.address}
        super().setUp()

    def image(self, name):
        return f"{self.registry.address}/fruit/{name}:1"

    def has(self, name):
        return subprocess.run([PODMAN, *storage(), "image", "exists", self.image(name)]).returncode == 0

    def wait_until_gone(self, name):
        self.assertTrue(self.server.wait(lambda: not self.has(name), 60), self.runner.said())

    def test_room_is_made_while_a_job_runs(self):
        self.do([step("echo done")], body={"container": {"image": self.image("old")}})
        self.server.add_repository("tools/fruit", {
            "action.yml": "runs: {using: docker, image: Dockerfile, args: [it ran]}",
            "Dockerfile": f"ARG WHAT=base\nFROM {self.registry.address}/fruit/${{WHAT}}:1 AS one\nRUN touch /one\nFROM {self.image('second')}\nCOPY --from=one /one /one\nCOPY --from={self.image('third')} /etc/hostname /three\nENTRYPOINT [\"/bin/echo\"]\n"})
        self.assertIn("it ran", self.do([{"uses": "tools/fruit@v1"}]).text())
        old = ("old", "base", "second", "third")
        self.assertEqual([self.has(name) for name in old], [True] * 4)
        job = self.running([step(f"echo now; {self.WAIT}"), {"uses": f"docker://{self.image('needed')}", "with": {"args": "echo still here"}}], body={"container": {"image": self.image("needed")}})
        # It looks right when it starts, and then from time to time.
        self.runner.stop()
        self.runner.start()
        for name in old:
            self.wait_until_gone(name)
        self.assertTrue(self.has("needed"))
        self.let_go(job)
        self.assertEqual(self.done(job).end["result"], "success", job.text())
        self.assertIn("still here", job.text())
        self.runner.stop()
        self.runner.start()
        self.wait_until_gone("needed")
        self.assert_clean()


class CleaningUp(Case):
    """What a job leaves when Podman cannot remove it, and the room that is kept for removing things."""
    slots = 1

    def test_a_job_keeps_its_place_until_all_of_it_is_gone(self):
        job = self.running([step(f"echo now; {self.WAIT}")])
        # From here on Podman removes nothing. The disk has room all the time.
        stuck = self.runner.directory / "stuck"
        stuck.touch()
        later = self.server.add(given([step("echo later")]))
        self.let_go(job)
        self.assertEqual(self.done(job).end["result"], "success", job.text())
        why = f"Job {job.id} is over and keeps its place"
        self.assertTrue(self.server.wait(lambda: self.runner.said().count(why) >= 3, 180), self.runner.said())
        self.assertIn("it is stuck", self.runner.said())
        self.assertTrue((self.runner.data / "jobs" / str(job.id) / "job.json").exists())
        self.assertNotEqual(self.runner.left(), [])
        self.assertEqual(later.starts, 0, "it began although the only place is taken")
        # The second try comes at once, the third after a rest that begins when the second is over.
        times = [float(t) for t in (self.runner.directory / "refused").read_text().split()]
        self.assertGreaterEqual(max(b - a for a, b in zip(times, times[1:])), 5)
        stuck.unlink()
        self.assertEqual(self.done(later).end["result"], "success", later.text())
        self.assert_clean()

    def test_a_reserve_that_holds_nothing_is_made_again(self):
        reserve, size = self.runner.data / "reserve", 128 << 20

        def holds():
            try:
                found = reserve.stat()
            except FileNotFoundError:
                return -1
            return found.st_blocks * 512 if found.st_size == size else -1

        self.assertTrue(self.server.wait(lambda: holds() >= size, 60), self.runner.said())
        self.runner.stop()
        for part in (0, size // 2):
            with self.subTest(part=part):
                reserve.unlink()
                with open(reserve, "wb") as f:
                    if part:
                        os.posix_fallocate(f.fileno(), 0, part)
                    f.truncate(size)
                self.assertLess(holds(), size)
                self.runner.start()
                self.assertTrue(self.server.wait(lambda: holds() >= size, 60), f"{holds()} bytes\n{self.runner.said()}")
                self.runner.stop()


class Ends(Case):
    """How a job ends that does not go to its last step."""

    def test_cancel(self):
        began = time.monotonic()
        job = self.running([
            step("trap 'echo asked to stop; exit 1' INT; echo now; while true; do sleep 0.1; done"),
            step("echo never"), step("echo tidy", **{"if": "always()"}), step("echo it was ${{ job.status }}", **{"if": "cancelled()"}), step("echo not me", **{"if": "failure()"})])
        job.cancel = True
        self.done(job)
        self.assertLess(time.monotonic() - began, 60)
        self.assertEqual(job.end["result"], "cancelled")
        for wanted in ("asked to stop", "\ntidy", "\nit was cancelled"):
            self.assertIn(wanted, job.text())
        self.assertNotIn("\nnever", job.text())
        self.assertNotIn("\nnot me", job.text())
        self.assertEqual([job.steps[i]["result"] for i in range(1, 6)], ["cancelled", "skipped", "success", "success", "skipped"])
        self.assert_clean()

    def test_cancel_what_does_not_listen(self):
        job = self.running([step("trap '' INT TERM; (trap '' INT TERM; while true; do sleep 0.2; done) & echo now; while true; do sleep 0.2; done"), step("ps -o args | grep -c '[s]leep 0.2' || true", **{"if": "always()"})])
        job.cancel = True
        self.done(job)
        self.assertEqual(job.end["result"], "cancelled")
        self.assertTrue(job.text().split("The job is over")[0].rstrip().endswith("\n0"), job.text())

    def test_time_of_a_step_and_of_a_job(self):
        job = self.do([step("sleep 60", **{"timeout-minutes": "0.02", "continue-on-error": True}), step("echo went on")])
        self.assertIn("took longer than it may", job.text())
        self.assertIn("\nwent on", job.text())
        job = self.do([step("sleep 60"), step("echo last words", **{"if": "always()"})], result="failure", timeout_ms=6000)
        self.assertEqual(job.end["reason"], "too-long")
        self.assertIn("\nlast words", job.text())

    def test_what_a_step_left_running(self):
        job = self.do([step("(sleep 300; echo no) & echo started"), step("echo next")])
        self.assertIn("\nnext", job.text())
        self.assert_clean()

    def test_the_server_does_not_want_it_any_more(self):
        job = self.running([step("echo now; sleep 300")])
        job.unwanted = True
        self.assert_clean()
        self.assertEqual(job.finishes, 0)


class Crashes(Ends):
    """Processes that are killed, and connections that are cut. No job begins twice, and no line is missing or twice."""

    test_cancel = test_cancel_what_does_not_listen = test_time_of_a_step_and_of_a_job = None
    test_what_a_step_left_running = test_the_server_does_not_want_it_any_more = None

    COUNT = "i=0; while [ $i -lt 60 ]; do echo count $i; i=$((i+1)); sleep 0.05; done"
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
        self.runner.stop(signal.SIGKILL)
        owner = self.runner.identity()
        left = f"bs-{owner}-12-old"
        podman("volume", "create", f"--label=org.blood-source.runner={owner}", "--label=org.blood-source.job=12", left)
        # An image without a name, as a build leaves it.
        image = podman("build", "--quiet", f"--label=org.blood-source.runner={owner}", "--label=org.blood-source.job=12", "--file=-", text="FROM scratch\nENV WHO=left\n")
        self.runner.start()
        self.assertTrue(self.server.wait(lambda: self.runner.said().count("The runner is ready") == 2, 60), self.runner.said())
        self.assertNotIn(left, "\n".join(self.runner.left()).splitlines())
        self.assertNotEqual(subprocess.run([PODMAN, *storage(), "image", "exists", image]).returncode, 0)
        for job in jobs:
            self.let_go(job)
        for job in jobs:
            self.done(job)
            self.assertEqual(job.end["result"], "success", job.text())
            self.assert_counted(job)
        self.assert_clean()

    def test_jobs_do_not_reach_each_other(self):
        # One hears itself, the other hears its service by name. Each then tries the other's listener by address.
        hears = f"nc -lk -p 18888 -e echo heard & until nc -w2 $(hostname -i) 18888 </dev/null; do sleep 0.1; done; echo at $(hostname -i); echo now; {self.WAIT}"
        dns = 'nslookup -type=A peer "$dns" && echo udp-open; nc -w3 "$dns" 53 </dev/null && echo tcp-open; true'
        one = self.running([step(hears + "; nc -w3 $(cat /workspace/peer) 18888 </dev/null || echo refused; dns=$(cat /workspace/dns); " + dns)])
        address = re.search(r"^at ([0-9.]+)$", one.text(), re.MULTILINE)[1]
        service = {"image": "localhost/test-alpine", "entrypoint": ["nc"], "cmd": ["-lk", "-p", "18888", "-e", "hostname", "-i"],
                   "options": "--health-cmd 'nc -w2 localhost 18888 </dev/null'"}
        resolver = """dns=$(awk '/^nameserver /{print $2; exit}' /etc/resolv.conf); echo dns "$dns" """
        other = self.running([step(f"nc -w2 peer 18888 </dev/null; nc -w3 {address} 18888 </dev/null || echo refused; {resolver}; {dns}; echo now; {self.WAIT}")],
                             body={"services": {"peer": service}})
        peer = re.search(r"^([0-9.]+)$", other.text(), re.MULTILINE)[1]
        # Netavark 1.4 removes a shared rule when the last container of a third network goes away.
        third = f"third-{self.server.port}"
        podman("network", "create", "--opt=isolate=true", third)
        try:
            podman("run", "--rm", f"--network={third}", "localhost/test-alpine", "true")
        finally:
            podman("network", "rm", third)
        work = self.runner.data / "rooms" / str(one.id) / "work"
        (work / "peer").write_text(peer)
        gateway = re.search(r"^dns ([0-9.]+)$", other.text(), re.MULTILINE)[1]
        (work / "dns").write_text(gateway)
        # Older name servers listen on UDP only. Check every transport that is actually listening.
        listeners = podman("unshare", "--rootless-netns", "ss", "-Hln", "-t", "sport = :53")
        own = ["udp-open", "tcp-open"] if f"{gateway}:53" in listeners.split() else ["udp-open"]
        self.let_go(one)
        self.done(one)
        self.let_go(other)
        self.done(other)
        for job in (one, other):
            self.assertEqual(job.end["result"], "success", job.text())
            self.assertIn("\nrefused", job.text())
        for job, expected in ((other, own), (one, [])):
            self.assertEqual([line for line in job.text().splitlines() if line.endswith("-open")], expected, job.text())
        self.assertIn("no servers could be reached", one.text())
        self.assertIn("\nheard", one.text())
        self.assertNotIn(f"\n{peer}\n", one.text())
        self.assertNotIn("\nheard", other.text())
        self.assert_clean()

    def test_service_stopped_and_job_goes_on_alone(self):
        job = self.running([step(self.WAIT_THEN_COUNT)])
        began = time.monotonic()
        self.assertEqual(self.runner.stop(signal.SIGTERM), 0)
        self.assertLess(time.monotonic() - began, 8)
        self.let_go(job)
        self.done(job)
        self.assert_counted(job)
        self.assertEqual(job.end["result"], "success")

    def test_job_killed(self):
        job = self.running([step("echo now; sleep 300"), step("echo never")])
        pid = self.runner.job_processes()[job.id]
        os.kill(pid, signal.SIGKILL)
        self.done(job)
        self.assertEqual((job.end["result"], job.end["reason"]), ("failure", "lost"))
        self.assertIn("The runner was interrupted", job.text())
        self.assertEqual(job.steps[1]["result"], "failure")
        self.assertEqual(job.steps[2]["result"], "skipped")
        self.assert_clean()

    def test_both_killed_as_when_the_machine_goes_down(self):
        job = self.running([step("echo now; sleep 300")])
        self.runner.stop(signal.SIGKILL)
        os.kill(self.runner.job_processes()[job.id], signal.SIGKILL)
        waiting = self.server.add(given([step("echo the next one")]))
        self.runner.start()
        self.done(job)
        self.assertEqual(job.end["reason"], "lost")
        self.done(waiting)
        self.assertEqual(waiting.end["result"], "success")
        self.assert_clean()

    def assert_lost(self, job):
        self.assertEqual((job.end["result"], job.end["reason"]), ("failure", "lost"), job.text())
        self.assertIn(job.starts, (0, 1))
        if not job.starts:
            # Only recovery can have written anything before the server heard "start".
            self.assertEqual(job.steps, {})
            self.assertTrue(job.lines)
            for _, number, text in job.lines:
                self.assertEqual(number, 0)
                self.assertIn("The runner was interrupted", text)

    def test_killed_before_the_server_hears_start(self):
        # job.json commits the runner to this attempt. Keep the server from hearing "start" until the process dies.
        self.server.trouble("/start$", "before", 1_000_000)
        job = self.server.add(given([step("echo never")]))
        saved = self.runner.data / "jobs" / str(job.id) / "job.json"
        self.assertTrue(self.server.wait(saved.is_file, 60), self.runner.said())
        os.kill(self.runner.job_processes()[job.id], signal.SIGKILL)
        self.assertTrue(self.server.wait(lambda: job.end is not None, 90), self.runner.said())
        self.assertEqual(job.starts, 0)
        self.assert_lost(job)
        self.assertEqual(self.server.wrong, [])
        self.assert_clean()

    def test_killed_again_and_again(self):
        """Whenever it happens: every job begins once at most, ends once, and nothing is left."""
        import random
        choose = random.Random(7)
        jobs = [self.server.add(given([step("for i in 1 2 3 4 5; do echo count $i; sleep 0.1; done")])) for _ in range(6)]
        for _ in range(10):
            time.sleep(choose.uniform(0.05, 1.5))
            if choose.random() < 0.5:
                for pid in list(self.runner.job_processes().values())[:1]:
                    try:
                        os.kill(pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
            else:
                self.runner.stop(signal.SIGKILL)
                self.runner.start()
        for job in jobs:
            self.assertTrue(self.server.wait(lambda job=job: job.end is not None, 90), self.runner.said())
            counted = [line[2] for line in job.lines if line[2].startswith("count ")]
            self.assertEqual(counted, [f"count {i}" for i in range(1, len(counted) + 1)])
            if job.end["result"] == "success":
                self.assertEqual((job.starts, len(counted)), (1, 5))
            else:
                self.assert_lost(job)
        self.assertEqual(self.server.wrong, [])
        self.assert_clean()

    def test_connections_that_are_cut(self):
        self.survive("before", "after")

    def test_answers_that_are_not_of_the_server(self):
        self.survive("busy", "proxy")

    def survive(self, *troubles):
        for path in ("claim", "start", "lines", "steps", "finish"):
            for how in troubles:
                self.server.trouble(path + "$", how)
        job = self.server.add(given([step(self.COUNTING)]))
        self.assertTrue(self.server.wait(lambda: job.end is not None, 150), self.runner.said())
        self.assertEqual(job.end["result"], "success")
        self.assert_counted(job)
        self.assertEqual(self.server.wrong, [])
        self.assert_clean()

    def test_the_log_is_full(self):
        job = self.running([step(self.WAIT_THEN_COUNT), step("echo to the end")])
        job.is_full = True
        self.let_go(job)
        self.done(job)
        self.assertEqual(job.end["result"], "success")
        self.assertEqual(job.end["lines"], len(job.lines))
        self.assert_clean()

    def test_very_many_short_lines(self):
        """More than the server takes at once, and more than one look into the spool shows."""
        job = self.server.add(given([step("yes '' | head -n 60000; seq 1 90000")]))
        self.assertTrue(self.server.wait(lambda: job.end is not None, 150), self.runner.said())
        self.assertEqual(job.end["result"], "success")
        said = [line[2] for line in job.lines]
        self.assertEqual([word for word in said if word.isdigit()], [str(n) for n in range(1, 90001)])
        self.assertGreaterEqual(said.count(""), 60000)
        self.assertEqual(job.end["lines"], len(job.lines))
        self.assertEqual(self.server.wrong, [])

    def test_a_job_that_prints_without_a_pause_says_that_it_is_there(self):
        """The server does not count lines as a sign of life."""
        job = self.running([step("echo now; i=0; while [ $i -lt 1000 ]; do echo $i; i=$((i+1)); sleep 0.1; done")])
        self.assertTrue(self.server.wait(lambda: job.beats > 0, 90), self.runner.said())
        self.assertIsNone(job.end)
        job.cancel = True
        self.done(job)

    def test_lines_fail_and_signs_of_life_do_not(self):
        job = self.running([step(self.COUNTING), step("sleep 600")])
        self.server.trouble("/lines$", "busy", 1_000_000)
        begun = job.beats
        self.assertTrue(self.server.wait(lambda: job.beats > begun + 1, 90), self.runner.said())
        job.cancel = True
        with self.server.lock:
            self.server.troubles.clear()
        self.done(job)
        self.assertEqual(job.end["result"], "cancelled", job.text())

    def test_cancelled_before_it_began(self):
        service = {"image": "localhost/test-alpine", "entrypoint": ["sh"], "cmd": ["-c", "echo the service ran; exit 1"]}
        with self.server.lock:
            job = self.server.add(given([step("echo I ran")], body={"services": {"db": service}}))
            job.cancel = True
        self.done(job)
        self.assertNotIn("service", job.text())
        self.assertEqual(job.end["result"], "cancelled", job.text())
        self.assertNotIn("\nI ran", job.text())

    def test_the_server_lost_lines(self):
        job = self.running([step(self.COUNTING), step(f"{self.WAIT}; echo to the end")])
        self.assertTrue(self.server.wait(lambda: len(job.lines) > 30, 60), self.runner.said())
        with self.server.lock:
            del job.lines[5:]
        self.let_go(job)
        self.done(job)
        self.assert_counted(job)

    def wait_for_end(self, job):
        saved = self.runner.data / "jobs" / str(job.id) / "end.json"
        end = time.monotonic() + 40
        while not saved.exists():
            if time.monotonic() >= end:
                self.fail(f"job {job.id} did not save its end\n{waiting.state(None, self.runner.process)}\n{self.runner.said()[-5000:]}")
            time.sleep(0.1)

    def test_server_away_for_a_while(self):
        job = self.running([step(self.WAIT_THEN_COUNT), step("echo done > /workspace/x; echo and on")])
        self.server.down()
        self.let_go(job)
        # The job goes on meanwhile, to its end.
        self.wait_for_end(job)
        self.server.up()
        self.done(job)
        self.assert_counted(job)
        self.assertIn("\nand on", job.text())

    def test_killed_when_only_the_end_was_missing(self):
        job = self.running([step(f"echo now; {self.WAIT}; echo last")])
        self.server.down()
        self.let_go(job)
        self.wait_for_end(job)
        os.kill(self.runner.job_processes()[job.id], signal.SIGKILL)
        self.server.up()
        self.done(job)
        self.assertEqual(job.end["result"], "success")
        self.assertIn("\nlast", job.text())


class Hostile(Case):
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

    def test_limits(self):
        if WORLD.missing:
            self.skipTest("this machine has no limits")
        job = self.do([step("cat /sys/fs/cgroup/memory.max /sys/fs/cgroup/pids.max"), step("tail /dev/zero", id="eats", **{"continue-on-error": True}), step("echo ${{ steps.eats.outcome }}")])
        self.assertIn("\n1073741824\n2048", job.text())
        self.assertIn("\nfailure", job.text())


class Places(Case):
    slots = 2

    def test_no_more_jobs_at_once_than_there_are_places(self):
        # Hold both places. The server counts at every start so it cannot miss a short overlap.
        jobs = [self.running([step(f"echo now; {self.WAIT}")]) for _ in range(2)]
        jobs += [self.server.add(given([step("echo now")])) for _ in range(3)]
        for job in jobs[:2]:
            self.let_go(job)
        for job in jobs:
            self.done(job)
        self.assertEqual(self.server.most_running, 2)
        self.assertEqual([j.starts for j in jobs], [1] * 5)
        self.assertEqual({j.end["result"] for j in jobs}, {"success"})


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


class Caches(Case):
    def cached(self, write, read, key="deps-1", restore="", **more):
        use = {"path": "stuff", "key": key}
        if restore:
            use["restore-keys"] = restore
        return self.do([
            {"uses": f"actions/cache@{ACTIONS['cache']}", "id": "c", "with": use},
            step("echo 'hit=[${{ steps.c.outputs.cache-hit }}]' had=[$(cat stuff/file 2>/dev/null || true)]; mkdir -p stuff; head -c 3000000 /dev/urandom > stuff/large; echo made by ${{ github.sha }} > stuff/file"),
        ], labels=("node",), cache={"repository": more.pop("repository", "12"), "write": write, "read": read}, **more)

    def test_between_jobs(self):
        self.server.use_repository("actions/cache", WORLD.actions / "cache")
        main, feature, outside = "refs/heads/main", "refs/heads/feature", "refs/pull/3/merge"
        first = self.cached(main, [main])
        self.assertIn("had=[]", first.text())
        self.assertNotRegex(first.text(), r"##\[(warning|error)\]")
        again = self.cached(main, [main])
        self.assertIn("hit=[true]", again.text())
        self.assertIn(f"had=[made by {'a' * 40}]", again.text())
        # Another branch reads that of the default branch, and writes for itself.
        other = self.cached(feature, [feature, main], key="deps-2", restore="deps-", github={"sha": "b" * 40})
        self.assertIn(f"had=[made by {'a' * 40}]", other.text())
        self.assertNotIn("hit=[true]", other.text())
        # The default branch does not see what the other one wrote, and neither does another repository.
        self.assertIn(" had=[]", self.cached(main, [main], key="deps-2", github={"sha": "c" * 40}).text())
        self.assertNotIn("hit=[true]", self.cached(main, [main], repository="13").text())
        self.assertNotIn("hit=[true]", self.cached(outside, [outside], key="deps-2").text())
        self.assert_clean()


class SmallCaches(Caches):
    tables = '[caches]\nsize = "20m"\nrepository_size = "7m"\n'
    test_between_jobs = None

    def kept(self):
        return sorted(json.loads(f.read_text())["key"] for f in (self.runner.data / "caches").rglob("*.json"))

    def test_the_oldest_makes_room(self):
        self.server.use_repository("actions/cache", WORLD.actions / "cache")
        main = "refs/heads/main"
        # Three million bytes each, that no archive makes smaller.
        for key in ("one", "two"):
            self.cached(main, [main], key=key)
        self.assertEqual(self.kept(), ["one", "two"])
        self.assertIn("hit=[true]", self.cached(main, [main], key="one").text())
        self.cached(main, [main], key="three")
        self.assertEqual(self.kept(), ["one", "three"])
        # What does not fit at all is refused, and the job goes on. Nothing half is left behind.
        job = self.do([
            {"uses": f"actions/cache@{ACTIONS['cache']}", "with": {"path": "stuff", "key": "huge"}}, step("mkdir stuff; head -c 9000000 /dev/urandom > stuff/large"),
        ], labels=("node",), cache={"repository": "12", "write": main, "read": [main]})
        self.assertIn("larger than this runner allows", job.text())
        self.assertEqual(self.kept(), ["one", "three"])
        self.assertEqual([f.name for f in (self.runner.data / "caches").rglob("*.part")], [])


class UnfinishedCaches(Case):
    tables = '[caches]\nsize = "20m"\nrepository_size = "7m"\n'
    MAIN = "refs/heads/main"
    # Begins to save entries of so many bytes, says how that went, and does not finish.
    SEND = """
        const base = process.env.ACTIONS_CACHE_URL + '_apis/artifactcache/caches';
        const send = async size => {
            const json = {'Content-Type': 'application/json'};
            const made = await (await fetch(base, {method: 'POST', headers: json, body: JSON.stringify({key: 'k' + Math.random(), version: 'v'})})).json();
            const said = await fetch(base + '/' + made.cacheId, {method: 'PATCH', headers: {'Content-Range': `bytes 0-${size - 1}/*`, 'Content-Type': 'application/octet-stream'}, body: new Uint8Array(size)});
            console.log('sent', said.status, size);
            if (said.status === 507) console.log(await said.text());
        };
        (async () => { for (const size of [%s]) await send(size); console.log('now'); })();"""

    def parts(self):
        return [f.name for f in (self.runner.data / "caches").rglob("*.part")]

    def sending(self, sizes, *more, repository="12"):
        # Only actions are told where the caches are.
        name = f"tools/send{repository}"
        self.server.add_repository(name, {"action.yml": "runs: {using: node24, main: main.js}", "main.js": self.SEND % sizes})
        return self.running([{"uses": name + "@v1"}, step(self.WAIT), *more], labels=("node",), cache={"repository": repository, "write": self.MAIN, "read": [self.MAIN]})

    def test_they_go_with_their_job(self):
        job = self.sending("3000000")
        self.assertEqual(len(self.parts()), 1)
        self.let_go(job)
        self.done(job)
        self.assertEqual(self.parts(), [])

    def test_they_go_when_the_job_is_killed(self):
        job = self.sending("3000000")
        os.kill(self.runner.job_processes()[job.id], signal.SIGKILL)
        self.done(job)
        self.assert_clean()
        self.assertEqual(self.parts(), [])

    def test_they_go_when_the_runner_starts(self):
        job = self.sending("3000000")
        [part] = (self.runner.data / "caches").rglob("*.part")
        self.runner.stop()
        for name in ("999-5.part", "77.part"):
            (part.parent / name).write_bytes(b"left")
        self.runner.start()
        self.assertTrue(self.server.wait(lambda: self.runner.said().count("The runner is ready") == 2, 60), self.runner.said())
        # That of the job that goes on is needed.
        self.assertEqual(self.parts(), [part.name])
        self.let_go(job)
        self.done(job)
        self.assertEqual(self.parts(), [])

    def test_all_together_have_a_limit(self):
        first = self.sending("4000000, 4000000")
        self.assertIn("sent 204 4000000\nsent 507 4000000", first.text())
        self.assertIn("Too much is being saved at the same time", first.text())
        # Those of other repositories count too.
        second = self.sending("4000000, 2000000", repository="13")
        self.assertIn("sent 507 4000000", second.text())
        self.assertIn("sent 204 2000000", second.text())
        for job in (first, second):
            self.let_go(job)
        for job in (first, second):
            self.done(job)
        self.assertEqual(self.parts(), [])


def reach(test, port):
    """Lets containers reach what listens at this port of the machine, until the test is over. Answers its address for them."""
    # Without any container in a network, Podman 4.9 takes its own away.
    name = f"way-{port}"
    podman("network", "create", name)
    test.addCleanup(podman, "network", "rm", "--force", "--time=0", name)
    podman("run", "--detach", f"--network={name}", f"--name={name}", "localhost/test-alpine", "sleep", "1800")
    path = Path(tempfile.mkdtemp(dir=WORLD.temporary)) / "way"
    listener = bridge(path, port)
    test.addCleanup(listener.close)
    words = [PODMAN, *storage(), "unshare", "--rootless-netns", sys.executable, str(Path(__file__).with_name("fake_server.py")), str(path), str(port)]
    there = subprocess.Popen(words, stdout=subprocess.PIPE, stdin=subprocess.PIPE)
    test.addCleanup(there.communicate)
    test.assertEqual(there.stdout.readline(), b"ready\n")
    return f"http://{FORWARD}:{port}"


class RealActions(Case):
    """The actions that nearly every workflow uses, from GitHub, and a real server for logs and artifacts."""

    def test_checkout_and_artifacts(self):
        from accounts import run as accounts
        from logs.jobs import Jobs
        accounts.BINARY = str(BINARY)
        (self.directory / "real").mkdir()
        real = Jobs(self.directory / "real")
        self.addCleanup(real.close)
        tokens = [job.token for job in real.furnish(2)]
        real.start()
        self.server.behind = real.server.address
        address = reach(self, self.server.port)
        for name in ("checkout", "upload-artifact", "download-artifact"):
            self.server.use_repository(f"actions/{name}", WORLD.actions / name)
        commit = self.server.add_repository("erin/orchard", {"trees.txt": "apple\n", "deep/er.txt": "pear\n"}, private=True)
        more = {"labels": ("node",), "server_url": address, "results_url": address, "may_see": "erin/orchard",
                "github": {"sha": commit, "run_id": "1", "retention_days": "90", "repository_id": "1"}}
        checkout = {"uses": f"actions/checkout@{ACTIONS['checkout']}"}

        first = self.done(self.server.add(given([
            checkout, step("cat trees.txt; git log --format=%H; head -c 9000000 /dev/urandom > deep/large; sha256sum deep/large; echo $GITHUB_SERVER_URL"),
            {"uses": f"actions/upload-artifact@{ACTIONS['upload-artifact']}", "id": "up", "with": {"name": "harvest", "path": "deep"}},
            step("echo number=${{ steps.up.outputs.artifact-id }}"),
        ], **more), tokens[0]))
        self.assertEqual(first.end["result"], "success", first.text())
        for wanted in ("\napple", commit, f"\n{address}\n"):
            self.assertIn(wanted, first.text())
        self.assertRegex(first.text(), r"number=\d")
        second = self.done(self.server.add(given([
            {"uses": f"actions/download-artifact@{ACTIONS['download-artifact']}", "with": {"name": "harvest", "path": "deep"}}, step("sha256sum deep/large; cat deep/er.txt"),
        ], **more), tokens[1]))
        self.assertEqual(second.end["result"], "success", second.text())
        [large] = {line for line in first.text().splitlines() if line.endswith("  deep/large")}
        self.assertIn(large, second.text())
        self.assertIn("\npear", second.text())
        for job in (first, second):
            self.assertNotIn(job.token, job.text())
            self.assertNotRegex(job.text(), r"sig=\w")
            self.assertNotIn("Actions.Results", job.text())
        # The real server has the same lines.
        self.assertEqual([line[3] for line in real_log(real, 1)], [line[2] for line in first.lines])
        self.assert_clean()


def real_log(real, number):
    from logs.jobs import Job
    return Job(real, number, "x").log()


def main():
    global BINARY, WORLD
    words = sys.argv[1:]
    if words and Path(words[0]).is_file():
        BINARY = Path(words.pop(0)).resolve()
    if not PODMAN:
        if os.environ.get("PODMAN") == "required":
            sys.exit("Podman is missing, and PODMAN=required")
        print("SKIPPED: the runner was not tested, because there is no podman")
        return 0
    WORLD = World()
    try:
        WORLD.prepare()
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
