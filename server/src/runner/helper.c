/* What the runner runs inside the containers of a job, whatever is in their images: a program without any
 * library, mounted read only. scripts/pack-helper builds it for both architectures and packs it into the
 * runner.
 *
 *   helper init                 the first process of the container of a job: waits, and buries orphans
 *   helper exec                 reads from its input what to run, and becomes that. So neither the arguments
 *                               nor the environment of podman ever hold what a workflow says: others could
 *                               see the first, and the second would change what podman itself does
 *   helper kill SIGNAL PID      signals a step with all that it started
 *   helper relay                its input is one line, PORT TARGET. Passes connections to PORT on: to a socket of the runner,
 *                               or to a service, such as 10.89.0.3:5432. Goes on by itself, and answers 3 if the port is taken
 *
 * The input of `exec`: four numbers of 32 bits, little endian: how many bytes follow, how many arguments,
 * variables and directories for PATH there are. Then the working directory, and all those, each ending
 * with NUL. It answers with the byte 1, its process number and a line end, before it becomes the program. */

typedef unsigned long ulong;
typedef unsigned int u32;
typedef unsigned short u16;
typedef unsigned char u8;

#if defined(__x86_64__)
enum { SYS_read = 0, SYS_write = 1, SYS_close = 3, SYS_mmap = 9, SYS_socket = 41, SYS_connect = 42, SYS_accept4 = 288,
       SYS_shutdown = 48, SYS_bind = 49, SYS_listen = 50, SYS_setsockopt = 54, SYS_clone = 56, SYS_execve = 59,
       SYS_exit = 60, SYS_wait4 = 61, SYS_kill = 62, SYS_chdir = 80, SYS_setsid = 112, SYS_getpid = 39,
       SYS_getdents64 = 217, SYS_openat = 257, SYS_ppoll = 271, SYS_dup3 = 292, SYS_nanosleep = 35, SYS_rt_sigaction = 13 };
static long call(long n, long a, long b, long c, long d, long e, long f) {
    long out;
    register long r10 __asm__("r10") = d;
    register long r8 __asm__("r8") = e;
    register long r9 __asm__("r9") = f;
    __asm__ volatile("syscall" : "=a"(out) : "a"(n), "D"(a), "S"(b), "d"(c), "r"(r10), "r"(r8), "r"(r9)
                     : "rcx", "r11", "memory");
    return out;
}
__asm__(".globl _start\n_start:\n xor %ebp,%ebp\n mov %rsp,%rdi\n and $-16,%rsp\n call begin\n");
#elif defined(__aarch64__)
enum { SYS_read = 63, SYS_write = 64, SYS_close = 57, SYS_mmap = 222, SYS_socket = 198, SYS_connect = 203,
       SYS_accept4 = 242, SYS_shutdown = 210, SYS_bind = 200, SYS_listen = 201, SYS_setsockopt = 208, SYS_clone = 220,
       SYS_execve = 221, SYS_exit = 93, SYS_wait4 = 260, SYS_kill = 129, SYS_chdir = 49, SYS_setsid = 157,
       SYS_getpid = 172, SYS_getdents64 = 61, SYS_openat = 56, SYS_ppoll = 73, SYS_dup3 = 24, SYS_nanosleep = 101,
       SYS_rt_sigaction = 134 };
static long call(long n, long a, long b, long c, long d, long e, long f) {
    register long x8 __asm__("x8") = n;
    register long x0 __asm__("x0") = a;
    register long x1 __asm__("x1") = b;
    register long x2 __asm__("x2") = c;
    register long x3 __asm__("x3") = d;
    register long x4 __asm__("x4") = e;
    register long x5 __asm__("x5") = f;
    __asm__ volatile("svc 0" : "+r"(x0) : "r"(x8), "r"(x1), "r"(x2), "r"(x3), "r"(x4), "r"(x5) : "memory", "cc");
    return x0;
}
__asm__(".globl _start\n_start:\n mov x29,#0\n mov x0,sp\n bl begin\n");
#else
#error "an architecture that we do not build for"
#endif

