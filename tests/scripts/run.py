#!/usr/bin/env python3
"""Checks that the scripts fail when something is missing, instead of passing over it.

    tests/scripts/run.py [binary]      the binary is not used

Each test copies scripts/ into a small project of its own. Python's standard library only.
"""

import json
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


class Ports(Case):
    def test_listeners(self):
        check = ("python3", "-I", "scripts/lib/check_test_ports.py")
        self.write("tests/sample/run.py", 'http.server.HTTPServer(("127.0.0.1", 0), Handler)\n')
        self.assertEqual(self.run_it(*check).returncode, 0)
        self.write("tests/sample/run.py", 's.bind(("127.0.0.1", 4000))\n')
        self.fails(self.run_it(*check), "bind the test listener to port zero")
        self.write("tests/sample/run.py", "def port():\n    with socket.socket() as s:\n        return s.getsockname()[1]\n")
        self.fails(self.run_it(*check), "keep the socket bound")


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


class Processors(Case):
    def test_the_limit_of_a_job_counts(self):
        there = int(subprocess.run(["nproc"], capture_output=True, text=True, check=True).stdout)
        for limit, want in [("max 100000", there), ("100000 100000", 1), ("150000 100000", min(2, there)), ("99900000 100000", there), (None, there)]:
            if limit:
                self.write("limit", limit + "\n")
            else:
                (self.dir / "limit").unlink()
            r = self.run_it("bash", "-ec", ". scripts/lib/common.sh; processors limit")
            self.assertEqual((r.stdout, r.stderr), (f"{want}\n", ""), limit)


class Shares(Case):
    """tsan runs in shares where there are enough processors: none may be left out."""

    def lists(self, whole, *shares):
        for name, tests in [("whole", whole), *((f"{i}.list", share) for i, share in enumerate(shares))]:
            self.write(name, "query-v2 test scope=local\n" + "".join(f"{t} (depth 0, Direct) native\n" for t in tests) + f"ok listed={len(tests)} picked={len(tests)}\n")
        return self.run_it("python3", "-I", "scripts/lib/check_shares.py", "whole", *(f"{i}.list" for i in range(len(shares))))

    def test_every_test_is_in_a_share(self):
        r = self.lists(["a.b c", "a.d (e)", "f.g"], ["a.b c", "f.g"], ["a.d (e)", "f.g"])
        self.assertEqual((r.returncode, r.stdout), (0, "3 tests, all of them in a share\n"), r.stderr)
        r = self.lists(["a.b c", "a.d (e)", "f.g"], ["a.b c"], ["f.g"])
        self.fails(r, "1 tests did not run")
        self.assertIn("in no share: a.d (e)", r.stdout)

    def test_a_list_that_is_cut(self):
        self.lists(["a.b"], ["a.b"])
        self.write("whole", "a.b (depth 0, Direct) native\n")
        self.fails(self.run_it("python3", "-I", "scripts/lib/check_shares.py", "whole", "0.list"), "not a complete list")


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


