// Asks for page views and notes how long each one takes.
//
//   load PORT CONNECTIONS SECONDS VIEWS PLAN HEADERS
//
// With more than one connection a server may refuse a request with 503. That ends the page view, which is then
// counted as refused and has no time. Any other status than the expected one ends the program.
//
// STATUS/BYTES:PATH is a page of Blood Source, which may come without what took too long. Then PATH?patient=1 is
// asked at once, as the interface does, and belongs to the same page view. If that is not whole either, the program
// ends. BYTES is the length of a whole answer: one that is as long is not unpacked and looked at, to save time.
//
// PLAN has one page view on each line: a name, a tab, and the addresses of its requests with blanks
// between them, each as STATUS:PATH. They are asked one after the other over one connection that stays
// open, and the lines are taken in order, by whichever connection is free, and again from the first when
// all were taken. It ends after VIEWS views or SECONDS, whichever comes first; 0 is no limit. HEADERS is a
// file with lines to send with each request.
//
// Plain blocking sockets, one thread for each connection: it has to use little itself.
#include <arpa/inet.h>
#include <errno.h>
#include <netinet/tcp.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/resource.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>
#include <zlib.h>

enum { MOST = 16, MOST_VIEWS = 1 << 15, BUFFER = 1 << 18, BODY = 1 << 22, TEXT = 1 << 25 };
typedef struct { char *name; int count; char *request[MOST]; size_t length[MOST]; int status[MOST]; long long whole[MOST]; char *patient[MOST]; } View;
typedef struct { int view; double ms; } Took;
typedef struct { pthread_t thread; Took *took; size_t count, room; unsigned long long bytes; } Worker;

static View *views;
static int port, view_count, many;
static long limit;
static double end_at;
static atomic_long next, repeated, refused, patient;
static pthread_mutex_t first_refusal = PTHREAD_MUTEX_INITIALIZER;

static double now(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1e3 + t.tv_nsec / 1e6;
}

static void die(const char *what, const char *where) {
    fprintf(stderr, "load: %s: %.200s\n", what, where);
    exit(1);
}

static int dial(void) {
    struct sockaddr_in to = {.sin_family = AF_INET, .sin_port = htons(port), .sin_addr.s_addr = htonl(INADDR_LOOPBACK)};
    int s = socket(AF_INET, SOCK_STREAM, 0), on = 1;
    if (s < 0 || connect(s, (struct sockaddr *)&to, sizeof to)) die("connect", strerror(errno));
    setsockopt(s, IPPROTO_TCP, TCP_NODELAY, &on, sizeof on);
    return s;
}

typedef struct { int s; char *data, *body; size_t from, to, length; unsigned long long bytes; } In;

static int more(In *in) {
    if (in->from == in->to) in->from = in->to = 0;
    if (in->to == BUFFER) {
        memmove(in->data, in->data + in->from, in->to - in->from);
        in->to -= in->from;
        in->from = 0;
    }
    if (in->to == BUFFER) return 0;
    ssize_t n = recv(in->s, in->data + in->to, BUFFER - in->to, 0);
    if (n <= 0) return 0;
    in->to += n;
    in->bytes += n;
    return 1;
}

// A line, without its end. It stays valid until the next call.
static char *line(In *in) {
    for (;;) {
        char *at = memchr(in->data + in->from, '\n', in->to - in->from);
        if (at) {
            char *begin = in->data + in->from;
            in->from = at + 1 - in->data;
            if (at > begin && at[-1] == '\r') at--;
            *at = 0;
            return begin;
        }
        if (!more(in)) return NULL;
    }
}

static int skip(In *in, size_t n) {
    while (n) {
        if (in->from == in->to && !more(in)) return 0;
        size_t part = in->to - in->from < n ? in->to - in->from : n;
        if (in->length + part <= BODY) memcpy(in->body + in->length, in->data + in->from, part);
        in->length += part;
        in->from += part;
        n -= part;
    }
    return 1;
}

