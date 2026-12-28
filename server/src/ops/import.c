/* File operations for import plan. The old tree is never opened by SQLite or Git.
 * Linux openat2 keeps every component below the supplied root, even during renames.
 * O_NOATIME is mandatory. Run as the owner or with CAP_FOWNER. */
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <linux/openat2.h>
#include <stdint.h>
#include <stdio.h>
#include <signal.h>
#include <string.h>
#include <sys/file.h>
#include <sys/resource.h>
#include <sys/stat.h>
#include <unistd.h>

#define READ_ONLY (O_RDONLY | O_CLOEXEC | O_NOATIME | O_NOCTTY | O_NONBLOCK | O_NOFOLLOW)
#define GIB (INT64_C(1) << 30)

static int beneath(int root, const char *path, int flags) {
    struct open_how how = { .flags = flags, .resolve = RESOLVE_NO_SYMLINKS };
    if (root != AT_FDCWD) how.resolve |= RESOLVE_BENEATH | RESOLVE_NO_XDEV;
    return syscall(437 /* openat2 on both supported architectures */, root, path, &how, sizeof how);
}

static int name_of(char out[PATH_MAX], const uint8_t *in, size_t n) {
    if (!n || n >= PATH_MAX || memchr(in, 0, n)) return -1;
    memcpy(out, in, n);
    out[n] = 0;
    return 0;
}

int bs_system_import_root(const uint8_t *name, size_t len) {
    char path[PATH_MAX];
    if (name_of(path, name, len)) return -1;
    int fd = beneath(AT_FDCWD, path, O_PATH | O_DIRECTORY | O_CLOEXEC);
    if (fd < 0) return errno == ENOENT ? -2 : -1;
    return fd;
}

void bs_system_import_close(int fd) { if (fd >= 0) close(fd); }

static int regular(int root, const char *name, struct stat *st) {
    int probe = beneath(root, name, O_PATH | O_CLOEXEC);
    if (probe < 0) return errno == ENOENT ? -2 : -1;
    int safe = !fstat(probe, st) && S_ISREG(st->st_mode) && st->st_nlink == 1;
    /* Reopen this exact inode, even if the original name has been replaced. */
    char held[64];
    snprintf(held, sizeof held, "/proc/self/fd/%d", probe);
    int fd = safe ? open(held, READ_ONLY & ~O_NOFOLLOW) : -1;
    close(probe);
    if (fd < 0) return -1;
    if (!fstat(fd, st) && S_ISREG(st->st_mode) && st->st_nlink == 1) return fd;
    close(fd);
    return -1;
}

/* -2 absent, -1 unsafe or unreadable. With no buffer, just check the size. */
int64_t bs_system_import_read(int root, const uint8_t *name, size_t len, uint8_t *buf, size_t cap) {
    char path[PATH_MAX];
    struct stat st;
    if (name_of(path, name, len)) return -1;
    int fd = regular(root < 0 ? AT_FDCWD : root, path, &st);
    if (fd < 0) return fd;
    int64_t n = st.st_size;
    if (cap && (n > (int64_t)cap || read(fd, buf, cap) != n)) n = -1;
    close(fd);
    return n;
}

/* One directory per uid, with the lock on the directory itself. A subsequent
 * invocation can remove an interrupted snapshot without racing a living one. */
static int clean(int dir) {
    const char *names[] = {"raw", "raw-wal", "raw-shm", "raw-journal",
                           "copy", "copy-wal", "copy-shm", "copy-journal", NULL};
    for (int i = 0; names[i]; ++i)
        if (unlinkat(dir, names[i], 0) && errno != ENOENT) return -1;
    return 0;
}

/* The name alone is no proof that a directory is ours. Only adopt an empty
 * directory. Create the marker under the lock before the first snapshot. */
