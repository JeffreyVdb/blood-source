# shellcheck shell=bash
# Shared by the scripts in scripts/. Source it, do not run it.

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
build_dir=$root/build
# Used by the scripts that source this file.
# shellcheck disable=SC2034
generated_file=$root/server/src/generated/build_info.blood

say() { printf '%s\n' "$*"; }
warn() { printf 'warning: %s\n' "$*" >&2; }
die() {
    printf 'error: %s\n' "$*" >&2
    exit 1
}
have() { command -v "$1" >/dev/null 2>&1; }

# The value of a string field in a Blood manifest.
manifest_field() { # file, field
    local value
    value=$(sed -nE 's/^[[:space:]]*'"$2"':[[:space:]]*"([^"]*)".*/\1/p' "$1" | head -n 1)
    [ -n "$value" ] || die "no $2 in ${1#"$root"/}"
    printf '%s\n' "$value"
}

# The target name of this machine.
host_target() {
    case $(uname -sm) in
        "Linux x86_64") echo linux-x64 ;;
        "Linux aarch64") echo linux-arm64 ;;
        *) die "Blood Source is built on Linux, on x86-64 or arm64. This is $(uname -sm)." ;;
    esac
}

# How many processors this may use. In a job on our own runner nproc counts all of the machine, and the
# control group of the job says how many there are for it. limit: another cpu.max, for tests.
processors() { # [limit]
    local all quota period
    all=$(nproc)
    if { read -r quota period < "${1:-/sys/fs/cgroup/cpu.max}"; } 2>/dev/null && [ "$quota" != max ]; then
        quota=$(((quota + period - 1) / period))
        if [ "$quota" -lt "$all" ]; then all=$quota; fi
    fi
    echo "$all"
}

# Downloads to a file and accepts it only with the expected SHA-256.
# Several can fetch the same file at once: each writes its own, and moves it into place when it is whole.
fetch() { # sha256, output, url...
    local sum=$1 out=$2 part=$2.part.$$ url
    shift 2
    if [ -f "$out" ] && printf '%s  %s\n' "$sum" "$out" | sha256sum --check --status; then return; fi
    mkdir -p "$(dirname "$out")"
    for url in "$@"; do
        # codeberg.org ends downloads over HTTP/2 early at times.
        if ! curl --http1.1 --fail --silent --show-error --location --proto '=http,https' --retry 3 \
            --connect-timeout 20 --max-time 600 --output "$part" "$url"; then
            warn "could not download $url"
            rm -f "$part"
            continue
        fi
        if printf '%s  %s\n' "$sum" "$part" | sha256sum --check --status; then
            mv "$part" "$out"
            return
        fi
        warn "$url does not match expected SHA-256 ($sum)"
        rm -f "$part"
    done
    die "could not download $(basename "$out") with the expected SHA-256"
}

blood_version() { manifest_field "$root/workspace.blood" toolchain; }

# Makes the pinned compiler the `blood` of this script, whatever PATH says.
use_blood() {
    local dir
    dir=$HOME/.blood/toolchains/v$(blood_version)
    [ -x "$dir/blood" ] || die "Blood $(blood_version) is not installed. Run scripts/setup."
    export PATH="$dir:$PATH"
    # It counts with nproc too.
    if [ "$(processors)" -lt "$(nproc)" ]; then
        export BLOOD_JOBSERVER_SLOTS=${BLOOD_JOBSERVER_SLOTS:-$(processors)}
    fi
}

# Writes the version and commit that the program reports. Outside a clone the commit is empty, which
# is how the program, its API and the web interface say that nobody knows it. The file is not in Git.
write_build_info() {
    local version commit release_key new
    version=$(manifest_field "$root/server/package.blood" version)
    commit=
    # Git also looks in the directories above. An unpacked archive in somebody's clone is not of it.
    if [ -z "$(git -C "$root" rev-parse --show-prefix 2>/dev/null)" ]; then
        commit=$(git -C "$root" rev-parse --short=12 HEAD 2>/dev/null) || commit=
    fi
    if [ -n "$commit" ] && [ -n "$(git -C "$root" status --porcelain 2>/dev/null)" ]; then
        commit=$commit-dirty
    fi
    release_key=
    if [ -f "$root/install.sh" ]; then
        release_key=$(sed -nE 's/^RELEASE_KEY="([^"]*)"$/\1/p' "$root/install.sh" | head -n 1)
    fi
    new=$(
        cat <<END
/// Which source this program was built from. Written by scripts/, do not edit.
namespace bs.build_info

pub const VERSION: str = "$version"
pub const COMMIT: str = "$commit"
pub const RELEASE_KEY: str = "$release_key"
END
    )
    if [ ! -f "$generated_file" ] || [ "$(cat "$generated_file")" != "$new" ]; then
        mkdir -p "$(dirname "$generated_file")"
        # A rename, so that a compiler that runs at the same time never reads half a file.
        printf '%s\n' "$new" > "$build_dir/build_info.$$"
        mv "$build_dir/build_info.$$" "$generated_file"
    fi
}

# Installs the web interface's packages, unless those of this lock file are there already.
install_web() {
    local sum
    [ -f "$root/web/package.json" ] || die "web/package.json is missing"
    have npm || die "npm is needed for web/. Run scripts/setup for help."
    sum=$(sha256sum < "$root/web/package-lock.json")
    if [ "$(cat "$root/web/node_modules/.blood-source-lock" 2>/dev/null)" != "$sum" ]; then
        (cd "$root/web" && npm ci --no-audit --no-fund)
        mkdir -p "$root/web/node_modules"
        printf '%s\n' "$sum" > "$root/web/node_modules/.blood-source-lock"
    fi
}

# Builds the web interface and packs it for the server.
build_web() {
    install_web
    "$root/scripts/pack-i18n"
    (cd "$root/web" && npm run build)
    "$root/scripts/pack-web"
}

mkdir -p "$build_dir"
