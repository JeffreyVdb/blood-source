"""Names, issue numbers and other stable identities replace database-local row ids."""

import json


def pair(s, kind, before, after):
    s.audit.kind(kind)
    with s.audit.check(kind, s):
        yield from s.rows(before if s.old else after)


def millis(seconds):
    return seconds * 1000 if seconds and seconds != 253402214400 else None


def people(s):
    for r in pair(s, "accounts", "select * from user",
                  "select * from accounts where deleted_at is null and not (id=-2 and name='actions' and is_admin=0)"):
        name = s.person(r["id"])
        if s.old:
            kind = {0: "person", 1: "organisation"}.get(r["type"])
            if not kind:
                s.audit.unknown("accounts", f"Unknown account type {r['type']}.")
            private = int(bool(r["visibility"]))
            disabled = int(not r["is_active"] or r["prohibit_login"])
            if r["is_restricted"]:
                s.audit.unknown("access", "Restricted account rights cannot be inferred here.")
            if r["keep_email_private"]:
                s.add("private email settings", "", name)
        else:
            kind, private, disabled = r["kind"], r["is_private"], int(r["disabled_at"] is not None)
            if kind == "person" and name not in s.audit.joined and name not in s.audit.owners.values():
                s.problem("authors", "", name, "no explicit account choice")
            if r["name_key"] != name.lower():
                s.problem("access", "", name, "account lookup name")
        s.add("organisations" if kind == "organisation" else "accounts", "", name, account_type=kind,
              profile=[r[k] or "" for k in ("full_name", "description", "website", "location")],
              created=millis(r["created_unix"]) if s.old else r["created_at"],
              updated=millis(r["updated_unix"]) if s.old else r["updated_at"])
        s.add("access", "", name, administrator=r["is_admin"], private=private, disabled=disabled)
    for uid, email, primary, verified in pair(s, "emails",
            "select uid,email,is_primary,is_activated from email_address",
            "select account_id,address,is_primary,verified_at is not null from emails"):
        s.add("emails", "", s.person(uid), email=email, primary=primary, verified=verified)
    for org, uid, public, role in pair(s, "members",
            """select org_id,uid,is_public,case when exists (
               select 1 from team_user tu join team t on t.id=tu.team_id
               where t.org_id=o.org_id and tu.uid=o.uid and t.authorize=4) then 'owner' else 'member' end
               from org_user o""", "select organisation_id,account_id,is_public,role from organisation_members"):
        s.add("members", "", [s.person(org), s.person(uid)], public=public, role=role)
        if not s.old and not s.audit.with_rights and s.audit.owners.get(s.person(org)) != s.person(uid):
            s.problem("access", "", [s.person(org), s.person(uid)], "membership outside choices")
    for r in pair(s, "teams", "select * from team where authorize!=4", "select * from teams"):
        if s.old:
            org = r["org_id"]
            units = dict(s.rows("select type,access_mode from team_unit where team_id=?", (r["id"],)))
            rights = [units.get(i, 0) for i in (1, 2, 3, 4, 5, 8, 9, 10)]
            if r["can_create_org_repo"] or r["authorize"] > 2:
                s.add("team administration", "", [s.person(org), r["name"]])
            all_repos = r["includes_all_repositories"]
        else:
            org = r["organisation_id"]
            rights = [r[k] for k in "code issues merges releases wiki projects packages actions".split()]
            all_repos = r["all_repositories"]
        s.add("teams", "", [s.person(org), r["name"]], description=r["description"] or "",
              rights=rights, all_repositories=all_repos)
    for org, name, uid in pair(s, "team members",
            "select t.org_id,t.name,m.uid from team_user m join team t on t.id=m.team_id where t.authorize!=4",
            "select t.organisation_id,t.name,m.account_id from team_members m join teams t on t.id=m.team_id"):
        s.add("team members", "", [s.person(org), name, s.person(uid)])
        if not s.old and not s.audit.with_rights:
            s.problem("access", "", [s.person(org), name, s.person(uid)], "team membership outside choices")
    for org, name, rid in pair(s, "team repositories",
            "select t.org_id,t.name,m.repo_id from team_repo m join team t on t.id=m.team_id where t.authorize!=4",
            "select t.organisation_id,t.name,m.repository_id from team_repositories m join teams t on t.id=m.team_id"):
        s.add("team repositories", s.repo(rid), [s.person(org), name])
    for rid, uid, mode in pair(s, "collaborators", "select repo_id,user_id,mode from collaboration",
                               "select repository_id,account_id,permission from collaborators"):
        s.add("collaborators", s.repo(rid), s.person(uid), permission={1: "read", 2: "write", 3: "admin"}.get(mode, mode))
        if not s.old and not s.audit.with_rights:
            s.problem("access", s.repo(rid), s.person(uid), "collaborator outside choices")


