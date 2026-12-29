---
name: Blood Source
description: A Git forge drawn as a blood-donor poster, where history is a system of vessels
colors:
  scarlet: "#cf0f27"
  crimson: "#8f0a20"
  clot: "#3a0510"
  blush: "#ffe1da"
  serum: "#fff1ed"
  coral: "#ff5257"
  dimple: "#c40f27"
  nucleus: "#6f3f98"
  plasma: "#ffc24d"
  bruise: "#8a2c3a"
  bone: "#fff3ee"
  paper: "#fff8f5"
  pass: "#1f6f63"
  added: "#d3e2fc"
  added-word: "#a9c8fb"
  removed: "#ffd2b8"
  removed-word: "#ffb184"
  syn-keyword: "#a30d22"
  syn-type: "#17568c"
  syn-string: "#7f4300"
  syn-comment: "#75505a"
  flow-1: "#ba3a4b"
  flow-2: "#db4350"
  flow-3: "#ff6661"
  flow-4: "#ff8f88"
  flow-5: "#ffbab1"
  hairline: "#e9bdb8"
  edge: "#a9545f"
typography:
  display:
    fontFamily: "Bagel Fat One, system-ui, sans-serif"
    fontWeight: 400
    lineHeight: 0.95
  body:
    fontFamily: "Hanken Grotesk, system-ui, sans-serif"
    fontWeight: 450
    lineHeight: 1.5
  code:
    fontFamily: "Ubuntu Sans Mono, ui-monospace, SF Mono, Menlo, Consolas, monospace"
    fontWeight: 400
---

# Design System: Blood Source

## Overview

**Creative North Star: "The Donor Poster"**

Blood Source looks like a mid-century blood-donor poster: one flat field of scarlet, big cut-paper cells, dark vessels that run off the edges, and fat soft lettering. It was chosen on 2026-12-26 over an airbrushed bloodstream and the usual dark developer page. The approved picture is `.impeccable/mocks/decision/assigned.png`.

The vessels are Git. A commit graph already looks like a vascular system: branches leave the trunk, carry something, and join it again. Here that likeness is the interface. Whatever is drawn as blood says something true about a repository, and what says nothing is kept to backgrounds and rare set pieces.

It is bright, flat, round and printed. It keeps away from the black pages with one red accent that Blood's own site and Blood Code have.

**Key Characteristics:**
- Scarlet is the ground, not an accent
- Flat ink and cut paper: no gloss, glow, glass or 3D
- Vessels carry structure, cells carry commits
- Round, heavy, friendly display type against a plain sans
- Blood as life and flow, never as injury

### What the blood means

| Drawn as | Stands for |
|---|---|
| Vessel | A branch. It leaves its parent in the direction of flow and joins it the same way. |
| Artery, the widest vessel | The default branch. |
| Width of a vessel | The number of commits it carries, on a logarithmic scale and within a limit. |
| Red cell | A commit. |
| Larger red cell | A merge commit. |
| White cell with a violet nucleus | A release tag. Rare, pale, and visible from far away. |
| Closed, rounded end | The tip of a branch. |
| Clot, a dark lump that blocks a vessel | A merge conflict or a failed check. |
| White cells arriving at a clot | Somebody is working on it. |
| Pale, thin, empty vessel | Nothing here yet, or a stale branch. |
| Cells in the heat map | The commits of one day: larger and brighter with more. A day without any is a speck of the wall. |
| Platelets, the small fragments | Decoration only. |

### Imagery

Two kinds of pictures, one hand:
- **Drawn by code** from Git data: the commit graph and everything in the interface. `ui/vessel.js` has the shapes, `ui/graph.js` draws a graph from the output of `git log`, and `git log ... | node design/graph.mjs` tries it on any repository.
- **Printed plates**, originals in `design/art/`, shipped ones in `ui/art/`: generated illustrations for the landing page, empty states and social cards. New ones take `.impeccable/mocks/decision/assigned.png` as style reference, contain no text, and keep their prompt in a `.png.json` file beside them.

