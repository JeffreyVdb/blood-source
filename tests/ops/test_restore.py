"""What a restore gives back, and the directories that it refuses."""

import os

import harness as h
import ops


def the_restored_directory_equals_the_original():
    with h.scratch() as top:
        data, new = top + "/data", top + "/some/where/new"
        acked = ops.filled(data)
        os.mkdir(top + "/b")
        backup = ops.answer("backup", top + "/b", "--data", data)["path"]
        before = ops.state(top + "/b"), ops.dump(data)
        schema = h.newest()
        # A backup on a medium that cannot be written, and a check that goes elsewhere.
        for where, _, _ in os.walk(backup):
            os.chmod(where, 0o500)
        os.chmod(top + "/b", 0o500)
        os.mkdir(top + "/tmp")
        try:
            if os.geteuid() != 0:
                assert "--tmp" in ops.run("backup", "verify", backup, code=1)
            assert ops.answer("backup", "verify", backup, "--tmp", top + "/tmp")["ok"]
            assert "inside the backup" in ops.run("backup", "verify", backup, "--tmp", backup + "/database", code=1)
            done = ops.answer("restore", backup, "--data", new)
        finally:
            for where, _, _ in os.walk(top + "/b"):
                os.chmod(where, 0o700)
        assert os.listdir(top + "/tmp") == [], "verify left something behind"
        assert done["data"] == new and done["schema"] == schema, done
        assert sorted(os.listdir(new)) == ["blood-source.db", "installation", "lock"]
        assert ops.dump(new) == before[1]
        assert len(set(h.instance(new) + h.instance(data))) == 1
        assert {k: v[2] for k, v in ops.state(top + "/b").items()} == {k: v[2] for k, v in before[0].items()}
        assert h.run("start", new) == (0, [f"open from {schema} to {schema}"])
        assert ops.dump(new) == before[1]
        h.check_ledger(new, acked)


def only_an_empty_directory_is_filled():
    with h.scratch() as top:
        data = top + "/data"
        ops.filled(data, 3)
        os.mkdir(top + "/b")
        backup = ops.answer("backup", top + "/b", "--data", data)["path"]
        before = ops.state(data)
        assert "is not empty" in ops.run("restore", backup, "--data", data, code=1)
        assert ops.state(data) == before
        for name in (".hidden", b"\xff"):
            os.makedirs(top + "/other", 0o700, exist_ok=True)
            path = os.path.join(os.fsencode(top + "/other"), os.fsencode(name))
            with open(path, "w"):
                pass
            assert "is not empty" in ops.run("restore", backup, "--data", top + "/other", code=1)
            os.remove(path)
        # A lock that nobody holds is no content.
        with open(top + "/other/lock", "w"):
            pass
        ops.run("restore", backup, "--data", top + "/other")
        os.mkdir(top + "/open")
        os.chmod(top + "/open", 0o720)
        assert "can change" in ops.run("restore", backup, "--data", top + "/open", code=1)
        assert os.listdir(top + "/open") == []
        with open(top + "/file", "w"):
            pass
        assert "not a directory" in ops.run("restore", backup, "--data", top + "/file", code=1)


def only_a_lock_of_ours_counts_as_empty():
    with h.scratch() as top:
        ops.filled(top + "/data", 3)
        os.mkdir(top + "/b")
        backup = ops.answer("backup", top + "/b", "--data", top + "/data")["path"]
        new, precious = top + "/new", top + "/precious"
        os.mkdir(new, 0o700)
        with open(precious, "w") as f:
            f.write("the only copy")

        def written(text):
            def make(path):
                with open(path, "w") as f:
                    f.write(text)
            return make

        makers = [lambda path: os.link(precious, path), lambda path: os.symlink(precious, path), os.mkfifo, written("notes"),
                  written("pid 1\n"), written("pid 1\nsince today\n"), written("pid 1\nsince 2026-12-27T09:30:00Z\nand more\n")]
        for make in makers:
            make(new + "/lock")
            before = ops.state(top)
            assert '"lock" is in it' in ops.run("restore", backup, "--data", new, code=1)
            assert ops.state(top) == before, "a refused restore changed something"
            os.remove(new + "/lock")
        written("pid 1\nsince 2026-12-27T09:30:00Z\n")(new + "/lock")
        ops.run("restore", backup, "--data", new)


def not_into_the_backup():
    with h.scratch() as top:
        ops.filled(top + "/data", 3)
        os.mkdir(top + "/b")
        backup = ops.answer("backup", top + "/b", "--data", top + "/data")["path"]
        os.symlink(backup, top + "/link")
        before = ops.state(top)
        for place in ("/new", "/database/a/b/c", "/database/../new"):
            for start in (backup, top + "/link"):
                assert "is inside the backup" in ops.run("restore", backup, "--data", start + place, code=1)
        assert ops.state(top) == before
        assert ops.answer("backup", "verify", backup)["ok"]
        # Beside it is fine.
        ops.run("restore", backup, "--data", backup + "-restored")


def an_unfinished_restore_shows_in_the_status():
    with h.scratch() as top:
        data = top + "/data"
        ops.filled(data, 3)
        with open(data + "/restore-unfinished", "w"):
            pass
        for words in (["migrate", "--status"], ["migrate"], ["serve", "--listen", "127.0.0.1:0"]):
            text = ops.run(*words, "--data", data, code=1)
            assert "did not finish" in text and "run the command again" not in text, text


def messages_name_each_thing_once():
    with h.scratch() as top:
        text = ops.run("backup", "verify", top + "/x", code=1)
        assert text.count(top + "/x") == 1 and "No such file or directory." in text, text
        ops.filled(top + "/data", 3)
        os.mkdir(top + "/b")
        backup = ops.answer("backup", top + "/b", "--data", top + "/data")["path"]
        text = ops.run("restore", backup, "--data", top + "/data", code=1)
        assert text.count("Nothing was") == 1, text


def a_lost_database_comes_back_as_the_message_says():
    with h.scratch() as top:
        data = top + "/data"
        acked = ops.filled(data)
        os.mkdir(top + "/b")
        backup = ops.answer("backup", top + "/b", "--data", data)["path"]
        os.remove(h.database(data))
        for words in (["migrate"], ["migrate", "--status"], ["backup", top + "/b"], ["serve", "--listen", "127.0.0.1:0"]):
            text = ops.run(*words, "--data", data, code=1)
            assert "is still there" in text and "blood-source restore" in text, text
        os.rename(data, top + "/old")
        ops.run("restore", backup, "--data", data)
        assert h.run("start", data) == (0, [f"open from {h.newest()} to {h.newest()}"])
        h.check_ledger(data, acked)


def a_running_server_is_left_alone():
    with h.scratch() as top:
        data = top + "/data"
        w = ops.server(data, "a", 1)
        os.mkdir(top + "/b")
        backup = ops.answer("backup", top + "/b", "--data", data)["path"]
        text = ops.run("restore", backup, "--data", data, code=1)
        assert f"in use by process {w.process.pid}" in text, text
        w.kill()
        h.check_ledger(data, h.acknowledged(w.lines))


if __name__ == "__main__":
    h.main([the_restored_directory_equals_the_original, only_an_empty_directory_is_filled, a_running_server_is_left_alone,
            only_a_lock_of_ours_counts_as_empty, not_into_the_backup, an_unfinished_restore_shows_in_the_status,
            messages_name_each_thing_once, a_lost_database_comes_back_as_the_message_says])