static int recognize(int fd) {
    const char *mark = ".blood-source-import-v1";
    struct stat st;
    if (!fstatat(fd, mark, &st, AT_SYMLINK_NOFOLLOW))
        return S_ISDIR(st.st_mode) && st.st_uid == geteuid() ? 0 : -1;
    if (errno != ENOENT) return -1;
    int second = dup(fd);
    if (second < 0) return -1;
    DIR *dir = fdopendir(second);
    if (!dir) { close(second); return -1; }
    struct dirent *entry;
    errno = 0;
    while ((entry = readdir(dir))) {
        if (strcmp(entry->d_name, ".") && strcmp(entry->d_name, "..")) break;
    }
    int empty = !entry && !errno;
    closedir(dir);
    return empty ? mkdirat(fd, mark, 0700) : -1;
}

static void deadline(int sig) {
    (void)sig;
    static const char message[] = "Import plan took more than five minutes. Try a smaller, consistent backup.\n";
    ssize_t ignored = write(STDERR_FILENO, message, sizeof message - 1);
    (void)ignored;
    _exit(1);
}

static int same_dir(int root, const char *name) {
    struct stat a, b;
    return root >= 0 && !fstat(root, &a) && !stat(name, &b) && a.st_dev == b.st_dev && a.st_ino == b.st_ino;
}

int bs_system_import_work(int source, int target) {
    char path[128];
    struct stat st;
    snprintf(path, sizeof path, "/tmp/blood-source-import-%u", (unsigned)geteuid());
    int roots[] = {source, target};
    for (int i = 0; i < 2; ++i) {
        int fd = roots[i];
        if (same_dir(fd, "/") || same_dir(fd, "/tmp") || same_dir(fd, path)) return -1;
    }
    struct rlimit zero = {0, 0};
    if (setrlimit(RLIMIT_CORE, &zero)) return -1;
    /* This command owns the process. A deadline also bounds work inside
     * SQLite on a malformed database. Recovery is the same as after a kill. */
    if (signal(SIGALRM, deadline) == SIG_ERR) return -1;
    struct rlimit size;
    if (getrlimit(RLIMIT_FSIZE, &size) || signal(SIGXFSZ, SIG_IGN) == SIG_ERR) return -1;
    if (size.rlim_cur > 32 * GIB) {
        size.rlim_cur = 32 * GIB;
        if (setrlimit(RLIMIT_FSIZE, &size)) return -1;
    }
    alarm(300);
    umask(0077);
    if (mkdir(path, 0700) && errno != EEXIST) return -1;
    int fd = beneath(AT_FDCWD, path, READ_ONLY | O_DIRECTORY);
    if (fd < 0) return -1;
    if (fstat(fd, &st) || st.st_uid != geteuid() || (st.st_mode & 0777) != 0700 ||
        flock(fd, LOCK_EX | LOCK_NB) || recognize(fd) || clean(fd)) {
        close(fd);
        return -1;
    }
    return fd;
}

int bs_system_import_clean(int dir) { return clean(dir); }

/* Reopen both names after the transfer. Also reject a rollback journal,
 * because a recovery would require writing the old database. */
static int stamps(int root, const char *path, int fds[2], uint64_t *out) {
    char file[PATH_MAX + 10];
    struct stat st;
    snprintf(file, sizeof file, "%s-journal", path);
    int journal = regular(root, file, &st);
    if (journal >= 0) close(journal);
    if (journal != -2) return -1;
    for (int i = 0; i < 2; ++i) {
        snprintf(file, sizeof file, "%s%s", path, i ? "-wal" : "");
        int fd = fds[i] = regular(root, file, &st);
        if (i && fd == -2) memset(&st, 0, sizeof st);
        else if (fd < 0) return fd;
        if (st.st_size > 16 * GIB || (!i && st.st_size < 100)) return -1;
        *out++ = st.st_size;
        *out++ = st.st_dev;
        *out++ = st.st_ino;
        *out++ = st.st_ctim.tv_sec;
        *out++ = st.st_ctim.tv_nsec;
        *out++ = st.st_mtim.tv_sec;
        *out++ = st.st_mtim.tv_nsec;
    }
    return 0;
}

