/* The part of OpenSSL that copenssl.c uses, declared here so that building needs no headers of
 * OpenSSL. Every function is public and documented in OpenSSL 3.0 and in 4.0.
 *
 * With COPENSSL_CHECK_HEADERS the real headers are used instead, and the compiler compares them
 * with the lists below. tests/oidc/run.py does that where the headers are installed.
 */
#ifndef COPENSSL_API_H
#define COPENSSL_API_H

#include <stddef.h>
#include <stdint.h>

#ifdef COPENSSL_CHECK_HEADERS

#include <openssl/bio.h>
#include <openssl/bn.h>
#include <openssl/core_names.h>
#include <openssl/crypto.h>
#include <openssl/ec.h>
#include <openssl/err.h>
#include <openssl/evp.h>
#include <openssl/params.h>
#include <openssl/rand.h>
#include <openssl/rsa.h>
#include <openssl/ssl.h>
#include <openssl/x509_vfy.h>
#include <openssl/x509v3.h>

#else

/* Types that OpenSSL keeps closed. Only pointers to them are used. */
typedef struct bignum_st BIGNUM;
typedef struct bignum_ctx BN_CTX;
typedef struct bio_method_st BIO_METHOD;
typedef struct bio_st BIO;
typedef struct ECDSA_SIG_st ECDSA_SIG;
typedef struct engine_st ENGINE;
typedef struct evp_cipher_ctx_st EVP_CIPHER_CTX;
typedef struct evp_cipher_st EVP_CIPHER;
typedef struct evp_md_ctx_st EVP_MD_CTX;
typedef struct evp_md_st EVP_MD;
typedef struct evp_pkey_ctx_st EVP_PKEY_CTX;
typedef struct evp_pkey_st EVP_PKEY;
typedef struct ossl_init_settings_st OPENSSL_INIT_SETTINGS;
typedef struct ossl_lib_ctx_st OSSL_LIB_CTX;
typedef struct ssl_ctx_st SSL_CTX;
typedef struct ssl_method_st SSL_METHOD;
typedef struct ssl_st SSL;
typedef struct x509_st X509;
typedef struct x509_store_ctx_st X509_STORE_CTX;
typedef struct X509_VERIFY_PARAM_st X509_VERIFY_PARAM;
typedef int (*SSL_verify_cb)(int, X509_STORE_CTX *);

/* The one open structure, described in OSSL_PARAM(3). */
typedef struct ossl_param_st {
    const char *key;
    unsigned int data_type;
    void *data;
    size_t data_size;
    size_t return_size;
} OSSL_PARAM;

#endif

/* Constants, under names of our own so that they can be compared with the real ones. */
enum {
    API_OPENSSL_VERSION = 0,
    API_INIT_NO_ATEXIT = 0x00080000,
    API_CTRL_AEAD_GET_TAG = 0x10,
    API_CTRL_AEAD_SET_TAG = 0x11,
    API_PKEY_PUBLIC_KEY = 0x86,
    API_RSA_PKCS1_PADDING = 1,
    API_RSA_PKCS1_PSS_PADDING = 6,
    API_RSA_PSS_SALTLEN_DIGEST = -1,
    API_SSL_VERIFY_PEER = 1,
    API_SSL_ERROR_WANT_READ = 2,
    API_SSL_ERROR_WANT_WRITE = 3,
    API_SSL_ERROR_ZERO_RETURN = 6,
    API_SSL_CTRL_SET_MIN_PROTO_VERSION = 123,
    API_SSL_CTRL_SET_TLSEXT_HOSTNAME = 55,
    API_TLSEXT_NAMETYPE_HOST_NAME = 0,
    API_TLS1_2_VERSION = 0x0303,
    API_X509_V_OK = 0,
    API_NO_PARTIAL_WILDCARDS = 0x4,
    API_NEVER_CHECK_SUBJECT = 0x20
};

