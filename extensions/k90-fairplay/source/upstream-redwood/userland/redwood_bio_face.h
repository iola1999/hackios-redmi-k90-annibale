/*
 * redwood_bio_face.h -- NX789J local 2D front-camera (OV16A1Q) facial feature extractor,
 * isolated template store, and 5-strike lockout state machine.
 *
 * Security & safety invariants:
 *   - Strictly isolated under /private/var/hakios/bio/ (NEVER touches Android /data/vendor/goodix/).
 *   - Disabled by default until explicit user opt-in (mode != off) AND real template enrolled.
 *   - NEVER spoofs Apple Pay, SEP Keychain, or lock-screen passcode.
 *   - Pure C (zero CoreML / ANE / PrivateFrameworks), deterministic, ASan+UBSan verified.
 */
#ifndef _REDWOOD_BIO_FACE_H_
#define _REDWOOD_BIO_FACE_H_

#include <math.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#define RW_BIO_FACE_MAGIC          0x52574246u /* "RWBF" */
#define RW_BIO_FACE_VERSION        1u
#define RW_BIO_FACE_GRID           4u          /* 4x4 spatial cells */
#define RW_BIO_FACE_BINS           8u          /* 8 Sobel + 8 CS-LBP bins per cell */
#define RW_BIO_FACE_DIM            (RW_BIO_FACE_GRID * RW_BIO_FACE_GRID * RW_BIO_FACE_BINS * 2u) /* 256 */
#define RW_BIO_FACE_MAX_POSES      3u
#define RW_BIO_FACE_MAX_STRIKES    5u
#define RW_BIO_FACE_MATCH_THRESH   0.78f
#define RW_BIO_FACE_MIN_LUMA       18.0f
#define RW_BIO_FACE_MAX_LUMA       245.0f
#define RW_BIO_FACE_MIN_STD        8.0f
#define RW_BIO_FACE_MIN_EDGE       6.0f

#define RW_BIO_ISOLATED_PREFIX     "/private/var/hakios/bio/"
#define RW_BIO_TEMPLATE_PATH       "/private/var/hakios/bio/face_v1.bin"
#define RW_BIO_MODE_PATH           "/private/var/hakios/bio/mode.txt"
#define RW_BIO_NOTIFY_CONFIG_CHANGED "com.redwood.bio.config_changed"

enum rw_bio_face_rc {
	RW_BIO_FACE_OK             = 0,
	RW_BIO_FACE_ERR_ARG        = -1,
	RW_BIO_FACE_ERR_QUALITY    = -2, /* too dark, overexposed, or flat featureless surface */
	RW_BIO_FACE_ERR_NO_MATCH   = -3,
	RW_BIO_FACE_ERR_LOCKOUT    = -4,
	RW_BIO_FACE_ERR_PATH       = -5, /* forbidden path (Android /data/ or traversal) */
	RW_BIO_FACE_ERR_CORRUPT    = -6, /* bad magic/version/CRC32 */
	RW_BIO_FACE_ERR_IO         = -7,
	RW_BIO_FACE_ERR_SEP_DENIED = -8, /* hard security boundary */
};

struct rw_bio_face_quality {
	float mean_y;
	float std_y;
	float mean_edge;
	bool  usable;
};

struct rw_bio_face_desc {
	float vec[RW_BIO_FACE_DIM];
	struct rw_bio_face_quality quality;
};

struct rw_bio_face_store {
	uint32_t magic;
	uint32_t version;
	uint32_t pose_count;
	uint32_t failed_strikes;
	uint32_t locked_out;
	uint32_t reserved;
	float    poses[RW_BIO_FACE_MAX_POSES][RW_BIO_FACE_DIM];
	uint32_t crc32;
};

static inline uint32_t
rw_bio_crc32(const void *data, size_t len)
{
	const uint8_t *p = (const uint8_t *)data;
	uint32_t crc = 0xFFFFFFFFu;
	for (size_t i = 0; i < len; i++) {
		crc ^= (uint32_t)p[i];
		for (int b = 0; b < 8; b++) {
			crc = (crc >> 1) ^ (0xEDB88320u & (uint32_t)(-(int32_t)(crc & 1u)));
		}
	}
	return ~crc;
}

