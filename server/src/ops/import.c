/* File operations for import plan. The old tree is never opened by SQLite or Git.
 * Linux openat2 keeps every component below the supplied root, even during renames.
 * Only a read-only or noatime mount permits reads without O_NOATIME. */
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
#include <sys/statvfs.h>
#include <unistd.h>

#define READ_ONLY (O_RDONLY | O_CLOEXEC | O_NOATIME | O_NOCTTY | O_NONBLOCK | O_NOFOLLOW)
#define GIB (INT64_C(1) << 30)

static int resolve(int root, const char *path, int flags) {
    struct open_how how = { .flags = flags, .resolve = RESOLVE_NO_SYMLINKS };
    if (root != AT_FDCWD) how.resolve |= RESOLVE_BENEATH | RESOLVE_NO_XDEV;
    return syscall(437 /* openat2 on both supported architectures */, root, path, &how, sizeof how);
}

/* The probe pins both the inode and mount. Never retry by the original name. */
static int read_held(int probe, int flags) {
    char held[64];
    snprintf(held, sizeof held, "/proc/self/fd/%d", probe);
    int fd = open(held, flags & ~O_NOFOLLOW);
    if (fd >= 0 || errno != EPERM) return fd;
    struct statvfs mount;
    if (fstatvfs(probe, &mount) || !(mount.f_flag & (ST_RDONLY | ST_NOATIME))) return -1;
    return open(held, flags & ~(O_NOFOLLOW | O_NOATIME));
}

static int beneath(int root, const char *path, int flags) {
    if (flags & O_PATH) return resolve(root, path, flags);
    int probe = resolve(root, path, O_PATH | O_DIRECTORY | O_CLOEXEC);
    if (probe < 0) return -1;
    int fd = read_held(probe, flags);
    close(probe);
    return fd;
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

/* Only this standalone command owns the lock. Clear the signal handler's
 * reference before the descriptor can be reused. */
static volatile sig_atomic_t active_work = -1;

void bs_system_import_close(int fd) {
    if (fd < 0) return;
    if (fd == active_work) {
        active_work = -1;
        alarm(0);
    }
    close(fd);
}

static int read_all(int fd, uint8_t *buf, size_t count) {
    while (count) {
        ssize_t n = read(fd, buf, count);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) return -1;
        buf += n;
        count -= n;
    }
    return 0;
}

static int write_all(int fd, const uint8_t *buf, size_t count) {
    while (count) {
        ssize_t n = write(fd, buf, count);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) return -1;
        buf += n;
        count -= n;
    }
    return 0;
}

static int regular(int root, const char *name, struct stat *st) {
    int probe = beneath(root, name, O_PATH | O_CLOEXEC);
    if (probe < 0) return errno == ENOENT ? -2 : -1;
    int safe = !fstat(probe, st) && S_ISREG(st->st_mode) && st->st_nlink == 1;
    int fd = safe ? read_held(probe, READ_ONLY) : -1;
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
    if (n < 0 || (cap && (n > (int64_t)cap || read_all(fd, buf, n)))) n = -1;
    close(fd);
    return n;
}

