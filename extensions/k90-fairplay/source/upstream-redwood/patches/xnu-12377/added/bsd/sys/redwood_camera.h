/*
 * /dev/redwood-camera: NX789J (SM8750) & legacy Redwood live camera streaming contract.
 *
 *   open()   acquires exclusive session (lightweight on SM8750: ZERO hardware power-up until
 *            streaming starts, keeping active=0 / dma_held=0 during cameracaptured boot probe).
 *            The last close() unconditionally executes full STOP & hardware power-down.
 *   ioctl()  - CAMIOC_G_INFO   : query sensor capabilities & built-in native geometry (no power-up)
 *            - CAMIOC_CAPTURE  : lazily power up & acquire next RAW10 frame into ping-pong slot
 *            - CAMIOC_STOP     : immediately stop stream & power down hardware while fd stays open
 *   read()   - buffer == sizeof(struct redwood_camera_frame): returns header geometry only (no power-up)
 *            - buffer >= sizeof(struct redwood_camera_frame) + stride * height:
 *                if a frame from CAMIOC_CAPTURE is ready, copies it; otherwise captures one frame
 *                directly and copies header + RAW10 payload (both ioctl+read and direct read work).
 *   write()  commands: struct redwood_camera_command (REDWOOD_CAMERA_EXPOSURE applies live via
 *            OV50E40 CCI group-hold 0x3208 in VBI; REDWOOD_CAMERA_SENSOR selects active sensor).
 */
#ifndef _SYS_REDWOOD_CAMERA_H_
#define _SYS_REDWOOD_CAMERA_H_

#include <stdint.h>
#include <sys/ioccom.h>

#define REDWOOD_CAMERA_DEVICE           "/dev/redwood-camera"
#define REDWOOD_CAMERA_MAGIC            "RWFRAME1"

struct redwood_camera_frame {
	char            magic[8];       /* REDWOOD_CAMERA_MAGIC ("RWFRAME1") */
	uint32_t        header_bytes;   /* sizeof(struct redwood_camera_frame) == 120 */
	uint32_t        width, height;  /* pixels (1280 x 720 for NX789J OV50E40 mode 8) */
	uint32_t        stride;         /* bytes from one line to the next (1600) */
	uint32_t        format;         /* 1: MIPI RAW10, four pixels in five bytes */
	uint32_t        bayer;          /* 2x2 cell order: 0 RGGB, 1 GRBG, 2 GBRG, 3 BGGR (OV50E40 = 3) */
	uint32_t        black;          /* black level in 10-bit steps (OV50E40 = 64) */
	uint64_t        sequence;       /* frame number since the stream started, from 1 */
	uint64_t        time;           /* when the frame was done, in mach_absolute_time() units */
	uint32_t        exposure_lines; /* exposure it was taken with, in lines ... */
	uint32_t        line_ns;        /* ... of this many nanoseconds (OV50E40 mode 8 = 2744) */
	uint32_t        gain;           /* sensor's analog gain register (0x0100 = 1.0x) */
	uint32_t        gain_unity;     /* register value for 1x (256) */
	uint32_t        gain_max;       /* maximum analog gain register (0x3fc0 = 16320) */
	uint32_t        frame_lines;    /* frame length in lines (fps = 1e9 / (frame_lines * line_ns)) */
	uint32_t        frame_lines_min;/* shortest allowed frame length (12128 @ ~30.05 fps) */
	uint32_t        frame_lines_max;/* longest allowed frame length (65534) */
	uint32_t        margin;         /* exposure_lines <= frame_lines - margin (16) */
	uint32_t        sensor;         /* 0 macro, 1 rear wide (OV50E40), 2 front, 3 ultra-wide */
	uint32_t        focus;          /* lens position 0..1023, or REDWOOD_CAMERA_NO_FOCUS */
	uint32_t        reserved[5];
};

#define REDWOOD_CAMERA_NO_FOCUS         0xffffffffu

