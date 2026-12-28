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
    without_the_worker(top)
    shutil.copytree(top / "new", top / "wrong-signer")
    sign(top / "wrong-signer", top / "wrong")
    shutil.copytree(top / "new", top / "damaged")
    with next((top / "damaged").glob("*.tar.gz")).open("ab") as archive:
        archive.write(b"changed")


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


def without_the_worker(top):
    """The old version as it was: with one service, which makes no directories for a second one, and with a script that
    knows of one."""
    def change(files):
        (files / "blood-source-worker.service").unlink()
        unit = files / "blood-source.service"
        both = "StateDirectory=blood-source blood-source/work blood-source/repositories\n"
        assert unit.read_text().count(both) == 1
        unit.write_text(unit.read_text().replace(both, "StateDirectory=blood-source\n"))

    text = (ROOT / "install.sh").read_text()
    both = "UNITS=(blood-source.service blood-source-worker.service)\n"
    assert text.count(both) == 1
    (top / "install-old.sh").write_text(text.replace(both, "UNITS=(blood-source.service)\n"))
    (top / "old").rename(top / "old-with-worker")
    repacked(top, "old-with-worker", "old", change)
    shutil.rmtree(top / "old-with-worker")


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
