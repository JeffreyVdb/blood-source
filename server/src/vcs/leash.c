/* Ending what an earlier server left running, for leash.blood. In C because it looks at processes
 * through /proc and signals them without ever hitting another one that got the same number.
 * And shutting in a process that reads what a stranger sent, at the end. */
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <linux/audit.h>
#include <linux/filter.h>
#include <linux/seccomp.h>
#include <signal.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/resource.h>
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

/* The calls of the system that a process needs which has everything open already: to read and write, to get and
 * give back memory, to wait, to use more than one thread that is there, and to end. */
static const int allowed_calls[] = {
    SYS_read, SYS_write, SYS_readv, SYS_writev, SYS_lseek, SYS_close, SYS_fstat, SYS_ppoll,
    SYS_mmap, SYS_munmap, SYS_mremap, SYS_mprotect, SYS_madvise, SYS_brk,
    SYS_futex, SYS_sched_yield, SYS_sched_getaffinity, SYS_nanosleep, SYS_clock_nanosleep, SYS_clock_gettime, SYS_clock_getres,
    SYS_gettimeofday, SYS_getrandom, SYS_rt_sigaction, SYS_rt_sigprocmask, SYS_rt_sigreturn, SYS_sigaltstack, SYS_restart_syscall,
    SYS_getpid, SYS_gettid, SYS_tgkill, SYS_exit, SYS_exit_group,
#ifdef SYS_poll
    SYS_poll,
#endif
};
#define CALLS (sizeof allowed_calls / sizeof *allowed_calls)

#if defined(__x86_64__)
#define OWN_ARCH AUDIT_ARCH_X86_64
#elif defined(__aarch64__)
#define OWN_ARCH AUDIT_ARCH_AARCH64
#endif

/* Every other call fails from now on with EPERM, in all threads. */
static int refuse_other_calls(void) {
#ifdef OWN_ARCH
    /* Four before the list, two for each call, and the refusal. */
    struct sock_filter code[CALLS * 2 + 5];
    unsigned short n = 0;
    code[n++] = (struct sock_filter)BPF_STMT(BPF_LD | BPF_W | BPF_ABS, offsetof(struct seccomp_data, arch));
    code[n++] = (struct sock_filter)BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, OWN_ARCH, 1, 0);
    code[n++] = (struct sock_filter)BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_KILL_THREAD);
    code[n++] = (struct sock_filter)BPF_STMT(BPF_LD | BPF_W | BPF_ABS, offsetof(struct seccomp_data, nr));
    for (size_t i = 0; i < CALLS; i++) {
        code[n++] = (struct sock_filter)BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, (unsigned int)allowed_calls[i], 0, 1);
        code[n++] = (struct sock_filter)BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_ALLOW);
    }
    code[n++] = (struct sock_filter)BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_ERRNO | EPERM);
    struct sock_fprog program = {.len = n, .filter = code};
#ifdef SYS_seccomp
    if (syscall(SYS_seccomp, SECCOMP_SET_MODE_FILTER, SECCOMP_FILTER_FLAG_TSYNC, &program) == 0) return 0;
#endif
    /* A filter around the server can forbid that call and not this one, which is for this thread only. */
    return prctl(PR_SET_SECCOMP, SECCOMP_MODE_FILTER, &program) == 0 ? 0 : 1;
#else
    return 1;
#endif
}

static int set_limit(int what, rlim_t most) {
    struct rlimit now = {.rlim_cur = most, .rlim_max = most};
    return setrlimit(what, &now) != 0;
}

void bs_vcs_raise_score(int32_t wanted);

/* Shuts this process in, for good: it cannot get more rights, leaves no picture of its memory, writes no file, opens
 * and starts nothing, and can make only the calls above. What the system does not have or forbids is left out: the
 * others hold without it. Returns what that was, added up: 1 for rights, 2 for the memory, 4 for the limits, 8 for the calls. */
int32_t bs_vcs_confine(void) {
    bs_vcs_raise_score(1000);
    int32_t missing = 0;
    if (prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) != 0) missing |= 1;
    if (prctl(PR_SET_DUMPABLE, 0, 0, 0, 0) != 0 || set_limit(RLIMIT_CORE, 0)) missing |= 2;
    /* What is open stays open: this is for numbers that would be new. */
    if (set_limit(RLIMIT_FSIZE, 0) || set_limit(RLIMIT_NOFILE, 16) || set_limit(RLIMIT_NPROC, 0)) missing |= 4;
    if (refuse_other_calls() != 0) missing |= 8;
    return missing;
}
