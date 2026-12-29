#!/usr/bin/env python3
"""Tests Git over SSH with Debian 13 sshd: tests/ssh/run.py BINARY [NAME...]

It runs in a container without a network, so nothing listens on this machine and its own sshd is not
involved. The users and the settings are those of docs/SSH.md, and the snippet for sshd is the one in contrib/sshd. The server is
bs.testing.link_desk, which stands in for accounts and repositories.

BLOOD_SOURCE_TEST_PROGRAMS   the built test_programs to use instead of building it. It has to run with glibc 2.34
"""

import concurrent.futures
import hashlib
import platform
import os
import re
import shutil
import subprocess
import sys
import time
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tests"))
from programs import helper  # noqa: E402
DEBIAN = {
    "x86_64": "44d3090379a2b9c3035efbb6c4176fcd8f10c4ee8cb929b545126f6dc320b02f",
    "aarch64": "419b787bd9e8f8f0228a16dfcac9bf92cdeb73516777577dd78d8d2525af146c",
}
CONTAINERFILE = f"""FROM docker.io/library/debian@sha256:{DEBIAN[platform.machine()]}
RUN rm /etc/apt/sources.list.d/debian.sources && \
    echo 'deb [check-valid-until=no] http://snapshot.debian.org/archive/debian/20261213T000000Z/ trixie main' >/etc/apt/sources.list && \
    apt-get -o Acquire::Retries=4 update && \
    DEBIAN_FRONTEND=noninteractive apt-get -o Acquire::Retries=4 install -y --no-install-recommends openssh-server git && \
    rm -rf /var/lib/apt/lists/* /etc/ssh/ssh_host_* && mkdir -p /run/sshd
"""
SOCKET = "/run/blood-source/ssh.sock"
SNIPPET = "/etc/ssh/sshd_config.d/40-blood-source.conf"
KEYS = ("ed25519", "rsa", "ecdsa")
ENGINE = CONTAINER = None


def documented(name):
    """The block that docs/SSH.md has under the name of a file, or the first one of a language."""
    with open(os.path.join(ROOT, "docs", "SSH.md"), encoding="utf-8") as f:
        text = f.read()
    found = re.search(rf"^`{re.escape(name)}`:\n\n```\w*\n(.*?)^```", text, re.M | re.S) or re.search(rf"^```{re.escape(name)}\n(.*?)^```", text, re.M | re.S)
    assert found, f"docs/SSH.md has no block for {name}"
    return found[1]


def inside(script, user="root", input=None, ok=True, background=False):
    """Runs a script in the container. `ok=None` takes any exit code."""
    words = [ENGINE, "exec", "-i", *(["-d"] if background else []), "-u", user, CONTAINER, "sh", "-c", script]
    done = subprocess.run(words, input=input, capture_output=True, text=True, timeout=180)
    assert ok is None or (done.returncode == 0) == ok, (script, done.returncode, done.stdout[-2000:], done.stderr[-2000:])
    return done


def put(path, content, mode="644"):
    inside(f"mkdir -p $(dirname {path}) && cat > {path} && chmod {mode} {path}", input=content)


OPTIONS = "-F none -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o IdentitiesOnly=yes"


def ssh(key, rest, who="git", program="ssh", **how):
    """ssh as the user "client", with one of its keys."""
    return inside(f"cd; {program} {OPTIONS} -i keys/{key} " + rest.replace("HOST", f"{who}@127.0.0.1"), user="client", **how)


def wait_for(text, path, count=1, seconds=90):
    end = time.monotonic() + seconds
    while (log := inside(f"cat {path}").stdout).count(text) < count:
        assert time.monotonic() < end, f"waited for {text!r} in vain: {log[-2000:]}"
        time.sleep(0.05)


def wait_for_line(match, path, count=1, seconds=90, label="matching line"):
    end = time.monotonic() + seconds
    while True:
        log = inside(f"cat {path}").stdout
        if sum(1 for line in log.splitlines() if match(line)) >= count:
            return
        assert time.monotonic() < end, f"waited for {label} in vain: {log[-2000:]}"
        time.sleep(0.05)


def start_desk():
    inside(": > /tmp/desk.log; chmod 666 /tmp/desk.log")
    inside(f"echo $$ > /tmp/server.pid; exec link_desk /var/lib/blood-source {SOCKET} git /srv/keys /srv/repositories 4 > /tmp/desk.log 2>&1", user="blood-source", background=True)
    wait_for("ready", "/tmp/desk.log")


