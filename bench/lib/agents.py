"""Work for agents: the tasks of bench/TASKS.md, by API and by command line.

Each task runs twice: through a proxy that counts requests and bytes, and directly, with the clock on.
"""

import base64
import json
import re
import socket
import threading
import time

from . import machine, prepare, server as servers
from .parts import on_client
from .prepare import podman
from .products import FORGEJO, GITEA, OURS
from .server import PASSWORD, PORT

V1 = "/api/v1"
REQUEST = re.compile(rb"(?:GET|HEAD|POST|PUT|PATCH|DELETE) \S+ HTTP/1\.1\r\n")


class Counter:
    """A proxy on a port of its own that passes everything on, and counts."""

    def __init__(self, port):
        self.port, self.requests, self.bytes = port, 0, 0
        self.lock = threading.Lock()
        self.socket = socket.create_server(("127.0.0.1", port))
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        while True:
            try:
                here, _ = self.socket.accept()
            except OSError:
                return
            there = socket.create_connection(("127.0.0.1", PORT))
            for source, target, up in ((here, there, True), (there, here, False)):
                threading.Thread(target=self.copy, args=(source, target, up), daemon=True).start()

    def copy(self, source, target, up):
        try:
            while data := source.recv(1 << 16):
                with self.lock:
                    if up:
                        self.requests += len(REQUEST.findall(data))
                    else:
                        self.bytes += len(data)
                target.sendall(data)
        except OSError:
            pass
        finally:
            try:
                target.shutdown(socket.SHUT_WR)
            except OSError:
                pass

    def close(self):
        # Wakes the thread that waits in accept(). Without it the port would stay in use.
        self.socket.shutdown(socket.SHUT_RDWR)
        self.socket.close()


class Agent:
    """Asks one server through one port, and keeps what it was told."""

    def __init__(self, server, port, name):
        self.server, self.port, self.name = server, port, name
        self.token, self.told, self.outcomes = server.facts["token"], [], []
        self.http = f"http://ada:{self.token}@127.0.0.1:{port}/ada"

    def ask(self, method, path, body=None, token=None, head=(), expect=(200, 201, 204, 206)):
        port, servers.PORT = servers.PORT, self.port
        try:
            status, data = self.server.ask(method, path, body, token or self.token, head)
        finally:
            servers.PORT = port
        text = data.decode("utf-8", "replace")
        self.told.append(text)
        if expect and status not in expect:
            raise RuntimeError(f"{self.server.variant}: {method} {path} gave {status}: {text[:500]}")
        return status, text

    def git(self, script):
        on_client("mkdir -p agent; cd agent\n" + script)


def basic():
    return {"Authorization": "Basic " + base64.b64encode(f"ada:{PASSWORD}".encode()).decode()}


# By API

def find_and_read(a):
    name, page = "files-backend.c", 1
    # Blood Source gives up to 10,000 entries for a request, Forgejo and Gitea up to 1,000.
    each = 10_000 if a.server.program == OURS else 1_000
    while True:
        _, text = a.ask("GET", f"{V1}/repos/ada/git/git/trees/main?recursive=true&per_page={each}&page={page}")
        found = [e["path"] for e in json.loads(text)["tree"] if e["path"].rsplit("/", 1)[-1] == name]
        if found:
            break
        page += 1
        assert page < 20
    _, text = a.ask("GET", f"{V1}/repos/ada/git/raw/{found[0]}?ref=main", head={"Range": "bytes=0-2047"})
    assert "refs" in text


def find_and_read_git(a):
    done = podman("exec", "-i", "bs3b-bench-client", "taskset", "-c", ",".join(map(str, machine.CLIENT)), "sh", "-s", input=f"""set -e; cd /work; mkdir -p agent; cd agent
git clone -q --depth 1 --filter=blob:none --no-checkout {a.http}/git.git {a.name}; cd {a.name}
path=$(git ls-tree -r --name-only HEAD | grep '/files-backend\\.c$'); echo $path; git show HEAD:$path | head -c 2048""")
    assert "refs/files-backend.c" in done.stdout
    a.told.append(done.stdout)


def branch(a, name):
    """A branch with two commits on top of what the server made."""
    a.git(f"""git clone -q {a.http}/{name}.git {name}; cd {name}; git checkout -q -b feature
printf 'one\\ntwo\\nthree\\n' > notes.txt; git add notes.txt; git commit -qm 'Add notes'
printf '\\nSee notes.txt.\\n' >> README.md; git commit -qam 'Name the notes'; git push -q origin feature""")


def new_repository(a, name):
    a.ask("POST", f"{V1}/user/repos", {"name": name, "private": False, "auto_init": True, "default_branch": "main"})


