#!/usr/bin/env python3
"""The real actions against a real server: tests/logs/actions.py UPLOAD DOWNLOAD [binary]

UPLOAD and DOWNLOAD are directories with actions/upload-artifact and actions/download-artifact, unpacked. Their
`dist` runs with node and with what a runner would give it. No job of CI runs this, because it needs both of them
from GitHub. docs/ACTIONS.md says with which versions it was last done.
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from logs.jobs import Jobs  # noqa: E402

UPLOAD = {"name": "artifact", "if-no-files-found": "error", "compression-level": "6", "overwrite": "false", "include-hidden-files": "false", "archive": "true"}
DOWNLOAD = {"merge-multiple": "false", "repository": "ada/r", "run-id": "1", "skip-decompress": "false", "digest-mismatch": "error"}


def run(job, script, usual, ok=True, **inputs):
    """Runs the script of an action. Answers its outputs and what it printed."""
    top = Path(tempfile.mkdtemp(dir=job.world.work))
    env = {"PATH": os.environ["PATH"], "HOME": str(top), "RUNNER_TEMP": str(top), "GITHUB_WORKSPACE": str(top), "GITHUB_OUTPUT": str(top / "out"),
           "GITHUB_REPOSITORY": "ada/r", "GITHUB_RUN_ID": "1", "GITHUB_SERVER_URL": "http://git.localhost", "GITHUB_API_URL": f"http://{job.world.server.address}/api/v1",
           "GITHUB_RETENTION_DAYS": "90", "ACTIONS_RUNTIME_TOKEN": job.runtime_token(), "ACTIONS_RESULTS_URL": f"http://{job.world.server.address}/"}
    for name, value in {**usual, **{k.replace("_", "-"): v for k, v in inputs.items()}}.items():
        env[f"INPUT_{name.upper()}"] = str(value)
    (top / "out").touch()
    done = subprocess.run(["node", script], cwd=top, env=env, capture_output=True, encoding="utf-8", errors="replace", timeout=300)
    assert (done.returncode == 0) == ok, f"{script} {inputs} ended with {done.returncode}:\n{done.stdout}{done.stderr}"
    # name<<delimiter, the value, the delimiter
    lines = (top / "out").read_text().splitlines()
    return {line.split("<<")[0]: lines[i + 1] for i, line in enumerate(lines) if "<<ghadelimiter" in line}, done.stdout


def main():
    if len(sys.argv) not in (3, 4):
        sys.exit(__doc__)
    up, down = Path(sys.argv[1]).resolve() / "dist/upload/index.js", Path(sys.argv[2]).resolve() / "dist/index.js"
    accounts.BINARY = str(Path(sys.argv[3] if len(sys.argv) == 4 else "build/linux-x64/blood-source").resolve())
    top = Path(tempfile.mkdtemp(prefix="bs-actions-"))
    world = None
    try:
        world = Jobs(top)
        first, second = world.furnish(2)
        world.start()
        files = world.work / "files"
        (files / "deep" / "er").mkdir(parents=True)
        (files / "a.txt").write_text("a\n")
        (files / "deep" / "er" / "é b.bin").write_bytes(os.urandom(30_000_000))
        (files / "empty").touch()

        def same(where):
            for f in files.rglob("*"):
                if f.is_file():
                    assert (where / f.relative_to(files)).read_bytes() == f.read_bytes(), f"{f} came back in another form"

        # Several blocks, because random bytes do not get smaller.
        out, _ = run(first, up, UPLOAD, name="all of it", path=files, retention_days=3)
        [row] = world.ask("ada", "GET", "repos/ada/r/actions/runs/1/artifacts")
        assert row["id"] == int(out["artifact-id"]) and row["digest"] == "sha256:" + out["artifact-digest"] and row["size_in_bytes"] > 30_000_000, (out, row)
        print("upload: ok,", row)
        to = world.work / "to"
        run(second, down, DOWNLOAD, name="all of it", path=to)
        same(to)
        print("download by name: ok")

        _, text = run(second, up, UPLOAD, ok=False, name="all of it", path=files / "a.txt")
        print("the same name again:", [line for line in text.splitlines() if "::error" in line])
        out, _ = run(first, up, UPLOAD, name="all of it", path=files / "a.txt", overwrite="true")
        assert [r["id"] for r in world.ask("ada", "GET", "repos/ada/r/actions/artifacts")] == [int(out["artifact-id"])]
        print("overwrite: ok")

        run(first, up, UPLOAD, path=files / "deep/er/é b.bin", archive="false")
        run(first, up, UPLOAD, path=files / "empty", archive="false")
        to = world.work / "every"
        run(second, down, DOWNLOAD, path=to)
        assert (to / "all of it" / "a.txt").read_text() == "a\n"
        name = "é b.bin"
        assert (to / name / name).read_bytes() == (files / "deep/er" / name).read_bytes() and (to / "empty" / "empty").read_bytes() == b""
        print("a file as it is, an empty one, and download of all: ok")
        to = world.work / "ids"
        run(second, down, DOWNLOAD, path=to, artifact_ids=out["artifact-id"])
        assert next(to.rglob("a.txt")).read_text() == "a\n"
        to = world.work / "raw"
        run(second, down, DOWNLOAD, path=to, name="all of it", skip_decompress="true")
        raw = next(p for p in to.rglob("*") if p.is_file())
        assert hashlib.sha256(raw.read_bytes()).hexdigest() == out["artifact-digest"], raw
        print("download by number and without unpacking: ok,", raw.name)
        _, text = run(second, down, DOWNLOAD, ok=False, name="missing", path=to)
        print("one that is not there:", [line for line in text.splitlines() if "::error" in line])
        assert not world.server.problems(), world.server.problems()
        print(json.dumps(world.ask("ada", "GET", "repos/ada/r/actions/artifacts"), indent=1))
    finally:
        if world:
            world.close()
        shutil.rmtree(top)


if __name__ == "__main__":
    main()
