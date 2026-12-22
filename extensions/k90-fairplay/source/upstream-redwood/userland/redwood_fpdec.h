/*
 * redwood_fpdec.h -- NX789J on-device pure-C FairPlay cryptid=1 offline decryptor.
 *
 * Zero Python dependencies, zero PrivateFrameworks, 4 KB streaming low-memory I/O.
 * Supports:
 *   - Raw 16-byte credential.bin (model_key = cred ^ 0x30)
 *   - 32-hex ASCII credential text files
 *   - DrWhax/unfairplay FPSENR2 (4184 B), FPSENR1 / FPS26A4 (4176 B) enrollment models
 *   - Thin arm64/arm64e (0xFEEDFACF) and FAT32/FAT64 (0xCAFEBABE / 0xCAFEBABF) Mach-O
 *   - SUPF v3 (32 B arch header + 20 B signature SHA-1) and v5 (12 B arch header)
 *   - Bundle traversal via SC_Info/Manifest.plist + recursive Frameworks/PlugIns scan
 *   - Atomic tmp -> ldid entitlements-preserving resign -> rename (fresh inode for XNU cs_blobs)
 */
#ifndef REDWOOD_FPDEC_H
#define REDWOOD_FPDEC_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define RW_FPDEC_PAGE_SIZE            4096u
#define RW_FPDEC_CPU_TYPE_ARM64       0x0100000Cu
#define RW_FPDEC_MAX_SLICES           16u
#define RW_FPDEC_MAX_SUPF_ARCHS       32u
#define RW_FPDEC_MAX_NCMDS            1000u
#define RW_FPDEC_MAX_SIZEOFCMDS       (1024u * 1024u)
#define RW_FPDEC_MAX_SINF_BYTES       (1024u * 1024u)
#define RW_FPDEC_MAX_SUPF_BYTES       (64u * 1024u * 1024u)
#define RW_FPDEC_MAX_SIG_BYTES        (32u * 1024u * 1024u)
#define RW_FPDEC_MAX_IDENT_BYTES      256u
#define RW_FPDEC_MAX_TEAMID_BYTES     64u
#define RW_FPDEC_MAX_CRED_BYTES       8192u
#define RW_FPDEC_MAX_CREDS_LOADED     32u

#define RW_FPDEC_MODEL_V1_BYTES       4176u
#define RW_FPDEC_MODEL_V2_BYTES       4184u

#define RW_FPDEC_DEFAULT_CRED_DIR     "/private/var/hakios/fairplay"
#define RW_FPDEC_DEFAULT_APPS_ROOT    "/private/var/containers/Bundle/Application"
#define RW_FPDEC_DEFAULT_LDID_PATH    "/var/jb/usr/bin/ldid"
#define RW_FPDEC_DEFAULT_KERNEL_DEV   "/dev/hakios_fp"

typedef enum {
	RW_FPDEC_BACKEND_AUTO = 0,     /* Register into /dev/hakios_fp if available, else offline decrypt */
	RW_FPDEC_BACKEND_KERNEL = 1,   /* Require /dev/hakios_fp (fail-closed, zero disk writes) */
	RW_FPDEC_BACKEND_OFFLINE = 2,  /* Force legacy offline disk decrypt + optional ldid resign */
} rw_fpdec_backend_t;

typedef enum {
	RW_FPDEC_OK = 0,
	RW_FPDEC_ERR_INVALID_ARG = -1,
	RW_FPDEC_ERR_IO = -2,
	RW_FPDEC_ERR_FORMAT = -3,
	RW_FPDEC_ERR_BOUNDS = -4,
	RW_FPDEC_ERR_CRYPTO = -5,
	RW_FPDEC_ERR_KEY_MISMATCH = -6,
	RW_FPDEC_ERR_NOT_ARM64 = -7,
	RW_FPDEC_ERR_NO_ENCRYPTED = -8,
	RW_FPDEC_ERR_SUPF_MISMATCH = -9,
	RW_FPDEC_ERR_SIG_BINDING = -10,
	RW_FPDEC_ERR_UNSAFE_PATH = -11,
	RW_FPDEC_ERR_RESIGN = -12,
	RW_FPDEC_ERR_OOM = -13,
} rw_fpdec_err_t;

