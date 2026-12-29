#!/usr/bin/env python3
"""One comparison, then one change at a time against the same source."""

import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import sqlite3
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
TOOL = HERE.parents[1] / "tools/compare-import"


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def make(root, binary):
    old, new = root / "old", root / "new"
    subprocess.run([binary, "migrate", "--data", new], check=True)
    repo = old / "git/repositories/maple/sap.git"
    repo.mkdir(parents=True)
    env = dict(PATH=os.environ["PATH"], GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_AUTHOR_DATE="@1000000000 +0000", GIT_COMMITTER_DATE="@1000000000 +0000")

    def git(*args):
        return subprocess.check_output(["git", "-c", "user.name=maple", "-c", "user.email=maple@example.invalid",
                                        "--git-dir", repo, *args], env=env, input=b"").decode().strip()

    git("init", "--bare", "--initial-branch=main", "--template=")
    commit = git("commit-tree", git("mktree"), "-m", "Seed")
    refs = ("refs/heads/main", "refs/heads/shade", "refs/pull/3/head", "refs/tags/v1", "refs/pull/7/head")
    for ref in refs:
        git("update-ref", ref, commit)
    retained = git("commit-tree", git("mktree"), "-p", commit, "-m", "Former head")
    shutil.copytree(repo, repo.with_name("sap.wiki.git"))
    dest = new / "repositories/aa" / ("a" * 32 + ".git")
    wiki = new / "repositories/bb" / ("b" * 32 + ".git")
    shutil.copytree(repo, dest)
    shutil.copytree(repo, wiki)
    write(dest / "refs/blood-source/import" / retained, (retained + "\n").encode())
    write(dest / "refs/blood-source/heads/3/1", (commit + "\n").encode())
    (old / "app.ini").write_text("[server]\nLFS_START_SERVER=true\n[service]\nREQUIRE_SIGNIN_VIEW=true\n")
    data = json.loads((HERE / "observations.json").read_text().replace("COMMIT", commit))
    src = sqlite3.connect(old / "forgejo.db")
    for description, rows in data.items():
        name, *columns = description.split()
        src.execute(f'create table {name} (' + ",".join(f'"{c}"' for c in columns) + ")")
        src.executemany(f'insert into {name} values (' + ",".join("?" * len(columns)) + ")", rows)
    for name in """mirror push_mirror gpg_key package package_file package_version star
                   issue_watch action_run action_artifact action_schedule action_runner pull_auto_merge notification
                   repo_transfer follow user_redirect repo_redirect""".split():
        src.execute(f"create table {name}(id)")
    src.execute("update repository set is_private=0")
    src.executescript("""
        alter table user add column avatar;
        alter table user add column use_custom_avatar;
        update user set avatar='person',use_custom_avatar=1 where id=1;
        alter table repository add column avatar;
        update repository set avatar='repo';
    """)
    write(old / "avatars/person", bytes([1, 2, 3]))
    write(old / "repo-avatars/repo", bytes([4, 5, 6]))
    src.execute("delete from repo_unit where type=8")
    src.execute("alter table user add column passwd")
    marker = secrets.token_hex(32)
    src.execute("update user set passwd=? where id=1", (marker,))
    dst = sqlite3.connect(new / "blood-source.db")
    # The base release predates the historical flag.
    for table in ("reviews", "commit_statuses", "issue_references"):
        if "historical" not in {r[1] for r in dst.execute(f"pragma table_info({table})")}:
            dst.execute(f"alter table {table} add column historical integer default 0")
    dst.executescript((HERE / "new.sql").read_text().replace("COMMIT", commit))
    dst.execute("update repositories set import_hold=1")
    dst.execute("insert into import_refs values(1,?,?)", ("refs/blood-source/import/" + retained, retained))
    for rid in (1, 2):
        dst.executemany("insert into import_refs values(?,?,?)", [(rid, ref, commit) for ref in refs if "pull/" in ref])
        dst.executemany("insert into refs values(?,?,?)", [(rid, ref, commit) for ref in refs if "pull/" not in ref])
    files = {"Git": dest / "HEAD", "wiki": wiki / "HEAD", "Git refs": dest / refs[2],
             "retention": dest / "refs/blood-source/import" / git("mktree"),
             "Git objects": dest / "objects" / commit[:2] / commit[2:]}
    for i, (kind, body) in enumerate([("LFS", b"big leaf"), ("attachments", b"leaf for the issue"),
                                      ("release files", b"leaf for the release")]):
        sha = hashlib.sha256(body).hexdigest()
        files[kind] = write(new / "large-files" / sha[:2] / sha[2:4] / sha, body)
        dst.execute("insert into large_files values(?,?,1,null)", (sha, len(body)))
        if not i:
            write(old / "lfs" / sha[:2] / sha[2:4] / sha[4:], body)
            dst.execute("insert into lfs_files(repository_id,sha256,came_by,added_at) values(1,?,'upload',1)", (sha,))
        else:
            uuid = src.execute("select uuid from attachment where rowid=?", (i,)).fetchone()[0]
            write(old / "attachments" / uuid[0] / uuid[1] / uuid, body)
            dst.execute("""insert into attachments(uuid,repository_id,sha256,name,uploader_id,created_at,is_asset)
                           values(?,1,?,'leaf.txt',1,100000,?)""", (uuid, sha, i - 1))
            dst.execute("""insert into attachment_uses(attachment_id,issue_id,release_id,place,added_at)
                           values(?,?,?,'listed',1)""", (i, 1 if i == 1 else None, 1 if i == 2 else None))
    for db in (src, dst):
        db.commit()
        db.close()
    choices = {"accounts": {"maple": "maple", "elm": "elm"}, "omit": ["watches", "team rules"]}
    (root / "choices").write_text(json.dumps(choices))
    return files, marker


