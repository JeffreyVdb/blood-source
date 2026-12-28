#!/usr/bin/env python3
"""Tests backup, restore and doctor of a real binary: tests/ops/run.py BINARY

Runs the files beside this one at the same time.

BLOOD_SOURCE_TEST_PROGRAMS  the built test_programs to use instead of building it
BLOOD_SOURCE_TEST_SEED      repeat the choices of an earlier run
"""

import concurrent.futures
import glob
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "tests"))
from programs import helper  # noqa: E402


def run_file(path, writer, binary, env):
    done = subprocess.run([sys.executable, path, writer, binary], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
    return done.returncode, done.stdout


def main():
    if len(sys.argv) != 2 or not os.path.isfile(sys.argv[1]):
        sys.exit(__doc__)
    binary = os.path.abspath(sys.argv[1])
    writer = helper("store_writer")
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPATH": os.pathsep.join([os.path.join(ROOT, "tests", "store"), os.path.join(ROOT, "tests")])}
    env.setdefault("BLOOD_SOURCE_TEST_SEED", "42")
    files = sorted(glob.glob(os.path.join(HERE, "test_*.py")))
    failed = []
    with concurrent.futures.ThreadPoolExecutor(len(files)) as pool:
        jobs = {os.path.basename(path): pool.submit(run_file, path, writer, binary, env) for path in files}
        for label, job in jobs.items():
            status, text = job.result()
            print(f"== {label}\n{text}", end="", flush=True)
            if status != 0:
                failed.append(label)
    if failed:
        print(f"FAILED: {', '.join(failed)}. Repeat with BLOOD_SOURCE_TEST_SEED={env['BLOOD_SOURCE_TEST_SEED']}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
