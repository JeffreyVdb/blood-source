# Planning a move to Blood Source

Only `plan` is available. It reads a local installation or a mounted backup.
It does not contact a server, change either installation or reserve a name.

```sh
blood-source import plan --from /mnt/old --config /mnt/settings/app.ini --data /srv/new --work /srv/plan
blood-source import plan --from /mnt/old --data /srv/new --json
```

Use the directory corresponding to `/var/lib/gitea` in the rootless images.
[The old layout](OLD-LAYOUT.md) explains how to recognise it and which
layouts have been tried. Give the old app.ini with `--config`. Without it the
command looks for `custom/conf/app.ini` below the old directory. Without either
it uses `data/gitea.db`, `git/repositories`, `git/lfs` and `data/attachments`
and assumes everything is private. With APP_DATA_PATH set and no explicit
attachment path, it looks in `attachments` under that directory. Simple local paths only. Absolute paths in
the file must be under the old APP_DATA_PATH. Use a single local filesystem
for the tree. Other databases and remote stores are outside this first version.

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
  automatic match by name or address. Private owners, restricted owners and
  uncertain sign-in requirements keep repositories private. Review even the
  others before making any public.
* A list of things that cannot yet be copied. Counts can overlap. An LFS object
  can belong to several repositories. A review has a timeline entry and can
  have line comments too. A release asset is counted separately from other
  attachments. Counts describe the source, including repositories with problems.
  Storage warnings use the migrations compiled into this binary, even with no
  destination database. A feature having storage does not mean it can be imported.
* A broken directory or missing upload is reported and the others are checked.
  The command checks for HEAD, refs and objects directories, refuses alternate
  stores, counts bytes without executing Git, and checks upload paths and
  lengths. It does **not** check the object graph, hash files, resolve every
  right or promise that a complete copy will succeed.
* Exit 0 means the inventory succeeded, 3 means inspect the reported problems
  and 1 means no plan could be made. Exit 2 is a usage error. With `--json`,
  `accounts` and `repositories` have the old id and a decision each.
  `checked_destination` says whether names were compared. `counts` pairs each
  kind with a number. `limits` and `problems` are sentences.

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
without touching the shared-memory file. A rollback journal stops it. It
compares device, inode, length, change and modification times of both names
before and after staging, then uses SQLite's backup API on the private pair.
It checks the source again after counting, including the relevant settings.
If it changed, the command discards that inventory and starts over, up to three attempts in all. After that use a consistent backup. A live plan is an
estimate. No lock joins Git and SQLite, and an independent file change can
escape the plan.

Choose a local directory with `--work DIR` if /tmp is in memory or too small.
The default is `/tmp/blood-source-import-UID`. Use a separate directory outside
both installations. Its parent must exist. Use a path without links through
directories controlled by you or root. A shared writable ancestor needs the
sticky bit. The command creates DIR with mode 0700 or checks that it is yours,
has that mode and is empty or marked by a previous plan. Only one plan can
lock that directory at a time. Snapshot files are 0600. They temporarily
contain everything in the database, including secrets. They are never sent
anywhere. The files are removed before the answer. After a kill, the next
plan using **the same --work directory** removes those files before trying again.
Only the directory and its marker remain. Use protected local temporary
storage. Unlinking files is no guarantee of physical erasure.

Before copying either database the command checks free space in DIR for twice
the sum of the database and WAL sizes, plus 1 MiB and 1/64 of the WAL for the
index. This allows for the backup growing with changes in the WAL. It does
not reserve space. Quotas, a sparse or damaged database, concurrent writes
elsewhere or SQLite working space can still cause a failure.

`snapshot_bytes` is the size of the source SQLite backup. Budget the main
file plus its WAL **plus** the backup at the same time. The destination
check reuses this space. `temporary_bytes` is the larger of those two sums.
Allow more for SQLite's WAL index and filesystem blocks. `file_bytes` counts
the logical sizes of the repository and wiki trees (including local metadata)
and valid uploads, once per LFS id or attachment UUID. A broken tree is left
out. This is an estimate of payload, not the space for a completed move.

| Limit in plan | Value |
|---|---:|
| Time for the command after opening the roots | 5 minutes, then the same clean-up as after a kill |
| Process address space (RLIMIT_AS) | 512 MiB or a smaller system limit |
| SQLite heap in this process | 128 MiB |
| Database and WAL | 16 GiB each |
| Snapshot file | 32 GiB or a smaller limit from the system |
| app.ini | 256 KiB |
| Accounts and repositories | 10,000 each |
| Attachment rows and LFS links | 100,000 each |
| Entries, depth and bytes per Git tree | 2 million, 48 levels, 64 TiB |

