# Planning a move to Blood Source

`import plan` reads a local installation or a mounted backup.
It does not contact a server, change either installation or reserve a name.
[`import apply`](#reviewing-and-applying) copies people, organisations,
teams, repositories, Git history, wikis, LFS, discussions, releases, their
files and selected settings to a running Blood Source.

```sh
blood-source import plan --from /mnt/old --config /mnt/settings/app.ini --data /srv/new --work /srv/plan
blood-source import plan --from /mnt/old --data /srv/new --json
```

For `--from`, use the copy of APP_DATA_PATH if set, otherwise the copy of
WORK_PATH (normally `/var/lib/gitea` in these rootless images).
[The old layout](OLD-LAYOUT.md) explains how to recognise it and which
layouts have been tried. Give the old app.ini with `--config`. Without it the
command looks for `custom/conf/app.ini` below the old directory. Without either
it uses `data/gitea.db`, `git/repositories`, `git/lfs` and `data/attachments`
and assumes everything is private. With a configuration but no explicit
paths the defaults are different. Look under APP_DATA_PATH or, when
absent, WORK_PATH/data for the product database, Git root, `lfs` and
`attachments` as shown in the old layout table. Absolute paths in the
file must be under the old directory being copied. Relative database
and repository paths use WORK_PATH if supplied. Use simple local paths on
one filesystem. The reader refuses includes, multiline settings, a byte
order mark and inherited storage paths. Other databases and remote stores
are outside this first version.

Check the effective sign-in policy on the old installation. The report says
whether it found REQUIRE_SIGNIN_VIEW in the service section. A container
environment can override the file without leaving a trace there. Only an
explicit false permits a review for public access. If the setting is absent
and you have confirmed anonymous access, use `--public-when-signed-out`.
That option cannot override a true or unclear value.

Use `--data` for the Blood Source directory. The fallback is `BLOOD_SOURCE_DATA`
then `/var/lib/blood-source`. This command reads no TOML file. With no destination
database it still makes a plan and tells you that names were not compared.
The report itself lists private names. Keep it private.

## What to look for

* The old product and **layout**. The report names a release line. The
  numeric database version and, for Forgejo, a second numeric version and
  the exact set of migration ids identify the layouts we tried. The last
  part of the release number can vary. Before counting anything the command
  checks the tables and columns it needs. It refuses unknown combinations
  and reports missing fields. A match does not establish authenticity.
* Names, including occupied names regardless of case, repositories, Git
  formats, visibility and numbers of records. A person with the same name
  here is a possible match only. Decide yourself who is who. There is no
  automatic match by name or address. Check old redirects and collisions
  within the source too. Only an active, unrestricted, public person or
  organisation with the expected integer flags and no sign-in prohibition
  can have a repository marked for visibility review. Check rights on each
  repository unit separately before making anything public.
* A list of things that cannot yet be copied. Counts can overlap. An LFS object
  can belong to several repositories. A review has a timeline entry and can
  have line comments too. A release asset is counted separately from other
  attachments. Counts describe the source, including repositories with problems.
  Storage warnings use the migrations compiled into this binary, even with no
  destination database. A feature having storage does not mean it can be imported.
* A broken directory or missing upload is reported and the others are checked.
  The command checks for HEAD, refs and objects directories, refuses alternate
  stores, counts bytes without executing Git, and checks upload paths and
  lengths. It hashes the selected Git files. It does **not** check the object graph, resolve every
  right or promise that a complete copy will succeed.
* Exit 0 means the inventory succeeded, 3 means inspect the reported problems
  and 1 means no plan could be made. Exit 2 is a usage error. With `--json`,
  `accounts` and `repositories` have the old id and a decision each.
  `checked_destination` says whether names were compared. `counts` pairs each
  kind with a number. Review `changes` for renamed files, private
  organisations and other adjustments. Both commands report them separately
  from losses. `limits` and `problems` are sentences. The report lists
  the first 200 problems and counts the rest in `omitted_problems`.

## Reading without changing anything

The command needs read access to both sets of files and search access on
their directories. It uses O_NOATIME to preserve access times. Usually that
means owning the files. If permission for that flag is denied, the command
checks the mount of the opened inode. It can read without the flag on read-only
and noatime mounts. For different owners mount a copy read-only. Do not give
the running server access to the old installation. The command needs Linux
openat2 and procfs. It refuses symbolic links, crossing mounts under a root,
and hard links for the database, settings, HEAD and uploads. Git packs can
have hard links. Nothing runs from an old repository.

SQLite can create a shared-memory file even on a read-only connection.
The command stages the main file and any WAL through read-only descriptors,
without opening the shared-memory file. Its presence or a nonempty WAL sets
`source_may_be_live`. The absence of both cannot prove the server is stopped.
A rollback journal stops the plan. It compares device, inode, length, change
and modification times before and after staging and uses SQLite's backup API
on the private pair. It runs `PRAGMA quick_check(1)` on each backup,
including an offline destination, and compares a second read of both originals byte for byte
with the staged pair. After counting it checks the source metadata again
and rereads the relevant settings. A detected change or damaged copy means
starting over, up to three attempts in all. After that use a consistent
backup. A live plan is an estimate. Git, LFS and attachments can change
independently of SQLite. The inventory cannot establish a common instant.
When the destination is running, one read-only transaction sees its
instance and names at a single instant. Apply checks them again.

Choose a local directory with `--work DIR` if /tmp is in memory or too small.
The default is `/tmp/blood-source-import-UID`. Another local user can occupy
that name and prevent a plan. On shared machines use `--work` under a private
0700 parent. Neither installation can contain DIR or be inside it. Its
parent must exist. Use a path without links through
directories controlled by you or root. A shared writable ancestor needs the
sticky bit. The command creates DIR with mode 0700 or checks that it is yours,
has that mode and is empty or marked by a previous plan. Only one plan can
lock that directory at a time. Snapshot files are 0600. They temporarily
contain everything in the database, including secrets. They are never sent
anywhere. The files are removed before the answer. On timeout, SIGINT or
SIGTERM the command tries to unlink them immediately. After SIGKILL or a
crash, the next plan using **the same --work directory** removes those files
before trying again.
Only the directory and its marker remain. Use protected local temporary
storage. Unlinking files is no guarantee of physical erasure.

Before copying either database the command checks free space in DIR for twice
the sum of the database and WAL sizes, plus 1 MiB and 1/64 of the WAL for the
index. This allows for the backup growing with changes in the WAL. It does
not reserve space. Quotas, a sparse or damaged database, concurrent writes
elsewhere or SQLite working space can still cause a failure.

`snapshot_bytes` is the size of the source SQLite backup. Budget the main
file plus its WAL **plus** the backup at the same time. An offline destination
check reuses this space. `temporary_bytes` is the larger of those two sums.
Allow more for SQLite's WAL index and filesystem blocks. `file_bytes` counts
the logical sizes of the repository and wiki trees (including local metadata)
and valid pictures and uploads, once per LFS id or attachment UUID. A broken tree is left
out. This is an estimate of payload, not the space for a completed move.

| Limit in plan | Value |
|---|---:|
| Time for `plan` after opening the roots | 5 minutes, then attempt immediate cleanup |
| Process address space (RLIMIT_AS) | 512 MiB or a smaller system limit |
| SQLite heap in this process | 128 MiB |
| Database and WAL | 16 GiB and 4 GiB respectively |
| Snapshot file | 32 GiB or a smaller limit from the system |
| app.ini | 256 KiB |
| Accounts and repositories | 10,000 each |
| Attachment rows and LFS links | 100,000 each |
| Entries, depth and bytes per Git tree | 2 million, 48 levels, 64 TiB |

The database copy streams in 64 KiB pieces. The command holds bounded lists
of names, distinct upload ids and findings in addition to SQLite. It reads
at most 1,024 upload rows per batch. It refuses
an inherited data or address space limit below 128 MiB. File storage on a
memory filesystem uses additional memory.

On 2026-12-28 I measured five warm runs on x86-64 with 100,002 synthetic
issues, 128 MiB of padding, five small repository trees and no destination
database. For this 136,024,064 byte database the median plan took 250 ms
and peak resident memory was 22,932 KiB. Timed separately on a copy with
the same SQLite 3.55.0 build options and a fresh read-only connection each
time, `quick_check(1)` took 34 ms at the median of five runs. Allow for a
scan of the database on each attempt.

## Reviewing and applying

Start Blood Source and create the local people who are to own things. Run
the command as an operator with access to the private control socket. Use
absolute paths. Keep the report outside the source, destination and work
directories. Check it before running the last command.

```sh
umask 077
blood-source import plan --data /srv/new --from /mnt/old --config /mnt/settings/app.ini \
  --work /srv/plan --join Ada=alice --owner Vessel=alice --owner Bo=bob \
  --rename Ada/Example=Sample --skip Bo/Experiment --json > /srv/review.json
blood-source import apply --data /srv/new --work /srv/plan --plan /srv/review.json
```

All names on the left are case-sensitive names on the old side. The right
side names a local person or gives a new name, without an owner prefix.
Options that name people or repositories can be repeated.

* `--join Ada=alice` connects Ada to an existing active person, also the
  default owner of Ada's repositories. `--owner Bo=bob` names a custodian
  without joining the author. A personal repository with neither choice
  stays out. Name the owner of each organisation with `--owner ORG=PERSON`.
  Unassigned owners can be supplied on a subsequent plan.
* `--rename` resolves a name collision. `--only OWNER/NAME` selects individual
  repositories. `--skip OWNER/NAME` excludes one even if selected. Both
  apply to repositories only. The first transaction records the whole
  roster, including organisations for which you supplied an owner.
* Private is the default even when anonymous readers had access. Each
  `--public OWNER/NAME` requires eligible anonymous access, including the
  code, issues, merge requests, releases and any wiki, a public unrestricted owner
  and a non-fork. When access to projects was restricted or uncertain,
  imported board data stays behind a disabled board. A disabled board
  or built-in wiki stays off, even if its data is still present. Check
  environment overrides and all the old permissions before using it. Forks
  must stay private. Each records its old parent and links it here if
  already imported and present. A wiki shares access with its repository.
* Organisations start private. The named owner is the only owner. The old
  owners team stays out and the report lists its members. Other team names
  that coincide with built-in roles get the prefix `Imported `. Repeated names
  get a number. Conflicting redirects are reported.
* Without `--with-rights`, no old memberships or repository grants arrive.
  With it, only explicitly joined people get the basic member role, team
  memberships and direct collaborator grants (read, write or repository
  admin). Nobody becomes a site administrator. A team gets only the linked
  repositories as each is published. Permissions for code, issues, merge
  requests, releases, wiki, projects, packages and Actions are separate.
  Team admin falls back to write. A grant for all future repositories
  stays out. Check the report for reduced or omitted rights. Local changes
  to a team stop further grants. Replay never restores revoked access.
* Review `losses` before using `--accept-losses`. An unsupported title or
  description leaves the affected organisation or repository out by
  default. With consent, the text is left empty and the rest is copied.
  Unsupported topics, integrations and external wiki or tracker links
  also appear in the per-repository losses. Picture failures are reported
  separately and never require consent.
* A reported loss of existing discussion data also requires consent.
  Review the per-repository `discussion.losses` separately from the notes.
  A recorded commit already missing on the old server has no bytes to copy.
  Apply reports it separately, without asking for consent. Reduced rights,
  generated HTML and push summaries, detached heads, personal read and
  mention markers, notifications, stars, watches and joined account details
  are notes. They never authorize a grant or replacement of local settings.

### Releases and settings

Published releases and drafts keep their tag, target, title, notes, author,
prerelease flag and files. Only Gitea 28 supplied a separate publication
time. Otherwise the release date serves for both dates. A row for a tag
alone adds no release. Git supplies the tags. No publishing event runs.
**Imported release files may exceed the limits for new uploads.** If files
of one release have the same name, the first keeps it. The next gets
`-2` before the last extension, then `-3` and so on, skipping all names
already used by that release. A long stem is shortened at a character
boundary to fit 255 bytes. Review the old and new names in `changes`.

Organisations start private, including those that were public. After all
repositories are in place, an owner can send `{"visibility":"public"}` to
`PATCH /api/v1/orgs/{org}` using the new organisation name. Public
repositories have their own visibility.

The importer saves the switches for code, issues, merge requests, the
board, releases and the built-in wiki independently. Turning a part off
does not discard its contents. Turning it on restores access subject to
[the other switches and permissions](SETTINGS.md#what-a-switch-does).
The plan names parts that stay hidden because code is off or the board
has neither local issues nor visible merge requests. Packages have no
switch here. The plan records the source Actions switch for review only.

Review topics, website, enabled parts, time tracking, dependencies, merge
methods and defaults. Automatic detection of manual merges stays off.
Imported templates in Git remain files. Check inherited rights and any
setting absent from the plan against local defaults before opening access.

The report checks the default branch and, if different and present,
`main`. It distinguishes a missing rule, direct pushes and forced pushes.
Repeated tag rules with different lists allow nobody. Missing or invalid
rule dates use the repository creation time.
A push forbidden on the old branch remains forbidden. Writers keep the
rights given to all writers. For lists of pushers, mergers, reviewers,
tag exceptions and Gitea force pushes or bypasses, only people joined
with `--with-rights` can appear. A team becomes its joined members at the
time of the move. Later team changes do not edit the list. Losing write
access still prevents use of the exception. An unreadable list or one
over 1,000 people gives nobody an exception. Deploy key exceptions
require the same option and the keys arrive disabled.

Forgejo gives exact names precedence. For Gitea an earlier pattern can
already decide an exact name. The importer keeps that order by omitting
the shadowed rule. A single trailing star in branch or file patterns
stops at a slash. In check names it becomes two stars to include slashes.
For an uncertain pattern the report names a stricter rule on the literal
prefix where possible, otherwise on all names. Unknown protected file
patterns prevent pushes and merges, unknown file exceptions are dropped.
When different branch rules end up with the same pattern, the importer
blocks both pushes and merges on that pattern. Untranslatable required
checks or code owners prevent merges. They leave the push and force push
rules in effect, as [observed on the old servers](OLD-LAYOUT.md#what-the-protection-rules-allowed).
Review the administrator override and the reported changes before granting access.

The command checks pictures for selected repositories and newly mapped
accounts with the same isolated decoder the server uses for uploads.
Pictures become square JPEG images. Existing account pictures win.
Unmatched people get no profile. Account pictures together can use at
most 256 MiB in transfer and 32 MiB after decoding. Each input must fit
10,000,000 bytes. Planning stops starting account decodes after 30 seconds
and all decodes after 60 seconds. The server also stops starting account
decodes after 30 seconds. A single check may still finish, with up to two
seconds to get a slot and 15 seconds for the decoder. Missing, changed,
undecodable and over-limit pictures are reported and omitted. They do
not block a repository.
Each repository may have up to 100 branch rules, 50 tag rules, 50 hooks
and 50 deploy keys. Settings must fit in the 8 MiB plan.

Repository webhooks and deploy keys arrive disabled. A webhook needs a
new address, options and credentials. Only supported events survive.
Nameless hooks get a name. Site and account webhooks and mirrors stay out.
The plan names each pull mirror. Its local copy is an ordinary repository
where writers can push when the archive setting and branch rules allow it.
Only public deploy keys arrive. A fingerprint already held by a local
account is a reported loss. Supply fresh secrets before turning on Actions.
The plan lists valid, distinct secret names in capitals, at most 100 per
scope. Existing values on a joined account stay unchanged.

**Check Actions variables for misplaced secrets.** Site and account
variables stay out. Repository variables go only to a repository whose
owners and administrators, including site administrators, explicitly join
to people with access on the source. The command checks these readers
against the [observed permissions](OLD-LAYOUT.md#actions-variables).
It accepts active, unrestricted site administrators and owners. A
repository administrator alone does not qualify. Some Gitea versions
with the same database version disagree about access for that role.
The server checks again in the publication transaction. Otherwise values
stay out or, if readers changed during the transfer, publication stops for
that repository. Variables are plain text. Administrators can read them
immediately. Jobs, including approved outside runs, can receive them once
Actions is enabled. No job starts on import.

The plan contains names and a digest, never the values. Protect the plan.
The limit is 10,000 source variables. For each repository the importer
keeps up to 100 valid distinct names, 64 KiB per value and 1 MiB together.
When present, variable descriptions go through the same single-line,
255-character check as a new variable. The plan reports refused names,
values and descriptions by variable name only.

The reviewed file has a version, destination installation id, local person
ids, choices, inventory, source evidence and a SHA-256 checksum. The checksum
detects accidental editing. Anyone who can replace the file can replace its checksum. Protect the file and only apply a plan you
made and reviewed yourself. The command rebuilds the source inventory and
compares its evidence and decisions. The server verifies the installation
and mappings, even when the path on disk is the same. Generate another
plan to make a change. The first copy fixes the roster, joins and rights
choice. A change to those records needs reconciliation before catching up.

With `--json`, apply returns a random source id, counts named `copied`,
`unchanged` and `skipped`, `losses` and `problems`. Exit 3 means review the problems.
A broken Git object or wrong LFS hash leaves the whole repository out.
Other independent repositories can still be published. Exit 1 means the run
could not finish. An interrupted connection can lose a reply after commit.
Run the same command again. Never remove a directory by hand.

### Authors without an account

An unmatched person has a historical row keyed by source and old number,
with a name and no authentication, address or rights. Reservations also
cover old redirects. Account creation, renaming and restoration all check
reservations. An operator can explicitly join a person later, or allow the
reserved names to be used again. The latter leaves the historical author
separate even when somebody registers the name. Neither choice changes
memberships or the owner of any repository.

```sh
blood-source import resolve --data /srv/new --source "$SOURCE" --old-id 3 --join charlie
blood-source import resolve --data /srv/new --source "$SOURCE" --old-id 7 --free
blood-source import resolve --data /srv/new --source "$SOURCE" --old-id 12 --free --repository
```

Each unmatched author has one permanently deleted, disabled account number
to satisfy the same foreign keys as a local author. Its name key is empty,
with no credentials or undelete record. A missing poster gets a label
containing the old number. The discussion pages show a name without a
profile link. In the API, full_name has the label, login and URLs are
empty and the account is inactive. Text remains searchable. A search by
a registered account matches only its own issues and those explicitly
joined to it. A later join changes the displayed identity through the
mapping. It gives no ownership of historical rows or new rights.

An earlier migration may have recorded a separate `original_author`.
Its name takes precedence over the account that stored the record.
Names of this kind get negative source numbers within the import, grouped
by spelling within each repository. They cannot be joined to a login.
The plan counts the records that use them.

### Discussions

Issue and merge request numbers share one counter. It starts at the
greater of the validated old counter and the accepted issue numbers. Deleted
numbers stay used. The command reads milestones, labels, one board,
issues, merge requests, reviews, timeline entries and their links in
parent order. The server independently checks identifiers, references,
dates, text, branches, flags and object names. It assigns local ids while
preserving the order of the old rows. It copies prior text versions
where present. Old versions lack a separate title history. The old
timestamps for the last update stand in for unknown lock and resolution
times. Line comments on the same commit, path and signed line form a thread.

An invalid entry appears by table, number and reason. By default the
repository stays out. With `--accept-losses`, the command skips the
reported entries and checks their dependants too. Review the report for
external dependencies, unrepresentable boards, unused uploads, extra
project details, detached heads, omitted status links and unknown
timeline kinds. A missing required Git head, a failed verification or
a database constraint can still stop the entire repository. Imported
branch activity and commit references stay historical. The importer
does not render old server HTML or execute its links.

Reviews and commit statuses are historical. Neither satisfies a rule or
blocks a merge. Automatic merge instructions stay out. Open requests
retain the old maintainer-edit choice and use the local rules on merge.
Plan checks for a loose or packed head for each merge request, up to 10,000
per repository. Apply verifies that the head denotes a commit. An ordinary
branch missing at publication is recorded as already gone. Startup
does not follow untouched imported heads. A local push, merge or request
to merge brings them into normal processing. An edit does not activate
issue references already present in the imported text. Only new references
can cause local work. The baseline includes titles, bodies, comments and
a review followed by its line comments in order. Changing a closing phrase
around an existing reference leaves it historical.

Title changes keep both titles. Old issue, comment and merge request
references retain their direction and closing flag for display. A reopening
instruction or unknown action becomes a plain historical link. A reference
from a line comment points to its review here. The plan reports that change
or says when there is no unique review to link to. Two
repositories may arrive in either order. The link becomes visible only
when both texts have been imported and the reader may see both sides.
It cannot notify anyone or close an issue, even on a later merge.

Issue and comment files use the shared store. The command hashes their
contents, then the server verifies the transfer. Each keeps its UUID,
name, date and association with the private or public text. For a known
UUID in this repository an absolute HTTP or HTTPS attachment address
becomes a local `/attachments/<uuid>` address. A collision stops publication.
The old address alone never confers access.

### Data flow and limits

Only the command reads the old installation. It takes no lock there. Only
`serve` writes to Blood Source. One operator at a time can send an import
on the control socket. HTTP, the SSH socket and workers have no such
operation. The server receives selected fields and file contents. No old
database, configuration file, credentials, hook programs, remote addresses, pack indexes
or Git configuration cross the socket. Git history itself can contain
personal or confidential data. Review it before granting access.

Use an atomic read-only snapshot of SQLite with its WAL, Git, wikis, LFS
attachments and pictures together. The old server can keep running. For a live trial,
the inventory and transfer each hash the Git file names, lengths and bytes
in a stable order. Before requesting publication the command reads the Git
manifest again and checks database and WAL identity, lengths and times and
the relevant settings. The receiver checks the transferred digest and LFS
lengths and hashes. These checks can detect a change or an incomplete
upload. They cannot establish a single instant across stores or detect a
change that was undone. Use a consistent frozen backup and independent
verification before cutover.

The plan and each metadata message are limited to 8 MiB. The transfer uses
64 KiB pieces. Each Git tree allows 100,000 files, 8 MiB of names, 8 MiB of
packed refs, 8 MiB of expanded refs and 1 TiB of content. Each repository
allows 10,000 retained commits, 10,000 merge heads, 10,000 grants, 10,000
LFS links and 10,000 discussion files. LFS and attachments together may
reach 1 TiB. Each repository allows 200,000 discussion rows and 128 MiB
of encoded batches. A body or patch is at most 64 KiB before encoding.
The sender reads 128 rows per page. The receiver flushes staged rows
after a page reaches 2,048 rows or 1 MiB of input. The reviewed plan
also bounds the number of uploads and reported losses.
Apply keeps the size and memory limits during reinspection. The five-minute
alarm of `plan` does not run during `apply`. The socket idle limit is two
minutes. The command waits up to 30 minutes per reply. Git verification
uses the server's process and memory limits and a 30 minute budget per
tree. Allow room for the incoming trees, freshly built indexes, the current
upload even if already present, SQLite growth and the free-space reserve.
A space check cannot reserve blocks against other writers.

The server creates a fresh bare directory under a random storage key. Only
HEAD, valid loose and packed refs, loose objects and packs are accepted.
HEAD must agree with the default branch. The internal namespace
`refs/blood-source/` is reserved. The server rebuilds pack indexes, checks
object format, runs strict full Git verification and checks the types of
commits recorded by reviews and merge requests. It keeps those commits
under permanent `refs/blood-source/import/<oid>` refs. These extra refs are
intentional. In a local HTTP test, Git omitted them from the advertisement
and refused to fetch one by name. This does not make an object secret.
Each imported merge request also keeps its first head under
`refs/blood-source/heads/<number>/1`. A recorded commit already missing on the
old side is reported by id. It cannot be kept. A missing object needed
by a ref still fails verification. Pull refs retain their old names. Both sets
are recorded separately from ordinary refs so startup comparison sees no
push. A wiki follows the same checks as its repository.

### Publication, interruption and replay

Plans and imports here use protocol 3. If this source has already been
registered with protocol 2, the importer refuses to extend it. Existing
imports stay in place. Renaming a repository cannot change the source
registration. Use a fresh destination and a new plan for the complete
import, then verify the result before changing over.

A source id is bound to the product and the numbers and creation seconds
of the first two available accounts. These layouts supplied no reliable
non-secret installation UUID. These marks can coincide or change after a
restore or deletion. They are hints to find an existing mapping. A different
roster under the same marks stops the run. Check the source id before
continuing from a different backup. Never infer identity from a name or
email address.

Staging keys are recorded before receiving files. Each LFS upload goes
through the shared store with a temporary database reference that prevents
collection. The server syncs each upload and its destination directories,
then the temporary upload directory after the last move. It syncs every
file and directory in each Git tree, moves the tree into place and syncs
both parent directories. One transaction publishes the repository, wiki,
refs, discussion rows, grants, file links, hold and source mapping and
drops the temporary file references. It clears private scratch rows in
batches of 2,048 after commit. A restart can finish this without removing
the published directory. Only then does the server acknowledge the copy. A backup sees either the published
group or no group. A backup with staging rows can be restored. Startup
releases abandoned holds and queues the unpublished keys for normal
deletion. Doctor recognises those keys during a transfer. Existing backups
and live links still protect shared bytes.

Restart with the same plan. At most the interrupted repository, including
its wiki and LFS objects, needs to be transferred again. The command still
rechecks the source. The server compares the source digest and local
metadata, ordinary and retained refs and LFS links against the publication
record. The digest includes the validated discussion batches, grants,
file hashes and settings. Release and protection lists are read in pages
of 128 through the last row. For credentials only presence is recorded. Local changes to the corresponding rows invalidate the
receipt in the same transaction. Team membership, grants and permissions
are also checked against the last published team digest. A match needs no write. A changed or deleted repository is reported
and left alone. There is no update or deletion from a later source yet.
Repacking on the old side can change the file digest even with equal refs.

Import does not append ordinary events or create jobs, schedules or
mirrors. Imported webhooks and deploy keys are inactive. Actions are
off even if enabled on the source. A durable hold is checked by the
common Actions gate, including followers and schedules. Only explicitly
enabling Actions lifts the hold. Switching code or releases on leaves
it in place. Runs start at the current event boundary once code and
Actions are both on. Maintenance, packing and file cleanup continue with their
usual checks. Later integrations need their own explicit switch and a fresh
event boundary. They must never replay history.

### A streaming measurement

On 2026-12-28 on x86-64 Linux, I used the release binary, four processors
and a 15 GiB memory limit. Each trial applied one synthetic repository
with packed and loose objects, a wiki and a repeated byte pattern in one
LFS file, to a fresh running server. These are individual local runs with
warm files. Time includes the fresh inventory in apply. Peak resident
memory comes from wait4 for the command and VmHWM for the server process.
Git children and filesystem cache are separate.

| LFS file | Elapsed | Command peak | Server before | Server peak |
|---|---:|---:|---:|---:|
| 16 MiB | 0.655 s | 28,384 KiB | 31,992 KiB | 37,088 KiB |
| 256 MiB | 0.988 s | 29,664 KiB | 31,792 KiB | 36,820 KiB |

## Work still to do

* Keep historical files with each revision.
* Catch-up needs generation history and detection of rollback and reused
  ids. Recheck the local state under the repository lock before publishing
  any source change. Preserve local changes. Keep displaced commits before
  moving a visible ref. Never infer deletion from absence. Independent
  comparison is a separate project.

For later stages, a private upstream keeps its descendants private, even
when a later snapshot appears public. Catch-up must never widen access.
Compare previous creation evidence, old id sequences and generation history
to detect a restored source or a reused id. If lineage is unclear, stop
for reconciliation. Preserve the greatest number ever allocated locally or
on the source, including deleted records. Keep file holds for each owner
and each revision until no live row, backup or other attempt needs them.

Extend the hold checks to organisation work and whole-server scans as new
features arrive. Never derive a merge, closure or mention from old activity,
even when a hold ends. Treat historical checks and reviews as history only.
Check permissions and destinations again when a new integration starts.
Discard credentials, headers, URL user information and query parameters
from old addresses. Leave uncertain addresses unset. Require fresh keys,
credentials and verified addresses, including for joined people.
