"""The commands of fj and gt that touch something Blood Source has, in groups. Each group starts on a new server.

`do` runs one and says how it has to end: `code` is its exit code on our server and `says` a part of what it prints.
`no` marks what we do not have or refuse; docs/COMPATIBILITY.md says why.
"""

import time

BODY = "The first line\n\n- [x] done\n- [ ] open\n"


class Steps:
    def __init__(self, world, client, note):
        """`note` is told about each step, and whether it ended as our server has to end it."""
        self.world, self.client, self.note = world, client, note

    def do(self, *words, code=0, says="", no=False, name=None, **how):
        step = self.world.run(self.client, *words, name=f"{self.client} {name}" if name else None, **how)
        step.is_missing = no
        self.note(step, step.code != 0 if no else step.code == code and says in step.said)
        return step

    def id_in(self, step, method="POST"):
        return next((c.json["id"] for c in reversed(step.calls) if c.method == method and isinstance(c.json, dict) and "id" in c.json), 0)

    def pull(self, topic, title=None, who="bob", **more):
        """A merge request that no step made, as soon as the server knows whether it can be merged."""
        made = self.world.api(who, "POST", "repos/bob/tool/pulls", {"title": title or f"Merge {topic}", "head": topic, "base": "main", "body": BODY, **more})
        return self.settled(made["number"])

    def settled(self, number):
        deadline = time.monotonic() + 90
        while not (state := self.world.api("bob", "GET", f"repos/bob/tool/pulls/{number}"))["mergeable"]:
            assert time.monotonic() < deadline, state
            time.sleep(0.1)
        return number

    def issue(self, title, who="bob", **more):
        return self.world.api(who, "POST", "repos/bob/tool/issues", {"title": title, "body": BODY, **more})["number"]


def fj_repositories(s):
    w, do = s.world, s.do
    do("auth", "add-token", w.tokens["bob"], name="auth add-token")
    do("repo", "create", "lathe", "--description", "It turns")
    do("repo", "view", says="bob/tool")
    do("repo", "view", "carol/gear", says="carol/gear")
    do("repo", "readme", says="Tool")
    do("repo", "browse")
    do("repo", "clone", "carol/gear", "gear", where=w.dir)
    do("repo", "fork", "carol/gear")
    do("repo", "edit", "bob/lathe", "--description", "It turns round")
    do("repo", "edit", "bob/lathe", "--archived", "true")
    do("repo", "edit", "bob/lathe", "--archived", "false")
    do("repo", "edit", "bob/lathe", "--template", "true", no=True)
    do("repo", "edit", "bob/lathe", "--name", "drill")
    do("repo", "view", "bob/lathe")
    do("repo", "delete", "bob/drill", stdin="bob/drill\n")
    do("repo", "star", "carol/gear", no=True)
    do("repo", "star-status", "carol/gear")
    do("repo", "unstar", "carol/gear", says="don't star")
    do("repo", "watch", "carol/gear", no=True)
    do("repo", "watch-status", "carol/gear")
    do("repo", "unwatch", "carol/gear", says="don't watch")
    do("repo", "labels", "bob/tool", "create", "later", "aabbcc", "--description", "Not now")
    do("repo", "labels", "bob/tool", "view", says="later")
    label = next(one["id"] for one in w.api("bob", "GET", "repos/bob/tool/labels") if one["name"] == "later")
    do("repo", "labels", "bob/tool", "edit", label, "--name", "much-later")
    do("repo", "labels", "bob/tool", "delete", label)
    do("repo", "units", "bob/tool", "prs", "--allow-rebase", "true", "--default-merge-style", "squash")
    do("repo", "units", "bob/tool", "issues", "--enable", "true")
    do("repo", "units", "bob/tool", "projects", "--enable", "true")
    do("repo", "units", "bob/tool", "wiki", "--enable", "true", no=True)
    do("repo", "units", "bob/tool", "releases", "--enable", "true", no=True)
    do("repo", "units", "bob/tool", "actions", "--enable", "true")
    do("repo", "units", "bob/tool", "packages", "--enable", "true", no=True)
    do("tag", "create", "v0.2", "--body", "Second")
    do("tag", "list", says="v0.2")
    do("tag", "view", "v0.2")
    do("tag", "delete", "v0.2")
    do("milestone", "create", "2.0", "--state", "open", "--description", "Then")
    do("milestone", "search", says="2.0")
    do("milestone", "view", "2.0")
    do("milestone", "edit", "2.0", "--new-title", "2.1", "--state", "closed")
    do("milestone", "delete", "2.1")
    do("release", "list", no=True)
    do("release", "create", "v0.1", "--tag", "v0.1", no=True)
    do("wiki", "contents", no=True)