static inline bool
rw_bio_validate_path(const char *path)
{
	if (path == NULL || path[0] == '\0') {
		return false;
	}
	if (strstr(path, "..") != NULL) {
		return false;
	}
	if (strstr(path, "/data/vendor/") != NULL || strstr(path, "goodix") != NULL) {
		return false;
	}
	size_t plen = strlen(RW_BIO_ISOLATED_PREFIX);
	return strncmp(path, RW_BIO_ISOLATED_PREFIX, plen) == 0 && path[plen] != '\0';
}

/* Wave 21: Bounds-check front OV16A1Q MIPI RAW10 frame geometry before allocation/unpack */
static inline bool
rw_bio_validate_raw10_geom(uint32_t w, uint32_t h, uint32_t stride)
{
	if (w < 128u || h < 128u || w > 8192u || h > 8192u || (w & 1u) != 0u || (h & 1u) != 0u) {
		return false;
	}
	uint32_t min_stride = ((w + 3u) / 4u) * 5u;
	if (stride < min_stride || stride > 32768u) {
		return false;
	}
	return true;
}

/*
 * Extract 256-dim illumination-normalized Sobel + CS-LBP descriptor from NV12 Y-plane.
 * Crops center ROI (50% W x 65% H), box-filters to 64x64, normalizes local contrast.
 */
static inline int
rw_bio_face_extract_y(const uint8_t *y_plane, size_t w, size_t h, size_t stride,
    struct rw_bio_face_desc *out)
{
	if (y_plane == NULL || out == NULL || w < 64u || h < 64u || stride < w) {
		return RW_BIO_FACE_ERR_ARG;
	}
	memset(out, 0, sizeof(*out));

	const size_t N = 64u;
	float img[64 * 64];

	size_t roi_w = w / 2u;
	size_t roi_h = (h * 65u) / 100u;
	if (roi_w < N) roi_w = N;
	if (roi_h < N) roi_h = N;
	size_t roi_x0 = (w - roi_w) / 2u;
	size_t roi_y0 = (h - roi_h) / 2u;

	double sum = 0.0, sum2 = 0.0;
	for (size_t gy = 0; gy < N; gy++) {
		size_t y0 = roi_y0 + (gy * roi_h) / N;
		size_t y1 = roi_y0 + ((gy + 1u) * roi_h) / N;
		if (y1 <= y0) y1 = y0 + 1u;
		if (y1 > h) y1 = h;
		for (size_t gx = 0; gx < N; gx++) {
			size_t x0 = roi_x0 + (gx * roi_w) / N;
			size_t x1 = roi_x0 + ((gx + 1u) * roi_w) / N;
			if (x1 <= x0) x1 = x0 + 1u;
			if (x1 > w) x1 = w;
			uint32_t acc = 0, cnt = 0;
			for (size_t yy = y0; yy < y1; yy++) {
				const uint8_t *row = y_plane + yy * stride;
				for (size_t xx = x0; xx < x1; xx++) {
					acc += row[xx];
					cnt++;
				}
			}
			float val = cnt > 0 ? ((float)acc / (float)cnt) : 0.0f;
			img[gy * N + gx] = val;
			sum += (double)val;
			sum2 += (double)val * (double)val;
		}
	}

	double n_pix = (double)(N * N);
	double mean = sum / n_pix;
	double var = (sum2 / n_pix) - mean * mean;
	if (var < 0.0) var = 0.0;
	double stddev = sqrt(var);

	/* Compute edge energy + per-cell 8-bin Sobel orientation & 8-bin CS-LBP */
	double edge_sum = 0.0;
	size_t edge_cnt = 0;

	/* Local z-score normalization per 16x16 cell for strong illumination invariance */
	float norm[64 * 64];
	const size_t cell_sz = N / RW_BIO_FACE_GRID; /* 16 */
	for (size_t cy = 0; cy < RW_BIO_FACE_GRID; cy++) {
		for (size_t cx = 0; cx < RW_BIO_FACE_GRID; cx++) {
			double cs = 0.0, cs2 = 0.0;
			for (size_t dy = 0; dy < cell_sz; dy++) {
				for (size_t dx = 0; dx < cell_sz; dx++) {
					float v = img[(cy * cell_sz + dy) * N + (cx * cell_sz + dx)];
					cs += v;
					cs2 += (double)v * (double)v;
				}
			}
			double cm = cs / (double)(cell_sz * cell_sz);
			double cv = (cs2 / (double)(cell_sz * cell_sz)) - cm * cm;
			double cstd = cv > 1.0 ? sqrt(cv) : 1.0;
			for (size_t dy = 0; dy < cell_sz; dy++) {
				for (size_t dx = 0; dx < cell_sz; dx++) {
					size_t idx = (cy * cell_sz + dy) * N + (cx * cell_sz + dx);
					norm[idx] = (float)(((double)img[idx] - cm) / cstd);
				}
			}
		}
	}

