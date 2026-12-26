/*
 * redwood_bio_ui_geom.h -- Pure-C11 geometry, Dynamic Island / optical-ring
 * animation specs, haptic mapping, and AFU-only lockscreen convenience gate
 * for NX789J (zero UIKit/QuartzCore dependency).
 *
 * Shared by userland/inject_bio26.m, userland/redwood_bio_ctl.c, and host
 * ASan+UBSan+LSan unit tests.
 */
#ifndef REDWOOD_BIO_UI_GEOM_H
#define REDWOOD_BIO_UI_GEOM_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#define RW_BIO_UI_TAG            0x52574650L
#define RW_BIO_UI_DEFAULT_CX_PX  608.0
#define RW_BIO_UI_DEFAULT_CY_PX  2024.0
#define RW_BIO_UI_DEFAULT_R_PX   120.0

#define RW_BIO_LOCKSCREEN_PATH   "/private/var/hakios/bio/lockscreen.txt"
#define RW_BIO_UFP_STATE_PATH    "/private/var/hakios/bio/ufp_state.bin"
#define RW_BIO_FP_F2_OPTIN_PATH  "/private/var/hakios/bio/fp_f2.txt"
#define RW_BIO_UFP_STATE_MAGIC   0x52575546u /* "RWUF" */
#define RW_BIO_UFP_STATE_VERSION 1u
#define RW_BIO_UFP_MAX_STRIKES   5u
#define RW_BIO_LS_COOLDOWN_MS    1500ULL

enum rw_bio_ui_state {
	RW_BIO_UI_WAITING  = 0,
	RW_BIO_UI_VERIFIED = 1,
	RW_BIO_UI_DENIED   = 2,
	RW_BIO_UI_PRESSING = 3, /* Optical UFP finger-down high-brightness illumination */
};

enum rw_bio_haptic_kind {
	RW_BIO_HAPTIC_NONE           = 0,
	RW_BIO_HAPTIC_IMPACT_LIGHT   = 1, /* UIImpactFeedbackGenerator style=0 (scan awake) */
	RW_BIO_HAPTIC_IMPACT_MEDIUM  = 2, /* UIImpactFeedbackGenerator style=1 (UFP press) */
	RW_BIO_HAPTIC_NOTIFY_SUCCESS = 3, /* UINotificationFeedbackGenerator type=0 */
	RW_BIO_HAPTIC_NOTIFY_ERROR   = 4, /* UINotificationFeedbackGenerator type=2 */
};

struct rw_bio_rect_d {
	double x;
	double y;
	double w;
	double h;
};

struct rw_bio_rgba_d {
	double r;
	double g;
	double b;
	double a;
};

struct rw_bio_overlay_layout {
	bool show_ring;
	struct rw_bio_rect_d outer_ring;
	struct rw_bio_rect_d inner_ring;
	struct rw_bio_rect_d pill;
	double outer_corner_r;
	double inner_corner_r;
	double pill_corner_r;
};

struct rw_bio_island_layout {
	struct rw_bio_rect_d capsule;
	struct rw_bio_rect_d glyph_box;
	struct rw_bio_rect_d label_box;
	struct rw_bio_rect_d bloom_ring;
	double capsule_corner_r;
	double bloom_corner_r;
	bool   has_bloom_ring;
};

struct rw_bio_anim_spec {
	double pulse_scale_min;
	double pulse_scale_max;
	double pulse_period_s;
	double bloom_opacity_min;
	double bloom_opacity_max;
	double shadow_radius;
	double shake_amp_pt;
	double shake_duration_s;
	double bounce_scale;
	uint32_t hold_ms;
	uint32_t fade_ms;
};

static inline double
rw_bio_clamp_d(double v, double lo, double hi)
{
	if (hi < lo) return lo;
	if (v < lo) return lo;
	if (v > hi) return hi;
	return v;
}

static inline void
rw_bio_compute_overlay_layout(double screen_w_pt, double screen_h_pt, double scale,
    double ufp_cx_px, double ufp_cy_px, double ufp_r_px, bool has_ufp_ring,
    struct rw_bio_overlay_layout *out)
{
	if (out == NULL) return;
	if (scale < 1.0 || scale > 6.0) scale = 3.0;
	if (screen_w_pt < 120.0) screen_w_pt = 405.333;
	if (screen_h_pt < 120.0) screen_h_pt = 896.0;

	out->show_ring = has_ufp_ring;
	if (!has_ufp_ring) {
		double pw = rw_bio_clamp_d(204.0, 100.0, screen_w_pt - 24.0);
		double ph = 36.0;
		double px = (screen_w_pt - pw) * 0.5;
		double py = rw_bio_clamp_d(66.0, 12.0, screen_h_pt - ph - 12.0);
		out->outer_ring.x = 0.0;
		out->outer_ring.y = 0.0;
		out->outer_ring.w = 0.0;
		out->outer_ring.h = 0.0;
		out->inner_ring = out->outer_ring;
		out->outer_corner_r = 0.0;
		out->inner_corner_r = 0.0;
		out->pill.x = px;
		out->pill.y = py;
		out->pill.w = pw;
		out->pill.h = ph;
		out->pill_corner_r = ph * 0.5;
		return;
	}

