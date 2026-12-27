"""Checks the layout of text files. Blood 0.0.24 has no formatter, so this covers the basics.

Every text file that Git knows or would add: UTF-8, line ends as LF, no blanks at the end of a line, one
line end at the end of the file, no tabs. Blood code: at most 200 characters on a line, not counting what is
inside quotes, because a long message cannot be split.
"""
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
BINARY = {".gif", ".ico", ".jpg", ".pdf", ".png", ".webp", ".woff", ".woff2", ".zip", ".gz", ".db"}
# Not ours: files of others stay as they came.
VENDORED = ("pkg/csqlite/native/sqlite/", "design/syntax/blood.tmLanguage.json", "design/syntax/LICENSE", "ui/fonts/")
TABS_ALLOWED = {".mk"}
BLOOD_WIDTH = 200
QUOTED = re.compile(r'"(?:[^"\\]|\\.)*"')

names = subprocess.run(["git", "-C", ROOT, "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                       check=True, stdout=subprocess.PIPE).stdout.decode().split("\0")
bad = checked = 0


def report(name, line, what):
    global bad
    bad += 1
    print(f"{name}:{line}: {what}")


for name in sorted(set(filter(None, names))):
    path = ROOT / name
    if name.startswith(VENDORED) or path.suffix in BINARY or path.is_symlink() or not path.is_file():
        continue
    data = path.read_bytes()
    checked += 1
    try:
        text = data.decode()
    except UnicodeDecodeError as error:
        report(name, data[:error.start].count(b"\n") + 1, "not valid UTF-8 (add the extension to BINARY if it is not a text file)")
        continue
    if not text:
        continue
    if text.startswith("\ufeff"):
        report(name, 1, "starts with a byte order mark")
    if not text.endswith("\n"):
        report(name, text.count("\n") + 1, "no line end at the end of the file")
    elif text.endswith("\n\n"):
        report(name, text.count("\n"), "empty lines at the end of the file")
    for number, line in enumerate(text.split("\n"), 1):
        if line.endswith("\r"):
            report(name, number, "line ends with CR LF")
        elif line.endswith((" ", "\t")):
            report(name, number, "blanks at the end of the line")
        if "\t" in line and path.suffix not in TABS_ALLOWED:
            report(name, number, "tab")
        if path.suffix == ".blood" and len(QUOTED.sub('""', line)) > BLOOD_WIDTH:
            report(name, number, f"more than {BLOOD_WIDTH} characters outside quotes")

if checked == 0:
    sys.exit("no files found to check")
print(f"{checked} files, {bad} problems")
sys.exit(bad > 0)
