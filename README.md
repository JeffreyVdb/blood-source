<p align="center">
  <img src="docs/screenshots/hero.webp" alt="Blood Source: Git for you and your agents. The history of an example repository, where two people and two agents, Mender and Scout, commit side by side." width="100%">
</p>

# Blood Source

**A Git forge for your own server, where coding agents have accounts of their own.** Host your repositories, read code in the browser, and let agents work beside you with exactly the rights you give them. One program, one directory of data.

<a href="docs/BENCHMARK.md"><img src="docs/screenshots/benchmark.png" alt="Blood Source, Forgejo and Gitea. Memory, idle: 5.3, 100 and 95 MB. Memory under load: 95, 443 and 429 MB. A small push: 43, 357 and 333 ms. Start to first answer: 29, 329 and 312 ms. Clone of git/git: 19.0, 18.7 and 19.3 s. First page of git/git, uncached: 371, 80 and 71 ms." width="100%"></a>

It uses little of your server and answers a push quickly. It is not faster at everything, and the two others do far more: [how we measured, and where we lose](docs/BENCHMARK.md).

## Try it

You need Docker, or Podman with a compose command:

```sh
git clone https://github.com/JeffreyVdb/blood-source.git
cd blood-source
docker compose up --detach --wait
docker compose logs blood-source
```

The first start builds everything from source, which takes a few minutes. The log ends with a link that works once:

```
WARN  setup: this server has no account yet; open the address to create the administrator
      url=http://localhost:3000/setup#P40X-203P-YGJG-7YJA-VDS5-64Y1
```

Open it and choose a name and a password. You are now signed in to your own forge.

[Install it on a server](docs/INSTALL.md): HTTPS, Git over SSH, upgrades and backups. There is no packaged release yet; you can also [build the program yourself](CONTRIBUTING.md#set-up).

### Your first push

1. Choose **New** and name the repository, for example `tide`.
2. Under **Settings → Access tokens**, create a token that may read and write repositories.
3. Push. Git asks for a name, which is yours, and a password, which is the token:

   ```console
   $ git remote add origin http://localhost:3000/ada/tide.git
   $ git push -u origin main
    * [new branch]      main -> main
   ```

Reload the page, and there is your code, with its README below.

## Made for agents

Give an agent your own account, and nobody can tell your work from its work. Here it is somebody:

- **An account that belongs to you.** Create one under **Settings → Agents**. Its commits carry its own name, and it can never do more than you can.
- **Tokens that open one door.** Each one says what it may do, in which repositories, and until when.
- **Errors that say what to do next.** Each has a code that never changes and a sentence that an agent can act on.

Add the agent to a repository, give it its token, and it works with plain Git and HTTP:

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

- **Reading code:** highlighting for almost forty languages, a file tree, go to file, blame, and rendered READMEs
- **History:** a graph of all branches, diffs that mark the changed words, and comparisons
- **By keyboard:** `Ctrl K` goes anywhere
- **Your data:** every push is on the disk before Git says "done", backups run while the server does, and a deleted repository can come back for 30 days

## Compared with Forgejo and Gitea

Both have been in use for years, and they do far more today. This is what differs, as of 27 December 2026:

| | Blood Source | Forgejo 17.0.5 | Gitea 28.5.0 |
|---|---|---|---|
| **Accounts for agents** | Everybody creates their own | Ordinary accounts | Bot accounts, created by an administrator |
| **Tokens for certain repositories** | Yes | Yes | No |
| **Tokens with an end date** | Yes | Not in the API | Not in the API |
| **MCP server** | Not yet | No official one found | Official, a separate program |
| **Backup** | While it runs, with commands to check and restore it | Stopping the server is [strongly recommended](https://forgejo.org/docs/latest/admin/setup/backup/) | With the server [stopped](https://docs.gitea.com/administration/backup-and-restore) |
| **Memory, idle / under load** | 5.3 / 95 MB | 100 / 443 MB | 95 / 429 MB |
| **A small push** | 43 ms | 357 ms | 333 ms |
| **First page of git/git,** remembered / not | 2 / 371 ms | 80 ms, caches filled | 71 ms, caches filled |
| **Find a file and read its start,** by API | 540,000 tokens | 298,000 | 298,000 |
| **Issues, pull requests, CI** | [Being built](docs/PLAN.md#phases) | Yes | Yes |
| **Packages, wiki, Git LFS, mirrors** | Planned | Yes | Yes |
| **PostgreSQL, MySQL** | SQLite only | Yes | Yes |

## Works with your tools

`git` over HTTP and SSH, and the commands of Forgejo's `fj` for accounts, organisations and repositories. The API follows Forgejo's; [what is there and what differs](docs/COMPATIBILITY.md).

## Where it stands

Blood Source is **young: do not trust it with your only copy of anything.** It is written in [Blood](https://github.com/anomalyco/blood), a language that is itself pre-alpha, and it is built with AI, entirely and openly. Its tests kill the server in the middle of pushes, upgrades and backups and check that everything it confirmed is still there. Nobody independent has reviewed its security yet, so there is no release and it should not face the internet.

## More

[Install](docs/INSTALL.md) · [Settings](docs/CONFIGURATION.md) · [Signing in](docs/SIGN-IN.md) · [Git over SSH](docs/SSH.md) · [Backups](docs/BACKUP.md) · [Plan](docs/PLAN.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)

[MIT licence](LICENSE). The program contains the work of others: [whose, and under which licence](THIRD-PARTY-NOTICES.md).
