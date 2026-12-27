# The web interface: how it works

Decided for phase 3 on 2026-12-27. [ARCHITECTURE.md](ARCHITECTURE.md) says where code goes, [DESIGN.md](../DESIGN.md) how things look. This file says what the server and the interface promise each other. Whoever changes one side changes it here too.

## One page, one question

**The data for the page at an address is at `/api/blood-source/v1/page` followed by the same address**, with the same query. `/ada/engine/src/branch/main/lib` asks `/api/blood-source/v1/page/ada/engine/src/branch/main/lib`. So:

- Opening a page takes one question, not five. What a page shows first is all in that answer.
- Any link can be fetched before it is clicked, because its address says what to ask.
- The server can tell the browser to fetch the data together with the page, by a `Link: <...>; rel=preload; as=fetch` header, before any script runs.
- The status of the page is known: 404 for what does not exist, also for what one may not see.

These answers are for our own interface and can change with it. Programs use `/api/v1` and the other addresses of `/api/blood-source/v1`. Changes (create, rename, delete and so on) use those too, not `/page`.

An answer is an object with `page`, the name of its kind, and what that kind needs. Every page of a repository has `repo`. Times are RFC 3339, ids are complete (40 or 64 characters).

```ts
interface Repo { id; owner; owner_kind: 'person'|'agent'|'organisation'; name; description; website; private; archived;
  empty; default_branch; object_format: 'sha1'|'sha256'; permission: 'read'|'write'|'admin'|'owner';
  clone_http; clone_ssh; branches: number; tags: number; pushed_at: string|null }
interface Point { kind: 'branch'|'tag'|'commit'; name: string; commit: string }   // name is the id for a commit
interface Person { name: string; account: string|null; agent: boolean }           // as the commit says, and whose address it is
interface CommitLine { id; subject; author: Person; authored_at; committer: Person; committed_at }
interface Code { lines: string[]; marks: number[][] }
```

**Code** is text, never HTML. `marks[i]` belongs to `lines[i]` and is flat: start, length, class, start, length, class… Start and length count UTF-16 units, as JavaScript does. The classes are 1 `kw`, 2 `ty`, 3 `at`, 4 `fn`, 5 `st`, 6 `nu`, 7 `co` from DESIGN.md. The interface makes elements out of it with `textContent`, so a file cannot bring markup along. An empty `marks` means plain text.

**HTML** comes from the server in one place only: rendered Markdown, cleaned there. The interface puts it into the page through one component, `<Rendered>`, and nowhere else is `innerHTML` allowed (lint).

### Addresses with a branch and a path

`/src/branch/feature/x/lib/a.blood` does not say where the branch ends. The server decides: the longest existing branch or tag that fits. The answer has the `point` and the `path`, and the interface never guesses.

| Address below `/{owner}/{repo}` | `page` | Beside `repo` |
|---|---|---|
| (nothing) | `home`, or `empty` | `point`, `entries`, `last`, `commits` (number), `readme`, `licences` |
| `/src/{branch,tag,commit}/...` | `dir` or `file` | `point`, `path`, and `entries`, `last`, `readme`, or `file`, `last` |
| `/blame/{branch,tag,commit}/...` | `blame` | `point`, `path`, `file`, `ranges`, `commits` |
| `/raw/...`, `/media/...`, `/archive/...` | none | Files, sent as the API's `raw` does |
| `/commits/{branch,tag,commit}/...` | `commits` | `point`, `path`, `commits` with `parents` and `refs`, `next` |
| `/graph` | `commits` | The same for all branches |
| `/commit/{id}` | `commit` | `commit`, `diff` |
| `/compare/{base}...{head}` | `compare` | `base`, `head`, `merge_base`, `ahead`, `behind`, `commits`, `diff` |
| `/branches`, `/tags` | `branches`, `tags` | a page of them |
| `/licence` | `licence` | `licences` with summaries and texts |
| `/settings/...` | `settings` | what the section shows |

`/issues`, `/pulls`, `/projects`, `/actions` and `/releases` belong to later phases. Nothing links there yet.

## Fast answers

- Which commit a branch or tag means comes from the table `refs`, not from Git.
- Everything else about a commit never changes, so it is kept: `bs.browse` has a cache in memory, bounded in bytes, keyed by the repository's storage key, the commit or object, the path and the kind of answer. **Rights are never cached**: `bs.web.repository_at` runs first, for every request.
- What can take long never holds up a page: the last commit of each entry gets a few tens of milliseconds. If that is not enough, `entries` come without them, `last_commits` is `"later"`, and the interface asks `last-commits`.
- JSON over 1 KiB is compressed if the client accepts it. Answers have an `ETag` and `Cache-Control: private, no-cache`, so a repeated question costs a 304.

## In the browser

- **Router and cache.** `web/src/api/page.ts` keeps the last answers by address in memory. A page that is there shows at once, and is asked for again in the background. What differs replaces it, without moving what somebody reads.
- **Intent.** Pointing at a link for a moment, focusing it, or touching it fetches the page's data and code. Clicking then shows it without a wait.
- **No spinners for fast answers.** While a page loads, the one before stays. After 200 ms a thin bar shows that something happens; after a second, a placeholder in the shape of the page.
- **Long files and diffs** are split into blocks of lines. Every block has its text in the document, so searching in the page, selecting and screen readers work. Colours are added to blocks near the screen, and blocks far away cost no layout (`content-visibility`).
- **After a change** the interface forgets what it knows about the repository or account, and asks again.
- **Go to file** and the file tree use one list of all paths of a commit: `/api/blood-source/v1/repos/{owner}/{repo}/files?commit=`.

## Untrusted content

Everything in a repository is hostile: contents, file names, branch names, commit messages, authors.

- Text goes in as text. There is no `innerHTML` but `<Rendered>`.
- `raw` and `media` never answer with a type that a browser runs: text is `text/plain`, everything else a download, with `nosniff` and a policy of `sandbox; default-src 'none'`. Images get their real type only when their first bytes prove one of PNG, JPEG, GIF, WebP or AVIF.
- SVG is shown with `<img>`, which runs no scripts, from an answer with that same policy.
- Links in Markdown may be `http`, `https`, `mailto` or relative. Those to other hosts get `rel="nofollow noopener noreferrer"`. Images of other hosts are not loaded: they would tell strangers who reads what. They become links.
- The content policy of the interface forbids inline scripts, inline styles and other hosts.
- Changes with a cookie have to come from our own pages: `bs.web.caller` checks `Sec-Fetch-Site` and `Origin`.

## Budget

[PERFORMANCE.md](PERFORMANCE.md) has the numbers, how they are measured, and what CI fails on.
