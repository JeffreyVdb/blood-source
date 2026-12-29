# Issues and merge requests: how they work

Decided for phase 4 on 2026-12-27. [ARCHITECTURE.md](ARCHITECTURE.md) says where code goes; this file says what the parts promise each other. The tables are in migrations 6 to 8 in `server/src/store/migrations/`, with a comment on each. [GIT-AND-ACCOUNTS.md](GIT-AND-ACCOUNTS.md) explains pushes, on which merging is built.

## Who does what

| Namespace | What |
|---|---|
| `bs.work` | What these services share: one `Failure`, and the database in words that fail with it |
| `bs.issues` | Issues, comments, labels, milestones, assignees, reactions, revisions, lists and searches |
| `bs.attachments` | Files that belong to these texts |
| `bs.references` | What a text or a commit says about an issue, and which of it somebody may see |
| `bs.templates` | Templates and forms for new issues and merge requests, read from the repository |
| `bs.board` | Columns and cards |
| `bs.merges` | Merge requests: opening, following branches, merging, updating, merging automatically |
| `bs.reviews` | Reviews, requests for them, comments at lines |
| `bs.protection` | Protected branches |
| `bs.statuses` | What checks say about commits |
| `bs.forks` | Forks, and repositories made from a template |
| `bs.starters` | Which files of a template are filled in, and with what. Text in, text out |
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

