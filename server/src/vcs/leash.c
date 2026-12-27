/* Ending what an earlier server left running, for leash.blood. In C because it looks at processes
 * through /proc and signals them without ever hitting another one that got the same number. */
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>

/* A descriptor that is a copy of `fd` with a number that no pipe of a new child has. */
int32_t bs_vcs_keep(int32_t fd) {
    int copy = fcntl(fd, F_DUPFD_CLOEXEC, 10);
    return copy < 0 ? -errno : copy;
}

/* Whether the descriptor `name` of a process holds a lock. Others may have the file open to look at it. */
static int holds_lock(int process, const char *name) {
    char path[64], text[1024];
    int n = snprintf(path, sizeof path, "fdinfo/%s", name);
    if (n < 0 || (size_t)n >= sizeof path) return 0;
    int fd = openat(process, path, O_RDONLY | O_CLOEXEC);
    if (fd < 0) return 0;
    size_t had = 0;
    ssize_t got;
    while (had < sizeof text - 1 && (got = read(fd, text + had, sizeof text - 1 - had)) > 0) had += (size_t)got;
    close(fd);
    text[had] = 0;
    return strstr(text, "\nlock:") != NULL;
}

/* 1 if the process has the file open with a lock, 0 if not or if it is gone, -1 if we may not look. */
static int has_file(const char *pid, const struct stat *file) {
    char path[64];
    int n = snprintf(path, sizeof path, "/proc/%s", pid), found = 0;
    if (n < 0 || (size_t)n >= sizeof path) return 0;
    int process = open(path, O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    if (process < 0) return 0;
    int list = openat(process, "fd", O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    DIR *all = list < 0 ? NULL : fdopendir(list);
    if (!all) {
        found = errno == EACCES || errno == EPERM ? -1 : 0;
        if (list >= 0) close(list);
        close(process);
        return found;
    }
    for (struct dirent *e; !found && (e = readdir(all));) {
        struct stat st;
        if (e->d_name[0] == '.' || fstatat(dirfd(all), e->d_name, &st, 0) != 0) continue;
        if (st.st_dev == file->st_dev && st.st_ino == file->st_ino) found = holds_lock(process, e->d_name);
    }
    closedir(all);
    close(process);
    return found;
}

/* Kills every other process that holds a lock on the file `fd`. Returns how many it found, or an
 * errno below zero. It does not wait for their end, and one can start another meanwhile: so ask again
 * until the lock is free. */
int32_t bs_vcs_end_holders(int32_t fd) {
    struct stat file;
    int count = 0;
    if (fstat(fd, &file) != 0) return -errno;
    DIR *all = opendir("/proc");
    if (!all) return -errno;
    for (struct dirent *e; (e = readdir(all));) {
        char *end;
        long pid = strtol(e->d_name, &end, 10);
        if (*end || pid <= 0 || pid == getpid() || has_file(e->d_name, &file) != 1) continue;
        /* From here on the number means the same process, so look once more whether it is the one. */
        int process = (int)syscall(SYS_pidfd_open, (pid_t)pid, 0);
        if (process < 0) continue;
        if (has_file(e->d_name, &file) == 1) {
            count++;
            if (syscall(SYS_pidfd_send_signal, process, SIGKILL, NULL, 0) != 0 && errno == EPERM) {
                close(process);
                closedir(all);
                return -EPERM;
            }
        }
        close(process);
    }
    closedir(all);
    return count;
}

/* Whether Git would run this file as a hook. It asks the same way, and leaves out one that it may not
 * run, such as on a file system mounted with noexec. `path` ends with NUL. */
int32_t bs_vcs_can_run(const uint8_t *path, size_t len) {
    struct stat st;
    if (len == 0 || path[len - 1] != 0) return 0;
    return stat((const char *)path, &st) == 0 && S_ISREG(st.st_mode) && access((const char *)path, X_OK) == 0;
}
