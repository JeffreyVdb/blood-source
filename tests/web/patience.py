"""What a page does when finding something takes long: on a server that keeps nothing in memory, with a
Git that is slow for as long as somebody wants.

run.py calls `check` with such a server. patience.mjs looks at its pages.
"""

import json
import shutil
import time
import urllib.parse

from git.world import World
from web import example, example_history
from web.example_history import ADA, BO, DAY, Story
from web.history import change, get, page

API = "/api/blood-source/v1"
# In seconds. Longer than any page waits at first, and much shorter than a patient question does.
SLOW = 1
# The questions that a page waits for only a moment, by a word in them. How far two sides are apart is no
# such question: a comparison is nothing without it.
LONG = ("--topo-order", "--count", "--max-count=1\\ ", "last-modified", "blame", "diff-tree", "--contains", "ahead-behind")


def two_lines():
    """Two branches of 130 commits that take turns by date, and whose order in the graph is another. """
    s = Story()
    s.commit("main", ADA, "Begin", [("README.md", "# Two lines\n"), ("dir/a.txt", "1\n"), ("dir/b.txt", "1\n")])
    s.commit("other", BO, "Begin the other", [("other.txt", "0\n")], parents=["main"])
    for n in range(130):
        s.commit("main", ADA, f"One {n}", [("dir/a.txt", f"{n}\n" * 3)], wait=60)
        s.commit("other", BO, f"Two {n}", [("other.txt", f"{n}\n")], wait=60)
    s.commit("main", ADA, "Merge the other", [("other.txt", "129\n")], parents=["main", "other"])
    return s.stream()


class Forgetful(example.Example):
    def __init__(self, top):
        self.slow = top / "git-is-slow"
        git = top / "slow-git"
        git.write_text(f"""#!/bin/sh
if [ -e "{self.slow}" ]; then
    case " $* " in *" --left-right "*) ;; {"|".join(f'*{word}*' for word in LONG)}) sleep {SLOW} ;; esac
fi
exec "{shutil.which("git")}" "$@"
""")
        git.chmod(0o755)
        World.__init__(self, top, people=example.PEOPLE, config=f'[git]\nprogram = "{git}"\n[cache]\nmemory_mb = 0\n', ssh=False, passwords=True)
        self.start()
        self.sessions = {name: self.sign_in(name) for name in example.PEOPLE}
        self.add("ada", "lines", "Two lines", False, two_lines())
        example_history.add(self, "lines-256", "Two lines, with long ids", two_lines(), "sha256")


def slowly(w, path):
    """The first answer and the patient one, while Git is slow, and what each took in seconds."""
    w.slow.touch()
    try:
        answers = []
        for more in ("", ("&" if "?" in path else "?") + "patient=1"):
            begin = time.monotonic()
            answers.append((page(w, path + more), time.monotonic() - begin))
        return answers
    finally:
        w.slow.unlink()


def check(w):
    for repo in ("lines", "lines-256"):
        check_missing(w, f"/ada/{repo}")
        check_order(w, f"/ada/{repo}")
    check_names_like_ids(w)
    check_deleted_pages(w)


def check_missing(w, home):
    """The first answer comes at once and says what it lacks. The patient one has it itself: there is no
    cache that a third could take it from."""
    tip = page(w, home)["point"]["commit"]
    for path, names in (
        ("", ("last_commits", "commits")), ("/src/branch/main/dir", ("last", "last_commits")), ("/src/branch/main/dir/a.txt", ("last",)),
        ("/blame/branch/main/dir/a.txt", ("blame",)), (f"/commit/{tip}", ("branches", "tags", "diff")), ("/compare/other...main", ("diff",)),
    ):
        (first, took), (patient, _) = slowly(w, home + path)
        assert all(first[name] is None for name in names), (path, {name: first[name] for name in names})
        # Several of them wait one after the other, each for a short time.
        assert took < SLOW, (path, took)
        assert all(patient[name] is not None for name in names), (path, {name: patient[name] for name in names})
        quick = page(w, home + path)
        assert quick == patient, (path, "is another page when Git is quick")
    (first, _), (patient, _) = slowly(w, home + "/branches")
    at = {b["name"]: b["apart"] for b in first["items"]}
    assert at == {"main": None, "other": None}, at
    at = {b["name"]: b["apart"] for b in patient["items"]}
    assert at["main"] is None and at["other"]["ahead"] == 0 and at["other"]["behind"] == 131, at
    (first, _), (patient, _) = slowly(w, home + "/compare/other...main")
    assert first["complete"] and patient["complete"] and len(first["commits"]) == len(patient["commits"]) == 131, len(patient["commits"])


