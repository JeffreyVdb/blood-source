#!/usr/bin/env bash
# Installs Blood Source on a Linux machine with systemd, upgrades it, or removes it.
#
#   sudo bash install.sh                    install, or upgrade what is there
#   sudo bash install.sh --uninstall        remove the program, keep all data
#   bash install.sh --help                  all options
#
# What it does, in this order:
#   1. looks whether this machine has what is needed. Nothing is changed until all of that is fine
#   2. downloads a release and checks its signature and its SHA-256
#   3. for an upgrade: makes a backup with the old program and checks it, stops the server, makes a
#      second backup of the last changes, and keeps the old program
#   4. installs /usr/bin/blood-source, the user blood-source, a service of systemd, and
#      /etc/blood-source/config.toml if there is none
#   5. starts the server, waits until it is ready, and says what to do next
#
# It never deletes data. You can run it again at any time, also after it was cut short.
# docs/INSTALL.md in https://github.com/JeffreyVdb/blood-source has the long version.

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

REPOSITORY=https://github.com/JeffreyVdb/blood-source
SOURCE=$REPOSITORY
OWNER=blood-source
PROGRAM=/usr/bin/blood-source
STAGED=/usr/bin/.blood-source.new
UNIT_DIR=/usr/lib/systemd/system
# The services, in the order in which they start. The first one is the server: it has to be ready before the
# others start, and it stops last.
UNITS=(blood-source.service)
UNIT=$UNIT_DIR/${UNITS[0]}
CONFIG=/etc/blood-source/config.toml
# What this script keeps for itself: programs from before upgrades, and how far an upgrade came.
OWN=/usr/lib/blood-source
JOURNAL=$OWN/upgrade
LOCK=/run/blood-source-install.lock
SSHD_SNIPPET=/etc/ssh/sshd_config.d/40-blood-source.conf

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
Installs Blood Source, or upgrades it if it is there already.

  sudo bash install.sh [OPTIONS]

  --version VERSION     this release instead of the newest one
  --from DIR            use the files of a release in DIR and download nothing. Their signature
                        and checksums are checked all the same
  --public-url URL      the address people will type, such as https://git.example.com. Written to
                        /etc/blood-source/config.toml if that file does not exist yet
  --ssh                 also set up Git over SSH, with the sshd of this machine
  --backup-dir DIR      where backups before an upgrade go [default: /var/backups/blood-source]
  --keep N              after the backup, delete older ones there and keep the newest N. Without
                        this, none is ever deleted
  --wait SECONDS        how long to wait until the server is ready [default: 120]
  --uninstall           remove the program and its service. Data, backups and settings stay
  -h, --help            show this

Only for the tests of this script:
  --test-key FILE       trust the public key in FILE instead of the key of the releases
  --test-source URL     download from URL instead of GitHub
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

