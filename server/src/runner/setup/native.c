/* What setting up a runner and its self-test need of the system and Blood does not offer: sockets that may be
 * refused, who owns a file, and using up memory and processes to see that somebody stops it. */
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <endian.h>
#include <errno.h>
#include <fcntl.h>
#include <ifaddrs.h>
#include <limits.h>
#include <linux/capability.h>
#include <net/if.h>
#include <netdb.h>
#include <netinet/in.h>
#include <poll.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <sys/wait.h>
#include <sys/xattr.h>
#include <time.h>
#include <unistd.h>

/* Turns an address as people write it, also with %interface, into one for a socket. Asks no name server. */
static int address_of(const char *text, uint32_t port, struct sockaddr_storage *out, socklen_t *len) {
    char number[8];
    struct addrinfo hints, *found = NULL;
    memset(&hints, 0, sizeof hints);
    hints.ai_flags = AI_NUMERICHOST | AI_NUMERICSERV;
    hints.ai_socktype = SOCK_STREAM;
    snprintf(number, sizeof number, "%u", port & 0xffff);
    if (getaddrinfo(text, number, &hints, &found) != 0 || !found) return -EINVAL;
    memcpy(out, found->ai_addr, found->ai_addrlen);
    *len = found->ai_addrlen;
    freeaddrinfo(found);
    return 0;
}

/* Sends one datagram. 0 if the system took it, or an errno below zero. A rule of nftables that refuses it makes
 * this EPERM at once, which is how the runner sees that its rules are there without any rights. */
int32_t bs_setup_send(const char *address, uint32_t port, const uint8_t *text, size_t len) {
    struct sockaddr_storage to;
    socklen_t to_len = 0;
    int failed = address_of(address, port, &to, &to_len);
    if (failed) return failed;
    int fd = socket(to.ss_family, SOCK_DGRAM | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);
    if (fd < 0) return -errno;
    ssize_t n = sendto(fd, text, len, 0, (struct sockaddr *)&to, to_len);
    failed = n < 0 ? errno : 0;
    close(fd);
    return -failed;
}

/* Opens a connection and closes it. 0 if somebody answered, or an errno below zero. */
int32_t bs_setup_connect(const char *address, uint32_t port, uint32_t limit_ms) {
    struct sockaddr_storage to;
    socklen_t to_len = 0, size = sizeof(int);
    int failed = address_of(address, port, &to, &to_len);
    if (failed) return failed;
    int fd = socket(to.ss_family, SOCK_STREAM | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);
    if (fd < 0) return -errno;
    if (connect(fd, (struct sockaddr *)&to, to_len) != 0) {
        failed = errno;
        if (failed == EINPROGRESS) {
            struct pollfd one = {fd, POLLOUT, 0};
            int ready;
            do ready = poll(&one, 1, (int)(limit_ms & 0xffffff));
            while (ready < 0 && errno == EINTR);
            failed = ETIMEDOUT;
            if (ready > 0 && getsockopt(fd, SOL_SOCKET, SO_ERROR, &failed, &size) != 0) failed = errno;
        }
    }
    close(fd);
    return -failed;
}

/* Tries many connections at once. `places` has `count` texts of "address@port", each with a NUL behind it. Sets out[i]
 * to 1 where somebody answered within the time for all of them. Answers how many could be tried, or an errno below zero. */
int32_t bs_setup_answers(const uint8_t *places, size_t len, uint32_t limit_ms, uint8_t *out, size_t count) {
    size_t at = 0, left = 0;
    int32_t tried = 0;
    struct timespec now;
    if (count > 1000) return -EINVAL;
    struct pollfd *all = calloc(count ? count : 1, sizeof *all);
    if (!all) return -ENOMEM;
    for (size_t i = 0; i < count; i++) all[i].fd = -1, out[i] = 0;
    for (size_t i = 0; i < count && at < len; i++) {
        char one[128];
        size_t n = strnlen((const char *)places + at, len - at);
        const char *text = (const char *)places + at;
        at += n + 1;
        if (n >= sizeof one) continue;
        memcpy(one, text, n);
        one[n] = 0;
        char *port = strrchr(one, '@');
        struct sockaddr_storage to;
        socklen_t to_len = 0;
        if (!port) continue;
        *port++ = 0;
        if (address_of(one, (uint32_t)strtoul(port, NULL, 10), &to, &to_len) != 0) continue;
        int fd = socket(to.ss_family, SOCK_STREAM | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);
        if (fd < 0) {
            /* No IPv6 here. Anything else would leave a place untested. */
            if (errno == EAFNOSUPPORT) tried++;
            continue;
        }
        tried++;
        if (connect(fd, (struct sockaddr *)&to, to_len) == 0) out[i] = 1;
        else if (errno == EINPROGRESS) {
            all[i].fd = fd;
            all[i].events = POLLOUT;
            left++;
            continue;
        }
        close(fd);
    }
    clock_gettime(CLOCK_MONOTONIC, &now);
    int64_t end = (int64_t)now.tv_sec * 1000 + now.tv_nsec / 1000000 + limit_ms;
    while (left) {
        clock_gettime(CLOCK_MONOTONIC, &now);
        int64_t wait = end - ((int64_t)now.tv_sec * 1000 + now.tv_nsec / 1000000);
        if (wait <= 0) break;
        int ready = poll(all, count, (int)wait);
        if (ready < 0 && errno != EINTR) break;
        for (size_t i = 0; ready > 0 && i < count; i++) {
            if (all[i].fd < 0 || !all[i].revents) continue;
            int failed = 0;
            socklen_t size = sizeof failed;
            if (getsockopt(all[i].fd, SOL_SOCKET, SO_ERROR, &failed, &size) == 0 && failed == 0) out[i] = 1;
            close(all[i].fd);
            all[i].fd = -1;
            left--;
        }
    }
    for (size_t i = 0; i < count; i++)
        if (all[i].fd >= 0) close(all[i].fd);
    free(all);
    return tried;
}