static int transfer(int src, int dir, const char *name, uint64_t remaining) {
    int fd = openat(dir, name, O_WRONLY | O_CLOEXEC | O_CREAT | O_EXCL, 0600);
    if (fd < 0) return -1;
    uint8_t buf[65536];
    while (remaining) {
        ssize_t got = read(src, buf, remaining < sizeof buf ? remaining : sizeof buf);
        if (got <= 0 || write(fd, buf, got) != got) break;
        remaining -= got;
    }
    return close(fd) || remaining ? -1 : 0;
}

int bs_system_import_stage(int root, int dir, const uint8_t *name, size_t len, uint64_t *saved, size_t count, int check) {
    char path[PATH_MAX];
    uint64_t now[14];
    int fds[2] = {-1, -1};
    if (count != 14 || name_of(path, name, len)) return -1;
    int rc = stamps(root, path, fds, now);
    if (!rc && check) rc = memcmp(now, saved, sizeof now) ? -3 : 0;
    if (!rc && !check) {
        memcpy(saved, now, sizeof now);
        rc = transfer(fds[0], dir, "raw", now[0]);
        if (!rc && now[7]) rc = transfer(fds[1], dir, "raw-wal", now[7]);
    }
    for (int i = 0; i < 2; ++i) if (fds[i] >= 0) close(fds[i]);
    return rc;
}

/* Only count bytes. No Git invocation in a repository with foreign settings.
 * Count pack files once per repository, including hard-linked forks. */
static int walk(int fd, int depth, uint64_t *left, int64_t *bytes) {
    DIR *dir = fdopendir(fd);
    if (!dir) { close(fd); return -1; }
    int rc = -1;
    for (;;) {
        errno = 0;
        struct dirent *entry = readdir(dir);
        if (!entry) { rc = errno ? -1 : 0; break; }
        const char *n = entry->d_name;
        if (!strcmp(n, ".") || !strcmp(n, "..")) continue;
        if (!*left) break;
        --*left;
        struct stat st;
        if (fstatat(fd, n, &st, AT_SYMLINK_NOFOLLOW)) break;
        if (S_ISDIR(st.st_mode)) {
            if (depth >= 48) break;
            int child = beneath(fd, n, READ_ONLY | O_DIRECTORY);
            if (child < 0 || walk(child, depth + 1, left, bytes)) break;
        } else if (S_ISREG(st.st_mode) && st.st_size <= 65536 * GIB - *bytes) {
            *bytes += st.st_size;
        } else break;
    }
    closedir(dir);
    return rc;
}

int64_t bs_system_import_tree(int root, const uint8_t *name, size_t len) {
    char path[PATH_MAX];
    if (name_of(path, name, len)) return -1;
    int fd = beneath(root, path, READ_ONLY | O_DIRECTORY);
    if (fd < 0) return errno == ENOENT ? -2 : -1;
    char head[1025] = {0};
    int64_t n = bs_system_import_read(fd, (const uint8_t *)"HEAD", 4, (uint8_t *)head, 1024);
    int objects = beneath(fd, "objects", READ_ONLY | O_DIRECTORY);
    if (objects >= 0) close(objects);
    int refs = beneath(fd, "refs", READ_ONLY | O_DIRECTORY);
    if (refs >= 0) close(refs);
    int alt = beneath(fd, "objects/info/alternates", O_PATH | O_CLOEXEC);
    int absent = alt < 0 && errno == ENOENT;
    if (alt >= 0) close(alt);
    if (!absent || objects < 0 || refs < 0 || n < 1 ||
        (strncmp(head, "ref: refs/", 10) && n != 41 && n != 65)) {
        close(fd);
        return -1;
    }
    uint64_t left = 2000000;
    int64_t bytes = 0;
    return walk(fd, 0, &left, &bytes) ? -1 : bytes;
}
