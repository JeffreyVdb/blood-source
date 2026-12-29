"""Inspect Git through a private bare directory. Read file payloads in fixed-size chunks."""

import hashlib
from itertools import groupby
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from .audit import Unavailable, walk
from .records import millis, pair


def folder(s, section, key, defaults):
    configured = Path(s.config.get(section, {}).get(key, ""))
    parts = configured.parts
    for start in range(int(configured.is_absolute()), len(parts)):
        candidate = s.path(*parts[start:])
        if candidate.is_dir():
            return candidate
    matches = [s.path(name) for name in defaults if s.path(name).is_dir()]
    if len(matches) != 1:
        raise Unavailable("ambiguous or missing directory")
    return matches[0]


def digest(s, kind, repo, key, path, size, expected=None):
    if path.resolve() != path or s.root not in path.parents or not path.is_file():
        s.problem(kind, repo, key, s.name + " file missing or linked")
        return None
    h = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            h.update(chunk)
    if path.stat().st_size != size or (expected and h.hexdigest() != expected):
        s.problem(kind, repo, key, s.name + " size or digest does not match storage record")
    return h.hexdigest()


def content(s, kind, repo, oid, size):
    if not re.fullmatch("[0-9a-f]{64}", oid):
        raise Unavailable("invalid digest")
    if s.old:
        directory = folder(s, "lfs", "path", ("lfs", "data/lfs", "gitea/lfs", "git/lfs"))
        path = directory / oid[:2] / oid[2:4] / oid[4:]
    else:
        path = s.path("large-files", oid[:2], oid[2:4], oid)
    return digest(s, kind, repo, oid, path, size, oid)


def attachment_target(s, row):
    if row["release_id"]:
        sql = "select repo_id,tag_name from release" if s.old else "select repository_id,tag from releases"
        rid, tag = s.rows(sql + " where id=?", (row["release_id"],)).fetchone()
        return ["release", s.repo(rid), tag]
    if s.old and row["comment_id"]:
        return ["comment", s.comment(row["comment_id"])]
    if not s.old:
        for column, table in (("timeline_id", "timeline"), ("review_id", "reviews"), ("line_id", "line_comments")):
            if row[column]:
                return ["comment", s.comment(row[column], table)]
    return ["issue", s.issue(row["issue_id"])] if row["issue_id"] else None


def pictures(s):
    # Re-encoding changes the bytes. Report that change without trusting file names or versions.
    kind = "pictures"
    if not s.old:
        for account, rid, picture in s.rows("select account_id,repository_id,picture from avatars"):
            s.add(kind, s.repo(rid), s.person(account), sha256=hashlib.sha256(picture).hexdigest())
        return
    for table, directory in (("user", "avatars"), ("repository", "repo-avatars")):
        condition = "use_custom_avatar" if table == "user" else "coalesce(avatar,'')!=''"
        for ident, name in s.rows(f"select id,avatar from {table} where {condition}"):
            repo = s.repo(ident) if table == "repository" else ""
            account = None if repo else s.person(ident)
            with s.audit.check(kind, s, repo):
                if not name or Path(name).name != name:
                    raise Unavailable("invalid picture name")
                base = folder(s, directory, "path", (directory, "data/" + directory, "gitea/" + directory))
                path = s.path(base, name)
                if path.is_file():
                    sha = digest(s, kind, repo, account, path, path.stat().st_size)
                    s.add(kind, repo, account, sha256=sha)
                else:
                    s.problem(kind, repo, account, "old picture missing")