def check_order(w, home):
    """A list that began by date goes on by date, also when Git is quick again, and the other way round."""
    whole = {order: walk(w, home, begin) for order, begin in (("date", slowly(w, home + "/graph")[0][0]), ("graph", page(w, home + "/graph")))}
    assert whole["date"] != whole["graph"], "the example does not tell the orders apart"
    # While Git is slow, the graph goes on as one too, because the browser asks patiently.
    begin = page(w, home + "/graph")
    following = begin["next"]
    (first, _), (patient, _) = slowly(w, f"{home}/graph?at={following['at']}&skip={following['skip']}&order={following['order']}")
    assert not first["complete"] and not first["commits"], "a page of the graph came by date"
    assert [c["id"] for c in patient["commits"]] == whole["graph"][100:200]


def walk(w, home, answer):
    order = answer["next"]["order"]
    assert answer["graph"] == (order == "graph"), (answer["graph"], order)
    seen = [c["id"] for c in answer["commits"]]
    while answer["next"]:
        assert answer["next"]["order"] == order
        answer = page(w, f"{home}/graph?at={answer['next']['at']}&skip={answer['next']['skip']}&order={order}")
        seen += [c["id"] for c in answer["commits"]]
    assert len(seen) == len(set(seen)) == 263, (order, len(seen), len(set(seen)))
    return seen


def check_names_like_ids(w):
    """In a repository with long ids, 40 digits can be the start of one, or the name of a branch that moves."""
    repo, name = "/ada/lines-256", "c" * 40
    tip, other = (page(w, f"{repo}/commits/branch/{b}")["point"]["commit"] for b in ("main", "other"))
    assert page(w, f"{repo}/commit/{tip[:40]}")["commit"]["id"] == tip
    # The server lets nobody make such a branch, but Git does, and a repository can be brought here with one.
    work = w.work / "ada-lines-256"
    url = w.url("ada/lines-256.git", "ada", "http")
    for at in (tip, other):
        w.git("ada", "push", "-q", "--force", url, f"{at}:refs/heads/{name}", cwd=work)
        assert page(w, f"{repo}/src/branch/{name}")["point"]["commit"] == at
        status, _, _ = get(w, f"{API}/page{repo}/commit/{name}")
        assert status == 404, (at, status)
    for path in (f"files?commit={tip[:40]}", f"commit-count?commit={tip[:40]}", f"diff?head={tip[:40]}", f"files?commit={name}", f"commit-count?commit={name}"):
        status, text, _ = get(w, f"{API}/repos{repo}/{path}")
        assert status == 422, (path, status, text)
    w.git("ada", "push", "-q", url, f":refs/heads/{name}", cwd=work)


def check_deleted_pages(w):
    """All that were deleted can be reached, by page and by name, and brought back."""
    work, url = w.work / "ada-lines", w.url("ada/lines.git", "ada", "http")
    names = [f"old/{n:02}" for n in range(45)]
    w.git("ada", "push", "-q", url, *(f"main:refs/heads/{name}" for name in names), cwd=work)
    w.git("ada", "push", "-q", url, *(f":refs/heads/{name}" for name in names), cwd=work)
    seen, number = [], 1
    while True:
        answer = page(w, f"/ada/lines/branches?deleted={number}")
        assert answer["deleted_number"] == number and len(answer["items"]) == 2, answer["deleted_number"]
        seen += [b["name"] for b in answer["deleted"]]
        if not answer["deleted_more"]:
            break
        number += 1
    assert number == 3 and sorted(seen) == names, (number, len(seen))
    found = page(w, "/ada/lines/branches?q=OLD%2F07")
    assert not found["items"] and [b["name"] for b in found["deleted"]] == ["old/07"], found["deleted"]
    change(w, "POST", "/repos/ada/lines/branches", {"new_branch_name": "old/07", "old_ref_name": found["deleted"][0]["commit"]["id"]})
    found = page(w, "/ada/lines/branches?q=old/07")
    assert len(found["items"]) == 1 and not found["deleted"], found["deleted"]
    change(w, "DELETE", f"/repos/ada/lines/branches/{urllib.parse.quote('old/07', safe='')}")
    # A stranger may read the repository, and is not told what was deleted.
    answer = json.loads(get(w, f"{API}/page/ada/lines/branches", None)[1])
    assert answer["deleted"] == [] and not answer["deleted_more"], answer["deleted"]
