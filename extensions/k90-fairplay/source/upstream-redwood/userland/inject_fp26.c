/*
 * libredwood26_fp.dylib -- Process-gated compatibility shim for NX789J iOS 26 (23G90):
 *   1. FileProvider HFSX /private/var eligibility & Home-role shim:
 *      - "fileproviderd", "LocalStorageFileProvider":
 *        Swizzles -[FPDVolume initWithStatFS:knownRole:volumeManager:] and
 *        +[FPDVolume volumeRoleForStatFS:] when FPDVolume is loaded, spoofing a stack copy
 *        of statfs ("hfs", "/private/var" or "/var") -> "apfs" / Home volume role (1u).
 *   2. RunningBoard real kernel-persona fallback shim:
 *      - "runningboardd":
 *        Swizzles -[RBPersonaManager personaForIdentity:context:personaUID:personaUniqueString:]:
 *        calls original IMP first; if NO (because _personasSupported == 0), queries real XNU
 *        kernel personas via libSystem kpersona_find(). Only exact kernel-backed personas
 *        (rc==1 && cnt==1 && uid!=-1) succeed; legacy spoofed UUIDs (11111111-...) stay NO.
 *   3. Remote ShareSheet / QuickLook / Preview UI service runtime guard:
 *      - "SharingUIService", "SharingViewService", "QuickLookUIExtension", "Preview":
 *        Applies CoreAnimation caenv=NAME=VALUE boot-args before CA initializes, boosts sub-4 MiB
 *        pthread_create() stacks to 24 MiB via __DATA,__interpose (matching libredwood26.dylib
 *        for Adreno/Turnip/Metal shader & SwiftUI depth), and records fatal signals to
 *        /private/var/tmp/crash.log via async-signal-safe formatting.
 *        NEVER touches UserManagement persona attributes or spoofs any persona.
 *   4. VoiceMemos spatial-capture bypass:
 *      - "VoiceMemos":
 *        V53 Gestalt reports SpatialAudioCapture and rc_channelConfiguration defaults to 2, so
 *        VMAudioService routes recording through CaptureSessionRecorder (AVCaptureSession FOA ->
 *        cameracaptured), which this port cannot serve and the record button bounces back.
 *        Swizzles -[VMAudioService _userPreferenceIsSpatialCapture] -> NO and maps
 *        -[NSUserDefaults rc_channelConfiguration] 2 (Spatial) -> 0 (Mono), so recording takes
 *        the native VMRecordingEngine (AVAudioEngine) path. HAKIOS_VM_SPATIAL=1 skips the hooks.
 *        Same 24 MiB pthread stack floor as Role 3, so whichever __interpose wins when both
 *        libredwood26.dylib and this library are inserted, VoiceMemos never loses its big stacks.
 *   5. MobileInstallation HFSX /private/var compatibility shim:
 *      - "com.apple.MobileInstallationHelperService", "installd", "installcoordinationd":
 *        23G90 MobileInstallation requires /private/var to report "apfs" and uses APFS-only
 *        clonefile() / COPYFILE_CLONE_FORCE which fail with Code=166/233 or ENOTSUP on HFSX.
 *        Swizzles (via objc_getClass + late-load _dyld_register_func_for_add_image):
 *          - -[MIFileManager copyVolumeInfo:forURL:error:]: spoofs "hfs" -> "apfs" ONLY on
 *            /private/var or /var (0x420-byte struct: +0x00 uuid, +0x10 fs_type, +0x20 mount_point).
 *          - -[MIFileManager _copyItemAtURL:toURL:failIfSrcMissing:alwaysClone:ignoreErrors:error:]:
 *            forces alwaysClone=NO (COPYFILE_CLONE auto-falls back to copy on HFS+).
 *          - -[MIFileManager _stageURLByCopying:...] & -[MIFileManager stageURL:...]:
 *            maps stagingMode 2 (raw clonefile) -> 1 (copyfile 0x000c0008, HFS+ safe).
 *          - -[MIFileManager setDataProtectionClassOfItemAtURL:toClass:ifPredicate:error:]:
 *            ignores NSPOSIXErrorDomain Code=45 (ENOTSUP) ONLY on /private/var or /var (CONFIG_PROTECT=0).
 *          - -[MIExecutableBundle validateSinfWithError:] (installd only):
 *            ignores MIInstallerErrorDomain Code=120/174 (FairPlay -42056/-42057) when no FP silicon.
 *          - -[MIInstallOptions performAPFSClone] -> NO.
 *
 * Zero private framework hard links (otool -L links only libobjc + libSystem; RunningBoard is
 * resolved dynamically via dlopen(RTLD_LAZY) only when RBPersonaManager is not yet loaded).
 * Zero hardcoded slide offsets, pure C, dual-compiled for arm64e iOS 26 and host ASan+UBSan
 * unit tests (-DRW_FP26_HOST_TEST).
 */
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

/* ---- Pure host-testable logic helpers (shared by production dylib & ASan+UBSan host tests) ---- */

#define RW_FP_BIG_STACK_MIN (4u << 20)
#define RW_FP_BIG_STACK     (24u << 20)

typedef int (*rw_fp_kpersona_find_fn)(const char *name, uint32_t uid,
    uint32_t *id_out, size_t *idlen);
typedef int (*rw_fp_setenv_fn)(const char *name, const char *value, int overwrite, void *ctx);

static inline bool
rw_fp_is_target_prog(const char *progname)
{
	if (progname == NULL) {
		return false;
	}
	return strcmp(progname, "fileproviderd") == 0 ||
	    strcmp(progname, "LocalStorageFileProvider") == 0;
}

static inline bool
rw_fp_is_rb_prog(const char *progname)
{
	return progname != NULL && strcmp(progname, "runningboardd") == 0;
}

static inline bool
rw_fp_is_ui_service_prog(const char *progname)
{
	if (progname == NULL) {
		return false;
	}
	return strcmp(progname, "SharingUIService") == 0 ||
	    strcmp(progname, "SharingViewService") == 0 ||
	    strcmp(progname, "QuickLookUIExtension") == 0 ||
	    strcmp(progname, "Preview") == 0 ||
	    strcmp(progname, "com.apple.DocumentManager.Service") == 0;
}

static inline bool
rw_fp_is_voicememos_prog(const char *progname)
{
	return progname != NULL && strcmp(progname, "VoiceMemos") == 0;
}

static inline bool
rw_fp_is_mi_prog(const char *progname)
{
	if (progname == NULL) {
		return false;
	}
	return strcmp(progname, "com.apple.MobileInstallationHelperService") == 0 ||
	    strcmp(progname, "installd") == 0 ||
	    strcmp(progname, "installcoordinationd") == 0;
}

/* Spatial bypass is on unless HAKIOS_VM_SPATIAL is exactly "1". */
static inline bool
rw_fp_vm_bypass_enabled(const char *env_val)
{
	return env_val == NULL || strcmp(env_val, "1") != 0;
}

/* RCVoiceMemosChannelConfiguration: 0 = Mono, 1 = Stereo, 2 = SpatialAudioCapture. */
static inline long
rw_fp_vm_map_channel_config(long cfg)
{
	return cfg == 2L ? 0L : cfg;
}

static inline bool
rw_fp_should_boost_stack(const char *progname, size_t req_stack)
{
	return (rw_fp_is_ui_service_prog(progname) || rw_fp_is_voicememos_prog(progname)) &&
	    req_stack < RW_FP_BIG_STACK_MIN;
}

static inline bool
rw_fp_is_space(char c)
{
	return c == ' ' || c == '\t' || c == '\n' || c == '\r';
}

/*
 * Parse whitespace-delimited caenv=NAME=VALUE tokens from kern.bootargs.
 * Strictly requires token boundary (rejects foo_caenv=...), non-empty NAME, and total
 * NAME=VALUE length < 160 bytes. Returns count of applied entries.
 */
static inline size_t
rw_fp_parse_caenv(const char *bootargs, rw_fp_setenv_fn setenv_fn, void *ctx)
{
	size_t applied = 0u;
	const char *p;

	if (bootargs == NULL || setenv_fn == NULL) {
		return 0u;
	}

	p = bootargs;
	while (*p != '\0') {
		const char *tok_start;
		size_t tok_len;

		while (*p != '\0' && rw_fp_is_space(*p)) {
			p++;
		}
		if (*p == '\0') {
			break;
		}
		tok_start = p;
		while (*p != '\0' && !rw_fp_is_space(*p)) {
			p++;
		}
		tok_len = (size_t)(p - tok_start);
		if (tok_len > 6u && memcmp(tok_start, "caenv=", 6u) == 0) {
			const char *kv = tok_start + 6u;
			size_t kv_len = tok_len - 6u;
			char setting[160];
			char *eq;

			if (kv_len >= sizeof(setting)) {
				continue;
			}
			memcpy(setting, kv, kv_len);
			setting[kv_len] = '\0';
			eq = strchr(setting, '=');
			if (eq == NULL || eq == setting) {
				continue;
			}
			*eq = '\0';
			if (setenv_fn(setting, eq + 1, 1, ctx) == 0) {
				applied++;
			}
		}
	}
	return applied;
}