def compare_files(s):
    with s.audit.check("pictures", s):
        pictures(s)
    for rid, oid, size in pair(s, "LFS",
            "select repository_id,oid,size from lfs_meta_object",
            "select repository_id,sha256,size from lfs_files left join large_files using(sha256)"):
        repo = s.repo(rid)
        with s.audit.check("LFS", s, repo):
            s.add("LFS", repo, oid, size=size, hash=content(s, "LFS", repo, oid, size))
    for rid, name, uid, at in pair(s, "LFS locks",
            "select repo_id,path,owner_id,created*1000 from lfs_lock",
            "select repository_id,path,owner_id,locked_at from lfs_locks"):
        s.add("LFS locks", s.repo(rid), name, owner=s.person(uid), created=at)
    for r in pair(s, "attachments", "select * from attachment",
                  """select a.*,f.size from attachments a left join large_files f using(sha256)
                     where a.deleted_at is null"""):
        repo, uuid = s.repo(r["repo_id" if s.old else "repository_id"]), r["uuid"]
        kind = "release files" if (r["release_id"] if s.old else r["is_asset"]) else "attachments"
        with s.audit.check(kind, s, repo):
            if s.old:
                if not re.fullmatch("[0-9a-f-]{36}", uuid):
                    raise Unavailable("invalid uuid")
                directory = folder(s, "attachment", "path", ("attachments", "data/attachments", "gitea/attachments"))
                sha = digest(s, kind, repo, uuid, directory / uuid[0] / uuid[1] / uuid, r["size"])
                uses = [r]
            else:
                sha = content(s, kind, repo, r["sha256"], r["size"])
                uses = s.rows("select * from attachment_uses where attachment_id=?", (r["id"],))
            if kind == "release files":
                s.add("release file names", repo, uuid, name=r["name"])
            s.add(kind, repo, uuid, hash=sha, size=r["size"], name=r["name"] if kind == "attachments" else None,
                  uploader=s.attribution(r["uploader_id"]),
                  downloads=r["download_count" if s.old else "downloads"],
                  created=millis(r["created_unix"]) if s.old else r["created_at"])
            for use in uses:
                target = attachment_target(s, use)
                if target:
                    s.add("release file links" if kind == "release files" else "attachment links", repo, uuid, target=target)


def git_environment():
    return dict(PATH=os.environ["PATH"], LC_ALL="C", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                GIT_OPTIONAL_LOCKS="0", GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="")


def shadow(source, tmp):
    # No repository configuration, remotes, hooks, alternates, replacement objects or grafts.
    if source.resolve() != source or not source.is_dir():
        raise Unavailable("missing repository")
    for name in ("config", "HEAD", "packed-refs", "refs", "objects"):
        if (source / name).is_symlink():
            raise Unavailable("linked repository file")
    for name in ("shallow", "info/grafts", "objects/info/alternates", "objects/info/http-alternates", "reftable"):
        if (source / name).exists():
            raise Unavailable("unsupported repository layout")
    for _ in walk(source / "objects"):
        pass
    config = subprocess.run(["git", "config", "--no-includes", "--file", str(source / "config"),
                             "--get", "extensions.objectFormat"], cwd=tmp, env=git_environment(), capture_output=True)
    fmt = config.stdout.strip() or b"sha1"
    if config.returncode not in (0, 1) or fmt not in (b"sha1", b"sha256") or not (source / "config").is_file():
        raise Unavailable("unknown Git format")
    (tmp / "config").write_text("[core]\nbare=true\nrepositoryformatversion=" +
                                ("1\n[extensions]\nobjectFormat=sha256\n" if fmt == b"sha256" else "0\n"))
    (tmp / "objects").symlink_to(source / "objects")
    (tmp / "refs").mkdir()
    for path in walk(source / "refs"):
        copy = tmp / path.relative_to(source)
        copy.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, copy)
    for name in ("HEAD", "packed-refs"):
        if (source / name).exists():
            if not (source / name).is_file():
                raise Unavailable("bad ref")
            shutil.copyfile(source / name, tmp / name)
    return fmt.decode()


def lines(tmp, *args, stdin=subprocess.DEVNULL):
    with tempfile.TemporaryFile(dir=tmp) as errors:
        with subprocess.Popen(["git", "--git-dir=.", *args], env=git_environment(), cwd=tmp,
                              stdin=stdin, stdout=subprocess.PIPE, stderr=errors) as process:
            yield from process.stdout
        if process.returncode or (errors.tell() and args[0] == "for-each-ref"):
            raise Unavailable("git " + args[0] + " failed")