| Plate | For | Before it ships |
|---|---|---|
| `hero-flow.png` | Landing page, social card; the left side is free for a headline | |
| `merge.png` | Explaining a merge | |
| `release.png` | Releases | |
| `empty.png` | A repository without commits | |
| `conflict.png` | Merge conflicts | Draft: the waiting cells lie beside the vessels instead of in them. Redraw it. |
| `pattern.png` | Quiet backgrounds without text | Repeats without cut cells, but with a faint seam in tone. |

The originals stand on about #d30219. The WebP files in `ui/art/` have been shifted to Scarlet, so that they run on into a flat ground.

### Motion

Cells drift along their vessel in the direction of history, slowly, and at three depths with three speeds. A push sends one bolus of cells up its branch, once. Nothing loops beside text that is being read. With `prefers-reduced-motion` all of it is a still, and any page that moves by itself has a visible pause control.

## Colors

A few inks on scarlet, as if each cost a separate screen.

### Primary
- **Scarlet** (#cf0f27): the ground of posters and of the bar; links and the main action on Serum and Paper. It is close to the brightest red that still carries Blush text at 4.5:1.
- **Crimson** (#8f0a20): vessel walls, and large background cells as an overprint on Scarlet.

### Secondary
- **Coral** (#ff5257) with **Dimple** (#c40f27): red cells. On Scarlet, Coral has only 1.8:1, so a cell that carries information always lies in a dark vessel (5.5:1).
- **Flow 1 to 5** (#ba3a4b, #db4350, #ff6661, #ff8f88, #ffbab1): the cells of the heat map, from few commits to many. One hue that gets lighter, only on Clot, and always together with the size of the cell.
- **Nucleus** (#6f3f98): the violet of stained white cells. It belongs to releases and tags, and to nothing else.

### Tertiary
- **Plasma** (#ffc24d): waiting and attention, such as a running check or an unsaved change. Always with Clot text on it.
- **Pass** (#1f6f63): a check that passed. A teal, because a leaf green next to red is lost to red-green colour blindness.
- **Added** (#d3e2fc) and **Removed** (#ffd2b8): lines of a diff, pale blue and peach. **Added Word** (#a9c8fb) and **Removed Word** (#ffb184) mark what changed inside a line.

### Neutral
- **Clot** (#3a0510): the inside of vessels, sheets on Scarlet, and text on pale grounds. There is no black.
- **Blush** (#ffe1da): text, buttons and white cells on Scarlet and Clot.
- **Bone** (#fff3ee): small text on Scarlet (5.2:1), where Blush would be only just enough.
- **Serum** (#fff1ed): the pale ground of working pages. **Paper** (#fff8f5), a step lighter: code, diffs, and long text.
- **Bruise** (#8a2c3a): secondary text on Serum (7.6:1).

### Named Rules
**The Drenched Front, Clear Inside Rule.** Pages that present Blood Source stand on Scarlet. In light mode, pages where people read stand on Serum and Paper. The Scarlet bar and Clot vessels keep their colours in both themes.

Working pages follow the device theme by default. In dark mode the ground is #1c171a and sheets are #272124. Text is #fff1ed, secondary text #d2baba and actions #ff9193 with Clot lettering. Use the reading roles in `ui/tokens.css` for both modes, including menus opened from the bar. The diff grounds remain blue and peach with lighter syntax colours.

**The Clot Rule.** Red never means failure, because everything is red. Failure is a dark clot with an icon and a word.

**The Three Shapes Rule.** Checks differ in shape, lightness and word before they differ in colour: passed is a thin teal ring with a tick, failed is a solid Clot lump with a cross, running is a Plasma disc with a clock hand.

**The Underline Rule.** Links in running text are underlined. With protanopia Scarlet turns to a dark olive, and links look like plain text.

**The Blue And Peach Rule.** Diffs do not use green and red. With deuteranopia the usual pale green and pale red are a third as far apart as with typical vision; blue and peach stay equally far apart with every kind of colour vision. Lines always show + and −.

### Code

Syntax colours hold 4.5:1 on Paper and on both diff grounds, and are few, so that code stays calm. Classes are in `ui/blood.css`.

| Class | For | Colour |
|---|---|---|
| `kw` | keywords and modifiers | #a30d22, bold |
| `ty`, `at` | types, variants, attributes | #17568c |
| `fn` | functions, where defined and where called | Clot, bold |
| `st`, `nu` | strings, characters, numbers, constants | #7f4300 |
| `co` | comments | #75505a |

Names, operators and brackets stay plain Clot. Weight tells keywords and functions from the rest without colour. Violet is not used, because it means a release. `design/highlight.mjs` maps the scopes of Blood's own TextMate grammar to these classes and is the model for the server.

### Colour vision

`design/check-colors.py` simulates protanopia, deuteranopia and tritanopia and fails when a pair of the palette can no longer be read or told apart. Run it after every change of a colour. A simulation is no substitute for people: ask someone who is colour-blind before the first release.

## Typography

**Display Font:** Bagel Fat One, a fat rounded face whose strokes swell and end like vessels.
**Body Font:** Hanken Grotesk, plain and sturdy.
**Code Font:** Ubuntu Sans Mono for hashes, code, paths and commands. The file menu and command palette also offer Commit Mono and the device’s monospace font. The choice stays in this browser.

The forge serves the fonts from `ui/fonts/`. Canonical’s original Ubuntu Sans Mono webfont is under the Ubuntu Font Licence 1.0. Bagel Fat One, Hanken Grotesk and Commit Mono use the SIL Open Font License. The scale is in `ui/tokens.css`, as `--t-*`.

### Named Rules
**The Poster Voice Rule.** The display face is for the wordmark, page headlines and release names. It is never used below 24px, for labels, buttons or data.

**The Name Rule.** The wordmark, titles and headlines say "Blood Source", with the mark to the left of the wordmark. The binary, repository and commands are `blood-source`.

## Layout

On poster pages the artery is the grid. It enters at the top edge, runs the length of the page and leaves at the bottom, and sections hang from its branches. Text stands on calm Scarlet between vessels. A vessel or cell never passes behind running text.

Working pages and the contents of the bar share a centred column. Standard allows 1100px for content and Wide allows 1400px, plus up to 40px on each side. In Wide, side-by-side diffs can use 1640px for content. Appearance remembers width and theme separately in this browser.

On working pages the graph is a column at the left with one commit to a row, and everything else is an ordinary dense list. On phones the graph keeps the default branch and folds the others into a count.

## Elevation & Depth

Flat. Depth comes from overlap and overprint, as with paper laid on paper: a cell may have one hard-edged Crimson shape under it. No blurred shadows, except one under menus and dialogs, which really float.

### Named Rules
**The Over And Under Rule.** Where two branches cross without joining, the inner one passes over the outer one with its wall unbroken. Only a real join has an open mouth. A graph that blurs the two tells lies about history.

## Shapes

Everything has been through a body: ends are round, corners are soft, widths taper. Cells are never perfect circles, and vessels never have parallel sides for long, except in dense lists, where they run straight to stay legible. Buttons are full capsules. Artwork has the slight wobble of a hand-cut edge and a little ink grain. Interface parts have neither.

### The mark

A round red cell with Git's branch cut through it as a vein: the trunk comes in at the upper left, tapers, and forks to two nodes. The files are in `ui/brand/`, drawn by `design/mark.mjs`.
- `favicon.svg`, `favicon.ico`: Scarlet with a Blush vein, for pale and dark surroundings.
- `mark-on-scarlet.svg`: Blush with a Scarlet vein.
- `mark-mono.svg`: one colour, taken from the text around it.
- `app-icon.svg`, `apple-touch-icon.png`, `icon-192.png`, `icon-512.png`: full-bleed ground for home screens; the cell lies in the safe area of maskable icons.

Leave a quarter of its width free around it. It is not turned, outlined, or put inside a drop: the drop belongs to Blood. It is not Git's logo, and never appears as if it were.

## Components

`ui/system.html` shows every component in its states. Take them from `ui/blood.css` before writing new ones, and add new ones to that page.

- **Grounds**: `.on-scarlet` and `.on-clot` change the roles (`--ink`, `--act`, `--line` and so on) for everything inside. Components use roles, never inks.
- **Button**: one filled button to a view. `.quiet` for the others, `aria-busy` while it works, `disabled` with a dashed edge.
- **Field**: label above, hint or error below. An error has an icon, a heavier edge and says what to do.
- **State** and **pill**: icon and word, always both.
- **Sheet**, **rows**, **tabs**, **notice**, **code**, **diff**, **empty**: the parts of a working page. Sheets do not lie in sheets.
- **Repository head**, **crumbs**, **tree**: owner and name, the path as a heading of links, and files with who last changed them. The latest commit sits on Clot above the tree. On phones the red cell and time link to the commit beside the author, with its subject below. The hash and per-file commit messages stay on wider screens. Every code reader sees the licence or detection status beside the description, or beside the branch selector when there is no description. On phones the commit count sits in the Commits tab and multiple licences share one link.
- **Review on a phone** puts the checks summary and conversation before the repository details. Failed checks lead the list. Job logs keep search and a job switcher in reach, and link back to the checks when the run belongs to a merge request.
- **Menu**, **dialog**, **palette**, **toast**: what lies above a page. A toast says what was done, never what went wrong.
- **Cell**: somebody with their initials. Form and colour come from the account's name.
- **Heat map**: a year of commits as one vessel, a row for each weekday with Monday first, a cell for each day. The end is closed where it is today, as the tip of a branch is, and open where a year is over and time went on. The steps are fixed (1, 2, 5, 10 and 25 commits for a person; 1, 5, 20, 50 and 200 for an organisation), so a cell means the same for everybody, in every year and for everybody who looks. Quantiles would make a quiet year look like a busy one. Size says the same as brightness, for every kind of colour vision and for forced colours. The legend, the sentence with the total and the longest streak, and the table of months say it in words. It is one stop for the Tab key: arrows go by day and week, Home and End to the first and the last day. Nothing in it moves.
- **Swatch**: a colour that somebody has chosen, for a label or a column, as a small cell beside the name. Never a ground for words, so any colour stays readable.
- **Board**: columns are panels in the hover tone, cards are Paper with a thin line. "Not on the board" has a dashed edge, because it is no column. What is usual at its place is only an icon, such as an open issue, or a closed one in the column for what is done; everything else says so in a pill. A column over its limit says it in Plasma and in words. A card under the pointer is the one thing that floats, and a dashed gap of its size shows where it would land. With keys the card itself moves and has a heavy edge. Before a card lands where its issue would be closed, that place says so. On a phone one column is in view and the next one looks in from the side.
- **Webhooks**: a list with the state of the last delivery at the end of each row, a page for each webhook, and one for each delivery. The page of a webhook begins with what it sent, because people come to see whether it works, and its settings follow. Three states: arrived (ring with a tick), failed (Clot lump with a cross) and tried again later (the waiting sign, with the next time). Only a failed row has the button to send again; every delivery has it on its own page. What an address may not be, and what an administrator can do about it, stands folded below the field, and the error at the field says it for the address in question. What comes along with an event is ticked and cannot be changed below it. What programs said to each other is in the code face on Paper, at most 480 pixels high, and scrolls in itself. A secret has an empty field and a sentence that there is one; taking it away is a box of its own.
- **Mirrors**: a list like that of webhooks, and a page for each. The page begins with how it goes and what the other server said, and its settings follow. Another SSH key of the other server comes before everything else, in Clot with both fingerprints, and is trusted only in a dialog where somebody says that they compared them. That a push mirror replaces and deletes stands in Plasma above the button that saves it, always. A repository that follows another one has the pill "Mirror" beside its name and a line above its files: when it was last in step, and why nobody can push. Until the first sync is done, a sheet in the place of the files says how that goes, and what to do if it fails.
- **Merge request**: three pages with one head: the conversation, the commits, the changes. The head says in one sentence who wants to merge what into what. In a list, each line shows its checks and reviews with an icon and a word, and only what is not as usual.
- **Merge box**: the last thing in the conversation, because it is the answer to it. Its heading is the one sentence that matters now, such as "It has conflicts" or "It is ready to be merged", and below it is a line for each reason, with what can be done about it beside it. The title and message of the commit open in place. The filled button never goes against a rule: merging by force is quiet, has a lock, and is asked for on its own. What fails stays on the page until the next try, and is not a toast.
- **Conversation at lines**: a sheet below the last of its lines, or in the timeline with a piece of the code above it. One that is resolved is a single line that opens. One whose lines have changed says "Outdated" and shows the lines as they were, in the timeline and at the end of the changes, never at a line that it does not belong to. A comment that was not sent has the Plasma pill for waiting.
- **Lines to comment on**: a "+" at the line under the pointer or the one chosen, always there on a phone. The arrow keys choose a line, with Shift several, and Enter or `c` writes. Whoever does not see the lines types their numbers. Once a review has begun, everything goes into it unless they say otherwise, and a bar at the lower edge counts what was not sent.
- **Rule**: a rule for branches is a sentence about what it does, not a list of switches. Its form opens in its place.
- **Star and watch**: two quiet buttons at the end of the repository head, each with its number in the same frame. The number is a link to the accounts. The icon is filled once it is chosen, and the word changes with it. On the first page of a repository on a phone, the icons and counts sit beside the name. Long names shorten with an ellipsis.
- **Bell**: always in the bar for whoever is signed in. The number of what is unread stands on it in Plasma, up to 99+, and there is none at zero. It appears and changes without a movement and is not read out.
- **Notifications**: entries with the state of the thing as an icon, the place, the reason in words and the time. What is unread has an Act dot and a heavier title. What fails or is gone says so in its own row, and the row stays where it is until the list is loaded again.
- **Entries**: rows with a name, a sentence and a time, for repositories, accounts and members. On a phone the time goes below.
- **Large files**: shown as what they are, with "Large file" beside their size. Only a file that the server does not have looks different, and it says so in words. In a list of files they alone have a size beside the name, on a phone below it.
- **Files of a text**: a paperclip at the end of the buttons above a field. While files are held over the field, it is Plasma and says what dropping does. A file on its way is a line below the field, with a vessel that fills; one that failed stays there with the reason and a way to try again. Files that are not in a text stand below it, pictures with a small square of themselves. One that was deleted stays in its place with the way back.
- **Release**: its name in the display face, and beside it the violet pill with the tag. Violet stands on the tag only. The latest one says so with an icon and a word, a pre-release and a draft too. What a push did to the tag is a notice above the notes. The files follow the notes, each with its size and how often it was fetched, and the source archives come last, quieter. A repository without releases shows the plate `release.png` once.
- **Topics**: small labels without a colour of their own below the description. Each is a link to the others.
- **Suggestions**: a field for an account, with those that fit below it.
- **Shape**: grey lines in the form of a page that takes longer than a second. It does not move.
- **Icons**: `ui/icons.svg`, 24 by 24, round ends, colour from the text.

## Do's and Don'ts

### Do:
- **Do** let every vessel, cell and clot in the interface stand for something in the repository.
- **Do** keep Git's words: branch, commit, merge, tag. The picture carries the metaphor, the text does not.
- **Do** put information-bearing cells inside a Clot (#3a0510) vessel.
- **Do** give each state a shape and a word besides its colour.
- **Do** outline a vessel in Blush when it carries information on Scarlet. Without it, a dark vessel there has only 2.3:1 for people with protanopia.
- **Do** run `design/check-colors.py` after changing a colour.
- **Do** label invented repositories and commits as examples.

### Don't:
- **Don't** show gore: no wounds, splatter, drips, needles or knives.
- **Don't** use a red cross, or anything that could be taken for the Red Cross emblem. It is protected by law.
- **Don't** set long text on Scarlet. A headline, a sentence and a button are enough.
- **Don't** use green against red for anything.
- **Don't** use gradients, glows, glass or glossy 3D cells.
- **Don't** place moving or patterned blood behind code, diffs or running text.
- **Don't** use Nucleus violet (#6f3f98) for anything but releases and tags.
- **Don't** use Anton, the drop, or a black page. Those belong to other Blood projects.
