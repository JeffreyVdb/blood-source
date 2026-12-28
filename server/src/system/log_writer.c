/* Dedicated writer thread with bounded buffers and bounded shutdown flush for Blood Source logs. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <limits.h>
#include <poll.h>
#include <pthread.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

#ifndef PIPE_BUF
#define PIPE_BUF 4096
#endif

#define BS_LOG_SPARE_MAX ((size_t)262144)
#define BS_LOG_NOTICE_RESERVE ((size_t)256)
#define BS_LOG_RETRY_BACKOFF_MS ((uint64_t)250)
#define BS_LOG_STALL_COOLDOWN_MS ((uint64_t)1000)
#define BS_LOG_JOIN_GRACE_MS ((uint64_t)200)

enum {
    BS_WRITE_OK = 0,
    BS_WRITE_TIMED_OUT = 1,
    BS_WRITE_FAILED = 2
};

typedef struct {
    uint8_t *data;
    size_t len;
    size_t cap;
} bs_log_buf;

typedef struct {
    int fd;
    int shape; /* 0 = plain, 1 = coloured, 2 = json */
    int wake_pipe[2];
    int is_socket;
    int use_poll;
    size_t chunk_limit;
    size_t max_pending;
    size_t max_urgent;
    uint64_t urgent_wait_ms;
    uint64_t close_wait_ms;

    pthread_mutex_t mu;
    pthread_cond_t cv;        /* CLOCK_MONOTONIC */
    pthread_cond_t urgent_cv; /* CLOCK_MONOTONIC */
    pthread_cond_t exit_cv;   /* CLOCK_MONOTONIC */
    pthread_t thread;
    int has_thread;

    bs_log_buf pending;
    bs_log_buf urgent;
    bs_log_buf spare;
    uint64_t dropped_normal;
    uint64_t dropped_urgent;
    uint64_t urgent_seq;
    uint64_t urgent_flushed_seq;
    uint64_t stalled_until_ns;
    int closing;
    uint64_t close_deadline_ns;
    int exited;
    int abandoned;

    /* Owned solely by the writer thread. */
    int mid_line;
    int write_failed;
    int last_was_urgent;
    uint64_t next_retry_ns;
} bs_log_writer;

static uint64_t mono_now_ns(void) {
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC, &ts) != 0) {
        return 0;
    }
    return (uint64_t)ts.tv_sec * 1000000000ULL + (uint64_t)ts.tv_nsec;
}

static uint64_t add_ms_ns(uint64_t base_ns, uint64_t ms) {
    if (ms > (UINT64_MAX - base_ns) / 1000000ULL) {
        return UINT64_MAX;
    }
    return base_ns + ms * 1000000ULL;
}

static struct timespec ns_to_timespec(uint64_t ns) {
    struct timespec ts;
    ts.tv_sec = (time_t)(ns / 1000000000ULL);
    ts.tv_nsec = (long)(ns % 1000000000ULL);
    return ts;
}

static int init_mono_cond(pthread_cond_t *cv) {
    pthread_condattr_t attr;
    if (pthread_condattr_init(&attr) != 0) {
        return -1;
    }
    if (pthread_condattr_setclock(&attr, CLOCK_MONOTONIC) != 0) {
        pthread_condattr_destroy(&attr);
        return -1;
    }
    int rc = pthread_cond_init(cv, &attr);
    pthread_condattr_destroy(&attr);
    return rc;
}

static void bs_log_writer_destroy(bs_log_writer *w) {
    free(w->pending.data);
    free(w->urgent.data);
    free(w->spare.data);
    if (w->wake_pipe[0] >= 0) {
        (void)close(w->wake_pipe[0]);
    }
    if (w->wake_pipe[1] >= 0) {
        (void)close(w->wake_pipe[1]);
    }
    pthread_cond_destroy(&w->exit_cv);
    pthread_cond_destroy(&w->urgent_cv);
    pthread_cond_destroy(&w->cv);
    pthread_mutex_destroy(&w->mu);
    free(w);
}

