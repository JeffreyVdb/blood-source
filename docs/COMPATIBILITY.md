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

**Logs and reruns.** T3 Code nightly 0.1.19 (20261229.6978) reads checks through its Forgejo provider. That provider implements neither `getCheckLogs` nor `rerunChecks`, so T3 reports the host limitation before sending a request to Blood Source. Agents can [read logs and rerun failed jobs with the Blood Source CLI](AGENT-ACCESS.md#rerunning-failed-checks).

**Details it relies on:**
- `Link` and `X-Total-Count` headers for paging
- Redirects stay on the same origin and under `/api/v1/`
- 401, 403, 404 and 429 are told apart; answers stay under 8 MiB
- `refs/pull/{n}/head` can be fetched with Git
- Web addresses as Forgejo has them: `/notifications`, `/{owner}/{repo}/stars`, `/{owner}/{repo}/watchers`, `/{owner}/{repo}/pulls/{n}`, `/issues/{n}`, `/commit/{sha}`, `/src/branch/...`

## 2. The command lines

- **`fj`** (Forgejo): 0.7.0 is installed here. Groups: `repo`, `issue`, `pr`, `milestone`, `wiki`, `actions` (tasks, variables, secrets, dispatch), `release`, `tag`, `user`, `org`, `auth`, `whoami`.
- **`gt`** (Gitea) 2.3.0. Its predecessor `tea` has not been tried.

`tests/clients/run.py` runs selected commands of both, and the requests of T3 Code. `scripts/fetch-clients` gets the two programs, by their SHA-256. The same commands once ran against the official images of Forgejo 17.0.5 and Gitea 28.5.0 (`tests/clients/compare.py`), and `tests/clients/shapes.json` keeps the names and types of the fields, the statuses and the exit codes from there. Our answers have to fit both, but for what this page names. The values are compared by reading, not by a test.

 "100%" means that every command does what it does against Forgejo, or that the exception is listed here.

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
| `org team create`, `edit`, `delete` | `POST orgs/{org}/teams`, `PATCH` and `DELETE teams/{id}` |
| `org team repo list`, `add`, `rm` | `GET teams/{id}/repos`, `PUT` and `DELETE teams/{id}/repos/{org}/{repo}` |
| `org team member list`, `add`, `rm` | `GET orgs/{org}/teams`, then `GET teams/{id}/members`, or `PUT` or `DELETE teams/{id}/members/{name}` |

`fj org visibility ORG --set public` sends `DELETE public_members/{me}` and says that you are public now. That is a mistake in fj 0.7.0, whatever the server.

`follow`, `block`, `activity` and `gpg` have no addresses here yet.

### What fj 0.7.0 calls for repositories

Seen in the same way on 2026-12-27. `tests/repos/run.py` runs these commands, unless the table says otherwise. `R` is `repos/{owner}/{repo}`.

| Command | Requests under `/api/v1` | Works |
|---|---|---|
| `repo create`, `org repo create` | `POST user/repos`, `POST orgs/{org}/repos` | Yes. Without `--private`, fj asks for a public one |
| `repo view` | `GET R` | Yes, also with an earlier name |
| `repo readme` | `GET R/contents`, `GET R/raw/{file}` | Yes |
| `repo edit` | `PATCH R` | Name, description, website, default branch, private, archived. `--template` works. See [mirrors](#mirrors-where-blood-source-differs) |
| `repo delete` | `DELETE R` | Yes. It can be undone for 30 days |
| `repo browse` | none | It opens `/{owner}/{repo}`, where the web interface has no page yet |
| `repo clone` | `GET R`, then Git from `clone_url` | Over HTTP: public ones yes, private ones if git has the token in a credential helper, because fj does not pass its own on to Git. Not tried with `--ssh` |
| `repo fork` | `POST R/forks` | Yes. Forking one's own repository, or the same one again, is refused with a sentence |
| `repo watch-status`, `watch`, `unwatch` | `GET R/subscription`, `PUT`, `DELETE` | Yes |
| `repo star-status`, `star`, `unstar` | `GET user/starred/{owner}/{repo}`, `GET R`, `PUT`, `DELETE` | Yes |
| `repo migrate` | `POST repos/migrate` | No: 404. Seen once by hand |
| `repo units` | `PATCH R` | Issues, merge requests, projects, releases, the wiki and actions. Packages are refused |
| `wiki contents`, `view`, `browse`, `clone` | `GET R/wiki/pages`, `GET R/wiki/page/{page}`, `GET R`, then Git | Yes |
| `tag create`, `list`, `view`, `delete` | `POST R/tags`, `GET R/tags`, `GET R/tags/{tag}`, `DELETE R/tags/{tag}` | Yes |
| `release create`, `list`, `view`, `edit`, `delete`, `asset create`, `download` and `delete` | `R/releases` and what is below it, `GET R/releases/tags/{tag}`, and the address of a file for `asset download` | Yes, with `--create-tag`, `--draft`, `--prerelease` and `--attach` |
| `org repo list`, `user repos [NAME]` | `GET orgs/{org}/repos`, `GET user/repos`, `GET users/{name}/repos` | Yes |

### What fj 0.7.0 calls for issues

Seen in the same way on 2026-12-27. `tests/issues/run.py` runs these commands.

| Command | Requests under `/api/v1` | Works |
|---|---|---|
| `issue create` | `GET R/issue_templates`, `GET R/issue_config`, then `POST R/issues`, also with `--no-template` | Yes |
| `issue search` | `GET R/issues` | Yes |
| `issue view`, `view assignees` | `GET R/issues/{n}`, and `GET R` for the first | Yes |
| `issue view comments` | `GET R/issues/{n}/comments` | Yes |
| `issue comment` | `POST R/issues/{n}/comments` | Yes |
| `issue edit title`, `body`, `close`, `assign`, `unassign` | `PATCH R/issues/{n}`. `close --with-msg` comments first | Yes |
| `issue edit comment` | `GET R/issues/{n}/comments`, `PATCH R/issues/comments/{id}`. fj counts the comments from 0 | Yes |
| `issue edit labels` | `GET R/labels`, `GET orgs/{owner}/labels`, `POST R/issues/{n}/labels`, `DELETE R/issues/{n}/labels/{name}` | Yes. For a person the second one is 404, and fj goes on |
| `issue edit milestone` | `GET R/milestones`, `PATCH R/issues/{n}` | Yes |
| `issue depend`, `issue block`: `add`, `list`, `remove` | `POST`, `GET` and `DELETE R/issues/{n}/dependencies` and `R/issues/{n}/blocks` | Yes. `remove` works and ends with 1 all the same, with Forgejo as with us: the answer is 201, and fj expects 200 |
| `repo labels view`, `create`, `milestone search`, `create` | `R/labels`, `R/milestones` | Yes |

fj shows our sentence for the statuses that the API description names for an address. For others it shows only the number.

### What fj 0.7.0 calls for Actions

`A` is `repos/{owner}/{repo}/actions`.

| Command | Requests | Works |
|---|---|---|
| `actions tasks` | `GET A/tasks` | Yes |
| `actions variables list`, `create`, `delete` | `GET A/variables`, `POST` and `DELETE A/variables/{name}` | Yes. `create --force` sends the same `POST` and gets 409 when the variable is there, from Forgejo 17.0.5 as from us |
| `actions secrets list`, `create`, `delete` | `GET A/secrets`, `PUT` and `DELETE A/secrets/{name}` | Yes |
| `actions dispatch` | `POST A/workflows/{name}/dispatches` | A workflow that is not there is 404, as at Forgejo. |

`fj` 0.7.0 has no command to rerun an existing workflow run. Dispatch starts a new run for a workflow that accepts `workflow_dispatch`. For a new attempt on the original commit, `gt run rerun ID --failed` uses `POST A/runs/{id}/rerun-failed-jobs`. `tests/actions/run.py` exercises this with `gt` 2.3.0 and the Blood Source CLI.

### What fj 0.7.0 does with merge requests

`tests/clients/run.py` runs these commands. `P` is `repos/{owner}/{repo}/pulls`.

| Command | Works |
|---|---|
| `pr create`, `search`, `close` | Yes |
| `pr view` with `body`, `comments`, `comment`, `labels`, `assignees`, `diff`, `diff --patch`, `files`, `commits` | Yes |
| `pr status`, `pr checkout`, `pr browse` | Yes |
| `pr comment`, `edit title`, `body`, `comment`, `labels`, `assign`, `unassign` | Yes |
| `pr review request`, `list` | Yes |
| `pr edit milestone` | Setting it, yes. `--unset` changes nothing, as at Forgejo: fj sends `milestone: 0` to the merge request, which means "unchanged" there |
| `pr merge` with each method, a title and `--delete` | Yes |
| `pr depend list`, `pr block list` | Yes |

### What gt 2.3.0 does

`tests/clients/run.py` runs these commands, most of them with several options. gt asks for `GET token` first. We do not have that address, and gt goes on with `GET user`, so `auth status --verify` and `doctor` show no scopes.

| Group | Works | Not supported |
|---|---|---|
| `auth status`, `status`, `api`, `doctor`, `schema`, `version`, `browse` | Yes | `activity` |
| `org`, `org member`, `team` | List, view, create, edit, delete; members, also public ones; teams with members and repositories, also creating them. `Owners`, `Writers` and `Readers` are roles | |
| `ssh-key`, `admin` | `ssh-key list`, `admin user list`, `view`, `edit`, `admin org list`, `admin cron list` and `run`, with the one task `git_gc_repos` | `admin user create --password`, `admin email`, the other tasks of cron |
| `repo` | `view`, `list`, `create`, `clone`, `fork`, `sync`, `edit`, `archive`, `unarchive`, `rename`, `transfer`, `delete`, `edit --enable-wiki`, `edit --add-topic` and `--remove-topic`, `deploy-key list`, `list --starred`, `list --watched` | `activity`, `license`, `gitignore` |
| `branch`, `commit`, `tag` | All, with `branch protect`, `tag protect`, `tag protection list`, `commit status` and `commit pr` | |
| `time` | All | |
| `label`, `milestone` | All, with cloning, exporting and importing labels | |
| `issue` | All, with comments, timeline, locking, pinning, dependencies and files | |
| `pr` | `create`, `list`, `view`, `comment`, `edit`, `ready`, `diff`, `checks`, `status`, `review` with everything below it, `timeline`, `lock`, `pin`, `checkout`, `merge` with each method, `--auto` and `--disable-auto`, `update-branch`, `close`, `reopen`, `backport`. If a required check is missing, `merge` ends with the same exit code and our sentence | |
| `project` | `list`, `view`, and `issue edit --add-project`: the one project "Board" of each repository | |
| `search` | `repo`, `issue`, `pr` | `code` |
| `webhook` | `list`, `create`, `view`, `edit`, `delete`, for a repository, `--org`, `--account` and `--global`; `test` for a repository; the types of chat services too, `telegram` with an address that has the token and the chat in it. None of the chat services was tried with the real one | The events `package`, `workflow_run` and `workflow_job`: refused with a sentence |
| `secret`, `variable` | All, for a repository, `--org` and `--account`. gt itself refuses `secret list --account`, because Gitea cannot do it | `variable --global`, which wants Gitea 29 |
| `runner` | `list`, `view`, `enable`, `disable`, `delete`, `token` | `group` |
| `run`, `workflow` | `run list`, `view`, `jobs`, `watch`, `cancel`, `delete`; `workflow list`, `view`, `run`, `enable` and `disable`; `run rerun` | `run logs`, `artifact` and `download`, `workflow source`. `workflow run` finds only workflows in `.gitea/workflows` and `.github/workflows`, because gt looks for the file itself before it asks |
| `release` | `create`, `list`, `view`, `edit`, `publish`, `upload`, `download`, `delete` with `--delete-tag`, `delete-asset`, and `asset` | `upload --clobber`: gt uploads the new file before it deletes the old one, and a name is there only once here. Delete the old one first |
| `wiki` | `list`, `view`, `create`, `edit`, `delete`, `revisions` | |
| Others | | `package` |

`gt search code`, `pr review edit`, `pr queue`, `project workflow` and `webhook delivery` want Gitea 29, and gt itself refuses them for the version that we answer.

### What neither client gets here

Not supported by us, and answered with 404, 405 or 422:
- **fj:** `user repos --starred`, `user edit pronouns`, `activity` and `email --visibility`, `follow`, `unfollow`, `following`, `followers`, `block`, `unblock`, `user activity`, `user gpg`, `user key upload` with a token, `org activity`, `repo units` for packages, `pr create --agit`.
- **gt:** the last column above.

### Where our answers differ from both official servers

Found by comparing the same commands on 2026-12-27:
- A renamed repository answers 307, not 301, so that other methods than `GET` survive it.
- Errors have no field `errors`.
- Links to reviews end with `#issuecomment-`, as at Forgejo. Gitea has `#pullrequestreview-`.
- The archives of a tag have addresses in the API.
- `X-Total-Count` and `Link` are on more lists.
- The timeline of a merge request does not begin with `pull_push`, and has kinds of its own such as `review-restored`.
- `format-patch` ends without a version of Git.

Where the two contradict each other, we do as Forgejo does in two places that these clients notice: milestones without a `state` are those of all states (Gitea: the open ones), and taking back a reaction is 200 (Gitea: 204, and gt is content with both).

### Version

`/api/v1/version` answers `17.0.5+gitea-28.5.0-blood-source-<our version>`. Clients read a version there and compare it to know what a server can do.
- `17.0.5` is the version of Forgejo whose commands and addresses we compare ourselves with. fj reads it.
- `+gitea-28.5.0` is the same for Gitea. gt takes what is between `+gitea-` and the next `-`, and wants 28 or newer. Forgejo itself writes 1.22.0 there to this day.
- Our name and version come last. What stands behind `+` does not count when versions are compared. Behind a `-` it would make the version a preview, which is older than 17.0.5 for a client that asks for at least that.

It does not claim that everything of the two is there. This page says what is. A number goes up only when `tests/clients` passes against the shapes of that version.

### Accounts: where Blood Source differs from Forgejo

What is asked for and does not exist here is refused with 422 rather than ignored, if somebody would rely on it. Fields that are only about looks, and unknown ones, are ignored.

| Area | Difference |
|---|---|
| Acting for others | `Sudo` and `?sudo=` are refused with 403 |
| Wrong credentials | 401 everywhere, also where a stranger would get an answer |
| Email addresses | Always hidden from others: `email` is empty, and `hide_email: false` is refused. An organisation has none |
| Profile | No pronouns or followers. The profile field `starred_repos_count` stays 0. Use the paged list for the visible count. `last_login` is never known |
| Visibility | Organisations are `public` or `private`. `limited` is refused. People are always public |
| Keys | A token can read them with `read:user`, but not add or delete them: 403. So `fj user key upload` does not work. Use `blood-source admin key add`. `read_only` keys do not exist |
| Tokens | Only with a password or a session, as in Forgejo. At least one scope is needed. Tokens for some repositories, or with an end, are made at our own address |
| Members | `GET orgs/{org}/members/{name}` answers outsiders 204 or 404 for public members, without the redirect to `public_members` |
| Teams | Real ones, with `none`, `read` or `write` for each of `repo.code`, `repo.issues`, `repo.pulls`, `repo.releases`, `repo.wiki`, `repo.projects`, `repo.packages` and `repo.actions`. `repo.ext_issues` and `repo.ext_wiki` count as issues and wiki. `units_map` says everything; without it `permission` counts for the parts in `units`, or for all of them. `permission` in answers is `none` if the parts differ. `admin`, `owner` and `can_create_org_repo` are refused with 422: a team never administers. Without `repo.code`, `repo.pulls` gives nothing. A team shows to members of the organisation only |
| Teams that are roles | The roles of an organisation look like the teams `Owners`, `Writers` and `Readers`, for all repositories. They cannot be changed, deleted or given repositories: 422. A member has at most one role. Whoever is taken out of it stays in the other teams, and without any leaves the organisation. Adding somebody to a higher one moves them there, and to a lower one is answered with 409, because in Forgejo one more team never takes anything away |
| Administrators | They cannot set passwords, or add keys to other accounts: 403 or 422. `restricted` accounts do not exist. `active: false` and `prohibit_login: true` both disable. Reading `admin/` needs `write:admin` |
| `admin/cron` | Only tasks that do something here have a name: `git_gc_repos`, which packs all repositories. It has no `schedule`, because each repository is packed when it is due, so `next` is the time 0001-01-01. `POST admin/cron/{task}` answers 204 as soon as the task is written down, and 404 for any other name |
| Deleting an account | Refused while it owns repositories, also with `purge`. The one who runs the server can undo it for 30 days |
| An earlier name | 307 to the same address with the new name |
| `users/{username}/heatmap` | Counts commits on default branches and nothing else, one entry for each day at noon in UTC, for the last 53 weeks. Private work only for those who may see it. A token also needs `read:repository`. Organisations have one too |

### Pictures: where Blood Source differs

`POST` and `DELETE` of `/user/avatar`, `/orgs/{org}/avatar` and `/repos/{owner}/{repo}/avatar` work as in both servers, and so do `avatar_url` and the addresses `/avatars/…` and `/repo-avatars/…`.

- What is no picture, SVG and a picture with too many pixels are 422 with a sentence. Both servers answer 500.
- The largest file is 10 MB. The picture is cut to the square in its middle, and is JPEG if nothing shows through it.
- An agent has no picture of its own: 422.
- The address has the name of the account or repository in it, not a hash. Whoever may not see a private organisation or repository gets 404 there.

### Repositories: where Blood Source differs from Forgejo

`tests/repos/shapes.json` has the names and types of the fields from the API description, and `tests/repos/run.py` compares our answers with them. What the values mean comes from the documentation and from what a public server answered. Whether every client gets along with the values has only been tried with fj.

| Area | Difference |
|---|---|
| Creating | Private unless `private: false` is sent. `gitignores`, `license` and `issue_labels` are refused with 422. `template: true` makes a template. `auto_init` makes a README |
| Object format | `object_format_name` is `sha1`, as without it, or `sha256`; anything else is 422. Every id of a repository in SHA-256 has 64 digits, and 40 digits are only the beginning of one. The first push to an empty repository can change its format, see [Object formats](GIT-AND-ACCOUNTS.md#object-formats) |
| Changing | `has_packages: true` is refused. A pull mirror accepts `mirror_interval`. The settings are in [a table of their own](#settings-of-a-repository-where-blood-source-differs) |
| What a repository has | `has_wiki_contents` says whether the reader can see a wiki with a page. `has_packages` is false. `has_releases` is true unless somebody switched them or the code off, also for a fork, where both servers say false. `has_actions` is false until somebody switches Actions on, also for a new repository |
| From a template | `POST repos/{owner}/{repo}/generate`, with 201. Private unless `private: false` is sent, where Forgejo and Gitea make a public one. `owner` can be left out and is then whoever asks. Webhooks and `protected_branch` need the right to administer the template; at both servers reading it was enough. A webhook that had a secret or an authorization header is switched off; both servers leave it on without them. `protected_branch` brings the rules for tags along. `git_hooks: true` is refused with 422, because there are none. `topics` and `avatar` are accepted but the new repository starts without them or a wiki. At least one of the others has to be true. A private template gives public repositories only for those who may write to it |
| The file of a template | `.forgejo/template` or `.gitea/template`, the first that is there. Each of the two servers only reads its own, and copies the other. `[expand]` and `[exclude]` work as Gitea documents them; Forgejo 17.0.5 takes these lines for patterns. `$$REPO_NAME` keeps the text `$REPO_NAME`, as Gitea documents; both servers filled it in when we tried. `_CAMEL` and `_PASCAL` differ for names with several capitals or marks in a row: `HTTPServer` gives `httpServer`. A mistake in the file is refused with its line. [The rest](ISSUES-AND-MERGE-REQUESTS.md#templates) |
| `size` | In KiB, as last measured |
| Transferring | To yourself, or to an organisation in which you may create repositories: at once, with 202. To everybody else it is an offer, with 201, and nothing changes until they answer: `transfer/accept` (202) and `transfer/reject` (200, or 204 if the receiver may not read the repository). The two addresses with owner and repository name answer the current offer. Offers end after 14 days, and with the right of whoever made them to give the repository away. Unlike in Forgejo and Gitea, an offer does not let the receiver read a private repository: they see its name, that it is private, and who offers it. A second offer beside one that waits is refused with 409. `repo_transfer` is filled for owners of the repository. `team_ids` counts only for owners of an organisation, in transfers that happen at once. Our own addresses: `GET /api/blood-source/v1/transfers` for what one is offered, `POST .../transfers/{id}/accept` and `/refuse`, `GET` and `DELETE /api/blood-source/v1/repos/{owner}/{repo}/transfer` to look at an offer and to take it back. Each offer has its own `id` beside `repository_id`. DELETE needs `?id=` with the offer number. A number that has ended or cannot be answered gives 404 with `offer-over`. Orders to merge automatically end, and roles go from the lists of protected branches and tags, and deploy keys are switched off unless whoever answers for them administers the repository in its new place too |
| Deleting | Hides it for 30 days, see below |
| An earlier name | 307 to the same address with the new name, for all methods and only for those who may read it. Not 301, because another repository can take the name |
| Archived | Changes are refused with 423 |
| Search | `uid` finds only what the account owns. That somebody helps elsewhere is not told. `mode=mirror` finds pull mirrors. `starredBy` filters by account number. Sorting by stars counts public stars. `template=true` finds templates, `template=false` everything else. `mode=fork` finds forks and `mode=source` everything else, as far as you may know that something is a fork |
| Collaborators | Only administrators of the repository see the list. Others can ask for their own `permission`. `permission` says `none` for a disabled account, and for an administrator of the server unless an administrator asks |
| `assignees` | The people and agents who may write, for those who may write themselves |
| Stars and watching | `stargazers`, `subscribers`, `user/starred`, `user/subscriptions` and the lists under `users/{username}` are paged. `GET user/starred/{owner}/{repo}` gives 204 or 404. `PUT` and `DELETE` give 204. `GET R/subscription` gives 404 without a watch, otherwise WatchInfo as does `PUT`. `DELETE` gives 204 and goes back to participating. Profiles count the starred repositories the reader may list. Embedded users keep zero. Even owners start with participation only. An empty PUT watches everything. Here the body also works. `ignored: true` mutes and takes precedence over `subscribed`, false for `subscribed` alone restores participation. GET reports a mute with `ignored: true`. Forgejo 17.0.5 and Gitea 28.5.0 watched in both cases |
| Notifications | [Addresses and filters](WEB.md#following) checked against the public descriptions and running Forgejo 17.0.5 and Gitea 28.5.0. The embedded repository has identity and links only. There is also `reason`. Marking returns 205. The HTTP server sends an empty body with that status. Both other servers include JSON. Read the thread or list again. `X-Total-Count` on PUT gives the number changed. With `all=true` only unread threads change, while both other servers returned already read threads too. Pins survive marking the whole list read. A missing or empty limit uses 30 here. Unknown status types are ignored, with all states shown if none are known. A review leaves the link to the latest ordinary comment |
| Languages | `languages` is an empty object, because nobody counts them yet |
| Branches | `user_can_push` and `user_can_merge` say what the rule allows whoever asks, without what a merge request needs besides. `effective_branch_protection_name` is only for those who may write. `POST` and `PATCH` check whether another name is in the way: 409, and 422 when renaming. Renaming the default branch makes the new one the default |
| Tags | One that points to a file or directory is only in `git/refs` |
| `git/refs`, `branches`, `tags` | Beyond 100,000 refs nothing is counted or listed, and the total is missing. `git/refs` has at most 5000 in one answer, with `X-Total-Count`. `refs/blood-source/` is not in it |
| Signatures | `verified` is true for commits signed with an SSH key of the account that has the address of the committer, and for those that this server signed. `signer` names the account, or "Blood Source" without an address. `reason` is a sentence, or `gpg.error.not_signed_commit` without a signature. OpenPGP and X.509 are not checked: `false`. `payload` is always empty. Tags always say `false` |
| `/signing-key.ssh` | The keys with which this server signs, one in each line, the newest first. 404 if there is none. Forgejo has only one. `signing-key.gpg` does not exist |
| Commits through `contents` | The server signs them if the committer is who is signed in. With another name or address in the request they are not signed |
| Commits | `author` and `committer` are the accounts with this confirmed address, or null. `stats` and `files` are null when they took too long: 10 seconds for one answer. More than 100,000 commits, or 1,000 for a `path`, are not counted: then the headers with totals are missing, and `X-HasMore` and `next` are there |
| A commit as `.diff` or `.patch`, also at `/{owner}/{repo}/commit/{id}.diff` | The changes against the first parent. A merge has no `.patch`: 422 |
| Comparing | At most 250 commits, `total_commits` counts all. `base...head` starts where the two parted, `base..head` compares them directly |
| Forks | 202 when the copy is complete. One for each owner, 409 for another; one's own repository cannot be forked, 422. A fork of a private repository is private for ever: `private: false` is 422. `fork`, `parent` and `forks_count` count only what you may read, so a fork of a repository that is hidden from you looks like any other. The `parent` of a `parent` is null |
| `sync_fork`, `merge-upstream` | Both do the same: move a branch of the fork to where the original has it, only if that loses nothing, or create it. It is a push of whoever asks, so the rules of the fork hold. If the fork has commits of its own there, `sync_fork` answers 400 and `merge-upstream` 409, also with `ff_only: false`: merge with Git and push. `merge_type` is `fast-forward` or `up-to-date`. A repository that is no fork, or whose original is hidden from you, answers 400 |
| `branch_protections` | The fields of Forgejo and of Gitea. `apply_to_admins` and `block_admin_merge_override` are one switch, and two different values are 422. What is not enforced cannot be switched on: `block_on_codeowner_reviews`, `require_merge_queue` and `merge_queue` are refused with 422, and nothing is stored. The rules are for administrators of the repository. Teams are the roles of the organisation, and one that is listed includes those above it. An `id` is there besides, for `branch_protections/priority`. `ignore_pusher_approvals` is ours: the approval of whoever pushed the newest version does not count. Without it nothing changes for a client |
| `tag_protections` | The fields of both. A rule without people and teams is allowed, and then nobody may touch these tags; Forgejo refuses it. A pattern that is there already is 409, in Forgejo 403. An unknown name or team is 422. As in Forgejo, only those who are listed get through, not even owners, and where several rules fit it is enough to be listed in one. Regular expressions know what [ISSUES-AND-MERGE-REQUESTS.md](ISSUES-AND-MERGE-REQUESTS.md#protected-tags) lists, and anything else is 422 |
| `keys` of a repository | The fields of both. `key_id` is the same as `id`: a key that opens several repositories has a row in each. Without `read_only` a key may write, as in Forgejo. An empty `title` becomes the comment of the key, and two keys can have the same title; Forgejo refuses both. The key of an account cannot be a deploy key, nor the other way round: 422. At most 50 in one repository. Switching one on and off is our own: `PATCH /api/blood-source/v1/repos/{owner}/{repo}/keys/{id}` with `is_active` |
| Patterns of branches and files | `*` is anything but `/`, `**` anything. `?`, brackets, braces and backslashes are refused with 422 rather than read in another way than expected |
| `statuses/{sha}`, `commits/{ref}/status`, `commits/{ref}/statuses` | Reporting needs the full id of a commit that is in the repository. `target_url` has to begin with `http://` or `https://`. For each commit there are at most 1000 contexts (422), and the last 100 reports of each: older ones go. A warning or a skipped check does not stop a merge. A `context` that belongs to Actions, such as `CI / build (push)`, is refused with 403 for everybody, also where Actions are off: a CI system of somebody else needs another name. One with characters that nobody sees is refused with 422 |
| `git/trees` | `per_page` up to 10,000. By name, or by the id of a commit or directory. `total_count` stops at 1,000,000 |
| Files in JSON | At most 6,000,000 bytes, so that the answer stays under 8 MiB: 413 beyond that, for `contents` and `git/blobs`. `raw` sends files of any size |
| What is too large to be compared | 413 for `.diff`, `.patch`, `compare`, `pulls/{index}/files` and blame, with a code that says so: [what Git may use](GIT-AND-ACCOUNTS.md#what-git-may-use). `files` and `stats` of a commit are null then. Large text files count as binary, and paths over 4,096 bytes are left out |
| Long messages of commits | At most 1 MiB of each, and 2 MiB of all in one answer together. Those behind that have only their first 1024 bytes. Whatever was cut has `message_cut: true`, a field of ours |
| A commit that Git cannot write as a mail, because of its date or its headers | `.patch` is 422 with the code `no-patch`. `.diff` works |
| `contents` of a directory | At most 5000 entries, with `X-Total-Count`. `last_commit_sha` is null for what was not found within 5 seconds |
| Changing files | Up to 16 MiB and 1000 files per request, all of them or none. At most 4096 distinct directories, counting the root and all parents on both sides of a move. More returns 422 (`too-many-directories`) before writing any object. `sha` is needed for everything but creating, and 409 says that the file is another one now. If only `author` or `committer` is given, it counts for both |
| Who committed | The name of the account and its main address if that is confirmed, else `<account>@noreply.<host>` |
| Licences | Forgejo's API description (Codeberg, 17.0.0) has no field for the licences of a repository. Ours are at `/api/blood-source/v1/repos/{owner}/{repo}/licences?ref=`: identifiers of SPDX, what each permits, requires and excludes, and the files |
| `/{owner}/{repo}/projects` and `/projects/{id}` on the web | Lead to `/{owner}/{repo}/board`, whatever the id: a repository has one board |
| `/{owner}/{repo}/raw`, `media` and `archive` on the web | Forgejo's addresses: `raw/{branch,tag,commit}/{ref}/{path}`, `archive/{ref}.zip` and `.tar.gz`. Images have their real type if their first bytes prove it, SVG is sandboxed. `raw/blob/{id}` is not there. For a file of Git LFS, `media` sends the file and `raw` the pointer. An archive has the files [up to 32 MiB](LARGE-FILES.md#archives), where Forgejo 17.0.5 and Gitea 28.5.0 have pointers |
| Git LFS | At `/{owner}/{repo}.git/info/lfs`, with the transfer `basic`, `verify` and locks, and `git-lfs-authenticate` over SSH. Not `git-lfs-transfer`. A password is refused, a token is needed. [LARGE-FILES.md](LARGE-FILES.md) has what else to know. `tests/lfs/run.py` drives it with git-lfs 3.8.1 |
| `raw`, `media`, `archive` in the API | Text is sent as `text/plain` and the rest as `application/octet-stream`, never as what the name of the file says, with `nosniff` and a sandbox. For a file of Git LFS, `media` sends the file if the repository has it, with ranges, and `raw` the pointer, as Forgejo 17.0.5 and Gitea 28.5.0 do. `contents` has the pointer, and `lfs_oid` and `lfs_size` as Gitea. A symbolic link is sent as the text it is |
| Issue templates | `issue_templates`, `issue_config` and `issue_config/validate`. Files are looked for in `.forgejo`, `.gitea`, `.github`, `docs` and the top, and the first of these with issue templates counts. The same goes for the configuration and for the template of merge requests. At most 50 files of 64 KiB. `content` is empty for a form, `file_name` is the whole path, and a field without an `id` gets one, such as `field-3`. YAML has no anchors, aliases and tags here. `url` in `contact_links` has to be `https`, `http` or `mailto` |
| Checking a configuration | Whether it is `valid` is told to everybody who may read the repository, and the mistake to those who may write |
| `projects` (Gitea has them, Forgejo has no API for them) | Each repository has exactly one project, called "Board", with the id of the repository. It is the board of the web interface. Its columns and cards can be read and changed. Creating, renaming, closing and deleting a project, and workflows, are refused with 409. The default column is the first one, so making another one the default moves it to the front. A column with cards is only deleted with `?to=` and the id of the column that gets them. Accounts and organisations have no projects: their lists are empty |
| Names that are not UTF-8 | In JSON with U+FFFD for each wrong byte. The addresses in the answer have the real bytes (`caf%E9.txt`) and work |
| Commits that no branch leads to | Can be read by their id by whoever may read the repository, as long as Git has them |

### Releases and topics: where Blood Source differs

`tests/clients` compares release commands of fj and gt and topic edits by gt with recorded answers of the official servers. [RELEASES-AND-TOPICS.md](RELEASES-AND-TOPICS.md) says how releases work.

| Area | Difference |
|---|---|
| A tag that a push deletes | The release stays public and its page says that the tag is gone. Both servers turn it into a draft |
| Assets | A name is there once in a release: 409. Both servers take a second file of the same name. `external_url` is refused with 422, also beside a file. So is every body of the type `application/x-www-form-urlencoded`, which `curl --data-binary` uses if no other is named. At most 200 files |
| Source archives | `zipball_url` and `tarball_url` of releases and tags name `refs/tags/…` in full, so a branch of the same name is never meant. The addresses without it work too |
| `target_commitish`, `published_at` | The first is empty if none was named, which stands for the default branch: both servers write its name there. A draft has the time when it was made as `published_at`, as at Forgejo. Gitea says null |
| `archive_download_count` | Always 0, because nobody counts it |
| Drafts | A token that may only read does not see them, whoever it belongs to |
| `/releases/latest/download/{name}` | Works, beside `/releases/download/latest/{name}`, which is the only one at both servers |
| Deleting | The release and its files can come back for 30 days, [with our own addresses](RELEASES-AND-TOPICS.md#api) |
| Feeds | `/releases.rss` and `/releases.atom` do not exist |
| `topics/search` | Finds only topics of repositories that you may read, and `repo_count` counts only those |

### Settings of a repository: where Blood Source differs

`PATCH R` takes the fields of Forgejo and of Gitea. All of them are checked before anything is changed. The settings for merging are kept and shown, and merging has to follow them.

| Area | Difference |
|---|---|
| Parts | `has_issues`, `has_pull_requests`, `has_projects`, `has_releases` and `has_wiki` can be turned off. Its contents then answer 404 for everybody. Settings and wiki recovery remain available. Nothing is deleted |
| Another tracker | `external_tracker` works as with both: `has_issues` stays true, `internal_tracker` is null, and `issues` answers 404. An address for issues without `{index}` is 422, and so is a pattern that is empty, broken, longer than 255 bytes, or has lookaround or backreferences. A pattern without a group makes a link of all it finds |
| Parts in PATCH and in the reply | `has_code`, `has_issues`, `has_pull_requests`, `has_projects`, `has_releases`, `has_wiki`, `has_actions` set independent switches. The reply gives what the reader may see now, including the [dependencies between parts](SETTINGS.md#what-a-switch-does) |
| What cannot be set differently | `allow_merge_update: false`, `projects_mode` other than `repo`, `squash_merge_commit_message`, and limits on who may open issues or merge requests: 422 |
| Fields that never change | `allow_merge_update` is true, `projects_mode` is `repo`, both `*_creation_restriction` are `reader`, `default_target_branch` and `squash_merge_commit_message` are empty |
| Wiki | `external_wiki` takes only `http` and `https`, without a name to sign in. `has_wiki: true` restores a switched-off wiki with its address. Only an empty `external_wiki_url` selects the built-in wiki again |
| `licenses` | Null, which means that nobody looked: finding them needs Git. Our own address `licences` has them |

### Mirrors: where Blood Source differs

For the routes below, `R` stands for `/api/v1/repos/{owner}/{repo}`. [Mirrors](MIRRORS.md) transfer branches and tags. They require repository administration. A successful request to sync queues work. It does not report that a transfer has succeeded.

| Route | Behaviour |
|---|---|
| `POST /api/v1/repos/migrate` | `clone_addr`, `repo_name`, optional `repo_owner` or `uid`, `description`, `private` (defaults to true), `mirror` (defaults to a one-time copy), `mirror_interval`, `auth_username`, `auth_password` or `auth_token`. Returns the empty repository (201). Issues, labels, milestones, merge requests, wiki, releases and LFS import options are refused |
| `PATCH R` | `mirror_interval`, `enable_prune`, `mirror_username`, `mirror_password`, `mirror_token` change a pull mirror in the same transaction as repository settings |
| `POST R/mirror-sync`, `POST R/convert` | Queue a sync (200), or convert to an ordinary repository and return it (200) |
| `GET R/push_mirrors`, `POST R/push_mirrors` | List or add. Supply `remote_address`, optional `remote_username`, `remote_password`, `use_ssh`, `interval`, `sync_on_commit`, `branch_filter`. A generated SSH key is returned in `public_key` |
| `GET R/push_mirrors/{remote}`, `DELETE R/push_mirrors/{remote}` | Find or remove one by `remote_name` |
| `POST R/push_mirrors-sync` | Queue active push mirrors that have no pending change of host key |

The [additional API](MIRRORS.md#for-the-pages) uses numeric mirror ids for edits, status and host key confirmation. The other server in the integration suite is Blood Source. No external forge is required.

### Wikis: where Blood Source differs

Compared with Forgejo 17.0.5 and Gitea 28.5.0. [WIKI.md](WIKI.md) describes wikis.

| Area | Difference |
|---|---|
| `sha` | Pages have the `sha` of their text. `PATCH` takes it in the body and `DELETE` as `?sha=`, and answers 409 if the page is another one by then. Without it the later one wins, as at both |
| `PATCH` | Without `title` the page keeps its title, and without `content_base64` its text. The title of another page is refused with 400, where both servers replace that page |
| Limits | A page above 1 MiB and a title that is too long for a file: 422 |
| `sub_url` | A blank in the file's own name is `%20`, not `+`. Both are understood by all three |
| Off, or somewhere else | Every address is 404, as for a repository without a wiki, also for its owner |
| Unknown page on the web | A page that says so and offers to write it, not a redirect to the list |
| Webhook `wiki` | The same fields and actions |

### Issues: where Blood Source differs

`tests/repos/shapes.json` also has the fields of issues, comments, labels, milestones, reactions and timelines, those of Forgejo and those of Gitea together. `tests/issues/run.py` compares our answers with them. `gt` and `fj` run against them in `tests/clients`.

| Area | Difference |
|---|---|
| Merge requests | Are in the lists and addresses of issues too, as in Forgejo. `type=issues` and `type=pulls` keep them apart |
| Creating | `template` with the path of a template, as `issue_templates` has it, gives the issue the labels of that template, also when somebody opens it who may not set labels. A template that is gone or broken gives none, and the issue is made all the same |
| Editing | `content_version` in a `PATCH` names the version that was read. If there is a newer one, the answer is 409 and nothing changes. Without it, the last one wins, and the earlier text is in the revisions |
| Deleting | Needs administration of the repository. Hides the issue for 30 days, see below |
| Limits | A title has at most 255 characters, a text 65,536 bytes, a label's name 50 characters. An issue has at most 100 labels. A colour has 3 or 6 digits |
| Labels | Those of an organisation are changed by its owners only |
| Fields that are empty in a `PATCH` | An empty `title` changes nothing, and `assignee: ""` without `assignees` removes everybody, as at both |
| Milestones | Without `state`, those of all states, as at Forgejo |
| Unknown words in a search | In one repository, labels and milestones that do not exist are ignored. Across repositories they find nothing, because ignoring them would tell whether a hidden repository has them. An unknown `state` means open, an unknown `sort` or `type` is 422, and `type=all` means both |
| Search | `q` finds issues that have all words somewhere in the title, the text or a comment, as parts of words too. At most 8 words count. `team` is ignored |
| Comments of one issue | All of them, at most 1000, unless `page` or `limit` is given |
| Taking back a reaction | 200 without a body, as Forgejo describes it. Gitea describes 204 |
| Locking | The reason may be called `lock_reason` or `reason` |
| Due dates | Kept to the day. After the year 2261 they are refused |
| Timeline | `ref_comment` is always null. What Forgejo has no word for keeps ours in `type`: `draft`, `ready`, `head-restored`. Starting and cancelling a stopwatch is not in it. In `tracked_time`, `issue` is null and `issue_id` 0. References from other issues are not in it |
| Accounts that are gone | Look like the user `Ghost` with the id -1 |
| Files at issues and comments | As in both descriptions: a form with the field `attachment`, or, as only we take it, the file as the body. `?name=` says what it is called. `?updated_at=` is refused with 422. Answers also say who uploaded it (`uploader`), and of a picture its `format`, `width` and `height`. Changing a name answers 201, as both do. Files of comments at lines are found by their address in the text only |
| Dependencies | `IssueMeta` without `owner` and `repo` means the same repository. One that is there already is 409, a circle 422, where the official servers answer 500. One that whoever asks may not read is left out, where Forgejo and Gitea put a placeholder with the number 0, and it does not keep them from closing. Closing as `not-planned` or `duplicate`, which only our own address has, works in spite of open ones |
| Tracked times | `time` has 1 to 31,622,400 seconds, where both servers take any number. `created` is between 1970 and a day from now, and the year 1 means now, because gt sends it. `user_name` for somebody else needs administration of the repository, otherwise 403, where both servers take the caller instead. Whoever may read an issue sees all of its times, where both show readers only their own. `times/{user}` is open to them too, and comes in pages. In a repository without time tracking all of these are 404 |
| Stopwatches | Starting one stops the one that runs elsewhere and adds its time, as at both. One of less than a second counts as one second. Without `began` in the address, stopping and discarding mean the one that runs now. If the token may not write in the other repository, the answer is 409 |
| `time_estimate` | Can be set with `PATCH R/issues/{n}`, in seconds, 0 for none. Neither server describes a way to set it |
| Subscriptions | `subscriptions` lists accounts, `subscriptions/check` gives WatchInfo. Only your own login for `PUT` and `DELETE`, 201 on a change of subscription and 200 otherwise |
| Fields that never have anything | Issues: `projects`, `ref`, `original_author`, `original_author_id`. Comments: `original_author`, `original_author_id`. Timelines: `assignee_team`, `resolve_doer` and the ids of projects |
### Merge requests: what is the same, and what differs from Forgejo and Gitea

`tests/merges/run.py` drives these addresses with real requests and the real git. The names and types of the fields come from the API descriptions of both servers, and some values from what a public Forgejo server answered. `fj`, `gt` and the requests of T3 Code run against them in `tests/clients`. `P` is `repos/{owner}/{repo}/pulls`.

| Address | Works |
|---|---|
| `GET P`, `POST P`, `GET P/pinned` | Yes |
| `GET`, `PATCH P/{index}`, `P/{index}.diff`, `P/{index}.patch` | Yes |
| `GET P/{base}/{head}` | Yes. A `/` in a branch is `%2F`. `head` can be `branch`, `owner:branch` or `owner/repo:branch` |
| `GET P/{index}/commits`, `/files` | Yes. The newest commit is first, as on Forgejo |
| `GET`, `POST`, `DELETE P/{index}/merge` | Yes. `DELETE` takes back the wish to merge automatically |
| `GET repos/{owner}/{repo}/commits/{ref}/pull` | Yes, for the commit that a merge made. For others 404 |
| `POST P/{index}/update?style=` | Yes, `merge` or `rebase`. It answers 409 if that conflicts |
| `refs/pull/{index}/head` | Can be fetched over HTTP and SSH, and `ls-remote` shows it. Nobody can push to it |

Where Forgejo and Gitea ask for different things, both are accepted:

| Where | Forgejo | Gitea |
|---|---|---|
| Listing | `base` | `base_branch` |
| Creating | | `allow_maintainer_edit`. `reviewers`. `team_reviewers` with a name in it is refused with 422 |
| Changing | | `content_version`: 409 if somebody changed the title or text since then, and nothing is changed |
| Merging | `Do`, `MergeTitleField`, `MergeMessageField`, `MergeCommitID` | `do`, `merge_title_field`, `merge_message_field`, `merge_commit_id` |
| The answer to merging | 200 | 200, or 201 if it waits for checks: here the same |
| A merge request | `flow`, always 0 | `auto_merge`, `content_version` |

| Area | Difference |
|---|---|
| Merge queues | There are none, and no addresses or fields for them |
| Drafts | A state of their own. In the API they are known by `WIP:` at the start of the title, and `WIP:`, `[WIP]`, `Draft:` and `[Draft]` are understood |
| Merging | 405 with a sentence that says why it cannot be merged, 409 if the head is not `head_commit_id` any more, 423 if the repository is archived. With `merge_when_checks_succeed` the answer is 200 if it merged at once, and 201 if it waits |
| Empty fields in a `PATCH` | An empty `title`, `milestone: 0` and `assignee: ""` change nothing, as at both: gt sends them with every change. Take a milestone away at `issues/{index}` |
| Messages of merges | Ours: `Merge !5: title`, with `Merge-request:` and `Reviewed-by:` below. For a squash `title (!5)`, the subjects of the commits and `Co-authored-by:` |
| `additions`, `deletions`, `changed_files` | Null if counting took longer than 5 seconds for one answer |
| `head.ref` | `refs/pull/{index}/head` if the branch is gone. `head.repo` is null if the fork is gone, or if whoever asks may not read it |
| From a private fork into a public repository | `POST P` answers 403 with `head-private`, because everybody could read those commits then. At our own address, `share_head: true` agrees to it. [Commits between repositories](ISSUES-AND-MERGE-REQUESTS.md#commits-between-repositories) says when a merge request stops following its branch. `head.sha` is then what was shown last |
| `Do: manually-merged` | Whoever may not merge by the rules of the branch cannot record a merge by hand either, and `MergeCommitID` has to be able to have done it: 405 with `commit-too-old` for one from before the merge request. The public documentation of Forgejo and Gitea does not say what they do in these cases, and we have not compared it |
| Orders to merge automatically | End when the token that gave them is revoked or has ended, when somebody without write access changes title or text, when it becomes a draft, and with a transfer. `auto_merge` is null then |
| Reviews | `stale` is also true if the merge request goes into another branch than the one that the review was given for |
| `diff_url`, `patch_url` | Lead to the addresses in the API |
| `files` | At most 3000. All values of `whitespace` but `show-all` do the same |

What Forgejo has no address for is under `/api/blood-source/v1`:

| Path | What |
|---|---|
| `agents`, `agents/{name}` | The agents of the person who asks: list, create, delete |
| `accounts/{name}/tokens`, `accounts/{name}/keys` | As in Forgejo, also for one's agents. Tokens take `days` and the numbers of `repositories` |
| `sessions`, `sessions/{id}` | List, end one, or end all others with `DELETE sessions` |
| `organisations/{org}/members`, `.../{name}` | Members with their roles. `PUT` with `{"role": "owner"}`, `writer` or `reader` |
| `deleted-repositories?owner=` | Deleted repositories that you may bring back, of yourself or of an organisation |
| `deleted-repositories/{id}/undelete` | `POST` brings one back. `{"name": "..."}` gives it another name, if its own is taken |
| `accounts/{username}/activity?year=` | Commits by day, as [GIT-AND-ACCOUNTS.md](GIT-AND-ACCOUNTS.md#activity) describes. Without `year`, the last 53 weeks |
| `accounts/{username}/activity?day=YYYY-MM-DD` | The repositories of one day |
| `repos/{owner}/{repo}/last-commits?ref=&path=` | The commit that last changed each entry of a directory. An entry whose name is not UTF-8 has a `link` with its bytes, as an address has them. `complete` is false if 10 seconds were not enough, or if there are more than 100,000 |
| `repos/{owner}/{repo}/blame?ref=&path=&first=&lines=` | Which commit each range of lines comes from, at most 5000 lines, with the same `complete` |
| `repos/{owner}/{repo}/board`, `board/unplaced`, `board/columns`, `board/columns/{column}`, `board/columns/{column}/cards`, `board/cards/{number}` | The board: `server/src/web/board.blood` says what each takes and answers |
| `repos/{owner}/{repo}/issues/{index}/mentions` | The issues, merge requests and commits that speak of an issue, as far as whoever asks may read them |
| `repos/{owner}/{repo}/rendered` | `POST {"text"}` answers `{"html"}`, as the text would look in an issue |
| `repos/{owner}/{repo}/templates` | Templates, forms, links and labels for the page of a new issue, and `broken` with file, line and mistake for those who may write |
| `repos/{owner}/{repo}/templates/filled` | `POST {"file", "answers": [{"id", "values"}]}` answers `{"body"}`, the text of the issue in Markdown |
| `repos/{owner}/{repo}/issues/{n}`, `.../issues/comments/{id}` | `GET` and `PATCH` one, with its version and the reason for closing. `PATCH` takes `content_version`, and for issues `close_reason`: `done`, `not-planned` or `duplicate` |
| the same with `/revisions` | The earlier texts, for everybody who may read the issue |
| the same with `/undelete` | `POST` brings it back within 30 days |
| `repos/{owner}/{repo}/issues/{n}/tick`, `.../issues/comments/{id}/tick` | `POST {"task", "done", "content_version"}` ticks one box of a text, counted from 0. 409 if the text changed meanwhile |
| `repos/{owner}/{repo}/issue-choices`, `.../find-issues?q=` | What an issue can get, and issues by number or title: for lists to choose from. [WEB.md](WEB.md#issues-labels-and-milestones) has them |
| `repos/{owner}/{repo}/deleted-issues`, `.../issues/{n}/deleted-comments` | What you may bring back |
| `repos/{owner}/{repo}/pulls` | `POST` as at `/api/v1`, with `share_head`: that everybody who can read this repository may read the commits of the private one that they come from |
| `repos/{owner}/{repo}/pulls/{index}/shared-head` | `PUT` agrees to the same later, and `DELETE` takes it back. For those who may write to the repository of the branch |
| `repos/{owner}/{repo}/pulls/{index}/branch` | `DELETE` deletes the branch of a merge request, if nothing was pushed to it that the server has not seen, and `POST` brings it back |
| `repos/{owner}/{repo}/issues/{index}/brief`, `repos/{owner}/{repo}/pulls/{index}/brief`, `waiting` | One issue, one merge request and what waits for whoever asks, each in one request: [AGENT-ACCESS.md](AGENT-ACCESS.md#one-request-for-each-question) |
| `invitations`, `invitations/{id}` | For administrators: list, create, revoke. The code is shown once |

### Reviews: what is the same, and what differs from Forgejo and Gitea

`tests/reviews/shapes.json` has the names and types of the fields from the descriptions of both servers, put together, and `tests/reviews/run.py` compares our answers with them. What the values mean comes from the descriptions, from answers of a public Forgejo server and from what T3 Code reads. `gt` and the requests of T3 Code run against these addresses in `tests/clients`. `P` is `repos/{owner}/{repo}/pulls/{index}`.

| Operation under `/api/v1` | Whose | Here |
|---|---|---|
| `GET`, `POST P/reviews` | both | Yes. A review can be sent with all its comments, and is there as a whole or not at all. Whoever is asked for a review and has not answered has an entry `REQUEST_REVIEW` at the end, with an id of its own above 2,000,000,000,000 |
| `GET`, `POST`, `DELETE P/reviews/{id}` | both | Yes. `DELETE` is only for one that is not submitted: else 403 |
| `PUT P/reviews/{id}` | Gitea | Yes. The text before is kept |
| `GET P/reviews/{id}/comments` | both | Yes |
| `POST P/reviews/{id}/comments`, `GET`, `DELETE P/reviews/{id}/comments/{comment}` | Forgejo | Yes. Adding is for the author of the review |
| `POST P/reviews/{id}/dismissals`, `/undismissals` | both | Yes, for administrators and for one's own |
| `POST`, `DELETE P/requested_reviewers` | both | Yes, for people and agents. `team_reviewers` with a name in it is refused with 422. Whoever may not write can only name people that they can know of there, see [Rights](ISSUES-AND-MERGE-REQUESTS.md#rights) |
| `POST P/comments/{id}/replies` | Gitea | Yes |
| `POST repos/{owner}/{repo}/pulls/comments/{id}/resolve`, `/unresolve` | Gitea | Yes |
| `GET repos/{owner}/{repo}/reviewers` | both | The people and agents who may write, for whoever may write. Everybody who can read can be asked by those who may write |

- The shared operations name the same success codes in both descriptions, so nothing had to be decided. Gitea names no codes for failures. We answer with those of Forgejo's description, also where our own addresses say 409: here that is 422.
- `position` and `original_position` are the **first** line on the new and on the old side, and the other one is 0. `extra_lines_count` is the number of lines after it, as in Forgejo. Gitea does not have this field.
- `path`, `position` and `commit_id` are those of the present diff. A comment that is outdated keeps the ones that it was written with. Nothing else in these fields says that it is outdated.
- `original_commit_id` is the head that the comment was written at. Forgejo answers with an empty text there.
- `diff_hunk` ends with the last line that the comment is about.
- `event` can be `APPROVED`, `REQUEST_CHANGES`, `COMMENT`, or `PENDING` or nothing for a review that is kept for its author. `APPROVE` is taken for `APPROVED`.
- A line that the diff does not have is refused with 422. So is a commit that does not belong to the merge request.
- `official` is only told to those who may write. To others it is always `false`, because it says who has rights in the repository.
- `POST P/requested_reviewers` answers with one entry for each account, with the state `REQUEST_REVIEW`. The same entries are at the end of `GET P/reviews`, until the review is there. Their ids do not change, and `GET P/reviews/{id}` knows them.
- `html_url` ends in `#issuecomment-` and a number, which for a review is that of its entry in the timeline.

Our own addresses, under `/api/blood-source/v1` and `P`: `conversations` with everything that is said at lines and where it is now, `/{id}/replies`, `/resolve` and `/unresolve`; `pending-review` for the review that one is writing (with `?review=ID&version=N` it is only changed, sent or thrown away if it still is what was seen, comments included; `review=0` says that there was none); `line-comments/{id}` with `/restore`, `/revisions` and `/reactions`; `reviews/{id}` and `/revisions`.

### Webhooks: what is the same, and what differs from Forgejo and Gitea

Every operation on `/hooks` of both descriptions exists: for repositories, organisations, oneself and the server, with `tests` of Forgejo and `deliveries` of Gitea. An answer has the fields of both. Receivers get the headers and signatures that the documentation of both names. `tests/hooks` compares the answers with the descriptions and checks the signatures on its own. It also plays about 60 steps with real issues, merge requests, reviews and pushes, and checks what is sent for each. The same steps were played on Forgejo 17.0.5 and Gitea 28.5.0, and the table has what differed. No receiver that somebody else wrote was tried yet.

| Area | Difference |
|---|---|
| `type` | `forgejo`, `gitea` and `gogs`, which send the same. Others, such as `irc`, are refused with 422 by their name |
| `type` of a service | `slack`, `discord`, `telegram`, `msteams`, `matrix`, `dingtalk`, `feishu`, `wechatwork`, `packagist` and `sourcehut_builds` send [messages of our own](ISSUES-AND-MERGE-REQUESTS.md#chats-packagist-and-sourcehut), with other words and looks than those of Forgejo and Gitea. None was tried with the real service. Always as JSON and with `POST`, or `PUT` for Matrix. What is missing is 422 (`bad-webhook-part`) |
| `config` of a service | The descriptions name no keys for them, so these are ours: `token` (or `secret`), `chat_id`, `thread_id`, `room_id`, `package_url`, `username`, `manifest_path`, `visibility`, and `secrets` with `true` or `false`. Addresses that hold the token and the chat of Telegram, or the room of Matrix, are taken apart. Answers have none of these keys: our own addresses show them, but for the token |
| `events` | Those that exist here: `push`, `create`, `delete`, `fork`, `repository`, `status`, `issues`, `issue_assign`, `issue_label`, `issue_milestone`, `issue_comment`, `release`, `wiki`, `pull_request` and its relatives. Others, such as `package`, are refused with 422 by their name, where both servers drop a word they do not know in silence. Without any it is `push`. As at both, `issues` brings everything about issues with their comments, `pull_request` everything about merge requests with comments and reviews, and `issues_only` and `pull_request_only` are one event alone. Answers list each event by itself. For reviews they have `pull_request_review` of Gitea and the three names of Forgejo |
| `PATCH` without `events` | Keeps them. Forgejo and Gitea go back to `push`. gt always sends them |
| `active` | False when it is missing in `POST`, as the descriptions say |
| `config` | `url`, `content_type`, `http_method` and `secret`. The answer has the first three. Other keys are ignored. Without `content_type` it is `json`, where both answer 422. `http_method` is `POST` or `GET`, and `PUT`, which both take, is 422. A `url` with a user name is refused |
| Secrets | `secret` and `authorization_header` are never shown again. The latter is always empty in answers, and goes away when only `url` changes, as Gitea's description says |
| `branch_filter` | `*` stands for anything but `/`, `**` for anything, `{a,b}` for one of several. `?` and `[…]` are refused. It looks at pushed, new and deleted branches and tags |
| `metadata` | Always null |
| `admin/hooks` | Webhooks of the whole server. There are none that are copied into new repositories: `type=default` gives an empty list |
| `tests` | Sends a push of the newest commit of `ref`. The webhook gets it whatever it asked for, also if it is off |
| `deliveries` | The headers in `request` show that there was an `Authorization`, and not what it was |
| Payloads | Fields that nobody can fill are there and empty. A repository looks as it does to a stranger, also in `permissions`. A push has at most 15 commits, `total_commits` counts all. New and deleted branches of one push are told one by one, at most 100 |
| `ref` of `create` and `delete` | The whole name, such as `refs/heads/main`, as Forgejo sends it. Gitea sends `main` |
| `status`, `repository` with `renamed`, `issues` with `deleted` | Sent, as Gitea does. Forgejo 17.0.5 sent nothing for these |
| `changes.ref.from` | The base branch before the change. Forgejo and Gitea sent the new one there |
| Deleted comments and issues | Without their text. Forgejo and Gitea send it |
| Comments at lines | `review_comment` beside `comment` says where it is, with the fields of `PullReviewComment` |
| `pull_request.diff_url`, `patch_url` | Lead to the API. In Forgejo and Gitea they lead to the page |
| A source branch in a private fork | `head.repo` is null and `head.repo_id` 0. A private fork is not told of at all |
| Transferred and restored repositories, resolved conversations, dismissed reviews | [Our own words](ISSUES-AND-MERGE-REQUESTS.md#webhooks). Forgejo and Gitea send nothing |
| `release` | A release that was a draft again and is published once more is `published`. Both servers send `updated` |
| The answer of a receiver in `…/deliveries` | Its headers and its body are empty if the request had something secret in it, such as `Authorization` or a query in the address, and always for a service: [why](ISSUES-AND-MERGE-REQUESTS.md#webhooks) |
| Internal addresses | Refused with 422 (`webhook-internal`), unless [`webhooks.allowed_hosts`](CONFIGURATION.md#webhooks) has them |

Our own addresses, under `/api/blood-source/v1`, have the same operations with fields of our own: `repos/{owner}/{repo}/hooks`, `organisations/{org}/hooks`, `user/hooks` and `admin/hooks`. Besides, all four have:
- `has_secret`, `has_authorization`, `last_state` (`done`, `failed` or null) and `last_at` for each webhook
- `kind`, and for services `target` (the chat, room or package), `thread`, `login`, `manifest`, `visibility` and `with_secrets`. The token is the `secret`
- `deliveries` with `state` (`waiting`, `done`, `failed`), `attempts`, `next_at`, `took_ms`, `problem` and `repeats`. `response` has `size`, the bytes of the body as far as it was read, and `is_hidden`, which is true if its headers and its body were left out
- `POST …/{id}/tests` answers 201 with the delivery. Only that of a repository takes a `ref`. Without any repository it is 422 (`webhook-nothing-to-test`)
- `POST …/{id}/deliveries/{uuid}/repeat` sends the same again, and answers 201 with the new delivery

### Errors

An error has Forgejo's `message` and `url`, and two fields of our own that its clients ignore: `code`, which never changes, and `values` with the facts in the sentence. `server/src/errors/codes.txt` lists them, and [WEB.md](WEB.md#errors) explains them.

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

### Actions in the API: where Blood Source differs

`tests/repos/shapes.json` has the fields of both descriptions together, and `tests/actions/run.py` compares our answers with them. `tests/clients` runs the commands of fj and gt against the official servers and ours. Where one address has two shapes, an answer has the fields of both. Where one field has two meanings, Gitea decides, because gt shows it and fj does not.

| Area | Difference |
|---|---|
| Runs and jobs | `status` and `conclusion` as in Gitea. Forgejo has one word for both, and `tasks` answers with that. `status` in a query takes the words of either. `ScheduleID` is always 0 |
| `runs/{run}/jobs`, `runners` | Objects with `jobs` or `runners` and `total_count`, as in Gitea. Forgejo has only the list |
| Labels of a runner | Objects, as in Gitea |
| Where Actions are off | 404 for runs, jobs and workflows. Secrets, variables and runners can be set up before |
| Secrets, variables | A name is stored in capitals, and one that is not allowed is 400. A variable that was made answers 201 (Forgejo: 204). `GET user/actions/secrets` exists here. A `PUT` without `description` keeps it |
| `registration-token` | `GET` and `POST` make a new one each time. It works once and for an hour, for `blood-source runner` only: see [Who becomes a runner](ACTIONS.md#who-becomes-a-runner) |
| `POST runners` | Forgejo's way to make a runner first. `ephemeral: true` is 422 |
| Who may | Secrets, variables and runners: administrators of the repository, owners of the organisation. Runs: whoever may read. Cancelling and starting: whoever may write. Approving, running again, deleting, switching workflows on and off: the same, but never a job |
| Not there | One archive with all logs of a run, runner groups, workflows for a whole organisation, variables for the whole server |

Our own addresses, under `/api/blood-source/v1`: `runners` below `repos/{owner}/{repo}`, `organisations/{org}`, `user` and `admin`, with `state`, `address` and what else one needs to decide, `POST runners/codes`, `/{id}/approve` (for the server also with `account` or `repository` in the body) and `/{id}/refuse`. Those about runs and workflows are in [AGENT-ACCESS.md](AGENT-ACCESS.md#actions).

Each job reports its state at the commit as a status, whose `target_url` is its page here: `/{owner}/{repo}/actions/runs/{number}/jobs/{place}`.

The protocol between server and runner is our own business, as long as the above holds.

**How to prove it:** a set of workflow files that runs on Forgejo and on Blood Source, comparing results, outputs and states. The list above is a starting point; Forgejo's reference has to be gone through point by point.

## Source code and licences

Blood Source is under the MIT licence. Forgejo is under [GPL v3 or later since v9.0](https://forgejo.org/2024-08-gpl/); code taken or translated from it would bring that licence along. So work from documentation, the API description and observed behaviour, and not from Forgejo's source. This goes for coding agents too, and belongs in their instructions. Check the licence of the runner and of every action before reusing any of it.
