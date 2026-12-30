/*
 * redwood_bio_ctl.c -- NX789J pure-C on-device biometric controller:
 *   - Direct /dev/redwood-camera (sensor=2 Front OV16A1Q) MIPI RAW10 capture -> 8-bit luma ->
 *     256-dim Sobel + CS-LBP facial descriptor (zero AVFoundation / cameracaptured background block,
 *     guaranteed CAMIOC_STOP + close power-down!).
 *   - Direct /dev/redwood-fp (Goodix optical UFP Phase F1) capabilities & circle dwell events.
 *   - Strictly isolated /private/var/hakios/bio/ storage owned by mobile(501:501) so both root
 *     CLI and mobile(501) AppStore/Passwords/Preferences processes can read/verify cleanly
 *     (NEVER touches Android /data/vendor/goodix/).
 */
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <netdb.h>
#include <netinet/in.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/socket.h>
#include <sys/stat.h>
#ifdef __APPLE__
#include <notify.h>
#include <sys/sysctl.h>
#endif
#include <sys/time.h>
#include <unistd.h>

#include "redwood_anisette_util.h"
#include "redwood_bio_cam.h"
#include "redwood_bio_ui_geom.h"

#define RW_FP_DEV_PATH_LOCAL            "/dev/redwood-fp"
#define RW_APNS_TOKEN_DIR               "/private/var/hakios_sapd"
#define RW_APNS_TOKEN_PATH              "/private/var/hakios_sapd/apns_token.txt"
#define RW_APNS_TOKEN_TMP_PATH          "/private/var/hakios_sapd/apns_token.txt.tmp"
#define RW_APNS_TOKEN_MIN_HEX           64u
#define RW_APNS_TOKEN_MAX_HEX           128u
#define RW_FP_IOC_GET_CAPS              _IOR('F', 1, struct rw_fp_caps_local)
#define RW_FP_IOC_GET_STATE             _IOR('F', 2, struct rw_fp_state_local)
#define RW_FP_IOC_GET_QTEE_CAPS         _IOR('F', 8, struct rw_fp_qtee_caps_local)
#define RW_FP_IOC_PROBE_QTEE_SERVICES   _IOR('F', 10, struct rw_fp_qtee_services_local)

struct rw_fp_qtee_services_local {
	uint32_t abi_version;
	uint32_t probed;
	uint32_t method;
	uint32_t flags;
	uint32_t client_env_id;
	uint32_t handles_opened;
	uint32_t handles_released;
	uint32_t all_released_ok;
	uint32_t shm_deleted_ok;
	uint32_t goodix_arch;
	int32_t  qseecompat_rc;
	int32_t  appclient_rc;
	int32_t  apploader3_rc;
	int32_t  uid82_rc;
	int32_t  goodix_lookup_rc;
	int32_t  appclient_goodix_rc;
};
_Static_assert(sizeof(struct rw_fp_qtee_services_local) == 64u, "rw_fp_qtee_services_local must be 64 B");

struct rw_fp_qtee_caps_local {
	uint32_t abi_version;
	uint32_t probed;
	uint32_t smcinvoke_call_id;
	uint32_t shm_bridge_create_id;
	uint32_t qseecompat_apploader_uid;
	uint32_t smcinvoke_avail;
	uint32_t shm_bridge_avail;
	uint32_t spi_clk_refcnt;
	uint32_t spi_clk_enable_count;
	uint32_t spi_clk_disable_count;
	uint64_t dma_max_phys_addr;
	uint32_t sep_apple_pay_supported;
	uint32_t smcinvoke_probe_method;
	int32_t  smcinvoke_probe_rc;
	int16_t  smcinvoke_probe_a1;
	uint16_t smcinvoke_probe_a2;
};
_Static_assert(sizeof(struct rw_fp_qtee_caps_local) == 64u, "rw_fp_qtee_caps_local must be 64 B");

struct rw_fp_state_local {
	uint32_t power_state;
	uint32_t finger_state;
	uint32_t hbm_active;
	uint32_t hbm_policy_enabled;
	uint32_t irq_asserted;
	uint32_t irq_count;
	uint32_t reset_count;
	uint32_t ufp_down_count;
	uint32_t ufp_hold_count;
	uint32_t hbm_on_count;
	uint32_t hbm_timeout_count;
	uint32_t tz_spi_denied_count;
	uint32_t saved_dbv;
	uint32_t current_dbv;
};

struct rw_fp_caps_local {
	uint32_t abi_version;
	uint32_t sensor_kind;
	uint32_t spi_boundary;
	uint32_t qup_id;
	uint32_t spi_max_hz;
	uint16_t gpio_pwr;
	uint16_t gpio_rst;
	uint16_t gpio_irq;
	uint16_t ufp_center_x;
	uint16_t ufp_center_y;
	uint16_t ufp_radius;
	uint16_t hbm_dbv;
	uint16_t hbm_max_ms;
	uint32_t qsee_ta_bytes;
	uint32_t sep_apple_pay_supported;
	char     qsee_ta_name[32];
};

struct rw_fp_evt_local {
	uint32_t magic;
	uint16_t version;
	uint16_t type;
	uint64_t timestamp_abs;
	uint64_t mono_ms;
	uint16_t x_px;
	uint16_t y_px;
	uint16_t major_px;
	uint16_t dbv_value;
	uint32_t dwell_ms;
	uint32_t flags;
	uint32_t seq;
	uint32_t reserved[5];
};

static void
read_mode(char *buf, size_t cap)
{
	strlcpy(buf, "off", cap);
	int fd = open(RW_BIO_MODE_PATH, O_RDONLY);
	if (fd >= 0) {
		ssize_t n = read(fd, buf, cap - 1);
		close(fd);
		if (n > 0) {
			buf[n] = '\0';
			buf[strcspn(buf, "\r\n \t")] = '\0';
		}
	}
}

static bool
read_lockscreen_opt(void)
{
	char buf[32] = "";
	int fd = open(RW_BIO_LOCKSCREEN_PATH, O_RDONLY);
	if (fd < 0) return false;
	ssize_t n = read(fd, buf, sizeof(buf) - 1);
	close(fd);
	if (n <= 0) return false;
	buf[n] = '\0';
	buf[strcspn(buf, "\r\n \t")] = '\0';
	return (strcmp(buf, "1") == 0 || strcmp(buf, "on") == 0 || strcmp(buf, "true") == 0);
}

static int
write_lockscreen_opt(bool on)
{
	if (!rw_bio_validate_path(RW_BIO_LOCKSCREEN_PATH)) {
		return -1;
	}
	const char *val = on ? "on\n" : "off\n";
	if (rw_bio_write_atomic_file(RW_BIO_LOCKSCREEN_PATH, val, strlen(val), 0644) != 0) {
		return -2;
	}
#ifdef __APPLE__
	(void)notify_post(RW_BIO_NOTIFY_CONFIG_CHANGED);
#endif
	return 0;
}

static bool
read_fp_f2_opt(void)
{
	char buf[32] = "";
	int fd = open(RW_BIO_FP_F2_OPTIN_PATH, O_RDONLY);
	if (fd < 0) return false;
	ssize_t n = read(fd, buf, sizeof(buf) - 1u);
	close(fd);
	if (n <= 0) return false;
	buf[n] = '\0';
	buf[strcspn(buf, "\r\n \t")] = '\0';
	return (strcmp(buf, "1") == 0 || strcmp(buf, "on") == 0 || strcmp(buf, "true") == 0);
}

static bool
load_ufp_state(struct rw_bio_ufp_state *st)
{
	rw_bio_ufp_state_init(st);
	if (!rw_bio_validate_path(RW_BIO_UFP_STATE_PATH)) return false;
	int fd = open(RW_BIO_UFP_STATE_PATH, O_RDONLY | O_NOFOLLOW | O_CLOEXEC);
	if (fd < 0) return (errno == ENOENT);
	struct stat sb;
	if (fstat(fd, &sb) != 0 || !S_ISREG(sb.st_mode) || sb.st_size != (off_t)sizeof(*st)) {
		close(fd);
		return false;
	}
	struct rw_bio_ufp_state tmp;
	ssize_t n = read(fd, &tmp, sizeof(tmp));
	close(fd);
	if (n == (ssize_t)sizeof(tmp) && rw_bio_ufp_state_validate(&tmp)) {
		*st = tmp;
		return true;
	}
	return false;
}

