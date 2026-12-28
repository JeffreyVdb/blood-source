/* Dedicated writer thread with bounded buffers for Blood Source server logs. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <pthread.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#define BS_LOG_SPARE_MAX ((size_t)262144)

typedef struct {
    uint8_t *data;
    size_t len;
    size_t cap;
} bs_log_buf;

typedef struct {
    int fd;
    int shape; /* 0 = plain, 1 = coloured, 2 = json */
    size_t max_pending;
    size_t max_urgent;
    uint64_t urgent_wait_ms;

    pthread_mutex_t mu;
    pthread_cond_t cv;
    pthread_cond_t urgent_cv;
    pthread_t thread;
    int has_thread;

    bs_log_buf pending;
    bs_log_buf urgent;
    bs_log_buf spare;
    uint64_t dropped_normal;
    uint64_t dropped_urgent;
    uint64_t urgent_seq;
    uint64_t urgent_flushed_seq;
    int stalled;
    int closing;
} bs_log_writer;

static int buf_append(bs_log_buf *b, const uint8_t *data, size_t len) {
    if (len == 0) {
        return 1;
    }
    if (len > SIZE_MAX - b->len) {
        return 0;
    }
    size_t need = b->len + len;
    if (need > b->cap) {
        size_t cap = b->cap > 0 ? b->cap : 4096;
        while (cap < need) {
            if (cap > SIZE_MAX / 2) {
                cap = need;
                break;
            }
            cap *= 2;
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

static void append_dropped_notice(bs_log_buf *b, int shape, int is_urgent, uint64_t count) {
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
    char line[256];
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
    if (n > 0 && (size_t)n < sizeof(line)) {
        (void)buf_append(b, (const uint8_t *)line, (size_t)n);
    }
}

static void write_all_fd(int fd, const uint8_t *data, size_t len) {
    size_t off = 0;
    while (off < len) {
        ssize_t n = write(fd, data + off, len - off);
        if (n > 0) {
            off += (size_t)n;
        } else if (n < 0 && errno == EINTR) {
            continue;
        } else {
            break;
        }
    }
}

static void *bs_log_writer_main(void *arg) {
    bs_log_writer *w = (bs_log_writer *)arg;
    for (;;) {
        pthread_mutex_lock(&w->mu);
        while (!w->closing && w->urgent.len == 0 && w->pending.len == 0 &&
               w->dropped_urgent == 0 && w->dropped_normal == 0) {
            pthread_cond_wait(&w->cv, &w->mu);
        }
        if (w->closing && w->urgent.len == 0 && w->pending.len == 0 &&
            w->dropped_urgent == 0 && w->dropped_normal == 0) {
            pthread_mutex_unlock(&w->mu);
            return NULL;
        }

        bs_log_buf batch = {NULL, 0, 0};
        int is_urgent_batch = 0;
        uint64_t batch_seq = 0;
        if (w->urgent.len > 0 || w->dropped_urgent > 0) {
            is_urgent_batch = 1;
            batch_seq = w->urgent_seq;
            if (w->dropped_urgent > 0) {
                uint64_t dropped = w->dropped_urgent;
                w->dropped_urgent = 0;
                append_dropped_notice(&w->urgent, w->shape, 1, dropped);
            }
            batch = w->urgent;
            w->urgent.data = NULL;
            w->urgent.len = 0;
            w->urgent.cap = 0;
        } else {
            if (w->dropped_normal > 0) {
                uint64_t dropped = w->dropped_normal;
                w->dropped_normal = 0;
                append_dropped_notice(&w->pending, w->shape, 0, dropped);
            }
            batch = w->pending;
            w->pending = w->spare;
            w->pending.len = 0;
            w->spare.data = NULL;
            w->spare.len = 0;
            w->spare.cap = 0;
        }
        pthread_mutex_unlock(&w->mu);

        if (batch.len > 0) {
            write_all_fd(w->fd, batch.data, batch.len);
        }

        pthread_mutex_lock(&w->mu);
        w->stalled = 0;
        if (is_urgent_batch && batch_seq > w->urgent_flushed_seq) {
            w->urgent_flushed_seq = batch_seq;
            pthread_cond_broadcast(&w->urgent_cv);
        }
        if (batch.data != NULL) {
            if (batch.cap <= BS_LOG_SPARE_MAX && w->spare.data == NULL) {
                batch.len = 0;
                w->spare = batch;
            } else {
                free(batch.data);
            }
        }
        pthread_mutex_unlock(&w->mu);
    }
}

uint64_t bs_system_log_open(int32_t fd, uint64_t max_pending, uint64_t max_urgent, int32_t shape, uint64_t urgent_wait_ms) {
    bs_log_writer *w = (bs_log_writer *)calloc(1, sizeof(bs_log_writer));
    if (w == NULL) {
        return 0;
    }
    w->fd = (int)fd;
    w->shape = (int)shape;
    w->max_pending = (size_t)max_pending;
    w->max_urgent = (size_t)max_urgent;
    w->urgent_wait_ms = urgent_wait_ms;

    if (pthread_mutex_init(&w->mu, NULL) != 0) {
        free(w);
        return 0;
    }
    if (pthread_cond_init(&w->cv, NULL) != 0) {
        pthread_mutex_destroy(&w->mu);
        free(w);
        return 0;
    }
    pthread_condattr_t attr;
    if (pthread_condattr_init(&attr) != 0) {
        pthread_cond_destroy(&w->cv);
        pthread_mutex_destroy(&w->mu);
        free(w);
        return 0;
    }
    (void)pthread_condattr_setclock(&attr, CLOCK_MONOTONIC);
    int cv_rc = pthread_cond_init(&w->urgent_cv, &attr);
    pthread_condattr_destroy(&attr);
    if (cv_rc != 0) {
        pthread_cond_destroy(&w->cv);
        pthread_mutex_destroy(&w->mu);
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
        pthread_cond_destroy(&w->urgent_cv);
        pthread_cond_destroy(&w->cv);
        pthread_mutex_destroy(&w->mu);
        free(w);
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
        int fits = (w->urgent.len == 0) ||
                   (w->urgent.len <= w->max_urgent && len <= w->max_urgent - w->urgent.len);
        if (!fits || !buf_append(&w->urgent, data, len)) {
            w->dropped_urgent += 1;
        }
        uint64_t target_seq = ++w->urgent_seq;
        pthread_cond_signal(&w->cv);
        if (!w->stalled && w->urgent_wait_ms > 0) {
            struct timespec dl;
            if (clock_gettime(CLOCK_MONOTONIC, &dl) == 0) {
                uint64_t add_sec = w->urgent_wait_ms / 1000;
                long add_ns = (long)((w->urgent_wait_ms % 1000) * 1000000ULL);
                dl.tv_sec += (time_t)add_sec;
                dl.tv_nsec += add_ns;
                if (dl.tv_nsec >= 1000000000L) {
                    dl.tv_sec += 1;
                    dl.tv_nsec -= 1000000000L;
                }
                while (!w->closing && !w->stalled && w->urgent_flushed_seq < target_seq) {
                    int rc = pthread_cond_timedwait(&w->urgent_cv, &w->mu, &dl);
                    if (rc == ETIMEDOUT) {
                        w->stalled = 1;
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

    int fits = (w->pending.len == 0) ||
               (w->pending.len <= w->max_pending && len <= w->max_pending - w->pending.len);
    if (!fits || !buf_append(&w->pending, data, len)) {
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
    pthread_cond_signal(&w->cv);
    pthread_cond_broadcast(&w->urgent_cv);
    pthread_mutex_unlock(&w->mu);
    if (w->has_thread) {
        pthread_join(w->thread, NULL);
    }
    free(w->pending.data);
    free(w->urgent.data);
    free(w->spare.data);
    pthread_cond_destroy(&w->urgent_cv);
    pthread_cond_destroy(&w->cv);
    pthread_mutex_destroy(&w->mu);
    free(w);
}

/* Small pipe helpers for unit tests exercising real paused-pipe backpressure. */
int32_t bs_system_log_pipe(int32_t *fds, size_t count, int32_t pipe_size) {
    if (fds == NULL || count < 2) {
        return -1;
    }
    int p[2] = {-1, -1};
    if (pipe2(p, O_CLOEXEC) != 0) {
        return -1;
    }
#ifdef F_SETPIPE_SZ
    if (pipe_size > 0) {
        (void)fcntl(p[1], F_SETPIPE_SZ, (int)pipe_size);
    }
#endif
    fds[0] = (int32_t)p[0];
    fds[1] = (int32_t)p[1];
    return 0;
}

int64_t bs_system_log_read(int32_t fd, uint8_t *out, size_t len) {
    if (out == NULL || len == 0) {
        return 0;
    }
    for (;;) {
        ssize_t n = read((int)fd, out, len);
        if (n < 0 && errno == EINTR) {
            continue;
        }
        return (int64_t)n;
    }
}

void bs_system_log_close_fd(int32_t fd) {
    if (fd >= 0) {
        (void)close((int)fd);
    }
}
