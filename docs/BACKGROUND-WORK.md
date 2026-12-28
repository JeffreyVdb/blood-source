# Work in the background

What the server does without anybody waiting for it: sending webhooks, merging when the checks pass, cleaning up. [PLAN.md](PLAN.md#scheduled-and-background-work) says why it is built this way and what comes later. The code is in `bs.tasks`.

## Tasks

A task is a row in `tasks`: a kind, a subject, and when it is due.

- **`bs.tasks.add(kind, subject, due)` runs in the transaction of the change that needs it.** So the change is never there without its task. There is one row for each kind and subject:
  - None there: a new row.
  - `waiting`: the earlier due time counts.
  - `running`: `again_at` is set, so it runs once more afterwards. What happened during the work is not lost.
  - `failed`: it waits again, with its attempts at 0. If the server ended in it, see [below](#work-that-ends-the-server).
- **After the commit the bell rings.** The scheduler sleeps until then, or until the next due time, at most a minute because clocks get changed. A lost ring costs a minute, never the work. See [the bell](#the-bell).
- **A claim is a transaction of its own:** `running`, `started_at` and one more attempt are committed before the work begins.
- **The result:** `Done` deletes the row. `Again { at, reason }` puts it back. `Later { at }` does so without counting the attempt, for example because a repository is busy. It is at least a second later. `Failed { reason }` keeps it as `failed`, and `doctor` says so. After as many attempts as the kind allows, `Again` becomes `Failed`.
- **At the start** everything that is `running` belongs to a server that is gone, because only one can hold the data directory. It waits again, or is `failed` if its attempts are used up.
- **Everything can happen twice.** The work may be done and the server dead before the result is committed. Each kind is written so that a second time does no harm.

### Work that ends the server

A defect such as a failed bounds check ends the whole process. If the server runs into one by itself, it would do so again after every start. So:

- **The try is committed before the work**, for tasks in `tasks`, for deliveries of webhooks in their log, and for work without a task in `careful_steps`. Threads that follow events do that only for events that were there when the server started: what is new costs nothing extra, and an event that ended the server is an old one the next time.
- **What was cut short waits:** one second, then 4, 16 and so on, at most an hour. In between the server is there. Nothing makes the wait shorter except a person who starts the task by hand. The first wait is short because most often somebody just pulled the plug.
- **After that, one suspect at a time.** Nobody can tell which of several things ended the server, so all that were being done count as cut short. From then on, one of them is not begun while another one is at work, for at most a minute. Tasks that were never cut short keep running in order of due time and id, even in the same lane and for other subjects of the same kind. Those that had nothing to do with it come to their end, and only the one that did it is cut short again.
- **In the end it is left out:** a task is `failed` after its attempts. One that is asked for at every start gets one more try after an hour. Work without a task is left out after four times, with an error in the log: an event is passed over, and a repository is not counted, packed or compared by itself for a week, nor are its pages prepared,, or until an administrator has it packed. Nothing is deleted.
- **At the start** open pushes are repaired before the server listens. For one that ended the server in that, the start waits up to four seconds. If that is not enough, it is compared in the background, so that the server comes up. Its open pushes stay open until then, and the next push to it compares it as well.

Code: `server/src/tasks/steps.blood` and `queue.blood`. `tests/tasks/run.py` has a task that ends the server, and a Git that does so whenever it looks into one repository.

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

- The page for administrators needs words for it: a name and a sentence in `locales/en-GB.po`, and a line in `web/src/features/administration/task-kinds.ts`. Without them it shows the name of the kind.
- What the work needs goes into the bundle `Tools`.
- `next_try` doubles the pause with each attempt, up to a day.
- `save_step(w, "…")` writes down how far long work is. The next attempt finds it in `w.step`.
- No transaction may be open while the work waits for Git or for another server.
- Work that takes longer than a second looks at `bs.vcs.Engine.is_halted()` now and then, and answers `.Later` when the server stops.

## The bell

`bs.store.Bell` wakes threads that wait for work. Nobody has to remember to ring it: the one connection that writes notices which tables a transaction changes (`tasks`, `events`, `commit_count_work`, `job_news`), and rings after the commit, when it holds no lock any more. What was rolled back is no news. Whoever waits asks `heard` before looking for work, so that nothing slips through between looking and sleeping. A new table is a line in `server/src/store/bell.blood`.

## Lanes

Each lane has threads of its own, so that a slow one holds up nothing else:

| Lane | For |
|---|---|
| network, 6 threads | Requests to other servers: webhooks. The threads only wait. One host gets two of them at most, and one that did not answer gets one, with rests in between. One owner gets three. Hosts still proving themselves get five in all, the fifth for an owner without a turn. The sixth is for a host known to answer quickly. Three consecutive answers in under three seconds each qualify a host. One slow or missing answer starts the count over |
| data, 2 threads | Short work with the database and small changes of refs: following branches, merging automatically, clean-up. SQLite lets one write at a time, so more would not be quicker, but nothing waits for a long clean-up |
| heavy, 1 thread | Long Git work, one at a time: packing, looking for [large files](LARGE-FILES.md#the-store) that nobody needs, and for those that commits of a merge request need if nobody could wait for that (`merge.files`). Git uses several cores by itself, and two at once would need the memory twice. It keeps apart from the scheduler's own code, because it moves to `blood-source worker` in phase 4b |

A lane without kinds has no threads. One more thread looks after the schedules.

## Who asks for work

A change that needs work adds the task itself. Where that would tie the code of pushes to everything that follows from one, a thread reads the events and asks instead. Its place in the events moves in the same transaction as the tasks, so nothing is left out:

- `bs.hooks.follow_events` makes deliveries of events.
- `bs.merges.follow_events` asks for `merge.follow` when something happens in a repository with merge requests. That brings them up to date, and asks for `merge.auto` for those that are to merge by themselves. Each merge also asks for `merge.follow` a quarter of a minute later, in the transaction that announces it, so one that a full disk cut short gets finished. `merge.hold` comes after each start, and `merge.sweep` every five minutes looks for what was missed. `merge.files` is asked for by whatever brings commits from one repository into another, if [looking for their large files](LARGE-FILES.md#the-store) took too long.
- `bs.actions.follow_events` starts workflows: it writes the runs itself, and `actions.advance` for each takes it further. `actions.due` starts one whose schedule says so. `actions.deadlines` looks every minute for jobs whose runner is silent or that take too long, for what waited more than seven days, and for steps that got lost. An event that fails for five minutes is left out, with an error in the log, so that one damaged repository does not stop all others.
- `bs.references.follow_pushes` reads commits, and `bs.activity.follow_repositories` counts them. Both write in the transaction that moves their place, and need no tasks.

## Schedules

A row in `schedules` for each kind that repeats: `@every 1h`, or five fields as in cron, in UTC. When it is due, one transaction adds the task and moves `next_at`. One that was missed while the server was off runs once, not once for each time missed. A new one with `@every` runs at once.

**A clock that was wrong.** If it was ahead and is set back, times were written that are far away. The server notices this within a minute, and at every start, and moves them, so nothing waits for years. A clock that is set forward only makes due what is due then.

## Priority of Git

Packing, the index over packs and the commit graph run with `nice 19`, the idle class for reading and writing, at most half of the cores and four threads (`pack.threads`), and 128 MB for each thread (`pack.windowMemory`). They give way to what somebody waits for, and packing cannot take all the memory: there is [a limit for each process](GIT-AND-ACCOUNTS.md#what-git-may-use) as well, and one that reaches it leaves the repository as it was. [PERFORMANCE.md](PERFORMANCE.md#pages-while-a-repository-is-packed) has the numbers, also on how little the pages gained.

- **Not behind the others:** Git that somebody waits for, and the short commands of maintenance that hold a lock. On a busy machine a push would wait for these.
- **Where the system refuses:** the server asks for the idle class, then for the lowest place in the normal one, and else goes on without. Nothing fails. That is so in containers whose filter answers "not permitted". A filter that ends the process instead, such as `SystemCallFilter=~@resources` of systemd without `SystemCallErrorNumber=EPERM`, would end the server.
- **Where it does nothing:** The class counts only with an I/O scheduler that looks at it, such as `bfq` or `mq-deadline`. Many NVMe disks have `none`, as `/sys/block/*/queue/scheduler` shows. `nice` and the limits work everywhere.

## For people and agents

| | |
|---|---|
| `/admin/tasks` in the browser | What failed, runs and waits, what repeats, and buttons to run it now |
| `blood-source tasks list [--failed] [--page N]` | What repeats, and the tasks, failed ones first |
| `blood-source tasks show NUMBER` | Everything about one |
| `blood-source tasks run NAME\|NUMBER` | Begins it now, with all its tries. The server does it in the background. Without a server, the next one does |
| `GET /api/blood-source/v1/admin/tasks?state=failed&page=1&limit=30` | `schedules`, `tasks`, `total` of those asked for, and `counts` of all |
| `GET /api/blood-source/v1/admin/tasks/{id}` | One task |
| `POST /api/blood-source/v1/admin/tasks/{id}/run` | As `tasks run NUMBER`. The answer is the task |
| `POST /api/blood-source/v1/admin/schedules/{kind}/run` | As `tasks run NAME` |
| `GET /api/v1/admin/cron`, `POST /api/v1/admin/cron/{task}` | With the names that Forgejo and Gitea use, for the tasks that do something here |

Only administrators can use them, with a session or a token with `write:admin`. A task that was done is gone; a schedule keeps how often it ran and what became of it the last time. `doctor` names tasks that failed, and those that are more than an hour late while a server runs.

## Tests

`server/src/tasks/tasks_tests.blood` has the rules, with a clock that the test sets. `tests/tasks/run.py` kills a real server between all steps and at random moments, fills its disk and moves its clock. It uses `server/src/testing/server.blood`: the same program with some more kinds, which `blood-source` does not have. `tests/web/tasks.mjs` has the page, on the server of `tests/web/tasks.py`.
