# Work in the background

What the server does without anybody waiting for it: sending webhooks, merging when the checks pass, cleaning up. [PLAN.md](PLAN.md#scheduled-and-background-work) says why it is built this way and what comes later. The code is in `bs.tasks`.

## Tasks

A task is a row in `tasks`: a kind, a subject, and when it is due.

- **`bs.tasks.add(kind, subject, due)` runs in the transaction of the change that needs it.** So the change is never there without its task. There is one row for each kind and subject:
  - None there: a new row.
  - `waiting`: the earlier due time counts.
  - `running`: `again_at` is set, so it runs once more afterwards. What happened during the work is not lost.
  - `failed`: it waits again, with its attempts at 0.
- **After the commit the bell rings.** The scheduler sleeps until then, or until the next due time, at most a minute because clocks get changed. A lost ring costs a minute, never the work. See [the bell](#the-bell).
- **A claim is a transaction of its own:** `running`, `started_at` and one more attempt are committed before the work begins.
- **The result:** `Done` deletes the row. `Again { at, reason }` puts it back. `Later { at }` does so without counting the attempt, for example because a repository is busy. It is at least a second later. `Failed { reason }` keeps it as `failed`, and `doctor` says so. After as many attempts as the kind allows, `Again` becomes `Failed`.
- **At the start** everything that is `running` belongs to a server that is gone, because only one can hold the data directory. It waits again, or is `failed` if its attempts are used up. So a task that ends the server does so a few times, not for ever.
- **Everything can happen twice.** The work may be done and the server dead before the result is committed. Each kind is written so that a second time does no harm.

### Adding a kind

Kinds are registered in one place, `server/src/tasks/kinds.blood`: name, how many attempts, which lane, the function, and the schedule if there is one. For example, to send a webhook:

```
pub const WEBHOOK: str = "webhook.deliver"

// in own_kinds()
Kind { name: WEBHOOK.clone(), lane: .Network, start: .Asked, attempts: 8 },

// in do_own()
if w.kind == WEBHOOK { return .Some(bs.hooks.deliver(w)) }

// beside the code of webhooks
pub fn deliver(w: bs.tasks.Work) -> bs.tasks.Outcome needs { sql.Db, std.sys.Clock, … } {
    if answered { return .Done }
    .Again { at: bs.tasks.next_try(w, 10_000), reason: "The other server did not answer." }
}

// in the transaction of the change that needs it
bs.tasks.add(bs.tasks.WEBHOOK, "$delivery", bs.db.now())?
```

(The real one counts its tries itself, because its log shows them.)

- What the work needs goes into the bundle `Tools`.
- `next_try` doubles the pause with each attempt, up to a day.
- `save_step(w, "…")` writes down how far long work is. The next attempt finds it in `w.step`.
- No transaction may be open while the work waits for Git or for another server.
- Work that takes longer than a second looks at `bs.vcs.Engine.is_halted()` now and then, and answers `.Later` when the server stops.

## The bell

`bs.store.Bell` wakes threads that wait for work. Nobody has to remember to ring it: the one connection that writes notices which tables a transaction changes (`tasks`, `events`, `commit_count_work`), and rings after the commit, when it holds no lock any more. What was rolled back is no news. Whoever waits asks `heard` before looking for work, so that nothing slips through between looking and sleeping. A new table is a line in `server/src/store/bell.blood`.

## Lanes

Each lane has threads of its own, so that a slow one holds up nothing else:

| Lane | For |
|---|---|
| network, 4 threads | Requests to other servers: webhooks. The threads only wait. One host gets two of them at most, and one that did not answer gets one, with rests in between |
| data, 2 threads | Short work with the database and small changes of refs: following branches, merging automatically, clean-up. SQLite lets one write at a time, so more would not be quicker, but nothing waits for a long clean-up |
| heavy, 1 thread | Long Git work, one at a time: packing. Git uses several cores by itself, and two at once would need the memory twice. It keeps apart from the scheduler's own code, because it moves to `blood-source worker` in phase 4b |

A lane without kinds has no threads. One more thread looks after the schedules.

## Who asks for work

A change that needs work adds the task itself. Where that would tie the code of pushes to everything that follows from one, a thread reads the events and asks instead. Its place in the events moves in the same transaction as the tasks, so nothing is left out:

- `bs.hooks.follow_events` makes deliveries of events.
- `bs.merges.follow_events` asks for `merge.follow` when something happens in a repository with merge requests. That brings them up to date, and asks for `merge.auto` for those that are to merge by themselves. Each merge also asks for `merge.follow` a quarter of a minute later, in the transaction that announces it, so one that a full disk cut short gets finished. `merge.hold` comes after each start, and `merge.sweep` every five minutes looks for what was missed.
- `bs.references.follow_pushes` reads commits, and `bs.activity.follow_repositories` counts them. Both write in the transaction that moves their place, and need no tasks.

## Schedules

A row in `schedules` for each kind that repeats: `@every 1h`, or five fields as in cron, in UTC. When it is due, one transaction adds the task and moves `next_at`. One that was missed while the server was off runs once, not once for each time missed. A new one with `@every` runs at once.

**A clock that was wrong.** If it was ahead and is set back, times were written that are far away. The server notices this within a minute, and at every start, and moves them, so nothing waits for years. A clock that is set forward only makes due what is due then.

## Priority of Git

Git for maintenance runs with `nice 19`, the idle class for reading and writing, and limits for `pack.threads` and `pack.windowMemory`, so that pages stay quick beside it. Git that somebody waits for does not.

## For people and agents

`blood-source tasks list`, `show`, `run`; `/admin/tasks` in the interface; `/api/blood-source/v1/admin/tasks`; and `GET /api/v1/admin/cron`, `POST /api/v1/admin/cron/{task}` with the names that Forgejo and Gitea use, for the tasks that do something here. Only administrators can use them.
