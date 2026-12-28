"""An example server for large.mjs: repositories with files in Git LFS, some of which the server does not have, with
locks, files that nothing uses and a history with large files in ordinary commits.

Run it to look around: `tests/web/large.py BINARY`. git-lfs is not needed: the protocol is spoken by hand.
"""

import hashlib
import json
import os
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from git.world import World  # noqa: E402
from lfs.pictures import png  # noqa: E402
from programs import write_program  # noqa: E402
from web import example  # noqa: E402
from web.example_history import ADA, BO, Story  # noqa: E402

KIND = "application/vnd.git-lfs+json"
ATTRIBUTES = "*.png filter=lfs diff=lfs merge=lfs -text\n*.log filter=lfs diff=lfs merge=lfs -text\n*.mp4 filter=lfs diff=lfs merge=lfs -text\n"
README = """# Gallery

![The large circuit](drawings/circuit.png)

![Nobody uploaded this one](drawings/lost.png)
"""


def pointer(data):
    return f"version https://git-lfs.github.com/spec/v1\noid sha256:{hashlib.sha256(data).hexdigest()}\nsize {len(data)}\n"


class Large(example.Example):
    def __init__(self, top):
        World.__init__(self, top, people=example.PEOPLE, config="[attachments]\nfile_mb = 1\n", ssh=False, passwords=True)
        # For the removal test only, stop the worker at fsck until the settings are asking Git
        # where the files are used. Hold that page in turn until the worker has finished.
        git = top / "git"
        write_program(git, f"""#!/bin/sh
for arg do
    case "$arg" in --git-dir=*) gate="${{arg#--git-dir=}}.hold"; break ;; esac
done
if [ -n "$gate" ] && [ -f "$gate" ]; then
    case " $* " in
        *" fsck "*) read -r go < "$gate.worker" ;;
        *" for-each-ref "*" refs/heads/ "*)
            echo go > "$gate.worker"
            mv "$gate" "$gate.reading"
            read -r go < "$gate.page" ;;
    esac
fi
exec "{shutil.which("git")}" "$@"
""")
        self.start(BLOOD_SOURCE_GIT_PROGRAM=str(git))
        self.sessions = {name: self.sign_in(name) for name in example.PEOPLE}
        self.gallery()
        [(gallery,)] = self.query("SELECT id FROM repositories WHERE name = 'gallery'")
        self.slow = self.directory(gallery).with_suffix(".git.hold")
        for name in ("worker", "page"):
            os.mkfifo(f"{self.slow}.{name}")
        for name in ("setup", "guarded", "rules"):
            self.add("ada", name, "", False, self.ordinary(name))
        self.ask("ada", "PUT", "repos/ada/guarded/collaborators/bo", {"permission": "admin"}, 204)
        self.ask("ada", "POST", "repos/ada/guarded/branch_protections", {"rule_name": "main", "enable_push": False}, 201)
        self.ask("ada", "POST", "user/repos", {"name": "nothing", "private": False}, 201)
        self.run_task()

    def gallery(self):
        first, second, lost, movie, log = png(480, 270), png(640, 360), png(90, 90), b"\0movie" * 400_000, b"valve 7 opened\n" * 400
        unused = png(300, 200)
        s = Story()
        s.commit("main", ADA, "Draw a circuit", [(".gitattributes", ATTRIBUTES), ("drawings/circuit.png", pointer(first)), ("README.md", README), ("notes.txt", "Words\n")])
        s.commit("main", BO, "Draw it again, and larger", [
            ("drawings/circuit.png", pointer(second)), ("drawings/new.png", pointer(first)), ("drawings/lost.png", pointer(lost)), ("pump.mp4", pointer(movie)), ("trace.log", pointer(log)),
            ("small.png", png(60, 40)), *[(f"shots/{n:02}.png", pointer(png(96, 64 + n))) for n in range(14)]])
        self.add("ada", "gallery", "Pictures that are large", False, s.stream())
        for data in (first, second, movie, log, unused, *[png(96, 64 + n) for n in range(14)]):
            self.lfs("PUT", f"objects/{hashlib.sha256(data).hexdigest()}/{len(data)}", data)
        for path in ("drawings/circuit.png", "pump.mp4"):
            self.lfs("POST", "locks", json.dumps({"path": path}))

    def lfs(self, method, path, body):
        status, text, _ = self.raw(method, f"/ada/gallery.git/info/lfs/{path}", body, Authorization="Bearer " + self.tokens["ada"],
                                   Accept=KIND, Content_Type=KIND if method == "POST" else "application/octet-stream")
        assert status < 300, (path, status, text)

    def ordinary(self, name):
        s = Story()
        s.commit("main", ADA, "Begin", [("README.md", f"# {name}\n"), ("photo.png", png(700, 500)), ("raw/<b>photo</b>.psd", b"\0" * 90_000)])
        s.commit("main", ADA, "Take the raw one away", gone=["raw/<b>photo</b>.psd"])
        return s.stream()

    def run_task(self):
        """Looks for files that nothing uses, and marks those."""
        self.post("ada", "admin/schedules/large-files/run", {})
        end = time.monotonic() + 60
        while time.monotonic() < end:
            _, text, _ = self.raw("GET", "/api/blood-source/v1/repos/ada/gallery/large-files", Authorization="Bearer " + self.tokens["ada"])
            if json.loads(text)["unused"] == 1:
                return
            time.sleep(0.1)
        raise AssertionError(f"nothing was marked: {text[:500]}")


def main():
    example.accounts.BINARY = Path(sys.argv[1]).resolve()
    import tempfile
    with tempfile.TemporaryDirectory(prefix="blood-source-board-") as top:
        w = Large(Path(top).resolve())
        try:
            print(json.dumps({"address": f"http://{w.server.address}", "people": w.people_for_browsers(), "slow": str(w.slow)}), flush=True)
            w.server.process.wait()
        except KeyboardInterrupt:
            pass
        finally:
            w.close()


if __name__ == "__main__":
    main()
