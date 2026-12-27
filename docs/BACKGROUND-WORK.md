# Work in the background

What the server does without anybody waiting for it: sending webhooks, merging when the checks pass, cleaning up. [PLAN.md](PLAN.md#scheduled-and-background-work) says why it is built this way and what comes later. The code is in `bs.tasks`.

## Tasks

A task is a row in `tasks`: a kind, a subject, and when it is due.

- **`bs.tasks.add(kind, subject, due)` runs in the transaction of the change that needs it.** So the change is never there without its task. There is one row for each kind and subject:
  - None there: a new row.
  - `waiting`: the earlier due time counts.
  - `running`: `again_at` is set, so it runs once more afterwards. What happened during the work is not lost.
  - `failed`: it waits again, with its attempts at 0.
- **After the commit the bell rings.** The scheduler sleeps until then, or until the next due time, at most a minute because clocks get changed. A lost ring costs a minute, never the work.
- **A claim is a transaction of its own:** `running`, `started_at` and one more attempt are committed before the work begins.
- **The result:** `Done` deletes the row. `Again { at, reason }` puts it back. `Later { at }` does so without counting the attempt, for example because a repository is busy. `Failed { reason }` keeps it as `failed`, and `doctor` says so. After as many attempts as the kind allows, `Again` becomes `Failed`.
- **At the start** everything that is `running` belongs to a server that is gone, because only one can hold the data directory. It waits again, or is `failed` if its attempts are used up.
- **Everything can happen twice.** The work may be done and the server dead before the result is committed. Each kind is written so that a second time does no harm.

Kinds are registered in one place, `server/src/tasks/kinds.blood`: name, how many attempts, which lane, the function, and the schedule if there is one.

## Lanes

Each lane has threads of its own, so that a slow one holds up nothing else:

| Lane | For |
|---|---|
| network | Requests to other servers: webhooks |
| data | Short work with the database and small changes of refs: following branches, merging automatically, clean-up |
| heavy | Long Git work, one at a time: packing. It keeps apart from the scheduler's own code, because it moves to `blood-source worker` in phase 4b |

## Schedules

A row in `schedules` for each kind that repeats: `@every 1h`, or five fields as in cron, in UTC. When it is due, one transaction adds the task and moves `next_at`. One that was missed while the server was off runs once, not once for each time missed.

## Priority of Git

Git for maintenance runs with `nice 19`, the idle class for reading and writing, and limits for `pack.threads` and `pack.windowMemory`, so that pages stay quick beside it. Git that somebody waits for does not.

## For people and agents

`blood-source tasks list`, `show`, `run`; `/admin/tasks` in the interface; `/api/blood-source/v1/admin/tasks`; and `GET /api/v1/admin/cron`, `POST /api/v1/admin/cron/{task}` with the names that Forgejo and Gitea use, for the tasks that do something here. Only administrators can use them.