static int
save_ufp_state(const struct rw_bio_ufp_state *st)
{
	if (st == NULL || !rw_bio_validate_path(RW_BIO_UFP_STATE_PATH)) return -1;
	return rw_bio_write_atomic_file(RW_BIO_UFP_STATE_PATH, st, sizeof(*st), 0644) == 0 ? 0 : -2;
}

static const char *
rw_fp_qtee_rc_name_local(int32_t rc)
{
	switch (rc) {
	case 0: return "ok";
	case -1: return "not_supported";
	case -2: return "einval_arg";
	case -3: return "einval_addr";
	case -4: return "eopnotsupp";
	case -5: return "enomem";
	case -12: return "v2_ebusy";
	case 2: return "waitq_sleep";
	case (int32_t)0x80000001u: return "qtee_err_0x80000001";
	default: return "qtee_rc_other";
	}
}

static const char *
rw_fp_qtee_method_name_local(uint32_t method)
{
	switch (method) {
	case 0u: return "is_call_avail";
	case 1u: return "smc64_0x72000600_bss";
	case 2u: return "smc32_0x32000600_low4g";
	case 3u: return "v2_64_0x72000602_bss";
	case 4u: return "v2_32_0x32000602_low4g";
	case 5u: return "v2_64_0x72000602_lowdma";
	case 6u: return "smc64_0x72000600_lowdma";
	case 7u: return "v2_64_0x72000602_4reg";
	case 8u: return "client_env_direct_lowdma";
	case 9u: return "client_env_shm_lowdma";
	default: return "unknown";
	}
}

static void
print_qtee_services_line(const struct rw_fp_qtee_services_local *sv)
{
	printf("QTEE_SVC: probed=%u method=%u(%s) ok=%u env=%u "
	       "qseecompat(0x7a)=%u(rc=%d) appclient(0x97)=%u(rc=%d) "
	       "apploader(0x03)=%u(rc=%d) uid82(0x82)=%u(rc=%d) "
	       "goodix_ta(res=%u,arch=%u,lrc=%d,ac_res=%u,ac_rc=%d) "
	       "handles=%u/%u(rel_ok=%u) shm=%u/%u sep_apple_pay=0\n",
	    sv->probed, sv->method, rw_fp_qtee_method_name_local(sv->method),
	    (sv->flags & (1u << 0)) ? 1u : 0u, sv->client_env_id,
	    (sv->flags & (1u << 1)) ? 1u : 0u, (int)sv->qseecompat_rc,
	    (sv->flags & (1u << 2)) ? 1u : 0u, (int)sv->appclient_rc,
	    (sv->flags & (1u << 3)) ? 1u : 0u, (int)sv->apploader3_rc,
	    (sv->flags & (1u << 4)) ? 1u : 0u, (int)sv->uid82_rc,
	    (sv->flags & (1u << 5)) ? 1u : 0u, sv->goodix_arch, (int)sv->goodix_lookup_rc,
	    (sv->flags & (1u << 6)) ? 1u : 0u, (int)sv->appclient_goodix_rc,
	    sv->handles_released, sv->handles_opened, sv->all_released_ok,
	    (sv->flags & (1u << 7)) ? 1u : 0u, sv->shm_deleted_ok);
}

static int
cmd_probe_qtee_services(void)
{
	int ffd = open(RW_FP_DEV_PATH_LOCAL, O_RDONLY | O_NONBLOCK);
	if (ffd < 0) {
		printf("QTEE_SVC_FAIL: cannot open %s (%s)\n", RW_FP_DEV_PATH_LOCAL, strerror(errno));
		return 2;
	}
	struct rw_fp_qtee_services_local sv;
	memset(&sv, 0, sizeof(sv));
	int rc = ioctl(ffd, RW_FP_IOC_PROBE_QTEE_SERVICES, &sv);
	close(ffd);
	if (rc != 0) {
		printf("QTEE_SVC_FAIL: ioctl RC=%d (%s)\n", rc, strerror(errno));
		return 1;
	}
	print_qtee_services_line(&sv);
	return ((sv.flags & (1u << 0)) != 0u && sv.all_released_ok == 1u && sv.shm_deleted_ok == 1u) ? 0 : 1;
}

static int
cmd_probe_qtee_ex(bool verbose)
{
	int ffd = open(RW_FP_DEV_PATH_LOCAL, O_RDONLY | O_NONBLOCK);
	if (ffd < 0) {
		printf("QTEE_PROBE_FAIL: cannot open %s (%s)\n", RW_FP_DEV_PATH_LOCAL, strerror(errno));
		return 2;
	}
	struct rw_fp_qtee_caps_local qc;
	memset(&qc, 0, sizeof(qc));
	int rc = ioctl(ffd, RW_FP_IOC_GET_QTEE_CAPS, &qc);
	struct rw_fp_qtee_services_local sv;
	bool have_sv = false;
	memset(&sv, 0, sizeof(sv));
	if (rc == 0 && verbose) {
		if (ioctl(ffd, RW_FP_IOC_PROBE_QTEE_SERVICES, &sv) == 0) {
			have_sv = true;
		}
	}
	close(ffd);
	if (rc != 0) {
		printf("QTEE_PROBE_FAIL: ioctl RC=%d (%s)\n", rc, strerror(errno));
		return 1;
	}
	if (qc.smcinvoke_probe_method != 0u) {
		printf("QTEE_CAPS: probed=%u smcinvoke(0x%08x)=%u shm_bridge(0x%08x)=%u "
		       "apploader_uid=0x%x dma_max=0x%llx spi_clk(ref=%u,en=%u,dis=%u) sep_apple_pay=%u "
		       "probe(m=%u,rc=%d,a1=%d,a2=0x%x)\n",
		    qc.probed, qc.smcinvoke_call_id, qc.smcinvoke_avail,
		    qc.shm_bridge_create_id, qc.shm_bridge_avail,
		    qc.qseecompat_apploader_uid, (unsigned long long)qc.dma_max_phys_addr,
		    qc.spi_clk_refcnt, qc.spi_clk_enable_count, qc.spi_clk_disable_count,
		    qc.sep_apple_pay_supported,
		    qc.smcinvoke_probe_method, (int)qc.smcinvoke_probe_rc,
		    (int)qc.smcinvoke_probe_a1, (unsigned)qc.smcinvoke_probe_a2);
	} else {
		printf("QTEE_CAPS: probed=%u smcinvoke(0x%08x)=%u shm_bridge(0x%08x)=%u "
		       "apploader_uid=0x%x dma_max=0x%llx spi_clk(ref=%u,en=%u,dis=%u) sep_apple_pay=%u\n",
		    qc.probed, qc.smcinvoke_call_id, qc.smcinvoke_avail,
		    qc.shm_bridge_create_id, qc.shm_bridge_avail,
		    qc.qseecompat_apploader_uid, (unsigned long long)qc.dma_max_phys_addr,
		    qc.spi_clk_refcnt, qc.spi_clk_enable_count, qc.spi_clk_disable_count,
		    qc.sep_apple_pay_supported);
	}
	if (verbose) {
		if ((qc.smcinvoke_probe_method == 8u || qc.smcinvoke_probe_method == 9u) &&
		    qc.smcinvoke_probe_rc == 0) {
			unsigned v_maj = ((unsigned)qc.smcinvoke_probe_a2 >> 12) & 0xFu;
			unsigned v_min = ((unsigned)qc.smcinvoke_probe_a2 >> 8) & 0xFu;
			unsigned v_pat = (unsigned)qc.smcinvoke_probe_a2 & 0xFFu;
			printf("QTEE_DIAG: method=%u(%s) rc=0(ok) client_env_id=%d qtee_ver=%u.%u.%u(0x%04x)\n",
			    qc.smcinvoke_probe_method, rw_fp_qtee_method_name_local(qc.smcinvoke_probe_method),
			    (int)qc.smcinvoke_probe_a1, v_maj, v_min, v_pat,
			    (unsigned)qc.smcinvoke_probe_a2);
		} else {
			printf("QTEE_DIAG: method=%u(%s) rc=%d(0x%08x,%s) resp_type_a1=%d result_a2=0x%x\n",
			    qc.smcinvoke_probe_method, rw_fp_qtee_method_name_local(qc.smcinvoke_probe_method),
			    (int)qc.smcinvoke_probe_rc, (unsigned)(uint32_t)qc.smcinvoke_probe_rc,
			    rw_fp_qtee_rc_name_local(qc.smcinvoke_probe_rc),
			    (int)qc.smcinvoke_probe_a1, (unsigned)qc.smcinvoke_probe_a2);
		}
		if (have_sv) {
			print_qtee_services_line(&sv);
		}
	}
	return 0;
}

