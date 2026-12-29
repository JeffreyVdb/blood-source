# Work in the background

What the server does without anybody waiting for it: sending webhooks, merging when the checks pass, cleaning up, packing repositories. Work with what other servers send is for [a process of its own](#the-worker). [PLAN.md](PLAN.md#scheduled-and-background-work) says why it is built this way and what comes later. The code is in `bs.tasks`, `bs.maintenance` and `bs.worker`.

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
- **After four interruptions in a row** the server leaves out work without a task and writes an error in the log. It passes over an event. For a repository it pauses only the work that was interrupted. Counting commits, packing, comparing push records, preparing pages and looking for unused large files each have their own count. The hourly cleanup clears the pause after [a week by a reliable clock](#what-is-deleted-for-its-age). A restart alone does not clear it.
- **Packing can take hours.** A power cut counts just as a crash does. The log names the repository once when automatic maintenance pauses. An administrator can end that pause early with `blood-source maintenance run OWNER/NAME`.
- **A task** is `failed` after its attempts. One that is asked for at every start gets one more try after an hour.
- **At the start** open pushes are repaired before the server listens. For one that ended the server in that, the start waits up to four seconds. If that is not enough, it is compared in the background, so that the server comes up. Its open pushes stay open until then, and the next push to it compares it as well.

Code: `server/src/tasks/steps.blood` and `queue.blood`.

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
| artifacts, 2 threads | Upload, verify and delete artifacts in S3, leaving the network lane free for webhooks |
| mirrors, 3 threads | One sync per owner and person at a time. An exclusive retry after memory exhaustion waits for the others to finish |
| data, 2 threads | Short work with the database and small changes of refs: following branches, merging automatically, clean-up. SQLite lets one write at a time, so more would not be quicker, but nothing waits for a long clean-up |
| reading, 1 thread | The server reads whole repositories, for minutes or longer: for [large files](LARGE-FILES.md#the-store) that nobody needs (`large-files` every day, `unused-files` when somebody asks), for the largest files in history (`history-sizes`), and for large files that commits of a merge request need if nobody could wait for that (`merge.files`). One at a time, because two would need the memory of Git twice |
| heavy, 1 thread | `pack-all`, which has every repository packed and can take hours. It only waits for the thread that [packs](#packing-a-repository) |

A lane without kinds has no threads. One more thread looks after the schedules.

**Reading and packing do not wait for each other.** Until somebody runs `pack-all`, nothing in the heavy lane waits at all: the packing that is due by itself has a thread of its own in the server. Reading single objects while a repository is packed is as safe as a clone meanwhile. A list of all objects is not: Git can leave out what moves into a pack at that moment, and does not say so. So the search for the large files in use holds the packs and loose objects while Git lists or checks them. Packing goes on. Only its last step is put off: the new packs are kept ready, the next repository has its turn, and the server comes back to this one later ([what a look does](LARGE-FILES.md#unused-files)). The look at the largest files in history only shows numbers, so it holds nothing. If something cannot be read, nothing is deleted, and the server says so or tries again.

**What is in the reading lane does wait for the others there.** A look at the history ends after 30 minutes, but the daily look goes through all repositories with large files in which something changed, and that can take longer. Meanwhile the settings of a repository say that the search is not done yet, also after a restart, and the list of the administration shows the task as waiting. Nothing else depends on it: pushes, merges and pages go on, a merge request whose large files are still being looked for says that they are not complete, and unused files simply stay until then.

**S3 artifacts.** One `artifact.store` task per artifact handles both upload and deletion. An interrupted PUT may have succeeded. Each retry uses the same object name. The task checks whether the artifact still exists and leaves a backup in progress time to finish before deleting a copy. See [Actions](ACTIONS.md#artifacts).

## Packing a repository

The server packs by itself, in the thread for [maintenance](GIT-AND-ACCOUNTS.md#maintenance), one repository at a time and with Git at the [lowest priority](#priority-of-git). A process that is not trusted cannot do it: old packs are deleted afterwards, and to be sure of packs from elsewhere the server would have to do more work than packing itself ([the numbers](PLAN.md#decided-in-phase-4b)).

`<data>/packing/<storage key>/` belongs to the server alone:

| | |
|---|---|
| `git/` | A repository with symbolic links to the packs and the loose objects of the real one, and with its refs of that moment. The index over all packs and the commit graph are copies, because Git writes through a link |
| `done` | What came of it. Everything that it speaks of is synced before it gets its name |

1. The server looks whether there is space, takes the refs, makes the directory, and lets go of the repository. Pushes, clones, renames and deletes go on.
2. Git packs there, with everything that the refs led to at that moment, and writes the index over all packs, the bitmap and the commit graph. Then `done` is written.
3. The server takes the new files into `objects/from-work/` of the repository and [checks them there](#what-is-checked-before-old-packs-go). Then they get their names beside the old packs. This takes long, and nobody waits for it.
4. With the locks, it looks at what changed since, brings in the index over all packs and the commit graph, syncs, and only then deletes the old packs, and only those that were there in step 1. Packs of pushes that came meanwhile stay. If objects were left out and a ref or a merge request leads to one by now, the old packs stay.

At every step the repository is whole, so it does not matter when the server is killed. With `done`, the next server goes on at step 3, so a restart does not lose an hour of packing that was finished. Without it, the work begins again. A repository that was purged meanwhile: what was made is thrown away. A renamed one is packed as if nothing had happened.

**An order means now.** `maintenance run` uses packs that were ready, and then packs once more if packs or objects have come since.

`packing/` holds nothing that cannot be made again. It is not in a backup. The server deletes only directories there whose name is a storage key.

### What is checked before old packs go

A disk can damage what lies in `packing/` for hours, and Git can have mistakes. So the server finds out that nothing is lost:

- **The files.** All that `done` names is there, under names as Git gives them, as files and not as links. Each ends with the hash of its content. A pack is called after its hash, and its index names the same one.
- **After packing everything:** Git walks through all that the refs of the repository, their logs and the merge requests in the database lead to, and has to find each object without the old packs. The refs come from the repository as it is now.
- **After packing what is new:** each object of the old packs is in the index of a new one or of one that stays.
- **The index over all packs and the commit graph:** Git's own `verify` finds nothing wrong.

If anything does not hold, nothing is deleted, what was made is thrown away, the reason is in the log as an error, and the repository is packed again later. If the only thing wrong is that somebody has made a ref since for something that was left out, that is no error, and it is just tried again later. [PERFORMANCE.md](PERFORMANCE.md#pages-while-a-repository-is-packed) says what this costs.

**These checks are against damage, not against somebody who wants to deceive them.** An index that was written on purpose to name objects that are not in its pack would pass. So nobody but the server may write into `packing/`, and whoever can do that can also write into the repositories themselves.

**Hours can pass between the first step and the last.** So the server checks every condition for deleting again right before it deletes, with `maintenance.lock` held: that no other repository borrows objects from this one, that nobody marked one of the old packs with a `.keep` file, that no push is under way, and that nobody holds the repository ([why](GIT-AND-ACCOUNTS.md#maintenance)). If a check fails, the old packs stay, and it is tried again later.

### Limits and turns

One repository must not keep the others waiting for ever, or take the machine:

- **Turns.** Among what is due, the next one belongs to the owner whose last turn is the longest ago. So somebody with a thousand repositories keeps others waiting for one of them, and not for all. What somebody orders comes before that.
- **Time.** All that Git does in one round of a repository has 4 hours together: packing it and looking at the new packs. One command ends after 3 hours, or after 4 hours of processor time over all its threads. Then the old packs stay, and the next owner has a turn. The last step, in which the new packs take the place of the old ones, is not cut by these 4 hours. A failure is tried again after an hour, then after two, and so on up to a day.
- **Memory.** [The limit for each Git](GIT-AND-ACCOUNTS.md#what-git-may-use), and `MemoryMax=` of the service.
- **While others wait.** Right before old packs go, the repository and `maintenance.lock` are held. The questions to Git at that moment have 10 seconds together, and clearing up afterwards has 10 more. If the questions take longer, no old pack goes, the new ones stay ready, and it is tried again after 10 minutes. Objects that could not be cleared up in time go with the next round.
- **Disk.** Nothing begins if the packs could fill the disk. All that a round will pack counts for that, loose objects too, with some room for indexes, and links count as links. All its new files together may not become larger than four times the repository and 100 MB, or than what may be used of the disk: 100 MB stay free for pushes.
- **Many repositories.** A round that found something to do packs for a minute before it looks at all of them again. That minute begins when it has looked at all of them.
- **Dates in the future,** which a wrong clock wrote down, count as not known, so they hold up nothing. That only packs sooner, and deletes nothing sooner.

## What is deleted for its age

Much is deleted 30 days after nobody needed it any more, so that people can have it back and mistakes are noticed. A clock that is set wrong would end all these waits at once. So one rule holds for all of them (`bs.db.aged`):

- **If the clock went ahead by more than a day since the server last looked at it, nothing is old for now.** That stays so until the whole wait has passed by a clock that went on as it should: for something with 30 days, 30 days. The log says so as a warning.
- **A server that was off for more than a day looks the same,** and so does a backup that was restored. Then things wait longer, too. The server looks each minute and writes it down once an hour, in the table `clock`.
- **Many small steps count together while the server runs.** It compares the clock with one that nobody can set. If it went ahead by more than 5 minutes since the server started, beside the time that passed, that is a jump as well. So is the time for which the machine was suspended.
- **If the clock goes back,** things only wait longer.
- **A number in the table that is no time** ends no wait: everything begins to wait anew.
- **A new installation begins with that wait.** So does an upgrade to this version, unless the schedules say that the server ran until less than a day before it. Then the clock counts as right.
- **A wait begins no earlier than the time last written down before the clock went back** (`bs.db.waits_from`). The server remembers that time across restarts, separately from the lower reading it needs to detect a jump back to the right time. If even the last jump is more than a day in the future, the server starts over. The hourly record can be up to an hour behind. That holds for offers of a repository, for what people can have back, for refs that keep what was replaced, for files that nothing uses, and for artifacts and logs of jobs. The other rows of this table go by the date that was written down.
- Whatever waits can be brought back for as long as it is there, also after its date.

| By this rule | Wait |
|---|---|
| Objects that no ref leads to, refs that keep what was replaced, entries in the logs of refs | 30 days |
| Offers of a repository | 14 days. The server removes the offer when it checks the clock or before an answer. After a clock jump, the receiver can still refuse. An attempt to accept with an uncertain clock or outside the stated dates ends the offer and leaves ownership unchanged. Setting the clock back cannot revive an ended offer. |
| Deleted repositories, and what was kept of deleted accounts | 30 days |
| Deleted issues, comments, reviews and their versions, and line comments | 30 days |
| Deleted releases | 30 days |
| Attachments (including release files) that were deleted, and those that nothing names | 30 days, and 7 |
| Files of Git LFS that nothing in Git points to, and large files that no repository has any more | [30 days for each](LARGE-FILES.md#the-store) |
| Sessions, invitations that ended, the log of webhooks | 30 days |
| Wrong passwords, and runners that nobody approved | 1 day |
| What a crash left in a repository: temporary files, lock files | 2 days |
| Notes about steps that ended the server | 7 days |
| Logs of jobs, and artifacts whose time is over | As long as [the settings](CONFIGURATION.md#settings) say, and the clock has to have been right for the last 30 days, or 7 for artifacts |
| Artifacts that were never complete | 1 day |

**Sessions and invitations** are no longer valid after their time, whatever the clock did. Caches are not covered, because they can be made again, and neither is `backup --keep`, which counts and does not look at dates.

**Git compares dates too.** It reads a time of 0 as "now", so with a clock near 1970 it would take every object for old. The server never gives it such a time.

## The worker

`blood-source worker` is a second process of the same program, for work with what comes from other servers, such as mirrors. Git reads there what a stranger sends, for minutes or hours, and that is where a mistake in Git would be used first. **So the server does not trust the worker.** It never opens the database, never writes into a repository, and what it says is input from a stranger. [Mirrors](MIRRORS.md) use it for fetches and pushes.

- **Who starts it.** On a machine that `install.sh` set up, systemd does: `blood-source-worker.service`, with [a user of its own](#what-the-isolation-gives). The setting `worker.user` in the unit of the server says so, and then the server never starts one itself: it would have all the rights that this is to keep from it. If the user is unknown, the server looks again every ten seconds. Jobs wait without counting a try. If the service does not run, jobs fail after a minute, and the log and `doctor` say why.
- **Without that setting**, as in a container, the server starts one as its child when there is work. That one ends with the server, after 50 seconds without work, or after 2 minutes if the server does not answer. If it ends at once three times in a row, the job is given up. One that ended because it had nothing to do does not count.
- **Exactly one works for a data directory.** It holds `work/results/worker.lock` with flock, and the file says who it is. A second one waits, and takes over within seconds. Before it begins, it ends every Git that the one before left. A Git also inherits the lock on the job it works for, so nobody else can take that job while it runs.
- **It hears of work** on a thread of its own, also while three others are busy, by asking the server on `work/server.sock`, which answers when there is some, or after 50 seconds. Its socket has four threads of its own and room for eight more calls. It refuses the next one at once. It also answers requests for the destination and sign-in of an active mirror order. The kernel tells the server who asks: only its own user, root and `worker.user` get an answer.
- **Its settings** come from the server, in `work/orders/settings.json`: which Git, how much memory, and how to log. The file with all settings has secrets in it, so the worker does not read it. If they change, the server tells the worker to end, and systemd starts it again.
- **Another version.** The server tells a worker of another version to end. It stops its Git without counting a try, and systemd starts the new one. An upgrade with `install.sh` stops both. What older versions left in `work/` is deleted unread.
- **Another data directory in the same place**, after a restore for example: the worker notices that its lock is not the one of that directory, or hears from no server for five minutes, and ends.

### Orders and results

The server writes in one place and the worker in another:

| `<data>/work/` | Who writes | |
|---|---|---|
| `orders/<time>-<number of the repository>/` | The server | `order.json` says what to do, and beside it is what else the worker has to read. The directory gets its name last, so all of it is there from the first moment |
| `results/<the same name>/` | The worker | `claim`, locked by whoever does the job and by every Git that works for it. `begun`, with a line for each try: after four the job is given up. `done`, the result, when all that it speaks of is synced. `room`, 16 KiB that are deleted before writing `done`, so that a full disk can still be reported |

**What the server wants to know about a job, it reads in its own order**: which repository, what kind, how long it may take. From the result it takes only what the kind of job asks for, and checks each name and number.

- Files of the worker are opened without following a link at any place of the path, only if they are files, and never read beyond a limit.
- Words of the worker are cut and lose control characters before they get into the log, on a page or on a terminal. A time that it names is never before the order and never later than now.
- A job that takes longer than its order allows is given up, whatever the worker says about it. So is one that a running worker does not begin for ten minutes.
- The server does not delete in `results/` if the worker has a user of its own, because it could be led elsewhere while it does. The worker deletes what belongs to no order.

**Objects of Git come in one way only**, `VersionControl.take_foreign`:

1. Each pack is copied into a file that nobody else ever had open, inside the repository but where Git does not look for objects. Its size is limited.
2. Git reads the copy from beginning to end and makes the index of it, with the same checks as for a push. An index, a bitmap or a graph from the worker is never opened.
3. Everything that the new refs will lead to has to be there, in these packs or behind the refs of the repository.
4. Only then the packs get to where Git finds them, and refs are made.

The import of packs only adds objects. The server decides separately which refs to prune and keeps replaced commits as after a push.

### What the isolation gives

As a service that `install.sh` set up, the worker is the user `blood-source-worker`. On native Ubuntu x64 and arm64 hosts, `tests/install` checks the worker’s access through systemd.

- **It cannot read** the database, its copies, `secret-key`, large files, the settings, or a repository that no job is about. In the directory of the data it sees `work/` and `repositories/` and nothing else, and the rights of the files forbid the rest a second time.
- **A repository is opened for its group when a job about it is made, and closed after the last one.** It can read that one and not write into it. The server closes its files and directories again, including the two directories above it when no job needs them. A file the worker already has open stays readable.
- **It writes** into `work/results/` and nowhere else.
- **It cannot use** `control.sock`, with which hooks and `blood-source admin` speak to the server, or the socket for sshd.
- **It sees no process of the server** in `/proc`, cannot read its memory, and cannot send it a signal.

What it does not give:

- **All jobs share one worker user.** A compromised worker can obtain sign-ins for other active mirror jobs. See [the limits of isolation](INSTALL.md#the-worker).
- **What it reads, it can send away.** It can reach the network, because mirrors need that, and it can read the repository of a job, also a private one.
- **It can make jobs fail,** and fill the disk that `work/` is on. There is no quota.
- **What it makes ends up in repositories,** after the checks above. If a mirror brings a commit, nobody but the other server can say whether it is the right one.
- **A mistake in the kernel** is not covered.
- **A worker that the server started as its child is not isolated.** It is the same user and can do what the server can: read the database and the key, and write into every repository. So it is in a container, with a unit of your own, or after replacing the program alone. What is done all the same: it gets none of the variables of the server except `PATH`, the language, the time zone and a few like these, no open files, and it cannot read the memory of the server or see in `/proc` what it has open. That stops accidents, and nobody who means it.

`work/` holds nothing that cannot be made again. It is not in a backup, and may be deleted while neither the server nor the worker runs. An order from before a restart of the machine that has no result is thrown away, because it was never synced. If the system does not say which start this is (`/proc/sys/kernel/random/boot_id`), no order is made. The server deletes only directories with the names that it gives to jobs. Anything else in `work/`, such as `lost+found` on a disk of its own, stays, and `doctor` names it.

### Adding a kind of job

1. A `Trade` for the worker (`server/src/worker/jobs.blood`): the names it knows, and a function that does the work. It gets the directory of the order, writes into the one of the result only, and gives each process that it starts the open file `claim`. It is provided in `run_worker` in `server/src/cli/worker.blood`.
2. Where it is wanted: `bs.worker.make` writes the order, `bs.worker.finish` waits, `read_outcome` reads what the worker says, and `discard` ends it. Read `made` as you would read a request from the internet. Check again before using it: time has passed, and the person who asked may have lost the right.
3. A text under `background-work.worker*` in `locales/en-GB.po` and a branch in `TasksSection.tsx`, for the administrators' page.
4. A test that gives the server a false result of this kind. `server/src/worker/testing/worker_trial.blood` has an example of a kind, and `jobs_tests.blood` of the lies.

## Imported repositories

[`import apply`](IMPORT.md) inserts the Git record directly. It emits no
ordinary events. An imported repository and its wiki start with
`import_hold` set and Actions off. The common `has_actions` check covers
followers and schedules. The owner's explicit switch starts at the newest
event. No old job, workflow, hook or schedule is enqueued. A new external
integration needs separate approval and a fresh starting point. Local
maintenance continues. File collection counts `import_files` until
publication or abandonment.

## Who asks for work

A change that needs work adds the task itself. Where that would tie the code of pushes to everything that follows from one, a thread reads the events and asks instead. Its place in the events moves in the same transaction as the tasks, so nothing is left out:

- `bs.hooks.follow_events` makes deliveries of events.
- `bs.following.follow` updates [notifications](#notifications).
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
- **The worker as a service** has a low share of processor and disk (`CPUWeight=20`, `IOWeight=20`) and `nice 19` on top. Its limit for memory is its own, and its Git gets its limit from that.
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

`server/src/tasks/tasks_tests.blood` has the rules, with a clock that the test sets.

`tests/packing/run.py` stops Git and the server at four named points. It checks every acknowledged ref after recovery and on a full disk. `tests/worker/run.py` checks the worker’s isolation and what happens when it dies on the job.

## Notifications

The migration puts `following` at the newest event. Only live issue, merge request and publication events count. Earlier events, imported rows, historical reviews, references and names without a live author do nothing. Import brings no subscriptions, even for an author later joined to an account. New activity there works as elsewhere, even while Actions is on hold. Each part remembers the newest event when switched back on, so a delayed event from before that cannot slip through. No work on a push waits for notifications.

The first transaction records participants, adds a job to `notice_work` and advances the event cursor. At most 256 are active, four per repository and four per sender. The others keep their place on disk. Each turn also considers a waiting event for admission. Each turn takes at most one new event and delivers to at most 256 accounts in account number order, then puts the unfinished job last. The entries and the new position commit together. A restart picks up both. An older delivery cannot replace a newer one or put its time back. Each batch has a careful step. Failed batches wait a second while others go on. Four failures leave the event aside with one error in the log. Malformed details are skipped and logged once. A choice records the latest event number so a delayed event cannot undo a choice. Leaving a conversation wins over watching the repository. Muting the repository wins over both.

- Only the actor's own account is skipped. Agents have their own preferences and inbox like people, subject also to their owner's rights. Jobs can cause news for people through their public changes. They have no inbox, subscriptions or stars. Delivering, marking and following never generate events, so the follower cannot feed itself.
- An event can bring in its writer, at most 32 assignees, one person asked for review and 20 distinct names from Markdown. The first 64 KiB of a text count, plus up to 20 line comments of 4,096 characters each for a review. A sender has 200 names an hour, including misses. Agents share the allowance of their owner. Jobs share one per repository. Starring, watching and returning to participation share a limit of 1,000 changes per person per hour. Unstarring, muting and leaving always work. Code is skipped. On an edit only names added since the previous text count as mentions, including on imported issues and comments. The automatic subscription keeps the reason for joining.
- Mutes and decisions to leave always fit. Returning to participation keeps just a temporary cutoff while earlier events are pending. Stars, active watches, active conversation subscriptions and inbox entries each have room for 10,000 per person and 10 million in all. At capacity, new automatic subscriptions and new subjects are skipped. Existing entries can still be updated. At most 100 pins per person. Maintenance forgets read entries after 30 days and unread after 180 days in batches of 1,000, measured from the latest activity. Pins stay. The usual protection against jumps of the clock applies.
- Choices, inbox and work use database numbers. Renames and transfers keep them with the same account, repository and subject. Disabling an account or deleting it during the recovery period hides its choices and stops delivery. Permanent account clean-up removes them, its inbox and sender budget. Deleting a repository hides it and its entries. Purging it removes its choices, entries and queued work. Once recovery has expired, a zero purge time marks a repository or account whose purge has begun. Following rows go in batches of 500 and the next cleanup resumes an interrupted purge. Losing access or switching off a part hides the affected entries even in counts and bulk changes. Restoring access shows what remains. Missed events are not replayed. There is no block list yet. Ordinary backups include all this state.
- Conditional GETs keep at most 512 validators in memory, keyed by caller, site and request. A single lookup checks a generation changed by database triggers on the inbox, its subjects and the tables that decide access. A change requires another check of visibility. The client sees only a digest of its answer and count. Only an unchanged cached answer can give 304 from a date alone. After restart or eviction use the tag or expect a full answer. If the date would stand still or go backwards for a different answer, it is omitted until a later second.
