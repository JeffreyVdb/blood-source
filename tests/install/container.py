#!/usr/bin/env python3
"""Tests compose.yaml and the image: people, Git over HTTP and SSH, stops, backup, upgrade and restore.

    tests/install/container.py --compose "docker compose" --engine docker --image NEW [--old OLD_IMAGE]

The upgrade and the way back are the commands of docs/INSTALL.md, read from there. Only names are other ones,
"docker" is the engine under test, and instead of pulling and building there is NEW.

NEW and OLD_IMAGE are images made with the Containerfile. With OLD_IMAGE the test begins with that one and
upgrades. It uses free ports of 127.0.0.1 and a project of its own, and removes what it made.
"""

import argparse
import errno
import itertools
import json
import os
import re
import subprocess
import shutil
import socket
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROJECT = f"bs3b-install-{os.getpid()}"
FORGED = "203.0.113.77"


def published_port():
    """Compose binds without reuse and recreates the containers with the same ports.

    Keep an abstract socket for the life of the project, even across down/up.
    Stay outside the range Linux uses for outbound connections.
    """
    first, last = map(int, Path("/proc/sys/net/ipv4/ip_local_port_range").read_text().split())
    with socket.socket() as probe:
        for port in itertools.chain(range(1024, first), range(last + 1, 65536)):
            lease = socket.socket(socket.AF_UNIX)
            try:
                lease.bind(f"\0blood-source-compose-{port}")
                probe.bind(("127.0.0.1", port))
                return lease, port
            except OSError as error:
                lease.close()
                if error.errno not in (errno.EADDRINUSE, errno.EACCES):
                    raise
    raise AssertionError("no loopback port available outside the ephemeral range")


class Compose:
    def __init__(self, asked, home):
        self.words, self.engine = asked.compose.split(), asked.engine.split()
        self.http_lease, self.port = published_port()
        self.ssh_lease, self.ssh_port = published_port()
        # A directory as somebody has it after cloning, where commands may write to .env.
        self.site = home / "site"
        self.site.mkdir()
        shutil.copy(ROOT / "compose.yaml", self.site)
        self.image = f"localhost/{PROJECT}"
        self.new = asked.image
        self.env = {**os.environ, "BLOOD_SOURCE_IMAGE": self.image, "BLOOD_SOURCE_PORT": str(self.port), "BLOOD_SOURCE_SSH_PORT": str(self.ssh_port), "COMPOSE_PROFILES": "ssh"}
        self.web = f"http://localhost:{self.port}"
        self.git_env = {
            "PATH": os.environ["PATH"], "HOME": str(home), "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0",
            "GIT_AUTHOR_NAME": "Ada", "GIT_AUTHOR_EMAIL": "ada@example.org", "GIT_COMMITTER_NAME": "Ada", "GIT_COMMITTER_EMAIL": "ada@example.org",
            "GIT_SSH_COMMAND": f"ssh -F none -i {home}/key -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile={home}/known -o LogLevel=ERROR",
        }

    def run(self, *words, ok=True, **more):
        r = subprocess.run([str(w) for w in words], stdin=None if "input" in more else subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           text=True, timeout=300, **more)
        assert ok is None or (r.returncode == 0) == ok, f"{words} ended with {r.returncode}:\n{r.stdout[-3000:]}{r.stderr[-3000:]}"
        return r

    def __call__(self, *words, **more):
        return self.run(*self.words, "-p", PROJECT, *words, cwd=self.site, env=self.env, **more)

    def server(self, *words, **more):
        """A command of the program, in the container of the server."""
        return self("exec", "-T", "blood-source", "blood-source", *words, **more).stdout

    def logs(self, service="blood-source"):
        r = self("logs", service)
        return r.stdout + r.stderr

    def container(self, service="blood-source"):
        names = self.run(*self.engine, "ps", "--all", "--filter", f"name={PROJECT}", "--format", "{{.Names}}").stdout.split()
        return next(n for n in names if re.fullmatch(rf"{PROJECT}[-_]{service}[-_]1", n))

    def ask(self, path, token=None, body=None, **headers):
        request = urllib.request.Request(self.web + path, data=None if body is None else json.dumps(body).encode(), headers=headers)
        if token:
            request.add_header("Authorization", "token " + token)
        try:
            with urllib.request.urlopen(request, timeout=10) as answer:
                return answer.status, answer.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()
        except OSError:
            return None, ""

    def up(self, image):
        self.run(*self.engine, "tag", image, self.image)
        began = time.monotonic()
        self("up", "-d", "--no-build", "--force-recreate", "blood-source")
        self.wait_until(lambda: self.ask("/readyz")[0] == 200)
        return time.monotonic() - began

    def wait_until(self, true, seconds=60):
        end = time.monotonic() + seconds
        while not true():
            assert time.monotonic() < end, "waited in vain"
            time.sleep(0.1)

    def documented(self, number, backup=""):
        """Runs one of the blocks of commands about upgrades in docs/INSTALL.md, as it stands there."""
        text = (ROOT / "docs/INSTALL.md").read_text()
        text = text[text.index("### Upgrade the container"):]
        block = re.findall(r"```sh\n(.*?)```", text[:text.index("\n### ", 5)], re.S)[number]
        block = re.sub(r"blood-source-\d{8}T\d{9}Z", Path(backup).name, block)
        block = block.replace("localhost/blood-source", self.image).replace("blood-source_data", f"{PROJECT}_data")
        tools = self.site / ".tools"
        tools.mkdir(exist_ok=True)
        engine, compose = ([shutil.which(w[0]), *w[1:]] for w in (self.engine, self.words))
        (tools / "docker").write_text(f"""#!/bin/sh
if [ "$1 $2" = "compose build" ]; then exec {' '.join(engine)} tag {self.new} {self.image}; fi
if [ "$1" = compose ]; then shift; exec {' '.join(compose)} -p {PROJECT} "$@"; fi
exec {' '.join(engine)} "$@"
""")
        (tools / "git").write_text('#!/bin/sh\n[ "$*" = pull ]\n')
        for tool in tools.iterdir():
            tool.chmod(0o755)
        r = self.run("bash", "-c", block, cwd=self.site, env={**self.env, "PATH": f"{tools}:{os.environ['PATH']}"})
        return r.stdout + r.stderr

    def git(self, *words, **more):
        return self.run("git", *words, env=self.git_env, **more).stdout


