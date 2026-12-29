# The web interface: how it works

Decided for phase 3 on 2026-12-27. [ARCHITECTURE.md](ARCHITECTURE.md) says where code goes, [DESIGN.md](../DESIGN.md) how things look. This file says what the server and the interface promise each other. Whoever changes one side changes it here too.

## One page, one question

**The data for the page at an address is at `/api/blood-source/v1/page` followed by the same address**, with the same query. `/ada/engine/src/branch/main/lib` asks `/api/blood-source/v1/page/ada/engine/src/branch/main/lib`. So:

- Opening a page takes one question, not five. What a page shows first is all in that answer.
- Any link can be fetched before it is clicked, because its address says what to ask.
- The server can tell the browser to fetch the data together with the page, by a `Link: <...>; rel=preload; as=fetch` header, before any script runs.
- The status of the page is known: 404 for what does not exist, also for what one may not see. The HTML is 404 too for an account or a repository that does not exist or that one may not see, and for `/admin`. For something missing in a repository that one may see, such as a branch, a file or a commit, the HTML answers 200 and only its data 404: finding out would take a question to Git before the first byte of the page.
- After a rename the data answers 307. The interface follows, and corrects the address in the browser.

These answers are for our own interface and can change with it. Programs use `/api/v1` and the other addresses of `/api/blood-source/v1`. Changes (create, rename, delete and so on) use those too, not `/page`.

An answer is an object with `page`, the name of its kind, and what that kind needs. Every page of a repository has `repo`. Times are RFC 3339, ids are complete (40 or 64 characters).

```ts
interface Repo { id; owner; owner_kind: 'person'|'agent'|'organisation'; name; description; website; private; archived; template;
  empty; default_branch; object_format: 'sha1'|'sha256'; permission: 'read'|'write'|'admin'|'owner';
  clone_http; clone_ssh; branches: number; tags: number; pushed_at: string|null;
  has: { issues, merge_requests, board: boolean; tracker: string|null }; open: { issues, merge_requests: number } }
interface Point { kind: 'branch'|'tag'|'commit'; name: string; commit: string }   // name is the id for a commit
interface Person { name: string; account: string|null; agent: boolean }           // as the commit says, and whose address it is
interface CommitLine { id; subject; author: Person; authored_at; committer: Person; committed_at }
interface Entry { name; link?; kind: 'dir'|'file'|'program'|'link'|'submodule'; id; size?; large?: 'here'|'missing'; last?: number }
interface Tree { entries: Entry[]; total: number; last: CommitLine|null; last_commits: { complete: boolean; commits: CommitLine[] }|null }
interface Code { lines: string[]; marks: number[][] }
interface Readme { name; link; html: string|null; images: Image[] }               // null: too large, or not text
interface Image { src; width?; height?; pointer?: Pointer }                        // src as in the HTML. pointer: the server does not have the file
interface Pointer { sha256; size: number }                                         // of Git LFS
interface File { kind: 'file'|'program'|'link'|'submodule'; mode; id; size; what: 'text'|'empty'|'picture'|'binary'|'large'|'pointer'|'link'|'submodule';
  language; encoding; crlf: boolean; lines: number; open_end: boolean; picture: { format; width: number|null; height: number|null }|null;
  target: { text; link: string|null; kind; outside: boolean }|null; pointer: Pointer|null; address: string|null; code?: Code }
interface Range { first; lines; commit: number; original; before?: { commit; link } }
interface Licence { id; name; osi: boolean; fsf: boolean; about; versions; permitted: string[]; required: string[]; excluded: string[] }  // codes, see below
```

`web/src/api/shapes.ts` and `shapes-source.ts` have them in full.

What a licence means comes as codes, because answers have no language. The interface has the words, in `web/src/features/licence/rules.ts`. A code never gets another meaning, and new ones can be added.

| Field | Codes |
|---|---|
| `permitted` | `commercial`, `change`, `share`, `private`, `patents`, `in-others`, `later-licence` |
| `required` | `notice`, `notice-in-source`, `state-changes`, `notice-file`, `same-licence`, `same-licence-files`, `same-licence-library`, `same-licence-source`, `share-alike`, `network-source`, `service-source`, `share-or-rename`, `rename`, `attribution`, `no-claim`, `send-changes`, `protect-others`, `buy-for-more`, `licence-text`, `licence-text-or-link`, `describe-changes`, `changed-network-source` |
| `excluded` | `warranty`, `liability`, `trademarks`, `patents`, `endorsement`, `production`, `service`, `licence-keys`, `sell-alone` |
| `versions` | `unsaid`, `only`, `or-later`, `both`: whether later versions of a GNU licence count too. Empty for all other licences |

A **`Tree`** has at most 10,000 entries, and `total` says how many there are. `entry.last` is a place in `last_commits.commits`. `last_commits` and `last` are `null` when finding them took too long. `entry.link` is there only for a name that is not UTF-8, and is how its address is written.

**Code** is text, never HTML. `marks[i]` belongs to `lines[i]` and is flat: start, length, class, start, length, class… Start and length count UTF-16 units, as JavaScript does. The classes are 1 `kw`, 2 `ty`, 3 `at`, 4 `fn`, 5 `st`, 6 `nu`, 7 `co` from DESIGN.md. The interface makes elements out of it with `textContent`, so a file cannot bring markup along. An empty `marks` means plain text.

A **`File`** says what it is in `what`. Only `text` and `pointer` have `code`. A drawing (SVG) is `text` with a `picture`. Text is UTF-8, UTF-16 or Windows-1252, and `encoding` says which; anything else is `binary`. Files over 5,000,000 bytes or 200,000 lines are `large`. `link` beside a `path` is there only for a path that is not UTF-8, as for an entry. A link's `target.link` is null when it leads out of the repository (`outside`) or to nothing.

**Contents are read with `bs.files.read` and `bs.files.open`**, never from `bs.vcs` directly, because that is where pointers of Git LFS are recognised. `bs.files.behind` finds the file of a pointer.

**A file of Git LFS is shown as the file itself.** Its `File` has the size, kind and code of the real one, and `pointer` says that it is a large file. Only if the server does not have it, `what` is `pointer`, and `code` is the text of the pointer. In a `Tree` such an entry has `large` and the size of the real file. Links to it in our pages go to `media/`, never to `raw/`. Blame shows the lines of the pointer, because those are what commits changed.

**HTML** comes from the server in one place only: rendered Markdown, cleaned there. The interface puts it into the page through one component, `<Rendered>`, and nowhere else is `innerHTML` allowed (lint).

### Addresses with a branch and a path

`/src/branch/feature/x/lib/a.blood` does not say where the branch ends. The server decides: the longest existing branch or tag that fits. The answer has the `point` and the `path`, and the interface never guesses. The `/` in a name stays as it is; everything else is encoded (`encodePath` in `web/src/app/addresses.ts`).

