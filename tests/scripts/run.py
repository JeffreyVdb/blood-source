#!/usr/bin/env python3
"""Checks that the scripts fail when something is missing, instead of passing over it.

    tests/scripts/run.py [binary]      the binary is not used

Each test copies scripts/ into a small project of its own. Python's standard library only.
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class Case(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="blood-source-scripts-")
        self.addCleanup(temporary.cleanup)
        self.dir = Path(temporary.name).resolve()
        # A temporary directory inside a clone must not count as part of it.
        self.ceiling = str(self.dir.parent)
        shutil.copytree(ROOT / "scripts", self.dir / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
        for name in ("workspace.blood", "server/package.blood"):
            (self.dir / name).parent.mkdir(exist_ok=True)
            shutil.copy(ROOT / name, self.dir / name)
        self.parts = self.dir / "scripts/parts.txt"
        self.write("there.txt", "")

    def write(self, name, text):
        path = self.dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def run_it(self, *words, **env):
        kept = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME")}
        kept["GIT_CEILING_DIRECTORIES"] = self.ceiling
        return subprocess.run(words, cwd=self.dir, env={**kept, **env}, stdin=subprocess.DEVNULL,
                              capture_output=True, encoding="utf-8", timeout=120)

    def check(self, step, **env):
        return self.run_it("scripts/check", step, **env)

    def fails(self, result, reason):
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn(reason, result.stderr)


class Parts(Case):
    def test_what_is_there_passes(self):
        self.write("some/tests/a.blood", 'test "a" {}\n')
        # The last line counts without a line end too.
        self.parts.write_text("# a note\n\nrequired file there.txt\nrequired tests some")
        r = self.check("parts")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("2 parts", r.stdout)
        self.parts.write_text("required file there.txt\nrequired file gone.txt")
        r = self.check("parts")
        self.fails(r, "parts are missing")
        self.assertIn("missing: file gone.txt", r.stdout)

    def test_no_list(self):
        self.parts.unlink()
        self.fails(self.check("parts"), "cannot be read")
        self.parts.mkdir()
        self.fails(self.check("parts"), "cannot be read")

    def test_a_list_that_requires_nothing(self):
        for text in ("", "# only a note\n"):
            self.parts.write_text(text)
            self.fails(self.check("parts"), "requires nothing")

    def test_unknown_words(self):
        for line, reason in [
            ("later file there.txt", "unknown state 'later'"),
            ("requierd file there.txt", "unknown state 'requierd'"),
            ("required fiel there.txt", "unknown kind 'fiel'"),
            ("required file there.txt too", "unknown word 'too'"),
            ("required file", "names nothing"),
        ]:
            with self.subTest(line=line):
                self.parts.write_text(f"required file there.txt\n{line}\n")
                self.fails(self.check("parts"), reason)


class Missing(Case):
    def test_web(self):
        self.fails(self.check("web"), "web/package.json is missing")
        self.fails(self.run_it("bash", "-ec", ". scripts/lib/common.sh; build_web"), "web/package.json is missing")

    def test_blood_tests(self):
        for step in ("test", "asan", "ubsan", "tsan"):
            self.fails(self.check(step), "there are no Blood tests")

    def test_external_tests(self):
        self.write("tests/smoke/run.py", "")
        self.fails(self.check("external", BINARY=shutil.which("true")), "there are no external tests")


class Commit(Case):
    def commit(self):
        r = self.run_it("bash", "-ec", ". scripts/lib/common.sh; write_build_info")
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        text = (self.dir / "server/src/generated/build_info.blood").read_text()
        return re.search(r'COMMIT: str = "(.*)"', text)[1]

    def test_commit(self):
        self.assertEqual(self.commit(), "", "outside a clone nobody knows it")
        self.write(".gitignore", "/build/\n/server/src/generated/\n")
        for words in (["init", "--quiet"], ["add", "."],
                      ["-c", "user.name=a", "-c", "user.email=a@localhost", "commit", "--quiet", "--message=a"]):
            r = self.run_it("git", *words)
            self.assertEqual(r.returncode, 0, r.stderr)
        self.assertRegex(self.commit(), r"^[0-9a-f]{12}$")
        self.write("there.txt", "changed")
        self.assertRegex(self.commit(), r"^[0-9a-f]{12}-dirty$")

    def test_commit_of_a_clone_around_it(self):
        clone = self.dir / "clone"
        shutil.copytree(self.dir, clone / "archive", ignore=shutil.ignore_patterns("clone"))
        self.dir = clone / "archive"
        for words in (["init", "--quiet", str(clone)],
                      ["-C", str(clone), "-c", "user.name=a", "-c", "user.email=a@localhost",
                       "commit", "--quiet", "--allow-empty", "--message=a"]):
            r = self.run_it("git", *words)
            self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.commit(), "")


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
