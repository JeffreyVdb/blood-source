"""Backups of repositories: beside pushes, with links to the backup before, and with damage."""

import json
import os
import random
import shutil
import stat
import subprocess

import harness as h
import ops
import repos
HERE = os.path.dirname(os.path.abspath(__file__))


def with_data(test, names=("one", "two"), commits=3, format=None):
    with h.scratch() as top:
        data = top + "/data"
        repos.installation(data)
        there = [repos.Repository(data, name, commits, format) for name in names] if format else repos.mixed(data, names, commits)
        os.mkdir(top + "/b")
        return test(top, data, there)


def backup(top, data, *words, code=0):
    return ops.answer("backup", top + "/b", "--data", data, *words, code=code)


def what_is_in_it():
    def test(top, data, there):
        one, two = there
        old = one.push("gone", source="HEAD~1")
        one.push("gone", source="", force=True)
        with repos.connect(data) as db:
            db.execute("UPDATE repositories SET deleted_at = 1, purge_after = 9e15 WHERE id = ?", (two.id,))
        db.close()
        repos.git("-C", one.path, "repack", "-adb", "--write-midx")
        repos.git("-C", one.path, "commit-graph", "write", "--reachable")
        loose = repos.git("-C", one.path, "hash-object", "-w", "--stdin", stdin="loose")
        orphan = "objects/pack/pack-" + "0" * len(loose) + ".idx"
        open(f"{one.path}/{orphan}", "xb").close()
        made = backup(top, data)
        assert not made["damaged"], made
        path = f"{made['path']}/{one.below}"
        names = {os.path.relpath(f"{w}/{n}", path) for w, _, files in os.walk(path) for n in files}
        assert orphan not in names, names
        kinds = {n.rsplit(".", 1)[-1] for n in names if n.startswith("objects/pack/")}
        assert kinds == {"pack", "idx", "rev"} and f"objects/{loose[:2]}/{loose[2:]}" in names, names
        assert not any("commit-graph" in n or "midx" in n or n.startswith("logs") for n in names), names
        # git reads it as it is, also the deleted repository, and what the server keeps for itself.
        assert repos.git("clone", "-q", path, top + "/clone") == ""
        assert old in repos.refs(path).values()
        repos.copy_checked(two, made["path"])
        ops.run("restore", made["path"], "--data", top + "/new")
        assert repos.refs(one.path) == repos.refs(f"{top}/new/{one.below}") and repos.refs(two.path) == repos.refs(f"{top}/new/{two.below}")
        for where, dirs, files in os.walk(top + "/new"):
            assert all(stat.S_IMODE(os.stat(f"{where}/{d}").st_mode) == 0o700 for d in dirs), where
            assert all(stat.S_IMODE(os.stat(f"{where}/{f}").st_mode) == 0o600 for f in files if f != "lock"), where
        assert ops.answer("doctor", "--data", top + "/new")["ok"]
        # A link into a backup would let the server change it.
        assert all(os.stat(f"{where}/{f}").st_nlink == 1 for where, _, files in os.walk(top + "/new") for f in files)
        one.path = f"{top}/new/{one.below}"
        one.data = top + "/new"
        one.commit(77)
        one.push()
        repos.fsck(one.path)

    return with_data(test)


