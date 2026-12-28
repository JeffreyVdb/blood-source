# CI

What GitHub runs, where, and how to add to it. Every step calls a script, so all of it also runs on your own machine: `scripts/check`.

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

## Rules

`scripts/check workflows` checks them with [`scripts/lib/check_ci.py`](../scripts/lib/check_ci.py), and `tests/scripts` has a test for each.

- `ci.yml` has at most 8 jobs, all workflows together at most 10 on a pull request, and a workflow only for main at most 4.
- Every step of `scripts/check`, every suite and every file of `tests/web` runs on x64 for a pull request, and the list above on arm64.
- What belongs to an architecture runs there, on a pull request or on main. Only `tests/web` does not belong to arm64, for which there is no Chrome.
- A step with an `if`, or one that may fail, does not count.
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

A suite that is skipped where a program is missing must not be skipped here. `tests/runner` and `tests/actions_whole` need rootless Podman, and `PODMAN: required` in their jobs makes them fail without. `tests/runner_setup` makes the machine a runner with `sudo`, which it only does where `GITHUB_ACTIONS` is `true` or `BLOOD_SOURCE_TEST_ROOT` is set.

## Caches

GitHub keeps 10 GB for a repository and throws away what was not used for longest.

| Key | What | Written by |
|---|---|---|
| `downloads-<arch>` | Archives, Blood packages and npm packages. Compared with the hashes in the lock files whenever they are used | `ci.yml` on main |
| `objects-build-<arch>` | Compiled code of the release build and, on arm64, of the Blood tests | `ci.yml` on main |
| `objects-tests-X64` | Compiled code of `test`, `asan` and `tsan` | `ci.yml` on main |
| `objects-ubsan-X64`, `objects-sanitizers-ARM64` | Compiled code of the sanitizers on main | `main.yml` |

Results of tests are never kept: every test runs every time. `scripts/trim-objects` takes old code out before a cache is written.
