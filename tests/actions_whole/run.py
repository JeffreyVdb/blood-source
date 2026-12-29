#!/usr/bin/env python3
"""Actions as people have them: the real server, the real `runner run` with rootless Podman, and nothing played.

    tests/actions_whole/run.py [binary] [name...]    the tests whose name contains one of the names

What jobs do is not only seen in their logs: they also tell a witness, which is outside of server and runner. It needs what
tests/runner needs, and says or fails in the same way without. Python's standard library and git only.

RUNNER_TEST_STORE            where to keep images between runs
"""

import collections
import json
import re
import select
import socket
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accounts import run as accounts  # noqa: E402
from actions import run as actions  # noqa: E402
from repos.run import b64, git  # noqa: E402
from runner import run as runners  # noqa: E402

ONE, OWN = actions.ONE, actions.OWN
CHECKOUT, CACHE, UPLOAD, DOWNLOAD = (f"actions/{name}@{runners.ACTIONS[name]}" for name in ("checkout", "cache", "upload-artifact", "download-artifact"))


class Witness:
    """Jobs tell it where they are, and can wait here until the test lets them go on."""

    def __init__(self):
        self.seen, self.open, self.changed = [], set(), threading.Condition()
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                _, what, name = self.path.split("/", 2)
                with owner.changed:
                    owner.seen.append(name)
                    owner.changed.notify_all()
                    if what == "wait":
                        owner.changed.wait_for(lambda: name in owner.open, 300)
                try:
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(b"yes\n")
                except OSError:
                    pass

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.http.daemon_threads = True
        self.port = self.http.server_address[1]
        threading.Thread(target=self.http.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def let_go(self, name):
        with self.changed:
            self.open.add(name)
            self.changed.notify_all()

    def wait_for(self, name, seconds=90):
        with self.changed:
            return self.changed.wait_for(lambda: name in self.seen, seconds)

    def count(self):
        with self.changed:
            return collections.Counter(self.seen)

    def close(self):
        self.http.shutdown()
        self.http.server_close()


class Way:
    """The connection between server and runner, which a test can cut. It keeps the same address while the server gets
    another one with each start, and it notes every line that the server said it has."""

    def __init__(self, target):
        self.target, self.lock = target, threading.Lock()
        self.links, self.is_cut, self.swallow = set(), False, 0
        # By job and number: what was sent, once an answer said that it is kept.
        self.kept, self.wrong = {}, []
        self.listener = socket.create_server(("127.0.0.1", 0), backlog=64)
        self.port = self.listener.getsockname()[1]
        self.url = f"http://127.0.0.1:{self.port}"
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            try:
                link, _ = self.listener.accept()
            except OSError:
                return
            threading.Thread(target=self._pass_on, args=(link,), daemon=True).start()

    def _pass_on(self, near):
        far = None
        try:
            if self.is_cut:
                return
            far = socket.create_connection(self.target(), timeout=10)
            far.settimeout(None)
            with self.lock:
                self.links |= {near, far}
            self._copy(near, far)
        except OSError:
            pass
        finally:
            with self.lock:
                self.links -= {near, far}
            for s in (near, far):
                if s:
                    s.close()

    def _copy(self, near, far):
        asked, said, is_lines, open_ends = b"", b"", None, {near, far}
        while open_ends:
            for s in select.select(list(open_ends), [], [])[0]:
                piece = s.recv(65536)
                other = far if s is near else near
                if s is near and is_lines is None and piece:
                    is_lines = piece.startswith(f"POST {OWN}/runner/jobs/".encode()) and b"/lines " in piece[:200]
                if is_lines:
                    asked, said = (asked + piece, said) if s is near else (asked, said + piece)
                    self._note(asked, said)
                if s is far and self.swallow > 0 and is_lines is not None and piece:
                    # The server did it, and the runner never hears.
                    self.swallow -= 1
                    return
                if piece:
                    other.sendall(piece)
                else:
                    open_ends.discard(s)
                    other.shutdown(socket.SHUT_WR)

    def _note(self, asked, said):
        head, _, answer = said.partition(b"\r\n\r\n")
        if not head.startswith(b"HTTP/1.1 200 ") or not answer.endswith(b"}"):
            return
        top, _, body = asked.partition(b"\r\n\r\n")
        job, sent, following = int(re.search(rb"/jobs/(\d+)/lines", top)[1]), json.loads(body), json.loads(answer)["next"]
        with self.lock:
            kept = self.kept.setdefault(job, {})
            for number, (at, step, text) in enumerate(sent["lines"], sent["first"]):
                if number < following and kept.setdefault(number, (at, step, text)) != (at, step, text):
                    self.wrong.append((job, number, kept[number], text))

    def cut(self):
        """Every connection that is there now ends at once."""
        with self.lock:
            for s in self.links:
                try:
                    s.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

    def close(self):
        # Without this, `accept` in the other thread goes on.
        self.listener.shutdown(socket.SHUT_RDWR)
        self.listener.close()
        self.cut()


class Case(actions.Case):
    slots = 3

    def setUp(self):
        self.directory = Path(tempfile.mkdtemp(dir=runners.WORLD.temporary))
        self.way = Way(lambda: self.server_address())
        self.addCleanup(self.way.close)
        self.witness = Witness()
        self.addCleanup(self.witness.close)
        self.site = runners.reach(self, self.way.port)
        super().setUp()
        self.with_actions()
        self.ask("bob", "POST", f"{ONE}/actions/variables/WITNESS", {"value": runners.reach(self, self.witness.port)}, 201)
        # Actions of others come from here, and not from the network.
        self.others = runners.FakeServer(self.directory / "git")
        self.addCleanup(self.others.close)
        for name in runners.ACTIONS:
            self.others.use_repository(f"actions/{name}", runners.WORLD.actions / name)
        machine = self.runner("bench", labels=("small", "node"))
        self.worker = runners.Runner(self.way, self.directory / "runner", slots=self.slots, secret=machine.secret, actions_url=self.others.url)
        self.addCleanup(self.worker.end)

    def server_address(self):
        host, port = self.server.address.rsplit(":", 1)
        return host, int(port)

    def serve(self, **settings):
        return super().serve(BLOOD_SOURCE_PUBLIC_URL=self.site, **settings)

    def push(self, files, branch="main", who="bob", repo="bob/tool", message="Change"):
        """Commits these files on top of the branch and pushes with Git. Answers the commit."""
        here = Path(tempfile.mkdtemp(dir=self.dir))
        url = f"http://{who}:{self.tokens[who]}@{self.server.address}/{repo}.git"
        git(here, "clone", "-q", url, "r")
        here = here / "r"
        git(here, "checkout", "-q", "-B", branch)
        for path, text in files.items():
            (here / path).parent.mkdir(parents=True, exist_ok=True)
            (here / path).write_text(text)
        git(here, "add", "--all")
        git(here, "commit", "-q", "-m", message)
        git(here, "push", "-q", "origin", f"HEAD:{branch}")
        return git(here, "rev-parse", "HEAD")

    def newest(self, event="push", after=0):
        return self.until(lambda: self.rows("SELECT id FROM runs WHERE event = ? AND id > ? ORDER BY id DESC", event, after), f"no run for {event}")[0][0]

    def wait_for_runs(self, look, why):
        # A run can take several waves of containers. Wait for the next job to finish
        # or for the run itself. Each test has its own database and no more pushes here.
        def finished():
            return self.rows("SELECT count(*) FROM jobs WHERE state = 'done'")[0][0]

        while not (found := look()):
            done = finished()
            self.until(lambda: look() or finished() > done, why, 150)
        return found

    def ended(self, run, result, attempt=1):
        """Waits for the end of a run and answers its jobs of this attempt by name."""
        def look():
            return self.rows("SELECT result FROM runs WHERE id = ? AND state = 'done' AND attempt = ?", run, attempt)
        try:
            [(got,)] = self.wait_for_runs(look, f"run {run} attempt {attempt} did not end")
        except AssertionError as error:
            got = str(error)
        jobs = {name: (id, how) for id, name, how in self.rows("SELECT id, name, result FROM jobs WHERE run_id = ? AND attempt = ?", run, attempt)}
        if got != result:
            logs = "\n".join(f"--- {name}: {how}\n{self.text(id)}" for name, (id, how) in jobs.items())
            self.fail(f"the run has {got}, not {result}\n{logs}\n{self.worker.said()[-5000:]}")
        return jobs

    def lines(self, job):
        """All of its log, as people get it: number, step and text of each line."""
        out, at = [], 0
        while True:
            piece = self.ours("bob", "GET", f"{ONE}/actions/jobs/{job}/lines?limit=10000&from={at}")
            out += [(n["number"], n["step"], n["text"]) for n in piece["lines"]]
            if piece["next"] == at:
                return out
            at = piece["next"]

    def text(self, job):
        try:
            return "\n".join(line[2] for line in self.lines(job))
        except AssertionError as e:
            return f"(no log: {e})"

    def checks(self, commit):
        return {s["context"]: s["status"] for s in self.ask("bob", "GET", f"{ONE}/commits/{commit}/status?limit=50")["statuses"]}

    def assert_whole(self):
        """Every log has all lines that were acknowledged, once and in order. Nothing of any job is left."""
        self.assertEqual(self.way.wrong, [])
        for job, kept in self.way.kept.items():
            lines = self.lines(job)
            self.assertEqual([n for n, _, _ in lines], list(range(len(lines))))
            self.assertEqual([(len(lines),)], self.rows("SELECT log_lines FROM jobs WHERE id = ?", job))
            self.assertEqual({n: (step, text) for n, step, text in lines}, {n: (step, text) for n, (_, step, text) in kept.items()}, job)
        self.worker.assert_clean(self)


WHOLE = {
    ".forgejo/workflows/whole.yml": f"""
name: Whole
on: push
env: {{WHO: "${{{{ vars.WHO }}}}"}}
jobs:
  build:
    runs-on: node
    outputs: {{version: "${{{{ steps.say.outputs.version }}}}"}}
    steps:
      - uses: {CHECKOUT}
      - {{id: greet, uses: ./.forgejo/actions/greet, with: {{who: "${{{{ env.WHO }}}}"}}}}
      - id: say
        env: {{KEY: "${{{{ secrets.KEY }}}}"}}
        run: |
          echo "version=$(cat version.txt)-${{{{ steps.greet.outputs.word }}}}" >> $GITHUB_OUTPUT
          echo "the key is [$KEY] and [$(printf %s "$KEY" | base64)]"
          test ${{#KEY}} = 23
          mkdir out && echo "made of $GITHUB_SHA" > out/fruit.txt
          head -c 3000000 /dev/urandom > out/large && sha256sum out/large
          echo "## Built" >> $GITHUB_STEP_SUMMARY
      - uses: {UPLOAD}
        with: {{name: harvest, path: out}}
      - {{uses: {CACHE}, with: {{path: stuff, key: deps-1}}}}
      - run: mkdir -p stuff && echo from the first job > stuff/file
  test:
    needs: build
    runs-on: node
    strategy: {{matrix: {{fruit: [apple, pear]}}}}
    steps:
      - {{uses: {DOWNLOAD}, with: {{name: harvest, path: in}}}}
      - {{id: kept, uses: {CACHE}, with: {{path: stuff, key: deps-1}}}}
      - run: |
          echo "${{{{ matrix.fruit }}}} of ${{{{ needs.build.outputs.version }}}}, hit=${{{{ steps.kept.outputs.cache-hit }}}}"
          cat in/fruit.txt stuff/file; sha256sum in/large
  beside:
    runs-on: small
    services:
      web:
        image: localhost/test-node
        env: {{WORD: "${{{{ secrets.KEY }}}}"}}
        ports: ["18080:8080"]
        entrypoint: node
        command: >-
          -e 'require("http").createServer((q, r) => r.end(String(process.env.WORD.length))).listen(8080)'
    steps:
      - run: |
          i=0; until wget -qO- http://web:8080/ || [ $i = 60 ]; do i=$((i+1)); sleep 0.5; done > got
          echo "web says $(cat got), and $(wget -qO- http://localhost:18080/)"
  called:
    uses: ./.forgejo/workflows/called.yml
    with: {{colour: green}}
    secrets: inherit
  last:
    needs: [build, test, beside, called]
    if: always()
    runs-on: small
    steps:
      - run: echo '${{{{ join(needs.*.result, ' ') }}}} ${{{{ needs.called.outputs.said }}}}'
""",
    ".forgejo/workflows/called.yml": """
on:
  workflow_call:
    inputs: {colour: {type: string}}
    outputs: {said: {value: "${{ jobs.inner.outputs.said }}"}}
jobs:
  inner:
    runs-on: small
    outputs: {said: "${{ steps.x.outputs.said }}"}
    steps:
      - {id: x, env: {KEY: "${{ secrets.KEY }}"}, run: 'echo "said=${{ inputs.colour }}-${#KEY}" >> $GITHUB_OUTPUT'}
""",
    ".forgejo/actions/greet/action.yml": """
inputs: {who: {default: nobody}}
outputs: {word: {value: "${{ steps.w.outputs.word }}"}}
runs:
  using: composite
  steps:
    - {id: w, shell: sh, run: 'echo "hello ${{ inputs.who }}"; echo "word=$(echo ${{ inputs.who }} | tr a-z A-Z)" >> $GITHUB_OUTPUT'}
""",
    "version.txt": "1.2\n",
}


class Whole(Case):
    def test_from_a_push_to_the_last_check(self):
        secret = "a-long/secret+of(bob)42"
        self.private += [secret, b64(secret)]
        self.ask("bob", "PUT", f"{ONE}/actions/secrets/KEY", {"data": secret}, 201)
        self.ask("bob", "POST", f"{ONE}/actions/variables/WHO", {"value": "erin"}, 201)
        commit = self.push(WHOLE)
        jobs = self.ended(self.newest(), "success")
        machine, = self.ours("ada", "GET", "page/admin/runners")["machines"]["list"]
        report = machine["resources"]
        self.assertEqual(report["slots"], self.slots)
        self.assertGreater(report["cpus"], 0)
        self.assertGreaterEqual(report["memory"], report["available"])
        self.assertGreaterEqual(report["disk"], report["disk_used"])
        logs = {name: self.text(id) for name, (id, _) in jobs.items()}
        for text in (secret, b64(secret)):
            self.assertNotIn(text, json.dumps(logs))
        for name, wanted in [("build", ["\nhello erin", "the key is [***] and [***]"]), ("last", ["\nsuccess success success success green-23"]), ("beside", ["web says 23, and 23"]),
                             *[(f"test ({f})", [f"{f} of 1.2-ERIN, hit=true", f"\nmade of {commit}", "\nfrom the first job"]) for f in ("apple", "pear")]]:
            for text in wanted:
                self.assertIn(text, logs[name])
        [large] = set(re.findall(r"^([0-9a-f]{64})  out/large$", logs["build"], re.M))
        self.assertIn(f"\n{large}  in/large", logs["test (pear)"])
        checks = self.checks(commit)
        self.assertEqual(set(checks.values()), {"success"}, checks)
        self.assertEqual(set(checks), {f"Whole / {name} (push)" for name in ("build", "test (apple)", "test (pear)", "beside", "called / inner", "last")})
        self.assertEqual([("## Built",)], self.rows("SELECT trim(content, char(10)) FROM summaries"))
        self.assert_whole()

    def test_what_a_stranger_proposes(self):
        self.private.append("the secret of bob")
        self.ask("bob", "PUT", f"{ONE}/actions/secrets/KEY", {"data": self.private[-1]}, 201)
        self.push({".forgejo/workflows/ci.yml": "name: CI\non: pull_request\njobs:\n  a: {runs-on: small, steps: [{run: echo as bob wrote it}]}\n"})
        self.ask("carol", "POST", f"{ONE}/forks", {}, 202)
        self.until(lambda: self.raw("carol", "GET", "/api/v1/repos/carol/tool")[0] == 200, "there is no fork")
        head = self.push({"new.txt": "hers\n", ".forgejo/workflows/ci.yml": f"""
name: CI
on: pull_request
permissions: write-all
jobs:
  a:
    runs-on: node
    steps:
      - {{uses: {CHECKOUT}, with: {{ref: "${{{{ github.event.pull_request.head.sha }}}}"}}}}
      - env: {{KEY: "${{{{ secrets.KEY }}}}", TOKEN: "${{{{ github.token }}}}", W: "${{{{ vars.WITNESS }}}}"}}
        run: |
          curl -s $W/mark/stranger; cat new.txt; echo "key=[$KEY]"
          ask() {{ curl -s -o /dev/null -w "$1 %{{http_code}}\\n" -X $1 -H "Authorization: token $TOKEN" -H "Content-Type: application/json" -d "$3" $GITHUB_API_URL/repos/bob/tool$2; }}
          ask GET ""
          ask POST /issues '{{"title":"x"}}'
"""}, "new", "carol", "carol/tool")
        self.ask("carol", "POST", f"{ONE}/pulls", {"title": "Mine", "head": "carol:new", "base": "main"}, 201)
        run = self.newest("pull_request")
        # Something that runs after it was proposed shows that nobody only is slow.
        self.push({".forgejo/workflows/other.yml": "name: Other\non: push\njobs:\n  b: {runs-on: small, steps: [{run: 'true'}]}\n"}, branch="other")
        self.ended(self.newest(), "success")
        self.assertEqual(self.ask("bob", "GET", f"{ONE}/actions/runs/{run}")["status"], "waiting")
        self.assertEqual(self.witness.count(), {})
        self.ask("bob", "POST", f"{ONE}/actions/runs/{run}/approve")
        jobs = self.ended(run, "success")
        text = self.text(jobs["a"][0])
        for wanted in ("\nhers", "\nkey=[]", "\nGET 200", "\nPOST 403"):
            self.assertIn(wanted, text)
        self.assertEqual(self.witness.count(), {"stranger": 1})
        # The first is about the approval.
        self.assertEqual(self.checks(head), {"CI (pull_request)": "success", "CI / a (pull_request)": "success"})
        self.assert_whole()


# A job tells the witness when it begins and ends, and prints lines that can be counted.
if __name__ == "__main__":
    if len(sys.argv) > 1 and Path(sys.argv[1]).is_file():
        accounts.BINARY = Path(sys.argv[1]).resolve()
    sys.exit(runners.main())