static inline void
rw_fp_append_bytes(char *buf, size_t cap, size_t *pos, const char *src, size_t n)
{
	size_t avail;

	if (buf == NULL || cap == 0u || pos == NULL || src == NULL || *pos + 1u >= cap) {
		return;
	}
	avail = cap - 1u - *pos;
	if (n > avail) {
		n = avail;
	}
	if (n > 0u) {
		memcpy(buf + *pos, src, n);
		*pos += n;
	}
	buf[*pos] = '\0';
}

static inline void
rw_fp_append_cstr(char *buf, size_t cap, size_t *pos, const char *s)
{
	if (s == NULL) {
		s = "(null)";
	}
	rw_fp_append_bytes(buf, cap, pos, s, strlen(s));
}

static inline void
rw_fp_append_dec(char *buf, size_t cap, size_t *pos, int val)
{
	char tmp[24];
	size_t idx = 0u;
	uint64_t u;

	if (val < 0) {
		rw_fp_append_bytes(buf, cap, pos, "-", 1u);
		u = (uint64_t)(-(int64_t)val);
	} else {
		u = (uint64_t)val;
	}
	if (u == 0u) {
		tmp[idx++] = '0';
	} else {
		while (u > 0u && idx < sizeof(tmp)) {
			tmp[idx++] = (char)('0' + (u % 10u));
			u /= 10u;
		}
	}
	while (idx > 0u) {
		idx--;
		rw_fp_append_bytes(buf, cap, pos, &tmp[idx], 1u);
	}
}

static inline void
rw_fp_append_hex64(char *buf, size_t cap, size_t *pos, uint64_t val)
{
	static const char hex[] = "0123456789abcdef";
	char out[18];

	out[0] = '0';
	out[1] = 'x';
	for (int i = 0; i < 16; i++) {
		unsigned shift = (unsigned)((15 - i) * 4);
		out[2 + i] = hex[(val >> shift) & 0xfu];
	}
	rw_fp_append_bytes(buf, cap, pos, out, sizeof(out));
}

/*
 * Async-signal-safe, allocation-free crash summary formatter.
 * Guarantees NUL termination whenever cap > 0 and returns written byte length (excluding NUL).
 */
static inline size_t
rw_fp_format_crash_line(char *buf, size_t cap, const char *prog, int pid, int sig,
    uintptr_t fault_addr)
{
	size_t pos = 0u;

	if (buf == NULL || cap == 0u) {
		return 0u;
	}
	buf[0] = '\0';
	rw_fp_append_cstr(buf, cap, &pos, "[redwood26_fp] crash proc=");
	rw_fp_append_cstr(buf, cap, &pos, prog != NULL && prog[0] != '\0' ? prog : "unknown");
	rw_fp_append_cstr(buf, cap, &pos, " pid=");
	rw_fp_append_dec(buf, cap, &pos, pid);
	rw_fp_append_cstr(buf, cap, &pos, " sig=");
	rw_fp_append_dec(buf, cap, &pos, sig);
	rw_fp_append_cstr(buf, cap, &pos, " addr=");
	rw_fp_append_hex64(buf, cap, &pos, (uint64_t)fault_addr);
	rw_fp_append_bytes(buf, cap, &pos, "\n", 1u);
	return pos;
}

static inline bool
rw_fp_is_hfs_private_var(const char *fstype, const char *mnton)
{
	if (fstype == NULL || mnton == NULL) {
		return false;
	}
	if (strcmp(fstype, "hfs") != 0) {
		return false;
	}
	return strcmp(mnton, "/private/var") == 0 || strcmp(mnton, "/var") == 0;
}

static inline void
rw_fp_spoof_statfs_apfs(char *dst_fstype, size_t dst_cap)
{
	if (dst_fstype == NULL || dst_cap < 5u) {
		return;
	}
	memcpy(dst_fstype, "apfs", 5u);
}

static inline unsigned int
rw_fp_select_volume_role(const char *fstype, const char *mnton, unsigned int fallback_role)
{
	if (rw_fp_is_hfs_private_var(fstype, mnton)) {
		return 1u; /* Home volume role */
	}
	return fallback_role;
}

static inline bool
rw_fp_lookup_kernel_persona(const char *utf8, uint32_t *out_uid,
    rw_fp_kpersona_find_fn lookup_fn)
{
	uint32_t uid = (uint32_t)-1;
	size_t cnt = 1u;
	int rc;

	if (utf8 == NULL || utf8[0] == '\0' || lookup_fn == NULL) {
		return false;
	}
	rc = lookup_fn(utf8, (uint32_t)-1, &uid, &cnt);
	if (rc != 1 || cnt != 1u || uid == (uint32_t)-1) {
		return false;
	}
	if (out_uid != NULL) {
		*out_uid = uid;
	}
	return true;
}

/*
 * 23G90 InstalledContentLibrary -[MIFileManager copyVolumeInfo:forURL:error:] (0x1b39e9c3c):
 *   +0x000: uuid[16], +0x010: fs_type[16], +0x020: mount_point[1024] -> total 0x420 bytes.
 */
typedef struct rw_mi_volume_info {
	uint8_t uuid[16];
	char fs_type[16];
	char mount_point[1024];
} rw_mi_volume_info_t;

_Static_assert(sizeof(rw_mi_volume_info_t) == 0x420u,
    "23G90 MIFileManager copyVolumeInfo struct ABI must be 0x420 bytes");
_Static_assert(offsetof(rw_mi_volume_info_t, fs_type) == 0x10u,
    "rw_mi_volume_info_t.fs_type offset must be 0x10");
_Static_assert(offsetof(rw_mi_volume_info_t, mount_point) == 0x20u,
    "rw_mi_volume_info_t.mount_point offset must be 0x20");

static inline bool
rw_fp_mi_spoof_volume_info(rw_mi_volume_info_t *info)
{
	if (info == NULL) {
		return false;
	}
	if (memchr(info->fs_type, '\0', sizeof(info->fs_type)) == NULL ||
	    memchr(info->mount_point, '\0', sizeof(info->mount_point)) == NULL) {
		return false;
	}
	if (!rw_fp_is_hfs_private_var(info->fs_type, info->mount_point)) {
		return false;
	}
	rw_fp_spoof_statfs_apfs(info->fs_type, sizeof(info->fs_type));
	return true;
}

/*
 * 23G90 InstalledContentLibrary stagingMode:
 *   0 = move (stageURLByMoving:), 1 = copyfile (0x000c0008, HFS+ safe),
 *   2 = raw clonefile() (only falls back on EXDEV; fails ENOTSUP on HFS+),
 *   3 = link() (hardlink, HFS+ safe).
 */
static inline int
rw_fp_mi_map_staging_mode(int staging_mode)
{
	return staging_mode == 2 ? 1 : staging_mode;
}

/*
 * 23G90 InstalledContentLibrary HFSX DataProtection (ENOTSUP=45 under CONFIG_PROTECT=0)
 * and installd SINF FairPlay validation (MIInstallerErrorDomain 120=-42056, 174=-42057).
 */
#define RW_FP_POSIX_ENOTSUP         45L
#define RW_FP_MI_ERR_SINF_NOT_VALID 120L
#define RW_FP_MI_ERR_SINF_MISSING   174L

static inline bool
rw_fp_mi_is_private_var_path(const char *path)
{
	if (path == NULL || path[0] == '\0') {
		return false;
	}
	if (strcmp(path, "/private/var") == 0 || strncmp(path, "/private/var/", 13u) == 0) {
		return true;
	}
	if (strcmp(path, "/var") == 0 || strncmp(path, "/var/", 5u) == 0) {
		return true;
	}
	return false;
}

static inline bool
rw_fp_mi_should_ignore_dp_error(const char *path, const char *domain, long code)
{
	if (!rw_fp_mi_is_private_var_path(path)) {
		return false;
	}
	if (domain == NULL || strcmp(domain, "NSPOSIXErrorDomain") != 0) {
		return false;
	}
	return code == RW_FP_POSIX_ENOTSUP;
}

static inline bool
rw_fp_mi_should_ignore_sinf_error(const char *progname, const char *domain, long code)
{
	if (progname == NULL || strcmp(progname, "installd") != 0) {
		return false;
	}
	if (domain == NULL || strcmp(domain, "MIInstallerErrorDomain") != 0) {
		return false;
	}
	return code == RW_FP_MI_ERR_SINF_NOT_VALID || code == RW_FP_MI_ERR_SINF_MISSING;
}

/*
 * FairPlay install-animation sync helpers (strictly inside installd after
 * -[MIInstallableBundle finalizeInstallationWithError:], before LaunchServices
 * registration finishes the SpringBoard/AppStore install progress ring).
 */
#define RW_FP_APPS_ROOT_PRIV      "/private/var/containers/Bundle/Application"
#define RW_FP_APPS_ROOT_VAR       "/var/containers/Bundle/Application"
#define RW_FP_ARMED_MARKER_PATH   "/private/var/containers/Bundle/Application/.rw_fpdec_armed"

static inline bool
rw_fp_mi_has_app_suffix(const char *s, size_t len)
{
	if (s == NULL || len < 5u) {
		return false;
	}
	const char *suf = s + len - 4u;
	return suf[0] == '.' &&
	    (suf[1] == 'a' || suf[1] == 'A') &&
	    (suf[2] == 'p' || suf[2] == 'P') &&
	    (suf[3] == 'p' || suf[3] == 'P');
}

