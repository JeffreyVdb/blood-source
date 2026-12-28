# Benchmark: Blood Source, Forgejo and Gitea

Measured on 2026-12-27 on GitHub's standard machines, x86-64 and arm64, in [one run](https://github.com/JeffreyVdb/blood-source/actions/runs/52144798179) of about 40 minutes: Blood Source at commit `3e498a0`, Forgejo 17.0.5 and Gitea 28.5.0. We make Blood Source, so read this with that in mind. [What could be unfair](#what-could-be-unfair) lists what we know of.

- **What is measured and by which rules** is in [bench/TASKS.md](../bench/TASKS.md), which explains every name in the tables below. The [first rules](https://github.com/JeffreyVdb/blood-source/blob/a25ab84/bench/TASKS.md) were published before any time was taken. They were revised during trials, in which we saw some numbers, and after two complete runs of the same day, the [first](https://github.com/JeffreyVdb/blood-source/blob/fc291bb/docs/BENCHMARK.md) and the [second](https://github.com/JeffreyVdb/blood-source/blob/b13b364/docs/BENCHMARK.md). The [final ones](https://github.com/JeffreyVdb/blood-source/blob/3e498a0/bench/TASKS.md) are those of commit `3e498a0`, made before this run started. [Every change, and whom it favours](../bench/TASKS.md#what-changed-and-whom-it-favours), is listed. After the first run Blood Source was made faster for large repositories, because that run showed that it was slow there. The third was made because Blood Source has got issues, merge requests, protected branches and webhooks since the second, and numbers without them would no longer be true. The versions of Forgejo and Gitea are the same in all three.
- **Raw results** are in [bench/results](../bench/results), this run in `2026-12-27-3`. No round was left out, and no visit had to be repeated. [bench/tables](../bench/tables) makes every table of this page from them, so no number in a table was typed by hand.
- **How to read the tables:** the median of 5 rounds, in brackets the smallest and the largest. Two programs count as different only if these ranges do not overlap and the medians are at least 10% apart. A value whose middle half spreads over more than 25% of the median is "too noisy" and not printed. "–" means not measured or not possible.

Forgejo and Gitea are mature projects that do far more than Blood Source. Blood Source has no CI, no packages, no wiki, no pages for large files (Git LFS), no mirrors, and had no releases with files when this was measured, and nobody has run it for years. Please read [what this does not show](#what-this-does-not-show) before you quote a number.

## In short

Medians. Where two numbers stand for one program, the first is x86-64 and the second arm64. Memory is what the server and every Git it starts have allocated (`anon` in `memory.stat` of the control group), without the page cache.

<!-- table short -->
|  | Blood Source | Forgejo | Gitea |
|---|---|---|---|
| Start until the first answer | 53 / 35 ms | 582 / 280 ms | 541 / 280 ms |
| Memory (`anon`), idle | 6.9 / 6.9 MB | 100 / 105 MB | 96 / 93 MB |
| Memory (`anon`), mixed load, highest | 134 / 140 MB | 433 / 437 MB | 371 / 473 MB |
| The same, **nothing kept in memory** by Blood Source | 866 / 907 MB | 433 / 437 MB | 371 / 473 MB |
| A small push over HTTP | 44 / 38 ms | 366 / 274 ms | 343 / 246 ms |
| A file nobody asked for before, server time | 11 / 11 ms | 61 / 62 ms | 114 / 112 ms |
| Clone of git/git | 22 / 18 s | 22 / 18 s | 22 / 18 s |
| First page of git/git, server time, answer kept | 2.4 / 2.2 ms | 105 / 122 ms | 86 / 93 ms |
| The same, **nothing kept in memory** by Blood Source | 21 / 20 ms | 105 / 122 ms | 86 / 93 ms |
| The same, the first view **after a push** | 27 / 26 ms | 11 / 7.2 s | 10 / 6.6 s |
| The same, the first view **after a restart** | 28 / 25 ms | 6.1 / 5.8 s | 6.0 / 5.7 s |
| The same page in a browser, first visit, first screen | 284 / 286 ms | 237 / 238 ms | 223 / 227 ms |
| In a browser, first view after a push, complete | 405 / 486 ms | 11 / 7.8 s | 9.4 / 4.1 s |
<!-- end -->

- **Better on both architectures:** the start, allocated memory with default settings, small pushes, the time of the server for pages, also for those that nobody asked for before, and the first page after a push or a restart.
- **No clear difference:** the time of large clones, shallow clones and the first push of a large repository.
- **Worse:** many first visits in a browser, memory under load when nothing is kept in memory, a README with many pictures when it is not in memory, and what an agent has to read for some tasks. Details follow.

## Where Blood Source is slower or worse

The most important first. Numbers are medians, x86-64 / arm64.

1. **First visits in a browser.** The server answers sooner, and the page is still often there later. The browser has to fetch more files and draw the page itself. On both architectures the first screen of `home`, `home-images` and `history` comes later than with both others, on arm64 also that of `home-small` and `dir`. That of `dir-many` comes later than with Gitea. The largest gap is 142 ms, for `history` against Gitea on arm64: <!--n browser/history/visit/first blood-source arm64-->302 ms<!--/--> against <!--n browser/history/visit/first gitea arm64-->160 ms<!--/-->. These are visits without any network delay. For `diff` there is no clear difference to Gitea, but the first screen of Blood Source shows no changed line there, where the two others show some.
2. **Memory under load when nothing is kept in memory:** <!--n load/mixed/memory/anon blood-source-nocache-->866 / 907 MB<!--/-->, about twice as much as Forgejo with <!--n load/mixed/memory/anon forgejo-->433 / 437 MB<!--/--> and Gitea with <!--n load/mixed/memory/anon gitea-->371 / 473 MB<!--/-->. With its default settings it is <!--n load/mixed/memory/anon blood-source-->134 / 140 MB<!--/-->, because the mixed load asks for the same nine pages again and again.
3. **The slowest pages of that load:** with nothing kept in memory, 1% of the page views take longer than <!--n load/mixed/p99_ms blood-source-nocache-->6.2 / 3.3 s<!--/-->. That is worse than both others on arm64 (<!--n load/mixed/p99_ms forgejo arm64-->2.6 s<!--/--> and <!--n load/mixed/p99_ms gitea arm64-->2.6 s<!--/-->), and no clear difference on x86-64. For one in four views on x86-64 and one in five on arm64, the first answer was not whole, and Blood Source had to be asked again. The median and 95% are better than those of both others.
4. **A README with 24 pictures, when the answer is not in memory:** <!--n page/home-images/server_ms blood-source-nocache-->44 / 45 ms<!--/-->, against <!--n page/home-images/server_ms forgejo-->23 / 30 ms<!--/--> for Forgejo and <!--n page/home-images/server_ms gitea-->9.0 / 10 ms<!--/--> for Gitea. Blood Source looks up the size of each picture, so that the page does not jump.
5. **Work for agents.** Finding a file by its name and reading its beginning through the API costs <!--n agents/find-and-read/tokens blood-source x86-64-->539,879<!--/--> tokens, against <!--n agents/find-and-read/tokens forgejo x86-64-->298,306<!--/--> with Forgejo and <!--n agents/find-and-read/tokens gitea x86-64-->298,315<!--/--> with Gitea. That has two causes: our API gives the tree of files in pages of up to 10,000 entries and theirs in pages of 1,000, so an agent there can stop as soon as it has found the file, and ours cannot give a part of a file. **With Git instead of the API the same task costs <!--n agents/find-and-read-git/tokens blood-source x86-64-->520<!--/--> tokens with all three.** Reading the difference between two branches costs <!--n agents/branch-and-diff/tokens blood-source x86-64-->2,568<!--/--> tokens and 10 requests, against <!--n agents/branch-and-diff/tokens forgejo x86-64-->861<!--/--> and <!--n agents/branch-and-diff/tokens gitea x86-64-->854<!--/--> tokens and 8 requests: our API cannot give it in one answer. To create a merge request, read it, comment on it and merge it costs about as many tokens with all three through the API. With the command line programs it costs <!--n agents/command-line-merge-request/tokens blood-source x86-64-->212<!--/--> tokens, against <!--n agents/command-line-merge-request/tokens forgejo x86-64-->140<!--/--> and <!--n agents/command-line-merge-request/tokens gitea x86-64-->173<!--/-->.
6. **Small pushes are faster because of what the others do beside Git.** Without their hooks, pushes to Forgejo and Gitea take <!--n git/push-row/ms forgejo-nohooks-->44 / 37 ms<!--/--> and <!--n git/push-row/ms gitea-nohooks-->36 / 30 ms<!--/-->, and to Blood Source <!--n git/push-row/ms blood-source-->47 / 40 ms<!--/-->. On a slower disk Blood Source falls further behind that: 95 ms, against 58 and 41 ms. [More about this](#why-a-small-push-costs-what-it-costs). Blood Source also writes more for each: <!--n git/push-row/written_bytes blood-source-->137 / 137 KB<!--/-->, against <!--n git/push-row/written_bytes forgejo-->26 / 26 KB<!--/--> for Forgejo and <!--n git/push-row/written_bytes gitea-->30 / 30 KB<!--/--> for Gitea, also when Git syncs everything there. In the second run it was 98 KB: Blood Source now notes more about each push.
7. **Work after a push.** After the first push of git/git, Blood Source puts packs in order. 90 seconds later it has used <!--n later/push-first-later/cpu_ms blood-source-->89 / 56 s<!--/--> of CPU time, <!--n later/push-first/cpu_ms blood-source-->77 / 42 s<!--/--> before that. That is more than Forgejo (<!--n git/push-first/cpu_ms forgejo-->86 / 48 s<!--/-->) and Gitea (<!--n git/push-first/cpu_ms gitea-->85 / 47 s<!--/-->), which do not do this work by default. This was seen once, not five times.
8. **Clones over SSH** cost the server <!--n git/clone-ssh/cpu_ms blood-source-->1.5 / 2.4 s<!--/--> of CPU time, against <!--n git/clone-ssh/cpu_ms forgejo-->1.5 / 1.8 s<!--/--> for Forgejo and <!--n git/clone-ssh/cpu_ms gitea-->1.5 / 1.8 s<!--/--> for Gitea. On x86-64 that is too small to count as a difference. The time of the clone is the same.
9. **Kernel memory** at idle is <!--n idle/kernel blood-source-->3.9 / 3.6 MB<!--/-->, against <!--n idle/kernel forgejo-->1.2 / 1.2 MB<!--/--> and <!--n idle/kernel gitea-->1.2 / 1.1 MB<!--/-->.

**Blood Source has grown.** Since the second run its allocated memory went from 5.5 to 6.9 MB at idle, and from 106 to 134 MB under the mixed load on x86-64. Each of 30 small pushes in a row costs it 37 / 31 ms of CPU time instead of 30 / 27 ms. Part of that may be the machines, which are not the same in each run.

In the first run, large first pages were slower with nothing kept in memory than those of both others. They no longer are, because Blood Source now keeps the last commits of large directories in files. The state in which that does not help is measured under [never opened before](#never-opened-before).

Its repositories are also 4% larger on disk (414 against 398 MB on x86-64), which is less than the 10% that we call a difference.

Every row of the tables on this page in which Blood Source is worse than one of the others, by the rule above:

<details><summary>The whole list</summary>

<!-- table worse -->
|  |  |  |  |
|---|---|---|---|
| Memory, nothing kept in memory | Mixed load, highest: allocated | worse than both | x86-64 and arm64 |
| Memory | Idle: kernel | worse than both | x86-64 and arm64 |
| Server time, nothing kept in memory | `home-images` | worse than both | x86-64 and arm64 |
| CPU time for a page view, nothing kept in memory | `home-images` | worse than Forgejo | x86-64 |
| CPU time for a page view, nothing kept in memory | `home-images` | worse than both | arm64 |
| First visit, first screen, nothing kept in memory | `home` | worse than both | x86-64 and arm64 |
| First visit, first screen, nothing kept in memory | `home-small` | worse than both | arm64 |
| First visit, first screen, nothing kept in memory | `home-images` | worse than Gitea | x86-64 |
| First visit, first screen, nothing kept in memory | `home-images` | worse than both | arm64 |
| First visit, first screen, nothing kept in memory | `dir` | worse than Gitea | x86-64 |
| First visit, first screen, nothing kept in memory | `dir` | worse than both | arm64 |
| First visit, first screen, nothing kept in memory | `dir-many` | worse than Gitea | x86-64 and arm64 |
| First visit, first screen, nothing kept in memory | `history` | worse than both | x86-64 and arm64 |
| First visit, complete, nothing kept in memory | `home-small` | worse than both | arm64 |
| First visit, complete, nothing kept in memory | `home-images` | worse than Gitea | x86-64 |
| First visit, complete, nothing kept in memory | `home-images` | worse than both | arm64 |
| First visit, complete, nothing kept in memory | `history` | worse than both | x86-64 and arm64 |
| First visit, first screen | `home` | worse than both | x86-64 and arm64 |
| First visit, first screen | `home-small` | worse than both | arm64 |
| First visit, first screen | `home-images` | worse than both | x86-64 and arm64 |
| First visit, first screen | `dir` | worse than both | arm64 |
| First visit, first screen | `dir-many` | worse than Gitea | x86-64 and arm64 |
| First visit, first screen | `history` | worse than both | x86-64 and arm64 |
| First visit, complete | `home-small` | worse than both | arm64 |
| First visit, complete | `home-images` | worse than both | x86-64 and arm64 |
| First visit, complete | `history` | worse than both | x86-64 and arm64 |
| First visit, largest contentful paint | `home` | worse than both | x86-64 and arm64 |
| First visit, largest contentful paint | `home-small` | worse than both | x86-64 and arm64 |
| First visit, largest contentful paint | `home-images` | worse than both | x86-64 and arm64 |
| First visit, largest contentful paint | `dir` | worse than both | x86-64 and arm64 |
| First visit, largest contentful paint | `dir-many` | worse than Gitea | x86-64 and arm64 |
| First visit, largest contentful paint | `history` | worse than both | x86-64 and arm64 |
| First visit, largest contentful paint | `diff` | worse than both | x86-64 and arm64 |
| Again, first screen | `history` | worse than Gitea | x86-64 |
| What travels | `home`, first visit: requests | worse than both | x86-64 and arm64 |
| What travels | `home`, again: requests | worse than both | x86-64 and arm64 |
| What travels | `home-images`, first visit: requests | worse than both | x86-64 and arm64 |
| What travels | `home-images`, again: requests | worse than both | x86-64 and arm64 |
| What travels | `dir`, first visit: requests | worse than both | x86-64 and arm64 |
| What travels | `dir`, again: requests | worse than both | x86-64 and arm64 |
| What travels | `file`, first visit: requests | worse than both | x86-64 and arm64 |
| What travels | `file`, again: requests | worse than both | x86-64 and arm64 |
| What travels | `diff`, first visit: requests | worse than both | x86-64 and arm64 |
| What travels | `diff`, again: requests | worse than both | x86-64 and arm64 |
| 16 at once, nothing kept in memory | 99% | worse than both | arm64 |
| CPU time of the server | `clone-ssh` | worse than both | arm64 |
| Written to disk | each of 30 small pushes in a row | worse than both | x86-64 and arm64 |
| With `core.fsync=all`, `core.fsyncMethod=fsync` | each of 30 small pushes in a row: written | worse than both | x86-64 and arm64 |
| Requests | `branch-and-diff` | worse than both | x86-64 and arm64 |
| Requests | `command-line-create` | worse than Gitea | x86-64 and arm64 |
| Requests | `command-line-merge-request` | worse than Gitea | x86-64 and arm64 |
| Bytes | `find-and-read` | worse than both | x86-64 and arm64 |
| Bytes | `branch-and-diff` | worse than both | x86-64 and arm64 |
| Bytes | `private-token` | worse than Forgejo | x86-64 and arm64 |
| Bytes | `errors` | worse than both | x86-64 and arm64 |
| Bytes | `merge-request` | worse than both | x86-64 and arm64 |
| Bytes | `command-line-create` | worse than both | x86-64 and arm64 |
| Bytes | `command-line-merge-request` | worse than both | x86-64 and arm64 |
| Tokens | `find-and-read` | worse than both | x86-64 and arm64 |
| Tokens | `branch-and-diff` | worse than both | x86-64 and arm64 |
| Tokens | `private-token` | worse than Forgejo | x86-64 and arm64 |
| Tokens | `errors` | worse than Gitea | x86-64 and arm64 |
| Tokens | `command-line-merge-request` | worse than both | x86-64 and arm64 |
| Cycles, nothing kept in memory | `home-images` | worse than Gitea | x86-64 |
<!-- end -->

</details>

## Where there is no clear difference

<details><summary>The whole list</summary>

<!-- table same -->
|  |  |  |  |
|---|---|---|---|
| Server time, nothing kept in memory | `home-small` | no clear difference to Gitea | x86-64 |
| First visit, first screen, nothing kept in memory | `home-small` | no clear difference to Forgejo | x86-64 |
| First visit, first screen, nothing kept in memory | `home-images` | no clear difference to Forgejo | x86-64 |
| First visit, first screen, nothing kept in memory | `dir` | no clear difference to Forgejo | x86-64 |
| First visit, first screen, nothing kept in memory | `diff` | no clear difference to Gitea | x86-64 and arm64 |
| First visit, complete, nothing kept in memory | `home` | no clear difference to Forgejo | x86-64 and arm64 |
| First visit, complete, nothing kept in memory | `home-small` | no clear difference to Forgejo | x86-64 |
| First visit, complete, nothing kept in memory | `home-images` | no clear difference to Forgejo | x86-64 |
| First visit, complete, nothing kept in memory | `dir` | no clear difference to Forgejo | arm64 |
| First visit, first screen | `home-small` | no clear difference to Forgejo | x86-64 |
| First visit, first screen | `dir` | no clear difference to Gitea | x86-64 |
| First visit, first screen | `diff` | no clear difference to Gitea | x86-64 and arm64 |
| First visit, complete | `home` | no clear difference to Forgejo | x86-64 and arm64 |
| First visit, complete | `home-small` | no clear difference to Forgejo | x86-64 |
| First visit, largest contentful paint | `file` | no clear difference to Forgejo | x86-64 |
| Again, first screen | `home` | no clear difference to Gitea | x86-64 |
| Again, first screen | `home-small` | no clear difference to Forgejo | x86-64 |
| Again, first screen | `home-images` | no clear difference | x86-64 |
| Again, first screen | `home-images` | no clear difference to Forgejo | arm64 |
| Again, first screen | `dir` | no clear difference to Gitea | arm64 |
| Again, first screen | `history` | no clear difference to Forgejo | x86-64 and arm64 |
| Again, complete | `home-small` | no clear difference to Forgejo | x86-64 |
| Again, complete | `home-images` | no clear difference | x86-64 |
| Again, complete | `home-images` | no clear difference to Forgejo | arm64 |
| Again, complete | `history` | no clear difference to Forgejo | x86-64 and arm64 |
| What travels | `home-images`, first visit: bytes | no clear difference | x86-64 and arm64 |
| 16 at once, nothing kept in memory | 99% | no clear difference | x86-64 |
| Time | `clone` | no clear difference | x86-64 and arm64 |
| Time | `clone-ssh` | no clear difference | x86-64 and arm64 |
| Time | `shallow` | no clear difference | x86-64 and arm64 |
| Time | `clone-small` | no clear difference to Gitea | x86-64 |
| Time | `clone-images` | no clear difference | x86-64 and arm64 |
| Time | 8 × `shallow` at once | no clear difference | x86-64 and arm64 |
| Time | `push-first` | no clear difference | x86-64 and arm64 |
| CPU time of the server | `clone` | no clear difference | x86-64 and arm64 |
| CPU time of the server | `clone-ssh` | no clear difference | x86-64 |
| CPU time of the server | `shallow` | no clear difference | x86-64 and arm64 |
| CPU time of the server | `clone-images` | no clear difference | arm64 |
| CPU time of the server | 8 × `shallow` at once | no clear difference | x86-64 and arm64 |
| CPU time of the server | `push-first` | no clear difference to Forgejo | arm64 |
| Written to disk | `push-first` | no clear difference | x86-64 and arm64 |
| Requests | `find-and-read-git` | no clear difference | x86-64 and arm64 |
| Requests | `file-history` | no clear difference | x86-64 and arm64 |
| Requests | `private-token` | no clear difference | x86-64 and arm64 |
| Requests | `errors` | no clear difference | x86-64 and arm64 |
| Requests | `merge-request` | no clear difference | x86-64 and arm64 |
| Requests | `command-line-create` | no clear difference to Forgejo | x86-64 and arm64 |
| Requests | `command-line-merge-request` | no clear difference to Forgejo | x86-64 and arm64 |
| Bytes | `find-and-read-git` | no clear difference | x86-64 and arm64 |
| Bytes | `file-history` | no clear difference to Forgejo | x86-64 and arm64 |
| Tokens | `find-and-read-git` | no clear difference | x86-64 and arm64 |
| Tokens | `file-history` | no clear difference to Forgejo | x86-64 and arm64 |
| Tokens | `errors` | no clear difference to Forgejo | x86-64 and arm64 |
| Tokens | `merge-request` | no clear difference | x86-64 and arm64 |
| Tokens | `command-line-create` | no clear difference to Forgejo | arm64 |
| Cycles | `clone` | no clear difference | x86-64 |
| Cycles | `shallow` | no clear difference | x86-64 |
| Cycles, nothing kept in memory | `home-images` | no clear difference to Forgejo | x86-64 |
| Instructions | `clone` | no clear difference | x86-64 |
| Instructions | `shallow` | no clear difference | x86-64 |
<!-- end -->

</details>

## Resources

### Start

<!-- table start -->
| Start until |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| First answer | x86-64 | **53.0 ms** (52.4 ms – 57.0 ms) | **582 ms** (561 ms – 588 ms) | **541 ms** (522 ms – 547 ms) | better than both |
| First answer | arm64 | **34.5 ms** (30.5 ms – 36.7 ms) | **280 ms** (277 ms – 284 ms) | **280 ms** (270 ms – 288 ms) | better than both |
<!-- end -->

**A start can take ten times as long as this table shows.** Before each start the page cache is emptied, so whatever is needed comes from the disk. In this run no start of Blood Source with its default settings took longer than 57 ms. In the second run four of five took 471 to 598 ms on x86-64, no clear difference to the two others. In the first run two starts of `blood-source-nocache` took about 500 ms on arm64, and in a short trial of the commit measured here, both starts on arm64 took 479 and 525 ms. So this is not limited to one kind of processor, and it is not over because this run does not show it. We think of the disk of the machine, but have not looked into it. Do not count on 50 ms after the machine itself was started.

Forgejo and Gitea contain much that Blood Source does not have: CI, packages, a wiki, mirrors and more. How much of the difference comes from that was not measured. [Switching it off](#with-what-we-do-not-have-switched-off) made no clear difference.

### Memory

All numbers are those of the control group: the server, every Git it starts, and the files they have in the page cache. Allocated memory (`anon`) is what to compare. The page cache (`file`) depends on which files were read before, also by whom: a program file that is still in memory from the last round is not always counted again. The kernel can take most of it back.

<!-- table memory -->
| Memory |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| Idle: allocated | x86-64 | **6.86 MB** (6.81 MB – 6.87 MB) | **100 MB** (99.3 MB – 102 MB) | **96.3 MB** (92.4 MB – 101 MB) | better than both |
| Idle: allocated | arm64 | **6.85 MB** (6.83 MB – 6.90 MB) | **105 MB** (102 MB – 105 MB) | **92.7 MB** (90.8 MB – 97.4 MB) | better than both |
| Idle: page cache | x86-64 | **30.2 MB** (30.2 MB – 30.2 MB) | **133 MB** (133 MB – 133 MB) | **130 MB** (130 MB – 130 MB) | better than both |
| Idle: page cache | arm64 | **28.7 MB** | **125 MB** (125 MB – 125 MB) | **121 MB** (121 MB – 121 MB) | better than both |
| Idle: kernel | x86-64 | **3.85 MB** (3.85 MB – 3.90 MB) | **1.21 MB** (1.20 MB – 1.21 MB) | **1.16 MB** (1.14 MB – 1.17 MB) | worse than both |
| Idle: kernel | arm64 | **3.65 MB** (3.62 MB – 3.66 MB) | **1.16 MB** (1.15 MB – 1.18 MB) | **1.09 MB** (1.08 MB – 1.13 MB) | worse than both |
| Mixed load, highest: allocated | x86-64 | **134 MB** (133 MB – 136 MB) | **433 MB** (335 MB – 457 MB) | **371 MB** (358 MB – 474 MB) | better than both |
| Mixed load, highest: allocated | arm64 | **140 MB** (139 MB – 141 MB) | **437 MB** (362 MB – 474 MB) | **473 MB** (445 MB – 542 MB) | better than both |
| Mixed load, highest: page cache | x86-64 | **299 MB** (299 MB – 299 MB) | **397 MB** (397 MB – 397 MB) | **394 MB** (394 MB – 394 MB) | better than both |
| Mixed load, highest: page cache | arm64 | **306 MB** (306 MB – 307 MB) | **377 MB** (376 MB – 392 MB) | **374 MB** (373 MB – 374 MB) | better than both |
| Mixed load, highest: kernel | x86-64 | **5.25 MB** (5.24 MB – 5.29 MB) | **11.3 MB** (10.3 MB – 11.8 MB) | **6.75 MB** (6.70 MB – 7.82 MB) | better than both |
| Mixed load, highest: kernel | arm64 | **5.27 MB** (5.25 MB – 5.29 MB) | **11.1 MB** (10.6 MB – 11.3 MB) | **7.42 MB** (7.19 MB – 8.04 MB) | better than both |
| Every page once, highest: allocated | x86-64 | **207 MB** (182 MB – 209 MB) | **339 MB** (319 MB – 387 MB) | **326 MB** (263 MB – 405 MB) | better than both |
| Every page once, highest: allocated | arm64 | **174 MB** (159 MB – 202 MB) | too noisy | **368 MB** (299 MB – 427 MB) | better than Gitea |
| 3 s after the load: allocated | x86-64 | **134 MB** (133 MB – 136 MB) | **206 MB** (185 MB – 224 MB) | **231 MB** (207 MB – 242 MB) | better than both |
| 3 s after the load: allocated | arm64 | **140 MB** (139 MB – 141 MB) | **215 MB** (202 MB – 222 MB) | **187 MB** (167 MB – 239 MB) | better than both |
| Highest of all, everything together | x86-64 | **439 MB** (438 MB – 441 MB) | **860 MB** (857 MB – 868 MB) | **876 MB** (863 MB – 898 MB) | better than both |
| Highest of all, everything together | arm64 | **453 MB** (451 MB – 453 MB) | **849 MB** (830 MB – 863 MB) | **875 MB** (851 MB – 937 MB) | better than both |
<!-- end -->

With nothing kept in memory, nearly every page is work, and many Gits run at once. Then Blood Source needs **more** memory than the two others. The last commits of `home` and `dir`, 5 of 20 page views, still come from files that it keeps on disk. Most of the memory is not that of the server but that of Git: on another machine, `git log` for the history of one file (`history-file`) held 0.8 to 0.9 of 1.0 to 1.1 GB, in up to eight processes at once with some 120 MB each. The server itself had 0.13 to 0.25 GB. The files themselves are in the page cache, not in the allocated memory:

<!-- table memory-nocache -->
| Memory, nothing kept in memory |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| Mixed load, highest: allocated | x86-64 | **866 MB** (782 MB – 889 MB) | **433 MB** (335 MB – 457 MB) | **371 MB** (358 MB – 474 MB) | worse than both |
| Mixed load, highest: allocated | arm64 | **907 MB** (871 MB – 1.02 GB) | **437 MB** (362 MB – 474 MB) | **473 MB** (445 MB – 542 MB) | worse than both |
| Mixed load, highest: page cache | x86-64 | **294 MB** (294 MB – 294 MB) | **397 MB** (397 MB – 397 MB) | **394 MB** (394 MB – 394 MB) | better than both |
| Mixed load, highest: page cache | arm64 | **294 MB** (294 MB – 294 MB) | **377 MB** (376 MB – 392 MB) | **374 MB** (373 MB – 374 MB) | better than both |
| 3 s after the load: allocated | x86-64 | **125 MB** (123 MB – 129 MB) | **206 MB** (185 MB – 224 MB) | **231 MB** (207 MB – 242 MB) | better than both |
| 3 s after the load: allocated | arm64 | **138 MB** (135 MB – 139 MB) | **215 MB** (202 MB – 222 MB) | **187 MB** (167 MB – 239 MB) | better than both |
<!-- end -->

### With what we do not have switched off

A fairer look at start and memory: "lean" is Forgejo and Gitea without wiki, packages, Actions, releases, mirrors and the OAuth2 provider, as far as a documented setting switches them off. Their code is still in the program. No row differs clearly from the normal settings.

<!-- table lean -->
| Start until the first answer | Blood Source | Forgejo | Forgejo, lean | Gitea | Gitea, lean |
|---|---|---|---|---|---|
| x86-64 | **53.0 ms** (52.4 ms – 57.0 ms) | **582 ms** (561 ms – 588 ms) | **571 ms** (559 ms – 593 ms) | **541 ms** (522 ms – 547 ms) | **545 ms** (525 ms – 552 ms) |
| arm64 | **34.5 ms** (30.5 ms – 36.7 ms) | **280 ms** (277 ms – 284 ms) | **275 ms** (270 ms – 277 ms) | **280 ms** (270 ms – 288 ms) | **275 ms** (274 ms – 279 ms) |

| Idle memory | Blood Source | Forgejo | Forgejo, lean | Gitea | Gitea, lean |
|---|---|---|---|---|---|
| x86-64 | **6.86 MB** (6.81 MB – 6.87 MB) | **100 MB** (99.3 MB – 102 MB) | **103 MB** (98.5 MB – 106 MB) | **96.3 MB** (92.4 MB – 101 MB) | **97.0 MB** (96.0 MB – 102 MB) |
| arm64 | **6.85 MB** (6.83 MB – 6.90 MB) | **105 MB** (102 MB – 105 MB) | **104 MB** (102 MB – 106 MB) | **92.7 MB** (90.8 MB – 97.4 MB) | **95.1 MB** (91.5 MB – 102 MB) |

| Memory under load | Blood Source | Forgejo | Forgejo, lean | Gitea | Gitea, lean |
|---|---|---|---|---|---|
| x86-64 | **134 MB** (133 MB – 136 MB) | **433 MB** (335 MB – 457 MB) | **442 MB** (347 MB – 452 MB) | **371 MB** (358 MB – 474 MB) | **374 MB** (364 MB – 424 MB) |
| arm64 | **140 MB** (139 MB – 141 MB) | **437 MB** (362 MB – 474 MB) | **459 MB** (452 MB – 460 MB) | **473 MB** (445 MB – 542 MB) | **469 MB** (442 MB – 488 MB) |

| Memory 3 s after the load | Blood Source | Forgejo | Forgejo, lean | Gitea | Gitea, lean |
|---|---|---|---|---|---|
| x86-64 | **134 MB** (133 MB – 136 MB) | **206 MB** (185 MB – 224 MB) | **204 MB** (194 MB – 222 MB) | **231 MB** (207 MB – 242 MB) | too noisy |
| arm64 | **140 MB** (139 MB – 141 MB) | **215 MB** (202 MB – 222 MB) | **211 MB** (204 MB – 214 MB) | **187 MB** (167 MB – 239 MB) | **223 MB** (210 MB – 234 MB) |
<!-- end -->

### Doing nothing

<!-- table idle-cpu -->
| Doing nothing |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| CPU for each second | x86-64 | **0.30 ms** (0.29 ms – 0.34 ms) | **0.61 ms** (0.56 ms – 0.70 ms) | **0.65 ms** (0.58 ms – 0.68 ms) | better than both |
| CPU for each second | arm64 | **0.13 ms** (0.13 ms – 0.14 ms) | **0.28 ms** (0.26 ms – 0.28 ms) | **0.25 ms** (0.25 ms – 0.27 ms) | better than both |
<!-- end -->

### Disk

Blood Source, Forgejo and Gitea hold the same four repositories here, after the maintenance of each.

<!-- table sizes -->
|  |  | Blood Source | Forgejo | Gitea |
|---|---|---|---|---|
| The four repositories | x86-64 | 414 MB | 398 MB | 398 MB |
| The whole data directory | x86-64 | 416 MB | 405 MB | 405 MB |
| The four repositories | arm64 | 416 MB | 400 MB | 400 MB |
| The whole data directory | arm64 | 418 MB | 407 MB | 407 MB |
<!-- end -->

<!-- table programs -->
|  |  | Blood Source | Forgejo | Gitea |
|---|---|---|---|---|
| Program | x86-64 | 16.4 MB | 123 MB | 120 MB |
| Download, `xz` | x86-64 | 6.00 MB | 36.4 MB | 42.1 MB |
| Program | arm64 | 14.9 MB | 114 MB | 111 MB |
| Download, `xz` | arm64 | 5.67 MB | 32.6 MB | 37.4 MB |
<!-- end -->

The Blood Source program is the one that `scripts/build --release` made, compressed with `xz` like the downloads of the others. All three need Git beside them.

## Pages

A page view is every request that a browser makes for the page, without scripts, styles, fonts and pictures, one after the other. The server has answered the same page 10 times before, except for `file-once` and `diff-once`.

**These numbers favour Blood Source in one respect:** it keeps finished answers in memory, up to 128 MiB, and gives them out again until something is pushed. `file-once` and `diff-once` are 30 files and 30 commits that nobody asked for before. They show the work itself. So do the tables called "nothing kept in memory", where this memory is switched off. It then still keeps the last commits of large directories in files, which no setting turns off. Forgejo and Gitea keep their own cache there, which is smaller and holds, among other things, the last commits of directories.

### Time of the server

<!-- table page-time -->
| Server time |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home` | x86-64 | **2.44 ms** (2.42 ms – 2.58 ms) | **105 ms** (102 ms – 106 ms) | **85.7 ms** (82.6 ms – 89.7 ms) | better than both |
| `home` | arm64 | **2.18 ms** (2.08 ms – 2.25 ms) | **122 ms** (121 ms – 123 ms) | **92.7 ms** (89.2 ms – 94.7 ms) | better than both |
| `home-small` | x86-64 | **0.41 ms** (0.37 ms – 0.45 ms) | **21.5 ms** (20.0 ms – 22.6 ms) | **9.15 ms** (8.59 ms – 9.57 ms) | better than both |
| `home-small` | arm64 | **0.35 ms** (0.35 ms – 0.36 ms) | **22.9 ms** (19.8 ms – 32.0 ms) | **10.4 ms** (9.64 ms – 10.8 ms) | better than both |
| `home-images` | x86-64 | **0.60 ms** (0.58 ms – 0.65 ms) | **22.7 ms** (21.4 ms – 23.5 ms) | **9.01 ms** (8.79 ms – 10.4 ms) | better than both |
| `home-images` | arm64 | **0.52 ms** (0.51 ms – 0.67 ms) | **29.7 ms** (23.0 ms – 30.5 ms) | **10.4 ms** (9.26 ms – 10.9 ms) | better than both |
| `dir` | x86-64 | **3.33 ms** (3.20 ms – 3.43 ms) | **153 ms** (151 ms – 158 ms) | **222 ms** (215 ms – 228 ms) | better than both |
| `dir` | arm64 | **2.92 ms** (2.88 ms – 3.12 ms) | **189 ms** (186 ms – 192 ms) | **230 ms** (225 ms – 233 ms) | better than both |
| `dir-many` | x86-64 | **5.23 ms** (4.89 ms – 5.53 ms) | **563 ms** (559 ms – 565 ms) | **293 ms** (286 ms – 297 ms) | better than both |
| `dir-many` | arm64 | **4.75 ms** (4.69 ms – 4.86 ms) | **660 ms** (653 ms – 663 ms) | **344 ms** (340 ms – 347 ms) | better than both |
| `file` | x86-64 | **0.59 ms** (0.59 ms – 0.59 ms) | **131 ms** (126 ms – 137 ms) | **166 ms** (163 ms – 174 ms) | better than both |
| `file` | arm64 | **0.57 ms** (0.55 ms – 0.59 ms) | **147 ms** (145 ms – 150 ms) | **183 ms** (181 ms – 183 ms) | better than both |
| `history` | x86-64 | **0.84 ms** (0.82 ms – 0.86 ms) | **60.0 ms** (58.5 ms – 62.1 ms) | **40.1 ms** (39.8 ms – 40.5 ms) | better than both |
| `history` | arm64 | **0.84 ms** (0.83 ms – 0.86 ms) | **65.7 ms** (61.3 ms – 68.2 ms) | **39.5 ms** (39.1 ms – 39.7 ms) | better than both |
| `history-file` | x86-64 | **0.82 ms** (0.81 ms – 0.82 ms) | **403 ms** (399 ms – 414 ms) | **394 ms** (383 ms – 402 ms) | better than both |
| `history-file` | arm64 | **0.80 ms** (0.78 ms – 0.80 ms) | **400 ms** (398 ms – 411 ms) | **382 ms** (378 ms – 387 ms) | better than both |
| `diff` | x86-64 | **0.58 ms** (0.58 ms – 0.59 ms) | **54.2 ms** (54.1 ms – 55.4 ms) | **42.1 ms** (40.9 ms – 46.5 ms) | better than both |
| `diff` | arm64 | **0.57 ms** (0.57 ms – 0.59 ms) | **63.9 ms** (62.9 ms – 64.6 ms) | **45.9 ms** (45.1 ms – 47.0 ms) | better than both |
| `blame` | x86-64 | **1.53 ms** (1.53 ms – 1.55 ms) | **596 ms** (594 ms – 611 ms) | **578 ms** (575 ms – 595 ms) | better than both |
| `blame` | arm64 | **1.58 ms** (1.57 ms – 1.68 ms) | **670 ms** (667 ms – 674 ms) | **603 ms** (600 ms – 616 ms) | better than both |
| `file-once` | x86-64 | **10.7 ms** (10.4 ms – 11.3 ms) | **60.6 ms** (59.6 ms – 61.5 ms) | **114 ms** (109 ms – 116 ms) | better than both |
| `file-once` | arm64 | **10.9 ms** (10.6 ms – 11.6 ms) | **61.8 ms** (58.3 ms – 64.5 ms) | **112 ms** (102 ms – 112 ms) | better than both |
| `diff-once` | x86-64 | **15.0 ms** (14.4 ms – 15.7 ms) | **52.8 ms** (49.1 ms – 53.9 ms) | **39.8 ms** (38.7 ms – 41.2 ms) | better than both |
| `diff-once` | arm64 | **15.1 ms** (14.6 ms – 15.7 ms) | **55.2 ms** (51.5 ms – 59.1 ms) | **42.0 ms** (39.1 ms – 46.0 ms) | better than both |
<!-- end -->

<!-- table page-time-nocache -->
| Server time, nothing kept in memory |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home` | x86-64 | **20.9 ms** (20.1 ms – 21.0 ms) | **105 ms** (102 ms – 106 ms) | **85.7 ms** (82.6 ms – 89.7 ms) | better than both |
| `home` | arm64 | **19.6 ms** (18.6 ms – 20.1 ms) | **122 ms** (121 ms – 123 ms) | **92.7 ms** (89.2 ms – 94.7 ms) | better than both |
| `home-small` | x86-64 | **8.51 ms** (8.42 ms – 8.56 ms) | **21.5 ms** (20.0 ms – 22.6 ms) | **9.15 ms** (8.59 ms – 9.57 ms) | better than Forgejo, no clear difference to Gitea |
| `home-small` | arm64 | **8.55 ms** (8.26 ms – 8.69 ms) | **22.9 ms** (19.8 ms – 32.0 ms) | **10.4 ms** (9.64 ms – 10.8 ms) | better than both |
| `home-images` | x86-64 | **43.6 ms** (43.0 ms – 44.1 ms) | **22.7 ms** (21.4 ms – 23.5 ms) | **9.01 ms** (8.79 ms – 10.4 ms) | worse than both |
| `home-images` | arm64 | **44.8 ms** (44.3 ms – 46.3 ms) | **29.7 ms** (23.0 ms – 30.5 ms) | **10.4 ms** (9.26 ms – 10.9 ms) | worse than both |
| `dir` | x86-64 | **22.4 ms** (21.9 ms – 23.1 ms) | **153 ms** (151 ms – 158 ms) | **222 ms** (215 ms – 228 ms) | better than both |
| `dir` | arm64 | **21.0 ms** (20.6 ms – 21.3 ms) | **189 ms** (186 ms – 192 ms) | **230 ms** (225 ms – 233 ms) | better than both |
| `dir-many` | x86-64 | **24.4 ms** (24.2 ms – 25.9 ms) | **563 ms** (559 ms – 565 ms) | **293 ms** (286 ms – 297 ms) | better than both |
| `dir-many` | arm64 | **24.1 ms** (22.9 ms – 25.6 ms) | **660 ms** (653 ms – 663 ms) | **344 ms** (340 ms – 347 ms) | better than both |
| `file` | x86-64 | **17.3 ms** (17.2 ms – 18.2 ms) | **131 ms** (126 ms – 137 ms) | **166 ms** (163 ms – 174 ms) | better than both |
| `file` | arm64 | **17.7 ms** (17.4 ms – 17.9 ms) | **147 ms** (145 ms – 150 ms) | **183 ms** (181 ms – 183 ms) | better than both |
| `history` | x86-64 | **21.0 ms** (20.5 ms – 23.8 ms) | **60.0 ms** (58.5 ms – 62.1 ms) | **40.1 ms** (39.8 ms – 40.5 ms) | better than both |
| `history` | arm64 | **22.8 ms** (21.0 ms – 24.7 ms) | **65.7 ms** (61.3 ms – 68.2 ms) | **39.5 ms** (39.1 ms – 39.7 ms) | better than both |
| `history-file` | x86-64 | **71.4 ms** (70.3 ms – 73.0 ms) | **403 ms** (399 ms – 414 ms) | **394 ms** (383 ms – 402 ms) | better than both |
| `history-file` | arm64 | **71.7 ms** (70.9 ms – 73.3 ms) | **400 ms** (398 ms – 411 ms) | **382 ms** (378 ms – 387 ms) | better than both |
| `diff` | x86-64 | **13.1 ms** (12.9 ms – 13.5 ms) | **54.2 ms** (54.1 ms – 55.4 ms) | **42.1 ms** (40.9 ms – 46.5 ms) | better than both |
| `diff` | arm64 | **13.4 ms** (12.9 ms – 13.9 ms) | **63.9 ms** (62.9 ms – 64.6 ms) | **45.9 ms** (45.1 ms – 47.0 ms) | better than both |
| `blame` | x86-64 | **236 ms** (234 ms – 238 ms) | **596 ms** (594 ms – 611 ms) | **578 ms** (575 ms – 595 ms) | better than both |
| `blame` | arm64 | **231 ms** (226 ms – 236 ms) | **670 ms** (667 ms – 674 ms) | **603 ms** (600 ms – 616 ms) | better than both |
<!-- end -->

### CPU time

Of the server and every Git that it starts.

<!-- table page-cpu -->
| CPU time for a page view |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home` | x86-64 | **2.55 ms** (2.53 ms – 2.65 ms) | **122 ms** (120 ms – 125 ms) | **118 ms** (116 ms – 124 ms) | better than both |
| `home` | arm64 | **2.32 ms** (2.22 ms – 2.40 ms) | **135 ms** (131 ms – 138 ms) | **118 ms** (114 ms – 123 ms) | better than both |
| `home-small` | x86-64 | **0.46 ms** (0.42 ms – 0.46 ms) | **24.2 ms** (23.4 ms – 27.4 ms) | too noisy | better than Forgejo |
| `home-small` | arm64 | **0.42 ms** (0.41 ms – 0.46 ms) | **23.8 ms** (22.5 ms – 24.6 ms) | **11.5 ms** (10.6 ms – 14.5 ms) | better than both |
| `home-images` | x86-64 | **0.64 ms** (0.62 ms – 0.66 ms) | **22.7 ms** (22.6 ms – 28.2 ms) | too noisy | better than Forgejo |
| `home-images` | arm64 | **0.61 ms** (0.58 ms – 0.71 ms) | **23.6 ms** (21.8 ms – 27.3 ms) | **11.4 ms** (10.1 ms – 15.3 ms) | better than both |
| `dir` | x86-64 | **3.38 ms** (3.26 ms – 3.40 ms) | **180 ms** (178 ms – 182 ms) | **294 ms** (284 ms – 299 ms) | better than both |
| `dir` | arm64 | **3.11 ms** (3.05 ms – 3.28 ms) | **206 ms** (204 ms – 208 ms) | **287 ms** (280 ms – 296 ms) | better than both |
| `dir-many` | x86-64 | **5.19 ms** (5.00 ms – 5.51 ms) | **687 ms** (680 ms – 689 ms) | **347 ms** (340 ms – 349 ms) | better than both |
| `dir-many` | arm64 | **4.92 ms** (4.89 ms – 5.12 ms) | **753 ms** (752 ms – 767 ms) | **395 ms** (385 ms – 403 ms) | better than both |
| `file` | x86-64 | **0.63 ms** (0.63 ms – 0.64 ms) | **148 ms** (139 ms – 148 ms) | **211 ms** (204 ms – 221 ms) | better than both |
| `file` | arm64 | **0.64 ms** (0.61 ms – 0.66 ms) | **159 ms** (157 ms – 162 ms) | **219 ms** (215 ms – 225 ms) | better than both |
| `history` | x86-64 | **0.88 ms** (0.87 ms – 0.90 ms) | **62.3 ms** (61.2 ms – 66.1 ms) | **30.4 ms** (29.0 ms – 34.1 ms) | better than both |
| `history` | arm64 | **0.91 ms** (0.91 ms – 0.95 ms) | **62.3 ms** (61.3 ms – 64.3 ms) | **33.5 ms** (30.7 ms – 35.5 ms) | better than both |
| `history-file` | x86-64 | **0.87 ms** (0.85 ms – 0.88 ms) | **410 ms** (408 ms – 423 ms) | **394 ms** (381 ms – 400 ms) | better than both |
| `history-file` | arm64 | **0.86 ms** (0.85 ms – 0.88 ms) | **401 ms** (399 ms – 411 ms) | **383 ms** (379 ms – 391 ms) | better than both |
| `diff` | x86-64 | **0.63 ms** (0.62 ms – 0.64 ms) | **56.6 ms** (55.4 ms – 58.3 ms) | **48.5 ms** (47.6 ms – 50.6 ms) | better than both |
| `diff` | arm64 | **0.64 ms** (0.64 ms – 0.67 ms) | **60.6 ms** (59.3 ms – 62.7 ms) | **52.2 ms** (52.0 ms – 53.4 ms) | better than both |
| `blame` | x86-64 | **1.60 ms** (1.58 ms – 1.62 ms) | **650 ms** (646 ms – 664 ms) | **674 ms** (657 ms – 686 ms) | better than both |
| `blame` | arm64 | **1.68 ms** (1.67 ms – 1.77 ms) | **712 ms** (707 ms – 716 ms) | **681 ms** (675 ms – 696 ms) | better than both |
| `file-once` | x86-64 | **11.8 ms** (11.6 ms – 12.6 ms) | **70.3 ms** (69.4 ms – 73.0 ms) | **152 ms** (143 ms – 155 ms) | better than both |
| `file-once` | arm64 | **12.0 ms** (11.6 ms – 12.8 ms) | **71.6 ms** (70.5 ms – 73.1 ms) | **139 ms** (139 ms – 145 ms) | better than both |
| `diff-once` | x86-64 | **19.2 ms** (18.6 ms – 20.3 ms) | **58.8 ms** (58.3 ms – 60.4 ms) | **57.7 ms** (54.8 ms – 59.9 ms) | better than both |
| `diff-once` | arm64 | **19.4 ms** (18.4 ms – 19.7 ms) | **60.9 ms** (60.5 ms – 62.8 ms) | **59.0 ms** (56.9 ms – 60.6 ms) | better than both |
<!-- end -->

<!-- table page-cpu-nocache -->
| CPU time for a page view, nothing kept in memory |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home` | x86-64 | **23.9 ms** (23.1 ms – 24.1 ms) | **122 ms** (120 ms – 125 ms) | **118 ms** (116 ms – 124 ms) | better than both |
| `home` | arm64 | **21.5 ms** (20.8 ms – 22.1 ms) | **135 ms** (131 ms – 138 ms) | **118 ms** (114 ms – 123 ms) | better than both |
| `home-small` | x86-64 | **9.11 ms** (9.05 ms – 9.13 ms) | **24.2 ms** (23.4 ms – 27.4 ms) | too noisy | better than Forgejo |
| `home-small` | arm64 | **9.09 ms** (8.75 ms – 9.19 ms) | **23.8 ms** (22.5 ms – 24.6 ms) | **11.5 ms** (10.6 ms – 14.5 ms) | better than both |
| `home-images` | x86-64 | **47.0 ms** (46.5 ms – 47.8 ms) | **22.7 ms** (22.6 ms – 28.2 ms) | too noisy | worse than Forgejo |
| `home-images` | arm64 | **48.1 ms** (47.4 ms – 49.4 ms) | **23.6 ms** (21.8 ms – 27.3 ms) | **11.4 ms** (10.1 ms – 15.3 ms) | worse than both |
| `dir` | x86-64 | **25.2 ms** (24.9 ms – 25.8 ms) | **180 ms** (178 ms – 182 ms) | **294 ms** (284 ms – 299 ms) | better than both |
| `dir` | arm64 | **23.0 ms** (22.5 ms – 23.2 ms) | **206 ms** (204 ms – 208 ms) | **287 ms** (280 ms – 296 ms) | better than both |
| `dir-many` | x86-64 | **27.2 ms** (27.1 ms – 28.7 ms) | **687 ms** (680 ms – 689 ms) | **347 ms** (340 ms – 349 ms) | better than both |
| `dir-many` | arm64 | **26.2 ms** (25.0 ms – 27.5 ms) | **753 ms** (752 ms – 767 ms) | **395 ms** (385 ms – 403 ms) | better than both |
| `file` | x86-64 | **18.6 ms** (18.6 ms – 19.5 ms) | **148 ms** (139 ms – 148 ms) | **211 ms** (204 ms – 221 ms) | better than both |
| `file` | arm64 | **18.8 ms** (18.4 ms – 19.0 ms) | **159 ms** (157 ms – 162 ms) | **219 ms** (215 ms – 225 ms) | better than both |
| `history` | x86-64 | **24.7 ms** (24.3 ms – 27.3 ms) | **62.3 ms** (61.2 ms – 66.1 ms) | **30.4 ms** (29.0 ms – 34.1 ms) | better than both |
| `history` | arm64 | **24.9 ms** (23.5 ms – 26.8 ms) | **62.3 ms** (61.3 ms – 64.3 ms) | **33.5 ms** (30.7 ms – 35.5 ms) | better than both |
| `history-file` | x86-64 | **73.6 ms** (72.8 ms – 74.9 ms) | **410 ms** (408 ms – 423 ms) | **394 ms** (381 ms – 400 ms) | better than both |
| `history-file` | arm64 | **73.0 ms** (72.1 ms – 74.7 ms) | **401 ms** (399 ms – 411 ms) | **383 ms** (379 ms – 391 ms) | better than both |
| `diff` | x86-64 | **13.9 ms** (13.7 ms – 14.3 ms) | **56.6 ms** (55.4 ms – 58.3 ms) | **48.5 ms** (47.6 ms – 50.6 ms) | better than both |
| `diff` | arm64 | **13.9 ms** (13.5 ms – 14.6 ms) | **60.6 ms** (59.3 ms – 62.7 ms) | **52.2 ms** (52.0 ms – 53.4 ms) | better than both |
| `blame` | x86-64 | **244 ms** (242 ms – 246 ms) | **650 ms** (646 ms – 664 ms) | **674 ms** (657 ms – 686 ms) | better than both |
| `blame` | arm64 | **236 ms** (231 ms – 240 ms) | **712 ms** (707 ms – 716 ms) | **681 ms** (675 ms – 696 ms) | better than both |
<!-- end -->

### After a push

Somebody pushes one small commit to git/git, and the next one opens a page at once. All three have their default settings and were in use before. The commit changes the first page and `t/`. "What comes later" are last commits that a server leaves out of its page because finding them takes too long, and that the page then asks for by itself.

The page is asked for as soon as `git push` has ended. Blood Source continues from the last commits that it knew before the push. Within about a minute it brings those that it keeps in files up to date in the background, so somebody who comes later waits less. That is not in these numbers.

<!-- table after-push -->
| First view after a push |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home`, server time | x86-64 | **26.7 ms** (26.7 ms – 27.3 ms) | **10.8 s** (10.8 s – 10.8 s) | **10.00 s** (9.95 s – 10.1 s) | better than both |
| `home`, server time | arm64 | **25.7 ms** (25.3 ms – 26.4 ms) | **7.22 s** (7.16 s – 7.29 s) | **6.61 s** (6.56 s – 6.68 s) | better than both |
| `home`, server time, without what comes later | x86-64 | **26.7 ms** (26.7 ms – 27.3 ms) | **1.15 s** (1.14 s – 1.15 s) | **1.23 s** (1.21 s – 1.26 s) | better than both |
| `home`, server time, without what comes later | arm64 | **25.7 ms** (25.3 ms – 26.4 ms) | **1.11 s** (1.11 s – 1.13 s) | **1.23 s** (1.20 s – 1.24 s) | better than both |
| `home`, in the browser, first screen | x86-64 | **273 ms** (269 ms – 312 ms) | **1.22 s** (1.21 s – 1.25 s) | **1.28 s** (1.26 s – 1.30 s) | better than both |
| `home`, in the browser, first screen | arm64 | **311 ms** (292 ms – 315 ms) | **1.21 s** (1.20 s – 1.21 s) | **1.30 s** (1.29 s – 1.31 s) | better than both |
| `home`, in the browser, complete | x86-64 | **405 ms** (402 ms – 443 ms) | **11.3 s** (11.2 s – 11.5 s) | **9.39 s** (7.51 s – 11.0 s) | better than both |
| `home`, in the browser, complete | arm64 | **486 ms** (468 ms – 491 ms) | **7.75 s** (7.63 s – 7.79 s) | **4.09 s** (4.00 s – 4.18 s) | better than both |
| `dir`, server time | x86-64 | **38.6 ms** (37.9 ms – 38.8 ms) | **13.1 s** (13.0 s – 13.3 s) | **12.3 s** (12.3 s – 12.4 s) | better than both |
| `dir`, server time | arm64 | **35.7 ms** (34.7 ms – 39.2 ms) | **8.81 s** (8.74 s – 8.84 s) | **8.47 s** (8.38 s – 8.57 s) | better than both |
| `dir`, server time, without what comes later | x86-64 | **38.6 ms** (37.9 ms – 38.8 ms) | **1.23 s** (1.19 s – 1.23 s) | **1.56 s** (1.53 s – 1.61 s) | better than both |
| `dir`, server time, without what comes later | arm64 | **35.7 ms** (34.7 ms – 39.2 ms) | **1.24 s** (1.20 s – 1.26 s) | **1.43 s** (1.41 s – 1.50 s) | better than both |
| `dir`, in the browser, first screen | x86-64 | **277 ms** (264 ms – 280 ms) | **1.28 s** (1.27 s – 1.30 s) | **1.34 s** (1.33 s – 1.38 s) | better than both |
| `dir`, in the browser, first screen | arm64 | **299 ms** (289 ms – 309 ms) | **1.28 s** (1.27 s – 1.31 s) | **1.37 s** (1.34 s – 1.40 s) | better than both |
| `dir`, in the browser, complete | x86-64 | **527 ms** (522 ms – 542 ms) | **14.0 s** (13.9 s – 14.3 s) | **15.0 s** (14.8 s – 15.1 s) | better than both |
| `dir`, in the browser, complete | arm64 | **631 ms** (610 ms – 639 ms) | **9.62 s** (9.61 s – 9.72 s) | **12.4 s** (12.1 s – 13.9 s) | better than both |
| push and `home`: CPU, until settled | x86-64 | **83.8 ms** (83.0 ms – 85.1 ms) | **21.3 s** (21.3 s – 21.4 s) | **19.8 s** (19.6 s – 20.0 s) | better than both |
| push and `home`: CPU, until settled | arm64 | **79.0 ms** (75.6 ms – 80.1 ms) | **13.6 s** (13.6 s – 13.8 s) | **12.7 s** (12.5 s – 12.8 s) | better than both |
| push and `dir`: CPU, until settled | x86-64 | **95.1 ms** (94.5 ms – 96.3 ms) | **24.4 s** (24.4 s – 24.7 s) | **22.7 s** (22.5 s – 22.9 s) | better than both |
| push and `dir`: CPU, until settled | arm64 | **88.6 ms** (87.2 ms – 103 ms) | **15.7 s** (15.4 s – 15.8 s) | **14.6 s** (14.5 s – 14.8 s) | better than both |
<!-- end -->

### After a restart

The server was in use, is stopped and started again, and somebody opens a page right after its first answer. The machine itself was not restarted.

<!-- table restart -->
| First view after a restart |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home`, server time | x86-64 | **28.3 ms** (27.8 ms – 30.3 ms) | **6.14 s** (5.85 s – 6.17 s) | **6.03 s** (5.93 s – 6.07 s) | better than both |
| `home`, server time | arm64 | **25.0 ms** (24.3 ms – 26.6 ms) | **5.79 s** (5.75 s – 5.82 s) | **5.72 s** (5.66 s – 5.72 s) | better than both |
| `home`, server time, without what comes later | x86-64 | **28.3 ms** (27.8 ms – 30.3 ms) | **1.16 s** (1.14 s – 1.17 s) | **1.18 s** (1.17 s – 1.19 s) | better than both |
| `home`, server time, without what comes later | arm64 | **25.0 ms** (24.3 ms – 26.6 ms) | **1.17 s** (1.16 s – 1.18 s) | **1.18 s** (1.17 s – 1.20 s) | better than both |
| `home`, in the browser, first screen | x86-64 | **244 ms** (236 ms – 255 ms) | **1.24 s** (1.24 s – 1.27 s) | **1.29 s** (1.26 s – 1.31 s) | better than both |
| `home`, in the browser, first screen | arm64 | **289 ms** (271 ms – 298 ms) | **1.26 s** (1.26 s – 1.28 s) | **1.30 s** (1.28 s – 1.30 s) | better than both |
| `home`, in the browser, complete | x86-64 | **365 ms** (361 ms – 386 ms) | **6.53 s** (6.42 s – 6.71 s) | **7.00 s** (6.91 s – 7.07 s) | better than both |
| `home`, in the browser, complete | arm64 | **447 ms** (442 ms – 460 ms) | **6.25 s** (6.16 s – 6.27 s) | **7.05 s** (7.00 s – 7.05 s) | better than both |
| `dir`, server time | x86-64 | **30.5 ms** (29.4 ms – 31.8 ms) | **7.54 s** (7.32 s – 7.60 s) | **7.30 s** (7.21 s – 7.38 s) | better than both |
| `dir`, server time | arm64 | **26.4 ms** (25.9 ms – 28.4 ms) | **7.39 s** (7.35 s – 7.46 s) | **7.41 s** (7.35 s – 7.44 s) | better than both |
| `dir`, server time, without what comes later | x86-64 | **30.5 ms** (29.4 ms – 31.8 ms) | **1.25 s** (1.24 s – 1.26 s) | **1.36 s** (1.33 s – 1.38 s) | better than both |
| `dir`, server time, without what comes later | arm64 | **26.4 ms** (25.9 ms – 28.4 ms) | **1.28 s** (1.26 s – 1.29 s) | **1.37 s** (1.34 s – 1.37 s) | better than both |
| `dir`, in the browser, first screen | x86-64 | **250 ms** (229 ms – 254 ms) | **1.35 s** (1.33 s – 1.38 s) | **1.36 s** (1.33 s – 1.38 s) | better than both |
| `dir`, in the browser, first screen | arm64 | **281 ms** (270 ms – 284 ms) | **1.34 s** (1.33 s – 1.34 s) | **1.34 s** (1.33 s – 1.34 s) | better than both |
| `dir`, in the browser, complete | x86-64 | **475 ms** (443 ms – 479 ms) | **8.20 s** (7.97 s – 8.23 s) | **9.35 s** (9.14 s – 9.41 s) | better than both |
| `dir`, in the browser, complete | arm64 | **591 ms** (588 ms – 602 ms) | **8.18 s** (8.09 s – 8.22 s) | **10.1 s** (10.0 s – 10.2 s) | better than both |
<!-- end -->

### Never opened before

The first visitor of a page, when no server knows anything about it. What Blood Source keeps in files is deleted for this. Forgejo and Gitea keep such answers in the memory of their process by default, so for them it is the same as after a restart. A visitor of Blood Source meets this in any directory except the first page, whose last commits are made within about a minute after a push:

<!-- table never -->
| First view of a page that nobody opened before |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home`, server time | x86-64 | **361 ms** (359 ms – 364 ms) | **6.13 s** (5.91 s – 6.17 s) | **5.95 s** (5.85 s – 6.03 s) | better than both |
| `home`, server time | arm64 | **361 ms** (360 ms – 364 ms) | **5.80 s** (5.74 s – 5.85 s) | **5.69 s** (5.65 s – 5.77 s) | better than both |
| `home`, server time, without what comes later | x86-64 | **59.1 ms** (58.5 ms – 59.5 ms) | **1.15 s** (1.14 s – 1.17 s) | **1.17 s** (1.17 s – 1.19 s) | better than both |
| `home`, server time, without what comes later | arm64 | **58.8 ms** (58.0 ms – 63.2 ms) | **1.17 s** (1.16 s – 1.18 s) | **1.18 s** (1.18 s – 1.19 s) | better than both |
| `dir`, server time | x86-64 | **1.09 s** (1.09 s – 1.11 s) | **7.54 s** (7.36 s – 7.61 s) | **7.31 s** (7.16 s – 7.35 s) | better than both |
| `dir`, server time | arm64 | **1.15 s** (1.14 s – 1.15 s) | **7.39 s** (7.34 s – 7.43 s) | **7.38 s** (7.33 s – 7.40 s) | better than both |
| `dir`, server time, without what comes later | x86-64 | **61.2 ms** (60.6 ms – 62.8 ms) | **1.26 s** (1.25 s – 1.26 s) | **1.36 s** (1.33 s – 1.37 s) | better than both |
| `dir`, server time, without what comes later | arm64 | **60.3 ms** (59.6 ms – 61.8 ms) | **1.27 s** (1.26 s – 1.29 s) | **1.36 s** (1.34 s – 1.37 s) | better than both |
<!-- end -->

### Bytes

As they travel. Blood Source compresses its answers. Forgejo and Gitea do not by default, and many put a proxy in front that does. So nobody is called better here.

<!-- table page-bytes -->
| Answers for a page view |  | Blood Source | Forgejo | Gitea |
|---|---|---|---|---|
| `home` | x86-64 | **40.4 KB** | **758 KB** (758 KB – 758 KB) | **577 KB** |
| `home` | arm64 | **40.4 KB** | **758 KB** | **577 KB** |
| `home-small` | x86-64 | **3.40 KB** | **50.4 KB** | **55.2 KB** (55.2 KB – 55.2 KB) |
| `home-small` | arm64 | **3.41 KB** | **50.4 KB** | **55.2 KB** (55.2 KB – 55.2 KB) |
| `home-images` | x86-64 | **3.83 KB** | **51.5 KB** | **55.8 KB** (55.8 KB – 55.8 KB) |
| `home-images` | arm64 | **3.83 KB** | **51.5 KB** | **55.8 KB** (55.8 KB – 55.8 KB) |
| `dir` | x86-64 | **64.6 KB** | **1.65 MB** | **1.72 MB** (1.72 MB – 1.72 MB) |
| `dir` | arm64 | **64.6 KB** | **1.65 MB** (1.65 MB – 1.65 MB) | **1.72 MB** (1.72 MB – 1.72 MB) |
| `dir-many` | x86-64 | **21.6 KB** | **6.24 MB** | **5.52 MB** |
| `dir-many` | arm64 | **21.6 KB** | **6.24 MB** | **5.52 MB** |
| `file` | x86-64 | **49.3 KB** | **780 KB** | **911 KB** (911 KB – 911 KB) |
| `file` | arm64 | **49.3 KB** | **780 KB** | **911 KB** (911 KB – 911 KB) |
| `history` | x86-64 | **10.0 KB** | **206 KB** | **218 KB** |
| `history` | arm64 | **10.0 KB** | **206 KB** | **218 KB** |
| `history-file` | x86-64 | **9.82 KB** | **272 KB** | **284 KB** |
| `history-file` | arm64 | **9.82 KB** | **272 KB** | **284 KB** |
| `diff` | x86-64 | **5.19 KB** | **169 KB** | **178 KB** |
| `diff` | arm64 | **5.19 KB** | **169 KB** | **178 KB** |
| `blame` | x86-64 | **44.1 KB** | **4.16 MB** | **3.10 MB** (3.10 MB – 3.10 MB) |
| `blame` | arm64 | **44.1 KB** | **4.16 MB** | **3.10 MB** (3.10 MB – 3.10 MB) |
| `file-once` | x86-64 | **38.5 KB** | **150 KB** (150 KB – 150 KB) | **523 KB** (523 KB – 523 KB) |
| `file-once` | arm64 | **38.5 KB** | **150 KB** (150 KB – 150 KB) | **523 KB** (523 KB – 523 KB) |
| `diff-once` | x86-64 | **8.56 KB** | **113 KB** (113 KB – 113 KB) | **119 KB** |
| `diff-once` | arm64 | **8.56 KB** | **113 KB** (113 KB – 113 KB) | **119 KB** (119 KB – 119 KB) |
<!-- end -->

### In the browser

Chromium without a window, with the network of the machine itself, so without any delay of a network. Blood Source sends data and lets the browser draw it. Forgejo and Gitea send finished HTML. The time until the content is there is therefore the fair comparison, not that of the server.

First visit, with an empty cache, until a given text of the first screen is drawn. The text has to be visible in the window:

<!-- table visit-first -->
| First visit, first screen |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home` | x86-64 | **284 ms** (276 ms – 302 ms) | **237 ms** (230 ms – 258 ms) | **223 ms** (206 ms – 269 ms) | worse than both |
| `home` | arm64 | **286 ms** (282 ms – 299 ms) | **238 ms** (224 ms – 254 ms) | **227 ms** (200 ms – 236 ms) | worse than both |
| `home-small` | x86-64 | **202 ms** (199 ms – 216 ms) | **185 ms** (179 ms – 187 ms) | too noisy | no clear difference to Forgejo |
| `home-small` | arm64 | **216 ms** (213 ms – 241 ms) | **182 ms** (178 ms – 187 ms) | **124 ms** (114 ms – 136 ms) | worse than both |
| `home-images` | x86-64 | **233 ms** (229 ms – 252 ms) | **193 ms** (146 ms – 195 ms) | **122 ms** (115 ms – 145 ms) | worse than both |
| `home-images` | arm64 | **246 ms** (231 ms – 270 ms) | **193 ms** (190 ms – 208 ms) | **134 ms** (132 ms – 142 ms) | worse than both |
| `dir` | x86-64 | **248 ms** (244 ms – 253 ms) | **274 ms** (263 ms – 291 ms) | **246 ms** (233 ms – 255 ms) | better than Forgejo, no clear difference to Gitea |
| `dir` | arm64 | **279 ms** (269 ms – 289 ms) | **224 ms** (221 ms – 250 ms) | **241 ms** (224 ms – 257 ms) | worse than both |
| `dir-many` | x86-64 | **240 ms** (239 ms – 251 ms) | **660 ms** (645 ms – 684 ms) | **206 ms** (202 ms – 224 ms) | better than Forgejo, worse than Gitea |
| `dir-many` | arm64 | **265 ms** (261 ms – 278 ms) | **530 ms** (526 ms – 541 ms) | **203 ms** (177 ms – 230 ms) | better than Forgejo, worse than Gitea |
| `file` | x86-64 | **257 ms** (253 ms – 290 ms) | **328 ms** (297 ms – 365 ms) | **361 ms** (351 ms – 374 ms) | better than both |
| `file` | arm64 | **270 ms** (261 ms – 311 ms) | **411 ms** (396 ms – 435 ms) | **392 ms** (389 ms – 413 ms) | better than both |
| `history` | x86-64 | **266 ms** (264 ms – 269 ms) | **154 ms** (149 ms – 202 ms) | **146 ms** (131 ms – 150 ms) | worse than both |
| `history` | arm64 | **302 ms** (286 ms – 331 ms) | **178 ms** (159 ms – 185 ms) | **160 ms** (147 ms – 163 ms) | worse than both |
| `history-file` | x86-64 | **280 ms** (279 ms – 295 ms) | **528 ms** (524 ms – 537 ms) | **533 ms** (523 ms – 540 ms) | better than both |
| `history-file` | arm64 | **329 ms** (321 ms – 330 ms) | **520 ms** (509 ms – 529 ms) | **522 ms** (504 ms – 525 ms) | better than both |
| `diff` | x86-64 | **243 ms** (240 ms – 251 ms) | **284 ms** (280 ms – 300 ms) | **243 ms** (233 ms – 250 ms) | better than Forgejo, no clear difference to Gitea |
| `diff` | arm64 | **257 ms** (256 ms – 266 ms) | **297 ms** (275 ms – 322 ms) | **264 ms** (251 ms – 271 ms) | better than Forgejo, no clear difference to Gitea |
| `blame` | x86-64 | **260 ms** (238 ms – 265 ms) | **867 ms** (861 ms – 898 ms) | **775 ms** (767 ms – 786 ms) | better than both |
| `blame` | arm64 | **272 ms** (247 ms – 289 ms) | **828 ms** (817 ms – 848 ms) | **661 ms** (656 ms – 663 ms) | better than both |
<!-- end -->

First visit, until the last entry is in the page too, however far down, and in directories its last commit. For `history` and `history-file`, until the last of 50 commits is there:

<!-- table visit-complete -->
| First visit, complete |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home` | x86-64 | **417 ms** (410 ms – 450 ms) | **435 ms** (432 ms – 469 ms) | **630 ms** (607 ms – 658 ms) | no clear difference to Forgejo, better than Gitea |
| `home` | arm64 | **459 ms** (450 ms – 482 ms) | **472 ms** (454 ms – 490 ms) | **878 ms** (824 ms – 912 ms) | no clear difference to Forgejo, better than Gitea |
| `home-small` | x86-64 | **202 ms** (199 ms – 216 ms) | **185 ms** (179 ms – 187 ms) | too noisy | no clear difference to Forgejo |
| `home-small` | arm64 | **216 ms** (213 ms – 241 ms) | **182 ms** (178 ms – 187 ms) | **124 ms** (114 ms – 138 ms) | worse than both |
| `home-images` | x86-64 | **233 ms** (229 ms – 252 ms) | **193 ms** (146 ms – 195 ms) | **122 ms** (115 ms – 145 ms) | worse than both |
| `home-images` | arm64 | **246 ms** (231 ms – 270 ms) | **193 ms** (190 ms – 209 ms) | **134 ms** (132 ms – 142 ms) | worse than both |
| `dir` | x86-64 | **501 ms** (494 ms – 513 ms) | **587 ms** (580 ms – 605 ms) | **1.06 s** (1.06 s – 1.08 s) | better than both |
| `dir` | arm64 | **606 ms** (590 ms – 617 ms) | **668 ms** (646 ms – 679 ms) | **1.60 s** (1.58 s – 1.60 s) | better than both |
| `dir-many` | x86-64 | **1.21 s** (1.19 s – 1.21 s) | **2.08 s** (2.05 s – 2.11 s) | **3.94 s** (3.93 s – 4.02 s) | better than both |
| `dir-many` | arm64 | **1.50 s** (1.47 s – 1.57 s) | **2.35 s** (2.33 s – 2.40 s) | **6.23 s** (6.12 s – 6.33 s) | better than both |
| `history` | x86-64 | **266 ms** (264 ms – 269 ms) | **203 ms** (187 ms – 222 ms) | **210 ms** (205 ms – 216 ms) | worse than both |
| `history` | arm64 | **302 ms** (286 ms – 331 ms) | **182 ms** (179 ms – 186 ms) | **227 ms** (219 ms – 235 ms) | worse than both |
| `history-file` | x86-64 | **281 ms** (279 ms – 295 ms) | **570 ms** (567 ms – 584 ms) | **602 ms** (596 ms – 605 ms) | better than both |
| `history-file` | arm64 | **329 ms** (321 ms – 330 ms) | **546 ms** (535 ms – 556 ms) | **597 ms** (595 ms – 620 ms) | better than both |
<!-- end -->

First visit, "largest contentful paint" as Chrome defines it:

<!-- table visit-largest -->
| First visit, largest contentful paint |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home` | x86-64 | **292 ms** (284 ms – 328 ms) | **232 ms** (220 ms – 248 ms) | **240 ms** (196 ms – 264 ms) | worse than both |
| `home` | arm64 | **312 ms** (300 ms – 336 ms) | **220 ms** (212 ms – 244 ms) | **228 ms** (200 ms – 244 ms) | worse than both |
| `home-small` | x86-64 | **232 ms** (212 ms – 236 ms) | **172 ms** (168 ms – 172 ms) | **148 ms** (140 ms – 152 ms) | worse than both |
| `home-small` | arm64 | **244 ms** (232 ms – 252 ms) | **168 ms** (156 ms – 168 ms) | **156 ms** (144 ms – 164 ms) | worse than both |
| `home-images` | x86-64 | **264 ms** (264 ms – 268 ms) | **172 ms** (164 ms – 176 ms) | **144 ms** (140 ms – 144 ms) | worse than both |
| `home-images` | arm64 | **260 ms** (252 ms – 276 ms) | **172 ms** (160 ms – 180 ms) | **156 ms** (148 ms – 164 ms) | worse than both |
| `dir` | x86-64 | **272 ms** (268 ms – 284 ms) | **228 ms** (224 ms – 252 ms) | **240 ms** (220 ms – 252 ms) | worse than both |
| `dir` | arm64 | **288 ms** (284 ms – 300 ms) | **212 ms** (204 ms – 224 ms) | **208 ms** (204 ms – 220 ms) | worse than both |
| `dir-many` | x86-64 | **264 ms** (252 ms – 272 ms) | **612 ms** (588 ms – 620 ms) | **172 ms** (164 ms – 176 ms) | better than Forgejo, worse than Gitea |
| `dir-many` | arm64 | **272 ms** (268 ms – 288 ms) | **476 ms** (472 ms – 492 ms) | **152 ms** (144 ms – 160 ms) | better than Forgejo, worse than Gitea |
| `file` | x86-64 | **280 ms** (272 ms – 288 ms) | **296 ms** (264 ms – 332 ms) | **328 ms** (316 ms – 336 ms) | no clear difference to Forgejo, better than Gitea |
| `file` | arm64 | **284 ms** (280 ms – 288 ms) | **328 ms** (316 ms – 348 ms) | **328 ms** (324 ms – 348 ms) | better than both |
| `history` | x86-64 | **268 ms** (264 ms – 272 ms) | **152 ms** (148 ms – 184 ms) | **132 ms** (132 ms – 140 ms) | worse than both |
| `history` | arm64 | **296 ms** (284 ms – 324 ms) | **164 ms** (156 ms – 164 ms) | **136 ms** (132 ms – 144 ms) | worse than both |
| `history-file` | x86-64 | **284 ms** (284 ms – 292 ms) | **524 ms** (516 ms – 528 ms) | **516 ms** (516 ms – 524 ms) | better than both |
| `history-file` | arm64 | **324 ms** (316 ms – 328 ms) | **512 ms** (500 ms – 516 ms) | **496 ms** (492 ms – 504 ms) | better than both |
| `diff` | x86-64 | **260 ms** (252 ms – 268 ms) | **176 ms** (172 ms – 188 ms) | **116 ms** (108 ms – 120 ms) | worse than both |
| `diff` | arm64 | **284 ms** (272 ms – 292 ms) | **124 ms** (124 ms – 128 ms) | **120 ms** (116 ms – 124 ms) | worse than both |
| `blame` | x86-64 | **248 ms** (236 ms – 252 ms) | **844 ms** (836 ms – 848 ms) | **812 ms** (796 ms – 832 ms) | better than both |
| `blame` | arm64 | **256 ms** (252 ms – 268 ms) | **808 ms** (776 ms – 856 ms) | **692 ms** (688 ms – 708 ms) | better than both |
<!-- end -->

The first visit again, with a Blood Source that keeps nothing in memory:

<!-- table visit-first-nocache -->
| First visit, first screen, nothing kept in memory |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home` | x86-64 | **282 ms** (276 ms – 299 ms) | **237 ms** (230 ms – 258 ms) | **223 ms** (206 ms – 269 ms) | worse than both |
| `home` | arm64 | **300 ms** (289 ms – 310 ms) | **238 ms** (224 ms – 254 ms) | **227 ms** (200 ms – 236 ms) | worse than both |
| `home-small` | x86-64 | **201 ms** (197 ms – 225 ms) | **185 ms** (179 ms – 187 ms) | too noisy | no clear difference to Forgejo |
| `home-small` | arm64 | **218 ms** (216 ms – 229 ms) | **182 ms** (178 ms – 187 ms) | **124 ms** (114 ms – 136 ms) | worse than both |
| `home-images` | x86-64 | **203 ms** (200 ms – 222 ms) | **193 ms** (146 ms – 195 ms) | **122 ms** (115 ms – 145 ms) | no clear difference to Forgejo, worse than Gitea |
| `home-images` | arm64 | **225 ms** (213 ms – 244 ms) | **193 ms** (190 ms – 208 ms) | **134 ms** (132 ms – 142 ms) | worse than both |
| `dir` | x86-64 | **273 ms** (267 ms – 287 ms) | **274 ms** (263 ms – 291 ms) | **246 ms** (233 ms – 255 ms) | no clear difference to Forgejo, worse than Gitea |
| `dir` | arm64 | **291 ms** (281 ms – 304 ms) | **224 ms** (221 ms – 250 ms) | **241 ms** (224 ms – 257 ms) | worse than both |
| `dir-many` | x86-64 | **244 ms** (242 ms – 256 ms) | **660 ms** (645 ms – 684 ms) | **206 ms** (202 ms – 224 ms) | better than Forgejo, worse than Gitea |
| `dir-many` | arm64 | **272 ms** (263 ms – 277 ms) | **530 ms** (526 ms – 541 ms) | **203 ms** (177 ms – 230 ms) | better than Forgejo, worse than Gitea |
| `file` | x86-64 | **250 ms** (242 ms – 252 ms) | **328 ms** (297 ms – 365 ms) | **361 ms** (351 ms – 374 ms) | better than both |
| `file` | arm64 | **260 ms** (243 ms – 274 ms) | **411 ms** (396 ms – 435 ms) | **392 ms** (389 ms – 413 ms) | better than both |
| `history` | x86-64 | **264 ms** (261 ms – 272 ms) | **154 ms** (149 ms – 202 ms) | **146 ms** (131 ms – 150 ms) | worse than both |
| `history` | arm64 | **301 ms** (292 ms – 310 ms) | **178 ms** (159 ms – 185 ms) | **160 ms** (147 ms – 163 ms) | worse than both |
| `history-file` | x86-64 | **282 ms** (280 ms – 290 ms) | **528 ms** (524 ms – 537 ms) | **533 ms** (523 ms – 540 ms) | better than both |
| `history-file` | arm64 | **329 ms** (327 ms – 346 ms) | **520 ms** (509 ms – 529 ms) | **522 ms** (504 ms – 525 ms) | better than both |
| `diff` | x86-64 | **242 ms** (236 ms – 246 ms) | **284 ms** (280 ms – 300 ms) | **243 ms** (233 ms – 250 ms) | better than Forgejo, no clear difference to Gitea |
| `diff` | arm64 | **260 ms** (256 ms – 270 ms) | **297 ms** (275 ms – 322 ms) | **264 ms** (251 ms – 271 ms) | better than Forgejo, no clear difference to Gitea |
| `blame` | x86-64 | **231 ms** (222 ms – 239 ms) | **867 ms** (861 ms – 898 ms) | **775 ms** (767 ms – 786 ms) | better than both |
| `blame` | arm64 | **245 ms** (227 ms – 251 ms) | **828 ms** (817 ms – 848 ms) | **661 ms** (656 ms – 663 ms) | better than both |
<!-- end -->

<!-- table visit-complete-nocache -->
| First visit, complete, nothing kept in memory |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home` | x86-64 | **415 ms** (404 ms – 436 ms) | **435 ms** (432 ms – 469 ms) | **630 ms** (607 ms – 658 ms) | no clear difference to Forgejo, better than Gitea |
| `home` | arm64 | **466 ms** (455 ms – 466 ms) | **472 ms** (454 ms – 490 ms) | **878 ms** (824 ms – 912 ms) | no clear difference to Forgejo, better than Gitea |
| `home-small` | x86-64 | **201 ms** (197 ms – 225 ms) | **185 ms** (179 ms – 187 ms) | too noisy | no clear difference to Forgejo |
| `home-small` | arm64 | **218 ms** (216 ms – 229 ms) | **182 ms** (178 ms – 187 ms) | **124 ms** (114 ms – 138 ms) | worse than both |
| `home-images` | x86-64 | **203 ms** (200 ms – 222 ms) | **193 ms** (146 ms – 195 ms) | **122 ms** (115 ms – 145 ms) | no clear difference to Forgejo, worse than Gitea |
| `home-images` | arm64 | **225 ms** (213 ms – 244 ms) | **193 ms** (190 ms – 209 ms) | **134 ms** (132 ms – 142 ms) | worse than both |
| `dir` | x86-64 | **529 ms** (509 ms – 556 ms) | **587 ms** (580 ms – 605 ms) | **1.06 s** (1.06 s – 1.08 s) | better than both |
| `dir` | arm64 | **616 ms** (608 ms – 634 ms) | **668 ms** (646 ms – 679 ms) | **1.60 s** (1.58 s – 1.60 s) | no clear difference to Forgejo, better than Gitea |
| `dir-many` | x86-64 | **1.21 s** (1.20 s – 1.22 s) | **2.08 s** (2.05 s – 2.11 s) | **3.94 s** (3.93 s – 4.02 s) | better than both |
| `dir-many` | arm64 | **1.53 s** (1.50 s – 1.59 s) | **2.35 s** (2.33 s – 2.40 s) | **6.23 s** (6.12 s – 6.33 s) | better than both |
| `history` | x86-64 | **264 ms** (261 ms – 272 ms) | **203 ms** (187 ms – 222 ms) | **210 ms** (205 ms – 216 ms) | worse than both |
| `history` | arm64 | **301 ms** (292 ms – 310 ms) | **182 ms** (179 ms – 186 ms) | **227 ms** (219 ms – 235 ms) | worse than both |
| `history-file` | x86-64 | **282 ms** (280 ms – 290 ms) | **570 ms** (567 ms – 584 ms) | **602 ms** (596 ms – 605 ms) | better than both |
| `history-file` | arm64 | **329 ms** (327 ms – 346 ms) | **546 ms** (535 ms – 556 ms) | **597 ms** (595 ms – 620 ms) | better than both |
<!-- end -->

The same page again, with what the browser keeps:

<!-- table again-first -->
| Again, first screen |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home` | x86-64 | **151 ms** (149 ms – 159 ms) | **186 ms** (173 ms – 297 ms) | **167 ms** (132 ms – 232 ms) | better than Forgejo, no clear difference to Gitea |
| `home` | arm64 | **170 ms** (161 ms – 185 ms) | too noisy | **251 ms** (244 ms – 255 ms) | better than Gitea |
| `home-small` | x86-64 | **94.1 ms** (88.5 ms – 97.5 ms) | **105 ms** (94.3 ms – 111 ms) | **138 ms** (119 ms – 143 ms) | no clear difference to Forgejo, better than Gitea |
| `home-small` | arm64 | **92.7 ms** (86.2 ms – 97.5 ms) | **103 ms** (98.4 ms – 121 ms) | too noisy | better than Forgejo |
| `home-images` | x86-64 | **121 ms** (114 ms – 126 ms) | **121 ms** (116 ms – 130 ms) | **128 ms** (125 ms – 137 ms) | no clear difference |
| `home-images` | arm64 | **117 ms** (99.1 ms – 128 ms) | **121 ms** (112 ms – 133 ms) | too noisy | no clear difference to Forgejo |
| `dir` | x86-64 | **147 ms** (140 ms – 157 ms) | **205 ms** (197 ms – 278 ms) | **217 ms** (216 ms – 230 ms) | better than both |
| `dir` | arm64 | **158 ms** (152 ms – 192 ms) | **218 ms** (193 ms – 472 ms) | **178 ms** (173 ms – 250 ms) | better than Forgejo, no clear difference to Gitea |
| `dir-many` | x86-64 | **165 ms** (161 ms – 168 ms) | too noisy | **266 ms** (254 ms – 268 ms) | better than Gitea |
| `dir-many` | arm64 | too noisy | too noisy | **209 ms** (195 ms – 234 ms) | – |
| `file` | x86-64 | **120 ms** (109 ms – 126 ms) | **316 ms** (284 ms – 569 ms) | too noisy | better than Forgejo |
| `file` | arm64 | too noisy | **321 ms** (313 ms – 332 ms) | too noisy | – |
| `history` | x86-64 | **158 ms** (142 ms – 160 ms) | **162 ms** (140 ms – 175 ms) | **110 ms** (95.9 ms – 117 ms) | no clear difference to Forgejo, worse than Gitea |
| `history` | arm64 | **190 ms** (164 ms – 194 ms) | **184 ms** (180 ms – 193 ms) | too noisy | no clear difference to Forgejo |
| `history-file` | x86-64 | **183 ms** (154 ms – 186 ms) | **545 ms** (487 ms – 574 ms) | **479 ms** (478 ms – 504 ms) | better than both |
| `history-file` | arm64 | **193 ms** (191 ms – 241 ms) | **476 ms** (448 ms – 531 ms) | **450 ms** (447 ms – 486 ms) | better than both |
| `diff` | x86-64 | **120 ms** (112 ms – 122 ms) | **171 ms** (168 ms – 188 ms) | **218 ms** (189 ms – 222 ms) | better than both |
| `diff` | arm64 | **126 ms** (106 ms – 134 ms) | **194 ms** (182 ms – 199 ms) | **202 ms** (189 ms – 203 ms) | better than both |
| `blame` | x86-64 | **154 ms** (118 ms – 155 ms) | **883 ms** (853 ms – 897 ms) | **765 ms** (758 ms – 782 ms) | better than both |
| `blame` | arm64 | **165 ms** (136 ms – 172 ms) | **780 ms** (764 ms – 784 ms) | **610 ms** (591 ms – 624 ms) | better than both |
<!-- end -->

<!-- table again-complete -->
| Again, complete |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home` | x86-64 | **260 ms** (260 ms – 276 ms) | **407 ms** (398 ms – 487 ms) | **605 ms** (580 ms – 669 ms) | better than both |
| `home` | arm64 | **309 ms** (305 ms – 327 ms) | too noisy | **948 ms** (925 ms – 982 ms) | better than Gitea |
| `home-small` | x86-64 | **94.1 ms** (88.5 ms – 97.5 ms) | **105 ms** (94.3 ms – 111 ms) | **138 ms** (119 ms – 143 ms) | no clear difference to Forgejo, better than Gitea |
| `home-small` | arm64 | **92.8 ms** (86.2 ms – 97.6 ms) | **103 ms** (98.4 ms – 121 ms) | too noisy | better than Forgejo |
| `home-images` | x86-64 | **121 ms** (114 ms – 126 ms) | **121 ms** (116 ms – 130 ms) | **128 ms** (125 ms – 137 ms) | no clear difference |
| `home-images` | arm64 | **117 ms** (99.1 ms – 128 ms) | **121 ms** (112 ms – 133 ms) | too noisy | no clear difference to Forgejo |
| `dir` | x86-64 | **395 ms** (366 ms – 411 ms) | **627 ms** (610 ms – 658 ms) | **1.09 s** (1.06 s – 1.10 s) | better than both |
| `dir` | arm64 | **462 ms** (445 ms – 478 ms) | **737 ms** (665 ms – 950 ms) | **1.64 s** (1.62 s – 1.72 s) | better than both |
| `dir-many` | x86-64 | **1.08 s** (1.06 s – 1.08 s) | **2.31 s** (2.13 s – 2.60 s) | **3.90 s** (3.75 s – 3.94 s) | better than both |
| `dir-many` | arm64 | **1.38 s** (1.31 s – 1.46 s) | **3.12 s** (2.47 s – 3.44 s) | **6.33 s** (6.23 s – 6.68 s) | better than both |
| `history` | x86-64 | **158 ms** (142 ms – 160 ms) | **169 ms** (160 ms – 175 ms) | **203 ms** (199 ms – 219 ms) | no clear difference to Forgejo, better than Gitea |
| `history` | arm64 | **190 ms** (164 ms – 194 ms) | **189 ms** (180 ms – 198 ms) | **229 ms** (225 ms – 240 ms) | no clear difference to Forgejo, better than Gitea |
| `history-file` | x86-64 | **183 ms** (154 ms – 186 ms) | **557 ms** (548 ms – 574 ms) | **590 ms** (584 ms – 615 ms) | better than both |
| `history-file` | arm64 | **193 ms** (191 ms – 241 ms) | **511 ms** (506 ms – 538 ms) | **585 ms** (575 ms – 593 ms) | better than both |
<!-- end -->

The very first page of a server that nobody ever asked for one:

<!-- table after-start -->
| First page after a start |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home`, first screen | x86-64 | **288 ms** (281 ms – 292 ms) | **1.28 s** (1.27 s – 1.31 s) | **1.30 s** (1.29 s – 1.31 s) | better than both |
| `home`, first screen | arm64 | **291 ms** (280 ms – 302 ms) | **1.26 s** (1.26 s – 1.27 s) | **1.30 s** (1.27 s – 1.30 s) | better than both |
| `home`, complete | x86-64 | **425 ms** (410 ms – 430 ms) | **8.10 s** (7.88 s – 8.12 s) | **8.38 s** (8.32 s – 8.51 s) | better than both |
| `home`, complete | arm64 | **459 ms** (451 ms – 483 ms) | **6.28 s** (6.22 s – 6.32 s) | **7.17 s** (7.12 s – 7.26 s) | better than both |
<!-- end -->

<!-- table travels -->
| What travels |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home`, first visit: requests | x86-64 | **38** | **11** | **13** | worse than both |
| `home`, first visit: requests | arm64 | **38** | **11** | **13** | worse than both |
| `home`, first visit: bytes | x86-64 | **240 KB** | **1.15 MB** (1.15 MB – 1.15 MB) | **876 KB** | better than both |
| `home`, first visit: bytes | arm64 | **240 KB** | **1.15 MB** (1.15 MB – 1.15 MB) | **876 KB** (876 KB – 876 KB) | better than both |
| `home`, again: requests | x86-64 | **3** | **2** | **1** | worse than both |
| `home`, again: requests | arm64 | **3** | **2** | **1** | worse than both |
| `home`, again: bytes | x86-64 | **1.62 KB** | **760 KB** (760 KB – 760 KB) | **577 KB** | better than both |
| `home`, again: bytes | arm64 | **1.62 KB** | **760 KB** (760 KB – 760 KB) | **577 KB** (577 KB – 577 KB) | better than both |
| `home-images`, first visit: requests | x86-64 | **62** | **33** | **37** | worse than both |
| `home-images`, first visit: requests | arm64 | **62** | **33** | **37** | worse than both |
| `home-images`, first visit: bytes | x86-64 | **4.94 MB** | **5.18 MB** | **5.09 MB** | no clear difference |
| `home-images`, first visit: bytes | arm64 | **4.94 MB** | **5.18 MB** | **5.09 MB** | no clear difference |
| `home-images`, again: requests | x86-64 | **27** | **1** | **1** | worse than both |
| `home-images`, again: requests | arm64 | **27** | **1** | **1** | worse than both |
| `home-images`, again: bytes | x86-64 | **8.83 KB** | **51.5 KB** | **55.8 KB** | better than both |
| `home-images`, again: bytes | arm64 | **8.83 KB** | **51.5 KB** | **55.8 KB** | better than both |
| `dir`, first visit: requests | x86-64 | **37** | **9** | **14** | worse than both |
| `dir`, first visit: requests | arm64 | **37** | **9** | **14** | worse than both |
| `dir`, first visit: bytes | x86-64 | **263 KB** | **2.03 MB** (2.03 MB – 2.03 MB) | **2.01 MB** (2.01 MB – 2.01 MB) | better than both |
| `dir`, first visit: bytes | arm64 | **263 KB** | **2.03 MB** | **2.01 MB** (2.01 MB – 2.01 MB) | better than both |
| `dir`, again: requests | x86-64 | **3** | **1** | **2** | worse than both |
| `dir`, again: requests | arm64 | **3** | **1** | **2** | worse than both |
| `dir`, again: bytes | x86-64 | **1.64 KB** | **1.65 MB** (1.65 MB – 1.65 MB) | **1.72 MB** (1.72 MB – 1.72 MB) | better than both |
| `dir`, again: bytes | arm64 | **1.64 KB** | **1.65 MB** (1.65 MB – 1.65 MB) | **1.72 MB** (1.72 MB – 1.72 MB) | better than both |
| `file`, first visit: requests | x86-64 | **49** | **9** | **14** | worse than both |
| `file`, first visit: requests | arm64 | **49** | **9** | **14** | worse than both |
| `file`, first visit: bytes | x86-64 | **267 KB** | **1.17 MB** | **1.21 MB** (1.21 MB – 1.21 MB) | better than both |
| `file`, first visit: bytes | arm64 | **267 KB** | **1.17 MB** | **1.21 MB** (1.21 MB – 1.21 MB) | better than both |
| `file`, again: requests | x86-64 | **4** | **1** | **2** | worse than both |
| `file`, again: requests | arm64 | **4** | **1** | **2** | worse than both |
| `file`, again: bytes | x86-64 | **1.98 KB** | **780 KB** | **911 KB** (911 KB – 911 KB) | better than both |
| `file`, again: bytes | arm64 | **1.98 KB** | **780 KB** | **911 KB** (911 KB – 911 KB) | better than both |
| `diff`, first visit: requests | x86-64 | **45** | **9** | **11** | worse than both |
| `diff`, first visit: requests | arm64 | **45** | **9** | **11** | worse than both |
| `diff`, first visit: bytes | x86-64 | **227 KB** | **553 KB** | **473 KB** | better than both |
| `diff`, first visit: bytes | arm64 | **227 KB** | **553 KB** | **473 KB** | better than both |
| `diff`, again: requests | x86-64 | **3** | **1** | **1** | worse than both |
| `diff`, again: requests | arm64 | **3** | **1** | **1** | worse than both |
| `diff`, again: bytes | x86-64 | **1.67 KB** | **169 KB** | **178 KB** | better than both |
| `diff`, again: bytes | arm64 | **1.67 KB** | **169 KB** | **178 KB** | better than both |
<!-- end -->

### Git 2.54 and Git 2.47

Blood Source uses a command of Git 2.52 and later to find the last commits of a directory. Debian 13 has Git 2.47.3, with which it has to take a slower way. The two versions were measured in turns on the same machine, with nothing kept in memory.

**This no longer shows the slower way.** Both pages had been opened before, so their last commits came from files, whichever Git had found them. The first visitor of a large directory still waits for it. In the first run, when Blood Source kept no files, that was 3 to 6 seconds for each page with Git 2.47.3. It was not measured again. Use Git 2.52 or later.

<!-- table old-git -->
| Blood Source, nothing kept in memory |  | Server time |
|---|---|---|
| `home`, Git 2.54.1 | x86-64 | **16.7 ms** (16.5 ms – 16.9 ms) |
| `home`, Git 2.54.1 | arm64 | **19.8 ms** (19.4 ms – 20.1 ms) |
| `dir`, Git 2.54.1 | x86-64 | **19.0 ms** (19.0 ms – 19.2 ms) |
| `dir`, Git 2.54.1 | arm64 | **21.2 ms** (20.5 ms – 22.3 ms) |

| Server time, nothing kept in memory |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home`, Git 2.47.3 | x86-64 | **17.0 ms** (16.5 ms – 17.2 ms) | **69.5 ms** (68.0 ms – 70.7 ms) | **71.1 ms** (70.7 ms – 72.0 ms) | better than both |
| `home`, Git 2.47.3 | arm64 | **19.7 ms** (18.8 ms – 20.3 ms) | **126 ms** (122 ms – 127 ms) | **92.6 ms** (91.3 ms – 93.8 ms) | better than both |
| `dir`, Git 2.47.3 | x86-64 | **19.1 ms** (18.8 ms – 19.1 ms) | **112 ms** (110 ms – 118 ms) | **196 ms** (194 ms – 200 ms) | better than both |
| `dir`, Git 2.47.3 | arm64 | **21.6 ms** (21.1 ms – 23.0 ms) | **193 ms** (191 ms – 196 ms) | **235 ms** (224 ms – 238 ms) | better than both |
<!-- end -->

## Many at once

16 connections for 10 seconds, each asking for one page view after the other, from a mix of 9 pages, on a warm server:

<!-- table load-mixed -->
| 16 at once |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| Page views per second | x86-64 | **605** (596 – 614) | **7.79** (7.64 – 7.94) | **7.38** (7.22 – 7.41) | better than both |
| Page views per second | arm64 | **1,362** (1,351 – 1,390) | **19.0** (18.8 – 19.0) | **16.9** (16.6 – 17.2) | better than both |
| Median | x86-64 | **10.1 ms** (9.86 ms – 10.2 ms) | **1.14 s** (1.08 s – 1.16 s) | **1.97 s** (1.89 s – 2.15 s) | better than both |
| Median | arm64 | **4.84 ms** (4.76 ms – 4.93 ms) | **389 ms** (380 ms – 415 ms) | **879 ms** (837 ms – 941 ms) | better than both |
| 95% | x86-64 | **69.8 ms** (69.0 ms – 70.6 ms) | **5.69 s** (5.69 s – 5.92 s) | **4.49 s** (4.36 s – 4.62 s) | better than both |
| 95% | arm64 | **30.9 ms** (30.3 ms – 31.1 ms) | **2.41 s** (2.34 s – 2.50 s) | **2.07 s** (1.95 s – 2.22 s) | better than both |
| 99% | x86-64 | **78.1 ms** (77.1 ms – 78.9 ms) | **6.12 s** (5.89 s – 6.47 s) | **6.40 s** (5.78 s – 7.68 s) | better than both |
| 99% | arm64 | **34.6 ms** (33.9 ms – 34.9 ms) | **2.64 s** (2.56 s – 2.82 s) | **2.59 s** (2.46 s – 2.86 s) | better than both |
| CPU for each page view | x86-64 | **3.12 ms** (3.05 ms – 3.16 ms) | **248 ms** (243 ms – 253 ms) | **260 ms** (258 ms – 269 ms) | better than both |
| CPU for each page view | arm64 | **1.20 ms** (1.18 ms – 1.21 ms) | **97.4 ms** (96.9 ms – 98.8 ms) | **109 ms** (106 ms – 109 ms) | better than both |
<!-- end -->

<!-- table load-mixed-nocache -->
| 16 at once, nothing kept in memory |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| Page views per second | x86-64 | **18.6** (18.2 – 18.9) | **7.79** (7.64 – 7.94) | **7.38** (7.22 – 7.41) | better than both |
| Page views per second | arm64 | **38.3** (38.2 – 39.7) | **19.0** (18.8 – 19.0) | **16.9** (16.6 – 17.2) | better than both |
| Median | x86-64 | **402 ms** (377 ms – 422 ms) | **1.14 s** (1.08 s – 1.16 s) | **1.97 s** (1.89 s – 2.15 s) | better than both |
| Median | arm64 | **198 ms** (189 ms – 209 ms) | **389 ms** (380 ms – 415 ms) | **879 ms** (837 ms – 941 ms) | better than both |
| 95% | x86-64 | **2.00 s** (1.94 s – 2.88 s) | **5.69 s** (5.69 s – 5.92 s) | **4.49 s** (4.36 s – 4.62 s) | better than both |
| 95% | arm64 | **1.06 s** (997 ms – 1.34 s) | **2.41 s** (2.34 s – 2.50 s) | **2.07 s** (1.95 s – 2.22 s) | better than both |
| 99% | x86-64 | **6.18 s** (6.08 s – 6.23 s) | **6.12 s** (5.89 s – 6.47 s) | **6.40 s** (5.78 s – 7.68 s) | no clear difference |
| 99% | arm64 | **3.34 s** (3.28 s – 3.52 s) | **2.64 s** (2.56 s – 2.82 s) | **2.59 s** (2.46 s – 2.86 s) | worse than both |
| CPU for each page view | x86-64 | **107 ms** (105 ms – 109 ms) | **248 ms** (243 ms – 253 ms) | **260 ms** (258 ms – 269 ms) | better than both |
| CPU for each page view | arm64 | **51.8 ms** (50.2 ms – 52.3 ms) | **97.4 ms** (96.9 ms – 98.8 ms) | **109 ms** (106 ms – 109 ms) | better than both |
<!-- end -->

Slow servers get through few views, so it matters that all were asked for the same mix. Every 20 views have it, and this is what was really asked for:

<!-- table mix -->
| Views of each page |  | All rounds | `home` | `home-small` | `file` | `history` | `diff` | `dir` | `history-file` | `blame` | `home-images` |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Planned |  |  | 20% | 20% | 20% | 10% | 10% | 5% | 5% | 5% | 5% |
| Blood Source | x86-64 | 30,289 | 20.0% | 20.0% | 20.0% | 10.0% | 10.0% | 5.0% | 5.0% | 5.0% | 5.0% |
| Forgejo | x86-64 | 445 | 20.7% | 18.9% | 21.1% | 9.0% | 10.1% | 5.6% | 5.6% | 4.5% | 4.5% |
| Gitea | x86-64 | 432 | 20.6% | 18.5% | 20.8% | 9.3% | 10.0% | 5.8% | 5.8% | 4.6% | 4.6% |
| Blood Source, nothing kept in memory | x86-64 | 1,116 | 19.9% | 20.3% | 20.1% | 9.9% | 10.2% | 4.9% | 4.9% | 4.9% | 4.9% |
| Blood Source | arm64 | 68,359 | 20.0% | 20.0% | 20.0% | 10.0% | 10.0% | 5.0% | 5.0% | 5.0% | 5.0% |
| Forgejo | arm64 | 1,009 | 20.0% | 19.8% | 20.1% | 10.3% | 9.9% | 5.0% | 5.0% | 5.0% | 5.0% |
| Gitea | arm64 | 909 | 19.9% | 20.0% | 20.2% | 10.0% | 9.9% | 5.0% | 5.0% | 5.1% | 5.0% |
| Blood Source, nothing kept in memory | arm64 | 2,159 | 20.0% | 20.1% | 20.0% | 9.9% | 10.1% | 5.0% | 5.0% | 5.0% | 5.0% |
<!-- end -->

The same with files and commits that nobody asked for before:

<!-- table load-once -->
| 16 at once, every page once |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| Page views per second | x86-64 | **107** (98.0 – 108) | **22.6** (22.4 – 23.0) | **14.0** (13.7 – 14.5) | better than both |
| Page views per second | arm64 | **118** (117 – 127) | **26.4** (26.1 – 26.5) | **16.8** (16.3 – 17.1) | better than both |
| Median | x86-64 | **136 ms** (134 ms – 150 ms) | **607 ms** (587 ms – 618 ms) | **1.07 s** (995 ms – 1.10 s) | better than both |
| Median | arm64 | **121 ms** (114 ms – 124 ms) | **510 ms** (502 ms – 524 ms) | **877 ms** (851 ms – 895 ms) | better than both |
| 95% | x86-64 | **277 ms** (268 ms – 291 ms) | **1.29 s** (1.28 s – 1.36 s) | **1.99 s** (1.88 s – 2.05 s) | better than both |
| 95% | arm64 | **241 ms** (223 ms – 243 ms) | **1.07 s** (1.03 s – 1.12 s) | **1.68 s** (1.46 s – 1.86 s) | better than both |
| 99% | x86-64 | **394 ms** (387 ms – 407 ms) | **2.03 s** (1.88 s – 2.15 s) | **2.92 s** (2.71 s – 3.12 s) | better than both |
| 99% | arm64 | **348 ms** (325 ms – 361 ms) | **1.73 s** (1.61 s – 1.80 s) | **2.30 s** (2.16 s – 2.53 s) | better than both |
| CPU for each page view | x86-64 | **18.7 ms** (18.4 ms – 20.4 ms) | **83.5 ms** (82.0 ms – 84.5 ms) | **132 ms** (127 ms – 134 ms) | better than both |
| CPU for each page view | arm64 | **16.8 ms** (15.6 ms – 17.0 ms) | **70.1 ms** (69.7 ms – 70.6 ms) | **107 ms** (105 ms – 110 ms) | better than both |
<!-- end -->

A server can refuse a request when it has too much to do. Such a page view has no time in the tables above, so refusing makes a server look faster. How many there were:

<!-- table refused -->
| Refused with 503 |  | Blood Source | Forgejo | Gitea | Blood Source, nothing kept in memory |
|---|---|---|---|---|---|
| Mixed load | x86-64 | none | none | none | none |
| Mixed load | arm64 | none | none | none | none |
| Every page once | x86-64 | none | none | none | – |
| Every page once | arm64 | none | none | none | – |

Page views for which Blood Source had to be asked once more, because its first answer was not whole. That time is in the view:

- the mixed load, x86-64, default settings: 0 of 30,289 page views
- the mixed load, x86-64, nothing kept in memory: 285 of 1,116 page views
- the mixed load, arm64, default settings: 0 of 68,359 page views
- the mixed load, arm64, nothing kept in memory: 473 of 2,159 page views
- every page once, x86-64, default settings: 0 of 5,270 page views
- every page once, arm64, default settings: 0 of 6,111 page views
<!-- end -->

<!-- table limits -->
- x86-64, `clone`, Blood Source: the client used 89% of its processors, so the server could have done more.
- x86-64, `clone`, Forgejo: the client used 89% of its processors, so the server could have done more.
- x86-64, `clone`, Gitea: the client used 89% of its processors, so the server could have done more.
- x86-64, `clone-ssh`, Blood Source: the client used 89% of its processors, so the server could have done more.
- x86-64, `clone-ssh`, Forgejo: the client used 89% of its processors, so the server could have done more.
- x86-64, `clone-ssh`, Gitea: the client used 89% of its processors, so the server could have done more.
- arm64, `clone`, Blood Source: the client used 87% of its processors, so the server could have done more.
- arm64, `clone`, Forgejo: the client used 87% of its processors, so the server could have done more.
- arm64, `clone`, Gitea: the client used 87% of its processors, so the server could have done more.
- arm64, `clone-ssh`, Blood Source: the client used 88% of its processors, so the server could have done more.
- arm64, `clone-ssh`, Forgejo: the client used 88% of its processors, so the server could have done more.
- arm64, `clone-ssh`, Gitea: the client used 88% of its processors, so the server could have done more.
<!-- end -->

## Git

The client is the same Git 2.54.1, on processors of its own, over the network of the machine itself. In the large clones the client used 87% to 89% of its processors, so their times say little about the servers. The CPU time of the server says more.

<!-- table git-time -->
| Time |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `clone` | x86-64 | **22.1 s** (22.1 s – 22.2 s) | **22.1 s** (22.1 s – 22.1 s) | **22.1 s** (22.1 s – 22.2 s) | no clear difference |
| `clone` | arm64 | **18.2 s** (18.1 s – 18.3 s) | **18.1 s** (18.1 s – 18.2 s) | **18.2 s** (18.2 s – 18.2 s) | no clear difference |
| `clone-ssh` | x86-64 | **22.4 s** (22.4 s – 22.4 s) | **22.5 s** (22.5 s – 22.5 s) | **22.5 s** (22.5 s – 22.5 s) | no clear difference |
| `clone-ssh` | arm64 | **18.5 s** (18.4 s – 18.6 s) | **18.5 s** (18.4 s – 18.6 s) | **18.5 s** (18.5 s – 18.6 s) | no clear difference |
| `shallow` | x86-64 | **1.62 s** (1.61 s – 1.62 s) | **1.61 s** (1.61 s – 1.62 s) | **1.62 s** (1.61 s – 1.62 s) | no clear difference |
| `shallow` | arm64 | **1.38 s** (1.38 s – 1.39 s) | **1.38 s** (1.38 s – 1.40 s) | **1.39 s** (1.38 s – 1.41 s) | no clear difference |
| `clone-small` | x86-64 | **21.4 ms** (21.2 ms – 21.6 ms) | **24.0 ms** (23.8 ms – 24.0 ms) | **23.5 ms** (23.2 ms – 23.5 ms) | better than Forgejo, no clear difference to Gitea |
| `clone-small` | arm64 | **28.8 ms** (27.4 ms – 29.6 ms) | **32.5 ms** (30.6 ms – 33.2 ms) | **32.0 ms** (31.0 ms – 33.2 ms) | better than both |
| `clone-small-ssh` | x86-64 | **93.0 ms** (92.4 ms – 93.9 ms) | **148 ms** (146 ms – 149 ms) | **146 ms** (142 ms – 148 ms) | better than both |
| `clone-small-ssh` | arm64 | **105 ms** (104 ms – 105 ms) | **169 ms** (169 ms – 173 ms) | **161 ms** (159 ms – 164 ms) | better than both |
| `clone-images` | x86-64 | **333 ms** (332 ms – 334 ms) | **334 ms** (333 ms – 336 ms) | **335 ms** (334 ms – 337 ms) | no clear difference |
| `clone-images` | arm64 | **417 ms** (414 ms – 419 ms) | **420 ms** (415 ms – 420 ms) | **419 ms** (418 ms – 423 ms) | no clear difference |
| 8 × `shallow` at once | x86-64 | **10.3 s** (10.3 s – 10.3 s) | **10.3 s** (10.3 s – 10.3 s) | **10.3 s** (10.3 s – 10.3 s) | no clear difference |
| 8 × `shallow` at once | arm64 | **7.54 s** (7.51 s – 7.59 s) | **7.53 s** (7.42 s – 7.56 s) | **7.50 s** (7.45 s – 7.55 s) | no clear difference |
| `push` | x86-64 | **44.2 ms** (43.9 ms – 46.9 ms) | **366 ms** (360 ms – 373 ms) | **343 ms** (332 ms – 347 ms) | better than both |
| `push` | arm64 | **37.7 ms** (37.0 ms – 38.2 ms) | **274 ms** (274 ms – 278 ms) | **246 ms** (244 ms – 250 ms) | better than both |
| `push-ssh` | x86-64 | **123 ms** (121 ms – 126 ms) | **507 ms** (504 ms – 512 ms) | **463 ms** (457 ms – 472 ms) | better than both |
| `push-ssh` | arm64 | **110 ms** (109 ms – 111 ms) | **409 ms** (400 ms – 413 ms) | **361 ms** (358 ms – 366 ms) | better than both |
| `fetch` | x86-64 | **25.4 ms** (25.1 ms – 26.1 ms) | **30.6 ms** (30.2 ms – 31.3 ms) | **30.3 ms** (29.6 ms – 30.9 ms) | better than both |
| `fetch` | arm64 | **21.3 ms** (20.2 ms – 21.5 ms) | **25.2 ms** (24.7 ms – 25.5 ms) | **24.3 ms** (23.6 ms – 24.6 ms) | better than both |
| `fetch-ssh` | x86-64 | **104 ms** (102 ms – 117 ms) | **194 ms** (190 ms – 197 ms) | **199 ms** (197 ms – 200 ms) | better than both |
| `fetch-ssh` | arm64 | **94.1 ms** (93.7 ms – 94.9 ms) | **166 ms** (162 ms – 167 ms) | **158 ms** (155 ms – 159 ms) | better than both |
| `push-first` | x86-64 | **47.3 s** (47.1 s – 47.6 s) | **48.0 s** (47.9 s – 48.4 s) | **48.0 s** (47.8 s – 48.1 s) | no clear difference |
| `push-first` | arm64 | **31.9 s** (31.6 s – 32.1 s) | **32.0 s** (31.8 s – 32.1 s) | **31.9 s** (31.7 s – 32.0 s) | no clear difference |
<!-- end -->

**How much faster a small push is depends on the disk.** Blood Source answers a push only when the disk has confirmed that it is written. On a slower disk its pushes take longer, and the ratio to the two others shrinks. This is how long one such write took on the machines of the table above:

<!-- table disk-sync -->
| Machine of the pushes | One confirmed write of 4 KB |
|---|---|
| x86-64 | 0.26 ms |
| arm64 | 0.22 ms |
| x86-64, the laptop | 4.56 ms |
<!-- end -->

CPU time and bytes of a small push come from 30 pushes in a row, which nobody fetched. In the table above pushes and fetches take turns, so the CPU time of a fetch was not separated and is not given.

<!-- table git-cpu -->
| CPU time of the server |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `clone` | x86-64 | **925 ms** (913 ms – 933 ms) | **1.00 s** (1.00 s – 1.00 s) | **998 ms** (990 ms – 1.01 s) | no clear difference |
| `clone` | arm64 | **1.21 s** (1.21 s – 1.23 s) | **1.27 s** (1.27 s – 1.29 s) | **1.27 s** (1.25 s – 1.29 s) | no clear difference |
| `clone-ssh` | x86-64 | **1.54 s** (1.54 s – 1.55 s) | **1.48 s** (1.47 s – 1.48 s) | **1.47 s** (1.46 s – 1.47 s) | no clear difference |
| `clone-ssh` | arm64 | **2.39 s** (2.36 s – 2.42 s) | **1.80 s** (1.78 s – 1.81 s) | **1.78 s** (1.76 s – 1.80 s) | worse than both |
| `shallow` | x86-64 | **2.15 s** (2.14 s – 2.15 s) | **2.15 s** (2.14 s – 2.16 s) | **2.15 s** (2.15 s – 2.15 s) | no clear difference |
| `shallow` | arm64 | **1.76 s** (1.76 s – 1.77 s) | **1.77 s** (1.76 s – 1.78 s) | **1.77 s** (1.76 s – 1.78 s) | no clear difference |
| `clone-small` | x86-64 | **5.65 ms** (5.64 ms – 5.71 ms) | **8.23 ms** (8.11 ms – 8.43 ms) | **7.92 ms** (7.79 ms – 8.00 ms) | better than both |
| `clone-small` | arm64 | **8.77 ms** (8.12 ms – 9.03 ms) | **11.7 ms** (11.0 ms – 12.5 ms) | **11.1 ms** (10.8 ms – 11.9 ms) | better than both |
| `clone-small-ssh` | x86-64 | **23.9 ms** (23.7 ms – 24.2 ms) | **95.0 ms** (93.9 ms – 95.6 ms) | **85.7 ms** (85.5 ms – 97.0 ms) | better than both |
| `clone-small-ssh` | arm64 | **35.4 ms** (34.7 ms – 35.7 ms) | **113 ms** (111 ms – 115 ms) | **102 ms** (101 ms – 105 ms) | better than both |
| `clone-images` | x86-64 | **177 ms** (177 ms – 179 ms) | **197 ms** (196 ms – 198 ms) | **196 ms** (194 ms – 197 ms) | better than both |
| `clone-images` | arm64 | **236 ms** (233 ms – 240 ms) | **248 ms** (247 ms – 255 ms) | **247 ms** (241 ms – 256 ms) | no clear difference |
| 8 × `shallow` at once | x86-64 | **19.8 s** (19.8 s – 19.8 s) | **19.8 s** (19.8 s – 19.9 s) | **19.8 s** (19.8 s – 19.9 s) | no clear difference |
| 8 × `shallow` at once | arm64 | **14.5 s** (14.4 s – 14.6 s) | **14.5 s** (14.5 s – 14.6 s) | **14.5 s** (14.5 s – 14.7 s) | no clear difference |
| `push-first` | x86-64 | **76.9 s** (76.8 s – 77.2 s) | **86.2 s** (77.2 s – 86.6 s) | **85.1 s** (84.9 s – 85.3 s) | better than both |
| `push-first` | arm64 | **41.8 s** (41.8 s – 42.1 s) | **47.9 s** (41.9 s – 48.3 s) | **47.2 s** (47.1 s – 47.4 s) | no clear difference to Forgejo, better than Gitea |
| each of 30 small pushes in a row | x86-64 | **37.0 ms** (36.4 ms – 38.6 ms) | **495 ms** (492 ms – 505 ms) | **453 ms** (443 ms – 457 ms) | better than both |
| each of 30 small pushes in a row | arm64 | **31.2 ms** (30.1 ms – 31.2 ms) | **337 ms** (333 ms – 341 ms) | **299 ms** (294 ms – 300 ms) | better than both |
<!-- end -->

<!-- table git-disk -->
| Written to disk |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `push-first` | x86-64 | **334 MB** | **330 MB** (330 MB – 330 MB) | **325 MB** | no clear difference |
| `push-first` | arm64 | **335 MB** | **331 MB** (331 MB – 331 MB) | **326 MB** | no clear difference |
| each of 30 small pushes in a row | x86-64 | **137 KB** | **26.5 KB** (22.5 KB – 26.5 KB) | **29.8 KB** | worse than both |
| each of 30 small pushes in a row | arm64 | **137 KB** | **26.5 KB** (22.5 KB – 26.6 KB) | **29.8 KB** | worse than both |
<!-- end -->

<!-- table git-memory -->
| Allocated memory, highest |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `push-first` | x86-64 | **162 MB** (156 MB – 163 MB) | **257 MB** (257 MB – 261 MB) | **249 MB** (246 MB – 255 MB) | better than both |
| `push-first` | arm64 | **162 MB** (158 MB – 162 MB) | **264 MB** (255 MB – 271 MB) | **249 MB** (248 MB – 254 MB) | better than both |
| 8 × `shallow` at once | x86-64 | **477 MB** (475 MB – 493 MB) | **571 MB** (567 MB – 574 MB) | **569 MB** (558 MB – 578 MB) | better than both |
| 8 × `shallow` at once | arm64 | **458 MB** (449 MB – 464 MB) | **546 MB** (541 MB – 565 MB) | **546 MB** (534 MB – 560 MB) | better than both |
<!-- end -->

### With `core.fsync=all` and `core.fsyncMethod=fsync`

Blood Source sets both for Git. Forgejo and Gitea leave this to Git's default, which syncs packs, but neither loose objects nor refs. Here both settings were made for them too. That makes Git the same for all three. It does not say that the programs sync the same: what each does with its database and its other files was not looked at.

<!-- table durable -->
| With `core.fsync=all`, `core.fsyncMethod=fsync` |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `push`: time | x86-64 | **44.2 ms** (43.9 ms – 46.9 ms) | **373 ms** (359 ms – 385 ms) | **337 ms** (334 ms – 347 ms) | better than both |
| `push`: time | arm64 | **37.7 ms** (37.0 ms – 38.2 ms) | **281 ms** (279 ms – 284 ms) | **249 ms** (248 ms – 254 ms) | better than both |
| `push-ssh`: time | x86-64 | **123 ms** (121 ms – 126 ms) | **512 ms** (510 ms – 527 ms) | **464 ms** (462 ms – 469 ms) | better than both |
| `push-ssh`: time | arm64 | **110 ms** (109 ms – 111 ms) | **411 ms** (408 ms – 420 ms) | **371 ms** (365 ms – 374 ms) | better than both |
| each of 30 small pushes in a row: CPU, until settled | x86-64 | **37.0 ms** (36.4 ms – 38.6 ms) | **499 ms** (494 ms – 508 ms) | **452 ms** (447 ms – 455 ms) | better than both |
| each of 30 small pushes in a row: CPU, until settled | arm64 | **31.2 ms** (30.1 ms – 31.2 ms) | **341 ms** (338 ms – 341 ms) | **299 ms** (298 ms – 303 ms) | better than both |
| each of 30 small pushes in a row: written | x86-64 | **137 KB** | **26.5 KB** (26.5 KB – 26.6 KB) | **29.8 KB** | worse than both |
| each of 30 small pushes in a row: written | arm64 | **137 KB** | **26.6 KB** (26.6 KB – 28.4 KB) | **29.8 KB** | worse than both |
<!-- end -->

### On another disk

How long a small push takes depends on the disk, for Blood Source more than for the others: it waits until everything is written. So the same pushes are also measured on a laptop with an Intel Core i7-10750H, whose SSD needs 4.6 ms for a confirmed write of 4 KB, some 18 times as long as the disk of the x86-64 machine above:

<!-- table push-by-hand -->
| On the laptop | Blood Source | Forgejo | Forgejo, `core.fsync=all` | Gitea | Gitea, `core.fsync=all` |
|---|---|---|---|---|---|
| `push`: time | **92.2 ms** (90.7 ms – 93.3 ms) | **411 ms** (405 ms – 421 ms) | **449 ms** (447 ms – 462 ms) | **373 ms** (371 ms – 375 ms) | **399 ms** (397 ms – 403 ms) |
| each of 30 small pushes in a row: time | **95.3 ms** (92.5 ms – 97.4 ms) | **408 ms** (404 ms – 421 ms) | **452 ms** (447 ms – 459 ms) | **373 ms** (371 ms – 374 ms) | **398 ms** (394 ms – 399 ms) |
<!-- end -->

**The advantage is about half as large there.** A push to Blood Source takes 92 ms, against 411 ms with Forgejo and 373 ms with Gitea: some 4 times as fast, not 8 times. The laptop also has another processor, so not all of that comes from the disk. On a disk that is slower still, less is left.

**Beside the hooks, Blood Source is clearly slower there.** With the hooks taken away, as explained in the next section, each of 30 pushes in a row takes 58 ms with Forgejo and 41 ms with Gitea, against 95 ms with Blood Source. Without them the two others wait less for the disk than Blood Source, and the disk is what costs time here.

### Why a small push costs what it costs

This is an explanation, **not a setting that anybody should use**. For each push, Git runs hooks that the server has put there. Those of Forgejo and Gitea are small scripts that start a shell, and that starts the whole program again: once each before a push, for each branch, and after it. Blood Source has a hook too, which starts its own much smaller program. Here the hooks of Forgejo and Gitea were taken away. They then no longer check whether a branch is protected, and do not notice that something was pushed.

<!-- table hooks -->
| Each of 30 small pushes in a row |  | Blood Source | Forgejo | Forgejo, its hooks taken away | Gitea | Gitea, its hooks taken away |
|---|---|---|---|---|---|---|
| Time | x86-64 | **47.4 ms** (47.0 ms – 50.1 ms) | **368 ms** (359 ms – 383 ms) | **43.9 ms** (43.5 ms – 44.3 ms) | **338 ms** (332 ms – 341 ms) | **36.4 ms** (35.0 ms – 36.8 ms) |
| Time | arm64 | **40.3 ms** (38.8 ms – 40.8 ms) | **282 ms** (279 ms – 285 ms) | **36.6 ms** (35.6 ms – 37.4 ms) | **248 ms** (242 ms – 249 ms) | **29.9 ms** (29.8 ms – 31.3 ms) |
| CPU time of the server, until settled | x86-64 | **37.0 ms** (36.4 ms – 38.6 ms) | **495 ms** (492 ms – 505 ms) | **29.7 ms** (29.2 ms – 30.2 ms) | **453 ms** (443 ms – 457 ms) | **21.7 ms** (20.8 ms – 23.9 ms) |
| CPU time of the server, until settled | arm64 | **31.2 ms** (30.1 ms – 31.2 ms) | **337 ms** (333 ms – 341 ms) | **23.2 ms** (22.6 ms – 23.7 ms) | **299 ms** (294 ms – 300 ms) | **17.1 ms** (16.3 ms – 18.0 ms) |
| The program says its version | x86-64 | **1.31 ms** (1.31 ms – 1.34 ms) | **90.6 ms** (88.9 ms – 90.8 ms) |  | **78.1 ms** (77.7 ms – 79.0 ms) |  |
| The program says its version | arm64 | **1.05 ms** (1.02 ms – 1.09 ms) | **66.0 ms** (65.3 ms – 67.3 ms) |  | **57.3 ms** (57.2 ms – 59.0 ms) |  |
<!-- end -->

**The hooks explain essentially the whole difference.** Without them, a push takes <!--n git/push-row/ms forgejo-nohooks-->44 / 37 ms<!--/--> with Forgejo and <!--n git/push-row/ms gitea-nohooks-->36 / 30 ms<!--/--> with Gitea. Blood Source, with its hook, takes <!--n git/push-row/ms blood-source-->47 / 40 ms<!--/-->: slower than Gitea then, and than Forgejo on arm64. On x86-64 the difference to Forgejo is too small to count. On the laptop with the slower disk Blood Source is clearly [slower than both](#on-another-disk). It also uses more CPU time than both. What costs so much is mostly to start a large program several times: to say its version, it needs <!--n program/version_ms forgejo-->91 / 66 ms<!--/--> and <!--n program/version_ms gitea-->78 / 57 ms<!--/-->, ours <!--n program/version_ms blood-source-->1.3 / 1.0 ms<!--/-->.

Not everything that is left is comparable either. After a push Forgejo and Gitea have more to do than Blood Source: CI, mirrors, the activity of people. All three have protected branches, issues that a commit can close, and webhooks. No repository here has a protected branch or a webhook: Blood Source looks whether there is a rule and notes the event, and nothing is sent.

### What comes later

Blood Source puts the packs of a repository in order by itself after the first push and after every 50. That work is **not in the tables above**, and with it the lower CPU time of `push-first` is gone: <!--n later/push-first-later/cpu_ms blood-source-->89 / 56 s<!--/--> are more than what Forgejo and Gitea used there. Forgejo and Gitea have a timed task for it, which is off by default. Seen once, not five times:

<!-- table later -->
| Blood Source |  | CPU until settled | CPU 90 s later | Written until settled | Written 90 s later |
|---|---|---|---|---|---|
| First push of `git` | x86-64 | 76.9 s | 89.2 s | 334 MB | 355 MB |
| First push of `git` | arm64 | 41.7 s | 55.9 s | 335 MB | 357 MB |
| Each of 50 small pushes | x86-64 | 30.0 ms | 31.4 ms | 137 KB | 139 KB |
| Each of 50 small pushes | arm64 | 34.0 ms | 35.2 ms | 137 KB | 139 KB |
<!-- end -->

## Work for agents

Each program in the best way that its documentation or API description shows. Tokens are counted with `tiktoken` 0.14.0, `o200k_base`. Other models count differently. Gitea also has an official [MCP server](https://gitea.com/gitea/gitea-mcp), a program of its own, and accounts for bots. Neither is measured here.

<!-- table agents-requests -->
| Requests |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `find-and-read` | x86-64 | **2** | **4** | **4** | better than both |
| `find-and-read` | arm64 | **2** | **4** | **4** | better than both |
| `find-and-read-git` | x86-64 | **5** | **5** | **5** | no clear difference |
| `find-and-read-git` | arm64 | **5** | **5** | **5** | no clear difference |
| `branch-and-diff` | x86-64 | **10** | **8** | **8** | worse than both |
| `branch-and-diff` | arm64 | **10** | **8** | **8** | worse than both |
| `file-history` | x86-64 | **1** | **1** | **1** | no clear difference |
| `file-history` | arm64 | **1** | **1** | **1** | no clear difference |
| `private-token` | x86-64 | **3** | **3** | **3** | no clear difference |
| `private-token` | arm64 | **3** | **3** | **3** | no clear difference |
| `errors` | x86-64 | **4** | **4** | **4** | no clear difference |
| `errors` | arm64 | **4** | **4** | **4** | no clear difference |
| `merge-request` | x86-64 | **4** | **4** | **4** | no clear difference |
| `merge-request` | arm64 | **4** | **4** | **4** | no clear difference |
| `command-line-create` | x86-64 | **8** | **8** | **7** | no clear difference to Forgejo, worse than Gitea |
| `command-line-create` | arm64 | **8** | **8** | **7** | no clear difference to Forgejo, worse than Gitea |
| `command-line-history` | x86-64 | no command | no command | **1** | – |
| `command-line-history` | arm64 | no command | no command | **1** | – |
| `command-line-merge-request` | x86-64 | **33** | **33** | **11** | no clear difference to Forgejo, worse than Gitea |
| `command-line-merge-request` | arm64 | **33** | **33** | **11** | no clear difference to Forgejo, worse than Gitea |
<!-- end -->

<!-- table agents-bytes -->
| Bytes |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `find-and-read` | x86-64 | **1.29 MB** | **695 KB** | **696 KB** | worse than both |
| `find-and-read` | arm64 | **1.29 MB** | **695 KB** | **696 KB** | worse than both |
| `find-and-read-git` | x86-64 | **182 KB** | **182 KB** | **182 KB** | no clear difference |
| `find-and-read-git` | arm64 | **182 KB** | **182 KB** | **182 KB** | no clear difference |
| `branch-and-diff` | x86-64 | **12.4 KB** | **5.60 KB** | **6.21 KB** | worse than both |
| `branch-and-diff` | arm64 | **12.4 KB** | **5.60 KB** | **6.23 KB** | worse than both |
| `file-history` | x86-64 | **19.0 KB** | **19.3 KB** | **93.8 KB** | no clear difference to Forgejo, better than Gitea |
| `file-history` | arm64 | **19.0 KB** | **19.3 KB** | **93.8 KB** | no clear difference to Forgejo, better than Gitea |
| `private-token` | x86-64 | **1.42 KB** | **1.23 KB** | **3.62 KB** | worse than Forgejo, better than Gitea |
| `private-token` | arm64 | **1.42 KB** | **1.23 KB** | **3.62 KB** | worse than Forgejo, better than Gitea |
| `errors` | x86-64 | **1.96 KB** | **1.69 KB** | **1.40 KB** | worse than both |
| `errors` | arm64 | **1.96 KB** | **1.69 KB** | **1.40 KB** | worse than both |
| `merge-request` | x86-64 | **9.46 KB** | **8.56 KB** | **8.57 KB** | worse than both |
| `merge-request` | arm64 | **9.46 KB** | **8.56 KB** | **8.57 KB** | worse than both |
| `command-line-create` | x86-64 | **6.99 KB** | **5.61 KB** | **5.45 KB** | worse than both |
| `command-line-create` | arm64 | **6.99 KB** | **5.49 KB** | **5.45 KB** | worse than both |
| `command-line-history` | x86-64 | no command | no command | **93.8 KB** | – |
| `command-line-history` | arm64 | no command | no command | **93.7 KB** | – |
| `command-line-merge-request` | x86-64 | **45.6 KB** | **40.4 KB** | **40.3 KB** | worse than both |
| `command-line-merge-request` | arm64 | **45.6 KB** | **40.4 KB** | **40.3 KB** | worse than both |
<!-- end -->

<!-- table agents-tokens -->
| Tokens |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `find-and-read` | x86-64 | **539,879** | **298,306** | **298,315** | worse than both |
| `find-and-read` | arm64 | **539,879** | **298,306** | **298,315** | worse than both |
| `find-and-read-git` | x86-64 | **520** | **520** | **520** | no clear difference |
| `find-and-read-git` | arm64 | **520** | **520** | **520** | no clear difference |
| `branch-and-diff` | x86-64 | **2,568** | **861** | **854** | worse than both |
| `branch-and-diff` | arm64 | **2,582** | **861** | **854** | worse than both |
| `file-history` | x86-64 | **6,869** | **6,916** | **34,815** | no clear difference to Forgejo, better than Gitea |
| `file-history` | arm64 | **6,869** | **6,916** | **34,815** | no clear difference to Forgejo, better than Gitea |
| `private-token` | x86-64 | **105** | **74** | **789** | worse than Forgejo, better than Gitea |
| `private-token` | arm64 | **105** | **74** | **789** | worse than Forgejo, better than Gitea |
| `errors` | x86-64 | **197** | **190** | **140** | no clear difference to Forgejo, worse than Gitea |
| `errors` | arm64 | **197** | **190** | **140** | no clear difference to Forgejo, worse than Gitea |
| `merge-request` | x86-64 | **2,547** | **2,495** | **2,514** | no clear difference |
| `merge-request` | arm64 | **2,553** | **2,483** | **2,520** | no clear difference |
| `command-line-create` | x86-64 | **143** | **189** | **185** | better than both |
| `command-line-create` | arm64 | **143** | **143** | **185** | no clear difference to Forgejo, better than Gitea |
| `command-line-history` | x86-64 | no command | no command | **398** | – |
| `command-line-history` | arm64 | no command | no command | **398** | – |
| `command-line-merge-request` | x86-64 | **212** | **140** | **173** | worse than both |
| `command-line-merge-request` | arm64 | **212** | **140** | **173** | worse than both |
<!-- end -->

<!-- table agents-time -->
| Time |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `find-and-read` | x86-64 | **38.9 ms** (38.5 ms – 43.9 ms) | **122 ms** (119 ms – 124 ms) | **98.4 ms** (92.3 ms – 127 ms) | better than both |
| `find-and-read` | arm64 | **38.1 ms** (36.8 ms – 39.0 ms) | **120 ms** (113 ms – 139 ms) | **99.6 ms** (99.5 ms – 123 ms) | better than both |
| `find-and-read-git` | x86-64 | too noisy | too noisy | **126 ms** (118 ms – 173 ms) | – |
| `find-and-read-git` | arm64 | too noisy | too noisy | too noisy | – |
| `branch-and-diff` | x86-64 | **216 ms** (209 ms – 234 ms) | **772 ms** (761 ms – 795 ms) | **669 ms** (654 ms – 672 ms) | better than both |
| `branch-and-diff` | arm64 | **227 ms** (219 ms – 241 ms) | **764 ms** (715 ms – 1.97 s) | **668 ms** (667 ms – 935 ms) | better than both |
| `file-history` | x86-64 | **99.4 ms** (95.4 ms – 103 ms) | **339 ms** (335 ms – 343 ms) | **392 ms** (391 ms – 395 ms) | better than both |
| `file-history` | arm64 | **90.0 ms** (87.8 ms – 93.5 ms) | **339 ms** (335 ms – 341 ms) | **391 ms** (386 ms – 408 ms) | better than both |
| `private-token` | x86-64 | **7.74 ms** (7.62 ms – 9.84 ms) | **23.9 ms** (22.6 ms – 27.5 ms) | **15.9 ms** (14.4 ms – 16.9 ms) | better than both |
| `private-token` | arm64 | **9.03 ms** (8.62 ms – 9.18 ms) | **22.3 ms** (21.4 ms – 27.5 ms) | **16.8 ms** (16.6 ms – 22.2 ms) | better than both |
| `errors` | x86-64 | **9.54 ms** (9.37 ms – 12.1 ms) | **27.0 ms** (23.5 ms – 30.1 ms) | **13.2 ms** (13.0 ms – 13.9 ms) | better than both |
| `errors` | arm64 | **10.1 ms** (10.0 ms – 10.2 ms) | **23.5 ms** (23.0 ms – 25.0 ms) | **16.1 ms** (13.9 ms – 24.7 ms) | better than both |
| `merge-request` | x86-64 | **53.3 ms** (52.0 ms – 59.0 ms) | **606 ms** (582 ms – 630 ms) | **447 ms** (440 ms – 453 ms) | better than both |
| `merge-request` | arm64 | **55.2 ms** (52.6 ms – 58.4 ms) | **593 ms** (579 ms – 640 ms) | **446 ms** (439 ms – 463 ms) | better than both |
| `command-line-create` | x86-64 | **238 ms** (193 ms – 253 ms) | **758 ms** (726 ms – 766 ms) | **727 ms** (714 ms – 759 ms) | better than both |
| `command-line-create` | arm64 | **248 ms** (247 ms – 293 ms) | **764 ms** (734 ms – 772 ms) | **735 ms** (717 ms – 750 ms) | better than both |
| `command-line-history` | x86-64 | no command | no command | **472 ms** (469 ms – 522 ms) | – |
| `command-line-history` | arm64 | no command | no command | **469 ms** (465 ms – 860 ms) | – |
| `command-line-merge-request` | x86-64 | **312 ms** (306 ms – 352 ms) | **1.16 s** (1.15 s – 1.18 s) | **718 ms** (679 ms – 734 ms) | better than both |
| `command-line-merge-request` | arm64 | **283 ms** (265 ms – 312 ms) | **1.16 s** (1.14 s – 1.19 s) | **736 ms** (713 ms – 861 ms) | better than both |
<!-- end -->

A token that may only read, and if possible only one repository. Status of the answers:

<!-- table private-token -->
|  | Blood Source | Forgejo | Gitea |
|---|---|---|---|
| reads a file | 200 | 200 | 200 |
| changes a file | 403 | 403 | 403 |
| sees another private repository | 404 | 404 | 200 |
<!-- end -->

What the servers say when something is wrong:

<!-- table errors -->
|  | Blood Source | Forgejo | Gitea |
|---|---|---|---|
| a file that does not exist | 404 `{"message":"This does not exist, or you may not see it.","url":"https://github.com/JeffreyVdb/blood-source/blob/main/docs/COMPATIBILITY.md","code":"not-found","values":{}}` | 404 `{"message":"GetContentsOrList","url":"http://127.0.0.1:3400/api/swagger","errors":["object does not exist [id: , rel_path: no-such-file.c]"]}` | 404 `{"message":"object does not exist [id: , rel_path: no-such-file.c]","url":"http://127.0.0.1:3400/api/swagger"}` |
| a branch that does not exist | 404 `{"message":"This does not exist, or you may not see it.","url":"https://github.com/JeffreyVdb/blood-source/blob/main/docs/COMPATIBILITY.md","code":"not-found","values":{}}` | 404 `null` | 404 `{"message":"object does not exist [id: no-such-branch, rel_path: ]","url":"http://127.0.0.1:3400/api/swagger"}` |
| a wrong token | 401 `{"message":"The token, name or password is wrong, or it is no longer valid.","url":"https://github.com/JeffreyVdb/blood-source/blob/main/docs/COMPATIBILITY.md","code":"bad-credentials","values":{}}` | 401 `{"message":"token is malformed: token contains an invalid number of segments\naccess token does not exist [sha: 0000000000000000000000000000000000000000]\ntoken is malformed: token contains an invalid number of segments\ntask with token \"0000000000000000000000000000000000000000\": resource does not exist\nauthorized integration: parse JWT error: token is malformed: token contains an invalid number of segments","url":"http://127.0.0.1:3400/api/swagger"}` | 401 `{"message":"invalid username, password or token","url":"http://127.0.0.1:3400/api/swagger"}` |
| a name that is taken | 409 `{"message":"There is already a repository of this name. Choose another one.","url":"https://github.com/JeffreyVdb/blood-source/blob/main/docs/COMPATIBILITY.md","code":"name-taken","values":{"by":"repository"}}` | 409 `{"message":"The repository with the same name already exists.","url":"http://127.0.0.1:3400/api/swagger"}` | 409 `{"message":"repository already exists [owner: ada, repo: NAME]","url":"http://127.0.0.1:3400/api/swagger"}` |
<!-- end -->

## CPU cycles and instructions

GitHub's machines do not allow this. It is done on a laptop with an Intel Core i7-10750H that has nothing else to do, so its numbers stand in no row with those of the other tables.

**These numbers make Blood Source look better than its CPU time does.** Only what programs do themselves is counted, not what the kernel does for them, such as starting a Git, reading files and sending the answer. Where the program itself does little, as in ours, the kernel is most of the work. An example is `home-small` with nothing kept in memory: 8.4 against 20.1 million cycles with Gitea, but 9.5 against 11.5 ms of CPU time on the same laptop. For each of 30 small pushes in a row it is 28 against 955 million cycles, but 35 against 488 ms. So use the CPU time to compare the programs, and the cycles to see what they do themselves.

Clones of git/git cost all three the same, because Git does that work. With nothing kept in memory, `home-images` costs Blood Source more cycles than Gitea and about as many as Forgejo, but more CPU time than both: 50 ms, against 27 and 16 ms.

<!-- table cycles -->
Intel(R) Core(TM) i7-10750H CPU @ 2.60GHz, 7.3.6, commit `3e498a0d2`, 2026-12-27, 5 rounds:

| Cycles |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home` | x86-64 | **9.69 M** (9.58 M – 9.79 M) | **318 M** (317 M – 325 M) | **476 M** (472 M – 481 M) | better than both |
| `home-small` | x86-64 | **0.98 M** (0.92 M – 0.99 M) | **44.4 M** (35.1 M – 44.9 M) | **20.1 M** (20.0 M – 20.4 M) | better than both |
| `home-images` | x86-64 | **1.83 M** (1.81 M – 1.94 M) | **37.5 M** (37.2 M – 46.1 M) | **31.1 M** (22.5 M – 32.9 M) | better than both |
| `dir` | x86-64 | **14.0 M** (13.8 M – 14.1 M) | **576 M** (569 M – 583 M) | **1,181 M** (1,166 M – 1,187 M) | better than both |
| `dir-many` | x86-64 | **21.7 M** (21.6 M – 24.5 M) | **2,093 M** (2,085 M – 2,121 M) | **1,566 M** (1,559 M – 1,569 M) | better than both |
| `file` | x86-64 | **2.50 M** (2.50 M – 2.53 M) | **609 M** (596 M – 615 M) | **960 M** (959 M – 965 M) | better than both |
| `history` | x86-64 | **3.17 M** (3.16 M – 3.23 M) | **146 M** (139 M – 149 M) | **97.3 M** (96.3 M – 98.3 M) | better than both |
| `history-file` | x86-64 | **3.00 M** (2.93 M – 3.11 M) | **1,340 M** (1,335 M – 1,344 M) | **1,305 M** (1,303 M – 1,306 M) | better than both |
| `diff` | x86-64 | **1.91 M** (1.88 M – 1.94 M) | **165 M** (160 M – 175 M) | **176 M** (175 M – 179 M) | better than both |
| `blame` | x86-64 | **8.25 M** (8.08 M – 8.36 M) | **2,660 M** (2,657 M – 2,667 M) | **2,727 M** (2,721 M – 2,732 M) | better than both |
| `file-once` | x86-64 | **24.8 M** (24.8 M – 24.9 M) | **231 M** (226 M – 232 M) | **580 M** (575 M – 583 M) | better than both |
| `diff-once` | x86-64 | **28.8 M** (28.8 M – 28.8 M) | **161 M** (159 M – 167 M) | **269 M** (268 M – 269 M) | better than both |
| `clone` | x86-64 | **3,964 M** (3,917 M – 3,996 M) | **4,275 M** (4,257 M – 4,279 M) | **4,255 M** (4,244 M – 4,259 M) | no clear difference |
| `shallow` | x86-64 | **8,895 M** (8,850 M – 8,932 M) | **8,873 M** (8,820 M – 8,953 M) | **8,895 M** (8,869 M – 8,921 M) | no clear difference |
| `clone-small` | x86-64 | **8.02 M** (8.01 M – 8.05 M) | **16.3 M** (16.2 M – 16.5 M) | **15.5 M** (15.4 M – 15.6 M) | better than both |
| each of 30 small pushes in a row, until settled | x86-64 | **27.8 M** (27.6 M – 28.3 M) | **1,071 M** (1,068 M – 1,078 M) | **955 M** (950 M – 959 M) | better than both |
<!-- end -->

With a Blood Source that keeps no answers in memory:

<!-- table cycles-nocache -->
Intel(R) Core(TM) i7-10750H CPU @ 2.60GHz, 7.3.6, commit `3e498a0d2`, 2026-12-27, 5 rounds:

| Cycles, nothing kept in memory |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home` | x86-64 | **62.2 M** (62.0 M – 62.2 M) | **318 M** (317 M – 325 M) | **476 M** (472 M – 481 M) | better than both |
| `home-small` | x86-64 | **8.37 M** (8.33 M – 8.46 M) | **44.4 M** (35.1 M – 44.9 M) | **20.1 M** (20.0 M – 20.4 M) | better than both |
| `home-images` | x86-64 | **45.1 M** (45.0 M – 45.3 M) | **37.5 M** (37.2 M – 46.1 M) | **31.1 M** (22.5 M – 32.9 M) | no clear difference to Forgejo, worse than Gitea |
| `dir` | x86-64 | **76.9 M** (76.8 M – 77.0 M) | **576 M** (569 M – 583 M) | **1,181 M** (1,166 M – 1,187 M) | better than both |
| `dir-many` | x86-64 | **87.0 M** (86.7 M – 87.1 M) | **2,093 M** (2,085 M – 2,121 M) | **1,566 M** (1,559 M – 1,569 M) | better than both |
| `file` | x86-64 | **36.7 M** (36.6 M – 36.8 M) | **609 M** (596 M – 615 M) | **960 M** (959 M – 965 M) | better than both |
| `history` | x86-64 | **68.5 M** (68.4 M – 69.4 M) | **146 M** (139 M – 149 M) | **97.3 M** (96.3 M – 98.3 M) | better than both |
| `history-file` | x86-64 | **193 M** (193 M – 194 M) | **1,340 M** (1,335 M – 1,344 M) | **1,305 M** (1,303 M – 1,306 M) | better than both |
| `diff` | x86-64 | **18.7 M** (18.7 M – 18.8 M) | **165 M** (160 M – 175 M) | **176 M** (175 M – 179 M) | better than both |
| `blame` | x86-64 | **583 M** (583 M – 586 M) | **2,660 M** (2,657 M – 2,667 M) | **2,727 M** (2,721 M – 2,732 M) | better than both |
<!-- end -->

Does this fit the rest? The CPU time of the same page views on both machines. If only the speed of the processor mattered, the last column would be the same everywhere. It goes from 1.04 to 2.26, for all three programs, and most often lies between 1.3 and 1.8. So a ratio between two programs on one machine can be quite different on another:

<!-- table cycles-check -->
| CPU time for a page view |  | Laptop | GitHub, x86-64 | Laptop / GitHub |
|---|---|---|---|---|
| `home` | Blood Source | 4.29 ms | 2.55 ms | 1.68 |
| `home` | Forgejo | 175 ms | 122 ms | 1.43 |
| `home` | Gitea | 205 ms | 118 ms | 1.74 |
| `home` | Blood Source, nothing kept in memory | 35.1 ms | 23.9 ms | 1.47 |
| `home-small` | Blood Source | 0.63 ms | 0.46 ms | 1.38 |
| `home-small` | Forgejo | 29.6 ms | 24.2 ms | 1.22 |
| `home-small` | Gitea | 11.5 ms | 11.1 ms | 1.04 |
| `home-small` | Blood Source, nothing kept in memory | 9.53 ms | 9.11 ms | 1.05 |
| `home-images` | Blood Source | 1.09 ms | 0.64 ms | 1.71 |
| `home-images` | Forgejo | 26.7 ms | 22.7 ms | 1.17 |
| `home-images` | Gitea | 16.0 ms | 12.0 ms | 1.33 |
| `home-images` | Blood Source, nothing kept in memory | 50.0 ms | 47.0 ms | 1.06 |
| `dir` | Blood Source | 6.14 ms | 3.38 ms | 1.82 |
| `dir` | Forgejo | 280 ms | 180 ms | 1.56 |
| `dir` | Gitea | 490 ms | 294 ms | 1.67 |
| `dir` | Blood Source, nothing kept in memory | 39.4 ms | 25.2 ms | 1.57 |
| `dir-many` | Blood Source | 9.34 ms | 5.19 ms | 1.80 |
| `dir-many` | Forgejo | 1.07 s | 687 ms | 1.56 |
| `dir-many` | Gitea | 633 ms | 347 ms | 1.82 |
| `dir-many` | Blood Source, nothing kept in memory | 43.9 ms | 27.2 ms | 1.62 |
| `file` | Blood Source | 1.23 ms | 0.63 ms | 1.95 |
| `file` | Forgejo | 252 ms | 148 ms | 1.71 |
| `file` | Gitea | 385 ms | 211 ms | 1.83 |
| `file` | Blood Source, nothing kept in memory | 24.4 ms | 18.6 ms | 1.31 |
| `history` | Blood Source | 1.50 ms | 0.88 ms | 1.69 |
| `history` | Forgejo | 83.4 ms | 62.3 ms | 1.34 |
| `history` | Gitea | 46.8 ms | 30.4 ms | 1.54 |
| `history` | Blood Source, nothing kept in memory | 34.5 ms | 24.7 ms | 1.40 |
| `history-file` | Blood Source | 1.45 ms | 0.87 ms | 1.67 |
| `history-file` | Forgejo | 609 ms | 410 ms | 1.48 |
| `history-file` | Gitea | 577 ms | 394 ms | 1.46 |
| `history-file` | Blood Source, nothing kept in memory | 102 ms | 73.6 ms | 1.39 |
| `diff` | Blood Source | 0.97 ms | 0.63 ms | 1.54 |
| `diff` | Forgejo | 82.9 ms | 56.6 ms | 1.46 |
| `diff` | Gitea | 80.1 ms | 48.5 ms | 1.65 |
| `diff` | Blood Source, nothing kept in memory | 16.1 ms | 13.9 ms | 1.15 |
| `blame` | Blood Source | 3.62 ms | 1.60 ms | 2.26 |
| `blame` | Forgejo | 1.12 s | 650 ms | 1.72 |
| `blame` | Gitea | 1.15 s | 674 ms | 1.70 |
| `blame` | Blood Source, nothing kept in memory | 292 ms | 244 ms | 1.20 |
| `file-once` | Blood Source | 16.4 ms | 11.8 ms | 1.39 |
| `file-once` | Forgejo | 114 ms | 70.3 ms | 1.62 |
| `file-once` | Gitea | 248 ms | 152 ms | 1.63 |
| `diff-once` | Blood Source | 20.6 ms | 19.2 ms | 1.07 |
| `diff-once` | Forgejo | 81.3 ms | 58.8 ms | 1.38 |
| `diff-once` | Gitea | 116 ms | 57.7 ms | 2.02 |
<!-- end -->

<!-- table instructions -->
Intel(R) Core(TM) i7-10750H CPU @ 2.60GHz, 7.3.6, commit `3e498a0d2`, 2026-12-27, 5 rounds:

| Instructions |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home` | x86-64 | **24.5 M** (24.5 M – 24.5 M) | **475 M** (474 M – 486 M) | **722 M** (719 M – 724 M) | better than both |
| `home-small` | x86-64 | **1.33 M** (1.32 M – 1.33 M) | **51.5 M** (38.8 M – 52.4 M) | **25.7 M** (25.6 M – 25.7 M) | better than both |
| `home-images` | x86-64 | **3.11 M** (3.10 M – 3.11 M) | too noisy | **43.1 M** (28.0 M – 43.8 M) | better than Gitea |
| `dir` | x86-64 | **36.5 M** (36.5 M – 36.5 M) | **1,012 M** (1,006 M – 1,018 M) | **1,847 M** (1,830 M – 1,849 M) | better than both |
| `dir-many` | x86-64 | **65.0 M** (65.0 M – 65.0 M) | **3,586 M** (3,583 M – 3,596 M) | **2,560 M** (2,558 M – 2,564 M) | better than both |
| `file` | x86-64 | **5.65 M** (5.65 M – 5.66 M) | **1,200 M** (1,189 M – 1,211 M) | **1,636 M** (1,635 M – 1,638 M) | better than both |
| `history` | x86-64 | **6.23 M** (6.23 M – 6.25 M) | **235 M** (223 M – 237 M) | **196 M** (196 M – 196 M) | better than both |
| `history-file` | x86-64 | **5.72 M** (5.71 M – 5.74 M) | **2,171 M** (2,159 M – 2,172 M) | **2,160 M** (2,159 M – 2,160 M) | better than both |
| `diff` | x86-64 | **3.04 M** (3.04 M – 3.05 M) | **265 M** (263 M – 278 M) | **285 M** (275 M – 286 M) | better than both |
| `blame` | x86-64 | **22.4 M** (22.4 M – 22.5 M) | **5,135 M** (5,126 M – 5,141 M) | **4,823 M** (4,814 M – 4,830 M) | better than both |
| `file-once` | x86-64 | **36.7 M** (36.7 M – 36.7 M) | **491 M** (485 M – 491 M) | **961 M** (956 M – 966 M) | better than both |
| `diff-once` | x86-64 | **41.1 M** (41.1 M – 41.1 M) | **313 M** (313 M – 319 M) | **465 M** (462 M – 466 M) | better than both |
| `clone` | x86-64 | **10,400 M** (10,399 M – 10,402 M) | **10,463 M** (10,460 M – 10,465 M) | **10,459 M** (10,458 M – 10,460 M) | no clear difference |
| `shallow` | x86-64 | **10,243 M** (10,238 M – 10,245 M) | **10,253 M** (10,232 M – 10,255 M) | **10,248 M** (10,238 M – 10,250 M) | no clear difference |
| `clone-small` | x86-64 | **10.2 M** (10.2 M – 10.2 M) | **18.5 M** (18.2 M – 18.6 M) | **17.2 M** (17.1 M – 17.2 M) | better than both |
| each of 30 small pushes in a row, until settled | x86-64 | **21.8 M** (21.8 M – 21.8 M) | **1,783 M** (1,781 M – 1,791 M) | **1,475 M** (1,469 M – 1,478 M) | better than both |
<!-- end -->

## Machines, versions and settings

<!-- table machines -->
| Parts | Processor | Processors, memory | Linux | Begun | Run | Commit | Visits that did not count |
|---|---|---|---|---|---|---|---|
| after-push | AMD EPYC 7763 64-Core Processor | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 17:29 UTC | [52144798179](https://github.com/JeffreyVdb/blood-source/actions/runs/52144798179) | `3e498a0d2` | 0 |
| after-push | Neoverse-N2 | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 17:39 UTC | [52144798179](https://github.com/JeffreyVdb/blood-source/actions/runs/52144798179) | `3e498a0d2` | 0 |
| agents | AMD EPYC 9V74 80-Core Processor | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 17:30 UTC | [52144798179](https://github.com/JeffreyVdb/blood-source/actions/runs/52144798179) | `3e498a0d2` | 0 |
| agents | Neoverse-N2 | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 17:31 UTC | [52144798179](https://github.com/JeffreyVdb/blood-source/actions/runs/52144798179) | `3e498a0d2` | 0 |
| browser | AMD EPYC 7763 64-Core Processor | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 17:29 UTC | [52144798179](https://github.com/JeffreyVdb/blood-source/actions/runs/52144798179) | `3e498a0d2` | 0 |
| browser | Neoverse-N2 | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 17:30 UTC | [52144798179](https://github.com/JeffreyVdb/blood-source/actions/runs/52144798179) | `3e498a0d2` | 0 |
| cycles | Intel(R) Core(TM) i7-10750H CPU @ 2.60GHz | 12, 31.2 GiB | 7.3.6 | 2026-12-27 17:46 UTC | by hand | `3e498a0d2` | 0 |
| push | Intel(R) Core(TM) i7-10750H CPU @ 2.60GHz | 12, 31.2 GiB | 7.3.6 | 2026-12-27 17:26 UTC | by hand | `3e498a0d2` | 0 |
| clone | Intel(R) Xeon(R) 6975P-C | 4, 15.3 GiB | 7.0.0-1018-aws | 2026-12-27 17:28 UTC | [52144798179](https://github.com/JeffreyVdb/blood-source/actions/runs/52144798179) | `3e498a0d2` | 0 |
| clone | Neoverse-N2 | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 17:29 UTC | [52144798179](https://github.com/JeffreyVdb/blood-source/actions/runs/52144798179) | `3e498a0d2` | 0 |
| old-git, new-git | Intel(R) Xeon(R) 6975P-C | 4, 15.3 GiB | 7.0.0-1018-aws | 2026-12-27 17:30 UTC | [52144798179](https://github.com/JeffreyVdb/blood-source/actions/runs/52144798179) | `3e498a0d2` | 0 |
| old-git, new-git | Neoverse-N2 | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 17:31 UTC | [52144798179](https://github.com/JeffreyVdb/blood-source/actions/runs/52144798179) | `3e498a0d2` | 0 |
| pages | AMD EPYC 9V74 80-Core Processor | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 17:33 UTC | [52144798179](https://github.com/JeffreyVdb/blood-source/actions/runs/52144798179) | `3e498a0d2` | 0 |
| pages | Neoverse-N2 | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 17:30 UTC | [52144798179](https://github.com/JeffreyVdb/blood-source/actions/runs/52144798179) | `3e498a0d2` | 0 |
| push | AMD EPYC 7763 64-Core Processor | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 17:28 UTC | [52144798179](https://github.com/JeffreyVdb/blood-source/actions/runs/52144798179) | `3e498a0d2` | 0 |
| push | Neoverse-N2 | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 17:33 UTC | [52144798179](https://github.com/JeffreyVdb/blood-source/actions/runs/52144798179) | `3e498a0d2` | 0 |
| push-first, later, later-row | Intel(R) Xeon(R) Platinum 8370C CPU @ 2.80GHz | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 17:29 UTC | [52144798179](https://github.com/JeffreyVdb/blood-source/actions/runs/52144798179) | `3e498a0d2` | 0 |
| push-first, later, later-row | Neoverse-N2 | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 17:31 UTC | [52144798179](https://github.com/JeffreyVdb/blood-source/actions/runs/52144798179) | `3e498a0d2` | 0 |
| resources | AMD EPYC 7763 64-Core Processor | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 17:30 UTC | [52144798179](https://github.com/JeffreyVdb/blood-source/actions/runs/52144798179) | `3e498a0d2` | 0 |
| resources | Neoverse-V3 | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 17:29 UTC | [52144798179](https://github.com/JeffreyVdb/blood-source/actions/runs/52144798179) | `3e498a0d2` | 0 |
| restart | AMD EPYC 9V74 80-Core Processor | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 17:30 UTC | [52144798179](https://github.com/JeffreyVdb/blood-source/actions/runs/52144798179) | `3e498a0d2` | 0 |
| restart | Neoverse-N2 | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 17:32 UTC | [52144798179](https://github.com/JeffreyVdb/blood-source/actions/runs/52144798179) | `3e498a0d2` | 0 |
<!-- end -->

- **Versions:** Forgejo 17.0.5 and Gitea 28.5.0, the newest stable ones on 2026-12-27, as official binaries. Blood Source at the commit in the table. Git 2.54.1 for all three, as in the official container images of both. `fj` 0.7.0 and `gt` 2.3.0. Checksums of everything are in [bench/lock.json](../bench/lock.json).
- **Settings:** the defaults of each, with SQLite for all. The few exceptions, with reasons, are in [bench/TASKS.md](../bench/TASKS.md#settings).
- **Limits:** 2 processors and 4 GB of memory for the server and everything it starts, 2 other processors for the client.

## Do it again

```sh
scripts/setup && scripts/build --release
bench/run --quick                 # some minutes: does it work? Judges nothing
bench/run --parts resources       # 5 rounds
bench/tables --check              # are the tables on this page what the results say?
```

It needs rootless Podman, Node.js, Chromium, a C compiler, and `tiktoken` for the part `agents`. `bench/run --clean` removes what it leaves behind. On GitHub, the workflow [Benchmark](../.github/workflows/benchmark.yml) runs all of it on both architectures, by hand or by a push to a branch `bench/**`.

## What this does not show

- **Everything that Blood Source does not do.** A forge with CI, packages, a wiki and mirrors has more to load, to check and to store. Some of the differences in memory, start-up time and CPU time may shrink when Blood Source gets these.
- **Issues, boards and merge requests in use.** Blood Source has them, but the repositories here have none, except in the tasks for agents. The page that compares two branches was not measured either, and no push had to pass a protected branch or call a webhook.
- **Large servers.** One account, four repositories, one machine with 2 processors for the server. Nothing here says how any of the three behaves with thousands of repositories or users, or with PostgreSQL or MySQL, which Forgejo and Gitea support and Blood Source does not.
- **People who are signed in.** All pages were seen by a stranger.
- **A real network, and other disks.** With a real network, bytes and the number of requests matter more, and the time of the server less.
- **Small differences.** Five rounds are few. They show what is several times faster, not what is some percent faster.
- **Years of use.** All servers were some minutes old.

## What could be unfair

We made one of the three programs, and we chose the tasks. What we know of that could tilt the numbers:

In favour of Blood Source:

- **Answers kept in memory.** Most page tables ask for pages that were just asked for. The tables called "nothing kept in memory" and the tasks `file-once` and `diff-once` show what is left without that.
- **The pages are ours to choose.** `t/` of git/git, `blame` and a directory with 5,000 entries are large on purpose. Blood Source was built with such pages in mind. `home-small` is what most repositories look like.
- **Its commit graph** notes which files each commit changed. Forgejo and Gitea can have that too, but not by default.
- **It shows less.** No languages, stars, forks, issues or search on its pages. The history of one file leaves out merges, which Forgejo and Gitea list.
- **We know our own program.** Forgejo and Gitea have their default settings, with the exceptions in the task file. Somebody who runs one of them for years may know better ones.
- **Compression.** Blood Source always compresses its answers. Behind a proxy that compresses, the bytes of the two others shrink a lot.

Against Blood Source:

- **It has no choice for SSH.** It asks its own program for the key at each connection, where the two others read a file here.
- **Requests of a page view run one after the other,** where a browser sends some at once.
- **With nothing kept in memory,** the two others still have their caches.
- **It syncs more** at each push. The table with `core.fsync=all` has the others with the same settings for Git.

Neither:

- **What we cannot explain in the browser:** the first visit of `home-images` is slower with a Blood Source that keeps answers (<!--n browser/home-images/visit/first blood-source-->233 / 246 ms<!--/-->) than with one that keeps nothing in memory (<!--n browser/home-images/visit/first blood-source-nocache-->203 / 225 ms<!--/-->). On x86-64 the ranges do not overlap, and it was the same in both earlier runs. So the browser numbers contain something that we do not know, of up to some 50 ms. Do not build on smaller differences there.
- **What we cannot explain after a push:** the first page of Gitea was complete in the browser after <!--n after-push/home/browser/complete gitea-->9.4 / 4.1 s<!--/-->, although its requests by hand took <!--n after-push/home/server_ms gitea-->10 / 6.6 s<!--/-->. On x86-64 its rounds spread from 7.5 to 11 s. Both are measured the same way for all three, and the difference to Blood Source is much larger than this.
- **Virtual machines of GitHub** differ from day to day, and other people use the same hardware. The parts ran at the same time as jobs of their own, some on other processors than others, so do not compare one table with another. Within a table all three ran on the same machine, in changing order, and visits during which the machine lost more than 2% of its time to others were repeated. The two architectures are different machines: do not compare a row of one with a row of the other.
- **Memory that Go keeps.** Forgejo and Gitea are written in Go, which returns memory to the system late. What they hold right after a load can be more than what they need. Limits such as `GOMEMLIMIT` were not tried.

If you know a setting or a way that makes Forgejo or Gitea do better in one of these tasks, please [open an issue](https://github.com/JeffreyVdb/blood-source/issues). It will be measured again.
