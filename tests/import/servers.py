#!/usr/bin/env python3
"""Exercise the local importer with throwaway rootless images, one at a time."""

import base64
import hashlib
import json
import os
import secrets
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

IMAGES = {
    "17.0.5": "codeberg.org/forgejo/forgejo@sha256:721c0b67b67233cb5055ecd9203867aeb96a55d6a40b9011636649ee709ca9c9",
    "16.0.7": "codeberg.org/forgejo/forgejo@sha256:85c09de612c60347d3d44582ca8cb32e7ac46309a544e35b2cb27dad2e5ad5bd",
    "28.5.0": "docker.gitea.com/gitea@sha256:90653821ae0010ec43d8cc186521dc4a967f24c48b28cece3200468e5409da06",
    "1.27.3": "docker.gitea.com/gitea@sha256:1c17ecaead42eb3b5391553d8708103a4beb0e86edf5b9ebc1eb269c318845f2",
}

# Use smaller examples for checking layouts. Some older image indexes point at
# missing manifests. Run those official x86-64 releases in the 16.0.7 image.
OTHER_IMAGES = {
    "17.0.0": "codeberg.org/forgejo/forgejo@sha256:6554520f7574602100b7d6620c6ac5b18cec30325f823777497eac36234f5cf8",
    "17.0.1": "codeberg.org/forgejo/forgejo@sha256:5ef02fbcf22beef56b8c844952ffad58cfe177b6f98e46e6abb5df90b88dc8d3",
    "17.0.2": "codeberg.org/forgejo/forgejo@sha256:39362ab93a94c0c9b8b330d2a877ddbb3f02fa8c0cba1b8d686d437b39f36a04",
    "17.0.3": "codeberg.org/forgejo/forgejo@sha256:e35dcbe7539384afe5e90c42bb2a59c03763cfd971c0e4c46691638fc9415bcd",
    "17.0.4": "codeberg.org/forgejo/forgejo@sha256:c983feb402213102f5e07dc75df515722ec6f43dc4bef2416cee34d49a699cf7",
    "28.0.0": "docker.gitea.com/gitea@sha256:c168e7ccb767164793a67e1e874639488260795567337452b06292d1515bea12",
    "28.3.0": "docker.gitea.com/gitea@sha256:40c5a68a0463c0940e1ae32626c8300dd0572f3558e390073ad8379ca67c0e1d",
    "1.27.0": "docker.gitea.com/gitea@sha256:414ba5b2b1163480e9ed4213a989cd798579cfa88582a2359303273009b2b852",
    "1.27.2": "docker.gitea.com/gitea@sha256:c7953964c6e8fe532cf7fc3f3efdea1d0b161d7859c47e04f5e05489d494dea0",
    "28.1.0": "docker.gitea.com/gitea@sha256:b1a90409ae9afcd5a5725404c3639da7245248848b99e35332968891290b953e",
    "28.2.0": "docker.gitea.com/gitea@sha256:94807314454f6525994a3b76286ba12bc7e7f8cd14f61d9e67431767f8103306",
    "28.4.0": "docker.gitea.com/gitea@sha256:15ab7fadb44981a2b781f40c712cad07066197f395100ea1c6326e14e5bb073a",
    "1.27.1": "docker.gitea.com/gitea@sha256:36cce26be71609091e1236d5b5de2c66a81fb8a7d45756a5fd3b7a28c11733b7",
}
FORGEJO_BINARIES = {
    "16.0.0": "c686f95df0b025d6075eaf4722f67179b945a1556acfc552408eeab624ed4f28",
    "16.0.1": "7a4c568136650c10498a9d3d62c7fd630a0cf09c166293ebd78708248f6398fc",
    "16.0.2": "5e50539cdd9ffb870ef0d461000ed38f5220abf903e82812a38e3c1b0cdbfa0c",
    "16.0.3": "90afc533a9025a0d916543f8aca79e65c8df141cfe51f298197789e78d5af97d",
    "16.0.4": "163c1d3dbe3666824438774303fd2d5cdaa11e481185899c173277ab59426afa",
    "16.0.5": "2c548bf1bfa09a441a3a674b1dd4959d77576816ad50534c23496908a3ea5a19",
    "16.0.6": "b90e22c2e5534fd7705d93d81ecea792b00f15cad0ee7bbc3061c65bf9524293",
}


