"""An OpenID Connect provider for tests, which can also misbehave on request.

It needs Python and the `openssl` program, nothing else. It listens on 127.0.0.1 with a
certificate of its own authority and signs in whoever the test chose, without asking.

    with Provider() as provider:
        provider.register("forge", "secret", ["https://git.example.com/callback"])
        provider.person = {"sub": "u1", "email": "ada@example.com", "email_verified": True}
        ...  # Give the server provider.issuer and provider.authority.file as oidc.ca_file.
        back = provider.authorize(url)  # what a browser would be sent back to

A real browser or HTTP client can also open the address itself. To misbehave, set `wrong`, and
`replies` for whole answers. `reset()` makes it honest again.
"""

import base64
import contextlib
import dataclasses
import hashlib
import hmac
import http.server
import json
import os
import re
import secrets
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse

ALGORITHMS = ("RS256", "PS256", "ES256", "EdDSA")


def openssl(*args, data=None):
    done = subprocess.run(["openssl", *map(str, args)], input=data, capture_output=True)
    if done.returncode != 0:
        raise RuntimeError(f"openssl {args[0]}: {done.stderr.decode(errors='replace')}")
    return done.stdout


def base64url(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def encode(value):
    return base64url(json.dumps(value).encode())


class Authority:
    """A certificate authority in a directory. `file` is what clients have to trust."""

    def __init__(self, directory, name="Test Authority"):
        self.directory = directory
        self.key = os.path.join(directory, "ca.key")
        self.file = os.path.join(directory, "ca.pem")
        os.makedirs(directory, exist_ok=True)
        openssl(
            "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes", "-days", "30", "-subj", f"/CN={name}",
            "-addext", "keyUsage=critical,keyCertSign,cRLSign", "-keyout", self.key, "-out", self.file,
        )  # fmt: skip

    def certificate(self, names, expired=False):
        """The path of a file with a key and a certificate for `names`, such as `DNS:localhost`."""
        base = os.path.join(self.directory, secrets.token_hex(4))
        openssl("req", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes", "-subj", "/CN=test", "-keyout", base + ".key", "-out", base + ".csr")
        with open(base + ".ext", "w") as f:
            f.write(f"basicConstraints=CA:FALSE\nextendedKeyUsage=serverAuth\nsubjectAltName={','.join(names)}\n")
            f.write("subjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid\n")
        dates = ("20200101000000Z", "20200201000000Z") if expired else ("20200101000000Z", "20491231000000Z")
        # Only `openssl ca` lets every version choose the dates. It wants a small database.
        with open(base + ".cnf", "w") as f:
            f.write(
                "[ca]\ndefault_ca=here\n[here]\npolicy=any\ndefault_md=sha256\nunique_subject=no\n"
                f"database={base}.db\nserial={base}.srl\nnew_certs_dir={self.directory}\n[any]\ncommonName=supplied\n"
            )
        open(base + ".db", "w").close()
        with open(base + ".srl", "w") as f:
            f.write(f"01{secrets.token_hex(8)}\n")
        openssl(
            "ca", "-batch", "-notext", "-config", base + ".cnf", "-in", base + ".csr", "-cert", self.file, "-keyfile", self.key,
            "-startdate", dates[0], "-enddate", dates[1], "-extfile", base + ".ext", "-out", base + ".crt",
        )  # fmt: skip
        with open(base + ".pem", "wb") as out:
            for part in (".key", ".crt"):
                with open(base + part, "rb") as f:
                    out.write(f.read())
        return base + ".pem"


class SigningKey:
    """A key pair for one algorithm. The `openssl` program makes it and signs with it."""

    def __init__(self, directory, algorithm, key_id=None, bits=2048):
        self.algorithm = algorithm
        self.id = key_id or f"{algorithm.lower()}-{secrets.token_hex(3)}"
        self.path = os.path.join(directory, secrets.token_hex(6) + ".key")
        options = {
            "ES256": ["-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256"],
            "EdDSA": ["-algorithm", "ED25519"],
        }.get(algorithm, ["-algorithm", "RSA", "-pkeyopt", f"rsa_keygen_bits:{bits}"])
        openssl("genpkey", *options, "-out", self.path)

    def numbers(self):
        if self.algorithm in ("RS256", "PS256"):
            modulus = openssl("rsa", "-in", self.path, "-noout", "-modulus").decode().strip().split("=")[1]
            return {"kty": "RSA", "n": base64url(bytes.fromhex(modulus)), "e": "AQAB"}
        point = openssl("pkey", "-in", self.path, "-pubout", "-outform", "DER")
        if self.algorithm == "EdDSA":
            return {"kty": "OKP", "crv": "Ed25519", "x": base64url(point[-32:])}
        return {"kty": "EC", "crv": "P-256", "x": base64url(point[-64:-32]), "y": base64url(point[-32:])}

    def public(self):
        """The key as the provider lists it."""
        return {"kid": self.id, "use": "sig", "alg": self.algorithm, **self.numbers()}

    def public_pem(self):
        return openssl("pkey", "-in", self.path, "-pubout")

    def sign(self, data):
        if self.algorithm == "EdDSA":
            with tempfile.NamedTemporaryFile() as f:
                f.write(data)
                f.flush()
                return openssl("pkeyutl", "-sign", "-rawin", "-inkey", self.path, "-in", f.name)
        options = ["-sigopt", "rsa_padding_mode:pss", "-sigopt", "rsa_pss_saltlen:32"] if self.algorithm == "PS256" else []
        signature = openssl("dgst", "-sha256", *options, "-sign", self.path, data=data)
        return raw_signature(signature) if self.algorithm == "ES256" else signature


def raw_signature(der):
    """r and s with 32 bytes each, from the DER that openssl writes. Both lengths fit one byte."""
    size = der[3]
    r = der[4 : 4 + size]
    s = der[6 + size :]
    return b"".join(int.from_bytes(part, "big").to_bytes(32, "big") for part in (r, s))


@dataclasses.dataclass
class Wrong:
    """What is wrong with the next ID tokens. As it stands: nothing."""

    claims: dict = dataclasses.field(default_factory=dict)  # replaces claims; None removes one
    header: dict = dataclasses.field(default_factory=dict)  # the same for the head
    foreign: bool = False  # signed with a key that nobody published, under a key id that is known
    unsigned: bool = False  # alg none, without a signature
    confused: bool = False  # HS256 with the public key as the secret
    signature: object = None  # a function that changes the signature
    userinfo: dict = dataclasses.field(default_factory=dict)  # replaces claims of userinfo
    metadata: dict = dataclasses.field(default_factory=dict)  # replaces parts of the description
    tokens: dict = dataclasses.field(default_factory=dict)  # replaces parts of the token answer


def replaced(value, changes):
    return {k: v for k, v in {**value, **changes}.items() if v is not None}


@dataclasses.dataclass
class Client:
    secret: str
    redirect_uris: list


class Provider:
    """A running provider. Use it as a context, or call `start` and `stop`."""

    def __init__(self, names=("DNS:localhost", "IP:127.0.0.1"), host="localhost", algorithm="RS256", path="", tls=True, expired=False):
        self.directory = tempfile.mkdtemp(prefix="blood-source-oidc-")
        self.authority = Authority(self.directory)
        self.keys = {}
        self.key = self.add_key(algorithm)
        self.foreign_keys = {}
        self.clients = {}
        self.codes = {}
        self.access = {}
        self.requests = []
        self.secrets = []  # everything that must not show up in a log
        self.lock = threading.Lock()
        self.path = path
        self.person = {"sub": "u1", "email": "ada@example.com", "email_verified": True, "preferred_username": "ada", "name": "Ada Lovelace"}
        self.claims_in_token = None  # names of the claims that go into the ID token, or all of them
        self.auth_methods = ["client_secret_basic", "client_secret_post"]
        self.reset()
        self.server = Server(("127.0.0.1", 0), type("Handler", (Handler,), {"provider": self}))
        self.port = self.server.server_address[1]
        if tls:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(self.authority.certificate(names, expired))
            self.server.tls = context
        self.issuer = f"https://{host}:{self.port}{path}"

    def reset(self):
        """Makes the provider honest again."""
        self.wrong = Wrong()
        self.replies = {}  # path -> function(handler) that answers in its place

    def add_key(self, algorithm, **options):
        """A new key that is listed from now on. Set `key` to sign with it."""
        key = SigningKey(self.directory, algorithm, **options)
        self.keys[key.id] = key
        return key

    def register(self, client_id, secret, redirect_uris):
        self.clients[client_id] = Client(secret, list(redirect_uris))
        self.secrets.append(secret)

    def start(self):
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        return self

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        shutil.rmtree(self.directory, ignore_errors=True)

    def __enter__(self):
        return self.start()

    def __exit__(self, *_):
        self.stop()

    def count(self, path):
        """How many requests came for `path`."""
        with self.lock:
            return sum(1 for r in self.requests if r[1] == self.path + path)

    # What the endpoints answer. Each returns a status and a value for JSON.

    def metadata(self):
        value = {
            "issuer": self.issuer,
            "authorization_endpoint": self.issuer + "/authorize",
            "token_endpoint": self.issuer + "/token",
            "jwks_uri": self.issuer + "/jwks",
            "userinfo_endpoint": self.issuer + "/userinfo",
            "response_types_supported": ["code"],
            "subject_types_supported": ["public"],
            "id_token_signing_alg_values_supported": list(ALGORITHMS),
            "token_endpoint_auth_methods_supported": self.auth_methods,
            "code_challenge_methods_supported": ["S256"],
        }
        return replaced(value, self.wrong.metadata)

    def authorize(self, url):
        """Signs `person` in and returns the address with the code, as a browser would get it."""
        query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query, strict_parsing=True))
        client = self.clients.get(query.get("client_id"))
        if client is None or query.get("redirect_uri") not in client.redirect_uris:
            raise ValueError("unknown client or redirect_uri")
        for name, wanted in (("response_type", "code"), ("code_challenge_method", "S256")):
            if query.get(name) != wanted:
                raise ValueError(f"{name} is not {wanted}")
        if "openid" not in query.get("scope", "").split(" ") or not re.fullmatch(r"[A-Za-z0-9_-]{43}", query.get("code_challenge", "")):
            raise ValueError("no scope openid, or no code_challenge")
        code = secrets.token_urlsafe(24)
        with self.lock:
            self.codes[code] = {**query, "person": dict(self.person), "until": time.time() + 60}
            self.secrets.append(code)
        back = {"code": code, **({"state": query["state"]} if "state" in query else {})}
        return query["redirect_uri"] + ("&" if "?" in query["redirect_uri"] else "?") + urllib.parse.urlencode(back)

    def exchange(self, authorization, fields):
        client_id = self.authenticate(authorization, fields)
        if client_id is None:
            return 401, {"error": "invalid_client"}
        if fields.get("grant_type") != "authorization_code":
            return 400, {"error": "unsupported_grant_type"}
        with self.lock:
            # Even a wrong attempt uses the code up.
            known = self.codes.pop(fields.get("code"), None)
        challenge = base64url(hashlib.sha256(fields.get("code_verifier", "").encode()).digest())
        if (
            known is None
            or known["until"] < time.time()
            or known["client_id"] != client_id
            or known["redirect_uri"] != fields.get("redirect_uri")
            or known["code_challenge"] != challenge
        ):
            return 400, {"error": "invalid_grant", "error_description": f"code {fields.get('code')} is not valid"}
        access = secrets.token_urlsafe(24)
        token = self.id_token(client_id, known)
        with self.lock:
            self.access[access] = known["person"]
            self.secrets += [access, token, fields["code_verifier"]]
        return 200, replaced({"access_token": access, "token_type": "Bearer", "expires_in": 300, "id_token": token}, self.wrong.tokens)

    def authenticate(self, authorization, fields):
        """The client's id if it proved itself in a way that is offered, and in one way only."""
        if authorization is not None:
            if "client_secret_basic" not in self.auth_methods or "client_secret" in fields or not authorization.startswith("Basic "):
                return None
            pair = base64.b64decode(authorization[6:], validate=True).decode().split(":")
            if len(pair) != 2:
                return None
            client_id, secret = map(urllib.parse.unquote_plus, pair)
        else:
            if "client_secret_post" not in self.auth_methods:
                return None
            client_id, secret = fields.get("client_id"), fields.get("client_secret", "")
        client = self.clients.get(client_id)
        return client_id if client and hmac.compare_digest(client.secret.encode(), secret.encode()) else None

    def id_token(self, client_id, known):
        now = int(time.time())
        person = known["person"]
        if self.claims_in_token is not None:
            person = {k: v for k, v in person.items() if k == "sub" or k in self.claims_in_token}
        claims = {"iss": self.issuer, "aud": client_id, "iat": now, "exp": now + 300, **({"nonce": known["nonce"]} if "nonce" in known else {}), **person}
        return self.signed(replaced(claims, self.wrong.claims))

    def signed(self, claims):
        """`claims` as a token, signed as `wrong` says."""
        header = {"typ": "JWT", "alg": self.key.algorithm, "kid": self.key.id}
        if self.wrong.unsigned:
            header["alg"] = "none"
        if self.wrong.confused:
            header["alg"] = "HS256"
        data = f"{encode(replaced(header, self.wrong.header))}.{encode(claims)}".encode()
        if self.wrong.unsigned:
            signature = b""
        elif self.wrong.confused:
            signature = hmac.new(self.key.public_pem(), data, hashlib.sha256).digest()
        else:
            signature = (self.foreign_key() if self.wrong.foreign else self.key).sign(data)
        if self.wrong.signature:
            signature = self.wrong.signature(signature)
        return f"{data.decode()}.{base64url(signature)}"

    def foreign_key(self):
        algorithm = self.key.algorithm
        if algorithm not in self.foreign_keys:
            self.foreign_keys[algorithm] = SigningKey(self.directory, algorithm)
        return self.foreign_keys[algorithm]

    def userinfo(self, authorization):
        with self.lock:
            person = self.access.get((authorization or "").removeprefix("Bearer "))
        if person is None:
            return 401, {"error": "invalid_token"}
        return 200, replaced(person, self.wrong.userinfo)


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    tls = None

    def handle_error(self, request, client_address):
        # A client that refuses the certificate or hangs up is what many tests are about.
        if not isinstance(sys.exc_info()[1], OSError):
            super().handle_error(request, client_address)


