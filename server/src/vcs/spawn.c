/* Starting and ending a child process, for process.blood.
 *
 * In C because arguments are bytes: a file in a repository can have a name that is not UTF-8, and a
 * `str` of Blood cannot hold one. It also closes every other descriptor of the server in the child,
 * so that no child keeps the lock of the data directory or somebody's connection open. Three can be passed
 * on deliberately: see leash.blood, and the claim of a job in bs.worker, and a mirror sign-in. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <pthread.h>
#include <sched.h>
#include <signal.h>
#include <stdatomic.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
#include <sys/mman.h>
#include <sys/statvfs.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

static void close_pair(int pair[2]) {
    if (pair[0] >= 0) close(pair[0]);
    if (pair[1] >= 0) close(pair[1]);
}

/* What a child gets before its program runs. */
struct plan {
    char **argv, **envp;
    int in, out, err, keep, claim, secret;
    /* The most memory of its own and the most seconds of the processor, for it and for each process
     * that it starts. 0 for no limit. */
    uint64_t memory, seconds;
    /* The most bytes of one file that it writes. 0 for no limit. */
    uint64_t file;
    /* For /proc/self/oom_score_adj. */
    char score[16];
    size_t score_len;
    /* Our own helpers that hide their memory adjust themselves first. */
    int scores_itself;
};

/* Lowers a limit, never raises one that somebody else set. */
static int lower(int what, rlim_t soft, rlim_t hard) {
    struct rlimit now;
    if (getrlimit(what, &now) != 0) return errno;
    if (now.rlim_max != RLIM_INFINITY && now.rlim_max < hard) hard = now.rlim_max;
    if (now.rlim_cur != RLIM_INFINITY && now.rlim_cur < soft) soft = now.rlim_cur;
    now.rlim_cur = soft < hard ? soft : hard;
    now.rlim_max = hard;
    if (setrlimit(what, &now) == 0) return 0;
    /* A filter around the server can forbid this. Then Git runs without: see bs_vcs_can_limit. */
    return errno == EPERM || errno == ENOSYS ? 0 : errno;
}

/* Whether the system lets the server limit what its children may use. */
int32_t bs_vcs_can_limit(void) {
    struct rlimit now;
    return getrlimit(RLIMIT_CORE, &now) == 0 && setrlimit(RLIMIT_CORE, &now) == 0;
}

/* Copies a descriptor to a number that the program keeps. */
static int place(int from, int to) {
    if (from != to) return dup2(from, to) < 0 ? errno : 0;
    return fcntl(to, F_SETFD, 0) < 0 ? errno : 0;
}

/* Everything that a child does itself. It still shares the memory of the server, whose thread waits
 * for it, so it only makes calls of the system and changes nothing but its own variables. Returns why
 * the program could not be started. */
static int become(const struct plan *p) {
    struct sigaction plain;
    sigset_t none;
    int failed;
    memset(&plain, 0, sizeof plain);
    plain.sa_handler = SIG_DFL;
    /* The server blocks and ignores some signals. A child starts as from a shell. Two that the C library
     * keeps for itself are refused, and nobody can change them. */
    for (int i = 1; i < NSIG; i++) (void)sigaction(i, &plain, NULL);
    if (setpgid(0, 0) != 0) return errno;
    /* The ends come from above 2, see bs_vcs_spawn, so no copy overwrites another one. */
    if ((failed = place(p->in, 0)) || (failed = place(p->out, 1)) || (failed = place(p->err, 2))) return failed;
    /* Last, because an end that is 3 was copied by now. See leash.blood. */
    if (p->keep >= 0 && (failed = place(p->keep, 3))) return failed;
    /* Its number is 10 or more, so nothing was copied over it. */
    if (p->claim >= 0 && (failed = place(p->claim, 4))) return failed;
    if (p->secret >= 0 && (failed = place(p->secret, 5))) return failed;
    if (chdir("/") != 0) return errno;
    /* When memory runs out, the kernel ends this before the server. Without /proc it is as before. A server that hides
     * from others of its user (see bs_worker_hide) may not do it here, and does it in start. */
    int score = open("/proc/self/oom_score_adj", O_WRONLY | O_CLOEXEC);
    if (score >= 0) {
        ssize_t wrote = write(score, p->score, p->score_len);
        (void)wrote;
        close(score);
    }
    /* The limits come last: they are for the program, and not for what is still done here.
     * What a process writes to itself counts, and not the files that it maps: the packs of a large
     * repository do not. The kernel takes stacks of threads as well, and a whole one at once. */
    if (p->memory && (failed = lower(RLIMIT_DATA, p->memory, p->memory))) return failed;
    /* The first signal can be told apart from others, the second one cannot be ignored. */
    if (p->seconds && (failed = lower(RLIMIT_CPU, p->seconds, p->seconds + 10))) return failed;
    if (p->file && (failed = lower(RLIMIT_FSIZE, p->file, p->file))) return failed;
    (void)lower(RLIMIT_CORE, 0, 0);
    sigemptyset(&none);
    if (sigprocmask(SIG_SETMASK, &none, NULL) != 0) return errno;
    execve(p->argv[0], p->argv, p->envp);
    return errno;
}

