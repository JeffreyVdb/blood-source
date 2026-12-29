/* Who may read what, for sharing.blood. In C because it changes groups, and goes through all files of a large
 * repository in a moment. */
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/stat.h>
#include <unistd.h>

/* No repository is deeper than its refs, whose names have at most 255 parts. */
#define MOST_DEEP 300

/* Nobody but the owner may ever write, and others may do nothing. */
#define TOO_MUCH 0027

/* Gives an open file this group and these bits of the mode, if it does not have them, and takes away TOO_MUCH. */
static int give(int fd, const struct stat *st, gid_t group, mode_t bits) {
    mode_t wanted = ((st->st_mode & 0777) | bits) & ~(mode_t)TOO_MUCH;
    /* First less, so that the new group never gets what the old one had. */
    if (st->st_gid != group && (st->st_mode & TOO_MUCH) && fchmod(fd, st->st_mode & 0700) != 0) return errno;
    if (st->st_gid != group && fchown(fd, (uid_t)-1, group) != 0) return errno;
    if (((st->st_mode & 0777) != wanted || st->st_gid != group) && fchmod(fd, wanted) != 0) return errno;
    return 0;
}

/* Lets the group read all that is in a directory, and the directory last. What is no file and no directory is left alone,
 * and so is what goes in the meantime. */
static int restrict_to_owner(int fd, const struct stat *st) {
    return (st->st_mode & 0077) && fchmod(fd, st->st_mode & 0700) != 0 ? errno : 0;
}

static int share_tree(int dir, gid_t group, int deep, int closing) {
    struct stat st;
    int failed = 0;
    if (deep > MOST_DEEP) return ELOOP;
    int again = openat(dir, ".", O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    DIR *all = again < 0 ? NULL : fdopendir(again);
    if (!all) {
        failed = errno;
        if (again >= 0) close(again);
        return failed;
    }
    while (!failed) {
        errno = 0;
        struct dirent *e = readdir(all);
        if (!e) { failed = errno; break; }
        if (strcmp(e->d_name, ".") == 0 || strcmp(e->d_name, "..") == 0) continue;
        if (fstatat(dir, e->d_name, &st, AT_SYMLINK_NOFOLLOW) != 0) {
            failed = errno == ENOENT ? 0 : errno;
            continue;
        }
        if (!S_ISREG(st.st_mode) && !S_ISDIR(st.st_mode)) continue;
        if (S_ISREG(st.st_mode) && (closing ? !(st.st_mode & 0077)
            : st.st_gid == group && (st.st_mode & 0040) && !(st.st_mode & TOO_MUCH))) continue;
        int fd = openat(dir, e->d_name, O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC);
        if (fd < 0) {
            failed = errno == ENOENT ? 0 : errno;
            continue;
        }
        if (fstat(fd, &st) != 0) failed = errno;
        else if (S_ISDIR(st.st_mode)) failed = share_tree(fd, group, deep + 1, closing);
        else if (S_ISREG(st.st_mode)) failed = closing ? restrict_to_owner(fd, &st) : give(fd, &st, group, 0040);
        close(fd);
    }
    closedir(all);
    if (!failed && fstat(dir, &st) != 0) failed = errno;
    return failed ? failed : closing ? restrict_to_owner(dir, &st) : give(dir, &st, group, 0050);
}

static int open_directory(const uint8_t *path, size_t len) {
    if (len == 0 || path[len - 1] != 0) {
        errno = EINVAL;
        return -1;
    }
    return open((const char *)path, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
}

/* The group that may read in the directory `path`, or -1 if none may or the directory cannot be looked at. */
int64_t bs_worker_group_of(const uint8_t *path, size_t len) {
    struct stat st;
    int fd = open_directory(path, len);
    if (fd < 0) return -1;
    int64_t group = fstat(fd, &st) == 0 && (st.st_mode & 0070) ? (int64_t)st.st_gid : -1;
    close(fd);
    return group;
}

/* Gives the directory `path` this group, and exactly these rights. `path` ends with NUL. Returns an errno. */
int32_t bs_worker_open_directory(const uint8_t *path, size_t len, uint32_t group, uint32_t mode) {
    struct stat st;
    int fd = open_directory(path, len), failed = 0;
    if (fd < 0) return errno;
    if (fstat(fd, &st) != 0) failed = errno;
    /* First less, so that nobody of the old group gets what is for the new one. */
    else if (st.st_gid != group && (fchmod(fd, mode & 0700) != 0 || fchown(fd, (uid_t)-1, group) != 0)) failed = errno;
    else if (fchmod(fd, mode) != 0) failed = errno;
    close(fd);
    return failed;
}

/* Lets the group read all that is in the directory `path`. Returns an errno. */
int32_t bs_worker_open_all(const uint8_t *path, size_t len, uint32_t group) {
    int fd = open_directory(path, len);
    if (fd < 0) return errno;
    int failed = share_tree(fd, group, 0, 0);
    close(fd);
    return failed;
}

/* Close children first. An interruption leaves the root marked for the next start. */
int32_t bs_worker_close_all(const uint8_t *path, size_t len) {
    int fd = open_directory(path, len);
    if (fd < 0) return errno;
    int failed = share_tree(fd, 0, 0, 1);
    close(fd);
    return failed;
}

/* Lets the group read the file `path`. Returns an errno. */
int32_t bs_worker_open_file(const uint8_t *path, size_t len, uint32_t group) {
    struct stat st;
    if (len == 0 || path[len - 1] != 0) return EINVAL;
    int fd = open((const char *)path, O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC);
    if (fd < 0) return errno;
    int failed = fstat(fd, &st) != 0 ? errno : S_ISREG(st.st_mode) ? give(fd, &st, group, 0040) : EINVAL;
    close(fd);
    return failed;
}

/* Only its owner may enter the directory `path` from now on. Returns an errno. */
int32_t bs_worker_close_directory(const uint8_t *path, size_t len) {
    struct stat st;
    int fd = open_directory(path, len), failed = 0;
    if (fd < 0) return errno;
    if (fstat(fd, &st) != 0) failed = errno;
    else if ((st.st_mode & 0077) && fchmod(fd, st.st_mode & 0700) != 0) failed = errno;
    close(fd);
    return failed;
}

/* Gives a socket to the group. No link is followed, and only its owner can put another one there. Returns an errno. */
int32_t bs_worker_open_socket(const uint8_t *path, size_t len, uint32_t group) {
    struct stat st;
    if (len == 0 || path[len - 1] != 0) return EINVAL;
    const char *name = (const char *)path;
    if (lstat(name, &st) != 0) return errno;
    if (!S_ISSOCK(st.st_mode)) return ENOTSOCK;
    if (lchown(name, (uid_t)-1, group) != 0) return errno;
    return fchmodat(AT_FDCWD, name, 0660, AT_SYMLINK_NOFOLLOW) != 0 ? errno : 0;
}

/* From now on nothing that this process makes has these rights, whoever started it. Those that were taken away already stay so. */
void bs_worker_never_give(uint32_t rights) { umask(umask(0777) | (mode_t)(rights & 0777)); }

/* From now on other processes of the same user can neither read the memory of this one nor see in /proc what it has open.
 * Returns an errno. */
int32_t bs_worker_hide(void) { return prctl(PR_SET_DUMPABLE, 0, 0, 0, 0) == 0 ? 0 : errno; }
