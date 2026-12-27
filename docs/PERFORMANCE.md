# Performance

What pages cost, how that is measured, and what a check fails on. No number here without the command that makes it.

## Budget of the first page

`npm run build` fails when the JavaScript that a page loads, with gzip, is over its budget in `web/vite.config.ts`. It counts the entry, the chunks of the page and everything they import, and prints the sizes.

| Page | Budget | On 2026-12-27 |
|---|---|---|
| Start page | 48 KB | 44.4 KB |
| First page of a repository | 60 KB | 55.7 KB |

The first budget was 40 KB, before there was a shell. The router, the cache of pages, menus and the keyboard are on every page and come to 44 KB. The palette, the help sheet, go to file and every page load on demand. Raise a budget only for something that every visit needs, and write the reason here.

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
| `home` | 86.8 ms | 87.8 ms | 1.76 ms | 2.20 ms | 49.5 KB |
| `dir` at the top | 46.8 ms | 47.1 ms | 1.67 ms | 2.23 ms | 49.5 KB |
| `dir` of `t/` | 50.8 ms | 51.3 ms | 1.85 ms | 2.98 ms | 76.6 KB |
| `files` | 5.7 ms | 5.9 ms | 0.16 ms | 0.25 ms | 26.5 KB |
| `files` of 60,000 | 31.5 ms | 33.6 ms | 0.22 ms | 0.39 ms | 248.1 KB |

- **Cold** is the first question after a start of the server, 5 times. Its cache is empty, the files are in the memory of the system. Most of it is waiting on purpose: a page gives the last commits and the count of commits 40 ms each, then leaves them out.
- **Warm** is 300 questions over one connection, with those facts in the cache. The size is with gzip.
- What was left out is fetched once for each commit: the count in 340 ms, the last commits in 443 ms at the top and 962 ms in `t/`.

| In Chrome, until the files are drawn | Median | Worst |
|---|---|---|
| First visit, nothing in the browser | 121 ms | 156 ms |
| Opened again | 89 ms | 121 ms |
| A click on `xdiff/` (15 entries), not fetched before | 16 ms | 73 ms |
| A click on `t/` (1,204 entries), not fetched before | 169 ms | 194 ms |
| The same after the pointer has rested on it | 128 ms | 147 ms |

11 times each. A click on `t/` is mostly the browser laying out 1,204 rows. Smaller directories don't have that.

## Commits, diffs, branches and tags

The same day, machine and repository, with its 986 releases as tags and three more branches.

```sh
tests/web/measure.py --part history --repository /tmp/git.git build/linux-x64/blood-source
```

| Answer | Cold | Whole, cold | Warm, median | Warm, 95% | Size |
|---|---|---|---|---|---|
| `commits`, page 1 | 23.0 ms | 26 ms | 0.73 ms | 0.94 ms | 7.7 KB |
| `commits`, after 60,000 | 39.7 ms | 40 ms | 0.86 ms | 1.05 ms | 8.5 KB |
| `/graph`, page 1 | 21.1 ms | 23 ms | 0.73 ms | 0.91 ms | 7.4 KB |
| `commits` of `Makefile` | 68.2 ms | 561 ms | 0.81 ms | 1.04 ms | 7.6 KB |
| `commits` of `xdiff/` | 31.1 ms | 59 ms | 0.61 ms | 0.86 ms | 6.3 KB |
| `commit`, an ordinary one | 21.1 ms | 21 ms | 0.36 ms | 0.49 ms | 1.7 KB |
| `compare` of v2.40.0 and v2.50.0 | 381.9 ms | 394 ms | 2.52 ms | 4.40 ms | 227.3 KB |
| `branches` | 6.2 ms | | 0.28 ms | 0.45 ms | 0.7 KB |
| `tags` | 15.1 ms | | 0.69 ms | 0.85 ms | 3.2 KB |

- **Cold** is the median of 5 starts of the server, **whole, cold** of 3: the first answer that lacks nothing, asked with `?patient=1`. Warm is 200 questions.
- The comparison is a diff of 3,197 files with 257,571 lines added and 100,914 deleted. It is made once and kept.
- This is after the maintenance of the repository, which the server does within about a minute after a first push. It took 1.6 s here and writes Git's commit graph. Before it, page 1 of `commits` took 360 ms cold, and all branches and tags that have a commit took 2.9 s, which the page does not wait for.

| In Chrome, a click until it is drawn, not fetched before | Median | Worst |
|---|---|---|
| The history of `main` | 35 ms | 60 ms |
| A commit of it, with its diff | 25 ms | 36 ms |

| In Chrome, time between frames while scrolling | Median | 95% | Worst |
|---|---|---|---|
| 10,250 commits loaded, 600 pixels a frame | 16.7 ms | 16.8 ms | 33 ms |
| The comparison above, 600 pixels a frame | 16.7 ms | 16.7 ms | 17 ms |

7 clicks each, and 300 frames each. 16.7 ms is every frame of a screen with 60 a second.
