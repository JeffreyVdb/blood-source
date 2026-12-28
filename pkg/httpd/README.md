# httpd

An HTTP/1.1 and 1.0 server for handlers that block. A handler may query a database, wait for a child process, and read or write bodies of any size without holding them in memory. It uses the parser, router and chunk codec of Blood's `http`, and brings its own connections and threads. It knows nothing of Blood Source.

One thread, the poller, accepts connections and watches the silent ones. It also waits for the bodies of requests and for clients that read their replies slowly. A worker gets a request when all of it is there, and is free as soon as the reply is written, however slowly the client takes it. So neither an idle nor a slow client costs a thread.

A handler begins earlier when the body is larger than 1 MiB, when more than that of one in chunks has come, or when the client asks with `Expect: 100-continue`, so that it can refuse before anything is sent. If it reads the body, it ends there and begins again once the body is whole. So read with `?`, and change nothing before that.

That holds for what fits into memory. A handler that streams calls `call.move_to(.Exchange)` or `call.move_to(.Download)` first and goes on in a lane with threads and places of its own. `.Costly` is a third one, for replies of which the program can afford only a few at once. There a request keeps a thread as long as its client takes, and [the places are shared out](#lanes).

## A site

```blood
namespace hello

priv const HOME: u32 = 1
priv const UPLOAD: u32 = 2

priv layer Hello: httpd.Site needs { httpd.Io, std.sys.Stdio } {
    fn routes(mut b: http.RouterBuilder) fails { http.RouteConflict } {
        b.add(.Get, "/hello/{name}", HOME)?
        // `Pipe`: a body of any length.
        b.add(.Post, "/upload", UPLOAD, http.RoutePolicy { body_plan: http.BodyPlan.Pipe })?
    }

    fn handle(mut call: httpd.Call) fails { httpd.Error } {
        match call.route_id() {
            HOME => call.reply(http.Response.text(200, "Hello, ${call.param_named("name") ?? "you"}\n"))?,
            UPLOAD => {
                let total: u64 = 0
                let buffer = std.bytes.Bytes.new()
                while call.read(mut buffer, 65_536)? > 0 {
                    total += buffer.len()
                    buffer.clear()
                }
                call.reply(http.Response.text(200, "$total bytes\n"))?
            },
            // No reply: the server answers with 404 or 405.
            _ => (),
        }
    }

    fn begin(mut call: httpd.Call) {
        let _ = call.set_header("X-Content-Type-Options", "nosniff")
    }

    fn finished(call: httpd.Call, done: httpd.Done) {
        std.sys.Stdio.eprintln("${call.method()} ${call.raw_path()} ${done.status} ${done.sent}")
    }
}

pub fn main() -> u8 {
    provide { std.sys.Host, std.tasks.PoolTasks, httpd.Sys, httpd.Io.Live, Hello } {
        let stopper = httpd.Stopper.new()
        defer stopper.release()
        try {
            let listener = httpd.bind("127.0.0.1:3000")?
            httpd.serve(move listener, stopper, httpd.Config { workers: 64 })?
        } catch { e => {
            std.sys.Stdio.eprintln("can't serve: $e")
            return 1
        } }
    }
    0
}

test "it greets" {
    provide { std.sys.Stdio.Null, httpd.Io.Memory, Hello } {
        assert httpd.Request.get("/hello/Ada").send()?.text() == "Hello, Ada\n"
        assert httpd.Request.post("/upload", b"12345").in_chunks(2).send()?.text() == "5 bytes\n"
    }
}
```

The program's `package.blood` allows the one C call, `getpeername`, that Blood's `std.sys` doesn't offer:

```blood
Dep { name: "httpd", caps: [.Clock, .Fs, .Net, .Process, .Random, .Scheduler], allow_ffi: true }
```

## Replies

- `call.reply(response)` sends a whole `http.Response`.
- `call.start(status, headers)`, then `call.write(bytes)`: a stream, chunked for HTTP/1.1 and until the connection closes for 1.0. `start_sized` announces the length. `start_events` begins server-sent events.
- `call.flush()` sends what is gathered, `call.pause(ms)` waits and says if the client left or the server is stopping.
- If a handler fails before anything was sent, the client gets the status that fits the `httpd.Error`. If it fails later, the connection is closed, so the client does not treat a partial reply as complete.

Header names and values are checked in `call.set_header`, `http.HeaderBuf` and `Response.with_header`. Don't write to `Response.headers` by hand: that is raw text.

## Limits

All in `httpd.Config`. `workers`, `exchanges`, `downloads`, `uploads`, `costly` and `waiting` are the maximum threads of the six lanes. For `Lane.Short`, a hot primary pool sized to the available CPUs (`clamp(width * 4, 4, 32)`, capped by `workers`) handles fast bursts without excessive contention, while overflow workers up to `workers` and placed-lane workers (`exchanges`, `downloads`, `uploads`, `costly`, `waiting`) spawn lazily on demand when blocking work arrives. When all workers are busy, requests wait in a queue; when that is full or they waited too long, they get 503 with `Retry-After`. At `max_connections` new ones wait in the kernel. A client must move `min_progress` bytes in each `body_ms` or `write_ms` of waiting; `call.limit_wait` changes that for one request and `call.limit_body` its largest body.

A client can be `max_behind` bytes behind with its reply before the handler has to wait for it, and `max_held` is the most that is kept for all of them together. Beyond that, whoever has the most loses the largest.

## Lanes

A request that finds no place in its lane waits for `place_ms`, then gets 503. `Site.who` says for whom it counts, which is the address unless the site knows better, as behind a proxy.

- One address has at most three quarters of a lane. `Lane.Waiting` has no such limit: the site decides who may wait before it moves a request there.
- Slow is who moves less than 128 KiB in 8 seconds, or nothing in 4, while the server waits for them. Slow clients keep their place as long as nobody waits for one.
- If somebody waits, slow ones have at most half of the lane, and half of what one address may have. The slowest of the address with the most places end first.

SIGINT and SIGTERM stop the server: it refuses new connections, closes idle ones and lets running requests finish for `drain_ms`. Requests that are still in the queue get 503 once shutdown begins. A second signal ends the process at once.

Not supported: TLS, HTTP/2, and upgrades such as WebSocket. Put a reverse proxy in front for TLS and HTTP/2.

## Tests

`blood test pkg/httpd` runs requests in memory. `tests/httpd/run.py` does it over real sockets, with slow, vanishing and hostile clients; `--asan` and `--tsan` build with a sanitizer, `--bench` measures.
