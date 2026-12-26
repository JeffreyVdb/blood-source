# Architecture

One process, one binary, one data directory. What to build when is in [PLAN.md](PLAN.md).

```
 HTTP ──> httpd ──> bs.web (routes) ──> services (bs.*) ──> sql.Db ──> csqlite ──> SQLite (C)
 shell ─> bs.cli ─> commands ────────────────┘
```

## Where things are

| Path | What |
|---|---|
| `workspace.blood` | Members, the pinned compiler, capability grants. `package.lock` pins Blood's own packages. |
| `pkg/csqlite/` | The official SQLite C library, compiled in, as an `sql.Db` layer. The only place that calls SQLite. Knows nothing of Blood Source. |
| `pkg/httpd/` | HTTP server with blocking handlers and streamed bodies, on the parser and router of Blood's `http`. Knows nothing of Blood Source. |
| `server/` | The program: package `blood_source`, namespace `bs`. |
| `web/` | Web interface: SolidJS and Vite. Its build is packed into the binary. |
| `ui/` | Design system and landing page: static, no build step. `web/` takes tokens, styles, fonts and icons from here. |
| `tests/` | Tests from outside, in Python without dependencies: they start the real binary, kill it, fill its disk. |
| `scripts/` | `setup`, `build`, `check`: the same commands on a laptop and in CI. |

In `server/src/`, one directory per namespace:

| Namespace | What | Phase |
|---|---|---|
| `bs` | `main`, and nothing else | 1 |
| `bs.cli` | Commands, arguments, exit codes, messages | 1 |
| `bs.config` | Settings from flags, environment and file | 1 |
| `bs.store` | Data directory, lock, opening the database, migrations, snapshots | 1 |
| `bs.ops` | `backup`, `backup verify`, `restore`, `doctor` | 1 |
| `bs.web` | Routes, embedded files, security headers, access log | 1 |
| `bs.system` | Version, health, status | 1 |

## Rules

- **Services hold the logic.** A subject has a `service` with typed operations and failures, and a layer that implements it on `sql.Db`. Routes and commands only translate: they read input, call a service and write its answer. That way the API, the web interface, the command line and MCP cannot disagree.
- **`sql.Db` is the only way to the database.** No SQLite types or functions outside `pkg/csqlite`, `bs.store` and `bs.ops`, so that PostgreSQL can follow.
- **A trap ends the process.** Blood stops the whole server on a failed bounds check or an overflow. Input from outside goes through functions that fail instead (`v.get_view(i)`, `checked_add`), never through `v[i]` or bare arithmetic.
- **Blocking is fine in a handler.** Each request has a thread of its own. Nothing may hold a database transaction while it waits for the network or a child process.

## Data directory

```
<data>/                      mode 0700
  lock                       held with flock by the process that may write
  blood-source.db (-wal, -shm)
  snapshots/                 one copy of the database before each migration
  tmp/                       emptied on start
  repositories/              phase 2
```

Only the holder of `lock` writes. Another process may open the database for reading while the server runs; that is how `backup` works. Anything else that wants to write has to ask the server.

`schema_migrations` belongs to `sql.migrate`. `PRAGMA application_id` marks the file as ours, and a file with another mark is refused.

## Web addresses

| Path | What |
|---|---|
| `/healthz` | The process answers |
| `/readyz` | The database answers too |
| `/api/v1/...` | Compatible with Forgejo, see [COMPATIBILITY.md](COMPATIBILITY.md) |
| `/api/blood-source/v1/...` | Our own API, for what Forgejo has no address for |
| `/assets/...` | Embedded files with a hash in their name, cached for good |
| everything else | The web interface, which reads the address itself. `/{owner}/{repo}/...` keeps the addresses of Forgejo. |
