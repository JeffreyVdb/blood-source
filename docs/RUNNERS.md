# Runners

A runner is a machine that does the jobs of Actions. This page is for whoever sets one up and looks after it. [ACTIONS.md](ACTIONS.md) says how it works inside.

## Setting up

Only use a server you trust with root access. The server supplies the script and, for a direct download, both the program and its checksum. HTTPS authenticates the server. An unencrypted connection lets others read the code and replace the program and checksum.

In a directory only you can write to, download the installer and read it. Run it with `--runner` and paste the code at the prompt so it stays out of the shell history and process list.

```sh
curl -qfsS --proto '=https' https://git.example.com/api/blood-source/v1/runner/install.sh -o install.sh
less install.sh
sudo bash install.sh --runner --server https://git.example.com --code-file -
```

`install.sh --runner` needs a Linux machine and gets `blood-source` in one of three ways:

- from a signed release matching the server's version, once releases are published (there is no published signed release yet),
- from `--from DIR` on a machine without internet, checking `SHA256SUMS` and `SHA256SUMS.sig`, or
- directly from the Blood Source server (`--from-server`, also used automatically when no release is published yet), over HTTPS (or loopback HTTP for local testing) with SHA-256 verification when the server has the same architecture.

Downloading directly from the server requires `--code`, `--code-file FILE`, `--code-file -`, or an existing runner secret for that server. With a signed release or `--from DIR`, omitting the code lets the runner wait for an administrator to approve it. Use `--version VERSION` to explicitly select an older version. The script passes the setup options below to `blood-source runner setup`.

### With the binary directly

If you already have the binary of Blood Source of the same version as the server:

```sh
sudo ./blood-source runner setup --server https://git.example.com
```

It first shows what it will do, and asks. It changes nothing if something is missing, and names the command that installs it. It then sets everything up, tries to break out of a container, and only joins the server if every attempt is blocked. If a step fails, the ones before it are undone. Running it again repairs and upgrades: the program is copied again, your changes to `runner.toml` stay, and jobs go on.

Setup keeps a copy of the program in `/var/lib/blood-source-runner/program/`. Where this page says `sudo blood-source runner …`, and `blood-source` is not in a directory of your `PATH`, write `sudo /var/lib/blood-source-runner/program/blood-source runner …`.

An administrator then lets the machine in. On the server:

```sh
blood-source admin runner list
blood-source admin runner approve NUMBER
```

Or make a code there first with `blood-source admin runner code`, and give it to setup with `--code CODE`, `--code-file FILE` or `--code-file -`. Then nobody has to wait. An argument can be seen by everybody on the machine while the command runs, a file cannot.

| Option | Usually | What |
|---|---|---|
| `--server URL` | looked for with Tailscale | The address of the server |
| `--name NAME` | the host name | What the server calls this machine |
| `--disk SIZE` | a quarter of what is free, up to `60g` | For images, workspaces and caches. It cannot be changed later |
| `--memory SIZE`, `--cpus N` | half of the machine | For all jobs together |
| `--jobs N` | as many as have two processors and 4 GiB each | Jobs at once |
| `--refuse NETWORK` | | Keep jobs away from this network too. May be repeated |
| `--ca-file FILE` | | Trust these authorities for the server |
| `--yes`, `--no-wait` | | Do not ask, and do not wait for the administrator. The exit code is then 8 while the machine waits |

**Everybody who sees a run sees the name of its runner**, in a public repository also strangers. So choose one with `--name` if the host name should stay private. The address of the machine is only shown to administrators.

It needs systemd 254, Podman 4.9 and control groups version 2, or newer. It is tested on Ubuntu 24.04 (Podman 4.9.3, systemd 255) and on Arch Linux (Podman 6.2, systemd 262). It knows the names of packages on Fedora and its relatives, but nobody has tried it there, nor with SELinux.

What is there afterwards, all with the name `blood-source-runner`:

| What | Where |
|---|---|
| Account and group without password, shell or other groups, and 65,536 subordinate ids | `/etc/passwd`, `/etc/subuid`, `/etc/subgid` |
| Settings, and the secret that the machine made itself. They belong to root, and the account may read them | `/etc/blood-source-runner/` |
| The program, and copies of `newuidmap` and `newgidmap` with one right each | `/var/lib/blood-source-runner/program/` |
| Two disks in files of fixed size: `home` for what jobs can fill, `state` for the state and the lines that the server has not got yet | `/var/lib/blood-source-runner/home.disk` and `state.disk` |
| `blood-source-runner.service`, the runner. `blood-source-runner-jobs.service`, which holds the processes of jobs. `blood_source_runner.slice` with the limits of both, and two units that mount the disks | `/etc/systemd/system/` |
| The table `inet blood_source_runner` | nftables |

### Finding the server with Tailscale

Tailscale is never needed. If server and machine are in one tailnet, setup finds the server without `--server`. The server needs its `public_url` for that. On the server, set