	double cx = 0.0;
	double cy = 0.0;
	double outer_r = 42.0;
	if (screen_h_pt >= screen_w_pt) {
		double r_pt = (ufp_r_px > 0.0 ? ufp_r_px : RW_BIO_UI_DEFAULT_R_PX) / scale;
		outer_r = rw_bio_clamp_d(r_pt + 2.0, 24.0, 56.0);
		cx = (ufp_cx_px > 0.0 ? ufp_cx_px : RW_BIO_UI_DEFAULT_CX_PX) / scale;
		cy = (ufp_cy_px > 0.0 ? ufp_cy_px : RW_BIO_UI_DEFAULT_CY_PX) / scale;
	} else {
		outer_r = 36.0;
		cx = screen_w_pt * 0.5;
		cy = screen_h_pt * 0.72;
	}

	double max_r = (screen_w_pt * 0.5) - 12.0;
	if (outer_r > max_r && max_r >= 16.0) outer_r = max_r;
	cx = rw_bio_clamp_d(cx, outer_r + 12.0, screen_w_pt - outer_r - 12.0);
	cy = rw_bio_clamp_d(cy, outer_r + 56.0, screen_h_pt - outer_r - 12.0);

	double inner_r = outer_r * 0.64;
	out->outer_ring.x = cx - outer_r;
	out->outer_ring.y = cy - outer_r;
	out->outer_ring.w = outer_r * 2.0;
	out->outer_ring.h = outer_r * 2.0;
	out->outer_corner_r = outer_r;

	out->inner_ring.x = cx - inner_r;
	out->inner_ring.y = cy - inner_r;
	out->inner_ring.w = inner_r * 2.0;
	out->inner_ring.h = inner_r * 2.0;
	out->inner_corner_r = inner_r;

	double pw = rw_bio_clamp_d(188.0, 100.0, screen_w_pt - 24.0);
	double ph = 30.0;
	double px = rw_bio_clamp_d(cx - pw * 0.5, 12.0, screen_w_pt - pw - 12.0);
	double py = rw_bio_clamp_d(cy - outer_r - 14.0 - ph, 12.0, screen_h_pt - ph - 12.0);
	out->pill.x = px;
	out->pill.y = py;
	out->pill.w = pw;
	out->pill.h = ph;
	out->pill_corner_r = ph * 0.5;
}

/*
 * Dynamic Island capsule + optical bloom ring geometry (portrait & landscape safe).
 * Aligns top capsule cleanly over the iPhone 16 Pro / NX789J SystemAperture zone
 * (top_y = 11 pt in portrait) and adds a soft optical bloom halo around the UFP ring.
 */
static inline void
rw_bio_compute_island_layout(double screen_w_pt, double screen_h_pt,
    const struct rw_bio_overlay_layout *base_lay, enum rw_bio_ui_state st,
    struct rw_bio_island_layout *out)
{
	if (out == NULL) return;
	if (screen_w_pt < 120.0) screen_w_pt = 405.333;
	if (screen_h_pt < 120.0) screen_h_pt = 896.0;

	double target_w = (st == RW_BIO_UI_WAITING || st == RW_BIO_UI_PRESSING) ? 236.0 : 212.0;
	double cw = rw_bio_clamp_d(target_w, 132.0, screen_w_pt - 24.0);
	double ch = (screen_h_pt >= screen_w_pt) ? 44.0 : 38.0;
	double cx = (screen_w_pt - cw) * 0.5;
	double cy = (screen_h_pt >= screen_w_pt) ? 11.0 : 8.0;
	cy = rw_bio_clamp_d(cy, 6.0, screen_h_pt - ch - 12.0);

	out->capsule.x = cx;
	out->capsule.y = cy;
	out->capsule.w = cw;
	out->capsule.h = ch;
	out->capsule_corner_r = ch * 0.5;

	double gsz = ch - 18.0; /* 26 pt in portrait, 20 pt in landscape */
	if (gsz < 16.0) gsz = 16.0;
	out->glyph_box.x = 12.0;
	out->glyph_box.y = (ch - gsz) * 0.5;
	out->glyph_box.w = gsz;
	out->glyph_box.h = gsz;

	double lx = out->glyph_box.x + out->glyph_box.w + 8.0;
	double lw = cw - lx - 12.0;
	if (lw < 40.0) lw = 40.0;
	out->label_box.x = lx;
	out->label_box.y = 0.0;
	out->label_box.w = lw;
	out->label_box.h = ch;