/* A socket that hears datagrams for every address of the machine, IPv4 and IPv6, on a port of the system's choice. */
int32_t bs_setup_hear(uint32_t *port, size_t count) {
    if (count != 1) return -EINVAL;
    struct sockaddr_in6 at;
    socklen_t len = sizeof at;
    int no = 0, family = AF_INET6;
    int fd = socket(AF_INET6, SOCK_DGRAM | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);
    memset(&at, 0, sizeof at);
    at.sin6_family = AF_INET6;
    if (fd < 0) {
        /* A machine without IPv6. */
        family = AF_INET;
        fd = socket(AF_INET, SOCK_DGRAM | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);
        if (fd < 0) return -errno;
        struct sockaddr_in *four = (struct sockaddr_in *)&at;
        memset(&at, 0, sizeof at);
        four->sin_family = AF_INET;
        len = sizeof *four;
    }
    if ((family == AF_INET6 && setsockopt(fd, IPPROTO_IPV6, IPV6_V6ONLY, &no, sizeof no) != 0) || bind(fd, (struct sockaddr *)&at, len) != 0 ||
        getsockname(fd, (struct sockaddr *)&at, &len) != 0) {
        int failed = errno;
        close(fd);
        return -failed;
    }
    port[0] = ntohs(family == AF_INET6 ? at.sin6_port : ((struct sockaddr_in *)&at)->sin_port);
    return fd;
}

/* The next datagram that such a socket got, or 0. */
int64_t bs_setup_heard(int32_t fd, uint8_t *into, size_t room) {
    ssize_t n = recv(fd, into, room, 0);
    return n < 0 ? 0 : n;
}

int32_t bs_setup_close(int32_t fd) { return close(fd) ? -errno : 0; }

/* All addresses of this machine: lines of "interface address". Answers how many bytes there are. */
uint64_t bs_setup_addresses(uint8_t *out, size_t room) {
    struct ifaddrs *all = NULL;
    size_t at = 0;
    if (getifaddrs(&all) != 0) return 0;
    for (struct ifaddrs *a = all; a; a = a->ifa_next) {
        char host[INET6_ADDRSTRLEN + IF_NAMESIZE + 2], line[sizeof host + IF_NAMESIZE + 4];
        if (!a->ifa_addr || (a->ifa_addr->sa_family != AF_INET && a->ifa_addr->sa_family != AF_INET6)) continue;
        socklen_t len = a->ifa_addr->sa_family == AF_INET ? sizeof(struct sockaddr_in) : sizeof(struct sockaddr_in6);
        if (getnameinfo(a->ifa_addr, len, host, sizeof host, NULL, 0, NI_NUMERICHOST) != 0) continue;
        int n = snprintf(line, sizeof line, "%s %s\n", a->ifa_name, host);
        if (n <= 0 || (size_t)n >= sizeof line || at + (size_t)n > room) continue;
        memcpy(out + at, line, (size_t)n);
        at += (size_t)n;
    }
    freeifaddrs(all);
    return at;
}

/* Whether this process can get at `path`: 1 if it can list the directory, read the file or connect to the socket,
 * 0 if not, or if there is nothing. Changes nothing. */
int32_t bs_setup_reaches(const char *path) {
    struct stat st;
    if (stat(path, &st) != 0) return 0;
    if (S_ISSOCK(st.st_mode)) {
        struct sockaddr_un to;
        int kinds[2] = {SOCK_STREAM, SOCK_SEQPACKET}, reached = 0;
        memset(&to, 0, sizeof to);
        to.sun_family = AF_UNIX;
        if (strlen(path) >= sizeof to.sun_path) return 0;
        strcpy(to.sun_path, path);
        for (int i = 0; i < 2 && !reached; i++) {
            int fd = socket(AF_UNIX, kinds[i] | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);
            if (fd < 0) continue;
            reached = connect(fd, (struct sockaddr *)&to, sizeof to) == 0 || errno == EAGAIN;
            close(fd);
        }
        return reached;
    }
    if (!S_ISREG(st.st_mode) && !S_ISDIR(st.st_mode)) return 0;
    int fd = open(path, O_RDONLY | O_CLOEXEC | O_NONBLOCK | O_NOCTTY);
    if (fd < 0) return 0;
    close(fd);
    return 1;
}

