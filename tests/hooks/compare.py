#!/usr/bin/env python3
"""What a real Forgejo or Gitea sends for the steps of steps.py, beside what we send. Needs podman and a built hook_server.

    tests/hooks/compare.py record forgejo|gitea    plays the steps there, and writes what came to build/hooks-forgejo.json
    tests/hooks/compare.py with forgejo|gitea      plays them on ours, and prints where that differs from the file

Nothing here runs in CI. It looks at what a running server sends, and at none of its source.
"""

import http.client
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from git.world import World, environment, free_port  # noqa: E402
from hooks.steps import Play  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
IMAGES = {"forgejo": "codeberg.org/forgejo/forgejo:17.0.5-rootless", "gitea": "docker.gitea.com/gitea:28.5.0-rootless"}
SERVER = ROOT / "build" / "helpers" / "hook_server"
PEOPLE = ("ada", "bob", "carol", "dave")


def wait(what, seconds=30):
    end = time.monotonic() + seconds
    while True:
        try:
            if found := what():
                return found
        except (OSError, http.client.HTTPException):
            pass
        assert time.monotonic() < end, "it did not happen in time"
        time.sleep(0.1)


class Host:
    """What Play needs."""

    wait = staticmethod(wait)

    def __init__(self, address, tokens, home):
        self.address, self.tokens, self.home = address, tokens, home

    def ask(self, who, method, path, body=None, start="/api/v1/"):
        link = http.client.HTTPConnection(self.address, timeout=60)
        try:
            link.request(method, f"{start}{path}", body=json.dumps(body) if body is not None else None,
                         headers={"Authorization": f"token {self.tokens[who]}", "Content-Type": "application/json"})
            answer = link.getresponse()
            text = answer.read()
            assert answer.status < 400, (method, path, answer.status, text[:500])
            return json.loads(text) if text else None
        finally:
            link.close()

    def url(self, path, who):
        return f"http://{who}:{self.tokens[who]}@{self.address}/{path}"

    def git(self, *words, cwd):
        r = subprocess.run(["git", *words], cwd=cwd, env=environment(self.home), capture_output=True, encoding="utf-8", timeout=60)
        assert r.returncode == 0, (words[0], r.stderr)
        return r.stdout


class Forgejo(Host):
    """Or a Gitea, which has the same settings and commands."""

    name = "theirs"

    def __init__(self, image, home, receiver):
        port = free_port()
        self.program = "gitea" if "/gitea" in image else "forgejo"
        self.box, self.receiver = f"bs-hooks-{secrets.token_hex(4)}", receiver
        settings = {
            "security__INSTALL_LOCK": "true", "security__SECRET_KEY": secrets.token_hex(16), "webhook__ALLOWED_HOST_LIST": "loopback", "security__ALLOWED_HOST_LIST": "loopback", "database__DB_TYPE": "sqlite3",
            "server__HTTP_ADDR": "127.0.0.1", "server__HTTP_PORT": port, "server__ROOT_URL": f"http://127.0.0.1:{port}/", "server__DISABLE_SSH": "true",
            "service__DISABLE_REGISTRATION": "true", "actions__ENABLED": "false", "queue__TYPE": "channel", "queue__BATCH_LENGTH": 1, "log__LEVEL": "Warn",
        }
        subprocess.run(["podman", "run", "-d", "--rm", "--network=host", "--name", self.box, *(w for k, v in settings.items() for w in ("-e", f"{self.program.upper()}__{k}={v}")), image],
                       check=True, stdout=subprocess.DEVNULL)
        super().__init__(f"127.0.0.1:{port}", {}, home)
        try:
            wait(self.answers, 60)
            for who in PEOPLE:
                self.command("user", "create", "--username", who, "--email", f"{who}@example.org", "--password", secrets.token_hex(12), "--must-change-password=false",
                             *(["--admin"] if who == "ada" else []))
                self.tokens[who] = self.command("user", "generate-access-token", "--username", who, "--token-name", "t", "--scopes", "all", "--raw").split()[-1]
        except BaseException:
            self.close()
            raise

    def answers(self):
        link = http.client.HTTPConnection(self.address, timeout=5)
        link.request("GET", "/api/v1/version")
        return link.getresponse().status == 200

    def command(self, *words):
        r = subprocess.run(["podman", "exec", self.box, self.program, "admin", *words], capture_output=True, encoding="utf-8", timeout=60)
        assert r.returncode == 0, r.stdout + r.stderr
        return r.stdout

    def settle(self):
        """It says nowhere that all is sent, so this waits until nothing has come for a while."""
        there, since = -1, time.monotonic()
        while time.monotonic() - since < 0.8:
            if len(self.receiver.at()) != there:
                there, since = len(self.receiver.at()), time.monotonic()
            time.sleep(0.05)

    def restore(self, who, number):
        raise AssertionError("it cannot be restored there")

    def close(self):
        subprocess.run(["podman", "rm", "-f", "-t", "1", self.box], stdout=subprocess.DEVNULL)