enum {
	REDWOOD_CAMERA_EXPOSURE = 1,    /* a: lines, b: gain, c: frame_lines (0: shortest holding exposure) */
	REDWOOD_CAMERA_KEEP = 2,        /* host debug snapshot: a w, b h, c stride, d fmt; bytes follow */
	REDWOOD_CAMERA_SENSOR = 3,      /* a: sensor id (1 = rear wide OV50E40), b: mode (~0 = default) */
	REDWOOD_CAMERA_FOCUS = 4,       /* a: lens position 0..1023 (ENOTSUP when NO_FOCUS) */
	REDWOOD_CAMERA_PROFILE = 5,     /* optional profile upload (unused when BUILTIN_WIDE is set) */
	REDWOOD_CAMERA_OIS_MODE = 6,    /* a: DW9784 OIS mode (REDWOOD_CAM_OIS_*) */
};

/* DW9784 OIS operating mode selectors for REDWOOD_CAMERA_OIS_MODE (verified from stock OISDriver) */
#define REDWOOD_CAM_OIS_STILL   0u      /* 0x7013=0x8000, 0x7014=0x8000 (photo OIS) */
#define REDWOOD_CAM_OIS_MOVIE   1u      /* 0x7013=0x8001, 0x7014=0x8000 (video panning OIS) */
#define REDWOOD_CAM_OIS_CENTER  2u      /* 0x7012=0x0001, 0x7011=0x0001 (center servo hold) */
#define REDWOOD_CAM_OIS_ON      3u      /* 0x7012=0x0001, 0x7011=0x0000 (active OIS enable) */

struct redwood_camera_command {
	uint32_t        command;
	uint32_t        bytes;          /* payload bytes following this structure */
	uint32_t        a, b, c, d;
};

#define REDWOOD_CAM_INFO_FLAG_TPG_FALLBACK      (1u << 0)
#define REDWOOD_CAM_INFO_FLAG_SMMU_BYPASS       (1u << 1)
#define REDWOOD_CAM_INFO_FLAG_WIDE_DETECTED     (1u << 2)
#define REDWOOD_CAM_INFO_FLAG_FRONT_DETECTED    (1u << 3)
#define REDWOOD_CAM_INFO_FLAG_HW_DMA_VERIFIED   (1u << 4)
#define REDWOOD_CAM_INFO_FLAG_NATIVE_PROFILE    (1u << 5)
#define REDWOOD_CAM_INFO_FLAG_FRONT_MODE4       (1u << 6)
#define REDWOOD_CAM_INFO_FLAG_BACK_MODE24       (1u << 7)
#define REDWOOD_CAM_INFO_FLAG_BUILTIN_WIDE      (1u << 8) /* Built-in OV50E40 mode 7 (1920x1080); no .tab upload */
#define REDWOOD_CAM_INFO_FLAG_ULTRA_DETECTED    (1u << 9) /* Built-in OV50D40 Rear Ultra-Wide (3840x2160) */
#define REDWOOD_CAM_INFO_FLAG_AF_VCM            (1u << 10) /* DW9784 VCM autofocus active on Rear Wide */
#define REDWOOD_CAM_INFO_FLAG_PDAF_2PD          (1u << 11) /* Hardware CSID RDI1 + VFE WM1 2PD stream active */
#define REDWOOD_CAM_INFO_FLAG_MACRO_DETECTED    (1u << 12) /* Built-in OV02F10 Rear Macro (1600x1200@30fps) */
#define REDWOOD_CAM_INFO_FLAG_LONG_EXP          (1u << 13) /* Built-in Night LongExp modes (OV50E40 m3 / OV50D40 m2) */
#define REDWOOD_CAM_INFO_FLAG_ISZ_2X            (1u << 14) /* Active 2x In-Sensor Zoom optical crop mode */

