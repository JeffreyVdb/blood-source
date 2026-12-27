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
- The copy of the database is checked before the backup gets its name.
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
ExecStart=/usr/local/bin/blood-source backup /srv/backup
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
30 3 * * * /usr/local/bin/blood-source backup /srv/backup
```

The exit code is 0 only when the backup is complete. Let something tell you when it is not.

Old backups are never deleted for you. This keeps the newest 30, and deletes nothing while there are fewer:

```sh
ls -d /srv/backup/blood-source-*Z | head -n -30 | xargs -r rm -r --
```

## Check a backup

```sh
blood-source backup verify /srv/backup/blood-source-20261227T093000123Z
```

It compares every file with the manifest. Then it restores the backup to a temporary place and looks at the result as a server would when it starts. The backup and your data directory are not changed.

The temporary place is beside the backup and needs as much space as the backup. `--tmp DIR` names another one, for example when the backup is on a disk that cannot be written.

The exit code is 0 for a good backup and 3 for one with problems, which are listed. With 1, the check itself could not be done. `--json` gives the same answer to scripts.

The hashes show damage. They do not show who made a backup: somebody who can write to it can change the manifest too.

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
- A directory with anything in it is refused, so nothing is overwritten.
- If a restore is cut short, the file `restore-unfinished` stays in the directory. The server refuses to start there. Delete everything in the directory and restore again.
- A backup of an older version is fine: the server brings the database up to date when it starts. A backup of a newer version is refused. Install that version first.

## What is not in a backup

- The configuration file, `/etc/blood-source/config.toml`. Copy it yourself.
- `snapshots/`, the copies the server makes before an update. The backup has the database itself.
- `tmp/` and `lock`, which mean nothing without the running server.

## Look for problems

```sh
blood-source doctor --backups /srv/backup
```

It changes nothing and works while the server runs. It looks at the data directory, the free space, the database, the newest snapshot, leftovers and Git. With `--backups` it also looks for the newest backup and for unfinished ones. The exit code is 3 when it finds a problem.

It reads the whole database, so it takes a while on a big one.
