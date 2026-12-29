"""Disk-backed comparison of two multisets. Identifiers in the report, never field values."""

from collections import defaultdict
from contextlib import closing, contextmanager
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat


def encode(value):
    return json.dumps(value, separators=(",", ":"), sort_keys=True)


class Audit:
    def __init__(self, stack, tmp, choices):
        if not isinstance(choices, dict) or choices.keys() - {"accounts", "owners", "public", "with_rights", "omit", "skip"}:
            raise Unavailable("unknown choices")
        self.accounts = choices.get("accounts", {})
        self.owners = choices.get("owners", {})
        self.public = choices.get("public")
        self.with_rights = choices.get("with_rights", True)
        omit = choices.get("omit", [])
        skip = choices.get("skip", [])
        if (not isinstance(self.accounts, dict) or not isinstance(omit, list) or not isinstance(skip, list)
                or not isinstance(self.owners, dict) or not isinstance(self.with_rights, bool)
                or (self.public is not None and not isinstance(self.public, list))
                or not all(isinstance(s, str) and s for s in [*self.accounts.values(), *self.owners.values(),
                                                               *(self.public or []), *omit, *skip])
                or len(set(self.accounts.values())) != len(self.accounts)):
            raise Unavailable("invalid choices")
        self.joined = set(self.accounts.values())
        self.omit = set(omit)
        self.skip = set(skip)
        self.tmp = tmp
        self.db = stack.enter_context(closing(sqlite3.connect(tmp / "comparison")))
        self.db.executescript("""
            pragma journal_mode=off;
            pragma synchronous=off;
            pragma temp_store=file;
            create table records(kind, repo, identity, fields, balance integer,
                                  primary key(kind,repo,identity,fields)) without rowid;
            create table roots(repo, oid, primary key(repo,oid)) without rowid;
            create table rule_order(repo, pattern, side, priority, id,
                                    primary key(repo,pattern,side)) without rowid;
        """)
        self.results = {}
        self.features = defaultdict(dict)

    def kind(self, kind, repo=""):
        if repo:
            self.features[repo].setdefault(kind, "same")
        return self.results.setdefault(kind, dict(old=0, new=0, missing=0, extra=0, problems=0,
                                                  examples=[], reasons=[]))

    def record(self, old, kind, repo, key, fields):
        if not old and repo in self.skip:
            self.problem(kind, key, "present despite skip choice", repo)
        self.kind(kind, repo)["old" if old else "new"] += 1
        # The temporary index need not contain bodies, hook URLs or personal details.
        value = {k: hashlib.sha256(encode(v).encode()).hexdigest() for k, v in fields.items()}
        self.db.execute("""insert into records values(?,?,?,?,?)
                           on conflict do update set balance=balance+excluded.balance""",
                        (kind, repo, encode(key), encode(value), 1 if old else -1))

    def problem(self, kind, where, reason, repo=""):
        item = self.kind(kind, repo)
        item["problems"] += 1
        if repo and self.features[repo][kind] != "not compared":
            self.features[repo][kind] = "differs"
        if len(item["examples"]) < 8:
            item["examples"].append([repo, where, reason])

    def unknown(self, kind, reason, repo=""):
        item = self.kind(kind, repo)
        if repo:
            self.features[repo][kind] = "not compared"
        if reason not in item["reasons"] and len(item["reasons"]) < 8:
            item["reasons"].append(reason)

    @contextmanager
    def check(self, kind, side, repo=""):
        try:
            yield
        except (ValueError, KeyError, IndexError, TypeError, OSError, sqlite3.Error, OverflowError,
                AttributeError, RecursionError) as error:
            reason = {
                sqlite3.OperationalError: "SQLite query failed, check layout and temporary space",
                sqlite3.IntegrityError: "duplicate or invalid identity",
                ValueError: "invalid field value",
                KeyError: "missing field or unsupported setting",
                IndexError: "missing column or invalid record",
                TypeError: "missing reference or unexpected field type",
                json.JSONDecodeError: "invalid JSON field",
                OSError: "file or Git command unavailable",
            }.get(type(error), type(error).__name__)
            if isinstance(error, Unavailable):
                reason = error.reason
            where = f"{side.name} {repo}".rstrip()
            self.unknown(kind, f"{where} could not be read ({reason}).", repo)

    def report(self, as_json):
        unexpected_loss = set()
        for kind, repo, key, fields, n in self.db.execute("select * from records where balance != 0"):
            item = self.results[kind]
            item["missing" if n > 0 else "extra"] += abs(n)
            if n > 0 and kind not in self.omit and repo not in self.skip:
                unexpected_loss.add(kind)
            if repo:
                status = self.features[repo][kind]
                if status == "same" or status == "not brought over" and n < 0:
                    self.features[repo][kind] = "not brought over" if n > 0 else "differs"
            if len(item["examples"]) < 8:
                other = self.db.execute("""select fields from records where kind=? and repo=? and identity=?
                                            and balance*? < 0 limit 1""", (kind, repo, key, n)).fetchone()
                if other and n < 0:
                    continue
                reason = "missing" if n > 0 else "unexpected"
                if other:
                    before, after = json.loads(fields), json.loads(other[0])
                    reason = "changed " + ", ".join(sorted(k for k in before.keys() | after.keys()
                                                          if before.get(k) != after.get(k)))
                item["examples"].append([repo, json.loads(key), reason])
        ok = True
        for kind, item in self.results.items():
            if item["reasons"]:
                status = "not compared"
            elif item["extra"] or item["problems"]:
                status = "differs"
            elif item["missing"]:
                status = "not brought over"
            else:
                status = "same"
            item["status"] = status
            item["accepted"] = status == "same" or (status == "not brought over" and kind not in unexpected_loss)
            ok &= item["accepted"]
        verdicts = {}
        for repo, kinds in self.features.items():
            if "not compared" in kinds.values():
                verdicts[repo] = "not compared"
            elif "differs" in kinds.values():
                verdicts[repo] = "differs"
            elif repo in self.skip:
                verdicts[repo] = "left out by choice"
            elif any(v == "not brought over" and k not in self.omit for k, v in kinds.items()):
                verdicts[repo] = "differs"
            else:
                verdicts[repo] = "same"
        if as_json:
            print(json.dumps(dict(ok=ok, kinds=self.results, repositories=self.features, verdicts=verdicts), sort_keys=True))
        else:
            for kind, item in sorted(self.results.items()):
                chosen = " (by choice)" if item["accepted"] and item["missing"] else ""
                print(f"{kind}: {item['status']}{chosen} ({item['old']} old, {item['new']} new,"
                      f" {item['missing']} missing, {item['extra']} unexpected, {item['problems']} problems)")
                if "verified_retention_refs" in item:
                    print(f"  Verified {item['verified_retention_refs']} additional refs against old commits.")
                if "stored_forms_checked" in item:
                    print(f"  Searched for {item['stored_forms_checked']} stored forms.")
                for detail in item["reasons"] + item["examples"]:
                    print("  " + encode(detail))
            for repo, kinds in sorted(self.features.items()):
                print(f"{encode(repo)}: {verdicts[repo]}")
                for status in sorted(set(kinds.values())):
                    print(f"  {status}: " + ", ".join(sorted(k for k, v in kinds.items() if v == status)))
        return 0 if ok else 1


