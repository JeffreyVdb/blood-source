#!/usr/bin/env python3
"""Tests install.sh on fresh systems with a running systemd.

    tests/install/run.py BINARY --old OLD --before BEFORE [--system debian|ubuntu|alma|machine]... [GROUP...]

BINARY is the version to install, and OLD an older one to upgrade from: .github/workflows/install.yml
builds the one of phase 2, which has older migrations. BEFORE is the last one whose worker was the user of the
server, of the commit that `BEFORE` below names. The tests also need test_programs, as scripts/build-helpers makes it.
Each group of tests gets a system of its own, a
container with systemd, and they run side by side. inside.py has the tests and lists the groups.

"machine" is the machine that this runs on. Its tests install and remove Blood Source there and create users,
so it needs CI=true and sudo without a password. Without both, nothing is tested: that takes minutes, and has a
workflow of its own.
"""

import argparse
import concurrent.futures
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
from programs import helper  # noqa: E402

# The last commit whose worker was the same user as the server.
BEFORE = "76a71c350741"
TARGET, PLATFORM = {"x86_64": ("linux-x64", "linux/amd64"), "aarch64": ("linux-arm64", "linux/arm64")}[platform.machine()]
OTHER = {"linux-x64": "linux-arm64", "linux-arm64": "linux-x64"}[TARGET]
APT = """RUN --mount=type=tmpfs,target=/var/lib/apt/lists --mount=type=tmpfs,target=/var/cache apt-get update -qq && \\
    DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends systemd systemd-sysv dbus \\
    git curl ca-certificates openssl openssh-client openssh-server python3
"""
DNF = """RUN --mount=type=tmpfs,target=/var/cache microdnf install -y --nodocs --setopt=install_weak_deps=0 systemd \\
    git-core tar gzip openssl-libs openssh-clients openssh-server shadow-utils util-linux python3
"""
SYSTEMS = {
    # Of 2026-12-20, for both architectures.
    "debian": ("docker.io/library/debian@sha256:db311a288aef4e4e0a3c2c1de9a948150774c7a16ac449fc117c899faff8902c", APT),
    "ubuntu": ("docker.io/library/ubuntu@sha256:541f4bc68ba6724c7bbf055e3f8e9fd1be134f690a5521a22e7904249ed82f09", APT),
    # The same as in .github/workflows/ci.yml.
    "alma": ("quay.io/almalinuxorg/9-minimal@sha256:3e24285c7341003c4448ce0a9c3295e3736bcb1a21c47220b32a87cd3716b621", DNF),
}
GROUPS = ["refusals", "fresh", "upgrade", "failures", "killed-script", "killed-both", "killed-anywhere", "ssh", "two-at-once", "memory", "worker", "worker-before", "keep", "settings", "ssh-killed"]


