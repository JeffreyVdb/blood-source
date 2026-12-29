/* A small pool around SQLite, made so that Blood needs few and coarse calls.
 *
 * One connection writes and N connections read. A caller hands over a whole
 * batch of statements in one buffer and gets all results back in one buffer.
 * Everything between those two points (choosing a connection, waiting for it,
 * binding, stepping, committing) happens here.
 *
 * What the pool promises:
 *  - A success is reported only after SQLite has committed, with
 *    synchronous=FULL, so after the write-ahead log was synced.
 *  - A connection is used by one thread at a time.
 *  - After an I/O error that can leave the disk and the page cache in
 *    disagreement, or a corrupt file, the pool refuses to write until it is
 *    opened again.
 */
#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif

#include "sqlite3.h"

#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/eventfd.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

/* Failures of the pool itself. SQLite's own codes stay below 10000.
 * csqlite/error.blood has the same list. */
enum {
    CSQ_WAIT = 10001,        /* no connection came free in time */
    CSQ_USAGE = 10002,       /* the call was used wrongly */
    CSQ_TRANSACTION = 10003, /* the transaction is unknown or has ended */
    CSQ_NOT_UTF8 = 10004,    /* stored text is not UTF-8 */
    CSQ_FAILED = 10005,      /* the pool refuses to write after an earlier error */
    CSQ_SETTING = 10006,     /* a connection did not accept a required setting */
    CSQ_OS = 10007           /* a system call outside SQLite failed */
};

/* How many tables, and other sorts of news, a pool can tell apart. */
enum { MAX_WATCHED = 16 };
enum { KIND_EXEC = 0, KIND_QUERY = 1, KIND_RETURNING = 2 };
enum { VAL_NULL = 0, VAL_INT = 1, VAL_REAL = 2, VAL_TEXT = 3, VAL_BYTES = 4 };
enum { OPEN_WRITE = 0, OPEN_CREATE = 1, OPEN_READ = 2, OPEN_INSPECT = 3, OPEN_MEMORY = 4 };
enum { TX_WRITE = 0, TX_EXCLUSIVE = 1, TX_READ = 2 };
enum { ENDING_WAITS = 1, ENDING_CUTS = 2 };

#define MAX_READERS 64
#define MAX_CACHE 1024
#define CHECKPOINT_FRAMES 1000
#define MESSAGE_SIZE 512

struct failure {
    int code;     /* extended SQLite code, or one of CSQ_* */
    int os_error; /* errno, or 0 */
    int64_t at;   /* byte offset in the SQL text, or -1 */
    char message[MESSAGE_SIZE];
};

/* The last failure of this thread. */
static _Thread_local struct failure last;

struct cached {
    uint64_t id;
    size_t len;
    char *text;
    sqlite3_stmt *stmt;
    uint64_t used;
};

struct pool;

struct conn {
    struct pool *pool;
    sqlite3 *db;
    int writer;
    int own_sql;    /* the pool itself is preparing a statement */
    uint64_t tx;    /* id of the transaction that holds this connection, or 0 */
    int tx_reads;   /* that transaction may only read */
    int tx_dead;    /* SQLite rolled it back; only commit and rollback are left */
    int running;    /* a thread is using the transaction right now */
    int ending;     /* a thread is ending the transaction, so nobody else gets in: one of
                     * ENDING_* */
    unsigned touched; /* the watched tables that the open transaction changed, a bit for each */
    struct cached *cache;
    unsigned cached;
    uint64_t clock;
    struct conn *next_free;
};

struct waiter {
    pthread_cond_t ready;
    struct conn *got;
    struct waiter *next;
};

/* Connections of one sort, with those who wait for one in order of arrival. */
struct line {
    struct conn *free;
    struct waiter *first, *final;
};

struct pool {
    pthread_mutex_t lock;
    pthread_cond_t tx_idle; /* some transaction stopped running a statement */
    struct line writers, readers;
    struct conn *conns;
    unsigned count;
    unsigned reader_count;
    int has_writer;
    unsigned wait_ms;
    unsigned cache_cap;
    uint64_t next_tx;
    struct failure failed; /* code is 0 while the pool may write */
    /* The bell: how often each sort of news came. It has a lock of its own, so that nobody who waits
     * for news is in the way of a statement. */
    pthread_mutex_t bell_lock;
    pthread_cond_t bell;
    struct ear *ears;
    uint64_t rung[MAX_WATCHED];
    char *watched[MAX_WATCHED]; /* set before the pool is shared, and never changed */
};

struct buf {
    uint8_t *data;
    size_t len, cap;
    int oom;
};

struct reader {
    const uint8_t *at, *end;
    int bad;
};

/* ---- failures ---------------------------------------------------------- */

static int fail_with(int code, int os_error, const char *message) {
    last.code = code;
    last.os_error = os_error;
    last.at = -1;
    snprintf(last.message, sizeof last.message, "%s", message);
    return code;
}

static int fail_os(const char *what) {
    int e = errno;
    char text[128];
    snprintf(text, sizeof text, "%s failed", what);
    return fail_with(CSQ_OS, e, text);
}

/* Whether the disk can no longer be trusted to hold what SQLite wrote.
 * A failed fsync is the important one: Linux marks the lost pages clean, so
 * the same fsync succeeds when it is tried again. */
static int breaks_trust(int code, int os_error, int writer) {
    switch (code & 0xff) {
    case SQLITE_NOTADB:
        return 1;
    case SQLITE_CORRUPT:
        /* A damaged full-text index can be rebuilt; the file is sound. */
        return code != SQLITE_CORRUPT_VTAB;
    case SQLITE_IOERR:
        if (!writer) return 0;
        switch (code) {
        /* None of these loses anything that was written. */
        case SQLITE_IOERR_NOMEM:
        case SQLITE_IOERR_SHMOPEN:
        case SQLITE_IOERR_SHMSIZE:
        case SQLITE_IOERR_SHMMAP:
        case SQLITE_IOERR_SHMLOCK:
        case SQLITE_IOERR_LOCK:
        case SQLITE_IOERR_RDLOCK:
        case SQLITE_IOERR_CHECKRESERVEDLOCK:
        case SQLITE_IOERR_GETTEMPPATH:
            return 0;
        case SQLITE_IOERR_WRITE:
            /* A full quota is a full disk under another name. */
            return os_error != EDQUOT;
        default:
            return 1;
        }
    default:
        return 0;
    }
}

/* Record a failure of `c` before anything else can overwrite its message. */
static int fail_db(struct conn *c, int code) {
    int os_error = 0;
    int primary = code & 0xff;
    if (primary == SQLITE_IOERR || primary == SQLITE_CANTOPEN || primary == SQLITE_FULL) {
        os_error = sqlite3_system_errno(c->db);
    }
    int at = sqlite3_error_offset(c->db);
    fail_with(code, os_error, sqlite3_errmsg(c->db));
    last.at = at;
    if (c->pool && breaks_trust(code, os_error, c->writer)) {
        pthread_mutex_lock(&c->pool->lock);
        if (c->pool->failed.code == 0) c->pool->failed = last;
        pthread_mutex_unlock(&c->pool->lock);
    }
    return code;
}

/* Copy out the last failure of this thread. Returns the length of its text. */
int64_t csq_last_error(int64_t *out, size_t out_len, uint8_t *text, size_t text_len) {
    if (out_len < 3) return -1;
    size_t n = strlen(last.message);
    if (n > text_len) n = text_len;
    memcpy(text, last.message, n);
    out[0] = last.code;
    out[1] = last.os_error;
    out[2] = last.at;
    return (int64_t)n;
}

/* ---- buffers ----------------------------------------------------------- */

static void put(struct buf *b, const void *data, size_t n) {
    if (b->oom || n == 0) return;
    if (n > b->cap - b->len) {
        size_t cap = b->cap ? b->cap : 256;
        while (cap - b->len < n) {
            if (cap > SIZE_MAX / 2) {
                b->oom = 1;
                return;
            }
            cap *= 2;
        }
        uint8_t *data2 = realloc(b->data, cap);
        if (!data2) {
            b->oom = 1;
            return;
        }
        b->data = data2;
        b->cap = cap;
    }
    memcpy(b->data + b->len, data, n);
    b->len += n;
}

