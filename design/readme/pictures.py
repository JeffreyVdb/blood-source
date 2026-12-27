#!/usr/bin/env python3
"""Makes the pictures of README.md from the real program, on an example server.

    design/readme/pictures.py build/linux-x64/blood-source

People, agents and commits are made up, and end at the time it runs, so that a new picture never
says "1 year ago". It writes docs/screenshots/{hero,code,graph,agent,board,review}.webp and needs Chrome, the
packages of web/ and cwebp or ImageMagick.
"""

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
from accounts import run as accounts  # noqa: E402
from web import example  # noqa: E402

HOUR = 3600
ADA, BO = example.PEOPLE["ada"], example.PEOPLE["bo"]
MENDER = ("Mender", "mender@noreply.127.0.0.1")
SCOUT = ("Scout", "scout@noreply.127.0.0.1")

GAUGE = """//! Reads the pressure of a circuit, and says when it leaves its limits.
namespace tide.gauge

pub const HIGHEST: u32 = 180

pub enum Trouble { TooHigh { by: u32 }, Silent }

/// One reading. `None` means that the sensor did not answer.
pub struct Reading { circuit: str, level: Option<u32>, at: i64 }

/// The first thing that is wrong, or nothing.
pub fn check(r: Reading) -> Option<Trouble> {
    let level = match r.level {
        .Some(l) => l,
        .None => return .Some(.Silent),
    }
    if level <= HIGHEST { return .None }
    .Some(.TooHigh { by: level - HIGHEST })
}

test "a sensor that does not answer is trouble" {
    let r = Reading { circuit: "small".clone(), level: .None, at: 0 }
    assert check(r) is .Some(.Silent)
}
"""

README = """# Tide

Watches the pressure in a circuit and rings when it leaves its limits.

```blood
let trouble = tide.gauge.check(reading)
```
"""


def tide():
    h = example.History()
    h.time = int(time.time()) - 92 * HOUR
    first = example.source
    h.commit("main", ADA, "Begin with one gauge", [("README.md", "# Tide\n"), ("LICENSE", example.LICENCE), ("src/pump.blood", first("pump", 3))], wait=HOUR)
    h.commit("main", BO, "Add the valves", [("src/valve.blood", first("valve", 4))], wait=7 * HOUR)
    h.commit("main", ADA, "Say what it does", [("README.md", README), ("docs/limits.md", "# Limits\n\nNever above 180.\n")], wait=5 * HOUR)
    h.tag("v0.1.0", ADA, "The first one that rings\n")
    h.commit("fix/silent-sensor", MENDER, "Ring when a sensor does not answer", [("src/gauge.blood", first("gauge", 2))], base="main", wait=16 * HOUR)
    h.commit("main", BO, "Close the valves when the power goes", [("src/valve.blood", first("valve", 7))], wait=2 * HOUR)
    h.commit("fix/silent-sensor", MENDER, "Test the silent sensor", [("src/gauge.blood", GAUGE)], wait=HOUR)
    h.commit("main", ADA, "Merge branch 'fix/silent-sensor'", [("src/gauge.blood", GAUGE)], merge="fix/silent-sensor", wait=3 * HOUR)
    h.commit("docs/circuits", SCOUT, "Describe every circuit", [("docs/circuits.md", "# Circuits\n\nSmall and large.\n")], base="main", wait=14 * HOUR)
    h.commit("main", BO, "Ring at once, not after a second", [("src/alarm.blood", first("alarm", 5))], wait=4 * HOUR)
    h.commit("docs/circuits", SCOUT, "Correct two numbers", [("docs/circuits.md", "# Circuits\n\nSmall: 1 pump. Large: 12 pumps.\n")], wait=2 * HOUR)
    h.commit("main", ADA, "Merge branch 'docs/circuits'", [("docs/circuits.md", "# Circuits\n\nSmall: 1 pump. Large: 12 pumps.\n")], merge="docs/circuits", wait=6 * HOUR)
    h.tag("v0.2.0", ADA, "Alarms that ring in time\n")
    h.commit("main", ADA, "Check everything with one script", [("scripts/check", "#!/bin/sh\nset -e\nblood check\nblood test\n")], wait=17 * HOUR)
    h.commit("fourth-step", MENDER, "Try a longer pump", [("src/pump.blood", first("pump", 6))], base="main", wait=9 * HOUR)
    h.commit("main", BO, "Name the largest circuit that was tested", [("docs/limits.md", "# Limits\n\nNever above 180. Tested with 96 valves.\n")], wait=2 * HOUR)
    h.commit("fourth-step", MENDER, "Add a fourth step to the pump", [("src/pump.blood", first("pump", 4))], wait=HOUR)
    return h.stream()


