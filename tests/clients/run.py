#!/usr/bin/env python3
"""The real clients against our server: every command of Forgejo's fj and Gitea's gt that touches something we have,
and the requests of T3 Code. What comes back is compared with what the official servers answered the same commands.

    tests/clients/run.py [binary] [name...]    the tests whose name contains one of the names

scripts/fetch-clients gets the clients. Without them the tests are skipped, or fail in CI. shapes.json has the names
and types of the fields, the statuses and the exit codes that compare.py saw at Forgejo 17.0.5 and Gitea 28.5.0, and
nothing else of them.
"""

import functools
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
from accounts import run as accounts  # noqa: E402
import steps  # noqa: E402
import world as worlds  # noqa: E402

HERE = Path(__file__).resolve().parent
CLIENTS = {name: accounts.ROOT / "build" / "clients" / name for name in ["gt", "fj"]}
SHAPES = HERE / "shapes.json"


def use(binary):
    if binary:
        accounts.BINARY = Path(binary).resolve()


class Ours:
    """Our server, with the same ways as compare.py has for the official ones."""

    def __init__(self, where, proxy):
        self.case = accounts.Case()
        self.case.dir, self.case.data = where, where / "data"
        self.server = None
        self.proxy = proxy
        self.case.admin("person", "create", "first", "--admin")
        self.server = accounts.Server(self.case.data, BLOOD_SOURCE_PUBLIC_URL=proxy.url)
        self.address = self.server.address

    def person(self, name, is_admin):
        self.case.admin("person", "create", name, "--email", f"{name}@example.com", *(["--admin"] if is_admin else []))
        return self.case.admin("token", "create", name, "--name", "t", "--scopes", "all").strip()

    def stop(self):
        self.server.stop()


def keep(kept, kind, step):
    """Adds the shape of a step to what shapes.json has."""
    kept["steps"][f"{kind}: {step.key}"] = {"exit": step.code, "asks": step.asks}
    for call in step.calls:
        if call.is_api and call.json is not None:
            place = f"{kind}: {call}"
            kept["answers"][place] = worlds.joined(kept["answers"].get(place), worlds.shape_of(call.json))


def write(kept):
    """Each object once: `#7` in place of one stands for the seventh in `objects`."""
    objects = {}

    def packed(shape):
        if isinstance(shape, list):
            return [packed(one) for one in shape]
        if not isinstance(shape, dict):
            return shape
        text = json.dumps({k: packed(v) for k, v in shape.items()})
        return f"#{objects.setdefault(text, len(objects))}"

    lines = lambda pairs: ",\n".join(f"  {json.dumps(k)}: {v}" for k, v in pairs)
    answers = lines([(k, json.dumps(packed(v))) for k, v in sorted(kept["answers"].items())])
    done = lines([(k, json.dumps(v)) for k, v in sorted(kept["steps"].items())])
    origin = ("What Forgejo 17.0.5 and Gitea 28.5.0 answered the commands of steps.py on their official images: names and types of fields, "
              "statuses and exit codes only. Written by compare.py --write")
    SHAPES.write_text(f'{{\n "origin": {json.dumps(origin)},\n "steps": {{\n{done}\n }},\n "answers": {{\n{answers}\n }},\n'
                      f' "objects": [\n  ' + ",\n  ".join(objects) + "\n ]\n}\n")


@functools.cache
def official():
    """What `write` wrote, with the objects back in their places."""
    kept = json.loads(SHAPES.read_text())

    def unpacked(shape):
        if isinstance(shape, list):
            return [unpacked(one) for one in shape]
        if isinstance(shape, dict):
            return {k: unpacked(v) for k, v in shape.items()}
        return unpacked(kept["objects"][int(shape[1:])]) if shape.startswith("#") else shape
    return {"steps": kept["steps"], "answers": {k: unpacked(v) for k, v in kept["answers"].items()}}


# What is different on purpose, or because we do not have it yet. docs/COMPATIBILITY.md explains it.

