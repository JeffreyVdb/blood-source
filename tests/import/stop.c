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
    if (raw && n > 0 && n < (ssize_t)sizeof dest && n == (ssize_t)strlen(raw) && !memcmp(dest, raw, n)) {
        if (getenv("BS_TEST_FULL")) { errno = ENOSPC; return -1; }
        ssize_t written = real_write(fd, buf, count);
        raise(SIGSTOP);
        return written;
    }
    return real_write(fd, buf, count);
}