	if (base_lay != NULL && base_lay->show_ring && base_lay->outer_ring.w > 0.0) {
		double rcx = base_lay->outer_ring.x + base_lay->outer_ring.w * 0.5;
		double rcy = base_lay->outer_ring.y + base_lay->outer_ring.h * 0.5;
		double br = base_lay->outer_corner_r + 12.0;
		double max_br = (screen_w_pt * 0.5) - 4.0;
		if (br > max_br && max_br > base_lay->outer_corner_r) {
			br = max_br;
		}
		out->bloom_ring.x = rw_bio_clamp_d(rcx - br, 2.0, screen_w_pt - br * 2.0 - 2.0);
		out->bloom_ring.y = rw_bio_clamp_d(rcy - br, 2.0, screen_h_pt - br * 2.0 - 2.0);
		out->bloom_ring.w = br * 2.0;
		out->bloom_ring.h = br * 2.0;
		out->bloom_corner_r = br;
		out->has_bloom_ring = true;
	} else {
		out->bloom_ring.x = 0.0;
		out->bloom_ring.y = 0.0;
		out->bloom_ring.w = 0.0;
		out->bloom_ring.h = 0.0;
		out->bloom_corner_r = 0.0;
		out->has_bloom_ring = false;
	}
}

static inline struct rw_bio_anim_spec
rw_bio_state_anim_spec(enum rw_bio_ui_state st)
{
	struct rw_bio_anim_spec sp;
	memset(&sp, 0, sizeof(sp));
	if (st == RW_BIO_UI_VERIFIED) {
		sp.pulse_scale_min = 1.00;
		sp.pulse_scale_max = 1.00;
		sp.pulse_period_s = 0.0;
		sp.bloom_opacity_min = 0.72;
		sp.bloom_opacity_max = 0.92;
		sp.shadow_radius = 18.0;
		sp.shake_amp_pt = 0.0;
		sp.shake_duration_s = 0.0;
		sp.bounce_scale = 1.12;
		sp.hold_ms = 420u;
		sp.fade_ms = 220u;
	} else if (st == RW_BIO_UI_DENIED) {
		sp.pulse_scale_min = 1.00;
		sp.pulse_scale_max = 1.00;
		sp.pulse_period_s = 0.0;
		sp.bloom_opacity_min = 0.65;
		sp.bloom_opacity_max = 0.85;
		sp.shadow_radius = 16.0;
		sp.shake_amp_pt = 10.0;
		sp.shake_duration_s = 0.42;
		sp.bounce_scale = 1.00;
		sp.hold_ms = 520u;
		sp.fade_ms = 240u;
	} else if (st == RW_BIO_UI_PRESSING) {
		sp.pulse_scale_min = 1.02;
		sp.pulse_scale_max = 1.16;
		sp.pulse_period_s = 0.45;
		sp.bloom_opacity_min = 0.75;
		sp.bloom_opacity_max = 0.98;
		sp.shadow_radius = 24.0;
		sp.shake_amp_pt = 0.0;
		sp.shake_duration_s = 0.0;
		sp.bounce_scale = 1.08;
		sp.hold_ms = 0u;
		sp.fade_ms = 180u;
	} else {
		/* RW_BIO_UI_WAITING */
		sp.pulse_scale_min = 0.95;
		sp.pulse_scale_max = 1.10;
		sp.pulse_period_s = 0.90;
		sp.bloom_opacity_min = 0.30;
		sp.bloom_opacity_max = 0.78;
		sp.shadow_radius = 16.0;
		sp.shake_amp_pt = 0.0;
		sp.shake_duration_s = 0.0;
		sp.bounce_scale = 1.04;
		sp.hold_ms = 0u;
		sp.fade_ms = 200u;
	}
	return sp;
}

static inline enum rw_bio_haptic_kind
rw_bio_haptic_for_state(enum rw_bio_ui_state st)
{
	if (st == RW_BIO_UI_WAITING) return RW_BIO_HAPTIC_IMPACT_LIGHT;
	if (st == RW_BIO_UI_PRESSING) return RW_BIO_HAPTIC_IMPACT_MEDIUM;
	if (st == RW_BIO_UI_VERIFIED) return RW_BIO_HAPTIC_NOTIFY_SUCCESS;
	if (st == RW_BIO_UI_DENIED) return RW_BIO_HAPTIC_NOTIFY_ERROR;
	return RW_BIO_HAPTIC_NONE;
}

static inline struct rw_bio_rgba_d
rw_bio_state_accent_rgba(enum rw_bio_ui_state st)
{
	struct rw_bio_rgba_d c;
	if (st == RW_BIO_UI_VERIFIED) {
		c.r = 0.19; c.g = 0.82; c.b = 0.35; c.a = 0.96; /* Emerald green */
	} else if (st == RW_BIO_UI_DENIED) {
		c.r = 1.00; c.g = 0.27; c.b = 0.23; c.a = 0.96; /* Coral red */
	} else if (st == RW_BIO_UI_PRESSING) {
		c.r = 0.82; c.g = 0.98; c.b = 1.00; c.a = 1.00; /* High-luminance optical cyan-white */
	} else {
		c.r = 0.22; c.g = 0.85; c.b = 1.00; c.a = 0.96; /* Optical cyan */
	}
	return c;
}

static inline const char *
rw_bio_state_caption_utf8(int mode_kind, enum rw_bio_ui_state st)
{
	if (st == RW_BIO_UI_VERIFIED) {
		return "验证通过";
	}
	if (st == RW_BIO_UI_DENIED) {
		return "验证未通过";
	}
	if (st == RW_BIO_UI_PRESSING) {
		return "正在采集屏下指纹…";
	}
	if (mode_kind == 1) {
		return "正在识别本地人脸…";
	}
	if (mode_kind == 3) {
		return "人脸或按压屏下指纹";
	}
	return "请按压屏下指纹";
}