#define CALL3(n, a, b, c) call(n, (long)(a), (long)(b), (long)(c), 0, 0, 0)
#define CALL6(n, a, b, c, d, e, f) call(n, (long)(a), (long)(b), (long)(c), (long)(d), (long)(e), (long)(f))

enum { ENOENT = 2, EINTR = 4, E2BIG = 7, EACCES = 13, ENOTDIR = 20 };
enum { SIGCHLD = 17, SIGKILL = 9 };
#define AT_HERE (-100)
#define MOST_INPUT (64u << 20)

/* The compiler writes calls of these by itself. */
void *memcpy(void *to, const void *from, ulong n) {
    volatile u8 *t = to;
    const u8 *f = from;
    while (n--) *t++ = *f++;
    return to;
}
void *memset(void *to, int value, ulong n) {
    volatile u8 *t = to;
    while (n--) *t++ = (u8)value;
    return to;
}

static ulong length(const char *s) {
    ulong n = 0;
    while (s[n]) n++;
    return n;
}
static int same(const char *a, const char *b) {
    while (*a && *a == *b) a++, b++;
    return *a == *b;
}
static __attribute__((noreturn)) void leave(int code) {
    for (;;) CALL3(SYS_exit, code, 0, 0);
}
static void say(int fd, const char *s) { CALL3(SYS_write, fd, s, length(s)); }
static __attribute__((noreturn)) void fail(int code, const char *what, const char *about, const char *why) {
    say(1, "blood-source: ");
    say(1, what);
    say(1, about);
    say(1, why);
    say(1, "\n");
    leave(code);
}
static void *memory(ulong bytes) {
    /* Private memory that can be read and written. */
    long at = CALL6(SYS_mmap, 0, bytes, 3, 0x22, -1, 0);
    if (at < 0 && at > -4096) fail(126, "there is not enough memory", "", "");
    return (void *)at;
}
static char *number(char *end, ulong n) {
    *--end = 0;
    do *--end = (char)('0' + n % 10);
    while (n /= 10);
    return end;
}
static long parse(const char *s) {
    long n = 0;
    if (!*s) return -1;
    for (; *s; s++) {
        if (*s < '0' || *s > '9' || n > 100000000) return -1;
        n = n * 10 + (*s - '0');
    }
    return n;
}
static void pause_ms(long ms) {
    long time[2] = {ms / 1000, ms % 1000 * 1000000};
    CALL3(SYS_nanosleep, time, 0, 0);
}

/* init */

static void init(void) {
    for (;;) {
        /* Without children there is nothing to wait for. Orphans arrive later. */
        if (CALL6(SYS_wait4, -1, 0, 0, 0, 0, 0) < 0) pause_ms(500);
    }
}

/* exec */

static void read_all(u8 *to, ulong n) {
    while (n) {
        long got = CALL3(SYS_read, 0, to, n);
        if (got == -EINTR) continue;
        if (got <= 0) fail(126, "the runner did not say what to run", "", "");
        to += got;
        n -= (ulong)got;
    }
}
static u32 number_at(const u8 *p) { return (u32)p[0] | (u32)p[1] << 8 | (u32)p[2] << 16 | (u32)p[3] << 24; }

/* Whether both variables have the same name. */
static int same_name(const char *a, const char *b) {
    while (*a && *a != '=' && *a == *b) a++, b++;
    return *a == '=' && *b == '=';
}
static const char *value_of(char **env, const char *name) {
    for (; *env; env++)
        if (same_name(*env, name)) return *env + length(name);
    return 0;
}