def the_first_administrator(c, image):
    """From nothing to signed in, with the link in the log, as it works from this machine."""
    c.up(image)
    link = re.findall(r"url=(\S+/setup#[0-9A-Z-]+)", c.logs())[-1]
    assert link.startswith(c.web + "/setup#"), link
    body = {"code": link.split("#")[1], "name": "ada", "password": "a good long password"}
    status, text = c.ask("/api/blood-source/v1/setup", body=body, Origin=c.web)
    assert status == 201 and json.loads(text)["name"] == "ada", (status, text)
    assert c.ask("/api/blood-source/v1/setup", body=body, Origin=c.web)[0] == 403

    def seen():
        """The address that the server believes, for somebody who claims another one."""
        forged = {"X-Forwarded-For": FORGED, "X-Real-IP": FORGED, "Forwarded": f"for={FORGED}"}
        answer = urllib.request.urlopen(urllib.request.Request(
            c.web + "/api/blood-source/v1/session", json.dumps({"name": "ada", "password": body["password"]}).encode(), {"Origin": c.web, **forged}), timeout=10)
        cookie = answer.headers["Set-Cookie"].split(";")[0]
        status, text = c.ask("/api/blood-source/v1/sessions", Cookie=cookie)
        assert status == 200 and "address" in text, text
        return text

    assert FORGED not in seen(), "anybody can choose the address they seem to have"
    # As docs/INSTALL.md says for a proxy on the host: its connections come from the network of the containers.
    network = json.loads(c.run(*c.engine, "network", "inspect", f"{PROJECT}_default").stdout)[0]
    c.env["BLOOD_SOURCE_HTTP_TRUSTED_PROXIES"] = network["subnets"][0]["subnet"] if "subnets" in network else network["IPAM"]["Config"][0]["Subnet"]
    c.up(image)
    assert FORGED in seen(), "the proxy is not believed"
    del c.env["BLOOD_SOURCE_HTTP_TRUSTED_PROXIES"]
    c("down", "--volumes")


