/* Calls of the system for the runner that Blood does not offer: starting programs, opening files in directories
 * that a job can write to, and the helper for containers. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/openat2.h>
#include <signal.h>
#include <spawn.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <sys/statvfs.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <unistd.h>

#if !__has_include("helper.inc")
#error "server/generated/helper.inc is missing. Run scripts/pack-helper."
#endif
#include "helper.inc"

/* Copies bytes of the helper from `at` on, and answers how many. 0 at the end. */
uint64_t bs_runner_helper(uint64_t at, uint8_t *out, size_t room) {
    if (at >= sizeof helper_bytes) return 0;
    size_t n = sizeof helper_bytes - at < room ? sizeof helper_bytes - at : room;
    memcpy(out, helper_bytes + at, n);
    return n;
}

/* A pipe that no other child gets. The end for us (`ours`: 0 for reading, 1 for writing) does not block. */
int32_t bs_runner_pipe(int32_t ours, int32_t *ends, size_t count) {
    int pair[2];
    if (count != 2 || (ours != 0 && ours != 1)) return -EINVAL;
    if (pipe2(pair, O_CLOEXEC) != 0) return -errno;
    if (fcntl(pair[ours], F_SETFL, O_NONBLOCK) != 0) {
        int failed = errno;
        close(pair[0]);
        close(pair[1]);
        return -failed;
    }
    ends[0] = pair[0];
    ends[1] = pair[1];
    return 0;
}

/* Starts a program in a session of its own, so that no signal for the runner reaches it. `words` holds `args`
 * arguments, the first being the path of the program, and `vars` variables, each ending with NUL. -1 for an end
 * means /dev/null. It gets no other descriptor. Answers its number, or an errno below zero.
 *
 * "runner setup" gives the service the variable BLOOD_SOURCE_JOB_GROUP: the control group for jobs, in which the service
 * itself is not. Then a shell goes there first and becomes the program, so no child is outside of it for a moment. What
 * those start stays there: they do not get the variable. */
int64_t bs_runner_spawn(const uint8_t *words, size_t len, uint64_t args, uint64_t vars, int32_t in, int32_t out, int32_t err) {
    if (!args || args > len || vars > len || !len || words[len - 1]) return -EINVAL;
    static char into[] = "echo 0 > \"$0/cgroup.procs\" && exec \"$@\"", shell[] = "/bin/sh", flag[] = "-c";
    char itself[32], *group = getenv("BLOOD_SOURCE_JOB_GROUP");
    const size_t extra = group && *group ? 4 : 0;
    char **list = calloc(extra + args + vars + 2, sizeof *list);
    if (!list) return -ENOMEM;
    if (extra) list[0] = shell, list[1] = flag, list[2] = into, list[3] = group;
    char **own = list + extra;
    size_t at = 0;
    for (uint64_t i = 0; i < args + vars; i++) {
        if (at >= len) {
            free(list);
            return -EINVAL;
        }
        own[i < args ? i : i + 1] = (char *)(uintptr_t)(words + at);
        at += strlen((const char *)words + at) + 1;
    }
    if (extra && !strcmp(own[0], "/proc/self/exe")) {
        /* For the shell, that would be the shell. */
        snprintf(itself, sizeof itself, "/proc/%d/exe", (int)getpid());
        own[0] = itself;
    }
    /* Everything is opened that way already. This is for a descriptor that somebody forgot, and for the lock of a
     * job above all: a child that held it would make the job look alive. */
    (void)syscall(436 /* close_range */, 3U, ~0U, 4U /* CLOSE_RANGE_CLOEXEC */);
    posix_spawn_file_actions_t actions;
    posix_spawnattr_t how;
    sigset_t none, all;
    pid_t pid = -1;
    int failed = posix_spawn_file_actions_init(&actions);
    if (failed) {
        free(list);
        return -failed;
    }
    failed = posix_spawnattr_init(&how);
    if (failed) {
        posix_spawn_file_actions_destroy(&actions);
        free(list);
        return -failed;
    }
    const int ends[3] = {in, out, err};
    for (int i = 0; i < 3 && !failed; i++) {
        if (ends[i] >= 0) failed = posix_spawn_file_actions_adddup2(&actions, ends[i], i);
        else failed = posix_spawn_file_actions_addopen(&actions, i, "/dev/null", i ? O_WRONLY : O_RDONLY, 0);
    }
    if (!failed) failed = posix_spawn_file_actions_addchdir_np(&actions, "/");
    sigemptyset(&none);
    sigfillset(&all);
    sigdelset(&all, SIGKILL);
    sigdelset(&all, SIGSTOP);
    if (!failed) failed = posix_spawnattr_setsigmask(&how, &none);
    if (!failed) failed = posix_spawnattr_setsigdefault(&how, &all);
    if (!failed) failed = posix_spawnattr_setflags(&how, POSIX_SPAWN_SETSID | POSIX_SPAWN_SETSIGMASK | POSIX_SPAWN_SETSIGDEF);
    if (!failed) failed = posix_spawn(&pid, list[0], &actions, &how, list, own + args + 1);
    posix_spawnattr_destroy(&how);
    posix_spawn_file_actions_destroy(&actions);
    free(list);
    return failed ? -failed : pid;
}

