# Checking an import into Blood Source

Run this from a checkout with Python 3.11 or newer and Git. The program needs neither server. Use private, stopped copies on the same machine. Let no process change them during the comparison. The report names private repositories, people, refs and files. Keep it private too. Use a private local disk with enough room for both databases and a comparison index. Set `TMPDIR` to choose that disk.

```sh
umask 077
tools/compare-import --old old-data --config old-conf/app.ini --new new-data --choices choices.json --json > comparison.json
```

Leave out `--json` for text. Give the directory containing the old database, repositories, attachments and LFS files. For configuration the program looks for `app.ini`, `custom/conf/app.ini`, `conf/app.ini` or `gitea/conf/app.ini` there. Use `--config` for a separate file. Container paths are matched by suffix within the copy. Without the configuration the program cannot establish who had to sign in.

The optional choices file is for the checker. For example, to confirm that the old person maple and the new person ash are the same person, keep all repositories private and accept missing watches, use

```json
{"accounts": {"maple": "ash"}, "public": [], "omit": ["watches"]}
```

Include unchanged names too. Use `owners` for ownership transfers without joining authors, for example `{"owners":{"maple":"ash"}}`. For an organisation this names its new administrator. A `public` list names the only repositories that can stay public by their destination names. Without that field the checker expects the old visibility. A private repository, a limited owner or required sign-in always takes precedence. Set `with_rights` to false to reject restored memberships and collaborators, except for an organisation’s chosen owner. Email addresses never join accounts. An author recorded only by name cannot silently turn into an account. This check assumes a fresh destination. Pre-existing accounts, grants, tasks and deliveries may also be reported. Check each exception before accepting it.

## Reading the result

The program compares multisets, so that two identical comments still count twice. A changed record contributes one missing and one unexpected record. Each kind has counts and up to eight examples showing where to look and which fields changed. Each repository lists the outcome for each feature seen on either side.

The JSON field `verdicts` summarises each repository. A repository can be `same` with omissions accepted in `omit`. To accept a whole repository staying behind, give its destination name in `skip`, for example `{"skip":["maple/Sap"]}`. Its verdict is then `left out by choice`. Finding any of its records in the destination fails the check. Always read the installation-wide checks too. An account or organisation can change even when its repositories match.

- **same** means the checked fields match.
- **differs** means there was an unexpected record, a changed field or a failed check.
- **not brought over** counts missing records, including kinds Blood Source has nowhere to store.
- **not compared** gives a reason. An incomplete check always fails.

Exit 0 means every check passed or the choices explicitly accept missing records of that kind. Exit 1 means differences or incomplete checks. Exit 2 means the inputs could not be opened or understood. An omission does not excuse changed or extra records, a copied credential or an incomplete check.

## How it checks

Both SQLite files and any journals are copied into a private temporary directory before SQLite opens them. Git reads the object files through a temporary bare repository with a fresh configuration. The program enumerates refs, HEAD, object format and reachable objects, adding the commits named by merge requests, reviews, line comments, commit statuses and push events. It runs Git's full fsck on each destination repository and wiki. It refuses shallow repositories, alternate object stores, grafts and reftable. Files are read in 1 MiB chunks.

The report counts additional refs that keep old commits alive. A new `refs/blood-source/import/<oid>` must point directly to the commit named by its suffix in the old repository. A new `refs/blood-source/heads/<number>/1` must point to the old commit at `refs/pull/<number>/head`. Existing refs still have to match. For both repositories and wikis, the names and targets in `import_refs` must match the imported refs in Git in both directions. The first head generated for a merge request is checked separately. The checker compares the ancestry of these commits on both sides. Whether a running server advertises these refs to clients needs a separate clone and fetch check.

The database checks cover account profiles and email addresses, organisation roles, team membership and permissions per unit, collaborators, repository metadata and visibility, unit settings, authors, issue numbers and dates, discussions and their relationships, board positions, branch and tag rules, releases, topics, hooks and names of secrets. It compares attachment addresses, contents and their links to issues, comments or releases, and LFS hashes and repository membership. It checks for enabled automation, work records, deliveries, keys, credentials and unexpected grants. All repositories and wikis must have Actions on hold. The checker reports pushes, pending notification work, watches, conversation subscriptions and stars. The installation's own housekeeping schedules and built-in Actions account are expected. The checker also verifies each wiki's owner and full lookup key against its parent. Only the name used for logs can be shortened to fit the 100-character column.

For authors without a join, the checker compares the old name to the historical name. The associated account must be disabled and marked deleted, with no login key or administrator rights. An `original_author` from an earlier migration must retain a separate historical identity, even when a local person has the same name. The report counts repositories with earlier migration details without printing the old addresses.