| Address below `/{owner}/{repo}` | `page` | Beside `repo` |
|---|---|---|
| (nothing) | `home`, `empty`, or `without-code` for whoever may read other parts of the repository, but not the code | `point`, `Tree`, `commits` (number, or `null` if counting took too long), `readme` (or null), `licences: { known: id[], custom: { path, link }[] }` |
| `/src/{branch,tag,commit}/...` | `dir` or `file` | `point`, `path`, `link?`, and `Tree`, `readme`, or `file`, `last` (or `null` if it took too long), and for Markdown `html`, `images` |
| `/blame/{branch,tag,commit}/...` | `blame` | `point`, `path`, `link?`, `file`, `blame: { complete, ranges: Range[], commits: CommitLine[] }`, `null` while the server needs longer |
| `/raw/...`, `/media/...`, `/archive/...` | none | Files and archives, for browsers: see [untrusted content](#untrusted-content) |
| `/commits/{branch,tag,commit}/...`, `/graph` | `commits` | [Commits, diffs, branches and tags](#commits-diffs-branches-and-tags) |
| `/commit/{id}` | `commit` | the same |
| `/compare/{base}...{head}` | `compare` | the same |
| `/branches`, `/tags` | `branches`, `tags` | the same |
| `/generate` | `from-template` | For a template and whoever is signed in: `owners` and `owner` as at `/repo/create`, `may: { files, labels, administered }` for what they can take of it, `only_private` if the new one cannot be public. 404 if it is no template |
| `/licence` | `licence` | `point` or null, `licences: Licence[]`, `files: { path, link, reading: 'known'\|'custom'\|'empty', licences, text, complete }[]` |
| `/board` | `board` | `columns`, `unplaced`, `stored`, `editable`: see [The board](#the-board) |
| `/projects`, `/projects/...` | none | 307 to `/board`, as Forgejo's addresses of projects |
| `/issues/...`, `/labels`, `/milestones` | `issues` and others | [Issues, labels and milestones](#issues-labels-and-milestones) |
| `/wiki`, `/wiki/...` | `wiki` | [The wiki](#the-wiki) |
| `/wiki/raw/...` | none | Files of the wiki as they are, by the same rules as `/raw/...` |
| `/releases` | `releases` | `items` with their notes, 10 to a page, the last published first, drafts by when they were made, `latest`, `may_write` |
| `/releases/tag/{tag}` | `release` | `release`, `is_latest`, `may_write` |
| `/releases/new?tag=`, `/releases/edit/{tag}` | `new-release`, `edit-release` | `release` as it is typed, with its `version`, `assets`, the first 30 `deleted_assets` and `deleted_total`. For those who may write |
| `/releases/deleted?page=` | `deleted-releases` | `items` of the last 30 days, 30 to a page. For those who may write |
| `/actions/...` | `actions`, `workflows`, `run`, `job` | [Actions](#actions) |
| `/settings/...` | `settings` | `section`, `sections`, and what the section shows: see [Settings](#settings-and-administration) |

An issue and a merge request have `links: { waits_for: IssueLine[], blocks: IssueLine[] }`, or `null` if the repository does without dependencies. Only what whoever asks may read is in them.

Both also have `time`, or `null` if the repository does not write down time: `may`, `total`, `estimate`, `shares` for each person, the last 50 `entries`, and the `stopwatch` of whoever asks, with `began`, which says which one is meant, and the issue where it runs if that is another one. Lengths are in seconds.

The pages outside repositories are [below](#people-organisations-and-exploring), and settings and administration have [their own part](#settings-and-administration).

`repo.has` says which parts a repository has: `code`, `issues`, `merge_requests`, `board`, `wiki`, `releases`, `actions`. If the wiki is on another server, `repo.wiki_address` says where, and the tab leads there. `tracker` is the address of another tracker that has the issues, for whoever may read issues: the tab "Issues" leads there then. The tab of the board is there only with `board`, and its address answers 404 without it. The tab of Actions is there only with `actions`. The tab and addresses of releases work the same way with `releases`, except that readers see the tab only once a release is published. [`shapes-releases.ts`](../web/src/api/shapes-releases.ts) has the shapes, and `tag_state` says whether the tag of a release was moved or is gone.

The pages of releases are never kept, because they show drafts to those who may write. The first page of a repository names the latest release, which is in its key.

### The wiki

Every address has the same shape, [`shapes-wiki.ts`](../web/src/api/shapes-wiki.ts), and `view` says what it is about. [WIKI.md](WIKI.md) explains pages and titles.

| Address below `/{owner}/{repo}/wiki` | `view` |
|---|---|
| (nothing), `/{page}`, and `?rev={commit}` for an earlier version | `page` with `shown`, `sidebar`, `footer`, `images`; `empty` if there are no pages at all; `missing`; `file` for a file that is no page |
| `/_pages` | `pages` with `list`: all pages, each with its last change |
| `/_new`, `/{page}?action=_new` | `new` |
| `/{page}?action=_edit` | `edit` with `shown` and `text`. Without `text`, the page is too large for here, or no text |
| `/{page}?action=_revision`, `&skip=` | `history`, 100 changes at a time, across changes of the title. It is there for deleted pages too |

- A page that is not there answers 200 with `missing`, because the answer has the pages beside it. A wiki that somebody may not read, or that is off, answers 404 like a repository that is not there. `_new` and `_edit` answer what saving would to whoever may not write.
- `titles` has the first 500 pages by name, for the list beside a page, and `total` counts all.
- The editor sends the `sha` of the text that it began with. After 409 it shows what somebody else saved beside one's own text. If the page is gone, it offers to save a new one. What is typed stays in the browser until it is saved.

### Commits, diffs, branches and tags

The shapes are in [`shapes-history.ts`](../web/src/api/shapes-history.ts), each field with what it means. What they promise:

- **What takes long** is `null` at first, or `complete` is `false`: see [`?patient=1`](#fast-answers). A `diff` that is still `null` then takes more than 20 seconds or is too large, and the page says so.
- **`commits`** has 100 commits and `next: { at, skip, order }`, or `null` at the end. The next page is the same address with `?at=&skip=&order=`. `order` is `graph` or `date`, and a list stays in the one it began with: in the other one, commits would be missing or come twice. If the graph takes too long for the first page, the list begins by date, and the patient answer brings the graph. `at` stands for the tips that the list began with, so a push in between moves nothing. When they are gone, `changed` is `true` and the list has to begin again.
- With `graph: true` no parent comes before its child, whatever the dates say. `parents`, `refs` and `trunk`, the place of the default branch, are what the interface needs to draw. The server knows no lanes. `/graph` takes the 1,000 branches that changed last, and `branches` says how many it took.
- The history of a path has no graph and is in the order of dates. That of a file follows its renames: `path` in a commit is what it was called then.
- **`commit`**: everything of the message that is longer than 64 KB is cut, and `cut` says so. `subject_parts` and `body_parts` are there if something in them is an issue of another tracker: `{ text, href? }[]`, together the whole text. `title_parts` of a merge request is the same. They are found for each answer and never kept with a page. `signature` names the kind of a signature, and `signed` says what it is worth: `{ state, account? }`. In lists, `signed` is only there if it is certain. A page always says whose signature it is and never only "verified", because somebody else can be the author. Which key made a signature is kept, but whose key that is, is asked for each answer.
- **`checks`** of a commit is what ran for it, as at a merge request. The page asks again while something is still running.
- **`diff`** has the first 1,000 changed files of `total`. The `state` of each is `here` if its `hunks` are complete, `large` or `later` if they have to be asked for, `cut` if it is too large to be shown at all. A merge is compared with its first parent. `too_large: true` stands for more changes than anybody can compare here: then `files` is empty and no number means anything. `left_out` counts files whose paths are too long to be shown. `?w=1` ignores blanks.
- `hunks` have `signs`, `lines`, `marks` as in `Code`, and `words`, the changed parts of each line as start and length. Colours come from the whole file, so a comment that began far above is right.
- A file in Git LFS has `lfs: true` and the size of the real file. Its pointer is an ordinary file with hunks.
- **`compare`** has at most 300 `commits`, and `complete` is `false` if finding them took too long. It answers 200 also for names that do not exist: `point` is then `null` on that side. `merge_base` is `null` if there is no common history. With `...` it shows what `head` brought since the two parted, with `..` the difference between the two. Links of ours always have both names.
- **`branches`** and **`tags`** have 50 to a page, `?page=` and `?q=`. The default branch is first, then the last change decides. `apart` is `null` for the default branch and when counting took too long. `deleted` lists branches of the last 30 days, only for those who may write and on the first page: 20 to a page of their own, `?deleted=`, with `deleted_number` and `deleted_more`. `?q=` searches them too.

### The board

The shapes are in [`shapes-board.ts`](../web/src/api/shapes-board.ts). A page has the first 30 cards of each column, and `version`, which changes with everything that happens to a card of the column. What is further down, and "Not on the board", come from the addresses of the board in [COMPATIBILITY.md](COMPATIBILITY.md) as somebody scrolls.

- **The truth is what the server last said.** One's own moves lie above it as a list and are made again on every new answer (`features/board/model.ts`). So others' changes come in without undoing one's own, and a move that the server refuses goes back by being taken out of that list. `moves.ts` does what a move does, without a screen or a server, and by the same rules as the server.
- **Others' changes are asked for**: after each change of one's own, when the window gets the focus or can be seen again, and every 20 seconds while it can be seen. An unchanged page is a 304. There is no open connection for each reader.
- A new answer does not move what one looks at: lists are keyed by number, so elements, focus and scroll positions stay. A column that somebody scrolled down is loaded again as far as it was, and only if its `version` is another.
- Moves are sent one after the other, in the order in which they were made.
- `drag.ts` knows pointers and nothing of the board. A mouse drags once it has moved 5 pixels. A finger scrolls, unless it rests for 350 ms first or begins at the grip.

### Merge requests

`server/src/web/page/merges*.blood` answers these, and [`shapes-merges.ts`](../web/src/api/shapes-merges.ts) has every field. The addresses say `pulls`, because clients depend on them, and the interface says "merge request".

| Address | `page` | What is in it |
|---|---|---|
| `/user/waiting` | `waiting` | What somebody has to do, for people who are signed in: `reviews` that others want from them, `changes` and `checks` for their own merge requests that a reviewer asked changes for or whose checks failed, and `merges` and `issues` that are assigned to them. Each has its `total` and the 20 that changed last. One merge request can be in several. `offers` are the repositories that somebody wants to give them |
| `/pulls` | `all-merge-requests` | Merge requests of all repositories, for people who are signed in. `type` is `created_by`, `assigned` or `review_requested`; also `q`, `state`, `sort`, `page` |
| `/{owner}/{repo}/pulls` | `merge-requests` | `list`, the numbers of `open` and `closed` ones, and `filter` as for issues. `closed` counts merged ones too. `?asked=` is one more filter: whose review is waited for. Each line has its branches, `checks`, `review` and `conflict` |
| `.../pulls/new?base=&head=` | `new-merge-request` | Where it can go and come from (`into`, `from`), what it would bring (`commits`, `diff`), a `title` and `body` made of the commits, `problem` with the code of what is against it, `needs_sharing` if whoever opens it has to agree that others see the commits, and `existing`, the number of one that is open already. 401 for strangers |
| `.../pulls/{n}` | `merge-request` | `merge`, `text`, `timeline`, `talks`, `reviewers`, `checks`, `held`, `merging`, `may`. The number of an issue answers 307 to `/issues/{n}` |
| `.../pulls/{n}/commits` | `merge-request-commits` | `commits`. `complete` is `false` if finding them took too long |
| `.../pulls/{n}/files` | `merge-request-files` | `diff` as for a commit, and `talks`. `diff` is `null` if it is not there in time |

- **`/user/waiting`** answers the same question as `GET /api/blood-source/v1/waiting`, which is for agents and shorter ([AGENT-ACCESS.md](AGENT-ACCESS.md#one-request-for-each-question)). It is not `/waiting`, because an account can have that name already, and reserving it would hide its page and its repositories. See [Following](#following) for the header.
- **`merging`** says all that the box at the end shows: whether it fits (`fit`, with the files of `conflicts`), which `obstacles` there are with their numbers and names, which `ways` whoever asks can use, with the title and message that the server would write, and what they may do with the branch. The page decides nothing about rights. `ways` is empty for those who may not merge.
- **`merge.head.paused`** has the code of why the merge request does not follow its branch at the moment, or is empty. `merging.may_share_head` and `may_unshare_head` say whether whoever asks can agree to go on, or take that back. [Commits between repositories](ISSUES-AND-MERGE-REQUESTS.md#commits-between-repositories) has the rules.
- **`may_delete_after`** is false where the branch would stay anyway: it is the default one, another merge request needs it, or whoever merges may not write to the fork. A rule for that branch can still keep it.
- **`held`** is a change from outside whose runs wait for somebody to approve them: which workflow files it changes, and the runs. `paths` is what Git could say, or `null`: the first 100, and `more` counts the others. `unknown` is true as soon as Git could not say it for one of the runs from outside. It is `null` for everybody who may not approve.
- **`talks`** has the reviews that were sent, all conversations at lines, and `pending_review`, which only its author gets. A conversation has the lines as they were (`hunk`), and in `now` where they are in the present diff. That is `null` once they changed. Accounts are names, and `people` has the rest of them.
- With the merge requests of a repository switched off, all of these are 404, also for its owner.

### Following

**Waiting shows what needs you now. Notifications tell you what changed in the conversations and repositories you follow.** Marking one read leaves the work in `/user/waiting`. Each of the two pages says so in one sentence and links to the other. The bell in the header has the unread count and leads to `/notifications`.

The pages are in `web/src/features/following` and `web/src/features/notifications`. They use these answers of the API. Nothing of them goes into the shared cache of rendered pages: the head of a repository asks for its star and watch by itself, after the page. Below, `R` means `/api/v1/repos/{owner}/{repo}`. All lists use `page`, `limit` and `X-Total-Count`.

- The repository already has `stars_count` and `watchers_count`. A signed-in reader gets `starred` (boolean), `stars`, `watchers` and `watch` from `GET /api/blood-source/v1/repos/{owner}/{repo}/following`. Send `PUT` there with either or both of `starred` and `watch`. The answer has the new state. Offer `all` for everything, `participating` for what concerns me (the default) and `none` for nothing. Only `all` adds to the count. The choice of `none` takes precedence over a conversation subscription. It keeps earlier choices for when you turn notifications back on.
- `GET R/stargazers` and `GET R/subscribers` give accounts. `GET /api/v1/user/starred` and `GET /api/v1/user/subscriptions` give repositories. Replace `user` with `users/{username}` for somebody else. Show a link to sign in for a visitor, and distinguish an empty list from a failed request.
- An issue or merge request uses `GET R/issues/{index}/subscriptions/check`. Show Leave when `subscribed`, Subscribe otherwise. `ignored` means you left or muted the repository. Send `DELETE` to leave and `PUT` to join at `R/issues/{index}/subscriptions/{user}` with your own login. Read the state again. `reason` says why: `author`, `comment`, `mention`, `assign`, `review_requested`, `subscribed`, `watching` for the whole repository, `left`, `muted` for a repository with `none`, or `null` for somebody who has no part in it. In a muted repository the page offers no Subscribe, because it would change nothing. Without leaving, writing, being assigned, getting a review request or a mention brings you in automatically. `GET R/issues/{index}/subscriptions` lists participants and explicit subscriptions, excluding those who left.
- `GET /api/v1/notifications/new` gives `new`, the number unread. Hide the badge at zero. Poll with the last ETag in `If-None-Match` or the last `Last-Modified` in `If-Modified-Since` when present. A 304 leaves the answer alone. Never put this count or a personal choice in a shared page. Clear private state on sign-out or a change of account.
  `features/notifications/unread.ts` asks once a minute, only while the page can be seen, and again when somebody comes back to it. After a failure it waits twice as long each time, up to 15 minutes. It sends `Blood-Source-Account`, so a tab of the account before gets 412 instead of a number, and forgets what it had.
- `GET /api/v1/notifications` or `GET R/notifications` gives unread and pinned threads, newest first. Use `all=true` for everything, repeated `status-types` (`read`, `unread`, `pinned`), `subject-type` (`issue`, `pull`, `repository` for releases), and `since` or `before` in RFC 3339. Each has `id`, `url`, `updated_at`, `unread`, `pinned`, `reason` (`author`, `comment`, `mention`, `assign`, `review_requested`, `subscribed` or `watching`), `repository` with `id`, `name`, `full_name`, `private`, `url`, `html_url`, and `subject` with `type`, `title`, `state`, `url`, `html_url` and the latest comment links when available. Link to `subject.html_url`. A 404 on a thread means to drop it and refresh the count.
- `GET /api/v1/notifications/threads/{id}` gets one. Send `PATCH` there with `to-status=read` (default, also unpins), `unread`, `unpinned` (keeps unread as it is) or `pinned`. Pinning marks it read. A new event keeps the pin. `PUT` to either list marks all matching threads read and keeps pins. Use `last_read_at` to stop at a time. The page sends the opaque `Blood-Source-Through` header of its list as `through`, so newer events and later deliveries stay unread. On the pinned tab it also sends `status-types=pinned`. On 205 refresh the list and count. Keep the old state and show the error if a change fails, including when a limit is reached.

### Actions

`server/src/web/page/actions.blood` answers these, and [`shapes-actions.ts`](../web/src/api/shapes-actions.ts) has every field. Runs, jobs, logs and who may do what are in [ACTIONS.md](ACTIONS.md).

| Address below `/{owner}/{repo}` | `page` | What is in it |
|---|---|---|
| `/actions` | `actions` | 30 runs to a page, the newest first. `?workflow=`, `?branch=`, `?event=`, `?state=`, `?by=` and `?page=` choose among them. Also what one can choose from, and how many runs wait for approval |
| `/actions/workflows` | `workflows` | Each workflow: whether it is on, still there and free of mistakes, whether it can be started by hand, and its schedules with their last and next time. A schedule without a next time is paused |
| `/actions/runs/{n}` | `run` | The run, all its `attempts`, why it waits, its jobs with what each one needs, annotations, summaries, artifacts. For a run that waits for approval also what the change does to workflows (`touched`): the first 100 `paths` and how many `more` there are, a `diff` of the first 20 whose `total` counts all, and `hidden` with each of `paths` that is not in it and why (`many`, `slow`, `busy`, `large`, `unknown`). `?attempt=` shows an earlier attempt |
| `/actions/runs/{n}/jobs/{place}` | `job` | The same run and jobs, but not the other attempts, the steps of one of them, and where its log is. `#L12` and `#L12-L20` lead to lines |

- **Lines of a log that are damaged** say so in their place, `[lines 5 to 9 are damaged]`, with the numbers of the page. The text of the log has the same words. Nobody asks for them a second time.
- **Where Actions are off** these answer 404 for everybody. The switch is under settings.
- **None of these answers is kept** in the cache of rendered pages, and neither are the pages of commits and merge requests: states change without a push, so the key of the cache would not change. An unchanged answer is still a 304.
- **A summary** is Markdown that a job wrote. `pkg/markdown` renders it on the server like every other text of strangers. Annotations and lines are text and nothing else.
- **States are asked for again** every few seconds while something runs and the page can be seen (`look-again.ts`). A tab in the background asks nothing.
- **The log** (`features/actions/log.ts`) comes from `actions/jobs/{id}/lines`, 500 lines at a time, and only for what is in sight. The page never holds more than some 100 rows, whatever the length of the log. `rows.ts` computes which. While a job runs, one request waits for new lines, only as long as the page can be seen. If the server has no place for it, it answers at once with `again_ms`, and the page asks again after that time. After a lost connection it goes on at the line it had.
- **Colours** are read in `ansi.ts` into names of classes. Nothing from a log becomes markup, a style or an address. A line has at most some 100 pieces with a colour and some 100 marks of a search. The rest of it is there as plain text, so copying it gives all of it, and the search counts lines, not marks.
- **Groups** are looked for by their exact marks, up to 5,000 beginnings and 5,000 ends in 20 requests for each. Behind that nothing is folded, and the page says from which line on.
- **Names that others chose** (branches, workflows, jobs, steps, runners) go through `design/Name.tsx`, which replaces what would turn the text around them, as the server does in logs.
- **The search** asks the server (`q`), so it finds lines that the page never loaded.

### Addresses beside the pages

Below `/api/blood-source/v1`:

| Address | Answer |
|---|---|
| `/repos/{owner}/{repo}/files?commit=` | All paths of a commit, for go to file. At most 100,000, and `complete` is `false` when there are more |
| `/repos/{owner}/{repo}/refs?kind=&q=&page=&limit=` | `{ names, more }`: branches or tags with `q` in their name, for the switcher |
| `/repos/{owner}/{repo}/commit-count?commit=` | How many commits led to one, with up to 10 s to count them |
| `/repos/{owner}/{repo}/last-commits?ref=&path=` | The last commit of each entry of a directory, with up to 10 s to find them, for at most 100,000. An entry whose name is not UTF-8 has a `link` |
| `/repos/{owner}/{repo}/diff?head=&base=&w=&from=` | The next 1,000 files of a diff, from number `from`. Without `base` it is what a first commit brought |
| `/repos/{owner}/{repo}/diff-file?head=&base=&w=&path=&old=` | One file of a diff with its hunks. `old` is its name before, if that was another |
| `/repos/{owner}/{repo}/file-lines?blob=&path=&from=&to=` | Lines of a file with their colours, for what a diff leaves out |
| `/repos/{owner}/{repo}/licences?ref=` | `{ commit, licences: Licence[], files }`, also for other programs |
| `/find/repositories?q=` | Repositories by a part of their name, for the palette |
| `/admin/cache` | Size, hits and misses of the cache, for administrators |

`commit`, `head`, `base` and `blob` are complete ids.

`/{owner}/{repo}/commit/{id}.diff` and `.patch` are text, outside `/api`, as on Forgejo.

### People, organisations and exploring

`server/src/web/page/people*.blood` answers these, and `web/src/api/shapes-people.ts` has every field.

| Address | `page` | What is in it |
|---|---|---|
| `/` signed in | `start` | `repositories` one owns or has a part in, the last pushed first, with `?q=` and `?page=`; `pushes`, `organisations`; `server` for administrators, else `null` |
| `/` for a stranger | `front` | `host`, a few public `repositories` and their `total` |
| `/explore/{repos,users,organizations}` | `explore` | `section`, a list, and `q`, `sort`, `show` as the address has them |
| `/{name}` | `account` | `account`, `may`, `tab`, `repositories`, `organisations`, `members` of an organisation, `activity` for `?year=` or the last 12 months. `?tab=stars` has the repositories they gave a star, `?tab=watching` those they watch, on one's own page only. `tab` says which it is, empty for their own |
| `/{owner}/{repo}/stars`, `/{owner}/{repo}/watchers` | `stars`, `watchers` | `repo` and `accounts`, a list as in `/explore/users`, with `?page=`. Private accounts are neither listed nor counted |
| `/repo/create?owner=` | `new-repository` | `owners` where one may create, and the `owner` to begin with |
| `/repo/migrate?owner=` | `import-repository` | `owners` and `owner` as at `/repo/create`, and `on`: whether this server fetches from others at all |
| `/org/create` | `new-organisation` | |
| `/org/{org}/settings[/{members,teams,labels,hooks,deleted,danger}]` | `organisation-settings` | `section`, and what it shows. `teams/new` and `teams/{id}` are below `teams`, with the number of the API. For owners. Others get 404 or 403 as the rules say |

- A list is `{ items, total, page, more }`, and `total` counts only what whoever asks may see.
- `may` is for showing buttons. The server decides again when one is pressed.
- `pushes` come from the events, and only from repositories that are public or that one has a part in. An administrator could read more, but it would bury their own.
- `activity` counts a commit only if whoever asks may read its repository. For an organisation it is `null`, and the page asks for it afterwards.
- A disabled account looks like any other to everybody but administrators. A missing one, a deleted one and a private organisation are the same 404. An earlier name answers 307.

Beside the pages, for people who are signed in:

| Address | Answer |
|---|---|
| `/find/accounts?q=&organisation=` | At most 8 people and agents with `q` in their name. Strangers get 401. With `organisation`, for those who may see its members, it says who is in it already |
| `/check-name/account?name=&account=` | `{ name, problem }`: whether a new account, or this one, can have the name. `problem` is `null` if so |
| `/check-name/repository?name=&owner=` | The same for a repository, only for those who may create one there |

### Pictures of people

No page says who has a picture. `<Avatar account name>` shows the cell with initials, and `app/avatars.ts` collects the accounts for a moment and asks `GET /api/blood-source/v1/avatars?names=ada,bo` once for all of them: `{"ada":"<version>"}` has those that whoever asks may see and that have one. So no page has to be made again when somebody changes their picture, and a page without people asks nothing. Give `<Avatar>` an `account` only if it is one: the name of an author in a commit is not.

The picture of a repository is `picture` in `Repo`, its version, so the head of the page has it from the start.

### Signing in and setting up

`/user/login`, `/invite` and `/setup` have no data at `/page`. They ask the addresses in [SIGN-IN.md](SIGN-IN.md#for-programs).

While a server has never had an account, the HTML of `/` and `/user/login` answers 303 to `/setup`. The browser takes a code behind the `#` along. That asks the database only until there is an account. Then the door in memory (`bs.setup.Door`) is shut, and it costs nothing any more.

### Issues, labels and milestones

`server/src/web/page/issues*.blood` answers these, and [`shapes-issues.ts`](../web/src/api/shapes-issues.ts) has every field.

| Address | `page` | What is in it |
|---|---|---|
| `/issues` | `all-issues` | Issues of all repositories, for people who are signed in. `type` is `assigned`, `created_by` or `mentioned`; also `q`, `state`, `sort`, `page` |
| `/{owner}/{repo}/issues` | `issues` | `list`, the numbers of `open` and `closed` ones with the same filter, `pinned` ones on the first page without a filter, `deleted` as a number for administrators, and `filter`: what the address asks for, with the names of what it means |
| `.../issues/deleted` | `deleted-issues` | For administrators of the repository. Others get 403 |
| `.../issues/{n}` | `issue` | `issue`, its `text`, `closed`, `locked`, `pinned`, `timeline`, `may`. The number of a merge request answers 307 to `/pulls/{n}` |
| `.../issues/new` | `new-issue` | `templates`, and `given`: what `?labels=`, `?milestone=` and `?assignees=` mean. `title`, `body` and `template` stay in the address |
| `/{owner}/{repo}/labels` | `labels` | Those of the repository, and `shared` ones of its organisation, with their open issues |
| `/{owner}/{repo}/milestones` | `milestones` | `?q=`, `?state=`, `?page=` |

- **The filter** is in the address: `q`, `state`, `sort`, `page`, `labels` (numbers or names with commas between them; an issue has all of them), `milestone` (number or title), `assignee`, `author`, `mentions` (names). `labels=0`, `milestone=0` and `assignee=0` mean none. What nothing here has is in `filter.unknown`, and the list is then empty and says so, instead of ignoring it.
- **`text.files`** has the attached files: `{ id, uuid, name, size, uploader, at, listed, format, width, height }[]`. A picture has the last three, so that it has its place before it comes. `listed` are those whose address is not in the text. Texts in reviews and at lines have no `files`.
- **The timeline** comes in parts of 50. The first and the last are always there, `?parts=2,3` brings others, and `?comment=` the one with that entry. At most 20 come at once. `total` counts only what whoever asks may see: a reference from a repository that is hidden from them is missing.
- **A text** has `html`, and its `body` only for those who may change it, with the `version` that they send back.
- With the issues of a repository switched off, all of these are 404, also for its owner. The settings are where one switches them on.

Beside the pages, below `/repos/{owner}/{repo}`:

| Address | Answer |
|---|---|
| `/issue-choices[?type=pulls]` | Labels, milestones (open ones first), authors and assignees for the lists to choose from. `writers`, who can be assigned, only for those who may assign |
| `/find-issues?q=` | At most a few issues and merge requests by number or title, for `#` in a text |
| `POST /issues/{n}/tick`, `POST /issues/comments/{id}/tick` | `{ task, done, content_version }` ticks a box of a text. The server changes that box and nothing else. 409 `outdated` if the text is another by now |

## Fast answers

- Which commit a branch or tag means comes from the table `refs`, not from Git.
- Everything else about a commit never changes, so it is kept: `bs.browse` has a cache in memory, bounded in bytes, keyed by the repository's storage key, the commit or object, the path and the kind of answer. **Rights are never cached**: `bs.web.repository_at` runs first, for every request.
- **What can take long does not hold up a page.** Each such thing gets a short time, and then it is `null`, or `complete` is `false`. The page is shown without it, and the interface asks for the same address once more with **`?patient=1`**. That answer waits, and it is the page: the interface puts it in the place of the first. It does not ask a third time, so nothing depends on whether the cache has room for what was found, or whether there is a cache at all.

  | What | At first | With `patient=1` |
  |---|---|---|
  | Last commits of a directory and of a file, count of commits, branches and tags that have a commit, how far branches are apart, where a branch joins the default branch | 40 ms each | 20 s |
  | Blame | 100 ms | 30 s |
  | Commits of a list | 150 ms for the graph, then 150 ms by date if there is nothing yet | 20 s for the graph, then 20 s by date |
  | Diff of a commit or a comparison | 200 ms, see [PERFORMANCE.md](PERFORMANCE.md#commits-diffs-branches-and-tags) | 20 s |
  | Sizes of images in Markdown, including Git LFS | 40 ms for all, and those not reached have none | 20 s for all |

- For last commits, blame, history and the point where a branch joins the default branch, the cache keeps an unfinished answer for three minutes from the end of the search. This covers six 30-second searches on a busy page and lets a later visit try again. A request with more time can always go ahead. A finished answer takes precedence at once.
- For other slow lookups, the first page remembers that it ran out of time while there is room. A patient request can still look.
- How far the two sides of a comparison are apart has no such limit: the page is nothing without it.
- JSON over 1 KiB is compressed if the client accepts it. Answers have an `ETag` and `Cache-Control: private, no-cache`, so a repeated question costs a 304.
- `cache.memory_mb` limits the cache. What was used longest ago goes first.

## In the browser

- **Appearance** in account settings and the command palette changes the theme and page width immediately. This browser remembers the choices, like the code font. The defaults are System (follows changes on the device) and Standard. The server returns only the page and section names at `/user/settings/appearance`.
- **Before any script runs**, the browser already fetches what the page needs: the `Link` headers name its data and the session (not on a 404), and the HTML has `modulepreload` for the code of a repository's first page (`web/build/early.ts`). The tests check that nothing is fetched twice.
- **Router and cache.** `web/src/api/page.ts` keeps the last answers by address in memory. A page that is there shows at once, and is asked for again in the background. What differs replaces it, without moving what somebody reads.
- **Intent.** Pointing at a link for a moment, focusing it, or touching it fetches the page's data and code. Clicking then shows it without a wait.
- **No spinners for fast answers.** While a page loads, the one before stays. After 200 ms a thin bar shows that something happens; after a second, a placeholder in the shape of the page.
- **Long files and diffs** are split into blocks of lines. Every block has its text in the document, so searching in the page, selecting and screen readers work. Colours are added to blocks near the screen, and blocks far away cost no layout (`content-visibility`).
- **The graph** is drawn by the browser. `Lanes` in `web/src/features/commits/lanes.ts` reads commit after commit and only remembers which lanes are open, so a further page never moves what is above it. Each block of 50 rows has a drawing of its own, made when it comes near the screen.
- **A diff** is a list of things for each file: lines, and gaps that open (`itemsOf` in `web/src/features/diff/rows.ts`). Comments at lines are to become a third kind there.
- **Long directories** are made in pieces of 100 rows: what is near the screen at once, the rest while the browser is idle. A piece works out its rows once. A row must not read the answer of the page by itself: thousands of readers would wait for the next answer whenever somebody goes elsewhere, and that made leaving a directory slow.
- **The file tree** has only the lines near what one sees in the document. The focus stays on the tree, and the file under the arrow keys is fetched before Enter.
- **Images** in Markdown load when they come near the screen and are decoded beside everything else. Their size is in the answer, so nothing moves when they arrive.
- **After a change** the interface forgets what it knows about the repository or account, and asks again. What lists of others show too, such as a name or a description, makes it forget everything: the start page has it as well. Of two answers for one address, only the one that was asked for last counts.
- **What comes later can fail.** Where a page says that something is still being looked for, it also says when that failed or took too long, with a button to try again (`<Awaited>`). The repository home shows this for missing commit details. Inside a directory, the file names can stand on their own.
- **Who it is for.** Answers of pages and of `session` have the header `Blood-Source-Account`: the id of the account, or `0` for nobody. A browser has one session for all its tabs, so another tab can sign in as somebody else. The interface compares the header of every answer, asks `session` again when somebody comes back to the tab, and never shows an answer for another account. It loads the page anew, or, if something was typed, leaves it there and says so. Its own changes send the header too, and the server refuses them with 412 and `other-account` if they are meant for somebody else than the session. Programs with a token don't need it. Signing in, accepting an invitation and setting the server up are not refused: they say themselves which account is meant, and end the session that was there.
- **A text that was not sent stays in the browser**, in `localStorage`, for this account and this place only: a comment, a new issue, a change of a text. A failed request keeps it on the page, and coming back later finds it again, with a line that says so and a button to throw it away. Sending removes it. At most 60 are kept, for 90 days. Signing out does not remove them: whoever can read the profile of that browser can read them.
- **Two people change one text.** Whoever sends second gets 409, sees both texts with their differences, and decides. Nothing is merged by itself.
- **Go to file** and the file tree use one list of all paths of a commit: `/api/blood-source/v1/repos/{owner}/{repo}/files?commit=`.

## How to add a page

The router and the server already have every address of phase 3. Most pages are there as placeholders, so adding one means filling in both sides.

**On the server**, in `server/src/web/page/`: `browse.blood` for files, `history.blood` for commits and refs, `people.blood` for everything outside repositories, `repository_settings.blood`, `own.blood` and `site.blood` for settings. Nobody needs to touch another's file.

1. A new address gets a constant and a `page_at` in `routes()`. If it is outside `/{owner}/{repo}`, its first word goes into `reserved()` of `server/src/names/names.blood`. A test compares that list with the router.
2. In `handle`, begin with `bs.web.page.show(call, .ReadRepository)`. It checks the rights and gives `repo` and the `place` for `bs.browse`. For an address with a branch and a path, `point_in(call, s)` finds both.
3. Ask `bs.browse` for what belongs to a commit. For something new, write a function there: `kept<T>(key, { => ... })` looks into the cache first. The key begins with `place.key` and holds everything that the result depends on, and never who asks. What rights, names or the database decide does not go into the cache.
4. What can take longer than some tens of milliseconds gets a limit, as `last_commits(…, PAGE_MS)` has, and an address of its own for the patient question.
5. People in commits go through one `Faces` for each answer. End with `bs.web.page.reply(mut call, shape)`: ETag, 304, HEAD and gzip come with it.
6. Say who gets what in the tests over all routes, `decisions()` or `repository_decisions()`. They fail until you do.

**In the interface**, in the directory of the page in `web/src/features/`:

1. Write the shape of the answer in `web/src/api/shapes.ts`, and here.
2. Replace `<NotMadePage>`. A page is this:

   ```tsx
   export default function BranchesPage() {
     const page = usePage<BranchesData>();
     return (
       <Answered page={page()} waiting={<RowsShape />}>
         {(data) => <Page title="Branches">…{data().repo.name}…</Page>}
       </Answered>
     );
   }
   ```

   Inside a repository, `RepoFrame` has drawn the head and the tabs around it. Loading, errors, 404, being offline, focus and the scroll position are done.
3. A new address is a line in `web/src/app/router.ts`. With `page(...)` its data and code are fetched when somebody points at a link.
4. Look at the page with `tests/web/shoot.py /ada/engine/branches`.

[web/README.md](../web/README.md) has the shared parts, forms, shortcuts and pictures.

## Errors

Every error in JSON has a `code` that never changes, and in `values` the facts that its `message` contains:

```json
{"message": "There can be at most 50 agents.", "url": "...", "code": "too-many", "values": {"what": "agents", "most": 50}}
```

`ApiError` in `web/src/api/client.ts` has both. Tell errors apart by `code`, never by the words of `message`. What the browser finds itself is `unreachable` or `bad-format`, and an answer of a proxy has no code.

`server/src/errors/codes.txt` lists every code with its values and its sentence, one line for each word that can stand in it, so a translation can be checked against it. Numbers there are examples. A fixed number, such as the 12 characters of a password, is a part of the sentence and not in `values`.

To add an error, write a variant and its arm in `server/src/errors/codes.blood`, and add it to `samples()` in the test beside it. The test prints the new list. Then give it a text in `locales/en-GB.po`, as `errors.` and the code, with one text for each word that can stand in `what`, `of`, `by` and the like. The interface shows that text instead of `message`, and loads those texts only when an error arrives. An error that only programs can get goes into the list in `web/src/api/codes.test.ts` instead. A code that was released is not renamed and gets no other meaning. It may not say more than its sentence: what is hidden and what is missing are both `not-found`.

## Settings and administration

`web/src/api/shapes-settings.ts` has the complete shapes. Every answer has `page` and `section`. A section is a page with an address of its own, and the first one is also there without its name in the address.

| Address | `page` | Sections |
|---|---|---|
| `/{owner}/{repo}/settings` | `settings` | `general` (`facts`, `branches`), `issues` (the saved `switches` below, dependencies, time tracking and tracker), `merging` (`merging`), `branches` (`rules`, and the names of `checks` that were reported), `people` (`collaborators`), `wiki` (`wiki` with `on`, `address`, `open`, `branch` and the `deleted` wikis that can come back), `large-files` (`large_files`, `locks`, `history`, `setup`, as [the API](LARGE-FILES.md) has them), `mirrors` ([below](#mirrors)), `hooks` ([below](#webhooks)), `actions` (`on`, `trusted` people, [`artifact_storage`](ACTIONS.md#artifact-storage) with the choice, server default and bucket details but no keys, and how long artifacts and logs stay, which only the configuration of the server can change), `secrets` (`shelf`), `runners` (`machines`), `danger` (`receivers`: who the repository can go to, for its owner). `sections` names those that this person may see |
| `/user/settings` | `account-settings` | `profile`, `appearance`, `emails`, `sign-in` (provider, password, sessions), `tokens`, `keys`, `agents`, `secrets`, `runners`, `hooks`, `deleted`. `/agents/{name}` is `agent` |
| `/admin` | `admin` | `people` (`?q=`, `?state=administrators`, `disabled` or `agents`), `invitations`, `repositories` (`?q=`, `?state=deleted`), `runners` (`machines`, and `queue`, the jobs that wait for one), `hooks`, `tasks` (`?state=failed`, `running` or `waiting`), `server`. `/people/{name}` is `person` |

- The settings of a repository are for `Admin` and `Owner`, and stay readable while it is archived, because that is where one unarchives it. Renaming, transferring, archiving, deleting and making public need `Owner`. The page says so instead of leaving them out.
- `secrets` and `runners` are the same for a repository, an organisation (`/org/{name}/settings/secrets` and `/runners`) and an account. `server/src/web/page/shelves.blood` answers for all, and `web/src/features/secrets/` and `runners/` show them. The value of a secret is in no answer.
- `/admin` answers 404 to everybody who is not an administrator, in the HTML and in the data.
- `tasks` has `schedules`, `tasks`, `counts` and `worker` as [`/admin/tasks`](BACKGROUND-WORK.md#for-people-and-agents) answers them. `places` says which repository or merge request a task is about, and never where a webhook leads. The page asks again every 20 seconds, and every 2 seconds while something runs or is due, as long as it can be seen.
- Sessions, tokens, keys and what else lets somebody in are shown to a person with a session, or as far as `bs.access.decide` allows it to a token. A token never changes them.
- Changes use `/api/v1` where Forgejo has an address for them. Our own, below `/api/blood-source/v1`:

| Request | For |
|---|---|
| `POST accounts/{name}/rename` with `name` | Renaming oneself. Answers `name` |
| `PUT accounts/{name}/emails/{id}/main` | Another main address |
| `PUT accounts/{name}/emails/{id}/confirmed` | Administrators vouch for an address |
| `POST identities` with `password`, `DELETE identities` with `issuer`, `subject`, `password` | Connecting and disconnecting the identity provider: [SIGN-IN.md](SIGN-IN.md) |

### The switches for the parts of a repository

The page for `/{owner}/{repo}/settings/issues` gets `switches` alongside `repo`. The seven booleans are `has_code`, `has_issues`, `has_pull_requests`, `has_projects` (the board), `has_releases`, `has_wiki` and `has_actions`. Packages are still to come. For the switches together in `IssuesSection.tsx`, use these saved values. For tabs and links keep using `repo.has`, which says what is available to this reader now. An active outside tracker counts as issues in `switches` and has its own link in `repo.has.tracker`. The settings page gets the saved `tracker` even while issues are off, so it can say whether the board will have cards when they come back.

The section is called "Parts", and its address stays `/settings/issues`. It is the only place that switches a part: the wiki and Actions sections say whether theirs is on and link there. Below the switches, where the issues are and dependencies with time tracking are forms of their own. So `internal_tracker`, which together with `has_issues` means the issues on this server and forgets the address of another tracker, never goes along with a switch.

Send just the changed fields in a flat object to `PATCH /api/v1/repos/{owner}/{repo}`. Reload the settings after success. The reply to PATCH is a repository with the effective values. Explain when code is keeping merge requests, releases, Actions and forks out of sight, or when the board is waiting for local issues or merge requests. Keep the saved choices visible. Warn before stopping jobs. See [what a switch does](SETTINGS.md#what-a-switch-does). While archived the switches are read-only (423). When a save fails, keep the edits and show the error.

With code off, the home page is `without-code`, with a link to the switches for whoever administers the repository. Clone addresses, the object format and default branch are empty, and there are no branch names in general settings. Use `sections` to decide which settings to offer. The Actions section still gives the saved `on` and the wiki section gives its saved address.

### Mirrors

[MIRRORS.md](MIRRORS.md) says what a mirror does. `server/src/web/page/repository_settings.blood` answers for its pages, and `web/src/features/mirrors` shows them. Each has the field `mirrors` with `on` (whether this server has mirrors), `most` (how many a repository can be pushed to), `list` and `mirror`, which look as at [our own address](MIRRORS.md#for-the-pages).

| Address, after that of the settings | `section` | In `mirrors` |
|---|---|---|
| `/mirrors` | `mirrors` | `list`: the one that the repository follows, then those that it is pushed to |
| `/mirrors/new` | `mirror-new` | `list`, to know whether there is room for one more |
| `/mirrors/{id}` | `mirror` | `mirror` |
| `/mirrors/pull` | `mirror` | `mirror`: the one that the repository follows, or `null`, for example after a copy is complete |

- Every page of a repository that follows another one has `repo.mirror` with `synced_at`. Only its administrators get `source` too, with the address and how the last sync went.
- The address decides how a mirror signs in: a password or token for `https://`, a generated key for SSH. The form sends only what was changed, because the server syncs at once after a change of the sign-in.
- While a sync waits or runs, the pages ask again every 3 seconds, as long as they can be seen.
- What git and the other server say about a failed sync comes from the server as it is, in English.

### Webhooks

The same four pages stand in the settings of a repository, of an organisation and of an account, and below `/admin`. `server/src/web/page/hooks.blood` answers for all of them, and `web/src/features/hooks` shows them. `place.ts` there knows which addresses belong to which place. A page has the field `hooks` beside what else its settings say:

| Address, after that of the settings | `section` | In `hooks` |
|---|---|---|
| `/hooks` | `hooks` | `list`, with `last_state` and `last_at` of each. `most` is how many there can be |
| `/hooks/new` | `hook-new` | `list`, to know whether there is room for one more |
| `/hooks/{id}` (`?page=`) | `hook` | `hook`, and `deliveries`: ten lines of its log, without what was sent and what came back |
| `/hooks/{id}/deliveries/{uuid}` | `hook-delivery` | `hook`, and `delivery` with the whole request, and the answer unless the request [had something secret in it](ISSUES-AND-MERGE-REQUESTS.md#webhooks) |

- `hook` and `delivery` look as at [our own addresses](COMPATIBILITY.md), where changes go too. A secret is never in an answer, only `has_secret` and `has_authorization`.
- `off_because` says why the server switched a webhook off, and `maker` who answers for it. The page shows both, and what switching it on again means.
- The form asks first who gets it. `kinds.ts` says which fields each service has, and a test compares its list with `server/src/hooks/services.blood`.
- While something is about to be sent, the pages ask again every 2 seconds, as long as they can be seen.
- The answer of a receiver is what a stranger wrote. It is shown in a `<pre>`, as text, and is not even formatted. Only our own request gets a line for each value.
- What people can ask for is in `events.ts`. A test compares it with `server/src/hooks/events.blood`, also what comes along with what.

### How to add a section to the settings of a repository

[SETTINGS.md](SETTINGS.md) lists what is still to come. A section is one line in a list on each side:

1. **Server**, `server/src/web/page/repository_settings.blood`: a `Section` in `all_sections()` with its name and the permission that it needs, an arm in `reply_section`, and a function with the shape of its answer. The answer has `page`, `section`, `sections` and `repo` like the others. What somebody may change is still decided for each request.
2. **Interface**, `web/src/features/repository-settings/sections.ts`: the same name, the words for the list from `locales/en-GB.po`, and `sectionPage(lazy(() => import('./...')))`. That makes it a chunk of its own.
3. The component gets `data`. It is made of `<Part>`s, with forms from `createSettingsForm`: they say when something was saved, put errors at the field, and ask before somebody leaves with something that was not sent. `<NotOffered>` says why something is missing, `<Confirm>` and `<ConfirmByName>` ask before something dangerous.
4. The shape goes into `shapes-settings.ts`, and the row in SETTINGS.md is marked.

A link shows when both lists have the section, so neither side can show a page that the other lacks. `/user/settings` and `/admin` work the same way, with `own.blood` and `site.blood` on the server.

In `<Show when={x()}>` around something that disappears, such as a dialog about a row, write `keyed` and use the value. The build turns `<Show>` into a plain condition, and what is inside may read the accessor once more after it is empty. That stops the page, and vitest does not show it, only the browser does.

## Untrusted content

Everything in a repository is hostile: contents, file names, branch names, commit messages, authors.

- Text goes in as text. There is no `innerHTML` but `<Rendered>`.
- `raw` and `media` never answer with a type that a browser runs: text is `text/plain`, everything else a download, with `nosniff` and a policy of `sandbox; default-src 'none'`. Images get their real type only when their first bytes prove one of PNG, JPEG, GIF, WebP or AVIF.
- These rules are for the web addresses. The API's `raw` never names an image type at all.
- SVG is shown with `<img>`, which runs no scripts. Only `raw` and `media` of the web addresses send it as `image/svg+xml`, with that same policy and `style-src 'unsafe-inline'` for its own colours. Opened directly it has an origin of its own and runs nothing.
- Links in Markdown may be `http`, `https`, `mailto` or relative. Those to other hosts get `rel="nofollow noopener noreferrer"`. External images and badges in Markdown are served through the server's HMAC-signed image proxy (`/api/blood-source/v1/image/{signature}/{target}`), keeping the strict `img-src 'self' data:` content security policy and visitor privacy. Signatures rotate daily (24–48h validity), only ports 80/443 on public non-self hosts are fetched, responses are sniffed and cached with `Cache-Control: private`, and SVGs are sandboxed with `NOTHING_RUNS_IN_SVG`. When `markdown.image_proxy` is disabled or an image cannot be reached, it falls back to a `.remote-image` link.
- The content policy of the interface forbids inline scripts, inline styles and other hosts.
- Changes with a cookie have to come from our own pages: `bs.web.caller` checks `Sec-Fetch-Site` and `Origin`.

## Budget

[PERFORMANCE.md](PERFORMANCE.md) has the numbers, how they are measured, and what CI fails on.
