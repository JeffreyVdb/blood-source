#!/usr/bin/env python3
"""Tests backup, restore and doctor of a real binary: tests/ops/run.py BINARY

Runs the files beside this one at the same time.

BLOOD_SOURCE_STORE_WRITER   a built bs.testing.store_writer to use instead of building one
BLOOD_SOURCE_TEST_SECONDS   how long each random test runs, 6 by default
BLOOD_SOURCE_PHASE1         the program of phase 1, to show that it refuses a newer database
BLOOD_SOURCE_TEST_SEED      repeat the choices of an earlier run
"""

import concurrent.futures
import glob
import os
import random
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))


def build():
    path = os.path.join(ROOT, "build", "store_writer")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    subprocess.run(["blood", "build", "bs.testing.store_writer.main", "-o", path], cwd=ROOT, check=True)
    return path


def run_file(path, writer, binary, env):
    done = subprocess.run([sys.executable, path, writer, binary], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
    return done.returncode, done.stdout


def main():
    if len(sys.argv) != 2 or not os.path.isfile(sys.argv[1]):
        sys.exit(__doc__)
    binary = os.path.abspath(sys.argv[1])
    writer = os.path.abspath(os.environ["BLOOD_SOURCE_STORE_WRITER"]) if "BLOOD_SOURCE_STORE_WRITER" in os.environ else build()
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPATH": os.pathsep.join([os.path.join(ROOT, "tests", "store"), os.path.join(ROOT, "tests")])}
    env.setdefault("BLOOD_SOURCE_TEST_SEED", str(random.randrange(1 << 32)))
    files = sorted(glob.glob(os.path.join(HERE, "test_*.py")))
    failed = []
    with concurrent.futures.ThreadPoolExecutor(len(files)) as pool:
        jobs = {os.path.basename(f): pool.submit(run_file, f, writer, binary, env) for f in files}
        for name, job in jobs.items():
            status, text = job.result()
            print(f"== {name}\n{text}", end="", flush=True)
            if status != 0:
                failed.append(name)
    if failed:
        print(f"FAILED: {', '.join(failed)}. Repeat with BLOOD_SOURCE_TEST_SEED={env['BLOOD_SOURCE_TEST_SEED']}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
