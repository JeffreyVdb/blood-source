# Releases and topics

`bs.releases`, `bs.topics`, and for the files `bs.attachments`. The tables are `releases`, `release_intents` and `repository_topics` (migration 21). `tests/releases/` tests all of it against the real program, with kills and a full disk.

## Releases

A release is a tag with a name, notes in Markdown and files. A repository has at most one for each tag. The right to read releases includes their published notes and files. Writing releases also gives access to drafts. Teams can grant these rights separately from the code. Source archives and commits require the right to read code, and creating a tag requires the right to write code.

- **A draft is only for those who may write.** For everybody else it is not there: not in lists, numbers, searches, webhooks, the page of tags or the address of a file. Asking for it answers the same bytes as asking for what never was. A token sees drafts only if it may write.
- **The latest** is the one that was published last and is no pre-release. A pre-release is never the latest, also if there is nothing else.
- **Going back to a draft** hides a release with its files at once. Its tag stays.
- **Notes** have at most 128 KiB. A picture or file that is dropped into them is [an attached file](ISSUES-AND-MERGE-REQUESTS.md#files-at-issues-and-comments): whoever may see the release may see it.
- **Two people who write at once:** each change says which `version` it began with. The second one is refused with `outdated`. The page then compares every field that it sends: it tries again by itself only if that undoes nothing, and otherwise shows both notes, names the other fields that changed, and asks. Clients of Forgejo and Gitea send no version, so there the last one counts. There is no history of earlier notes.
- **Switched off** in the settings, all of it answers 404, also to the owner. Nothing is deleted, and it is back when it is switched on.
- **Archived repositories** show their releases and take no changes.

### The tag

A release can be on a tag that is there. If it is not, publishing makes it, on the default branch or on the branch or commit in `target`, with a message if there is one. A draft only remembers the name.

**Making a tag is a push**, by whoever publishes: announced in the database, checked, changed in Git, recorded ([GIT-AND-ACCOUNTS.md](GIT-AND-ACCOUNTS.md)). So it waits while maintenance holds the repository, and webhooks and workflows hear of the new tag. `make_tag` in `server/src/releases/making.blood` is the one place.

**A rule that protects tags holds for releases too** ([ISSUES-AND-MERGE-REQUESTS.md](ISSUES-AND-MERGE-REQUESTS.md#protected-tags)). Whoever is not listed cannot publish a release that makes such a tag, or give a published release such a tag that is not there yet. The API, the command and the page answer `tag-protected`, and nothing has changed. That goes for owners and for the token of a job as well. If a rule is being changed, the push waits and asks the new rule. What makes no tag asks no rule: a draft, a release on a tag that is there, and deleting a release, which leaves its tag.

**A release is public only once its tag exists.** A row in `release_intents` is written in the transaction that announces the push. It holds the whole release as it will be, worked out from the version that the tag was chosen for: if somebody changed the release in between, no tag is made, and the server works it out again or answers `outdated`. Until the push is done nobody can change the release. The transaction that records the push writes all of it into the release, tells of it once, and takes the row away. So a crash leaves nothing in between: the start of the server records what Git has, and that publishes the release or forgets the attempt. After a failure that did not end the server, such as a full disk, the task `release.finish` looks after 15 seconds, and again as long as a push is still going on. When two people publish the same tag, or one publishes and another pushes it, one of them is first and the other gets an error or the tag that is there.

**A picture in the notes is kept while the release waits for its tag.** The plan stays until the push is settled, however long that takes. The announcement writes a use of each, which counts for the clean-up like every other and shows the file to nobody yet. If the tag is made, they become uses of the notes, and else they go. Should a file be gone for good all the same, because somebody had deleted it 30 days before, the release is published without it and says so: `lost_files` counts them until somebody writes the release again, the page and `release show` tell whoever can write, and the task `release.lost` fails, so that it is in the log and among the failed tasks.

**If publishing is refused, nothing has changed**: a draft or a public release that was there is what it was, in every field, and nothing was told. A release that was new is not kept. The page keeps what was typed.

**What a push does to the tag later** does not change the release. It stays public with its notes and files, and says that its tag was moved, or that it is gone. Somebody who may push should not make a release disappear by accident, and nobody should take the files for those of the new commit without being told. Forgejo 17.0.5 and Gitea 28.5.0 turn a release into a draft when its tag is deleted. The API and the page of tags refuse to delete the tag of a release or draft that is there (409, `tag-has-release`).

**A branch can have the name of the tag.** So the addresses of source archives, of releases and of tags, name `refs/tags/…` in full: `/archive/refs/tags/v1.0.zip`. The short `/archive/v1.0.zip` is the branch if there is one, as in Git and at both other servers.

### Deleting

Deleting a release leaves its tag. The dialog says so, and that the tag can be deleted on the page of tags. The release and its files can come back for 30 days, unless another release took the tag. The days count by [the same clock as for attachments](BACKGROUND-WORK.md#what-is-deleted-for-its-age). After that `cleanup` deletes the release for good, asking again in the step that deletes.

**It takes only its own uses of files with it.** A picture in its notes that an issue or another release shows too stays there. A file that nothing uses any more goes [as every attachment does](ISSUES-AND-MERGE-REQUESTS.md#files-at-issues-and-comments): it is marked, waits for 7 days, and the step that deletes asks once more. Nobody can see the file of a release that is gone. A single file that somebody deleted from a release can come back for 30 days too.

### Files

- **They are attachments** with a column of their own in `attachment_uses`, and lie in [the store of large files](LARGE-FILES.md#the-store), each content once. So backups, restoring, `doctor` and the clean-up know them already.
- **A listed file belongs to its release alone** (`is_asset` in `attachments`). An issue, a comment, a review or the notes of another release that names its address shows a plain link: that is no use of the file, so it changes neither who may see it nor who may rename, delete or bring it back. Every upload is a file of its own, so nothing that something else uses can become a file of a release. What is in the *notes* is an ordinary attachment.
- **Whoever may read a file can use it, and nobody else.** One rule, `may_read` in `bs.attachments`, decides both who gets a file and whether a text that names it keeps it, in notes, issues, comments, reviews and merge requests. So a picture out of somebody's draft stays for as long as anything that whoever may see that draft wrote with it.
- **A release and its files are read in one statement**, for the API, the pages and webhooks. Whoever saw a public release never gets files that it had only after it was withdrawn.
- **Uploading** is streamed to the disk, up to `releases.file_mb` for a file, which is 2000 MB if nobody changes it. The command line holds a file in memory, so it takes up to 256 MiB. An upload is confirmed when the file is synced and its row is committed. The rights are asked before the first byte and again in the transaction at the end. A file can be added to a release that is saved, so the page saves a draft first.
- **Limits:** `releases.file_mb` for one file, and `releases.owner_mb` for all of one owner ([CONFIGURATION.md](CONFIGURATION.md#settings)). The owner of the repository pays, not whoever uploads, because a job is nobody. The form around a file does not count. Deleted files count until they are gone. A transfer to another owner is never refused for this, so an owner can have more than the limit: then nothing new can be uploaded until there is room, and nothing else changes. A release has at most 200 files. Uploads share their places and the free space on the disk with Git LFS.
- **Names** are unique in a release. A second file of the same name is refused with 409, `asset-exists`.
- **Links to other servers** are refused with 422. Forgejo's API describes them. Here a release has only files that the server keeps. An upload with a field `external_url` is refused as a whole, also if a file comes with it.
- **A body of the type `application/x-www-form-urlencoded` is never a file** (422): `no-linked-assets` if it has an `external_url`, else `form-is-no-file`. At most 64 KiB of it are read. `curl --data-binary` gives this type to every body, so name another one: `-H 'Content-Type: application/octet-stream'`.
- **Downloading** has ranges and an `ETag`, and is sent so that nothing in it runs in a page of this server. The number of downloads counts whole files.
- **Source archives** are made from the tag when somebody asks. `hide_archive_links` takes the links away. The API always says 0 for how often they were fetched, because nobody counts it.

| Address below `/{owner}/{repo}` | What |
|---|---|
| `/releases/download/{tag}/{name}` | A file. The tag can have slashes, written as `/` or as `%2F` |
| `/releases/latest/download/{name}`, `/releases/download/latest/{name}` | The same of the latest release. A release on a tag called `latest` goes first in the second one |
| `/releases/latest` | 303 to the page of the latest release |

### Webhooks and workflows

The event `release` has the actions `published`, `updated` and `deleted`. Nothing is told of a draft, and nothing when a release becomes one again. The next time it is published, it is `published`. The other two servers send `updated` then.

`on: release` in a workflow has the types `published` and `edited`, at the commit of the tag. A job with `contents: write` can write releases and upload files, and nothing that it publishes starts another run. The commands are the same as for people:

```sh
blood-source release upload "$GITHUB_REF_NAME" build/tool.tar.gz build/SHA256SUMS
```

### API

`/api/v1/repos/{owner}/{repo}/releases…` is that of Forgejo and Gitea. [COMPATIBILITY.md](COMPATIBILITY.md#releases-and-topics-where-blood-source-differs) says where we differ. Our own addresses are under `/api/blood-source/v1/repos/{owner}/{repo}`:

| Request | What |
|---|---|
| `GET releases/{id}`, `GET releases/latest`, `GET releases/tags/{tag}` | As in `/api/v1`, and also `version`, the `sha256` of each file, and `lost_files` if there are any |
| `POST releases`, `PATCH releases/{id}` | As in `/api/v1`, with `version` in a change, and an empty text really empties. If the release has another version by now, the answer is 409, `outdated`. The answers are those of the line above. Adding, renaming, deleting or restoring a file raises the version by one |
| `GET releases/deleted`, `POST releases/{id}/undelete` | What can come back, the last one that was deleted first, in pages (`page`, `limit`) and with `tag` only those of one tag, and bringing it back |
| `GET releases/{id}/deleted-assets`, `POST releases/{id}/assets/{attachment_id}/undelete` | The same for the files of one release |

`blood-source release` does it from a shell: [AGENT-ACCESS.md](AGENT-ACCESS.md#on-the-command-line).

## Topics

Words that say what a repository is about. It has at most 25, each with at most 35 characters: the ASCII letters a–z, digits, `-` and `.`, starting with a letter or digit. Capitals are made small. Forgejo 17.0.5 and Gitea 28.5.0 take as many and as long ones.

- Whoever administers the repository sets them, on the page with its general settings or with `PUT`, `DELETE /api/v1/repos/{owner}/{repo}/topics`.
- They stand on the first page of the repository, and each leads to `/explore/repos?q=…&topic=1`, which lists the repositories that have exactly this one. The ordinary search looks at topics too.
- **A topic of a private repository shows nowhere to others.** `GET /api/v1/topics/search` gives only topics of repositories that whoever asks may know about, and counts only those.
- A fork begins without topics. They stay when a repository is renamed or gets another owner.