	const float pi = 3.14159265358979323846f;
	for (size_t y = 1; y + 1 < N; y++) {
		size_t cy = y / cell_sz;
		for (size_t x = 1; x + 1 < N; x++) {
			size_t cx = x / cell_sz;
			size_t cell_idx = cy * RW_BIO_FACE_GRID + cx;

			/* Raw edge energy for anti-flat-wall quality check */
			float rgx = img[y * N + (x + 1)] - img[y * N + (x - 1)];
			float rgy = img[(y + 1) * N + x] - img[(y - 1) * N + x];
			edge_sum += (double)sqrtf(rgx * rgx + rgy * rgy);
			edge_cnt++;

			/* Normalized Sobel gradient */
			float gx = -norm[(y - 1) * N + (x - 1)] + norm[(y - 1) * N + (x + 1)]
			           - 2.0f * norm[y * N + (x - 1)] + 2.0f * norm[y * N + (x + 1)]
			           - norm[(y + 1) * N + (x - 1)] + norm[(y + 1) * N + (x + 1)];
			float gy_v = -norm[(y - 1) * N + (x - 1)] - 2.0f * norm[(y - 1) * N + x] - norm[(y - 1) * N + (x + 1)]
			             + norm[(y + 1) * N + (x - 1)] + 2.0f * norm[(y + 1) * N + x] + norm[(y + 1) * N + (x + 1)];
			float mag = sqrtf(gx * gx + gy_v * gy_v);
			float ang = atan2f(gy_v, gx); /* -pi..pi */
			if (ang < 0.0f) ang += 2.0f * pi;
			int obin = (int)((ang * (float)RW_BIO_FACE_BINS) / (2.0f * pi));
			if (obin < 0) obin = 0;
			if (obin >= (int)RW_BIO_FACE_BINS) obin = (int)RW_BIO_FACE_BINS - 1;
			out->vec[cell_idx * RW_BIO_FACE_BINS + (size_t)obin] += mag;

			/* Center-Symmetric LBP (3 bits -> 8 bins) */
			uint32_t code = 0;
			if (norm[y * N + (x + 1)] >= norm[y * N + (x - 1)]) code |= 1u;
			if (norm[(y + 1) * N + x] >= norm[(y - 1) * N + x]) code |= 2u;
			if (norm[(y + 1) * N + (x + 1)] >= norm[(y - 1) * N + (x - 1)]) code |= 4u;
			size_t lbp_off = RW_BIO_FACE_GRID * RW_BIO_FACE_GRID * RW_BIO_FACE_BINS;
			out->vec[lbp_off + cell_idx * RW_BIO_FACE_BINS + code] += 1.0f;
		}
	}

	out->quality.mean_y = (float)mean;
	out->quality.std_y = (float)stddev;
	out->quality.mean_edge = edge_cnt > 0 ? (float)(edge_sum / (double)edge_cnt) : 0.0f;
	out->quality.usable = (out->quality.mean_y >= RW_BIO_FACE_MIN_LUMA &&
	                       out->quality.mean_y <= RW_BIO_FACE_MAX_LUMA &&
	                       out->quality.std_y >= RW_BIO_FACE_MIN_STD &&
	                       out->quality.mean_edge >= RW_BIO_FACE_MIN_EDGE);

