"""Checks that the shares of "blood test" have every test of the whole.

    check_shares.py <list of all> <list of a share>...

Each is what "blood test --list" printed. A test may be in more than one share.
"""

import re
import sys


def tests(path):
    with open(path, encoding="utf-8") as f:
        text = f.read()
    names = set(re.findall(r"^(.+) \(depth \d+, \w+\)", text, re.M))
    count = re.search(r"^ok listed=(\d+) ", text, re.M)
    if not count or int(count[1]) != len(names) or not names:
        sys.exit(f"{path}: not a complete list of tests")
    return names


whole = tests(sys.argv[1])
left_out = whole - set().union(*map(tests, sys.argv[2:]))
for name in sorted(left_out):
    print(f"in no share: {name}")
if left_out:
    sys.exit(f"{len(left_out)} tests did not run")
print(f"{len(whole)} tests, all of them in a share")