static int adjust_score(const char *path, const struct plan *p) {
    char now[16];
    int fd = open(path, O_RDWR | O_CLOEXEC);
    if (fd < 0) return errno;
    int error = 0;
    ssize_t had = read(fd, now, sizeof now);
    if (had != (ssize_t)p->score_len + 1 || memcmp(now, p->score, p->score_len) != 0) {
        ssize_t wrote = pwrite(fd, p->score, p->score_len, 0);
        if (wrote != (ssize_t)p->score_len) error = wrote < 0 ? errno : EIO;
    }
    close(fd);
    return error;
}

int32_t bs_vcs_has_ended(int32_t pid);

/* A child of a hidden server cannot set its score while it shares the server's memory.
 * vfork can wake the parent during execve, before /proc gives the child's files back
 * to its user. Try again on that refusal, for at most 100 ms. */
static void set_score_of(pid_t child, const struct plan *p) {
    char path[48];
    snprintf(path, sizeof path, "/proc/%d/oom_score_adj", (int)child);
    int error = adjust_score(path, p);
    struct timespec began, now;
    if ((error == EACCES || error == EPERM) && clock_gettime(CLOCK_MONOTONIC, &began) == 0) {
        for (unsigned tries = 0; error == EACCES || error == EPERM; ++tries) {
            /* A child that hid itself and exited can keep a root-owned entry until reaped. */
            if (bs_vcs_has_ended(child)) return;
            if (tries == 1) sched_yield();
            if (tries > 1) nanosleep(&(struct timespec){.tv_nsec = 50000}, NULL);
            if (clock_gettime(CLOCK_MONOTONIC, &now) != 0 ||
                (now.tv_sec - began.tv_sec) * 1000000000LL + now.tv_nsec - began.tv_nsec >= 100000000) break;
            error = adjust_score(path, p);
        }
    }
    if (!error || error == ESRCH || error == ENOENT) return;
    static atomic_flag warned = ATOMIC_FLAG_INIT;
    if (!atomic_flag_test_and_set(&warned))
        fprintf(stderr, "blood-source: could not set the memory pressure score of a child (errno %d). The server may be killed first.\n", error);
}

/* Starts the program of a plan. The limits are set in the child, before its first instruction: set from
 * outside afterwards, the program would already run, and what it had started would have none. */
static int start(pid_t *pid, const struct plan *p) {
    sigset_t all, before;
    volatile int failed = 0;
    sigfillset(&all);
    /* No handler of the server may run in the child, which shares its memory. */
    int refused = pthread_sigmask(SIG_BLOCK, &all, &before);
    if (refused) return refused;
    pid_t child = vfork();
    if (child == 0) {
        failed = become(p);
        _exit(127);
    }
    if (child < 0) failed = errno;
    if (child > 0 && !failed && !p->scores_itself) set_score_of(child, p);
    /* The child did that before it went on, and then this is refused. But under a sanitizer vfork is fork, and
     * nobody may signal the group before it is there. */
    if (child > 0) (void)setpgid(child, child);
    pthread_sigmask(SIG_SETMASK, &before, NULL);
    if (child > 0 && failed) {
        int status;
        while (waitpid(child, &status, 0) < 0 && errno == EINTR) {}
    }
    *pid = child;
    return failed;
}

/* How ready a child is to be ended when memory runs out: at least as much as the server itself. */
static void set_score(struct plan *p, int32_t wanted) {
    int own = 0;
    FILE *f = fopen("/proc/self/oom_score_adj", "re");
    if (f) {
        if (fscanf(f, "%d", &own) != 1) own = 0;
        fclose(f);
    }
    int score = wanted > own ? wanted : own;
    if (score > 1000) score = 1000;
    p->score_len = (size_t)snprintf(p->score, sizeof p->score, "%d", score);
}