# Puts a file in place in one moment, and on the disk before this goes on.
place() { # from, to, mode
    local new
    new=$(dirname "$2")/.$(basename "$2").new
    install -m "$3" -o root -g root -- "$1" "$new"
    sync -- "$new"
    mv -fT -- "$new" "$2"
    sync -- "$(dirname "$2")"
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

check_machine() {
    local problems=() debian=() rpm=() found kind
    need() { # program, package of Debian, package of Enterprise Linux
        have "$1" && return
        problems+=("$1 is missing")
        debian+=("$2")
        rpm+=("$3")
    }

    case $(uname -sm) in
        'Linux x86_64') TARGET=linux-x64 MACHINE=62 ;;
        'Linux aarch64') TARGET=linux-arm64 MACHINE=183 ;;
        *) die "Blood Source runs on Linux on x86-64 or arm64. This is $(uname -sm)." ;;
    esac
    if [ ! -d /run/systemd/system ] || ! have systemctl; then
        die "This machine does not run systemd, which this script needs." \
            "docs/INSTALL.md shows how to run Blood Source in a container instead."
    fi
    found=$(getconf GNU_LIBC_VERSION 2> /dev/null | cut -d ' ' -f 2) || found=
    [ -n "$found" ] || die "Blood Source needs glibc $MIN_GLIBC or later. This system has another C library." \
        "docs/INSTALL.md shows how to run it in a container instead."
    at_least "$found" "$MIN_GLIBC" || die "Blood Source needs glibc $MIN_GLIBC or later. This system has $found, which only an upgrade of the system changes." \
        "docs/INSTALL.md shows how to run it in a container instead."

    need git git git-core
    need curl curl curl
    need tar tar tar
    need gzip gzip gzip
    need ssh-keygen openssh-client openssh
    need runuser util-linux util-linux
    need flock util-linux util-linux-core
    need useradd passwd shadow-utils
    need sha256sum coreutils coreutils
    if ! ldconfig -p | grep -E 'libssl\.so\.[34] ' > /dev/null; then
        problems+=("OpenSSL 3 is missing")
        debian+=(openssl)
        rpm+=(openssl-libs)
    fi
    if [ "$WITH_SSH" = yes ]; then need sshd openssh-server openssh-server; fi
    if [ "${#problems[@]}" -gt 0 ]; then
        kind=$(distribution)
        case $kind in
            debian) found="Install it with: apt-get install ${debian[*]}" ;;
            rpm) found="Install it with: dnf install ${rpm[*]}" ;;
            *) found="Install it with the package manager of this system." ;;
        esac
        die "$(printf '%s. ' "${problems[@]}")Nothing was changed." "$found"
    fi

    found=$(git --version | sed -nE 's/^git version ([0-9]+(\.[0-9]+)+).*/\1/p')
    if [ -z "$found" ] || ! at_least "$found" "$MIN_GIT"; then
        die "Blood Source needs Git $MIN_GIT or later. This is ${found:-unknown}. Nothing was changed." \
            "Ubuntu before 24.04 and Debian before 13 have an older one. Upgrade the system, or see docs/INSTALL.md for a container, which brings its own."
    fi
}

# --- The release ---

# Copies or downloads one file of the release into the private directory.
get() { # name
    if [ -n "$FROM" ]; then
        [ -f "$FROM/$1" ] || die "$FROM has no file $1. Nothing was changed."
        cp -- "$FROM/$1" "$WORK/release/$1"
    else
        curl --fail --silent --show-error --location --proto "$PROTOCOLS" --retry 3 --connect-timeout 20 \
            --output "$WORK/release/$1" -- "$SOURCE/releases/download/v$VERSION/$1" ||
            die "Could not download $1 of version $VERSION. Nothing was changed."
    fi
}

no_release() { die "There is no release of Blood Source yet, so there is nothing to install. Nothing was changed." \
    "docs/INSTALL.md shows how to run it from source."; }

