"""Stops a program at one of its calls that change files, for tests that go through all of them one after another."""

import shutil
import subprocess
from pathlib import Path

SHIM = r"""
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdarg.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>

/* Counts the calls that change files. Before call number SHIM_AT it kills the process, or with
 * SHIM_FAIL that call fails and does nothing. */
static atomic_long calls;
/* Only the first process of SHIM_PROGRAM is stopped, and nothing that it starts, such as Git, which inherits this library. */
static pid_t meant;
static int is_program(const char *link) {
    char path[4096];
    ssize_t n = readlink(link, path, sizeof(path) - 1);
    if (n < 0) return 0;
    path[n] = 0;
    return !strcmp(path, getenv("SHIM_PROGRAM"));
}
__attribute__((constructor)) static void look(void) {
    char parent[64];
    snprintf(parent, sizeof(parent), "/proc/%d/exe", (int)getppid());
    if (is_program("/proc/self/exe") && !is_program(parent)) meant = getpid();
}
static int stop(void) {
    if (getpid() != meant || atomic_fetch_add(&calls, 1) + 1 != atol(getenv("SHIM_AT"))) return 0;
    if (!getenv("SHIM_FAIL")) kill(getpid(), SIGKILL);
    /* A call can fail without the command failing. Do not count this write. */
    static const char hit[] = "SHIM_HIT\n";
    syscall(SYS_write, STDERR_FILENO, hit, sizeof(hit) - 1);
    errno = EIO;
    return 1;
}
#define REAL(name) ((__typeof__(&name))dlsym(RTLD_NEXT, #name))
#define WRAP(type, name, args, pass) type name args { return stop() ? -1 : REAL(name) pass; }
WRAP(int, mkdir, (const char *p, mode_t m), (p, m))
WRAP(int, mkdirat, (int d, const char *p, mode_t m), (d, p, m))
WRAP(int, rename, (const char *a, const char *b), (a, b))
WRAP(int, link, (const char *a, const char *b), (a, b))
WRAP(int, linkat, (int d, const char *a, int e, const char *b, int f), (d, a, e, b, f))
WRAP(int, renameat, (int d, const char *a, int e, const char *b), (d, a, e, b))
WRAP(int, unlink, (const char *p), (p))
WRAP(int, unlinkat, (int d, const char *p, int f), (d, p, f))
WRAP(int, fsync, (int fd), (fd))
WRAP(int, fdatasync, (int fd), (fd))
WRAP(int, ftruncate, (int fd, off_t n), (fd, n))
WRAP(int, ftruncate64, (int fd, off64_t n), (fd, n))
WRAP(ssize_t, write, (int fd, const void *b, size_t n), (fd, b, n))
WRAP(ssize_t, pwrite, (int fd, const void *b, size_t n, off_t at), (fd, b, n, at))
WRAP(ssize_t, pwrite64, (int fd, const void *b, size_t n, off64_t at), (fd, b, n, at))
#define MODE(flags) mode_t m = 0; if (flags & O_CREAT) { va_list l; va_start(l, flags); m = va_arg(l, mode_t); va_end(l); if (stop()) return -1; }
int open(const char *p, int flags, ...) { MODE(flags) return REAL(open)(p, flags, m); }
int open64(const char *p, int flags, ...) { MODE(flags) return REAL(open64)(p, flags, m); }
int openat(int d, const char *p, int flags, ...) { MODE(flags) return REAL(openat)(d, p, flags, m); }
"""

# What the program says when a call was made to fail.
HIT = "SHIM_HIT"


def build(top):
    """The library that stops a program, in the directory `top`. `None` without a C compiler."""
    compiler = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
    if not compiler:
        return None
    source, library = Path(top) / "shim.c", Path(top) / "shim.so"
    source.write_text(SHIM)
    subprocess.run([compiler, "-O1", "-shared", "-fPIC", "-o", str(library), str(source), "-ldl"], check=True)
    return str(library)


def at(library, program, n, fail=False):
    """The environment in which `program` is killed before call number `n`, or in which that call fails."""
    return {"LD_PRELOAD": library, "SHIM_PROGRAM": str(Path(program).resolve()), "SHIM_AT": str(n), **({"SHIM_FAIL": "1"} if fail else {})}
