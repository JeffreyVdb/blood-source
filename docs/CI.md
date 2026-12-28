# CI

What GitHub and [our own runner](#on-our-own-runner) run, where, and how to add to it. Every step calls a script, so all of it also runs on your own machine: `scripts/check`.

**A new test suite goes into a job that is there. Never add a job.** A pull request has at most 8 jobs in `ci.yml`, and at most 10 with all workflows together, also those that only run when their own files change. GitHub counts each entry of a matrix, and so do we. A list of forty jobs is one that nobody reads.

## A pull request

[`ci.yml`](../.github/workflows/ci.yml), 8 jobs. It also runs on every push to main.

| Job | What it does |
|---|---|
| Check and build (x64) | All static checks, the web interface with its tests, the release build, `binary`, `smoke`, and the programs that tests need. The jobs marked with * wait for it and use its programs |
| Blood tests, sanitizers, httpd (x64) | `asan`, `tsan` and `test`, two at a time, and the suite `httpd`. `ubsan` too if a `.c` or `.h` file changed, because it looks at nothing else |
| Build and test (arm64) | The release build, `binary`, `smoke`, `smoke` on Enterprise Linux 9, `test`, and the suites `httpd link oidc ops ssh store runner` |
| SSH, sign-in, backups, webhooks, tasks (x64) * | `smoke` on Enterprise Linux 9, and the suites `hooks link oidc ops repositories runner runner_setup ssh store tasks whole worker`. `ops`, `runner`, `runner_setup` and `store` run alone |
| Git, crashes, merges (x64) * | The suites `git crash merges logs`, one after the other, and `limits` and `runs` |
| API, commands, issues, reviews (x64) * | All other suites. `actions_whole` and `answers` run alone |
| Browser 1 of 2, 2 of 2 (x64) * | `tests/web`, in halves of about the same length. `speed.mjs` runs alone |

## When its files change

[`install.yml`](../.github/workflows/install.yml), 2 jobs, one for each architecture: installing, upgrading, killing the upgrade and removing, on fresh systems and on the machine itself, and the container. It runs for a pull request that changes how Blood Source is installed, upgraded or backed up, and on main for more paths.

[`release.yml`](../.github/workflows/release.yml) runs on main when it or the scripts for packing changed, and by hand on a branch. [`benchmark.yml`](../.github/workflows/benchmark.yml) runs by hand or for a branch `bench/**`.

## Only on main

[`main.yml`](../.github/workflows/main.yml), at most 4 jobs, for what takes long and rarely finds something that a pull request does not: `ubsan` on x64, all three sanitizers on arm64, and the suites that a pull request does not run on arm64. There are no nightly runs.

So a merge can turn main red. Look at main after a merge. A release and a deployment first ask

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

## On our own runner

The same `ci.yml` and `main.yml` run on a server of Blood Source with a [runner](RUNNERS.md) for x86-64. What `runs-on: ubuntu-24.04` stands for there is an image that [`contrib/ci/Containerfile`](../contrib/ci/Containerfile) describes: Ubuntu 24.04 with the packages of `scripts/ci-prepare`, libraries for building and for the browser, Node.js, Chrome (only for x86-64), and a Podman that works inside of a job. The images it is built from are pinned by digest, and Chrome by its SHA-256. What comes from Ubuntu's archive is what is newest on the day it is built.

For a runner [without setup](RUNNERS.md#without-setup), build it on the machine of the runner, as the account that the runner works as, from the root of the repository. Build it again when `contrib/ci`, `scripts/lib/common.sh` or the packages in `scripts/ci-prepare` change:

```sh
podman build --tag localhost/blood-source-ci --file contrib/ci/Containerfile .
```

The account that `runner setup` makes cannot build images. Build it elsewhere then, put it into a registry that the machine reaches, and write its name in that registry below instead of `localhost/…`.

Name it in the [`runner.toml`](RUNNERS.md) of the runner. `[labels]` replaces all labels that a runner has by itself, so add `ubuntu-latest` and `docker` if other repositories need them. A job needs 4 processors and 8 GB of memory. It also needs more processes than the usual 2048, because every server in a test starts threads for all processors of the machine:

```toml
[labels]
"ubuntu-24.04" = "localhost/blood-source-ci"

[limits]
memory = "8g"
processors = 4
processes = 8192
```

**Jobs for arm64** are skipped until there is a machine for them. `if: github.server_url == 'https://github.com' || vars.HAS_ARM64_RUNNER == 'true'` leaves them out on a server of our own. Once a runner of that architecture has the label `ubuntu-24.04-arm`, set the variable `HAS_ARM64_RUNNER` for Actions in the settings of the repository to `true`. On GitHub nothing changes. `scripts/check workflows` allows only this exact condition. A skipped job counts as passed for a protected branch, so until then nothing on our own server tests arm64.

**What a job cannot do there.** Jobs of this project get no more rights than any other: no devices, no `--privileged`, no other seccomp profile. So containers that a job starts share its network and its processes, and have no limits of their own. These suites need more. They say `SKIPPED` with a warning, the last line of `scripts/check external` counts them apart, and only GitHub or a machine of your own runs them:

| Suite | What is missing |
|---|---|
| `runner`, `actions_whole` | Networks between containers need `/dev/net/tun`, and limits need control groups of their own |
| `runner_setup` | It makes the machine a runner, with units of systemd and a firewall |

Everything else runs, also `ssh` and `smoke --container` with a container inside of the job, the browser, and the tests of a full disk, which mount a small file system in a user namespace.

**How long it takes**, with 4 processors for a job and up to three jobs at once, on an i9-14900KF (32 threads, 31 GB) that did other work too. Each time is one run, so it is rough. For the last column it had up to three times as much to do as it has threads:

| Job | Without caches | With caches | Machine overloaded |
|---|---|---|---|
| Check and build | 362 s | 110 s | 158 s |
| Blood tests, sanitizers, httpd | 1091 s | 1151 s | longer than its 25 minutes |
| SSH, sign-in and the rest of that job | not measured | 357 s | 609 s |
| Git, crashes, merges | not measured | 333 s | 405 s |
| API, commands and the rest of that job | not measured | 246 s | 613 s |
| Browser 1 and 2 | 210 and 129 s | 220 and 133 s | 356 and 209 s |
| `main.yml`, ubsan | 469 s | 362 s | 601 s |

The first two columns had 6 GB for a job. After more tests came, `tsan` was once killed for want of memory, so it is 8 GB now. Leave room on the machine: where other work takes the processors, tests take longer than they may.

Inside of a job, `nproc` counts all processors of the machine. Use `processors` in `scripts/lib/common.sh`, which knows the limit of the job.

## Rules

`scripts/check workflows` checks them with [`scripts/lib/check_ci.py`](../scripts/lib/check_ci.py), and `tests/scripts` has a test for each.

- `ci.yml` has at most 8 jobs, all workflows together at most 10 on a pull request, and a workflow only for main at most 4.
- Every step of `scripts/check`, every suite and every file of `tests/web` runs on x64 for a pull request, and the list above on arm64.
- What belongs to an architecture runs there, on a pull request or on main. Only `tests/web` does not belong to arm64, for which there is no Chrome.
- A step or a job with an `if`, or one that may fail, does not count. The one exception is the condition for arm64 above.
- Machines are `ubuntu-24.04` and `ubuntu-24.04-arm`, which are free. No cross-building, no emulation.
- Only a push to main writes a cache. So use `actions/cache/restore`, and `actions/cache/save` with the condition that is there. `actions/cache` writes too.

## Tests that run together

`scripts/check external` shows each line of a suite while it runs, with its name before it, and gives each suite 12 minutes. After that it ends the suite, its descendants and its test containers, counts a failure and continues with the other suites.

- Use a directory per test. Count only your own processes, files and messages. Give concurrent builds their own database.
- Bind to port zero and ask the listener for its address. If a program needs the address first, keep the socket from [`reserve()`](../tests/ports.py) until it listens. `scripts/check format` rejects fixed loopback listeners in Python.
- Wait for a line, a saved step, a request or an answer. Use one monotonic deadline for a hang and show the last state with [`waiting.state`](../tests/waiting.py). Keep time limits that measure the product.
- Set the test clock for calendar boundaries. Hold work at the step you want to kill, then also kill at random. Check every acknowledged change after recovery.
- Run `scripts/build-helpers` before using a prebuilt helper. Repeat with another suite on two cores and a memory limit. A second try cannot turn a failure green.

## Adding a suite

1. Add `tests/<name>/run.py` and its line in `scripts/parts.txt`.
2. Add the name to `EXTERNAL_SUITES` in `ci.yml`, in the x64 job that is over first, and to `main.yml` for arm64. If the way it works depends on the processor or the C library, put it into the arm64 job of `ci.yml` instead.
3. `scripts/check external` runs two suites at a time. If yours keeps the disk or the processors busy, or has tight limits on time, name it in `ALONE` in [`scripts/lib/run_suites.py`](../scripts/lib/run_suites.py) with the reason. A test that counts what it got done in a time fails when something starves it.
4. A program of its own goes into [`programs.blood`](../server/src/testing/programs.blood). It is one file for all, because most of each would be the server, which takes more than a minute to compile again.

A suite that is skipped where a program is missing must not be skipped on GitHub. `tests/runner` and `tests/actions_whole` need rootless Podman, and `PODMAN: required` in their jobs makes them fail without. [Inside of a job of our own runner](#on-our-own-runner) there is Podman, but not the rights they need, so they are skipped there. `tests/runner_setup` makes the machine a runner with `sudo`, which it only does where `GITHUB_ACTIONS` is `true` or `BLOOD_SOURCE_TEST_ROOT` is set.

## ThreadSanitizer

`scripts/check tsan` is one `blood test` where there are fewer than 8 processors or less than 10 GB of free memory, as on GitHub. Otherwise it is four at a time, called shares, each with some of the packages, its own `--db` in `build/db` and its own number of tests at once. `blood test` waits for the last test of each package before it begins the next, so that for most of the time only one or two processors work. It also decides at its start how many tests run at once, and takes fewer when other `blood` processes of the same person run. That can be a single one, until the end. The list of all tests is compared with those of the shares, so none can be left out.

The shares together run as many tests at once as there are processors, because the longest test takes half a minute with ThreadSanitizer, and has one minute. For the same reason `scripts/check` runs no other Blood tests beside them.

Measured with 972 tests on 16 threads of an i9-14900KF with 31 GB, which other work kept busy, so take them as rough:

| | One `blood test` | Four shares |
|---|---|---|
| `tsan`, compiled before | 127 to 266 s | 69 to 106 s |
| `tsan`, all compiled anew | 189 s, 439 s when very busy | 120 s, 170 s when very busy |
| `test asan ubsan tsan` together, compiled before | 453 s | 304 s |
| Most memory of `tsan` | 3.8 GB | 6.8 GB |

On 4 processors shares were hardly faster (324 s instead of 346 s, `asan` and `tsan` together), and the longest test ran into its limit. So nothing changes there.

## Caches

GitHub keeps 10 GB for a repository and throws away what was not used for longest.

| Key | What | Written by |
|---|---|---|
| `downloads-<arch>` | Archives, Blood packages and npm packages. Compared with the hashes in the lock files whenever they are used | `ci.yml` on main |
| `objects-build-<arch>` | Compiled code of the release build and, on arm64, of the Blood tests | `ci.yml` on main |
| `objects-tests-X64` | Compiled code of `test`, `asan` and `tsan` | `ci.yml` on main |
| `objects-ubsan-X64`, `objects-sanitizers-ARM64` | Compiled code of the sanitizers on main | `main.yml` |

Our own runner keeps its caches on its machine, 5 GB for a repository, with the same rules about who may write.

Results of tests are never kept: every test runs every time. `scripts/trim-objects` takes old code out before a cache is written.
