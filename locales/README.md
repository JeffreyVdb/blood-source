# The texts of Blood Source

`en-GB.po` has every text of the web interface. One more file for each other language is all that a translation needs. `scripts/pack-i18n` checks them and turns them into typed modules, `web/src/texts/*.ts`, before the interface is built.

What the server says to programs stays English: answers of the API, logs, the command line, and what `git push` prints.

## A text

```po
#. At the end of the history, below the last commit.
msgctxt "commits.end"
msgid "This is the {count} commit."
msgid_plural "These are all {count} commits."
msgstr[0] ""
msgstr[1] ""
```

- `msgctxt` is its key: the part of the interface, a point, and a name such as `titleOfAll`. The key stays when the words change. A part is loaded with the pages that use it, so put a text into the part of its page. What several parts say is in `common`.
- `msgid` is the English text, in British spelling. In `en-GB.po` each `msgstr` stays empty.
- `#.` tells translators what the text alone does not: where it stands, whether "open" is a verb, what a value is. Write one for every short or ambiguous text and for every value.
- `{name}` is a value: a word or a number. Numbers get their separators by themselves. For a number that is a name, such as a year, pass a string.
- `<name>words</name>` is a slot: the words become a link, bold or code. `<name/>` is a slot without words, for an icon or a time.
- `{count}` and `msgid_plural` belong together. One text counts one thing. "No commits" is a text of its own.
- `{{`, `}}` and `<<` stand for the characters themselves. Quotes are “ ” and ’, three dots are …

```tsx
import * as t from '#texts/commits';

<p>{t.end({ count: 17 })}</p>
<p>{t.signIn({ link: (words) => <a href="/user/login">{words}</a> })}</p>
```

Import a part always as a whole, like this. Then only the texts that a page uses end up in it, and `scripts/check texts` finds those that nothing uses.

## Rules

- **A whole sentence is one text.** Never put a sentence together from parts, not even with a name or a number in the middle, and never add an "s". Other languages have another order.
- **The same English word is not always the same text.** "Open" on a button and "Open" as a state are two texts. Two places that mean exactly the same use one.
- Dates, "3 days ago", sizes and numbers come from `web/src/app/`, not from here.
- Names stay as they are: Git, SSH, HTTP, SHA-256, Blood Source, `main`, licences, scopes of tokens.
- No text is written straight into a component. The linter says so.

## Another language

1. Copy `en-GB.po` to a file such as `nl.po`. Set `Language:` and `Plural-Forms:` in its header.
2. Fill in every `msgstr`. Weblate, Poedit and any text editor will do.
3. Run `scripts/pack-i18n`. It says what is missing, what has other values than the English text, and whether the plural forms fit the language.

When an English text changes, the translations of it are marked `#, fuzzy` and get the new `msgid`, until somebody has looked at them. The check fails until then.

**Choosing a language does not exist yet.** It comes with the first translation: until then only `en-GB` is built in. The modules of the texts are the only place that has to learn to load another file.

`scripts/pack-i18n --made-up` writes a made-up language with accents and longer words into `build/`. The browser tests run through it, to find what is not translatable and what breaks when it grows.

Translations are under the MIT licence, like the rest of the project.