def flag(s, section, key, default=False):
    value = s.config.get(section, {}).get(key, str(default)).lower().strip()
    if value not in ("true", "false", "yes", "no", "1", "0", "on", "off"):
        s.audit.unknown("visibility", f"Unknown app.ini setting {section}.{key}.")
    return value not in ("false", "no", "0", "off")


UNITS = {2: "has_issues", 3: "has_merge_requests", 4: "has_releases", 5: "has_wiki", 8: "has_board"}
OPTIONS = {
    "EnableTimetracker": "tracks_time", "AllowOnlyContributorsToTrackTime": "only_writers_track",
    "EnableDependencies": "has_dependencies", "IgnoreWhitespaceConflicts": "ignore_blanks",
    "AllowMerge": "allow_merge", "AllowRebase": "allow_rebase", "AllowRebaseMerge": "allow_rebase_merge",
    "AllowSquash": "allow_squash", "AllowFastForwardOnly": "allow_fast_forward",
    "AllowManualMerge": "allow_by_hand", "AutodetectManualMerge": "find_merged_by_hand",
    "AllowRebaseUpdate": "allow_update_rebase", "DefaultDeleteBranchAfterMerge": "delete_branch",
    "DefaultMergeStyle": "default_method", "DefaultUpdateStyle": "default_update",
    "DefaultAllowMaintainerEdit": "maintainers_may_edit", "AllowEdit": "wiki_is_open",
    "ExternalWikiURL": "wiki_address",
}


def old_settings(s, rid, repo):
    units = {r["type"]: dict(r) for r in s.rows("select * from repo_unit where repo_id=?", (rid,))}
    values = {field: int(unit in units) for unit, field in UNITS.items()}
    values.update(wiki_address=None, wiki_is_open=0)
    if 10 in units:
        s.audit.kind("Actions", repo)
    if 1 not in units:
        s.audit.unknown("access", "No code unit.", repo)
    limited = restricted_board = False
    for unit, row in units.items():
        if unit not in range(1, 11):
            s.audit.unknown("settings", f"Unknown unit {unit}.", repo)
        if any(row.get(k) for k in ("default_permissions", "anonymous_access_mode", "everyone_access_mode")):
            if unit == 8:
                # The destination has no separate board visibility policy. It must stay off.
                restricted_board = True
                s.add("board permissions", repo, "custom")
            else:
                limited = True
                s.audit.unknown("access", "Non-default per-unit visibility.", repo)
        config = json.loads(row["config"] or "{}")
        if unit == 7:
            s.add("trackers", repo, "external", url=config.get("ExternalTrackerURL"),
                  format=config.get("ExternalTrackerFormat"), style=config.get("ExternalTrackerStyle"),
                  pattern=config.get("ExternalTrackerRegexpPattern", ""))
            continue
        for key, value in config.items():
            if key in OPTIONS:
                values[OPTIONS[key]] = int(value) if isinstance(value, bool) else value
            elif (key, value) not in (("ProjectsMode", "all"), ("DefaultTargetBranch", ""), ("AllowMergeUpdate", True)):
                s.audit.unknown("settings", f"Unmapped unit {unit} setting {key}.", repo)
    if 6 in units:
        values["has_wiki"] = 1
    return values, limited, restricted_board


def new_settings(s, rid):
    row = s.rows("select * from repository_settings where repository_id=?", (rid,)).fetchone()
    if row:
        return {key: row[key] for key in row.keys() if key != "repository_id"}
    # No row means the defaults of bs.settings.Kept. Read only literal defaults from the schema.
    literals = {None: None, "0": 0, "1": 1, "'merge'": "merge"}
    return {col["name"]: literals[col["dflt_value"]] for col in s.rows("pragma table_info(repository_settings)")
            if col["name"] != "repository_id"}


