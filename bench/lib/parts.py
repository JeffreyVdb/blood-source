"""The parts of the benchmark. Each visit is one server that was just started, and gives one value for each name.

A visit gives a flat table: "page/home/cpu_ms": 12.3. bench/tables makes everything else from these.
"""

import os
import re
import statistics
import subprocess
import time

from . import machine, pages, prepare
from .prepare import say
from .products import NO_CACHE, OURS, plain_of
from .repos import git
from .server import PORT, SSH_PORT, STATE, Sampler, Server, podman


class Disturbed(Exception):
    """Somebody else used the machine: this visit does not count."""


class Watch:
    """Rule 1 of bench/TASKS.md."""

    def __enter__(self):
        self.before = machine.ticks()
        return self

    def __exit__(self, kind, *_):
        if kind:
            return
        after = machine.ticks()
        stolen = machine.stolen(self.before, after)
        if stolen > 0.02:
            raise Disturbed(f"{stolen:.1%} of the time went to other machines")


def middle(took):
    return statistics.median(took)


def percentile(values, part):
    values = sorted(values)
    return values[min(len(values) - 1, int(len(values) * part))]


# Pages, load, memory and start

def once(kind, server, sources, names):
    """Page views that nobody asked for before, with the requests that the page of the same kind makes."""
    commit = git(sources["git"], "rev-parse", "main")
    if server.program == OURS:
        path = "/ada/git/src/branch/main/{}" if kind == "file" else "/ada/git/commit/{}"
        data = "200:/api/blood-source/v1/page" + path
        end = [f"200:/api/blood-source/v1/repos/ada/git/files?commit={commit}"] if kind == "file" else []
        parts = ["200:" + path, data, "401:/api/blood-source/v1/session", data + "?patient=1", *end]
    elif kind == "file":
        parts = ["200:/ada/git/src/branch/main/{}"]
        if server.program == "gitea":
            parts.append("200:/ada/git/tree-view/branch/main/?sub_path={}")
    else:
        parts = ["200:/ada/git/commit/{}"]
    return [f"{kind}-once\t" + " ".join(parts).replace("{}", name) for name in names]


def never_asked(sources):
    """Files and commits of git/git in an order from a fixed seed. Only text files with plain names."""
    import random
    files = [f for f in git(sources["git"], "ls-tree", "-r", "--name-only", "main").splitlines() if re.fullmatch(r"[\w./-]+\.(c|h|sh|adoc|txt|perl|py)", f) and f != "convert.c"]
    commits = [c for c in git(sources["git"], "rev-list", "--no-merges", "-6000", "main").split() if c != pages.SMALL_DIFF]
    dice = random.Random("bench once")
    dice.shuffle(files)
    dice.shuffle(commits)
    return files, commits


def page_views(server, asks, out, name, lines, warm, count, cycles=False):
    """One page after the other over one connection."""
    if warm:
        pages.load_lines(server, lines, 1, views=warm)
    server.settle(20)
    counters, cpu, before = server.counters() if cycles else None, server.cpu(), machine.ticks()
    done = pages.load_lines(server, lines, 1, views=count)
    if cycles:
        after = server.counters()
        for key in ("cycles", "instructions"):
            out[f"page/{name}/{key}"] = (after[key] - counters[key]) / count
    else:
        out[f"page/{name}/server_ms"] = middle([ms for _, ms in done["views"]])
        out[f"page/{name}/bytes"] = done["bytes"] / count
    out[f"page/{name}/cpu_ms"] = (server.cpu() - cpu) / count
    out[f"page/{name}/client_share"] = machine.used(before, machine.ticks(), machine.CLIENT)


