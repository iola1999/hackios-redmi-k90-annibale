/*
 * redwood_bio_cam.h -- Shared pure-C /dev/redwood-camera (sensor=2 Front OV16A1Q)
 * capture + mobile(uid=501) isolated store helpers for redwood_bio_ctl and libredwood26_bio.dylib.
 *
 * Strictly uses /private/var/hakios/bio/ (NEVER touches Android /data/vendor/goodix/).
 * Always powers down OV16A1Q via CAMIOC_STOP + close() on every exit path.
 */
#ifndef REDWOOD_BIO_CAM_H
#define REDWOOD_BIO_CAM_H

#include <errno.h>
#include <fcntl.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <unistd.h>
#ifdef __APPLE__
#include <notify.h>
#endif

#include "redwood_bio_face.h"
#include "../patches/xnu-12377/added/bsd/sys/redwood_camera.h"

#define RW_BIO_MOBILE_UID ((uid_t)501)
#define RW_BIO_MOBILE_GID ((gid_t)501)

static inline void
rw_bio_ensure_dir_mobile(void)
{
	(void)mkdir("/private/var/hakios", 0755);
	(void)chmod("/private/var/hakios", 0755);
	(void)mkdir("/private/var/hakios/bio", 0755);
	(void)chmod("/private/var/hakios/bio", 0755);
	if (geteuid() == 0) {
		(void)chown("/private/var/hakios/bio", RW_BIO_MOBILE_UID, RW_BIO_MOBILE_GID);
	}
}

static inline int
rw_bio_load_store_file(struct rw_bio_face_store *st)
{
	if (st == NULL || !rw_bio_validate_path(RW_BIO_TEMPLATE_PATH)) {
		return RW_BIO_FACE_ERR_PATH;
	}
	int fd = open(RW_BIO_TEMPLATE_PATH, O_RDONLY | O_NOFOLLOW | O_CLOEXEC);
	if (fd < 0) {
		return RW_BIO_FACE_ERR_IO;
	}
	struct stat sb;
	if (fstat(fd, &sb) != 0 || !S_ISREG(sb.st_mode) || sb.st_size != (off_t)sizeof(*st)) {
		close(fd);
		return RW_BIO_FACE_ERR_CORRUPT;
	}
	uint8_t *dst = (uint8_t *)st;
	size_t off = 0u;
	while (off < sizeof(*st)) {
		ssize_t n = read(fd, dst + off, sizeof(*st) - off);
		if (n < 0 && errno == EINTR) {
			continue;
		}
		if (n <= 0) {
			close(fd);
			return RW_BIO_FACE_ERR_CORRUPT;
		}
		off += (size_t)n;
	}
	close(fd);
	return rw_bio_store_validate(st);
}

static inline int
rw_bio_write_atomic_file(const char *path, const void *data, size_t len, mode_t mode)
{
	static uint32_t g_rw_bio_atomic_seq = 0u;
	if (path == NULL || data == NULL || len == 0u || !rw_bio_validate_path(path)) {
		return -1;
	}
	rw_bio_ensure_dir_mobile();
	char tmp[224];
	int fd = -1;
	for (int attempt = 0; attempt < 8; attempt++) {
		uint32_t seq = __atomic_fetch_add(&g_rw_bio_atomic_seq, 1u, __ATOMIC_RELAXED) + 1u;
		int tn = snprintf(tmp, sizeof(tmp), "%s.tmp.%ld.%u", path, (long)getpid(), (unsigned)seq);
		if (tn <= 0 || (size_t)tn >= sizeof(tmp)) {
			return -2;
		}
		fd = open(tmp, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, mode);
		if (fd >= 0) {
			break;
		}
		if (errno != EEXIST) {
			return -3;
		}
	}
	if (fd < 0) {
		return -3;
	}
	(void)fchmod(fd, mode);
	if (geteuid() == 0) {
		(void)fchown(fd, RW_BIO_MOBILE_UID, RW_BIO_MOBILE_GID);
	}
	const uint8_t *p = (const uint8_t *)data;
	size_t off = 0u;
	while (off < len) {
		ssize_t w = write(fd, p + off, len - off);
		if (w < 0 && errno == EINTR) {
			continue;
		}
		if (w <= 0) {
			close(fd);
			(void)unlink(tmp);
			return -4;
		}
		off += (size_t)w;
	}
	(void)fsync(fd);
	if (close(fd) != 0) {
		(void)unlink(tmp);
		return -5;
	}
	if (rename(tmp, path) != 0) {
		(void)unlink(tmp);
		return -6;
	}
	return 0;
}