def repositories(s):
    login = flag(s, "service", "require_signin_view")
    for r in pair(s, "repositories", "select * from repository",
                  "select * from repositories where wiki_of is null and deleted_at is null"):
        rid = r["id"]
        repo = s.repo(rid)
        options, limited, restricted_board = None, False, False
        with s.audit.check("settings", s, repo):
            if s.old:
                options, limited, restricted_board = old_settings(s, rid, repo)
            else:
                options = new_settings(s, rid)
        with s.audit.check("repositories", s, repo):
            if s.old:
                limited |= bool(s.one("select visibility from user where id=?", r["owner_id"]))
                private = int(login or limited or r["is_private"])
                if s.audit.public is not None and repo not in s.audit.public:
                    private = 1
                created, updated = millis(r["created_unix"]), millis(r["updated_unix"])
                archived, template = r["is_archived"], r["is_template"]
                archive_date = millis(r["archived_unix"])
                fork, fmt = r["fork_id"], r["object_format_name"] or "sha1"
                lfs = int(flag(s, "server", "lfs_start_server"))
                if r["is_mirror"]:
                    s.audit.kind("mirrors", repo)
                # An earlier migration's address can contain credentials. Never print it.
                if dict(r).get("original_url") or dict(r).get("original_service_type"):
                    s.add("repository origins", repo, "earlier migration")
                if r["template_id"] or r["close_issues_via_commit_in_any_branch"] or r["trust_model"]:
                    s.add("additional repository settings", repo, "origin or policy")
            else:
                private, lfs = r["is_private"], r["has_lfs"]
                if r["has_actions"]:
                    s.problem("Actions", repo, "Actions", "enabled")
                    s.problem("work", repo, "Actions", "enabled")
                created, updated = r["created_at"], r["updated_at"]
                archive_date, template = r["archived_at"], r["is_template"]
                archived = int(archive_date is not None)
                fork, fmt = r["fork_of"], r["object_format"]
                if r["name_key"] != r["name"].lower():
                    s.problem("access", repo, "lookup", "repository lookup name")
            s.add("visibility", repo, "private", private=private)
            s.add("repositories", repo, repo, description=r["description"] or "", website=r["website"] or "",
                  branch=r["default_branch"], created=created, updated=updated, archived=archived,
                  archived_at=archive_date, template=template, fork=s.repo(fork), format=fmt)
            if options is None:
                continue
            s.add("board access", repo, "enabled", enabled=0 if restricted_board else options["has_board"])
            # Switches that have no meaning when the corresponding unit is off.
            for key in tuple(options):
                if not options["has_merge_requests"] and key.startswith(("allow_", "default_", "find_merged_", "delete_branch",
                                                                         "maintainers_may_edit", "ignore_blanks")):
                    options.pop(key)
                if not options["has_issues"] and key in ("tracks_time", "only_writers_track", "has_dependencies"):
                    options.pop(key)
            s.add("settings", repo, "units", lfs=lfs, **options)
    if not s.old:
        # Only the name for logs is shortened. The lookup key has the full parent name.
        for parent, in s.rows("""select w.wiki_of from repositories w join repositories r on r.id=w.wiki_of
                where w.deleted_at is null and (w.owner_id!=r.owner_id or w.name!=substr(r.name,1,95)||'.wiki'
                    or w.name_key!=r.name_key||'.wiki')"""):
            s.problem("access", s.repo(parent), "wiki", "wiki name, lookup key or owner differs from parent")
    for rid, last in pair(s, "next number",
            "select r.id,coalesce(i.max_index,0) from repository r left join issue_index i on i.group_id=r.id",
            """select r.id,coalesce(i.last,0) from repositories r left join issue_numbers i on i.repository_id=r.id
               where wiki_of is null and deleted_at is null"""):
        s.add("next number", s.repo(rid), "issues and merge requests", next=last + 1)
    for rid, name in pair(s, "topics", "select repo_id,name from repo_topic join topic on topic.id=topic_id",
                          "select repository_id,topic from repository_topics"):
        s.add("topics", s.repo(rid), name)
    for r in pair(s, "releases", "select * from release where not is_tag", "select * from releases where deleted_at is null"):
        repo = s.repo(r["repo_id" if s.old else "repository_id"])
        s.add("releases", repo, r["tag_name" if s.old else "tag"], title=r["title"], target=r["target"],
              body=r["note" if s.old else "body"], draft=r["is_draft"], prerelease=r["is_prerelease"],
              author=s.author(r, "publisher_id" if s.old else "author_id"),
              created=millis(r["created_unix"]) if s.old else r["created_at"],
              archives=dict(r).get("hide_archive_links", 0) if s.old else r["hides_archives"],
              commit=r["sha1" if s.old else "tag_target"] or None)