/* Also called by the signal handler. Only unlinkat and errno here. */
static int clean(int dir) {
    static const char *const names[] = {"raw", "raw-wal", "raw-shm", "raw-journal",
                                        "copy", "copy-wal", "copy-shm", "copy-journal", NULL};
    int result = 0;
    for (int i = 0; names[i]; ++i) {
        int rc;
        do { rc = unlinkat(dir, names[i], 0); } while (rc && errno == EINTR);
        if (rc && errno != ENOENT) result = -1;
    }
    return result;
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

static void interrupted(int sig) {
    int dir = active_work;
    if (dir >= 0) clean(dir);
    if (sig == SIGALRM) {
        static const char message[] = "Import plan took more than five minutes. Try a smaller, consistent backup.\n";
        ssize_t ignored = write(STDERR_FILENO, message, sizeof message - 1);
        (void)ignored;
        _exit(1);
    }
    _exit(128 + sig);
}

static int same_dir(int a, int b) {
    struct stat x, y;
    return b >= 0 && !fstat(a, &x) && !fstat(b, &y) && x.st_dev == y.st_dev && x.st_ino == y.st_ino;
}

/* SQLite resolves its filenames. Check that nobody else can replace a directory
 * on the way there. A sticky directory such as /tmp protects our own entry.
 * Reject staging inside either installation before even making the directory. */
static int outside(int dir, int first, int second, int check_owner) {
    int fd = dup(dir);
    if (fd < 0) return 0;
    int safe = 0;
    for (int i = 0; i < PATH_MAX; ++i) {
        struct stat st;
        if (same_dir(fd, first) || same_dir(fd, second) || fstat(fd, &st)) break;
        if (check_owner && ((st.st_uid != 0 && st.st_uid != geteuid()) ||
            ((st.st_mode & 0022) && !(st.st_mode & S_ISVTX)))) break;
        int up = openat(fd, "..", O_PATH | O_DIRECTORY | O_CLOEXEC);
        if (up < 0) break;
        safe = same_dir(fd, up);
        close(fd);
        fd = up;
        if (safe) break;
    }
    close(fd);
    return safe;
}

static int parent_of(char *path, char **leaf) {
    char *slash = strrchr(path, '/');
    *leaf = slash ? slash + 1 : path;
    if (slash) *slash = 0;
    const char *parent = !slash ? "." : slash == path ? "/" : path;
    return beneath(AT_FDCWD, parent, O_PATH | O_DIRECTORY | O_CLOEXEC);
}

/* For an absent destination, find the last existing parent. The first
 * missing component must not be the directory we are about to create. */
static int missing_parent(char *data, int parent, const char *leaf) {
    for (;;) {
        char *other;
        int dir = parent_of(data, &other);
        if (dir >= 0) {
            if (same_dir(parent, dir) && !strcmp(leaf, other)) {
                close(dir);
                return -1;
            }
            return dir;
        }
        if (errno != ENOENT || other == data || !*data) return -1;
    }
}

static int private_dir(char *path, int source, int target, char *data) {
    char *leaf;
    int parent = parent_of(path, &leaf);
    if (parent < 0) return -1;
    int nearest = target == -2 ? missing_parent(data, parent, leaf) : target;
    int safe = nearest >= 0 && *leaf && strcmp(leaf, ".") && strcmp(leaf, "..") &&
               outside(parent, source, target, 1);
    int fd = -1;
    /* leaf is a single component and READ_ONLY includes O_NOFOLLOW. The
     * scratch directory may itself be a mount on a roomier filesystem. */
    if (safe && (!mkdirat(parent, leaf, 0700) || errno == EEXIST))
        fd = openat(parent, leaf, READ_ONLY | O_DIRECTORY);
    if (fd >= 0 && (!outside(source, fd, -1, 0) || !outside(nearest, fd, -1, 0))) {
        close(fd);
        fd = -1;
    }
    if (target == -2 && nearest >= 0) close(nearest);
    close(parent);
    return fd;
}

int bs_system_import_work(int source, int target, const uint8_t *name, size_t len,
                          const uint8_t *dest, size_t dest_len, int planning) {
    char path[PATH_MAX], data[PATH_MAX];
    struct stat st;
    if (name_of(path, name, len) || name_of(data, dest, dest_len)) return -1;
    for (size_t i = len; i > 1 && path[i - 1] == '/'; --i) path[i - 1] = 0;
    for (size_t i = dest_len; i > 1 && data[i - 1] == '/'; --i) data[i - 1] = 0;
    struct rlimit memory;
    if (getrlimit(RLIMIT_DATA, &memory) || memory.rlim_cur < 128 * 1024 * 1024 ||
        getrlimit(RLIMIT_AS, &memory) || memory.rlim_cur < 128 * 1024 * 1024) return -5;
    if (memory.rlim_cur > 512 * 1024 * 1024) {
        memory.rlim_cur = 512 * 1024 * 1024;
        if (setrlimit(RLIMIT_AS, &memory)) return -5;
    }
    struct rlimit zero = {0, 0};
    if (setrlimit(RLIMIT_CORE, &zero)) return -1;
    struct sigaction action = {.sa_handler = interrupted};
    if (sigfillset(&action.sa_mask) || sigaction(SIGALRM, &action, NULL) ||
        sigaction(SIGINT, &action, NULL) || sigaction(SIGTERM, &action, NULL)) return -1;
    struct rlimit size;
    if (getrlimit(RLIMIT_FSIZE, &size) || signal(SIGXFSZ, SIG_IGN) == SIG_ERR) return -1;
    if (size.rlim_cur > 32 * GIB) {
        size.rlim_cur = 32 * GIB;
        if (setrlimit(RLIMIT_FSIZE, &size)) return -1;
    }
    if (planning) alarm(300);
    umask(0077);
    int fd = private_dir(path, source, target, data);
    if (fd < 0) return -1;
    if (fstat(fd, &st) ||
        st.st_uid != geteuid() || (st.st_mode & 07777) != 0700 ||
        flock(fd, LOCK_EX | LOCK_NB) || recognize(fd)) {
        close(fd);
        return -1;
    }
    active_work = fd;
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
    /* Only observe the directory entry. Never open the shared-memory file. */
    snprintf(file, sizeof file, "%s-shm", path);
    char *leaf = strrchr(file, '/');
    if (leaf) *leaf++ = 0;
    int parent = beneath(root, leaf ? file : ".", O_PATH | O_DIRECTORY | O_CLOEXEC);
    if (parent < 0) return -1;
    int present = fstatat(parent, leaf ? leaf : file, &st, AT_SYMLINK_NOFOLLOW) == 0;
    int trouble = !present && errno != ENOENT;
    close(parent);
    if (trouble) return -1;
    out[14] = present;
    for (int i = 0; i < 2; ++i) {
        snprintf(file, sizeof file, "%s%s", path, i ? "-wal" : "");
        int fd = fds[i] = regular(root, file, &st);
        if (i && fd == -2) memset(&st, 0, sizeof st);
        else if (fd < 0) return fd;
        if (st.st_size < 0 || (!i && (st.st_size < 100 || st.st_size > 16 * GIB))) return -1;
        if (i && st.st_size > 4 * GIB) return -7;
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
        size_t n = remaining < sizeof buf ? remaining : sizeof buf;
        if (read_all(src, buf, n) || write_all(fd, buf, n)) break;
        remaining -= n;
    }
    return close(fd) || remaining ? -1 : 0;
}

/* Timestamps alone can miss an in-place write. Compare a second read of
 * both files with the staged bytes, then check their names and times again. */
static int unchanged(int source, int dir, const char *name, uint64_t size) {
    int staged = openat(dir, name, O_RDONLY | O_CLOEXEC | O_NOFOLLOW);
    if (staged < 0) return 0;
    uint8_t a[65536], b[65536];
    while (size) {
        size_t n = size < sizeof a ? size : sizeof a;
        if (read_all(source, a, n) || read_all(staged, b, n) || memcmp(a, b, n)) break;
        size -= n;
    }
    close(staged);
    return !size;
}

int bs_system_import_stage(int root, int dir, const uint8_t *name, size_t len, uint64_t *saved, size_t count, int check) {
    char path[PATH_MAX];
    uint64_t now[15];
    int fds[2] = {-1, -1};
    if (count != 15 || name_of(path, name, len)) return -1;
    int rc = stamps(root, path, fds, now);
    if (!rc && check) rc = memcmp(now, saved, sizeof now) ? -3 : 0;
    if (!rc && check == 2 && (!unchanged(fds[0], dir, "raw", now[0]) ||
        (now[7] && !unchanged(fds[1], dir, "raw-wal", now[7])))) rc = -3;
    if (!rc && !check) {
        /* At most 16 GiB main and 4 GiB WAL. Budget both inputs again for the backup, plus
         * a WAL index (about 32 KiB per 4096 frames, pages >=512 bytes). */
        struct statvfs fs;
        uint64_t need = 2 * (now[0] + now[7]) + now[7] / 64 + 1024 * 1024;
        if (fstatvfs(dir, &fs) || !fs.f_frsize) rc = -6;
        else if (fs.f_bavail < (need + fs.f_frsize - 1) / fs.f_frsize) {
            saved[0] = need;
            saved[1] = fs.f_bavail * fs.f_frsize;
            rc = -4;
        }
    }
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
        } else if (S_ISREG(st.st_mode) && st.st_size >= 0 && st.st_size <= 65536 * GIB - *bytes) {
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

/* Only these parts of a bare repository can cross the socket. The receiver
 * checks each name again, builds its own indexes and writes its own config. */
static int list_git(int fd, const char *prefix, uint8_t *out, size_t cap, size_t *used, int depth) {
    DIR *dir = fdopendir(fd);
    if (!dir) { close(fd); return -1; }
    int result = -1;
    while (depth <= 48) {
        errno = 0;
        struct dirent *next = readdir(dir);
        if (!next) { result = errno ? -1 : 0; break; }
        const char *name = next->d_name;
        if (!strcmp(name, ".") || !strcmp(name, "..")) continue;
        char path[PATH_MAX];
        int n = snprintf(path, sizeof path, "%s%s%s", prefix, depth ? "/" : "", name);
        if (n <= 0 || n >= PATH_MAX) break;
        if (!depth && (!strcmp(name, "shallow") || !strcmp(name, "reftable"))) break;
        if (!depth && strcmp(name, "refs") && strcmp(name, "objects") &&
            strcmp(name, "HEAD") && strcmp(name, "packed-refs")) continue;
        if (!strcmp(prefix, "objects") && !strcmp(name, "info")) continue;
        if (!strcmp(prefix, "objects/pack") && (n < 5 || strcmp(path + n - 5, ".pack"))) continue;
        struct stat st;
        if (fstatat(fd, name, &st, AT_SYMLINK_NOFOLLOW)) break;
        if (S_ISDIR(st.st_mode)) {
            int sub = beneath(fd, name, READ_ONLY | O_DIRECTORY);
            if (sub < 0 || list_git(sub, path, out, cap, used, depth + 1)) break;
        } else {
            if (!S_ISREG(st.st_mode) || (size_t)n + 1 > cap - *used) break;
            memcpy(out + *used, path, n + 1);
            *used += n + 1;
        }
    }
    closedir(dir);
    return result;
}

int64_t bs_system_import_names(int root, const uint8_t *in, size_t len, uint8_t *out, size_t cap) {
    char path[PATH_MAX];
    if (name_of(path, in, len)) return -1;
    int fd = beneath(root, path, READ_ONLY | O_DIRECTORY);
    size_t used = 0;
    if (fd < 0 || list_git(fd, "", out, cap, &used, 0)) return -1;
    return used;
}

int bs_system_import_open(int root, const uint8_t *in, size_t len) {
    char path[PATH_MAX];
    if (name_of(path, in, len)) return -1;
    int probe = beneath(root, path, O_PATH | O_CLOEXEC);
    if (probe < 0) return -1;
    struct stat st;
    int fd = !fstat(probe, &st) && S_ISREG(st.st_mode) && st.st_size >= 0 ? read_held(probe, READ_ONLY) : -1;
    close(probe);
    return fd;
}