static inline int
rw_bio_save_store_file(const struct rw_bio_face_store *st)
{
	if (st == NULL || !rw_bio_validate_path(RW_BIO_TEMPLATE_PATH)) {
		return RW_BIO_FACE_ERR_PATH;
	}
	if (rw_bio_store_validate(st) != RW_BIO_FACE_OK) {
		return RW_BIO_FACE_ERR_CORRUPT;
	}
	return (rw_bio_write_atomic_file(RW_BIO_TEMPLATE_PATH, st, sizeof(*st), 0600) == 0) ?
	    RW_BIO_FACE_OK : RW_BIO_FACE_ERR_IO;
}

#define RW_BIO_FACE_ERR_CANCELLED (-6)
#define RW_BIO_LOCKSCREEN_PATH_CAM "/private/var/hakios/bio/lockscreen.txt"

static inline int
rw_bio_write_mode_file(const char *mode_str)
{
	if (mode_str == NULL) {
		return -1;
	}
	if (strcmp(mode_str, "off") != 0 && strcmp(mode_str, "face") != 0 &&
	    strcmp(mode_str, "ufp") != 0 && strcmp(mode_str, "face+ufp") != 0) {
		return -2;
	}
	char line[24];
	int n = snprintf(line, sizeof(line), "%s\n", mode_str);
	if (n <= 0 || (size_t)n >= sizeof(line)) {
		return -3;
	}
	if (rw_bio_write_atomic_file(RW_BIO_MODE_PATH, line, (size_t)n, 0644) != 0) {
		return -3;
	}
#ifdef __APPLE__
	(void)notify_post(RW_BIO_NOTIFY_CONFIG_CHANGED);
#endif
	return 0;
}

static inline int
rw_bio_write_lockscreen_opt_file(bool on)
{
	const char *s = on ? "on\n" : "off\n";
	if (rw_bio_write_atomic_file(RW_BIO_LOCKSCREEN_PATH_CAM, s, strlen(s), 0644) != 0) {
		return -1;
	}
#ifdef __APPLE__
	(void)notify_post(RW_BIO_NOTIFY_CONFIG_CHANGED);
#endif
	return 0;
}

/* Unpack MIPI RAW10 (5 bytes -> 4 pixels MSBs) into 2x2 binned grayscale Y buffer */
static inline void
rw_bio_unpack_raw10_half_luma(const uint8_t *raw, uint32_t w, uint32_t h, uint32_t stride,
    uint32_t black10, uint8_t *y_out, uint32_t *out_w, uint32_t *out_h)
{
	uint32_t hw = w / 2u;
	uint32_t hh = h / 2u;
	uint32_t blk8 = black10 >> 2;
	if (blk8 > 64u) {
		blk8 = 16u;
	}

	uint64_t sum = 0;
	for (uint32_t y = 0; y < hh; y++) {
		const uint8_t *r0 = raw + (size_t)(y * 2u) * stride;
		const uint8_t *r1 = raw + (size_t)(y * 2u + 1u) * stride;
		uint8_t *dst = y_out + (size_t)y * hw;
		for (uint32_t x = 0; x < hw; x += 2u) {
			uint32_t gx = (x * 2u / 4u) * 5u;
			uint32_t a0 = (uint32_t)r0[gx + 0] + r0[gx + 1] + r1[gx + 0] + r1[gx + 1];
			uint32_t a1 = (uint32_t)r0[gx + 2] + r0[gx + 3] + r1[gx + 2] + r1[gx + 3];
			int v0 = (int)(a0 >> 2) - (int)blk8;
			int v1 = (int)(a1 >> 2) - (int)blk8;
			if (v0 < 0) v0 = 0;
			if (v1 < 0) v1 = 0;
			dst[x] = (uint8_t)(v0 > 255 ? 255 : v0);
			if (x + 1u < hw) {
				dst[x + 1u] = (uint8_t)(v1 > 255 ? 255 : v1);
			}
			sum += (uint64_t)dst[x] + (x + 1u < hw ? dst[x + 1u] : 0u);
		}
	}
	double mean = (hw * hh > 0) ? ((double)sum / (double)(hw * hh)) : 0.0;
	if (mean > 2.5 && mean < 75.0) {
		double gain = 110.0 / mean;
		if (gain > 8.0) {
			gain = 8.0;
		}
		for (size_t i = 0; i < (size_t)hw * hh; i++) {
			int v = (int)(y_out[i] * gain + 0.5);
			y_out[i] = (uint8_t)(v > 255 ? 255 : v);
		}
	}
	*out_w = hw;
	*out_h = hh;
}