def podman(*args):
    return subprocess.check_output(["podman", *args], timeout=300, text=True).strip()


class Server:
    def __init__(self, root, version, binaries=None):
        self.root = root
        self.version = version
        self.name = "bs-import-" + secrets.token_hex(8)
        self.mount = []
        if version in FORGEJO_BINARIES:
            binary = (binaries / f"forgejo-{version}-linux-amd64").resolve()
            with binary.open("rb") as f:
                if hashlib.file_digest(f, "sha256").hexdigest() != FORGEJO_BINARIES[version]:
                    raise RuntimeError(f"Incorrect checksum for {version}")
            self.mount = ["-v", f"{binary}:/usr/local/bin/gitea:ro,Z"]
            self.image = IMAGES["16.0.7"]
        else:
            self.image = (IMAGES | OTHER_IMAGES)[version]
        self.program = "forgejo" if "forgejo" in self.image else "gitea"
        self.password = secrets.token_urlsafe(24)
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def start(self):
        for d in ("data", "etc"):
            (self.root / d).mkdir()
        settings = {
            "security__INSTALL_LOCK": "true",
            "database__DB_TYPE": "sqlite3",
            "database__SQLITE_JOURNAL_MODE": "WAL",
            "server__OFFLINE_MODE": "true",
            "server__LFS_START_SERVER": "true",
            "service__DISABLE_REGISTRATION": "true",
            "mailer__ENABLED": "false",
            "cron_0X2E_update_checker__ENABLED": "false",
            "migrations__ALLOW_LOCALNETWORKS": "true",
            "migrations__ALLOWED_DOMAINS": "127.0.0.1",
            "webhook__ALLOWED_HOST_LIST": "loopback",
            "repository__ENABLE_PUSH_CREATE_USER": "false",
            "actions__ENABLED": "true",
        }
        env = [w for k, v in settings.items() for w in ("-e", f"{self.program.upper()}__{k}={v}")]
        podman(
            "run",
            "-d",
            "--rm",
            "--name",
            self.name,
            "--userns=keep-id:uid=1000,gid=1000",
            "-v",
            f"{self.root}/data:/var/lib/gitea:Z",
            "-v",
            f"{self.root}/etc:/etc/gitea:Z",
            "-p",
            "127.0.0.1::3000",
            *env,
            *self.mount,
            self.image,
        )
        self.url = "http://" + podman("port", self.name, "3000/tcp").splitlines()[0]
        deadline = time.monotonic() + 150
        while True:
            try:
                reply = self.opener.open(self.url + "/api/v1/version", timeout=5)
                version = json.load(reply)["version"]
                assert version.split("+", 1)[0] == self.version, version
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.2)
        for name in ("Ada", "Bo", "Cy"):
            podman(
                "exec",
                self.name,
                self.program,
                "admin",
                "user",
                "create",
                "--username",
                name,
                "--email",
                f"{name}@example.invalid",
                "--password",
                self.password,
                "--must-change-password=false",
                *(["--admin"] if name == "Ada" else []),
            )

    def api(self, path, body=None, *, method=None, who="Ada", content=None):
        headers = {"Authorization": "Basic " + base64.b64encode(f"{who}:{self.password}".encode()).decode()}
        if body is not None:
            if content:
                headers["Content-Type"] = content
            else:
                headers["Content-Type"] = "application/json"
                body = json.dumps(body).encode()
        request = urllib.request.Request(self.url + "/api/v1" + path, body, headers, method=method)
        try:
            with self.opener.open(request, timeout=30) as reply:
                return json.loads(reply.read() or b"null")
        except urllib.error.HTTPError as error:
            raise RuntimeError(f"{request.get_method()} {path}: {error.code}") from None


def picture():
    """An opaque blue square, made here."""
    import struct
    import zlib

    def chunk(name, body):
        return struct.pack(">I", len(body)) + name + body + struct.pack(">I", zlib.crc32(name + body))

    header = struct.pack(">IIBBBBB", 16, 16, 8, 2, 0, 0, 0)
    pixels = (b"\0" + b"\x20\x50\x90" * 16) * 16
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(pixels)) + chunk(b"IEND", b"")


