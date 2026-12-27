# Issues and merge requests: how they work

Decided for phase 4 on 2026-12-27. [ARCHITECTURE.md](ARCHITECTURE.md) says where code goes; this file says what the parts promise each other. The tables are in migrations 6 to 8 in `server/src/store/migrations/`, with a comment on each. [GIT-AND-ACCOUNTS.md](GIT-AND-ACCOUNTS.md) explains pushes, on which merging is built.

## Who does what

| Namespace | What |
|---|---|
| `bs.work` | What these services share: one `Failure`, and the database in words that fail with it |
| `bs.issues` | Issues, comments, labels, milestones, assignees, reactions, revisions, lists and searches |
| `bs.references` | What a text or a commit says about an issue, and which of it somebody may see |
| `bs.templates` | Templates and forms for new issues and merge requests, read from the repository |
| `bs.board` | Columns and cards |
| `bs.merges` | Merge requests: opening, following branches, merging, updating, merging automatically |
| `bs.reviews` | Reviews, requests for them, comments at lines |
| `bs.protection` | Protected branches |
| `bs.statuses` | What checks say about commits |
| `bs.forks` | Forks |
| `bs.settings` | What a repository has and how it merges |
| `bs.hooks` | Webhooks and what they sent |

## Rights

Four actions of `bs.access` are new. An archived repository refuses the last three, and the reading of a hidden one is hidden, as always.

| Action | Needs | Scope of a token | For |
|---|---|---|---|
| `ReadIssues` | Read | `read:issue` | Issues, comments, labels, milestones, board |
| `Discuss` | Read, and an account | `write:issue` | Opening an issue, commenting, reacting, and changing, closing or reopening what one wrote oneself |
| `ManageIssues` | Write | `write:issue` | Labels, milestones, assignees, the board, pins, locks, and the issues and comments of others |
| `Propose` | Read, and an account | `write:repository` | Opening a merge request and reviewing one |

- Merge requests are read with `ReadRepository` at `pulls` and with `ReadIssues` at `issues`, as in Forgejo. Merging, updating a branch and deleting it are `WriteRepository` on the repository of that branch.
- The author of a merge request may edit, close and reopen it.
- Deleting an issue needs `AdminRepository`; deleting a comment, its author or `ManageIssues`.
- A locked issue takes comments only from those who have `ManageIssues`.
- If a part is off (`has_issues` and so on), its addresses answer 404 to everybody, and its rows stay.
- **One repository never tells about another.** A list, count or search over several repositories has `bs.access.repositories_with_visible_issues` or `visible_repositories` in its `WHERE`. What names an issue, commit or fork of another repository is left out for whoever may not read that one, also from counts, and never says that something was left out.

## Issues

**Numbers.** Issues and merge requests share one count for each repository, in `issue_numbers`. A number is never given again, also not after a deletion.

**Text** is Markdown, at most 65,536 bytes, and a title at most 255 characters on one line. It is stored as it was typed and rendered on the server for whoever looks, by `pkg/markdown`. The result is not cached across people, because what `owner/name#4` links to depends on who looks.

**Editing.** `issues.version`, `timeline.version` and `line_comments.version` go up with each change of the text. A change may name the version it was made from, and gets 409 with the code `outdated` if there is a newer one. So two people never overwrite each other without noticing. The text before goes into `revisions`, which everybody may read who may read the issue. In the API a change without a version overwrites, as in Forgejo, and the revision is there to undo it.

**Deleting** an issue or a comment hides it at once and purges it after 30 days. Until then whoever may delete it can bring it back. With a merge request that is purged go the refs that lead to its commits.

**Closing** has a reason: `done`, `not-planned` or `duplicate`. An issue that is closed by a commit or merge request says by which.

**Changing from another service.** Whoever has a transaction open calls the functions of `bs.issues` that are not in its service: `begin`, `edit`, `close`, `reopen`, `note`. They write the timeline and the event, move the card and read the references. They do not ask about rights, the caller does. Only `begin` asks whether somebody may set labels, assignees, a milestone or a date. Deleting a label or a milestone is noted in each issue that had it.

**Timeline.** `timeline` has everything that happened to an issue or merge request, in order. `detail` is JSON:

| `kind` | `detail` |
|---|---|
| `comment` | none, the text is in `body` |
| `closed` | `{"reason"}`, and `"commit"` and `"repository"`, or `"issue"`, if something closed it |
| `reopened` | |
| `renamed` | `{"from", "to"}` |
| `labelled`, `unlabelled` | `{"label": id, "name", "color"}` |
| `assigned`, `unassigned` | `{"account": id}` |
| `milestone` | `{"from": id or null, "from_title", "to": id or null, "to_title"}` |
| `due` | `{"from", "to"}`, milliseconds or null |
| `locked`, `unlocked`, `pinned`, `unpinned` | `{"reason"}` for the first |
| `pushed` | `{"old", "new", "forced", "version", "commits": number or null}` |
| `head-deleted`, `head-restored` | `{"branch", "commit"}` |
| `base-changed` | `{"from", "to"}` |
| `draft`, `ready` | |
| `review` | `{"review": id}` |
| `review-requested`, `review-unrequested` | `{"account": id}` |
| `review-dismissed`, `review-restored` | `{"review": id, "reason"}`, `{"review": id}` when a dismissal is undone |
| `merged` | `{"method", "commit", "onto", "by_hand"}` |
| `auto-merge`, `auto-merge-ended` | `{"method"}`, `{"reason"}` |

References from elsewhere are not in the timeline: they are found in `issue_references` when somebody looks, because each person may see different ones.

**References.** `#4`, `!4` (the same), `owner/name#4` and addresses of this server. Before one of them, `close`, `closes`, `closed`, `fix`, `fixes`, `fixed`, `resolve`, `resolves` and `resolved` close the issue: when a commit with that sentence reaches the default branch, or when a merge request with it in its title or text is merged into the default branch. It works only within one repository, or if whoever pushed or merged may close the issue in the other one. Nothing in blocks or spans of code counts. `@name` and ids of commits become links too.

**The labels of a template** go to every issue that is made with it. Whoever maintains the repository wrote them there, so it does not matter whether the author may set labels. The server reads them from the template itself, and nobody can add others that way.

**Templates** come from the default branch: `.forgejo/`, `.gitea/`, `.github/`, `docs/` and the top, as Forgejo documents, `issue_template` and `ISSUE_TEMPLATE/*.md`, `.yaml` forms, `config.yaml`, and the template for merge requests. A broken one is named with its mistake to those who may write, and does not get in the way of others. The first of these directories with issue templates counts, so that a repository can keep what it has for another forge. Answers to a form become a heading for each question with the answer below it. The server checks what is required, numbers and options. It leaves `regex` to the browser, because an expression from a stranger could take for ever.

## Board

- Each repository has one board. Before anybody changes it, it shows three columns that are not stored yet: To do, In progress, Done.
- Every open issue without a card is in the list "Not on the board", which is not a column. Merge requests can have cards too.
- **A move names neighbours, not positions.** `{"column", "after": issue or null, "before": issue or null}`. The server places the card in one transaction, against what is there at that moment. If `after` is still in the column, the card goes right behind it. Otherwise, if `before` is, right before it. Otherwise at the end. So two people who move cards at once both succeed, no card is lost, none is there twice, and both see the same order.
- `place` has gaps of 65,536. If there is no room between two cards, the column is numbered anew in the same transaction.
- One column can be the one for what is done: closing moves a card there, and moving a card there closes its issue. A merge request cannot be merged or closed that way, so its card just moves. Reopening moves the card to the first column.
- The interface says before it happens that a move closes an issue. How it learns of others' changes is in [WEB.md](WEB.md#the-board).
- Deleting a column needs another one for its cards, if it has any.
- **Gitea's `projects` are this board.** A repository has exactly one project, whose id is that of the repository. Its columns, issues and moves are those of the board, with the same rules. A second project, deleting it, projects of accounts and organisations, and workflows are refused with an error that says why.

## Merge requests

A merge request is an issue (`is_merge`) with a row in `merge_requests`.

