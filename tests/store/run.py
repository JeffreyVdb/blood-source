#!/usr/bin/env python3
"""Run every store test: tests/store/run.py

Builds the program that these tests drive, then runs the files at the same time. scripts/check
gives every run.py the path of blood-source, which is not needed here.

BLOOD_SOURCE_TEST_PROGRAMS  the built test_programs to use instead of building it
BLOOD_SOURCE_TEST_SEED      repeat the choices of an earlier run
"""

import concurrent.futures
import glob
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "tests"))
from programs import helper  # noqa: E402
NATIVE = os.path.join(ROOT, "pkg", "csqlite", "native")


def compile_strictly():
    """Our own C code gives no warnings."""
    compiler = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
    if not compiler:
        return 0, "SKIPPED: no C compiler, so the C code was not checked for warnings\n"
    with tempfile.TemporaryDirectory() as out:
        command = [compiler, "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2", "-c", "-I", NATIVE + "/sqlite", NATIVE + "/csqlite.c", "-o", out + "/csqlite.o"]
        done = subprocess.run(command, capture_output=True, text=True)
    return done.returncode, done.stderr or "ok      csqlite.c compiles without warnings\n"


def run_file(path, binary, env):
    done = subprocess.run([sys.executable, path, binary], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
    return done.returncode, done.stdout


def main():
    binary = helper("store_writer")
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    env.setdefault("BLOOD_SOURCE_TEST_SEED", "42")
    files = sorted(glob.glob(os.path.join(HERE, "test_*.py")))
    failed = []
    with concurrent.futures.ThreadPoolExecutor(len(files) + 1) as pool:
        jobs = {"csqlite.c": pool.submit(compile_strictly)}
        jobs.update({os.path.basename(path): pool.submit(run_file, path, binary, env) for path in files})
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