def gt_repositories(s):
    w, do = s.world, s.do
    do("repo", "view", says="tool")
    do("repo", "view", "carol/gear", says="gear")
    do("repo", "list", says="bob/tool")
    do("repo", "list", "carol", says="carol/gear")
    do("repo", "list", "--starred", no=True)
    do("repo", "list", "--watched", no=True)
    do("repo", "create", "lathe", "--public", "--description", "It turns")
    do("repo", "create", "press", "--private", "--auto-init")
    do("repo", "create", "bob2", "--org", "acme", "--public", "--auto-init")
    do("repo", "clone", "carol/gear", "gear", where=w.dir)
    do("repo", "fork", "carol/gear", "--clone=false")
    do("repo", "sync", "bob/gear")
    do("repo", "edit", "--description", "Does it well", "--website", "https://tool.example")
    do("repo", "edit", "--allow-squash=true", "--delete-branch-on-merge", "--default-merge-style", "squash")
    do("repo", "edit", "--enable-projects", "--enable-issues", "--enable-pull-requests")
    do("repo", "edit", "--enable-wiki", no=True)
    do("repo", "edit", "--add-topic", "tools", no=True)
    do("repo", "edit", "bob/lathe", "--visibility", "private", "--yes")
    do("repo", "archive", "bob/lathe", "--yes")
    do("repo", "unarchive", "bob/lathe", "--yes")
    do("repo", "rename", "drill", "--repo", "bob/lathe", "--yes")
    do("repo", "transfer", "acme", "--repo", "bob/press", "--yes")
    do("repo", "delete", "bob/drill", "--yes")
    do("repo", "activity", no=True)
    do("repo", "license", "list", no=True)
    do("repo", "gitignore", "list", no=True)
    do("repo", "deploy-key", "list")
    do("browse", "--no-browser")
    do("branch", "list", says="topic-1")
    do("branch", "view", "topic-1", says="topic-1")
    do("branch", "create", "fresh", "--source", "main")
    do("branch", "rename", "fresh", "fresher")
    do("branch", "delete", "fresher", "--yes")
    do("branch", "protect", "main", "--required-approvals", 1, "--status-check", "build", "--allow-push", "bob")
    do("branch", "protection", "list", says="main")
    do("branch", "protection", "view", "main")
    do("branch", "unprotect", "main", "--yes")
    do("commit", "list", says="Add src")
    do("commit", "list", "topic-1", "--path", "a.txt")
    do("commit", "view", "topic-1", says="Work on topic-1")
    do("commit", "diff", "topic-1", says="+third")
    do("commit", "diff", "topic-1", "--stat")
    do("commit", "compare", "main", "topic-1", says="Work on topic-1")
    do("commit", "status", "topic-1", says="build")
    s.pull("topic-1")
    do("commit", "pr", w.head("topic-1"), code=1)
    do("tag", "list", says="v0.1")
    do("tag", "view", "v0.1")
    do("tag", "create", "v0.2", "--target", "main", "--message", "Second")
    do("tag", "delete", "v0.2", "--yes")
    do("tag", "protection", "list")
    do("tag", "protect", "v*", "--allow-user", "bob")
    do("label", "list", says="bug")
    step = do("label", "create", "later", "--color", "aabbcc", "--description", "Not now")
    do("label", "edit", s.id_in(step), "--name", "much-later")
    do("label", "list", "--search", "much", says="much-later")
    do("label", "delete", "much-later", "--by-name", "--yes")
    do("label", "list", "--org", "acme", says="shared")
    do("label", "clone", "bob/tool", "--repo", "bob/gear")
    do("label", "export", "--output", w.dir / "labels.json", name="label export")
    do("label", "import", w.dir / "labels.json", "--force", name="label import")
    step = do("milestone", "create", "2.0", "--description", "Then")
    two = s.id_in(step)
    do("milestone", "list", says="2.0")
    do("milestone", "view", two)
    do("milestone", "edit", two, "--title", "2.1")
    do("milestone", "close", two)
    do("milestone", "reopen", "2.1", "--by-name")
    number = s.issue("For the milestone")
    do("milestone", "issue", "add", two, number)
    do("milestone", "issue", "list", two, says="For the milestone")
    do("milestone", "issue", "remove", two, number)
    do("milestone", "delete", two, "--yes")
    do("project", "list", says="Board")
    do("search", "repo", "gear", says="carol/gear")
    do("search", "code", "line", no=True)
    do("release", "list", no=True)
    do("wiki", "list", no=True)
    do("package", "list", no=True)