static int
cmd_self_check_ro(void)
{
	/* Strictly O_RDONLY, zero hardware side effects, zero PII, zero LUN 5 / PMIC touch */
	char mode[32];
	read_mode(mode, sizeof(mode));
	int mode_kind = (strcmp(mode, "face") == 0) ? 1 :
	                (strcmp(mode, "ufp") == 0) ? 2 :
	                (strcmp(mode, "face+ufp") == 0) ? 3 : 0;
	bool ls_opt = read_lockscreen_opt();
	bool f2_opt = read_fp_f2_opt();

	struct rw_bio_sb_watcher_state ws;
	rw_bio_sb_watcher_init(&ws);
	(void)rw_bio_sb_watcher_reconcile(&ws, mode_kind, ls_opt);

	struct rw_bio_face_store fst;
	int f_rc = rw_bio_load_store_file(&fst);
	unsigned face_enrolled = (f_rc == RW_BIO_FACE_OK && fst.pose_count > 0u) ? 1u : 0u;
	unsigned face_poses = face_enrolled ? (unsigned)fst.pose_count : 0u;
	unsigned face_locked = face_enrolled ? (unsigned)fst.locked_out : 0u;
	unsigned face_crc_ok = (f_rc == RW_BIO_FACE_OK) ? 1u : 0u;
	unsigned face_iso = (rw_bio_validate_path(RW_BIO_TEMPLATE_PATH) &&
	                     !rw_bio_validate_path("/data/vendor/goodix/template.bin")) ? 1u : 0u;

	struct rw_bio_ufp_state ust;
	(void)load_ufp_state(&ust);
	unsigned ufp_dev = (access(RW_FP_DEV_PATH_LOCAL, R_OK) == 0) ? 1u : 0u;
	unsigned cam_dev = (access(REDWOOD_CAMERA_DEVICE, R_OK) == 0) ? 1u : 0u;

	unsigned gps_dev = (access("/dev/redwood-gps", R_OK) == 0) ? 1u : 0u;
	unsigned gnssd_bin = (access("/redwood/bin/redwood_gnssd", X_OK) == 0) ? 1u : 0u;
	unsigned loc_dylib = (access("/redwood/lib/libredwood26_location.dylib", R_OK) == 0) ? 1u : 0u;
	unsigned xtra_cached = (access("/private/var/db/locationd/xtra3grc.bin", R_OK) == 0) ? 1u : 0u;

	char gps_state[32] = "unavailable";
	uint32_t gps_loc = 0u, gps_s2 = 0u, gps_lun5 = 0u;
#ifdef __APPLE__
	char gprobe[640];
	size_t glen = sizeof(gprobe) - 1u;
	memset(gprobe, 0, sizeof(gprobe));
	if (sysctlbyname("hw.nx789j_gps_probe", gprobe, &glen, NULL, 0) == 0 && glen > 0u) {
		gprobe[glen < sizeof(gprobe) ? glen : sizeof(gprobe) - 1u] = '\0';
		const char *sp = strstr(gprobe, "state=");
		if (sp != NULL) {
			sp += 6;
			size_t k = 0u;
			while (k + 1u < sizeof(gps_state) && sp[k] != '\0' && sp[k] != ' ' && sp[k] != '\n') {
				gps_state[k] = sp[k];
				k++;
			}
			gps_state[k] = '\0';
		}
		(void)rw_bio_parse_kv_u32(gprobe, "loc=", &gps_loc);
		(void)rw_bio_parse_kv_u32(gprobe, "s2=", &gps_s2);
		(void)rw_bio_parse_kv_u32(gprobe, "lun5_touched=", &gps_lun5);
	}
#endif

	printf("BIO_GNSS_RO_SELFCHECK: mode=%s lockscreen=%s sb_watcher=event_driven_zero_poll "
	       "idle_poll_hz=%u os_obs=%u face(enrolled=%u,poses=%u,locked=%u,crc=%u,iso=%u) "
	       "ufp(dev=%u,locked=%u,f2_optin=%u) cam_dev=%u "
	       "gnss(dev=%u,gnssd=%u,loc_dylib=%u,xtra=%u,loc=%u,s2=%u,lun5=%u,state=%s) "
	       "sep_apple_pay=0 pmic_wr=0\n",
	    mode, ls_opt ? "on" : "off",
	    ws.idle_poll_hz, ws.os_observers_active,
	    face_enrolled, face_poses, face_locked, face_crc_ok, face_iso,
	    ufp_dev, ust.locked_out, f2_opt ? 1u : 0u, cam_dev,
	    gps_dev, gnssd_bin, loc_dylib, xtra_cached,
	    gps_loc, gps_s2, gps_lun5, gps_state);

	bool ok = (ws.idle_poll_hz == 0u && face_iso == 1u && gps_lun5 == 0u &&
	           (mode_kind != 0 || ws.os_observers_active == 0u));
	return ok ? 0 : 1;
}

static int
cmd_probe_qtee(void)
{
	return cmd_probe_qtee_ex(false);
}

static int
cmd_status(void)
{
	char mode[32];
	read_mode(mode, sizeof(mode));

	struct redwood_camera_info info;
	int cfd = rw_bio_open_front_native(&info, false);
	if (cfd >= 0) {
		printf("front_camera: /dev/redwood-camera sensor=2 LIVE (chip=0x%04x %ux%u stride=%u flags=0x%x)\n",
		    info.front_chip_id, info.width, info.height, info.stride, info.flags);
		close(cfd);
	} else {
		printf("front_camera: /dev/redwood-camera unavailable\n");
	}

	int ffd = open(RW_FP_DEV_PATH_LOCAL, O_RDONLY | O_NONBLOCK);
	if (ffd >= 0) {
		struct rw_fp_caps_local caps;
		memset(&caps, 0, sizeof(caps));
		if (ioctl(ffd, RW_FP_IOC_GET_CAPS, &caps) == 0) {
			printf("ufp_fp: /dev/redwood-fp LIVE (abi=%u qup=%u tz_boundary=%u ta=%s(%uB) circle=(%u,%u,r=%u) hbm=0x%x/%ums sep_apple_pay=%u)\n",
			    caps.abi_version, caps.qup_id, caps.spi_boundary, caps.qsee_ta_name, caps.qsee_ta_bytes,
			    caps.ufp_center_x, caps.ufp_center_y, caps.ufp_radius, caps.hbm_dbv, caps.hbm_max_ms,
			    caps.sep_apple_pay_supported);
		}
		struct rw_fp_state_local fst;
		memset(&fst, 0, sizeof(fst));
		if (ioctl(ffd, RW_FP_IOC_GET_STATE, &fst) == 0) {
			printf("ufp_state: pwr=%u finger=%u down_cnt=%u hold_cnt=%u hbm=%u tz_denied=%u\n",
			    fst.power_state, fst.finger_state, fst.ufp_down_count, fst.ufp_hold_count,
			    fst.hbm_active, fst.tz_spi_denied_count);
		}
		close(ffd);
	}

	struct rw_bio_face_store st;
	int sret = rw_bio_load_store_file(&st);
	if (sret == RW_BIO_FACE_OK) {
		printf("face_store: ENROLLED poses=%u strikes=%u locked_out=%u path=%s\n",
		    st.pose_count, st.failed_strikes, st.locked_out, RW_BIO_TEMPLATE_PATH);
	} else {
		printf("face_store: NOT_ENROLLED (rc=%d)\n", sret);
	}
	printf("broker_mode: %s (opt-in only; ApplePay/SEP/Passcode=HARD_DENIED)\n", mode);
	printf("lockscreen_convenience: %s (AFU-only; BFU requires native passcode)\n",
	    read_lockscreen_opt() ? "on" : "off");
	struct rw_bio_ufp_state ust;
	(void)load_ufp_state(&ust);
	printf("ufp_lockout: strikes=%u/%u locked_out=%u verifies=%u hbm_to=%u fp_f2_optin=%s\n",
	    ust.failed_strikes, RW_BIO_UFP_MAX_STRIKES, ust.locked_out,
	    ust.total_verifies, ust.total_hbm_timeouts, read_fp_f2_opt() ? "on" : "off");
#ifdef __APPLE__
	char ks_line[256];
	size_t ks_len = sizeof(ks_line) - 1u;
	memset(ks_line, 0, sizeof(ks_line));
	if (sysctlbyname("hw.nx789j_keystore", ks_line, &ks_len, NULL, 0) == 0 && ks_len > 0u) {
		ks_line[ks_len < sizeof(ks_line) ? ks_len : sizeof(ks_line) - 1u] = '\0';
		struct rw_bio_ks_telemetry ks;
		if (rw_bio_parse_keystore_sysctl(ks_line, &ks)) {
			printf("keystore_ro: has_pass=%u locked=%u unlocked_once=%u pending=%u damaged=%u sls=%u blocked_sec=%u\n",
			    ks.has_pass, ks.locked, ks.unlocked_once, ks.pending, ks.damaged, ks.sls, ks.blocked_sec);
		}
	}
#endif
	return 0;
}

