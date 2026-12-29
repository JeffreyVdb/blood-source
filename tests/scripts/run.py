#!/usr/bin/env python3
"""Checks that the scripts fail when something is missing, instead of passing over it.

    tests/scripts/run.py [binary]      the binary is not used

Each test copies scripts/ into a small project of its own. Python's standard library only.
"""

import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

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
        self.write("tests/sample/run.py", "time.sleep(2)")
        self.fails(self.run_it(*check), "wait for an event")
        self.write("tests/sample/run.py", 'urlopen("https://downloads.example/test")')
        self.fails(self.run_it(*check), "fetch pinned inputs")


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


class Missing(Case):

    def test_blood_tests(self):
        for step in ("test", "asan", "ubsan", "tsan"):
            self.fails(self.check(step), "there are no Blood tests")

    def test_external_tests(self):
        self.write("tests/smoke/run.py", "")
        self.fails(self.check("external", BINARY=shutil.which("true")), "there are no external tests")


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

    def test_a_text_cannot_become_other_code(self):
        r = self.pack(english=text("a.b", "`${{alert(1)}} ’ \\\\ \\n {x}") + text("a.c", "\\\\’; ${{x}}"))
        self.assertEqual(r.returncode, 0, r.stderr)
        code = self.module("a")
        self.assertIn("`\\`\\${alert(1)} ’ \\\\ \n ${say(v.x)}`", code)
        self.assertIn("'\\\\’; ${x}'", code)


