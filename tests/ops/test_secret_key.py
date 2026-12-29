"""The key for secrets of webhooks, mirrors and Actions: made once, never replaced, and in every backup."""

import contextlib
import hashlib
import os
import shutil
import signal
import sqlite3
import stat
import subprocess
import time

import harness as h
import ops
from test_doctor import findings, problem
from test_durability import build_shim

LABEL = b"Blood Source: the name of a key\n"


@contextlib.contextmanager
def served(data, **env):
    """The real server, from when it listens. Ends it in an orderly way, and gives its log."""
    log = open(data + ".log", "a+b")
    start = log.seek(0, os.SEEK_END)
    process = subprocess.Popen(ops.command("serve", "--data", data, "--listen", "127.0.0.1:0"), stdout=log, stderr=log, env={"PATH": os.environ["PATH"], **env})
    lines = []

    def read():
        with open(data + ".log", "rb") as f:
            f.seek(start)
            lines[:] = f.read().decode().splitlines()
        return lines

    try:
        end = time.monotonic() + 30
        while not any("listening" in line for line in read()):
            assert process.poll() is None and time.monotonic() < end, lines
            time.sleep(0.02)
        yield lines
    finally:
        process.send_signal(signal.SIGTERM)
        assert process.wait(30) == 0, read()
        read()
        log.close()


def key_of(data):
    with open(data + "/secret-key", "rb") as f:
        return f.read()


def write_key(data, content):
    with open(data + "/secret-key", "wb") as f:
        f.write(content)
    os.chmod(data + "/secret-key", 0o600)


def webhook_with_secret(data, key):
    """A row as the server writes it, as far as the name of the key goes."""
    with contextlib.closing(sqlite3.connect(h.database(data))) as db, db:
        sealed = b"\1" + hashlib.sha256(LABEL + key).digest()[:8] + bytes(12 + 16 + 5)
        db.execute("INSERT INTO webhooks (kind, url, secret, events, created_at, updated_at) VALUES ('gitea', 'https://example.com/', ?, '[\"push\"]', 1, 1)", (sealed,))


def secret_of_actions(data, key):
    with contextlib.closing(sqlite3.connect(h.database(data))) as db, db:
        sealed = b"\1" + hashlib.sha256(LABEL + key).digest()[:8] + bytes(12 + 16 + 5)
        db.execute("INSERT INTO accounts (kind, name, name_key, created_at, updated_at) VALUES ('person', 'ann', 'ann', 1, 1)")
        db.execute(
            "INSERT INTO action_values (account_id, kind, name, sealed, created_at, updated_at) SELECT id, 'secret', 'NAME', ?, 1, 1 FROM accounts WHERE name = 'ann'",
            (sealed,),
        )


def made_once():
    with h.scratch() as top:
        data = top + "/data"
        with served(data) as lines:
            assert any("made the key" in line for line in lines), lines
        first = key_of(data)
        assert len(first) == 32 and first != bytes(32)
        assert stat.S_IMODE(os.stat(data + "/secret-key").st_mode) == 0o600
        assert os.listdir(data + "/tmp") == []
        with served(data) as lines:
            pass
        assert key_of(data) == first and not any("made the key" in line or first.hex() in line for line in lines), lines
        # Nothing needs it yet, so losing it does no harm.
        os.remove(data + "/secret-key")
        with served(data):
            pass
        assert key_of(data) != first
        # What a crash leaves in tmp is not taken for the key.
        os.remove(data + "/secret-key")
        with open(data + "/tmp/secret-key", "wb") as f:
            f.write(b"half")
        with served(data):
            pass
        assert len(key_of(data)) == 32 and os.listdir(data + "/tmp") == []