static bool
probe_sapd_loopback(int *http_status_out, size_t *sig_bytes_out)
{
	if (http_status_out != NULL) *http_status_out = 0;
	if (sig_bytes_out != NULL) *sig_bytes_out = 0u;

	int sock = socket(AF_INET, SOCK_STREAM, 0);
	if (sock < 0) return false;

	struct timeval tv;
	tv.tv_sec = 3;
	tv.tv_usec = 0;
	(void)setsockopt(sock, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
	(void)setsockopt(sock, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof(tv));

	struct sockaddr_in sa;
	memset(&sa, 0, sizeof(sa));
	sa.sin_family = AF_INET;
	sa.sin_port = htons(8099);
	sa.sin_addr.s_addr = htonl(INADDR_LOOPBACK);

	if (connect(sock, (struct sockaddr *)&sa, sizeof(sa)) != 0) {
		close(sock);
		return false;
	}

	static const char req[] =
	    "POST /sign HTTP/1.0\r\n"
	    "Host: 127.0.0.1:8099\r\n"
	    "Content-Type: application/octet-stream\r\n"
	    "Content-Length: 16\r\n"
	    "Connection: close\r\n"
	    "\r\n"
	    "redwood-doc-ping";
	size_t req_len = sizeof(req) - 1u;
	size_t sent = 0u;
	while (sent < req_len) {
		ssize_t w = send(sock, req + sent, req_len - sent, 0);
		if (w < 0 && errno == EINTR) continue;
		if (w <= 0) {
			close(sock);
			return false;
		}
		sent += (size_t)w;
	}

	uint8_t resp[4096];
	size_t total = 0u;
	while (total < sizeof(resp)) {
		ssize_t r = recv(sock, resp + total, sizeof(resp) - total, 0);
		if (r < 0 && errno == EINTR) continue;
		if (r <= 0) break;
		total += (size_t)r;
	}
	close(sock);

	int code = 0;
	size_t blen = 0u;
	if (!rw_bio_parse_http_sig_resp(resp, total, &code, &blen)) {
		return false;
	}
	if (http_status_out != NULL) *http_status_out = code;
	if (sig_bytes_out != NULL) *sig_bytes_out = blen;
	return (code == 200 && blen >= 64u);
}

static bool
probe_http_get_body(const char *url, int *http_code_out, char *body_out, size_t body_cap, size_t *body_len_out)
{
	if (http_code_out != NULL) *http_code_out = 0;
	if (body_len_out != NULL) *body_len_out = 0u;
	if (body_out != NULL && body_cap > 0u) body_out[0] = '\0';

	char host[128], path[192], port_s[16];
	uint16_t port = 0u;
	if (!rw_anisette_parse_http_endpoint(url, host, sizeof(host), &port, path, sizeof(path))) {
		return false;
	}
	snprintf(port_s, sizeof(port_s), "%u", (unsigned)port);

	struct addrinfo hints, *res = NULL;
	memset(&hints, 0, sizeof(hints));
	hints.ai_family = AF_INET;
	hints.ai_socktype = SOCK_STREAM;
	if (getaddrinfo(host, port_s, &hints, &res) != 0 || res == NULL) {
		return false;
	}

	int sock = socket(res->ai_family, res->ai_socktype, res->ai_protocol);
	if (sock < 0) {
		freeaddrinfo(res);
		return false;
	}
	bool is_loopback = (strcmp(host, "127.0.0.1") == 0 || strcmp(host, "localhost") == 0);
	struct timeval tv = { .tv_sec = is_loopback ? 16 : 2, .tv_usec = 0 };
	(void)setsockopt(sock, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
	(void)setsockopt(sock, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof(tv));
	if (connect(sock, res->ai_addr, res->ai_addrlen) != 0) {
		close(sock);
		freeaddrinfo(res);
		return false;
	}
	freeaddrinfo(res);

	char req[512];
	int rlen = snprintf(req, sizeof(req),
	    "GET %s HTTP/1.0\r\nHost: %s:%u\r\nAccept: application/json\r\nConnection: close\r\n\r\n",
	    path, host, (unsigned)port);
	if (rlen <= 0 || (size_t)rlen >= sizeof(req)) {
		close(sock);
		return false;
	}
	size_t sent = 0u;
	while (sent < (size_t)rlen) {
		ssize_t w = send(sock, req + sent, (size_t)rlen - sent, 0);
		if (w < 0 && errno == EINTR) continue;
		if (w <= 0) {
			close(sock);
			return false;
		}
		sent += (size_t)w;
	}

	uint8_t resp[8192];
	size_t total = 0u;
	while (total < sizeof(resp) - 1u) {
		ssize_t r = recv(sock, resp + total, sizeof(resp) - 1u - total, 0);
		if (r < 0 && errno == EINTR) continue;
		if (r <= 0) break;
		total += (size_t)r;
	}
	close(sock);
	resp[total] = '\0';

	int code = 0;
	size_t blen = 0u;
	if (!rw_bio_parse_http_sig_resp(resp, total, &code, &blen)) {
		return false;
	}
	if (http_code_out != NULL) *http_code_out = code;
	if (code != 200 || blen == 0u || blen > total) {
		return false;
	}
	const char *body = (const char *)(resp + (total - blen));
	if (body_out != NULL && body_cap > 1u) {
		size_t cp = blen < body_cap - 1u ? blen : body_cap - 1u;
		memcpy(body_out, body, cp);
		body_out[cp] = '\0';
		if (body_len_out != NULL) *body_len_out = cp;
	} else if (body_len_out != NULL) {
		*body_len_out = blen;
	}
	return true;
}

static bool
probe_anisette_http(const char *url, int *http_code_out, bool *has_mid_out,
    bool *has_otp_out, bool *has_lu_out, uint64_t *rinfo_out)
{
	if (has_mid_out != NULL) *has_mid_out = false;
	if (has_otp_out != NULL) *has_otp_out = false;
	if (has_lu_out != NULL) *has_lu_out = false;
	if (rinfo_out != NULL) *rinfo_out = RW_ANISETTE_DEFAULT_RINFO;
	char body[4096];
	size_t blen = 0u;
	if (!probe_http_get_body(url, http_code_out, body, sizeof(body), &blen)) {
		return false;
	}
	return rw_anisette_check_json_body(body, blen, has_mid_out, has_otp_out, has_lu_out, rinfo_out);
}

static bool
probe_store_amd_http(const char *base_url, int *http_code_out, bool *has_mid_out, bool *has_otp_out)
{
	if (has_mid_out != NULL) *has_mid_out = false;
	if (has_otp_out != NULL) *has_otp_out = false;
	char full[384], body[4096];
	size_t blen = strlen(base_url);
	while (blen > 0u && base_url[blen - 1u] == '/') blen--;
	int n = snprintf(full, sizeof(full), "%.*s/store", (int)blen, base_url);
	if (n <= 0 || (size_t)n >= sizeof(full)) return false;
	size_t rlen = 0u;
	if (!probe_http_get_body(full, http_code_out, body, sizeof(body), &rlen)) {
		return false;
	}
	return rw_anisette_check_store_json_body(body, rlen, has_mid_out, has_otp_out);
}

static bool
probe_kbsync_http(const char *base_url, int *http_code_out, bool *has_kb_out, uint64_t *bytes_out)
{
	if (has_kb_out != NULL) *has_kb_out = false;
	if (bytes_out != NULL) *bytes_out = 0ULL;
	char full[384], body[4096];
	size_t blen = strlen(base_url);
	while (blen > 0u && base_url[blen - 1u] == '/') blen--;
	int n = snprintf(full, sizeof(full), "%.*s/kbsync?dsid=1", (int)blen, base_url);
	if (n <= 0 || (size_t)n >= sizeof(full)) return false;
	size_t rlen = 0u;
	if (!probe_http_get_body(full, http_code_out, body, sizeof(body), &rlen)) {
		return false;
	}
	return rw_anisette_check_kbsync_json_body(body, rlen, has_kb_out, bytes_out);
}

static int
cmd_doctor(void)
{
	int warnings = 0;

	int http_code = 0;
	size_t sig_len = 0u;
	bool sap_ok = probe_sapd_loopback(&http_code, &sig_len);
	printf("sapd_live: %s (http=%d sig=%zu B)\n", sap_ok ? "PASS" : "FAIL", http_code, sig_len);
	if (!sap_ok) warnings++;

	char sf[64] = "143465-19,29 (default)";
	int sfd = open("/private/var/hakios_sapd/storefront.txt", O_RDONLY);
	if (sfd >= 0) {
		ssize_t n = read(sfd, sf, sizeof(sf) - 1u);
		close(sfd);
		if (n > 0) {
			sf[n] = '\0';
			sf[strcspn(sf, "\r\n \t")] = '\0';
		}
	}
	printf("storefront: %s\n", sf);

	char ani_raw[320] = "", ani_clean[320] = "";
	bool ani_on = false;
	int afd = open(RW_ANISETTE_URL_PATH, O_RDONLY);
	if (afd >= 0) {
		ssize_t n = read(afd, ani_raw, sizeof(ani_raw) - 1u);
		close(afd);
		if (n > 0) {
			ani_raw[n] = '\0';
			ani_on = rw_anisette_sanitize_url(ani_raw, ani_clean, sizeof(ani_clean));
		}
	}
	printf("anisette_relay: %s\n", ani_on ? ani_clean : "off (opt-in via redwood_bio_ctl anisette <url>)");
	if (ani_on && strncmp(ani_clean, "http://", 7u) == 0) {
		int ahttp = 0;
		bool amid = false, aotp = false, alu = false;
		uint64_t arinfo = 0ULL;
		bool aok = probe_anisette_http(ani_clean, &ahttp, &amid, &aotp, &alu, &arinfo);
		printf("anisette_live: %s (http=%d mid=%d otp=%d lu=%d rinfo=%llu)\n",
		    aok ? "PASS" : "FAIL", ahttp, amid ? 1 : 0, aotp ? 1 : 0, alu ? 1 : 0,
		    (unsigned long long)arinfo);
		if (!aok) warnings++;
		if (rw_anisette_is_loopback_url(ani_clean)) {
			int shttp = 0, khttp = 0;
			bool smid = false, sotp = false, has_kb = false;
			uint64_t kb_bytes = 0ULL;
			bool sok = probe_store_amd_http(ani_clean, &shttp, &smid, &sotp);
			printf("anisette_store_live: %s (http=%d amd_m=%d amd=%d)\n",
			    sok ? "PASS" : "FAIL", shttp, smid ? 1 : 0, sotp ? 1 : 0);
			if (!sok) warnings++;
			bool kok = probe_kbsync_http(ani_clean, &khttp, &has_kb, &kb_bytes);
			printf("anisette_kbsync_live: %s (http=%d bytes=%llu)\n",
			    kok ? "PASS" : "FAIL", khttp, (unsigned long long)kb_bytes);
			if (!kok) warnings++;
		}
	}

	bool sub_ok = (access("/var/jb/usr/lib/libsubstrate.dylib", R_OK) == 0);
	printf("akd_kc_substrate: %s (/var/jb/usr/lib/libsubstrate.dylib)\n", sub_ok ? "PASS" : "MISSING");
	if (!sub_ok) warnings++;

	bool akd_pl = (access("/System/Library/LaunchDaemons/com.apple.akd.plist", R_OK) == 0);
	printf("akd_daemon_plist: %s (/System/Library/LaunchDaemons/com.apple.akd.plist)\n", akd_pl ? "PASS" : "MISSING");
	if (!akd_pl) warnings++;

	bool anisetted_bin = (access("/redwood/bin/redwood_anisetted", X_OK) == 0);
	bool anisetted_pl = (access("/System/Library/LaunchDaemons/com.redwood.anisetted.plist", R_OK) == 0);
	printf("anisetted_ondevice: bin=%s plist=%s (enable via: redwood_bio_ctl anisette local)\n",
	    anisetted_bin ? "PASS" : "ABSENT", anisetted_pl ? "PASS" : "ABSENT");

	bool ic_store = false, ic_mad = false, ic_bio = false, ic_safe = true;
	int ifd = open("/redwood/etc/inject.conf", O_RDONLY);
	if (ifd >= 0) {
		char ic[4096];
		ssize_t n = read(ifd, ic, sizeof(ic) - 1u);
		close(ifd);
		if (n > 0) {
			ic[n] = '\0';
			ic_store = (strstr(ic, "libredwood26_store.dylib") != NULL &&
			            strstr(ic, "itunesstored") != NULL &&
			            strstr(ic, "storekitd") != NULL &&
			            strstr(ic, "amsengagementd") != NULL &&
			            strstr(ic, "appleaccountd") != NULL);
			ic_mad = (strstr(ic, "mobileactivationd") != NULL);
			const char *bio_p = strstr(ic, "libredwood26_bio.dylib");
			if (bio_p != NULL) {
				ic_bio = true;
				const char *semi = strchr(bio_p, ';');
				size_t blen = semi != NULL ? (size_t)(semi - bio_p) : strlen(bio_p);
				char bio_seg[512];
				if (blen >= sizeof(bio_seg)) blen = sizeof(bio_seg) - 1u;
				memcpy(bio_seg, bio_p, blen);
				bio_seg[blen] = '\0';
				if (strstr(bio_seg, "Passbook") != NULL ||
				    strstr(bio_seg, "passd") != NULL ||
				    strstr(bio_seg, "SpringBoard") != NULL ||
				    strstr(bio_seg, "securityd") != NULL) {
					ic_safe = false;
				}
			}
		}
	}
	printf("inject_conf: store=%s mad=%s bio=%s bio_sep_isolated=%s\n",
	    ic_store ? "OK" : "MISSING", ic_mad ? "OK" : "MISSING", ic_bio ? "OK" : "MISSING", ic_safe ? "YES" : "VIOLATION");
	if (!ic_store || !ic_mad || !ic_bio || !ic_safe) warnings++;

	struct stat shm_st;
	if (lstat("/private/var/tmp/cam3ad_m4.shm", &shm_st) == 0) {
		printf("cam3ad_m4_shm: %lld B\n", (long long)shm_st.st_size);
	} else {
		printf("cam3ad_m4_shm: absent\n");
	}

	(void)cmd_status();
	printf("REDWOOD_BIO_STORE_DOCTOR_%s warnings=%d\n", warnings == 0 ? "PASS" : "WARN", warnings);
	return warnings == 0 ? 0 : 1;
}

static bool
rw_apns_normalize_hex(const char *raw, char *out, size_t cap, size_t *len_out)
{
	if (out != NULL && cap > 0u) out[0] = '\0';
	if (len_out != NULL) *len_out = 0u;
	if (raw == NULL || out == NULL || cap <= RW_APNS_TOKEN_MAX_HEX) return false;

	const char *s = raw;
	while (*s == ' ' || *s == '\t' || *s == '\r' || *s == '\n') s++;

	size_t raw_len = strlen(s);
	while (raw_len > 0u &&
	       (s[raw_len - 1u] == ' ' || s[raw_len - 1u] == '\t' ||
	        s[raw_len - 1u] == '\r' || s[raw_len - 1u] == '\n')) {
		raw_len--;
	}

	if (raw_len < RW_APNS_TOKEN_MIN_HEX || raw_len > RW_APNS_TOKEN_MAX_HEX || (raw_len & 1u) != 0u) {
		return false;
	}
	if (raw_len >= cap) return false;

	for (size_t i = 0u; i < raw_len; i++) {
		unsigned char c = (unsigned char)s[i];
		if (c >= '0' && c <= '9') {
			out[i] = (char)c;
		} else if (c >= 'a' && c <= 'f') {
			out[i] = (char)c;
		} else if (c >= 'A' && c <= 'F') {
			out[i] = (char)(c - 'A' + 'a');
		} else {
			out[0] = '\0';
			return false;
		}
	}
	out[raw_len] = '\0';
	if (len_out != NULL) *len_out = raw_len;
	return true;
}

static int
cmd_apns_token(int argc, char **argv)
{
	const char *sub = (argc >= 3) ? argv[2] : "status";

	if (strcmp(sub, "status") == 0) {
		int fd = open(RW_APNS_TOKEN_PATH, O_RDONLY | O_NOFOLLOW | O_CLOEXEC);
		if (fd < 0) {
			if (errno == ENOENT) {
				printf("APNS_TOKEN=absent path=%s\n", RW_APNS_TOKEN_PATH);
				return 0;
			}
			printf("APNS_TOKEN=error errno=%d path=%s\n", errno, RW_APNS_TOKEN_PATH);
			return 1;
		}
		char raw[RW_APNS_TOKEN_MAX_HEX + 32u];
		ssize_t n = read(fd, raw, sizeof(raw) - 1u);
		close(fd);
		if (n <= 0) {
			printf("APNS_TOKEN=invalid reason=empty path=%s\n", RW_APNS_TOKEN_PATH);
			return 1;
		}
		raw[n] = '\0';
		char norm[RW_APNS_TOKEN_MAX_HEX + 1u];
		size_t tlen = 0u;
		if (!rw_apns_normalize_hex(raw, norm, sizeof(norm), &tlen)) {
			memset(raw, 0, sizeof(raw));
			memset(norm, 0, sizeof(norm));
			printf("APNS_TOKEN=invalid reason=format path=%s\n", RW_APNS_TOKEN_PATH);
			return 1;
		}
		char head4[5], tail4[5];
		memcpy(head4, norm, 4u);
		head4[4] = '\0';
		memcpy(tail4, norm + (tlen - 4u), 4u);
		tail4[4] = '\0';
		memset(raw, 0, sizeof(raw));
		memset(norm, 0, sizeof(norm));
		printf("APNS_TOKEN=configured len=%zu bytes=%zu preview=%s...%s path=%s\n",
		    tlen, tlen / 2u, head4, tail4, RW_APNS_TOKEN_PATH);
		return 0;
	}

	if (strcmp(sub, "set") == 0) {
		if (argc < 4) {
			printf("Usage: redwood_bio_ctl apns-token set <64..128_even_hex>\n");
			return 2;
		}
		char norm[RW_APNS_TOKEN_MAX_HEX + 2u];
		size_t tlen = 0u;
		if (!rw_apns_normalize_hex(argv[3], norm, sizeof(norm) - 1u, &tlen)) {
			memset(norm, 0, sizeof(norm));
			printf("APNS_TOKEN_SET=fail reason=invalid_hex (expected 64..128 even hex chars)\n");
			return 2;
		}
		if (mkdir(RW_APNS_TOKEN_DIR, 0755) != 0 && errno != EEXIST) {
			memset(norm, 0, sizeof(norm));
			perror("mkdir /private/var/hakios_sapd");
			return 1;
		}
		int fd = open(RW_APNS_TOKEN_TMP_PATH, O_WRONLY | O_CREAT | O_TRUNC | O_NOFOLLOW | O_CLOEXEC, 0644);
		if (fd < 0) {
			memset(norm, 0, sizeof(norm));
			perror("open apns_token.txt.tmp");
			return 1;
		}
		norm[tlen] = '\n';
		size_t to_write = tlen + 1u;
		ssize_t w = write(fd, norm, to_write);
		int fchmod_rc = fchmod(fd, 0644);
		(void)fchown(fd, RW_BIO_MOBILE_UID, RW_BIO_MOBILE_GID);
		int fsync_rc = fsync(fd);
		int close_rc = close(fd);
		if (w != (ssize_t)to_write || fchmod_rc != 0 || fsync_rc != 0 || close_rc != 0) {
			memset(norm, 0, sizeof(norm));
			unlink(RW_APNS_TOKEN_TMP_PATH);
			printf("APNS_TOKEN_SET=fail reason=write_error\n");
			return 1;
		}
		if (rename(RW_APNS_TOKEN_TMP_PATH, RW_APNS_TOKEN_PATH) != 0) {
			memset(norm, 0, sizeof(norm));
			unlink(RW_APNS_TOKEN_TMP_PATH);
			perror("rename apns_token.txt");
			return 1;
		}
		char head4[5], tail4[5];
		memcpy(head4, norm, 4u);
		head4[4] = '\0';
		memcpy(tail4, norm + (tlen - 4u), 4u);
		tail4[4] = '\0';
		memset(norm, 0, sizeof(norm));
		printf("APNS_TOKEN_SET=ok len=%zu bytes=%zu preview=%s...%s path=%s\n",
		    tlen, tlen / 2u, head4, tail4, RW_APNS_TOKEN_PATH);
		return 0;
	}

	if (strcmp(sub, "clear") == 0) {
		if (unlink(RW_APNS_TOKEN_PATH) != 0 && errno != ENOENT) {
			perror("unlink apns_token.txt");
			return 1;
		}
		printf("APNS_TOKEN_CLEAR=ok path=%s\n", RW_APNS_TOKEN_PATH);
		return 0;
	}

	printf("Usage: redwood_bio_ctl apns-token <status|set <hex>|clear>\n");
	return 2;
}

int
main(int argc, char **argv)
{
	const char *cmd = argc >= 2 ? argv[1] : "status";
	if (strcmp(cmd, "status") == 0) {
		return cmd_status();
	}
	if (strcmp(cmd, "doctor") == 0) {
		return cmd_doctor();
	}
	if (strcmp(cmd, "self-check-ro") == 0) {
		return cmd_self_check_ro();
	}
	if (strcmp(cmd, "unlock-face") == 0) {
		struct rw_bio_face_store st;
		int lrc = rw_bio_load_store_file(&st);
		if (lrc != RW_BIO_FACE_OK) {
			printf("UNLOCK_FACE_NO_TEMPLATE rc=%d\n", lrc);
			return 2;
		}
		int crc_rc = rw_bio_store_clear_lockout(&st);
		if (crc_rc != RW_BIO_FACE_OK) {
			printf("UNLOCK_FACE_FAIL crc_rc=%d\n", crc_rc);
			return 3;
		}
		int src = rw_bio_save_store_file(&st);
#ifdef __APPLE__
		if (src == RW_BIO_FACE_OK) {
			(void)notify_post(RW_BIO_NOTIFY_CONFIG_CHANGED);
		}
#endif
		printf("UNLOCK_FACE_%s poses=%u strikes=0 locked=0 save_rc=%d\n",
		    src == RW_BIO_FACE_OK ? "OK" : "FAIL", st.pose_count, src);
		return src == RW_BIO_FACE_OK ? 0 : 3;
	}
	if (strcmp(cmd, "unlock-ufp") == 0) {
		struct rw_bio_ufp_state ust;
		(void)load_ufp_state(&ust);
		rw_bio_ufp_state_unlock(&ust);
		int src = save_ufp_state(&ust);
#ifdef __APPLE__
		if (src == 0) {
			(void)notify_post(RW_BIO_NOTIFY_CONFIG_CHANGED);
		}
#endif
		printf("UNLOCK_UFP_%s strikes=0 locked=0 save_rc=%d\n", src == 0 ? "OK" : "FAIL", src);
		return src == 0 ? 0 : 3;
	}
	if (strcmp(cmd, "probe-qtee") == 0) {
		return cmd_probe_qtee();
	}
	if (strcmp(cmd, "probe-qtee-diag") == 0) {
		return cmd_probe_qtee_ex(true);
	}
	if (strcmp(cmd, "probe-qtee-services") == 0) {
		return cmd_probe_qtee_services();
	}
	if (strcmp(cmd, "fp-f2-status") == 0) {
		struct rw_bio_ufp_state ust;
		(void)load_ufp_state(&ust);
		printf("fp_f2_optin: %s (boot-default OFF; store=/private/var/hakios/goodix/ isolated; /data/vendor/goodix/ FORBIDDEN)\n",
		    read_fp_f2_opt() ? "on" : "off");
		printf("ufp_lockout: strikes=%u/%u locked=%u verifies=%u hbm_timeouts=%u\n",
		    ust.failed_strikes, RW_BIO_UFP_MAX_STRIKES, ust.locked_out,
		    ust.total_verifies, ust.total_hbm_timeouts);
		return cmd_probe_qtee();
	}
	if (strcmp(cmd, "probe-front") == 0) {
		int want = argc >= 3 ? atoi(argv[2]) : 3;
		if (want < 1) want = 1;
		if (want > 3) want = 3;
		struct rw_bio_face_desc descs[3];
		int got = 0;
		int rc = rw_bio_capture_front_descs(want, descs, &got, true);
		float self_sim = (got >= 2) ? rw_bio_face_cosine(descs[0].vec, descs[1].vec) : 0.0f;
		printf("PROBE_FRONT_DONE rc=%d got=%d frame01_cos=%.4f\n", rc, got, self_sim);
		return rc == 0 ? 0 : 1;
	}
	if (strcmp(cmd, "enroll-face") == 0) {
		struct rw_bio_face_desc descs[3];
		int got = 0;
		int cap_rc = rw_bio_capture_front_descs(3, descs, &got, true);
		if (cap_rc != 0 || got <= 0) {
			printf("ENROLL_FACE_FAIL: front camera busy or unavailable (cap_rc=%d got=%d)\n", cap_rc, got);
			return 2;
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
			printf("ENROLL_FACE_FAIL: no usable face frame (captured=%d, room too dark or featureless)\n", got);
			return 2;
		}
		float self_sim = (st.pose_count >= 2u) ? rw_bio_face_cosine(st.poses[0], st.poses[1]) : 1.0f;
		int src = rw_bio_save_store_file(&st);
#ifdef __APPLE__
		if (src == RW_BIO_FACE_OK) {
			(void)notify_post(RW_BIO_NOTIFY_CONFIG_CHANGED);
		}
#endif
		printf("ENROLL_FACE_OK poses=%d self_cos=%.4f save_rc=%d path=%s\n",
		    added, self_sim, src, RW_BIO_TEMPLATE_PATH);
		return src == RW_BIO_FACE_OK ? 0 : 3;
	}
	if (strcmp(cmd, "verify-face") == 0) {
		float best = 0.0f;
		uint32_t strikes = 0, locked = 0;
		int vrc = rw_bio_verify_face_inproc(&best, &strikes, &locked, true);
		if (vrc == RW_BIO_FACE_ERR_IO || vrc == RW_BIO_FACE_ERR_CORRUPT || vrc == RW_BIO_FACE_ERR_PATH) {
			printf("VERIFY_FACE_UNAVAILABLE rc=%d strikes=%u locked=%u\n", vrc, strikes, locked);
			return 2;
		}
		if (vrc == RW_BIO_FACE_ERR_QUALITY) {
			printf("VERIFY_FACE_LOW_QUALITY best_score=%.4f strikes=%u locked=%u\n", best, strikes, locked);
			return 1;
		}
		printf("VERIFY_FACE_%s best_score=%.4f strikes=%u locked=%u\n",
		    vrc == RW_BIO_FACE_OK ? "MATCH" : "NO_MATCH", best, strikes, locked);
		return vrc == RW_BIO_FACE_OK ? 0 : 1;
	}
	if (strcmp(cmd, "clear-face") == 0) {
		unlink(RW_BIO_TEMPLATE_PATH);
#ifdef __APPLE__
		(void)notify_post(RW_BIO_NOTIFY_CONFIG_CHANGED);
#endif
		printf("CLEAR_FACE_OK\n");
		return 0;
	}
	if (strcmp(cmd, "anisette") == 0) {
		if (argc < 3) {
			char raw[320] = "", clean[320] = "";
			int fd = open(RW_ANISETTE_URL_PATH, O_RDONLY);
			if (fd >= 0) {
				ssize_t n = read(fd, raw, sizeof(raw) - 1u);
				close(fd);
				if (n > 0) {
					raw[n] = '\0';
					if (rw_anisette_sanitize_url(raw, clean, sizeof(clean))) {
						printf("ANISETTE_RELAY=%s\n", clean);
						return 0;
					}
				}
			}
			printf("ANISETTE_RELAY=off\n");
			return 0;
		}
		if (strcmp(argv[2], "off") == 0) {
			unlink(RW_ANISETTE_URL_PATH);
			/* Best-effort immediate clean shutdown of local loopback redwood_anisetted */
			int sh_http = 0;
			(void)probe_http_get_body("http://127.0.0.1:6969/shutdown", &sh_http, NULL, 0u, NULL);
			printf("ANISETTE_RELAY_SET=off\n");
			return 0;
		}
		if (strcmp(argv[2], "reprovision") == 0) {
			int ahttp = 0;
			bool amid = false, aotp = false, alu = false;
			uint64_t arinfo = 0ULL;
			bool aok = probe_anisette_http("http://127.0.0.1:6969/reprovision",
			    &ahttp, &amid, &aotp, &alu, &arinfo);
			printf("ANISETTE_REPROVISION_%s http=%d mid=%d otp=%d lu=%d rinfo=%llu\n",
			    aok ? "PASS" : "FAIL", ahttp, amid ? 1 : 0, aotp ? 1 : 0, alu ? 1 : 0,
			    (unsigned long long)arinfo);
			return aok ? 0 : 1;
		}
		if (strcmp(argv[2], "reprovision-store") == 0) {
			int shttp = 0;
			bool smid = false, sotp = false;
			char body[4096];
			size_t rlen = 0u;
			bool sok = probe_http_get_body("http://127.0.0.1:6969/store?reprovision=1",
			    &shttp, body, sizeof(body), &rlen) &&
			    rw_anisette_check_store_json_body(body, rlen, &smid, &sotp);
			printf("ANISETTE_REPROVISION_STORE_%s http=%d amd_m=%d amd=%d\n",
			    sok ? "PASS" : "FAIL", shttp, smid ? 1 : 0, sotp ? 1 : 0);
			return sok ? 0 : 1;
		}
		const char *url_arg = strcmp(argv[2], "local") == 0 ? "http://127.0.0.1:6969" : argv[2];
		char clean[320] = "";
		if (!rw_anisette_sanitize_url(url_arg, clean, sizeof(clean))) {
			printf("Invalid Anisette URL (use local | http://host:port | https://host/path | off | reprovision)\n");
			return 2;
		}
		(void)mkdir("/private/var/hakios_sapd", 0755);
		int fd = open(RW_ANISETTE_URL_PATH, O_WRONLY | O_CREAT | O_TRUNC, 0644);
		if (fd < 0) {
			perror("open anisette_url.txt");
			return 3;
		}
		size_t clen = strlen(clean);
		ssize_t w1 = write(fd, clean, clen);
		ssize_t w2 = write(fd, "\n", 1);
		(void)fchmod(fd, 0644);
		(void)fchown(fd, RW_BIO_MOBILE_UID, RW_BIO_MOBILE_GID);
		close(fd);
		if (w1 != (ssize_t)clen || w2 != 1) {
			return 3;
		}
		printf("ANISETTE_RELAY_SET=%s\n", clean);
		return 0;
	}
	if (strcmp(cmd, "test-anisette") == 0) {
		char url[320] = "";
		if (argc >= 3) {
			if (!rw_anisette_sanitize_url(argv[2], url, sizeof(url))) {
				printf("ANISETTE_TEST_FAIL invalid_url\n");
				return 2;
			}
		} else {
			char raw[320] = "";
			int fd = open(RW_ANISETTE_URL_PATH, O_RDONLY);
			if (fd >= 0) {
				ssize_t n = read(fd, raw, sizeof(raw) - 1u);
				close(fd);
				if (n > 0) {
					raw[n] = '\0';
					(void)rw_anisette_sanitize_url(raw, url, sizeof(url));
				}
			}
			if (url[0] == '\0') {
				printf("ANISETTE_TEST_OFF (configure via redwood_bio_ctl anisette http://<host>:6969)\n");
				return 2;
			}
		}
		if (strncmp(url, "https://", 8u) == 0) {
			printf("ANISETTE_TEST_SKIP_HTTPS url=%s (use NSURLSession path via AuthKit)\n", url);
			return 0;
		}
		int ahttp = 0;
		bool amid = false, aotp = false, alu = false;
		uint64_t arinfo = 0ULL;
		bool aok = probe_anisette_http(url, &ahttp, &amid, &aotp, &alu, &arinfo);
		printf("ANISETTE_TEST_%s url=%s http=%d mid=%d otp=%d lu=%d rinfo=%llu\n",
		    aok ? "PASS" : "FAIL", url, ahttp, amid ? 1 : 0, aotp ? 1 : 0, alu ? 1 : 0,
		    (unsigned long long)arinfo);
		bool all_ok = aok;
		if (rw_anisette_is_loopback_url(url)) {
			int shttp = 0, khttp = 0;
			bool smid = false, sotp = false, has_kb = false;
			uint64_t kb_bytes = 0ULL;
			bool sok = probe_store_amd_http(url, &shttp, &smid, &sotp);
			printf("ANISETTE_STORE_TEST_%s http=%d amd_m=%d amd=%d\n",
			    sok ? "PASS" : "FAIL", shttp, smid ? 1 : 0, sotp ? 1 : 0);
			bool kok = probe_kbsync_http(url, &khttp, &has_kb, &kb_bytes);
			printf("ANISETTE_KBSYNC_TEST_%s http=%d bytes=%llu\n",
			    kok ? "PASS" : "FAIL", khttp, (unsigned long long)kb_bytes);
			all_ok = all_ok && sok && kok;
		}
		return all_ok ? 0 : 1;
	}
	if (strcmp(cmd, "mode") == 0 && argc >= 3) {
		const char *m = argv[2];
		int mrc = rw_bio_write_mode_file(m);
		if (mrc == -2) {
			printf("Invalid mode (use off|face|ufp|face+ufp)\n");
			return 2;
		}
		if (mrc != 0) {
			return 3;
		}
		printf("BIO_MODE_SET=%s\n", m);
		return 0;
	}
	if (strcmp(cmd, "lockscreen") == 0) {
		if (argc < 3 || strcmp(argv[2], "status") == 0) {
			printf("BIO_LOCKSCREEN=%s\n", read_lockscreen_opt() ? "on" : "off");
			return 0;
		}
		if (strcmp(argv[2], "on") == 0 || strcmp(argv[2], "1") == 0) {
			if (write_lockscreen_opt(true) != 0) return 3;
			printf("BIO_LOCKSCREEN_SET=on (AFU-only; BFU still requires native passcode)\n");
			return 0;
		}
		if (strcmp(argv[2], "off") == 0 || strcmp(argv[2], "0") == 0) {
			if (write_lockscreen_opt(false) != 0) return 3;
			printf("BIO_LOCKSCREEN_SET=off\n");
			return 0;
		}
		printf("Invalid lockscreen arg (use on|off|status)\n");
		return 2;
	}
	if (strcmp(cmd, "test-ufp") == 0) {
		int timeout = argc >= 3 ? atoi(argv[2]) : 5;
		if (timeout < 1) timeout = 1;
		int fd = open(RW_FP_DEV_PATH_LOCAL, O_RDONLY | O_NONBLOCK);
		if (fd < 0) return 2;
		struct rw_fp_evt_local ev;
		for (int d = 0; d < 128; d++) {
			if (read(fd, &ev, sizeof(ev)) != (ssize_t)sizeof(ev)) break;
		}
		int got_hold = 0, got_any = 0;
		for (int t = 0; t < timeout * 25 && !got_hold; t++) {
			for (int b = 0; b < 16; b++) {
				ssize_t n = read(fd, &ev, sizeof(ev));
				if (n != (ssize_t)sizeof(ev)) break;
				got_any = 1;
				printf("UFP_EVENT bytes=%zd magic=0x%08x type=%u pos=(%u,%u) dwell=%ums seq=%u\n",
				    n, ev.magic, ev.type, ev.x_px, ev.y_px, ev.dwell_ms, ev.seq);
				if (ev.magic == 0x52574650u && ev.type == 2u) {
					got_hold = 1;
					break;
				}
			}
			if (got_hold) break;
			usleep(40000);
		}
		if (!got_any) {
			printf("UFP_TIMEOUT (%ds)\n", timeout);
		}
		close(fd);
		return got_hold ? 0 : 1;
	}
	if (strcmp(cmd, "store-compat") == 0) {
		const char *flag_dir = "/private/var/hakios_sapd";
		const char *flag_path = "/private/var/hakios_sapd/store_compat_all.txt";
		const char *tmp_path = "/private/var/hakios_sapd/store_compat_all.txt.tmp";
		const char *sub = (argc >= 3) ? argv[2] : "status";
		if (strcmp(sub, "on") == 0) {
			if (mkdir(flag_dir, 0755) != 0 && errno != EEXIST) {
				perror("mkdir /private/var/hakios_sapd");
				return 1;
			}
			int fd = open(tmp_path, O_WRONLY | O_CREAT | O_TRUNC, 0644);
			if (fd < 0) {
				perror("open store_compat_all.txt.tmp");
				return 1;
			}
			if (write(fd, "1\n", 2) != 2) {
				perror("write store_compat_all.txt.tmp");
				close(fd);
				unlink(tmp_path);
				return 1;
			}
			fchmod(fd, 0644);
			close(fd);
			if (rename(tmp_path, flag_path) != 0) {
				perror("rename store_compat_all.txt");
				unlink(tmp_path);
				return 1;
			}
			printf("store-compat: on (ChipID=0x8150, high-tier capabilities)\n");
			return 0;
		}
		if (strcmp(sub, "off") == 0) {
			if (unlink(flag_path) != 0 && errno != ENOENT) {
				perror("unlink store_compat_all.txt");
				return 1;
			}
			printf("store-compat: off (using stock device-tree capabilities)\n");
			return 0;
		}
		if (strcmp(sub, "status") == 0) {
			int fd = open(flag_path, O_RDONLY);
			int on = 0;
			if (fd >= 0) {
				char buf[16];
				ssize_t n = read(fd, buf, sizeof(buf) - 1);
				close(fd);
				if (n > 0) {
					buf[n] = '\0';
					for (ssize_t i = 0; i < n; i++) {
						if (buf[i] == '1') {
							on = 1;
							break;
						}
					}
				}
			}
			printf("store-compat: %s\n", on ? "on" : "off");
			return 0;
		}
		printf("Usage: redwood_bio_ctl store-compat <on|off|status>\n");
		return 2;
	}
	if (strcmp(cmd, "apns-token") == 0) {
		return cmd_apns_token(argc, argv);
	}
	printf("Usage: redwood_bio_ctl <status|doctor|self-check-ro|anisette|test-anisette|apns-token|probe-front|enroll-face|verify-face|unlock-face|unlock-ufp|probe-qtee|probe-qtee-diag|probe-qtee-services|fp-f2-status|clear-face|test-ufp|mode|lockscreen|store-compat>\n");
	return 2;
}
