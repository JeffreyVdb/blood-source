# Signing in

For whoever runs a Blood Source server. There is no open registration: an account comes from the command line or from an invitation. People sign in with a password, through an OpenID Connect provider such as Pocket ID, or both.

> The sign-in through a provider was tested against a provider made for tests (`tests/oidc/provider.py`), with a real browser as well. **It was not tested with Pocket ID itself, nor with any other real provider.** What this page says about Pocket ID follows from the standard and from what Blood Source asks for. If something differs, please open an issue.

## The first administrator

A new server has no accounts. Create the first one on the machine it runs on, as the user of the server:

```sh
blood-source admin person create ada --admin --password-stdin
```

It reads the password from standard input, so that it is in no list of processes. A password has at least 12 characters.

If you want to use the provider only, make an invitation instead, and open its link:

```sh
blood-source admin invite --admin
```

## Before you start

Set `public_url` to the address that people type, such as `https://git.example.com`. The provider sends people back there, and the cookies depend on it: with `https` they are bound to this host and never sent without encryption. Without `https`, anybody on the way can read passwords and sessions, so use that on your own machine only.

If a proxy stands in front of the server, it has to be one of `http.trusted_proxies` and send `X-Forwarded-For`. Otherwise all people seem to come from one address, and share one count of wrong passwords.

## A provider: Pocket ID as the example

At the provider, create a client for Blood Source:

| What | Value |
|---|---|
| Kind of client | Confidential, which means with a client secret. In Pocket ID: "Public client" stays off |
| Redirect address (callback URL) | `<public_url>/user/oauth2/oidc/callback`, for example `https://git.example.com/user/oauth2/oidc/callback` |
| Flow | Authorization code |
| Scopes | `openid`, `profile`, `email` |
| PKCE | On, with S256. Blood Source always sends it |
| Signature of ID tokens | RS256, PS256, ES256 or EdDSA |

The redirect address has to match letter by letter. The part `oidc` is fixed. It is not the name of your provider.

Then give Blood Source what the provider shows you, in its [configuration file](CONFIGURATION.md), and restart it:

```toml
public_url = "https://git.example.com"

[oidc]
issuer = "https://id.example.com"
client_id = "..."
client_secret_file = "/etc/blood-source/oidc-secret"
name = "Pocket ID"
```

- `issuer` is the address of the provider exactly as it calls itself. You find it as `issuer` in `<address>/.well-known/openid-configuration`. It needs `https`.
- `name` is what the button on the sign-in page says.
- `ca_file` names a file with certificate authorities, if the certificate of your provider comes from your own.

Who may use this client is up to the provider. Somebody whom it lets in still gets no account here without an invitation.

## Invitations

`blood-source admin invite` prints a link such as `https://git.example.com/invite#...`, or only the code if `public_url` is not set. Send it to one person. Whoever has the link can use it, once.

- It is valid for 7 days, or what `--days` says, at most 30.
- `--admin` makes the new account an administrator.
- `--email ada@example.com` limits it to that address. Then it can only be accepted through the provider, which has to confirm the address, not with a password.
- The code stands behind the `#`. Browsers do not send that part, so it is in no log of a server or proxy.
- An invitation ends if the person who made it is no longer an administrator.

Accepted through the provider, the account gets a name close to the one at the provider. Accepted with a password, people choose it.

**An account is never found by its email address.** If somebody signs in through the provider for the first time without an invitation, they are refused, also when an account with the same address exists. Whoever has an account connects the provider to it, as follows.

## Connect the provider to an account that exists

Under Settings, *Signing in*, a person starts it, signs in at the provider, and comes back to the same page.

- It asks for the password once more. An account without a password needs a session that is at most 10 minutes old: sign out and in again if it says so.
- It has to end in the session that began it, within 10 minutes, and works once. Signing out in between ends it.
- An identity belongs to one account. If another one has it, nothing changes.
- The address that the provider confirms is added to the account as confirmed, unless somebody else has it confirmed.
- Disconnecting asks for the same proof, and ends all other sessions of the account. It is refused for the only way in: set a password first.

