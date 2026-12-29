# Working on Blood Source

A self-hosted Git forge written in [Blood](https://github.com/anomalyco/blood), to replace Forgejo. The project is built with AI, entirely and openly.

Read before you start:
- [docs/PLAN.md](docs/PLAN.md): decisions, rules for data safety, phases, and how work is done
- [PRODUCT.md](PRODUCT.md): what it is, for whom, and what is undecided
- [DESIGN.md](DESIGN.md): before touching anything people see
- [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md): before touching the API, web addresses or CI
- [docs/SETTINGS.md](docs/SETTINGS.md): before touching settings of a repository
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): where code goes, which rules it follows, how to add a route, service, migration or command
- [docs/WEB.md](docs/WEB.md) and [web/README.md](web/README.md): before touching the web interface, with the steps for adding a page
- [docs/INSTALL.md](docs/INSTALL.md) and [docs/RELEASING.md](docs/RELEASING.md): before touching `install.sh`, `contrib/`, the container or releases
- [docs/ISSUES-AND-MERGE-REQUESTS.md](docs/ISSUES-AND-MERGE-REQUESTS.md): before touching issues, the board, merge requests, protected branches, forks or webhooks
- [docs/WIKI.md](docs/WIKI.md): before touching wikis or anything that goes through all repositories
- [docs/LARGE-FILES.md](docs/LARGE-FILES.md): before touching Git LFS or the store of large files
- [docs/RELEASES-AND-TOPICS.md](docs/RELEASES-AND-TOPICS.md): before touching releases, their files or topics
- [docs/BACKGROUND-WORK.md](docs/BACKGROUND-WORK.md): before touching anything the server does by itself, now or on a schedule
- [docs/ACTIONS.md](docs/ACTIONS.md): before touching workflows, runners, their secrets or their logs
- [docs/CI.md](docs/CI.md): before adding a test suite or touching a workflow
- [docs/AGENT-ACCESS.md](docs/AGENT-ACCESS.md): before touching search, tokens or MCP

## Rules