struct redwood_camera_info {
	uint32_t        flags;          /* REDWOOD_CAM_INFO_FLAG_* */
	uint16_t        wide_chip_id;   /* Rear Wide OV50E40 chip ID (0x5045) */
	uint16_t        front_chip_id;  /* Front sensor chip ID or 0 */
	uint8_t         wide_slave;     /* 7-bit I2C slave on CCI0-M1 (0x36) */
	uint8_t         front_slave;    /* 0 if unused */
	uint8_t         active_sensor;  /* 1 = Rear Wide OV50E40 */
	uint8_t         smmu_slot;      /* apps_smmu SMR slot for SID 0x1c00 (0xff if idle) */
	uint32_t        csid_hw_ver;    /* CSID-Lite 0 HW_VERSION (0x30000004) */
	uint32_t        ife_hw_ver;     /* VFE-Lite 0 HW_VERSION (0x20050000) */
	uint32_t        width;          /* Built-in native width (1280) */
	uint32_t        height;         /* Built-in native height (720) */
	uint32_t        stride;         /* Built-in native stride (1600) */
	uint32_t        bayer;          /* Built-in native Bayer order (3 = BGGR) */
	uint32_t        fps_milli;      /* Nominal frame rate * 1000 (30050) */
	uint32_t        black;          /* Black level in 10-bit steps (64) */
};

#define CAMIOC_G_INFO                   _IOR('C', 1, struct redwood_camera_info)

enum {
	REDWOOD_CAM_CAPTURE_NO_PROFILE = 0,
	REDWOOD_CAM_CAPTURE_READY,
	REDWOOD_CAM_CAPTURE_RUNNING,
	REDWOOD_CAM_CAPTURE_STOPPED,
	REDWOOD_CAM_CAPTURE_FAILED,
	REDWOOD_CAM_CAPTURE_HELD,
	REDWOOD_CAM_CAPTURE_STREAMING,  /* frame is ready in ready_slot; next slot queued */
};

#define REDWOOD_CAM_CAPTURE_BUF_DONE    (1u << 0)
#define REDWOOD_CAM_CAPTURE_ADDR_MATCH  (1u << 1)
#define REDWOOD_CAM_CAPTURE_FIFO_EMPTY  (1u << 2)
#define REDWOOD_CAM_CAPTURE_HALTED      (1u << 3)
#define REDWOOD_CAM_CAPTURE_DMA_STOPPED (1u << 4)
#define REDWOOD_CAM_CAPTURE_SMMU_SYNC   (1u << 5)
#define REDWOOD_CAM_CAPTURE_COMPLETE    (REDWOOD_CAM_CAPTURE_BUF_DONE | REDWOOD_CAM_CAPTURE_ADDR_MATCH | \
    REDWOOD_CAM_CAPTURE_FIFO_EMPTY | REDWOOD_CAM_CAPTURE_HALTED | REDWOOD_CAM_CAPTURE_DMA_STOPPED | \
    REDWOOD_CAM_CAPTURE_SMMU_SYNC)

#define REDWOOD_CAM_CAPTURE_HAS_FRAME(c) ((c)->error == 0 && \
    (((c)->state == REDWOOD_CAM_CAPTURE_STOPPED && \
    ((c)->flags & REDWOOD_CAM_CAPTURE_COMPLETE) == REDWOOD_CAM_CAPTURE_COMPLETE) || \
    ((c)->state == REDWOOD_CAM_CAPTURE_STREAMING && \
    ((c)->flags & (REDWOOD_CAM_CAPTURE_BUF_DONE | REDWOOD_CAM_CAPTURE_ADDR_MATCH)) == \
    (REDWOOD_CAM_CAPTURE_BUF_DONE | REDWOOD_CAM_CAPTURE_ADDR_MATCH))))

struct redwood_camera_capture {
	uint32_t        state, error, flags;
	uint32_t        buf_done, top_irq, rx_irq, path_irq;
	uint32_t        consumed_addr, fifo_count, reset_status, wm_cfg;
	uint32_t        width, height, stride, bytes;
	uint64_t        dma_address, sequence, time;
};

#define CAMIOC_CAPTURE                  _IOR('C', 2, struct redwood_camera_capture)
#define CAMIOC_STOP                     _IO('C', 3)

