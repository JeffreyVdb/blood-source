"""Repositories with every kind of history and change, for the tests and pictures of those pages.

`add_to(world)` makes them on the server of example.py: ada/strange with SHA-1, ada/strange-256 the
same with SHA-256, ada/pictures with images, and ada/long with many commits and branches. They are not
part of every example, because tests of other pages count what is there.
"""

import struct
import subprocess
import zlib
from concurrent.futures import ThreadPoolExecutor

BEGIN = 1_740_992_400
HOUR = 3600
DAY = 24 * HOUR
XSS = "<img src=x onerror=alert(1)>"
LONG_BRANCH = "feature/" + "a-name-that-somebody-wrote-as-a-whole-sentence-" * 2 + "ok-100"
ADA, BO, CLEO = ("Ada Fox", "ada@example.org"), ("Bo Lind", "bo@example.org"), ("Cleo Marsh", "cleo@example.org")
AGENT = ("Mender", "mender@noreply.127.0.0.1")
DANA = ("Dana Whitlock", "dana@elsewhere.example")


class Story:
    """Commits for `git fast-import`, with any parents and dates."""

    def __init__(self):
        self.out, self.count, self.now, self.heads = [], 0, BEGIN, {}

    def commit(self, branch, who, message, files=(), gone=(), wait=2 * HOUR, parents=None, committer=None, links=(), modules=(), modes=(), moves=()):
        """`parents` are names of branches or numbers of commits. Without them it is the last one of the branch."""
        self.now += wait
        self.count += 1
        text = message.encode()
        known = [self.heads[p] if isinstance(p, str) else p for p in parents] if parents is not None else [self.heads[branch]] if branch in self.heads else []
        lines = [f"commit refs/heads/{branch}\nmark :{self.count}\n"]
        for role, (name, email) in (("author", who), ("committer", committer or who)):
            lines.append(f"{role} {name + ' ' if name else ''}<{email}> {self.now} +0100\n")
        if not known:
            lines[0] = f"reset refs/heads/{branch}\n" + lines[0]
        out = ["".join(lines).encode(), f"data {len(text)}\n".encode(), text, b"\n"]
        for n, parent in enumerate(known):
            out.append(f"{'merge' if n else 'from'} :{parent}\n".encode())
        for old, new in moves:
            out.append(f'R "{old}" "{new}"\n'.encode())
        for path in gone:
            out.append(f"D {path}\n".encode())
        for path, target in links:
            out.append(f"M 120000 inline {path}\ndata {len(target)}\n{target}\n".encode())
        for path, commit in modules:
            out.append(f"M 160000 {commit} {path}\n".encode())
        for path, content in files:
            data = content if isinstance(content, bytes) else content.encode()
            mode = "100755" if path in modes else "100644"
            out.append(f"M {mode} inline {path}\ndata {len(data)}\n".encode() + data + b"\n")
        self.out.append(b"".join(out))
        self.heads[branch] = self.count
        return self.count

    def tag(self, name, at, who=None, message=""):
        at = self.heads[at] if isinstance(at, str) else at
        text = message.encode()
        self.out.append(f"tag {name}\nfrom :{at}\ntagger {who[0]} <{who[1]}> {self.now} +0100\ndata {len(text)}\n".encode() + text + b"\n" if who else f"reset refs/tags/{name}\nfrom :{at}\n\n".encode())

    def stream(self):
        return b"".join(self.out) + b"done\n"


def pump(steps, limit=120):
    lines = ["/// The pump of the engine.", "namespace engine.pump", "", f"pub const LIMIT: u64 = {limit}", ""]
    for n in range(steps):
        lines += ["/* Step", f"   number {n + 1} */", f"pub fn step_{n + 1}(s: State) -> State {{", f"    let level = s.level.saturating_add({n * 7 + 3})", "    State { level, limit: LIMIT }", "}", ""]
    return "\n".join(lines)