static inline bool
rw_fp_mi_normalize_app_bundle_path(const char *raw, char *out, size_t cap)
{
	static const char k_priv[] = RW_FP_APPS_ROOT_PRIV "/";
	static const char k_var[]  = RW_FP_APPS_ROOT_VAR "/";
	const char *rel = NULL;
	size_t rlen, rel_len, pos = 0u;

	if (out != NULL && cap > 0u) {
		out[0] = '\0';
	}
	if (raw == NULL || out == NULL || cap < 64u) {
		return false;
	}
	rlen = strlen(raw);
	while (rlen > 1u && raw[rlen - 1u] == '/') {
		rlen--;
	}
	if (rlen >= 1024u) {
		return false;
	}
	for (size_t i = 0u; i < rlen; i++) {
		unsigned char c = (unsigned char)raw[i];
		if (c < 0x20u || c == 0x7fu || c == '\\') {
			return false;
		}
	}
	if (rlen > sizeof(k_priv) - 1u && memcmp(raw, k_priv, sizeof(k_priv) - 1u) == 0) {
		rel = raw + (sizeof(k_priv) - 1u);
		rel_len = rlen - (sizeof(k_priv) - 1u);
	} else if (rlen > sizeof(k_var) - 1u && memcmp(raw, k_var, sizeof(k_var) - 1u) == 0) {
		rel = raw + (sizeof(k_var) - 1u);
		rel_len = rlen - (sizeof(k_var) - 1u);
	} else {
		return false;
	}
	if (rel_len < 5u || !rw_fp_mi_has_app_suffix(rel, rel_len)) {
		return false;
	}
	size_t seg_start = 0u;
	for (size_t i = 0u; i <= rel_len; i++) {
		if (i == rel_len || rel[i] == '/') {
			size_t slen = i - seg_start;
			if (slen == 0u) return false;
			if (slen == 1u && rel[seg_start] == '.') return false;
			if (slen == 2u && rel[seg_start] == '.' && rel[seg_start + 1u] == '.') return false;
			seg_start = i + 1u;
		}
	}
	if ((sizeof(k_priv) - 1u) + rel_len + 1u > cap) {
		return false;
	}
	rw_fp_append_bytes(out, cap, &pos, k_priv, sizeof(k_priv) - 1u);
	rw_fp_append_bytes(out, cap, &pos, rel, rel_len);
	return pos == (sizeof(k_priv) - 1u) + rel_len;
}

static inline bool
rw_fp_mi_format_req_paths(const char *apps_root, int pid, uint32_t seq,
    char *tmp_out, size_t tmp_cap, char *req_out, size_t req_cap)
{
	size_t p1 = 0u, p2 = 0u;
	if (tmp_out != NULL && tmp_cap > 0u) tmp_out[0] = '\0';
	if (req_out != NULL && req_cap > 0u) req_out[0] = '\0';
	if (apps_root == NULL || apps_root[0] != '/' || pid <= 0 ||
	    tmp_out == NULL || req_out == NULL || tmp_cap < 48u || req_cap < 48u) {
		return false;
	}
	size_t rlen = strlen(apps_root);
	while (rlen > 1u && apps_root[rlen - 1u] == '/') rlen--;
	if (rlen + 36u >= tmp_cap || rlen + 36u >= req_cap) {
		return false;
	}
	rw_fp_append_bytes(tmp_out, tmp_cap, &p1, apps_root, rlen);
	rw_fp_append_cstr(tmp_out, tmp_cap, &p1, "/.rw_fpdec_tmp_");
	rw_fp_append_dec(tmp_out, tmp_cap, &p1, pid);
	rw_fp_append_cstr(tmp_out, tmp_cap, &p1, "_");
	rw_fp_append_dec(tmp_out, tmp_cap, &p1, (int)(seq & 0x7fffffffu));

	rw_fp_append_bytes(req_out, req_cap, &p2, apps_root, rlen);
	rw_fp_append_cstr(req_out, req_cap, &p2, "/.rw_fpdec_req_");
	rw_fp_append_dec(req_out, req_cap, &p2, pid);
	rw_fp_append_cstr(req_out, req_cap, &p2, "_");
	rw_fp_append_dec(req_out, req_cap, &p2, (int)(seq & 0x7fffffffu));
	return p1 > rlen + 16u && p2 > rlen + 16u;
}

#define RW_FP_MH_BUNDLE 8u

static inline bool
rw_fp_verbose_enabled(const char *env_val)
{
	if (env_val == NULL || env_val[0] == '\0') {
		return false;
	}
	return strcmp(env_val, "1") == 0 ||
	    strcmp(env_val, "on") == 0 ||
	    strcmp(env_val, "ON") == 0 ||
	    strcmp(env_val, "true") == 0 ||
	    strcmp(env_val, "TRUE") == 0 ||
	    strcmp(env_val, "yes") == 0 ||
	    strcmp(env_val, "YES") == 0;
}

static inline bool
rw_fp_vm_image_wants_probe(bool in_register, bool all_hooked, uint32_t filetype,
    bool has_dylib_id, const char *base_name)
{
	if (in_register || all_hooked) {
		return false;
	}
	if (filetype == RW_FP_MH_BUNDLE) {
		return true;
	}
	if (!has_dylib_id || base_name == NULL || base_name[0] == '\0') {
		return false;
	}
	return strstr(base_name, "VoiceMemos") != NULL ||
	    strstr(base_name, "Recording") != NULL;
}

static inline bool
rw_fp_mi_image_wants_probe(bool in_register, bool all_hooked, uint32_t filetype,
    bool has_dylib_id, const char *base_name)
{
	if (in_register || all_hooked) {
		return false;
	}
	if (filetype == RW_FP_MH_BUNDLE) {
		return true;
	}
	if (!has_dylib_id || base_name == NULL || base_name[0] == '\0') {
		return false;
	}
	return strstr(base_name, "InstalledContent") != NULL ||
	    strstr(base_name, "MobileInstallation") != NULL ||
	    strcmp(base_name, "AppInstallCoordinator") == 0;
}

#ifndef RW_FP26_HOST_TEST

#include <arpa/inet.h>
#include <dirent.h>
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <mach-o/dyld.h>
#include <mach-o/loader.h>
#include <netinet/in.h>
#include <objc/message.h>
#include <objc/runtime.h>
#include <poll.h>
#include <pthread.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/mount.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/sysctl.h>
#include <sys/time.h>
#include <sys/types.h>
#include <time.h>
#include <unistd.h>

static int g_fp_in_add_image_register;
static int g_fp_big_stack_mode = -1;
static int g_fp_mi_installd_cached = -1;

static void
rw_fp_image_inspect(const struct mach_header *mh, uint32_t *filetype_out, const char **base_out)
{
	*filetype_out = 0u;
	*base_out = NULL;
	if (mh == NULL || mh->magic != MH_MAGIC_64) {
		return;
	}
	const struct mach_header_64 *mh64 = (const struct mach_header_64 *)mh;
	*filetype_out = mh64->filetype;
	if (mh64->ncmds == 0u || mh64->ncmds > 4096u || mh64->sizeofcmds > (4u * 1024u * 1024u)) {
		return;
	}
	const uint8_t *cmd_base = (const uint8_t *)(mh64 + 1);
	const uint8_t *cmd_end = cmd_base + mh64->sizeofcmds;
	const uint8_t *cur = cmd_base;
	for (uint32_t i = 0u; i < mh64->ncmds; i++) {
		if ((size_t)(cmd_end - cur) < sizeof(struct load_command)) {
			return;
		}
		const struct load_command *lc = (const struct load_command *)cur;
		if (lc->cmdsize < sizeof(struct load_command) ||
		    (size_t)(cmd_end - cur) < (size_t)lc->cmdsize) {
			return;
		}
		if (lc->cmd == LC_ID_DYLIB && lc->cmdsize >= sizeof(struct dylib_command)) {
			const struct dylib_command *dc = (const struct dylib_command *)cur;
			uint32_t off = dc->dylib.name.offset;
			if (off >= sizeof(struct dylib_command) && off < lc->cmdsize) {
				const char *name = (const char *)(cur + off);
				size_t max_len = (size_t)(lc->cmdsize - off);
				if (memchr(name, '\0', max_len) != NULL) {
					const char *slash = strrchr(name, '/');
					*base_out = (slash != NULL && slash[1] != '\0') ? (slash + 1) : name;
				}
			}
			return;
		}
		cur += lc->cmdsize;
	}
}

_Static_assert(sizeof(struct statfs) == 2168u, "iOS arm64e struct statfs ABI must be 2168 bytes");
_Static_assert(sizeof(uid_t) == sizeof(uint32_t), "iOS arm64e uid_t must be 32-bit");

extern int kpersona_find(const char *name, uid_t uid, uid_t *id, size_t *idlen);
extern id objc_retainAutorelease(id obj);

/* ---- Role 1: fileproviderd / LocalStorageFileProvider (FPDVolume HFSX /private/var shim) ---- */

typedef id (*rw_fp_init_statfs_fn)(id self, SEL _cmd, const struct statfs *st,
    unsigned int known_role, id volume_manager);
