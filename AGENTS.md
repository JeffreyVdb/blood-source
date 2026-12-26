# Working on Blood Source

A self-hosted Git forge written in [Blood](https://github.com/anomalyco/blood), to replace Forgejo. The project is built with AI, entirely and openly.

Read before you start:
- [docs/PLAN.md](docs/PLAN.md): decisions, rules for data safety, phases, and how work is done
- [PRODUCT.md](PRODUCT.md): what it is, for whom, and what is undecided
- [DESIGN.md](DESIGN.md): before touching anything people see
- [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md): before touching the API, web addresses or CI
- [docs/AGENT-ACCESS.md](docs/AGENT-ACCESS.md): before touching search, tokens or MCP

## Rules

- **Never lose data.** The rules in [docs/PLAN.md](docs/PLAN.md#data-is-never-lost) outrank features and dates.
- **Never read or translate Forgejo's source.** It is GPL v3 or later, this repository is MIT. Use its documentation, its API description and what a running server does. The same goes for its runner until its licence has been checked. Zoekt is Apache 2.0 and may be used, with its notice kept.
- Do not claim compatibility, speed or size that no test or measurement shows.
- "Blood Source" in titles, `blood-source` for the binary, repository and commands.
- After changing a colour, run `design/check-colors.py`.

## Blood

`blood guide` explains the language, `blood guide std` the library, `blood guide traps` what goes wrong. Run `blood check` and `blood test` after edits. The only Blood code here so far is the example in `design/syntax/`.
