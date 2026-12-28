#!/usr/bin/env python3
"""A server that knows only how runners join: standin.py ADDRESS PORT STATE_FILE

STATE_FILE is JSON with what it was asked, for the test to read. A file STATE_FILE.approve approves all runners.
It ends by itself after 15 minutes, so that a test that was killed leaves nothing.
"""

import hashlib
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BASE = "/api/blood-source/v1/runner/"
CODE = "bs_code_good"


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    file = None
    runners, asked, lock = {}, [], threading.Lock()

    def log_message(self, *_):
        pass

    def reply(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def handle_one(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        secret = (self.headers.get("Authorization") or "").removeprefix("Bearer ")
        hashed = hashlib.sha256(secret.encode()).hexdigest()
        what = self.path.removeprefix(BASE)
        with self.lock:
            if Path(f"{self.file}.approve").exists():
                for r in self.runners.values():
                    r["state"] = "approved"
            if what == "join":
                if body.get("code") not in (None, CODE):
                    answer = 422, {"code": "bad-code", "message": "This code does not work."}
                else:
                    r = self.runners.setdefault(body["secret_hash"], {"uuid": f"r-{len(self.runners) + 1}", "state": "approved" if body.get("code") else "pending", **body})
                    answer = 200, {"uuid": r["uuid"], "state": r["state"]}
            elif hashed not in self.runners:
                answer = 401, {"code": "bad-credentials", "message": "Nobody is known by this secret."}
            elif what == "leave":
                del self.runners[hashed]
                answer = 200, {}
            elif what == "self":
                r = self.runners[hashed]
                answer = 200, {"uuid": r["uuid"], "state": r["state"], "name": r["name"]}
            else:
                answer = 204, {}
            self.asked.append([what, answer[0]])
            new = f"{self.file}.new"
            Path(new).write_text(json.dumps({"runners": list(self.runners.values()), "asked": self.asked[-200:]}))
            os.replace(new, self.file)
        self.reply(*answer)

    do_GET = do_POST = handle_one


if __name__ == "__main__":
    Handler.file = sys.argv[3]
    threading.Timer(900, lambda: os._exit(0)).start()
    ThreadingHTTPServer((sys.argv[1], int(sys.argv[2])), Handler).serve_forever()