static inline const char *
rw_bio_state_glyph_utf8(int mode_kind, enum rw_bio_ui_state st)
{
	if (st == RW_BIO_UI_VERIFIED) return "✓";
	if (st == RW_BIO_UI_DENIED) return "✕";
	if (st == RW_BIO_UI_PRESSING) return "◉";
	if (mode_kind == 1) return "◎";
	return "◌";
}

/* =========================================================================
 * Native KeyStore Sysctl Parser & AFU-Only Lockscreen Convenience Gate
 * ========================================================================= */

struct rw_bio_ks_telemetry {
	bool     valid;
	uint32_t has_pass;
	uint32_t locked;
	uint32_t unlocked_once;
	uint32_t damaged;
	uint32_t sls;
	uint32_t blocked_sec;
	uint32_t pending;           /* Wave 23/24: 1 while two-phase passcode change is staged */
};

static inline bool
rw_bio_parse_kv_u32(const char *s, const char *key, uint32_t *out)
{
	if (s == NULL || key == NULL || out == NULL) return false;
	size_t klen = strlen(key);
	const char *p = s;
	while ((p = strstr(p, key)) != NULL) {
		if (p != s && p[-1] != ' ' && p[-1] != '\t' && p[-1] != ',') {
			p += klen;
			continue;
		}
		const char *v = p + klen;
		if (*v < '0' || *v > '9') {
			p += klen;
			continue;
		}
		uint64_t acc = 0u;
		while (*v >= '0' && *v <= '9') {
			acc = acc * 10u + (uint64_t)(*v - '0');
			if (acc > 0xffffffffULL) acc = 0xffffffffULL;
			v++;
		}
		*out = (uint32_t)acc;
		return true;
	}
	return false;
}

/* Parse read-only non-secret hw.nx789j_keystore sysctl string */
static inline bool
rw_bio_parse_keystore_sysctl(const char *s, struct rw_bio_ks_telemetry *out)
{
	if (out == NULL) return false;
	memset(out, 0, sizeof(*out));
	if (s == NULL || s[0] == '\0') return false;

	bool ok_hp = rw_bio_parse_kv_u32(s, "has_pass=", &out->has_pass);
	bool ok_lk = rw_bio_parse_kv_u32(s, "locked=", &out->locked);
	bool ok_uo = rw_bio_parse_kv_u32(s, "unlocked_once=", &out->unlocked_once);
	bool ok_dm = rw_bio_parse_kv_u32(s, "damaged=", &out->damaged);
	(void)rw_bio_parse_kv_u32(s, "sls=", &out->sls);
	(void)rw_bio_parse_kv_u32(s, "blocked_sec=", &out->blocked_sec);
	(void)rw_bio_parse_kv_u32(s, "pending=", &out->pending);

	out->valid = (ok_hp && ok_lk && ok_uo && ok_dm);
	return out->valid;
}

enum rw_bio_ls_decision {
	RW_BIO_LS_OFF                         = 0,
	RW_BIO_LS_ALLOW_AFU                   = 1,
	RW_BIO_LS_DENY_SCREEN_OFF             = 2,
	RW_BIO_LS_DENY_NOT_LOCKED             = 3,
	RW_BIO_LS_DENY_DAMAGED                = 4,
	RW_BIO_LS_DENY_BACKOFF                = 5,
	RW_BIO_LS_DENY_FIRST_UNLOCK_REQUIRED  = 6, /* BFU hard gate: MUST enter native passcode first */
	RW_BIO_LS_DENY_NOT_READY              = 7,
	RW_BIO_LS_DENY_COOLDOWN               = 8,
	RW_BIO_LS_DENY_PENDING_CHANGE         = 9, /* Two-phase passcode commit in progress */
};

struct rw_bio_ls_gate_input {
	int      mode_kind;         /* 0=off, 1=face, 2=ufp, 3=both */
	bool     lockscreen_opt_in; /* explicit /private/var/hakios/bio/lockscreen.txt == on|1 */
	bool     mode_ready;        /* enrolled & not locked out (or ufp live) */
	bool     screen_is_on;
	bool     ui_is_locked;
	uint64_t now_ms;
	uint64_t last_fail_ms;
	struct rw_bio_ks_telemetry ks;
};

/*
 * Pure decision gate for post-first-unlock (AFU) convenience screen unlock.
 * Security invariants:
 *   - Default OFF until double opt-in (mode != off AND lockscreen.txt == on|1).
 *   - NEVER bypasses Before-First-Unlock (BFU) when a native passcode is configured.
 *   - NEVER bypasses KeyStore backoff timer or damaged keybag state.
 *   - NEVER runs while display is dark or UI is already unlocked.
 */
