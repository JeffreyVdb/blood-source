# Git and accounts: how it works

Decided for phase 2 on 2026-12-27. [ARCHITECTURE.md](ARCHITECTURE.md) says where code goes; this file says what the parts promise each other. The tables are in `server/src/store/migrations/0002_accounts_and_repositories.blood`, with a comment on each.

## Who may do what

`bs.access` decides, and nothing else does. `bs.access.decide(subject, action, target)` is a pure function that answers `Allow`, `Hide` or `Refuse`.

- Every entry point (API, Git over HTTP, Git over SSH, web, admin socket) turns its credentials into a `Subject` and asks before it does anything. There is no second path.
- What is not allowed by a line in that function is denied.
- `Hide` answers exactly like something that does not exist: same status, same body, no redirect. Whoever may read no part of a repository gets `Hide`, for every action, and whoever may not read one part gets it for all that is about that part. `Refuse` (403) is only for people who may see it.
- Git over HTTP answers 401 to a stranger for private and for missing repositories alike, because `git` asks for a password only then. With credentials, both are 404.
- Lists and counts are filtered in SQL by the same rules, and a test compares each of these conditions with `decide` for random people, agents, teams, tokens and jobs: `visible_repositories` for the code, `known_repositories` for that a repository is there, `visible_conversations` for issues and merge requests.

**Permission on a repository** is the highest of:
- site administrator: `Owner`
- the owner itself, and the person an owning agent belongs to: `Owner`. Otherwise an agent, which has at most what its person has, could not read its own repositories
- role in the owning organisation: owner → `Owner`, writer → `Write`, reader → `Read`. The role member gives nothing by itself
- collaborator: `Read`, `Write` or `Admin`
- anybody, on a public repository: `Read`

**Rights for each part** come from the teams of an organisation. All of the above count for the whole repository. A team instead has a right of its own, none, read or write, for each of code, issues, merge requests, releases, wiki, projects (the board), packages and actions, in repositories that it names or in all of the organisation (`bs.access.Rights`, `bs.organisations.Teams`).

- For each part, the highest right counts: that of the whole repository, and those of all teams somebody is in. A team never takes anything away. An agent has for each part the lower one of its own and its person's.
- Wiki and packages do not exist yet. Their rights are kept, and count as soon as they do.
- **Who reads any part knows that the repository is there** (`SeeRepository`): its name, its description, its topics and its owner. All that comes from the code needs `ReadRepository`: files, commits, branches, statuses, sizes, the time of the last push, forks and clones. A part without a right is missing everywhere: in the API, on the pages, in counts, search, activity, lists over all repositories and what one is reminded of.
- **Issues and merge requests share addresses, and not rights.** Code that knows which of the two it is about asks for that one (`allowed_on`, `may_on`). Only what both have, such as labels, milestones and the board, is content with either.
- **Merge requests need the code.** They show commits, changes and lines of code, so without the right to read code nobody has a right to merge requests either, whatever a team says.
- Reading issues and merge requests includes opening them and taking part, as in public repositories. Writing is for managing them. Merging is writing code.
- A team never administers. It gives no settings, no collaborators and no new repositories. For that there are the roles, and collaborators with `admin`.
- Whoever joins a team without being in the organisation becomes a member with the role member. Leaving the organisation ends all teams. Owners make, change and delete teams, members see them, and to others they do not exist, by number or name. There can be 100 in an organisation.
- A transferred repository leaves its teams. A deleted account comes back into the teams that are still there.
- **A public repository stays readable for everybody**, so a team only matters there for writing.

Site administrators may create repositories for other people, with a token only if it has `write:admin`.

Everybody may ask what they may do themselves, and `Admin` may ask about others. That somebody can do something only because they run the server is told to those who run it. A disabled account may do nothing. Who may write is told to those who may write too, because it says who is in an organisation.

`Admin` changes settings and collaborators. Only `Owner` renames, transfers, deletes, or makes a private repository public.

