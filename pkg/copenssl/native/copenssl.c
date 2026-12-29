/* The OpenSSL of the system, loaded with dlopen, behind few and coarse calls.
 *
 * What this file promises:
 *  - Nothing links to OpenSSL. Without it, every call fails with COS_MISSING
 *    and says what is needed.
 *  - Every result of OpenSSL is compared with the one value that its manual
 *    calls success. Functions here start out as failed, and a check that
 *    could not be made is a failure like any other.
 *  - A connection has one time limit for everything, name lookup included.
 *  - OpenSSL never touches a socket: it reads and writes memory, and this
 *    file sends with MSG_NOSIGNAL. So there is no SIGPIPE.
 */
#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif

#include "openssl_api.h"

#include <arpa/inet.h>
#include <dlfcn.h>
#include <errno.h>
#include <limits.h>
#include <netdb.h>
#include <netinet/in.h>
#include <poll.h>
#include <pthread.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>

/* copenssl/error.blood has the same list. */
enum {
    COS_OK = 0,
    COS_MISSING = 1,     /* OpenSSL cannot be loaded */
    COS_USAGE = 2,       /* the call was used wrongly */
    COS_FAILED = 3,      /* OpenSSL or the system refused, for want of memory for example */
    COS_BUSY = 4,        /* too many others are at it */
    COS_KEY = 5,         /* the key is unusable */
    COS_SIGNATURE = 6,   /* the signature does not belong to the data and the key */
    COS_LOOKUP = 7,      /* the host name has no address */
    COS_CONNECT = 8,     /* no address of the host accepts the connection */
    COS_CERTIFICATE = 9, /* the server did not prove who it is */
    COS_TIMEOUT = 10,
    COS_TLS = 11,        /* TLS failed for another reason */
    COS_CUT = 12,        /* the connection ended in the middle */
    COS_CA_FILE = 13     /* the file with certificate authorities is unusable */
};

#define MESSAGE_SIZE 512
#define BLOCK 16384
#define MAX_HOST 253
/* Lookups that nobody waits for any more keep running until the resolver gives up. So whoever can make the
 * server ask for slow names could use them all up. Names that the program asks for by itself have places of
 * their own, and of the others each owner gets only some. */
#define MAX_LOOKUPS 16
#define MAX_FOR_OWNERS 24
#define MAX_OF_ONE 4

/* The last failure of this thread, in words. */
static _Thread_local char last[MESSAGE_SIZE];

static int fail_with(int code, const char *message) {
    snprintf(last, sizeof last, "%s", message);
    return code;
}

static int fail_errno(int code, const char *what, int error) {
    char buffer[128];
    snprintf(last, sizeof last, "%s: %s", what, strerror_r(error, buffer, sizeof buffer));
    return code;
}

int64_t cos_last_error(uint8_t *out, size_t cap) {
    size_t len = strlen(last);
    if (len > cap) len = cap;
    memcpy(out, last, len);
    return (int64_t)len;
}

/* ---- loading ----------------------------------------------------------- */

#define POINTER(result, name, arguments) result(*name) arguments;
static struct {
    CRYPTO_FUNCTIONS(POINTER)
    SSL_FUNCTIONS(POINTER)
} api;
#undef POINTER

/* The versions we know, newest first. Libraries of two versions never mix, because each libssl
 * asks for the libcrypto of its own version. */
#ifndef COPENSSL_VERSIONS
#define COPENSSL_VERSIONS "4", "3"
#endif

static pthread_once_t load_once = PTHREAD_ONCE_INIT;
static int load_code = COS_MISSING;
static char load_message[MESSAGE_SIZE];

static pthread_mutex_t gate_lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t gate_free;
static unsigned gate_running;
/* How many wait: [1] those that go first, [0] the others. */
static unsigned gate_waiting[2];
/* Places before the gate, see cos_enter. */
static unsigned gate_places[2];
static unsigned lookups_running;
static int64_t lookup_owners[MAX_FOR_OWNERS]; /* 0 is a free place */

static int find(void *library, const char *name, void *slot) {
    void *found = dlsym(library, name);
    if (!found) {
        snprintf(load_message, sizeof load_message, "the function %s is missing", name);
        return 0;
    }
    memcpy(slot, &found, sizeof found);
    return 1;
}

static int load_version(const char *version) {
    char name[32];
    const char *why;
    snprintf(name, sizeof name, "libssl.so.%s", version);
    void *ssl = dlopen(name, RTLD_NOW | RTLD_LOCAL);
    if (!ssl) {
        why = dlerror();
        snprintf(load_message, sizeof load_message, "%s", why ? why : name);
        return 0;
    }
    snprintf(name, sizeof name, "libcrypto.so.%s", version);
    void *crypto = dlopen(name, RTLD_NOW | RTLD_LOCAL);
    if (!crypto) {
        why = dlerror();
        snprintf(load_message, sizeof load_message, "%s", why ? why : name);
        return 0;
    }
#define FIND_CRYPTO(result, name, arguments) if (!find(crypto, #name, &api.name)) return 0;
#define FIND_SSL(result, name, arguments) if (!find(ssl, #name, &api.name)) return 0;
    CRYPTO_FUNCTIONS(FIND_CRYPTO)
    SSL_FUNCTIONS(FIND_SSL)
#undef FIND_CRYPTO
#undef FIND_SSL
    if (api.OPENSSL_version_major() < 3) {
        snprintf(load_message, sizeof load_message, "it is %s", api.OpenSSL_version(API_OPENSSL_VERSION));
        return 0;
    }
    /* Without this, OpenSSL 3 frees its tables when the process exits, while threads may still
     * be using them. Newer ones no longer do that. */
    if (api.OPENSSL_init_crypto(API_INIT_NO_ATEXIT, NULL) != 1) {
        snprintf(load_message, sizeof load_message, "it does not start");
        return 0;
    }
    return 1;
}

static void load(void) {
    static const char *const versions[] = {COPENSSL_VERSIONS};
    char reasons[MESSAGE_SIZE] = "";
    pthread_condattr_t attr;
    pthread_condattr_init(&attr);
    pthread_condattr_setclock(&attr, CLOCK_MONOTONIC);
    pthread_cond_init(&gate_free, &attr);
    pthread_condattr_destroy(&attr);
    for (size_t i = 0; i < sizeof versions / sizeof *versions; i++) {
        if (load_version(versions[i])) {
            load_code = COS_OK;
            return;
        }
        size_t used = strlen(reasons);
        snprintf(reasons + used, sizeof reasons - used, "%sversion %s: %.150s", used ? "; " : "", versions[i], load_message);
    }
    snprintf(load_message, sizeof load_message, "OpenSSL 3.0 or newer (libssl and libcrypto) cannot be loaded (%.380s)", reasons);
}

int32_t cos_load(void) {
    pthread_once(&load_once, load);
    return load_code == COS_OK ? COS_OK : fail_with(load_code, load_message);
}

