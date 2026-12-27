"""Repositories for the tests of backup, maintenance and doctor.

They are made with git and Python's SQLite, not with our code: a row for each, and what a push leaves
behind. `push` does what the server does, in the same order: first Git, then the table `refs`."""

import os
import random
import shutil
import sqlite3
import subprocess
import time

import harness as h
import ops

GIT = {
    "PATH": os.environ["PATH"], "HOME": "/nonexistent", "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1", "LC_ALL": "C",
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.org", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.org",
}
# As server/src/vcs/run.blood sets them for a push. Without fsync, which these tests do not look at.
SERVER = ["-c", "receive.unpackLimit=1", "-c", "gc.auto=0", "-c", "receive.autogc=false", "-c", "core.logAllRefUpdates=always"]
DAY = 86_400_000
FORMATS = ("sha1", "sha256")


def git(*words, stdin=None, code=0, env=None):
    done = subprocess.run(["git", *map(str, words)], input=stdin, capture_output=True, text=True, env={**GIT, **(env or {})}, timeout=120)
    assert code is None or done.returncode == code, f"git {words}: {done.returncode}: {done.stdout}{done.stderr}"
    return done.stdout.strip()


def connect(data):
    db = sqlite3.connect(h.database(data), timeout=20, isolation_level=None)
    db.execute("PRAGMA foreign_keys = ON")
    return db


def installation(data):
    """A data directory with one person in it."""
    ops.run("migrate", "--data", data)
    with connect(data) as db:
        db.execute("INSERT INTO accounts (id, kind, name, name_key, created_at, updated_at) VALUES (1, 'person', 'ann', 'ann', 1, 1)")
    db.close()
    os.makedirs(data + "/repositories", 0o700, exist_ok=True)


def mixed(data, names, commits):
    """A repository for each name, by turns in one object format and the other."""
    return [Repository(data, name, commits, FORMATS[n % 2]) for n, name in enumerate(names)]


def in_each_format(test):
    """A test of one repository, which it gets once in each object format."""

    def run():
        return ", ".join(filter(None, [test(f) for f in FORMATS])) or None

    run.__name__ = test.__name__
    return run


class Repository:
    def __init__(self, data, name, commits=3, format="sha1"):
        self.data, self.name, self.format = data, name, format
        self.key = "%032x" % random.getrandbits(128)
        self.below = f"repositories/{self.key[:2]}/{self.key}.git"
        self.path = f"{data}/{self.below}"
        self.work = f"{data}-work-{name}"
        os.makedirs(os.path.dirname(self.path), 0o700, exist_ok=True)
        old = os.umask(0o077)
        git("init", "-q", "--bare", "--template=", "-b", "main", f"--object-format={format}", self.path)
        os.umask(old)
        git("init", "-q", "-b", "main", f"--object-format={format}", self.work)
        db = connect(data)
        self.id = db.execute(
            "INSERT INTO repositories (storage_key, owner_id, name, name_key, is_private, default_branch, object_format, created_at, updated_at) VALUES (?, 1, ?, ?, 0, 'main', ?, 1, 1)",
            (self.key, name, name, format)).lastrowid
        db.close()
        for n in range(commits):
            self.commit(n)
            self.push()

    def commit(self, n, size=2000):
        """A commit with a file that nothing else has, and one that changes a little."""
        with open(f"{self.work}/only-{n}", "wb") as f:
            f.write(random.randbytes(size))
        with open(f"{self.work}/all", "a") as f:
            f.write(f"line {n}\n")
        git("-C", self.work, "add", "-A")
        git("-C", self.work, "commit", "-q", "-m", f"commit {n}")
        return git("-C", self.work, "rev-parse", "HEAD")

    def push(self, branch="main", source="HEAD", force=False, record=True):
        """A push as the server handles it. What it replaces is kept. Returns the new target."""
        ref = f"refs/heads/{branch}"
        began = int(time.time() * 1000)
        old = git("-C", self.path, "rev-parse", "-q", "--verify", ref, code=None)
        new = "" if source == "" else git("-C", self.work, "rev-parse", f"{source}^{{commit}}")
        if force and old:
            git(*SERVER, "-C", self.path, "update-ref", f"refs/blood-source/kept/{int(time.time() * 1000)}-1-{random.randrange(1 << 30)}", old)
        db = connect(self.data)
        number = db.execute("INSERT INTO pushes (repository_id, account_id, via, started_at, state) VALUES (?, 1, 'http', ?, 'open')", (self.id, began)).lastrowid if record else 0
        done = subprocess.run(["git", "-C", self.work, "push", "-q", *(["--force"] if force else []), f"--receive-pack=git {' '.join(SERVER)} receive-pack",
                               self.path, f"{new}:{ref}"], capture_output=True, text=True, env=GIT, timeout=60)
        assert done.returncode == 0, f"a push was refused: {done.stderr}"
        if record:
            db.execute("BEGIN IMMEDIATE")
            if new:
                db.execute("INSERT INTO refs VALUES (?, ?, ?) ON CONFLICT DO UPDATE SET target = excluded.target", (self.id, ref, new))
            else:
                db.execute("DELETE FROM refs WHERE repository_id = ? AND name = ?", (self.id, ref))
            db.execute("INSERT INTO maintenance (repository_id, pushes_since) VALUES (?, 1) ON CONFLICT DO UPDATE SET pushes_since = pushes_since + 1", (self.id,))
            db.execute("UPDATE pushes SET state = 'done', finished_at = 1 WHERE id = ?", (number,))
            if old != new:
                event = db.execute("INSERT INTO events (kind, repository_id, push_id, happened_at) VALUES ('push', ?, ?, ?)", (self.id, number, began)).lastrowid
                db.execute("INSERT INTO ref_changes VALUES (?, ?, ?, ?, ?)", (event, ref, old or None, new or None, int(force and bool(old))))
            db.execute("COMMIT")
        db.close()
        return new

    def table(self, data=None):
        with h.copy_of(data or self.data) as db:
            return dict(db.execute("SELECT name, target FROM refs WHERE repository_id = ?", (self.id,)))


def refs(path):
    return dict(line.split(" ") for line in git("-C", path, "for-each-ref", "--format=%(refname) %(objectname)").splitlines())


def fsck(path):
    git("-C", path, "fsck", "--full", "--strict", "--no-dangling")


def packs(path):
    return sorted(n for n in os.listdir(path + "/objects/pack") if n.startswith("pack-") and n.endswith(".pack"))


def copy_checked(repository, where):
    """The repository in another data directory or a backup is whole."""
    path = f"{where}/{repository.below}"
    fsck(path)
    return path