typedef unsigned int (*rw_fp_vol_role_fn)(Class self, SEL _cmd, const struct statfs *st);

static rw_fp_init_statfs_fn g_orig_init_with_statfs;
static rw_fp_vol_role_fn g_orig_volume_role_for_statfs;

static id
rw_fp_hook_init_with_statfs(id self, SEL _cmd, const struct statfs *st,
    unsigned int known_role, id volume_manager)
{
	rw_fp_init_statfs_fn orig = __atomic_load_n(&g_orig_init_with_statfs, __ATOMIC_ACQUIRE);

	if (orig == NULL) {
		return nil;
	}
	if (st != NULL && rw_fp_is_hfs_private_var(st->f_fstypename, st->f_mntonname)) {
		struct statfs fake = *st;
		rw_fp_spoof_statfs_apfs(fake.f_fstypename, sizeof(fake.f_fstypename));
		return orig(self, _cmd, &fake, known_role, volume_manager);
	}
	return orig(self, _cmd, st, known_role, volume_manager);
}

static unsigned int
rw_fp_hook_volume_role_for_statfs(Class self, SEL _cmd, const struct statfs *st)
{
	rw_fp_vol_role_fn orig = __atomic_load_n(&g_orig_volume_role_for_statfs, __ATOMIC_ACQUIRE);

	if (st != NULL && rw_fp_is_hfs_private_var(st->f_fstypename, st->f_mntonname)) {
		return 1u;
	}
	if (orig == NULL) {
		return 0u;
	}
	return orig(self, _cmd, st);
}

static void
rw_fp_install_fileproviderd_hooks(void)
{
	Class cls;
	Method m_init;
	Method m_role;

	cls = objc_getClass("FPDVolume");
	if (cls == Nil) {
		return;
	}
	m_init = class_getInstanceMethod(cls, sel_registerName("initWithStatFS:knownRole:volumeManager:"));
	if (m_init != NULL) {
		IMP prev = method_getImplementation(m_init);
		if (prev != NULL && prev != (IMP)rw_fp_hook_init_with_statfs) {
			__atomic_store_n(&g_orig_init_with_statfs, (rw_fp_init_statfs_fn)prev, __ATOMIC_RELEASE);
			(void)method_setImplementation(m_init, (IMP)rw_fp_hook_init_with_statfs);
		}
	}
	m_role = class_getClassMethod(cls, sel_registerName("volumeRoleForStatFS:"));
	if (m_role != NULL) {
		IMP prev = method_getImplementation(m_role);
		if (prev != NULL && prev != (IMP)rw_fp_hook_volume_role_for_statfs) {
			__atomic_store_n(&g_orig_volume_role_for_statfs, (rw_fp_vol_role_fn)prev, __ATOMIC_RELEASE);
			(void)method_setImplementation(m_role, (IMP)rw_fp_hook_volume_role_for_statfs);
		}
	}
}

/* ---- Role 2: runningboardd (RBPersonaManager real kernel-persona fallback) ---- */

typedef BOOL (*rw_fp_rb_persona_fn)(id self, SEL _cmd, id identity, id context,
    uint32_t *out_uid, id *out_uniq);

static rw_fp_rb_persona_fn g_orig_rb_persona;

static int
rw_fp_prod_kpersona_find(const char *name, uint32_t uid, uint32_t *id_out, size_t *idlen)
{
	uid_t tmp_id = (uid_t)-1;
	int rc = kpersona_find(name, (uid_t)uid, &tmp_id, idlen);

	if (id_out != NULL) {
		*id_out = (uint32_t)tmp_id;
	}
	return rc;
}

static bool
rw_fp_responds(id obj, SEL sel)
{
	if (obj == nil || sel == NULL) {
		return false;
	}
	return ((BOOL (*)(id, SEL, SEL))objc_msgSend)(obj, sel_registerName("respondsToSelector:"), sel) != NO;
}

static BOOL
rw_fp_hook_rb_persona(id self, SEL _cmd, id identity, id context,
    uint32_t *out_uid, id *out_uniq)
{
	rw_fp_rb_persona_fn orig = __atomic_load_n(&g_orig_rb_persona, __ATOMIC_ACQUIRE);
	SEL sel_persona_str;
	SEL sel_managed_persona;
	SEL sel_utf8;
	id cands[2];

	if (orig != NULL && orig(self, _cmd, identity, context, out_uid, out_uniq) != NO) {
		return YES;
	}

	sel_persona_str = sel_registerName("personaString");
	sel_managed_persona = sel_registerName("managedPersona");
	sel_utf8 = sel_registerName("UTF8String");
	cands[0] = nil;
	cands[1] = nil;

	if (identity != nil && rw_fp_responds(identity, sel_persona_str)) {
		cands[0] = ((id (*)(id, SEL))objc_msgSend)(identity, sel_persona_str);
	}
	if (context != nil && rw_fp_responds(context, sel_managed_persona)) {
		cands[1] = ((id (*)(id, SEL))objc_msgSend)(context, sel_managed_persona);
	}

	for (size_t i = 0u; i < 2u; i++) {
		id cand = cands[i];
		const char *utf8;
		uint32_t found_uid = (uint32_t)-1;

		if (cand == nil || !rw_fp_responds(cand, sel_utf8)) {
			continue;
		}
		utf8 = ((const char *(*)(id, SEL))objc_msgSend)(cand, sel_utf8);
		if (rw_fp_lookup_kernel_persona(utf8, &found_uid, rw_fp_prod_kpersona_find)) {
			if (out_uid != NULL) {
				*out_uid = found_uid;
			}
			if (out_uniq != NULL) {
				*out_uniq = objc_retainAutorelease(cand);
			}
			return YES;
		}
	}

	return NO;
}

static void
rw_fp_install_runningboardd_hooks(void)
{
	Class cls;
	Method m_persona;

	cls = objc_getClass("RBPersonaManager");
	if (cls == Nil) {
		(void)dlopen("/System/Library/PrivateFrameworks/RunningBoard.framework/RunningBoard", RTLD_LAZY | RTLD_LOCAL);
		cls = objc_getClass("RBPersonaManager");
	}
	if (cls == Nil) {
		return;
	}
	m_persona = class_getInstanceMethod(cls,
	    sel_registerName("personaForIdentity:context:personaUID:personaUniqueString:"));
	if (m_persona != NULL) {
		IMP prev = method_getImplementation(m_persona);
		if (prev != NULL && prev != (IMP)rw_fp_hook_rb_persona) {
			__atomic_store_n(&g_orig_rb_persona, (rw_fp_rb_persona_fn)prev, __ATOMIC_RELEASE);
			(void)method_setImplementation(m_persona, (IMP)rw_fp_hook_rb_persona);
		}
	}
}

/* ---- Role 3: SharingUIService / SharingViewService / QuickLookUIExtension / Preview ---- */

static char g_rw_fp_crash_proc[64];
static int g_rw_fp_crash_busy;

static int
rw_fp_prod_setenv(const char *name, const char *value, int overwrite, void *ctx)
{
	(void)ctx;
	return setenv(name, value, overwrite);
}

static void
rw_fp_apply_caenv_from_bootargs(void)
{
	char args[2048];
	size_t size = sizeof(args) - 1u;

	memset(args, 0, sizeof(args));
	if (sysctlbyname("kern.bootargs", args, &size, NULL, 0) != 0) {
		return;
	}
	if (size >= sizeof(args)) {
		size = sizeof(args) - 1u;
	}
	args[size] = '\0';
	(void)rw_fp_parse_caenv(args, rw_fp_prod_setenv, NULL);
}

static void
rw_fp_fatal_sig(int sig, siginfo_t *info, void *uctx)
{
	char line[256];
	size_t n;
	int fd;
	uintptr_t addr = 0u;

	(void)uctx;
	if (__atomic_exchange_n(&g_rw_fp_crash_busy, 1, __ATOMIC_ACQ_REL) == 0) {
		if (info != NULL) {
			addr = (uintptr_t)info->si_addr;
		}
		n = rw_fp_format_crash_line(line, sizeof(line), g_rw_fp_crash_proc,
		    (int)getpid(), sig, addr);
		if (n > 0u) {
			fd = open("/private/var/tmp/crash.log",
			    O_WRONLY | O_CREAT | O_APPEND | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC, 0644);
			if (fd >= 0) {
				struct stat st;
				if (fstat(fd, &st) == 0 && S_ISREG(st.st_mode)) {
					ssize_t ignored = write(fd, line, n);
					(void)ignored;
				}
				(void)close(fd);
			}
		}
	}
	(void)signal(sig, SIG_DFL);
	(void)raise(sig);
}

static void
rw_fp_install_ui_crash_logger(const char *prog)
{
	static const int fatal_sigs[] = { SIGSEGV, SIGBUS, SIGABRT, SIGILL, SIGTRAP };
	struct sigaction sa;
	size_t n;

	if (prog != NULL && prog[0] != '\0') {
		n = strlen(prog);
		if (n >= sizeof(g_rw_fp_crash_proc)) {
			n = sizeof(g_rw_fp_crash_proc) - 1u;
		}
		memcpy(g_rw_fp_crash_proc, prog, n);
		g_rw_fp_crash_proc[n] = '\0';
	} else {
		memcpy(g_rw_fp_crash_proc, "unknown", 8u);
	}

	memset(&sa, 0, sizeof(sa));
	sa.sa_sigaction = rw_fp_fatal_sig;
	sa.sa_flags = SA_SIGINFO | SA_RESETHAND;
	sigemptyset(&sa.sa_mask);
	for (size_t i = 0u; i < sizeof(fatal_sigs) / sizeof(fatal_sigs[0]); i++) {
		(void)sigaction(fatal_sigs[i], &sa, NULL);
	}
}

