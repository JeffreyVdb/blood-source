# Blood Source

A self-hosted Git forge written in [Blood](https://github.com/anomalyco/blood), to replace Forgejo. Built with AI, all of it.

**It is not finished.** You can create accounts, organisations and repositories, clone, fetch and push over HTTP and SSH, and read everything in the web interface: code with syntax highlighting, rendered READMEs, licences, blame, history with its graph, diffs, comparisons, branches and tags. There are no issues, merge requests or CI yet: see [the plan](docs/PLAN.md).

![A repository in Blood Source: its files with their last commits, and its licence](docs/screenshots/repository.png)

```sh
scripts/setup
scripts/build
build/linux-x64/blood-source serve --data ./data
```

Then open <http://localhost:3000>. To create the first account, run this in another terminal and type a password:

```sh
build/linux-x64/blood-source admin person create ada --admin --password-stdin --data ./data
```

Sign in, choose New, and push something to the address that the empty repository shows. Or look around in examples, which are gone when you press Ctrl+C:

```sh
tests/web/example.py build/linux-x64/blood-source
```

It prints its address and a password that works for every example account, such as `ada`. `Ctrl K` goes anywhere, and `?` shows the other keys.

[CONTRIBUTING.md](CONTRIBUTING.md) lists what you need to build it, [docs/CONFIGURATION.md](docs/CONFIGURATION.md) lists the settings, [docs/SIGN-IN.md](docs/SIGN-IN.md) explains how people sign in, [docs/SSH.md](docs/SSH.md) sets up Git over SSH, and [docs/BACKUP.md](docs/BACKUP.md) explains backups.

The design system needs no build:

```sh
python3 -m http.server --directory ui
```

Open <http://localhost:8000> for the landing page, or <http://localhost:8000/system.html> for every component.

| | |
|---|---|
| `server/` | The program `blood-source` |
| `pkg/` | SQLite for Blood's `sql`, OpenSSL, the HTTP server, colours for code, Markdown, and a small part of YAML |
| `web/`, `locales/` | The web interface, built into the program, and its texts |
| `tests/`, `scripts/` | Tests against the real program; setup, checks and builds |
| `ui/` | What ships: tokens, components, fonts, icons, mark, commit graph, pages. No build step. |
| `design/` | What makes it: scripts for the mark, artery and code colours, the colour check, original art |
| [PRODUCT.md](PRODUCT.md) | What it is and for whom |
| [DESIGN.md](DESIGN.md) | How it looks, and why |
| [docs/](docs/) | Architecture, configuration, signing in, SSH, backups, and plans |

After changing a colour: `design/check-colors.py`. After changing the example code: `npm install --no-save shiki && node design/highlight.mjs`.

The program contains the work of others: [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md) says whose, with every licence in full. `blood-source licences` prints it, and the web interface has it at `/licences`. In the repository only, the Blood grammar in `design/syntax/` is MIT, by Anomaly, and the examples in `pkg/markdown/spec/` are under CC BY-SA 4.0 and BSD; only tests use them.
