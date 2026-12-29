# Backup and restore

`blood-source backup` copies the server's data while the server runs. The server does not have to stop, and nobody has to wait. Your configuration file is not in the copy: see [what is not in a backup](#what-is-not-in-a-backup).

A backup on the same disk is lost if that disk fails. Keep backups on another disk or machine.

## Make a backup

```sh
mkdir -m 700 /srv/backup
blood-source backup /srv/backup
```

Run it as the user who runs the server. If your data is not in `/var/lib/blood-source` and your configuration file does not say where, add `--data DIR`.

**S3 artifacts.** Run backup and doctor with the same settings as the server. A backup reads remote objects and checks their length and SHA-256. It reuses a verified copy from the previous backup when possible. Allow for download charges and enough space for every artifact. An unavailable object without a good local or previous copy makes the backup damaged. Check the report before relying on it. A normal `doctor` asks S3 for the size, while `doctor --full` downloads the contents.

Verification and restore work without the original bucket. Restored artifacts live on disk. Restore clears their links to S3 and pending uploads and deletions so the restored server cannot remove the original objects. Repository settings for future uploads stay in the database with their encrypted keys. The server configuration and its credentials file must be supplied separately.

This makes a new directory, named after the time in UTC:

```
/srv/backup/blood-source-20261227T093000123Z/
  manifest.json              what is in the backup, with the size and hash of every file
  manifest.sha256            the hash of manifest.json
  database/blood-source.db   the database
  secrets/secret-key         the key for what is encrypted in the database: secrets of webhooks, mirrors and Actions, and the key that signs commits
  repositories/ab/ab….git/   every repository and wiki, also deleted ones that can still be brought back
  logs/0/12.log              what job 12 printed
  artifacts/0/34             artifact 34 of a job
```

- Until everything is on disk, the name ends in `.partial`. A backup without that ending is complete.
- The database shows one moment. Everything saved before the backup began is in it.
- The copy of the database is checked before the backup gets its name: it must not be damaged, and this version of Blood Source must be able to restore it. Otherwise no backup is made, and the command fails.
- Each repository in it has every ref and every object that was there when the backup came to it, or that the database refers to. Pushes and clones go on. Only the server's own deleting of old files waits until the backup is done.
- After copying, Git checks each repository that changed since the last backup: everything that its refs lead to has to be there.
- The log of a job that runs has every line that the server had confirmed when the backup began, and perhaps more. Artifacts are in it once they have arrived whole. One that is still being sent is left out.
- `/srv/backup` has to exist. If the disk for backups is not mounted, the command fails, and the backup does not go to the wrong disk.
- If a backup is cut short, for example by a power cut, its `.partial` directory stays. The next backup says so, with its name. Delete it when no backup or check is running.

Each repository in a backup is one that Git can read, so `git clone /srv/backup/…/repositories/ab/ab….git` works without Blood Source. The names of the directories are in the table `repositories` of the database.

### Later backups take little space

Git never changes the large files of a repository, its packs. If the newest backup in the same directory has the same pack, the new backup gets another name for that file (a hard link) instead of a copy. The first backup is as large as your repositories. A later one adds the database and what is new, and all of a repository after the server has packed it as a whole, which it does at most once a week.

- **Each backup is complete.** You can delete any of them, and the others still have all of their files.
- **Damage to a shared pack damages every backup that shares it.** So each backup first reads the older copy to its end. If a byte is wrong, it copies the pack from the server again. Backups on one disk still do not replace a second disk or machine.
- **Never change a file in a backup.** Backups share packs, so that can change other backups too.
- When you copy backups to another place, tell the tool to keep hard links, as `rsync -aH` does. Otherwise each copy has its full size.
- If the file system has no hard links, every backup is a full copy.

Logs and artifacts do not change either once they are complete. They are linked in the same way, after the older copy was read to its end.

### If something is damaged

One damaged repository does not stop the backup of all others. The backup is made with what can still be read. The command names the repository and what is wrong, and the exit code is 3. As long as that is so, `--keep` deletes nothing: an older backup may have the repository whole. Such a backup does not count for `--keep` later either.

The same goes for a log or an artifact that is damaged or missing, and for the file `secret-key`, if it is missing or damaged and something in the database needs it. A backup without that key can be restored: all is there except the secrets of webhooks, mirrors and Actions. As long as they are in the database without their key, the server signs no commits. What it signed before still counts.

**A backup holds all of the server's data**, and the key for the secrets in it. Only its owner can read it. Keep it that way when you copy it, and encrypt it if it goes to somebody else's machine.