def fill(s):
    api = s.api
    loopback = "127.0.0.1:3000"
    repo = "/repos/Ada/Red.Cell"

    def at(path, *args, **kwargs):
        return api(repo + path, *args, **kwargs)

    def upload(path):
        body = b'--abc\r\nContent-Disposition: form-data; name="attachment"; filename="notes.txt"\r\nContent-Type: text/plain\r\n\r\nhello\r\n--abc--\r\n'
        return at(path + "/assets?name=notes.txt", body, content="multipart/form-data; boundary=abc")

    def git(*args, who="Ada"):
        header = base64.b64encode(f"{who}:{s.password}".encode()).decode()
        env = {
            "PATH": os.environ["PATH"],
            "HOME": str(s.root),
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": "http.extraHeader",
            "GIT_CONFIG_VALUE_0": "Authorization: Basic " + header,
        }
        return subprocess.check_output(["git", "-C", str(s.root), *args], env=env, text=True, timeout=30).strip()

    api(
        "/admin/users/Cy",
        {"login_name": "Cy", "source_id": 0, "restricted": True, "hide_email": True, "visibility": "limited"},
        method="PATCH",
    )
    api(
        "/admin/users",
        {"username": "Di", "email": "di@example.invalid", "password": s.password, "must_change_password": False},
    )
    api("/orgs", {"username": "Vessel", "visibility": "private"})
    team = api("/orgs/Vessel/teams", {"name": "Readers", "permission": "read", "units": ["repo.code", "repo.issues"]})
    api(f"/teams/{team['id']}/members/Bo", method="PUT")
    api("/orgs/Vessel/repos", {"name": "Archive", "private": True})
    api(f"/teams/{team['id']}/repos/Vessel/Archive", method="PUT")
    api("/repos/Vessel/Archive/branch_protections", {
        "branch_name": "main", "rule_name": "main", "enable_push": True,
        "enable_push_whitelist": True, "push_whitelist_teams": ["Readers"],
    })
    api("/repos/Vessel/Archive/tag_protections", {"name_pattern": "release*", "whitelist_teams": ["Readers"]})
    api("/repos/Vessel/Archive", {"archived": True}, method="PATCH")
    api("/user/repos", {"name": "Empty_-test", "private": True})
    api("/user/repos", {"name": "Stamp", "template": True, "object_format_name": "sha256", "auto_init": True})
    api("/user/repos", {"name": "Red.Cell", "private": False, "default_branch": "main"})
    at(
        "",
        {
            "has_wiki": True,
            "has_actions": True,
            "internal_tracker": {"enable_time_tracker": True, "enable_issue_dependencies": True},
        },
        method="PATCH",
    )
    at("/collaborators/Bo", {"permission": "write"}, method="PUT")
    at("/collaborators/Cy", {"permission": "read"}, method="PUT")
    git("init", "-q", "-b", "main")
    git("config", "user.name", "An old contributor")
    git("config", "user.email", "old@example.invalid")
    git("remote", "add", "origin", s.url + "/Ada/Red.Cell.git")
    payload = b"large enough for a test\n" * 800
    oid = hashlib.sha256(payload).hexdigest()
    (s.root / "sample").write_text(
        f"version https://git-lfs.github.com/spec/v1\noid sha256:{oid}\nsize {len(payload)}\n"
    )
    (s.root / ".gitea").mkdir()
    (s.root / ".gitea/ISSUE_TEMPLATE.md").write_text("What happened?\n")
    workflows = s.root / ".gitea/workflows"
    workflows.mkdir()
    (workflows / "daily.yml").write_text(
        "on:\n  schedule:\n    - cron: '0 5 1 * *'\njobs:\n  daily:\n    runs-on: example\n    steps:\n      - run: echo hello\n"
    )
    git("add", "sample", ".gitea")
    git("commit", "-qm", "Start")
    git("push", "-q", "origin", "main")
    url = s.url + "/Ada/Red.Cell.git/info/lfs"

    def lfs(path, data, method="POST"):
        headers = {
            "Authorization": "Basic " + base64.b64encode(f"Ada:{s.password}".encode()).decode(),
            "Content-Type": "application/vnd.git-lfs+json",
            "Accept": "application/vnd.git-lfs+json",
        }
        if isinstance(data, bytes):
            headers["Content-Type"] = "application/octet-stream"
        else:
            data = json.dumps(data).encode()
        return s.opener.open(urllib.request.Request(url + path, data, headers, method=method), timeout=30).read()

    lfs("/objects/batch", {"operation": "upload", "objects": [{"oid": oid, "size": len(payload)}]})
    lfs(f"/objects/{oid}/{len(payload)}", payload, "PUT")
    lfs("/locks", {"path": "sample"})

    def wait_for_branch(name):
        deadline = time.monotonic() + 60
        while not any(b["name"] == name for b in (at("/branches") or [])) or at("")["empty"]:
            if time.monotonic() >= deadline:
                raise TimeoutError(name)
            time.sleep(0.2)

    wait_for_branch("main")
    at("/forks", {}, who="Bo")
    at("/topics", {"topics": ["red", "cells"]}, method="PUT")
    api("/user/starred/Ada/Red.Cell", who="Bo", method="PUT")
    at("/wiki/new", {"title": "Home", "content_base64": "SGVsbG8K", "message": "Welcome"})
    release = at("/releases", {"tag_name": "v1", "target_commitish": "main", "name": "One", "body": "Ready"})
    upload("/releases/" + str(release["id"]))
    at("/releases", {"tag_name": "v2", "draft": True, "prerelease": True, "name": "Preview"})
    label = at("/labels", {"name": "red", "color": "aabbcc"})
    mile = at("/milestones", {"title": "Before June"})
    at("/issues", {"title": "Temporary"})
    at("/issues/1", method="DELETE")
    at("/issues", {"title": "Blood 🩸", "labels": [label["id"]], "milestone": mile["id"], "assignees": ["Bo"]})
    at("/issues", {"title": "Second"})
    at("/issues/2", {"body": "New text", "state": "closed"}, method="PATCH")
    at("/issues/2", {"state": "open"}, method="PATCH")
    comment = at("/issues/2/comments", {"body": "Hello"}, who="Bo")
    at(f"/issues/comments/{comment['id']}", {"body": "Edited"}, who="Bo", method="PATCH")
    at("/issues/2/reactions", {"content": "heart"}, who="Bo")
    upload("/issues/2")
    upload(f"/issues/comments/{comment['id']}")
    at("/issues/3/comments", {"body": "Goodbye"}, who="Di")
    api("/admin/users/Di", method="DELETE")
    at("/issues/2/dependencies", {"owner": "Ada", "repo": "Red.Cell", "index": 3})
    at("/issues/2/times", {"time": 120})
    at("/issues/2/pin", {})
    for i, state in enumerate(("open", "closed", "merged"), 4):
        branch = f"work/{state}"
        git("checkout", "-qb", branch, "main")
        (s.root / state).write_text("First line\nSecond line\n")
        git("add", state)
        git("commit", "-qm", state)
        git("push", "-q", "origin", branch)
        wait_for_branch(branch)
        sha = git("rev-parse", "HEAD")
        pull = at("/pulls", {"base": "main", "head": branch, "title": state})
        assert pull["number"] == i
        at(f"/statuses/{sha}", {"state": "success", "context": "build"})
        at(
            f"/pulls/{i}/reviews",
            {
                "commit_id": sha,
                "event": "APPROVED",
                "body": "Yes",
                "comments": [{"path": state, "new_position": 1, "body": "First"}],
            },
            who="Bo",
        )
        if state == "closed":
            at(f"/pulls/{i}", {"state": "closed"}, method="PATCH")
        if state == "merged":
            at(f"/pulls/{i}/merge", {"Do": "merge"})
    at(
        "/branch_protections",
        {"branch_name": "main", "rule_name": "main", "require_signed_commits": True, "required_approvals": 1,
         "apply_to_admins": True, "block_admin_merge_override": True},
    )
    at("/branch_protections", {
        "branch_name": "release/*", "rule_name": "release/*", "enable_push": True,
        "enable_push_whitelist": True, "push_whitelist_usernames": ["Bo"], "push_whitelist_deploy_keys": True,
        "enable_merge_whitelist": True, "merge_whitelist_usernames": ["Bo"],
        "enable_approvals_whitelist": True, "approvals_whitelist_username": ["Bo"],
        "enable_force_push": True, "enable_force_push_allowlist": True, "force_push_allowlist_usernames": ["Bo"],
        "protected_file_patterns": "keys/**", "enable_status_check": True, "status_check_contexts": ["build/*"],
    })
    git("push", "-q", "origin", "main:refs/heads/release/one", who="Bo")
    at("/tag_protections", {"name_pattern": "v*", "whitelist_usernames": ["Ada"]})
    at(
        "/hooks",
        {
            "type": "gitea",
            "active": False,
            "config": {"url": f"http://{loopback}/unused", "content_type": "json", "secret": secrets.token_hex(16)},
        },
    )
    avatar = {"image": base64.b64encode(picture()).decode()}
    api("/user/avatar", avatar)
    at("/avatar", avatar)
    at("/actions/secrets/BUILD_KEY", {"data": secrets.token_hex(16)}, method="PUT")
    key = str(s.root / "example")
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-C", "test@example.invalid", "-N", "", "-f", key], check=True)
    at("/keys", {"key": Path(key + ".pub").read_text().strip(), "title": "Build", "read_only": True})
    if s.program == "forgejo":
        at(
            "/push_mirrors",
            {"remote_address": f"https://{loopback}/Ada/Empty_-test.git", "interval": "24h", "sync_on_commit": False},
        )
    else:
        api(
            "/repos/migrate",
            {
                "clone_addr": f"http://{loopback}/Ada/Red.Cell.git",
                "repo_name": "Mirror",
                "repo_owner": "Ada",
                "mirror": True,
                "service": "git",
            },
        )