	/* L2-normalize each 128-dim half separately, then balance 0.65 Sobel + 0.35 CS-LBP */
	size_t half = RW_BIO_FACE_DIM / 2u;
	double n1 = 0.0, n2 = 0.0;
	for (size_t i = 0; i < half; i++) {
		n1 += (double)out->vec[i] * (double)out->vec[i];
		n2 += (double)out->vec[half + i] * (double)out->vec[half + i];
	}
	float s1 = n1 > 1e-9 ? (float)(0.80622577 / sqrt(n1)) : 0.0f; /* sqrt(0.65) */
	float s2 = n2 > 1e-9 ? (float)(0.59160798 / sqrt(n2)) : 0.0f; /* sqrt(0.35) */
	for (size_t i = 0; i < half; i++) {
		out->vec[i] *= s1;
		out->vec[half + i] *= s2;
	}
	return out->quality.usable ? RW_BIO_FACE_OK : RW_BIO_FACE_ERR_QUALITY;
}

static inline float
rw_bio_face_cosine(const float a[RW_BIO_FACE_DIM], const float b[RW_BIO_FACE_DIM])
{
	double dot = 0.0, na = 0.0, nb = 0.0;
	for (size_t i = 0; i < RW_BIO_FACE_DIM; i++) {
		dot += (double)a[i] * (double)b[i];
		na += (double)a[i] * (double)a[i];
		nb += (double)b[i] * (double)b[i];
	}
	if (na <= 1e-12 || nb <= 1e-12) {
		return 0.0f;
	}
	return (float)(dot / (sqrt(na) * sqrt(nb)));
}

static inline void
rw_bio_store_init(struct rw_bio_face_store *st)
{
	memset(st, 0, sizeof(*st));
	st->magic = RW_BIO_FACE_MAGIC;
	st->version = RW_BIO_FACE_VERSION;
}

static inline int
rw_bio_store_add_pose(struct rw_bio_face_store *st, const struct rw_bio_face_desc *desc)
{
	if (st == NULL || desc == NULL) {
		return RW_BIO_FACE_ERR_ARG;
	}
	if (!desc->quality.usable) {
		return RW_BIO_FACE_ERR_QUALITY;
	}
	uint32_t slot = st->pose_count < RW_BIO_FACE_MAX_POSES ? st->pose_count++ : (RW_BIO_FACE_MAX_POSES - 1u);
	memcpy(st->poses[slot], desc->vec, sizeof(desc->vec));
	st->failed_strikes = 0;
	st->locked_out = 0;
	st->crc32 = rw_bio_crc32(st, offsetof(struct rw_bio_face_store, crc32));
	return RW_BIO_FACE_OK;
}

static inline int
rw_bio_store_verify(struct rw_bio_face_store *st, const struct rw_bio_face_desc *probe,
    float threshold, float *best_score_out)
{
	if (best_score_out != NULL) {
		*best_score_out = 0.0f;
	}
	if (st == NULL || probe == NULL || st->pose_count == 0u || st->pose_count > RW_BIO_FACE_MAX_POSES) {
		return RW_BIO_FACE_ERR_ARG;
	}
	if (st->locked_out || st->failed_strikes >= RW_BIO_FACE_MAX_STRIKES) {
		st->locked_out = 1u;
		return RW_BIO_FACE_ERR_LOCKOUT;
	}
	if (!probe->quality.usable) {
		return RW_BIO_FACE_ERR_QUALITY;
	}
	float best = -1.0f;
	for (uint32_t i = 0; i < st->pose_count; i++) {
		float s = rw_bio_face_cosine(st->poses[i], probe->vec);
		if (s > best) {
			best = s;
		}
	}
	if (best_score_out != NULL) {
		*best_score_out = best;
	}
	float th = threshold > 0.0f ? threshold : RW_BIO_FACE_MATCH_THRESH;
	if (best >= th) {
		st->failed_strikes = 0u;
		st->crc32 = rw_bio_crc32(st, offsetof(struct rw_bio_face_store, crc32));
		return RW_BIO_FACE_OK;
	}
	st->failed_strikes++;
	if (st->failed_strikes >= RW_BIO_FACE_MAX_STRIKES) {
		st->locked_out = 1u;
	}
	st->crc32 = rw_bio_crc32(st, offsetof(struct rw_bio_face_store, crc32));
	return st->locked_out ? RW_BIO_FACE_ERR_LOCKOUT : RW_BIO_FACE_ERR_NO_MATCH;
}

