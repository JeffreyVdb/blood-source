# Performance

What pages cost, how that is measured, and what a check fails on. No number here without the command that makes it.

## Budget of the first page

`npm run build` fails when the JavaScript that a page loads, with gzip, is over its budget in `web/vite.config.ts`. It counts the entry, the chunks of the page and everything they import, and prints the sizes.

| Page | Budget | On 2026-12-28 |
|---|---|---|
| Start page | 54 KB | 53.7 KB |
| First page of a repository | 62 KB | 59.3 KB |

The first budget was 40 KB, before there was a shell. The router, the cache of pages, menus and the keyboard are on every page and come to 44 KB. The start page had 48 KB while it only showed the state of the server. Now it has repositories with a search, pushes and organisations, and needs what every other page needs for its answer, rows and times. The palette, the help sheet, go to file, the list of branches and every page load on demand. Raise a budget only for something that every visit needs, and write the reason here.

Moving all 1,389 texts into a catalogue took the start page from 50.3 to 51.2 KB and the first page of a repository from 58.3 to 58.7 KB, with the texts of errors in a file that loads only with an error. A page in the made-up language of the tests, 40% longer and full of accents, may have 2 KB more.

The first page of a repository had 60 KB until phase 4. The tabs, addresses and icons of issues, the board and merge requests are on every page of a repository, and so its budget is 62 KB. What those parts do loads with their own pages.

Noticing that the browser is signed in as somebody else now, so that nothing is changed in the name of another account, is needed on every page and took 0.5 KB. The budget of the start page went from 52 to 53 KB for it.

The way to what waits for somebody and to their merge requests is in the menu of the account, on every page. That is two addresses and their names, 0.2 KB, and the budget of the start page went from 53 to 54 KB for it. Both pages load on demand.

The board has 14.8 KB of JavaScript and 2.0 KB of CSS of its own, with gzip, which load only with its page. On the first pages it is a tab, an address and five icons. The CSS of issues (`ui/issues.css`) and of the heat map (`ui/heat.css`) loads with the pages that show them.

The pages of merge requests load on demand too. Opened directly in Chrome, with what the browser counts as `encodedBodySize`, all JavaScript and CSS of the page together:

| Page | JavaScript | CSS |
|---|---|---|
| First page of a repository, to compare | 61.5 KB | 7.6 KB |
| List of merge requests | 73.3 KB | 12.0 KB |
| A new one | 99.7 KB | 14.9 KB |
| One, with its conversation | 114.6 KB | 14.9 KB |
| Its changes | 108.9 KB | 14.9 KB |
| Its commits | 77.5 KB | 14.3 KB |

`tests/web/board.mjs` opens a board of 1,000 cards, loads 850 of them, and carries one up and down a column of 599. Nine of ten steps, until the next frame is there, took at most 20 to 55 ms in several runs beside other tests. The test fails above 150 ms.

The tab for issues, the addresses of their pages and the way to one's own issues are on every page. They fit into the budget because the files got short names, `assets/x4k2p9a.js` instead of `assets/RepoFrame-Cx81kq2D.js`: the entry lists every chunk by its name, and random letters do not compress. The tab for merge requests came after that, and what made room was a spread: `<Part {...props} />` brings 2.1 KB of Solid's code for merging properties. Two components of the first page did that and name their properties now. The start page is at its limit.

## Limits that CI tests

`tests/web/speed.mjs` runs after the other tests in the browser, alone, in the installed Chrome on x86-64. It uses `ada/atlas` with 60,000 files and a file of 50,404 lines. The limits are several times what is measured, because machines in CI are slow and uneven: they catch what becomes much slower, not a few per cent. Only the sizes are close to their limits, because they are the same on every machine. Without a slow network; that is what the sizes are for.

| What | Limit | On 2026-12-27 |
|---|---|---|
| Start page of a stranger, all that travels, with fonts and pictures | 274 KB | 270 KB |
| First page of a repository, the same | 206 KB | 204.4 KB, on 2026-12-28 |
| File of 50,404 lines, the same | 290 KB | 283 KB |
| First visit until the files are drawn | 500 ms | 59 ms |
| A click on a file, not fetched before | 200 ms | 20 ms |
| The same after the pointer rested on it | 100 ms | 15 ms |
| A frame while scrolling through 50,404 lines, median and 95% | 34 and 100 ms | 16.7 and 16.7 ms |
| Warm answer: first page of a repository, file | 10 ms | 0.3 ms |
| Warm answer: file of 50,404 lines, start page | 30 ms | 2.0 and 0.6 ms |