def stop_servers():
    """Ends them, and waits until they are gone: a server closes one socket after the other, and the next one is refused
    while anybody still listens at either."""
    # Nested containers see every process in the job. Stop only the server we started.
    pid = int(inside("cat /tmp/server.pid").stdout)
    inside(f"kill {pid}", user="blood-source")
    end = time.monotonic() + 40
    while inside(f"test -e /proc/{pid}/status && ! grep -q '^State:.Z' /proc/{pid}/status", ok=None).returncode == 0:
        assert time.monotonic() < end, f"the server did not stop: {pid}"
        time.sleep(0.05)
    inside(f"test ! -e {SOCKET}")


def prepare(binary, desk):
    for path, name in ((binary, "blood-source"), (desk, "link_desk")):
        subprocess.run([ENGINE, "cp", path, f"{CONTAINER}:/usr/bin/{name}"], check=True, capture_output=True)
        inside(f"chown root:root /usr/bin/{name}; chmod 755 /usr/bin/{name}")
    inside(documented("sh"))
    inside("useradd -m client; useradd -m ada; ssh-keygen -A")
    # What systemd does for the unit.
    inside("install -d -m 700 -o blood-source -g blood-source /var/lib/blood-source; install -d -m 755 -o blood-source -g blood-source /run/blood-source")
    put("/etc/blood-source/config.toml", documented("/etc/blood-source/config.toml"))
    others = 'for u in root ada client; do sshd -T -C user=$u,host=localhost,addr=127.0.0.1; done'
    before = inside(others).stdout
    with open(os.path.join(ROOT, "contrib", "sshd", "40-blood-source.conf"), encoding="utf-8") as f:
        put(SNIPPET, f.read())
    assert before == inside(others).stdout != "", "the snippet changes something for others"
    inside("mkdir -p keys; for k in ed25519 rsa ecdsa; do ssh-keygen -q -N '' -t $k -f keys/$k; done; ssh-keygen -q -N '' -t ed25519 -f keys/unknown; ssh-keygen -q -N '' -t ed25519 -f keys/ada".replace("mkdir", "cd; mkdir", 1), user="client")
    inside(f"n=0; for k in {' '.join(KEYS)}; do n=$((n + 1)); echo \"$n $(cut -d' ' -f1,2 /home/client/keys/$k.pub)\"; done > /srv/keys")
    inside("mkdir -p ~/.ssh && chmod 700 ~/.ssh && cat > ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys", user="ada", input=inside("cat /home/client/keys/ada.pub").stdout)
    inside("mkdir -p /srv/repositories/ada && git init -q --bare -b main /srv/repositories/ada/engine.git && git init -q --bare -b main --object-format=sha256 /srv/repositories/ada/long.git && chown -R blood-source: /srv/repositories")
    inside("sshd -t")
    # Otherwise the keys that are refused here would lock out the others for a while.
    inside("exec /usr/sbin/sshd -D -e -o PerSourcePenalties=no > /tmp/sshd.log 2>&1", background=True)
    wait_for("Server listening", "/tmp/sshd.log")
    start_desk()


def known_keys_get_in_and_others_do_not():
    for number, key in enumerate(KEYS, 1):
        done = ssh(key, "-T HOST")
        assert done.stdout == "" and f"Hello, owner of key {number} at 127.0.0.1" in done.stderr, done
    denied = "Permission denied (publickey)"
    assert denied in ssh("unknown", "-T HOST", ok=False).stderr
    # A file of keys for git does not count, wherever it is.
    inside("mkdir -p /.ssh && cp /home/client/keys/unknown.pub /.ssh/authorized_keys && chmod 700 /.ssh && chmod 600 /.ssh/authorized_keys && chown -R git: /.ssh")
    assert denied in ssh("unknown", "-T HOST", ok=False).stderr
    inside("rm -r /.ssh")
    # Keys of Blood Source open no other account.
    for who in ("ada", "root", "client", "blood-source"):
        assert "Permission denied" in ssh("ed25519", "-T HOST id", who=who, ok=False).stderr


def others_keep_what_they_have():
    assert ssh("ada", "HOST id -un", who="ada").stdout == "ada\n"
    assert "/dev/pts/" in ssh("ada", "-tt HOST tty", who="ada").stdout
    ssh("ada", "keys/ada.pub HOST:copied", who="ada", program="scp")
    assert "SSH-2.0" in ssh("ada", "-W 127.0.0.1:22 HOST", who="ada", ok=None, input="client\n").stdout


