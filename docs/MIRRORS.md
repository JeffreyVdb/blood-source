# Mirrors

A pull mirror follows a repository on another server. A push mirror sends branches and tags to another server. A repository can do both. The API is described in [COMPATIBILITY.md](COMPATIBILITY.md#mirrors-where-blood-source-differs).

## Following another repository

An import creates a private repository unless you ask for a public one. The repository and its mirror appear together. The first sync fills the empty repository in the background. Until you convert it to an ordinary repository, only a sync can change its branches and tags. The wiki has its own Git repository and does not follow the mirror.

- The first sync takes the other repository's default branch. Your choice stays after that for as long as that branch exists.
- Branches and tags come across, up to 50,000 and 16 MiB per list including each full ref name, a space, object id and newline. Hidden refs and merge request refs stay on their own server. Git LFS files need a separate transfer.
- With pruning on, a deletion there also deletes the ref here. Turn pruning off to keep it. An empty answer never empties the repository. The server keeps [replaced and deleted commits](GIT-AND-ACCOUNTS.md) for 30 days.
- Branch and tag protection still apply. The other changes go through and the result names the refs that could not change. A new, empty repository can adopt the source's object format. Existing histories in SHA-1 and SHA-256 cannot be combined.
- Converting a mirror keeps the repository and removes the pull settings and sign-in. A one-time copy does this automatically after a successful sync without refusals.

As on other repositories you can switch merge requests, Actions and the wiki on and off separately. You can discuss a merge request on a pull mirror, but merging it here would change a branch. Switch off code to hide mirrors and stop both directions. A change to refs already admitted finishes first. Earlier work still in transit cannot update the repository or report a result. A push already sent can still reach the other server. When code returns, pending syncs start afresh.

The command `blood-source import` leaves mirrors behind. You can set up a new mirror on an imported repository without enabling Actions. Syncs cannot start workflows there until somebody explicitly enables Actions.

**Before enabling Actions**, consider who writes the workflows on the other server. A sync produces push events. With Actions enabled, those workflows can use this repository's secrets. The person responsible for the mirror has to retain write access for a run to continue.

## Sending to other servers

One repository can have ten push mirrors. Use a destination where nobody else writes. **Without a filter, a sync replaces branches and tags and deletes those the source lacks.** An empty source sends nothing. A filter such as `main, release/*` limits updates and deletions to matching branches. Tags that lead to commits on those branches go along. With a filter, the mirror never deletes a tag at the destination.

Set an interval, ask for a sync on every push, or use both. Pushes within ten seconds of a sync can share the next one. An ordinary mirror defaults to eight hours. Intervals can be zero (no periodic sync) or ten minutes to 366 days. After failure, automatic retries wait ten minutes, then twice as long each time, up to one day. An administrator can ask for a sync at any time while the mirror is active.

## Access and sign-in

Only repository administrators can see or change mirrors. Jobs of Actions cannot. Archiving or deleting the repository stops syncs. Losing administration switches off the mirrors that person set up. Whoever changes the address or switches a mirror back on takes responsibility for it and needs room for it within their limit. If the server stops allowing HTTP, you can still edit other settings, switch the mirror off or give it an HTTPS or SSH address. You cannot switch it back on with an HTTP address.

| Address | What to provide |
|---|---|
| HTTPS | A name and password, or a token. The default name for a token is `x-access-token` |
| SSH, for example `ssh://git@host/path` or `git@host:path` | Give the public Ed25519 key made for the mirror to the other server. It needs read access to fetch or write access to push. Then ask for a sync |
| HTTP | Disabled by default. Anyone on the way can read a sign-in or change the code |

Mirrors and one-time copies refuse the host names in `public_url` and `ssh.host` on every port, even for an existing mirror at its next sync.

The first SSH connection learns the host key. Check its fingerprint against one obtained independently. A change stops syncs until an administrator confirms the exact new key. Moving the mirror clears the remembered host key and HTTP credentials. Moving between two SSH addresses keeps the mirror's own key pair.

Passwords, tokens and private keys are encrypted with the installation key. The server resolves the destination when the worker begins the job. All addresses must pass [the rules for webhooks](CONFIGURATION.md#webhooks), including `webhooks.allowed_hosts`. A refused destination and an unknown name give the same answer after the same minimum wait. SSH tries the next checked address if it cannot connect, within the same time limit. Git uses the checked addresses, with redirects and submodule fetching off. Use the final address of a server offering smart HTTP or SSH.

## What a sync needs

[Configuration](CONFIGURATION.md) sets the size, time and silence limits, the free space to leave and the number of mirrors per owner. Setting `mirrors.per_owner` to zero stops both new and existing mirrors. Allow disk room for the incoming packs under `work/` and a separate copy plus indexes in the repository. The worker reserves 16 MiB for the list it fetches and 256 KiB for the result.

Preparing an empty repository shares the places for forks and templates. One person can have one copy under way, two copies can run on the server and eight can wait. A sync keeps its own place from the start of the transfer until the objects and refs are in. Forks and templates keep both their places while mirrors sync.

Three tasks can run at once, one per owner and per person, two per host. They have threads of their own, separate from packing. A Git process gets at most one sixth of the memory available to the worker service. A child of the server uses one eighteenth. Both also observe `git.memory_mb`. The service installed by default has a quarter of the machine's memory.

A large repository can need considerable memory even when only one ref changed. In a local probe with 100,000 synthetic commits and 300,000 objects, three concurrent fetches and three concurrent pushes in separate rounds each used about 95 MiB peak per command. The source pack had no bitmap. Allow room for Git's helper processes and the worker too. If Git reports insufficient memory, the mirror queues one retry alone with three times the ordinary share, still subject to the Git limit. It gets at most 15 minutes and at most one such retry per day, including across restarts. Other waiting ordinary work gets a turn between exclusive retries. The oldest retry waits up to five seconds for running jobs to finish. If one is slow, ordinary work can use the spare places again. The retry has the next idle worker reserved. To avoid a permanent wait under continuous traffic, after one configured timeout new jobs get only the time left until the second timeout. The last five seconds are kept free for the handover. If that still fails, the result tells you the limit Git exceeded. Git does not report how much more it would have needed.

## How a job finishes

1. A task named `mirror.sync` writes an order with the mirror revision and a snapshot of the branches and tags. Each list has a file of its own with one ref per line. Every five minutes `mirror.sweep` schedules overdue work and removes abandoned orders.
2. [The worker](BACKGROUND-WORK.md#the-worker) claims the order. The server checks its revision and the maker's rights again and sends the destination and sign-in through the worker socket. Git reads the sign-in from an anonymous file. The server gives out one ticket per claim and stops the sync if asked twice. The worker builds a temporary repository in its results directory. It borrows objects from the repository without advertising the refs of the lending repository.
3. For a fetch, the server checks the names, counts and object format. It uses `take_foreign` to copy the packs, build its own indexes with strict object checks, verify connectivity and apply any limit on individual files. The worker cannot install an index or change a ref.
4. The server applies pruning and protection and moves refs through the same path as pushes, 200 at a time. It records the result before deleting the job. The same transaction increments a counter on the mirror. After a restart a finished job can be used only if its counter still matches, so it cannot stand in for the next sync. A repeated transfer compares refs first. The server reconciles an interrupted ref change with its history.

## For the pages

Use the repository's `mirror`, `mirror_interval`, `mirror_updated` and `mirror_last_sync_at` on ordinary repository pages. Give a pull mirror a read-only code view and a link to settings for administrators. Import can follow or copy once. Explain the private default, that the first sync runs in the background and how to install an SSH key.

For administrators, `GET /api/blood-source/v1/repos/{owner}/{repo}/mirrors` returns the pull mirror first if present, then the push mirrors, oldest first. Under that same address, `POST` adds a push mirror (201), `PATCH /{id}` edits either kind (200), `DELETE /{id}` removes it (204), and `POST /{id}/sync` queues one sync (204). Deleting a pull mirror converts it. Show the difference in the confirmation. The address, login, secret, interval, active switch, pruning for pull and branch filter and on-push switch for push are editable. Leave the secret out to keep it, or send an empty string to remove it.

The list entries and the answers to add, edit and confirm have these fields.

| Fields | What to show |
|---|---|
| `id`, `direction`, `name`, `address`, `is_once` | The number for actions, pull or push, remote name, destination or source, and whether the copy will convert automatically |
| `login`, `has_secret`, `public_key` | A mark for a stored secret. Show the public key for copying and explain which access it needs |
| `host_key`, `offered_key` | Null or an object with `kind`, `key` and `fingerprint`. Show both fingerprints on a change and send the proposed `key` to `POST /{id}/host-key`. A 409 means refresh before deciding again |
| `interval`, `prune`, `on_push`, `branch_filter` | The schedule and the rules for this direction. Warn about replacement and deletion before enabling a push mirror |
| `is_active`, `off_because`, `maker` | Off by choice, off because the maker lost access (`maker`), or active. The maker's name may be null. Explain who will take responsibility when reactivating |
| `state`, `created_at`, `tried_at`, `synced_at`, `next_at` | Waiting, running or idle (empty string), and the available times. A null last sync means it has never succeeded. A null next time means none is scheduled |
| `failures`, `last_error` | Consecutive failures and a message to render as plain text. A nonempty message with zero failures describes a partial success |

Show archived repositories without controls. Show an empty list separately from a missing or inaccessible repository. Refresh after queuing work and after a one-time import completes.
