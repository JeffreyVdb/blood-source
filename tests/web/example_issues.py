"""Issues, labels and milestones for the pages about them, in a server of example.py.

ada/circuits is there for these pages alone, with all that can happen to an issue. ada/engine and the
others stay without issues, so that the other tests count what they counted before. bo may write to
it, cleo may read and discuss, like anybody who is signed in.
"""

from concurrent.futures import ThreadPoolExecutor

from web.example_settings import EVIL, LONG, RIGHT_TO_LEFT, ask

HOME = "/api/v1/repos/ada/circuits"
OWN = "repos/ada/circuits"

LABELS = (
    ("bug", "cf0f27", "Something does not work"),
    ("idea", "ffc24d", "Could be better"),
    ("documentation", "17568c", "Only words"),
    ("part/pump", "1f6f63", ""),
    ("part/valve", "6f3f98", ""),
    ("priority/high", "8f0a20", "Before everything else"),
    ("priority/low", "cdcdcd", "When there is time"),
)

TEXT = """The valve at the end of the **large circuit** opens again as soon as the pressure falls below 80.

What I did:

1. Start `circuits/large.toml`
2. Wait until the gauge shows 120
3. Turn off the second pump

```sh
./engine --circuit circuits/large.toml --watch valve-7
```

| Pressure | Valve |
|---:|---|
| 120 | closed |
| 80 | open |

What is left to do:

- [x] Find out which spring it is
- [ ] Try a stronger one
- [ ] Write it down in the [notes](/ada/engine/src/branch/main/docs/pressure.md)

@bo, you built that one. See also #1.
"""

HOSTILE = f"""{EVIL}

[a link](javascript:alert(3)) <a href="javascript:alert(4)" onclick="alert(5)">another</a>

<style>body {{ display: none }}</style><iframe src="https://example.org"></iframe><form action="/x"><input name="q"></form>

<svg onload=alert(6)><math><mtext></form><form><mglyph><style></math><img src onerror=alert(7)>

- [ ] <b onmouseover=alert(8)>tick me</b>
"""

BUG_FORM = """name: Something is broken
description: The engine does something else than it should
title: "Broken: "
labels: [bug]
body:
  - type: markdown
    attributes:
      value: |
        Thank you for taking the time. **Look at the open issues first**, please.
  - type: input
    id: version
    attributes:
      label: Version
      description: What `engine --version` says
      placeholder: 0.2.0
    validations:
      required: true
  - type: dropdown
    id: circuit
    attributes:
      label: Circuit
      options: [Small, Large, My own]
    validations:
      required: true
  - type: textarea
    id: what
    attributes:
      label: What happened?
      placeholder: And what should have happened?
    validations:
      required: true
  - type: textarea
    id: log
    attributes:
      label: Log
      render: text
  - type: input
    id: words
    attributes:
      label: In a few words
    validations:
      # Some texts keep this busy for longer than anybody lives.
      regex: '^(\w+\s?)+$'
  - type: checkboxes
    id: rules
    attributes:
      label: Before you send it
      options:
        - label: I looked whether somebody else has [the same](https://example.org)
          required: true
        - label: I would like to repair it myself
"""

IDEA = """---
name: An idea
about: Something that could be better
title: ""
labels: idea
---

## What is missing?

## How would you use it?
"""

FILES = [
    ("README.md", "# Circuits\n\nAll circuits that were ever tried.\n"),
    (".forgejo/ISSUE_TEMPLATE/broken.yaml", BUG_FORM),
    (".forgejo/ISSUE_TEMPLATE/idea.md", IDEA),
    (".forgejo/ISSUE_TEMPLATE/mistake.yaml", "name: Half a form\ndescription: Not done yet\nbody:\n  - type: slider\n    attributes:\n      label: How bad?\n"),
    (".forgejo/ISSUE_TEMPLATE/config.yml", "blank_issues_enabled: true\ncontact_links:\n  - name: Ask a question\n    url: https://example.org/questions\n    about: Questions have their place elsewhere\n"),
]


class Issues:
    """What the browser of somebody does with the issues of ada/circuits."""

    def __init__(self, w, home=HOME):
        self.w, self.home = w, home

    def open(self, who, title, body="", **more):
        return ask(self.w, who, "POST", f"{self.home}/issues", {"title": title, "body": body, **more})["number"]

    def say(self, who, number, body):
        return ask(self.w, who, "POST", f"{self.home}/issues/{number}/comments", {"body": body})["id"]

    def change(self, who, number, **what):
        ask(self.w, who, "PATCH", f"{self.home.replace('/api/v1/', '/api/blood-source/v1/')}/issues/{number}", what)

    def do(self, who, method, path, body=None):
        return ask(self.w, who, method, f"{self.home}/{path}", body)


