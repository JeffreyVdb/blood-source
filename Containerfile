# The container image of Blood Source. docs/INSTALL.md says how to use it, compose.yaml starts it.
#
#   podman build .                                                            from this source
#   podman build --target release --build-context binary=DIRECTORY .          with DIRECTORY/blood-source, built before
#
# "docker build" needs "--file Containerfile" as well.

# --- What the server needs beside itself ---
#
# AlmaLinux 9.9 of 2026-11-16, the same as in our tests. It has glibc 2.34, OpenSSL 3 and Git 2.52, runs on
# processors from about 2010 on, and its Git comes without Perl. The digest pins the base; the packages on
# top are the newest of the day, so that a new build has their security updates.
FROM quay.io/almalinuxorg/9-minimal@sha256:3e24285c7341003c4448ce0a9c3295e3736bcb1a21c47220b32a87cd3716b621 AS system
# A tmpfs, so that what the package manager downloads does not end up in the image.
RUN --mount=type=tmpfs,target=/var/cache --mount=type=tmpfs,target=/var/log \
    microdnf install -y --nodocs --setopt=install_weak_deps=0 git-core openssh-server shadow-utils && \
    groupadd --gid 970 blood-source && groupadd --gid 971 git && \
    useradd --uid 970 --gid 970 --home-dir /var/lib/blood-source --no-create-home --shell /sbin/nologin blood-source && \
    useradd --uid 971 --gid 971 --home-dir / --no-create-home --shell /bin/sh git && \
    usermod --password '*' git && \
    install -d -m 0700 -o blood-source -g blood-source /var/lib/blood-source /var/backups/blood-source && \
    install -d -m 0755 -o blood-source -g blood-source /run/blood-source && \
    install -d -m 0700 /etc/ssh/keys
COPY contrib/sshd/40-blood-source.conf /etc/ssh/sshd_config.d/40-blood-source.conf
COPY contrib/container/sshd_config /etc/ssh/sshd_config
COPY contrib/container/sshd contrib/container/healthcheck /usr/libexec/blood-source/
COPY LICENSE THIRD-PARTY-NOTICES.md /usr/share/licenses/blood-source/
# Every connection to a container comes from outside of it. No address is trusted to say who a client is
# until somebody names a proxy: docs/INSTALL.md.
ENV BLOOD_SOURCE_HTTP_LISTEN=0.0.0.0:3000 BLOOD_SOURCE_HTTP_TRUSTED_PROXIES=none
LABEL org.opencontainers.image.title="Blood Source" \
    org.opencontainers.image.description="A self-hosted Git forge" \
    org.opencontainers.image.source="https://source.vandenborne.co/jeff/blood-source" \
    org.opencontainers.image.licenses="MIT"
USER 970:970
WORKDIR /var/lib/blood-source
VOLUME /var/lib/blood-source
EXPOSE 3000
STOPSIGNAL SIGTERM
HEALTHCHECK --interval=10s --timeout=5s --start-period=60s --retries=3 CMD ["/usr/libexec/blood-source/healthcheck"]
ENTRYPOINT ["/usr/bin/blood-source"]
CMD ["serve"]

# --- A release: with a binary that was built and tested before ---

FROM system AS release
COPY --from=binary --chown=0:0 --chmod=0755 blood-source /usr/bin/blood-source

# --- From source, without any tools on the host ---

# Node 24 on Debian 13, of 2026-12-19. Git gets to know /src, because it refuses a repository that seems to belong
# to somebody else, and then the program could not say its commit.
FROM docker.io/library/node@sha256:fc3d17e5f2086c620cceb5410af6a7b1e44e6e3079865fbd991101784c896fe6 AS build
RUN --mount=type=tmpfs,target=/var/lib/apt/lists --mount=type=tmpfs,target=/var/cache \
    apt-get update -qq && apt-get install -y -qq --no-install-recommends \
    binutils ca-certificates clang curl git lld python3 xz-utils && \
    git config --system --add safe.directory /src
WORKDIR /src
COPY . .
# What is cached are downloads, which are compared with the hashes in this repository each time.
RUN --mount=type=cache,target=/src/build/downloads --mount=type=cache,target=/root/.npm \
    scripts/setup && scripts/build && install -D build/linux-*/blood-source /out/blood-source

FROM system AS source
COPY --from=build --chown=0:0 --chmod=0755 /out/blood-source /usr/bin/blood-source
