#!/usr/bin/env bash
# Installs Blood Source on a Linux machine with systemd, upgrades it, installs only the CLI binary,
# sets up an Actions runner, or removes them.
#
#   sudo bash install.sh                    install or upgrade the server
#   bash install.sh --binary                install only the blood-source binary
#   sudo bash install.sh --runner           set up this machine as an Actions runner
#   sudo bash install.sh --uninstall        remove the server, keep all data
#   bash install.sh --help                  all options
#
# What it does, in this order:
#   1. looks whether this machine has what is needed. Nothing is changed until all of that is fine
#   2. downloads a release and checks its signature and its SHA-256
#   3. for an upgrade: makes a backup with the old program and checks it, stops the server, makes a
#      second backup of the last changes, and keeps the old program
#   4. installs /usr/bin/blood-source, the users blood-source and blood-source-worker, a service of
#      systemd for each, and /etc/blood-source/config.toml if there is none
#   5. starts the server, waits until it is ready, and says what to do next
#
# It never deletes data. You can run it again at any time, also after it was cut short.
# docs/INSTALL.md in https://source.vandenborne.co/jeff/blood-source has the long version.

if [ -z "${BASH_VERSION:-}" ]; then
    echo "error: this is a script for bash. Run it as: sudo bash install.sh" >&2
    exit 1
fi
set -Eeuo pipefail

# The public half of the key that signs releases. It is empty as long as there is no release.
# docs/RELEASING.md says how it is made and who has the other half.
RELEASE_KEY=""
# What the signature has to be for. ssh-keygen refuses one that was made for anything else.
SIGNED_AS=release@blood-source
SIGNED_FOR=blood-source-release

REPOSITORY=https://source.vandenborne.co/jeff/blood-source
SOURCE=$REPOSITORY
OWNER=blood-source
# The user of the worker, whom the server does not trust.
WORKER_OWNER=blood-source-worker
PROGRAM=/usr/bin/blood-source
STAGED=/usr/bin/.blood-source.new
UNIT_DIR=/usr/lib/systemd/system
# The services, in the order in which they start. The first one is the server: it has to be ready before the
# others start, and it stops last.
UNITS=(blood-source.service blood-source-worker.service)
WORKER=blood-source-worker.service
UNIT=$UNIT_DIR/${UNITS[0]}
CONFIG=/etc/blood-source/config.toml
# What this script keeps for itself: programs from before upgrades, and how far an upgrade came.
OWN=/usr/lib/blood-source
JOURNAL=$OWN/upgrade
LOCK=/run/blood-source-install.lock
SSHD_SNIPPET=/etc/ssh/sshd_config.d/40-blood-source.conf
# As these were before --ssh changed them, only while it is at it. The first one is empty if there was no snippet.
SSHD_BEFORE=$OWN/sshd.before
CONFIG_BEFORE=$OWN/config.before

MIN_GLIBC=2.34
MIN_GIT=2.43

say() { printf '%s\n' "$*"; }
step() { printf '==> %s\n' "$*"; }
warn() { printf 'warning: %s\n' "$*" >&2; }
die() {
    printf 'error: %s\n' "$1" >&2
    shift
    if [ "$#" -gt 0 ]; then printf '%s\n' "$@" >&2; fi
    exit 1
}
have() { command -v "$1" > /dev/null 2>&1; }

usage() {
    cat << 'END'
Installs Blood Source, upgrades it, installs only the command-line program, or sets up a runner.

  sudo bash install.sh [OPTIONS]            install or upgrade the server
  bash install.sh --binary [OPTIONS]        install only the blood-source binary
  sudo bash install.sh --runner [OPTIONS]   set up this machine as an Actions runner
  sudo bash install.sh --uninstall          remove the server; data, backups and settings stay
  bash install.sh --binary --uninstall      remove the blood-source binary
  sudo bash install.sh --runner --uninstall remove the runner

Common options:
  --version VERSION     this release instead of the newest one
  --from DIR            use the files of a release in DIR and download nothing. Their signature
                        and checksums are checked all the same
  -h, --help            show this

Server options:
  --public-url URL      the address people will type, such as https://git.example.com. Written to
                        /etc/blood-source/config.toml if that file does not exist yet
  --ssh                 also set up Git over SSH, with the sshd of this machine
  --backup-dir DIR      where backups before an upgrade go [default: /var/backups/blood-source].
                        This script never deletes one
  --wait SECONDS        how long to wait until the server is ready [default: 120]
  --uninstall           remove the program and its service. Data, backups and settings stay

Binary options (with --binary):
  --dir DIR             where to put blood-source [default: /usr/local/bin for root, otherwise
                        $HOME/.local/bin]
  --server URL          the Blood Source server (used with --from-server, or to match its version)
  --from-server         download the binary directly from --server instead of a signed release
  --code CODE           visible in the process list. Prefer --code-file -
  --code-file FILE      read the code from FILE or use - for standard input (hidden prompt on a terminal)
  --ca-file FILE        trust the authorities in FILE for HTTPS instead of those of the system
  --allow-http          allow plain http:// for --from-server on non-loopback hosts

Runner options (with --runner):
  --server URL          the address of the Blood Source server
  --from-server         download the binary directly from --server instead of a signed release
  --code CODE           visible in the process list. Prefer --code-file -
  --code-file FILE      read the code from FILE or use - for standard input (hidden prompt on a terminal)
  --name NAME           what this machine is called on the server [default: its host name]
  --data-dir DIR        directory for the runner program and disks
  --disk SIZE           the disk for jobs, such as 60g
  --memory SIZE         memory for all jobs together, such as 8g, or all except the system reserve
  --cpus N              processors for all jobs together, such as 2 or 1.5, or all
  --jobs N              how many jobs at once
  --refuse NETWORK      keep jobs away from this network too. May be repeated
  --ca-file FILE        trust the authorities in FILE for HTTPS instead of those of the system
  --allow-http          allow plain http:// for --from-server on non-loopback hosts
  --yes                 do not ask
  --no-wait             do not wait until an administrator approves this machine

Only for the tests of this script:
  --test-key FILE       trust the public key in FILE instead of the key of the releases
  --test-source URL     download from URL instead of the release repository
  --test-pause-at STEP  stop this process (SIGSTOP) when it gets to STEP
END
}

# --- Small tools ---

# Tests stop the script here and then do their worst.
at() { # step
    if [ "$PAUSE_AT" = "$1" ]; then kill -STOP "$$"; fi
}

# True if version $1 is $2 or later. A version such as 1.0.0-rc.1 comes before 1.0.0.
at_least() { [ "$(printf '%s\n%s\n' "${1//-/\~}" "${2//-/\~}" | sort -V | head -n 1)" = "${2//-/\~}" ]; }

sha_of() { sha256sum < "$1" | cut -d ' ' -f 1; }

# Runs a command as the user of the server, without the settings of whoever runs this script.
as_owner() { (cd / && exec runuser -u "$OWNER" -- env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C.UTF-8 "$@"); }

# The value of a text field in the JSON of blood-source. Fails if it is not there.
json_text() { # name, JSON
    local value
    value=$(sed -nE 's/.*"'"$1"'":"(([^"\\])*)".*/\1/p' <<< "$2" | head -n 1)
    [ -n "$value" ] && printf '%s\n' "$value"
}

# The value of a setting in the answer of "serve --check --json".
setting() { # name
    local value
    value=$(sed -nE 's/.*\{"key":"'"${1//./\\.}"'","value":"([^"\\]*)".*/\1/p' <<< "$SETTINGS" | head -n 1)
    [ -n "$value" ] && printf '%s\n' "$value"
}

# Puts a file in place in one moment, and on the disk before this goes on. Each step only after the one before it:
# "set -e" does not count when this is called in a condition or by the trap at the end.
place() { # from, to, mode
    local new
    new=$(dirname "$2")/.$(basename "$2").new
    install -m "$3" -o root -g root -- "$1" "$new" &&
        sync -- "$new" &&
        mv -fT -- "$new" "$2" &&
        sync -- "$(dirname "$2")" || return 1
    if have restorecon; then restorecon -- "$2" || warn "SELinux: restorecon failed for $2"; fi
}

# About the server.
unit_value() { systemctl show --property "$1" --value "${UNITS[0]}"; }
is_running() { systemctl is-active --quiet "${UNITS[0]}"; }

# About all services. One that is not installed yet does not run and need not stop.
are_running() {
    local name
    for name in "${UNITS[@]}"; do systemctl is-active --quiet "$name" || return 1; done
}
stop_all() {
    local at name
    for ((at = ${#UNITS[@]} - 1; at >= 0; at--)); do
        name=${UNITS[at]}
        [ "$(systemctl show --property LoadState --value "$name")" != not-found ] || continue
        systemctl stop "$name"
        ! systemctl is-active --quiet "$name" || return 1
    done
}
start_installed() {
    local name bad=0
    for name in "${UNITS[@]}"; do
        [ "$(systemctl show --property LoadState --value "$name")" != not-found ] || continue
        systemctl reset-failed "$name" 2> /dev/null || true
        systemctl start "$name" || bad=1
    done
    return "$bad"
}
# Their names as people type them.
unit_names() { printf '%s\n' "${@%.service}" | paste -sd ' '; }

# --- What the machine needs ---

distribution() { # Prints debian, rpm or other.
    local ids
    # shellcheck disable=SC1091 # a file of the system
    ids=" $(. /etc/os-release 2> /dev/null && printf '%s %s' "${ID:-}" "${ID_LIKE:-}") "
    case $ids in
        *' debian '* | *' ubuntu '*) echo debian ;;
        *' rhel '* | *' fedora '* | *' centos '*) echo rpm ;;
        *) echo other ;;
    esac
}

check_platform() {
    local found
    case $(uname -sm) in
        'Linux x86_64') TARGET=linux-x64 MACHINE=3e ;;
        'Linux aarch64') TARGET=linux-arm64 MACHINE=b7 ;;
        *) die "Blood Source runs on Linux on x86-64 or arm64. This is $(uname -sm)." ;;
    esac
    found=$(getconf GNU_LIBC_VERSION 2> /dev/null | cut -d ' ' -f 2) || found=
    [ -n "$found" ] || die "Blood Source needs glibc $MIN_GLIBC or later. This system has another C library." \
        "docs/INSTALL.md shows how to run it in a container instead."
    at_least "$found" "$MIN_GLIBC" || die "Blood Source needs glibc $MIN_GLIBC or later. This system has $found, which only an upgrade of the system changes." \
        "docs/INSTALL.md shows how to run it in a container instead."
}

check_tools() { # tool names...
    local problems=() debian=() rpm=() tool kind found
    add() { # program, package of Debian, package of Enterprise Linux
        have "$1" && return
        problems+=("$1 is missing")
        [[ " ${debian[*]} " == *" $2 "* ]] || debian+=("$2")
        [[ " ${rpm[*]} " == *" $3 "* ]] || rpm+=("$3")
    }
    for tool in "$@"; do
        case $tool in
            git) add git git git-core ;;
            curl) add curl curl curl ;;
            tar) add tar tar tar ;;
            gzip) add gzip gzip gzip ;;
            ssh-keygen) add ssh-keygen openssh-client openssh ;;
            runuser) add runuser util-linux util-linux ;;
            flock) add flock util-linux util-linux-core ;;
            useradd) add useradd passwd shadow-utils ;;
            sha256sum) add sha256sum coreutils coreutils ;;
            od) add od coreutils coreutils ;;
            sshd) add sshd openssh-server openssh-server ;;
            openssl)
                if ! ldconfig -p | grep -E 'libssl\.so\.[34] ' > /dev/null; then
                    problems+=("OpenSSL 3 is missing")
                    debian+=(openssl)
                    rpm+=(openssl-libs)
                fi
                ;;
        esac
    done
    if [ "${#problems[@]}" -gt 0 ]; then
        kind=$(distribution)
        case $kind in
            debian) found="Install it with: apt-get install ${debian[*]}" ;;
            rpm) found="Install it with: dnf install ${rpm[*]}" ;;
            *) found="Install it with the package manager of this system." ;;
        esac
        die "$(printf '%s. ' "${problems[@]}")Nothing was changed." "$found"
    fi
}

check_machine() {
    local found tools=(git curl tar gzip ssh-keygen runuser flock useradd sha256sum od openssl)
    check_platform
    if [ ! -d /run/systemd/system ] || ! have systemctl; then
        die "This machine does not run systemd, which this script needs." \
            "docs/INSTALL.md shows how to run Blood Source in a container instead."
    fi
    if [ "$WITH_SSH" = yes ]; then tools+=(sshd); fi
    check_tools "${tools[@]}"

    found=$(git --version | sed -nE 's/^git version ([0-9]+(\.[0-9]+)+).*/\1/p')
    if [ -z "$found" ] || ! at_least "$found" "$MIN_GIT"; then
        die "Blood Source needs Git $MIN_GIT or later. This is ${found:-unknown}. Nothing was changed." \
            "Ubuntu before 24.04 and Debian before 13 have an older one. Upgrade the system, or see docs/INSTALL.md for a container, which brings its own."
    fi
}

