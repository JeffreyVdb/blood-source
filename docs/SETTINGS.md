# What a repository can be set to

Goal, set by the user on 2026-12-27: whatever the settings of a repository offer in Forgejo and Gitea, Blood Source offers too. This is the checklist.

Source: the API description that Forgejo 17.0.4 publishes under the MIT licence for interoperability (`/swagger.v1.json`), and its user documentation. It lists what can be set through the API; settings that exist only on Forgejo's pages have to be added when somebody finds them. A row is done when page, API and tests exist. The phase that builds a row marks it. [WEB.md](WEB.md#how-to-add-a-section-to-the-settings-of-a-repository) says how to add a section.

| Group | Settings | Phase |
|---|---|---|
| General | Name, description, website, topics, picture, default branch, visibility | 3, done; topics and pictures 4b, done |
| People | Collaborators with read, write, admin; teams of an organisation, with rights for each part | Done. Teams are in the settings of the organisation, with rights for each part. They give no administration, see [Git and accounts](GIT-AND-ACCOUNTS.md#who-may-do-what) |
| Danger zone | Transfer with accept and refuse, archive, delete and undelete, make public or private | Done. An offer waits 14 days: [Git and accounts](GIT-AND-ACCOUNTS.md#who-may-do-what) |
| Parts on or off | Code, issues, merge requests, projects, releases, wiki, packages, actions | 4b, done for all except packages ([WEB.md](WEB.md#the-switches-for-the-parts-of-a-repository)) |
| Merging | Allowed methods: merge, rebase, rebase with merge commit, squash, fast-forward only, marked as merged by hand; default method; default way to update; updating by rebase; delete the branch after merging; edits by maintainers; ignore blanks in conflicts; detect merges done by hand | 4, done |
| Branch protection | Rule by name or pattern, and which rule wins; push off, on or for listed people, teams and deploy keys, and the same for forcing and deleting; who may merge, and who past the rule; required approvals and who counts; dismiss or ignore stale approvals; block on rejected reviews, on open review requests, on an outdated branch; required checks by name or pattern; signed commits; protected and unprotected file patterns; applies to administrators | 4, done, with deploy keys and signed commits since 4b |
| Tag protection | Pattern (name, glob or regular expression), allowed people and teams | 4b, done |
| Webhooks | Forgejo, Gitea, Gogs, Slack, Discord, Telegram, Microsoft Teams, Matrix, DingTalk, Feishu, WeCom, Packagist, SourceHut; events, branch filter, secret, authorization header, active, test delivery, recent deliveries with redelivery; for a repository, an organisation and the server | 4, done, with pages for a repository, an organisation, an account and the server. The services since 4b; none was tried with the real one |
| Deploy keys | Title, key, read only or with write access | 4b, done |
| [Mirrors](MIRRORS.md) | Push mirror: address, branch filter, sign-in by password, token or generated SSH key, interval, on every push, sync now, last error. Pull mirror: interval, prune, sync now, turn into a normal repository | Done |
| Issues | Built-in or external tracker with address and number format; dependencies; time tracking and who may; labels, milestones; templates, forms and `config.yaml`; pinned issues | 4, done; dependencies, time tracking and an external tracker 4b, done |
| Wiki | On, external address, editable by everyone, branch | 4b, done |
| Releases | On; notes, assets, drafts, pre-releases | 4b, done ([RELEASES-AND-TOPICS.md](RELEASES-AND-TOPICS.md)) |
| Large files | LFS on or off, files and their size, unused files, locks, limit for files in ordinary commits | 4b, done. Also the largest files in history, and the setup that keeps large files out of clones ([LARGE-FILES.md](LARGE-FILES.md)) |
| Repository kinds | Template and creating from it, fork and syncing it | Fork 4 and template 4b, done. A repository made from a template starts with its own description and without topics, releases or a wiki. See [how it works](ISSUES-AND-MERGE-REQUESTS.md#templates) |
| Following | Star, watch, notifications | 4b, done ([how it works](WEB.md#following)). `/user/waiting` lists work that needs you |
| Actions | On, secrets, variables, runners, [artifact storage](ACTIONS.md#artifact-storage), approval for outside contributors | 5: in the interface, in the API and on the command line. Secrets, variables and runners are also for an account and an organisation, runners also for the server. Off until somebody switches them on: [ACTIONS.md](ACTIONS.md#settings) |
| Packages | On, linked packages | 7b |

## What a switch does

Only an administrator or owner of the repository can set a switch. An archived repository must be unarchived first. Switching a part off keeps its data. It disappears even for the owner, including in lists, counts, activity, search, attachments and links made from text. Settings remain available. No new webhook deliveries are made for it. Deliveries already recorded keep their history and retries.

- Without code the repository still has its name, description, people and settings. Issues and the wiki work independently. Git over HTTPS or SSH, LFS, forks, mirrors, merge requests, releases and Actions disappear until code comes back. Each keeps its own switch. Switching off code, merge requests or releases waits for pushes already allowed to finish recording their changes. A push still sending its files must pass the new rules.
- On a pull mirror you can discuss merge requests when that part is on. Only a sync can change branches, so you cannot merge them here. Actions can run on a sync when enabled. The wiki is independent. A mirror stops with code and resumes when code comes back.
- The board needs at least one of local issues and merge requests. It shows only the cards that can still be read. Labels, milestones and comments shared by the two follow the same rule.
- The wiki has its own Git repository and access check. Switching it off or moving it elsewhere waits for its own pushes. Switching off an outside wiki or tracker keeps its address for when it comes back. To choose the built-in one explicitly, send an empty `external_wiki_url` or the `internal_tracker` settings.
- Switching off Actions or code cancels open jobs and ends their access at once. Schedules start again with the next time due after switching on. Missed times and events are skipped. The usual retention periods for logs and artifacts continue.

The [wiki](WIKI.md) goes with its repository when it changes hands. Deleting the repository also deletes its current wiki. Bringing the repository back restores that wiki. A wiki deleted separately stays deleted.

**What a transfer ends**, when it happens and not while it is only offered: orders to merge automatically, roles in the rules of branches, and that maintainers may push to the branches of open merge requests from forks. Webhooks stay if whoever made them administers the repository afterwards too. Otherwise they are switched off, and the settings say why. Secrets, variables and runners of the repository stay. The page says the rest before one confirms. The reasons are in [ISSUES-AND-MERGE-REQUESTS.md](ISSUES-AND-MERGE-REQUESTS.md).

**Left out on purpose:** Git hooks that administrators type in on a page. They run any command on the server, and Forgejo's own documentation warns about them. Webhooks and Actions do the same work more safely.
