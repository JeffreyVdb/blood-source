# Wikis

Every repository can have a wiki: pages in Markdown, in a Git repository of its own. This says where it lives, who may do what with it, and how its files are named.

## Where it is

**A wiki is a row in the table `repositories`** whose `wiki_of` is the number of the repository that it belongs to. Its directory is one like any other, `repositories/<k[0..2]>/<k>.git`. So everything that works by the number of a repository works for a wiki without knowing of it:

| What | How a wiki gets it |
|---|---|
| Pushes: recorded before they are confirmed, quarantine, limits, what a forced push replaced is kept | `bs.pushes`, by number |
| Packing, by the worker too, and checks | `bs.maintenance` and `doctor` go through all rows |
| Backup, `backup verify` and restore | The directories come from the table |
| Large files with Git LFS | `bs.lfs`, by number. The switch and the limits are those of the repository |
| Deleting for good | The same step, the wiki before its repository |

Nothing about the directories or the format of a backup changed for this. The alternatives were a directory beside each repository, which backup, restore, packing, `doctor` and purging would each have had to learn, and a branch in the repository itself, which wikis from Forgejo and Gitea do not have and which everybody would clone.

**What a wiki has in common with its repository, triggers of the database keep the same:** owner, name, private or public, archived, and what Git LFS and the limit of a commit say. They also delete the wiki with its repository, and bring it back with it. Nothing else in the program writes these columns of a wiki, so nothing can forget to.

**It is no repository for anybody who asks for one.** Its name ends with `.wiki`, which no repository may be called. Lists, searches, counts and addresses with a number leave it out: `wiki_of IS NULL` is in every condition of `bs.access`, and `bs.repositories` answers its number as a missing one.

**There is none until somebody writes.** The first page or the first push makes it. Whoever may only read is told that there is nothing. The first push also chooses the format of its objects and its branch, as with a repository.

A change of `wiki_branch` requires the wiki to be on and hosted here after the change. The server checks the request as a whole and saves the repository settings and branch in one transaction.

## Git

`https://<server>/<owner>/<repo>.wiki.git`, and the same over SSH. Earlier names of the repository lead there too. It works as every repository does, with one difference: **a push to a wiki does nothing else.** It starts no workflow, closes no issue, links to none, calls no webhook, as at Forgejo and Gitea, and does not count as work of the person. In the record of events, everything about a wiki has `wiki.` before its kind, so whoever looks for `push` finds only those to repositories.

The server makes a page change through the same file editor as a code change. It signs the commit with its signing key when it has one. Pushes check rights again before changing refs. Branch and tag protection rules belong to the code repository and do not apply to the wiki.

## Who may do what

`bs.access.decide` turns reading and writing the wiki's repository into two actions on the repository that it belongs to:

| Who | May read | May write |
|---|---|---|
| May read the whole repository or its wiki | Yes | Only if the wiki is editable by everyone, and only signed in |
| May write to the whole repository or its wiki | Yes | Yes |
| Token | With the right to read repositories, and for this repository | With the right to write them |
| Job of a workflow | As its rights for `contents` say, for its own repository | The same. Never because the wiki is editable by everyone |

The wiki is a separate part for teams (`repo.wiki`). A team can write the wiki without reading the code, or read the code without seeing the wiki. A private repository looks as if it has no wiki to a reader of the code alone.

A deploy key opens the code and never the wiki, because it stands for a machine and not for somebody who writes. An archived repository has a wiki that nobody writes to. **If the wiki is off, or is somewhere else, it is as if there were none:** pages, API and Git answer as for a repository that does not exist, also to its owner. What is in it stays. A private repository's wiki answers exactly as a missing one does.

## Deleting

Whoever administers the repository can delete the wiki alone. It can come back for 30 days, as a repository can. The list, restore and final deletion all use the shared clock, so a jump forward cannot end the wait early. If there is a new one by then, the two change places, so nothing gets lost.

## Pages

**A page is a file at the top of the repository whose name ends with `.md`.** Everything else in there is a file that pages can show or link to. The names of files are those that Forgejo and Gitea write, so a wiki that comes from either keeps its titles and its addresses:

| Title | File | In the address |
|---|---|---|
| `First steps` | `First-steps.md` | `First-steps` |
| `a-b` | `a-b.-.md` | `a-b.-` |
| `50% off?` | `50%25-off%3F.md` | `50%25-off%3F` |
| `Notes/2026` | `Notes%2F2026.md` | `Notes%2F2026` |