check_binary_machine() {
    local tools=(sha256sum od flock)
    check_platform
    case $FETCH_MODE in
        from) tools+=(tar gzip ssh-keygen) ;;
        release) tools+=(curl tar gzip ssh-keygen) ;;
        server) tools+=(curl) ;;
        none) no_release_binary ;;
    esac
    tools+=(openssl)
    check_tools "${tools[@]}"
}

# --- The release ---

# Copies or downloads one file of the release into the private directory.
get() { # name
    local limit=536870912
    case $1 in
        SHA256SUMS.sig) limit=16384 ;;
        SHA256SUMS) limit=1048576 ;;
    esac
    if [ -n "$FROM" ]; then
        local source=$FROM/$1 dest=$WORK/release/$1
        [ ! -L "$source" ] && [ -f "$source" ] || die "$source is not a regular file. Nothing was changed."
        [ "$(stat -c %s -- "$source")" -le "$limit" ] || die "$1 is larger than allowed. Nothing was changed."
        # Bound the read as well, even if the source grows or is replaced.
        dd if="$source" of="$dest" iflag=nofollow,nonblock,count_bytes bs=1M count=$((limit + 1)) status=none ||
            die "Could not read $source. Nothing was changed."
        [ "$(stat -c %s -- "$dest")" -le "$limit" ] || die "$1 is larger than allowed. Nothing was changed."
    else
        curl -q --globoff --fail --silent --show-error --location --max-redirs 5 --proto "$PROTOCOLS" --proto-redir "$PROTOCOLS" \
            --max-filesize "$limit" --retry 3 --connect-timeout 20 \
            --output "$WORK/release/$1" -- "$SOURCE/releases/download/v$VERSION/$1" ||
            die "Could not download $1 of version $VERSION. Nothing was changed."
    fi
}

no_release() { die "There is no release of Blood Source yet, so there is nothing to install. Nothing was changed." \
    "docs/INSTALL.md shows how to run it from source."; }

no_release_binary() {
    die "This installer has no release key to verify a signed release. Nothing was changed." \
        "To trust a Blood Source server for both the program and its checksum, pass --from-server --server URL."
}

is_loopback_http() { # url
    local rest port
    [[ $1 == http://* ]] || return 1
    rest=${1#http://}
    rest=${rest%%/*}
    case $rest in
        localhost | 127.0.0.1 | '[::1]') return 0 ;;
        localhost:*) port=${rest#localhost:} ;;
        127.0.0.1:*) port=${rest#127.0.0.1:} ;;
        '[::1]:'*) port=${rest#'[::1]:'} ;;
        *) return 1 ;;
    esac
    [[ $port =~ ^[0-9]+$ ]]
}

curl_escape() { # text
    local s=$1
    s=${s//\\/\\\\}
    s=${s//\"/\\\"}
    printf '%s' "$s"
}

read_token_file() { # file
    local raw ws=$' \t\r\n'
    raw=$(head -c 4097 < "$1" 2> /dev/null) || return 1
    raw=${raw#"${raw%%[!"$ws"]*}"}
    raw=${raw%"${raw##*[!"$ws"]}"}
    [ -n "$raw" ] || return 1
    case $raw in *[[:cntrl:]]*) return 1 ;; esac
    printf '%s' "$raw"
}

save_code() {
    local size
    if [ "$CODE_FILE" = /dev/tty ] || { [ "$CODE_FILE" = - ] && [ -t 0 ]; }; then
        local prompt="Runner code (paste, then press Enter, input hidden): "
        if [ "$CODE_FILE" = - ]; then
            IFS= read -rs -t 180 -p "$prompt" CODE || die "Could not read the runner code. Run again in a terminal or use --code-file FILE."
        else
            IFS= read -rs -t 180 -p "$prompt" CODE < /dev/tty || die "Could not read the runner code. Run again in a terminal or use --code-file FILE."
        fi
        printf '\n' >&2
        [ -n "$CODE" ] || die "The code is empty. Nothing was changed."
    fi
    if [ -n "$CODE" ]; then
        (
            umask 077
            printf '%s\n' "$CODE" > "$WORK/code"
        )
        CODE_WORK_FILE=$WORK/code
    elif [ "$CODE_FILE" = - ]; then
        (
            umask 077
            head -c 257 > "$WORK/code"
        )
        size=$(wc -c < "$WORK/code")
        [ "$size" -le 256 ] || die "The code on standard input is too long. Nothing was changed."
        CODE_WORK_FILE=$WORK/code
    elif [ -n "$CODE_FILE" ]; then
        [ -r "$CODE_FILE" ] || die "Could not read $CODE_FILE. Nothing was changed."
        (
            umask 077
            head -c 4097 < "$CODE_FILE" > "$WORK/code"
        ) || die "Could not read $CODE_FILE. Nothing was changed."
        size=$(wc -c < "$WORK/code")
        [ "$size" -le 4096 ] || die "$CODE_FILE is too large to be a runner code. Nothing was changed."
        CODE_WORK_FILE=$WORK/code
    fi
}

resolve_fetch_mode() {
    if [ -n "$FROM" ]; then
        FETCH_MODE=from
    elif [ "$FROM_SERVER" = yes ]; then
        [ -n "$SERVER_URL" ] || die "--from-server needs --server URL. Nothing was changed."
        FETCH_MODE=server
    elif [ -n "$RELEASE_KEY" ] || [ -n "$TEST_KEY" ]; then
        FETCH_MODE=release
    else
        FETCH_MODE=none
    fi
}

# Normalizes scheme/host case, default port, and trailing slashes for server URL comparison.
normalize_server_url() { # url
    local raw=$1 scheme rest authority path host port=""
    scheme=$(tr '[:upper:]' '[:lower:]' <<< "${raw%%://*}")
    rest=${raw#*://}
    authority=${rest%%/*}
    if [[ $rest == */* ]]; then
        path=/${rest#*/}
        while [[ $path == */ ]]; do path=${path%/}; done
    else
        path=""
    fi
    authority=$(tr '[:upper:]' '[:lower:]' <<< "$authority")
    if [[ $authority == \[*\]* ]]; then
        host=${authority%%]*}]
        if [[ $authority == *]:* ]]; then port=${authority##*]:}; fi
    elif [[ $authority == *:* ]]; then
        host=${authority%%:*}
        port=${authority##*:}
    else
        host=$authority
    fi
    if { [ "$scheme" = https ] && [ "$port" = 443 ]; } || { [ "$scheme" = http ] && [ "$port" = 80 ]; }; then
        port=""
    fi
    printf '%s://%s%s%s' "$scheme" "$host" "${port:+:$port}" "$path"
}

# The server URL recorded in /etc/<name>/setup.json, or empty if absent.
runner_setup_server() { # as_name
    local mark=/etc/$1/setup.json compact
    [ -r "$mark" ] || return 1
    compact=$(head -c 65536 < "$mark" 2> /dev/null | tr -d '\r\n\t ') || return 1
    json_text server "$compact"
}

valid_version() { [[ $1 =~ ^[0-9][0-9A-Za-z.+-]{0,127}$ && $1 != *..* ]]; }

# ELF64, little endian, current version, System V or Linux ABI, executable or PIE, this processor.
check_elf() {
    local header
    [ ! -L "$1" ] && [ -f "$1" ] || die "$1 is not a regular file. Nothing was changed."
    header=$(od -An -v -tx1 -N24 -- "$1" | tr -d ' \n')
    [[ $header =~ ^7f454c46020101(00|03)0000000000000000(02|03)00${MACHINE}0001000000$ ]] ||
        die "The program is not an ELF executable for $TARGET. Nothing was changed."
}

detect_server_version() {
    local proto cfg=() answered found
    if [[ $SERVER_URL == https://* ]]; then
        proto="=https"
    elif is_loopback_http "$SERVER_URL" || [ "$ALLOW_HTTP" = yes ]; then
        proto="=http,https"
        cfg+=(--noproxy '*')
    else
        return 0
    fi
    if [ -n "$CA_FILE" ]; then
        (
            umask 077
            printf 'cacert = "%s"\n' "$(curl_escape "$CA_FILE")" > "$WORK/status.cfg"
        )
        cfg+=(--config "$WORK/status.cfg")
    fi
    answered=$(curl -q --globoff --fail --silent --proto "$proto" --max-filesize 1048576 \
        --max-time 15 "${cfg[@]}" -- "$SERVER_URL/api/blood-source/v1/status" < /dev/null 2> /dev/null) || {
        warn "Could not read the version from $SERVER_URL. Fetching the newest release instead."
        return 0
    }
    found=$(json_text version "$(tr -d '\r\n\t ' <<< "$answered")") || found=
    if valid_version "$found"; then
        VERSION=$found
        say "    server reports version $VERSION"
    else
        warn "Could not read the version from $SERVER_URL. Fetching the newest release instead."
    fi
}

fetch_from_server() { # allow_runner_secret: yes|no
    local allow_secret=$1 installed=$2 proto direct=() token="" as_name secret_file saved_server http_code compact server_version
    local targets_json entry t_name t_sha offered=() offered_list expected_sha="" actual_sha
    if [[ $SERVER_URL == https://* ]]; then
        proto="=https"
    elif is_loopback_http "$SERVER_URL"; then
        proto="=http,https"
        direct=(--noproxy '*')
    elif [ "$ALLOW_HTTP" = yes ]; then
        proto="=http,https"
    else
        die "Refusing to download a binary over plain HTTP from $SERVER_URL. Nothing was changed." \
            "Use https://, or pass --allow-http only if you trust the network between this machine and the server."
    fi

    if [ -n "$CODE_WORK_FILE" ]; then
        token=$(read_token_file "$CODE_WORK_FILE") ||
            die "The code is empty or contains invalid characters. Nothing was changed."
    elif [ "$allow_secret" = yes ]; then
        as_name=${RUNNER_AS_NAME:-blood-source-runner}
        secret_file=/etc/$as_name/secret
        # Only send the runner's saved secret to the server it was configured for.
        check_path "/etc/$as_name"
        if [ -r "$secret_file" ] && saved_server=$(runner_setup_server "$as_name") &&
            [ "$(normalize_server_url "$SERVER_URL")" = "$(normalize_server_url "$saved_server")" ]; then
            token=$(read_token_file "$secret_file") ||
                die "Could not read a valid runner secret from $secret_file. Nothing was changed."
        fi
    fi
    if [ -z "$token" ]; then
        if [ "$allow_secret" = yes ]; then
            die "Downloading the binary from $SERVER_URL needs --code or --code-file (or an existing runner secret for this server). Nothing was changed."
        else
            die "Downloading the binary from $SERVER_URL needs --code or --code-file. Nothing was changed."
        fi
    fi

    (
        umask 077
        {
            printf 'header = "Authorization: Bearer %s"\n' "$(curl_escape "$token")"
            if [ -n "$CA_FILE" ]; then
                printf 'cacert = "%s"\n' "$(curl_escape "$CA_FILE")"
            fi
        } > "$WORK/curl.cfg"
    )

    # Blood Source binary endpoints never redirect; refusing redirects prevents scheme downgrades
    # and keeps Authorization from being forwarded across origins on older curl versions.
    http_code=$(curl -q --globoff "${direct[@]}" --silent --show-error --proto "$proto" --max-filesize 1048576 \
        --retry 3 --connect-timeout 20 --max-time 30 --config "$WORK/curl.cfg" \
        --output "$WORK/binary.json" --write-out '%{http_code}' \
        -- "$SERVER_URL/api/blood-source/v1/runner/binary" < /dev/null) ||
        die "Could not reach $SERVER_URL to ask for the runner binary. Nothing was changed."
    case $http_code in
        200) ;;
        401 | 403) die "$SERVER_URL refused the code or runner secret (HTTP $http_code). Nothing was changed." ;;
        404) die "$SERVER_URL does not offer runner binaries (HTTP 404). Nothing was changed." \
            "Upgrade the server, or pass --from DIR with a release." ;;
        *) die "$SERVER_URL answered with HTTP $http_code when asked for the runner binary. Nothing was changed." ;;
    esac

    compact=$(tr -d '\r\n\t ' < "$WORK/binary.json")
    [[ $compact == *'"targets":['* ]] ||
        die "$SERVER_URL sent an unexpected answer for the runner binary. Nothing was changed."
    server_version=$(json_text version "$compact") ||
        die "$SERVER_URL did not report a version for the runner binary. Nothing was changed."
    valid_version "$server_version" ||
        die "$SERVER_URL reported an invalid version ($server_version). Nothing was changed."
    if [ -n "$VERSION" ] && [ "$server_version" != "$VERSION" ]; then
        die "$SERVER_URL offers version $server_version, not version $VERSION. Nothing was changed."
    fi

    VERSION=$server_version
    SERVER_COMMIT=$(json_text commit "$compact" || true)
    check_installed_version "$installed"
    targets_json=$(sed -nE 's/.*"targets":\[([^]]*)\].*/\1/p' <<< "$compact" | head -n 1)
    while IFS= read -r entry; do
        [ -n "$entry" ] || continue
        t_name=$(sed -nE 's/.*"target":"([^"\\]*)".*/\1/p' <<< "$entry" | head -n 1)
        t_sha=$(sed -nE 's/.*"sha256":"([0-9a-f]{64})".*/\1/p' <<< "$entry" | head -n 1)
        [ -n "$t_name" ] || continue
        offered+=("$t_name")
        if [ "$t_name" = "$TARGET" ]; then
            [ -z "$expected_sha" ] || die "$SERVER_URL listed $TARGET more than once. Nothing was changed."
            [ -n "$t_sha" ] || die "$SERVER_URL did not give a valid SHA-256 for $TARGET. Nothing was changed."
            expected_sha=$t_sha
        fi
    done < <(printf '%s' "$targets_json" | tr '}' '\n')

    if [ -z "$expected_sha" ]; then
        if [ "${#offered[@]}" -eq 0 ]; then
            die "$SERVER_URL has no runner binaries available (this machine is $TARGET). Nothing was changed." \
                "Ask the administrator to publish $TARGET under runners.binaries. With a matching binary, use the direct setup command on the runners page."
        fi
        offered_list=$(printf '%s, ' "${offered[@]}")
        offered_list=${offered_list%, }
        die "$SERVER_URL only offers runner binaries for $offered_list, not $TARGET. Nothing was changed." \
            "Ask the administrator to publish $TARGET under runners.binaries. With a matching binary, use the direct setup command on the runners page."
    fi

    http_code=$(curl -q --globoff "${direct[@]}" --silent --show-error --proto "$proto" --max-filesize 536870912 \
        --retry 3 --connect-timeout 20 --max-time 600 --config "$WORK/curl.cfg" \
        --output "$WORK/blood-source" --write-out '%{http_code}' \
        -- "$SERVER_URL/api/blood-source/v1/runner/binary/$TARGET" < /dev/null) ||
        die "Could not download the $TARGET binary from $SERVER_URL. Nothing was changed."
    case $http_code in
        200) ;;
        401 | 403) die "$SERVER_URL refused the download (HTTP $http_code). Nothing was changed." ;;
        404) die "$SERVER_URL does not have a binary for $TARGET (HTTP 404). Nothing was changed." ;;
        *) die "$SERVER_URL answered with HTTP $http_code when downloading the $TARGET binary. Nothing was changed." ;;
    esac

    actual_sha=$(sha_of "$WORK/blood-source")
    [ "$actual_sha" = "$expected_sha" ] ||
        die "The binary from $SERVER_URL is damaged: its SHA-256 does not match what the server announced. Nothing was changed."
    check_elf "$WORK/blood-source"
    NEW_SHA=$actual_sha
    BIN=$WORK/blood-source
    say "    version $VERSION for $TARGET from $SERVER_URL, checksum is right"
}

