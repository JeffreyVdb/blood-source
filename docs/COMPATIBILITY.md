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

Which paths the other groups call is not established yet; for `auth`, `whoami`, `user` and `org` see below. "100%" means that every command does what it does against Forgejo, or that the exception is listed here.

### What fj 0.7.0 calls for accounts

Seen in the log of a running server on 2026-12-27. `tests/accounts/run.py` runs most of these commands against the real binary.

| Command | Requests under `/api/v1` |
|---|---|
| `auth add-token` | `GET repos/search?limit=1`. It keeps the token whatever the answer is, 404 included |
| `whoami`, `user view` | `GET user` |
| `user view NAME`, `user search` | `GET users/{name}`, `GET users/search` |
| `user orgs [NAME]` | `GET user/orgs`, `GET users/{name}/orgs` |
| `user edit bio`, `name`, `location`, `website` | `PATCH user/settings` |
| `user edit email` | `POST user/emails`, `DELETE user/emails` with a body, `PATCH user/settings` for the visibility |
| `user key list`, `view`, `upload`, `delete` | `GET user/keys`, `GET user/keys/{id}`, `POST user/keys`, `DELETE user/keys/{id}` |
| `org list`, `org list --only-member-of` | `GET orgs`, `GET user/orgs` |
| `org create`, `org edit` | `POST orgs`, `PATCH orgs/{org}` |
| `org view` | `GET orgs/{org}`, its `members` and its `teams` |
| `org members` | `GET user`, `GET orgs/{org}/members/{me}`, `GET orgs/{org}/members` |
| `org visibility` | `GET user`, `GET orgs/{org}/members/{me}`, then `GET`, `PUT` or `DELETE orgs/{org}/public_members/{me}` |
| `org team list`, `view` | `GET orgs/{org}/teams` |
| `org team member list`, `add`, `rm` | `GET orgs/{org}/teams`, then `GET teams/{id}/members`, or `PUT` or `DELETE teams/{id}/members/{name}` |

`fj org visibility ORG --set public` sends `DELETE public_members/{me}` and says that you are public now. That is a mistake in fj 0.7.0, whatever the server.

`user repos`, `follow`, `block`, `activity` and `gpg` have no addresses here yet.

### Version

`/api/v1/version` answers `17.0.0+gitea-1.22.0-blood-source-<our version>`. Clients read a version of Forgejo there and compare it to know what a server can do.
- `17.0.0` is the version whose API description we follow.
- `+gitea-1.22.0` is how Forgejo itself names the Gitea version whose API it answers. Its documentation tells programs to look for it there.
- Our name and version come last. What stands behind `+` does not count when versions are compared. Behind a `-` it would make the version a preview, which is older than 17.0.0 for a client that asks for at least that.

It does not claim that everything of 17.0.0 is there. This page says what is.

### Accounts: where Blood Source differs from Forgejo

What is asked for and does not exist here is refused with 422 rather than ignored, if somebody would rely on it. Fields that are only about looks, and unknown ones, are ignored.

| Area | Difference |
|---|---|
| Acting for others | `Sudo` and `?sudo=` are refused with 403 |
| Wrong credentials | 401 everywhere, also where a stranger would get an answer |
| Email addresses | Always hidden from others: `email` is empty, and `hide_email: false` is refused. An organisation has none |
| Profile | No pictures, pronouns, followers or stars. The fields are there, empty or 0. `last_login` is never known |
| Visibility | Organisations are `public` or `private`. `limited` is refused. People are always public |
| Keys | A token can read them with `read:user`, but not add or delete them: 403. So `fj user key upload` does not work. Use `blood-source admin key add`. `read_only` keys do not exist |
| Tokens | Only with a password or a session, as in Forgejo. At least one scope is needed. Tokens for some repositories, or with an end, are made at our own address |
| Members | `GET orgs/{org}/members/{name}` answers outsiders 204 or 404 for public members, without the redirect to `public_members` |
| Creating an organisation | Needs the scope `write:user`, because it is the person's |
| Teams | The three roles of an organisation look like the teams `Owners`, `Writers` and `Readers`. They cannot be created, changed or deleted. A member is in exactly one. Adding somebody to a higher one moves them there, and to a lower one is answered with 409, because in Forgejo one more team never takes anything away |
| Administrators | They cannot set passwords, or add keys to other accounts: 403 or 422. `restricted` accounts do not exist. `active: false` and `prohibit_login: true` both disable. Reading `admin/` needs `write:admin` |
| Deleting an account | Refused while it owns repositories, also with `purge` |
| An earlier name | 307 to the same address with the new name |

What Forgejo has no address for is under `/api/blood-source/v1`:

| Path | What |
|---|---|
| `agents`, `agents/{name}` | The agents of the person who asks: list, create, delete |
| `accounts/{name}/tokens`, `accounts/{name}/keys` | As in Forgejo, also for one's agents. Tokens take `days` and the numbers of `repositories` |
| `sessions`, `sessions/{id}` | List, end one, or end all others with `DELETE sessions` |
| `organisations/{org}/members`, `.../{name}` | Members with their roles. `PUT` with `{"role": "owner"}`, `writer` or `reader` |
| `invitations`, `invitations/{id}` | For administrators: list, create, take back. The code is shown once |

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
