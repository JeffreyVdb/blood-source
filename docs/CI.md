# CI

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

## Pull requests

[ci.yml](../.github/workflows/ci.yml) has eight jobs. The four jobs in the second half of the table download the same native x64 release and small test helper. The unit jobs build independently and disable the Blood verdict cache.

| Job | Work |
|---|---|
| Check and build (x64) | Sources, tooling, workflows, web, notices, release build, binary checks, smoke and helper |
| Blood and HTTP tests (x64) | Check, lint, units and httpd |
| Blood tests (arm64) | Units |
| Build and test (arm64) | Native release, binary checks, smoke including EL9, Git and repositories API |
| Installed runner and workflow | Runner enrollment, job isolation, end-to-end Actions and EL9 |
| Git, crashes and recovery | Git, crash, merges, logs, ops, import, link, OIDC, store and repository storage |
| Files, worker and hooks | LFS, attachments, releases, wiki, avatars, packing, worker, mirrors, hooks, following, setup and sshd |
| Browser and access | Daily browser journey, private routes, permissions, accounts, API, scripts, Actions and clients |

[install.yml](../.github/workflows/install.yml) adds two native jobs for installation changes. Each tests signed installation, an upgrade from an older database, failed backup, interrupted upgrade, recovery and uninstall. [release.yml](../.github/workflows/release.yml) starts the built container. The cap is eight jobs in CI and ten across a pull request. Build and test on ubuntu-24.04 and ubuntu-24.04-arm, each on its native architecture.

The `import` suite uses a few records from [made-up servers](OLD-LAYOUT.md). Starting CI by hand also runs the four full servers, one after another in the existing x64 build job. Pushes and pull requests skip that step.

## Main

[main.yml](../.github/workflows/main.yml) runs ASan, TSan and UBSan on both architectures and the remaining arm64 suites, with exhaustive storage interruptions on arm64 only. Chrome runs only on x64. Sanitizer-only faults can first appear after merge. Investigate every failed attempt using `scripts/ci-failures --limit 30`. It prints the first relevant diagnostic per job and links to the attempt, including failures hidden by a later rerun. Check the log before assigning a cause. A workflow only on main can have at most four jobs.

A release and a deployment first ask

```sh
scripts/check-commit-green "$(git rev-parse origin/main)"
```

which fails unless every workflow that has to run on main was green for exactly that commit.

**The program for a deployment** comes from the same run. On main, the jobs for x64 and arm64 of `ci.yml` keep the release build that they made and tested on a machine of that architecture, with `SHA256SUMS` beside it, as `blood-source-linux-x64` and `blood-source-linux-arm64` for 30 days. The one for arm64 is there only if its tests passed. The one for x64 is uploaded before the other jobs test it, so ask `scripts/check-commit-green` first:

```sh
gh run list --workflow ci.yml --branch main --commit "$commit" --json databaseId
gh run download "$run" --name blood-source-linux-arm64 --dir program && (cd program && sha256sum --check SHA256SUMS)
```

A download makes no file executable: `chmod +x program/blood-source`. It is no release: it is not signed.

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

In `ci.yml` and `main.yml`, arm64 jobs show as skipped until a native runner has the label `ubuntu-24.04-arm` and the repository's Actions variable `HAS_ARM64_RUNNER` is `true`. Skipped jobs satisfy required checks. GitHub always runs these jobs. `scripts/check workflows` checks the condition.

The installed runner job still runs the Enterprise Linux 9 smoke test. Nested containers share the job's processes and cannot enforce separate resource limits or create the required networks. Installation needs a disposable machine with systemd. Only in this image, `scripts/check external` reports exit 77 from `runner`, `actions_whole` and `runner_setup` as `SKIPPED`. GitHub and the full local check run all three.
