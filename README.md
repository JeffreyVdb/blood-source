<p align="center">
  <img src="docs/screenshots/hero.webp" alt="Blood Source: Git for you and your agents. The history of an example repository, where two people and two agents, Mender and Scout, commit side by side." width="100%">
</p>

# Blood Source

**A self-hosted Git forge where coding agents have accounts of their own.** Host your repositories, read code in the browser, and give each agent only the access it needs. One program, one directory of data.

<p align="center"><a href="docs/BENCHMARK.md"><img src="docs/screenshots/benchmark.png" alt="Blood Source, Forgejo and Gitea. Memory, idle: 5.5, 104 and 96 MB. Memory under load: 106, 426 and 411 MB; with the page cache of Blood Source off, 893 MB. A small push: 44, 357 and 339 ms. Page of git/git, with that cache off: 25, 140 and 117 ms. The same after a push: 17 ms, 4.2 s and 6.9 s. First visit in a browser: 187, 171 and 182 ms." width="80%"></a></p>

Measured on GitHub's machines with two processors and 4 GB for the server. Not everything is faster: [how we measured, and where we lose](docs/BENCHMARK.md).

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
3. In a local repository with a commit on `main`, push. Git asks for your name, here `ada`, and for a password, which is the token:

   ```console
   $ git remote add origin http://localhost:3000/ada/tide.git
   $ git push -u origin main
    * [new branch]      main -> main
   ```

Reload the page, and there is your code.

## Made for agents

An agent that uses your account can do everything you can, and its commits look like yours. Here each agent has its own identity:

- **An account of its own.** Create one under **Settings → Agents**, without asking an administrator. It commits under its own name and can never do more than you can.
- **Tokens with limits.** Choose what each one may do, in which repositories, and when it ends.
- **Errors that programs can rely on.** Each has a fixed code and a plain sentence. What an agent may not see looks the same as what does not exist.

Add the agent to a repository, give it its token, and it works with plain Git and HTTP. This is the short form; outside a test, keep the token in a credential helper and not in the address:

```console
$ git clone http://mender:$TOKEN@localhost:3000/ada/tide.git
$ git push -u origin fix/silent-sensor
 * [new branch]      fix/silent-sensor -> fix/silent-sensor

$ curl -H "Authorization: token $TOKEN" localhost:3000/api/v1/repos/ada/tide/raw/src/gauge.blood
pub fn check() {}

$ curl -H "Authorization: token $TOKEN" localhost:3000/api/v1/repos/ada/secret
{"message": "This does not exist, or you may not see it.", "code": "not-found", ...}
```

Next for agents: [search across all code, an MCP server, and failed CI runs in one short answer](docs/AGENT-ACCESS.md).

## Good for people, too

<img src="docs/screenshots/code.webp" alt="A source file with highlighted Blood code, the file tree beside it, and the agent that changed it last" width="100%">

- **Reading code:** highlighting for 39 languages, a file tree, go to file, blame, and rendered READMEs
- **History:** a graph of all branches, diffs that mark the changed words, and comparisons
- **By keyboard:** `Ctrl K` goes anywhere
- **Your data:** a push is on the disk before Git says "done", backups need no pause, and a deleted repository can come back for 30 days

## Compared with Forgejo and Gitea

Both are mature and do far more today. This is what differs, as of 27 December 2026:

| | Blood Source | Forgejo 17.0.5 | Gitea 28.5.0 |
|---|---|---|---|
| **Accounts for agents** | Everybody creates their own | Ordinary accounts | Bot accounts, made by an administrator |
| **Tokens for certain repositories** | Yes | Yes | No |
| **Tokens with an end date** | Yes | Not in the API | Not in the API |
| **MCP server** | Not yet | No official one found | Official, a separate program |
| **Backup** | While it runs | Stopping the server is [strongly recommended](https://forgejo.org/docs/latest/admin/setup/backup/) | With the server [stopped](https://docs.gitea.com/administration/backup-and-restore) |
| **Memory, idle** | 5.5 MB | 104 MB | 96 MB |
| **Memory under load,** our page cache on / off | 106 / 893 MB | 426 MB | 411 MB |
| **A small push** | 44 ms | 357 ms | 339 ms |
| **Page of git/git,** our page cache on / off | 3 / 25 ms | 140 ms | 117 ms |
| **The same page right after a push,** complete | 17 ms | 4.2 s | 6.9 s |
| **Clone of git/git** | 31 s | 31 s | 31 s |
| **Find a file and read its start,** by API / with Git | 540,000 / 520 tokens | 298,000 / 520 | 298,000 / 520 |
| **Issues, merge requests, CI** | Not yet, [in progress](docs/PLAN.md#phases) | Yes | Yes |
| **Packages, wiki, Git LFS, mirrors** | Planned | Yes | Yes |
| **PostgreSQL, MySQL** | SQLite only | Yes | Yes |

Medians of five rounds on x86-64 with SQLite, tokens counted once. The others keep their own caches throughout. Pushes are quicker because Forgejo and Gitea start their whole program several times for each one, and we start a tiny one. GitHub's disks are fast; on a slower disk that lead shrinks.

## Works with your tools

`git` over HTTP and SSH, and Forgejo's `fj` for accounts, organisations and repositories. The API follows Forgejo's: [what is there and what differs](docs/COMPATIBILITY.md).

## Where it stands

**Do not trust it with your only copy of anything yet.** It is written in [Blood](https://github.com/anomalyco/blood), a language that is itself pre-alpha, and built with AI, entirely and openly. Its tests kill the server in the middle of pushes, upgrades and backups, and check that everything it confirmed is still there. Nobody independent has reviewed its security, so there is no release yet, and it should not face the internet.

## More

[Install](docs/INSTALL.md) · [Settings](docs/CONFIGURATION.md) · [Signing in](docs/SIGN-IN.md) · [Git over SSH](docs/SSH.md) · [Backups](docs/BACKUP.md) · [Plan](docs/PLAN.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)

[MIT licence](LICENSE) · [The work of others in it](THIRD-PARTY-NOTICES.md)
