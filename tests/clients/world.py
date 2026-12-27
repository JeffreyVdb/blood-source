"""What tests/clients needs around the clients: a proxy that writes down what they ask and what comes back,
three kinds of servers with the same people and repositories in them, and the clients with a home of their own.

Python's standard library and git only.
"""

import base64
import http.client
import http.server
import json
import os
import re
import subprocess
import threading
import time

PEOPLE = ["ada", "bob", "carol"]
WHEN = "1700000000 +0000"
GIT = {"PATH": os.environ["PATH"], "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0",
       "GIT_AUTHOR_NAME": "Bob", "GIT_AUTHOR_EMAIL": "bob@example.com", "GIT_COMMITTER_NAME": "Bob", "GIT_COMMITTER_EMAIL": "bob@example.com",
       "GIT_AUTHOR_DATE": WHEN, "GIT_COMMITTER_DATE": WHEN}
# Each has one commit on top of main that changes a file of its own.
TOPICS = [f"topic-{i}" for i in range(1, 21)]


# What an answer looks like, without what is in it.

def shape_of(value):
    """The names and types in a JSON value. A `?` behind a type says that it can be null."""
    if isinstance(value, dict):
        return {k: shape_of(v) for k, v in sorted(value.items())}
    if isinstance(value, list):
        out = None
        for one in value:
            out = joined(out, shape_of(one))
        return [out] if out is not None else []
    if value is None:
        return "null"
    return {bool: "boolean", int: "integer", float: "number", str: "string"}[type(value)]


def joined(a, b):
    """One shape for two values at the same place. A field that is not in both ends with `?`."""
    if a is None or a == b:
        return b
    if b is None:
        return a
    if isinstance(a, dict) and isinstance(b, dict):
        out = {}
        for key in {k.rstrip("?") for k in [*a, *b]}:
            one, two = (x.get(key, x.get(key + "?")) for x in (a, b))
            always = key in a and key in b
            out[key if always else key + "?"] = joined(one, two)
        return dict(sorted(out.items()))
    if isinstance(a, list) and isinstance(b, list):
        return [joined(a[0], b[0])] if a and b else a or b
    kinds = lambda x: {"null"} if x == "null" else {x.rstrip("?"), "null"} if isinstance(x, str) and x.endswith("?") else {x} if isinstance(x, str) else None
    if kinds(a) is None or kinds(b) is None:
        # An object or list that can be null: the null says nothing.
        return b if kinds(a) is not None else a
    both = kinds(a) | kinds(b)
    named = "|".join(sorted(both - {"null"}))
    return named + "?" if "null" in both else named


def misfits(ours, theirs, where=""):
    """What a client can miss in `ours` that `theirs` has: fields, and values of another type."""
    if ours in ("null", None) or theirs in ("null", None):
        return []
    if isinstance(theirs, dict):
        if not isinstance(ours, dict):
            return [f"{where or '.'} is {name_of(ours)}, not an object"]
        out = []
        for key, shape in theirs.items():
            name = key.rstrip("?")
            here = f"{where}.{name}"
            if name in ours or name + "?" in ours:
                out += misfits(ours.get(name, ours.get(name + "?")), shape, here)
            elif not key.endswith("?"):
                out.append(f"{here} is missing")
        return out
    if isinstance(theirs, list):
        if not isinstance(ours, list):
            return [f"{where or '.'} is {name_of(ours)}, not a list"]
        return misfits(ours[0], theirs[0], where + "[]") if ours and theirs else []
    if not isinstance(ours, str):
        return [f"{where or '.'} is {name_of(ours)}, not {theirs}"]
    known = set(theirs.rstrip("?").split("|"))
    return [] if set(ours.rstrip("?").split("|")) <= known else [f"{where or '.'} is {ours}, not {theirs}"]


def name_of(shape):
    return shape if isinstance(shape, str) else "a list" if isinstance(shape, list) else "an object"


def masked(text):
    """Without ids, times and what else is another one on each server."""
    text = re.sub(r"\d{4}-\d\d-\d\d[T ][\d:.]+ ?(Z|[+-]\d\d:?\d\d)?( UTC)?", "TIME", text)
    text = re.sub(r"(?i)\b(\d+|an?|about an?|less than an?) (second|minute|hour|day)s? ago|\bjust now\b|\bnow\b", "AGO", text)
    text = re.sub(r"\b[0-9a-f]{40}([0-9a-f]{24})?\b|\b(?=[0-9a-f]*\d)[0-9a-f]{7,12}\b", "SHA", text)
    return re.sub(r"\d+", "N", text)


def address_of(path):
    """A path as a kind of address: numbers and ids are not told apart."""
    path, _, query = path.partition("?")
    path = path.removeprefix("/api/v1/")
    parts = [("{sha}" if re.fullmatch(r"[0-9a-f]{40}", p) else "{n}" if p.isdigit() else p) for p in path.split("/")]
    last = parts[-1].rpartition(".")
    if last[0].isdigit():
        parts[-1] = "{n}." + last[2]
    names = "&".join(sorted({q.partition("=")[0] for q in query.split("&") if q}))
    return "/".join(parts) + ("?" + names if names else "")