# Title, labels, who does it, column, comments. The merge request of Mender comes after them.
ISSUES = [
    ("The pump stops after three steps", ["bug"], ["mender"], "In progress", 2),
    ("Ring only the alarm that is nearest", ["wish"], ["bo"], "Next", 3),
    ("Describe how to change a filter while the pump runs", ["docs"], ["scout"], "In progress", 1),
    ("Show the temperature of each heater", ["wish"], [], "Ideas", 4),
    ("Close valves in the order in which they were opened", ["safety"], ["ada", "bo"], "Next", 0),
    ("Keep the last ten measurements", ["wish"], [], "Ideas", 0),
    ("A silent sensor counts as zero", ["bug", "safety"], ["mender"], "Done", 1),
    ("Explain what a circuit is", ["docs"], ["scout"], "Done", 0),
]
LABELS = {"bug": "#cf0f27", "wish": "#17568c", "docs": "#1f6f63", "safety": "#3a0510"}


def work(world):
    """Issues on a board, and a merge request of an agent with the review of a person. Answers its number."""
    at, ours = "repos/ada/tide", "/api/blood-source/v1/repos/ada/tide"

    def own(who, method, path, body=None):
        status, text, _ = world.raw(method, f"{ours}/{path}", None if body is None else json.dumps(body), Authorization="token " + world.tokens[who])
        assert status < 400, (method, path, status, text)
        return json.loads(text) if text else None

    labels = {name: world.ask("ada", "POST", f"{at}/labels", {"name": name, "color": color}, 201)["id"] for name, color in LABELS.items()}
    columns = {}
    for name, color in (("Ideas", "#17568c"), ("Next", "#cf0f27"), ("In progress", "#ffc24d"), ("Done", "#1f6f63")):
        own("ada", "POST", "board/columns", {"name": name, "color": color, "done": name == "Done"})
    # The first three are those that every board begins with.
    begun = own("ada", "GET", "board")["columns"]
    for column in begun[:-4]:
        own("ada", "DELETE", f"board/columns/{column['id']}")
    for column in begun[-4:]:
        columns[column["name"]] = column["id"]
    for title, names, people, column, comments in ISSUES:
        number = world.ask("ada", "POST", f"{at}/issues", {"title": title, "labels": [labels[n] for n in names], "assignees": people}, 201)["number"]
        for n in range(comments):
            world.ask(("bo", "ada")[n % 2], "POST", f"{at}/issues/{number}/comments", {"body": ("I saw this, too.", "Then let us do it.")[n % 2]}, 201)
        own("ada", "PUT", f"board/cards/{number}", {"column": columns[column], "after": None, "before": None})
    number = world.ask("mender", "POST", f"{at}/pulls", {
        "head": "fourth-step", "base": "main", "title": "Add a fourth step to the pump",
        "body": "Three steps are not enough for a large circuit.\n\nCloses #1.\n\n- [x] Add the step\n- [x] Stay below the limit\n- [ ] Say it in the notes\n",
    }, 201)["number"]
    world.ask("ada", "POST", f"{at}/pulls/{number}/requested_reviewers", {"reviewers": ["bo"]}, 201)
    head = world.ask("ada", "GET", f"{at}/pulls/{number}")["head"]["sha"]
    for context, about in (("check", "Passed in 41 seconds"), ("test", "212 tests passed")):
        world.ask("ada", "POST", f"{at}/statuses/{head}", {"context": context, "state": "success", "description": about}, 201)
    world.ask("bo", "POST", f"{at}/pulls/{number}/reviews", {
        "event": "REQUEST_CHANGES", "body": "Good idea. One question before it goes in.",
        "comments": [{"path": "src/pump.blood", "new_position": 26, "body": "Why 24? The other steps add 17."}],
    }, 200)
    own("ada", "PUT", f"board/cards/{number}", {"column": columns["In progress"], "after": None, "before": None})
    return number


