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
| Runners | They connect out to the server, so they need no open port. Tailscale helps to find and add machines, and is never required. Being on the same tailnet gives no rights: an administrator approves each runner. Jobs run in rootless containers under an account of their own, without access to the files, keys or `sudo` of the people who use the machine. |
| Logs | A store of our own, modelled on VictoriaLogs: see phase 6. |

### The newest Forgejo and the newest Gitea

Decided by the user on 2026-12-27: compatible with the current release of **both**, not with an old Gitea. On that day these are Forgejo 17.0.5 with `fj` 0.7, and Gitea 28.5.0 with its command line `gt` 2.3.0.

- **Why it said 1.22:** Forgejo answers `17.0…+gitea-1.22.0` to this day, and we had taken over its form. `gt` 2 is made for Gitea 28 or newer and reads what stands behind `+gitea-`. So we answer `<Forgejo>+gitea-<Gitea>-blood-source-<ours>`, for example `17.0.5+gitea-28.5.0-blood-source-0.1.0`. Raise a number only once the operations that `fj`, `gt` and T3 Code use from that version work here.
- **The API is both together.** In the descriptions of both (Forgejo 17.0.0 of Codeberg, Gitea 29.0.0-dev of gitea.com, both MIT for this purpose) 424 operations have the same address, 95 exist only in Forgejo, 159 only in Gitea. We have the shared ones, and those of either side as their feature is built. Answers have the fields of both.
- **Where they contradict each other** (15 shared operations name different success codes): what both kinds of clients accept, found out by running them. If nothing suits both, Forgejo's way, and it is written down in [COMPATIBILITY.md](COMPATIBILITY.md).
- **Proof** is a run of the real `fj` and `gt` in their newest releases. Every phase looks up the newest releases, compares the descriptions again and updates the numbers here.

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

## Other people's work

This project stands on open source, so it follows the licences of what it uses. Audited on 2026-12-27, `main` and the branch of phase 3; this is what we found, not legal advice.

- **Every copy says whose it is.** Code, data, fonts and pictures from elsewhere come with their licence and copyright line, the address and version they came from, and what we changed. That also holds for a single function, a table, or a translation from another language.
- **Allowed in the binary:** public domain, MIT, BSD, ISC, Apache 2.0 with its notice, Unicode, and OFL for fonts. Ubuntu Sans Mono alone may also ship under the Ubuntu Font Licence 1.0, using Canonical’s original webfont unchanged with its copyright and full licence. Anything else is decided here first. GPL, LGPL, AGPL, and code without a licence: never copied, translated or used as a model line by line. Tools that only build or test may have other licences, and are not shipped.
- **Our own code is written from documentation, standards and what programs do.** An interface that has to match, such as the functions of `sql.Db`, may match.
- **The binary carries its notices.** Most of these licences ask for that in every copy, not only in the repository. `THIRD-PARTY-NOTICES.md` is made by a script from the packages that are really in the build, `blood-source licences` prints it, and a page of the interface shows it. `scripts/check` fails on a shipped package without a licence we allow, or when the file is out of date. The binary has them since phase 3.

| In the binary | Licence |
|---|---|
| Blood's library and packages, with what they contain from others (Unicode data, Zstandard, libdeflate, Dragonbox and so on; its `THIRD-PARTY-NOTICES.md` names them) | MIT, and those of the parts. Two of those are permissive but not in the list above, and were looked at: FDLIBM and HPND-sell-variant |
| SQLite | Public domain |
| SolidJS, its router and what they bring along, and small helpers that Vite and Rolldown add | MIT |
| Bagel Fat One, Hanken Grotesk, Commit Mono (two of them reduced to fewer characters; none reserves its name) | OFL 1.1 |
| Ubuntu Sans Mono (original variable WOFF2) | Ubuntu Font Licence 1.0 |
| Start-up code of GCC and glibc, as in every C program | With exceptions that ask nothing of the program |

OpenSSL and Git are programs of the system and not part of ours.

## Phases

Every phase ends with a working program, its tests, and up-to-date documentation.