static int buf_append(bs_log_buf *b, const uint8_t *data, size_t len, size_t max_cap) {
    if (len == 0) {
        return 1;
    }
    if (len > SIZE_MAX - b->len) {
        return 0;
    }
    size_t need = b->len + len;
    if (max_cap > 0 && need > max_cap) {
        return 0;
    }
    if (need > b->cap) {
        size_t cap = b->cap > 0 ? b->cap : 4096;
        if (max_cap > 0 && cap > max_cap) {
            cap = max_cap;
        }
        while (cap < need) {
            if (cap > SIZE_MAX / 2) {
                cap = need;
                break;
            }
            cap *= 2;
            if (max_cap > 0 && cap > max_cap) {
                cap = max_cap;
                break;
            }
        }
        uint8_t *next = (uint8_t *)realloc(b->data, cap);
        if (next == NULL) {
            return 0;
        }
        b->data = next;
        b->cap = cap;
    }
    memcpy(b->data + b->len, data, len);
    b->len = need;
    return 1;
}

static int append_dropped_notice(bs_log_buf *b, size_t max_cap, int shape, int is_urgent, uint64_t count) {
    struct timespec ts;
    struct tm tm_utc;
    if (clock_gettime(CLOCK_REALTIME, &ts) != 0) {
        ts.tv_sec = 0;
    }
    if (gmtime_r(&ts.tv_sec, &tm_utc) == NULL) {
        memset(&tm_utc, 0, sizeof(tm_utc));
        tm_utc.tm_year = 70;
        tm_utc.tm_mday = 1;
    }
    char stamp[32];
    snprintf(stamp, sizeof(stamp), "%04d-%02d-%02dT%02d:%02d:%02dZ",
             tm_utc.tm_year + 1900, tm_utc.tm_mon + 1, tm_utc.tm_mday,
             tm_utc.tm_hour, tm_utc.tm_min, tm_utc.tm_sec);

    const char *msg = is_urgent ? "dropped warning or error log records" : "dropped log records";
    char line[BS_LOG_NOTICE_RESERVE];
    int n = 0;
    if (shape == 2) {
        const char *lvl = is_urgent ? "error" : "warn";
        n = snprintf(line, sizeof(line),
                     "{\"ts\":\"%s\",\"level\":\"%s\",\"kind\":\"event\",\"target\":\"log\",\"msg\":\"%s\",\"fields\":{\"count\":%" PRIu64 "}}\n",
                     stamp, lvl, msg, count);
    } else if (shape == 1) {
        const char *ansi = is_urgent ? "\x1b[31mERROR\x1b[0m" : "\x1b[33mWARN \x1b[0m";
        n = snprintf(line, sizeof(line), "%s %s log: %s count=%" PRIu64 "\n", stamp, ansi, msg, count);
    } else {
        const char *lvl = is_urgent ? "ERROR" : "WARN ";
        n = snprintf(line, sizeof(line), "%s %s log: %s count=%" PRIu64 "\n", stamp, lvl, msg, count);
    }
    if (n <= 0 || (size_t)n >= sizeof(line)) {
        return 0;
    }
    return buf_append(b, (const uint8_t *)line, (size_t)n, max_cap);
}

static uint64_t count_newlines(const uint8_t *data, size_t from, size_t to) {
    uint64_t n = 0;
    for (size_t i = from; i < to; ++i) {
        if (data[i] == (uint8_t)'\n') {
            n += 1;
        }
    }
    return n;
}

static size_t pick_chunk_len(const uint8_t *data, size_t rem, size_t limit) {
    if (rem <= limit) {
        return rem;
    }
    /* End on a line break within limit whenever a full line fits. */
    for (size_t i = limit; i > 0; --i) {
        if (data[i - 1] == (uint8_t)'\n') {
            return i;
        }
    }
    return limit;
}

static void drain_wake_pipe(int fd) {
    uint8_t sink[64];
    for (;;) {
        ssize_t n = read(fd, sink, sizeof(sink));
        if (n > 0) {
            continue;
        }
        if (n < 0 && errno == EINTR) {
            continue;
        }
        break;
    }
}

static void refresh_closing(bs_log_writer *w, int *closing, uint64_t *deadline_ns) {
    pthread_mutex_lock(&w->mu);
    *closing = w->closing;
    *deadline_ns = w->close_deadline_ns;
    pthread_mutex_unlock(&w->mu);
}

