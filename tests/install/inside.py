"""The part of tests/install that runs as root inside a system: inside.py GROUP RELEASES

It installs, breaks and removes Blood Source on the machine it runs on. Only run it in a disposable guest or on a machine of GitHub. Never run it on a machine that you need.
"""

import json
import os
import pwd
import random
import re
import shutil
import signal
import subprocess
import sys
import time
import traceback
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
RELEASES = Path(sys.argv[2]) if len(sys.argv) > 2 else None
# The versions in the two signed archives.
VERSION = json.loads((RELEASES / "versions.json").read_text()) if RELEASES else {}
INSTALL = RELEASES / "install.sh" if RELEASES else None
PROGRAM = Path("/usr/bin/blood-source")
DATA = Path("/var/lib/blood-source")
BACKUPS = Path("/var/backups/blood-source")
CONFIG = Path("/etc/blood-source/config.toml")
OWN = Path("/usr/lib/blood-source")
UNIT = Path("/usr/lib/systemd/system/blood-source.service")
WORKER = "blood-source-worker"
WORKER_UNIT = UNIT.with_name(WORKER + ".service")
WEB = "http://127.0.0.1:3000"
WORK = Path("/tmp/install-test")
CLIENT = {
    "PATH": os.environ["PATH"], "HOME": str(WORK), "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C.UTF-8",
    "GIT_AUTHOR_NAME": "Ada", "GIT_AUTHOR_EMAIL": "ada@example.org", "GIT_COMMITTER_NAME": "Ada", "GIT_COMMITTER_EMAIL": "ada@example.org",
}


def run(*words, ok=True, **more):
    """Runs a program. `ok=None` takes any exit code. Answers the result, with both outputs together."""
    r = subprocess.run([str(w) for w in words], stdin=None if "input" in more else subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       encoding="utf-8", errors="replace", timeout=300, **more)
    assert ok is None or (r.returncode == 0) == ok, f"{words} ended with {r.returncode}:\n{r.stdout[-4000:]}"
    return r


def words(release, *more):
    # The old version has a script of its own, which knows of one service only.
    script = RELEASES / "install-old.sh" if release == "old" else INSTALL
    return ["bash", str(script), "--from", str(RELEASES / release), "--test-key", str(RELEASES / "key.pub"), *more]


def install(release="new", *more, ok=True):
    return run(*words(release, *more), ok=ok).stdout


def owner(*command, **more):
    return run("runuser", "-u", "blood-source", "--", *command, cwd="/", **more)


def served(path="/readyz", token=None, body=None, origin=None):
    """Status and text of an answer, or None if nobody answers."""
    request = urllib.request.Request(WEB + path, data=None if body is None else json.dumps(body).encode())
    if origin:
        request.add_header("Origin", origin)
    if token:
        request.add_header("Authorization", "token " + token)
    try:
        with urllib.request.urlopen(request, timeout=10) as answer:
            return answer.status, answer.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()
    except OSError:
        return None, ""


def unit(name, of="blood-source"):
    return run("systemctl", "show", "-p", name, "--value", of).stdout.strip()


def states(what="is-active"):
    """Of the server and the worker."""
    return [run("systemctl", what, name, ok=None).stdout.strip().splitlines()[-1] for name in ("blood-source", WORKER)]