// Reads one answer. 1 if it is all there, 0 if the connection ended before its first byte.
static int answer(In *in, int want, int *closes, const char *request, int *no, long long *size) {
    char *l = line(in);
    if (!l) return 0;
    *no = many && !strncmp(l, "HTTP/1.1 503", 12) && want != 503;
    if (!*no && (strncmp(l, "HTTP/1.1 ", 9) || atoi(l + 9) != want)) {
        fprintf(stderr, "load: wanted %d and got: %s\n", want, l);
        // What the server says about it, as far as it has arrived.
        while ((l = line(in)) && *l) {}
        fprintf(stderr, "load: %.*s\n", (int)(in->to - in->from < 500 ? in->to - in->from : 500), in->data + in->from);
        die("request", request);
    }
    long long length = -1;
    int chunked = 0;
    while ((l = line(in)) && *l) {
        if (!strncasecmp(l, "content-length:", 15)) length = atoll(l + 15);
        else if (!strncasecmp(l, "transfer-encoding:", 18)) chunked = strstr(l, "chunked") != NULL;
        else if (!strncasecmp(l, "connection:", 11)) *closes = strcasestr(l, "close") != NULL;
    }
    if (!l) die("the answer ended early", request);
    *size = length;
    in->length = 0;
    if (chunked) {
        for (*size = 0;;) {
            if (!(l = line(in))) die("the answer ended early", request);
            size_t n = strtoul(l, NULL, 16);
            if (n && !skip(in, n)) die("the answer ended early", request);
            *size += n;
            if (!line(in)) die("the answer ended early", request);
            if (!n) return 1;
        }
    }
    if (length < 0) die("an answer without a length", request);
    if (*no && atomic_fetch_add(&refused, 1) == 0) {
        // The first one is shown with its words, so that somebody can find out why.
        while ((long long)(in->to - in->from) < length && in->to - in->from < 500 && more(in)) {}
        pthread_mutex_lock(&first_refusal);
        size_t have = in->to - in->from;
        fprintf(stderr, "load: refused: %.*s: %.*s\n", (int)strcspn(request, "\r"), request, (int)(have < (size_t)length ? have : (size_t)length), in->data + in->from);
        pthread_mutex_unlock(&first_refusal);
    }
    if (!skip(in, length)) die("the answer ended early", request);
    return 1;
}

// Whether a page of Blood Source lacks what its interface asks for once more. A quote inside a text of JSON has a
// backslash before it, so these cannot be a part of a text.
static int lacks(In *in, const char *request) {
    static const char *const late[] = {"\"last\":null", "\"last_commits\":null", "\"commits\":null", "\"complete\":false", "\"diff\":null", "\"branches\":null", "\"tags\":null", "\"blame\":null"};
    static _Thread_local char *text;
    if (!text && !(text = malloc(TEXT))) die("memory", request);
    if (in->length > BODY) die("a page that is too long", request);
    z_stream z = {.next_in = (Bytef *)in->body, .avail_in = in->length, .next_out = (Bytef *)text, .avail_out = TEXT - 1};
    // 15 + 32: gzip.
    if (inflateInit2(&z, 15 + 32) != Z_OK || inflate(&z, Z_FINISH) != Z_STREAM_END) die("a page that cannot be unpacked", request);
    text[z.total_out] = 0;
    inflateEnd(&z);
    for (size_t i = 0; i < sizeof late / sizeof *late; i++)
        if (strstr(text, late[i])) return 1;
    // The list of all commits, without its graph. That of one file never has one.
    return strstr(text, "\"graph\":false") && strstr(text, "\"path\":\"\"");
}

// Sends one request until it has an answer, and gives the length of its body.
static long long ask(In *in, const char *request, size_t length, int status, int *no) {
    for (int again = 0;; again++) {
        int closes = 0;
        long long size = 0;
        if (in->s < 0) {
            in->s = dial();
            in->from = in->to = 0;
        }
        int fine = send(in->s, request, length, MSG_NOSIGNAL) == (ssize_t)length && answer(in, status, &closes, request, no, &size);
        if (!fine || closes) {
            close(in->s);
            in->s = -1;
        }
        if (fine) return size;
        atomic_fetch_add(&repeated, 1);
        if (again == 2) die("no answer", request);
    }
}