acquire_binary() { # allow_runner_secret: yes|no, installed program
    local allow_secret=$1 installed=$2 actual info SERVER_COMMIT=""
    case $FETCH_MODE in
        from) fetch_release "$installed" ;;
        release)
            if [ -z "$VERSION" ] && [ -n "$SERVER_URL" ]; then detect_server_version; fi
            fetch_release "$installed"
            ;;
        server) fetch_from_server "$allow_secret" "$installed" ;;
        none) no_release_binary ;;
    esac
    chmod 0755 -- "$BIN" || die "Could not make the downloaded program executable. Nothing was changed."
    info=$(cd / && env -i "$BIN" version --json < /dev/null 2> /dev/null) ||
        die "The program of this release does not run on this machine. Nothing was changed."
    if [ -n "$SERVER_COMMIT" ] && [ "$(json_text commit "$info")" != "$SERVER_COMMIT" ]; then
        die "The program reports a different commit than the server. Check the runner binaries on the server. Nothing was changed."
    fi
    actual=$(json_text version "$info") || die "The program did not report its version. Nothing was changed."
    [ "$actual" = "$VERSION" ] || die "The program of this release reports version $actual, not $VERSION. Nothing was changed."
}

find_version() {
    local place status
    [ -z "$VERSION" ] || return 0
    # The address without a version leads to the newest one. From here on only that one counts, so
    # that a release that appears meanwhile cannot mix its files with these.
    place=$(curl -q --globoff --silent --show-error --head --location --max-redirs 5 --proto "$PROTOCOLS" --proto-redir "$PROTOCOLS" \
        --retry 3 --connect-timeout 20 \
        --output /dev/null --write-out '%{http_code} %{url_effective}' -- "$SOURCE/releases/latest") ||
        die "Could not ask $SOURCE for the newest release. Nothing was changed."
    status=${place%% *} place=${place#* }
    if [ "$status" = 404 ]; then no_release; fi
    case $status:$place in
        200:*/releases/tag/v[0-9]*)
            VERSION=${place##*/v}
            VERSION=${VERSION%%[?#/]*}
            ;;
        200:*) no_release ;;
        *) die "$SOURCE answered with $status when asked for the newest release. Nothing was changed." ;;
    esac
}

# Everything here works on copies that nobody else can change. What is not signed is never unpacked.
fetch_release() {
    local names key name
    mkdir -- "$WORK/release" "$WORK/unpacked"
    if [ -n "$TEST_KEY" ]; then
        warn "this trusts the key in $TEST_KEY, not the key of the releases. That is for tests only."
        key=$(head -n 1 -- "$TEST_KEY")
    else
        key=$RELEASE_KEY
        [ -n "$key" ] || no_release
    fi
    if [ -z "$FROM" ]; then
        find_version
        valid_version "$VERSION" || die "$VERSION is not a version. Nothing was changed."
    fi
    get SHA256SUMS
    get SHA256SUMS.sig
    printf '%s namespaces="%s" %s\n' "$SIGNED_AS" "$SIGNED_FOR" "$key" > "$WORK/signers"
    ssh-keygen -Y verify -f "$WORK/signers" -I "$SIGNED_AS" -n "$SIGNED_FOR" -s "$WORK/release/SHA256SUMS.sig" \
        < "$WORK/release/SHA256SUMS" > "$WORK/said" 2>&1 ||
        die "The signature of this release is wrong. Do not use these files. Nothing was changed." "$(cat "$WORK/said")"

    names=$(sed -nE "/^[0-9a-f]{64}  blood-source-[0-9][0-9A-Za-z.+-]*-$TARGET\.tar\.gz\$/p" "$WORK/release/SHA256SUMS")
    if [ -n "$VERSION" ]; then names=$(awk -v file="blood-source-$VERSION-$TARGET.tar.gz" 'substr($0,67) == file' <<< "$names"); fi
    [ -n "$names" ] || die "This release has nothing for $TARGET${VERSION:+ in version $VERSION}. Nothing was changed."
    [ "$(wc -l <<< "$names")" -eq 1 ] || die "This release has more than one version for $TARGET: choose one with --version. Nothing was changed."
    ARCHIVE=${names:66}
    VERSION=${ARCHIVE#blood-source-}
    VERSION=${VERSION%"-$TARGET.tar.gz"}
    valid_version "$VERSION" || die "$VERSION is not a version. Nothing was changed."
    if [ -n "${1:-}" ]; then check_installed_version "$1"; fi
    get "$ARCHIVE"
    printf '%s\n' "$names" > "$WORK/sum"
    (cd "$WORK/release" && sha256sum --check --strict --status -- "$WORK/sum") ||
        die "$ARCHIVE is damaged: its SHA-256 is not the one that was signed. Nothing was changed."
    tar --extract --gzip --no-same-owner --no-same-permissions --file "$WORK/release/$ARCHIVE" --directory "$WORK/unpacked"
    FILES=$WORK/unpacked/${ARCHIVE%.tar.gz}
    for name in blood-source config.toml "${UNITS[@]}"; do
        [ -f "$FILES/$name" ] || die "$ARCHIVE is not complete: it has no $name. Nothing was changed."
    done
    check_elf "$FILES/blood-source"
    NEW_SHA=$(sha_of "$FILES/blood-source")
    BIN=$FILES/blood-source
    say "    version $VERSION for $TARGET, signature and checksum are right"
}

# --- What is there already ---

look_around() {
    local value
    OLD_SHA='' OLD_VERSION=''
    [ ! -e "$PROGRAM" ] || [ -f "$PROGRAM" ] || die "$PROGRAM is not a file. Nothing was changed."
    if [ -f "$PROGRAM" ]; then
        OLD_SHA=$(sha_of "$PROGRAM")
        OLD_VERSION=$(version_of "$PROGRAM") || die "$PROGRAM is there, but it does not say its version. Nothing was changed." \
            "If it is not Blood Source, move it away."
    fi
    # What systemd has read can be older than the files, and only the files count later. NeedDaemonReload does not
    # tell: systemd 252 and 255 say "no" after a new file in blood-source.service.d.
    systemctl daemon-reload
    unit_is_fine || die "$REASON Nothing was changed." ${ADVICE:+"$ADVICE"}
    value=$(unit_value FragmentPath)
    if [ -n "$value" ] && [ "$value" != "$UNIT" ]; then
        warn "$value is used, not the unit of this release at $UNIT. Remove it if it was not meant to replace that one."
    fi
}

# Whether the service, as systemd knows it now, starts the program in a way that this script understands.
# Otherwise it could look for data and ask for readiness in the wrong place. If not, REASON says why.
unit_is_fine() {
    local name value
    REASON="" ADVICE=""
    [ -n "$(unit_value FragmentPath)" ] || return 0
    if [ "$(unit_value User)" != "$OWNER" ]; then
        REASON="The service blood-source on this machine runs as another user than $OWNER. This script cannot upgrade it."
        return 1
    fi
    case $(unit_value ExecStart) in
        *"argv[]=$PROGRAM serve ;"*) ;;
        *)
            REASON="The service blood-source on this machine is not started with \"$PROGRAM serve\" alone. This script cannot upgrade it."
            ADVICE="Move the options to $CONFIG, which this script reads."
            return 1
            ;;
    esac
    for value in "$(unit_value Environment)" "$(environment_files)"; do
        for name in BLOOD_SOURCE_DATA BLOOD_SOURCE_CONFIG; do
            if [[ $value == *"$name="* ]]; then
                REASON="The service gets $name from its unit, where this script does not look."
                ADVICE="Set it in $CONFIG instead, or upgrade by hand: docs/INSTALL.md says how."
                return 1
            fi
        done
    done
}

# The content of the files that the unit reads variables from.
environment_files() {
    local file
    while read -r file _; do
        [ -z "$file" ] || cat -- "$file" 2> /dev/null || true
    done <<< "$(unit_value EnvironmentFiles)"
}

# As an ordinary user if possible. The first time there is none yet.
version_of() { # program
    local said
    said=$(cd / && env -i "$1" version --json < /dev/null 2> /dev/null) || return 1
    json_text version "$said"
}

has_data() { [ -e "$1/blood-source.db" ] || [ -e "$1/installation" ]; } # directory

# The id of the installation whose data is in a directory. Nothing if it has none.
installation_in() { sed -nE '1s/^instance ([0-9a-f]{32})$/\1/p' "$1/installation" 2> /dev/null || true; } # directory

# Sets OPEN to the path of the database that the running server has open, and OPEN_FILE to its device and inode.
find_open_database() {
    local pid fd
    OPEN="" OPEN_FILE=""
    pid=$(unit_value MainPID)
    [ "$pid" != 0 ] || return 1
    for fd in "/proc/$pid/fd"/*; do
        OPEN=$(readlink -- "$fd") || continue
        case $OPEN in
            */blood-source.db | */'blood-source.db (deleted)')
                OPEN_FILE=$(stat -L -c %d:%i -- "$fd") || continue
                return 0
                ;;
        esac
    done
    return 1
}