static void run(char **env) {
    u8 head[16];
    read_all(head, sizeof head);
    ulong size = number_at(head), args = number_at(head + 4), vars = number_at(head + 8), dirs = number_at(head + 12);
    if (!size || size > MOST_INPUT || !args || args > size || vars > size || dirs > size) fail(126, "the runner asked for nonsense", "", "");
    char *text = memory(size);
    read_all((u8 *)text, size);
    ulong old = 0;
    while (env[old]) old++;
    char **argv = memory((args + 1) * sizeof(char *)), **now = memory((vars + old + 2) * sizeof(char *));
    char **path = memory((dirs + 1) * sizeof(char *));
    char *directory = text;
    ulong at = 0, long_path = 32;
    if (text[size - 1]) fail(126, "the runner asked for nonsense", "", "");
    for (ulong i = 0; i < 1 + args + vars + dirs; i++) {
        if (at >= size) fail(126, "the runner asked for nonsense", "", "");
        if (i > 0 && i <= args) argv[i - 1] = text + at;
        else if (i > args && i <= args + vars) now[i - 1 - args] = text + at;
        else if (i > args + vars) path[i - 1 - args - vars] = text + at, long_path += length(text + at) + 1;
        at += length(text + at) + 1;
    }
    /* What the image and podman set stays, unless the workflow says otherwise. */
    ulong count = vars;
    for (ulong i = 0; i < old; i++) {
        int is_new = 1;
        for (ulong j = 0; j < vars && is_new; j++) is_new = !same_name(env[i], now[j]);
        if (is_new) now[count++] = env[i];
    }
    const char *search = value_of(now, "PATH=");
    if (!search) search = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin";
    if (dirs) {
        char *all = memory(long_path + length(search)), *p = all;
        memcpy(p, "PATH=", 5), p += 5;
        for (ulong i = 0; i < dirs; i++) {
            memcpy(p, path[i], length(path[i])), p += length(path[i]);
            *p++ = ':';
        }
        memcpy(p, search, length(search) + 1);
        ulong place = count;
        for (ulong i = 0; i < count; i++)
            if (same_name(now[i], "PATH=")) place = i;
        if (place == count) count++;
        now[place] = all;
        search = all + 5;
    }
    now[count] = 0;
    if (*directory && CALL3(SYS_chdir, directory, 0, 0) < 0) fail(126, "there is no directory ", directory, "");
    CALL3(SYS_setsid, 0, 0, 0);
    char digits[32];
    say(1, "\1");
    say(1, number(digits + sizeof digits, (ulong)CALL3(SYS_getpid, 0, 0, 0)));
    say(1, "\n");
    long nothing = CALL6(SYS_openat, AT_HERE, "/dev/null", 0, 0, 0, 0);
    if (nothing > 0) CALL3(SYS_dup3, nothing, 0, 0), CALL3(SYS_close, nothing, 0, 0);
    /* One pipe for both, so that their lines keep their order. */
    CALL3(SYS_dup3, 1, 2, 0);

    const char *name = argv[0];
    long why = -ENOENT;
    int has_slash = 0;
    for (const char *c = name; *c; c++) has_slash |= *c == '/';
    if (has_slash) {
        why = CALL3(SYS_execve, name, argv, now);
    } else if (*name) {
        char *place = memory(length(search) + length(name) + 2);
        for (const char *from = search;;) {
            ulong n = 0;
            while (from[n] && from[n] != ':') n++;
            memcpy(place, from, n);
            if (n) place[n] = '/';
            memcpy(place + n + (n > 0), name, length(name) + 1);
            long failed = CALL3(SYS_execve, place, argv, now);
            if (failed != -ENOENT && failed != -ENOTDIR) why = failed;
            if (failed == -E2BIG || !from[n]) break;
            from += n + 1;
        }
    }
    if (why == -ENOENT) fail(127, "", name, " is not in this container, or its interpreter is not");
    if (why == -E2BIG) fail(126, "the environment and the arguments are too large for ", name, "");
    if (why == -EACCES) fail(126, "", name, " may not be run");
    fail(126, "", name, " cannot be run here");
}

/* kill */