class Ours(Host):
    """`w` is a World whose server runs."""

    name = "blood-source"

    def __init__(self, w):
        super().__init__(w.server.address, w.tokens, w.home)
        self.w = w

    def restore(self, who, number):
        self.ask(who, "POST", f"deleted-repositories/{number}/undelete", {}, "/api/blood-source/v1/")

    def settle(self):
        wait(lambda: self.w.query("SELECT (SELECT max(id) FROM events) <= (SELECT min(position) FROM event_consumers WHERE name IN ('hooks', 'merges'))"
                                  " AND NOT EXISTS (SELECT 1 FROM webhook_deliveries WHERE state = 'waiting')"
                                  # A push is seen when its task is there, and followed when that is done.
                                  " AND NOT EXISTS (SELECT 1 FROM tasks WHERE kind LIKE 'merge.%' AND (state = 'running' OR due_at <= CAST(unixepoch('subsec') * 1000 AS INTEGER) + 1000))") == [(1,)])


def plain(steps):
    return {name: [{"type": g.type, "event": g.event, "target": g.target, "headers": dict(g.headers), "json": g.json} for g in got] for name, got in steps.items()}


def flat(value, path=""):
    """Every field with its value, by its path."""
    if isinstance(value, dict) and value:
        return {k: v for name, inner in value.items() for k, v in flat(inner, f"{path}.{name}" if path else name).items()}
    if isinstance(value, list) and value:
        return {k: v for n, inner in enumerate(value) for k, v in flat(inner, f"{path}[{n}]").items()}
    return {path: value}


# What is another one on every server.
VARIES = re.compile(r"(^|[._])(id|created_at|updated_at|created|closed_at|merged_at|submitted_at|timestamp|last_login|avatar_url|merge_commit_sha)$|_at$")


def same(name, ours, theirs):
    if VARIES.search(name):
        return (ours is None) == (theirs is None)
    clean = lambda v: re.sub(r"[0-9a-f]{40}", "SHA", re.sub(r"http://127\.0\.0\.1:\d+", "SITE", v)) if isinstance(v, str) else v  # noqa: E731
    return clean(ours) == clean(theirs)


# Accounts and repositories look the same wherever they are, so one line about them is enough.
PLACES = [(re.compile(r"(^|.*\.)(owner|user|sender|pusher|organization|requested_reviewer|assignee|assignees\[\d+\]|requested_reviewers\[\d+\]|merged_by)\.(?=\w+$)"), "ACCOUNT."),
          (re.compile(r"(^|.*\.)(repository|repo|forkee)\.(?!owner$)"), "REPOSITORY.")]


def shared(kind, name):
    for pattern, word in PLACES:
        if pattern.match(name):
            return "", pattern.sub(word, name)
    return kind, re.sub(r"\[\d+\]", "[]", name)


def last(got):
    return str(got["json"].get("ref", "")).split("/")[-1]


def report(ours, theirs):
    """Prints what differs, each difference once, with the steps where it is."""
    seen = {}
    for step, there in theirs.items():
        here = ours.get(step, [])
        word = lambda all: [f"{g['type']}/{g['event']}:{g['json'].get('action', '')}" for g in all]  # noqa: E731
        if sorted(word(here)) != sorted(word(there)):
            print(f"{step}\n    ours   {', '.join(word(here)) or 'nothing'}\n    theirs {', '.join(word(there)) or 'nothing'}")
        for b in there:
            a = next((a for a in here if a["type"] == b["type"] and a["json"].get("action") == b["json"].get("action") and last(a) == last(b)), None)
            if not a:
                continue
            left, right = flat(a["json"]), flat(b["json"])
            for name in sorted(left.keys() | right.keys()):
                missing = object()
                x, y = left.get(name, missing), right.get(name, missing)
                if x is missing or y is missing or not same(name, x, y):
                    show = lambda v: "(not there)" if v is missing else json.dumps(v)[:90]  # noqa: E731
                    key = shared(b["type"], name)
                    seen.setdefault(key, []).append((step, show(x), show(y)))
    for step in ours.keys() - theirs.keys():
        print(f"{step}: only ours")
    print()
    for (kind, name), all in sorted(seen.items()):
        step, x, y = all[0]
        print(f"{kind} {name}  ours {x}  theirs {y}  [{len(all)}x, first: {step}]")


def main():
    from hooks.run import LOCAL, Receiver  # its tests are not run here
    if len(sys.argv) != 3 or sys.argv[1] not in ("record", "with") or sys.argv[2] not in IMAGES:
        sys.exit(__doc__)
    which, receiver = sys.argv[2], Receiver()
    kept = ROOT / "build" / f"hooks-{which}.json"
    with tempfile.TemporaryDirectory(prefix="bs-hooks-") as top:
        top = Path(top)
        (top / "clone").mkdir()
        if sys.argv[1] == "record":
            (top / "home").mkdir()
            host = Forgejo(IMAGES[which], top / "home", receiver)
            try:
                play = Play(host, receiver, top / "clone")
                play.all()
            finally:
                host.close()
            for step, why in play.trouble.items():
                print(f"{step}: {why}")
            kept.parent.mkdir(exist_ok=True)
            kept.write_text(json.dumps(plain(play.steps), indent=1, ensure_ascii=False))
            print(f"{sum(map(len, play.steps.values()))} payloads of {len(play.steps)} steps in {kept}")
        else:
            accounts.BINARY = Path(os.environ.get("BLOOD_SOURCE_HOOK_SERVER", SERVER)).resolve()
            w = World(top, people=PEOPLE, config=LOCAL, ssh=False)
            try:
                w.start(BLOOD_SOURCE_TEST_PACE="600")
                play = Play(Ours(w), receiver, top / "clone")
                report(plain(play.all()), json.loads(kept.read_text()))
            finally:
                w.close()
    receiver.close()


if __name__ == "__main__":
    main()