def shrink(source, target, quality="90"):
    if shutil.which("cwebp"):
        subprocess.run(["cwebp", "-quiet", "-sharp_yuv", "-q", quality, str(source), "-o", str(target)], check=True)
    else:
        subprocess.run(["magick", str(source), "-quality", quality, str(target)], check=True)


def main():
    parse = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parse.add_argument("binary", type=Path)
    parse.add_argument("--out", type=Path, default=ROOT / "docs/screenshots")
    parse.add_argument("--show", action="store_true", help="also print what the commands for agents say")
    said = parse.parse_args()
    accounts.BINARY = said.binary.resolve()
    with tempfile.TemporaryDirectory(prefix="blood-source-readme-") as top:
        # The small world of the tests, without the repositories that are there to be difficult.
        world = example.Example.__new__(example.Example)
        example.World.__init__(world, Path(top).resolve(), people=example.PEOPLE, config="", ssh=False, passwords=True)
        try:
            world.start()
            for name, (full_name, _) in example.PEOPLE.items():
                world.ask(name, "PATCH", "user/settings", {"full_name": full_name})
            world.sessions = {name: world.sign_in(name) for name in example.PEOPLE}
            for name, about in (("mender", "Fixes what the tests find"), ("scout", "Keeps the documentation true")):
                world.post("ada", "agents", {"name": name, "full_name": name.capitalize(), "description": about})
            world.add("ada", "tide", "Watches the pressure in a circuit and rings when it leaves its limits", False, tide())
            for name in ("bo", "mender", "scout"):
                world.ask("ada", "PUT", f"repos/ada/tide/collaborators/{name}", {"permission": "write"}, 204)
            number = world.ask("ada", "GET", "repos/ada/tide", None, 200)
            number = (number[1] if isinstance(number, tuple) else number)["id"]
            world.post("ada", "accounts/mender/tokens", {"name": "tide only", "scopes": ["write:repository"], "days": 30, "repositories": [number]})
            world.tokens["mender"] = world.admin("token", "create", "mender", "--name", "work", "--scopes", "all")
            number = work(world)
            if said.show:
                env = {"BLOOD_SOURCE_URL": f"http://{world.server.address}", "BLOOD_SOURCE_TOKEN": world.tokens["mender"], "BLOOD_SOURCE_REPOSITORY": "ada/tide", "PATH": "/usr/bin:/bin"}
                for words in (["waiting"], ["mr", "show", str(number)], ["mr", "diff", str(number)]):
                    print("$ blood-source", *words, flush=True)
                    subprocess.run([accounts.BINARY, *words], env=env, cwd=top)
            shots = Path(top) / "shots"
            asked = {"address": f"http://{world.server.address}", "cookie": f"blood_source={world.sessions['ada']}", "out": str(shots), "root": str(ROOT), "review": f"/ada/tide/pulls/{number}"}
            subprocess.run(["node", str(Path(__file__).with_name("pictures.mjs")), json.dumps(asked)], check=True, timeout=120)
            for name in ("hero", "code", "graph", "agent", "board", "review"):
                shrink(shots / f"{name}.png", said.out / f"{name}.webp")
                print(said.out / f"{name}.webp", (said.out / f"{name}.webp").stat().st_size, "bytes")
        finally:
            world.close()


if __name__ == "__main__":
    main()
