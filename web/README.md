# Web interface

SolidJS 2 and Vite. Tokens, styles, fonts and icons come from [`ui/`](../ui), the design system. The build is packed into the server.

```sh
npm ci
npm run dev      # on http://localhost:5173, with /api and /user/oauth2 from the server at BLOOD_SOURCE_URL
npm run check    # types, lint, format
npm test
npm run build    # writes dist/, set BLOOD_SOURCE_BUDGET=1 for the optional budget
```

`BLOOD_SOURCE_URL` is `http://127.0.0.1:3000` unless you set it.

`npm run build` also writes down whose packages have code in the bundle. When that changes, `scripts/check notices` fails until `scripts/pack-notices` has made THIRD-PARTY-NOTICES.md again. Look at what is new before you commit it: docs/PLAN.md says which licences are allowed.

To put a build in the binary, run `scripts/pack-web` and build the server again. Without a build, `scripts/pack-web --empty` packs a page that says so. One of the two has to run before `blood build` or `blood test`.

## Where things are

| Path            | What                                                                              |
| --------------- | --------------------------------------------------------------------------------- |
| `src/app/`      | The router, the frame around every page, what a page is made of, shortcuts, forms |
| `src/api/`      | `page.ts` for the data of pages, `client.ts` for everything else                  |
| `src/design/`   | Shared parts: buttons with a menu, dialogs, fields, code, times, people           |
| `src/features/` | One directory for each subject, with its pages, loaded when somebody opens them   |
| `build/`        | Vite plugins: files with a fixed name, early code, and the budget                 |

New CSS goes into `ui/blood.css`, with an example in `ui/system.html`. What only one page uses goes beside the page, as `source/source.css`. `ui/issues.css` and `ui/heat.css` are apart, because the first pages show no issues and no heat map.

## A page