typedef enum {
	RW_FPDEC_CRED_NONE = 0,
	RW_FPDEC_CRED_RAW16 = 1,
	RW_FPDEC_CRED_HEX32 = 2,
	RW_FPDEC_CRED_FPSENR1 = 3,
	RW_FPDEC_CRED_FPSENR2 = 4,
} rw_fpdec_cred_kind_t;

typedef struct {
	rw_fpdec_cred_kind_t kind;
	bool has_selector;
	uint32_t user_id;
	uint32_t key_id;
	uint8_t aes_key[16];          /* model.key == credential ^ 0x30 */
	uint8_t whitening[16];
	bool has_custom_decode;
	uint8_t input_decode[16u * 256u];
	char source_name[128];        /* sanitized basename only */
} rw_fpdec_cred_t;

typedef struct {
	uint32_t user_id;
	uint32_t key_id;
	char frma[5];
	char schm[5];
	uint8_t iviv[16];
	uint8_t name[256];
	size_t name_len;
	size_t name_trim_len;
	uint8_t righ[256];
	size_t righ_len;
	uint8_t priv[624];
	size_t priv_len;
} rw_fpdec_sinf_t;

typedef struct {
	uint32_t cpu_type;
	uint32_t cpu_subtype;
	uint32_t page_count;
	size_t records_offset;        /* byte offset inside SUPF buffer */
	bool has_sig_sha1;
	uint8_t sig_sha1[20];
} rw_fpdec_supf_arch_t;

typedef struct {
	uint8_t variant;              /* 3 or 5 */
	size_t arch_count;
	rw_fpdec_supf_arch_t archs[RW_FPDEC_MAX_SUPF_ARCHS];
} rw_fpdec_supf_t;

typedef struct {
	uint64_t slice_offset;
	uint64_t slice_size;
	uint32_t cpu_type;
	uint32_t cpu_subtype;
	uint32_t cryptoff;
	uint32_t cryptsize;
	uint32_t cryptid;
	uint64_t cryptid_file_offset;
	uint32_t sig_offset;
	uint32_t sig_size;
} rw_fpdec_slice_t;

typedef struct {
	bool is_fat;
	size_t slice_count;
	size_t encrypted_count;
	rw_fpdec_slice_t slices[RW_FPDEC_MAX_SLICES];
} rw_fpdec_macho_t;

typedef struct {
	uint32_t bundles_scanned;
	uint32_t bundles_decrypted;
	uint32_t binaries_inspected;
	uint32_t binaries_encrypted;
	uint32_t binaries_decrypted;
	uint32_t binaries_already_clear;
	uint32_t binaries_unmatched;
	uint64_t pages_decrypted;
	uint32_t errors;
} rw_fpdec_stats_t;

void rw_fpdec_secure_zero(void *ptr, size_t len);
const char *rw_fpdec_err_str(rw_fpdec_err_t err);
const char *rw_fpdec_cred_kind_str(rw_fpdec_cred_kind_t kind);

/* Low-level crypto primitives (CommonCrypto on Apple, clean-room portable C elsewhere) */
int rw_fpdec_aes128_ecb_encrypt(const uint8_t key[16], const uint8_t in[16], uint8_t out[16]);
int rw_fpdec_aes128_cbc_decrypt(const uint8_t key[16], const uint8_t iv[16],
    const uint8_t *in, uint8_t *out, size_t len);
void rw_fpdec_md5(const uint8_t *in, size_t len, uint8_t out[16]);
void rw_fpdec_sha1(const uint8_t *in, size_t len, uint8_t out[20]);
void rw_fpdec_sha256(const uint8_t *in, size_t len, uint8_t out[32]);

/* Core FairPlay algorithms (100% pure, thread-safe, zero global mutable state) */
rw_fpdec_err_t rw_fpdec_parse_cred(const uint8_t *buf, size_t len, rw_fpdec_cred_t *out);
bool rw_fpdec_parse_selector_str(const char *s, uint32_t *user_out, uint32_t *key_out);
bool rw_fpdec_relpath_safe(const char *rel);

rw_fpdec_err_t rw_fpdec_parse_sinf(const uint8_t *buf, size_t len, rw_fpdec_sinf_t *out);
rw_fpdec_err_t rw_fpdec_derive_work16(const rw_fpdec_cred_t *cred,
    const rw_fpdec_sinf_t *sinf, uint8_t work16_out[16]);