def under_load(server, out, name, lines, seconds, connections=16):
    with Sampler(server) as sampler:
        cpu, before = server.cpu(), machine.ticks()
        done = pages.load_lines(server, lines, connections, seconds=seconds, views=len(lines) if name == "once" else 0)
        after = machine.ticks()
        cpu = server.cpu() - cpu
    took = [ms for _, ms in done["views"]]
    out[f"load/{name}/views_per_s"] = len(took) / done["ms"] * 1000
    out[f"load/{name}/p50_ms"] = percentile(took, 0.5)
    out[f"load/{name}/p95_ms"] = percentile(took, 0.95)
    out[f"load/{name}/p99_ms"] = percentile(took, 0.99)
    out[f"load/{name}/cpu_ms"] = cpu / len(took)
    out[f"load/{name}/client_share"] = machine.used(before, after, machine.CLIENT)
    for key, value in sampler.most.items():
        out[f"load/{name}/memory/{key}"] = value


def resources(server, tools):
    """Start, memory and many at once. The same steps for every variant, or they could not be compared."""
    out, quick = {}, tools["quick"]
    machine.drop_caches()
    out |= {f"start/{k}": v for k, v in server.start().items()}
    if server.variant != NO_CACHE:
        # Nobody has asked for a page yet: the first one makes their memory grow for good.
        begin = time.monotonic()
        time.sleep(1 if quick else 5)
        cpu, since = server.cpu(), time.monotonic()
        time.sleep(max(0, (3 if quick else 15) - (time.monotonic() - begin)))
        out["idle/cpu_ms_per_s"] = (server.cpu() - cpu) / (time.monotonic() - since)
        out |= {f"idle/{k}": v for k, v in server.memory().items()}
    lines = pages.lines(tools["requests"][NO_CACHE if server.variant == NO_CACHE else server.program], pages.mix())
    # Not counted: their caches fill during the first views.
    pages.load_lines(server, lines, 16, seconds=2 if quick else 5)
    under_load(server, out, "mixed", lines, 3 if quick else 10)
    time.sleep(1 if quick else 5)
    out |= {f"after/{k}": v for k, v in server.memory().items()}
    out["after/peak"] = server.peak()
    return out


def page_part(server, tools):
    """Each page by itself."""
    out, quick, keeps = {}, tools["quick"], server.variant != NO_CACHE
    server.start()
    requests = tools["requests"][server.variant]
    for name in requests:
        # A server that keeps nothing has nothing to warm up.
        page_views(server, requests, out, name, pages.lines(requests, [name]), (2 if quick else 10) if keeps else 0, 5 if quick else 10)
    if keeps:
        for kind, names in zip(("file", "diff"), tools["once"]):
            some = names[:10 if quick else 30]
            page_views(server, requests, out, f"{kind}-once", once(kind, server, tools["sources"], some), 0, len(some))
        rest = [line for pair in zip(*(once(kind, server, tools["sources"], names[100:]) for kind, names in zip(("file", "diff"), tools["once"]))) for line in pair]
        under_load(server, out, "once", rest, 3 if quick else 10)
    return out


def two_gits(prefix):
    """Directories with the Git of the image or that of Debian 13, both on the same machine."""
    def run(server, tools):
        out, keeps = {}, server.variant != NO_CACHE
        server.start()
        requests = tools["requests"][server.variant]
        for name in ("home", "dir"):
            page_views(server, requests, out, name, pages.lines(requests, [name]), (2 if tools["quick"] else 10) if keeps else 0, 5 if tools["quick"] else 10)
        return {f"{prefix}/{k}": v for k, v in out.items()}
    return run


def quiet_before(seconds=3):
    """Rule 4 of bench/TASKS.md: waits up to 10 minutes until nobody else uses the cores of the test."""
    cores = sorted({t for cpu in machine.SERVER for t in machine.siblings(cpu)})
    end = time.monotonic() + 600
    while time.monotonic() < end:
        before = machine.ticks()
        time.sleep(seconds)
        if machine.used(before, machine.ticks(), cores) <= 0.05:
            return
    raise Disturbed("the cores were in use before the visit")


