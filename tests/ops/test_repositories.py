"""Backups of repositories: beside pushes, with links to the backup before, and with damage."""

import json
import os
import random
import shutil
import stat
import subprocess
import threading
import time
import zlib

import harness as h
import ops
import repos
from test_kill import killed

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


def beside_pushes():
    """Pushes go on all the time. None is refused, and every backup is whole."""

    def test(top, data, there):
        stop, failed, times, busy = threading.Event(), [], [], threading.Event()

        def work(r, rng):
            n = 100
            try:
                while not stop.is_set():
                    n += 1
                    begin = time.monotonic()
                    what = rng.randrange(6)
                    if what == 0:
                        r.push("side", source="HEAD~1", force=True)
                    elif what == 1 and "refs/heads/side" in repos.refs(r.path):
                        r.push("side", source="", force=True)
                    else:
                        r.commit(n)
                        begin = time.monotonic()
                        r.push()
                    times.append((busy.is_set(), time.monotonic() - begin))
            except Exception as e:
                failed.append(e)

        threads = [threading.Thread(target=work, args=(r, random.Random(f"{h.SEED}-{r.name}"))) for r in there]
        for t in threads:
            t.start()
        count, end = 0, time.monotonic() + h.SECONDS
        while time.monotonic() < end or count < 3:
            before = {r.name: repos.refs(r.path)["refs/heads/main"] for r in there}
            busy.set()
            made = backup(top, data)
            busy.clear()
            assert made["repositories"] == len(there) and not made["damaged"], made
            assert ops.answer("backup", "verify", made["path"])["ok"]
            new = f"{top}/new{count}"
            ops.run("restore", made["path"], "--data", new)
            for r in there:
                path = repos.copy_checked(r, new)
                now = repos.refs(path)
                # What was there before it began is in it, and what the database says is there too.
                assert repos.git("-C", path, "merge-base", "--is-ancestor", before[r.name], now["refs/heads/main"]) == ""
                for target in r.table(new).values():
                    repos.git("-C", path, "cat-file", "-e", target)
            shutil.rmtree(new)
            count += 1
        stop.set()
        for t in threads:
            t.join()
        assert not failed, failed[0]
        during = [t for beside, t in times if beside]
        assert len(during) > 3, "no push ran beside a backup"
        for r in there:
            repos.fsck(r.path)
        return f"{count} backups, {len(times)} pushes, {len(during)} of them ended during one, the longest took {max(during):.2f} s"

    return with_data(test, ("one", "two", "three"))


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
        made = backup(top, data)
        path = f"{made['path']}/{one.below}"
        names = {os.path.relpath(f"{w}/{n}", path) for w, _, files in os.walk(path) for n in files}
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


def packs_are_stored_once():
    def test(top, data, there):
        one, two = there
        first = backup(top, data)
        one.commit(50)
        one.push()
        second = backup(top, data)
        assert first["linked"] == 0 < second["linked"], second
        for r in there:
            for n in repos.packs(r.path):
                a, b = (f"{m['path']}/{r.below}/objects/pack/{n}" for m in (first, second))
                if os.path.exists(a):
                    assert os.stat(a).st_ino == os.stat(b).st_ino and os.stat(a).st_nlink == 2
                else:
                    assert os.stat(b).st_nlink == 1
                assert os.stat(f"{r.path}/objects/pack/{n}").st_nlink == 1, "a backup shares a file with the server"
        # Without the first, the second is as good.
        third = backup(top, data, "--keep", "1")
        assert len(third["deleted"]) == 2
        assert ops.answer("backup", "verify", third["path"])["ok"]
        for r in there:
            repos.copy_checked(r, third["path"])
        # Damage in a shared file is damage in every backup that has it. The next one sees it and stores a new copy.
        name = repos.packs(two.path)[0]
        shared = f"{third['path']}/{two.below}/objects/pack/{name}"
        with open(shared, "r+b") as f:
            f.seek(20)
            f.write(b"\xa5\x5a\xa5")
        fourth = backup(top, data)
        fresh = f"{fourth['path']}/{two.below}/objects/pack/{name}"
        assert os.stat(fresh).st_ino != os.stat(shared).st_ino
        assert ops.answer("backup", "verify", fourth["path"])["ok"]
        assert not ops.answer("backup", "verify", third["path"], code=3)["ok"]
        # Another disk has no links to this one.
        os.mkdir(top + "/c")
        shutil.copytree(fourth["path"], top + "/c/" + os.path.basename(fourth["path"]))
        assert ops.answer("backup", top + "/c", "--data", data)["linked"] > 0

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


