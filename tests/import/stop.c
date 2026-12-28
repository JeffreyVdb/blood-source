/* Only loaded by run.py. Intercept the write made by transfer(). */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

ssize_t write(int fd, const void *buf, size_t count) {
    ssize_t (*real_write)(int, const void *, size_t) = dlsym(RTLD_NEXT, "write");
    char path[64], dest[4096];
    const char *raw = getenv("BS_TEST_RAW");
    snprintf(path, sizeof path, "/proc/self/fd/%d", fd);
    ssize_t n = readlink(path, dest, sizeof dest);
    const char *point = getenv("BS_TEST_IMPORT_STOP");
    if (point && !strcmp(point, "git") && n > 0 && n < (ssize_t)sizeof dest) {
        dest[n] = 0;
        if (strstr(dest, ".git/objects/")) raise(SIGKILL);
    }
    if (raw && n > 0 && n < (ssize_t)sizeof dest && n == (ssize_t)strlen(raw) && !memcmp(dest, raw, n)) {
        if (getenv("BS_TEST_FULL")) { errno = ENOSPC; return -1; }
        ssize_t written = real_write(fd, buf, count);
        raise(SIGSTOP);
        return written;
    }
    return real_write(fd, buf, count);
}

/* Only the server is given these switches. Kill it after a file has moved
 * but before the next database transaction, or fail the first rename. */
static int moves;
static int moving(const char *from, const char *to) {
    const char *point = getenv("BS_TEST_IMPORT_STOP");
    if (!point) return 0;
    if (!strcmp(point, "large") && strstr(from, "/large-files/tmp/new-")) return 1;
    if (!strstr(from, "/tmp/") || !strstr(to, "/repositories/") || !strstr(to, ".git")) return 0;
    if (!strcmp(point, "full")) return -1;
    return ++moves == atoi(point);
}
#define MOVE(name, args, call) \
int name args { \
    int at = moving(from, to); \
    if (at < 0) { errno = ENOSPC; return -1; } \
    int rc = ((__typeof__(&name))dlsym(RTLD_NEXT, #name)) call; \
    if (!rc && at) raise(SIGKILL); \
    return rc; \
}
MOVE(rename, (const char *from, const char *to), (from, to))
MOVE(renameat, (int a, const char *from, int b, const char *to), (a, from, b, to))