# Fields of answers, as `misfits` names them.
FIELDS = [
    r"\.errors is missing",
    # Parts of a repository that we do not have.
    r"units_map\.repo\.(actions|ext_issues|ext_wiki|packages|wiki) is missing",
]
# Requests that the clients make on the official servers only, because of an earlier answer.
ONLY_THERE = [
    r"GET token 200", r"GET repos/bob/tool/actions/runs\?.* 200",
    # There, the commands before starred and watched it.
    r"(GET|DELETE) user/starred/carol/gear 204", r"(GET|DELETE) repos/carol/gear/subscription 20[04]",
    r"DELETE repos/bob/tool/issues/comments/\{n\}/reactions 204",
    r"GET repos/bob/lathe 301",
    # The name of an asset is unique in its release here. gt adds the new one before it deletes the old one.
    r"POST repos/bob/tool/releases/\{n\}/assets 201",
    r"DELETE repos/bob/tool/releases/\{n\}/assets/\{n\} 204",
    # We answer 201, as Gitea does.
    r"POST repos/bob/tool/actions/variables/stage 204",
]
# Steps that need something only we have.
ONLY_OURS = [r"project view", r"--add-project"]

# Steps that end in another way.
OTHER_EXIT = [r"release upload CLOBBER"]


def allowed(text, patterns):
    return any(re.search(p, text) for p in patterns)


class Clients(unittest.TestCase):
    """Each group of commands on a new server."""

    maxDiff = None

    def drive(self, group, *kinds):
        proxy = worlds.Proxy()
        self.addCleanup(proxy.close)
        temporary = tempfile.TemporaryDirectory(prefix="blood-source-clients-")
        self.addCleanup(temporary.cleanup)
        server = Ours(Path(temporary.name).resolve(), proxy)
        self.addCleanup(server.stop)
        proxy.target = server.address
        world = worlds.World(server.case.dir, proxy, {p: server.person(p, p == "ada") for p in worlds.PEOPLE}, CLIENTS)
        world.fill()
        wrong = []

        def note(step, fine):
            if not fine:
                wrong.append(f"{step} did not end as it should")
            for kind in kinds:
                wrong.extend(f"{step.name}: {w}" for w in self.compared(step, kind))
        group(steps.Steps(world, "fj" if group in steps.FJ else "gt", note))
        self.assertEqual(wrong, [], "\n" + "\n\n".join(dict.fromkeys(wrong)))
        # No token in the log, whatever a client put into its request.
        with server.server.changed:
            log = json.dumps(server.server.lines)
        for token in world.tokens.values():
            self.assertNotIn(token, log)

    def compared(self, step, kind):
        """What is wrong about a step, compared with what the official server answered."""
        there = official()["steps"].get(f"{kind}: {step.key}")
        if there is None:
            return [] if allowed(step.name, ONLY_OURS) else [f"shapes.json does not have it for {kind}. Run compare.py --write"]
        out = []
        if not step.is_missing:
            if step.code != there["exit"] and not allowed(step.name, OTHER_EXIT):
                out.append(f"exit {step.code}, and {there['exit']} at {kind}")
            out += [f"{a} is missing, {kind} answers it" for a in there["asks"] if a not in step.asks and not allowed(a, ONLY_THERE)]
        for call in step.calls:
            shape = official()["answers"].get(f"{kind}: {call}")
            if call.is_api and shape is not None:
                out += [f"{call}: {m} at {kind}" for m in worlds.misfits(worlds.shape_of(call.json), shape) if not allowed(m, FIELDS)]
        return out


class Commands(Clients):
    fetching, why = threading.Lock(), None

    def setUp(self):
        """Gets the clients. Where they cannot be had, only CI fails."""
        with Commands.fetching:
            if Commands.why is None:
                Commands.why = ""
                if not all(c.is_file() for c in CLIENTS.values()):
                    r = subprocess.run([str(accounts.ROOT / "scripts" / "fetch-clients")], capture_output=True, encoding="utf-8", timeout=600)
                    Commands.why = "" if r.returncode == 0 else r.stderr.strip() or "scripts/fetch-clients failed"
        if Commands.why and os.environ.get("CI"):
            self.fail(Commands.why)
        if Commands.why:
            self.skipTest(Commands.why)


def one_test(group, *kinds):
    def test(self):
        self.drive(group, *kinds)
    test.__doc__ = group.__doc__
    return test


for group in steps.FJ:
    setattr(Commands, f"test_{group.__name__}", one_test(group, "forgejo"))
for group in steps.GT:
    setattr(Commands, f"test_{group.__name__}", one_test(group, "gitea"))


class T3Code(Clients):
    test_t3_code = one_test(steps.t3_code, "forgejo", "gitea")


if __name__ == "__main__":
    accounts.main(__name__)