# The settings can name another directory than the one with everybody's data, because somebody changed them and
# the server has not started since. Backups would then be of the wrong one, or there would be none at all.
check_data() {
    local where id waited=0
    # A server that has just started may not have opened it yet. One that ends again is not running.
    while is_running; do
        if find_open_database; then
            [ "$OPEN_FILE" = "$(stat -L -c %d:%i -- "$DATA/blood-source.db" 2> /dev/null)" ] && return 0
            die "The server that runs now has its data in ${OPEN%/blood-source.db*}, but $CONFIG names $DATA. Nothing was changed." \
                "Correct \"data\" in that file. To move the data, stop the server, move the directory, then run this again."
        fi
        waited=$((waited + 1))
        [ "$waited" -le 50 ] || die "The server runs, but has no database open, so this script cannot tell where its data is. Nothing was changed." \
            "Look at: journalctl -u blood-source. If you stop the server, this script goes by the settings alone."
        sleep 0.2
    done
    if [ -f "$JOURNAL" ]; then
        where=$(noted data) id=$(noted installation)
        if [ "$where" != "$DATA" ] || { [ -n "$id" ] && [ "$id" != "$(installation_in "$DATA")" ]; }; then
            die "The upgrade that did not finish was of the data in $where, and this is not the same: $DATA, which $CONFIG names. Nothing was changed." \
                "Correct \"data\" in that file. If another place is right, delete $JOURNAL first."
        fi
    elif [ -n "$OLD_SHA" ] && [ "$HAS_DATA" = no ] && has_data /var/lib/blood-source; then
        die "There is no data in $DATA, which $CONFIG names, but there is in /var/lib/blood-source. Nothing was changed." \
            "Correct \"data\" in that file, or move the data to where it says."
    fi
}

# Backups in a directory that this script or the server cleans up would not be safe, and a backup of the data
# would not be one inside the data.
check_backup_place() {
    local place other real
    place=$(realpath -m -- "$BACKUPS")/
    if [ "$place" = // ]; then place=/; fi
    for other in "$DATA" "$OWN" "$(dirname "$PROGRAM")" "$(dirname "$CONFIG")" "$UNIT_DIR"; do
        real=$(realpath -m -- "$other")/
        if [[ $place == "$real"* || $real == "$place"* ]]; then
            die "Backups cannot go to $BACKUPS, because of $other: neither may be inside the other. Nothing was changed." \
                "Choose another place with --backup-dir."
        fi
    done
}

# Copies the new program to where it will be used, under another name, and lets it look at everything.
stage() {
    local reason
    install -m 0755 -o root -g root -- "$FILES/blood-source" "$STAGED" || die "Could not write to /usr/bin. Nothing was changed."
    sync -- "$STAGED"
    [ "$(version_of "$STAGED")" = "$VERSION" ] ||
        die "The program of this release does not run on this machine, or is not version $VERSION. Nothing was changed."
    SETTINGS=$(cd / && env -i "$STAGED" serve --check --json < /dev/null 2> "$WORK/said") ||
        die "Version $VERSION does not accept the settings in $CONFIG. Nothing was changed." "$(cat "$WORK/said")"
    DATA=$(setting data) || die "Could not find out where the data is. Nothing was changed."
    HAS_DATA=no
    if has_data "$DATA"; then HAS_DATA=yes; fi
    check_data
    check_backup_place

    if [ -n "$OLD_VERSION" ] && ! at_least "$VERSION" "$OLD_VERSION"; then
        die "Version $OLD_VERSION is installed, and this is the older version $VERSION. Nothing was changed." \
            "A server cannot go back by installing an older version over a newer one: docs/INSTALL.md says how it is done."
    fi
    if [ "$HAS_DATA" = yes ]; then
        getent passwd "$OWNER" > /dev/null || die "There is data in $DATA, but this machine has no user $OWNER. Nothing was changed." \
            "Create the user with the number that owns the data: stat -c %u $DATA"
        reason=$(as_owner "$STAGED" migrate --status 2>&1) ||
            die "Version $VERSION does not accept the data in $DATA. Nothing was changed." "$reason"
    fi
}

# --- Backups ---

# Makes a backup into BACKUPS and sets BACKUP to its place. Answers false if there is no whole one. No part
# of this script deletes a backup: "blood-source backup --keep" does that when somebody wants it.
back_up() { # program
    local said
    BACKUP=
    said=$(as_owner "$1" backup "$BACKUPS" --json) || return 1
    BACKUP=$(json_text path "$said") || return 1
    say "    $BACKUP"
}

make_backup_directory() {
    if [ ! -d "$BACKUPS" ]; then
        # Only this one directory is made: if the one above is missing, a disk may not be mounted.
        if [ "$BACKUPS" = /var/backups/blood-source ]; then install -d -m 0755 -o root -g root /var/backups; fi
        mkdir -m 0700 -- "$BACKUPS" || die "Could not create $BACKUPS. Nothing was upgraded."
    fi
    # Also if an earlier run was cut short between these two: still empty, and only root can open it.
    if [ ! -L "$BACKUPS" ] && [ "$(stat -c %u:%a -- "$BACKUPS")" = 0:700 ] && [ -z "$(ls -A -- "$BACKUPS")" ]; then
        chown -h "$OWNER:$OWNER" -- "$BACKUPS"
    fi
    as_owner test -w "$BACKUPS" || die "The user $OWNER cannot write to $BACKUPS. Nothing was upgraded."
}

# --- How far an upgrade came ---

# Written before the server stops and removed when the new version is ready. Only root can write here.
note_upgrade() { # backup
    printf 'from_version=%s\nfrom_sha=%s\nto_version=%s\nto_sha=%s\nprevious=%s\nbackup=%s\ndata=%s\ninstallation=%s\nearlier=%s\n' \
        "$OLD_VERSION" "$OLD_SHA" "$VERSION" "$NEW_SHA" "$PREVIOUS" "$1" "$DATA" "$(installation_in "$DATA")" "$EARLIER" > "$WORK/journal"
    place "$WORK/journal" "$JOURNAL" 0600
}
noted() { sed -n "s/^$1=//p" "$JOURNAL"; } # name

# Keeps the old program and its unit, for going back.
keep_old_program() {
    local name
    PREVIOUS=$OWN/previous/$OLD_VERSION-${OLD_SHA:0:12}
    install -d -m 0755 -o root -g root -- "$OWN" "$OWN/previous" "$PREVIOUS"
    place "$PROGRAM" "$PREVIOUS/blood-source" 0755
    for name in "${UNITS[@]}"; do
        # An earlier try from the same version can have kept one that is not there now.
        if [ -f "$UNIT_DIR/$name" ]; then place "$UNIT_DIR/$name" "$PREVIOUS/$name" 0644; else rm -f -- "${PREVIOUS:?}/$name"; fi
    done
}

# After an upgrade that worked, only the program from before it stays. This removes what keep_old_program made,
# file by file, and nothing else: whatever somebody put there stays.
forget_older_programs() { # the directory that stays
    local dir name file
    for dir in "$OWN"/previous/*; do
        name=${dir##*/}
        if [ "$dir" = "$1" ] || [ -L "$dir" ] || [ ! -d "$dir" ] || [[ ! $name =~ ^[0-9][0-9A-Za-z.+-]*-[0-9a-f]{12}$ ]]; then continue; fi
        file=$dir/blood-source
        # The program went in first and goes out last. Without it, the rest is not ours.
        if [ -L "$file" ] || [ ! -f "$file" ] || [ "$(sha_of "$file" | cut -c 1-12)" != "${name: -12}" ]; then continue; fi
        for name in "${UNITS[@]}"; do rm -f -- "${dir:?}/$name" "${dir:?}/.$name.new"; done
        rm -f -- "$file" "${dir:?}/.blood-source.new"
        rmdir -- "$dir" 2> /dev/null || warn "$dir has files that this script did not put there, so it stays."
    done
}

# An upgrade that was cut short can have left the server stopped. It comes back first, whatever
# happens next: with the old program if that is still in place, else with the new one, whose backup
# was made before it was put there.
pick_up() {
    [ -f "$JOURNAL" ] || return 0
    say "An upgrade from version $(noted from_version) to $(noted to_version) did not finish. Its last backup is $(noted backup)."
    if [ -f "$PROGRAM" ] && [ -n "$(unit_value FragmentPath)" ] && ! are_running; then
        # With other settings than then, it could start on an empty directory. Later checks say what is wrong.
        SETTINGS=$(cd / && env -i "$PROGRAM" serve --check --json 2> /dev/null) || return 0
        [ "$(setting data)" = "$(noted data)" ] && has_data "$(noted data)" || return 0
        step "Starting the server, which that upgrade left stopped"
        start_installed || true
    fi
}

# A path as a shell reads it. Most stay as they are.
quoted() { printf '%q' "$1"; }

how_to_go_back() {
    local from previous backup data away="" stamp name said then=() gone=()
    from=$(noted from_version) previous=$(noted previous) backup=$(noted backup) data=$(noted data)
    # The version before may have had fewer services. Those that it did not have go: it could not run them, and the next
    # upgrade would take them for its own.
    for name in "${UNITS[@]}"; do
        if [ "$name" = "${UNITS[0]}" ] || [ -f "$previous/$name" ]; then then+=("$name"); else gone+=("$UNIT_DIR/$name"); fi
    done
    say ""
    say "What is where:"
    say "  the new program        $PROGRAM, version $(noted to_version)"
    say "  the old program        $previous/blood-source, version $from"
    say "  your data              $data"
    say "  a backup of it         $backup"
    say "                         made after the old server had stopped, so it has everything up to then"
    if [ -n "$(noted earlier)" ]; then
        say ""
        say "Version $from never got ready here. Before it there was $(noted earlier)."
    fi
    say ""
    if said=$(as_owner "$previous/blood-source" migrate --status 2>&1); then
        say "The new version has not changed the database, so the old program can go on with it, and nothing is"
        say "lost. To go back:"
    elif [[ $said == *"is newer than this program"* ]]; then
        away=yes
        say "The new version has already updated the database, and the old program refuses it. Going back needs"
        say "the backup. Whatever anybody changed or pushed after the new version first answered is then missing,"
        say "so the commands below move the data away and do not delete it. To go back:"
    else
        away=yes
        say "The old program cannot use the data as it is now, and not because of an update. It says:"
        say ""
        say "  | ${said//$'\n'/$'\n'  | }"
        say ""
        say "Look for that cause first: if it can be corrected, run this script again. Going back does not need the"
        say "data as it is now, only the backup. The commands below move the data away and do not delete it. To go back:"
    fi
    say ""
    say "  ("
    say "  set -e"
    # The server cannot start at boot until the last line, because after a power cut in between it could start on an
    # empty directory. The data moves only after the backup is restored beside it.
    say "  systemctl disable --now $(unit_names "${UNITS[@]}")"
    stamp=$(date -u +%Y%m%dT%H%M%SZ)
    if [ -n "$away" ]; then
        say "  install -d -m 700 -o $OWNER -g $OWNER $(quoted "$data.restored-$stamp")"
        say "  runuser -u $OWNER -- $(quoted "$previous/blood-source") restore --data $(quoted "$data.restored-$stamp") $(quoted "$backup")"
        say "  mv -T $(quoted "$data") $(quoted "$data.moved-away-$stamp")"
        say "  mv -T $(quoted "$data.restored-$stamp") $(quoted "$data")"
    fi
    say "  install -m 755 $(quoted "$previous/blood-source") $PROGRAM"
    for name in "${then[@]}"; do
        if [ -f "$previous/$name" ]; then say "  install -m 644 $(quoted "$previous/$name") $UNIT_DIR/$name"; fi
    done
    if [ "${#gone[@]}" -gt 0 ]; then say "  rm -f ${gone[*]}"; fi
    say "  systemctl daemon-reload"
    say "  systemctl enable --now $(unit_names "${then[@]}")"
    say "  )"
    say ""
    say "Paste all of it at once, as root. It stops at the first command that fails. Then the server is stopped and does"
    say "not start at boot either, until the last line has run."
    say "To try the new version again, after correcting the cause: systemctl restart $(unit_names "${UNITS[@]}")"
}

# --- Putting things in place ---

make_users() {
    local shell
    shell=$(command -v nologin || echo /sbin/nologin)
    if ! getent passwd "$OWNER" > /dev/null; then
        step "Creating the user $OWNER"
        useradd --system --user-group --home-dir /var/lib/blood-source --no-create-home --shell "$shell" "$OWNER"
    fi
    if ! getent passwd "$WORKER_OWNER" > /dev/null; then
        step "Creating the user $WORKER_OWNER"
        useradd --system --user-group --home-dir / --no-create-home --shell "$shell" "$WORKER_OWNER"
    fi
    # The server gives files to the group of the worker, which only a member of it can.
    if [[ " $(id -nG "$OWNER") " != *" $(id -gn "$WORKER_OWNER") "* ]]; then usermod -aG "$(id -gn "$WORKER_OWNER")" "$OWNER"; fi
}