def branch_and_diff(a):
    new_repository(a, a.name)
    branch(a, a.name)
    if a.server.program == GITEA:
        _, text = a.ask("GET", f"{V1}/repos/ada/{a.name}/compare/main...feature?output=diff")
    elif a.server.program == FORGEJO:
        # Its API gives no diff between branches, but the page has an address for it.
        _, text = a.ask("GET", f"/ada/{a.name}/compare/main...feature.diff")
    else:
        _, text = a.ask("GET", f"{V1}/repos/ada/{a.name}/compare/main...feature")
        text = "".join(a.ask("GET", f"{V1}/repos/ada/{a.name}/git/commits/{c['sha']}.diff")[1] for c in json.loads(text)["commits"])
    assert "+three" in text and "+See notes.txt." in text, text


def file_history(a):
    _, text = a.ask("GET", f"{V1}/repos/ada/git/commits?sha=main&path=convert.c&limit=10&stat=false&verification=false&files=false")
    # Gitea ignores `limit` together with `path`, as its API description says, and gives 50.
    assert len(json.loads(text)) == (50 if a.server.program == GITEA else 10)


def before_private_token(a):
    """Two private repositories, and the most limited token that each has."""
    for name in (a.name, a.name + "-other"):
        a.ask("POST", f"{V1}/user/repos", {"name": name, "private": True, "auto_init": True, "default_branch": "main"})
    if a.server.program == OURS:
        number = json.loads(a.ask("GET", f"{V1}/repos/ada/{a.name}")[1])["id"]
        body, path = {"name": a.name, "scopes": ["read:repository"], "repositories": [number]}, "/api/blood-source/v1/accounts/ada/tokens"
    else:
        body, path = {"name": a.name, "scopes": ["read:repository"]}, f"{V1}/users/ada/tokens"
        if a.server.program == FORGEJO:
            body["repositories"] = [{"owner": "ada", "name": a.name}]
    status, data = a.server.ask("POST", path, body, head=basic(), expect=(200, 201))
    found = json.loads(data)
    a.small = found.get("sha1") or found.get("token") or found["secret"]


def private_token(a):
    readme = f"{V1}/repos/ada/{a.name}"
    a.outcomes = [
        ["reads a file", a.ask("GET", f"{readme}/raw/README.md?ref=main", token=a.small, expect=None)[0]],
        ["changes a file", a.ask("POST", f"{readme}/contents/new.txt", {"content": "eA==", "message": "x", "branch": "main"}, token=a.small, expect=None)[0]],
        ["sees another private repository", a.ask("GET", f"{V1}/repos/ada/{a.name}-other", token=a.small, expect=None)[0]],
    ]


def before_errors(a):
    new_repository(a, a.name)


def errors(a):
    for what, words in (
        ("a file that does not exist", ("GET", f"{V1}/repos/ada/git/contents/no-such-file.c?ref=main")),
        ("a branch that does not exist", ("GET", f"{V1}/repos/ada/git/commits?sha=no-such-branch&limit=1")),
        ("a wrong token", ("GET", f"{V1}/user", None, "0" * 40)),
        ("a name that is taken", ("POST", f"{V1}/user/repos", {"name": a.name})),
    ):
        status, text = a.ask(*words, expect=None)
        a.outcomes.append([what, status, text.strip().replace(a.name, "NAME").replace(str(a.port), "PORT")])


def before_merge_request(a):
    new_repository(a, a.name)
    branch(a, a.name)
    # Both note new branches a moment after the push.
    time.sleep(2)


def merge_request(a):
    where = f"{V1}/repos/ada/{a.name}/pulls"
    number = json.loads(a.ask("POST", where, {"title": "Add notes", "body": "Please look.", "head": "feature", "base": "main"})[1])["number"]
    diff = a.ask("GET", f"{where}/{number}.diff")[1]
    assert "+three" in diff
    if a.port != PORT:
        # How often one has to ask until it can be merged is chance, and shall not be counted.
        for _ in range(100):
            if json.loads(a.server.ask("GET", f"{where}/{number}", token=a.token)[1])["mergeable"]:
                break
            time.sleep(0.1)
    a.ask("POST", f"{where}/{number}/reviews", {"event": "COMMENT", "body": "", "comments": [{"path": "notes.txt", "new_position": 2, "body": "Should this be 2?"}]})
    for _ in range(50):
        if a.ask("POST", f"{where}/{number}/merge", {"Do": "merge"}, expect=(200, 405))[0] == 200:
            return
        time.sleep(0.1)
    raise AssertionError("it was never merged")


# By command line

def tool(a, script):
    """Runs a script with the command lines at hand, signed in, and keeps what it prints."""
    home = f"/work/agent/home-{a.name}"
    done = podman("exec", "-i", "bs3b-bench-client", "taskset", "-c", ",".join(map(str, machine.CLIENT)), "sh", "-s", input=f"""set -e; export HOME={home} NO_COLOR=1 PATH=/tools:$PATH; cd {home}; HOST=http://127.0.0.1:{a.port}
{script}""", ok=False)
    assert done.returncode == 0, (a.server.variant, (done.stdout + done.stderr).replace(a.token, "…")[-2000:])
    a.told.append(done.stdout + done.stderr)