Files that somebody named differently, such as `First steps.md`, are pages too. They keep their file when their text changes, and get the usual name with a new title. An address finds a page by its file, with or without the ending, and then by its title. `_pages`, `_new` and `raw` are no titles, because they are addresses. A new title cannot have an empty part, `.` or `..` between slashes or at either end. A title has at most 255 bytes with its ending, after encoding.

`Home` is what the wiki opens with. `_Sidebar` and `_Footer` are beside and below every page.

**The text is Markdown** like everywhere else, with the same renderer and the same cleaning. More than that:

- `[[First steps]]`, `[[Text|First steps]]` and `[[First steps#section]]` link to a page. What is before the line is the text, as at both servers.
- `[[images/a.png|alt=Words]]` shows a picture from the wiki. `![Words](images/a.png)` does as well.
- Links without a leading `/` lead to pages and files of the wiki.

## Two people at once

A page is read with the `sha` of its text, as files are. Whoever saves sends it back, and **if the page is another one by then, the answer is 409 and nothing changes**. The editor on the web always sends it. Without a `sha`, as fj and gt do, the later one wins, as at both servers, and the earlier text is in the history. A page never takes the place of another one, neither a new one nor one that gets a new title.

Saving is a commit and a push like any other. If somebody else pushes at the same moment, the server makes the commit again on top of theirs, as long as it is not the same page. The answer comes after the commit is on the disk.

## API

The addresses and fields of both servers, below `/api/v1/repos/{owner}/{repo}/wiki`: `pages`, `new`, `page/{pageName}` and `revisions/{pageName}`. [COMPATIBILITY.md](COMPATIBILITY.md#wikis-where-blood-source-differs) has the differences. Below `/api/blood-source/v1/repos/{owner}/{repo}` there is also:

| Request | What it does |
|---|---|
| `DELETE wiki` | Deletes the whole wiki, for 30 days |
| `GET deleted-wikis` | `[{"id", "deleted_at", "purge_after"}]`, the latest first |
| `POST deleted-wikis/{id}/undelete` | Brings one back |
| `POST wiki/rendered` | `{"text"}` becomes `{"html"}`, as the page would show it |

`/{owner}/{repo}/wiki/raw/{path}` has any file of the wiki as it is, with the same protection as files of a repository.

The server reserves room for a large JSON answer only while reading and sending it. If all places are busy after a save, the answer leaves out the sidebar and footer.

**Webhooks** with the event `wiki` hear of each page that is saved, renamed or deleted here. It is read from the record of the push that saving makes. So a server that ends in between neither forgets one nor sends one for a page that was not saved.

## Limits

| What | How much |
|---|---|
| A page saved here | 1 MiB. A larger one can be pushed |
| Pages that are looked at | The first 10,000 files at the top |
| A commit | As the repository allows |
| Commits counted for a page | 1,000 |
| Address of an external wiki | 1,024 bytes, `http` or `https`, without a name to sign in |

## Not there

- `#1` and `@name` are no links in a wiki.
- A page whose text is in Git LFS shows no text.
- The files of a wiki that is off or archived still count towards the owner’s Git LFS limit, but an upload of the same file can need room again if the uploader cannot read or restore it.
- Pages in directories are no pages, as at both servers.
- Search does not look into wikis.

## How fast it is

Measured on 2026-12-28 on an Intel Core i9-14900KF with other work beside it, release build, a wiki of 400 pages with 2,000 changes: a page, the list of all pages and the history take the server 2 to 3 ms, and 16 to 25 ms the first time. The API needs 33 ms for a page, because it counts its commits. Saving a page takes 150 ms.

## What was tested

`tests/wiki/run.py` drives the real server with git over HTTP and SSH and through the API. `tests/web/wiki.mjs` reads and writes pages in a real browser, two people at once included. `tests/wiki/kills.py` kills the server together with its Git before each change on the disk while a page is made, changed, renamed or deleted, and while a wiki is made, deleted and brought back. `tests/wiki/full_disk.py` does the same with a disk that gets full. Each page that was confirmed was there afterwards, any other was as before or as it was meant to be, and the webhook got each change once.

## Import

[`import apply`](IMPORT.md) verifies the old wiki as a separate bare Git
tree and reads its branch from HEAD. It publishes the wiki, parent and LFS
links in the same transaction. The old wiki needs the same object format
as its parent. A verification failure leaves both unpublished.