static void put_u8(struct buf *b, uint8_t v) { put(b, &v, 1); }
static void put_u64(struct buf *b, uint64_t v) { put(b, &v, 8); }

static void put_text(struct buf *b, const void *data, size_t n) {
    put_u64(b, n);
    put(b, data, n);
}

static const uint8_t *take(struct reader *r, uint64_t n) {
    if (r->bad || n > (uint64_t)(r->end - r->at)) {
        r->bad = 1;
        return r->end;
    }
    const uint8_t *p = r->at;
    r->at += n;
    return p;
}

static uint8_t take_u8(struct reader *r) {
    const uint8_t *p = take(r, 1);
    return r->bad ? 0 : *p;
}

static uint64_t take_u64(struct reader *r) {
    uint64_t v = 0;
    const uint8_t *p = take(r, 8);
    if (!r->bad) memcpy(&v, p, 8);
    return v;
}

/* Blood's str is always UTF-8. SQLite does not check, so text can come back
 * broken. It is checked here, while a write can still be rolled back. */
static int is_utf8(const uint8_t *s, size_t n) {
    size_t i = 0;
    while (i < n) {
        uint8_t b = s[i];
        if (b < 0x80) {
            i++;
            continue;
        }
        size_t more;
        uint32_t c, least;
        if ((b & 0xe0) == 0xc0) { more = 1; c = b & 0x1f; least = 0x80; }
        else if ((b & 0xf0) == 0xe0) { more = 2; c = b & 0x0f; least = 0x800; }
        else if ((b & 0xf8) == 0xf0) { more = 3; c = b & 0x07; least = 0x10000; }
        else return 0;
        if (more >= n - i) return 0;
        for (size_t k = 1; k <= more; k++) {
            if ((s[i + k] & 0xc0) != 0x80) return 0;
            c = (c << 6) | (s[i + k] & 0x3f);
        }
        if (c < least || c > 0x10ffff || (c >= 0xd800 && c <= 0xdfff)) return 0;
        i += more + 1;
    }
    return 1;
}

/* ---- waiting for a connection ------------------------------------------ */

static struct timespec deadline_in(unsigned ms) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    t.tv_sec += ms / 1000;
    t.tv_nsec += (long)(ms % 1000) * 1000000L;
    if (t.tv_nsec >= 1000000000L) {
        t.tv_sec++;
        t.tv_nsec -= 1000000000L;
    }
    return t;
}

static void cond_init(pthread_cond_t *cond) {
    pthread_condattr_t attr;
    pthread_condattr_init(&attr);
    pthread_condattr_setclock(&attr, CLOCK_MONOTONIC);
    pthread_cond_init(cond, &attr);
    pthread_condattr_destroy(&attr);
}

static struct conn *acquire(struct pool *p, int writer) {
    struct line *l = writer ? &p->writers : &p->readers;
    struct conn *c = NULL;
    pthread_mutex_lock(&p->lock);
    if (l->free) {
        c = l->free;
        l->free = c->next_free;
    } else {
        struct waiter w = {.got = NULL, .next = NULL};
        struct timespec until = deadline_in(p->wait_ms);
        cond_init(&w.ready);
        if (l->final) l->final->next = &w;
        else l->first = &w;
        l->final = &w;
        while (!w.got) {
            if (pthread_cond_timedwait(&w.ready, &p->lock, &until) == ETIMEDOUT) break;
        }
        c = w.got;
        if (!c) {
            struct waiter *before = NULL;
            for (struct waiter *x = l->first; x != &w; x = x->next) before = x;
            if (before) before->next = w.next;
            else l->first = w.next;
            if (l->final == &w) l->final = before;
        }
        pthread_cond_destroy(&w.ready);
    }
    pthread_mutex_unlock(&p->lock);
    if (!c) fail_with(CSQ_WAIT, 0, writer ? "another writer held the database for too long"
                                         : "every reading connection stayed in use for too long");
    return c;
}

/* Somebody who waits for news with poll: the descriptor becomes readable. */
struct ear {
    struct ear *next;
    unsigned sorts;
    int fd;
};

/* This fails only when it is readable already. */
static void tell_ear(const struct ear *e) {
    uint64_t one = 1;
    ssize_t n = write(e->fd, &one, sizeof one);
    (void)n;
}

/* Count news of these sorts, and wake everybody who waits for news. */
static void ring(struct pool *p, unsigned sorts) {
    pthread_mutex_lock(&p->bell_lock);
    for (unsigned i = 0; i < MAX_WATCHED; i++) {
        if (sorts & 1U << i) p->rung[i]++;
    }
    pthread_cond_broadcast(&p->bell);
    for (struct ear *e = p->ears; e; e = e->next) {
        if (e->sorts & sorts) tell_ear(e);
    }
    pthread_mutex_unlock(&p->bell_lock);
}

/* SQLite calls this for each row that the writer changes. */
static void on_change(void *arg, int what, const char *db, const char *table, sqlite3_int64 row) {
    struct conn *c = arg;
    (void)what, (void)db, (void)row;
    for (unsigned i = 0; i < MAX_WATCHED; i++) {
        if (c->pool->watched[i] && !strcmp(c->pool->watched[i], table)) c->touched |= 1U << i;
    }
}

/* What was rolled back is no news. */
static void on_rollback(void *arg) { ((struct conn *)arg)->touched = 0; }

/* Hand the connection to whoever waited longest, so that nobody starves.
 *
 * Every transaction that writes ends here, after its commit, so this is the
 * one place where the bell rings. By then the connection belongs to somebody
 * else, and whoever wakes up can have it. */
static void release(struct conn *c) {
    struct pool *p = c->pool;
    struct line *l = c->writer ? &p->writers : &p->readers;
    unsigned touched = c->touched;
    c->touched = 0;
    pthread_mutex_lock(&p->lock);
    c->tx = 0;
    c->tx_reads = c->tx_dead = c->running = c->ending = 0;
    struct waiter *w = l->first;
    if (w) {
        l->first = w->next;
        if (!l->first) l->final = NULL;
        w->got = c;
        pthread_cond_signal(&w->ready);
    } else {
        c->next_free = l->free;
        l->free = c;
    }
    pthread_mutex_unlock(&p->lock);
    if (touched) ring(p, touched);
}

/* The connection of transaction `id`, once no other thread runs a statement
 * in it. */
static struct conn *enter_tx(struct pool *p, uint64_t id) {
    struct conn *c = NULL;
    int late = 0;
    struct timespec until = deadline_in(p->wait_ms);
    pthread_mutex_lock(&p->lock);
    for (;;) {
        c = NULL;
        for (unsigned i = 0; id != 0 && i < p->count; i++) {
            if (p->conns[i].tx == id && !p->conns[i].ending) c = &p->conns[i];
        }
        if (!c || !c->running) break;
        if (late) break;
        late = pthread_cond_timedwait(&p->tx_idle, &p->lock, &until) == ETIMEDOUT;
    }
    if (c && !c->running) {
        c->running = 1;
        late = 0;
    } else if (c) {
        c = NULL;
        late = 2;
    }
    pthread_mutex_unlock(&p->lock);
    if (!c) {
        if (late == 2) fail_with(CSQ_WAIT, 0, "another thread used the transaction for too long");
        else fail_with(CSQ_TRANSACTION, 0, "no such transaction, or it has ended");
    }
    return c;
}

static void leave_tx(struct conn *c) {
    pthread_mutex_lock(&c->pool->lock);
    c->running = 0;
    pthread_cond_broadcast(&c->pool->tx_idle);
    pthread_mutex_unlock(&c->pool->lock);
}

/* How long to wait between two interrupts of a statement. One can come too
 * early: SQLite forgets it when no statement has begun yet. */
#define INTERRUPT_MS 5