/* A descriptor that can be read once the child has ended. */
int32_t bs_runner_watch(int32_t pid) {
    int fd = (int)syscall(434 /* pidfd_open */, pid, 0);
    return fd < 0 ? -errno : fd;
}

/* Signals the session of a child that has not been reaped. */
int32_t bs_runner_signal(int32_t pid, int32_t signal) { return pid > 1 && kill(-pid, signal) == 0 ? 0 : -1; }

/* Makes a file at least this long. What is not written yet takes no room. */
int32_t bs_runner_grow(int32_t fd, uint64_t size) {
    struct stat s;
    if (fstat(fd, &s) != 0) return -1;
    return (uint64_t)s.st_size >= size || ftruncate(fd, (off_t)size) == 0 ? 0 : -1;
}

/* For one that this process did not start. */
int32_t bs_runner_signal_one(int32_t pid, int32_t signal) { return pid > 1 && kill(pid, signal) == 0 ? 0 : -1; }

/* The status of a child that has ended: its code, or 256 and the signal. -1 while it runs, unless it is to
 * `wait` for it. */
int32_t bs_runner_reap(int32_t pid, int32_t wait) {
    int status = 0;
    pid_t done;
    if (pid <= 1) return 256;
    do done = waitpid(pid, &status, wait ? 0 : WNOHANG);
    while (done < 0 && errno == EINTR);
    if (done == 0) return -1;
    if (done != pid) return 256;
    return WIFEXITED(status) ? WEXITSTATUS(status) : 256 + WTERMSIG(status);
}

/* Opens `path` below the directory `root`. The kernel refuses every way out of it, also one that a job makes at
 * this moment. `how`: 0 reads a file, 1 creates one that must not be there, 2 opens a directory. With `links` 0 no
 * symbolic link is followed at all. Only ordinary files and directories are answered: a named pipe would stop the
 * runner, and a device could do anything. Both texts end with NUL. Answers a descriptor, or an errno below zero. */
int32_t bs_runner_open(const uint8_t *root, size_t root_len, const uint8_t *path, size_t path_len, int32_t how, int32_t links, uint32_t mode) {
    if (!root_len || root[root_len - 1] || !path_len || path[path_len - 1]) return -EINVAL;
    int base = open((const char *)root, O_PATH | O_DIRECTORY | O_CLOEXEC);
    if (base < 0) return -errno;
    struct open_how wanted;
    memset(&wanted, 0, sizeof wanted);
    wanted.flags = O_CLOEXEC | O_NOCTTY | O_NONBLOCK;
    if (how == 1) {
        wanted.flags |= O_WRONLY | O_CREAT | O_EXCL;
        wanted.mode = mode & 0777;
    } else if (how == 2) {
        wanted.flags |= O_RDONLY | O_DIRECTORY;
    }
    wanted.resolve = RESOLVE_BENEATH | RESOLVE_NO_MAGICLINKS | (links ? 0 : RESOLVE_NO_SYMLINKS);
    int fd = -1, tries = 0;
    /* EAGAIN: something moved meanwhile, and the kernel could not be sure. */
    do fd = (int)syscall(437 /* openat2 */, base, path, &wanted, sizeof wanted);
    while (fd < 0 && errno == EAGAIN && ++tries < 100);
    int failed = fd < 0 ? errno : 0;
    close(base);
    if (failed) return -failed;
    struct stat st;
    if (fstat(fd, &st) != 0 || !(how == 2 ? S_ISDIR(st.st_mode) : S_ISREG(st.st_mode))) {
        close(fd);
        return -EINVAL;
    }
    /* What the umask took away. */
    if (how == 1 && fchmod(fd, mode & 0777) != 0) {
        failed = errno;
        close(fd);
        return -failed;
    }
    return fd;
}

