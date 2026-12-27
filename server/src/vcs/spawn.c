/* Starting and ending a child process, for process.blood.
 *
 * In C because arguments are bytes: a file in a repository can have a name that is not UTF-8, and a
 * `str` of Blood cannot hold one. It also closes every other descriptor of the server in the child,
 * so that no child keeps the lock of the data directory or somebody's connection open. One is passed
 * on deliberately: see leash.blood. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <spawn.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <unistd.h>

static void close_pair(int pair[2]) {
    if (pair[0] >= 0) close(pair[0]);
    if (pair[1] >= 0) close(pair[1]);
}

static int start(pid_t *pid, char **argv, char **envp, int in, int out, int err, int keep) {
    posix_spawn_file_actions_t actions;
    posix_spawnattr_t attributes;
    sigset_t none, all;
    int failed = posix_spawn_file_actions_init(&actions);
    if (failed) return failed;
    failed = posix_spawnattr_init(&attributes);
    if (failed) {
        posix_spawn_file_actions_destroy(&actions);
        return failed;
    }
    /* The ends come from above 2, see bs_vcs_spawn, so no dup2 overwrites another one. */
    failed = posix_spawn_file_actions_adddup2(&actions, in, 0);
    if (!failed) failed = posix_spawn_file_actions_adddup2(&actions, out, 1);
    if (!failed) failed = posix_spawn_file_actions_adddup2(&actions, err, 2);
    /* Last, because an end that is 3 was copied by now. See leash.blood. */
    if (!failed && keep >= 0) failed = posix_spawn_file_actions_adddup2(&actions, keep, 3);
    if (!failed) failed = posix_spawn_file_actions_addchdir_np(&actions, "/");
    /* The server blocks and ignores some signals. A child starts as from a shell. */
    sigemptyset(&none);
    sigfillset(&all);
    if (!failed) failed = posix_spawnattr_setsigmask(&attributes, &none);
    if (!failed) failed = posix_spawnattr_setsigdefault(&attributes, &all);
    if (!failed) failed = posix_spawnattr_setpgroup(&attributes, 0);
    if (!failed) {
        failed = posix_spawnattr_setflags(
            &attributes, POSIX_SPAWN_SETPGROUP | POSIX_SPAWN_SETSIGMASK | POSIX_SPAWN_SETSIGDEF);
    }
    if (!failed) failed = posix_spawn(pid, argv[0], &actions, &attributes, argv, envp);
    posix_spawnattr_destroy(&attributes);
    posix_spawn_file_actions_destroy(&actions);
    return failed;
}

/* Makes every descriptor of the server one that a new program does not get. All are opened that way
 * already; this is for one that somebody forgot. Where the system cannot do it, before Linux 5.11,
 * nothing else is lost. glibc 2.34 can do it in the child, but we build against an older one. */
static void keep_descriptors_here(void) {
    const long close_range_call = 436; /* the same on every architecture */
    const unsigned int only_mark = 4;  /* CLOSE_RANGE_CLOEXEC */
    (void)syscall(close_range_call, 3U, ~0U, only_mark);
}

/* A pipe whose ends are both above 2 and closed in every other child. */
static int make_pipe(int pair[2]) {
    if (pipe2(pair, O_CLOEXEC) != 0) {
        pair[0] = pair[1] = -1;
        return errno;
    }
    for (int i = 0; i < 2; i++) {
        if (pair[i] > 2) continue;
        int higher = fcntl(pair[i], F_DUPFD_CLOEXEC, 3);
        if (higher < 0) return errno;
        close(pair[i]);
        pair[i] = higher;
    }
    return 0;
}

/* Starts a program in a process group of its own. `words` holds `args` arguments, the first being
 * the path of the program, and then `vars` variables, each ending with NUL. `ends` gets our side of
 * its input, output and errors, none of which blocks, and a descriptor that can be read once it has
 * ended, or -1 where the system has none. `keep` is above 2 and becomes descriptor 3 of the child and
 * of all that it starts, unless it is -1. Returns its id, or an errno below zero. */