- The table is about the whole repository. A team can also give rights for issues, merge requests and the board one by one, see [Who may do what](GIT-AND-ACCOUNTS.md#who-may-do-what). The board then needs `ReadProjects` or `WriteProjects`, and shows only the cards whose kind somebody may read. Moving a card to a column that closes it needs `ManageIssues` for it as well.
- Merge requests are read with `ReadMerges` at `pulls` and with `ReadIssues` at `issues`, as in Forgejo. Both need the right to read the code. Merging, updating a branch and deleting it are `WriteRepository` on the repository of that branch.
- The author of a merge request may edit, close and reopen it.
- Deleting an issue needs `AdminRepository`; deleting a comment, its author or `ManageIssues`.
- A locked issue takes comments and reactions only from those who have `ManageIssues`. Everybody can still take back a reaction of their own.
- **Who can be asked for a review, or assigned**, must not tell who else can read a private repository. Whoever may write there hears it. Everybody else can only name the owner, members that they can see, and people who already said or did something there. All others get the same answer as a name that does not exist. That somebody runs the server is told to administrators of the server only.
- If a part is off (`has_issues` and so on), its addresses answer 404 to everybody, and its rows stay.
- **One repository never tells about another.** A list, count or search over several repositories has `bs.access.visible_conversations`, `repositories_with_visible_merges` or `visible_repositories` in its `WHERE`. What names an issue, commit or fork of another repository is left out for whoever may not read that one, also from counts, and never says that something was left out.

## Issues

**Numbers.** Issues and merge requests share one count for each repository, in `issue_numbers`. A number is never given again, also not after a deletion.

**Text** is Markdown, at most 65,536 bytes, and a title at most 255 characters on one line. It is stored as it was typed and rendered on the server for whoever looks, by `pkg/markdown`. The result is not cached across people, because what `owner/name#4` links to depends on who looks.

**Editing.** `issues.version`, `timeline.version` and `line_comments.version` go up with each change of the text. A change may name the version it was made from, and gets 409 with the code `outdated` if there is a newer one. So two people never overwrite each other without noticing. The text before goes into `revisions`, which everybody may read who may read the issue. In the API a change without a version overwrites, as in Forgejo, and the revision is there to undo it.

Revisions are never deleted while their issue exists, so the only limit is how fast they grow: in an hour, a person and all their agents together may replace 1,000 texts or 8 MiB of text, whichever they reach first. Each revision still names the account that made the edit. After that a change answers 429 with `edited-too-often` and `Retry-After`. New comments and everything else go on.

**Deleting** an issue or a comment hides it at once and purges it after 30 days. Until then whoever may delete it can bring it back. With a merge request that is purged go the refs that lead to its commits.

**Closing** has a reason: `done`, `not-planned` or `duplicate`. An issue that is closed by a commit or merge request says by which.

**Dependencies.** `issue_dependencies` says which issue or merge request waits for which other one, also in another repository. The API has them under `dependencies` and `blocks`, the pages in `links`.

- Adding or removing one needs `ManageIssues` or `WriteRepository` where the one that waits is, and reading the other one. At most 100 on each side.
- While one of them is open, an issue cannot be closed as `done`, nor can a merge request be closed: 412 with `dependencies-open`. The same holds on the board. `not-planned` and `duplicate` work all the same, because nobody is going to do it then. A commit or merge request that would close it leaves it open.
- A merge request that waits is held back like by a rule of its branch: whoever may merge past the rule may merge past this too, and an order to merge automatically waits. Closing the last one tries that order again.
- **What somebody may not read does not exist for them:** it is in no list, no count and no timeline, and it does not hold them back. `updated_at` tells that something happened, so a link changes it only between two issues, or two merge requests, of one repository: everybody who may read the one may read the other.
- Nothing can wait for itself in a circle, as far as whoever adds the link may read. What is deleted counts too, since it can come back. A circle through something hidden is not refused, since the refusal would tell of it, and neither is one behind the first 10,000 that are looked at. So there can be circles, and nothing may depend on there being none: whatever follows links ends all the same, and one of the circle can always be closed as `not-planned`, or lose its link.
- `repository_settings.has_dependencies` turns it off for what waits in that repository. Then the addresses are 404, nothing is held back, and nothing is deleted.
- There is no event and no webhook for it, because neither Forgejo nor Gitea has one.

**Time.** `spent_times` has entries: who, on what, how long, and when. `stopwatches` has at most one row for each account, `issues.estimate` how long it should take. All in seconds.

- Adding needs `ManageIssues` or `WriteRepository` in that repository, or only `Discuss` if `only_writers_track` is off. Whoever administers the repository can add for somebody else who may write there. The estimate needs what a due date needs.
- Whoever may read an issue sees all of its times, since the timeline tells of them anyway.
- An entry has 1 second to 366 days, and one account at most 1,000 entries on one issue. So no sum can overflow.
- People remove their own entries, and whoever administers the repository any. The timeline keeps how long they were.
- Starting the stopwatch somewhere else stops it and adds its time there. A token that is not good for the other place gets 409 with `stopwatch-elsewhere`, so that nobody loses time by it. If the person themselves may no longer add time there, the stopwatch is dropped.
- Our pages say in `began` which stopwatch they stop or throw away. If another one was started since, that one goes on, and the answer is 409 with `outdated`. Without `began` the addresses mean the one that runs, as in the APIs of Forgejo and Gitea.
- Whoever closes or merges stops their own stopwatch there, and its time is added. If they have 1,000 entries already, it goes on.
- `repository_settings.tracks_time` turns it off. Then the addresses are 404, and what was written down stays.
- There is no event and no webhook for it, because neither Forgejo nor Gitea has one.

**Another tracker.** `trackers` has a row for a repository whose issues are somewhere else: its address, how the address of an issue is made, and what in a text is one (`bs.settings`, `tracker.blood`).

- With such a row `has_issues` is 0, so the issues here are as if they were switched off. Both change in one transaction. Nothing is deleted. Labels and milestones stay for merge requests.
- An issue is `#12`, `ABC-12`, or what a regular expression finds. In texts, titles of merge requests and messages of commits it becomes a link, in the pages that show them whole. Whoever may not read the issues of the repository gets no such links and does not learn the address.
- With numbers, `#12` always means the other tracker, also in commits. So it closes nothing here. `!12` is still a merge request, and `owner/name#12` something on this server.
- Addresses begin with `http://` or `https://` and a host. A port, if given, is a number from 1 to 65535. A fragment after `#` is allowed. In the address of an issue, `{user}`, `{repo}` and `{index}` stand behind the host, and what replaces them is encoded, so that a text cannot choose where a link leads.
- Finding links has 0.1 seconds for the whole page, from the first search. Each text gets at most 500 links across all its Markdown stretches. The subject and body of a commit count together. A regular expression has at most 255 bytes and skips lines of more than 2,000 bytes. What is left stays text.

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
| `dependency-added`, `dependency-removed` | `{"issue": id}`: this one waits for that one. Only for those who may read it |
| `blocks-added`, `blocks-removed` | `{"issue": id}`: that one waits for this one. The same |
| `time-added` | `{"time": id, "account", "seconds", "at", "stopwatch": whether it comes from one}` |
| `time-removed` | `{"account", "seconds"}` |
| `estimate` | `{"from", "to"}`, 0 for none |

References from elsewhere are not in the timeline: they are found in `issue_references` when somebody looks, because each person may see different ones.

**References.** `#4`, `!4` (the same), `owner/name#4` and addresses of this server. Before one of them, `close`, `closes`, `closed`, `fix`, `fixes`, `fixed`, `resolve`, `resolves` and `resolved` close the issue: when a commit with that sentence reaches the default branch, or when a merge request with it in its title or text is merged into the default branch. It works only within one repository, or if whoever pushed or merged may close the issue in the other one. Nothing in blocks or spans of code counts. `@name` and ids of commits become links too.

**The labels of a template** go to every issue that is made with it. Whoever maintains the repository wrote them there, so it does not matter whether the author may set labels. The server reads them from the template itself, and nobody can add others that way.

**Templates** come from the default branch: `.forgejo/`, `.gitea/`, `.github/`, `docs/` and the top, as Forgejo documents, `issue_template` and `ISSUE_TEMPLATE/*.md`, `.yaml` forms, `config.yaml`, and the template for merge requests. A broken one is named with its mistake to those who may write, and does not get in the way of others. The first of these directories with issue templates counts, so that a repository can keep what it has for another forge. Answers to a form become a heading for each question with the answer below it. The server checks what is required, numbers and options. It leaves `regex` to the browser, because an expression from a stranger could take for ever. There it runs beside the page, in a worker, and is ended after two seconds. Then the answer counts as fitting.

## Files at issues and comments

`bs.attachments`, tables `attachments` and `attachment_uses`. The files themselves are in [the store of large files](LARGE-FILES.md#the-store), each once.

- **Two ways.** The pages upload a file first and write its address `/attachments/{uuid}` into the text. The API of Forgejo and Gitea attaches it to an issue or comment that is there, and nobody has to name it in the text: then it is *listed* below. Reviews and comments at lines take files by their address.
- **In the Markdown of a text, `/attachments/{uuid}` is an attached file**, also behind the address of this server, as a link or as an image. Every other address with a slash at its start is a path in the repository. In a README there are no attached files.
- **Whoever may read one of the texts that use a file may see the file, and nobody else.** To know the address is not enough. In a review that is not sent yet, only its author sees it. A token needs the right that reading the text needs: `read:repository` for reviews and comments at lines, `read:issue` for issues and all other comments, and either of them for the text of a merge request or an upload of one's own that no text uses. One text is enough. What one may not see answers the same bytes as what does not exist, for every address and every token. So a text cannot bring a file to people either: when somebody writes the address of a file that they cannot see, it stays an address that leads nowhere.
- **An upload that no text uses** is seen only by whoever uploaded it, and by their agents. After a day it is marked, and seven days later it goes, unless a text used it meanwhile. The step that deletes asks again.
- **Earlier versions of a text keep their files**, because everybody can read those versions. So taking the address out of a text does not delete a file. A review that is not sent yet has no earlier versions: a file that its author takes out again is no part of it, and nobody else ever sees it.
- **Deleting a file** is for whoever uploaded it and for those with `ManageIssues`. It is gone from all texts at once, and can come back for 30 days. Whoever may only change the text can take away a file of somebody else that is listed below it, and only there. If an earlier version of the text has it, it stays with that version. If the text itself names it, the answer is 422 with the code `attachment-in-text`: the text has to be edited. When an issue, a comment or a repository is deleted, its files are hidden with it. They come back with it, and go when it goes for good. A text can change while its file is deleted: if it still names the file, it has it again once the file is back.
- **It is sent so that nothing in it can run here.** The type is what the first bytes prove, never what the name says: an HTML page is plain text. A policy forbids scripts and everything from elsewhere, also in an SVG. What is neither text nor a picture is a download.
- **Limits:** 100 MB for a file and 5 GB for all files of one person with their agents ([CONFIGURATION.md](CONFIGURATION.md#settings)), 50 files at one text, with those listed below it, and 200 of one person that no text uses yet. Uploads share their places and their free space on the disk with Git LFS.
- **Downloads are counted**, but not a picture that a page shows, a part of a file, or a small copy.
- **Something else with files** gets a column of its own in `attachment_uses`, as [releases](RELEASES-AND-TOPICS.md#files) have. The rest stays as it is.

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
- Opening: the number is only known with the row. First the rows are written in a transaction that is taken back, so everything that can be refused is refused before Git has anything. Then the objects come, then a ref under `refs/blood-source/kept/` that keeps them from maintenance, then the rows, then the two refs. If the rows are refused after all, because somebody was faster, that ref goes again. Its name is known to this one opening only, so nobody else can need it. If the database itself fails, it stays: the rows may be there.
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

**By hand.** `manually-merged` moves nothing, but it closes issues and counts as a merge. So it needs everything that the rule of the branch asks of a merge, except being up to date: the base branch has the commits already. The commit has to be in the base branch, and it has to have the head in it or come after the point where the two branches parted. Anything older was there before the merge request, so it cannot have merged it.

**Closing issues.** A merge closes the issues that its title and text name behind a word such as `closes`, with the rights of whoever merged, as they are at that moment. If it came with a token, that token has to be good for it: with `write:issue`, and for that repository. Otherwise the merge happens and the issue stays open. `pushes.token_id` keeps which token it was, so this also holds when the server dies between Git and the record. A text can keep a reference to an issue that its editor may not read, because removing it would lose something. But only somebody who may read that issue can make the text close it.

`tests/merges/full_disk.py` leaves selected amounts of space for a merge and checks recovery of Git and its database record. This cannot simulate a power cut.

**Automatically.** `auto_merges` says who wants it and how. `bs.merges.try_auto_merge` merges if it can now, in the name of that account and with its rights at that moment. Otherwise it answers what is missing, or that it cannot work any more. It is tried after each event in the repository, after a start, and now and then. Not only the checks that a rule asks for count: none of the head may be pending or have failed. It ends (`auto-merge-ended`) with a `reason`:

| `reason` | What happened |
|---|---|
| `pushed` | Another account pushed to it, or the same one with a token that the order did not come with |
| `edited` | An account other than the one that asked for the merge changed the title or the text. This includes writers and the requester’s agents, and the requester’s own tokens other than the one the order came with. The words determine the commit message and which issues close with the requester’s rights |
| `draft` | It became a draft |
| `base-changed`, `closed`, `cancelled` | As the words say |
| `rights` | Whoever gave the order may not merge any more, or their account is disabled |
| `token` | They gave it with a token, and that is revoked or has ended |
| `method` | The settings do not allow that way of merging any more |
| `transferred` | The repository belongs to somebody else now |

An order that came with a token never does more than the token could do at the moment of merging: `auto_merges.token_id` says which one it was, and its scopes and repositories are asked again, also before the branch is deleted. An order that somebody gave in the interface does not end when they sign out, or when their session runs out: closing the browser is no change of mind. It ends when their account is disabled or loses the right.

**From a fork.** The commits are fetched from the directory of the fork into that of the base, before the row is written. Whoever opens it needs `ReadRepository` on both. What else it takes is in the next section.

### Commits between repositories

Commits go from one repository into another when a merge request from a fork is opened, when it follows its branch, when that branch is updated from the base or brought back, and when a fork is synced. All of these call `bs.repositories.pass`, and nothing else may copy. A test looks for that in the source. Making a fork is the only exception, because it makes the second repository.

`pass` asks two questions, each time and with the rights of that moment:

1. **May whoever this is for read the commits where they are?** For following a branch that is the author of the merge request, because it was the author who proposed it.
2. **Can more people read the other repository?** That means that the source is private and the target is public. Two private repositories count as alike, although different people read them: whoever may read the one can carry a copy into the other by hand. If more people can, somebody who may write to the source must have agreed, and must still be able to write there.

It asks before copying, and again before refs make the commits visible, with the lock of the target or in the transaction that writes the row. Changing who may read a repository needs that lock and a transaction too. The commit is always chosen before the first question, so what is copied is something that could be read when it was asked.

**A merge request that may not follow its branch is paused.** It stays open with the commits that it has, and those can still be reviewed and merged: everybody who may read the base has seen them. The page says why, and the API says it in `head.paused` of the [brief](AGENT-ACCESS.md#one-request-for-each-question):

| Code | Why |
|---|---|
| `head-private` | The fork is private and the base is not, and nobody agreed |
| `head-stays-private` | The commits come from a private original. Nobody here can agree for its owner |
| `head-unreadable` | The author may not read the fork any more |
| `head-not-followed` | One of these, for somebody who may not read the fork. They do not learn that there is a private repository |

It goes on by itself as soon as the reason is gone.

**Agreeing.** Whoever may write to the private repository can agree when they open the merge request, or later on its page: `PUT /api/blood-source/v1/repos/{owner}/{repo}/pulls/{index}/shared-head`, and `DELETE` to take it back. `merge_requests.shared_by` says who did. Taking it back stops what comes next. What was shown stays shown. It also ends when the fork is made private, in that same transaction, and when whoever agreed may not write there any more. Each change is an event, `merge.head-shared`.

At `/api/v1`, opening one from a private fork into a public repository is refused with `head-private`. Programs that were written for other servers do not know that there is anything to agree to, so a yes from them would mean nothing. Our own address takes `share_head: true`.

**A base that becomes public later** publishes what was proposed to it, as it publishes everything else it has.

**After the update to migration 0010** nobody has agreed yet. Open merge requests from private forks into public repositories stay open and can be merged. New commits come once somebody agrees.

### What stays readable

Taking something back here does not make it secret again:

- After a **forced push** or a **deleted branch**, the old commits stay for 30 days, and those that a merge request had stay as long as the merge request does. Whoever may read the repository and knows the id can fetch them, and the merge request shows them.
- **Closing** a merge request, or deleting its fork, changes nothing about its commits in the base.
- Making a repository **private** does not reach the forks of others, clones, or merge requests that already have its commits.
- **Editing** an issue, a merge request, a comment or a review keeps the earlier versions, and everybody who may read it can read those. The interface says so where one edits.

If a password got in, change it.

**Maintainers may edit.** If the author allowed it, whoever may write to the base may also push to that one branch of the fork, and update it. `bs.access` stays as it is: `bs.merges.may_push_to_head` decides, and only for this branch. Only the author can change this, and it counts only while the author may write to the fork: nobody gives away a right that they do not have.

## Reviews

- A review begins as `pending`, which only its author sees or can count. Submitting makes it a `comment`, `approve` or `changes`.
- Nobody approves or asks for changes on their own merge request. An agent counts as the person it belongs to, and the other way round: neither approves what the other proposes.
- The last review with a verdict counts for each account. Whether an approval counts for a protected branch is up to its rule.
- A push makes reviews of earlier heads stale. The rule says whether that dismisses or ignores them.
- **A verdict is for one base branch**, the one in `reviews.base_branch`. What somebody approved was the difference to that branch. If the merge request goes into another one, the review is stale, and an approval does not count at all, whatever the rule says. If it goes back, the approval counts again. A wish for changes goes along: another base branch does not answer it.
- **Comments at lines** keep the commits, lines and the piece of the diff for which they were written. If the lines changed or are gone, the comment is outdated: it stays, with its piece of the diff. The first comment begins a conversation, which can be resolved and taken up again by the author of the merge request, by whoever began it, and by whoever may write.
- **A place follows from where the comment was written and from the present diff, never from the place before.** `bs.reviews.follow_head` asks `git diff` what happened to the lines between the head of then and the head of now, or for the old side between the two merge bases, and whether the file is still in the diff. So it can run twice or at once, it does not matter which pushes it missed, and when the head goes back to what it was, so do the comments. `line_comments.placed_at` and `placed_base` say for which head and merge base `now_*` is right. Whoever reads conversations runs it first.
- Any line of a file that the merge request changes can be commented on, also one that the diff only shows when it is opened further. Not in files that are binary or larger than 2 MiB.
- An answer belongs to the review that the conversation began with. A comment without a review is one of its own, with the state `comment`. It does not end a request for a review, as any other review does.
- Numbers of comments at lines begin after 1,000,000,000,000. So they are never the number of an entry in the timeline, and an address such as `issues/comments/{id}` can tell them apart.
- If the last verdict of an account is dismissed, it has none. An approval before it does not come back.
- A review that was submitted cannot be deleted, only dismissed: by administrators, and by its author.
- A comment that is deleted can come back for 30 days. If others answered it, an empty place stays where it was. One that was deleted before its review was sent does not come back once it is sent: its words and files are gone then, and only the empty place stays if the review itself has an answer to it. A conversation of which nothing is left is only shown to those who can still bring something of it back.

## Protected branches

`bs.protection.check_push` runs with the lock of the repository, in the step where every push and every change by the API is announced. So HTTP, SSH, the API and the interface cannot differ. A merge is not a push: `check_merge` has its own rules and runs before.

- The rule for a branch is the one with its exact name, otherwise the pattern with the smallest `priority`. `*` stands for anything but `/`, `**` for anything.
- A protected branch cannot be deleted, and a push cannot force it, unless the rule says so.
- `applies_to_admins` off means that whoever has `Admin` can merge all the same, and the interface asks before. Pushes follow the rule for everybody.
- Creating a branch that a pattern protects needs the right to push to it.
- **The approval of whoever pushed the newest version** can be left out (`ignore_pusher`). Otherwise somebody could add something to the merge request of another and approve it alone. It is off unless somebody switches it on, and an agent counts as its person. If nobody knows who pushed, nobody is left out. If a job pushed the newest version, one extra approval is needed instead, because whoever let it push may be among those who approve.
- **Rules are asked twice.** Git takes a while to say whether files are protected or the branch is up to date. So the transaction that announces the merge reads the rule, the reviews, the checks and the rights once more. If the rule is another one now, everything is asked again.
- **The API knows the rules of Forgejo and Gitea together.** Who may delete the branch and who may merge past the rule are lists like the others. `apply_to_admins` (Forgejo) and `block_admin_merge_override` (Gitea) are the same switch, and two different values in one request are an error.
- Pushing, forcing, deleting, merging, approving and merging past the rule each have who may: nobody, whoever may write, or those in a list. Deleting and merging past the rule begin with nobody. Forcing needs the right to push too.
- A role in a list includes the roles above it. An agent needs to be allowed itself, and its person too.
- **Protected files** cannot be changed by a push, whoever pushes. **Unprotected files** can be changed also by those who may not push, if the push changes nothing else and neither creates nor forces the branch. What counts is the difference between before and after, for a new branch the one from where it left the default branch.
- **Signed commits only** (`require_signed`): every commit that the branch gets needs a signature that says for certain who made it, see [Signed commits](GIT-AND-ACCOUNTS.md#signed-commits). It holds for pushes, forced ones too, and for changes through the API, whoever makes them. A new branch is asked for the commits that the default branch does not have, and in an empty repository for all. What the branch had before is not looked at.
- For a merge it holds for all commits of the merge request, whatever the method. A squash would hide who made them. What the server makes itself, it signs. If it cannot, it refuses, and only a fast-forward is left. Whoever may merge past the rules can do that here too.
- Checking signatures has 30 seconds for at most 1,000 distinct new commits (1 MiB each, 256 MiB together) across all branches of a push. A commit shared by several counts once. A merge has the same limits. Beyond them the commits have to come in smaller parts.
- Renaming a branch deletes one name and creates another, and both rules hold. Making another branch the default changes no branch.
- A switch for something that is not enforced (code owners, merge queues) is refused by its name with 422. A rule that seems to protect and does not is worse than none.
- **Deploy keys** that may write count among "whoever may write". Where some are listed, a switch of its own lists all of them at once, for pushing and for forcing. They never delete a protected branch by a list, merge or approve.
- **Checks of commits**: the last 100 reports for each commit and context stay, for at most 1000 contexts of a commit. Older ones are deleted when a new one comes. What Actions report, the server writes itself (`bs.statuses.report`), without an account. Nobody else can report under a context that a run of that commit uses.

## A rule that changes

**Once a change of a rule has its answer, no ref changes any more that the new rule forbids.** That holds for branches and tags, and on every way: pushes over HTTPS and SSH, those of runs and deploy keys, files, branches and tags of the API, and merges.

- A push asks the rules while it holds the lock of the repository, and is noted as allowed (`Underway.allow`) before it lets go. Git changes the refs only after that, without the lock.
- A change of a rule goes through `bs.pushes.between_changes`. It holds off new pushes, waits until no allowed one is left, and writes the rule with the lock of the repository. So each push has asked either before, and then it is over when the rule is written, or afterwards, and then it hears the new rule.
- **Nobody can hold up whoever tightens a rule.** What is waited for is only Git, changing refs. Everything that a client sends has arrived before a push asks, and nothing that Git says is passed on before it is over. A push that is still being uploaded has not asked, and is not waited for. That takes long only with very many refs: 1,500 new ones took up to 37 seconds on a busy machine. After a minute the change of the rule answers 503 and has changed nothing.
- Pushes that come meanwhile wait for the same moment, up to ten seconds, as they do for another push to the same ref.
- **Rights that are taken away** are asked for again in the step that allows the push, by then for the last time. Taking them away waits for nobody: a change of refs that was allowed a moment before still ends.
- After a kill, the next server ends every Git of the one before (`bs.vcs.take_leash`) before it changes any rule.

`tests/protection/run.py` (`Tightening`) holds a change at a gate between the question and the refs, on each of these ways, and tightens the rule meanwhile.

## Protected tags

`check_push` asks the rules for tags too, for creating, moving and deleting, on every way there is, releases included ([RELEASES-AND-TOPICS.md](RELEASES-AND-TOPICS.md)).

- A rule has a pattern and those whom it lets through. Everybody else is refused, whoever administers the repository included: they can list themselves, and then everybody who may see the rules sees it. A rule that lists nobody lets nobody through.
- Where several rules fit a tag, it is enough to be listed in one of them. So `v*` for nobody and `/^v[0-9]+$/` for the release team go together.
- Deploy keys cannot be listed. An agent needs to be listed itself, and its person too.
- A pattern is compared byte by byte with the name as Git has it. Capitals count, and nothing is normalised: `café` written with one character for the é and with two are two names. Characters that change the direction of writing are refused in new patterns.
- In a name, `*` stands for anything, also for `/`. Between two `/` stands a regular expression: characters, `.`, `[...]`, `\d \w \s` and their opposites, groups, `|`, `* + ? {2} {2,} {2,5}`, `^` and `$`. What only looks like a count, such as `{02}`, `{,3}` or `{`, is refused, because others read it as text. It fits if it is found anywhere in the name.
- **Every pattern ends after a limited number of steps.** `bs.regex` never tries a second way through a text: the time is bounded by the length of the name times the size of the expression. A pattern has at most 255 bytes, an expression 1000 parts, a repository 50 rules, and one push may take 50 million steps in all of them, those with `*` included. A step is one comparison: a set such as `[a-cx]` counts as many as it has entries. It is counted while it is done, so a push ends within the limit and not behind it, and is then refused and told why. A push of 1000 tags against 50 of the most expensive rules was refused after less than a second on the machine of the tests, and other answers did not wait for it (`tests/keys/run.py`).

## Forks

**A fork is a copy.** Git can share objects between repositories (`objects/info/alternates`), but then packing or deleting the original can take objects away that only the fork still needs, and each of maintenance, purge, backup, restore and transfer would have to know about the other. One mistake there loses data. Disk space is cheaper. Only what branches and tags lead to is copied, not what the original keeps for itself.

- Whoever may read a repository can fork it: to themselves, or to an organisation where they may create repositories. Once for each owner.
- A fork of a private repository is private for ever (`stays_private`), and so are its forks. Being made public is refused.
- If a public repository becomes private, forks that exist stay as they are: what is in them was public. Nobody sees any more where they come from unless they may read the original.
- Deleting the original changes nothing in a fork. Purging it ends the link.
- **A transfer** keeps issues, merge requests and settings, but nothing that rests on trust in the people of the former owner. Roles go from the lists of the rules, because they mean the members of one organisation. A list that becomes empty means nobody, never everybody. Orders to merge automatically end. Authors who let maintainers push to their fork had others in mind, so that is switched off on open merge requests. Webhooks stay, except those in the next section.
- "Sync" brings a branch of the fork up to the same branch of the original, if that loses nothing. It is a push of whoever asks. If the original is private and the fork public, nothing is copied. If both are private, the fork stays private from then on.
- Forks and templates share two places and a queue of eight. Each person, including their agents, can have one request in either. A fork has 60 seconds in all, from waiting for a place through copying and recording its refs. A full queue or an expired deadline answers 503.
- Before a copy starts, its fresh storage key goes into `purges` with `created_at = -1`. Maintenance skips these keys. Recording the repository removes the entry in the same transaction. A failure or the next start after a crash hands the key to normal deletion, which checks again for a repository and for backups.
- While files are copied, `maintenance.lock` is held shared, as by a backup. So nobody deletes a pack or the original in the middle. Copying needs as much free space as the original has, and 100 MB more.
- Whether the original can be read, and whether it is private, is asked again in the transaction that writes the row.

## Templates

A repository that is marked as a template can be the beginning of others. The new one gets what somebody chooses, and is on its own after that: it is no fork, and nothing leads back but an event in the log.

| What | Who may take it | What happens to it |
|---|---|---|
| Files | Whoever may read the code | Those of the default branch, as one commit by whoever asks, signed by the server. Nothing of the history comes along, and nothing of what is left out: only the objects that the new commit needs are copied. Of Git LFS, the files that this commit names, also those that were pushed a moment before |
| Labels | Whoever may read issues or merge requests | Those of the repository, not those of its organisation |
| Rules for branches and tags | Its administrators | With the same owner, as they are. With another one, all lists of people and roles are empty, and that means nobody |
| Webhooks | Its administrators, because an address can be a secret by itself | Without secret and authorization header. One that had any is switched off until somebody enters it again: the receiver would otherwise get calls that it cannot check |

Issues, merge requests, collaborators, teams, settings, deploy keys, the secrets, variables and runners of Actions, and everything else are never copied. Workflows do not run for the first commit.

- **Private stays private.** What comes from a private template can only be public if whoever asks may write to the template. For everybody else the new repository is private for ever, as a fork is (`stays_private`), and a template that has to stay private passes that on.
- **All rights are asked twice:** before the work, and in the transaction that writes the rows. So are the name, and whether it is still a template.
- **Nothing is there by half.** The files are written beside, synced and moved into place, and then everything goes into the database at once. The next start removes an unfinished copy, as with a fork. It runs in the request, as forking does.
- **It has 60 seconds** for everything together: waiting for its turn, comparing, filling in, Git, looking for large files, and the database. Once they are over, it stops at the step where it is, and deletes what it made. Each person makes one at a time, and their agents count as they do. The whole server makes two at once, and eight more people can wait.
- An archived template can still be used.

**Filling in names.** The file `.forgejo/template` or `.gitea/template` has one pattern in each line. The first of the two that is there counts, and the new repository gets neither. `*` and `?` stand for anything but `/`, `**` for anything, and `[a-z]`, `{a,b}` and `\` work as usual. `#` begins a comment. In files that fit a pattern, the variables below are filled in, and also in their paths. Files that fit no pattern stay as they are, byte for byte. After a line `[exclude]`, patterns name files that the new repository does not get. `[expand]` goes back to filling in.

| Variable | Is |
|---|---|
| `REPO_NAME`, `REPO_OWNER` | The new repository and its owner |
| `REPO_DESCRIPTION`, `REPO_LINK`, `REPO_HTTPS_URL`, `REPO_SSH_URL` | Its description, `/owner/name`, and the addresses for cloning |
| `TEMPLATE_NAME` and so on | The same of the template |
| `YEAR`, `MONTH`, `DAY`, `MONTH_ENGLISH` | The day in UTC: `2026`, `03`, `09`, `March` |

`REPO_NAME`, `REPO_OWNER`, `TEMPLATE_NAME`, `TEMPLATE_OWNER` and `MONTH_ENGLISH` also have the endings `_SNAKE`, `_KEBAB`, `_CAMEL`, `_PASCAL`, `_LOWER`, `_UPPER` and `_TITLE`. A variable is written `$REPO_NAME` or `${REPO_NAME}`. `$$REPO_NAME` keeps `$REPO_NAME` as a text, and unknown ones stay as they are. What is filled in is not looked at again.

Binary files and what a link points to are not filled in. Submodules stay as they are named.

**Limits.** The file has at most 64 KiB, with 100 patterns of 255 bytes, each with up to 32 alternatives. At most 1,000 files are filled in or left out, of at most 1 MiB each and 64 MiB together after filling in, in a template of at most 100,000 files. These changes may touch up to 4,096 directories, including the root and all parents of both old and new paths. Comparing all paths with all patterns may take 1,000,000,000 steps, which is counted before anything is written. A step is one letter of a path at one place of a pattern where it can be. A pattern that begins with other letters than the path costs one step, and only many patterns with several `**` come near the limit. With or without the file, the new commit may have at most 1,000 distinct Git LFS pointers, counted by hash and size, and the work has to finish in 60 seconds. The disk needs as much free space as the template has, and 100 MB more. What is wrong with a template is said with its line or file, and nothing is made.

## Webhooks

`bs.hooks` reads the events, writes down what has to be sent, and sends it. `Hooks` is its service, for the API and for pages.

- **What is sent** is decided in the transaction that moves the consumer `hooks` in `event_consumers`. It writes the payload into `webhook_payloads`, once for all webhooks that get the same, a row into `webhook_deliveries` for each webhook, and a task `webhook.deliver` for each row. So a crash loses no delivery, and can only send one twice, with the same `X-Gitea-Delivery`.
- **A payload says what is there when it is made**, which is moments after the event. What was deleted until then comes without its words. Git is asked before the transaction, never in it. If it cannot say what a push brought, the push is sent without its commits.
- **A webhook hears only of what happens after it was made or switched on again** (`since_event`). Of a push of many refs, the first 100 are told, and the log of the server says so.
- **A webhook lives as long as its maker may have it**, also for a test or a repeat by hand. It tells an address that somebody chose everything that happens. If they lose the right to administer the place, by a change of their role, a transfer, or because their account is disabled or deleted, it is switched off in the same transaction. The settings say why (`off_because`: `maker`), and what still waited is not sent. The same holds for webhooks of organisations, and it is asked again before each delivery. Whoever switches it on again or changes its address answers for it from then on. Getting the right back does not switch it on. Webhooks that the command line made, or whose maker is not known, have nobody to ask about and stay.
- **Signed** with HMAC-SHA-256 in `X-Hub-Signature-256`, `X-Forgejo-Signature`, `X-Gitea-Signature` and `X-Gogs-Signature`, and with HMAC-SHA-1 in `X-Hub-Signature` for old receivers. Always over the JSON, also when it is sent as a form or in the address.
- **Tried again** after 1 and 5 minutes, half an hour, 2, 6 and 12 hours if there was no answer or one that is not 2xx. So there are seven tries. Then it counts as failed, and people can repeat it: that is a new delivery with an id of its own that names the first (`repeats`). The log keeps the last 100 for each webhook, for 30 days at most. What waits is never deleted.
- **Not tried again:** an internal address, a redirect, a secret that cannot be decrypted, and a webhook that was switched off meanwhile. The log has the reason.
- **Limits:** 5 seconds to connect, 10 seconds in all, and 8 KB of the answer are read. Two at once for each host. A host that did not answer is left alone for 30 seconds, and then gets one at a time until it answers, so that it does not hold up the others. What waits for that loses none of its tries.
- **Internal addresses are refused**: loopback, link-local, private, shared (100.64/10), multicast, reserved, and all of these inside IPv6. The name is looked up when a webhook is saved and again before every try. Every address in the answer is checked, and the connection goes to one that was checked, so DNS that changes its mind in between changes nothing. Redirects are not followed. The log shows them as failed, with where they would have led. `webhooks.allowed_hosts` in the configuration names hosts and networks that are allowed all the same.
- **Slow receivers keep nobody waiting.** Of the six threads that send, a host gets two and an owner three. Of the five turns available to new or slow hosts, the fifth goes to an owner without a turn. The sixth goes to an owner without a turn too, and is for hosts that answered in under three seconds three times in a row. One slow or missing answer resets that count. A delivery without a turn keeps its place in the log and waits without spending a try. A host that did not answer rests for 30 seconds. Looking up names has places too: 16 are kept for the server itself, such as for signing in through a provider, and of the 24 for webhooks one owner gets four, because the system can take a minute to give up on a name and cannot be interrupted. A try that found no place is not counted.
- **The payload has only what belongs to the repository of the webhook, or what everybody may read.** Whoever may set up a webhook may read all of that. A fork or a source branch in a repository that not everybody may read is not named, and `repository.forked` with a private fork is not sent at all. Accounts look as they do to strangers.
- **An answer is kept only if the request had nothing secret in it.** A receiver can repeat what it got, in any form, so nobody looks for secrets in an answer. With a header `Authorization`, or a query in the address, the log has the status, the size and the time, and no headers and no content, and the reason of a failure is in our own words, without the address of a redirect. For services that is always so. `is_hidden` says it in our API, and in the one of Forgejo and Gitea the headers and the body are empty. It is decided from the request as the log has it, both when an answer is kept and when it is shown. So it holds for what older versions kept too, whatever became of the webhook since.
  - The signature of our own payload does not count as a secret. It is good for exactly this payload, which stands beside it in the log, as the signature itself does, and nobody can sign another one with it. With it, most webhooks would lose their answers, which people need to find mistakes.
  - A token in the path of an address cannot be told from a path. Whoever may see the log sees that address too.
- **What was sent** is in the log up to 64 KB, with a line that says how long it was. A repeat never sends that text: the message is made again from the payload, which is kept whole.
- **Secrets are encrypted** with AES-256-GCM and the key in `<data>/secret-key`, which the first start makes. The backup has that file. It protects a copy of the database alone, not one of the whole data directory. They are never shown again. This holds for the header `Authorization` too, which goes away when only the address changes.
- **One JSON for each thing**, and [chats get a sentence made from it](#chats-packagist-and-sourcehut). Issues, merge requests, comments and reviews look in a payload as the API answers them to a stranger. `bs.web` has the shapes (`issue_shapes.blood`, `pulls.blood`, `reviews.blood`), and `bs.hooks` has none of its own.
- **Our own words.** Forgejo 17.0.5 and Gitea 28.5.0 send nothing for these, so receivers may ignore them:
  - `repository` with `transferred` (`changes.owner.from`, `changes.full_name.from`) and `restored`. Whoever had the repository before a transfer hears nothing of it, because it is not theirs any more.
  - `pull_request_comment` with `resolved` and `unresolved` for a conversation.
  - A review with `dismissed` and `undismissed`, with the whole review in `dismissed_review`. A dismissed approval is sent as `pull_request_comment`, not as `pull_request_approved`: some receivers look at that word alone, and would take it for an approval.
- **Not sent, because receivers have no word for it:** changed settings, restored issues and comments, and changed texts of reviews. A draft that becomes ready is an `edited` merge request.
- **Compared with real servers.** `tests/hooks/steps.py` does what people do with a repository, step by step. `tests/hooks/run.py` checks what comes of each step. `tests/hooks/compare.py record forgejo` (or `gitea`) plays the same steps on that server in Podman, and `compare.py with forgejo` prints what differs. It does not run in CI.

### Chats, Packagist and SourceHut

Slack, Discord, Telegram, Microsoft Teams, Matrix, DingTalk, Feishu, WeCom, Packagist and the builds of SourceHut are webhooks like the others: the same tables, limits, tries, log and checks of the address. Only what is sent differs.

**None of them was tried with the real service.** They follow the public documentation of each, as it was in December 2026, and the tests have receivers that answer what it says. If one does not work, the log of the webhook has the request, and the status or the code of the answer. The service itself says the rest.

| Kind | Needs | Sends |
|---|---|---|
| `slack` | The address of an incoming webhook. Slack fixes the channel, so `channel`, `username` and `icon_url` of other forges do nothing | `text` |
| `discord` | The address of a webhook; the number of a thread if wanted | `content`, with nobody allowed to be called and no previews |
| `telegram` | The token of a bot and the chat; a topic if wanted | `sendMessage` with `parse_mode` HTML |
| `msteams` | The address of a workflow that begins with a webhook | An Adaptive Card with blocks that read no Markdown |
| `matrix` | The address of the server, the id of the room, and a token | `PUT` of an `m.notice` |
| `dingtalk` | The address of a custom robot; the secret if it wants signatures | A `link` message |
| `feishu` | The address of a custom bot; the secret if it wants signatures | A `post` message |
| `wechatwork` | The address of a group robot of WeCom | A `text` message |
| `packagist` | The name of the account and its token; the address of the package, or else that of the repository is sent | `update-package`, for pushes only |
| `sourcehut_builds` | A token that may submit jobs; the manifest, by default `.build.yml`; who may see the build, by default nobody else | `submit` in GraphQL, for pushes only |

- **Three files.** `services.blood` knows what each kind needs, `news.blood` turns a payload into a sentence with links, and `letters.blood` writes that in the form of each service and reads its answer. The payload is stored as for the others, and turned into a message at each try, so what is repeated is made anew. The log shows what the last try sent, and with which status it came back. If the delivery ends later without another try, that stays, and the reason stands beside it.
- **Text of people is only ever text.** A title such as `@everyone` or `<!channel>` calls nobody: the signs of each service are escaped in its own way, an invisible character (U+2060) follows each `@`, and Discord and Matrix are told that nobody is meant. Control characters and those that change the direction of text go, line breaks become blanks, and long text is cut. **Nobody can put a link into a chat** with a title, a message, a name or a branch: many services make one of anything that looks like an address, so the invisible character also follows a colon, a dot before a letter, and a slash that begins a word, which Telegram reads as a command. Whoever copies such text copies it along. All links that there are lead to this server, or where a check points that somebody with write access set. They are only `http` and `https`, with everything unusual in them as `%`. Text is cut before it is escaped, and a line that does not fit is left out whole, so no sign is ever cut in two.
- **A token is encrypted like a secret, and never in the log.** Telegram has it in the address: the log says `bot(hidden)`. The same goes for signatures. A token stays with its address: whoever changes that has to enter the token again, or else an administrator could send the token of another one to a server of their own. Another kind takes nothing along.
- **The addresses of Slack, Discord, Teams, DingTalk, Feishu and WeCom are secrets themselves.** Whoever has one can write to the chat. They stay visible to those who may administer the webhook, as any address does.
- **A chat that hears of a private repository shows its titles and commits to everybody in it.** The page cannot know who that is.
- **An answer with 200 can be a refusal.** Several services answer so and say in the body what went wrong. The log has their code, with our own words for those that are known, and never theirs. So each kind has to say itself that it took the message: Slack with `ok`, Discord with the message that it made (we ask for it with `wait=true`), a workflow of Teams with 202, Matrix with the id of the event, SourceHut with the id of the job, the others with a field for it. Anything else, such as the page of a proxy or half an answer, has failed, and is not sent again, because it may have arrived. What they refuse with a status of 4xx is not tried again, except 408, 425 and 429. A code inside of the body can also mean "too much in a minute", so it is tried again, except for the codes of DingTalk, WeCom and Feishu that say that the token, the signature, the settings or the message are wrong.
- **Twice after a crash:** Matrix and DingTalk get the same id with every try, and leave out what they have. The others can show a message twice, and SourceHut can build twice.
- **Nothing to say, nothing sent.** The push that deletes a tag makes no message, because the event `delete` says it. A commit without a manifest starts no build, and the log says so.
- **SourceHut gets the manifest of the commit that was pushed**, with this repository at that commit in `sources` and the ref in `GIT_REF`. A source that is this repository keeps its address, over HTTPS or SSH, and only its commit changes. If the manifest does not name it, it is added: over HTTPS, or over SSH if it is private. SourceHut has to be able to clone it, so a private one needs a key in the manifest. A manifest can have 64 KB, its aliases can repeat 64 KB of text, and the whole request can have 256 KB. Beyond that nothing is sent, and the log says why. Manifests of eight projects at SourceHut had between 143 and 2,136 bytes in December 2026. The secrets of the account are given to a build only if somebody says so, because everybody who may push could read them.
- The messages are in English, as the answers of the API are.

The pages are in the settings of each place: [WEB.md](WEB.md#webhooks).

Whoever administers a repository sets up its webhooks, and sees their log also while it is archived. Those of an organisation belong to its owners, those of a person to that person, and those of the server to its administrators. One place can have 50. A test sends a push of the newest commit. For an organisation, a person or the server, it is one of the repository there that was pushed to last, and without any repository there is nothing to test.

## Events

Written in the transaction of the change, with the number of the issue row in `issue`, and `number`:

`issue.opened`, `.edited`, `.closed`, `.reopened`, `.deleted`, `.labels`, `.assignees`, `.milestone`, `.undeleted`, `.commented` (`entry`), `.comment-edited`, `.comment-deleted`, `.comment-undeleted`, and the same for `merge.`, plus `merge.pushed` (`old`, `new`), `merge.merged`, `merge.review-requested` (`account`, `asked`: true or false), `merge.reviewed` (`review`), `merge.review-dismissed` (`review`, `dismissed`: true or false), `merge.conversation` (`line`, `resolved`), `merge.draft`, `merge.ready`, `merge.head-shared` (`shared`: true or false). Webhooks do not send the last one. Besides: `status.created` (`commit`, `context`, `state`), `repository.forked` (`fork`, which not everybody who reads the original may know of), `repository.made-from-template` (`template`, for the log only: webhooks do not send it), `protection.changed`, `settings.changed` (`changed`), `webhook.changed`. Of Actions: `secret.changed`, `variable.changed` and `runner.changed`, which never have a value in them, `run.created` and `run.changed` (`run`, `number`, `state`, `result`), `job.changed` (`run`, `number`, `job`, `place`, `state`, `result`). Webhooks do not send those of runs and jobs yet. A comment at a line has `line` instead of `entry`, and the text of a review `review`. `merge.comment-restored` (`line`) says that one came back.

`.edited` has `from_title` or `from_body` if they changed, and for a merge request `from_base`. Labels, assignees and milestones have `added` and `removed`, as numbers. `.closed` has the `reason`, and `by_issue` if another issue or merge request closed it. `settings.changed` has `changed`, the names of the settings.

## Work in the background

Deliveries of webhooks, following branches and merging automatically are tasks: [BACKGROUND-WORK.md](BACKGROUND-WORK.md). All their state is in tables, everything can be done twice without harm, and nothing depends on what only the memory of `serve` holds. A webhook that is sent twice has the same delivery id.
