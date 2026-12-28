#!/usr/bin/env python3
"""An example server for the tests in the browser: people, organisations and repositories with a past.

Everything is made up. Every name, address and commit is an example, and the same each time, so that
two pictures of a page differ only where the page does. `Example(top)` makes it all in the directory
`top` and starts the server. With `big`, there is also ada/atlas, which has that many files.

    tests/web/example.py [--big FILES] [--history] BINARY

runs it until Ctrl+C, to look around in it, or for `npm run dev`.
"""

import argparse
import json
import signal
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from git.world import World  # noqa: E402
from web import example_history  # noqa: E402
from web import example_issues  # noqa: E402
from web import example_wiki  # noqa: E402
from web import source_example  # noqa: E402
from web import example_people  # noqa: E402
from web import example_releases  # noqa: E402
from web import example_settings  # noqa: E402

PEOPLE = {
    "ada": ("Ada Fox", "ada@example.org"),
    "bo": ("Bo Lind", "bo@example.org"),
    "cleo": ("Cleo Marsh", "cleo@example.org"),
}
# Somebody without an account here, and the agent of Ada.
STRANGER = ("Dana Whitlock", "dana@elsewhere.example")
AGENT = ("Mender", "mender@noreply.127.0.0.1")
# The time of the first commit: 3 March 2025, 09:00 UTC.
BEGIN = 1_740_992_400
HOUR = 3600
DAY = 24 * HOUR

LICENCE = """MIT License

Copyright (c) 2025 Ada Fox

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""

README = """# Engine

Moves fluid through a circuit and tells you when it does not.

## Build

```sh
make
./engine --circuit circuits/small.toml
```

| Part | What it does |
|---|---|
| `src/pump` | Keeps the pressure |
| `src/valve` | Opens and closes |
| `src/gauge` | Measures |

