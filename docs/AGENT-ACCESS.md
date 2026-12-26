# Agents as users

Decided on 2026-12-26: agents interface with Blood Source very easily, and search all repositories the way Zoekt does. The rest of this file is a proposal for how.

## Principles

1. **One interface.** Agents use the same Forgejo-compatible API and command lines as everybody (see [COMPATIBILITY.md](COMPATIBILITY.md)). Whatever is added for them is an addition, never a fork.
2. **An agent is somebody.** It has an account of its own that belongs to a person. Commits, comments and reviews show who acted and for whom.
3. **Small keys.** A token names repositories, rights and an end date. Reading, pushing to branches, opening pull requests, merging and reading secrets are separate rights.
4. **Answers that fit a context window.** Limits, paging and line ranges everywhere, and a plain statement when something was cut off.
5. **Errors that say what to do next.**

## Code search

The query language is [Zoekt's](https://github.com/sourcegraph/zoekt/blob/main/doc/query_syntax.md), which agents and people may know already: regular expressions, `repo:`, `file:`, `lang:`, `branch:`, `sym:`, `case:`, `or`, and `-` to exclude.

**Recommendation:** build the index into the server, in Blood, and do not run Zoekt beside it.

| | Built in | Zoekt as a second program |
|---|---|---|
| Install | One binary, nothing to set up | Another service to run, in Go |
| Rights | Checked inside the search | Must be passed on or filtered afterwards, which leaks counts and breaks limits |
| Freshness | Updated by the push itself | Needs a sync |
| Work | Much more | Little |

Zoekt is under Apache 2.0. Its design and code may be used, with its notice kept. That differs from Forgejo.

What to expect from trigram indexes, by [Zoekt's own figures](https://github.com/sourcegraph/zoekt/blob/main/doc/faq.md): an index of 3.5 times the size of the code, and memory of 1.2 times. That is much for a small server. So index default branches first, more on request, and measure early.

**Must hold:**
- Nobody finds, counts or guesses at code they may not read.
- A pushed commit is found within seconds.
- Results have repository, branch, commit, path, line numbers and a few lines around, so that no second request is needed to understand a hit.
- Queries have a time limit, and say when they hit it.

## Ways in

- **HTTP:** `/api/v1` for everything Forgejo has, with search added beside it as JSON.
- **MCP:** a server built into Blood Source, with few tools: search code, read a file or range, list and read issues and pull requests, comment, open a pull request, read a failed run. Same tokens, same rights.
- **Git** over SSH and HTTPS, as ever.
- **CI for agents:** a failed run is available as its failing step with the end of its log, not only as the whole log.

## Open

- Whether search has to answer Zoekt's own JSON API too, so that existing Zoekt clients work.
- Search by meaning (embeddings). Not needed for a start.
- Whether the forge itself ever calls a model. Nothing here needs one.