static inline enum rw_bio_ls_decision
rw_bio_lockscreen_gate_decide(const struct rw_bio_ls_gate_input *in)
{
	if (in == NULL || in->mode_kind <= 0 || !in->lockscreen_opt_in) {
		return RW_BIO_LS_OFF;
	}
	if (!in->screen_is_on) {
		return RW_BIO_LS_DENY_SCREEN_OFF;
	}
	if (!in->ui_is_locked) {
		return RW_BIO_LS_DENY_NOT_LOCKED;
	}
	if (in->ks.valid) {
		if (in->ks.damaged != 0u) {
			return RW_BIO_LS_DENY_DAMAGED;
		}
		if (in->ks.blocked_sec > 0u) {
			return RW_BIO_LS_DENY_BACKOFF;
		}
		if (in->ks.pending != 0u) {
			return RW_BIO_LS_DENY_PENDING_CHANGE;
		}
		if (in->ks.has_pass != 0u && in->ks.unlocked_once == 0u) {
			return RW_BIO_LS_DENY_FIRST_UNLOCK_REQUIRED;
		}
	}
	if (!in->mode_ready) {
		return RW_BIO_LS_DENY_NOT_READY;
	}
	if (in->last_fail_ms > 0ULL && in->now_ms >= in->last_fail_ms &&
	    (in->now_ms - in->last_fail_ms) < RW_BIO_LS_COOLDOWN_MS) {
		return RW_BIO_LS_DENY_COOLDOWN;
	}
	return RW_BIO_LS_ALLOW_AFU;
}

/*
 * Parse a raw HTTP/1.x response buffer from loopback sapd (/sign).
 * Returns true if a complete header terminator ("\r\n\r\n") and numeric 3-digit
 * status code were parsed without out-of-bounds access.
 */
static inline bool
rw_bio_parse_http_sig_resp(const uint8_t *buf, size_t len, int *status_out, size_t *body_len_out)
{
	if (status_out != NULL) *status_out = 0;
	if (body_len_out != NULL) *body_len_out = 0u;
	if (buf == NULL || len < 16u) return false;
	if (!(buf[0] == 'H' && buf[1] == 'T' && buf[2] == 'T' && buf[3] == 'P' && buf[4] == '/')) {
		return false;
	}

	size_t sp = 0u;
	while (sp < len && sp < 16u && buf[sp] != ' ') sp++;
	if (sp + 4u > len || buf[sp] != ' ') return false;
	uint8_t d0 = buf[sp + 1u], d1 = buf[sp + 2u], d2 = buf[sp + 3u];
	if (d0 < '0' || d0 > '9' || d1 < '0' || d1 > '9' || d2 < '0' || d2 > '9') return false;
	int code = (int)(d0 - '0') * 100 + (int)(d1 - '0') * 10 + (int)(d2 - '0');

	size_t hdr_end = 0u;
	bool found = false;
	for (size_t i = sp + 4u; i + 3u < len; i++) {
		if (buf[i] == '\r' && buf[i + 1u] == '\n' && buf[i + 2u] == '\r' && buf[i + 3u] == '\n') {
			hdr_end = i + 4u;
			found = true;
			break;
		}
	}
	if (!found) return false;

	if (status_out != NULL) *status_out = code;
	if (body_len_out != NULL) *body_len_out = len - hdr_end;
	return true;
}

/* =========================================================================
 * Isolated UFP 5-Strike Lockout Store & Stage 2 ACM-Honest LAContext Gate
 * ========================================================================= */

struct rw_bio_ufp_state {
	uint32_t magic;
	uint32_t version;
	uint32_t failed_strikes;
	uint32_t locked_out;
	uint32_t total_verifies;
	uint32_t total_hbm_timeouts;
	uint32_t reserved[2];
	uint32_t crc32;
};

static inline uint32_t
rw_bio_ufp_crc32(const void *data, size_t len)
{
	const uint8_t *p = (const uint8_t *)data;
	uint32_t crc = 0xFFFFFFFFu;
	for (size_t i = 0u; i < len; i++) {
		crc ^= (uint32_t)p[i];
		for (int b = 0; b < 8; b++) {
			uint32_t mask = (uint32_t)(-(int32_t)(crc & 1u));
			crc = (crc >> 1) ^ (0xEDB88320u & mask);
		}
	}
	return ~crc;
}

static inline void
rw_bio_ufp_state_init(struct rw_bio_ufp_state *st)
{
	if (st == NULL) return;
	memset(st, 0, sizeof(*st));
	st->magic = RW_BIO_UFP_STATE_MAGIC;
	st->version = RW_BIO_UFP_STATE_VERSION;
	st->crc32 = rw_bio_ufp_crc32(st, offsetof(struct rw_bio_ufp_state, crc32));
}

static inline bool
rw_bio_ufp_state_validate(const struct rw_bio_ufp_state *st)
{
	if (st == NULL) return false;
	if (st->magic != RW_BIO_UFP_STATE_MAGIC || st->version != RW_BIO_UFP_STATE_VERSION) {
		return false;
	}
	uint32_t expect = rw_bio_ufp_crc32(st, offsetof(struct rw_bio_ufp_state, crc32));
	return st->crc32 == expect;
}