def script(name, *words):
    subprocess.run([ROOT / "scripts" / name, *map(str, words)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def sign(directory, key):
    script("sign-release", directory, key)


def version_of(binary):
    said = subprocess.run([binary, "version", "--json"], check=True, stdout=subprocess.PIPE).stdout
    return json.loads(said)["version"]


def another(version, first, last):
    """A version of the same length, to write over the real one in a copy of the program: 0.1.0 becomes 9.1.3."""
    core = version.split("-")[0].split("+")[0]
    return first + version[1:len(core) - 1] + last + version[len(core):]


def lowest(version):
    return "".join("0" if c.isdigit() else c for c in version)


def release(top, name, binary, version=None, target=TARGET, key=None):
    """A signed release as scripts/pack-release makes it, but with any program, and its version."""
    version = version or version_of(binary)
    out = top / name
    out.mkdir()
    script("pack-release", binary, TARGET, out)
    packed = next(out.glob("*.tar.gz"))
    wanted = f"blood-source-{version}-{target}"
    if packed.name != wanted + ".tar.gz":
        with tempfile.TemporaryDirectory() as work:
            subprocess.run(["tar", "xzf", packed, "-C", work], check=True)
            packed.unlink()
            next(Path(work).iterdir()).rename(Path(work) / wanted)
            subprocess.run(["tar", "czf", out / f"{wanted}.tar.gz", "-C", work, wanted], check=True)
    sign(out, key or top / "key")
    return out


def patched(top, source, name, *changes):
    """A copy of a program with some bytes replaced by as many others."""
    data = Path(source).read_bytes()
    for old, new in changes:
        assert len(old) == len(new) and old in data, (name, old)
        data = data.replace(old, new)
    out = top / f"{name}.bin"
    out.write_bytes(data)
    out.chmod(0o755)
    return out


def make_releases(top, new, old):
    for name in ("key", "wrong"):
        subprocess.run(["ssh-keygen", "-q", "-N", "", "-t", "ed25519", "-C", name, "-f", top / name], check=True)
    shutil.copy(ROOT / "install.sh", top / "install.sh")
    new, old = patched(top, new, "new"), patched(top, old, "old")
    # Whatever version is built, the tests know older and newer ones.
    version = version_of(new)
    v = {"new": version, "old": version_of(old), "older": lowest(version), "early": another(version, "9", "1"), "late": another(version, "9", "2"),
         "later": another(version, "9", "3"), "fixed": another(version, "9", "4"), "cut": another(version, "8", "8"), "foreign": another(version, "8", "7"), "none": another(version, "8", "6")}
    assert len({v[k] for k in v if k != "old"}) == len(v) - 1, v
    (top / "versions.json").write_text(json.dumps(v))

    def as_version(name, *changes):
        return patched(top, new, name, (version.encode(), v[name].encode()), *changes)

    good = release(top, "new", new)
    archive = f"blood-source-{version}-{TARGET}.tar.gz"
    release(top, "old", old)
    release(top, "older", as_version("older"))
    release(top, "fixed", as_version("fixed"))
    # It cannot load OpenSSL, which comes before the database.
    release(top, "broken-early", as_version("early", (b"libssl.so.%s", b"libxxx.so.%s")))
    # It cannot make its socket, which comes after the update of the database.
    release(top, "broken-late", as_version("late", (b"control.sock", b"control/sock")))
    release(top, "broken-later", as_version("later", (b"control.sock", b"control/sock")))
    release(top, "other-machine", new, target=OTHER)
    release(top, "wrong-signer", new, key=top / "wrong")
    # The same length as the real one, but for the other processor.
    data = bytearray(new.read_bytes())
    data[18:20] = {"linux-x64": 183, "linux-arm64": 62}[TARGET].to_bytes(2, "little")
    (top / "other-processor.bin").write_bytes(data)
    release(top, "other-processor", top / "other-processor.bin", version)
    release(top, "not-running", patched(top, new, "not-running", (b"/ld-linux-", b"/ld-xxxxx-")), version)

    def copy(name):
        shutil.copytree(good, top / name)
        return top / name

    (copy("no-signature") / "SHA256SUMS.sig").unlink()
    (copy("missing") / archive).unlink()
    where = copy("changed-sums")
    text = (where / "SHA256SUMS").read_text()
    (where / "SHA256SUMS").write_text(("1" if text[0] == "0" else "0") + text[1:])
    where = copy("wrong-purpose")
    (where / "SHA256SUMS.sig").unlink()
    subprocess.run(["ssh-keygen", "-Y", "sign", "-f", top / "key", "-n", "something-else", where / "SHA256SUMS"], check=True, capture_output=True)
    where = copy("wrong-sum")
    (where / "SHA256SUMS").write_text(("1" if text[0] == "0" else "0") + text[1:])
    (where / "SHA256SUMS.sig").unlink()
    subprocess.run(["ssh-keygen", "-Y", "sign", "-f", top / "key", "-n", "blood-source-release", where / "SHA256SUMS"], check=True, capture_output=True)
    where = copy("damaged")
    data = bytearray((where / archive).read_bytes())
    data[len(data) // 2] ^= 1
    (where / archive).write_bytes(data)
    where = copy("cut-short")
    (where / archive).write_bytes((where / archive).read_bytes()[:100_000])
    # As they would be on the web: by version. One has the files of another version.
    (top / f"web-{version}").symlink_to("new")
    (top / f"web-{v['foreign']}").symlink_to("new")
    release(top, f"web-{v['cut']}", as_version("cut"))


def repacked(top, source, name, change):
    """A copy of a release whose archive has other files, signed again."""
    out = top / name
    shutil.copytree(top / source, out)
    archive = next(out.glob("*.tar.gz"))
    with tempfile.TemporaryDirectory() as work:
        subprocess.run(["tar", "xzf", archive, "-C", work], check=True)
        change(next(Path(work).iterdir()))
        subprocess.run(["tar", "czf", archive, "-C", work, *os.listdir(work)], check=True)
    sign(out, top / "key")


def without_the_worker(top):
    """The old version as it was: with one service, which knows nothing of a second one, and with a script that knows of one."""
    def change(files):
        (files / "blood-source-worker.service").unlink()
        unit = files / "blood-source.service"
        named = "Environment=BLOOD_SOURCE_WORKER_USER=blood-source-worker\n"
        assert unit.read_text().count(named) == 1
        unit.write_text(unit.read_text().replace(named, ""))

    text = (ROOT / "install.sh").read_text()
    both = "UNITS=(blood-source.service blood-source-worker.service)\n"
    assert text.count(both) == 1
    (top / "install-old.sh").write_text(text.replace(both, "UNITS=(blood-source.service)\n"))
    (top / "old").rename(top / "old-with-worker")
    repacked(top, "old-with-worker", "old", change)
    shutil.rmtree(top / "old-with-worker")


def with_the_worker_before(top, binary):
    """The version before the worker had a user of its own, with the script and the units of then."""
    def then(path):
        return subprocess.run(["git", "-C", ROOT, "show", f"{BEFORE}:{path}"], check=True, capture_output=True).stdout

    def change(files):
        for name in ("blood-source.service", "blood-source-worker.service"):
            (files / name).write_bytes(then(f"contrib/systemd/{name}"))

    release(top, "before-now", patched(top, binary, "before"))
    repacked(top, "before-now", "before", change)
    shutil.rmtree(top / "before-now")
    (top / "install-before.sh").write_bytes(then("install.sh"))


def image(system):
    base, packages = SYSTEMS[system]
    text = f'FROM {base}\n{packages}CMD ["/sbin/init"]\n'
    name = f"localhost/blood-source-test-{system}-{TARGET}:{hashlib.sha256(text.encode()).hexdigest()[:16]}"
    if subprocess.run(["podman", "image", "exists", name]).returncode != 0:
        with tempfile.TemporaryDirectory() as empty:
            done = subprocess.run(["podman", "build", "--quiet", "--platform", PLATFORM, "--tag", name, "--file", "-", empty], input=text, capture_output=True, text=True)
        assert done.returncode == 0, done.stderr[-3000:]
    return name


def in_container(system, group, top):
    name = f"bs3b-install-{system}-{group}-{os.getpid()}"
    suite = os.environ.get("BLOOD_SOURCE_SUITE")
    labels = [f"--label=org.blood-source.suite={Path(suite).name}"] if suite else []
    # systemd needs to mount and to make control groups. Rootless, "privileged" gives no right that the user
    # who runs this test does not have.
    subprocess.run(["podman", "run", "--detach", "--rm", "--name", name, *labels, "--platform", PLATFORM, "--systemd=always", "--privileged", "--pids-limit=-1",
                    "--volume", f"{top}:/releases:ro", "--volume", f"{ROOT}/tests/install:/tests:ro", "--tmpfs", "/tmp:exec,mode=1777", image(system)],
                   check=True, stdout=subprocess.DEVNULL)
    try:
        end = time.monotonic() + 60
        while True:
            state = subprocess.run(["podman", "exec", name, "systemctl", "is-system-running"], capture_output=True, text=True).stdout.strip()
            # Some units of a real machine cannot start in a container, which makes it "degraded".
            if state in ("running", "degraded"):
                break
            if time.monotonic() >= end:
                subprocess.run(["podman", "exec", name, "systemctl", "list-jobs", "--no-pager"])
                raise AssertionError(f"systemd did not finish starting, state {state!r}")
            time.sleep(0.1)
        return subprocess.run(["podman", "exec", "--env", "BLOOD_SOURCE_TEST_SEED", name, "python3", "-B", "/tests/inside.py", group, "/releases"],
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    finally:
        subprocess.run(["podman", "kill", name], capture_output=True)


def on_this_machine(top):
    if os.environ.get("CI") != "true":
        sys.exit("--system machine installs and removes things on this machine, so it runs only with CI=true.")
    return subprocess.run(["sudo", "python3", "-B", ROOT / "tests" / "install" / "inside.py", "machine", top], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


def main():
    words = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    words.add_argument("binary")
    words.add_argument("--old", default=os.environ.get("BLOOD_SOURCE_INSTALL_OLD"))
    words.add_argument("--before", default=os.environ.get("BLOOD_SOURCE_INSTALL_BEFORE"))
    words.add_argument("--system", action="append", choices=[*SYSTEMS, "machine"])
    words.add_argument("--jobs", type=int, default=min(8, len(os.sched_getaffinity(0))))
    words.add_argument("group", nargs="*", choices=[[], *GROUPS])
    asked = words.parse_args()
    if not asked.old or not asked.before:
        print("NOT TESTED HERE: install.sh needs two older versions to upgrade from. .github/workflows/install.yml runs these tests.")
        return
    systems = asked.system or list(SYSTEMS)
    failed = False
    with tempfile.TemporaryDirectory(prefix="bs-install-") as out:
        top = Path(out)
        top.chmod(0o755)
        make_releases(top, asked.binary, asked.old)
        without_the_worker(top)
        with_the_worker_before(top, asked.before)
        shutil.copy(helper("worker_trial"), top / "worker_trial")
        repacked(top, "new", "bad-snippet", lambda files: (files / "sshd/40-blood-source.conf").write_text("NoSuchSetting yes\n"))
        with concurrent.futures.ThreadPoolExecutor(asked.jobs) as pool:
            for _ in pool.map(image, [s for s in systems if s != "machine"]):
                pass
            jobs = {}
            for system in systems:
                if system == "machine":
                    jobs[pool.submit(on_this_machine, top)] = "machine"
                    continue
                for group in asked.group or GROUPS:
                    jobs[pool.submit(in_container, system, group, top)] = f"{system}: {group}"
            for job in concurrent.futures.as_completed(jobs):
                done = job.result()
                failed |= done.returncode != 0
                print(f"--- {jobs[job]}\n{done.stdout}", end="", flush=True)
    sys.exit(failed)


if __name__ == "__main__":
    main()