def discussions(s):
    if s.old and "issue_user" in s.tables:
        for issue, uid, read, mentioned in s.rows("select issue_id,uid,is_read,is_mentioned from issue_user"):
            if read:
                s.add("read markers", *s.issue(issue), person=s.attribution(uid))
            if mentioned:
                s.add("mentions", *s.issue(issue), person=s.attribution(uid))
    for r in pair(s, "issues", "select * from issue", "select * from issues where deleted_at is null"):
        repo, number = s.repo(r["repo_id" if s.old else "repository_id"]), r["index" if s.old else "number"]
        if s.old:
            pin = (s.one("select pin_order from issue_pin where issue_id=?", r["id"])
                   if "issue_pin" in s.tables else r["pin_order"])
            milestone = s.one("select name from milestone where id=?", r["milestone_id"])
            dates = [millis(r[k]) for k in ("created_unix", "updated_unix", "closed_unix", "deadline_unix")]
            closed, locked, merge = r["is_closed"], r["is_locked"], r["is_pull"]
        else:
            pin = r["pinned"]
            milestone = s.one("select title from milestones where id=?", r["milestone_id"])
            dates = [r[k] for k in ("created_at", "updated_at", "closed_at", "due_at")]
            closed, locked, merge = int(bool(r["closed_at"])), int(bool(r["locked_at"])), r["is_merge"]
        author = s.author(r, "poster_id" if s.old else "author_id")
        s.add("issues", repo, number, title=r["name" if s.old else "title"], body=r["content" if s.old else "body"],
              author=author, merge=merge, milestone=milestone, dates=dates, closed=closed, locked=locked, pin=pin or 0,
              estimate=dict(r).get("time_estimate", 0) if s.old else r["estimate"])
    for r in pair(s, "labels", "select * from label", "select * from labels"):
        s.add("labels", s.repo(r["repo_id" if s.old else "repository_id"]),
              [s.person(r["org_id" if s.old else "account_id"]), r["name"]], description=r["description"] or "",
              color=r["color"].lstrip("#").lower(), exclusive=r["exclusive" if s.old else "is_exclusive"],
              created=millis(r["created_unix"]) if s.old else r["created_at"],
              archived=millis(r["archived_unix"]) if s.old else r["archived_at"])
    for r in pair(s, "milestones", "select * from milestone", "select * from milestones"):
        dates = ([millis(r[k]) for k in ("created_unix", "updated_unix", "deadline_unix", "closed_date_unix")]
                 if s.old else [r[k] for k in ("created_at", "updated_at", "due_at", "closed_at")])
        s.add("milestones", s.repo(r["repo_id" if s.old else "repository_id"]), r["name" if s.old else "title"],
              body=r["content" if s.old else "description"], dates=dates,
              closed=r["is_closed"] if s.old else int(bool(r["closed_at"])))
    for issue, name, org in pair(s, "issue labels",
            "select issue_id,name,org_id from issue_label join label on label.id=label_id",
            "select issue_id,name,account_id from issue_labels join labels on labels.id=label_id"):
        s.add("issue labels", *s.issue(issue), label=name, org=s.person(org))
    for issue, uid in pair(s, "assignees", "select issue_id,assignee_id from issue_assignees",
                           "select issue_id,account_id from issue_assignees"):
        s.add("assignees", *s.issue(issue), assigned=s.attribution(uid))
    for issue, other, uid, date in pair(s, "dependencies",
            "select issue_id,dependency_id,user_id,created_unix*1000 from issue_dependency",
            "select issue_id,blocker_id,created_by,created_at from issue_dependencies"):
        s.add("dependencies", *s.issue(issue), blocker=s.issue(other), by=s.attribution(uid), created=date)
    for issue, uid, date, seconds in pair(s, "times",
            "select issue_id,user_id,created_unix*1000,time from tracked_time where not deleted",
            "select issue_id,account_id,spent_at,seconds from spent_times"):
        s.add("times", *s.issue(issue), person=s.attribution(uid), spent=date, seconds=seconds)
    for issue, uid, date in pair(s, "stopwatches", "select issue_id,user_id,created_unix*1000 from stopwatch",
                                 "select issue_id,account_id,started_at from stopwatches"):
        s.add("stopwatches", *s.issue(issue), person=s.attribution(uid), started=date)
    for r in pair(s, "reactions", "select * from reaction", "select * from reactions"):
        if s.old:
            comment = s.comment(r["comment_id"])
        else:
            comment = s.comment(r["timeline_id"], "timeline") or s.comment(r["line_id"], "line_comments")
        s.add("reactions", *s.issue(r["issue_id"]), text=comment, reaction=r["type" if s.old else "content"],
              author=s.author(r, "user_id" if s.old else "account_id"),
              created=millis(r["created_unix"]) if s.old else r["created_at"])
    for operation in (merges, comments, board, statuses):
        with s.audit.check(operation.__name__, s):
            operation(s)


def statuses(s):
    for row in pair(s, "commit statuses", "select * from commit_status", "select * from commit_statuses"):
        repo = s.repo(row["repo_id" if s.old else "repository_id"])
        oid = s.commit(repo, row["sha" if s.old else "commit_id"])
        s.add("commit statuses", repo, [oid, row["context"]], state=row["state"],
              description=row["description"] or "", target=row["target_url"] or "",
              creator=s.attribution(row["creator_id"]),
              created=millis(row["created_unix"]) if s.old else row["created_at"])
        if not s.old and not dict(row).get("historical"):
            s.problem("work", repo, oid, "commit status can count for a new check")


