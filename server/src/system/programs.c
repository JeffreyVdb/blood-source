/* Runs a program to its end, with limits on its time and on what it may print. See programs.blood. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <spawn.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

enum { TOO_LONG = 512, TOO_MUCH = 513 };

static int64_t now_ms(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (int64_t)t.tv_sec * 1000 + t.tv_nsec / 1000000;
}

/* install.sh and update give runner setup or removal the lock on descriptor 8. Keep the same open
 * description even if the caller exits, but do not pass it on to services or other children. */
enum { INSTALL_LOCK = 8 };

int32_t bs_system_install_lock(int32_t fd, int32_t inherit) {
    struct stat ours, parent;
    if (fstat(fd, &ours) || !S_ISREG(ours.st_mode) || ours.st_nlink != 1 || ours.st_uid != geteuid() || (ours.st_mode & 0022)) return -EINVAL;
    if (inherit && fd != INSTALL_LOCK && fstat(INSTALL_LOCK, &parent) == 0 &&
            parent.st_dev == ours.st_dev && parent.st_ino == ours.st_ino) {
        if (dup3(INSTALL_LOCK, fd, O_CLOEXEC) < 0) return -errno;
        close(INSTALL_LOCK);
    }
    if (flock(fd, LOCK_EX | LOCK_NB) == 0) return 1;
    return errno == EWOULDBLOCK ? 0 : -errno;
}

static int start(char **list, const int out[2], const int err[2], int lock, pid_t *pid) {
    /* Nothing of whoever called us goes to a program that may run as root. */
    static char *const env[] = {"PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL=C.UTF-8", NULL};
    posix_spawn_file_actions_t actions;
    posix_spawnattr_t how;
    sigset_t none, usual;
    int failed = posix_spawn_file_actions_init(&actions);
    if (failed) return failed;
    failed = posix_spawnattr_init(&how);
    if (failed) {
        posix_spawn_file_actions_destroy(&actions);
        return failed;
    }
    sigemptyset(&none);
    sigemptyset(&usual);
    sigaddset(&usual, SIGPIPE);
    sigaddset(&usual, SIGINT);
    sigaddset(&usual, SIGTERM);
    if (!failed) failed = posix_spawn_file_actions_addopen(&actions, 0, "/dev/null", O_RDONLY, 0);
    if (!failed) failed = posix_spawn_file_actions_adddup2(&actions, out[1], 1);
    if (!failed) failed = posix_spawn_file_actions_adddup2(&actions, err[1], 2);
    if (!failed && lock >= 0) failed = posix_spawn_file_actions_adddup2(&actions, lock, INSTALL_LOCK);
    if (!failed) failed = posix_spawn_file_actions_addchdir_np(&actions, "/");
    if (!failed) failed = posix_spawnattr_setsigmask(&how, &none);
    if (!failed) failed = posix_spawnattr_setsigdefault(&how, &usual);
    /* A group of its own, so that what the program started ends with it. */
    if (!failed) failed = posix_spawnattr_setpgroup(&how, 0);
    if (!failed) failed = posix_spawnattr_setflags(&how, POSIX_SPAWN_SETPGROUP | POSIX_SPAWN_SETSIGMASK | POSIX_SPAWN_SETSIGDEF);
    if (!failed) failed = posix_spawnp(pid, list[0], &actions, &how, list, env);
    posix_spawnattr_destroy(&how);
    posix_spawn_file_actions_destroy(&actions);
    return failed;
}

/* `words` holds `args` words that end with NUL, the first being the program, looked for in the usual directories.
 * Fills `out` and `errors`, and `lens` with how much there is. More errors than fit are dropped; more output ends
 * the program. Answers its code, 256 and the signal, 512 if it took too long, 513 if it printed too much, or an
 * errno below zero if it could not be started. */
