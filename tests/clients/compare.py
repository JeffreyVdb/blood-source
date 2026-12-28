#!/usr/bin/env python3
"""Runs the commands of steps.py against our server and against the official Forgejo and Gitea, and says what differs.

    tests/clients/compare.py [binary] [group...]    prints the differences
    tests/clients/compare.py --write [binary]       also writes shapes.json, from the official servers only

By hand, and not in CI: it needs rootless Podman and the two images below. fj talks to Forgejo and gt to Gitea.
What T3 Code sends goes to both.
Nothing of what the servers answer is kept but names of fields, their types, statuses and exit codes.
"""

import concurrent.futures
import difflib
import json
import secrets
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.request
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import run as clients  # noqa: E402
import steps  # noqa: E402
import world as worlds  # noqa: E402

FORGEJO = ("forgejo", "codeberg.org/forgejo/forgejo:17.0.5-rootless", "FORGEJO")
GITEA = ("gitea", "docker.gitea.com/gitea:28.5.0-rootless", "GITEA")
PASSWORD = "a good long password"


def podman(*words):
    r = subprocess.run(["podman", *words], capture_output=True, encoding="utf-8", timeout=120)
    if r.returncode:
        raise RuntimeError(f"podman {words[:3]}: {r.stderr or r.stdout}")
    return r.stdout.strip()


class Official:
    """One of the two, in a container of its own that goes away with it."""

    def __init__(self, kind, proxy):
        self.program, image, prefix = kind
        self.name = f"blood-source-clients-{self.program}-{secrets.token_hex(4)}"
        settings = {
            "security__INSTALL_LOCK": "true", "database__DB_TYPE": "sqlite3", "server__ROOT_URL": proxy.url + "/", "server__OFFLINE_MODE": "true",
            "server__DISABLE_SSH": "false", "picture__DISABLE_GRAVATAR": "true", "service__DISABLE_REGISTRATION": "true", "mailer__ENABLED": "false", "log__LEVEL": "Warn",
            "cron.update_checker__ENABLED": "false"}
        words = [w for k, v in settings.items() for w in ("--env", f"{prefix}__{k.replace('.', '_0X2E_')}={v}")]
        podman("run", "--detach", "--rm", "--name", self.name, "--publish", "127.0.0.1::3000", *words, image)
        self.address = podman("port", self.name, "3000/tcp").splitlines()[0]
        for _ in range(1500):
            try:
                urllib.request.urlopen(f"http://{self.address}/api/v1/version", timeout=5).read()
                break
            except OSError:
                time.sleep(0.2)
        else:
            self.stop()
            raise RuntimeError(f"{self.name} does not answer")

    def person(self, name, is_admin):
        self.do("user", "create", "--username", name, "--password", PASSWORD, "--email", f"{name}@example.com", "--must-change-password=false", *(["--admin"] if is_admin else []))
        return self.do("user", "generate-access-token", "--username", name, "--token-name", "t", "--scopes", "all", "--raw").split()[-1]

    def do(self, *words):
        return podman("exec", self.name, self.program, "admin", *words)

    def stop(self):
        podman("rm", "--force", "--time", "1", self.name)


def driven(group, kind=None):
    """The steps of a group, on our server or on one of the official ones."""
    proxy, server = worlds.Proxy(), None
    with tempfile.TemporaryDirectory(prefix="blood-source-clients-") as where:
        try:
            server = Official(kind, proxy) if kind else clients.Ours(Path(where), proxy)
            proxy.target = server.address
            world = worlds.World(Path(where), proxy, {p: server.person(p, p == "ada") for p in worlds.PEOPLE}, clients.CLIENTS)
            world.patience = 2 if kind else 0
            world.fill()
            wrong = []

            def note(step, fine):
                if kind is None and not fine:
                    wrong.append(step.name)
            try:
                group(steps.Steps(world, "fj" if group in steps.FJ else "gt", note))
            except Exception:
                traceback.print_exc()
            return world.steps, wrong
        finally:
            if server:
                server.stop()
            proxy.close()


def differences(ours, theirs, fields):
    """What to print about a step. What is wrong in an answer goes into `fields`, because many steps have the same."""
    out = []
    if ours.code != theirs.code:
        out.append(f"exit {ours.code}, not {theirs.code}")
    # gt asks several things at once, so the order says nothing.
    out += ["  - " + a for a in theirs.asks if a not in ours.asks] + ["  + " + a for a in ours.asks if a not in theirs.asks]
    for call in (c for c in ours.calls if c.is_api):
        other = next((c for c in theirs.calls if str(c) == str(call)), None)
        if not other:
            continue
        for found in worlds.misfits(worlds.shape_of(call.json), worlds.shape_of(other.json)):
            fields.setdefault(found, set()).add(str(call))
        for header in ["Link", "X-Total-Count", "Content-Type"]:
            if (header in call.headers) != (header in other.headers):
                fields.setdefault(f"header {header} is {'only here' if header in call.headers else 'missing'}", set()).add(str(call))
    a, b = (worlds.masked(s.said).splitlines() for s in (theirs, ours))
    if a != b and not ours.name.startswith("t3 "):
        out += ["    " + d.rstrip() for d in difflib.unified_diff(a, b, "theirs", "ours", n=0, lineterm="") if not d.startswith(("---", "+++", "@@"))][:24]
    return out


def report(name, ours, theirs, wrong):
    print(f"\n===== {name}: {len(ours)} steps, {len(theirs)} on the official server")
    fields = {}
    for a, b in zip(ours, theirs):
        found = differences(a, b, fields)
        if found or a.name in wrong:
            print(f"\n-- {a.name[:140]}{' (UNEXPECTED)' if a.name in wrong else ''}\n" + "\n".join(found))
    for found, places in sorted(fields.items()):
        print(f"\n   {found}\n      " + "\n      ".join(sorted(places)[:6]) + (f"\n      and {len(places) - 6} more" if len(places) > 6 else ""))


def main():
    words = sys.argv[1:]
    write = "--write" in words
    words = [w for w in words if w != "--write"]
    if words and words[0].startswith("-"):
        sys.exit(__doc__)
    clients.use(words[0] if words else None)
    groups = [g for g in steps.FJ + steps.GT + steps.T3 if len(words) < 2 or g.__name__ in words[1:]]
    pairs = [(g, kind) for g in groups for kind in (FORGEJO, GITEA) if g not in (steps.GT if kind is FORGEJO else steps.FJ)]
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        ours = {g: pool.submit(driven, g) for g in groups}
        theirs = {pair: pool.submit(driven, *pair) for pair in pairs}
    kept = {"steps": {}, "answers": {}}
    for group, kind in pairs:
        (mine, wrong), (official, _) = ours[group].result(), theirs[group, kind].result()
        report(f"{group.__name__} at {kind[0]}", mine, official, wrong)
        for step in official:
            clients.keep(kept, kind[0], step)
    if write:
        if len(words) > 1:
            sys.exit("--write needs all groups")
        clients.write(kept)


if __name__ == "__main__":
    main()