def cycles(server, tools):
    """Cycles in user space, on a machine that allows it."""
    out, quick = {}, tools["quick"]
    quiet_before()
    server.start()
    server.settle(30)
    cpu, before = server.cpu(), machine.ticks()
    requests = tools["requests"][server.program]
    for name in requests:
        page_views(server, requests, out, name, pages.lines(requests, [name]), 5, 5 if quick else 20, cycles=True)
    for kind, names in zip(("file", "diff"), tools["once"]):
        some = names[:10 if quick else 60]
        page_views(server, requests, out, f"{kind}-once", once(kind, server, tools["sources"], some), 0, len(some), cycles=True)
    out |= git_operations(server, tools, ("clone", "push"), cycles=True)
    # Rule 4: what others did on the cores of the server, and on the other thread of each of them.
    after, own = machine.ticks(), (server.cpu() - cpu) / 10
    whole = sum(after[c][0] - before[c][0] for c in machine.SERVER)
    others = [t for c in machine.SERVER for t in machine.siblings(c) if t not in machine.SERVER]
    strange = max(machine.used(before, after, machine.SERVER) - own / whole, machine.used(before, after, others) if others else 0)
    if strange > 0.05:
        raise Disturbed(f"others used {strange:.1%} of the cores")
    out["cycles/others"] = strange
    return out


# In the browser

def in_browser(server, tools):
    out, keeps = {}, server.variant != NO_CACHE
    server.start()
    if keeps:
        first = pages.browser(tools["pages"][:1], "time")["pages"]["home"][0]
        out |= {f"browser/home-after-start/{k}": first[k] for k in ("first", "complete", "largest")}
        warm_up(server, tools)
    for name, visits in pages.browser(tools["pages"], "time" if keeps else "once")["pages"].items():
        for which, seen in zip(("visit", "again"), visits):
            out |= {f"browser/{name}/{which}/{k}": v for k, v in seen.items() if v is not None}
    return out


def warm_up(server, tools):
    """Ten views of every page, as in the part "pages", so that the caches of all are filled."""
    pages.load_lines(server, [f"{p['name']}\t200:{p['path']}" for p in tools["pages"]], 1, views=(2 if tools["quick"] else 10) * len(tools["pages"]))
    if server.program == OURS:
        # Its pages are empty without their data.
        pages.load_lines(server, [f"{p['name']}\t200:/api/blood-source/v1/page{p['path']}?patient=1" for p in tools["pages"]], 1, views=len(tools["pages"]))
    server.settle(60)


# Git

CLIENT = "bs3b-bench-client"
SSH = "ssh -F none -i /key -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o IdentitiesOnly=yes"


def client():
    """A container for the Git of the client, with its clones in memory."""
    podman("rm", "-f", "-t", "0", CLIENT, ok=False)
    podman("run", "-d", "--name", CLIENT, "--network", "host", "--tmpfs", "/work:size=5g,mode=777", "-v", f"{prepare.repos.PLACE}:/sources:ro", "-v", f"{STATE}/key:/key.host:ro", "-v", f"{prepare.BIN}:/tools:ro",
           "-e", "HOME=/work", "-e", "GIT_CONFIG_NOSYSTEM=1", "-e", f"GIT_SSH_COMMAND={SSH}", "-e", "GIT_TERMINAL_PROMPT=0",
           "-e", "GIT_AUTHOR_NAME=Ada", "-e", "GIT_AUTHOR_EMAIL=ada@example.org", "-e", "GIT_COMMITTER_NAME=Ada", "-e", "GIT_COMMITTER_EMAIL=ada@example.org",
           "bs3b-bench-image", "sh", "-c", "cp /key.host /key; chmod 600 /key; touch /ready; exec sleep infinity")
    while podman("exec", CLIENT, "test", "-e", "/ready", ok=False).returncode:
        time.sleep(0.1)
    # git/git belongs to somebody else in here.
    podman("exec", CLIENT, "git", "config", "--global", "safe.directory", "*")


