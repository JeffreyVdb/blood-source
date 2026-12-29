# Configuration

[INSTALL.md](INSTALL.md) says how to install it. Blood Source runs without a configuration file. Every setting has a default that is safe on one machine.

## Try it

```sh
blood-source serve --data ./blood-source-data
```

Everything lands in that one directory. Stop the server and delete the directory, and nothing is left.

Without `--data`, everything goes to `/var/lib/blood-source`, for everybody and always. The default does not depend on who runs the command or on which directories exist. Otherwise `backup` and `doctor`, run by you, could look at another directory than the server does. An ordinary user cannot write there, so name a directory of your own when you try it out.

For [`import plan`](IMPORT.md), `--config` names the old app.ini. This command reads no Blood Source configuration file. Give it the destination with `--data` or `BLOOD_SOURCE_DATA` if it differs from the default. Use `--work DIR` to put private temporary files on a filesystem with enough space.

## Where settings come from

Blood Source takes each setting from the first place that has it:

1. an option on the command line
2. an environment variable
3. the configuration file
4. the default

`blood-source serve --check` reads them all, starts nothing, and shows every value with the place it came from. Add `--json` for scripts.

## Settings

| In the file | Variable | Option of `serve` | Default | What it does |
|---|---|---|---|---|
| `data` | `BLOOD_SOURCE_DATA` | `--data`, for every command | `/var/lib/blood-source` | The directory that holds everything Blood Source keeps |
| `public_url` | `BLOOD_SOURCE_PUBLIC_URL` | `--public-url` | not set | The address people type, such as `https://git.example.com`. Scheme and host only, without a path |
| `http.listen` | `BLOOD_SOURCE_HTTP_LISTEN` | `--listen` | `127.0.0.1:3000` | Address and port to listen on. IPv6 goes in brackets: `[::1]:3000`. Port 0 takes any free port |
| `http.workers` | `BLOOD_SOURCE_HTTP_WORKERS` | `--workers` | `64` | Maximum requests for pages and the API answered at the same time, 1 to 4096. A CPU-scaled primary pool stays hot for fast bursts while extra workers up to this limit spawn lazily when blocking work arrives. Together with `http.exchanges`, `http.downloads` and `large_files.uploads`, the highest number for your machine can be lower, because it depends on the number of processor cores. If yours is too high, the server says so and does not start |
| `http.exchanges` | `BLOOD_SOURCE_HTTP_EXCHANGES` | none | `0` | How many clones, fetches and pushes over HTTP run at the same time, up to 1024. `0` takes twice the number of processor cores, but at least 16 and at most 48. Others wait up to a minute for a place. One address gets three quarters of them at most |
| `http.downloads` | `BLOOD_SOURCE_HTTP_DOWNLOADS` | none | `16` | How many files over 1 MiB are sent at the same time, 1 to 1024. Others wait, as for `http.exchanges`. Archives, patches and files over 48 MiB have places of their own, as many as [the memory allows](GIT-AND-ACCOUNTS.md#what-git-may-use) |
| `http.drain_seconds` | `BLOOD_SOURCE_HTTP_DRAIN_SECONDS` | `--drain-seconds` | `30` | How long running requests may take to finish on shutdown, 0 to 3600 |
| `http.trusted_proxies` | `BLOOD_SOURCE_HTTP_TRUSTED_PROXIES` | none | `127.0.0.0/8, ::1` | The proxies in front of the server, as addresses or prefixes with commas between them, or `none`. See [Behind a proxy](#behind-a-proxy) |
| `oidc.issuer` | `BLOOD_SOURCE_OIDC_ISSUER` | none | not set | The address of the OpenID Connect provider that people sign in with, exactly as it calls itself. It has to start with `https://` |
| `oidc.client_id` | `BLOOD_SOURCE_OIDC_CLIENT_ID` | none | not set | The name under which the provider knows this server |
| `oidc.client_secret` | `BLOOD_SOURCE_OIDC_CLIENT_SECRET` | none | not set | The secret that the provider gave to this server. See [Secrets](#secrets) |
| `oidc.name` | `BLOOD_SOURCE_OIDC_NAME` | none | `Single sign-on` | What the button for signing in with the provider says |
| `oidc.ca_file` | `BLOOD_SOURCE_OIDC_CA_FILE` | none | not set | A file with the certificate authorities to trust for the provider, in PEM form. It replaces those of the system. An absolute path |
| `ssh.socket` | `BLOOD_SOURCE_SSH_SOCKET` | none | not set | The socket through which sshd reaches the server, such as `/run/blood-source/ssh.sock`, in a directory of its own. Without it there is no Git over SSH. [SSH.md](SSH.md) has the whole setup |
| `ssh.user` | `BLOOD_SOURCE_SSH_USER` | none | `git` | The user of this machine whom people log in as for Git over SSH. It has to exist, and it cannot be `root` |
| `ssh.host` | `BLOOD_SOURCE_SSH_HOST` | none | not set | The host in SSH addresses for cloning. Not set, it is the one of `public_url` |
| `ssh.port` | `BLOOD_SOURCE_SSH_PORT` | none | `22` | The port that people are shown in SSH addresses for cloning. It does not change the port on which sshd listens |
| `ssh.sessions` | `BLOOD_SOURCE_SSH_SESSIONS` | none | `32` | How many people can use Git over SSH at the same time, 1 to 1024. One person gets three quarters of that at most, with all their agents and keys together, and the last quarter is for people who have no session yet. Each needs two threads, so the highest number depends on the machine, as for `http.workers` |
| `git.program` | `BLOOD_SOURCE_GIT_PROGRAM` | | `git` | The Git to use: a name that is looked for in `PATH`, or an absolute path. Git 2.43 or newer has to be installed, and the server does not start without it. From 2.52 on, directories of large repositories are shown faster |
| `git.processes` | `BLOOD_SOURCE_GIT_PROCESSES` | | `0` | How many short Git commands run at the same time, up to 1024. `0` takes twice the number of processor cores, but at least 8 and at most 64. Others wait, and after 20 seconds the server says that it is busy. Clones, pushes and maintenance do not count here: there is a place for each that `http.exchanges` and `ssh.sessions` let in, and as many as this number for maintenance, but at least 8. One more prepares pages after a push |
| `git.archive_mb` | `BLOOD_SOURCE_GIT_ARCHIVE_MB` | none | `8192` | How many MiB an archive of a repository may have as it is sent, 1 to 1048576. One that gets larger ends there, and the client sees that it is not whole |
| `git.archive_seconds` | `BLOOD_SOURCE_GIT_ARCHIVE_SECONDS` | none | `300` | How many seconds Git may work on one archive, 1 to 3600. The time in which it waits for the client does not count |
| `git.memory_mb` | `BLOOD_SOURCE_GIT_MEMORY_MB` | none | `0` | How many MiB of memory one Git may use for a clone, a push, a fork, maintenance or a backup, 1024 to 1048576. `0` takes a quarter of the available memory, raised to 4096 or lowered to 16384, then capped at half the available memory. This includes the limit of the control group. [The worker](INSTALL.md#the-worker) reads the same setting, and works out `0` from its own limit. An explicit value is kept, with a warning if it exceeds the available memory. A first clone of the Linux kernel needed 2,870. Questions for pages have [limits of their own](GIT-AND-ACCOUNTS.md#what-git-may-use) |
| `git.push_cpu_seconds` | `BLOOD_SOURCE_GIT_PUSH_CPU_SECONDS` | none | `10800` | How many seconds of processor time one push may take, up to 604800. `0` sets no limit. The whole history of the Linux kernel, 12 million objects, took 580 on a fast machine. Whoever pushes is told when it was not enough |
| `cache.memory_mb` | `BLOOD_SOURCE_CACHE_MEMORY_MB` | none | `128` | How many MiB of memory may hold what pages of repositories show, such as directories and who last changed what, up to 65536. What was used longest ago goes first. `0` keeps nothing in memory, and each page asks Git again. Up to 64 MiB in `cache/` of the data directory hold what takes Git long, whatever this says |
| `markdown.image_proxy` | `BLOOD_SOURCE_MARKDOWN_IMAGE_PROXY` | none | `true` | Whether external images and badges in Markdown are fetched through this server's signed image proxy (`true` or `false`). Set to `false` on servers without internet access. See [Image proxy](#image-proxy) |
| `large_files.keep_free_mb` | `BLOOD_SOURCE_LARGE_FILES_KEEP_FREE_MB` | none | `1000` | Minimum free disk space in MB. An upload of a [large file](LARGE-FILES.md) that would leave less is refused |
| `large_files.uploads` | `BLOOD_SOURCE_LARGE_FILES_UPLOADS` | none | `24` | How many large files arrive at the same time, 1 to 1024. Others wait, as for `http.exchanges`. Each needs a thread |
| `large_files.uploads_per_person` | `BLOOD_SOURCE_LARGE_FILES_UPLOADS_PER_PERSON` | none | `8` | How many of those one person may send, with all their agents, 1 to 1024. git-lfs sends 8 at once and gives up when it is refused too often, so fewer can make pushes fail |
| `attachments.file_mb` | `BLOOD_SOURCE_ATTACHMENTS_FILE_MB` | none | `100` | How many MB one file at an issue, merge request or comment may have |
| `attachments.person_mb` | `BLOOD_SOURCE_ATTACHMENTS_PERSON_MB` | none | `5000` | How many MB of those one person may have uploaded, with all their agents. `0` sets no limit |
| `releases.file_mb` | `BLOOD_SOURCE_RELEASES_FILE_MB` | none | `2000` | How many MB one file of a [release](RELEASES-AND-TOPICS.md#files) may have, from 1 to 1000000 |
| `releases.owner_mb` | `BLOOD_SOURCE_RELEASES_OWNER_MB` | none | `50000` | How many MB the releases in the repositories of one owner may have together, including deleted files for 30 days. `0` sets no limit |
| `lfs.file_mb` | `BLOOD_SOURCE_LFS_FILE_MB` | none | `5000` | How many MB one file of Git LFS may have |
| `lfs.owner_mb` | `BLOOD_SOURCE_LFS_OWNER_MB` | none | `50000` | How many MB of files all repositories of one owner may have together. `0` sets no limit |
| `lfs.batch` | `BLOOD_SOURCE_LFS_BATCH` | none | `1000` | How many files git-lfs may ask about at once |
| `lfs.locks` | `BLOOD_SOURCE_LFS_LOCKS` | none | `10000` | How many locks of Git LFS a repository may have |
| `webhooks.allowed_hosts` | `BLOOD_SOURCE_WEBHOOKS_ALLOWED_HOSTS` | none | `none` | Internal hosts that webhooks and mirrors may reach all the same: names, `*.example.com` for all names below one, addresses, or prefixes such as `10.1.0.0/16`, with commas between them. See [Webhooks](#webhooks) |
| `actions.artifact_days` | `BLOOD_SOURCE_ACTIONS_ARTIFACT_DAYS` | none | `90` | How many days artifacts of jobs are kept, 1 to 3650. A workflow can ask for fewer with `retention-days`, never for more |
| `actions.log_days` | `BLOOD_SOURCE_ACTIONS_LOG_DAYS` | none | `365` | How many days after its end the log of a job is kept, 1 to 3650 |
| `actions.artifacts_mb` | `BLOOD_SOURCE_ACTIONS_ARTIFACTS_MB` | none | `10240` | How many MiB all artifacts of one repository may have together, up to 104857600. More are refused until old ones are deleted or their time is over. `0` takes none |
| `actions.artifact_storage` | `BLOOD_SOURCE_ACTIONS_ARTIFACT_STORAGE` | none | `local` | Where new artifacts go by default, `local` or [`s3`](#s3-storage-for-artifacts) |
| `actions.s3_endpoint` | `BLOOD_SOURCE_ACTIONS_S3_ENDPOINT` | none | not set | HTTPS address of the S3 service, without a path |
| `actions.s3_region` | `BLOOD_SOURCE_ACTIONS_S3_REGION` | none | not set | Region used to sign requests |
| `actions.s3_bucket` | `BLOOD_SOURCE_ACTIONS_S3_BUCKET` | none | not set | Name of a private bucket |
| `actions.s3_credentials_file` | `BLOOD_SOURCE_ACTIONS_S3_CREDENTIALS_FILE` | none | not set | Absolute path to a private file with the access key ID and secret on separate lines |
| `actions.s3_ca_file` | `BLOOD_SOURCE_ACTIONS_S3_CA_FILE` | none | not set | Optional absolute path to the CA certificates for this service |
| `runners.binaries` | `BLOOD_SOURCE_RUNNERS_BINARIES` | none | not set | Absolute path to a trusted directory of [runner downloads for the other architecture](RUNNERS.md#serving-both-architectures), organised by commit |
| `runners.discovery` | `BLOOD_SOURCE_RUNNERS_DISCOVERY` | none | `off` | Where machines of your Tailscale network find this server when they become runners: `off`, `tailscale` for port 3417 of this machine's own address there, or an address and port of Tailscale. It answers only which server this is and a request to join, and only to machines that Tailscale knows. [RUNNERS.md](RUNNERS.md#finding-the-server-with-tailscale) |
| `runners.tailscale` | `BLOOD_SOURCE_RUNNERS_TAILSCALE` | none | `tailscale` | The program of Tailscale: a name to look for in the directories of the system, or an absolute path |
| `mirrors.allow_http` | `BLOOD_SOURCE_MIRRORS_ALLOW_HTTP` | none | `no` | Allow unencrypted HTTP in addition to HTTPS and SSH. This exposes the sign-in and the code to anyone on the way |
| `mirrors.max_mb` | `BLOOD_SOURCE_MIRRORS_MAX_MB` | none | `5000` | MB that a mirror may fetch at once, 1 to 1000000. Leave `large_files.keep_free_mb` free |
| `mirrors.timeout_seconds` | `BLOOD_SOURCE_MIRRORS_TIMEOUT_SECONDS` | none | `7200` | Time for one sync, 10 to 604800 seconds |
| `mirrors.silence_seconds` | `BLOOD_SOURCE_MIRRORS_SILENCE_SECONDS` | none | `300` | How long to wait without progress, 1 to 86400 seconds |
| `mirrors.per_owner` | `BLOOD_SOURCE_MIRRORS_PER_OWNER` | none | `100` | Maximum [mirrors](MIRRORS.md) per owner and per person setting them up, up to 100000. Zero disables existing mirrors and new imports too |
| `worker.user` | `BLOOD_SOURCE_WORKER_USER` | none | not set | The user of this machine that [the worker](INSTALL.md#the-worker) runs as, if it is a service of its own. `blood-source.service` sets it. The server then lets this user ask for work and read what a job needs, and starts no worker itself. The user of the server has to be in its group. Without it, the server starts a worker as its own user |
| `log.level` | `BLOOD_SOURCE_LOG_LEVEL` | `--log-level` | `info` | The lowest log level to write: `trace`, `debug`, `info`, `warn` or `error` |
| `log.format` | `BLOOD_SOURCE_LOG_FORMAT` | `--log-format` | `text` | `text` for people, `json` for machines |

`blood-source help settings` shows the same list.

The default address answers on this machine only. To reach the server from elsewhere, put a proxy such as Caddy in front of it. The server speaks HTTP, not HTTPS.

## S3 storage for artifacts

By default the server keeps Actions artifacts on disk. A repository administrator can choose another destination in [Settings → Actions](ACTIONS.md#settings). To change the default for the whole server, set the following in the configuration file. This example uses a [Backblaze B2 endpoint](https://www.backblaze.com/docs/cloud-storage-call-the-s3-compatible-api). Use the endpoint and region of your own bucket.

```toml
[actions]
artifact_storage = "s3"
s3_endpoint = "https://s3.us-west-004.backblazeb2.com"
s3_region = "us-west-004"
s3_bucket = "my-private-builds"
s3_credentials_file = "/etc/blood-source/artifact-keys"
```

- Create a private bucket. The service must accept HTTPS path-style requests with AWS Signature Version 4, a single PUT, and GET and HEAD with a content length. Allow the key to read, write and delete objects under `artifacts/`. Blood Source never needs to list the bucket.
- As the user running the server, create the credentials file with mode `0600`. Put the access key ID on the first line and the secret access key on the second, without quotes or labels. On B2 use the application key ID and application key. Session tokens are unsupported.
- Run `blood-source serve --check` with the same configuration. It checks the settings locally. After restarting, upload an artifact and check the background tasks and `blood-source doctor --full` to verify access. Allow room on disk for [uploads and retries](ACTIONS.md#artifacts) and for [backups](BACKUP.md#make-a-backup).
- Keep the same server endpoint, region and bucket until all artifacts using them have expired and their deletions have finished. You can replace the credentials and restart. Switching the server to `local` requires removing its S3 settings and will leave any remaining objects there inaccessible.
- Expiry sends DELETE without a version ID. [B2 hides the current version](https://www.backblaze.com/apidocs/s3-delete-object). Set [lifecycle rules for hidden versions](https://www.backblaze.com/docs/cloud-storage-lifecycle-rules) to release their space. Keep current objects until Blood Source deletes them.

## Memory for Git

For small machines, the [installation measurements](INSTALL.md#memory) used service limits of 800, 1,600 and 3,200 MiB, roughly 80% of 1, 2 and 4 GiB. With `git.memory_mb = 0`, one Git for a push got 400, 800 and 1,600 MiB respectively. All three handled the small repository described there.

## Webhooks

Whoever administers a repository can let the server send requests to an address of their choice. So that nobody reaches your internal network that way, the server refuses addresses that are not on the public internet: its own machine, private networks, link-local addresses such as those that clouds use for credentials, and the like. This is checked when a webhook is saved and again each time something is sent.

If your CI or chat runs in your own network, name it:

```toml
[webhooks]
allowed_hosts = "ci.example.com, 10.1.0.0/16"
```

- A name allows whatever address it leads to at that moment. Name only hosts whose DNS you trust.
- An address or a prefix allows every name that leads there.
- `*.example.com` stands for every name below `example.com`, not for `example.com` itself.

## Image proxy

By default, external images and badges in Markdown are fetched through this server's HMAC-signed image proxy rather than directly by visitors' browsers. This keeps remote hosts from learning who reads a page and preserves the strict `img-src 'self' data:` content security policy.

- The proxy refuses internal, private, and self-addressed hosts (including this machine's own interface addresses, failing closed until configured self hostnames resolve), allows only default HTTP/HTTPS ports (80/443), rotates signing keys every 24 hours (with a 24–48 hour grace window), and stops downloads at 5 MiB.
- Upstream fetches run in a dedicated image lane (`Lane.Image`, up to a quarter of `http.workers`, capped at 8, with balanced DNS buckets so webhooks and sign-in always keep room). Excess concurrent images park without holding worker threads so pages with many badges load cleanly, answering `503` with `Retry-After` only on real overload or queue timeout. Markdown previews are capped at 20 signed external URLs per request and 60 previews per person per minute.
- Responses are sniffed for image bytes, kept in a dedicated bounded cache (at most a quarter of `cache.memory_mb`, capped at 16 MiB; responses over 1 MiB or marked `Cache-Control: no-store` are not cached; positive cache lifetimes are clamped to 60–3600 seconds), served with `Cache-Control: private`, and SVGs are sandboxed so no script can run inside them.
- Blood Source redacts `/api/blood-source/v1/image/` paths in its own access logs. If you place a reverse proxy in front of Blood Source, configure it not to log `/api/blood-source/v1/image/` paths if private repositories contain sensitive image URLs.
- On servers without internet access, set `markdown.image_proxy = false` (or `BLOOD_SOURCE_MARKDOWN_IMAGE_PROXY=false`). External images then fall back to links and the proxy makes no outbound requests.

## Behind a proxy

Behind a proxy, every connection comes from the proxy. Who the client is stands in the header `X-Forwarded-For`, and anybody can send that. So it counts only if the connection comes from an address in `http.trusted_proxies`. Then Blood Source reads the header from its end and takes the first address that is not such a proxy. It accepts addresses with ports, including bracketed IPv4 and IPv6. It ignores empty entries at the end. An unreadable entry or a gap further left stops the walk at the last address read.

Set `public_url` to the address in the browser so that the server can check the origin of requests. Without it, `serve` warns once when it listens outside loopback or receives a request with `X-Forwarded-For` from a trusted proxy.

The default fits a proxy on the same machine. If yours runs elsewhere, such as in another container, add its address. If it is not trusted, all clients look like one: they share the limit on wrong passwords, and the list of sessions shows the address of the proxy. Never trust addresses from which people connect directly, because they could then choose what address they seem to have.

Set `public_url` to the address in the browser. With `https://` it makes the session cookie valid for this host over HTTPS only, and requests from pages are compared with it. The proxy should pass the `Host` header on.

## Signing in with a provider

Set `oidc.issuer`, `oidc.client_id` and `oidc.client_secret` together, or none of them. They also need `public_url`, because the provider sends people back to that address, at `/user/oauth2/oidc/callback`. [SIGN-IN.md](SIGN-IN.md) has the whole setup.

```toml
public_url = "https://git.example.com"

[oidc]
issuer = "https://id.example.com"
client_id = "blood-source"
client_secret_file = "/etc/blood-source/oidc-secret"
```

The issuer is compared letter by letter, also a slash at its end. You find it as `issuer` in the provider's `/.well-known/openid-configuration`. The provider has to sign its ID tokens with RS256, PS256, ES256 or EdDSA (Ed25519).

## The file

`/etc/blood-source/config.toml` is read if it exists. `--config FILE` or `BLOOD_SOURCE_CONFIG` names another, and that one must exist. The file is [TOML](https://toml.io):

```toml
data = "/srv/blood-source"
public_url = "https://git.example.com"

[http]
listen = "127.0.0.1:3000"

[log]
format = "json"
```

- Write each table once, with single brackets, such as `[http]`. `[[http]]` is not supported.
- A name that is not a setting is a mistake. The message has its line and the nearest name that exists.
- `data` must be an absolute path here, because a service can run in any directory. On the command line and in a variable it may be relative to the directory you are in.
- All mistakes are reported at once, and the server does not start until they are gone.

## Environment variables

The name of a variable is `BLOOD_SOURCE_` and the name of the setting in capitals, with `_` for the dot. An empty variable is ignored. A variable that starts with `BLOOD_SOURCE_` but is not a setting triggers a warning and is ignored. It is not a mistake, because Kubernetes adds variables such as `BLOOD_SOURCE_SERVICE_HOST` by itself.

The commands `issue`, `mr`, `file` and `waiting` talk to a server, perhaps on another machine, and have variables of their own. They are not settings and do not go into the file:

| Variable | Option | What it is |
|---|---|---|
| `BLOOD_SOURCE_URL` | `--server` | The address of the server |
| `BLOOD_SOURCE_REPOSITORY` | `--repo` | The repository, as `owner/name`. Without it, a remote of the current directory that is on that server counts |
| `BLOOD_SOURCE_TOKEN` | none | The token |
| `BLOOD_SOURCE_TOKEN_FILE` | `--token-file`, or `--token-stdin` | A file with the token in its first line |

## Secrets

`oidc.client_secret` is a secret. It can also be read from a file: add `_file` to its name in the configuration file, or `_FILE` to its variable. Spaces and line breaks at the end of that file are dropped. Giving both the secret and its file is a mistake. No command shows the value of a secret.

## Logs

Log lines go to standard error, with the time in UTC. If systemd runs the server, `journalctl` shows them.

```
2026-12-27T10:00:00Z INFO  http: request method=GET path=/ada/engine route=/{owner}/{repo} status=200 bytes=5120 ms=3 peer=127.0.0.1:51234 request_id=6f1c
```

`serve` logs the address it listens on as `serve: listening address=127.0.0.1:3000`, also when the port was 0.

One line comes at every level, also with `log.level = "error"`: while a server has no account, each start writes the link for creating the administrator, as `setup: this server has no account yet; ... url=<address>/setup#<code>`. Without it nobody could use the server. [SIGN-IN.md](SIGN-IN.md#the-first-administrator) says more.

Every answer has an `X-Request-Id` header, and the same id is in the log. Health checks (`/healthz` and `/readyz`) are logged at `debug` only.

With `log.format = "json"` each line is one object with `ts`, `level`, `kind`, `target`, `msg` and `fields`. This setting changes only log lines: when a command fails to start or exits with an error, it prints the reason in plain text.

Text from a client cannot start a new line, fake a log field, or send terminal control sequences: such characters are escaped or replaced by `�`. Query strings and headers are not logged, because they can hold secrets.

Colours appear on a terminal only. Set `NO_COLOR=1` to turn them off.

Ordinary log lines (`trace`, `debug`, `info` and HTTP access logs) are buffered in memory (up to 1 MiB) and written to standard error by a dedicated writer thread, so a slow or paused standard-error reader cannot stall requests. Server warnings and errors (`warn` and `error`) wait briefly (up to 50 ms) to be written to standard error before returning; if standard error is stalled, they move to a separate 4 MiB reserve so requests keep moving. If either buffer fills while standard error is backed up, excess lines are dropped, counted, and reported in the log once writing resumes. Orderly shutdown (`SIGTERM` or `SIGINT`) flushes buffered lines before exit, waiting up to 2 seconds if standard error stays stalled so a stopped log reader cannot prevent the server from exiting. On an abrupt exit (`kill -9`, a second stop signal, a drain timeout, or power loss), or if standard error stays stalled past shutdown, buffered lines may be missing from standard error. Database and repository durability are unaffected. [The worker](BACKGROUND-WORK.md#the-worker) writes few log lines, each directly to standard error without buffering.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | Fine |
| 1 | It failed |
| 2 | Used wrongly: an unknown command or option, a mistake in the configuration, or something that `admin` refuses, such as a name that is taken. Trying again does not help |
| 3 | `import plan`, `import apply`, `doctor`, `backup`, `backup verify`, `maintenance run` or `activity rebuild` did its work and found problems. `mr checks`: a check failed |
| 4 | The server does not have it, or your token may not see it |
| 5 | The server wants a token, or one with more rights |
| 6 | Not possible at the moment, such as merging something that lacks an approval |
| 7 | The server did not answer, or is too busy. If something may have happened all the same, the message says so |
| 8 | Something has to happen first: a check is still running or missing, or a merge waits for one |

Only the commands that talk to a server (`issue`, `mr`, `file`, `waiting`) end with 4 to 8.

Answers go to standard output, everything else to standard error. `import plan`, `import apply`, `import resolve`, `version`, `migrate`, `doctor`, `backup`, `backup verify`, `restore`, `serve --check` and the commands of `admin`, `issue`, `mr`, `file` and `waiting` take `--json` and then answer with one JSON object on one line. When a command ends with 1 or 2, standard output stays empty.
