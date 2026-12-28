#!/usr/bin/env python3
"""Does the binary start and answer? Not a test of features: it shows that a build works on a system.

    tests/smoke/run.py [--container IMAGE | --under PROGRAM...] BINARY

    --container  run it in this image with podman, or docker, read-only and without a user of its own. The
                 image is one of Enterprise Linux without Git, where the server has to refuse to start.
                 Then Git is installed from the packages of the image, and there it has to serve
    --under      a program and its arguments to run it with, in one word, such as "qemu-aarch64-static -L DIR"

EXPECTED lists the parts that have to be there.
"""
import argparse
import hashlib
import os
import pathlib
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from lfs import pictures  # noqa: E402

# The parts that have to be there.
EXPECTED = {"start", "server", "pictures"}

arguments = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
arguments.add_argument("--container", metavar="IMAGE")
arguments.add_argument("--under", metavar="PROGRAM", default="")
arguments.add_argument("binary", type=pathlib.Path)
options = arguments.parse_args()
binary = options.binary.resolve(strict=True)


def fail(message):
    sys.stdout.flush()
    print(f"FAILED: {message}", file=sys.stderr, flush=True)
    sys.exit(1)


def engine():
    return shutil.which("podman") or shutil.which("docker") or fail("--container needs podman or docker")


def with_git(image):
    """The image with the Git of its distribution, built once for each version of this description."""
    description = f"FROM {image}\nRUN microdnf install -y --nodocs --setopt=install_weak_deps=0 git-core && microdnf clean all\n"
    name = "localhost/blood-source-test-smoke:" + hashlib.sha256(description.encode()).hexdigest()[:16]
    if subprocess.run([engine(), "image", "inspect", name], capture_output=True).returncode != 0:
        platform = "linux/arm64" if "AArch64" in machine() else "linux/amd64"
        subprocess.run([engine(), "build", "-q", f"--platform={platform}", "-t", name, "-"], input=description.encode(), check=True, stdout=subprocess.DEVNULL)
    return name


def refuses_without_git(data):
    place = pathlib.Path(data, "without-git")
    code, text = run(data, "serve", "--data", str(place), "--listen", "127.0.0.1:0")
    if code != 1 or 'Could not find the program "git"' not in text or "Install Git" not in text or place.exists():
        fail(f"without Git, serve ended with {code}, {'made' if place.exists() else 'did not make'} its directory, and said:\n{text}")
    print("ok  without Git it says what is missing, and writes nothing")


def command(data, settings, *words):
    """The command line that runs `blood-source words...` where the options say."""
    if options.container:
        platform = "linux/arm64" if "AArch64" in machine() else "linux/amd64"
        given = [f"--env={key}={value}" for key, value in settings.items()]
        # In a job of our own runner, containers cannot have processes of their own: contrib/ci/containers.conf. Then none is the first.
        init = [] if os.environ.get("BLOOD_SOURCE_CI_IMAGE") else ["--init"]
        return [engine(), "run", "--rm", "--quiet", *init, "--read-only", "--network=host", "--security-opt=label=disable",
                f"--platform={platform}", f"--volume={binary}:/usr/local/bin/blood-source:ro",
                f"--volume={data}:{data}", *given, options.container, "/usr/local/bin/blood-source", *words]
    return [*shlex.split(options.under), str(binary), *words]


def machine():
    code = int.from_bytes(binary.read_bytes()[18:20], "little")
    return {183: "AArch64", 62: "x86-64"}.get(code) or fail(f"unknown machine {code}")


def run(data, *words):
    done = subprocess.run(command(data, {}, *words), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, timeout=120, text=True)
    return done.returncode, done.stdout


def get(address):
    try:
        with urllib.request.urlopen(address, timeout=10) as answer:
            return answer.status
    except urllib.error.HTTPError as error:
        return error.code


