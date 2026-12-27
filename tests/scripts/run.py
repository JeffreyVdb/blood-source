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


HEADER = """msgid ""
msgstr ""
"Language: {language}\\n"
"Content-Type: text/plain; charset=UTF-8\\n"
"Plural-Forms: {forms}\\n"

"""
ENGLISH = HEADER.format(language="en-GB", forms="nplurals=2; plural=(n != 1);")
DUTCH = HEADER.format(language="nl", forms="nplurals=2; plural=n != 1;")
POLISH = HEADER.format(language="pl", forms="nplurals=3; plural=(n==1 ? 0 : n%10>=2 && n%10<=4 && (n%100<12 || n%100>14) ? 1 : 2);")


def text(key, english, *words, plural=None):
    """An entry of a catalogue."""
    lines = [f'msgctxt "{key}"', f'msgid "{english}"']
    if plural is None:
        lines.append(f'msgstr "{words[0] if words else ""}"')
    else:
        lines.append(f'msgid_plural "{plural}"')
        lines += [f'msgstr[{n}] "{w}"' for n, w in enumerate(words or ("", ""))]
    return "\n".join(lines) + "\n\n"


class Texts(Case):
    def pack(self, *words, english="", **others):
        self.write("locales/en-GB.po", ENGLISH + english)
        for language, content in others.items():
            self.write(f"locales/{language}.po", content)
        return self.run_it("scripts/pack-i18n", *words)

    def module(self, part):
        return (self.dir / "web/src/texts" / f"{part}.ts").read_text(encoding="utf-8")

    def test_a_text_becomes_code(self):
        english = (text("repo.open", "Open") + text("repo.path.none", "Nothing at {path}") + text("repo.commits", "{count} commit", plural="{count} commits")
                   + text("repo.join", "<link>Sign in</link> to see {name}<icon/>"))
        r = self.pack(english=english)
        self.assertEqual(r.returncode, 0, r.stderr)
        code = self.module("repo")
        self.assertIn("export const open = 'Open';", code)
        self.assertIn("export const pathNone = (v: { path: Value }): string => `Nothing at ${say(v.path)}`;", code)
        self.assertIn("form(v.count) === 'one' ? `${say(v.count)} commit` : `${say(v.count)} commits`", code)
        self.assertIn("[v.link('Sign in'), ` to see ${say(v.name)}`, v.icon()]", code)

    def test_a_text_cannot_become_other_code(self):
        r = self.pack(english=text("a.b", "`${{alert(1)}} ’ \\\\ \\n {x}") + text("a.c", "\\\\’; ${{x}}"))
        self.assertEqual(r.returncode, 0, r.stderr)
        code = self.module("a")
        self.assertIn("`\\`\\${alert(1)} ’ \\\\ \n ${say(v.x)}`", code)
        self.assertIn("'\\\\’; ${x}'", code)

    def test_what_is_wrong_in_the_english_texts(self):
        for english, reason in [
            (text("a.b", "One") + text("a.b", "Two"), "two texts for a.b"),
            (text("a.b-c", "One") + text("a.bC", "Two"), "have the same name in the code"),
            (text("nothing", "One"), "is not a key"),
            (text("a.delete", "One"), "cannot be a name in the code"),
            (text("a.b", "A {single brace"), "a single {"),
            (text("a.b", "<link>No end"), "<link> has no end"),
            (text("a.b", "No begin</link>"), "ends nothing"),
            (text("a.b", "{count} commits"), "{count} and a plural belong together"),
            (text("a.b", "A commit", plural="Commits"), "{count} and a plural belong together"),
            (text("a.b", "It's"), "write … and ’"),
            (text("a.b", "One", "Two"), "msgstr stays empty"),
            (text("a.b", "One "), "begins or ends with a blank"),
            ("msgctxt broken\n", "not a line of a PO file"),
        ]:
            with self.subTest(reason=reason):
                r = self.pack(english=english)
                self.fails(r, reason)
                self.assertIn("locales/en-GB.po:", r.stderr)
                self.assertFalse((self.dir / "web/src/texts").exists())

    def test_what_is_wrong_in_a_translation(self):
        english = text("a.b", "{name} has <b>gone</b>") + text("a.c", "{count} file", plural="{count} files")
        good = text("a.b", "{name} has <b>gone</b>", "{name} is <b>weg</b>") + text("a.c", "{count} file", "Een bestand", "{count} bestanden", plural="{count} files")
        self.assertEqual(self.pack(english=english, nl=DUTCH + good).returncode, 0)
        for bad, reason in [
            (DUTCH + good.split("\n\n")[0], "a.c is missing"),
            (DUTCH + good.replace("{name} is", "{naam} is"), "a.b needs"),
            (DUTCH + good.replace("<b>weg</b>", "weg"), "a.b needs"),
            (DUTCH + good.replace("Een bestand", ""), "a.c is not translated"),
            (DUTCH + good.replace("{count} bestanden", "Bestanden"), 'a.c: the form "other" does not say {count}'),
            (DUTCH + good.replace('msgid "{name} has', 'msgid "{name} had'), "the English text is another one now"),
            (DUTCH + "#, fuzzy\n" + good, "marked as fuzzy"),
            (DUTCH + good + text("a.d", "More", "Meer"), "a.d is not in en-GB.po"),
            (DUTCH.replace("n != 1", "n > 1") + good, "does not fit the language: 2"),
            (DUTCH.replace("n != 1", "process.exit(0)") + good, "cannot be read"),
            (DUTCH.replace("Language: nl", "Language: de") + good, 'does not say "Language: nl"'),
        ]:
            with self.subTest(reason=reason):
                self.fails(self.pack(english=english, nl=bad), reason)

    def test_a_language_with_more_plural_forms(self):
        english = text("a.c", "{count} file", plural="{count} files")
        r = self.pack(english=english, pl=POLISH + text("a.c", "{count} file", "{count} plik", "{count} pliki", "{count} plików", plural="{count} files"))
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_a_text_that_nothing_uses(self):
        self.write("web/src/a.tsx", "import * as t from '#texts/a';\nexport const x = t.used;\n")
        self.fails(self.pack("--check", english=text("a.used", "One") + text("a.unused", "Two")), "nothing uses a.unused")
        self.assertEqual(self.pack("--check", english=text("a.used", "One")).returncode, 0)

    def test_the_made_up_language(self):
        r = self.pack("--made-up", english=text("a.b", "Open {name} <link>now</link>"))
        self.assertEqual(r.returncode, 0, r.stderr)
        code = (self.dir / "build/texts-en-XA/a.ts").read_text(encoding="utf-8")
        self.assertIn("[`[Öþéñ ${say(v.name)} `, v.link('ñöŵ'), ' ~~~~]']", code)
        self.assertIn("'en-XA'", (self.dir / "build/texts-en-XA/language.ts").read_text(encoding="utf-8"))