If the provider lets people in without asking them, "sign in again" proves less: whoever sits at an open browser can do it too. Set a password, or let the provider ask every time.

## When the provider is down

- Whoever is signed in stays signed in. The provider is asked only while somebody signs in.
- Whoever has a password signs in with that.
- Everybody else waits. The sign-in page says that the provider does not respond, and the log of the server says why, with the target `oidc`.

So let at least one administrator have a password. This sets one:

```sh
blood-source admin person set-password ada --password-stdin
```

## Getting back in

The command line works without any sign-in, for the user of the server and for root, whether the server runs or not.

| What happened | What helps |
|---|---|
| Password forgotten | `blood-source admin person set-password NAME --password-stdin` |
| The only administrator is disabled | `blood-source admin person enable NAME` |
| Nobody is an administrator you can reach | `blood-source admin person set-admin NAME` |
| The provider was replaced, and the new one gives people new identities | They sign in with a password. Set one for each as above |
| An account was deleted by mistake | `blood-source admin restore NAME`, see below |

Setting a password ends all sessions of the account.

After 10 wrong passwords for one name, or 30 from one address, the next attempt has to wait, from 1 second up to 60. That goes away by itself after 15 minutes without a wrong one.

### Bring a deleted account back

This works for 30 days. After that, everything but the name and the profile is gone for good.

```sh
blood-source admin deleted
blood-source admin restore ada
```

`admin deleted` lists the accounts, and until when each one can come back. A restored account has its password, sign-in with the provider, addresses, tokens, SSH keys and memberships again, and the agents that were deleted with it. If it was deleted because somebody got hold of its password or tokens, change those right away: they work again too.

- **Somebody else has the name now:** `blood-source admin restore ada --as lovelace` brings it back under another one.
- **Several deleted accounts had the name:** add `--number N`. `admin deleted` shows the numbers.
- **Somebody else has a key, address or identity now:** it stays with them, and the answer says so.
- **An agent** that was deleted with its person comes back with them. One that was deleted by itself has to be brought back by itself, while its person is not deleted.
- **An organisation** needs an active owner. Bring one back, or enable one, first.

## What the sign-in page says

| Message | What to look at |
|---|---|
| There is no account for you here yet | They need an invitation |
| The invitation is for another email address | The provider has another address for the person, or does not call it verified |
| The sign-in took longer than 10 minutes, was used already, or began in another browser | They sign in again. If it happens every time, they do not open the server at `public_url`, or the browser refuses cookies |
| This identity belongs to another account here | The person has two accounts. They disconnect it in the other one first |
| The provider is not responding | The log of the server, target `oidc` |
| The sign-in with the provider is not set up correctly | The same. Most often the client id, the secret, the issuer or the redirect address |
| The answer of the provider could not be verified | The same, and the clocks of both machines |

## Sessions

A session ends 30 days after its last use (the server notes a use at most every 5 minutes, so it can be that much earlier), and 90 days after it began in any case. Signing out ends it at once. Changing a password ends all others of the account, and disabling an account ends all of them.

## For programs

These addresses belong to the web interface, under `/api/blood-source/v1/`. Programs use [tokens](AGENT-ACCESS.md) instead. A request that signs in, signs out or accepts an invitation has to come from a page of this server.

| Request | Answer |
|---|---|
| `GET sign-in` | The ways to sign in: `provider` (`name`, `address`) or `null`, and `password` |
| `POST sign-in` with `invitation`, `return_to` | `address`: where to send the browser |
| `GET session` | `name`, `full_name`, `is_admin`, or 401 |
| `POST session` with `name`, `password`, `return_to` | `name`, `return_to`, and the cookie |
| `DELETE session` | 204 |
| `POST invitation` with `code` | `email` or `null`, `is_admin`, `expires_at` |
| `POST invitation/accept` with `code`, `name`, `password`, and optionally `full_name`, `email` | 201, `name`, `return_to`, and the cookie |
| `PUT password` with `current`, `password` | 204. Without a password so far, `current` is left out, and the session has to be at most 10 minutes old |
| `POST identities` with `password` | `address`: where to send the browser to connect the provider |
| `DELETE identities` with `issuer`, `subject`, `password` | 204 |
