#!/usr/bin/env python3
"""Does the binary start and answer? Not a test of features: it shows that a build works on a system.

    tests/smoke/run.py [--container IMAGE | --under PROGRAM...] BINARY

    --container  run it in this image with podman, or docker, read-only and without a user of its own
    --under      a program and its arguments to run it with, in one word, such as "qemu-aarch64-static -L DIR"

What the binary cannot do yet is named at the end, and is an error once EXPECTED lists it.
"""
import argparse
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

# The parts that have to be there. Add "server" when `blood-source serve` is merged.
EXPECTED = {"start"}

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


def command(data, settings, *words):
    """The command line that runs `blood-source words...` where the options say."""
    if options.container:
        engine = shutil.which("podman") or shutil.which("docker")
        if not engine:
            fail("--container needs podman or docker")
        platform = "linux/arm64" if "AArch64" in machine() else "linux/amd64"
        given = [f"--env={key}={value}" for key, value in settings.items()]
        return [engine, "run", "--rm", "--quiet", "--init", "--read-only", "--network=host", "--security-opt=label=disable",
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


found = set()
with tempfile.TemporaryDirectory(prefix="blood-source-smoke-") as data:
    code, text = run(data, "--version")
    if code != 0 or not re.search(r"blood-source", text, re.IGNORECASE):
        fail(f"blood-source --version ended with {code} and said:\n{text}")
    print(f"ok  starts: {text.strip()}")
    found.add("start")

    code, text = run(data, "--help")
    if re.search(r"^\s+(blood-source )?serve\b", text, re.MULTILINE):
        try_server(data)
        found.add("server")

if EXPECTED - found:
    fail(f"expected but not there: {', '.join(sorted(EXPECTED - found))}")
if "server" not in found:
    print("note: `blood-source --help` names no `serve`, so no server was tested")
elif "server" not in EXPECTED:
    print("note: the server works, so add \"server\" to EXPECTED in tests/smoke/run.py")
