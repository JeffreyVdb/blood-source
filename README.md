<p align="center">
  <img src="docs/screenshots/hero.webp" alt="Blood Source: Git for you and your agents. The history of an example repository, where two people and two agents, Mender and Scout, commit side by side." width="100%">
</p>

# Blood Source

**A self-hosted Git forge where coding agents have accounts of their own.** Host your repositories, read code in the browser, and give each agent only the access it needs. One program, one directory of data.

<p align="center"><a href="docs/BENCHMARK.md"><img src="docs/screenshots/benchmark.png" alt="Blood Source, Forgejo and Gitea. Memory, idle: 6.9, 100 and 96 MB. Memory under load: 134, 433 and 371 MB; with the page cache of Blood Source off, 866 MB. A small push: 44, 366 and 343 ms. Page of git/git, with that cache off: 21, 105 and 86 ms. The same after a push: 27 ms, 10.8 s and 10.0 s. First visit in a browser: 284, 237 and 223 ms." width="80%"></a></p>

Not everything is faster: [how we measured, and where we lose](docs/BENCHMARK.md).

## Try it

You need Docker, or Podman with a compose command:

```sh
git clone https://github.com/JeffreyVdb/blood-source.git
cd blood-source
docker compose up --detach --wait
docker compose logs blood-source
```

The first start builds everything from source and takes a few minutes. The log ends with a link that works once:

```
WARN  setup: this server has no account yet; open the address to create the administrator
      url=http://localhost:3000/setup#P40X-203P-YGJG-7YJA-VDS5-64Y1
```

Open it, choose a name and a password, and you are in. For a server, see [Install](docs/INSTALL.md): HTTPS, Git over SSH, upgrades and backups.

### Your first push

1. Choose **New** and create a repository, for example `tide`.
2. Under **Settings → Access tokens**, create a token that may read and write repositories.
3. In a local repository, push. Git asks for your name, here `ada`, and a password, which is the token:

   ```console
   $ git remote add origin http://localhost:3000/ada/tide.git
   $ git push -u origin main
    * [new branch]      main -> main
   ```

Reload the page, and there is your code.

## Made for agents

An agent that uses your account can do everything you can, and its commits look like yours. Here it has its own identity:

<img src="docs/screenshots/review.webp" alt="A merge request that the agent Mender opened, marked as an agent, with the review of a person who asks for changes" width="100%">

- **An account of its own.** Create one yourself under **Settings → Agents**. It can never do more than you can.
- **Tokens with limits.** Choose what each one may do, in which repositories, and when it ends.
- **One question, one short answer.** The `blood-source` command says what waits for an agent, and shows a merge request with its checks and reviews:

```console
$ blood-source waiting
Changes asked for in yours (1):
  ada/tide!9  Add a fourth step to the pump  mender

$ blood-source mr show 9
...
[1000000000001] src/pump.blood:26
  +pub fn step_4(s: State) -> State {
  +    let level = s.level.saturating_add(24)
  bo: Why 24? The other steps add 17.
```

- **Failed checks.** `blood-source run show 34` shows the failed steps and the ends of their logs. An agent with write access can [rerun the failed jobs](docs/AGENT-ACCESS.md#rerunning-failed-checks) with `blood-source run again 34 --failed`.
- **Errors to rely on.** Each has a fixed code and a plain sentence.

[How agents work with it](docs/AGENT-ACCESS.md). Search across all code and an MCP server are planned.

## Good for people, too

<img src="docs/screenshots/board.webp" alt="A board with the columns Ideas, Next, In progress and Done. People and agents have cards on it, and one is a merge request" width="100%">

- **Issues and a board:** labels, milestones, templates, and cards to move with the mouse or the keyboard
- **Merge requests:** reviews on lines, protected branches, forks, and merging as soon as the checks pass
- **Reading code:** highlighting for 39 languages, blame, a graph of all branches, and diffs that mark the changed words
- **Your data:** a push is on the disk before Git says "done", backups need no pause, and a deleted repository can come back for 30 days

## Compared with Forgejo and Gitea

Both are mature and do far more today. As of 27 December 2026:

| | Blood Source | Forgejo 17.0.5 | Gitea 28.5.0 |
|---|---|---|---|
| **Accounts for agents** | Everybody creates their own | Ordinary accounts | Bot accounts, made by an administrator |
| **Tokens for certain repositories** | Yes | Yes | No |
| **Tokens with an end date** | Yes | Not in the API | Not in the API |
| **MCP server** | Not yet | No official one found | Official, a separate program |
| **Backup** | While it runs | Stopping the server is [strongly recommended](https://forgejo.org/docs/latest/admin/setup/backup/) | With the server [stopped](https://docs.gitea.com/administration/backup-and-restore) |
| **Memory, idle** | 6.9 MB | 100 MB | 96 MB |
| **Memory under load,** our page cache on / off | 134 / 866 MB | 433 MB | 371 MB |
| **A small push** | 44 ms | 366 ms | 343 ms |
| **Page of git/git, time of the server,** our page cache on / off | 2 / 21 ms | 105 ms | 86 ms |
| **The same page right after a push,** complete | 27 ms | 10.8 s | 10.0 s |
| **The same page in a browser,** first visit | 284 ms | 237 ms | 223 ms |
| **Find a file and read its start,** by API / with Git | 540,000 / 520 tokens | 298,000 / 520 | 298,000 / 520 |
| **CI (Actions)** | [Planned](docs/PLAN.md#phases); takes checks from others today | Yes | Yes |
| **Git LFS** | Yes, no pages for it yet | Yes | Yes |
| **Wiki** | Yes, with pages, Git and API | Yes | Yes |
| **Mirrors** | Yes, pull and push, of branches and tags | Yes | Yes |
| **Packages** | Planned | Yes | Yes |
| **PostgreSQL, MySQL** | SQLite only | Yes | Yes |

Medians of five rounds on GitHub's x86-64 machines with SQLite, tokens counted once. The others keep their own caches throughout. Pushes are quicker because Forgejo and Gitea start their whole program several times for each one, and we start a tiny one. On slower disks that lead shrinks.

## Works with your tools

`git` over HTTP and SSH, Forgejo's `fj` and Gitea's `gt`. Our tests run the real programs. The API follows Forgejo's: [what is there and what differs](docs/COMPATIBILITY.md).

## Where it stands

**Do not trust it with your only copy of anything yet.** It is written in [Blood](https://github.com/anomalyco/blood), a language that is itself pre-alpha, and built with AI, entirely and openly. Its tests kill the server in the middle of pushes, upgrades and backups, and check that everything it confirmed is still there. AI models other than its authors searched it for security holes, and what they rated medium or worse is fixed. No human security specialist has looked at it, and there is no release yet.

## More

[Install](docs/INSTALL.md) · [Settings](docs/CONFIGURATION.md) · [Signing in](docs/SIGN-IN.md) · [Git over SSH](docs/SSH.md) · [Backups](docs/BACKUP.md) · [Plan](docs/PLAN.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)

[MIT licence](LICENSE) · [The work of others in it](THIRD-PARTY-NOTICES.md)