def a_damaged_repository_does_not_keep_the_others_out():
    def test(top, data, there):
        one, two = there
        whole = [backup(top, data)["path"] for _ in range(2)]
        victim = f"{one.path}/objects/pack/{repos.packs(one.path)[1]}"
        os.chmod(victim, 0o600)
        with open(victim, "r+b") as f:
            f.seek(30)
            f.write(b"\xa5" * 40)
        # The older backup still has the pack as it was, and that is what a later one takes.
        healed = backup(top, data)
        assert not healed["damaged"] and ops.answer("backup", "verify", healed["path"])["ok"]
        os.mkdir(top + "/c")
        made = ops.answer("backup", top + "/c", "--data", data, code=3)
        assert [d["name"] for d in made["damaged"]] == ["ann/one"] and made["repositories"] == 2, made
        repos.copy_checked(two, made["path"])
        text = ops.run("backup", top + "/c", "--data", data, "--keep", "1", code=3)
        assert "ann/one" in text and len(ops.finished(top + "/c")) == 2, text
        # A directory that is gone.
        shutil.rmtree(one.path)
        made = backup(top, data, "--keep", "1", code=3)
        assert made["deleted"] == [] and "missing" in made["damaged"][0]["reason"], made
        assert all(p in ops.finished(top + "/b") for p in whole)
        # It is said again, and the rest comes back.
        assert "ann/one" in ops.run("backup", "verify", made["path"], code=3)
        done = subprocess.run(ops.command("restore", made["path"], "--data", top + "/new"), capture_output=True, text=True)
        assert done.returncode == 0 and "damaged before the backup was made" in done.stderr and "ann/one" in done.stderr, done
        repos.copy_checked(two, top + "/new")

    return with_data(test)