#ifdef COPENSSL_CHECK_HEADERS
_Static_assert(API_OPENSSL_VERSION == OPENSSL_VERSION, "constant");
_Static_assert(API_INIT_NO_ATEXIT == OPENSSL_INIT_NO_ATEXIT, "constant");
_Static_assert(API_CTRL_AEAD_GET_TAG == EVP_CTRL_AEAD_GET_TAG, "constant");
_Static_assert(API_CTRL_AEAD_SET_TAG == EVP_CTRL_AEAD_SET_TAG, "constant");
_Static_assert(API_PKEY_PUBLIC_KEY == EVP_PKEY_PUBLIC_KEY, "constant");
_Static_assert(API_RSA_PKCS1_PADDING == RSA_PKCS1_PADDING, "constant");
_Static_assert(API_RSA_PKCS1_PSS_PADDING == RSA_PKCS1_PSS_PADDING, "constant");
_Static_assert(API_RSA_PSS_SALTLEN_DIGEST == RSA_PSS_SALTLEN_DIGEST, "constant");
_Static_assert(API_SSL_VERIFY_PEER == SSL_VERIFY_PEER, "constant");
_Static_assert(API_SSL_ERROR_WANT_READ == SSL_ERROR_WANT_READ, "constant");
_Static_assert(API_SSL_ERROR_WANT_WRITE == SSL_ERROR_WANT_WRITE, "constant");
_Static_assert(API_SSL_ERROR_ZERO_RETURN == SSL_ERROR_ZERO_RETURN, "constant");
_Static_assert(API_SSL_CTRL_SET_MIN_PROTO_VERSION == SSL_CTRL_SET_MIN_PROTO_VERSION, "constant");
_Static_assert(API_SSL_CTRL_SET_TLSEXT_HOSTNAME == SSL_CTRL_SET_TLSEXT_HOSTNAME, "constant");
_Static_assert(API_TLSEXT_NAMETYPE_HOST_NAME == TLSEXT_NAMETYPE_host_name, "constant");
_Static_assert(API_TLS1_2_VERSION == TLS1_2_VERSION, "constant");
_Static_assert(API_X509_V_OK == X509_V_OK, "constant");
_Static_assert(API_NO_PARTIAL_WILDCARDS == X509_CHECK_FLAG_NO_PARTIAL_WILDCARDS, "constant");
_Static_assert(API_NEVER_CHECK_SUBJECT == X509_CHECK_FLAG_NEVER_CHECK_SUBJECT, "constant");
#endif

