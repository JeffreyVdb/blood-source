# Releases and topics

`bs.releases`, `bs.topics`, and for the files `bs.attachments`. The tables are `releases`, `release_intents` and `repository_topics` (migration 30). `tests/releases/` tests all of it against the real program, with kills and a full disk.

## Releases

A release is a tag with a name, notes in Markdown and files. A repository has at most one for each tag. Whoever may write to the repository may write releases, and whoever may read it sees those that are published.

- **A draft is only for those who may write.** For everybody else it is not there: not in lists, numbers, searches, webhooks, the page of tags or the address of a file. Asking for it answers the same bytes as asking for what never was. A token sees drafts only if it may write.
- **The latest** is the one that was published last and is no pre-release. A pre-release is never the latest, also if there is nothing else.
- **Going back to a draft** hides a release with its files at once. Its tag stays.
- **Notes** have at most 128 KiB. A picture or file that is dropped into them is [an attached file](ISSUES-AND-MERGE-REQUESTS.md#files-at-issues-and-comments): whoever may see the release may see it.
- **Two people who write at once:** each change says which `version` it began with. The second one is refused with `outdated`, and the page shows both texts. Clients of Forgejo and Gitea send no version, so there the last one counts. There is no history of earlier notes.
- **Switched off** in the settings, all of it answers 404, also to the owner. Nothing is deleted, and it is back when it is switched on.
- **Archived repositories** show their releases and take no changes.

### The tag

A release can be on a tag that is there. If it is not, publishing makes it, on the default branch or on the branch or commit in `target`, with a message if there is one. A draft only remembers the name.

**Making a tag is a push**, by whoever publishes: announced in the database, checked, changed in Git, recorded ([GIT-AND-ACCOUNTS.md](GIT-AND-ACCOUNTS.md)). So it waits while maintenance holds the repository, webhooks and workflows hear of the new tag, and a rule that protects tags will hold here without a line of its own. `make_tag` in `server/src/releases/making.blood` is the one place.

**The release is public exactly if its tag was made.** A row in `release_intents` is written in the transaction that announces the push. The transaction that records the push publishes the release and takes the row away. So a crash leaves nothing in between: the start of the server records what Git has, and that publishes the release or forgets the attempt. After a failure that did not end the server, such as a full disk, the task `release.finish` looks after 15 seconds. When two people publish the same tag, or one publishes and another pushes it, one of them is first and the other gets an error or the tag that is there.

If publishing is refused, a draft that was there stays a draft with what was typed. A release that was new is not kept.

**What a push does to the tag later** does not change the release. It stays public with its notes and files, and says that its tag was moved, or that it is gone. Somebody who may push should not make a release disappear by accident, and nobody should take the files for those of the new commit without being told. Forgejo 17.0.5 and Gitea 28.5.0 turn a release into a draft when its tag is deleted. The API and the page of tags refuse to delete the tag of a release that is there (409, `tag-has-release`).

### Deleting

Deleting a release leaves its tag: that is a question of its own, and the page asks it. The release and its files can come back for 30 days, unless another release took the tag. After that `cleanup` deletes them, asking again in the step that deletes. The same goes for a single file.

### Files

- **They are attachments** with a column of their own in `attachment_uses`, and lie in [the store of large files](LARGE-FILES.md#the-store), each content once. So backups, restoring, `doctor` and the clean-up know them already.
- **Uploading** is streamed to the disk, up to 2 GB for a file. An upload is confirmed when the file is synced and its row is committed. The rights are asked before the first byte and again in the transaction at the end. A file can be added to a release that is saved, so the page saves a draft first.
- **Limits:** `releases.file_mb` for one file, and `releases.owner_mb` for all of one owner ([CONFIGURATION.md](CONFIGURATION.md#settings)). The owner of the repository pays, not whoever uploads, because a job is nobody. Deleted files count until they are gone. A release has at most 200 files. Uploads share their places and the free space on the disk with Git LFS.
- **Names** are unique in a release. A second file of the same name is refused with 409, `asset-exists`.
- **Links to other servers** are refused with 422. Forgejo's API describes them. Here a release has only files that the server keeps.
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
| `POST releases`, `PATCH releases/{id}` | As in `/api/v1`, with `version` in a change, and an empty text really empties |
| `GET releases/deleted`, `POST releases/{id}/undelete` | What can come back, and bringing it back |
| `GET releases/{id}/deleted-assets`, `POST releases/{id}/assets/{attachment_id}/undelete` | The same for files |

`blood-source release` does it from a shell: [AGENT-ACCESS.md](AGENT-ACCESS.md#on-the-command-line).

## Topics

Words that say what a repository is about. It has at most 25, each with at most 35 characters: small letters, digits, `-` and `.`, with a letter or digit first. Capitals are made small. Forgejo 17.0.5 and Gitea 28.5.0 take as many and as long ones.

- Whoever administers the repository sets them, on the page with its general settings or with `PUT`, `DELETE /api/v1/repos/{owner}/{repo}/topics`.
- They stand on the first page of the repository, and each leads to `/explore/repos?q=…&topic=1`, which lists the repositories that have exactly this one. The ordinary search looks at topics too.
- **A topic of a private repository shows nowhere to others.** `GET /api/v1/topics/search` gives only topics of repositories that whoever asks may read, and counts only those.
- A fork begins without topics. They stay when a repository is renamed or gets another owner.