The first page of a repository had 204 KB until 2026-12-28. Templates, parts that are switched off and trackers elsewhere brought their buttons, tabs and texts; what only some repositories need loads when it is needed.

The two clicks are 7 each and differ by less than they vary: at this speed a frame counts for more than the question to the server.

## What fails

| Check | Fails when |
|---|---|
| `npm run build` | a page is over its budget |
| `tests/web/run.py` | the browser fetches the data of a page twice, or a letter typed in go to file takes 500 ms until it is drawn, with 60,000 paths. It took 19 ms |

Nothing fails on the times below. They depend on the machine.

## Answers and pages

On 2026-12-27, release build, Intel Core i9-14900KF, Linux 7.3, Git 2.56.1, Chrome 159, server and browser on the same machine, no network between them. The repository is a clone of `git.git`: 83,404 commits, 4,882 files, 1,204 entries in `t/`. The other has 60,000 files and is made by `tests/web/example.py`.

```sh
git clone --mirror https://github.com/git/git.git /tmp/git.git
scripts/build && tests/web/measure.py --repository /tmp/git.git build/linux-x64/blood-source
```

| Answer | Cold, median | Cold, worst | Warm, median | Warm, 95% | Size |
|---|---|---|---|---|---|
| `home` | 89.1 ms | 89.5 ms | 1.47 ms | 2.07 ms | 38.2 KB |
| `dir` at the top | 47.2 ms | 48.0 ms | 1.58 ms | 2.06 ms | 38.1 KB |
| `dir` of `t/` | 51.6 ms | 51.7 ms | 1.69 ms | 2.94 ms | 65.2 KB |
| `files` | 5.4 ms | 6.1 ms | 0.16 ms | 0.29 ms | 26.5 KB |
| `files` of 60,000 | 28.2 ms | 28.9 ms | 0.24 ms | 0.40 ms | 248.1 KB |

