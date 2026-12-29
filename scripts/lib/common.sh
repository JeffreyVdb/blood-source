# shellcheck shell=bash
# Shared by the scripts in scripts/. Source it, do not run it.

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
build_dir=$root/build
cache_dir=${BLOOD_SOURCE_CACHE:-${XDG_CACHE_HOME:-$HOME/.cache}/blood-source}
# In CI, actions/cache restores and saves build/downloads. Locally, share verified downloads across checkouts.
# shellcheck disable=SC2034
if [ -n "${CI:-}" ]; then
    downloads_dir=$build_dir/downloads
else
    downloads_dir=$cache_dir/downloads
fi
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

# Builds (if missing) a shared clang wrapper for target so BLOOD_CC has one stable path and mtime across checkouts.
prepare_cc() { # target
    local target=$1 sysroot clang_bin content key dir wrapper lock_file
    sysroot=$("$root/scripts/sysroot" "$target")
    clang_bin=$(command -v clang)
    content=$(printf '#!/bin/sh\nexec "%s" --sysroot="%s" "$@"\n' "$clang_bin" "$sysroot")
    key=$(printf '%s\n%s\n' "$content" "$("$clang_bin" --version | head -n 1)" | sha256sum | cut -c1-12)
    dir=$cache_dir/cc/$target-$key
    wrapper=$dir/clang
    if [ -x "$wrapper" ] && [ "$(cat "$wrapper" 2>/dev/null)" = "$content" ]; then
        printf '%s\n' "$wrapper"
        return
    fi
    mkdir -p "$dir"
    lock_file=$cache_dir/cc/.lock
    (
        flock 9
        if [ ! -x "$wrapper" ] || [ "$(cat "$wrapper" 2>/dev/null)" != "$content" ]; then
            printf '%s\n' "$content" > "$wrapper.$$"
            chmod +x "$wrapper.$$"
            mv -f "$wrapper.$$" "$wrapper"
        fi
    ) 9>"$lock_file"
    printf '%s\n' "$wrapper"
}

# Installs the web interface's packages, unless those of this lock file are there already.
install_web() {
    local sum node_key stamp cached lock_file
    [ -f "$root/web/package.json" ] || die "web/package.json is missing"
    have npm || die "npm is needed for web/. Run scripts/setup for help."
    sum=$(sha256sum < "$root/web/package-lock.json" | awk '{ print $1 }')
    node_key=$(printf '%s-%s' "$(node -v)" "$(uname -m)" | tr -cs 'A-Za-z0-9._-' '-')
    stamp=${node_key}-${sum}
    if [ "$(cat "$root/web/node_modules/.blood-source-lock" 2>/dev/null)" = "$stamp" ]; then
        return
    fi
    if [ -z "${CI:-}" ]; then
        cached=$cache_dir/web/node_modules-$stamp
        lock_file=$cache_dir/web/.lock
        mkdir -p "$cache_dir/web"
        (
            flock 9
            if [ "$(cat "$cached/.blood-source-lock" 2>/dev/null)" != "$stamp" ]; then
                local staging
                staging=$(mktemp -d "$cache_dir/web/.stage-XXXXXX")
                trap 'rm -rf "$staging"' EXIT
                cp "$root/web/package.json" "$root/web/package-lock.json" "$staging/"
                (cd "$staging" && npm ci --no-audit --no-fund)
                printf '%s\n' "$stamp" > "$staging/node_modules/.blood-source-lock"
                rm -rf "$cached"
                mv "$staging/node_modules" "$cached"
            fi
        ) 9>"$lock_file"
        rm -rf "$root/web/node_modules"
        cp -a --reflink=auto "$cached" "$root/web/node_modules"
        return
    fi
    (cd "$root/web" && npm ci --no-audit --no-fund)
    mkdir -p "$root/web/node_modules"
    printf '%s\n' "$stamp" > "$root/web/node_modules/.blood-source-lock"
}

# Builds the web interface and packs it for the server.
build_web() {
    install_web
    "$root/scripts/pack-i18n"
    (cd "$root/web" && npm run build)
    "$root/scripts/pack-web"
}

# Packs a minimal placeholder web.inc (plus THIRD-PARTY-NOTICES.md as /licences.txt) without building web/.
pack_empty_web() {
    if have node; then
        "$root/scripts/pack-web" --empty
        return
    fi
    python3 - "$root" <<'PY'
import gzip, hashlib, os, pathlib, sys
root = pathlib.Path(sys.argv[1])
target = root / "server" / "generated" / "web.inc"
not_built = (
    '<!doctype html>\n'
    '<html lang="en">\n'
    '<meta charset="utf-8">\n'
    '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
    '<title>Web interface not built: Blood Source</title>\n'
    '<h1>The web interface is not in this build</h1>\n'
    '<p>The server works, but it was built without its web interface.</p>\n'
    '<p>To add it, run <code>npm ci</code> and <code>npm run build</code> in <code>web/</code>, '
    'then <code>scripts/pack-web</code>, and build the server again.</p>\n'
    '</html>\n'
).encode()
files = [
    ("/index.html", "text/html; charset=utf-8", not_built),
    ("/licences.txt", "text/plain; charset=utf-8", (root / "THIRD-PARTY-NOTICES.md").read_bytes()),
]
def literal(raw):
    if not raw:
        return '""'
    return "\n".join(
        '"' + "".join(f"\\{b:03o}" for b in raw[i:i + 64]) + '"'
        for i in range(0, len(raw), 64)
    )
def pack_gz(raw):
    buf = bytearray(gzip.compress(raw, compresslevel=9, mtime=0))
    buf[9] = 255
    return bytes(buf)
data, table = [], []
for idx, (path, ctype, plain) in enumerate(files):
    gz = pack_gz(plain)
    forms = [plain, gz if len(gz) < len(plain) * 0.95 else None, None]
    cells = []
    for fidx, form in enumerate(forms):
        if form is None:
            cells.append('{0, 0, ""}')
        else:
            data.append(f"static const unsigned char web_{idx}_{fidx}[] =\n{literal(form)};")
            digest = hashlib.sha256(form).hexdigest()[:32]
            cells.append(f'{{web_{idx}_{fidx}, {len(form)}, "{digest}"}}')
    table.append(f'  {{"{path}", "{ctype}", 0, {{{", ".join(cells)}}}}},')
target.parent.mkdir(parents=True, exist_ok=True)
content = (
    "/* Made by scripts/build --no-web. Do not edit. */\n"
    + "\n".join(data) + "\n"
    + "static const struct web_file web_files[] = {\n"
    + "\n".join(table) + "\n};\n"
)
if not target.exists() or target.read_text(encoding="utf-8") != content:
    tmp = target.with_name(f"{target.name}.new.{os.getpid()}")
    tmp.write_text(content, encoding="utf-8")
    tmp.replace(target)
stamp = root / "build" / "web.packed"
stamp.parent.mkdir(parents=True, exist_ok=True)
stamp.write_text("empty\n", encoding="utf-8")
print("Packed a page that says the web interface was not built.")
PY
}

mkdir -p "$build_dir"