**Nobody gets a repository without being asked.** Owners give it at once to themselves or to an organisation in which they may create repositories. To anybody else they offer it, and until the receiver accepts, nothing changes: the owner keeps it, and pushes go on.
- The receiver finds offers at `/user/waiting` and accepts or refuses there. They see the name, whether it is private, who offers it and until when. They cannot read a private repository before it is theirs. For an organisation, whoever may create repositories in it answers.
- Site administrators can answer for any organisation through the API. Their list at `/user/waiting` shows offers to organisations only where they are owners or writers.
- An offer ends after [14 days by a reliable clock](BACKGROUND-WORK.md#what-is-deleted-for-its-age), when an owner takes it back, when the repository or one of the two accounts is deleted, and when it is accepted or refused. An attempt to accept after a clock jump or outside the stated dates ends the offer without moving the repository. When it is accepted, the right of whoever made it is asked again. If they lost it, the offer is not there any more for the receiver.
- One person can have 20 offers waiting, and there can be 100 for one receiver. A repository is offered to one at a time.
- If the receiver has a repository of that name already, accepting answers 409 and the offer stays.
- Administrators of the site cannot push a repository on somebody through the API either. On the machine itself, whoever runs the server can.
- [What a transfer ends](ISSUES-AND-MERGE-REQUESTS.md#forks) happens when it is accepted, not before.

**Then it is limited:**
- An agent has at most what the person it belongs to has. It gets nothing by itself: give it a role or make it a collaborator. It never administers the site.
- A token has scopes, named as in Forgejo: `read:repository`, `write:repository`, `read:user`, `write:user`, `read:organization`, `write:organization`, `read:admin`, `write:admin`, `read:issue`, `write:issue`, `read:misc`, `all` and so on. A token may be limited to named repositories. Others then look to it as they look to a stranger: it reads what is public, and changes nothing there, not even by opening an issue or making a fork.
- An archived repository takes no changes except unarchiving, transferring and deleting. Renaming one, or making it public, needs `AdminRepository` besides `OwnRepository`, and that is refused while it is archived.
- A disabled account, an agent of a disabled person, and an expired token or session are nobody at all: 401.

Tokens, passwords, SSH keys, sessions and identities can be changed with a session, a password or the command line, never with a token. A token with `read:user` can list the SSH keys of its account.

**The one who runs the server** is `bs.access.Operator.subject()`: an administrator without an account, who may also manage what lets others in. It is a service, and only the command line and the socket of the server's user provide it. A route that wanted it would not compile. Site administrators do not have that right: they cannot make tokens for others or set their passwords.

## Accounts

The services around accounts take the `Subject` of who asks and call `bs.access.decide` themselves. Routes and commands only translate. All of them fail with one type, `bs.accounts.Problem`, which has a sentence for people and a sort for choosing the HTTP status.

- `bs.identify` turns a session, a token, a name with a password, or an SSH key into a `Subject`. A disabled or deleted account and an agent of such a person never get through.
- **Disabling** is for administrators. It ends all sessions at once, also those of the person's agents. Tokens and keys stay, and work again after enabling.
- **Deleting** keeps the row of the account. Its sessions end, and its agents are deleted too. Its name, addresses, keys, identities and earlier names are free for others at once. An account that owns repositories cannot go, and deleted repositories that can still be restored count.
- **Bringing an account back** is for the one who runs the server, for 30 days. Deleting moves the rows of the account and its agents from their tables into `deleted_rows`, as JSON with hashes as they were. `server/src/accounts/deleted.blood` lists the tables, and a test compares that list with the schema. Restoring moves the rows back in one transaction.
  - What others have taken since stays theirs, and the answer names it. If the name is taken, the account needs a new one. A confirmed address that is taken comes back unconfirmed. An agent whose name is taken stays deleted, and can then be brought back by itself under another name.
  - A membership needs both sides. If the organisation and the member are both deleted, it returns with whichever comes back last. An organisation only comes back when one of its owners is active, and an agent never gets a higher role than its person.
  - What the account was limited to stays: a disabled one is still disabled, and a token that was limited to a repository that is gone may read no other.
  - After the 30 days the saved rows are deleted, with addresses and hashes. The row of the account stays, with its name and profile.
- **There is always** an administrator who is not disabled, and in every organisation a person as owner who is not disabled. This also holds for the command line, and for disabling: whoever owns an organisation alone can be disabled once it has another owner.
- **Renaming** leaves a redirect. It ends when another account takes the name.
- **Email addresses** count as confirmed only if the identity provider or an administrator says so. One account can have a confirmed address.
- **Agents in organisations** are there only with their person, with the same role or a lower one. If the person gets a lower role or leaves, so do they.

## Pictures

People, organisations and repositories can have a picture. `bs.avatars` keeps it.

- **What somebody sends is never kept or served.** It comes within JSON, with at most 10 MB. `blood-source preview`, a process of its own with little memory and time ([LARGE-FILES.md](LARGE-FILES.md)), reads it and makes a new picture of the square in its middle, with sides of 320 pixels at most: JPEG, or PNG if something shows through. PNG, JPEG, GIF and WebP work. SVG is refused, because it is a program and not a picture.
- **It is in the database**, in the row that says whose it is. It has some ten kilobytes, so it needs no place of its own on the disk: it is there with its row or not at all, and every backup has it.
- One person can upload one picture at a time. The server takes at most eight requests, each with a minute to send at most 14 MiB of JSON (112 MiB of body data in all). Only after the body arrives does it take one of four places for decoding. If there is more than one decoder, one stays free for previews. A busy server answers 503 so the upload can be tried again.
- **Nobody else is ever asked.** Who has no picture gets a cell in the colour that belongs to the name. The web interface draws it with initials, and `/avatars/{name}` sends it as PNG without them, for other programs. There is no Gravatar and nothing like it.
- **Who may see the account or the repository sees its picture**, and for everybody else it is missing like the rest. Whoever may change the profile or the settings may change it.
- **Agents have none.** They have the sign of an agent everywhere, so that none of them passes for a person.
- **A picture belongs to an account, not to a name in a commit.** An author whose email address belongs to nobody here has initials, also if somebody else has that name.
- Another picture takes the place of the old one, which is gone. Those of a deleted account are gone after 30 days, with the rest of it, and those of a repository when it is deleted for good.

Addresses are `/avatars/{name}` and `/repo-avatars/{owner}/{repo}`. With `?v=` and the version, a browser keeps a public one for good. All others it has to ask for each time, because rights can end.

## Signing in

There is no open registration. An unknown identity becomes an account with an invitation only.

**An identity is never connected to an existing account because the email address is the same.** Addresses are given to other people, some providers confirm what they did not check, and whoever takes over a provider could take every account whose address they can guess. An invitation creates an account with an identity. Connecting one to an account that exists begins in a session of that account, in its settings.

What connecting has to withstand, and how:

| Somebody… | What stops them |
|---|---|
| finds an open browser and connects their own identity, to come back later | The password is asked again, with the same count of failures as signing in. Without a password, the session must have begun at most 10 minutes ago |
| makes another person's browser begin or finish it (CSRF) | Beginning is a `POST` from our own page. What comes back needs the cookie of that sign-in **and** the same session, whose number is in the row of `sign_ins` |
| sends their own answer of the provider to another person, who would then sign in to a foreign identity | The same: the state belongs to the session that began |
| uses an answer twice | `resume` takes the row in one transaction, before the provider is asked |
| ends the session in between, or the server stops | The row goes with its session (`ON DELETE CASCADE`). A new start begins with what the database says |
| has an identity that belongs to another account | It is refused, and neither account changes |
| has a token or an SSH key | Neither can connect or disconnect. A session is needed |

Disconnecting and changing the password end all other sessions, because somebody else may be in one. Connecting ends none: it takes nothing from anybody. What stays weak: a provider that signs people in silently makes "a new session" a small hurdle, so accounts without a password depend on how the provider asks.

Each sign-in at the provider has a cookie of its own, named after its state, so several can be open in one browser. At most five are kept.

With OpenID Connect, `bs.signin` does everything but talk to the provider: `begin` gives state, nonce, PKCE verifier and a secret for a cookie, `resume` takes the sign-in back up once, in the same browser and within 10 minutes, and `finish` takes the claims of the checked ID token.

The secret for the cookie is a cookie of its own, `SameSite=Lax`, because the provider sends people back from another site. `bs.oidc` is asked between `resume` and `finish`, when no transaction is open. Whatever goes wrong there leads to the sign-in page with a short code, never with the words of the provider. A new session always has a new secret, and ends the one that the browser had before.

The code of an invitation is never part of an address that a server sees: the link is `/invite#<code>`, and the page sends the code in the body of a request. Accepting one with a password creates the account and its first session in one transaction.

An invitation is valid for 7 days, at most 30, and is used once. It ends with the rights of the administrator who made it. One for an email address can only be accepted by a sign-in that confirms this address, not with a password, because nothing else here proves whose an address is.

Failed passwords are counted per account name and per address (per /64 with IPv6), in the table `sign_in_failures`. After 10 for a name or 30 for an address, the next attempt has to wait, from 1 second up to 60. The count of a name does not matter at an address where the account has a session, so others cannot keep somebody out there. After 15 minutes without a failure it is forgotten. The address comes from `X-Forwarded-For` only if the connection comes from one of `http.trusted_proxies`. If a proxy is not among them, all its clients share one count.

**Many addresses at once.** Checking a password costs 128 MB and a third of a second, on purpose, and two are checked at a time. So guesses from enough addresses use up all of it, and a limit for each address does not help. Three things keep that from shutting everybody out:

- Whoever comes from an address where anybody is signed in goes first. Only the address counts. If the name did, the time would tell which names exist.
- At most ten passwords of such addresses and ten of others are looked at or waiting. The next one is told "busy" at once, before anything is written, so neither the threads of the web server nor the database fill up.
- Sessions, tokens, SSH keys and the identity provider need no password, and go on as always.

What stays: during such an attack, somebody at a new address who has only a password may have to try several times.

**Rows for people without an account have a limit.** `sign_in_failures` keeps at most 20,000 names and addresses, and those with the fewest failures go first. `sign_ins` keeps at most 100 sign-ins under way for one address and 20,000 in all, and the oldest go first, so whoever begins many loses their own. An attempt that nobody had time for leaves no row. The daily clean-up deletes what is over.

A session ends 30 days after its last use, and after 90 days in any case. Changing a password needs the old one and ends the other sessions.

## Secrets

`pkg/copenssl` loads the OpenSSL of the system (`libssl.so.3` or newer) when the program starts, with `dlopen`. Reasons: Blood's cryptography and TLS are unaudited; OpenSSL is audited, is on every machine that has OpenSSH, and gets its security updates from the distribution, without a new release of ours. Nothing is vendored that we would have to patch in a hurry. Without it, `serve` does not start and says what to install.

| What | How |
|---|---|
| Random values | `RAND_bytes`, 256 bits for anything that lets somebody in |
| Tokens, sessions, invitations, sign-in state | Shown once. Stored as SHA-256. That is enough because they are random, not chosen by people |
| Passwords | scrypt, N=2^17, r=8, p=1, 128-bit salt, parameters stored with the hash. At most two at a time, so that guessing cannot use up memory |
| Comparison | `CRYPTO_memcmp`, or a lookup by hash |
| Identity provider | TLS with the system's certificate authorities, or `oidc.ca_file`; host name checked; `https` only |
| ID tokens | RS256, PS256, ES256 and EdDSA by the provider's keys, checked by OpenSSL. `none` and HS256 are refused |

An unknown name and a wrong password cost the same time and get the same answer.

Tokens look like `bs_pat_` and 43 characters (base64url). Clients send `Authorization: token X`, `Authorization: Bearer X`, or Basic with the token as password and any name.

## Local sockets

Only one process opens the data directory, so other commands ask it. Two sockets, one protocol (`bs.link`): frames with one byte of type, four bytes of length (big endian, at most 1 MiB), then the content. The first frame is a JSON request with an `op`.

| Type | Name | From | Content |
|---|---|---|---|
| 1 | Request | client | JSON: `keys`, `session`, `hook` or `admin` |
| 2 | Answer | server | JSON, and the end |
| 3 | Refused | server | A sentence for people, and the end |
| 4, 5 | Input, InputEnd | client | Bytes for standard input, or for a hook the lines that Git gave it. They are not in the request, because a push of many refs has more than 1 MiB of them |
| 6, 7 | Output, Errors | server | Bytes for standard output and standard error |
| 8 | Exit | server | One byte: the exit code, and the end |

A connection that ends without one of the ends was cut: the outcome is unknown. A `hook` request names the push, its secret and Git's quarantine directory, which the server needs to look at objects that are not in the repository yet.

| Socket | Who | What |
|---|---|---|
| `<data>/control.sock`, mode 0600 | The user of the server, root | Hooks of Git, `blood-source admin ...` |
| `<data>/work/server.sock`, mode 0600, or 0660 with the group of `worker.user` | Checked by `SO_PEERCRED`: root, the server's user, `worker.user` | [The worker](BACKGROUND-WORK.md#the-worker) asks whether there is work, and nothing else |
| `ssh.socket`, mode 0666 in a directory of its own | Checked by `SO_PEERCRED`: root, the server's user, `ssh.user` | `keys` and `session` |

Every user of the machine can connect to `ssh.socket`, because sshd may run its command as another user than the server's, and is then turned away. So that nobody fills the log that way, it gets each kind of refusal once a minute, with the number of those it did not get (`not_logged`).

When no server runs, `blood-source admin` takes the lock and does the work itself, with the same function, `bs.admin.run`. If it finds no database, only `admin person create` and `admin invite` make a new one, so that a mistyped directory does not become an installation.

Passwords are read from a file or from standard input, never from an argument, because other users of the machine can see those. `admin token create` writes the token to standard output and nothing else. A name that an account had before is refused, because somebody else may have it tomorrow.

## SSH

sshd runs `blood-source ssh keys --socket S %u %t %k` as `AuthorizedKeysCommandUser`. It answers with one line, or none, and only for `ssh.user`, so a mistake in sshd's configuration opens no other account:

```
restrict,command="/usr/bin/blood-source ssh session --socket S --key 12" ssh-ed25519 AAAA...
```

`ssh session` only passes bytes. It sends the key's number, `SSH_ORIGINAL_COMMAND`, `GIT_PROTOCOL` and `SSH_CONNECTION`, and the **server** reads the command, asks `bs.access`, and runs Git. So the SSH user needs no rights on the data directory, and pushes over SSH and HTTP take the same path. The server knows exactly `git-upload-pack`, `git-receive-pack` and `git-upload-archive`, with one path. `git-upload-archive` does not know `transfer.hideRefs`: whoever may read a repository and knows the full name of a kept ref can ask for its files. With no command it says hello. Everything else is refused.

A person and their agents share at most three quarters of `ssh.sessions` across all their keys. The last quarter goes to people who have no session yet, unless one that stands still can give way. An account can have 100 keys. If it had more before, it keeps them. When no place is free, a session that has stood still for longest gives way, as over HTTP. After 128 KiB of input Git may take up to five minutes to compute before the session counts as stalled again. Once Git sends 1 KiB back, the usual eight seconds apply, except to a push that has arrived whole. A session gives way only when someone needs a place. The sessions of a deploy key count for [whoever answers for it](SSH.md#deploy-keys).

## A push

One function, `bs.pushes.receive`, does this for SSH and HTTP.

1. `bs.access` allows it. A row in `pushes` with state `open` is committed.
2. `git receive-pack` runs. Its input goes from the client through a pipe, never held as a whole. New objects are in Git's quarantine.
3. The `pre-receive` hook asks the server over `control.sock`, with a secret that only this push has and that the server keeps in memory only. The server refuses names under `refs/blood-source/` and `refs/pull/`, invalid names, `HEAD`, and two changes of one ref. It looks up again who pushes, because an upload can take hours: whether the account is disabled, whether the token or the SSH key is still there and good for this, whether they still administer the site, and what they may do in this repository. For a change of refs by the API it is the same. While another push is between its own step 3 and 7 with one of the same refs, this one waits, for ten seconds at most. Then the server compares the repository as in step 7, and refuses a ref that is not what the client thinks it is. For each ref that is deleted or forced it keeps the old commit in `refs/blood-source/kept/<milliseconds>-<push>-<n>`, durably. Then it commits the proposed changes to `proposed_changes`, and answers yes. Before all this it looks for [large files](LARGE-FILES.md#large-files-in-ordinary-commits) in the quarantine directory: one can be larger than the repository takes, and several can be a reason for a hint, which goes to the client with the answer. Phase 4 puts protected branches here.
   While somebody changes a rule for branches or tags, pushes wait for that, and it waits for those that were allowed before: [A rule that changes](ISSUES-AND-MERGE-REQUESTS.md#a-rule-that-changes).
4. From the moment the hook asked, nothing that Git says is passed to the client yet.
5. After the server says yes to the whole push, the hook links the pack into the repository and syncs its directory. Git finishes moving the objects in and updates the refs. The process ends. If the client goes away meanwhile, Git is not killed: its input ends, and it either gives up or finishes.
6. The server compares the refs with the table `refs`, syncs the pack directory, then the directories of the refs that differ. Git synced the pack files and ref locks before renaming them.
7. In one transaction: write `ref_changes` and an event, update `refs`, close the push.
8. Now the client gets Git's answer. **So whatever a client was told is on disk, in Git and in the database.** If step 6 or 7 fails, the connection is cut, and the outcome is unknown to the client, which is the truth.

A crash in between leaves an open push. At the next start, before anything is served, the refs of those repositories are compared with the table and the missing changes are written, attributed by `proposed_changes`. A change that nobody proposed gets the account `NULL` and the state `repaired`. After that, all other repositories are compared in the background, which also covers a restored backup.

**Why every change is found, once, with the right author.** From the yes to its hook until it is closed, a push has its refs to itself. Before it gets them, everything that happened to them is recorded. So there is never more than one push that can change a ref, nor more than one change of it that is not recorded, and comparing two values is enough, also when a ref goes from A to B and back. A test goes through every order of two and three pushes, with a crash at every step (`server/src/pushes/attribute_tests.blood`).

- A lock in memory for each repository covers the comparison and steps 3, 6 and 7. Nobody holds it while a client sends data or `git receive-pack` runs.
- Git reads its refs one after the other, so the answer can mix two moments. That does no harm: the refs of a push that is under way are not looked at, that push records them itself, and all others stand still.
- If a comparison fails, nothing is written. The push counts as over, and the next comparison closes it.
- All of this needs the processes of a push to be gone when the server calls `finish` or `abandon`, and that none of an earlier server is left. See [When the server dies](#when-the-server-dies-while-git-runs).
- The same comparison points `HEAD` to `repositories.default_branch`, in case a crash came between the two.

Changes of refs by the API go the same way, without hooks: `bs.pushes.change_refs`.

**The first push chooses the default branch.** If a push makes the first branches of a repository, and its default branch is not among them, then the default branch becomes the only one that was pushed, or else `main`, or else `master`. With several others it stays as it is. Git refuses to delete the default branch.

**What a client gets.** The answer of Git, held back from the moment the hook asked, at most 64 MiB of it. Beyond that, or if the push could not be recorded, or if Git was ended by a signal, the connection is cut or the answer is an error. Fetching shows what happened. While refs are written nothing is sent: that took 15 to 37 seconds for a push of 1500 new refs on a busy laptop, so a proxy in front must wait longer than that for an answer.

Push options (`git push -o`) are refused, because nothing reads them yet.

### When the server dies while Git runs

A killed server leaves its `git receive-pack` behind, which could still move refs after the next server has looked at them. And a killed Git leaves files that block a ref, or the same push, for good. So the start does this before it reads a repository:

1. Every Git that the server starts inherits an open file, `<data>/git.lock`, with a lock on it (flock). The lock belongs to the open file, so it stays until the last process is gone that inherited it, also those that Git started. The next server ends every process that has this very file open with the lock, and waits until it gets the lock itself. If it does not get it within 30 seconds, it does not start.
2. With the lock, no Git of ours is running. Then it removes what killed ones left, however young: `*.lock`, `packed-refs.new`, the directories of broken pushes, unfinished packs, and the `.keep` file with which Git protects the pack of a push until the refs have moved. With such a file left, the same push fails for ever and no repack takes the pack. A `.keep` file of an administrator says something else and stays.
3. Then the pushes that were open are repaired, as described above. Only now are requests answered.

`tests/crash/run.py` kills the server at the prepared and committed stages of a Git reference transaction over HTTP and SSH. After restart it clones the repository and verifies the acknowledged history.

**If only Git is killed** and the server goes on, for example because the machine has no memory left, its locks of refs would stay: a signal leaves Git no time to remove them. The server notes that a process was ended by a signal, and removes `*.lock` below `refs/` and `logs/` and at the top, and the `.keep` files of pushes and fetches. It does so before the next push, at the end of one, and before maintenance, and only

- with the lock of the repository, while no push has asked its hook and is not over yet, so none may be changing refs;
- while none of the server's own processes that change refs or fetch is running there. New ones wait for these few milliseconds.

So the lock of a living Git never goes. A push that takes long after its hook delays this until it ends. Nobody is told that a push succeeded whose Git was killed. (`server/src/vcs/unlocking.blood`)

Do not run Git commands that write in a data directory while a server starts there: it would take their locks for abandoned ones.

## Object formats

Git names objects by SHA-1 (40 digits) or SHA-256 (64 digits). A repository has one of the two for good, and Git exchanges nothing between them. `repositories.object_format` says which. Repositories from before migration 3 are `sha1`, and so is a new one, unless `object_format_name` says `sha256`.

**The first push may be in either format.** Otherwise somebody with a repository in SHA-256 creates one here, pushes, and reads that "the receiving end does not support this repository's hash algorithm". So a repository to which nothing was ever pushed offers a push both formats, and takes that of the push:

1. Git's first answer to a push names what the server can do. In that of an untouched repository, the server adds the other `object-format`. Over HTTP this is the answer to `info/refs`; over SSH the server writes it before it starts Git. The ids in it are in the present format, which is the first one named, as the protocol wants it.
2. The first line of the client says which one it uses. The server reads it before it starts Git or records the push. If it is the present format, all goes on as in [A push](#a-push).
3. If not, then with the repository's lock, after the rights were checked: no push is under way, nothing was ever pushed, and neither Git nor the database has a ref, also none of the server's own.
4. A new empty directory in the other format is made under a new `storage_key`, as for a new repository.
5. In one transaction, `repositories` gets the new key and format, the old key goes into `purges`, and the event `repository.updated` names `object_format`.
6. The push begins in the new directory, and is recorded as always.

After a crash before step 5, the repository is as it was, and `doctor` names the directory that nobody uses. After one later, it is an empty repository in the new format, which takes the next push. The old directory, in which there is nothing, goes with the next hourly purge or the next start, not at once, because a backup may be reading it.

- A repository that was ever pushed to keeps its format, also when its branches were all deleted, because the server still has what they led to. Pushing the other format to it fails in `git` itself, with the sentence above. **What to do:** push to a new repository.
- If two first pushes in different formats come at once, one of them is refused with a sentence that says why (over HTTP with 409), and changes nothing.
- A fetch or clone never sees two formats. A clone of an empty repository gets the present one.
- Pushing the shortened history of a shallow clone into an empty repository is refused, as Git does by default: "shallow update not allowed".

Tried with Git 2.43.0 and 2.56.1 as clients, over HTTP and SSH, with protocol 0, 1 and 2, in both directions. `tests/git/run.py` does it with the Git that is installed, and kills the server between the steps.

## Git over HTTP

`server/src/web/git.blood`. The addresses are `/{owner}/{repo}/info/refs`, `/git-upload-pack` and `/git-receive-pack`, with and without `.git`.

- Only the smart protocol, versions 0, 1 and 2. The old way of reading the files of a repository one by one gets 403 and a sentence.
- **Tokens only**, as the password in Basic with any name, or as `Bearer` or `token`. The password of an account is not looked at, and the 401 says so. A sign-in cookie never counts here, so no page can make a browser push.
- `git` sends a token only after a 401. So on a public repository a wrong token goes unnoticed until somebody pushes.
- An old name of a repository answers `info/refs` with 301, for those who may read it. `git` follows that and uses the new address for the rest, also for a push. Over SSH the old name works, with a note.
- Bodies are streamed, chunked ones too. Compressed ones are unpacked in pieces, up to 64 MiB for a request, because a small one can become very large. Git compresses only what it asks for in a fetch, never a push. The size of a push has no limit yet, but [its memory and its processor time](#what-git-may-use) have.
- A client may be silent for ten minutes, because it can take that long to look for what to send. Over SSH it is half an hour. After that the push is cut, and nothing of it is there. When Git needs long, nothing is sent. A proxy in front has to allow for both, and must not collect whole requests or answers before it passes them on.
- Fetches and pushes have places of their own (`http.exchanges`), so they never keep pages from being answered, nor the other way round. [ARCHITECTURE.md](ARCHITECTURE.md#slow-clients) says who has to wait or give way.

**Partial clones** work with `blob:none`, `blob:limit=<size>` and `tree:0`. Others are refused by Git with a sentence. For them it would look at every directory of every commit for each fetch, and `combine:` does that several times over. Measured with 60,000 files and 300 commits, on one thread: 2 ms without a filter and with the filters for files, 1 ms for `tree:0`, 49 ms for `tree:2`, 56 ms for `tree:3`, and 505 ms for a combination. With protocol 0, a checkout after such a clone fails, because nobody may ask for objects by their hash there. Git uses 2 by itself.

**Archives** come from `git archive`, over HTTP and with `git archive --remote` over SSH. Git obeys `.gitattributes` in the repository: `export-ignore` leaves files out, and `export-subst` writes facts about the commit into them. People rely on both, so they work. But with `export-subst` a small file can become any size: in a probe a repository of 3.3 KB made a tar of 1.2 GB in 0.6 seconds. So an archive ends at `git.archive_mb`, or when Git has worked on it for `git.archive_seconds`. Only the time counts in which the server waits for Git, so a slow line takes nothing away. An hour is the most in any case, over SSH too. Git keeps each file whole in memory while it writes facts into it; these limits do not change that. Over HTTP, Git also runs [a filter of ours](LARGE-FILES.md#archives) that puts large files in the place of their pointers. The name `lfs` of the filter is ours, and a repository can only choose which files go through it.

**What everybody should know:** with protocol 2, whoever may read a repository can fetch every object in it by its hash, also one that no ref holds any more. A forced push or a deleted branch does not make a secret disappear: what was replaced is kept for 30 days on purpose. Whoever pushed a password has to change it.

## What Git may use

What a repository holds decides how much memory Git needs, and it can be far more than what was pushed. So every process of Git has a limit, and there are only so many of the hungry ones at a time. (`server/src/vcs/engine.blood`)

| Kind | For | Memory of each | At the same time |
|---|---|---|---|
| Short | Questions for pages and the API | 256 MiB | `git.processes` |
| Listing | All files of a commit | 256 MiB | Half of `git.processes` |
| Heavy | The same question once more, if that was not enough | 1.5 GiB | A quarter of the memory of the machine, 1 to 8 |
| Stream | Archives, `.diff`, `.patch`, files over 48 MiB | 1.5 GiB | Half of the memory, 1 to 24 |
| File | Other files | 256 MiB | `http.downloads` |
| Long | Clones, pushes, forks, maintenance, backups | `git.memory_mb` | One for each that `http.exchanges` and `ssh.sessions` let in, and for the server itself `git.processes`, at least 8 |
| Aside | What prepares pages after a push, first to go when memory runs out | 1.5 GiB | One |

The smaller of physical memory and the limits of the enclosing control groups counts. Short commands, listings and files get at most an eighth of it each, heavy commands, streams and preparation at most a quarter. Clones, pushes and other long commands get at most half of it each by default. Their number does not depend on memory, because most of them wait for a client and slow clients must not keep others waiting. [Measurements on small machines](INSTALL.md#memory).

- **The limit counts what a process writes** (`RLIMIT_DATA`), not the packs that it maps. Those can be larger than the memory, and the system takes them back when it needs room. So a large repository does not fail for its size. [The measurements](PERFORMANCE.md#memory-of-git).
- **What is still too much** is answered with 413 by the API, and pages say that a comparison is too large. Webhooks are sent without the list of files then. Nothing is tried again and again.
- **Before Git compares, archives or lists the files that differ,** the server counts how many files that is about, and reads each directory once, however often it is there. Beyond 300,000 changed files, or 1,000,000 in an archive, Git is not asked at all.
- **Text files over 8 MiB** are compared as binary ones, and have no blame. A `.diff` or `.patch` has files up to 384 MiB, before and after together.
- **A merge request as mail** (`.patch`) may cover up to 128 commits, including merges, which Git leaves out of the mail. The 300,000 changed files and 384 MiB of file contents count across the series, including intermediate versions. The server holds up to 64 MiB of mail and waits up to 30 seconds for Git to write it. It answers 413 before sending any mail if a limit is exceeded. A `.diff` still compares the endpoints.
- **Waiting:** at most 8 listings, 16 heavy questions and 8 streams wait for a place, others get 503 at once. Each keeps a request of `http.workers` waiting, and other pages need those.
- **When the whole machine runs out,** the kernel ends a Git first and not the server: every Git has a higher `oom_score_adj`. Heavy ones go before short ones, and clones, pushes and maintenance last.
- **A push has a limit on processor time too,** `git.push_cpu_seconds`, for each process that it needs. A push that reaches one of the two limits changes nothing, and `git` shows which one it was.
- **Maintenance that reaches the limit** changes nothing either: old packs are deleted only after new ones are complete and synced. It is a failure like any other, tried again after an hour, then after two.
- **History as it is:** commits with dates that Git cannot print, with headers it does not know, or with more parents than anybody counts are taken and shown, because imports bring them. What cannot be read is one odd row in a list. Paths over 4,096 bytes are left out, and the page says how many.

**The server itself.** File contents in JSON of 512 KiB and more are built six at a time, and the messages in one list of commits are cut after 2 MiB together. Memory in larger pieces goes back to the system as soon as it is free.

**What the service around it needs.** With systemd: `OOMPolicy=continue`, or systemd stops the whole server when the kernel ends one Git, and `MemoryMax=`, so that Git and the server together leave the rest of the machine alone. The server reads that limit and chooses its numbers by it. The worker does the same with the limit of its own service, and the two together stay below what the machine has. A filter of system calls has to allow `prlimit64`, as `@default` of systemd does. If the system refuses it, the server says so in its log and Git runs without limits. `LimitDATA=` and `LimitCPU=` hold for the server too and are not needed.

## Changes through the API

Branches, tags and files that the API changes go through `Pushes.change_refs`, with the same checks and the same record as a push. `bs.edits` makes a commit first and then moves the branch from the commit it started on. If somebody was faster, it starts again on the new state, three times at most. That loses nothing, because an edit of an existing file names the version it means.

Such a commit has the full name of the account, or its name, and its main email address if that is confirmed. Otherwise it is `<account>@noreply.<host>`, and the server recognises that address as the account's. Anyone can put that address in a commit. Neither the address nor the picture beside it proves who wrote it.

The server signs such a commit if the committer is who is signed in, see [Signed commits](#signed-commits).

## Signed commits

`bs.vcs` checks whether a signature fits a commit, and `bs.signing` says whose it is.

- **What counts.** The signature is by an SSH key of an account here, and that account has the committer's address: one that it confirmed, or `<name>@noreply.<host>`. Or it is by the server itself. Everything else is not certain, and pages say why.
- **Now, not then.** The key, the address and the account have to be there at the moment somebody looks. A key that was removed, or an account that is disabled, takes its signatures with it. The dates in a commit prove nothing, because whoever makes it writes them.
- **The committer, not the author.** A signature speaks for whoever made the commit. The author can be somebody else, so pages always name who signed.
- **How.** The server checks them itself with OpenSSL, in the form of OpenSSH (`gpg.format=ssh`), for Ed25519, RSA from 2048 bits, ECDSA, and security keys that somebody touched. No program is started. Of OpenPGP and X.509 it only says the kind: checking them would need another library, and lists of keys that nobody has here yet.
- **In doubt it does not count:** two signatures, two committers, a signature for the other object format, a commit of more than a megabyte.
- **For a protected branch**, one push has 30 seconds for 1,000 different commits of at most 1 MiB each and 256 MiB in all, headers included. All branches share these limits. The server reads up to 64 at a time. A merge has the same limits. When a limit stops the check, the server refuses the change and says to send smaller parts.
- **The server's own key** is Ed25519, made at the first start. It signs merges, squashes, rebased commits, updates of a branch, and files that somebody changes through the API as themselves. It says that the server made the commit for its committer, who was signed in. Everybody can read the public half at `/api/v1/signing-key.ssh`. With each of its lines behind `* namespaces="git" ` in a file, `git -c gpg.ssh.allowedSignersFile=<file> verify-commit` checks the same.
- **The private half** is in the database, encrypted with `secret-key`, and so in every backup. If `secret-key` was replaced, the server makes a new one and keeps the old public halves, so older commits still count. If it is missing or damaged while something else needs it, nothing is signed, the log says so, and branches that ask for signatures take no merges that need a new commit.

Protected branches can [take signed commits only](ISSUES-AND-MERGE-REQUESTS.md#protected-branches).

## Events

`events` is the only thing later phases read: an increasing number, a kind, the repository, the account, the time, and details in `ref_changes`. Each consumer keeps its position in `event_consumers` and moves it in the same transaction as its own work (`bs.events.unread` and `advance`). So nothing is missed and nothing happens twice.

## Repositories on disk

`<data>/repositories/<k[0..2]>/<k>.git`, `k` being 32 random hexadecimal digits from `repositories.storage_key`. Renaming and transferring change only the database.

- **Fork:** as creating, with the branches and tags of the original fetched in `tmp`, while `maintenance.lock` is held shared. The refs and the event are in the same transaction as the row. See [Forks](ISSUES-AND-MERGE-REQUESTS.md#forks).
- **Create:** make it in `<data>/tmp`, sync, move it to its place, then commit the row. A crash leaves a directory in `tmp`, which the next start deletes, or one in its place that nobody refers to; `doctor` names that one. If the row is refused, the directory goes the way of a purge.
- **Wiki:** a row and a directory like those of a repository, with `wiki_of` set: [WIKI.md](WIKI.md).
- **Redirects:** earlier names of owners and repositories lead to the present ones, for those who may read the repository. For others there is nothing. Whatever takes a name ends its redirect.
- **Delete:** sets `deleted_at` and `purge_after` (30 days). Undelete clears them. Purging commits a row in `purges` together with the deletion of the repository's row, then removes the directory, then the row in `purges`. If a backup holds `maintenance.lock`, the directory waits for the next time.
- Git's configuration of each repository comes from the server with every command (`-c`), not from files that a push could change. `core.fsync=all`, `core.fsyncMethod=fsync`, `receive.fsckObjects=true`, `transfer.hideRefs=refs/blood-source/`, `receive.unpackLimit=1`, `gc.auto=0`, `maintenance.auto=false`, `receive.autogc=false`, `core.logAllRefUpdates=always`, `uploadpack.allowFilter=true`, `core.hooksPath` (ours for a push, `/dev/null` for everything else). The whole list with everything else that a call gets is in `server/src/vcs/run.blood`.
- **The file `config` of a repository is the server's own, to the letter** (`bs.vcs.config_text`): the format, `bare` and `filemode`. Git obeys what is in it, and settings such as `filter.<name>.smudge`, `diff.<name>.textconv` and `merge.<name>.driver` start programs under names that anybody can choose, so `-c` cannot switch them off. Those with a fixed name are set with every call all the same, and `GIT_ALLOW_PROTOCOL=file` keeps Git from going anywhere else. A restore writes this file anew. `doctor` reports a file that differs, and files that the server never makes: `hooks`, `info/attributes`, `info/grafts`, `objects/info/alternates`, `shallow` and a few more.
- Git gets an environment made from nothing: no `GIT_*` of the server, no configuration of the user or the system.

**What Git syncs, and what we do.** Measured on Git 2.56.1 with `core.fsync=all` and `core.fsyncMethod=fsync`, except for a new fork as indicated. The counts are the sums of the `fsync/hardware-flush` counters in `GIT_TRACE2_EVENT`, including child processes. We compared the files before and after each command and recorded which files Git synced. A pack holds many objects in one file. No command here synced a directory.

| Command and example | Files written | Git flushes | What Blood Source syncs |
|---|---|---|---|
| `init --bare --template=` | `HEAD`, `config` | 0 | All files and directories of the new repository and its parent |
| `mktree -z` (formerly used for edits) | 1 tree | **0** | Replaced by the next command |
| `hash-object -w --stdin`, also with `-t tree` or `-t commit` | 1 blob, tree or commit per call, including signed commits | 1 each, including an LFS pointer and the empty tree | Each loose file and its directories |
| `mktag` | 1 annotated tag, also for a release | 1 | Each loose file and its directories |
| `merge-tree --write-tree`, also with `--merge-base` | 1 merged blob in `a/b/file` and 3 trees | 4 each for merge, squash and one rebase step | All objects the result adds to the two inputs, including the commits made afterwards |
| Repeating a blob, tree, commit or merge | No new files | 0 | The same loose files and directories as on the first write |
| `update-ref` for a branch or lightweight tag | 1 ref and its logs | 1 for the lock file | Directories of the ref and its logs |
| Delete a loose or packed ref | Remove the ref or rewrite `packed-refs` | 0 or 1 | Ref directories and the repository directory |
| `symbolic-ref` | `HEAD` | 0 | `HEAD` and its directory |
| `receive-pack`, one branch and 20 objects | Pack, index, reverse index, ref and logs | 5 including a batch flush and the ref lock | Pack directory in `pre-receive` before Git moves any ref, then again before ref directories and the answer |
| `fetch` from another repository, 20 objects | Pack, index, reverse index | 3 | Pack directory before making a ref |
| New fork, `fetch` and `pack-refs --all` with `core.fsync=none` | The three pack files and refs | 0 and 0 | All files and directories before the fork gets its name |
| New repository from a template, `pack-objects --revs` (3 objects) | Pack, index, reverse index | 3 | All files and directories before the repository gets its name |
| `index-pack` for a copied pack or a missing index | Index and reverse index | 2 | The copy before indexing, files before moving them in, then the pack directory |
| `pack-objects`, quick (1 object), full (20), cruft (7) | Three pack files, also `.mtimes` for cruft | 3, 3, 4 | Files and pack directory before old packs go |
| `multi-pack-index write --bitmap`, `commit-graph write --split` | Index and bitmap, graph and chain | 2 and 1 (graph only) | Each file including the chain before moving it in, then its directories |
| `prune-packed`, `reflog expire` | Remove packed loose files, shorten logs | 0 and 0 | Replacement packs are already durable. The record of ref changes is in the database |

**A push.** Git syncs the pack, index and reverse index in quarantine. With Git 2.56.1 we saw it then link them into `objects/pack`, sync `refs/heads/main.lock` and rename it to `main`. Only after that did the server sync the pack directory. Cutting power in that gap on ext4, XFS and Btrfs showed no damage. The old branch and both packs were there and `git fsck` passed. But syncing a file in one directory gives no guarantee that names in another directory will survive.

Now the hook waits for the server to accept all the changes. It links the pack, its reverse index if present and its index, in that order, then syncs `objects/pack` once. The index comes last because it makes the pack visible to Git. A name already there must have the same contents, and we sync the directory even then. If any step fails the hook refuses the push before Git moves a ref. Git does its usual move, finds the names there and handles its own `.keep` file. We saw the directory sync before the ref lock sync with Git 2.43.0, 2.47.3, 2.52.1 and 2.56.1. A deletion or an empty pack directory needs no links. The sync after Git ends stays in place.

Git discards the quarantine when the server's rules refuse a push. As before, if Git later refuses a ref or stops, readers who know an object's id can read it even without a branch. [Maintenance](#maintenance) rebuilds a missing index and can remove unreachable objects after 30 days.

For a change on the page or through the API, Git syncs a new object before it gets its name. For trees we sort the names as bytes, with a final slash for a directory, reject duplicates and check the types of the entries with `cat-file`. A submodule names a commit elsewhere. Deleting the last file writes the empty tree. A fast-forward or a lightweight tag needs only a ref. Wiki edits use the same writer and wiki pushes use the same Git transport. There is no separate writer for reverts.

An object may already be there because an earlier command never finished. Before moving a ref, `sync_loose` opens each distinct loose object without following a link and syncs it, then each directory `objects/xx` once and finally `objects`. If the file is absent, Git must find the object in a pack. Its files were synced before publication and we sync `objects/pack` as well.

This covers the objects an edit writes and those a merge adds to its inputs, even when Git reuses a loose file left by an older version. Untouched trees inherited from the parents are outside this check. An edit can touch up to 4096 directories, counting the root and all parents on both sides of a move, checked before the first write. A merge reports only its top tree, so `rev-list --objects` finds everything newly reachable, down to merged files and through every commit of a rebase. Listing and syncing these objects share a two-minute deadline, checked between files and before returning. A preview stays in a temporary directory. A restore copies the files and syncs the whole directory tree before removing the marker of an unfinished restore.

`git repack -d` deletes old packs right after it named the new ones, without a sync in between. So the server does not use it. It runs the two commands that it consists of, `pack-objects` and `multi-pack-index write`, syncs, and deletes the old packs itself, the index of each first. A power cut leaves the old packs, the new ones, or both.

Each ref costs a sync of its own. On a busy laptop disk a change took 20 to 200 ms for one ref and 0.6 to 6.7 seconds for a hundred.

**Other files.**

- LFS uploads, release files and attachments share the large file store. It syncs the temporary file, renames it and syncs all three directories up to `large-files` before committing the rows.
- Each artifact block and its directory are synced before the row is marked written. Joining blocks syncs the resulting file before renaming it and syncing its directory. A single block is already synced and can be linked. Job logs sync each batch.
- The pre-receive hook, identity and secret key are synced under temporary names, then renamed. Their directories are synced too. The hook is made again at every start. SSH public keys, the sealed signing key and uploaded account and repository pictures are rows in SQLite.
- Each new directory above the database is synced in its parent. The database is created in `tmp` and renamed, then the data directory is synced. SQLite uses WAL with `synchronous=FULL`, and the server checks the sync of the directory containing the WAL.

## Maintenance

One thread of the server (`bs.maintenance`) looks after it, one repository at a time, and [packs beside the repository](BACKGROUND-WORK.md#packing-a-repository), in `<data>/packing/`. Owners [take turns](BACKGROUND-WORK.md#limits-and-turns). It looks once a minute for what is due, and at once when somebody orders something:

| When | What |
|---|---|
| The first push, then after 50 pushes, or a day after the last time if anything was pushed | **Quick:** new objects go into one pack, and small packs become one, so that each pack has at least twice as many objects as the next. Index over all packs with a bitmap, commit graph with changed paths |
| A week after the last full one, if anything was pushed. After a month without a push, if there are kept refs or objects that no ref leads to | **Full:** everything into one pack, and what nobody needs goes |
| After a start | Quick, for repositories without an index over their packs. A backup leaves it out, so that is each one after a restore |
| Every hour, by the task `cleanup` ([BACKGROUND-WORK.md](BACKGROUND-WORK.md)) | Sessions and sign-ins that ended, invitations that were accepted or ended 30 days ago, old wrong passwords, what was kept of accounts deleted 30 days ago, deleted repositories whose 30 days are over |

`blood-source maintenance run [OWNER/NAME] [--full]` puts an order on the list of that thread and waits. Without a server it does the same itself, with the server's lock. If the server ends meanwhile, the command says so, and the work goes on by itself.

- **50 pushes**, because each push adds a pack. Git's own limit is 50 too. In the measurements below, even 300 packs made neither a push nor a clone slower, so packing more often would only cost time.
- **The 30 days.** `refs/blood-source/kept/` holds what deletes and forced pushes replaced. The time is in the name. A full repack first deletes such refs that are older than 30 days, and entries that old in the logs of the refs. Then it leaves out objects that no ref leads to and that are older than 30 days. It is the kept ref that promises the 30 days, not the age of a file, because Git takes the age of an object from its pack. If the clock jumped, [nothing is old](BACKGROUND-WORK.md#what-is-deleted-for-its-age) until 30 days have passed since.
- **What merge requests need** never expires, and neither does the commit of a [run](ACTIONS.md) that is not done. A full repack asks the database for them: the heads of merge requests, also earlier ones, where they parted from the base, what reviews and comments speak of, and what a merge that was begun wants to put on a branch. These count like refs, also without a server. So it does not matter if a crash came between the row in the database and the ref that holds its commits.
- **Old packs go last.** Until then the repository has everything twice, and the server has [checked](BACKGROUND-WORK.md#what-is-checked-before-old-packs-go) that nothing is lost without them. They are deleted with `<data>/repositories/maintenance.lock` held exclusively (flock), and `backup` holds it shared. Nobody waits long for that lock: maintenance skips a repository while a backup has it, and tries again after ten minutes.
- **Clones** that run meanwhile go on. Git keeps the packs open that it reads from, and looks for new ones when an object is not where it was. Tests replace all packs under a slow clone, and run hundreds of clones beside repacks.
- **Pushes** are safe beside a quick one, because the new packs have everything that was in the old. A full one leaves objects out, and a push could refer to one of these at that moment. So its result is brought in only while no push to this repository is under way, with the repository's lock, and after Git confirmed that nothing that a ref or a merge request leads to by then would be missing. If there is no such moment within a minute, the old packs stay until the next time. While the server [lists all objects](BACKGROUND-WORK.md#lanes) to find the large files in use, neither kind is brought in. That can take long, so nothing waits for it, and other repositories are packed meanwhile.
- **What the server does itself** is safe in the same way. Opening, following, updating and merging a merge request, restoring a branch, bringing a fork up to date, edits and annotated tags all bring or make objects first and a ref that leads to them later. From before the first until after the second they hold the repository (`VersionControl.hold`), and a full one deletes only while nobody does. Functions of `bs.vcs` that make objects fail without that, so it cannot be forgotten. Before any ref is made, Git also looks whether everything is there that it will lead to. In a repository with 10,000 commits that took 8 ms with one ref and 14 ms with 10,000, measured with Git alone on 2026-12-28. This is only in memory: if the server ends, no ref was made, and nobody holds anything any more.
- **Space.** Nothing begins if the new packs could fill the disk: 100 MB have to be left for pushes. If `packing` is on another disk, the new packs need space on both.
- **A failure** is in the log once, and in the table `maintenance` until it works again, where `doctor` finds it. The next try comes after an hour, then after two, and so on up to a day.
- **Stopping** the server ends Git, and packing begins again after the next start. New packs that were finished are used then.
- Leftovers of a crash (temporary files, quarantine directories, lock files) go after two days. An old lock would otherwise block its ref for good. After the same two days, maintenance removes an index and the other small files left behind when a pack is gone. Backups skip them. A pack that lost its index gets a new one and is never deleted for that, because it may have objects that are nowhere else.
- Refs stay in files of their own. `git pack-refs` would hold locks that a push needs. Repositories with very many refs may want it one day.

## Activity

`bs.activity` knows how many commits each address made on each day in each repository. The heat map on a profile shows them.

**What counts.** Commits that the default branch leads to, merges too, by the address of the author, on the day of the author's date in the author's own time zone. Upper and lower case do not matter in addresses. A commit without a date that Git can read, or from before 1970 or after 2099, does not count. Neither does one from the very first second of 1970: Git gives the same 0 for a date that it cannot read, and the two are not told apart. Changing that would mean counting every repository anew. A zone of a day or more is taken as UTC.

**Whose they are** is found when somebody asks. An account has its confirmed addresses, and `<name>@noreply.<host>` for its name and its earlier names. So an address that is confirmed today brings its past along. For an organisation, everybody's commits in its repositories count.

**Who sees what.** Every query has the condition `bs.access.visible_repositories`, so each viewer gets their own numbers. Nothing says that there is more. A test compares the numbers with `decide` for strangers, people, agents, limited tokens and administrators. A token needs `read:user` and `read:repository`, and without them the answer is 403.

**The period.** The last 53 weeks end today in UTC, or tomorrow if a commit has that date already, because it was made in the east. Then they begin a day later too, so they are always 371 days. Commits with a later date do not show until their day comes.

**The tables** (migration 4):

| Table | |
|---|---|
| `commit_addresses` | Addresses in lower case. Empty ones and those of more than 320 bytes share one row |
| `commit_tallies` | One count of a repository, and the commit up to which it goes |
| `commit_counts` | Address, day, tally, number of commits. The key begins with address and day, for people; an index begins with the tally, for organisations |
| `commit_count_work` | Repositories that somebody wants counted anew, and those that could not be counted |

None of them refers to an account. All of it is derived from the repositories.

**How it counts.** One thread sleeps until an event is committed.

- **A push that moves the default branch forward** adds its commits. The counts, the commit up to which they go, and the position in `event_consumers` change in one transaction. Git has ended by then.
- **Everything else** is found by comparison: is the commit of the tally the one of the default branch? If not, and it is not an ancestor either, the repository is counted anew. That covers forced pushes, another default branch, a restored repository, one that was never counted, and a database from before migration 4. The comparison runs at the start, once a minute, and when an event says that it is needed.
- **A whole count** goes into a new tally, in transactions of at most 1,000 rows. The last one puts it in the place of the old, which is shown until then and cleared away later. Pushes to other repositories are counted meanwhile. After a crash the unfinished tally is cleared away, and the count begins again.
- **A deleted repository** keeps its counts and does not show, because nobody may see it. Purging it ends them.
- **A failure** is in the log and in `commit_count_work`, and `doctor` names it. It is tried again after a minute, then after two, and so on up to a day. Other repositories are not kept waiting.
- **Stopping** ends Git with `Engine.halt()`.

`blood-source activity rebuild [OWNER/NAME]` counts anew, one repository or all. The running server does it; without one, the command does it itself with the server's lock. The wish is a row, so a restart does not forget it. The exit code is 3 if a repository could not be counted.

**Tests.** `tests/crash/run.py` stops the server at the prepared and committed stages of a ref update and checks the acknowledged history after restart.

### The answers

`GET /api/blood-source/v1/accounts/{username}/activity`, with `?year=2026` or without:

```json
{"account": "ada", "from": "2025-12-22", "to": "2026-12-27", "year": null,
 "days": [{"date": "2026-03-01", "commits": 3}], "total": 3,
 "longest_streak": {"days": 1, "from": "2026-03-01", "to": "2026-03-01"},
 "years": [2026, 2024]}
```

`days` has only days with commits, the oldest first. `longest_streak` is `null` without commits, and the latest of several. `years` does not depend on the period.

With `?day=2026-03-01`:

```json
{"account": "ada", "day": "2026-03-01", "total": 3, "more": false,
 "repositories": [{"owner": "ada", "name": "site", "full_name": "ada/site", "private": false, "commits": 3}]}
```

At most 100 repositories, those with the most commits first. `more` is true if there are others. A year outside 1970 to 2099, a day that does not exist, or both at once are answered with 422.

`GET /api/v1/users/{username}/heatmap` has `[{"timestamp": 1772366400, "contributions": 3}]` for the last 53 weeks, one entry for each day, at noon in UTC.

## Backup

Two parts, in this order: the database, then every repository that the copy of the database names, deleted ones included. [BACKUP.md](BACKUP.md) explains how to use it.

- **Nobody waits.** `maintenance.lock` is held shared from before the database is copied until the last repository is. So nothing that the copy names can go. Pushes only add files.
- **Refs first, then objects.** All refs go into one `packed-refs`, also those under `refs/blood-source/`. What they lead to is there at that moment, and stays. Git reads refs one after the other, so one reading can mix two moments. Two readings that are the same show one. If pushes never pause, the last reading counts after two seconds, and whatever only the one before had is kept under `refs/blood-source/kept/`.
- **What is copied:** packs with index, reverse index and times, and objects in files of their own. Bitmaps, the index over all packs, commit graphs and the logs of refs are left out.
- **Links.** A pack that the newest backup of this installation in the same directory has becomes a hard link to it. Name and size have to be the same, and the hash that Git writes at the end. Then the older copy is read as a whole and compared with the hash in its manifest. The pack of the server is not read then: the older copy is what the new backup has. If the older copy is damaged, or if the repository was damaged in that backup, the pack is copied.
- **Check.** A repository counts as changed if anything in it was copied, or if anything that the older backup had is gone. Then `git fsck --connectivity-only` looks whether all is there (2.3 s for git/git and 12 s for rust-lang/rust), and `git fsck --no-full` reads the objects that have a file of their own. Of each pack that is copied, the hash at its end is compared with its content. So what `--keep` relies on is known to be whole.
- **What pushes replaced.** Git finds nothing wrong if a disk loses one of the server's own refs together with its objects. So the backup asks the database for the forced pushes and deletes of the last 30 days, and looks whether some ref still leads to what each of them replaced.
- **Malformed objects**, which Git would not make that way, are no damage: they are what somebody pushed long ago. `backup verify` passes over them if Git finds nothing else.
- **A damaged repository** does not keep the others out. The manifest names it in `damaged`, the exit code is 3, and `--keep` deletes nothing.
- `backup verify` hashes every byte, runs a full `git fsck`, and compares refs with the list and with the database. Newer refs in Git are fine. A target in the database that no ref leads to is not.
- The format is 2. Format 1, from before there were repositories, can still be verified and restored.

After a restore the refs can be newer than the database. The comparison at the start brings the database up to date.

## Measurements

On 2026-12-27, with the release build for x86-64, Git 2.56.1, Linux 7.3 and Btrfs, on an Intel i9-14900KF with 32 GB of memory and an SSD, while other programs were running. Each number is from one run. They say how things compare on that machine, and not what another one will do.

All branches and tags of two public repositories were pushed at once into a new one, then 300 small commits, one push each. A clone is `git clone --bare` from the same machine through `upload-pack`, without HTTP or SSH. Memory is the largest process, with the parts of packs that it has mapped.

| | git/git | rust-lang/rust |
|---|---|---|
| Objects, refs | 427,041 and 1,031 | 3,662,811 and 179 |
| First push, with `receive.fsckObjects` | 18 s, 530 MiB | 58 s, 2.0 GiB |
| On disk after it | 329 MiB | 1,174 MiB |
| Clone | 7.3 s | 36 s |
| Quick maintenance after it | 5.6 s, 610 MiB | 34 s, 2.7 GiB |
| On disk with bitmap and commit graph | 351 MiB | 1,334 MiB |
| Clone | 5.8 s | 25 s |
| One push, with 1 to 300 packs beside the large one | 0.08 to 0.11 s | 0.08 to 0.16 s |
| Clone with 301 packs | 5.4 s | 25 s |
| Quick maintenance of 300 pushes | 1.6 s, 550 MiB | 12 s, 2.5 GiB |
| Full maintenance | 4.6 s, 550 MiB | 34 s, 2.5 GiB |
| Clone after it | 5.6 s | 25 s |
| First backup | 2.4 s, 330 MiB | 13 s, 1,175 MiB |
| Second one, nothing changed | 0.3 s, 0 MiB more for packs | 0.7 s, 0 MiB more for packs |
| After one more small push | 2.2 s, 0.4 MB more | 13 s, 0.2 MB more |
| `backup verify` | 20 s, 520 MiB | 87 s, 1.6 GiB |
| `restore` | 2.7 s | 13 s |

**Activity**, on the same machine and day:

| | |
|---|---|
| Counting rust-lang/rust, 353,010 commits by 9,152 addresses | 3.5 s. The server's memory stayed at 18 MiB, Git took 305 MiB with mapped packs |
| Counting 300,000 generated commits | 3.3 s. The server went from 19 to 32 MiB, Git took 95 MiB |
| Small pushes to another repository, alone and during that count | median 0.17 s and 0.19 s |
| One more commit in that repository | counted 0.02 s after the push, in one try. At most about 0.3 s later is expected, as the thread looks every 0.25 s |
| Stopping the server during a count | 0.1 s |
| First start with 5,000 repositories of two commits that nobody had counted | about 20 repositories a second, while other programs used the disk |
| Answer for a person, over HTTP, with 8.2 million commits in 4.0 million rows and 3,000 repositories | median 0.8 to 1.3 ms for a year, 0.3 ms for a day. The first ones took up to 45 ms |
| The same for an organisation with 1,000 of these repositories | median 41 to 74 ms for a year, 2 ms for a day |

- What makes clones faster is the bitmap, which the first maintenance writes. The number of packs did not matter up to 300.
- After any change, a backup takes as long as Git needs to check that everything is there.
- Maintenance of a repository as large as rust-lang/rust needs some gigabytes of memory for half a minute. On a machine with less memory this was not tried.
- When the server stopped during a full maintenance, it was gone after 0.1 and 0.3 s.

## Names

`bs.names` checks account and repository names. Account names and organisation names share one space. 1 to 39 characters, ASCII letters, digits, `-`, `_`, `.`; starting and ending with a letter or digit; no two of `-`, `_` and `.` in a row. Repository names: 1 to 100 of the same characters, not `.` or `..`, not ending in `.git`, `.atom`, `.rss`, `.wiki` or `.lock`. Upper and lower case are kept and do not count when comparing. Reserved account names: every first part of an address that the server or the web interface uses.

### Names are not secret

Accounts and organisations share one space of names, and a name that is taken has to be refused. So whoever wants a name learns that it is taken, also by a private organisation. What is private is everything else about it: its page, its members and its repositories are 404.

To keep people from trying a whole dictionary, a person can hear "taken" 60 times in a minute, together with their agents. After that, creating and renaming answer 429 with `asked-too-often` until the minute is over. The one who runs the server is not counted.

## Historical names

[`import apply`](IMPORT.md) keeps old identities by source and number in
`import_accounts`. An unjoined identity has no row in `accounts`. Triggers
check `import_names` on creation, rename, transfer and restoration. Only
the operator socket accepts `import resolve`. Releasing a reservation
cannot make a later registration the author of an old record.
