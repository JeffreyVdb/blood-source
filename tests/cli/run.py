#!/usr/bin/env python3
"""Runs the real blood-source binary and checks its command line from outside.

    tests/cli/run.py [binary]      build/blood-source when no binary is named

Python's standard library only. Nothing outside a temporary directory is written.
"""

import hashlib
import http.server
import json
import os
import platform
import pty
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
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
    "update": [],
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



class UpdateAndInstall(Case):
    """End-to-end checks of `blood-source update`, `install.sh --binary`, and server bootstrap endpoints."""

    def env(self):
        return {
            "PATH": os.environ["PATH"],
            "HOME": str(self.dir),
            "LC_ALL": "C.UTF-8",
            "TMPDIR": str(self.dir),
        }

    def target_name(self):
        return {"x86_64": "linux-x64", "aarch64": "linux-arm64"}[platform.machine()]

    def patched_copy(self, name, new_version=None, flip_arch=False):
        data = bytearray(BINARY.read_bytes())
        current = json.loads(self.fine("version", "--json"))["version"]
        if new_version is not None:
            assert len(new_version) == len(current)
            data = bytearray(bytes(data).replace(current.encode(), new_version.encode()))
        if flip_arch:
            other_machine = {"linux-x64": 183, "linux-arm64": 62}[self.target_name()]
            data[18:20] = other_machine.to_bytes(2, "little")
        out = self.dir / name
        out.write_bytes(data)
        out.chmod(0o755)
        return out

    def make_signed_release(self, name, binary, version, key_path, namespace="blood-source-release"):
        target = self.target_name()
        rel_dir = self.dir / name
        rel_dir.mkdir()
        subprocess.run([str(ROOT / "scripts" / "pack-release"), str(binary), target, str(rel_dir)],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        packed = next(rel_dir.glob("*.tar.gz"))
        wanted = f"blood-source-{version}-{target}"
        if packed.name != f"{wanted}.tar.gz":
            with tempfile.TemporaryDirectory(dir=self.dir) as work:
                subprocess.run(["tar", "xzf", str(packed), "-C", work], check=True)
                packed.unlink()
                next(Path(work).iterdir()).rename(Path(work) / wanted)
                subprocess.run(["tar", "czf", str(rel_dir / f"{wanted}.tar.gz"), "-C", work, wanted], check=True)
        archive = f"{wanted}.tar.gz"
        digest = hashlib.sha256((rel_dir / archive).read_bytes()).hexdigest()
        (rel_dir / "SHA256SUMS").write_text(f"{digest}  {archive}\n", encoding="utf-8")
        subprocess.run(["ssh-keygen", "-Y", "sign", "-f", str(key_path), "-n", namespace, str(rel_dir / "SHA256SUMS")],
                       check=True, capture_output=True)
        return rel_dir, archive

    def make_keys(self):
        good = self.dir / "release_key"
        wrong = self.dir / "wrong_key"
        for p in (good, wrong):
            subprocess.run(["ssh-keygen", "-q", "-N", "", "-t", "ed25519", "-C", p.name, "-f", str(p)], check=True)
        return good, Path(f"{good}.pub"), wrong, Path(f"{wrong}.pub")

    def test_update_from_signed_release_and_tamper_refusals(self):
        key, pub, wrong_key, wrong_pub = self.make_keys()
        current = json.loads(self.fine("version", "--json"))["version"]
        newer = "9" + current[1:]
        older = "".join("0" if c.isdigit() else c for c in current)
        new_bin = self.patched_copy("new-bin", new_version=newer)
        old_bin = self.patched_copy("old-bin", new_version=older)
        bad_arch_bin = self.patched_copy("bad-arch-bin", new_version=newer, flip_arch=True)
        self.assertEqual(json.loads(subprocess.run([str(new_bin), "version", "--json"], check=True, capture_output=True, text=True).stdout)["version"], newer)

        good_rel, archive = self.make_signed_release("rel-new", new_bin, newer, key)
        same_rel, _ = self.make_signed_release("rel-same", BINARY, current, key)
        old_rel, _ = self.make_signed_release("rel-old", old_bin, older, key)
        wrong_ns_rel, _ = self.make_signed_release("rel-ns", new_bin, newer, key, namespace="wrong-purpose")
        wrong_arch_rel, _ = self.make_signed_release("rel-arch", bad_arch_bin, newer, key)

        # --check reports available update in JSON without changing anything.
        check = self.run_it("update", "--check", "--json", "--from", str(good_rel), "--test-key", str(pub), env=self.env())
        self.assertEqual(check.returncode, 0, check.stderr)
        info = json.loads(check.stdout)
        self.assertEqual((info["current_version"], info["available_version"], info["update_available"]), (current, newer, True))

        # Copy target executable to update in place.
        installed = self.dir / "installed-blood-source"
        shutil.copy2(BINARY, installed)
        orig_sha = hashlib.sha256(installed.read_bytes()).hexdigest()

        # Tamper and security refusals must fail and leave the installed binary untouched.
        tampered_sums = self.dir / "rel-tampered-sums"
        shutil.copytree(good_rel, tampered_sums)
        raw_sums = (tampered_sums / "SHA256SUMS").read_text(encoding="utf-8")
        (tampered_sums / "SHA256SUMS").write_text(("1" if raw_sums[0] == "0" else "0") + raw_sums[1:], encoding="utf-8")

        corrupt_archive = self.dir / "rel-corrupt-archive"
        shutil.copytree(good_rel, corrupt_archive)
        arch_bytes = bytearray((corrupt_archive / archive).read_bytes())
        arch_bytes[len(arch_bytes) // 2] ^= 0xff
        (corrupt_archive / archive).write_bytes(arch_bytes)

        for label, rel, test_pub in [
            ("wrong key", good_rel, wrong_pub),
            ("wrong namespace", wrong_ns_rel, pub),
            ("tampered sums", tampered_sums, pub),
            ("corrupt archive", corrupt_archive, pub),
            ("wrong elf arch", wrong_arch_rel, pub),
            ("unrequested downgrade", old_rel, pub),
        ]:
            with self.subTest(case=label):
                r = self.run_it("update", "--yes", "--from", str(rel), "--test-key", str(test_pub), "--target-path", str(installed), env=self.env())
                self.assertNotEqual(r.returncode, 0, f"{label} unexpectedly succeeded: {r.stdout}")
                self.assertEqual(hashlib.sha256(installed.read_bytes()).hexdigest(), orig_sha)

        # Valid update atomically replaces the target binary.
        up = self.run_it("update", "--yes", "--json", "--from", str(good_rel), "--test-key", str(pub), "--target-path", str(installed), env=self.env())
        self.assertEqual(up.returncode, 0, up.stderr)
        up_json = json.loads(up.stdout)
        self.assertTrue(up_json["updated"])
        self.assertEqual(up_json["version"], newer)
        self.assertEqual(json.loads(subprocess.run([str(installed), "version", "--json"], check=True, capture_output=True, text=True).stdout)["version"], newer)

        # Same version is a no-op unless --force is passed.
        noop = self.run_it("update", "--yes", "--json", "--from", str(same_rel), "--test-key", str(pub), "--target-path", str(installed), env=self.env())
        self.assertEqual(noop.returncode, 0, noop.stderr)
        self.assertFalse(json.loads(noop.stdout)["updated"])

        forced = self.run_it("update", "--yes", "--force", "--json", "--from", str(same_rel), "--test-key", str(pub), "--target-path", str(installed), env=self.env())
        self.assertEqual(forced.returncode, 0, forced.stderr)
        self.assertTrue(json.loads(forced.stdout)["updated"])
        self.assertEqual(json.loads(subprocess.run([str(installed), "version", "--json"], check=True, capture_output=True, text=True).stdout)["version"], current)

        # Explicit --version allows downgrade cleanly.
        down = self.run_it("update", "--yes", "--version", older, "--from", str(old_rel), "--test-key", str(pub), "--target-path", str(installed), env=self.env())
        self.assertEqual(down.returncode, 0, down.stderr)
        self.assertEqual(json.loads(subprocess.run([str(installed), "version", "--json"], check=True, capture_output=True, text=True).stdout)["version"], older)

        # install.sh --binary installs and uninstalls cleanly without root.
        bin_dir = self.dir / "user-bin"
        inst = subprocess.run(
            ["bash", str(ROOT / "install.sh"), "--binary", "--dir", str(bin_dir), "--from", str(good_rel), "--test-key", str(pub)],
            env=self.env(), stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(inst.returncode, 0, inst.stderr + inst.stdout)
        self.assertEqual(json.loads(subprocess.run([str(bin_dir / "blood-source"), "version", "--json"], check=True, capture_output=True, text=True).stdout)["version"], newer)
        uninst = subprocess.run(
            ["bash", str(ROOT / "install.sh"), "--binary", "--dir", str(bin_dir), "--uninstall"],
            env=self.env(), stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(uninst.returncode, 0, uninst.stderr + uninst.stdout)
        self.assertFalse((bin_dir / "blood-source").exists())

    def test_update_over_http_redirects_and_mid_download_kill(self):
        key, pub, _, _ = self.make_keys()
        current = json.loads(self.fine("version", "--json"))["version"]
        newer = "9" + current[1:]
        new_bin = self.patched_copy("new-http-bin", new_version=newer)
        rel_dir, archive = self.make_signed_release("rel-http", new_bin, newer, key)
        sums_bytes = (rel_dir / "SHA256SUMS").read_bytes()
        sig_bytes = (rel_dir / "SHA256SUMS.sig").read_bytes()
        arch_bytes = (rel_dir / archive).read_bytes()

        stall = threading.Event()
        stalled = threading.Event()

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_HEAD(self):
                if self.path == "/releases/latest":
                    self.send_response(302)
                    self.send_header("Location", f"/releases/tag/v{newer}")
                    self.end_headers()
                elif self.path == f"/releases/tag/v{newer}":
                    self.send_response(200)
                    self.end_headers()
                else:
                    self.send_response(404)
                    self.end_headers()

            def do_GET(self):
                if self.path == f"/releases/download/v{newer}/SHA256SUMS":
                    self.send_response(302)
                    self.send_header("Location", "/cdn/SHA256SUMS")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                elif self.path == "/cdn/SHA256SUMS":
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(sums_bytes)))
                    self.end_headers()
                    self.wfile.write(sums_bytes)
                elif self.path == f"/releases/download/v{newer}/SHA256SUMS.sig":
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(sig_bytes)))
                    self.end_headers()
                    self.wfile.write(sig_bytes)
                elif self.path == f"/releases/download/v{newer}/{archive}":
                    self.send_response(302)
                    self.send_header("Location", f"/cdn/{archive}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                elif self.path == f"/cdn/{archive}":
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(arch_bytes)))
                    self.end_headers()
                    if stall.is_set():
                        self.wfile.write(arch_bytes[:65536])
                        self.wfile.flush()
                        stalled.set()
                        stall.wait(30)
                        return
                    self.wfile.write(arch_bytes)
                else:
                    self.send_response(404)
                    self.send_header("Content-Length", "0")
                    self.end_headers()

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.shutdown)
        self.addCleanup(server.server_close)

        installed = self.dir / "http-installed"
        shutil.copy2(BINARY, installed)
        orig_sha = hashlib.sha256(installed.read_bytes()).hexdigest()

        # Killing blood-source update mid-download must leave the installed binary untouched.
        stall.set()
        proc = subprocess.Popen(
            [str(BINARY), "update", "--yes", "--test-source", f"http://127.0.0.1:{port}", "--test-key", str(pub), "--target-path", str(installed)],
            cwd=self.dir, env=self.env(), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        try:
            reached = stalled.wait(20)
            if not reached:
                proc.kill()
                out, err = proc.communicate(timeout=5)
                self.fail(f"download did not reach stalled handler (rc={proc.returncode}): {out.decode()} {err.decode()}")
            proc.send_signal(signal.SIGKILL)
            proc.wait(timeout=10)
        finally:
            stall.clear()
        self.assertEqual(hashlib.sha256(installed.read_bytes()).hexdigest(), orig_sha)
        self.assertEqual(json.loads(subprocess.run([str(installed), "version", "--json"], check=True, capture_output=True, text=True).stdout)["version"], current)

        # Uninterrupted HTTP redirect download updates the binary cleanly.
        up = self.run_it("update", "--yes", "--test-source", f"http://127.0.0.1:{port}", "--test-key", str(pub), "--target-path", str(installed), env=self.env())
        self.assertEqual(up.returncode, 0, up.stderr)
        self.assertEqual(json.loads(subprocess.run([str(installed), "version", "--json"], check=True, capture_output=True, text=True).stdout)["version"], newer)

    def test_server_bootstrap_install_sh_and_from_server(self):
        data = self.dir / "server-data"
        log_path = self.dir / "server.log"
        env = {**self.env(), "BLOOD_SOURCE_DATA": str(data), "BLOOD_SOURCE_HTTP_LISTEN": "127.0.0.1:0"}
        with log_path.open("wb") as log:
            srv = subprocess.Popen([str(BINARY), "serve"], cwd=self.dir, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log)

        def stop_server():
            if srv.poll() is None:
                srv.terminate()
                try:
                    srv.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    srv.kill()
                    srv.wait(timeout=5)

        self.addCleanup(stop_server)

        address, limit = None, time.monotonic() + 30
        while not address:
            self.assertIsNone(srv.poll(), f"server exited early:\n{log_path.read_text(encoding='utf-8', errors='replace')}")
            self.assertLess(time.monotonic(), limit, f"server did not listen:\n{log_path.read_text(encoding='utf-8', errors='replace')}")
            found = re.search(r"127\.0\.0\.1:([1-9][0-9]*)", log_path.read_text(encoding="utf-8", errors="replace"))
            address = found and found.group(0)
            time.sleep(0.05)

        base = f"http://{address}"
        # 1. Server serves install.sh byte-for-byte matching repository install.sh.
        with urllib.request.urlopen(f"{base}/api/blood-source/v1/runner/install.sh", timeout=10) as resp:
            served_script = resp.read()
        self.assertEqual(served_script, (ROOT / "install.sh").read_bytes())
        fetched_script = self.dir / "fetched-install.sh"
        fetched_script.write_bytes(served_script)

        # 2. Generate a real runner registration code.
        code_proc = subprocess.run(
            [str(BINARY), "--data", str(data), "admin", "runner", "code"],
            cwd=self.dir, env=self.env(), stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20,
        )
        self.assertEqual(code_proc.returncode, 0, code_proc.stderr)
        code = code_proc.stdout.strip().splitlines()[-1].strip()
        self.assertTrue(code.startswith("bs_code_"), code)

        # 3. `blood-source update --check`, `--version` mismatch refusal, and `--force --from-server` work and do NOT consume the code.
        check = self.run_it("update", "--check", "--json", "--from-server", base, "--code", code, env=self.env())
        self.assertEqual(check.returncode, 0, check.stderr)
        check_json = json.loads(check.stdout)
        self.assertEqual(check_json["target"], self.target_name())
        mismatch = self.run_it("update", "--check", "--from-server", base, "--code", code, "--version", "9.9.9", env=self.env())
        self.assertNotEqual(mismatch.returncode, 0, mismatch.stdout)
        self.assertIn("9.9.9", mismatch.stderr)

        installed = self.dir / "from-server-bin"
        shutil.copy2(BINARY, installed)
        up = self.run_it("update", "--yes", "--force", "--json", "--from-server", base, "--code", code, "--target-path", str(installed), env=self.env())
        self.assertEqual(up.returncode, 0, up.stderr)
        self.assertTrue(json.loads(up.stdout)["updated"])
        self.assertEqual(hashlib.sha256(installed.read_bytes()).hexdigest(), hashlib.sha256(BINARY.read_bytes()).hexdigest())

        # 4. The same unconsumed code still works with `install.sh --binary --from-server` (fetched from the server itself!).
        bin_dir = self.dir / "server-fetched-bin"
        inst = subprocess.run(
            ["bash", str(fetched_script), "--binary", "--dir", str(bin_dir), "--server", base, "--from-server", "--code", code],
            env=self.env(), stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(inst.returncode, 0, inst.stderr + inst.stdout)
        self.assertEqual(hashlib.sha256((bin_dir / "blood-source").read_bytes()).hexdigest(), hashlib.sha256(BINARY.read_bytes()).hexdigest())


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
