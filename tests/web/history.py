"""What the server answers about commits, diffs, comparisons, branches and tags, on both kinds of ids.

run.py calls `check` with the example of example_history.py. history.mjs looks at the pages.
"""

import json
import urllib.parse

API = "/api/blood-source/v1"


def get(w, path, who="ada"):
    more = {"Cookie": "blood_source=" + w.sessions[who]} if who else {}
    status, body, headers = w.raw("GET", path, None, **more)
    return status, body if isinstance(body, str) else body.decode(), headers


def page(w, path, who="ada"):
    status, text, _ = get(w, f"{API}/page{path}", who)
    assert status == 200, (path, status, text[:300])
    return json.loads(text)


def commits(w, repo):
    return {c["subject"]: c for c in page(w, f"/ada/{repo}/graph?patient=1")["commits"]}


def check(w):
    for repo, length in (("strange", 40), ("strange-256", 64)):
        all_commits = check_history(w, repo, length)
        check_commit(w, repo, all_commits)
        check_beside(w, repo, all_commits, length)
        check_comparisons(w, repo, all_commits)
    check_pages(w)
    check_deleted(w)
    check_pictures(w)


def check_history(w, repo, length):
    answer = page(w, f"/ada/{repo}/graph?patient=1")
    at = {c["id"]: n for n, c in enumerate(answer["commits"])}
    assert len(at) == 28 and all(len(i) == length for i in at), len(at)
    for c in answer["commits"]:
        for parent in c.get("parents", []):
            assert at[parent] > at[c["id"]], "a parent comes before its child"
    assert answer["graph"] and answer["complete"] and answer["next"] is None, answer
    assert answer["trunk"]["name"] == "main" and answer["trunk"]["is_tip"], answer["trunk"]
    named = {(r["kind"], r["name"]) for c in answer["commits"] for r in c.get("refs", [])}
    assert {("tag", "v1.0.0"), ("tag", "nightly"), ("branch", "x/<img/src=x/onerror=alert(1)>")} <= named, named
    moved = page(w, f"/ada/{repo}/commits/branch/main/src/new%20name.txt?patient=1")
    assert [c.get("path") for c in moved["commits"]][-1] == "old name.txt", moved["commits"]
    return {c["subject"]: c for c in answer["commits"]}


def check_commit(w, repo, all_commits):
    one = all_commits["Change every kind of file at once"]
    full = page(w, f"/ada/{repo}/commit/{one['id']}?patient=1")
    assert page(w, f"/ada/{repo}/commit/{one['id'][:12]}")["commit"]["id"] == one["id"]
    people = [t["person"]["name"] for t in full["commit"]["trailers"] if t.get("person")]
    assert people == ["Ada Fox", "Dana <img src=x onerror=alert(1)>", "Cleo Marsh"], people
    kinds = {(f.get("new") or f["old"])["path"]: (f["kind"], f["state"]) for f in full["diff"]["files"]}
    assert kinds["src/new name.txt"] == ("renamed", "here") and kinds["table.csv"] == ("modified", "large"), kinds
    assert "v1.1.0" in full["tags"]["names"] and "main" in full["branches"]["names"], full["tags"]
    # Forgejo has these addresses. They are text that no browser takes for a page.
    for end, begin in ((".diff", "diff --git "), (".patch", "From " + one["id"])):
        status, text, headers = get(w, f"/ada/{repo}/commit/{one['id']}{end}")
        kind = headers["Content-Type"]
        assert status == 200 and text.startswith(begin) and kind.startswith("text/plain"), (end, status, kind, text[:80])
    status, text, _ = get(w, f"/ada/{repo}/commit/{one['id']}")
    assert status == 200 and "<!doctype html>" in text.lower(), (status, text[:100])