[docs/WEB.md](../docs/WEB.md#how-to-add-a-page) has the steps for both sides. `grep -rl NotMadePage src/features` lists the pages that are still to be made.

| Part                                              | For                                                                                                                                            |
| ------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------- |
| `usePage<T>()`                                    | The answer for the address on the screen, from memory first                                                                                    |
| `<Answered page waiting>`                         | The page, its shape while it takes long, or why there is none                                                                                  |
| `<Page title heading>`, `<Heading>`               | The heading and the title of the window. `heading="hidden"` is for screen readers only, `"own"` if the page has a `<Heading>` in it            |
| `useRepo()`                                       | `repo()`, `point()` and `findFile()` inside `/{owner}/{repo}`                                                                                  |
| `repoAddress`, `pointAddress`, `commitAddress`, … | Addresses, and `placeAddress` for a `path` that comes with a `link`. Don't put them together by hand: names have characters that need encoding |
| `change(method, path, body, { forget })`          | Every POST, PUT, PATCH and DELETE. `forget` names the addresses above the pages that may show it, such as `['/ada/engine']`. `['']` is all     |
| `inWords(error)`                                  | What went wrong, for people                                                                                                                    |
| `forgetOnLeaving()`                               | Before a `navigate` away from something that is gone or has another name. The page on the screen is not asked for again                        |
| `<Extra failed>`                                  | Something small that loads by itself on many pages, such as the number on the bell. If it cannot be loaded, the page goes on without it        |
| `withQuery(location, { q })`                      | The same address with other words in its query                                                                                                 |
| `createNameCheck(kind)`                           | Whether a name can be had, while somebody types it                                                                                             |
| `useActions(() => [...])`                         | Commands of the page. The palette lists them, `keys` makes a shortcut, and the help sheet (`?`) shows it                                       |

## Shared parts

In `src/design/`. The comment above each says how it behaves.

| Part                                                                                                                       | For                                                                                                                                                                                                                                       |
| -------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `<Code code label beside>`                                                                                                 | `Code` of docs/WEB.md, with line numbers and links to lines. `beside` puts something next to each block, as blame does                                                                                                                    |
| `<Rendered html>`                                                                                                          | Markdown that the server has cleaned. The only place with `innerHTML`, and the linter says so                                                                                                                                             |
| `<Time at>`, `<Author of>`, `<Avatar account name>`                                                                        | "3 days ago" with the full date, and people. `account` only for a real account: it brings the picture                                                                                                                                     |
| `<Menu button>`, `<Dialog title onClose>`, `<ConfirmByName name action act>`                                               | What opens above a page. Escape and focus are done. A dialog goes into a `<Show>`. `ConfirmByName` has its own file, because it brings the code of forms                                                                                  |
| `<AccountField>`                                                                                                           | A field for an account, with suggestions. For members and collaborators                                                                                                                                                                   |
| `<Picker>`                                                                                                                 | A field with a list below, by keyboard                                                                                                                                                                                                    |
| `<Tabs>`, `<Pages page more>`, `<Empty title>`                                                                             | Parts of something, `?page=`, nothing here yet                                                                                                                                                                                            |
| `<RowsShape>`, `<CodeShape>`, `<TextShape>`                                                                                | For `waiting`                                                                                                                                                                                                                             |
| `<TextField>`, `<TextArea>`, `<SelectField>`, `<Choices>`, `<NameField>`, `<PasswordField>`, `<FormError>`, `<SendButton>` | Forms, with `createForm` below                                                                                                                                                                                                            |
| `<Diff repo diff ignoresSpace>` in `features/diff/`                                                                        | Every diff. `#path:R10-R12` in the address leads to lines, `L` are those of the old file                                                                                                                                                  |
| `<CommitRow>`, `<CommitList>` in `features/commits/`                                                                       | Commits, with the graph or without                                                                                                                                                                                                        |
| `<RefSwitcher>` in `features/repository/`                                                                                  | Choosing a branch or tag                                                                                                                                                                                                                  |
| `whenNear(element, then)`, `isPhone()`, `usePatience(lacks)`                                                               | Work for what is near the screen, narrow windows, and what an answer left out                                                                                                                                                             |
| `useLater(address)`, `<Awaited>`                                                                                           | What a page left out for lack of time: asks for it, then for the page again, and says so if that fails                                                                                                                                    |
| `createSearch(...)`                                                                                                        | The search behind a `<Picker>`: only the last answer counts, and a failure is not an empty list                                                                                                                                           |
| `<IssueLabels labels most>`, `<IssueLabel>`, `<IssueState of isUsual>`, `<DueDate at isOpen>`, `<AvatarRow names most>`    | What issues and merge requests look like in any list. In `IssueParts.tsx`, with `ui/issues.css`                                                                                                                                           |
| `<Swatch color>`                                                                                                           | A colour that somebody has chosen, beside the words it belongs to                                                                                                                                                                         |
| `<Name of>`, `inText(name)`, `shown(name)`                                                                                 | A name that somebody else chose, of a branch, a workflow, a job, a step or a runner: in the page, inside a text, and alone in an option or a hint. It cannot turn the text around it. Addresses, and what is sent, keep the name as it is |
| `<Icon name>`, `<FileIcon kind>`, `<State name word>`, `<CopyButton text label>`, `toast(words)`                           | A toast says what was done. Errors stay where they happened                                                                                                                                                                               |

A form checks, sends once at a time, puts errors at their field and moves the focus there. What somebody types while it is being sent stays, and leaving before it is saved asks first. If a form leads elsewhere by itself when it is done, it does so in `leaves`:

```tsx
const { busy, at, submit } = createForm<'name'>({
  check: ({ name }) => (name ? undefined : { at: 'name', text: 'Enter a name.' }),
  send: ({ name }) => change('PATCH', '/api/v1/repos/ada/engine', { name }, { forget: ['/ada'] }),
  explain: (error) =>
    error.status === 409 ? { at: 'name', text: 'This name is taken.' } : undefined,
});

<form class="form" onSubmit={submit} novalidate>
  <FormError text={at('form')} />
  <TextField name="name" label="Name" error={at('name')} />
  <SendButton busy={busy()}>Rename</SendButton>
</form>;
```

### Texts, comments and what belongs to an issue

In `src/features/discussion/`, for issues, merge requests and reviews alike. The first page that imports one of them brings its code, so no page that everybody opens may do so.

| Part                                                                                                                | For                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            |
| ------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `<MarkdownEditor repo name label people ref>`                                                                       | A field for Markdown with buttons, a preview, and suggestions for `@` and `#`. It is a field like any other: it goes into a `<form>`, `name` is its name there, and Ctrl+Enter sends that form. `small` begins with fewer lines, `ref` gives a `Writing` with `text()`, `set()`, `focus()`, `quote()` and `isUploading()`. Files come into it by button, by dropping and by pasting (`uploads.ts`), and its form cannot be sent while one is on its way. `noFiles` is for texts whose files nothing would keep |
| `createDraft({ place, version, more, onRestore })`, `<DraftNote draft>`                                             | Keeps what is typed until it was sent. `ref={draft.keep}` goes to the form, `draft.sent()` comes after sending. `place` says what it is for, and has to be another one for every form                                                                                                                                                                                                                                                                                                                          |
| `<CommentForm repo number people>`                                                                                  | The two above together, for a new comment. Its children get `hasText()` and `send()`, for a button such as "Close with this comment"                                                                                                                                                                                                                                                                                                                                                                           |
| `<TextCard place author at text may>`                                                                               | One text with who wrote it, reactions, its menu, changing it, earlier versions, and what happens when somebody else was faster                                                                                                                                                                                                                                                                                                                                                                                 |
| `<EditText>`, `<Conflict saved mine>`, `<Differences>`                                                              | Changing a text, both texts after a 409, and the differences between two                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| `<AttachedFiles place files mayDelete>`                                                                             | Files of a text whose address is not in it, below it. One that was deleted can be brought back until the page is left                                                                                                                                                                                                                                                                                                                                                                                          |
| `<RenderedText html images onTick>`                                                                                 | Markdown of the server, with boxes that can be ticked if there is an `onTick`                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| `<Timeline repo timeline may people onQuote merge>`                                                                 | All that happened, with parts that load when asked for. A kind that it does not know gets a plain line. A new kind is a case in `EventLine.tsx`                                                                                                                                                                                                                                                                                                                                                                |
| `<Timeline review>`                                                                                                 | `{ has, show }`: what a review looks like in there. `show` runs once for each and gets the entry as a function, so a form inside it stays when the data comes again                                                                                                                                                                                                                                                                                                                                            |
| `<Facts repo of may onChange list>`                                                                                 | Labels, assignees, milestone and due date, with lists to choose from. `onChange` gets one change and sends it. `list="pulls"` makes the names lead to merge requests                                                                                                                                                                                                                                                                                                                                           |
| `<Chooser label button load chosen many onChoose>`                                                                  | A button with a list, a search in it, and one or several to choose. With `to` each choice is a link, as in the filters. `choices.tsx` makes its options out of labels, people and milestones                                                                                                                                                                                                                                                                                                                   |
| `<LabelChip label to>`, `<LabelChips>`, `<AvatarRow people words>`, `<StatePill of>`, `<StateIcon of>`, `<DueDate>` | Small things that show one fact                                                                                                                                                                                                                                                                                                                                                                                                                                                                                |

```tsx
let form!: HTMLFormElement;
const draft = createDraft({ place: () => `${repo().id}/issues/${number}/review` });

<form ref={draft.keep} onSubmit={submit}>
  <DraftNote draft={draft} />
  <MarkdownEditor repo={repo()} name="body" label="Your review" people={people()} />
  <SendButton busy={busy()}>Send</SendButton>
</form>;
```

### Merge requests

In `src/features/merges/`, with pages of their own. `createHere` makes a `Here`: what the parts of such a page need to know of it, as functions. `standing.ts` decides what the merge box says and offers, `placing.ts` where a conversation stands in a diff, and `hunk.ts` which lines of the past are shown with it. None of the three touches the page, and all have tests.

A diff knows nothing about reviews. It takes `Notes` (`src/features/diff/notes.tsx`), which say what stands after which line, and draws its blocks of lines around them.

## In a real browser

These need the installed Chrome, and a binary with the interface in it (`scripts/build --dev`).

```sh
tests/web/run.py build/linux-x64-dev/blood-source     # one daily journey through the browser
tests/web/shoot.py /ada/engine /ada/engine/branches   # pictures at 1440 and 390, in build/pictures
tests/web/shoot.py --as bo --press t --press type:pump --width 320 /ada/engine
```

`tests/web/example.py BINARY` runs a server with examples until Ctrl+C and prints its address and people. `example_people.py` has those with a full year, with nothing at all, and with names that are hard to show. To see changes at once, leave it running, start `npm run dev` with its address in `BLOOD_SOURCE_URL`, and add `--running FILE --at http://localhost:5173` to `shoot.py`. `--help` says more. `tests/web/measure.py`, also with `--people` or `--issues`, makes the numbers of [docs/PERFORMANCE.md](../docs/PERFORMANCE.md).

## Rules

- The server's content policy forbids inline scripts, inline styles and other hosts. Don't write `style` attributes in markup. Setting a CSS property from a script is fine.
- Everything from a repository is hostile. It goes into the page as text, never as HTML.
- A page starts with `<Page title="...">`. After a navigation, focus goes to its heading.
- Read signals in the first function of `createEffect`, not in the second: Solid 2 follows only the first.
- `usePage` asks again by itself. `getJson` asks once: if it fails, show that, and let people try again.
- Single keys never do anything while somebody types. Don't add a listener of your own, use `useActions`.

## Other languages

English is the only language so far, and others are to come. [locales/README.md](../locales/README.md) says how to write a text and how to add a language. Besides:

- No text is written straight into a component, nor into `title`, `aria-label`, `placeholder` or `alt`. The linter says so.
- Numbers, dates and "3 days ago" come from `src/app/language.ts` and `src/app/duration.ts`. Nothing else uses `Intl` or `toLocaleString`, and the linter says so.
- Styles say `inline-start` and `inline-end`, not left and right. Code, diffs and the heat map are always written from left to right. What a person wrote gets `dir="auto"`.
- Texts can become 40% longer. `tests/web/shoot.py --longer` and `--rtl` show a page with longer texts, and from right to left.