/* The session of a process, from /proc/PID/stat, or -1. */
static long session_of(const char *pid) {
    char path[64] = "/proc/", text[1024];
    ulong n = length(pid);
    if (n > 20) return -1;
    memcpy(path + 6, pid, n);
    memcpy(path + 6 + n, "/stat", 6);
    long fd = CALL6(SYS_openat, AT_HERE, path, 0, 0, 0, 0);
    if (fd < 0) return -1;
    long got = CALL3(SYS_read, fd, text, sizeof text - 1);
    CALL3(SYS_close, fd, 0, 0);
    if (got <= 0) return -1;
    text[got] = 0;
    /* The name is in brackets and can hold anything, also brackets. */
    char *after = 0;
    for (char *c = text; *c; c++)
        if (*c == ')') after = c;
    if (!after) return -1;
    /* Behind it: state, parent, group, session. */
    int blanks = 0;
    for (; *after && blanks < 4; after++) blanks += *after == ' ';
    long session = 0;
    for (; *after >= '0' && *after <= '9' && session < 100000000; after++) session = session * 10 + (*after - '0');
    return session;
}

static void end(long signal, long pid) {
    if (signal <= 0 || signal > 64 || pid <= 1) leave(2);
    CALL3(SYS_kill, -pid, signal, 0);
    if (signal != SIGKILL) return;
    /* Groups of their own, that a shell with job control made, are still in the session. */
    long all = CALL6(SYS_openat, AT_HERE, "/proc", 0, 0, 0, 0);
    char list[4096] __attribute__((aligned(8)));
    long got;
    while (all >= 0 && (got = CALL3(SYS_getdents64, all, list, sizeof list)) > 0) {
        for (long at = 0; at < got;) {
            u16 size;
            memcpy(&size, list + at + 16, 2);
            const char *name = list + at + 19;
            long found = parse(name);
            if (found > 1 && session_of(name) == pid) CALL3(SYS_kill, found, SIGKILL, 0);
            at += size;
        }
    }
}

/* relay */

struct look { int fd; short events, happened; };
struct place { u16 family; u8 port[2], address[4], rest[8]; };

static void pass(int a, int b) {
    static char data[65536];
    int from[2] = {a, b}, open[2] = {1, 1};
    while (open[0] || open[1]) {
        struct look looks[2] = {{open[0] ? a : -1, 1, 0}, {open[1] ? b : -1, 1, 0}};
        long ready = CALL6(SYS_ppoll, looks, 2, 0, 0, 0, 0);
        if (ready == -EINTR) continue;
        if (ready < 0) return;
        for (int i = 0; i < 2; i++) {
            if (!looks[i].happened) continue;
            long got = CALL3(SYS_read, from[i], data, sizeof data);
            if (got <= 0) {
                open[i] = 0;
                CALL3(SYS_shutdown, from[1 - i], 1, 0);
                continue;
            }
            for (long done = 0; done < got;) {
                long wrote = CALL3(SYS_write, from[1 - i], data + done, got - done);
                if (wrote == -EINTR) continue;
                if (wrote <= 0) return;
                done += wrote;
            }
        }
    }
}

/* Reads 10.89.0.3:5432. */
static int read_target(const char *s, struct place *to) {
    long parts[5] = {0};
    int at = 0, digits = 0;
    for (; *s; s++) {
        if (*s == (at < 3 ? '.' : ':') && at < 4 && digits) {
            at++;
            digits = 0;
        } else if (*s >= '0' && *s <= '9' && digits < 5) {
            parts[at] = parts[at] * 10 + (*s - '0');
            digits++;
        } else {
            return 0;
        }
    }
    if (at != 4 || !digits || parts[4] < 1 || parts[4] > 65535) return 0;
    for (int i = 0; i < 4; i++) {
        if (parts[i] > 255) return 0;
        to->address[i] = (u8)parts[i];
    }
    to->port[0] = (u8)(parts[4] >> 8);
    to->port[1] = (u8)parts[4];
    return 1;
}

