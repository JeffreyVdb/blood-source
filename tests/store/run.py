#!/usr/bin/env python3
"""Run every store test: tests/store/run.py

Builds the program that these tests drive, then runs the files at the same time. scripts/check
gives every run.py the path of blood-source, which is not needed here.

BLOOD_SOURCE_STORE_WRITER   a built bs.testing.store_writer to use instead
BLOOD_SOURCE_TEST_SECONDS   how long each random test runs, 6 by default
BLOOD_SOURCE_TEST_SEED      repeat the choices of an earlier run
"""

import concurrent.futures
import glob
import os
import random
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
NATIVE = os.path.join(ROOT, "pkg", "csqlite", "native")


def build():
    path = os.path.join(ROOT, "build", "store_writer")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    subprocess.run(["blood", "build", "bs.testing.store_writer.main", "-o", path], cwd=ROOT, check=True)
    return path


def compile_strictly():
    """Our own C code gives no warnings."""
    compiler = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
    if not compiler:
        return 0, "SKIPPED: no C compiler, so the C code was not checked for warnings\n"
    with tempfile.TemporaryDirectory() as out:
        command = [compiler, "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2", "-c", "-I", NATIVE + "/sqlite", NATIVE + "/csqlite.c", "-o", out + "/csqlite.o"]
        done = subprocess.run(command, capture_output=True, text=True)
    return done.returncode, done.stderr or "ok      csqlite.c compiles without warnings\n"


SPLIT = {"test_kill_migrations.py": 2}


def run_file(path, binary, env, part=None):
    run_env = env if part is None else {**env, "BLOOD_SOURCE_TEST_PART": part}
    done = subprocess.run([sys.executable, path, binary], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=run_env)
    return done.returncode, done.stdout


def main():
    binary = os.path.abspath(os.environ["BLOOD_SOURCE_STORE_WRITER"]) if "BLOOD_SOURCE_STORE_WRITER" in os.environ else build()
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    env.setdefault("BLOOD_SOURCE_TEST_SEED", str(random.randrange(1 << 32)))
    files = sorted(glob.glob(os.path.join(HERE, "test_*.py")))
    tasks = []
    for f in files:
        name = os.path.basename(f)
        parts = SPLIT.get(name, 1)
        if parts == 1:
            tasks.append((name, f, None))
        else:
            for index in range(1, parts + 1):
                tasks.append((f"{name} ({index}/{parts})", f, f"{index}/{parts}"))
    failed = []
    with concurrent.futures.ThreadPoolExecutor(len(tasks) + 1) as pool:
        jobs = {"csqlite.c": pool.submit(compile_strictly)}
        jobs.update({label: pool.submit(run_file, path, binary, env, part) for label, path, part in tasks})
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