/* Result, name, arguments. */
#define CRYPTO_FUNCTIONS(F) \
    F(unsigned int, OPENSSL_version_major, (void)) \
    F(const char *, OpenSSL_version, (int)) \
    F(int, OPENSSL_init_crypto, (uint64_t, const OPENSSL_INIT_SETTINGS *)) \
    F(void, ERR_clear_error, (void)) \
    F(unsigned long, ERR_peek_last_error, (void)) \
    F(const char *, ERR_reason_error_string, (unsigned long)) \
    F(void, ERR_error_string_n, (unsigned long, char *, size_t)) \
    F(int, RAND_bytes, (unsigned char *, int)) \
    F(int, CRYPTO_memcmp, (const void *, const void *, size_t)) \
    F(const EVP_MD *, EVP_sha256, (void)) \
    F(const EVP_MD *, EVP_sha512, (void)) \
    F(int, EVP_Digest, (const void *, size_t, unsigned char *, unsigned int *, const EVP_MD *, ENGINE *)) \
    F(int, EVP_DigestInit_ex, (EVP_MD_CTX *, const EVP_MD *, ENGINE *)) \
    F(int, EVP_DigestUpdate, (EVP_MD_CTX *, const void *, size_t)) \
    F(int, EVP_DigestFinal_ex, (EVP_MD_CTX *, unsigned char *, unsigned int *)) \
    F(unsigned char *, EVP_Q_mac, (OSSL_LIB_CTX *, const char *, const char *, const char *, const OSSL_PARAM *, \
        const void *, size_t, const unsigned char *, size_t, unsigned char *, size_t, size_t *)) \
    F(const EVP_CIPHER *, EVP_aes_256_gcm, (void)) \
    F(EVP_CIPHER_CTX *, EVP_CIPHER_CTX_new, (void)) \
    F(void, EVP_CIPHER_CTX_free, (EVP_CIPHER_CTX *)) \
    F(int, EVP_CIPHER_CTX_ctrl, (EVP_CIPHER_CTX *, int, int, void *)) \
    F(int, EVP_CipherInit_ex, (EVP_CIPHER_CTX *, const EVP_CIPHER *, ENGINE *, const unsigned char *, \
        const unsigned char *, int)) \
    F(int, EVP_CipherUpdate, (EVP_CIPHER_CTX *, unsigned char *, int *, const unsigned char *, int)) \
    F(int, EVP_CipherFinal_ex, (EVP_CIPHER_CTX *, unsigned char *, int *)) \
    F(int, EVP_PBE_scrypt, (const char *, size_t, const unsigned char *, size_t, uint64_t, uint64_t, \
        uint64_t, uint64_t, unsigned char *, size_t)) \
    F(BIGNUM *, BN_bin2bn, (const unsigned char *, int, BIGNUM *)) \
    F(int, BN_bn2nativepad, (const BIGNUM *, unsigned char *, int)) \
    F(void, BN_free, (BIGNUM *)) \
    F(OSSL_PARAM, OSSL_PARAM_construct_BN, (const char *, unsigned char *, size_t)) \
    F(OSSL_PARAM, OSSL_PARAM_construct_utf8_string, (const char *, char *, size_t)) \
    F(OSSL_PARAM, OSSL_PARAM_construct_octet_string, (const char *, void *, size_t)) \
    F(OSSL_PARAM, OSSL_PARAM_construct_end, (void)) \
    F(EVP_PKEY_CTX *, EVP_PKEY_CTX_new_from_name, (OSSL_LIB_CTX *, const char *, const char *)) \
    F(EVP_PKEY_CTX *, EVP_PKEY_CTX_new_from_pkey, (OSSL_LIB_CTX *, EVP_PKEY *, const char *)) \
    F(void, EVP_PKEY_CTX_free, (EVP_PKEY_CTX *)) \
    F(int, EVP_PKEY_fromdata_init, (EVP_PKEY_CTX *)) \
    F(int, EVP_PKEY_fromdata, (EVP_PKEY_CTX *, EVP_PKEY **, int, OSSL_PARAM *)) \
    F(int, EVP_PKEY_public_check, (EVP_PKEY_CTX *)) \
    F(EVP_PKEY *, EVP_PKEY_new_raw_public_key_ex, (OSSL_LIB_CTX *, const char *, const char *, \
        const unsigned char *, size_t)) \
    F(EVP_PKEY *, EVP_PKEY_new_raw_private_key_ex, (OSSL_LIB_CTX *, const char *, const char *, \
        const unsigned char *, size_t)) \
    F(int, EVP_PKEY_get_raw_public_key, (const EVP_PKEY *, unsigned char *, size_t *)) \
    F(int, EVP_PKEY_get_bits, (const EVP_PKEY *)) \
    F(void, EVP_PKEY_free, (EVP_PKEY *)) \
    F(EVP_MD_CTX *, EVP_MD_CTX_new, (void)) \
    F(void, EVP_MD_CTX_free, (EVP_MD_CTX *)) \
    F(int, EVP_DigestVerifyInit_ex, (EVP_MD_CTX *, EVP_PKEY_CTX **, const char *, OSSL_LIB_CTX *, \
        const char *, EVP_PKEY *, const OSSL_PARAM *)) \
    F(int, EVP_DigestVerify, (EVP_MD_CTX *, const unsigned char *, size_t, const unsigned char *, size_t)) \
    F(int, EVP_DigestSignInit_ex, (EVP_MD_CTX *, EVP_PKEY_CTX **, const char *, OSSL_LIB_CTX *, \
        const char *, EVP_PKEY *, const OSSL_PARAM *)) \
    F(int, EVP_DigestSign, (EVP_MD_CTX *, unsigned char *, size_t *, const unsigned char *, size_t)) \
    F(int, EVP_PKEY_CTX_set_rsa_padding, (EVP_PKEY_CTX *, int)) \
    F(int, EVP_PKEY_CTX_set_rsa_pss_saltlen, (EVP_PKEY_CTX *, int)) \
    F(int, EVP_PKEY_CTX_set_rsa_mgf1_md_name, (EVP_PKEY_CTX *, const char *, const char *)) \
    F(ECDSA_SIG *, ECDSA_SIG_new, (void)) \
    F(void, ECDSA_SIG_free, (ECDSA_SIG *)) \
    F(int, ECDSA_SIG_set0, (ECDSA_SIG *, BIGNUM *, BIGNUM *)) \
    F(int, i2d_ECDSA_SIG, (const ECDSA_SIG *, unsigned char **)) \
    F(const BIO_METHOD *, BIO_s_mem, (void)) \
    F(BIO *, BIO_new, (const BIO_METHOD *)) \
    F(int, BIO_free, (BIO *)) \
    F(int, BIO_read, (BIO *, void *, int)) \
    F(int, BIO_write, (BIO *, const void *, int)) \
    F(size_t, BIO_ctrl_pending, (BIO *)) \
    F(int, X509_VERIFY_PARAM_set1_ip_asc, (X509_VERIFY_PARAM *, const char *)) \
    F(const char *, X509_verify_cert_error_string, (long))

