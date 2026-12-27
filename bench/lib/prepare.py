"""Downloads, accounts, repositories and maintenance: everything before the first measurement."""

import base64
import hashlib
import json
import lzma
import os
import subprocess
import tarfile
import time
import urllib.request
from pathlib import Path

from . import machine, repos
from .products import LOCK, OURS, PLAIN, ROOT, VARIANTS, binary
from .server import PORT, STATE, Server, podman

DOWNLOADS = ROOT / "build" / "bench" / "downloads"
BIN = ROOT / "build" / "bench" / "bin"


def say(*words):
    print(time.strftime("%H:%M:%S"), *words, flush=True)


def fetch(name):
    """A download with the checksum of bench/lock.json, unpacked. Gives the size of the download."""
    lock, arch = LOCK[name], machine.ARCH
    address = lock["from"].format(arch=arch, machine={"amd64": "x86_64", "arm64": "aarch64"}[arch])
    kept = DOWNLOADS / address.rsplit("/", 1)[1]
    if not kept.exists():
        DOWNLOADS.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(urllib.request.Request(address, headers={"User-Agent": "benchmark"}), timeout=300) as answer:
            kept.write_bytes(answer.read())
    data = kept.read_bytes()
    assert hashlib.sha256(data).hexdigest() == lock["sha256"][arch], f"{kept.name} is not what bench/lock.json says"
    target = binary(name, arch) if name in VARIANTS else BIN / name
    if not target.exists():
        BIN.mkdir(parents=True, exist_ok=True)
        if kept.suffix == ".xz":
            target.write_bytes(lzma.decompress(data))
        else:
            with tarfile.open(kept) as archive:
                target.write_bytes(archive.extractfile(name).read())
        target.chmod(0o755)
    return len(data)


def push_words(place, name, token, refs):
    return ["git", "-C", str(place), "push", "--quiet", f"http://ada:{token}@127.0.0.1:{PORT}/ada/{name}.git", refs]


def push(place, name, token, refs="main:refs/heads/main"):
    done = subprocess.run(push_words(place, name, token, refs), capture_output=True, text=True, env={"PATH": os.environ["PATH"], "GIT_CONFIG_GLOBAL": "/dev/null"})
    assert done.returncode == 0, done.stderr[-2000:].replace(token, "…")


def accounts(server):
    """ada, an administrator, with a token for everything and an SSH key."""
    from .server import PASSWORD
    key = STATE / "key"
    if not key.exists():
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "bench", "-f", str(key)], check=True)
    public = key.with_suffix(".pub").read_text()
    if server.program == OURS:
        data = ("--data", "/state/data")
        server.inside("blood-source", "admin", "person", "create", "ada", "--admin", "--email", "ada@example.org", "--password-stdin", *data, input=PASSWORD + "\n")
        token = server.inside("blood-source", "admin", "token", "create", "--name", "bench", "--scopes", "all", "ada", *data).strip()
        server.inside("sh", "-c", 'cat > /tmp/key.pub', input=public)
        server.inside("blood-source", "admin", "key", "add", "ada", "/tmp/key.pub", *data)
    else:
        words = (server.program, "--config", "/state/app.ini", "admin", "user")
        server.inside(*words, "create", "--admin", "--username", "ada", "--password", PASSWORD, "--email", "ada@example.org", "--must-change-password=false")
        token = server.inside(*words, "generate-access-token", "--username", "ada", "--token-name", "bench", "--scopes", "all", "--raw").strip().splitlines()[-1]
        server.ask("POST", "/api/v1/user/keys", {"title": "bench", "key": public}, head={"Authorization": "Basic " + base64.b64encode(f"ada:{PASSWORD}".encode()).decode()}, expect=201)
    return token


def create(server, token, name, **more):
    server.ask("POST", "/api/v1/user/repos", {"name": name, "private": False, "default_branch": "main", **more}, token=token, expect=201)
    if server.program != OURS and not server.variant.endswith("-lean"):
        # Blood Source has no Actions yet, and git/git has workflows that both would plan at each push.
        server.ask("PATCH", f"/api/v1/repos/ada/{name}", {"has_actions": False}, token=token, expect=200)


def maintain(server, token):
    """Each one's own maintenance of all repositories, by its documented means."""
    if server.program == OURS:
        print(server.inside("blood-source", "maintenance", "run", "--full", "--data", "/state/data"), flush=True)
    else:
        server.ask("POST", "/api/v1/admin/cron/git_gc_repos", token=token, expect=204)
        time.sleep(3)
        while "git" in podman("top", server.name, "args").stdout.split():
            time.sleep(1)
    assert server.settle(300), "it did not settle after maintenance"
    where = "/state/data/repositories" if server.program == OURS else "/state/data/data"
    packs = podman("exec", server.name, "sh", "-c", f"find {where} -name '*.pack' | sed 's#/[^/]*$##' | sort | uniq -c").stdout.split()[::2]
    assert packs and all(n == "1" for n in packs), f"maintenance has not made one pack of each repository: {packs}"


def size(server, *parts):
    out = podman("unshare", "du", "-sb", *(server.place / p for p in parts)).stdout
    return sum(int(line.split()[0]) for line in out.splitlines())


def prepare(program, sources):
    """The data of one program, from which its variants are copied. Gives the sizes."""
    server = Server(program, ssh=True)
    server.lay_out()
    server.start()
    token = accounts(server)
    for name, place in sources.items():
        create(server, token, name)
        push(place, name, token)
    say(program, "has its repositories")
    server.settle(300)
    maintain(server, token)
    paths = podman("exec", server.name, "sh", "-c", "find /state/data -name '*.git' -prune -o -type d -name repositories -print; find /state/data -type d -name '*.git' | head -1").stdout.split()
    server.stop()
    where = "data/repositories" if server.program == OURS else str(Path(paths[-1]).parents[1].relative_to("/state"))
    (server.place / "bench.json").write_text(json.dumps({"token": token}))
    say(program, "is ready")
    return {"repositories": size(server, where), "everything": size(server, "data")}


def copy(variant, source, name=None):
    """The same data with the settings of another variant, or for one visit that changes it."""
    server = Server(variant, state=name)
    remove_and_copy(STATE / source, server.place)
    server.settings()
    return server


def remove_and_copy(source, target):
    from .server import remove
    remove(target)
    podman("unshare", "cp", "-a", "--reflink=auto", source, target)


def sizes_of_programs():
    out = {}
    for name in PLAIN:
        path = binary(name, machine.ARCH)
        if name == OURS:
            # There is no release yet, so its download is what the others do to theirs: xz.
            out[name] = {"program": path.stat().st_size, "download": len(lzma.compress(path.read_bytes(), preset=9 | lzma.PRESET_EXTREME)), "released": False}
        else:
            out[name] = {"program": path.stat().st_size, "download": fetch(name), "released": True}
    return out
