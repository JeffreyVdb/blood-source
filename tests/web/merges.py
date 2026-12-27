"""An example server for merges.mjs: merge requests in every state they can be in, made with the API and the real git.

ada/engine is to look at: nothing there is changed by a test. Whoever changes something has a repository of its
own, see `simple`. ada/strange has names and texts as strange as they can be. bo may write everywhere, cleo reads
and has a fork. Run it to look around: `tests/web/merges.py BINARY`.
"""

import base64
import json
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from git.world import World  # noqa: E402
from web import example  # noqa: E402
from web.example_issues import HOSTILE  # noqa: E402
from web.example_settings import EVIL, RIGHT_TO_LEFT  # noqa: E402

ADA, BO, CLEO = (example.PEOPLE[name] for name in ("ada", "bo", "cleo"))
LONG = "averyveryverylongwordthatdoesnotendandhasnoplacewhereitcouldbebrokenintotwolines" * 3
LINES = [f"line {n}\n" for n in range(1, 61)]
STRANGE_FILE = "docs/a file with blanks & signs #1.md"
RTL_FILE = f"notes/{RIGHT_TO_LEFT}.txt"
STRANGE_BRANCH = "try/what's-$HOME-&-that;(really)"
# Each has a merge request 1 from `topic` into `main`, and belongs to one test.
SIMPLE = [
    "merge-now", "squash-it", "talk-here", "review-it", "two-windows", "keys-only", "reader", "race", "close-it", "branches",
    "facts", "phone", "new-one", "drafts", "outdated", "protect", "settings", "stale-tab", "edit-it", "switched-off", "restore",
]


def changed(changes):
    lines = list(LINES)
    for at, text in changes.items():
        lines[at - 1] = text + "\n"
    return "".join(lines)


def simple_history():
    h = example.History()
    h.commit("main", ADA, "Begin", [("README.md", "# An example\n"), ("a.txt", "".join(LINES)), ("b.txt", "one\ntwo\nthree\n")])
    h.commit("topic", BO, "Say the third line better\n\nIt was hard to understand.", [("a.txt", changed({3: "the third"}))], base="main")
    h.commit("topic", BO, "And the fortieth", [("a.txt", changed({3: "the third", 40: "the fortieth"})), ("new.txt", "this is new\n")])
    h.commit("clash", BO, "Say it otherwise", [("a.txt", changed({3: "number three"}))], base="main")
    h.commit("later", BO, "Something for later", [("later.txt", "later\n")], base="main")
    return h


def engine_history():
    h = example.History()
    source = example.source
    pump = source("pump", 6)
    h.commit("main", ADA, "Begin with a pump and a valve", [("README.md", example.README), ("src/pump/pump.blood", pump), ("src/valve/valve.blood", source("valve", 4))])
    h.commit("main", BO, "Measure with gauges", [("src/gauge/gauge.blood", source("gauge", 6))])
    h.commit("release/0.3", ADA, "Prepare 0.3", [("CHANGES.md", "# 0.3\n")], base="main")
    better = pump.replace("s.level.saturating_add(17)", "s.level.saturating_add(s.limit / 8)").replace("/// Step 5 of the pump.", "/// The last step but one. It waits until every valve is closed.")
    h.commit("pump/two-valves", BO, "Keep the pressure when two valves close at once\n\nThe step before the last one took a fixed amount. With two valves that was\nless than what comes back, so the pressure fell.", [("src/pump/pump.blood", better)], base="main")
    h.commit("pump/two-valves", BO, "Test it with a small and a large circuit", [("tests/pump_tests.blood", 'namespace engine.pump\n\ntest "two valves close at once" {\n    let s = State { level: 100, limit: 120 }\n    assert step_3(s).level == 115\n}\n'), ("circuits/two.toml", "pumps = 1\nvalves = 2\nlimit = 120\n")])
    h.commit("gauge/zero", CLEO, "A gauge that shows nothing is broken", [("src/gauge/gauge.blood", source("gauge", 7))], base="main")
    h.commit("heater/plasma", BO, "Try plasma instead of water", [("src/heater/heater.blood", source("heater", 4))], base="main")
    h.commit("valve/order", BO, "Close valves in the order in which they were opened", [("src/valve/valve.blood", source("valve", 4).replace("Step 2", "The second step"))], base="main")
    h.commit("docs/pressure", ADA, "Explain pressure", [("docs/pressure.md", "# Pressure\n\nMeasure before the valve.\n")], base="main")
    h.commit("release/fix-alarm", BO, "Ring at once", [("src/alarm/alarm.blood", source("alarm", 3))], base="release/0.3")
    h.commit("try/water", BO, "Heat water twice", [("src/water.blood", source("water", 2))], base="main")
    return h


