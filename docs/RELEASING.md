# Releases

Nothing has been released yet. This is what a release consists of, how it is made, and what the owner of the repository has to do before the first one.

## Before the first release

1. **Wait for the security review.** AI models other than the authors have searched the code up to `ca5deed355bf`, and every finding they rated medium or higher is fixed. What was added since needs the same before a release. No human specialist has looked.
2. **Turn on private vulnerability reporting** on the public GitHub mirror, because [SECURITY.md](../SECURITY.md) sends people there.
3. **Make the signing key**, on a machine you trust, with a password:

   ```sh
   ssh-keygen -t ed25519 -C "Blood Source releases" -f blood-source-release
   ```

   Keep two safe copies of the private file and its password away from CI. Whoever has it can make programs that every server installs. If it is lost, the script on every server has to be replaced by hand.
4. **Put the public half into `install.sh`**, as `RELEASE_KEY="ssh-ed25519 AAAA…"`, through a normal merge request. `scripts/build` also compiles `RELEASE_KEY` from `install.sh` into the binary, so `blood-source update` trusts the same key automatically. Publish it in a second place as well, so that people can compare.
5. Protect tags `v*` on [Blood Source](https://source.vandenborne.co/jeff/blood-source) so that only you can make them.
6. Confirm that native x64 and arm64 runners and [disposable installation guests](CI.md#on-our-own-runner) are available. Confirm that people can download published releases without credentials before announcing a public release. A private repository requires authentication and the installer sends none.

## Make one

1. Raise `version` in `server/package.blood` and merge that change. A version with a dash, such as `1.0.0-rc.1`, counts as older than `1.0.0`.
2. [Check the exact main commit](CI.md#checking-a-commit-and-downloading-a-build) and tag that commit. For example, with `commit` set to the checked id, run `git tag v1.2.3 "$commit" && git push origin v1.2.3`. The workflow checks the version and the runner requirements.
3. Check that the tag run succeeded, including installation and container tests on both architectures. Download `release-linux-x64` and `release-linux-arm64` from that run on Blood Source. Unpack them together into an empty `dist` directory and check the contents against the table below.
4. Sign on your trusted machine with `scripts/sign-release dist /path/to/blood-source-release`. Verify the signature as below against the public key in `install.sh`. Keep the signing key off runners.
5. From a checkout of the tagged commit, create a draft with the [Blood Source CLI](AGENT-ACCESS.md#on-the-command-line). For files above its 256 MiB limit, upload through the draft page.

   ```bash
   files=()
   for file in dist/*; do files+=(--file "$file"); done
   blood-source release create v1.2.3 --draft --title "Blood Source 1.2.3" "${files[@]}"
   ```

6. Check the draft files with `install.sh --from`, write what changed, and publish the draft on Blood Source. From that moment `install.sh` can find it.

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

[release.yml](../.forgejo/workflows/release.yml) builds each available architecture natively without a cache. Packaging changes on main, version tags and manual starts (`blood-source run start release.yml --ref <branch>`) trigger it. It keeps the files as artifacts for three days. Installation tests use a throwaway key. The workflow has read-only repository access and cannot publish a release.

**Can others build the same program?** The workflow builds it twice in different directories and fails if the two differ by a byte. So the same commit with the same Clang and LLD gives the same program on the same kind of machine. The compiler for Blood, the C library to link against and all packages are pinned, but Clang and LLD come from the machine: with another version the result differs. The archive is made from the program in a repeatable way too. The container image is not repeatable, because it takes the newest packages of its system.

## Not there yet

- Images are files of the release. They are not in a registry, so `compose.yaml` builds from source.
- There are no packages for `apt` or `dnf`.
