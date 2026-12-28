# What four local forges stored

Observations on 2026-12-28 from the rootless images of Forgejo 17.0.5 and 16.0.7,
Gitea 28.5.0 and 1.27.3. All four used SQLite and local storage. This describes
the old side alone. There is no assumption here about the program that will read it.

## How to repeat the observations

Run `tests/import/servers.py` with rootless Podman, Git, ssh-keygen and Python.
It pulls by manifest digest, checks the version over loopback, uses a fresh
directory and removes the container before starting the next one. Give a version
as an argument for just one. The earlier Gitea line is 1.27, before the change
of numbering to 28. The pins are for the images with the `-rootless` suffix.

I used the administrator command to bootstrap accounts, the descriptions the
servers published at `/swagger.v1.json` to make requests under `/api/v1`, Git
over HTTP and the LFS batch, upload and lock addresses. I compared the replies
and the known inputs with rows in these running servers, the names of files,
the values of refs and the lengths and hashes of uploads. Table and column names
come from asking SQLite about those databases. No upstream source, SQL definitions
or database dumps were used in the project. For the names of configuration sections
see also [Forgejo's settings](https://forgejo.org/docs/latest/admin/config-cheat-sheet/).

`--save` refreshes four small JSON files next to the script. They contain selected
values and counts for these examples, under the MIT licence of Blood Source.
The selection excludes credentials, hashes of passwords, addresses, settings,
contents of Git and every value of a secret. The UUIDs of our uploads change on
each run. Background work can change such counts as watches and schedules.
These examples are observations, insufficient to reconstruct a server.

## Finding the installation

In the container, let D be `/var/lib/gitea`. In these runs Forgejo wrote
`D/custom/conf/app.ini`, Gitea `/etc/gitea/app.ini`. When reading a mounted
copy, interpret paths in the old namespace. Never assume that the host paths
named in the file belong to it. In particular these were the paths **inside**
the container.

| Section and setting | Value seen |
|---|---|
| server APP_DATA_PATH | D |
| database DB_TYPE, PATH | sqlite3, D/data/gitea.db |
| repository ROOT | D/git/repositories |
| lfs PATH | D/git/lfs |
| attachment PATH | D/data/attachments |
| service REQUIRE_SIGNIN_VIEW | false on the public example |

A live database in WAL mode had `gitea.db-wal` and `gitea.db-shm` beside it.
Copying just the first file can miss the newest records. A backup may have
neither side file. Read versions from committed data.

| Image | version.version | forgejo_version.version | forgejo_sem_ver.version | Rows in forgejo_migration |
|---|---:|---:|---|---:|
| Forgejo 17.0.5 | 305 | 44 | 17.0.5+gitea-1.22.0 | 45 |
| Forgejo 16.0.7 | 305 | 44 | 16.0.7+gitea-1.22.0 | 39 |
| Gitea 28.5.0 | 358 | absent | absent | absent |
| Gitea 1.27.3 | 343 | absent | absent | absent |

The first two version tables each had one row with id 1. The semantic version
in Forgejo also occupied one row. The suffix alone does not identify a release.
The Gitea numbers identify layouts. We did not find evidence that a patch
which has the very same layout can be distinguished this way.

## People, ownership and Git

* `user.id` names a person (type 0) or organisation (1). Name keeps case.
  Ada is administrator, Bo a collaborator, Cy restricted, Vessel a private
  organisation. Visibility was 0 on Ada, 1 on Cy, 2 on Vessel. Check
  `is_restricted`, `is_active`, `prohibit_login` and `keep_email_private`
  separately. A request to hide mail did not always result in the same flag.
  There can be addresses in `email_address` as well. A deleted poster left a
  positive number with no user row. Never use the next owner of a name instead.
* Membership is in `org_user`. The built-in owners and our Writers both had
  entries in `team`. Look at `team_user`, `team_repo`, `team_unit` and whether
  the team includes all repositories. A direct grant is in `collaboration`.
  Inspect `repo_unit` for the parts that exist and their options. A role alone
  does not describe the rights to each part.
* `repository.id` is separate from the name. Follow `owner_id` to the user.
  Check `is_private`, `is_empty`, `is_archived`, `is_fork`, `fork_id`,
  `is_template`, `template_id`, `is_mirror`, `default_branch` and
  `object_format_name`. The last was sha256 on Stamp and sha1 elsewhere.
  Old names can also occur in `repo_redirect` and `user_redirect`.
* The bare repository for Ada/Red.Cell was `D/git/repositories/ada/red.cell.git`.
  Its wiki was another bare repository, `ada/red.cell.wiki.git`. The branch
  field was `wiki_branch` on Forgejo 17 and `default_wiki_branch` on Gitea 28.
  The empty and archived repositories still had directories. Bo's fork had
  its own. Read HEAD and all refs, packed and loose, including
  `refs/pull/4/head`, `refs/pull/5/head` and `refs/pull/6/head` on the base.
  Those survived closing and merging. A list of branches will miss them.
  Git commits carry their own author and committer. They can have no account.
  Treat hooks, settings, links and alternate object stores as untrusted.
* `lfs_meta_object.repository_id` gave **two** links to one 19,200 byte file
  after the fork. For its 64 hexadecimal digits `oid`, use the first two
  digits as a directory, the next two as another and the remaining **60** as
  the filename under D/git/lfs. Check size and SHA-256. Locks are in `lfs_lock`.

## Discussions, files and settings

* Look up an issue by `issue.repo_id` and its column named `index`.
  `issue.id` is the internal key. We deleted number 1. Numbers 2 and 3
  were ordinary issues, 4 to 6 had `is_pull` set. `issue_index.group_id`
  identified the repository and `max_index` was 6. Do not renumber by row
  count. Check poster_id and the original author fields, name, content,
  closed state, milestone, deadline and the creation, update and closing
  times in Unix seconds (columns ending in `_unix`).
* `pull_request.issue_id` points back to the issue. Compare head and base
  repository ids and branches, merge_base, has_merged, merged_commit_id,
  merger_id and merged_unix. We left 4 open, closed 5 and merged 6.
  Reviews link by issue_id and keep reviewer_id and commit_id. Check
  `commit_status` separately from the review.
* `comment` contains both messages and timeline events. In the 17.0.5
  experiment, type 0 was a message, 2 closing, 1 reopening, 19 the two
  sides of a dependency, 14 time, 21 the line with tree_path, line and
  review_id, 22 its review entry. Compare the ids, poster, original author,
  content and dates as well as the kind and related ids. Other types were
  present too. Keep unknown ones distinct. Consult `issue_content_history`,
  `reaction`, `issue_assignees`, `label`, `issue_label`, `milestone`,
  `issue_dependency` and `tracked_time`. Pins appear as `issue.pin_order`
  on Forgejo 17 and in `issue_pin` on Gitea 28. Boards have `project`,
  `project_board` and `project_issue`.
* A tag alone can produce a `release` row with `is_tag` set. The actual
  releases had it clear. Check tag_name, title, note, publisher, target,
  commit, is_draft and is_prerelease. Our v2 was a draft and a pre-release.
* The three `attachment` rows named an issue, a comment and a release.
  Look at repo_id, issue_id, comment_id and release_id, with zero for an
  absent relation. For UUID `ab…` the local file was
  `D/data/attachments/a/b/ab…`, **including** the first two digits.
  Compare id, uuid, filename, uploader, size, date and file bytes separately.
* Check `protected_branch` (including require_signed_commits), `protected_tag`,
  `public_key` and `deploy_key`, `star`, `watch`, `repo_topic` and `topic`.
  The template file is part of Git. Our Forgejo example has a push mirror
  (`push_mirror`), Gitea a pull mirror (`mirror`) from its own loopback.
  Forgejo refused a plain HTTP clone and Gitea 1.27 refused the push mirror
  request. No external service is needed.
* Look for a disabled `webhook`, an Actions schedule from the default
  branch and the name BUILD_KEY in `secret`. Never dump rows of these
  tables, remote URLs, the configuration or logs. Other data may exist in
  `action_variable`, `action_schedule`, `action_run`, `package` and
  `package_version`. No runner or package registry client took part.
  These experiments do not establish layouts for external storage,
  non-SQLite databases, federation or older upgrades.
