"""doctor on healthy, broken and running data directories."""

import os
import shutil

import harness as h
import ops
import repos


def findings(data, *more, code=0):
    """What doctor found, as {check: [(level, text)]}."""
    seen = ops.answer("doctor", "--data", data, *more, code=code)
    assert seen["ok"] == (code == 0), seen
    out = {}
    for f in seen["findings"]:
        assert f["what"] and f["level"] in ("ok", "note", "problem"), f
        out.setdefault(f["check"], []).append((f["level"], f["what"] + " " + f["next"]))
    return out


def problem(found, check, text):
    assert any(level == "problem" and text in what for level, what in found[check]), found


def healthy():
    with h.scratch() as top:
        data = top + "/data"
        ops.filled(data)
        before = ops.state(data)
        found = findings(data)
        assert [level for level, _ in found.pop("mirrors")] == ["note"]
        assert {level for all in found.values() for level, _ in all} == {"ok"}, found
        assert {"configuration", "data directory", "disk", "server", "database", "installation", "snapshots"} <= set(found)
        assert "No problems found." in ops.run("doctor", "--data", data)
        assert ops.state(data) == before, "doctor changed something"
        assert "is Git 2." in found["git"][0][1] and "OpenSSL " in found["openssl"][0][1], found
        # With backups, finished and not.
        os.mkdir(top + "/b")
        problem(findings(data, "--backups", top + "/b", code=3), "backups", "There is no backup")
        path = ops.answer("backup", top + "/b", "--data", data)["path"]
        os.mkdir(top + "/b/blood-source-1.partial")
        found = findings(data, "--backups", top + "/b")["backups"]
        assert os.path.basename(path) in found[0][1] and found[1][0] == "note" and "1.partial" in found[1][1], found


def broken():
    with h.scratch() as top:
        data = top + "/data"
        problem(findings(data, code=3), "data directory", "does not exist")
        assert not os.path.exists(data)
        os.mkdir(data, 0o700)
        problem(findings(data, code=3), "database", "There is no database")
        ops.filled(data, 300)
        os.chmod(data, 0o777)
        problem(findings(data, code=3), "data directory", "chmod 700")
        os.chmod(data, 0o720)
        problem(findings(data, code=3), "data directory", "can change")
        os.chmod(data, 0o755)
        assert findings(data)["data directory"][0][0] == "note"
        os.chmod(data, 0o700)
        for name in ("tmp", "snapshots"):
            os.chmod(f"{data}/{name}", 0o770)
            problem(findings(data, code=3), "data directory", f"{data}/{name} (mode 0770)")
            os.chmod(f"{data}/{name}", 0o700)

        for name in ("new.db", "mine"):
            with open(f"{data}/tmp/{name}", "w"):
                pass
        ours, others = findings(data)["leftovers"]
        assert ours[0] == others[0] == "note" and "new.db" in ours[1] and '"mine"' in others[1], (ours, others)
        with open(data + "/restore-unfinished", "w"):
            pass
        problem(findings(data, code=3), "restore", "did not finish")
        os.remove(data + "/restore-unfinished")

        snapshot = data + "/snapshots/20260101T000000000Z-v1.db"
        with open(snapshot, "wb") as f:
            f.write(b"nonsense" * 1000)
        problem(findings(data, code=3), "snapshots", "damaged")
        os.remove(snapshot)

        # A database that is newer than this program.
        other = top + "/newer"
        assert h.run("open", other, "base")[0] == 0
        problem(findings(other, code=3), "database", "newer than this program")

        with open(h.database(data), "r+b") as f:
            damage = b"\xa5" * 4096 * 20
            f.seek(4096 * 5)
            assert f.read(len(damage)) != damage
            f.seek(4096 * 5)
            written = f.write(damage)
            assert written == len(damage)
        problem(findings(data, code=3), "database", "damaged")
        with open(h.database(data), "wb") as f:
            f.write(b"This is no database." * 500)
        problem(findings(data, code=3), "database", "")
        with open(h.database(data), "wb"):
            pass
        problem(findings(data, code=3), "database", "missing or empty")
        if os.geteuid() != 0:
            os.chmod(data, 0)
            problem(findings(data, code=3), "data directory", "Permission denied")
            os.chmod(data, 0o700)


def the_installation():
    with h.scratch() as top:
        data, other = top + "/data", top + "/other"
        ops.filled(data, 1)
        ops.filled(other, 1)
        inside, written = h.instance(data)
        assert inside == written and findings(data)["installation"][0][0] == "ok"
        shutil.copyfile(h.database(other), h.database(data))
        problem(findings(data, code=3), "installation", f'names "{inside}"')
        os.remove(data + "/installation")
        assert findings(data)["installation"][0][0] == "note"
        with open(data + "/installation", "w") as f:
            f.write("something else")
        problem(findings(data, code=3), "installation", "damaged")
        # Only the file is left.
        os.remove(h.database(data))
        problem(findings(data, code=3), "database", "is still there")


def changes_that_affect_git():
    with h.scratch() as top:
        data = top + "/data"
        repos.installation(data)
        repo = repos.Repository(data, "one", 1)
        with open(repo.path + "/config", "a") as f:
            f.write('[filter "x"]\n\tsmudge = true\n')
        attributes = repo.path + "/info/attributes"
        os.makedirs(os.path.dirname(attributes), exist_ok=True)
        with open(attributes, "w") as f:
            f.write("* filter=x\n")
        found = findings(data, code=3)
        problem(found, "repositories", repo.path + "/config. Git obeys them")
        problem(found, "repositories", f"change how Git works: {attributes}")


if __name__ == "__main__":
    h.main([healthy, broken, the_installation, changes_that_affect_git])