def retained(s, repo, ref, oid, symbolic):
    # Existing refs, including ones under this prefix, still have to match exactly.
    db = s.audit.db
    if not ref.startswith("refs/blood-source/"):
        return False
    if s.old:
        db.execute("insert into reserved values (?,?)", (repo, ref))
        return False
    if symbolic or db.execute("select 1 from reserved where repo=? and name=?", (repo, ref)).fetchone():
        return False
    head = re.fullmatch(r"refs/blood-source/heads/([1-9][0-9]*)/1", ref)
    if head:
        # Blood Source also keeps the first head of each imported merge request.
        row = db.execute("select oid from pull_heads where repo=? and number=?", (repo, head[1])).fetchone()
        if not row or row[0] != oid:
            return False
    elif ref != "refs/blood-source/import/" + oid:
        return False
    db.execute("insert into retained values(?,?,?)", (repo, ref, oid))
    return True


def verify_retained(old, repo, tmp):
    db = old.audit.db
    rows = "select name,oid from retained where repo=? order by name"
    if not db.execute("select 1 from retained where repo=?", (repo,)).fetchone():
        return
    with tempfile.TemporaryFile(dir=tmp) as requests:
        for _, oid in db.execute(rows, (repo,)):
            requests.write(oid.encode() + b"\n")
        requests.seek(0)
        answers = lines(tmp, "cat-file", "--batch-check=%(objectname) %(objecttype)", stdin=requests)
        for (ref, oid), result in zip(db.execute(rows, (repo,)), answers, strict=True):
            if result.strip() != oid.encode() + b" commit":
                old.problem("Git refs", repo, ref, "retention target is not an old commit")
            else:
                # Count the ancestry on both sides even if no public ref reaches it.
                old.commit(repo, oid)
                item = old.audit.kind("Git refs", repo)
                item["verified_retention_refs"] = item.get("verified_retention_refs", 0) + 1


def inspect(s, repo, path, wiki, rid, tmp):
    kind = "wiki" if wiki else "Git"
    fmt = shadow(path, tmp)
    s.add(kind, repo, "object format", format=fmt)
    s.add(kind, repo, "HEAD", target=(tmp / "HEAD").read_bytes().strip().hex())
    public_count = imported_count = 0
    for line in lines(tmp, "for-each-ref", "--format=%(refname)%00%(objectname)%00%(symref)"):
        ref, oid, symbolic = line.rstrip(b"\n").decode("utf-8", "surrogateescape").split("\0")
        extra = not wiki and retained(s, repo, ref, oid, symbolic)
        # A merge's first head is made here from the pull head and checked
        # by retained(). Only refs brought over or added to retain old commits
        # have a corresponding import_refs row.
        generated = extra and ref.startswith("refs/blood-source/heads/")
        if not s.old and not generated and ref.startswith(("refs/pull/", "refs/blood-source/")):
            imported_count += 1
            if s.one("select target from import_refs where repository_id=? and name=?", rid, ref) != oid:
                s.problem(kind + " refs", repo, ref, "imported ref differs from Git")
        if extra:
            continue
        s.add(kind + " refs", repo, ref, target=oid, symbolic=symbolic)
        if s.old and not wiki and re.fullmatch(r"refs/pull/[1-9][0-9]*/head", ref):
            # A restored repository can include the Git ref without the discussion.
            number = int(ref.split("/")[2])
            if s.one('select 1 from issue where repo_id=? and "index"=? and is_pull', rid, number):
                s.add("merge heads", repo, ref, target=oid)
                s.audit.db.execute("insert into pull_heads values(?,?,?)", (repo, str(number), oid))
        if not s.old and ref.startswith(("refs/heads/", "refs/tags/")):
            public_count += 1
            if s.one("select target from refs where repository_id=? and name=?", rid, ref) != oid:
                s.problem(kind + " refs", repo, ref, "database ref differs from Git")
    if not s.old:
        if s.one("select count(*) from import_refs where repository_id=?", rid) != imported_count:
            s.problem(kind + " refs", repo, "database", "imported ref count differs from Git")
        if s.one("""select count(*) from refs where repository_id=?
                    and (name glob 'refs/heads/*' or name glob 'refs/tags/*')""", rid) != public_count:
            s.problem(kind + " refs", repo, "database", "branch or tag count differs from Git")
        try:
            for _ in lines(tmp, "fsck", "--full", "--no-dangling", "--no-reflogs"):
                pass
        except Unavailable:
            s.problem(kind, repo, "objects", "git fsck failed")
    return fmt