/* Such as "OpenSSL 3.0.13 30 Jan 2024". */
int64_t cos_version(uint8_t *out, size_t cap) {
    if (cos_load() != COS_OK) return -1;
    const char *text = api.OpenSSL_version(API_OPENSSL_VERSION);
    size_t len = strlen(text);
    if (len > cap) len = cap;
    memcpy(out, text, len);
    return (int64_t)len;
}

/* ---- what OpenSSL says ------------------------------------------------- */

/* The newest error of OpenSSL in words, and an empty queue afterwards. */
static int fail_openssl(int code, const char *what) {
    unsigned long error = api.ERR_peek_last_error();
    char buffer[256] = "no reason given";
    const char *reason = error ? api.ERR_reason_error_string(error) : NULL;
    if (!reason) {
        if (error) api.ERR_error_string_n(error, buffer, sizeof buffer);
        reason = buffer;
    }
    snprintf(last, sizeof last, "%s: %s", what, reason);
    api.ERR_clear_error();
    return code;
}

/* ---- time -------------------------------------------------------------- */

static int64_t now_ms(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (int64_t)t.tv_sec * 1000 + t.tv_nsec / 1000000;
}

static struct timespec at_ms(int64_t ms) {
    struct timespec t = {.tv_sec = (time_t)(ms / 1000), .tv_nsec = (long)(ms % 1000) * 1000000};
    return t;
}

/* ---- random values and hashes ------------------------------------------ */

int32_t cos_random(uint8_t *out, size_t len) {
    int code = cos_load();
    if (code != COS_OK) return code;
    if (len > INT_MAX) return fail_with(COS_USAGE, "too many random bytes at once");
    if (len == 0) return COS_OK;
    api.ERR_clear_error();
    /* 0 and -1 are failures. */
    if (api.RAND_bytes(out, (int)len) != 1) return fail_openssl(COS_FAILED, "no random bytes");
    return COS_OK;
}

int32_t cos_sha256(const uint8_t *data, size_t len, uint8_t *out, size_t cap) {
    int code = cos_load();
    unsigned int written = 0;
    if (code != COS_OK) return code;
    if (cap != 32) return fail_with(COS_USAGE, "SHA-256 has 32 bytes");
    api.ERR_clear_error();
    if (api.EVP_Digest(data, len, out, &written, api.EVP_sha256(), NULL) != 1 || written != 32)
        return fail_openssl(COS_FAILED, "SHA-256 failed");
    return COS_OK;
}

int32_t cos_sha512(const uint8_t *data, size_t len, uint8_t *out, size_t cap) {
    int code = cos_load();
    unsigned int written = 0;
    if (code != COS_OK) return code;
    if (cap != 64) return fail_with(COS_USAGE, "SHA-512 has 64 bytes");
    api.ERR_clear_error();
    if (api.EVP_Digest(data, len, out, &written, api.EVP_sha512(), NULL) != 1 || written != 64)
        return fail_openssl(COS_FAILED, "SHA-512 failed");
    return COS_OK;
}

int32_t cos_sha256_open(uint64_t *handle) {
    *handle = 0;
    int code = cos_load();
    if (code != COS_OK) return code;
    api.ERR_clear_error();
    EVP_MD_CTX *ctx = api.EVP_MD_CTX_new();
    if (!ctx) return fail_openssl(COS_FAILED, "cannot start SHA-256");
    if (api.EVP_DigestInit_ex(ctx, api.EVP_sha256(), NULL) != 1) {
        api.EVP_MD_CTX_free(ctx);
        return fail_openssl(COS_FAILED, "cannot start SHA-256");
    }
    *handle = (uint64_t)(uintptr_t)ctx;
    return COS_OK;
}

int32_t cos_sha256_update(uint64_t handle, const uint8_t *data, size_t len) {
    EVP_MD_CTX *ctx = (EVP_MD_CTX *)(uintptr_t)handle;
    if (!ctx) return fail_with(COS_USAGE, "the SHA-256 hash is closed");
    if (len == 0) return COS_OK;
    api.ERR_clear_error();
    if (api.EVP_DigestUpdate(ctx, data, len) != 1) return fail_openssl(COS_FAILED, "SHA-256 update failed");
    return COS_OK;
}

int32_t cos_sha256_finish(uint64_t handle, uint8_t *out, size_t cap) {
    EVP_MD_CTX *ctx = (EVP_MD_CTX *)(uintptr_t)handle;
    unsigned int written = 0;
    if (!ctx) return fail_with(COS_USAGE, "the SHA-256 hash is closed");
    if (cap != 32) return fail_with(COS_USAGE, "SHA-256 has 32 bytes");
    api.ERR_clear_error();
    if (api.EVP_DigestFinal_ex(ctx, out, &written) != 1 || written != 32)
        return fail_openssl(COS_FAILED, "SHA-256 failed");
    return COS_OK;
}

void cos_sha256_close(uint64_t handle) {
    EVP_MD_CTX *ctx = (EVP_MD_CTX *)(uintptr_t)handle;
    if (!ctx) return;
    api.EVP_MD_CTX_free(ctx);
    api.ERR_clear_error();
}

/* HMAC with SHA-256, or with SHA-1 for receivers that know nothing newer. */
int32_t cos_hmac(int32_t sha1, const uint8_t *key, size_t key_len, const uint8_t *data, size_t len, uint8_t *out, size_t cap) {
    int code = cos_load();
    size_t written = 0, size = sha1 ? 20 : 32;
    if (code != COS_OK) return code;
    if (cap != size) return fail_with(COS_USAGE, "there is not the right space for the HMAC");
    api.ERR_clear_error();
    if (!api.EVP_Q_mac(NULL, "HMAC", NULL, sha1 ? "SHA1" : "SHA256", NULL, key_len ? key : (const uint8_t *)"", key_len, data, len, out, cap, &written) ||
        written != size)
        return fail_openssl(COS_FAILED, "HMAC failed");
    return COS_OK;
}

enum { GCM_NONCE = 12, GCM_TAG = 16 };

/* AES-256-GCM. `extra` is protected but not hidden. Sealing appends the tag to `out`. Opening takes it
 * from the end of `data`, and leaves nothing in `out` if it does not fit. */
