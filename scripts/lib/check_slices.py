#!/usr/bin/env python3
"""Finds slices of text and bytes that end or begin at a fixed place, and asks for a reason.

`text[a..b]` ends the server if `a` or `b` lies inside a character or behind the end. A place that was
found, such as that of a colon, is fine. One that is counted, such as "the first 500 bytes", is not:
somebody will send a character that lies across it. `bs.system.beginning` shortens text safely.

Right behind what was found, and a beginning or end that the same line asks for with `starts_with` or
`ends_with`, count as found too. Where another counted place is right, the line, or the one above it, says why:

    // slice: 32 hexadecimal digits, checked above.

Usage: scripts/lib/check_slices.py [file ...]
"""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REASON = re.compile(r"//\s*slice: \S")
# Something that is indexed, and what is between the brackets, with brackets of its own in it.
OPEN = re.compile(r"[\w)\]]\[")
# A limit, a constant, or a number that is more than one byte.
COUNTED = re.compile(r"\bmin(?:<\w+>)?\(|\b(?:most|limit|max)\b|\b[A-Z][A-Z0-9_]{2,}\b(?!\.len)|(?<![\w.])(?:[2-9]|\d{2,})(?:u64)?\b")
SAFE = re.compile(r"floor_char_boundary")
# The byte after a place that was found, or the end if there is none.
AFTER_FOUND = re.compile(r"(?:std\.num\.)?min\(\w+(?: \+ 1)?, [\w.]+\.len(?:\(\))?\)|find_byte\([^)]*\)")
# What the text begins or ends with was looked at in the same line.
PROVEN = re.compile(r"\b(?:starts|ends)_with(?:_any_case)?\(")


def without_text(line):
    """`line` with the text between quotes and the comment at its end blanked out, but not code inside `${}`."""
    out, i, stack = [], 0, []
    while i < len(line):
        c = line[i]
        if stack and stack[-1] == '"':
            if c == "\\":
                out.append("  ")
                i += 2
                continue
            if c == '"':
                stack.pop()
            elif line.startswith("${", i):
                stack.append("{")
                out.append("  ")
                i += 2
                continue
            out.append(" ")
        else:
            if line.startswith("//", i):
                break
            if c == "'" and (m := re.match(r"'(?:\\.|[^\\'])'", line[i:])):
                out.append(" " * m.end())
                i += m.end()
                continue
            if c == '"':
                stack.append('"')
                out.append(" ")
            else:
                if stack and c == "{":
                    stack.append("{")
                if stack and c == "}":
                    stack.pop()
                out.append(c)
        i += 1
    return "".join(out)


def slices(code):
    """What is between the brackets of every slice in a line."""
    for m in OPEN.finditer(code):
        depth, i = 1, m.end()
        while i < len(code) and depth:
            depth += {"[": 1, "]": -1}.get(code[i], 0)
            i += 1
        inside = code[m.end() : i - 1]
        # The two dots of this pair of brackets, not of one inside it.
        level = 0
        for at, c in enumerate(inside):
            level += {"[": 1, "(": 1, "{": 1, "]": -1, ")": -1, "}": -1}.get(c, 0)
            if level == 0 and inside.startswith("..", at):
                yield inside
                break


def findings(path):
    lines = path.read_text(encoding="utf-8").splitlines()
    for n, line in enumerate(lines):
        if ".." not in line or line.lstrip().startswith("//"):
            continue
        if PROVEN.search(line) or REASON.search(line) or (n and lines[n - 1].lstrip().startswith("//") and REASON.search(lines[n - 1])):
            continue
        for inside in slices(without_text(line)):
            if COUNTED.search(AFTER_FOUND.sub("found", inside)) and not SAFE.search(inside):
                yield n + 1, inside.strip(), line.strip()
                break


def main():
    if len(sys.argv) > 1:
        files = [Path(a) for a in sys.argv[1:]]
    else:
        listed = subprocess.run(
            ["git", "ls-files", "--cached", "--others", "--exclude-standard", "server/src/*.blood", "pkg/*.blood"],
            cwd=ROOT, check=True, capture_output=True, text=True,
        ).stdout.split()
        files = [ROOT / f for f in listed if not f.endswith("_tests.blood") and "/testing/" not in f and (ROOT / f).exists()]
    bad = 0
    for path in files:
        for number, inside, line in findings(path):
            shown = path.relative_to(ROOT) if path.is_relative_to(ROOT) else path
            print(f"{shown}:{number}: [{inside}] is counted, not found")
            bad += 1
    if bad:
        print(f"\n{bad} slices need a look. Shorten text with bs.system.beginning, or write the reason: // slice: ...")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