See [the notes on pressure](docs/pressure.md) first.
"""


class History:
    """Commits for `git fast-import`: quick to write, and the ids are the same each time."""

    def __init__(self):
        self.out, self.count, self.time, self.heads = [], 0, BEGIN, {}

    def commit(self, branch, who, message, files=(), gone=(), wait=DAY, base=None, merge=None):
        """`files` are pairs of a path and its content. `base` is the branch a new one begins at."""
        self.time += wait
        self.count += 1
        name, email = who
        person = f"{name} <{email}> {self.time} +0100"
        text = message.encode()
        lines = [f"commit refs/heads/{branch}\nmark :{self.count}\nauthor {person}\ncommitter {person}\ndata {len(text)}\n".encode(), text, b"\n"]
        parent = self.heads.get(branch) or self.heads.get(base)
        if parent:
            lines.append(f"from :{parent}\n".encode())
        if merge:
            lines.append(f"merge :{self.heads[merge]}\n".encode())
        for path in gone:
            lines.append(f"D {path}\n".encode())
        for path, content in files:
            data = content if isinstance(content, bytes) else content.encode()
            mode = "100755" if path.startswith("scripts/") else "100644"
            lines.append(f"M {mode} inline {path}\ndata {len(data)}\n".encode() + data + b"\n")
        self.out.append(b"".join(lines))
        self.heads[branch] = self.count
        return self.count

    def tag(self, name, who, message, branch="main"):
        text = message.encode()
        self.out.append(f"tag {name}\nfrom :{self.heads[branch]}\ntagger {who[0]} <{who[1]}> {self.time} +0100\ndata {len(text)}\n".encode() + text + b"\n")

    def light_tag(self, name, branch="main"):
        self.out.append(f"reset refs/tags/{name}\nfrom :{self.heads[branch]}\n\n".encode())

    def stream(self):
        return b"".join(self.out) + b"done\n"


def source(part, steps):
    """A file of code that grows with `steps`."""
    lines = [f"/// The {part} of the engine.", f"namespace engine.{part}", "", "pub struct State { pub level: u64, pub limit: u64 }", ""]
    for n in range(steps):
        lines += [f"/// Step {n + 1} of the {part}.", f"pub fn step_{n + 1}(s: State) -> State {{",
                  f"    let level = s.level.saturating_add({n * 7 + 3})", "    State { level: std.num.min(level, s.limit), limit: s.limit }", "}", ""]
    return "\n".join(lines)


def engine():
    ada, bo, cleo = PEOPLE["ada"], PEOPLE["bo"], PEOPLE["cleo"]
    h = History()
    h.commit("main", ada, "Begin with a pump that does nothing", [("README.md", "# Engine\n"), ("LICENSE", LICENCE), ("Makefile", "all:\n\tblood build\n"), ("src/pump/pump.blood", source("pump", 1))])
    h.commit("main", ada, "Keep the pressure between two limits", [("src/pump/pump.blood", source("pump", 3)), ("src/pump/limits.blood", source("limits", 2))])
    h.commit("main", bo, "Add valves", [("src/valve/valve.blood", source("valve", 4)), ("src/valve/spring.blood", source("spring", 2))])
    h.commit("main", ada, "Say what the engine does", [("README.md", README), ("docs/pressure.md", "# Pressure\n\nMeasure before the valve, never behind it.\n")])
    h.commit("main", cleo, "Measure with gauges", [("src/gauge/gauge.blood", source("gauge", 6)), ("src/gauge/scale.blood", source("scale", 3))], wait=3 * DAY)
    h.tag("v0.1.0", ada, "The first one that pumps\n")
    h.commit("main", STRANGER, "Correct a word in the notes", [("docs/pressure.md", "# Pressure\n\nMeasure before the valve, never behind it.\n\nA gauge that shows nothing is broken.\n")], wait=6 * DAY)
    h.commit("main", bo, "Close the valves when the power goes\n\nThe spring has to win against the highest pressure, so its\nstrength follows from the limits of the pump.", [("src/valve/valve.blood", source("valve", 7)), ("src/valve/spring.blood", source("spring", 5))])
    for n, part in enumerate(("filter", "heater", "alarm", "circuit")):
        h.commit("main", (ada, bo, cleo)[n % 3], f"Add the {part}", [(f"src/{part}/{part}.blood", source(part, 3 + n)), (f"tests/{part}_tests.blood", f"namespace engine.{part}\n\ntest \"the {part} starts\" {{ assert true }}\n")], wait=5 * DAY)
    h.commit("main", ada, "Describe a small and a large circuit", [("circuits/small.toml", "pumps = 1\nvalves = 4\nlimit = 120\n"), ("circuits/large.toml", "pumps = 12\nvalves = 96\nlimit = 180\n")])
    h.commit("feature/plasma", bo, "Try plasma instead of water", [("src/plasma/plasma.blood", source("plasma", 4))], base="main", wait=2 * DAY)
    h.commit("feature/plasma", bo, "Cool the plasma before it reaches a valve", [("src/plasma/plasma.blood", source("plasma", 6)), ("src/valve/valve.blood", source("valve", 8))])
    h.commit("main", AGENT, "Update the steps of the heater", [("src/heater/heater.blood", source("heater", 9))])
    h.commit("fix/alarm-delay", cleo, "Ring at once, not after a second", [("src/alarm/alarm.blood", source("alarm", 6))], base="main")
    h.commit("main", cleo, "Merge branch 'fix/alarm-delay'", [("src/alarm/alarm.blood", source("alarm", 6))], merge="fix/alarm-delay")
    h.tag("v0.2.0", ada, "Alarms that ring in time\n")
    h.light_tag("nightly")
    h.commit("main", ada, "Check everything with one script", [("scripts/check", "#!/bin/sh\nset -e\nblood check\nblood test\n"), (".editorconfig", "root = true\n"), (".gitignore", "build/\n")], wait=4 * DAY)
    h.commit("main", bo, "Name the largest circuit that was tested", [("docs/circuits.md", "# Circuits\n\nThe largest one that was tested has 12 pumps and 96 valves.\n"), ("docs/a file with blanks & signs #1.md", "# Names\n\nA name can hold almost anything.\n")])
    for n in range(24):
        name = ("release/0.1", "release/0.2", "docs/translation")[n] if n < 3 else f"bo/try-{n:02}"
        h.commit(name, bo, f"Work on {name}", [("NOTES", f"{name}\n")], base="main", wait=HOUR)
    return h.stream()


def small(title, who, files=()):
    h = History()
    h.commit("main", who, f"Begin with {title}", [("README.md", f"# {title}\n\nAn example.\n"), *files])
    h.commit("main", who, "Write down the next steps", [("TODO", "Everything else.\n")])
    return h.stream()


def large(files=60_000):
    """One commit with many files, in directories as programs have them."""
    h = History()
    parts = ("net", "fs", "mm", "drivers", "sound", "arch", "tools", "crypto")
    things = ("adapter", "buffer", "clock", "device", "entry", "frame", "gate", "handler")
    h.commit("main", PEOPLE["ada"], "Bring everything over", [
        (f"{parts[n % 8]}/{things[(n // 8) % 8]}_{n // 640}/{things[(n // 64) % 8]}_{n}.c", f"int id_{n};\n") for n in range(files)
    ])
    return h.stream()


# Who owns it, its name, what it is, whether it is private, and its commits.
REPOSITORIES = [
    ("ada", "engine", "Moves fluid through a circuit and tells you when it does not", False, engine),
    ("ada", "notes", "Only for me", True, lambda: small("Notes", PEOPLE["ada"])),
    ("ada", "workbench", "Nothing here yet", False, None),
    ("bo", "field-guide", "Which valve is which", False, lambda: small("Field guide", PEOPLE["bo"], [("valves/ball.md", "# Ball valve\n")])),
    ("blood-bank", "donors", "Appointments and stock of an example blood bank", False, lambda: small("Donors", PEOPLE["cleo"], [("src/stock.sql", "SELECT 1;\n")])),
    ("blood-bank", "ledger", "What came in and what went out", True, lambda: small("Ledger", PEOPLE["ada"])),
]


class Example(World):
    """The server with everybody and everything. `ada` administers it."""

    def __init__(self, top, big=0, config="", history=False, extras=True):
        super().__init__(top, people=("ada",), config=config, ssh=False, passwords=True)
        self.start()
        with ThreadPoolExecutor(2) as pool:
            for job in [pool.submit(self.add_person, name) for name in PEOPLE if name != "ada"]:
                job.result()
        for name, (full_name, _) in PEOPLE.items():
            self.ask(name, "PATCH", "user/settings", {"full_name": full_name})
        # The value of the cookie of each, for a browser.
        with ThreadPoolExecutor(2) as pool:
            self.sessions = dict(pool.map(lambda name: (name, self.sign_in(name)), PEOPLE))
        self.post("ada", "agents", {"name": "mender", "full_name": "Mender"})
        self.ask("ada", "POST", "orgs", {"username": "blood-bank", "full_name": "The Blood Bank", "visibility": "public"}, 201)
        for name, role in (("bo", "reader"), ("cleo", "writer")):
            self.post("ada", f"organisations/blood-bank/members/{name}", {"role": role}, "PUT")

        def people_and_settings():
            example_people.add(self, sys.modules[__name__])
            example_settings.add(self)
            example_issues.add(self, sys.modules[__name__])
            example_wiki.add(self)
            example_releases.add(self, sys.modules[__name__])

        with ThreadPoolExecutor(4) as pool:
            jobs = [pool.submit(lambda o=o, n=n, a=a, p=p, c=c: self.add(o, n, a, p, c and c())) for o, n, a, p, c in REPOSITORIES]
            if extras:
                jobs.append(pool.submit(source_example.add, self, sys.modules[__name__]))
                jobs.append(pool.submit(people_and_settings))
                if big:
                    jobs.append(pool.submit(lambda: self.add("ada", "atlas", "A large tree of files", False, large(big))))
            if history:
                jobs.append(pool.submit(example_history.add_to, self))
            for job in jobs:
                job.result()

    def sign_in(self, name):
        status, text, headers = self.raw("POST", "/api/blood-source/v1/session", json.dumps({"name": name, "password": accounts.PASSWORD}), Sec_Fetch_Site="same-origin")
        assert status < 300, (status, text)
        return headers["Set-Cookie"].split(";")[0].split("=", 1)[1]

    def people_for_browsers(self):
        return {name: {"cookie": f"blood_source={value}", "token": self.tokens[name]} for name, value in self.sessions.items()}

    def post(self, who, path, body, method="POST"):
        """Our own addresses, as the browser of `who` asks them."""
        status, text, _ = self.raw(method, "/api/blood-source/v1/" + path, json.dumps(body), Cookie="blood_source=" + self.sessions[who], Sec_Fetch_Site="same-origin")
        assert status < 400, (path, status, text)

    def add(self, owner, name, about, private, commits):
        who = owner if owner in self.tokens else "ada"
        where = "user/repos" if owner in self.tokens else f"orgs/{owner}/repos"
        self.ask(who, "POST", where, {"name": name, "description": about, "private": private}, 201)
        if not commits:
            return
        work = self.work / f"{owner}-{name}"
        self.git(None, "init", "-q", "--bare", "-b", "main", work)
        subprocess.run(["git", "-C", str(work), "fast-import", "--quiet", "--done"], input=commits, env=self.env(None, GIT_CEILING_DIRECTORIES=str(self.top)), check=True, timeout=120)
        address = self.url(f"{owner}/{name}.git", who, "http")
        self.git(who, "push", "-q", address, "refs/heads/main:refs/heads/main", cwd=work)
        refs = self.git(None, "for-each-ref", "--format=%(refname)", cwd=work).stdout.splitlines()
        if any(ref != "refs/heads/main" for ref in refs):
            self.git(who, "push", "-q", address, "refs/heads/*:refs/heads/*", "refs/tags/*:refs/tags/*", cwd=work)


def main():
    parse = argparse.ArgumentParser(description="Runs a server with examples until Ctrl+C.")
    parse.add_argument("--big", type=int, default=0, metavar="FILES", help="add ada/atlas, a repository with this many files")
    parse.add_argument("--history", action="store_true", help="add ada/strange, ada/pictures and ada/long, see example_history.py")
    parse.add_argument("binary", type=Path)
    said = parse.parse_args()
    accounts.BINARY = said.binary.resolve()
    # Whoever ends this wants the server and its data gone too.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    with tempfile.TemporaryDirectory(prefix="blood-source-example-") as top:
        w = Example(Path(top).resolve(), said.big, history=said.history)
        try:
            print(json.dumps({"address": f"http://{w.server.address}", "password": accounts.PASSWORD, "people": w.people_for_browsers()}, indent=2), flush=True)
            while w.server.process.poll() is None:
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass
        finally:
            w.close()


if __name__ == "__main__":
    main()