int32_t cos_gcm(int32_t seal, const uint8_t *key, size_t key_len, const uint8_t *nonce, size_t nonce_len, const uint8_t *extra,
                size_t extra_len, const uint8_t *data, size_t len, uint8_t *out, size_t cap) {
    uint8_t tag[GCM_TAG], end[GCM_TAG];
    int part = 0, last_part = 0;
    int code = cos_load();
    if (code != COS_OK) return code;
    if (key_len != 32 || nonce_len != GCM_NONCE) return fail_with(COS_USAGE, "AES-256-GCM has a key of 32 bytes and a nonce of 12");
    if (len > INT_MAX - GCM_TAG || extra_len > INT_MAX) return fail_with(COS_USAGE, "too much to encrypt at once");
    if (!seal && len < GCM_TAG) return fail_with(COS_SIGNATURE, "what is encrypted was cut");
    size_t size = seal ? len : len - GCM_TAG;
    if (cap != (seal ? size + GCM_TAG : size)) return fail_with(COS_USAGE, "there is not the right space for the result");
    EVP_CIPHER_CTX *ctx = api.EVP_CIPHER_CTX_new();
    if (!ctx) return fail_openssl(COS_FAILED, "cannot encrypt");
    api.ERR_clear_error();
    code = COS_FAILED;
    /* The usual length of a nonce is 12. */
    if (api.EVP_CipherInit_ex(ctx, api.EVP_aes_256_gcm(), NULL, key, nonce, seal ? 1 : 0) != 1) goto done;
    if (!seal) {
        memcpy(tag, data + size, GCM_TAG);
        if (api.EVP_CIPHER_CTX_ctrl(ctx, API_CTRL_AEAD_SET_TAG, GCM_TAG, tag) != 1) goto done;
    }
    if (extra_len && api.EVP_CipherUpdate(ctx, NULL, &part, extra, (int)extra_len) != 1) goto done;
    part = 0;
    if (size && api.EVP_CipherUpdate(ctx, out, &part, data, (int)size) != 1) goto done;
    if (part != (int)size) goto done;
    if (api.EVP_CipherFinal_ex(ctx, end, &last_part) != 1) {
        if (!seal) code = COS_SIGNATURE;
        goto done;
    }
    if (last_part != 0) goto done;
    if (seal && api.EVP_CIPHER_CTX_ctrl(ctx, API_CTRL_AEAD_GET_TAG, GCM_TAG, out + size) != 1) goto done;
    code = COS_OK;
done:
    if (code != COS_OK && cap) memset(out, 0, cap);
    if (code == COS_SIGNATURE) fail_with(code, "this was not encrypted with this key, or was changed");
    if (code == COS_FAILED) fail_openssl(code, "AES-256-GCM failed");
    api.ERR_clear_error();
    api.EVP_CIPHER_CTX_free(ctx);
    return code;
}

/* 1 when both are the same. The time it takes says nothing about where they differ. */
int32_t cos_equal(const uint8_t *a, size_t a_len, const uint8_t *b, size_t b_len) {
    if (cos_load() != COS_OK || a_len != b_len) return 0;
    if (a_len == 0) return 1;
    return api.CRYPTO_memcmp(a, b, a_len) == 0;
}

/* 1 if there was a place among the `most` of its kind. Give it back with cos_leave. */
int32_t cos_enter(int32_t first, uint32_t most) {
    int kind = first ? 1 : 0;
    pthread_mutex_lock(&gate_lock);
    int fits = gate_places[kind] < most;
    if (fits) gate_places[kind]++;
    pthread_mutex_unlock(&gate_lock);
    return fits;
}

void cos_leave(int32_t first) {
    int kind = first ? 1 : 0;
    pthread_mutex_lock(&gate_lock);
    if (gate_places[kind]) gate_places[kind]--;
    pthread_mutex_unlock(&gate_lock);
}

/* The same decision on arrival and after every wake-up. */
int32_t cos_may_run(uint32_t running, uint32_t at_once, int32_t first, uint32_t waiting_first) {
    return running < at_once && (first || !waiting_first);
}

/* Runs at most `at_once` of these at the same time in the whole process. Others wait for up to
 * `wait_ms` and then get COS_BUSY. Nobody gets a turn while one waits that goes `first`. */
int32_t cos_scrypt(const uint8_t *password, size_t password_len, const uint8_t *salt, size_t salt_len, uint64_t n,
                   uint64_t r, uint64_t p, uint32_t at_once, uint32_t wait_ms, int32_t first,
                   uint8_t *out, size_t out_len) {
    int code = cos_load();
    if (code != COS_OK) return code;
    if (n < 2 || (n & (n - 1)) != 0 || n > 1u << 24 || r < 1 || r > 64 || p < 1 || p > 64 || out_len == 0)
        return fail_with(COS_USAGE, "these parameters of scrypt are not allowed");
    struct timespec until = at_ms(now_ms() + wait_ms);
    int waited = 0, kind = first ? 1 : 0;
    pthread_mutex_lock(&gate_lock);
    int mine = cos_may_run(gate_running, at_once, kind, gate_waiting[1]);
    if (!mine) {
        gate_waiting[kind]++;
        while (!mine && waited != ETIMEDOUT) {
            waited = pthread_cond_timedwait(&gate_free, &gate_lock, &until);
            mine = cos_may_run(gate_running, at_once, kind, gate_waiting[1]);
        }
        gate_waiting[kind]--;
        /* The last one that goes first gave up or goes, so others may have been waiting for that. */
        if (kind && !gate_waiting[1]) pthread_cond_broadcast(&gate_free);
    }
    if (mine) gate_running++;
    pthread_mutex_unlock(&gate_lock);
    if (!mine) return fail_with(COS_BUSY, "too many passwords are being checked");
    /* What it needs, as RFC 7914 describes it, and a little for OpenSSL. Its default allows 32 MB. */
    uint64_t memory = 128 * r * (n + p + 2) + 65536;
    api.ERR_clear_error();
    int done = api.EVP_PBE_scrypt((const char *)password, password_len, salt, salt_len, n, r, p, memory, out, out_len);
    pthread_mutex_lock(&gate_lock);
    gate_running--;
    pthread_cond_broadcast(&gate_free);
    pthread_mutex_unlock(&gate_lock);
    return done == 1 ? COS_OK : fail_openssl(COS_FAILED, "scrypt failed");
}

/* ---- signatures -------------------------------------------------------- */

enum { MIN_RSA_BITS = 2048, MAX_RSA_BITS = 8192, MAX_EXPONENT = 8 };

/* COS_OK only if OpenSSL says 1. `padding` is 0 for keys that are not RSA. */
static int verify(EVP_PKEY *key, const char *digest, int padding, const uint8_t *data, size_t len, const uint8_t *signature,
                  size_t signature_len) {
    EVP_MD_CTX *ctx = api.EVP_MD_CTX_new();
    EVP_PKEY_CTX *options = NULL; /* belongs to ctx */
    int code = COS_FAILED;
    if (!ctx) return fail_openssl(COS_FAILED, "cannot check a signature");
    if (api.EVP_DigestVerifyInit_ex(ctx, &options, digest, NULL, NULL, key, NULL) != 1) goto out;
    /* These return 0 or less for failure. */
    if (padding && api.EVP_PKEY_CTX_set_rsa_padding(options, padding) <= 0) goto out;
    if (padding == API_RSA_PKCS1_PSS_PADDING &&
        (api.EVP_PKEY_CTX_set_rsa_pss_saltlen(options, API_RSA_PSS_SALTLEN_DIGEST) <= 0 ||
         api.EVP_PKEY_CTX_set_rsa_mgf1_md_name(options, digest, NULL) <= 0))
        goto out;
    /* 1 is a good signature. 0 is a bad one, and anything else an error, often for the same reason. */
    code = api.EVP_DigestVerify(ctx, signature, signature_len, data, len) == 1 ? COS_OK : COS_SIGNATURE;
out:
    if (code == COS_SIGNATURE) fail_with(code, "the signature is not valid");
    if (code == COS_FAILED) fail_openssl(code, "cannot check a signature");
    api.ERR_clear_error();
    api.EVP_MD_CTX_free(ctx);
    return code;
}