def t3_code(s):
    """What T3 Code sends itself, once fj or gt has signed somebody in. docs/COMPATIBILITY.md has the list."""
    w, own = s.world, "repos/bob/tool"

    def ask(method, path, body=None, status=200, who="bob"):
        step = w.ask(who, method, path, body)
        s.note(step, step.calls[-1].status == status)
        return step.calls[-1].json

    for path in ["user", "user/repos?limit=50&page=1", "orgs/acme/repos?limit=50", "users/search?q=car&limit=10", own, f"{own}/branches/main", f"{own}/contents/README.md",
                 f"{own}/git/commits/{w.head('main')}", f"{own}/assignees", f"{own}/labels?limit=50", "orgs/acme/labels?limit=50", f"{own}/issue_config"]:
        ask("GET", path)
    ask("POST", "user/repos", {"name": "made", "private": True, "auto_init": False}, 201)
    pull = ask("POST", f"{own}/pulls", {"title": "First topic", "body": BODY, "head": "topic-1", "base": "main"}, 201)["number"]
    s.settled(pull)
    one, talk = f"{own}/pulls/{pull}", f"{own}/issues/{pull}"
    ask("GET", f"{own}/pulls?state=open&sort=recentupdate&limit=50&page=1")
    ask("GET", f"{own}/pulls?state=all&sort=recentupdate&limit=1&page=2")
    for path in [one, f"{one}.diff", f"{one}/commits?limit=50&page=1", f"{one}/reviews?limit=50&page=1", f"{own}/statuses/{w.head('topic-1')}?sort=recentupdate&limit=50"]:
        ask("GET", path)
    ask("PATCH", one, {"title": "Topic one", "body": "Changed"}, 201)
    ask("POST", f"{one}/requested_reviewers", {"reviewers": ["carol"]}, 201)
    ask("GET", f"{one}/reviews")
    ask("DELETE", f"{one}/requested_reviewers", {"reviewers": ["carol"]}, 204)
    review = ask("POST", f"{one}/reviews", {"event": "REQUEST_CHANGES", "body": "Hm", "commit_id": w.head("topic-1"), "comments": [
        {"path": "a.txt", "body": "Here", "old_position": 0, "new_position": 3}]}, who="carol")["id"]
    ask("GET", f"{one}/reviews/{review}")
    ask("GET", f"{one}/reviews/{review}/comments")
    ask("POST", f"{one}/reviews", {"event": "APPROVED", "body": ""}, who="carol")
    comment = ask("POST", f"{talk}/comments", {"body": "Look"}, 201)["id"]
    ask("GET", f"{talk}/comments?limit=50&page=1")
    ask("PATCH", f"{own}/issues/comments/{comment}", {"body": "Look here"})
    ask("POST", f"{own}/issues/comments/{comment}/reactions", {"content": "heart"}, 201)
    ask("GET", f"{own}/issues/comments/{comment}/reactions")
    ask("DELETE", f"{own}/issues/comments/{comment}/reactions", {"content": "heart"})
    ask("DELETE", f"{own}/issues/comments/{comment}", None, 204)
    ask("POST", f"{talk}/labels", {"labels": [1]})
    ask("GET", f"{talk}/labels")
    ask("DELETE", f"{talk}/labels/1", None, 204)
    ask("GET", f"{talk}/timeline?limit=50&page=1")
    ask("POST", f"{talk}/reactions", {"content": "+1"}, 201)
    ask("GET", f"{talk}/reactions")
    issue = ask("POST", f"{own}/issues", {"title": "It breaks", "body": BODY}, 201)["number"]
    ask("GET", f"{own}/issues?state=open&type=issues&sort=recentupdate&limit=50&page=1")
    ask("GET", f"{own}/issues/{issue}")
    ask("PATCH", f"{own}/issues/{issue}", {"state": "closed"}, 201)
    ask("GET", f"{one}/merge", None, 404)
    ask("GET", f"{own}/issues/99", None, 404)
    ask("GET", "repos/bob/nothing", None, 404)
    ask("POST", f"{one}/merge", {"Do": "squash", "head_commit_id": "0" * 40}, 409)
    ask("POST", f"{one}/merge", {"Do": "merge", "head_commit_id": w.head("topic-1")})
    ask("GET", f"{one}/merge", None, 204)
    behind = s.pull("topic-2")
    ask("POST", f"{own}/pulls/{behind}/update?style=merge")
    ask("PATCH", f"{own}/pulls/{behind}", {"state": "closed"}, 201)


FJ = [fj_repositories]
GT = [gt_repositories]
T3 = [t3_code]