```toml
[runners]
discovery = "tailscale"
```

It then listens on port 3417 of its own address in the tailnet, or on another address of Tailscale that you write there. It answers two things: which server this is, and a request to join. It asks its own Tailscale who calls and answers nobody whom that does not know. The administrator sees the machine and its owner as Tailscale knows them, beside the name that the machine gave itself.

Being in the tailnet gives no rights. Setup shows what it found and asks before it uses it, and with `--yes` it only lists it. The machine still has to be approved, and after joining it speaks to the public address like every other runner. Blood Source runs `tailscale status` and `tailscale whois` and changes nothing in Tailscale.

## What protects the machine

Jobs run in containers without rights, of an account without rights. These are the walls around that account, for the day when a job gets out of its container.

- **The network.** Rules for the account and its subordinate ids refuse this machine at all its addresses, private, shared, link-local and multicast networks, their forms behind NAT64, and machines in the same network that have public addresses. Open are the internet, port 53 of the name servers in `/etc/resolv.conf`, and the address and port of the server. The rules are looked at before and after addresses are rewritten, so ports that Docker publishes are closed too. Images and actions are fetched by the same account, so `docker://10.0.0.1/x` is refused as well.
- **No rules, no jobs.** Root loads them before the service starts. The runner looks every second whether they are there. If a reload of the firewall removed them, it freezes all jobs, and the service starts again with the rules before they go on.
- **The files.** The service has a root directory of its own with `/usr` and `/etc` to read, and its two disks to write. `/home`, `/root`, `/run` with the sockets of Docker, Podman, D-Bus and Tailscale, and the rest of `/var` are not there. Processes of others cannot be seen.
- **The disk.** Jobs fill `home` and nothing else. The lines of their logs are on `state`, so none is lost when `home` is full.
- **Limits** for all jobs together, on memory, processors and processes, and for each job inside of these. Processors and disk go to everybody else first.
- **Rights.** The most that any program of the service can ever get is to change its user and group ids, which rootless Podman needs.

`blood-source runner check` tries it all from inside of containers, with both kinds of networks. The service does the same at every start and takes no jobs if one test fails. Run it yourself with `sudo blood-source runner check`, or with `--json`. It exits with 3 if anything is open.

## What does not

- **The kernel is shared.** A hole in it is a way out that none of this stops. For code of strangers take a machine that has nothing else on it.
- **Everything behind the address and port of the server.** If a proxy serves other sites at the same address and port, jobs reach those too. Inside of a private network those may be sites that trust everybody who gets there.
- **Names of a private network can be looked up**, because the name servers are those of the machine. The addresses cannot be reached.
- **Your own public addresses elsewhere.** Only what is reached without a router counts as near. Another part of your IPv6 network behind the router does not, nor does a NAT64 with a prefix of its own. Add them with `--refuse`.
- **What everybody may read** in `/etc` and `/usr` can be read by whoever gets out of a container.
- **NoNewPrivileges** is impossible, because `newuidmap` gets a right that its caller does not have. These options of systemd break rootless Podman and are left out: `PrivateDevices`, `ProtectKernelTunables`, `ProtectKernelLogs`, `ProtectHostname`, `ProtectControlGroups`, `ProcSubset=pid`, `RestrictSUIDSGID`. A filter of system calls is left out too: containers would inherit it.
- **Up to a second** goes by between the loss of the rules and the freezing of jobs, if somebody removes them without a reload of the service of the firewall.
- **If the address of the server changes**, it is out of reach until the runner notices, which it does within a minute, and starts again.
- **Jobs of the same runner** share an account. Whoever gets out of one container reaches the other jobs and the secret of the runner.

## Updating

```sh
sudo /var/lib/blood-source-runner/program/blood-source update --from-server https://git.example.com
```

Until the program includes a release key, choose a trusted server explicitly with `--from-server URL`. The server supplies both the program and its checksum. For the server recorded at setup, the runner uses its saved secret. The server and runner must have the same architecture.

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

It says how much still runs, asks, ends the jobs, tells the server, and removes units, rules, disks, account, ids, settings and program. If the server does not answer it says so, and the runner has to be removed there: `blood-source admin runner list` shows its number, and `blood-source admin runner remove NUMBER` removes it. It also cleans up after a setup or a removal that was cut short. What has the same name but was not made by setup stays, and stops it. Files that somebody else put beside those of the runner, in its directory in `/etc` or as changes to its units, stay too, and the command names them.

## Without setup

`blood-source runner run --config FILE` works without all of this, in a session or a unit of your own. Then nothing keeps a job away from the machine at `host.containers.internal` or from private networks, and only the limits of single jobs hold. Use it for jobs that you trust. A unit needs `KillMode=process` and `Delegate=cpu memory pids`.