/* Claim the transaction `id` in order to end it. From here on no statement
 * gets in. One that is running may finish until the pool's waiting time is
 * over if `patient`, and is interrupted otherwise. `*cut` says whether that
 * happened. Always returns with the connection in hand, unless there is no such
 * transaction. */
static struct conn *claim_tx(struct pool *p, uint64_t id, int patient, int *cut) {
    struct conn *c = NULL;
    struct timespec until = deadline_in(p->wait_ms);
    *cut = 0;
    pthread_mutex_lock(&p->lock);
    for (unsigned i = 0; id != 0 && i < p->count; i++) {
        if (p->conns[i].tx == id && !p->conns[i].ending) c = &p->conns[i];
    }
    if (c) {
        c->ending = ENDING_WAITS;
        /* Those who wait for their turn in it learn that it is over. */
        pthread_cond_broadcast(&p->tx_idle);
        while (patient && c->running) {
            if (pthread_cond_timedwait(&p->tx_idle, &p->lock, &until) == ETIMEDOUT) break;
        }
        while (c->running) {
            struct timespec soon = deadline_in(INTERRUPT_MS);
            *cut = 1;
            c->ending = ENDING_CUTS;
            sqlite3_interrupt(c->db);
            pthread_cond_timedwait(&p->tx_idle, &p->lock, &soon);
        }
    }
    pthread_mutex_unlock(&p->lock);
    if (!c) fail_with(CSQ_TRANSACTION, 0, "no such transaction, or it has ended");
    return c;
}

/* Whether the statements that run in the transaction of `c` have to stop. */
static int is_cut(struct conn *c) {
    pthread_mutex_lock(&c->pool->lock);
    int cut = c->ending == ENDING_CUTS;
    pthread_mutex_unlock(&c->pool->lock);
    return cut;
}

static int may_write(struct pool *p) {
    int ok;
    pthread_mutex_lock(&p->lock);
    ok = p->failed.code == 0;
    if (!ok) {
        char text[MESSAGE_SIZE];
        snprintf(text, sizeof text, "writing stopped after an earlier error: %.400s", p->failed.message);
        fail_with(CSQ_FAILED, p->failed.os_error, text);
    }
    pthread_mutex_unlock(&p->lock);
    return ok;
}

/* ---- statements -------------------------------------------------------- */

static int own_exec(struct conn *c, const char *text) {
    c->own_sql = 1;
    int rc = sqlite3_exec(c->db, text, NULL, NULL, NULL);
    c->own_sql = 0;
    return rc == SQLITE_OK ? SQLITE_OK : fail_db(c, rc);
}

/* Undo what is open. Keeps the failure that made it necessary. */
static void roll_back(struct conn *c) {
    if (sqlite3_get_autocommit(c->db)) return;
    struct failure first = last;
    own_exec(c, "ROLLBACK");
    last = first;
}

/* Settings that keep data safe cannot be changed through SQL, and transactions
 * begin and end only through the pool, which has to know who holds them. */
static int authorize(void *arg, int action, const char *a, const char *b, const char *db, const char *by) {
    static const char *const fixed[] = {
        "journal_mode", "synchronous", "foreign_keys", "query_only", "trusted_schema",
        "writable_schema", "cell_size_check", "locking_mode", "wal_autocheckpoint",
        "ignore_check_constraints", "schema_version", "read_uncommitted", "fullfsync",
        "checkpoint_fullfsync", "legacy_alter_table"};
    struct conn *c = arg;
    (void)db;
    (void)by;
    if (c->own_sql) return SQLITE_OK;
    if (action == SQLITE_TRANSACTION) return SQLITE_DENY;
    if (action == SQLITE_SAVEPOINT && c->tx == 0) return SQLITE_DENY;
    if (action == SQLITE_PRAGMA && a && b) {
        for (size_t i = 0; i < sizeof fixed / sizeof *fixed; i++) {
            if (sqlite3_stricmp(a, fixed[i]) == 0) return SQLITE_DENY;
        }
    }
    return SQLITE_OK;
}

static int compile(struct conn *c, const char *text, size_t len, unsigned flags, sqlite3_stmt **out) {
    const char *rest = NULL;
    *out = NULL;
    if (len > INT32_MAX) return fail_with(SQLITE_TOOBIG, 0, "the statement is too long");
    if (memchr(text, 0, len)) return fail_with(CSQ_USAGE, 0, "the statement contains a NUL byte");
    int rc = sqlite3_prepare_v3(c->db, text, (int)len, flags, out, &rest);
    if (rc != SQLITE_OK) return fail_db(c, rc);
    if (!*out) return fail_with(CSQ_USAGE, 0, "the statement is empty");
    /* Only spaces and comments may follow. A second statement would otherwise
     * be dropped without a word. */
    size_t left = len - (size_t)(rest - text);
    if (left > 0) {
        sqlite3_stmt *second = NULL;
        rc = sqlite3_prepare_v3(c->db, rest, (int)left, 0, &second, NULL);
        sqlite3_finalize(second);
        if (rc != SQLITE_OK || second) {
            sqlite3_finalize(*out);
            *out = NULL;
            return fail_with(CSQ_USAGE, 0, "one call may hold only one statement");
        }
    }
    return SQLITE_OK;
}

static void drop_cached(struct cached *e) {
    sqlite3_finalize(e->stmt);
    free(e->text);
    memset(e, 0, sizeof *e);
}

/* FNV-1a 64-bit hash for statements without a static id, tagged with bit 63
 * so they never collide with small caller-assigned ids. */
static uint64_t hash_sql(const char *text, size_t len) {
    uint64_t h = 14695981039346656037ULL;
    for (size_t i = 0; i < len; i++) {
        h ^= (uint8_t)text[i];
        h *= 1099511628211ULL;
    }
    return h | (1ULL << 63);
}

/* A statement for `text`. `*keep` says that the cache owns it. */
static int get_stmt(struct conn *c, uint64_t id, const char *text, size_t len, sqlite3_stmt **out, int *keep) {
    *keep = 0;
    if (c->pool->cache_cap == 0) return compile(c, text, len, 0, out);
    if (id == 0) {
        if (len == 0 || len > 8192) return compile(c, text, len, 0, out);
        id = hash_sql(text, len);
    }
    struct cached *oldest = NULL;
    for (unsigned i = 0; i < c->cached; i++) {
        struct cached *e = &c->cache[i];
        if (e->id == id && e->len == len && memcmp(e->text, text, len) == 0) {
            e->used = ++c->clock;
            *out = e->stmt;
            *keep = 1;
            return SQLITE_OK;
        }
        if (!oldest || e->used < oldest->used) oldest = e;
    }
    int rc = compile(c, text, len, SQLITE_PREPARE_PERSISTENT, out);
    if (rc != SQLITE_OK) return rc;
    char *copy = malloc(len ? len : 1);
    if (!copy) return SQLITE_OK; /* It runs all the same, only uncached. */
    memcpy(copy, text, len);
    struct cached *e;
    if (c->cached < c->pool->cache_cap) {
        e = &c->cache[c->cached++];
    } else {
        e = oldest;
        drop_cached(e);
    }
    *e = (struct cached){.id = id, .len = len, .text = copy, .stmt = *out, .used = ++c->clock};
    *keep = 1;
    return SQLITE_OK;
}

/* While a statement runs, SQL that SQLite makes up itself needs no permission:
 * VACUUM begins and commits. The statement was allowed when it was compiled. */
static int step(struct conn *c, sqlite3_stmt *stmt) {
    c->own_sql = 1;
    int rc = sqlite3_step(stmt);
    c->own_sql = 0;
    return rc;
}

