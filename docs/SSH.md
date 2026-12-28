# Git over SSH

How to set up `git clone git@git.example.com:ada/engine.git` on Oracle Linux 9, AlmaLinux 9 and others of that family. Other distributions differ in the names of files, not in how it works.

The OpenSSH server of the machine does all of SSH: ports, encryption, host keys, who may log in at all. Blood Source answers two questions for it, through a socket:

- **Whose key is this?** For the user `git`, sshd runs `blood-source ssh keys` with the key that a client offers. It answers with a line for sshd if the key belongs to somebody, or with nothing.
- **What may they do?** That line makes sshd run `blood-source ssh session` and nothing else, whatever the client asked for. It passes bytes between the client and the server. The server decides and runs Git.

So the user `git` needs no rights on the data, and its files hold no keys. `tests/ssh/run.py` tests the users, the settings and the snippet below with the sshd of AlmaLinux 9.

## Set it up

**With the script:** `sudo bash install.sh --ssh` does everything on this page, also when Blood Source is installed already. `tests/install/run.py` tests that on Debian 13, Ubuntu 24.04 and AlmaLinux 9. See [INSTALL.md](INSTALL.md#with-the-script). In a container it is [a line in `.env`](INSTALL.md#git-over-ssh-from-the-container).

**By hand:** as root. You need the packages `git-core` and `openssh-server`, and the program at `/usr/bin/blood-source`. sshd refuses to run a program that somebody other than root owns or can change, or that lies in such a directory.

```sh
useradd --system --user-group --home-dir /var/lib/blood-source --no-create-home --shell /sbin/nologin blood-source
useradd --system --user-group --home-dir / --no-create-home --shell /bin/sh git
```

The two are different users on purpose: the first owns all data, and the second is who strangers log in as. `git` needs a real shell, because sshd runs the command through it. Nobody gets to use it for anything else. `useradd` leaves both without a password.

`/etc/blood-source/config.toml`:

```toml
public_url = "https://git.example.com"

[ssh]
socket = "/run/blood-source/ssh.sock"
```

The service: [contrib/systemd/blood-source.service](../contrib/systemd/blood-source.service), as `/usr/lib/systemd/system/blood-source.service`. It makes `/run/blood-source`, where sshd finds the socket. [INSTALL.md](INSTALL.md#the-service) explains it.

The settings of sshd: [contrib/sshd/40-blood-source.conf](../contrib/sshd/40-blood-source.conf), as `/etc/ssh/sshd_config.d/40-blood-source.conf`. [What is in it](#about-that-snippet) is below. `/etc/ssh/sshd_config` has to include that directory, which it does on these systems.

Then check it and start. If `getenforce` says `Enforcing`, load the [policy](#selinux) first.

```sh
install -m 644 contrib/systemd/blood-source.service contrib/systemd/blood-source-worker.service /usr/lib/systemd/system/
install -m 644 contrib/sshd/40-blood-source.conf /etc/ssh/sshd_config.d/
sshd -t
systemctl daemon-reload
systemctl enable --now blood-source blood-source-worker
systemctl reload sshd
```

On Debian and Ubuntu the service of sshd is called `ssh`.

Keep your own session open until you have logged in with a second one, as after every change to sshd.

## About that snippet

- Everything in it belongs to `Match User git`. `Match all` at the end closes the block, so that nothing that follows, in this file or another, falls into it by accident.
- Of a setting outside `Match` blocks, sshd uses the first one it reads, also from included files. So this file sets nothing outside its block.
- `AcceptEnv` in the block replaces one that the system may have, so not even `LANG` gets through for `git`. `GIT_PROTOCOL` makes fetching faster, and Blood Source checks its value.
- There is no `ForceCommand`. It looks like a second lock, but it takes the place of the command in the line that `ssh keys` printed, and with it the number of the key would be lost. The line starts with `restrict`, which is a second lock for everything else.
- If you use `AllowUsers` or `AllowGroups`, add `git`.
- With another user than `git`, change it here and in `ssh.user`. The server gives out keys for that one user only.
- `ssh.port` is what people are shown, for when sshd listens on another port. It does not change sshd.

## Deploy keys

A deploy key is an SSH key of a repository, for a machine that fetches or pushes: *Settings → Deploy keys*, or `POST /api/v1/repos/{owner}/{repo}/keys`. sshd needs nothing more for it. The line that `ssh keys` prints has a number from 1,000,000,000,000 on.

- **It opens the repositories that have it, and nothing else.** For everything else it hears what a key hears about a repository that does not exist, also for a public one, which anybody can read over HTTP without a key.
- **It is nobody's.** The record of a push has the key and no person, webhooks say "Ghost", and `closes #7` in a commit closes nothing. It cannot use the API, merge or approve.
- **The same key can open several repositories**, each with a row, a title and rights of its own. A key of an account cannot be a deploy key, and the other way round, because sshd has to know which of the two it is.
- **It may write only if somebody ticked that.** Rules for branches and tags count for it: [Protected branches](ISSUES-AND-MERGE-REQUESTS.md#protected-branches).
- **Somebody answers for it:** whoever added it, or switched it on last. If they may no longer administer the repository, are disabled or deleted, or the repository goes to an owner where they may not, the key is switched off, and the page says why. An administrator can switch it on again and answers for it from then on. It does not come on by itself.
- **Switching it off or deleting it ends the runs of [Actions](ACTIONS.md#the-token-of-a-job) that its pushes started**, unless somebody ran them again or approved them. Switching it on again does not bring them back.
- **An archived repository can only be read with it.** It can be switched off and deleted there too, so that a key that somebody lost can always be closed, but neither added nor switched on. While a repository is deleted it opens nothing, and it works again when the repository is back. A fork begins without keys.
- Its sessions and its uploads of large files count for whoever answers for it. Git LFS works with it as with any key, but it cannot lock files.

A key for a machine, and how Git uses it:

```sh
ssh-keygen -t ed25519 -N "" -f ~/.ssh/deploy-engine
GIT_SSH_COMMAND="ssh -i ~/.ssh/deploy-engine -o IdentitiesOnly=yes" git clone git@git.example.com:ada/engine.git
```

## Test it

Ask as sshd does. An unknown key gives nothing and exit code 0, a known one gives one line:

```sh
sudo -u git /usr/bin/blood-source ssh keys --socket /run/blood-source/ssh.sock git ssh-ed25519 AAAA...
```

See what sshd makes of the snippet, for `git` and for you. For you nothing may have changed:

```sh
sshd -T -C user=git,host=localhost,addr=127.0.0.1
sshd -T -C user=ada,host=localhost,addr=127.0.0.1
```

From another machine, with a key that belongs to an account:

```sh
ssh -T git@git.example.com
```

It greets you and ends. `ssh git@git.example.com ls` says that only Git works here.

## When it does not work

`Permission denied (publickey)` is all that a client sees, because sshd tells strangers nothing more. The reasons are here:

| What you see | What it is |
|---|---|
| `journalctl -u sshd` says `AuthorizedKeysCommand ... failed, status 1` | The server does not run, or refuses. sshd drops the message, so run the command above by hand to see it |
| `Unsafe AuthorizedKeysCommand` in the same log | The program or a directory above it does not belong to root, or others can write to it |
| `This user may not use this socket` from the command by hand | `ssh.user` and `AuthorizedKeysCommandUser` are not the same user. The log of the server says `refused a user` with its number, once a minute at most |
| `drop connection ... penalty: failed authentication` in the same log | sshd shuts out an address for a while after failed logins (`PerSourcePenalties`). Many people behind one address can get this together, also when Blood Source was down and is back. It ends by itself |
| The command by hand is fine, and `sshd` still fails | [SELinux](#selinux): `ausearch -m avc -ts recent` |
| Nothing at all in the log of sshd about a command | The snippet is not read. `sshd -T -C user=git,host=localhost,addr=127.0.0.1` shows it |

When the server ends while somebody uses Git, they see `The connection to Blood Source ended early`. On a stop, running sessions first get `http.drain_seconds` to finish.

## SELinux

On Oracle Linux and its relatives SELinux is on. sshd runs `ssh keys` in its own domain, `sshd_t`, and that may neither write to a socket below `/run` nor connect to a service. So without a policy nobody gets in. These are the two denials:

```
avc: denied { write } comm="blood-source" name="ssh.sock" scontext=...:sshd_t:... tcontext=...:var_run_t:... tclass=sock_file
avc: denied { connectto } comm="blood-source" path="/run/blood-source/ssh.sock" scontext=...:sshd_t:... tcontext=...:unconfined_service_t:... tclass=unix_stream_socket
```

[contrib/selinux/blood-source.cil](../contrib/selinux/blood-source.cil) allows just that. It gives `/run/blood-source` a type of its own, so that sshd can write to this socket and not to those of other services. Copy it to the machine and load it, which needs no other tools, then restart the server so that its directory gets the type:

```
semodule -i blood-source.cil
systemctl restart blood-source
ls -dZ /run/blood-source
```

The last command shows `blood_source_run_t`. The policy stays after a reboot. `semodule -r blood-source` removes it. If the socket is in another directory, change the path in the file.

The server itself runs as `unconfined_service_t`, like every service without a policy of its own: SELinux does not limit what it does. The unit does that.

**What was tested:** AlmaLinux 9.9 on x86-64 with SELinux enforcing, in a virtual machine, on 2026-12-27, by hand: this setup, with a test program in place of the server's accounts and repositories. Without the policy every login fails; with it a known key logs in, clones and pushes, an unknown key does not, nothing is denied, and it still works after a reboot. The service takes more away from the server since then, and that, as well as `install.sh --ssh`, was not tried with SELinux enforcing. Oracle Linux 9 itself and arm64 were not tested either. The automatic tests run in containers, where SELinux takes no part.
