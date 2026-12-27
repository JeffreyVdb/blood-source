/* What bs.link and bs.cli need of the system and Blood does not offer. */
#include <errno.h>
#include <pwd.h>
#include <stdint.h>
#include <stdlib.h>
#include <sys/resource.h>

/* The number of a user by name, from wherever this machine keeps its users: 0 and *uid, or ENOENT if there is no such user, or another error number. `name` ends with a zero byte. */
int32_t bs_link_user(const char *name, uint32_t *uid) {
  size_t size = 1024;
  for (;;) {
    char *buffer = malloc(size);
    struct passwd entry, *found = NULL;
    int error;
    if (!buffer) return ENOMEM;
    error = getpwnam_r(name, &entry, buffer, size, &found);
    if (error == 0 && found) *uid = (uint32_t)found->pw_uid;
    free(buffer);
    if (error == ERANGE && size < 1 << 20) {
      size *= 4;
      continue;
    }
    if (error == EINTR) continue;
    return error ? error : found ? 0 : ENOENT;
  }
}

/* Lets this process have as many files open as the system allows it, but no more than `most`, and answers how
 * many that is now. The usual limit of 1024 is there for old programs that use select(). */
uint64_t bs_link_open_files(uint64_t most) {
  struct rlimit limit;
  if (getrlimit(RLIMIT_NOFILE, &limit) != 0) return 1024;
  if (limit.rlim_cur < most && limit.rlim_cur < limit.rlim_max) {
    struct rlimit wanted = limit;
    wanted.rlim_cur = limit.rlim_max < most ? limit.rlim_max : most;
    if (setrlimit(RLIMIT_NOFILE, &wanted) == 0) limit = wanted;
  }
  return limit.rlim_cur;
}