def merges(s):
    for r in pair(s, "merge requests", "select * from pull_request", "select * from merge_requests"):
        repo, number = s.issue(r["issue_id"])
        merged = r["has_merged"] if s.old else bool(r["merged_at"])
        if s.old:
            title = s.one("select name from issue where id=?", r["issue_id"])
            draft = int(title.lower().startswith(("wip:", "[wip]", "draft:", "[draft]")))
        else:
            draft = r["is_draft"]
        s.add("merge requests", repo, number, base=r["base_branch"], head=r["head_branch"], draft=draft,
              source=s.repo(r["head_repo_id" if s.old else "head_repository_id"]),
              base_commit=s.commit(repo, r["merge_base"]), edit=r["allow_maintainer_edit" if s.old else "maintainers_may_edit"],
              merged=(millis(r["merged_unix"]) if s.old else r["merged_at"]) if merged else None,
              by=s.attribution(r["merger_id" if s.old else "merged_by"]),
              commit=s.commit(repo, r["merged_commit_id" if s.old else "merge_commit"] or None))
        if not s.old:
            s.commit(repo, r["head_commit"])
    for r in pair(s, "reviews", "select * from review", "select * from reviews"):
        repo, number = s.issue(r["issue_id"])
        if s.old:
            state = {0: "pending", 1: "approve", 2: "comment", 3: "changes", 4: "request"}.get(r["type"])
            if not state or r["reviewer_team_id"]:
                s.audit.unknown("reviews", "Unknown review type or team request.", repo)
            if state == "request":
                s.add("review requests", repo, number, reviewer=s.attribution(r["reviewer_id"]))
                continue
        else:
            state = r["state"]
            if state == "approve" and not dict(r).get("historical"):
                s.problem("work", repo, number, "approval can count for a new rule")
        s.add("reviews", repo, number, author=s.author(r, "reviewer_id" if s.old else "author_id"),
              commit=s.commit(repo, r["commit_id"]), body=r["content" if s.old else "body"], state=state,
              stale=r["stale" if s.old else "is_stale"], dismissed=r["dismissed"] if s.old else int(bool(r["dismissed_at"])),
              created=millis(r["created_unix"]) if s.old else r["created_at"],
              updated=millis(r["updated_unix"]) if s.old else r["updated_at"])
    if not s.old:
        for issue, uid in s.rows("select issue_id,account_id from review_requests"):
            s.add("review requests", *s.issue(issue), reviewer=s.attribution(uid))
    for r in pair(s, "line comments", "select * from comment where type=21",
                  "select * from line_comments where deleted_at is null"):
        repo, number = s.issue(r["issue_id"])
        if s.old:
            last = abs(r["line"])
            first, side = last - (dict(r).get("extra_lines_count") or 0), "old" if r["line"] < 0 else "new"
            reviewer = s.one("select reviewer_id from review where id=?", r["review_id"])
        else:
            last, first, side = r["last_line"], r["first_line"], r["side"]
            reviewer = s.one("select author_id from reviews where id=?", r["review_id"])
        s.add("line comments", repo, number, author=s.author(r, "poster_id" if s.old else "author_id"),
              reviewer=s.attribution(reviewer), body=r["content" if s.old else "body"], path=r["tree_path" if s.old else "path"],
              commit=s.commit(repo, r["commit_sha" if s.old else "head_commit"]), side=side, lines=[first, last],
              patch=r["patch" if s.old else "hunk"], resolved=s.attribution(r["resolve_doer_id" if s.old else "resolved_by"]),
              created=millis(r["created_unix"]) if s.old else r["created_at"],
              updated=millis(r["updated_unix"]) if s.old else r["updated_at"])
        if not s.old:
            s.commit(repo, r["base_commit"])


def old_event(s, r, repo):
    kind = r["type"]
    if kind in (1, 2):
        return ("reopened" if kind == 1 else "closed"), None
    if kind in (30, 31):
        metadata = json.loads(dict(r).get("comment_meta_data") or "{}")
        return ("project" if kind == 30 else "column"), [r["project_id"], metadata]
    if kind == 7:
        return ("labelled" if r["content"] == "1" else "unlabelled"), s.one(
            "select name from label where id=?", r["label_id"])
    if kind == 8:
        return "milestone", [s.one("select name from milestone where id=?", r[k])
                             for k in ("old_milestone_id", "milestone_id")]
    if kind == 9:
        return ("unassigned" if r["removed_assignee"] else "assigned"), s.attribution(r["assignee_id"])
    if kind == 10:
        return "renamed", [r["old_title"], r["new_title"]]
    if kind == 14:
        return "time-added", int(r["content"].split("|")[-1])
    if kind in (19, 20):
        other = r["dependent_issue_id"]
        direct = s.one("select id from issue_dependency where issue_id=? and dependency_id=?", r["issue_id"], other)
        if not direct and not s.one("select id from issue_dependency where issue_id=? and dependency_id=?", other, r["issue_id"]):
            s.audit.unknown("events", "Cannot infer the direction of a removed dependency.", repo)
        return ("dependency" if direct else "blocks") + ("-added" if kind == 19 else "-removed"), s.issue(other)
    if kind == 22:
        return "review", s.one("select content from review where id=?", r["review_id"])
    if kind == 29:
        detail = json.loads(r["content"])
        for commit in detail["commit_ids"]:
            s.commit(repo, commit)
        return "pushed", [detail["commit_ids"][-1], bool(detail["is_force_push"])]
    s.audit.unknown("events", f"Unmapped comment type {kind}.", repo)
    return kind, None


