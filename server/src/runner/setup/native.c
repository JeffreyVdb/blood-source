/* What setting up a runner and its self-test need of the system and Blood does not offer: sockets that may be
 * refused, who owns a file, and using up memory and processes to see that somebody stops it. */
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <endian.h>
#include <errno.h>
#include <fcntl.h>
#include <ifaddrs.h>
#include <linux/capability.h>
#include <linux/fs.h>
#include <linux/netfilter/nf_tables.h>
#include <linux/netfilter/nfnetlink.h>
#include <linux/netlink.h>
#include <net/if.h>
#include <netdb.h>
#include <netinet/in.h>
#include <poll.h>
#include <shadow.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stddef.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <sys/mman.h>
#include <sys/resource.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/un.h>
#include <sys/wait.h>
#include <sys/xattr.h>
#include <time.h>
#include <termios.h>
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

static int64_t monotonic_ms(void) {
    struct timespec now;
    clock_gettime(CLOCK_MONOTONIC, &now);
    return (int64_t)now.tv_sec * 1000 + now.tv_nsec / 1000000;
}

/* Only a refusal or a network with no route is an answer. Local failures such
 * as a lack of socket buffers leave the check undecided. */
static int blocked(int error) {
    return error == ECONNREFUSED || error == EPERM || error == EACCES ||
        error == ENETUNREACH || error == EHOSTUNREACH || error == ENETDOWN || error == EHOSTDOWN ||
        error == EAFNOSUPPORT || error == ETIMEDOUT;
}

/* A reset can arrive before we read the connection result. It still
 * opened, and data may already be queued ahead of the reset. */
static uint8_t reset_answer(int fd, uint32_t observe_ms) {
    if (!observe_ms) return 1;
    unsigned char byte;
    return recv(fd, &byte, 1, 0) > 0 ? 2 : 3;
}

/* Return the length of the diagnostic and mark the place it describes. */
static int32_t incomplete(uint8_t *out, size_t i, uint8_t *why, size_t room, const char *what, int error) {
    out[i] = 4;
    snprintf((char *)why, room, "%s: %s (%d)", what, strerror(error), error);
    return (int32_t)strnlen((char *)why, room);
}

/* Tries the places together. 0 refused, unreachable or unanswered for the full limit_ms after connect,
 * 1 opened. Only for the container's self-test, watch each open
 * connection for observe_ms: 2 if a byte came, 3 if it closed without one. Never keep the byte.
 * A nonzero return fails the entire check, including a failure to start any one of the connections. */