def test(c, asked, home):
    c.env["BLOOD_SOURCE_MEMORY"] = "1600m"
    print(f"        the first answer came after {c.up(asked.old or asked.image):.1f} s")
    c.server("admin", "person", "create", "ada", "--admin", "--email", "ada@example.org", "--password-stdin", input="a good long password")
    token = c.server("admin", "token", "create", "ada", "--name", "t", "--scopes", "all").strip().splitlines()[-1]
    status, text = c.ask("/api/v1/user/repos", token, {"name": "engine", "private": True})
    assert status == 201 and json.loads(text)["clone_url"] == f"{c.web}/ada/engine.git", text
    assert json.loads(text)["ssh_url"] == f"ssh://git@localhost:{c.ssh_port}/ada/engine.git", text

    limits = json.loads(c.run(*c.engine, "inspect", c.container()).stdout)[0]["HostConfig"]
    assert limits["Memory"] == 1600 * 1024 * 1024, limits["Memory"]
    # Everything is locked down as compose.yaml says.
    who = c("exec", "-T", "blood-source", "cat", "/proc/1/status", "/proc/self/status").stdout
    assert "CapBnd:\t0000000000000000" in who and "NoNewPrivs:\t1" in who and re.search(r"Uid:\t970\t970\t970\t970", who), who
    c("exec", "-T", "blood-source", "touch", "/usr/bin/x", ok=False)
    c("exec", "-T", "blood-source", "touch", "/etc/x", ok=False)

    work = home / "work"
    c.git("init", "-q", "-b", "main", work)
    (work / "file").write_bytes(os.urandom(300_000))
    c.git("-C", work, "add", ".")
    c.git("-C", work, "commit", "-q", "-m", "One")
    http = c.web.replace("//", f"//x:{token}@") + "/ada/engine"
    c.git("-C", work, "push", "-q", http, "main")

    # Git over SSH, with the second container.
    c("up", "-d", "--no-build", "ssh")
    c.run("ssh-keygen", "-q", "-N", "", "-t", "ed25519", "-f", home / "key")
    c("exec", "-T", "blood-source", "sh", "-c", "cat > /tmp/key.pub", input=(home / "key.pub").read_text())
    c.server("admin", "key", "add", "ada", "/tmp/key.pub")
    ssh = f"ssh://git@localhost:{c.ssh_port}/ada/engine"
    c.wait_until(lambda: "Server listening" in c.logs("ssh"), 30)
    c.git("clone", "-q", ssh, home / "over-ssh")
    c.git("-C", work, "commit", "-q", "--allow-empty", "-m", "Two")
    c.git("-C", work, "push", "-q", ssh, "main")
    refused = c.run("ssh", "-F", "none", "-i", home / "key", "-p", c.ssh_port, "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=no",
                    "-o", f"UserKnownHostsFile={home}/known", "git@localhost", "id", ok=None)
    assert "uid=" not in refused.stdout and refused.returncode != 0, refused
    head = c.git("-C", work, "rev-parse", "HEAD").strip()

    def there():
        assert c.git("ls-remote", http, "refs/heads/main").split()[0] == head
        assert c.git("ls-remote", ssh, "refs/heads/main").split()[0] == head
        assert c.ask("/api/v1/repos/ada/engine")[0] == 404 and c.ask("/api/v1/repos/ada/engine", token)[0] == 200
        assert "No problems found." in c.server("doctor", "--full")

    there()
    # It stops when it is told to, and at once if nobody uses it.
    began = time.monotonic()
    c("stop", "blood-source")
    took = time.monotonic() - began
    assert "serve: stopped" in c.logs() and took < 15, took
    print(f"        stopped in {took:.1f} s")
    c.up(asked.old or asked.image)
    c.run(*c.engine, "kill", "--signal", "KILL", c.container())
    c.wait_until(lambda: c.ask("/readyz")[0] is None, 10)
    c.up(asked.old or asked.image)
    there()

    # The upgrade, while somebody pushes all the time.
    old_id = json.loads(c.run(*c.engine, "inspect", c.container()).stdout)[0]["Image"]
    acknowledged, stop = {}, threading.Event()

    def pushing():
        c.git("clone", "-q", work, home / "pushing")
        while not stop.is_set():
            name = f"refs/heads/p{len(acknowledged)}"
            c.git("-C", home / "pushing", "commit", "-q", "--allow-empty", "-m", name)
            new = c.git("-C", home / "pushing", "rev-parse", "HEAD").strip()
            if c.run("git", "-C", home / "pushing", "push", "-q", "--force", http, f"HEAD:{name}", env=c.git_env, ok=None).returncode == 0:
                acknowledged[name] = new
            else:
                time.sleep(0.05)

    def all_of(wanted):
        refs = dict(reversed(line.split()) for line in c.git("ls-remote", http, "refs/heads/p*").splitlines())
        missing = {name for name in wanted if refs.get(name) != wanted[name]}
        assert not missing, f"{len(missing)} of {len(wanted)} acknowledged pushes are gone"

    pusher = threading.Thread(target=pushing)
    pusher.start()
    try:
        c.wait_until(lambda: len(acknowledged) > 5)
        said = c.documented(0)
        at_the_stop = dict(acknowledged)
        assert c.ask("/readyz")[0] is None, "the server still takes pushes after its last backup"
        made = re.search(r"/var/backups/blood-source/blood-source-\d{8}T\d{9}Z", said)[0]
        c.documented(1, made)
        c.wait_until(lambda: len(acknowledged) > len(at_the_stop) + 5)
    finally:
        stop.set()
        pusher.join()
    if asked.old:
        assert "updated the database" in c.logs()
        assert json.loads(c.run(*c.engine, "inspect", c.container()).stdout)[0]["Image"] != old_id, "it is still the old version"
    c.wait_until(lambda: c.logs("ssh").count("Server listening") > 0, 30)
    there()
    all_of(acknowledged)
    # The server packs by itself, and starts no worker for it.
    c.server("maintenance", "run", "--full")
    assert any("packed a repository as a whole" in line and "ada/engine" in line for line in c.logs().splitlines()), c.logs()[-2000:]
    assert "started a worker" not in c.logs(), c.logs()[-2000:]
    there()
    all_of(acknowledged)
    began = time.monotonic()
    c("restart", "blood-source")
    c.wait_until(lambda: c.ask("/readyz")[0] == 200, 30)
    assert time.monotonic() - began < 15, "the server took too long to stop after it packed"
    there()
    print(f"        upgraded: {len(at_the_stop)} pushes acknowledged before it stopped, {len(acknowledged)} at the end, none lost")

    def healthy(service="blood-source"):
        said = json.loads(c.run(*c.engine, "inspect", c.container(service)).stdout)[0]["State"]
        return said.get("Health", said.get("Healthcheck", {})).get("Status") == "healthy"

    c.run(*c.engine, "exec", c.container(), "/usr/libexec/blood-source/healthcheck")
    c.wait_until(healthy)
    c.wait_until(lambda: healthy("ssh"))

    # Back to the old version, with everything up to the moment when it stopped.
    c.documented(2, made)
    assert json.loads(c.run(*c.engine, "inspect", c.container()).stdout)[0]["Image"] == old_id
    c.wait_until(lambda: "Server listening" in c.logs("ssh"), 30)
    # Its host keys are the same, or ssh would refuse them here.
    there()
    all_of(at_the_stop)
    # And what the new version got since is still there, in the volume that nobody touched.
    c("down")
    (c.site / ".env").unlink()
    c.up(asked.image)
    all_of(acknowledged)


