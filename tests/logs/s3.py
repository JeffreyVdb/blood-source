"""One private S3 bucket over HTTPS. The first PUT loses its answer when the forge is killed."""

import hashlib
import hmac
import http.client
import http.server
import json
import re
import ssl
import threading
from pathlib import Path

from logs.jobs import Jobs, wait_until
from oidc.provider import Authority

KEY = "test-key-id"
SECRET = "test-secret+with/slash="
REGION = "us-west-004"


class Request(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def signed(self, body):
        """Check AWS Signature Version 4 independently, including the port, region and payload."""
        stamp = self.headers["x-amz-date"]
        if not re.fullmatch(r"\d{8}T\d{6}Z", stamp or ""):
            return False
        digest = hashlib.sha256(body).hexdigest()
        if self.headers["x-amz-content-sha256"] != digest or self.headers["Host"] != self.server.host:
            return False
        date = stamp[:8]
        scope = f"{date}/{REGION}/s3/aws4_request"
        names = "host;x-amz-content-sha256;x-amz-date"
        headers = "".join(f"{name}:{self.headers[name]}\n" for name in names.split(";"))
        canonical = f"{self.command}\n{self.path}\n\n{headers}\n{names}\n{digest}"
        to_sign = f"AWS4-HMAC-SHA256\n{stamp}\n{scope}\n{hashlib.sha256(canonical.encode()).hexdigest()}"
        key = ("AWS4" + SECRET).encode()
        for part in scope.split("/"):
            key = hmac.digest(key, part.encode(), "sha256")
        signature = hmac.digest(key, to_sign.encode(), "sha256").hex()
        auth = f"AWS4-HMAC-SHA256 Credential={KEY}/{scope},SignedHeaders={names},Signature={signature}"
        return self.headers.get("Authorization", "").replace(", ", ",") == auth

    def serve(self):
        bucket = self.server
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if not re.fullmatch("/builds/artifacts/[0-9a-f]{64}", self.path) or not self.signed(body):
            bucket.rejected.set()
            return self.send_error(403)
        if self.command == "PUT":
            bucket.objects[self.path] = body
            bucket.accepted.set()
            if not bucket.release.wait(60):
                return self.send_error(500)
        elif self.command == "DELETE":
            bucket.objects.pop(self.path, None)
        elif self.path not in bucket.objects:
            return self.send_error(404)
        if self.command == "GET":
            bucket.downloads += 1
        if self.command == "HEAD":
            bucket.heads += 1
        data = bucket.objects[self.path] if self.command in ("HEAD", "GET") else b""
        self.send_response(204 if self.command == "DELETE" else 200)
        self.send_header("Content-Length", str(len(data)))
        try:
            self.end_headers()
            if self.command == "GET":
                self.wfile.write(data)
        except OSError:
            pass  # The first client is killed before we answer.

    do_PUT = do_GET = do_HEAD = do_DELETE = serve


def check(top, torment):
    top.mkdir()
    authority = Authority(top / "tls")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(authority.certificate(["DNS:localhost"]))
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Request) as bucket:
        bucket.socket = context.wrap_socket(bucket.socket, server_side=True)
        bucket.host = f"localhost:{bucket.server_port}"
        bucket.objects = {}
        bucket.heads = bucket.downloads = 0
        bucket.accepted, bucket.release, bucket.rejected = threading.Event(), threading.Event(), threading.Event()
        thread = threading.Thread(target=bucket.serve_forever, daemon=True)
        thread.start()
        world = Jobs(top)
        try:
            exercise(world, bucket, authority.file, torment)
        finally:
            bucket.release.set()
            world.close()
            bucket.shutdown()
            thread.join()


