"""Puts programs in place that a test runs a moment later.

Python must not have such a file open for writing itself. When another thread starts a process at that
moment, the new process has a copy of every open file until its `exec`, and Linux refuses to run a
program that anybody has open for writing: "Text file busy". Here a process of its own writes the file,
and it is gone before the program can be run.
"""

import subprocess


def write_program(path, text):
    """A script at `path` that can be run."""
    subprocess.run(["sh", "-c", 'cat > "$1" && chmod 755 "$1"', "sh", str(path)], input=text, encoding="utf-8", check=True)


def copy_program(source, target):
    subprocess.run(["cp", "--", str(source), str(target)], check=True)
    return str(target)
