#!/usr/bin/env python3
"""A local plan against synthetic data, with SQLite's newest rows still in the WAL."""

import contextlib
import hashlib
import http.client
import json
import os
import signal
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

BINARY = Path(sys.argv[1]).resolve()
HERE = Path(__file__).resolve().parent
CONFIG = "[database]\nDB_TYPE=sqlite3\n[repository]\nROOT=git/repositories\n[lfs]\nPATH=git/lfs\n"


sys.path.insert(0, str(HERE.parent))
import waiting  # noqa: E402
from accounts import run as accounts  # noqa: E402


def example(old, version="17.0.5"):
    sample = json.loads((HERE / f"{version}.json").read_text())
    (old / "data").mkdir(parents=True)
    (old / "app.ini").write_text(
        CONFIG + "[service]\nREQUIRE_SIGNIN_VIEW=true\n[security]\nSECRET_KEY=example-never-show\n"
    )
    db = sqlite3.connect(old / "data/gitea.db")
    db.execute("PRAGMA journal_mode=WAL")
    for table, columns in sample["columns"].items():
        fields = [f'"{f}"' for f in columns.split()]
        db.execute(f'CREATE TABLE "{table}" ({",".join(fields)})')
        db.executemany(f'INSERT INTO "{table}" VALUES ({",".join("?" for _ in fields)})', sample["rows"][table])
    # The fixture excludes URLs. Model the empty links used by the filler.
    from servers import picture

    for table, directory in (("user", "avatars"), ("repository", "repo-avatars")):
        path = old / "data" / directory
        path.mkdir()
        for (name,) in db.execute(f"SELECT avatar FROM {table} WHERE avatar!=''"):
            (path / name).write_bytes(picture())
    db.execute("ALTER TABLE repository ADD COLUMN original_url TEXT DEFAULT ''")
    db.execute("ALTER TABLE repository ADD COLUMN original_service_type INTEGER DEFAULT 0")
    db.execute("ALTER TABLE commit_status ADD COLUMN target_url TEXT DEFAULT ''")
    for table, count in sample["counts"].items():
        db.execute(f'CREATE TABLE "{table}" (id INTEGER PRIMARY KEY)')
        db.executemany(f'INSERT INTO "{table}" VALUES (?)', [(i,) for i in range(count)])
    db.commit()

    def bare(path):
        root = old / "git/repositories" / path
        (root / "objects").mkdir(parents=True)
        (root / "refs").mkdir()
        (root / "HEAD").write_text("ref: refs/heads/main\n")

    users = {u[0]: u[1] for u in sample["rows"]["user"]}
    for _, owner, name, *_ in sample["rows"]["repository"]:
        bare(f"{users[owner]}/{name}.git".lower())
    bare("ada/red.cell.wiki.git")
    for _, _, _, uuid, size, *_ in sample["rows"]["attachment"]:
        file = old / "data/attachments" / uuid[0] / uuid[1] / uuid
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(b"x" * size)
    for _, oid, size in sample["rows"]["lfs_meta_object"]:
        file = old / "git/lfs" / oid[:2] / oid[2:4] / oid[4:]
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(b"large enough for a test\n" * 800)
        assert file.stat().st_size == size
    return db


def contents(path):
    info = path.lstat()
    fd = os.open(path, os.O_RDONLY | os.O_NOATIME)
    try:
        if stat.S_ISDIR(info.st_mode):
            data = {n: contents(path / n) for n in os.listdir(fd)}
        else:
            digest = hashlib.sha256()
            while block := os.read(fd, 65536):
                digest.update(block)
            data = digest.hexdigest()
        return info.st_ino, info.st_mode, info.st_atime_ns, info.st_mtime_ns, info.st_ctime_ns, data
    finally:
        os.close(fd)