static int bind_all(struct conn *c, sqlite3_stmt *stmt, struct reader *r) {
    uint64_t n = take_u64(r);
    if (r->bad || n != (uint64_t)sqlite3_bind_parameter_count(stmt)) {
        return fail_with(CSQ_USAGE, 0, "the number of values does not match the statement");
    }
    for (int i = 1; i <= (int)n; i++) {
        int rc = SQLITE_OK;
        switch (take_u8(r)) {
        case VAL_NULL:
            rc = sqlite3_bind_null(stmt, i);
            break;
        case VAL_INT:
            rc = sqlite3_bind_int64(stmt, i, (sqlite3_int64)take_u64(r));
            break;
        case VAL_REAL: {
            uint64_t bits = take_u64(r);
            double d;
            memcpy(&d, &bits, 8);
            /* SQLite would store NULL without a word. */
            if (d != d) return fail_with(CSQ_USAGE, 0, "SQLite cannot store NaN");
            rc = sqlite3_bind_double(stmt, i, d);
            break;
        }
        case VAL_TEXT: {
            uint64_t len = take_u64(r);
            const uint8_t *p = take(r, len);
            if (!r->bad) rc = sqlite3_bind_text64(stmt, i, (const char *)p, len, SQLITE_STATIC, SQLITE_UTF8);
            break;
        }
        case VAL_BYTES: {
            uint64_t len = take_u64(r);
            const uint8_t *p = take(r, len);
            if (!r->bad) rc = sqlite3_bind_blob64(stmt, i, p, len, SQLITE_STATIC);
            break;
        }
        default:
            r->bad = 1;
        }
        if (r->bad) return fail_with(CSQ_USAGE, 0, "the request is malformed");
        if (rc != SQLITE_OK) return fail_db(c, rc);
    }
    return SQLITE_OK;
}

static int put_columns(struct buf *out, sqlite3_stmt *stmt, int n) {
    put_u64(out, (uint64_t)n);
    for (int i = 0; i < n; i++) {
        const char *name = sqlite3_column_name(stmt, i);
        if (!name) return fail_with(SQLITE_NOMEM, 0, "out of memory");
        size_t len = strlen(name);
        if (!is_utf8((const uint8_t *)name, len)) return fail_with(CSQ_NOT_UTF8, 0, "a column name is not UTF-8");
        put_text(out, name, len);
    }
    return SQLITE_OK;
}

static int put_row(struct buf *out, sqlite3_stmt *stmt, int n) {
    put_u8(out, 1);
    for (int i = 0; i < n; i++) {
        switch (sqlite3_column_type(stmt, i)) {
        case SQLITE_INTEGER:
            put_u8(out, VAL_INT);
            put_u64(out, (uint64_t)sqlite3_column_int64(stmt, i));
            break;
        case SQLITE_FLOAT: {
            double d = sqlite3_column_double(stmt, i);
            put_u8(out, VAL_REAL);
            put(out, &d, 8);
            break;
        }
        case SQLITE_TEXT: {
            const uint8_t *p = sqlite3_column_text(stmt, i);
            size_t len = (size_t)sqlite3_column_bytes(stmt, i);
            if (!p) return fail_with(SQLITE_NOMEM, 0, "out of memory");
            if (!is_utf8(p, len)) return fail_with(CSQ_NOT_UTF8, 0, "stored text is not UTF-8");
            put_u8(out, VAL_TEXT);
            put_text(out, p, len);
            break;
        }
        case SQLITE_BLOB: {
            const void *p = sqlite3_column_blob(stmt, i);
            size_t len = (size_t)sqlite3_column_bytes(stmt, i);
            if (!p && len) return fail_with(SQLITE_NOMEM, 0, "out of memory");
            put_u8(out, VAL_BYTES);
            put_text(out, p, len);
            break;
        }
        default:
            put_u8(out, VAL_NULL);
        }
    }
    return out->oom ? fail_with(SQLITE_NOMEM, 0, "out of memory for the result") : SQLITE_OK;
}

/* Run one statement from `r` to its end and append its result to `out`. */
static int run_one(struct conn *c, struct reader *r, struct buf *out, int only_reads) {
    int kind = take_u8(r);
    uint64_t id = take_u64(r);
    uint64_t len = take_u64(r);
    const char *text = (const char *)take(r, len);
    sqlite3_stmt *stmt;
    int keep;
    if (r->bad || kind > KIND_RETURNING) return fail_with(CSQ_USAGE, 0, "the request is malformed");
    int rc = get_stmt(c, id, text, len, &stmt, &keep);
    if (rc != SQLITE_OK) return rc;
    sqlite3_int64 before = sqlite3_total_changes64(c->db);
    if (only_reads && !sqlite3_stmt_readonly(stmt)) {
        rc = fail_with(SQLITE_READONLY, 0, "a statement that writes was sent where only reading is allowed");
    } else {
        rc = bind_all(c, stmt, r);
    }
    if (rc == SQLITE_OK) {
        int columns = -1;
        for (;;) {
            rc = step(c, stmt);
            if (rc != SQLITE_ROW && rc != SQLITE_DONE) {
                rc = fail_db(c, rc);
                break;
            }
            if (kind != KIND_EXEC) {
                /* The first step may compile the statement again after a change
                 * of the schema, so the columns are known only now. */
                if (columns < 0) {
                    columns = sqlite3_column_count(stmt);
                    int bad = put_columns(out, stmt, columns);
                    if (bad) {
                        rc = bad;
                        break;
                    }
                }
                if (rc == SQLITE_ROW) {
                    int bad = put_row(out, stmt, columns);
                    if (bad) {
                        rc = bad;
                        break;
                    }
                }
            }
            if (rc == SQLITE_DONE) {
                rc = SQLITE_OK;
                break;
            }
        }
    }
    if (rc == SQLITE_OK) {
        if (kind == KIND_EXEC) {
            /* sqlite3_changes keeps its old value after a statement that
             * changes no rows, such as CREATE TABLE. */
            int none = sqlite3_total_changes64(c->db) == before;
            put_u64(out, none ? 0 : (uint64_t)sqlite3_changes64(c->db));
        } else {
            put_u8(out, 0);
        }
        if (out->oom) rc = fail_with(SQLITE_NOMEM, 0, "out of memory for the result");
    }
    if (keep) {
        sqlite3_reset(stmt);
        sqlite3_clear_bindings(stmt);
    } else {
        sqlite3_finalize(stmt);
    }
    return rc;
}

/* Run the statements outside a transaction of the caller. More than one, or
 * one that returns rows, runs in a transaction of its own: all of it happens
 * or none, and a result that cannot be read back is not committed. */
static int run_alone(struct conn *c, struct reader *r, struct buf *out, uint64_t count, int only_reads, int wrap) {
    int rc = wrap ? own_exec(c, c->writer && !only_reads ? "BEGIN IMMEDIATE" : "BEGIN") : SQLITE_OK;
    for (uint64_t i = 0; rc == SQLITE_OK && i < count; i++) rc = run_one(c, r, out, only_reads);
    if (rc == SQLITE_OK && wrap) rc = own_exec(c, "COMMIT");
    if (!sqlite3_get_autocommit(c->db)) {
        /* Never give back a connection with something open: the next writer
         * would commit into it and believe that it is safe. */
        if (rc == SQLITE_OK) rc = fail_with(CSQ_USAGE, 0, "the statement left a transaction open");
        roll_back(c);
    }
    return rc;
}

static int run_in_tx(struct conn *c, struct reader *r, struct buf *out, uint64_t count) {
    if (c->tx_dead) return fail_with(CSQ_TRANSACTION, 0, "the transaction was rolled back after an earlier error");
    if (!c->tx_reads && !may_write(c->pool)) return CSQ_FAILED;
    int rc = SQLITE_OK;
    for (uint64_t i = 0; rc == SQLITE_OK && i < count; i++) {
        /* An interrupt between two statements of a batch is forgotten. */
        rc = is_cut(c) ? fail_with(CSQ_TRANSACTION, 0, "another thread ended the transaction")
                       : run_one(c, r, out, c->tx_reads);
    }
    if (sqlite3_get_autocommit(c->db)) {
        c->tx_dead = 1;
        if (rc == SQLITE_OK) rc = fail_with(CSQ_TRANSACTION, 0, "the statement ended the transaction");
    }
    return rc;
}

/* Run a batch. `tx` is 0 or the id of a transaction. On success `*reply` is a
 * buffer for csq_take, which frees it. */