def the_worker_is_locked_in(data=DATA, first=False, repositories=False):
    """It reads the repositories, writes into work, and sees nothing else of the data. Not only what was there when it
    started: what appears later is out of its reach as well. `first` says that no other worker ran here before it."""
    wait_until(lambda: states()[1] == "active" and unit("MainPID", WORKER) != "0")
    if first:
        assert unit("NRestarts", WORKER) == "0" and run("journalctl", "-u", WORKER, "--no-pager", "-o", "cat").stdout.count(" ready ") == 1
    # Root is not stopped by the mode of a file, so this asks as the user of the service.
    user = pwd.getpwnam("blood-source").pw_uid
    inside = ("nsenter", "--target", unit("MainPID", WORKER), "--mount", "--setuid", user, "--setgid", user, "--")
    late = [data / name for name in ("blood-source.db-late", "late-key", "snapshots/late")]
    owner("mkdir", "-p", data / "snapshots", data / "repositories/zz")
    for path in late:
        owner("touch", path)
    try:
        assert run(*inside, "ls", "-A", data).stdout.split() == ["repositories", "work"]
        for path in (data / "blood-source.db", data / "secret-key", data / "control.sock", *late):
            assert path.exists(), path
            run(*inside, "stat", path, ok=False)
        run(*inside, "ls", data / "repositories/zz")
        run(*inside, "touch", data / "work/x")
        run(*inside, "rm", data / "work/x")
        for path in (data / "x", data / "repositories/x", data / "repositories/zz/x", *(r / "x" for r in data.glob("repositories/*/*.git"))):
            run(*inside, "touch", path, ok=False)
        # It finds the packs through links in its jobs. Those lead to what it can only read, and a second name for a file there
        # is refused as well.
        packs = list(data.glob("repositories/*/*.git/objects/pack/*.pack"))
        assert packs or not repositories, "there is nothing to try it with"
        for pack in packs:
            link = data / "work/x"
            run(*inside, "ln", "-s", pack, link)
            run(*inside, "head", "-c", "4", link)
            for attempt in (("dd", "if=/dev/null", f"of={link}", "conv=notrunc"), ("chmod", "u+w", link), ("touch", link), ("ln", pack, data / "work/y"), ("rm", pack)):
                said = run(*inside, "env", "LC_ALL=C", *attempt, ok=False)
                assert any(why in said.stdout for why in ("Read-only file system", "cross-device link", "Permission denied")), (attempt, said)
            run(*inside, "rm", link)
    finally:
        for path in late:
            path.unlink()
        (data / "repositories/zz").rmdir()


def is_new():
    return PROGRAM.read_bytes() == (RELEASES / "new.bin").read_bytes()


# --- People and their repositories ---