def on_client(script):
    """Runs a script on the client. `t NAME command…` in it runs a command and notes its milliseconds."""
    head = 'set -eu\ncd /work\nt() { n=$1; shift; a=$(date +%s%N); "$@" > /tmp/out 2>&1 || { cat /tmp/out; echo "FAILED: $n"; exit 1; }; b=$(date +%s%N); echo "TIME $n $(( (b - a) / 1000 ))"; }\n'
    done = podman("exec", "-i", CLIENT, "taskset", "-c", ",".join(map(str, machine.CLIENT)), "sh", "-s", input=head + script, ok=False)
    assert done.returncode == 0, re.sub(r"ada:[^@]+@", "ada:…@", done.stdout[-3000:] + done.stderr[-1500:])
    times = {}
    for name, micros in re.findall(r"^TIME (\S+) (\d+)$", done.stdout, re.M):
        times.setdefault(name, []).append(int(micros) / 1000)
    return times


def operation(server, out, name, script, count, wait=None, cycles=False):
    """Runs a script with `count` operations called `name`, and what the server used for each until it settled."""
    server.settle(120)
    counters = server.counters() if cycles else None
    # What waits in memory is written now, or it would be missing or belong to somebody else.
    os.sync()
    cpu, disk = server.cpu(), server.disk()
    before = machine.ticks()
    times = on_client(script)
    out[f"git/{name}/client_share"] = machine.used(before, machine.ticks(), machine.CLIENT)
    for key, took in times.items():
        out[f"git/{key}/ms"] = middle(took)
    server.settle(120)

    def note(suffix=""):
        if cycles:
            after = server.counters()
            for key in ("cycles", "instructions"):
                out[f"git/{name}{suffix}/{key}"] = (after[key] - counters[key]) / count
        out[f"git/{name}{suffix}/cpu_ms"] = (server.cpu() - cpu) / count
        os.sync()
        now = server.disk()
        if disk and now:
            out[f"git/{name}{suffix}/read_bytes"] = (now["rbytes"] - disk["rbytes"]) / count
            out[f"git/{name}{suffix}/written_bytes"] = (now["wbytes"] - disk["wbytes"]) / count
    note()
    if wait:
        # What the server does later also belongs to the push.
        time.sleep(wait)
        server.settle(120)
        note("-later")


def commits(http, name, count):
    on_client(f"""git clone -q /sources/{name}.git a; cd a
for i in $(seq {count}); do echo "line $i" >> docs/notes.md; git commit -qam "Change $i"; git tag c$i; done
cd ..; git clone -q --bare {http}/{name}.git b""")