# Keep only made-up facts. Never dump a database or keep the settings of a server.
COLUMNS = {
    "issue": "id repo_id is_pull is_closed poster_id index name content milestone_id deadline_unix created_unix updated_unix closed_unix is_locked original_author",
    "issue_index": "group_id max_index",
    "pull_request": "id issue_id has_merged merge_base merged_commit_id head_repo_id base_repo_id head_branch base_branch merger_id merged_unix allow_maintainer_edit",
    "comment": "id issue_id type poster_id content created_unix updated_unix review_id tree_path line patch commit_sha resolve_doer_id invalidated label_id milestone_id assignee_id dependent_issue_id original_author old_title new_title ref_repo_id ref_issue_id ref_comment_id ref_action",
    "attachment": "id repo_id release_id uuid size issue_id comment_id uploader_id name created_unix download_count",
    "review": "id issue_id commit_id type reviewer_id reviewer_team_id content stale dismissed created_unix updated_unix original_author",
    "label": "id repo_id org_id name exclusive description color created_unix archived_unix",
    "milestone": "id repo_id name content is_closed created_unix updated_unix deadline_unix closed_date_unix",
    "project": "id repo_id title description is_closed",
    "project_board": "id project_id title color sorting created_unix",
    "project_issue": "id issue_id project_id project_board_id sorting",
    "issue_assignees": "id issue_id assignee_id",
    "issue_label": "id issue_id label_id",
    "issue_dependency": "id issue_id dependency_id user_id created_unix",
    "issue_content_history": "id issue_id comment_id poster_id edited_unix content_text is_deleted",
    "tracked_time": "id issue_id user_id time deleted created_unix",
    "reaction": "id issue_id comment_id user_id type created_unix original_author",
    "commit_status": "id repo_id state sha context description creator_id created_unix",
    "version": "id version",
    "user": "id name type visibility is_restricted is_admin is_active prohibit_login created_unix updated_unix full_name description avatar use_custom_avatar",
    "user_redirect": "lower_name redirect_user_id",
    "repo_redirect": "owner_id lower_name redirect_repo_id",
    "repository": "id owner_id name object_format_name is_private is_empty is_archived is_fork is_template is_mirror default_branch description created_unix updated_unix archived_unix fork_id website avatar",
    "lfs_meta_object": "repository_id oid size",
    "release": "id repo_id is_tag is_draft is_prerelease publisher_id tag_name original_author target title sha1 note created_unix",
    "protected_branch": ("id repo_id branch_name can_push enable_whitelist enable_merge_whitelist enable_status_check "
                         "status_check_contexts enable_approvals_whitelist required_approvals block_on_rejected_reviews "
                         "block_on_official_review_requests block_on_outdated_branch dismiss_stale_approvals ignore_stale_approvals "
                         "require_signed_commits protected_file_patterns unprotected_file_patterns created_unix updated_unix "
                         "whitelist_user_i_ds whitelist_team_i_ds whitelist_deploy_keys merge_whitelist_user_i_ds "
                         "merge_whitelist_team_i_ds approvals_whitelist_user_i_ds approvals_whitelist_team_i_ds"),
    "protected_tag": "id repo_id name_pattern allowlist_user_i_ds allowlist_team_i_ds created_unix updated_unix",
    "webhook": "id repo_id owner_id is_system_webhook http_method content_type events type created_unix updated_unix",
    "deploy_key": "id key_id repo_id name mode created_unix",
    "public_key": "id content type",
    "topic": "id name",
    "repo_topic": "repo_id topic_id",
    "mirror": "id repo_id",
    "push_mirror": "id repo_id",
    "issue_user": "id is_read is_mentioned",
    "secret": "name owner_id repo_id",
    "team": "id org_id name description authorize includes_all_repositories",
    "team_repo": "id org_id team_id repo_id",
    "team_unit": "id org_id team_id type access_mode",
    "collaboration": "id repo_id user_id mode",
    "team_user": "id org_id team_id uid",
    "org_user": "id org_id uid",
}
COUNTS = [
    "star",
    "watch",
    "notification",
    "email_address",
    "issue_watch",
    "lfs_lock",
    "action_run",
    "action_schedule",
    "action_variable",
    "package",
    "package_version",
]


