"""What is measured: three programs, their settings, and the variants of these settings.

Every setting that is not the default of its program has a reason in bench/TASKS.md.
"""

import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOCK = json.loads((ROOT / "bench" / "lock.json").read_text())

FORGEJO, GITEA, OURS = "forgejo", "gitea", "blood-source"

# Settings that both know under the same names. Git asks for a token, so no password is ever hashed.
COMMON = {
    "": {"RUN_MODE": "prod", "RUN_USER": "git", "WORK_PATH": "/state/data", "APP_NAME": "Bench"},
    "server": {"HTTP_ADDR": "127.0.0.1", "HTTP_PORT": "{port}", "ROOT_URL": "http://127.0.0.1:{port}/", "SSH_DOMAIN": "127.0.0.1",
               "SSH_PORT": "{ssh_port}", "SSH_LISTEN_PORT": "{ssh_port}", "START_SSH_SERVER": "false"},
    "database": {"DB_TYPE": "sqlite3", "SQLITE_JOURNAL_MODE": "WAL"},
    "security": {"INSTALL_LOCK": "true"},
    "service": {"DISABLE_REGISTRATION": "true"},
    "cron.update_checker": {"ENABLED": "false"},
}
# Git syncs everything it writes, and checks what a push brings, as Blood Source always does.
DURABLE = {"git.config": {"core.fsync": "all", "core.fsyncMethod": "fsync", "receive.fsckObjects": "true"}}
# What Blood Source has not got yet is switched off, as far as there is a documented setting for it.
LEAN = {
    "repository": {"DISABLED_REPO_UNITS": "repo.issues,repo.ext_issues,repo.pulls,repo.wiki,repo.ext_wiki,repo.projects,repo.packages,repo.actions,repo.releases"},
    "actions": {"ENABLED": "false"},
    "packages": {"ENABLED": "false"},
    "mirror": {"ENABLED": "false"},
    "indexer": {"ISSUE_INDEXER_TYPE": "db"},
    "oauth2": {"ENABLED": "false"},
    "api": {"ENABLE_SWAGGER": "false"},
    "webfinger": {},
    "cron": {"ENABLED": "false"},
}
VARIANTS = {
    OURS: (OURS, []),
    FORGEJO: (FORGEJO, []),
    GITEA: (GITEA, []),
    "forgejo-durable": (FORGEJO, [DURABLE]),
    "gitea-durable": (GITEA, [DURABLE]),
    "forgejo-lean": (FORGEJO, [LEAN]),
    "gitea-lean": (GITEA, [LEAN]),
}
PLAIN = [OURS, FORGEJO, GITEA]


def ini(program, extra, secrets, ports):
    merged = {}
    for part in [COMMON, *extra, secrets]:
        for section, values in part.items():
            merged.setdefault(section, {}).update(values)
    if program == GITEA:
        # Forgejo's default. Gitea's documentation recommends it when writes wait for each other.
        merged["database"]["SQLITE_JOURNAL_MODE"] = "WAL"
    lines = []
    for section, values in merged.items():
        if values:
            lines += ([f"[{section}]"] if section else []) + [f"{key} = {str(value).format(**ports)}" for key, value in values.items()] + [""]
    return "\n".join(lines)


def binary(program, arch):
    if program == OURS:
        return ROOT / "build" / {"amd64": "linux-x64", "arm64": "linux-arm64"}[arch] / "blood-source"
    return ROOT / "build" / "bench" / "bin" / f"{program}-{LOCK[program]['version']}-linux-{arch}"