static int poll_writable(bs_log_writer *w, int *closing, uint64_t *deadline_ns) {
    for (;;) {
        struct pollfd pfds[2];
        nfds_t nfds = 1;
        int timeout_ms = -1;
        pfds[0].fd = w->fd;
        pfds[0].events = POLLOUT;
        pfds[0].revents = 0;
        if (*closing) {
            uint64_t now = mono_now_ns();
            if (now >= *deadline_ns) {
                return BS_WRITE_TIMED_OUT;
            }
            uint64_t rem_ms = (*deadline_ns - now + 999999ULL) / 1000000ULL;
            timeout_ms = rem_ms > (uint64_t)INT_MAX ? INT_MAX : (int)rem_ms;
        } else if (w->wake_pipe[0] >= 0) {
            pfds[1].fd = w->wake_pipe[0];
            pfds[1].events = POLLIN;
            pfds[1].revents = 0;
            nfds = 2;
        }

        int rc = poll(pfds, nfds, timeout_ms);
        if (rc < 0) {
            if (errno == EINTR) {
                continue;
            }
            return BS_WRITE_FAILED;
        }
        if (rc == 0) {
            return BS_WRITE_TIMED_OUT;
        }
        if (nfds == 2 && (pfds[1].revents & POLLIN)) {
            drain_wake_pipe(w->wake_pipe[0]);
            refresh_closing(w, closing, deadline_ns);
            if (*closing && mono_now_ns() >= *deadline_ns) {
                return BS_WRITE_TIMED_OUT;
            }
            if (!(pfds[0].revents & (POLLOUT | POLLERR | POLLHUP | POLLNVAL))) {
                continue;
            }
        }
        if (pfds[0].revents & POLLNVAL) {
            return BS_WRITE_FAILED;
        }
        if ((pfds[0].revents & (POLLERR | POLLHUP)) && !(pfds[0].revents & POLLOUT)) {
            return BS_WRITE_FAILED;
        }
        if (pfds[0].revents & POLLOUT) {
            return BS_WRITE_OK;
        }
    }
}

static int wait_brief_backoff(bs_log_writer *w, int *closing, uint64_t *deadline_ns) {
    int timeout_ms = 1;
    if (*closing) {
        uint64_t now = mono_now_ns();
        if (now >= *deadline_ns) {
            return BS_WRITE_TIMED_OUT;
        }
        uint64_t rem_ms = (*deadline_ns - now + 999999ULL) / 1000000ULL;
        if (rem_ms == 0) {
            return BS_WRITE_TIMED_OUT;
        }
        if (rem_ms < (uint64_t)timeout_ms) {
            timeout_ms = (int)rem_ms;
        }
    }
    struct pollfd pfd;
    pfd.fd = w->wake_pipe[0];
    pfd.events = POLLIN;
    pfd.revents = 0;
    int rc = poll(&pfd, w->wake_pipe[0] >= 0 ? 1 : 0, timeout_ms);
    if (rc > 0 && (pfd.revents & POLLIN)) {
        drain_wake_pipe(w->wake_pipe[0]);
        refresh_closing(w, closing, deadline_ns);
        if (*closing && mono_now_ns() >= *deadline_ns) {
            return BS_WRITE_TIMED_OUT;
        }
    }
    return BS_WRITE_OK;
}

static int write_bytes_to_fd(bs_log_writer *w, const uint8_t *data, size_t len,
                             size_t *written_out, int *closing, uint64_t *deadline_ns) {
    size_t off = 0;
    /* Sockets use per-call MSG_DONTWAIT without altering O_NONBLOCK; pipes/ttys poll first. */
    int need_poll = (!w->is_socket && w->use_poll);
    while (off < len) {
        if (*closing && mono_now_ns() >= *deadline_ns) {
            *written_out = off;
            return BS_WRITE_TIMED_OUT;
        }
        int polled = 0;
        if (need_poll) {
            int pr = poll_writable(w, closing, deadline_ns);
            if (pr != BS_WRITE_OK) {
                *written_out = off;
                return pr;
            }
            polled = 1;
        }
        size_t chunk = pick_chunk_len(data + off, len - off, w->chunk_limit);
        ssize_t n;
        if (w->is_socket) {
            n = send(w->fd, data + off, chunk, MSG_DONTWAIT | MSG_NOSIGNAL);
        } else {
            n = write(w->fd, data + off, chunk);
        }
        if (n > 0) {
            w->mid_line = (data[off + (size_t)n - 1] != (uint8_t)'\n') ? 1 : 0;
            off += (size_t)n;
            need_poll = (!w->is_socket && w->use_poll);
            continue;
        }
        if (n < 0 && errno == EINTR) {
            continue;
        }
        if (n < 0 && (errno == EAGAIN || errno == EWOULDBLOCK)) {
            /* Keep offset intact and wait until writable instead of dropping bytes. */
            if (polled) {
                int br = wait_brief_backoff(w, closing, deadline_ns);
                if (br != BS_WRITE_OK) {
                    *written_out = off;
                    return br;
                }
            }
            need_poll = 1;
            continue;
        }
        if (w->is_socket && n < 0 && errno == ENOTSOCK) {
            w->is_socket = 0;
            w->use_poll = 1;
            need_poll = 1;
            continue;
        }
        *written_out = off;
        return BS_WRITE_FAILED;
    }
    *written_out = off;
    return BS_WRITE_OK;
}