static inline int
rw_bio_open_front_native(struct redwood_camera_info *info_out, bool verbose)
{
	int fd = open(REDWOOD_CAMERA_DEVICE, O_RDWR);
	if (fd < 0) {
		if (verbose) {
			printf("bio_cam: open %s failed errno=%d\n", REDWOOD_CAMERA_DEVICE, errno);
		}
		return -1;
	}
	struct redwood_camera_command sel = {
		.command = REDWOOD_CAMERA_SENSOR,
		.a = 2u, /* sensor 2 = Front OV16A1Q */
		.b = ~0u,
	};
	if (write(fd, &sel, sizeof(sel)) != (ssize_t)sizeof(sel)) {
		if (verbose) {
			printf("bio_cam: select front sensor=2 failed errno=%d\n", errno);
		}
		close(fd);
		return -1;
	}
	memset(info_out, 0, sizeof(*info_out));
	if (ioctl(fd, CAMIOC_G_INFO, info_out) != 0) {
		if (verbose) {
			printf("bio_cam: CAMIOC_G_INFO failed errno=%d\n", errno);
		}
		close(fd);
		return -1;
	}
	return fd;
}

static inline int
rw_bio_capture_front_descs_cancellable(int want_frames, struct rw_bio_face_desc *out_descs,
    int *out_count, volatile int *cancel_flag, bool verbose)
{
	*out_count = 0;
	if (cancel_flag != NULL && __atomic_load_n(cancel_flag, __ATOMIC_ACQUIRE) != 0) {
		return RW_BIO_FACE_ERR_CANCELLED;
	}
	struct redwood_camera_info info;
	int fd = rw_bio_open_front_native(&info, verbose);
	if (fd < 0) {
		return -1;
	}

	if (verbose) {
		printf("bio_cam: front OV16A1Q chip=0x%04x %ux%u stride=%u black=%u flags=0x%x\n",
		    info.front_chip_id, info.width, info.height, info.stride, info.black, info.flags);
		fflush(stdout);
	}

	if (!rw_bio_validate_raw10_geom(info.width, info.height, info.stride)) {
		if (verbose) {
			printf("bio_cam: invalid front geometry %ux%u stride=%u\n",
			    info.width, info.height, info.stride);
		}
		(void)ioctl(fd, CAMIOC_STOP);
		close(fd);
		return -1;
	}

	size_t payload_sz = (size_t)info.stride * info.height;
	size_t frame_sz = sizeof(struct redwood_camera_frame) + payload_sz;
	uint8_t *buf = (uint8_t *)malloc(frame_sz);
	uint8_t *ybuf = (uint8_t *)malloc((size_t)(info.width / 2u) * (info.height / 2u));
	if (!buf || !ybuf) {
		free(buf);
		free(ybuf);
		(void)ioctl(fd, CAMIOC_STOP);
		close(fd);
		return -1;
	}

	int ok_frames = 0;
	int total_try = want_frames + 3; /* 3 warm-up/AE frames */
	uint32_t cur_exp = 0, cur_gain = 0;
	bool cancelled = false;
	for (int i = 0; i < total_try; i++) {
		if (cancel_flag != NULL && __atomic_load_n(cancel_flag, __ATOMIC_ACQUIRE) != 0) {
			cancelled = true;
			break;
		}
		struct redwood_camera_capture cap;
		memset(&cap, 0, sizeof(cap));
		if (ioctl(fd, CAMIOC_CAPTURE, &cap) != 0 || !REDWOOD_CAM_CAPTURE_HAS_FRAME(&cap)) {
			if (verbose) {
				printf("bio_cam: capture #%d err=%u state=%u flags=0x%x errno=%d\n",
				    i + 1, cap.error, cap.state, cap.flags, errno);
			}
			continue;
		}
		if (cancel_flag != NULL && __atomic_load_n(cancel_flag, __ATOMIC_ACQUIRE) != 0) {
			cancelled = true;
			break;
		}
		ssize_t n = read(fd, buf, frame_sz);
		if (n != (ssize_t)frame_sz) {
			if (verbose) {
				printf("bio_cam: read #%d short %zd/%zu\n", i + 1, n, frame_sz);
			}
			continue;
		}
		const struct redwood_camera_frame *fhdr = (const struct redwood_camera_frame *)buf;
		const uint8_t *raw = buf + sizeof(struct redwood_camera_frame);
		uint32_t yw = 0, yh = 0;
		rw_bio_unpack_raw10_half_luma(raw, info.width, info.height, info.stride, info.black,
		    ybuf, &yw, &yh);
		if (i < 3) {
			uint64_t ysum = 0;
			size_t ycnt = (size_t)yw * yh;
			size_t ysamples = 0u;
			for (size_t k = 0; k < ycnt; k += 4u) {
				ysum += ybuf[k];
				ysamples++;
			}
			double ym = ysamples > 0u ? ((double)ysum / (double)ysamples) : 0.0;
			if (cur_exp == 0) {
				cur_exp = fhdr->exposure_lines > 0 ? fhdr->exposure_lines : 800u;
				cur_gain = fhdr->gain > 0 ? fhdr->gain : (fhdr->gain_unity > 0 ? fhdr->gain_unity : 256u);
			}
			if (ym < 55.0) {
				uint32_t max_exp = fhdr->frame_lines_max > fhdr->margin ? (fhdr->frame_lines_max - fhdr->margin) : 4000u;
				if (max_exp > 6000u) {
					max_exp = 6000u;
				}
				uint32_t max_gain = fhdr->gain_max > 0 ? fhdr->gain_max : 4096u;
				cur_exp = cur_exp * 2u;
				if (cur_exp > max_exp) {
					cur_exp = max_exp;
					cur_gain = cur_gain * 2u;
					if (cur_gain > max_gain) {
						cur_gain = max_gain;
					}
				}
				struct redwood_camera_command ae = {
					.command = REDWOOD_CAMERA_EXPOSURE,
					.a = cur_exp,
					.b = cur_gain,
					.c = 0,
				};
				(void)write(fd, &ae, sizeof(ae));
			}
			continue;
		}
		struct rw_bio_face_desc desc;
		int erc = rw_bio_face_extract_y(ybuf, yw, yh, yw, &desc);
		if (verbose) {
			printf("bio_cam: frame#%d (%ux%u->%ux%u exp=%u gain=%u) meanY=%.1f stdY=%.1f edge=%.1f usable=%d rc=%d\n",
			    i + 1, info.width, info.height, yw, yh, fhdr->exposure_lines, fhdr->gain,
			    desc.quality.mean_y, desc.quality.std_y, desc.quality.mean_edge,
			    desc.quality.usable ? 1 : 0, erc);
			fflush(stdout);
		}
		if (ok_frames < want_frames) {
			out_descs[ok_frames++] = desc;
		}
	}

	/* HARD SAFETY INVARIANT: ALWAYS power down OV16A1Q on every completion/cancel/error path */
	(void)ioctl(fd, CAMIOC_STOP);
	close(fd);
	free(buf);
	free(ybuf);
	if (cancelled) {
		*out_count = 0;
		return RW_BIO_FACE_ERR_CANCELLED;
	}
	*out_count = ok_frames;
	return ok_frames > 0 ? 0 : -1;
}