static inline void
rw_bio_ufp_state_record_attempt(struct rw_bio_ufp_state *st, bool ok, bool hbm_timeout)
{
	if (st == NULL) return;
	if (!rw_bio_ufp_state_validate(st)) {
		rw_bio_ufp_state_init(st);
	}
	if (hbm_timeout) {
		st->total_hbm_timeouts++;
	}
	if (st->locked_out != 0u) {
		return;
	}
	if (ok) {
		st->failed_strikes = 0u;
		st->total_verifies++;
	} else {
		st->failed_strikes++;
		if (st->failed_strikes >= RW_BIO_UFP_MAX_STRIKES) {
			st->locked_out = 1u;
		}
	}
	st->crc32 = rw_bio_ufp_crc32(st, offsetof(struct rw_bio_ufp_state, crc32));
}

static inline void
rw_bio_ufp_state_unlock(struct rw_bio_ufp_state *st)
{
	if (st == NULL) return;
	if (!rw_bio_ufp_state_validate(st)) {
		rw_bio_ufp_state_init(st);
		return;
	}
	st->failed_strikes = 0u;
	st->locked_out = 0u;
	st->crc32 = rw_bio_ufp_crc32(st, offsetof(struct rw_bio_ufp_state, crc32));
}

/*
 * Pure Stage 2 ACM-honest LAContext policy decision helper:
 *   - ONLY policies 1 (DeviceOwnerAuthenticationWithBiometrics) and 2 (DeviceOwnerAuthentication)
 *     in the 8 allowlisted processes (AppStore/Passwords/Preferences + Store/AMS daemons) may
 *     enter the local opt-in confirmation bridge.
 *   - ALL other policies (Apple Pay / Stockholm / SEP Keychain ACL / Watch / DTO Ratchet)
 *     UNCONDITIONALLY pass through to stock LAContext -> Stage 2 MiniAppleCredentialManager,
 *     which honestly returns -14 / LAErrorBiometryNotAvailable (-6).
 *   - When 5-strike lockout is active on the configured local modality, returns DENY_LOCKOUT
 *     (LAErrorBiometryLockout = -8) instead of bypassing or looping.
 */
enum rw_bio_la_decision {
	RW_BIO_LA_PASSTHROUGH_ACM = 0, /* Forward untouched to original LAContext / Stage 2 ACM */
	RW_BIO_LA_ALLOW_LOCAL     = 1, /* Proceed with opt-in local Face/UFP confirmation UI */
	RW_BIO_LA_DENY_LOCKOUT    = 2, /* Local modality locked out (5 strikes) -> LAError -8 */
};

struct rw_bio_la_policy_input {
	bool proc_allowed;
	long policy;
	int  mode_kind;            /* 0=off, 1=face, 2=ufp, 3=both */
	bool mode_ready;
	bool sep_or_pay_restricted;/* true if caller/options require hardware SEP/Apple Pay */
	bool local_locked_out;
	bool is_preferences;       /* Wave 24: true inside Preferences (Settings) */
	bool has_real_passcode;    /* Wave 24: true when hw.nx789j_keystore has_pass==1 */
	bool not_interactive;      /* Wave 24: true if LAOptionNotInteractive(1004) requested */
};

static inline enum rw_bio_la_decision
rw_bio_la_policy_decide(const struct rw_bio_la_policy_input *in)
{
	if (in == NULL || !in->proc_allowed || in->sep_or_pay_restricted || in->not_interactive) {
		return RW_BIO_LA_PASSTHROUGH_ACM;
	}
	if (in->policy != 1L && in->policy != 2L) {
		return RW_BIO_LA_PASSTHROUGH_ACM;
	}
	/*
	 * Wave 24 real-passcode Settings guard: when a real KeyStore passcode is active,
	 * Preferences uses policy=2 (DeviceOwnerAuthentication) to verify the user's PIN and
	 * populate the LAContext kernel ACM credential handle for keybagd (Change Passcode /
	 * Turn Passcode Off / Passcode Settings). NEVER hijack policy=2 in Preferences when
	 * has_real_passcode is true, or keybagd receives an empty ACM handle and fails closed!
	 */
	if (in->is_preferences && in->has_real_passcode && in->policy == 2L) {
		return RW_BIO_LA_PASSTHROUGH_ACM;
	}
	if (in->mode_kind <= 0) {
		return RW_BIO_LA_PASSTHROUGH_ACM;
	}
	if (in->local_locked_out) {
		return RW_BIO_LA_DENY_LOCKOUT;
	}
	if (!in->mode_ready) {
		return RW_BIO_LA_PASSTHROUGH_ACM;
	}
	return RW_BIO_LA_ALLOW_LOCAL;
}

/* =========================================================================
 * Wave 21: Zero-Poll Event-Driven SpringBoard AFU Watcher State Machine
 *   - ZERO background threads, ZERO usleep() timers, ZERO wakeups/sec when
 *     mode == off OR lockscreen_opt_in == false (os_observers_active == 0).
 *   - Dynamically arms OS Darwin notify observers ONLY under double opt-in,
 *     and cancels them immediately on disarm so idle power stays untouched.
 * ========================================================================= */

