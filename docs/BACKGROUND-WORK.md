# Work in the background

What the server does without anybody waiting for it: sending webhooks, merging when the checks pass, cleaning up. What takes long, such as packing a repository, is done by [a process of its own](#the-worker). [PLAN.md](PLAN.md#scheduled-and-background-work) says why it is built this way and what comes later. The code is in `bs.tasks` and `bs.worker`.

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
- **In the end it is left out:** a task is `failed` after its attempts. One that is asked for at every start gets one more try after an hour. Work without a task is left out after four times, with an error in the log: an event is passed over, and a repository is not counted, packed or compared by itself for a week, nor are its pages prepared, or until an administrator has it packed. Nothing is deleted.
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
| reading, 1 thread | The server reads whole repositories, for minutes or longer: for [large files](LARGE-FILES.md#the-store) that nobody needs (`large-files` every day, `unused-files` when somebody asks), for the largest files in history (`history-sizes`), and for large files that commits of a merge request need if nobody could wait for that (`merge.files`). One at a time, because two would need the memory of Git twice |
| heavy, 1 thread | Work that waits for [the worker](#the-worker): `pack-all`, which has every repository packed and can take hours |

A lane without kinds has no threads. One more thread looks after the schedules.

**Reading and packing do not wait for each other.** Until somebody runs `pack-all`, nothing in the heavy lane waits at all: the packing that is due by itself has a thread of its own in the server. Reading single objects while a repository is packed is as safe as a clone meanwhile. A list of all objects is not: Git can leave out what moves into a pack at that moment, and does not say so. So the search for the large files in use holds the packs and loose objects while Git lists or checks them. Packing goes on. Only its last step is put off: the new packs are kept ready, the next repository has its turn, and the server comes back to this one later ([what a look does](LARGE-FILES.md#unused-files)). The look at the largest files in history only shows numbers, so it holds nothing. If something cannot be read, nothing is deleted, and the server says so or tries again.

**What is in the reading lane does wait for the others there.** A look at the history ends after 30 minutes, but the daily look goes through all repositories with large files in which something changed, and that can take longer. Meanwhile the settings of a repository say that the search is not done yet, also after a restart, and the list of the administration shows the task as waiting. Nothing else depends on it: pushes, merges and pages go on, a merge request whose large files are still being looked for says that they are not complete, and unused files simply stay until then.

## The worker

`blood-source worker` is a second process of the same program, for work that takes minutes: so far packing, later mirrors, the clean-up of large files and indexes. It goes on while the server restarts, crashes or is upgraded, and it is the first to go when memory runs out. **It never opens the database and never writes into a repository.** Only the server does.

- **Who starts it.** On a machine that `install.sh` set up, systemd does: `blood-source-worker.service`. Without that, as in a container or after replacing the program alone, the server starts one as its child when there is work. That one ends with the server, after 50 seconds without work, or after 2 minutes if the server does not answer. The server waits 5 seconds for a service first. If three children in a row end at once, it does the work itself.
- **Exactly one works for a data directory.** It holds `work/worker.lock` with flock, and the file says who it is. A second one waits, and takes over within seconds. Before it begins, it ends every Git that the one before left. A Git also inherits the lock on the job it works for, so nobody else can take that job while it runs. `maintenance run` without a server ends such a Git first and then does the job itself.
- **It hears of work** by asking the server on `work/server.sock`, which answers when there is some, or after 50 seconds. That socket takes no other question. As a service the worker cannot even see `control.sock`, which hooks and `blood-source admin` use.
- **Another version.** The server tells a worker of another version to end. It finishes its job first, and the new server uses what it made. systemd then starts the new worker. An upgrade with `install.sh` therefore leaves the worker running. A result in a format that the server does not know is thrown away, and the work done again.
- **Another data directory in the same place**, after a restore for example: the worker notices that its lock is not the one of that directory, or hears from no server for five minutes, and ends. systemd starts it again.

### Jobs

A job is a directory `<data>/work/<time>-<number of the repository>/`:

| | |
|---|---|
| `job.json` | What to do. The directory gets its name last, so it is there from the first moment |
| `git/` | For packing: a repository with symbolic links to the packs and the loose objects of the real one, and with its refs of that moment. The index over all packs and the commit graph are copies, because Git writes through a link |
| `claim` | Locked by whoever does the job, and by every Git that works for it |
| `begun` | A line for each time that somebody began. After four times the job is given up: most often the machine had too little memory, and would again |
| `done` | The result. Everything that it speaks of is synced before it gets its name |
| `room` | 16 KiB deleted before writing `done`, so there is still space to record a full-disk error |

**How a repository is packed:**

1. The server looks whether there is space, takes the refs, makes the job, and lets go of the repository. Pushes, clones, renames and deletes go on.
2. The worker packs in the directory of the job, with everything that the refs led to at that moment, and writes the index over all packs, the bitmap and the commit graph.
3. The server takes the new files out of the job, into `objects/from-work/` of the repository, and [checks them there](#the-server-believes-nothing-in-work). Then they get their names beside the old packs. This is what takes long, and nobody waits for it.
4. With the locks, the server looks at what changed since, brings in the index over all packs and the commit graph, syncs, and only then deletes the old packs, and only those that the job had read. Packs of pushes that came meanwhile stay. If objects were left out and a ref or a merge request leads to one by now, the old packs stay.

### The server believes nothing in `work/`

A disk can damage what lies there, and whoever got hold of the worker can write it. So before an old pack is deleted, the server finds out by itself that nothing is lost:

- **The files.** All that the result names is there, under names as Git gives them, as files that have no second name and are no links. Each ends with the hash of its content. A pack is called after its hash, and its index names the same one.
- **After packing everything:** Git walks through all that the refs of the repository, their logs and the merge requests in the database lead to, and has to find each object without the old packs. What it reads are the new packs, those that stay and the loose objects. The refs come from the repository, not from the job.
- **After packing what is new:** each object of the old packs is in the index of a new one or of one that stays.
- **The index over all packs and the commit graph:** Git's own `verify` finds nothing wrong.

If anything does not hold, nothing is deleted, the job is thrown away, the reason is in the log as an error, and the repository is packed again later. If the only thing wrong is that somebody has made a ref since for something that was left out, that is no error, and it is just tried again later. [PERFORMANCE.md](PERFORMANCE.md#pages-while-a-repository-is-packed) says what this costs.

**What it does not find:**

- A pack whose content fits all hashes, with an index that was written on purpose to name objects that are not in it. The walk reads commits and directories, but of files only that the index names them. `git index-pack` would find it, and took longer than packing itself.
- A worker that keeps a new pack open for writing while the server takes it, and writes into it after the check. The file is moved, not copied, if `work/` is on the same disk.
- A bitmap that is wrong but has the right hash. It can make a clone fail, and loses nothing.

All three need somebody who controls the worker, not a broken disk.

### What the isolation gives

As a service, the worker sees `work/` and the repositories, and the kernel refuses every write to the repositories. The links in a job are symbolic for that reason: with hard links it could have written to the packs through `work/`, because it is the same user. So whoever controls the worker cannot read the database, the keys or the copies, and cannot change or delete anything in a repository.

What it does not give:

- **It can read all repositories,** private ones too, and it can reach the network, which mirrors will need.
- **It can make packings fail,** or fill the disk of `work/`.
- **What it makes ends up in repositories,** after the checks above.
- **A worker that the server started as its child has no isolation.** It can do what the server can.

Symbolic links have one disadvantage: they do not keep a pack alive. If somebody runs `git repack` by hand in the repository, or it is purged during a job, the job fails. That is no failure of the repository, and it is packed again later. The server itself deletes no pack while a job for it is there.

**Hours can pass between the first step and the last.** So the server checks every condition for deleting again right before it deletes, with `maintenance.lock` held: that no other repository borrows objects from this one, that nobody marked one of the old packs with a `.keep` file, that no push is under way, and that nobody holds the repository ([why](GIT-AND-ACCOUNTS.md#maintenance)). If a check fails, the old packs stay, and it is tried again later.

**An order means now.** `maintenance run` uses the result of a job that was already there, and then packs once more if packs or objects have come since. The count of pushes goes down once for each job, also if the server ends between writing that down and deleting the job.

At every step the repository is whole, so it does not matter who is killed when. **If the server ends**, the worker goes on, and the next server uses the result instead of repeating the work. **If the worker ends**, the next one begins the job again. **A repository that was purged** meanwhile: the job fails or runs to its end, and what it made is thrown away. A renamed one is packed as if nothing had happened.

`work/` holds nothing that cannot be made again. It is not in a backup, and may be deleted while neither the server nor the worker runs. What is in it from before a restart of the machine and has no result is thrown away, because it was never synced. If the system does not say which start this is (`/proc/sys/kernel/random/boot_id`), nobody can tell, so an unfinished job is never used and none is made.

The server deletes only directories with the names that it gives to jobs. Anything else in `work/`, such as `lost+found` on a disk of its own, stays, and `doctor` names it.

### Adding a kind of job

1. In `server/src/worker/jobs.blood`: a name, a field in `Job` for what it needs and one in `Outcome` for what came of it, a line in `read_job` that knows it, and a branch in `do_kind`. That branch can use what is in the bundle `Hands`, and writes below the directory of its job only.
2. Where it is wanted: make the job, `Builder.finish` waits for the result, use the result, `discard`. Check again before using it: time has passed, and the person who asked may have lost the right.
3. A text under `background-work.worker*` in `locales/en-GB.po` (and a branch in `TasksSection.tsx`) for the administrators' page.
4. An older worker ignores jobs whose kind or format it does not know.

## Who asks for work

A change that needs work adds the task itself. Where that would tie the code of pushes to everything that follows from one, a thread reads the events and asks instead. Its place in the events moves in the same transaction as the tasks, so nothing is left out:

- `bs.hooks.follow_events` makes deliveries of events.
- `bs.merges.follow_events` asks for `merge.follow` when something happens in a repository with merge requests. That brings them up to date, and asks for `merge.auto` for those that are to merge by themselves. Each merge also asks for `merge.follow` a quarter of a minute later, in the transaction that announces it, so one that a full disk cut short gets finished. `merge.hold` comes after each start, and `merge.sweep` every five minutes looks for what was missed. `merge.files` is asked for by whatever brings commits from one repository into another, if [looking for their large files](LARGE-FILES.md#the-store) took too long.
- `bs.actions.follow_events` starts workflows: it writes the runs itself, and `actions.advance` for each takes it further. `actions.due` starts one whose schedule says so. `actions.deadlines` looks every minute for jobs whose runner is silent or that take too long, for what waited more than seven days, and for steps that got lost. An event that fails for five minutes is left out, with an error in the log, so that one damaged repository does not stop all others.
- `bs.releases` asks for `release.finish` in the transaction that announces a new tag for a release. It finds out what became of the tag if [publishing](RELEASES-AND-TOPICS.md#the-tag) was cut short, and comes back while a push for one is still going on. `release.lost` does nothing but fail, to say that a release was published without files that its notes name.
- `bs.references.follow_pushes` reads commits, and `bs.activity.follow_repositories` counts them. Both write in the transaction that moves their place, and need no tasks.

## Schedules

A row in `schedules` for each kind that repeats: `@every 1h`, or five fields as in cron, in UTC. When it is due, one transaction adds the task and moves `next_at`. One that was missed while the server was off runs once, not once for each time missed. A new one with `@every` runs at once.

**A clock that was wrong.** If it was ahead and is set back, times were written that are far away. The server notices this within a minute, and at every start, and moves them, so nothing waits for years. A clock that is set forward only makes due what is due then.

## Priority of Git

Packing, the index over packs and the commit graph run with `nice 19`, the idle class for reading and writing, at most half of the cores and four threads (`pack.threads`), and 128 MB for each thread (`pack.windowMemory`). They give way to what somebody waits for, and packing cannot take all the memory: there is [a limit for each process](GIT-AND-ACCOUNTS.md#what-git-may-use) as well, and one that reaches it leaves the repository as it was. [PERFORMANCE.md](PERFORMANCE.md#pages-while-a-repository-is-packed) has the numbers, also on how little the pages gained.

- **Not behind the others:** Git that somebody waits for, and the short commands of maintenance that hold a lock. On a busy machine a push would wait for these.
- **The worker as a service** has a low share of processor and disk (`CPUWeight=20`, `IOWeight=20`) and `nice 19` on top. Its limit for memory is its own, and Git gets its limit from that.
- **Where the system refuses:** the server asks for the idle class, then for the lowest place in the normal one, and else goes on without. Nothing fails. That is so in containers whose filter answers "not permitted". A filter that ends the process instead, such as `SystemCallFilter=~@resources` of systemd without `SystemCallErrorNumber=EPERM`, would end the server.
- **Where it does nothing:** The class counts only with an I/O scheduler that looks at it, such as `bfq` or `mq-deadline`. Many NVMe disks have `none`, as `/sys/block/*/queue/scheduler` shows. `nice` and the limits work everywhere.

## For people and agents

| | |
|---|---|
| `/admin/tasks` in the browser | What failed, runs and waits, what repeats, and buttons to run it now. And whether a worker is there, whose it is and what it does |
| `blood-source tasks list [--failed] [--page N]` | What repeats, the worker, and the tasks, failed ones first |
| `blood-source tasks show NUMBER` | Everything about one |
| `blood-source tasks run NAME\|NUMBER` | Begins it now, with all its tries. The server does it in the background. Without a server, the next one does |
| `GET /api/blood-source/v1/admin/tasks?state=failed&page=1&limit=30` | `schedules`, `tasks`, `total` of those asked for, and `counts` of all. `worker` has `whose` (`service`, `server` or `none`), `version`, `since`, `waiting`, and `doing` (or `null`) with `kind`, `since` and `repository` (or `null` if deleted) |
| `GET /api/blood-source/v1/admin/tasks/{id}` | One task |
| `POST /api/blood-source/v1/admin/tasks/{id}/run` | As `tasks run NUMBER`. The answer is the task |
| `POST /api/blood-source/v1/admin/schedules/{kind}/run` | As `tasks run NAME` |
| `GET /api/v1/admin/cron`, `POST /api/v1/admin/cron/{task}` | With the names that Forgejo and Gitea use, for the tasks that do something here |

Only administrators can use them, with a session or a token with `write:admin`. A task that was done is gone; a schedule keeps how often it ran and what became of it the last time. `doctor` names tasks that failed, and those that are more than an hour late while a server runs. It also says whether a worker is running, and names jobs that nobody is handling.

## Tests

`server/src/tasks/tasks_tests.blood` has the rules, with a clock that the test sets. `tests/tasks/run.py` kills a real server between all steps and at random moments, fills its disk and moves its clock. It uses `server/src/testing/server.blood`: the same program with some more kinds, which `blood-source` does not have. `tests/web/tasks.mjs` has the page, on the server of `tests/web/tasks.py`.

`tests/worker/run.py` has the worker: it kills the server, the worker and Git at each step and at random while people push and clone, fills the disk in `work` and in the repository, uses programs of different versions, and deletes, restores, purges, renames, forks and backs up a repository during its job. It holds everything that makes objects or refs outside of a push between those two, while a full pack wants to delete. After each it checks every push that was confirmed. `tests/tasks/probe_work.py` shows with plain Git alone that packing elsewhere and bringing the packs in later loses nothing.