int32_t bs_setup_answers(const uint8_t *places, size_t len, uint32_t limit_ms, uint32_t observe_ms,
                         uint8_t *out, size_t count, uint8_t *why, size_t room) {
    if (!count) return 0;
    if (!room || count > 1000 || limit_ms > 3000 || observe_ms > 1000) return -EINVAL;
    int64_t until[1000];
    uint16_t index[1000];
    struct pollfd *all = calloc(count, sizeof *all);
    if (!all) return incomplete(out, 0, why, room, "Allocating the poll list", ENOMEM);
    int64_t end = monotonic_ms() + 5 * limit_ms;
    size_t at = 0, started = 0, live = 0;
    int32_t result = 0;
    memset(out, 0, count);
    while (started < count || live) {
        while (started < count) {
            char one[128];
            size_t n = strnlen((const char *)places + at, len - at);
            if (n >= sizeof one || n == len - at) {
                result = incomplete(out, started, why, room, "Reading the address", EINVAL);
                goto done;
            }
            memcpy(one, places + at, n + 1);
            char *port = strrchr(one, '@');
            struct sockaddr_storage to;
            socklen_t to_len = 0;
            if (port) *port++ = 0;
            if (!port || address_of(one, (uint32_t)strtoul(port, NULL, 10), &to, &to_len) != 0) {
                result = incomplete(out, started, why, room, "Reading the address", EINVAL);
                goto done;
            }
            if (monotonic_ms() >= end) {
                result = incomplete(out, started, why, room, "Waiting to open a socket", ETIMEDOUT);
                goto done;
            }
            int fd = socket(to.ss_family, SOCK_STREAM | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);
            /* Reuse descriptors as connections finish. Only pass live descriptors
             * to poll: it too rejects counts above RLIMIT_NOFILE. */
            if (fd < 0 && live && (errno == EMFILE || errno == ENFILE)) break;
            size_t i = started++;
            at += n + 1;
            if (fd < 0) {
                if (errno == EAFNOSUPPORT) continue;
                result = incomplete(out, i, why, room, "Opening a socket", errno);
                goto done;
            }
            if (connect(fd, (struct sockaddr *)&to, to_len) == 0) out[i] = 1;
            else if (errno != EINPROGRESS) {
                int error = errno;
                if (error == ECONNRESET) out[i] = reset_answer(fd, observe_ms);
                close(fd);
                if (error == ECONNRESET || blocked(error)) continue;
                result = incomplete(out, i, why, room, "Connecting", error);
                goto done;
            }
            index[live] = (uint16_t)i;
            all[live] = (struct pollfd){fd, out[i] ? POLLIN : POLLOUT, 0};
            until[live++] = monotonic_ms() + (out[i] ? observe_ms : limit_ms);
        }
        if (!live) break;
        int64_t next = end;
        for (size_t j = 0; j < live; j++)
            if (until[j] < next) next = until[j];
        int64_t before = monotonic_ms(), wait = next - before;
        int ready = poll(all, live, wait > 0 ? (int)wait : 0);
        if (ready < 0) {
            if (errno == EINTR && wait > 0) continue;
            result = incomplete(out, index[0], why, room, "Polling sockets", errno);
            goto done;
        }
        int64_t now = monotonic_ms();
        for (size_t j = live; j-- > 0;) {
            int fd = all[j].fd;
            size_t i = index[j];
            if (now >= end && until[j] > end) {
                result = incomplete(out, i, why, room, "Waiting for a full observation", ETIMEDOUT);
                goto done;
            }
            /* Another socket can wake poll before this one's deadline, then
             * the process may not run again until after it. Check again then. */
            if (!all[j].revents && (now < until[j] || (ready ? before : next) < until[j])) continue;
            if (all[j].revents && !out[i]) {
                int failed = 0;
                socklen_t size = sizeof failed;
                if (getsockopt(fd, SOL_SOCKET, SO_ERROR, &failed, &size) != 0) {
                    result = incomplete(out, i, why, room, "Reading the connection result", errno);
                    goto done;
                }
                if (!failed) {
                    out[i] = 1;
                    if (observe_ms) {
                        all[j].events = POLLIN;
                        until[j] = now + observe_ms;
                        continue;
                    }
                } else if (failed == ECONNRESET) {
                    out[i] = reset_answer(fd, observe_ms);
                } else if (!blocked(failed)) {
                    result = incomplete(out, i, why, room, "Connecting", failed);
                    goto done;
                }
            } else if (all[j].revents && observe_ms) {
                unsigned char byte;
                ssize_t n = recv(fd, &byte, 1, 0);
                /* An asynchronous socket error can precede data or EOF. Read
                 * once more on the same connection, never infer EOF from it. */
                if (n < 0 && errno != ECONNRESET && errno != EAGAIN && errno != EINTR)
                    n = recv(fd, &byte, 1, 0);
                if (n > 0) out[i] = 2;
                else if (!n || errno == ECONNRESET) out[i] = 3;
                else if (errno != EINTR && errno != EAGAIN) {
                    result = incomplete(out, i, why, room, "Reading the socket", errno);
                    goto done;
                } else if (now < until[j]) continue;
            }
            close(fd);
            live--;
            all[j] = all[live];
            until[j] = until[live];
            index[j] = index[live];
        }
    }
done:
    for (size_t j = 0; j < live; j++) close(all[j].fd);
    free(all);
    return result;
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

/* Gives a finished file or directory its name, and waits until that is on the disk. Without `replace` it fails with
 * EEXIST if there is anything with this name, also if that came a moment ago. 0, or an errno below zero. */
int32_t bs_setup_publish(const char *from, const char *to, int32_t replace) {
    if (syscall(SYS_renameat2, AT_FDCWD, from, AT_FDCWD, to, replace ? 0 : RENAME_NOREPLACE) != 0) {
        struct stat st;
        /* A file system that does not know the flag. A link does the same for files, and mkdir for directories. */
        if (replace || errno != EINVAL || lstat(from, &st) != 0) return -errno;
        if (S_ISDIR(st.st_mode)) {
            /* rename() only ever replaces an empty directory, which is the one from the line above. */
            if (mkdir(to, 0700) != 0 || rename(from, to) != 0) return -errno;
        } else if (link(from, to) != 0 || unlink(from) != 0) return -errno;
    }
    char parent[4096];
    const char *end = strrchr(to, '/');
    size_t n = end ? (size_t)(end - to) : 0;
    if (end == to) n = 1; /* A directory directly below /. */
    if (n == 0 || n >= sizeof parent) return -EINVAL;
    memcpy(parent, to, n);
    parent[n] = 0;
    int fd = open(parent, O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    if (fd < 0) return -errno;
    int failed = fsync(fd) != 0 ? errno : 0;
    close(fd);
    return -failed;
}

/* Takes the lock of a directory until this process ends. 1 if it did, 0 if another process has it, or an errno
 * below zero. It leaves nothing behind. */
int32_t bs_setup_alone(const char *directory) {
    int fd = open(directory, O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    if (fd < 0) return -errno;
    if (flock(fd, LOCK_EX | LOCK_NB) == 0) return 1;
    int failed = errno;
    close(fd);
    return failed == EWOULDBLOCK ? 0 : -failed;
}

/* Serialize with the tools that edit the account databases, also during recovery of their per-file locks. */
int32_t bs_setup_lock_accounts(void) { return lckpwdf(); }
void bs_setup_unlock_accounts(void) { ulckpwdf(); }

/* Exchange a dead holder for our own number without ever exposing a free name. Only discard the inode
 * read through fd. If someone got there first, put theirs back, keeping the name occupied throughout. */
int32_t bs_setup_replace_lock(int32_t fd, const char *path, const char *ours) {
    struct stat seen, taken;
    if (fstat(fd, &seen) != 0) return -errno;
    if (syscall(SYS_renameat2, AT_FDCWD, ours, AT_FDCWD, path, RENAME_EXCHANGE) != 0)
        return errno == ENOENT ? 0 : -errno;
    if (!lstat(ours, &taken) && seen.st_dev == taken.st_dev && seen.st_ino == taken.st_ino)
        return unlink(ours) == 0 ? 1 : -errno;
    if (syscall(SYS_renameat2, AT_FDCWD, ours, AT_FDCWD, path, RENAME_EXCHANGE) != 0) return -errno;
    return 0;
}

/* No file with the memory of this process, or of what it starts, when one of them crashes. */
int32_t bs_setup_no_cores(void) {
    struct rlimit none = {0, 0};
    return setrlimit(RLIMIT_CORE, &none) ? -errno : 0;
}

/* Tells systemd how it goes: 0 that it is ready, 1 that it loads again. Does nothing without systemd. */
int32_t bs_setup_notify(int32_t what) {
    const char *path = getenv("NOTIFY_SOCKET");
    struct sockaddr_un to;
    struct timespec now;
    char text[96];
    if (!path || (path[0] != '/' && path[0] != '@') || strlen(path) >= sizeof to.sun_path) return 0;
    memset(&to, 0, sizeof to);
    to.sun_family = AF_UNIX;
    memcpy(to.sun_path, path, strlen(path));
    if (path[0] == '@') to.sun_path[0] = 0;
    clock_gettime(CLOCK_MONOTONIC, &now);
    int n = what == 0 ? snprintf(text, sizeof text, "READY=1") : snprintf(text, sizeof text, "RELOADING=1\nMONOTONIC_USEC=%lld", (long long)now.tv_sec * 1000000 + now.tv_nsec / 1000);
    int fd = socket(AF_UNIX, SOCK_DGRAM | SOCK_CLOEXEC, 0);
    if (fd < 0) return -errno;
    ssize_t sent = sendto(fd, text, (size_t)n, MSG_NOSIGNAL, (struct sockaddr *)&to, (socklen_t)(offsetof(struct sockaddr_un, sun_path) + strlen(path)));
    int failed = sent < 0 ? errno : 0;
    close(fd);
    return -failed;
}

/* The number that the kernel raises with every change to any rule of nftables, or an errno below zero. Asking costs one
 * message, so the rules themselves are only read when somebody changed something. Only for root. */
int64_t bs_setup_generation(void) {
    struct {
        struct nlmsghdr head;
        struct nfgenmsg gen;
    } ask;
    union {
        struct nlmsghdr head;
        uint8_t bytes[4096];
    } said;
    struct timeval limit = {2, 0};
    struct sockaddr_nl kernel;
    int64_t out = -EPROTO;
    memset(&ask, 0, sizeof ask);
    memset(&kernel, 0, sizeof kernel);
    kernel.nl_family = AF_NETLINK;
    ask.head.nlmsg_len = sizeof ask;
    ask.head.nlmsg_type = (NFNL_SUBSYS_NFTABLES << 8) | NFT_MSG_GETGEN;
    ask.head.nlmsg_flags = NLM_F_REQUEST;
    ask.gen.nfgen_family = AF_UNSPEC;
    ask.gen.version = NFNETLINK_V0;
    int fd = socket(AF_NETLINK, SOCK_RAW | SOCK_CLOEXEC, NETLINK_NETFILTER);
    if (fd < 0) return -errno;
    setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &limit, sizeof limit);
    ssize_t n = sendto(fd, &ask, sizeof ask, 0, (struct sockaddr *)&kernel, sizeof kernel);
    if (n >= 0) n = recv(fd, &said, sizeof said, 0);
    if (n < 0) out = -errno;
    close(fd);
    if (n < (ssize_t)sizeof(struct nlmsghdr) || said.head.nlmsg_len > (size_t)n) return out;
    if (said.head.nlmsg_type == NLMSG_ERROR && said.head.nlmsg_len >= NLMSG_LENGTH(sizeof(struct nlmsgerr))) {
        int32_t failed = ((struct nlmsgerr *)NLMSG_DATA(&said.head))->error;
        return failed < 0 ? failed : -EPROTO;
    }
    if (said.head.nlmsg_type != ((NFNL_SUBSYS_NFTABLES << 8) | NFT_MSG_NEWGEN)) return -EPROTO;
    size_t at = NLMSG_LENGTH(sizeof(struct nfgenmsg));
    while (at + sizeof(struct nlattr) <= said.head.nlmsg_len) {
        struct nlattr one;
        uint32_t id;
        memcpy(&one, said.bytes + at, sizeof one);
        if (one.nla_len < sizeof one || at + one.nla_len > said.head.nlmsg_len) break;
        if ((one.nla_type & NLA_TYPE_MASK) == NFTA_GEN_ID && one.nla_len >= sizeof one + sizeof id) {
            memcpy(&id, said.bytes + at + sizeof one, sizeof id);
            return (int64_t)be32toh(id);
        }
        at += NLA_ALIGN(one.nla_len);
    }
    return -EPROTO;
}

/* A code is one line, even on a terminal that will never reach EOF. Keep control-C local
 * while echo is off so the terminal is restored before cancellation. */
int32_t bs_setup_code(int32_t use_stdin, uint8_t *out, size_t room) {
    int fd = use_stdin ? STDIN_FILENO : open("/dev/tty", O_RDWR | O_CLOEXEC);
    if (fd < 0) return -1;
    struct termios saved, hidden;
    int32_t result = -1;
    if (tcgetattr(fd, &saved) != 0) goto done;
    hidden = saved;
    hidden.c_lflag &= ~(ECHO | ECHONL | ICANON | ISIG);
    hidden.c_cc[VMIN] = 1;
    hidden.c_cc[VTIME] = 0;
    if (tcsetattr(fd, TCSAFLUSH, &hidden) != 0) goto done;
    dprintf(use_stdin ? STDERR_FILENO : fd, "Runner code (paste, then press Enter, input hidden): ");
    size_t n = 0;
    int64_t end = monotonic_ms() + 180000;
    for (;;) {
        uint8_t c;
        struct pollfd p = { .fd = fd, .events = POLLIN };
        int64_t left = end - monotonic_ms();
        if (left <= 0) break;
        int ready = poll(&p, 1, (int)left);
        if (ready < 0 && errno == EINTR) continue;
        if (ready <= 0) break;
        ssize_t got = read(fd, &c, 1);
        if (got < 0 && errno == EINTR) continue;
        if (got != 1 || c == 3 || c == 4) break;
        if (c == '\n' || c == '\r') {
            if (n <= room) result = (int32_t)n;
            break;
        }
        if (c == 127 || c == 8) {
            if (n) --n;
        } else {
            if (n < room) out[n] = c;
            ++n;
        }
    }
    tcsetattr(fd, TCSAFLUSH, &saved);
    dprintf(use_stdin ? STDERR_FILENO : fd, "\n");
done:
    if (!use_stdin) close(fd);
    return result;
}