#define REDWOOD_CAM_EEP_MODULE          (1u << 0)
#define REDWOOD_CAM_EEP_AWB             (1u << 1)
#define REDWOOD_CAM_EEP_AF              (1u << 2)
#define REDWOOD_CAM_EEP_PDAF_GM         (1u << 3)
#define REDWOOD_CAM_EEP_PDAF_DCC        (1u << 4)
#define REDWOOD_CAM_EEP_OIS             (1u << 5)

#define REDWOOD_CAM_PD_GM_W             17u
#define REDWOOD_CAM_PD_GM_H             13u
#define REDWOOD_CAM_PD_GM_N             (REDWOOD_CAM_PD_GM_W * REDWOOD_CAM_PD_GM_H)
#define REDWOOD_CAM_PD_DCC_W            8u
#define REDWOOD_CAM_PD_DCC_H            6u
#define REDWOOD_CAM_PD_DCC_N            (REDWOOD_CAM_PD_DCC_W * REDWOOD_CAM_PD_DCC_H)

struct redwood_camera_eeprom {
	uint32_t        probed;         /* 1 once OV50E40 EEPROM (0x50) has been read */
	uint32_t        valid_mask;     /* REDWOOD_CAM_EEP_* flag/range validity */
	uint32_t        csum_mask;      /* REDWOOD_CAM_EEP_* checksum pass bits */
	uint16_t        af_inf;         /* Factory infinity DAC (0x001A/0x001C) */
	uint16_t        af_macro;       /* Factory macro DAC (0x001A/0x001C) */
	uint16_t        af_mid;         /* Factory mid/hyperfocal DAC (or 0) */
	uint16_t        af_raw[4];      /* Raw 16-bit LE words from 0x001A..0x0021 */
	uint16_t        awb_rg;         /* Unit R/G (0x000C) */
	uint16_t        awb_bg;         /* Unit B/G (0x000E) */
	uint16_t        awb_gbgr;       /* Unit Gb/Gr (0x0010) */
	uint16_t        awb_gold_rg;    /* Golden R/G (0x0012) */
	uint16_t        awb_gold_bg;    /* Golden B/G (0x0014) */
	uint16_t        awb_gold_gbgr;  /* Golden Gb/Gr (0x0016) */
	uint16_t        pd_version;     /* 0x070F */
	uint16_t        pd_gm_w;        /* 0x0711 (expected 17) */
	uint16_t        pd_gm_h;        /* 0x0713 (expected 13) */
	uint16_t        pd_dcc_q;       /* 0x0A89 (Q-format / knotX) */
	uint16_t        pd_dcc_w;       /* 0x0A8B (expected 8) */
	uint16_t        pd_dcc_h;       /* 0x0A8D (expected 6) */
	uint16_t        pd_gm_left[REDWOOD_CAM_PD_GM_N];   /* 0x0715..0x08CE (17x13) */
	uint16_t        pd_gm_right[REDWOOD_CAM_PD_GM_N];  /* 0x08CF..0x0A88 (17x13) */
	int16_t         pd_dcc[REDWOOD_CAM_PD_DCC_N];      /* 0x0A8F..0x0AEE (8x6) */
	uint8_t         raw_head[40];   /* Verbatim 0x0000..0x0027 */
	uint8_t         raw_pd_hdr[16]; /* Verbatim 0x070E..0x071D */
	uint8_t         raw_dcc_hdr[16];/* Verbatim 0x0A88..0x0A97 */
	uint16_t        pad0;
	uint32_t        reserved[4];
};

#define CAMIOC_G_EEPROM                 _IOR('C', 4, struct redwood_camera_eeprom)

#define REDWOOD_CAM_PD_FLAG_VALID       (1u << 0)
#define REDWOOD_CAM_PD_FLAG_ADDR_MATCH  (1u << 1)
#define REDWOOD_CAM_PD_FLAG_SYNCED      (1u << 2) /* RDI1 frame matches latest RDI0 frame */

