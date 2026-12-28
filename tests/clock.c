// Change wall time only for the test server. Leave monotonic deadlines alone.
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdlib.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>

int clock_gettime(clockid_t id, struct timespec *now) {
    int result = syscall(SYS_clock_gettime, id, now);
    if (result || id != CLOCK_REALTIME) return result;
    const char *path = getenv("BS_TEST_CLOCK");
    if (!path) return 0;
    int saved = errno;
    int fd = open(path, O_RDONLY | O_CLOEXEC);
    if (fd >= 0) {
        char text[64] = {0};
        ssize_t n = read(fd, text, sizeof text - 1);
        close(fd);
        if (n > 0) {
            int fixed = text[0] == '=';
            long long ms = strtoll(text + fixed, NULL, 10);
            long long ns = fixed ? 0 : now->tv_sec * 1000000000LL + now->tv_nsec;
            ns += ms * 1000000LL;
            now->tv_sec = ns / 1000000000LL;
            now->tv_nsec = ns % 1000000000LL;
        }
    }
    errno = saved;
    return 0;
}
