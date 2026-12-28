# Large files

Git LFS, and the store of files below it. People and agents use the ordinary `git` with [git-lfs](https://git-lfs.com): nothing has to be set up on the server, and nothing in the repository but a line in `.gitattributes`, which `git lfs track` writes.

```sh
git lfs install            # once on each machine
git lfs track '*.png'      # once in each repository
git add .gitattributes picture.png && git commit -m "Add a picture" && git push
```

In Git there is then a *pointer* instead of the file, a text of about 130 bytes with the file's SHA-256 and size. The file itself goes over HTTP into the store.

The pages for this come later. What is there is the protocol, the store and the addresses of the API below.

## What each address gives

| Address | What it gives |
|---|---|
| `raw/…` on the web and `raw` in the API | The pointer, as it is in Git |
| `media/…` on the web and `media` in the API | The file. If the repository does not have it, the pointer |
| `contents/{path}` in the API | The pointer, and `lfs_oid` and `lfs_size` of the file |
| Archives | The pointers |

That is what Forgejo 17.0.5 and Gitea 28.5.0 returned on 2026-12-27 (only Gitea returned `lfs_oid` and `lfs_size`). An archive with pointers also keeps the hash and the size of an archive the same whether a file is there or not, and one request cannot make the server send gigabytes that nobody expects.

Our own addresses, with `/api/blood-source/v1` in front:

| Request | What it does |
|---|---|
| `GET /repos/{owner}/{repo}/large-files?page=&limit=` | Whether the repository takes files, how many it has, their bytes, and the files, the largest first: `{on, incomplete, count, bytes, files: [{sha256, size, came_by, added_at, unused_since}]}`. For whoever may read the repository. `came_by` is `upload`, `fork` or `merge`. `incomplete` is true while the server still looks for [files that came with commits](#the-store), and after it gave up |
| `PUT /repos/{owner}/{repo}/large-files` with `{"on": false}` | Turns Git LFS off or on. For whoever administers the repository |

**Off** stops new uploads and new locks. What is there can still be downloaded, or clones of older commits would break. Files that belong to commits of a merge or a fork still come along.

## The protocol

At `<address of the repository>/info/lfs`, with and without `.git`, as git-lfs finds it: `objects/batch` with the transfer `basic`, `objects/verify`, and `locks`. The [description of git-lfs](https://github.com/git-lfs/git-lfs/tree/main/docs/api) says what these do. Repositories with SHA-1 and with SHA-256 work the same. Files always have SHA-256.

- **Signing in** needs a token with `read:repository` or `write:repository`, as the password with any username, or in `Authorization: Bearer`. Passwords are not accepted. A public repository can be read without a token.
- **Over SSH** git-lfs asks `git-lfs-authenticate` for a credential and then uses HTTP. The credential is for one repository, for reading or for writing, and for 30 minutes. It works only while the SSH key exists, and its owner's permissions are checked at every request and once more at the end of an upload. It opens nothing else, neither the API nor Git. The server needs `public_url` for this, to name its address.
- **A proxy** in front of the server has to let bodies of this size through, and should not collect them first. Caddy as in [INSTALL.md](INSTALL.md#https-with-a-proxy) has no limit unless one is set.
- **`git-lfs-transfer`**, which would send the files through SSH itself, is not there. git-lfs notices and goes on as above.
- **Downloads** can continue after being cut off: `Range` with one byte range, and `If-Range`.
- **Locks** are only a list. git-lfs checks this list before a push, and stops if somebody else has locked a file being pushed. The server lets a push without git-lfs through. Whoever may write can lock, and can take away their own locks. Taking away somebody else's needs the right to administer the repository.

**Everything that is missing gives the same error:** a repository that does not exist and one that you may not see; a file that does not exist, one with a different size, and one that only another repository has. Nobody learns that somebody else has a file: whoever uploads it has to send all of it, and a pointer in a commit gives nobody the file behind it.

## The store

`<data>/large-files/ab/cd/<sha256>`, each file once, whoever has it. `bs.large` does this and knows nothing of Git LFS, so that attachments and packages can use it later. `bs.lfs` is Git LFS.

**An upload** is written to `large-files/tmp`, hashed on the way, synced, moved into its place, and the directory is synced. Then one transaction writes the row of the file and the reference of the repository, and only then does the client get its 200. A file that is there already is replaced with the same bytes. That heals a damaged one, and takes as long as a new upload. `objects/verify` looks at the disk, not only at the row.

**A repository has a file** (`lfs_files`) because somebody uploaded it there, because the repository is a fork, or because a merge request brought commits that need it. A fork gets all files of its original, by reference, and again when it syncs with the original, also if it has all commits already. Commits that move from one repository into another take along the files they point to, if the first repository has them, also if the second one knew the pointer but not the file. The commits are compared with the branch that is to get them, because another branch can have them without their files. That happens when a merge request is opened, gets commits, is brought up to date or is to go into another branch, and once more at the merge, for files that were uploaded late.

**What is a pointer.** git-lfs 3.8.1 reads the first 1024 bytes of a file. If they are a pointer, it checks out the large file, whatever the size of the file is and whatever comes after them. Blanks around the pointer do not matter. Blood Source decides the same way everywhere, in `bs.files.pointer_in`: when commits bring files, on pages, and under `media/`. Pages do not look into files over 64 KiB for this.

**Pages are kept in memory** by their commit, so they may only say what the pointer says. Whether the repository has the file, and whether somebody may read it, can change without a commit. A page that shows that needs it in its key in `bs.web.page.page_cache_key_from`, or has to ask for it separately. `media/` and the addresses above are never kept.

**When looking takes too long.** Somebody waits while a merge request is opened or merged, so looking for pointers in its commits then ends after 10 seconds, or when files over 4 KiB have come to 128 MiB together. Git has to read all of a file for its beginning. Small files are read in pieces, and only pointers are kept, so there is no limit to their number but the time. The merge request is never refused for this. Instead the task `merge.files` looks again, for up to 2 hours. Until it is done, `incomplete` is true, the log has a warning, and the task is in the list of the administration. It stays there if it fails.

**When a file goes.** Two steps, each with 30 days, so a file that nobody needs any more takes up to about two months:

1. The task `large-files` reads all small files of a repository, in every object that Git still has: branches, tags, merge requests, and commits that were replaced and are kept for 30 days. It does so once a day if something was pushed or uploaded, else once a week. A file that none of them names is marked. That can be wrong, and the next look corrects it.
   After 30 days with a mark, the repository loses it, but only after a thorough look, once for all such files: every byte of every file in Git is searched for their hashes, and `git fsck --full` compares every object with its id. A file that is found is in use again. If anything is damaged, if Git gives up, or if somebody pushes meanwhile, all files stay, and the server tries again the next day.
2. A file that no repository has is marked in the store and deleted 30 days later. The transaction that deletes the row checks again that no repository uses the file, and after it nobody can refer to the file any more. While a backup runs, nothing is deleted.

An upload, a batch request from git-lfs before a push, or a new commit with the pointer saves a file at any time.

**When in doubt, a file stays:**

- It need not be a pointer that Blood Source understands. In a file of at most 4 KiB, `sha256:` and the hash are enough to prevent a mark: a pointer from before Git LFS had its name, one with extensions, or one in the middle of a conflict. Before a file goes, its hash alone is enough, anywhere in a file of any size.
- A look that may have missed something marks nothing and deletes nothing: if an object cannot be read, if the refs in Git are not those in the database, if something was pushed meanwhile, or if a push is open, also one that a crash cut short. If it would mark something, it also follows all branches, tags and merge requests, and marks nothing if an object is missing there. What is damaged or missing is an error, and the log says which repository it is.
- A deleted repository keeps its files until it is deleted for good.

## Limits

[CONFIGURATION.md](CONFIGURATION.md#settings) has the settings.

| What | Default | What happens beyond it |
|---|---|---|
| One file | 5 GB | 422 for this file |
| All files of an owner together | 50 GB | 507 for this file |
| Free space on the disk that uploads leave | 1 GB | 507 |
| Uploads at once | 24 | The next one waits for a place, up to a minute |
| Uploads at once of one person, with their agents | 8 | 429, and git-lfs tries again |
| Objects in one batch | 1000 | 413. git-lfs asks for 100 |
| Locks of a repository | 10,000 | 403 |

- **Uploads have places of their own**, apart from pages, from Git and from downloads. They wait and give way [as everything slow does](ARCHITECTURE.md#slow-clients): one address has at most three quarters, and those who send almost nothing lose their place when somebody else needs it.
- **Eight for one person** is what git-lfs opens. With fewer, a push with large files would fail, because git-lfs gives up on a file after eight refusals.
- **The sum of an owner** counts each file once, no matter how many of their repositories have it, including forks and deleted repositories that can still be restored. So a file that counts already can be uploaded again when nothing else fits, for example to heal it. That holds for those who may read a repository that has it. For anybody else it is as if it were new, so that the answer tells nothing. What others bring with merge requests does not count, also not while somebody uploads it again. A fork is never refused for this.
- The size is known before the first byte: it is in the address. So nobody can send more than was announced.
- **Only what arrives takes room.** An upload begins if the disk has room for all of it next to the free space above, and that is checked again before every piece that is written. What somebody announced and has not sent yet counts for their own next uploads, never for those of others, neither on the disk nor for the limit of an owner. If two people upload to one owner and only one of the files fits, the one that is done first stays, and the other gets 507 at the end.
- **An upload that hardly moves ends by itself**, also when nobody waits for its place: when the server has waited 30 seconds for a client and less than 16 KiB came meanwhile, it answers 408 and removes what had arrived. Then the 30 seconds begin again. So a line needs about 550 bytes a second. There is no limit for the whole upload: one that keeps to just that speed can go on for days. It holds no more of the disk than what it has sent, and one of the eight places of that person.
- **The free space that uploads leave is for everything else:** the database, directories, and what the file system itself writes down about files. Those are not counted when an upload looks for room. A file counts with whole blocks of the disk.
- **Btrfs tells late what is free.** It counts new files only when it has written everything down, every 30 seconds by default. Until then an upload does not see what has just arrived, so on a disk that is nearly full, uploads can take some of the space that they should leave: at most what arrives in that time. Nothing is lost: if the disk is really full, the upload gets 507.

## Backup, and finding damage

`backup` copies the database first and then the files that it names, so a backup is whole while people upload. Files that the last backup has are linked, not copied. A damaged or missing file is reported and does not stop the rest. `backup verify` compares every file with its hash.

`doctor` finds files that are missing, have the wrong size or belong to nobody. With `--full` it reads all of them and compares the hashes. A missing or damaged file heals when anybody who has it uploads it again: `git lfs push --all origin`.

Backups use format 4 since large files were added. Older ones can still be restored.

## Measured
On 2026-12-28, with the release build, git-lfs 3.8.1 and Git 2.56, client and server on the machine that [PERFORMANCE.md](PERFORMANCE.md) describes, so without a network between them:

| What | Time | Memory of the server |
|---|---|---|
| Upload 1 GiB (three times, `curl`) | 0.85 to 0.92 s | 37 MiB, as before |
| Download 1 GiB (three times, `curl`) | 0.20 to 0.23 s | 37 MiB, as before |
| Push a commit with 1 GiB, with git-lfs | 1.0 s | 34 MiB |
| Clone it | 1.8 s | 37 MiB |
| Ask for 1,000 files in one batch | 10 ms or less | 39 MiB |
| Push 200 images of 1 MB | 2.5 s | 52 MiB |
| The thorough look before a file goes, in the repository of Rust: 3.7 million objects, 1.2 GB | 209 s, while other programs kept half of the cores busy | 32 MiB, without Git's own |

A repository with 40 images of 1 MB in 5 versions, over HTTP: a clone downloads 40 MB into `.git`, and with a committed `.lfsconfig` that has `fetchexclude = *` it is 0.2 MB. `git lfs pull --include 7.png --exclude ""` then gets one image.

These are single runs on a fast disk, not a comparison with other servers.