static inline int
rw_bio_capture_front_descs(int want_frames, struct rw_bio_face_desc *out_descs, int *out_count,
    bool verbose)
{
	return rw_bio_capture_front_descs_cancellable(want_frames, out_descs, out_count, NULL, verbose);
}

static inline int
rw_bio_enroll_face_inproc_cancellable(volatile int *cancel_flag, int *poses_added_out,
    float *self_sim_out, bool verbose)
{
	if (poses_added_out) *poses_added_out = 0;
	if (self_sim_out) *self_sim_out = 0.0f;

	struct rw_bio_face_desc descs[3];
	int got = 0;
	int cap_rc = rw_bio_capture_front_descs_cancellable(3, descs, &got, cancel_flag, verbose);
	if (cap_rc == RW_BIO_FACE_ERR_CANCELLED) {
		return RW_BIO_FACE_ERR_CANCELLED;
	}
	if (cap_rc != 0 || got <= 0) {
		return RW_BIO_FACE_ERR_IO;
	}
	if (cancel_flag != NULL && __atomic_load_n(cancel_flag, __ATOMIC_ACQUIRE) != 0) {
		return RW_BIO_FACE_ERR_CANCELLED;
	}

	struct rw_bio_face_store st;
	rw_bio_store_init(&st);
	int added = 0;
	for (int i = 0; i < got; i++) {
		if (rw_bio_store_add_pose(&st, &descs[i]) == RW_BIO_FACE_OK) {
			added++;
		}
	}
	if (added == 0) {
		return RW_BIO_FACE_ERR_QUALITY;
	}
	float self_sim = (st.pose_count >= 2u) ? rw_bio_face_cosine(st.poses[0], st.poses[1]) : 1.0f;
	int src = rw_bio_save_store_file(&st);
	if (src != RW_BIO_FACE_OK) {
		return src;
	}
#ifdef __APPLE__
	(void)notify_post(RW_BIO_NOTIFY_CONFIG_CHANGED);
#endif
	if (poses_added_out) *poses_added_out = added;
	if (self_sim_out) *self_sim_out = self_sim;
	return RW_BIO_FACE_OK;
}