static int
rw_fp_big_pthread_create(pthread_t *thread, const pthread_attr_t *attr,
    void *(*start)(void *), void *arg)
{
	int mode = __atomic_load_n(&g_fp_big_stack_mode, __ATOMIC_ACQUIRE);
	const char *prog = NULL;
	size_t stack = 0u;

	if (mode < 0) {
		prog = getprogname();
		mode = (rw_fp_is_ui_service_prog(prog) || rw_fp_is_voicememos_prog(prog)) ? 1 : 0;
		__atomic_store_n(&g_fp_big_stack_mode, mode, __ATOMIC_RELEASE);
	}
	if (mode == 0) {
		return pthread_create(thread, attr, start, arg);
	}
	if (prog == NULL) {
		prog = getprogname();
	}
	if (attr != NULL) {
		(void)pthread_attr_getstacksize(attr, &stack);
	}
	if (rw_fp_should_boost_stack(prog, stack)) {
		pthread_attr_t own;

		if (pthread_attr_init(&own) == 0) {
			if (attr != NULL) {
				own = *attr;
			}
			if (pthread_attr_setstacksize(&own, RW_FP_BIG_STACK) == 0) {
				int rc = pthread_create(thread, &own, start, arg);
				(void)pthread_attr_destroy(&own);
				return rc;
			}
			(void)pthread_attr_destroy(&own);
		}
	}
	return pthread_create(thread, attr, start, arg);
}

__attribute__((used)) static struct {
	const void *replacement;
	const void *original;
} rw_fp_interposers[] __attribute__((section("__DATA,__interpose"))) = {
	{ (const void *)(uintptr_t)&rw_fp_big_pthread_create, (const void *)(uintptr_t)&pthread_create },
};

/* ---- Role 4: VoiceMemos (spatial-capture bypass -> native VMRecordingEngine) ---- */

typedef BOOL (*rw_fp_vm_bool_fn)(id self, SEL _cmd);
typedef long (*rw_fp_vm_long_fn)(id self, SEL _cmd);

static rw_fp_vm_long_fn g_orig_vm_channel_cfg;
static int g_vm_svc_hooked;
static int g_vm_cfg_hooked;

static BOOL
rw_fp_hook_vm_spatial_pref(id self, SEL _cmd)
{
	(void)self;
	(void)_cmd;
	return NO;
}

static long
rw_fp_hook_vm_channel_cfg(id self, SEL _cmd)
{
	rw_fp_vm_long_fn orig = __atomic_load_n(&g_orig_vm_channel_cfg, __ATOMIC_ACQUIRE);

	if (orig == NULL) {
		return 0L;
	}
	return rw_fp_vm_map_channel_config(orig(self, _cmd));
}

static void
rw_fp_vm_note(const char *what)
{
	char line[96];
	size_t pos = 0u;

	line[0] = '\0';
	rw_fp_append_cstr(line, sizeof(line), &pos, "[redwood26_fp] VoiceMemos ");
	rw_fp_append_cstr(line, sizeof(line), &pos, what);
	rw_fp_append_cstr(line, sizeof(line), &pos, " svc=");
	rw_fp_append_dec(line, sizeof(line), &pos, __atomic_load_n(&g_vm_svc_hooked, __ATOMIC_ACQUIRE));
	rw_fp_append_cstr(line, sizeof(line), &pos, " cfg=");
	rw_fp_append_dec(line, sizeof(line), &pos, __atomic_load_n(&g_vm_cfg_hooked, __ATOMIC_ACQUIRE));
	rw_fp_append_bytes(line, sizeof(line), &pos, "\n", 1u);
	{
		ssize_t ignored = write(STDERR_FILENO, line, pos);
		(void)ignored;
	}
}