**The commits stay in the base repository.** `refs/pull/<number>/head` leads to the present head, and `refs/blood-source/heads/<number>/<version>` to each head there was. So nothing is lost if the branch or the fork goes, or if somebody forces a push. Clients see and can fetch the first; the second ones are hidden like all of `refs/blood-source/`. `refs/pull/` is not in the table `refs`: the server alone writes it, and `doctor` and `backup verify` compare it with `merge_requests.head_commit`. They also look for the earlier heads, which the entries `pushed` of the timeline name. After a start the server makes again what is missing, as long as the commits are there.

**Order.** Never is there a row whose commits are missing.
- A new head: objects first, then in one step of Git `refs/blood-source/heads/…` and `refs/pull/…`, then the rows. After a crash in between there is a ref too many, and the next look goes on from there.
- Opening: the number is only known with the row. So the objects come first, then a ref under `refs/blood-source/kept/` that keeps them from maintenance, then the rows, then the two refs.
- `merge_requests.checked_head` is written last. Whoever finds it different from `head_commit` makes sure of the refs first and lets the reviews follow. After each start all refs are compared once as well.

**Following a branch.** An event says that something happened in a repository, and `bs.merges.follow_repository` brings each merge request there up to date whose head or base branch moved: head, merge base, version, timeline, comments at lines, reviews, conflicts, merges made by hand. What is behind follows from comparing with the table `refs`, so it can be called at any time, and twice. The position in `event_consumers` moves after the work. The function for one merge request, `catch_up`, runs before a merge and before a merge request is shown, so nobody sees or merges an old state while the thread is behind.

**Whether it can be merged** is asked of Git, `git merge-tree --write-tree`, which works without files on the disk. The answer is kept in `merge_requests` together with the two commits it is for. It is `clean`, `conflict` with the paths, or `nothing` if there is nothing left to merge.

### Merging is one step

