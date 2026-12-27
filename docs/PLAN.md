# Build plan

How Blood Source gets built, decided on 2026-12-27. Read [AGENTS.md](../AGENTS.md) first. Where this file and an older one disagree, this one counts; correct the older one.

## Decisions

| Subject | Decision |
|---|---|
| Delivery | One binary, `blood-source`: server, web interface, migrations, administration, SSH command, runner and agent command line. Git and OpenSSH are the only programs a server needs beside it. A runner also needs Podman or Docker. |
| Platforms | Linux x86-64 and arm64, glibc 2.34 or later. CI builds and tests each one on a machine of that architecture (`ubuntu-24.04`, `ubuntu-24.04-arm`), without cross-building or emulation. That goes for release builds too. |
| Database | SQLite, through the official C library compiled in (amalgamation, pinned by hash), behind Blood's `sql.Db` service so that PostgreSQL can follow. Not `pkg/bsqlite`: it is too young to be the only copy of somebody's data. |
| Migrations | `sql.migrate` from Blood's `pkg/sql`: embedded, forward-only, with checksums. |
| Git | The installed `git`, behind a version control interface that names no Git specifics where it can avoid them, so that Jujutsu can follow. Blood's own `pkg/git` may serve reads where it is measured to be faster and gives equal results. |
| Repository storage | Bare repositories, kept dense by geometric repacking, commit graphs and bitmaps. |
| SSH | The host's OpenSSH: `AuthorizedKeysCommand` and a forced command that calls `blood-source`. No SSH server of our own. |
| TLS | A proxy in front, such as Caddy. The server speaks HTTP. |
| Accounts | OpenID Connect and invitations. No open registration by default. |
| Web interface | SolidJS and Vite, built to static files and embedded. It uses `ui/tokens.css`, `ui/blood.css`, the fonts, icons and vessel drawing that exist. The landing page stays static. |
| Words | **Merge request** in the interface, in documentation and in our own commands. The Forgejo-compatible API, `fj`, `gt` and web addresses keep `pulls`, because clients depend on them. |
| CI | Workflows as Forgejo Actions runs them, with a runner of our own inside the same binary. |
| Runners | They connect out to the server, so they need no open port. Tailscale helps to find and add machines, and is never required. |
| Logs | A store of our own, modelled on VictoriaLogs: see phase 6. |

## Data is never lost

These rules outrank features and dates. A change that breaks one does not merge.

1. SQLite runs in WAL mode with `synchronous=FULL` and foreign keys on. The process holds a lock, so two servers cannot open one data directory.
2. A push is acknowledged only after Git has written it durably: `core.fsync=all`, `core.fsyncMethod=fsync`, `receive.fsckObjects=true`.
3. Before any migration the server takes a snapshot with SQLite's backup API, runs `integrity_check` on it, and refuses to migrate if either fails. An update makes one snapshot, however many migrations it runs. Migrations are never edited after they were merged. A binary refuses a database that is newer than itself.
4. Destructive migrations take two releases: stop using, then remove.
5. Deleting a repository, issue, merge request or account is a soft delete with a grace period. Unreachable Git objects are kept for at least 30 days, and objects of merge requests are held by refs.
6. Where the database and the file system both change, the order is chosen so that a crash leaves something that can be repaired, never something lost. `blood-source doctor` finds and explains what is left over.
7. `blood-source backup` makes one consistent copy of database, repositories, logs and artifacts while the server runs. `restore` refuses a directory that is not empty. `backup verify` restores to a temporary place and checks it with `integrity_check`, `git fsck` and a comparison of refs.
8. Tests kill the server at random during pushes, writes and migrations, and then prove that everything acknowledged is still there.

## Security

- Treat repository contents, workflow files, names, logs and Markdown as hostile input. Use `std.SecureMap` for keys that others choose.
- Never build a shell command from input. Git gets argument lists, `--end-of-options`, a clean environment and no system configuration.
- Private repositories answer 404 to those who may not see them, on every path: web, API, Git, SSH, search, events, logs, artifacts.
- Tokens are stored as hashes, have scopes and can expire. Secrets are encrypted at rest, masked in logs and never given to workflows from people without write access.
- Workflows from outside contributors wait for approval.