def main():
    words = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    words.add_argument("--compose", default="docker compose")
    words.add_argument("--engine", default="docker")
    words.add_argument("--image", required=True)
    words.add_argument("--old")
    asked = words.parse_args()
    with tempfile.TemporaryDirectory(prefix="bs-container-") as home:
        c = Compose(asked, Path(home))
        try:
            began = time.monotonic()
            the_first_administrator(c, asked.image)
            print(f"        from nothing to the first administrator in {time.monotonic() - began:.1f} s, and gone again", flush=True)
            test(c, asked, Path(home))
            print(f"ok      {asked.compose} ({time.monotonic() - began:.1f} s)")
        except BaseException:
            print(c("ps", "--all", ok=None).stdout, c.logs()[-3000:], c("logs", "ssh", ok=None).stdout[-1500:])
            raise
        finally:
            c("down", "--volumes", ok=None)
            volumes = c.run(*c.engine, "volume", "ls", "--format", "{{.Name}}").stdout.split()
            for volume in volumes:
                if volume.startswith(PROJECT + "_"):
                    c.run(*c.engine, "volume", "rm", volume, ok=None)
            for tag in ("latest", "before"):
                c.run(*c.engine, "rmi", f"{c.image}:{tag}", ok=None)
            c.http_lease.close()
            c.ssh_lease.close()


if __name__ == "__main__":
    main()
