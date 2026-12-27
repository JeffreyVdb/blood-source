# What is measured, and how

The first rules were published on 2026-12-27 in [`a25ab84`](https://github.com/JeffreyVdb/blood-source/blob/a25ab84/bench/TASKS.md), before any time was taken. They were revised during trials, and once more after the first complete run. [Every change](#what-changed-and-whom-it-favours) is listed with its reason and with whom it favours. The rules of a run are those of the commit that it measured, which is fixed before the run starts. Whoever changes this file later adds to that list and names the results that no longer count.

Before the first version was written, all three programs were started and looked at: do their pages show the same, which requests does a page make, which addresses does the API have, how long are its answers. No time, memory or CPU was looked at. What we learned that way and what it changed is under [Known differences](#known-differences).

The aim is that somebody from Forgejo or Gitea reads this and finds nothing to object to.

## Who

| | Version | Where from |
|---|---|---|
| Blood Source | this repository | `scripts/build`, a release build with default settings |
| [Forgejo](https://forgejo.org) | 17.0.5, of 2026-12-23 | the official binary |
| [Gitea](https://about.gitea.com) | 28.5.0, of 2026-12-17 | the official binary |

These were the newest stable versions on 2026-12-27. Checksums are in [lock.json](lock.json) and are checked at each download. The signatures of both projects were checked with GnuPG once, for both architectures, when the checksums were written down. Nobody read the source of either project for this: only documentation, the API description that each server gives, and what it does.

## Where

- **Machines.** GitHub's `ubuntu-24.04` (x86-64) and `ubuntu-24.04-arm` (arm64), 4 virtual processors and 16 GB. All programs run on the same machine in the same job, one at a time. CPU cycles are counted on a laptop with an Intel Core i7-10750H that does nothing else, because GitHub's machines do not allow it.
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
| `blood-source-nocache` | `cache.memory_mb = 0`: **nothing kept in memory**. Blood Source keeps finished answers in memory, up to 128 MiB, and gives them out again until something is pushed. In this variant it does not. **It still keeps one thing in files:** who last changed what in a directory of the default branch, if finding that took 40 ms or more (`cache/last-commits` in its data directory). No setting turns that off. In our pages this helps `home` and `dir`, which are then not as slow as for the very first visitor: see [never opened before](#after-a-push-after-a-restart-and-never-opened-before). Forgejo and Gitea keep all of their default cache, which also holds the last commits of directories. Pages, the mixed load and the browser are measured this way too, and the comparison of the two Gits only this way |
| `forgejo-nohooks`, `gitea-nohooks` | **An explanation, not a setting that anybody should use.** The Git hooks that both have written (`pre-receive`, `update`, `post-receive`, `proc-receive`) are deleted after the start: in Forgejo from the one directory that `core.hooksPath` names, in Gitea from each repository. They then neither check protected branches nor note a push. Only the 30 small pushes in a row are measured, to see how much of a push is the start of these hooks. Beside it stands how long each program takes to say its version. We saw the hooks as files that the servers wrote, not in their source |
| `forgejo-lean`, `gitea-lean` | What Blood Source does not have yet is switched off, as far as a documented setting does it: units of repositories (wiki, packages, actions, releases, and links to an issue tracker or wiki elsewhere), Actions, packages, mirrors, the search index for issues beside the database, the OAuth2 provider, API documentation, and the timed tasks for mirrors, packages and Actions. Only start and memory are measured |

Blood Source has issues, boards, merge requests with reviews, protected branches, forks, webhooks and scheduled tasks since its phase 4. **It still lacks** CI (Actions), packages, a wiki, large files (Git LFS), mirrors, releases with files, deploy keys, protected tags, templates, topics, stars, most notifications, and search in code. Forgejo and Gitea have all of these, except that their search in the code of all repositories is off by default. They may explain a part of the differences in memory and start-up time, also when nobody uses them. How large that part is, nobody measured. The lean variants show only what the settings can switch off.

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

- **5 rounds.** In each round every variant gets one visit with a server that was just started, **on a fresh copy of the data**, so nothing that a server wrote down in an earlier visit helps it. The order changes from round to round and comes from a fixed seed. The two versions of Git are compared in the same rounds, in turns.
- **One value for each visit:** the median of its requests, or the sum divided by their number for CPU time and bytes.
- **What is printed:** the median of the 5 values, and in brackets the smallest and the largest.
- **Settled** means that the server and everything it started used less than 1% of one processor for 1 second.
- **CPU time** is that of the control group of the container: the server, every Git it starts, and `sshd`. Waiting work counts: after a push the clock of the CPU runs until the server has settled.

### When a number is thrown away

These rules are the same for all programs, and nobody decides by looking at the result:

1. **A visit** does not count if the machine gave more than 2% of its time to other virtual machines meanwhile (`steal` in `/proc/stat`). It is repeated, at most 6 times in a job.
2. **A value** is "too noisy" and not printed if the middle half of its rounds spreads over more than 25% of the median, or if fewer than 4 rounds are left. This has no exception, also not for values close to nothing.
3. **Two programs differ** only if their ranges from smallest to largest do not overlap *and* their medians are at least 10% apart. Everything else is called "no clear difference". Counts of requests, bytes and tokens of the agents' tasks are taken once.
4. **Where cycles are counted** a visit does not count if anything else used more than 5% of the cores of the test, or of the other thread on each of them, before or during it.
5. A request that fails, or answers with another status than expected, stops the benchmark. It is not left out. The same goes for a request that the load generator had to send twice, and in the browser for every script, picture or answer that fails. There are two exceptions: the 401 with which our server says that nobody is signed in, and a 503 while many ask at once. Such a page view is counted as refused, has no time, and stands in a table of its own.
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
| CPU cycles and instructions | On the laptop, user space only: page views of all pages, also with nothing kept in memory, a clone and small pushes, after the same warm-up as for [pages](#pages). The CPU time of each page is printed beside that of GitHub's x86-64 machines. If one is more than three times the other, `bench/tables` stops |

**Memory is always that of the control group**, so of the server, every Git it starts and the page cache that they use, in the parts of `memory.stat`: `anon` (what the processes have allocated; the number that is compared), `file` (page cache, the program file too; the kernel can take most of it back), `kernel`. `memory.peak` includes all.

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

- **A page view is every request that the browser makes for the page**, except scripts, styles, fonts and pictures, which it keeps. For Forgejo and Gitea that is the HTML and what their scripts fetch afterwards. For us it is an empty HTML shell, who is signed in, and the data. Chrome records which requests these are, for each program on a warm server, and the load generator repeats them one after the other. A browser sends some of ours at the same time, so this is to our disadvantage. **It always counts up to the whole answer:** see below.
- **Whole answers.** Blood Source leaves out of a page what takes too long, such as last commits: they are `null`, or `complete` is `false`. Its interface then asks the same once more with `?patient=1`. So does whoever measures: by hand, and in the load generator, which looks for this in each answer that is not as long as the whole one. Both requests are in the time. If something is still missing after the second, the benchmark stops. For `file-once` and `diff-once` the second request is always made, needed or not. Forgejo and Gitea leave out last commits too, and what their pages then ask for is counted in the same way
- **A warm server** has once answered everything that Chrome asks for on a cold one. That matters: Forgejo and Gitea send a large directory without its last commits if they take more than about a second, and let the browser ask for these by themselves. Only then they are in their cache. A trial without that request showed `t/` nine times slower than it is for a real visitor.
- **Whether it is warm is checked:** after each warm-up, `home` and `t/` must come with all their last commits at the first request, or the benchmark stops.
- **Server time:** with a warm server, 10 page views to warm up, then 10 over one connection. The same for `blood-source-nocache`, whose Git files are warm too then. The cookie that Forgejo and Gitea give is sent back, as a browser does.
- **In the browser**, each time in a new profile, 1440 by 900: from the start of the navigation until the content is drawn, once with an empty cache (**first visit**) and once again (**again**). Two moments:
  - **First screen:** a given text can be seen. The smallest element with it is not hidden or transparent, a part of it lies inside the window, and the next frame has been drawn. The texts are the same for all three and stand on the first screen of each. They were chosen from pictures of the pages.
  - **Complete:** the last of the first 50 commits, or the last file, is in the page, and as many dates as there are entries. This is looked up in the page, not in the window: the last entry is far below it.

  The last commit of `history-file` is not the same everywhere, because Blood Source leaves out merges. Files, blame and diffs have only the first screen, because Blood Source puts only visible lines into the page. For `diff` the text is the name of a changed file: at 1440 by 900 the first screen of Blood Source has the list of files, but **no changed line yet**, where Forgejo and Gitea show some.
- **"Largest contentful paint"**, which Chrome defines, is given too, because it is not our definition.
- **First page after the very first start:** `home` in the browser, right after the first answer of a server that nobody has ever asked for a page. Nothing is in its memory. Blood Source has made the last commits of `home` during its maintenance and kept them in a file, as it does for every repository.
- Also counted: requests and bytes of a first visit, with everything.

### Many at once

- **Mixed load:** on a server that was just started, with its caches filled and after 3 seconds of the same that do not count: 16 connections for 10 seconds, each asking for one page view after the other. In 20 views: 4 `home`, 4 `home-small`, 4 `file`, 2 `history`, 2 `diff`, 1 each of `dir`, `history-file`, `blame`, `home-images`. Each block of 20 is shuffled by itself with a fixed seed, so a slow server is asked for the same mix as a fast one. How often each page was asked for is in the results. Page views per second, and the median, 95% and 99% of their times.
- **Every page once:** the same for 10 seconds with files and commits of `git` in turns, no page twice. Blood Source keeps finished answers in memory, up to 128 MiB by default, and the mixed load above asks for the same pages again and again. That suits us. This one does not.
- **8 shallow clones** of `git` at the same time, until the last one is done.

### After a push, after a restart, and never opened before

What people meet every day: somebody has pushed, and the next one opens the page. Default settings, plain variants only.

| Task | How |
|---|---|
| **First view after a push** | A server that has answered `home` and `dir` before. One small commit is pushed to `main` of `git` over HTTP, and as soon as `git push` has ended, the page is asked for. 3 times by hand and 2 times in the browser for `home`, then the same for `dir`, each time with another commit. Before each push the server has settled |
| **First view after a restart** | A server that has answered `home` and `dir` before is stopped and started again with the same data, and the page is asked for right after its first answer: `home` by hand, `home` in the browser, `dir` by hand, `dir` in the browser, with a restart and warm caches before each. The machine is not restarted, so files can still be in the page cache |
| **Never opened before** | The server is stopped, what it has kept about opened pages is deleted, it is started again, and the page is asked for right after its first answer: `home` by hand, then the same for `dir`. For Blood Source `cache/last-commits` in its data directory is deleted. For Forgejo and Gitea there is nothing to delete: by default they [keep this in the memory of the process](https://forgejo.org/docs/v17.0/admin/config-cheat-sheet/#cache-cache) (`[cache] ADAPTER = memory`), so stopping them empties it. For them this is therefore the same as after a restart, and it is measured again with the same steps |

- **What this means for `home`:** a visitor of Blood Source does not meet "never opened before" there, unless they come within about a minute after the first push, because the maintenance makes that answer. For any other directory the first visitor does.

- **The commit** changes one line of `convert.c` and one of `t/README`, so the first page and `t/` both change. Of the last 2,000 commits of git/git without merges, 610 touch `t/`, and 419 of these something else too. A push that leaves `t/` alone may be easier for a program that notices it. That is not measured.
- **By hand** the requests depend on the answers, as in a browser. Forgejo and Gitea leave last commits out of a page if finding them takes too long, and their page asks for them by itself. Ours asks once more with `?patient=1` if a last commit is `null` or `complete` is `false`. **Server time** is the sum of all requests, one after the other. "Without what comes later" is that of the page alone.
- The page has to show the new commit, or the benchmark stops.
- **At once** means before any later work: within about a minute after a push, Blood Source brings the last commits that it keeps in files up to date. The page is asked for before that. Whoever comes later finds it easier, and that is not measured.
- The browser and its tab are open before the push. After a restart the browser still has to start, which gives the server about a second.
- CPU time is that of the push and the view together, until the server has settled.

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
| "Each of 30 small pushes in a row" | After these, 30 more pushes over HTTP. CPU time and bytes written of a push come from here |

**The time of a push depends on the disk.** Blood Source answers a push only when the disk has confirmed that it is written. The slower the disk, the longer our push takes and the smaller our advantage, and on a slow enough disk there may be none. So how long one confirmed write of 4 KB takes (`fsync`, the median of 200) is measured on each machine and printed beside the pushes. **What a push has to pass.** All three have protected branches and webhooks. No repository here has a protected branch or a webhook, so Blood Source looks whether there is a rule and notes the event, and nothing is sent to anybody. Pushes with rules and webhooks set up are not measured. The part with pushes is also run on the laptop on which cycles are counted. Its times stand in a table of their own and are never put together with those of GitHub's machines.

Pushes and fetches take turns, so the CPU time of a `fetch` was not separated from that of its `push`, and no table has it.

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
| `merge-request` | Create one from a branch, read its diff, comment on a line, merge |
| `command-line` | `branch-and-diff`, `file-history` and `merge-request` with the command line of each project: `fj` 0.7.0 for Forgejo and for Blood Source, `gt` 2.3.0 for Gitea. Counted is what they print. Where one has no command for a step, it says so |

What agents may do differs, as of 2026-12-27. Forgejo and Blood Source can limit a token to certain repositories, Gitea only to kinds of rights. No token of Forgejo or Gitea can be given an end date through their APIs. Gitea has accounts for bots, which an administrator makes (`gitea admin user create --user-type bot`), and an official [MCP server](https://gitea.com/gitea/gitea-mcp), which is a program of its own. It is not measured, because Blood Source has none yet and Forgejo has none of its own.

Requests and bytes are counted by a small proxy in between, in a pass of its own. Time is measured without it, on a server that was just started and has empty caches, for all three alike.

**Not measured:** the page that compares two branches. `git` has only one branch, and a page of its own would need new data for all three.

**Planned, not measured:** find out why a CI run failed, and search the code of all repositories (phases 5 to 7).

## The few numbers for a chart

Chosen now, whoever wins, always for the plain variants and in this order, and for both architectures: start until the first answer, idle memory (`anon`), memory under load (`anon`), CPU time for `home`, first visit of `home` until the first screen, `clone`, `push-first`, `push`, the first view of `home` and of `dir` after a push and after a restart (server time, and in the browser first screen and complete), server time for `home` and `dir` never opened before, server time for `file-once` and `diff-once`, CPU time and server time for `home` and memory under load with `blood-source-nocache`, idle memory of the lean variants, size of the repositories after maintenance. [results/summary.json](results/) has them. One that is too noisy stays in the list, without a number.

## What changed, and whom it favours

Trials gave numbers, and we saw some of them. So nobody has to believe that a change was innocent: here they are. "Before the first run" is before [run 52115777314](https://github.com/JeffreyVdb/blood-source/actions/runs/52115777314) of commit `166f4ef`.

| When | What | Why | Favours |
|---|---|---|---|
| Before the first run | Files and commits that nobody asked for before were added | Our kept answers made us look better than we are | Forgejo, Gitea |
| | `blood-source-nocache` was added | The same | Forgejo, Gitea |
| | It was corrected what the durable variants change | The text said that the two others check pushes less, which is wrong | Forgejo, Gitea |
| | 7 rounds became 5, with shorter waits and fewer repeats | A run took three hours | Nobody, but small differences are harder to see |
| | A difference has to be 10% instead of 5% | Five rounds show less than seven | Nobody: with the results of the first run it takes away four comparisons in which we are better and four in which we are worse |
| | `home-many` and `diff-wide` were dropped, `diff` and `home` stayed | Time | Not known: we did not compare their numbers |
| | Server time of `home` with kept answers left the chart, idle memory of the lean variants came in | A lookup in memory is no fair picture of the work | Forgejo, Gitea |
| | Servers are warmed with all requests of a first visit | Without them Forgejo and Gitea never filled their cache, and `t/` took them nine times as long as for a visitor | Forgejo, Gitea |
| After the first run | First view after a push, first view after a restart | Neither kept answers nor "nothing kept in memory" is what people meet every day | Not known before the run. Blood Source was being made faster for this at the same time |
| | Every visit has a fresh copy of the data | A server that keeps answers on disk would find those of an earlier round | Forgejo, Gitea |
| | The mixed load shuffles blocks of 20 instead of 200 views at once | Slow servers, which get through some 130 views, were asked for another mix than fast ones | Not known |
| | A text has to be visible in the window, and `diff` has another text | The old one was below our first screen, so we were timed by something that nobody saw | Not known. Results of `diff` before this do not count |
| | The last commit of `history-file` is really the last | It was the same text as for the first screen | Not known. "Complete" of `history-file` before this does not count |
| | No exception from "too noisy" for the CPU time of doing nothing | The program had one that this file did not name | Us: a row in which we were worse can become "too noisy" |
| | `blood-source-nocache` gets the same warm-up, and is measured at idle too | It had none | Us, a little |
| | Failed and repeated requests stop the benchmark | They went unnoticed | Nobody |
| | The two versions of Git take turns | They ran one after the other | Nobody |
| | Cycles are counted on an idle laptop, not on the workstation | The workstation was busy with other work | Nobody |
| | Warm-up before cycles are counted, a check after every warm-up, and cycles with nothing kept in memory | The part for cycles had left the warm-up out, so the caches of Forgejo and Gitea stayed empty, and `home` cost them some 14 times the CPU time of the part for pages. That was seen in a trial, and no such number was published. No other part had this mistake | Forgejo, Gitea |
| | `forgejo-nohooks` and `gitea-nohooks` were added | To say why a small push costs them more, with a measurement. Seen first on the workstation, so we knew what to expect | Nobody: they are in no comparison |
| | Small pushes are measured on the laptop too, and how long each disk needs to sync 4 KB | Blood Source waits for the disk at each push, so its time depends on the disk. In a trial on the workstation its small pushes were about twice as fast as those of the others, on GitHub about eight times | Forgejo, Gitea |
| | Refused page views under load are counted and shown instead of stopping the run | In a trial Blood Source refused a page with 503 under load with nothing kept in memory. That was a bug, and it was fixed before the second run. Any refused page view is still counted as one, and never asked for again in silence | Forgejo, Gitea |
| | Memory under load with nothing kept in memory is in the tables and the chart's numbers | It was measured in the first run and left out by mistake. It is more than that of both others | Forgejo, Gitea |
| | "Nothing kept" is now called "nothing kept in memory" | Since the first run Blood Source keeps last commits in files too, and no setting turns that off. The old name would be wrong | Us: with the files, `home` and `dir` of this variant are faster than in the first run. The next row is there for that reason |
| | "Never opened before" was added | It is the only state in which nothing helps Blood Source with a directory | Forgejo, Gitea, compared with leaving it out |
| | The second request with `?patient=1` is made whenever an answer is not whole, also under load | Before, the load generator repeated the requests that Chrome had made once. If an answer came without its last commits under load, nobody asked for them, and the view looked faster than it was | Forgejo, Gitea |
| | How long a disk needs for one confirmed write stands beside the pushes | Without it, nobody can tell what our times would be on their disk | Forgejo, Gitea |
| After the [second run](https://github.com/JeffreyVdb/blood-source/actions/runs/52133330130) | A third run, with the server that has issues, boards, merge requests, forks, webhooks and scheduled tasks | They came into Blood Source while the second run was made. Numbers of a server without them would stand beside a list of features that has them. The tasks and the versions of Forgejo and Gitea are the same | Nobody by intent. It may make Blood Source slower |
| | `merge-request` is measured for Blood Source too, by API and by command line | It could not do this before | Nobody |
| | The lean variants keep issues, pull requests and projects | They are what Blood Source does not have, and it has these now | Us, a little: less is switched off |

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
