#!/usr/bin/env python3
"""Templates and forms for new issues, from outside: tests/templates/run.py [binary] [name...]

The real git pushes them, and people with different rights ask for them. Some files are broken or hostile.
"""

import json
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from board import run as board  # noqa: E402

OURS = "/api/blood-source/v1/repos/"
THEIRS = "/api/v1/repos/"

MARKDOWN = "---\nname: Question\nabout: Ask us\ntitle: 'Q: '\nref: main\nlabels: [Bug, nowhere]\n---\n\nWhat is it?\n"
FORM = """name: Bug
about: Something is broken
labels:
  - bug
body:
  - type: markdown
    attributes:
      value: "Thanks! See #1 and <script>alert(1)</script>"
  - type: input
    id: contact
    attributes: {label: Contact, description: "Your *address*", placeholder: me}
    validations: {required: true}
  - type: dropdown
    id: where
    attributes: {label: Where, options: [Here, There]}
  - type: checkboxes
    id: terms
    attributes:
      label: Terms
      options:
        - label: I read [this](https://a.example/)
          required: true
        - label: Later
          visible: [content]
"""
CONFIG = "blank_issues_enabled: false\ncontact_links:\n  - name: Chat\n    url: https://chat.example/\n    about: Talk\n"


class Templates(board.Case):
    def setUp(self):
        super().setUp()
        self.here = self.w.work / "here"
        self.w.git(None, "init", "-q", "-b", "main", self.here)
        self.pushed = 0

    def push(self, files, name="bob/x", who="bob", branch="main"):
        """A commit with exactly these files. A value that begins with `->` is a symbolic link."""
        self.pushed += 1
        out = [b"commit refs/heads/%s\ncommitter A <a@example.org> %d +0000\ndata 1\nx\ndeleteall\n" % (branch.encode(), 1700000000 + self.pushed)]
        for path, text in files.items():
            is_link = isinstance(text, str) and text.startswith("->")
            data = text if isinstance(text, bytes) else (text[2:] if is_link else text).encode()
            out.append(b"M %s inline %s\ndata %d\n%s\n" % (b"120000" if is_link else b"100644", path.encode(), len(data), data))
        subprocess.run(["git", "fast-import", "--quiet", "--force"], input=b"".join(out), cwd=self.here, env=self.w.env(None), check=True, timeout=60)
        self.w.git(who, "push", "-q", "--force", self.w.url(name, who, "http"), f"{branch}:{branch}", cwd=self.here)

    def ours(self, who="bob", path="bob/x", want=200):
        return self.call(who, "GET", f"{OURS}{path}/templates", want=want)

    def files(self, who="bob"):
        return [t["file"] for t in self.ours(who)["issues"]]

    def test_everything(self):
        r = self.w.create("x")["id"]
        nothing = {"issues": [], "merge": None, "blank": True, "links": [], "broken": []}
        self.assertEqual(self.ours(), nothing)
        self.assertEqual(self.call("bob", "GET", f"{THEIRS}bob/x/issue_templates"), [])
        self.push({"a": "x"})
        self.assertEqual(self.ours(), nothing)
        self.issues(r, 1)
        self.sql(("INSERT INTO labels (repository_id, name, color, created_at) VALUES (?, 'bug', 'ff0000', 1)", r),
                 ("INSERT INTO labels (repository_id, name, color, created_at) VALUES (?, 'other', 'ff0000', 1)", r))
        self.push({".forgejo/issue_template/q.md": MARKDOWN, ".forgejo/issue_template/bug.yaml": FORM, ".forgejo/issue_template/config.yml": CONFIG,
                   ".forgejo/issue_template/notes.txt": "no", ".forgejo/pull_request_template.md": "## Changes\n"})
        got = self.ours()
        [bug, question] = got["issues"]
        [(label,)] = self.w.query("SELECT id FROM labels WHERE name = 'bug'")
        self.assertEqual(question, {"file": ".forgejo/issue_template/q.md", "name": "Question", "about": "Ask us", "title": "Q: ", "ref": "main",
                                    "labels": [{"id": label, "name": "bug", "color": "ff0000"}], "content": "What is it?\n", "fields": []})
        self.assertEqual((got["blank"], got["links"], got["broken"]), (False, [{"name": "Chat", "url": "https://chat.example/", "about": "Talk"}], []))
        self.assertEqual((got["merge"]["content"], got["merge"]["file"]), ("## Changes\n", ".forgejo/pull_request_template.md"))
        self.assertEqual([(f["id"], f["kind"], f["required"]) for f in bug["fields"]],
                         [("field-1", "markdown", False), ("contact", "input", True), ("where", "dropdown", False), ("terms", "checkboxes", False)])
        text, contact, where, terms = bug["fields"]
        self.assertIn('href="/bob/x/issues/1"', text["html"])
        self.assertNotIn("<script", text["html"])
        self.assertIn("<em>address</em>", contact["html"])
        self.assertEqual([o["label"] for o in where["options"]], ["Here", "There"])
        self.assertEqual([o["label"] for o in terms["options"]], ["I read [this](https://a.example/)"], "the other one is only in the issue")
        self.assertIn('href="https://a.example/"', terms["options"][0]["html"])

        # The same in Forgejo's API.
        [bug, question] = self.call("bob", "GET", f"{THEIRS}bob/x/issue_templates")
        self.assertEqual(question, {"name": "Question", "title": "Q: ", "about": "Ask us", "labels": ["Bug", "nowhere"], "ref": "main", "content": "What is it?\n",
                                    "body": [], "file_name": ".forgejo/issue_template/q.md"})
        self.assertEqual(bug["body"][1], {"type": "input", "id": "contact", "attributes": {"label": "Contact", "description": "Your *address*", "value": "", "placeholder": "me"},
                                          "validations": {"required": True}, "visible": ["form", "content"]})
        self.assertEqual(bug["body"][3]["attributes"]["options"][1], {"label": "Later", "required": False, "visible": ["content"]})
        self.assertEqual(self.call("bob", "GET", f"{THEIRS}bob/x/issue_config"),
                         {"blank_issues_enabled": False, "contact_links": [{"name": "Chat", "url": "https://chat.example/", "about": "Talk"}]})
        self.assertEqual(self.call("bob", "GET", f"{THEIRS}bob/x/issue_config/validate"), {"valid": True, "message": ""})

        # Answers.
        path = f"{OURS}bob/x/templates/filled"
        file = ".forgejo/issue_template/bug.yaml"
        terms = {"id": "terms", "values": ["I read [this](https://a.example/)"]}
        body = self.call("bob", "POST", path, {"file": file, "answers": [{"id": "contact", "values": ["ada"]}, {"id": "where", "values": ["There"]}, terms]})["body"]
        self.assertEqual(body, "### Contact\n\nada\n\n### Where\n\nThere\n\n### Terms\n\n- [x] I read [this](https://a.example/)\n- [ ] Later")
        self.refused("bob", "POST", path, {"file": file, "answers": [terms]}, 422, "answer-missing")
        self.refused("bob", "POST", path, {"file": file, "answers": [{"id": "contact", "values": ["a"]}, {"id": "where", "values": ["Nowhere"]}, terms]}, 422, "answer-not-offered")
        for other in (".forgejo/issue_template/q.md", "a", "../../etc/passwd", ""):
            self.call("bob", "POST", path, {"file": other, "answers": []}, 404)
        self.call("bob", "POST", path, {"file": file}, 422)
        self.call("bob", "POST", path, {"file": file, "answers": [{"id": "contact", "values": ["x" * 1_100_000]}]}, 413)

    def test_places(self):
        """Which file counts if several could."""
        self.w.create("x")
        both = {f"{d}{f}/{d.strip('./')}.md": "x" for d in (".forgejo/", ".gitea/", ".github/", "docs/", "") for f in ("issue_template", "ISSUE_TEMPLATE")}
        for place in (".forgejo/", ".gitea/", ".github/", "docs/", ""):
            files = {p: t for p, t in both.items() if not p.endswith("/.md")} | {"issue_template/top.md": "x"}
            files |= {f"{d}PULL_REQUEST_TEMPLATE.md": d or "top" for d in (".forgejo/", ".gitea/", ".github/", "docs/", "")}
            order = [".forgejo/", ".gitea/", ".github/", "docs/", ""]
            gone = order[:order.index(place)]
            files = {p: t for p, t in files.items() if not any(d and p.startswith(d) for d in gone)}
            self.push(files)
            got = self.ours()
            self.assertEqual([t["file"] for t in got["issues"]], [f"{place}issue_template/{place.strip('./') or 'top'}.md"])
            self.assertEqual(got["merge"]["content"], place or "top")
        # One file beside the directory, other endings, and what is no file.
        self.push({".github/ISSUE_TEMPLATE.md": "old", "pull_request_template.yml": FORM})
        got = self.ours()
        self.assertEqual(([t["content"] for t in got["issues"]], len(got["merge"]["fields"])), (["old"], 4))
        self.push({".github/ISSUE_TEMPLATE/a.md": "->../../secret", ".github/ISSUE_TEMPLATE/b.md/c.md": "x", ".gitea/issue_template": "->../.github", "secret": "x"})
        self.assertEqual(self.ours()["issues"], [])
        # Only the default branch counts.
        self.push({"issue_template/a.md": "x"}, branch="side")
        self.assertEqual(self.files(), [])
        self.call("bob", "PATCH", f"{THEIRS}bob/x", {"default_branch": "side"})
        self.assertEqual(self.files(), ["issue_template/a.md"])

    def test_broken(self):
        self.w.create("x", private=False)
        d = ".gitea/ISSUE_TEMPLATE/"
        self.push({d + "a.md": MARKDOWN, d + "b.yaml": "name: B\nbody:\n  - type: film\n", d + "c.yml": "a: &x [*x]", d + "d.md": b"\xff\xfe", d + "e.md": "x" * 65_537,
                   d + "config.yaml": "blank_issues_enabled: false\ncontact_links:\n  - name: x\n    about: y\n    url: javascript:alert(1)\n"})
        got = self.ours()
        self.assertEqual([t["file"] for t in got["issues"]], [d + "a.md"], "the others do not get in its way")
        self.assertEqual([(b["file"][len(d):], b["line"]) for b in got["broken"]], [("b.yaml", 3), ("c.yml", 1), ("d.md", 1), ("e.md", 1), ("config.yaml", 5)])
        self.assertEqual((got["blank"], got["links"]), (True, []))
        check = f"{THEIRS}bob/x/issue_config/validate"
        self.assertEqual(self.call("bob", "GET", check), {"valid": False, "message": f"{d}config.yaml, line 5: url should begin with https://, http:// or mailto:"})
        # Others see that it does not work, and not why.
        for who in ("mallory", None):
            theirs = self.ours(who)
            self.assertEqual(theirs, got | {"broken": []})
            answer = self.call(who, "GET", check)
            self.assertFalse(answer["valid"])
            self.assertNotIn("line", answer["message"])
        self.assertEqual(self.w.server.problems(), [])

    def test_hostile(self):
        """However many and however strange, an answer comes soon and the server stays."""
        self.w.create("x")
        d = ".forgejo/issue_template/"
        deep = {f"{d}{n:03}.yaml": ("[" * 60_000, "- " * 30_000, "a: *a\n" * 9_000, "name: x\nbody:\n" + "  - type: input\n    attributes: {label: a}\n" * 1_000,
                                     "name: x\nbody:\n  - type: dropdown\n    attributes:\n      label: a\n      options: [" + ",".join(map(str, range(9_000))) + "]\n")[n % 5] for n in range(300)}
        self.push(deep)
        began = time.monotonic()
        got = self.ours()
        took = time.monotonic() - began
        self.assertEqual((got["issues"], len(got["broken"])), ([], 300))
        self.assertLess(took, 5)
        # The largest that is allowed: 50 forms with 100 fields each.
        options = "".join(f"        - label: '#1 @bob {n}'\n" for n in range(10))
        field = "  - type: checkboxes\n    attributes:\n      label: a\n      options:\n" + options
        self.push({f"{d}{n:03}.yaml": "name: x\nbody:\n" + field * 100 for n in range(60)})
        began = time.monotonic()
        got = self.ours()
        large = time.monotonic() - began
        self.assertEqual((len(got["issues"]), len(got["broken"])), (50, 10))
        self.assertLess(large, 20)
        print(f"  300 broken files: {took:.2f} s. 50 forms with 100 fields: {large:.2f} s", file=sys.stderr)
        self.assertEqual(self.w.server.problems(), [])

    def test_tells_nobody(self):
        self.w.create("x")
        self.push({".forgejo/issue_template/bug.yaml": FORM, ".forgejo/issue_template/config.yml": CONFIG})
        asked = [("GET", OURS, "/templates", None), ("POST", OURS, "/templates/filled", {"file": ".forgejo/issue_template/bug.yaml", "answers": []}),
                 ("GET", THEIRS, "/issue_templates", None), ("GET", THEIRS, "/issue_config", None), ("GET", THEIRS, "/issue_config/validate", None)]
        for method, base, end, body in asked:
            for who in ("mallory", None):
                self.assertEqual(self.call(who, method, f"{base}bob/x{end}", body, 404), self.call(who, method, f"{base}bob/nothing{end}", body, 404), (who, end))
        # A form in a private repository speaks of an issue in another one: only who may read that gets a link.
        secret = self.w.create("secret", who="erin")["id"]
        self.issues(secret, 1, owner="erin")
        self.w.create("open", private=False)
        self.push({"issue_template/a.yaml": FORM.replace("#1", "erin/secret#1")}, name="bob/open")
        html = {who: self.ours(who, "bob/open")["issues"][0]["fields"][0]["html"] for who in ("erin", "bob", "mallory", None)}
        self.assertIn("/erin/secret/issues/1", html["erin"])
        for who in ("bob", "mallory", None):
            self.assertNotIn("href", html[who])
        # Reading is for everybody, and answering for those who may open an issue.
        self.call(None, "POST", f"{OURS}bob/open/templates/filled", {"file": "issue_template/a.yaml", "answers": []}, 401)


    def test_labels_come_from_the_template(self):
        """Whoever may not choose labels still gives an issue those of the template that they began with, and no others."""
        r = self.w.create("open", private=False)["id"]
        self.sql(("INSERT INTO labels (repository_id, name, color, created_at) VALUES (?, 'bug', 'ff0000', 1)", r),
                 ("INSERT INTO labels (repository_id, name, color, created_at) VALUES (?, 'other', 'ff0000', 1)", r))
        self.push({"issue_template/a.yaml": FORM, "issue_template/broken.yaml": "name: x\nlabels: [other]\n"}, name="bob/open")
        [(other,)] = self.w.query("SELECT id FROM labels WHERE name = 'other'")
        path = f"{THEIRS}bob/open/issues"
        got = self.call("mallory", "POST", path, {"title": "It broke", "template": "issue_template/a.yaml"}, 201)
        self.assertEqual([label["name"] for label in got["labels"]], ["bug"])
        # One that is broken, gone or somewhere else gives none, and what was written still arrives.
        for file in ("issue_template/broken.yaml", "issue_template/gone.yaml", "../a", ""):
            self.assertEqual(self.call("mallory", "POST", path, {"title": "It broke", "template": file}, 201)["labels"], [])
        self.call("mallory", "POST", path, {"title": "It broke", "template": "issue_template/a.yaml", "labels": [other]}, 403)


if __name__ == "__main__":
    accounts.main("__main__")