Approvals, commit statuses and references between issues must be marked historical. A running server still needs to enforce that distinction when someone tries to merge. The checker counts references separately from the text that mentions them. It compares a line comment's reference by its parent review, the entry available on the destination timeline. It also distinguishes a push event from the record of which commits were pushed.

Board access is checked separately from code access. If the old board was disabled or had custom permissions, the checker expects the new board to be off. It counts any custom policy separately, since this check cannot establish which individual readers it allowed.

For protected branches and tags the checker expands teams into the people listed on the old server. It compares those people and counts the original team rules separately. A list of people stays fixed when the team changes. A deploy key must match by repository, name, public key, fingerprint, write permission and creation date. It must be disabled. Webhook addresses are checked separately from names, events, branch filters and delivery settings. An active webhook or a secret with a value fails the check.

The checker compares the relative priority of branch rules present on both sides. A missing rule is reported separately. Gaps in priority numbers do not affect the result.

Custom pictures are compared by account or repository and by a digest of the bytes. A new encoding counts as a difference. The checker cannot decide whether the two pictures look alike. A release file is checked by UUID, contents, metadata, repository and release tag. Two uploads with the same name still count twice. The separate check of release file names lets you verify planned renames without accepting a change to the contents.

A byte search checks regular files in the new directory for stored passwords, token hashes, personal key data, encrypted secrets, session data and configuration secrets. It neither decrypts values nor looks for transformed or compressed copies. It can flag coincidences. The check of background work covers persisted state. The database cannot show a message that was sent and then removed without a record. This version has no mail or notification history to compare. Permissions are compared as stored grants and visibility, without logging in as each user. Unknown comment types and custom unit permissions need inspection.

The checker counts unsupported kinds such as mirrors, keys that must be issued again, project metadata, old notifications and runs, watches and packages. It cannot verify package files against Blood Source yet. It does not compare caches, activity feeds, search indexes, rendered pictures, generated previews, logs or storage usage.

## Observations from stopped copies

I made the data through two local servers. Both official rootless images were selected by digest.

| Server | Image digest | SQLite version row |
|---|---|---|
| Forgejo 17.0.5 | `sha256:721c0b67b67233cb5055ecd9203867aeb96a55d6a40b9011636649ee709ca9c9` | 305 |
| Gitea 28.5.0 | `sha256:90653821ae0010ec43d8cc186521dc4a967f24c48b28cece3200468e5409da06` | 358 |

- Forgejo read its configuration in `custom/conf` under the data directory. Gitea used a separate configuration directory. Both put repositories under lower-case owner and repository names. A wiki sat beside its repository with the ending `.wiki.git`.
- Both put LFS object `abcdef…` in `lfs/ab/cd/ef…`. Blood Source keeps the whole digest as the file name. Attachments used two directories of one character each, then the whole UUID. Assets of releases were attachments too.
- Both accepted two files with the same name on a release. Deleting the tag through Git turned the release into a draft. Both kept custom pictures under `avatars` for people and organisations and `repo-avatars` for repositories. The flag `use_custom_avatar` distinguished uploads from automatically generated pictures.
- Deploy keys used a link to a public key of type 2. Mode 1 allowed reading and mode 2 allowed writing. The public key could include a comment. A team in a rule used its numeric id, separate from the people in the rule.
- The owner team had authority 4. A team's rights came from separate unit rows. Unit 2 held time and dependency settings, unit 3 merge methods. The two servers had different defaults for maintainer edits.
- Both kept the high-water mark in `issue_index.max_index`, shared by issues and merge requests. A milestone without a deadline had 253402214400. An open merge request already had a merge timestamp. Use `has_merged` to decide whether it counts.
- Comments included events. A close and reopen were types 2 and 1, an ordinary comment 0, a line comment 21 and the review event 22. Each side of a dependency got a row. A review had a commit even when it had no merge.
- References from issue text, comments and merge requests were types 3, 5 and 6. The target held the event. The issue history kept the initial text followed by the result of each edit. Blood Source keeps the previous text with the editor and date of the change. The old `issue_user` table tracked read and mention markers separately.
- Restoring issues and comments from an earlier export preserved `original_author` on both servers. The local poster could be a placeholder or the repository owner. A restore without merge requests could still leave their Git refs in place. The checker compares all such refs and checks merge heads separately for the requests that exist.
- Gitea kept pins in a separate table and had more fields for branch rules. Forgejo kept the pin order on the issue. Server times in the columns ending in `_unix` were seconds. Blood Source uses milliseconds.

The [single test](../tests/compare_import/run.py) rebuilds the old side from selected observations on the made-up Forgejo, with fixed dates, a generated commit and a marker made at run time. It creates the destination with Blood Source and fills it by hand. It checks the initial match, then changes one thing at a time.