class World:
    """An account with repositories, and what was acknowledged to somebody who pushes to them."""

    def __init__(self):
        self.tokens, self.acknowledged, self.open, self.count = {}, {}, {}, 0
        for name in ("ada", "bob"):
            admin("person", "create", name, *(["--admin"] if name == "ada" else []), "--email", f"{name}@example.org", "--password-stdin", input="a good long password")
            self.tokens[name] = admin("token", "create", name, "--name", "t", "--scopes", "all").strip().splitlines()[-1]
        for name, private in (("engine", True), ("notes", True), ("site", False)):
            status, text = served("/api/v1/user/repos", self.tokens["ada"], {"name": name, "private": private})
            assert status == 201, (status, text)
        shutil.rmtree(WORK / "clone", ignore_errors=True)
        self.git("init", "-q", "-b", "main", WORK / "clone", cwd="/")
        (WORK / "clone" / "file").write_bytes(random.Random(1).randbytes(200_000))
        self.git("add", ".")
        self.git("commit", "-q", "-m", "First")
        for name in ("engine", "notes", "site"):
            assert self.push(name)
        self.about = self.look()

    def git(self, *command, cwd=None, ok=True):
        return run("git", *command, cwd=cwd or WORK / "clone", env=CLIENT, ok=ok)

    def url(self, name, who="ada"):
        return f"http://x:{self.tokens[who]}@127.0.0.1:3000/ada/{name}"

    def push(self, name, timeout=300):
        """Pushes a new commit. True if Git was told that it worked; otherwise nobody knows."""
        self.count += 1
        ref = f"refs/heads/{'main' if name not in self.acknowledged else f'b{self.count % 5}'}"
        tree = self.git("write-tree").stdout.strip()
        new = self.git("commit-tree", "-p", "HEAD", "-m", f"Commit {self.count}", tree).stdout.strip()
        # All of them count, not only the last: one can have arrived and lost its answer, and the next
        # ones found nobody.
        self.open.setdefault((name, ref), []).append(new)
        # A stuck push can leave remote-http and send-pack waiting for one another.
        command = ["git", "push", "-q", "--force", self.url(name), f"{new}:{ref}"]
        with subprocess.Popen(command, cwd=WORK / "clone", env=CLIENT, start_new_session=True,
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as client:
            try:
                if client.wait(timeout) != 0:
                    return False
            except subprocess.TimeoutExpired:
                os.killpg(client.pid, signal.SIGKILL)
                raise AssertionError(f"push to {name} did not finish in {timeout} seconds") from None
        self.acknowledged.setdefault(name, {})[ref] = new
        del self.open[name, ref]
        return True

    def look(self):
        """What people see of accounts and repositories, without what changes with every push."""
        seen = {}
        for path in ("/api/v1/users/ada", "/api/v1/users/bob", "/api/v1/repos/ada/engine", "/api/v1/repos/ada/notes", "/api/v1/repos/ada/site"):
            for who in ("ada", "bob", None):
                status, text = served(path, self.tokens.get(who))
                answer = json.loads(text) if status == 200 else {}
                kept = ("id", "login", "email", "is_admin", "created", "full_name", "private", "default_branch", "object_format_name", "created_at", "clone_url", "permissions")
                seen[path, who] = (status, {k: answer[k] for k in kept if k in answer})
        assert seen["/api/v1/repos/ada/engine", None][0] == seen["/api/v1/repos/ada/engine", "bob"][0] == 404, "a private repository is not private"
        assert seen["/api/v1/repos/ada/site", None][0] == 200
        return seen

    def check(self):
        """Everything that was acknowledged is there, and nothing is damaged."""
        now = self.look()
        assert now == self.about, [(k, now[k], self.about[k]) for k in now if now[k] != self.about[k]]
        said = owner(PROGRAM, "doctor", "--full", ok=None)
        assert said.returncode == 0 and "PROBLEM" not in said.stdout, said.stdout
        # The directories are not named after the repositories. The first commit on main tells which is which.
        places = {owner("git", "-C", p, "rev-parse", "refs/heads/main").stdout.strip(): p for p in (DATA / "repositories").glob("*/*.git")}
        for name, refs in self.acknowledged.items():
            place = places[refs["refs/heads/main"]]
            owner("git", "-C", place, "fsck", "--full", "--no-dangling")
            there = dict(reversed(line.split()) for line in owner("git", "-C", place, "for-each-ref", "--format=%(objectname) %(refname)", "refs/heads").stdout.splitlines())
            for ref, new in refs.items():
                assert there.get(ref) in (new, *self.open.get((name, ref), [])), f"{ref} of {name} is {there.get(ref)}, and {new} was acknowledged"
            cloned = dict(reversed(line.split()) for line in self.git("ls-remote", self.url(name), "refs/heads/*").stdout.splitlines())
            assert cloned == there


def admin(*command, **more):
    return owner(PROGRAM, "admin", *command, **more).stdout


# --- Stopping the script in the middle ---


class Paused:
    """The script, stopped when it got to a step. It stays there until it is killed or goes on."""

    def __init__(self, step, release="new", *more):
        self.out = open(WORK / "paused.log", "w+", encoding="utf-8")
        self.process = subprocess.Popen(words(release, "--test-pause-at", step, *more), stdin=subprocess.DEVNULL, stdout=self.out, stderr=subprocess.STDOUT)
        end = time.monotonic() + 60
        while time.monotonic() < end:
            state = Path(f"/proc/{self.process.pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
            if state == "T":
                return
            assert state != "Z", f"it ended before {step}: {Path(self.out.name).read_text()}"
            time.sleep(0.02)
        raise AssertionError(f"it never got to {step}")

    def kill(self):
        self.process.kill()
        self.process.wait()
        self.out.close()


def restart(*names):
    """As install.sh does it. systemd allows five starts in ten seconds, and a fast machine gets through more of these tests than that."""
    names = names or ("blood-source",)
    run("systemctl", "reset-failed", *names, ok=None)
    run("systemctl", "restart", *names)


def wipe():
    """Back to a machine that never had it. Only the tests do this; the script has no such option."""
    if PROGRAM.exists() or UNIT.exists():
        run("bash", INSTALL, "--uninstall")
    for path in (DATA, BACKUPS, CONFIG.parent, OWN):
        shutil.rmtree(path, ignore_errors=True)
    for name in ("blood-source", "git"):
        # A session of SSH that just ended can still be there for a moment.
        wait_until(lambda: run("userdel", name, ok=None).returncode in (0, 6))


def wait_until(true, seconds=20):
    end = time.monotonic() + seconds
    while not true():
        assert time.monotonic() < end, "waited in vain. " + run("journalctl", "-u", "blood-source", "-n", "20", "--no-pager", "-o", "cat").stdout
        time.sleep(0.05)


# --- The tests ---


def refusals():
    for name, why in [("wrong-signer", "signature of this release is wrong"), ("damaged", "is damaged")]:
        said = install(name, ok=False)
        assert why in said and "Nothing was changed." in said, (name, said)
        assert not PROGRAM.exists() and not DATA.exists()


def a_fresh_install():
    said = install("new", "--public-url", "https://git.example.com")
    assert served()[0] == 200 and f"Blood Source {VERSION['new']} runs at http://127.0.0.1:3000" in said, said
    assert 'public_url = "https://git.example.com"' in CONFIG.read_text()
    who = pwd.getpwnam("blood-source")
    assert (DATA.stat().st_uid, DATA.stat().st_mode & 0o7777) == (who.pw_uid, 0o700)
    assert (PROGRAM.stat().st_uid, PROGRAM.stat().st_mode & 0o7777) == (0, 0o755)
    assert (CONFIG.stat().st_uid, CONFIG.stat().st_gid, CONFIG.stat().st_mode & 0o7777) == (0, who.pw_gid, 0o640)
    assert unit("UnitFileState") == "enabled" and unit("FragmentPath") == str(UNIT)
    assert states() == ["active", "active"] and states("is-enabled") == ["enabled", "enabled"]
    the_worker_is_locked_in(first=True)
    assert unit("OOMPolicy", WORKER) == "continue" and 0 < int(unit("MemoryMax", WORKER)) < int(unit("MemoryMax"))
    assert not list(Path("/usr/bin").glob(".blood*")) and not list(Path("/tmp").glob("blood-source-install*")) and not OWN.exists()
    # The link in the answer creates the first administrator, once.
    link = re.search(r"^  (https://git\.example\.com/setup#(\S+))$", said, re.M)
    assert link, said
    body = {"code": link[2], "name": "owner", "password": "a good long password"}
    status, text = served("/api/blood-source/v1/setup", body=body, origin="https://git.example.com")
    assert status == 201 and json.loads(text)["name"] == "owner", (status, text)
    assert served("/api/blood-source/v1/setup", body=body, origin="https://git.example.com")[0] == 403
    restart()
    wait_until(lambda: served()[0] == 200)
    assert "/setup#" not in install()


def installing_twice_changes_nothing():
    CONFIG.write_text(CONFIG.read_text() + "# a line of the owner\n")
    before = CONFIG.read_bytes()
    install()
    assert CONFIG.read_bytes() == before
    assert not BACKUPS.exists()


def the_service_does_all_its_work():
    """Hooks, sockets, maintenance and backup work with everything that the unit takes away."""
    world = World()
    for name in ("engine", "engine", "notes"):
        assert world.push(name)
    world.git("clone", "-q", world.url("engine"), WORK / "cloned", cwd="/")
    shutil.rmtree(WORK / "cloned")
    merging_and_webhooks_work(world)
    run("install", "-d", "-m", "700", "-o", "blood-source", BACKUPS)
    made = json.loads(owner(PROGRAM, "backup", BACKUPS, "--json").stdout)
    owner(PROGRAM, "backup", "verify", made["path"])
    # Without this file, nobody can read the secrets of webhooks after a restore.
    kept = list(Path(made["path"]).rglob("secret-key"))
    assert [k.read_bytes() for k in kept] == [(DATA / "secret-key").read_bytes()] and kept[0].stat().st_mode & 0o077 == 0
    world.check()
    return world


def merging_and_webhooks_work(world):
    """A merge request that is merged, and a webhook whose secret is encrypted with the key beside the database."""
    def ask(path, body, wanted=(200, 201)):
        status, text = served("/api/v1/repos/ada/engine/" + path, world.tokens["ada"], body)
        assert status in wanted, (path, status, text)
        return json.loads(text) if text else None

    # Beside main, because the world knows where that has to be.
    ask("branches", {"new_branch_name": "release", "old_ref_name": "main"})
    ask("contents/merged.txt", {"content": "bWVyZ2VkCg==", "message": "Add a file", "branch": "release", "new_branch": "topic"})
    issue = ask("issues", {"title": "A file is missing"})["number"]
    number = ask("pulls", {"head": "topic", "base": "release", "title": "Add a file", "body": f"Closes #{issue}"})["number"]
    ask(f"pulls/{number}/merge", {"Do": "merge"})
    status, text = served("/api/v1/repos/ada/engine/raw/merged.txt?ref=release", world.tokens["ada"])
    assert (status, text) == (200, "merged\n"), (status, text)
    secret = "a secret of a webhook"
    ask("hooks", {"type": "forgejo", "active": False, "events": ["push"], "config": {"url": "https://example.org/hook", "content_type": "json", "secret": secret}})
    key = DATA / "secret-key"
    assert (key.stat().st_mode & 0o777, key.owner()) == (0o600, "blood-source")
    assert not any(secret.encode() in f.read_bytes() for f in DATA.glob("blood-source.db*"))


def uninstalling_keeps_the_data(world):
    run("systemctl", "stop", "blood-source")
    before = {p: p.stat().st_mtime_ns for p in DATA.rglob("*") if p.is_file()}
    said = run("bash", INSTALL, "--uninstall").stdout
    assert str(DATA) in said and str(BACKUPS) in said and "/etc/blood-source" in said, said
    assert states() == ["inactive", "inactive"] and not list(UNIT.parent.glob("blood-source*"))
    assert not list(Path("/etc/systemd/system/multi-user.target.wants").glob("blood-source*"))
    assert not PROGRAM.exists() and not UNIT.exists() and not OWN.exists() and served()[0] is None
    assert unit("LoadState") == "not-found" and not Path("/etc/systemd/system/multi-user.target.wants/blood-source.service").is_symlink()
    assert before == {p: p.stat().st_mtime_ns for p in DATA.rglob("*") if p.is_file()}
    assert "a line of the owner" in CONFIG.read_text() and list(BACKUPS.iterdir())
    run("bash", INSTALL, "--uninstall")  # once more does no harm
    install()
    world.check()


def fresh():
    a_fresh_install()
    installing_twice_changes_nothing()
    uninstalling_keeps_the_data(the_service_does_all_its_work())
    wipe()


def upgrade():
    install("old")
    world = World()
    assert world.push("engine")
    # The installer has stopped the service and replaced its binary.
    Paused("swapped").kill()
    said = install()
    assert is_new() and served()[0] == 200 and states() == ["active", "active"], said
    assert not (OWN / "upgrade").exists()
    world.check()
    made = list(BACKUPS.glob("blood-source-*Z"))
    assert made
    for backup in made:
        owner(PROGRAM, "backup", "verify", backup)
    assert list((DATA / "snapshots").iterdir())
    said = install("old", ok=False)
    assert "Nothing was changed." in said, said
    world.check()
    wipe()


def a_backup_that_fails_stops_the_upgrade():
    install("old")
    world = World()
    assert world.push("engine")
    small = WORK / "small"
    small.mkdir()
    run("mount", "-t", "tmpfs", "-o", f"size=200000,mode=700,uid={pwd.getpwnam('blood-source').pw_uid}", "tmpfs", small)
    try:
        said = install("new", "--backup-dir", small, ok=False)
        assert "There is no good backup" in said and "nothing was upgraded" in said, said
        assert PROGRAM.read_bytes() == (RELEASES / "old.bin").read_bytes()
        world.check()
    finally:
        run("umount", small)
    wipe()


GROUPS = {"machine": [refusals, fresh, a_backup_that_fails_stops_the_upgrade, upgrade]}


def main():
    failed = False
    WORK.mkdir(mode=0o755, exist_ok=True)
    for test in GROUPS[sys.argv[1]]:
        began = time.monotonic()
        try:
            test()
            print(f"ok      {test.__name__} ({time.monotonic() - began:.1f} s)", flush=True)
        except Exception:  # what comes after it depends on it
            traceback.print_exc()
            print(f"FAILED  {test.__name__}", flush=True)
            print(run("journalctl", "-u", "blood-source", "-u", WORKER, "-n", "40", "--no-pager", "-o", "cat", ok=None).stdout)
            failed = True
            break
    sys.exit(failed)


if __name__ == "__main__":
    main()