struct redwood_camera_pd_frame {
	uint64_t        user_buf;       /* in: user buffer pointer (0 = metadata-only query) */
	uint32_t        buf_bytes;      /* in: user buffer capacity in bytes */
	uint32_t        copied_bytes;   /* out: bytes copied to user_buf */
	uint32_t        width;          /* out: 2PD width in pixels (4096) */
	uint32_t        height;         /* out: 2PD height in rows (768) */
	uint32_t        stride;         /* out: bytes per row (5120) */
	uint32_t        format;         /* out: 1 (MIPI RAW10 2PD) */
	uint64_t        sequence;       /* out: RDI1 completed frame counter */
	uint64_t        time;           /* out: mach_absolute_time() on RDI1 BUF_DONE */
	uint32_t        focus;          /* out: VCM DAC active during this 2PD frame */
	uint32_t        flags;          /* out: REDWOOD_CAM_PD_FLAG_* */
	uint64_t        rdi0_sequence;  /* out: paired RDI0 frame sequence */
};

#define CAMIOC_G_PD_FRAME               _IOWR('C', 5, struct redwood_camera_pd_frame)

#define REDWOOD_CAM_EEP_LSC_W           17u
#define REDWOOD_CAM_EEP_LSC_H           13u
#define REDWOOD_CAM_EEP_LSC_N           (REDWOOD_CAM_EEP_LSC_W * REDWOOD_CAM_EEP_LSC_H) /* 221 */
#define REDWOOD_CAM_EEP_LSC_RAW_BYTES   (REDWOOD_CAM_EEP_LSC_N * 4u * 2u)               /* 1768 B: 0x0025..0x070C */

struct redwood_camera_eeprom_lsc {
	uint32_t        sensor_id;      /* in/out: 0 or 1 = OV50E40 Rear Wide */
	uint32_t        probed;         /* out: 1 once OV50E40 EEPROM (0x50) has been probed */
	uint32_t        valid;          /* out: 1 if flag(0x0024)==0x01 and payload not all-0x00/all-0xFF */
	uint32_t        csum_ok;        /* out: 1 if nx_eep_csum_match(raw, 1768, csum_stored) passes */
	uint8_t         flag;           /* out: verbatim 0x0024 byte */
	uint8_t         csum_stored;    /* out: verbatim 0x070D byte */
	uint8_t         csum_calc;      /* out: sum(0x0025..0x070C) & 0xFF */
	uint8_t         pad0;           /* 0 */
	uint32_t        reserved;       /* 0 (header = 24 B) */
	uint8_t         raw[REDWOOD_CAM_EEP_LSC_RAW_BYTES]; /* out: verbatim 0x0025..0x070C (1768 B) */
};

#define CAMIOC_G_EEPROM_LSC             _IOWR('C', 6, struct redwood_camera_eeprom_lsc)

#if !defined(__cplusplus) && defined(__STDC_VERSION__) && __STDC_VERSION__ >= 201112L
_Static_assert(sizeof(struct redwood_camera_frame) == 120u, "redwood_camera_frame ABI must be 120 bytes");
_Static_assert(sizeof(struct redwood_camera_command) == 24u, "redwood_camera_command ABI must be 24 bytes");
_Static_assert(sizeof(struct redwood_camera_info) == 44u, "redwood_camera_info ABI must be 44 bytes");
_Static_assert(sizeof(struct redwood_camera_capture) == 88u, "redwood_camera_capture ABI must be 88 bytes");
_Static_assert(sizeof(struct redwood_camera_eeprom) == 1120u, "redwood_camera_eeprom ABI must be 1120 bytes");
_Static_assert(sizeof(struct redwood_camera_pd_frame) == 64u, "redwood_camera_pd_frame ABI must be 64 bytes");
_Static_assert(sizeof(struct redwood_camera_eeprom_lsc) == 1792u, "redwood_camera_eeprom_lsc ABI must be 1792 bytes");
#endif

#endif /* _SYS_REDWOOD_CAMERA_H_ */