class Suites(Case):
    """scripts/check external: what runs beside what, and what it says."""

    SUITE = """import fcntl, pathlib, sys, time
here = pathlib.Path("running"); here.mkdir(exist_ok=True)
me = here / pathlib.Path(__file__).parent.name
pair = {pair}
with open("lock", "w") as lock:
    fcntl.flock(lock, fcntl.LOCK_EX)
    me.touch()
    most = {{p.name for p in here.iterdir()}}
    if len(most) > 2 or (len(most) > 1 and most & {{"crash", "git", "merges"}}):
        raise AssertionError(most)
    if pair <= most:
        pathlib.Path("together").touch()
if me.name in pair:
    end = time.monotonic() + 30
    while not pathlib.Path("together").exists():
        assert time.monotonic() < end, most
        time.sleep(0.01)
    most |= pair
me.unlink()
print("beside", *sorted(most - {{me.name}}))
sys.exit({code})
"""

    def suites(self, codes, **env):
        # The first two parallel suites must both start before either ends.
        pair = [name for name in codes if name not in ("git", "crash", "merges", "runner")][:2]
        for name, code in codes.items():
            self.write(f"tests/{name}/run.py", self.SUITE.format(code=code, pair=repr(set(pair))))
        return self.check("external", BINARY=shutil.which("true"), EXTERNAL_SUITES=" ".join(codes), **env)

    def test_all_run_when_one_fails(self):
        r = self.suites({"board": 0, "cli": 3, "git": 1, "issues": 0})
        self.fails(r, "FAILED: scripts/check external")
        self.assertIn("4 suites, 2 failed: git cli\n", r.stdout)
        for name, how in (("board", "ok"), ("cli", "FAILED with exit code 3"), ("git", "FAILED with exit code 1"), ("issues", "ok")):
            # Lines of two suites may alternate, so each has the name of its own.
            own = "".join(line for line in r.stdout.splitlines(True) if line.startswith((f"--- tests/{name}/", f"{name} | ", f"    {name}: ")))
            self.assertRegex(own, rf"^--- tests/{name}/run.py\n{name} \| beside[a-z ]*\n    {name}: {how} in \d+ s\n$")

    def test_lines_appear_while_a_suite_runs(self):
        # It ends only after its first line was read here.
        self.write("tests/git/run.py", """import pathlib, signal, time
print("begun")
signal.alarm(60)
while not pathlib.Path("seen").exists():
    time.sleep(0.01)
print("done", end="")
""")
        words = [sys.executable, "-I", "scripts/lib/run_suites.py", shutil.which("true"), "git"]
        with subprocess.Popen(words, cwd=self.dir, stdout=subprocess.PIPE, text=True) as process:
            before = [process.stdout.readline() for _ in range(2)]
            (self.dir / "seen").touch()
            after = process.stdout.read()
        self.assertEqual((before, process.returncode), (["--- tests/git/run.py\n", "git | begun\n"], 0))
        self.assertRegex(after, r"^git \| done\n    git: ok in \d+ s\n1 suites, 0 failed\n$")

    def test_timeout_keeps_output_and_ends_the_whole_suite(self):
        # Fire the alarm once the detached grandchild is there, however long Python took to start.
        self.write("tests/runner/run.py", """import os, pathlib, signal
watcher = os.getppid()
store = pathlib.Path("test-store").resolve()
store.mkdir()
suite = pathlib.Path(os.environ["BLOOD_SOURCE_SUITE"])
(suite / "store").symlink_to(store)
(store / "lock").write_text(suite.name)
print("test_stuck", end="")
pathlib.Path("leader").write_text(str(os.getpid()))
if not os.fork():
    os.setpgid(0, 0)
    pathlib.Path("group").write_text(str(os.getpid()))
    if not os.fork():
        os.setsid()
        pathlib.Path("grandchild").write_text(str(os.getpid()))
        os.kill(watcher, signal.SIGALRM)
signal.alarm(60)
signal.pause()
""")
        self.write("tools/podman", '#!/bin/sh\nprintf "%s\\n" "$@" > removal\n')
        (self.dir / "tools/podman").chmod(0o755)
        self.write("tests/git/run.py", """from pathlib import Path
for name in ("leader", "group", "grandchild"):
    assert not (Path("/proc") / Path(name).read_text()).exists(), name
print("ran afterwards")
""")
        r = self.check("external", BINARY=shutil.which("true"), EXTERNAL_SUITES="runner git", PATH=f"{self.dir}/tools:{os.environ['PATH']}")
        self.fails(r, "FAILED: scripts/check external")
        self.assertIn("--- tests/runner/run.py\nrunner | test_stuck\nrunner | runner timed out", r.stdout)
        self.assertIn("git | ran afterwards\n    git: ok", r.stdout)
        self.assertIn("2 suites, 1 failed: runner", r.stdout)
        store = self.dir / "test-store"
        self.assertEqual((self.dir / "removal").read_text().splitlines(),
                         [f"--root={store}/root", f"--runroot={store}/run", "rm", "--all", "--force", "--time=0"])

    def test_failure_is_reported_even_when_a_child_keeps_stderr(self):
        self.write("tests/git/run.py", """import os, pathlib, signal, sys
pid = os.fork()
if not pid:
    os.setsid()
    signal.signal(signal.SIGALRM, lambda *_: sys.exit("listener timed out"))
    signal.alarm(60)
    signal.pause()
pathlib.Path("listener").write_text(str(pid))
print("setup failed", file=sys.stderr)
sys.exit(3)
""")
        r = self.check("external", BINARY=shutil.which("true"), EXTERNAL_SUITES="git")
        self.fails(r, "FAILED: scripts/check external")
        self.assertIn("git | setup failed\n    git: FAILED with exit code 3", r.stdout)
        self.assertNotIn("listener timed out", r.stdout)
        self.assertFalse((Path("/proc") / (self.dir / "listener").read_text()).exists())

    def test_timeout_spares_storage_taken_over_by_another_run(self):
        self.write("tests/actions_whole/run.py", """import os, pathlib, signal
store = pathlib.Path("test-store").resolve()
store.mkdir()
(store / "lock").write_text("another run")
(pathlib.Path(os.environ["BLOOD_SOURCE_SUITE"]) / "store").symlink_to(store)
os.kill(os.getppid(), signal.SIGALRM)
signal.alarm(60)
signal.pause()
""")
        self.write("tools/podman", "#!/bin/sh\ntouch removal\n")
        (self.dir / "tools/podman").chmod(0o755)
        r = self.check("external", BINARY=shutil.which("true"), EXTERNAL_SUITES="actions_whole", PATH=f"{self.dir}/tools:{os.environ['PATH']}")
        self.fails(r, "FAILED: scripts/check external")
        self.assertIn("actions_whole timed out", r.stdout)
        self.assertFalse((self.dir / "removal").exists())

    def test_only_these_may_be_skipped_and_only_in_our_own_image(self):
        r = self.suites({"runner": 77, "cli": 0, "board": 0}, BLOOD_SOURCE_CI_IMAGE="1")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("    runner: skipped in ", r.stdout)
        self.assertIn("3 suites, 1 skipped: runner, 0 failed\n", r.stdout)
        r = self.suites({"runner": 0, "cli": 77, "board": 0}, BLOOD_SOURCE_CI_IMAGE="1")
        self.fails(r, "FAILED: scripts/check external")
        self.assertIn("3 suites, 1 failed: cli\n", r.stdout)
        r = self.suites({"runner": 77, "cli": 0, "board": 0}, BLOOD_SOURCE_CI_IMAGE="")
        self.fails(r, "FAILED: scripts/check external")
        self.assertIn("3 suites, 1 failed: runner\n", r.stdout)

    def test_two_at_a_time_and_some_alone(self):
        r = self.suites({"board": 0, "crash": 0, "issues": 0, "git": 0, "cli": 0, "merges": 0, "forks": 0})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        beside = dict(re.findall(r"^(\w+) \| beside ?(.*)$", r.stdout, re.MULTILINE))
        self.assertEqual(len(beside), 7)
        for name in ("crash", "git", "merges"):
            self.assertEqual(beside[name], "")
        for name in ("board", "issues", "cli", "forks"):
            self.assertLessEqual(len(beside[name].split()), 1)
        self.assertIn("issues", beside["board"])

    def test_all_of_the_blood_tests_run_when_one_fails(self):
        r = self.run_it("scripts/check", "test", "asan", "tsan")
        self.fails(r, "FAILED: scripts/check test asan tsan")


