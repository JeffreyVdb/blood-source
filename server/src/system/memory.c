/* How the C library keeps memory for the server. */
#include <malloc.h>
#include <stdint.h>

/* Gives every larger piece back to the system as soon as it is free. By itself, the library learns from
 * each one that was freed, and soon keeps pieces of up to 32 MiB for later: every thread its own, so
 * that a few large answers stay in memory as often as there are workers. Returns 1 if that worked. */
int32_t bs_system_return_memory(uint64_t from) {
    return mallopt(M_MMAP_THRESHOLD, (int)from);
}