1. Rights, the state, the head that the client saw (`head_commit_id`), drafts, conflicts, and `bs.protection.check_merge`.
2. The new commits are made. No ref leads to them yet, so a crash here leaves nothing but objects that maintenance clears away.
3. A push is announced as for every change of a ref ([A push](GIT-AND-ACCOUNTS.md#a-push), step 3). In that same transaction a row goes into `merge_intents`: which merge request, which method, what the branch will be.
4. Git moves the base branch, only if it is still what it was. That is one step for Git.
5. The transaction that records this change in `refs`, `events` and `ref_changes` calls `bs.merges.settle`: it marks the merge request as merged, writes the timeline and the event, closes issues, moves cards and deletes the row of `merge_intents`.

So a merge request is merged exactly if the record says that its branch moved. If the server dies between 4 and 5, the comparison at the next start finds the moved branch and the open push, and does 5 then. If Git refused, 5 only deletes the intent. If somebody was faster in step 4, it begins again, ten times at most. With three, people who merged at the same moment got a 503 in `tests/merges/run.py`.

Not only a dead server can come between 4 and 5: a full disk does too, and then the same server goes on. A merge that takes longer than half a second makes whoever waits for it compare the repository, which finishes or forgets it. Without anybody waiting, the task that the merge asked for when it was announced does that, a quarter of a minute later. A merge that is really under way is left alone, because the server knows its own running pushes.

Deleting the branch afterwards is a change of its own. It does not happen to the default branch, if a rule is against it, or if another open merge request needs the branch. `DELETE` and `POST /api/blood-source/v1/repos/{owner}/{repo}/pulls/{index}/branch` delete it and bring it back later. It is lost if the server dies in between, and then the branch is still there: that can be repaired with one click.

**Methods.** `merge` (a merge commit, also if it could be fast-forwarded), `rebase` (each commit again on the base, without a merge commit), `rebase-merge` (that, and a merge commit), `squash` (one commit), `fast-forward-only`, and `manually-merged`, which only notes it. Rebasing makes the commits with `git merge-tree` and `git commit-tree`, one by one, with the author and date of each. Merge commits in between are refused for a rebase. The committer is whoever merges. If the settings say so, changes in the amount of blanks are no conflict (`-X ignore-space-change`, which `git merge-tree` has since 2.43).

`tests/merges/torment.py` kills the server and its Git at random moments of merges, and `tests/merges/full_disk.py` fills the disk page by page. Neither of them proves anything about a power cut.

**Automatically.** `auto_merges` says who wants it and how. `bs.merges.try_auto_merge` merges if it can now, in the name of that account and with its rights at that moment. Otherwise it answers what is missing, or that it cannot work any more. It is tried after each event in the repository, after a start, and now and then. Not only the checks that a rule asks for count: none of the head may be pending or have failed. It ends (`auto-merge-ended`) with a `reason`: `pushed` by somebody else, `base-changed`, `closed`, `cancelled`, `rights`, or `method` if the settings do not allow that any more.

**From a fork.** The commits are fetched from the directory of the fork into that of the base, before the row is written. Whoever opens it needs `ReadRepository` on both. If the fork is private and the base is not, its commits become visible to everybody who may read the base, so the interface says so before.

**Maintainers may edit.** If the author allowed it, whoever may write to the base may also push to that one branch of the fork, and update it. `bs.access` stays as it is: `bs.merges.may_push_to_head` decides, and only for this branch. Only the author can change this, and it counts only while the author may write to the fork: nobody gives away a right that they do not have.

## Reviews

- A review begins as `pending`, which only its author sees or can count. Submitting makes it a `comment`, `approve` or `changes`.
- Nobody approves or asks for changes on their own merge request. An agent counts as the person it belongs to, and the other way round: neither approves what the other proposes.
- The last review with a verdict counts for each account. Whether an approval counts for a protected branch is up to its rule.
- A push makes reviews of earlier heads stale. The rule says whether that dismisses or ignores them.
- **Comments at lines** keep the commits, lines and the piece of the diff for which they were written. If the lines changed or are gone, the comment is outdated: it stays, with its piece of the diff. The first comment begins a conversation, which can be resolved and taken up again by the author of the merge request, by whoever began it, and by whoever may write.
- **A place follows from where the comment was written and from the present diff, never from the place before.** `bs.reviews.follow_head` asks `git diff` what happened to the lines between the head of then and the head of now, or for the old side between the two merge bases, and whether the file is still in the diff. So it can run twice or at once, it does not matter which pushes it missed, and when the head goes back to what it was, so do the comments. `line_comments.placed_at` and `placed_base` say for which head and merge base `now_*` is right. Whoever reads conversations runs it first.
- Any line of a file that the merge request changes can be commented on, also one that the diff only shows when it is opened further. Not in files that are binary or larger than 2 MiB.
- An answer belongs to the review that the conversation began with. A comment without a review is one of its own, with the state `comment`. It does not end a request for a review, as any other review does.
- Numbers of comments at lines begin after 1,000,000,000,000. So they are never the number of an entry in the timeline, and an address such as `issues/comments/{id}` can tell them apart.
- If the last verdict of an account is dismissed, it has none. An approval before it does not come back.
- A review that was submitted cannot be deleted, only dismissed: by administrators, and by its author.
- A comment that is deleted can come back for 30 days. If others answered it, an empty place stays where it was. A conversation of which nothing is left is only shown to those who can still bring something of it back.

## Protected branches

`bs.protection.check_push` runs with the lock of the repository, in the step where every push and every change by the API is announced. So HTTP, SSH, the API and the interface cannot differ. A merge is not a push: `check_merge` has its own rules and runs before.

- The rule for a branch is the one with its exact name, otherwise the pattern with the smallest `priority`. `*` stands for anything but `/`, `**` for anything.
- A protected branch cannot be deleted, and a push cannot force it, unless the rule says so.
- `applies_to_admins` off means that whoever has `Admin` can merge all the same, and the interface asks before. Pushes follow the rule for everybody.
- Creating a branch that a pattern protects needs the right to push to it.
- **The API knows the rules of Forgejo and Gitea together.** Who may delete the branch and who may merge past the rule are lists like the others. `apply_to_admins` (Forgejo) and `block_admin_merge_override` (Gitea) are the same switch, and two different values in one request are an error.
- Pushing, forcing, deleting, merging, approving and merging past the rule each have who may: nobody, whoever may write, or those in a list. Deleting and merging past the rule begin with nobody. Forcing needs the right to push too.
- A role in a list includes the roles above it. An agent needs to be allowed itself, and its person too.
- **Protected files** cannot be changed by a push, whoever pushes. **Unprotected files** can be changed also by those who may not push, if the push changes nothing else and neither creates nor forces the branch. What counts is the difference between before and after, for a new branch the one from where it left the default branch.
- Renaming a branch deletes one name and creates another, and both rules hold. Making another branch the default changes no branch.
- A switch for something that is not enforced (code owners, signed commits, deploy keys in lists, merge queues) is refused by its name with 422. A rule that seems to protect and does not is worse than none.
- **Checks of commits**: the last 100 reports for each commit and context stay, for at most 1000 contexts of a commit. Older ones are deleted when a new one comes.

## Forks

**A fork is a copy.** Git can share objects between repositories (`objects/info/alternates`), but then packing or deleting the original can take objects away that only the fork still needs, and each of maintenance, purge, backup, restore and transfer would have to know about the other. One mistake there loses data. Disk space is cheaper. Only what branches and tags lead to is copied, not what the original keeps for itself.

- Whoever may read a repository can fork it: to themselves, or to an organisation where they may create repositories. Once for each owner.
- A fork of a private repository is private for ever (`stays_private`), and so are its forks. Being made public is refused.
- If a public repository becomes private, forks that exist stay as they are: what is in them was public. Nobody sees any more where they come from unless they may read the original.
- Deleting the original changes nothing in a fork. Purging it ends the link.
- "Sync" brings a branch of the fork up to the same branch of the original, if that loses nothing. It is a push of whoever asks. If the original is private and the fork public, nothing is copied. If both are private, the fork stays private from then on.
- While files are copied, `maintenance.lock` is held shared, as by a backup. So nobody deletes a pack or the original in the middle. Copying needs as much free space as the original has, and 100 MB more.
- Whether the original can be read, and whether it is private, is asked again in the transaction that writes the row.

## Webhooks

`bs.hooks` reads the events, writes down what has to be sent, and sends it. `Hooks` is its service, for the API and for pages.

- **What is sent** is decided in the transaction that moves the consumer `hooks` in `event_consumers`. It writes the payload into `webhook_payloads`, once for all webhooks that get the same, a row into `webhook_deliveries` for each webhook, and a task `webhook.deliver` for each row. So a crash loses no delivery, and can only send one twice, with the same `X-Gitea-Delivery`.
- **A payload says what is there when it is made**, which is moments after the event. What was deleted until then comes without its words. Git is asked before the transaction, never in it. If it cannot say what a push brought, the push is sent without its commits.
- **A webhook hears only of what happens after it was made or switched on again** (`since_event`). Of a push of many refs, the first 100 are told, and the log of the server says so.
- **Signed** with HMAC-SHA-256 in `X-Hub-Signature-256`, `X-Forgejo-Signature`, `X-Gitea-Signature` and `X-Gogs-Signature`, and with HMAC-SHA-1 in `X-Hub-Signature` for old receivers. Always over the JSON, also when it is sent as a form or in the address.
- **Tried again** after 1 and 5 minutes, half an hour, 2, 6 and 12 hours if there was no answer or one that is not 2xx. So there are seven tries. Then it counts as failed, and people can repeat it: that is a new delivery with an id of its own that names the first (`repeats`). The log keeps the last 100 for each webhook, for 30 days at most. What waits is never deleted.
- **Not tried again:** an internal address, a secret that cannot be decrypted, and a webhook that was switched off meanwhile. The log has the reason.
- **Limits:** 5 seconds to connect, 10 seconds in all, and 8 KB of the answer are kept. Two at once for each host. A host that did not answer is left alone for 30 seconds, and then gets one at a time until it answers, so that it does not hold up the others. What waits for that loses none of its tries.
- **Internal addresses are refused**: loopback, link-local, private, shared (100.64/10), multicast, reserved, and all of these inside IPv6. The name is looked up when a webhook is saved and again before every try. Every address in the answer is checked, and the connection goes to one that was checked, so DNS that changes its mind in between changes nothing. Redirects are not followed. The log shows them as failed, with where they would have led. `webhooks.allowed_hosts` in the configuration names hosts and networks that are allowed all the same.
- **Slow receivers keep nobody waiting.** Of the six threads that send, a host gets two, the webhooks of one owner three, and all hosts that are new or were slow the last time five. A host that did not answer rests for 30 seconds. Looking up names has places too: 16 are kept for the server itself, such as for signing in through a provider, and of the 24 for webhooks one owner gets four, because the system can take a minute to give up on a name and cannot be interrupted. A try that found no place is not counted.
- **The payload has only what belongs to the repository of the webhook, or what everybody may read.** Whoever may set up a webhook may read all of that. A fork or a source branch in a repository that not everybody may read is not named, and `repository.forked` with a private fork is not sent at all. Accounts look as they do to strangers.
- **Secrets are encrypted** with AES-256-GCM and the key in `<data>/secret-key`, which the first start makes. The backup has that file. It protects a copy of the database alone, not one of the whole data directory. They are never shown again. This holds for the header `Authorization` too, which goes away when only the address changes.
- **One JSON for each thing.** Issues, merge requests, comments and reviews look in a payload as the API answers them to a stranger. `bs.web` has the shapes (`issue_shapes.blood`, `pulls.blood`, `reviews.blood`), and `bs.hooks` has none of its own.
- **Our own words.** Forgejo 17.0.5 and Gitea 28.5.0 send nothing for these, so receivers may ignore them:
  - `repository` with `transferred` (`changes.owner.from`, `changes.full_name.from`) and `restored`. Whoever had the repository before a transfer hears nothing of it, because it is not theirs any more.
  - `pull_request_comment` with `resolved` and `unresolved` for a conversation.
  - A review with `dismissed` and `undismissed`, with the whole review in `dismissed_review`. A dismissed approval is sent as `pull_request_comment`, not as `pull_request_approved`: some receivers look at that word alone, and would take it for an approval.
- **Not sent, because receivers have no word for it:** changed settings, restored issues and comments, and changed texts of reviews. A draft that becomes ready is an `edited` merge request.
- **Compared with real servers.** `tests/hooks/steps.py` does what people do with a repository, step by step. `tests/hooks/run.py` checks what comes of each step. `tests/hooks/compare.py record forgejo` (or `gitea`) plays the same steps on that server in Podman, and `compare.py with forgejo` prints what differs. It does not run in CI.

The pages are in the settings of each place: [WEB.md](WEB.md#webhooks).

Whoever administers a repository sets up its webhooks, and sees their log also while it is archived. Those of an organisation belong to its owners, those of a person to that person, and those of the server to its administrators. One place can have 50. A test sends a push of the newest commit. For an organisation, a person or the server, it is one of the repository there that was pushed to last, and without any repository there is nothing to test.

## Events

Written in the transaction of the change, with the number of the issue row in `issue`, and `number`:

`issue.opened`, `.edited`, `.closed`, `.reopened`, `.deleted`, `.labels`, `.assignees`, `.milestone`, `.undeleted`, `.commented` (`entry`), `.comment-edited`, `.comment-deleted`, `.comment-undeleted`, and the same for `merge.`, plus `merge.pushed` (`old`, `new`), `merge.merged`, `merge.review-requested` (`account`, `asked`: true or false), `merge.reviewed` (`review`), `merge.review-dismissed` (`review`, `dismissed`: true or false), `merge.conversation` (`line`, `resolved`), `merge.draft`, `merge.ready`. Besides: `status.created` (`commit`, `context`, `state`), `repository.forked` (`fork`, which not everybody who reads the original may know of), `protection.changed`, `settings.changed` (`changed`), `webhook.changed`. A comment at a line has `line` instead of `entry`, and the text of a review `review`. `merge.comment-restored` (`line`) says that one came back.

`.edited` has `from_title` or `from_body` if they changed, and for a merge request `from_base`. Labels, assignees and milestones have `added` and `removed`, as numbers. `.closed` has the `reason`, and `by_issue` if another issue or merge request closed it. `settings.changed` has `changed`, the names of the settings.

## Work in the background

Deliveries of webhooks, following branches and merging automatically are tasks: [BACKGROUND-WORK.md](BACKGROUND-WORK.md). All their state is in tables, everything can be done twice without harm, and nothing depends on what only the memory of `serve` holds. A webhook that is sent twice has the same delivery id.