static inline int
rw_bio_verify_face_inproc(float *best_score_out, uint32_t *strikes_out, uint32_t *locked_out,
    bool verbose)
{
	struct rw_bio_face_store st;
	int lrc = rw_bio_load_store_file(&st);
	if (lrc != RW_BIO_FACE_OK) {
		return lrc;
	}
	if (st.locked_out) {
		if (strikes_out) *strikes_out = st.failed_strikes;
		if (locked_out) *locked_out = st.locked_out;
		return RW_BIO_FACE_ERR_LOCKOUT;
	}
	struct rw_bio_face_desc descs[3];
	int got = 0;
	int cap_rc = rw_bio_capture_front_descs(3, descs, &got, verbose);
	if (cap_rc != 0 || got <= 0) {
		if (best_score_out) *best_score_out = 0.0f;
		if (strikes_out) *strikes_out = st.failed_strikes;
		if (locked_out) *locked_out = st.locked_out;
		return RW_BIO_FACE_ERR_IO;
	}
	float best = 0.0f;
	bool dirty = false;
	int vrc = rw_bio_store_verify_burst(&st, descs, (size_t)got,
	    RW_BIO_FACE_MATCH_THRESH, &best, &dirty);
	if (dirty) {
		(void)rw_bio_save_store_file(&st);
	}
	if (best_score_out) *best_score_out = best;
	if (strikes_out) *strikes_out = st.failed_strikes;
	if (locked_out) *locked_out = st.locked_out;
	return vrc;
}

#endif /* REDWOOD_BIO_CAM_H */