def new_event(s, r, repo):
    kind, d = r["kind"], json.loads(r["detail"])
    if kind in ("assigned", "unassigned"):
        return kind, s.attribution(d["account"])
    if kind in ("labelled", "unlabelled"):
        return kind, d["name"]
    if kind == "milestone":
        return kind, [d.get("from_title") or None, d.get("to_title", d.get("title")) or None]
    if kind == "renamed":
        return kind, [d["from"], d["to"]]
    if kind == "dependency":
        issue, other = r["issue_id"], d["issue"]
        if s.one("select 1 from issue_dependencies where issue_id=? and blocker_id=?", issue, other):
            kind = "dependency-added"
        elif s.one("select 1 from issue_dependencies where issue_id=? and blocker_id=?", other, issue):
            kind = "blocks-added"
        return kind, s.issue(other)
    if kind.startswith(("blocks-", "dependency-")):
        return kind, s.issue(d["issue"])
    if kind == "time-added":
        return kind, d["seconds"]
    if kind == "review":
        return kind, s.one("select body from reviews where id=?", d["review"])
    if kind == "pushed":
        return kind, [s.commit(repo, d["new"]), bool(d["forced"])]
    return kind, None


def reference_entry(s, ident):
    # A review and its line comments share one timeline entry here.
    if not ident:
        return None
    if s.old:
        row = s.rows("""select r.* from review r join comment c on c.review_id=r.id and c.issue_id=r.issue_id
                        where c.id=? and c.type in (21,22)""", (ident,)).fetchone()
        if row:
            return ["review", s.issue(row["issue_id"]), s.author(row, "reviewer_id"), millis(row["created_unix"]), row["content"]]
        return s.comment(ident)
    row = s.rows("select * from reviews where timeline_id=?", (ident,)).fetchone()
    if row:
        return ["review", s.issue(row["issue_id"]), s.author(row, "author_id"), row["created_at"], row["body"]]
    return s.comment(ident, "timeline")


def comments(s):
    s.audit.kind("events")
    for r in pair(s, "comments", "select * from comment where type!=21",
                  "select * from timeline where deleted_at is null"):
        repo, number = s.issue(r["issue_id"])
        author = s.author(r, "poster_id" if s.old else "actor_id")
        created = millis(r["created_unix"]) if s.old else r["created_at"]
        updated = millis(r["updated_unix"]) if s.old else r["updated_at"]
        if s.old and r["type"] in (3, 5, 6):
            s.add("issue references", repo, number, source=s.issue(r["ref_issue_id"]),
                  repository=s.repo(r["ref_repo_id"]),
                  comment=reference_entry(s, r["ref_comment_id"]), closes=r["ref_action"] == 1, actor=author, created=created)
        elif (r["type"] == 0 if s.old else r["kind"] == "comment"):
            s.add("comments", repo, number, author=author, created=created, updated=updated,
                  body=r["content" if s.old else "body"])
        else:
            with s.audit.check("events", s, repo):
                kind, detail = (old_event if s.old else new_event)(s, r, repo)
                if kind in ("pushed", "imported-push"):
                    if detail is not None:
                        s.add("push details", repo, number, created=created, detail=detail)
                    kind, detail = "pushed", None
                s.add("events", repo, [number, kind], author=author, created=created, updated=updated, detail=detail)
    if not s.old:
        for r in s.rows("select * from issue_references"):
            source = s.issue(r["from_issue_id"]) if r["from_issue_id"] else r["commit_id"]
            if not dict(r).get("historical"):
                repo, number = s.issue(r["target_id"])
                s.problem("work", repo, number, "imported issue reference is active")
            s.add("issue references", *s.issue(r["target_id"]), source=source,
                  repository=s.repo(r["from_repository_id"]),
                  comment=reference_entry(s, r["from_timeline_id"]), closes=bool(r["closes"]),
                  actor=s.attribution(r["actor_id"]), created=r["created_at"])
    # The old history records the text after each edit. Blood Source saves the previous text.
    for issue, text, author, date, comment, line in pair(s, "revisions",
            """select issue_id,prior,poster_id,edited_unix*1000,comment_id,null from (
                select *,lag(content_text) over (partition by issue_id,comment_id order by id) prior
                from issue_content_history where not is_deleted) where not is_first_created""",
            "select issue_id,body,edited_by,edited_at,timeline_id,line_id from revisions"):
        target = s.comment(line, "line_comments") if line else s.comment(comment, "timeline")
        s.add("revisions", *s.issue(issue), text=text, editor=s.attribution(author), edited=date, comment=target)