/* A key from its parts, or NULL. */
static EVP_PKEY *make_key(const char *type, OSSL_PARAM *parts) {
    EVP_PKEY *key = NULL;
    EVP_PKEY_CTX *ctx = api.EVP_PKEY_CTX_new_from_name(NULL, type, NULL);
    if (ctx && api.EVP_PKEY_fromdata_init(ctx) == 1 && api.EVP_PKEY_fromdata(ctx, &key, API_PKEY_PUBLIC_KEY, parts) != 1) {
        api.EVP_PKEY_free(key);
        key = NULL;
    }
    api.EVP_PKEY_CTX_free(ctx);
    return key;
}

static void drop_zeros(const uint8_t **at, size_t *len) {
    while (*len > 0 && **at == 0) {
        (*at)++;
        (*len)--;
    }
}

/* The parameter `name` for a number with its highest byte first. `space` holds it as OpenSSL
 * wants it, in the byte order of the machine. */
static int number(OSSL_PARAM *out, const char *name, const uint8_t *big, size_t len, uint8_t *space) {
    BIGNUM *value = api.BN_bin2bn(big, (int)len, NULL);
    int written = value ? api.BN_bn2nativepad(value, space, (int)len) : -1;
    api.BN_free(value);
    if (written != (int)len) return 0;
    *out = api.OSSL_PARAM_construct_BN(name, space, len);
    return 1;
}

/* RSA: PKCS #1 with SHA-256 (RS256) if `form` is 0, PSS with SHA-256 and a salt of 32 bytes (PS256) if it is 1,
 * and PKCS #1 with SHA-512 (RS512) if it is 2. */
int32_t cos_verify_rsa(int32_t form, const uint8_t *n, size_t n_len, const uint8_t *e, size_t e_len, const uint8_t *data,
                       size_t len, const uint8_t *signature, size_t signature_len) {
    uint8_t n_space[MAX_RSA_BITS / 8], e_space[MAX_EXPONENT];
    OSSL_PARAM parts[3];
    int code = cos_load();
    if (code != COS_OK) return code;
    drop_zeros(&n, &n_len);
    drop_zeros(&e, &e_len);
    if (n_len < MIN_RSA_BITS / 8) return fail_with(COS_KEY, "the RSA key is shorter than 2048 bits");
    if (n_len > sizeof n_space) return fail_with(COS_KEY, "the RSA key is longer than 8192 bits");
    if (e_len == 0 || e_len > sizeof e_space || (e[e_len - 1] & 1) == 0 || (e_len == 1 && e[0] == 1))
        return fail_with(COS_KEY, "the exponent of the RSA key is not allowed");
    api.ERR_clear_error();
    if (!number(&parts[0], "n", n, n_len, n_space) || !number(&parts[1], "e", e, e_len, e_space))
        return fail_openssl(COS_FAILED, "cannot read the RSA key");
    parts[2] = api.OSSL_PARAM_construct_end();
    EVP_PKEY *key = make_key("RSA", parts);
    if (!key) return fail_openssl(COS_KEY, "the RSA key is not valid");
    if (api.EVP_PKEY_get_bits(key) < MIN_RSA_BITS) {
        code = fail_with(COS_KEY, "the RSA key is shorter than 2048 bits");
    } else {
        code = verify(key, form == 2 ? "SHA512" : "SHA256", form == 1 ? API_RSA_PKCS1_PSS_PADDING : API_RSA_PKCS1_PADDING, data, len, signature, signature_len);
    }
    api.EVP_PKEY_free(key);
    return code;
}

/* OpenSSL takes r and s as ASN.1. Each has `size` bytes. Returns the length in `out`, or 0. */
static int ecdsa_to_der(const uint8_t *raw, int size, uint8_t *out, int cap) {
    ECDSA_SIG *pair = api.ECDSA_SIG_new();
    BIGNUM *r = api.BN_bin2bn(raw, size, NULL), *s = api.BN_bin2bn(raw + size, size, NULL);
    int len = 0;
    if (pair && r && s && api.ECDSA_SIG_set0(pair, r, s) == 1) {
        r = s = NULL; /* they belong to the pair now */
        len = api.i2d_ECDSA_SIG(pair, NULL);
        if (len <= 0 || len > cap || api.i2d_ECDSA_SIG(pair, &out) != len) len = 0;
    }
    api.BN_free(r);
    api.BN_free(s);
    api.ECDSA_SIG_free(pair);
    return len;
}

enum { MAX_COORDINATE = 66 };

/* ECDSA on a curve of NIST: P-256 with SHA-256 (ES256), P-384 with SHA-384 (ES384) and P-521 with SHA-512 (ES512).
 * The signature is r and s, each as long as a coordinate. */
int32_t cos_verify_ecdsa(uint32_t bits, const uint8_t *x, size_t x_len, const uint8_t *y, size_t y_len, const uint8_t *data, size_t len,
                         const uint8_t *signature, size_t signature_len) {
    uint8_t point[1 + 2 * MAX_COORDINATE] = {4}; /* not compressed */
    uint8_t der[2 * MAX_COORDINATE + 16];
    char curve[16];
    OSSL_PARAM parts[3];
    size_t size = (bits + 7) / 8;
    const char *digest = bits == 256 ? "SHA256" : bits == 384 ? "SHA384" : "SHA512";
    int code = cos_load();
    if (code != COS_OK) return code;
    if (bits != 256 && bits != 384 && bits != 521) return fail_with(COS_USAGE, "there is no such curve");
    snprintf(curve, sizeof curve, "%s", bits == 256 ? "prime256v1" : bits == 384 ? "secp384r1" : "secp521r1");
    if (x_len != size || y_len != size) return fail_with(COS_KEY, "the parts of the key are not as long as its curve says");
    if (signature_len != 2 * size) return fail_with(COS_SIGNATURE, "the signature is not as long as its curve says");
    memcpy(point + 1, x, size);
    memcpy(point + 1 + size, y, size);
    api.ERR_clear_error();
    parts[0] = api.OSSL_PARAM_construct_utf8_string("group", curve, 0);
    parts[1] = api.OSSL_PARAM_construct_octet_string("pub", point, 1 + 2 * size);
    parts[2] = api.OSSL_PARAM_construct_end();
    EVP_PKEY *key = make_key("EC", parts);
    if (!key) return fail_openssl(COS_KEY, "the key is not valid for its curve");
    EVP_PKEY_CTX *ctx = api.EVP_PKEY_CTX_new_from_pkey(NULL, key, NULL);
    /* Whether the point is on the curve. */
    int sound = ctx && api.EVP_PKEY_public_check(ctx) == 1;
    api.EVP_PKEY_CTX_free(ctx);
    if (!sound) {
        code = fail_openssl(COS_KEY, "the key is not valid for its curve");
    } else {
        int der_len = ecdsa_to_der(signature, (int)size, der, sizeof der);
        if (der_len == 0) {
            code = fail_openssl(COS_FAILED, "cannot read an ECDSA signature");
        } else {
            code = verify(key, digest, 0, data, len, der, (size_t)der_len);
        }
    }
    api.EVP_PKEY_free(key);
    return code;
}

