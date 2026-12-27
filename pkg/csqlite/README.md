# csqlite

The official SQLite C library, compiled in, as an adapter for Blood's `sql.Db`.

```blood
provide { csqlite.Sys, csqlite.Open("data.db", .{ readers: 4 }) } {
    sql.exec_script("CREATE TABLE notes(body TEXT) STRICT")?
    let n = sql"SELECT count(*) FROM notes".scalar<i64>()?
}
```

## Threads

Blood 0.0.24 does not let `sql.Db` cross into another thread. Open a `Pool` once, and let each thread provide the service from the handle, which is a copyable number:

```blood
let pool = csqlite.Pool.open("data.db", .{})?
let db = pool.handle()
// in each thread
provide { csqlite.On(db) } { ... }
```

## How it behaves

- One connection writes. Callers wait for it in the order they came, up to `wait_ms`, then get `Busy`. Other connections read and never wait for the writer.
- A success is reported only after the commit was synced to disk (`journal_mode=WAL`, `synchronous=FULL`). Each connection is asked for its settings after they were set. SQL text cannot change them.
- A batch or a script outside a transaction is all or nothing.
- `commit` and `rollback` always end the transaction and free the writer, also when another thread is still running a statement in it. `commit` waits up to `wait_ms` for that statement, then interrupts it, rolls back and fails with `Busy`. `rollback` interrupts it at once.
- Opening for writing syncs the directory once the log exists. If that sync fails, opening fails too. SQLite itself ignores such a failure.
- After an I/O error while writing, a failed checkpoint or a corrupt file, the pool stops writing until it is opened again. A failed `fsync` succeeds when it is tried again, although the data is gone. A full disk is different: that write fails, and later ones work once there is space.
- NaN is refused, because SQLite would store NULL. Text that is not UTF-8 fails with `Decode`.
- `Control.last_failure()` has SQLite's extended code and message for the last failure on this thread.

## Compile-time options

| Option | Why |
|---|---|
| `THREADSAFE=1` | The pool gives a connection to one thread at a time. This protects against a mistake in it. |
| `DEFAULT_SYNCHRONOUS=2`, `DEFAULT_WAL_SYNCHRONOUS=2` | FULL, also for a connection that nobody configured |
| `DEFAULT_FOREIGN_KEYS=1` | The same for foreign keys |
| `DEFAULT_FILE_PERMISSIONS=0600` | Only the owner reads the files |
| `TRUSTED_SCHEMA=0` | A crafted database file cannot call functions with side effects |
| `DQS=0` | A misspelt column in double quotes is an error, not a text |
| `OMIT_LOAD_EXTENSION` | No code gets loaded |
| `OMIT_SHARED_CACHE`, `OMIT_DEPRECATED` | Not used |
| `TEMP_STORE=2` | Temporary data stays in memory and out of `/tmp` |
| `DEFAULT_MEMSTATUS=0`, `LIKE_DOESNT_MATCH_BLOBS` | Advised by SQLite, for speed |
| `ENABLE_FTS5` | Full-text search |
| `ENABLE_DBSTAT_VTAB` | Shows what takes up space |