@repos.in_each_format
def damage_since_the_last_backup(format):
    """Every way in which only the objects changed: the older backup may be the last whole one."""

    def lose_an_index(r):
        os.remove(f"{r.path}/objects/pack/{repos.packs(r.path)[0][:-5]}.idx")

    def lose_a_pack(r):
        for ending in ("pack", "idx", "rev"):
            os.remove(f"{r.path}/objects/pack/{repos.packs(r.path)[0][:-5]}.{ending}")

    def swap_loose(r):
        """A file that Git can unpack, with the content of another object."""
        ids = repos.git("-C", r.path, "rev-list", "--objects", "--no-object-names", "--filter=object:type=blob", "--filter-provided-objects", "main").split()
        path = f"{r.path}/objects/{ids[0][:2]}/{ids[0][2:]}"
        os.chmod(path, 0o600)
        with open(path, "wb") as f:
            f.write(zlib.compress(b"blob 3\0bad"))

    def change_a_new_pack(r):
        before = set(repos.packs(r.path))
        r.commit(60)
        r.push()
        new = f"{r.path}/objects/pack/{(set(repos.packs(r.path)) - before).pop()}"
        os.chmod(new, 0o600)
        with open(new, "r+b") as f:
            f.seek(os.path.getsize(new) // 2)
            byte = f.read(1)
            f.seek(-1, 1)
            f.write(bytes([byte[0] ^ 1]))

    def test(top, data, there):
        for r, harm in zip(there, (lose_an_index, lose_a_pack, swap_loose, change_a_new_pack)):
            if harm is swap_loose:
                # Every object gets a file of its own.
                for name in repos.packs(r.path):
                    pack = f"{r.path}/objects/pack/{name}"
                    shutil.move(pack, f"{top}/{name}")
                    for ending in ("idx", "rev"):
                        os.remove(f"{pack[:-5]}.{ending}")
                    with open(f"{top}/{name}", "rb") as f:
                        subprocess.run(["git", "-C", r.path, "unpack-objects", "-q"], stdin=f, check=True, env=repos.GIT)
            target = f"{top}/{harm.__name__}"
            os.mkdir(target)
            whole = ops.answer("backup", target, "--data", data)
            assert not whole["damaged"], whole
            harm(r)
            made = ops.answer("backup", target, "--data", data, "--keep", "1", code=3)
            assert [d["name"] for d in made["damaged"]] == [f"ann/{r.name}"] and made["deleted"] == [], (harm.__name__, made)
            assert ops.answer("backup", "verify", whole["path"])["ok"]
            shutil.rmtree(r.path)
            shutil.copytree(f"{whole['path']}/{r.below}", r.path)

    return with_data(test, ("one", "two", "three", "four"), format=format)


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


def many_blemishes_are_no_damage():
    """Git warns about every one of these commits, with more words than anybody keeps."""

    def test(top, data, there):
        r = there[0]
        new = "".join(f"commit refs/heads/main\ncommitter t <t@example.org> {10**9 + n} +0000\ndata 4\na\0b\n" + ("from refs/heads/main^0\n" if n == 0 else "") + "\n"
                      for n in range(600))
        repos.git("-C", r.work, "fast-import", "--quiet", stdin=new)
        r.push()
        done = subprocess.run(["git", "-C", r.path, "fsck", "--full"], capture_output=True, env=repos.GIT)
        assert done.returncode == 0 and len(done.stderr) > 40_000, done
        made = backup(top, data)
        assert not made["damaged"], made
        assert ops.answer("backup", "verify", made["path"])["ok"]

    return with_data(test, ("one",))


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


def killed_at_any_moment():
    """The database and the pushes go on. A backup with its name is whole, and so is a restore that looks finished."""

    def test(top, data, there):
        first = backup(top, data)
        before = {r.below: repos.refs(r.path) for r in there}
        kills, whole = [0, 0], [0, 0]
        end = time.monotonic() + h.SECONDS
        # A busy machine takes longer to get to a few kills.
        while time.monotonic() < end or (min(kills) <= 3 and time.monotonic() < end + 60):
            kills[0] += killed(("backup", top + "/b", "--data", data), random.random() * first["milliseconds"] / 800)
            new = top + "/new"
            kills[1] += killed(("restore", first["path"], "--data", new), random.random() * first["milliseconds"] / 800)
            if os.path.exists(new) and os.path.exists(h.database(new)) and not os.path.exists(new + "/restore-unfinished"):
                whole[1] += 1
                for r in there:
                    assert repos.refs(repos.copy_checked(r, new)) == before[r.below]
            shutil.rmtree(new, ignore_errors=True)
        for path in ops.finished(top + "/b"):
            assert ops.answer("backup", "verify", path)["ok"]
            whole[0] += 1
        for r in there:
            repos.fsck(r.path)
        assert min(kills) > 3, kills
        return f"kills of backup and restore: {kills}, whole ones: {whole}"

    return with_data(test)


def a_missing_git_makes_no_backup():
    def test(top, data, _):
        env = {"PATH": "/nonexistent"}
        done = subprocess.run(ops.command("backup", top + "/b", "--data", data), capture_output=True, text=True, env=env)
        assert done.returncode == 1 and "Could not find the program" in done.stderr and "No backup was made" in done.stderr, done
        assert ops.finished(top + "/b") + ops.partial(top + "/b") == []
        path = backup(top, data)["path"]
        done = subprocess.run(ops.command("backup", "verify", path), capture_output=True, text=True, env=env)
        assert done.returncode in (1, 3) and "Git" in done.stdout + done.stderr, done

    return with_data(test, ("one",))


if __name__ == "__main__":
    h.main([beside_pushes, killed_at_any_moment, what_is_in_it, packs_are_stored_once, damage_is_found, verify_asks_git_and_the_database,
            a_damaged_repository_does_not_keep_the_others_out, damage_since_the_last_backup, what_a_push_replaced_is_missed, many_blemishes_are_no_damage, settings_of_a_backup_are_not_taken_over, the_format_of_phase_1, a_missing_git_makes_no_backup])