def interruptions(top, command):
    # Stop on the first write to the private raw copy, independently of machine speed.
    lib = top / "stop.so"
    subprocess.run(["cc", "-shared", "-fPIC", HERE / "stop.c", "-o", lib, "-ldl"], check=True)
    work = top / "work"
    command = [*command, "--work", work]
    env = {**os.environ, "LD_PRELOAD": str(lib), "BS_TEST_RAW": str(work / "raw")}
    with subprocess.Popen(command, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
        try:
            _, status = os.waitpid(child.pid, os.WUNTRACED)
            assert os.WIFSTOPPED(status), status
            assert stat.S_IMODE(work.stat().st_mode) == 0o700
            assert stat.S_IMODE((work / "raw").stat().st_mode) == 0o600
        finally:
            child.kill()
        assert child.wait() == -signal.SIGKILL
    assert (work / "raw").exists()
    full = subprocess.run(command, env={**env, "BS_TEST_FULL": "1"}, capture_output=True, check=False, timeout=30)
    assert full.returncode == 1 and not full.stdout, full
    assert not (work / "raw").exists() and not (work / "copy").exists()


def main(top):
    old, new = top / "old", top / "new"
    db = example(old)
    cmd = [BINARY, "import", "plan", "--from", old, "--config", old / "app.ini", "--data", new, "--json"]
    try:
        for number in (4, 5, 6):
            head = old / f"git/repositories/ada/red.cell.git/refs/pull/{number}/head"
            head.parent.mkdir(parents=True)
            head.write_text("a" * 40 + "\n")
        before = contents(old)
        interruptions(top, cmd)
        answer = subprocess.run(cmd, capture_output=True, check=False, timeout=30)
        assert answer.returncode == 0 and not answer.stderr, answer
        assert b"example-never-show" not in answer.stdout
        plan = json.loads(answer.stdout)
        assert not plan["repositories"][3]["discussion"]["losses"]
        settings = plan["repositories"][3]["options"]
        assert settings["branches"][0]["pattern"] == "main" and settings["tags"][0]["pattern"] == "v*"
        counts = {c["kind"]: c["count"] for c in plan["counts"]}
        assert counts["Issues"] == 2 and counts["Merge requests"] == 3 and counts["Wikis"] == 1
        assert counts["LFS objects"] == 1 and counts["Releases"] == 2 and counts["Missing posters"] == 1
        assert len(plan["repositories"]) == 5 and all(r["private"] for r in plan["repositories"])
        assert contents(old) == before and not new.exists()
        subprocess.run(
            [BINARY, "admin", "person", "create", "ada", "--admin", "--data", new], capture_output=True, check=True
        )
        ours = contents(new)
        clash = subprocess.run(cmd, capture_output=True, check=False, timeout=30)
        assert clash.returncode == 3 and json.loads(clash.stdout)["checked_destination"], clash
        assert before == contents(old) and ours == contents(new)
        (old / "app.ini").write_text(CONFIG)
        default = subprocess.run(cmd, capture_output=True, check=False, timeout=30)
        assert default.returncode == 3 and all(r["private"] for r in json.loads(default.stdout)["repositories"]), default

        # The second repository has a valid link to the same file.
        db.execute("UPDATE lfs_meta_object SET size='unknown' WHERE repository_id=4")
        db.commit()
        broken = subprocess.run(cmd, capture_output=True, check=False, timeout=30)
        report = json.loads(broken.stdout)
        assert broken.returncode == 3 and any("LFS object" in problem for problem in report["problems"]), broken
        assert report["file_bytes"] == plan["file_bytes"] and len(report["repositories"]) == 5
        db.execute("UPDATE version SET version=999")
        db.commit()
        refused = subprocess.run(cmd, capture_output=True, check=False, timeout=30)
        assert refused.returncode == 1 and not refused.stdout, refused
    finally:
        db.close()
    print(
        "Import plan passed with WAL, sign-in required, occupied name, unchanged directories, kill, full disk and an unknown layout."
    )


def rule_order(top):
    old = top / "ordered"
    with contextlib.closing(example(old, "28.5.0")) as db:
        history(old, db)
        db.execute("UPDATE repository SET is_mirror=1 WHERE id=4")
        for number, name, checks in ((4, "release/first", 0), (5, "old/**", 0), (6, "old/[a]", 0), (7, "checked", 1)):
            db.execute("INSERT INTO protected_branch SELECT * FROM protected_branch WHERE id=3")
            db.execute("""UPDATE protected_branch SET id=?,priority=?,branch_name=?,enable_status_check=?,
                       status_check_contexts='["build/?"]' WHERE rowid=last_insert_rowid()""", (number, number, name, checks))
        db.commit()
    cmd = [BINARY, "import", "plan", "--from", old, "--config", old / "app.ini", "--data", top / "empty", "--json"]
    plan = json.loads(subprocess.run(cmd, capture_output=True, timeout=30, check=True).stdout)
    assert any("Ada/Red.Cell" in loss and "ordinary repository" in loss for loss in plan["losses"])
    options = plan["repositories"][3]["options"]
    rules = {b["pattern"]: b for b in options["branches"]}
    assert "release/*" in rules and "release/first" not in rules
    assert rules["old/**"]["push"] == "nobody"
    for pattern in ("old/**", "checked"):
        rule = rules[pattern]
        assert rule["merge"] == "listed" and rule["admins"] and rule["bypass"] == "nobody"
        assert not any(e["rule"] == rule["id"] and e["what"] == "merge" and e["people"] for e in options["exceptions"])


def history(old, db):
    """Build real packs and a commit reachable only through a review."""
    env = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null",
               GIT_AUTHOR_NAME="Ada", GIT_COMMITTER_NAME="Ada",
               GIT_AUTHOR_EMAIL="ada@example.invalid", GIT_COMMITTER_EMAIL="ada@example.invalid")

    def git(*args, data=b""):
        return subprocess.check_output(["git", "-C", root, *args], input=data, env=env, timeout=20).decode().strip()

    for name in ("red.cell", "red.cell.wiki"):
        root = old / "git/repositories/ada" / f"{name}.git"
        git("init", "--bare", "--quiet", "--template=")
        blob = git("hash-object", "-w", "--stdin", data=b"# Test\n")
        entries = f"100644 blob {blob}\tHome.md\n"
        if name == "red.cell":
            workflow = b"name: CI\non: push\njobs:\n  a: {runs-on: small, steps: [{run: 'true'}]}\n"
            ci = git("hash-object", "-w", "--stdin", data=workflow)
            workflows = git("mktree", data=f"100644 blob {ci}\tci.yml\n".encode())
            forgejo = git("mktree", data=f"040000 tree {workflows}\tworkflows\n".encode())
            entries += f"040000 tree {forgejo}\t.forgejo\n"
        tree = git("mktree", data=entries.encode())
        head = git("commit-tree", tree, "-m", "First")
        git("update-ref", "refs/heads/main", head)
        if name == "red.cell":
            git("update-ref", "refs/tags/v1", head)
            db.execute("UPDATE release SET sha1=? WHERE tag_name='v1'", (head,))
            other = git("mktree", data=f"100644 blob {blob}\tSecond.md\n".encode())
            change = git("commit-tree", other, "-p", head, "-m", "New page")
            git("update-ref", "refs/heads/work/open", change)
            for n in (4, 5, 6, 9):
                git("update-ref", f"refs/pull/{n}/head", change if n == 4 else head)
            git("repack", "-adq")
            git("pack-refs", "--all")
            hidden = git("commit-tree", tree, "-m", "Reviewed")
            db.execute("UPDATE comment SET commit_sha=? WHERE type=21", (hidden,))
            db.execute("UPDATE comment SET commit_sha=? WHERE type=4", (head,))
            db.execute("UPDATE commit_status SET sha=?", (head,))
            db.execute("UPDATE review SET commit_id=?", (hidden,))
            db.execute("UPDATE review SET commit_id=? WHERE issue_id=4", (change,))
            db.execute("UPDATE comment SET poster_id=3 WHERE id=7")
            db.execute("UPDATE issue SET content='Closes #3 and mentions @bob' WHERE id=4")
            db.execute("UPDATE issue SET content='[notes](https://old.invalid/attachments/' || "
                       "(SELECT uuid FROM attachment WHERE id=2) || ')' WHERE id=2")
            db.execute("UPDATE pull_request SET merge_base=?, merged_commit_id=?", (head, head))
            db.commit()
    return hidden