int csq_run(uint64_t handle, uint64_t tx, const uint8_t *request, size_t request_len, uint64_t *reply, uint64_t *reply_len) {
    struct pool *p = (struct pool *)(uintptr_t)handle;
    struct reader r = {request, request + request_len, 0};
    struct buf out = {0};
    uint64_t count = take_u64(&r);
    int only_reads = take_u8(&r);
    int wrap = take_u8(&r);
    int rc;
    *reply = 0;
    *reply_len = 0;
    if (r.bad) return fail_with(CSQ_USAGE, 0, "the request is malformed");
    if (tx) {
        struct conn *c = enter_tx(p, tx);
        if (!c) return last.code;
        rc = run_in_tx(c, &r, &out, count);
        leave_tx(c);
    } else {
        int writer = !(only_reads && p->reader_count > 0);
        if (writer && !p->has_writer) return fail_with(SQLITE_READONLY, 0, "the database is open for reading only");
        struct conn *c = acquire(p, writer);
        if (!c) return last.code;
        if (!only_reads && !may_write(p)) rc = CSQ_FAILED;
        else rc = run_alone(c, &r, &out, count, only_reads, wrap);
        release(c);
    }
    if (rc != SQLITE_OK) {
        free(out.data);
        return rc;
    }
    *reply = (uint64_t)(uintptr_t)out.data;
    *reply_len = out.len;
    return SQLITE_OK;
}

/* Copy a reply out and free it. */
void csq_take(uint64_t reply, uint8_t *out, size_t out_len) {
    void *data = (void *)(uintptr_t)reply;
    if (data && out_len) memcpy(out, data, out_len);
    free(data);
}

/* Run several statements, all or none. */
int csq_script(uint64_t handle, const uint8_t *script, size_t len) {
    struct pool *p = (struct pool *)(uintptr_t)handle;
    if (!p->has_writer) return fail_with(SQLITE_READONLY, 0, "the database is open for reading only");
    if (len > INT32_MAX) return fail_with(SQLITE_TOOBIG, 0, "the script is too long");
    if (memchr(script, 0, len)) return fail_with(CSQ_USAGE, 0, "the script contains a NUL byte");
    struct conn *c = acquire(p, 1);
    if (!c) return last.code;
    int rc = may_write(p) ? own_exec(c, "BEGIN IMMEDIATE") : CSQ_FAILED;
    const char *at = (const char *)script, *end = at + len;
    while (rc == SQLITE_OK && at < end) {
        sqlite3_stmt *stmt = NULL;
        const char *rest = end;
        int offset = (int)(at - (const char *)script);
        rc = sqlite3_prepare_v3(c->db, at, (int)(end - at), 0, &stmt, &rest);
        if (rc != SQLITE_OK) {
            rc = fail_db(c, rc);
            if (last.at >= 0) last.at += offset;
            break;
        }
        at = rest;
        if (!stmt) continue; /* a comment, or nothing */
        do rc = step(c, stmt);
        while (rc == SQLITE_ROW);
        rc = rc == SQLITE_DONE ? SQLITE_OK : fail_db(c, rc);
        sqlite3_finalize(stmt);
    }
    if (rc == SQLITE_OK) rc = own_exec(c, "COMMIT");
    roll_back(c);
    release(c);
    return rc;
}

/* ---- transactions ------------------------------------------------------ */

int csq_begin(uint64_t handle, int32_t mode, uint64_t *id) {
    struct pool *p = (struct pool *)(uintptr_t)handle;
    int reads = mode == TX_READ;
    int writer = !(reads && p->reader_count > 0);
    *id = 0;
    if (writer && !p->has_writer) return fail_with(SQLITE_READONLY, 0, "the database is open for reading only");
    struct conn *c = acquire(p, writer);
    if (!c) return last.code;
    int rc = SQLITE_OK;
    if (reads) {
        /* BEGIN alone takes no snapshot; the first read does. */
        rc = own_exec(c, "BEGIN; SELECT 1 FROM sqlite_schema LIMIT 1");
    } else if (!may_write(p)) {
        rc = CSQ_FAILED;
    } else {
        rc = own_exec(c, mode == TX_EXCLUSIVE ? "BEGIN EXCLUSIVE" : "BEGIN IMMEDIATE");
    }
    if (rc != SQLITE_OK) {
        roll_back(c);
        release(c);
        return rc;
    }
    pthread_mutex_lock(&p->lock);
    c->tx = *id = ++p->next_tx;
    c->tx_reads = reads;
    c->tx_dead = 0;
    c->running = c->ending = 0;
    pthread_mutex_unlock(&p->lock);
    return SQLITE_OK;
}

/* End a transaction. It is over afterwards, whatever this returns, and the
 * connection is free: a commit that fails has been rolled back. A commit waits
 * for a statement that another thread runs in the transaction, and gives up if
 * that takes too long. A rollback interrupts it. */
int csq_end(uint64_t handle, uint64_t id, int32_t commit) {
    struct pool *p = (struct pool *)(uintptr_t)handle;
    struct failure before = last;
    int cut;
    struct conn *c = claim_tx(p, id, commit, &cut);
    if (!c) {
        int code = last.code;
        /* After a failed commit, sql.tx rolls back once more to be sure. Keep
         * the failure that says why the commit failed. */
        if (!commit && code == CSQ_TRANSACTION) last = before;
        return code;
    }
    int rc = SQLITE_OK;
    if (commit) {
        if (c->tx_dead) rc = fail_with(CSQ_TRANSACTION, 0, "the transaction was rolled back after an earlier error");
        else if (cut) rc = fail_with(CSQ_WAIT, 0, "another thread used the transaction for too long");
        else if (!c->tx_reads && !may_write(p)) rc = CSQ_FAILED;
        else rc = own_exec(c, "COMMIT");
        roll_back(c);
    } else if (!sqlite3_get_autocommit(c->db)) {
        rc = own_exec(c, "ROLLBACK");
    }
    release(c);
    return rc;
}

/* ---- the bell ----------------------------------------------------------- */

/* From now on, commits that change `table` are news of sort `sort`. Only right
 * after opening, before other threads have the pool. */
int csq_watch(uint64_t handle, uint32_t sort, const uint8_t *table, size_t len) {
    struct pool *p = (struct pool *)(uintptr_t)handle;
    if (sort >= MAX_WATCHED || p->watched[sort] || len == 0 || memchr(table, 0, len)) {
        return fail_with(CSQ_USAGE, 0, "this sort of news cannot be watched");
    }
    p->watched[sort] = strndup((const char *)table, len);
    return p->watched[sort] ? SQLITE_OK : fail_with(SQLITE_NOMEM, 0, "out of memory");
}

void csq_ring(uint64_t handle, uint32_t sorts) { ring((struct pool *)(uintptr_t)handle, sorts); }

static uint64_t count_news(struct pool *p, uint32_t sorts) {
    uint64_t n = 0;
    for (unsigned i = 0; i < MAX_WATCHED; i++) {
        if (sorts & 1U << i) n += p->rung[i];
    }
    return n;
}

/* How much news of these sorts there was, once that is no longer `seen` or
 * after `wait_ms`. */
uint64_t csq_listen(uint64_t handle, uint32_t sorts, uint64_t seen, uint32_t wait_ms) {
    struct pool *p = (struct pool *)(uintptr_t)handle;
    struct timespec until = deadline_in(wait_ms);
    pthread_mutex_lock(&p->bell_lock);
    while (count_news(p, sorts) == seen && wait_ms) {
        if (pthread_cond_timedwait(&p->bell, &p->bell_lock, &until) == ETIMEDOUT) break;
    }
    uint64_t n = count_news(p, sorts);
    pthread_mutex_unlock(&p->bell_lock);
    return n;
}

/* Answers a descriptor that becomes readable once there was other news of these
 * sorts than `seen` says, or -1 if there is none left. For callers that must not
 * wait in C. `ear` goes to csq_drop_ear before the pool is closed. */