static int write_batch(bs_log_writer *w, const bs_log_buf *batch, size_t *written_out,
                       int *closing, uint64_t *deadline_ns) {
    *written_out = 0;
    if (w->mid_line) {
        static const uint8_t nl = (uint8_t)'\n';
        size_t nl_written = 0;
        int nr = write_bytes_to_fd(w, &nl, 1, &nl_written, closing, deadline_ns);
        if (nr != BS_WRITE_OK) {
            return nr;
        }
    }
    return write_bytes_to_fd(w, batch->data, batch->len, written_out, closing, deadline_ns);
}

static void *bs_log_writer_main(void *arg) {
    bs_log_writer *w = (bs_log_writer *)arg;
    for (;;) {
        pthread_mutex_lock(&w->mu);
        for (;;) {
            int has_records = (w->urgent.len > 0 || w->pending.len > 0);
            int has_notices = (w->dropped_urgent > 0 || w->dropped_normal > 0);
            if (w->closing) {
                if ((!has_records && !has_notices) || mono_now_ns() >= w->close_deadline_ns) {
                    goto finish;
                }
                break;
            }
            if (!has_records && (!has_notices || w->write_failed)) {
                pthread_cond_wait(&w->cv, &w->mu);
                continue;
            }
            if (w->write_failed) {
                uint64_t now = mono_now_ns();
                if (now < w->next_retry_ns) {
                    struct timespec dl = ns_to_timespec(w->next_retry_ns);
                    (void)pthread_cond_timedwait(&w->cv, &w->mu, &dl);
                    continue;
                }
            }
            break;
        }

        int closing = w->closing;
        uint64_t deadline_ns = w->close_deadline_ns;
        bs_log_buf batch = {NULL, 0, 0};
        int has_urgent = (w->urgent.len > 0 || w->dropped_urgent > 0);
        int has_pending = (w->pending.len > 0 || w->dropped_normal > 0);
        /* Alternate when both queues hold data so urgent lines cannot starve ordinary ones. */
        int is_urgent_batch = has_urgent && (!has_pending || !w->last_was_urgent);
        w->last_was_urgent = is_urgent_batch;
        uint64_t batch_seq = 0;
        size_t notice_start = 0;
        uint64_t notice_count = 0;

        if (is_urgent_batch) {
            batch_seq = w->urgent_seq;
            notice_start = w->urgent.len;
            if (w->dropped_urgent > 0) {
                uint64_t dropped = w->dropped_urgent;
                if (append_dropped_notice(&w->urgent, w->max_urgent, w->shape, 1, dropped)) {
                    w->dropped_urgent = 0;
                    notice_count = dropped;
                }
            }
            batch = w->urgent;
            w->urgent.data = NULL;
            w->urgent.len = 0;
            w->urgent.cap = 0;
        } else {
            notice_start = w->pending.len;
            if (w->dropped_normal > 0) {
                uint64_t dropped = w->dropped_normal;
                if (append_dropped_notice(&w->pending, w->max_pending, w->shape, 0, dropped)) {
                    w->dropped_normal = 0;
                    notice_count = dropped;
                }
            }
            batch = w->pending;
            w->pending = w->spare;
            w->pending.len = 0;
            w->spare.data = NULL;
            w->spare.len = 0;
            w->spare.cap = 0;
        }
        pthread_mutex_unlock(&w->mu);

        size_t written = 0;
        int res = BS_WRITE_OK;
        if (batch.len > 0) {
            res = write_batch(w, &batch, &written, &closing, &deadline_ns);
        } else {
            /* Notice allocation failed under OOM with no records queued. */
            res = BS_WRITE_FAILED;
        }

        pthread_mutex_lock(&w->mu);
        if (res == BS_WRITE_OK) {
            w->write_failed = 0;
            if (is_urgent_batch && batch_seq > w->urgent_flushed_seq) {
                w->urgent_flushed_seq = batch_seq;
                pthread_cond_broadcast(&w->urgent_cv);
            }
        } else {
            uint64_t lost = 0;
            if (written < notice_start) {
                lost += count_newlines(batch.data, written, notice_start);
            }
            if (notice_count > 0 && written < batch.len) {
                lost += notice_count;
            }
            if (is_urgent_batch) {
                w->dropped_urgent += lost;
            } else {
                w->dropped_normal += lost;
            }
            uint64_t now = mono_now_ns();
            w->stalled_until_ns = add_ms_ns(now, BS_LOG_STALL_COOLDOWN_MS);
            w->write_failed = 1;
            w->next_retry_ns = add_ms_ns(now, BS_LOG_RETRY_BACKOFF_MS);
            pthread_cond_broadcast(&w->urgent_cv);
        }

        if (batch.data != NULL) {
            if (batch.cap <= BS_LOG_SPARE_MAX && batch.cap <= w->max_pending && w->spare.data == NULL) {
                batch.len = 0;
                w->spare = batch;
            } else {
                free(batch.data);
            }
        }

        if (res == BS_WRITE_TIMED_OUT || (res == BS_WRITE_FAILED && w->closing)) {
            goto finish;
        }
        pthread_mutex_unlock(&w->mu);
    }

finish:
    w->exited = 1;
    int abandoned = w->abandoned;
    pthread_cond_broadcast(&w->urgent_cv);
    pthread_cond_broadcast(&w->exit_cv);
    pthread_mutex_unlock(&w->mu);
    if (abandoned) {
        bs_log_writer_destroy(w);
    }
    return NULL;
}