def git_gets_nothing_but_git():
    for command in ("ls", "sh", "'git-upload-pack \"ada/engine\"; id'", "\"git-upload-pack 'ada/engine'; id\"", "'$(id)'"):
        done = ssh("ed25519", f"HOST {command}", ok=None)
        assert done.returncode == 128 and done.stdout == "" and "uid=" not in done.stderr and "git@HOST" in done.stderr.replace("127.0.0.1", "HOST") or "quoted" in done.stderr, (command, done)
    done = ssh("ed25519", "-tt HOST < /dev/null", ok=None)
    assert "PTY allocation request failed" in done.stderr, done
    done = ssh("ed25519", "-W 127.0.0.1:22 HOST", ok=False, input="client\n")
    assert "forwarding failed" in done.stderr and "SSH-2.0" not in done.stdout, done
    assert "refused local port forward" in inside("cat /tmp/sshd.log").stdout
    done = ssh("ed25519", "-o ExitOnForwardFailure=yes -R 2222:127.0.0.1:22 HOST \"git-upload-pack 'test/quiet'\" < /dev/null", ok=None)
    assert done.returncode == 255 and "remote port forwarding failed" in done.stderr, done
    done = ssh("ed25519", "-o ExitOnForwardFailure=yes -R /tmp/s.sock:127.0.0.1:22 HOST \"git-upload-pack 'test/quiet'\" < /dev/null", ok=None)
    assert done.returncode == 255 and "forwarding failed" in done.stderr, done
    done = ssh("ed25519", "-Y HOST", program="DISPLAY=:0 ssh -o LogLevel=INFO", ok=None)
    assert "X11 forwarding request failed" in done.stderr, done
    for program in ("scp", "scp -O", "sftp"):
        ssh("ed25519", "HOST:/etc/passwd stolen", program=program, ok=False)
        assert inside("test -e /home/client/stolen", ok=None).returncode == 1
    ssh("ed25519", "keys/ada.pub HOST:/tmp/planted", program="scp -O", ok=False)
    assert inside("test -e /tmp/planted", ok=None).returncode == 1


def the_environment_stays_outside():
    """A shell that notes what it was started with shows what sshd lets through."""
    put("/usr/bin/noting-shell", '#!/bin/sh\nenv > /tmp/environment\nexec /bin/sh "$@"\n', "755")
    inside("touch /tmp/environment; chmod 666 /tmp/environment; usermod -s /usr/bin/noting-shell git")
    try:
        send = "-A -o SetEnv='GIT_PROTOCOL=version=2 LANG=xx_XX LC_ALL=yy EVIL=1 LD_PRELOAD=/tmp/x BLOOD_SOURCE_SSH_SOCKET=/tmp/y'"
        ssh("ed25519", f"{send} HOST", program="ssh-agent ssh")
        lines = inside("cat /tmp/environment").stdout.splitlines()
    finally:
        inside("usermod -s /bin/sh git")
    assert "GIT_PROTOCOL=version=2" in lines
    for bad in ("LANG=xx", "LC_ALL=", "EVIL=", "LD_PRELOAD=", "BLOOD_SOURCE", "SSH_AUTH_SOCK="):
        assert not any(line.startswith(bad) for line in lines), lines


def git_clones_and_pushes():
    inside(f"""set -e; cd; export GIT_SSH_COMMAND="ssh {OPTIONS} -i ~/keys/ed25519"
        git config --global user.name Ada; git config --global user.email ada@example.com
        head -c 2000000 /dev/urandom > big
        for r in engine:sha1 long:sha256; do
            n=${{r%:*}}; git init -q -b main --object-format=${{r#*:}} $n; cp big $n; git -C $n add .; git -C $n commit -qm One
            git -C $n push -q git@127.0.0.1:ada/$n.git main
            for v in 0 2; do git -c protocol.version=$v clone -q ssh://git@127.0.0.1/ada/$n $n$v; test "$(sha256sum < big)" = "$(sha256sum < $n$v/big)"; test "$(git -C $n rev-parse HEAD)" = "$(git -C $n$v rev-parse HEAD)"; done
        done""", user="client")
    done = ssh("ed25519", "HOST \"git-upload-pack 'test/exit-7'\"", ok=None)
    assert (done.returncode, done.stdout, done.stderr) == (7, "out\n", "err\n"), done


def a_client_that_vanishes_ends_its_session():
    is_ours = lambda line: "test/quiet" in line and "client left" in line  # noqa: E731
    before = sum(1 for line in inside("cat /tmp/desk.log").stdout.splitlines() if is_ours(line))
    script = f"""cd
        ssh {OPTIONS} -i keys/rsa git@127.0.0.1 "git-upload-pack 'test/quiet'" < /dev/null 2> said & p=$!
        until grep -q quiet said; do kill -0 "$p" || {{ cat said; exit 1; }}; sleep 0.05; done
        kill -9 "$p"
    """
    inside(script, user="client")
    wait_for_line(is_ours, "/tmp/desk.log", before + 1, label="test/quiet client left")