- **Never lose data.** The rules in [docs/PLAN.md](docs/PLAN.md#data-is-never-lost) outrank features and dates.
- **Never read or translate Forgejo's source.** It is GPL v3 or later, this repository is MIT. Use its documentation, its API description and what a running server does. The same goes for its runner until its licence has been checked. Zoekt is Apache 2.0 and may be used, with its notice kept.
- **Never copy without saying so.** Anything from elsewhere, even one function or table, keeps its licence, author and address. Which licences are allowed is in [docs/PLAN.md](docs/PLAN.md#other-peoples-work). No licence means no copying.
- Do not claim compatibility, speed or size that no test or measurement shows.
- "Blood Source" in titles, `blood-source` for the binary, repository and commands.
- After changing a colour, run `design/check-colors.py`.

## Working here

Run `scripts/check --fast` during edit and review-repair loops, and run full `scripts/check` locally before opening or landing a PR. It prepares the checkout, shares verified caches across checkouts, limits concurrent builds and runs installation and runner setup in a disposable KVM guest whenever related files changed (`scripts/check --vm` forces the guest). See [docs/CI.md](docs/CI.md) for prerequisites. `scripts/check --list` shows the steps, `scripts/check test` runs one. In a fresh clone `blood check` fails until `scripts/setup` has written the generated files. When several branches are in flight, merge `origin/main` once a branch has passed review and is ready to land instead of re-merging and re-running full checks after every unrelated push.

- Measure speed, memory and size only by hand with [`bench/update`](bench/README.md).
- **A new suite goes into a job of CI that is there. Never add a job.** A pull request has at most 8 in `ci.yml` and 10 in all. [docs/CI.md](docs/CI.md) says where things go, and `scripts/check workflows` checks it.
- In CI, each architecture is built and tested on a machine of that architecture: `ubuntu-24.04` for x86-64, `ubuntu-24.04-arm` for arm64. No cross-building and no emulation, also not for releases.
- A migration that was merged is never edited. `server/src/store/migrations.lock` and its test catch it.
- Build our runner image from `contrib/ci`. Add CI packages to `scripts/ci-prepare` and use `processors` in scripts to respect the job's CPU limit.
- Python tests in `tests/<name>/run.py` drive the real binary. New ones go into `scripts/parts.txt`.
- A change that touches data needs a test which kills the process or fills the disk.

Keep one direct test per promise about data, rights or a primary user workflow. Skip presentation variants and duplicate coverage. Use isolated state, pinned inputs, controlled clocks and events. Never retry a failed test. Use `scripts/ci-failures` to investigate main.

For a requested CI rerun on Blood Source, if T3 reports that the host cannot read logs or rerun checks, use [the Blood Source CLI](docs/AGENT-ACCESS.md#rerunning-failed-checks). `blood-source mr checks MR` shows run numbers in the check links. Inspect the failure and commit with `blood-source run show RUN`. For each affected run, use `blood-source run again RUN --failed` once and verify the new attempt. `fj actions dispatch` starts a separate run.

## Blood

Blood 0.0.25 is pinned in `workspace.blood`; the `blood` command switches to it by itself. `blood guide` explains the language, `blood guide std` the library, `blood guide traps` what goes wrong. Blood is pre-alpha: write a small probe before you rely on something.

What cost us time:

**Crashes**
- A failed bounds check, an overflow or a division by zero ends the whole server. For anything from outside use `get_view`, `checked_add` and the like.
- So does a slice of a `str` that begins or ends inside a character. Shorten text with `bs.system.beginning` or `bs.system.shortened`. `scripts/check format` asks for a reason (`// slice: why it holds`) beside slices whose bounds are counted.

**Services and layers**
- A layer that provides another package's service can only be built where that service is already in `needs`, except in `main` and tests.
- `sql.Db` and `linear` values cannot be shared with other threads. Pass a `Copy` handle and `provide { bs.store.Database(handle) }` in the thread.
- A thread that sleeps in C keeps its slot of the pool, and there are only as many slots as processors. Wait with channels, `std.sync` or `std.sys.Poll`. A machine with many processors hides it: try `taskset -c 0-1`.
- `std.Log.Null` has to be named in `provide` when a layer itself needs `std.Log`.
- A layer cannot bind a `let` after a `defer` that borrows the owner, and its `let` needs a type.
- A `shareable` service can only need services that are `shareable` too.

**Language**
- `priv fn T.method` is visible in its file only, a plain `priv fn` in its whole namespace.
- Closures that capture something cannot be stored in a variable.
- `let xs = [...]` is a fixed-size array. Write `let xs: Vec<T> = [...]` if it has to grow.
- `try` over two error types gives an `Option`, and the error is lost. Use `try { } catch { }`.
- Method names that a trait also has, such as `.read`, can be ambiguous in dot calls. A method named `copy` is refused.
- `if f { x => .. } == 0` does not parse. Bind the result first.
- The parameters of a closure cannot name its failure (`fails E`).
- A `$name` inside `sql"..."` is always a value, also between quotes. Join it in SQL: `$prefix || i.number`.
- `errdefer` that consumes a `linear` value clashes with consuming it later. In tests, give linear values back with `defer`.
- "Address in use" is `IoKind.Other { code }` with `std.os.EADDRINUSE`.
- `accept_nonblocking` still waits unless the listener itself is non-blocking.

**HTTP**
- Two routes cannot share an id, and `RouteConflict` does not say which ones clash.
- The router refuses `%2F` in a parameter unless the route sets `ParamEncoding`. Branch names need that.

**Building and testing**
- There is no formatter yet. `scripts/check format` looks at tabs, blanks and line length.
- Large `b"..."` constants make `blood check` take minutes. Embed bytes through C, as `scripts/pack-web` does.
- C sources have to lie inside their package, and symlinked packages are refused.
- Two `blood build`s at once in one checkout fail with "superseded by a newer owner". `blood test` runs side by side if each has its own `--db`.
- `blood test` defaults to 30 seconds. `scripts/check` allows 180 seconds per case under load. Do not retry a failing check to get a pass.
- `blood check` does not notice a missing C include. Build or test does.
- Linking on a new distribution gives binaries that glibc 2.34 cannot load. Use `scripts/build`, which links against a pinned sysroot.