/* Takes the lock of an open file without waiting. 1 if it is ours now, 0 if somebody has it. */
int32_t bs_runner_lock(int32_t fd, int32_t shared) {
    int done;
    do done = flock(fd, (shared ? LOCK_SH : LOCK_EX) | LOCK_NB);
    while (done != 0 && errno == EINTR);
    return done == 0 ? 1 : errno == EWOULDBLOCK ? 0 : -errno;
}

/* Whether the open file is the one at `path`: 1 or 0. `path` ends with a 0. */
int32_t bs_runner_is_at(int32_t fd, const uint8_t *path, size_t size) {
    struct stat ours, there;
    if (size == 0 || path[size - 1] != 0) return -EINVAL;
    if (fstat(fd, &ours) != 0) return -errno;
    if (lstat((const char *)path, &there) != 0) return errno == ENOENT || errno == ENOTDIR ? 0 : -errno;
    return ours.st_dev == there.st_dev && ours.st_ino == there.st_ino;
}

int64_t bs_runner_read(int32_t fd, uint8_t *into, size_t room) {
    ssize_t n = read(fd, into, room);
    return n < 0 ? -errno : n;
}

/* The runner ignores SIGPIPE nowhere, so a pipe whose reader is gone must not end it. */
int64_t bs_runner_write(int32_t fd, const uint8_t *text, size_t len) {
    sigset_t pipe, old, waiting;
    sigemptyset(&pipe);
    sigaddset(&pipe, SIGPIPE);
    if (pthread_sigmask(SIG_BLOCK, &pipe, &old)) return -EINVAL;
    ssize_t n = write(fd, text, len);
    int failed = errno;
    if (n < 0 && failed == EPIPE && !sigismember(&old, SIGPIPE)) {
        const struct timespec now = {0, 0};
        if (!sigpending(&waiting) && sigismember(&waiting, SIGPIPE)) (void)sigtimedwait(&pipe, NULL, &now);
    }
    (void)pthread_sigmask(SIG_SETMASK, &old, NULL);
    return n < 0 ? -failed : n;
}

int32_t bs_runner_close(int32_t fd) { return close(fd) ? -errno : 0; }

int64_t bs_runner_write_at(int32_t fd, const uint8_t *text, size_t len, uint64_t at) {
    if (at > INT64_MAX - len) return -EINVAL;
    ssize_t n;
    do n = pwrite(fd, text, len, (off_t)at);
    while (n < 0 && errno == EINTR);
    return n < 0 ? -errno : n;
}

/* The bytes that this user can still write on the file system of `path`, which ends with a 0. Without an answer: all. */
uint64_t bs_runner_free(const uint8_t *path, size_t size) {
    struct statvfs s;
    if (size == 0 || path[size - 1] != 0 || statvfs((const char *)path, &s) != 0) return UINT64_MAX;
    return s.f_frsize != 0 && s.f_bavail > UINT64_MAX / s.f_frsize ? UINT64_MAX : (uint64_t)s.f_bavail * s.f_frsize;
}

/* Count online logical CPUs and usable workspace space, excluding blocks reserved for root. */
uint64_t bs_runner_cpus(void) {
    long n = sysconf(_SC_NPROCESSORS_ONLN);
    return n > 0 ? (uint64_t)n : 0;
}

int32_t bs_runner_disk(const uint8_t *path, size_t size, uint64_t *out, size_t count) {
    struct statvfs s;
    if (count != 2 || !size || path[size - 1] || statvfs((const char *)path, &s) != 0 ||
        !s.f_frsize || s.f_blocks > UINT64_MAX / s.f_frsize || s.f_bfree > s.f_blocks || s.f_bavail > s.f_bfree) return -1;
    out[0] = (s.f_blocks - s.f_bfree + s.f_bavail) * s.f_frsize;
    out[1] = (s.f_blocks - s.f_bfree) * s.f_frsize;
    return 0;
}

/* The bytes that the file at `path`, which ends with a 0, takes on its disk. A hole in it takes none. Without an answer: none. */
uint64_t bs_runner_allocated(const uint8_t *path, size_t size) {
    struct stat s;
    if (size == 0 || path[size - 1] != 0 || lstat((const char *)path, &s) != 0 || s.st_blocks < 0) return 0;
    return (uint64_t)s.st_blocks * 512;
}
