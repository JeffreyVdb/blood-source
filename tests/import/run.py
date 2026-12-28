#!/usr/bin/env python3
"""A local plan against synthetic data, with SQLite's newest rows still in the WAL."""

import hashlib
import json
import os
import signal
import sqlite3
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

BINARY = Path(sys.argv[1]).resolve()
HERE = Path(__file__).resolve().parent


def example(old):
    sample = json.loads((HERE / "17.0.5.json").read_text())
    (old / "data").mkdir(parents=True)
    (old / "app.ini").write_text(
        "[database]\nDB_TYPE=sqlite3\n[service]\nREQUIRE_SIGNIN_VIEW=true\n[security]\nSECRET_KEY=example-never-show\n"
    )
    db = sqlite3.connect(old / "data/gitea.db")
    db.execute("PRAGMA journal_mode=WAL")
    for table, columns in sample["columns"].items():
        fields = columns.split()
        db.execute(f'CREATE TABLE "{table}" ({",".join(fields)})')
        db.executemany(f'INSERT INTO "{table}" VALUES ({",".join("?" for _ in fields)})', sample["rows"][table])
    for table, count in sample["counts"].items():
        db.execute(f'CREATE TABLE "{table}" (id INTEGER PRIMARY KEY)')
        db.executemany(f'INSERT INTO "{table}" VALUES (?)', [(i,) for i in range(count)])
    db.commit()

    def bare(path):
        root = old / "git/repositories" / path
        (root / "objects").mkdir(parents=True)
        (root / "refs").mkdir()
        (root / "HEAD").write_text("ref: refs/heads/main\n")

    users = {u[0]: u[1] for u in sample["rows"]["user"]}
    for _, owner, name, *_ in sample["rows"]["repository"]:
        bare(f"{users[owner]}/{name}.git".lower())
    bare("ada/red.cell.wiki.git")
    for _, _, _, uuid, size in sample["rows"]["attachment"]:
        file = old / "data/attachments" / uuid[0] / uuid[1] / uuid
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(b"x" * size)
    for _, oid, size in sample["rows"]["lfs_meta_object"]:
        file = old / "git/lfs" / oid[:2] / oid[2:4] / oid[4:]
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(b"large enough for a test\n" * 800)
        assert file.stat().st_size == size
    return db


def contents(path):
    info = path.lstat()
    fd = os.open(path, os.O_RDONLY | os.O_NOATIME)
    try:
        if stat.S_ISDIR(info.st_mode):
            data = {n: contents(path / n) for n in os.listdir(fd)}
        else:
            digest = hashlib.sha256()
            while block := os.read(fd, 65536):
                digest.update(block)
            data = digest.hexdigest()
        return info.st_ino, info.st_mode, info.st_atime_ns, info.st_mtime_ns, info.st_ctime_ns, data
    finally:
        os.close(fd)


def interruptions(top, command):
    # Stop on the first write to the private raw copy, independently of machine speed.
    lib = top / "stop.so"
    subprocess.run(["cc", "-shared", "-fPIC", HERE / "stop.c", "-o", lib, "-ldl"], check=True)
    work = top / "work"
    command = [*command, "--work", work]
    env = {**os.environ, "LD_PRELOAD": str(lib), "BS_TEST_RAW": str(work / "raw")}
    with subprocess.Popen(command, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
        try:
            _, status = os.waitpid(child.pid, os.WUNTRACED)
            assert os.WIFSTOPPED(status), status
            assert stat.S_IMODE(work.stat().st_mode) == 0o700
            assert stat.S_IMODE((work / "raw").stat().st_mode) == 0o600
        finally:
            child.kill()
        assert child.wait() == -signal.SIGKILL
    assert (work / "raw").exists()
    full = subprocess.run(command, env={**env, "BS_TEST_FULL": "1"}, capture_output=True, check=False, timeout=30)
    assert full.returncode == 1 and not full.stdout, full
    assert not (work / "raw").exists() and not (work / "copy").exists()


def main(top):
    old, new = top / "old", top / "new"
    db = example(old)
    cmd = [BINARY, "import", "plan", "--from", old, "--config", old / "app.ini", "--data", new, "--json"]
    try:
        before = contents(old)
        interruptions(top, cmd)
        answer = subprocess.run(cmd, capture_output=True, check=False, timeout=30)
        assert answer.returncode == 0 and not answer.stderr, answer
        assert b"example-never-show" not in answer.stdout
        plan = json.loads(answer.stdout)
        counts = {c["kind"]: c["count"] for c in plan["counts"]}
        assert counts["Issues"] == 2 and counts["Merge requests"] == 3 and counts["Wikis"] == 1
        assert counts["LFS objects"] == 1 and counts["Releases"] == 2 and counts["Missing posters"] == 1
        assert len(plan["repositories"]) == 5 and all(r["private"] for r in plan["repositories"])
        assert contents(old) == before and not new.exists()
        subprocess.run(
            [BINARY, "admin", "person", "create", "ada", "--admin", "--data", new], capture_output=True, check=True
        )
        ours = contents(new)
        clash = subprocess.run(cmd, capture_output=True, check=False, timeout=30)
        assert clash.returncode == 3 and json.loads(clash.stdout)["checked_destination"], clash
        assert before == contents(old) and ours == contents(new)
        (old / "app.ini").write_text("[database]\nDB_TYPE=sqlite3\n")
        default = subprocess.run(cmd, capture_output=True, check=False, timeout=30)
        assert default.returncode == 3 and all(r["private"] for r in json.loads(default.stdout)["repositories"]), default

        # The second repository has a valid link to the same file.
        db.execute("UPDATE lfs_meta_object SET size='unknown' WHERE repository_id=4")
        db.commit()
        broken = subprocess.run(cmd, capture_output=True, check=False, timeout=30)
        report = json.loads(broken.stdout)
        assert broken.returncode == 3 and any("LFS object" in problem for problem in report["problems"]), broken
        assert report["file_bytes"] == plan["file_bytes"] and len(report["repositories"]) == 5
        db.execute("UPDATE version SET version=999")
        db.commit()
        refused = subprocess.run(cmd, capture_output=True, check=False, timeout=30)
        assert refused.returncode == 1 and not refused.stdout, refused
    finally:
        db.close()
    print(
        "Import plan passed with WAL, sign-in required, occupied name, unchanged directories, kill, full disk and an unknown layout."
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="bs-import-") as directory:
        main(Path(directory))