def add(w, example):
    h = example.History()
    h.commit("main", example.PEOPLE["ada"], "Begin with the circuits", FILES)
    w.add("ada", "circuits", "All circuits that were ever tried", False, h.stream())
    ask(w, "ada", "PUT", f"{HOME}/collaborators/bo", {"permission": "write"})
    it = Issues(w)

    label = {name: it.do("ada", "POST", "labels", {"name": name, "color": f"#{color}", "description": about, "exclusive": "/" in name})["id"] for name, color, about in LABELS}
    first = it.do("ada", "POST", "milestones", {"title": "The large circuit", "description": "Twelve pumps, **ninety-six** valves, and no leak for a week.", "due_on": "2030-05-01T00:00:00Z"})["id"]
    late = it.do("ada", "POST", "milestones", {"title": "Plasma", "description": "", "due_on": "2025-12-01T00:00:00Z"})["id"]
    old = it.do("ada", "POST", "milestones", {"title": "First drops", "description": ""})["id"]

    # The one with everything. It is number 2, so that it can speak of number 1.
    it.open("bo", "A gauge that shows nothing should ring the alarm", "At the moment it shows 0, and nobody notices.", labels=[label["idea"]], milestone=first)
    two = it.open("cleo", "Valve 7 opens again when the second pump stops", TEXT)
    it.do("ada", "PUT", f"issues/{two}/labels", {"labels": [label["bug"], label["part/valve"], label["priority/high"]]})
    it.change("ada", two, milestone=first, assignees=["bo"], due_date="2030-04-20")
    answer = it.say("bo", two, "It is the spring. The one for *small* circuits is in it:\n\n> strength = 80\n\nI have a stronger one here and will try it tomorrow.")
    it.do("ada", "POST", f"issues/comments/{answer}/reactions", {"content": "+1"})
    it.do("cleo", "POST", f"issues/comments/{answer}/reactions", {"content": "+1"})
    it.do("cleo", "POST", f"issues/comments/{answer}/reactions", {"content": "hooray"})
    it.do("bo", "POST", f"issues/{two}/reactions", {"content": "eyes"})
    it.change("cleo", two, title="Valve 7 opens again when the pressure falls")
    it.do("ada", "PUT", f"issues/{two}/labels", {"labels": [label["bug"], label["part/valve"], label["priority/low"]]})
    mistake = it.say("cleo", two, "With 90 it stays shut. With 100 it does too, but then it opens to late.")
    ask(w, "cleo", "PATCH", f"{HOME}/issues/comments/{mistake}", {"body": "With 90 it stays shut. With 100 it does too, but then it opens too late.\n\nSo 90 it is?"})
    it.change("ada", two, state="closed", close_reason="done")
    it.change("cleo", two, state="open")
    it.do("ada", "PUT", f"issues/{two}/labels", {"labels": [label["bug"], label["part/valve"], label["priority/high"]]})
    it.say("ada", two, "It leaked again this morning, so this is not over. @cleo, can you look at `valve-7.log`?")
    it.do("ada", "POST", f"issues/{two}/pin")

    three = it.open("evil", EVIL[:200], HOSTILE)
    it.say("evil", three, HOSTILE)
    four = it.open("noura", RIGHT_TO_LEFT + " " + "صمام الدائرة الكبيرة", "الصمام يفتح من جديد عندما ينخفض الضغط.\n\n- [ ] جرّب نابضًا أقوى")
    it.say("ada", four, "Thank you! #2 is about the same.")
    it.change("ada", four, state="closed", close_reason="duplicate")
    it.open("bo", "One very long title that says everything there is to say about a leak " * 3, "W" * 400, labels=[label["bug"]])
    for title, reason, milestone in (("Draw the first circuit", "done", old), ("Pump air instead", "not-planned", None), ("Ring at once, not after a second", "done", first), ("Name every pump", "done", first)):
        n = it.open("ada", title, "", **({"milestone": milestone} if milestone else {}))
        it.change("ada", n, state="closed", close_reason=reason)
    it.do("ada", "PATCH", f"milestones/{old}", {"state": "closed"})
    heated = it.open("cleo", "Water or plasma?", "Which one is better?")
    it.change("ada", heated, milestone=late)
    it.say("bo", heated, "Water.")
    it.do("ada", "PUT", f"issues/{heated}/lock", {"lock_reason": "too heated"})
    gone = it.open("bo", "A thought that went nowhere", "")
    it.do("ada", "DELETE", f"issues/{gone}")

    it.do("ada", "POST", f"issues/{two}/times", {"time": 5400})
    it.do("ada", "POST", f"issues/{two}/times", {"time": 1500, "user_name": "bo"})
    it.do("ada", "PATCH", f"issues/{two}", {"time_estimate": 14400})

    # The gauge has to be there first, and another one waits for the valve.
    it.do("ada", "POST", f"issues/{two}/dependencies", {"index": 1})
    it.do("ada", "POST", f"issues/{two}/blocks", {"index": heated})

    # A long one, for its missing parts. The labels between the comments are one line each.
    long = it.open("ada", "What every circuit says at night", "One line for each.")
    with ThreadPoolExecutor(4) as pool:
        for job in [pool.submit(it.say, ("ada", "bo", "cleo")[n % 3], long, f"Night {n + 1}: all quiet.") for n in range(230)]:
            job.result()

    # An organisation with labels of its own, and somebody who manages nothing there.
    ask(w, "ada", "POST", "/api/v1/orgs/blood-bank/labels", {"name": "urgent", "color": "#cf0f27", "description": "Today, not tomorrow"})
    ask(w, "ada", "PUT", f"{HOME}/collaborators/{LONG}", {"permission": "read"})