def facts(server):
    import sqlite3
    from contextlib import closing

    data = server.root / "data"
    with closing(sqlite3.connect(f"file:{data}/data/gitea.db?mode=ro", uri=True)) as db:
        columns = COLUMNS.copy()
        if server.program == "forgejo":
            columns.update(forgejo_version="id version", forgejo_sem_ver="version", forgejo_migration="id")
            columns["issue"] += " pin_order"
            columns["release"] += " hide_archive_links"
            columns["protected_branch"] += " apply_to_admins"
        else:
            columns["issue"] += " time_estimate"
            columns["protected_branch"] += (
                " priority can_force_push enable_force_push_allowlist force_push_allowlist_user_i_ds"
                " force_push_allowlist_team_i_ds force_push_allowlist_deploy_keys enable_bypass_allowlist"
                " bypass_allowlist_user_i_ds bypass_allowlist_team_i_ds block_admin_merge_override"
            )
            columns["issue_pin"] = "id issue_id repo_id pin_order"
            if db.execute("SELECT version FROM version").fetchone()[0] in (356, 358):
                columns["release"] += " published_unix"
                columns["protected_branch"] += " block_on_codeowner_reviews"
        columns["repo_unit"] = "id repo_id type config " + (
            "default_permissions" if server.program == "forgejo" else "anonymous_access_mode everyone_access_mode"
        )
        def names(cols):
            return ",".join(f'"{c}"' for c in cols.split())

        records = {
            t: db.execute(
                f'SELECT {names(cols)} FROM "{t}" ORDER BY 1,2'
                if " " in cols
                else f'SELECT {cols} FROM "{t}" ORDER BY 1'
            ).fetchall()
            for t, cols in columns.items()
        }
        counts = {t: db.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0] for t in COUNTS}
        assert db.execute('SELECT "index" FROM issue ORDER BY "index"').fetchall() == [(i,) for i in range(2, 7)]
        assert db.execute("SELECT count(*) FROM user").fetchone()[0] == 4
        assert records["secret"] == [("BUILD_KEY", 0, 4)]
        assert len(records["attachment"]) == len(records["pull_request"]) == len(records["review"]) == 3
        assert records["tracked_time"] and records["issue_dependency"] and records["team_repo"]
        assert any(r[3] == "sha256" for r in records["repository"])
        for _, _, _, uuid, size, *_ in records["attachment"]:
            assert (data / "data/attachments" / uuid[0] / uuid[1] / uuid).stat().st_size == size
        for _, oid, size in records["lfs_meta_object"]:
            file = data / "git/lfs" / oid[:2] / oid[2:4] / oid[4:]
            assert file.stat().st_size == size and hashlib.sha256(file.read_bytes()).hexdigest() == oid
        red = data / "git/repositories/ada/red.cell.git"
        assert red.with_name("red.cell.wiki.git").is_dir()
        for i in range(4, 7):
            assert (red / f"refs/pull/{i}/head").is_file()
        return {"columns": columns, "rows": records, "counts": counts}