/* EdDSA with Ed25519, which hashes by itself. */
int32_t cos_verify_ed25519(const uint8_t *x, size_t x_len, const uint8_t *data, size_t len, const uint8_t *signature,
                           size_t signature_len) {
    int code = cos_load();
    if (code != COS_OK) return code;
    if (x_len != 32) return fail_with(COS_KEY, "an Ed25519 key has 32 bytes");
    if (signature_len != 64) return fail_with(COS_SIGNATURE, "an Ed25519 signature has 64 bytes");
    api.ERR_clear_error();
    EVP_PKEY *key = api.EVP_PKEY_new_raw_public_key_ex(NULL, "ED25519", NULL, x, x_len);
    if (!key) return fail_openssl(COS_KEY, "the Ed25519 key is not valid");
    code = verify(key, NULL, 0, data, len, signature, signature_len);
    api.EVP_PKEY_free(key);
    return code;
}

/* Signs `data` with Ed25519 and the private key `seed`. `half` gets its public half. */
int32_t cos_sign_ed25519(const uint8_t *seed, size_t seed_len, const uint8_t *data, size_t len, uint8_t *signature, size_t signature_cap,
                         uint8_t *half, size_t half_cap) {
    int code = cos_load();
    size_t written = signature_cap, half_len = half_cap;
    if (code != COS_OK) return code;
    if (seed_len != 32 || signature_cap != 64 || half_cap != 32) return fail_with(COS_USAGE, "an Ed25519 key has 32 bytes and a signature 64");
    api.ERR_clear_error();
    EVP_PKEY *key = api.EVP_PKEY_new_raw_private_key_ex(NULL, "ED25519", NULL, seed, seed_len);
    EVP_MD_CTX *ctx = key ? api.EVP_MD_CTX_new() : NULL;
    if (!ctx || api.EVP_PKEY_get_raw_public_key(key, half, &half_len) != 1 || half_len != 32 ||
        api.EVP_DigestSignInit_ex(ctx, NULL, NULL, NULL, NULL, key, NULL) != 1 ||
        api.EVP_DigestSign(ctx, signature, &written, data, len) != 1 || written != 64)
        code = fail_openssl(COS_FAILED, "cannot sign");
    api.EVP_MD_CTX_free(ctx);
    api.EVP_PKEY_free(key);
    return code;
}

/* ---- name lookup ------------------------------------------------------- */

/* getaddrinfo has no time limit. If the caller times out, the thread frees this itself. */
struct lookup {
    pthread_mutex_t lock;
    pthread_cond_t ready;
    int done, left;
    int place; /* of an owner, or -1 */
    int result, error; /* of getaddrinfo, and errno with EAI_SYSTEM */
    struct addrinfo *found;
    char host[MAX_HOST + 1];
    char port[8];
};

static void free_lookup(struct lookup *l) {
    if (l->found) freeaddrinfo(l->found);
    pthread_cond_destroy(&l->ready);
    pthread_mutex_destroy(&l->lock);
    free(l);
}

static int resolve(const char *host, const char *port, int flags, struct addrinfo **out) {
    struct addrinfo hints = {.ai_family = AF_UNSPEC, .ai_socktype = SOCK_STREAM, .ai_flags = AI_NUMERICSERV | flags};
    return getaddrinfo(host, port, &hints, out);
}

/* A place for one lookup: its number for an owner, -1 without one, or -2 if there is none. */
static int take_place(int64_t owner) {
    int place = -2, has = 0;
    pthread_mutex_lock(&gate_lock);
    if (owner == 0) {
        if (lookups_running < MAX_LOOKUPS) {
            lookups_running++;
            place = -1;
        }
    } else {
        for (int i = 0; i < MAX_FOR_OWNERS; i++) {
            if (lookup_owners[i] == owner) has++;
            if (lookup_owners[i] == 0) place = i;
        }
        if (has >= MAX_OF_ONE) place = -2;
        if (place >= 0) lookup_owners[place] = owner;
    }
    pthread_mutex_unlock(&gate_lock);
    return place;
}

static void give_place(int place) {
    pthread_mutex_lock(&gate_lock);
    if (place < 0) {
        lookups_running--;
    } else {
        lookup_owners[place] = 0;
    }
    pthread_mutex_unlock(&gate_lock);
}

static void *run_lookup(void *arg) {
    struct lookup *l = arg;
    struct addrinfo *found = NULL;
    errno = 0;
    int result = resolve(l->host, l->port, 0, &found);
    int error = errno;
    give_place(l->place);
    pthread_mutex_lock(&l->lock);
    l->result = result;
    l->error = error;
    l->found = result == 0 ? found : NULL;
    l->done = 1;
    int left = l->left;
    pthread_cond_signal(&l->ready);
    pthread_mutex_unlock(&l->lock);
    if (left) free_lookup(l);
    return NULL;
}

/* A thread that gets no signals, so that those go to the threads that expect them. */
static int start_lookup(struct lookup *l, pthread_t *thread) {
    sigset_t all, before;
    sigfillset(&all);
    pthread_sigmask(SIG_SETMASK, &all, &before);
    int error = pthread_create(thread, NULL, run_lookup, l);
    pthread_sigmask(SIG_SETMASK, &before, NULL);
    return error;
}

static int fail_lookup(int result, int error) {
    if (result == EAI_SYSTEM && error) return fail_errno(COS_LOOKUP, "the name lookup failed", error);
    return fail_with(COS_LOOKUP, gai_strerror(result));
}

