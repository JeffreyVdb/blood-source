"""Stop backup, restore and migration at a specific sync, before the kernel confirms it."""

import os
import signal
import subprocess

import harness as h
import ops
from test_durability import build_shim


def killed(env, path, *words, at=1):
    done = subprocess.run(ops.command(*words), timeout=90, capture_output=True,
                          env={**env, "PATH": os.environ["PATH"], "SHIM_KILL": path, "SHIM_AT": str(at)})
    assert done.returncode == -signal.SIGKILL, (path, at, done)


def unfinished_copies_are_refused():
    with h.scratch() as top:
        env = build_shim(top)
        data, there, out = top + "/data", top + "/backups", top + "/out"
        acked = ops.filled(data)
        os.mkdir(there)
        killed(env, ".partial/database/blood-source.db", "backup", there, "--data", data)
        assert not ops.finished(there)
        [left] = ops.partial(there)
        assert "never finished" in ops.run("backup", "verify", left, code=3)
        assert "never finished" in ops.run("restore", left, "--data", out, code=1)
        backup = ops.answer("backup", there, "--data", data)["path"]
        assert ops.answer("backup", "verify", backup)["ok"]
        killed(env, out + "/blood-source.db", "restore", backup, "--data", out)
        assert os.path.exists(out + "/restore-unfinished")
        status, lines = h.run("start", out)
        assert status == 1 and "RestoreUnfinished" in lines[0], lines
        assert "did not finish" in ops.run("restore", backup, "--data", out, code=1)
        assert "did not finish" in ops.run("doctor", "--data", out, code=3)
        h.check_ledger(data, acked)


if __name__ == "__main__":
    h.main([unfinished_copies_are_refused])