def board(s):
    for rid, name, color, position in pair(s, "board",
            """select p.repo_id,b.title,b.color,row_number() over(partition by p.repo_id order by b.sorting,b.id)
               from project_board b join project p on p.id=b.project_id""",
            """select repository_id,name,color,row_number() over(partition by repository_id order by place,id)
               from board_columns"""):
        s.add("board", s.repo(rid), name, color=(color or "").lstrip("#").lower(), position=position)
    for issue, column, order in pair(s, "cards",
            """select issue_id,b.title,row_number() over(partition by b.id order by i.sorting,i.id)
               from project_issue i left join project_board b on b.id=i.project_board_id""",
            """select issue_id,b.name,row_number() over(partition by b.id order by i.place,i.issue_id)
               from board_cards i left join board_columns b on b.id=i.column_id"""):
        s.add("cards", *s.issue(issue), column=column, position=order)


BRANCH = {
    "required_approvals": "approvals", "dismiss_stale_approvals": "dismiss_stale",
    "ignore_stale_approvals": "ignore_stale", "block_on_rejected_reviews": "block_on_changes",
    "block_on_official_review_requests": "block_on_requests", "block_on_outdated_branch": "block_on_outdated",
    "enable_status_check": "needs_checks", "protected_file_patterns": "protected_files",
    "unprotected_file_patterns": "unprotected_files", "whitelist_deploy_keys": "push_deploy_keys",
    "require_signed_commits": "require_signed",
}
LISTS = {"whitelist": "push", "merge_whitelist": "merge", "approvals_whitelist": "approve",
         "force_push_allowlist": "force-push", "bypass_allowlist": "bypass"}


def rules(s, tag):
    kind = "tag rules" if tag else "branch rules"
    table = "protected_tag" if tag else "protected_branch"
    for row in pair(s, kind, f"select * from {table}", "select * from protected_tags" if tag else "select * from protected_branches"):
        r = dict(row)
        name = r["name_pattern" if tag else "branch_name"] if s.old else r["pattern"]
        repo = s.repo(r["repo_id" if s.old else "repository_id"])
        allowed = set()
        if s.old:
            for prefix, section in ({"allowlist": "tag"} if tag else LISTS).items():
                for uid in json.loads(r.get(prefix + "_user_i_ds") or "[]") or []:
                    allowed.add((section, s.person(uid)))
                for team in json.loads(r.get(prefix + "_team_i_ds") or "[]") or []:
                    # Check the people covered today separately from the rule for future members.
                    org, title = s.rows("select org_id,name from team where id=?", (team,)).fetchone()
                    s.add("team rules", repo, [name, section, s.person(org), title])
                    for uid, in s.rows("select uid from team_user where team_id=?", (team,)):
                        allowed.add((section, s.person(uid)))
        else:
            for entry in s.rows(f"select * from {table}_lists where protection_id=?", (r["id"],)):
                who = s.person(entry["account_id"])
                if who and who not in s.audit.joined:
                    s.problem("access", repo, name, "listed person has no explicit join")
                allowed.add(("tag" if tag else entry["what"], who or "role/" + entry["role"]))
        values = {}
        if not tag:
            values = {new: r[old if s.old else new] for old, new in BRANCH.items()}
            if s.old:
                values.update(push="listed" if r["enable_whitelist"] else "writers" if r["can_push"] else "nobody",
                              merge="listed" if r["enable_merge_whitelist"] else "writers",
                              approve="listed" if r["enable_approvals_whitelist"] else "writers",
                              force_push="listed" if r.get("enable_force_push_allowlist") else
                              "writers" if r.get("can_force_push") else "nobody",
                              deletion="nobody", bypass="listed" if r.get("enable_bypass_allowlist") else "nobody",
                              applies_to_admins=r.get("apply_to_admins", r.get("block_admin_merge_override")),
                              checks=json.loads(r["status_check_contexts"] or "[]") or [],
                              force_push_deploy_keys=r.get("force_push_allowlist_deploy_keys", 0), ignore_pusher=0)
                if r.get("block_on_codeowner_reviews"):
                    s.add("code owner rules", repo, name)
            else:
                for key in ("push", "merge", "approve", "force_push", "deletion", "bypass", "applies_to_admins",
                            "force_push_deploy_keys", "ignore_pusher"):
                    values[key] = r[key]
                values["checks"] = json.loads(r["checks"])
            s.audit.db.execute("insert into rule_order values(?,?,?,?,?)",
                               (repo, name, s.name, r.get("priority", r["id"]), r["id"]))
        s.add(kind, repo, name, allowed=sorted(allowed), **values)
    if not tag and not s.old:
        # A dropped rule is already reported. Compare the order of the surviving rules,
        # so a gap in the numbering does not make every later rule look changed.
        for repo, name in s.audit.db.execute("""
                select repo,pattern from (
                    select repo,pattern,
                        row_number() over (partition by repo order by a.priority,a.id) as before,
                        row_number() over (partition by repo order by b.priority,b.id) as after
                    from rule_order a join rule_order b using(repo,pattern)
                    where a.side='old' and b.side='new'
                ) where before!=after"""):
            s.problem(kind, repo, name, "relative priority changed")