1. **Foundation.** Done on 2026-12-27; see [what it decided](#decided-in-phase-1). Package layout, pinned Blood version, SQLite binding and `sql.Db` adapter, migrations with snapshots, configuration, HTTP server, structured logs, health, `doctor`, graceful shutdown, backup and restore of what exists, embedded web shell, builds for x86-64 and arm64. CI on GitHub for pull requests: format, lint, tests, sanitizers, both builds. `CONTRIBUTING.md`, `SECURITY.md`, templates.
2. **Git and accounts.** Done on 2026-12-27; see [what it decided](#decided-in-phase-2). Version control interface and Git implementation. Accounts, OpenID Connect, invitations, sessions, tokens, SSH keys. Organisations. Public and private repositories. Push, fetch and clone over SSH and HTTPS. Maintenance and repacking. Backup of repositories. Crash tests.
3. **Web interface.** Done on 2026-12-27; see [what it decided](#decided-in-phase-3). Sign-in, repository lists and creation, source browser with rendered README, licence and highlighted code including Blood (see below), history with the commit graph, diffs, blame, branches, tags, profile with commit heat map, settings, keyboard navigation and command palette. Performance budget, tested in CI.
   **3b. First impression.** Done on 2026-12-27; see [what it decided](#decided-in-phase-3b). The README as a shop window, installation in one step, and a fair benchmark against Forgejo and Gitea (see below). Runs beside phase 4, because it touches other files.
4. **Issues and merge requests.** Done on 2026-12-27; see [what it decided](#decided-in-phase-4). Issues, labels, milestones, assignees, comments, Kanban board with drag and keyboard. Merge requests with reviews, line comments, merge methods, conflicts, checks and protected branches. The Forgejo API that T3 Code, `fj` and `gt` need, with tests that run the real command lines. Webhooks. Forks, and merge requests from them. The settings marked 4 in [SETTINGS.md](SETTINGS.md).
   **Then it is deployed, and the project moves onto itself.** GitHub becomes a mirror. Later phases are pushed to Blood Source. **Phases 4b and 5 then run side by side**, so that the project can soon run its own CI (asked for by the user on 2026-12-27).
   **4b. Large files and full settings.** Git LFS and fast clones (see below). Everything in [SETTINGS.md](SETTINGS.md) that is marked 4b: deploy keys, mirrors, tag protection, releases with assets, wiki, templates (done), topics, stars and notifications, chat webhooks. It is built after the first deployment. Then `blood-source import` for [moving from Forgejo or Gitea](#moving-from-forgejo-or-gitea), which each later phase extends.
5. **Actions and runner.** Workflow parser, expressions, scheduler, runner in rootless containers, `uses:` actions, matrices, services, secrets, artifacts, caches, re-runs, cancelling, statuses as checks. Approval for outside contributors. Also the first part of easy runners: adding one with one command, and finding machines through Tailscale. **It ends with a live test:** a real machine beside the deployed server is found through Tailscale, becomes a runner, and runs this project's own workflow for x86-64.
   **5b. Speed and memory.** After 4b and 5, before 6 (asked for by the user on 2026-12-28). Everything in [BENCHMARK.md](BENCHMARK.md) where Blood Source is behind: the first visit in a browser, pages that nothing was kept for, memory under load and idle, pushes, and what travels. Goal: ahead of both others wherever that is possible without weakening durability, security or what a page shows; where it is not, say why with a measurement.
6. **Logs, easy runners, agents.** Log store, live streaming, search in logs, failed-step summaries, `blood-source` commands made for agents, and whatever the live test of phase 5 showed to be missing for runners. The project's own CI runs on Blood Source. GitHub is a Git mirror only. Arm64 jobs wait for a native runner. From the [benchmark](BENCHMARK.md) of phase 3b, where we were behind: the API gives a part of a file and a whole comparison in one answer, so that agents read far fewer tokens.
7. **Code search and MCP.** What [AGENT-ACCESS.md](AGENT-ACCESS.md) describes: Zoekt's query language over a trigram index, and an MCP server. The search is built on a [rewrite of Zoekt in Blood](AGENT-ACCESS.md#the-rewrite-of-zoekt) that exists already, and not written anew (decided by the user on 2026-12-28).
   **7b. Packages.** Container images and generic files first, on the store for large files. Others by demand.
8. **Release.** Whole-system review for security, data safety, speed and accessibility. Install and upgrade guides, signed release builds, each made on a machine of its architecture.

### Decided in phase 1

- **HTTP server.** Our own, in `pkg/httpd`, on top of the parser, router and encoders of Blood's `http`. Blood's server keeps a whole request body in memory and limits long replies, which does not suit pushes.
- **SQLite** 3.55.0, vendored in `pkg/csqlite`. `scripts/check vendor` compares it with the published hashes.
- **Format check.** Blood 0.0.24 has no formatter, so `scripts/check format` looks at tabs, blanks and line length. Replace it when `blood fmt` exists.
- **Builds** link against a pinned Debian 11 sysroot, for x86-64-v2 and armv8-a. CI checks which glibc symbols a binary needs.
- **Addresses.** `/api/v1/` is for the Forgejo-compatible API, `/api/blood-source/v1/` for our own. `/healthz`, `/readyz`, `/assets/`, `/brand/`, `/app.webmanifest`, `/favicon.ico` and `/index.html` are taken too. Everything else belongs to the web interface. Phase 2 has to refuse account names that clash with these.
- **Lost databases.** The file `installation` in the data directory keeps the server from starting with an empty database where there once was one.
- **Old backups** are deleted only on request, with `backup --keep N`.

### Decided in phase 2

[GIT-AND-ACCOUNTS.md](GIT-AND-ACCOUNTS.md) describes how it works. What later phases have to know:

- **One place decides who may do what:** `bs.access.decide`. Whoever may not read a repository gets the answer for something that does not exist, on every path.
- **A push** is written down before Git starts. A hook shows the changes to the server, which can refuse them. Git's answer is held back until everything is on disk and recorded. A push that a crash interrupts is compared with the repository at the next start.
- **Replaced commits** are kept for 30 days by refs under `refs/blood-source/kept/`, which clients do not see in lists.
- **Events** are recorded in the transaction of the change itself. Search, webhooks and CI follow them with `bs.events.unread` and `advance`, as `bs.activity` does.
- **Git 2.43 or later** is needed. Every Git that the server starts holds a lock, so that the next start ends those that a crash left running before it repairs anything.
- **New repositories are private** unless the request says `private: false`.
- **Three roles in an organisation:** owners, writers and readers. The compatible API shows them as three teams. Since phase 4b there are teams of one's own beside them.
- **Agents** are accounts that belong to a person and never may do more than that person.
- **OpenSSL** 3 is loaded from the system when it starts, for passwords and for HTTPS to the identity provider, whose certificate is always checked.
- **Git LFS is not included in phase 2.** It came in [phase 4b](#decided-in-phase-4b), with a store, backups and checks of its own.

### Reading source (phase 3)

Browsing code comes first in the web interface. Asked for by the user on 2026-12-27.

- **Repository page.** It opens on the files of the default branch, with the last commit for each entry. The README is rendered right below, without a click. The same goes for a README in any folder.
- **Source browser.** File tree beside the file, breadcrumbs, go to file by fuzzy name, switching between branches, tags and commits, line links and ranges, copy, raw, download, permanent link, blame and history of a file. Images are shown; binary and very large files say what they are and offer a download. Long files scroll smoothly.
- **Highlighting.** Blood is highlighted from the first version, in files, diffs, blame and Markdown code blocks, by the binary itself. No outside service, and no waiting for GitHub's support. The sources are Blood's own, all MIT: `editors/tree-sitter` (grammar and queries), `editors/textmate`, and the lexer in `pkg/syntax`, which also covers about a dozen other languages. Pick by a test on real Blood code, and cover the common languages the lexer lacks. Classes and colours are in [DESIGN.md](../DESIGN.md#code). A file that cannot be parsed still shows as plain text.
- **README.** `README.md` and its usual variants, as GitHub-flavoured Markdown: tables, task lists, footnotes, alerts, heading links, highlighted code, relative links and images that resolve within the branch being viewed. The HTML is cleaned on the server. `README` and `.txt` show as plain text.
- **Licence.** The repository page names the licence near the top, for example "MIT", as a link. Its page shows a short summary above the full text: what is permitted, what is required, what is excluded, as choosealicense.com and GitHub do, with a note that this is not legal advice. Detection compares the normalised text of `LICENSE`, `LICENCE`, `COPYING` and `LICENSES/` with the SPDX texts and gives the SPDX identifier. Several licences are all listed. A text that is not recognised says "Custom licence" and links to the file; it never guesses. If no licence is detected, every reader of the code sees that too. The API gives the same result. Check the terms of the licence data before embedding it.

### Decided in phase 3

How it is built is in [WEB.md](WEB.md), and how it looks in [DESIGN.md](../DESIGN.md).

- **One question for each page.** A page asks the server once, at an address of its own, and the answer has everything that is in the first picture. What takes long is left out after a set time and fetched afterwards, so that a page never waits for it.
- **Pages are fetched before the click**, when the pointer rests on a link, and are kept in memory. The server answers with an ETag.
- **Page budgets and browser measurements** run by hand. See [PERFORMANCE.md](PERFORMANCE.md).
- **Highlighting and Markdown** are packages of our own in `pkg/`, and work on the server. No code runs in the browser for them. [HIGHLIGHTING.md](HIGHLIGHTING.md) has the choice.
- **Pictures and badges of other hosts** in a README are fetched through the server's signed image proxy by default (falling back to links when `markdown.image_proxy` is off), preserving visitor privacy and the strict content security policy.
- **Licences** are recognised from the texts of SPDX. A text that differs is a "Custom licence": it never guesses. [LICENCES.md](LICENCES.md).
- **The heat map** counts the commits of the default branch by the day in the author's own time zone, and shows to each visitor only what that visitor may see. [GIT-AND-ACCOUNTS.md](GIT-AND-ACCOUNTS.md) has the details.
- **A deleted branch** can be brought back for 30 days. A tag cannot: its button says so.
- **Merges are compared with their first parent.**
- **New organisations are private** unless somebody chooses otherwise.
- **Errors have codes.** `server/src/errors/codes.txt` is the list, and the interface words them.

### Decided in phase 3b

How to install is in [INSTALL.md](INSTALL.md), how a release is made in [RELEASING.md](RELEASING.md), and what was measured in [BENCHMARK.md](BENCHMARK.md).

- **Nothing is published yet.** The release workflow builds archives and tests installation with a temporary key when disposable guests are available. Maintainers sign and draft releases on a trusted machine. The first release waits for the security review. Until then `install.sh` says so and changes nothing, and the README shows the container that is built from source.
- **The first administrator** is created in the browser with a link from the server's log. Its code has 120 random bits, is compared in constant time, and works once and only while there is no account. Checking it and creating the account are one step in the database, so of two at once only one wins. Strangers who guess cannot keep the owner out. [SIGN-IN.md](SIGN-IN.md#the-first-administrator) has the limits.
- **An upgrade makes two backups with the old program**, one while the server runs and one after it stopped, so that nothing confirmed is missing. The script never deletes a backup, and going back never deletes data: it moves it aside.
- **The script starts nothing if in doubt.** If the settings or the data are not those of the server that ran before, it leaves the server stopped and says why, because an empty server would take pushes.
- **Releases are signed with an OpenSSH key** whose public half is in the script. There is no option to go on without the check.
- **The container is based on AlmaLinux 9**, the system our tests use. INSTALL.md has the comparison of sizes.
- **The benchmark's rules were published before anything was timed**, in `bench/TASKS.md`, revised during the trials, and final before the run that is reported. Every number comes with its spread, and a difference inside the spread is called no clear difference.
- **Who last changed what is kept in files**, under `cache/last-commits/`, and continued from an earlier commit. The first page of a large repository then no longer depends on memory. They are only copies: losing them costs time and nothing else.
- **Git that is slow to go away is not an error.** If it said everything within its time, the page is shown and marked as not complete.

### Decided in phase 4

How the parts work together is in [ISSUES-AND-MERGE-REQUESTS.md](ISSUES-AND-MERGE-REQUESTS.md) and [BACKGROUND-WORK.md](BACKGROUND-WORK.md).

- **One table and one numbering** for issues and merge requests, as Forgejo's API has it. Numbers are never given twice, not even after something was deleted for good.
- **A merge is one step.** The database first writes down what is to be merged, then Git moves the branch, then one transaction records the merge, the closed issues and the deleted branch. After a crash the server looks at the branch and either finishes or forgets. Merging makes the commits in a directory of its own, so a merge that fails leaves no objects behind.
- **The commits of a merge request stay in the repository it goes to**, under refs that only the server writes. So nothing is lost if a fork or a branch goes.
- **Forks are full copies.** Shared storage would lose objects when the original is packed or deleted, or show them when it becomes private. A fork of a private repository stays private for ever.
- **Rules for branches are asked in one place**, for pushes over HTTP and SSH, the API and the interface alike. A rule that we do not enforce is refused with an error, never accepted in silence.
- **Texts keep their versions.** Whoever changes a text says which version they saw, and gets both texts back if somebody was faster.
- **The order on the board** is kept by the server. A move says beside which card, not at which place, so two people who move at once both get what they meant.
- **References to what somebody may not see** are plain text for that person, without a title and without a link, and they are not counted.
- **Webhooks never reach internal addresses** unless an administrator names them. The address is looked up once, checked, and that one is connected to. Redirects are not followed. What a webhook sends holds nothing of other repositories that not everybody may read.
- **Secrets that have to be read again**, such as those of webhooks, are encrypted with a key beside the database. The key is in every backup, so a backup has to be kept as safe as the server.
- **Merging as soon as the checks pass** waits for the checks of the newest commit, also while there are none yet, if an earlier commit had some.
- **The newest Forgejo and Gitea** are what tests compare with. The official servers were asked in containers. The form of their answers is in `tests/clients/shapes.json`.
- **Exit codes and short answers for agents.** `blood-source issue`, `mr` and `waiting` ask any server over HTTP. An answer that leaves something out says so.
- **Waiting** lists work that needs you. [Notifications](WEB.md#following) say what changed.
- **The importer** can keep numbers and dates: no table prevents that. Authors without an account have separate historical identities.

### Decided in phase 4b

*Following*, see [Background work](BACKGROUND-WORK.md#notifications) and [the page contract](WEB.md#following)

- Stars are public bookmarks. Watching everything, participating and hearing nothing are separate choices. Without a choice you hear about conversations you join.
- One notification per person and subject. New activity makes it unread again. The server checks rights when listing, counting and marking. A switch hides the part and its notifications together.

*Planning a move.* [IMPORT.md](IMPORT.md) describes the command and the design for copying later.

- **The command reads the old installation.** The server gets no new access to files. SQLite sees only private copies of the database and WAL. That costs extra space and avoids creating side files in the old directory.
- **Check the layout before counting.** The [four release lines](OLD-LAYOUT.md) include several layouts. Both Forgejo lines shared the numeric version markers but differed in the set of migrations.

*Dependencies*, see [Issues and merge requests](ISSUES-AND-MERGE-REQUESTS.md#issues)

- **What somebody may not read neither shows nor holds them back.** Forgejo and Gitea show a placeholder and refuse to close. That tells that something hidden is there. The price is that somebody can close what waits for something they do not know of.
- **On for every repository, also for those that were there before,** as with both servers. Without a dependency it changes nothing.

*Time tracking*

- **On for every repository, and only for those who may write,** as with both servers.
- **Everybody who may read an issue sees who spent how much time on it.** Forgejo and Gitea show readers only their own entries in the lists, but tell of all in the timeline. One rule is easier to understand.
- **Nobody writes down time for somebody else, unless they administer the repository.** Both servers quietly take the caller instead. Here it is refused.

*Another tracker for the issues*, see [Issues and merge requests](ISSUES-AND-MERGE-REQUESTS.md#issues)

- **Patterns run on the engine of Blood's package `regex`,** which reads a text once, whatever the pattern is. So it has no lookaround and no backreferences, and patterns that need them are refused. On top of that come limits on length, and 0.1 seconds for all texts of a page.
- **The address of an issue has to have `{index}`, and nobody can put a placeholder into the name of the host.** Forgejo and Gitea take an address without it, and then every link leads to the same place.
- **Only plain addresses are links outside.** They carry `nofollow noopener noreferrer`, so the other site does not learn from which private page somebody comes.

*Signed commits*, see [Git and accounts](GIT-AND-ACCOUNTS.md#signed-commits)

- **SSH signatures only.** OpenPGP would need another library, or GnuPG on every server, and a place for people's keys. A branch that asks for signatures refuses it, because it cannot be checked.
- **Checked in the server, not by `ssh-keygen`.** OpenSSL is loaded anyway, a page with 100 commits would start 100 programs, and nobody has to install OpenSSH for it. The tests compare the result with Git's own.
- **A signature counts for the committer's address, and only as long as the key and the address are there.** "At that time" cannot be proven: the dates are written by whoever signs.
- **The server signs with a key of its own what it makes,** instead of refusing merges. It vouches only for the committer that it knows, so not for a name that a client sends.
- **One rule for all ways to merge.** With a squash the commits do not get into the branch, but who made them is what the rule asks for.
- **The noreply address counts by its beginning.** A push does not know under which name people see the server. A key of the account of that name is needed all the same.

*Teams*, see [Git and accounts](GIT-AND-ACCOUNTS.md#who-may-do-what)

- **Teams beside the roles, not in their place.** Roles stay the simple way for a small organisation, and nothing changes for those that are there. A team is for what a role cannot say: some repositories, or some parts.
- **Merge requests need the right to read code.** A merge request is code with a talk beside it. With a right of its own it would have shown the code to people who were not given it. Forgejo lets one choose that combination; here it gives nothing, and the page says so.
- **A team never administers and creates no repositories.** Both would give the owner of a team a way to more rights than somebody meant to give.
- **Parts that do not exist yet can be chosen already,** so that nobody has to go through all teams again when they come. The page says that they do nothing until then.

*Transfers*, see [Git and accounts](GIT-AND-ACCOUNTS.md#who-may-do-what)

- **An offer changes nothing,** also not who may read. Forgejo and Gitea give the receiver the right to read while they decide. Here somebody who types a wrong name has shown nothing but the name of the repository.
- **It ends after 14 days by a reliable clock.** An offer that nobody answers must not give the repository away a year later, when nobody thinks of it.
- **Accepting asks again** whether the sender may still give it away, and whether the receiver may have one more. Between the two everything can have changed.
- **Two answers of the API, as in Forgejo:** 202 if it happened, 201 if it waits.

*Packing and the worker.* [BACKGROUND-WORK.md](BACKGROUND-WORK.md#the-worker) says how both work.

- **Packing is done by the server, not by the worker.** It was in the worker first, and the server checked the result. But old packs are deleted afterwards, and checks that find damage do not find an index that was written on purpose to name objects that are not there. To be sure, the server has to make the index of each new pack itself. Measured with rust-lang/rust, 3.7 million objects, Git 2.56.1, four cores of a busy PC, on 2026-12-28: packing everything took 43 s and 2.1 GB of memory, and making an index of that pack 145 s and 1.7 GB with two threads, before any index over all packs. So a worker that packs costs more than it saves. The price is that a restart in the middle of packing repeats it.
- **The worker is for what comes from other servers,** and the server does not trust it: a Linux user of its own, orders that only the server writes, results that are read like a request from the internet.
- **One way in for objects that a worker made:** copied, read from beginning to end by Git, with an index made here. They are only added, and nothing is deleted for them.
- **Rights of files, and the sandbox of systemd on top.** A repository is opened to the worker's group for as long as a job is about it. The alternative was to have all of them open to the group all the time, which would have meant going through every file at the upgrade and after each push. Users for each job (`DynamicUser=`) would need root when a job begins.
- **The server is in the group of the worker,** not the other way round. So it needs no capability to give files to that group, and the worker has no group that it could use elsewhere.
- **With `worker.user`, the server never starts a worker itself.** That one would have every right that the user of its own takes away. Jobs fail then, and the log says why.
- **An upgrade stops both services.** Nothing of value runs in the worker that could not begin again.
- **65% of the memory for the server, 25% for the worker,** so that both together leave something for the rest of the machine.
- **A job is a directory, and its state is what is in it.** No table and no message carries it, so the server and the worker can end and begin again in any order.
- **Packing happens beside the repository,** with symbolic links to its packs. The index over all packs and the commit graph are copied there, because Git writes through a symbolic link into the repository. The probe found that.
- **What the database names of merge requests and of runs that are not done counts like a ref** when a full pack leaves objects out. The alternative was to repair missing refs first, but then a full pack without a server would need all of the code of merge requests.
- **The old packs go only if they were read,** and new ones that would lose something that is needed now are not brought in at all.
- **Whoever makes objects outside of a push holds the repository** until a ref leads to them, and a full pack deletes only while nobody does. The alternative was to check everything again under the lock before each ref and to fail if something was gone. Waiting is simpler, and nobody gets an error for it.
- **Owners take turns with packing,** so that somebody with a thousand repositories does not hold up everybody else.
- **One rule for everything that is deleted for its age** ([the list](BACKGROUND-WORK.md#what-is-deleted-for-its-age)): after a jump of the clock by more than a day, nothing is old until the whole wait has passed. A clock that counts only while the machine runs was considered, but it begins again with each start. So the server writes down now and then what the clock says, and while it runs it adds up small steps, too. A step of less than a day across a restart cannot be told from a server that was off, so many of those still add up.
- **A worker that hears nothing for five minutes begins again,** so that it never stays with a data directory that was moved away.

- **A deploy key is a subject of its own** in `bs.access.decide`, not an account with few rights. So nothing that asks for a person can take it for one, and what it may do is one line there: read, and write if somebody said so. [SSH.md](SSH.md#deploy-keys) has the rest.
- **Whoever adds a deploy key answers for it,** as for a webhook, and `bs.makers` switches off what they made when they lose the repository. Otherwise somebody who leaves could keep a way in.
- **A deploy key stands behind the runs of Actions that its pushes start,** although no account does. Otherwise the token of a job could outlive the key that started it.
- **Rules for tags let through only who is listed,** administrators and deploy keys included, as Forgejo does it.
- **Regular expressions are our own,** in `bs.regex`: Blood has none, and most libraries have expressions that never end. This one knows less and always ends.

*Webhooks for chats.* [ISSUES-AND-MERGE-REQUESTS.md](ISSUES-AND-MERGE-REQUESTS.md#chats-packagist-and-sourcehut) says how they behave.
- **The stored payload stays the one JSON,** and the message is made from it when it is sent. So there is one place that decides what a webhook may hear, whatever it is for.
- **Text of people calls nobody and makes no links.** Anybody can open an issue, and its title goes to a room full of people.
- **A token stays with the address it was entered for,** so an administrator cannot send the token of somebody else to a server of their own.
- **From public documentation only, and it says so.** Nobody here has an account at all ten services. The interface says nothing about it, the documents do.
- **`webhooks` got new columns instead of a new table,** although `kind` now says `gitea` for a chat: another list of allowed words needs a new table, and dropping the old one would have deleted the log.

*Large files, the server side.* [LARGE-FILES.md](LARGE-FILES.md) has all of it.
- **The store knows nothing of Git LFS** (`bs.large`): files by their SHA-256, each once, and a list of the tables that refer to them. Attachments and packages can use it later.
- **Two steps of 30 days** until an unused file is deleted: first the repository loses it, then the store. A new reference saves it at any time.
- **What is in use is read from Git's objects**, all of them, once a day where something changed and once a week elsewhere. A push never waits for it. Any small file with `sha256:` and the hash counts, not only pointers that we understand, and a look that may have missed something changes nothing.
- **This look only marks. Before a repository loses a file, everything is read:** all bytes of all files are searched for its hash, and Git compares every object with its id. That is rare, because it happens once for all files whose 30 days are over.
- **A pointer is what git-lfs takes for one:** the first 1024 bytes decide, whatever comes after them. One function says so for transfers, pages and `media/`.
- **Large files never hold up a merge request.** If looking for them takes too long while somebody waits, a task does it, and until then the repository says that files may be missing.
- **A repository has only the files that somebody brought to it.** That somebody else has a file is never told, and whoever uploads it sends all of it.
- **Off stops new uploads and new locks.** Downloads go on, or clones of older commits would break.
- **`raw/` has the pointer, `media/` has the file**, as with Forgejo and Gitea. Archives have the files up to 32 MiB, unlike theirs: an archive is for people without git-lfs. Larger ones stay pointers because Git holds each file whole in memory, 576 MB for one of 300 MB in a ZIP.
- **The credential from SSH is encrypted, not stored:** for one repository, one direction, one key, 30 minutes. Rights are asked anew each time.
- **Uploads have places of their own in the web server**, not among those of `http.exchanges` as planned: they need no process of Git, and git-lfs opens eight at once, which is too many for the 16 places of a small machine. Eight for one person, 24 in all. What is announced and has not arrived takes no room from others. Nobody's upload ends because the disk is short of room for somebody else's.
- **A push without git-lfs ignores locks.** git-lfs checks them before pushing, and the server only keeps the list.
- **Taking away the lock of somebody else** needs the right to administer the repository.
- **The limit of an owner** counts each file once, not what others bring with merge requests, and never refuses a fork. A file that counts already can always be uploaded again, by those who may read a repository that has it. Others are told what they would be told of a new file.
- **Backups have format 4.** Older versions of Blood Source cannot restore them.

*Templates*, see [Issues and merge requests](ISSUES-AND-MERGE-REQUESTS.md#templates)

- **What is documented counts, where the two servers do something else:** `$$NAME` keeps the text. [COMPATIBILITY.md](COMPATIBILITY.md#repositories-where-blood-source-differs-from-forgejo) lists what else is different.
- **Copying asks for the right to see each part.** Readers do not see the webhooks and rules of a repository, so a template does not give them away.
- **A webhook without its secret is switched off** and not sent unsigned.
- **A mistake in the file refuses,** instead of making a repository in which variables are left over.
- **It is not a fork.** Nobody is told later where it came from, so a private template tells nobody about itself.

*Large files, the pages.*
- **An attachment is seen by whoever may read a text that uses it.** Its address alone gives nobody the file, unlike at servers where knowing it is enough. [ISSUES-AND-MERGE-REQUESTS.md](ISSUES-AND-MERGE-REQUESTS.md#files-at-issues-and-comments) has the rules.
- **Earlier versions of a text keep their files.** Everybody can read those versions, and a file that went with an edit would be lost without a warning.
- **One table says what uses an attachment.** The files of releases have a column there.
- **The setup is a commit like any other**, made by whoever asked and with the rules for pushes. So it can be read, changed and taken back, and nothing is hidden in the database.
- **`fetchexclude = *`, not a list.** Whoever wants large files out of clones wants all of them out, and a list would have to follow every new pattern.
- **A hint counts binary files only.** Texts get much smaller in Git, and a dump or a generated file is rarely meant for Git LFS. The limit counts every file, because whoever sets it wants a certain end.
- **A push that a limit refuses names the command that helps.** Nothing but plain file endings and paths gets into that command, because people copy it into a shell.
- **A new repository gets the setup with one tick:** images, design files, video and audio, left out of clones. The settings have every kind, own patterns and the merge request. If the commit fails, the repository stays and the settings open.
- **A picture in a text keeps the place where somebody put it**, while they go on typing. The text cannot be sent before its files are there, because a text that names a missing file is worse than a short wait.
- **Files that a program attached can be deleted without a question**, because the same place offers to bring them back.
- **The largest files in history are looked for on request.** It reads the directories of all commits, which nobody should wait for, and most repositories never need it.
- **Unused files can go before their 30 days**, but never without the thorough look. The button asks for it, and the same step deletes as always, so there is one place where a repository loses a file.
- **An archive that cannot be whole breaks off.** It never has the `ETag` of a whole one, and never ends as if nothing were missing.
- **What somebody chose in `.lfsconfig` stays.** The setup only adds what is not there.
- **Small pictures are made in a process of their own** with little memory and time, because the picture can come from anybody. Blood's package `image` reads them. It is under the MIT licence, and its notices are in [THIRD-PARTY-NOTICES.md](../THIRD-PARTY-NOTICES.md).

*Releases and topics.* How they work is in [RELEASES-AND-TOPICS.md](RELEASES-AND-TOPICS.md).
- **A release is public only once its tag exists.** The transaction that records the push of the tag publishes it, with everything that was changed at the same time, so there is no state in between, also after a crash. If the tag cannot be made, nothing has changed.
- **Making a tag is a push**, with its checks, its record and the hold of the repository. Rules for tags need no second place.
- **A push never hides a release.** If its tag is moved or deleted, it says so and stays. A release that disappears because of `git push --delete` would be a loss that nobody asked for.
- **Deleting a release leaves the tag.** The dialog says so, and where the tag can be deleted.
- **A file in the list of a release belongs to that release alone.** A text that names its address elsewhere is a link and no use. Otherwise an issue could open the file of a draft to everybody, or keep somebody from deleting it. The notes have ordinary attachments.
- **A transfer may bring an owner over the limit for files of releases.** Refusing it would be an error that whoever transfers cannot mend. New uploads are refused until there is room.
- **A name is there once in a release.** Two files with the same name have the same address, and nobody could tell which one they get. That is why `gt release upload --clobber` does not work.
- **The owner of the repository pays for the files**, with a limit of its own. Jobs upload most of them, and a job has no account to pay with.
- **No history of the notes.** A change says what it began with, so nobody overwrites another by accident.
- **Topics of a private repository are nowhere for others**, also not in the number beside a suggestion.

*Wikis.* [WIKI.md](WIKI.md) has all of it.
- **A wiki is a row among the repositories**, with the number of the one that it belongs to. So backups, packing, checks, limits and deleting need not know of wikis, and the layout on the disk stays as it is.
- **Triggers keep what the two have in common the same.** The alternative was to change both in every place that renames, transfers, hides or deletes, and to forget one some day.
- **A push to a wiki does nothing but change the wiki.** Its events have names of their own, so no list of what reacts to a push has to leave wikis out.
- **Whoever saves a page that somebody else changed meanwhile is told**, and both texts stay. Clients that do not send which version they read get what the other servers do: the later one wins, and the earlier is in the history.
- **A page never replaces another one**, although both servers do that when a page gets the title of another.
- **Files are named as Forgejo and Gitea name them**, so a wiki can move without a change to it.
- **The webhook for a page comes from the record of the push**, not from the code that saves, so neither a crash nor a new way to save can make the two differ.

### Decided in phase 5

How it works, and what is built, is in [ACTIONS.md](ACTIONS.md).

- **Actions are off** in each repository until its owner switches them on. An upgrade starts nothing.
- **The server decides about jobs, the runner about steps.** Both use `pkg/workflow`, which only computes.
- **A job that got lost fails.** It is never given to a second machine, because nobody knows what it did before. People can run it again.
- **What a run may do** follows from where its event came from, before the workflow is read. Runs from forks get no secrets and a token that only reads, whoever opened them, and wait for approval. `permissions:` only takes away.
- **Where a protected branch does not count the approval of whoever pushed last**, and a job pushed last, one extra approval is needed: whoever let the job push may be among those who approve.
- **The token of a job ends when somebody asks for the end of the job**, and not when the machine has ended it. It also needs somebody with the right to it who stands behind the run, at each request.
- **The names of checks of Actions belong to the server**, in every repository. A protected branch that asks for one is only satisfied by the run.
- **Without a `concurrency` group**, a new push ends the run of the one before.
- **`uses:`** without an address means github.com, as in most workflows.
- **Setting up a runner takes over nothing.** What has one of its names already stops it, and removal only takes what a record or the thing itself shows to be from setup.
- **A unit of root watches the rules** that keep jobs away from the machine, and stops all jobs while any part is missing. The account of the runner cannot start them again.
- **Artifacts are kept on the server or in an S3 bucket, caches on the runner's machine.** Losing a cache only costs time.
- **Artifacts and logs have their own files**, not the store of large files: they go when their days are over, and that store keeps what nobody uses for 30 days more.
- **Our own CI** uses [the same workflows](CI.md#on-our-own-runner) for pull request checks and sanitizers. The three runner suites need the full local check. Run arm64 jobs only where a native runner is available.
- **Backups have format 5** since logs and artifacts are in them. Older versions of Blood Source cannot restore them.

### Languages (from phase 3)

The interface is built for many languages and ships in English (`en-GB`) only. Adding one later means adding a file, not changing code.

- **Catalogues.** gettext PO, in `locales/`: `en-GB.po` is the source, one more file per language. PO has comments for translators, contexts, plural forms and a mark for outdated translations, and Weblate and the usual editors read it. We use the file format only, not GNU's library or tools.
- **Keys.** `msgctxt` holds a stable key such as `repo.commits`, `msgid` the English text, and `#.` a comment wherever the text alone does not say where it stands or what a placeholder is.
- **Compiled at build time.** `scripts/pack-i18n` checks the catalogues and writes one typed module per language for the web. A wrong key or a missing value is then a type error. No message is parsed in the browser and nothing needs `eval`, which the content security policy forbids. No library of messages at runtime: on 2026-12-27 the start page had 2.2 KB of its 52 KB left. Measure what this adds.
- **Loading.** A browser gets its own language only. Once the texts of a language weigh on the budget, split them by part of the interface, as the pages are.
- **Whole sentences.** Never glue a sentence together from parts, or add an "s". Placeholders have names. A link or a name in bold inside a sentence is a named slot in the message. Plural forms come from `Intl.PluralRules`; the plural expression in a PO header is never executed, and one that does not fit the language fails the check. One message counts one thing.
- **Numbers, dates, sorting.** Only through `web/src/app/language.ts`. Paths and Git's own order stay sorted by bytes.
- **What stays English.** API answers, webhooks, logs, the command line and what `git push` prints. Tools and agents read those. Every API error has a stable code beside its English message, and the interface picks its own text by that code.
- **The server.** It writes no text for people beyond that yet. E-mails will be the first; then `scripts/pack-i18n` also writes Blood functions from the same catalogues. Not before.
- **Choosing a language.** Account setting, then a cookie, then `Accept-Language`, then English. Built with the second language; until then there is no menu with one entry. Page answers stay free of language, so that their caches and ETags do not split.
- **Checks.** `scripts/check` fails on missing, unused or malformed messages, on placeholders that differ between languages, and on text written straight into a component (also in `title`, `aria-label`, `placeholder` and `alt`). For manual layout checks, `scripts/pack-i18n --made-up` generates `en-XA` with accents and longer texts. Code, hashes and paths always run from left to right.
- **Fonts.** The shipped files cover Western European languages. Others need more of the font, loaded by `unicode-range`, or the system font. To solve with the first such language.
- **Contributed translations** are under MIT like the rest, and the contributing file says so.

Considered: ICU MessageFormat (its libraries take 10 KB or more; its syntax is harder for translators), MessageFormat 2 (Weblate cannot read it yet), Fluent (large at runtime), Lingui (its Solid package is for Solid 1), Paraglide (every language in every page, or the whole interface once per language).

### Scheduled and background work

Asked for by the user on 2026-12-27: like the cron tasks of Forgejo, but quick, in our own code, and not disturbed when the server restarts. Two independent studies (Gemini Neon, Claude Opus) came to the same core. Decided the same day:

- **`serve` alone opens the database.** Two writing processes lost 37% of the writes in one probe, and in the other a paced writer failed with `Busy` after 5 s beside one that never paused. Threads on our pool waited 50 ms at most in that test.
- **What takes seconds or less stays in `serve`:** expiry, schedules, deadlines, webhooks. Separate threads for network, database and heavy work, so that a slow webhook holds up nothing else. A restart delays these by seconds and loses none.
- **What takes long goes to `blood-source worker`:** a second process of the same binary with its own systemd unit, for packing, mirrors, clean-up of large files, and later indexes. It goes on while `serve` restarts, crashes or is upgraded. *Changed in [phase 4b](#decided-in-phase-4b): packing is back in `serve`, and the worker is for what comes from other servers.*
  - It never opens the database and **never writes into a repository**. `serve` gives it a job by socket and a directory `<data>/work/<id>/` with links to the packs. It writes there, syncs, and renames the result to `done`. `serve` checks the result, then takes the repository's lock, checks again what today's maintenance checks, and installs it.
  - So the result waits on the disk for as long as `serve` is away. There are no leases that run out. A `flock` that its Git inherits shows whether a job is alive. The worker's Git does not hold `git.lock`, because `serve` ends whoever does when it starts.
  - `serve` and worker may be of different versions during an upgrade: the old worker stops its Git and exits without counting a try. A result in an unknown format is thrown away and the job repeated.
  - Without that unit, as in a container, `serve` starts the worker as its child. Then there is still one thing to start, and restarting the whole container repeats the step that was running.
- **Tables:** `tasks` (kind, subject, state, due time, attempts, step, last error; one open task for each kind and subject) and `schedules` (rule, zone, next and last run, duration, result). The number of attempts is committed before the work, so that a task which crashes the server cannot do so for ever, and it waits longer after each crash, so that the server can be used in between. After too many it is `failed`, and `doctor` says so. A missed schedule runs once, not once for each time missed.
- **Nothing polls.** Whoever commits a task rings a bell; the scheduler sleeps until then or the next due time, at most a minute because clocks get changed. It works on what is due, by index, and never walks all repositories.
- **Low priority is what keeps pages quick,** not the second process. In probes with two cores, the slowest 1% of requests that need Git took 48 ms beside a repack as today, 7 ms with `nice`, idle I/O and one thread, and 2 ms without a repack. A real small server has yet to confirm that.
- **Clean-up never deletes wrongly:** mark, wait for the time of grace, check again in the deleting step, keep when in doubt. In batches that let others write in between.
- **Never automatic:** creating or deleting repositories whose directory is missing, as Forgejo and Gitea offer. The disk may just not be mounted. `doctor` reports it.
- **For people and agents:** `blood-source tasks list`, `show`, `run`; a page for administrators; our API; `/api/v1/admin/cron` with the names Forgejo and Gitea use, for tasks that do something here.
- **Schedules of workflows** (phase 5): UTC unless a zone is given; a time skipped in spring moves forward, one that comes twice in autumn runs once.

| When | What |
|---|---|
| Phase 3b | `OOMPolicy=continue` in the unit of `serve`. By default systemd stops the whole server when the kernel ends one Git for lack of memory |
| Phase 4 | Low priority, fewer threads and a memory limit for the Git of maintenance. The two tables and the scheduler, with webhooks first, then the hourly clean-up. The bell in place of the two loops that look four and five times a second. `tasks`, `/admin/cron`, `doctor` |
| Phase 4b, first job | Done: packing beside the repository, the worker with its unit, and before that a probe of a full repack, which leaves objects out while people push. Then packing back in `serve`, and a user of its own for the worker. [Mirrors](MIRRORS.md) use the worker for fetches and pushes |
| Phases 5 to 7b | Schedules and deadlines of workflows, expiry of logs and artifacts, search index, packages |

Each step has tests with `kill -9` of `serve`, the worker and Git at every stage. If the probe shows no safe way for full repacks, those stay in `serve`.

**Against the worker:** repeating a repack costs little (34 s for rust-lang/rust, 5 s for git/git), and restarts are rare. It was built all the same, because mirrors and indexes take longer, and because its memory can be limited apart from the server's. For packing, the argument against it won in the end.

### Moving from Forgejo or Gitea

Asked for by the user on 2026-12-27: copy everything from an existing Forgejo to Blood Source, try it beside the old server, and switch later. Planned by GPT-6.3 Astra from a real server. It becomes a command that every Forgejo and Gitea user can run, `blood-source import`. It is built in steps, and the first copy comes after phase 4b, not only at the release.

- **The old server is only read.** The import never changes, stops, archives or redirects anything there. Moving the remotes and archiving the old repositories is for people to do.
- **From its data directory**, on the same machine or from a backup: a snapshot of the database made with SQLite's backup API, and the files. The API alone leaves out hidden refs, original numbers and dates, and packages that belong to no repository. The snapshot has secrets in it: it stays on that machine, readable by the import only, and is deleted afterwards. The layout is learned from a running server and its documentation, never from its source.
- **Everything keeps its identity:** object ids, every ref with `refs/pull/*`, tags, numbers with their gaps, authors, dates, and the ids that files and attachments are addressed by. An author without an account here stays a name. Accounts are joined only when somebody says so, never because an address matches.
- **`plan` first, then `apply`.** `plan` changes nothing and says what would be copied, what cannot be, and which names are taken. After a kill `apply` goes on where it was; run twice, it changes nothing the second time. Only `serve` writes, as always.
- **Nothing starts by itself.** An import sends no webhooks or mail and starts no workflows. The import leaves mirrors out. Repository webhooks and deploy keys arrive inactive. Actions stay off until somebody explicitly enables them for the repository. Otherwise two servers would deploy, publish and clean up at once.
- **Secrets are not copied.** Their names arrive, marked as missing a value.
- **Nobody sees more than before.** Where the old server asks everybody to sign in, its public repositories arrive private.
- **Catching up:** a later run brings what is new on the old server. What was changed on both sides is reported and left alone, for that repository only. Nothing here is overwritten without being asked.
- **Proof:** a second program, which shares no code with the import, compares both sides: every ref and object, the hash of every large file, attachment and package, and every issue, comment and setting. Its report also says for each repository which features it uses and whether they were tried here.
- **Two servers on one machine** need different users for SSH: `ssh.user` can be something other than `git`.

| After | The import can copy |
|---|---|
| Phase 4b | Accounts, repositories, large files, issues, merge requests with their history, attachments, releases, wikis, settings. The first copy to try |
| Phase 5 | Settings of Actions, names of secrets, schedules, all switched off |
| Phase 6 | Earlier runs and their logs |
| Phase 7b | Packages. The first copy that is complete |

The tests need made-up servers of the newest Forgejo and Gitea and of the version before, kills at each step, a full disk, and names that are already taken.

### README, installation and benchmark (phase 3b)

Asked for by the user on 2026-12-27: the README has to make people want the product, show how to install it very easily, and say why it is quicker than Forgejo and Gitea and what it offers beyond them.

What popular projects do, from the READMEs of Immich, uv, Uptime Kuma, PocketBase, Gitea, Soft Serve, Coolify, Ollama, Caddy, Bun, Memos, Vaultwarden and Biome, read on 2026-12-27:
- Name, one sentence that says what it is, and one strong picture before any scrolling. uv shows a bar chart with its speed there, Uptime Kuma and Immich the product.
- Then a short list of what you get, and installation as one command to copy. In uv and Uptime Kuma the first command is around line 45, in Ollama at 15.
- 500 to 1,100 words in most. Details, building from source and layout of the repository are elsewhere.
- Few badges, few pictures. A long gallery of screenshots at the end, as Gitea has, is not needed.

**The message.** Agents are first-class users here. That is the largest difference from Forgejo and Gitea, so it leads the README, in the opening sentence and in a section of its own near the top. Speed and low use of resources come second. Whoever reads it should know within a minute what this is, whether it is for them, how to start, and in which areas it is better.

**The README**, in this order, about 600 to 900 words:
1. Mark, name, one sentence that names people and their agents, and one wide picture of the real product in the look of [DESIGN.md](../DESIGN.md).
2. The chart: Blood Source, Forgejo and Gitea side by side, with a link to how it was measured.
3. Install: one command, the address to open, and the first account. Then the choices: container, binary, from source.
   After that the first steps as one flow: create a repository, push to it, connect an agent. Each step has its command and what one sees when it worked.
4. **Made for agents.** What an agent can do here and how to connect one, shown with a short real example and its real output. It has an account of its own that belongs to a person, and tokens limited to certain rights. Later phases add their part once it works: failed CI steps in one short answer, search over all code, MCP, single images without a clone.
   Then what it does for everybody, in groups of a few words, with at most three more screenshots: reading code, the Kanban board, a merge request. Only what works.
5. A table of differences from Forgejo and Gitea by area, such as agents, speed, memory, CPU, data safety, CI and settings: what is better here, what is the same, **and what they have and we don't yet**.
6. Works with your tools: `git`, `fj`, `gt`, T3 Code, existing workflows. Only what was tested.
7. An honest status: young, written in a pre-alpha language, built with AI, how data is protected.
8. Links to documentation, contributing, licence. What is in the README today about layout and development moves to CONTRIBUTING.md.

Each later phase updates the README when a feature really works.

**Installation.** From nothing to a signed-in first account in under two minutes, tested on fresh machines of both architectures:
- A script that finds the architecture, downloads a release, checks its checksum and signature, installs the binary, a system user, a hardened systemd service and an example configuration, and prints the next step. It can be read first, run again to upgrade with a backup beforehand, and undone without touching the data.
- A small container image for both architectures, with a `compose.yaml`.
- A first start without any account offers to create the administrator in the browser, protected by a one-time code from the server's log.
- Release builds are made on a machine of their architecture. **The first public release comes after the security review.** Until then the README shows only commands that work today.

**Benchmark.** Numbers are only printed when anybody can repeat them:
- Current stable Forgejo and Gitea in their official builds and with their recommended settings, SQLite, the same machine, the same limits, the same repositories (small, `git/git`, many files, many images). They get the same care as ours: warm caches, indexes built.
- **Resources:** memory when idle, under load and at its peak; CPU time and CPU cycles for each request and each Git operation, with the Git processes that the server starts counted in; reading from and writing to disk; size on disk. Cycles come from `perf` where the machine allows it, otherwise CPU time from the control group. GitHub's machines may not give cycles, so those are measured on a machine of our own, and it says which.
- **Work for agents:** the same tasks on all three, by API and command line: find and read a file, open and review a merge request, and later find out why a run failed and search all code. Counted: requests, bytes, tokens of the answers, and time. The tasks are fixed before anything is measured, so that they are not chosen to suit us.
- **Speed:** start until the first answer, size of the download, pages of the repository, a file, history and a diff (server time, and in the browser until drawn), clone, fetch and push over HTTP and SSH, many at once, and disk space after maintenance.
- Several runs in changing order, median and spread, exact versions and dates. One script, a workflow on GitHub's x86-64 and arm64 machines, and `docs/BENCHMARK.md` with everything, **including where we are slower**.
- The README says why something is quicker only if the cause was measured too. Where there is no difference, it says so. Clone and push are mostly Git's own work in all three.
- Names of other projects are used factually and with respect. Differences are dated, because they age.

### Large files and fast clones (phase 4b)

Asked for by the user on 2026-12-27: agents read and make many images and commit them, and a clone should stay fast all the same.

Measured on 2026-12-27 with Git 2.56.1 and git-lfs 3.8.1: 40 images of 1 MB that do not compress, in 5 versions, over `file://`. SHA-1 and SHA-256 repositories gave the same with LFS.

| Clone | Downloaded into `.git` | Images on disk |
|---|---|---|
| Plain | 191 MB | current |
| `--depth 1`, or `--filter=blob:none` | 39 MB | current |
| LFS | 39 MB | current |
| `--filter=blob:none` and a sparse checkout without images | 1 MB | none |
| **LFS and a committed `.lfsconfig` with `fetchexclude`** | **1 MB** | small pointers; `git lfs pull --include` gets what is needed |

Only the last one needs nothing from whoever types `git clone`. So:

- **LFS server.** Built, see [LARGE-FILES.md](LARGE-FILES.md). Batch API with basic transfers, verify and locks, over HTTP and with `git-lfs-authenticate` over SSH. Downloads can resume. Size and SHA-256 are checked and the file is durable before an upload is confirmed. Files are stored once under their hash; that somebody else already uploaded a file is never told to those who may not read it. Unused files stay for 30 days in their repository, and then for 30 days in the store. Backup, restore, `backup verify`, `doctor` and crash tests cover them from the first day.
- **Ready-made setup.** When creating a repository, and later in its settings: "Keep images and other large files out of clones". It commits `.gitattributes` and, if wanted, `.lfsconfig`, and says in plain words what changes. Off by default, because without git-lfs people get pointers instead of files.
- **Help when it is too late.** A push with large binary files in ordinary commits gets a short hint with the command that fixes it. A repository can set a limit above which such a push is refused. The settings show the largest files in history. Rewriting history is explained, and never done by the server.
- **For agents.** One request gets one image, or a small preview of it, without a clone. Lists give size and type, so that an agent can choose. Images can be attached to issues and merge requests, so that screenshots need no commit.
- **Reading.** Files, diffs (side by side, overlay) and READMEs show the real file instead of the pointer. `media/` has the file already; `raw/` keeps the pointer, as Forgejo and Gitea do. Archives have the files.
- **Partial clones** work already. The clone menu offers the command for them, and the documentation says when they are better than LFS: history stays complete and nothing extra is installed, but a connection is needed later.
- **Not now:** Git's large object promisors and bundle addresses. Clients have to turn both on (`promisor.acceptFromServer`, `transfer.bundleURI`), so a plain clone gains nothing. Look again when Git changes the defaults.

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
- The update from phase 1 is tested with a database that its program made. That the old program refuses the updated database is only tested where the old program is at hand, so not in CI.
- The locks for the data directory and for backups were tested on local file systems only, not on NFS or SMB. If the database file alone is bind-mounted into two data directories, nothing notices it.
- The HTTP server got tests with malformed and ambiguous requests and a look at its security by its own builders. The reviewer from outside did not do that part. Phase 8 has to.
- `http.workers` cannot go above what the runtime allows, about 380 on a machine with 32 cores. The server refuses to start with more.
- Many slow clients from many addresses share the places for fetches and downloads with everybody else. The slowest give way, so others get their turn, but they can have to wait some seconds. How it was measured is in [PERFORMANCE.md](PERFORMANCE.md#slow-clients).
- An unknown web address answers 200 with the web interface, which then says that there is no such page.
- The web shell was tested in Chrome only.
- The arm64 build was made and tested on GitHub's arm64 machines, also in a container of AlmaLinux 9. In Oracle Linux 9 it was only started under emulation, not yet on a real server.

From phase 2:

*Signing in and accounts*
- Nobody independent looked for security holes. The reviewers compared the code with what the documents demand, and declined to search for vulnerabilities. This should happen before the server is open to the internet.
- If more than 500 things did not come back with a deleted account, `admin restore` names 500 and counts the rest.
- OpenID Connect was tested with a provider made for the tests, not with Pocket ID or another real one.
- Connecting a provider to an account that exists was tested with the provider made for the tests, at the level of HTTP, and its page with answers made up in tests. No browser went to a provider and back.
- The sign-in pages were not tried with a real screen reader.
- Behind a proxy that is missing from `http.trusted_proxies`, all clients share one count of failed sign-ins.

*Git*
- Whoever may read a repository can fetch any object in it by its hash, also what a forced push replaced, and with `git archive --remote` by the name of a kept ref. That is how Git's protocol works. To remove a secret, change the secret.
- While a push with very many new refs is recorded, the client hears nothing: 1,500 took 15 to 37 seconds. A proxy has to wait that long.
- A push that deletes about 5,000 refs at once fails at the limit of 30 seconds for Git. Nothing is lost: delete fewer at once.
- If only Git is killed and not the server, a ref can stay locked until the next start, or until maintenance clears it after two days.
- Nothing tests in which order Git's repacking reaches the disk. Full maintenance was measured with big repositories (up to 2.8 GiB of memory for rust-lang/rust, mapped packs included), but not on a small machine.
- Push options are refused.

*SSH*
- A user of the machine who connects to `ssh.socket` again and again can fill its queue, and so delay logins over SSH.
- While the server is down, clients only see "Permission denied".
- The SELinux rule lets sshd connect to any service that has no domain of its own. It was tried by hand on AlmaLinux 9 in a virtual machine, not on Oracle Linux 9.

*API*
- A token cannot add SSH keys, so `fj user key upload` answers 403. Use `blood-source admin key add`.
- Administrators cannot set passwords or add keys for others through the API, and nobody can choose their main email address there.
- `PATCH /api/v1/admin/users/{name}` makes its changes one after the other, so an error can leave the first ones in place.
- A crash in the middle of creating a repository with `auto_init` can leave it empty, without the README.
- Languages are always empty. `editorconfig` has no address.
- `fj repo clone --ssh` was not tested.

From phase 3:

*Reading source*
- The file tree and "Go to file" leave out paths that are not UTF-8. Those files open from their folder.
- There is no `raw/blob/{id}`.
- The links beside the lines of blame are 22 pixels high.
- READMEs have no emoji codes, mentions, formulas or Mermaid diagrams.
- Of more than 100 licence files, only 100 are listed, and those after the first 60 are not read.
- A licence file that begins with a line of the project's own name can be a "Custom licence".
- Licences are in our own API only, not in the one that is like Forgejo's.

*History and diffs*
- The graph of all branches takes the 1,000 that changed last. It was not tried with 10,000 branches.
- A comparison has no `.diff` to download.
- `/{owner}/{repo}/commits` without a branch is no address. Every link has one.
- The patient answer for the graph of all branches cannot tell that a branch moved meanwhile if all commits fit on one page. The next change shows the right one.
- Right after a first push, before the maintenance about a minute later, the first page of a long history took 364 ms.

*People and settings*
- The heat map of an organisation with very many repositories took 41 to 74 ms.
- The lists in the administration were not timed with thousands of accounts.
- If a provider does not say when somebody signed in, "Sign in again" before a dangerous step proves less.

*Everywhere*
- Nobody independent compared who may see what with the documents: the reviewer declined in both rounds. A test of ours asks every address of a private repository as somebody without access and compares it with one that does not exist, and compares lists, counts and searches before and after there is one. A look at security from outside is still to come.
- The JavaScript of the first pages is close to its budget, and so are all bytes of a first visit: [PERFORMANCE.md](PERFORMANCE.md).
- Two tabs with different accounts were tested, but not real focus between two windows, nor the browser's back button after the account changed.
- Tested in Chrome only, by machine and by eye. Not in Firefox or Safari, not on a real phone, and not with a real screen reader. The tests in the browser run on x86-64 only.
- English is the only language, and there is no way to choose one yet.

From phase 3b:

*Installation*
- A disposable Blood Source server served a signed test release to the installer after the CLI created and published a draft. No public release has been made yet.
- Not tested: SELinux in enforcing mode with containers, machines in FIPS mode, RHEL, Rocky and Oracle Linux themselves (AlmaLinux 9 was), a power cut, a really full disk while the settings of sshd are put back.
- How long the server is away during an upgrade was measured with small repositories only.
- If the kernel runs out of memory, it ended the server together with Git in 9 of 30 tries in CI. systemd started it again. Raising `oom_score_adj` for the Git processes could spare the server; nobody has tried that yet.

*First pages*
- A large directory that nobody opened before still takes a whole search, about 0.7 s for the largest one of `git/git`.
- `git reflog expire` met the lock of a push once, in one run of all suites together. Maintenance then fails for that repository and is tried again later. It could not be repeated in 14 runs.
- Small pushes were compared on the disks of GitHub's machines, which confirm a write in under a millisecond. On a slower disk the lead is smaller; see [BENCHMARK.md](BENCHMARK.md).

*Seen in the benchmark, and not solved*
- The first visit in a browser is later than with Forgejo and Gitea for several pages, although the server answers sooner: 284 against 237 and 223 ms for `git/git` on x86-64.
- With nothing kept in memory, a load of 16 visitors needs about 900 MB, twice as much as with the others. Nearly all of it is that of up to eight `git log` at once.
- A start after the page cache was emptied sometimes takes about 500 ms instead of 50. Nobody has looked into it.
- Phase 4 made the server heavier: idle memory went from 5.5 to 6.9 MB, and what a small push writes from 98 to 137 KB.
- An agent that finds and reads a file through the API needs 540,000 tokens, against 298,000 with the others, and more requests to compare branches. The API should give a part of a file, and a comparison in one answer. With Git it is 520 for all.
- A push waits longer for a slow disk than theirs do without their hooks: 95 ms each in a row on a laptop's disk, against 58 (Forgejo) and 41 (Gitea). With their hooks, as they come, they take about four times as long as ours there.
- Pushes to repositories with protected branches or webhooks were not measured.

*The first administrator*
- Behind a proxy that is missing from `http.trusted_proxies`, everybody shares one count of wrong codes, so a stranger can make the owner wait. The command line needs no code.
- The setup page was not tried behind a real proxy, nor with a real screen reader.

From phase 4:

*Issues and the board*
- Searching the texts of 10,000 issues took 14 to 15 ms, and the goal was 10.
- Two comments with the same headings on one page have the same ids for them, so a link to a heading finds the first.
- A closing word in a merge request does nothing if nobody knows who merged, for example after a push with a deploy key.

*Merge requests*
- With "dismiss old approvals", an approval of an earlier commit stops to count, but it is not shown as dismissed.
- The commits of a deleted merge request can be fetched for 30 days, until it is deleted for good.
- There is no queue for merges, and no mark for files that somebody has looked at.
- "Closed" in the list of merge requests also counts the merged ones.
- On the page of what waits for somebody, one merge request can be in several groups. With more than 20 that need changes or have failed checks, the link leads to all open ones.
- The API takes 69 ms for a list of 50 merge requests, because each has both repositories in it whole.
- What renaming, transferring, restoring and deleting accounts, organisations and repositories does to all parts together was tested for the main cases, not for all combinations.
- A rule for the branch itself can stop it from being deleted after a merge, and the form does not say so beforehand.

*Webhooks and background work*
- Two threads still wake up once a second. All others sleep until there is something to do.
- No receiver written by somebody else was tried, neither a CI nor any of the chat services, Packagist or SourceHut.
- Messages to chats are in English only, and do not wait as long as a service asks for when it says that there were too many: the usual distances between tries count.
- Why a delivery failed is told in English only.
- The comparison of what webhooks send with Forgejo and Gitea is run by hand, not in CI.
- Some strict filters for system calls in systemd end the server when it lowers the priority of Git. [BACKGROUND-WORK.md](BACKGROUND-WORK.md) says what to write.
- Low priority for the disk made no difference on the disk that it was measured on, and lower priority for the processor little for pages. Packing beside busy pages took 77 s instead of 50.

From phase 4b:

*Following*
- No mail or webhooks for stars and watching.
- No blocking people yet. A full inbox keeps what is there and stops taking new subjects until there is room.

*Import*
- [`import plan` and `import apply`](IMPORT.md) cover local SQLite layouts in [OLD-LAYOUT.md](OLD-LAYOUT.md). Apply copies accounts, organisations, teams, repositories with Git history and wikis, and LFS. A retry skips published repositories.
- Discussions, attachments, releases, most settings, pictures, catching up and independent verification remain.

*Signed commits*
- Signatures of tags are not checked. Pages say that there is one, and that nobody checked it.
- OpenPGP and X.509 are not checked, and nobody can add such a key.
- An SSH key is for both, logging in and signing. There is no key that may only sign.
- The key with which the server signs cannot be replaced by hand.
- Security keys were tested with signatures that a script put together and `ssh-keygen` took, not with a real one.

*Time tracking*
- There is no page with the times of a whole repository or person. The API has them.

*Teams*
- Rules for branches name people and the three roles, not teams.
- The settings of a repository do not show which teams have it. The API does (`repos/{owner}/{repo}/teams`), and so does the page of the team.
- Labels for a repository and milestones belong to issues and merge requests alike, so whoever may write to one of the two changes them for both.

*Templates*
- Making a repository from a template runs in the request, as forking does. A client that gives up does not stop it, and then finds the repository when it looks.
- Topics and an avatar will be copied when repositories have them.

*Transfers*
- Nobody is told of an offer. It waits at `/user/waiting`.

*Packing and the worker*
- A packing that was not finished when the server ends begins again from the start.
- The checks before old packs go find damage, not an index that somebody wrote on purpose. Whoever can write into `packing/` can write into the repositories, too.
- **A worker without a user of its own is not isolated**: in a container, with a unit of your own, or as a child of the server.
- The worker as a service can send away what it reads, and fill the disk of `work/`. There is no quota.
- There is no way to stop one job or one packing from the page of administrators.
- A server that is off for more than a day in every month never deletes anything for its age, and neither does a machine whose clock begins in 1970 at every start.
- The two users were not tested where SELinux enforces its rules: the containers with AlmaLinux 9 have it switched off.
- The two services were tested in containers, not on a small machine that is short of memory for both.
- The system writes no core dump of the server, which makes a crash harder to look into.

*Releases*
- There are no feeds of releases.
- The notes have no earlier versions.
- `gt release upload --clobber` is refused, because the new file comes before the old one is gone.
- `blood-source release upload` and `download` hold a file in memory, up to 256 MiB. The API and the pages take larger ones.
- How often a source archive was fetched is not counted.
- Rows in lists of repositories do not show topics.

*Large files*
- Blame is not offered for a text in Git LFS: Git knows only the lines of its pointer.
- The lines of a text in Git LFS are not compared in a diff. Its pointer is, on request. Images are shown before and after.
- Files at milestones are not possible. Their descriptions are texts, but nothing keeps track of files in them.
- Uploads begin again from the start after a broken connection, and nothing scans them for viruses.
- The limit for files in ordinary commits looks at pushes and at files changed through the API. A merge request from a fork can bring a larger one.
- The paths where a large file is used are those of the default branch, in its first 50,000 entries.
- Locks are kept when a file is renamed or its branch is deleted. Someone has to take them away.
- The clean-up runs in the server itself, in the lane for reading.
- Files that change through `contents/`, what a runner says at the end of a job, and the lines of its log, come as JSON of up to 16 MiB and are collected in memory. Only those with the rights for it can send more than 1 MiB, and all bodies together have a limit, but what is read out of them comes on top of that.
- Landlock is not used for the process that makes small pictures, because the filter already refuses to open anything.
- `git-lfs-transfer`, which sends files over SSH alone, is not supported. HTTP has to be reachable for large files.

*Wikis*
- `#1` and `@name` are no links in a wiki, search does not look into wikis, and a page in Git LFS shows no text.
- If the disk is full right after Git took a page, whoever saved gets an error although the page is there. The webhook hears of it when the same creation is tried again, at the next push to that wiki or at the next start.

From phase 5 (still being built):

*Workflows*
- The event `repository_dispatch`, and `environment`, are not there. There are no webhooks for runs and jobs.
- `gt workflow run` finds only workflows in `.gitea/workflows` and `.github/workflows`, not those in `.forgejo/workflows`.
- Two jobs that wait for each other's `concurrency` group wait until somebody cancels one.

*The runner*
- `Range` does not work for logs and artifacts, and there is no archive with all logs of a run.
- **Open:** artifacts have a limit for each repository, and logs one for each job, but there is none for each owner. Somebody with many repositories can use the disk up to the 200 MB that stay free. What a good limit is, and where an owner sees it, is to be decided before people sign up by themselves.
- Name servers and routes of the machine are read when the rules are loaded. After a change of the network they need a reload of the service.
- **Open:** a job whose runner was killed before the job began fails as `lost`, like every other. Nothing of it ran, so it could wait for a runner again.
- There are no groups of runners. A runner is for the whole server, for an account or for one repository.
- Runner setup was tried with SELinux enforcing on Fedora 45 Cloud. It has not been tried on arm64 outside of CI.
- Jobs reach all that is behind the address and port of the server. [RUNNERS.md](RUNNERS.md#what-does-not) has what else is not held back.
