"""Backups that were changed, by accident or by an enemy. Each has to be noticed, and nothing may be
written outside the directory that was asked for."""

import hashlib
import json
import os
import random
import shutil

import harness as h
import ops

DATABASE = "database/blood-source.db"


def with_backup(test):
    with h.scratch() as top:
        ops.filled(top + "/data", 60)
        os.mkdir(top + "/b")
        backup = ops.answer("backup", top + "/b", "--data", top + "/data")["path"]
        return test(top, backup)


def check_refused(top, backup, wanted):
    """Both verify and restore refuse it, say why, and change nothing."""
    before = ops.state(top)
    seen = ops.answer("backup", "verify", backup, code=3)
    assert not seen["ok"] and any(wanted in p for p in seen["problems"]), f"{wanted!r} is not in {seen['problems']}"
    assert "The backup is not good" in ops.run("backup", "verify", backup, code=3)
    assert wanted in ops.run("restore", backup, "--data", top + "/new", code=1)
    after = ops.state(top)
    assert before == after, f"changed: {before.items() ^ after.items()}"


def copies(top, backup):
    """Gives a fresh copy of the backup each time."""
    n = 0
    while True:
        n += 1
        path = f"{top}/copy{n}"
        shutil.copytree(backup, path, symlinks=True)
        yield path


def any_changed_byte_is_noticed():
    def test(top, backup):
        fresh = copies(top, backup)
        for name, wanted in ((DATABASE, "was changed"), ("manifest.json", "was changed"), ("manifest.sha256", "was changed")):
            for _ in range(4):
                path = next(fresh)
                with open(f"{path}/{name}", "r+b") as f:
                    at = random.randrange(os.path.getsize(f"{path}/{name}"))
                    f.seek(at)
                    byte = f.read(1)[0]
                    f.seek(at)
                    f.write(bytes([byte ^ 1 << random.randrange(8)]))
                check_refused(top, path, wanted)
                shutil.rmtree(path)

    with_backup(test)


def missing_and_extra_files_are_noticed():
    def test(top, backup):
        fresh = copies(top, backup)
        for name in (DATABASE, "manifest.json", "manifest.sha256"):
            path = next(fresh)
            os.remove(f"{path}/{name}")
            check_refused(top, path, "is missing")
        path = next(fresh)
        with open(path + "/" + DATABASE, "ab") as f:
            f.write(b"x")
        check_refused(top, path, "bytes, but it had")
        for name in ("a", "database/blood-source.db-wal", "z/deep/file"):
            path = next(fresh)
            os.makedirs(os.path.dirname(f"{path}/{name}"), exist_ok=True)
            with open(f"{path}/{name}", "w"):
                pass
            check_refused(top, path, f'"{name}" is not in the manifest')
        path = next(fresh)
        os.replace(path + "/" + DATABASE, top + "/elsewhere")
        os.symlink(top + "/elsewhere", path + "/" + DATABASE)
        check_refused(top, path, "is a symbolic link")
        path = next(fresh)
        os.replace(path + "/database", top + "/elsewhere-too")
        os.symlink(top + "/elsewhere-too", path + "/database")
        check_refused(top, path, "is a symbolic link")
        path = next(fresh)
        os.mkfifo(path + "/pipe")
        check_refused(top, path, "is not an ordinary file")
        path = next(fresh)
        with open(os.fsencode(path) + b"/\xff\xfe", "w"):
            pass
        check_refused(top, path, "is not valid UTF-8")
        os.mkdir(top + "/empty")
        check_refused(top, top + "/empty", "This is not a backup")
        assert "No such file" in ops.run("backup", "verify", top + "/nowhere", code=1)
        assert "not a directory" in ops.run("backup", "verify", backup + "/manifest.json", code=1)

    with_backup(test)


def put_manifest(backup, text):
    """Writes a manifest with the right hash, as an enemy would."""
    raw = text if isinstance(text, bytes) else text.encode()
    with open(backup + "/manifest.json", "wb") as f:
        f.write(raw)
    with open(backup + "/manifest.sha256", "w") as f:
        f.write(f"{hashlib.sha256(raw).hexdigest()}  manifest.json\n")


def hostile_manifests_are_refused():
    def test(top, backup):
        with open(backup + "/manifest.json") as f:
            good = json.load(f)
        with open(top + "/secret", "w") as f:
            f.write("x")
        entry = {"path": "", "size": 1, "sha256": hashlib.sha256(b"x").hexdigest()}
        names = [top + "/secret", "../../secret", "database/../../../secret", "./database/x", "database//x", "database/", "", "..", "a\u0000b", "a\nb", "x" * 5000]
        cases = [({**good, "files": good["files"] + [{**entry, "path": name}]}, "not a path inside a backup") for name in names]
        cases += [
            ({**good, "files": good["files"] * 2}, "twice"),
            ({**good, "files": []}, "names no database"),
            ({**good, "files": good["files"] + [{**entry, "path": "database/other.db"}]}, "not a database file"),
            ({**good, "files": good["files"] + [{**entry, "path": "elsewhere/x"}]}, "not belong to any backup part"),
            ({**good, "files": [{**good["files"][0], "size": 2**64 - 1}, {**good["files"][0], "path": "database/x", "size": 2**64 - 1}]}, "bytes, but it had"),
            ({**good, "files": [{**good["files"][0], "size": -1}]}, "manifest.json is not valid"),
            ({**good, "files": [{**good["files"][0], "size": 2**64}]}, "manifest.json is not valid"),
            ({**good, "files": None}, "manifest.json is not valid"),
            ({**good, "format": 99}, "format 99"),
            ({"format": 2**64 - 1}, "Use a newer version of Blood Source"),
            ({**good, "schema": 99}, "newer than this program"),
            ({**good, "schema": 0}, "but the manifest says 0"),
            ({**good, "schema": -(2**63)}, "but the manifest says"),
            ({**good, "instance": "somebody else"}, "a different installation"),
            ({**good, "created": "\u001b[31mnow"}, "no valid time"),
            ([], "is not the manifest"),
        ]
        texts = [(json.dumps(m), wanted) for m, wanted in cases]
        texts += [("", "is not the manifest"), ("[" * 100000, "is not the manifest"), (b"\xff" * 100, "is not the manifest"), ('{"format":1' + ',"x":[' * 100000, "is not the manifest")]
        for text, wanted in texts:
            put_manifest(backup, text)
            if wanted.startswith(("but the manifest", "a different inst")):
                # Only the restored database shows this.
                assert wanted in ops.run("backup", "verify", backup, code=3)
                assert wanted in ops.run("restore", backup, "--data", top + "/new", code=1)
                assert h.run("start", top + "/new")[0] == 1, "a server starts on a backup that is not good"
                shutil.rmtree(top + "/new")
            else:
                check_refused(top, backup, wanted)
            assert "\u001b" not in ops.run("backup", "verify", backup, code=3)
        put_manifest(backup, json.dumps(good))
        assert ops.answer("backup", "verify", backup)["ok"]
        return f"{len(texts)} manifests"

    return with_backup(test)


if __name__ == "__main__":
    h.main([any_changed_byte_is_noticed, missing_and_extra_files_are_noticed, hostile_manifests_are_refused])
