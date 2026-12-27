// Runs a program and counts the CPU cycles and instructions of it and of everything it starts.
//
//   cycles FIFO PROGRAM [ARGUMENT...]
//
// Every line that somebody writes to FIFO is the name of a file, and the counts so far are written
// there as JSON. Only what runs in user space is counted: more is not allowed to an ordinary user.
// Without permission or counters it says so in the JSON and runs the program all the same.
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/perf_event.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <unistd.h>

static const struct { const char *name; uint64_t config; } EVENTS[] = {
    {"cycles", PERF_COUNT_HW_CPU_CYCLES},
    {"instructions", PERF_COUNT_HW_INSTRUCTIONS},
};
enum { COUNT = sizeof EVENTS / sizeof *EVENTS };

static pid_t child;
static void pass_on(int signal) { if (child > 0) kill(child, signal); }

int main(int argc, char **argv) {
    if (argc < 3) return fprintf(stderr, "usage: cycles FIFO PROGRAM...\n"), 2;
    // On hybrid processors each kind of core has its own counters. PMU_TYPE names the one to use.
    uint64_t pmu = getenv("PMU_TYPE") ? strtoull(getenv("PMU_TYPE"), NULL, 10) : 0;
    int go[2], fds[COUNT], why = 0;
    if (pipe2(go, O_CLOEXEC)) return 1;
    child = fork();
    if (child < 0) return 1;
    if (child == 0) {
        char byte;
        close(go[1]);
        if (read(go[0], &byte, 1) != 1) _exit(1);
        execvp(argv[2], argv + 2);
        perror(argv[2]);
        _exit(127);
    }
    signal(SIGTERM, pass_on);
    signal(SIGINT, pass_on);
    for (int i = 0; i < COUNT; i++) {
        struct perf_event_attr attr = {.type = PERF_TYPE_HARDWARE, .size = sizeof attr, .config = EVENTS[i].config | pmu << 32,
            .inherit = 1, .exclude_kernel = 1, .exclude_hv = 1, .disabled = 1, .enable_on_exec = 1,
            .read_format = PERF_FORMAT_TOTAL_TIME_ENABLED | PERF_FORMAT_TOTAL_TIME_RUNNING};
        fds[i] = syscall(SYS_perf_event_open, &attr, child, -1, -1, PERF_FLAG_FD_CLOEXEC);
        if (fds[i] < 0) why = errno;
    }
    if (write(go[1], "x", 1) != 1) return 1;
    unlink(argv[1]);
    if (mkfifo(argv[1], 0600)) return perror(argv[1]), 1;
    // A second process answers, so that this one can wait for the program.
    pid_t reader = fork();
    if (reader == 0) {
        for (;;) {
            FILE *in = fopen(argv[1], "r");
            char path[4096];
            while (in && fgets(path, sizeof path, in)) {
                path[strcspn(path, "\n")] = 0;
                char part[4200];
                snprintf(part, sizeof part, "%s.part", path);
                FILE *out = fopen(part, "w");
                if (!out) continue;
                fprintf(out, "{\"error\": %d", why);
                for (int i = 0; i < COUNT; i++) {
                    uint64_t v[3];
                    if (fds[i] >= 0 && read(fds[i], v, sizeof v) == sizeof v)
                        fprintf(out, ", \"%s\": %llu, \"%s_enabled\": %llu, \"%s_running\": %llu", EVENTS[i].name, (unsigned long long)v[0],
                            EVENTS[i].name, (unsigned long long)v[1], EVENTS[i].name, (unsigned long long)v[2]);
                }
                fprintf(out, "}\n");
                fclose(out);
                rename(part, path);
            }
            if (in) fclose(in);
        }
    }
    int status;
    while (waitpid(child, &status, 0) < 0 && errno == EINTR) {}
    kill(reader, SIGKILL);
    return WIFEXITED(status) ? WEXITSTATUS(status) : 128 + WTERMSIG(status);
}
