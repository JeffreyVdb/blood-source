# Runners

A runner is a machine that does the jobs of Actions. This page is for whoever sets one up and looks after it. [ACTIONS.md](ACTIONS.md) says how it works inside.

## Setting up

Open **Runners** in the settings of the repository, organisation or account that should use the machine, or in **Administration** for the whole server. Check the listed Linux architectures. Select **Get setup command and code**, run the command on the new machine and wait for **Runner code**. Paste the code and press Enter. The terminal hides what you type. Check the proposed limits and confirm. The machine appears on the same page. A code works once for an hour and approves the runner for the selected scope.

If you already have the matching executable, put it in a directory you trust, select **Use a local ./blood-source binary instead** and run the command there. Both paths use the same options. The command contains no registration code.

Only use a server you trust with root access. The server supplies the script and, for a direct download, both the program and its checksum. HTTPS authenticates the server. An unencrypted connection lets others read the code and replace the program and checksum.

In a directory only you can write to, download the installer and read it. Run it with `--runner` and paste the code at the prompt so it stays out of the shell history and process list.

```sh
curl -qfsS --proto '=https' https://git.example.com/api/blood-source/v1/runner/install.sh -o install.sh
less install.sh
sudo bash install.sh --runner --from-server --server https://git.example.com --code-file -
```

`install.sh --runner` needs a Linux machine and gets `blood-source` in one of three ways:

- from a signed release matching the server's version, once releases are published (there is no published signed release yet),
- from `--from DIR` on a machine without internet, checking `SHA256SUMS` and `SHA256SUMS.sig`, or
- directly from the Blood Source server only with `--from-server`, over HTTPS (or loopback HTTP for local testing) with SHA-256 verification for any [architecture it offers](#serving-both-architectures).

Until a release key is included, use `--from-server` as shown above. Once there is a release key, omit that option to verify a signed release. The command on the runners page follows this rule.

Downloading directly from the server requires `--code`, `--code-file FILE`, `--code-file -`, or an existing runner secret for that server. With a signed release or `--from DIR`, omitting the code lets the runner wait for an administrator to approve it. Use `--version VERSION` to explicitly select an older version. The script passes the setup options below to `blood-source runner setup`.

### With the binary directly

If you already have the binary of Blood Source of the same version as the server:

```sh
sudo ./blood-source runner setup --server https://git.example.com --code-file -
```

It first shows what it will do, and asks. It changes nothing if something is missing, and names the command that installs it. It also changes nothing if anything with one of its names is there already: an account, a group, a line in `/etc/subuid` or `/etc/subgid`, a unit or changes to one, a directory, or a table of nftables. It names what it found, and a person decides. It then sets everything up, tries to break out of a container, and only joins the server if every attempt is blocked. If the first setup fails, its changes are undone. Once setup has finished, a later failure leaves the installation in place. Running it again repairs and upgrades: the program is copied again, your changes to `runner.toml` stay, and jobs go on.

Setup keeps a copy of the program in `program/` under the data directory, usually `/var/lib/blood-source-runner/program/`. Where this page says `sudo blood-source runner …`, and `blood-source` is not in a directory of your `PATH`, write `sudo /var/lib/blood-source-runner/program/blood-source runner …`.

On a terminal, `--code-file -` reads one hidden line. For automation, pass a private file with `--code-file FILE`, or pipe the code on standard input with `--code-file - --yes`.

If you omit the code, a server administrator must approve the request at `/admin/runners` or run these commands on the server:

```sh
blood-source admin runner list
blood-source admin runner approve NUMBER
```

An administrator can also generate a code in advance with `blood-source admin runner code`. Avoid `--code CODE` on a shared machine because other people can read command arguments.

| Option | Usually | What |
|---|---|---|
| `--server URL` | looked for with Tailscale | The address of the server |
| `--name NAME` | the host name | What the server calls this machine |
| `--data-dir DIR` | `/var/lib/blood-source-runner` | Where the disks, program and service root go. Use a directory such as `/mnt/ci/runner` on the disk you want |
| `--disk SIZE` | a quarter of what is free, up to `60g` | For images, workspaces and caches. At least `3g`. It cannot be changed later. Logs get a disk beside it |
| `--memory SIZE`, `--cpus N` | half of the machine | For all jobs together. Give a size such as `8g` and a number such as `1.5`, or `all` for either |
| `--jobs N` | as many as have two processors and 4 GiB each | Jobs at once |
| `--refuse NETWORK` | | Keep jobs away from this network too. May be repeated |
| `--ca-file FILE` | | Trust these authorities for the server |
| `--yes`, `--no-wait` | | Do not ask, and do not wait for the administrator. The exit code is then 8 while the machine waits |

**Changing limits.** Run `sudo blood-source runner setup --memory 8g --cpus 4 --jobs 2` on the same machine. The runner keeps its registration, disks and secret. The new limits on all jobs together apply immediately, so wait for busy jobs to finish before lowering memory. Setup recalculates the number of jobs when you change memory or processors unless you give `--jobs`. If you edited `runner.toml`, setup leaves it alone. Change `slots` and the limits of individual jobs there yourself.

**Using the whole machine can slow it down.** `--cpus all` removes the processor quota. `--memory all` leaves the system 10% of physical memory or 512 MiB, whichever is more, and gives the rest to the runner and its jobs together. Swap stays off. Setup calculates the reserve again each time you run it. Jobs can still ask for smaller limits. If a job without a separate memory limit exhausts the shared allowance and the kernel kills the runner, systemd restarts it automatically.

**Choosing a directory.** Choose an empty directory or a new one with an existing parent. The directory and each parent up to `/` must belong to root, with no write permission for group or others and no symbolic links. For a new custom directory, use a local ext4, XFS or Btrfs disk that permits execution and set-user-ID programs. If a parent is listed in `/etc/fstab`, mount it before running setup, even if the entry has `nofail`. Give each runner a separate directory. For example, use `/mnt/ci/runner` on a disk mounted at `/mnt/ci`. Setup refuses shared roots such as `/mnt` and system directories such as `/var/lib` and its contents, except the default location.

Inside the service only the program and the two disks appear at their usual paths under `/var/lib/blood-source-runner`, even if the host keeps them under `/home`, `/srv` or `/mnt`. The rest of the chosen directory stays outside.

**Restoring storage.** Setup puts a random installation ID in both `setup.json` and `made-by-blood-source-runner-setup` in the data directory. Setup adds it to older installations on the next run. A restored disk image can have a different device number or file system UUID. Keep both files together with the original disks and directory structure. Removal checks the recorded parts individually and names any other files left in the directory.

Before disconnecting a drive by hand, stop the runner, jobs, fence and both mount units, wait until `sudo losetup --associated` with each of the two disk file paths prints nothing, then unmount the drive. Removal waits for the loop devices to release both files and reports any that stay busy.

**Moving to another disk.** Setup remembers the path in `setup.json`. You can leave `--data-dir` out on subsequent runs. Setup refuses to move the files or resize the disk for jobs. Wait for jobs to finish and logs to reach the server. Keep a copy of the program outside the directory, run `sudo blood-source runner remove`, then set up and register a new runner. Removal discards both disks and leaves a directory that was there before setup.

**Everybody who sees a run sees the name of its runner**, in a public repository also strangers. So choose one with `--name` if the host name should stay private. The address of the machine is only shown to administrators.

It needs systemd 254, Podman 4.9 and control groups version 2, or newer. Setup was tested on Ubuntu 24.04 (Podman 4.9.3, systemd 255) and on Arch Linux (Podman 6.2.1, systemd 263, Linux 7.3.11-arch1-2). The Arch guest used Netavark and aardvark-dns 2.1.0, passt 2026_12_23.4f22a85, crun 1.32 and nftables 1.1.7.

**SELinux.** On Fedora, install `policycoreutils-python-utils`, `policycoreutils` and `coreutils` for `semanage`, `restorecon` and `chcon`. Keep the usual container policy (`container-selinux`). Setup checks for the three commands before it changes the machine. The data disk must support SELinux labels.

Setup records file contexts for the program, the directories and links used by systemd and `pasta`, and the two roots of the network test. Only inside those two roots does it relabel existing contents. It applies the same labels in permissive mode. It installs no policy module.

Both network tests read the process label inside the container. On a machine with SELinux, the test requires `system_u:system_r:container_t:s0` with two private categories. Podman picks a pair for each job. Its steps, services and container actions use that pair, as do the workspace, named volumes and cache socket. A volume gets its categories on the first mount, even when a service uses it first.

Removal deletes only unchanged rules marked with this installation's ID. If setup recorded SELinux rules, removal checks that `semanage` can read them before it tells the server or stops any jobs. If SELinux was disabled after setup, enable it again with the original policy before removing the runner.

What is there afterwards with the usual name and data directory:

| What | Where |
|---|---|
| Account and group without password, shell or other groups, and 65,536 subordinate ids | `/etc/passwd`, `/etc/subuid`, `/etc/subgid` |
| `setup.json`, the record of what setup made. Settings, and the secret that the machine made itself. They belong to root, and the account may read them | `/etc/blood-source-runner/` |
| The program, and copies of `newuidmap` and `newgidmap` with one right each | `/var/lib/blood-source-runner/program/` |
| Two disks in files of fixed size: `home` for what jobs can fill, `state` for the state and the lines that the server has not got yet | `/var/lib/blood-source-runner/home.disk` and `state.disk` |
| `blood-source-runner.service`, the runner. `blood-source-runner-jobs.service`, which holds the processes of jobs. `blood_source_runner.slice` with the limits of both. `blood-source-runner-fence.service`, which loads the rules and watches them, as root. `blood-source-runner-storage.service` checks the installation ID and both disk files before two mount units mount the disks | `/etc/systemd/system/` |
| The table `inet blood_source_runner` | nftables |

### Finding the server with Tailscale

Tailscale is never needed. If server and machine are in one tailnet, setup finds the server without `--server`. The server needs its `public_url` for that. On the server, set

```toml
[runners]
discovery = "tailscale"
```

It then listens on port 3417 of its own address in the tailnet, or on another address of Tailscale that you write there. It answers two things: which server this is, and a request to join. It asks its own Tailscale who calls and answers nobody whom that does not know. The administrator sees the machine and its owner as Tailscale knows them, beside the name that the machine gave itself.

Being in the tailnet gives no rights. Setup shows what it found and asks before it uses it, and with `--yes` it only lists it. The machine still has to be approved, and after joining it speaks to the public address like every other runner. Blood Source runs `tailscale status` and `tailscale whois` and changes nothing in Tailscale.

## Serving both architectures

By default the server offers its running executable. An administrator can also publish the other native build from the **same commit**. For example, on an ARM64 server, use the verified `blood-source-linux-x64` artifact from [the same green CI run](CI.md#main). Set `runners.binaries` to an absolute directory such as `/usr/local/lib/blood-source/runners`. Keep that directory, its parents and files writable only by trusted administrators. Anyone who can replace both files can supply code that runs as root.

Place these files under that directory, replacing `COMMIT` with the exact short commit printed by the server’s `blood-source version --json`:

```text
COMMIT/linux-x64          the extracted blood-source executable
COMMIT/linux-x64.sha256   its SHA-256, 64 lowercase hexadecimal digits alone
```

On an x86-64 server use `linux-arm64` instead. Stage the files before starting the new server. Use atomic replacement, never edit a published file in place. At startup the server checks the ELF architecture, file size and checksum, then holds the file open until shutdown. An unavailable or invalid companion leaves the native download working. A build with no commit cannot publish a companion. The directory selects the commit, so the deployment must verify provenance. A checksum alone cannot do that.

## Reading the overview

The page checks for updates every 30 seconds while visible. A runner reports at most once every 30 seconds with its normal requests for work, including when all slots are occupied. An idle request can wait up to 50 seconds. The server keeps only the last sample in memory and stops showing it after three minutes. Older runners still work without reporting usage. Only people who can manage that runner see the readings.

- **Host CPU** counts logical CPUs. Its busy percentage covers the whole machine between two samples. The first sample has no percentage.
- **Host memory** shows Linux’s estimate of available memory and the total. The limits and current memory of the runner’s systemd slice cover the runner and its jobs together.
- **Job storage** measures the filesystem holding workspaces, excluding space reserved for root. Setup uses a dedicated disk. Images, caches and the cleanup reserve can remain after a job. On a manual installation other files on the same filesystem count too.
- **Job slots** compare running jobs with configured concurrency. A paused or offline runner cannot take work even if it has free slots.

## What protects the machine

Jobs run in containers without rights, of an account without rights. These are the walls around that account, for the day when a job gets out of its container.

- **The network.** Rules for the account and its subordinate ids refuse this machine at all its addresses, private, shared, link-local and multicast networks, their forms behind NAT64, and machines in the same network that have public addresses. Open are the internet, port 53 of the name servers in `/etc/resolv.conf`, and the address and port of the server. The rules are looked at before and after addresses are rewritten, so ports that Docker publishes are closed too. Images and actions are fetched by the same account, so `docker://10.0.0.1/x` is refused as well.
- **No rules, no jobs.** `blood-source-runner-fence.service` loads them as root before the runner starts, reads them back, and stays. Five times a second it asks the kernel whether anything in nftables changed, and then compares its table with what it loaded. If any part is missing or different, the runner and all jobs stand still until the table is whole again, which usually takes less than a second. They are stopped at a control group that belongs to root, so the account cannot start them again. The same happens when this service stops or crashes: nobody watches, so nothing runs. `sudo systemctl start blood-source-runner-fence` lets the jobs go on.
- **Between jobs.** Steps, services, builds and actions in containers share the network of their job. They reach services by name and can use the internet. Before any of them starts, the runner puts rules in the network namespace of rootless Podman that block traffic between bridges in both directions, for IPv4 and IPv6. If it cannot do that, the job fails.
- **The files.** The service has a root directory of its own with `/usr` and `/etc` to read, and its two disks to write. `/home`, `/root`, `/run` with the sockets of Docker, Podman, D-Bus and Tailscale, and the rest of `/var` are not there. Of the resolver of systemd only the two files with name servers are. Processes of others cannot be seen.
- **The disk.** Jobs fill `home` and nothing else. The lines of their logs are on `state`, so none is lost when `home` is full. `state` holds the logs of all jobs at their limit, and those of two jobs more. Its room is taken from the disk of the machine at setup and looked at again at every start, so a full machine does not lose logs. See [the disks](#the-disks).
- **Crashes.** No process of the runner or of a job leaves a file with its memory (`LimitCORE=0`). A program of the machine that collects crashes, such as Apport or systemd-coredump, is still told about them by the kernel, and has to respect that limit itself.
- **Limits** for all jobs together, on memory, processors and processes, and for each job inside of these. Processors and disk go to everybody else first.
- **Rights.** The most that any program of the service can ever get is to change its user and group ids, which rootless Podman needs.

`blood-source runner check` tests what a container can reach on the machine and in private networks, with both kinds of networks. The service does the same at every start and takes no jobs if one test fails. Run it yourself with `sudo blood-source runner check`, or with `--json`. It exits with 3 if anything is open. The rules between jobs are set up separately for each job.

A note that a connection closed without a byte and did not open again means the container saw it open once. One possible cause is that the program connecting the container to the network accepted it while the machine refused it. The check names the address and port so you can look into it. If even one byte arrives, the connection stays open for a quarter of a second, or a second connection opens, the check fails and says which happened.

If a socket error prevents the check from finishing, the runner refuses to start. Look for the address, port, operation and system error in `journalctl -u blood-source-runner`. On an installed runner, systemd tries again after two seconds and increases the delay to at most two minutes if the failure persists. During initial setup, an exit status of 8 after successful checks is expected. The service waits for setup to register the runner before it takes jobs.

## What does not

- **The kernel is shared.** A hole in it is a way out that none of this stops. For code of strangers take a machine that has nothing else on it.
- **Every site at the server’s address and port.** Jobs can reach the server. If a reverse proxy serves other sites at that same address and port, jobs can reach all of them too, with the runner machine’s own source address. Give Blood Source an address or a port of its own, or have the proxy ask for sign-in on private sites instead of trusting an address or a network. Give the runner the server’s public address. A site may show more at an address in a private network such as Tailscale.
- **Names of a private network can be looked up**, because the name servers are those of the machine. The addresses cannot be reached.
- **Your own public addresses elsewhere.** Only what is reached without a router counts as near. This also applies to routes through a gateway on an interface that has a default route without one. Another part of your IPv6 network behind the router does not, nor does a NAT64 with a prefix of its own. Add them with `--refuse`.
- **Abstract sockets of the machine**, which have a name and no file, can be reached by whoever gets out of a container, because the runner has to be in the network of the machine. Containers have a network of their own and do not see them. `ss --listening --family=unix` shows them with an `@`. Programs that use them have to look themselves at who calls.
- **What everybody may read** in `/etc` and `/usr` can be read by whoever gets out of a container.
- **NoNewPrivileges** is impossible, because `newuidmap` gets a right that its caller does not have. These options of systemd break rootless Podman and are left out: `PrivateDevices`, `ProtectKernelTunables`, `ProtectKernelLogs`, `ProtectHostname`, `ProtectControlGroups`, `ProcSubset=pid`, `RestrictSUIDSGID`. A filter of system calls is left out too: containers would inherit it.
- **About a fifth of a second** goes by between the loss of a rule and the moment in which jobs stand still.
- **Other rules of the machine** are not watched, only the table of the runner. No rule elsewhere can open what it refuses.
- **If the address of the server changes**, it is out of reach until the runner notices, which it does within a minute, and starts again. New name servers in `/etc/resolv.conf` need `sudo systemctl reload blood-source-runner`.
- **Jobs of the same runner** share an account. Whoever gets out of one container reaches the other jobs and the secret of the runner.

## Updating

If you chose `--data-dir`, substitute that directory for `/var/lib/blood-source-runner` in the commands below. The installer and `update --runner` read it from the record in `/etc`.

```sh
sudo /var/lib/blood-source-runner/program/blood-source update --from-server https://git.example.com
```

Until the program includes a release key, choose a trusted server explicitly with `--from-server URL`. The server supplies both the program and its checksum. For the server recorded at setup, the runner uses its saved secret. The server must [offer a binary for the runner’s architecture](#serving-both-architectures).

Use `--check` to see whether another version is available without changing anything. Once a release key is included, `update` uses signed releases by default and `--from DIR` reads one from disk.

Running jobs keep going while the runner service updates and restarts. See [INSTALL.md](INSTALL.md#updating) for all options and verification rules.

## Removing

```sh
sudo bash install.sh --runner --uninstall
```

Or run the installed program directly:

```sh
sudo /var/lib/blood-source-runner/program/blood-source runner remove
```

It says how much still runs, asks, ends the jobs, tells the server, and removes units, rules, disks, account, ids, settings and program. What can stop a removal is looked at first, before the server hears of it, so a removal that is refused changes nothing and jobs go on. If the server does not answer it says so, and the runner has to be removed there: `blood-source admin runner list` shows its number, and `blood-source admin runner remove NUMBER` removes it. It also cleans up after a setup or a removal that was cut short, at any point.

The server never takes the secret of a removed runner again. So the record says that a removal began before the server is told, and a setup after a removal that was cut short tells the server once more, makes a new secret and joins as a new runner. The same happens if an administrator removed the runner on the server and you run setup again. Both need a code or an approval, as the first time.

Only what setup made goes. Setup writes its plan into `/etc/blood-source-runner/setup.json` before it makes anything, and then notes each thing as made. The thing itself has to show it too: units and `containers.conf` by their first line, the secret by how it begins, `ca.pem` by its hash in the record, the account by its number or its description, the table by its comment, the data directory by a file in it, the group and the subordinate ids by the numbers in the plan. Only `runner.toml` may be changed as you like once setup has made it. Everything else with the same name stays, and the command names it. That includes files that somebody put beside those of the runner, and changes to its units. As long as they are there, a new setup refuses to begin.

- **If a file that setup made was replaced or lost its first line**, setup changes nothing and names it. If somebody needs the file, move it away. If it is only damaged, delete it and run setup again, which writes a new one. `runner remove` leaves such a file where it is. To replace a changed `ca.pem`, move it aside and use `--ca-file`.
- **If the data directory lost the file `made-by-blood-source-runner-setup`**, check that the original disk is mounted and restore the original file from backup.
- **If the unit for one of the disks was replaced while the disk is mounted**, the command changes nothing, and says what to unmount.
- **If somebody gave the account more subordinate ids**, the command changes nothing and names the lines, because they would go with the account.
- **If the recorded disk is missing**, startup, setup and removal stop. Mount the original disk and start the service again. For a separate disk, add its mount to `/etc/fstab` so systemd can mount it at boot. If the disk is permanently lost, use a separate copy of the program and run `sudo blood-source runner remove --forget-data`. This requires the setup record and both runner mounts to be inactive. It leaves the entire data directory, including privileged helpers. Keep that disk out of use until you have removed those files.
- **If `setup.json` is missing or damaged and the units identify a custom directory**, the command names it and stops. Restore the original record before removing the runner.
- **With the usual directory and a missing or damaged record**, setup changes nothing, and `runner remove` takes only what shows by itself that it is from setup. For the rest it names what a person has to look at: usually the lines in `/etc/subuid` and `/etc/subgid`, the group with the same name as the account, and an empty directory in `/etc`. If removal cannot tell who made that group, give it another name first. Otherwise `userdel` could remove it with the account.
- **Installations of versions before this record** are repaired and removed in the same way. Those versions took over a group, subordinate ids or units for disks that had the same name. Nobody can tell that afterwards, so a group with the name and number of the account goes with it.

## The disks

Both are files of fixed size in the data directory, with a file system in each. The roots of both, `home` and `state`, belong to root (0755). Only root can change which directories systemd mounts. Setup gives the runner its own directories inside them (0700), including `home/tmp` for temporary files, `state/shm` for shared memory and `state/run` for Podman. The self-test writes `state/runner/check.json` and keeps the boot ID in `state/runner/boot`.

| | `home.disk` | `state.disk` |
|---|---|---|
| Size | `--disk` | 512 MiB plus 320 MiB per job, counting at least two jobs and adding two more |
| Room on the machine | Only what is used | All of it, from the beginning |
| Holds | Images, workspaces, caches | State, and lines that the server has not got yet |

**When a job fills `home`.** Podman has to write down how a command in a container ended. Its database and its files about containers are therefore on `state`, in `runner/podman`, with links from where Podman looks for them. A step that filled `home` ends as it would otherwise. The few files of Podman that a container can write to, such as its `/etc/hosts`, are on `home`. The runner makes these links at a start when no job, container or volume is there.

To remove a container, Podman also writes to `home`. So the runner keeps 128 MiB of `home` in the file `runner/reserve`, which no job can see. When less than 64 MiB are free and a job is over, the runner first ends the containers of that job and deletes what they wrote, both without Podman's database. Then it gives up the reserve, has Podman remove the rest, and makes the reserve again. The reserve counts only if the disk really holds that room for it, so one with holes is filled up. If there is none, the log says so with the reason, and says when it is there again. A start does the same for everything that jobs of before left, so a full `home` does not need a person.

**When something of a job cannot be removed**, on a full disk or for any other reason, such as a list of containers in Podman's storage that cannot be read, the job keeps its place among those that run at the same time. The runner tries again until all of it is gone: at once, then after rests of 5 seconds, 10 seconds and so on up to 5 minutes, also after a new start. Each try that fails is in the log with the reason. With all places taken like that, no new job begins.

`home` can take 60 GB, and mostly has much less in it, so its room is not reserved. If the disk of the machine gets full, jobs fail. Then make room and start the machine again. Nothing in it needs to be kept: if it does not work after that, `runner remove` and `runner setup` make a new one.

`--jobs` can grow later. The disk has room for two more jobs than at the first setup, or four jobs if you began with one. Above that number, setup gives the log of each job less, so that all still fit. It writes that as `limits.log` into the settings, unless you changed them.

On btrfs, a snapshot of the data directory needs new room for what is written after it, also for `state.disk`.

## Upgrading

Copy the new program and run `sudo ./blood-source runner setup`. If the runner owns the roots of the disks, setup stops and disables the service that takes new jobs. Jobs already running go on in their own unit. Setup gives both roots to root, checks each directory, moves the boot ID so that running jobs keep their temporary files, then enables and starts the service. Workspaces, Podman storage and log lines waiting for the server stay in place.

If interrupted, run the same command again. Setup removes the old check report in `state/check.json`. Move any personal files out of the roots of both disks before upgrading, since those directories become readable by other accounts.

If setup refuses the conversion, leave the runner stopped. Jobs already running still see the old mounts. Stop them with `sudo systemctl stop blood-source-runner-jobs.service` before inspecting the paths that setup named. Move aside a link or file where a directory should be and restore the original directory. Keep `state/runner` with its jobs and unsent logs. If both `state/boot` and `state/runner/boot` exist, move the latter aside so setup can move the old boot ID into place. Run setup again to finish the upgrade.

### From a version without the rules' own service

Setup also adds `blood-source-runner-fence.service`, completes the record, reserves the room of `state.disk`, and narrows what the account may do with control groups. If there is no room to reserve, it says so and goes on as before. The new limits of `blood-source-runner-jobs.service` count after the next start of the machine, because that unit is not restarted while jobs run.

A runner that a full `home` has stopped (its log says "Podman does not work: … database or disk is full") goes on after that setup by itself: the new program frees the room when it starts. The reserve is made then too. Podman's records move at the first start of the service without a job, so run `sudo systemctl restart blood-source-runner` once when none runs.

## Without setup

`blood-source runner run --config FILE` works without all of this, in a session or a unit of your own. Then nothing keeps a job away from the machine at `host.containers.internal` or from private networks, and only the limits of single jobs hold. Use it for jobs that you trust. A unit needs `KillMode=process` and `Delegate=cpu memory pids`.

It needs Podman 4.9 or newer without root and with netavark, `nft` (the package `nftables`) to keep jobs apart, Git 2.32 or newer, and an account with subordinate ids. The usual image takes more than 1 GB, and images, actions and caches together up to 55 GB with the usual settings.

## Settings

A TOML file, `/etc/blood-source-runner/runner.toml` after setup. `sudo systemctl restart blood-source-runner` makes the service read it. Unknown keys are mistakes, and all mistakes are shown at once.

```toml
server = "https://git.example.com"
secret_file = "/etc/blood-source-runner/secret"
slots = 2

[labels]
ubuntu-latest = "docker.io/library/node:24-bookworm"
small = "docker.io/library/alpine:3.22"

[limits]
memory = "8g"
processors = 4
```

| Key | If it is missing | What |
|---|---|---|
| `server` | needed | The address of the server |
| `secret_file` | needed | The file with the secret of this runner, `bs_run_…`. Only root and the account of the runner may read it |
| `name` | the name of the machine | What logs call it |
| `directory` | `/var/lib/blood-source-runner` | Jobs, actions and caches. It belongs to the account alone |
| `workspaces` | in `directory` | Where jobs work. Setup puts it on the disk that they may fill |
| `ca_file` | that of the system | Certificates to trust for the server |
| `slots` | 1 | How many jobs at once, up to 64 |
| `[labels]` | `ubuntu-latest`, `ubuntu-24.04` and `docker`, all with `docker.io/library/node:24-bookworm` | Each label with its image. Whoever names one names all |
| `limits.memory` | `"4g"` | For each job, and once more for its services and for an image that it builds. Without swap. `"all"` sets no separate memory limit for a job |
| `limits.processors` | 2 | Also parts, such as 1.5, or `"all"` for no separate quota |
| `limits.processes` | 2048 | |
| `limits.minutes` | 360 | Longest time of a job. A workflow can only ask for less |
| `limits.log` | `"256m"` | What a job may print, counted as it is written to the disk of the runner. There a line has about 20 bytes more, and a control character takes six. Setup writes less if the disk for logs is too small for that. The rest is dropped, and the job goes on. All that one job can put on the disk for the state is this and 64 MB more |
| `limits.enforce` | true | Whether to refuse to work where limits do not hold |
| `podman.program` | `/usr/bin/podman` | |
| `podman.root`, `podman.runroot` | those of the account | Storage of its own |
| `podman.cgroup_manager` | what Podman takes | `systemd` or `cgroupfs` |
| `podman.images_size` | `"40g"` | Above this, images that nobody used for the longest time go. Only those that the runner fetched, and none that a job needs now |
| `actions.default_url` | `https://github.com` | Where `uses: owner/name@ref` is |
| `actions.git` | `/usr/bin/git` | |
| `actions.size` | `"5g"` | All repositories of actions |
| `caches.size` | `"10g"` | All caches of all repositories |
| `caches.repository_size` | `"5g"` | Those of one repository, the most that one cache may have, and the most for all that are being saved at the same time |

The sizes for images and actions are looked at when the service starts and every 10 minutes, also while jobs run, so they can be more for a while. Caches are looked at whenever one is saved: together with those that are being saved they take at most `caches.size` and `caches.repository_size` added up. A repository has at most 1,000 caches, and all together 10,000. Nothing limits what one job writes into its workspace, except the disk that setup made for all of them.

## Images for labels

`runs-on: ubuntu-latest` does not get the machine of GitHub with its hundreds of programs. It gets the image behind the label: the usual one is Debian with Node.js, Git, Python and a C compiler.

- An image needs nothing special. For JavaScript actions it needs Node.js. If that is missing or too old, the runner mounts the one of the usual image beside it.
- `actions/checkout` needs `git` in the image.
- Steps run as the user of the image, and the workspace belongs to that one. An image of your own with a user that is not root needs nothing more for that. [`contrib/ci/Containerfile`](../contrib/ci/Containerfile) is an example: the image in which this project tests itself.
- The registry is asked for a newer one every 12 hours. If it does not answer, the copy that is there is used.
- For images from a private registry, Podman reads `.config/containers/auth.json` in the `home` disk under the data directory. Only images for labels use that. Workflows bring their own `credentials:`.
- An image called `localhost/…` is one that is built on the machine, and nobody asks a registry for it. That works for a runner without setup, whose account can run `podman build`. Every workflow can name such an image, so put no secrets into it.

## What a workflow can ask of a container

`container:` and `services:` take `image`, `credentials`, `env`, `ports`, `volumes` and `options`; services also `entrypoint` and `command`.

- **`options:`** only these: `--health-cmd`, `--health-interval`, `--health-timeout`, `--health-start-period`, `--health-retries`, `--no-healthcheck`, `--memory`, `--cpus`, `--pids-limit`, `--shm-size`, `--ulimit`, `--user`, `--hostname`, `--env`, `--workdir`, `--tmpfs`, `--add-host`, `--read-only`, `--init`. Everything else fails the job with a sentence that says why. No setting allows `--privileged`, devices, or directories of the machine.
- **Limits** can only become smaller. All services of a job together have the limits of one job, next to those of the job itself.
- **No secrets** in any of it, except in `env:`. Podman gets the rest as arguments, which everybody on the machine can read, so a job with a secret there fails and says where it is.
- **`volumes:`** are names, and last as long as the job.
- **`ports:`** are ports on the `localhost` of the job, never of the machine.

**Images come from registries only.** Every `podman pull`, `run` and `build` for a job gets a policy that refuses files, directories and the storage of the machine, however a Dockerfile puts the name together. What the policy of the machine (`policy.json`) says about registries still counts, such as signatures that you ask for. A `RUN` with a network other than its own fails too. One that a base image brings with `ONBUILD` is not seen.

**Building the image of an action** is held to the limits of the job, in a control group of its own beside the container of the job. If that cannot be made, the job fails, unless `limits.enforce` is false.

## What stays, and what goes

After each job its containers, volumes, networks and directory go, and so do the images that it built, with every layer, and caches that it did not finish. The same goes for a job that was cancelled or killed. What a crash left behind goes at the next start. Images that were fetched, also those that a Dockerfile names, stay until the space is needed.

A process that a step leaves behind can live until the job ends, also in a step that was cancelled or took too long: if it began a session of its own (`setsid`, or a daemon), the runner does not know which step it came from. It ends with the container of the job. Everything in Podman has the label `org.blood-source.runner`, and the runner removes only what has its own.

Nothing here needs a backup. If the whole directory is lost, so are the caches, and jobs that ran are reported as lost by the server after 10 minutes.

## If something does not work

| What you see | Why |
|---|---|
| `Podman cannot hold containers to their limits here` at the start, or `This machine does not enforce the limits of containers` in a job | The control groups are not delegated. After setup, run it again. Otherwise use `Delegate=` as above, or for a session `loginctl enable-linger`. `podman info --format '{{.Host.CgroupControllers}}'` has to name `cpu memory pids`. If it does and jobs still fail, set `podman.cgroup_manager` to what your system uses |
| `netavark: No such file or directory` | Netavark is there, but `iptables` or `nft` is not |
| `The network of the job cannot be kept apart from other jobs` | The runner needs `podman unshare --rootless-netns` and `nft` inside that namespace. The rest of the message says what failed. The rules go in `inet blood_source_jobs` there and disappear with the namespace |
| `The isolation checks failed, so this machine cannot be a runner` | The self-test found something open and names it. `sudo blood-source runner setup` repairs what setup made |
| `Another runner works in …` | Two services have the same `directory` |
| `No jobs at the moment why=…` in the log | The server is away or refuses this runner. It asks again, more slowly each time, until it waits 30 seconds between two attempts |
| `Job 7 is over and keeps its place, because not everything of it could be removed` in the log | What follows is the reason, mostly from Podman. The runner tries again by itself, at the latest after 5 minutes |
| `There is no reserve for cleaning up a full disk why=…` in the log | The disk for jobs is nearly full, or its file system cannot reserve room. The runner looks again every 3 seconds. Without the reserve a full disk is still cleaned up, but Podman can fail until other jobs leave room |
| A job ends with `The runner was interrupted while this job ran` | Its process was killed, or the machine went down. The job is not begun again by itself, because nobody can know what it did already. Run it again |

### Checking Fedora by hand

Use a disposable KVM guest. We used Fedora Cloud Base Generic 45-1.4 x86-64, Podman 6.1.3 and systemd 262. Download the image and signed CHECKSUM from [Fedora Cloud](https://fedoraproject.org/cloud/download). Check the signing key against [Fedora's fingerprints](https://fedoraproject.org/security/), verify the signature with `gpgv` and check the image with `sha256sum --check --ignore-missing` on the verified text.

1. Follow the QEMU command in [check_vm.py](../scripts/lib/check_vm.py) with a fresh overlay, a cloud-init SSH key and a second empty disk. Omit `-no-reboot`. Inside the guest install the packages above and `podman git nftables passt audit tar`. Check that `getenforce` says `Enforcing` and save `sudo semanage fcontext -l -C`.
2. With the binaries, test files and Alpine archive from the runner setup suite in the guest, run `TMPDIR=/var/tmp BLOOD_SOURCE_TEST_ROOT=1 python3 tests/runner_setup/run.py build/blood-source DataDirectory.test_interrupted_labels DataDirectory.test_custom_directory`. This covers a kill after labelling and an ordinary start after stopping the runner, jobs and fence.
3. Join a test server with the usual directory. Repeat setup, run `sudo blood-source runner check` and run two jobs together with the same volume name. Have a service write a file that its job reads. Check the service reply and restore a saved cache. Compare `cat /proc/self/attr/current` in each job with `ls -Zd` on its volume's `_data` directory. Each volume should have its job's pair. In the guest, bind one volume read-only without relabelling it to a test container with the other pair. Check that SELinux refuses the read. Remove the runner.
4. Mount the second disk through `/etc/fstab`. Set up with `--data-dir` there, reboot, run a job and remove the runner. Compare the local file contexts with the saved list. Check `getenforce` again and inspect `sudo ausearch -m avc`. On Fedora 45, `pasta_t` was denied `getattr` on the state file system (`fs_t`) when it called `fstatfs`. Both networks worked without granting that permission. Discard the guest and its disks.

## Safety

- A container is a wall with the kernel of the machine behind it. For code of strangers take a virtual machine that has nothing else on it.
- Whoever can start a workflow can print the secrets that it gets. Masking is against accidents.
- No secret is left out without a word. If a job has more than the runner can hide (4 million forms or 256 MiB, where each line of a secret has several), it fails before its first step. If it asks for too much with `::add-mask::` (200,000 forms or 32 MiB), it ends there.
- A secret of one or two characters is not masked. A longer secret with several lines of only one or two characters each is hidden as a whole. Each such line is also hidden when it stands alone in the log, even with spaces around it.
- Secrets reach a job through pipes. They stand in no argument and in no file, except the secrets that a workflow gives to a service: those are in the storage of Podman, which only the account can read, until the job is over.
- The token of a job is in its directory until the server knows how the job ended. It works only for that job.
