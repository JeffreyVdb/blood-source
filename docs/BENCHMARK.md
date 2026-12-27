# Benchmark: Blood Source, Forgejo and Gitea

Measured on 2026-12-27 on GitHub's standard machines, x86-64 and arm64, in [one run](https://github.com/JeffreyVdb/blood-source/actions/runs/52115777314) of about 36 minutes: Blood Source at commit `166f4ef`, Forgejo 17.0.5 and Gitea 28.5.0. We make Blood Source, so read this with that in mind. [What could be unfair](#what-could-be-unfair) lists what we know of.

- **What is measured and by which rules** is in [bench/TASKS.md](../bench/TASKS.md), which explains every name in the tables below. The [first rules](https://github.com/JeffreyVdb/blood-source/blob/a25ab84/bench/TASKS.md) were published before any time was taken. They were revised during trials, in which we saw some numbers. The [final ones](https://github.com/JeffreyVdb/blood-source/blob/166f4ef/bench/TASKS.md) of the run on this page are those of commit `166f4ef`, made before it started. [Every change, and whom it favours](../bench/TASKS.md#what-changed-and-whom-it-favours), is listed. Changes marked "after the first run" are not in the numbers on this page yet.
- **Raw results** are in [bench/results](../bench/results). [bench/tables](../bench/tables) makes every table of this page from them, so no number in a table was typed by hand.
- **How to read the tables:** the median of 5 rounds, in brackets the smallest and the largest. Two programs count as different only if these ranges do not overlap and the medians are at least 10% apart. A value whose middle half spreads over more than 25% of the median is "too noisy" and not printed. "–" means not measured or not possible.

Forgejo and Gitea are mature projects that do far more than Blood Source. Blood Source has no issues, no merge requests, no CI, no packages and no wiki yet, and nobody has run it for years. Please read [what this does not show](#what-this-does-not-show) before you quote a number.

## In short

Medians. Where two numbers stand for one program, the first is x86-64 and the second arm64. Memory is what the server and every Git it starts have allocated (`anon` in `memory.stat` of the control group), without the page cache.

<!-- table short -->
|  | Blood Source | Forgejo | Gitea |
|---|---|---|---|
| Start until the first answer | 29 / 53 ms | 329 / 421 ms | 312 / 395 ms |
| Memory (`anon`), idle | 5.3 / 5.3 MB | 100 / 105 MB | 95 / 95 MB |
| Memory (`anon`), mixed load, highest | 95 / 97 MB | 443 / 383 MB | 429 / 359 MB |
| The same, **nothing kept in memory** by Blood Source | 705 / 704 MB | 443 / 383 MB | 429 / 359 MB |
| A small push over HTTP | 43 / 41 ms | 357 / 285 ms | 333 / 257 ms |
| A file nobody asked for before, server time | 9.0 / 11 ms | 50 / 63 ms | 96 / 112 ms |
| Clone of git/git | 19 / 18 s | 19 / 18 s | 19 / 18 s |
| First page of git/git, server time, answer kept | 1.9 / 2.0 ms | 80 / 123 ms | 71 / 94 ms |
| The same, **nothing kept in memory** by Blood Source | 371 / 481 ms | 80 / 123 ms | 71 / 94 ms |
| The same page in a browser, first visit, first screen | 180 / 276 ms | 155 / 232 ms | 172 / 204 ms |
<!-- end -->

- **Better on both architectures:** start, allocated memory, small pushes, and files and commits that nobody asked for before.
- **No clear difference:** the time of large clones, shallow clones and the first push of a large repository.
- **Worse:** first pages and large directories when their answer is not in memory, memory under load when no answers are kept, many first visits in a browser, and what an agent has to read for some tasks. Details follow.

## Where Blood Source is slower or worse

The most important first. Numbers are medians, x86-64 / arm64.

1. **First pages and directories of a large repository, when the answer is not in memory.** Blood Source then needs <!--n page/home/server_ms blood-source-nocache-->371 / 481 ms<!--/--> for the first page of git/git, Forgejo <!--n page/home/server_ms forgejo-->80 / 123 ms<!--/--> and Gitea <!--n page/home/server_ms gitea-->71 / 94 ms<!--/-->. For `t/` with 1,200 entries it is <!--n page/dir/server_ms blood-source-nocache-->848 ms / 1.2 s<!--/-->, against <!--n page/dir/server_ms forgejo-->119 / 190 ms<!--/--> and <!--n page/dir/server_ms gitea-->177 / 229 ms<!--/-->. Even the first page of the small repository with pictures takes <!--n page/home-images/server_ms blood-source-nocache-->40 / 48 ms<!--/-->, against <!--n page/home-images/server_ms forgejo-->18 / 30 ms<!--/--> and <!--n page/home-images/server_ms gitea-->7.9 / 10 ms<!--/-->. The two others have their caches filled here. Right after a start, when nobody has anything in memory, Blood Source is the faster one ([table](#in-the-browser)).
2. **The same with Git 2.47, which Debian 13 has:** <!--n old-git/page/home/server_ms blood-source-nocache-->5.2 / 3.2 s<!--/--> for the first page of git/git and <!--n old-git/page/dir/server_ms blood-source-nocache-->5.4 / 3.7 s<!--/--> for `t/`. Forgejo and Gitea stay below 0.3 s. Use Git 2.52 or later.
3. **Memory under load when no answers are kept:** <!--n load/mixed/memory/anon blood-source-nocache-->705 / 704 MB<!--/-->, more than Forgejo with <!--n load/mixed/memory/anon forgejo-->443 / 383 MB<!--/--> and Gitea with <!--n load/mixed/memory/anon gitea-->429 / 359 MB<!--/-->. With its default settings it is <!--n load/mixed/memory/anon blood-source-->95 / 97 MB<!--/-->, because the mixed load asks for the same nine pages again and again.
4. **Many at once with nothing kept in memory:** <!--n load/mixed/views_per_s blood-source-nocache-->10 / 11<!--/--> page views per second, against <!--n load/mixed/views_per_s forgejo-->14 / 13<!--/--> for Forgejo and <!--n load/mixed/views_per_s gitea-->13 / 13<!--/--> for Gitea. 5% of them take longer than <!--n load/mixed/p95_ms blood-source-nocache-->5.7 / 5.2 s<!--/-->, against <!--n load/mixed/p95_ms forgejo-->3.5 / 3.7 s<!--/--> and <!--n load/mixed/p95_ms gitea-->2.7 / 2.9 s<!--/-->.
5. **First visits in a browser.** The server answers sooner, and the page is still often there later. On arm64 the first screen of `home`, `home-small`, `home-images` and `dir` comes later than with both others, on x86-64 that of `home-images` and `history`. The largest gap is 139 ms, for `history` against Gitea on arm64. These are visits without any network delay. `diff` does not count in this run: its text was below our first screen. There, the first screen of Blood Source shows no changed line, where the two others show some.
6. **Work for agents.** Finding a file by its name and reading its beginning through the API costs <!--n agents/find-and-read/tokens blood-source x86-64-->539,879<!--/--> tokens, against <!--n agents/find-and-read/tokens forgejo x86-64-->298,306<!--/--> with Forgejo and <!--n agents/find-and-read/tokens gitea x86-64-->298,315<!--/--> with Gitea. That has two causes: our API gives the tree of files in pages of up to 10,000 entries and theirs in pages of 1,000, so an agent there can stop as soon as it has found the file, and ours cannot give a part of a file. **With Git instead of the API the same task costs <!--n agents/find-and-read-git/tokens blood-source x86-64-->520<!--/--> tokens with all three.** Reading the difference between two branches costs <!--n agents/branch-and-diff/tokens blood-source x86-64-->2,420<!--/--> tokens and 10 requests, against <!--n agents/branch-and-diff/tokens forgejo x86-64-->861<!--/--> and <!--n agents/branch-and-diff/tokens gitea x86-64-->854<!--/--> tokens and 8 requests: our API cannot give it in one answer. Merge requests do not exist yet.
7. **Bytes written for a small push:** <!--n git/push-row/written_bytes blood-source-->97 / 97 KB<!--/-->, against <!--n git/push-row/written_bytes forgejo-->26 / 27 KB<!--/--> for Forgejo and <!--n git/push-row/written_bytes gitea-->30 / 30 KB<!--/--> for Gitea, also when Git syncs everything there.
8. **Work after a push.** After the first push of git/git, Blood Source puts packs in order. 90 seconds later it has used <!--n later/push-first-later/cpu_ms blood-source-->62 / 55 s<!--/--> of CPU time, <!--n later/push-first/cpu_ms blood-source-->53 / 41 s<!--/--> before that. That is more than Forgejo (<!--n git/push-first/cpu_ms forgejo-->60 / 47 s<!--/-->) and Gitea (<!--n git/push-first/cpu_ms gitea-->59 / 46 s<!--/-->), which do not do this work by default. This was seen once, not five times.
9. **Clones over SSH on arm64** cost the server <!--n git/clone-ssh/cpu_ms blood-source arm64-->2.5 s<!--/--> of CPU time, against <!--n git/clone-ssh/cpu_ms forgejo arm64-->1.8 s<!--/--> for Forgejo and <!--n git/clone-ssh/cpu_ms gitea arm64-->1.8 s<!--/--> for Gitea. On x86-64 there is no clear difference, and the time of the clone is the same on both.
10. **Doing nothing:** on arm64 <!--n idle/cpu_ms_per_s blood-source arm64-->1.2 ms<!--/--> of CPU time each second, against <!--n idle/cpu_ms_per_s forgejo arm64-->0.4 ms<!--/--> for both others. On x86-64 our rounds spread too widely to tell. Kernel memory at idle is <!--n idle/kernel blood-source-->3.5 / 3.2 MB<!--/-->, against <!--n idle/kernel forgejo-->1.2 / 1.2 MB<!--/--> and <!--n idle/kernel gitea-->1.2 / 1.1 MB<!--/-->.

Its repositories are also 4% larger on disk (414 against 398 MB on x86-64), which is less than the 10% that we call a difference.

Every row of the tables on this page in which Blood Source is worse than one of the others, by the rule above:

<details><summary>The whole list</summary>

<!-- table worse -->
|  |  |  |  |
|---|---|---|---|
| Memory, nothing kept in memory | Mixed load, highest: allocated | worse than both | x86-64 and arm64 |
| Memory | Idle: kernel | worse than both | x86-64 and arm64 |
| Doing nothing | CPU for each second | worse than both | arm64 |
| Server time, nothing kept in memory | `home` | worse than both | x86-64 and arm64 |
| Server time, nothing kept in memory | `home-small` | worse than Gitea | x86-64 |
| Server time, nothing kept in memory | `home-images` | worse than both | x86-64 and arm64 |
| Server time, nothing kept in memory | `dir` | worse than both | x86-64 and arm64 |
| CPU time for a page view, nothing kept in memory | `home` | worse than both | x86-64 and arm64 |
| CPU time for a page view, nothing kept in memory | `home-images` | worse than Forgejo | x86-64 and arm64 |
| CPU time for a page view, nothing kept in memory | `dir` | worse than both | x86-64 and arm64 |
| First visit, first screen, nothing kept in memory | `home` | worse than Gitea | x86-64 |
| First visit, first screen, nothing kept in memory | `home` | worse than both | arm64 |
| First visit, first screen, nothing kept in memory | `home-small` | worse than Forgejo | x86-64 |
| First visit, first screen, nothing kept in memory | `home-small` | worse than both | arm64 |
| First visit, first screen, nothing kept in memory | `home-images` | worse than both | x86-64 |
| First visit, first screen, nothing kept in memory | `home-images` | worse than Gitea | arm64 |
| First visit, first screen, nothing kept in memory | `dir` | worse than Forgejo | x86-64 |
| First visit, first screen, nothing kept in memory | `dir` | worse than both | arm64 |
| First visit, first screen, nothing kept in memory | `dir-many` | worse than Gitea | arm64 |
| First visit, first screen, nothing kept in memory | `history` | worse than both | x86-64 |
| First visit, first screen, nothing kept in memory | `history` | worse than Gitea | arm64 |
| First visit, first screen, nothing kept in memory | `diff` | worse than both | x86-64 and arm64 |
| First visit, complete, nothing kept in memory | `home` | worse than both | x86-64 |
| First visit, complete, nothing kept in memory | `home` | worse than Forgejo | arm64 |
| First visit, complete, nothing kept in memory | `home-small` | worse than Forgejo | x86-64 |
| First visit, complete, nothing kept in memory | `home-small` | worse than both | arm64 |
| First visit, complete, nothing kept in memory | `home-images` | worse than both | x86-64 |
| First visit, complete, nothing kept in memory | `home-images` | worse than Gitea | arm64 |
| First visit, complete, nothing kept in memory | `dir` | worse than both | x86-64 |
| First visit, complete, nothing kept in memory | `dir` | worse than Forgejo | arm64 |
| First visit, complete, nothing kept in memory | `history` | worse than both | x86-64 |
| First visit, complete, nothing kept in memory | `history` | worse than Gitea | arm64 |
| First visit, first screen | `home` | worse than both | arm64 |
| First visit, first screen | `home-small` | worse than Forgejo | x86-64 |
| First visit, first screen | `home-small` | worse than both | arm64 |
| First visit, first screen | `home-images` | worse than both | x86-64 and arm64 |
| First visit, first screen | `dir` | worse than both | arm64 |
| First visit, first screen | `dir-many` | worse than Gitea | arm64 |
| First visit, first screen | `history` | worse than both | x86-64 |
| First visit, first screen | `history` | worse than Gitea | arm64 |
| First visit, first screen | `diff` | worse than both | x86-64 and arm64 |
| First visit, complete | `home-small` | worse than Forgejo | x86-64 |
| First visit, complete | `home-small` | worse than both | arm64 |
| First visit, complete | `home-images` | worse than both | x86-64 and arm64 |
| First visit, complete | `history` | worse than both | x86-64 |
| First visit, complete | `history` | worse than Gitea | arm64 |
| First visit, largest contentful paint | `home` | worse than Gitea | x86-64 |
| First visit, largest contentful paint | `home` | worse than both | arm64 |
| First visit, largest contentful paint | `home-small` | worse than both | x86-64 and arm64 |
| First visit, largest contentful paint | `home-images` | worse than both | x86-64 and arm64 |
| First visit, largest contentful paint | `dir` | worse than Forgejo | x86-64 |
| First visit, largest contentful paint | `dir` | worse than both | arm64 |
| First visit, largest contentful paint | `dir-many` | worse than Gitea | x86-64 and arm64 |
| First visit, largest contentful paint | `history` | worse than both | x86-64 and arm64 |
| First visit, largest contentful paint | `diff` | worse than both | x86-64 |
| First visit, largest contentful paint | `diff` | worse than Gitea | arm64 |
| Again, first screen | `history` | worse than Forgejo | arm64 |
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
| 16 at once, nothing kept in memory | Page views per second | worse than both | x86-64 and arm64 |
| 16 at once, nothing kept in memory | 95% | worse than both | x86-64 and arm64 |
| 16 at once, nothing kept in memory | 99% | worse than both | x86-64 and arm64 |
| 16 at once, nothing kept in memory | CPU for each page view | worse than both | x86-64 and arm64 |
| CPU time of the server | `clone-ssh` | worse than both | arm64 |
| Written to disk | each of 30 small pushes in a row | worse than both | x86-64 and arm64 |
| With `core.fsync=all`, `core.fsyncMethod=fsync` | each of 30 small pushes in a row: written | worse than both | x86-64 and arm64 |
| Server time, nothing kept in memory | `home`, Git 2.47.3 | worse than both | x86-64 and arm64 |
| Server time, nothing kept in memory | `dir`, Git 2.47.3 | worse than both | x86-64 and arm64 |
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
| Doing nothing | CPU for each second | no clear difference to Gitea | x86-64 |
| Server time, nothing kept in memory | `home-small` | no clear difference to Gitea | arm64 |
| Server time, nothing kept in memory | `history` | no clear difference to Gitea | x86-64 |
| CPU time for a page view, nothing kept in memory | `home-small` | no clear difference to Gitea | x86-64 and arm64 |
| CPU time for a page view, nothing kept in memory | `history` | no clear difference to Gitea | x86-64 |
| First visit, first screen, nothing kept in memory | `home` | no clear difference to Forgejo | x86-64 |
| First visit, first screen, nothing kept in memory | `home-images` | no clear difference to Forgejo | arm64 |
| First visit, first screen, nothing kept in memory | `dir` | no clear difference to Gitea | x86-64 |
| First visit, first screen, nothing kept in memory | `dir-many` | no clear difference to Gitea | x86-64 |
| First visit, complete, nothing kept in memory | `home-images` | no clear difference to Forgejo | arm64 |
| First visit, complete, nothing kept in memory | `dir` | no clear difference to Gitea | arm64 |
| First visit, complete, nothing kept in memory | `dir-many` | no clear difference to Forgejo | x86-64 |
| First visit, first screen | `home` | no clear difference | x86-64 |
| First visit, first screen | `dir` | no clear difference | x86-64 |
| First visit, first screen | `dir-many` | no clear difference to Gitea | x86-64 |
| First visit, first screen | `file` | no clear difference to Forgejo | arm64 |
| First visit, complete | `home` | no clear difference to Forgejo | x86-64 and arm64 |
| First visit, complete | `dir` | no clear difference to Forgejo | x86-64 |
| First visit, largest contentful paint | `home` | no clear difference to Forgejo | x86-64 |
| First visit, largest contentful paint | `dir` | no clear difference to Gitea | x86-64 |
| First visit, largest contentful paint | `file` | no clear difference to Forgejo | x86-64 |
| Again, first screen | `home` | no clear difference to Forgejo | x86-64 and arm64 |
| Again, first screen | `home-images` | no clear difference to Forgejo | x86-64 and arm64 |
| Again, first screen | `dir` | no clear difference to Gitea | arm64 |
| Again, first screen | `history` | no clear difference | x86-64 |
| Again, complete | `home-images` | no clear difference to Forgejo | x86-64 and arm64 |
| Again, complete | `history` | no clear difference to Forgejo | x86-64 |
| Again, complete | `history` | no clear difference | arm64 |
| What travels | `home-images`, first visit: bytes | no clear difference | x86-64 and arm64 |
| 16 at once, nothing kept in memory | Median | no clear difference to Forgejo | x86-64 and arm64 |
| Time | `clone` | no clear difference | x86-64 and arm64 |
| Time | `clone-ssh` | no clear difference | x86-64 and arm64 |
| Time | `shallow` | no clear difference | x86-64 and arm64 |
| Time | `clone-small` | no clear difference to Gitea | arm64 |
| Time | `clone-images` | no clear difference | x86-64 and arm64 |
| Time | 8 × `shallow` at once | no clear difference | x86-64 and arm64 |
| Time | `push-first` | no clear difference | x86-64 and arm64 |
| CPU time of the server | `clone` | no clear difference | arm64 |
| CPU time of the server | `clone-ssh` | no clear difference | x86-64 |
| CPU time of the server | `shallow` | no clear difference | x86-64 and arm64 |
| CPU time of the server | `clone-small` | no clear difference to Gitea | x86-64 |
| CPU time of the server | `clone-images` | no clear difference | arm64 |
| CPU time of the server | 8 × `shallow` at once | no clear difference | x86-64 and arm64 |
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
| Tokens | `command-line-create` | no clear difference to Forgejo | arm64 |
| Time | `find-and-read-git` | no clear difference | x86-64 |
| Time | `private-token` | no clear difference to Gitea | x86-64 |
<!-- end -->

</details>

## Resources

### Start

<!-- table start -->
| Start until |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| First answer | x86-64 | **29.4 ms** (28.6 ms – 29.7 ms) | **329 ms** (308 ms – 409 ms) | **312 ms** (309 ms – 343 ms) | better than both |
| First answer | arm64 | **52.9 ms** (48.5 ms – 55.4 ms) | **421 ms** (402 ms – 461 ms) | **395 ms** (391 ms – 419 ms) | better than both |
<!-- end -->

Forgejo and Gitea contain much that Blood Source does not have: issues, CI, packages, mirrors and more. How much of the difference comes from that was not measured. [Switching it off](#with-what-we-do-not-have-switched-off) made no clear difference.

### Memory

All numbers are those of the control group: the server, every Git it starts, and the files they have in the page cache. Allocated memory (`anon`) is what to compare. The page cache (`file`) depends on which files were read before, also by whom: a program file that is still in memory from the last round is not always counted again. The kernel can take most of it back.

<!-- table memory -->
| Memory |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| Idle: allocated | x86-64 | **5.30 MB** (5.26 MB – 5.36 MB) | **100 MB** (99.5 MB – 106 MB) | **94.7 MB** (93.2 MB – 101 MB) | better than both |
| Idle: allocated | arm64 | **5.30 MB** (5.29 MB – 5.35 MB) | **105 MB** (104 MB – 117 MB) | **95.1 MB** (93.0 MB – 98.7 MB) | better than both |
| Idle: page cache | x86-64 | **23.5 MB** (23.5 MB – 23.5 MB) | **134 MB** (134 MB – 134 MB) | **130 MB** (130 MB – 130 MB) | better than both |
| Idle: page cache | arm64 | **22.0 MB** (22.0 MB – 22.0 MB) | **125 MB** (125 MB – 125 MB) | **121 MB** | better than both |
| Idle: kernel | x86-64 | **3.51 MB** (3.49 MB – 3.52 MB) | **1.22 MB** (1.22 MB – 1.24 MB) | **1.16 MB** (1.14 MB – 1.25 MB) | worse than both |
| Idle: kernel | arm64 | **3.19 MB** (3.17 MB – 3.19 MB) | **1.18 MB** (1.15 MB – 1.21 MB) | **1.11 MB** (1.09 MB – 1.11 MB) | worse than both |
| Mixed load, highest: allocated | x86-64 | **94.9 MB** (92.8 MB – 96.1 MB) | **443 MB** (345 MB – 519 MB) | **429 MB** (366 MB – 479 MB) | better than both |
| Mixed load, highest: allocated | arm64 | **96.5 MB** (94.0 MB – 97.3 MB) | **383 MB** (337 MB – 491 MB) | **359 MB** (325 MB – 474 MB) | better than both |
| Mixed load, highest: page cache | x86-64 | **279 MB** (279 MB – 280 MB) | **398 MB** (398 MB – 398 MB) | **395 MB** (395 MB – 395 MB) | better than both |
| Mixed load, highest: page cache | arm64 | **278 MB** (277 MB – 279 MB) | **391 MB** (391 MB – 391 MB) | **387 MB** (387 MB – 387 MB) | better than both |
| Mixed load, highest: kernel | x86-64 | **4.99 MB** (4.98 MB – 5.05 MB) | **11.5 MB** (11.0 MB – 12.1 MB) | **7.32 MB** (6.76 MB – 8.07 MB) | better than both |
| Mixed load, highest: kernel | arm64 | **4.66 MB** (4.64 MB – 4.70 MB) | **10.7 MB** (10.6 MB – 11.1 MB) | **6.81 MB** (6.48 MB – 7.09 MB) | better than both |
| Every page once, highest: allocated | x86-64 | **140 MB** (128 MB – 187 MB) | **323 MB** (228 MB – 356 MB) | **305 MB** (269 MB – 458 MB) | better than both |
| Every page once, highest: allocated | arm64 | **139 MB** (131 MB – 147 MB) | **310 MB** (213 MB – 407 MB) | **275 MB** (272 MB – 418 MB) | better than both |
| 3 s after the load: allocated | x86-64 | **91.3 MB** (89.7 MB – 91.9 MB) | **208 MB** (197 MB – 223 MB) | **221 MB** (181 MB – 238 MB) | better than both |
| 3 s after the load: allocated | arm64 | **93.0 MB** (91.2 MB – 95.5 MB) | **212 MB** (187 MB – 221 MB) | too noisy | better than Forgejo |
| Highest of all, everything together | x86-64 | **379 MB** (379 MB – 380 MB) | **936 MB** (875 MB – 953 MB) | **883 MB** (874 MB – 965 MB) | better than both |
| Highest of all, everything together | arm64 | **380 MB** (377 MB – 380 MB) | **884 MB** (858 MB – 966 MB) | **883 MB** (871 MB – 1.02 GB) | better than both |
<!-- end -->

With nothing kept in memory, nearly every page is work, and many Gits run at once. Then Blood Source needs **more** memory than the two others:

<!-- table memory-nocache -->
| Memory, nothing kept in memory |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| Mixed load, highest: allocated | x86-64 | **705 MB** (680 MB – 830 MB) | **443 MB** (345 MB – 519 MB) | **429 MB** (366 MB – 479 MB) | worse than both |
| Mixed load, highest: allocated | arm64 | **704 MB** (670 MB – 900 MB) | **383 MB** (337 MB – 491 MB) | **359 MB** (325 MB – 474 MB) | worse than both |
| Mixed load, highest: page cache | x86-64 | **266 MB** (266 MB – 267 MB) | **398 MB** (398 MB – 398 MB) | **395 MB** (395 MB – 395 MB) | better than both |
| Mixed load, highest: page cache | arm64 | **266 MB** (265 MB – 266 MB) | **391 MB** (391 MB – 391 MB) | **387 MB** (387 MB – 387 MB) | better than both |
| 3 s after the load: allocated | x86-64 | **80.2 MB** (78.1 MB – 82.0 MB) | **208 MB** (197 MB – 223 MB) | **221 MB** (181 MB – 238 MB) | better than both |
| 3 s after the load: allocated | arm64 | **83.0 MB** (80.8 MB – 83.3 MB) | **212 MB** (187 MB – 221 MB) | too noisy | better than Forgejo |
<!-- end -->

### With what we do not have switched off

A fairer look at start and memory: "lean" is Forgejo and Gitea without issues, pull requests, wiki, projects, packages, Actions, releases, mirrors and the OAuth2 provider, as far as a documented setting switches them off. Their code is still in the program. No row differs clearly from the normal settings.

<!-- table lean -->
| Start until the first answer | Blood Source | Forgejo | Forgejo, lean | Gitea | Gitea, lean |
|---|---|---|---|---|---|
| x86-64 | **29.4 ms** (28.6 ms – 29.7 ms) | **329 ms** (308 ms – 409 ms) | **319 ms** (304 ms – 327 ms) | **312 ms** (309 ms – 343 ms) | **315 ms** (303 ms – 317 ms) |
| arm64 | **52.9 ms** (48.5 ms – 55.4 ms) | **421 ms** (402 ms – 461 ms) | **417 ms** (398 ms – 431 ms) | **395 ms** (391 ms – 419 ms) | **408 ms** (390 ms – 416 ms) |

| Idle memory | Blood Source | Forgejo | Forgejo, lean | Gitea | Gitea, lean |
|---|---|---|---|---|---|
| x86-64 | **5.30 MB** (5.26 MB – 5.36 MB) | **100 MB** (99.5 MB – 106 MB) | **104 MB** (101 MB – 105 MB) | **94.7 MB** (93.2 MB – 101 MB) | **92.9 MB** (90.6 MB – 95.4 MB) |
| arm64 | **5.30 MB** (5.29 MB – 5.35 MB) | **105 MB** (104 MB – 117 MB) | **101 MB** (96.6 MB – 105 MB) | **95.1 MB** (93.0 MB – 98.7 MB) | **94.2 MB** (92.0 MB – 101 MB) |

| Memory under load | Blood Source | Forgejo | Forgejo, lean | Gitea | Gitea, lean |
|---|---|---|---|---|---|
| x86-64 | **94.9 MB** (92.8 MB – 96.1 MB) | **443 MB** (345 MB – 519 MB) | **430 MB** (391 MB – 447 MB) | **429 MB** (366 MB – 479 MB) | **403 MB** (358 MB – 478 MB) |
| arm64 | **96.5 MB** (94.0 MB – 97.3 MB) | **383 MB** (337 MB – 491 MB) | **427 MB** (352 MB – 449 MB) | **359 MB** (325 MB – 474 MB) | **419 MB** (372 MB – 482 MB) |

| Memory 3 s after the load | Blood Source | Forgejo | Forgejo, lean | Gitea | Gitea, lean |
|---|---|---|---|---|---|
| x86-64 | **91.3 MB** (89.7 MB – 91.9 MB) | **208 MB** (197 MB – 223 MB) | **212 MB** (196 MB – 217 MB) | **221 MB** (181 MB – 238 MB) | **214 MB** (173 MB – 225 MB) |
| arm64 | **93.0 MB** (91.2 MB – 95.5 MB) | **212 MB** (187 MB – 221 MB) | **201 MB** (177 MB – 209 MB) | too noisy | **220 MB** (210 MB – 230 MB) |
<!-- end -->

### Doing nothing

<!-- table idle-cpu -->
| Doing nothing |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| CPU for each second | x86-64 | **0.98 ms** (0.40 ms – 1.12 ms) | too noisy | **0.36 ms** (0.33 ms – 0.43 ms) | no clear difference to Gitea |
| CPU for each second | arm64 | **1.17 ms** (1.11 ms – 1.29 ms) | **0.43 ms** (0.41 ms – 0.44 ms) | **0.40 ms** (0.35 ms – 0.44 ms) | worse than both |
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
| Program | x86-64 | 10.9 MB | 123 MB | 120 MB |
| Download, `xz` | x86-64 | 4.32 MB | 36.4 MB | 42.1 MB |
| Program | arm64 | 9.93 MB | 114 MB | 111 MB |
| Download, `xz` | arm64 | 3.98 MB | 32.6 MB | 37.4 MB |
<!-- end -->

The Blood Source program is the one that `scripts/build --release` made, compressed with `xz` like the downloads of the others. All three need Git beside them.

## Pages

A page view is every request that a browser makes for the page, without scripts, styles, fonts and pictures, one after the other. The server has answered the same page 10 times before, except for `file-once` and `diff-once`.

**These numbers favour Blood Source in one respect:** it keeps finished answers in memory, up to 128 MiB, and gives them out again until something is pushed. `file-once` and `diff-once` are 30 files and 30 commits that nobody asked for before. They show the work itself. So do the tables called "nothing kept in memory", where this memory is switched off. In this run that meant nothing at all. Since then Blood Source also keeps the last commits of large directories in files, which no setting turns off, so in the next run the name says no more than it means. Forgejo and Gitea keep their own cache there, which is smaller and holds, among other things, the last commits of directories.

### Time of the server

<!-- table page-time -->
| Server time |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home` | x86-64 | **1.92 ms** (1.84 ms – 1.95 ms) | **79.9 ms** (76.1 ms – 84.5 ms) | **70.6 ms** (69.2 ms – 72.4 ms) | better than both |
| `home` | arm64 | **2.00 ms** (1.98 ms – 2.02 ms) | **123 ms** (121 ms – 126 ms) | **93.5 ms** (92.2 ms – 96.2 ms) | better than both |
| `home-small` | x86-64 | **0.30 ms** (0.29 ms – 0.31 ms) | too noisy | **7.44 ms** (7.14 ms – 7.74 ms) | better than Gitea |
| `home-small` | arm64 | **0.32 ms** (0.31 ms – 0.34 ms) | **27.1 ms** (22.0 ms – 31.7 ms) | **9.96 ms** (9.57 ms – 10.6 ms) | better than both |
| `home-images` | x86-64 | **0.45 ms** (0.38 ms – 0.50 ms) | **18.3 ms** (15.5 ms – 21.5 ms) | **7.90 ms** (7.66 ms – 8.84 ms) | better than both |
| `home-images` | arm64 | **0.48 ms** (0.45 ms – 0.49 ms) | **29.8 ms** (25.0 ms – 32.7 ms) | **10.2 ms** (9.85 ms – 11.3 ms) | better than both |
| `dir` | x86-64 | **2.38 ms** (2.18 ms – 2.51 ms) | **119 ms** (118 ms – 127 ms) | **177 ms** (172 ms – 185 ms) | better than both |
| `dir` | arm64 | **2.75 ms** (2.71 ms – 2.80 ms) | **190 ms** (188 ms – 190 ms) | **229 ms** (223 ms – 231 ms) | better than both |
| `dir-many` | x86-64 | **3.66 ms** (3.40 ms – 3.95 ms) | **424 ms** (419 ms – 427 ms) | **229 ms** (220 ms – 233 ms) | better than both |
| `dir-many` | arm64 | **4.69 ms** (4.62 ms – 4.76 ms) | **659 ms** (657 ms – 667 ms) | **342 ms** (338 ms – 350 ms) | better than both |
| `file` | x86-64 | **0.38 ms** (0.37 ms – 0.39 ms) | **111 ms** (105 ms – 112 ms) | **146 ms** (136 ms – 149 ms) | better than both |
| `file` | arm64 | **0.43 ms** (0.42 ms – 0.46 ms) | **148 ms** (147 ms – 150 ms) | **182 ms** (178 ms – 188 ms) | better than both |
| `history` | x86-64 | **0.58 ms** (0.54 ms – 0.62 ms) | **46.2 ms** (45.6 ms – 51.1 ms) | **29.5 ms** (22.1 ms – 30.0 ms) | better than both |
| `history` | arm64 | **0.71 ms** (0.70 ms – 0.73 ms) | **66.5 ms** (65.5 ms – 67.8 ms) | **39.8 ms** (39.4 ms – 40.0 ms) | better than both |
| `history-file` | x86-64 | **0.57 ms** (0.56 ms – 0.60 ms) | **323 ms** (322 ms – 338 ms) | **307 ms** (298 ms – 330 ms) | better than both |
| `history-file` | arm64 | **0.67 ms** (0.66 ms – 0.76 ms) | **407 ms** (406 ms – 418 ms) | **385 ms** (377 ms – 390 ms) | better than both |
| `diff` | x86-64 | **0.38 ms** (0.33 ms – 0.42 ms) | **49.9 ms** (49.3 ms – 50.5 ms) | **38.3 ms** (37.3 ms – 39.8 ms) | better than both |
| `diff` | arm64 | **0.45 ms** (0.42 ms – 0.50 ms) | **64.5 ms** (62.4 ms – 65.0 ms) | **49.4 ms** (46.8 ms – 51.0 ms) | better than both |
| `blame` | x86-64 | **1.16 ms** (1.10 ms – 1.23 ms) | **470 ms** (465 ms – 488 ms) | **456 ms** (445 ms – 483 ms) | better than both |
| `blame` | arm64 | **1.52 ms** (1.46 ms – 1.55 ms) | **671 ms** (668 ms – 676 ms) | **604 ms** (602 ms – 621 ms) | better than both |
| `file-once` | x86-64 | **9.01 ms** (8.79 ms – 10.1 ms) | **50.0 ms** (49.2 ms – 59.1 ms) | **96.5 ms** (93.8 ms – 98.5 ms) | better than both |
| `file-once` | arm64 | **10.7 ms** (10.1 ms – 11.0 ms) | **63.2 ms** (58.3 ms – 68.1 ms) | **112 ms** (107 ms – 113 ms) | better than both |
| `diff-once` | x86-64 | **13.1 ms** (12.6 ms – 15.0 ms) | **46.1 ms** (41.2 ms – 48.4 ms) | **33.8 ms** (33.4 ms – 35.8 ms) | better than both |
| `diff-once` | arm64 | **15.1 ms** (14.9 ms – 15.3 ms) | **58.1 ms** (52.2 ms – 58.7 ms) | **41.8 ms** (40.6 ms – 44.5 ms) | better than both |
<!-- end -->

<!-- table page-time-nocache -->
| Server time, nothing kept in memory |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home` | x86-64 | **371 ms** (366 ms – 406 ms) | **79.9 ms** (76.1 ms – 84.5 ms) | **70.6 ms** (69.2 ms – 72.4 ms) | worse than both |
| `home` | arm64 | **481 ms** (475 ms – 487 ms) | **123 ms** (121 ms – 126 ms) | **93.5 ms** (92.2 ms – 96.2 ms) | worse than both |
| `home-small` | x86-64 | **8.72 ms** (8.57 ms – 9.56 ms) | too noisy | **7.44 ms** (7.14 ms – 7.74 ms) | worse than Gitea |
| `home-small` | arm64 | **10.3 ms** (9.65 ms – 10.5 ms) | **27.1 ms** (22.0 ms – 31.7 ms) | **9.96 ms** (9.57 ms – 10.6 ms) | better than Forgejo, no clear difference to Gitea |
| `home-images` | x86-64 | **39.9 ms** (38.5 ms – 42.2 ms) | **18.3 ms** (15.5 ms – 21.5 ms) | **7.90 ms** (7.66 ms – 8.84 ms) | worse than both |
| `home-images` | arm64 | **47.7 ms** (46.7 ms – 48.3 ms) | **29.8 ms** (25.0 ms – 32.7 ms) | **10.2 ms** (9.85 ms – 11.3 ms) | worse than both |
| `dir` | x86-64 | **848 ms** (842 ms – 911 ms) | **119 ms** (118 ms – 127 ms) | **177 ms** (172 ms – 185 ms) | worse than both |
| `dir` | arm64 | **1.19 s** (1.18 s – 1.20 s) | **190 ms** (188 ms – 190 ms) | **229 ms** (223 ms – 231 ms) | worse than both |
| `dir-many` | x86-64 | **143 ms** (139 ms – 150 ms) | **424 ms** (419 ms – 427 ms) | **229 ms** (220 ms – 233 ms) | better than both |
| `dir-many` | arm64 | **166 ms** (165 ms – 169 ms) | **659 ms** (657 ms – 667 ms) | **342 ms** (338 ms – 350 ms) | better than both |
| `file` | x86-64 | **15.7 ms** (14.5 ms – 17.5 ms) | **111 ms** (105 ms – 112 ms) | **146 ms** (136 ms – 149 ms) | better than both |
| `file` | arm64 | **18.2 ms** (18.0 ms – 18.3 ms) | **148 ms** (147 ms – 150 ms) | **182 ms** (178 ms – 188 ms) | better than both |
| `history` | x86-64 | **18.2 ms** (15.5 ms – 22.9 ms) | **46.2 ms** (45.6 ms – 51.1 ms) | **29.5 ms** (22.1 ms – 30.0 ms) | better than Forgejo, no clear difference to Gitea |
| `history` | arm64 | **24.8 ms** (24.5 ms – 24.9 ms) | **66.5 ms** (65.5 ms – 67.8 ms) | **39.8 ms** (39.4 ms – 40.0 ms) | better than both |
| `history-file` | x86-64 | **58.3 ms** (55.8 ms – 64.3 ms) | **323 ms** (322 ms – 338 ms) | **307 ms** (298 ms – 330 ms) | better than both |
| `history-file` | arm64 | **73.2 ms** (71.1 ms – 73.9 ms) | **407 ms** (406 ms – 418 ms) | **385 ms** (377 ms – 390 ms) | better than both |
| `diff` | x86-64 | **11.5 ms** (11.1 ms – 12.7 ms) | **49.9 ms** (49.3 ms – 50.5 ms) | **38.3 ms** (37.3 ms – 39.8 ms) | better than both |
| `diff` | arm64 | **13.5 ms** (13.1 ms – 13.6 ms) | **64.5 ms** (62.4 ms – 65.0 ms) | **49.4 ms** (46.8 ms – 51.0 ms) | better than both |
| `blame` | x86-64 | **100 ms** (97.5 ms – 108 ms) | **470 ms** (465 ms – 488 ms) | **456 ms** (445 ms – 483 ms) | better than both |
| `blame` | arm64 | **236 ms** (234 ms – 237 ms) | **671 ms** (668 ms – 676 ms) | **604 ms** (602 ms – 621 ms) | better than both |
<!-- end -->

### CPU time

Of the server and every Git that it starts.

<!-- table page-cpu -->
| CPU time for a page view |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home` | x86-64 | **1.91 ms** (1.88 ms – 1.99 ms) | **93.2 ms** (86.1 ms – 102 ms) | **98.2 ms** (97.7 ms – 100 ms) | better than both |
| `home` | arm64 | **2.16 ms** (2.08 ms – 2.21 ms) | **139 ms** (133 ms – 140 ms) | **119 ms** (118 ms – 121 ms) | better than both |
| `home-small` | x86-64 | **0.34 ms** (0.33 ms – 0.35 ms) | **19.6 ms** (19.2 ms – 22.7 ms) | **8.86 ms** (8.69 ms – 12.7 ms) | better than both |
| `home-small` | arm64 | **0.39 ms** (0.38 ms – 0.41 ms) | **24.6 ms** (23.8 ms – 28.2 ms) | **11.5 ms** (10.3 ms – 13.1 ms) | better than both |
| `home-images` | x86-64 | **0.51 ms** (0.44 ms – 0.53 ms) | **19.9 ms** (18.3 ms – 26.5 ms) | too noisy | better than Forgejo |
| `home-images` | arm64 | **0.55 ms** (0.54 ms – 0.56 ms) | **24.0 ms** (22.9 ms – 27.2 ms) | too noisy | better than Forgejo |
| `dir` | x86-64 | **2.43 ms** (2.23 ms – 2.56 ms) | **136 ms** (135 ms – 144 ms) | **231 ms** (224 ms – 240 ms) | better than both |
| `dir` | arm64 | **2.94 ms** (2.86 ms – 3.02 ms) | **208 ms** (207 ms – 211 ms) | **288 ms** (286 ms – 296 ms) | better than both |
| `dir-many` | x86-64 | **3.72 ms** (3.46 ms – 4.05 ms) | **515 ms** (511 ms – 529 ms) | **268 ms** (265 ms – 285 ms) | better than both |
| `dir-many` | arm64 | **4.86 ms** (4.76 ms – 4.94 ms) | **759 ms** (756 ms – 770 ms) | **393 ms** (388 ms – 397 ms) | better than both |
| `file` | x86-64 | **0.42 ms** (0.41 ms – 0.45 ms) | **121 ms** (116 ms – 124 ms) | **177 ms** (171 ms – 190 ms) | better than both |
| `file` | arm64 | **0.49 ms** (0.49 ms – 0.53 ms) | **162 ms** (157 ms – 162 ms) | **220 ms** (218 ms – 222 ms) | better than both |
| `history` | x86-64 | **0.62 ms** (0.59 ms – 0.67 ms) | **48.7 ms** (48.0 ms – 52.0 ms) | **25.4 ms** (23.2 ms – 26.5 ms) | better than both |
| `history` | arm64 | **0.79 ms** (0.78 ms – 0.81 ms) | **64.1 ms** (63.3 ms – 65.9 ms) | **31.9 ms** (31.3 ms – 35.4 ms) | better than both |
| `history-file` | x86-64 | **0.62 ms** (0.60 ms – 0.64 ms) | **331 ms** (324 ms – 343 ms) | **310 ms** (295 ms – 330 ms) | better than both |
| `history-file` | arm64 | **0.76 ms** (0.74 ms – 0.88 ms) | **409 ms** (405 ms – 418 ms) | **384 ms** (382 ms – 393 ms) | better than both |
| `diff` | x86-64 | **0.41 ms** (0.38 ms – 0.45 ms) | **48.3 ms** (44.1 ms – 49.9 ms) | **39.3 ms** (38.2 ms – 42.8 ms) | better than both |
| `diff` | arm64 | **0.53 ms** (0.50 ms – 0.63 ms) | **61.7 ms** (61.2 ms – 65.0 ms) | **53.2 ms** (52.0 ms – 57.2 ms) | better than both |
| `blame` | x86-64 | **1.22 ms** (1.16 ms – 1.30 ms) | **512 ms** (511 ms – 534 ms) | **529 ms** (511 ms – 566 ms) | better than both |
| `blame` | arm64 | **1.64 ms** (1.54 ms – 1.67 ms) | **714 ms** (711 ms – 717 ms) | **684 ms** (679 ms – 695 ms) | better than both |
| `file-once` | x86-64 | **9.98 ms** (9.70 ms – 11.5 ms) | **57.8 ms** (56.7 ms – 64.0 ms) | **122 ms** (121 ms – 125 ms) | better than both |
| `file-once` | arm64 | **11.8 ms** (11.3 ms – 12.3 ms) | **72.9 ms** (71.7 ms – 73.7 ms) | **142 ms** (139 ms – 145 ms) | better than both |
| `diff-once` | x86-64 | **16.6 ms** (16.3 ms – 18.3 ms) | **50.6 ms** (48.6 ms – 54.1 ms) | **49.4 ms** (47.0 ms – 50.4 ms) | better than both |
| `diff-once` | arm64 | **19.1 ms** (19.0 ms – 19.2 ms) | **62.5 ms** (62.1 ms – 63.8 ms) | **59.0 ms** (57.8 ms – 60.0 ms) | better than both |
<!-- end -->

<!-- table page-cpu-nocache -->
| CPU time for a page view, nothing kept in memory |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home` | x86-64 | **378 ms** (377 ms – 412 ms) | **93.2 ms** (86.1 ms – 102 ms) | **98.2 ms** (97.7 ms – 100 ms) | worse than both |
| `home` | arm64 | **485 ms** (480 ms – 493 ms) | **139 ms** (133 ms – 140 ms) | **119 ms** (118 ms – 121 ms) | worse than both |
| `home-small` | x86-64 | **9.25 ms** (9.11 ms – 10.2 ms) | **19.6 ms** (19.2 ms – 22.7 ms) | **8.86 ms** (8.69 ms – 12.7 ms) | better than Forgejo, no clear difference to Gitea |
| `home-small` | arm64 | **11.0 ms** (10.3 ms – 11.1 ms) | **24.6 ms** (23.8 ms – 28.2 ms) | **11.5 ms** (10.3 ms – 13.1 ms) | better than Forgejo, no clear difference to Gitea |
| `home-images` | x86-64 | **42.8 ms** (41.2 ms – 45.1 ms) | **19.9 ms** (18.3 ms – 26.5 ms) | too noisy | worse than Forgejo |
| `home-images` | arm64 | **50.7 ms** (49.5 ms – 51.6 ms) | **24.0 ms** (22.9 ms – 27.2 ms) | too noisy | worse than Forgejo |
| `dir` | x86-64 | **856 ms** (847 ms – 918 ms) | **136 ms** (135 ms – 144 ms) | **231 ms** (224 ms – 240 ms) | worse than both |
| `dir` | arm64 | **1.19 s** (1.19 s – 1.20 s) | **208 ms** (207 ms – 211 ms) | **288 ms** (286 ms – 296 ms) | worse than both |
| `dir-many` | x86-64 | **147 ms** (144 ms – 155 ms) | **515 ms** (511 ms – 529 ms) | **268 ms** (265 ms – 285 ms) | better than both |
| `dir-many` | arm64 | **171 ms** (169 ms – 174 ms) | **759 ms** (756 ms – 770 ms) | **393 ms** (388 ms – 397 ms) | better than both |
| `file` | x86-64 | **16.7 ms** (15.7 ms – 18.8 ms) | **121 ms** (116 ms – 124 ms) | **177 ms** (171 ms – 190 ms) | better than both |
| `file` | arm64 | **19.4 ms** (19.0 ms – 19.6 ms) | **162 ms** (157 ms – 162 ms) | **220 ms** (218 ms – 222 ms) | better than both |
| `history` | x86-64 | **21.0 ms** (18.6 ms – 25.8 ms) | **48.7 ms** (48.0 ms – 52.0 ms) | **25.4 ms** (23.2 ms – 26.5 ms) | better than Forgejo, no clear difference to Gitea |
| `history` | arm64 | **27.1 ms** (26.4 ms – 27.4 ms) | **64.1 ms** (63.3 ms – 65.9 ms) | **31.9 ms** (31.3 ms – 35.4 ms) | better than both |
| `history-file` | x86-64 | **60.1 ms** (57.9 ms – 66.3 ms) | **331 ms** (324 ms – 343 ms) | **310 ms** (295 ms – 330 ms) | better than both |
| `history-file` | arm64 | **74.6 ms** (72.5 ms – 75.4 ms) | **409 ms** (405 ms – 418 ms) | **384 ms** (382 ms – 393 ms) | better than both |
| `diff` | x86-64 | **12.1 ms** (11.8 ms – 13.3 ms) | **48.3 ms** (44.1 ms – 49.9 ms) | **39.3 ms** (38.2 ms – 42.8 ms) | better than both |
| `diff` | arm64 | **14.3 ms** (13.9 ms – 14.4 ms) | **61.7 ms** (61.2 ms – 65.0 ms) | **53.2 ms** (52.0 ms – 57.2 ms) | better than both |
| `blame` | x86-64 | **104 ms** (101 ms – 112 ms) | **512 ms** (511 ms – 534 ms) | **529 ms** (511 ms – 566 ms) | better than both |
| `blame` | arm64 | **241 ms** (238 ms – 241 ms) | **714 ms** (711 ms – 717 ms) | **684 ms** (679 ms – 695 ms) | better than both |
<!-- end -->

### After a push

Somebody pushes one small commit to git/git, and the next one opens a page at once. All three have their default settings and were in use before. The commit changes the first page and `t/`. "What comes later" are last commits that a server leaves out of its page because finding them takes too long, and that the page then asks for by itself.

The page is asked for as soon as `git push` has ended. Within about a minute after a push, Blood Source brings the last commits that it keeps in files up to date, so somebody who comes later waits less. That is not in these numbers.

<!-- table after-push -->
Not measured yet.
<!-- end -->

### After a restart

The server was in use, is stopped and started again, and somebody opens a page right after its first answer. The machine itself was not restarted.

<!-- table restart -->
Not measured yet.
<!-- end -->

### Never opened before

The first visitor of a page, when no server knows anything about it. What Blood Source keeps in files is deleted for this. Forgejo and Gitea keep such answers in the memory of their process by default, so for them it is the same as after a restart.

<!-- table never -->
Not measured yet.
<!-- end -->

### Bytes

As they travel. Blood Source compresses its answers. Forgejo and Gitea do not by default, and many put a proxy in front that does. So nobody is called better here.

<!-- table page-bytes -->
| Answers for a page view |  | Blood Source | Forgejo | Gitea |
|---|---|---|---|---|
| `home` | x86-64 | **39.1 KB** | **758 KB** (758 KB – 758 KB) | **577 KB** |
| `home` | arm64 | **39.1 KB** | **758 KB** | **577 KB** (577 KB – 577 KB) |
| `home-small` | x86-64 | **3.48 KB** | **50.4 KB** | **55.2 KB** (55.2 KB – 55.2 KB) |
| `home-small` | arm64 | **3.49 KB** | **50.4 KB** (50.4 KB – 50.4 KB) | **55.2 KB** (55.2 KB – 55.2 KB) |
| `home-images` | x86-64 | **3.92 KB** | **51.5 KB** (51.5 KB – 51.5 KB) | **55.8 KB** (55.8 KB – 55.8 KB) |
| `home-images` | arm64 | **3.92 KB** | **51.5 KB** (51.5 KB – 51.5 KB) | **55.8 KB** (55.8 KB – 55.8 KB) |
| `dir` | x86-64 | **63.5 KB** | **1.65 MB** | **1.72 MB** (1.72 MB – 1.72 MB) |
| `dir` | arm64 | **63.5 KB** | **1.65 MB** (1.65 MB – 1.65 MB) | **1.72 MB** (1.72 MB – 1.72 MB) |
| `dir-many` | x86-64 | **21.6 KB** | **6.24 MB** | **5.52 MB** (5.52 MB – 5.52 MB) |
| `dir-many` | arm64 | **21.6 KB** | **6.24 MB** | **5.52 MB** (5.52 MB – 5.52 MB) |
| `file` | x86-64 | **49.4 KB** | **780 KB** (780 KB – 780 KB) | **911 KB** (911 KB – 911 KB) |
| `file` | arm64 | **49.4 KB** | **780 KB** | **911 KB** (911 KB – 911 KB) |
| `history` | x86-64 | **10.1 KB** | **206 KB** | **218 KB** (218 KB – 218 KB) |
| `history` | arm64 | **10.1 KB** | **206 KB** | **218 KB** |
| `history-file` | x86-64 | **9.90 KB** | **272 KB** | **284 KB** |
| `history-file` | arm64 | **9.90 KB** | **272 KB** | **284 KB** |
| `diff` | x86-64 | **5.26 KB** | **169 KB** | **178 KB** |
| `diff` | arm64 | **5.26 KB** | **169 KB** | **178 KB** |
| `blame` | x86-64 | **44.2 KB** | **4.16 MB** | **3.10 MB** (3.10 MB – 3.10 MB) |
| `blame` | arm64 | **44.2 KB** | **4.16 MB** | **3.10 MB** (3.10 MB – 3.10 MB) |
| `file-once` | x86-64 | **38.5 KB** | **150 KB** (150 KB – 150 KB) | **523 KB** (523 KB – 523 KB) |
| `file-once` | arm64 | **38.5 KB** | **150 KB** (150 KB – 150 KB) | **523 KB** (523 KB – 523 KB) |
| `diff-once` | x86-64 | **8.60 KB** | **113 KB** (113 KB – 113 KB) | **119 KB** (119 KB – 119 KB) |
| `diff-once` | arm64 | **8.60 KB** | **113 KB** (113 KB – 113 KB) | **119 KB** (119 KB – 119 KB) |
<!-- end -->

### In the browser

Chromium without a window, with the network of the machine itself, so without any delay of a network. Blood Source sends data and lets the browser draw it. Forgejo and Gitea send finished HTML. The time until the content is there is therefore the fair comparison, not that of the server.

First visit, with an empty cache, until a given text of the first screen is drawn. In this run the text only had to be in the page, not visible. From the next run on it has to be visible in the window:

<!-- table visit-first -->
| First visit, first screen |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home` | x86-64 | **180 ms** (177 ms – 209 ms) | **155 ms** (138 ms – 203 ms) | **172 ms** (144 ms – 175 ms) | no clear difference |
| `home` | arm64 | **276 ms** (264 ms – 296 ms) | **232 ms** (224 ms – 235 ms) | **204 ms** (194 ms – 228 ms) | worse than both |
| `home-small` | x86-64 | **149 ms** (133 ms – 152 ms) | **127 ms** (123 ms – 132 ms) | too noisy | worse than Forgejo |
| `home-small` | arm64 | **209 ms** (197 ms – 223 ms) | **177 ms** (144 ms – 183 ms) | **116 ms** (115 ms – 183 ms) | worse than both |
| `home-images` | x86-64 | **177 ms** (159 ms – 184 ms) | **128 ms** (105 ms – 133 ms) | **86.0 ms** (81.6 ms – 94.0 ms) | worse than both |
| `home-images` | arm64 | **248 ms** (237 ms – 253 ms) | **187 ms** (181 ms – 193 ms) | **121 ms** (121 ms – 132 ms) | worse than both |
| `dir` | x86-64 | **169 ms** (159 ms – 170 ms) | **156 ms** (149 ms – 179 ms) | **181 ms** (180 ms – 187 ms) | no clear difference |
| `dir` | arm64 | **259 ms** (247 ms – 283 ms) | **228 ms** (224 ms – 247 ms) | **219 ms** (216 ms – 236 ms) | worse than both |
| `dir-many` | x86-64 | **164 ms** (157 ms – 168 ms) | **300 ms** (288 ms – 317 ms) | **158 ms** (143 ms – 174 ms) | better than Forgejo, no clear difference to Gitea |
| `dir-many` | arm64 | **256 ms** (246 ms – 274 ms) | **522 ms** (514 ms – 530 ms) | **201 ms** (175 ms – 209 ms) | better than Forgejo, worse than Gitea |
| `file` | x86-64 | **171 ms** (168 ms – 197 ms) | **252 ms** (219 ms – 274 ms) | **295 ms** (270 ms – 318 ms) | better than both |
| `file` | arm64 | **254 ms** (226 ms – 322 ms) | **405 ms** (290 ms – 411 ms) | **391 ms** (378 ms – 396 ms) | no clear difference to Forgejo, better than Gitea |
| `history` | x86-64 | **183 ms** (175 ms – 186 ms) | **124 ms** (104 ms – 146 ms) | **111 ms** (105 ms – 116 ms) | worse than both |
| `history` | arm64 | **283 ms** (270 ms – 295 ms) | too noisy | **144 ms** (140 ms – 157 ms) | worse than Gitea |
| `history-file` | x86-64 | **189 ms** (181 ms – 196 ms) | **481 ms** (465 ms – 495 ms) | **478 ms** (467 ms – 490 ms) | better than both |
| `history-file` | arm64 | **306 ms** (285 ms – 321 ms) | **480 ms** (472 ms – 515 ms) | **498 ms** (484 ms – 511 ms) | better than both |
| `diff` | x86-64 | **159 ms** (156 ms – 164 ms) | **135 ms** (110 ms – 139 ms) | **112 ms** (110 ms – 115 ms) | worse than both |
| `diff` | arm64 | **246 ms** (228 ms – 263 ms) | **190 ms** (174 ms – 193 ms) | **173 ms** (166 ms – 182 ms) | worse than both |
| `blame` | x86-64 | **178 ms** (165 ms – 184 ms) | **703 ms** (702 ms – 712 ms) | **586 ms** (576 ms – 606 ms) | better than both |
| `blame` | arm64 | **266 ms** (230 ms – 316 ms) | **812 ms** (792 ms – 852 ms) | **648 ms** (638 ms – 652 ms) | better than both |
<!-- end -->

First visit, until the last entry is in the page too, however far down, and in directories its last commit. For `history-file` this run looked for the same text as for the first screen, so its row here says nothing more:

<!-- table visit-complete -->
| First visit, complete |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home` | x86-64 | **290 ms** (276 ms – 326 ms) | **255 ms** (246 ms – 325 ms) | **392 ms** (384 ms – 406 ms) | no clear difference to Forgejo, better than Gitea |
| `home` | arm64 | **445 ms** (427 ms – 465 ms) | **441 ms** (428 ms – 456 ms) | **815 ms** (792 ms – 839 ms) | no clear difference to Forgejo, better than Gitea |
| `home-small` | x86-64 | **149 ms** (133 ms – 152 ms) | **127 ms** (123 ms – 132 ms) | too noisy | worse than Forgejo |
| `home-small` | arm64 | **209 ms** (197 ms – 223 ms) | **177 ms** (144 ms – 183 ms) | **116 ms** (115 ms – 183 ms) | worse than both |
| `home-images` | x86-64 | **177 ms** (159 ms – 184 ms) | **128 ms** (105 ms – 134 ms) | **86.0 ms** (81.6 ms – 94.0 ms) | worse than both |
| `home-images` | arm64 | **248 ms** (237 ms – 253 ms) | **187 ms** (181 ms – 193 ms) | **121 ms** (121 ms – 132 ms) | worse than both |
| `dir` | x86-64 | **370 ms** (357 ms – 376 ms) | **378 ms** (376 ms – 385 ms) | **657 ms** (647 ms – 673 ms) | no clear difference to Forgejo, better than Gitea |
| `dir` | arm64 | **568 ms** (559 ms – 600 ms) | **647 ms** (635 ms – 659 ms) | **1.55 s** (1.51 s – 1.56 s) | better than both |
| `dir-many` | x86-64 | **1.00 s** (989 ms – 1.07 s) | **1.14 s** (1.12 s – 1.16 s) | **2.34 s** (2.29 s – 2.41 s) | better than both |
| `dir-many` | arm64 | **1.44 s** (1.40 s – 1.47 s) | **2.27 s** (2.19 s – 2.34 s) | **5.91 s** (5.77 s – 5.97 s) | better than both |
| `history` | x86-64 | **183 ms** (175 ms – 186 ms) | **124 ms** (120 ms – 146 ms) | **134 ms** (125 ms – 138 ms) | worse than both |
| `history` | arm64 | **283 ms** (270 ms – 295 ms) | too noisy | **220 ms** (205 ms – 226 ms) | worse than Gitea |
| `history-file` | x86-64 | **189 ms** (181 ms – 196 ms) | **488 ms** (467 ms – 509 ms) | **508 ms** (494 ms – 510 ms) | better than both |
| `history-file` | arm64 | **306 ms** (285 ms – 321 ms) | **520 ms** (505 ms – 535 ms) | **585 ms** (577 ms – 604 ms) | better than both |
<!-- end -->

First visit, "largest contentful paint" as Chrome defines it:

<!-- table visit-largest -->
| First visit, largest contentful paint |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home` | x86-64 | **192 ms** (176 ms – 216 ms) | **144 ms** (140 ms – 188 ms) | **152 ms** (140 ms – 168 ms) | no clear difference to Forgejo, worse than Gitea |
| `home` | arm64 | **300 ms** (272 ms – 316 ms) | **224 ms** (216 ms – 228 ms) | **208 ms** (180 ms – 224 ms) | worse than both |
| `home-small` | x86-64 | **152 ms** (152 ms – 160 ms) | **120 ms** (112 ms – 144 ms) | **108 ms** (104 ms – 112 ms) | worse than both |
| `home-small` | arm64 | **224 ms** (220 ms – 232 ms) | **156 ms** (144 ms – 168 ms) | **148 ms** (144 ms – 160 ms) | worse than both |
| `home-images` | x86-64 | **184 ms** (176 ms – 204 ms) | **120 ms** (116 ms – 120 ms) | **100 ms** (96.0 ms – 104 ms) | worse than both |
| `home-images` | arm64 | **240 ms** (228 ms – 256 ms) | **168 ms** (168 ms – 172 ms) | **148 ms** (144 ms – 152 ms) | worse than both |
| `dir` | x86-64 | **180 ms** (168 ms – 188 ms) | **136 ms** (136 ms – 152 ms) | **176 ms** (168 ms – 180 ms) | worse than Forgejo, no clear difference to Gitea |
| `dir` | arm64 | **276 ms** (264 ms – 300 ms) | **212 ms** (200 ms – 216 ms) | **196 ms** (196 ms – 212 ms) | worse than both |
| `dir-many` | x86-64 | **172 ms** (168 ms – 180 ms) | **288 ms** (272 ms – 304 ms) | **136 ms** (104 ms – 144 ms) | better than Forgejo, worse than Gitea |
| `dir-many` | arm64 | **272 ms** (252 ms – 292 ms) | **472 ms** (456 ms – 480 ms) | **152 ms** (136 ms – 156 ms) | better than Forgejo, worse than Gitea |
| `file` | x86-64 | **184 ms** (180 ms – 184 ms) | **200 ms** (180 ms – 228 ms) | **252 ms** (228 ms – 276 ms) | no clear difference to Forgejo, better than Gitea |
| `file` | arm64 | **268 ms** (240 ms – 292 ms) | **320 ms** (304 ms – 324 ms) | **320 ms** (308 ms – 324 ms) | better than both |
| `history` | x86-64 | **188 ms** (180 ms – 200 ms) | **120 ms** (120 ms – 136 ms) | **100 ms** (96.0 ms – 108 ms) | worse than both |
| `history` | arm64 | **288 ms** (276 ms – 300 ms) | **164 ms** (148 ms – 188 ms) | **132 ms** (132 ms – 136 ms) | worse than both |
| `history-file` | x86-64 | **192 ms** (180 ms – 204 ms) | **484 ms** (456 ms – 492 ms) | **476 ms** (456 ms – 476 ms) | better than both |
| `history-file` | arm64 | **308 ms** (280 ms – 320 ms) | **472 ms** (460 ms – 500 ms) | **484 ms** (472 ms – 500 ms) | better than both |
| `diff` | x86-64 | **172 ms** (168 ms – 180 ms) | **140 ms** (128 ms – 144 ms) | **80.0 ms** (76.0 ms – 136 ms) | worse than both |
| `diff` | arm64 | **260 ms** (252 ms – 272 ms) | too noisy | **116 ms** (112 ms – 120 ms) | worse than Gitea |
| `blame` | x86-64 | **164 ms** (160 ms – 172 ms) | **684 ms** (680 ms – 692 ms) | **592 ms** (584 ms – 616 ms) | better than both |
| `blame` | arm64 | **248 ms** (240 ms – 284 ms) | **788 ms** (772 ms – 864 ms) | **676 ms** (664 ms – 680 ms) | better than both |
<!-- end -->

The first visit again, with a Blood Source that keeps nothing in memory:

<!-- table visit-first-nocache -->
| First visit, first screen, nothing kept in memory |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home` | x86-64 | **191 ms** (183 ms – 216 ms) | **155 ms** (138 ms – 203 ms) | **172 ms** (144 ms – 175 ms) | no clear difference to Forgejo, worse than Gitea |
| `home` | arm64 | **261 ms** (249 ms – 277 ms) | **232 ms** (224 ms – 235 ms) | **204 ms** (194 ms – 228 ms) | worse than both |
| `home-small` | x86-64 | **151 ms** (144 ms – 159 ms) | **127 ms** (123 ms – 132 ms) | too noisy | worse than Forgejo |
| `home-small` | arm64 | **208 ms** (196 ms – 220 ms) | **177 ms** (144 ms – 183 ms) | **116 ms** (115 ms – 183 ms) | worse than both |
| `home-images` | x86-64 | **156 ms** (141 ms – 173 ms) | **128 ms** (105 ms – 133 ms) | **86.0 ms** (81.6 ms – 94.0 ms) | worse than both |
| `home-images` | arm64 | **202 ms** (201 ms – 214 ms) | **187 ms** (181 ms – 193 ms) | **121 ms** (121 ms – 132 ms) | no clear difference to Forgejo, worse than Gitea |
| `dir` | x86-64 | **182 ms** (181 ms – 196 ms) | **156 ms** (149 ms – 179 ms) | **181 ms** (180 ms – 187 ms) | worse than Forgejo, no clear difference to Gitea |
| `dir` | arm64 | **265 ms** (250 ms – 269 ms) | **228 ms** (224 ms – 247 ms) | **219 ms** (216 ms – 236 ms) | worse than both |
| `dir-many` | x86-64 | **163 ms** (158 ms – 166 ms) | **300 ms** (288 ms – 317 ms) | **158 ms** (143 ms – 174 ms) | better than Forgejo, no clear difference to Gitea |
| `dir-many` | arm64 | **244 ms** (240 ms – 272 ms) | **522 ms** (514 ms – 530 ms) | **201 ms** (175 ms – 209 ms) | better than Forgejo, worse than Gitea |
| `file` | x86-64 | **170 ms** (166 ms – 176 ms) | **252 ms** (219 ms – 274 ms) | **295 ms** (270 ms – 318 ms) | better than both |
| `file` | arm64 | **244 ms** (236 ms – 262 ms) | **405 ms** (290 ms – 411 ms) | **391 ms** (378 ms – 396 ms) | better than both |
| `history` | x86-64 | **181 ms** (177 ms – 184 ms) | **124 ms** (104 ms – 146 ms) | **111 ms** (105 ms – 116 ms) | worse than both |
| `history` | arm64 | **279 ms** (274 ms – 292 ms) | too noisy | **144 ms** (140 ms – 157 ms) | worse than Gitea |
| `history-file` | x86-64 | **197 ms** (187 ms – 202 ms) | **481 ms** (465 ms – 495 ms) | **478 ms** (467 ms – 490 ms) | better than both |
| `history-file` | arm64 | **306 ms** (302 ms – 319 ms) | **480 ms** (472 ms – 515 ms) | **498 ms** (484 ms – 511 ms) | better than both |
| `diff` | x86-64 | **164 ms** (163 ms – 171 ms) | **135 ms** (110 ms – 139 ms) | **112 ms** (110 ms – 115 ms) | worse than both |
| `diff` | arm64 | **243 ms** (237 ms – 257 ms) | **190 ms** (174 ms – 193 ms) | **173 ms** (166 ms – 182 ms) | worse than both |
| `blame` | x86-64 | **179 ms** (169 ms – 184 ms) | **703 ms** (702 ms – 712 ms) | **586 ms** (576 ms – 606 ms) | better than both |
| `blame` | arm64 | **230 ms** (215 ms – 278 ms) | **812 ms** (792 ms – 852 ms) | **648 ms** (638 ms – 652 ms) | better than both |
<!-- end -->

<!-- table visit-complete-nocache -->
| First visit, complete, nothing kept in memory |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home` | x86-64 | **577 ms** (553 ms – 593 ms) | **255 ms** (246 ms – 325 ms) | **392 ms** (384 ms – 406 ms) | worse than both |
| `home` | arm64 | **687 ms** (662 ms – 717 ms) | **441 ms** (428 ms – 456 ms) | **815 ms** (792 ms – 839 ms) | worse than Forgejo, better than Gitea |
| `home-small` | x86-64 | **152 ms** (145 ms – 159 ms) | **127 ms** (123 ms – 132 ms) | too noisy | worse than Forgejo |
| `home-small` | arm64 | **208 ms** (196 ms – 220 ms) | **177 ms** (144 ms – 183 ms) | **116 ms** (115 ms – 183 ms) | worse than both |
| `home-images` | x86-64 | **156 ms** (141 ms – 173 ms) | **128 ms** (105 ms – 134 ms) | **86.0 ms** (81.6 ms – 94.0 ms) | worse than both |
| `home-images` | arm64 | **202 ms** (201 ms – 214 ms) | **187 ms** (181 ms – 193 ms) | **121 ms** (121 ms – 132 ms) | no clear difference to Forgejo, worse than Gitea |
| `dir` | x86-64 | **1.27 s** (1.26 s – 1.29 s) | **378 ms** (376 ms – 385 ms) | **657 ms** (647 ms – 673 ms) | worse than both |
| `dir` | arm64 | **1.51 s** (1.48 s – 1.53 s) | **647 ms** (635 ms – 659 ms) | **1.55 s** (1.51 s – 1.56 s) | worse than Forgejo, no clear difference to Gitea |
| `dir-many` | x86-64 | **1.05 s** (1.03 s – 1.08 s) | **1.14 s** (1.12 s – 1.16 s) | **2.34 s** (2.29 s – 2.41 s) | no clear difference to Forgejo, better than Gitea |
| `dir-many` | arm64 | **1.51 s** (1.39 s – 1.57 s) | **2.27 s** (2.19 s – 2.34 s) | **5.91 s** (5.77 s – 5.97 s) | better than both |
| `history` | x86-64 | **181 ms** (177 ms – 184 ms) | **124 ms** (120 ms – 146 ms) | **134 ms** (125 ms – 138 ms) | worse than both |
| `history` | arm64 | **279 ms** (274 ms – 292 ms) | too noisy | **220 ms** (205 ms – 226 ms) | worse than Gitea |
| `history-file` | x86-64 | **197 ms** (187 ms – 202 ms) | **488 ms** (467 ms – 509 ms) | **508 ms** (494 ms – 510 ms) | better than both |
| `history-file` | arm64 | **306 ms** (302 ms – 319 ms) | **520 ms** (505 ms – 535 ms) | **585 ms** (577 ms – 604 ms) | better than both |
<!-- end -->

The same page again, with what the browser keeps:

<!-- table again-first -->
| Again, first screen |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home` | x86-64 | **105 ms** (98.7 ms – 117 ms) | **116 ms** (113 ms – 199 ms) | too noisy | no clear difference to Forgejo |
| `home` | arm64 | **174 ms** (155 ms – 178 ms) | **172 ms** (155 ms – 300 ms) | too noisy | no clear difference to Forgejo |
| `home-small` | x86-64 | **68.0 ms** (66.1 ms – 73.1 ms) | **77.4 ms** (73.8 ms – 84.4 ms) | **102 ms** (87.9 ms – 104 ms) | better than both |
| `home-small` | arm64 | **86.5 ms** (85.3 ms – 95.2 ms) | **98.4 ms** (96.0 ms – 111 ms) | **127 ms** (118 ms – 136 ms) | better than both |
| `home-images` | x86-64 | **78.7 ms** (72.7 ms – 80.4 ms) | **90.7 ms** (80.3 ms – 92.1 ms) | **89.9 ms** (88.2 ms – 103 ms) | no clear difference to Forgejo, better than Gitea |
| `home-images` | arm64 | **120 ms** (114 ms – 131 ms) | **114 ms** (110 ms – 125 ms) | too noisy | no clear difference to Forgejo |
| `dir` | x86-64 | **104 ms** (101 ms – 121 ms) | **294 ms** (128 ms – 332 ms) | too noisy | better than Forgejo |
| `dir` | arm64 | **176 ms** (150 ms – 183 ms) | too noisy | **180 ms** (164 ms – 554 ms) | no clear difference to Gitea |
| `dir-many` | x86-64 | **111 ms** (108 ms – 112 ms) | **329 ms** (321 ms – 788 ms) | **198 ms** (181 ms – 209 ms) | better than both |
| `dir-many` | arm64 | too noisy | **490 ms** (484 ms – 526 ms) | **187 ms** (182 ms – 224 ms) | – |
| `file` | x86-64 | too noisy | **495 ms** (254 ms – 543 ms) | too noisy | – |
| `file` | arm64 | **119 ms** (116 ms – 144 ms) | too noisy | **338 ms** (330 ms – 626 ms) | better than Gitea |
| `history` | x86-64 | **98.7 ms** (96.2 ms – 111 ms) | **98.6 ms** (96.9 ms – 99.6 ms) | **95.4 ms** (78.9 ms – 116 ms) | no clear difference |
| `history` | arm64 | **171 ms** (149 ms – 185 ms) | **131 ms** (127 ms – 148 ms) | too noisy | worse than Forgejo |
| `history-file` | x86-64 | **126 ms** (104 ms – 129 ms) | **458 ms** (449 ms – 468 ms) | **460 ms** (436 ms – 471 ms) | better than both |
| `history-file` | arm64 | **190 ms** (176 ms – 236 ms) | **514 ms** (449 ms – 530 ms) | **447 ms** (436 ms – 465 ms) | better than both |
| `diff` | x86-64 | **79.5 ms** (77.1 ms – 82.3 ms) | **114 ms** (108 ms – 140 ms) | **144 ms** (116 ms – 155 ms) | better than both |
| `diff` | arm64 | **110 ms** (99.4 ms – 119 ms) | too noisy | **168 ms** (133 ms – 239 ms) | better than Gitea |
| `blame` | x86-64 | **103 ms** (90.4 ms – 104 ms) | **650 ms** (631 ms – 659 ms) | **558 ms** (544 ms – 858 ms) | better than both |
| `blame` | arm64 | **140 ms** (128 ms – 160 ms) | too noisy | **597 ms** (566 ms – 610 ms) | better than Gitea |
<!-- end -->

<!-- table again-complete -->
| Again, complete |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home` | x86-64 | **210 ms** (192 ms – 227 ms) | **237 ms** (235 ms – 291 ms) | **386 ms** (365 ms – 439 ms) | better than both |
| `home` | arm64 | **308 ms** (290 ms – 308 ms) | **430 ms** (396 ms – 525 ms) | **817 ms** (796 ms – 905 ms) | better than both |
| `home-small` | x86-64 | **68.0 ms** (66.2 ms – 73.1 ms) | **77.4 ms** (73.8 ms – 84.4 ms) | **102 ms** (87.9 ms – 104 ms) | better than both |
| `home-small` | arm64 | **86.5 ms** (85.4 ms – 95.3 ms) | **98.4 ms** (96.0 ms – 111 ms) | **127 ms** (118 ms – 136 ms) | better than both |
| `home-images` | x86-64 | **78.7 ms** (72.8 ms – 80.4 ms) | **90.7 ms** (80.3 ms – 92.2 ms) | **89.9 ms** (88.3 ms – 103 ms) | no clear difference to Forgejo, better than Gitea |
| `home-images` | arm64 | **120 ms** (114 ms – 131 ms) | **114 ms** (110 ms – 125 ms) | too noisy | no clear difference to Forgejo |
| `dir` | x86-64 | **328 ms** (311 ms – 329 ms) | **553 ms** (432 ms – 568 ms) | **836 ms** (659 ms – 855 ms) | better than both |
| `dir` | arm64 | **445 ms** (427 ms – 449 ms) | **912 ms** (636 ms – 922 ms) | **1.53 s** (1.49 s – 1.87 s) | better than both |
| `dir-many` | x86-64 | **980 ms** (946 ms – 980 ms) | **1.25 s** (1.23 s – 1.66 s) | **2.25 s** (2.19 s – 2.30 s) | better than both |
| `dir-many` | arm64 | **1.31 s** (1.25 s – 1.43 s) | **2.40 s** (2.33 s – 2.42 s) | **6.00 s** (5.93 s – 6.06 s) | better than both |
| `history` | x86-64 | **98.7 ms** (96.2 ms – 111 ms) | **101 ms** (97.7 ms – 103 ms) | **135 ms** (123 ms – 143 ms) | no clear difference to Forgejo, better than Gitea |
| `history` | arm64 | **171 ms** (149 ms – 185 ms) | **159 ms** (153 ms – 165 ms) | **212 ms** (175 ms – 238 ms) | no clear difference |
| `history-file` | x86-64 | **126 ms** (104 ms – 129 ms) | **461 ms** (451 ms – 468 ms) | **493 ms** (485 ms – 518 ms) | better than both |
| `history-file` | arm64 | **190 ms** (176 ms – 236 ms) | **518 ms** (512 ms – 535 ms) | **570 ms** (560 ms – 598 ms) | better than both |
<!-- end -->

The very first page of a server that nobody ever asked for one:

<!-- table after-start -->
| First page after a start |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home`, first screen | x86-64 | **187 ms** (184 ms – 197 ms) | **1.20 s** (1.18 s – 1.23 s) | **1.25 s** (1.23 s – 1.25 s) | better than both |
| `home`, first screen | arm64 | **264 ms** (258 ms – 281 ms) | **1.27 s** (1.25 s – 1.29 s) | **1.28 s** (1.27 s – 1.30 s) | better than both |
| `home`, complete | x86-64 | **551 ms** (548 ms – 561 ms) | **3.33 s** (3.31 s – 3.43 s) | **3.53 s** (3.31 s – 3.54 s) | better than both |
| `home`, complete | arm64 | **679 ms** (671 ms – 698 ms) | **6.19 s** (6.14 s – 6.33 s) | **7.08 s** (6.93 s – 7.19 s) | better than both |
<!-- end -->

<!-- table travels -->
| What travels |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home`, first visit: requests | x86-64 | **36** | **11** | **13** | worse than both |
| `home`, first visit: requests | arm64 | **36** | **11** | **13** | worse than both |
| `home`, first visit: bytes | x86-64 | **236 KB** | **1.15 MB** (1.15 MB – 1.15 MB) | **876 KB** | better than both |
| `home`, first visit: bytes | arm64 | **236 KB** | **1.15 MB** (1.15 MB – 1.15 MB) | **876 KB** (876 KB – 876 KB) | better than both |
| `home`, again: requests | x86-64 | **3** | **2** | **1** | worse than both |
| `home`, again: requests | arm64 | **3** | **2** | **1** | worse than both |
| `home`, again: bytes | x86-64 | **1.62 KB** | **760 KB** (760 KB – 760 KB) | **577 KB** | better than both |
| `home`, again: bytes | arm64 | **1.62 KB** | **760 KB** (760 KB – 760 KB) | **577 KB** | better than both |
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
| `dir`, first visit: bytes | x86-64 | **260 KB** | **2.03 MB** (2.03 MB – 2.03 MB) | **2.01 MB** (2.01 MB – 2.01 MB) | better than both |
| `dir`, first visit: bytes | arm64 | **260 KB** | **2.03 MB** (2.03 MB – 2.03 MB) | **2.01 MB** (2.01 MB – 2.01 MB) | better than both |
| `dir`, again: requests | x86-64 | **3** | **1** | **2** | worse than both |
| `dir`, again: requests | arm64 | **3** | **1** | **2** | worse than both |
| `dir`, again: bytes | x86-64 | **1.64 KB** | **1.65 MB** (1.65 MB – 1.65 MB) | **1.72 MB** (1.72 MB – 1.72 MB) | better than both |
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

Blood Source uses a command of Git 2.52 and later for directories. Debian 13 has Git 2.47.3, with which it has to take a slower way. With the answers kept in memory that would not show, so nothing is kept here. In this run the two versions were measured one after the other on the same machine, not in turns:

<!-- table old-git -->
| Blood Source, nothing kept in memory |  | Server time |
|---|---|---|
| `home`, Git 2.54.1 | x86-64 | **560 ms** (547 ms – 567 ms) |
| `home`, Git 2.54.1 | arm64 | **403 ms** (399 ms – 411 ms) |
| `dir`, Git 2.54.1 | x86-64 | **1.37 s** (1.37 s – 1.38 s) |
| `dir`, Git 2.54.1 | arm64 | **950 ms** (942 ms – 956 ms) |

| Server time, nothing kept in memory |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `home`, Git 2.47.3 | x86-64 | **5.22 s** (5.14 s – 5.28 s) | **141 ms** (140 ms – 145 ms) | **112 ms** (110 ms – 115 ms) | worse than both |
| `home`, Git 2.47.3 | arm64 | **3.17 s** (3.13 s – 3.18 s) | **74.8 ms** (73.8 ms – 76.7 ms) | **66.9 ms** (66.4 ms – 68.0 ms) | worse than both |
| `dir`, Git 2.47.3 | x86-64 | **5.45 s** (5.41 s – 5.51 s) | **213 ms** (209 ms – 216 ms) | **295 ms** (286 ms – 299 ms) | worse than both |
| `dir`, Git 2.47.3 | arm64 | **3.66 s** (3.60 s – 3.67 s) | **122 ms** (114 ms – 123 ms) | **177 ms** (172 ms – 182 ms) | worse than both |
<!-- end -->

## Many at once

16 connections for 10 seconds, each asking for one page view after the other, from a mix of 9 pages, on a warm server:

<!-- table load-mixed -->
| 16 at once |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| Page views per second | x86-64 | **1,087** (1,043 – 1,104) | **13.7** (13.5 – 13.9) | **12.9** (12.8 – 13.2) | better than both |
| Page views per second | arm64 | **929** (899 – 1,005) | **13.4** (12.4 – 13.9) | **12.8** (12.0 – 12.9) | better than both |
| Median | x86-64 | **4.65 ms** (4.56 ms – 4.97 ms) | **576 ms** (553 ms – 649 ms) | **1.15 s** (1.06 s – 1.17 s) | better than both |
| Median | arm64 | **5.93 ms** (5.47 ms – 6.21 ms) | **619 ms** (583 ms – 626 ms) | **1.14 s** (1.08 s – 1.27 s) | better than both |
| 95% | x86-64 | **41.7 ms** (41.3 ms – 43.8 ms) | **3.52 s** (3.39 s – 3.63 s) | **2.70 s** (2.55 s – 2.83 s) | better than both |
| 95% | arm64 | **48.0 ms** (44.4 ms – 49.9 ms) | **3.67 s** (3.51 s – 4.18 s) | **2.92 s** (2.72 s – 3.04 s) | better than both |
| 99% | x86-64 | **46.9 ms** (46.1 ms – 49.6 ms) | **3.78 s** (3.62 s – 3.96 s) | **3.26 s** (2.97 s – 3.54 s) | better than both |
| 99% | arm64 | **54.1 ms** (49.7 ms – 56.1 ms) | **3.94 s** (3.83 s – 4.48 s) | **3.46 s** (3.12 s – 3.74 s) | better than both |
| CPU for each page view | x86-64 | **1.59 ms** (1.56 ms – 1.64 ms) | **140 ms** (136 ms – 141 ms) | **146 ms** (142 ms – 146 ms) | better than both |
| CPU for each page view | arm64 | **1.81 ms** (1.67 ms – 1.89 ms) | **141 ms** (138 ms – 151 ms) | **145 ms** (144 ms – 155 ms) | better than both |
<!-- end -->

<!-- table load-mixed-nocache -->
| 16 at once, nothing kept in memory |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| Page views per second | x86-64 | **9.95** (9.88 – 10.6) | **13.7** (13.5 – 13.9) | **12.9** (12.8 – 13.2) | worse than both |
| Page views per second | arm64 | **10.8** (10.1 – 12.0) | **13.4** (12.4 – 13.9) | **12.8** (12.0 – 12.9) | worse than both |
| Median | x86-64 | **590 ms** (518 ms – 689 ms) | **576 ms** (553 ms – 649 ms) | **1.15 s** (1.06 s – 1.17 s) | no clear difference to Forgejo, better than Gitea |
| Median | arm64 | **682 ms** (525 ms – 744 ms) | **619 ms** (583 ms – 626 ms) | **1.14 s** (1.08 s – 1.27 s) | no clear difference to Forgejo, better than Gitea |
| 95% | x86-64 | **5.72 s** (5.30 s – 5.77 s) | **3.52 s** (3.39 s – 3.63 s) | **2.70 s** (2.55 s – 2.83 s) | worse than both |
| 95% | arm64 | **5.17 s** (4.61 s – 5.56 s) | **3.67 s** (3.51 s – 4.18 s) | **2.92 s** (2.72 s – 3.04 s) | worse than both |
| 99% | x86-64 | **6.81 s** (6.33 s – 7.92 s) | **3.78 s** (3.62 s – 3.96 s) | **3.26 s** (2.97 s – 3.54 s) | worse than both |
| 99% | arm64 | **6.29 s** (5.87 s – 6.74 s) | **3.94 s** (3.83 s – 4.48 s) | **3.46 s** (3.12 s – 3.74 s) | worse than both |
| CPU for each page view | x86-64 | **199 ms** (187 ms – 201 ms) | **140 ms** (136 ms – 141 ms) | **146 ms** (142 ms – 146 ms) | worse than both |
| CPU for each page view | arm64 | **182 ms** (165 ms – 195 ms) | **141 ms** (138 ms – 151 ms) | **145 ms** (144 ms – 155 ms) | worse than both |
<!-- end -->

In this run, 200 views were shuffled at once, so a slow server that got through only some of them was asked for a slightly different mix than a fast one. From the next run on every 20 views have the same mix, and the views are counted:

<!-- table mix -->
The views of each page were not counted in this run.
<!-- end -->

The same with files and commits that nobody asked for before:

<!-- table load-once -->
| 16 at once, every page once |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| Page views per second | x86-64 | **122** (105 – 126) | **26.9** (24.3 – 27.3) | **17.7** (15.9 – 18.0) | better than both |
| Page views per second | arm64 | **122** (118 – 126) | **26.1** (25.9 – 26.8) | **16.5** (16.3 – 16.6) | better than both |
| Median | x86-64 | **118 ms** (114 ms – 138 ms) | **503 ms** (494 ms – 560 ms) | **827 ms** (811 ms – 919 ms) | better than both |
| Median | arm64 | **121 ms** (116 ms – 124 ms) | **519 ms** (493 ms – 527 ms) | **909 ms** (877 ms – 923 ms) | better than both |
| 95% | x86-64 | **244 ms** (232 ms – 273 ms) | **1.06 s** (1.05 s – 1.24 s) | **1.66 s** (1.38 s – 1.81 s) | better than both |
| 95% | arm64 | **230 ms** (226 ms – 245 ms) | **1.10 s** (1.04 s – 1.12 s) | **1.66 s** (1.64 s – 1.72 s) | better than both |
| 99% | x86-64 | **346 ms** (330 ms – 403 ms) | **1.74 s** (1.71 s – 1.94 s) | **2.25 s** (2.17 s – 2.56 s) | better than both |
| 99% | arm64 | **340 ms** (318 ms – 358 ms) | **1.76 s** (1.65 s – 1.89 s) | **2.31 s** (2.23 s – 2.37 s) | better than both |
| CPU for each page view | x86-64 | **16.3 ms** (15.8 ms – 19.0 ms) | **69.6 ms** (68.8 ms – 76.5 ms) | **102 ms** (100 ms – 115 ms) | better than both |
| CPU for each page view | arm64 | **16.3 ms** (15.8 ms – 16.9 ms) | **70.5 ms** (69.5 ms – 71.7 ms) | **109 ms** (108 ms – 110 ms) | better than both |
<!-- end -->

A server can refuse a request when it has too much to do. Such a page view has no time in the tables above, so refusing makes a server look faster. How many there were:

<!-- table refused -->
In this run a refused request would have stopped the benchmark. None was.
<!-- end -->

<!-- table limits -->
- x86-64, `clone`, Blood Source: the client used 89% of its processors, so the server could have done more.
- x86-64, `clone`, Forgejo: the client used 89% of its processors, so the server could have done more.
- x86-64, `clone`, Gitea: the client used 88% of its processors, so the server could have done more.
- x86-64, `clone-ssh`, Blood Source: the client used 89% of its processors, so the server could have done more.
- x86-64, `clone-ssh`, Forgejo: the client used 88% of its processors, so the server could have done more.
- x86-64, `clone-ssh`, Gitea: the client used 88% of its processors, so the server could have done more.
- arm64, `clone`, Blood Source: the client used 87% of its processors, so the server could have done more.
- arm64, `clone`, Forgejo: the client used 87% of its processors, so the server could have done more.
- arm64, `clone`, Gitea: the client used 87% of its processors, so the server could have done more.
- arm64, `clone-ssh`, Blood Source: the client used 88% of its processors, so the server could have done more.
- arm64, `clone-ssh`, Forgejo: the client used 88% of its processors, so the server could have done more.
- arm64, `clone-ssh`, Gitea: the client used 87% of its processors, so the server could have done more.
<!-- end -->

## Git

The client is the same Git 2.54.1, on processors of its own, over the network of the machine itself. In the large clones the client used 87% to 89% of its processors, so their times say little about the servers. The CPU time of the server says more.

<!-- table git-time -->
| Time |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `clone` | x86-64 | **19.0 s** (18.4 s – 19.1 s) | **18.7 s** (18.6 s – 19.2 s) | **19.3 s** (18.8 s – 19.5 s) | no clear difference |
| `clone` | arm64 | **18.1 s** (18.0 s – 18.1 s) | **18.1 s** (18.0 s – 18.1 s) | **18.1 s** (18.0 s – 18.2 s) | no clear difference |
| `clone-ssh` | x86-64 | **19.3 s** (19.1 s – 19.5 s) | **19.1 s** (18.6 s – 19.7 s) | **19.1 s** (18.7 s – 19.8 s) | no clear difference |
| `clone-ssh` | arm64 | **18.3 s** (18.3 s – 18.4 s) | **18.4 s** (18.4 s – 18.4 s) | **18.4 s** (18.3 s – 18.5 s) | no clear difference |
| `shallow` | x86-64 | **1.44 s** (1.43 s – 1.48 s) | **1.47 s** (1.44 s – 1.50 s) | **1.49 s** (1.42 s – 1.53 s) | no clear difference |
| `shallow` | arm64 | **1.40 s** (1.39 s – 1.40 s) | **1.40 s** (1.39 s – 1.40 s) | **1.40 s** (1.39 s – 1.41 s) | no clear difference |
| `clone-small` | x86-64 | **26.7 ms** (25.1 ms – 27.2 ms) | **29.7 ms** (28.2 ms – 31.8 ms) | **30.7 ms** (27.9 ms – 31.9 ms) | better than both |
| `clone-small` | arm64 | **29.9 ms** (28.7 ms – 30.0 ms) | **32.9 ms** (32.3 ms – 33.7 ms) | **32.4 ms** (32.1 ms – 34.4 ms) | better than Forgejo, no clear difference to Gitea |
| `clone-small-ssh` | x86-64 | **100 ms** (97.8 ms – 103 ms) | **163 ms** (159 ms – 164 ms) | **153 ms** (146 ms – 157 ms) | better than both |
| `clone-small-ssh` | arm64 | **107 ms** (107 ms – 109 ms) | **170 ms** (166 ms – 171 ms) | **161 ms** (159 ms – 167 ms) | better than both |
| `clone-images` | x86-64 | **385 ms** (374 ms – 386 ms) | **380 ms** (375 ms – 436 ms) | **386 ms** (377 ms – 393 ms) | no clear difference |
| `clone-images` | arm64 | **416 ms** (413 ms – 418 ms) | **418 ms** (417 ms – 422 ms) | **417 ms** (415 ms – 423 ms) | no clear difference |
| 8 × `shallow` at once | x86-64 | **9.43 s** (9.14 s – 9.57 s) | **9.15 s** (9.12 s – 9.56 s) | **9.37 s** (8.91 s – 9.67 s) | no clear difference |
| 8 × `shallow` at once | arm64 | **7.68 s** (7.53 s – 7.72 s) | **7.60 s** (7.55 s – 7.66 s) | **7.58 s** (7.52 s – 7.64 s) | no clear difference |
| `push` | x86-64 | **43.1 ms** (41.9 ms – 45.4 ms) | **357 ms** (354 ms – 364 ms) | **333 ms** (325 ms – 338 ms) | better than both |
| `push` | arm64 | **40.5 ms** (39.2 ms – 41.9 ms) | **285 ms** (284 ms – 291 ms) | **257 ms** (252 ms – 260 ms) | better than both |
| `push-ssh` | x86-64 | **114 ms** (113 ms – 116 ms) | **502 ms** (500 ms – 509 ms) | **460 ms** (456 ms – 466 ms) | better than both |
| `push-ssh` | arm64 | **114 ms** (114 ms – 117 ms) | **418 ms** (416 ms – 423 ms) | **380 ms** (379 ms – 387 ms) | better than both |
| `fetch` | x86-64 | **24.8 ms** (23.8 ms – 25.9 ms) | **29.6 ms** (29.4 ms – 30.1 ms) | **29.4 ms** (28.5 ms – 30.2 ms) | better than both |
| `fetch` | arm64 | **22.5 ms** (22.2 ms – 23.4 ms) | **25.7 ms** (25.4 ms – 26.3 ms) | **25.5 ms** (25.0 ms – 26.1 ms) | better than both |
| `fetch-ssh` | x86-64 | **97.7 ms** (97.3 ms – 99.5 ms) | **191 ms** (190 ms – 192 ms) | **199 ms** (197 ms – 203 ms) | better than both |
| `fetch-ssh` | arm64 | **98.7 ms** (98.4 ms – 100 ms) | **171 ms** (171 ms – 172 ms) | **166 ms** (162 ms – 170 ms) | better than both |
| `push-first` | x86-64 | **34.0 s** (33.7 s – 34.3 s) | **34.4 s** (34.2 s – 34.6 s) | **34.4 s** (34.2 s – 34.5 s) | no clear difference |
| `push-first` | arm64 | **30.9 s** (30.7 s – 31.2 s) | **31.2 s** (30.8 s – 31.4 s) | **31.0 s** (30.8 s – 31.2 s) | no clear difference |
<!-- end -->

**How much faster a small push is depends on the disk.** Blood Source answers a push only when the disk has confirmed that it is written. On a slower disk its pushes take longer, and the ratio to the two others shrinks. This is how long one such write took on the machines of the table above:

<!-- table disk-sync -->
Not measured yet.
<!-- end -->

CPU time and bytes of a small push come from 30 pushes in a row, which nobody fetched. In the table above pushes and fetches take turns, so the CPU time of a fetch was not separated and is not given.

<!-- table git-cpu -->
| CPU time of the server |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `clone` | x86-64 | **912 ms** (878 ms – 944 ms) | **1.08 s** (1.04 s – 1.09 s) | **1.12 s** (1.05 s – 1.12 s) | better than both |
| `clone` | arm64 | **1.24 s** (1.23 s – 1.25 s) | **1.30 s** (1.28 s – 1.32 s) | **1.31 s** (1.29 s – 1.33 s) | no clear difference |
| `clone-ssh` | x86-64 | **1.58 s** (1.55 s – 1.59 s) | **1.47 s** (1.42 s – 1.52 s) | **1.49 s** (1.41 s – 1.50 s) | no clear difference |
| `clone-ssh` | arm64 | **2.48 s** (2.47 s – 2.53 s) | **1.82 s** (1.78 s – 1.83 s) | **1.82 s** (1.78 s – 1.83 s) | worse than both |
| `shallow` | x86-64 | **1.91 s** (1.90 s – 1.98 s) | **1.96 s** (1.93 s – 2.00 s) | **1.98 s** (1.90 s – 2.05 s) | no clear difference |
| `shallow` | arm64 | **1.79 s** (1.78 s – 1.79 s) | **1.79 s** (1.78 s – 1.79 s) | **1.80 s** (1.78 s – 1.80 s) | no clear difference |
| `clone-small` | x86-64 | **7.63 ms** (7.36 ms – 10.0 ms) | **10.8 ms** (10.2 ms – 11.5 ms) | **10.9 ms** (9.80 ms – 18.4 ms) | better than Forgejo, no clear difference to Gitea |
| `clone-small` | arm64 | **9.66 ms** (9.35 ms – 10.0 ms) | **12.7 ms** (12.4 ms – 19.0 ms) | **12.9 ms** (12.1 ms – 18.6 ms) | better than both |
| `clone-small-ssh` | x86-64 | **32.0 ms** (29.2 ms – 34.7 ms) | **111 ms** (106 ms – 112 ms) | **99.8 ms** (91.9 ms – 107 ms) | better than both |
| `clone-small-ssh` | arm64 | **37.2 ms** (36.6 ms – 38.9 ms) | **119 ms** (117 ms – 122 ms) | **106 ms** (106 ms – 114 ms) | better than both |
| `clone-images` | x86-64 | **184 ms** (177 ms – 188 ms) | **212 ms** (205 ms – 224 ms) | **213 ms** (211 ms – 224 ms) | better than both |
| `clone-images` | arm64 | **247 ms** (243 ms – 248 ms) | **257 ms** (243 ms – 260 ms) | **251 ms** (249 ms – 256 ms) | no clear difference |
| 8 × `shallow` at once | x86-64 | **18.1 s** (17.6 s – 18.4 s) | **17.6 s** (17.5 s – 18.3 s) | **18.1 s** (17.3 s – 18.6 s) | no clear difference |
| 8 × `shallow` at once | arm64 | **14.8 s** (14.7 s – 14.9 s) | **14.8 s** (14.7 s – 14.8 s) | **14.8 s** (14.8 s – 14.9 s) | no clear difference |
| `push-first` | x86-64 | **52.6 s** (52.5 s – 52.8 s) | **60.2 s** (60.0 s – 60.5 s) | **59.5 s** (59.3 s – 59.7 s) | better than both |
| `push-first` | arm64 | **41.0 s** (40.7 s – 41.0 s) | **47.1 s** (46.7 s – 47.6 s) | **46.3 s** (46.1 s – 46.5 s) | better than both |
| each of 30 small pushes in a row | x86-64 | **29.6 ms** (29.1 ms – 31.2 ms) | **490 ms** (483 ms – 495 ms) | **444 ms** (433 ms – 453 ms) | better than both |
| each of 30 small pushes in a row | arm64 | **27.0 ms** (26.3 ms – 27.9 ms) | **351 ms** (346 ms – 363 ms) | **313 ms** (306 ms – 316 ms) | better than both |
<!-- end -->

<!-- table git-disk -->
| Written to disk |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `push-first` | x86-64 | **334 MB** | **330 MB** | **325 MB** | no clear difference |
| `push-first` | arm64 | **335 MB** | **331 MB** | **326 MB** | no clear difference |
| each of 30 small pushes in a row | x86-64 | **97.3 KB** (97.3 KB – 98.0 KB) | **26.5 KB** (22.5 KB – 26.5 KB) | **29.8 KB** | worse than both |
| each of 30 small pushes in a row | arm64 | **97.1 KB** (96.4 KB – 99.4 KB) | **26.6 KB** | **29.8 KB** | worse than both |
<!-- end -->

<!-- table git-memory -->
| Allocated memory, highest |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `push-first` | x86-64 | **161 MB** (137 MB – 161 MB) | **260 MB** (241 MB – 269 MB) | **251 MB** (249 MB – 252 MB) | better than both |
| `push-first` | arm64 | **161 MB** (161 MB – 161 MB) | **263 MB** (258 MB – 272 MB) | **248 MB** (242 MB – 256 MB) | better than both |
| 8 × `shallow` at once | x86-64 | **488 MB** (480 MB – 495 MB) | **568 MB** (556 MB – 585 MB) | **557 MB** (554 MB – 576 MB) | better than both |
| 8 × `shallow` at once | arm64 | **472 MB** (456 MB – 489 MB) | **553 MB** (541 MB – 568 MB) | **542 MB** (531 MB – 553 MB) | better than both |
<!-- end -->

### With `core.fsync=all` and `core.fsyncMethod=fsync`

Blood Source sets both for Git. Forgejo and Gitea leave this to Git's default, which syncs packs, but neither loose objects nor refs. Here both settings were made for them too. That makes Git the same for all three. It does not say that the programs sync the same: what each does with its database and its other files was not looked at.

<!-- table durable -->
| With `core.fsync=all`, `core.fsyncMethod=fsync` |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `push`: time | x86-64 | **43.1 ms** (41.9 ms – 45.4 ms) | **368 ms** (352 ms – 371 ms) | **334 ms** (330 ms – 339 ms) | better than both |
| `push`: time | arm64 | **40.5 ms** (39.2 ms – 41.9 ms) | **286 ms** (283 ms – 293 ms) | **258 ms** (254 ms – 263 ms) | better than both |
| `push-ssh`: time | x86-64 | **114 ms** (113 ms – 116 ms) | **508 ms** (504 ms – 523 ms) | **465 ms** (459 ms – 482 ms) | better than both |
| `push-ssh`: time | arm64 | **114 ms** (114 ms – 117 ms) | **424 ms** (412 ms – 430 ms) | **383 ms** (380 ms – 387 ms) | better than both |
| each of 30 small pushes in a row: CPU, until settled | x86-64 | **29.6 ms** (29.1 ms – 31.2 ms) | **493 ms** (485 ms – 503 ms) | **441 ms** (438 ms – 443 ms) | better than both |
| each of 30 small pushes in a row: CPU, until settled | arm64 | **27.0 ms** (26.3 ms – 27.9 ms) | **352 ms** (348 ms – 357 ms) | **311 ms** (307 ms – 315 ms) | better than both |
| each of 30 small pushes in a row: written | x86-64 | **97.3 KB** (97.3 KB – 98.0 KB) | **28.3 KB** (26.5 KB – 28.4 KB) | **29.8 KB** | worse than both |
| each of 30 small pushes in a row: written | arm64 | **97.1 KB** (96.4 KB – 99.4 KB) | **26.6 KB** (26.6 KB – 28.1 KB) | **29.8 KB** | worse than both |
<!-- end -->

### On another disk

How long a small push takes depends on the disk, for Blood Source more than for the others: it waits until everything is written. So the same pushes were also measured on a laptop with an SSD of its own:

<!-- table push-by-hand -->
Not measured yet.
<!-- end -->

### Why a small push costs what it costs

This is an explanation, **not a setting that anybody should use**. For each push, Git runs hooks that the server has put there. Those of Forgejo and Gitea are small scripts that start a shell, and that starts the whole program again: once each before a push, for each branch, and after it. Blood Source has a hook too, which starts its own much smaller program. Here the hooks of Forgejo and Gitea were taken away. They then no longer check whether a branch is protected, and do not notice that something was pushed.

<!-- table hooks -->
Not measured yet.
<!-- end -->

Not everything that is left is comparable either. After a push Forgejo and Gitea have more to do than Blood Source: issues that a commit mentions, CI, the activity of people. Blood Source will need more for a push too when it gets merge requests and issues, from phase 4 on.

### What comes later

Blood Source puts the packs of a repository in order by itself after the first push and after every 50. That work is **not in the tables above**, and with it the lower CPU time of `push-first` is gone: 62 s on x86-64 and 55 s on arm64 are more than what Forgejo and Gitea used there. Forgejo and Gitea have a timed task for it, which is off by default. Seen once, not five times:

<!-- table later -->
| Blood Source |  | CPU until settled | CPU 90 s later | Written until settled | Written 90 s later |
|---|---|---|---|---|---|
| First push of `git` | x86-64 | 52.6 s | 62.3 s | 334 MB | 355 MB |
| First push of `git` | arm64 | 41.2 s | 54.7 s | 335 MB | 357 MB |
| Each of 50 small pushes | x86-64 | 25.7 ms | 28.6 ms | 97.8 KB | 100 KB |
| Each of 50 small pushes | arm64 | 27.8 ms | 30.9 ms | 97.0 KB | 99.2 KB |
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
| `branch-and-diff` | arm64 | **11.8 KB** | **5.61 KB** | **6.21 KB** | worse than both |
| `file-history` | x86-64 | **19.0 KB** | **19.3 KB** | **93.8 KB** | no clear difference to Forgejo, better than Gitea |
| `file-history` | arm64 | **19.0 KB** | **19.3 KB** | **93.8 KB** | no clear difference to Forgejo, better than Gitea |
| `private-token` | x86-64 | **1.42 KB** | **1.23 KB** | **3.62 KB** | worse than Forgejo, better than Gitea |
| `private-token` | arm64 | **1.42 KB** | **1.23 KB** | **3.62 KB** | worse than Forgejo, better than Gitea |
| `errors` | x86-64 | **1.96 KB** | **1.69 KB** | **1.40 KB** | worse than both |
| `errors` | arm64 | **1.96 KB** | **1.69 KB** | **1.40 KB** | worse than both |
| `merge-request` | x86-64 | not yet | **8.56 KB** | **8.57 KB** | – |
| `merge-request` | arm64 | not yet | **8.56 KB** | **8.56 KB** | – |
| `command-line-create` | x86-64 | **6.50 KB** | **5.61 KB** | **5.45 KB** | worse than both |
| `command-line-create` | arm64 | **6.50 KB** | **5.49 KB** | **5.45 KB** | worse than both |
| `command-line-history` | x86-64 | no command | no command | **93.8 KB** | – |
| `command-line-history` | arm64 | no command | no command | **93.8 KB** | – |
| `command-line-merge-request` | x86-64 | not yet | **40.4 KB** | **40.3 KB** | – |
| `command-line-merge-request` | arm64 | not yet | **40.4 KB** | **40.4 KB** | – |
<!-- end -->

<!-- table agents-tokens -->
| Tokens |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `find-and-read` | x86-64 | **539,879** | **298,306** | **298,315** | worse than both |
| `find-and-read` | arm64 | **539,879** | **298,306** | **298,315** | worse than both |
| `find-and-read-git` | x86-64 | **520** | **520** | **520** | no clear difference |
| `find-and-read-git` | arm64 | **520** | **520** | **520** | no clear difference |
| `branch-and-diff` | x86-64 | **2,420** | **861** | **854** | worse than both |
| `branch-and-diff` | arm64 | **2,443** | **861** | **854** | worse than both |
| `file-history` | x86-64 | **6,869** | **6,916** | **34,815** | no clear difference to Forgejo, better than Gitea |
| `file-history` | arm64 | **6,869** | **6,916** | **34,815** | no clear difference to Forgejo, better than Gitea |
| `private-token` | x86-64 | **105** | **74** | **789** | worse than Forgejo, better than Gitea |
| `private-token` | arm64 | **105** | **74** | **789** | worse than Forgejo, better than Gitea |
| `errors` | x86-64 | **197** | **190** | **140** | no clear difference to Forgejo, worse than Gitea |
| `errors` | arm64 | **197** | **190** | **140** | no clear difference to Forgejo, worse than Gitea |
| `merge-request` | x86-64 | not yet | **2,505** | **2,532** | – |
| `merge-request` | arm64 | not yet | **2,501** | **2,528** | – |
| `command-line-create` | x86-64 | **143** | **189** | **185** | better than both |
| `command-line-create` | arm64 | **143** | **143** | **185** | no clear difference to Forgejo, better than Gitea |
| `command-line-history` | x86-64 | no command | no command | **398** | – |
| `command-line-history` | arm64 | no command | no command | **398** | – |
| `command-line-merge-request` | x86-64 | not yet | **140** | **173** | – |
| `command-line-merge-request` | arm64 | not yet | **140** | **173** | – |
<!-- end -->

<!-- table agents-time -->
| Time |  | Blood Source | Forgejo | Gitea | Blood Source is |
|---|---|---|---|---|---|
| `find-and-read` | x86-64 | **40.0 ms** (39.3 ms – 58.2 ms) | **126 ms** (122 ms – 127 ms) | **99.0 ms** (94.7 ms – 121 ms) | better than both |
| `find-and-read` | arm64 | **42.3 ms** (41.1 ms – 43.2 ms) | **126 ms** (122 ms – 128 ms) | **114 ms** (95.8 ms – 122 ms) | better than both |
| `find-and-read-git` | x86-64 | **120 ms** (118 ms – 130 ms) | **123 ms** (122 ms – 209 ms) | **127 ms** (123 ms – 315 ms) | no clear difference |
| `find-and-read-git` | arm64 | too noisy | too noisy | **134 ms** (133 ms – 182 ms) | – |
| `branch-and-diff` | x86-64 | **215 ms** (208 ms – 252 ms) | **827 ms** (766 ms – 1.03 s) | **732 ms** (610 ms – 950 ms) | better than both |
| `branch-and-diff` | arm64 | **249 ms** (240 ms – 254 ms) | **827 ms** (815 ms – 837 ms) | **730 ms** (725 ms – 733 ms) | better than both |
| `file-history` | x86-64 | **98.5 ms** (94.8 ms – 104 ms) | **350 ms** (337 ms – 367 ms) | **406 ms** (391 ms – 485 ms) | better than both |
| `file-history` | arm64 | **103 ms** (98.8 ms – 104 ms) | **362 ms** (356 ms – 364 ms) | **411 ms** (407 ms – 417 ms) | better than both |
| `private-token` | x86-64 | **7.78 ms** (7.53 ms – 20.8 ms) | **28.1 ms** (23.1 ms – 29.8 ms) | **15.7 ms** (14.1 ms – 86.5 ms) | better than Forgejo, no clear difference to Gitea |
| `private-token` | arm64 | **9.70 ms** (9.28 ms – 10.1 ms) | **28.2 ms** (23.8 ms – 28.9 ms) | **18.6 ms** (17.2 ms – 23.5 ms) | better than both |
| `errors` | x86-64 | **9.72 ms** (9.59 ms – 10.4 ms) | **29.6 ms** (24.7 ms – 35.7 ms) | too noisy | better than Forgejo |
| `errors` | arm64 | **11.2 ms** (10.5 ms – 11.8 ms) | **26.2 ms** (24.6 ms – 30.9 ms) | **18.0 ms** (16.8 ms – 18.1 ms) | better than both |
| `merge-request` | x86-64 | not yet | **637 ms** (599 ms – 742 ms) | **469 ms** (448 ms – 930 ms) | – |
| `merge-request` | arm64 | not yet | **659 ms** (645 ms – 686 ms) | **508 ms** (490 ms – 525 ms) | – |
| `command-line-create` | x86-64 | **239 ms** (233 ms – 366 ms) | **757 ms** (724 ms – 782 ms) | **731 ms** (695 ms – 828 ms) | better than both |
| `command-line-create` | arm64 | **260 ms** (217 ms – 271 ms) | **785 ms** (744 ms – 821 ms) | **746 ms** (718 ms – 771 ms) | better than both |
| `command-line-history` | x86-64 | no command | no command | **479 ms** (473 ms – 564 ms) | – |
| `command-line-history` | arm64 | no command | no command | **494 ms** (490 ms – 500 ms) | – |
| `command-line-merge-request` | x86-64 | not yet | **1.20 s** (1.15 s – 1.34 s) | **751 ms** (725 ms – 801 ms) | – |
| `command-line-merge-request` | arm64 | not yet | **1.24 s** (1.22 s – 1.26 s) | **817 ms** (781 ms – 841 ms) | – |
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
| agents | AMD EPYC 9V74 80-Core Processor | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 13:35 UTC | [52115777314](https://github.com/JeffreyVdb/blood-source/actions/runs/52115777314) | `166f4ef3c` | 0 |
| agents | Neoverse-N2 | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 13:35 UTC | [52115777314](https://github.com/JeffreyVdb/blood-source/actions/runs/52115777314) | `166f4ef3c` | 0 |
| browser | Intel(R) Xeon(R) 6975P-C | 4, 15.3 GiB | 7.0.0-1018-aws | 2026-12-27 13:37 UTC | [52115777314](https://github.com/JeffreyVdb/blood-source/actions/runs/52115777314) | `166f4ef3c` | 0 |
| browser | Neoverse-N2 | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 13:36 UTC | [52115777314](https://github.com/JeffreyVdb/blood-source/actions/runs/52115777314) | `166f4ef3c` | 0 |
| clone | AMD EPYC 9V45 96-Core Processor | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 13:35 UTC | [52115777314](https://github.com/JeffreyVdb/blood-source/actions/runs/52115777314) | `166f4ef3c` | 0 |
| clone | Neoverse-N2 | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 13:35 UTC | [52115777314](https://github.com/JeffreyVdb/blood-source/actions/runs/52115777314) | `166f4ef3c` | 0 |
| new-git, old-git | AMD EPYC 7763 64-Core Processor | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 13:36 UTC | [52115777314](https://github.com/JeffreyVdb/blood-source/actions/runs/52115777314) | `166f4ef3c` | 0 |
| new-git, old-git | Neoverse-V3 | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 13:36 UTC | [52115777314](https://github.com/JeffreyVdb/blood-source/actions/runs/52115777314) | `166f4ef3c` | 0 |
| pages | AMD EPYC 9V45 96-Core Processor | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 13:36 UTC | [52115777314](https://github.com/JeffreyVdb/blood-source/actions/runs/52115777314) | `166f4ef3c` | 0 |
| pages | Neoverse-N2 | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 13:36 UTC | [52115777314](https://github.com/JeffreyVdb/blood-source/actions/runs/52115777314) | `166f4ef3c` | 0 |
| push | AMD EPYC 7763 64-Core Processor | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 13:35 UTC | [52115777314](https://github.com/JeffreyVdb/blood-source/actions/runs/52115777314) | `166f4ef3c` | 0 |
| push | Neoverse-N2 | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 13:35 UTC | [52115777314](https://github.com/JeffreyVdb/blood-source/actions/runs/52115777314) | `166f4ef3c` | 0 |
| push-first, later, later-row | AMD EPYC 9V74 80-Core Processor | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 13:35 UTC | [52115777314](https://github.com/JeffreyVdb/blood-source/actions/runs/52115777314) | `166f4ef3c` | 0 |
| push-first, later, later-row | Neoverse-N2 | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 13:35 UTC | [52115777314](https://github.com/JeffreyVdb/blood-source/actions/runs/52115777314) | `166f4ef3c` | 0 |
| resources | AMD EPYC 9V45 96-Core Processor | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 13:36 UTC | [52115777314](https://github.com/JeffreyVdb/blood-source/actions/runs/52115777314) | `166f4ef3c` | 0 |
| resources | Neoverse-N2 | 4, 15.6 GiB | 7.0.0-1020-azure | 2026-12-27 13:36 UTC | [52115777314](https://github.com/JeffreyVdb/blood-source/actions/runs/52115777314) | `166f4ef3c` | 0 |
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

- **Everything that Blood Source does not do.** A forge with issues, reviews and CI has more to load, to check and to store. Some of the differences in memory, start-up time and CPU time may shrink when Blood Source gets these.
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

- **Something we cannot explain:** on arm64, the first visit of `home-images` was slower with a Blood Source that keeps answers (248 ms) than with one that keeps nothing in memory (202 ms), and the ranges do not overlap. So the browser numbers contain something that we do not know, of up to some 50 ms. Do not build on smaller differences there.
- **Virtual machines of GitHub** differ from day to day, and other people use the same hardware. The parts ran at the same time as jobs of their own, some on other processors than others, so do not compare one table with another. Within a table all three ran on the same machine, in changing order, and visits during which the machine lost more than 2% of its time to others were repeated. The two architectures are different machines: do not compare a row of one with a row of the other.
- **Memory that Go keeps.** Forgejo and Gitea are written in Go, which returns memory to the system late. What they hold right after a load can be more than what they need. Limits such as `GOMEMLIMIT` were not tried.

If you know a setting or a way that makes Forgejo or Gitea do better in one of these tasks, please [open an issue](https://github.com/JeffreyVdb/blood-source/issues). It will be measured again.
