# Compatibility

Goal: fully compatible with the Gitea and Forgejo command lines, so that T3 Code works without an integration of its own.

Three clients define the target. Each gets a test run against a live Blood Source before a release calls itself compatible.

## 1. T3 Code

Read from the installed T3 Code, nightly 0.1.18 of 2026-12-26. Its minified code was searched for paths, so this list can lack some. A recording of real traffic has to complete it.

**Sign-in.** It runs `fj --host <url> whoami` (`fj` 0.6 or later), takes the token from fj's key file and then calls the server itself with `Authorization: token <token>`. Without fj it uses Gitea's `gt` 2.0 or later. A repository belongs to a login when the host of its remote matches, so any hostname works. SSH remotes with another hostname need an alias in fj, or `ssh_host` in gt.

**Requests**, all under `/api/v1`, `R` being `repos/{owner}/{repo}`:

| Area | Paths |
|---|---|
| Account | `user`, `user/repos`, `orgs/{org}/repos`, `users/search` |
| Repository | `R`, `R/branches/{branch}`, `R/contents/{path}`, `R/git/commits/{sha}`, `R/assignees`, `R/labels`, `orgs/{org}/labels` |
| Pull requests | `R/pulls` with `state`, `sort=recentupdate`, `limit`, `page`; `R/pulls/{n}`, `.diff`, `/commits`, `/merge`, `/update?style=`, `/requested_reviewers`, `/reviews`, `/reviews/{id}`, `/reviews/{id}/comments` |
| Issues | `R/issues`, `R/issues/{n}`, `/comments`, `/labels`, `/labels/{id}`, `/timeline`, `/reactions`, `R/issues/comments/{id}`, `/reactions`, `R/issue_config` |
| Checks | `R/statuses/{sha}?sort=recentupdate` |

**Details it relies on:**
- `Link` and `X-Total-Count` headers for paging
- Redirects stay on the same origin and under `/api/v1/`
- 401, 403, 404 and 429 are told apart; answers stay under 8 MiB
- `refs/pull/{n}/head` can be fetched with Git
- Web addresses as Forgejo has them: `/{owner}/{repo}/pulls/{n}`, `/issues/{n}`, `/commit/{sha}`, `/src/branch/...`

## 2. The command lines

- **`fj`** (Forgejo): 0.7.0 is installed here. Groups: `repo`, `issue`, `pr`, `milestone`, `wiki`, `actions` (tasks, variables, secrets, dispatch), `release`, `tag`, `user`, `org`, `auth`, `whoami`.
- **`gt`** (Gitea), and its predecessor `tea`.

Which paths each command calls is not established yet. "100%" means that every command does what it does against Forgejo, or that the exception is listed here.

## 3. Actions

Workflows are written as for GitHub Actions and behave as on Forgejo. Forgejo itself aims for ["familiarity instead of compatibility"](https://forgejo.org/docs/latest/user/actions/github-actions/) with GitHub, so where the two differ Forgejo decides. Differences it names:
- another default image, with little more than Node.js
- missing keys in the `github` context
- `permissions` and `continue-on-error` of a job are ignored
- OIDC tokens are enabled with `enable-openid-connect`

Workflows are looked up in `.forgejo/workflows`, and in `.github/workflows` if that does not exist.

**Decided on 2026-12-26:** Blood Source replaces Forgejo whole, its runner included. What has to match is what people use:
- A repository that moves over from Forgejo keeps its workflow files unchanged, and they do the same: triggers, `needs`, matrices, `if`, expressions, contexts, secrets, variables, services, caches, artifacts, reusable workflows, manual dispatch, schedules.
- Actions named with `uses:` run: JavaScript, Docker and composite ones.
- Logs, status checks on commits and pull requests, re-runs and cancelling work as they do there.
- The API and `fj actions` answer alike.

The protocol between server and runner is our own business, as long as the above holds.

**How to prove it:** a set of workflow files that runs on Forgejo and on Blood Source, comparing results, outputs and states. The list above is a starting point; Forgejo's reference has to be gone through point by point.

## Source code and licences

Blood Source is under the MIT licence. Forgejo is under [GPL v3 or later since v9.0](https://forgejo.org/2024-08-gpl/); code taken or translated from it would bring that licence along. So work from documentation, the API description and observed behaviour, and not from Forgejo's source. This goes for coding agents too, and belongs in their instructions. Check the licence of the runner and of every action before reusing any of it.
