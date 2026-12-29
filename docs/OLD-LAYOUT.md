# What local Forgejo and Gitea installations stored

Observations on 2026-12-28 from the rootless images of Forgejo 17.0.5 and 16.0.7,
Gitea 28.5.0 and 1.27.3, with smaller trials and upgrades from earlier releases. All used
SQLite and local storage. This describes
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
They include synthetic discussion texts, short patch excerpts and commit
ids, repository switches, event selections and the public part of a new
test deploy key with a made-up comment. The selection excludes credentials,
password hashes, account email fields, server configuration, Git objects and
every secret value. The UUIDs of our uploads change on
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

### Paths with the individual settings absent

The image entrypoint supplies explicit paths. To measure the defaults of
the servers themselves I started the same rootless Forgejo 17.0.5 and
Gitea 28.5.0 images directly with the server binary as entrypoint, a new
configuration and a new mount per run. I set SQLite, enabled LFS, created
a person, uploaded an avatar, created an initialised repository and issue,
and uploaded a five-byte attachment and an eleven-byte LFS object by API.
I located the bare directory and SQLite file and checked the upload paths
by UUID, SHA-256 and length. I also observed the empty repository avatar
directory. I omitted database PATH, repository ROOT, lfs PATH, attachment
PATH and picture paths throughout. A is the configured APP_DATA_PATH,
W the configured top-level WORK_PATH and D the work directory supplied by
the rootless image. The first table gives the resulting directory B.

| APP_DATA_PATH | WORK_PATH | B on both servers |
|---|---|---|
| A | W | A |
| A | absent | A |
| absent | W | W/data |
| absent | absent | D/data |

| Stored item | Forgejo 17.0.5 | Gitea 28.5.0 |
|---|---|---|
| SQLite | B/forgejo.db | B/gitea.db |
| Bare repositories | B/forgejo-repositories | B/gitea-repositories |
| LFS objects | B/lfs | B/lfs |
| Attachments | B/attachments | B/attachments |
| Account avatars | B/avatars | B/avatars |
| Repository avatars | B/repo-avatars | B/repo-avatars |

Explicit paths can differ, as in the first table. A database filename
alone cannot identify the server. Check the version markers as well.

A live database in WAL mode had `gitea.db-wal` and `gitea.db-shm` beside it.
Copying just the first file can miss the newest records. A backup may have
neither side file. Read versions from committed data.

## Which releases shared a layout

