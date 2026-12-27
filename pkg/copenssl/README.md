# copenssl

The system's OpenSSL for Blood: random bytes, SHA-256, scrypt, signatures by public keys, and requests over HTTPS and HTTP.

```blood
provide { copenssl.Sys } {
    let version = copenssl.load()?
    let reply = copenssl.send(copenssl.Request { host: "example.com", target: "/" }, .None, .{})?
}
```

## Loading

Nothing links to OpenSSL and its headers are not needed to build. The first call opens `libssl.so.4` and `libcrypto.so.4`, or both in version 3, with `dlopen`. A program calls `load` when it starts, to say in time that they are missing. The functions used are public and documented in OpenSSL 3.0 and 4.0.

`native/openssl_api.h` declares them. `tests/oidc/run.py` compares it with the headers of OpenSSL if they are installed.

## How it behaves

- `verify` returns only if the signature is right. A key that is too short, an error of OpenSSL and a wrong signature are all failures.
- RSA keys have 2048 to 8192 bits.
- `scrypt` takes turns: no more than `at_once` run in the process, and others wait up to `wait_ms`, then get `Busy`.
- `send` makes one request on a connection of its own, with TLS 1.2 or newer. It checks the certificate and the host name. One time limit holds for everything, from the lookup of the name to the last byte. If a host has several addresses, each gets a fair share of the time.
- With `is_plain` it speaks HTTP without TLS and needs no OpenSSL. Then nobody checks who answers, and whoever sits in between can read everything. An answer has to say how long it is.
- An answer that is too large, ends early or is ambiguous about its length is a failure. Redirects are not followed.
- `Failure.kind` tells apart a name without an address, no connection, a certificate that is refused, and time that ran out. `Failure.why` has the reason of OpenSSL or of the system, and never a key, a password or content.
- A server that closes the connection does not end the program with SIGPIPE.

The lookup of a name cannot be cancelled. When its time runs out, its thread goes on in the background until the system answers. There are at most 32 of them.