class Suites(Case):
    """scripts/check external: what runs beside what, and what it says."""

    def test_all_run_when_one_fails(self):
        for name, code in (("cli", 3), ("git", 1), ("issues", 0)):
            self.write(f"tests/{name}/run.py", f"raise SystemExit({code})")
        r = self.check("external", BINARY=shutil.which("true"), EXTERNAL_SUITES="cli git issues")
        self.fails(r, "FAILED: scripts/check external")
        self.assertIn("3 suites, 2 failed: cli git\n", r.stdout)
        self.assertIn("issues: ok", r.stdout)

    def test_timeout_keeps_output_and_ends_the_whole_suite(self):
        # Fire the alarm once the detached grandchild is there, however long Python took to start.
        self.write("tests/runner/run.py", """import os, pathlib, signal
watcher = os.getppid()
store = pathlib.Path("test-store").resolve()
store.mkdir()
suite = pathlib.Path(os.environ["BLOOD_SOURCE_SUITE"])
(suite / "store").symlink_to(store)
(store / "short").mkdir()
(suite / "runroot").symlink_to(store / "short")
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
        r = self.check("external", BINARY=shutil.which("true"), EXTERNAL_SUITES="runner", PATH=f"{self.dir}/tools:{os.environ['PATH']}")
        self.fails(r, "FAILED: scripts/check external")
        self.assertIn("--- tests/runner/run.py\nrunner | test_stuck\nrunner | runner timed out", r.stdout)
        for name in ("leader", "group", "grandchild"):
            self.assertFalse((Path("/proc") / (self.dir / name).read_text()).exists(), name)
        self.assertIn("1 suites, 1 failed: runner", r.stdout)
        store = self.dir / "test-store"
        self.assertEqual((self.dir / "removal").read_text().splitlines(),
                         [f"--root={store}/images", f"--runroot={store}/short", "rm", "--all", "--force", "--time=0"])

    def test_all_of_the_blood_tests_run_when_one_fails(self):
        r = self.run_it("scripts/check", "test", "asan", "tsan")
        self.fails(r, "FAILED: scripts/check test asan tsan")

    def test_local_check_routing_and_vm_gating(self):
        sys.path.insert(0, str(ROOT / "scripts/lib"))
        import check_local
        saved = {k: os.environ.pop(k) for k in ("CHECK_DATE", "CHECK_VM", "EXTERNAL_SUITES") if k in os.environ}
        try:
            # Only clearly non-VM paths may skip the disposable guest; clean main and code/script/test edits run it.
            self.assertFalse(check_local.needs_vm(["docs/CI.md", "web/src/App.tsx", "ui/blood.css", "locales/en-GB.po", "bench/README.md", "design/colors.json", "README.md"]))
            self.assertTrue(check_local.needs_vm([]))
            self.assertTrue(check_local.needs_vm(None))
            for path in (
                "install.sh", "server/src/worker/jobs.blood", "server/src/web/issues.blood",
                "pkg/csqlite/src/csqlite.blood", "scripts/build-helpers", "tests/accounts/run.py", "web/package-lock.json",
            ):
                self.assertTrue(check_local.needs_vm([path]), path)

            # Combined slot + VM memory budget never oversubscribes host RAM.
            self.assertEqual(check_local.memory_budget(16, 8), (1, 7, 1))
            self.assertEqual(check_local.memory_budget(24, 16), (1, 7, 1))
            self.assertEqual(check_local.memory_budget(31, 32), (2, 7, 1))
            self.assertEqual(check_local.memory_budget(36, 32), (2, 7, 2))
            self.assertEqual(check_local.memory_budget(48, 32), (3, 7, 2))

            need_web, targets, suites, need_blood = check_local.fast_targets(["server/src/worker/jobs.blood", "tests/lfs/full_disk.py"])
            self.assertFalse(need_web)
            self.assertTrue(need_blood)
            self.assertEqual(targets, ["server/src/worker"])
            self.assertEqual(suites, ["lfs", "worker"])

            # server/src/web maps to repos (not browser web), keeping need_web False.
            need_web, targets, suites, need_blood = check_local.fast_targets(["server/src/web/signin.blood", "pkg/http/src/http.blood"])
            self.assertFalse(need_web)
            self.assertTrue(need_blood)
            self.assertEqual(targets, ["pkg/http", "server/src/web"])
            self.assertEqual(suites, ["httpd", "repos"])

            # The server suite reads the embedded page and streams its JavaScript during shutdown.
            need_web, _, suites, _ = check_local.fast_targets(["server/src/cli/brief.blood"])
            self.assertEqual(suites, ["server"])
            self.assertTrue(need_web)

            self.assertEqual(check_local.parse_args(["--fast"]), (False, "fast", "auto"))
            self.assertEqual(check_local.parse_args(["--inside", "--vm"]), (True, "full", "on"))
            self.assertEqual(check_local.parse_args(["--no-vm"]), (False, "full", "off"))
        finally:
            os.environ.update(saved)
            sys.path.remove(str(ROOT / "scripts/lib"))

    def test_pack_web_preserves_mtime_and_packed_web_checks_content(self):
        self.write("THIRD-PARTY-NOTICES.md", "MIT\n")
        self.write("web/dist/index.html", "<!doctype html><title>x</title>\n")
        self.write("web/dist/assets/app.js", "console.log(1);\n")
        r1 = self.run_it("scripts/pack-web")
        self.assertEqual(r1.returncode, 0, r1.stderr)
        inc = self.dir / "server/generated/web.inc"
        stamp = self.dir / "build/web.packed"
        self.assertTrue(inc.is_file() and stamp.is_file())
        self.assertTrue(stamp.read_text(encoding="utf-8").startswith("packed "))
        os.utime(inc, (1_700_000_000, 1_700_000_000))
        r2 = self.run_it("scripts/pack-web")
        self.assertEqual(r2.returncode, 0, r2.stderr)
        self.assertIn("(unchanged)", r2.stdout)
        self.assertEqual(int(inc.stat().st_mtime), 1_700_000_000)

        # Fake blood + installer/helper scripts so scripts/build --packed-web stops right after the guard.
        version = re.search(r'toolchain:\s*"([^"]+)"', (self.dir / "workspace.blood").read_text())[1]
        home = self.dir / "home"
        blood = home / ".blood" / "toolchains" / f"v{version}" / "blood"
        blood.parent.mkdir(parents=True)
        blood.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        blood.chmod(0o755)
        for name in ("scripts/pack-helper", "scripts/pack-installer", "scripts/sysroot"):
            p = self.dir / name
            p.write_text("#!/bin/sh\necho /tmp\n", encoding="utf-8")
            p.chmod(0o755)

        def build_packed():
            return self.run_it("scripts/build", "--packed-web", HOME=str(home), BLOOD_SOURCE_CACHE=str(home / "cache"))

        # Valid packed content succeeds.
        self.assertEqual(build_packed().returncode, 0)

        # Stale asset edit (even with older mtime) is refused.
        asset = self.dir / "web/dist/assets/app.js"
        asset.write_text("console.log(2);\n", encoding="utf-8")
        os.utime(asset, (1_600_000_000, 1_600_000_000))
        self.fails(build_packed(), "not packed or is out of date")

        # Re-packing makes it valid again; editing THIRD-PARTY-NOTICES.md is refused.
        self.assertEqual(self.run_it("scripts/pack-web").returncode, 0)
        self.assertEqual(build_packed().returncode, 0)
        self.write("THIRD-PARTY-NOTICES.md", "MIT + Apache\n")
        self.fails(build_packed(), "not packed or is out of date")

        # Direct tampering with web.inc is refused.
        self.assertEqual(self.run_it("scripts/pack-web").returncode, 0)
        inc.write_text(inc.read_text(encoding="utf-8") + "\n/* tampered */\n", encoding="utf-8")
        self.fails(build_packed(), "not packed or is out of date")

        # Placeholder from --empty is always refused even when web/dist/index.html exists.
        self.assertEqual(self.run_it("scripts/pack-web", "--empty").returncode, 0)
        self.assertEqual(stamp.read_text(encoding="utf-8").strip(), "empty")
        self.fails(build_packed(), "not packed or is out of date")
        self.assertGreater(stamp.stat().st_mtime, 1_700_000_000)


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
            self.write(f".forgejo/workflows/{name}", (ROOT / ".forgejo/workflows" / name).read_text(encoding="utf-8"))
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
        path = self.dir / ".forgejo/workflows" / name
        text = path.read_text(encoding="utf-8")
        with self.subTest(file=name, old=old, new=new):
            self.assertTrue(old in text, "the workflow has no such text any more")
            path.write_text(text.replace(old, new, count), encoding="utf-8")
            r = self.check_ci()
            for reason in reasons:
                self.fails(r, reason)
        path.write_text(text, encoding="utf-8")

    def other(self, n, on="  pull_request:", runner="ubuntu-24.04", steps=""):
        self.write(".forgejo/workflows/other.yml", OTHER.format(on=on, runner=runner, n=", ".join("abcdefghijkl"[:n]), steps=steps))

    def test_the_real_workflows(self):
        self.assertIn("external suites and", self.passes())

    def test_no_workflow_on_the_mirror(self):
        self.write(".github/workflows/again.yaml", "on: push")
        self.fails(self.check_ci(), "GitHub is a mirror")

    def test_native_runner_required(self):
        self.broken("ci.yml", "vars.HAS_ARM64_RUNNER == 'true'", "true", "arm64 jobs need")

    def test_unassigned_suite_fails(self):
        self.write("tests/mystery/run.py", "")
        self.fails(self.check_ci(), "external suite 'mystery' (tests/mystery/run.py) does not run on linux-x64")
        self.assertIn("'mystery' (tests/mystery/run.py) runs neither for a pull request nor on main, on linux-arm64", self.check_ci().stderr)

    def test_unassigned_step_fails(self):
        check = self.dir / "scripts/check"
        check.write_text(check.read_text().replace('    "format ', '    "mystery     something new"\n    "format ', 1))
        self.fails(self.check_ci(), "step 'mystery' does not run on linux-x64")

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
        with (self.dir / ".forgejo/workflows/other.yml").open("a", encoding="utf-8") as f:
            f.write("  b:\n    runs-on: ubuntu-24.04\n    strategy:\n      matrix: *many\n    steps:\n      - run: echo\n")
        self.fails(self.check_ci(), "a pull request can have 12 jobs")

    def test_caches_are_written_on_main_only(self):
        on_main = "github.event_name == 'push' && github.ref == 'refs/heads/main'"
        missed = "steps.objects.outputs.cache-hit != 'true'"
        save = "\n        uses: actions/cache/save"
        self.broken("ci.yml", f"if: {on_main} && {missed}{save}", f"if: {missed}{save}", "this cache can be written outside main")
        for which, fails in (("", True), ("/save", True), ("/restore", False)):
            self.other(1, "  workflow_dispatch:", steps=CACHE.format(which=which))
            self.assertEqual(self.check_ci().returncode != 0, fails, which)


class CommitGreen(Case):
    SHA = "a" * 64

    def setUp(self):
        super().setUp()
        self.flows = {name: (ROOT / ".forgejo/workflows" / name).read_bytes() for name in ("ci.yml", "main.yml")}
        self.replies = {}
        self.runs = []
        test = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                request = urlsplit(self.path)
                path = request.path.removeprefix("/api/v1/repos/jeff/blood-source/")
                query = parse_qs(request.query)
                if self.headers.get("Authorization") != "token test":
                    self.send_error(401)
                    return
                if path == "actions/runs":
                    if query.get("branch") != ["main"]:
                        self.send_error(400)
                        return
                    # A small page forces the client to read more than one.
                    start = int(query["page"][0]) - 1
                    answer = {"total_count": len(test.runs), "workflow_runs": test.runs[start:start + 1]}
                elif path == "contents/.forgejo/workflows" and query.get("ref") == [test.SHA]:
                    answer = [{"name": name, "path": f".forgejo/workflows/{name}"} for name in test.flows]
                elif path.startswith("raw/.forgejo/workflows/") and query.get("ref") == [test.SHA]:
                    answer = test.flows.get(Path(path).name)
                else:
                    answer = test.replies.get(path)
                if answer is None:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.end_headers()
                self.wfile.write(answer if isinstance(answer, bytes) else json.dumps(answer).encode())

        server = HTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        thread = threading.Thread(target=server.serve_forever, args=(0.02,))
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        self.write("token", "test\n")
        self.env = dict(BLOOD_SOURCE_URL=f"http://127.0.0.1:{server.server_port}", BLOOD_SOURCE_TOKEN_FILE="token")

    def run_of(self, name, conclusion="success", number=1, **more):
        return {"path": f".forgejo/workflows/{name}@refs/heads/main", "workflow_id": name, "run_number": number, "id": number + 20,
                "run_attempt": 1, "status": "completed", "conclusion": conclusion, "head_sha": self.SHA,
                "head_branch": "main", "event": "push", "html_url": f"https://example.org/{name}/{number}", **more}

    def ask(self, *runs, sha=SHA, download=False):
        self.runs = runs
        options = ["--download", "linux-x64"] if download else []
        return self.run_it("scripts/check-commit-green", sha, *options, **self.env)

    def test_download_only_the_verified_program_from_the_green_run(self):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as archive:
            archive.writestr("blood-source", b"tested program")
            archive.writestr("SHA256SUMS", hashlib.sha256(b"tested program").hexdigest() + "  blood-source\n")
        artifact = {"name": "blood-source-linux-x64", "id": 30, "run_id": 21, "expired": False, "digest": "wrong"}
        self.replies["actions/runs/21/artifacts"] = [artifact]
        self.replies["actions/artifacts/30/zip"] = data.getvalue()
        ci = self.run_of("ci.yml")
        main = self.run_of("main.yml", number=2)
        self.fails(self.ask(ci, download=True), "is not green")
        self.fails(self.ask(ci, main, download=True), "digest mismatch")
        self.assertFalse((self.dir / "program").exists())
        artifact["digest"] = "sha256:" + hashlib.sha256(data.getvalue()).hexdigest()
        result = self.ask(ci, main, download=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.dir / "program/blood-source").read_bytes(), b"tested program")

    def test_failed_attempt_before_a_success(self):
        self.runs = [self.run_of("ci.yml", run_attempt=2)]
        self.replies["actions/runs/21/attempts/1"] = {"conclusion": "failure"}
        self.replies["actions/runs/21/attempts/1/jobs"] = {"total_count": 1, "jobs": [
            {"id": 44, "name": "Build", "conclusion": "failure", "url": "https://example.org/jobs/44"}]}
        self.replies["actions/jobs/44/logs"] = b"passed=8 failed=0\nerror: disk full\n"
        result = self.run_it("scripts/ci-failures", **self.env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Build  error: disk full", result.stdout)

    def test_green(self):
        r = self.ask(self.run_of("ci.yml"), self.run_of("main.yml"))
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        self.assertIn(f"{self.SHA} is green", r.stdout)

    def test_missing_running_or_red(self):
        ci = self.run_of("ci.yml")
        for runs, said in [
            ([], "MISSING  .forgejo/workflows/ci.yml"),
            ([ci], "MISSING  .forgejo/workflows/main.yml"),
            ([ci, self.run_of("main.yml", "failure")], "main.yml: failure"),
            ([ci, self.run_of("main.yml", "cancelled")], "main.yml: cancelled"),
            ([ci, self.run_of("main.yml", "skipped")], "main.yml: skipped"),
            ([ci, self.run_of("main.yml", None, status="in_progress")], "main.yml: in_progress"),
            ([ci, self.run_of("main.yml", None, status="queued")], "main.yml: queued"),
            # The newest one counts, wherever it is in the answer.
            ([ci, self.run_of("main.yml", "failure", 2), self.run_of("main.yml", "success", 1)], "main.yml: failure"),
            # Something else that this commit started.
            ([ci, self.run_of("main.yml", path=".forgejo/workflows/main.yml@refs/tags/main")], "MISSING"),
            ([ci, self.run_of("main.yml", event="pull_request")], "MISSING"),
            ([ci, self.run_of("main.yml", head_branch="other")], "MISSING"),
            ([ci, self.run_of("main.yml", head_sha="b" * 64)], "MISSING"),
        ]:
            with self.subTest(runs=runs):
                r = self.ask(*runs)
                self.fails(r, "is not green")
                self.assertIn(said, r.stdout)

    def test_one_that_looks_at_the_files(self):
        self.flows["install.yml"] = (ROOT / ".forgejo/workflows/install.yml").read_bytes()
        both = [self.run_of("ci.yml"), self.run_of("main.yml")]
        r = self.ask(*both)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("not run  .forgejo/workflows/install.yml", r.stdout)
        self.assertEqual(self.ask(*both, self.run_of("install.yml")).returncode, 0)
        self.fails(self.ask(*both, self.run_of("install.yml", "failure")), "is not green")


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
        text = (ROOT / ".forgejo/workflows/release.yml").read_text(encoding="utf-8")
        step = re.search(r"- name: The container\n +run: \|\n((?: {10}.*\n)+)", text)[1]
        self.write("dist/x-linux-x64-container.tar.gz", "")
        self.write("tools/podman", '#!/bin/sh\n[ "$1" != logs ] || echo url=http://localhost:3000/setup#X\n')
        self.write("tools/sleep", "#!/bin/sh\n")
        for answers in (True, False):
            self.write("tools/curl", "#!/bin/sh\nexit " + ("0" if answers else "7") + "\n")
            for tool in (self.dir / "tools").iterdir():
                tool.chmod(0o755)
            # As the runner calls it for "shell: bash".
            r = self.run_it("bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", step, PATH=f"{self.dir}/tools:{os.environ['PATH']}", TARGET="linux-x64")
            self.assertEqual(r.returncode == 0, answers, r.stdout + r.stderr)


class TrimObjects(Case):
    def test_caps_k2_objects_and_keeps_receipts(self):
        version = re.search(r'toolchain:\s*"([^"]+)"', (self.dir / "workspace.blood").read_text())[1]
        home = self.dir / "home"
        blood = home / ".blood" / "toolchains" / f"v{version}" / "blood"
        blood.parent.mkdir(parents=True)
        blood.write_text('#!/bin/sh\necho "$@" >> "$HOME/blood.log"\n', encoding="utf-8")
        blood.chmod(0o755)

        k2 = self.dir / "build" / "db" / "asan" / "k2-objects"
        rcpt = k2 / "object_receipt" / "keep.k2r"
        rcpt.parent.mkdir(parents=True)
        rcpt.write_bytes(b"receipt")
        import time

        now = time.time()
        expired = k2 / "expired.v5"
        old_big = k2 / "old.v5"
        new_big = k2 / "new.v5"
        for p, size, mtime in (
            (expired, 1024, now - 8 * 86400),
            (old_big, 90 * 1024 * 1024, now - 100),
            (new_big, 90 * 1024 * 1024, now - 10),
        ):
            with p.open("wb") as f:
                f.truncate(size)
            os.utime(p, (mtime, mtime))

        # Refuses to run outside CI.
        self.fails(self.run_it("scripts/trim-objects", HOME=str(home)), "only for CI")

        r = self.run_it("scripts/trim-objects", CI="true", HOME=str(home), BLOOD_TRIM_MAX_GB="2")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("cache prune --max-gb 2", (home / "blood.log").read_text())
        self.assertFalse(expired.exists())
        self.assertFalse(old_big.exists())
        self.assertTrue(new_big.exists())
        self.assertTrue(rcpt.exists())


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
