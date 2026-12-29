# Large files

Git LFS, and the store of files below it. People and agents use the ordinary `git` with [git-lfs](https://git-lfs.com): nothing has to be set up on the server, and nothing in the repository but a line in `.gitattributes`, which `git lfs track` writes.

```sh
git lfs install            # once on each machine
git lfs track '*.png'      # once in each repository
git add .gitattributes picture.png && git commit -m "Add a picture" && git push
```

In Git there is then a *pointer* instead of the file, a text of about 130 bytes with the file's SHA-256 and size. The file itself goes over HTTP into the store.

## What each address gives

| Address | What it gives |
|---|---|
| `raw/…` on the web and `raw` in the API | The pointer, as it is in Git |
| `media/…` on the web and `media` in the API | The file. If the repository does not have it, the pointer |
| `contents/{path}` in the API | The pointer, and `lfs_oid` and `lfs_size` of the file, also in the list of a directory |
| Pages | The file. If the repository does not have it, they say so and show the pointer. A README that is itself in Git LFS is only linked: nobody waits for a large file on the first page of a repository |
| Archives | The file up to 32 MiB, [see below](#archives) |

For `raw`, `media` and the API that is what Forgejo 17.0.5 and Gitea 28.5.0 returned on 2026-12-27 (only Gitea returned `lfs_oid` and `lfs_size`). Their archives had the pointers.

Our own addresses, with `/api/blood-source/v1` in front:

| Request | What it does |
|---|---|
| `GET /repos/{owner}/{repo}/large-files?page=&limit=` | Whether the repository takes files, how many it has, their bytes, and the files, the largest first: `{on, most_in_commit, count, bytes, unused, unused_bytes, removal, files: [{sha256, size, came_by, added_at, unused_since, paths, places}]}`. `came_by` is `upload`, `fork` or `merge`. `paths` are the first three places in the default branch where it is used, of `places`. Only the first 50,000 files and directories of the branch are looked through for them. `removal` is what became of the last [request to remove the unused files](#unused-files): `{looking, failed, ended_at, count, bytes, clock_ahead, message}`, or null |
| `PUT /repos/{owner}/{repo}/large-files` with `{"on": false}` or `{"most_in_commit": 10000000}` | Turns Git LFS off or on, and sets [the limit for ordinary commits](#large-files-in-ordinary-commits). `0` takes it away |
| `DELETE /repos/{owner}/{repo}/large-files/unused` | Asks for the unused files to go [without the wait](#unused-files). The answer is 202 with `removal` as above, because the server searches first |
| `GET /repos/{owner}/{repo}/large-files/locks?after=`, `DELETE …/locks/{id}` | The locks, and taking one away: one's own, or anybody's for whoever administers the repository |
| `GET /repos/{owner}/{repo}/large-files/history`, `POST` to look again | [The largest files in history](#large-files-in-ordinary-commits), as they were at the last look |
| `GET /repos/{owner}/{repo}/large-files/setup`, `POST` to set it up | [The ready-made setup](#keeping-large-files-out-of-clones) |

What only reads is for whoever may read the repository. Changing the settings, removing unused files and looking at the history is for whoever administers it, and the setup for whoever may push.

**Off** stops new uploads and new locks. What is there can still be downloaded, or clones of older commits would break. Files that belong to commits of a merge or a fork still come along.

### Archives

`archive/main.zip` and `.tar.gz` have the real files, so that a download is of use without git-lfs. As in a clone, that goes for files that `.gitattributes` gives to git-lfs (`filter=lfs`). These stay pointers:

- a file that the repository does not have,
- a file over 32 MiB, because Git holds each file whole in memory while it writes an archive,
- a pointer with more than 1024 bytes, because nothing has counted its file,
- the largest ones, if all of them together would take more than a quarter of `git.archive_mb` (2 GiB unless it was changed) or are more than 20,000.

The server looks through the whole version for this (one with more than 1,000,000 files and directories has no archive at all), and the filter counts once more what it writes. If a file cannot be read after all while the archive is made, or the filter does not start or fails, the download breaks off. It never ends as if it were whole.

The archive of a commit changes when one of its large files comes later or is lost, and so does its `ETag`. Whoever needs the same bytes each time takes the archive of a commit whose files are all there. `git archive --remote` over SSH always has the pointers.

`git archive` does the work, and the server gives it a filter: `blood-source lfs-filter`, which Git starts once for each archive. It gets the hashes of the files that the repository has, and gives no other. What else comes to it, it hands back unchanged, because Git must not go on without an answer (`filter.lfs.required`).

## Keeping large files out of clones

The settings of a repository, and the page that creates one, can write the setup: which kinds of files go into Git LFS, and whether a clone leaves them out. It is off unless somebody asks for it. It makes one commit, as if whoever asked had pushed it, so all rules for pushes count. On a protected branch it goes to a branch of its own, `large-files`, with a merge request.

- **`.gitattributes`** gets a line for each pattern, as `git lfs track` writes it. What is there stays as it is. If the file is no text, or has more than 256 KB, nothing is changed.
- **`.lfsconfig`** gets `fetchexclude = *`, if wanted. If somebody has chosen there what to leave out, such as `raw/**`, that stays, and the answer and the settings say so (`kept`, `own_left_out`). A clone then has small pointers in place of the large files, whatever their number. `git lfs pull --include='art/*' --exclude=''` gets those that somebody needs.
- **Whoever has no git-lfs** sees pointers, small texts, in place of the files, with or without this setting. If they change such a file and commit it, it goes into an ordinary commit.
- **Files that are in ordinary commits already** stay there. git-lfs shows them as changed in a fresh clone until somebody converts them: `git add --renormalize . && git commit`. The setup says how many there are.

`POST …/large-files/setup` takes `{kinds, patterns, leave_out, propose}`. `kinds` are `images`, `design`, `video`, `audio`, `documents` and `archives`, and `GET` says which patterns each has. `patterns` are one's own, such as `*.blob`, with letters, digits and `. - _ * /`. `propose` makes the merge request. The answer is `{commit, branch, merge_request, kept}`.

## Large files in ordinary commits

A file in an ordinary commit is in every clone, for good, also after it was deleted.

- **A hint.** If a push brings binary files of 1 MB and more in ordinary commits, 5 MB of them together, its output says so and names the command that helps. Pushes of less than 2 MB are not looked into. The whole search may take 3 seconds, and then there is no hint.
- **A limit.** Whoever administers a repository can set the most bytes that one file in an ordinary commit may have. A push with a larger one is refused before anything is accepted, and the answer has the `git lfs migrate` command that moves it into Git LFS. Every new file counts, whatever is in it and however many there are. If the server cannot look at all of them within a minute, Git cannot read one of them, or the server cannot be sure that Git named all of them, the push is refused too, and can be tried again. The API and the pages that change files keep to it too. Files that the repository had before the limit stay. A merge request from a fork can still bring one: only pushes to the repository itself are looked into.
- **The largest files in history.** The settings show the 50 largest files in all versions, with one path of each. Reading them can take minutes in a large repository, so it happens in the background when somebody asks for it.
- **Taking them out of history** changes the id of every commit since then, so the server never does it. Everybody who works with the repository has to agree, and to clone again afterwards:

```sh
git clone --bare <address> tool.git && cd tool.git
git lfs migrate import --everything --include='*.psd'
git lfs push --all origin
git push --force --all && git push --force --tags
```

Without a limit, the search costs a small push nothing that could be measured: 40 pushes of one small commit each took 128 ms at best with it, with a limit and without either. A push of 40 images of 3 MB took 0.3 s longer than its 9 s. Measured on 2026-12-28, on a busy laptop.

## Small pictures

`?preview=320` on a `media/` address, on the web and in the API, answers with a small copy of a picture: its longest side has at most 160, 320, 640 or 1280 pixels, whichever is the next one up. So a grid of pictures loads quickly, and an agent can look at one without a clone and without much text in its context.

- PNG, JPEG, GIF, WebP and BMP, up to 40 MB and 40 million pixels, a JPEG up to 200 million. Of a GIF it is the first picture. A JPEG comes back as a JPEG that stands upright, a picture with transparent parts as a PNG.
- A picture that is small already comes as it is. So does a file of up to 3 MB that no small one can be made of, such as an SVG. For a larger one the answer is 404 with the code `no-preview`.
- **A picture can come from anybody.** So reading it is the work of a process of its own, `blood-source preview`, with at most 512 MB of memory, 10 seconds of processor time, and one to four of them at once.
- **What is remembered as "has no preview"** is only what the picture itself is to blame for: the decoder says that it is damaged or of a kind that it does not know, or reading it needs more memory or more time on the processor than there is for one. Everything else is tried again when somebody asks the next time. If the clock ran out because the machine was busy, there is only none for now. If the process could not read its input or write its answer, broke off by a fault of its own, or was ended by a signal, the answer is an error, and the log says how it ended.
- **The server itself never has the picture in memory.** The process gets the open file of a large file, and Git writes any other one to it in pieces.
- **The process is shut in** before it reads the first byte. It gets no new privileges and leaves no core dump. It can write no file, so its answer goes into a pipe. It can start no process and have no more than 16 descriptors, and it does not have the lock on the Gits of the server. A filter lets it make only the calls of the system that reading, counting and answering need, so it can open neither files nor connections. All that works without root, on x86-64 and arm64, and `tests/smoke` makes pictures of every format with it on both. Where the kernel does not have one of these, or a filter around the server forbids it, the picture is made all the same with the others.
- They are kept in `<data>/cache/previews`, up to 256 MB, and the oldest go first. Each repository has its own, so that the time of an answer tells nobody that somebody else has the same picture. They are not in a backup, and can be deleted at any time.

## The protocol

At `<address of the repository>/info/lfs`, with and without `.git`, as git-lfs finds it: `objects/batch` with the transfer `basic`, `objects/verify`, and `locks`. The [description of git-lfs](https://github.com/git-lfs/git-lfs/tree/main/docs/api) says what these do. Repositories with SHA-1 and with SHA-256 work the same. Files always have SHA-256.

- **Signing in** needs a token with `read:repository` or `write:repository`, as the password with any username, or in `Authorization: Bearer`. [The token of a job](ACTIONS.md#the-token-of-a-job) works in the same way, for what the job may do with `contents`. Passwords are not accepted. A public repository can be read without a token.
- **Over SSH** git-lfs asks `git-lfs-authenticate` for a credential and then uses HTTP. The credential is for one repository, for reading or for writing, and for 30 minutes. It works only while the SSH key exists, and its owner's permissions are checked at every request and once more at the end of an upload. It opens nothing else, neither the API nor Git. The server needs `public_url` for this, to name its address.
- **A proxy** in front of the server has to let bodies of this size through, and should not collect them first. Caddy as in [INSTALL.md](INSTALL.md#https-with-a-proxy) has no limit unless one is set.
- **`git-lfs-transfer`**, which would send the files through SSH itself, is not there. git-lfs notices and goes on as above.
- **Downloads** can continue after being cut off: `Range` with one byte range, and `If-Range`.
- **Locks** are only a list. git-lfs checks this list before a push, and stops if somebody else has locked a file being pushed. The server lets a push without git-lfs through. Whoever may write can lock, and can take away their own locks. Taking away somebody else's needs the right to administer the repository.

**Everything that is missing gives the same error:** a repository that does not exist and one that you may not see; a file that does not exist, one with a different size, and one that only another repository has. Nobody learns that somebody else has a file: whoever uploads it has to send all of it, and a pointer in a commit gives nobody the file behind it.

### A pull that never ends

`git pull`, `git clone` or `git checkout` can stand still for good after the last large file has arrived. The cause is in git-lfs, not in the server. Its filter starts listening for finished downloads in a goroutine of its own. If all downloads end before that goroutine runs, the filter waits for a message that never comes. It is rare and needs a small download on a busy machine.

We met it with git-lfs 3.8.1, the newest release on 2026-12-29. The same code is in 3.4.0, 3.5.1, 3.6.1, 3.7.0, 3.7.1 and 3.8.0, so an older version is no way out. End the pull with Ctrl+C and run it again without the filter. `git lfs pull` listens before it starts. This is also the safe way in scripts:

```
GIT_LFS_SKIP_SMUDGE=1 git pull
git lfs pull
```

## The store

`<data>/large-files/ab/cd/<sha256>`, each file once, whoever has it. `bs.large` does this and knows nothing of Git LFS, so that others can use it: `bs.lfs` is Git LFS, and `bs.attachments` has the [files at issues and comments](ISSUES-AND-MERGE-REQUESTS.md#files-at-issues-and-comments). Packages come later.

**An upload** is written to `large-files/tmp`, hashed on the way, synced, moved into its place, and the directory is synced. Then one transaction writes the row of the file and the reference of the repository, and only then does the client get its 200. A file that is there already is replaced with the same bytes. That heals a damaged one, and takes as long as a new upload. `objects/verify` looks at the disk, not only at the row.

**A repository has a file** (`lfs_files`) because somebody uploaded it there, because the repository is a fork, or because a merge request brought commits that need it. A fork gets all files of its original, by reference, and again when it syncs with the original, also if it has all commits already. Commits that move from one repository into another take along the files they point to, if the first repository has them, also if the second one knew the pointer but not the file. The commits are compared with the branch that is to get them, because another branch can have them without their files. That happens when a merge request is opened, gets commits, is brought up to date or is to go into another branch, and once more at the merge, for files that were uploaded late.

**What is a pointer.** git-lfs 3.8.1 reads the first 1024 bytes of a file. If they are a pointer, it checks out the large file, whatever the size of the file is and whatever comes after them. Blanks around the pointer do not matter. Blood Source decides the same way everywhere, in `bs.files.pointer_in`: when commits bring files, on pages, and under `media/`. Pages do not look into files over 64 KiB for this.

**Pages are kept in memory** by their commit, so they may only say what the pointer says. Whether the repository has the file, and whether somebody may read it, can change without a commit. A page that shows that needs it in its key in `bs.web.page.page_cache_key_from`, or has to ask for it separately. `media/` and the addresses above are never kept.

**When looking takes too long.** Somebody waits while a merge request is opened or merged, so looking for pointers in its commits then ends after 10 seconds, or when files over 4 KiB have come to 128 MiB together. Git has to read all of a file for its beginning. Small files are read in pieces, and only pointers are kept, so there is no limit to their number but the time. The merge request is never refused for this. Instead the task `merge.files` looks again, for up to 2 hours. Until it is done, `incomplete` is true, the log has a warning, and the task is in the list of the administration. It stays there if it fails.

**When a file goes.** Two steps, each with 30 days, so a file that nobody needs any more takes up to about two months:

1. The task `large-files` reads all small files of a repository, in every object that Git still has: branches, tags, merge requests, and commits that were replaced and are kept for 30 days. It does so once a day if something was pushed or uploaded, else once a week. A file that none of them names is marked. That can be wrong, and the next look corrects it.
   After 30 days with a mark, the repository loses it, but only after a thorough look, once for all such files: every byte of every file in Git is searched for their hashes, and `git fsck --full` compares every object with its id. A file that is found is in use again. If anything is damaged, if Git gives up, or if somebody pushes meanwhile, all files stay, and the server tries again the next day.
2. A file that no repository and no attachment has is marked in the store and deleted 30 days later. The transaction that deletes the row checks again that nothing uses the file, and after it nobody can refer to the file any more. While a backup runs, nothing is deleted.

An upload, a batch request from git-lfs before a push, or a new commit with the pointer saves a file at any time.

**When in doubt, a file stays:**

- It need not be a pointer that Blood Source understands. In a file of at most 4 KiB, `sha256:` and the hash are enough to prevent a mark: a pointer from before Git LFS had its name, one with extensions, or one in the middle of a conflict. Before a file goes, its hash alone is enough, anywhere in a file of any size.
- **A list of all objects may not be whole.** Git walks through `objects/` in the order in which the directory gives it, with `pack` somewhere among the others. So it leaves out what moves from one place to another meanwhile, and still ends well. While the server lists or checks objects, its own packing therefore takes nothing away from that repository. New packs are kept ready until the next time, and packing goes on with other repositories. The server also looks at the packs, their indexes and the loose objects before and after: if one of them went or was replaced, also under the same name, the look counts for nothing. The daily one begins again after 10 minutes, and one that somebody asked for as after a push. However often that happens, no file goes.
- **What Git does not say.** The look also counts for nothing if the server cannot open a pack or an index, if a pack has no index, or if Git writes any warning although it ends well. The same holds for a repository that borrows objects from another one (`objects/info/alternates`), because Git does not list those. The server never makes such a repository. The log and the list of the administration say what to do.
- **What is saved while a look goes on is not judged by it.** That holds for uploads, for batch requests, and for what a fork or a merge request brings. The database notes in which look a file was last saved, so no clock decides it. If the clock went back during a look and still is, the look marks nothing and deletes nothing. If it is right again by then, the look counts: a file only goes if its time was over when the look began, and a new mark begins [no earlier than now](BACKGROUND-WORK.md#what-is-deleted-for-its-age).
- **If no place for Git is free**, the look has not begun. It says so, in other words than for packs that changed, and tries again.
- A look that may have missed something marks nothing and deletes nothing: if an object cannot be read, if the refs in Git are not those in the database, if something was pushed meanwhile, or if a push is open, also one that a crash cut short. If it would mark something, it also follows all branches, tags and merge requests, and marks nothing if an object is missing there. What is damaged or missing is an error, and the log says which repository it is.
- A deleted repository keeps its files until it is deleted for good.

### Unused files

The settings show how many files nothing in Git points to, and whoever administers the repository can have them go without the first 30 days. Nothing is deleted at that moment, because the mark comes from the daily look, which does not read files over 4 KiB. The task `unused-files` does the thorough look first, as described above, and its end deletes what had a mark when somebody asked and what nothing names. If somebody pushes meanwhile, it begins again, up to five times. The settings show that it is searching, and then what went. It can have to [wait for another search](BACKGROUND-WORK.md#lanes), but not for packing. The store keeps the files for its own 30 days all the same, and uploading one again brings it back.

Only marks strictly older than the request count. While a request can still run, even on a retry, a new mark in that repository gets at least the time of the request. So a file marked later stays even if the clock goes back and catches up while the request waits. Its own 30 days can start later. The waits of other repositories do not change.

If the time of the request is in the future when the server starts or finishes looking, nothing is removed. The server cannot tell which files already had a mark when somebody asked. The settings say to ask again. In the API, `removal.failed` and `removal.clock_ahead` are true and `removal.message` says what to do. Otherwise `clock_ahead` is false and `message` is null. Only a new request can remove the files early, even after the clock catches up.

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

- **Who may upload is decided before the file comes**, and so is whether they have too many uploads going already. Whether the server has a place for them is another matter: they wait for it, and a slow upload gives way. A refusal costs a client nothing but the question, and nobody without the rights takes a place from others. It is all asked again at the end. An [attachment](ISSUES-AND-MERGE-REQUESTS.md) follows the same rules, and its limits hold while it arrives, whether its size was announced or not. No file is ever in the memory of the server as a whole.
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

Backups include large files since backup format 4. Older ones can still be restored.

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
| Attach 95 MiB, while other programs kept the machine busy | 1.2 s | 35 MiB |
| An archive with 100 files of 1 MB, development build | 1.3 s as `.zip`, 1.2 s as `.tar.gz` | 8 MiB for Git, 13 MiB for the filter |
| The thorough look before a file goes, in the repository of Rust: 3.7 million objects, 1.2 GB | 209 s, while other programs kept half of the cores busy | 32 MiB, without Git's own |

Making a small picture of a PNG, with the development build: 0.04 s and 21 MiB for 1600 × 1200, 0.33 s and 59 MiB for 4000 × 3000, 1.2 s and 166 MiB for 7000 × 5700. After that it comes from the cache.

A repository with 40 images of 1 MB in 5 versions, over HTTP: a clone downloads 40 MB into `.git`, and with a committed `.lfsconfig` that has `fetchexclude = *` it is 0.2 MB. `git lfs pull --include 7.png --exclude ""` then gets one image.

These are single runs on a fast disk, not a comparison with other servers.
