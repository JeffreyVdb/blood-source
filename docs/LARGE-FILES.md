# Large files

Git LFS, and the store of files below it. People and agents use the ordinary `git` with [git-lfs](https://git-lfs.com): nothing has to be set up on the server, and nothing in the repository but a line in `.gitattributes`, which `git lfs track` writes.

```sh
git lfs install            # once on each machine
git lfs track '*.png'      # once in each repository
git add .gitattributes picture.png && git commit -m "Add a picture" && git push
```

In Git there is then a *pointer* instead of the file, a text of about 130 bytes with the file's SHA-256 and size. The file itself goes over HTTP into the store.

The pages for this come later. What is there is the protocol, the store and the addresses of the API below.

## For whom what is where

| Address | What it gives |
|---|---|
| `raw/…` on the web and `raw` in the API | The pointer, as it is in Git |
| `media/…` on the web and `media` in the API | The file. If the repository does not have it, the pointer |
| `contents/{path}` in the API | The pointer, and `lfs_oid` and `lfs_size` of the file |
| Archives | The pointers |

That is what Forgejo 17.0.5 and Gitea 28.5.0 answered on 2026-12-27, `lfs_oid` and `lfs_size` only Gitea. An archive with pointers also keeps the hash and the size of an archive the same whether a file is there or not, and one request cannot make the server send gigabytes that nobody expects.

Our own addresses, with `/api/blood-source/v1` in front:

| Request | What it does |
|---|---|
| `GET /repos/{owner}/{repo}/large-files?page=&limit=` | Whether the repository takes files, how many it has, their bytes, and the files, the largest first: `{on, count, bytes, files: [{sha256, size, came_by, added_at, unused_since}]}`. For whoever may read the repository. `came_by` is `upload`, `fork` or `merge` |
| `PUT /repos/{owner}/{repo}/large-files` with `{"on": false}` | Turns Git LFS off or on. For whoever administers the repository |

**Off** ends uploads and locks. What is there can still be downloaded, or clones of older commits would break. Files that belong to commits of a merge or a fork still come along.

## Small pictures

`?preview=320` on a `media/` address, on the web and in the API, answers with a small copy of a picture: its longest side has at most 160, 320, 640 or 1280 pixels, whichever is the next one up. So a grid of pictures loads quickly, and an agent can look at one without a clone and without much text in its context.

- PNG, JPEG, GIF, WebP and BMP, up to 40 MB and 40 million pixels, a JPEG up to 200 million. Of a GIF it is the first picture. A JPEG comes back as a JPEG that stands upright, a picture with transparent parts as a PNG.
- A picture that is small already comes as it is. So does a file of up to 3 MB that no small one can be made of, such as an SVG. For a larger one the answer is 404 with the code `no-preview`.
- **A picture can come from anybody.** So reading it is the work of a process of its own, `blood-source preview`, with at most 512 MB of memory, 10 seconds of processor time, and one to four of them at once. One that ends the process has no preview, and that is remembered.
- They are kept in `<data>/cache/previews`, up to 256 MB, and the oldest go first. Each repository has its own, so that the time of an answer tells nobody that somebody else has the same picture. They are not in a backup, and can be deleted at any time.

## The protocol

At `<address of the repository>/info/lfs`, with and without `.git`, as git-lfs finds it: `objects/batch` with the transfer `basic`, `objects/verify`, and `locks`. The [description of git-lfs](https://github.com/git-lfs/git-lfs/tree/main/docs/api) says what these do. Repositories with SHA-1 and with SHA-256 work the same. Files always have SHA-256.

- **Signing in** needs a token with `read:repository` or `write:repository`, as the password with any name, or in `Authorization: Bearer`. Passwords are not looked at. A public repository can be read without.
- **Over SSH** git-lfs asks `git-lfs-authenticate` for a credential and then uses HTTP. The credential is for one repository, for reading or for writing, and for 30 minutes. It counts only as long as the key is there, and what its owner may do is asked at every request, and once more at the end of an upload. It opens nothing else, neither the API nor Git. The server needs `public_url` for this, to name its address.
- **A proxy** in front of the server has to let bodies of this size through, and should not collect them first. Caddy as in [INSTALL.md](INSTALL.md#https-with-a-proxy) has no limit unless one is set.
- **`git-lfs-transfer`**, which would send the files through SSH itself, is not there. git-lfs notices and goes on as above.
- **Downloads** can go on where they were cut: `Range` with one part, and `If-Range`.
- **Locks** are a list, as elsewhere. git-lfs asks for it before a push, and stops if somebody else has locked a file in it. The server lets a push without git-lfs through. Whoever may write can lock, and can take away their own locks. Taking away somebody else's needs the right to administer the repository.

**Everything that is not there, sounds the same:** a repository that does not exist and one that you may not see; a file that nobody has, one with another size, and one that only another repository has. Nobody learns that somebody else has a file: whoever uploads it has to send all of it, and a pointer in a commit gives nobody the file behind it.

## The store

`<data>/large-files/ab/cd/<sha256>`, each file once, whoever has it. `bs.large` does this and knows nothing of Git LFS, so that others can use it: `bs.lfs` is Git LFS, and `bs.attachments` has the [files at issues and comments](ISSUES-AND-MERGE-REQUESTS.md#files-at-issues-and-comments). Packages come later.

**An upload** is written to `large-files/tmp`, hashed on the way, synced, moved into its place, and the directory is synced. Then one transaction writes the row of the file and the reference of the repository, and only then the client gets its 200. A file that is there already is replaced with the same bytes. That heals a damaged one, and takes as long as for a new one.

**A repository has a file** (`lfs_files`) because somebody uploaded it there, because the repository is a fork, or because a merge request brought commits that need it. A fork gets all files of its original, by reference, and again when it follows it. Commits that go from one repository into another take the files along that they point to, if the first repository has them. If a file comes later than the merge request, it is fetched at the merge.

**When a file goes.** Two steps, each with 30 days, so a file that nobody needs any more takes up to about two months:

1. The task `large-files` reads all small files of a repository, in every object that Git still has: branches, tags, merge requests, and commits that were replaced and are kept for 30 days. It does so once a day if something was pushed or uploaded, else once a week. A file without a pointer is marked. After 30 days without one, the repository loses it, unless something was pushed while it looked.
2. A file that no repository and no attachment has is marked in the store and deleted 30 days later. The transaction that deletes the row asks again, and after it nobody can refer to the file any more. While a backup runs, nothing is deleted.

An upload, a question of git-lfs before a push, or a new commit with the pointer saves a file at any time. A repository that Git cannot read keeps all of its files. A deleted repository keeps them until it is deleted for good.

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
- **Eight for one person** is what git-lfs opens. With fewer, a push with large files would fail, because git-lfs gives up a file after eight refusals.
- **The sum of an owner** counts each file once, whatever number of their repositories has it, also in forks and in deleted repositories that can still come back. What others bring with merge requests does not count. A fork is never refused for this.
- The size is known before the first byte: it is in the address. So nobody can send more than was announced, and the room for all uploads that are going on is set aside.

## Backup, and finding damage

`backup` copies the database first and then the files that it names, so a backup is whole while people upload. Files that the last backup has are linked, not copied. A damaged or missing file is reported and does not stop the rest. `backup verify` compares every file with its hash.

`doctor` finds files that are missing, have the wrong size or belong to nobody. With `--full` it reads all of them and compares the hashes. A missing or damaged file heals when anybody who has it uploads it again: `git lfs push --all origin`.

Backups have format 4 since large files are there. Older ones can still be restored.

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

Making a small picture of a PNG, with the development build: 0.04 s and 21 MiB for 1600 × 1200, 0.33 s and 59 MiB for 4000 × 3000, 1.2 s and 166 MiB for 7000 × 5700. After that it comes from the cache.

A repository with 40 images of 1 MB in 5 versions, over HTTP: a clone downloads 40 MB into `.git`, and with a committed `.lfsconfig` that has `fetchexclude = *` it is 0.2 MB. `git lfs pull --include 7.png --exclude ""` then gets one image.

These are single runs on a fast disk, not a comparison with other servers.
