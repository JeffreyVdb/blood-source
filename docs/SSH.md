# Git over SSH

How to set up `git clone git@git.example.com:ada/engine.git` on Oracle Linux 9, AlmaLinux 9 and others of that family. Other distributions differ in the names of files, not in how it works.

The OpenSSH server of the machine does all of SSH: ports, encryption, host keys, who may log in at all. Blood Source answers two questions for it, through a socket:

- **Whose key is this?** For the user `git`, sshd runs `blood-source ssh keys` with the key that a client offers. It answers with a line for sshd if the key belongs to somebody, or with nothing.
- **What may they do?** That line makes sshd run `blood-source ssh session` and nothing else, whatever the client asked for. It passes bytes between the client and the server. The server decides and runs Git.

So the user `git` needs no rights on the data, and its files hold no keys. `tests/ssh/run.py` tests the users, the settings and the snippet below with the sshd of AlmaLinux 9. The systemd unit was tested by hand, see [SELinux](#selinux).

**Not finished:** the server has the sockets, but accounts, keys and repositories are still being built. Until then it knows no key, so nobody gets in.

## Set it up

As root. You need the packages `git-core` and `openssh-server`, and the program at `/usr/bin/blood-source`. sshd refuses to run a program that somebody other than root owns or can change, or that lies in such a directory.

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

`/etc/systemd/system/blood-source.service`:

```ini
[Unit]
Description=Blood Source
Wants=network-online.target
After=network-online.target

[Service]
User=blood-source
Group=blood-source
ExecStart=/usr/bin/blood-source serve
Restart=on-failure
# A mistake in the settings does not go away by trying again.
RestartPreventExitStatus=2

# /var/lib/blood-source, for this user only.
StateDirectory=blood-source
StateDirectoryMode=0700
# /run/blood-source, where sshd finds the socket. The server checks who connects.
RuntimeDirectory=blood-source
RuntimeDirectoryMode=0755

# Only the server is told to stop, not the Git it runs, so that pushes can finish. This has to be longer
# than http.drain_seconds.
KillMode=mixed
TimeoutStopSec=60

NoNewPrivileges=yes
# The server can write to its data directory and nowhere else. If "data" is another one than
# /var/lib/blood-source, name it here: ReadWritePaths=/srv/blood-source
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
PrivateDevices=yes
ProtectControlGroups=yes
ProtectKernelModules=yes
ProtectKernelTunables=yes
RestrictSUIDSGID=yes

[Install]
WantedBy=multi-user.target
```

`/etc/ssh/sshd_config.d/40-blood-source.conf`:

```
# Git over SSH for Blood Source. Changes nothing for anybody but the user git.
Match User git
    AuthorizedKeysCommand /usr/bin/blood-source ssh keys --socket /run/blood-source/ssh.sock %u %t %k
    AuthorizedKeysCommandUser git
    AuthorizedKeysFile none
    AuthenticationMethods publickey
    PubkeyAuthentication yes
    PasswordAuthentication no
    KbdInteractiveAuthentication no
    GSSAPIAuthentication no
    HostbasedAuthentication no
    PermitTTY no
    PermitTunnel no
    PermitUserRC no
    DisableForwarding yes
    # Before OpenSSH 10.0, DisableForwarding forgot agents and X11.
    AllowAgentForwarding no
    AllowTcpForwarding no
    AllowStreamLocalForwarding no
    X11Forwarding no
    AcceptEnv GIT_PROTOCOL
    # Notices within two minutes that a client has gone without a word.
    ClientAliveInterval 30
    ClientAliveCountMax 4
Match all
```

Then check it and start. If `getenforce` says `Enforcing`, load the [policy](#selinux) first.

```sh
chmod 0644 /etc/ssh/sshd_config.d/40-blood-source.conf
sshd -t
systemctl daemon-reload
systemctl enable --now blood-source
systemctl reload sshd
```

Keep your own session open until you have logged in with a second one, as after every change to sshd.

## About that snippet

- Everything in it belongs to `Match User git`. `Match all` at the end closes the block, so that nothing that follows, in this file or another, falls into it by accident.
- Directives outside a `Match` block count from the first place that has them, also in included files. That is why there is none here.
- `AcceptEnv` in the block replaces one that the system may have, so not even `LANG` gets through for `git`. `GIT_PROTOCOL` makes fetching faster, and Blood Source checks its value.
- There is no `ForceCommand`. It looks like a second lock, but it takes the place of the command in the line that `ssh keys` printed, and with it the number of the key would be lost. The line starts with `restrict`, which is a second lock for everything else.
- If you use `AllowUsers` or `AllowGroups`, add `git`.
- With another user than `git`, change it here and in `ssh.user`. The server gives out keys for that one user only.
- `ssh.port` is what people are shown, for when sshd listens on another port. It does not change sshd.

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
| `Unsafe AuthorizedKeysCommand` in the same log | The program or a directory above it belongs to somebody else than root, or others can write to it |
| `This user may not use this socket` from the command by hand | `ssh.user` is another user than `AuthorizedKeysCommandUser` |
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

The server itself runs as `unconfined_service_t`, like every service without a policy of its own: SELinux does not limit what it does. The unit above does that.

**What was tested:** AlmaLinux 9.9 on x86-64 with SELinux enforcing, in a virtual machine, on 2026-12-27, by hand: this setup, with a test program in place of the server's accounts and repositories. Without the policy every login fails; with it a known key logs in, clones and pushes, an unknown key does not, nothing is denied, and it still works after a reboot. Oracle Linux 9 itself and arm64 were not tested. The automatic test runs in a container, where SELinux takes no part.
