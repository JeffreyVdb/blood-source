# Highlighting and Markdown

Two packages turn the contents of a repository into something a page can show. Both only compute: they are built with `caps: []`, so the compiler refuses any file, network or clock in them. They know nothing of Blood Source.

| Package | Does |
|---|---|
| `pkg/highlight` | Finds the language of a file and marks its words with the classes of [DESIGN.md](../DESIGN.md#code), in the shape of [WEB.md](WEB.md) |
| `pkg/markdown` | GitHub-flavoured Markdown to HTML that is safe to put into our page, with code coloured by `highlight` |

All times below are from release builds on one x86-64 machine on 2026-12-27, the best of several runs. Other machines differ.

## Highlighting

### What was compared

The corpus is 904 Blood files, 27.0 MB, 572,329 lines: `server/src` and `pkg` of this repository and the standard library of Blood 0.0.24. All candidates come from that version of [Blood](https://github.com/anomalyco/blood), MIT.

The reference is the tree-sitter grammar with corrected queries, because it is the only one that parses. The percentages say how much of the text has the same class as there.

| | Speed | All | Keywords | Types, attributes | Functions | Strings | Numbers | Plain | Costs |
|---|---|---|---|---|---|---|---|---|---|
| tree-sitter, queries as shipped | 6.6 to 6.9 MB/s | 89.95 | 100 | 74.78 | 38.16 | 99.83 | 86.46 | 99.60 | 3.6 MB of machine code for one language |
| TextMate grammar (with shiki) | 1.7 MB/s | 97.72 | 100 | 88.47 | 94.03 | 99.95 | 99.98 | 99.22 | a regular expression engine that Blood does not have |
| `pkg/syntax` | 156 MB/s | 96.15 | 99.99 | 82.61 | 93.63 | 98.08 | 96.17 | 98.44 | covers 13 languages |
| **our lexer** | about 250 MB/s | 97.91 | 99.98 | 85.83 | 99.83 | 98.22 | 99.98 | 99.81 | tables for each language |

Comments agree completely in all four.

- **tree-sitter** knows the structure of the code but is far slower than the two lexers, and each further language brings its own generated C. Blood's own `pkg/tree_sitter` cannot run this grammar, because part of it is written in C. The queries as shipped colour a called method as a property, which explains the low number for functions. 6 of the 904 files had parse errors.
- **TextMate** was measured with JavaScript's regular expressions.
- **`pkg/syntax`** treats attributes as keywords and lacks more than half of the languages we need.
- **Our lexer** is one engine that reads tables, so that Blood shares it with most other languages. What still differs from the reference is mostly a choice of the reference: it calls the parts of a module path types, and the code inside `${}` a string.

For other languages there is no such reference. They were compared with shiki on the source files of this machine. The differences that were looked at came from other ideas of what a class means: in YAML, shiki calls every bare word a string. Kotlin, SQL, Nix, Haskell, Scala, Dart, Groovy, GraphQL and HCL were only checked with examples written by hand, and SCSS, Swift, Zig and PHP with one or two files.

### Speed and memory

| File | Marks | As JSON | As HTML |
|---|---|---|---|
| Blood, 337 lines | 0.04 ms | 0.01 ms | 0.15 ms |
| Python, 763 lines | 0.13 ms | 0.06 ms | 0.23 ms |
| Rust, 1110 lines | 0.13 ms | 0.03 ms | 0.18 ms |
| JavaScript, 1427 lines | 0.07 ms | 0.06 ms | 0.10 ms |
| Lua, 1667 lines | 0.15 ms | 0.04 ms | 0.21 ms |
| Blood, 1.9 MB | 7.4 ms | 2.0 ms | 9.6 ms |

A process that did all three for the 1.9 MB needed 13 MB at its peak. The slowest hostile megabyte found took 61 ms (Rust, `a<` over and over).

### Limits

- A text above 2 MiB (`MOST_TEXT`) gets no marks. It still gets its lines.
- A line above 20,000 bytes (`MOST_LINE`) gets no marks. The lines behind it do.
- After 500 blocks of other languages in one file, further ones stay plain.
- It is a lexer: it knows words and what stands beside them, not what they refer to.
- `highlight_lines` takes the whole file and marks only the wanted lines, for the hunks of a diff.

### Adding a language

1. A variant in `Language` and a line in `known()`, both in `pkg/highlight/src/languages.blood`: its name, the endings and words behind a fence, whole file names, and programs in a `#!` line.
2. An arm in `rules_of` in `rules.blood`: keywords, types, forms of comments, strings and numbers. If it looks like no other language, a lexer of its own and an arm in `lex` in `highlight.blood`, as YAML has.
3. A test in `highlight_tests.blood` that shows real code with its marks. The tests with random and with repeated text take every language in `known()` by themselves.

## Markdown

Blood's `md` reads the Markdown. Its own HTML output is not used, because it either escapes all HTML or passes all of it on. `pkg/markdown` takes its events and writes the page itself. The comment at the top of `pkg/markdown/src/markdown.blood` lists every class in the output, with an example of each.

### Why the output is safe

- HTML is written by one writer. It knows a list of elements, escapes every byte of content, and keeps the open elements on a stack, so that everything is closed in order.
- HTML in the text is taken apart and written anew through the same functions. No byte of it is copied. Elements that are not on the list vanish and their text stays. `<script>`, `<style>`, `<svg>` and the like take their text along when their end tag is in the same piece.
- It closes and opens what a browser would close and open by itself: paragraphs, list items, rows of tables. So the browser builds the tree that was meant, and not another one.
- Addresses are `http`, `https`, `mailto`, `#...`, or a path that begins with the branch that is shown. `..` ends at the top of the repository.
- An `id` from the text gets the prefix `user-content-`. Classes, `style` and handlers from the text are dropped.

The tests hold a list of ways to smuggle in a script, each in four surroundings, and random texts. They read every page again with a strict parser of their own. During development, 580,000 random texts and 1,890 real Markdown files were also read back with [parse5](https://github.com/inikulin/parse5), a parser that follows the HTML standard: each page gave exactly the elements, attributes and text that had been written.

### The examples of the specifications

These are historical results from the former specification tests. The examples are no longer in the repository.

| | Examples | Differ | Why |
|---|---|---|---|
| CommonMark 0.31.2 | 652 | 3 | GitHub makes links of bare addresses |
| GitHub Flavored Markdown 0.29 | 672 | 13 | 9 keep strong text inside strong text, which looks the same; 3 bare addresses; 1 drops tags such as `<title>` instead of showing them |
| Extensions of cmark-gfm | 30 | 5 | 3 footnotes with our classes and labels; 1 drops `<xmp>` and the like; 1 has no HTML to compare with |

Both sides go through our writer before they are compared. So this tests how Markdown is read, not what the allow list does.

### Different from GitHub on purpose

- External images and badges are fetched through the server's signed image proxy by default, falling back to links when `markdown.image_proxy` is disabled (or the image cannot be reached): links that say "Image: ...", or inside a link just their description, so that a row of badges reads as a row of links.
- `#part` in a link to another Markdown file leads to the heading with our prefix.
- Emoji such as `:tada:`, mentions, issue numbers, formulas and Mermaid diagrams stay as they were written.
- `<picture>` selects its light-mode `<source>` when present (and `#gh-dark-mode-only` / `#gh-light-mode-only` fragments match Blood Source's light Paper surface); otherwise it shows its `<img>`. `<ruby>` shows its text only.
- A footnote can only be defined at the top level, not in a quote or a list.

### Speed and limits

| | Size | Time |
|---|---|---|
| `docs/PLAN.md` | 18 KB | 0.06 ms |
| README of Blood | 10 KB | 0.08 ms |
| README of the npm package `regex`, with much code | 55 KB | 0.38 ms |

About 90 kinds of hostile text of up to a megabyte were tried. The slowest took 71 ms (`> - ` over and over).

- A text above 1 MiB (`MOST_SOURCE`), or one whose HTML would grow beyond eight times its size and 1 MiB, is shown as plain text.
- 100 elements inside each other, addresses of 4096 bytes, titles of 1024 bytes, 500 blocks of code with colours.