On 2026-12-28 I took the first, a middle and the latest published release
of each line from the official image registries. I also ran every intervening
release of 16.0, 1.27 and 28. In separate empty directories I made three
people, an initialised repository and one issue on each server. I checked the
actual release through its version API. Through a read-only SQLite connection
I compared all table names from sqlite_schema (including SQLite's own tables),
the sequence of column names by cid from pragma_table_xinfo for each, the
numeric version rows and the entire sorted list of migration ids where present.
I counted columns across those tables. I did not compare types, indexes,
constraints or migration timestamps. These are fresh installations. An older
installation upgraded in place can differ, as described below.

For 17.0.1, 17.0.2 and 17.0.4 I ran a shorter check. All three returned the
same numeric rows (305 and 44) and the same 45 migration ids as 17.0.5. I
did not compare every column on these three releases.

| Releases actually run | Tables | Columns | version.version | forgejo_version.version | Migration ids |
|---|---:|---:|---:|---:|---:|
| Forgejo 17.0.0, 17.0.3, 17.0.5 | 132 | 1122 | 305 | 44 | 45 |
| Forgejo 16.0.0 through 16.0.2 | 131 | 1110 | 305 | 44 | 38 |
| Forgejo 16.0.3 through 16.0.7 | 131 | 1111 | 305 | 44 | 39 |
| Gitea 28.0.0 | 118 | 1103 | 356 | absent | absent |
| Gitea 28.1.0 through 28.5.0 | 118 | 1103 | 358 | absent | absent |
| Gitea 1.27.0 through 1.27.3 | 117 | 1074 | 343 | absent | absent |

Each row groups identical results for everything compared. Version tables
had one row with id 1. The release string in forgejo_sem_ver varied even
within a group. At 16.0.3 I first saw action_run.workflow_source_commit and
the extra migration id v17a_add-action-run-workflow-source-commit. At 28.1.0
the column names stayed the same, but commit_status changed their order.
None of the tested Gitea releases had version 357.

For an independent check, sort forgejo_migration.id by its bytes, join with
one LF between ids and no final LF, then take SHA-256 of those bytes.

| Number of ids | SHA-256 |
|---:|---|
| 38 | `d5e4842c21ab9a239627d7967598cd63eb6a745ad7b4056b5d54fa97f939d116` |
| 39 | `04ebc43eef66c524a3ace49840a71eefa5c4b7a24e80d79d2b202cc4357482d2` |
| 45 | `c17c769fb7a5fed03ab67804c2e1cd90ee44e371ec2678337182197be83ecc25` |

Repeat with `tests/import/servers.py --layouts DIR` on x86-64. The published
image indexes for 16.0.0 and 16.0.4 pointed to unavailable x86-64 manifests.
For 16.0.0 through 16.0.6 put the seven executable release binaries in DIR,
each named `forgejo-VERSION-linux-amd64`. I downloaded them from
`https://codeberg.org/forgejo/forgejo/releases/download/vVERSION/forgejo-VERSION-linux-amd64`
and checked each published .sha256 file. The script checks the pinned SHA-256
again, then mounts that binary read-only in the pinned 16.0.7 rootless image.
All other trials use the rootless image for the release itself. The script
compares the observations in memory. Only the four full examples have fixtures.

## Installations that had been upgraded

I used the official rootless images, a single local SQLite file and a separate
app.ini. I created an administrator with the administration command, then used
the API to make Small (public and initialised), Vault (private and empty), an
issue, a comment and an upload on the issue. I kept copies of the stopped
installation, including Git, the configuration and all data. For each step I
started the next release over a copy, let it do its migrations and checked the
actual version, the issue and comment through the API, the issue page and the
commit list. I flushed Forgejo queues before shutdown. The same examples made
on fresh final releases provided controls.

The steps follow the [Forgejo upgrade guide](https://forgejo.org/docs/latest/admin/upgrade/),
the [Gitea upgrade guide](https://docs.gitea.com/installation/upgrade-from-gitea/)
and the [documented switch from Gitea](https://forgejo.org/docs/v15.0/admin/upgrade/from-gitea/).

* Forgejo 1.20.1-0, 1.20.6-1, 1.21.11-2, 7.0.16, 8.0.3, 9.0.3, 10.0.3,
  11.0.16, 12.0.4, 13.0.5, 14.0.5, 15.0.15, 16.0.7 and 17.0.5.
* Gitea 1.20.0, 1.20.6, 1.21.11, 1.22.6, 1.23.8, 1.24.7, 1.25.5,
  1.26.4, 1.27.3, then 28.0.0 through 28.5.0 in order.
* A second copy of Gitea 1.22.6 from that sequence, started with Forgejo
  10.0.3, then the remaining steps of the Forgejo sequence.

For these comparisons I also compared declared types, defaults, NOT NULL,
primary key positions and hidden flags by column name. I matched the numeric
markers and migration ids separately. These trials test a few paths through
the releases. They cannot establish that every older installation will be alike.

| Final release and starting point | Tables | Columns | Tables with reordered columns | Extra tables compared with fresh |
|---|---:|---:|---:|---|
| Forgejo 17.0.5 from Forgejo 1.20 | 135 | 1133 | 28 | auth_token, auto_merge, user_blocking |
| Forgejo 17.0.5 from Gitea 1.20 via 1.22.6 | 134 | 1131 | 28 | auth_token, user_blocking |
| Gitea 28.5.0 from Gitea 1.20 | 118 | 1103 | 25 | none |

Every final database had the same markers as its fresh control, including
the full 45 migration ids on both Forgejo paths. No table or column of
the control was missing. No shared table had extra columns. The declared
types, nullability, primary key positions and hidden flags agreed. On both
Forgejo paths repository.topics retained the default `'[]'` where the
fresh control had no default. Gitea defaults agreed throughout. Column
order changed in repository, issue, comment and protected_branch on all
three paths, and also in user and attachment on both Forgejo paths. Use
named fields even when the version matches. Both original repositories
ended up with object_format_name `sha1`, including the empty one.

In these examples I set APP_DATA_PATH to D and left attachment.PATH unset.
The upload went to `D/attachments`. The images with their own explicit
attachment.PATH used `D/data/attachments` instead. Check the effective setting.

## People, ownership and Git

* `user.id` names a person (type 0) or organisation (1). Name keeps case.
  Ada is administrator, Bo a collaborator, Cy restricted, Vessel a private
  organisation. Visibility was 0 on Ada, 1 on Cy, 2 on Vessel. Check
  `is_restricted`, `is_active`, `prohibit_login` and `keep_email_private`
  separately. A request to hide mail did not always result in the same flag.
  There can be addresses in `email_address` as well. A deleted poster left a
  positive number with no user row. Never use the next owner of a name instead.
* Membership is in `org_user`. The built-in owners and our Readers both had
  entries in `team`. Look at `team_user`, `team_repo`, `team_unit` and whether
  the team includes all repositories. A direct grant is in `collaboration`.
  Inspect `repo_unit` for the parts that exist and their options. A role alone
  does not describe the rights to each part. In the four examples, membership
  linked `org_user.org_id` and `uid`. The team link had `org_id`, `team_id`
  and `uid`. On Ada/Red.Cell the code unit was type 1, the wiki type 5.
  On both Forgejo versions the observed `default_permissions` on these
  units was 0. Both Gitea versions had `anonymous_access_mode` and
  `everyone_access_mode` set to 0 there. These are observations on the
  examples with ordinary public access. Check site policy separately.
* `repository.id` is separate from the name. Follow `owner_id` to the user.
  Check `is_private`, `is_empty`, `is_archived`, `is_fork`, `fork_id`,
  `is_template`, `template_id`, `is_mirror`, `default_branch` and
  `object_format_name`. The last was sha256 on Stamp and sha1 elsewhere.
  In `repo_redirect`, follow `owner_id` and `lower_name` to
  `redirect_repo_id`. In `user_redirect` follow `lower_name` to
  `redirect_user_id`. Both repositories and users had `created_unix`
  and `updated_unix` in seconds. Several creations shared a second.
  In all four runs Archive had a positive `archived_unix` on its repository
  row. The open repositories had zero there.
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
  Reviews link by issue_id and keep reviewer_id and commit_id. Include
  `pull_request.merge_base` and nonempty `merged_commit_id` when checking
  that the history contains the objects a discussion refers to. Check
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
* I gave the second user read, write and administrator access in turn
  through the collaborators API on Forgejo 17 and Gitea 28. After each
  change I read just that user's collaboration row. The mode was 1, 2
  and 3 respectively. An extra unjoined user got read. I repeated the
  experiment with a team, enabling one part at a time. In `team_unit`,
  types 1, 2, 3, 4, 5, 8, 9 and 10 were code, issues, pull requests,
  releases, wiki, projects, packages and Actions. Read was access_mode 1.
  The final team had read on code and issues alone. `team_repo` included
  both the owners team and this team for the organisation repository.
  The owners team had authorize 4. Check includes_all_repositories too.
* On fresh examples of 17.0.5 and 28.5.0, I changed the title of issue 2,
  posted a comment referring to 3 and 4, set the body of pull 4 to
  `Closes #3 and relates to #2` and referred back from issue 3. In both
  databases, type 10 held old_title and new_title. Types 3, 5 and 6
  appeared on the target issue for references from an issue, comment
  and pull respectively. ref_repo_id and ref_issue_id named the source
  by database id, ref_comment_id was the comment id or zero. ref_action
  was 1 for the closing reference and 0 for the others. ref_is_pull
  distinguished the pull. The text alone does not give the date or actor
  of such an entry.
* On fresh copies of all four versions I opened five issues, closed the
  second one and opened a pull with `Closes #1. Reopens #2. See #3.` as
  its body. The three type 6 entries had ref_action 1, 2 and 0 respectively.
  The keywords are in the [Forgejo guide to linked references](https://forgejo.org/docs/v17.0/user/collaboration/linked-references/).
  I submitted a review referring to issue 4 with a line comment referring
  to issue 5. All four recorded a type 5 reference to the line comment
  (type 21) by ref_comment_id. Both Giteas also recorded a type 5
  reference to the review entry (type 22). The line and review entries
  shared issue_id and review_id.
* The four examples had issue_user.is_read and is_mentioned, along with
  notification, watch, issue_watch, star and email_address. These can be
  counted separately without selecting addresses or notification contents.
* I also submitted separate approval, comment and change requests on
  the two newer images and asked for a review. The review type was
  1, 2, 3 and 4 respectively. Type 4 had no commit. The type 27 comment
  recorded who asked and whom they asked. The pull row recorded
  allow_maintainer_edit as zero in the four examples. The head tip was
  in `refs/pull/<index>/head`, even after merging.
* In the examples, `issue_index.group_id` matched the repository number
  and max_index was the last ticket number. The first ticket was deleted.
  A second edit added a version in `issue_content_history`, including
  the current text. The next editor and date tell who replaced a version
  and when. A label colour started with #. The timeline also had types 7
  for a label, 8 for a milestone, 9 for an assignment, 28 for merging,
  29 for a branch update and 36 for pinning. In the later Forgejo samples
  a merge produced a type 4 link with commit_sha and rendered HTML.
  The presence of that message varied with when the server stopped.
* A tag alone can produce a `release` row with `is_tag` set. The actual
  releases had it clear. Check tag_name, title, note, publisher, target,
  commit, is_draft and is_prerelease. Our v2 was a draft and a pre-release.
  Publisher and commit are publisher_id and sha1. All four stored
  created_unix. Only Gitea 28 had published_unix. Only Forgejo had
  hide_archive_links. Release files join by release.id, not tag name.
* I uploaded a generated PNG for Ada and Red.Cell and compared the
  directory entries with user.avatar and repository.avatar. The complete
  hex name, without extension or subdirectory, is the file name. Check
  use_custom_avatar on user. The organisation also had a picture.
* I compared the switches returned over HTTP with repo_unit.config.
  Type 2 contained EnableDependencies, EnableTimetracker and
  AllowOnlyContributorsToTrackTime. Type 3 contained the allowed merge
  methods, DefaultMergeStyle and DefaultUpdateStyle. A missing unit
  differs from a present unit with no options. Topic links use
  repo_topic.topic_id and topic.id.
* In the signed main rule, protected_branch.branch_name was main,
  required_approvals and require_signed_commits were 1 and can_push was 0.
  The tag rule stored v* in name_pattern and [1] as JSON text in
  allowlist_user_i_ds. The team list was the text null.
  Our read-only deployment key had deploy_key.mode 1 with key_id
  pointing to public_key.id of type 2. The disabled push hook had
  http_method POST and content_type 1. Its events JSON contained a
  branch_filter and an events object with individual switches.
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

## Actions variables

I used four more local containers of the versions above. Bo created a
private repository. Through `POST /api/v1/repos/Bo/Maple/actions/variables/SAMPLE`
I supplied a made-up name and value. I checked for that value in
`GET /api/v1/repos/Bo/Maple/actions/variables` under each account, then
repeated with Cy added through the collaborators API as an administrator
(`collaboration.mode` 3). In a separate run Bo created the repository in a
private organisation Bo owned. I checked the corresponding organisation
repository path the same way.

| Reader | Forgejo 17.0.5 and 16.0.7 | Gitea 28.5.0 | Gitea 1.27.3 |
|---|---|---|---|
| Owner, organisation owner or site administrator | value | value | value |
| Repository administrator | 403 | value | 403 |
| Unrelated person | 404 | 404 | 404 |

I repeated the personal repository trial on Gitea 28.0.0 through
28.4.0. The owner and site administrator could read the value throughout.
The repository administrator got 403 through 28.3.0 and could read the
value from 28.4.0. Database version 358 covers both results.

All four stored the repository variable as text in `action_variable.data`
with `owner_id` zero, `repo_id` the repository number and `name` the variable
name. Gitea 28 also had a description column. The organisation owner
was a member of its team with `authorize` 4. These checks cover direct API
access. No runner took part. Avoid printing values or dumping the table.

## What the protection rules allowed

On each of the four versions above I made a separate repository on a
fresh server, read its /swagger.v1.json, set rules through the API and
pushed over HTTP as a writer. I compared the result with the rule read
back through the API and the corresponding row of protected_branch or
protected_tag. These observations concern the forms tried here.

* With pushes off for `release/*`, a writer could update release/deep/a
  but could not update release/a. A later rule for `**` covered both
  a single name and a name containing slashes. When it allowed pushes,
  release/a still took the first rule. An exact release/exact allowing
  pushes, created after the first pattern, won on both Forgejo versions.
  On both Gitea versions the earlier pattern had a smaller priority and
  won. The API returned that priority. Forgejo had no priority column.
* With enable_push and an enabled push list, whitelist_user_i_ds stored
  [2] for Bo. Other lists used the same JSON text convention, with a
  team number in whitelist_team_i_ds for Readers. The API field for the
  list of approvers was approvals_whitelist_username, singular, taking
  an array. A force push back to a parent succeeded for the listed
  writer on both Giteas. Neither Forgejo offered force push options.
* I tried to force a merge with two approvals outstanding as a repository
  administrator without site rights. All four refused when apply_to_admins
  (Forgejo) or block_admin_merge_override (Gitea) was set and allowed it
  with the default. With the block and an explicit bypass for that person
  both Giteas allowed the merge. A separate site administrator on Forgejo
  could override even with apply_to_admins set.
* I tried both protected and unprotected paths. `docs/*` matched
  docs/first but did not match docs/deep/second. `docs/**` matched the
  latter. For a required status, `build/*` accepted a success on either
  build/example or build/deep/example. A success only on other did not
  suffice. A matching failure, even in a subdirectory and alongside a
  matching success, stopped the merge. `build/**` accepted the deep name.
* On all four servers I enabled pushes and required `build/?` on an
  existing branch. With an empty commit_status table the writer could
  push a new commit. With force pushes requested in the API, both
  Giteas also let the writer push the parent back. Neither Forgejo
  accepted that update. On Gitea 28.5.0 I repeated both pushes with
  block_on_codeowner_reviews enabled on a separate branch and `* @Ada`
  in CODEOWNERS. Both succeeded without review. I checked the rule
  through the API and the code owner flag in protected_branch. See
  [Gitea's branch protection guide](https://docs.gitea.com/1.27/usage/access-control/protected-branches/).
* A tag rule `v*` excluded the writer even on v/a. In two overlapping
  pairs of tag rules I put the writer on the exact name in one pair and
  on the wildcard in the other. Both allowed the matching exact name.