/* Idempotent: each hook is installed at most once (CAS on its flag). Returns true when both are in. */
static bool
rw_fp_vm_try_install(void)
{
	if (__atomic_load_n(&g_vm_svc_hooked, __ATOMIC_ACQUIRE) == 0) {
		Class svc = objc_getClass("VMAudioService");
		Method m;

		if (svc == Nil) {
			svc = objc_getClass("_TtC10VoiceMemos14VMAudioService");
		}
		m = (svc != Nil) ? class_getInstanceMethod(svc, sel_registerName("_userPreferenceIsSpatialCapture")) : NULL;
		if (m != NULL) {
			int expect = 0;

			if (__atomic_compare_exchange_n(&g_vm_svc_hooked, &expect, 1, false,
			    __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) {
				(void)method_setImplementation(m, (IMP)rw_fp_hook_vm_spatial_pref);
			}
		}
	}
	if (__atomic_load_n(&g_vm_cfg_hooked, __ATOMIC_ACQUIRE) == 0) {
		Class ud = objc_getClass("NSUserDefaults");
		Method m = (ud != Nil) ? class_getInstanceMethod(ud, sel_registerName("rc_channelConfiguration")) : NULL;

		if (m != NULL) {
			int expect = 0;

			if (__atomic_compare_exchange_n(&g_vm_cfg_hooked, &expect, 1, false,
			    __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) {
				IMP prev = method_getImplementation(m);

				__atomic_store_n(&g_orig_vm_channel_cfg, (rw_fp_vm_long_fn)prev, __ATOMIC_RELEASE);
				(void)method_setImplementation(m, (IMP)rw_fp_hook_vm_channel_cfg);
			}
		}
	}
	return __atomic_load_n(&g_vm_svc_hooked, __ATOMIC_ACQUIRE) != 0 &&
	       __atomic_load_n(&g_vm_cfg_hooked, __ATOMIC_ACQUIRE) != 0;
}

/* Late-loaded image (VoiceMemos.framework not yet mapped at constructor time): retry, then stop. */
static void
rw_fp_vm_add_image(const struct mach_header *mh, intptr_t slide)
{
	(void)slide;
	bool in_reg = __atomic_load_n(&g_fp_in_add_image_register, __ATOMIC_ACQUIRE) != 0;
	bool done = __atomic_load_n(&g_vm_svc_hooked, __ATOMIC_ACQUIRE) != 0 &&
	    __atomic_load_n(&g_vm_cfg_hooked, __ATOMIC_ACQUIRE) != 0;
	if (in_reg || done) {
		return;
	}
	uint32_t ftype = 0u;
	const char *base = NULL;
	rw_fp_image_inspect(mh, &ftype, &base);
	if (!rw_fp_vm_image_wants_probe(false, false, ftype, base != NULL, base)) {
		return;
	}
	if (rw_fp_vm_try_install()) {
		rw_fp_vm_note("spatial-bypass late");
	}
}

static void
rw_fp_install_voicememos_hooks(void)
{
	if (!rw_fp_vm_bypass_enabled(getenv("HAKIOS_VM_SPATIAL"))) {
		rw_fp_vm_note("spatial-bypass skipped (HAKIOS_VM_SPATIAL=1)");
		return;
	}
	if (rw_fp_vm_try_install()) {
		rw_fp_vm_note("spatial-bypass");
		return;
	}
	__atomic_store_n(&g_fp_in_add_image_register, 1, __ATOMIC_RELEASE);
	_dyld_register_func_for_add_image(rw_fp_vm_add_image);
	__atomic_store_n(&g_fp_in_add_image_register, 0, __ATOMIC_RELEASE);
	if (rw_fp_vm_try_install()) {
		rw_fp_vm_note("spatial-bypass late");
	} else if (rw_fp_verbose_enabled(getenv("RW_FP_VERBOSE"))) {
		rw_fp_vm_note("spatial-bypass pending");
	}
}

/* ---- Role 5: MobileInstallation (HFSX /private/var APFS & clonefile compat) ---- */

typedef BOOL (*rw_fp_mi_volinfo_fn)(id self, SEL _cmd, rw_mi_volume_info_t *info, id url, id *err);
typedef BOOL (*rw_fp_mi_copy_fn)(id self, SEL _cmd, id src, id dst, BOOL fail_if_missing,
    BOOL always_clone, BOOL ignore_errors, id *err);
typedef id (*rw_fp_mi_stage_copy_fn)(id self, SEL _cmd, id url, id item_name, id staging_dir,
    int staging_mode, uint32_t uid, uint32_t gid, int data_protection_class,
    BOOL *has_symlink, id *err);
typedef id (*rw_fp_mi_stage_url_fn)(id self, SEL _cmd, id url, id item_name, id staging_dir,
    int staging_mode, uint32_t uid, uint32_t gid, BOOL *has_symlink, id *err);
typedef BOOL (*rw_fp_mi_set_dp_fn)(id self, SEL _cmd, id url, long to_class, id predicate, id *err);
typedef BOOL (*rw_fp_mi_validate_sinf_fn)(id self, SEL _cmd, id *err);
typedef BOOL (*rw_fp_mi_finalize_fn)(id self, SEL _cmd, id *err);

static rw_fp_mi_volinfo_fn g_orig_mi_volinfo;
static rw_fp_mi_copy_fn g_orig_mi_copy;
static rw_fp_mi_stage_copy_fn g_orig_mi_stage_copy;
static rw_fp_mi_stage_url_fn g_orig_mi_stage_url;
static rw_fp_mi_set_dp_fn g_orig_mi_set_dp;
static rw_fp_mi_validate_sinf_fn g_orig_mi_validate_sinf;
static rw_fp_mi_finalize_fn g_orig_mi_finalize;

static int g_mi_volinfo_hooked;
static int g_mi_copy_hooked;
static int g_mi_stage_copy_hooked;
static int g_mi_stage_url_hooked;
static int g_mi_set_dp_hooked;
static int g_mi_validate_sinf_hooked;
static int g_mi_finalize_hooked;
static int g_mi_apfs_opt_hooked;
static uint32_t g_mi_fpdec_req_seq;

static BOOL
rw_fp_hook_mi_volinfo(id self, SEL _cmd, rw_mi_volume_info_t *info, id url, id *err)
{
	rw_fp_mi_volinfo_fn orig = __atomic_load_n(&g_orig_mi_volinfo, __ATOMIC_ACQUIRE);
	BOOL ok;

	if (orig == NULL) {
		return NO;
	}
	ok = orig(self, _cmd, info, url, err);
	if (ok != NO && info != NULL) {
		(void)rw_fp_mi_spoof_volume_info(info);
	}
	return ok;
}

static BOOL
rw_fp_hook_mi_copy(id self, SEL _cmd, id src, id dst, BOOL fail_if_missing,
    BOOL always_clone, BOOL ignore_errors, id *err)
{
	rw_fp_mi_copy_fn orig = __atomic_load_n(&g_orig_mi_copy, __ATOMIC_ACQUIRE);

	(void)always_clone;
	if (orig == NULL) {
		return NO;
	}
	return orig(self, _cmd, src, dst, fail_if_missing, NO, ignore_errors, err);
}

static id
rw_fp_hook_mi_stage_copy(id self, SEL _cmd, id url, id item_name, id staging_dir,
    int staging_mode, uint32_t uid, uint32_t gid, int data_protection_class,
    BOOL *has_symlink, id *err)
{
	rw_fp_mi_stage_copy_fn orig = __atomic_load_n(&g_orig_mi_stage_copy, __ATOMIC_ACQUIRE);

	if (orig == NULL) {
		return nil;
	}
	return orig(self, _cmd, url, item_name, staging_dir,
	    rw_fp_mi_map_staging_mode(staging_mode), uid, gid, data_protection_class,
	    has_symlink, err);
}

static id
rw_fp_hook_mi_stage_url(id self, SEL _cmd, id url, id item_name, id staging_dir,
    int staging_mode, uint32_t uid, uint32_t gid, BOOL *has_symlink, id *err)
{
	rw_fp_mi_stage_url_fn orig = __atomic_load_n(&g_orig_mi_stage_url, __ATOMIC_ACQUIRE);

	if (orig == NULL) {
		return nil;
	}
	return orig(self, _cmd, url, item_name, staging_dir,
	    rw_fp_mi_map_staging_mode(staging_mode), uid, gid, has_symlink, err);
}

static BOOL
rw_fp_hook_mi_perform_apfs_clone(id self, SEL _cmd)
{
	(void)self;
	(void)_cmd;
	return NO;
}

static void
rw_fp_error_domain_and_code(id err_obj, const char **domain_out, long *code_out)
{
	SEL sel_domain;
	SEL sel_code;
	SEL sel_utf8;

	if (domain_out != NULL) {
		*domain_out = NULL;
	}
	if (code_out != NULL) {
		*code_out = 0L;
	}
	if (err_obj == nil) {
		return;
	}
	sel_domain = sel_registerName("domain");
	sel_code = sel_registerName("code");
	sel_utf8 = sel_registerName("UTF8String");
	if (domain_out != NULL && rw_fp_responds(err_obj, sel_domain)) {
		id dom = ((id (*)(id, SEL))objc_msgSend)(err_obj, sel_domain);
		if (dom != nil && rw_fp_responds(dom, sel_utf8)) {
			*domain_out = ((const char *(*)(id, SEL))objc_msgSend)(dom, sel_utf8);
		}
	}
	if (code_out != NULL && rw_fp_responds(err_obj, sel_code)) {
		*code_out = ((long (*)(id, SEL))objc_msgSend)(err_obj, sel_code);
	}
}

static BOOL
rw_fp_hook_mi_set_dp(id self, SEL _cmd, id url, long to_class, id predicate, id *err)
{
	rw_fp_mi_set_dp_fn orig = __atomic_load_n(&g_orig_mi_set_dp, __ATOMIC_ACQUIRE);
	id local_err = nil;
	BOOL ok;

	if (orig == NULL) {
		return NO;
	}
	ok = orig(self, _cmd, url, to_class, predicate, &local_err);
	if (ok != NO) {
		if (err != NULL) {
			*err = local_err;
		}
		return ok;
	}
	if (url != nil && local_err != nil) {
		SEL sel_path = sel_registerName("path");
		SEL sel_utf8 = sel_registerName("UTF8String");
		const char *path = NULL;
		const char *dom = NULL;
		long code = 0L;

		if (rw_fp_responds(url, sel_path)) {
			id path_obj = ((id (*)(id, SEL))objc_msgSend)(url, sel_path);
			if (path_obj != nil && rw_fp_responds(path_obj, sel_utf8)) {
				path = ((const char *(*)(id, SEL))objc_msgSend)(path_obj, sel_utf8);
			}
		}
		rw_fp_error_domain_and_code(local_err, &dom, &code);
		if (rw_fp_mi_should_ignore_dp_error(path, dom, code)) {
			if (err != NULL) {
				*err = nil;
			}
			return YES;
		}
	}
	if (err != NULL) {
		*err = local_err;
	}
	return NO;
}

static BOOL
rw_fp_hook_mi_validate_sinf(id self, SEL _cmd, id *err)
{
	rw_fp_mi_validate_sinf_fn orig = __atomic_load_n(&g_orig_mi_validate_sinf, __ATOMIC_ACQUIRE);
	id local_err = nil;
	BOOL ok;

	if (orig == NULL) {
		return NO;
	}
	ok = orig(self, _cmd, &local_err);
	if (ok != NO) {
		if (err != NULL) {
			*err = local_err;
		}
		return ok;
	}
	if (local_err != nil) {
		const char *dom = NULL;
		long code = 0L;

		rw_fp_error_domain_and_code(local_err, &dom, &code);
		if (rw_fp_mi_should_ignore_sinf_error(getprogname(), dom, code)) {
			if (err != NULL) {
				*err = nil;
			}
			return YES;
		}
	}
	if (err != NULL) {
		*err = local_err;
	}
	return NO;
}

static bool
rw_fp_mi_is_installd(void)
{
	int cached = __atomic_load_n(&g_fp_mi_installd_cached, __ATOMIC_ACQUIRE);
	if (cached < 0) {
		const char *prog = getprogname();
		cached = (prog != NULL && strcmp(prog, "installd") == 0) ? 1 : 0;
		__atomic_store_n(&g_fp_mi_installd_cached, cached, __ATOMIC_RELEASE);
	}
	return cached != 0;
}

static const char *
rw_fp_mi_url_fsrep(id url)
{
	if (url == nil) return NULL;
	SEL sel_fs = sel_registerName("fileSystemRepresentation");
	if (rw_fp_responds(url, sel_fs)) {
		return ((const char *(*)(id, SEL))objc_msgSend)(url, sel_fs);
	}
	SEL sel_path = sel_registerName("path");
	SEL sel_utf8 = sel_registerName("UTF8String");
	if (rw_fp_responds(url, sel_path)) {
		id p = ((id (*)(id, SEL))objc_msgSend)(url, sel_path);
		if (p != nil && rw_fp_responds(p, sel_utf8)) {
			return ((const char *(*)(id, SEL))objc_msgSend)(p, sel_utf8);
		}
	}
	return NULL;
}

static bool
rw_fp_mi_find_app_in_container_dir(const char *container_path, char *out, size_t cap)
{
	if (container_path == NULL || container_path[0] != '/') return false;
	int dfd = open(container_path, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
	if (dfd < 0) return false;
	DIR *d = fdopendir(dfd);
	if (d == NULL) {
		close(dfd);
		return false;
	}
	struct dirent *de;
	bool found = false;
	while ((de = readdir(d)) != NULL) {
		size_t nl = strlen(de->d_name);
		if (de->d_name[0] == '.' || !rw_fp_mi_has_app_suffix(de->d_name, nl)) {
			continue;
		}
		char cand[1024];
		int n = snprintf(cand, sizeof(cand), "%s/%s", container_path, de->d_name);
		if (n > 0 && (size_t)n < sizeof(cand) &&
		    rw_fp_mi_normalize_app_bundle_path(cand, out, cap)) {
			found = true;
			break;
		}
	}
	closedir(d);
	return found;
}

static bool
rw_fp_mi_resolve_live_bundle_path(id installable, char *out, size_t cap)
{
	SEL sel_bc = sel_registerName("bundleContainer");
	SEL sel_bun = sel_registerName("bundle");
	SEL sel_burl = sel_registerName("bundleURL");
	SEL sel_curl = sel_registerName("containerURL");
	SEL sel_je = sel_registerName("journalEntry");

	id bc = rw_fp_responds(installable, sel_bc)
	    ? ((id (*)(id, SEL))objc_msgSend)(installable, sel_bc) : nil;
	if (bc != nil && rw_fp_responds(bc, sel_bun)) {
		id b = ((id (*)(id, SEL))objc_msgSend)(bc, sel_bun);
		if (b != nil && rw_fp_responds(b, sel_burl)) {
			const char *p = rw_fp_mi_url_fsrep(((id (*)(id, SEL))objc_msgSend)(b, sel_burl));
			if (p != NULL && rw_fp_mi_normalize_app_bundle_path(p, out, cap)) {
				return true;
			}
		}
	}
	if (rw_fp_responds(installable, sel_bun)) {
		id b = ((id (*)(id, SEL))objc_msgSend)(installable, sel_bun);
		if (b != nil && rw_fp_responds(b, sel_burl)) {
			const char *p = rw_fp_mi_url_fsrep(((id (*)(id, SEL))objc_msgSend)(b, sel_burl));
			if (p != NULL && rw_fp_mi_normalize_app_bundle_path(p, out, cap)) {
				return true;
			}
		}
	}
	if (bc != nil && rw_fp_responds(bc, sel_curl)) {
		const char *cp = rw_fp_mi_url_fsrep(((id (*)(id, SEL))objc_msgSend)(bc, sel_curl));
		if (rw_fp_mi_find_app_in_container_dir(cp, out, cap)) {
			return true;
		}
	}
	if (rw_fp_responds(installable, sel_je)) {
		id je = ((id (*)(id, SEL))objc_msgSend)(installable, sel_je);
		if (je != nil && rw_fp_responds(je, sel_bc)) {
			id jbc = ((id (*)(id, SEL))objc_msgSend)(je, sel_bc);
			if (jbc != nil && rw_fp_responds(jbc, sel_curl)) {
				const char *cp = rw_fp_mi_url_fsrep(((id (*)(id, SEL))objc_msgSend)(jbc, sel_curl));
				if (rw_fp_mi_find_app_in_container_dir(cp, out, cap)) {
					return true;
				}
			}
		}
	}
	return false;
}

static bool
rw_fp_mi_try_http_decrypt(const char *bundle_path)
{
	int fd = socket(AF_INET, SOCK_STREAM, 0);
	if (fd < 0) return false;
	(void)fcntl(fd, F_SETFD, FD_CLOEXEC);
	int fl = fcntl(fd, F_GETFL, 0);
	if (fl >= 0) (void)fcntl(fd, F_SETFL, fl | O_NONBLOCK);

	struct sockaddr_in sa;
	memset(&sa, 0, sizeof(sa));
	sa.sin_family = AF_INET;
	sa.sin_port = htons(6969);
	sa.sin_addr.s_addr = htonl(INADDR_LOOPBACK);

	int rc = connect(fd, (struct sockaddr *)&sa, sizeof(sa));
	if (rc < 0 && errno != EINPROGRESS) {
		close(fd);
		return false;
	}
	if (rc < 0) {
		struct pollfd pfd;
		pfd.fd = fd;
		pfd.events = POLLOUT;
		pfd.revents = 0;
		int pr = poll(&pfd, 1, 1500);
		int soerr = 0;
		socklen_t slen = sizeof(soerr);
		if (pr <= 0 || getsockopt(fd, SOL_SOCKET, SO_ERROR, &soerr, &slen) != 0 || soerr != 0) {
			close(fd);
			return false;
		}
	}
	if (fl >= 0) (void)fcntl(fd, F_SETFL, fl & ~O_NONBLOCK);
	struct timeval stv = { 5, 0 };
	struct timeval rtv = { 45, 0 };
	(void)setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &stv, sizeof(stv));
	(void)setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &rtv, sizeof(rtv));

	size_t blen = strlen(bundle_path);
	char req[1408];
	int rlen = snprintf(req, sizeof(req),
	    "POST /v1/fairplay/decrypt HTTP/1.1\r\n"
	    "Host: 127.0.0.1:6969\r\n"
	    "Content-Type: text/plain\r\n"
	    "Content-Length: %zu\r\n"
	    "Connection: close\r\n\r\n%s",
	    blen, bundle_path);
	if (rlen <= 0 || (size_t)rlen >= sizeof(req)) {
		close(fd);
		return false;
	}
	size_t off = 0u;
	while (off < (size_t)rlen) {
		ssize_t nw = send(fd, req + off, (size_t)rlen - off, 0);
		if (nw < 0 && errno == EINTR) continue;
		if (nw <= 0) {
			close(fd);
			return false;
		}
		off += (size_t)nw;
	}
	char resp[512];
	size_t got = 0u;
	for (;;) {
		ssize_t nr = recv(fd, resp + got, sizeof(resp) - 1u - got, 0);
		if (nr < 0 && errno == EINTR) continue;
		if (nr <= 0) break;
		got += (size_t)nr;
		if (got >= sizeof(resp) - 1u) {
			/* Drain remainder without buffering */
			char drain[256];
			while (recv(fd, drain, sizeof(drain), 0) > 0) {}
			break;
		}
	}
	close(fd);
	resp[got] = '\0';
	return got >= 12u && strncmp(resp, "HTTP/1.", 7u) == 0 && strstr(resp, " 200 ") != NULL;
}

static void
rw_fp_mi_sync_decrypt_bundle(const char *bundle_path)
{
	if (bundle_path == NULL || bundle_path[0] == '\0') return;
	if (rw_fp_mi_try_http_decrypt(bundle_path)) {
		return;
	}
	/* Sandbox-proof fallback: atomic req file in apps_root wakes redwood_anisetted kqueue immediately (0 ms debounce). */
	char tmp_path[192], req_path[192];
	uint32_t seq = __atomic_fetch_add(&g_mi_fpdec_req_seq, 1u, __ATOMIC_RELAXED) + 1u;
	if (!rw_fp_mi_format_req_paths(RW_FP_APPS_ROOT_PRIV, (int)getpid(), seq,
	    tmp_path, sizeof(tmp_path), req_path, sizeof(req_path))) {
		return;
	}
	int fd = open(tmp_path, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0644);
	if (fd < 0) return;
	size_t blen = strlen(bundle_path);
	bool wr_ok = true;
	size_t off = 0u;
	while (off < blen) {
		ssize_t nw = write(fd, bundle_path + off, blen - off);
		if (nw < 0 && errno == EINTR) continue;
		if (nw <= 0) { wr_ok = false; break; }
		off += (size_t)nw;
	}
	if (wr_ok) {
		const char nl = '\n';
		ssize_t nw = write(fd, &nl, 1u);
		if (nw != 1) wr_ok = false;
	}
	(void)fchmod(fd, 0644);
	if (close(fd) != 0) wr_ok = false;
	if (!wr_ok || rename(tmp_path, req_path) != 0) {
		(void)unlink(tmp_path);
		return;
	}
	/* Wait bounded up to 45s in 50ms steps until redwood_anisetted finishes decryption and unlinks req_path. */
	for (unsigned step = 0u; step < 900u; step++) {
		if (access(req_path, F_OK) != 0) {
			return;
		}
		(void)usleep(50000u);
	}
	(void)unlink(req_path);
}

static BOOL
rw_fp_hook_mi_finalize_install(id self, SEL _cmd, id *err)
{
	rw_fp_mi_finalize_fn orig = __atomic_load_n(&g_orig_mi_finalize, __ATOMIC_ACQUIRE);
	BOOL ok;

	if (orig == NULL) {
		return NO;
	}
	ok = orig(self, _cmd, err);
	if (ok == NO || self == nil) {
		return ok;
	}
	SEL sel_ph = sel_registerName("isPlaceholderInstall");
	if (rw_fp_responds(self, sel_ph) && ((BOOL (*)(id, SEL))objc_msgSend)(self, sel_ph) != NO) {
		return YES;
	}
	/* Zero-overhead fast exit when no FairPlay credentials are installed on device. */
	if (access(RW_FP_ARMED_MARKER_PATH, F_OK) != 0) {
		return YES;
	}
	char bundle_path[1024];
	if (!rw_fp_mi_resolve_live_bundle_path(self, bundle_path, sizeof(bundle_path))) {
		return YES;
	}
	char sc_dir[1056];
	int sn = snprintf(sc_dir, sizeof(sc_dir), "%s/SC_Info", bundle_path);
	struct stat scst;
	if (sn <= 0 || (size_t)sn >= sizeof(sc_dir) || stat(sc_dir, &scst) != 0 || !S_ISDIR(scst.st_mode)) {
		return YES;
	}
	rw_fp_mi_sync_decrypt_bundle(bundle_path);
	return YES;
}

static bool
rw_fp_mi_all_hooked(void)
{
	bool base = __atomic_load_n(&g_mi_volinfo_hooked, __ATOMIC_ACQUIRE) != 0 &&
	    __atomic_load_n(&g_mi_copy_hooked, __ATOMIC_ACQUIRE) != 0 &&
	    __atomic_load_n(&g_mi_stage_copy_hooked, __ATOMIC_ACQUIRE) != 0 &&
	    __atomic_load_n(&g_mi_stage_url_hooked, __ATOMIC_ACQUIRE) != 0 &&
	    __atomic_load_n(&g_mi_set_dp_hooked, __ATOMIC_ACQUIRE) != 0 &&
	    __atomic_load_n(&g_mi_apfs_opt_hooked, __ATOMIC_ACQUIRE) != 0;

	if (!base) {
		return false;
	}
	if (rw_fp_mi_is_installd()) {
		return __atomic_load_n(&g_mi_validate_sinf_hooked, __ATOMIC_ACQUIRE) != 0 &&
		    __atomic_load_n(&g_mi_finalize_hooked, __ATOMIC_ACQUIRE) != 0;
	}
	return true;
}

/* Idempotent & race-free: each hook installs at most once via CAS, publishing orig before swap. */
static bool
rw_fp_mi_try_install(void)
{
	Class fm = objc_getClass("MIFileManager");
	Class opt = objc_getClass("MIInstallOptions");

	if (fm != Nil) {
		if (__atomic_load_n(&g_mi_volinfo_hooked, __ATOMIC_ACQUIRE) == 0) {
			Method m = class_getInstanceMethod(fm, sel_registerName("copyVolumeInfo:forURL:error:"));
			if (m != NULL) {
				int expect = 0;
				if (__atomic_compare_exchange_n(&g_mi_volinfo_hooked, &expect, 1, false,
				    __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) {
					IMP prev = method_getImplementation(m);
					__atomic_store_n(&g_orig_mi_volinfo, (rw_fp_mi_volinfo_fn)prev, __ATOMIC_RELEASE);
					(void)method_setImplementation(m, (IMP)rw_fp_hook_mi_volinfo);
				}
			}
		}
		if (__atomic_load_n(&g_mi_copy_hooked, __ATOMIC_ACQUIRE) == 0) {
			Method m = class_getInstanceMethod(fm,
			    sel_registerName("_copyItemAtURL:toURL:failIfSrcMissing:alwaysClone:ignoreErrors:error:"));
			if (m != NULL) {
				int expect = 0;
				if (__atomic_compare_exchange_n(&g_mi_copy_hooked, &expect, 1, false,
				    __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) {
					IMP prev = method_getImplementation(m);
					__atomic_store_n(&g_orig_mi_copy, (rw_fp_mi_copy_fn)prev, __ATOMIC_RELEASE);
					(void)method_setImplementation(m, (IMP)rw_fp_hook_mi_copy);
				}
			}
		}
		if (__atomic_load_n(&g_mi_stage_copy_hooked, __ATOMIC_ACQUIRE) == 0) {
			Method m = class_getInstanceMethod(fm,
			    sel_registerName("_stageURLByCopying:toItemName:inStagingDir:stagingMode:settingUID:gid:dataProtectionClass:hasSymlink:error:"));
			if (m != NULL) {
				int expect = 0;
				if (__atomic_compare_exchange_n(&g_mi_stage_copy_hooked, &expect, 1, false,
				    __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) {
					IMP prev = method_getImplementation(m);
					__atomic_store_n(&g_orig_mi_stage_copy, (rw_fp_mi_stage_copy_fn)prev, __ATOMIC_RELEASE);
					(void)method_setImplementation(m, (IMP)rw_fp_hook_mi_stage_copy);
				}
			}
		}
		if (__atomic_load_n(&g_mi_stage_url_hooked, __ATOMIC_ACQUIRE) == 0) {
			Method m = class_getInstanceMethod(fm,
			    sel_registerName("stageURL:toItemName:inStagingDir:stagingMode:settingUID:gid:hasSymlink:error:"));
			if (m != NULL) {
				int expect = 0;
				if (__atomic_compare_exchange_n(&g_mi_stage_url_hooked, &expect, 1, false,
				    __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) {
					IMP prev = method_getImplementation(m);
					__atomic_store_n(&g_orig_mi_stage_url, (rw_fp_mi_stage_url_fn)prev, __ATOMIC_RELEASE);
					(void)method_setImplementation(m, (IMP)rw_fp_hook_mi_stage_url);
				}
			}
		}
		if (__atomic_load_n(&g_mi_set_dp_hooked, __ATOMIC_ACQUIRE) == 0) {
			Method m = class_getInstanceMethod(fm,
			    sel_registerName("setDataProtectionClassOfItemAtURL:toClass:ifPredicate:error:"));
			if (m != NULL) {
				int expect = 0;
				if (__atomic_compare_exchange_n(&g_mi_set_dp_hooked, &expect, 1, false,
				    __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) {
					IMP prev = method_getImplementation(m);
					__atomic_store_n(&g_orig_mi_set_dp, (rw_fp_mi_set_dp_fn)prev, __ATOMIC_RELEASE);
					(void)method_setImplementation(m, (IMP)rw_fp_hook_mi_set_dp);
				}
			}
		}
	}
	if (opt != Nil && __atomic_load_n(&g_mi_apfs_opt_hooked, __ATOMIC_ACQUIRE) == 0) {
		Method m = class_getInstanceMethod(opt, sel_registerName("performAPFSClone"));
		if (m != NULL) {
			int expect = 0;
			if (__atomic_compare_exchange_n(&g_mi_apfs_opt_hooked, &expect, 1, false,
			    __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) {
				(void)method_setImplementation(m, (IMP)rw_fp_hook_mi_perform_apfs_clone);
			}
		}
	}
	if (rw_fp_mi_is_installd() && __atomic_load_n(&g_mi_validate_sinf_hooked, __ATOMIC_ACQUIRE) == 0) {
		Class eb = objc_getClass("MIExecutableBundle");
		Method m = (eb != Nil) ? class_getInstanceMethod(eb, sel_registerName("validateSinfWithError:")) : NULL;
		if (m != NULL) {
			int expect = 0;
			if (__atomic_compare_exchange_n(&g_mi_validate_sinf_hooked, &expect, 1, false,
			    __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) {
				IMP prev = method_getImplementation(m);
				__atomic_store_n(&g_orig_mi_validate_sinf, (rw_fp_mi_validate_sinf_fn)prev, __ATOMIC_RELEASE);
				(void)method_setImplementation(m, (IMP)rw_fp_hook_mi_validate_sinf);
			}
		}
	}
	if (rw_fp_mi_is_installd() && __atomic_load_n(&g_mi_finalize_hooked, __ATOMIC_ACQUIRE) == 0) {
		Class ib = objc_getClass("MIInstallableBundle");
		Method m = (ib != Nil) ? class_getInstanceMethod(ib, sel_registerName("finalizeInstallationWithError:")) : NULL;
		if (m != NULL) {
			int expect = 0;
			if (__atomic_compare_exchange_n(&g_mi_finalize_hooked, &expect, 1, false,
			    __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) {
				IMP prev = method_getImplementation(m);
				__atomic_store_n(&g_orig_mi_finalize, (rw_fp_mi_finalize_fn)prev, __ATOMIC_RELEASE);
				(void)method_setImplementation(m, (IMP)rw_fp_hook_mi_finalize_install);
			}
		}
	}
	return rw_fp_mi_all_hooked();
}

static void
rw_fp_mi_add_image(const struct mach_header *mh, intptr_t slide)
{
	(void)slide;
	bool in_reg = __atomic_load_n(&g_fp_in_add_image_register, __ATOMIC_ACQUIRE) != 0;
	bool done = rw_fp_mi_all_hooked();
	if (in_reg || done) {
		return;
	}
	uint32_t ftype = 0u;
	const char *base = NULL;
	rw_fp_image_inspect(mh, &ftype, &base);
	if (!rw_fp_mi_image_wants_probe(false, false, ftype, base != NULL, base)) {
		return;
	}
	(void)rw_fp_mi_try_install();
}

static void
rw_fp_install_mi_hooks(void)
{
	if (rw_fp_mi_try_install()) {
		return;
	}
	__atomic_store_n(&g_fp_in_add_image_register, 1, __ATOMIC_RELEASE);
	_dyld_register_func_for_add_image(rw_fp_mi_add_image);
	__atomic_store_n(&g_fp_in_add_image_register, 0, __ATOMIC_RELEASE);
	(void)rw_fp_mi_try_install();
}

__attribute__((constructor))
static void
rw_fp26_init(void)
{
	const char *prog = getprogname();

	if (rw_fp_is_target_prog(prog)) {
		rw_fp_install_fileproviderd_hooks();
	} else if (rw_fp_is_rb_prog(prog)) {
		rw_fp_install_runningboardd_hooks();
	} else if (rw_fp_is_ui_service_prog(prog)) {
		rw_fp_apply_caenv_from_bootargs();
		rw_fp_install_ui_crash_logger(prog);
	} else if (rw_fp_is_voicememos_prog(prog)) {
		rw_fp_install_voicememos_hooks();
	} else if (rw_fp_is_mi_prog(prog)) {
		rw_fp_install_mi_hooks();
	}
}

#endif /* !RW_FP26_HOST_TEST */