def the_key_must_survive_a_power_cut():
    """The disk fills when the key has its name but the directory has yet to be synced."""
    with h.scratch() as top:
        data = top + "/data"
        env = {"PATH": os.environ["PATH"], **build_shim(top), "SHIM_FAIL_DIR": data, "SHIM_FULL_IF": "secret-key"}
        command = ops.command("serve", "--data", data, "--listen", "127.0.0.1:0")

        def refused():
            done = subprocess.run(command, env=env, capture_output=True, text=True, timeout=30)
            assert done.returncode == 1 and "listening" not in done.stderr, done
            return done.stderr

        assert "secret-key" in refused()
        key = key_of(data)
        assert len(key) == 32
        refused()
        with open(top + "/log") as log:
            assert log.read().splitlines().count("failed " + data) == 2
        assert key_of(data) == key
        # The shim and the server append to one log, so their lines give the order of the two events.
        with served(data, LD_PRELOAD=env["LD_PRELOAD"], SHIM_LOG=data + ".log") as lines:
            listening = next(i for i, line in enumerate(lines) if "listening" in line)
            assert "synced " + data in lines[:listening], lines
            assert key_of(data) == key


def never_replaced():
    with h.scratch() as top:
        data = top + "/data"
        with served(data):
            pass
        key = key_of(data)
        webhook_with_secret(data, key)
        assert findings(data)["secret key"][0][0] == "ok"
        os.remove(data + "/secret-key")
        with served(data) as lines:
            assert any("webhooks with a secret are not sent" in line and "is missing" in line for line in lines), lines
        assert not os.path.exists(data + "/secret-key")
        problem(findings(data, code=3), "secret key", "is missing")
        for wrong, text in ((b"short", "damaged"), (b"", "damaged"), (bytes(range(32)), "another key")):
            write_key(data, wrong)
            with served(data) as lines:
                assert any("webhooks with a secret are not sent" in line and text in line for line in lines), lines
            assert key_of(data) == wrong
            problem(findings(data, code=3), "secret key", text)
        write_key(data, key)
        os.chmod(data + "/secret-key", 0o644)
        problem(findings(data, code=3), "secret key", "chmod 600")


def actions_need_it_too():
    with h.scratch() as top:
        data = top + "/data"
        with served(data):
            pass
        key = key_of(data)
        secret_of_actions(data, key)
        assert findings(data)["secret key"][0][0] == "ok"
        write_key(data, bytes(range(32)))
        problem(findings(data, code=3), "secret key", "another key")
        os.remove(data + "/secret-key")
        problem(findings(data, code=3), "secret key", "is missing")
        with served(data):
            pass
        assert not os.path.exists(data + "/secret-key")


def in_every_backup():
    with h.scratch() as top:
        data, there = top + "/data", top + "/b"
        os.mkdir(there)
        with served(data):
            pass
        key = key_of(data)
        webhook_with_secret(data, key)
        made = ops.answer("backup", there, "--data", data)
        with open(made["path"] + "/secrets/secret-key", "rb") as f:
            assert f.read() == key
        assert ops.answer("backup", "verify", made["path"])["ok"]
        ops.run("restore", made["path"], "--data", top + "/new")
        assert key_of(top + "/new") == key and stat.S_IMODE(os.stat(top + "/new/secret-key").st_mode) == 0o600
        assert findings(top + "/new")["secret key"][0][0] == "ok"
        # A byte of it that changed in the backup.
        broken = top + "/broken"
        shutil.copytree(made["path"], broken)
        with open(broken + "/secrets/secret-key", "r+b") as f:
            f.write(bytes([key[0] ^ 1]))
        assert not ops.answer("backup", "verify", broken, code=3)["ok"]


def lost_before_the_backup():
    """All else is still worth a backup, and an older one that has the key is not deleted for it."""
    with h.scratch() as top:
        data, there = top + "/data", top + "/b"
        os.mkdir(there)
        with served(data):
            pass
        key = key_of(data)
        webhook_with_secret(data, key)
        whole = ops.answer("backup", there, "--data", data)["path"]
        os.remove(data + "/secret-key")
        made = ops.answer("backup", there, "--keep", 1, "--data", data, code=3)
        assert "is missing" in str(made["damaged"]) and os.path.exists(whole), made
        assert "secrets" in ops.run("backup", "verify", made["path"], code=3)
        restored = ops.answer("restore", made["path"], "--data", top + "/new", code=0)
        assert "is missing" in str(restored), restored
        assert not os.path.exists(top + "/new/secret-key")
        problem(findings(top + "/new", code=3), "secret key", "is missing")


if __name__ == "__main__":
    h.main([made_once, the_key_must_survive_a_power_cut, never_replaced, actions_need_it_too, in_every_backup, lost_before_the_backup])
