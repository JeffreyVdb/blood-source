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
        assert done["data"] == new and done["schema"] == 1, done
        assert sorted(os.listdir(new)) == ["blood-source.db", "lock"]
        assert ops.dump(new) == before[1]
        assert {k: v[2] for k, v in ops.state(top + "/b").items()} == {k: v[2] for k, v in before[0].items()}
        assert h.run("start", new) == (0, ["open from 1 to 1"])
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
        os.chmod(top + "/open", 0o777)
        assert "Everybody" in ops.run("restore", backup, "--data", top + "/open", code=1)
        assert os.listdir(top + "/open") == []
        assert "not a directory" in ops.run("restore", backup, "--data", backup + "/manifest.json", code=1)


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
    h.main([the_restored_directory_equals_the_original, only_an_empty_directory_is_filled, a_running_server_is_left_alone])