static int look_up(const char *host, const char *port, int64_t deadline, int64_t owner, struct addrinfo **out) {
    int result = resolve(host, port, AI_NUMERICHOST, out);
    if (result == 0) return COS_OK;
    int place = take_place(owner);
    if (place == -2) return fail_with(COS_BUSY, "too many name lookups are waiting for an answer");
    struct lookup *l = calloc(1, sizeof *l);
    if (!l) {
        give_place(place);
        return fail_with(COS_FAILED, "out of memory");
    }
    pthread_condattr_t attr;
    pthread_condattr_init(&attr);
    pthread_condattr_setclock(&attr, CLOCK_MONOTONIC);
    pthread_cond_init(&l->ready, &attr);
    pthread_condattr_destroy(&attr);
    pthread_mutex_init(&l->lock, NULL);
    l->place = place;
    snprintf(l->host, sizeof l->host, "%s", host);
    snprintf(l->port, sizeof l->port, "%s", port);
    pthread_t thread;
    int error = start_lookup(l, &thread);
    if (error) {
        give_place(place);
        free_lookup(l);
        return fail_errno(COS_FAILED, "cannot start a thread", error);
    }
    struct timespec until = at_ms(deadline);
    int waited = 0;
    pthread_mutex_lock(&l->lock);
    while (!l->done && waited != ETIMEDOUT) waited = pthread_cond_timedwait(&l->ready, &l->lock, &until);
    int done = l->done;
    l->left = 1;
    result = l->result;
    error = l->error;
    if (done) {
        *out = l->found;
        l->found = NULL;
    }
    pthread_mutex_unlock(&l->lock);
    if (!done) {
        pthread_detach(thread);
        return fail_with(COS_TIMEOUT, "the name lookup took too long");
    }
    /* The answer is ready, but libc frees the thread's resolver state only as it exits. */
    pthread_join(thread, NULL);
    free_lookup(l);
    return result == 0 ? COS_OK : fail_lookup(result, error);
}

/* ---- connections ------------------------------------------------------- */

struct connection {
    int fd;
    int64_t deadline;
    uint32_t idle_ms;
    SSL_CTX *ctx;
    SSL *ssl; /* NULL without TLS */
    BIO *in, *out; /* belong to ssl */
    int broken;    /* after a fatal error OpenSSL allows nothing but freeing */
};

/* 1 when the socket is ready, 0 when time is up. */
static int wait_for(int fd, short events, int64_t deadline) {
    for (;;) {
        int64_t left = deadline - now_ms();
        if (left <= 0) return 0;
        struct pollfd p = {.fd = fd, .events = events};
        int ready = poll(&p, 1, left > INT_MAX ? INT_MAX : (int)left);
        if (ready > 0) return 1;
        if (ready < 0 && errno != EINTR) return 1; /* the next call on the socket says why */
    }
}

/* A connected socket, or -1 with errno. */
static int connect_one(const struct addrinfo *a, int64_t deadline) {
    int fd = socket(a->ai_family, a->ai_socktype | SOCK_NONBLOCK | SOCK_CLOEXEC, a->ai_protocol);
    if (fd < 0) return -1;
    int error = 0;
    socklen_t len = sizeof error;
    if (connect(fd, a->ai_addr, a->ai_addrlen) == 0) return fd;
    if (errno != EINPROGRESS && errno != EINTR) {
        error = errno;
    } else if (!wait_for(fd, POLLOUT, deadline)) {
        error = ETIMEDOUT;
    } else if (getsockopt(fd, SOL_SOCKET, SO_ERROR, &error, &len) != 0) {
        error = errno;
    }
    if (error == 0) return fd;
    close(fd);
    errno = error;
    return -1;
}

/* Tries every address in the order of the resolver. Each gets a fair share of the time that is
 * left, so that one that never answers does not use up all of it. */
static int connect_any(const char *host, const char *port, int64_t deadline, int *fd) {
    struct addrinfo *all = NULL;
    int code = look_up(host, port, deadline, 0, &all);
    if (code != COS_OK) return code;
    int count = 0, error = 0;
    for (struct addrinfo *a = all; a; a = a->ai_next) count++;
    *fd = -1;
    for (struct addrinfo *a = all; a && *fd < 0; a = a->ai_next, count--) {
        int64_t now = now_ms();
        if (now >= deadline) break;
        *fd = connect_one(a, now + (deadline - now) / count + 1);
        if (*fd < 0) error = errno;
    }
    freeaddrinfo(all);
    if (*fd >= 0) return COS_OK;
    if (now_ms() >= deadline) return fail_with(COS_TIMEOUT, "the server did not accept the connection in time");
    return fail_errno(COS_CONNECT, "cannot connect", error);
}

static int64_t wait_until(const struct connection *c) {
    if (!c->idle_ms) return c->deadline;
    int64_t idle = now_ms() + c->idle_ms;
    return idle < c->deadline ? idle : c->deadline;
}

static int send_all(struct connection *c, const uint8_t *data, size_t len) {
    for (size_t at = 0; at < len;) {
        ssize_t sent = send(c->fd, data + at, len - at, MSG_NOSIGNAL);
        if (sent > 0) {
            at += (size_t)sent;
        } else if (sent < 0 && (errno == EAGAIN || errno == EWOULDBLOCK)) {
            if (!wait_for(c->fd, POLLOUT, wait_until(c))) return fail_with(COS_TIMEOUT, "the server read too slowly");
        } else if (sent == 0 || errno != EINTR) {
            return fail_errno(COS_CUT, "the connection was lost", sent == 0 ? EPIPE : errno);
        }
    }
    return COS_OK;
}

/* Waits for something and receives it. The number of bytes, 0 at the end, or a failure below zero. */
static int64_t receive(struct connection *c, uint8_t *out, size_t cap) {
    for (;;) {
        if (!wait_for(c->fd, POLLIN, wait_until(c))) return -fail_with(COS_TIMEOUT, "the server did not answer in time");
        ssize_t got = recv(c->fd, out, cap, 0);
        if (got >= 0) return got;
        if (errno != EAGAIN && errno != EWOULDBLOCK && errno != EINTR)
            return -fail_errno(COS_CUT, "the connection was lost", errno);
    }
}

/* Sends what OpenSSL wrote. */
static int flush(struct connection *c) {
    uint8_t block[BLOCK];
    while (api.BIO_ctrl_pending(c->out) > 0) {
        int len = api.BIO_read(c->out, block, sizeof block);
        if (len <= 0) return fail_openssl(COS_FAILED, "cannot read what is to be sent");
        int code = send_all(c, block, (size_t)len);
        if (code != COS_OK) return code;
    }
    return COS_OK;
}

/* Gives OpenSSL what the server sent, and waits for at least one byte of it. */
static int fill(struct connection *c) {
    uint8_t block[BLOCK];
    int64_t got = receive(c, block, sizeof block);
    if (got < 0) return (int)-got;
    if (got == 0) return fail_with(COS_CUT, "the server closed the connection");
    if (api.BIO_write(c->in, block, (int)got) != (int)got) return fail_openssl(COS_FAILED, "cannot keep what was received");
    return COS_OK;
}

/* Says what the end of an SSL call means that returned `result`, which was no success. COS_OK:
 * call it again. -1: the server ended the connection in an orderly way. No other call to OpenSSL
 * may come between the SSL call and this one. */