static void *work(void *arg) {
    Worker *w = arg;
    In in = {.s = -1, .data = malloc(BUFFER), .body = malloc(BODY)};
    for (;;) {
        long n = atomic_fetch_add(&next, 1);
        if ((end_at && now() >= end_at) || (limit && n >= limit)) break;
        View *v = &views[n % view_count];
        double begin = now();
        int no = 0;
        for (int i = 0; i < v->count && !no; i++) {
            long long size = ask(&in, v->request[i], v->length[i], v->status[i], &no);
            if (no || !v->whole[i] || size == v->whole[i] || !lacks(&in, v->request[i])) continue;
            atomic_fetch_add(&patient, 1);
            size = ask(&in, v->patient[i], strlen(v->patient[i]), v->status[i], &no);
            if (!no && size != v->whole[i] && lacks(&in, v->patient[i])) die("not whole, also with patience", v->patient[i]);
        }
        if (no) continue;
        if (w->count == w->room) w->took = realloc(w->took, (w->room = w->room * 2 + 64) * sizeof *w->took);
        w->took[w->count++] = (Took){n % view_count, now() - begin};
    }
    w->bytes = in.bytes;
    if (in.s >= 0) close(in.s);
    return NULL;
}

static char *load_file(const char *path) {
    FILE *f = fopen(path, "r");
    if (!f) die("open", path);
    char *data = calloc(1, 1 << 23);
    if (fread(data, 1, (1 << 23) - 1, f) == (1 << 23) - 1) die("too long", path);
    fclose(f);
    return data;
}

int main(int argc, char **argv) {
    if (argc != 7) return fprintf(stderr, "usage: load PORT CONNECTIONS SECONDS VIEWS PLAN HEADERS\n"), 2;
    port = atoi(argv[1]);
    int connections = atoi(argv[2]);
    many = connections > 1;
    double seconds = atof(argv[3]);
    limit = atol(argv[4]);
    if (!seconds && !limit) die("no end", "SECONDS and VIEWS are 0");
    char *plan = load_file(argv[5]), *headers = load_file(argv[6]), *kept;
    views = calloc(MOST_VIEWS, sizeof *views);
    for (char *l = strtok_r(plan, "\n", &kept); l && view_count < MOST_VIEWS; l = strtok_r(NULL, "\n", &kept)) {
        View *v = &views[view_count++];
        char *tab = strchr(l, '\t'), *inner;
        if (!tab) die("a line without a tab", l);
        *tab = 0;
        v->name = l;
        for (char *p = strtok_r(tab + 1, " ", &inner); p; p = strtok_r(NULL, " ", &inner)) {
            if (v->count == MOST) die("too many requests", l);
            char *path = strchr(p, ':');
            if (!path) die("a request without a status", p);
            v->status[v->count] = atoi(p);
            char *whole = memchr(p, '/', path - p);
            if (whole) {
                v->whole[v->count] = atoll(whole + 1);
                if (v->whole[v->count] <= 0 || asprintf(&v->patient[v->count], "GET %s%cpatient=1 HTTP/1.1\r\nHost: 127.0.0.1:%d\r\n%s\r\n", path + 1, strchr(path, '?') ? '&' : '?', port, headers) < 0) die("a length that is none", p);
            }
            int n = asprintf(&v->request[v->count], "GET %s HTTP/1.1\r\nHost: 127.0.0.1:%d\r\n%s\r\n", path + 1, port, headers);
            v->length[v->count++] = n;
        }
    }
    if (!view_count) die("no page views", argv[5]);
    Worker *workers = calloc(connections, sizeof *workers);
    double begin = now();
    if (seconds) end_at = begin + seconds * 1e3;
    for (int i = 0; i < connections; i++) pthread_create(&workers[i].thread, NULL, work, &workers[i]);
    for (int i = 0; i < connections; i++) pthread_join(workers[i].thread, NULL);
    double took = now() - begin;
    struct rusage own;
    getrusage(RUSAGE_SELF, &own);
    unsigned long long bytes = 0;
    for (int i = 0; i < connections; i++) bytes += workers[i].bytes;
    printf("{\"ms\": %.3f, \"bytes\": %llu, \"own_cpu_ms\": %.1f, \"repeated\": %ld, \"refused\": %ld, \"patient\": %ld, \"views\": [", took, bytes,
        (own.ru_utime.tv_sec + own.ru_stime.tv_sec) * 1e3 + (own.ru_utime.tv_usec + own.ru_stime.tv_usec) / 1e3, atomic_load(&repeated), atomic_load(&refused), atomic_load(&patient));
    const char *between = "";
    for (int i = 0; i < connections; i++)
        for (size_t k = 0; k < workers[i].count; k++, between = ", ")
            printf("%s[\"%s\", %.3f]", between, views[workers[i].took[k].view].name, workers[i].took[k].ms);
    printf("]}\n");
}
