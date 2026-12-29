# Architecture

One binary, one data directory, and one process that writes the database. A second one beside it, which the server does not trust, works with what comes from other servers: [the worker](BACKGROUND-WORK.md#the-worker). What to build when is in [PLAN.md](PLAN.md).

```
 HTTP ──> httpd ──> bs.web (routes) ──> services (bs.*) ──> sql.Db ──> csqlite ──> SQLite (C)
 shell ─> bs.cli ─> commands ────────────────┘
```

## Where things are

| Path | What |
|---|---|
| `workspace.blood` | Members, the pinned compiler, capability grants. `package.lock` pins Blood's own packages. |
| `pkg/csqlite/` | The official SQLite C library, compiled in, as an `sql.Db` layer. The only place that calls SQLite. Knows nothing of Blood Source. |
| `pkg/copenssl/` | The system's OpenSSL, loaded with `dlopen` when the program runs: random values, hashes, signatures, HTTPS requests. Knows nothing of Blood Source. |
| `pkg/httpd/` | HTTP server with blocking handlers and streamed bodies, on the parser and router of Blood's `http`. Knows nothing of Blood Source. |
| `pkg/highlight/` | Colours for source code in forty languages. [HIGHLIGHTING.md](HIGHLIGHTING.md) says how it was chosen and how to add one. Computes only. Knows nothing of Blood Source. |
| `pkg/markdown/` | Markdown to HTML that is safe to put into our page, on Blood's `md`. The only place that makes HTML out of what people wrote. Computes only. Knows nothing of Blood Source. |
| `pkg/smallyaml/` | The part of YAML that people write by hand, for templates of issues. No anchors, aliases or tags, and limits on size and depth. Computes only. Knows nothing of Blood Source. |
| `pkg/workflow/` | Workflows as Forgejo and GitHub write them: reading, expressions, triggers, matrices, schedules. Computes only. Knows nothing of Blood Source. |
| `server/` | The program: package `blood_source`, namespace `bs`. |
| `web/` | Web interface: SolidJS and Vite. Its build is packed into the binary. |
| `ui/` | Design system and landing page: static, no build step. `web/` takes tokens, styles, fonts and icons from here. |
| `tests/` | Tests from outside, in Python without dependencies: they start the real binary, kill it, fill its disk. |
| `scripts/` | `setup`, `build`, `check`, and the packers (`pack-web`, `pack-helper`, `pack-installer`): the same commands on a laptop and in CI. [CI.md](CI.md) says what runs where. |

In `server/src/`, one directory per namespace:

| Namespace | What | Phase |
|---|---|---|
| `bs` | `main`, and nothing else | 1 |
| `bs.cli` | Commands, arguments, exit codes, messages | 1 |
| `bs.config` | Settings from flags, environment and file | 1 |
| `bs.store` | Data directory, lock, opening the database, migrations, snapshots | 1 |
| `bs.ops` | [`import plan`, `apply` and `resolve`](IMPORT.md), `backup`, `backup verify`, `restore`, `doctor` | 1 |
| `bs.vcs` | Repositories on the disk: everything that runs `git`, as the service `VersionControl`. Knows nothing of accounts, the database or HTTP | 2 |
| `bs.web` | Routes, security headers, access log. One namespace below it for each subject, such as `bs.web.server` | 1 |
| `bs.assets` | The web interface inside the binary | 1 |
| `bs.system` | Version, health, status | 1 |
| `bs.access` | Who may do what: `decide`, the rights for each part of a repository, and the same rules as SQL for lists | 2 |
| `bs.names` | Which names are allowed | 2 |
| `bs.errors` | The code and the sentence of every error in JSON | 3 |
| `bs.accounts`, `bs.organisations` | People, agents, organisations, members, teams, email addresses | 2 |
| `bs.invitations`, `bs.signin`, `bs.sessions`, `bs.tokens`, `bs.keys` | What lets somebody in | 2 |
| `bs.setup` | The first administrator of a new server: the code from the log, only in memory, and how many wrong ones may be tried | 3b |
| `bs.identify` | Turns a credential into the subject that `bs.access` asks about | 2 |
| `bs.secrets` | Random values, hashes, passwords, and secrets that are encrypted in the database (`Vault`) | 2 |
| `bs.db`, `bs.events` | Transactions and pages for services, and the record of what happened | 2 |
| `bs.repositories` | Finding, listing, creating, changing, deleting and purging repositories, and their directories | 2 |
| `bs.pushes` | The record of every change of a ref | 2 |
| `bs.edits` | Changes files without a clone: a commit, and a branch that moves to it | 2 |
| `bs.browse` | What pages show of a repository: directories, files with colours, READMEs, licences, blame, histories in the order of a graph, diffs with their changed words, distances between branches. With a bounded cache in memory, and bounded files for who last changed what in slow directories (`answers.blood`, `earlier.blood`). It knows nothing of rights: ask only after `repository_at` | 3 |
| `bs.oversight` | What administrators see of the whole server: counts, repositories that could not be packed or counted | 3 |
| `bs.maintenance` | Keeping repositories packed in the background, preparing their first page after a push, and deleting what has expired: old sessions, purged repositories, leftovers | 2 |
| `bs.mirrors` | [Mirrors](MIRRORS.md), their settings, scheduling, sign-ins and verified imports through `bs.pushes` | 4b |
| `bs.worker` | Work with what strangers send, in a process of its own: orders and results as directories, who does them, and who may read what. Never opens the database: [BACKGROUND-WORK.md](BACKGROUND-WORK.md#the-worker) | 4b |
| `bs.activity` | Counting commits by address and day in the background, and answering when an account was active | 3 |
| `bs.files` | The one place where the content of a file in a repository is read for people, and where the file behind a pointer of Git LFS is found | 3 |
| `bs.large` | The store of large files by their SHA-256, uploads that are going on, and deleting what nobody refers to. It knows nothing of Git LFS | 4b |
| `bs.following` | Stars, repository and conversation subscriptions, [the event follower and inbox](BACKGROUND-WORK.md#notifications) | 4b |
| `bs.attachments` | Files at issues, merge requests, comments and reviews: which text uses which file, who may see it, and deleting what no text uses | 4b |
| `bs.avatars` | Pictures of accounts and repositories, and the cell for who has none: [GIT-AND-ACCOUNTS.md](GIT-AND-ACCOUNTS.md#pictures) | 4b |
| `bs.releases`, `bs.topics` | What is published on a tag, with files, and the words that say what a repository is about: [RELEASES-AND-TOPICS.md](RELEASES-AND-TOPICS.md) | 4b |
| `bs.previews` | Small copies of pictures, made in a process of their own and kept in the cache | 4b |
| `bs.sizes` | The limit for files in ordinary commits, and the largest files in the history of a repository | 4b |
| `bs.lfs` | Git LFS: which repository has which file, locks, credentials from SSH, files that come with forks and merges, and finding out what is in use | 4b |
| `bs.wiki` | Pages of a wiki: which file is which page, finding, reading and changing them. `bs.repositories` has the wiki itself and decides who may: [WIKI.md](WIKI.md) | 4b |
| `bs.people` | What the pages about people ask beside accounts and repositories: the latest pushes one may see, whether a name can be had, and suggestions for an account | 3 |
| `bs.oidc` | The conversation with an OpenID Connect provider. It keeps nothing about a sign-in and knows no accounts | 2 |
| `bs.admin` | What the one who runs the server can do to accounts: one function, for the command and for the control socket | 2 |
| `bs.link` | The two local sockets: frames, who may connect, sessions of Git over SSH, hooks, and the server's side for commands | 2 |
| `bs.work`, `bs.issues`, `bs.references`, `bs.templates`, `bs.board`, `bs.merges`, `bs.reviews`, `bs.protection`, `bs.signing`, `bs.statuses`, `bs.forks`, `bs.starters`, `bs.settings`, `bs.hooks` | Issues, merge requests and what belongs to them: [ISSUES-AND-MERGE-REQUESTS.md](ISSUES-AND-MERGE-REQUESTS.md) | 4 |
| `bs.deploykeys`, `bs.makers`, `bs.regex` | SSH keys that open one repository ([SSH.md](SSH.md#deploy-keys)); switching off what somebody made who lost the repository; regular expressions that always end | 4b |
| `bs.tasks` | Tasks, schedules, and the threads that do them: [BACKGROUND-WORK.md](BACKGROUND-WORK.md) | 4 |
| `bs.actions`, `bs.runs`, `bs.runners`, `bs.values` | Runs and jobs, what people and runners get to see of them, the machines that do them, secrets and variables: [ACTIONS.md](ACTIONS.md) | 5 |
| `bs.logs` | What jobs print, in numbered lines, and the text of it made safe to show | 5 |
| `bs.artifacts` | Files that jobs leave behind: uploads in blocks, addresses for them, limits, and when they go | 5 |
| `bs.runner` | The program on the machine that does jobs, `blood-source runner`. It uses nothing of the server and no database, only `pkg/workflow`: [RUNNERS.md](RUNNERS.md) | 5 |
| `bs.runner.setup` | Making a machine a runner and taking it back, its firewall rules, and the self-test. Each file has one part, and what computes is apart from what changes the machine | 5 |
| `bs.update` | Self-update command (`blood-source update`) for standalone binaries and runners: checking, verifying and swapping the program | 5 |
| `bs.tailnet` | Reading what the `tailscale` of this machine says, and the listener with which machines of a tailnet find the server | 5 |
| `bs.licences` | Which licence a file is, and what that licence allows. Names and bytes in, an answer out: [LICENCES.md](LICENCES.md) | 3 |

## Rules

- **Services hold the logic.** A subject has a `service` with typed operations and failures, and a layer that implements it on `sql.Db`. Routes and commands only translate: they read input, call a service and write its answer. That way the API, the web interface, the command line and MCP cannot disagree.
- **`sql.Db` is the only way to the database.** No SQLite types or functions outside `pkg/csqlite`, `bs.store` and `bs.ops`, so that PostgreSQL can follow.
- **A trap ends the process.** Blood stops the whole server on a failed bounds check or an overflow. Input from outside goes through functions that fail instead (`v.get_view(i)`, `checked_add`), never through `v[i]` or bare arithmetic.
- **Blocking is fine in a handler.** Each request has a thread of its own. Nothing may hold a database transaction while it waits for the network or a child process.

## Data directory

```
<data>/                      mode 0700
  control.sock               there while the server runs. Hooks of Git and `blood-source admin` use it
  lock                       held with flock by the process that may write
  git.lock                   held with flock by the server and by every Git that it started
  hooks/                     what Git asks during a push. Every start writes it anew
  installation               the id of the installation, written once the database is there
  secret-key                 32 random bytes that encrypt secrets in the database. Written once, never replaced
  blood-source.db (-wal, -shm)
  snapshots/                 one copy of the database before each update
  tmp/                       unfinished files. The next start deletes those that Blood Source made there, and nothing else
  restore-unfinished         there while a restore runs, or after one was cut short. The store refuses such a directory
  repositories/              <k[0..2]>/<k>.git for each repository, k being its storage_key
    maintenance.lock         held with flock while files of repositories, logs or artifacts are deleted or backed up
  logs/<n>/<job>.log         what a job printed, n being its number divided by 1000: batches with checksums, only ever added to
  artifacts/<n>/<id>         a complete artifact, kept until verified in S3 if a bucket was chosen
  artifacts/unfinished/<id>/ the blocks of one that is being sent. No backup has them
  packing/                   <k>/ for each repository that is being packed: links to its packs, and new ones. For the server only
  work/                      for the worker, which has a user of its own if install.sh set it up
    server.sock              there while the server runs. A worker asks it for work and for the destination and sign-in of a claimed order
    orders/                  what the worker has to do, one directory each. Only the server writes here
    results/                 what the worker made. Only the worker writes here, and the server believes none of it
      worker.lock            held with flock by the one worker, and says who it is
      git.lock               held with flock by the worker and every Git that it started
  cache/last-commits/        <k>/<hash of a path>: who last changed what in a directory that Git takes long for.
                             Checked by a hash when read, written without a sync, and never missed: it can go at any time
```

Nobody but the user of the server can read what it makes there, and nobody else can write it, whatever umask it was started with: every command that writes there sets its own (`keep_private` in `server/src/worker/sharing.blood`). `work/` is shared with the group of the worker, and with nobody else.

The first start of a new version makes one snapshot and then runs all its migrations. Each is a transaction of its own, so one that fails leaves the ones before it in place. The snapshot holds the database as it was before the update.

Only the holder of `lock` writes, except in `work/results/`, where the [worker](BACKGROUND-WORK.md#the-worker) does. Another process may open the database for reading while the server runs; that is how `backup` works. Anything else that wants to write has to ask the server.

`schema_migrations` belongs to `sql.migrate`. `PRAGMA application_id` marks the file as ours, and a file with another mark is refused.

**A start that refuses a directory changes nothing in it.** It checks everything before it writes, so when an error says "Nothing was changed.", that is true for the whole directory. The order is:

1. The directory and the parts of it that we use belong to us, and neither the group nor others may write to them.
2. The database and the files beside it (`-wal`, `-shm`, `-journal`) are ordinary files of ours, and none of them has another hard link. See below.
3. The directory is empty, or has our database or a trace of it. Files of somebody else without a database are refused. Files in `tmp/` are ours only if `lock` has our two lines in it: the name `tmp/new.db` alone proves nothing. Without a database, anything in `large-files/tmp/` is somebody else's: nobody can have uploaded it.
4. The file `installation`, if there is one, names the same installation as the database.
5. Only then is a missing `lock` created. It has to be an ordinary file of ours without another hard link, and a symbolic link in its place is not followed. Its content is written after flock has succeeded.
6. Under the lock everything is looked at again, and the database has to be ours and not newer than the program.
7. `lock` is written and synced. From here on, files in `tmp/` are known to be ours, also after a crash. One write replaces the old text, so the proof is never missing in between.
8. Now `tmp/` and `large-files/tmp/` are tidied, and the database is created or updated.

**One database, one directory.** The lock belongs to the directory. If a database had a second name in another data directory, by a hard link or a symbolic one, two servers would each hold a lock and write a log of their own for the same file, and acknowledged changes would be lost. So everything that opens a database in a data directory refuses such a file first: `serve`, `migrate`, `migrate --status`, `backup` and `doctor`. The data directory itself may be a symbolic link, because the lock is then the same file under both names. A bind mount of the database file alone is not noticed.

**A lost database is not replaced by an empty one.** `installation` holds the same id as the database and is durable after the first start. If it is there, or a `-wal` file, a snapshot or a repository, and the database is not, the start fails and says what to do. If the first start is cut short after it created the database, the next start writes `installation`. A backup does not contain the file, because `restore` writes it again.

**The key must survive a power cut.** The first start writes and syncs the key in `tmp`, moves it to `secret-key` and syncs the data directory before anything is encrypted with it. Every start syncs that directory when it opens the store, in case the last start stopped just after the move. If writing or syncing fails, even on a server that has run for years, the server refuses to start. Check the disk and permissions, leave the key in place and start again.

**A lost key is not replaced by a new one.** If it is missing or damaged later and something in the database needs it, the server runs, but it says so in its log, `doctor` reports it, and webhooks with a secret fail with that reason. What is encrypted begins with the name of its key, so a wrong key is noticed as well. Everything that holds something encrypted has to be named in `bs.store.keys_in_use`, except the key that signs commits. The server can make a new signing key and keep verifying earlier signatures with the old public key. See [Signed commits](GIT-AND-ACCOUNTS.md#signed-commits).

**A database of another installation is refused.** If `installation` names another id than the database, somebody mixed up two data directories. `serve` and `migrate` then stop before they clean up, copy or migrate anything, and `migrate --status`, `backup` and `doctor` report it. A damaged `installation` is refused as well. The server does not write it again from the database, because that would hide such a mix-up. Only `backup` goes on then, with a warning: the database is sound, and a backup is better than none.

**New files and directories survive a power cut.** Missing parent directories are created one at a time, and the parent of each is synced. SQLite creates its log and ignores it when the sync of the directory then fails. So `pkg/csqlite` syncs the directory again when it opens a database for writing, and does not open the database if that fails.

`restore` takes the lock, checks again that the directory is empty, and then writes `restore-unfinished` before any data. So if a start and a restore begin at the same moment, only one of them continues.

## Start and stop

`serve` loads OpenSSL and opens its port first, then looks for Git, then opens the store, and answers only after that. So a missing OpenSSL, an old Git, a wrong address or too many workers never lead to a migration, and nobody gets an answer from a store that is not ready: whoever connects early waits in the system's queue. With the store open it ends every Git that an earlier server left, clears away what killed ones left, and repairs the record of pushes that were cut short, all before the first answer ([why](GIT-AND-ACCOUNTS.md#when-the-server-dies-while-git-runs)). After that it compares all other repositories with the database, in the background. If there has never been an account, it makes a setup code and writes it to the log just before it answers ([why at every level](CONFIGURATION.md#logs)). On SIGTERM or SIGINT it takes no new connections, lets running requests finish for `http.drain_seconds`, and closes the store last. A second signal ends the process at once. No acknowledged write is lost.

The socket for sshd is opened between the port and the store, and `control.sock` and `work/server.sock` after the store, because only the holder of `lock` may have them. A socket that a crash left is replaced; one that a living server answers on, and anything that is no socket, stops the start. When the server stops, sshd's socket goes at once. Sessions of Git over SSH get `http.drain_seconds` too, then they are ended. `control.sock` stays until the last session and the last request are done, because a push that is under way still needs its hook.

After an I/O error or damage in the file the database stops writing until the next start. `/readyz` then answers 503, `ready` is false in the status, and the log says why, once. `/healthz` stays 200, because a restart by a supervisor does not repair a disk.

## Slow clients

A client that sends or reads slowly must not keep others from an answer, however many connections it has. A limit for each address alone does not do that: many people can share one, and somebody hostile can have many. So waiting costs as little as possible, and what does cost something is shared out.

- **Pages and the API** (`http.workers`) never wait for a client. One thread of `httpd` collects the body of a request before a worker gets it, and passes on the rest of a reply after the worker is done. A client costs some memory, with an upper limit for all together: 256 MiB of bodies and replies (`max_held` in `httpd`). Every byte counts as it comes, the last ones too, whether the client is slow or quick and whether it said how much comes or not, until the handler is done with it. Beyond the limit, the largest of the address that has the most is refused with 503. What a handler makes of a body, such as the text in its JSON, comes on top.
- **Fetches and pushes** (`http.exchanges`), **files over 1 MiB** (`http.downloads`), **uploads of large files** (`large_files.uploads`), and **archives, patches and files over 48 MiB** need a thread, and most of them a process of Git, for as long as they take. So they have threads and places of their own, and none uses up another's or those of pages. Of the last kind there are as many as [the memory allows](GIT-AND-ACCOUNTS.md#what-git-may-use), 1 to 24, and that has to be the same number: a client that waits for a Git inside of a request does not count as waiting here, and then nobody slow would give way. A handler goes there before it opens anything: `bs.web.leave_pages` for downloads, `call.move_to(.Exchange)` for Git.
- **One address** gets three quarters of the places of a kind at most, so that there is always room for somebody else. It is the address that a [trusted proxy](CONFIGURATION.md#behind-a-proxy) names. Three quarters and not less, because an office or a CI can be behind one.
- **A lowest speed counts only when somebody waits.** Whoever moves less than 128 KiB in 8 seconds may go on as long as there is room. When there is none, slow ones have at most half of the places, and the slowest ends first. So a large clone over a thin line works on a quiet server, and a hundred of them do not stop a busy one. A lowest speed at all times would cut off the thin line for nothing.
- **SSH** (`ssh.sessions`) follows the same rules, counting each person together with their agents. [What Git may use](GIT-AND-ACCOUNTS.md#what-git-may-use) depends on the memory.
- **Webhooks and sign-in** look up names apart from each other, and one receiver or owner cannot use up the threads for webhooks. [BACKGROUND-WORK.md](BACKGROUND-WORK.md) has the numbers.

A push that is cut that way was not taken, as with any connection that ends early: nothing of it is there. Once Git has the whole pack, the server finishes it.

[PERFORMANCE.md](PERFORMANCE.md#slow-clients) has the measurements, `tests/httpd/run.py` and `tests/git/run.py` the tests.

## How to add something

**A route.** In the file of its subject, `server/src/web/<subject>.blood`: a constant for its id, a line in `routes()`, an arm in `handle`. The handler asks who sent the request with `bs.web.who_asks`, or `bs.web.signed_in` if strangers get nothing. Then it reads the request, calls a service with that subject and ends with `bs.web.reply_json`. What cannot be done it fails with, as a `Refusal` or the `Problem` of the service, and `bs.web` turns that into status and message. Lists use `wanted_page` and `set_page_headers`. HEAD, 405, 404, the request id, security headers and the access log come by themselves. A new subject is such a file with a namespace of its own, a number in `web.blood`, and a line each in `all_routes` and `dispatch`. The test "no two addresses clash" names both addresses when two have the same id or pattern. Another test walks over all addresses as a stranger and as somebody unrelated: it fails until `decisions()` in `routes_tests.blood` says what they get.

**A route for a repository.** Begin with `bs.web.repository_at(call, action)`: it finds the repository, decides, and answers 404 or a redirect. Call it before reading a body. `wide_routes` makes the two routes for an address that ends with the name of a branch or file, `find_point` reads a branch, tag or id, and `from_git`, `from_pushes` and `from_repositories` turn failures into answers. What people committed goes out with `reply_stream`, which lets no script run. The line that says who gets what is in `repository_decisions()` in `repositories_tests.blood`.

**A route with a large body.** A body of up to 1 MiB is collected before the handler begins, and needs nothing. A longer one streams: `body_plan: .Pipe {}` in the policy of the route, `call.limit_body` for the most that may come, and `call.read` in pieces. The limit holds while the bytes arrive, also for a client that does not say how many. The handler begins with the head alone and decides everything that it can before the first `read`, and before `call.move_to(.Upload)`: who somebody is, what they may, and whether they have too many uploads going. It does not ask whether all places are taken: `move_to` waits for one, and only that makes an upload that does not move give way. So nobody sends for nothing, and whoever may not upload takes no place from others. The place is given only once the first 64 KiB are there, or all of a shorter body, so a client that sends nothing has none. A handler that needs this beginning to choose its lane, as Git does, calls `call.wait_for_beginning` first. What can change while a long body arrives is asked again at the end. `upload` in `bs.web.attachments` and in `bs.web.lfs` are the examples.

A route that has to collect more than 1 MiB, because its body is JSON, has a line with the reason in `collecting()` in `routes_tests.blood`, and a test refuses every other one. Its handler is asked as soon as the first MiB is there, or before that if the client says how much comes. It has to decide about the rights before it reads: then a stranger never has more than that in memory. `tests/attachments/run.py` tries all of them as a stranger.

**A page of the web interface.** Both sides are in [WEB.md](WEB.md#how-to-add-a-page). Its data is a route in one of the files of `server/src/web/page/`, whose ids need to be unique in that file only.

**A service.** `server/src/<subject>/`: a `service` with plain types and named failures, and a layer `<Service>.Live` that `needs { sql.Db }`. `server/src/system/system.blood` is the example. Then name the service in `bs.web.Services` and provide its layer in `bs.web.Site`, the only place that does so. `sql.Db` cannot cross threads, which is why `Site` holds a `bs.store.Handle` and each request provides its own.

**A migration.** `server/src/store/migrations/<version>_<name>.blood`, a line in `migrations()`, and the line in `migrations.lock` that the test asks for. A merged one never changes.

**An answer on a local socket.** `bs.link` reads and checks what was asked and calls one of the services `Keys`, `Sessions`, `Hooks` and `Admin` in `server/src/link/requests.blood`. `bs.cli.serve` provides their layers, in one place. `bs.testing.link_desk` has simple ones for tests.

**A task of `blood-source admin`.** A variant in `bs.admin.Task`, its arm in `do_task`, and its arguments in `server/src/cli/admin.blood`. The command sends it to the server that runs, or does it itself when none does.

**A command.** A file in `server/src/cli/` with its arguments and one function, a variant in `Command` and an arm in `dispatch`. It ends with an `Exit` or fails with a `Problem`, which says what happened and what to do next. What it needs of the machine goes into `Machine` and `main`.

**Something that has to be deleted when its time is over.** A line in `clear_rows` in `server/src/maintenance/cleaning.blood`. The task `cleanup` calls it every hour. It stops with `Engine.halt()`, so whatever takes long there has to look at `Engine.is_halted()`.

**An artifact in S3.** `bs.artifacts` records a random key and destination in `artifact_objects` at finalization. This row survives a repository purge until `artifact.store` confirms remote deletion. Repository overrides and their sealed credentials live in `artifact_storage` and `artifact_buckets`. See [Actions](ACTIONS.md#artifact-storage).

**A file of a job that has to go.** Triggers write it into `job_file_removals` in the transaction that ends its row, also when the whole repository goes. `Artifacts.clean` deletes it afterwards, as soon as neither a backup nor a reader holds it.

**Work that is done later, again, or on a schedule.** A kind of task in `server/src/tasks/kinds.blood`, whose first lines say how. [BACKGROUND-WORK.md](BACKGROUND-WORK.md) has the rules and an example.

**Work that follows events.** `server/src/activity/background.blood` is the model: `bs.events.unread`, the work, and `bs.events.advance` in the transaction that writes its result. No transaction is open while Git runs. Give it a thread in `bs.cli.serve`, count that thread in `open_ssh`, and end it when `Engine.is_halted()`. It sleeps with `bs.store.Bell.wait`, which ends when an event is committed and when the server stops. Never look several times a second.

**A part of the backup**, as logs and artifacts are: a variant in `bs.ops.Part`, its place in `parts()`, and a file with its functions to copy, restore and check. The database is copied first, then what it refers to, so that a copy can have too much but never too little. Raise `FORMAT` if an older program would restore the new part wrongly.

**A check of `doctor`.** A function that returns findings, and a line in `examine`. It runs beside a server that works, so it has to look twice at anything that a request in this moment could explain.

**An error of the API** has the shape that Forgejo documents, `{"message": "...", "url": "..."}`, for `/api/v1` and for our own addresses, with our `code` and `values` beside it. A handler fails with `bs.web.refuse(status, code)`, and a problem of a service has a `code()`. All codes and their sentences are in `bs.errors`. Nothing in them comes from the client. [WEB.md](WEB.md#errors) says how to add one.

## Web addresses

| Path | What |
|---|---|
| `/healthz` | 200 while the process answers. It does not ask the database |
| `/readyz` | 200 while the database answers and takes changes, else 503 |
| `/api/blood-source/v1/status` | Version, commit, `ready`, and the version of the database |
| `/api/v1/...` | Compatible with Forgejo, see [COMPATIBILITY.md](COMPATIBILITY.md) |
| `/api/blood-source/v1/page/...` | The data of the page at the same address, for our own interface only. See [WEB.md](WEB.md) |
| `/api/blood-source/v1/...` | Our own API, for what Forgejo has no address for |
| `/{owner}/{repo}/commit/{id}.diff`, `.patch` | A commit as text, at the addresses of Forgejo |
| `/user/login`, `/invite#<code>` | The pages for signing in and for accepting an invitation. The code stays in the browser: no address that is requested ever has it |
| `/setup#<code>` | The page for creating the first administrator. Closed once there has been an account |
| `/user/oauth2/oidc`, `/user/oauth2/oidc/callback` | To the identity provider and back, with the addresses of Forgejo. See [SIGN-IN.md](SIGN-IN.md) |
| `/assets/...` | Embedded files with a hash in their name, cached for a year |
| everything else | The web interface, which reads the address itself. `/{owner}/{repo}/...` keeps the addresses of Forgejo. |
