/* The web interface in the binary. scripts/pack-web makes the table; bs.assets reads it through these functions.
   Every argument is checked here, so no caller can read outside a file. */
#include <stddef.h>
#include <stdint.h>
#include <string.h>

struct web_form {
  const unsigned char *bytes;
  uint64_t len;
  const char *hash; /* the start of the SHA-256 of these bytes */
};

struct web_file {
  const char *path;
  const char *type;
  uint8_t immutable;
  struct web_form forms[3]; /* plain, gzip, brotli; no bytes when that form is not there */
};

struct web_early {
  const char *name;
  const char *links;
};

#if !__has_include("web.inc")
#error "server/generated/web.inc is missing. Run scripts/pack-web, or scripts/pack-web --empty without the web interface."
#endif
#include "web.inc"

#if !__has_include("installer.inc")
#error "server/generated/installer.inc is missing. Run scripts/pack-installer."
#endif
#include "installer.inc"

#define WEB_COUNT (sizeof web_files / sizeof web_files[0])

/* The number of the file with this path, or the number of files if there is none. The table is sorted by path. */
uint64_t bs_web_find(const uint8_t *path, size_t len) {
  size_t low = 0, high = WEB_COUNT;
  while (low < high) {
    size_t middle = low + (high - low) / 2;
    size_t other = strlen(web_files[middle].path);
    int order = len == 0 ? 0 : memcmp(path, web_files[middle].path, len < other ? len : other);
    if (order == 0 && len == other) return middle;
    if (order > 0 || (order == 0 && len > other)) low = middle + 1;
    else high = middle;
  }
  return WEB_COUNT;
}

uint64_t bs_web_count(void) { return WEB_COUNT; }

uint8_t bs_web_immutable(uint64_t file) { return file < WEB_COUNT && web_files[file].immutable; }

/* The length of a form, or 0 if the file does not have it. */
uint64_t bs_web_len(uint64_t file, uint64_t form) {
  return file < WEB_COUNT && form < 3 ? web_files[file].forms[form].len : 0;
}

static uint64_t copy(const void *from, uint64_t len, uint64_t at, uint8_t *out, size_t room) {
  if (at >= len || room == 0) return 0;
  uint64_t n = len - at < room ? len - at : room;
  memcpy(out, (const unsigned char *)from + at, n);
  return n;
}

/* Copies bytes of a form from `at` on, and returns how many. 0 at the end. */
uint64_t bs_web_read(uint64_t file, uint64_t form, uint64_t at, uint8_t *out, size_t room) {
  if (file >= WEB_COUNT || form >= 3 || !web_files[file].forms[form].bytes) return 0;
  return copy(web_files[file].forms[form].bytes, web_files[file].forms[form].len, at, out, room);
}

/* Copies the path (0) or content type (1) of a file, and returns its length. */
uint64_t bs_web_text(uint64_t file, uint64_t field, uint8_t *out, size_t room) {
  if (file >= WEB_COUNT) return 0;
  const char *text = field == 0 ? web_files[file].path : field == 1 ? web_files[file].type : "";
  return copy(text, strlen(text), 0, out, room);
}

/* Copies the hash of a form, and returns its length: 0 if the file does not have the form. */
uint64_t bs_web_hash(uint64_t file, uint64_t form, uint8_t *out, size_t room) {
  if (file >= WEB_COUNT || form >= 3) return 0;
  const char *hash = web_files[file].forms[form].hash;
  return copy(hash, strlen(hash), 0, out, room);
}

/* The byte length of the embedded install.sh. */
uint64_t bs_web_installer_len(void) { return installer_len; }

/* Copies bytes of the embedded install.sh from `at` on, and returns how many. 0 at the end. */
uint64_t bs_web_installer_read(uint64_t at, uint8_t *out, size_t room) {
  return copy(installer_bytes, installer_len, at, out, room);
}

#define WEB_EARLY_COUNT (sizeof web_early / sizeof web_early[0])

/* Copies pre-formatted Link preload entries for a route group, or returns 0 when unknown. */
uint64_t bs_web_early(const uint8_t *name, size_t len, uint8_t *out, size_t room) {
  for (size_t i = 0; i < WEB_EARLY_COUNT; i++) {
    if (!web_early[i].name) continue;
    if (strlen(web_early[i].name) == len && (len == 0 || memcmp(web_early[i].name, name, len) == 0)) {
      return copy(web_early[i].links, strlen(web_early[i].links), 0, out, room);
    }
  }
  return 0;
}