int32_t bs_system_run(const uint8_t *words, size_t len, uint64_t args, uint32_t limit_ms, int32_t lock, uint8_t *out, size_t out_room, uint8_t *errors, size_t errors_room, uint64_t *lens, size_t count) {
    int pipes[2][2] = {{-1, -1}, {-1, -1}};
    if (count != 2 || !len || words[len - 1] || !args || args > len) return -EINVAL;
    lens[0] = lens[1] = 0;
    char **list = calloc(args + 1, sizeof *list);
    if (!list) return -ENOMEM;
    size_t at = 0;
    for (uint64_t i = 0; i < args; i++) {
        if (at >= len) {
            free(list);
            return -EINVAL;
        }
        list[i] = (char *)(uintptr_t)(words + at);
        at += strlen(list[i]) + 1;
    }
    pid_t pid = -1;
    int failed = pipe2(pipes[0], O_CLOEXEC) || pipe2(pipes[1], O_CLOEXEC) ? errno : start(list, pipes[0], pipes[1], lock, &pid);
    free(list);
    for (int i = 0; i < 2; i++) {
        if (pipes[i][1] >= 0) close(pipes[i][1]);
        if (pipes[i][0] >= 0) (void)fcntl(pipes[i][0], F_SETFL, O_NONBLOCK);
    }
    int32_t verdict = -1;
    if (!failed) {
        const int64_t until = now_ms() + limit_ms;
        int status = 0, over = 0;
        while (verdict < 0) {
            struct pollfd both[2] = {{pipes[0][0], POLLIN, 0}, {pipes[1][0], POLLIN, 0}};
            /* A program that left something behind in the background, which holds the pipes, is over all the same. */
            if (!over && waitpid(pid, &status, WNOHANG) == pid) over = 1;
            int64_t left = until - now_ms();
            int more = 0;
            if (left > 0) (void)poll(both, 2, over ? 0 : left < 50 ? (int)left : 50);
            for (int i = 0; i < 2; i++) {
                uint8_t piece[16384];
                if (pipes[i][0] < 0) continue;
                ssize_t n = read(pipes[i][0], piece, sizeof piece);
                if (n == 0) {
                    close(pipes[i][0]);
                    pipes[i][0] = -1;
                } else if (n > 0) {
                    size_t room = (i ? errors_room : out_room) - lens[i];
                    size_t take = (size_t)n < room ? (size_t)n : room;
                    memcpy((i ? errors : out) + lens[i], piece, take);
                    lens[i] += take;
                    if (!i && take < (size_t)n) verdict = TOO_MUCH;
                    more = 1;
                }
            }
            if (verdict < 0 && over && !more) verdict = WIFEXITED(status) ? WEXITSTATUS(status) : 256 + WTERMSIG(status);
            if (verdict < 0 && left <= 0) verdict = TOO_LONG;
        }
        if (verdict == TOO_LONG || verdict == TOO_MUCH) (void)kill(-pid, SIGKILL);
        while (!over && waitpid(pid, &status, 0) < 0 && errno == EINTR) {}
    }
    for (int i = 0; i < 2; i++)
        if (pipes[i][0] >= 0) close(pipes[i][0]);
    return failed ? -failed : verdict;
}

/* Copies this binary's build target name ("linux-x64" or "linux-arm64") into `out`, returning how many bytes fit. */
uint64_t bs_system_target(uint8_t *out, size_t room) {
#if defined(__x86_64__)
    static const char name[] = "linux-x64";
#elif defined(__aarch64__)
    static const char name[] = "linux-arm64";
#else
#error "an architecture that we do not build for"
#endif
    size_t len = sizeof name - 1;
    size_t take = len < room ? len : room;
    if (take > 0) memcpy(out, name, take);
    return take;
}

/* Stats a regular file at `path` (length in 1..4095, no embedded NUL). Writes [dev, ino, size] into `out[0..3]`.
 * Returns 0 on success, or a negative errno (-EINVAL if the path is invalid or not a regular file). */
int32_t bs_system_file_identity(const uint8_t *path, size_t len, uint64_t *out, size_t count) {
    if (count != 3 || !len || len >= 4096) return -EINVAL;
    if (memchr(path, 0, len) != NULL) return -EINVAL;
    char buf[4096];
    memcpy(buf, path, len);
    buf[len] = '\0';
    struct stat st;
    if (stat(buf, &st) != 0) return -errno;
    if (!S_ISREG(st.st_mode)) return -EINVAL;
    out[0] = (uint64_t)st.st_dev;
    out[1] = (uint64_t)st.st_ino;
    out[2] = (uint64_t)st.st_size;
    return 0;
}
