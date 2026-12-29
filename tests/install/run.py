#!/usr/bin/env python3
"""Build signed releases for the disposable installation guest or a native CI runner."""

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TARGET = {"x86_64": "linux-x64", "aarch64": "linux-arm64"}[platform.machine()]


def script(name, *words):
    subprocess.run([ROOT / "scripts" / name, *map(str, words)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def sign(directory, key):
    script("sign-release", directory, key)


def version_of(binary):
    said = subprocess.run([binary, "version", "--json"], check=True, stdout=subprocess.PIPE).stdout
    return json.loads(said)["version"]


def make_releases(top, new, old):
    for name in ("key", "wrong"):
        subprocess.run(["ssh-keygen", "-q", "-N", "", "-t", "ed25519", "-C", name, "-f", top / name], check=True)
    shutil.copy(ROOT / "install.sh", top / "install.sh")
    (top / "versions.json").write_text(json.dumps({"new": version_of(new), "old": version_of(old)}))
    for name, binary in (("old", old), ("new", new)):
        shutil.copy(binary, top / f"{name}.bin")
        (top / name).mkdir()
        script("pack-release", binary, TARGET, top / name)
        sign(top / name, top / "key")
    # --check needs only signed metadata for a newer version.
    fixed = top / "fixed"
    fixed.mkdir()
    (fixed / f"blood-source-9.9.9-{TARGET}.tar.gz").touch()
    sign(fixed, top / "key")
    previous_units(top)
    shutil.copy(ROOT / "build/helpers/test_programs", top / "worker_trial")
    # Even running "version" before the checks would leave a mark in the guest.
    probe = top / "probe"
    subprocess.run(["cc", "-x", "c", "-", "-o", probe], check=True, text=True, input="""
        #include <fcntl.h>
        int main(void) { return creat("/run/bs-unverified-program-ran", 0600) < 0; }
    """)
    wrong = top / "wrong-signer"
    wrong.mkdir()
    script("pack-release", probe, TARGET, wrong)
    sign(wrong, top / "wrong")
    # Keep the machine bytes in place, but remove the ELF magic.
    repacked(top, "wrong-signer", "bad-elf", lambda files: (files / "blood-source").write_bytes(b"bad!" + probe.read_bytes()[4:]))
    for name in ("unsigned", "changed-sums", "damaged", "no-hash"):
        shutil.copytree(wrong, top / name)
    (top / "unsigned/SHA256SUMS.sig").unlink()
    # The right key signed a different file.
    shutil.copy(top / "new/SHA256SUMS.sig", top / "changed-sums/SHA256SUMS.sig")
    for name in ("SHA256SUMS", "SHA256SUMS.sig"):
        shutil.copy(top / "new" / name, top / "damaged" / name)
    empty = top / "no-hash"
    archive = next(empty.glob("*.tar.gz"))
    archive.rename(empty / "other")
    sign(empty, top / "key")
    (empty / "other").rename(archive)


def repacked(top, source, name, change):
    """A copy of a release whose archive has other files, signed again."""
    out = top / name
    shutil.copytree(top / source, out)
    archive = next(out.glob("*.tar.gz"))
    with tempfile.TemporaryDirectory() as work:
        subprocess.run(["tar", "xzf", archive, "-C", work], check=True)
        change(next(Path(work).iterdir()))
        subprocess.run(["tar", "czf", archive, "-C", work, *os.listdir(work)], check=True)
    sign(out, top / "key")


def previous_units(top):
    """The last version whose worker shared the server's account."""
    def then(path):
        return subprocess.check_output(["git", "-C", ROOT, "show", f"76a71c350741:{path}"])

    def change(files):
        for name in ("blood-source.service", "blood-source-worker.service"):
            (files / name).write_bytes(then(f"contrib/systemd/{name}"))

    (top / "install-old.sh").write_bytes(then("install.sh"))
    (top / "old").rename(top / "original")
    repacked(top, "original", "old", change)
    shutil.rmtree(top / "original")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary")
    parser.add_argument("--old")
    parser.add_argument("--prepare", type=Path)
    args = parser.parse_args()
    if not args.old:
        # Forwarded headers from another container are untrusted unless the operator opts in.
        field = "BLOOD_SOURCE_HTTP_TRUSTED_PROXIES"
        assert f"{field}=none" in (ROOT / "Containerfile").read_text()
        assert f"{field}: $" + "{" + field + ":-none}" in (ROOT / "compose.yaml").read_text()
        print("ok  the image and Compose both default to trusting no proxy")
        return
    if args.prepare:
        make_releases(args.prepare, args.binary, args.old)
        return
    if os.environ.get("GITHUB_ACTIONS") != "true":
        sys.exit("Install only on disposable machines.")
    with tempfile.TemporaryDirectory(prefix="bs-install-") as out:
        top = Path(out)
        top.chmod(0o755)
        make_releases(top, args.binary, args.old)
        subprocess.run(["sudo", "python3", "-B", Path(__file__).with_name("inside.py"), "machine", top], check=True)


if __name__ == "__main__":
    main()