int64_t bs_vcs_spawn(const uint8_t *words, size_t len, uint64_t args, uint64_t vars, int32_t keep, int32_t *ends, size_t count) {
    if (count != 4 || args == 0 || args > len || vars > len || len == 0 || words[len - 1] != 0) return -EINVAL;
    char **list = calloc(args + vars + 2, sizeof *list);
    if (!list) return -ENOMEM;
    size_t at = 0;
    for (uint64_t i = 0; i < args + vars; i++) {
        if (at >= len) {
            free(list);
            return -EINVAL;
        }
        /* Neither the arguments nor the environment are written to. One empty place ends the arguments. */
        list[i < args ? i : i + 1] = (char *)(uintptr_t)(words + at);
        at += strlen((const char *)words + at) + 1;
    }
    int in[2] = {-1, -1}, out[2] = {-1, -1}, err[2] = {-1, -1};
    pid_t pid = -1;
    int failed = at == len ? 0 : EINVAL;
    if (!failed) failed = make_pipe(in);
    if (!failed) failed = make_pipe(out);
    if (!failed) failed = make_pipe(err);
    if (!failed && (fcntl(in[1], F_SETFL, O_NONBLOCK) != 0 || fcntl(out[0], F_SETFL, O_NONBLOCK) != 0
                    || fcntl(err[0], F_SETFL, O_NONBLOCK) != 0)) {
        failed = errno;
    }
    keep_descriptors_here();
    if (!failed) failed = start(&pid, list, list + args + 1, in[0], out[1], err[1], keep);
    free(list);
    if (failed) {
        close_pair(in);
        close_pair(out);
        close_pair(err);
        return -failed;
    }
    close(in[0]);
    close(out[1]);
    close(err[1]);
    ends[0] = in[1];
    ends[1] = out[0];
    ends[2] = err[0];
    /* Closed in other children, as pidfd_open says. */
    ends[3] = (int32_t)syscall(SYS_pidfd_open, pid, 0);
    return pid;
}

/* The numbers of linux/ioprio.h, which not every system has. */
#define IO_GROUP 2
#define IO_CLASS(class, level) (((class) << 13) | (level))
#define IO_BEST_EFFORT 2
#define IO_IDLE 3

/* Puts the process group of a child behind everybody else: it gets the processor and the disk when
 * nobody wants them. What it starts from now on inherits that. A system may refuse either, for example
 * in a container; then the child runs as it is, which is only less polite. Returns 0, or 1 for the
 * processor and 2 for the disk that was refused, added up. */
int32_t bs_vcs_step_back(int32_t pid) {
    int32_t refused = 0;
    if (pid <= 1) return 3;
    if (setpriority(PRIO_PGRP, (id_t)pid, 19) != 0) refused |= 1;
    if (syscall(SYS_ioprio_set, IO_GROUP, pid, IO_CLASS(IO_IDLE, 0)) != 0
        && syscall(SYS_ioprio_set, IO_GROUP, pid, IO_CLASS(IO_BEST_EFFORT, 7)) != 0) {
        refused |= 2;
    }
    return refused;
}

/* Whether the child has ended. It stays a zombie, so its id cannot become somebody else's. */
int32_t bs_vcs_has_ended(int32_t pid) {
    siginfo_t info;
    int done;
    memset(&info, 0, sizeof info);
    do {
        done = waitid(P_PID, (id_t)pid, &info, WEXITED | WNOHANG | WNOWAIT);
    } while (done != 0 && errno == EINTR);
    return done != 0 || info.si_pid == pid;
}

/* Kills what is left of the child's process group and takes its status: the exit code, or 256 and
 * the number of the signal that ended it. */
int32_t bs_vcs_end(int32_t pid) {
    int status = 0;
    pid_t done;
    /* 0 would be our own group, and -1 everybody. */
    if (pid <= 1) return 256;
    kill(-pid, SIGKILL);
    do {
        done = waitpid(pid, &status, 0);
    } while (done < 0 && errno == EINTR);
    if (done != pid) return 256;
    return WIFEXITED(status) ? WEXITSTATUS(status) : 256 + WTERMSIG(status);
}