class UbsanOnlyForC(Case):
    def test_since(self):
        def git(*words):
            r = self.run_it("git", "-c", "user.name=a", "-c", "user.email=a@localhost", *words)
            self.assertEqual(r.returncode, 0, r.stderr)

        def commit(name):
            self.write(name, "")
            git("add", ".")
            git("commit", "--quiet", "--message=a")

        git("init", "--quiet")
        self.write(".gitignore", "/build/\n")
        commit("a.c")
        self.fails(self.check("ubsan", UBSAN_SINCE="HEAD^1"), "cannot compare with HEAD^1")
        commit("a.blood")
        r = self.check("ubsan", UBSAN_SINCE="HEAD^1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("No C changed", r.stdout)
        # Then it runs, and there is nothing here to run.
        self.fails(self.check("ubsan"), "there are no Blood tests")
        for name in ("pkg/b.c", "pkg/deep/b.h"):
            commit(name)
            r = self.check("ubsan", UBSAN_SINCE="HEAD^1")
            self.fails(r, "there are no Blood tests")
            self.assertIn(f"C changed: {name}", r.stdout)


CACHE = """      - uses: actions/cache{which}@55cc8345863c7cc4c66a329aec7e433d2d1c52a9 # v6.1.0
        with:
          path: a
          key: a
"""
OTHER = """name: Other
on:
{on}
jobs:
  a:
    runs-on: {runner}
    strategy:
      matrix: &many
        n: [{n}]
    steps:
      - run: "true"
{steps}"""


class CiWorkflow(Case):
    """Each rule of scripts/lib/check_ci.py: the real workflows keep it, and a small change to them breaks it."""

    def setUp(self):
        super().setUp()
        for name in ("ci.yml", "main.yml"):
            self.write(f".github/workflows/{name}", (ROOT / ".github/workflows" / name).read_text(encoding="utf-8"))
        for suite in (ROOT / "tests").glob("*/run.py"):
            self.write(f"tests/{suite.parent.name}/run.py", "")
        for mjs in (ROOT / "tests/web").glob("*.mjs"):
            if '"node:test"' in mjs.read_text(encoding="utf-8"):
                self.write(f"tests/web/{mjs.name}", 'import { it } from "node:test";\n')

    def check_ci(self):
        return self.run_it("python3", "-I", "scripts/lib/check_ci.py", "--root", str(self.dir))

    def passes(self):
        r = self.check_ci()
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def broken(self, name, old, new, *reasons, count=1):
        """What the check says after a change to a workflow, which is then taken back."""
        path = self.dir / ".github/workflows" / name
        text = path.read_text(encoding="utf-8")
        with self.subTest(file=name, old=old, new=new):
            self.assertTrue(old in text, "the workflow has no such text any more")
            path.write_text(text.replace(old, new, count), encoding="utf-8")
            r = self.check_ci()
            for reason in reasons:
                self.fails(r, reason)
        path.write_text(text, encoding="utf-8")

    def other(self, n, on="  pull_request:", runner="ubuntu-24.04", steps=""):
        self.write(".github/workflows/other.yml", OTHER.format(on=on, runner=runner, n=", ".join("abcdefghijkl"[:n]), steps=steps))

    def test_the_real_workflows(self):
        self.assertIn("external suites and", self.passes())

    def test_unassigned_suite_fails(self):
        self.write("tests/mystery/run.py", "")
        self.fails(self.check_ci(), "external suite 'mystery' (tests/mystery/run.py) does not run on linux-x64")
        self.assertIn("'mystery' (tests/mystery/run.py) runs neither for a pull request nor on main, on linux-arm64", self.check_ci().stderr)

    def test_unassigned_web_file_fails(self):
        self.write("tests/web/mystery.mjs", 'import { it } from "node:test";\n')
        self.fails(self.check_ci(), "mystery.mjs")

    def test_unassigned_step_fails(self):
        check = self.dir / "scripts/check"
        check.write_text(check.read_text().replace('    "format ', '    "mystery     something new"\n    "format ', 1))
        self.fails(self.check_ci(), "step 'mystery' does not run on linux-x64")

    def test_names_that_do_not_exist(self):
        self.broken("ci.yml", "EXTERNAL_SUITES: git crash", "EXTERNAL_SUITES: git crahs", "unknown external suite 'crahs'")
        self.broken("ci.yml", "files: board.mjs", "files: baord.mjs", "unknown web test file 'baord.mjs'")

    def test_too_many_jobs_in_ci(self):
        self.broken("ci.yml", "          - half: 1\n", "          - half: 3\n            files: board.mjs\n          - half: 1\n", "ci.yml has 9 jobs. 8 are allowed")
        self.broken("main.yml", "    timeout-minutes: 25\n", "    timeout-minutes: 25\n    strategy:\n      matrix:\n        n: [1, 2, 3]\n", "main.yml has 5 jobs that run only on main")

    def test_too_many_jobs_on_a_pull_request(self):
        self.other(2)
        self.assertIn("10 jobs for a pull request", self.passes())
        # Those that only run when their files change count too: a pull request can change them all.
        for on in ("  pull_request:", "  pull_request:\n    paths:\n      - install.sh", "  push:", "  pull_request:\n    branches: [main]"):
            with self.subTest(on=on):
                self.other(3, on)
                self.fails(self.check_ci(), "a pull request can have 11 jobs")
        for on in ("  workflow_dispatch:", '  push:\n    tags: ["v*"]', '  push:\n    branches: ["bench/**"]', "  push:\n    branches: [main]\n    paths: [install.sh]"):
            with self.subTest(on=on):
                self.other(9, on)
                self.passes()
        # A matrix that another job uses again.
        self.other(2)
        with (self.dir / ".github/workflows/other.yml").open("a", encoding="utf-8") as f:
            f.write("  b:\n    runs-on: ubuntu-24.04\n    strategy:\n      matrix: *many\n    steps:\n      - run: echo\n")
        self.fails(self.check_ci(), "a pull request can have 12 jobs")

    def test_what_a_pull_request_has_to_run_on_x64(self):
        self.broken("ci.yml", "checks: external tsan ubsan", "checks: external ubsan", "step 'tsan' does not run on linux-x64 for a pull request")
        self.broken("ci.yml", "checks: external tsan ubsan", "checks: external tsan", "step 'ubsan' does not run on linux-x64 for a pull request")
        self.broken("ci.yml", "checks: check lint asan test", "checks: check lint test", "step 'asan' does not run on linux-x64 for a pull request")
        self.broken("ci.yml", "checks: check lint asan test", "checks: check lint asan", "step 'test' does not run on linux-x64 for a pull request")
        self.broken("ci.yml", "scripts/check parts format", "scripts/check parts", "step 'format' does not run on linux-x64")
        self.broken("ci.yml", "tests/smoke/run.py --container \"$EL9\" build/linux-x64", "echo build/linux-x64", "step 'smoke --container' does not run on linux-x64")
        self.broken("ci.yml", "git crash merges", "git merges", "external suite 'crash' (tests/crash/run.py) does not run on linux-x64 for a pull request")
        self.broken("ci.yml", "tasks.mjs people.mjs", "people.mjs", "web test file 'tasks.mjs' (tests/web/tasks.mjs) does not run for a pull request")

    def test_what_a_pull_request_has_to_run_on_arm64(self):
        for suite in ("httpd", "link", "oidc", "ops", "ssh", "store"):
            text = "httpd link oidc ops ssh store"
            self.broken("ci.yml", text, " ".join(s for s in text.split() if s != suite), f"external suite '{suite}' (tests/{suite}/run.py) does not run on linux-arm64 for a pull request")
        self.broken("ci.yml", "run: scripts/check test\n", "run: scripts/check vendor\n", "step 'test' does not run on linux-arm64 for a pull request")
        self.broken("ci.yml", "scripts/check binary smoke\n", "scripts/check binary\n", "step 'smoke' does not run on linux-arm64 for a pull request")
        self.broken("ci.yml", "scripts/check binary smoke\n", "scripts/check smoke\n", "step 'binary' does not run on linux-arm64 for a pull request")
        self.broken("ci.yml", "scripts/build --release\n", "true\n", "step 'build' does not run on linux-arm64 for a pull request")
        self.broken("ci.yml", "tests/smoke/run.py --container \"$EL9\" build/linux-arm64", "echo build/linux-arm64", "step 'smoke --container' does not run on linux-arm64")

    def test_what_runs_nowhere(self):
        self.broken("main.yml", "scripts/check asan tsan ubsan", "scripts/check asan ubsan", "step 'tsan' runs neither for a pull request nor on main, on linux-arm64")
        self.broken("main.yml", "scripts/check ubsan\n", "scripts/check asan\n", "step 'ubsan' runs neither for a pull request nor on main, on linux-x64")
        self.broken("main.yml", "hooks tasks", "tasks", "external suite 'hooks' (tests/hooks/run.py) runs neither for a pull request nor on main, on linux-arm64")
        self.broken("main.yml", "    branches: [main]", "    branches: [other]", "'hooks' (tests/hooks/run.py) runs neither for a pull request nor on main, on linux-arm64")
        self.broken("main.yml", "    branches: [main]", "    branches: [main]\n    paths: [server/**]", "'hooks' (tests/hooks/run.py) runs neither")

    def test_what_may_not_run_counts_for_nothing(self):
        nowhere = "external suite 'git' (tests/git/run.py) does not run on linux-x64"
        self.broken("ci.yml", "    name: Git, crashes", "    if: github.actor == 'ada'\n    name: Git, crashes", nowhere)
        self.broken("ci.yml", "    name: Git, crashes", "    continue-on-error: true\n    name: Git, crashes", nowhere)
        # Except for arm64 on a server that has no such machine, in exactly these words.
        arm64 = "vars.HAS_ARM64_RUNNER == 'true'"
        self.broken("ci.yml", arm64, "vars.OTHER == 'true'", "step 'test' does not run on linux-arm64")
        self.broken("ci.yml", "    name: Git, crashes", f"    if: github.server_url == 'https://github.com' || {arm64}\n    name: Git, crashes", nowhere)
        # Also when both architectures are rows of one matrix, in either order.
        name = ".github/workflows/ci.yml"
        text = (self.dir / name).read_text(encoding="utf-8")
        head, _, rest = text.partition("    name: Git, crashes")
        for rows in ("ubuntu-24.04-arm, ubuntu-24.04", "ubuntu-24.04, ubuntu-24.04-arm"):
            both = rest.replace("    runs-on: ubuntu-24.04\n", f"    strategy:\n      matrix:\n        on: [{rows}]\n    runs-on: ${{{{ matrix.on }}}}\n", 1)
            self.assertNotEqual(both, rest)
            self.write(name, f"{head}    if: github.server_url == 'https://github.com' || {arm64}\n    name: Git, crashes{both}")
            self.fails(self.check_ci(), nowhere)
        self.write(name, text)
        self.broken("ci.yml", "      - run: scripts/check test\n", "      - if: github.actor == 'ada'\n        run: scripts/check test\n", "step 'test' does not run on linux-arm64")
        self.broken("ci.yml", "  pull_request:\n", "  pull_request:\n    paths: [server/**]\n", nowhere, "ci.yml has to run for every pull request")
        self.broken("ci.yml", "  push:\n    branches: [main]\n", "", "for every push to main")

    def test_other_machines(self):
        reason = "is not one of the free"
        self.broken("ci.yml", "runs-on: ubuntu-24.04-arm", "runs-on: ubuntu-latest", f"'ubuntu-latest' {reason}")
        self.broken("main.yml", "runs-on: ubuntu-24.04-arm", "runs-on: ubuntu-24.04-arm-16-cores", reason)
        self.other(1, "  workflow_dispatch:", "macos-15")
        self.fails(self.check_ci(), f"runner 'macos-15' {reason}")
        self.other(2, "  workflow_dispatch:", "${{ matrix.n == 'a' && 'ubuntu-24.04-arm' || 'ubuntu-24.04' }}")
        self.passes()
        self.other(2, "  workflow_dispatch:", "${{ matrix.n == 'a' && 'ubuntu-24.04-arm' || 'ubuntu-26.04' }}")
        self.fails(self.check_ci(), f"runner 'ubuntu-26.04' {reason}")
        self.other(2, "  workflow_dispatch:", "${{ matrix.n }}")
        self.fails(self.check_ci(), reason)

    def test_caches_are_written_on_main_only(self):
        on_main = "github.event_name == 'push' && github.ref == 'refs/heads/main'"
        missed = "steps.objects.outputs.cache-hit != 'true'"
        save = "\n        uses: actions/cache/save"
        for name in ("ci.yml", "main.yml"):
            self.broken(name, f"if: {on_main} && {missed}{save}", f"if: {missed}{save}", "this cache can be written outside main")
        self.broken("ci.yml", f"if: {on_main} && {missed}{save}", f"if: {on_main} || {missed}{save}", "outside main")
        self.broken("ci.yml", f"if: {on_main} && {missed}{save}", f"if: {on_main.replace('==', '!=')} && {missed}{save}", "outside main")
        self.broken("ci.yml", "actions/cache/restore@", "actions/cache@", "actions/cache also writes")
        self.broken("ci.yml", "          package-manager-cache: false\n", "", "actions/setup-node may write a cache")
        self.broken("ci.yml", "          package-manager-cache: false\n", "          package-manager-cache: false\n          cache: npm\n", "actions/setup-node writes a cache")
        for which, fails in (("", True), ("/save", True), ("/restore", False)):
            self.other(1, "  workflow_dispatch:", steps=CACHE.format(which=which))
            self.assertEqual(self.check_ci().returncode != 0, fails, which)


GH = """#!/usr/bin/env python3
import json, pathlib, sys
here = pathlib.Path(__file__).parent
path = next(w for w in sys.argv if w.startswith("repos/")).removeprefix("repos/{owner}/{repo}/")
name, _, query = path.partition("?")
if name == "actions/runs":
    given = dict(q.split("=") for q in query.split("&"))
    runs = json.loads((here / "runs.json").read_text())
    assert given["branch"] == "main" and given["event"] == "push", given
    first = (int(given["page"]) - 1) * 100
    print(json.dumps({"workflow_runs": runs[first:first + 100]}))
elif name == "contents/.github/workflows":
    print(json.dumps([{"name": p.name, "path": f".github/workflows/{p.name}"} for p in sorted(here.glob("*.yml"))]))
else:
    print((here / pathlib.Path(name).name).read_text())
"""


class CommitGreen(Case):
    SHA = "a" * 64

    def setUp(self):
        super().setUp()
        self.write("gh/gh", GH)
        (self.dir / "gh/gh").chmod(0o755)
        for name in ("ci.yml", "main.yml"):
            shutil.copy(ROOT / ".github/workflows" / name, self.dir / "gh" / name)

    def run_of(self, name, conclusion="success", number=1, **more):
        return {"path": f".github/workflows/{name}", "run_number": number, "status": "completed", "conclusion": conclusion, "head_sha": self.SHA,
                "head_branch": "main", "event": "push", "html_url": f"https://example.org/{name}/{number}", **more}

    def ask(self, *runs, sha=SHA):
        self.write("gh/runs.json", json.dumps(runs))
        return self.run_it("scripts/check-commit-green", sha, PATH=f"{self.dir / 'gh'}:{os.environ['PATH']}")

    def test_green(self):
        r = self.ask(self.run_of("ci.yml"), self.run_of("main.yml"))
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        self.assertIn(f"{self.SHA} is green", r.stdout)

    def test_missing_running_or_red(self):
        ci = self.run_of("ci.yml")
        for runs, said in [
            ([], "MISSING  .github/workflows/ci.yml"),
            ([ci], "MISSING  .github/workflows/main.yml"),
            ([ci, self.run_of("main.yml", "failure")], "main.yml: failure"),
            ([ci, self.run_of("main.yml", "cancelled")], "main.yml: cancelled"),
            ([ci, self.run_of("main.yml", "skipped")], "main.yml: skipped"),
            ([ci, self.run_of("main.yml", None, status="in_progress")], "main.yml: in_progress"),
            ([ci, self.run_of("main.yml", None, status="queued")], "main.yml: queued"),
            # The newest one counts, wherever it is in the answer.
            ([ci, self.run_of("main.yml", "failure", 2), self.run_of("main.yml", "success", 1)], "main.yml: failure"),
            # Something else that this commit started.
            ([ci, self.run_of("main.yml", event="pull_request")], "MISSING"),
            ([ci, self.run_of("main.yml", head_branch="other")], "MISSING"),
            ([ci, self.run_of("main.yml", head_sha="b" * 64)], "MISSING"),
        ]:
            with self.subTest(runs=runs):
                r = self.ask(*runs)
                self.fails(r, "is not green")
                self.assertIn(said, r.stdout)

    def test_more_than_one_page(self):
        many = [self.run_of("ci.yml", number=n) for n in range(100)]
        self.assertEqual(self.ask(*many, self.run_of("main.yml")).returncode, 0)

    def test_one_that_looks_at_the_files(self):
        self.write("gh/install.yml", OTHER.format(on="  push:\n    branches: [main]\n    paths: [install.sh]", runner="ubuntu-24.04", n="a", steps=""))
        both = [self.run_of("ci.yml"), self.run_of("main.yml")]
        r = self.ask(*both)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("not run  .github/workflows/install.yml", r.stdout)
        self.assertEqual(self.ask(*both, self.run_of("install.yml")).returncode, 0)
        self.fails(self.ask(*both, self.run_of("install.yml", "failure")), "is not green")

    def test_what_cannot_be_answered(self):
        self.fails(self.ask(sha="905bd7b"), "the whole id")
        self.fails(self.ask(sha="main"), "the whole id")
        for name in ("ci.yml", "main.yml"):
            (self.dir / "gh" / name).unlink()
        self.fails(self.ask(), "no workflow")
        self.write("gh/gh", "#!/bin/sh\necho no such commit >&2\nexit 1\n")
        self.fails(self.ask(), "GitHub did not answer")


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