class Call:
    def __init__(self, method, path, asked, status, headers, answer):
        self.method, self.path, self.asked, self.status, self.headers, self.answer = method, path, asked, status, headers, answer

    @property
    def json(self):
        try:
            return json.loads(self.answer)
        except ValueError:
            return None

    @property
    def is_api(self):
        return self.path.startswith("/api/")

    def __str__(self):
        return f"{self.method} {address_of(self.path)} {self.status}"


class Proxy:
    """Stands between a client and a server and writes down everything. Clients see its address only."""

    def __init__(self):
        self.calls, self.target = [], None
        proxy = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *_):
                pass

            def pass_on(self):
                asked = self.asked()
                link = http.client.HTTPConnection(proxy.target, timeout=60)
                try:
                    headers = {k: v for k, v in self.headers.items() if k.lower() not in ("connection", "transfer-encoding", "content-length", "accept-encoding", "expect")}
                    link.request(self.command, self.path, body=asked or (b"" if self.command in ("POST", "PUT", "PATCH") else None), headers=headers)
                    got = link.getresponse()
                    answer = got.read()
                finally:
                    link.close()
                proxy.calls.append(Call(self.command, self.path, asked, got.status, got.headers, answer))
                self.send_response_only(got.status, got.reason)
                for k, v in got.headers.items():
                    if k.lower() not in ("connection", "transfer-encoding", "content-length"):
                        self.send_header(k, v)
                if got.status != 204:
                    self.send_header("Content-Length", str(len(answer)))
                self.end_headers()
                self.wfile.write(answer)

            def asked(self):
                if "chunked" not in self.headers.get("Transfer-Encoding", ""):
                    return self.rfile.read(int(self.headers.get("Content-Length") or 0))
                out = b""
                while size := int(self.rfile.readline().split(b";")[0], 16):
                    out += self.rfile.read(size)
                    self.rfile.readline()
                self.rfile.readline()
                return out

            do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = pass_on

        class Quiet(http.server.ThreadingHTTPServer):
            daemon_threads = True

            def handle_error(self, *_):
                """A client that hangs up is nothing to tell."""

        self.server = Quiet(("127.0.0.1", 0), Handler)
        self.address = f"127.0.0.1:{self.server.server_address[1]}"
        self.url = f"http://{self.address}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class Step:
    """One command, what it said and what it asked for."""

    def __init__(self, name, words, code, out, err, calls):
        self.name, self.words, self.code, self.out, self.err, self.calls = name, words, code, out, err, calls
        # Whether it is about something that we do not have.
        self.is_missing, self.key = False, ""

    @property
    def said(self):
        return self.out + self.err

    @property
    def asks(self):
        """Its requests to the API, each kind once, in their order."""
        return list(dict.fromkeys(str(c) for c in self.calls if c.is_api))

    def __str__(self):
        return f"{self.name}: exit {self.code}\n{self.said}\n" + "\n".join(self.asks)