@repos.in_each_format
def damage_is_found(format):
    def test(top, data, there):
        r = there[0]
        repos.git("-C", r.path, "hash-object", "-w", "--stdin", stdin="loose")
        good = backup(top, data)["path"]
        files = [os.path.relpath(f"{w}/{n}", good) for w, _, names in os.walk(good) for n in names]
        tried = 0
        for name in random.sample(files, min(len(files), 12)) + [f"{r.below}/packed-refs", f"{r.below}/HEAD", "manifest.json"]:
            for how in ("change", "cut", "remove"):
                bad = f"{top}/bad-{tried}"
                shutil.copytree(good, bad)
                size = os.path.getsize(f"{bad}/{name}")
                if how == "change":
                    with open(f"{bad}/{name}", "r+b") as f:
                        at = random.randrange(size)
                        f.seek(at)
                        was = f.read(1)
                        f.seek(at)
                        f.write(bytes([was[0] ^ 1]))
                elif how == "cut":
                    os.truncate(f"{bad}/{name}", size - 1)
                else:
                    os.remove(f"{bad}/{name}")
                done = subprocess.run(ops.command("backup", "verify", bad), capture_output=True, text=True)
                assert done.returncode == 3 or (name.startswith("manifest") and done.returncode == 1), (name, how, done)
                assert subprocess.run(ops.command("restore", bad, "--data", top + "/no"), capture_output=True).returncode == 1
                shutil.rmtree(bad)
                shutil.rmtree(top + "/no", ignore_errors=True)
                tried += 1
        return f"{tried} times"

    return with_data(test, ("one",), format=format)


def with_manifest_after(path, change):
    """The same for a change that touches the manifest too."""
    change()
    with_manifest(path, lambda: None)


def with_manifest(path, change):
    """Changes files of a backup and makes its manifest agree. So only Git and the database can tell."""
    import hashlib

    with open(path + "/manifest.json") as f:
        m = json.load(f)
    change()
    kept = []
    for entry in m["files"]:
        file = f"{path}/{entry['path']}"
        if os.path.exists(file):
            with open(file, "rb") as f:
                raw = f.read()
            kept.append({**entry, "size": len(raw), "sha256": hashlib.sha256(raw).hexdigest()})
    m["files"] = kept
    text = json.dumps(m)
    with open(path + "/manifest.json", "w") as f:
        f.write(text)
    with open(path + "/manifest.sha256", "w") as f:
        f.write(f"{hashlib.sha256(text.encode()).hexdigest()}  manifest.json\n")


@repos.in_each_format
def verify_asks_git_and_the_database(format):
    def test(top, data, there):
        r = there[0]
        good = backup(top, data)["path"]

        def lose_a_pack(path):
            stem = f"{path}/{r.below}/objects/pack/{repos.packs(r.path)[0][:-5]}"
            for ending in ("pack", "idx", "rev"):
                os.remove(f"{stem}.{ending}")

        def lose_the_refs(path):
            with open(f"{path}/{r.below}/packed-refs", "w") as f:
                f.write("# pack-refs with: peeled fully-peeled sorted \n")

        def lose_the_repository(path):
            shutil.rmtree(f"{path}/{r.below}")

        for lose, wanted in ((lose_a_pack, "is damaged"), (lose_the_refs, "no ref leads there"), (lose_the_repository, "is not in the backup")):
            bad = f"{top}/{lose.__name__}"
            shutil.copytree(good, bad)
            with_manifest(bad, lambda: lose(bad))
            text = ops.run("backup", "verify", bad, code=3)
            assert wanted in text and "ann/one" in text, text
            assert wanted in ops.run("restore", bad, "--data", top + "/no", code=1)
            shutil.rmtree(top + "/no")
        # A ref that is newer than the database is what a push in that moment looks like.
        newer = r.commit(9)
        r.push(record=False)
        path = backup(top, data)["path"]
        assert ops.answer("backup", "verify", path)["ok"] and r.table()["refs/heads/main"] != newer

    return with_data(test, ("one",), format=format)


