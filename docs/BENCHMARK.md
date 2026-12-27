# Benchmark: Blood Source, Forgejo and Gitea

Measured on 2026-12-27 on GitHub's standard machines, x86-64 and arm64, in [one run](https://github.com/JeffreyVdb/blood-source/actions/runs/52133330130) of about an hour: Blood Source at commit `efa9624`, Forgejo 17.0.5 and Gitea 28.5.0. We make Blood Source, so read this with that in mind. [What could be unfair](#what-could-be-unfair) lists what we know of.

- **What is measured and by which rules** is in [bench/TASKS.md](../bench/TASKS.md), which explains every name in the tables below. The [first rules](https://github.com/JeffreyVdb/blood-source/blob/a25ab84/bench/TASKS.md) were published before any time was taken. They were revised during trials, in which we saw some numbers, and after a [first complete run](https://github.com/JeffreyVdb/blood-source/blob/fc291bb/docs/BENCHMARK.md) of the same day. The [final ones](https://github.com/JeffreyVdb/blood-source/blob/efa9624/bench/TASKS.md) are those of commit `efa9624`, made before this run started. [Every change, and whom it favours](../bench/TASKS.md#what-changed-and-whom-it-favours), is listed. Between the two runs Blood Source was made faster for large repositories, because the first one showed that it was slow there. The versions of Forgejo and Gitea are the same.
- **Raw results** are in [bench/results](../bench/results), this run in `2026-12-27-2`. No round was left out, and no visit had to be repeated. [bench/tables](../bench/tables) makes every table of this page from them, so no number in a table was typed by hand.
- **How to read the tables:** the median of 5 rounds, in brackets the smallest and the largest. Two programs count as different only if these ranges do not overlap and the medians are at least 10% apart. A value whose middle half spreads over more than 25% of the median is "too noisy" and not printed. "–" means not measured or not possible.

Forgejo and Gitea are mature projects that do far more than Blood Source. Blood Source has no CI, no packages, no wiki, no large files (Git LFS), no mirrors and no releases with files yet, and nobody has run it for years. Please read [what this does not show](#what-this-does-not-show) before you quote a number.

## In short

Medians. Where two numbers stand for one program, the first is x86-64 and the second arm64. Memory is what the server and every Git it starts have allocated (`anon` in `memory.stat` of the control group), without the page cache.

<!-- table short -->
|  | Blood Source | Forgejo | Gitea |
|---|---|---|---|
| Start until the first answer | 497 / 30 ms | 502 / 387 ms | 475 / 385 ms |
| Memory (`anon`), idle | 5.5 / 5.6 MB | 104 / 104 MB | 96 / 97 MB |
| Memory (`anon`), mixed load, highest | 106 / 107 MB | 426 / 420 MB | 411 / 375 MB |
| The same, **nothing kept in memory** by Blood Source | 893 / 901 MB | 426 / 420 MB | 411 / 375 MB |
| A small push over HTTP | 44 / 41 ms | 357 / 286 ms | 339 / 255 ms |
| A file nobody asked for before, server time | 12 / 10 ms | 66 / 62 ms | 133 / 108 ms |
| Clone of git/git | 31 / 15 s | 31 / 15 s | 31 / 15 s |
| First page of git/git, server time, answer kept | 3.0 / 2.1 ms | 140 / 123 ms | 117 / 92 ms |
| The same, **nothing kept in memory** by Blood Source | 25 / 19 ms | 140 / 123 ms | 117 / 92 ms |
| The same, the first view **after a push** | 17 / 21 ms | 4.2 / 6.9 s | 6.9 / 6.3 s |
| The same, the first view **after a restart** | 22 / 27 ms | 2.3 / 5.8 s | 2.2 / 5.7 s |
| The same page in a browser, first visit, first screen | 187 / 280 ms | 171 / 236 ms | 182 / 216 ms |
| In a browser, first view after a push, complete | 304 / 427 ms | too noisy / 7.3 s | 4.3 / 3.9 s |
<!-- end -->

- **Better on both architectures:** allocated memory with default settings, small pushes, the time of the server for pages, also for those that nobody asked for before, and the first page after a push or a restart.
- **No clear difference:** the time of large clones, shallow clones and the first push of a large repository. On x86-64 also the start.
- **Worse:** many first visits in a browser, memory under load when nothing is kept in memory, a README with many pictures when it is not in memory, and what an agent has to read for some tasks. Details follow.

## Where Blood Source is slower or worse

The most important first. Numbers are medians, x86-64 / arm64.

1. **First visits in a browser.** The server answers sooner, and the page is still often there later. The browser has to fetch more files and draw the page itself. On arm64 the first screen of `home`, `home-small`, `home-images` and `history` comes later than with both others, on x86-64 that of `home-images` and `history`. The largest gap is 124 ms, for `history` against Gitea on arm64: <!--n browser/history/visit/first blood-source arm64-->281 ms<!--/--> against <!--n browser/history/visit/first gitea arm64-->157 ms<!--/-->. These are visits without any network delay. For `diff` there is no clear difference to Gitea, but the first screen of Blood Source shows no changed line there, where the two others show some.
2. **Memory under load when nothing is kept in memory:** <!--n load/mixed/memory/anon blood-source-nocache-->893 / 901 MB<!--/-->, about twice as much as Forgejo with <!--n load/mixed/memory/anon forgejo-->426 / 420 MB<!--/--> and Gitea with <!--n load/mixed/memory/anon gitea-->411 / 375 MB<!--/-->. With its default settings it is <!--n load/mixed/memory/anon blood-source-->106 / 107 MB<!--/-->, because the mixed load asks for the same nine pages again and again.
3. **The slowest pages of that load:** with nothing kept in memory, 1% of the page views take longer than <!--n load/mixed/p99_ms blood-source-nocache-->6.1 / 4.3 s<!--/-->. That is worse than both others on arm64 (<!--n load/mixed/p99_ms forgejo arm64-->3.6 s<!--/--> and <!--n load/mixed/p99_ms gitea arm64-->3.3 s<!--/-->), and no clear difference on x86-64. For one in three views on x86-64 and one in five on arm64, the first answer was not whole, and Blood Source had to be asked again. The median and 95% are better than those of both others.
4. **A README with 24 pictures, when the answer is not in memory:** <!--n page/home-images/server_ms blood-source-nocache-->49 / 44 ms<!--/-->, against <!--n page/home-images/server_ms forgejo-->33 / 23 ms<!--/--> for Forgejo and <!--n page/home-images/server_ms gitea-->12 / 10 ms<!--/--> for Gitea. Blood Source looks up the size of each picture, so that the page does not jump.
5. **Start on a slow disk.** On x86-64 Blood Source took <!--n start/first_answer_ms blood-source x86-64-->497 ms<!--/--> until its first answer, no clear difference to the two others. Its five rounds were between 53 and 598 ms. On arm64 it was <!--n start/first_answer_ms blood-source arm64-->30 ms<!--/-->. [We do not know why](#start).
6. **Work for agents.** Finding a file by its name and reading its beginning through the API costs <!--n agents/find-and-read/tokens blood-source x86-64-->539,879<!--/--> tokens, against <!--n agents/find-and-read/tokens forgejo x86-64-->298,306<!--/--> with Forgejo and <!--n agents/find-and-read/tokens gitea x86-64-->298,315<!--/--> with Gitea. That has two causes: our API gives the tree of files in pages of up to 10,000 entries and theirs in pages of 1,000, so an agent there can stop as soon as it has found the file, and ours cannot give a part of a file. **With Git instead of the API the same task costs <!--n agents/find-and-read-git/tokens blood-source x86-64-->520<!--/--> tokens with all three.** Reading the difference between two branches costs <!--n agents/branch-and-diff/tokens blood-source x86-64-->2,451<!--/--> tokens and 10 requests, against <!--n agents/branch-and-diff/tokens forgejo x86-64-->861<!--/--> and <!--n agents/branch-and-diff/tokens gitea x86-64-->854<!--/--> tokens and 8 requests: our API cannot give it in one answer. Merge requests do not exist yet.
7. **Small pushes are faster because of what the others do beside Git.** Without their hooks, pushes to Forgejo and Gitea take <!--n git/push-row/ms forgejo-nohooks-->43 / 39 ms<!--/--> and <!--n git/push-row/ms gitea-nohooks-->34 / 33 ms<!--/-->, and to Blood Source <!--n git/push-row/ms blood-source-->47 / 42 ms<!--/-->. [More about this](#why-a-small-push-costs-what-it-costs). Blood Source also writes more for each: <!--n git/push-row/written_bytes blood-source-->98 / 97 KB<!--/-->, against <!--n git/push-row/written_bytes forgejo-->26 / 27 KB<!--/--> for Forgejo and <!--n git/push-row/written_bytes gitea-->30 / 30 KB<!--/--> for Gitea, also when Git syncs everything there.
8. **Work after a push.** After the first push of git/git, Blood Source puts packs in order. 90 seconds later it has used <!--n later/push-first-later/cpu_ms blood-source-->63 / 57 s<!--/--> of CPU time, <!--n later/push-first/cpu_ms blood-source-->53 / 42 s<!--/--> before that. That is more than Forgejo (<!--n git/push-first/cpu_ms forgejo-->60 / 48 s<!--/-->) and Gitea (<!--n git/push-first/cpu_ms gitea-->60 / 48 s<!--/-->), which do not do this work by default. This was seen once, not five times.
9. **Clones over SSH** cost the server <!--n git/clone-ssh/cpu_ms blood-source-->2.8 / 1.4 s<!--/--> of CPU time, against <!--n git/clone-ssh/cpu_ms forgejo-->2.6 / 1.3 s<!--/--> for Forgejo and <!--n git/clone-ssh/cpu_ms gitea-->2.6 / 1.2 s<!--/--> for Gitea. On arm64 the difference to Forgejo is too small to count. The time of the clone is the same.
10. **Doing nothing:** <!--n idle/cpu_ms_per_s blood-source-->1.3 / 1.1 ms<!--/--> of CPU time each second, against <!--n idle/cpu_ms_per_s forgejo-->0.6 / 0.4 ms<!--/--> for Forgejo and <!--n idle/cpu_ms_per_s gitea-->0.6 / 0.4 ms<!--/--> for Gitea. Kernel memory at idle is <!--n idle/kernel blood-source-->3.5 / 3.2 MB<!--/-->, against <!--n idle/kernel forgejo-->1.3 / 1.1 MB<!--/--> and <!--n idle/kernel gitea-->1.2 / 1.1 MB<!--/-->.

In the first run, large first pages were slower with nothing kept in memory than those of both others. They no longer are, because Blood Source now keeps the last commits of large directories in files. The state in which that does not help is measured under [never opened before](#never-opened-before).

Its repositories are also 4% larger on disk (414 against 398 MB on x86-64), which is less than the 10% that we call a difference.

Every row of the tables on this page in which Blood Source is worse than one of the others, by the rule above:

<details><summary>The whole list</summary>

<!-- table worse -->
|  |  |  |  |
|---|---|---|---|
| Memory, nothing kept in memory | Mixed load, highest: allocated | worse than both | x86-64 and arm64 |
| Memory | Idle: kernel | worse than both | x86-64 and arm64 |
| Doing nothing | CPU for each second | worse than both | x86-64 and arm64 |
| Server time, nothing kept in memory | `home-images` | worse than both | x86-64 and arm64 |
| CPU time for a page view, nothing kept in memory | `home-images` | worse than both | x86-64 and arm64 |
| First visit, first screen, nothing kept in memory | `home` | worse than both | arm64 |
| First visit, first screen, nothing kept in memory | `home-small` | worse than Gitea | x86-64 |
| First visit, first screen, nothing kept in memory | `home-small` | worse than both | arm64 |
| First visit, first screen, nothing kept in memory | `home-images` | worse than Gitea | x86-64 |
| First visit, first screen, nothing kept in memory | `home-images` | worse than both | arm64 |
| First visit, first screen, nothing kept in memory | `dir` | worse than Gitea | arm64 |
| First visit, first screen, nothing kept in memory | `history` | worse than both | x86-64 and arm64 |
| First visit, complete, nothing kept in memory | `home-small` | worse than Gitea | x86-64 |
| First visit, complete, nothing kept in memory | `home-small` | worse than both | arm64 |
| First visit, complete, nothing kept in memory | `home-images` | worse than Gitea | x86-64 |
| First visit, complete, nothing kept in memory | `home-images` | worse than both | arm64 |
| First visit, complete, nothing kept in memory | `history` | worse than both | x86-64 and arm64 |
| First visit, first screen | `home` | worse than both | arm64 |
| First visit, first screen | `home-small` | worse than Gitea | x86-64 |
| First visit, first screen | `home-small` | worse than both | arm64 |
| First visit, first screen | `home-images` | worse than both | x86-64 and arm64 |
| First visit, first screen | `dir` | worse than Gitea | arm64 |
| First visit, first screen | `history` | worse than both | x86-64 and arm64 |
| First visit, complete | `home-small` | worse than Gitea | x86-64 |
| First visit, complete | `home-small` | worse than both | arm64 |
| First visit, complete | `home-images` | worse than both | x86-64 and arm64 |
| First visit, complete | `history` | worse than both | x86-64 and arm64 |
| First visit, largest contentful paint | `home` | worse than both | arm64 |
| First visit, largest contentful paint | `home-small` | worse than both | x86-64 and arm64 |
| First visit, largest contentful paint | `home-images` | worse than both | x86-64 and arm64 |
| First visit, largest contentful paint | `dir` | worse than both | arm64 |
| First visit, largest contentful paint | `dir-many` | worse than Gitea | x86-64 and arm64 |
| First visit, largest contentful paint | `history` | worse than both | x86-64 and arm64 |
| First visit, largest contentful paint | `diff` | worse than both | x86-64 and arm64 |
| Again, first screen | `history` | worse than Gitea | arm64 |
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
| CPU time of the server | `clone-ssh` | worse than both | x86-64 |
| CPU time of the server | `clone-ssh` | worse than Gitea | arm64 |
| Written to disk | each of 30 small pushes in a row | worse than both | x86-64 and arm64 |
| With `core.fsync=all`, `core.fsyncMethod=fsync` | each of 30 small pushes in a row: written | worse than both | x86-64 and arm64 |
| Requests | `branch-and-diff` | worse than both | x86-64 and arm64 |
| Requests | `command-line-create` | worse than Gitea | x86-64 and arm64 |
| Bytes | `find-and-read` | worse than both | x86-64 and arm64 |
| Bytes | `branch-and-diff` | worse than both | x86-64 and arm64 |
| Bytes | `private-token` | worse than Forgejo | x86-64 and arm64 |
| Bytes | `errors` | worse than both | x86-64 and arm64 |
| Bytes | `command-line-create` | worse than both | x86-64 and arm64 |
| Tokens | `find-and-read` | worse than both | x86-64 and arm64 |
| Tokens | `branch-and-diff` | worse than both | x86-64 and arm64 |
| Tokens | `private-token` | worse than Forgejo | x86-64 and arm64 |
| Tokens | `errors` | worse than Gitea | x86-64 and arm64 |
<!-- end -->

</details>

## Where there is no clear difference

<details><summary>The whole list</summary>

<!-- table same -->
|  |  |  |  |
|---|---|---|---|
| Start until | First answer | no clear difference | x86-64 |
| Server time, nothing kept in memory | `home-small` | no clear difference to Gitea | x86-64 |
| First visit, first screen, nothing kept in memory | `home` | no clear difference | x86-64 |
| First visit, first screen, nothing kept in memory | `home-small` | no clear difference to Forgejo | x86-64 |
| First visit, first screen, nothing kept in memory | `home-images` | no clear difference to Forgejo | x86-64 |
| First visit, first screen, nothing kept in memory | `dir` | no clear difference | x86-64 |
| First visit, first screen, nothing kept in memory | `dir` | no clear difference to Forgejo | arm64 |
| First visit, first screen, nothing kept in memory | `dir-many` | no clear difference to Gitea | x86-64 |
| First visit, first screen, nothing kept in memory | `diff` | no clear difference to Gitea | x86-64 and arm64 |
| First visit, complete, nothing kept in memory | `home` | no clear difference to Forgejo | x86-64 and arm64 |
| First visit, complete, nothing kept in memory | `home-small` | no clear difference to Forgejo | x86-64 |
| First visit, complete, nothing kept in memory | `home-images` | no clear difference to Forgejo | x86-64 |
| First visit, complete, nothing kept in memory | `dir` | no clear difference to Forgejo | x86-64 |
| First visit, first screen | `home` | no clear difference | x86-64 |
| First visit, first screen | `home-small` | no clear difference to Forgejo | x86-64 |
| First visit, first screen | `dir` | no clear difference | x86-64 |
| First visit, first screen | `dir` | no clear difference to Forgejo | arm64 |
| First visit, first screen | `dir-many` | no clear difference to Gitea | x86-64 |
| First visit, first screen | `diff` | no clear difference to Gitea | x86-64 |
| First visit, first screen | `diff` | no clear difference | arm64 |
| First visit, complete | `home` | no clear difference to Forgejo | x86-64 and arm64 |
| First visit, complete | `home-small` | no clear difference to Forgejo | x86-64 |
| First visit, complete | `dir` | no clear difference to Forgejo | x86-64 |
| First visit, largest contentful paint | `home` | no clear difference | x86-64 |
| First visit, largest contentful paint | `dir` | no clear difference | x86-64 |
| First visit, largest contentful paint | `file` | no clear difference to Forgejo | x86-64 |
| Again, first screen | `home` | no clear difference to Gitea | x86-64 |
| Again, first screen | `home` | no clear difference to Forgejo | arm64 |
| Again, first screen | `home-small` | no clear difference to Forgejo | x86-64 and arm64 |
| Again, first screen | `home-images` | no clear difference to Forgejo | x86-64 |
| Again, first screen | `dir` | no clear difference to Gitea | arm64 |
| Again, first screen | `dir-many` | no clear difference to Gitea | arm64 |
| Again, first screen | `history` | no clear difference | x86-64 |
| Again, first screen | `history` | no clear difference to Forgejo | arm64 |
| Again, complete | `home-small` | no clear difference to Forgejo | x86-64 |
| Again, complete | `home-small` | no clear difference | arm64 |
| Again, complete | `home-images` | no clear difference to Forgejo | x86-64 |
| Again, complete | `history` | no clear difference to Forgejo | x86-64 and arm64 |
| What travels | `home-images`, first visit: bytes | no clear difference | x86-64 and arm64 |
| 16 at once, nothing kept in memory | 99% | no clear difference | x86-64 |
| Time | `clone` | no clear difference | x86-64 and arm64 |
| Time | `clone-ssh` | no clear difference | x86-64 and arm64 |
| Time | `shallow` | no clear difference | x86-64 and arm64 |
| Time | `clone-images` | no clear difference | x86-64 and arm64 |
| Time | 8 × `shallow` at once | no clear difference | x86-64 and arm64 |
| Time | `push-first` | no clear difference | x86-64 and arm64 |
| CPU time of the server | `clone` | no clear difference | arm64 |
| CPU time of the server | `clone-ssh` | no clear difference to Forgejo | arm64 |
| CPU time of the server | `shallow` | no clear difference | x86-64 and arm64 |
| CPU time of the server | `clone-images` | no clear difference | arm64 |
| CPU time of the server | 8 × `shallow` at once | no clear difference | x86-64 and arm64 |
| CPU time of the server | `push-first` | no clear difference to Forgejo | arm64 |
| Written to disk | `push-first` | no clear difference | x86-64 and arm64 |
| Requests | `find-and-read-git` | no clear difference | x86-64 and arm64 |
| Requests | `file-history` | no clear difference | x86-64 and arm64 |
| Requests | `private-token` | no clear difference | x86-64 and arm64 |
| Requests | `errors` | no clear difference | x86-64 and arm64 |
| Requests | `command-line-create` | no clear difference to Forgejo | x86-64 and arm64 |
| Bytes | `find-and-read-git` | no clear difference | x86-64 and arm64 |
| Bytes | `file-history` | no clear difference to Forgejo | x86-64 and arm64 |
| Tokens | `find-and-read-git` | no clear difference | x86-64 and arm64 |
| Tokens | `file-history` | no clear difference to Forgejo | x86-64 and arm64 |
| Tokens | `errors` | no clear difference to Forgejo | x86-64 and arm64 |
| Tokens | `command-line-create` | no clear difference to Forgejo | x86-64 |
| Time | `find-and-read-git` | no clear difference to Forgejo | x86-64 |
<!-- end -->

</details>

## Resources

### Start

<!-- table start -->
| Start until |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| First answer | x86-64 | **497 ms** (52.5 ms – 598 ms) | **502 ms** (474 ms – 548 ms) | **475 ms** (471 ms – 516 ms) | no clear difference |
| First answer | arm64 | **29.6 ms** (28.8 ms – 31.8 ms) | **387 ms** (380 ms – 398 ms) | **385 ms** (377 ms – 403 ms) | better than both |
<!-- end -->

**On x86-64, four of the five starts of Blood Source took 471 to 598 ms and one 53 ms.** Before each start the page cache is emptied, so whatever is needed comes from the disk. On arm64 all five took 29 to 32 ms. In the first run, with another x86-64 machine, all five took 28 to 30 ms, and there two starts of `blood-source-nocache` on arm64 took about 500 ms. So this is not new and not limited to one kind of processor. We think of the disk of the machine, but have not looked into it. Do not count on 30 ms after the machine itself was started.

Forgejo and Gitea contain much that Blood Source does not have: CI, packages, a wiki, mirrors and more. How much of the difference comes from that was not measured. [Switching it off](#with-what-we-do-not-have-switched-off) made no clear difference.

### Memory

All numbers are those of the control group: the server, every Git it starts, and the files they have in the page cache. Allocated memory (`anon`) is what to compare. The page cache (`file`) depends on which files were read before, also by whom: a program file that is still in memory from the last round is not always counted again. The kernel can take most of it back.

<!-- table memory -->
| Memory |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| Idle: allocated | x86-64 | **5.48 MB** (5.44 MB – 5.51 MB) | **104 MB** (100.0 MB – 105 MB) | **95.8 MB** (94.2 MB – 98.7 MB) | better than both |
| Idle: allocated | arm64 | **5.56 MB** (5.53 MB – 5.63 MB) | **104 MB** (97.2 MB – 116 MB) | **96.8 MB** (92.0 MB – 101 MB) | better than both |
| Idle: page cache | x86-64 | **25.1 MB** (25.1 MB – 25.1 MB) | **134 MB** (134 MB – 134 MB) | **130 MB** (130 MB – 130 MB) | better than both |
| Idle: page cache | arm64 | **23.6 MB** (23.6 MB – 23.6 MB) | **125 MB** (125 MB – 125 MB) | **121 MB** (121 MB – 121 MB) | better than both |
| Idle: kernel | x86-64 | **3.53 MB** (3.45 MB – 3.56 MB) | **1.27 MB** (1.23 MB – 1.36 MB) | **1.18 MB** (1.17 MB – 1.21 MB) | worse than both |
| Idle: kernel | arm64 | **3.20 MB** (3.16 MB – 3.21 MB) | **1.15 MB** (1.13 MB – 1.23 MB) | **1.10 MB** (1.09 MB – 1.13 MB) | worse than both |
| Mixed load, highest: allocated | x86-64 | **106 MB** (103 MB – 107 MB) | **426 MB** (350 MB – 456 MB) | **411 MB** (360 MB – 479 MB) | better than both |
| Mixed load, highest: allocated | arm64 | **107 MB** (107 MB – 112 MB) | **420 MB** (343 MB – 447 MB) | **375 MB** (369 MB – 428 MB) | better than both |
| Mixed load, highest: page cache | x86-64 | **295 MB** (295 MB – 296 MB) | **397 MB** (397 MB – 398 MB) | **394 MB** (394 MB – 394 MB) | better than both |
| Mixed load, highest: page cache | arm64 | **298 MB** (296 MB – 298 MB) | **391 MB** (391 MB – 391 MB) | **388 MB** (388 MB – 388 MB) | better than both |
| Mixed load, highest: kernel | x86-64 | **4.98 MB** (4.91 MB – 5.01 MB) | **10.9 MB** (10.7 MB – 11.5 MB) | **7.25 MB** (6.59 MB – 7.76 MB) | better than both |
| Mixed load, highest: kernel | arm64 | **4.69 MB** (4.67 MB – 4.73 MB) | **10.8 MB** (10.2 MB – 11.2 MB) | **6.73 MB** (6.61 MB – 6.87 MB) | better than both |
| Every page once, highest: allocated | x86-64 | **163 MB** (145 MB – 196 MB) | **415 MB** (353 MB – 424 MB) | **383 MB** (344 MB – 463 MB) | better than both |
| Every page once, highest: allocated | arm64 | **132 MB** (124 MB – 164 MB) | too noisy | **350 MB** (273 MB – 457 MB) | better than Gitea |
| 3 s after the load: allocated | x86-64 | **102 MB** (101 MB – 105 MB) | **210 MB** (195 MB – 218 MB) | **226 MB** (214 MB – 236 MB) | better than both |
| 3 s after the load: allocated | arm64 | **105 MB** (105 MB – 109 MB) | **204 MB** (187 MB – 215 MB) | **232 MB** (224 MB – 235 MB) | better than both |
| Highest of all, everything together | x86-64 | **407 MB** (405 MB – 408 MB) | **866 MB** (863 MB – 875 MB) | **883 MB** (878 MB – 951 MB) | better than both |
| Highest of all, everything together | arm64 | **411 MB** (409 MB – 415 MB) | **849 MB** (834 MB – 855 MB) | **873 MB** (862 MB – 963 MB) | better than both |
<!-- end -->

With nothing kept in memory, nearly every page is work, and many Gits run at once. Then Blood Source needs **more** memory than the two others. The last commits of `home` and `dir`, 5 of 20 page views, still come from files that it keeps on disk. Most of the memory is not that of the server but that of Git: on another machine, `git log` for the history of one file (`history-file`) held 0.8 to 0.9 of 1.0 to 1.1 GB, in up to eight processes at once with some 120 MB each. The server itself had 0.13 to 0.25 GB. The files themselves are in the page cache, not in the allocated memory:

<!-- table memory-nocache -->
| Memory, nothing kept in memory |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| Mixed load, highest: allocated | x86-64 | **893 MB** (806 MB – 907 MB) | **426 MB** (350 MB – 456 MB) | **411 MB** (360 MB – 479 MB) | worse than both |
| Mixed load, highest: allocated | arm64 | **901 MB** (791 MB – 939 MB) | **420 MB** (343 MB – 447 MB) | **375 MB** (369 MB – 428 MB) | worse than both |
| Mixed load, highest: page cache | x86-64 | **288 MB** (287 MB – 289 MB) | **397 MB** (397 MB – 398 MB) | **394 MB** (394 MB – 394 MB) | better than both |
| Mixed load, highest: page cache | arm64 | **289 MB** (289 MB – 289 MB) | **391 MB** (391 MB – 391 MB) | **388 MB** (388 MB – 388 MB) | better than both |
| 3 s after the load: allocated | x86-64 | **95.6 MB** (92.4 MB – 96.1 MB) | **210 MB** (195 MB – 218 MB) | **226 MB** (214 MB – 236 MB) | better than both |
| 3 s after the load: allocated | arm64 | **96.7 MB** (94.1 MB – 99.0 MB) | **204 MB** (187 MB – 215 MB) | **232 MB** (224 MB – 235 MB) | better than both |
<!-- end -->

### With what we do not have switched off

A fairer look at start and memory: "lean" is Forgejo and Gitea without wiki, packages, Actions, releases, mirrors and the OAuth2 provider, as far as a documented setting switches them off. Their code is still in the program. No row differs clearly from the normal settings.

<!-- table lean -->
| Start until the first answer | Blood Source | Forgejo | Forgejo, lean | Gitea | Gitea, lean |
|---|---|---|---|---|---|
| x86-64 | **497 ms** (52.5 ms – 598 ms) | **502 ms** (474 ms – 548 ms) | **496 ms** (474 ms – 545 ms) | **475 ms** (471 ms – 516 ms) | **470 ms** (449 ms – 482 ms) |
| arm64 | **29.6 ms** (28.8 ms – 31.8 ms) | **387 ms** (380 ms – 398 ms) | **384 ms** (379 ms – 390 ms) | **385 ms** (377 ms – 403 ms) | **374 ms** (367 ms – 391 ms) |

| Idle memory | Blood Source | Forgejo | Forgejo, lean | Gitea | Gitea, lean |
|---|---|---|---|---|---|
| x86-64 | **5.48 MB** (5.44 MB – 5.51 MB) | **104 MB** (100.0 MB – 105 MB) | **103 MB** (98.6 MB – 104 MB) | **95.8 MB** (94.2 MB – 98.7 MB) | **94.8 MB** (91.8 MB – 99.5 MB) |
| arm64 | **5.56 MB** (5.53 MB – 5.63 MB) | **104 MB** (97.2 MB – 116 MB) | **104 MB** (99.4 MB – 107 MB) | **96.8 MB** (92.0 MB – 101 MB) | **95.0 MB** (92.2 MB – 98.0 MB) |

| Memory under load | Blood Source | Forgejo | Forgejo, lean | Gitea | Gitea, lean |
|---|---|---|---|---|---|
| x86-64 | **106 MB** (103 MB – 107 MB) | **426 MB** (350 MB – 456 MB) | too noisy | **411 MB** (360 MB – 479 MB) | **366 MB** (364 MB – 458 MB) |
| arm64 | **107 MB** (107 MB – 112 MB) | **420 MB** (343 MB – 447 MB) | **393 MB** (344 MB – 453 MB) | **375 MB** (369 MB – 428 MB) | **419 MB** (323 MB – 442 MB) |

| Memory 3 s after the load | Blood Source | Forgejo | Forgejo, lean | Gitea | Gitea, lean |
|---|---|---|---|---|---|
| x86-64 | **102 MB** (101 MB – 105 MB) | **210 MB** (195 MB – 218 MB) | **212 MB** (203 MB – 216 MB) | **226 MB** (214 MB – 236 MB) | too noisy |
| arm64 | **105 MB** (105 MB – 109 MB) | **204 MB** (187 MB – 215 MB) | **203 MB** (184 MB – 216 MB) | **232 MB** (224 MB – 235 MB) | **211 MB** (170 MB – 238 MB) |
<!-- end -->

### Doing nothing

<!-- table idle-cpu -->
| Doing nothing |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| CPU for each second | x86-64 | **1.35 ms** (1.17 ms – 1.40 ms) | **0.64 ms** (0.59 ms – 0.74 ms) | **0.58 ms** (0.45 ms – 0.65 ms) | worse than both |
| CPU for each second | arm64 | **1.09 ms** (0.96 ms – 1.11 ms) | **0.44 ms** (0.38 ms – 0.47 ms) | **0.40 ms** (0.36 ms – 0.46 ms) | worse than both |
<!-- end -->

### Disk

Blood Source, Forgejo and Gitea hold the same four repositories here, after the maintenance of each.

<!-- table sizes -->
|  |  | Blood Source | Forgejo | Gitea |
|---|---|---|---|---|
| The four repositories | x86-64 | 414 MB | 398 MB | 398 MB |
| The whole data directory | x86-64 | 416 MB | 405 MB | 405 MB |
| The four repositories | arm64 | 416 MB | 400 MB | 400 MB |
| The whole data directory | arm64 | 417 MB | 407 MB | 407 MB |
<!-- end -->

<!-- table programs -->
|  |  | Blood Source | Forgejo | Gitea |
|---|---|---|---|---|
| Program | x86-64 | 11.0 MB | 123 MB | 120 MB |
| Download, `xz` | x86-64 | 4.36 MB | 36.4 MB | 42.1 MB |
| Program | arm64 | 10.1 MB | 114 MB | 111 MB |
| Download, `xz` | arm64 | 4.02 MB | 32.6 MB | 37.4 MB |
<!-- end -->

The Blood Source program is the one that `scripts/build --release` made, compressed with `xz` like the downloads of the others. All three need Git beside them.

## Pages

A page view is every request that a browser makes for the page, without scripts, styles, fonts and pictures, one after the other. The server has answered the same page 10 times before, except for `file-once` and `diff-once`.

**These numbers favour Blood Source in one respect:** it keeps finished answers in memory, up to 128 MiB, and gives them out again until something is pushed. `file-once` and `diff-once` are 30 files and 30 commits that nobody asked for before. They show the work itself. So do the tables called "nothing kept in memory", where this memory is switched off. It then still keeps the last commits of large directories in files, which no setting turns off. Forgejo and Gitea keep their own cache there, which is smaller and holds, among other things, the last commits of directories.

### Time of the server

<!-- table page-time -->
| Server time |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home` | x86-64 | **2.96 ms** (2.91 ms – 3.16 ms) | **140 ms** (139 ms – 141 ms) | **117 ms** (116 ms – 119 ms) | better than both |
| `home` | arm64 | **2.08 ms** (2.00 ms – 2.13 ms) | **123 ms** (121 ms – 124 ms) | **91.8 ms** (89.6 ms – 93.5 ms) | better than both |
| `home-small` | x86-64 | **0.42 ms** (0.42 ms – 0.46 ms) | **30.3 ms** (25.7 ms – 34.8 ms) | **11.7 ms** (9.76 ms – 11.7 ms) | better than both |
| `home-small` | arm64 | **0.32 ms** (0.31 ms – 0.36 ms) | **20.9 ms** (19.3 ms – 25.0 ms) | **9.67 ms** (8.89 ms – 9.99 ms) | better than both |
| `home-images` | x86-64 | **0.71 ms** (0.69 ms – 0.71 ms) | **33.3 ms** (32.0 ms – 34.1 ms) | **11.9 ms** (11.8 ms – 12.2 ms) | better than both |
| `home-images` | arm64 | **0.47 ms** (0.46 ms – 0.50 ms) | **23.2 ms** (21.5 ms – 30.6 ms) | **10.2 ms** (9.61 ms – 10.5 ms) | better than both |
| `dir` | x86-64 | **3.80 ms** (3.79 ms – 4.00 ms) | **210 ms** (203 ms – 217 ms) | **287 ms** (280 ms – 292 ms) | better than both |
| `dir` | arm64 | **2.84 ms** (2.81 ms – 3.05 ms) | **189 ms** (186 ms – 191 ms) | **230 ms** (225 ms – 232 ms) | better than both |
| `dir-many` | x86-64 | **6.54 ms** (6.40 ms – 6.60 ms) | **821 ms** (811 ms – 828 ms) | **388 ms** (386 ms – 393 ms) | better than both |
| `dir-many` | arm64 | **5.40 ms** (5.24 ms – 5.65 ms) | **661 ms** (656 ms – 663 ms) | **351 ms** (347 ms – 359 ms) | better than both |
| `file` | x86-64 | **0.60 ms** (0.59 ms – 0.83 ms) | **169 ms** (165 ms – 172 ms) | **216 ms** (215 ms – 220 ms) | better than both |
| `file` | arm64 | **0.45 ms** (0.43 ms – 0.64 ms) | **149 ms** (145 ms – 151 ms) | **183 ms** (176 ms – 190 ms) | better than both |
| `history` | x86-64 | **0.90 ms** (0.89 ms – 0.91 ms) | **76.8 ms** (75.2 ms – 78.6 ms) | **41.8 ms** (41.6 ms – 42.3 ms) | better than both |
| `history` | arm64 | **0.72 ms** (0.71 ms – 0.75 ms) | **67.5 ms** (65.1 ms – 68.3 ms) | **39.1 ms** (38.7 ms – 39.5 ms) | better than both |
| `history-file` | x86-64 | **0.86 ms** (0.85 ms – 0.87 ms) | **465 ms** (464 ms – 470 ms) | **432 ms** (432 ms – 434 ms) | better than both |
| `history-file` | arm64 | **0.69 ms** (0.68 ms – 0.70 ms) | **403 ms** (399 ms – 407 ms) | **373 ms** (369 ms – 377 ms) | better than both |
| `diff` | x86-64 | **0.57 ms** (0.55 ms – 0.59 ms) | **67.6 ms** (66.5 ms – 70.2 ms) | **53.2 ms** (51.8 ms – 56.3 ms) | better than both |
| `diff` | arm64 | **0.45 ms** (0.44 ms – 0.46 ms) | **63.6 ms** (61.2 ms – 64.5 ms) | **47.6 ms** (44.3 ms – 49.5 ms) | better than both |
| `blame` | x86-64 | **1.81 ms** (1.78 ms – 1.89 ms) | **752 ms** (751 ms – 755 ms) | **735 ms** (733 ms – 739 ms) | better than both |
| `blame` | arm64 | **1.50 ms** (1.47 ms – 1.60 ms) | **669 ms** (662 ms – 674 ms) | **601 ms** (596 ms – 611 ms) | better than both |
| `file-once` | x86-64 | **12.0 ms** (11.9 ms – 12.1 ms) | **66.3 ms** (64.4 ms – 75.8 ms) | **133 ms** (129 ms – 139 ms) | better than both |
| `file-once` | arm64 | **10.1 ms** (9.96 ms – 10.3 ms) | **61.8 ms** (56.3 ms – 64.0 ms) | **108 ms** (105 ms – 114 ms) | better than both |
| `diff-once` | x86-64 | **17.0 ms** (16.9 ms – 17.7 ms) | **63.5 ms** (62.0 ms – 65.4 ms) | **44.5 ms** (44.2 ms – 45.5 ms) | better than both |
| `diff-once` | arm64 | **14.6 ms** (14.5 ms – 15.2 ms) | **58.0 ms** (52.1 ms – 59.1 ms) | **40.3 ms** (39.7 ms – 43.9 ms) | better than both |
<!-- end -->

<!-- table page-time-nocache -->
| Server time, nothing kept in memory |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home` | x86-64 | **24.9 ms** (24.8 ms – 25.0 ms) | **140 ms** (139 ms – 141 ms) | **117 ms** (116 ms – 119 ms) | better than both |
| `home` | arm64 | **19.1 ms** (18.7 ms – 19.2 ms) | **123 ms** (121 ms – 124 ms) | **91.8 ms** (89.6 ms – 93.5 ms) | better than both |
| `home-small` | x86-64 | **9.92 ms** (9.84 ms – 9.96 ms) | **30.3 ms** (25.7 ms – 34.8 ms) | **11.7 ms** (9.76 ms – 11.7 ms) | better than Forgejo, no clear difference to Gitea |
| `home-small` | arm64 | **8.57 ms** (8.13 ms – 8.66 ms) | **20.9 ms** (19.3 ms – 25.0 ms) | **9.67 ms** (8.89 ms – 9.99 ms) | better than both |
| `home-images` | x86-64 | **49.5 ms** (49.3 ms – 49.5 ms) | **33.3 ms** (32.0 ms – 34.1 ms) | **11.9 ms** (11.8 ms – 12.2 ms) | worse than both |
| `home-images` | arm64 | **44.2 ms** (43.5 ms – 44.7 ms) | **23.2 ms** (21.5 ms – 30.6 ms) | **10.2 ms** (9.61 ms – 10.5 ms) | worse than both |
| `dir` | x86-64 | **27.0 ms** (26.8 ms – 27.4 ms) | **210 ms** (203 ms – 217 ms) | **287 ms** (280 ms – 292 ms) | better than both |
| `dir` | arm64 | **20.5 ms** (19.9 ms – 20.9 ms) | **189 ms** (186 ms – 191 ms) | **230 ms** (225 ms – 232 ms) | better than both |
| `dir-many` | x86-64 | **30.1 ms** (30.0 ms – 30.3 ms) | **821 ms** (811 ms – 828 ms) | **388 ms** (386 ms – 393 ms) | better than both |
| `dir-many` | arm64 | **24.6 ms** (23.6 ms – 27.7 ms) | **661 ms** (656 ms – 663 ms) | **351 ms** (347 ms – 359 ms) | better than both |
| `file` | x86-64 | **20.8 ms** (20.7 ms – 20.9 ms) | **169 ms** (165 ms – 172 ms) | **216 ms** (215 ms – 220 ms) | better than both |
| `file` | arm64 | **17.0 ms** (16.9 ms – 17.7 ms) | **149 ms** (145 ms – 151 ms) | **183 ms** (176 ms – 190 ms) | better than both |
| `history` | x86-64 | **25.3 ms** (24.4 ms – 25.8 ms) | **76.8 ms** (75.2 ms – 78.6 ms) | **41.8 ms** (41.6 ms – 42.3 ms) | better than both |
| `history` | arm64 | **21.8 ms** (20.9 ms – 22.7 ms) | **67.5 ms** (65.1 ms – 68.3 ms) | **39.1 ms** (38.7 ms – 39.5 ms) | better than both |
| `history-file` | x86-64 | **83.0 ms** (82.5 ms – 83.2 ms) | **465 ms** (464 ms – 470 ms) | **432 ms** (432 ms – 434 ms) | better than both |
| `history-file` | arm64 | **70.2 ms** (69.3 ms – 72.2 ms) | **403 ms** (399 ms – 407 ms) | **373 ms** (369 ms – 377 ms) | better than both |
| `diff` | x86-64 | **15.4 ms** (15.2 ms – 15.5 ms) | **67.6 ms** (66.5 ms – 70.2 ms) | **53.2 ms** (51.8 ms – 56.3 ms) | better than both |
| `diff` | arm64 | **13.1 ms** (12.7 ms – 13.2 ms) | **63.6 ms** (61.2 ms – 64.5 ms) | **47.6 ms** (44.3 ms – 49.5 ms) | better than both |
| `blame` | x86-64 | **257 ms** (257 ms – 258 ms) | **752 ms** (751 ms – 755 ms) | **735 ms** (733 ms – 739 ms) | better than both |
| `blame` | arm64 | **228 ms** (224 ms – 231 ms) | **669 ms** (662 ms – 674 ms) | **601 ms** (596 ms – 611 ms) | better than both |
<!-- end -->

### CPU time

Of the server and every Git that it starts.

<!-- table page-cpu -->
| CPU time for a page view |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home` | x86-64 | **3.03 ms** (3.00 ms – 3.11 ms) | **171 ms** (168 ms – 179 ms) | **162 ms** (161 ms – 165 ms) | better than both |
| `home` | arm64 | **2.21 ms** (2.12 ms – 2.25 ms) | **135 ms** (133 ms – 138 ms) | **118 ms** (114 ms – 119 ms) | better than both |
| `home-small` | x86-64 | **0.48 ms** (0.44 ms – 0.49 ms) | **30.2 ms** (29.4 ms – 33.0 ms) | **13.9 ms** (11.8 ms – 14.5 ms) | better than both |
| `home-small` | arm64 | **0.40 ms** (0.38 ms – 0.45 ms) | **22.5 ms** (22.0 ms – 23.5 ms) | **10.6 ms** (9.80 ms – 10.9 ms) | better than both |
| `home-images` | x86-64 | **0.75 ms** (0.75 ms – 0.77 ms) | **28.7 ms** (28.0 ms – 33.2 ms) | **19.4 ms** (14.4 ms – 20.0 ms) | better than both |
| `home-images` | arm64 | **0.54 ms** (0.53 ms – 0.59 ms) | **22.5 ms** (21.3 ms – 25.3 ms) | **15.1 ms** (11.2 ms – 15.3 ms) | better than both |
| `dir` | x86-64 | **3.88 ms** (3.80 ms – 4.06 ms) | **248 ms** (246 ms – 254 ms) | **383 ms** (378 ms – 390 ms) | better than both |
| `dir` | arm64 | **3.04 ms** (2.97 ms – 3.28 ms) | **208 ms** (205 ms – 208 ms) | **284 ms** (282 ms – 288 ms) | better than both |
| `dir-many` | x86-64 | **6.57 ms** (6.47 ms – 6.61 ms) | **1.01 s** (999 ms – 1.02 s) | **464 ms** (462 ms – 470 ms) | better than both |
| `dir-many` | arm64 | **5.60 ms** (5.44 ms – 5.61 ms) | **762 ms** (754 ms – 765 ms) | **396 ms** (393 ms – 400 ms) | better than both |
| `file` | x86-64 | **0.65 ms** (0.63 ms – 0.85 ms) | **188 ms** (181 ms – 191 ms) | **271 ms** (268 ms – 274 ms) | better than both |
| `file` | arm64 | **0.54 ms** (0.51 ms – 0.66 ms) | **160 ms** (159 ms – 160 ms) | **218 ms** (215 ms – 229 ms) | better than both |
| `history` | x86-64 | **0.93 ms** (0.92 ms – 0.94 ms) | **84.5 ms** (79.8 ms – 84.8 ms) | **43.7 ms** (36.5 ms – 44.8 ms) | better than both |
| `history` | arm64 | **0.80 ms** (0.78 ms – 0.82 ms) | **62.9 ms** (59.5 ms – 63.2 ms) | **31.0 ms** (30.1 ms – 33.6 ms) | better than both |
| `history-file` | x86-64 | **0.91 ms** (0.89 ms – 0.93 ms) | **479 ms** (477 ms – 481 ms) | **441 ms** (440 ms – 446 ms) | better than both |
| `history-file` | arm64 | **0.74 ms** (0.73 ms – 0.79 ms) | **403 ms** (401 ms – 407 ms) | **379 ms** (373 ms – 381 ms) | better than both |
| `diff` | x86-64 | **0.62 ms** (0.59 ms – 0.63 ms) | **74.2 ms** (71.4 ms – 78.7 ms) | **62.8 ms** (62.4 ms – 68.8 ms) | better than both |
| `diff` | arm64 | **0.51 ms** (0.49 ms – 0.54 ms) | **60.9 ms** (58.9 ms – 63.3 ms) | **52.4 ms** (50.7 ms – 55.2 ms) | better than both |
| `blame` | x86-64 | **1.87 ms** (1.84 ms – 1.92 ms) | **827 ms** (822 ms – 833 ms) | **863 ms** (857 ms – 869 ms) | better than both |
| `blame` | arm64 | **1.60 ms** (1.56 ms – 1.70 ms) | **709 ms** (706 ms – 716 ms) | **676 ms** (672 ms – 681 ms) | better than both |
| `file-once` | x86-64 | **13.3 ms** (13.3 ms – 13.4 ms) | **86.5 ms** (86.1 ms – 87.2 ms) | **185 ms** (180 ms – 187 ms) | better than both |
| `file-once` | arm64 | **11.6 ms** (10.9 ms – 11.6 ms) | **70.6 ms** (69.6 ms – 71.9 ms) | **140 ms** (136 ms – 141 ms) | better than both |
| `diff-once` | x86-64 | **21.9 ms** (21.8 ms – 22.1 ms) | **74.7 ms** (73.4 ms – 75.3 ms) | **73.0 ms** (72.6 ms – 73.6 ms) | better than both |
| `diff-once` | arm64 | **18.7 ms** (18.2 ms – 18.9 ms) | **60.7 ms** (60.6 ms – 61.9 ms) | **57.2 ms** (55.7 ms – 60.0 ms) | better than both |
<!-- end -->

<!-- table page-cpu-nocache -->
| CPU time for a page view, nothing kept in memory |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home` | x86-64 | **29.0 ms** (28.9 ms – 29.1 ms) | **171 ms** (168 ms – 179 ms) | **162 ms** (161 ms – 165 ms) | better than both |
| `home` | arm64 | **21.0 ms** (20.6 ms – 21.1 ms) | **135 ms** (133 ms – 138 ms) | **118 ms** (114 ms – 119 ms) | better than both |
| `home-small` | x86-64 | **10.6 ms** (10.5 ms – 10.7 ms) | **30.2 ms** (29.4 ms – 33.0 ms) | **13.9 ms** (11.8 ms – 14.5 ms) | better than both |
| `home-small` | arm64 | **8.97 ms** (8.64 ms – 9.14 ms) | **22.5 ms** (22.0 ms – 23.5 ms) | **10.6 ms** (9.80 ms – 10.9 ms) | better than both |
| `home-images` | x86-64 | **53.4 ms** (53.1 ms – 53.5 ms) | **28.7 ms** (28.0 ms – 33.2 ms) | **19.4 ms** (14.4 ms – 20.0 ms) | worse than both |
| `home-images` | arm64 | **47.6 ms** (46.3 ms – 47.8 ms) | **22.5 ms** (21.3 ms – 25.3 ms) | **15.1 ms** (11.2 ms – 15.3 ms) | worse than both |
| `dir` | x86-64 | **31.1 ms** (30.6 ms – 31.4 ms) | **248 ms** (246 ms – 254 ms) | **383 ms** (378 ms – 390 ms) | better than both |
| `dir` | arm64 | **22.6 ms** (22.3 ms – 22.9 ms) | **208 ms** (205 ms – 208 ms) | **284 ms** (282 ms – 288 ms) | better than both |
| `dir-many` | x86-64 | **33.9 ms** (33.6 ms – 34.1 ms) | **1.01 s** (999 ms – 1.02 s) | **464 ms** (462 ms – 470 ms) | better than both |
| `dir-many` | arm64 | **26.5 ms** (25.7 ms – 29.2 ms) | **762 ms** (754 ms – 765 ms) | **396 ms** (393 ms – 400 ms) | better than both |
| `file` | x86-64 | **22.4 ms** (22.4 ms – 22.7 ms) | **188 ms** (181 ms – 191 ms) | **271 ms** (268 ms – 274 ms) | better than both |
| `file` | arm64 | **18.1 ms** (18.0 ms – 18.7 ms) | **160 ms** (159 ms – 160 ms) | **218 ms** (215 ms – 229 ms) | better than both |
| `history` | x86-64 | **29.8 ms** (28.9 ms – 30.0 ms) | **84.5 ms** (79.8 ms – 84.8 ms) | **43.7 ms** (36.5 ms – 44.8 ms) | better than both |
| `history` | arm64 | **23.9 ms** (23.5 ms – 24.8 ms) | **62.9 ms** (59.5 ms – 63.2 ms) | **31.0 ms** (30.1 ms – 33.6 ms) | better than both |
| `history-file` | x86-64 | **86.0 ms** (85.6 ms – 86.1 ms) | **479 ms** (477 ms – 481 ms) | **441 ms** (440 ms – 446 ms) | better than both |
| `history-file` | arm64 | **71.4 ms** (70.7 ms – 73.4 ms) | **403 ms** (401 ms – 407 ms) | **379 ms** (373 ms – 381 ms) | better than both |
| `diff` | x86-64 | **16.3 ms** (16.2 ms – 16.4 ms) | **74.2 ms** (71.4 ms – 78.7 ms) | **62.8 ms** (62.4 ms – 68.8 ms) | better than both |
| `diff` | arm64 | **13.8 ms** (13.3 ms – 13.9 ms) | **60.9 ms** (58.9 ms – 63.3 ms) | **52.4 ms** (50.7 ms – 55.2 ms) | better than both |
| `blame` | x86-64 | **268 ms** (267 ms – 268 ms) | **827 ms** (822 ms – 833 ms) | **863 ms** (857 ms – 869 ms) | better than both |
| `blame` | arm64 | **232 ms** (228 ms – 234 ms) | **709 ms** (706 ms – 716 ms) | **676 ms** (672 ms – 681 ms) | better than both |
<!-- end -->

### After a push

Somebody pushes one small commit to git/git, and the next one opens a page at once. All three have their default settings and were in use before. The commit changes the first page and `t/`. "What comes later" are last commits that a server leaves out of its page because finding them takes too long, and that the page then asks for by itself.

The page is asked for as soon as `git push` has ended. Blood Source continues from the last commits that it knew before the push. Within about a minute it brings those that it keeps in files up to date in the background, so somebody who comes later waits less. That is not in these numbers.

<!-- table after-push -->
| First view after a push |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home`, server time | x86-64 | **16.9 ms** (16.5 ms – 17.4 ms) | **4.23 s** (3.88 s – 7.82 s) | **6.90 s** (6.84 s – 7.05 s) | better than both |
| `home`, server time | arm64 | **21.3 ms** (20.8 ms – 22.2 ms) | **6.92 s** (6.76 s – 7.12 s) | **6.29 s** (6.20 s – 6.44 s) | better than both |
| `home`, server time, without what comes later | x86-64 | **16.9 ms** (16.5 ms – 17.4 ms) | **1.06 s** (1.06 s – 1.06 s) | **1.16 s** (1.14 s – 1.18 s) | better than both |
| `home`, server time, without what comes later | arm64 | **21.3 ms** (20.8 ms – 22.2 ms) | **1.10 s** (1.09 s – 1.10 s) | **1.20 s** (1.18 s – 1.21 s) | better than both |
| `home`, in the browser, first screen | x86-64 | **196 ms** (184 ms – 207 ms) | **1.17 s** (1.15 s – 1.18 s) | **1.22 s** (1.22 s – 1.24 s) | better than both |
| `home`, in the browser, first screen | arm64 | **275 ms** (263 ms – 295 ms) | **1.20 s** (1.20 s – 1.21 s) | **1.28 s** (1.26 s – 1.28 s) | better than both |
| `home`, in the browser, complete | x86-64 | **304 ms** (299 ms – 314 ms) | too noisy | **4.26 s** (4.17 s – 4.41 s) | better than Gitea |
| `home`, in the browser, complete | arm64 | **427 ms** (413 ms – 455 ms) | **7.33 s** (5.55 s – 7.43 s) | **3.88 s** (3.81 s – 3.92 s) | better than both |
| `dir`, server time | x86-64 | **27.3 ms** (26.7 ms – 27.9 ms) | **8.79 s** (8.73 s – 8.89 s) | **8.22 s** (8.11 s – 8.35 s) | better than both |
| `dir`, server time | arm64 | **30.9 ms** (30.4 ms – 31.9 ms) | **8.36 s** (8.35 s – 8.59 s) | **8.11 s** (8.03 s – 8.16 s) | better than both |
| `dir`, server time, without what comes later | x86-64 | **27.3 ms** (26.7 ms – 27.9 ms) | **1.13 s** (1.12 s – 1.21 s) | **1.39 s** (1.36 s – 1.43 s) | better than both |
| `dir`, server time, without what comes later | arm64 | **30.9 ms** (30.4 ms – 31.9 ms) | **1.19 s** (1.18 s – 1.23 s) | **1.42 s** (1.41 s – 1.46 s) | better than both |
| `dir`, in the browser, first screen | x86-64 | **194 ms** (189 ms – 208 ms) | **1.19 s** (1.19 s – 1.22 s) | **1.28 s** (1.26 s – 1.29 s) | better than both |
| `dir`, in the browser, first screen | arm64 | **256 ms** (246 ms – 264 ms) | **1.27 s** (1.26 s – 1.27 s) | **1.34 s** (1.31 s – 1.36 s) | better than both |
| `dir`, in the browser, complete | x86-64 | **404 ms** (396 ms – 410 ms) | **9.02 s** (8.85 s – 9.46 s) | **10.2 s** (10.0 s – 10.4 s) | better than both |
| `dir`, in the browser, complete | arm64 | **549 ms** (534 ms – 566 ms) | **9.02 s** (8.97 s – 9.07 s) | **11.6 s** (10.2 s – 12.9 s) | better than both |
| push and `home`: CPU, until settled | x86-64 | **55.0 ms** (53.6 ms – 57.1 ms) | **11.0 s** (10.6 s – 14.7 s) | **13.4 s** (13.3 s – 13.6 s) | better than both |
| push and `home`: CPU, until settled | arm64 | **67.1 ms** (66.8 ms – 70.7 ms) | **13.0 s** (12.8 s – 13.1 s) | **11.9 s** (11.8 s – 12.0 s) | better than both |
| push and `dir`: CPU, until settled | x86-64 | **65.0 ms** (64.1 ms – 66.3 ms) | **15.9 s** (15.8 s – 16.2 s) | **14.9 s** (14.8 s – 15.3 s) | better than both |
| push and `dir`: CPU, until settled | arm64 | **77.0 ms** (76.0 ms – 79.1 ms) | **14.7 s** (14.7 s – 15.2 s) | **13.9 s** (13.9 s – 14.0 s) | better than both |
<!-- end -->

### After a restart

The server was in use, is stopped and started again, and somebody opens a page right after its first answer. The machine itself was not restarted.

<!-- table restart -->
| First view after a restart |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home`, server time | x86-64 | **21.8 ms** (21.4 ms – 23.9 ms) | **2.26 s** (2.17 s – 2.30 s) | **2.23 s** (2.12 s – 2.26 s) | better than both |
| `home`, server time | arm64 | **26.8 ms** (24.9 ms – 28.0 ms) | **5.80 s** (5.74 s – 5.81 s) | **5.71 s** (5.68 s – 5.80 s) | better than both |
| `home`, server time, without what comes later | x86-64 | **21.8 ms** (21.4 ms – 23.9 ms) | **1.13 s** (1.11 s – 1.13 s) | **1.12 s** (1.11 s – 1.13 s) | better than both |
| `home`, server time, without what comes later | arm64 | **26.8 ms** (24.9 ms – 28.0 ms) | **1.18 s** (1.17 s – 1.19 s) | **1.18 s** (1.17 s – 1.18 s) | better than both |
| `home`, in the browser, first screen | x86-64 | **180 ms** (172 ms – 192 ms) | **1.20 s** (1.17 s – 1.20 s) | **1.21 s** (1.20 s – 1.26 s) | better than both |
| `home`, in the browser, first screen | arm64 | **284 ms** (278 ms – 318 ms) | **1.28 s** (1.27 s – 1.28 s) | **1.31 s** (1.28 s – 1.32 s) | better than both |
| `home`, in the browser, complete | x86-64 | **287 ms** (275 ms – 293 ms) | **2.55 s** (2.43 s – 2.59 s) | **2.70 s** (2.62 s – 2.88 s) | better than both |
| `home`, in the browser, complete | arm64 | **446 ms** (435 ms – 460 ms) | **6.20 s** (6.18 s – 6.28 s) | **7.06 s** (7.02 s – 7.18 s) | better than both |
| `dir`, server time | x86-64 | **24.3 ms** (23.4 ms – 24.6 ms) | **5.28 s** (5.19 s – 5.40 s) | **5.14 s** (5.07 s – 5.19 s) | better than both |
| `dir`, server time | arm64 | **27.9 ms** (25.6 ms – 29.5 ms) | **7.40 s** (7.34 s – 7.46 s) | **7.42 s** (7.35 s – 7.48 s) | better than both |
| `dir`, server time, without what comes later | x86-64 | **24.3 ms** (23.4 ms – 24.6 ms) | **1.19 s** (1.18 s – 1.20 s) | **1.27 s** (1.24 s – 1.27 s) | better than both |
| `dir`, server time, without what comes later | arm64 | **27.9 ms** (25.6 ms – 29.5 ms) | **1.28 s** (1.26 s – 1.28 s) | **1.36 s** (1.34 s – 1.38 s) | better than both |
| `dir`, in the browser, first screen | x86-64 | **179 ms** (162 ms – 200 ms) | **1.25 s** (1.23 s – 1.30 s) | **1.27 s** (1.26 s – 1.30 s) | better than both |
| `dir`, in the browser, first screen | arm64 | **278 ms** (274 ms – 284 ms) | **1.34 s** (1.33 s – 1.34 s) | **1.35 s** (1.33 s – 1.38 s) | better than both |
| `dir`, in the browser, complete | x86-64 | **386 ms** (370 ms – 404 ms) | **5.75 s** (5.73 s – 5.89 s) | **6.32 s** (6.16 s – 6.34 s) | better than both |
| `dir`, in the browser, complete | arm64 | **583 ms** (568 ms – 604 ms) | **8.22 s** (8.17 s – 8.26 s) | **10.2 s** (10.0 s – 10.5 s) | better than both |
<!-- end -->

### Never opened before

The first visitor of a page, when no server knows anything about it. What Blood Source keeps in files is deleted for this. Forgejo and Gitea keep such answers in the memory of their process by default, so for them it is the same as after a restart. A visitor of Blood Source meets this in any directory except the first page, whose last commits are made within about a minute after a push:

<!-- table never -->
| First view of a page that nobody opened before |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home`, server time | x86-64 | **270 ms** (263 ms – 279 ms) | **2.28 s** (2.25 s – 2.34 s) | **2.16 s** (2.15 s – 2.28 s) | better than both |
| `home`, server time | arm64 | **361 ms** (358 ms – 369 ms) | **5.76 s** (5.75 s – 5.76 s) | **5.70 s** (5.70 s – 5.75 s) | better than both |
| `home`, server time, without what comes later | x86-64 | **56.7 ms** (55.0 ms – 57.8 ms) | **1.12 s** (1.11 s – 1.13 s) | **1.13 s** (1.11 s – 1.13 s) | better than both |
| `home`, server time, without what comes later | arm64 | **57.9 ms** (57.1 ms – 60.8 ms) | **1.17 s** (1.16 s – 1.19 s) | **1.19 s** (1.16 s – 1.20 s) | better than both |
| `dir`, server time | x86-64 | **775 ms** (764 ms – 794 ms) | **5.30 s** (5.23 s – 5.37 s) | **5.15 s** (5.10 s – 5.32 s) | better than both |
| `dir`, server time | arm64 | **1.15 s** (1.14 s – 1.16 s) | **7.40 s** (7.39 s – 7.51 s) | **7.40 s** (7.39 s – 7.45 s) | better than both |
| `dir`, server time, without what comes later | x86-64 | **57.4 ms** (55.8 ms – 57.6 ms) | **1.19 s** (1.19 s – 1.19 s) | **1.27 s** (1.26 s – 1.28 s) | better than both |
| `dir`, server time, without what comes later | arm64 | **59.9 ms** (57.7 ms – 62.4 ms) | **1.28 s** (1.27 s – 1.28 s) | **1.36 s** (1.34 s – 1.36 s) | better than both |
<!-- end -->

### Bytes

As they travel. Blood Source compresses its answers. Forgejo and Gitea do not by default, and many put a proxy in front that does. So nobody is called better here.

<!-- table page-bytes -->
| Answers for a page view |  | Blood Source | Forgejo | Gitea |
|---|---|---|---|---|
| `home` | x86-64 | **40.6 KB** | **758 KB** | **577 KB** (577 KB – 577 KB) |
| `home` | arm64 | **40.6 KB** | **758 KB** | **577 KB** |
| `home-small` | x86-64 | **3.49 KB** | **50.4 KB** (50.4 KB – 50.4 KB) | **55.2 KB** (55.2 KB – 55.2 KB) |
| `home-small` | arm64 | **3.49 KB** | **50.4 KB** | **55.2 KB** |
| `home-images` | x86-64 | **3.92 KB** | **51.5 KB** (51.5 KB – 51.5 KB) | **55.8 KB** (55.8 KB – 55.8 KB) |
| `home-images` | arm64 | **3.92 KB** | **51.5 KB** | **55.8 KB** (55.8 KB – 55.8 KB) |
| `dir` | x86-64 | **64.7 KB** | **1.65 MB** (1.65 MB – 1.65 MB) | **1.72 MB** (1.72 MB – 1.72 MB) |
| `dir` | arm64 | **64.7 KB** | **1.65 MB** (1.65 MB – 1.65 MB) | **1.72 MB** (1.72 MB – 1.72 MB) |
| `dir-many` | x86-64 | **21.8 KB** | **6.24 MB** | **5.52 MB** (5.52 MB – 5.52 MB) |
| `dir-many` | arm64 | **21.8 KB** | **6.24 MB** | **5.52 MB** |
| `file` | x86-64 | **49.4 KB** | **780 KB** | **911 KB** (911 KB – 911 KB) |
| `file` | arm64 | **49.4 KB** | **780 KB** | **911 KB** (911 KB – 911 KB) |
| `history` | x86-64 | **10.1 KB** | **206 KB** (206 KB – 206 KB) | **218 KB** |
| `history` | arm64 | **10.1 KB** | **206 KB** | **218 KB** |
| `history-file` | x86-64 | **9.90 KB** | **272 KB** | **284 KB** |
| `history-file` | arm64 | **9.90 KB** | **272 KB** | **284 KB** |
| `diff` | x86-64 | **5.26 KB** | **169 KB** | **178 KB** |
| `diff` | arm64 | **5.27 KB** | **169 KB** | **178 KB** |
| `blame` | x86-64 | **44.2 KB** | **4.16 MB** | **3.10 MB** (3.10 MB – 3.10 MB) |
| `blame` | arm64 | **44.2 KB** | **4.16 MB** | **3.10 MB** (3.10 MB – 3.10 MB) |
| `file-once` | x86-64 | **38.5 KB** | **150 KB** (150 KB – 150 KB) | **523 KB** (523 KB – 523 KB) |
| `file-once` | arm64 | **38.5 KB** | **150 KB** (150 KB – 150 KB) | **523 KB** (523 KB – 523 KB) |
| `diff-once` | x86-64 | **8.61 KB** | **113 KB** (113 KB – 113 KB) | **119 KB** (119 KB – 119 KB) |
| `diff-once` | arm64 | **8.61 KB** | **113 KB** (113 KB – 113 KB) | **119 KB** (119 KB – 119 KB) |
<!-- end -->

### In the browser

Chromium without a window, with the network of the machine itself, so without any delay of a network. Blood Source sends data and lets the browser draw it. Forgejo and Gitea send finished HTML. The time until the content is there is therefore the fair comparison, not that of the server.

First visit, with an empty cache, until a given text of the first screen is drawn. The text has to be visible in the window:

<!-- table visit-first -->
| First visit, first screen |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home` | x86-64 | **187 ms** (183 ms – 192 ms) | **171 ms** (147 ms – 219 ms) | **182 ms** (172 ms – 223 ms) | no clear difference |
| `home` | arm64 | **280 ms** (266 ms – 286 ms) | **236 ms** (224 ms – 240 ms) | **216 ms** (202 ms – 227 ms) | worse than both |
| `home-small` | x86-64 | **142 ms** (138 ms – 149 ms) | **124 ms** (98.8 ms – 143 ms) | **87.9 ms** (80.5 ms – 126 ms) | no clear difference to Forgejo, worse than Gitea |
| `home-small` | arm64 | **205 ms** (192 ms – 218 ms) | **172 ms** (170 ms – 186 ms) | **118 ms** (114 ms – 178 ms) | worse than both |
| `home-images` | x86-64 | **176 ms** (159 ms – 184 ms) | **138 ms** (126 ms – 141 ms) | **85.6 ms** (75.7 ms – 106 ms) | worse than both |
| `home-images` | arm64 | **225 ms** (210 ms – 259 ms) | **184 ms** (139 ms – 186 ms) | **134 ms** (125 ms – 137 ms) | worse than both |
| `dir` | x86-64 | **171 ms** (165 ms – 186 ms) | **160 ms** (152 ms – 213 ms) | **198 ms** (185 ms – 214 ms) | no clear difference |
| `dir` | arm64 | **266 ms** (255 ms – 273 ms) | **234 ms** (223 ms – 260 ms) | **230 ms** (218 ms – 238 ms) | no clear difference to Forgejo, worse than Gitea |
| `dir-many` | x86-64 | **165 ms** (163 ms – 181 ms) | **346 ms** (343 ms – 384 ms) | **159 ms** (132 ms – 171 ms) | better than Forgejo, no clear difference to Gitea |
| `dir-many` | arm64 | **264 ms** (244 ms – 281 ms) | **527 ms** (512 ms – 541 ms) | too noisy | better than Forgejo |
| `file` | x86-64 | **194 ms** (180 ms – 198 ms) | **249 ms** (233 ms – 341 ms) | **291 ms** (274 ms – 300 ms) | better than both |
| `file` | arm64 | **262 ms** (249 ms – 279 ms) | **411 ms** (302 ms – 435 ms) | **395 ms** (388 ms – 407 ms) | better than both |
| `history` | x86-64 | **178 ms** (173 ms – 208 ms) | **114 ms** (105 ms – 127 ms) | **111 ms** (106 ms – 117 ms) | worse than both |
| `history` | arm64 | **281 ms** (268 ms – 292 ms) | **173 ms** (158 ms – 200 ms) | **157 ms** (136 ms – 161 ms) | worse than both |
| `history-file` | x86-64 | **189 ms** (187 ms – 212 ms) | **473 ms** (455 ms – 502 ms) | **470 ms** (466 ms – 473 ms) | better than both |
| `history-file` | arm64 | **308 ms** (287 ms – 323 ms) | **493 ms** (483 ms – 530 ms) | **513 ms** (482 ms – 528 ms) | better than both |
| `diff` | x86-64 | **157 ms** (154 ms – 179 ms) | **199 ms** (189 ms – 225 ms) | **160 ms** (156 ms – 164 ms) | better than Forgejo, no clear difference to Gitea |
| `diff` | arm64 | **245 ms** (234 ms – 265 ms) | **278 ms** (262 ms – 312 ms) | **254 ms** (227 ms – 269 ms) | no clear difference |
| `blame` | x86-64 | **176 ms** (166 ms – 196 ms) | **673 ms** (646 ms – 750 ms) | **570 ms** (569 ms – 622 ms) | better than both |
| `blame` | arm64 | **245 ms** (242 ms – 248 ms) | **823 ms** (812 ms – 834 ms) | **650 ms** (629 ms – 654 ms) | better than both |
<!-- end -->

First visit, until the last entry is in the page too, however far down, and in directories its last commit. For `history` and `history-file`, until the last of 50 commits is there:

<!-- table visit-complete -->
| First visit, complete |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home` | x86-64 | **290 ms** (288 ms – 303 ms) | **251 ms** (240 ms – 350 ms) | **402 ms** (391 ms – 483 ms) | no clear difference to Forgejo, better than Gitea |
| `home` | arm64 | **437 ms** (410 ms – 453 ms) | **442 ms** (436 ms – 449 ms) | **822 ms** (795 ms – 841 ms) | no clear difference to Forgejo, better than Gitea |
| `home-small` | x86-64 | **142 ms** (138 ms – 149 ms) | **124 ms** (98.8 ms – 143 ms) | **88.0 ms** (80.5 ms – 126 ms) | no clear difference to Forgejo, worse than Gitea |
| `home-small` | arm64 | **205 ms** (193 ms – 218 ms) | **172 ms** (170 ms – 186 ms) | **118 ms** (114 ms – 178 ms) | worse than both |
| `home-images` | x86-64 | **176 ms** (159 ms – 184 ms) | **138 ms** (126 ms – 141 ms) | **85.6 ms** (75.7 ms – 106 ms) | worse than both |
| `home-images` | arm64 | **225 ms** (210 ms – 259 ms) | **184 ms** (139 ms – 186 ms) | **134 ms** (125 ms – 137 ms) | worse than both |
| `dir` | x86-64 | **369 ms** (359 ms – 392 ms) | **384 ms** (382 ms – 426 ms) | **663 ms** (649 ms – 740 ms) | no clear difference to Forgejo, better than Gitea |
| `dir` | arm64 | **564 ms** (544 ms – 571 ms) | **649 ms** (637 ms – 664 ms) | **1.48 s** (1.47 s – 1.56 s) | better than both |
| `dir-many` | x86-64 | **1.04 s** (1.01 s – 1.05 s) | **1.14 s** (1.13 s – 1.27 s) | **2.33 s** (2.30 s – 2.33 s) | better than both |
| `dir-many` | arm64 | **1.43 s** (1.36 s – 1.50 s) | **2.27 s** (2.25 s – 2.30 s) | **5.85 s** (5.70 s – 5.91 s) | better than both |
| `history` | x86-64 | **178 ms** (173 ms – 208 ms) | **125 ms** (112 ms – 160 ms) | **133 ms** (132 ms – 133 ms) | worse than both |
| `history` | arm64 | **281 ms** (268 ms – 292 ms) | **180 ms** (174 ms – 202 ms) | **222 ms** (203 ms – 238 ms) | worse than both |
| `history-file` | x86-64 | **189 ms** (187 ms – 212 ms) | **486 ms** (473 ms – 511 ms) | **493 ms** (490 ms – 498 ms) | better than both |
| `history-file` | arm64 | **308 ms** (287 ms – 323 ms) | **532 ms** (526 ms – 554 ms) | **592 ms** (551 ms – 620 ms) | better than both |
<!-- end -->

First visit, "largest contentful paint" as Chrome defines it:

<!-- table visit-largest -->
| First visit, largest contentful paint |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home` | x86-64 | **196 ms** (188 ms – 208 ms) | **160 ms** (140 ms – 204 ms) | **172 ms** (160 ms – 224 ms) | no clear difference |
| `home` | arm64 | **300 ms** (280 ms – 312 ms) | **216 ms** (208 ms – 236 ms) | **208 ms** (204 ms – 220 ms) | worse than both |
| `home-small` | x86-64 | **156 ms** (148 ms – 160 ms) | **116 ms** (116 ms – 136 ms) | **108 ms** (104 ms – 116 ms) | worse than both |
| `home-small` | arm64 | **224 ms** (208 ms – 240 ms) | **160 ms** (152 ms – 172 ms) | **144 ms** (140 ms – 152 ms) | worse than both |
| `home-images` | x86-64 | **184 ms** (180 ms – 212 ms) | **124 ms** (116 ms – 136 ms) | **104 ms** (100 ms – 112 ms) | worse than both |
| `home-images` | arm64 | **248 ms** (240 ms – 260 ms) | **160 ms** (148 ms – 176 ms) | **148 ms** (140 ms – 156 ms) | worse than both |
| `dir` | x86-64 | **180 ms** (172 ms – 208 ms) | **148 ms** (144 ms – 184 ms) | **176 ms** (172 ms – 200 ms) | no clear difference |
| `dir` | arm64 | **272 ms** (264 ms – 296 ms) | **216 ms** (208 ms – 232 ms) | **200 ms** (192 ms – 216 ms) | worse than both |
| `dir-many` | x86-64 | **180 ms** (168 ms – 188 ms) | **340 ms** (332 ms – 364 ms) | **132 ms** (100 ms – 136 ms) | better than Forgejo, worse than Gitea |
| `dir-many` | arm64 | **272 ms** (252 ms – 288 ms) | **484 ms** (472 ms – 500 ms) | **160 ms** (136 ms – 184 ms) | better than Forgejo, worse than Gitea |
| `file` | x86-64 | **184 ms** (180 ms – 200 ms) | **208 ms** (196 ms – 276 ms) | **252 ms** (236 ms – 260 ms) | no clear difference to Forgejo, better than Gitea |
| `file` | arm64 | **268 ms** (244 ms – 292 ms) | **332 ms** (316 ms – 344 ms) | **324 ms** (324 ms – 344 ms) | better than both |
| `history` | x86-64 | **180 ms** (176 ms – 208 ms) | **120 ms** (112 ms – 120 ms) | **100 ms** (100 ms – 124 ms) | worse than both |
| `history` | arm64 | **280 ms** (276 ms – 296 ms) | **168 ms** (156 ms – 188 ms) | **136 ms** (128 ms – 140 ms) | worse than both |
| `history-file` | x86-64 | **192 ms** (188 ms – 216 ms) | **480 ms** (460 ms – 500 ms) | **456 ms** (452 ms – 460 ms) | better than both |
| `history-file` | arm64 | **308 ms** (284 ms – 328 ms) | **480 ms** (472 ms – 520 ms) | **496 ms** (472 ms – 508 ms) | better than both |
| `diff` | x86-64 | **176 ms** (172 ms – 196 ms) | **140 ms** (124 ms – 144 ms) | **84.0 ms** (80.0 ms – 136 ms) | worse than both |
| `diff` | arm64 | **268 ms** (240 ms – 272 ms) | **128 ms** (116 ms – 140 ms) | **120 ms** (108 ms – 136 ms) | worse than both |
| `blame` | x86-64 | **164 ms** (160 ms – 188 ms) | **624 ms** (604 ms – 732 ms) | **580 ms** (560 ms – 668 ms) | better than both |
| `blame` | arm64 | **236 ms** (232 ms – 256 ms) | **800 ms** (760 ms – 812 ms) | **676 ms** (656 ms – 684 ms) | better than both |
<!-- end -->

The first visit again, with a Blood Source that keeps nothing in memory:

<!-- table visit-first-nocache -->
| First visit, first screen, nothing kept in memory |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home` | x86-64 | **187 ms** (186 ms – 207 ms) | **171 ms** (147 ms – 219 ms) | **182 ms** (172 ms – 223 ms) | no clear difference |
| `home` | arm64 | **282 ms** (263 ms – 295 ms) | **236 ms** (224 ms – 240 ms) | **216 ms** (202 ms – 227 ms) | worse than both |
| `home-small` | x86-64 | **143 ms** (136 ms – 162 ms) | **124 ms** (98.8 ms – 143 ms) | **87.9 ms** (80.5 ms – 126 ms) | no clear difference to Forgejo, worse than Gitea |
| `home-small` | arm64 | **214 ms** (195 ms – 228 ms) | **172 ms** (170 ms – 186 ms) | **118 ms** (114 ms – 178 ms) | worse than both |
| `home-images` | x86-64 | **138 ms** (136 ms – 160 ms) | **138 ms** (126 ms – 141 ms) | **85.6 ms** (75.7 ms – 106 ms) | no clear difference to Forgejo, worse than Gitea |
| `home-images` | arm64 | **205 ms** (203 ms – 234 ms) | **184 ms** (139 ms – 186 ms) | **134 ms** (125 ms – 137 ms) | worse than both |
| `dir` | x86-64 | **190 ms** (188 ms – 198 ms) | **160 ms** (152 ms – 213 ms) | **198 ms** (185 ms – 214 ms) | no clear difference |
| `dir` | arm64 | **278 ms** (260 ms – 290 ms) | **234 ms** (223 ms – 260 ms) | **230 ms** (218 ms – 238 ms) | no clear difference to Forgejo, worse than Gitea |
| `dir-many` | x86-64 | **164 ms** (161 ms – 169 ms) | **346 ms** (343 ms – 384 ms) | **159 ms** (132 ms – 171 ms) | better than Forgejo, no clear difference to Gitea |
| `dir-many` | arm64 | **258 ms** (247 ms – 265 ms) | **527 ms** (512 ms – 541 ms) | too noisy | better than Forgejo |
| `file` | x86-64 | **164 ms** (158 ms – 184 ms) | **249 ms** (233 ms – 341 ms) | **291 ms** (274 ms – 300 ms) | better than both |
| `file` | arm64 | **248 ms** (246 ms – 298 ms) | **411 ms** (302 ms – 435 ms) | **395 ms** (388 ms – 407 ms) | better than both |
| `history` | x86-64 | **180 ms** (173 ms – 184 ms) | **114 ms** (105 ms – 127 ms) | **111 ms** (106 ms – 117 ms) | worse than both |
| `history` | arm64 | **284 ms** (264 ms – 291 ms) | **173 ms** (158 ms – 200 ms) | **157 ms** (136 ms – 161 ms) | worse than both |
| `history-file` | x86-64 | **191 ms** (185 ms – 202 ms) | **473 ms** (455 ms – 502 ms) | **470 ms** (466 ms – 473 ms) | better than both |
| `history-file` | arm64 | **308 ms** (287 ms – 367 ms) | **493 ms** (483 ms – 530 ms) | **513 ms** (482 ms – 528 ms) | better than both |
| `diff` | x86-64 | **166 ms** (161 ms – 173 ms) | **199 ms** (189 ms – 225 ms) | **160 ms** (156 ms – 164 ms) | better than Forgejo, no clear difference to Gitea |
| `diff` | arm64 | **247 ms** (226 ms – 248 ms) | **278 ms** (262 ms – 312 ms) | **254 ms** (227 ms – 269 ms) | better than Forgejo, no clear difference to Gitea |
| `blame` | x86-64 | **174 ms** (166 ms – 190 ms) | **673 ms** (646 ms – 750 ms) | **570 ms** (569 ms – 622 ms) | better than both |
| `blame` | arm64 | **229 ms** (218 ms – 239 ms) | **823 ms** (812 ms – 834 ms) | **650 ms** (629 ms – 654 ms) | better than both |
<!-- end -->

<!-- table visit-complete-nocache -->
| First visit, complete, nothing kept in memory |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home` | x86-64 | **297 ms** (289 ms – 317 ms) | **251 ms** (240 ms – 350 ms) | **402 ms** (391 ms – 483 ms) | no clear difference to Forgejo, better than Gitea |
| `home` | arm64 | **432 ms** (406 ms – 454 ms) | **442 ms** (436 ms – 449 ms) | **822 ms** (795 ms – 841 ms) | no clear difference to Forgejo, better than Gitea |
| `home-small` | x86-64 | **143 ms** (136 ms – 162 ms) | **124 ms** (98.8 ms – 143 ms) | **88.0 ms** (80.5 ms – 126 ms) | no clear difference to Forgejo, worse than Gitea |
| `home-small` | arm64 | **214 ms** (195 ms – 228 ms) | **172 ms** (170 ms – 186 ms) | **118 ms** (114 ms – 178 ms) | worse than both |
| `home-images` | x86-64 | **138 ms** (136 ms – 160 ms) | **138 ms** (126 ms – 141 ms) | **85.6 ms** (75.7 ms – 106 ms) | no clear difference to Forgejo, worse than Gitea |
| `home-images` | arm64 | **205 ms** (203 ms – 234 ms) | **184 ms** (139 ms – 186 ms) | **134 ms** (125 ms – 137 ms) | worse than both |
| `dir` | x86-64 | **397 ms** (393 ms – 400 ms) | **384 ms** (382 ms – 426 ms) | **663 ms** (649 ms – 740 ms) | no clear difference to Forgejo, better than Gitea |
| `dir` | arm64 | **572 ms** (543 ms – 596 ms) | **649 ms** (637 ms – 664 ms) | **1.48 s** (1.47 s – 1.56 s) | better than both |
| `dir-many` | x86-64 | **1.00 s** (996 ms – 1.06 s) | **1.14 s** (1.13 s – 1.27 s) | **2.33 s** (2.30 s – 2.33 s) | better than both |
| `dir-many` | arm64 | **1.41 s** (1.38 s – 1.43 s) | **2.27 s** (2.25 s – 2.30 s) | **5.85 s** (5.70 s – 5.91 s) | better than both |
| `history` | x86-64 | **180 ms** (173 ms – 184 ms) | **125 ms** (112 ms – 160 ms) | **133 ms** (132 ms – 133 ms) | worse than both |
| `history` | arm64 | **284 ms** (264 ms – 291 ms) | **180 ms** (174 ms – 202 ms) | **222 ms** (203 ms – 238 ms) | worse than both |
| `history-file` | x86-64 | **191 ms** (185 ms – 202 ms) | **486 ms** (473 ms – 511 ms) | **493 ms** (490 ms – 498 ms) | better than both |
| `history-file` | arm64 | **308 ms** (287 ms – 367 ms) | **532 ms** (526 ms – 554 ms) | **592 ms** (551 ms – 620 ms) | better than both |
<!-- end -->

The same page again, with what the browser keeps:

<!-- table again-first -->
| Again, first screen |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home` | x86-64 | **108 ms** (104 ms – 118 ms) | **132 ms** (127 ms – 231 ms) | **125 ms** (114 ms – 194 ms) | better than Forgejo, no clear difference to Gitea |
| `home` | arm64 | **175 ms** (147 ms – 184 ms) | **186 ms** (173 ms – 195 ms) | too noisy | no clear difference to Forgejo |
| `home-small` | x86-64 | **67.1 ms** (66.4 ms – 74.1 ms) | **81.8 ms** (72.8 ms – 85.2 ms) | **90.9 ms** (85.7 ms – 93.4 ms) | no clear difference to Forgejo, better than Gitea |
| `home-small` | arm64 | **88.5 ms** (84.8 ms – 99.7 ms) | **101 ms** (99.4 ms – 119 ms) | too noisy | no clear difference to Forgejo |
| `home-images` | x86-64 | **81.7 ms** (79.7 ms – 85.1 ms) | **86.1 ms** (78.2 ms – 98.5 ms) | **90.6 ms** (87.7 ms – 99.6 ms) | no clear difference to Forgejo, better than Gitea |
| `home-images` | arm64 | **108 ms** (83.5 ms – 114 ms) | **126 ms** (119 ms – 130 ms) | too noisy | better than Forgejo |
| `dir` | x86-64 | **114 ms** (109 ms – 128 ms) | **163 ms** (142 ms – 298 ms) | too noisy | better than Forgejo |
| `dir` | arm64 | **170 ms** (146 ms – 181 ms) | too noisy | **180 ms** (175 ms – 522 ms) | no clear difference to Gitea |
| `dir-many` | x86-64 | **109 ms** (108 ms – 121 ms) | too noisy | **216 ms** (174 ms – 855 ms) | better than Gitea |
| `dir-many` | arm64 | **157 ms** (154 ms – 241 ms) | **506 ms** (493 ms – 1.38 s) | **213 ms** (193 ms – 229 ms) | better than Forgejo, no clear difference to Gitea |
| `file` | x86-64 | **99.8 ms** (84.3 ms – 111 ms) | **256 ms** (245 ms – 283 ms) | too noisy | better than Forgejo |
| `file` | arm64 | **128 ms** (117 ms – 159 ms) | **336 ms** (326 ms – 697 ms) | **328 ms** (320 ms – 746 ms) | better than both |
| `history` | x86-64 | **110 ms** (97.9 ms – 126 ms) | **98.9 ms** (62.2 ms – 113 ms) | **106 ms** (92.2 ms – 108 ms) | no clear difference |
| `history` | arm64 | **158 ms** (147 ms – 175 ms) | **129 ms** (127 ms – 171 ms) | **93.2 ms** (88.4 ms – 95.1 ms) | no clear difference to Forgejo, worse than Gitea |
| `history-file` | x86-64 | **119 ms** (104 ms – 125 ms) | **453 ms** (432 ms – 463 ms) | **433 ms** (431 ms – 450 ms) | better than both |
| `history-file` | arm64 | **186 ms** (170 ms – 224 ms) | **479 ms** (425 ms – 534 ms) | **454 ms** (427 ms – 498 ms) | better than both |
| `diff` | x86-64 | **86.2 ms** (73.2 ms – 90.7 ms) | **134 ms** (123 ms – 152 ms) | **151 ms** (125 ms – 163 ms) | better than both |
| `diff` | arm64 | **107 ms** (104 ms – 123 ms) | too noisy | **195 ms** (175 ms – 226 ms) | better than Gitea |
| `blame` | x86-64 | **106 ms** (90.9 ms – 114 ms) | **642 ms** (634 ms – 647 ms) | too noisy | better than Forgejo |
| `blame` | arm64 | **154 ms** (110 ms – 159 ms) | too noisy | too noisy | – |
<!-- end -->

<!-- table again-complete -->
| Again, complete |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home` | x86-64 | **210 ms** (209 ms – 226 ms) | **245 ms** (232 ms – 337 ms) | **398 ms** (381 ms – 432 ms) | better than both |
| `home` | arm64 | **309 ms** (277 ms – 327 ms) | **424 ms** (407 ms – 450 ms) | **886 ms** (763 ms – 918 ms) | better than both |
| `home-small` | x86-64 | **67.1 ms** (66.4 ms – 74.1 ms) | **81.8 ms** (72.8 ms – 85.2 ms) | **90.9 ms** (85.7 ms – 93.4 ms) | no clear difference to Forgejo, better than Gitea |
| `home-small` | arm64 | **88.6 ms** (84.9 ms – 99.7 ms) | **101 ms** (99.4 ms – 119 ms) | **119 ms** (86.4 ms – 135 ms) | no clear difference |
| `home-images` | x86-64 | **81.7 ms** (79.8 ms – 85.1 ms) | **86.1 ms** (78.2 ms – 98.5 ms) | **90.6 ms** (87.7 ms – 99.7 ms) | no clear difference to Forgejo, better than Gitea |
| `home-images` | arm64 | **108 ms** (84.8 ms – 114 ms) | **126 ms** (119 ms – 130 ms) | too noisy | better than Forgejo |
| `dir` | x86-64 | **312 ms** (310 ms – 328 ms) | **464 ms** (427 ms – 547 ms) | **828 ms** (653 ms – 882 ms) | better than both |
| `dir` | arm64 | **429 ms** (396 ms – 462 ms) | **713 ms** (697 ms – 920 ms) | **1.53 s** (1.47 s – 1.82 s) | better than both |
| `dir-many` | x86-64 | **946 ms** (946 ms – 996 ms) | too noisy | **2.27 s** (2.22 s – 2.87 s) | better than Gitea |
| `dir-many` | arm64 | **1.25 s** (1.18 s – 1.30 s) | **2.45 s** (2.28 s – 2.98 s) | **5.90 s** (5.79 s – 6.02 s) | better than both |
| `history` | x86-64 | **110 ms** (97.9 ms – 126 ms) | **100 ms** (95.8 ms – 113 ms) | **141 ms** (126 ms – 150 ms) | no clear difference to Forgejo, better than Gitea |
| `history` | arm64 | **158 ms** (147 ms – 175 ms) | **159 ms** (155 ms – 171 ms) | **204 ms** (183 ms – 223 ms) | no clear difference to Forgejo, better than Gitea |
| `history-file` | x86-64 | **119 ms** (104 ms – 125 ms) | **457 ms** (452 ms – 463 ms) | **482 ms** (481 ms – 492 ms) | better than both |
| `history-file` | arm64 | **186 ms** (170 ms – 224 ms) | **512 ms** (495 ms – 534 ms) | **546 ms** (513 ms – 627 ms) | better than both |
<!-- end -->

The very first page of a server that nobody ever asked for one:

<!-- table after-start -->
| First page after a start |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home`, first screen | x86-64 | **198 ms** (179 ms – 204 ms) | **1.22 s** (1.20 s – 1.23 s) | **1.24 s** (1.22 s – 1.27 s) | better than both |
| `home`, first screen | arm64 | **280 ms** (278 ms – 284 ms) | **1.27 s** (1.26 s – 1.29 s) | **1.30 s** (1.27 s – 1.31 s) | better than both |
| `home`, complete | x86-64 | **304 ms** (287 ms – 317 ms) | **3.40 s** (3.31 s – 6.33 s) | **3.60 s** (3.58 s – 3.79 s) | better than both |
| `home`, complete | arm64 | **428 ms** (418 ms – 444 ms) | **6.25 s** (6.22 s – 6.31 s) | **7.13 s** (7.01 s – 7.24 s) | better than both |
<!-- end -->

<!-- table travels -->
| What travels |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home`, first visit: requests | x86-64 | **36** | **11** | **13** | worse than both |
| `home`, first visit: requests | arm64 | **36** | **11** | **13** | worse than both |
| `home`, first visit: bytes | x86-64 | **238 KB** | **1.15 MB** (1.15 MB – 1.15 MB) | **876 KB** (876 KB – 876 KB) | better than both |
| `home`, first visit: bytes | arm64 | **238 KB** | **1.15 MB** (1.15 MB – 1.15 MB) | **876 KB** | better than both |
| `home`, again: requests | x86-64 | **3** | **2** | **1** | worse than both |
| `home`, again: requests | arm64 | **3** | **2** | **1** | worse than both |
| `home`, again: bytes | x86-64 | **1.62 KB** | **760 KB** (760 KB – 760 KB) | **577 KB** | better than both |
| `home`, again: bytes | arm64 | **1.62 KB** | **760 KB** (760 KB – 760 KB) | **577 KB** (577 KB – 577 KB) | better than both |
| `home-images`, first visit: requests | x86-64 | **60** | **33** | **37** | worse than both |
| `home-images`, first visit: requests | arm64 | **60** | **33** | **37** | worse than both |
| `home-images`, first visit: bytes | x86-64 | **4.94 MB** | **5.18 MB** | **5.09 MB** (5.09 MB – 5.09 MB) | no clear difference |
| `home-images`, first visit: bytes | arm64 | **4.94 MB** | **5.18 MB** | **5.09 MB** | no clear difference |
| `home-images`, again: requests | x86-64 | **27** | **1** | **1** | worse than both |
| `home-images`, again: requests | arm64 | **27** | **1** | **1** | worse than both |
| `home-images`, again: bytes | x86-64 | **8.83 KB** | **51.5 KB** | **55.8 KB** | better than both |
| `home-images`, again: bytes | arm64 | **8.83 KB** | **51.5 KB** | **55.8 KB** | better than both |
| `dir`, first visit: requests | x86-64 | **35** | **9** | **14** | worse than both |
| `dir`, first visit: requests | arm64 | **35** | **9** | **14** | worse than both |
| `dir`, first visit: bytes | x86-64 | **261 KB** | **2.03 MB** | **2.01 MB** (2.01 MB – 2.01 MB) | better than both |
| `dir`, first visit: bytes | arm64 | **261 KB** | **2.03 MB** | **2.01 MB** (2.01 MB – 2.01 MB) | better than both |
| `dir`, again: requests | x86-64 | **3** | **1** | **2** | worse than both |
| `dir`, again: requests | arm64 | **3** | **1** | **2** | worse than both |
| `dir`, again: bytes | x86-64 | **1.64 KB** | **1.65 MB** | **1.72 MB** (1.72 MB – 1.72 MB) | better than both |
| `dir`, again: bytes | arm64 | **1.64 KB** | **1.65 MB** (1.65 MB – 1.65 MB) | **1.72 MB** (1.72 MB – 1.72 MB) | better than both |
| `file`, first visit: requests | x86-64 | **47** | **9** | **14** | worse than both |
| `file`, first visit: requests | arm64 | **47** | **9** | **14** | worse than both |
| `file`, first visit: bytes | x86-64 | **265 KB** | **1.17 MB** (1.17 MB – 1.17 MB) | **1.21 MB** (1.21 MB – 1.21 MB) | better than both |
| `file`, first visit: bytes | arm64 | **265 KB** | **1.17 MB** | **1.21 MB** (1.21 MB – 1.21 MB) | better than both |
| `file`, again: requests | x86-64 | **4** | **1** | **2** | worse than both |
| `file`, again: requests | arm64 | **4** | **1** | **2** | worse than both |
| `file`, again: bytes | x86-64 | **1.98 KB** | **780 KB** (780 KB – 780 KB) | **911 KB** (911 KB – 911 KB) | better than both |
| `file`, again: bytes | arm64 | **1.98 KB** | **780 KB** | **911 KB** (911 KB – 911 KB) | better than both |
| `diff`, first visit: requests | x86-64 | **42** | **9** | **11** | worse than both |
| `diff`, first visit: requests | arm64 | **42** | **9** | **11** | worse than both |
| `diff`, first visit: bytes | x86-64 | **220 KB** | **553 KB** | **473 KB** | better than both |
| `diff`, first visit: bytes | arm64 | **220 KB** | **553 KB** | **473 KB** | better than both |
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
| `home`, Git 2.54.1 | x86-64 | **17.0 ms** (16.0 ms – 17.2 ms) |
| `home`, Git 2.54.1 | arm64 | **19.3 ms** (19.1 ms – 20.0 ms) |
| `dir`, Git 2.54.1 | x86-64 | **18.0 ms** (17.5 ms – 19.9 ms) |
| `dir`, Git 2.54.1 | arm64 | **21.5 ms** (21.2 ms – 21.7 ms) |

| Server time, nothing kept in memory |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home`, Git 2.47.3 | x86-64 | **16.5 ms** (15.9 ms – 17.5 ms) | **78.5 ms** (76.9 ms – 80.9 ms) | **63.7 ms** (61.2 ms – 65.4 ms) | better than both |
| `home`, Git 2.47.3 | arm64 | **19.4 ms** (19.2 ms – 19.5 ms) | **124 ms** (122 ms – 126 ms) | **93.1 ms** (92.4 ms – 94.1 ms) | better than both |
| `dir`, Git 2.47.3 | x86-64 | **18.0 ms** (17.4 ms – 18.9 ms) | **117 ms** (111 ms – 118 ms) | **170 ms** (168 ms – 184 ms) | better than both |
| `dir`, Git 2.47.3 | arm64 | **21.0 ms** (20.8 ms – 21.3 ms) | **192 ms** (188 ms – 195 ms) | **229 ms** (228 ms – 237 ms) | better than both |
<!-- end -->

## Many at once

16 connections for 10 seconds, each asking for one page view after the other, from a mix of 9 pages, on a warm server:

<!-- table load-mixed -->
| 16 at once |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| Page views per second | x86-64 | **753** (729 – 799) | **9.13** (8.37 – 9.30) | **8.75** (8.14 – 9.05) | better than both |
| Page views per second | arm64 | **997** (982 – 1,022) | **13.5** (13.2 – 13.6) | **12.8** (12.7 – 13.1) | better than both |
| Median | x86-64 | **6.24 ms** (5.83 ms – 6.43 ms) | **949 ms** (827 ms – 973 ms) | **1.68 s** (1.66 s – 1.96 s) | better than both |
| Median | arm64 | **5.33 ms** (5.20 ms – 5.44 ms) | **544 ms** (528 ms – 566 ms) | **1.19 s** (1.13 s – 1.22 s) | better than both |
| 95% | x86-64 | **61.3 ms** (57.5 ms – 63.0 ms) | **5.11 s** (4.72 s – 5.43 s) | **4.26 s** (3.54 s – 4.42 s) | better than both |
| 95% | arm64 | **45.2 ms** (43.9 ms – 45.8 ms) | **3.31 s** (3.20 s – 3.34 s) | **2.78 s** (2.68 s – 2.82 s) | better than both |
| 99% | x86-64 | **68.9 ms** (65.0 ms – 70.6 ms) | **5.39 s** (5.19 s – 6.01 s) | **5.50 s** (4.16 s – 7.36 s) | better than both |
| 99% | arm64 | **51.3 ms** (50.0 ms – 52.1 ms) | **3.63 s** (3.58 s – 3.70 s) | **3.33 s** (3.10 s – 3.47 s) | better than both |
| CPU for each page view | x86-64 | **2.50 ms** (2.36 ms – 2.58 ms) | **210 ms** (206 ms – 229 ms) | **217 ms** (212 ms – 235 ms) | better than both |
| CPU for each page view | arm64 | **1.71 ms** (1.67 ms – 1.74 ms) | **141 ms** (139 ms – 143 ms) | **146 ms** (143 ms – 147 ms) | better than both |
<!-- end -->

<!-- table load-mixed-nocache -->
| 16 at once, nothing kept in memory |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| Page views per second | x86-64 | **19.2** (17.0 – 20.0) | **9.13** (8.37 – 9.30) | **8.75** (8.14 – 9.05) | better than both |
| Page views per second | arm64 | **28.8** (28.6 – 29.5) | **13.5** (13.2 – 13.6) | **12.8** (12.7 – 13.1) | better than both |
| Median | x86-64 | **412 ms** (369 ms – 462 ms) | **949 ms** (827 ms – 973 ms) | **1.68 s** (1.66 s – 1.96 s) | better than both |
| Median | arm64 | **258 ms** (251 ms – 266 ms) | **544 ms** (528 ms – 566 ms) | **1.19 s** (1.13 s – 1.22 s) | better than both |
| 95% | x86-64 | **2.23 s** (1.98 s – 2.72 s) | **5.11 s** (4.72 s – 5.43 s) | **4.26 s** (3.54 s – 4.42 s) | better than both |
| 95% | arm64 | **1.34 s** (1.16 s – 1.44 s) | **3.31 s** (3.20 s – 3.34 s) | **2.78 s** (2.68 s – 2.82 s) | better than both |
| 99% | x86-64 | **6.11 s** (5.95 s – 6.57 s) | **5.39 s** (5.19 s – 6.01 s) | **5.50 s** (4.16 s – 7.36 s) | no clear difference |
| 99% | arm64 | **4.26 s** (4.12 s – 4.38 s) | **3.63 s** (3.58 s – 3.70 s) | **3.33 s** (3.10 s – 3.47 s) | worse than both |
| CPU for each page view | x86-64 | **104 ms** (99.7 ms – 118 ms) | **210 ms** (206 ms – 229 ms) | **217 ms** (212 ms – 235 ms) | better than both |
| CPU for each page view | arm64 | **69.1 ms** (67.1 ms – 69.3 ms) | **141 ms** (139 ms – 143 ms) | **146 ms** (143 ms – 147 ms) | better than both |
<!-- end -->

Slow servers get through few views, so it matters that all were asked for the same mix. Every 20 views have it, and this is what was really asked for:

<!-- table mix -->
| Views of each page |  | All rounds | `home` | `home-small` | `file` | `history` | `diff` | `dir` | `history-file` | `blame` | `home-images` |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Planned |  |  | 20% | 20% | 20% | 10% | 10% | 5% | 5% | 5% | 5% |
| Blood Source | x86-64 | 37,816 | 20.0% | 20.0% | 20.0% | 10.0% | 10.0% | 5.0% | 5.0% | 5.0% | 5.0% |
| Forgejo | x86-64 | 503 | 20.1% | 19.7% | 19.9% | 10.1% | 9.5% | 5.6% | 5.0% | 5.2% | 5.0% |
| Gitea | x86-64 | 481 | 20.4% | 20.0% | 20.2% | 9.6% | 9.6% | 5.4% | 5.2% | 4.8% | 5.0% |
| Blood Source, nothing kept in memory | x86-64 | 1,132 | 19.8% | 20.3% | 20.3% | 10.1% | 10.0% | 4.9% | 4.9% | 4.8% | 5.0% |
| Blood Source | arm64 | 50,098 | 20.0% | 20.0% | 20.0% | 10.0% | 10.0% | 5.0% | 5.0% | 5.0% | 5.0% |
| Forgejo | arm64 | 737 | 21.2% | 19.7% | 19.0% | 9.5% | 9.8% | 5.4% | 4.7% | 5.3% | 5.4% |
| Gitea | arm64 | 699 | 20.2% | 20.2% | 19.6% | 10.0% | 10.0% | 5.0% | 5.0% | 5.0% | 5.0% |
| Blood Source, nothing kept in memory | arm64 | 1,646 | 20.0% | 20.0% | 19.7% | 10.3% | 9.7% | 5.1% | 5.0% | 5.2% | 5.0% |
<!-- end -->

The same with files and commits that nobody asked for before:

<!-- table load-once -->
| 16 at once, every page once |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| Page views per second | x86-64 | **87.4** (86.6 – 87.5) | **17.4** (17.3 – 17.5) | **11.3** (11.3 – 11.4) | better than both |
| Page views per second | arm64 | **127** (124 – 131) | **26.3** (25.7 – 26.6) | **17.0** (16.9 – 17.3) | better than both |
| Median | x86-64 | **169 ms** (167 ms – 173 ms) | **788 ms** (781 ms – 807 ms) | **1.27 s** (1.24 s – 1.29 s) | better than both |
| Median | arm64 | **114 ms** (110 ms – 117 ms) | **511 ms** (506 ms – 526 ms) | **856 ms** (833 ms – 866 ms) | better than both |
| 95% | x86-64 | **316 ms** (307 ms – 334 ms) | **1.70 s** (1.61 s – 1.73 s) | **2.56 s** (2.33 s – 2.68 s) | better than both |
| 95% | arm64 | **225 ms** (221 ms – 243 ms) | **1.06 s** (1.05 s – 1.09 s) | **1.63 s** (1.56 s – 1.68 s) | better than both |
| 99% | x86-64 | **460 ms** (431 ms – 513 ms) | **2.75 s** (2.66 s – 2.83 s) | **3.35 s** (3.07 s – 3.58 s) | better than both |
| 99% | arm64 | **326 ms** (323 ms – 349 ms) | **1.76 s** (1.69 s – 1.87 s) | **2.34 s** (2.21 s – 2.44 s) | better than both |
| CPU for each page view | x86-64 | **22.8 ms** (22.8 ms – 23.1 ms) | **110 ms** (109 ms – 111 ms) | **165 ms** (163 ms – 166 ms) | better than both |
| CPU for each page view | arm64 | **15.7 ms** (15.2 ms – 16.0 ms) | **70.6 ms** (69.8 ms – 71.1 ms) | **105 ms** (103 ms – 106 ms) | better than both |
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

- the mixed load, x86-64, default settings: 0 of 37,816 page views
- the mixed load, x86-64, nothing kept in memory: 373 of 1,132 page views
- the mixed load, arm64, default settings: 0 of 50,098 page views
- the mixed load, arm64, nothing kept in memory: 347 of 1,646 page views
- every page once, x86-64, default settings: 0 of 4,407 page views
- every page once, arm64, default settings: 0 of 6,419 page views
<!-- end -->

<!-- table limits -->
- x86-64, `clone`, Blood Source: the client used 91% of its processors, so the server could have done more.
- x86-64, `clone`, Forgejo: the client used 91% of its processors, so the server could have done more.
- x86-64, `clone`, Gitea: the client used 90% of its processors, so the server could have done more.
- x86-64, `clone-ssh`, Blood Source: the client used 91% of its processors, so the server could have done more.
- x86-64, `clone-ssh`, Forgejo: the client used 91% of its processors, so the server could have done more.
- x86-64, `clone-ssh`, Gitea: the client used 91% of its processors, so the server could have done more.
- arm64, `clone`, Blood Source: the client used 85% of its processors, so the server could have done more.
- arm64, `clone`, Forgejo: the client used 85% of its processors, so the server could have done more.
- arm64, `clone`, Gitea: the client used 85% of its processors, so the server could have done more.
- arm64, `clone-ssh`, Blood Source: the client used 86% of its processors, so the server could have done more.
- arm64, `clone-ssh`, Forgejo: the client used 86% of its processors, so the server could have done more.
- arm64, `clone-ssh`, Gitea: the client used 86% of its processors, so the server could have done more.
<!-- end -->

## Git

The client is the same Git 2.54.1, on processors of its own, over the network of the machine itself. In the large clones the client used 85% to 91% of its processors, so their times say little about the servers. The CPU time of the server says more.

<!-- table git-time -->
| Time |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `clone` | x86-64 | **31.1 s** (31.0 s – 31.1 s) | **31.0 s** (31.0 s – 31.0 s) | **31.1 s** (31.0 s – 31.1 s) | no clear difference |
| `clone` | arm64 | **14.7 s** (14.7 s – 14.7 s) | **14.7 s** (14.7 s – 14.7 s) | **14.7 s** (14.7 s – 14.7 s) | no clear difference |
| `clone-ssh` | x86-64 | **31.4 s** (31.3 s – 31.4 s) | **31.4 s** (31.4 s – 31.5 s) | **31.4 s** (31.4 s – 31.5 s) | no clear difference |
| `clone-ssh` | arm64 | **14.8 s** (14.8 s – 14.8 s) | **14.8 s** (14.8 s – 14.9 s) | **14.8 s** (14.8 s – 14.9 s) | no clear difference |
| `shallow` | x86-64 | **1.95 s** (1.95 s – 1.96 s) | **1.96 s** (1.95 s – 1.96 s) | **1.96 s** (1.95 s – 1.96 s) | no clear difference |
| `shallow` | arm64 | **1.32 s** (1.31 s – 1.32 s) | **1.32 s** (1.31 s – 1.32 s) | **1.32 s** (1.31 s – 1.32 s) | no clear difference |
| `clone-small` | x86-64 | **35.4 ms** (35.4 ms – 35.8 ms) | **40.9 ms** (39.9 ms – 41.0 ms) | **39.7 ms** (39.6 ms – 40.9 ms) | better than both |
| `clone-small` | arm64 | **19.8 ms** (19.6 ms – 20.2 ms) | **22.1 ms** (21.7 ms – 22.7 ms) | **22.4 ms** (20.9 ms – 22.9 ms) | better than both |
| `clone-small-ssh` | x86-64 | **113 ms** (113 ms – 114 ms) | **198 ms** (196 ms – 199 ms) | **184 ms** (183 ms – 184 ms) | better than both |
| `clone-small-ssh` | arm64 | **91.9 ms** (90.9 ms – 98.2 ms) | **137 ms** (135 ms – 139 ms) | **132 ms** (131 ms – 134 ms) | better than both |
| `clone-images` | x86-64 | **628 ms** (619 ms – 630 ms) | **635 ms** (631 ms – 641 ms) | **633 ms** (625 ms – 640 ms) | no clear difference |
| `clone-images` | arm64 | **331 ms** (331 ms – 332 ms) | **334 ms** (333 ms – 334 ms) | **334 ms** (334 ms – 357 ms) | no clear difference |
| 8 × `shallow` at once | x86-64 | **12.8 s** (12.8 s – 12.8 s) | **12.9 s** (12.8 s – 12.9 s) | **12.8 s** (12.8 s – 12.9 s) | no clear difference |
| 8 × `shallow` at once | arm64 | **7.05 s** (7.03 s – 7.06 s) | **7.06 s** (6.92 s – 7.07 s) | **7.05 s** (7.04 s – 7.10 s) | no clear difference |
| `push` | x86-64 | **43.6 ms** (42.9 ms – 47.1 ms) | **357 ms** (354 ms – 365 ms) | **339 ms** (328 ms – 340 ms) | better than both |
| `push` | arm64 | **41.1 ms** (40.5 ms – 42.6 ms) | **286 ms** (283 ms – 291 ms) | **255 ms** (253 ms – 258 ms) | better than both |
| `push-ssh` | x86-64 | **118 ms** (118 ms – 120 ms) | **506 ms** (505 ms – 512 ms) | **461 ms** (444 ms – 469 ms) | better than both |
| `push-ssh` | arm64 | **110 ms** (107 ms – 111 ms) | **414 ms** (407 ms – 426 ms) | **381 ms** (378 ms – 389 ms) | better than both |
| `fetch` | x86-64 | **24.4 ms** (24.1 ms – 24.8 ms) | **30.0 ms** (29.5 ms – 31.5 ms) | **29.7 ms** (28.4 ms – 30.0 ms) | better than both |
| `fetch` | arm64 | **22.9 ms** (22.4 ms – 23.5 ms) | **26.8 ms** (26.2 ms – 27.6 ms) | **26.3 ms** (25.6 ms – 27.2 ms) | better than both |
| `fetch-ssh` | x86-64 | **101 ms** (100 ms – 102 ms) | **197 ms** (194 ms – 198 ms) | **199 ms** (194 ms – 202 ms) | better than both |
| `fetch-ssh` | arm64 | **92.0 ms** (90.7 ms – 93.0 ms) | **166 ms** (164 ms – 173 ms) | **167 ms** (165 ms – 171 ms) | better than both |
| `push-first` | x86-64 | **34.3 s** (34.1 s – 34.7 s) | **34.6 s** (34.4 s – 34.9 s) | **34.5 s** (34.5 s – 34.7 s) | no clear difference |
| `push-first` | arm64 | **32.1 s** (31.9 s – 32.2 s) | **32.3 s** (31.9 s – 32.4 s) | **32.3 s** (32.1 s – 32.4 s) | no clear difference |
<!-- end -->

**How much faster a small push is depends on the disk.** Blood Source answers a push only when the disk has confirmed that it is written. On a slower disk its pushes take longer, and the ratio to the two others shrinks. This is how long one such write took on the machines of the table above:

<!-- table disk-sync -->
| Machine of the pushes | One confirmed write of 4 KB |
|---|---|
| x86-64 | 0.30 ms |
| arm64 | 0.17 ms |
<!-- end -->

CPU time and bytes of a small push come from 30 pushes in a row, which nobody fetched. In the table above pushes and fetches take turns, so the CPU time of a fetch was not separated and is not given.

<!-- table git-cpu -->
| CPU time of the server |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `clone` | x86-64 | **1.54 s** (1.52 s – 1.63 s) | **1.75 s** (1.74 s – 1.77 s) | **1.76 s** (1.74 s – 1.78 s) | better than both |
| `clone` | arm64 | **847 ms** (845 ms – 858 ms) | **858 ms** (849 ms – 865 ms) | **853 ms** (849 ms – 885 ms) | no clear difference |
| `clone-ssh` | x86-64 | **2.82 s** (2.73 s – 2.90 s) | **2.55 s** (2.53 s – 2.62 s) | **2.56 s** (2.51 s – 2.62 s) | worse than both |
| `clone-ssh` | arm64 | **1.38 s** (1.37 s – 1.40 s) | **1.25 s** (1.25 s – 1.26 s) | **1.24 s** (1.24 s – 1.25 s) | no clear difference to Forgejo, worse than Gitea |
| `shallow` | x86-64 | **2.56 s** (2.56 s – 2.57 s) | **2.58 s** (2.58 s – 2.58 s) | **2.58 s** (2.57 s – 2.58 s) | no clear difference |
| `shallow` | arm64 | **1.66 s** (1.66 s – 1.67 s) | **1.66 s** (1.66 s – 1.67 s) | **1.67 s** (1.67 s – 1.67 s) | no clear difference |
| `clone-small` | x86-64 | **9.64 ms** (9.48 ms – 9.67 ms) | **15.7 ms** (15.0 ms – 15.9 ms) | **14.4 ms** (13.8 ms – 15.1 ms) | better than both |
| `clone-small` | arm64 | **5.38 ms** (5.17 ms – 5.45 ms) | **7.10 ms** (6.91 ms – 7.17 ms) | **7.05 ms** (6.62 ms – 12.6 ms) | better than both |
| `clone-small-ssh` | x86-64 | **38.4 ms** (37.8 ms – 39.1 ms) | **155 ms** (154 ms – 159 ms) | **135 ms** (132 ms – 136 ms) | better than both |
| `clone-small-ssh` | arm64 | **24.8 ms** (23.8 ms – 28.8 ms) | **83.9 ms** (83.3 ms – 87.0 ms) | **77.1 ms** (75.1 ms – 77.6 ms) | better than both |
| `clone-images` | x86-64 | **292 ms** (287 ms – 294 ms) | **344 ms** (338 ms – 345 ms) | **341 ms** (340 ms – 347 ms) | better than both |
| `clone-images` | arm64 | **160 ms** (160 ms – 160 ms) | **167 ms** (165 ms – 168 ms) | **167 ms** (166 ms – 190 ms) | no clear difference |
| 8 × `shallow` at once | x86-64 | **24.6 s** (24.5 s – 24.6 s) | **24.7 s** (24.7 s – 24.9 s) | **24.7 s** (24.6 s – 24.7 s) | no clear difference |
| 8 × `shallow` at once | arm64 | **13.6 s** (13.5 s – 13.6 s) | **13.6 s** (13.6 s – 13.7 s) | **13.6 s** (13.6 s – 13.7 s) | no clear difference |
| `push-first` | x86-64 | **52.9 s** (52.7 s – 53.0 s) | **60.4 s** (60.3 s – 60.4 s) | **59.8 s** (59.7 s – 59.8 s) | better than both |
| `push-first` | arm64 | **42.2 s** (42.1 s – 42.4 s) | **48.5 s** (42.0 s – 49.3 s) | **47.7 s** (47.6 s – 47.8 s) | no clear difference to Forgejo, better than Gitea |
| each of 30 small pushes in a row | x86-64 | **30.0 ms** (29.6 ms – 31.8 ms) | **484 ms** (479 ms – 487 ms) | **449 ms** (433 ms – 457 ms) | better than both |
| each of 30 small pushes in a row | arm64 | **27.1 ms** (26.6 ms – 28.9 ms) | **352 ms** (345 ms – 356 ms) | **312 ms** (307 ms – 313 ms) | better than both |
<!-- end -->

<!-- table git-disk -->
| Written to disk |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `push-first` | x86-64 | **334 MB** | **330 MB** | **325 MB** | no clear difference |
| `push-first` | arm64 | **335 MB** | **331 MB** (331 MB – 331 MB) | **326 MB** | no clear difference |
| each of 30 small pushes in a row | x86-64 | **98.0 KB** (97.9 KB – 98.7 KB) | **26.5 KB** (22.5 KB – 26.5 KB) | **29.8 KB** | worse than both |
| each of 30 small pushes in a row | arm64 | **97.3 KB** (96.4 KB – 98.0 KB) | **26.6 KB** (22.7 KB – 26.6 KB) | **29.8 KB** | worse than both |
<!-- end -->

<!-- table git-memory -->
| Allocated memory, highest |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `push-first` | x86-64 | **159 MB** (145 MB – 161 MB) | **265 MB** (254 MB – 269 MB) | **249 MB** (239 MB – 254 MB) | better than both |
| `push-first` | arm64 | **161 MB** (161 MB – 161 MB) | **260 MB** (259 MB – 269 MB) | **248 MB** (242 MB – 254 MB) | better than both |
| 8 × `shallow` at once | x86-64 | **477 MB** (464 MB – 488 MB) | **569 MB** (547 MB – 590 MB) | **562 MB** (554 MB – 566 MB) | better than both |
| 8 × `shallow` at once | arm64 | **453 MB** (452 MB – 456 MB) | **543 MB** (541 MB – 543 MB) | **539 MB** (536 MB – 545 MB) | better than both |
<!-- end -->

### With `core.fsync=all` and `core.fsyncMethod=fsync`

Blood Source sets both for Git. Forgejo and Gitea leave this to Git's default, which syncs packs, but neither loose objects nor refs. Here both settings were made for them too. That makes Git the same for all three. It does not say that the programs sync the same: what each does with its database and its other files was not looked at.

<!-- table durable -->
| With `core.fsync=all`, `core.fsyncMethod=fsync` |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `push`: time | x86-64 | **43.6 ms** (42.9 ms – 47.1 ms) | **357 ms** (353 ms – 359 ms) | **332 ms** (329 ms – 345 ms) | better than both |
| `push`: time | arm64 | **41.1 ms** (40.5 ms – 42.6 ms) | **287 ms** (283 ms – 294 ms) | **259 ms** (254 ms – 261 ms) | better than both |
| `push-ssh`: time | x86-64 | **118 ms** (118 ms – 120 ms) | **507 ms** (506 ms – 510 ms) | **453 ms** (450 ms – 457 ms) | better than both |
| `push-ssh`: time | arm64 | **110 ms** (107 ms – 111 ms) | **418 ms** (413 ms – 423 ms) | **387 ms** (378 ms – 391 ms) | better than both |
| each of 30 small pushes in a row: CPU, until settled | x86-64 | **30.0 ms** (29.6 ms – 31.8 ms) | **485 ms** (485 ms – 488 ms) | **436 ms** (435 ms – 439 ms) | better than both |
| each of 30 small pushes in a row: CPU, until settled | arm64 | **27.1 ms** (26.6 ms – 28.9 ms) | **352 ms** (350 ms – 358 ms) | **308 ms** (307 ms – 320 ms) | better than both |
| each of 30 small pushes in a row: written | x86-64 | **98.0 KB** (97.9 KB – 98.7 KB) | **26.5 KB** (26.5 KB – 28.3 KB) | **29.8 KB** | worse than both |
| each of 30 small pushes in a row: written | arm64 | **97.3 KB** (96.4 KB – 98.0 KB) | **26.6 KB** (26.6 KB – 28.1 KB) | **29.8 KB** (29.8 KB – 31.3 KB) | worse than both |
<!-- end -->

### On another disk

How long a small push takes depends on the disk, for Blood Source more than for the others: it waits until everything is written. So the same pushes are also measured on a laptop with an SSD of its own:

<!-- table push-by-hand -->
Not measured yet.
<!-- end -->

### Why a small push costs what it costs

This is an explanation, **not a setting that anybody should use**. For each push, Git runs hooks that the server has put there. Those of Forgejo and Gitea are small scripts that start a shell, and that starts the whole program again: once each before a push, for each branch, and after it. Blood Source has a hook too, which starts its own much smaller program. Here the hooks of Forgejo and Gitea were taken away. They then no longer check whether a branch is protected, and do not notice that something was pushed.

<!-- table hooks -->
| Each of 30 small pushes in a row |  | Blood Source | Forgejo | Forgejo, its hooks taken away | Gitea | Gitea, its hooks taken away |
|---|---|---|---|---|---|---|
| Time | x86-64 | **46.6 ms** (46.4 ms – 48.9 ms) | **364 ms** (358 ms – 373 ms) | **43.0 ms** (41.0 ms – 44.1 ms) | **335 ms** (326 ms – 343 ms) | **34.4 ms** (34.4 ms – 36.5 ms) |
| Time | arm64 | **42.3 ms** (42.1 ms – 45.0 ms) | **292 ms** (289 ms – 296 ms) | **39.1 ms** (38.5 ms – 41.2 ms) | **257 ms** (255 ms – 259 ms) | **33.2 ms** (32.2 ms – 34.6 ms) |
| CPU time of the server, until settled | x86-64 | **30.0 ms** (29.6 ms – 31.8 ms) | **484 ms** (479 ms – 487 ms) | **29.5 ms** (28.1 ms – 29.7 ms) | **449 ms** (433 ms – 457 ms) | **21.3 ms** (19.8 ms – 21.6 ms) |
| CPU time of the server, until settled | arm64 | **27.1 ms** (26.6 ms – 28.9 ms) | **352 ms** (345 ms – 356 ms) | **25.3 ms** (24.3 ms – 25.8 ms) | **312 ms** (307 ms – 313 ms) | **18.9 ms** (18.8 ms – 19.9 ms) |
| The program says its version | x86-64 | **1.17 ms** (1.16 ms – 1.19 ms) | **88.6 ms** (87.7 ms – 90.1 ms) |  | **76.3 ms** (75.4 ms – 77.6 ms) |  |
| The program says its version | arm64 | **0.99 ms** (0.95 ms – 1.02 ms) | **67.1 ms** (66.6 ms – 69.0 ms) |  | **59.8 ms** (59.6 ms – 61.0 ms) |  |
<!-- end -->

**The hooks explain essentially the whole difference.** Without them, a push takes <!--n git/push-row/ms forgejo-nohooks-->43 / 39 ms<!--/--> with Forgejo and <!--n git/push-row/ms gitea-nohooks-->34 / 33 ms<!--/--> with Gitea. Blood Source, with its hook, takes <!--n git/push-row/ms blood-source-->47 / 42 ms<!--/-->: no clear difference to Forgejo then, and slower than Gitea. What costs so much is mostly to start a large program several times: to say its version, it needs <!--n program/version_ms forgejo-->89 / 67 ms<!--/--> and <!--n program/version_ms gitea-->76 / 60 ms<!--/-->, ours <!--n program/version_ms blood-source-->1.2 / 1.0 ms<!--/-->.

Not everything that is left is comparable either. After a push Forgejo and Gitea have more to do than Blood Source: CI, mirrors, the activity of people. All three have protected branches, issues that a commit can close, and webhooks. No repository here has a protected branch or a webhook: Blood Source looks whether there is a rule and notes the event, and nothing is sent.

### What comes later

Blood Source puts the packs of a repository in order by itself after the first push and after every 50. That work is **not in the tables above**, and with it the lower CPU time of `push-first` is gone: <!--n later/push-first-later/cpu_ms blood-source-->63 / 57 s<!--/--> are more than what Forgejo and Gitea used there. Forgejo and Gitea have a timed task for it, which is off by default. Seen once, not five times:

<!-- table later -->
| Blood Source |  | CPU until settled | CPU 90 s later | Written until settled | Written 90 s later |
|---|---|---|---|---|---|
| First push of `git` | x86-64 | 52.6 s | 62.8 s | 334 MB | 355 MB |
| First push of `git` | arm64 | 42.0 s | 56.8 s | 335 MB | 357 MB |
| Each of 50 small pushes | x86-64 | 26.8 ms | 30.1 ms | 99.0 KB | 101 KB |
| Each of 50 small pushes | arm64 | 27.9 ms | 31.4 ms | 96.7 KB | 98.9 KB |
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
| `merge-request` | x86-64 | not yet | **4** | **4** | – |
| `merge-request` | arm64 | not yet | **4** | **4** | – |
| `command-line-create` | x86-64 | **8** | **8** | **7** | no clear difference to Forgejo, worse than Gitea |
| `command-line-create` | arm64 | **8** | **8** | **7** | no clear difference to Forgejo, worse than Gitea |
| `command-line-history` | x86-64 | no command | no command | **1** | – |
| `command-line-history` | arm64 | no command | no command | **1** | – |
| `command-line-merge-request` | x86-64 | not yet | **33** | **11** | – |
| `command-line-merge-request` | arm64 | not yet | **33** | **11** | – |
<!-- end -->

<!-- table agents-bytes -->
| Bytes |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `find-and-read` | x86-64 | **1.29 MB** | **695 KB** | **696 KB** | worse than both |
| `find-and-read` | arm64 | **1.29 MB** | **695 KB** | **696 KB** | worse than both |
| `find-and-read-git` | x86-64 | **182 KB** | **182 KB** | **182 KB** | no clear difference |
| `find-and-read-git` | arm64 | **182 KB** | **182 KB** | **182 KB** | no clear difference |
| `branch-and-diff` | x86-64 | **11.8 KB** | **5.60 KB** | **6.21 KB** | worse than both |
| `branch-and-diff` | arm64 | **11.8 KB** | **5.60 KB** | **6.21 KB** | worse than both |
| `file-history` | x86-64 | **19.0 KB** | **19.3 KB** | **93.8 KB** | no clear difference to Forgejo, better than Gitea |
| `file-history` | arm64 | **19.0 KB** | **19.3 KB** | **93.8 KB** | no clear difference to Forgejo, better than Gitea |
| `private-token` | x86-64 | **1.42 KB** | **1.23 KB** | **3.62 KB** | worse than Forgejo, better than Gitea |
| `private-token` | arm64 | **1.42 KB** | **1.23 KB** | **3.62 KB** | worse than Forgejo, better than Gitea |
| `errors` | x86-64 | **1.96 KB** | **1.69 KB** | **1.40 KB** | worse than both |
| `errors` | arm64 | **1.96 KB** | **1.69 KB** | **1.40 KB** | worse than both |
| `merge-request` | x86-64 | not yet | **8.56 KB** | **8.57 KB** | – |
| `merge-request` | arm64 | not yet | **8.56 KB** | **8.56 KB** | – |
| `command-line-create` | x86-64 | **6.50 KB** | **5.49 KB** | **5.45 KB** | worse than both |
| `command-line-create` | arm64 | **6.50 KB** | **5.61 KB** | **5.45 KB** | worse than both |
| `command-line-history` | x86-64 | no command | no command | **93.8 KB** | – |
| `command-line-history` | arm64 | no command | no command | **93.8 KB** | – |
| `command-line-merge-request` | x86-64 | not yet | **40.4 KB** | **40.3 KB** | – |
| `command-line-merge-request` | arm64 | not yet | **40.4 KB** | **40.3 KB** | – |
<!-- end -->

<!-- table agents-tokens -->
| Tokens |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `find-and-read` | x86-64 | **539,879** | **298,306** | **298,315** | worse than both |
| `find-and-read` | arm64 | **539,879** | **298,306** | **298,315** | worse than both |
| `find-and-read-git` | x86-64 | **520** | **520** | **520** | no clear difference |
| `find-and-read-git` | arm64 | **520** | **520** | **520** | no clear difference |
| `branch-and-diff` | x86-64 | **2,451** | **861** | **854** | worse than both |
| `branch-and-diff` | arm64 | **2,456** | **861** | **854** | worse than both |
| `file-history` | x86-64 | **6,869** | **6,916** | **34,815** | no clear difference to Forgejo, better than Gitea |
| `file-history` | arm64 | **6,869** | **6,916** | **34,815** | no clear difference to Forgejo, better than Gitea |
| `private-token` | x86-64 | **105** | **74** | **789** | worse than Forgejo, better than Gitea |
| `private-token` | arm64 | **105** | **74** | **789** | worse than Forgejo, better than Gitea |
| `errors` | x86-64 | **197** | **190** | **140** | no clear difference to Forgejo, worse than Gitea |
| `errors` | arm64 | **197** | **190** | **140** | no clear difference to Forgejo, worse than Gitea |
| `merge-request` | x86-64 | not yet | **2,487** | **2,514** | – |
| `merge-request` | arm64 | not yet | **2,505** | **2,532** | – |
| `command-line-create` | x86-64 | **143** | **143** | **185** | no clear difference to Forgejo, better than Gitea |
| `command-line-create` | arm64 | **143** | **189** | **185** | better than both |
| `command-line-history` | x86-64 | no command | no command | **398** | – |
| `command-line-history` | arm64 | no command | no command | **398** | – |
| `command-line-merge-request` | x86-64 | not yet | **140** | **173** | – |
| `command-line-merge-request` | arm64 | not yet | **140** | **173** | – |
<!-- end -->

<!-- table agents-time -->
| Time |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `find-and-read` | x86-64 | **39.4 ms** (38.7 ms – 39.8 ms) | **127 ms** (124 ms – 132 ms) | **102 ms** (92.6 ms – 120 ms) | better than both |
| `find-and-read` | arm64 | **39.6 ms** (38.9 ms – 40.0 ms) | **117 ms** (115 ms – 124 ms) | **97.7 ms** (91.7 ms – 128 ms) | better than both |
| `find-and-read-git` | x86-64 | **111 ms** (107 ms – 127 ms) | **113 ms** (110 ms – 118 ms) | too noisy | no clear difference to Forgejo |
| `find-and-read-git` | arm64 | too noisy | **129 ms** (122 ms – 170 ms) | too noisy | – |
| `branch-and-diff` | x86-64 | **145 ms** (141 ms – 148 ms) | **688 ms** (685 ms – 1.01 s) | **595 ms** (547 ms – 607 ms) | better than both |
| `branch-and-diff` | arm64 | **225 ms** (223 ms – 239 ms) | **767 ms** (755 ms – 789 ms) | **661 ms** (654 ms – 683 ms) | better than both |
| `file-history` | x86-64 | **94.0 ms** (92.9 ms – 94.2 ms) | **369 ms** (362 ms – 381 ms) | **423 ms** (420 ms – 425 ms) | better than both |
| `file-history` | arm64 | **89.8 ms** (89.0 ms – 95.5 ms) | **341 ms** (338 ms – 344 ms) | **391 ms** (390 ms – 392 ms) | better than both |
| `private-token` | x86-64 | **6.99 ms** (6.75 ms – 7.15 ms) | **27.0 ms** (22.2 ms – 27.5 ms) | **16.2 ms** (16.1 ms – 16.4 ms) | better than both |
| `private-token` | arm64 | **8.83 ms** (8.76 ms – 9.14 ms) | **21.8 ms** (21.5 ms – 26.4 ms) | **16.9 ms** (16.8 ms – 17.1 ms) | better than both |
| `errors` | x86-64 | **8.49 ms** (8.37 ms – 8.67 ms) | **28.7 ms** (23.5 ms – 30.3 ms) | **13.8 ms** (13.6 ms – 14.3 ms) | better than both |
| `errors` | arm64 | **10.0 ms** (9.65 ms – 10.2 ms) | **23.6 ms** (23.4 ms – 24.7 ms) | **15.3 ms** (15.0 ms – 15.4 ms) | better than both |
| `merge-request` | x86-64 | not yet | **518 ms** (506 ms – 552 ms) | **396 ms** (381 ms – 408 ms) | – |
| `merge-request` | arm64 | not yet | **619 ms** (588 ms – 627 ms) | **455 ms** (440 ms – 465 ms) | – |
| `command-line-create` | x86-64 | too noisy | **689 ms** (644 ms – 717 ms) | **673 ms** (662 ms – 700 ms) | – |
| `command-line-create` | arm64 | **252 ms** (247 ms – 259 ms) | **747 ms** (735 ms – 754 ms) | **741 ms** (722 ms – 771 ms) | better than both |
| `command-line-history` | x86-64 | no command | no command | **503 ms** (499 ms – 509 ms) | – |
| `command-line-history` | arm64 | no command | no command | **504 ms** (470 ms – 526 ms) | – |
| `command-line-merge-request` | x86-64 | not yet | **1.14 s** (1.12 s – 1.45 s) | **643 ms** (637 ms – 662 ms) | – |
| `command-line-merge-request` | arm64 | not yet | **1.17 s** (1.16 s – 1.18 s) | **749 ms** (694 ms – 759 ms) | – |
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

GitHub's machines do not allow this. It is done on a laptop that has nothing else to do, so its numbers stand in no row with those of the other tables.

<!-- table cycles -->
Not measured.
<!-- end -->

With a Blood Source that keeps no answers in memory:

<!-- table cycles-nocache -->
Not measured.
<!-- end -->

Does this fit the rest? The CPU time of the same page views on both machines. The last column should be about the same everywhere:

<!-- table cycles-check -->
Not measured.
<!-- end -->

<!-- table instructions -->
Not measured.
<!-- end -->

## Machines, versions and settings

<!-- table machines -->
| Parts | Processor | Processors, memory | Linux | Begun | Run | Commit | Visits that did not count |
|---|---|---|---|---|---|---|---|
| after-push | Intel(R) Xeon(R) 6975P-C | 4, 15.3 GiB | 7.0.0-1018-aws | 2026-12-27 15:57 UTC | [52133330130](https://github.com/JeffreyVdb/blood-source/actions/runs/52133330130) | `efa962449` | 0 |
| after-push | Neoverse-N2 | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 15:57 UTC | [52133330130](https://github.com/JeffreyVdb/blood-source/actions/runs/52133330130) | `efa962449` | 0 |
| agents | INTEL(R) XEON(R) PLATINUM 8573C | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 15:57 UTC | [52133330130](https://github.com/JeffreyVdb/blood-source/actions/runs/52133330130) | `efa962449` | 0 |
| agents | Neoverse-N2 | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 15:56 UTC | [52133330130](https://github.com/JeffreyVdb/blood-source/actions/runs/52133330130) | `efa962449` | 0 |
| browser | Intel(R) Xeon(R) 6973P-C | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 15:56 UTC | [52133330130](https://github.com/JeffreyVdb/blood-source/actions/runs/52133330130) | `efa962449` | 0 |
| browser | Neoverse-N2 | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 15:57 UTC | [52133330130](https://github.com/JeffreyVdb/blood-source/actions/runs/52133330130) | `efa962449` | 0 |
| clone | AMD EPYC 7763 64-Core Processor | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 15:56 UTC | [52133330130](https://github.com/JeffreyVdb/blood-source/actions/runs/52133330130) | `efa962449` | 0 |
| clone | Neoverse-V3 | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 15:57 UTC | [52133330130](https://github.com/JeffreyVdb/blood-source/actions/runs/52133330130) | `efa962449` | 0 |
| old-git, new-git | AMD EPYC 9V45 96-Core Processor | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 15:57 UTC | [52133330130](https://github.com/JeffreyVdb/blood-source/actions/runs/52133330130) | `efa962449` | 0 |
| old-git, new-git | Neoverse-N2 | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 15:58 UTC | [52133330130](https://github.com/JeffreyVdb/blood-source/actions/runs/52133330130) | `efa962449` | 0 |
| pages | AMD EPYC 7763 64-Core Processor | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 15:57 UTC | [52133330130](https://github.com/JeffreyVdb/blood-source/actions/runs/52133330130) | `efa962449` | 0 |
| pages | Neoverse-N2 | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 16:25 UTC | [52133330130](https://github.com/JeffreyVdb/blood-source/actions/runs/52133330130) | `efa962449` | 0 |
| push | AMD EPYC 7763 64-Core Processor | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 15:56 UTC | [52133330130](https://github.com/JeffreyVdb/blood-source/actions/runs/52133330130) | `efa962449` | 0 |
| push | Neoverse-N2 | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 15:56 UTC | [52133330130](https://github.com/JeffreyVdb/blood-source/actions/runs/52133330130) | `efa962449` | 0 |
| push-first, later, later-row | AMD EPYC 9V74 80-Core Processor | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 15:56 UTC | [52133330130](https://github.com/JeffreyVdb/blood-source/actions/runs/52133330130) | `efa962449` | 0 |
| push-first, later, later-row | Neoverse-N2 | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 15:57 UTC | [52133330130](https://github.com/JeffreyVdb/blood-source/actions/runs/52133330130) | `efa962449` | 0 |
| resources | AMD EPYC 9V74 80-Core Processor | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 15:56 UTC | [52133330130](https://github.com/JeffreyVdb/blood-source/actions/runs/52133330130) | `efa962449` | 0 |
| resources | Neoverse-N2 | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 15:58 UTC | [52133330130](https://github.com/JeffreyVdb/blood-source/actions/runs/52133330130) | `efa962449` | 0 |
| restart | AMD EPYC 9V45 96-Core Processor | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 15:56 UTC | [52133330130](https://github.com/JeffreyVdb/blood-source/actions/runs/52133330130) | `efa962449` | 0 |
| restart | Neoverse-N2 | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 15:57 UTC | [52133330130](https://github.com/JeffreyVdb/blood-source/actions/runs/52133330130) | `efa962449` | 0 |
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

- **What we cannot explain in the browser:** the first visit of `home-images` is slower with a Blood Source that keeps answers (<!--n browser/home-images/visit/first blood-source-->176 / 225 ms<!--/-->) than with one that keeps nothing in memory (<!--n browser/home-images/visit/first blood-source-nocache-->138 / 205 ms<!--/-->). The ranges overlap in this run, but it was the same in the first one. So the browser numbers contain something that we do not know, of up to some 50 ms. Do not build on smaller differences there.
- **What we cannot explain after a push:** the first page of Gitea was complete in the browser after <!--n after-push/home/browser/complete gitea-->4.3 / 3.9 s<!--/-->, although its requests by hand took <!--n after-push/home/server_ms gitea-->6.9 / 6.3 s<!--/-->. For Forgejo the rounds spread widely on x86-64. Both are measured the same way for all three, and the difference to Blood Source is much larger than this.
- **Virtual machines of GitHub** differ from day to day, and other people use the same hardware. The parts ran at the same time as jobs of their own, some on other processors than others, so do not compare one table with another. Within a table all three ran on the same machine, in changing order, and visits during which the machine lost more than 2% of its time to others were repeated. The two architectures are different machines: do not compare a row of one with a row of the other.
- **Memory that Go keeps.** Forgejo and Gitea are written in Go, which returns memory to the system late. What they hold right after a load can be more than what they need. Limits such as `GOMEMLIMIT` were not tried.

If you know a setting or a way that makes Forgejo or Gitea do better in one of these tasks, please [open an issue](https://github.com/JeffreyVdb/blood-source/issues). It will be measured again.