/* Gives a file or directory, never what a symbolic link leads to, to an account, with a mode. */
int32_t bs_setup_give(const char *path, uint32_t uid, uint32_t gid, uint32_t mode) {
    int fd = open(path, O_RDONLY | O_NOFOLLOW | O_CLOEXEC | O_NONBLOCK);
    if (fd < 0) return -errno;
    int failed = fchown(fd, uid, gid) != 0 || fchmod(fd, mode & 07777) != 0 ? errno : 0;
    close(fd);
    return -failed;
}

/* Lets a child use `bytes` of memory. 1 if it could, 0 if the system stopped it, or an errno below zero. */
int32_t bs_setup_eat(uint64_t bytes) {
    int status = 0;
    pid_t pid = fork();
    if (pid < 0) return -errno;
    if (pid == 0) {
        volatile uint8_t *all = mmap(NULL, bytes, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
        if (all == MAP_FAILED) _exit(1);
        for (uint64_t i = 0; i < bytes; i += 4096) all[i] = 1;
        _exit(0);
    }
    pid_t done;
    do done = waitpid(pid, &status, 0);
    while (done < 0 && errno == EINTR);
    if (done != pid) return -ECHILD;
    return WIFEXITED(status) && WEXITSTATUS(status) == 0 ? 1 : 0;
}

/* Starts children until the system refuses, or there are `most`. Answers how many there were, and ends them. */
uint32_t bs_setup_breed(uint32_t most) {
    uint32_t count = 0;
    if (most > 100000) most = 100000;
    pid_t *all = calloc(most, sizeof *all);
    if (!all) return 0;
    while (count < most) {
        pid_t pid = fork();
        if (pid < 0) break;
        if (pid == 0) {
            alarm(60);
            for (;;) pause();
        }
        all[count++] = pid;
    }
    for (uint32_t i = 0; i < count; i++) kill(all[i], SIGKILL);
    for (uint32_t i = 0; i < count; i++) {
        pid_t done;
        do done = waitpid(all[i], NULL, 0);
        while (done < 0 && errno == EINTR);
    }
    free(all);
    return count;
}

/* Gives a program one capability, whoever starts it, and no more. 0, or an errno below zero. */
int32_t bs_setup_allow(const char *path, uint32_t capability) {
    struct vfs_cap_data rights;
    memset(&rights, 0, sizeof rights);
    if (capability > 31) return -EINVAL;
    rights.magic_etc = htole32(VFS_CAP_REVISION_2 | VFS_CAP_FLAGS_EFFECTIVE);
    rights.data[0].permitted = htole32(1u << capability);
    return setxattr(path, "security.capability", &rights, sizeof rights, 0) ? -errno : 0;
}

/* Walks every component of an absolute directory path without following symlinks (O_NOFOLLOW | O_DIRECTORY).
 * Returns 0 if every component is a real directory, not world-writable, not writable by a non-root group,
 * and (when require_root != 0) owned by uid 0.
 * Returns negative errno (-ELOOP for symlink, -ENOENT for missing, -ENOTDIR for non-dir, -EPERM for bad owner/perms). */
int32_t bs_setup_check_dir(const char *path, int32_t require_root) {
    if (!path || path[0] != '/') return -EINVAL;
    int fd = open("/", O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    if (fd < 0) return -errno;
    struct stat st;
    if (fstat(fd, &st) != 0) {
        int err = errno;
        close(fd);
        return -err;
    }
    if (!S_ISDIR(st.st_mode)) {
        close(fd);
        return -ENOTDIR;
    }
    if ((require_root && st.st_uid != 0) || (st.st_mode & 0002) != 0 || ((st.st_mode & 0020) != 0 && st.st_gid != 0)) {
        close(fd);
        return -EPERM;
    }
    const char *p = path;
    while (*p) {
        while (*p == '/') p++;
        if (!*p) break;
        const char *end = p;
        while (*end && *end != '/') end++;
        size_t len = (size_t)(end - p);
        char seg[NAME_MAX + 1];
        if (len >= sizeof seg) {
            close(fd);
            return -ENAMETOOLONG;
        }
        memcpy(seg, p, len);
        seg[len] = '\0';
        int next = openat(fd, seg, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
        if (next < 0) {
            int err = errno;
            if (err == ENOTDIR) {
                struct stat lst;
                if (fstatat(fd, seg, &lst, AT_SYMLINK_NOFOLLOW) == 0 && S_ISLNK(lst.st_mode)) err = ELOOP;
            }
            close(fd);
            return -err;
        }
        close(fd);
        fd = next;
        if (fstat(fd, &st) != 0) {
            int err = errno;
            close(fd);
            return -err;
        }
        if (!S_ISDIR(st.st_mode)) {
            close(fd);
            return -ENOTDIR;
        }
        if ((require_root && st.st_uid != 0) || (st.st_mode & 0002) != 0 || ((st.st_mode & 0020) != 0 && st.st_gid != 0)) {
            close(fd);
            return -EPERM;
        }
        p = end;
    }
    close(fd);
    return 0;
}