def deploy_keys(s):
    for r in pair(s, "deploy keys",
                  """select d.*,k.content,k.type from deploy_key d left join public_key k on k.id=d.key_id""",
                  "select * from deploy_keys"):
        repo = s.repo(r["repo_id" if s.old else "repository_id"])
        name = r["name" if s.old else "title"]
        if s.old:
            if r["type"] != 2 or r["mode"] not in (1, 2):
                s.audit.unknown("deploy keys", "Unknown deploy key type or mode.", repo)
            kind, content, *_ = r["content"].split()
            write = int(r["mode"] == 2)
        else:
            kind, content, write = r["kind"], r["content"], r["can_write"]
            if r["is_active"]:
                s.problem("credentials", repo, name, "deploy key enabled")
        s.add("deploy keys", repo, name, algorithm=kind, public=content, fingerprint=r["fingerprint"], write=write,
              created=millis(r["created_unix"]) if s.old else r["created_at"])
    if s.old:
        for ident, in s.rows("select id from public_key where type!=2 or id not in (select key_id from deploy_key)"):
            s.add("keys", "", ident)


def settings(s):
    with s.audit.check("deploy keys", s):
        deploy_keys(s)
    for tag in (True, False):
        with s.audit.check("tag rules" if tag else "branch rules", s):
            rules(s, tag)
    for r in pair(s, "hooks", "select * from webhook", "select * from webhooks"):
        repo = s.repo(r["repo_id" if s.old else "repository_id"])
        events = json.loads(r["events"])
        if s.old:
            branch = events.get("branch_filter") or "*"
            events = (["*"] if events.get("send_everything") else ["push"] if events.get("push_only")
                      else [key for key, on in events["events"].items() if on])
            if r["meta"] and r["meta"] != "{}":
                s.audit.unknown("hooks", "Service-specific options.", repo)
        else:
            branch = r["branch_filter"]
        owner = s.person(r["owner_id" if s.old else "account_id"])
        if not s.old and r["is_active"]:
            s.problem("work", repo, r["id"], "webhook enabled")
        if r["url"]:
            s.add("hook addresses", repo, owner, url=r["url"], events=sorted(events), branch=branch)
        s.add("hooks", repo, owner,
              service=r["type"] if s.old else r["service"] or r["kind"], method=r["http_method" if s.old else "method"],
              content={1: "json", 2: "form"}.get(r["content_type"], r["content_type"]),
              events=sorted(events), branch=branch, name=dict(r).get("name", "") or "")
    for table, kind in (("secret", "secret names"), ("action_variable", "variables")):
        what = "secret" if table == "secret" else "variable"
        for r in pair(s, kind, f"select * from {table}", f"select * from action_values where kind='{what}'"):
            repo = s.repo(r["repo_id" if s.old else "repository_id"])
            owner = None if repo else s.person(r["owner_id" if s.old else "account_id"])
            if not s.old and what == "secret" and (r["sealed"] is not None or r["value"] is not None):
                s.problem("credentials", repo, r["name"], "secret has a value")
            s.add(kind, repo, [owner, r["name"]], description=dict(r).get("description") or "",
                  value=None if what == "secret" else r["data" if s.old else "value"])
    if not s.old:
        for r in s.rows("select * from trackers"):
            s.add("trackers", s.repo(r["repository_id"]), "external", url=r["url"], format=r["format"],
                  style=r["style"], pattern=r["pattern"])
        return
    # Things that have no corresponding store, or must be recreated by their owners.
    for table, kind in {
        "mirror": "mirrors", "push_mirror": "push mirrors",
        "gpg_key": "signing keys", "package": "packages", "package_version": "package versions",
        "package_file": "package files", "project": "projects", "star": "stars", "watch": "watches",
        "issue_watch": "issue watches", "action_run": "old runs", "action_artifact": "old artifacts",
        "action_schedule": "workflow schedules", "action_runner": "old runners", "pull_auto_merge": "automatic merges",
        "notification": "old notifications", "repo_transfer": "pending transfers", "follow": "followers",
        "user_redirect": "account redirects", "repo_redirect": "repository redirects",
    }.items():
        with s.audit.check(kind, s):
            columns = {r[1] for r in s.rows(f"pragma table_info({table})")}
            scope = "repo_id" if "repo_id" in columns else "null"
            for ident, rid in s.rows(f"select id,{scope} from {table}"):
                s.add(kind, s.repo(rid), ident)