/* SSL_set1_host is deprecated since 4.0 in favour of SSL_set1_dnsname, which 3.0 does not have. */
#define SSL_FUNCTIONS(F) \
    F(const SSL_METHOD *, TLS_client_method, (void)) \
    F(SSL_CTX *, SSL_CTX_new, (const SSL_METHOD *)) \
    F(void, SSL_CTX_free, (SSL_CTX *)) \
    F(long, SSL_CTX_ctrl, (SSL_CTX *, int, long, void *)) \
    F(void, SSL_CTX_set_verify, (SSL_CTX *, int, SSL_verify_cb)) \
    F(int, SSL_CTX_set_default_verify_paths, (SSL_CTX *)) \
    F(int, SSL_CTX_load_verify_file, (SSL_CTX *, const char *)) \
    F(SSL *, SSL_new, (SSL_CTX *)) \
    F(void, SSL_free, (SSL *)) \
    F(long, SSL_ctrl, (SSL *, int, long, void *)) \
    F(int, SSL_set1_host, (SSL *, const char *)) \
    F(void, SSL_set_hostflags, (SSL *, unsigned int)) \
    F(X509_VERIFY_PARAM *, SSL_get0_param, (SSL *)) \
    F(int, SSL_set_alpn_protos, (SSL *, const unsigned char *, unsigned int)) \
    F(void, SSL_get0_alpn_selected, (const SSL *, const unsigned char **, unsigned int *)) \
    F(void, SSL_set_bio, (SSL *, BIO *, BIO *)) \
    F(int, SSL_connect, (SSL *)) \
    F(int, SSL_read, (SSL *, void *, int)) \
    F(int, SSL_write, (SSL *, const void *, int)) \
    F(int, SSL_shutdown, (SSL *)) \
    F(int, SSL_get_error, (const SSL *, int)) \
    F(long, SSL_get_verify_result, (const SSL *)) \
    F(X509 *, SSL_get0_peer_certificate, (const SSL *))

#ifdef COPENSSL_CHECK_HEADERS
#define SAME(result, name, arguments) \
    _Static_assert(__builtin_types_compatible_p(__typeof__(&name), result(*) arguments), #name);
CRYPTO_FUNCTIONS(SAME)
SSL_FUNCTIONS(SAME)
#undef SAME
#endif

#endif