The database copy streams in 64 KiB pieces. The command holds bounded lists
of names, upload metadata and findings in addition to SQLite. It refuses
an inherited data or address space limit below 128 MiB. File storage on a
memory filesystem uses additional memory. One local x86-64 trial on 2026-12-28,
with 100,002 synthetic issues and 128 MiB of padding, took 0.182 s with
22,624 KiB maximum resident memory for a 136,163,328 byte database. The
trial used five small repository trees and no destination database.

## Design for the later copy

The following describes work still to be built. There is no `apply` command yet.

### Who reads, who writes

Keep the reader in the command. Give it a read-only, preferably immutable
source and access to the operator socket on the destination. Only the server
user or root can use that socket. The service unit needs no access to the
old files. Only `serve` writes to the destination. Use the existing framed
protocol, with a negotiated version and bounded frames. Accept no requests
from HTTP, the SSH socket or worker. Send only allowed fields and streamed
content, never the old database, login material, settings files, hooks or
Git configuration. Replace even a remote URL with a missing setting if it
could hold credentials. Import secret names without values. Check everything
again at the receiver, including rights, installation identity and limits.

### Which moment

There is no transaction spanning the old database and files. Prefer an
operator-supplied atomic filesystem snapshot covering the database with its
WAL, Git, wikis, LFS and attachments together. Check even that snapshot for
a push or upload caught midway. For a live trial, bracket the SQLite backup
with two complete manifests. Include stable row identities and digests, HEAD,
all loose and packed refs, object inventories, wiki trees, upload identifiers,
lengths and hashes. Reopen by name and check identities and digests after
streaming, then compare with a fresh database snapshot. Require every referenced
object and file, including the commits named only by reviews and merge requests.
Use a clean receiving repository with server-written settings and no hooks.
Verify object ids, packs and connectivity there. Compare manifests per
repository including its owner, rights and cross-repository dependencies.
Retry unstable groups a bounded number of times, then leave them untouched
and report them. A double read cannot prove that nothing changed and changed
back. For a final cutover require a consistent frozen backup or coordinated
filesystem snapshot and independent comparison. The importer never stops or
changes the old service.

### Recovery and the next run

Have the operator identify the source once with a persistent unique id.
Bind it to the destination installation. Use source id, kind and old numeric
id as the mapping key, never a path. Keep external ids, original numbers,
number high-water marks, dates and links. Stage each group privately under a
random storage key. Persist a manifest and resumable progress in the server
database. Checkpoint only synced files and verified chunks. On a restart,
recheck the manifest, source generation and bytes before reusing them.
A different generation needs a new plan. Incomplete groups remain invisible.

Sync files, rename on the same filesystem and sync directories before a single
transaction publishes the group, its mapping, destination version and source
digest. Acknowledge only after commit. A retry after a lost reply looks up the
committed key. A crash before publication leaves the old generation intact
and at worst a staged directory. Include staging and holds in doctor, backup
and cleanup rules before accepting data. Keep previous generations until the
normal retention period and all readers and backups have released them.
Allow room for the previous copy, new staging, indexes, SQLite growth and
free-space reserves. Never discard an older copy to make room.

On another run compare the source and local state independently to their last
committed baselines, including refs, settings, rights and deletions. If both
match, write nothing. Preserve local-only changes. Apply a source-only change
only after rechecking the local generation under the repository lock in the
publishing transaction. If both changed, or something disappeared or took an
old name, report the conflict and skip that repository. Do not advance its
baseline. Other independent repositories can proceed. Never infer deletion
from absence.

### Identity and background work

Keep unmatched identities in a separate historical principal table, keyed
by source and original id, with a display name and no authentication path,
verified addresses, roles, keys or tokens. Reserve their old names separately
from ordinary account creation and rename. Deleted posters can have only a
number or a name. Never infer ownership from that name. Only an explicit,
audited operator mapping can connect a principal to an existing person.
Do not grant administrator or organisation owner rights implicitly. Keep
unresolved owners and unsupported permissions private and inaccessible until
the mapping is approved.

Publish historical facts through a separate path. Never append ordinary
push, issue, release or review events, import tasks, deliveries, live runs,
automatic merge orders, timers, schedules, invitations, approval grants or
notifications. Historical activity has its own record. No consumer cursor
is moved past unrelated live events. Install a durable per-repository hold
in the same transaction. Check it at enqueue, claim and execution, in event
followers, start-up repairs, merge sweeps, scheduled scans, expiry, packing,
file cleanup, reference tracking, mirrors, search, mail, hooks and Actions.
Check a generation again before installing any result from a worker. For
shared jobs, skip held subjects and pin their data. Future job kinds must
pass the same gate. Refuse publication while an old job can still act.

Keep each external integration disabled until an authorised owner explicitly
enables it, supplies missing credentials and confirms rights. Record a fresh
event boundary then, compute future due times from that moment and never
replay history or missed schedules. Local maintenance may resume after
verification with new holds for all imported objects and files. Test restarts,
delayed claims, a full disk and old events after enabling before shipping this
path. Independent verification is a separate project.