def layout(server):
    """Only compare names, column order and version markers from our own running instances."""
    import sqlite3
    from contextlib import closing

    server.api("/user/repos", {"name": "Small", "auto_init": True})
    server.api("/repos/Ada/Small/issues", {"title": "An example"})
    with closing(sqlite3.connect(f"file:{server.root}/data/data/gitea.db?mode=ro", uri=True)) as db:
        tables = {
            table: tuple(row[0] for row in db.execute("SELECT name FROM pragma_table_xinfo(?) ORDER BY cid", (table,)))
            for (table,) in db.execute("SELECT name FROM sqlite_schema WHERE type='table' ORDER BY name")
        }
        version = db.execute("SELECT id,version FROM version").fetchall()
        number, ids = [], []
        if server.program == "forgejo":
            number = db.execute("SELECT id,version FROM forgejo_version").fetchall()
            ids = [row[0] for row in db.execute("SELECT id FROM forgejo_migration ORDER BY id COLLATE BINARY")]
        digest = hashlib.sha256("\n".join(ids).encode()).hexdigest() if ids else "-"
        print(len(tables), "tables,", sum(map(len, tables.values())), "columns,", version, number, len(ids), digest)
        return tables, version, number, ids


def main():
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save", action="store_true", help="Refresh the example records")
    parser.add_argument("--binary", type=Path, help="Also run import plan on each live server")
    parser.add_argument("--layouts", type=Path, metavar="DIR", help="Compare layouts using older Forgejo binaries from DIR")
    parser.add_argument("versions", nargs="*")
    args = parser.parse_args()
    if args.layouts and args.save:
        parser.error("Use --save with the full examples only")
    if not args.layouts and any(v not in IMAGES for v in args.versions):
        parser.error("Use --layouts for releases outside the four full examples")
    versions = IMAGES
    groups = {}
    if args.layouts:
        versions = sorted(IMAGES | OTHER_IMAGES | FORGEJO_BINARIES, key=lambda v: list(map(int, v.split("."))))
    for version in args.versions or versions:
        print(version, flush=True)
        with tempfile.TemporaryDirectory(prefix="bs-import-") as root:
            server = Server(Path(root), version, args.layouts)
            try:
                server.start()
                if args.layouts:
                    observed = layout(server)
                    same = next((v for v, previous in groups.items() if observed == previous), None)
                    if same:
                        print("Same layout as", same)
                    else:
                        groups[version] = observed
                else:
                    fill(server)
                    sample = facts(server)
                    print(sample["counts"])
                    if args.save:
                        Path(__file__).with_name(version + ".json").write_text(json.dumps(sample, sort_keys=True) + "\n")
                if args.binary:
                    ini = "data/custom/conf/app.ini" if server.program == "forgejo" else "etc/app.ini"
                    subprocess.run(
                        [
                            args.binary.resolve(),
                            "import",
                            "plan",
                            "--data",
                            server.root / "new",
                            "--work",
                            server.root / "work",
                            "--from",
                            server.root / "data",
                            "--config",
                            server.root / ini,
                        ],
                        check=True,
                        timeout=120,
                    )
            finally:
                podman("rm", "-f", "--ignore", server.name)


if __name__ == "__main__":
    main()
