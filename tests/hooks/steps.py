"""What people do with issues and merge requests, step by step, and what webhooks send for each step.

The same steps run on Blood Source in run.py, which says what has to come, and on a Forgejo in
compare.py, which shows where the two differ. They use the addresses that both have.
"""

import base64
import contextlib

EVENTS = [
    "push", "create", "delete", "fork", "repository", "status", "issues", "issue_assign", "issue_label", "issue_milestone", "issue_comment",
    "pull_request", "pull_request_assign", "pull_request_label", "pull_request_milestone", "pull_request_sync", "pull_request_comment",
    "pull_request_review_approved", "pull_request_review_rejected", "pull_request_review_comment", "pull_request_review_request", "release", "wiki",
]
TOOL = "repos/bob/tool"
TEXT = "".join(f"line {i}\n" for i in range(1, 21))


class Play:
    """`host` has `ask(who, method, path, body)`, `url(path, who)`, `git(*words, cwd=)`
    and `restore(who, number)`, and `settle()` waits until everything was sent.
    `receiver` is the one of run.py."""

    def __init__(self, host, receiver, where):
        self.host, self.receiver, self.ask, self.here = host, receiver, host.ask, where
        self.steps, self.trouble = {}, {}

    @contextlib.contextmanager
    def step(self, name):
        """Whatever arrives from here to the end belongs to `name`. What a server does not have is noted and passed over."""
        before = len(self.receiver.at())
        try:
            yield
        except AssertionError as e:
            if self.host.name == "blood-source":
                raise
            self.trouble[name] = str(e)
        self.host.settle()
        self.steps[name] = self.receiver.at()[before:]

    def git(self, *words):
        return self.host.git(*words, cwd=self.here).strip()

    def commit(self, branch, path, text, start=None):
        self.git("checkout", "-q", *(["-B", branch, start] if start else [branch]))
        (self.here / path).write_text(text)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", f"change {path}")
        return self.git("rev-parse", "HEAD")

    def push(self, *what, repository="bob/tool", who="bob"):
        self.git("push", "-q", "--force", self.host.url(repository, who), *what)

    def hook(self, path, target, who="bob"):
        self.ask(who, "POST", path, {"type": "gitea", "active": True, "events": EVENTS, "config": {"url": self.receiver.url(target), "content_type": "json"}})

    def all(self):
        self.hook("user/hooks", "/ok/bob")
        self.ask("bob", "POST", "orgs", {"username": "acme"})
        self.hook("orgs/acme/hooks", "/ok/acme")
        self.repository()
        self.issues()
        self.merge_requests()
        self.reviews()
        self.merging()
        self.forks()
        self.wiki()
        self.ends()
        return self.steps

    def repository(self):
        with self.step("repository created"):
            self.ask("bob", "POST", "user/repos", {"name": "tool", "private": False, "default_branch": "main"})
        self.git("init", "-q", "-b", "main")
        (self.here / "a.txt").write_text(TEXT)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "first")
        with self.step("first push"):
            self.push("main")
        self.ask("bob", "PUT", f"{TOOL}/collaborators/dave", {"permission": "write"})
        self.labels = [self.ask("bob", "POST", f"{TOOL}/labels", {"name": name, "color": "#ff0000"})["id"] for name in ("bug", "later")]
        self.milestone = self.ask("bob", "POST", f"{TOOL}/milestones", {"title": "1.0"})["id"]
        self.git("tag", "-a", "v1", "-m", "one")
        with self.step("tag"):
            self.push("v1")
        with self.step("tag deleted"):
            self.push(":v1")
        self.releases()

    def releases(self):
        """After this there are neither releases nor their tags."""
        place = f"{TOOL}/releases"
        with self.step("release drafted"):
            draft = self.ask("bob", "POST", place, {"tag_name": "v2", "target_commitish": "main", "name": "Two", "body": "Secret", "draft": True})["id"]
        with self.step("release draft edited"):
            self.ask("bob", "PATCH", f"{place}/{draft}", {"body": "News"})
        with self.step("release published"):
            self.ask("bob", "PATCH", f"{place}/{draft}", {"draft": False})
        with self.step("release edited"):
            self.ask("bob", "PATCH", f"{place}/{draft}", {"name": "Two!"})
        with self.step("release withdrawn"):
            self.ask("bob", "PATCH", f"{place}/{draft}", {"draft": True})
        with self.step("release published again"):
            self.ask("bob", "PATCH", f"{place}/{draft}", {"draft": False})
        with self.step("release deleted"):
            self.ask("bob", "DELETE", f"{place}/{draft}")
        with self.step("tag of a release deleted"):
            self.push(":v2")

    def about(self, start, number):
        """What issues and merge requests have in common."""
        one = f"{TOOL}/issues/{number}"
        for name, body in (
            ("title edited", {"title": "Another title"}), ("body edited", {"body": "Other words"}), ("closed", {"state": "closed"}), ("reopened", {"state": "open"}),
            ("milestone set", {"milestone": self.milestone}), ("milestone removed", {"milestone": 0}), ("assigned", {"assignees": ["dave"]}), ("unassigned", {"assignees": []}),
        ):
            with self.step(f"{start} {name}"):
                self.ask("bob", "PATCH", one, body)
        with self.step(f"{start} labelled"):
            self.ask("bob", "POST", f"{one}/labels", {"labels": self.labels})
        with self.step(f"{start} label removed"):
            self.ask("bob", "DELETE", f"{one}/labels/{self.labels[0]}")
        with self.step(f"{start} labels cleared"):
            self.ask("bob", "DELETE", f"{one}/labels")
        with self.step(f"{start} commented"):
            comment = self.ask("carol", "POST", f"{one}/comments", {"body": "A comment"})["id"]
        with self.step(f"{start} comment edited"):
            self.ask("carol", "PATCH", f"{TOOL}/issues/comments/{comment}", {"body": "A better comment"})
        with self.step(f"{start} comment deleted"):
            self.ask("carol", "DELETE", f"{TOOL}/issues/comments/{comment}")

    def issues(self):
        with self.step("issue opened"):
            self.issue = self.ask("carol", "POST", f"{TOOL}/issues", {"title": "A title", "body": "Words"})["number"]
        self.about("issue", self.issue)
        with self.step("issue opened with everything"):
            other = self.ask("bob", "POST", f"{TOOL}/issues", {"title": "All of it", "labels": self.labels, "milestone": self.milestone, "assignees": ["dave"]})["number"]
        with self.step("issue deleted"):
            self.ask("bob", "DELETE", f"{TOOL}/issues/{other}")

    def merge_requests(self):
        self.head = self.commit("topic", "a.txt", TEXT.replace("line 3\n", "third\n"), start="main")
        with self.step("branches made"):
            self.push("topic", "main:other")
        with self.step("merge opened"):
            self.pull = self.ask("bob", "POST", f"{TOOL}/pulls", {"title": "A merge", "body": "Words", "base": "main", "head": "topic"})["number"]
        self.about("merge", self.pull)
        one = f"{TOOL}/pulls/{self.pull}"
        with self.step("merge base edited"):
            self.ask("bob", "PATCH", one, {"base": "other"})
        with self.step("merge base edited back"):
            self.ask("bob", "PATCH", one, {"base": "main"})
        with self.step("review asked"):
            self.ask("bob", "POST", f"{one}/requested_reviewers", {"reviewers": ["dave"]})
        with self.step("review not asked"):
            self.ask("bob", "DELETE", f"{one}/requested_reviewers", {"reviewers": ["dave"]})
        with self.step("merge pushed to"):
            self.old, self.head = self.head, self.commit("topic", "b.txt", "b\n")
            self.push("topic")

    def reviews(self):
        one = f"{TOOL}/pulls/{self.pull}"
        with self.step("comment at a line"):
            self.review = self.ask("dave", "POST", f"{one}/reviews", {"event": "COMMENT", "body": "", "comments": [{"path": "a.txt", "body": "At a line", "new_position": 3}]})["id"]
        with self.step("review with words and a line"):
            self.ask("dave", "POST", f"{one}/reviews", {"event": "COMMENT", "body": "In all", "comments": [{"path": "a.txt", "body": "Another line", "new_position": 3}]})
        self.line = self.ask("dave", "GET", f"{one}/reviews/{self.review}/comments")[0]["id"]
        with self.step("line comment edited"):
            self.ask("dave", "PATCH", f"{TOOL}/issues/comments/{self.line}", {"body": "Better at a line"})
        with self.step("changes wanted"):
            no = self.ask("dave", "POST", f"{one}/reviews", {"event": "REQUEST_CHANGES", "body": "Not yet"})["id"]
        with self.step("review dismissed"):
            self.ask("bob", "POST", f"{one}/reviews/{no}/dismissals", {"message": "It is done", "priors": False})
        with self.step("review restored"):
            self.ask("bob", "POST", f"{one}/reviews/{no}/undismissals")
        with self.step("approved"):
            self.ask("dave", "POST", f"{one}/reviews", {"event": "APPROVED", "body": "Good"})
        with self.step("conversation resolved"):
            self.ask("bob", "POST", f"{TOOL}/pulls/comments/{self.line}/resolve")
        with self.step("conversation taken up again"):
            self.ask("bob", "POST", f"{TOOL}/pulls/comments/{self.line}/unresolve")

    def merging(self):
        with self.step("status"):
            self.ask("bob", "POST", f"{TOOL}/statuses/{self.head}", {"state": "success", "context": "ci", "description": "fine", "target_url": "https://ci.example.org/1"})
        with self.step("merged"):
            self.ask("bob", "POST", f"{TOOL}/pulls/{self.pull}/merge", {"Do": "merge"})
        with self.step("branch deleted"):
            self.push(":topic")
        self.auto = self.commit("auto", "c.txt", "c\n", start="main")
        self.push("auto")
        self.ask("bob", "POST", f"{TOOL}/statuses/{self.auto}", {"state": "pending", "context": "ci"})
        # Forgejo merges at once unless a check is required.
        self.ask("bob", "POST", f"{TOOL}/branch_protections", {"rule_name": "main", "enable_push": True, "enable_status_check": True, "status_check_contexts": ["ci"]})
        self.second = self.ask("bob", "POST", f"{TOOL}/pulls", {"title": "By itself", "base": "main", "head": "auto"})["number"]
        self.host.settle()
        with self.step("asked to merge by itself"):
            self.ask("bob", "POST", f"{TOOL}/pulls/{self.second}/merge", {"Do": "squash", "merge_when_checks_succeed": True})
        with self.step("merged by itself"):
            self.ask("dave", "POST", f"{TOOL}/statuses/{self.auto}", {"state": "success", "context": "ci"})
            self.host.wait(lambda: self.ask("bob", "GET", f"{TOOL}/pulls/{self.second}")["merged"])

    def forks(self):
        with self.step("forked"):
            self.ask("carol", "POST", f"{TOOL}/forks", {"name": "fork"})
            self.host.wait(lambda: not self.ask("carol", "GET", "repos/carol/fork")["empty"])
        self.commit("fix", "d.txt", "d\n", start="main")
        with self.step("merge opened from a fork"):
            self.push("fix", repository="carol/fork", who="carol")
            self.ask("carol", "POST", f"{TOOL}/pulls", {"title": "From elsewhere", "base": "main", "head": "carol:fix"})
        with self.step("merge edited from a private fork"):
            self.ask("carol", "PATCH", "repos/carol/fork", {"private": True})
            self.ask("bob", "PATCH", f"{TOOL}/issues/{self.second + 1}", {"title": "From nowhere"})

    def wiki(self):
        """Only pages saved there. A push to a wiki calls nobody."""
        text = lambda words: base64.b64encode(words.encode()).decode()  # noqa: E731
        with self.step("page made"):
            self.ask("bob", "POST", f"{TOOL}/wiki/new", {"title": "First steps", "content_base64": text("one"), "message": "Begin"})
        with self.step("page edited"):
            self.ask("dave", "PATCH", f"{TOOL}/wiki/page/First-steps", {"title": "First steps", "content_base64": text("two")})
        with self.step("page renamed"):
            self.ask("bob", "PATCH", f"{TOOL}/wiki/page/First-steps", {"title": "Last steps", "content_base64": text("two")})
        with self.step("page deleted"):
            self.ask("bob", "DELETE", f"{TOOL}/wiki/page/Last-steps")

    def ends(self):
        with self.step("file written on the server"):
            self.ask("bob", "POST", f"{TOOL}/contents/e.txt", {"content": base64.b64encode(b"e\n").decode(), "message": "write", "branch": "other"})
        with self.step("transferred"):
            self.ask("bob", "POST", f"{TOOL}/transfer", {"new_owner": "acme"})
        with self.step("renamed"):
            self.ask("bob", "PATCH", "repos/acme/tool", {"name": "machine"})
        number = self.ask("bob", "GET", "repos/acme/machine")["id"]
        with self.step("repository deleted"):
            self.ask("bob", "DELETE", "repos/acme/machine")
        with self.step("repository restored"):
            self.host.restore("bob", number)