#ifndef RW_BIO_NOTIFY_CONFIG_CHANGED
#define RW_BIO_NOTIFY_CONFIG_CHANGED "com.redwood.bio.config_changed"
#endif
#define RW_BIO_NOTIFY_SB_LOCKSTATE   "com.apple.springboard.lockstate"
#define RW_BIO_NOTIFY_SB_BLANKED     "com.apple.springboard.hasBlankedScreen"
#define RW_BIO_NOTIFY_KEYBAG_LOCK    "com.apple.mobile.keybagd.lock_status"

enum rw_bio_sb_watch_action {
	RW_BIO_SB_ACT_NOOP   = 0,
	RW_BIO_SB_ACT_ARM    = 1, /* register OS lock/blank/keybag notify observers */
	RW_BIO_SB_ACT_DISARM = 2, /* cancel OS notify observers -> 0 wakeups/sec */
};

struct rw_bio_sb_watcher_state {
	bool     os_observers_armed;
	bool     eval_inflight;
	bool     bfu_logged_this_wake;
	bool     screen_blanked;
	bool     ui_locked;
	uint32_t os_observers_active; /* 0 when mode=off or lockscreen=off */
	uint32_t idle_poll_hz;        /* HARD INVARIANT: always 0 (strictly event-driven) */
	uint64_t last_fail_ms;
	uint32_t eval_starts;
	uint32_t eval_skips_off;
	uint32_t eval_skips_blank;
	uint32_t eval_skips_inflight;
};

static inline void
rw_bio_sb_watcher_init(struct rw_bio_sb_watcher_state *ws)
{
	if (ws == NULL) return;
	memset(ws, 0, sizeof(*ws));
	ws->idle_poll_hz = 0u;
}

static inline enum rw_bio_sb_watch_action
rw_bio_sb_watcher_reconcile(struct rw_bio_sb_watcher_state *ws, int mode_kind, bool lockscreen_opt_in)
{
	if (ws == NULL) return RW_BIO_SB_ACT_NOOP;
	ws->idle_poll_hz = 0u;
	bool want_arm = (mode_kind > 0 && lockscreen_opt_in);
	if (want_arm && !ws->os_observers_armed) {
		ws->os_observers_armed = true;
		ws->os_observers_active = 3u;
		return RW_BIO_SB_ACT_ARM;
	}
	if (!want_arm && ws->os_observers_armed) {
		ws->os_observers_armed = false;
		ws->os_observers_active = 0u;
		ws->bfu_logged_this_wake = false;
		return RW_BIO_SB_ACT_DISARM;
	}
	if (!want_arm) {
		ws->os_observers_active = 0u;
		ws->bfu_logged_this_wake = false;
	}
	return RW_BIO_SB_ACT_NOOP;
}

static inline void
rw_bio_sb_watcher_on_display_state(struct rw_bio_sb_watcher_state *ws, bool screen_blanked, bool ui_locked)
{
	if (ws == NULL) return;
	ws->screen_blanked = screen_blanked;
	ws->ui_locked = ui_locked;
	if (screen_blanked || !ui_locked) {
		ws->bfu_logged_this_wake = false;
	}
}

static inline enum rw_bio_ls_decision
rw_bio_sb_watcher_try_begin_eval(struct rw_bio_sb_watcher_state *ws,
    const struct rw_bio_ls_gate_input *in)
{
	if (ws == NULL || in == NULL) {
		return RW_BIO_LS_OFF;
	}
	if (!ws->os_observers_armed || in->mode_kind <= 0 || !in->lockscreen_opt_in) {
		ws->eval_skips_off++;
		return RW_BIO_LS_OFF;
	}
	if (!in->screen_is_on || ws->screen_blanked) {
		ws->eval_skips_blank++;
		ws->bfu_logged_this_wake = false;
		return RW_BIO_LS_DENY_SCREEN_OFF;
	}
	if (ws->eval_inflight) {
		ws->eval_skips_inflight++;
		return RW_BIO_LS_DENY_COOLDOWN;
	}
	enum rw_bio_ls_decision dec = rw_bio_lockscreen_gate_decide(in);
	if (dec == RW_BIO_LS_ALLOW_AFU) {
		ws->eval_inflight = true;
		ws->eval_starts++;
	}
	return dec;
}

static inline void
rw_bio_sb_watcher_finish_eval(struct rw_bio_sb_watcher_state *ws, bool succeeded, uint64_t now_ms)
{
	if (ws == NULL) return;
	ws->eval_inflight = false;
	if (!succeeded) {
		ws->last_fail_ms = now_ms;
	} else {
		ws->bfu_logged_this_wake = false;
	}
}

/* =========================================================================
 * Wave 22: Native Settings Passcode Flow Gate & Local Non-SEP Bio UI Model
 *   - Strictly NEVER spoofs Apple SEP / Apple Pay / hardware Keychain ACL /
 *     DTO Ratchet in kernel MiniAppleCredentialManager.
 *   - Inside Preferences ONLY, bypasses the non-existent SEP DTO Ratchet
 *     pre-check when DTO is disabled, and bypasses local LAContext hooks inside
 *     LAPSPasscodePersistenceLAAdapter canRemovePasscode: so Turn Passcode Off
 *     is never blocked by local Face/UFP opt-in.
 *   - Pure-C Settings toggle transition table preserving SpringBoard 0-poll
 *     invariant (idle_poll_hz == 0, os_observers == 0 whenever mode==off || !ls).
 * ========================================================================= */

