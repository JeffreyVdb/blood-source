# Contributing

Blood Source is a self-hosted Git forge written in [Blood](https://github.com/anomalyco/blood), to replace Forgejo. It is in early development: [PRODUCT.md](PRODUCT.md) says what it will be, and [docs/PLAN.md](docs/PLAN.md) says what gets built when.

The project is built with AI, and says so. Work made with AI is welcome and is judged like any other work: is it correct, tested, and small enough to review? You answer for what you send in, whoever or whatever wrote it.

## Set up

You need Linux on x86-64 or arm64. Then:

```sh
scripts/setup
```

It names each program that is missing and how to install it. It downloads the pinned Blood compiler into `~/.blood/toolchains`, fetches the packages and writes the files that are generated. Run it again whenever you like.

## Check

```sh
scripts/check
```

This runs what CI runs. `scripts/check --list` shows the steps, and `scripts/check lint test` runs only those two. `scripts/setup --tools` fetches the checkers for shell scripts and workflows. Without them those steps are skipped on your machine, but not in CI. [docs/CI.md](docs/CI.md) says what CI runs where, and where a new test goes.

`scripts/build` makes the binary, `build/linux-x64/blood-source` or `build/linux-arm64/blood-source`. `--target` builds for the other architecture, for trying things out: CI builds and tests each architecture on a machine of its own, and so must every workflow that is added. `--dev` builds without optimisation.

`server/src/generated/` is not in Git. If `blood check` cannot find `bs.build_info`, run `scripts/setup`.

## Rules

- **Never read or translate Forgejo's source.** It is GPL v3 or later, and this repository is MIT. That holds for people and for their AI. Use its documentation, its API description, and what a running server does. The same goes for its runner. If you know Forgejo's source well, say so in the merge request.
- **Never lose data.** The [rules for data safety](docs/PLAN.md#data-is-never-lost) outrank features and dates. A change that breaks one is not merged.
- Input from outside is hostile. See [Security](docs/PLAN.md#security) in the plan.
- Claim only what a test or a measurement shows.
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) says where things go. Read [DESIGN.md](DESIGN.md) before you change something people see.

## Tests

Blood tests are in `*_tests.blood`, next to the code. Tests from outside are in `tests/<name>/run.py`: Python without dependencies, which gets the path of the binary as its only argument and ends with 0 when all is well.

`scripts/parts.txt` lists what has to exist, so that a check cannot pass because its subject is gone. Add new tests from outside to it.

## Texts and languages

Every text of the web interface is in `locales/en-GB.po`, and none is written straight into a component. To add one, give it a key and a comment for translators there, run `scripts/pack-i18n`, and use it as `t.nameOfTheText`. A whole sentence is one text, never put together from parts.

A language is one more file in `locales/`, which you can fill in with Weblate, Poedit or a text editor. You don't have to write any code. [locales/README.md](locales/README.md) explains both. English is the only language so far, and choosing one gets built with the first translation: open an issue before you start on it.

Translations are under the MIT licence like everything else. Do not copy them, or texts, from Forgejo or Gitea.

## Commits and merge requests

- One subject for each commit. The first line says what the commit does: "Refuse a database from a newer version". The rest says why, if that is not plain.
- If an AI wrote the commit, name it in a `Co-Authored-By` line.
- A merge request (GitHub calls it a pull request) explains the problem, the change, and how you tested it. Say what you did not test.
- All checks have to pass.
- For a large change, open an issue first.

Report security problems as [SECURITY.md](SECURITY.md) describes, not in an issue.

Your contributions are under the [MIT licence](LICENSE).
