# Backup and restore

`blood-source backup` copies everything while the server runs. The server does not have to stop, and nobody has to wait.

A copy on the same disk does not survive that disk. Keep backups on another disk or machine.

## Make a backup

```sh
mkdir -m 700 /srv/backup
blood-source backup /srv/backup
```

Run it as the user who runs the server. If your data is not in `/var/lib/blood-source` and your configuration file does not say where, add `--data DIR`.

This makes a new directory, named after the time in UTC:

```
/srv/backup/blood-source-20261227T093000123Z/
  manifest.json              what is in the backup, with the size and hash of every file
  manifest.sha256            the hash of manifest.json
  database/blood-source.db   the database
```

- Until everything is on disk, the name ends in `.partial`. A backup without that ending is complete.
- The database shows one moment. Everything saved before the backup began is in it.
- The copy of the database is checked before the backup gets its name, as `backup verify` does it. If the copy could not be restored, there is no backup, and the command fails.
- `/srv/backup` has to exist. So a disk that is not mounted is noticed, instead of the backup going to the wrong disk.
- If a backup is cut short, for example by a power cut, its `.partial` directory stays. The next backup names it. Delete it when no backup or check is running.

**A backup holds everything the server knows.** Only its owner can read it. Keep it that way when you copy it, and encrypt it if it goes to somebody else's machine.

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
ExecStart=/usr/local/bin/blood-source backup /srv/backup --keep 30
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
30 3 * * * /usr/local/bin/blood-source backup /srv/backup --keep 30
```

The exit code is 0 only when the backup is complete. Let something tell you when it is not.

## Delete old backups

Without `--keep`, no backup is ever deleted. `--keep 30` keeps the newest 30, counting the one just made:

```sh
blood-source backup /srv/backup --keep 30
```

- It deletes only after the new backup is complete. If the new one fails, all old ones stay.
- It deletes and counts only complete backups of the same installation that this version could restore: with the exact name, a manifest that `backup verify` accepts, and the files that the manifest lists, no more and no fewer. It does not read those files again, so run `backup verify` now and then.
- Everything else in the directory stays, also `.partial` directories and links.
- Several backups may go into the same directory at the same time. They take turns to finish. One that appears while another is being made counts, but is not deleted by it, so for a while there can be more than 30.
- For this, the empty file `.blood-source-backup.lock` is in the directory. Leave it there. If a backup cannot get the lock within 20 seconds, or the file system has no locks, the new backup is kept, nothing is deleted, and a warning says so.
- It lists what it deleted. If one cannot be deleted, it says so, and the new backup still counts.

Do not use a shell line with `ls` and `rm` for this. A strange name can make it delete the wrong thing.

## Check a backup

```sh
blood-source backup verify /srv/backup/blood-source-20261227T093000123Z
```

It compares every file with the manifest. Then it restores the backup to a temporary place and looks at the result as a server would when it starts. The backup and your data directory are not changed.

The temporary place is beside the backup and needs as much space as the backup. `--tmp DIR` names another one, for example when the backup is on a disk that cannot be written.

The exit code is 0 for a good backup and 3 for one with problems, which are listed. With 1, the check itself could not be done. `--json` gives the same answer to scripts.

The hashes show damage. They do not show who made a backup: somebody who can write to it can change the manifest too.

## If a backup is refused

`blood-source backup` refuses a database that is damaged, that this program could not restore, that has a second name in another place, or that belongs to another installation than the file `installation` says. Then there is no complete backup, but you may still want a copy of what is there:

1. Stop the server. A copy of a running database can be broken.
2. Copy the whole data directory, with every file in it. The `-wal` file beside the database can hold the last changes.

   ```sh
   cp -a /var/lib/blood-source /srv/backup/raw-copy
   ```

`restore` and `backup verify` do not accept such a copy. It is there so that nothing gets worse while you look for the reason.

## Restore

1. Stop the server.
2. Move the old data directory away, if there still is one. Do not delete it yet.

   ```sh
   mv /var/lib/blood-source /var/lib/blood-source.old
   ```

3. Restore into a new or empty directory, as the user who runs the server. That user has to be allowed to write to it, so create it first:

   ```sh
   install -d -m 700 -o blood-source -g blood-source /var/lib/blood-source
   sudo -u blood-source blood-source restore /srv/backup/blood-source-20261227T093000123Z
   ```

4. Look at the result, then start the server.

   ```sh
   sudo -u blood-source blood-source doctor
   ```

Good to know:

- The backup is checked before anything is written, and it is never changed.
- A directory with anything in it is refused, so nothing is overwritten. Only an unused `lock` of Blood Source may be there.
- A directory inside the backup is refused too.
- If a restore is cut short, the file `restore-unfinished` stays in the directory. The server refuses to start there. Delete everything in the directory and restore again.
- A backup of an older version is fine: the server brings the database up to date when it starts. A backup of a newer version is refused. Install that version first.

## If the database is gone

If the server says that the database is missing or empty, it does not start with a new one, because that would hide the loss.

1. Look whether a disk is not mounted. If so, mount it and start the server.
2. If somebody moved the database, stop the server and move it back, together with its `-wal` file if there is one.
3. Otherwise [restore](#restore) your newest backup into a new directory. Move the old directory away and keep all of it: a `-wal` file in it can hold the last changes. Never put a backup or a snapshot beside an old `-wal` file.

## What is not in a backup

- The configuration file, `/etc/blood-source/config.toml`. Copy it yourself.
- `snapshots/`, the copies the server makes before an update. The backup has the database itself.
- `tmp/` and `lock`, which mean nothing without the running server.
- `installation`, which holds the id that is also in the database. `restore` writes it.

## Look for problems

```sh
blood-source doctor --backups /srv/backup
```

It changes nothing and works while the server runs. It looks at the data directory, the free space, the database, the newest snapshot, leftovers and Git. With `--backups` it also looks for the newest backup and for unfinished ones. The exit code is 3 when it finds a problem.

It reads the whole database, so it takes a while on a big one.