uint64_t bs_system_log_open(int32_t fd, uint64_t max_pending, uint64_t max_urgent,
                            int32_t shape, uint64_t urgent_wait_ms, uint64_t close_wait_ms) {
    bs_log_writer *w = (bs_log_writer *)calloc(1, sizeof(bs_log_writer));
    if (w == NULL) {
        return 0;
    }
    w->fd = (int)fd;
    w->shape = (int)shape;
    w->wake_pipe[0] = -1;
    w->wake_pipe[1] = -1;
    w->max_pending = (size_t)max_pending;
    w->max_urgent = (size_t)max_urgent;
    w->urgent_wait_ms = urgent_wait_ms;
    w->close_wait_ms = close_wait_ms;

    struct stat st;
    if (fstat((int)fd, &st) == 0) {
        if (S_ISSOCK(st.st_mode)) {
            w->is_socket = 1;
            w->use_poll = 1;
            w->chunk_limit = PIPE_BUF;
        } else if (S_ISFIFO(st.st_mode)) {
            w->use_poll = 1;
            w->chunk_limit = PIPE_BUF;
        } else if (S_ISCHR(st.st_mode)) {
            w->use_poll = 1;
            /* Linux n_tty POLLOUT wakes at WAKEUP_CHARS (256); keep tty writes within that. */
            w->chunk_limit = isatty((int)fd) ? 256 : 65536;
        } else if (S_ISREG(st.st_mode)) {
            w->use_poll = 0;
            w->chunk_limit = 65536;
        } else {
            w->use_poll = 1;
            w->chunk_limit = PIPE_BUF;
        }
    } else {
        w->use_poll = 1;
        w->chunk_limit = PIPE_BUF;
    }

    if (pipe2(w->wake_pipe, O_CLOEXEC | O_NONBLOCK) != 0) {
        free(w);
        return 0;
    }

    if (pthread_mutex_init(&w->mu, NULL) != 0) {
        (void)close(w->wake_pipe[0]);
        (void)close(w->wake_pipe[1]);
        free(w);
        return 0;
    }
    if (init_mono_cond(&w->cv) != 0) {
        pthread_mutex_destroy(&w->mu);
        (void)close(w->wake_pipe[0]);
        (void)close(w->wake_pipe[1]);
        free(w);
        return 0;
    }
    if (init_mono_cond(&w->urgent_cv) != 0) {
        pthread_cond_destroy(&w->cv);
        pthread_mutex_destroy(&w->mu);
        (void)close(w->wake_pipe[0]);
        (void)close(w->wake_pipe[1]);
        free(w);
        return 0;
    }
    if (init_mono_cond(&w->exit_cv) != 0) {
        pthread_cond_destroy(&w->urgent_cv);
        pthread_cond_destroy(&w->cv);
        pthread_mutex_destroy(&w->mu);
        (void)close(w->wake_pipe[0]);
        (void)close(w->wake_pipe[1]);
        free(w);
        return 0;
    }

    /* Block SIGINT/SIGTERM/SIGPIPE on the writer thread so server signalfd catches stop signals. */
    sigset_t block, old;
    sigemptyset(&block);
    sigaddset(&block, SIGINT);
    sigaddset(&block, SIGTERM);
    sigaddset(&block, SIGPIPE);
    pthread_sigmask(SIG_BLOCK, &block, &old);
    int rc = pthread_create(&w->thread, NULL, bs_log_writer_main, w);
    pthread_sigmask(SIG_SETMASK, &old, NULL);
    if (rc != 0) {
        bs_log_writer_destroy(w);
        return 0;
    }
    w->has_thread = 1;
    return (uint64_t)(uintptr_t)w;
}

