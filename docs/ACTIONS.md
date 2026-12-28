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

- An event becomes a run for each workflow whose `on` fits. The run keeps the commit, the ref, the event, who caused it, and the text of the workflow. What happens to the branch later changes nothing.
- A thread follows `events`, as webhooks do. Its place moves in the transaction that writes the runs, so none is missed and none is there twice.
- A run has attempts. Running it again makes new rows of jobs and keeps the old ones with their logs.
- **States of a job:** `blocked` (its `needs` are not done, or the run waits for approval), `waiting` (a runner may take it), `running`, `done`. A job that is done has a result: `success`, `failure`, `cancelled` or `skipped`. The state of a run follows from its jobs.
- **Checks:** each job reports a status to the commit with the context `<workflow> / <job> (<event>)`, so that protected branches and merge requests work with them. The server writes it itself, in the transaction that changes the job.
- **`concurrency`** is honoured for workflows and jobs. Groups belong to one repository.
- **Schedules** are read from the default branch whenever it changes. UTC unless a zone is named (`timezone:` beside `cron:`). A time that is skipped in spring moves forward to the first that exists, and one that comes twice in autumn runs once. A schedule that was missed runs once. After 60 days without any change in the repository its schedules pause, and the page says so.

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

**Approval.** A run that somebody without write access caused waits until somebody with write access approves it, before any runner hears of it. That goes for `pull_request` from forks and for all other events, also those whose workflow comes from the base branch. One can approve this run, or trust the person in this repository from now on. A new push to the merge request is a new run and asks again. Every change of what a run does (the commit, the workflow) needs its own approval: approving names the commit that was shown.

**A changed workflow gets no more rights.** What a run may have is decided from where its event came from, before the workflow is read. `permissions:` can only take away.

**Jobs cannot start endless runs.** What a job does with its token makes no new runs, except `workflow_dispatch`, and that at most 8 deep. A run knows which one caused it.

## The token of a job

`bs_job_` and 43 characters, made when a runner gets the job, stored as a hash.

- It is for **one repository**. Everywhere else its holder is a stranger, who may read what is public.
- It acts as the account `actions`, which nobody can sign in as.
- Inside: read and write the code, issues, merge requests and statuses of the repository. Never its settings, secrets, webhooks, protected branches or people, never the site. It follows the rules of protected branches as somebody with write access who is not listed. Outside: read only. `permissions:` narrows both.
- It cannot approve a merge request, approve a run, or change the checks that the server itself writes.
- It dies when the job is done, cancelled or lost. Every use looks at the state of the job.
- Addresses for artifacts take it too, and only for its own run.

## Secrets and variables

- Of a person or organisation, and of a repository. The one of the repository wins. Names as Forgejo has them: letters, digits and `_`, not beginning with a digit, `GITHUB_`, `GITEA_`, `FORGEJO_` or `BLOOD_`.
- Encrypted with `bs.secrets.Vault`. Nobody can read them again, neither in the interface nor through the API.
- A runner gets only those that the run may have, with the job, and keeps them in memory. They are never in a file that outlives the job, never in the arguments of a process.
- **Masking:** each value, each line of one that has several, and its usual encodings (base64 at three offsets, URL, JSON) are replaced by `***` in the runner before a line leaves it, and what `::add-mask::` names. Whoever writes the workflow can still get a secret out. Masking is against accidents.
- Values shorter than 3 characters are not masked, and saving one warns about it.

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
| Runs that are not done | 500 for a repository. More are refused and noted |
| Outputs of a job | 1 MiB |
| Lines of a log | 65,536 bytes each, the rest is cut; 256 MiB for a job |
| Artifacts | 2 GiB each in at most 1,000 blocks, 100 for a run, and 10 GiB for a repository unless the settings say otherwise. 200 MB of the disk stay free |
| People who follow a log at the same time | 6 with a place to wait. Others are told to ask again after 3 seconds |
| Time of a job | 6 hours unless `timeout-minutes` says less, or the settings of the runner |

**Taking turns.** Of the jobs that a runner could take, it gets the oldest of the owner with the fewest running jobs. So one busy repository does not keep the others waiting.

## Between runner and server

The runner calls the server, over HTTPS, at `/api/blood-source/v1/runner/`. It needs no open port. JSON, with the secret of the runner (`bs_run_…`) or of a job (`bs_job_…`) as `Authorization: Bearer`.

