#!/usr/bin/env python3
"""Exercise the daily path through a private repository in Chrome."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from accounts import run as accounts  # noqa: E402
from git.world import World  # noqa: E402


def main():
    accounts.BINARY = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory(prefix="bs-web-") as top:
        w = World(top, people=("ada", "bob"), passwords=True, ssh=False,
                  config='[webhooks]\nallowed_hosts = "127.0.0.1"\n[mirrors]\nallow_http = "yes"\n')
        try:
            w.start(BLOOD_SOURCE_SSH_HOST="ssh.here.test")
            w.create("engine", "ada")
            w.create("copy", "ada")
            here = w.make()
            w.git(None, "switch", "-c", "topic", cwd=here)
            tip = w.commit(here, "Check the valve")
            w.git("ada", "push", w.url("ada/engine.git", "ada", "http"), "main", "topic", cwd=here)
            repo = "repos/ada/engine"
            issue = w.ask("ada", "POST", f"{repo}/issues", {"title": "Replace the valve"}, 201)
            w.ask("ada", "PUT", f"{repo}/collaborators/bob", {"permission": "read"})
            mr = w.ask("ada", "POST", f"{repo}/pulls", {"head": "topic", "base": "main", "title": "Repair the pump"}, 201)
            env = dict(os.environ, SITE=f"http://{w.server.address}", PASSWORD=accounts.PASSWORD, BOB=w.tokens["bob"], TOKEN=w.tokens["ada"], ISSUE=str(issue["number"]), MR=str(mr["number"]))
            subprocess.run(["node", "--test", HERE / "daily.mjs"], env=env, check=True, timeout=180)
            assert w.ask("ada", "GET", f"{repo}/pulls/{mr['number']}")["merged"]
            assert w.ask("ada", "GET", repo)["description"] == "Pump and valve"
            assert [one["login"] for one in w.ask("bob", "GET", f"{repo}/stargazers")] == ["ada"]
            w.git("ada", "fetch", w.url("ada/engine.git", "ada", "http"), "main", cwd=here)
            w.git(None, "merge-base", "--is-ancestor", tip, "FETCH_HEAD", cwd=here)
            copied = w.git("ada", "ls-remote", w.url("ada/copy.git", "ada", "http"), "refs/heads/main").stdout.split()[0]
            assert copied == w.git(None, "rev-parse", "FETCH_HEAD", cwd=here).stdout.strip()
            assert not w.server.problems(), w.server.problems()
        finally:
            w.close()


if __name__ == "__main__":
    main()