**Before an upgrade** `install.sh` makes backups by itself, in `/var/backups/blood-source`: see [INSTALL.md](INSTALL.md#upgrade-with-the-script). With the container you make one: see [there](INSTALL.md#upgrade-the-container). Neither replaces backups on another disk.

## Make one every night

Two files for systemd. Change the user and the paths to yours.

`/etc/systemd/system/blood-source-backup.service`:

```ini
[Unit]
Description=Back up Blood Source
RequiresMountsFor=/srv/backup

[Service]
Type=oneshot
User=blood-source
ExecStart=/usr/bin/blood-source backup /srv/backup --keep 30
```

`/etc/systemd/system/blood-source-backup.timer`:

```ini
[Unit]
Description=Back up Blood Source every night

[Timer]
OnCalendar=*-*-* 03:30:00
Persistent=true

[Install]
WantedBy=timers.target
```

```sh
systemctl enable --now blood-source-backup.timer
```

Or one line for cron:

```
30 3 * * * /usr/bin/blood-source backup /srv/backup --keep 30
```

The exit code is 0 only when the backup is complete and every repository in it is whole. Let your system tell you when it is not. With systemd, `OnFailure=` can start a unit that sends you a message. cron can mail what the command prints to the address in `MAILTO`.

## Delete old backups

Without `--keep`, no backup is ever deleted. `--keep 30` keeps the newest 30, counting the one just made:

```sh
blood-source backup /srv/backup --keep 30
```

- It deletes only after the new backup is complete. If the new backup fails, all old ones stay.
- It counts and deletes only complete backups of the same installation that this version could restore. Such a backup has a name that `backup` gives, a manifest that `backup verify` accepts, and exactly the files in that manifest. `--keep` does not check the content of those files, so run `backup verify` from time to time.
- Everything else in the directory stays, including `.partial` directories and links.
- Several backups can run into the same directory at the same time. They take turns to finish. If a backup appears while another one is being made, it counts, but the other one does not delete it. So for a while there can be more than 30.
- For this, `backup` keeps the empty file `.blood-source-backup.lock` in the directory. Leave it there. If a backup cannot lock it within 20 seconds, or if the file system has no locks, the new backup is kept, nothing is deleted, and a warning says so.
- It lists the backups it deleted. If it cannot delete one, it prints a warning. The new backup is still complete, and the exit code is 0.

Do not use a shell line with `ls` and `rm` for this. An unusual file name can make it delete the wrong files.

## Check a backup

```sh
blood-source backup verify /srv/backup/blood-source-20261227T093000123Z
```

It reads every file and compares it with the manifest. Then it restores the backup to a temporary place and looks at the result as a server would when it starts. Git reads every object of every repository, and the refs are compared with what the database says. Every line of every log is read, and the database says how many there have to be and which hash each artifact has. The backup and your data directory are not changed.

The temporary place is beside the backup. Packs, logs and artifacts are linked there, so it needs little more space than the database. On another file system it needs as much as the whole backup. `--tmp DIR` names another one, for example when the backup is on a read-only disk.

The exit code is 0 for a good backup and 3 for one with problems, which are listed. With 1, the check itself could not be done. `--json` gives the same answer to scripts.

The hashes show damage. They do not show who made a backup: somebody who can write to it can change the manifest too.

## If a backup is refused

`blood-source backup` refuses a database that is damaged, that this program could not restore, that has another hard link, or that does not belong to the installation that the file `installation` names. Then there is no complete backup, but you may still want a copy of what is there:

1. Stop the server. A copy made while the server writes can be damaged.
2. Copy the whole data directory, with every file in it. The `-wal` file next to the database can hold the last changes.

   ```sh
   cp -a /var/lib/blood-source /srv/backup/raw-copy
   ```

`restore` and `backup verify` do not accept such a copy. It keeps your data safe while you look for the cause.

## Restore

1. Stop the server, and keep it from starting at boot until you are done, or it could start on an empty directory: `systemctl disable --now blood-source blood-source-worker`. A version without the second service only has the first.
2. Move the old data directory away, if there still is one. Do not delete it yet.

   ```sh
   mv /var/lib/blood-source /var/lib/blood-source.old
   ```

3. Restore into a new or empty directory, as the user who runs the server. That user has to be allowed to write to it, so create it first:

   ```sh
   install -d -m 700 -o blood-source -g blood-source /var/lib/blood-source
   sudo -u blood-source blood-source restore /srv/backup/blood-source-20261227T093000123Z
   ```

4. Look for problems, then start the server: `systemctl enable --now blood-source blood-source-worker`.

   ```sh
   sudo -u blood-source blood-source doctor
   ```

   Start the server when `doctor` ends with "No problems found." Its exit code is then 0. If a line begins with `PROBLEM`, first follow the advice below it.

Good to know:

- The backup is checked before anything is written, and it is never changed.
- The restored files are copies. They share nothing with the backup.
- **Only restore a backup from a place that you trust.** Whoever can change a backup can change everything in it: accounts, rights, keys and code. The hashes in the manifest find damage, not intent, because whoever changes a file can change its hash as well. Backups are not signed.
- Git's settings in each repository are the one thing that is not taken over, because they can start programs. `restore` writes the server's own. Files that change how Git works, such as hooks, are refused. `doctor` says so if any of these appear later.
- What waits for its deletion [waits for its whole time again](BACKGROUND-WORK.md#what-is-deleted-for-its-age), because the server cannot tell how old the backup is from a clock that may be wrong.
- After the first start, the server writes the indexes that make repositories fast. Large repositories are slower until then.
- A directory with anything in it is refused, so nothing is overwritten. The only exception is a file `lock` that Blood Source left there and no process uses.
- A directory inside the backup is refused too.
- If a restore is cut short, the file `restore-unfinished` stays in the directory. The server refuses to start there. Delete everything in the directory and restore again.
- A backup of an older version is fine: the server brings the database up to date when it starts. A backup of a newer version is refused. Install that version first.

## If the database is gone

If the database is missing or empty, the server says so and does not start. It does not create a new database, because that would hide the loss.

1. Check whether a disk is not mounted. If so, mount it and start the server.
2. If somebody moved the database, stop the server and move it back, together with its `-wal` file if there is one.
3. Otherwise move the whole data directory away and keep it: a `-wal` file in it can hold the last changes. Then [restore](#restore) your newest backup into a new directory.
4. If you have no backup, create a new, empty data directory. Copy the newest file from `snapshots/` in the old directory into it, under the name `blood-source.db`. A snapshot is from before an update, so later changes are missing.

Never put a backup or a snapshot next to an old `-wal` file: the two do not belong together.

## What is not in a backup

- The configuration file, `/etc/blood-source/config.toml`. Copy it yourself.
- `snapshots/`, the copies of the database that the server makes before an update. The backup has the database itself.
- `tmp/` and `lock`, which Blood Source uses only while it is running.
- `artifacts/unfinished/`, artifacts that jobs were still sending.
- `packing/`, where repositories are packed, and `work/`, where the [worker](BACKGROUND-WORK.md#the-worker) has its jobs. A backup can run during both and is still complete without them. The work begins again after a restore.
- `cache/`, answers that took Git long to find. The server finds them again, and you can delete this directory at any time.
- Indexes over the packs of repositories, and the logs of refs. The server makes the indexes again.
- `installation`, a file with the id of the installation. The id is also in the database, and `restore` writes the file again.

## Large files

Files of [Git LFS](LARGE-FILES.md) are in the backup, below `large-files/`. The next backup in the same directory links those that are there already. If one is missing or damaged on the server, the backup says so, still includes everything else, and ends with exit code 3. `backup verify` compares each with its hash. New backups use format 5, which older versions of Blood Source do not read.

## Look for problems

```sh
blood-source doctor --backups /srv/backup
```

It changes nothing and works while the server runs. It looks at the data directory, the free space, the database, the files `installation` and `secret-key`, the newest snapshot, files left in `tmp/`, the repositories, the logs and artifacts of jobs, Git, and OpenSSL. With `--backups` it also looks for the newest backup and for unfinished ones. The exit code is 3 when it finds a problem.

For repositories it looks for directories that are missing or that nobody uses, refs that differ from what the database says, locks that a crash left, wrong modes and owners, maintenance that fails, and commits that are not counted. It also names tasks of the server that failed for good, and those that are late: `blood-source tasks list` shows them, and `blood-source tasks run NUMBER` tries one again. For jobs it looks for logs and artifacts that are missing, have another length than the database says, or belong to nothing. For large files it looks for those that are missing, have the wrong size, or belong to nobody.

`doctor --full` also lets Git read every object, and reads every log and artifact to its end, and compares every large file with its hash. That can take long.

It reads the whole database, so it takes a while on a big one.

## Maintenance

The server packs repositories in the background after enough pushes, and removes what is no longer needed. You do not have to do anything. To do it at once, for example after a large import:

```sh
blood-source maintenance run            # all repositories
blood-source maintenance run ann/site --full
```

- With `--full`, everything is packed anew, and what nobody needs any more goes. The server does this once a week by itself.
- What a deleted branch or a forced push replaced is kept for 30 days, also with `--full`.
- It needs free space for a while: up to the size of the repository. If there is too little, nothing is done, and `doctor` says so.
- While a backup runs, it waits and tries again later. The exit code is then 3.

The server also counts the commits that profiles show. If those numbers are wrong, for example after somebody changed a repository by hand, `blood-source activity rebuild [OWNER/NAME]` counts again.

## During an import

The database snapshot defines the published set. Git staging keys in
`import_staging` are invisible to readers and recognised by doctor. A
snapshot can include temporary large-file holds in `import_files`. Restored
servers release these and queue unpublished keys for normal removal during
startup. Pull and review refs in `import_refs` are checked along with the
push record. After a restore, review the source identity and plan again.
See [import](IMPORT.md) for the limits of resuming a copy.