- **Cold** is the first question after a start of the server, 5 times. Its cache is empty, the files are in the memory of the system. Most of it is waiting on purpose: a page gives the last commits and the count of commits 40 ms each, then leaves them out.
- **Warm** is 300 questions over one connection, with those facts in the cache. The size is with gzip.
- What was left out is fetched once for each commit: the count in 334 ms, the last commits in 453 ms at the top and 975 ms in `t/`. These times are from before [answers were kept in files](#the-first-page-of-a-large-repository).

| In Chrome, until the files are drawn | Median | Worst |
|---|---|---|
| First visit, nothing in the browser | 72 ms | 123 ms |
| Opened again | 48 ms | 92 ms |
| A click on `xdiff/` (15 entries), not fetched before | 18 ms | 62 ms |
| A click on `t/` (1,204 entries), not fetched before | 28 ms | 70 ms |
| The same after the pointer has rested on it | 21 ms | 59 ms |

11 times each. A click on `t/` took 169 ms until its 1,204 rows were made in pieces, and until a row no longer read the answer of the page by itself.

### The first page of a large repository

On 2026-12-27, x86-64, Git 2.56.1, `git.git` with 82,327 commits after its maintenance, and `cache.memory_mb = 0`, so that nothing comes from memory. Medians of 5 questions, over HTTP on the same machine, which others used too. "Whole" is the answer with who last changed what, asked with `?patient=1`.

| Who last changed what is | Page | Whole, before | Whole, now | First answer, before | First answer, now |
|---|---|---|---|---|---|
| kept for this commit | top | 212 ms | 12 ms | 71 ms, without it | 14 ms |
| | `t/` | 606 ms | 14 ms | 51 ms, without it | 14 ms |
| kept for the commit before | top | 219 ms | 20 ms | 73 ms, without it | 20 ms |
| | `t/` | 624 ms | 21 ms | 51 ms, without it | 21 ms |
| kept for 20 commits before, on the first line | top | 215 ms | 29 ms | 73 ms, without it | 28 ms |
| | `t/` | 615 ms | 31 ms | 51 ms, without it | 31 ms |
| kept for 100 commits before | top | not measured | 62 ms | not measured | 50 ms, without it |
| | `t/` | not measured | 73 ms | not measured | 50 ms, without it |
| not known | top | 216 ms | 189 ms | 70 ms, without it | 50 ms, without it |
| | `t/` | 613 ms | 668 ms | 51 ms, without it | 51 ms, without it |

With the way for Git before 2.52, which has no `last-modified`, on the same Git and with medians of 3: 16 to 19 ms if it is kept, 19 to 20 ms from the commit before, 34 to 37 ms from 20 before, and 1.3 to 1.5 s if it is not known, which was 2.0 to 2.7 s.

- **Kept in files.** An answer whose search took 40 ms or more, which is what a page waits, goes to a file in `cache/last-commits/`. One for each directory, and only for the commit that the default branch is at. For `git.git` the top takes 53 KB and `t/` 127 KB.
- **From an earlier commit** only what came after it is looked at, up to 1,000 commits. Each entry is followed through the merges as `git log -1` does, to the first parent that has it as it is. If that leads around the earlier commit, the whole search runs. An answer is written anew once 20 commits have come after it.
- **After a push** to a repository with kept answers, they are brought up to date and the one for the top is made. The server looks for such repositories once a minute, and several pushes in that minute are one. The push does not wait, and this work has one process of its own, apart from those for pushes and pages. It gets 60 seconds for each repository, so what does not fit waits for the next push or visit. A repository without kept answers gets its first one from its maintenance.
- **Limits:** 20,000 entries for a directory, 2 MiB for a file, 8 MiB for a repository, 64 MiB for all. What was written longest ago goes first. Old commits and other branches never leave a file behind, so nobody can fill the disk by opening them. If the server cannot list its files, it writes none.
- **The count of commits** uses the bitmap that the maintenance writes.
- **Not quicker:** a directory that nobody has opened before, except the top. Those who open it at the same time share one search: 16 at once had `t/` after 0.7 s.

Memory at its highest with 16 questions at once for four seconds, the server and its Git processes together (Pss):

| | Before | Now, kept | Now, not known |
|---|---|---|---|
| Top, whole | 1,450 MB, 59 pages a second | 123 MB, 712 a second | 231 MB, 84 a second |
| `t/`, whole | 1,922 MB, 21 a second | 131 MB, 513 a second | 274 MB, 28 a second |

Nearly all of it was the memory of `git last-modified`: about 100 MB for each, mostly old objects that Git keeps for the next ones. That is now limited to 16 MiB for each search, which made none slower. The searches that are shared save the rest.

### Files, blame and long directories

The same machine and script; `--only-files` runs only this part, in about a minute. `convert.c` and `diff.c` are from `git.git`, the others from `tests/web/source_example.py`. 7 clicks each.

| Answer | Cold, median | Cold, worst | Warm, median | Warm, 95% | Size |
|---|---|---|---|---|---|
| `file` of 2,062 lines, C | 8.1 ms | 8.4 ms | 0.29 ms | 0.44 ms | 19.3 KB |
| `file` of 50,404 lines, Blood | 28.0 ms | 30.2 ms | 2.91 ms | 3.21 ms | 61.8 KB |
| `file`, Markdown | 8.9 ms | 9.7 ms | 0.44 ms | 0.64 ms | 3.1 KB |
| `home` with 60 images in its README | 47.4 ms | 48.5 ms | 0.53 ms | 0.73 ms | 1.6 KB |
| `blame` of `convert.c` | 74.5 ms | 83.2 ms | 1.34 ms | 1.62 ms | 41.1 KB |
| `blame` of `diff.c` | 110.6 ms | 111.2 ms | 4.39 ms | 5.44 ms | 171.3 KB |
| `dir` of 10,000 files | 28.2 ms | 29.5 ms | 5.09 ms | 7.16 ms | 17.7 KB |

- `blame` waits 100 ms at most when cold, then answers without the commits. The patient question took 429 to 638 ms for `diff.c`, once for each commit.
- Cold `home` with images: 40 ms go into looking at their sizes, on purpose. Those that were not reached have no size until the next visit.

| In Chrome, until it is drawn | Median | Worst |
|---|---|---|
| A click on `convert.c` (2,062 lines), not fetched before | 38 ms | 49 ms |
| The next file in the tree, by keyboard | 8 ms | 10 ms |
| A click on a file of 50,404 lines, not fetched before | 80 ms | 114 ms |
| A click on `t/` (1,204 entries), not fetched before | 66 ms | 103 ms |
| A click on a directory of 10,000 entries, not fetched before | 32 ms | 36 ms |
| The same, until all 10,000 rows are in the page | 1039 ms | 1052 ms |
| A click on Blame of `convert.c` | 37 ms | 91 ms |

| Scrolling, 120 frames at 60 Hz | Median frame | 95% | Worst |
|---|---|---|---|
| 50,404 lines | 16.7 ms | 16.8 ms | 16.8 ms |
| 50,404 lines, far in one go | 16.7 ms | 16.7 ms | 16.8 ms |
| Blame of `diff.c`, 7,853 lines | 16.7 ms | 16.8 ms | 16.8 ms |
| Blame of `diff.c`, 7,853 lines, far in one go | 16.7 ms | 16.7 ms | 16.8 ms |
| A directory of 10,000 entries | 16.7 ms | 16.8 ms | 16.8 ms |
| A directory of 10,000 entries, far in one go | 16.7 ms | 16.7 ms | 16.8 ms |

"Far in one go" is 8,000 pixels a frame, the others 400. No frame was late. `t/` takes longer here than in the table above, which starts from another page. Why was not looked into.

## People, organisations and exploring

On 2026-12-27, the same machine and software, release build. The server has 1,011 accounts, 5,046 repositories and 100,074 events. Whoever asks has more than 300 repositories and is in 12 organisations, and has commits on most days of the year in all 300: 65,560 counts to add up. Most of that is written straight into the database, because these pages never open a repository.

```sh
scripts/build && tests/web/measure.py --people build/linux-x64/blood-source
```

| Answer | Cold, median | Cold, worst | Warm, median | Warm, 95% | Size |
|---|---|---|---|---|---|
| `start`, signed in | 8.9 ms | 9.8 ms | 5.56 ms | 8.05 ms | 1.2 KB |
| `start`, a stranger | 3.8 ms | 4.6 ms | 3.06 ms | 3.85 ms | 0.5 KB |
| `explore`, signed in | 6.2 ms | 6.4 ms | 3.97 ms | 5.61 ms | 0.9 KB |
| `explore`, with a search | 4.9 ms | 5.1 ms | 2.84 ms | 3.79 ms | 0.8 KB |
| `explore`, the last page | 10.7 ms | 11.4 ms | 6.04 ms | 9.31 ms | 0.8 KB |
| `account`, one's own | 7.7 ms | 7.9 ms | 3.72 ms | 4.91 ms | 2.4 KB |
| `account`, for a stranger | 4.5 ms | 6.0 ms | 3.80 ms | 4.74 ms | 2.2 KB |
| Suggestions for a name | 1.6 ms | 1.7 ms | 0.47 ms | 0.57 ms | 0.7 KB |

Cold 5 times, warm 200 times. Nothing of these answers is kept in memory: rights and lists are asked anew each time. Lists go through all repositories that somebody may see, so their time grows with the number of repositories.

| In Chrome, until it is drawn | Median | Worst |
|---|---|---|
| The start page, nothing in the browser | 58 ms | 67 ms |
| The start page, opened again | 29 ms | 40 ms |
| A click from the start page to exploring | 21 ms | 24 ms |
| Exploring, nothing in the browser | 56 ms | 61 ms |
| Exploring, opened again | 25 ms | 35 ms |
| A profile with its heat map, nothing in the browser | 73 ms | 92 ms |
| A profile with its heat map, opened again | 33 ms | 43 ms |

11 times each.

## Merge requests

On 2026-12-27, the same machine, release build, load average about 10. The repository has 10,000 merge requests, 6,000 of them open, each with five checks. A third waits for a review and a quarter is assigned to somebody. They were written straight into the database and share one commit, so this measures the database and the pages, not Git. Asked 40 times in a row with a token, for bob, who wrote half of them. It was measured with a script that is not in the repository.

| Answer | Median | 95% | Size, not compressed |
|---|---|---|---|
| The list | 6.4 ms | 10.6 ms | 18.6 KB |
| The closed ones, page 100 | 6.6 ms | 7.3 ms | 19.2 KB |
| A search for a number | 3.1 ms | 3.4 ms | 1.4 KB |
| `/pulls`, those of all repositories | 7.3 ms | 9.5 ms | 17.6 KB |
| `/user/waiting`, up to 80 rows | 19.4 ms | 25.9 ms | 36.5 KB |
| One merge request | 6.2 ms | 6.5 ms | 2.7 KB |
| `/api/v1/repos/…/pulls`, 50 of them | 69.0 ms | 72.2 ms | 351 KB |

## Issues

On 2026-12-27, the same machine and software, release build, on a busy machine (load average 24 to 28 with 32 threads). The repository has 10,000 issues, 6,000 of them open, with 25,876 comments, 40 labels and 20 milestones, written straight into the database. One issue has 1,000 comments.

```sh
scripts/build && tests/web/measure.py --issues build/linux-x64/blood-source
```

| Answer | Cold, median | Cold, worst | Warm, median | Warm, 95% | Size |
|---|---|---|---|---|---|
| The list, signed in | 8.0 ms | 13.5 ms | 4.43 ms | 6.40 ms | 2.3 KB |
| The last page of the open ones | 8.7 ms | 10.2 ms | 4.86 ms | 6.97 ms | 2.4 KB |
| With a label and a milestone | 8.2 ms | 11.4 ms | 6.41 ms | 8.42 ms | 0.9 KB |
| Assigned to ada, by the last change | 10.6 ms | 10.8 ms | 4.69 ms | 6.86 ms | 2.3 KB |
| Open and closed, by the number of comments | 10.3 ms | 12.1 ms | 6.96 ms | 10.52 ms | 2.5 KB |
| A search for a word that is in many | 10.4 ms | 14.5 ms | 8.83 ms | 13.55 ms | 2.3 KB |
| A search for a word that is in none | 19.8 ms | 24.5 ms | 16.20 ms | 19.55 ms | 0.8 KB |
| An issue with a few comments | 3.4 ms | 3.8 ms | 1.69 ms | 2.20 ms | 1.4 KB |
| An issue with 1,000 comments | 7.4 ms | 8.7 ms | 4.15 ms | 5.21 ms | 6.6 KB |
| A new issue | 3.5 ms | 3.6 ms | 2.05 ms | 2.18 ms | 0.7 KB |
| Labels | 12.7 ms | 17.3 ms | 9.24 ms | 13.38 ms | 1.0 KB |
| Milestones | 3.2 ms | 3.3 ms | 1.48 ms | 1.75 ms | 0.7 KB |
| `/issues`, assigned to ada | 6.4 ms | 6.5 ms | 2.87 ms | 3.51 ms | 2.0 KB |
| `#` and a word, the suggestions | 1.7 ms | 1.7 ms | 0.49 ms | 0.59 ms | 0.8 KB |

Cold 3 times, warm 50 to 200 times. A page of the list has 30 issues. An issue with 1,000 comments shows the first 50 and the last 50. A search reads titles, texts and comments one after the other, so its time grows with them. The same goes for the numbers beside the labels.

| In Chrome, until it is drawn | Median | Worst |
|---|---|---|
| The list, nothing in the browser | 87 ms | 105 ms |
| The list, opened again | 39 ms | 49 ms |
| A click from the list to an issue | 30 ms | 41 ms |
| An issue with a few comments, nothing in the browser | 85 ms | 99 ms |
| An issue with a few comments, opened again | 34 ms | 45 ms |
| An issue with 1,000 comments, nothing in the browser | 145 ms | 181 ms |
| An issue with 1,000 comments, opened again | 93 ms | 107 ms |

11 times each.

The first measurement found that an issue took 14.2 ms, warm. For every `#1` in a text the server read all issues of the repository, because SQLite chose that order for the query. The order is now fixed in `server/src/references/finding.blood`, and that query went from 10.6 to 0.02 ms.

## Commits, diffs, branches and tags

The same day, machine and repository, with its 986 releases as tags and three more branches.

```sh
tests/web/measure.py --only-history --repository /tmp/git.git build/linux-x64/blood-source
```

| Answer | Cold | Whole, cold | Warm, median | Warm, 95% | Size |
|---|---|---|---|---|---|
| `commits`, page 1 | 24.6 ms | 26 ms | 0.78 ms | 0.95 ms | 7.7 KB |
| `commits`, after 60,000 | 42.8 ms | 42 ms | 0.86 ms | 1.00 ms | 8.6 KB |
| `/graph`, page 1 | 20.7 ms | 24 ms | 0.76 ms | 0.93 ms | 7.4 KB |
| `commits` of `Makefile` | 67.8 ms | 560 ms | 0.81 ms | 1.06 ms | 7.6 KB |
| `commits` of `xdiff/` | 34.5 ms | 63 ms | 0.59 ms | 0.81 ms | 6.4 KB |
| `commit`, an ordinary one | 20.6 ms | 22 ms | 0.36 ms | 0.47 ms | 1.7 KB |
| `compare` of v2.40.0 and v2.50.0 | 240.0 ms | 408 ms | 2.53 ms | 4.38 ms | 227.3 KB |
| `branches` | 6.5 ms | | 0.29 ms | 0.45 ms | 0.7 KB |
| `tags` | 15.5 ms | | 0.61 ms | 0.80 ms | 3.2 KB |

- **Cold** is the median of 5 starts of the server, **whole, cold** of 3: the first answer that lacks nothing, asked with `?patient=1`. Warm is 200 questions.
- The comparison is a diff of 3,197 files with 257,571 lines added and 100,914 deleted. It is made once and kept. The first answer comes without it after 200 ms, and the patient one brings it.
- **Why 200 ms for a diff:** of 400 commits of `git.git`, every 20th before v2.50.0, merges against their first parent, `git diff-tree` took 2.5 ms in the median, 174 ms for the 95th percentile and 726 ms at worst. So nearly every commit has its diff in the first answer.
- This is after the maintenance of the repository, which the server does within about a minute after a first push. It took 1 to 2 s here and writes Git's commit graph. Before it, page 1 of `commits` took 175 ms cold, because the graph gets 150 ms and then the list begins by date, and all branches and tags that have a commit took 2.9 s, which the page does not wait for.

| In Chrome, a click until it is drawn, not fetched before | Median | Worst |
|---|---|---|
| The history of `main` | 31 ms | 57 ms |
| A commit of it, with its diff | 21 ms | 44 ms |

| In Chrome, time between frames while scrolling | Median | 95% | Worst |
|---|---|---|---|
| 10,150 commits loaded, 600 pixels a frame | 16.7 ms | 16.7 ms | 17 ms |
| The comparison above, 600 pixels a frame | 16.7 ms | 16.8 ms | 33 ms |

7 clicks each, and 300 frames each. 16.7 ms is every frame of a screen with 60 a second.

## Pages while a repository is packed

On 2026-12-27, the same machine, which others used as well. [Why Git for maintenance steps back](BACKGROUND-WORK.md#priority-of-git). Server and Git run on two cores, one thread of each. Four readers on other cores ask for one commit of `git.git` after the other with `?patient=1`, 5 ms apart, each commit once, so that every page needs Git. Meanwhile a clone of `rust` with 353,000 commits and 1.2 GB is packed as a whole. Two rounds each, taking turns; the seconds are the median of both.

```sh
tests/tasks/measure_repack.py --pages /tmp/git.git --packed /tmp/rust.git BEFORE AFTER
```

| | Before | With `nice 19`, idle class and limits |
|---|---|---|
| Pages, nothing else runs, median and 99% | 27.7 ms, 90.3 ms | 22.7 ms, 63.1 ms |
| Pages during the repack, median and 99% | 32.5 ms, 86.7 ms | 26.1 ms, 79.0 ms |
| Pages asked for during the repack | 10,008 | 18,358 |
| Full repack beside the pages | 49.8 s | 77.4 s |
| Full repack alone | 24.1 s | 25.8 s |

- **No clear gain for the pages.** Without a repack both should be equally quick, and they differ by as much as during one. A repack makes the median 17% slower before and 15% after.
- **The repack does give way:** it takes about half as long again beside readers, and about the same alone.
- **Short calls of Git gain more.** Four loops of `git diff-tree -p`, without the server, on the same cores beside `git pack-objects --no-reuse-delta`: 1.4 ms in the median and 8.5 ms for 99% with nothing else, 3.8 and 21.4 ms beside it at normal priority, 2.4 and 15.8 ms with `nice 19`. One run of 7 seconds each.
- **Two threads of one core do not count as two cores.** There packing slows the others down whatever its priority is: 4.1 ms against 3.9 ms in the median of the same loops. The script refuses such a pair.
- **The idle class had no part in this.** The disk has the I/O scheduler `none`, which does not look at it.
- Git sees all 32 processors here, so the server allowed it four threads on the two cores, and two before.

**In a process of its own.** On 2026-12-28, since [the worker](BACKGROUND-WORK.md#the-worker) packs beside the repository, `rust` was packed as a whole four times by each version in turn, alone, on four processors: 26.3 s in the median before and after, between 24.5 and 28.9 s. The data directory grew from 1.3 to 2.4 GiB meanwhile and back again, with both. So the links, the syncs in `work` and bringing the packs in cost nothing that shows here. For a tiny repository they do: 0.26 to 0.30 s instead of 0.12 to 0.25 s, most of it for syncs.

`measure_repack.py` with two rounds showed no difference for the pages that others' work on the machine could not explain: during the repack the median was 54.7 ms before and 37.9 ms after, and 99% took less than 313 and 279 ms. But with nothing else running, the median was 72.8 ms before and 35.9 ms after, so the machine was simply busier during the first run. What the worker brings is that restarts do not lose the work, and that it has a limit for memory of its own.

**What the server checks itself before old packs go** ([why](BACKGROUND-WORK.md#the-server-believes-nothing-in-work)). `rust` with 3.7 million objects in one pack of 1.1 GB, packed offline with `maintenance run` twice by the version before and by this one in turn, on four processors of a machine that others used as well: as a whole 39 and 35 s before, 49 and 56 s after. The walk through all objects took 14 to 16 s of that with one thread, `verify` of the commit graph 1.8 s and of the index over all packs 0.7 s, and the rest are the hashes of the files. The walk had 1.3 GiB resident, most of it the pack that it reads. Packing what is new took 0.6 s before and 3.4 s after, because that graph and index are verified there too. Nobody waits for any of it, and no lock is held.

`git index-pack --verify`, which reads each object again, took 60 s and 166 s of processor time, so the server leaves it out.

With nothing to do, the worker as a service took 12 MB of memory, most of it the program itself, and did not wake once in 40 s.

The limits are for the memory. `git pack-objects` alone, once each, on all cores:

| | Time | Its own memory |
|---|---|---|
| `git.git` with `--no-reuse-delta`, 32 threads | 17.3 s | 1,196 MiB |
| The same, 4 threads | 21.0 s | 703 MiB |
| 40 versions of a file of 30 MB, no limit | 11.5 s | 1,428 MiB |
| The same, 4 threads | 11.2 s | 1,418 MiB |
| The same, 4 threads and 256 MiB each | 10.1 s | 631 MiB |
| The same, 4 threads and 100 MiB each | 8.1 s | 401 MiB |
| The same, 4 threads and 64 MiB each | 7.6 s | 239 MB, but the pack grows from 62.5 to 83.9 MiB |

The server uses 128 MiB, a little above the smallest that kept the pack as small. That value itself was not measured. `rust` needs 911 MiB with any of these limits, because Git keeps a list of all objects.

## Memory of Git

On 2026-12-27, the same machine, Git 2.56.1. The highest `VmData` of one process of Git, which is what `RLIMIT_DATA` counts: its own memory, without the packs that it maps. No repository had a commit graph or a bitmap, which is the worst case: a fresh import. [The limits](GIT-AND-ACCOUNTS.md#what-git-may-use) follow from this.

| | `git.git`, 0.3 GiB | `rust`, 1.2 GiB, 3.7 M objects | `linux`, 6.6 GiB, 12.2 M objects |
|---|---|---|---|
| History in the order of the graph | | 100 MiB | 477 MiB |
| Common ancestor of two branches | | 267 MiB | 837 MiB |
| Blame of a large file | 109 MiB | 169 MiB | 171 MiB |
| Comparing two far releases | 99 MiB | 207 MiB | 299 MiB |
| Archive | 47 MiB | 131 MiB | 242 MiB |
| Reading a push of everything | 251 MiB, 21 s of processor time | | 2,339 MiB, 580 s |
| Clone of everything | | | 2,870 MiB, 100 s |

- With a commit graph, which the first maintenance writes, the common ancestor in `rust` needs 19 MiB instead of 267, and the history 41.
- So nearly every question fits into 256 MiB. The few that do not are asked a second time, which costs what the first try took: up to a few seconds in `linux`, until its graph is there.
- Comparing texts takes up to 70 times their size, in the worst case that we could make: 593 MiB for two files of 8 MiB. That is why larger ones are not compared line by line.
- `git diff -M` looks for renames among at most 1,000 files on each side, as Git does by itself. 900 renamed and changed files of 5 KB took 0.6 s, and of 50 KB 6.1 s. With a limit of 300 they are not found at all. In `rust`, both limits took the same time.

And of the server (`RssAnon`), with 64 clients at once that ask for the same as fast as they can:

| | Before | After |
|---|---|---|
| A file of 5.9 MB in JSON | 1,445 MiB | 112 MiB |
| 50 commits with messages of 1 MiB, 40 clients | 1,319 MiB | 245 MiB |

Most of that was memory that was free already: the C library keeps what a thread gave back, up to 32 MiB in a piece, for each thread. The server now has it return pieces from 256 KiB on.

## A server with nothing to do

An empty data directory, nobody connected, 60 seconds after ten to settle. Before, threads looked for work several times a second. Now they sleep until a commit rings or something is due.

```sh
tests/tasks/measure_idle.py --seconds 60 BEFORE AFTER
```

| | Before | After |
|---|---|---|
| Times that a thread went to sleep | 1,091, 18.2 a second | 145, 2.4 a second |
| Processor time | 37 to 41 ms | 2.9 ms |

120 of the 145 are two threads that wait for connections: Blood's library ends each such wait after a second.

## Slow clients

How long others wait while many connections without an account, all from one address, send or read as good as nothing. The slowest of three tries. "None" is no answer in 10 seconds. The first program was the one before slow clients got [places of their own](ARCHITECTURE.md#slow-clients).

```sh
tests/git/measure_slow.py --counts 70,300,1000 BEFORE AFTER
```

| Slow connections | `/healthz` before | after | Page before | after | `git ls-remote` before | after |
|---|---|---|---|---|---|---|
| Half a head: 70 | 0 ms | 1 ms | 1 ms | 1 ms | 8 ms | 9 ms |
| Half a head: 300 | 0 ms | 1 ms | 1 ms | 1 ms | 9 ms | 9 ms |
| Half a head: 1,000 | 1 ms | 1 ms | 0 ms | 1 ms | 10 ms | 10 ms |
| A body that does not come: 70 | 999 ms | 0 ms | 1 ms | 1 ms | 8 ms | 10 ms |
| A body that does not come: 300 | 6999 ms | 1 ms | 1 ms | 1 ms | 8 ms | 9 ms |
| A body that does not come: 1,000 | none | 1 ms | 4985 ms | 1 ms | 8 ms | 10 ms |
| The same for a fetch: 70 | none | 0 ms | none | 1 ms | none | 8 ms |
| The same for a fetch: 300 | none | 1 ms | none | 1 ms | none | 10 ms |
| The same for a fetch: 1,000 | none | 1 ms | none | 1 ms | none | 10 ms |
| A file of 30 MB, not read: 70 | none | 1 ms | none | 1 ms | 9060 ms | 10 ms |
| A file of 30 MB, not read: 300 | none | 1 ms | none | 1 ms | 9078 ms | 9 ms |
| A file of 30 MB, not read: 1,000 | none | 1 ms | none | 1 ms | 9006 ms | 9 ms |
| An archive, not read: 70 | none | 0 ms | none | 1 ms | 9765 ms | 9 ms |
| An archive, not read: 300 | none | 0 ms | none | 1 ms | 9729 ms | 8 ms |
| An archive, not read: 1,000 | none | 1 ms | none | 1 ms | 9496 ms | 9 ms |
| A clone, not read: 70 | none | 0 ms | none | 1 ms | none | 9 ms |
| A clone, not read: 300 | none | 1 ms | none | 1 ms | none | 9 ms |
| A clone, not read: 1,000 | none | 0 ms | none | 1 ms | none | 9 ms |

A clone of a small repository from the same address took 157 to 258 ms beside all of these, and 160 ms alone.

**Without slow clients** nothing got slower that could be told from noise, except the smallest answer. Both programs in turn, ten rounds, the median, on a machine with 32 cores that others used too:

| | Before | After |
|---|---|---|
| `/healthz` over 16 connections | 219,000 a second | 204,000 a second |
| The data of a page over 1 connection | 0.24 ms | 0.23 ms |
| The same over 16 | 20,300 a second | 20,000 a second |
| Clone of 30 MB over HTTP | 162 ms | 163 ms |
| 4 of them at once | 205 ms | 201 ms |
| 16 small clones at once | 58 ms | 60 ms |
| Clone of 30 MB over SSH | 324 ms | 324 ms |
