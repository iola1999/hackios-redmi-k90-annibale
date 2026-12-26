/*
 * apfs_write_hackios.c: HackiOS host probe running the real kernel apfs_write.c
 * engine against a fresh mkapfs.py image and emitting the exact same @ key: value
 * observations as apfs_write_mac.c.
 */
#include <errno.h>
#include <inttypes.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "apfs_tool.h"
#include "abi_record.h"

static int
read_inode_bytes(struct apfs_vol *vol, uint64_t id, uint8_t *buf, size_t cap, size_t *out_len)
{
	struct apfs_inode ino;
	int err = apfs_inode_get(vol, id, &ino);

	if (err != 0) {
		return err;
	}
	size_t want = ino.size < cap ? (size_t)ino.size : cap;
	*out_len = 0;
	if (want == 0) {
		return 0;
	}
	return apfs_read_stream(vol, ino.private_id, ino.size, 0, buf, want, out_len);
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
	uint64_t id1 = 0, id3 = 0, id4 = 0, dir_id = 0, sub_id = 0, sym_id = 0;
	struct apfs_inode ino, ino1, ino2;
	uint8_t rbuf[8192];
	size_t rlen = 0;

	/* 1. Create + initial stat + write_gen baseline */
	struct apfs_wnew nf = { .mode = APFS_S_IFREG | 0644 };
	apfs_w_create(w, root, "f1", 2, &nf, &id1);
	apfs_wtx_commit(w);
	apfs_inode_get(&vol, id1, &ino);
	uint32_t gen_create = ino.write_gen;
	abi_record("create.nlink", "%d", ino.nchildren);
	abi_record("create.mode", "0%o", (unsigned)(ino.mode & 07777));
	abi_record("create.size", "%" PRIu64, ino.size);

	/* 2. Write + readback + write_gen after write */
	const char *msg = "hello-apfs!";
	apfs_w_write(w, id1, 0, msg, 11);
	apfs_wtx_commit(w);
	apfs_inode_get(&vol, id1, &ino);
	read_inode_bytes(&vol, id1, rbuf, sizeof(rbuf), &rlen);
	uint32_t gen_write = ino.write_gen;
	abi_record("write.size", "%" PRIu64, ino.size);
	abi_record("write.readback", "%s", (rlen == 11 && memcmp(rbuf, msg, 11) == 0) ? "match" : "mismatch");
	abi_record("gen_count.after_write_vs_create", "%s", gen_write != gen_create ? "changed" : "unchanged");

	/* 3. Hard link + unlink first name */
	apfs_w_link(w, id1, root, "f2", 2);
	apfs_wtx_commit(w);
	uint64_t lk1 = 0, lk2 = 0;
	uint8_t dt = 0;
	apfs_lookup(&vol, root, "f1", 2, &lk1, &dt);
	apfs_lookup(&vol, root, "f2", 2, &lk2, &dt);
	apfs_inode_get(&vol, lk1, &ino1);
	abi_record("link.nlink", "%d", ino1.nchildren);
	abi_record("link.same_ino", "%d", lk1 == lk2 ? 1 : 0);

	uint64_t rm_id = 0;
	bool gone = false;
	apfs_w_remove(w, root, "f1", 2, false, false, &rm_id, &gone);
	apfs_wtx_commit(w);
	apfs_inode_get(&vol, lk2, &ino2);
	read_inode_bytes(&vol, lk2, rbuf, sizeof(rbuf), &rlen);
	abi_record("unlink_first.nlink", "%d", ino2.nchildren);
	abi_record("unlink_first.survivor_readback", "%s",
	    (rlen == 11 && memcmp(rbuf, msg, 11) == 0) ? "match" : "mismatch");

	/* 4. Rename replace, RENAME_EXCL, RENAME_SWAP */
	struct apfs_wnew nf600 = { .mode = APFS_S_IFREG | 0600 };
	apfs_w_create(w, root, "f3", 2, &nf600, &id3);
	apfs_w_write(w, id3, 0, "target-old", 10);
	uint64_t replaced = 0;
	apfs_w_rename(w, root, "f2", 2, root, "f3", 2, 0, false, &replaced, &gone);
	apfs_wtx_commit(w);
	uint64_t now3 = 0;
	apfs_lookup(&vol, root, "f3", 2, &now3, &dt);
	read_inode_bytes(&vol, now3, rbuf, sizeof(rbuf), &rlen);
	abi_record("rename_replace.same_ino", "%d", now3 == lk2 ? 1 : 0);
	abi_record("rename_replace.readback", "%s",
	    (rlen == 11 && memcmp(rbuf, msg, 11) == 0) ? "match" : "mismatch");

	apfs_w_create(w, root, "f4", 2, &nf600, &id4);
	apfs_w_write(w, id4, 0, "swap-peer", 9);
	apfs_wtx_commit(w);
	int r_excl = apfs_w_rename(w, root, "f3", 2, root, "f4", 2, APFS_WREN_EXCL, false, &replaced, &gone);
	abi_record("rename_excl.exists", "%s", abi_err_name(r_excl));
	int r_swap = apfs_w_rename(w, root, "f3", 2, root, "f4", 2, APFS_WREN_SWAP, false, &replaced, &gone);
	apfs_wtx_commit(w);
	uint64_t after3 = 0, after4 = 0;
	apfs_lookup(&vol, root, "f3", 2, &after3, &dt);
	apfs_lookup(&vol, root, "f4", 2, &after4, &dt);
	abi_record("rename_swap.swapped", "%d", (r_swap == 0 && after3 == id4 && after4 == now3) ? 1 : 0);

	/* 5. Truncate extend (zero-filled sparse tail) and shrink + write_gen */
	apfs_inode_get(&vol, after4, &ino);
	uint32_t gen_before_trunc = ino.write_gen;
	apfs_w_truncate(w, after4, 8192);
	apfs_wtx_commit(w);
	apfs_inode_get(&vol, after4, &ino);
	read_inode_bytes(&vol, after4, rbuf, sizeof(rbuf), &rlen);
	int tail_zero = (rlen == 8192);
	for (size_t i = 11; tail_zero && i < 8192; i++) {
		if (rbuf[i] != 0) {
			tail_zero = 0;
		}
	}
	uint32_t gen_after_trunc = ino.write_gen;
	abi_record("truncate_extend.size", "%" PRIu64, ino.size);
	abi_record("truncate_extend.tail_zero", "%d", tail_zero);
	abi_record("gen_count.after_truncate_vs_write", "%s",
	    gen_after_trunc != gen_before_trunc ? "changed" : "unchanged");

	apfs_w_truncate(w, after4, 5);
	apfs_wtx_commit(w);
	apfs_inode_get(&vol, after4, &ino);
	read_inode_bytes(&vol, after4, rbuf, sizeof(rbuf), &rlen);
	abi_record("truncate_shrink.size", "%" PRIu64, ino.size);
	abi_record("truncate_shrink.prefix", "%s",
	    (rlen == 5 && memcmp(rbuf, "hello", 5) == 0) ? "match" : "mismatch");

	/* 6. Inline xattr + out-of-line 6 KiB dstream xattr + missing removexattr */
	const char *inline_val = "small-xattr-v1";
	apfs_w_setxattr(w, after4, "user.abi.small", inline_val, strlen(inline_val), 0);
	uint8_t big_in[6144], big_out[6144];
	for (size_t i = 0; i < sizeof(big_in); i++) {
		big_in[i] = (uint8_t)((i * 37u + 13u) & 0xffu);
	}
	apfs_w_setxattr(w, after4, "user.abi.big6k", big_in, sizeof(big_in), 0);
	apfs_wtx_commit(w);

	char xsmall[64];
	size_t xs = 0, xb = 0;
	int err_xs = apfs_xattr_read(&vol, after4, "user.abi.small", xsmall, sizeof(xsmall), &xs);
	abi_record("xattr_inline.roundtrip", "%s",
	    (err_xs == 0 && xs == strlen(inline_val) && memcmp(xsmall, inline_val, xs) == 0) ? "match" : "mismatch");
	int err_xb = apfs_xattr_read(&vol, after4, "user.abi.big6k", big_out, sizeof(big_out), &xb);
	abi_record("xattr_dstream_6k.roundtrip", "%s",
	    (err_xb == 0 && xb == sizeof(big_in) && memcmp(big_in, big_out, sizeof(big_in)) == 0) ? "match" : "mismatch");

	int rm_missing = apfs_w_rmxattr(w, after4, "user.abi.absent");
	abi_record("xattr_rm_missing", "%s", abi_err_name(rm_missing));

	/* 7. Directory non-empty rmdir -> ENOTEMPTY, empty -> ok, symlink readlink */
	struct apfs_wnew nd = { .mode = APFS_S_IFDIR | 0755 };
	apfs_w_create(w, root, "d1", 2, &nd, &dir_id);
	apfs_w_create(w, dir_id, "child", 5, &nf, &sub_id);
	apfs_wtx_commit(w);
	int r_ne = apfs_w_remove(w, root, "d1", 2, true, false, &rm_id, &gone);
	abi_record("rmdir_nonempty", "%s", abi_err_name(r_ne));
	apfs_w_remove(w, dir_id, "child", 5, false, false, &rm_id, &gone);
	int r_em = apfs_w_remove(w, root, "d1", 2, true, false, &rm_id, &gone);
	abi_record("rmdir_empty", "%s", abi_err_name(r_em));

	struct apfs_wnew nsym = {
		.mode = APFS_S_IFLNK | 0755,
		.target = "target/path/rel",
		.target_len = 15,
	};
	apfs_w_create(w, root, "sym", 3, &nsym, &sym_id);
	apfs_wtx_commit(w);
	char sbuf[64];
	size_t slen = 0;
	int s_err = apfs_readlink(&vol, sym_id, sbuf, sizeof(sbuf) - 1, &slen);
	if (s_err == 0) {
		sbuf[slen] = '\0';
	}
	abi_record("symlink.readlink", "%s",
	    (s_err == 0 && slen == 15 && strcmp(sbuf, "target/path/rel") == 0) ? "match" : "mismatch");

	apfs_wtx_detach(w);
	apfs_nx_close(&nx);
	abi_end();
	return 0;
}
