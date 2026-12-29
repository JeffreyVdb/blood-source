# Actions: how it works

Decided for phase 5 on 2026-12-28. [ARCHITECTURE.md](ARCHITECTURE.md) says where code goes; this file says what the parts promise each other, and who may make a machine do what. What is the same as at Forgejo and Gitea, and what is not, is in [COMPATIBILITY.md](COMPATIBILITY.md#3-actions).

This is a plan until the part is built. "Built so far" at the end says what is.

## The parts

| Part | What |
|---|---|
| `pkg/workflow` | Reads a workflow, evaluates expressions, compares events with triggers, makes the entries of a matrix, computes when a schedule is due. Computes only: no files, no network, no clock. Knows nothing of Blood Source |
| `bs.actions` | Runs, jobs and steps in the database: what starts, what waits, who gets which job, what becomes of it. Secrets, variables, runners, approvals |
| `bs.logs` | What jobs print. An interface that the store of phase 6 can stand behind |
| `bs.artifacts` | Files that jobs leave behind |
| `bs.web.actions`, `bs.web.runner` | Addresses for people and clients, and those for runners |
| `bs.runner` | The program on the machine that does the work: `blood-source runner` |

**Who evaluates what.** The server reads the workflow at one commit, and decides everything about whole jobs: `on`, `if` of a job, `needs`, matrix, `runs-on`, `concurrency`. The runner evaluates what is inside a job: `env`, `if` of a step, `with`, `run`, `outputs`. Both use `pkg/workflow`.

## Runs, jobs and steps

- An event becomes a run for each workflow whose `on` fits. The run keeps the commit, the ref, the event, who caused it, and the text of the workflow. What happens to the branch later changes nothing. [Packing](GIT-AND-ACCOUNTS.md#maintenance) keeps the commit until the run is done. After that it stays only while a branch, a tag or a merge request leads to it, and 30 days longer. So an old run of a commit that a forced push replaced can be read for good, but running it again then fails when the job fetches the commit.
- A thread follows `events`, as webhooks do. Its place moves in the transaction that writes the runs, so none is missed and none is there twice.
- A run has attempts. Running it again makes new rows of jobs and keeps the old ones with their logs. How each earlier attempt ended, why, and when it began and ended is in `run_attempts`. One can run everything again, what did not pass, or one job. What needs those jobs runs again too, and everything else keeps its result. Of a matrix only the chosen entry runs again, whatever became of the others. A job inside a workflow that is called runs again with all of that call.
- **States of a job:** `blocked` (its `needs` are not done, or the run waits for approval), `waiting` (a runner may take it), `running`, `done`. A job that is done has a result: `success`, `failure`, `cancelled` or `skipped`. The state of a run follows from its jobs.
- **The state machine** is `bs.actions.advance(run)`. It looks at a run, decides without side effects what can happen next (`planning.blood`), and writes that in one transaction, only if the run is still as it was. Whoever changes something asks for it with the task `actions.advance` in the same transaction, so the server can stop or crash at any point without losing track of a run.
- **Checks:** each job reports a status to the commit with the context `<workflow> / <job> (<event>)`, so that protected branches and merge requests work with them. The server writes it itself, in the transaction that changes the job. A job of a matrix and one that calls a workflow report once their entries are known. A job that was skipped because of its `if` passes; one that was skipped because a job before it failed counts as failed. A run that waits for approval reports `<workflow> (<event>)` as pending. Automatic merging also waits for every run of the commit that is not done, and for events that nobody has looked at yet.
- **Checks on a new attempt.** A job that ended before its matrix or name could be evaluated already has a check under its original name. If a later attempt gives the entries their own names, the original check reports the worst result of those entries. It stays pending while entries are outstanding unless one has already failed.
- **The names of these checks belong to the server.** Nobody else can report a check whose name ends with an event in brackets, such as `(push)`, or, while Actions are on, begins with the name of a workflow and ` /`. That does not depend on whether the check is there yet. Upper and lower case count as the same, and names with control characters, invisible characters or unusual spaces are refused. Where a protected branch asks for a check of Actions, only the run itself can give it, and a workflow that was skipped with `[skip ci]` leaves it open. A pattern counts as one for Actions if a check fits it that the server reported lately. So `*` and `**` count as one as soon as Actions have reported a check that fits, and then the check of another CI does not fulfil them on a commit with `[skip ci]`. Whoever uses both names the checks one by one.
- **`concurrency`** is honoured for workflows and jobs. Groups belong to one repository, those of workflows and of jobs apart, and those of outside runs apart for each merge request. Without a group, a new push cancels the run of the same workflow for the push before it on that branch. A push to a merge request does the same for that merge request. A workflow that names a group decides itself: nothing is cancelled unless it says `cancel-in-progress`. What waits for a group goes in order, and a run that is cancelled before its turn is over at once. A job whose group is held by a job that it is inside of, because that one calls its workflow, would wait for ever, so it fails and says why. Two jobs that each hold a group and call a workflow with a job in the group of the other do wait for each other, until somebody cancels one.
- **Schedules** are read from the default branch whenever it changes. UTC unless a zone is named (`timezone:` beside `cron:`). A time that is skipped in spring moves forward to the first that exists, and one that comes twice in autumn runs once. A schedule that was missed runs once. After 60 days without any change in the repository its schedules pause, and the page for Actions says so. The rules of the zones are those of the machine, in `/usr/share/zoneinfo`; without the package `tzdata` only UTC works, and a workflow that names another zone says so.
- **`[skip ci]`**, `[ci skip]`, `[no ci]`, `[skip actions]` and `[actions skip]` in the message of the newest commit start nothing for a push or a merge request.
- **What changes around it:** archiving or deleting a repository, switching Actions off, and disabling or deleting its owner cancel what is open there, and nothing new begins. Making a repository private cancels what is open too. The same goes for what a person or agent who was disabled or deleted has started elsewhere. A transfer does too, and ends approvals and trust, because other people decide now. What happened before a transfer, or before Actions were switched on, starts nothing afterwards. All of this is asked again in the transaction that writes the runs. A new name changes nothing.

## Who may start what

| What | Who |
|---|---|
| Push, tag, branch, release and so on | Whoever may do that. The rights to the repository are what counts |
| `workflow_dispatch`, running again, cancelling | `WriteRepository` |
| Schedules | Nobody asks. They are in the default branch, so somebody with write access put them there |
| `pull_request` from a branch of the same repository | Whoever could push to it. It counts as inside |
| `pull_request` from a fork | Anybody who may read. Counts as **outside**, whoever opened it |
| `pull_request_target`, `issues`, `issue_comment` and the like by somebody without write access | Runs the workflow of the default or base branch, never the one of the stranger |

**Outside runs** get no secrets, and a token that only reads. That does not depend on the person: a fork is never inside, also not that of an owner.

**Approval.** A run that somebody without write access caused waits until somebody with write access approves it, before any runner hears of it. That goes for `pull_request` from forks and for all other events, also those whose workflow comes from the base branch. One can approve this run, or trust the person in this repository from now on. Then the runs that they cause begin at once, also those that change workflows and those that get secrets. A merge request from a fork still waits if its author, or whoever pushed to it last, may not write and is not trusted. A new push to the merge request is a new run and asks again. Every change of what a run does (the commit, the workflow) needs its own approval: approving names the commit that was shown. The merge request looks at its branch once more before that, so a push that arrived a moment ago counts too, and the approval of a commit that is no longer proposed is refused (`run-other-commit`). If the server cannot look at the branch now, it refuses too, with `busy` or what went wrong, and does not go by what it knew before. A push after that does no harm: a run does the commit that was looked at and no other. Once the merge request is closed, merged or deleted, its runs cannot be approved any more (`run-merge-closed`), except those that the closing itself started (`types: [closed]`). Several runs that wait for one change are approved together, in one transaction: if one of them cannot be approved, none is, and nobody is trusted. The page shows the change of the first 20 workflow and action files, counts all of them, and names each one that it does not show, with the reason. If the server cannot find out which files a run from outside changes, the page says so, also when it knows it of the other runs. A run from outside gets no secrets, approved or not. A run whose workflow comes from the base branch, such as one for `pull_request_target`, `issues` or `issue_comment`, has the secrets and may write once it is approved, and the page warns of that. The danger is code from outside that the workflow runs, or text from outside, such as a title or a comment, that it puts into a script.

**A changed workflow gets no more rights.** What a run may have is decided from where its event came from, before the workflow is read. `permissions:` can only take away.

**Jobs cannot start endless runs.** What a job does with its token starts no new runs. The one exception is `workflow_dispatch`, and such runs can start each other at most 8 deep. At most 50 can go back to one run that no job started, counted again when somebody runs that one again. Each run records which one caused it. `workflow_run` follows at most 3 runs in a row, and never one that nobody approved. It tells the attempt and the result that the run had when it ended, also if it runs again by then. That is why a run cannot be deleted in the moment before its end was read: the answer is `busy`.

## The token of a job

`bs_job_` and 43 characters, made when a runner gets the job, stored as a hash.

- It is for **one repository**. Everywhere else its holder is a stranger, who may read what is public.
- It acts as the account `actions`, which nobody can sign in as, rename, disable, delete, invite or make a member, and which is in no list. If somebody had this name before the upgrade, the built-in account has the first free one of `actions-2`, `actions-3` and so on. Its number is always -2. A push keeps the number of the job in `pushes.job_id`.
- Inside: read and write the code, issues, merge requests and statuses of the repository. Never its settings, secrets, webhooks, protected branches or people, never the site. It follows the rules of protected branches as somebody with write access who is not listed. Outside: read only. `permissions:` narrows both.
- In a private repository, runs, logs and artifacts need the word `actions` in `permissions:`, also if the job may read the code. In a public one anybody reads them without a token, so refusing them to a job would protect nothing: it would leave its token away. It is the same for the code there. Changing anything needs the word everywhere. What a job wrote about a run, its summary, is shown with the word `actions` alone. Links in it to issues and commits, and what a run from outside changes, are only there for whoever may read those too. With `actions: read` a job can read those of other runs of its repository, as after `workflow_run`. With `actions: write` it can delete artifacts, but only those of its own run. A test compares every address about a repository with the word that opens it (`server/src/web/job_words_tests.blood`), and a new address has to be added there.
- Where a protected branch does not count the approval of whoever pushed last, and a job pushed last, one extra approval is needed: whoever let the job do that could be one of those who approve.
- It cannot approve a merge request, approve, run again or delete a run, switch a workflow on or off, order an automatic merge, or report a check under a name that belongs to Actions (see below). A commit that it pushes closes no issue.
- Files at issues and merge requests ([attachments](ISSUES-AND-MERGE-REQUESTS.md#files-at-issues-and-comments)) it can only read, where `permissions:` lets it read a text that uses them: `issues` for issues, `pull-requests` for merge requests and their reviews. It uploads, renames, deletes and restores none, because all jobs share one account, and nobody could say whose a file is. Small copies of pictures come with reading. It does not set up Git LFS, remove unused files, or look for the largest ones.
- **It ends with the request to end the job**, not when the runner is done with it. That goes for cancelling, a repository that is transferred, archived, deleted or made private, Actions that are switched off, a runner that is removed, and a job that is over or lost. The runner still has 10 minutes to say how the job ended, at its own addresses, which take the token for nothing else.
- **A runner that was removed says nothing any more.** Its jobs end as lost in the same transaction that removes it. From then on its signs, steps, lines and results are refused with `job-done`, also if they say that a job succeeded.
- **Somebody has to stand behind it.** Whoever caused the run, approved it or ran it again last must still have the right to do that. For a push, a start by hand, an approval or a new attempt that is write access, and being trusted is not enough. Nor is it for a merge request from a branch of the repository itself, because its run has secrets: trust is for people from outside. If they are disabled, deleted, removed or may only read, the token ends, the runner hears `cancel` with its next sign, and what waits is cancelled. After approval, the stranger who caused the run must still be able to read the repository. A run that a job or `workflow_run` started stands and falls with the one it came from. Behind the push of a [deploy key](SSH.md#deploy-keys) stands the key itself: it must still be there, switched on and allowed to write, and whoever answers for it must still administer the repository. Nobody has to stand behind a schedule.
- All of this is looked up for each request as it is now, and once more in the transaction that changes something, so a request that began before does not slip through.
- It works for the API, and for Git and Git LFS over HTTP as the password with any user name. Not for SSH, signing in, or making other tokens.
- Addresses for artifacts take it too, and only for its own run. A job that was cancelled cannot send or delete artifacts any more, also at an address that it got before.

## Secrets and variables

- Of a person or organisation, and of a repository. The one of the repository wins. Names as Forgejo has them: letters, digits and `_`, not beginning with a digit, `GITHUB_`, `GITEA_`, `FORGEJO_` or `BLOOD_`.
- Encrypted with `bs.secrets.Vault`. Nobody can read them again, neither in the interface nor through the API.
- A runner gets only those that the run may have, with the job, and keeps them in memory. They are never in a file that outlives the job, never in the arguments of a process.
- **Masking:** each value, each line of one that has several, and its usual encodings (base64 at three offsets, URL, JSON) are replaced by `***` in the runner before a line leaves it, and what `::add-mask::` names. So are the token of the job, the one for artifacts and the secret in the address of the caches, and they come first. No limit leaves one out silently: a job with more than can be hidden does not begin, see [RUNNERS.md](RUNNERS.md#safety). Reasons, names of steps, annotations, outputs and the summary go the same way. Whoever writes the workflow can still get a secret out. Masking is against accidents.
- Values shorter than 3 characters are not masked, and saving one warns about it.
- A value has at most 64 KiB, and a place at most 100 secrets and 100 variables.
- If a secret of the repository cannot be read, the one of the owner does not take its place: a job would use the wrong one and not notice.
- A reusable workflow gets what its caller gives it (`secrets:`), and all of them with `inherit`.
- A call that lists secrets can give a reusable workflow at most 100 of them and 1 MiB together (`inherit` passes on what is there and nothing more), and all calls around one job share one limit for the work of their expressions. Otherwise the job fails and says why.
- They stay with a repository that is transferred, and so do its runners.

## Who becomes a runner

- **Anybody who reaches the server can ask.** That makes a row that waits, and nothing else. The answer says `waiting` and nothing about the server. At most 5 machines wait for one address and 50 in all, and each for a day.
- **A code** lets one machine in without waiting. It begins with `bs_code_`, works once and for one hour, and is for the place where it was made: a repository, an account, an organisation or the server. The API of Forgejo and Gitea calls it a registration token. Their own runners cannot use it, because the protocol is another one.
- **A machine without a code** waits for an administrator of the server, who can let it in for any place. The administrators of a repository and the owners of an organisation or account make codes instead. They never see machines that wait, because nobody could tell them whose those are.
- **The machine makes its secret itself** and sends only the hash. With Forgejo's `POST .../runners` the server makes one and shows it once.
- **Labels** are what the machine says when it joins. Afterwards only people change them.
- Pausing keeps a runner from new jobs. Removing it ends its jobs as lost.

```
blood-source admin runner list
blood-source admin runner approve 3 --for acme/tool
blood-source admin runner code --for acme
```

## Limits

All of them are for input from strangers. A workflow that breaks one makes a run that failed and says why, never an error of the server.

| What | Most |
|---|---|
| A workflow file | 512 KiB, 100 files in the directory |
| YAML | 20,000 values with aliases counted each time they are used, 24 deep |
| An expression | 21,000 characters, 50 deep, 10,000 steps, results of 1 MiB |
| Entries of a matrix | 256 |
| Jobs of a run | 512 |
| Steps of a job | 1,000 |
| Reusable workflows inside each other | 4, and 20 files for a run |
| Runs that are not done | 500 for a repository, and 100 more that wait for approval, so that strangers fill only their own places. More are refused, and the commit gets a check that failed |
| Attempts of a run | Running it again works 50 times, as on GitHub. Then a new run has to be started (`run-again-too-often`) |
| Outputs of a job | 1 MiB, and 4 MiB for all jobs of an attempt |
| Inputs of called workflows and values of matrices | 4 MiB for all jobs of an attempt |
| What a job gets with `claim` | 16 MiB |
| Runs that go back to one | 50, if jobs start them |
| Lines of a log | 65,536 bytes each, the rest is cut; 256 MiB for a job. 200 MB of the disk stay free |
| Artifacts | 2 GiB each in at most 1,000 blocks, 100 for a run, and 10 GiB for a repository unless the settings say otherwise. 200 MB of the disk stay free |
| People who follow a log at the same time | 8 with a place to wait, half of them for one address, or for one network (/64) with IPv6. Others are told to ask again after 3 seconds |
| Time of a job | 6 hours unless `timeout-minutes` says less, or the settings of the runner |

**Taking turns.** Of the jobs that a runner could take, it gets one of the owner with the fewest running jobs. If several have as few, it is the turn of the one who got a job the longest ago (`action_turns`), and of theirs the oldest job goes first. So one busy repository does not keep the others waiting, also where there is only one runner with one place.

## Between runner and server

The runner calls the server, over HTTPS, at `/api/blood-source/v1/runner/`. It needs no open port. JSON, with the secret of the runner (`bs_run_…`) or of a job (`bs_job_…`) as `Authorization: Bearer`.

| Request | With | What |
|---|---|---|
| `POST join` | nothing, or a code | A machine asks to become a runner: name, system, processor, labels, version, and the hash of a secret that it made itself. With a valid code it is approved at once, otherwise it waits for an administrator |
| `GET self` | runner | `waiting`, `approved`, `refused`, and its settings |
| `POST leave` | runner | It is no runner any more, and its jobs are lost. `runner remove` says this |
| `POST claim` | runner | `{"claim": "<uuid>", "free": 2, "wait": 50}`. [A job](#the-answer-to-claim), or 204 with `Retry-After`. Waits up to `wait` seconds |
| `POST jobs/{id}/start` | job | The machine begins now. Answers 409 if the job is over |
| `POST jobs/{id}/lines` | job | `{"first": 120, "lines": [[time, step, "text"]]}`. Answers `{"next": 140, "cancel": false}` once it is on the disk |
| `POST jobs/{id}/steps` | job | The state of its steps, each whole, so that it can be sent twice, and all `annotations` so far |
| `POST jobs/{id}/beat` | job | Still there. Answers `{"cancel": false}` |
| `POST jobs/{id}/finish` | job | Result, outputs as an object of names and texts, steps, and how many lines there are. A `reason` if no step says why, `annotations`, and the `summary`. The same again is no mistake |
| `GET install.sh` | nothing | The installer script `install.sh` of this server |
| `GET binary` | runner or code | Version, commit, and available targets with SHA-256 and size (does not consume the code) |
| `GET binary/{target}` | runner or code | The `blood-source` binary for `linux-x64` or `linux-arm64`, with `X-Blood-Source-Sha256` and `X-Blood-Source-Version` |

A job that is over answers 409 `job-done`, and only to its own token. Every other secret gets 401, also for a job that does not exist.

The server keeps a `reason` that it knows, `too-long` or `lost`. Any other is a sentence, and becomes an annotation. An annotation is `{"step": 1, "level": "error", "title": "", "message": "…", "path": "src/a.c", "line": 7}`: at most 50 for a step and 1000 for a job, a text of at most 4 KiB, and only paths inside the repository. Invalid ones are left out, because an annotation must not keep a job from ending. The summary has at most 1 MiB. Control characters are replaced, except line feeds and tabs in messages and the summary. All of it comes from the workflow, so whoever shows it treats it like a comment of a stranger.

### Runner resources

An approved runner can include `resources` with a claim. With no slot free it sends `free: 0` and `wait: 0`, which returns 204 without assigning work. The server timestamps the readings. They have no effect on scheduling. The object contains `slots` and optional `cpus`, `busy_percent`, `memory`, `available`, `disk`, `disk_used`, `quota`, `memory_limit` and `memory_current`. Sizes are MiB and CPU quota is in thousandths of a CPU. See [the overview](RUNNERS.md#reading-the-overview) for scope and lifetime.

### The answer to `claim`

One JSON object. It is the only answer of the server that has secrets in it, and has `Cache-Control: no-store`.

| Field | What |
|---|---|
| `id`, `token` | The number of the job, and its token. Asking again with the same claim gives the same job another token, and the first one stops working |
| `name`, `key`, `labels`, `timeout_ms` | What people see, the id in the workflow, `runs-on`, and how long it may take |
| `body` | The job as it was written, as JSON |
| `env`, `defaults` | Those of the workflow around it. `defaults` has `shell` and `directory` |
| `outputs` | Names and expressions, from `body` |
| `github`, `needs`, `matrix`, `strategy`, `inputs`, `vars` | The contexts of the same names |
| `secrets` | Names and values. `GITHUB_TOKEN`, `FORGEJO_TOKEN` and `GITEA_TOKEN` are always there, with the token of the job |
| `unreadable` | Names of secrets that should be there and are not: the key is lost, only the name was imported, or a workflow that is called requires one that its caller did not give |
| `cache` | `repository`, the one scope to `write` for, and those to `read`, the most important first. A run from outside writes only to `outside/...` |
| `results_url` | Where artifacts go. See below |

**No job runs twice.**
- `claim` carries a number that the runner made and wrote to its disk before it asked. If the answer is lost, it asks again with the same number and gets the same job.
- The server gives a job to one runner, once. If that one is lost, the job has failed, and says so. It is not given to another, because nobody can know what it did already. Only people run it again.
- The runner records that it begins a job before it runs any of it. If it finds a job at its start that it had begun and that is not running any more, it reports it as failed.

**No line is lost.**
- Lines are counted from 0. The runner writes them to its own disk first, and deletes them once the server has answered.
- The server stores a batch, syncs, and answers with the number it expects next. What it has already is not stored again; a gap answers 409 with the number it wants.
- `finish` is refused until all lines are there.

**The server is away.** A job goes on, and the runner keeps its lines. When the server starts, it begins to count again how long it heard nothing, so a restart never makes jobs lost. After 10 minutes without a request from its runner, a job is lost. If the runner comes back later, it hears that and ends it.

**Waiting costs little.** `claim` waits as long as the runner says, at most 50 seconds, and ends as soon as there is a job. Each runner can have one request that waits. They have a lane of their own in `pkg/httpd` with up to 32 threads, a quarter of them for people who follow a log, and fewer if the settings of `http` and `ssh` leave no room for them, so they never keep a page waiting. Of the places for a log, people without a session or token have at most half together, and those of one address who have one at most half, so whoever is signed in finds some however many strangers there are. Only a request that may read the log goes there, and its place is free about a second after its client left. The runners of one owner have at most a quarter of the places, and so do all that one person let in, for whichever organisation. The last quarter is for those who have none. One address has at most three quarters, as many can be behind one. The place is taken before the request goes there, so nobody stands in line for one. If there is no place, the answer comes at once, with `Retry-After`.

### What the runner sends, and how it reads a "no"

Every "no" has a `code` in its JSON, as everywhere in our API. The runner takes 400, 401, 403, 404, 409, 410, 413 and 422 for an answer only with it. Without one, something on the way answered in the server's place, and the runner tries again: a proxy whose server is being updated must not end a job.

**A step** is `{"number": 1, "name": "Run make", "state": "running", "result": null, "started_at": 1767000000000, "finished_at": null, "first_line": 12, "lines": 40}`. States are `waiting`, `running` and `done`, results `success`, `failure`, `cancelled` and `skipped`. Number 0 is "Set up job". The last one is "Complete job", and in front of it come the ends of actions that have some, which are known only during the job. **An annotation** is `{"step": 1, "level": "error", "title": "", "message": "…", "path": "src/a.c", "line": 7}`, at most 50 for a step and 1000 for a job.

**The body of `finish`** is `{"result": "failure", "reason": "too-long", "summary": "…", "lines": 1200, "outputs": {"name": "text"}, "steps": […], "annotations": […]}`. `reason` is empty, `too-long`, `lost`, or a sentence. `summary` is what the steps wrote to `GITHUB_STEP_SUMMARY`, at most 1 MiB.

`retention_days` in `github` is the setting `actions.artifact_days`. `results_url` is the setting `public_url`, and empty without one. Artifacts go there, as `github.server_url` is where checkouts go: containers may not reach the server at the address that the runner uses.

## The runner's machine

The first one holds somebody's work, keys and passwordless `sudo`. So:

- **An account of its own**, `blood-source-runner`, without a password, a shell or groups, with its own range of subordinate ids. It is in no `sudoers`. The home directories of others are not visible to its service (`ProtectHome`, and a file system that shows only what is needed).
- **Rootless Podman** of that account, with its own storage. The sockets of Docker and Podman of others are out of reach. Containers never run privileged, and workflows cannot ask for host paths, devices, the host's network, or more rights through `options:`.
- **Limits by the kernel:** memory, processors and processes for all jobs together, and for each job. Two file systems of fixed size: one for what jobs write, and one for the state and the lines that the server has not got yet. So a job that fills its disk loses no line, and does not stop the service. Part of the disk for jobs is held back for cleaning up: see [the disks](RUNNERS.md#the-disks).
- **Four units, not one.** One service with `Delegate=yes` was the plan, and is impossible: systemd cannot start a service again while control groups below it hand on limits ("Device or resource busy"), and takes the limits of running jobs away when it tries. So a slice has the limits, one unit holds the processes of jobs and is never restarted, and the runner itself is another one. The runner moves what it starts from its own unit to that of the jobs. For that the account may write one file of the slice, `cgroup.procs`, which stays with root: `rw--w----`. The fourth unit has the rules, see below.
- **No setuid.** Debian and Ubuntu install `newuidmap` with all rights of root, which needs `CAP_SYS_ADMIN` in the service and sees no hidden processes. The root step of the service keeps copies that have one capability each, as Fedora and Arch have them.
- **Podman 4** mounts a `/var` of its own while it makes networks, so its home and runtime directory are at `/srv` and `/run` inside of the service.
- **The network:** jobs reach the internet and their own services. A rule for the ids of that account refuses the machine itself, private networks (IPv4 and IPv6), link-local addresses and the tailnet, except the address and port of the server and port 53 of the name servers. The runner tries this at its start and takes no jobs if a private address answers. A unit of root outside of the slice loads the rules, asks the kernel five times a second for the number of the last change to nftables, and compares the whole table when that number moved. If any part differs, it freezes the slice, loads the rules again and lets the slice go on. The account cannot do that itself: a probe with sockets does not see every rule, and what an account freezes it can also start again. The runner only keeps such a probe as a second look. [RUNNERS.md](RUNNERS.md#what-protects-the-machine) has the whole list, and what is not protected.
- **One command**, `blood-source runner setup`, sets all this up, says beforehand what it will do, and has a counterpart that removes it.
- **After each job** its containers, volumes, networks, directory, the images that it built and the caches that it did not finish go, also after a crash. Images that were fetched stay until the space is needed. That is looked at while jobs run too: each job notes the images that it needs, and those stay.
- **The secret of the runner** is in a file that jobs cannot reach. It can take jobs, and nothing else: it reads no repository.

What stays: somebody who breaks out of the container, through a hole in the kernel, is that account: without files, keys or rights of others, but on the machine. A machine for strangers' code should be a virtual one. The documentation for administrators says so.

## Inside a job

`blood-source runner run` is a service that asks for jobs. Each job is a process of its own, `blood-source runner job`, which talks to the server itself with the token of the job. So the service can restart, or be upgraded, while jobs go on. [RUNNERS.md](RUNNERS.md) is for whoever sets one up.

- **What a process knows of another** is on the disk. The process of a job holds a lock on its directory as long as it lives. A directory with `job.json` was begun; if nobody holds the lock, the service starts a process that only reports the end. The description of the job, with its secrets, goes through a pipe and is never written down.
- **The container** is the image that the runner has for the label of `runs-on`, or the one of `container:`. Each step is a `podman exec` of a small program of ours in the container (`helper.c`), which gets the arguments, the environment and the script through its input. So nothing of a step stands in an argument on the machine, where other accounts could read it. What Podman does get as arguments goes through one place, `words.blood`, and if the name of an image, an option, an entry point, the name of a variable or anything else there has a secret in it, the job is refused for the same reason. Podman itself has a clean environment.
- **Where things are:** the workspace is `/workspace/<owner>/<name>`, everything of the runner is below `/blood-source`. The files for `GITHUB_ENV` and the others are new for each step. They are read without following links, 1 MiB each, and only if they are plain files.
- **Limits hold or nothing runs.** Podman says nothing if it cannot set a limit. So the runner looks at the control group of each job's container, and refuses the job if the limits are not there.
- **Services** are containers in a network that belongs to this job. The job reaches them by name, and on its own `localhost` at the port that `ports:` names. No port of the machine is opened. The environment of a service goes through secrets of Podman, not through arguments. Those stay until the job is cleaned up.
- **Images** that a workflow names are always asked for at the registry, with the workflow's credentials or none, also if they are here already: the copy could come from somebody else's private registry. Images for labels belong to the administrator. They are asked for every 12 hours, and an older copy is better than none.
- **`uses:`** fetches an action with Git into a store that has each repository once. A job gets the files of one commit written out for itself, so no job can change what another one uses, and Git checks them against the commit each time. Git runs without configuration, hooks, submodules and filters. `owner/name@ref` comes from `actions.default_url`, `https://github.com` unless the settings say otherwise, because that is where nearly all of them are; Forgejo takes `https://data.forgejo.org`. A whole address works as well, and so does `./path` in the workspace. The token of the job is only sent to our own server.
- **JavaScript actions** run with the Node.js of the image. If it has none that is new enough, that of the usual image is mounted beside it.
- **Docker actions** are built or fetched and run in the network of the job. A Dockerfile cannot take an image from the disk of the machine (`dir:`, `oci-archive:` and so on), also not under a name that it puts together from variables: a policy for Podman refuses all but registries (`policy.blood`). A build has the limits of the job in a control group of its own, so that it also ends with everything it started (`builds.blood`).
- **Cancelling** sends SIGINT, SIGTERM after 7.5 seconds, and SIGKILL after 2.5 more, to everything that the step started. Steps with `always()` or `cancelled()` then have 5 minutes.
- **Artifacts** go from the container to the server, with the protocol that `actions/upload-artifact` 4 and later and `actions/download-artifact` speak (`ACTIONS_RESULTS_URL`). These actions refuse to work when `GITHUB_SERVER_URL` is neither github.com nor a name under `.localhost`. That is in their own source (MIT, `isGhes`), looked at on 2026-12-28 in versions 7.0.2 and 8.0.2. So the runner gives exactly these two actions another value there, and unchanged workflows work.
- **Caches** are answered by the machine of the runner (`ACTIONS_CACHE_URL`, the first version of that protocol, which `actions/cache` 6.1.0 uses with every server that is not GitHub). A process for each job listens on a socket on the disk, and our program in the container passes a port of the container on to it. So no port of the machine is open to jobs. The address has a secret of the job in it. An entry is there when all of it is there, or not at all. What is being sent has the number of its job in its name and goes with that job. All of it together has the limit of one repository.
- **`hashFiles`** reads at most 8 GiB, counted as the files say, also if they have holes. It ends when the job is cancelled or its time is over, and so do Git and fetching and building images.

**Not as on GitHub**
- `pre:` of an action that another action uses runs right before that action and not at the start of the job.
- A composite action does not see `secrets`. It gets what `with:` gives it.
- `shell: python` takes `python3` where there is no `python`.
- `::set-output::` and `::save-state::` do nothing except warn, as `::set-env::` and `::add-path::`. GitHub's documentation has only the files.
- Volumes are names, never directories of the machine, and last as long as the job.

## Logs

`bs.logs.Logs` is all that the rest of the server knows of them: `append`, `read`, `state`, `complete`, `remove`, and `hold` for somebody who reads piece by piece. The store of phase 6 can stand behind the same functions.

**For the engine**
- `complete(job, lines)` comes before the transaction that ends the job and writes `jobs.log_lines`. It fails with `Gap { want }` until all lines are there. Doing it twice does no harm.
- Only where a runner is removed the log is closed after the transaction, because nobody can add lines any more. If the server is killed in between, the look at deadlines a minute later closes it.
- For a job that was lost, `complete(job, None)` takes what is there and answers how many lines that is. Without any lines it makes an empty log, and the answer is 0.
- Whoever deletes a row of `jobs` or `runs`, or sets `log_gone_at`, does nothing about files. Triggers do.

**The file.** One for each job, only ever added to. It begins with 32 bytes that name the job and hold a random salt. Each batch has a head with the number of its first line, how many there are, its length, and a checksum over the salt, the head and the lines. A batch that a crash cut short is cut off when the file is next opened, and nobody was told that it is there. Damage before the last whole batch is never cut: the lines after it stay readable, and the text says which are missing.

**Room.** Lines are refused with 507 `disk-full` once less than 200 MB of the disk are free, as artifacts are, so that a job never takes the room of the repositories. What is being written to all logs at the same time counts together, and artifacts look again before each piece. The 200 MB are a margin and no exact line: pieces of artifacts and lines that are written in the same moment can take some MB of it. The runner keeps them and sends them again. The end of a log is written all the same.

**Text.** Lines are stored as they came. They leave the server only through `bs.logs.plain`, or `bs.logs.coloured` for the web interface: no control characters, no sequences for terminals except colours, no characters that change the order of the text. Those that show nothing, such as U+200B and U+FEFF, become U+FFFD, so that they cannot make two different texts look the same. U+200C, U+200D and variation selectors stay, because emoji and some scripts are written with them.

**For people**

| Address | What |
|---|---|
| `GET /api/v1/repos/{owner}/{repo}/actions/jobs/{job_id}/logs` | The log as text, with the time before each line. `from`, `tail`, `step`, `attempt` and `q` (`qi=true` takes A to Z for a to z) choose lines, `format=ndjson` gives an object for each. With `q`, `tail` counts what was found, looked for from the end backwards, and `before` is the line where that begins. Lines that are damaged are named in their place, counted from 1 as on the page, and `tail` does not count them. With `step` or `ndjson` they are left out. One search reads up to 64 MiB of the log and answers up to about 4 MiB. If that was not enough, `Link` has the address that goes on (`rel="next"`), and the text says it in a line of its own, first with `tail` and last without |
| `GET /api/blood-source/v1/repos/{owner}/{repo}/actions/jobs/{job_id}/lines` | Up to `limit` lines from the number `from` on, with `next` to go on from, and `is_complete`. An answer ends after about 1 MiB, so it can have fewer lines than `limit`. Without `q` and `step`, a number that is missing before `next` is a damaged line. With `q` only lines with that text come, up to 1,000, at once and also with `wait`, and an answer also ends once 50,000 lines or 64 MiB were looked through. It can be empty then, and `next` still goes on. The log of a job that was kept, when others of its run ran again, is that of the first time. With `wait=25` it answers when there is something new, or after so many seconds. `again_ms` says how long to wait before the next request |

A log whose time is over answers 410, for those who may read the repository.

**A right that ends.** A request with `wait` is looked at again about every second, and once more after its lines were read: the account, the session or token, the repository, and whether Actions are switched on. If whoever asks may not read the log any more, they get the answer of a new request, within about two seconds, and no line that was written afterwards. A password is checked at the beginning and at the end only, because that costs much. A download is decided when it begins, and ends where the log ended at that moment. Somebody who loses the right during it could have had all of that a moment before, and gets nothing that came later. It is the same for artifacts, which never change.

**Where Actions are switched off**, logs, lines and artifacts are like runs: for everybody, whatever their role or token, they answer as if they were not there. Nothing is deleted by that, and all of it is back when Actions are switched on again, unless its days are over. A runner can still bring the last lines of a job that was running, at its own addresses.

## Artifacts

They arrive with the protocol of `@actions/artifact`. We looked at its source (MIT) and copied nothing.

1. `CreateArtifact` makes a row and answers an address for sending. Only the job that made it can send, for 2 hours, and only while it runs.
2. Each block reserves its room in the database, in the limits of the repository and on the disk, before its first byte is written. So uploads side by side cannot pass a limit. A block is acknowledged once it is on the disk.
3. The list of blocks makes one file of them: joined, hashed, synced, renamed to its number, and then the row. This needs room for the artifact twice for a while.
4. `FinalizeArtifact` compares the size and the hash. From then on the artifact is there.
5. For [S3](CONFIGURATION.md#s3-storage-for-artifacts), the same transaction records the destination and a random object name and queues `artifact.store`. The job can finish immediately. The server sends the file, reads it back and checks the length and SHA-256 before removing its local copy. A failed transfer leaves the file available on disk while the task retries. A long outage can fill the disk.

Runners and readers always use the server. They never receive bucket credentials or links to the bucket. Uploads of a block or a whole file allow up to two minutes without progress after the server checks the upload address. The same size and retention limits apply to both stores.

- A name is there once for each attempt of a run. `overwrite` deletes first. One that was cut short makes room for the same job at once, and for other jobs when that job is over.
- A run sees the artifacts of its own attempts and no others. If two attempts have the same name, the newer one counts.
- Addresses for reading are for one artifact and 10 minutes. Every address has a secret of its own, stored as a hash. All of them end when the repository is made private, archived, deleted or transferred, or when its Actions are switched off.
- Blocks are joined in the lane for long requests, so pages are answered meanwhile.
- At a start the server deletes what a crash left of blocks that never arrived whole.
- The hash is computed again whenever an artifact is sent. If it is wrong, the last piece never leaves, so no client takes the file for whole.
- `GET …/actions/artifacts/{id}/zip` answers with the file itself, not with a redirect.
- What was not finished after a day goes, unless its job still runs.

**What the runner has to give to a job**

| Variable | Value |
|---|---|
| `ACTIONS_RUNTIME_TOKEN` | `<header>.<claims>.<bs_job_…>`, the first two as JSON in base64url without `=`: `{"alg":"none","typ":"JWT"}` and `{"scp":"Actions.Results:<run>:<job>"}`. The client takes it for a JWT and reads `scp`. The part for the signature is the token of the job. The server looks up its hash and nothing else, so claims that somebody changes do nothing |
| `ACTIONS_RESULTS_URL` | The address of the server, with a `/` at the end |
| `GITHUB_SERVER_URL` | Only for these two actions: `https://github.com`, or a name under `.localhost` |
| `GITHUB_RETENTION_DAYS` | The setting `actions.artifact_days`. The client shortens `retention-days` to it |
| `GITHUB_RUN_ID`, `GITHUB_REPOSITORY`, `GITHUB_WORKSPACE`, `RUNNER_TEMP` | As always. The client fails without some of them |

Mask the whole value of `ACTIONS_RUNTIME_TOKEN` and the token in it.

**For whoever sends lines:** 409 `log-gap` has the number that is wanted in `values.want`. If the runner has deleted those lines already, because an old backup was restored, it sends lines in their place that say so. 409 `log-complete` and 413 `log-full` do not go away by trying again; the job goes on without its log. 401 means that the job is over.

**Checked on 2026-12-28** with `tests/logs/actions.py`, which runs the real `dist` of `actions/upload-artifact` 7.0.2 and `actions/download-artifact` 8.0.2 with node: 30 MB in several blocks, one file without an archive, an empty one, `overwrite`, a name that is taken, download by name, by number, of all, and without unpacking.

## Known traps

| Trap | What we do |
|---|---|
| Expressions in `run:` put a title or a branch into a script | They are replaced before the shell sees them, as everywhere; that is how workflows are defined. Outside runs have no secrets to lose. The page of a workflow warns when it finds `${{ github.event.…title }}` and the like in a script |
| Workflow commands in the output | `::set-env::` and `::add-path::` do nothing. Results, outputs and environment go through files. `::stop-commands::` is honoured |
| `GITHUB_ENV` sets something dangerous | `NODE_OPTIONS`, `LD_*` and our own names are refused there |
| Names of artifacts and caches, paths in archives | Names are checked, never used as paths. Files are stored under numbers. Archives are unpacked inside the container |
| One branch poisons the cache of another | An entry belongs to the ref that wrote it. A job reads those of its own ref, of the base branch, and of the default branch, and writes only its own. Outside runs write for their merge request only |
| An action changes behind its tag | Ours are named by hash. The page of the run shows which commit was used |
| A stranger's log runs something in a browser or a terminal | Text only, colours are parsed, links are not made from it |
| Somebody guesses numbers of runs, jobs, artifacts | Every address begins with `repository_at`, and what is hidden answers as if it were not there |
| Private repositories in answers to runners | A runner learns of a repository only with a job from it. A runner of one repository or owner never sees the jobs of others |

## Data

- Runs, jobs, logs and artifacts are data. `<data>/logs/` and `<data>/artifacts/` are parts of the backup, after the database, and `backup verify` and `doctor` compare them with it.
- Logs and artifacts are deleted when their time is over: 90 days for artifacts unless the workflow says less, 365 for logs, and never while somebody downloads them. The rows stay.
- Caches are not data. They are on the machine of the runner, have a limit in size, and nobody loses more than time with them. They stay there and not on the server because they are large, and because the machine that needs them is the one that made them.

## Settings

Actions are **off** in a repository until its owner turns them on. A repository that already has workflows would otherwise start them all on the day of the upgrade, and its merge requests would wait for checks that no machine can run. The switch is in the settings of the repository. Switching off code has the same effect as switching off Actions and keeps the saved choice. Only future schedules run when both are on again.

### Artifact storage

Under **Settings → Actions**, a repository administrator can use the server default, keep artifacts on disk or enter a private S3 bucket. For example, on Backblaze B2 enter the [regional endpoint, region, bucket and both application keys](CONFIGURATION.md#s3-storage-for-artifacts). Only public HTTPS destinations are allowed here. The server encrypts the credentials and never sends them back to the page. Saving checks the settings. The first upload checks access to the bucket.

The choice applies as each upload finishes. Older artifacts stay at their original destinations. Keep their keys valid until deletion finishes. To rotate credentials, save both keys again for the same endpoint, region and bucket. For a bucket that still holds older artifacts, use **Keys for older artifacts** to replace its credentials without changing where new uploads go.

A transfer of ownership resets the choice to the server default. The new owner can still download and delete existing artifacts. Blood Source keeps the previous credentials solely for those objects. The new owner cannot see or replace those keys, even when choosing the same bucket for new uploads. The former owner still controls the old bucket.

`PUT /api/blood-source/v1/repos/{owner}/{repo}/actions/artifact-storage` takes `{"mode":"default"}`, `{"mode":"local"}` or `{"mode":"s3","endpoint":"https://s3.us-west-004.backblazeb2.com","region":"us-west-004","bucket":"my-private-builds","key_id":"…","secret":"…"}`. To update only the keys for a previous bucket, send its full settings with `"mode":"rotate"`. A successful change returns 204. An archived repository must be unarchived first.

## Built so far

- **`pkg/workflow`**: all of it.
- **`bs.actions`**: from an event to a finished run, with everything in "Runs, jobs and steps", "Who may start what" and "Taking turns". `Actions` is the service for people. `claim`, `wait_for_job`, `start`, `beat`, `report_steps` and `finish` are for the addresses of runners. Tested on a database in memory with a clock that the test moves, on real Git, and in `tests/runs` with a server that is killed at random.
- **Who jobs and runners are:** the account of jobs and their tokens (`bs.access`, `bs.identify`), `bs.values`, `bs.runners`, and in `bs.runs` the lists of runs and jobs for the API and the answer to `claim`.
- **The addresses** for people and clients (`bs.web.actions`) and for runners (`bs.web.runner`). The commands `admin runner`, `secret` and `variable`.
- `tests/actions/run.py` plays a machine against the real server, from a push to the last check with restarts between steps. It checks job tokens, secrets, registration and a stranger’s merge request.
- [Actions pages](WEB.md#actions) check permissions, including access to logs and approval of the proposed commit, in `server/src/web/actions_pages_tests.blood`.
- **`bs.logs` and `bs.artifacts`**, with their addresses, backup, `doctor` and expiry. `tests/logs/run.py` kills the server while lines and artifacts arrive, makes a backup in between, and fills the disk.
- **`bs.runner`** runs jobs in real containers against a local test server in `tests/runner/run.py`. Two owners use services with the same name. Each can reach its own service and name server only. Other cases cover masking, private actions, cancellation, a restart during two jobs and a slot held until cleanup succeeds.
- **Both together.** In `tests/actions_whole/run.py` a push takes the real server and runner through a matrix, outputs, secrets, a service, a local action, a reusable workflow and the last check. Checkout, artifacts and caches use pinned actions. The test compares acknowledged lines with the log and checks the rights of a stranger's merge request before and after approval.
- **`bs.runner.setup` and `bs.tailnet`** cover discovery, installation, the self-test, upgrade and removal in `tests/runner_setup/run.py`. Setup and removal are killed after the test server records each request, before the reply. The suite checks the machine's network boundaries, the directories systemd binds, cleanup after a job fills its disk and preservation of an administrator's file.
- **Not there yet:** the event `repository_dispatch`; `environment`; webhooks for runs and jobs; one archive with all logs of a run (`/actions/runs/{run_id}/logs` in Forgejo's API); `Range` for logs and artifacts.