void bs_system_log_push(uint64_t handle, const uint8_t *data, size_t len, int32_t urgent) {
    if (handle == 0 || data == NULL || len == 0) {
        return;
    }
    bs_log_writer *w = (bs_log_writer *)(uintptr_t)handle;
    pthread_mutex_lock(&w->mu);
    if (w->closing) {
        pthread_mutex_unlock(&w->mu);
        return;
    }

    if (urgent != 0) {
        /* Reserve BS_LOG_NOTICE_RESERVE within max_urgent so a dropped notice never doubles it. */
        size_t data_limit = w->max_urgent > BS_LOG_NOTICE_RESERVE ? w->max_urgent - BS_LOG_NOTICE_RESERVE : 0;
        int fits = (w->urgent.len <= data_limit && len <= data_limit - w->urgent.len);
        if (!fits || !buf_append(&w->urgent, data, len, w->max_urgent)) {
            w->dropped_urgent += 1;
        }
        uint64_t target_seq = ++w->urgent_seq;
        pthread_cond_signal(&w->cv);
        if (w->urgent_wait_ms > 0) {
            uint64_t now = mono_now_ns();
            if (now >= w->stalled_until_ns) {
                uint64_t dl_ns = add_ms_ns(now, w->urgent_wait_ms);
                struct timespec dl = ns_to_timespec(dl_ns);
                while (!w->closing && w->urgent_flushed_seq < target_seq) {
                    if (mono_now_ns() < w->stalled_until_ns) {
                        break;
                    }
                    int rc = pthread_cond_timedwait(&w->urgent_cv, &w->mu, &dl);
                    if (rc == ETIMEDOUT) {
                        w->stalled_until_ns = add_ms_ns(mono_now_ns(), BS_LOG_STALL_COOLDOWN_MS);
                        pthread_cond_broadcast(&w->urgent_cv);
                        break;
                    }
                    if (rc != 0 && rc != EINTR) {
                        break;
                    }
                }
            }
        }
        pthread_mutex_unlock(&w->mu);
        return;
    }

    size_t data_limit = w->max_pending > BS_LOG_NOTICE_RESERVE ? w->max_pending - BS_LOG_NOTICE_RESERVE : 0;
    int fits = (w->pending.len <= data_limit && len <= data_limit - w->pending.len);
    if (!fits || !buf_append(&w->pending, data, len, w->max_pending)) {
        w->dropped_normal += 1;
    }
    pthread_cond_signal(&w->cv);
    pthread_mutex_unlock(&w->mu);
}

void bs_system_log_close(uint64_t handle) {
    if (handle == 0) {
        return;
    }
    bs_log_writer *w = (bs_log_writer *)(uintptr_t)handle;
    pthread_mutex_lock(&w->mu);
    w->closing = 1;
    w->close_deadline_ns = add_ms_ns(mono_now_ns(), w->close_wait_ms);
    pthread_cond_signal(&w->cv);
    pthread_cond_broadcast(&w->urgent_cv);
    if (w->wake_pipe[1] >= 0) {
        uint8_t b = 1;
        ssize_t ignored = write(w->wake_pipe[1], &b, 1);
        (void)ignored;
    }
    uint64_t join_dl_ns = add_ms_ns(w->close_deadline_ns, BS_LOG_JOIN_GRACE_MS);
    struct timespec join_dl = ns_to_timespec(join_dl_ns);
    while (w->has_thread && !w->exited) {
        int rc = pthread_cond_timedwait(&w->exit_cv, &w->mu, &join_dl);
        if (rc == ETIMEDOUT || (rc != 0 && rc != EINTR)) {
            break;
        }
    }
    int join_now = (!w->has_thread || w->exited);
    pthread_t tid = w->thread;
    if (!join_now) {
        /* Keep writer memory alive until the detached thread itself exits (or process ends). */
        w->abandoned = 1;
        (void)pthread_detach(tid);
    }
    pthread_mutex_unlock(&w->mu);
    if (join_now) {
        if (w->has_thread) {
            (void)pthread_join(tid, NULL);
        }
        bs_log_writer_destroy(w);
    }
}