static int go_on(struct connection *c, int result) {
    int error = api.SSL_get_error(c->ssl, result);
    if (error == API_SSL_ERROR_WANT_READ || error == API_SSL_ERROR_WANT_WRITE) {
        int code = flush(c);
        if (code == COS_OK && error == API_SSL_ERROR_WANT_READ) code = fill(c);
        if (code != COS_OK) c->broken = 1;
        return code;
    }
    if (error == API_SSL_ERROR_ZERO_RETURN) return -1;
    c->broken = 1;
    long verdict = api.SSL_get_verify_result(c->ssl);
    int code;
    if (verdict != API_X509_V_OK) {
        code = fail_with(COS_CERTIFICATE, api.X509_verify_cert_error_string(verdict));
    } else {
        code = fail_openssl(COS_TLS, "TLS failed");
    }
    /* Tells the server why, if it still listens. The first failure is the one that counts. */
    char first[MESSAGE_SIZE];
    memcpy(first, last, sizeof first);
    flush(c);
    memcpy(last, first, sizeof first);
    return code;
}

/* Only letters, digits, dots, dashes and underscores, or an IP address. A leading dot would make
 * OpenSSL accept every name below it. */
static int is_host(const char *host, size_t len) {
    if (len == 0 || len > MAX_HOST || host[0] == '.' || host[0] == '-') return 0;
    for (size_t i = 0; i < len; i++) {
        char c = host[i];
        int fine = (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '.' || c == '-' || c == '_' || c == ':';
        if (!fine) return 0;
    }
    return 1;
}

static int is_address(const char *host) {
    uint8_t space[sizeof(struct in6_addr)];
    return inet_pton(AF_INET, host, space) == 1 || inet_pton(AF_INET6, host, space) == 1;
}

/* A caller that checked addresses supplies the full list. Never resolve a name here. As in
 * connect_any, no one TCP attempt gets the entire remaining time while there are others. */
static int connect_pinned(const uint8_t *list, size_t len, const char *port, int64_t deadline, int *fd) {
    int count = 1, error = 0;
    for (size_t i = 0; i < len; i++) {
        if (list[i] == ',' && ++count > 64) return fail_with(COS_USAGE, "too many addresses");
    }
    for (size_t at = 0; at < len; count--) {
        char place[INET6_ADDRSTRLEN];
        size_t end = at;
        while (end < len && list[end] != ',') end++;
        if (end == at || end - at >= sizeof place || memchr(list + at, 0, end - at)) return fail_with(COS_USAGE, "this is not an address");
        memcpy(place, list + at, end - at);
        place[end - at] = 0;
        struct addrinfo *a = NULL;
        if (!is_address(place) || resolve(place, port, AI_NUMERICHOST, &a) != 0) return fail_with(COS_USAGE, "this is not an address");
        int64_t now = now_ms();
        if (now < deadline) {
            *fd = connect_one(a, now + (deadline - now) / count + 1);
            error = errno;
        }
        freeaddrinfo(a);
        if (*fd >= 0) return COS_OK;
        if (now_ms() >= deadline) return fail_with(COS_TIMEOUT, "the server did not accept the connection in time");
        at = end + 1;
    }
    return fail_errno(COS_CONNECT, "cannot connect", error);
}

/* Everything that has to be right before the first byte is sent. */
static int prepare(struct connection *c, const char *host, const char *ca_file) {
    static const unsigned char http[] = "\x08http/1.1";
    api.ERR_clear_error();
    c->ctx = api.SSL_CTX_new(api.TLS_client_method());
    if (!c->ctx) return fail_openssl(COS_FAILED, "cannot prepare TLS");
    if (api.SSL_CTX_ctrl(c->ctx, API_SSL_CTRL_SET_MIN_PROTO_VERSION, API_TLS1_2_VERSION, NULL) != 1)
        return fail_openssl(COS_FAILED, "cannot ask for TLS 1.2");
    api.SSL_CTX_set_verify(c->ctx, API_SSL_VERIFY_PEER, NULL);
    if (ca_file) {
        if (api.SSL_CTX_load_verify_file(c->ctx, ca_file) != 1) return fail_openssl(COS_CA_FILE, "cannot read certificates");
    } else if (api.SSL_CTX_set_default_verify_paths(c->ctx) != 1) {
        return fail_openssl(COS_FAILED, "cannot find the certificate authorities of the system");
    }
    c->ssl = api.SSL_new(c->ctx);
    if (!c->ssl) return fail_openssl(COS_FAILED, "cannot prepare TLS");
    c->in = api.BIO_new(api.BIO_s_mem());
    c->out = api.BIO_new(api.BIO_s_mem());
    if (!c->in || !c->out) {
        if (c->in) api.BIO_free(c->in);
        if (c->out) api.BIO_free(c->out);
        c->in = c->out = NULL;
        return fail_openssl(COS_FAILED, "cannot prepare TLS");
    }
    api.SSL_set_bio(c->ssl, c->in, c->out);
    /* Names count only where they belong, in the alternative names, as in browsers. */
    api.SSL_set_hostflags(c->ssl, API_NO_PARTIAL_WILDCARDS | API_NEVER_CHECK_SUBJECT);
    if (is_address(host)) {
        if (api.X509_VERIFY_PARAM_set1_ip_asc(api.SSL_get0_param(c->ssl), host) != 1)
            return fail_openssl(COS_FAILED, "cannot set the address to check");
    } else {
        char name[MAX_HOST + 1];
        snprintf(name, sizeof name, "%s", host);
        if (api.SSL_set1_host(c->ssl, host) != 1) return fail_openssl(COS_FAILED, "cannot set the name to check");
        if (api.SSL_ctrl(c->ssl, API_SSL_CTRL_SET_TLSEXT_HOSTNAME, API_TLSEXT_NAMETYPE_HOST_NAME, name) != 1)
            return fail_openssl(COS_FAILED, "cannot set the name to ask for");
    }
    /* This one returns 0 for success. */
    if (api.SSL_set_alpn_protos(c->ssl, http, sizeof http - 1) != 0) return fail_openssl(COS_FAILED, "cannot ask for HTTP/1.1");
    return COS_OK;
}

static int shake_hands(struct connection *c) {
    for (;;) {
        api.ERR_clear_error();
        int result = api.SSL_connect(c->ssl);
        if (result == 1) break;
        int code = go_on(c, result);
        if (code == -1) {
            c->broken = 1;
            return fail_with(COS_TLS, "the server ended TLS before it began");
        }
        if (code != COS_OK) return code;
    }
    /* SSL_VERIFY_PEER has already seen to both. This looks once more, because everything rests
     * on it. */
    long verdict = api.SSL_get_verify_result(c->ssl);
    if (verdict != API_X509_V_OK) return fail_with(COS_CERTIFICATE, api.X509_verify_cert_error_string(verdict));
    if (!api.SSL_get0_peer_certificate(c->ssl)) return fail_with(COS_CERTIFICATE, "the server showed no certificate");
    const unsigned char *protocol = NULL;
    unsigned int len = 0;
    api.SSL_get0_alpn_selected(c->ssl, &protocol, &len);
    if (len != 0 && (len != 8 || memcmp(protocol, "http/1.1", 8) != 0))
        return fail_with(COS_TLS, "the server insists on another protocol than HTTP/1.1");
    return flush(c);
}

void cos_close(uint64_t handle) {
    struct connection *c = (struct connection *)(uintptr_t)handle;
    if (!c) return;
    if (c->ssl && c->fd >= 0 && !c->broken) {
        /* A goodbye, if it can be sent without waiting. */
        api.ERR_clear_error();
        api.SSL_shutdown(c->ssl);
        c->deadline = 0;
        flush(c);
    }
    if (c->ssl) api.SSL_free(c->ssl);
    if (c->ctx) api.SSL_CTX_free(c->ctx);
    if (c->ssl || c->ctx) api.ERR_clear_error();
    if (c->fd >= 0) close(c->fd);
    free(c);
}

/* The addresses of `host`, 17 bytes each: 4 or 6, and the address, with zeros behind one of IPv4.
 * Answers how many bytes there are, or a failure below zero. An address stands for itself, in every
 * way of writing it that the system knows, such as 0x7f.1. What does not fit into `out` is a failure. */
int64_t cos_look_up(const uint8_t *host, size_t host_len, uint32_t limit_ms, int64_t owner, uint8_t *out, size_t cap) {
    char name[MAX_HOST + 1];
    int64_t deadline = now_ms() + limit_ms;
    struct addrinfo *all = NULL;
    size_t used = 0;
    if (!is_host((const char *)host, host_len)) return -fail_with(COS_USAGE, "this is not a host name");
    memcpy(name, host, host_len);
    name[host_len] = 0;
    if (strchr(name, ':') && !is_address(name)) return -fail_with(COS_USAGE, "this is not a host name");
    int code = look_up(name, "80", deadline, owner, &all);
    if (code != COS_OK) return -code;
    for (struct addrinfo *a = all; a; a = a->ai_next) {
        if (a->ai_family != AF_INET && a->ai_family != AF_INET6) continue;
        if (cap - used < 17) {
            freeaddrinfo(all);
            return -fail_with(COS_LOOKUP, "the host name has too many addresses");
        }
        memset(out + used, 0, 17);
        if (a->ai_family == AF_INET) {
            out[used] = 4;
            memcpy(out + used + 1, &((const struct sockaddr_in *)(const void *)a->ai_addr)->sin_addr, 4);
        } else {
            out[used] = 6;
            memcpy(out + used + 1, &((const struct sockaddr_in6 *)(const void *)a->ai_addr)->sin6_addr, 16);
        }
        used += 17;
    }
    freeaddrinfo(all);
    if (used == 0) return -fail_with(COS_LOOKUP, "the host name has no address");
    return (int64_t)used;
}

/* Connects to `host`, and with `secure` checks that it is who it says. Everything on this connection
 * has to be done within `limit_ms` from now, and connecting within `connect_ms`. `address` is where to
 * connect to if the caller has chosen that, as comma-separated IP addresses. Then nobody is asked for the name. An
 * empty `ca_file` means the authorities of the system. */
int32_t cos_open(const uint8_t *host, size_t host_len, const uint8_t *address, size_t address_len, uint32_t port, int32_t secure,
                 const uint8_t *ca_file, size_t ca_len, uint32_t connect_ms, uint32_t limit_ms, uint32_t idle_ms, uint64_t *handle) {
    char name[MAX_HOST + 1], service[8], path[PATH_MAX];
    int64_t begin = now_ms();
    int64_t deadline = begin + limit_ms, connected = begin + (connect_ms < limit_ms ? connect_ms : limit_ms);
    *handle = 0;
    int code = cos_load();
    if (code != COS_OK) return code;
    if (!is_host((const char *)host, host_len)) return fail_with(COS_USAGE, "this is not a host name");
    if (port < 1 || port > 65535) return fail_with(COS_USAGE, "this is not a port");
    if (ca_len >= sizeof path || (ca_len && memchr(ca_file, 0, ca_len))) return fail_with(COS_CA_FILE, "this is not a path");
    memcpy(name, host, host_len);
    name[host_len] = 0;
    if (strchr(name, ':') && !is_address(name)) return fail_with(COS_USAGE, "this is not a host name");
    if (ca_len) memcpy(path, ca_file, ca_len);
    path[ca_len] = 0;
    snprintf(service, sizeof service, "%u", port);
    struct connection *c = calloc(1, sizeof *c);
    if (!c) return fail_with(COS_FAILED, "out of memory");
    c->fd = -1;
    c->deadline = deadline;
    c->idle_ms = idle_ms;
    code = secure ? prepare(c, name, ca_len ? path : NULL) : COS_OK;
    if (code == COS_OK) code = address_len ? connect_pinned(address, address_len, service, connected, &c->fd) : connect_any(name, service, connected, &c->fd);
    if (code == COS_OK && secure) code = shake_hands(c);
    if (code != COS_OK) {
        char first[MESSAGE_SIZE];
        memcpy(first, last, sizeof first);
        c->broken = 1;
        cos_close((uint64_t)(uintptr_t)c);
        memcpy(last, first, sizeof first);
        return code;
    }
    *handle = (uint64_t)(uintptr_t)c;
    return COS_OK;
}

/* Sends all of `data`. */
int32_t cos_write(uint64_t handle, const uint8_t *data, size_t len) {
    struct connection *c = (struct connection *)(uintptr_t)handle;
    if (c->broken) return fail_with(COS_USAGE, "the connection has failed before");
    if (!c->ssl) {
        int code = send_all(c, data, len);
        if (code != COS_OK) c->broken = 1;
        return code;
    }
    for (size_t at = 0; at < len;) {
        int part = len - at > BLOCK ? BLOCK : (int)(len - at);
        api.ERR_clear_error();
        int result = api.SSL_write(c->ssl, data + at, part);
        int code = COS_OK;
        if (result > 0) {
            at += (size_t)result;
            code = flush(c);
            if (code != COS_OK) c->broken = 1;
        } else {
            code = go_on(c, result);
            if (code == -1) {
                c->broken = 1;
                code = fail_with(COS_CUT, "the server closed the connection");
            }
        }
        if (code != COS_OK) return code;
    }
    return COS_OK;
}

/* The number of bytes read, at least 1, or 0 after the server said that this is all. A failure is
 * its code below zero. With TLS, a connection that is cut is a failure and never the end. */
int64_t cos_read(uint64_t handle, uint8_t *out, size_t cap) {
    struct connection *c = (struct connection *)(uintptr_t)handle;
    if (c->broken) return -fail_with(COS_USAGE, "the connection has failed before");
    if (cap == 0) return -fail_with(COS_USAGE, "there is no room to read into");
    for (;;) {
        if (now_ms() >= c->deadline) {
            c->broken = 1;
            return -fail_with(COS_TIMEOUT, "the server did not finish its answer in time");
        }
        if (!c->ssl) {
            int64_t got = receive(c, out, cap);
            if (got < 0) c->broken = 1;
            return got;
        }
        api.ERR_clear_error();
        int result = api.SSL_read(c->ssl, out, cap > INT_MAX ? INT_MAX : (int)cap);
        if (result > 0) return result;
        int code = go_on(c, result);
        if (code == -1) return 0;
        if (code != COS_OK) return -code;
    }
}
