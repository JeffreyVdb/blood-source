#!/usr/bin/env python3
"""Runs the real blood-source binary and checks its command line from outside.

    tests/cli/run.py [binary]      build/blood-source when no binary is named

Python's standard library only. Nothing outside a temporary directory is written.
"""

import json
import os
import pty
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BINARY = ROOT / "build" / "blood-source"

COMMANDS = {
    "serve": [],
    "migrate": [],
    "doctor": [],
    "backup": ["somewhere"],
    "backup verify": ["somewhere"],
    "restore": ["somewhere"],
    "admin person create": ["somebody"],
    "admin person list": [],
    "admin person disable": ["somebody"],
    "admin person enable": ["somebody"],
    "admin person set-admin": ["somebody"],
    "admin person unset-admin": ["somebody"],
    "admin person set-password": ["somebody"],
    "admin person verify-email": ["somebody", "somebody@example.com"],
    "admin invite": [],
    "admin deleted": [],
    "admin restore": ["somebody"],
    "admin token create": ["somebody", "--name", "x", "--scopes", "all"],
    "admin key add": ["somebody", "somewhere"],
    "waiting": [],
    "issue list": [],
    "issue show": ["1"],
    "issue open": ["--title", "x"],
    "issue comment": ["1", "--body", "x"],
    "issue close": ["1"],
    "issue reopen": ["1"],
    "mr list": [],
    "mr show": ["1"],
    "mr open": ["--title", "x"],
    "mr comment": ["1", "--body", "x"],
    "mr review": ["1", "--approve"],
    "mr merge": ["1"],
    "mr checks": ["1"],
    "mr diff": ["1"],
    "release list": [],
    "release show": [],
    "release create": ["v1"],
    "release edit": ["v1", "--title", "x"],
    "release publish": ["v1"],
    "release upload": ["v1", "somewhere"],
    "release download": [],
    "release delete": ["v1"],
    "release undelete": ["v1"],
}