def objects(s, repo, wiki, tmp, fmt):
    with tempfile.TemporaryFile(dir=tmp) as roots:
        if not wiki:
            for oid, in s.audit.db.execute("select oid from roots where repo=?", (repo,)):
                if not re.fullmatch("[0-9a-f]{40}" if fmt == "sha1" else "[0-9a-f]{64}", oid):
                    raise Unavailable("invalid commit")
                roots.write(oid.encode() + b"\n")
        roots.seek(0)
        for line in lines(tmp, "rev-list", "--all", "--objects", "--no-object-names", "--stdin", stdin=roots):
            s.add("wiki objects" if wiki else "Git objects", repo, line.strip().decode())


def compare_git(old, new):
    # Keep paths on disk too. A missing repository must not prevent inspection of later ones.
    db = old.audit.db
    db.execute("create table locations(repo, wiki, side, rid, path, primary key(repo,wiki,side))")
    db.execute("create table reserved(repo, name, primary key(repo,name))")
    db.execute("create table pull_heads(repo, number, oid, primary key(repo,number))")
    db.execute("create table retained(repo, name, oid, primary key(repo,name))")
    for rid, owner, name in old.rows("select id,owner_id,lower_name from repository"):
        repo = old.repo(rid)
        with old.audit.check("Git", old, repo):
            root = folder(old, "repository", "root", ("git/repositories", "repositories", "gitea-repositories",
                                                      "git/gitea-repositories", "data/git/repositories"))
            user = old.one("select lower_name from user where id=?", owner)
            for wiki, suffix in enumerate((".git", ".wiki.git")):
                path = old.path(root, user, name + suffix)
                if not wiki or path.exists():
                    db.execute("insert into locations values(?,?,0,?,?)", (repo, wiki, rid, str(path)))
    for rid, parent, key, private in new.rows("select id,wiki_of,storage_key,is_private from repositories where deleted_at is null"):
        repo = new.repo(parent or rid)
        if parent and new.one("select is_private from repositories where id=?", parent) != private:
            new.problem("visibility", repo, "wiki", "visibility differs from parent")
        path = new.path("repositories", key[:2], key + ".git")
        db.execute("insert into locations values(?,?,1,?,?)", (repo, int(bool(parent)), rid, str(path)))
    locations = db.execute("select * from locations order by repo,wiki,side")
    for (repo, wiki), group in groupby(locations, key=lambda row: row[:2]):
        kind = "wiki" if wiki else "Git"
        with tempfile.TemporaryDirectory(dir=old.audit.tmp) as tmp:
            copies = []
            for _, _, side, rid, path in group:
                s = new if side else old
                directory = Path(tmp) / s.name
                directory.mkdir()
                with s.audit.check(kind, s, repo):
                    fmt = inspect(s, repo, Path(path), wiki, rid, directory)
                    copies.append((s, directory, fmt))
            if not wiki:
                with old.audit.check("Git refs", old, repo):
                    verify_retained(old, repo, Path(tmp) / "old")
            for s, directory, fmt in copies:
                with old.audit.check(kind + " objects", s, repo):
                    objects(s, repo, wiki, directory, fmt)
    for rid, number, oid in new.rows("""select i.repository_id,i.number,m.head_commit from merge_requests m
                                       join issues i on i.id=m.issue_id where i.deleted_at is null"""):
        repo = new.repo(rid)
        ref = f"refs/pull/{number}/head"
        new.add("merge heads", repo, ref, target=oid)