It needs Podman 4.9 or newer without root and with netavark, Git 2.32 or newer, and an account with subordinate ids. The usual image takes more than 1 GB, and images, actions and caches together up to 55 GB with the usual settings.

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
| `limits.memory` | `"4g"` | For each job. Without swap |
| `limits.processors` | 2 | Also parts, such as 1.5 |
| `limits.processes` | 2048 | |
| `limits.minutes` | 360 | Longest time of a job. A workflow can only ask for less |
| `limits.log` | `"256m"` | What a job may print. The rest is dropped, and the job goes on |
| `limits.enforce` | true | Whether to refuse to work where limits do not hold |
| `podman.program` | `/usr/bin/podman` | |
| `podman.root`, `podman.runroot` | those of the account | Storage of its own |
| `podman.cgroup_manager` | what Podman takes | `systemd` or `cgroupfs` |
| `podman.images_size` | `"40g"` | Above this, images that nobody used for the longest time go. Only those that the runner fetched |
| `actions.default_url` | `https://github.com` | Where `uses: owner/name@ref` is |
| `actions.git` | `/usr/bin/git` | |
| `actions.size` | `"5g"` | All repositories of actions |
| `caches.size` | `"10g"` | All caches of all repositories |
| `caches.repository_size` | `"5g"` | Those of one repository, and the most that one cache may have |

The sizes for images, actions and caches are looked at between jobs, so a job can go above them for a while. Nothing limits what one job writes into its workspace, except the disk that setup made for all of them.

## Images for labels

`runs-on: ubuntu-latest` does not get the machine of GitHub with its hundreds of programs. It gets the image behind the label: the usual one is Debian with Node.js, Git, Python and a C compiler.

- An image needs nothing special. For JavaScript actions it needs Node.js. If that is missing or too old, the runner mounts the one of the usual image beside it.
- `actions/checkout` needs `git` in the image.
- The registry is asked for a newer one every 12 hours. If it does not answer, the copy that is there is used.
- For images from a private registry, Podman reads `.config/containers/auth.json` in the home of the account, which is `/var/lib/blood-source-runner/home`. Only images for labels use that. Workflows bring their own `credentials:`.
- An image called `localhost/…` is one that is built on the machine, and nobody asks a registry for it. That works for a runner without setup, whose account can run `podman build`. Every workflow can name such an image, so put no secrets into it.

## What a workflow can ask of a container

`container:` and `services:` take `image`, `credentials`, `env`, `ports`, `volumes` and `options`; services also `entrypoint` and `command`.

- **`options:`** only these: `--health-cmd`, `--health-interval`, `--health-timeout`, `--health-start-period`, `--health-retries`, `--no-healthcheck`, `--memory`, `--cpus`, `--pids-limit`, `--shm-size`, `--ulimit`, `--user`, `--hostname`, `--env`, `--workdir`, `--tmpfs`, `--add-host`, `--read-only`, `--init`. Everything else fails the job with a sentence that says why. No setting allows `--privileged`, devices, or directories of the machine.
- **Limits** can only become smaller. All services of a job together have the limits of one job, next to those of the job itself.
- **`volumes:`** are names, and last as long as the job.
- **`ports:`** are ports on the `localhost` of the job, never of the machine.

## What stays, and what goes

After each job its containers, volumes, networks and directory go. What a crash left behind goes at the next start. Everything in Podman has the label `org.blood-source.runner`, and the runner removes only what has its own.

Nothing here needs a backup. If the whole directory is lost, so are the caches, and jobs that ran are reported as lost by the server after 10 minutes.

## If something does not work

| What you see | Why |
|---|---|
| `Podman cannot hold containers to their limits here` at the start, or `This machine does not enforce the limits of containers` in a job | The control groups are not delegated. After setup, run it again. Otherwise use `Delegate=` as above, or for a session `loginctl enable-linger`. `podman info --format '{{.Host.CgroupControllers}}'` has to name `cpu memory pids`. If it does and jobs still fail, set `podman.cgroup_manager` to what your system uses |
| `netavark: No such file or directory` | Netavark is there, but `iptables` or `nft` is not |
| `The isolation checks failed, so this machine cannot be a runner` | The self-test found something open and names it. `sudo blood-source runner setup` repairs what setup made |
| `Another runner works in …` | Two services have the same `directory` |
| `No jobs at the moment why=…` in the log | The server is away or refuses this runner. It asks again, more slowly each time, until it waits 30 seconds between two attempts |
| A job ends with `The runner was interrupted while this job ran` | Its process was killed, or the machine went down. The job is not begun again by itself, because nobody can know what it did already. Run it again |

## Safety

- A container is a wall with the kernel of the machine behind it. For code of strangers take a virtual machine that has nothing else on it.
- Whoever can start a workflow can print the secrets that it gets. Masking is against accidents.
- Secrets reach a job through pipes. They stand in no argument and in no file, except the secrets that a workflow gives to a service: those are in the storage of Podman, which only the account can read, until the job is over.
- The token of a job is in its directory until the server knows how the job ended. It works only for that job.