find_version() {
    local place status
    [ -z "$VERSION" ] || return 0
    # The address without a version leads to the newest one. From here on only that one counts, so
    # that a release that appears meanwhile cannot mix its files with these.
    place=$(curl --silent --show-error --head --location --proto "$PROTOCOLS" --retry 3 --connect-timeout 20 \
        --output /dev/null --write-out '%{http_code} %{url_effective}' -- "$SOURCE/releases/latest") ||
        die "Could not ask $SOURCE for the newest release. Nothing was changed."
    status=${place%% *} place=${place#* }
    if [ "$status" = 404 ]; then no_release; fi
    case $status:$place in
        200:*/releases/tag/v[0-9]*) VERSION=${place##*/v} ;;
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
    if [ -z "$FROM" ]; then find_version; fi
    get SHA256SUMS
    get SHA256SUMS.sig
    printf '%s namespaces="%s" %s\n' "$SIGNED_AS" "$SIGNED_FOR" "$key" > "$WORK/signers"
    ssh-keygen -Y verify -f "$WORK/signers" -I "$SIGNED_AS" -n "$SIGNED_FOR" -s "$WORK/release/SHA256SUMS.sig" \
        < "$WORK/release/SHA256SUMS" > "$WORK/said" 2>&1 ||
        die "The signature of this release is wrong. Do not use these files. Nothing was changed." "$(cat "$WORK/said")"

    names=$(sed -nE "s/^[0-9a-f]{64}  (blood-source-[0-9][0-9A-Za-z.+-]*-$TARGET\.tar\.gz)\$/\1/p" "$WORK/release/SHA256SUMS")
    if [ -n "$VERSION" ]; then names=$(grep -xF "blood-source-$VERSION-$TARGET.tar.gz" <<< "$names") || names=; fi
    [ -n "$names" ] || die "This release has nothing for $TARGET${VERSION:+ in version $VERSION}. Nothing was changed."
    [ "$(wc -l <<< "$names")" -eq 1 ] || die "This release has more than one version for $TARGET: choose one with --version. Nothing was changed."
    ARCHIVE=$names
    VERSION=${ARCHIVE#blood-source-}
    VERSION=${VERSION%"-$TARGET.tar.gz"}
    get "$ARCHIVE"
    grep -F "  $ARCHIVE" "$WORK/release/SHA256SUMS" > "$WORK/sum"
    (cd "$WORK/release" && sha256sum --check --strict --status -- "$WORK/sum") ||
        die "$ARCHIVE is damaged: its SHA-256 is not the one that was signed. Nothing was changed."
    tar --extract --gzip --no-same-owner --no-same-permissions --file "$WORK/release/$ARCHIVE" --directory "$WORK/unpacked"
    FILES=$WORK/unpacked/${ARCHIVE%.tar.gz}
    for name in blood-source config.toml "${UNITS[@]}"; do
        [ -f "$FILES/$name" ] || die "$ARCHIVE is not complete: it has no $name. Nothing was changed."
    done
    # Bytes 18 and 19 of a program say for which processor it is.
    [ "$(od -An -tu2 -j18 -N2 -- "$FILES/blood-source" | tr -d ' ')" = "$MACHINE" ] ||
        die "The program in $ARCHIVE is for another processor. Nothing was changed."
    NEW_SHA=$(sha_of "$FILES/blood-source")
    say "    version $VERSION for $TARGET, signature and checksum are right"
}

# --- What is there already ---

look_around() {
    local name value
    OLD_SHA='' OLD_VERSION=''
    [ ! -e "$PROGRAM" ] || [ -f "$PROGRAM" ] || die "$PROGRAM is not a file. Nothing was changed."
    if [ -f "$PROGRAM" ]; then
        OLD_SHA=$(sha_of "$PROGRAM")
        OLD_VERSION=$(version_of "$PROGRAM") || die "$PROGRAM is there, but it does not say its version. Nothing was changed." \
            "If it is not Blood Source, move it away."
    fi
    if [ -n "$(unit_value FragmentPath)" ]; then
        [ "$(unit_value User)" = "$OWNER" ] ||
            die "The service blood-source on this machine runs as another user than $OWNER. This script cannot upgrade it. Nothing was changed."
        case $(unit_value ExecStart) in
            *"argv[]=$PROGRAM serve ;"*) ;;
            *) die "The service blood-source on this machine is not started with \"$PROGRAM serve\" alone. This script cannot upgrade it. Nothing was changed." \
                "Move the options to $CONFIG, which this script reads." ;;
        esac
        # Without this, the script could look for data and ask for readiness in the wrong place.
        for value in "$(unit_value Environment)" "$(environment_files)"; do
            for name in BLOOD_SOURCE_DATA BLOOD_SOURCE_CONFIG; do
                [[ $value != *"$name="* ]] ||
                    die "The service gets $name from its unit, where this script does not look. Nothing was changed." \
                        "Set it in $CONFIG instead, or upgrade by hand: docs/INSTALL.md says how."
            done
        done
        value=$(unit_value FragmentPath)
        if [ "$value" != "$UNIT" ]; then
            warn "$value is used, not the unit of this release at $UNIT. Remove it if it was not meant to replace that one."
        fi
    fi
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

# Copies the new program to where it will be used, under another name, and lets it look at everything.
stage() {
    local reason
    install -m 0755 -o root -g root -- "$FILES/blood-source" "$STAGED" || die "Could not write to /usr/bin. Nothing was changed."
    sync -- "$STAGED"
    [ "$(version_of "$STAGED")" = "$VERSION" ] ||
        die "The program of this release does not run on this machine, or is not version $VERSION. Nothing was changed." \
            "$(cd / && env -i "$STAGED" version 2>&1 < /dev/null | head -n 5)"
    SETTINGS=$(cd / && env -i "$STAGED" serve --check --json < /dev/null 2> "$WORK/said") ||
        die "Version $VERSION does not accept the settings in $CONFIG. Nothing was changed." "$(cat "$WORK/said")"
    DATA=$(setting data) || die "Could not find out where the data is. Nothing was changed."
    HAS_DATA=no
    if [ -e "$DATA/blood-source.db" ] || [ -e "$DATA/installation" ]; then HAS_DATA=yes; fi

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

# Makes a backup into BACKUPS and sets BACKUP to its place. Answers false if there is no whole one.
back_up() { # program
    local said keep=()
    if [ -n "$KEEP" ]; then keep=(--keep "$KEEP"); fi
    BACKUP=
    said=$(as_owner "$1" backup "$BACKUPS" "${keep[@]}" --json) || return 1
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
        chown "$OWNER:$OWNER" -- "$BACKUPS"
    fi
    as_owner test -w "$BACKUPS" || die "The user $OWNER cannot write to $BACKUPS. Nothing was upgraded."
}

# --- How far an upgrade came ---

# Written before the server stops and removed when the new version is ready. Only root can write here.
note_upgrade() { # backup
    printf 'from_version=%s\nfrom_sha=%s\nto_version=%s\nto_sha=%s\nprevious=%s\nbackup=%s\ndata=%s\nearlier=%s\n' \
        "$OLD_VERSION" "$OLD_SHA" "$VERSION" "$NEW_SHA" "$PREVIOUS" "$1" "$DATA" "$EARLIER" > "$WORK/journal"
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
        if [ -f "$UNIT_DIR/$name" ]; then place "$UNIT_DIR/$name" "$PREVIOUS/$name" 0644; fi
    done
}

# After an upgrade that worked, only the program from before it stays.
forget_older_programs() {
    local dir
    for dir in "$OWN"/previous/*/; do
        dir=${dir%/}
        if [ -d "$dir" ] && [ "$dir" != "$1" ]; then rm -rf -- "$dir"; fi
    done
}

# An upgrade that was cut short can have left the server stopped. It comes back first, whatever
# happens next: with the old program if that is still in place, else with the new one, whose backup
# was made before it was put there.
pick_up() {
    [ -f "$JOURNAL" ] || return 0
    say "An upgrade from version $(noted from_version) to $(noted to_version) did not finish. Its last backup is $(noted backup)."
    if [ -f "$PROGRAM" ] && [ -n "$(unit_value FragmentPath)" ] && ! are_running; then
        step "Starting the server, which that upgrade left stopped"
        start_installed || true
    fi
}

how_to_go_back() {
    local from previous backup data away name now=() then=()
    from=$(noted from_version) previous=$(noted previous) backup=$(noted backup) data=$(noted data)
    # The version before may have had fewer services. Those that it did not have are not started for it.
    for name in "${UNITS[@]}"; do
        if [ "$name" = "${UNITS[0]}" ] || [ -f "$previous/$name" ]; then then+=("$name"); else now+=("$name"); fi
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
    if as_owner "$previous/blood-source" migrate --status > /dev/null 2>&1; then
        say "The new version has not changed the database, so the old program can go on with it, and nothing is"
        say "lost. To go back:"
        say ""
        if [ "${#now[@]}" -gt 0 ]; then say "  systemctl disable --now $(unit_names "${now[@]}")"; fi
        say "  systemctl stop $(unit_names "${then[@]}")"
        say "  install -m 755 $previous/blood-source $PROGRAM"
        say "  systemctl start $(unit_names "${then[@]}")"
    else
        away=$data.moved-away-$(date -u +%Y%m%dT%H%M%SZ)
        say "The new version has already updated the database, and the old program refuses it. Going back needs"
        say "the backup. Whatever anybody changed or pushed after the new version first answered is then missing,"
        say "so the commands below move the data away and do not delete it. To go back:"
        say ""
        if [ "${#now[@]}" -gt 0 ]; then say "  systemctl disable --now $(unit_names "${now[@]}")"; fi
        say "  systemctl stop $(unit_names "${then[@]}")"
        say "  mv -T $data $away"
        say "  install -d -m 700 -o $OWNER -g $OWNER $data"
        say "  install -m 755 $previous/blood-source $PROGRAM"
        say "  runuser -u $OWNER -- $PROGRAM restore $backup"
        say "  systemctl start $(unit_names "${then[@]}")"
    fi
    say ""
    say "To try the new version again, after correcting the cause: systemctl restart $(unit_names "${UNITS[@]}")"
}

# --- Putting things in place ---

make_user() {
    getent passwd "$OWNER" > /dev/null && return
    step "Creating the user $OWNER"
    useradd --system --user-group --home-dir /var/lib/blood-source --no-create-home \
        --shell "$(command -v nologin || echo /sbin/nologin)" "$OWNER"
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

put_units() {
    local name
    UNITS_CHANGED=no
    for name in "${UNITS[@]}"; do
        if [ ! -f "$UNIT_DIR/$name" ] || [ "$(sha_of "$FILES/$name")" != "$(sha_of "$UNIT_DIR/$name")" ]; then
            place "$FILES/$name" "$UNIT_DIR/$name" 0644
            UNITS_CHANGED=yes
        fi
    done
    systemctl daemon-reload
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
        curl --fail --silent --noproxy '*' --max-time 5 --output /dev/null -- "http://$where/readyz"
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
    if wait_until_ready && start_installed && are_running; then return; fi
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
        make_user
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
    make_user
    make_config
    put_units
    if is_running; then
        # A process whose file is gone was started from the program before this one.
        if [ "$UNITS_CHANGED" = yes ] || [[ $(readlink "/proc/$(unit_value MainPID)/exe") == *' (deleted)' ]]; then
            step "Stopping the server, because its unit or program changed"
            stop_all || die "The server did not stop."
        elif is_ready && are_running; then
            return
        fi
    fi
    start
}

upgrade() {
    local with=$PROGRAM
    # If the installed version never got ready, the one before it is what somebody may want back.
    if [ -f "$JOURNAL" ] && [ "$(noted to_sha)" = "$OLD_SHA" ]; then
        EARLIER="version $(noted from_version) in $(noted previous), with its backup $(noted backup)"
    fi
    make_user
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

    step "Stopping the server"
    if [ -n "$(unit_value FragmentPath)" ]; then
        BRING_BACK=yes
        stop_all || die "The server did not stop."
    fi
    at stopped
    if [ "$HAS_DATA" = yes ]; then
        step "Making a second backup, with what changed since the first"
        back_up "$with" || die "The second backup failed, so nothing was upgraded." "The lines above say why. Afterwards run this script again."
        if [ -n "$OLD_SHA" ]; then note_upgrade "$BACKUP"; fi
    fi
    at stopped-backup

    step "Installing $PROGRAM"
    put_units
    at unit
    put_program
    BRING_BACK=no
    at swapped
    start
}

# --- Git over SSH ---

put_config() { # from
    install -m 0640 -o root -g "$OWNER" -- "$1" "$CONFIG.new"
    sync -- "$CONFIG.new"
    mv -fT -- "$CONFIG.new" "$CONFIG"
}

set_up_ssh() {
    local socket user sshd=sshd before=""
    step "Setting up Git over SSH"
    [ -f "$FILES/sshd/40-blood-source.conf" ] || die "This release has no settings for sshd."
    ssh_refused() { die "$1" "Blood Source itself is installed and runs. Git over SSH was not set up." "${@:2}"; }
    [ "$(systemctl show --property LoadState --value sshd.service)" = loaded ] || sshd=ssh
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
        cp -- "$CONFIG" "$WORK/with-ssh.toml"
        printf '\n[ssh]\n# Through this socket, sshd asks whose key it is: docs/SSH.md\nsocket = "/run/blood-source/ssh.sock"\n' >> "$WORK/with-ssh.toml"
        env -i "$PROGRAM" serve --check --config "$WORK/with-ssh.toml" > /dev/null || ssh_refused "The new settings would not be accepted."
        cp -p -- "$CONFIG" "$WORK/without-ssh.toml"
        put_config "$WORK/with-ssh.toml"
        socket=/run/blood-source/ssh.sock
        if ! systemctl restart "${UNITS[0]}" || ! wait_until_ready; then
            put_config "$WORK/without-ssh.toml"
            systemctl reset-failed "${UNITS[0]}" 2> /dev/null || true
            systemctl restart "${UNITS[0]}" || true
            ssh_refused "The server does not start with a socket for sshd, so $CONFIG is as it was. Look at: journalctl -u blood-source"
        fi
        at ssh-config
    fi
    [ "$(setting ssh.user)" = git ] || ssh_refused "ssh.user in $CONFIG is not git. docs/SSH.md says how to set that up by hand."

    if have getenforce && [ "$(getenforce)" = Enforcing ]; then
        say "    loading the policy for SELinux"
        semodule -i "$FILES/selinux/blood-source.cil"
        systemctl restart "${UNITS[0]}"
        wait_until_ready || ssh_refused "The server is not ready after a restart. Look at: journalctl -u blood-source"
    fi

    sed "s|/run/blood-source/ssh\.sock|$socket|" "$FILES/sshd/40-blood-source.conf" > "$WORK/snippet"
    if [ -e "$SSHD_SNIPPET" ]; then
        before=$WORK/snippet.before
        cp -p -- "$SSHD_SNIPPET" "$before"
    fi
    take_back() {
        if [ -n "$before" ]; then place "$before" "$SSHD_SNIPPET" 0644; else rm -f -- "$SSHD_SNIPPET"; fi
    }
    install -d -m 0755 -o root -g root "$(dirname "$SSHD_SNIPPET")"
    place "$WORK/snippet" "$SSHD_SNIPPET" 0644
    at snippet
    if ! sshd -t; then
        take_back
        ssh_refused "sshd does not accept the new settings, so they were removed again. It runs as before."
    fi
    if ! sshd -T -C user=git,host=localhost,addr=127.0.0.1 | grep -F "authorizedkeyscommand $PROGRAM ssh keys" > /dev/null; then
        take_back
        ssh_refused "sshd does not read $SSHD_SNIPPET, so it was removed again. It runs as before." \
            "/etc/ssh/sshd_config has to have this line near its top: Include /etc/ssh/sshd_config.d/*.conf"
    fi
    # With a socket of systemd in front, sshd may not run now, and reads its settings when it starts.
    if systemctl is-active --quiet "$sshd.service"; then systemctl reload "$sshd.service"; fi
    say "    sshd asks Blood Source about the keys of the user git, and nothing changed for anybody else."
    say "    Before you close this session, log in with a second one."
}

# --- Uninstall ---

uninstall() {
    local data=/var/lib/blood-source sshd=ssh said name
    take_lock
    if [ -f "$PROGRAM" ] && said=$(cd / && env -i "$PROGRAM" serve --check --json 2> /dev/null); then
        SETTINGS=$said
        data=$(setting data) || data=/var/lib/blood-source
    fi
    if [ -e "$SSHD_SNIPPET" ]; then
        step "Removing the settings of sshd for Git"
        rm -f -- "$SSHD_SNIPPET"
        [ "$(systemctl show --property LoadState --value sshd.service)" != loaded ] || sshd=sshd
        if ! have sshd || ! sshd -t; then
            warn "sshd was not told, because its settings have a mistake. It has nothing to do with Blood Source."
        elif systemctl is-active --quiet "$sshd.service"; then
            systemctl reload "$sshd.service"
        fi
    fi
    if [ -n "$(unit_value FragmentPath)" ]; then
        step "Stopping the server"
        stop_all || die "The server did not stop. Nothing else was removed."
        for name in "${UNITS[@]}"; do
            if [ -f "$UNIT_DIR/$name" ]; then systemctl disable --quiet "$name"; fi
        done
    fi
    step "Removing the program and its service"
    rm -f -- "${UNITS[@]/#/$UNIT_DIR/}" "$STAGED" "$PROGRAM" "$JOURNAL"
    if [ -d "$OWN/previous" ]; then forget_older_programs none; rmdir -- "$OWN/previous"; fi
    if [ -d "$OWN" ]; then rmdir --ignore-fail-on-non-empty -- "$OWN"; fi
    systemctl daemon-reload
    if have semodule && semodule -l 2> /dev/null | grep -x blood-source > /dev/null; then semodule -r blood-source; fi

    say ""
    say "Blood Source is removed. This is still here, and nothing in it was changed:"
    if [ -d "$data" ]; then say "  data       $data"; fi
    if [ -d "$BACKUPS" ]; then say "  backups    $BACKUPS"; fi
    if [ -d /etc/blood-source ]; then say "  settings   /etc/blood-source"; fi
    if [ -e /etc/systemd/system/blood-source.service ]; then say "  your unit  /etc/systemd/system/blood-source.service"; fi
    say "  users      $OWNER, who owns the data$(! getent passwd git > /dev/null || echo ", and git")"
    say ""
    say "Installing it again finds all of that. No option of this script deletes it. If you are sure that nobody"
    say "needs it any more, look at each of these places, then delete them and the users yourself with rm and userdel."
}

# --- Beginning and end ---

take_lock() {
    exec 9> "$LOCK"
    # What an earlier run started, such as a backup, also holds it, and may still be finishing.
    flock -w 15 9 || die "Another install.sh is running, or a backup that one started. Wait until it is done. Nothing was changed."
    LOCKED=yes
}

# shellcheck disable=SC2329 # called by a trap
finish() {
    local status=$?
    trap - EXIT ERR
    set +e
    if [ "$BRING_BACK" = yes ] && ! are_running; then
        step "Starting the old version again"
        start_installed || warn "It does not start. Look at: journalctl -u blood-source"
    fi
    if [ "$LOCKED" = yes ]; then rm -f -- "$STAGED"; fi
    if [ -n "$WORK" ]; then rm -rf -- "$WORK"; fi
    if [ "$status" -ne 0 ] && [ -f "$JOURNAL" ] && ! is_running; then
        warn "Blood Source is stopped, and an upgrade is not finished. Run this script again, or start what is installed with: systemctl start blood-source"
    fi
    exit "$status"
}

main() {
    local mode=install
    PATH=/usr/sbin:/usr/bin:/sbin:/bin
    export PATH LC_ALL=C.UTF-8
    unset CDPATH GREP_OPTIONS TMPDIR
    umask 022
    # Nothing that runs here may read what is left of this script when it comes through a pipe.
    exec < /dev/null

    FROM="" VERSION="" PUBLIC_URL="" WITH_SSH=no KEEP="" WAIT=120 BACKUPS=/var/backups/blood-source
    TEST_KEY="" PAUSE_AT="" PROTOCOLS="=https" WORK="" BRING_BACK=no LOCKED=no SETTINGS="" EARLIER=""
    value_of() { [ "$#" -ge 2 ] && [ -n "$2" ] || die "$1 needs a value. See --help."; }
    while [ "$#" -gt 0 ]; do
        case $1 in
            --from) value_of "$@"; FROM=$2; shift ;;
            --version) value_of "$@"; VERSION=${2#v}; shift ;;
            --public-url) value_of "$@"; PUBLIC_URL=${2%/}; shift ;;
            --backup-dir) value_of "$@"; BACKUPS=${2%/}; shift ;;
            --keep) value_of "$@"; KEEP=$2; shift ;;
            --wait) value_of "$@"; WAIT=$2; shift ;;
            --ssh) WITH_SSH=yes ;;
            --uninstall) mode=uninstall ;;
            --test-key) value_of "$@"; TEST_KEY=$2; shift ;;
            --test-source) value_of "$@"; SOURCE=$2 PROTOCOLS="=http,https"; shift ;;
            --test-pause-at) value_of "$@"; PAUSE_AT=$2; shift ;;
            -h | --help) usage; exit 0 ;;
            *) die "There is no option $1. See --help." ;;
        esac
        shift
    done
    [[ $KEEP =~ ^([1-9][0-9]{0,5})?$ ]] || die "--keep needs a number from 1 up."
    [[ $WAIT =~ ^[1-9][0-9]{0,5}$ ]] || die "--wait needs a number of seconds."
    [[ $VERSION =~ ^([0-9][0-9A-Za-z.+-]*)?$ ]] || die "$VERSION is not a version."
    [[ $BACKUPS =~ ^/[A-Za-z0-9._/-]+$ ]] || die "--backup-dir needs an absolute path of letters, digits, dots, dashes and underscores."
    [[ $PUBLIC_URL =~ ^(https?://[][A-Za-z0-9.:-]+)?$ ]] || die "--public-url needs an address without a path, such as https://git.example.com."
    [ "$(id -u)" -eq 0 ] || die "This needs the rights of root. Run it as: sudo bash install.sh"

    trap finish EXIT
    trap 'warn "install.sh ended early, at line $LINENO"' ERR
    trap 'exit 130' INT
    trap 'exit 143' TERM HUP
    WORK=$(mktemp -d /tmp/blood-source-install.XXXXXXXXXX)
    if [ "$mode" = uninstall ]; then uninstall; else install_or_upgrade; fi
}

# On one line, so that a download that was cut short runs nothing at all.
{ main "$@"; exit; }