| Request | With | What |
|---|---|---|
| `POST join` | nothing, or a code | A machine asks to become a runner: name, system, processor, labels, version, and the hash of a secret that it made itself. With a valid code it is approved at once, otherwise it waits for an administrator |
| `GET self` | runner | `waiting`, `approved`, `refused`, and its settings |
| `POST claim` | runner | `{"claim": "<uuid>", "free": 2, "wait": 50}`. A job, see [the answer to claim](#the-answer-to-claim), or 204, with `Retry-After` if it wants to be left alone. Waits up to `wait` seconds |
| `POST jobs/{id}/start` | job | The machine begins now. Answers 409 if the job is over |
| `POST jobs/{id}/lines` | job | `{"first": 120, "lines": [[time, step, "text"]]}`. Answers `{"next": 140, "cancel": false}` once it is on the disk |
| `POST jobs/{id}/steps` | job | `{"steps": […], "annotations": […]}`: the state of its steps, each whole, so that it can be sent twice. Answers `{"cancel": false}` |
| `POST jobs/{id}/beat` | job | Still there. Answers `{"cancel": false}` |
| `POST jobs/{id}/finish` | job | Result, outputs, steps, and how many lines there are |

Every "no" has a `code` in its JSON, as everywhere in our API. The runner takes 400, 401, 403, 404, 409, 410, 413 and 422 for an answer only with it. Without one, something on the way answered in the server's place, and the runner tries again: a proxy whose server is being updated must not end a job.

**A step** is `{"number": 1, "name": "Run make", "state": "running", "result": null, "started_at": 1767000000000, "finished_at": null, "first_line": 12, "lines": 40}`. States are `waiting`, `running` and `done`, results `success`, `failure`, `cancelled` and `skipped`. Number 0 is "Set up job". The last one is "Complete job", and in front of it come the ends of actions that have some, which are known only during the job. **An annotation** is `{"step": 1, "level": "error", "title": "", "message": "…", "path": "src/a.c", "line": 7}`, at most 100 for a job.

**The body of `finish`** is `{"result": "failure", "reason": "too-long", "summary": "…", "lines": 1200, "outputs": {"name": "text"}, "steps": […], "annotations": […]}`. `reason` is empty, `too-long`, `lost`, or a sentence. `summary` is what the steps wrote to `GITHUB_STEP_SUMMARY`, at most 1 MiB.

**No job runs twice.**
- `claim` carries a number that the runner made and wrote to its disk before it asked. If the answer is lost, it asks again with the same number and gets the same job.
- The server gives a job to one runner, once. If that one is lost, the job has failed, and says so. It is not given to another, because nobody can know what it did already. Only people run it again.
- The runner writes down that it begins before it does. If it finds a job at its start that it had begun and that is not running any more, it reports it as failed.

**No line is lost.**
- Lines are counted from 0. The runner writes them to its own disk first, and deletes them once the server has answered.
- The server stores a batch, syncs, and answers with the number it expects next. What it has already is not stored again; a gap answers 409 with the number it wants.
- `finish` is refused until all lines are there.

### The answer to claim

```json
{
  "id": 12, "token": "bs_job_…", "name": "build (linux)", "key": "build", "labels": ["ubuntu-latest"], "timeout_ms": 21600000,
  "body": {"container": "node:24", "services": {}, "env": {}, "steps": [{"run": "make ${{ matrix.target }}"}]},
  "env": {"COLOUR": "green"}, "defaults": {"shell": "", "directory": ""}, "outputs": {"version": "${{ steps.v.outputs.version }}"},
  "github": {"repository": "erin/orchard", "sha": "…", "ref": "refs/heads/main", "run_id": "7", "server_url": "https://git.example.com", "event": {}},
  "vars": {}, "inputs": {}, "needs": {}, "matrix": {"target": "linux"}, "strategy": {}, "secrets": {"KEY": "…"},
  "cache": {"repository": "3", "write": "refs/heads/main", "read": ["refs/heads/main"]}, "results_url": ""
}
```

- `body` is the job as it is written, with its expressions, for `workflow.read_steps`. `env` and `defaults` are those of the workflow around it.
- `github` has everything of that context that does not depend on a step. From it come `GITHUB_…`, `FORGEJO_…` and `GITEA_…`. `event` becomes `event.json`. The runner adds `token`, `workspace`, `event_path`, `job_status` and what belongs to an action.
- `run_id` is the number that the token for artifacts names. `retention_days` is the setting `actions.artifact_days`.
- `cache` says what the job may read, the most important first, and for which ref it writes. Without it the job has no caches.
- `results_url` is only for a server that containers reach under another address than the runner does.
- Text that is missing is empty, and a context that is missing or `null` gives nothing in expressions.

**The server is away.** A job goes on, and the runner keeps its lines. The time in which the server heard nothing counts from its start, so a restart never makes jobs lost. After 10 minutes without a sign, a job is lost. If the runner comes back later, it hears that and ends it.

**Waiting costs little.** `claim`, and people who watch a log, wait in a lane of their own with few places. One runner has one place. Without a place the answer comes at once, with the time after which to ask again.

## The runner's machine

The first one holds somebody's work, keys and passwordless `sudo`. So:

- **An account of its own**, `blood-source-runner`, without a password, a shell or groups, with its own range of subordinate ids. It is in no `sudoers`. The home directories of others are not visible to its service (`ProtectHome`, and a file system that shows only what is needed).
- **Rootless Podman** of that account, with its own storage. The sockets of Docker and Podman of others are out of reach. Containers never run privileged unless an administrator says so for that runner, and workflows cannot ask for host paths, devices, the host's network, or more rights through `options:`.
- **Limits by the kernel:** memory, processors and processes for the whole service through its control group, and for each job. A file system of its own with a fixed size, so that no job can fill the disk of the machine.
- **The network:** jobs reach the internet and their own services. A rule for the ids of that account refuses the machine itself, private networks (IPv4 and IPv6), link-local addresses and the tailnet, except the address of the server. The runner tries this at its start and takes no jobs if a private address answers.
- **One command** sets all this up, says beforehand what it will do, and has a counterpart that removes it.
- **After each job** its containers, volumes, networks and directory go, also after a crash. Images stay until the space is needed.
- **The secret of the runner** is in a file that jobs cannot reach. It can take jobs, and nothing else: it reads no repository.

What stays: somebody who breaks out of the container, through a hole in the kernel, is that account: without files, keys or rights of others, but on the machine. A machine for strangers' code should be a virtual one. The documentation for administrators says so.

## Inside a job

`blood-source runner run` is a service that asks for jobs. Each job is a process of its own, `blood-source runner job`, which talks to the server itself with the token of the job. So the service can restart, or be upgraded, while jobs go on. [RUNNERS.md](RUNNERS.md) is for whoever sets one up.

- **What a process knows of another** is on the disk. The process of a job holds a lock on its directory as long as it lives. A directory with `job.json` was begun; if nobody holds the lock, the service starts a process that only reports the end. The description of the job, with its secrets, goes through a pipe and is never written down.
- **The container** is the image that the runner has for the label of `runs-on`, or the one of `container:`. Each step is a `podman exec` of a small program of ours in the container (`helper.c`), which gets the arguments, the environment and the script through its input. So nothing of a step stands in an argument on the machine, where other accounts could read it. If the name of an image or an option has a secret in it, the job is refused for the same reason. Podman itself has a clean environment.
- **Where things are:** the workspace is `/workspace/<owner>/<name>`, everything of the runner is below `/blood-source`. The files for `GITHUB_ENV` and the others are new for each step. They are read without following links, 1 MiB each, and only if they are plain files.
- **Limits hold or nothing runs.** Podman says nothing if it cannot set a limit. So the runner looks at the control group of each job's container, and refuses the job if the limits are not there.
- **Services** are containers in a network that belongs to this job. The job reaches them by name, and on its own `localhost` at the port that `ports:` names. No port of the machine is opened. The environment of a service goes through secrets of Podman, not through arguments. Those stay until the job is cleaned up.
- **Images** that a workflow names are always asked for at the registry, with the workflow's credentials or none, also if they are here already: the copy could come from somebody else's private registry. Images for labels belong to the administrator. They are asked for every 12 hours, and an older copy is better than none.
- **`uses:`** fetches an action with Git into a store that has each repository once. A job gets the files of one commit written out for itself, so no job can change what another one uses, and Git checks them against the commit each time. Git runs without configuration, hooks, submodules and filters. `owner/name@ref` comes from `actions.default_url`, `https://github.com` unless the settings say otherwise, because that is where nearly all of them are; Forgejo takes `https://data.forgejo.org`. A whole address works as well, and so does `./path` in the workspace. The token of the job is only sent to our own server.
- **JavaScript actions** run with the Node.js of the image. If it has none that is new enough, that of the usual image is mounted beside it.
- **Docker actions** are built or fetched and run in the network of the job. A Dockerfile cannot take an image from the disk of the machine (`dir:`, `oci-archive:` and so on).
- **Cancelling** sends SIGINT, SIGTERM after 7.5 seconds, and SIGKILL after 2.5 more, to everything that the step started. Steps with `always()` or `cancelled()` then have 5 minutes.
- **Artifacts** go from the container to the server, with the protocol that `actions/upload-artifact` 4 and later and `actions/download-artifact` speak (`ACTIONS_RESULTS_URL`). These actions refuse to work when `GITHUB_SERVER_URL` is neither github.com nor a name under `.localhost`. That is in their own source (MIT, `isGhes`), looked at on 2026-12-28 in versions 7.0.2 and 8.0.2. So the runner gives exactly these two actions another value there, and unchanged workflows work.
- **Caches** are answered by the machine of the runner (`ACTIONS_CACHE_URL`, the first version of that protocol, which `actions/cache` 6.1.0 uses with every server that is not GitHub). A process for each job listens on a socket on the disk, and our program in the container passes a port of the container on to it. So no port of the machine is open to jobs. The address has a secret of the job in it. An entry is there when all of it is there, or not at all.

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
- For a job that was lost, `complete(job, None)` takes what is there and answers how many lines that is. Without any lines it makes an empty log, and the answer is 0.
- Whoever deletes a row of `jobs` or `runs`, or sets `log_gone_at`, does nothing about files. Triggers do.

**The file.** One for each job, only ever added to. It begins with 32 bytes that name the job and hold a random salt. Each batch has a head with the number of its first line, how many there are, its length, and a checksum over the salt, the head and the lines. A batch that a crash cut short is cut off when the file is next opened, and nobody was told that it is there. Damage before the last whole batch is never cut: the lines after it stay readable, and the text says which are missing.

**Text.** Lines are stored as they came. They leave the server only through `bs.logs.plain`, or `bs.logs.coloured` for the web interface: no control characters, no sequences for terminals except colours, no characters that change the order of the text.

**For people**

| Address | What |
|---|---|
| `GET /api/v1/repos/{owner}/{repo}/actions/jobs/{job_id}/logs` | The log as text, with the time before each line. `from`, `tail`, `step`, `attempt` and `q` (with `qi=true` for any case) choose lines, `format=ndjson` gives an object for each |
| `GET /api/blood-source/v1/repos/{owner}/{repo}/actions/jobs/{job_id}/lines` | Up to `limit` lines from the number `from` on, with `next` to go on from, and `is_complete`. With `wait=25` it answers when there is something new, or after so many seconds. `again_ms` says how long to wait before the next request |

A log whose time is over answers 410, for those who may read the repository.

## Artifacts

They arrive with the protocol of `@actions/artifact`. We looked at its source (MIT) and copied nothing.

1. `CreateArtifact` makes a row and answers an address for sending. Only the job that made it can send, for 2 hours, and only while it runs.
2. Each block reserves its room in the database, in the limits of the repository and on the disk, before its first byte is written. So uploads side by side cannot pass a limit. A block is acknowledged once it is on the disk.
3. The list of blocks makes one file of them: joined, hashed, synced, renamed to its number, and then the row. This needs room for the artifact twice for a while.
4. `FinalizeArtifact` compares the size and the hash. From then on the artifact is there.

- A name is there once for each attempt of a run. `overwrite` deletes first. One that was cut short makes room for the same job at once, and for other jobs when that job is over.
- A run sees the artifacts of its own attempts and no others. If two attempts have the same name, the newer one counts.
- Addresses for reading are for one artifact and 10 minutes. Every address has a secret of its own, stored as a hash.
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

Actions are **off** in a repository until its owner turns them on. A repository that already has workflows would otherwise start them all on the day of the upgrade, and its merge requests would wait for checks that no machine can run. The page of the repository says that there are workflows and offers the switch.

## Built so far

- **`bs.logs` and `bs.artifacts`**, with their addresses, backup, `doctor` and expiry. `tests/logs/run.py` kills the server while lines and artifacts arrive, makes a backup in between, and fills the disk. Until `bs.identify` knows the token of a job, `bs.web.job_of` looks it up.
- **`bs.runner`**: `runner run` and the processes of jobs, with caches. `tests/runner/run.py` runs jobs in real containers against a server in Python that speaks this protocol, kills each process, cuts connections, and uses the real `actions/checkout` 7.0.1, `actions/cache` 6.1.0, `actions/upload-artifact` 7.0.2 and `actions/download-artifact` 8.0.2. For artifacts and lines it puts the real server behind that one. It was run with Podman 6.2.1, and with 4.9.3 of Ubuntu 24.04 in a container.
- The runner has no command yet for joining a server and setting up its account, and no rule yet that keeps jobs away from the machine and private networks. Until then it is not for strangers' code.
- Not there: one archive with all logs of a run (`/actions/runs/{run_id}/logs` in Forgejo's API), and `Range` for logs and artifacts.