def exercise(world, bucket, ca, torment):
    program = torment.program
    job, = world.furnish(1)
    world.start()
    assert job.upload("older", b"on disk") == (200, 1)
    world.server.stop()
    local_config = world.config.read_text()
    keys = world.top / "keys"
    keys.touch(mode=0o600)
    keys.write_text(f"{KEY}\n{SECRET}\n")
    world.config.write_text(local_config + f"""
[actions]
artifact_storage = "s3"
s3_endpoint = "https://{bucket.host}"
s3_region = "{REGION}"
s3_bucket = "builds"
s3_credentials_file = "{keys}"
s3_ca_file = "{ca}"
""")
    settings = ("--config", world.config, "--data", world.data)
    shown = program("serve", "--check", "--json", *settings)
    assert KEY not in shown and SECRET not in shown
    world.start()
    content = bytes(range(256)) * 8193
    status, number = job.upload("new", content)
    assert status == 200, (status, number)
    wait_until(world, lambda: bucket.accepted.is_set() or bucket.rejected.is_set(), "no PUT reached S3")
    assert not bucket.rejected.is_set(), "invalid S3 path or signature"
    path, = bucket.objects
    stage = world.data / "artifacts" / "0" / str(number)
    assert stage.read_bytes() == bucket.objects[path] == content
    world.server.kill()
    bucket.release.set()
    world.start()
    wait_until(world, lambda: not stage.exists(), "the verified local copy stayed after restart")
    assert list(bucket.objects) == [path], "the interrupted PUT left a second object"

    api = "/api/v1/repos/ada/r/actions/artifacts"
    auth = {"Authorization": "token " + world.tokens["ada"]}
    # Override a server-wide S3 default. Previously offloaded artifacts keep their destination.
    choice = "/api/blood-source/v1/repos/ada/r/actions/artifact-storage"
    local = json.dumps({"mode": "local"})
    assert world.raw("PUT", choice, local, Content_Type="application/json", Authorization="token " + world.tokens["bob"])[0] in (403, 404)
    assert world.raw("PUT", choice, local, Content_Type="application/json", **auth)[0] == 204
    status, kept = job.upload("on-this-server", b"stored locally")
    assert status == 200 and not world.query(f"SELECT * FROM artifact_objects WHERE artifact_id = {kept}")
    assert world.raw("GET", f"{api}/{kept}/zip", **auth)[:2] == (200, b"stored locally")
    assert world.raw("GET", f"{api}/1/zip", **auth)[:2] == (200, b"on disk")
    assert world.raw("GET", f"{api}/{number}/zip")[0] == 404
    assert world.raw("GET", f"{api}/{number}/zip", **auth)[:2] == (200, content)
    heads, downloads = bucket.heads, bucket.downloads
    status, _, headers = world.raw("HEAD", f"{api}/{number}/zip", **auth)
    assert status == 200 and int(headers["Content-Length"]) == len(content)
    assert bucket.heads == heads + 1 and bucket.downloads == downloads
    for extra in [(), ("--full",)]:
        program("doctor", *extra, *settings)
    backups = world.top / "backups"
    backups.mkdir()
    # A crash can leave a local file beside a verified remote object. A bad local copy
    # must not spoil the backup when the bucket still has the right bytes.
    stage.write_bytes(b"!" + content[1:])
    made = json.loads(program("backup", backups, "--json", *settings))
    stage.unlink()
    file = Path("artifacts") / "0" / str(number)
    assert not made["damaged"] and (Path(made["path"]) / file).read_bytes() == content
    assert json.loads(program("backup", "verify", made["path"], "--json"))["ok"]

    before = bucket.downloads
    later = json.loads(program("backup", backups, "--json", *settings))
    assert not later["damaged"] and (Path(later["path"]) / file).samefile(Path(made["path"]) / file)
    assert bucket.downloads == before, "the second backup downloaded the object again"

    # A same-length corruption must never come back as a complete successful response.
    bucket.objects[path] = b"!" + content[1:]
    try:
        assert world.raw("GET", f"{api}/{number}/zip", **auth)[0] >= 500
    except http.client.IncompleteRead as error:
        assert len(error.partial) < len(content)
    bucket.objects[path] = content
    assert world.raw("DELETE", f"{api}/{number}", **auth)[0] == 204
    world.ours("POST", "admin/schedules/cleanup/run")
    wait_until(world, lambda: not bucket.objects and not world.query("SELECT * FROM artifact_objects"), "S3 deletion stayed pending")
    assert not bucket.rejected.is_set()
    world.server.stop()
    world.config.write_text(local_config)
    keys.unlink()
    restored = torment.restored(world, made["path"])
    try:
        assert restored.raw("GET", f"{api}/{number}/zip", **auth)[:2] == (200, content)
        assert not restored.query("SELECT * FROM artifact_objects")
    finally:
        restored.close()
    print("S3: interrupted PUT, local override, verified download, cleanup and restore without the bucket", flush=True)