class CiWorkflow(Case):
    def copy_repo_layout(self):
        self.write(".github/workflows/ci.yml", (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
        for suite in (ROOT / "tests").glob("*/run.py"):
            self.write(f"tests/{suite.parent.name}/run.py", "")
        for mjs in (ROOT / "tests/web").glob("*.mjs"):
            if '"node:test"' in mjs.read_text(encoding="utf-8"):
                self.write(f"tests/web/{mjs.name}", 'import { it } from "node:test";\n')

    def check_ci(self):
        return self.run_it("python3", "-I", "scripts/lib/check_ci.py", "--root", str(self.dir))

    def test_real_workflow_covers_everything(self):
        self.copy_repo_layout()
        r = self.check_ci()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("external suites on both targets", r.stdout)

    def test_unassigned_suite_fails(self):
        self.copy_repo_layout()
        ci = self.dir / ".github/workflows/ci.yml"
        # Use explicit EXTERNAL_SUITES so a new suite is not picked up by wildcard.
        ci.write_text("""name: CI
jobs:
  all:
    runs-on: ${{ matrix.runner }}
    strategy:
      matrix:
        include:
          - target: linux-x64
            runner: ubuntu-24.04
          - target: linux-arm64
            runner: ubuntu-24.04-arm
    steps:
      - run: scripts/check parts format shell workflows vendor lock check lint colors texts web notices test asan ubsan tsan build binary smoke
      - env:
          EXTERNAL_SUITES: accounts cli
        run: scripts/check external
""", encoding="utf-8")
        for p in list((self.dir / "tests").glob("*/run.py")):
            if p.parent.name not in ("smoke", "accounts", "cli"):
                p.unlink()
        for p in list((self.dir / "tests/web").glob("*.mjs")):
            p.unlink()
        self.assertEqual(self.check_ci().returncode, 0)
        self.write("tests/mystery/run.py", "")
        self.fails(self.check_ci(), "mystery")

    def test_unassigned_web_file_fails(self):
        self.copy_repo_layout()
        ci = self.dir / ".github/workflows/ci.yml"
        ci.write_text("""name: CI
jobs:
  base:
    runs-on: ${{ matrix.runner }}
    strategy:
      matrix:
        include:
          - target: linux-x64
            runner: ubuntu-24.04
          - target: linux-arm64
            runner: ubuntu-24.04-arm
    steps:
      - run: scripts/check parts format shell workflows vendor lock check lint colors texts web notices test asan ubsan tsan build binary smoke
      - env:
          EXTERNAL_SUITES: web
          WEB_FILES: pages.mjs
        run: scripts/check external
""", encoding="utf-8")
        for p in list((self.dir / "tests").glob("*/run.py")):
            if p.parent.name not in ("smoke", "web"):
                p.unlink()
        for p in list((self.dir / "tests/web").glob("*.mjs")):
            if p.name != "pages.mjs":
                p.unlink()
        self.assertEqual(self.check_ci().returncode, 0)
        self.write("tests/web/mystery.mjs", 'import { it } from "node:test";\n')
        self.fails(self.check_ci(), "mystery.mjs")


class Release(Case):
    def test_a_key_beside_where_one_stands(self):
        """The path of the key counts from where the script is called, not from the directory it signs."""
        self.write("install.sh", "SIGNED_FOR=a-test\n")
        self.write("dist/file", "text\n")
        self.run_it("ssh-keygen", "-q", "-N", "", "-t", "ed25519", "-f", "key")
        r = self.run_it("scripts/sign-release", "dist", "key")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.dir / "dist/SHA256SUMS.sig").exists())
        self.fails(self.run_it("scripts/sign-release", "dist", "no-key"), "no such file")

    def test_a_container_that_never_answers_stops_the_release(self):
        """Runs the step as it stands in the workflow, with programs that only pretend."""
        text = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
        step = re.search(r"- name: The container\n +run: \|\n((?: {10}.*\n)+)", text)[1]
        self.write("dist/x-linux-x64-container.tar.gz", "")
        self.write("tools/podman", '#!/bin/sh\n[ "$1" != logs ] || echo url=http://localhost:3000/setup#X\n')
        self.write("tools/sleep", "#!/bin/sh\n")
        for answers in (True, False):
            self.write("tools/curl", "#!/bin/sh\nexit " + ("0" if answers else "7") + "\n")
            for tool in (self.dir / "tools").iterdir():
                tool.chmod(0o755)
            # As GitHub calls it for "shell: bash".
            r = self.run_it("bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", step, PATH=f"{self.dir}/tools:{os.environ['PATH']}", TARGET="linux-x64")
            self.assertEqual(r.returncode == 0, answers, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
