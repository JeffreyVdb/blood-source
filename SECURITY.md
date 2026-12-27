# Security

## State of the project

Blood Source is pre-alpha. There is no release yet: [docs/RELEASING.md](docs/RELEASING.md) says what has to happen first, and how releases will be signed. Do not trust it with data or secrets that you cannot afford to lose.

It is written in Blood, which is itself early pre-alpha. Blood's cryptography and TLS have not been audited, and Blood's own documentation says not to use them in production. Put a proxy that does TLS, such as Caddy, in front of Blood Source.

## Report a problem

Please report it privately: [open a security advisory](https://github.com/JeffreyVdb/blood-source/security/advisories/new) on GitHub. Only the maintainers can read it. Do not open an issue, a pull request or a discussion about it.

If GitHub does not let you open an advisory, open an issue that only asks for a private way to reach us. Put no details in it.

Tell us, as far as you know:

- what an attacker can do, and what they need for it
- how to repeat it, with the commit you used
- whether others know about it

We make no promise about how fast we answer or fix.

## What counts

In scope is the code in this repository, on the `main` branch: the server, its web interface, its command line, and the scripts and workflows that build and install it. Examples:

- reading or changing something without the right to
- running commands or code on the server
- losing or silently damaging data that the server had acknowledged
- running scripts in another user's browser (XSS)
- secrets that end up in logs, pages or error messages
- making the server stop with a request from outside

Problems in Blood, SQLite, Git or OpenSSH belong to those projects. Report them here as well if Blood Source makes them reachable or worse.

Not in scope: what somebody with root, or with write access to the data directory, can do on the server, and copies of Blood Source that you do not run yourself. Test only on your own server.