@repos.in_each_format
def what_a_push_replaced_is_missed(format):
    """Git finds nothing wrong if a ref of the server is gone with its objects. The database remembers the push."""

    def test(top, data, there):
        r = there[0]
        lost = r.commit(50)
        r.push("side")
        repos.git("-C", r.work, "reset", "-q", "--hard", "HEAD~1")
        r.push("side", source="", force=True)
        whole = backup(top, data)
        assert not whole["damaged"], whole
        for name in repos.refs(r.path):
            if name.startswith("refs/blood-source/kept/"):
                repos.git("-C", r.path, "update-ref", "-d", name)
        repos.git("-C", r.path, "reflog", "expire", "--expire=now", "--all")
        repos.git("-C", r.path, "repack", "-adq")
        repos.fsck(r.path)
        assert repos.git("-C", r.path, "cat-file", "-e", lost, code=None) == "" and lost not in repos.git("-C", r.path, "rev-list", "--all")
        made = backup(top, data, "--keep", "1", code=3)
        assert [d["name"] for d in made["damaged"]] == ["ann/one"] and "refs/heads/side" in made["damaged"][0]["reason"] and made["deleted"] == [], made
        # After its 30 days it may be gone.
        with repos.connect(data) as db:
            db.execute("UPDATE pushes SET started_at = started_at - ?", (31 * repos.DAY,))
        db.close()
        made = backup(top, data, "--keep", "1")
        assert not made["damaged"] and made["deleted"], made

    return with_data(test, ("one",), format=format)


@repos.in_each_format
def settings_of_a_backup_are_not_taken_over(format):
    """They can name programs that Git starts. Verifying and restoring starts none, and neither does what comes after."""

    def test(top, data, there):
        r, mark = there[0], top + "/ran"
        path = backup(top, data)["path"]
        run = f"echo ran >> {mark}; cat"

        def change():
            with open(f"{path}/{r.below}/config", "a") as f:
                f.write(f'[core]\n\talternateRefsCommand = "{run}"\n\tfsmonitor = "{run}"\n[filter "x"]\n\tsmudge = "{run}"\n\tclean = "{run}"\n'
                        f'[diff "x"]\n\ttextconv = "{run}"\n\tcommand = "{run}"\n[gc]\n\trecentObjectsHook = "{run}"\n[include]\n\tpath = {top}/more\n')

        with_manifest(path, change)
        assert ops.answer("backup", "verify", path)["ok"]
        ops.run("restore", path, "--data", top + "/new")
        with open(f"{r.path}/config") as own, open(f"{top}/new/{r.below}/config") as got:
            assert sorted(own.read().split("\n")) == sorted(got.read().split("\n"))
        assert not os.path.exists(mark)
        repos.fsck(f"{top}/new/{r.below}")
        # Nothing else that changes how Git works is accepted.
        for name in ("hooks/pre-receive", "info/attributes", "info/grafts", "objects/info/alternates", "shallow", "config.worktree"):
            bad = f"{top}/bad"
            shutil.copytree(path, bad)

            def add():
                file = f"{bad}/{r.below}/{name}"
                os.makedirs(os.path.dirname(file), exist_ok=True)
                with open(file, "w") as f:
                    f.write("x\n")
                with open(bad + "/manifest.json") as f:
                    m = json.load(f)
                m["files"].append({"path": f"{r.below}/{name}", "size": 0, "sha256": ""})
                with open(bad + "/manifest.json", "w") as f:
                    json.dump(m, f)

            with_manifest_after(bad, add)
            assert "does not belong to a repository" in ops.run("restore", bad, "--data", top + "/no", code=1), name
            assert not os.path.exists(top + "/no/" + r.below)
            shutil.rmtree(bad)

    return with_data(test, ("one",), format=format)


def the_format_of_phase_1():
    """tests/ops/phase1/backup was made by the program of phase 1."""
    with h.scratch() as top:
        path = shutil.copytree(HERE + "/phase1/backup", top + "/blood-source-20260101T000000000Z")
        for where, dirs, files in os.walk(path):
            os.chmod(where, 0o700)
        with open(path + "/manifest.json") as f:
            assert json.load(f)["format"] == 1
        assert ops.answer("backup", "verify", path)["ok"]
        ops.run("restore", path, "--data", top + "/new")
        ops.run("migrate", "--data", top + "/new")
        assert ops.answer("backup", top, "--data", top + "/new", "--keep", "1")["repositories"] == 0


if __name__ == "__main__":
    h.main([what_is_in_it, damage_is_found, verify_asks_git_and_the_database, what_a_push_replaced_is_missed, settings_of_a_backup_are_not_taken_over, the_format_of_phase_1])
