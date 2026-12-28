# Runners

A runner is a machine that does the jobs of Actions. This page is for whoever sets one up and looks after it. [ACTIONS.md](ACTIONS.md) says how it works inside.

**Not finished.** The program that does jobs is here. The command that makes its account, joins it to a server and closes the network is not. Until then, a job can reach the machine at `host.containers.internal` and every private network that the machine can reach. Let only people whom you trust start jobs.

## What it needs

- Linux on x86-64 or arm64 with control groups version 2.
- Podman 4.9 or newer, rootless, with netavark. Docker is not supported.
- Git 2.32 or newer. It is tested with 2.43 and later.
- An account of its own with subordinate ids in `/etc/subuid` and `/etc/subgid`, without `sudo`, and in no group that can do more. Never run it as root or as yourself: whoever breaks out of a container is that account.
- Room on the disk. The usual image takes more than 1 GB, and images, actions and caches together up to 55 GB with the usual settings.

It needs no open port. It asks the server for work over HTTPS.

## Start it

```sh
blood-source runner run --config /etc/blood-source/runner.toml
```

SIGTERM ends it. Jobs that run then go on by themselves, tell the server how they end, and the next start finds them. So the unit of systemd needs

```ini
[Service]
ExecStart=/usr/local/bin/blood-source runner run --config /etc/blood-source/runner.toml
User=blood-source-runner
Restart=always
# Jobs outlive a restart.
KillMode=process
# Without this, jobs have no limits, and the runner refuses to work.
Delegate=cpu memory pids
```

## Settings

A TOML file. Unknown keys are mistakes, and all mistakes are shown at once.

```toml
server = "https://git.example.com"
secret_file = "/etc/blood-source/runner.secret"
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
| `secret_file` | needed | The file with the secret of this runner, `bs_run_…`. Only its account may read it |
| `name` | the name of the machine | What logs call it |
| `directory` | `/var/lib/blood-source-runner` | Jobs, actions and caches. It belongs to the account alone |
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

The sizes for images, actions and caches are looked at between jobs, so a job can go above them for a while. There is no limit yet for what a job writes into its workspace. Put `directory` and the storage of Podman on a file system of their own, so that no job can fill the disk of the machine.

## Images for labels

`runs-on: ubuntu-latest` does not get the machine of GitHub with its hundreds of programs. It gets the image behind the label: the usual one is Debian with Node.js, Git, Python and a C compiler.

- An image needs nothing special. For JavaScript actions it needs Node.js. If that is missing or too old, the runner mounts the one of the usual image beside it.
- `actions/checkout` needs `git` in the image.
- The registry is asked for a newer one every 12 hours. If it does not answer, the copy that is there is used.
- For images from a private registry, sign in as the account of the runner: `podman login registry.example.com`. Only images for labels use that. Workflows bring their own `credentials:`.
- An image that you build yourself is called `localhost/…`, and nobody asks a registry for it:

  ```sh
  podman build --tag localhost/ci-debian .
  ```

  Every workflow can name it too. So put no secrets into it.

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
| `Podman cannot hold containers to their limits here` at the start, or `This machine does not hold containers to their limits` in a job | The control groups are not delegated. Use `Delegate=` as above, or for a session `loginctl enable-linger`. `podman info --format '{{.Host.CgroupControllers}}'` has to name `cpu memory pids`. If it does and jobs still fail, set `podman.cgroup_manager` to what your system uses |
| `netavark: No such file or directory` | Netavark is there, but `iptables` or `nft` is not |
| `Another runner works in …` | Two services have the same `directory` |
| `No jobs at the moment why=…` in the log | The server is away or refuses this runner. It asks again, more slowly each time, at least every 30 seconds |
| A job ends with `The runner was interrupted while this job ran` | Its process was killed, or the machine went down. The job is not begun again by itself, because nobody can know what it did already. Run it again |

## Safety

- A container is a wall with the kernel of the machine behind it. For code of strangers take a virtual machine that has nothing else on it.
- Whoever can start a workflow can print the secrets that it gets. Masking is against accidents.
- Secrets reach a job through pipes. They stand in no argument and in no file, except the secrets that a workflow gives to a service: those are in the storage of Podman, which only the account can read, until the job is over.
- The token of a job is in its directory until the server knows how the job ended. It works only for that job.