static inline int
rw_bio_store_validate(const struct rw_bio_face_store *st)
{
	if (st == NULL) {
		return RW_BIO_FACE_ERR_ARG;
	}
	if (st->magic != RW_BIO_FACE_MAGIC || st->version != RW_BIO_FACE_VERSION ||
	    st->pose_count > RW_BIO_FACE_MAX_POSES) {
		return RW_BIO_FACE_ERR_CORRUPT;
	}
	uint32_t want = rw_bio_crc32(st, offsetof(struct rw_bio_face_store, crc32));
	return (st->crc32 == want) ? RW_BIO_FACE_OK : RW_BIO_FACE_ERR_CORRUPT;
}

/*
 * Wave 21: Clear 5-strike face lockout while recomputing CRC32 atomically.
 * Fixes silent face_v1.bin CRC corruption previously caused by zeroing fields without updating crc32.
 */
static inline int
rw_bio_store_clear_lockout(struct rw_bio_face_store *st)
{
	int vrc = rw_bio_store_validate(st);
	if (vrc != RW_BIO_FACE_OK) {
		return vrc;
	}
	st->failed_strikes = 0u;
	st->locked_out = 0u;
	st->crc32 = rw_bio_crc32(st, offsetof(struct rw_bio_face_store, crc32));
	return RW_BIO_FACE_OK;
}

/*
 * Wave 21: Single-attempt multi-frame burst verification.
 * Evaluates up to `count` captured frames from ONE verification attempt:
 *   - Returns RW_BIO_FACE_OK (and resets strikes) if ANY usable frame meets threshold.
 *   - Charges ZERO strikes if NO frame in the burst passed quality gate (dark/covered lens).
 *   - Charges EXACTLY ONE strike (never N strikes for an N-frame burst!) if >=1 usable frame
 *     failed to match, enforcing 5-attempt lockout with valid CRC32.
 */
static inline int
rw_bio_store_verify_burst(struct rw_bio_face_store *st, const struct rw_bio_face_desc *probes,
    size_t count, float threshold, float *best_score_out, bool *state_dirty_out)
{
	if (best_score_out != NULL) {
		*best_score_out = 0.0f;
	}
	if (state_dirty_out != NULL) {
		*state_dirty_out = false;
	}
	if (st == NULL || st->pose_count == 0u || st->pose_count > RW_BIO_FACE_MAX_POSES) {
		return RW_BIO_FACE_ERR_ARG;
	}
	if (st->locked_out || st->failed_strikes >= RW_BIO_FACE_MAX_STRIKES) {
		st->locked_out = 1u;
		return RW_BIO_FACE_ERR_LOCKOUT;
	}
	if (probes == NULL || count == 0u) {
		return RW_BIO_FACE_ERR_IO;
	}

	float th = threshold > 0.0f ? threshold : RW_BIO_FACE_MATCH_THRESH;
	float best = -1.0f;
	size_t usable_cnt = 0u;
	for (size_t k = 0u; k < count; k++) {
		if (!probes[k].quality.usable) {
			continue;
		}
		usable_cnt++;
		for (uint32_t i = 0u; i < st->pose_count; i++) {
			float s = rw_bio_face_cosine(st->poses[i], probes[k].vec);
			if (s > best) {
				best = s;
			}
		}
		if (best >= th) {
			if (best_score_out != NULL) {
				*best_score_out = best;
			}
			if (st->failed_strikes != 0u) {
				st->failed_strikes = 0u;
				st->crc32 = rw_bio_crc32(st, offsetof(struct rw_bio_face_store, crc32));
				if (state_dirty_out != NULL) {
					*state_dirty_out = true;
				}
			}
			return RW_BIO_FACE_OK;
		}
	}
	if (usable_cnt == 0u) {
		return RW_BIO_FACE_ERR_QUALITY;
	}
	if (best_score_out != NULL) {
		*best_score_out = best > 0.0f ? best : 0.0f;
	}
	st->failed_strikes++;
	if (st->failed_strikes >= RW_BIO_FACE_MAX_STRIKES) {
		st->locked_out = 1u;
	}
	st->crc32 = rw_bio_crc32(st, offsetof(struct rw_bio_face_store, crc32));
	if (state_dirty_out != NULL) {
		*state_dirty_out = true;
	}
	return st->locked_out ? RW_BIO_FACE_ERR_LOCKOUT : RW_BIO_FACE_ERR_NO_MATCH;
}

#endif /* _REDWOOD_BIO_FACE_H_ */