def without_a_server_people_learn_why():
    by_hand = f"set -- $(head -1 /srv/keys); /usr/bin/blood-source ssh keys --socket {SOCKET} git $2 $3"
    assert inside(by_hand, user="git").stdout.startswith('restrict,command="/usr/bin/blood-source ssh session --socket ')
    # Only the user of the server, root and git may ask.
    done = inside(by_hand, user="ada", ok=False)
    assert "may not use this socket" in done.stderr and done.stdout == "", done
    stop_servers()
    try:
        assert "Permission denied (publickey)" in ssh("ed25519", "-T HOST", ok=False).stderr
        assert "AuthorizedKeysCommand /usr/bin/blood-source" in inside("grep failed /tmp/sshd.log").stdout
        done = inside(by_hand, user="git", ok=False)
        assert "Blood Source is not running" in done.stderr and done.stdout == "", done
        done = inside(f"/usr/bin/blood-source ssh session --socket {SOCKET} --key 1", user="git", ok=False)
        assert "Blood Source is not running" in done.stderr and done.stdout == "", done
        # The real server takes the documented settings.
        inside("echo $$ > /tmp/server.pid; exec /usr/bin/blood-source serve > /tmp/serve.log 2>&1", user="blood-source", background=True)
        wait_for("listening", "/tmp/serve.log")
        inside(by_hand, user="git")
        stop_servers()
    finally:
        start_desk()


TESTS = [
    known_keys_get_in_and_others_do_not, others_keep_what_they_have, git_gets_nothing_but_git, the_environment_stays_outside, git_clones_and_pushes,
    a_client_that_vanishes_ends_its_session, without_a_server_people_learn_why,
]
PARALLEL = {
    others_keep_what_they_have,
    git_gets_nothing_but_git,
    git_clones_and_pushes,
    a_client_that_vanishes_ends_its_session,
}


def image(fetch=False):
    """The image with sshd, built once for each version of its description."""
    name = "localhost/blood-source-test-sshd:" + hashlib.sha256(CONTAINERFILE.encode()).hexdigest()[:16]
    if subprocess.run([ENGINE, "image", "inspect", name], capture_output=True).returncode != 0:
        if not fetch:
            sys.exit("Run tests/ssh/run.py --prepare first.")
        subprocess.run([ENGINE, "build", "-q", "-t", name, "-"], input=CONTAINERFILE.encode(), check=True, stdout=subprocess.DEVNULL)
    return name


def main():
    global ENGINE, CONTAINER
    if sys.argv[1:] == ["--prepare"]:
        ENGINE = "podman"
        image(fetch=True)
        return
    if len(sys.argv) < 2 or not os.path.isfile(sys.argv[1]):
        sys.exit(__doc__)
    ENGINE = shutil.which("podman") or shutil.which("docker")
    if ENGINE is None:
        if os.environ.get("CI"):
            sys.exit("There is neither podman nor docker, so sshd was not tested.")
        print("SKIPPED: there is neither podman nor docker, so sshd was not tested")
        return
    tests = [t for t in TESTS if len(sys.argv) == 2 or any(word in t.__name__ for word in sys.argv[2:])]
    failed = not tests
    desk = helper("link_desk")
    # In a job of our own runner, containers have no processes of their own: contrib/ci/containers.conf.
    init = [] if os.environ.get("BLOOD_SOURCE_CI_IMAGE") else ["--init"]
    started = subprocess.run([ENGINE, "run", "-d", "--rm", *init, "--network=none", image(), "sleep", "900"], capture_output=True, text=True, check=True)
    CONTAINER = started.stdout.strip()
    try:
        prepare(os.path.abspath(sys.argv[1]), desk)

        def run_one(test):
            began = time.monotonic()
            try:
                test()
                return True, f"ok      {test.__name__} ({time.monotonic() - began:.1f} s)"
            except Exception as error:  # every test gets its turn
                lines = [f.lineno for f in traceback.extract_tb(error.__traceback__) if f.name == test.__name__]
                return False, f"FAILED  {test.__name__}, line {lines}: {type(error).__name__}: {error}"

        parallel = [t for t in tests if t in PARALLEL]
        serial_before = [t for t in tests if t is known_keys_get_in_and_others_do_not]
        serial_after = [t for t in tests if t not in PARALLEL and t is not known_keys_get_in_and_others_do_not]
        for test in serial_before:
            ok, line = run_one(test)
            print(line, flush=True)
            failed = failed or not ok
        if parallel:
            with concurrent.futures.ThreadPoolExecutor(len(parallel)) as pool:
                for ok, line in pool.map(run_one, parallel):
                    print(line, flush=True)
                    failed = failed or not ok
        for test in serial_after:
            ok, line = run_one(test)
            print(line, flush=True)
            failed = failed or not ok
        if failed:
            print(inside("tail -n 25 /tmp/sshd.log /tmp/desk.log", ok=None).stdout)
    finally:
        subprocess.run([ENGINE, "kill", CONTAINER], capture_output=True)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
