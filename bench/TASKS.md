# What is measured, and how

Fixed on 2026-12-27, **before anything was measured**. The commit that brought this file is the proof. Whoever changes it later says why, in a commit of its own, and names the results that no longer count.

Before this was written, all three programs were started and looked at: do their pages show the same, which requests does a page make, which addresses does the API have, how long are its answers. No time, memory or CPU was looked at. What we learned that way and what it changed is under [Known differences](#known-differences).

The aim is that somebody from Forgejo or Gitea reads this and finds nothing to object to.

## Who

| | Version | Where from |
|---|---|---|
| Blood Source | this repository | `scripts/build`, a release build with default settings |
| [Forgejo](https://forgejo.org) | 17.0.5, of 2026-12-23 | the official binary |
| [Gitea](https://about.gitea.com) | 28.5.0, of 2026-12-17 | the official binary |

These were the newest stable versions on 2026-12-27. Checksums are in [lock.json](lock.json) and are checked at each download. The signatures of both projects were checked with GnuPG once, for both architectures, when the checksums were written down. Nobody read the source of either project for this: only documentation, the API description that each server gives, and what it does.

## Where

- **Machines.** GitHub's `ubuntu-24.04` (x86-64) and `ubuntu-24.04-arm` (arm64), 4 virtual processors and 16 GB. All programs run on the same machine in the same job, one at a time. CPU cycles are counted on a workstation, because GitHub's machines do not allow it.
- **One image** for all, [image/Containerfile](image/Containerfile): Debian 13 at a fixed digest, packages of a fixed day, in rootless Podman.
- **The same Git for all: 2.54.1.** That is the version in the official container images of Forgejo 17.0.5 and of Gitea 28.5.0. Blood Source shows directories faster from Git 2.52 on, so the version matters to us. Therefore the directory pages are measured once more with Git 2.47.3, which Debian 13 has.
- **The same limits:** 2 processors for the server and 2 others for whoever asks (on x86-64 each pair is one core with two threads), and 4 GB of memory for the server and everything it starts. The network is the loopback of the machine: no real network is in any number.
- **The same disk**, that of the machine. The client writes its clones to memory, so that its disk is not in the time.

## Settings

Blood Source has its defaults. Forgejo and Gitea have their defaults too, except for:

| Setting | Why |
|---|---|
| `[database] DB_TYPE = sqlite3` | All three use SQLite. Forgejo [recommends](https://forgejo.org/docs/v17.0/admin/setup/recommendations/#databasedb_type) it for low to moderate activity |
| `[database] SQLITE_JOURNAL_MODE = WAL` | Default of Forgejo. Gitea [recommends](https://docs.gitea.com/administration/config-cheat-sheet#database-database) it when writes wait for each other. Blood Source uses it too |
| `RUN_MODE = prod` | Default of both, written down to be sure |
| `[server]` addresses and ports, `[security] INSTALL_LOCK`, `[service] DISABLE_REGISTRATION` | What an installed server has. Nobody can register at Blood Source by default |
| `[cron.update_checker] ENABLED = false` | A benchmark should ask nobody on the internet |
| `[cron.git_gc_repos] TIMEOUT`, `[git.timeout] GC` = 15 minutes | Only so that their maintenance of a large repository is not cut off after 60 seconds |

- **Cache:** the default of both, `memory`. Forgejo [recommends](https://forgejo.org/docs/v17.0/admin/setup/recommendations/#cacheadapter) a cache of 100 objects for servers with little activity. A directory with 1,200 entries does not fit into that, so it would make Forgejo look slower. We do not use it.
- **Compression** of pages is off in Forgejo and Gitea by default (`ENABLE_GZIP`) and always on in Blood Source. That costs us CPU time and saves us bytes. It stays as each has it. Bytes are given as they travel.
- **Logs:** the default level of all three is `info`, and at that level all three write one line for each request. They go to a file.
- **SSH:** all three use the OpenSSH of the image, which is the way Forgejo recommends. For Forgejo and Gitea it reads their `authorized_keys` file, which is their default. For Blood Source it asks our program for the key, which is the only way we have, and one more process for each connection.
- **Actions are switched off for each repository** of Forgejo and Gitea (`has_actions: false`, by API, before the first push). `git/git` has workflow files. Both would read them and plan runs at each push, which Blood Source cannot do yet.

### Variants

| Name | What is different |
|---|---|
| `forgejo`, `gitea`, `blood-source` | As above. This is what is compared first |
| `forgejo-durable`, `gitea-durable` | `[git.config] core.fsync = all`, `core.fsyncMethod = fsync`. Blood Source always has Git sync everything to disk that it writes. By default they leave this to Git's own default, which syncs objects but not loose ones, and not refs. All three have Git check what a push brings (`fsckObjects`), Forgejo and Gitea by default too. Only pushes are measured |
| `blood-source-nocache` | `cache.memory_mb = 0`. Blood Source keeps finished answers in memory and gives them out again until something is pushed. In this variant each page view is work, as if the page had just changed. Which requests a browser then makes is recorded on such a server. Forgejo and Gitea keep their default cache, which also holds the last commits of directories. Pages, the mixed load and the browser are measured this way too, and the comparison of the two Gits only this way |
| `forgejo-lean`, `gitea-lean` | What Blood Source does not have yet is switched off, as far as a documented setting does it: units of repositories (issues, pull requests, wiki, projects, packages, actions, releases), Actions, packages, mirrors, the search index for issues, the OAuth2 provider, API documentation, and the timed tasks for mirrors, packages and Actions. Only start and memory are measured |

Issues, merge requests, Actions, packages, a wiki and much more are in Forgejo and Gitea and not in Blood Source. They cost memory and start-up time, also when nobody uses them. Every table of memory or start-up time says so.

## Repositories

| Name | What | Made by |
|---|---|---|
| `git` | [git/git](https://github.com/git/git) at v2.56.0 (`a01895368`): 82,327 commits, 4,854 files, 1,200 entries in `t/`. One branch, no tags | Fetched once |
| `small` | 40 files, 120 commits | [lib/repos.py](lib/repos.py), fixed seed |
| `many` | 50,000 files, 5,000 of them in one directory, 201 commits | the same |
| `images` | 200 pictures of 197 KB that do not compress, 50 of them replaced twice. The README shows 24 | the same |

All are public, belong to the same account `ada`, an administrator, and arrive by `git push` over HTTP. Then each server does its maintenance by its documented means, and nothing is measured until it has finished:
- Forgejo and Gitea: the task `git_gc_repos`, started [through the API](https://forgejo.org/docs/v17.0/admin/config-cheat-sheet/#cron---garbage-collect-all-repositories-crongit_gc_repos).
- Blood Source: `blood-source maintenance run --full`.

## Runs

- **5 rounds.** At first there were to be 7, which took three hours. Before any result had been looked at, rounds, waits, repeats and some pages were cut, a second reader (Gemini Neon, a language model) looked for mistakes, and rule 3 asks for a larger distance. In each round every variant gets one visit with a server that was just started. The order changes from round to round and comes from a fixed seed.
- **One value for each visit:** the median of its requests, or the sum divided by their number for CPU time and bytes.
- **What is printed:** the median of the 5 values, and in brackets the smallest and the largest.
- **Settled** means that the server and everything it started used less than 1% of one processor for 1 second.
- **CPU time** is that of the control group of the container: the server, every Git it starts, and `sshd`. Waiting work counts: after a push the clock of the CPU runs until the server has settled.

### When a number is thrown away

These rules are the same for all programs, and nobody decides by looking at the result:

1. **A visit** does not count if the machine gave more than 2% of its time to other virtual machines meanwhile (`steal` in `/proc/stat`). It is repeated, at most 6 times in a job.
2. **A value** is "too noisy" and not printed if the middle half of its rounds spreads over more than 25% of the median, or if fewer than 4 rounds are left.
3. **Two programs differ** only if their ranges from smallest to largest do not overlap *and* their medians are at least 10% apart. Everything else is called "no clear difference". Counts of requests, bytes and tokens of the agents' tasks are taken once.
4. **On the workstation** a visit does not count if anything else used more than 5% of the cores of the test, or of the other thread on each of them, before or during it.
5. A request that fails, or answers with another status than expected, stops the benchmark. It is not left out.
6. **The client is the limit** if it used more than 80% of its processors. Then the table says so.

## Tasks

### Resources

| Task | How |
|---|---|
| Start | From the moment the program is started until its first answer (`/api/v1/version`). The program itself is in the page cache, its database is not |
| Idle memory | 15 seconds after the start, before anybody asked for a page |
| Idle CPU | Between 5 and 15 seconds after the start |
| Memory under load | During the mixed load below: the largest of the samples, every 20 ms |
| Memory after load | 3 seconds after the mixed load |
| CPU for each page, each Git operation | As described above |
| Disk | Reads and writes of the control group, for Git operations. Size of the repositories and of everything after maintenance. Size of the program and of its download |
| CPU cycles and instructions | On the workstation, user space only: page views of all pages, a clone and small pushes |

**Memory is always given in parts**, from `memory.stat` of the control group: `anon` (what the processes have allocated; the number that is compared), `file` (page cache, the program file too; the kernel can take most of it back), `kernel`. `memory.peak` includes all.

### Pages

Seen by somebody who is not signed in.

| Name | Page |
|---|---|
| `home` | First page of `git` |
| `home-small` | First page of `small` |
| `home-images` | First page of `images`, 24 pictures in the README |
| `dir` | `t/` in `git`, 1,200 entries |
| `dir-many` | `all/` in `many`, 5,000 entries |
| `file` | `convert.c`, 2,062 lines, with colours |
| `history` | The newest commits of `git` |
| `history-file` | Those that changed `Makefile`, 50 of them |
| `diff` | Commit `7ae23630c3ed`: 4 files, 81 lines |
| `blame` | `convert.c` |
| `file-once` | 30 files of `git`, each asked for once and by nobody before |
| `diff-once` | 30 commits of `git`, the same way |

- **A page view is every request that the browser makes for the page**, except scripts, styles, fonts and pictures, which it keeps. For Forgejo and Gitea that is the HTML and what their scripts fetch afterwards. For us it is an empty HTML shell, who is signed in, and the data. Chrome records which requests these are, for each program on a warm server, and the load generator repeats them one after the other. A browser sends some of ours at the same time, so this is to our disadvantage. For pages that nobody has asked for before, our interface asks a second time if the first answer left out what took long. There that second request is always made, needed or not.
- **A warm server** has once answered everything that Chrome asks for on a cold one. That matters: Forgejo and Gitea send a large directory without its last commits if they take more than about a second, and let the browser ask for these by themselves. Only then they are in their cache. A trial without that request showed `t/` nine times slower than it is for a real visitor.
- **Server time:** with a warm server, 10 page views to warm up, then 10 over one connection. The cookie that Forgejo and Gitea give is sent back, as a browser does.
- **In the browser**, each time in a new profile, 1440 by 900: from the start of the navigation until the content is drawn, once with an empty cache (**first visit**) and once again (**again**). Two moments: **first screen**, when a given text of the first screen is in the page and the next frame has been drawn, and **complete**, when also the last entry is there and, in directories, its last commit. The texts are the same for all. Files, blame and diffs have only the first screen, because Blood Source puts only visible lines into the page. "Largest contentful paint", which Chrome defines, is given too, because it is not our definition.
- **First page after a start:** `home` in the browser, right after the first answer of the server, once in each visit. Its caches are empty.
- Also counted: requests and bytes of a first visit, with everything.

### Many at once

- **Mixed load:** on a server that was just started, with its caches filled and after 3 seconds of the same that do not count: 16 connections for 10 seconds, each asking for one page view after the other. In 20 views: 4 `home`, 4 `home-small`, 4 `file`, 2 `history`, 2 `diff`, 1 each of `dir`, `history-file`, `blame`, `home-images`, shuffled with a fixed seed. Page views per second, and the median, 95% and 99% of their times.
- **Every page once:** the same for 10 seconds with files and commits of `git` in turns, no page twice. Blood Source keeps finished answers in memory, up to 128 MB by default, and the mixed load above asks for the same pages again and again. That suits us. This one does not.
- **8 shallow clones** of `git` at the same time, until the last one is done.

### Git

The client is the same Git. Tokens are used as passwords. Clones are bare, because writing out the files is work of the client only.

| Name | Operation |
|---|---|
| `clone`, `clone-ssh` | All of `git` |
| `shallow` | `--depth 1` of `git`, 3 times |
| `clone-small`, `clone-small-ssh` | All of `small`, 5 times |
| `clone-images` | All of `images` |
| `push`, `push-ssh` | One commit that changes one file, to `small`, 10 times over HTTP and 3 over SSH |
| `fetch`, `fetch-ssh` | That commit, by somebody who has everything before it |
| `push-first` | All of `git` into a new empty repository |

**After a push there is more to do.** Blood Source puts the packs of a repository in order within about a minute after the first push, and after every 50 pushes. Forgejo and Gitea do this only when their timed task is switched on. The tables count until the server has settled. What Blood Source does later is measured once by itself, for 90 seconds: after `push-first`, and after 50 small pushes. A server of its own for each keeps that work out of the other numbers.

### Work for agents

What an agent does through the API and the command line. Counted: requests, bytes received, **tokens of the answers**, and time. Tokens are counted with `tiktoken` 0.14.0, `o200k_base`. Other models count differently, but alike for all three. Each program is asked in **the best way that its documentation or API description shows**, also where that is another one for each.

| Task | |
|---|---|
| `find-and-read` | Only the name `files-backend.c` in `git` is known. Find where it is, then read its first 2,048 bytes |
| `find-and-read-git` | The same with `git`: a clone without files and history (`--depth 1 --filter=blob:none --no-checkout`), then `ls-tree` and `show` |
| `branch-and-diff` | Create a repository with a README, push a branch with two commits, read the whole difference to `main` |
| `file-history` | The last 10 commits that changed `convert.c`: id, author, date and message, and nothing more if it can be left out |
| `private-token` | With a token that may only read, and if possible only this one repository: read a file of a private repository; try to change one; ask for another private repository |
| `errors` | A file that does not exist, a branch that does not exist, a wrong token, a new repository with a name that is taken. Do status and answer say what is wrong? The answers are printed as they are |
| `merge-request` | Create one from a branch, read its diff, comment on a line, merge. **Blood Source cannot do this yet** (phase 4), so its cells say "not yet" |
| `command-line` | `branch-and-diff`, `file-history` and `merge-request` with the command line of each project: `fj` 0.7.0 for Forgejo and for Blood Source, `gt` 2.3.0 for Gitea. Counted is what they print. Where one has no command for a step, it says so |

What agents may do differs, as of 2026-12-27. Forgejo and Blood Source can limit a token to certain repositories, Gitea only to kinds of rights. No token of Forgejo or Gitea can be given an end date through their APIs. Gitea has accounts for bots, which an administrator makes (`gitea admin user create --user-type bot`), and an official [MCP server](https://gitea.com/gitea/gitea-mcp), which is a program of its own. It is not measured, because Blood Source has none yet and Forgejo has none of its own.

Requests and bytes are counted by a small proxy in between, in a pass of its own. Time is measured without it.

**Planned, not measured:** find out why a CI run failed, and search the code of all repositories (phases 5 to 7).

## The few numbers for a chart

Chosen now, whoever wins, always for the plain variants and in this order, and for both architectures: start until the first answer, idle memory (`anon`), memory under load (`anon`), CPU time for `home`, first visit of `home` until the first screen, `clone`, `push-first`, `push`, server time for `file-once` and `diff-once`, CPU time and server time for `home` with `blood-source-nocache`, idle memory of the lean variants, size of the repositories after maintenance. [results/summary.json](results/) has them. One that is too noisy stays in the list, without a number.

## Known differences

What we saw while preparing, and what it means:

- **Our pages are drawn by the browser**, theirs by the server. Less work on the server is more work in the browser. That is why both are measured, and why a page view is all requests.
- **The history of one file** leaves out merges in Blood Source. Forgejo and Gitea list them. So `history-file` is not quite the same work.
- **After their maintenance** all three have bitmaps for clones. Blood Source also notes in its commit graph which files each commit changed, which makes the history of a file faster. Theirs do not by default.
- **Pages do not show exactly the same.** Forgejo and Gitea show the languages of a repository, stars, watchers, forks, and a search field; Gitea shows a file tree in directories. Blood Source shows a graph beside the history, and a file tree beside files.
- **They show up to 1,000 entries of a file tree for each API request**, we up to 10,000. Which costs an agent more depends on where the file is.
- **Gitea always gives 50 commits of a file**. Its API description says that `limit` is ignored together with `path`. That costs an agent more in `file-history`, and there is no documented way around it.
- **Reading a part of a file** works in their API (`Range`), and not in ours.
- **The difference between two branches** can be read in one request from both, and not from us.
- **`gt` can do much more than `fj`**, and `fj` is what works with Blood Source.
