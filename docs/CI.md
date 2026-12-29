# CI

[Blood Source Actions](https://source.vandenborne.co/jeff/blood-source/actions) runs this project's workflows in [`.forgejo/workflows`](../.forgejo/workflows). GitHub is a public Git mirror. Keep Actions disabled there. `scripts/check workflows` refuses workflow files in `.github/workflows` so a mirror push cannot start a second build.

The `github` context and pinned `actions/*` steps use the Actions protocol. The runner fetches the action code from upstream. The [artifact service](ACTIONS.md#artifacts) receives uploads on Blood Source, and caches live on the runner.

## Before pushing

Run `scripts/check` from a checkout with the full Git history. It runs the x86-64 checks locally, including the signed installation and upgrade, the real runner and the browser. The first run downloads build inputs, builds a pinned earlier release and prepares a guest. Reuse that checkout. No rented machine or host root access is needed.

You need x86-64 Linux, a systemd user session with cgroup v2, KVM access, unprivileged user and mount namespaces, executable /dev/shm, rootless Podman with subordinate IDs, OpenSSH client and server, OpenSSL and its development headers, Git, curl, a C compiler, Python 3.11+, Node and the usual [build tools](../CONTRIBUTING.md). Install Chrome or Chromium or set `CHROME` to its executable. A missing prerequisite fails the command. Do not give the installer root on the workstation.

The host shares up to three slots under `$XDG_CACHE_HOME/blood-source` (normally `~/.cache/blood-source`) along with lockfile-keyed downloads, sysroots, compiler wrappers, tools, clients, container archives and web packages. Each slot gets up to eight processors and 7 GiB, counted in the same memory budget as disposable 5 GiB QEMU guests (up to two guests on hosts with 36 GiB or more, plus a live `MemAvailable` check before starting a slot or guest). Each guest boots a temporary overlay on the cached Ubuntu image with a new SSH key and a loopback port. Only the guest installs services. Checkouts own their own build and runner stores. Within each checkout, runner and the end-to-end Actions suite share a lock. Missing tools and unavailable disk tests fail the full check. Use a separate checkout per run.

By default `scripts/check` fails fast on static checks, `check`, `lint` and `web` before building, and runs the QEMU guest whenever any code, script, test or configuration changes (skipping it only when `origin/main..HEAD` touches nothing outside `docs/`, `locales/`, `web/src/`, `ui/`, `bench/`, `design/` or top-level Markdown/licence files, and `CHECK_DATE` is unset). Pass `scripts/check --vm` (or `--all`) to force the guest, `scripts/check --no-vm` to skip it, or `scripts/check --fast` for a fast inner loop over only the changed Blood packages and matching external suites.

For a single step use `scripts/check --list`, then for example `scripts/check test` or `EXTERNAL_SUITES="git crash" scripts/check external` after building. `CHECK_SEED=42` shuffles external suites and prints their order. `TZ=Asia/Kathmandu CHECK_DATE=2028-02-29 scripts/check` changes the time zone and the disposable guest's date. `taskset -c 0-1 scripts/check` restricts the host checks to two available CPUs. The host clock stays untouched. The retention tests supply their own server clock.

## What earns a test

Identify what a user would lose. Keep one direct check for acknowledged data, access boundaries, a repair that protects either, or a primary Git, installation or runner workflow. Put a rule at the lowest level that can observe the failure. Use a real server when the promise crosses processes. A single browser journey covers sign-in, code, issue, merge, settings, release and wiki. Skip cosmetic states, permutations and duplicate assertions.

- Own every directory, port, account and container. A listener takes port zero or keeps a reservation until handover.
- Wait for a response, log record, transaction or filesystem event. A deadline ends a hang. Kill after a named event. Report the last state on failure. Never retry a failed test.
- Set relevant clocks. Print the seed if using a generator. Fetch fixed inputs before testing, verify hashes or image digests, and keep requests local. `scripts/check format` catches common literal ports, network calls and sleeps outside polling loops.
- A data change needs a kill or disk-full case. Never edit a merged migration. A new suite goes in an existing job and [parts.txt](../scripts/parts.txt). Run `scripts/check workflows` to check placement.
- Keep speed, size and memory measurements outside CI. See [bench/update](../bench/README.md).

## Merge requests

[ci.yml](../.forgejo/workflows/ci.yml) has eight jobs. The four jobs in the second half of the table download the same native x64 release and small test helper. The unit jobs build independently and disable the Blood verdict cache.

| Job | Work |
|---|---|
| Check and build (x64) | Sources, tooling, workflows, web, notices, release build, binary checks, smoke and helper |
| Blood and HTTP tests (x64) | Check, lint, units and httpd |
| Blood tests (arm64) | Units |
| Build and test (arm64) | Native release, binary checks, smoke including EL9, Git and repositories API |
| Installed runner and workflow | EL9 smoke test. The full local check covers runner enrollment, isolation and end-to-end Actions |
| Git, crashes and recovery | Git, crash, merges, logs, ops, import, link, OIDC, store and repository storage |
| Files, worker and hooks | LFS, attachments, releases, wiki, avatars, packing, worker, mirrors, hooks, following, setup and sshd |
| Browser and access | Daily browser journey, private routes, permissions, accounts, API, scripts, Actions and clients |

[install.yml](../.forgejo/workflows/install.yml) builds the old and new binaries and tests signed CLI installation and removal on each available architecture for installation changes. A disposable systemd guest is needed for installation, upgrade, failed backup, interruption, recovery and uninstall. The full local check runs these in a guest. [release.yml](../.forgejo/workflows/release.yml) builds [release archives](RELEASING.md). The cap is eight jobs in CI and ten across a pull request. Build and test on ubuntu-24.04 and ubuntu-24.04-arm, each on its native architecture.

The `import` suite uses a few records from [made-up servers](OLD-LAYOUT.md). Starting CI by hand also runs the four full servers, one after another in the existing x64 build job. Pushes and pull requests skip that step.

## Main

[main.yml](../.forgejo/workflows/main.yml) runs TSan, UBSan and ASan one at a time to limit peak memory on each available architecture. Pushes queue so a later merge cannot cancel an earlier sanitizer run. Main also runs the remaining arm64 suites, including exhaustive storage interruptions. Chrome runs only on x64. Sanitizer-only faults can first appear after merge. Investigate every failed attempt using `scripts/ci-failures --limit 30`. It prints the first relevant diagnostic per job and names the attempt and links to the log, including failures hidden by a later rerun. Check the log before assigning a cause. A workflow only on main can have at most four jobs.

### Checking a commit and downloading a build

Use the [same credentials as the command line](AGENT-ACCESS.md#on-the-command-line). The scripts default to `jeff/blood-source` and accept `BLOOD_SOURCE_REPOSITORY=OWNER/NAME`. Give the token read access to code and Actions. Before a release or deployment, check the exact main commit.

```sh
export BLOOD_SOURCE_URL=https://source.vandenborne.co
export BLOOD_SOURCE_TOKEN_FILE=~/.config/blood-source/token
git fetch origin main
commit=$(git rev-parse origin/main)
scripts/check-commit-green "$commit"
```

The check reads workflows at that commit, including the previous directory for older commits. Each workflow triggered by every push to main must have a successful run. A path-filtered workflow can be absent, but if it ran it must also have succeeded. Only the newest run for each workflow counts. A successful merge request or manual run cannot substitute for a main push.

The x64 job uploads its program before the downstream tests finish. To download it, run the check with `--download`. It verifies the archive digest and the program against `SHA256SUMS` before writing either file into a new directory.

```sh
scripts/check-commit-green "$commit" --download linux-x64 --dir program &&
  chmod +x program/blood-source
```

The native builds are unsigned. The workflow requests 30 days of retention for `blood-source-linux-x64` and `blood-source-linux-arm64`. Use `--download linux-arm64` for a commit tested on a native arm64 runner. A missing or expired artifact fails the download.

## Caches

Only pushes to main save caches. Pull requests restore downloads, C and Blood objects by architecture and build mode. The keys use the hashes before setup generates build information. Save with the key that the restore step requested. The installer cache also includes the old revision. No cached test verdict counts as a pass.

## On our own runner

For [a runner without setup](RUNNERS.md#without-setup), build the image from the repository root as the runner account. Rebuild when `contrib/ci`, `scripts/ci-prepare` or `scripts/lib/common.sh` changes.

```sh
podman build --tag localhost/blood-source-ci --file contrib/ci/Containerfile .
```

In `runner.toml`, set the label and limits below. The labels replace the defaults. The process limit leaves room for servers that start threads for every processor on the host. In scripts use `processors` to respect the job's quota.

```toml
[labels]
"ubuntu-24.04" = "localhost/blood-source-ci"

[limits]
memory = "8g"
processors = 4
processes = 8192
```

On a native arm64 machine build the same image there and use the label `ubuntu-24.04-arm`. Once that runner is online, set the repository Actions variable `HAS_ARM64_RUNNER` to `true`. Otherwise the arm64 jobs are skipped. Skipped jobs satisfy required checks and produce no arm64 artifact. `scripts/check workflows` checks the condition.

The installed runner job runs the Enterprise Linux 9 smoke test. Nested containers share the job's processes and cannot enforce separate resource limits or create the required networks. In this image, `scripts/check external` reports exit 77 from `runner`, `actions_whole` and `runner_setup` as `SKIPPED`. Run the full local check for all three.

Leave `HAS_INSTALL_GUEST` unset for ordinary container runners. Set it to `true` only when every eligible runner gives the job a disposable systemd guest with sudo and container networking. Install then exercises the upgrade and recovery in that guest. Release tags require both variables and fail without them.