#define RW_BIO_SETTINGS_MODE_OFF      0
#define RW_BIO_SETTINGS_MODE_FACE     1
#define RW_BIO_SETTINGS_MODE_UFP      2
#define RW_BIO_SETTINGS_MODE_BOTH     3

static inline bool
rw_bio_should_bypass_dto_ratchet_in_settings(bool is_preferences, bool dto_enabled)
{
	return is_preferences && !dto_enabled;
}

static inline bool
rw_bio_should_bypass_la_hook_in_can_remove_passcode(bool in_can_remove_passcode)
{
	return in_can_remove_passcode;
}

static inline const char *
rw_bio_settings_mode_to_cstr(int mode_kind)
{
	if (mode_kind == RW_BIO_SETTINGS_MODE_FACE) return "face";
	if (mode_kind == RW_BIO_SETTINGS_MODE_UFP)  return "ufp";
	if (mode_kind == RW_BIO_SETTINGS_MODE_BOTH) return "face+ufp";
	return "off";
}

static inline int
rw_bio_settings_on_face_enrolled(int cur_mode)
{
	if (cur_mode == RW_BIO_SETTINGS_MODE_UFP || cur_mode == RW_BIO_SETTINGS_MODE_BOTH) {
		return RW_BIO_SETTINGS_MODE_BOTH;
	}
	return RW_BIO_SETTINGS_MODE_FACE;
}

static inline int
rw_bio_settings_on_face_removed(int cur_mode)
{
	if (cur_mode == RW_BIO_SETTINGS_MODE_BOTH || cur_mode == RW_BIO_SETTINGS_MODE_UFP) {
		return RW_BIO_SETTINGS_MODE_UFP;
	}
	return RW_BIO_SETTINGS_MODE_OFF;
}

static inline int
rw_bio_settings_on_ufp_toggled(int cur_mode, bool face_enrolled, bool on)
{
	bool has_face = (cur_mode == RW_BIO_SETTINGS_MODE_FACE || cur_mode == RW_BIO_SETTINGS_MODE_BOTH) &&
	                face_enrolled;
	if (on) {
		return has_face ? RW_BIO_SETTINGS_MODE_BOTH : RW_BIO_SETTINGS_MODE_UFP;
	}
	return has_face ? RW_BIO_SETTINGS_MODE_FACE : RW_BIO_SETTINGS_MODE_OFF;
}

static inline int
rw_bio_settings_on_app_auth_toggled(int cur_mode, bool face_enrolled, bool on)
{
	if (!on) {
		return RW_BIO_SETTINGS_MODE_OFF;
	}
	if (cur_mode != RW_BIO_SETTINGS_MODE_OFF) {
		if (cur_mode == RW_BIO_SETTINGS_MODE_FACE && !face_enrolled) {
			return RW_BIO_SETTINGS_MODE_UFP;
		}
		if (cur_mode == RW_BIO_SETTINGS_MODE_BOTH && !face_enrolled) {
			return RW_BIO_SETTINGS_MODE_UFP;
		}
		return cur_mode;
	}
	return face_enrolled ? RW_BIO_SETTINGS_MODE_FACE : RW_BIO_SETTINGS_MODE_UFP;
}

static inline int
rw_bio_settings_on_lockscreen_toggled(int cur_mode, bool on, bool *ls_opt_out)
{
	if (ls_opt_out != NULL) {
		*ls_opt_out = on;
	}
	/* Double opt-in: turning lockscreen toggle on/off NEVER silently activates mode=off */
	return cur_mode;
}

/*
 * Find clean insertion index for the "面容与屏下解锁（本地非 SEP）" group in
 * PABSPasscodeLockController specifiers: immediately after the native passcode
 * turn-on / change-passcode group (before the next PSGroupCell == 0), or 0 if empty.
 */
static inline size_t
rw_bio_settings_find_insert_index(const char *const *ids, const int *cell_types, size_t count)
{
	if (ids == NULL || cell_types == NULL || count == 0u) {
		return 0u;
	}
	size_t anchor = count;
	for (size_t i = 0u; i < count; i++) {
		if (ids[i] == NULL) continue;
		if (strcmp(ids[i], "CHANGE_PASSCODE") == 0 ||
		    strcmp(ids[i], "PASSCODE_OFF") == 0 ||
		    strcmp(ids[i], "PASSCODE") == 0) {
			anchor = i;
		}
	}
	if (anchor == count) {
		/* No passcode anchor found: insert after first group or at top */
		for (size_t i = 1u; i < count; i++) {
			if (cell_types[i] == 0) {
				return i;
			}
		}
		return count;
	}
	for (size_t i = anchor + 1u; i < count; i++) {
		if (cell_types[i] == 0) {
			return i;
		}
	}
	return count;
}

#endif /* REDWOOD_BIO_UI_GEOM_H */
