#!/usr/bin/env python3
"""Makes the pictures of README.md from the real program, on an example server.

    design/readme/pictures.py build/linux-x64/blood-source

People, agents and commits are made up, and end at the time it runs, so that a new picture never
says "1 year ago". It writes docs/screenshots/{hero,code,graph,agent}.webp and needs Chrome, the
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
    h.commit("faster-start", MENDER, "Read the limits only once", [("src/pump.blood", first("pump", 6))], base="main", wait=9 * HOUR)
    h.commit("main", BO, "Name the largest circuit that was tested", [("docs/limits.md", "# Limits\n\nNever above 180. Tested with 96 valves.\n")], wait=2 * HOUR)
    h.commit("faster-start", MENDER, "Start in half the steps", [("src/pump.blood", first("pump", 4))], wait=HOUR)
    return h.stream()


def shrink(source, target, quality="90"):
    if shutil.which("cwebp"):
        subprocess.run(["cwebp", "-quiet", "-sharp_yuv", "-q", quality, str(source), "-o", str(target)], check=True)
    else:
        subprocess.run(["magick", str(source), "-quality", quality, str(target)], check=True)


def main():
    parse = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parse.add_argument("binary", type=Path)
    parse.add_argument("--out", type=Path, default=ROOT / "docs/screenshots")
    said = parse.parse_args()
    accounts.BINARY = said.binary.resolve()
    with tempfile.TemporaryDirectory(prefix="blood-source-readme-") as top:
        # The small world of the tests, without the repositories that are there to be difficult.
        world = example.Example.__new__(example.Example)
        example.World.__init__(world, Path(top).resolve(), people=example.PEOPLE, config="", ssh=False)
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
            shots = Path(top) / "shots"
            asked = {"address": f"http://{world.server.address}", "cookie": f"blood_source={world.sessions['ada']}", "out": str(shots), "root": str(ROOT)}
            subprocess.run(["node", str(Path(__file__).with_name("pictures.mjs")), json.dumps(asked)], check=True, timeout=120)
            for name in ("hero", "code", "graph", "agent"):
                shrink(shots / f"{name}.png", said.out / f"{name}.webp")
                print(said.out / f"{name}.webp", (said.out / f"{name}.webp").stat().st_size, "bytes")
        finally:
            world.close()


if __name__ == "__main__":
    main()
