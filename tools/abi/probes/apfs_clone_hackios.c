/*
 * apfs_clone_hackios.c: HackiOS host probe running the real kernel S35 apfs_w_clone()
 * implementation against a fresh mkapfs.py image and emitting the exact same
 * @ key: value observations as apfs_clone_mac.c.
 */
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "apfs_tool.h"
#include "abi_record.h"

#define FILE_BYTES 16384

static void
fill_pattern(uint8_t *buf, size_t n, uint8_t seed)
{
	for (size_t i = 0; i < n; i++) {
		buf[i] = (uint8_t)((i * 29u + seed) & 0xffu);
	}
}

static int
read_inode_all(struct apfs_vol *vol, uint64_t id, uint8_t *buf, size_t n)
{
	struct apfs_inode ino;
	size_t out = 0;
	int err = apfs_inode_get(vol, id, &ino);

	if (err != 0 || ino.size != n) {
		return err ? err : EIO;
	}
	err = apfs_read_stream(vol, ino.private_id, ino.size, 0, buf, n, &out);
	return (err == 0 && out == n) ? 0 : (err ? err : EIO);
}

int
main(int argc, char **argv)
{
	if (argc != 2) {
		fprintf(stderr, "usage: %s IMAGE\n", argv[0]);
		return 2;
	}

	struct apfs_nx nx;
	struct apfs_vol vol;
	struct apfs_wtx *w = NULL;

	want_write = true;
	if (open_image(argv[1], &nx, &vol) != 0) {
		return 2;
	}
	if (apfs_wtx_attach(&vol, &w) != 0) {
		fprintf(stderr, "apfs_wtx_attach failed\n");
		apfs_nx_close(&nx);
		return 2;
	}

	uint64_t root = APFS_ROOT_DIR_INO_NUM;
	uint8_t orig[FILE_BYTES], buf[FILE_BYTES], big_x[6144], big_r[6144];
	fill_pattern(orig, sizeof(orig), 7);
	fill_pattern(big_x, sizeof(big_x), 41);

	struct apfs_wnew nf = { .mode = APFS_S_IFREG | 0644 };
	uint64_t src_id = 0, dst_id = 0, dup_id = 0;
	apfs_w_create(w, root, "src.bin", 7, &nf, &src_id);
	apfs_w_write(w, src_id, 0, orig, sizeof(orig));
	apfs_w_setxattr(w, src_id, "user.abi.in", "clone-inline", 12, 0);
	apfs_w_setxattr(w, src_id, "user.abi.big", big_x, sizeof(big_x), 0);
	apfs_wtx_commit(w);

	/* 1. Basic file clone */
	struct apfs_wattr top = { 0 };
	int cr = apfs_w_clone(w, src_id, root, "dst.bin", 7, &top, 0, &dst_id);
	apfs_wtx_commit(w);
	struct apfs_inode i_src, i_dst;
	apfs_inode_get(&vol, src_id, &i_src);
	apfs_inode_get(&vol, dst_id, &i_dst);
	int r_ok = (read_inode_all(&vol, dst_id, buf, sizeof(buf)) == 0 && memcmp(buf, orig, sizeof(orig)) == 0);
	abi_record("clone.rc", "%s", abi_err_name(cr));
	abi_record("clone.distinct_ino", "%d", src_id != dst_id ? 1 : 0);
	abi_record("clone.size_equal", "%d", i_src.size == i_dst.size ? 1 : 0);
	abi_record("clone.content_equal", "%d", r_ok);

	/* 2. Clone onto existing destination -> EEXIST */
	int cr_ex = apfs_w_clone(w, src_id, root, "dst.bin", 7, &top, 0, &dup_id);
	abi_record("clone_exists.rc", "%s", abi_err_name(cr_ex));

	/* 3. Xattrs copied & CoW-isolated */
	char xin[32];
	size_t n_in = 0, n_big = 0;
	int e_in = apfs_xattr_read(&vol, dst_id, "user.abi.in", xin, sizeof(xin), &n_in);
	int e_big = apfs_xattr_read(&vol, dst_id, "user.abi.big", big_r, sizeof(big_r), &n_big);
	abi_record("xattr_inline.copied", "%d",
	    (e_in == 0 && n_in == 12 && memcmp(xin, "clone-inline", 12) == 0) ? 1 : 0);
	abi_record("xattr_dstream_6k.copied", "%d",
	    (e_big == 0 && n_big == sizeof(big_x) && memcmp(big_r, big_x, sizeof(big_x)) == 0) ? 1 : 0);

	apfs_w_setxattr(w, dst_id, "user.abi.in", "mutated-copy", 12, 0);
	apfs_wtx_commit(w);
	e_in = apfs_xattr_read(&vol, src_id, "user.abi.in", xin, sizeof(xin), &n_in);
	abi_record("xattr_cow.src_intact", "%d",
	    (e_in == 0 && n_in == 12 && memcmp(xin, "clone-inline", 12) == 0) ? 1 : 0);

	/* 4. CoW isolation on dst mid-file overwrite (block 1 = 4096..8192) */
	uint8_t patch_dst[4096];
	fill_pattern(patch_dst, sizeof(patch_dst), 99);
	apfs_w_write(w, dst_id, 4096, patch_dst, sizeof(patch_dst));
	apfs_wtx_commit(w);
	uint8_t src_now[FILE_BYTES], dst_now[FILE_BYTES], exp_dst[FILE_BYTES];
	memcpy(exp_dst, orig, sizeof(orig));
	memcpy(exp_dst + 4096, patch_dst, sizeof(patch_dst));
	read_inode_all(&vol, src_id, src_now, sizeof(src_now));
	read_inode_all(&vol, dst_id, dst_now, sizeof(dst_now));
	abi_record("cow_dst_overwrite.src_intact", "%d", memcmp(src_now, orig, sizeof(orig)) == 0 ? 1 : 0);
	abi_record("cow_dst_overwrite.dst_updated", "%d", memcmp(dst_now, exp_dst, sizeof(exp_dst)) == 0 ? 1 : 0);

	/* 5. CoW isolation on src overwrite (block 2 = 8192..12288) */
	uint8_t patch_src[4096];
	fill_pattern(patch_src, sizeof(patch_src), 173);
	apfs_w_write(w, src_id, 8192, patch_src, sizeof(patch_src));
	apfs_wtx_commit(w);
	uint8_t exp_src[FILE_BYTES];
	memcpy(exp_src, orig, sizeof(orig));
	memcpy(exp_src + 8192, patch_src, sizeof(patch_src));
	read_inode_all(&vol, src_id, src_now, sizeof(src_now));
	read_inode_all(&vol, dst_id, dst_now, sizeof(dst_now));
	abi_record("cow_src_overwrite.dst_intact", "%d", memcmp(dst_now, exp_dst, sizeof(exp_dst)) == 0 ? 1 : 0);
	abi_record("cow_src_overwrite.src_updated", "%d", memcmp(src_now, exp_src, sizeof(exp_src)) == 0 ? 1 : 0);

	/* 6. Unlink src; dst must survive with exact bytes */
	uint64_t rm_id = 0;
	bool gone = false;
	apfs_w_remove(w, root, "src.bin", 7, false, false, &rm_id, &gone);
	apfs_wtx_commit(w);
	int surv = (read_inode_all(&vol, dst_id, dst_now, sizeof(dst_now)) == 0);
	abi_record("unlink_src.dst_survives", "%d", surv ? 1 : 0);
	abi_record("unlink_src.dst_content_intact", "%d",
	    (surv && memcmp(dst_now, exp_dst, sizeof(exp_dst)) == 0) ? 1 : 0);

	/* 7. Recursive directory clone */
	struct apfs_wnew nd = { .mode = APFS_S_IFDIR | 0755 };
	uint64_t d1_id = 0, d1f_id = 0, d2_id = 0, d2f_id = 0;
	uint8_t dt = 0;
	apfs_w_create(w, root, "tree1", 5, &nd, &d1_id);
	apfs_w_create(w, d1_id, "leaf.bin", 8, &nf, &d1f_id);
	apfs_w_write(w, d1f_id, 0, orig, sizeof(orig));
	apfs_wtx_commit(w);

	int dr = apfs_w_clone(w, d1_id, root, "tree2", 5, &top, 0, &d2_id);
	apfs_wtx_commit(w);
	apfs_lookup(&vol, d2_id, "leaf.bin", 8, &d2f_id, &dt);
	apfs_w_write(w, d2f_id, 0, patch_dst, sizeof(patch_dst));
	apfs_wtx_commit(w);
	read_inode_all(&vol, d1f_id, src_now, sizeof(src_now));
	abi_record("dir_clone.rc", "%s", abi_err_name(dr));
	abi_record("dir_clone.distinct_ino", "%d", (dr == 0 && d1f_id != d2f_id) ? 1 : 0);
	abi_record("dir_clone.cow_isolated", "%d",
	    (dr == 0 && memcmp(src_now, orig, sizeof(orig)) == 0) ? 1 : 0);

	apfs_wtx_detach(w);
	apfs_nx_close(&nx);
	abi_end();
	return 0;
}
