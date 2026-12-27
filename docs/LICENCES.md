# Recognising licences

`bs.licences` (`server/src/licences/`) says which licence a file is. It is a library: names and bytes in, an answer out. It knows nothing of HTTP, Git or the database. The page and the API are described in [PLAN.md](PLAN.md#reading-source-phase-3) and [WEB.md](WEB.md).

It never guesses. A text is a licence only if every word of it is there, in the same order, and if nothing else in the file could change what it says. Everything else is a "Custom licence".

## How to ask

1. Of the files in the top directory, take those for which `is_candidate` is true. If a directory passes `is_licence_directory`, take all files in it.
2. Give the name and the content of each to `read`. The answer is one of:
   - `Empty`: not a single word.
   - `Known(licences)`: these licences, and nothing else.
   - `Custom { contains }`: something in it is not known. `contains` names the licences whose complete text or notice, or whose SPDX line, is in the file as well. Show them as "contains the text of", never as the licence of the project.
3. `together` puts the answers for several files into one list, each licence once.

`Found.spdx()` is the identifier and `Found.link()` the page of SPDX. `Licence.about()` has the name, what is permitted, required and excluded as rules with a `code()`, and whether the OSI or the FSF accept the licence. The Business Source License, the Server Side Public License and the Elastic License are accepted by neither, so `is_open()` is false for them.

At most 256 KiB of a file are read. A longer file is custom, because nobody looked at the rest. For the same reason, licence files after the first 60 of a repository are listed as custom, and at most 100 are listed.

## How it decides

**Words.** `words.blood` turns the text into words, after the [matching guidelines of SPDX](https://spdx.github.io/spdx-spec/v3.0.1/annexes/license-matching-guidelines-and-templates/): case, blanks, line ends, quotes, dashes, comment marks and Markdown do not count, "©" and "(c)" are "copyright", `https` is `http`, and "licence" is "license". Unlike the guidelines, it ignores all punctuation. A licence that differs only in a comma is recognised.

**Fingerprints.** For each licence `fingerprints.blood` has the number of words in each fixed part and their hashes. Between those parts it allows only what the template of SPDX allows: a part that some copies lack, one of several wordings, the number of a list item, or up to 24 words for a name. A word such as "not", "must" or "commercial" ends such a name, so a condition cannot hide there.

There is no measure of likeness and no threshold. A quick hash finds the place, and BLAKE3 (its first 64 bits) confirms the words.

**The rest of the file.** What lies outside the licences found has to be harmless, line by line:

- a title, made only of words such as "the", "licensed under" and words from the names of the licences that were found. "Apache License" above the text of MIT is not harmless
- a copyright notice without any word about rights, conditions or use
- a line with `SPDX-License-Identifier`, with nothing but comment characters before it
- the parameters of the Business Source License. They change what is allowed, which is why its summary refers to the file

So MIT with the Commons Clause, with "not" inserted, or with "Not for commercial use" below it is custom. So is a file that explains in sentences of its own which part has which licence. That is on purpose.

**Several licences.** All that are found are listed, in the order of the file.

**SPDX lines.** A file with nothing but `SPDX-License-Identifier: MIT OR Apache-2.0` counts, and both are listed with `Evidence.Tag`. Whether it said "or" or "and" is not kept. An exception (`WITH`) or an unknown identifier makes the file custom.

**Notices.** So does the notice that Apache, the GNU licences and the MPL want in source files, with `Evidence.Notice`. Many projects put only that into `LICENSE`.

### GNU licences: "only" or "or later"

The text is the same for both, so it cannot tell. Then `said` is `Unsaid`, and the identifier has no ending: `GPL-3.0`. SPDX calls that form [outdated](https://spdx.org/licenses/GPL-3.0.html) and defines it as "only". We use it anyway, because either of the new identifiers would claim something that nobody wrote. `Said.code()` is what answers call it, and the interface has a sentence for each.

`GPL-3.0-only` or `GPL-3.0-or-later` is the answer if the file has the notice of the licence, an SPDX line, or is named like that, as in `LICENSES/GPL-3.0-or-later.txt`. The example of a notice at the end of the GPL itself does not count. If one place says "only" and another "or later", `said` is `Both`, and the identifier has no ending either. In an SPDX line, `GPL-2.0` means "only", because there the definition of SPDX applies.

### What it does not see

- A sentence in a copyright notice that limits something without using any word of the list `TELLING` in `matching.blood`, for example in another language than English.
- Differences in punctuation.
- Variants that SPDX does not list. They are custom, although a person might call them BSD or MIT.
- `MPL-2.0-no-copyleft-exception`, `OFL-1.1-RFN` and `OFL-1.1-no-RFN` have the same text as `MPL-2.0` and `OFL-1.1`, and are reported as those.
- A project name alone on a line above the licence makes it custom, since a line like that could also say "Academic edition".

On 1,052 different licence files of a developer's machine (packages of Arch Linux, npm, Python and Ruby), 461 were known. Of the others, those looked at had additions, several parts, or a licence or wording that is not on our list. We compared a part of the 461 with the texts of SPDX and found no wrong one.

## Where the data comes from

Looked up on 2026-12-27. This is what we found, not legal advice.

| Source | Terms | What we use |
|---|---|---|
| [spdx/license-list-data](https://github.com/spdx/license-list-data) v3.29.0 | No licence file. Its README refers to the next one | Templates and notices, only to compute hashes |
| [spdx/license-list-XML](https://github.com/spdx/license-list-XML) | No licence file. The maintainers wrote that they are fine with CC0 "to the extent anything here is copyrightable" ([#1044](https://github.com/spdx/license-list-XML/issues/1044), [#986](https://github.com/spdx/license-list-XML/issues/986)), but both issues were closed and the repository still does not say so | Nothing. Our list of words with two spellings has those that occur in the texts we recognise |
| [spdx.org](https://spdx.org/licenses/) | Refers to the [terms of the Linux Foundation](https://www.linuxfoundation.org/legal/terms): CC BY 3.0 unless stated otherwise | Names, identifiers, and what OSI and FSF say, as facts |
| [Matching guidelines of SPDX](https://spdx.github.io/spdx-spec/v3.0.1/annexes/license-matching-guidelines-and-templates/) | CC BY 3.0 | What does not count when texts are compared, in our own words and code. "Owner" for "holder" is from there |
| [choosealicense.com](https://github.com/github/choosealicense.com#license) | Content CC BY 3.0, code MIT | The idea of three lists with fixed rules, such as commercial use or stating changes, and that some rules hold for files or a library only. No sentence of it, and no list of which rule belongs to which licence |
| [BLAKE3](https://github.com/BLAKE3-team/BLAKE3) | CC0 1.0 or Apache 2.0 | `scripts/pack-licences` has the algorithm in Python, for one block at a time. It is not shipped: the binary uses that of Blood |

That is not clear enough to put the texts into a repository under MIT. The texts themselves also belong to their authors. So:

- The repository and the binary have **hashes and numbers of words only**, about 29 KB.
- The tests need the texts. `scripts/setup` downloads them into `build/downloads/licences` and checks them against `scripts/licences.lock`. They are never packed.
- The summaries in `about.blood`, and the words for their rules in `locales/en-GB.po`, were written for this project. On 2026-12-27 all 36 were compared with the texts of the licences, and eight were corrected.

## How to add a licence

1. Add its identifier and the name of SPDX's file to `TEXTS` in `scripts/pack-licences`, and its variant to `VARIANTS`.
2. Run `scripts/pack-licences`. It downloads the templates of the version in `LIST` and writes `fingerprints.blood`. `--show` (after a directory that has the templates) prints how they were understood.
3. In `about.blood`, add the variant to `Licence` and `LICENCES`, its identifier to `Licence.id`, and its summary to `Licence.about`. Read the licence itself for that. Use the rules that are there, and add one only if none fits: with a code in `about.blood`, its words in `locales/en-GB.po`, and a line in `web/src/features/licence/rules.ts`. A test fails if the interface has no words for a code. `title_words` are the words that its titles have.
4. Add its text to `scripts/licences.lock` and run `scripts/setup`.
5. Run the tests. They try every licence with changes that must not matter and changes that must. The number of licences is in a test too.

If copies in the wild differ from the template, add the variant to `PATCHES` with the reason. Do that only for wordings that mean the same.

`words.blood` and `words` in `scripts/pack-licences` have to make the same words. If they do not, the tests fail.

## Speed

A release build, one core of an i9-14900KF:

| File | Time |
|---|---|
| Median of 86 licence files, most of them the texts of SPDX | 0.02 ms |
| AGPL-3.0, 34 KB | 0.4 ms |
| Slowest of the 1,052 files above (370 KB) | 1.7 ms |
| Slowest of 17 hostile files of about 256 KiB or more | 3 to 5 ms |

The time grows with the length of the text: a fingerprint is tried only where its first three words are, and at most 200 times in a file.