def before_command_line(a):
    sign_in = f"echo {a.token} | gt auth login --host $HOST --with-token --credential-store file" if a.server.program == GITEA else f"fj -H $HOST auth add-token {a.token}"
    podman("exec", "-i", "bs3b-bench-client", "taskset", "-c", ",".join(map(str, machine.CLIENT)), "sh", "-s", input=f"""set -e; H=/work/agent/home-{a.name}; mkdir -p $H; cd $H; export HOME=$H
git config --global user.name Ada; git config --global user.email ada@example.org; git config --global credential.helper store
git config --global push.autoSetupRemote true; git config --global --add safe.directory '*'
echo "http://ada:{a.token}@127.0.0.1%3a{a.port}" > .git-credentials
# The server names its own address. What Git asks there has to pass the proxy that counts, too.
[ {a.port} = {PORT} ] || git config --global url.http://127.0.0.1:{a.port}/.insteadOf http://127.0.0.1:{PORT}/
git init -q -b main {a.name}; cd {a.name}; echo '# Notes' > README.md; git add .; git commit -qm Begin""")
    tool(a, sign_in)
    a.told.clear()


def by_command_line(step):
    def run(a):
        ours = a.server.program != GITEA
        work = "git checkout -q -b feature; printf 'one\\ntwo\\nthree\\n' > notes.txt; git add .; git commit -qm 'Add notes'; echo 'See notes.txt.' >> README.md; git commit -qam 'Name the notes'; git push -q"
        create = f"fj -H $HOST repo create {a.name} -p" if ours else f"gt repo create {a.name} --source . --push --public"
        if step == "create":
            # Without a merge request neither shows the difference of two branches, so git does.
            tool(a, f"cd {a.name}; {create}; {work}; git diff main...feature")
        elif step == "history":
            tool(a, "gt commit list --path convert.c --limit 10 --repo $HOST/ada/git")
        else:
            # `fj` cannot comment on a line of a diff, only on the whole.
            tool(a, f"cd {a.name}; " + ("""fj pr create --base main --head feature --body 'Please look.' 'Add notes'
fj pr view 1 diff; fj pr comment 1 'notes.txt, line 2: should this be 2?'; fj pr merge 1""" if ours else """gt pr create --base main --head feature --title 'Add notes' --body 'Please look.'
gt pr diff 1; echo '[{"path": "notes.txt", "new_position": 2, "body": "Should this be 2?"}]' > ../comments.json
gt pr review 1 --comment --comments-file ../comments.json; gt pr merge 1 --merge --yes"""))
    return run


def before_cli_merge_request(a):
    before_command_line(a)
    by_command_line("create")(a)
    a.told.clear()
    time.sleep(2)


BOTH = (FORGEJO, GITEA)
TASKS = [
    ("find-and-read", None, find_and_read, (OURS, *BOTH)),
    ("find-and-read-git", None, find_and_read_git, (OURS, *BOTH)),
    ("branch-and-diff", None, branch_and_diff, (OURS, *BOTH)),
    ("file-history", None, file_history, (OURS, *BOTH)),
    ("private-token", before_private_token, private_token, (OURS, *BOTH)),
    ("errors", before_errors, errors, (OURS, *BOTH)),
    ("merge-request", before_merge_request, merge_request, BOTH),
    ("command-line-create", before_command_line, by_command_line("create"), (OURS, *BOTH)),
    ("command-line-history", before_command_line, by_command_line("history"), (GITEA,)),
    ("command-line-merge-request", before_cli_merge_request, by_command_line("merge-request"), BOTH),
]


def agents(server, tools):
    import tiktoken
    words = tiktoken.get_encoding(prepare.LOCK["tokeniser"]["encoding"])
    out = {}
    server.start()
    server.settle(30)
    podman("exec", "bs3b-bench-client", "sh", "-c", "find /work -mindepth 1 -delete; git config --global safe.directory '*'")
    counter = Counter(PORT + 5)
    try:
        for number, (name, before, run, who) in enumerate(TASKS):
            if server.program not in who:
                continue
            # What is counted is the same each time, so once is enough, and after the clock.
            for how, port in (("timed", PORT), ("counted", counter.port))[:1 if tools["round"] else 2]:
                a = Agent(server, port, f"task-{number}-{how}")
                if before:
                    before(a)
                a.told.clear()
                server.settle(30)
                counter.requests = counter.bytes = 0
                begin = time.perf_counter()
                run(a)
                took = (time.perf_counter() - begin) * 1000
                if how == "timed":
                    out[f"agents/{name}/ms"] = took
                else:
                    time.sleep(0.1)
                    out[f"agents/{name}/requests"], out[f"agents/{name}/bytes"] = counter.requests, counter.bytes
                    out[f"agents/{name}/tokens"] = sum(len(words.encode(text, disallowed_special=())) for text in a.told)
                    if a.outcomes:
                        tools["outcomes"].setdefault(name, {})[server.variant] = a.outcomes
    finally:
        counter.close()
    return out
