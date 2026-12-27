/* The number of a user by name, from wherever this machine keeps its users. */
#include <errno.h>
#include <pwd.h>
#include <stdint.h>
#include <stdlib.h>

/* 0 and *uid, or ENOENT if there is no such user, or another error number. `name` ends with a zero byte. */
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
