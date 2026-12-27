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