def strange_history():
    h = example.History()
    long_file = "/".join(["a-directory-with-a-long-name"] * 6) + "/" + LONG[:120] + ".txt"
    h.commit("main", ADA, "Begin", [("README.md", "# Strange\n"), (STRANGE_FILE, "one\ntwo\n"), (RTL_FILE, "אחת\n"), (long_file, "x\n"), ("wide.txt", "short\n")])
    h.commit(STRANGE_BRANCH, BO, f"{EVIL} {LONG}\n\n{EVIL}", [(STRANGE_FILE, "one\n2\n<b>three</b>\n"), (RTL_FILE, "אחת\nשתיים \u202eabc\n"), (long_file, "y\n"), ("wide.txt", LONG * 4 + "\n")], base="main")
    h.commit("b/" + LONG[:150], BO, "Another", [("other.txt", "1\n")], base="main")
    return h


class Merges(example.Example):
    def __init__(self, top):
        World.__init__(self, top, people=example.PEOPLE, ssh=False, passwords=True)
        self.start()
        for name, (full_name, _) in example.PEOPLE.items():
            self.ask(name, "PATCH", "user/settings", {"full_name": full_name})
        self.sessions = {name: self.sign_in(name) for name in example.PEOPLE}
        with ThreadPoolExecutor(6) as pool:
            jobs = [pool.submit(self.simple, name) for name in SIMPLE]
            jobs += [pool.submit(self.engine), pool.submit(self.strange), pool.submit(self.empty), pool.submit(self.private_fork)]
            for job in jobs:
                job.result()

    # Small things

    def repository(self, name, history):
        """A repository with these commits. Answers what each branch is at."""
        self.add("ada", name, f"An example of merge requests: {name}", False, history.stream())
        self.ask("ada", "PUT", f"repos/ada/{name}/collaborators/bo", {"permission": "write"}, 204)
        words = self.git(None, "for-each-ref", "--format=%(objectname) %(refname:strip=2)", "refs/heads", cwd=self.work / f"ada-{name}").stdout
        return {branch: commit for commit, branch in (line.split(" ", 1) for line in words.splitlines())}

    def own(self, who, method, path, body=None):
        status, text, _ = self.raw(method, "/api/blood-source/v1/" + path, None if body is None else json.dumps(body), Authorization="token " + self.tokens[who])
        assert status < 400, (method, path, status, text[:500])
        return json.loads(text) if text else None

    def merge_request(self, who, name, head, title, body="", base="main", **more):
        return self.ask(who, "POST", f"repos/ada/{name}/pulls", {"head": head, "base": base, "title": title, "body": body, **more}, 201)["number"]

    def status(self, name, commit, context, state, description="", url=""):
        self.ask("ada", "POST", f"repos/ada/{name}/statuses/{commit}", {"context": context, "state": state, "description": description, "target_url": url}, 201)

    def talk(self, who, at, path, first, last, body, side="new", **more):
        return self.own(who, "POST", f"{at}/conversations", {"path": path, "side": side, "first": first, "last": last, "body": body, **more})["id"]

    # The repositories

    def simple(self, name):
        tips = self.repository(name, simple_history())
        number = self.merge_request("bo", name, "topic", "Say two lines better", "They were hard to understand.")
        assert number == 1
        at = f"repos/ada/{name}/pulls/1"
        if name == "protect":
            self.ask("ada", "POST", "repos/ada/protect/branch_protections", {"rule_name": "main", "required_approvals": 1, "enable_status_check": True, "status_check_contexts": ["build"]}, 201)
        if name in ("talk-here", "keys-only", "phone"):
            self.talk("ada", at, "a.txt", 3, 3, "Is this the third one?")
        if name == "outdated":
            self.talk("ada", at, "a.txt", 40, 40, "This line will change.")
            self.push_line(name, "topic", 40, "the fortieth again")
        if name == "facts":
            for label, color in (("bug", "#cf0f27"), ("idea", "#ffc24d")):
                self.ask("ada", "POST", "repos/ada/facts/labels", {"name": label, "color": color}, 201)
            self.ask("ada", "POST", "repos/ada/facts/milestones", {"title": "0.3"}, 201)
        return tips

    def private_fork(self):
        """ada/share-it is public, and Cleo has a private fork of it with a branch that nobody else can see."""
        self.repository("share-it", simple_history())
        self.ask("cleo", "POST", "repos/ada/share-it/forks", {"name": "quiet"}, 202)
        self.ask("cleo", "PATCH", "repos/cleo/quiet", {"private": True}, 200)
        self.quiet("hidden", "1")

    def quiet(self, branch, text):
        content = base64.b64encode(text.encode()).decode()
        self.ask("cleo", "POST", "repos/cleo/quiet/contents/hidden.txt", {"content": content, "branch": "main", "new_branch": branch, "message": "Something that is not known yet"}, 201)

    def push_line(self, name, branch, line, text):
        """Another commit on a branch, as somebody would push it."""
        there = self.ask("bo", "GET", f"repos/ada/{name}/contents/a.txt?ref={branch}")
        lines = base64.b64decode(there["content"]).decode().splitlines()
        lines[line - 1] = text
        content = base64.b64encode(("\n".join(lines) + "\n").encode()).decode()
        self.ask("bo", "PUT", f"repos/ada/{name}/contents/a.txt", {"content": content, "sha": there["sha"], "branch": branch, "message": f"Change line {line}"})

    def engine(self):
        tips = self.repository("engine", engine_history())
        labels = {}
        for name, color in (("bug", "#cf0f27"), ("safety", "#3a0510"), ("wish", "#17568c")):
            labels[name] = self.ask("ada", "POST", "repos/ada/engine/labels", {"name": name, "color": color}, 201)["id"]
        milestone = self.ask("ada", "POST", "repos/ada/engine/milestones", {"title": "0.3"}, 201)["id"]
        self.ask("ada", "POST", "repos/ada/engine/branch_protections", {
            "rule_name": "release/*", "required_approvals": 1, "enable_status_check": True, "status_check_contexts": ["build", "test (arm64)"], "block_on_rejected_reviews": True,
        }, 201)
        # 1 is the one with everything.
        self.merge_request("bo", "engine", "pump/two-valves", "Keep the pressure when two valves close at once", """The pressure fell below the limit when **two valves** closed in the same step.

- [x] Find the step
- [x] Correct it
- [ ] Say it in the notes

```sh
./engine --circuit circuits/two.toml
```
""", labels=[labels["bug"], labels["safety"]], milestone=milestone, assignees=["bo"], reviewers=["ada", "cleo"])
        at = "repos/ada/engine/pulls/1"
        self.ask("cleo", "POST", "repos/ada/engine/issues/1/comments", {"body": "I saw this with the large circuit, too."}, 201)
        first = self.talk("cleo", at, "src/pump/pump.blood", 22, 22, "Why an eighth? Could the limit be `0`?", pending=True)
        self.talk("cleo", at, "tests/pump_tests.blood", 3, 6, "One more with a limit below eight would be good.", pending=True)
        self.own("cleo", "POST", f"{at}/pending-review", {"verdict": "changes", "body": "Nearly there. Two questions about small limits."})
        self.own("bo", "POST", f"{at}/conversations/{first}/replies", {"body": "Then nothing is added, which is right: a pump without a limit does not run."})
        done = self.talk("ada", at, "circuits/two.toml", 2, 2, "Two is enough.")
        self.own("ada", "POST", f"{at}/conversations/{done}/resolve")
        self.own("ada", "POST", f"{at}/pending-review", {"verdict": "approve", "body": "Good. I ran it with the large circuit for an hour."})
        tip = tips["pump/two-valves"]
        self.status("engine", tip, "build", "success", "Built in 41 seconds", "https://ci.example.org/builds/118")
        self.status("engine", tip, "test (x64)", "success", "212 tests passed", "https://ci.example.org/builds/119")
        self.status("engine", tip, "test (arm64)", "pending", "Waiting for a machine")
        # 2: a draft. 3: conflicts. 4: failed. 5: merged. 6: against rules. 7: from a fork. 8: closed.
        self.merge_request("bo", "engine", "heater/plasma", "WIP: Try plasma instead of water", "Not sure about this one.", labels=[labels["wish"]])
        self.merge_request("bo", "engine", "valve/order", "Close valves in the order in which they were opened")
        self.merge_request("bo", "engine", "gauge/zero", "A gauge that shows nothing is broken", reviewers=["ada"])
        self.status("engine", tips["gauge/zero"], "build", "failure", "2 errors", "https://ci.example.org/builds/120")
        self.status("engine", tips["gauge/zero"], "lint", "warning", "1 warning")
        self.merge_request("ada", "engine", "docs/pressure", "Explain pressure", "For those who are new.")
        self.ask("ada", "POST", "repos/ada/engine/pulls/5/merge", {"Do": "merge"}, 200)
        self.ask("bo", "PUT", "repos/ada/engine/contents/src/valve/valve.blood", self.other_valve())
        self.merge_request("bo", "engine", "release/fix-alarm", "Ring at once", "The alarm waited for a second.", base="release/0.3", reviewers=["ada"])
        self.status("engine", tips["release/fix-alarm"], "build", "success")
        self.fork()
        self.merge_request("bo", "engine", "try/water", "Heat water twice")
        self.ask("bo", "PATCH", "repos/ada/engine/pulls/8", {"state": "closed"}, 201)

    def other_valve(self):
        there = self.ask("bo", "GET", "repos/ada/engine/contents/src/valve/valve.blood")
        text = base64.b64decode(there["content"]).decode().replace("Step 2", "Step two")
        return {"content": base64.b64encode(text.encode()).decode(), "sha": there["sha"], "branch": "main", "message": "Write numbers as words"}

    def fork(self):
        self.ask("cleo", "POST", "repos/ada/engine/forks", {"name": "engine"}, 202)
        where = self.work / "fork"
        self.git("cleo", "clone", "-q", self.url("cleo/engine.git", "cleo", "http"), where)
        (where / "docs").mkdir(exist_ok=True)
        (where / "docs/circuits.md").write_text("# Circuits\n\nThe largest one that was tested has 12 pumps.\n")
        self.git("cleo", "switch", "-q", "-c", "largest-circuit", cwd=where)
        self.git("cleo", "add", ".", cwd=where)
        self.git("cleo", "-c", "user.name=Cleo Marsh", "-c", "user.email=cleo@example.org", "commit", "-q", "-m", "Name the largest circuit that was tested", cwd=where)
        self.git("cleo", "push", "-q", "origin", "largest-circuit", cwd=where)
        self.merge_request("cleo", "engine", "cleo:largest-circuit", "Name the largest circuit that was tested", allow_maintainer_edit=True)

    def strange(self):
        self.repository("strange", strange_history())
        self.merge_request("bo", "strange", STRANGE_BRANCH, f"{EVIL} {LONG}"[:250], HOSTILE)
        at = "repos/ada/strange/pulls/1"
        self.talk("ada", at, STRANGE_FILE, 2, 3, HOSTILE)
        self.talk("ada", at, RTL_FILE, 2, 2, "\u202egnirts " + LONG)
        self.talk("ada", at, STRANGE_FILE, 2, 2, "The old one", side="old")
        head = self.ask("ada", "GET", "repos/ada/strange/pulls/1")["head"]["sha"]
        self.status("strange", head, f"{EVIL}{LONG}"[:200], "failure", LONG[:200], "https://ci.example.org/" + LONG)
        self.merge_request("bo", "strange", "b/" + LONG[:150], ".")

    def empty(self):
        self.repository("quiet", simple_history())
        # What waits for bo is of every kind, and nothing waits for cleo.
        self.ask("ada", "POST", "repos/ada/quiet/issues", {"title": "Write down how the example is made", "assignees": ["bo"]}, 201)


def main():
    example.accounts.BINARY = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory(prefix="blood-source-merges-") as top:
        w = Merges(Path(top).resolve())
        try:
            print(json.dumps({"address": f"http://{w.server.address}", "people": w.people_for_browsers(), "slow": ""}), flush=True)
            w.server.process.wait()
        except (KeyboardInterrupt, subprocess.TimeoutExpired):
            pass
        finally:
            w.close()


if __name__ == "__main__":
    main()
