"""What the commands say about a database that another directory shares, or that belongs to another
installation."""

import os
import shutil

import harness as h
import ops

SERVE = ["serve", "--listen", "127.0.0.1:0"]


def problems(data):
    return {f["check"]: f["what"] + " " + f["next"] for f in ops.answer("doctor", "--data", data, code=3)["findings"] if f["level"] == "problem"}


def a_shared_database_is_not_opened():
    with h.scratch() as top:
        data, there = top + "/data", top + "/b"
        acked = ops.filled(data, 3)
        os.mkdir(there)
        os.mkdir(top + "/away")
        database, away = h.database(data), top + "/away/file"
        os.link(database, away)
        for wanted in ("second name", "symbolic link"):
            before = ops.state(top)
            for words in (["migrate"], ["migrate", "--status"], ["backup", there], SERVE):
                text = ops.run(*words, "--data", data, code=1)
                assert wanted in text and "Stop every server" in text, text
            found = problems(data)
            assert set(found) == {"database"} and wanted in found["database"], found
            assert ops.state(top) == before, "a refusal changed something"
            if wanted == "second name":
                os.remove(database)
                os.symlink(away, database)
        os.replace(away, database)
        # Links to a backup are harmless: a restore copies.
        path = ops.answer("backup", there, "--data", data)["path"]
        shutil.copytree(path, top + "/linked", copy_function=os.link)
        assert ops.answer("backup", "verify", path)["ok"]
        ops.run("restore", path, "--data", top + "/new")
        assert h.run("start", top + "/new")[0] == 0
        h.check_ledger(top + "/new", acked)


def a_data_directory_that_is_a_link():
    with h.scratch() as top:
        acked = ops.filled(top + "/real", 3)
        os.symlink(top + "/real", top + "/data")
        os.mkdir(top + "/b")
        assert "nothing to do" in ops.run("migrate", "--status", "--data", top + "/data")
        assert "No problems found." in ops.run("doctor", "--data", top + "/data")
        path = ops.answer("backup", top + "/b", "--data", top + "/data")["path"]
        ops.run("restore", path, "--data", top + "/new")
        h.check_ledger(top + "/new", acked)


def another_installation_is_reported():
    with h.scratch() as top:
        data, other, there = top + "/data", top + "/other", top + "/b"
        ops.filled(data, 3)
        ops.filled(other, 3)
        os.mkdir(there)
        shutil.copyfile(h.database(other), h.database(data))
        found, named = h.instance(data)
        assert found != named
        before = ops.state(data)
        for words in (["migrate"], ["migrate", "--status"], ["backup", there], SERVE):
            text = ops.run(*words, "--data", data, code=1)
            assert found in text and named in text and "find out which database belongs here" in text, text
        assert ops.finished(there) + ops.partial(there) == []
        assert set(problems(data)) == {"installation"}
        with open(data + "/installation", "w") as f:
            f.write("something else")
        for words in (["migrate"], ["migrate", "--status"], SERVE):
            assert "is damaged" in ops.run(*words, "--data", data, code=1)
        # The database is sound. A backup of it is better than none.
        made = ops.answer("backup", there, "--data", data)
        assert len(made["notes"]) == 1 and "installation is damaged" in made["notes"][0], made
        assert ops.answer("backup", "verify", made["path"])["ok"]
        os.remove(data + "/installation")
        assert "nothing to do" in ops.run("migrate", "--status", "--data", data)
        ops.run("migrate", "--data", data)
        assert h.instance(data) == (found, found)
        assert before.keys() - ops.state(data).keys() == set()


if __name__ == "__main__":
    h.main([a_shared_database_is_not_opened, a_data_directory_that_is_a_link, another_installation_is_reported])