## Phases

Every phase ends with a working program, its tests, and up-to-date documentation.

1. **Foundation.** Done on 2026-12-27; see [what it decided](#decided-in-phase-1). Package layout, pinned Blood version, SQLite binding and `sql.Db` adapter, migrations with snapshots, configuration, HTTP server, structured logs, health, `doctor`, graceful shutdown, backup and restore of what exists, embedded web shell, builds for x86-64 and arm64. CI on GitHub for pull requests: format, lint, tests, sanitizers, both builds. `CONTRIBUTING.md`, `SECURITY.md`, templates.
2. **Git and accounts.** Version control interface and Git implementation. Accounts, OpenID Connect, invitations, sessions, tokens, SSH keys. Organisations. Public and private repositories. Push, fetch and clone over SSH and HTTPS. Maintenance and repacking. Backup of repositories. Crash tests.
3. **Web interface.** Sign-in, repository lists and creation, source browser with rendered README, licence and highlighted code including Blood (see below), history with the commit graph, diffs, blame, branches, tags, profile with commit heat map, settings, keyboard navigation and command palette. Performance budget, tested in CI.
4. **Issues and merge requests.** Issues, labels, milestones, assignees, comments, Kanban board with drag and keyboard. Merge requests with reviews, line comments, merge methods, conflicts, checks and protected branches. The Forgejo API that T3 Code, `fj` and `gt` need, with tests that run the real command lines. Webhooks.
   **Then it is deployed, and the project moves onto itself.** GitHub becomes a mirror. Later phases are pushed to Blood Source.
5. **Actions and runner.** Workflow parser, expressions, scheduler, runner in rootless containers, `uses:` actions, matrices, services, secrets, artifacts, caches, re-runs, cancelling, statuses as checks. Approval for outside contributors.
6. **Logs, easy runners, agents.** Log store, live streaming, search in logs, failed-step summaries, `blood-source` commands made for agents, adding a runner with one command, finding machines through Tailscale. The project's own CI moves over.
7. **Code search and MCP.** What [AGENT-ACCESS.md](AGENT-ACCESS.md) describes: Zoekt's query language over a trigram index, and an MCP server.
8. **Release.** Whole-system review for security, data safety, speed and accessibility. Install and upgrade guides, signed release builds, each made on a machine of its architecture, Forgejo import if it fits.

### Decided in phase 1

- **HTTP server.** Our own, in `pkg/httpd`, on top of the parser, router and encoders of Blood's `http`. Blood's server keeps a whole request body in memory and limits long replies, which does not suit pushes.
- **SQLite** 3.55.0, vendored in `pkg/csqlite`. `scripts/check vendor` compares it with the published hashes.
- **Format check.** Blood 0.0.24 has no formatter, so `scripts/check format` looks at tabs, blanks and line length. Replace it when `blood fmt` exists.
- **Builds** link against a pinned Debian 11 sysroot, for x86-64-v2 and armv8-a. CI checks which glibc symbols a binary needs.
- **Addresses.** `/api/v1/` is for the Forgejo-compatible API, `/api/blood-source/v1/` for our own. `/healthz`, `/readyz`, `/assets/`, `/brand/`, `/app.webmanifest`, `/favicon.ico` and `/index.html` are taken too. Everything else belongs to the web interface. Phase 2 has to refuse account names that clash with these.
- **Lost databases.** The file `installation` in the data directory keeps the server from starting with an empty database where there once was one.
- **Old backups** are deleted only on request, with `backup --keep N`.

### Reading source (phase 3)

Browsing code comes first in the web interface. Asked for by the user on 2026-12-27.

- **Repository page.** It opens on the files of the default branch, with the last commit for each entry. The README is rendered right below, without a click. The same goes for a README in any folder.
- **Source browser.** File tree beside the file, breadcrumbs, go to file by fuzzy name, switching between branches, tags and commits, line links and ranges, copy, raw, download, permanent link, blame and history of a file. Images are shown; binary and very large files say what they are and offer a download. Long files scroll smoothly.
- **Highlighting.** Blood is highlighted from the first version, in files, diffs, blame and Markdown code blocks, by the binary itself. No outside service, and no waiting for GitHub's support. The sources are Blood's own, all MIT: `editors/tree-sitter` (grammar and queries), `editors/textmate`, and the lexer in `pkg/syntax`, which also covers about a dozen other languages. Pick by a test on real Blood code, and cover the common languages the lexer lacks. Classes and colours are in [DESIGN.md](../DESIGN.md#code). A file that cannot be parsed still shows as plain text.
- **README.** `README.md` and its usual variants, as GitHub-flavoured Markdown: tables, task lists, footnotes, alerts, heading links, highlighted code, relative links and images that resolve within the branch being viewed. The HTML is cleaned on the server. `README` and `.txt` show as plain text.
- **Licence.** The repository page names the licence near the top, for example "MIT", as a link. Its page shows a short summary above the full text: what is permitted, what is required, what is excluded, as choosealicense.com and GitHub do, with a note that this is not legal advice. Detection compares the normalised text of `LICENSE`, `LICENCE`, `COPYING` and `LICENSES/` with the SPDX texts and gives the SPDX identifier. Several licences are all listed. A text that is not recognised says "Custom licence" and links to the file; it never guesses. No licence says so to the owner. The API gives the same result. Check the terms of the licence data before embedding it.

### Log store (phase 6)

- Lines arrive in batches with a sequence number, so that a resend is stored once. A batch is acknowledged after it is durable.
- Lines of a step are grouped into blocks. Within a block, timestamps are delta-coded, and lines are split into a template and its variable parts, so that repeated text is stored once. Blocks are then compressed with zstd.
- Each block has a Bloom filter over its words and its time range, so that search skips most blocks without unpacking them.
- Blocks are immutable. Retention removes whole blocks.
- Reading needs no special client: plain text, JSON lines, ranges by line, `tail`, `grep`, only failed steps, and server-sent events with a resume point.
- Compression and search speed are measured on real CI logs against gzip and plain zstd, and written down.

## How a phase is run

1. One T3 thread per phase, on a branch `phase/<n>-<name>` from `origin/main`. Claude Opus 5.6 at medium effort orchestrates.
2. Implementers are Claude Opus 5.6 at medium effort. Each gets a narrow part and files of its own.
3. When the phase works, GPT-6.3 Astra at medium effort reviews the changes. Gemini Helium at high effort reviews only the copy: is it easy to understand, and can it be worded better?
4. At most two rounds of review. What remains goes to "Known gaps" below, except for problems of data loss or security: those are fixed before the merge.
5. All checks pass, then the branch is merged into `main` and pushed.

Interface work uses the `impeccable` skill.

## Known gaps

From phase 1:

- If syncing the database's write-ahead log (`-wal`) fails during a commit, the commit reports an error and the database stops writing. SQLite may still bring that commit back at the next start. So an error there means "not known", not "did not happen".
- Tests kill the process and make system calls fail. None of them cuts the power.
- There is only one migration so far. Updates from one version to the next are tested with migrations made for the tests, not with two real versions of the server.
- The locks for the data directory and for backups were tested on local file systems only, not on NFS or SMB. If the database file alone is bind-mounted into two data directories, nothing notices it.
- The HTTP server got tests with malformed and ambiguous requests and a look at its security by its own builders. The reviewer from outside did not do that part. Phase 8 has to.
- `http.workers` cannot go above what the runtime allows, about 380 on a machine with 32 cores. The server refuses to start with more.
- Clients that send just fast enough can occupy all workers. Put a reverse proxy in front that waits for the whole request before it passes it on.
- An unknown web address answers 200 with the web interface, which then says that there is no such page.
- The web shell was tested in Chrome only.
- The arm64 build is made and tested on GitHub's arm64 machines, also in a container of AlmaLinux 9. In Oracle Linux 9 it was only started under emulation, not yet on a real server.