def try_server(data):
    """Starts the server on a free port, asks for its health, stops it."""
    settings = {"BLOOD_SOURCE_DATA": f"{data}/server", "BLOOD_SOURCE_HTTP_LISTEN": "127.0.0.1:0"}
    log_path = pathlib.Path(data, "log")
    with log_path.open("wb") as log:
        server = subprocess.Popen(command(data, settings, "serve"), stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                  env={**os.environ, **settings})
    try:
        address, limit = None, time.monotonic() + 90
        while not address:
            if server.poll() is not None:
                fail(f"serve ended with {server.returncode}:\n{log_path.read_text()}")
            if time.monotonic() > limit:
                fail(f"serve named no address in 90 seconds:\n{log_path.read_text()}")
            found = re.search(r"127\.0\.0\.1:([1-9][0-9]*)", log_path.read_text())
            address = found and found.group(0)
            time.sleep(.05)
        for path in ("/healthz", "/readyz", "/"):
            status = get(f"http://{address}{path}")
            if status != 200:
                fail(f"GET {path} answered {status}:\n{log_path.read_text()}")
            print(f"ok  GET {path}")
        server.send_signal(signal.SIGTERM)
        if server.wait(60) != 0:
            fail(f"serve ended with {server.returncode} after SIGTERM:\n{log_path.read_text()}")
        print("ok  SIGTERM ends the server")
    finally:
        if server.poll() is None:
            server.kill()
            server.wait()


def makes_pictures(data):
    """The process that makes pictures small, shut in as it always is. What its filter has to let through differs between machines and
    systems, so each architecture tries every format. The server would take a call that is missing for a fault of its own, not of the picture."""
    size = (1600, 1200)
    whole = {"PNG": pictures.png(*size), "clear PNG": pictures.png(*size, alpha=100), "GIF": pictures.gif(*size), "WebP": pictures.webp(*size), "BMP": pictures.bmp(*size)}
    whole["JPEG"] = small_picture(data, "PNG", whole["PNG"], 1280)
    for name, picture in whole.items():
        small = small_picture(data, name, picture, 320)
        if pictures.size_of(small) != ("png" if name == "clear PNG" else "jpeg", 320, 240):
            fail(f"a small picture of a {name} is {pictures.size_of(small)}")
    print(f"ok  small pictures of {', '.join(whole)}")


def small_picture(data, name, picture, edge):
    words = command(data, {}, "preview", "--edge", str(edge))
    if options.container:
        words.insert(2, "--interactive")
    process = subprocess.Popen(words, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        if not options.container and not options.under:
            # It waits for its input behind its filter, which comes on top of those that are around this test.
            limit = time.monotonic() + 30
            while filters(process.pid) <= filters("self"):
                if time.monotonic() > limit or process.poll() is not None:
                    fail(f"the process for a {name} has no filter of its own, and ended with {process.poll()}")
                time.sleep(.01)
        small, errors = process.communicate(picture, timeout=120)
    finally:
        process.kill()
        process.wait()
    if process.returncode != 0:
        fail(f"no small picture of a {name}, but code {process.returncode}:\n{errors.decode(errors='replace')}")
    return small


def filters(pid):
    return int(re.search(r"^Seccomp_filters:\s+(\d+)", pathlib.Path(f"/proc/{pid}/status").read_text(), re.MULTILINE)[1])


found = set()
with tempfile.TemporaryDirectory(prefix="blood-source-smoke-") as data:
    code, text = run(data, "--version")
    if code != 0 or not re.search(r"blood-source", text, re.IGNORECASE):
        fail(f"blood-source --version ended with {code} and said:\n{text}")
    print(f"ok  starts: {text.strip()}")
    found.add("start")
    makes_pictures(data)
    found.add("pictures")

    code, text = run(data, "--help")
    if re.search(r"^\s+(blood-source )?serve\b", text, re.MULTILINE):
        if options.container:
            refuses_without_git(data)
            options.container = with_git(options.container)
        try_server(data)
        found.add("server")

if EXPECTED - found:
    fail(f"expected but not there: {', '.join(sorted(EXPECTED - found))}")