CHANGES = {
    "authors": "update issues set author_id=-2 where id=1",
    "accounts": "update accounts set full_name='Leaf' where id=1",
    "organisations": "update accounts set location='Hill' where id=3",
    "access": "update accounts set is_admin=1 where id=2",
    "emails": "update emails set verified_at=null where account_id=1",
    "members": "update organisation_members set is_public=1",
    "teams": "update teams set code=2",
    "collaborators": "update collaborators set permission='admin'",
    "visibility": "update repositories set is_private=0 where id=1",
    "settings": "update repository_settings set allow_by_hand=1",
    "repositories": "update repositories set is_template=1 where id=1",
    "topics": "delete from repository_topics where topic='tree'",
    "next number": "update issue_numbers set last=5",
    "issues": "update issues set number=5 where number=2",
    "labels": "update labels set color='111111'",
    "milestones": "update milestones set due_at=100",
    "issue labels": "delete from issue_labels",
    "assignees": "delete from issue_assignees",
    "dependencies": "delete from issue_dependencies",
    "times": "update spent_times set seconds=149",
    "reactions": "update reactions set account_id=2",
    "comments": "update timeline set actor_id=1 where kind='comment'",
    "revisions": "update revisions set body='New text'",
    "events": "delete from timeline where kind='closed'",
    "board": "insert into board_columns(repository_id,name,place,created_at) values(1,'Done',1,1)",
    "board access": "update repository_settings set has_board=1",
    "issue references": "update issue_references set closes=0",
    "live reference": "update issue_references set historical=0",
    "merge requests": "update merge_requests set head_branch='gone'",
    "commit statuses": "update commit_statuses set state='failure'",
    "live status": "update commit_statuses set historical=0",
    "live approval": "update reviews set historical=0",
    "reviews": "update reviews set state='changes'",
    "line comments": "update line_comments set path='sun'",
    "releases": "update releases set is_prerelease=1",
    "release file links": "delete from attachment_uses where release_id=1",
    "release file names": "update attachments set name='leaf-2.txt' where is_asset",
    "pictures": "update avatars set picture=X'010203' where repository_id=1",
    "attachment links": "update attachment_uses set issue_id=2 where issue_id=1",
    "branch rules": "update protected_branches set approvals=0 where pattern='main'",
    "priority": "update protected_branches set priority=4 where pattern='main'",
    "tag rules": "delete from protected_tag_lists where account_id=1",
    "hooks": "update webhooks set events='[]'",
    "hook addresses": "update webhooks set url=''",
    "live hook": "update webhooks set is_active=1",
    "deploy keys": "update deploy_keys set can_write=0",
    "live key": "update deploy_keys set is_active=1",
    "secret names": "delete from action_values where kind='secret'",
    "variables": "update action_values set value='red' where kind='variable'",
    "wiki lookup": "update repositories set name_key='wrong.wiki' where id=2",
    "import hold": "update repositories set import_hold=0 where id=1",
    "imported ref": "update import_refs set target='wrong' where repository_id=1 and name='refs/pull/3/head'",
    "work": "insert into tasks(kind,due_at,created_at) values('webhook.deliver',0,0)",
}


def test(root, binary):
    files, marker = make(root, binary)
    new = root / "new"
    db = new / "blood-source.db"
    original = db.read_bytes()
    for kind, change in [(None, None), *CHANGES.items(), *files.items(), ("credentials", new / "copy")]:
        if isinstance(change, str):
            connection = sqlite3.connect(db)
            # A matched row could still have kept the same value.
            table = change.split()[1 if change.startswith("update") else 2].split("(")[0]
            query = "select * from " + table
            before_rows = list(connection.execute(query))
            connection.execute("pragma synchronous=off")
            assert connection.execute(change).rowcount == 1
            assert list(connection.execute(query)) != before_rows
            connection.commit()
            connection.close()
        elif change:
            before = change.read_bytes() if change.exists() else None
            if before is not None:
                change.chmod(0o600)
            if kind in ("LFS", "attachments", "release files"):
                change.write_bytes(b"!" + before[1:])
            elif kind == "retention":
                change.write_text(change.name + "\n")
            else:
                change.write_bytes(marker.encode() if not before else b"ref: refs/heads/shade\n")
            assert change.read_bytes() != before
        run = subprocess.run([TOOL, "--old", root / "old", "--new", new, "--choices", root / "choices", "--json"],
                             capture_output=True, text=True)
        assert marker not in run.stdout + run.stderr
        assert run.returncode == int(bool(kind)), (kind, run.stdout, run.stderr)
        report = json.loads(run.stdout)
        results = report["kinds"]
        if kind:
            expected = {"Git objects": "Git", "retention": "Git refs", "priority": "branch rules",
                        "wiki lookup": "access", "import hold": "work", "imported ref": "Git refs",
                        "live key": "credentials", "live hook": "work",
                        "live status": "work", "live approval": "work", "live reference": "work"}
            assert not results[expected.get(kind, kind)]["accepted"], kind
        else:
            assert report["verdicts"]["maple/Sap"] == "same"
            assert results["Git refs"]["verified_retention_refs"] == 2
        if isinstance(change, str):
            db.write_bytes(original)
        elif change:
            if before is None:
                change.unlink()
            else:
                change.write_bytes(before)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        test(Path(directory), sys.argv[1])