class Unavailable(ValueError):
    """Only our own messages, never text from SQLite, Git or a configuration file."""

    def __init__(self, reason):
        self.reason = reason
        super().__init__(reason)


class Installation:
    def __init__(self, audit, db, root, config=None):
        self.audit, self.db, self.root = audit, db, root
        self.old = config is not None
        self.name = "old" if self.old else "new"
        self.config = config or {}
        self.tables = {r[0] for r in db.execute("select name from sqlite_master where type='table'")}
        self.rows = db.execute

    def one(self, sql, *args):
        row = self.rows(sql, args).fetchone()
        return row[0] if row else None

    def add(self, kind, repo, key, **fields):
        self.audit.record(self.old, kind, repo, key, fields)

    def problem(self, kind, repo, key, reason):
        self.audit.problem(kind, key, reason, repo)

    @lru_cache(1024)
    def person(self, ident):
        if not ident:
            return None
        table = "user" if self.old else "accounts"
        name = self.one(f"select name from {table} where id=?", ident)
        if name is None:
            self.audit.unknown("authors", f"{self.name} has an unresolved account id {ident}.")
            return f"unknown #{ident}"
        return self.audit.accounts.get(name, name) if self.old else name

    @lru_cache(1024)
    def attribution(self, ident):
        """A historical name cannot supply a login, even when the spelling matches."""
        if not ident:
            return None
        if self.old:
            name = self.one("select name from user where id=?", ident)
            if name and name not in self.audit.accounts:
                return ["name", name]
        elif "import_accounts" in self.tables:
            history = self.rows("""select i.name,i.old_id,a.disabled_at,a.deleted_at,a.name_key,a.is_admin
                                   from import_accounts i left join accounts a on a.id=i.history_id
                                   where i.history_id=?""", (ident,)).fetchall()
            if history:
                name, old_id, disabled, deleted, key, admin = history[0]
                if len(history) != 1 or disabled is None or deleted is None or key or admin:
                    self.problem("authors", "", name, "historical identity is ambiguous or can sign in")
                return ["original" if old_id < 0 else "name", name]
        name = self.person(ident)
        if not self.old and name not in self.audit.joined:
            self.problem("authors", "", name, "author joined without an explicit choice")
        return name

    @lru_cache(512)
    def repo(self, ident):
        if not ident:
            return ""
        table = "repository" if self.old else "repositories"
        owner, name = self.rows(f"select owner_id,name from {table} where id=?", (ident,)).fetchone()
        person = self.person(owner)
        if self.old:
            old_name, kind = self.rows("select name,type from user where id=?", (owner,)).fetchone()
            if kind == 0:
                person = self.audit.owners.get(old_name, person)
        return person + "/" + name

    @lru_cache(1024)
    def issue(self, ident):
        sql = 'select repo_id,"index" from issue' if self.old else "select repository_id,number from issues"
        repo, number = self.rows(sql + " where id=?", (ident,)).fetchone()
        return self.repo(repo), number

    def author(self, row, column):
        if self.old and row["original_author"]:
            return ["original", row["original_author"]]
        return self.attribution(row[column])

    def comment(self, ident, table="comment"):
        if not ident:
            return None
        if self.old:
            row = self.rows("select * from comment where id=?", (ident,)).fetchone()
            return [self.issue(row["issue_id"]), self.author(row, "poster_id"),
                    row["created_unix"] * 1000, row["content"]]
        row = self.rows(f"select * from {table} where id=?", (ident,)).fetchone()
        return [self.issue(row["issue_id"]), self.author(row, "actor_id" if table == "timeline" else "author_id"),
                row["created_at"], row["body"]]

    def commit(self, repo, oid):
        if oid:
            self.audit.db.execute("insert or ignore into roots values(?,?)", (repo, oid))
        return oid

    def path(self, *parts):
        path = self.root.joinpath(*parts)
        if ".." in path.parts or self.root not in path.parents or path.resolve() != path:
            raise Unavailable("linked path or outside copy")
        return path


