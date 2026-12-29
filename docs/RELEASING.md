# Releases

Nothing has been released yet. This is what a release consists of, how it is made, and what the owner of the repository has to do before the first one.

## Before the first release

1. **Wait for the security review.** AI models other than the authors have searched the code up to `ca5deed355bf`, and every finding they rated medium or higher is fixed. What was added since needs the same before a release. No human specialist has looked.
2. **Turn on private vulnerability reporting** in the settings of the repository, because [SECURITY.md](../SECURITY.md) sends people there.
3. **Make the signing key**, on a machine you trust, with a password:

   ```sh
   ssh-keygen -t ed25519 -C "Blood Source releases" -f blood-source-release
   ```

   Keep the private file and its password in a safe place that is not GitHub, twice. Whoever has it can make programs that every server installs. If it is lost, the script on every server has to be replaced by hand.
4. **Put the public half into `install.sh`**, as `RELEASE_KEY="ssh-ed25519 AAAA…"`, through a normal pull request. `scripts/build` also compiles `RELEASE_KEY` from `install.sh` into the binary, so `blood-source update` trusts the same key automatically. Publish it in a second place as well, so that people can compare.
5. **Make an environment called `release`** in the settings of the repository. Allow only tags `v*`, and require your own approval. Its one secret is `RELEASE_SIGNING_KEY`: a copy of the private key without a password (`ssh-keygen -p`), because a workflow cannot type one.

   Safer, and more work: skip this step and the last one. A tag then starts a test run. Download the files `release-…` of that run, sign them on your own machine with `scripts/sign-release`, and make the release by hand.
6. **Protect tags** `v*` with a rule, so that only you can make them.
7. **Set the variable** `RELEASES` of the repository to `on`.

Do not make the environment or the variable before the review. Without them, a tag only starts a test run.

## Make one

1. Raise `version` in `server/package.blood`, and merge that. A version with a dash, such as `1.0.0-rc.1`, counts as older than `1.0.0`.
2. `git tag v1.2.3 && git push origin v1.2.3`. The workflow stops if the tag and the version differ.
3. Approve the job "Sign".
4. The workflow leaves a **draft** that nobody else sees. Try its files with `install.sh --from`, write what changed, and publish it. From that moment `install.sh` finds it.

A release that was published is never changed. If something is wrong with it, make the next one.

## What is in it

| File | |
|---|---|
| `blood-source-VERSION-linux-x64.tar.gz`, `…-linux-arm64.tar.gz` | The program with its service, example configuration, settings for sshd and SELinux, `install.sh`, `LICENSE` and `THIRD-PARTY-NOTICES.md` |
| `blood-source-VERSION-linux-x64-container.tar.gz`, `…-arm64-…` | The container image as an OCI archive, for `podman load` or `docker load` |
| `blood-source-VERSION.spdx.json` | What is compiled into the program, as SPDX. The parts of the system that it uses, such as Git and OpenSSL, are not in it, nor are the packages of the container |
| `install.sh` | The script as it was at that version |
| `SHA256SUMS`, `SHA256SUMS.sig` | The hashes of all of these, and the signature over them |

Check the signature by hand:

```sh
echo 'release@blood-source namespaces="blood-source-release" ssh-ed25519 AAAA…' > signers
ssh-keygen -Y verify -f signers -I release@blood-source -n blood-source-release -s SHA256SUMS.sig < SHA256SUMS
sha256sum --check --ignore-missing SHA256SUMS
```

## How it is built

`.github/workflows/release.yml` builds each architecture on a machine of that architecture, without a cache, and installs what it made on a fresh machine before anything is signed. It runs on main when it changed, and by hand, also on a branch (`gh workflow run release.yml --ref <branch>`): then a key that is made for that one run signs, the files stay for three days as artifacts of the run, and nothing is published. No attestation is made either, because those go into a public log.

**Can others build the same program?** The workflow builds it twice in different directories and fails if the two differ by a byte. So the same commit with the same Clang and LLD gives the same program on the same kind of machine. The compiler for Blood, the C library to link against and all packages are pinned, but Clang and LLD come from the machine: with another version the result differs. The archive is made from the program in a repeatable way too. The container image is not repeatable, because it takes the newest packages of its system.

## Not there yet

- Images are files of the release. They are not in a registry, so `compose.yaml` builds from source.
- There are no packages for `apt` or `dnf`.