def check_beside(w, repo, all_commits, length):
    """More of a diff: a file of it, the lines between, and what is wrong with a question."""
    one = all_commits["Change every kind of file at once"]
    base = one["parents"][0]
    beside = f"{API}/repos/ada/{repo}"
    ask = f"{beside}/diff-file?head={one['id']}&base={base}"
    status, text, _ = get(w, f"{ask}&path=table.csv")
    table = json.loads(text)
    assert status == 200 and table["state"] == "here" and sum(len(h["lines"]) for h in table["hunks"]) == 3000, (status, text[:200])
    status, text, _ = get(w, f"{ask}&path=src/new%20name.txt&old=old%20name.txt")
    assert status == 200 and json.loads(text)["similarity"] == 100, (status, text[:200])
    status, text, _ = get(w, f"{beside}/diff?head={one['id']}&base={base}&from=9")
    assert status == 200 and len(json.loads(text)["files"]) == 1, (status, text[:200])
    blob = next(f["new"]["id"] for f in json.loads(get(w, f"{beside}/diff?head={one['id']}&base={base}")[1])["files"] if f.get("new", {}).get("path") == "src/pump.blood")
    status, text, _ = get(w, f"{beside}/file-lines?blob={blob}&path=src/pump.blood&from=8&to=10")
    lines = json.loads(text)
    assert status == 200 and lines["from"] == 8 and len(lines["code"]["lines"]) == 3, (status, text[:200])
    for question, expected in (
        ("diff", 422), (f"diff?head={one['id'][:10]}", 422), (f"diff?head={'0' * length}", 404), (f"diff-file?head={one['id']}&base={base}&path=nothing", 404),
        (f"diff-file?head={one['id']}&base={base}", 422), ("file-lines?blob=main&path=a", 422), (f"file-lines?blob={one['id']}&path=a", 422), (f"file-lines?blob={'0' * length}&path=a", 404),
    ):
        status, text, _ = get(w, f"{beside}/{question}")
        assert status == expected, (question, status, text[:200])
    # Whoever may not read gets what somebody asking for a repository that never was gets.
    paths = [f"{beside}/diff?head={one['id']}&base={base}", f"{ask}&path=table.csv", f"{beside}/file-lines?blob={blob}&path=a", f"/ada/{repo}/commit/{one['id']}.diff", f"{API}/page/ada/{repo}/graph", f"{API}/page/ada/{repo}/commit/{one['id']}"]
    for path in paths:
        for who in ("bo", None):
            status, text, _ = get(w, path, who)
            nowhere = get(w, path.replace(f"ada/{repo}", "ada/never-was"), who)
            assert (status, text) == nowhere[:2] and status == 404, (path, who, status, text[:200], nowhere)


def check_comparisons(w, repo, all_commits):
    ahead = page(w, f"/ada/{repo}/compare/main...topic/ahead?patient=1")
    assert (ahead["ahead"], ahead["behind"], len(ahead["commits"]), ahead["diff"]["total"]) == (3, 0, 3, 1), ahead["ahead"]
    assert ahead["merge_base"] == all_commits["Say what is strange here"]["id"]
    alone = page(w, f"/ada/{repo}/compare/main...alone")
    assert alone["merge_base"] is None and alone["diff"] is None, alone["merge_base"]
    ends = page(w, f"/ada/{repo}/compare/main..alone?patient=1")
    assert ends["direct"] and ends["diff"]["total"] > 10, ends["direct"]
    strange = page(w, f"/ada/{repo}/compare/{urllib.parse.quote('x/<img/src=x/onerror=alert(1)>')}...main")
    assert strange["base"]["point"] and strange["behind"] == 1, strange["base"]
    unknown = page(w, f"/ada/{repo}/compare/main...a...b")
    assert unknown["head"]["point"] is None or unknown["base"]["point"] is None, unknown["head"]


def check_pages(w):
    """Page after page gives every commit once."""
    seen, address = [], "/ada/long/commits/branch/main"
    query = ""
    for _ in range(5):
        answer = page(w, address + query + ("&" if query else "?") + "patient=1")
        seen += [c["id"] for c in answer["commits"]]
        query = "?at={at}&skip={skip}&order={order}".format(**answer["next"])
    assert len(seen) == len(set(seen)) == 500, len(seen)
    branches = page(w, "/ada/long/branches?page=9&patient=1")
    assert (branches["total"], branches["items"][-1]["apart"] is not None) == (401, True) or branches["total"] > 400, branches["total"]
    first = page(w, "/ada/long/branches")["items"][0]
    assert first["name"] == "main" and first["apart"] is None, first


def change(w, method, path, body=None):
    more = {"Cookie": "blood_source=" + w.sessions["ada"], "Sec_Fetch_Site": "same-origin", "Content_Type": "application/json"}
    status, text, _ = w.raw(method, API.replace("blood-source/", "") + path, json.dumps(body) if body else None, **more)
    assert status in (201, 204), (method, path, status, text)


def check_deleted(w):
    """A deleted branch is listed with the commit it was at, which is what brings it back."""
    name, repo = "answers/gone", "/repos/ada/strange-256"
    branches = {b["name"]: b for b in page(w, "/ada/strange-256/branches")["items"]}
    change(w, "POST", f"{repo}/branches", {"new_branch_name": name, "old_ref_name": "main"})
    assert name not in [b["name"] for b in page(w, "/ada/strange-256/branches")["deleted"]]
    change(w, "DELETE", f"{repo}/branches/{urllib.parse.quote(name, safe='')}")
    gone = {b["name"]: b for b in page(w, "/ada/strange-256/branches")["deleted"]}[name]
    assert gone["commit"] == branches["main"]["commit"], gone
    # Only those who may bring it back are told about it.
    status, text, _ = get(w, f"{API}/page/ada/strange-256/branches", None)
    assert status == 404 or not json.loads(text)["deleted"], text[:300]


def check_pictures(w):
    one = commits(w, "pictures")["Draw it again, and larger"]
    files = {(f.get("new") or f["old"])["path"]: f for f in page(w, f"/ada/pictures/commit/{one['id']}?patient=1")["diff"]["files"]}
    assert files["stored.png"]["new"]["lfs"] and files["stored.png"]["new"]["size"] == 3_100_000, files["stored.png"]
    assert files["first.png"]["old"]["lfs"] and "lfs" not in files["first.png"]["new"], files["first.png"]
