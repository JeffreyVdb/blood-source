# Install, upgrade, remove

**There is no release yet.** The first one comes after an independent security review. Until then, installing the server with `install.sh` says so and changes nothing, and what works today is [a container built from source](#in-a-container), or [building it yourself](../CONTRIBUTING.md#set-up). For the command line only or a runner, `install.sh --binary` and `install.sh --runner` can fetch the program from a trusted running server with `--from-server --server URL`.

| | Good for |
|---|---|
| [A container](#in-a-container) | Trying it out, or if you run other things in containers. Nothing but Docker or Podman is needed |
| [The script](#with-the-script) | A Linux server with systemd. One program, two services, Git over SSH on port 22 |
| [Command line only](#command-line-only) | Just the `blood-source` program for a user or script, without systemd or root |
| [Runners](#runners) | A Linux machine with Podman that runs Actions jobs |

Whichever you choose, the first start ends with a link that [creates the first administrator](SIGN-IN.md#the-first-administrator). Then set up [HTTPS](#https-with-a-proxy) and [backups](BACKUP.md). Keep backups as private as the server: they hold everything, also `secret-key`, which protects the secrets of webhooks, mirrors and Actions.

## Memory

For a small repository, a push and a fresh clone over HTTP followed by `git fsck` worked with all three service limits below. Each of four commits replaced a 1 MiB file with random bytes. The clone had the same final file. These measurements cover one operation at a time. Large repositories and concurrent use may need more memory.

| Machine size | Service limit tested with `systemd-run --user --scope` and no swap | Automatic data limit measured for `git receive-pack` |
|---|---|---|
| 1 GiB | 800 MiB | 400 MiB |
| 2 GiB | 1,600 MiB | 800 MiB |
| 4 GiB | 3,200 MiB | 1,600 MiB |

The service limits approximate the installer’s 80% setting. [What Git may use](GIT-AND-ACCOUNTS.md#what-git-may-use) explains the limits on simultaneous work and on each process.

## In a container

The public GitHub mirror provides the source checkout. CI builds and signed releases belong to [Blood Source](https://source.vandenborne.co/jeff/blood-source).

```sh
git clone https://github.com/JeffreyVdb/blood-source.git
cd blood-source
docker compose up --detach --wait
docker compose logs blood-source
```

The first time this builds the program, which takes a few minutes. The log ends with an address such as `http://localhost:3000/setup#P40X-203P-YGJG-7YJA-VDS5-64Y1`: open it and choose a name and a password. With Podman, `podman compose` or `podman-compose` works the same way. One container is enough: the server in it starts [its worker](#the-worker) by itself. That worker is then [not isolated from the server](BACKGROUND-WORK.md#what-the-isolation-gives).

Settings go into a file `.env` beside `compose.yaml`:

| Variable | Default | |
|---|---|---|
| `BLOOD_SOURCE_PORT` | `3000` | The port on your machine |
| `BLOOD_SOURCE_PUBLIC_URL` | `http://localhost:3000` | The address in the browser. Change it together with the port or when a proxy is in front |
| `BLOOD_SOURCE_BIND` | `127.0.0.1` | The address of your machine on which the ports answer. The server speaks HTTP, so do not open it to a network: use [a proxy](#https-with-a-proxy) |
| `BLOOD_SOURCE_HTTP_TRUSTED_PROXIES` | `none` | See [below](#a-proxy-in-front-of-the-container) |
| `COMPOSE_PROFILES=ssh` | not set | Git over SSH |
| `BLOOD_SOURCE_SSH_PORT` | `2222` | The port for Git over SSH |

Compose limits the server and its Git processes to 4 GiB together by default. Set `BLOOD_SOURCE_MEMORY=1600m` in `.env`, for example, to allow 1,600 MiB. Leave room on the host for the system and other services.

All other [settings](CONFIGURATION.md) work too: add their variables under `environment` in a `compose.override.yaml`. One that you may need is `BLOOD_SOURCE_WEBHOOKS_ALLOWED_HOSTS`: webhooks reach no [internal addresses](CONFIGURATION.md#webhooks) unless you name them there.

The server runs as an unprivileged user, on a root file system that it cannot change. The data is in the volume `blood-source_data`. `docker compose down` keeps it. **`docker compose down --volumes` deletes everything.**

### Git over SSH from the container

Put `COMPOSE_PROFILES=ssh` into `.env` and run `docker compose up --detach` again. The flag `--profile ssh` alone is not enough: the server reads the variable, too, and only then accepts SSH. This starts a second container of the same image with an sshd that knows only the user `git`. It asks the server whose key it is, through a socket in a volume that both share, as in [SSH.md](SSH.md). Its host keys are in a volume of their own, so they stay the same after an upgrade.

Like the web address, it answers on this machine only. To offer it to others, change its line under `ports`, or the variable `BLOOD_SOURCE_BIND` if both should be reachable.

On systems where SELinux separates containers from each other, such as Enterprise Linux and Fedora, this was not tested.

### A proxy in front of the container

A proxy passes on the address of each visitor in a header. By default the server ignores that header, so that nobody can fake an address. The price: behind a proxy all visitors look like one, and share the limit on wrong passwords.

If the port is published on `127.0.0.1` only, as it is by default, then only your own machine can connect, and you can trust that network. Ask for it and put it into `.env`:

```sh
docker network inspect blood-source_default --format '{{(index .IPAM.Config 0).Subnet}}'
podman network inspect blood-source_default --format '{{(index .Subnets 0).Subnet}}'
```

```
BLOOD_SOURCE_HTTP_TRUSTED_PROXIES=172.18.0.0/16
```

**Never do this when the port is open to others.** Docker and Podman can make strangers look as if they came from that network too, and then they choose their own address.

### Upgrade the container

The new version updates the database when it starts, and the old one refuses it afterwards. So the last step before that is a backup, made with the old version after the server has stopped: then it has everything that anybody pushed. The new version is built before that, while the server still runs.

```sh
docker tag "$(docker compose images --quiet | head -n 1)" localhost/blood-source:before &&
git pull &&
docker compose build &&
docker compose stop &&
BLOOD_SOURCE_IMAGE=localhost/blood-source:before docker compose run --rm --no-deps blood-source backup /var/backups/blood-source
```

The last command prints the name of the backup. Put that name into the first line. This checks the backup, and starts the new version if it is good:

```sh
backup=blood-source-20261227T093000123Z
BLOOD_SOURCE_IMAGE=localhost/blood-source:before docker compose run --rm --no-deps blood-source backup verify "/var/backups/blood-source/$backup" &&
docker compose up --detach --wait --force-recreate
```

If anything fails before the new version starts, go on with the old one, and nothing is lost: `docker tag localhost/blood-source:before localhost/blood-source`, then `docker compose up --detach --wait --force-recreate`.

The backup is in another volume on the same disk. Copy it to another machine with `docker compose cp blood-source:/var/backups/blood-source ./backups`.

**To go back**, restore the backup into a new volume and start the old version with that. The volume of the new version stays as it is, with whatever was pushed since. The name in the first line is again that of your backup.

```sh
backup=blood-source-20261227T093000123Z
docker compose down &&
docker tag localhost/blood-source:before localhost/blood-source &&
BLOOD_SOURCE_DATA_VOLUME=blood-source_data-before docker compose run --rm --no-deps blood-source restore "/var/backups/blood-source/$backup" &&
echo BLOOD_SOURCE_DATA_VOLUME=blood-source_data-before >> .env &&
docker compose up --detach --wait
```

From then on the line in `.env` says where the data is, so leave it there. The next upgrade goes as above. If you ever go back a second time, choose another name for the volume.

### The image

It is based on AlmaLinux 9 minimal, pinned by its digest. That has the C library, OpenSSL and a Git that is new enough to show large directories quickly (2.52), its Git needs no Perl, it runs on older processors, and our tests use the same system. With Git and sshd it takes about 60 MB compressed. Debian 13, Fedora 44 and Ubuntu 26.04 with the same packages were 80 to 90 MB when we compared them on 2026-12-27. The packages on top of the base are the newest at the time of the build.

`docker compose exec blood-source blood-source licences` prints the licences of what is in the program. Those of the system are in `/usr/share/licenses`.

Without compose:

```sh
podman build --tag localhost/blood-source .
podman run --detach --name blood-source --init --publish 127.0.0.1:3000:3000 \
    --volume blood-source-data:/var/lib/blood-source localhost/blood-source
podman logs blood-source
```

## HTTPS, with a proxy

The server speaks HTTP. Put a proxy in front of it that does HTTPS, on the same machine. With [Caddy](https://caddyserver.com), which gets its certificate by itself, this is the whole `Caddyfile`:

```
git.example.com {
    reverse_proxy 127.0.0.1:3000
}
```

Tell the server its address, or signing in does not work: `public_url = "https://git.example.com"` in `/etc/blood-source/config.toml`, or `BLOOD_SOURCE_PUBLIC_URL` in `.env` for the container. Then restart it. For a container, read about [trusted proxies](#a-proxy-in-front-of-the-container), too.

Any other proxy has to pass on the `Host` header, set `X-Forwarded-For`, allow bodies as large as your largest push, and wait at least a minute for an answer. [CONFIGURATION.md](CONFIGURATION.md#behind-a-proxy) has the details.

With Actions, keep the part of an address after the `?` out of the log of the proxy, or keep that log to yourself. Jobs send and fetch artifacts at addresses with a secret there, because the actions of GitHub ask for that. Each is for one artifact and ends by itself, those for reading after 10 minutes.

## With the script

***Not yet:** this section describes what happens once there is a release. Today, use [the container](#in-a-container).*

It needs Linux with systemd on x86-64 or arm64, glibc 2.34, Git 2.43 and OpenSSL 3 or newer: Debian 13, Ubuntu 24.04, Enterprise Linux 9 (AlmaLinux, Oracle Linux, Rocky, RHEL), or later ones. Tested are Debian 13, Ubuntu 24.04 and AlmaLinux 9.

The package `tzdata` is optional. Schedules of workflows that name a time zone need it; without it they can only use UTC. The container has it.

```sh
curl -fsSLO https://source.vandenborne.co/jeff/blood-source/releases/latest/download/install.sh
less install.sh
sudo bash install.sh
```

It looks at your machine first and says what is missing. Until everything is right, it changes nothing. Then it downloads a release and checks its signature and its SHA-256, installs it, starts it, and prints the link for the first administrator. `sudo bash install.sh --help` lists the options:

- `--public-url https://git.example.com` puts that address into the new configuration file.
- `--ssh` also sets up Git over SSH with the sshd of the machine, as [SSH.md](SSH.md) describes. It is off by default because it touches the way people log in. It asks sshd about the new settings before they are in place and again afterwards, and takes them back if they are not right. If it is cut short in between, the next run of the script puts them back first, whatever its options are.
- `--version 1.2.3` installs that release instead of the newest.
- `--from DIR` takes the files of a release from a directory, for machines without internet. You need `SHA256SUMS`, `SHA256SUMS.sig` and the archive for your machine. They are checked all the same.

| What it makes | |
|---|---|
| `/usr/bin/blood-source` | The program. sshd only runs programs in directories that belong to root alone, and `/usr/local` does not on every Debian |
| `/usr/lib/systemd/system/blood-source.service` | The service, from [contrib/systemd](../contrib/systemd/blood-source.service). Every upgrade replaces it |
| `/usr/lib/systemd/system/blood-source-worker.service` | [The worker](#the-worker), from [contrib/systemd](../contrib/systemd/blood-source-worker.service). The same goes for it |
| `/etc/blood-source/config.toml` | Your settings. It is never overwritten. Only `--ssh` adds lines at its end, once |
| `/var/lib/blood-source` | All data |
| `/var/backups/blood-source` | Backups from before upgrades |
| `/usr/lib/blood-source` | After an upgrade: the program from before |
| The users `blood-source` and `blood-source-worker`, and `git` with `--ssh` | The first is in the group of the second, and not the other way round |

The signature is made with an Ed25519 key of OpenSSH, whose public half is in the script. A machine in FIPS mode may refuse that kind of key. The script then stops; there is no option to go on without the check.

### Upgrade with the script

Get the new script and run it again, in the same way. It

1. gets and checks the new release, and lets it look at your settings and data without changing them,
2. makes a backup with the **old** program while the server runs, and checks it with `backup verify`,
3. stops the server and makes a second backup, so that nothing is missing that was pushed in between. [The worker](#the-worker) is stopped too,
4. puts the new program in place in one moment, starts it, and waits until it is ready.

If something goes wrong before step 4, the old version goes on as before. In our tests with small repositories nobody waited longer than a second or two for a push. With large ones the second backup takes longer, because it reads the packs of the first one again.

**The script never deletes a backup.** An upgrade makes two. They share the files that did not change, so each needs little space at first. `--backup-dir DIR` puts them on another disk; the directory above it has to exist, and it cannot be inside the data or the other way round. When you no longer need the old ones, `runuser -u blood-source -- blood-source backup /var/backups/blood-source --keep 5` makes one more and leaves the newest five. Give your nightly backups another directory, or their `--keep` counts and deletes these as well.

If the script is cut short, by a lost connection or a power cut, run it again. It finishes the job, whatever step it was at. Before that, it starts the server if the first run had left it stopped. Only one can run at a time. An older version than the one that is installed is refused.

The script also refuses to go on if the settings do not lead to the data that the running server uses, for example because somebody changed `data` and did not restart. If settings change in the middle of an upgrade, it stops, leaves the server stopped, and says so: with the wrong directory it would start as a new, empty server.

### Going back

If the new version does not become ready, the script changes nothing further. It says where the old program and the backup are, and prints the commands for going back. There are two cases, and if the old program cannot read the data for another reason, it says that instead:

- **The database was not updated yet.** Then the old program simply goes on, and nothing is lost.
- **It was.** The old program refuses a newer database, so the backup has to be restored. It has everything up to the moment the old server stopped. What people pushed or changed in the new version is not in it, which is why no program should decide this for you. The commands move the data away and do not delete it.

This is the second case. The script prints it with the real names in place of each `…`, so copy it from there and not from here:

```sh
(
set -e
systemctl disable --now blood-source blood-source-worker
install -d -m 700 -o blood-source -g blood-source /var/lib/blood-source.restored-…
runuser -u blood-source -- /usr/lib/blood-source/previous/…/blood-source restore --data /var/lib/blood-source.restored-… /var/backups/blood-source/blood-source-…
mv -T /var/lib/blood-source /var/lib/blood-source.moved-away-…
mv -T /var/lib/blood-source.restored-… /var/lib/blood-source
install -m 755 /usr/lib/blood-source/previous/…/blood-source /usr/bin/blood-source
install -m 644 /usr/lib/blood-source/previous/…/blood-source.service /usr/lib/systemd/system/blood-source.service
install -m 644 /usr/lib/blood-source/previous/…/blood-source-worker.service /usr/lib/systemd/system/blood-source-worker.service
systemctl daemon-reload
systemctl enable --now blood-source blood-source-worker
)
```

If the previous version had no worker yet, the commands printed by the script remove `blood-source-worker.service`, and so does the script when it goes back by itself.

Paste it as one piece. It stops at the first command that fails. Until the last line has run, the server does not start, also not at boot, so it can never start on an empty directory. If the restore fails, your data is still in its place.

### Remove it

```sh
sudo bash install.sh --uninstall
```

This removes the program, the services and the settings of sshd. The data, the backups, the configuration and the users stay, and it says where they are. Installing it again finds them. There is no option that deletes data. If you are sure that you want that, it is these places, and it cannot be undone: `/var/lib/blood-source`, `/var/backups/blood-source`, `/etc/blood-source`.

### The service

It takes away from the server everything it does not need: it can write to its data directory only, sees no home directories and no processes of others, has no capabilities, and cannot get any. `systemd-analyze security blood-source` gave 1.5, "OK", on all three systems. The filter permits `setpriority`, `ioprio_set` and `prlimit64` so the server can lower the priority of background Git and set limits for each child, and `fchown`, `fchownat` and `lchown` so it can give files to the group of the worker. Without a capability, that works for groups that it is in itself, and for no others. The service has no capabilities to raise hard limits. Keep `SystemCallErrorNumber=EPERM` so a refused call returns an error instead of ending the server. Pushes with their hooks, SSH, merging, maintenance and backups were tested with it.

- Your own changes: `systemctl edit blood-source`, and `systemctl edit blood-source-worker` for the worker. The script never touches these files.
- Data somewhere else: set `data` in the configuration file, and give the service the right to write there with `ReadWritePaths=/srv/blood-source`. Set it in the file and not with a variable or an option in the service: otherwise the script refuses to upgrade, because it would not know where the data is. The script puts that directory into the unit of the worker by itself; run it again after moving the data.
- The server and the worker keep other processes of their user from reading their memory. So the system writes no core dump of them either.
- `TasksMax=4096` is there because the server works out from that number how many requests it can answer at the same time, and some systems give a service so few that it would not start.
- `OOMPolicy=continue` keeps the server running when one Git process gets more memory than there is and the kernel ends it. Otherwise systemd would stop the whole service with it. It is not a guarantee: in 9 of 30 tries on the machines of CI the kernel ended the server too, a few milliseconds later, before the memory of the first process was free. Then `Restart=` starts it again.
- `MemoryMax=65%` is for the server and all its Gits together, in per cent of the memory of the machine, so that they cannot take it from other programs. With the 25% of the worker, a tenth is left for everything else. If other programs need more, set less: `MemoryMax=2G` in `systemctl edit blood-source`. Under load we measured 134 MB with the page cache of the server, and about 900 MB without: [BENCHMARK.md](BENCHMARK.md). Packing a very large repository can take more.

### The worker

**In a container or with no separate worker user, a mirror runs with all the server's rights.** Anyone who takes over Git through a hostile remote then has everything the server has, including the database, private repositories and secret key. Use a separate worker service for isolation. To disable [mirrors](MIRRORS.md) for everyone, set `mirrors.per_owner = 0` and restart the server.

All jobs of the worker service share one Linux user. A compromised worker can read the repositories opened for current jobs and request their sign-ins. The server hands out a sign-in only for an active, claimed order without a result. Closing access cannot take back an already open file or a sign-in already handed out. Use separate credentials limited to each remote repository. The service needs `memfd_create` to pass credentials to Git. Update both units with the program.

`blood-source-worker.service` is for work with what comes from other servers, such as mirrors. The server packs repositories itself, and works without this service. [BACKGROUND-WORK.md](BACKGROUND-WORK.md#the-worker) says how the two work together. The page `/admin/tasks` and `blood-source tasks list` show whether it is there and what it does. Its log is `journalctl -u blood-source-worker`.

- **It has a user of its own, `blood-source-worker`, because the server does not trust it.** [What that protects from](BACKGROUND-WORK.md#what-the-isolation-gives), and what not. The server is in the group of that user, so that it can let it read a repository for as long as a job is about it. Do not put `blood-source-worker` into the group `blood-source`, or into any other.
- **It is locked in** as the server is, and more: of the data it sees `work/` and `repositories/`, and it can write into `work/results/` only. `systemd-analyze security` gave 1.4, "OK".
- `worker.user` in the unit of the server (`BLOOD_SOURCE_WORKER_USER`) names it. With that, the server starts no worker by itself, and jobs fail as long as the service does not run.
- The server makes the directories. If they are missing, the worker does not start, and systemd tries again every five seconds.
- If you restore a backup or move the data by hand, stop both services first: the worker keeps the directories open that were there when it started.
- `MemoryMax=25%` is for the worker and its Git. `OOMScoreAdjust=300` makes the kernel end its work first if the machine runs out of memory.
- `CPUWeight=20` and `IOWeight=20` count only while others need the processor or the disk.
- Its settings come from the server. It cannot read the configuration file, which may hold secrets.
- **The directories above the data have to let it through.** For data in `/srv/blood-source`, others need the right to enter `/srv`.
- **Without the service it is not isolated.** If you have a unit of your own, use a container, or replace the program alone, the server starts a worker as its child when there is work. That one is the same user and can do what the server can.

### By hand

Build it, or unpack the archive of a release after checking it, and then do what the script does:

```sh
useradd --system --user-group --home-dir /var/lib/blood-source --no-create-home --shell /sbin/nologin blood-source
useradd --system --user-group --home-dir / --no-create-home --shell /sbin/nologin blood-source-worker
usermod -aG blood-source-worker blood-source
install -m 755 build/linux-x64/blood-source /usr/bin/blood-source
install -m 644 contrib/systemd/blood-source.service contrib/systemd/blood-source-worker.service /usr/lib/systemd/system/
systemctl daemon-reload
systemctl enable --now blood-source blood-source-worker
journalctl -u blood-source
```

To upgrade: `backup` and `backup verify` with the old program, stop both services, `backup` once more, replace the program and both units, start them. If the user `blood-source-worker` is not there yet, create it first with the second and third line above. The script does that by itself. For data in another directory, the unit of the server needs `ReadWritePaths=`; what the worker needs is in its unit. Keep the old program for going back.

## Command line only

In a directory only you can write to, download the script from a server you trust. Paste the code when asked. This installs only the program, without systemd or root.

```sh
curl -qfsS --proto '=https' https://git.example.com/api/blood-source/v1/runner/install.sh -o install.sh
less install.sh
bash install.sh --binary --from-server --server https://git.example.com --code-file -
```

The installer downloads directly only with `--from-server`. The `--server URL` option alone selects the server whose version to match with a signed release. For a direct download you trust the server for both the program and the checksum. Anyone on the way over plain HTTP can read the code and replace both. Use HTTPS outside loopback. Keep the code out of shell history and process lists with `--code-file -`.

It installs into `~/.local/bin`, or `/usr/local/bin` when run as root, or `--dir DIR`.

- `--from-server` (with `--server URL` and `--code CODE` or `--code-file FILE`) downloads the program from a Blood Source server over HTTPS (or loopback HTTP; `--allow-http` allows other plain HTTP hosts) and checks its SHA-256. The server can [offer both architectures](RUNNERS.md#serving-both-architectures).
- `--from DIR` installs from release files on disk (`SHA256SUMS`, `SHA256SUMS.sig` and the archive), checking the signature and SHA-256.
- `--version VERSION` chooses a release version once releases are published (there is no published signed release yet).
- `--binary --uninstall` removes the program from that directory. Both `--binary` and `--binary --uninstall` refuse to modify `/usr/bin/blood-source` when `blood-source.service` is installed.

## Runners

Use `install.sh --runner` to set up a machine that runs Actions jobs. [RUNNERS.md](RUNNERS.md#setting-up) has the command, its options, updating and removal.

## Updating

`blood-source update` updates a standalone command-line binary or a runner:

```sh
blood-source update --check
blood-source update
```

Options: `--check`, `--version VERSION`, `--from DIR`, `--from-server URL`, `--code CODE`, `--code-file FILE`, `--ca-file FILE`, `--runner`, `--yes`, `--force` and `--json`.

- For releases (and `--from DIR`), it verifies the OpenSSH Ed25519 signature (`SHA256SUMS.sig`) and the SHA-256 before replacing anything. A signature identifies who signed a release and does not tell you whether it is the newest. Until the program includes a release key, use `--from-server URL` with a server you trust.
- For `--from-server URL`, it downloads over HTTPS (or loopback HTTP for local testing) and verifies the SHA-256.
- It swaps the program atomically. Keep the program and its directory writable only by the installing user.
- Updating or installing an older command-line program or runner requires `--version VERSION`. The `--force` option only reinstalls the same version.
- It **refuses** to overwrite a systemd-managed server (`/usr/bin/blood-source` with `blood-source.service`), because upgrading the server needs the two-backup procedure in `install.sh`. Use [Upgrade with the script](#upgrade-with-the-script) for the server.