rw_fpdec_err_t rw_fpdec_parse_supf(const uint8_t *buf, size_t len, rw_fpdec_supf_t *out);
rw_fpdec_err_t rw_fpdec_validate_supf_pair(const uint8_t *v3_buf, const rw_fpdec_supf_t *v3,
    const uint8_t *v5_buf, const rw_fpdec_supf_t *v5, rw_fpdec_supf_t *merged_v5_out);
const rw_fpdec_supf_arch_t *rw_fpdec_supf_find_arch(const rw_fpdec_supf_t *supf,
    uint32_t cpu_type, uint32_t cpu_subtype);

void rw_fpdec_page_fold(const uint8_t in[16], uint8_t out[16]);
int rw_fpdec_derive_page_key(const uint8_t wrapped16[16], uint64_t page_byte_offset,
    const uint8_t work16[16], uint8_t page_key_out[16]);

/* Mach-O header parsing (buffer and streaming fd) */
rw_fpdec_err_t rw_fpdec_parse_macho_buf(const uint8_t *buf, size_t len, rw_fpdec_macho_t *out);
rw_fpdec_err_t rw_fpdec_parse_macho_fd(int fd, uint64_t file_size, rw_fpdec_macho_t *out);

/* In-memory buffer decryption (used by host tests & fuzzers) */
rw_fpdec_err_t rw_fpdec_decrypt_buffer(uint8_t *macho_buf, size_t macho_len,
    const uint8_t *sinf_buf, size_t sinf_len,
    const uint8_t *supf_buf, size_t supf_len,
    const rw_fpdec_cred_t *cred, uint64_t *pages_out);

/* Spawn timeout & resign fail-closed decision helpers (pure, thread-safe) */
int64_t rw_fpdec_spawn_deadline_ms(int64_t now_ms, int64_t timeout_ms);
long rw_fpdec_spawn_next_nap_ms(long cur_ms);
bool rw_fpdec_resign_should_abort_on_extract(int extract_rc);

/* CodeDirectory identifier extraction & resign fallback helpers (pure, thread-safe) */
bool rw_fpdec_ident_is_valid(const char *ident);
rw_fpdec_err_t rw_fpdec_extract_cd_ident_buf(const uint8_t *buf, size_t len,
    char *ident_out, size_t ident_cap);
rw_fpdec_err_t rw_fpdec_extract_cd_ident_fd(int fd, uint64_t file_size,
    char *ident_out, size_t ident_cap);
rw_fpdec_err_t rw_fpdec_extract_plist_bundle_id(const uint8_t *buf, size_t len,
    char *ident_out, size_t ident_cap);
rw_fpdec_err_t rw_fpdec_resolve_resign_ident(const char *orig_path,
    char *ident_out, size_t ident_cap);

/* CodeDirectory TeamIdentifier extraction & on-disk Mach-O stamping helpers */
bool rw_fpdec_teamid_is_valid(const char *teamid);
rw_fpdec_err_t rw_fpdec_extract_cd_teamid_fd(int fd, uint64_t file_size,
    char *team_out, size_t team_cap);
rw_fpdec_err_t rw_fpdec_extract_ent_teamid(const uint8_t *buf, size_t len,
    char *team_out, size_t team_cap);
rw_fpdec_err_t rw_fpdec_stamp_cd_teamid_file(const char *macho_path,
    const char *teamid);

/* Streaming file decryption or in-kernel /dev/hakios_fp pager registration */
rw_fpdec_err_t rw_fpdec_decrypt_file_atomic_ex(const char *macho_path,
    const uint8_t *sinf_buf, size_t sinf_len,
    const uint8_t *supf_buf, size_t supf_len,
    const uint8_t *supf_v3_buf, size_t supf_v3_len,
    const rw_fpdec_cred_t *creds, size_t cred_count,
    const char *ldid_path, bool dry_run,
    rw_fpdec_backend_t backend, const char *kernel_dev_path,
    uint64_t *pages_out, bool *unmatched_out, bool *kernel_registered_out);

rw_fpdec_err_t rw_fpdec_decrypt_file_atomic(const char *macho_path,
    const uint8_t *sinf_buf, size_t sinf_len,
    const uint8_t *supf_buf, size_t supf_len,
    const uint8_t *supf_v3_buf, size_t supf_v3_len,
    const rw_fpdec_cred_t *creds, size_t cred_count,
    const char *ldid_path, bool dry_run,
    uint64_t *pages_out, bool *unmatched_out);

#ifdef __cplusplus
}
#endif

#endif /* REDWOOD_FPDEC_H */