int csq_put_ear(uint64_t handle, uint32_t sorts, uint64_t seen, uint64_t *ear) {
    struct pool *p = (struct pool *)(uintptr_t)handle;
    *ear = 0;
    struct ear *e = malloc(sizeof *e);
    if (!e) return -1;
    e->sorts = sorts;
    e->fd = eventfd(0, EFD_CLOEXEC | EFD_NONBLOCK);
    if (e->fd < 0) {
        free(e);
        return -1;
    }
    pthread_mutex_lock(&p->bell_lock);
    if (count_news(p, sorts) != seen) tell_ear(e);
    e->next = p->ears;
    p->ears = e;
    pthread_mutex_unlock(&p->bell_lock);
    *ear = (uint64_t)(uintptr_t)e;
    return e->fd;
}

void csq_drop_ear(uint64_t handle, uint64_t ear) {
    struct pool *p = (struct pool *)(uintptr_t)handle;
    struct ear *e = (struct ear *)(uintptr_t)ear;
    pthread_mutex_lock(&p->bell_lock);
    struct ear **at = &p->ears;
    while (*at && *at != e) at = &(*at)->next;
    if (*at) *at = e->next;
    pthread_mutex_unlock(&p->bell_lock);
    close(e->fd);
    free(e);
}

/* ---- opening and closing ----------------------------------------------- */

/* SQLite's own hook drops the result of the checkpoint, and with it a failed
 * fsync of the database file. The next checkpoint would then succeed, the log
 * would be reused, and pages would be lost. */
static int after_commit(void *arg, sqlite3 *db, const char *name, int frames) {
    struct conn *c = arg;
    if (frames >= CHECKPOINT_FRAMES) {
        int rc = sqlite3_wal_checkpoint_v2(db, name, SQLITE_CHECKPOINT_PASSIVE, NULL, NULL);
        if (rc != SQLITE_OK && rc != SQLITE_BUSY && rc != SQLITE_LOCKED) {
            struct failure before = last;
            fail_db(c, rc);
            last = before;
        }
    }
    return SQLITE_OK; /* The commit itself is safe in the log. */
}

static int ask(struct conn *c, const char *text, int64_t *number, char *word, size_t word_size) {
    sqlite3_stmt *stmt = NULL;
    c->own_sql = 1;
    int rc = sqlite3_prepare_v2(c->db, text, -1, &stmt, NULL);
    if (rc == SQLITE_OK) rc = sqlite3_step(stmt);
    c->own_sql = 0;
    if (rc == SQLITE_ROW) {
        if (number) *number = sqlite3_column_int64(stmt, 0);
        if (word) snprintf(word, word_size, "%s", (const char *)sqlite3_column_text(stmt, 0));
        rc = SQLITE_OK;
    } else {
        rc = rc == SQLITE_DONE ? fail_with(CSQ_SETTING, 0, text) : fail_db(c, rc);
    }
    sqlite3_finalize(stmt);
    return rc;
}

/* What a connection must answer. Asked after setting it, because SQLite
 * ignores a PRAGMA that it does not know or cannot follow. */
static const struct {
    const char *text;
    int64_t want;
} settings[] = {
    {"PRAGMA synchronous", 2},
    {"PRAGMA foreign_keys", 1},
    {"PRAGMA trusted_schema", 0},
    {"PRAGMA cell_size_check", 1},
};

static int configure(struct conn *c, int mode, unsigned busy_ms) {
    int on = 0;
    int rc;
    sqlite3_extended_result_codes(c->db, 1);
    sqlite3_busy_timeout(c->db, (int)busy_ms);
    sqlite3_db_config(c->db, SQLITE_DBCONFIG_DEFENSIVE, 1, &on);
    if (!on) return fail_with(CSQ_SETTING, 0, "defensive mode");
    if (mode == OPEN_WRITE || mode == OPEN_CREATE) {
        char word[16] = "";
        if ((rc = ask(c, "PRAGMA journal_mode=WAL", NULL, word, sizeof word))) return rc;
        if (strcmp(word, "wal") != 0) return fail_with(CSQ_SETTING, 0, "PRAGMA journal_mode=WAL");
    }
    if ((rc = own_exec(c, "PRAGMA synchronous=FULL; PRAGMA foreign_keys=ON;"
                          "PRAGMA trusted_schema=OFF; PRAGMA cell_size_check=ON;"
                          "PRAGMA journal_size_limit=67108864")))
        return rc;
    if (!c->writer && (rc = own_exec(c, "PRAGMA query_only=ON"))) return rc;
    for (size_t i = 0; i < sizeof settings / sizeof *settings; i++) {
        int64_t got = -1;
        if ((rc = ask(c, settings[i].text, &got, NULL, 0))) return rc;
        if (got != settings[i].want) return fail_with(CSQ_SETTING, 0, settings[i].text);
    }
    /* Reads the file, so that a file that is no database fails here. */
    if ((rc = ask(c, "SELECT count(*) FROM sqlite_schema", NULL, NULL, 0))) return rc;
    if (c->writer && mode != OPEN_MEMORY) sqlite3_wal_hook(c->db, after_commit, c);
    if (c->writer) {
        sqlite3_update_hook(c->db, on_change, c);
        sqlite3_rollback_hook(c->db, on_rollback, c);
    }
    sqlite3_set_authorizer(c->db, authorize, c);
    return SQLITE_OK;
}

/* `path` as a URI for a file that nobody changes. SQLite then takes no locks
 * and creates no files beside it. */
static char *immutable_uri(const char *path) {
    static const char hex[] = "0123456789ABCDEF";
    size_t n = strlen(path);
    char *uri = malloc(3 * n + 32), *o = uri;
    if (!uri) return NULL;
    o += sprintf(o, "file:%s", path[0] == '/' ? "//" : "");
    for (size_t i = 0; i < n; i++) {
        uint8_t b = (uint8_t)path[i];
        if (b <= ' ' || b >= 0x7f || strchr("%?#", b)) {
            *o++ = '%';
            *o++ = hex[b >> 4];
            *o++ = hex[b & 15];
        } else {
            *o++ = (char)b;
        }
    }
    strcpy(o, "?immutable=1");
    return uri;
}

/* Whether `path` with `suffix` exists and holds something. */
static int has_side_file(const char *path, const char *suffix) {
    struct stat st;
    size_t n = strlen(path) + strlen(suffix) + 1;
    char *name = malloc(n);
    if (!name) return 1; /* Then take the way that locks. */
    snprintf(name, n, "%s%s", path, suffix);
    int found = stat(name, &st) == 0 && st.st_size > 0;
    free(name);
    return found;
}

/* Whether nobody has the file open and it is complete in itself. A -shm file
 * can mean that somebody has it open and may write at any moment. */
static int is_settled(const char *path) {
    return !has_side_file(path, "-wal") && !has_side_file(path, "-journal") && !has_side_file(path, "-shm");
}

static int open_file(struct conn *c, const char *path, int mode) {
    int flags = SQLITE_OPEN_EXRESCODE | SQLITE_OPEN_FULLMUTEX;
    char *uri = NULL;
    if (mode == OPEN_MEMORY) flags |= SQLITE_OPEN_READWRITE | SQLITE_OPEN_CREATE | SQLITE_OPEN_MEMORY;
    else if (c->writer) flags |= SQLITE_OPEN_READWRITE | (mode == OPEN_CREATE ? SQLITE_OPEN_CREATE : 0);
    else flags |= SQLITE_OPEN_READONLY;
    if (mode == OPEN_INSPECT && is_settled(path)) {
        uri = immutable_uri(path);
        if (!uri) return fail_with(SQLITE_NOMEM, 0, "out of memory");
        flags |= SQLITE_OPEN_URI;
    }
    int rc = sqlite3_open_v2(uri ? uri : path, &c->db, flags, NULL);
    free(uri);
    if (rc == SQLITE_OK) return SQLITE_OK;
    if (!c->db) return fail_with(rc, 0, "out of memory");
    return fail_db(c, rc);
}

