"""By hand: a real upgrade from the program of origin/main. Not committed."""
import os, sys, json, unittest, subprocess, time
from pathlib import Path
os.environ["BLOOD_SOURCE_TEST_ROOT"] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tests" / "runner_setup")]
import run as R
NEW, OLD = ROOT / "build/linux-x64/blood-source", ROOT / "upgrade-by-hand/old-blood-source"
R.accounts.BINARY = NEW
B, E = R.BASE, R.ETC
def show(title, *words):
    r = R.sudo(*words); print(f"##### {title}\n{r.stdout}{r.stderr}##### end", flush=True)
class Real(R.Machine):
    def old(self):
        R.BINARY = OLD
        said = self.set_up(); print(said.stderr, flush=True); self.use_small_image()
        R.BINARY = NEW
    def new(self):
        R.BINARY = NEW
        began = time.monotonic()
        said = self.set_up(code=False, check=False); print("UPGRADE", said.returncode, f"{time.monotonic()-began:.0f}s", said.stderr, flush=True)
        self.assertEqual(said.returncode, 0, self.log())
    def state(self, what):
        show(what + " record", "cat", f"{E}/setup.json")
        show(what + " links", "sh", "-c", f"ls -la {B} {B}/home/.local/share/containers/storage {B}/state/runner {B}/state/runner/podman {B}/home/runner; stat -c '%n %s %b' {B}/*.disk; df -k {B}/home {B}/state")
    def test_1_with_a_job(self):
        before = R.world()
        self.old()
        self.assertEqual(self.job("echo made by the old one").end["result"], "success")
        for u in R.UNITS: show("FILE " + u, "cat", u)
        for f in ("setup.json", "runner.toml", "containers.conf"): show(f"FILE {E}/{f}", "cat", f"{E}/{f}")
        show("TABLE", "nft", "--stateless", "list", "table", "inet", R.TABLE)
        show("ACCOUNT", "grep", R.NAME, "/etc/passwd", "/etc/group", "/etc/subuid", "/etc/subgid")
        show("TREE", "find", B, "-maxdepth", "4", "-not", "-path", "*/overlay/*", "-not", "-path", "*/images/*", "-printf", "%M %U:%G %s %p -> %l\n")
        show("ETC", "find", E, "-printf", "%m %u:%g %s %p\n")
        show("GROUPS", "find", R.GROUP, "-maxdepth", "3", "-name", "cgroup.procs", "-printf", "%m %u:%g %p\n")
        show("WANTS", "sh", "-c", f"ls -la /etc/systemd/system/multi-user.target.wants | grep -e bs-runner -e x2drunner")
        self.state("OLD")
        secret = R.sudo("sha256sum", f"{E}/secret").stdout
        with self.running("while [ -e /workspace/wait ]; do sleep 0.1; done; echo through the upgrade") as job:
            self.new()
            self.assertEqual((secret, len(self.server.runners)), (R.sudo("sha256sum", f"{E}/secret").stdout, 1))
            self.release(job)
        print("JOB", job.end, job.starts, job.text())
        self.assertEqual((job.end["result"], job.starts), ("success", 1))
        print("CHECK", R.runner("check").stdout)
        self.state("NEW")
        R.sudo("systemctl", "restart", R.NAME, check=True)
        self.state("RESTARTED")
        self.assertEqual(self.job("echo again").end["result"], "success")
        said = R.runner("remove", "--yes"); print("REMOVE", said.returncode, said.stderr, R.left())
        self.assertEqual((said.returncode, R.left(), R.world() == before), (0, [], True))
    def test_2_full(self):
        self.old()
        with self.running(f"touch /workspace/wait2; {R.Installed.FILL}", body=R.Installed.PLACES) as job:
            self.release(job)
            self.until(lambda: R.Installed.left() == 0, 90)
            R.sudo("systemctl", "kill", "--signal=KILL", "--kill-whom=all", f"{R.NAME}-jobs", R.NAME)
            print("FULL AND KILLED, free:", R.Installed.left(), flush=True)
            # The old one tries again and again.
            end = time.monotonic() + 40
            while time.monotonic() < end and "disk is full" not in self.log(): time.sleep(1)
            print("OLD LOG", self.log()[-2500:], flush=True)
            print("OLD IS", R.sudo("systemctl", "is-active", R.NAME).stdout, job.end, flush=True)
            self.state("FULL")
            self.new()
        print("JOB", job.end, job.text()[-300:])
        self.state("AFTER")
        self.assertEqual(self.job("echo after the full disk").end["result"], "success", self.log())
        print("CHECK", R.runner("check").stdout)
        R.sudo("systemctl", "restart", R.NAME, check=True)
        self.state("RESTARTED")
        self.assertEqual(self.job("echo again").end["result"], "success")
unittest.main(argv=["go"] + sys.argv[1:], verbosity=2)
