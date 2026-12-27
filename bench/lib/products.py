"""What is measured: three programs, their settings, and the variants of these settings.

Every setting that is not the default of its program has a reason in bench/TASKS.md.
"""

import json
import re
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
    # Only so that the maintenance of git/git is not cut off after 60 seconds.
    "cron.git_gc_repos": {"TIMEOUT": "15m"},
    "git.timeout": {"GC": "900"},
}
# Git syncs everything it writes, as Blood Source always does. That Git checks what a push brings
# (transfer.fsckObjects) is already the default of both.
DURABLE = {"git.config": {"core.fsync": "all", "core.fsyncMethod": "fsync"}}
# What Blood Source has not got yet is switched off, as far as there is a documented setting for it.
LEAN = {
    "repository": {"DISABLED_REPO_UNITS": "repo.issues,repo.ext_issues,repo.pulls,repo.wiki,repo.ext_wiki,repo.projects,repo.packages,repo.actions,repo.releases"},
    "actions": {"ENABLED": "false"},
    "packages": {"ENABLED": "false"},
    "mirror": {"ENABLED": "false"},
    "indexer": {"ISSUE_INDEXER_TYPE": "db"},
    "oauth2": {"ENABLED": "false"},
    "api": {"ENABLE_SWAGGER": "false"},
    "cron.update_mirrors": {"ENABLED": "false"},
    "cron.cleanup_packages": {"ENABLED": "false"},
    "cron.cleanup_actions": {"ENABLED": "false"},
}
# Blood Source keeps finished answers in memory. Without that, every page view is work.
NO_CACHE = f"{OURS}-nocache"
VARIANTS = {
    OURS: (OURS, []),
    NO_CACHE: (OURS, []),
    FORGEJO: (FORGEJO, []),
    GITEA: (GITEA, []),
    "forgejo-durable": (FORGEJO, [DURABLE]),
    "gitea-durable": (GITEA, [DURABLE]),
    # Not a setting that anybody should use: it only shows what their Git hooks cost. See parts.remove_hooks.
    "forgejo-nohooks": (FORGEJO, []),
    "gitea-nohooks": (GITEA, []),
    "forgejo-lean": (FORGEJO, [LEAN]),
    "gitea-lean": (GITEA, [LEAN]),
}
PLAIN = [OURS, FORGEJO, GITEA]


def plain_of(variant):
    """The variant with default settings whose data this one uses."""
    return re.sub("-(durable|lean|nocache|nohooks)$", "", variant)


def ini(extra, secrets, ports):
    merged = {}
    for part in [COMMON, *extra, secrets]:
        for section, values in part.items():
            merged.setdefault(section, {}).update(values)
    lines = []
    for section, values in merged.items():
        if values:
            lines += ([f"[{section}]"] if section else []) + [f"{key} = {str(value).format(**ports)}" for key, value in values.items()] + [""]
    return "\n".join(lines)


def binary(program, arch):
    if program == OURS:
        return ROOT / "build" / {"amd64": "linux-x64", "arm64": "linux-arm64"}[arch] / "blood-source"
    return ROOT / "build" / "bench" / "bin" / f"{program}-{LOCK[program]['version']}-linux-{arch}"