class Handler(http.server.BaseHTTPRequestHandler):
    """One connection. The provider it belongs to is an attribute of the class."""

    provider = None
    protocol_version = "HTTP/1.1"
    timeout = 20

    def setup(self):
        # Here and not in the listener, so that a client that is slow to begin holds up nobody.
        if self.server.tls:
            self.request.settimeout(self.timeout)
            self.request = self.server.tls.wrap_socket(self.request, server_side=True)
        super().setup()

    def handle(self):
        with contextlib.suppress(OSError):
            super().handle()

    def finish(self):
        with contextlib.suppress(OSError):
            super().finish()
        self.request.close()

    def log_message(self, *_):
        pass

    def answer(self, method):
        p = self.provider
        path, _, query = self.path.partition("?")
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
        with p.lock:
            p.requests.append((method, path, query, dict(self.headers), body))
        if not path.startswith(p.path):
            return self.reply(404, {"error": "not found"})
        path = path[len(p.path) :]
        if path in p.replies:
            return p.replies[path](self)
        if method == "GET" and path == "/.well-known/openid-configuration":
            return self.reply(200, p.metadata())
        if method == "GET" and path == "/jwks":
            return self.reply(200, {"keys": [k.public() for k in list(p.keys.values())]})
        if method == "GET" and path == "/authorize":
            try:
                return self.redirect(p.authorize(self.path))
            except ValueError as e:
                return self.reply(400, {"error": "invalid_request", "error_description": str(e)})
        if method == "POST" and path == "/token":
            fields = dict(urllib.parse.parse_qsl(body, keep_blank_values=True, strict_parsing=True))
            return self.reply(*p.exchange(self.headers.get("Authorization"), fields))
        if method == "GET" and path == "/userinfo":
            return self.reply(*p.userinfo(self.headers.get("Authorization")))
        return self.reply(404, {"error": "not found"})

    def do_GET(self):
        self.answer("GET")

    def do_POST(self):
        self.answer("POST")

    def reply(self, status, value):
        self.reply_bytes(status, json.dumps(value).encode())

    def reply_bytes(self, status, body, **headers):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        for name, text in headers.items():
            self.send_header(name, text)
        self.end_headers()
        self.wfile.write(body)

    def redirect(self, address):
        self.reply_bytes(302, b"", Location=address)