def check_work(s):
    # A fresh serve schedules its own housekeeping even without an import.
    for kind, tables in {
        "work": ["notice_work", "watches", "subscriptions", "stars", "pushes", "repositories where import_hold=0",
                 "runs", "jobs", "webhook_deliveries", "action_schedules", "auto_merges", "runners",
                 "webhooks where is_active", "workflows where is_on",
                 "tasks where subject!='' or kind not in ('cleanup','attachments','large-files','merge.sweep','actions.deadlines')",
                 "schedules where is_on and kind not in ('cleanup','attachments','large-files','merge.sweep','actions.deadlines')"],
        "credentials": ["passwords", "tokens", "sessions", "identities", "ssh_keys",
                        "webhooks where secret is not null or authorization is not null",
                        "action_values where kind='secret' and (sealed is not null or value is not null)"],
        "access": ["action_trust", "invitations", "transfers", "accounts where kind='agent'"],
    }.items():
        s.audit.kind(kind)
        for query in tables:
            count = s.one("select count(*) from " + query)
            if count:
                s.problem(kind, "", query.split()[0], f"{count} unexpected rows")
    for table in s.tables:
        if any(word in table for word in ("mail", "notif", "mirror")) and table != "emails":
            quoted = table.replace('"', '""')
            if s.one(f'select count(*) from "{quoted}"'):
                s.problem("work", "", table, "unexpected rows")


