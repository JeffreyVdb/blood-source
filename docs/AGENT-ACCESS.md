# Agents as users

Decided on 2026-12-26: agents interface with Blood Source very easily, and search all repositories the way Zoekt does. [One request for each question](#one-request-for-each-question) and [the command line](#on-the-command-line) are built. The rest of this file is a proposal.

## Principles

1. **One interface.** Agents use the same Forgejo-compatible API and command lines as everybody (see [COMPATIBILITY.md](COMPATIBILITY.md)). Whatever is added for them is an addition, never a fork.
2. **An agent is somebody.** It has an account of its own that belongs to a person. Commits, comments and reviews show who acted and for whom.
3. **Small keys.** A token names repositories, rights and an end date. Reading, pushing to branches, opening pull requests, merging and reading secrets are separate rights.
4. **Answers that fit a context window.** Limits, paging and line ranges everywhere, and a plain statement when something was cut off.
5. **Errors that say what to do next.**

## One request for each question

Addresses under `/api/blood-source/v1`. `server/src/web/work.blood` answers them, tested in `tests/agents/run.py`. The one about runs is in `runs.blood` beside it, tested in `actions_pages_tests.blood`.

| Address | What is in it |
|---|---|
| `GET repos/{owner}/{repo}/issues/{index}/brief` | An issue with its comments, what refers to it, and what is open: tasks in the text, merge requests, and in `waits_for` what has to be closed first |
| `GET repos/{owner}/{repo}/pulls/{index}/brief` | A merge request with its checks, reviews, open conversations with the lines of code they are about, files, and in `merge` whether it can be merged, with a sentence for each reason why not, and the files in conflict. `head.paused` has `code` and `message` if it does not follow its branch at the moment, and is null otherwise |
| `GET repos/{owner}/{repo}/actions/runs/{number}/brief` | A run with its jobs, why each one waits and what to do about it, annotations, and for up to 5 jobs that failed the step and the last 50 lines of its log |
| `GET waiting` | What waits for whoever asks: `assigned`, `review_asked`, `changes_asked`, `checks_failed`, each with its `total` |

- **Limits:** a text has at most 8000 bytes, a comment 2000, and a conversation 8 lines of code. There are at most 20 conversations and 20 reviews, and 50 checks, files, tasks and references. `full=true` gives the texts whole.
- **Paging:** `page` and `limit` are for the comments (20, at most 50) and for each group of `waiting` (10, at most 50).
- **`cut`** has a sentence for everything that was left out. If it is empty, the answer is complete.
- **Rights** are those of the services behind it. What somebody may not see is not there, neither as a title nor in a count, and a hidden repository answers like one that does not exist. Whoever may not merge learns that and not what the rules are.

**A picture** comes with one request, too: `GET /api/v1/repos/{owner}/{repo}/media/{path}?preview=640` is a small copy of it, without a clone, also of a file in Git LFS. [LARGE-FILES.md](LARGE-FILES.md#small-pictures) says which there are. The brief of an issue or a merge request lists the files at each text (`files`), with size, kind and address.

### Actions

What a person can do in the pages of Actions has an address too. Those of Forgejo's API are in [COMPATIBILITY.md](COMPATIBILITY.md#what-fj-070-calls-for-actions). These are ours, below `/api/blood-source/v1/repos/{owner}/{repo}/actions`. `{number}` is the number of the run in its address in the interface, and `{place}` that of the job.

| Request | For |
|---|---|
| `GET workflows` | All workflows, whether they are on, and their schedules |
| `GET workflows/{workflow}/form?ref=` | What somebody has to say to start one by hand |
| `GET runs/{number}/jobs/{place}` | One job of the last attempt, as in `brief`. That names at most 100 jobs, those first that failed, and says how many of which state it leaves out. A run can have 512 |
| `POST runs/{number}/approve` with `commit`, `trust` | Letting a run begin that somebody without write access caused. `commit` is the one that was looked at. If the merge request is at another by now, also because of a push a moment ago, or is closed, it is 409 and nothing runs. A run of a merge request from a fork gets no secrets. One whose workflow comes from the repository itself, such as for `pull_request_target`, `issues` or `issue_comment`, gets them and may write: look whether it runs code from outside, or puts text from outside into a script. `trust: true` also lets later runs of this person in this repository begin without approval, with those that change workflows or get secrets. A merge request from a fork still waits if its author or last pusher may not write and is not trusted. `DELETE trusted/{username}` takes that back |
| `POST approvals` with `runs`, `trust` | The same for up to 100 runs together, as `{"runs": [{"number": 34, "commit": "…"}], "trust": false}`. All of them begin, or none if one cannot be approved, and then nobody is trusted either. `trust` is for whoever caused the first one |
| `POST runs/{number}/jobs/{place}/cancel` | Cancelling one job |
| `GET trusted`, `PUT` and `DELETE trusted/{username}` | Whose runs need no approval, although they may not write |

The log of a job can be searched without loading it: `GET /api/v1/repos/{owner}/{repo}/actions/jobs/{job_id}/logs?q=error&qi=true&tail=50`. With `q`, `tail` counts the lines that were found: these are the last 50 with that text. Without `q` they are the last 50 of the log. `qi` takes A to Z for a to z. One request reads up to 64 MiB of the log. If there is more, the first line (without `tail` the last one) says which lines were not searched and how to go on, and `Link` has the address. `run log --search` goes on by itself.

## On the command line

`blood-source` is also the client. `issue list`, `show`, `open`, `comment`, `close`, `reopen`, and `mr list`, `show`, `open`, `comment`, `review`, `merge`, `checks`, `diff`, `release list`, `show`, `create`, `edit`, `publish`, `upload`, `download`, `delete` and `undelete`, `file upload` and `get`, `waiting`, `run list`, `show`, `log`, `start`, `again`, `cancel`, `approve`, `delete`, `workflow list`, `on`, `off`, `secret list`, `set`, `delete` and `variable list`, `get`, `set`, `delete` talk to a server over HTTP. They print short text, or with `--json` what the server answered.

```sh
export BLOOD_SOURCE_URL=https://git.example.com BLOOD_SOURCE_TOKEN_FILE=~/.config/blood-source/token
blood-source waiting
blood-source mr show 12
blood-source mr comment 12 --at src/main.c:40 --body "Why twice?"
blood-source mr merge 12 --when-ready
blood-source run show 34
blood-source issue comment 7 --body "This is how it looks" --attach shot.png
blood-source file get docs/plan.png --preview 640
blood-source release create v1.2.0 --body-file notes.md --file build/tool.tar.gz
```

- **The token** comes from `BLOOD_SOURCE_TOKEN`, a file or standard input. It is never an argument, because everybody on the machine can read those.
- **The server** is always named, with `--server` or `BLOOD_SOURCE_URL`, and never guessed from the remote of a clone. Otherwise a foreign clone could make you send your token to its server.
- **The repository** comes from `--repo`, `BLOOD_SOURCE_REPOSITORY`, or a remote of the current directory that is on that server.
- **Files.** `--attach FILE` puts a file below any text that a command writes, so a screenshot needs no commit. `file upload` only prints the Markdown for it. `issue show` and `mr show` name the files at each text with size and kind, and `file get` gets one by its address, or a path of the repository, also of a file in Git LFS. `--preview` gets a small copy of a picture. Without `--to`, nothing that is there is overwritten. A file is in memory as a whole, so 256 MiB is the most.
- **Releases.** `release create TAG --file FILE` makes a draft, uploads the files and then publishes, so nobody sees a release without its files. Before publishing, it checks that only its uploads changed the version and that the draft has exactly those files. If something fails on the way, the command asks the server how far the release came, and says that and how to go on. It compares the name, the size and the SHA-256 of each file, and names those that are missing, are other files, or cannot be confirmed. If the server does not answer, it says that it is not known. `create`, `edit` and `publish` change only the version that they read: if somebody else changed the release meanwhile, nothing is published or replaced, and the command ends with 6. `release download` takes the latest release if no tag is named. `release list --deleted` shows what can come back for 30 days, and `release undelete TAG` takes the last one of that tag, or with `--id` another one. Each file is held in memory, up to 256 MiB.
- **The value of a secret or variable** comes from standard input or `--file`, and is no argument either. `--org NAME` and `--mine` name another place than a repository.
- **Exit codes** say what happened: see [CONFIGURATION.md](CONFIGURATION.md#exit-codes). Every error says what to do next.
- **Text from others** cannot drive the terminal: control characters are replaced.

The program uses our own HTTPS client in `pkg/copenssl`, which signing in with a provider already had. It learned plain HTTP and the other methods for this, instead of a second client.

### Rerunning failed checks

With the server and token set as above, start with the merge request. If a failed check links to `/ada/tide/actions/runs/34/jobs/0`, the run is 34 and the job is 0.

```sh
blood-source mr checks 12
blood-source run show 34
blood-source run log 34 0 --tail 50
blood-source run again 34 --failed
blood-source run show 34
```

`mr checks` exits with 3 when a check failed. With `--json`, read the links in `items[].url`. Several failures can come from one run. Check its commit and wait for it to finish before asking once per run. The new attempt runs the failed and cancelled jobs and those that depend on them, on the same commit. Other jobs keep their results. To pick one job and its dependants, use `--job 0` instead of `--failed`. Reruns require write access to Actions. A workflow job token cannot request one.

To confirm that the request went through, compare `attempt` in `run show 34 --json` before and after. The run number stays the same. The compatible API and `gt run rerun ID --failed` take the `id` from that answer, which can differ from 34.

## Code search

The query language is [Zoekt's](https://github.com/sourcegraph/zoekt/blob/main/doc/query_syntax.md), which agents and people may know already: regular expressions, `repo:`, `file:`, `lang:`, `branch:`, `sym:`, `case:`, `or`, and `-` to exclude.

**Decided on 2026-12-28:** the search is written in Blood and comes with Blood Source, on top of [a rewrite of Zoekt](#the-rewrite-of-zoekt). Zoekt itself does not run beside it.

| | Built in | Zoekt as a second program |
|---|---|---|
| Install | One binary, nothing to set up | Another service to run, in Go |
| Rights | Checked inside the search | Must be passed on or filtered afterwards, which leaks counts and breaks limits |
| Freshness | Updated by the push itself | Needs a sync |
| Work | More, but the rewrite has done much of it | Little |

Zoekt is under Apache 2.0. Its design and code may be used, with its notice kept. That differs from Forgejo.

What to expect from trigram indexes, by [Zoekt's own figures](https://github.com/sourcegraph/zoekt/blob/main/doc/faq.md): an index of 3.5 times the size of the code, and memory of 1.2 times. That is much for a small server. So index default branches first, more on request, and measure early.

**Must hold:**
- Nobody finds, counts or guesses at code they may not read.
- A pushed commit is found within seconds.
- Results have repository, branch, commit, path, line numbers and a few lines around, so that no second request is needed to understand a hit.
- Queries have a time limit, and say when they hit it.

### The rewrite of Zoekt

It was written in Blood in December 2026, outside of this repository, from the code of Zoekt. It reads and writes the index files of Zoekt, has its query language, indexes Git repositories and answers its JSON API for searching and listing. Its author compared it with Zoekt on five code bases and found the same files and matches, and measured it faster in most cases. **Nothing of that has been measured or checked here yet**, so nothing of it is claimed anywhere else.

Before any of it comes into this repository:
- **Licences.** Zoekt is under Apache 2.0. Its licence, its notice and the commit it was made from come along. Some tables were generated from go-enry and from Go's Unicode tables, and the parser of regular expressions follows the one of Go. Each keeps its licence, author and address, see [the rules](PLAN.md#other-peoples-work).

Before anybody can use it:
- **Rights inside the search.** Repositories need ids in the index, and every search is limited to those that the person or token may read. Tests show that neither results nor counts, addresses, times or errors tell of any other.
- **Found within seconds.** It indexes a changed repository as a whole. Measure that with large ones, and index only what changed if it takes too long.
- **arm64.** Its C code uses instructions that only newer x86-64 processors have, without asking whether they are there. It has to build and run on arm64 and on older x86-64 too.
- **A process of its own.** A failed bounds check ends the process, and an index or a query may cause one. So it does not run inside the server that takes pushes, and that server goes on without it.
- **Limits** for time, memory and processors of each search and of indexing.
- **Damaged files, kills and a full disk.** An index can always be built again from Git. A damaged one is noticed, thrown away and built anew, and never answers wrongly.
- **`sym:`** finds nothing until the indexer looks for symbols itself.

## Ways in

- **HTTP:** `/api/v1` for everything Forgejo has, with search added beside it as JSON.
- **MCP:** a server built into Blood Source, with few tools: search code, read a file or range, list and read issues and pull requests, comment, open a pull request, read a failed run. Same tokens, same rights.
- **Git** over SSH and HTTPS, as ever.
- **CI for agents:** a failed run is available as its failing step with the end of its log, not only as the whole log.

## Open

- Whether search answers Zoekt's own JSON API to others too, so that existing Zoekt clients work. The rewrite has it, but without signing in or rights.
- Search by meaning (embeddings). Not needed for a start.
- Whether the forge itself ever calls a model. Nothing here needs one.

## Following

[Notifications](WEB.md#following) need `read:notification`, or `write:notification` for marking. Include `read:repository` and, for issues and merge requests, `read:issue`. Limited tokens get only the named repositories in the inbox. Stars and repository watches use the repository scope, conversation subscriptions the issue scope. Changing a choice needs the write scope and a named repository for a limited token. An agent has its own inbox. The owner gets no copy.