class World:
    """Bob's repositories on a server, with people, branches and labels, the same on every server."""

    def __init__(self, where, proxy, tokens, clients):
        self.dir, self.proxy, self.tokens, self.clients = where, proxy, tokens, clients
        self.steps, self.patience = [], 0
        self.home = where / "home"
        self.home.mkdir()
        self.clone = where / "tool"

    def api(self, who, method, path, body=None):
        """A request that is not written down."""
        link = http.client.HTTPConnection(self.proxy.target, timeout=30)
        try:
            data = None if body is None else json.dumps(body)
            link.request(method, "/api/v1/" + path, body=data, headers={"Authorization": f"token {self.tokens[who]}", "Content-Type": "application/json", "Host": self.proxy.address})
            answer = link.getresponse()
            text = answer.read()
        finally:
            link.close()
        if answer.status >= 400:
            raise AssertionError(f"{method} {path}: {answer.status} {text[:500]}")
        return json.loads(text) if text and text[:1] in b"{[" else None

    def git(self, *words, where=None, **more):
        r = subprocess.run(["git", *map(str, words)], cwd=where or self.clone, env={**GIT, "HOME": str(self.home), **more}, capture_output=True, encoding="utf-8", timeout=60)
        if r.returncode:
            raise AssertionError(f"git {words}: {r.stderr}")
        return r.stdout.strip()

    def fill(self):
        """Repositories, branches, labels and access."""
        login = base64.b64encode(f"bob:{self.tokens['bob']}".encode()).decode()
        (self.home / ".gitconfig").write_text(
            "[user]\n\tname = Bob\n\temail = bob@example.com\n[init]\n\tdefaultBranch = main\n"
            f'[http "{self.proxy.url}/"]\n\textraHeader = Authorization: Basic {login}\n')
        self.api("bob", "POST", "user/repos", {"name": "tool", "private": False, "description": "Does it"})
        self.clone.mkdir()
        self.git("init", "-q")
        self.git("remote", "add", "origin", f"{self.proxy.url}/bob/tool.git")
        for path, text in [("README.md", "# Tool\n"), ("a.txt", "".join(f"line {i}\n" for i in range(1, 21))), ("src/b.txt", "b\n")]:
            (self.clone / path).parent.mkdir(exist_ok=True)
            (self.clone / path).write_text(text)
            self.git("add", path)
            self.git("commit", "-qm", f"Add {path}")
        self.git("tag", "v0.1")
        for topic in TOPICS:
            self.git("checkout", "-qb", topic, "main")
            (self.clone / f"{topic}.txt").write_text(f"{topic}\n")
            (self.clone / "a.txt").write_text("".join(f"line {i}\n" for i in range(1, 21)).replace("line 3\n", "third\n") if topic == TOPICS[0] else (self.clone / "a.txt").read_text())
            self.git("add", ".")
            self.git("commit", "-qm", f"Work on {topic}")
        self.git("checkout", "-q", "main")
        self.git("push", "-q", "origin", "main")
        self.git("push", "-q", "origin", "--all")
        self.git("push", "-q", "origin", "--tags")
        self.git("fetch", "-q", "origin")
        self.git("branch", "-u", "origin/main")
        for name, colour in [("bug", "#ee0701"), ("feature", "#0052cc")]:
            self.api("bob", "POST", "repos/bob/tool/labels", {"name": name, "color": colour, "description": f"A {name}"})
        self.api("bob", "POST", "repos/bob/tool/milestones", {"title": "1.0", "description": "First"})
        self.api("bob", "PUT", "repos/bob/tool/collaborators/carol", {"permission": "write"})
        self.api("carol", "POST", "user/repos", {"name": "gear", "private": False, "auto_init": True})
        self.api("bob", "POST", "orgs", {"username": "acme", "full_name": "Acme", "visibility": "public"})
        self.api("bob", "POST", "orgs/acme/repos", {"name": "engine", "private": False, "auto_init": True})
        self.api("bob", "POST", "orgs/acme/labels", {"name": "shared", "color": "#00ff00"})
        self.report(self.head("topic-1"), "success")

    def head(self, branch):
        return self.git("rev-parse", branch)

    def report(self, commit, state, context="build"):
        self.api("bob", "POST", f"repos/bob/tool/statuses/{commit}", {"state": state, "context": context, "description": "It ran", "target_url": "https://ci.example/1"})

    def run(self, client, *words, name=None, stdin="", where=None, **more):
        """Runs a client in Bob's clone. The step is called after the words up to the first that names something."""
        settings = {
            "HOME": str(self.home), "XDG_CONFIG_HOME": str(self.home / "config"), "XDG_DATA_HOME": str(self.home / "data"), "XDG_CACHE_HOME": str(self.home / "cache"),
            "PATH": os.environ["PATH"], "TZ": "UTC", "LANG": "C.UTF-8", "NO_COLOR": "1", "TERM": "dumb", "BROWSER": "true", "EDITOR": "true",
            "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0"}
        if client == "gt":
            settings |= {"GITEA_TOKEN": self.tokens["bob"], "GITEA_INSTANCE_URL": self.proxy.url, "GITEA_CLI_CONFIG_DIR": str(self.home / "gt"),
                         "GITEA_CLI_NO_UPDATE_NOTIFIER": "1", "GITEA_CLI_NO_EXTENSIONS": "1"}
            first = []
        else:
            first = ["--host", self.proxy.url, "--style", "minimal"]
        before = len(self.proxy.calls)
        r = subprocess.run([str(self.clients[client]), *first, *map(str, words)], cwd=where or self.clone, env={**settings, **more}, input=stdin,
                           capture_output=True, encoding="utf-8", errors="replace", timeout=60)
        step = Step(name or f"{client} {' '.join(map(str, words))}", words, r.returncode, r.stdout, r.stderr, self.proxy.calls[before:])
        if self.patience and any(b"try again later" in c.answer for c in step.calls):
            time.sleep(self.patience)
            return self.run(client, *words, name=name, stdin=stdin, where=where, **more)
        return self.kept(step)

    def kept(self, step):
        """Gives the step a key that no other has, the same on every server."""
        step.key = masked(step.name)
        while any(s.key == step.key for s in self.steps):
            step.key += ", again"
        self.steps.append(step)
        return step

    def ask(self, who, method, path, body=None):
        """A request as T3 Code sends it, as a step of its own."""
        link = http.client.HTTPConnection(self.proxy.address, timeout=30)
        before = len(self.proxy.calls)
        try:
            headers = {"Authorization": f"token {self.tokens[who]}", "Accept": "application/json", **({"Content-Type": "application/json"} if body is not None else {})}
            link.request(method, "/api/v1/" + path, body=None if body is None else json.dumps(body), headers=headers)
            answer = link.getresponse()
            text = answer.read()
        finally:
            link.close()
        step = Step(f"t3 {method} {address_of(path)}", [method, path], 0 if answer.status < 400 else 1, text.decode(errors="replace"), "", self.proxy.calls[before:])
        return self.kept(step)