class Case(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.dir = Path(temporary.name).resolve()

    def run_it(self, *words, env=None, stdout=subprocess.PIPE):
        """Runs the binary in an empty directory, with nothing but `env` in its environment."""
        return subprocess.run(
            [str(BINARY), *words], cwd=self.dir, env=env or {}, stdin=subprocess.DEVNULL,
            stdout=stdout, stderr=subprocess.PIPE, encoding="utf-8", timeout=20,
        )

    def test_licences(self):
        """Every copy of the binary has the notices of those whose work is in it."""
        said = self.fine("licences")
        self.assertEqual(said, (ROOT / "THIRD-PARTY-NOTICES.md").read_text())
        for whose in ("Ryan Carniato", "Copyright (c) 2026 Anomaly", "UNICODE LICENSE V3", "SQLite", "SIL OPEN FONT LICENSE",
                      "The Bagel Fat Project Authors", "The Hanken Grotesk Project Authors", "Eigil Nikolajsen", "Meta Platforms"):
            self.assertIn(whose, said)

    def fine(self, *words, env=None):
        r = self.run_it(*words, env=env)
        self.assertEqual((r.returncode, r.stderr), (0, ""), words)
        return r.stdout

    def misused(self, *words, env=None):
        r = self.run_it(*words, env=env)
        self.assertEqual((r.returncode, r.stdout), (2, ""), words)
        return r.stderr

    def write(self, text):
        path = self.dir / "config.toml"
        path.write_text(text, encoding="utf-8")
        return str(path)

    def settings(self, *words, env=None):
        """What `serve --check --json` shows: {key: (value, from)}."""
        answer = json.loads(self.fine("serve", "--check", "--json", *words, env=env))
        return {s["key"]: (s["value"], s["from"]) for s in answer["settings"]}


class Help(Case):
    def test_help_names_every_command(self):
        text = self.fine("help")
        for command in [*COMMANDS, "version", "help"]:
            self.assertIn(f"  {command.split()[0]} ", text)
        for word in ["Blood Source", "--config", "--data", "Exit codes: 0", "help settings"]:
            self.assertIn(word, text)
        self.assertEqual(text, self.fine("-h"))
        self.assertIn("Exit codes", self.fine("--help"))

    def test_every_command_has_help(self):
        for command in [*COMMANDS, "version", "help"]:
            words = command.split()
            text = self.fine(*words, "--help")
            self.assertIn(f"Usage: blood-source {command}", text)
            self.assertEqual(text, self.fine("help", *words))

    def test_settings(self):
        text = self.fine("help", "settings")
        for key in self.settings():
            self.assertIn(f"\n{key}\n", text)
            self.assertIn("BLOOD_SOURCE_" + key.upper().replace(".", "_"), text)

    def test_documentation_lists_every_setting(self):
        text = (ROOT / "docs" / "CONFIGURATION.md").read_text(encoding="utf-8")
        for key, (value, _) in self.settings().items():
            self.assertIn(f"`{key}`", text)
            self.assertIn("BLOOD_SOURCE_" + key.upper().replace(".", "_"), text)
            if value != "(not set)":
                self.assertIn(f"`{value}`", text)


class Version(Case):
    def test_version(self):
        text = self.fine("version")
        self.assertEqual(text, self.fine("--version"))
        answer = json.loads(self.fine("version", "--json"))
        commit = f"commit {answer['commit']}" if answer["commit"] else "unknown commit"
        self.assertEqual(text, f"blood-source {answer['version']} ({commit})\n")
        self.assertNotEqual(answer["commit"], "unknown")


class Usage(Case):
    def test_wrong_use(self):
        for words, hint in [
            ([], "--help"),
            (["srve"], "'serve'"),
            (["backup", "somewhere", "x"], "'x'"),
            (["serve", "--lisen", "x"], "'--listen'"),
            (["serve", "extra"], "extra"),
            (["serve", "--listen"], "--listen"),
            (["serve", "--json"], "--check"),
            (["backup"], "DIRECTORY"),
            (["backup", "verify"], "BACKUP"),
            (["restore"], "BACKUP"),
            (["help", "bakup"], "'backup'"),
            (["--data", "a", "--data", "b", "version"], "--data"),
        ]:
            with self.subTest(words=words):
                self.assertIn(hint, self.misused(*words))

    def test_words_that_are_no_text(self):
        r = subprocess.run([str(BINARY).encode(), b"\xff\xfe"], env={}, capture_output=True, timeout=20)
        self.assertEqual((r.returncode, r.stdout), (2, b""))

    def test_a_reader_that_has_gone(self):
        read, write = os.pipe()
        os.close(read)
        try:
            r = self.run_it("version", stdout=write)
        finally:
            os.close(write)
        self.assertEqual((r.returncode, r.stderr), (0, ""))


class Configuration(Case):
    def test_defaults(self):
        shown = self.settings()
        self.assertEqual(shown["data"], ("/var/lib/blood-source", "default"))
        self.assertEqual(shown["http.listen"], ("127.0.0.1:3000", "default"))

    def test_precedence(self):
        path = self.write('[http]\nlisten = "127.0.0.1:1"\n')
        env = {"BLOOD_SOURCE_HTTP_LISTEN": "127.0.0.1:2"}
        file = ("--config", path)
        self.assertEqual(self.settings(*file)["http.listen"], ("127.0.0.1:1", f"{path}:2"))
        self.assertEqual(self.settings(*file, env=env)["http.listen"], ("127.0.0.1:2", "BLOOD_SOURCE_HTTP_LISTEN"))
        self.assertEqual(self.settings(*file, "--listen", "[::1]:3", env=env)["http.listen"], ("[::1]:3", "--listen"))
        by_name = self.settings(env={"BLOOD_SOURCE_CONFIG": path})
        self.assertEqual(by_name["http.listen"][0], "127.0.0.1:1")

    def test_check_for_people(self):
        path = self.write('public_url = "https://Git.Example.com/"\n')
        text = self.fine("serve", "--check", "--config", path)
        self.assertIn("The settings are valid.", text)
        self.assertRegex(text, r"public_url +https://git\.example\.com +" + path + ":1")

    def test_data_from_the_current_directory(self):
        for words, env in [(["--data", "./d"], {}), ([], {"BLOOD_SOURCE_DATA": "d"})]:
            self.assertEqual(self.settings(*words, env=env)["data"][0], str(self.dir / "d"))
        self.assertFalse((self.dir / "d").exists())

    def test_every_mistake_at_once(self):
        path = self.write('data = "here"\nlisten = "x"\n[http]\nworkers = 0\n')
        text = self.misused("serve", "--config", path, "--log-format", "xml", env={"BLOOD_SOURCE_LOG_LEVEL": "loud"})
        self.assertTrue(text.startswith("error: The configuration has 5 mistakes."), text)
        for part in [
            f'{path}:2: "listen" is not a setting. Did you mean "http.listen"?',
            f"data (from {path}:1)", f"http.workers (from {path}:4)",
            "log.level (from BLOOD_SOURCE_LOG_LEVEL)", "log.format (from --log-format)", "help settings",
        ]:
            self.assertIn(part, text)

    def test_files_that_cannot_be_used(self):
        self.assertIn("does not exist", self.misused("doctor", "--config", "nowhere.toml"))
        self.assertIn("is a directory", self.misused("doctor", "--config", "."))
        self.assertIn("invalid TOML", self.misused("doctor", "--config", self.write("data = \n")))
        if os.geteuid() != 0:
            path = self.write("")
            os.chmod(path, 0)
            self.assertIn("permission denied", self.misused("doctor", "--config", path))

    def test_unknown_variable_is_a_warning(self):
        r = self.run_it("serve", "--check", "--json", env={"BLOOD_SOURCE_LISTEN": "x"})
        self.assertEqual(r.returncode, 0)
        json.loads(r.stdout)
        self.assertTrue(r.stderr.startswith("warning: "), r.stderr)
        self.assertIn("BLOOD_SOURCE_HTTP_LISTEN", r.stderr)

    def test_a_git_that_cannot_be_used(self):
        old = Path(self.dir) / "old-git"
        old.write_text("#!/bin/sh\necho git version 2.30.2\n")
        old.chmod(0o755)
        data = Path(self.dir) / "data"
        for program, says in [("no-such-git", "Could not find"), (str(old), "Git 2.30, which is too old"), ("/bin/true", "does not work as Git")]:
            r = self.run_it("--data", str(data), "serve", "--listen", "127.0.0.1:0", env={"BLOOD_SOURCE_GIT_PROGRAM": program})
            self.assertEqual(r.returncode, 1, r.stderr)
            self.assertIn(says, r.stderr)
            self.assertIn("git.program", r.stderr)
            # Nothing was made or changed.
            self.assertFalse(data.exists())

    def test_colour_only_on_a_terminal(self):
        for env, coloured in [({"TERM": "xterm"}, True), ({"TERM": "xterm", "NO_COLOR": "1"}, False)]:
            ours, theirs = pty.openpty()
            process = subprocess.Popen(
                [str(BINARY), "serve", "--log-level", "loud"], env=env, cwd=self.dir,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=theirs,
            )
            code = process.wait(timeout=20)
            os.close(theirs)
            text = os.read(ours, 65536).decode()
            os.close(ours)
            self.assertEqual((code, "\x1b[" in text), (2, coloured))
            self.assertIn("error:", text)



def main():
    global BINARY
    if len(sys.argv) > 2 or (len(sys.argv) == 2 and sys.argv[1].startswith("-")):
        sys.exit(__doc__)
    if len(sys.argv) == 2:
        BINARY = Path(sys.argv[1]).resolve()
    if not BINARY.is_file():
        sys.exit(f"{BINARY} does not exist. Build it first, or name the binary: tests/cli/run.py BINARY")
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    result = unittest.TextTestRunner().run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)


if __name__ == "__main__":
    main()
