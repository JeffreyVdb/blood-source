"""Puts programs in place that a test runs a moment later.

`helper` finds or builds the programs of our own that tests need beside `blood-source`. For the others:
Python must not have such a file open for writing itself. When another thread starts a process at that
moment, the new process has a copy of every open file until its `exec`, and Linux refuses to run a
program that anybody has open for writing: "Text file busy". Here a process of its own writes the file,
and it is gone before the program can be run.
"""

import fcntl
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def write_program(path, text):
    """A script or binary at `path` that can be run."""
    subprocess.run(["sh", "-c", 'cat > "$1" && chmod 755 "$1"', "sh", str(path)], input=text.encode() if isinstance(text, str) else text, check=True)


def copy_program(source, target):
    subprocess.run(["cp", "--", str(source), str(target)], check=True)
    return str(target)


def helper(name, *flags):
    """The path of a program from server/src/testing/programs.blood, which does what its name says.

    BLOOD_SOURCE_TEST_PROGRAMS names a built one. Otherwise it is built here, with `flags` such as --asan."""
    out = ROOT / "build" / ("helpers" + "".join(flags))
    built = os.environ.get("BLOOD_SOURCE_TEST_PROGRAMS")
    if built and flags:
        raise SystemExit(f"BLOOD_SOURCE_TEST_PROGRAMS names a program without {' '.join(flags)}")
    program = Path(built).resolve() if built else out / "test_programs"
    program.parent.mkdir(parents=True, exist_ok=True)
    # Suites that run side by side need the same program at the same time.
    with open(program.parent / ".lock", "w", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if flags:
            store = ROOT / "build" / "db" / out.name
            store.parent.mkdir(exist_ok=True)
            subprocess.run(["blood", "--db", store, "build", "bs.testing.programs.main", "-o", program, *flags], cwd=ROOT, check=True)
        elif not built:
            subprocess.run([ROOT / "scripts/build-helpers"], check=True, stdout=subprocess.DEVNULL)
        named = program.parent / name
        # A hard link, because the name of the process has to be this one, and because it is also copied.
        if not (named.exists() and named.samefile(program)):
            temporary = named.with_name(f".{name}.new")
            temporary.unlink(missing_ok=True)
            os.link(program, temporary)
            os.replace(temporary, named)
    return str(named)


def clock_environment(path):
    """The test owns the clock file. Prefix milliseconds with = to freeze time, omit it for an offset."""
    library = path.with_suffix(".so")
    if not library.exists():
        subprocess.run(["cc", "-shared", "-fPIC", "-o", library, ROOT / "tests/clock.c"], check=True)
    return {"LD_PRELOAD": str(library), "BS_TEST_CLOCK": str(path)}