def publication(top):
    old, new, plan = top / "source", top / "destination", top / "reviewed.json"
    db = example(old)
    try:
        hidden = history(old, db)
        db.execute("INSERT INTO project VALUES (1,4,'','',0)")
        db.execute("INSERT INTO project_board VALUES (1,1,'Ideas','',0,1600000000)")
        db.execute("UPDATE repo_unit SET default_permissions=1 WHERE repo_id=4 AND type=8")
        db.execute("DELETE FROM repo_unit WHERE repo_id=3 AND type IN (5,8)")
        db.execute("UPDATE issue SET content='Closes #3 and !5, @BoB' WHERE id=4")
        db.execute("UPDATE issue SET original_author='alice',poster_id=1 WHERE id=3")
        db.execute("UPDATE issue_assignees SET assignee_id=3")
        db.execute("UPDATE comment SET assignee_id=45 WHERE type=9")
        db.execute("UPDATE comment SET content='See !5' WHERE type=21 AND issue_id=4")
        db.execute("UPDATE commit_status SET creator_id=3")
        db.execute("UPDATE tracked_time SET user_id=3")
        for ident, kind in ((90, 10), (91, 6)):
            db.execute("INSERT INTO comment SELECT * FROM comment WHERE id=2")
            db.execute("""UPDATE comment SET id=?,type=?,issue_id=3,old_title='Before',new_title='Second',
                          ref_repo_id=4,ref_issue_id=4,ref_comment_id=0,ref_action=1 WHERE rowid=last_insert_rowid()""",
                       (ident, kind))
        db.execute("UPDATE attachment SET uploader_id=3 WHERE id=2")
        for number, release, name in ((4, 1, "notes.txt"), (5, 1, "notes-2.txt"), (6, 2, "draft.txt")):
            uuid = f"00000000-0000-4000-8000-{number:012d}"
            db.execute("INSERT INTO attachment SELECT * FROM attachment WHERE id=1")
            db.execute("UPDATE attachment SET id=?,release_id=?,name=?,uuid=? WHERE rowid=last_insert_rowid()",
                       (number, release, name, uuid))
            path = old / "data/attachments/0/0" / uuid
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(bytes([number]) * 5)
        # Exercise the optional description column observed on Gitea 28.
        for column in ("owner_id", "repo_id", "name", "data", "description"):
            db.execute(f"ALTER TABLE action_variable ADD COLUMN {column}")
        db.execute("INSERT INTO action_variable VALUES (1,0,4,'WHERE_TO','example-private-value',' Staging site ')")
        db.execute("UPDATE repository SET avatar=? WHERE id=3", ("b" * 32,))
        (old / "data/repo-avatars" / ("b" * 32)).write_bytes(b"\x89PNG\r\n\x1a\n" + bytes(25))
        db.execute("INSERT INTO issue SELECT * FROM issue WHERE id=2")
        db.execute('UPDATE issue SET id=700,"index"=2147483646,name="" WHERE rowid=last_insert_rowid()')
        db.commit()
    finally:
        db.close()
    (old / "app.ini").write_text(CONFIG + "[service]\nREQUIRE_SIGNIN_VIEW=false\n")
    before = contents(old)

    def call(*args, status=0):
        result = subprocess.run([BINARY, "--data", new, *args], capture_output=True, timeout=45, check=False)
        assert b"example-private-value" not in result.stdout + result.stderr
        assert result.returncode == status, (result.returncode, result.stderr, result.stdout[:300] if args[0] == "import" else "")
        return result.stdout

    call("admin", "person", "create", "alice", "--admin")
    call("admin", "person", "create", "bob")
    make = ["import", "plan", "--work", top / "work", "--from", old, "--config", old / "app.ini",
            "--join", "Ada=alice", "--join", "Bo=bob", "--with-rights", "--accept-losses", "--json"]
    apply = ["import", "apply", "--work", top / "work", "--plan", plan, "--json"]
    plan.write_bytes(call(*make, "--only", "Ada/Red.Cell"))
    fixture = json.loads(plan.read_bytes())
    red = fixture["repositories"][3]
    assert red["board_off"] and red["allowed_public"]
    assert red["discussion"]["last"] == 6 and any("issue 700" in loss for loss in red["discussion"]["losses"])
    assert any("earlier migration" in loss for loss in fixture["losses"])
    assert not any("comment 90" in loss for loss in red["discussion"]["losses"])
    fixture["repositories"][3]["private"] = False
    plan.write_text(json.dumps(fixture))
    call(*apply, status=1)
    plan.write_bytes(call(*make, "--only", "Ada/Red.Cell"))

    def rows(query, params=()):
        with contextlib.closing(sqlite3.connect(new / "blood-source.db")) as store:
            return store.execute(query, params).fetchall()

    accounts.BINARY = BINARY
    for at in ("git", "large", "full", "1", "2"):
        server = accounts.Server(new, **{**os.environ, "LD_PRELOAD": str(top / "stop.so"), "BS_TEST_IMPORT_STOP": at})
        try:
            call(*apply, status=1)
            if at != "full":
                assert server.process.wait(10) == -signal.SIGKILL, at
            assert not rows("SELECT id FROM repositories"), at
            if at == "2":
                keys = rows("SELECT storage_key FROM import_staging ORDER BY storage_key")
                assert len(keys) == 2
                # Listing the parent directories can update their access times.
                trees = [new / "repositories" / key[:2] / (key + ".git") for key, in keys]
                staged = [contents(tree) for tree in trees]
                report = call("doctor", "--json", status=3).decode()
                assert "unfinished import" in report and all(key in report for key, in keys), report
                assert "No repository in the database uses" not in report
                assert [contents(tree) for tree in trees] == staged
                assert rows("SELECT storage_key FROM import_staging ORDER BY storage_key") == keys
        finally:
            server.stop()
    server = accounts.Server(new, **os.environ)
    try:
        result = json.loads(call(*apply))
        assert result["copied"] == 1, result
        assert rows("SELECT count(*) FROM repositories") == [(2,)]
        assert not rows("SELECT * FROM import_staging")
        [(ref, key)] = rows("""SELECT h.name,r.storage_key FROM import_refs h JOIN repositories r ON r.id=h.repository_id
                               WHERE h.name LIKE 'refs/blood-source/import/%' AND h.target=?""", (hidden,))
        backups = top / "backups"
        backups.mkdir()
        backup = Path(json.loads(call("backup", backups, "--json"))["path"])
        packed = backup / "repositories" / key[:2] / (key + ".git") / "packed-refs"
        packed.write_bytes(packed.read_bytes().replace(f"{hidden} {ref}\n".encode(), b""))
        # Make the manifest agree so only the database can tell that the last ref is missing.
        manifest = backup / "manifest.json"
        data = json.loads(manifest.read_text())
        record = next(f for f in data["files"] if f["path"] == str(packed.relative_to(backup)))
        record.update(size=packed.stat().st_size, sha256=hashlib.sha256(packed.read_bytes()).hexdigest())
        manifest.write_text(json.dumps(data))
        (backup / "manifest.sha256").write_text(hashlib.sha256(manifest.read_bytes()).hexdigest() + "  manifest.json\n")
        assert ref in call("backup", "verify", backup, "--json", status=3).decode()
        plan.write_bytes(call(*make, "--owner", "Vessel=alice", "--public", "Ada/Stamp"))
        result = json.loads(call(*apply))
        assert result["copied"] == 4 and result["unchanged"] == 1, result
        assert any("Stamp" in x and "picture" in x for x in result["losses"])
        assert any("notes.txt" in x and "notes-3.txt" in x for x in result["changes"])
        assert rows("SELECT count(*) FROM large_files") == [(5,)]
        assert rows("SELECT count(*) FROM lfs_files") == [(2,)]
        assert rows("""SELECT f.is_private, f.stays_private, p.name FROM repositories f
                       JOIN repositories p ON p.id=f.fork_of""") == [(1, 1, "Red.Cell")]
        assert not rows("SELECT 1 FROM import_rows")
        assert rows("SELECT count(*) FROM team_members") == [(1,)]
        assert rows("SELECT count(*) FROM teams") == [(1,)]
        assert rows("""SELECT r.name,a.name,c.permission FROM collaborators c JOIN accounts a ON a.id=c.account_id
                       JOIN repositories r ON r.id=c.repository_id""") == [("Red.Cell", "bob", "write")]
        assert rows("""SELECT r.name,a.name,t.code,t.issues,t.merges,t.releases,t.wiki,t.projects,t.packages,t.actions
                       FROM teams t JOIN team_repositories tr ON tr.team_id=t.id JOIN team_members m ON m.team_id=t.id
                       JOIN accounts a ON a.id=m.account_id JOIN repositories r ON r.id=tr.repository_id""") == [
                           ("Archive", "bob", 1, 1, 0, 0, 0, 0, 0, 0)]
        assert rows("SELECT has_board FROM repository_settings JOIN board_columns USING(repository_id)") == [(0,)]
        assert rows("SELECT count(*) FROM reviews WHERE historical=1") == [(3,)]
        assert rows("""SELECT original FROM import_texts t JOIN reviews r ON r.timeline_id=t.entry
                       JOIN issues i ON i.id=t.issue_id WHERE i.number=4""") == [("Yes\n\nSee !5",)]
        assert rows("SELECT name FROM import_accounts WHERE old_id=45 AND history_id IS NOT NULL") == [("Deleted author 45",)]
        assert rows("SELECT count(*) FROM commit_statuses WHERE historical=1") == [(3,)]
        assert rows("SELECT count(*) FROM line_comments") == [(3,)]
        assert rows("SELECT sum(maintainers_may_edit) FROM merge_requests") == [(0,)]
        assert rows("SELECT count(*) FROM attachment_uses") == [(6,)]
        assert rows("SELECT tag,is_draft,is_prerelease FROM releases ORDER BY tag") == [("v1", 0, 0), ("v2", 1, 1)]
        assert rows("""SELECT r.tag,a.name FROM attachment_uses u JOIN attachments a ON a.id=u.attachment_id
                       JOIN releases r ON r.id=u.release_id WHERE a.is_asset ORDER BY a.id""") == [
                           ("v1", "notes.txt"), ("v1", "notes-3.txt"), ("v1", "notes-2.txt"), ("v2", "draft.txt")]
        assert rows("SELECT name,value,description FROM action_values WHERE kind='variable'") == [
            ("WHERE_TO", "example-private-value", "Staging site")]
        assert rows("SELECT count(*) FROM revisions") == [(3,)]
        assert rows("SELECT name,sealed FROM action_values WHERE kind='secret'") == [("BUILD_KEY", None)]
        assert rows("SELECT title,is_active,can_write FROM deploy_keys") == [("Build", 0, 0)]
        assert rows("SELECT is_active,url,secret,authorization,events FROM webhooks") == [(0, "", None, None, '["push"]')]
        assert rows("SELECT topic FROM repository_topics ORDER BY topic") == [("cells",), ("red",)]
        assert rows("SELECT pattern,push,approvals,require_signed,applies_to_admins FROM protected_branches "
                    "WHERE repository_id=(SELECT id FROM repositories WHERE name='Red.Cell') ORDER BY pattern") == [
            ("main", "nobody", 1, 1, 1), ("release/*", "listed", 0, 0, 0)]
        assert rows("SELECT pattern,a.name FROM protected_tags t JOIN protected_tag_lists l ON l.protection_id=t.id "
                    "JOIN accounts a ON a.id=l.account_id ORDER BY pattern") == [("release*", "bob"), ("v*", "alice")]
        assert rows("SELECT maintainers_may_edit FROM repository_settings JOIN board_columns USING(repository_id)") == [(0,)]
        assert rows("SELECT count(account_id),count(repository_id) FROM avatars") == [(2, 1)]
        assert rows("SELECT name FROM repositories WHERE is_private=0") == [("Stamp",)]
        assert server.ask("GET", "/api/v1/repos/alice/Red.Cell")[0] == 404
        status, stamp, _ = server.ask("GET", "/api/v1/repos/alice/Stamp")
        assert status == 200 and stamp["has_code"] and not any(stamp[k] for k in ("has_wiki", "has_projects", "has_actions")), stamp
        assert not rows("SELECT id FROM accounts WHERE name_key='cy'")
        call("admin", "person", "create", "cy", status=2)
    finally:
        server.stop()
    server = accounts.Server(new, **os.environ)
    try:
        assert not rows("SELECT id FROM repositories WHERE import_hold<>1 OR has_actions<>0")
        assert not rows("SELECT id FROM mirrors")
        assert not rows("SELECT id FROM tasks WHERE kind = 'mirror.sync'")
        for table in ("runs", "jobs", "webhook_deliveries", "action_schedules", "pushes"):
            assert not rows(f"SELECT 1 FROM {table}"), table
        assert not rows("SELECT id FROM events WHERE repository_id IS NOT NULL")
        # Startup counts the branch and packs both Git trees. Packing writes
        # their sizes and maintenance records in a separate transaction.
        with waiting.deadline("count and pack the imported trees after restart", 45):
            while not rows("""SELECT 1 FROM repositories r JOIN refs f ON f.repository_id=r.id
                              JOIN commit_tallies t ON t.repository_id=r.id AND t.counted_to=f.target
                              WHERE r.name='Red.Cell' AND f.name='refs/heads/' || r.default_branch
                                AND NOT EXISTS(SELECT 1 FROM maintenance WHERE pushes_since>0)"""):
                time.sleep(0.025)
        with contextlib.closing(sqlite3.connect(new / "blood-source.db")) as store:
            # A scheduled task can advance while we compare. Still check
            # that the replay has not added or replaced a task.
            def snapshot():
                rows = [line for line in store.iterdump()
                        if not line.startswith(('INSERT INTO "careful_steps"', 'INSERT INTO "tasks"'))]
                return rows + [str(row) for row in store.execute("SELECT id,kind,subject FROM tasks ORDER BY id")]

            original = snapshot()
            again = json.loads(call(*apply))
            assert again["unchanged"] == 5 and not again["copied"], again
            after = snapshot()
            assert after == original, {s.split(" VALUES")[0][:70] for s in set(after) ^ set(original)}
        call("import", "resolve", "--source", result["source"], "--old-id", "3", "--free")
        call("admin", "person", "create", "cy")
        assert rows("SELECT account_id FROM import_accounts WHERE old_id=3") == [(None,)]
        token = call("admin", "token", "create", "alice", "--name", "test", "--scopes", "all").decode().strip().splitlines()[-1]
        auth = {"Authorization": "token " + token}
        base = "/api/v1/repos/alice/Red.Cell/"
        reply, comments, _ = server.ask("GET", base + "issues/3/comments", **auth)
        assert reply == 200 and comments[0]["user"]["login"] == "" and comments[0]["user"]["full_name"] == "Cy", comments
        code, issue, _ = server.ask("GET", base + "issues/3", **auth)
        assert code == 200 and issue["user"]["login"] == "" and issue["user"]["full_name"] == "alice", issue
        code, statuses, _ = server.ask("GET", base + "commits/main/statuses", **auth)
        assert code == 200 and all(s["creator"]["full_name"] == "Cy" for s in statuses) and len(statuses) == 3, statuses
        code, times, _ = server.ask("GET", base + "issues/2/times", **auth)
        assert code == 200 and times[0]["user_name"] == "Cy", times
        code, uploads, _ = server.ask("GET", base + "issues/2/assets", **auth)
        assert code == 200 and uploads[0]["uploader"] == "Cy", uploads
        call("import", "resolve", "--source", result["source"], "--old-id", "3", "--join", "cy")
        code, assigned, _ = server.ask("GET", base + "issues?assigned_by=cy", **auth)
        assert code == 200 and [i["number"] for i in assigned] == [2], assigned
        link = rows("SELECT body FROM issues WHERE number=2")[0][0]
        assert link.startswith("[notes](/attachments/")
        for headers, expected in (({}, 404), (auth, 200)):
            with contextlib.closing(http.client.HTTPConnection(server.address, timeout=20)) as client:
                client.request("GET", link[8:-1], headers=headers)
                file = client.getresponse()
                assert file.status == expected, file.status
                if expected == 200:
                    assert file.read() == b"xxxxx"
        assert server.ask("PUT", base + "collaborators/cy", {"permission": "read"}, **auth)[0] == 204
        token = call("admin", "token", "create", "cy", "--name", "reader", "--scopes", "all").decode().strip().splitlines()[-1]
        reader = {"Authorization": "token " + token}
        assert server.ask("GET", base[:-1], **reader)[0] == 200
        assert not rows("SELECT id FROM notifications") and not rows("SELECT issue_id FROM subscriptions")
        assert server.ask("PUT", base + "subscription", **reader)[0] == 200
        assert server.ask("POST", base + "issues/3/comments", {"body": "After import"}, **auth)[0] == 201
        with waiting.deadline("notify a watcher while Actions is held", 30):
            while not rows("SELECT id FROM notifications"):
                time.sleep(0.025)
        assert rows("""SELECT a.name, i.number, r.import_hold FROM notifications n JOIN accounts a ON a.id=n.account_id
                       JOIN issues i ON i.id=n.issue_id JOIN repositories r ON r.id=n.repository_id""") == [("cy", 3, 1)]
        draft = rows("SELECT uuid FROM attachments WHERE name='draft.txt'")[0][0]
        for headers, expected in ((reader, 404), (auth, 200)):
            with contextlib.closing(http.client.HTTPConnection(server.address, timeout=20)) as client:
                client.request("GET", "/attachments/" + draft, headers=headers)
                file = client.getresponse()
                assert file.status == expected, file.status
                if expected == 200:
                    assert file.read() == bytes([6]) * 5
        # Keep the imported approvals requirement and isolate it from the signature check.
        assert server.ask("PATCH", base + "branch_protections/main", {"require_signed_commits": False}, **auth)[0] == 200
        status, result, _ = server.ask("POST", base + "pulls/4/merge", {"Do": "merge"}, **auth)
        assert status == 405 and result["code"] == "approvals-missing", (status, result)
        change = {"body": "See #3 and !5 again, @bob and @cy"}
        status, reply, _ = server.ask("PATCH", base + "pulls/4", change, **auth)
        assert status == 201, (status, reply)
        with waiting.deadline("only new names in an edit count as mentions", 30):
            while not rows("SELECT 1 FROM event_consumers WHERE name='following' AND position=(SELECT max(id) FROM events)"):
                time.sleep(0.025)
        assert rows("""SELECT a.name FROM subscriptions s JOIN accounts a ON a.id=s.account_id JOIN issues i ON i.id=s.issue_id
                       WHERE i.number=4 AND s.reason='mention'""") == [("cy",)]
        assert rows("SELECT historical,closes FROM issue_references") == [(1, 1)]
        assert rows("SELECT detail->>'from',detail->>'to' FROM timeline WHERE kind='renamed'") == [("Before", "Second")]
        assert rows("SELECT changed FROM import_repositories WHERE old_id=4") == [(1,)]
        assert contents(old) == before
        assert json.loads(call("doctor", "--json"))["ok"]
    finally:
        server.stop()
    server = accounts.Server(new, **os.environ)
    try:
        for table in ("runs", "jobs", "webhook_deliveries", "action_schedules", "pushes"):
            assert not rows(f"SELECT 1 FROM {table}"), table
        assert rows("SELECT closed_at FROM issues WHERE number=3") == [(None,)]
        assert not rows("SELECT 1 FROM tasks WHERE kind IN ('merge.hold','merge.follow','merge.auto') AND subject!=''")
        # The filler made this branch as Bo, the one writer on the list.
        token = call("admin", "token", "create", "bob", "--name", "writer", "--scopes", "all").decode().strip().splitlines()[-1]
        branch = {"new_branch_name": "release/one", "old_ref_name": "main"}
        assert server.ask("POST", base + "branches", branch, **auth)[0] == 403
        assert server.ask("POST", base + "branches", branch, Authorization="token " + token)[0] == 201
    finally:
        server.stop()

    new = top / "without-rights"
    call("admin", "person", "create", "alice", "--admin")
    # A local administrator who could not read the variable on the old server.
    call("admin", "person", "create", "bob", "--admin")
    make.remove("--with-rights")
    with contextlib.closing(sqlite3.connect(old / "data/gitea.db")) as db:
        db.execute("DELETE FROM repo_unit WHERE repo_id=4 AND type IN (1,4)")
        db.commit()
    plan.write_bytes(call(*make, "--owner", "Vessel=alice"))
    server = accounts.Server(new, **{**os.environ, "BLOOD_SOURCE_WEBHOOKS_ALLOWED_HOSTS": "127.0.0.1",
                                     "BLOOD_SOURCE_MIRRORS_ALLOW_HTTP": "yes"})
    try:
        result = json.loads(call(*apply))
        assert result["copied"] == 5 and any("grants omitted" in s for s in result["losses"]), result
        assert rows("SELECT push FROM protected_branches WHERE pattern='release/*'") == [("listed",)]
        assert not rows("SELECT 1 FROM protected_branch_lists")
        assert not rows("SELECT 1 FROM action_values WHERE kind='variable'")
        # Bring back code and then releases. The old release must be intact
        # and neither switch may lift the hold on Actions.
        token = call("admin", "token", "create", "alice", "--name", "owner", "--scopes", "all").decode().strip().splitlines()[-1]
        auth = {"Authorization": "token " + token}
        release = base + "releases/tags/v1"
        status, repo, _ = server.ask("GET", base[:-1], **auth)
        assert status == 200 and not any(repo[k] for k in ("has_code", "has_pull_requests", "has_releases"))
        status, repo, _ = server.ask("PATCH", base[:-1], {"has_code": True}, **auth)
        assert status == 200 and repo["has_pull_requests"] and server.ask("GET", release, **auth)[0] == 404
        assert server.ask("PATCH", base[:-1], {"has_releases": True}, **auth)[0] == 200
        status, restored, _ = server.ask("GET", release, **auth)
        assert status == 200 and restored["tag_name"] == "v1" and len(restored["assets"]) == 3
        assert not rows("SELECT 1 FROM repositories WHERE import_hold<>1 OR has_actions<>0")
        for table in ("runs", "jobs", "webhook_deliveries", "action_schedules", "collaborators", "team_members", "team_repositories"):
            assert not rows(f"SELECT 1 FROM {table}"), table

        # Both repositories still have Actions on hold. An owner can set up
        # a mirror and send a workflow without starting it on the other side.
        status, mirror, _ = server.ask("POST", base + "push_mirrors", {
            "remote_address": f"http://{server.address}/alice/Empty_-test",
            "remote_username": "alice", "remote_password": token, "interval": "0", "branch_filter": "main",
        }, **auth)
        assert status == 200, (status, mirror)
        with waiting.deadline("sync the new mirror after import", 45):
            while rows("SELECT 1 FROM tasks WHERE kind='mirror.sync' AND state IN ('running','waiting')"):
                time.sleep(0.025)
        result = rows("SELECT synced_at IS NOT NULL, last_error FROM mirrors")
        assert result == [(1, "")], result
        assert rows("""SELECT 1 FROM refs src JOIN refs dst USING(name,target)
                       JOIN repositories r ON r.id=dst.repository_id
                       WHERE src.repository_id=? AND src.name='refs/heads/main' AND r.name='Empty_-test'""", (repo["id"],))
        [(event,)] = rows("SELECT max(id) FROM events WHERE push_id IS NOT NULL")
        assert event
        with waiting.deadline("Actions to process the mirror push", 45):
            while not rows("SELECT 1 FROM event_consumers WHERE name='actions' AND position>=?", (event,)):
                time.sleep(0.025)
        assert not rows("SELECT 1 FROM repositories WHERE import_hold<>1 OR has_actions<>0")
        assert not rows("SELECT 1 FROM runs")
    finally:
        server.stop()
    with contextlib.closing(sqlite3.connect(new / "blood-source.db")) as db:
        db.execute("UPDATE import_sources SET digest=substr(digest,3)")
        db.commit()
    legacy = json.loads(call(*make, "--owner", "Vessel=alice", status=3))
    assert any("protocol 2" in message for message in legacy["problems"])
    print("Import publication passed with Git, wiki, LFS, rights, restart, interrupted transfers, full disk and replay.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="bs-import-") as directory:
        main(Path(directory))
        rule_order(Path(directory))
        publication(Path(directory))