static int sync_parent(const char *path) {
    const char *slash = strrchr(path, '/');
    size_t n = slash ? (size_t)(slash - path) : 0;
    char *dir = malloc(n + 2);
    if (!dir) return fail_with(SQLITE_NOMEM, 0, "out of memory");
    if (!slash) strcpy(dir, ".");
    else if (n == 0) strcpy(dir, "/");
    else {
        memcpy(dir, path, n);
        dir[n] = 0;
    }
    int fd = open(dir, O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    free(dir);
    if (fd < 0) return fail_os("opening the directory");
    int rc = fsync(fd) == 0 ? SQLITE_OK : fail_os("syncing the directory");
    close(fd);
    return rc;
}

/* Make sure that the write-ahead log is there and will still be there after a
 * power cut.
 *
 * SQLite syncs the directory when it first syncs a new log, but drops the
 * result. If that failed, commits would be acknowledged from a file that has
 * no name after a power cut. So it is done here, before the first commit.
 *
 * Once is enough. SQLite deletes the log in three places, and none of them can
 * happen while the pool is open:
 *  - Closing the last connection. SQLite proves that it is the last one, in any
 *    process, with an exclusive lock on the database, and every connection of
 *    the pool keeps a shared one from the moment it uses the log.
 *  - Leaving WAL mode. That needs the same lock, and the authorizer refuses it.
 *  - Opening a database without pages. This one has been in WAL mode, so it has.
 * A checkpoint only truncates the log or starts it over. */
static int keep_log_name(struct conn *c) {
    const char *file = sqlite3_db_filename(c->db, "main");
    const char *log = file && *file ? sqlite3_filename_wal(file) : NULL;
    struct stat st;
    if (!log || !*log) return fail_with(CSQ_SETTING, 0, "the write-ahead log has no name");
    if (stat(log, &st) != 0) return fail_os("looking at the write-ahead log");
    return sync_parent(log);
}

static void free_pool(struct pool *p) {
    /* Closing the last connection copies the log into the database file. After
     * an error that is not to be trusted, the log is the better copy. */
    int keep_log = p->failed.code != 0;
    for (unsigned i = p->count; i-- > 0;) {
        struct conn *c = &p->conns[i];
        if (!c->db) continue;
        roll_back(c);
        for (unsigned k = 0; k < c->cached; k++) drop_cached(&c->cache[k]);
        free(c->cache);
        if (keep_log) sqlite3_db_config(c->db, SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, 1, NULL);
        sqlite3_close_v2(c->db);
    }
    for (unsigned i = 0; i < MAX_WATCHED; i++) free(p->watched[i]);
    pthread_cond_destroy(&p->bell);
    pthread_mutex_destroy(&p->bell_lock);
    pthread_cond_destroy(&p->tx_idle);
    pthread_mutex_destroy(&p->lock);
    free(p->conns);
    free(p);
}

static char *copy_path(const uint8_t *path, size_t len) {
    if (len == 0 || memchr(path, 0, len) || path[0] == ':') {
        fail_with(CSQ_USAGE, 0, "the path is empty, holds a NUL byte or starts with a colon");
        return NULL;
    }
    char *s = malloc(len + 1);
    if (!s) {
        fail_with(SQLITE_NOMEM, 0, "out of memory");
        return NULL;
    }
    memcpy(s, path, len);
    s[len] = 0;
    return s;
}

int csq_open(const uint8_t *path, size_t path_len, int32_t mode, uint32_t readers, uint32_t wait_ms, uint32_t cache_cap, uint64_t *handle) {
    *handle = 0;
    if (readers > MAX_READERS || cache_cap > MAX_CACHE || wait_ms > INT32_MAX) {
        return fail_with(CSQ_USAGE, 0, "too many readers, too many cached statements or too long a wait");
    }
    int has_writer = mode == OPEN_WRITE || mode == OPEN_CREATE || mode == OPEN_MEMORY;
    if (mode == OPEN_MEMORY) readers = 0;
    if (!has_writer && readers == 0) return fail_with(CSQ_USAGE, 0, "reading needs at least one connection");
    char *name = mode == OPEN_MEMORY ? NULL : copy_path(path, path_len);
    if (!name && mode != OPEN_MEMORY) return last.code;
    struct pool *p = calloc(1, sizeof *p);
    unsigned count = readers + (has_writer ? 1 : 0);
    if (p) p->conns = calloc(count, sizeof *p->conns);
    if (!p || !p->conns) {
        free(p);
        free(name);
        return fail_with(SQLITE_NOMEM, 0, "out of memory");
    }
    pthread_mutex_init(&p->lock, NULL);
    cond_init(&p->tx_idle);
    pthread_mutex_init(&p->bell_lock, NULL);
    cond_init(&p->bell);
    p->count = count;
    p->reader_count = readers;
    p->has_writer = has_writer;
    p->wait_ms = wait_ms;
    p->cache_cap = cache_cap;
    int rc = SQLITE_OK;
    /* The writer comes first: it turns on the log that the readers need. */
    for (unsigned i = 0; rc == SQLITE_OK && i < count; i++) {
        struct conn *c = &p->conns[i];
        c->pool = p;
        c->writer = has_writer && i == 0;
        if (cache_cap && !(c->cache = calloc(cache_cap, sizeof *c->cache))) {
            rc = fail_with(SQLITE_NOMEM, 0, "out of memory");
            break;
        }
        rc = open_file(c, mode == OPEN_MEMORY ? ":memory:" : name, mode);
        if (rc == SQLITE_OK) rc = configure(c, mode, wait_ms);
        if (rc == SQLITE_OK && c->writer && mode != OPEN_MEMORY) rc = keep_log_name(c);
        if (rc == SQLITE_OK) {
            struct line *l = c->writer ? &p->writers : &p->readers;
            c->next_free = l->free;
            l->free = c;
        } else if (!c->db) {
            free(c->cache);
        }
    }
    free(name);
    if (rc != SQLITE_OK) {
        struct failure why = last;
        free_pool(p);
        last = why;
        return rc;
    }
    *handle = (uint64_t)(uintptr_t)p;
    return SQLITE_OK;
}

/* Close every connection. Nobody may use the pool any more. */
void csq_close(uint64_t handle) {
    if (handle) free_pool((struct pool *)(uintptr_t)handle);
}

/* The error after which the pool stopped writing: its code, or 0. */
int csq_health(uint64_t handle) {
    struct pool *p = (struct pool *)(uintptr_t)handle;
    pthread_mutex_lock(&p->lock);
    int code = p->failed.code;
    if (code) last = p->failed;
    pthread_mutex_unlock(&p->lock);
    return code;
}

/* What each connection answers about its settings, seven numbers each:
 * writer, WAL, synchronous, foreign_keys, trusted_schema, cell_size_check,
 * query_only. Waits until it holds every connection. Returns how many there
 * are, or a negative code. */
int64_t csq_settings(uint64_t handle, int64_t *out, size_t out_len) {
    struct pool *p = (struct pool *)(uintptr_t)handle;
    struct conn *held[MAX_READERS + 1];
    unsigned n = 0;
    int rc = SQLITE_OK;
    if (out_len < (size_t)p->count * 7) return -fail_with(CSQ_USAGE, 0, "the buffer is too small");
    while (n < p->count) {
        struct conn *c = acquire(p, p->has_writer && n == 0);
        if (!c) {
            rc = last.code;
            break;
        }
        held[n++] = c;
    }
    for (unsigned i = 0; rc == SQLITE_OK && i < n; i++) {
        int64_t *o = out + (size_t)i * 7;
        char word[16] = "";
        o[0] = held[i]->writer;
        rc = ask(held[i], "PRAGMA journal_mode", NULL, word, sizeof word);
        o[1] = strcmp(word, "wal") == 0;
        for (size_t k = 0; rc == SQLITE_OK && k < 4; k++) rc = ask(held[i], settings[k].text, &o[2 + k], NULL, 0);
        if (rc == SQLITE_OK) rc = ask(held[i], "PRAGMA query_only", &o[6], NULL, 0);
    }
    for (unsigned i = 0; i < n; i++) release(held[i]);
    return rc == SQLITE_OK ? (int64_t)n : -(int64_t)rc;
}

/* ---- whole files ------------------------------------------------------- */

/* Create `path`, let `fill` write it, and return once it is on disk. A file
 * that exists already is left alone; one that could not be finished is
 * removed. */
static int make_file(const char *path, int (*fill)(const char *path, void *arg), void *arg) {
    int fd = open(path, O_RDWR | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0600);
    if (fd < 0) return fail_os("creating the file");
    int rc = fill(path, arg);
    /* Opened before the first write, so it sees every error of writing back. */
    if (rc == SQLITE_OK && fsync(fd) != 0) rc = fail_os("syncing the file");
    if (rc == SQLITE_OK) rc = sync_parent(path);
    if (rc != SQLITE_OK) unlink(path);
    close(fd);
    return rc;
}

static int fill_empty(const char *path, void *arg) {
    struct conn c = {.writer = 1};
    (void)arg;
    int rc = open_file(&c, path, OPEN_WRITE);
    if (rc == SQLITE_OK) rc = configure(&c, OPEN_WRITE, 0);
    if (c.db) {
        sqlite3_wal_hook(c.db, NULL, NULL);
        int closed = sqlite3_close(c.db);
        if (rc == SQLITE_OK && closed != SQLITE_OK) rc = fail_with(closed, 0, "closing the new database");
    }
    return rc;
}

/* Create an empty database in WAL mode at `path`, where nothing may exist. */
int csq_create(const uint8_t *path, size_t path_len) {
    char *name = copy_path(path, path_len);
    if (!name) return last.code;
    int rc = make_file(name, fill_empty, NULL);
    free(name);
    return rc;
}

static int fill_copy(const char *path, void *arg) {
    struct conn *from = arg;
    struct conn to = {.writer = 1};
    int rc = open_file(&to, path, OPEN_WRITE);
    /* No journal and no syncs here: a half-made copy is thrown away, and a
     * whole one is synced once at the end. */
    if (rc == SQLITE_OK) rc = own_exec(&to, "PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF");
    if (rc == SQLITE_OK) {
        sqlite3_backup *b = sqlite3_backup_init(to.db, "main", from->db, "main");
        if (!b) {
            rc = fail_db(&to, sqlite3_extended_errcode(to.db));
        } else {
            sqlite3_backup_step(b, -1);
            int done = sqlite3_backup_finish(b);
            if (done != SQLITE_OK) rc = fail_db(&to, done);
        }
    }
    if (to.db) {
        int closed = sqlite3_close(to.db);
        if (rc == SQLITE_OK && closed != SQLITE_OK) rc = fail_with(closed, 0, "closing the copy");
    }
    return rc;
}

/* Copy the database at `from` to `to`, where nothing may exist.
 *
 * The source is read through a connection of its own, inside one read
 * transaction. In WAL mode that blocks no writer, and what others write in
 * the meantime does not get into the copy. */
int csq_backup(const uint8_t *from, size_t from_len, const uint8_t *to, size_t to_len, uint32_t busy_ms) {
    char *source = copy_path(from, from_len);
    char *target = source ? copy_path(to, to_len) : NULL;
    int rc = target ? SQLITE_OK : last.code;
    struct conn c = {0};
    if (rc == SQLITE_OK) rc = open_file(&c, source, OPEN_READ);
    if (rc == SQLITE_OK) {
        sqlite3_busy_timeout(c.db, (int)(busy_ms > INT32_MAX ? INT32_MAX : busy_ms));
        rc = own_exec(&c, "PRAGMA cell_size_check=ON; BEGIN; SELECT 1 FROM sqlite_schema LIMIT 1");
    }
    if (rc == SQLITE_OK) rc = make_file(target, fill_copy, &c);
    if (c.db) {
        roll_back(&c);
        sqlite3_close(c.db);
    }
    free(source);
    free(target);
    return rc;
}

/* How many problems of one sort are listed. files.blood relies on it. */
#define MAX_PROBLEMS 100

static int collect(struct conn *c, const char *text, struct buf *out, int foreign) {
    sqlite3_stmt *stmt = NULL;
    int found = 0;
    int rc = sqlite3_prepare_v2(c->db, text, -1, &stmt, NULL);
    while (rc == SQLITE_OK && (rc = sqlite3_step(stmt)) == SQLITE_ROW) {
        if (found++ == MAX_PROBLEMS) {
            rc = SQLITE_DONE;
            break;
        }
        char line[MESSAGE_SIZE];
        const char *said = (const char *)sqlite3_column_text(stmt, 0);
        rc = SQLITE_OK;
        if (!said) said = "?";
        if (foreign) {
            const char *row = (const char *)sqlite3_column_text(stmt, 1);
            const char *parent = (const char *)sqlite3_column_text(stmt, 2);
            snprintf(line, sizeof line, "table %.150s, row %.30s refers to a missing row in %.150s", said, row ? row : "?", parent ? parent : "?");
        } else {
            if (strcmp(said, "ok") == 0) continue;
            snprintf(line, sizeof line, "%s", said);
        }
        size_t len = strlen(line);
        /* Names out of a damaged file can hold anything. */
        for (size_t i = 0; i < len; i++) {
            if ((uint8_t)line[i] < 0x20 || (uint8_t)line[i] >= 0x7f) line[i] = line[i] == '\n' ? ' ' : '?';
        }
        put_text(out, line, len);
    }
    rc = rc == SQLITE_DONE ? SQLITE_OK : fail_db(c, rc);
    sqlite3_finalize(stmt);
    return rc;
}

static int check_once(const char *path, int mode, struct buf *out, uint32_t busy_ms) {
    struct conn c = {0};
    int rc = open_file(&c, path, mode);
    if (rc == SQLITE_OK) {
        sqlite3_busy_timeout(c.db, (int)(busy_ms > INT32_MAX ? INT32_MAX : busy_ms));
        rc = own_exec(&c, "PRAGMA query_only=ON; PRAGMA cell_size_check=ON; PRAGMA trusted_schema=OFF; BEGIN");
    }
    if (rc == SQLITE_OK) rc = collect(&c, "PRAGMA integrity_check(100)", out, 0);
    /* Not the function pragma_foreign_key_check: a table of that name in the
     * file would answer in its place. */
    if (rc == SQLITE_OK) rc = collect(&c, "PRAGMA foreign_key_check", out, 1);
    if (c.db) sqlite3_close(c.db);
    int primary = rc & 0xff;
    if (rc < 10000 && (primary == SQLITE_CORRUPT || primary == SQLITE_NOTADB)) {
        /* Too damaged to look further. That is a finding, not a failure. */
        put_text(out, last.message, strlen(last.message));
        rc = SQLITE_OK;
    }
    if (rc == SQLITE_OK && out->oom) rc = fail_with(SQLITE_NOMEM, 0, "out of memory for the result");
    return rc;
}

/* Look for damage in the database at `path` without changing it. The reply
 * holds one text for each problem. */
int csq_check(const uint8_t *path, size_t path_len, uint32_t busy_ms, uint64_t *reply, uint64_t *reply_len) {
    struct buf out = {0};
    *reply = 0;
    *reply_len = 0;
    char *name = copy_path(path, path_len);
    if (!name) return last.code;
    int settled = is_settled(name);
    int rc = check_once(name, OPEN_INSPECT, &out, busy_ms);
    if (settled && !is_settled(name)) {
        /* Somebody began to write in the meantime. Look again, with locks. */
        out.len = 0;
        rc = check_once(name, OPEN_READ, &out, busy_ms);
    }
    free(name);
    if (rc != SQLITE_OK) {
        free(out.data);
        return rc;
    }
    *reply = (uint64_t)(uintptr_t)out.data;
    *reply_len = out.len;
    return SQLITE_OK;
}

/* Only for a standalone command, before any connection. The default build
 * skips memory accounting, which would otherwise disable the hard limit. */
int csq_bound_heap(int64_t bytes) {
    if (bytes <= 0 || sqlite3_config(SQLITE_CONFIG_MEMSTATUS, 1) != SQLITE_OK) return 0;
    sqlite3_hard_heap_limit64(bytes);
    return sqlite3_hard_heap_limit64(-1) == bytes;
}

/* SQLite's version, such as 3055000. */
int csq_version(void) { return sqlite3_libversion_number(); }
