/*
 * el0_timer_mac.c: record-only EL0 ARM64 generic-timer ABI probe (GH #8 / S19).
 *
 * Uses newline-separated inline assembly ("isb\nmrs ...") because ';' starts an
 * assembly comment on Darwin arm64 Mach-O. Pre-seeds the output register with a
 * sentinel via "+r" so an omitted or skipped MRS cannot masquerade as a tick.
 */
#include <mach/mach_time.h>
#include <stdint.h>
#include <stdio.h>
#include <unistd.h>

#include "abi_record.h"

#define SENTINEL_VCT 0xdeadbeefcafebabeULL
#define SENTINEL_FRQ 0xfeedface01234567ULL

static inline uint64_t
read_cntfrq_el0(void)
{
	uint64_t v = SENTINEL_FRQ;
#if defined(__aarch64__)
	__asm__ volatile("mrs %0, cntfrq_el0" : "+r"(v));
#endif
	return v;
}

static inline uint64_t
read_cntvct_el0(void)
{
	uint64_t v = SENTINEL_VCT;
#if defined(__aarch64__)
	__asm__ volatile("isb\nmrs %0, cntvct_el0" : "+r"(v));
#endif
	return v;
}

static void
probe_cntfrq_child(void)
{
	volatile uint64_t x = read_cntfrq_el0();
	(void)x;
}

static void
probe_cntvct_child(void)
{
	volatile uint64_t x = read_cntvct_el0();
	(void)x;
}

int
main(void)
{
	int frq_sig = abi_capture_signal(probe_cntfrq_child);
	int vct_sig = abi_capture_signal(probe_cntvct_child);
	abi_record("timer.cntfrq_sig", "%d", frq_sig);
	abi_record("timer.cntvct_sig", "%d", vct_sig);

	uint64_t frq = (frq_sig == 0) ? read_cntfrq_el0() : 0;
	int frq_nonzero = (frq != 0 && frq != SENTINEL_FRQ) ? 1 : 0;
	int frq_in_range = (frq >= 1000000ULL && frq <= 1000000000ULL) ? 1 : 0;
	abi_record("timer.cntfrq_nonzero", "%d", frq_nonzero);
	abi_record("timer.cntfrq_in_range", "%d", frq_in_range);

	int monotonic = 0;
	int not_uninit = 0;
	int advanced = 0;
	int vs_mach_ok = 0;
	mach_timebase_info_data_t tb = { 0, 0 };
	int tb_ok = (mach_timebase_info(&tb) == KERN_SUCCESS && tb.numer > 0 && tb.denom > 0) ? 1 : 0;
	abi_record("timer.mach_timebase_ok", "%d", tb_ok);

	uint64_t dv = 0, dm = 0, ns_vct = 0, ns_mach = 0;
	if (vct_sig == 0) {
		monotonic = 1;
		not_uninit = 1;
		uint64_t prev = read_cntvct_el0();
		if (prev == SENTINEL_VCT) {
			not_uninit = 0;
		}
		for (int i = 0; i < 32; i++) {
			uint64_t cur = read_cntvct_el0();
			if (cur == SENTINEL_VCT) {
				not_uninit = 0;
			}
			if (cur < prev) {
				monotonic = 0;
			}
			prev = cur;
		}

		uint64_t v0 = read_cntvct_el0();
		usleep(1000);
		uint64_t v1 = read_cntvct_el0();
		if (v0 != SENTINEL_VCT && v1 != SENTINEL_VCT && v1 > v0) {
			advanced = 1;
		}

		uint64_t m1 = mach_absolute_time();
		uint64_t va = read_cntvct_el0();
		usleep(2000);
		uint64_t vb = read_cntvct_el0();
		uint64_t m2 = mach_absolute_time();
		if (va != SENTINEL_VCT && vb != SENTINEL_VCT && vb > va && m2 > m1 && frq_in_range && tb_ok) {
			dv = vb - va;
			dm = m2 - m1;
			ns_vct = (uint64_t)((__uint128_t)dv * 1000000000ULL / frq);
			ns_mach = (uint64_t)((__uint128_t)dm * tb.numer / tb.denom);
			/* Elapsed wall time from CNTVCT/CNTFRQ and mach_absolute_time should agree within 2x. */
			if (ns_vct > 0 && ns_mach > 0 && ns_vct * 2 >= ns_mach && ns_mach * 2 >= ns_vct) {
				vs_mach_ok = 1;
			}
		}
	}

	abi_record("timer.cntvct_not_uninit", "%d", not_uninit);
	abi_record("timer.cntvct_monotonic", "%d", monotonic);
	abi_record("timer.cntvct_advanced", "%d", advanced);
	abi_record("timer.cntvct_vs_mach_advanced", "%d", vs_mach_ok);
	fprintf(stderr, "# el0_timer raw: cntfrq=%llu dv=%llu dm=%llu ns_vct=%llu ns_mach=%llu tb=%u/%u\n",
	    (unsigned long long)frq, (unsigned long long)dv, (unsigned long long)dm,
	    (unsigned long long)ns_vct, (unsigned long long)ns_mach, tb.numer, tb.denom);
	abi_end();
	return 0;
}