static void relay(long port, const char *target) {
    struct { u16 family; char path[108]; } there = {1, {0}};
    struct place far = {2, {0}, {0}, {0}};
    int is_far = *target != '/';
    struct place here = {2, {(u8)(port >> 8), (u8)port}, {0}, {0}};
    if (port <= 0 || port > 65535 || length(target) >= sizeof there.path || (is_far && !read_target(target, &far))) leave(2);
    if (!is_far) memcpy(there.path, target, length(target) + 1);
    /* `localhost` is ::1 for many programs, so one socket for both kinds of addresses, where there are both. */
    struct { u16 family; u8 port[2], rest[24]; } wide = {10, {(u8)(port >> 8), (u8)port}, {0}};
    int yes = 1, no = 0;
    long listener = CALL3(SYS_socket, 10, 1 | 02000000, 0);
    if (listener >= 0) {
        CALL6(SYS_setsockopt, listener, 1, 2, &yes, sizeof yes, 0);
        CALL6(SYS_setsockopt, listener, 41, 26, &no, sizeof no, 0);
        if (CALL3(SYS_bind, listener, &wide, sizeof wide) < 0) CALL3(SYS_close, listener, 0, 0), listener = -1;
    }
    if (listener < 0) {
        listener = CALL3(SYS_socket, 2, 1 | 02000000, 0);
        CALL6(SYS_setsockopt, listener, 1, 2, &yes, sizeof yes, 0);
        if (CALL3(SYS_bind, listener, &here, sizeof here) < 0) leave(3);
    }
    if (CALL3(SYS_listen, listener, 64, 0) < 0) leave(3);
    /* Nobody waits for the children, and a side that hangs up is no reason to end. */
    ulong ignore[4] = {1, 0, 0, 0};
    CALL6(SYS_rt_sigaction, SIGCHLD, ignore, 0, 8, 0, 0);
    CALL6(SYS_rt_sigaction, 13, ignore, 0, 8, 0, 0);
    /* Whoever asked waits for the first process, and from here on the port answers. */
    if (CALL6(SYS_clone, SIGCHLD, 0, 0, 0, 0, 0) != 0) leave(0);
    CALL3(SYS_setsid, 0, 0, 0);
    for (int fd = 0; fd < 3; fd++) CALL3(SYS_close, fd, 0, 0);
    for (;;) {
        long one = CALL6(SYS_accept4, listener, 0, 0, 02000000, 0, 0);
        if (one < 0) {
            if (one != -EINTR) pause_ms(50);
            continue;
        }
        long child = CALL6(SYS_clone, SIGCHLD, 0, 0, 0, 0, 0);
        if (child == 0) {
            long other = CALL3(SYS_socket, is_far ? 2 : 1, 1 | 02000000, 0);
            CALL3(SYS_close, listener, 0, 0);
            long failed = is_far ? CALL3(SYS_connect, other, &far, sizeof far) : CALL3(SYS_connect, other, &there, sizeof there);
            if (other >= 0 && failed == 0) pass((int)one, (int)other);
            leave(0);
        }
        CALL3(SYS_close, one, 0, 0);
    }
}

__attribute__((used, noreturn)) void begin(long *stack) {
    long count = stack[0];
    char **args = (char **)(stack + 1), **env = args + count + 1;
    if (count == 2 && same(args[1], "init")) init();
    if (count == 2 && same(args[1], "exec")) run(env);
    if (count == 2 && same(args[1], "relay")) {
        static char line[256];
        ulong had = 0;
        for (long got = 1; got > 0 && had < sizeof line - 1 && (!had || line[had - 1] != '\n'); had += got > 0 ? (ulong)got : 0)
            got = CALL3(SYS_read, 0, line + had, sizeof line - 1 - had);
        if (!had || line[had - 1] != '\n') leave(2);
        line[had - 1] = 0;
        char *target = line;
        while (*target && *target != ' ') target++;
        if (!*target) leave(2);
        *target++ = 0;
        relay(parse(line), target);
    }
    if (count == 4 && same(args[1], "kill")) {
        end(parse(args[2]), parse(args[3]));
        leave(0);
    }
    leave(2);
}