STORED = {
    "user": "passwd", "access_token": "token_hash", "auth_token": "token_hash",
    "forgejo_auth_token": "hashed_validator", "secret": "data", "public_key": "content",
    "gpg_key": "content", "gpg_key_import": "content", "deploy_key": "token_hash",
    "webauthn_credential": "public_key", "webhook": "secret header_authorization_encrypted",
    "push_mirror": "private_key", "mirror": "encrypted_remote_address", "two_factor": "secret scratch_hash",
    "oauth2_application": "client_secret", "oauth2_authorization_code": "code", "session": "key data",
    "external_login_user": "access_token access_token_secret refresh_token", "team_invite": "token",
    "action_runner": "token_hash", "action_runner_token": "token", "action_task": "token_hash",
}


def stored_forms(s):
    for table, names in STORED.items():
        if table not in s.tables:
            continue
        columns = {r[1] for r in s.rows(f"pragma table_info({table})")}
        for column in names.split():
            if column in columns:
                # Disabled repository keys may retain their public material. Compare it per repository.
                where = ""
                if table == "public_key" and "type" in columns:
                    where = " where type!=2 or id not in (select key_id from deploy_key)"
                for value, in s.rows(f'select "{column}" from {table}' + where):
                    if value:
                        raw = value if isinstance(value, bytes) else value.encode()
                        yield raw
                        if table == "public_key" and len(raw.split()) > 1:
                            yield raw.split()[1]
    for section in s.config.values():
        for key, value in section.items():
            if value and any(word in key for word in ("password", "passwd", "secret", "token", "private_key")):
                yield value.strip('"`').encode()
    for base in ("", "data", "gitea"):
        for folder in ("jwt", "actions_id_token", "ssh"):
            directory = s.path(base, folder)
            if directory.is_dir():
                for path in directory.iterdir():
                    if not path.is_symlink() and path.is_file() and path.stat().st_size <= 65536:
                        yield path.read_bytes()


def walk(root):
    with os.scandir(root) as items:
        for entry in items:
            mode = entry.stat(follow_symlinks=False).st_mode
            if stat.S_ISDIR(mode):
                yield from walk(entry.path)
            elif stat.S_ISREG(mode):
                yield Path(entry.path)
            else:
                raise ValueError("link or special file")


def scan_credentials(old, new):
    # Bound memory even on a server with many keys. Overlap chunks for cross-boundary matches.
    from itertools import islice
    values = stored_forms(old)
    item = old.audit.kind("credentials")
    item["stored_forms_checked"] = 0
    while batch := set(islice(values, 128)):
        if not all(batch):
            old.audit.unknown("credentials", "Empty stored representation.")
            batch.discard(b"")
        if not batch:
            continue
        item["stored_forms_checked"] += len(batch)
        overlap = max(map(len, batch)) - 1
        for path in walk(new.root):
            with path.open("rb") as stream:
                tail = b""
                while chunk := stream.read(1024 * 1024):
                    block = tail + chunk
                    if any(value in block for value in batch):
                        new.problem("credentials", "", str(path.relative_to(new.root)), "old stored value found")
                        break
                    tail = block[-overlap:] if overlap else b""