/* Raise the score before hiding our memory. After that even our parent cannot write it. */
void bs_vcs_raise_score(int32_t wanted) {
    struct plan p = {0};
    set_score(&p, wanted);
    int error = adjust_score("/proc/self/oom_score_adj", &p);
    if (error) fprintf(stderr, "blood-source: could not set my memory pressure score (errno %d).\n", error);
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

/* Makes the lists for execve from `args` arguments and `vars` variables, each ending with NUL. Returns an errno. */
static int split(const uint8_t *words, size_t len, uint64_t args, uint64_t vars, char ***made) {
    if (args == 0 || args > len || vars > len || len == 0 || words[len - 1] != 0) return EINVAL;
    char **list = calloc(args + vars + 2, sizeof *list);
    if (!list) return ENOMEM;
    size_t at = 0;
    for (uint64_t i = 0; i < args + vars && at < len; i++) {
        /* Neither the arguments nor the environment are written to. One empty place ends the arguments. */
        list[i < args ? i : i + 1] = (char *)(uintptr_t)(words + at);
        at += strlen((const char *)words + at) + 1;
        if (i + 1 == args + vars && at == len) {
            *made = list;
            return 0;
        }
    }
    free(list);
    return EINVAL;
}

/* Starts a program in a process group of its own. `words` holds `args` arguments, the first being
 * the path of the program, and then `vars` variables, each ending with NUL. `ends` gets our side of
 * its input, output and errors, none of which blocks, and a descriptor that can be read once it has
 * ended, or -1 where the system has none. `keep` is above 2 and becomes descriptor 3 of the child and
 * of all that it starts, unless it is -1. So does `claim`, which is above 9 and becomes 4. `memory` is in bytes, `seconds` are
 * of the processor and `file` is the most bytes of one file, each for one process and 0 for no limit, and `score` goes to oom_score_adj. Returns its id, or an errno below
 * zero. */
int64_t bs_vcs_spawn(const uint8_t *words, size_t len, uint64_t args, uint64_t vars, int32_t keep, int32_t claim, int32_t secret, uint64_t memory,
                     uint64_t seconds, uint64_t file, int32_t score, int32_t scores_itself, int32_t *ends, size_t count) {
    if (count != 4) return -EINVAL;
    if ((claim >= 0 && claim < 10) || (secret >= 0 && secret < 10)) return -EINVAL;
    char **list = NULL;
    int failed = split(words, len, args, vars, &list);
    if (failed) return -failed;
    int in[2] = {-1, -1}, out[2] = {-1, -1}, err[2] = {-1, -1};
    pid_t pid = -1;
    failed = make_pipe(in);
    if (!failed) failed = make_pipe(out);
    if (!failed) failed = make_pipe(err);
    if (!failed && (fcntl(in[1], F_SETFL, O_NONBLOCK) != 0 || fcntl(out[0], F_SETFL, O_NONBLOCK) != 0
                    || fcntl(err[0], F_SETFL, O_NONBLOCK) != 0)) {
        failed = errno;
    }
    keep_descriptors_here();
    if (!failed) {
        struct plan plan = {.argv = list, .envp = list + args + 1, .in = in[0], .out = out[1], .err = err[1],
                            .keep = keep, .claim = claim, .secret = secret, .memory = memory, .seconds = seconds, .file = file, .scores_itself = scores_itself};
        set_score(&plan, score);
        failed = start(&pid, &plan);
    }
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

/* Starts a program that works beside the server: another process of ours, which writes to the same errors and output,
 * reads nothing, and lives on when the server is killed. `words` are as above. Returns its id, or an errno below
 * zero. */
int64_t bs_vcs_spawn_beside(const uint8_t *words, size_t len, uint64_t args, uint64_t vars, int32_t worker) {
    char **list = NULL;
    int failed = split(words, len, args, vars, &list);
    if (failed) return -failed;
    pid_t pid = -1;
    int nothing = open("/dev/null", O_RDONLY | O_CLOEXEC);
    int in = nothing < 0 ? -1 : fcntl(nothing, F_DUPFD_CLOEXEC, 3);
    if (in < 0) failed = errno;
    keep_descriptors_here();
    if (!failed) {
        struct plan plan = {.argv = list, .envp = list + args + 1, .in = in, .out = 1, .err = 2, .keep = -1, .claim = -1, .secret = -1, .scores_itself = worker};
        /* A server that is under pressure can do without it. */
        set_score(&plan, 200);
        failed = start(&pid, &plan);
    }
    if (in >= 0) close(in);
    if (nothing >= 0) close(nothing);
    free(list);
    return failed ? -failed : pid;
}

int32_t bs_vcs_secret_file(const uint8_t *text, size_t len) {
    int fd = memfd_create("secret", MFD_CLOEXEC);
    if (fd < 0) return -errno;
    /* ssh takes no key that others could read. */
    int failed = fchmod(fd, 0600) != 0 ? errno : 0;
    for (size_t at = 0; !failed && at < len;) {
        ssize_t n = write(fd, text + at, len - at);
        if (n > 0) at += (size_t)n;
        else if (n == 0 || errno != EINTR) failed = n == 0 ? EIO : errno;
    }
    if (!failed) {
        int copy = fcntl(fd, F_DUPFD_CLOEXEC, 10);
        if (copy >= 0) { close(fd); return copy; }
        failed = errno;
    }
    close(fd);
    return -failed;
}

/* How many bytes are free where `path`, which ends with NUL, is. All there could be if the system does not say. */
uint64_t bs_vcs_free(const uint8_t *path, size_t len) {
    struct statvfs st;
    if (len == 0 || path[len - 1] != 0 || statvfs((const char *)path, &st) != 0) return UINT64_MAX;
    return (uint64_t)st.f_bavail * (uint64_t)st.f_frsize;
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

/* Asks a child to end. */
void bs_vcs_ask_to_end(int32_t pid) {
    if (pid > 1) kill(pid, SIGTERM);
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

/* The limit of the control group at `path`, or of one around it, whichever is lowest. Containers and
 * systemd set such limits. */
static uint64_t limit_of_groups(char *path) {
    uint64_t least = UINT64_MAX;
    for (;;) {
        char file[4200];
        uint64_t found;
        if (snprintf(file, sizeof file, "/sys/fs/cgroup%s/memory.max", path) < (int)sizeof file) {
            FILE *f = fopen(file, "re");
            if (f) {
                if (fscanf(f, "%" SCNu64, &found) == 1 && found < least) least = found;
                fclose(f);
            }
        }
        char *last = strrchr(path, '/');
        if (!last) return least;
        *last = 0;
    }
}

/* How much memory there is for the server and all it starts, in bytes. 0 if the system does not say. */
uint64_t bs_vcs_memory(void) {
    long pages = sysconf(_SC_PHYS_PAGES), size = sysconf(_SC_PAGESIZE);
    uint64_t all = pages > 0 && size > 0 ? (uint64_t)pages * (uint64_t)size : 0;
    char line[4096];
    FILE *f = fopen("/proc/self/cgroup", "re");
    if (!f) return all;
    while (fgets(line, sizeof line, f)) {
        if (strncmp(line, "0::/", 4) != 0) continue;
        line[strcspn(line, "\n")] = 0;
        uint64_t limit = limit_of_groups(line + 3);
        if (limit < all || (all == 0 && limit != UINT64_MAX)) all = limit;
        break;
    }
    fclose(f);
    return all;
}

/* Whoever can write to a directory can put a link into it at any moment, and with that lead to any other file. So what
 * comes from there is found from the directory above it, one name after the other, and no link is followed. */

/* The next of the words that end with NUL. NULL after the last one. */
static const char *next_word(const uint8_t *words, size_t len, size_t *at) {
    if (*at >= len || words[len - 1] != 0) return NULL;
    const char *word = (const char *)words + *at;
    *at += strlen(word) + 1;
    return word;
}

/* Opens the directory `below`, which is some names with '/' in between, in `base`. Returns -1 and sets errno. */
static int open_below(const char *base, const char *below) {
    int dir = open(base, O_PATH | O_DIRECTORY | O_CLOEXEC);
    while (dir >= 0 && *below) {
        char name[256];
        size_t n = strcspn(below, "/");
        if (n == 0 || n >= sizeof name) {
            close(dir);
            errno = EINVAL;
            return -1;
        }
        memcpy(name, below, n);
        name[n] = 0;
        below += n + (below[n] == '/');
        int next = strcmp(name, "..") == 0 ? -1 : openat(dir, name, O_PATH | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
        int why = next < 0 && strcmp(name, "..") == 0 ? EINVAL : errno;
        close(dir);
        errno = why;
        dir = next;
    }
    return dir;
}

/* Opens a file in a directory that somebody else can write to, to read it. `words` are a directory, a path below it and
 * the name of the file, each ending with NUL. Returns the descriptor, or an errno below zero: ELOOP if it is no file, or if
 * a link leads there. */
int32_t bs_vcs_open_below(const uint8_t *words, size_t len) {
    size_t at = 0;
    const char *base = next_word(words, len, &at), *below = next_word(words, len, &at), *name = next_word(words, len, &at);
    if (!name || !*name || strchr(name, '/')) return -EINVAL;
    int dir = open_below(base, below);
    if (dir < 0) return errno == ENOTDIR ? -ELOOP : -errno;
    int fd = openat(dir, name, O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC);
    int why = errno;
    close(dir);
    if (fd < 0) return -why;
    struct stat st;
    if (fstat(fd, &st) == 0 && S_ISREG(st.st_mode)) return fd;
    close(fd);
    return -ELOOP;
}