make_config() {
    if [ -e "$CONFIG" ]; then
        [ -z "$PUBLIC_URL" ] || warn "$CONFIG is there already and stays as it is, so --public-url has no effect. Set public_url there."
        return
    fi
    step "Writing $CONFIG"
    cp -- "$FILES/config.toml" "$WORK/config.toml"
    if [ -n "$PUBLIC_URL" ]; then sed -i "s|^#public_url = .*|public_url = \"$PUBLIC_URL\"|" "$WORK/config.toml"; fi
    install -d -m 0755 -o root -g root /etc/blood-source
    # A name that was not there before, so that this never takes the place of a file.
    install -m 0640 -o root -g "$OWNER" -- "$WORK/config.toml" "$CONFIG.new"
    sync -- "$CONFIG.new"
    mv -nT -- "$CONFIG.new" "$CONFIG"
    sync -- /etc/blood-source
}

# The unit of the worker names the data directory and places in it. If that is another one, it needs them as well.
name_places_for_worker() {
    local place=$DATA name=$WORKER quote='"' whole word
    if [ "$place" = /var/lib/blood-source ] || [ ! -f "$FILES/$name" ]; then return; fi
    # In a command, a dollar begins a variable, and a colon is nothing.
    word=${place//\\/\\\\} word=${word//%/%%} word=${word//\"/\\\"} word=${word//\$/\$\$}
    # systemd takes the quotes off, and then reads a path that ends at a colon.
    place=${place//\\/\\\\} place=${place//:/\\:} place=${place//%/%%}
    if [[ $place == *\"* ]]; then quote=\' place=${place//\"/\\\"}; fi
    # The first line loses a backslash more.
    whole=${place//\\\\/\\\\\\\\}
    cp -- "$FILES/$name" "$WORK/$name"
    {
        echo
        echo "# From install.sh, for \"data\" in $CONFIG. Every run of it writes these lines again."
        echo "[Service]"
        # The empty ones take away those for /var/lib/blood-source. The second does so for both kinds.
        printf 'ExecStart=\nExecStart=%s --data %s worker\n' "$PROGRAM" "\"$word\""
        printf 'TemporaryFileSystem=\nTemporaryFileSystem=%s\n' "$quote$whole:ro$quote"
        printf 'BindPaths=\nBindPaths=%s\n' "$quote$place/work/results$quote"
        printf 'BindReadOnlyPaths=%s\n' "$quote$place/work$quote" "$quote$place/repositories$quote"
    } >> "$WORK/$name"
    mv -fT -- "$WORK/$name" "$FILES/$name"
}

put_units() {
    local name
    UNITS_CHANGED=no
    name_places_for_worker
    for name in "${UNITS[@]}"; do
        if [ ! -f "$UNIT_DIR/$name" ] || [ "$(sha_of "$FILES/$name")" != "$(sha_of "$UNIT_DIR/$name")" ]; then
            place "$FILES/$name" "$UNIT_DIR/$name" 0644
            UNITS_CHANGED=yes
        fi
    done
    systemctl daemon-reload
}

# Whether the settings still lead to the data that was looked at. Minutes can have passed since, and the next start
# uses what is there now. If not, REASON says what is different.
settings_are_the_same() {
    local checked=$SETTINGS
    systemctl daemon-reload
    unit_is_fine || return 1
    if SETTINGS=$(cd / && env -i "$STAGED" serve --check --json < /dev/null 2> "$WORK/said") && [ "$(setting data)" = "$DATA" ]; then
        if [ "$HAS_DATA" = no ] || has_data "$DATA"; then return 0; fi
        REASON="The data is not in $DATA any more."
        return 1
    fi
    SETTINGS=$checked REASON="$CONFIG is not as it was." ADVICE=$(cat "$WORK/said")
    return 1
}

# Right before the new program takes its place. If something changed, nothing starts: the wrong settings could make
# a new, empty server that people then push to.
check_again() {
    local name
    if settings_are_the_same; then return 0; fi
    BRING_BACK=no
    # Also the worker: it could be the wrong data for it, too.
    stop_all || warn "The worker did not stop."
    if [ -n "$PREVIOUS" ]; then
        for name in "${UNITS[@]}"; do
            # One that the version before did not have goes away again.
            if [ -f "$PREVIOUS/$name" ]; then place "$PREVIOUS/$name" "$UNIT_DIR/$name" 0644; else rm -f -- "$UNIT_DIR/$name"; fi
        done
        systemctl daemon-reload
    fi
    die "The settings changed while this ran, so nothing was upgraded. $REASON" ${ADVICE:+"$ADVICE"} \
        "The server is stopped, because with these settings it could start with the wrong data. Correct them, then run this script again."
}

put_program() {
    mv -fT -- "$STAGED" "$PROGRAM"
    sync -- /usr/bin
    if have restorecon; then restorecon -- "$PROGRAM" || warn "SELinux: restorecon failed for $PROGRAM"; fi
}

# --- Starting ---

this_start() { journalctl --quiet --no-pager --output cat "_SYSTEMD_INVOCATION_ID=$(unit_value InvocationID)" 2> /dev/null || true; }

# The address where this start listens, to ask it from here. The log has the truth, also for port 0.
address() {
    local found
    found=$(this_start | sed -nE 's/.*listening.*address("?[=:]"?)([][0-9a-f.:]+:[0-9]+).*/\2/p' | tail -n 1)
    [ -n "$found" ] || found=$(setting http.listen) || return 1
    case $found in
        0.0.0.0:*) found=127.0.0.1:${found##*:} ;;
        '[::]:'*) found="[::1]:${found##*:}" ;;
    esac
    printf '%s\n' "$found"
}

is_ready() {
    local where
    is_running && where=$(address) &&
        curl -q --globoff --fail --silent --noproxy '*' --max-time 5 --output /dev/null -- "http://$where/readyz"
}

wait_until_ready() {
    local end=$((SECONDS + WAIT)) state
    while ! is_ready; do
        state=$(unit_value ActiveState)
        # One failure can be bad luck. Three are not.
        if [ "$state" = failed ] || [ "$(unit_value NRestarts)" -ge 3 ]; then return 1; fi
        [ "$SECONDS" -lt "$end" ] || return 1
        sleep 0.2
    done
}

start() {
    step "Starting the server"
    systemctl enable --quiet "${UNITS[@]}"
    systemctl reset-failed "${UNITS[@]}" 2> /dev/null || true
    systemctl start "${UNITS[0]}" || true
    at started
    if wait_until_ready; then
        # The server does everything without the others, too, so they are no reason to say that this failed.
        # A worker that systemd starts just now can still be waiting for its directories.
        if ! { start_installed && are_running; } && ! { sleep 1; start_installed && are_running; }; then
            warn "The server is ready, but $(unit_names "${UNITS[@]:1}") is not running. What it is for has to wait until it does. Check: journalctl -u $(unit_names "${UNITS[@]:1}")"
        fi
        return
    fi
    printf 'error: Version %s is installed, but it is not ready after %s seconds.\n' "$VERSION" "$WAIT" >&2
    say "The end of its log (journalctl -u blood-source):"
    journalctl --quiet --no-pager --output cat --unit blood-source.service --lines 15 2> /dev/null | sed 's/^/  | /' || true
    if is_running; then
        say ""
        say "It still runs. After an upgrade a big database can take longer: then wait, and look at the log."
    fi
    if [ -f "$JOURNAL" ]; then how_to_go_back; fi
    say ""
    say "After correcting the cause you can also run this script again."
    exit 1
}

# --- The next step ---

# The address of the page that creates the first administrator. The server writes it to its log at every
# start, until there is an account.
setup_link() {
    local found
    found=$(this_start | sed -nE 's|.*url"?[=:]"?(https?://[^ "]+/setup#[0-9A-Z-]+).*|\1|p' | tail -n 1)
    [ -n "$found" ] && printf '%s\n' "$found"
}

next_step() {
    local link="" where
    where=$(address)
    # The log can be a moment behind the server.
    for _ in 1 2 3 4 5 6 7 8 9 10; do
        if link=$(setup_link) || [ "$FRESH" = no ]; then break; fi
        sleep 0.2
    done
    say ""
    say "Blood Source $VERSION runs at http://$where"
    if [ -n "$link" ]; then
        say ""
        say "Open this to create the first administrator. The link works once, and only you should see it:"
        say ""
        say "  $link"
    elif [ "$FRESH" = yes ]; then
        say ""
        say "The log of the server says how to create the first administrator:"
        say ""
        say "  journalctl -u blood-source"
    fi
    if [[ $link == "http://$where/"* ]] && [[ $where == 127.* || $where == '[::1]'* ]]; then
        say ""
        say "It answers on this machine only. If you sit at another one, run this there first, and the link works:"
        say ""
        say "  ssh -L ${where##*:}:$where $(uname -n)"
    fi
    say ""
    say "Settings   $CONFIG"
    say "Data       $DATA"
    say "Log        journalctl -u blood-source"
    say "Next       HTTPS, Git over SSH and backups: docs/INSTALL.md in $REPOSITORY"
}

# --- Install and upgrade ---

install_or_upgrade() {
    step "Checking this machine"
    check_machine
    take_lock
    recover_ssh "Taking back a setup of Git over SSH that did not finish" || die "Correct that first, then run this again. Nothing else was changed."
    look_around
    pick_up
    step "Getting the release"
    fetch_release
    at fetched
    step "Checking the new version against this machine"
    stage
    at staged

    FRESH=no
    if [ "$OLD_SHA" = "$NEW_SHA" ]; then
        say "    version $VERSION is installed already"
        rm -f -- "$STAGED"
        same_version
    elif [ -n "$OLD_SHA" ] || [ "$HAS_DATA" = yes ]; then
        upgrade
    else
        FRESH=yes
        make_users
        at user
        make_config
        at config
        put_units
        at unit
        step "Installing $PROGRAM"
        put_program
        at swapped
        start
    fi
    at ready
    if [ -f "$JOURNAL" ]; then
        forget_older_programs "$(noted previous)"
        rm -f -- "$JOURNAL"
    fi
    if [ "$WITH_SSH" = yes ]; then set_up_ssh; fi
    next_step
}

# Finishes whatever an earlier run did not, and restarts only if there is a reason.
same_version() {
    [ "$HAS_DATA" = yes ] || FRESH=yes
    make_users
    make_config
    put_units
    if is_running; then
        # A process whose file is gone was started from the program before this one.
        if [ "$UNITS_CHANGED" = yes ] || [[ $(readlink "/proc/$(unit_value MainPID)/exe") == *' (deleted)' ]]; then
            step "Stopping the server, because its unit or program changed"
            # A worker of the same version would go on with its old unit.
            stop_all || die "The server did not stop."
        elif is_ready && are_running; then
            return
        fi
    fi
    start
}

upgrade() {
    local with=$PROGRAM earlier
    # If the installed version never got ready, the one before it is what somebody may want back.
    if [ -f "$JOURNAL" ] && [ "$(noted to_sha)" = "$OLD_SHA" ]; then
        EARLIER="version $(noted from_version) in $(noted previous), with its backup $(noted backup)"
        # Several in a row that never got ready: the last one that did is what counts.
        earlier=$(noted earlier)
        if [ -n "$earlier" ]; then EARLIER=$earlier; fi
    fi
    make_users
    make_config
    if [ -n "$OLD_SHA" ]; then
        step "Upgrading version $OLD_VERSION to $VERSION"
    else
        step "There is data in $DATA but no program. Version $VERSION takes it over"
        with=$STAGED
    fi
    if [ "$HAS_DATA" = yes ]; then
        make_backup_directory
        step "Making a backup, while the server runs"
        back_up "$with" || die "There is no good backup, so nothing was upgraded. The server was not touched." \
            "The lines above say why. Afterwards run this script again."
        at backup
        step "Checking the backup"
        as_owner "$with" backup verify "$BACKUP" > "$WORK/said" 2>&1 ||
            die "The backup is not good, so nothing was upgraded. The server was not touched." "$(cat "$WORK/said")"
        at verified
    fi
    if [ -n "$OLD_SHA" ]; then
        keep_old_program
        # A first start that was cut short leaves a program without data, and nothing to go back to.
        if [ "$HAS_DATA" = yes ]; then note_upgrade "$BACKUP"; fi
    fi
    at kept
    settings_are_the_same || die "The settings changed while this ran, so nothing was upgraded. The server was not touched. $REASON" ${ADVICE:+"$ADVICE"}

    step "Stopping the server"
    if [ -n "$(unit_value FragmentPath)" ]; then
        BRING_BACK=yes
        # Also the worker: until now it may have been the same user as the server. What it was doing begins again.
        stop_all || die "The server did not stop."
    fi
    at stopped
    if [ "$HAS_DATA" = yes ]; then
        step "Making a second backup, with what changed since the first"
        back_up "$with" || die "The second backup failed, so nothing was upgraded." "The lines above say why. Afterwards run this script again."
    fi
    at stopped-backup

    step "Installing $PROGRAM"
    put_units
    at unit
    check_again
    # Only now is it sure that this backup is of the right data.
    if [ "$HAS_DATA" = yes ] && [ -n "$OLD_SHA" ]; then note_upgrade "$BACKUP"; fi
    put_program
    BRING_BACK=no
    at swapped
    start
}

# --- Git over SSH ---

put_config() { # from
    install -m 0640 -o root -g "$OWNER" -- "$1" "$CONFIG.new" &&
        sync -- "$CONFIG.new" &&
        mv -fT -- "$CONFIG.new" "$CONFIG" &&
        sync -- "$(dirname "$CONFIG")"
}

# The configuration in a file, with the socket for sshd.
with_socket() { # file
    cat -- "$1"
    printf '\n[ssh]\n# Through this socket, sshd asks whose key it is: docs/SSH.md\nsocket = "/run/blood-source/ssh.sock"\n'
}

# Whether somebody listens at the socket. The server may refuse to talk to root; only "nobody there" counts.
is_offered() { # socket
    local code=0
    [ -S "$1" ] || return 1
    curl -q --globoff --silent --max-time 5 --output /dev/null --unix-socket "$1" http://localhost/ 2> /dev/null || code=$?
    [ "$code" -ne 7 ]
}

sshd_service() { if [ "$(systemctl show --property LoadState --value sshd.service)" = loaded ]; then echo sshd; else echo ssh; fi; }

# With a socket of systemd in front, sshd may not run now, and reads its settings when it starts. An sshd that is
# told to read settings with a mistake ends, so nothing here tells it without asking first.
reload_sshd() {
    local service
    sshd -t || return 1
    service=$(sshd_service)
    if systemctl is-active --quiet "$service.service"; then systemctl reload "$service.service"; fi
}

# Whether the settings of sshd are as they were before --ssh, after putting them back if they are not.
put_back_snippet() {
    if [ ! -s "$SSHD_BEFORE" ]; then
        rm -f -- "$SSHD_SNIPPET" && sync -- "$(dirname "$SSHD_SNIPPET")" && [ ! -e "$SSHD_SNIPPET" ]
    elif [ ! -f "$SSHD_SNIPPET" ] || [ "$(sha_of "$SSHD_BEFORE")" != "$(sha_of "$SSHD_SNIPPET")" ]; then
        place "$SSHD_BEFORE" "$SSHD_SNIPPET" 0644 && [ "$(sha_of "$SSHD_BEFORE")" = "$(sha_of "$SSHD_SNIPPET")" ]
    fi
}

# Puts back what --ssh changed, if it did not get to its end. This runs at once when the script fails or is
# told to stop, and first of all in the next run if it was killed: an sshd with settings that it refuses goes on
# until it restarts, and then nobody can log in any more. What was saved goes only when all is well again. If that
# does not work, this fails, and the next run tries again.
recover_ssh() { # what to say
    [ -e "$SSHD_BEFORE" ] || [ -e "$CONFIG_BEFORE" ] || return 0
    step "$1"
    if [ -e "$SSHD_BEFORE" ]; then
        if ! put_back_snippet; then
            warn "$SSHD_SNIPPET could not be put back as it was. Do not restart sshd before that is done, or nobody can log in. What was there is in $SSHD_BEFORE; if that is empty, there was no such file."
            return 1
        fi
        if have sshd && ! reload_sshd; then
            warn "The settings of sshd have a mistake that is not from Blood Source, or sshd could not read them again. Correct that before sshd restarts, or nobody can log in: sshd -t"
            return 1
        fi
        rm -f -- "$SSHD_BEFORE" || return 1
    fi
    if [ -e "$CONFIG_BEFORE" ]; then
        # Not if somebody has changed it since.
        if [ -f "$CONFIG" ] && [ "$(with_socket "$CONFIG_BEFORE" | sha256sum)" = "$(sha256sum < "$CONFIG")" ] && ! put_config "$CONFIG_BEFORE"; then
            warn "$CONFIG could not be put back as it was. That is in $CONFIG_BEFORE."
            return 1
        fi
        rm -f -- "$CONFIG_BEFORE" || return 1
    fi
    rmdir --ignore-fail-on-non-empty -- "$OWN"
}

set_up_ssh() {
    local socket user
    step "Setting up Git over SSH"
    [ -f "$FILES/sshd/40-blood-source.conf" ] || die "This release has no settings for sshd."
    ssh_refused() { die "$1" "Blood Source itself is installed and runs. Git over SSH was not set up." "${@:2}"; }
    sshd -t || ssh_refused "The settings of sshd on this machine have a mistake already. Correct that first."

    # A user git that belongs to something else, such as another forge, would stop working there.
    if user=$(getent passwd git); then
        [[ $user == *:/:/bin/sh ]] || ssh_refused "This machine has a user git already, and not one of Blood Source: $user" \
            "docs/SSH.md says how to use another name."
    else
        useradd --system --user-group --home-dir / --no-create-home --shell /bin/sh git
    fi

    if ! socket=$(setting ssh.socket) || [ "$socket" = "(not set)" ]; then
        ! grep -qE '^[[:space:]]*\[?[[:space:]]*"?ssh"?[[:space:]]*[].=]' "$CONFIG" ||
            ssh_refused "$CONFIG has settings for ssh, but no socket." 'Add this line to its table [ssh], then run this again: socket = "/run/blood-source/ssh.sock"'
        with_socket "$CONFIG" > "$WORK/with-ssh.toml"
        env -i "$PROGRAM" serve --check --config "$WORK/with-ssh.toml" > /dev/null || ssh_refused "The new settings would not be accepted."
        install -d -m 0755 -o root -g root -- "$OWN"
        place "$CONFIG" "$CONFIG_BEFORE" 0600
        put_config "$WORK/with-ssh.toml"
        socket=/run/blood-source/ssh.sock
        at ssh-written
    fi
    # The settings can have a socket that the server has not read yet.
    if ! is_offered "$socket"; then
        systemctl reset-failed "${UNITS[0]}" 2> /dev/null || true
        if ! systemctl restart "${UNITS[0]}" || ! wait_until_ready; then
            if [ -e "$CONFIG_BEFORE" ]; then
                recover_ssh "Putting $CONFIG back as it was" || exit 1
                systemctl reset-failed "${UNITS[0]}" 2> /dev/null || true
                systemctl restart "${UNITS[0]}" || true
            fi
            ssh_refused "The server does not start with a socket for sshd. Look at: journalctl -u blood-source"
        fi
        is_offered "$socket" || ssh_refused "The server runs, but nobody listens at $socket, which $CONFIG names. Look at: journalctl -u blood-source"
    fi
    rm -f -- "$CONFIG_BEFORE"
    at ssh-config
    [ "$(setting ssh.user)" = git ] || ssh_refused "ssh.user in $CONFIG is not git. docs/SSH.md says how to set that up by hand."

    if have getenforce && [ "$(getenforce)" = Enforcing ]; then
        say "    loading the policy for SELinux"
        semodule -i "$FILES/selinux/blood-source.cil"
        systemctl restart "${UNITS[0]}"
        wait_until_ready || ssh_refused "The server is not ready after a restart. Look at: journalctl -u blood-source"
    fi

    sed "s|/run/blood-source/ssh\.sock|$socket|" "$FILES/sshd/40-blood-source.conf" > "$WORK/snippet"
    # First beside the real settings, so that sshd never has a mistake of ours in them, not even for a moment.
    mkdir -- "$WORK/sshd_config.d"
    find /etc/ssh/sshd_config.d -maxdepth 1 -name '*.conf' -exec cp -- {} "$WORK/sshd_config.d/" \; 2> /dev/null || true
    cp -- "$WORK/snippet" "$WORK/sshd_config.d/$(basename "$SSHD_SNIPPET")"
    sed "s|/etc/ssh/sshd_config\.d/|$WORK/sshd_config.d/|g" /etc/ssh/sshd_config > "$WORK/sshd_config"
    sshd -t -f "$WORK/sshd_config" || ssh_refused "sshd would not accept the new settings, so they were not put in place. It runs as before."

    install -d -m 0755 -o root -g root "$(dirname "$SSHD_SNIPPET")" "$OWN"
    if [ -e "$SSHD_SNIPPET" ]; then cp -- "$SSHD_SNIPPET" "$WORK/snippet.before"; else : > "$WORK/snippet.before"; fi
    place "$WORK/snippet.before" "$SSHD_BEFORE" 0600
    place "$WORK/snippet" "$SSHD_SNIPPET" 0644
    at snippet
    if ! sshd -t; then
        recover_ssh "Putting the settings of sshd back" || exit 1
        ssh_refused "sshd does not accept the new settings, so they were removed again. It runs as before."
    fi
    if ! sshd -T -C user=git,host=localhost,addr=127.0.0.1 | grep -F "authorizedkeyscommand $PROGRAM ssh keys" > /dev/null; then
        recover_ssh "Putting the settings of sshd back" || exit 1
        ssh_refused "sshd does not read $SSHD_SNIPPET, so it was removed again. It runs as before." \
            "/etc/ssh/sshd_config has to have this line near its top: Include /etc/ssh/sshd_config.d/*.conf"
    fi
    reload_sshd
    rm -f -- "$SSHD_BEFORE"
    rmdir --ignore-fail-on-non-empty -- "$OWN"
    say "    sshd asks Blood Source about the keys of the user git, and nothing changed for anybody else."
    say "    Before you close this session, log in with a second one."
}

# --- Uninstall ---

uninstall() {
    local data=/var/lib/blood-source said name
    take_lock
    recover_ssh "Taking back a setup of Git over SSH that did not finish" || die "Correct that first, then run this again. Nothing else was changed."
    if [ -f "$PROGRAM" ] && said=$(cd / && env -i "$PROGRAM" serve --check --json 2> /dev/null); then
        SETTINGS=$said
        data=$(setting data) || data=/var/lib/blood-source
    fi
    if [ -e "$SSHD_SNIPPET" ]; then
        step "Removing the settings of sshd for Git"
        rm -f -- "$SSHD_SNIPPET"
        if ! have sshd || ! sshd -t; then
            warn "sshd was not told, because its settings have a mistake. It has nothing to do with Blood Source."
        else
            reload_sshd
        fi
    fi
    if [ -n "$(unit_value FragmentPath)" ]; then
        step "Stopping the server"
        stop_all || die "The server did not stop. Nothing else was removed."
        for name in "${UNITS[@]}"; do
            if [ -f "$UNIT_DIR/$name" ]; then systemctl disable --quiet "$name"; fi
        done
        # Or systemd remembers one that failed, also without its unit.
        systemctl reset-failed "${UNITS[@]}" 2> /dev/null || true
    fi
    step "Removing the program and its service"
    rm -f -- "${UNITS[@]/#/$UNIT_DIR/}" "$STAGED" "$PROGRAM" "$JOURNAL"
    if [ -d "$OWN/previous" ]; then forget_older_programs none; rmdir --ignore-fail-on-non-empty -- "$OWN/previous"; fi
    if [ -d "$OWN" ]; then rmdir --ignore-fail-on-non-empty -- "$OWN"; fi
    systemctl daemon-reload
    if have semodule && semodule -l 2> /dev/null | grep -x blood-source > /dev/null; then semodule -r blood-source; fi

    say ""
    say "Blood Source is removed. This is still here, and nothing in it was changed:"
    if [ -d "$data" ]; then say "  data       $data"; fi
    if [ -d "$BACKUPS" ]; then say "  backups    $BACKUPS"; fi
    if [ -d "$OWN" ]; then say "  other      $OWN, with files that this script did not make"; fi
    if [ -d /etc/blood-source ]; then say "  settings   /etc/blood-source"; fi
    if [ -e /etc/systemd/system/blood-source.service ]; then say "  your unit  /etc/systemd/system/blood-source.service"; fi
    say "  users      $OWNER, who owns the data$(! getent passwd "$WORKER_OWNER" > /dev/null || echo ", $WORKER_OWNER")$(! getent passwd git > /dev/null || echo ", git")"
    say ""
    say "Installing it again finds all of that. No option of this script deletes it. If you are sure that nobody"
    say "needs it any more, look at each of these places, then delete them and the users yourself with rm and userdel."
}

# --- Binary only ---

has_server_unit() {
    local u
    for u in /usr/lib/systemd/system/blood-source.service /lib/systemd/system/blood-source.service \
        /etc/systemd/system/blood-source.service /run/systemd/system/blood-source.service; do
        if [ -e "$u" ] || [ -L "$u" ]; then return 0; fi
    done
    return 1
}

# Refuses overwriting or removing /usr/bin/blood-source on a systemd-managed server without backups.
refuse_managed_server_target() { # target_path
    local target=$1 real_target real_program id_target id_program
    real_target=$(realpath -m -- "$target") || die "Cannot resolve $target."
    if [[ $real_target == */program/blood-source ]] && [ -f "${real_target%/program/blood-source}/made-by-blood-source-runner-setup" ]; then
        die "$target belongs to a runner. Use --runner instead of --binary. Nothing was changed."
    fi
    if [[ $real_target =~ ^/var/lib/([a-z][a-z0-9-]{0,30})/program/blood-source$ ]]; then
        local name=${BASH_REMATCH[1]}
        if [ "$name" = blood-source-runner ] || [ -e "/etc/$name/setup.json" ] || [ -L "/etc/$name/setup.json" ]; then
            die "$target belongs to a runner. Use --runner instead of --binary. Nothing was changed."
        fi
    fi
    has_server_unit || return 0
    real_program=$(realpath -m -- "$PROGRAM" 2> /dev/null) || real_program=$PROGRAM
    if [ "$real_target" = "$real_program" ]; then
        die "$target is the systemd-managed Blood Source server ($PROGRAM). Nothing was changed." \
            "Upgrade or remove the server without --binary so backups are taken: sudo bash install.sh"
    fi
    if [ -e "$target" ] && [ -e "$PROGRAM" ]; then
        id_target=$(stat -L -c %d:%i -- "$target" 2> /dev/null) || id_target=""
        id_program=$(stat -L -c %d:%i -- "$PROGRAM" 2> /dev/null) || id_program=""
        if [ -n "$id_target" ] && [ "$id_target" = "$id_program" ]; then
            die "$target is the same file as the systemd-managed server ($PROGRAM). Nothing was changed." \
                "Upgrade or remove the server without --binary so backups are taken: sudo bash install.sh"
        fi
    fi
}

# Only trust a program or a staging directory whose name and contents other users cannot change.
# A sticky directory such as /tmp is suitable above a private directory, not for staging itself.
check_path() {
    local path=$1 owner mode
    while [ "$path" != / ]; do
        [ ! -L "$path" ] || die "$path is a symbolic link. Nothing was changed."
        if [ -e "$path" ]; then
            read -r owner mode < <(stat -c '%u %a' -- "$path")
            if (( (owner != 0 && owner != EUID) || ((8#$mode & 022) && !(8#$mode & 01000)) )) ||
                { [ "$path" = "$1" ] && (( 8#$mode & 022 )); }; then
                die "Another user can change $path. Nothing was changed."
            fi
        fi
        path=$(dirname -- "$path")
    done
}

check_installed_version() {
    local installed=$1 previous
    [ -e "$installed" ] || return 0
    check_path "$installed"
    [ -f "$installed" ] || die "$installed is not a regular file. Nothing was changed."
    previous=$(version_of "$installed") || die "Cannot read the installed version at $installed. Nothing was changed."
    if ! at_least "$VERSION" "$previous"; then
        [ "$requested_version" = "$VERSION" ] ||
            die "Version $previous is installed, and $VERSION is older. Nothing was changed." "To install it explicitly, pass --version $VERSION."
        warn "Installing the older version $VERSION over $previous."
    fi
}

check_bin_dir() {
    local probe=$BIN_DIR target=${BIN_DIR%/}/blood-source
    if [ -e "$BIN_DIR" ] && [ ! -d "$BIN_DIR" ]; then
        die "$BIN_DIR exists and is not a directory. Nothing was changed."
    fi
    if [ -L "$target" ] || { [ -e "$target" ] && [ ! -f "$target" ]; }; then
        die "$target exists and is not a regular file. Nothing was changed."
    fi
    refuse_managed_server_target "$target"
    check_path "$BIN_DIR"
    while [ ! -e "$probe" ] && [ "$probe" != / ]; do
        probe=$(dirname -- "$probe")
    done
    if [ ! -d "$probe" ] || [ ! -w "$probe" ]; then
        die "You cannot write to $BIN_DIR. Nothing was changed." \
            "Choose another directory with --dir DIR, or run this with sudo."
    fi
}

# The directory is private to the installer or root. Create exclusively, and open an existing
# regular file without writing to it. Never remove the lock while another process could use it.
open_lock() {
    local lock=$1
    check_path "$(dirname -- "$lock")"
    if [ ! -e "$lock" ] && [ ! -L "$lock" ]; then
        (umask 077; set -C; : > "$lock") 2>/dev/null || [ -f "$lock" ] || die "Cannot create $lock."
    fi
    check_path "$lock"
    [ -f "$lock" ] && [ "$(stat -c '%u:%h' -- "$lock")" = "$EUID:1" ] || die "Cannot lock $lock. Nothing was changed."
    exec 8< "$lock"
    [ ! -L "$lock" ] && [ "$lock" -ef /proc/self/fd/8 ] || die "Cannot lock $lock. Nothing was changed."
}

lock_installation() {
    open_lock "$1"
    flock -n 0 <&8 8<&- || die "Another installation or update is busy ($1). Wait for it to finish."
}

install_binary() {
    local target=${BIN_DIR%/}/blood-source
    resolve_fetch_mode
    step "Checking this machine"
    check_binary_machine
    check_bin_dir
    mkdir -p -- "$BIN_DIR" || die "Could not create $BIN_DIR. Nothing was changed."
    check_path "$BIN_DIR"
    lock_installation "$target.update.lock"
    put_binary "$target" 8<&-
}

put_binary() {
    local target=$1
    step "Getting Blood Source"
    acquire_binary no "$target"
    step "Installing $target"
    BIN_STAGED=$(mktemp -- "${BIN_DIR%/}/.blood-source.new.XXXXXXXXXX") ||
        die "Could not create a temporary file in $BIN_DIR. Nothing was changed."
    if ! { install -m 0755 -- "$BIN" "$BIN_STAGED" &&
        sync -- "$BIN_STAGED" &&
        mv -fT -- "$BIN_STAGED" "$target" &&
        sync -- "$BIN_DIR"; }; then
        rm -f -- "$BIN_STAGED"
        BIN_STAGED=""
        die "Could not install $target. Nothing was changed."
    fi
    BIN_STAGED=""
    if [ "$(id -u)" -eq 0 ] && have restorecon; then
        restorecon -- "$target" || warn "SELinux: restorecon failed for $target"
    fi
    say ""
    say "Installed Blood Source $VERSION at $target"
    case :$ORIG_PATH: in
        *:"$BIN_DIR":*) ;;
        *)
            say ""
            say "$BIN_DIR is not in your PATH. Add it to your shell profile:"
            say ""
            say "  export PATH=\"$BIN_DIR:\$PATH\""
            ;;
    esac
}

uninstall_binary() {
    local target=${BIN_DIR%/}/blood-source
    if [ ! -e "$target" ] && [ ! -L "$target" ]; then
        say "Blood Source is not installed at $target."
        return 0
    fi
    if [ -L "$target" ] || [ ! -f "$target" ]; then
        die "$target is not a regular file. Nothing was changed."
    fi
    refuse_managed_server_target "$target"
    check_path "$BIN_DIR"
    lock_installation "$target.update.lock"
    rm -f -- "$target" 8<&- || die "Could not remove $target."
    sync -- "$BIN_DIR" 8<&- || true
    say "Removed $target."
}

# --- Runner ---

run_interactive() {
    local status=0
    if [ "$STDIN_WAS_TTY" = yes ]; then
        "$@" || status=$?
    elif [ "$RUNNER_YES" = no ] && ( : < /dev/tty ) 2> /dev/null; then
        "$@" < /dev/tty || status=$?
    else
        "$@" < /dev/null || status=$?
    fi
    return "$status"
}

# Only the record in /etc can tell us to run an installed copy elsewhere.
# In particular, never execute a file found under a proposed --data-dir.
runner_program() {
    local name=${RUNNER_AS_NAME:-blood-source-runner} mark data part here='' storage_id='' pending='' record='' sign disk
    local -a parts
    mark=/etc/$name/setup.json
    check_path "/etc/$name"
    check_path "$mark"
    data=
    if [ -f "$mark" ]; then
        record=$(head -c 65536 < "$mark")
        data=$(json_text data_dir "$record") || data=
        storage_id=$(json_text storage_id "$record") || storage_id=
        pending=$(json_text pending_id "$record") || pending=
    fi
    data=${data:-/var/lib/$name}
    [[ $data =~ ^(/[a-zA-Z0-9_][a-zA-Z0-9_.-]*)+$ ]] || die "Invalid data directory in $mark."
    IFS=/ read -ra parts <<< "${data#/}/program/blood-source"
    for part in "${parts[@]}"; do
        here=$here/$part
        check_path "$here"
        if [ "$here" = "$data" ] && [ -n "$record" ]; then
            sign=$data/made-by-blood-source-runner-setup
            if [[ -n $storage_id || ( -n $pending && ( -e $sign || -L $sign || $record == *'"is_done":true'* ) ) ]]; then
                local id=${storage_id:-$pending} missing="The recorded storage at $data is missing. Mount it before continuing."
                [[ $id =~ ^[0-9a-f]{32}$ && ! -L $sign && -f $sign ]] || die "$missing"
                check_path "$sign"
                local marker
                marker=$(< "$sign")
                if [ "$marker" != "Made by blood-source runner setup $id" ]; then
                    [ -z "$storage_id" ] && [ "$marker" = "Made by blood-source runner setup" ] || die "$missing"
                fi
            fi
            if [[ $record == *'"is_done":true'* ]]; then
                for disk in "$data/home.disk" "$data/state.disk"; do
                    [ ! -L "$disk" ] && [ -f "$disk" ] || die "The recorded disk at $disk is missing. Mount it before continuing."
                done
            fi
        fi
    done
    printf '%s\n' "$here"
}

install_runner() {
    local args=(runner setup) net status=0
    resolve_fetch_mode
    step "Checking this machine"
    check_binary_machine
    local name=${RUNNER_AS_NAME:-blood-source-runner}
    lock_installation "/run/blood-source-update-$name.lock"
    step "Getting Blood Source"
    local installed
    installed=$(runner_program 8<&-)
    acquire_binary yes "$installed" 8<&-
    [ -z "$SERVER_URL" ] || args+=(--server "$SERVER_URL")
    [ -z "$CODE_WORK_FILE" ] || args+=(--code-file "$CODE_WORK_FILE")
    [ -z "$RUNNER_NAME" ] || args+=(--name "$RUNNER_NAME")
    [ -z "$RUNNER_DATA_DIR" ] || args+=(--data-dir "$RUNNER_DATA_DIR")
    [ -z "$RUNNER_DISK" ] || args+=(--disk "$RUNNER_DISK")
    [ -z "$RUNNER_MEMORY" ] || args+=(--memory "$RUNNER_MEMORY")
    [ -z "$RUNNER_CPUS" ] || args+=(--cpus "$RUNNER_CPUS")
    [ -z "$RUNNER_JOBS" ] || args+=(--jobs "$RUNNER_JOBS")
    for net in "${RUNNER_REFUSE[@]}"; do args+=(--refuse "$net"); done
    [ -z "$CA_FILE" ] || args+=(--ca-file "$CA_FILE")
    [ "$RUNNER_YES" = no ] || args+=(--yes)
    [ "$RUNNER_NO_WAIT" = no ] || args+=(--no-wait)
    [ -z "$RUNNER_AS_NAME" ] || args+=(--as-name "$RUNNER_AS_NAME")
    step "Setting up the runner"
    run_interactive "$BIN" "${args[@]}" || status=$?
    exit "$status"
}

uninstall_runner() {
    local as_name=${RUNNER_AS_NAME:-blood-source-runner}
    local bin args=(runner remove) status=0
    lock_installation "/run/blood-source-update-$as_name.lock"
    bin=$(runner_program 8<&-)
    [ ! -L "$bin" ] && [ -f "$bin" ] && [ -x "$bin" ] || die "No runner program was found at $bin. Nothing was changed."
    [ "$RUNNER_YES" = no ] || args+=(--yes)
    [ -z "$RUNNER_AS_NAME" ] || args+=(--as-name "$RUNNER_AS_NAME")
    # No work directory to clean. Replace the shell, keeping the lock through removal.
    run_interactive exec "$bin" "${args[@]}" || status=$?
    exit "$status"
}

# --- Beginning and end ---

take_lock() {
    open_lock "$LOCK"
    exec 9<&8 8<&-
    # What an earlier run started, such as a backup, also holds it, and may still be finishing.
    flock -w 15 9 || die "Another install.sh is running, or a backup that one started. Wait until it is done. Nothing was changed."
    LOCKED=yes
}

# shellcheck disable=SC2329 # called by a trap
finish() {
    local status=$?
    exec 8<&-
    trap - EXIT ERR
    set +e
    if [ "$LOCKED" = yes ]; then recover_ssh "Taking back what was changed for Git over SSH"; fi
    if [ "$BRING_BACK" = yes ] && ! are_running; then
        if settings_are_the_same; then
            step "Starting the old version again"
            start_installed || warn "It does not start. Look at: journalctl -u blood-source"
        else
            stop_all
            warn "The settings changed while this ran. $REASON $ADVICE The server is stopped, because with these settings it could start with the wrong data. Correct them, then run this script again."
        fi
    fi
    if [ "$LOCKED" = yes ]; then rm -f -- "$STAGED"; fi
    if [ -n "$BIN_STAGED" ]; then rm -f -- "$BIN_STAGED"; fi
    if [ -n "$WORK" ]; then rm -rf -- "$WORK"; fi
    if [ "$status" -ne 0 ] && [ -f "$JOURNAL" ] && ! is_running; then
        warn "Blood Source is stopped, and an upgrade is not finished. Run this script again."
    fi
    exit "$status"
}

main() {
    local mode_kind=server want_uninstall=no mode=install
    local ORIG_PATH=${PATH:-} STDIN_WAS_TTY=no
    local orig_home=${HOME:-}
    [ -t 0 ] && STDIN_WAS_TTY=yes
    PATH=/usr/sbin:/usr/bin:/sbin:/bin
    export PATH LC_ALL=C.UTF-8
    unset CDPATH GREP_OPTIONS TMPDIR TAR_OPTIONS GZIP CODE
    umask 022

    FROM="" VERSION="" PUBLIC_URL="" WITH_SSH=no WAIT=120 BACKUPS=/var/backups/blood-source
    TEST_KEY="" PAUSE_AT="" PROTOCOLS="=https" WORK="" BRING_BACK=no LOCKED=no SETTINGS="" EARLIER=""
    BACKUP="" PREVIOUS="" REASON="" ADVICE="" OPEN="" OPEN_FILE=""
    BIN="" BIN_STAGED="" BIN_DIR="" FETCH_MODE=""
    SERVER_URL="" FROM_SERVER=no ALLOW_HTTP=no CA_FILE=""
    CODE="" CODE_FILE="" CODE_WORK_FILE=""
    RUNNER_NAME="" RUNNER_DATA_DIR="" RUNNER_DISK="" RUNNER_MEMORY="" RUNNER_CPUS="" RUNNER_JOBS="" RUNNER_REFUSE=()
    RUNNER_YES=no RUNNER_NO_WAIT=no RUNNER_AS_NAME=""
    SET_PUBLIC_URL=no SET_BACKUP_DIR=no SET_WAIT=no
    value_of() { [ "$#" -ge 2 ] && [ -n "$2" ] || die "$1 needs a value. See --help."; }
    while [ "$#" -gt 0 ]; do
        case $1 in
            --binary)
                [ "$mode_kind" != runner ] || die "--binary and --runner cannot go together. Choose one of them."
                mode_kind=binary
                ;;
            --runner)
                [ "$mode_kind" != binary ] || die "--binary and --runner cannot go together. Choose one of them."
                mode_kind=runner
                ;;
            --dir) value_of "$@"; BIN_DIR=$2; shift ;;
            --server) value_of "$@"; SERVER_URL=$2; while [[ $SERVER_URL == */ ]]; do SERVER_URL=${SERVER_URL%/}; done; shift ;;
            --from-server) FROM_SERVER=yes ;;
            --code) value_of "$@"; CODE=$2; shift ;;
            --code-file) value_of "$@"; CODE_FILE=$2; shift ;;
            --ca-file) value_of "$@"; CA_FILE=$2; shift ;;
            --allow-http) ALLOW_HTTP=yes ;;
            --name) value_of "$@"; RUNNER_NAME=$2; shift ;;
            --data-dir) value_of "$@"; RUNNER_DATA_DIR=$2; shift ;;
            --disk) value_of "$@"; RUNNER_DISK=$2; shift ;;
            --memory) value_of "$@"; RUNNER_MEMORY=$2; shift ;;
            --cpus) value_of "$@"; RUNNER_CPUS=$2; shift ;;
            --jobs) value_of "$@"; RUNNER_JOBS=$2; shift ;;
            --refuse) value_of "$@"; RUNNER_REFUSE+=("$2"); shift ;;
            --yes) RUNNER_YES=yes ;;
            --no-wait) RUNNER_NO_WAIT=yes ;;
            --as-name) value_of "$@"; RUNNER_AS_NAME=$2; shift ;;
            --from) value_of "$@"; FROM=$2; shift ;;
            --version) value_of "$@"; VERSION=${2#v}; shift ;;
            --public-url) value_of "$@"; PUBLIC_URL=${2%/}; SET_PUBLIC_URL=yes; shift ;;
            --backup-dir) value_of "$@"; BACKUPS=${2%/}; SET_BACKUP_DIR=yes; shift ;;
            --wait) value_of "$@"; WAIT=$2; SET_WAIT=yes; shift ;;
            --ssh) WITH_SSH=yes ;;
            --uninstall) want_uninstall=yes ;;
            --test-key) value_of "$@"; TEST_KEY=$2; shift ;;
            --test-source) value_of "$@"; SOURCE=$2 PROTOCOLS="=http,https"; shift ;;
            --test-pause-at) value_of "$@"; PAUSE_AT=$2; shift ;;
            -h | --help) usage; exit 0 ;;
            *) die "There is no option $1. See --help." ;;
        esac
        shift
    done

    local requested_version=$VERSION
    case $mode_kind:$want_uninstall in
        server:no) mode=install ;;
        server:yes) mode=uninstall ;;
        binary:no) mode=binary ;;
        binary:yes) mode=binary-uninstall ;;
        runner:no) mode=runner ;;
        runner:yes) mode=runner-uninstall ;;
    esac

    if [ "$mode_kind" != binary ] && [ -n "$BIN_DIR" ]; then
        die "--dir is only for --binary. See --help."
    fi
    if [ "$mode_kind" = server ]; then
        if [ -n "$SERVER_URL" ]; then die "--server is only for --binary or --runner. See --help."; fi
        if [ "$FROM_SERVER" = yes ]; then die "--from-server is only for --binary or --runner. See --help."; fi
        if [ -n "$CODE" ]; then die "--code is only for --binary or --runner. See --help."; fi
        if [ -n "$CODE_FILE" ]; then die "--code-file is only for --binary or --runner. See --help."; fi
        if [ -n "$CA_FILE" ]; then die "--ca-file is only for --binary or --runner. See --help."; fi
        if [ "$ALLOW_HTTP" = yes ]; then die "--allow-http is only for --binary or --runner. See --help."; fi
    fi
    if [ "$mode_kind" != runner ]; then
        if [ -n "$RUNNER_NAME" ]; then die "--name is only for --runner. See --help."; fi
        if [ -n "$RUNNER_DATA_DIR" ]; then die "--data-dir is only for --runner. See --help."; fi
        if [ -n "$RUNNER_DISK" ]; then die "--disk is only for --runner. See --help."; fi
        if [ -n "$RUNNER_MEMORY" ]; then die "--memory is only for --runner. See --help."; fi
        if [ -n "$RUNNER_CPUS" ]; then die "--cpus is only for --runner. See --help."; fi
        if [ -n "$RUNNER_JOBS" ]; then die "--jobs is only for --runner. See --help."; fi
        if [ "${#RUNNER_REFUSE[@]}" -gt 0 ]; then die "--refuse is only for --runner. See --help."; fi
        if [ "$RUNNER_YES" = yes ]; then die "--yes is only for --runner. See --help."; fi
        if [ "$RUNNER_NO_WAIT" = yes ]; then die "--no-wait is only for --runner. See --help."; fi
        if [ -n "$RUNNER_AS_NAME" ]; then die "--as-name is only for --runner. See --help."; fi
    fi
    if [ "$mode_kind" != server ]; then
        if [ "$SET_PUBLIC_URL" = yes ]; then die "--public-url is not used with --$mode_kind. See --help."; fi
        if [ "$WITH_SSH" = yes ]; then die "--ssh is not used with --$mode_kind. See --help."; fi
        if [ "$SET_BACKUP_DIR" = yes ]; then die "--backup-dir is not used with --$mode_kind. See --help."; fi
        if [ "$SET_WAIT" = yes ]; then die "--wait is not used with --$mode_kind. See --help."; fi
    fi

    if [ -n "$FROM" ] && [ "$FROM_SERVER" = yes ]; then
        die "--from and --from-server cannot go together. Choose one of them."
    fi
    if [ -n "$CODE" ] && [ -n "$CODE_FILE" ]; then
        die "--code and --code-file cannot go together. Choose one of them."
    fi
    [[ $WAIT =~ ^[1-9][0-9]{0,5}$ ]] || die "--wait needs a number of seconds."
    [ -z "$VERSION" ] || valid_version "$VERSION" || die "$VERSION is not a version."
    if [ -n "$FROM" ]; then
        [ -d "$FROM" ] && [ "$(realpath -ms -- "$FROM")" = "$(realpath -e -- "$FROM")" ] ||
            die "--from needs a directory without symbolic links. Nothing was changed."
    fi
    [[ $BACKUPS =~ ^/[A-Za-z0-9._/-]+$ ]] || die "--backup-dir needs an absolute path of letters, digits, dots, dashes and underscores."
    [[ $PUBLIC_URL =~ ^(https?://[][A-Za-z0-9.:-]+)?$ ]] || die "--public-url needs an address without a path, such as https://git.example.com."
    if [ -n "$SERVER_URL" ]; then
        [[ $SERVER_URL =~ ^https?://[][A-Za-z0-9.:-]+(/[A-Za-z0-9._~/-]*)?$ ]] ||
            die "--server needs an address such as https://git.example.com."
    fi
    if [[ $SERVER_URL == http://* ]] && ! is_loopback_http "$SERVER_URL"; then
        [ "$ALLOW_HTTP" = yes ] || die "Use HTTPS for the server. Plain HTTP needs --allow-http."
        warn "With plain HTTP, others on the network can read the code and replace the program and its checksum."
    fi
    if [ -n "$CA_FILE" ]; then
        [ -f "$CA_FILE" ] && [ -r "$CA_FILE" ] || die "Could not read --ca-file $CA_FILE."
        case $CA_FILE in *[[:cntrl:]]*) die "--ca-file has invalid characters." ;; esac
    fi
    if [ -n "$RUNNER_AS_NAME" ]; then
        [[ $RUNNER_AS_NAME =~ ^[a-z][a-z0-9-]{0,30}$ ]] || die "--as-name needs 1 to 31 small letters, digits and -, starting with a letter."
    fi

    if [ "$mode_kind" = binary ]; then
        if [ -z "$BIN_DIR" ]; then
            if [ "$(id -u)" -eq 0 ]; then
                BIN_DIR=/usr/local/bin
            elif [ -n "$orig_home" ]; then
                BIN_DIR=$orig_home/.local/bin
            else
                die "HOME is not set, so choose where to put blood-source with --dir DIR."
            fi
        fi
        if [ "$BIN_DIR" != / ]; then BIN_DIR=${BIN_DIR%/}; fi
        [[ $BIN_DIR == /* ]] || die "--dir needs an absolute path."
        case $BIN_DIR in *[[:cntrl:]]*) die "--dir has invalid characters." ;; esac
    else
        [ "$(id -u)" -eq 0 ] || die "This needs the rights of root. Run it as: sudo bash install.sh"
    fi

    trap finish EXIT
    trap 'warn "install.sh ended early, at line $LINENO"' ERR
    trap 'exit 130' INT
    trap 'exit 143' TERM HUP
    local base=/tmp
    if [ "$EUID" -eq 0 ]; then base=/var/lib; fi
    if [ "$mode" != runner-uninstall ]; then WORK=$(mktemp -d "$base/blood-source-install.XXXXXXXXXX"); fi

    case $mode in
        install)
            exec < /dev/null
            install_or_upgrade
            ;;
        uninstall)
            exec < /dev/null
            uninstall
            ;;
        binary)
            save_code
            exec < /dev/null
            install_binary
            ;;
        binary-uninstall)
            exec < /dev/null
            uninstall_binary
            ;;
        runner)
            save_code
            install_runner
            ;;
        runner-uninstall)
            uninstall_runner
            ;;
    esac
}

# On one line, so that a download that was cut short runs nothing at all.
{ main "$@"; exit; }