def strange(hash_length):
    s = Story()
    module = "ab" * (hash_length // 2)
    s.commit("main", ADA, "Begin", [("README.md", "# Strange\n"), ("src/pump.blood", pump(30)), ("notes.txt", "one\ntwo\nthree"), ("run", "#!/bin/sh\n"), ("link-to-be", "a file\n"), ("old name.txt", pump(4))])
    s.commit("main", BO, "Add what will be ignored", [("table.csv", "\n".join(f"{n},{n * n}" for n in range(1500)) + "\n"), ("caf\u00e9.txt", "\u00e9t\u00e9\n")])
    s.commit("other-root", CLEO, "Begin somewhere else", [("OTHER.md", "# Other\n")], parents=[])
    s.commit("main", ADA, "Merge the history of another repository", [("OTHER.md", "# Other\n")], parents=["main", "other-root"])
    s.commit("main", ("", "nobody@example.org"), "", [("empty-message.txt", "The commit has no message and its author no name.\n")])
    s.commit("main", BO, "An empty commit starts the checks again")
    s.commit("main", ADA, "Written on a machine whose clock was wrong", [("clock.txt", "1\n")], wait=-400 * DAY)
    s.commit("main", ADA, "And one from the right time", [("clock.txt", "2\n")], wait=401 * DAY)
    for n, name in enumerate(("fix/one", "fix/two", "fix/three")):
        s.commit(name, (BO, CLEO, DANA)[n], f"Correct number {n + 1}", [(f"fixes/{n + 1}.txt", "ok\n")], parents=["main"])
    s.commit("fix/two", CLEO, "Correct it once more", [("fixes/2.txt", "really ok\n")])
    s.commit("main", ADA, "Merge three corrections at once", [(f"fixes/{n + 1}.txt", "ok\n") for n in range(3)], parents=["main", "fix/one", "fix/two", "fix/three"])
    s.tag("v1.0.0", "main", ADA, f"The first release\n\nWith three corrections.\n{XSS}\n")
    s.tag("nightly", "main")
    everything = s.commit(
        "main", AGENT, "Change every kind of file at once\n\nThis is what a diff has to show: files that were added, deleted, moved,\n"
        "made executable and turned into links, with and without a last line feed.\n\nSee https://example.org/pumps?a=1&b=2 and <https://example.org>, but not javascript:alert(1).\n"
        f"{XSS}\n\nCo-Authored-By: Ada Fox <ada@example.org>\nCo-authored-by: Dana {XSS} <dana@elsewhere.example>\nReviewed-by: Cleo Marsh <cleo@example.org>\nChange-Id: I0123456789",
        [("src/pump.blood", pump(30, 180).replace("step_7(", "seventh_step(").replace("saturating_add(143)", "saturating_add(145)").replace("   number 25 */", "   number twenty-five */")),
         ("notes.txt", "one\n2\nthree\n"), ("run", "#!/bin/sh\necho run\n"), ("src/valve.blood", pump(3)), ("bin.dat", b"\0\1\2" * 500), ("table.csv", "\n".join(f"{n};{n * n}" for n in range(1500)) + "\n"),
         ("strange/" + XSS.replace(" ", "_").replace("/", "_") + ".html", f"<script>alert(1)</script>\n{XSS}\n"), ("strange/\u0634\u0647\u0627\u062f\u0629.txt", "\u0647\u0630\u0627 \u0646\u0635\n\u202eevil\n")],
        gone=["caf\u00e9.txt"], modes=["run"], moves=[("old name.txt", "src/new name.txt")], committer=ADA)
    s.commit("main", BO, "Turn a file into a link, and bring a submodule", gone=["link-to-be"], links=[("link-to-be", "src/pump.blood")], modules=[("vendor/pipes", module)])
    s.commit("main", BO, "Only blanks", [("src/valve.blood", pump(3).replace("    ", "\t"))])
    s.commit("main", CLEO, "Move the submodule on, and keep working on the file that moved", [("src/new name.txt", pump(4) + "\nMore.\n")], modules=[("vendor/pipes", "cd" * (hash_length // 2))])
    s.commit("main", ADA, f"{XSS} in a subject, with \U0001f9ea and \u0634\u0647\u0627\u062f\u0629, " + "and it goes on " * 14 + "until here", [("subject.txt", "x\n")])
    s.commit("main", ('"onerror=alert(1) x="&lt;img src=x&gt;', "x@example.org\u202e"), "Somebody with a strange name", [("subject.txt", "y\n")])
    s.commit(LONG_BRANCH, DANA, "Work on a branch with a long name", [("long.txt", "x\n")], parents=[everything])
    s.commit("x/<img/src=x/onerror=alert(1)>", DANA, "A branch that wants to be HTML", [("html.txt", "x\n")], parents=[everything])
    s.commit("\u0639\u0631\u0628\u064a/\U0001f9ea", CLEO, "A branch in another script", [("script.txt", "x\n")], parents=[everything])
    s.commit("files", BO, "Bring 1,200 files", [(f"many/{n % 40:02}/file-{n}.txt", f"{n}\n" * 3) for n in range(1200)], parents=["main"])
    s.commit("alone", CLEO, "Nothing in common with the others", [("alone.txt", "x\n")], parents=[])
    s.commit("main", ADA, "Say what is strange here", [("README.md", "# Strange\n\nEvery kind of history and change.\n")])
    s.tag("v1.1.0", "main", ADA, "Strange things, shown well\n")
    s.commit("topic/ahead", BO, "Go on from the last release", [("ahead.txt", "1\n")], parents=["main"])
    s.commit("topic/ahead", BO, "And further", [("ahead.txt", "2\n")])
    s.commit("topic/ahead", BO, "And further still", [("ahead.txt", "3\n")])
    return s.stream()


def png(width, height, shade, step=1):
    """A picture with a pattern, so that two of them look different."""
    row = bytearray(1 + width * 3)
    row[1::3] = bytes((x * step + shade) % 256 for x in range(width))
    row[3::3] = bytes([shade]) * width
    rows = bytearray()
    for y in range(height):
        row[2::3] = bytes([(y * 2) % 256]) * width
        rows += row

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


def pointer(size, digit="a"):
    return f"version https://git-lfs.github.com/spec/v1\noid sha256:{digit * 64}\nsize {size}\n"


def pictures():
    s = Story()
    s.commit("main", ADA, "Draw a circuit", [("circuit.png", png(480, 270, 40)), ("old.png", png(64, 64, 200)), ("stored.png", pointer(2_400_000)), ("same.png", png(120, 90, 10)), ("first.png", pointer(900_000, "b"))])
    s.commit("main", AGENT, "Draw it again, and larger", [("circuit.png", png(640, 360, 120, 2)), ("new.png", png(200, 300, 90)), ("stored.png", pointer(3_100_000, "c")), ("first.png", png(320, 200, 60)), ("broken.png", b"\0not a picture")],
             gone=["old.png"], moves=[("same.png", "moved/same.png")])
    s.commit("main", AGENT, "Take 300 pictures", [(f"shots/{n:03}.png", png(96, 64, n % 256)) for n in range(300)])
    return s.stream()


def long(commits=12_000, branches=400):
    """Branches that begin and end all the time, as many people make them."""
    s = Story()
    people = (ADA, BO, CLEO, DANA, AGENT)
    s.commit("main", ADA, "Begin", [("log", "0\n")])
    open_branches = []
    for n in range(1, commits):
        turn = (n * 7919) % 100
        who = people[(n * 31) % 5]
        if turn < 12 and len(open_branches) < 9:
            name = f"work/{n}"
            s.commit(name, who, f"Begin work {n}", [(f"parts/{n % 50}", f"{n}\n")], parents=["main"], wait=600)
            open_branches.append(name)
        elif turn < 50 and open_branches:
            s.commit(open_branches[n % len(open_branches)], who, f"Go on with work, step {n}", [(f"parts/{n % 50}", f"{n}\n")], wait=600)
        elif turn < 60 and open_branches:
            name = open_branches.pop(n % len(open_branches))
            s.commit("main", who, f"Merge branch '{name}'", parents=["main", name], wait=600)
            s.heads.pop(name)
            s.out.append(f"reset refs/heads/{name}\nfrom {'0' * 40}\n\n".encode())
        else:
            s.commit("main", who, f"Change number {n}", [("log", f"{n}\n")], wait=600)
        if n % 1500 == 0:
            s.tag(f"v{n // 1500}.0", "main", ADA, f"Release {n // 1500}\n")
    for n in range(branches):
        s.commit(f"try/{n:03}", people[n % 5], f"Try {n}", [("try", f"{n}\n")], parents=["main"], wait=60)
    return s.stream()


def add(w, name, about, commits, kind="sha1"):
    w.ask("ada", "POST", "user/repos", {"name": name, "description": about, "object_format_name": kind}, 201)
    work = w.work / f"ada-{name}"
    w.git(None, "init", "-q", "--bare", f"--object-format={kind}", "-b", "main", work)
    subprocess.run(["git", "-C", str(work), "fast-import", "--quiet", "--done"], input=commits, env=w.env(None, GIT_CEILING_DIRECTORIES=str(w.top)), check=True, timeout=120)
    address = w.url(f"ada/{name}.git", "ada", "http")
    w.git("ada", "push", "-q", address, "refs/heads/main:refs/heads/main", cwd=work)
    w.git("ada", "push", "-q", address, "refs/heads/*:refs/heads/*", "refs/tags/*:refs/tags/*", cwd=work)


def add_too_large(w):
    """A commit that changes a million files, and one that changes only a file whose path is too long."""
    begin = Story()
    begin.commit("main", ADA, "Begin", [("README.md", "# Too large\n")])
    add(w, "too-large", "What is too large to be compared", begin.stream())
    work = w.work / "ada-too-large"

    def tree(*entries):
        (w.work / "tree").write_bytes(b"".join(f"{mode} {name}\0".encode() + bytes.fromhex(i) for mode, name, i in entries))
        return w.git(None, "hash-object", "-w", "-t", "tree", "--literally", w.work / "tree", cwd=work).stdout.strip()

    def commit(subject, root):
        return w.git(None, "-c", "user.name=Ada", "-c", "user.email=ada@example.org", "commit-tree", "-p", "main", "-m", subject, root, cwd=work).stdout.strip()

    file = w.git(None, "rev-parse", "main:README.md", cwd=work).stdout.strip()
    many = tree(*(("100644", f"f{n}", file) for n in range(10)))
    for _ in range(5):
        many = tree(*(("40000", f"d{n}", many) for n in range(10)))
    # git sorts by name, and capitals come first.
    long = tree(("100644", "README.md", file), ("40000", "n" * 4090, tree(("100644", "a-name-of-its-own", file))))
    made = [f"{commit('A million files', many)}:refs/heads/many", f"{commit('A path that is too long', long)}:refs/heads/long-path"]
    w.git("ada", "push", "-q", w.url("ada/too-large.git", "ada", "http"), *made, cwd=work)


def add_signed(w):
    """Commits with every kind of signature, and a merge request into a branch that asks for them."""
    begin = Story()
    begin.commit("main", ADA, "Begin without a signature", [("README.md", "# Signed\n")])
    add(w, "signed", "Who signed what", begin.stream())
    work, strange = w.work / "ada-signed", w.work / "strange-key"
    subprocess.run(["ssh-keygen", "-q", "-N", "", "-t", "ed25519", "-f", strange], check=True)
    root = w.git(None, "rev-parse", "main^{tree}", cwd=work).stdout.strip()

    def commit(subject, parent, who=ADA, key=None, author=None):
        names = {f"GIT_{role}_{part}": value for role, person in (("AUTHOR", author or who), ("COMMITTER", who)) for part, value in zip(("NAME", "EMAIL"), person)}
        signing = ["-c", "gpg.format=ssh", "-c", f"user.signingkey={key}"] if key else []
        return w.git(None, *signing, "commit-tree", *(["-S"] if key else []), "-p", parent, "-m", subject, root, cwd=work, **names).stdout.strip()

    def rewritten(id, old, new):
        raw = w.git(None, "cat-file", "commit", id, cwd=work).stdout
        return w.git(None, "hash-object", "-t", "commit", "-w", "--stdin", cwd=work, stdin=raw.replace(old, new)).stdout.strip()

    tip = commit("Signed by Ada, written by Bo", "main", key=w.key("ada"), author=BO)
    tip = commit("With the key of Bo", tip, key=w.key("bo"))
    tip = commit("With a key that nobody has here", tip, key=strange)
    tip = rewritten(commit("Before it was changed", tip, key=w.key("ada")), "Before it was changed", "Changed after it was signed")
    pgp = "gpgsig -----BEGIN PGP SIGNATURE-----\n \n AAAA\n -----END PGP SIGNATURE-----\n\nOf"
    tip = rewritten(commit("Of a kind that is not checked", tip), "\nOf", pgp)
    topic = commit("Nobody signed this", tip)
    w.git("ada", "push", "-q", w.url("ada/signed.git", "ada", "http"), f"{tip}:refs/heads/main", f"{topic}:refs/heads/topic", cwd=work)
    w.ask("ada", "POST", "repos/ada/signed/contents/made-here.txt", {"content": "eA==", "message": "Made in the browser"}, 201)
    w.ask("ada", "POST", "repos/ada/signed/branch_protections", {"rule_name": "main", "enable_push": True, "require_signed_commits": True}, 201)
    w.ask("ada", "POST", "repos/ada/signed/pulls", {"title": "Not signed", "base": "main", "head": "topic"}, 201)


def add_to(w):
    all_of_them = (
        ("strange", "Every kind of history and change", strange(40)), ("strange-256", "The same with SHA-256", strange(64), "sha256"),
        ("pictures", "Images before and after", pictures()), ("long", "A history that takes a while to scroll", long()),
    )
    # They do not depend on each other.
    with ThreadPoolExecutor(4) as pool:
        apart = pool.submit(add_too_large, w)
        signed = pool.submit(add_signed, w)
        list(pool.map(lambda one: add(w, *one), all_of_them))
        apart.result()
        signed.result()