def git_operations(server, tools, which=("clone", "push"), cycles=False):
    out, quick, token = {}, tools["quick"], server.facts["token"]
    http = f"http://ada:{token}@127.0.0.1:{PORT}/ada"
    ssh = f"ssh://git@127.0.0.1:{SSH_PORT}/ada"
    podman("exec", CLIENT, "sh", "-c", "find /work -mindepth 1 -delete; git config --global safe.directory '*'")
    go = lambda name, script, count=1, **more: operation(server, out, name, script, count, cycles=cycles, **more)  # noqa: E731
    small = 2 if quick else 5
    if "clone" in which:
        # Every pack has been read before the clock runs.
        podman("exec", server.name, "sh", "-c", "find /state/data -name '*.pack' -exec cat {} + > /dev/null")
        on_client(f"git clone -q --bare {http}/small.git w && rm -rf w")
        go("clone", f"t clone git clone -q --bare {http}/git.git a; rm -rf a")
        go("shallow", f"for i in 1 2 3; do t shallow git clone -q --bare --depth 1 {http}/git.git a; rm -rf a; done", 3)
        go("clone-small", f"for i in $(seq {small}); do t clone-small git clone -q --bare {http}/small.git a; rm -rf a; done", small)
        if not cycles:
            go("clone-ssh", f"t clone-ssh git clone -q --bare {ssh}/git.git a; rm -rf a")
            go("clone-small-ssh", f"for i in $(seq {small}); do t clone-small-ssh git clone -q --bare {ssh}/small.git a; rm -rf a; done", small)
            go("clone-images", f"t clone-images git clone -q --bare {http}/images.git a; rm -rf a")
            with Sampler(server) as sampler:
                go("shallow-8", f"cat > eight <<'END'\nfor i in 1 2 3 4 5 6 7 8; do git clone -q --bare --depth 1 {http}/git.git e$i & all=\"${{all:-}} $!\"; done\nfor p in $all; do wait $p || exit 1; done\nEND\nt shallow-8 sh eight; rm -rf e?")
            out |= {f"git/shallow-8/memory/{k}": v for k, v in sampler.most.items()}
    if "push" in which:
        # Small pushes go to "small", which has had its maintenance, and somebody else fetches each of
        # them. Fewer than 50 in all, so that Blood Source does not begin another one in between.
        many = 5 if quick else 30
        pushes = 0 if cycles else 3 if quick else 10
        by_ssh = 0 if cycles else 2 if quick else 3
        commits(http, "small", pushes + by_ssh + many)
        if pushes:
            go("push-and-fetch", f"""for i in $(seq {pushes}); do
t push git -C a push -q {http}/small.git c$i:refs/heads/main
t fetch git -C b fetch -q {http}/small.git main:main; done""", pushes)
            go("push-and-fetch-ssh", f"""for i in $(seq {pushes + 1} {pushes + by_ssh}); do
t push-ssh git -C a push -q {ssh}/small.git c$i:refs/heads/main
t fetch-ssh git -C b fetch -q {ssh}/small.git main:main; done""", by_ssh)
        go("push-row", f"for i in $(seq {pushes + by_ssh + 1} {pushes + by_ssh + many}); do t push-row git -C a push -q {http}/small.git c$i:refs/heads/main; done", many)
    if "push-first" in which:
        prepare.create(server, token, "first")
        with Sampler(server) as sampler:
            go("push-first", f"t push-first git -C /sources/git.git push -q {http}/first.git main:refs/heads/main")
        out |= {f"git/push-first/memory/{k}": v for k, v in sampler.most.items()}
    if "later" in which:
        # A server of its own for each, so that nothing else is due in these 90 seconds.
        prepare.create(server, token, "first")
        go("push-first", f"git -C /sources/git.git push -q {http}/first.git main:refs/heads/main", wait=5 if quick else 90)
        out = {k.replace("git/", "later/"): v for k, v in out.items()}
    if "later-row" in which:
        commits(http, "small", 50)
        go("push-row", f"for i in $(seq 50); do git -C a push -q {http}/small.git c$i:refs/heads/main; done", 50, wait=5 if quick else 90)
        out = {k.replace("git/", "later/"): v for k, v in out.items()}
    return out


def git_part(*which):
    """Each visit that pushes starts with the same data, because it changes them."""
    def run(server, tools):
        server.start()
        return git_operations(server, tools, which)
    return run


def visit(variant, part, tools):
    """One server from start to stop. The programs that change something get a fresh copy of the data."""
    from .server import remove
    changing = part in ("push", "push-first", "later", "later-row", "cycles", "agents")
    base = plain_of(variant)
    server = Server(variant, ssh=part in ("clone", "push"), cycles=part == "cycles", old_git=part == "old-git", state=f"{variant}-visit" if changing or variant != base else None)
    if changing or variant != base:
        prepare.remove_and_copy(STATE / base, server.place)
    server.settings()
    os.sync()
    try:
        with Watch():
            return PARTS[part](server, tools)
    except Exception:
        say(variant, "said at the end:", server.log()[-3000:])
        raise
    finally:
        server.stop()
        if server.place != STATE / base:
            remove(server.place)


def agents_part(server, tools):
    from .agents import agents
    return agents(server, tools)


PARTS = {
    "resources": resources, "pages": page_part, "browser": in_browser, "new-git": two_gits("new-git"), "old-git": two_gits("old-git"),
    "clone": git_part("clone"), "push": git_part("push"), "push-first": git_part("push-first"), "later": git_part("later"), "later-row": git_part("later-row"),
    "agents": agents_part, "cycles": cycles,
}
