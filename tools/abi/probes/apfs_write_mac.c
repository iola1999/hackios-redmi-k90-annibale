/*
 * apfs_write_mac.c: Mac native APFS baseline probe for core write-path semantics.
 * Also cross-compiles cleanly for arm64e iOS to run on K90 /private/var/tmp.
 */
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/attr.h>
#include <sys/stat.h>
#include <sys/xattr.h>
#include <unistd.h>

#include "abi_record.h"

struct gen_buf {
	uint32_t len;
	uint32_t gen;
};

static uint32_t
get_gen_count(const char *path)
{
	struct attrlist al;
	struct gen_buf gb;

	memset(&al, 0, sizeof(al));
	al.bitmapcount = ATTR_BIT_MAP_COUNT;
	al.commonattr = ATTR_CMN_GEN_COUNT;
	memset(&gb, 0, sizeof(gb));
	if (getattrlist(path, &al, &gb, sizeof(gb), FSOPT_ATTR_CMN_EXTENDED) != 0) {
		return 0;
	}
	return gb.gen;
}

static int
write_all_fd(int fd, const void *buf, size_t len)
{
	const uint8_t *p = (const uint8_t *)buf;
	size_t off = 0;

	while (off < len) {
		ssize_t n = write(fd, p + off, len - off);
		if (n <= 0) {
			return -1;
		}
		off += (size_t)n;
	}
	return 0;
}

static int
read_exact_file(const char *path, uint8_t *buf, size_t cap, size_t *out_len)
{
	int fd = open(path, O_RDONLY);

	if (fd < 0) {
		return -1;
	}
	size_t off = 0;
	while (off < cap) {
		ssize_t n = read(fd, buf + off, cap - off);
		if (n == 0) {
			break;
		}
		if (n < 0) {
			close(fd);
			return -1;
		}
		off += (size_t)n;
	}
	close(fd);
	*out_len = off;
	return 0;
}

int
main(int argc, char **argv)
{
	const char *base = argc > 1 ? argv[1] : "/tmp";
	char root[512];

	snprintf(root, sizeof(root), "%s/abi-apfs-write-XXXXXX", base);
	if (mkdtemp(root) == NULL) {
		perror("mkdtemp");
		return 2;
	}

	char p1[600], p2[600], p3[600], p4[600], dir[600], sub[600], sl[600];
	snprintf(p1, sizeof(p1), "%s/f1", root);
	snprintf(p2, sizeof(p2), "%s/f2", root);
	snprintf(p3, sizeof(p3), "%s/f3", root);
	snprintf(p4, sizeof(p4), "%s/f4", root);
	snprintf(dir, sizeof(dir), "%s/d1", root);
	snprintf(sub, sizeof(sub), "%s/d1/child", root);
	snprintf(sl, sizeof(sl), "%s/sym", root);

	/* 1. Create + initial stat + write_gen baseline */
	umask(0);
	int fd = open(p1, O_CREAT | O_EXCL | O_RDWR, 0644);
	struct stat st;
	fstat(fd, &st);
	uint32_t gen_create = get_gen_count(p1);
	abi_record("create.nlink", "%u", (unsigned)st.st_nlink);
	abi_record("create.mode", "0%o", (unsigned)(st.st_mode & 07777));
	abi_record("create.size", "%lld", (long long)st.st_size);

	/* 2. Write + readback + write_gen after write */
	const char *msg = "hello-apfs!";
	write_all_fd(fd, msg, 11);
	close(fd);
	stat(p1, &st);
	uint8_t rbuf[8192];
	size_t rlen = 0;
	read_exact_file(p1, rbuf, sizeof(rbuf), &rlen);
	uint32_t gen_write = get_gen_count(p1);
	abi_record("write.size", "%lld", (long long)st.st_size);
	abi_record("write.readback", "%s", (rlen == 11 && memcmp(rbuf, msg, 11) == 0) ? "match" : "mismatch");
	abi_record("gen_count.after_write_vs_create", "%s", gen_write != gen_create ? "changed" : "unchanged");

	/* 3. Hard link + unlink first name */
	link(p1, p2);
	struct stat st1, st2;
	stat(p1, &st1);
	stat(p2, &st2);
	abi_record("link.nlink", "%u", (unsigned)st1.st_nlink);
	abi_record("link.same_ino", "%d", st1.st_ino == st2.st_ino ? 1 : 0);
	unlink(p1);
	stat(p2, &st2);
	read_exact_file(p2, rbuf, sizeof(rbuf), &rlen);
	abi_record("unlink_first.nlink", "%u", (unsigned)st2.st_nlink);
	abi_record("unlink_first.survivor_readback", "%s", (rlen == 11 && memcmp(rbuf, msg, 11) == 0) ? "match" : "mismatch");

	/* 4. Rename replace, RENAME_EXCL, RENAME_SWAP */
	fd = open(p3, O_CREAT | O_RDWR, 0600);
	write_all_fd(fd, "target-old", 10);
	close(fd);
	ino_t src_ino = st2.st_ino;
	rename(p2, p3);
	stat(p3, &st);
	read_exact_file(p3, rbuf, sizeof(rbuf), &rlen);
	abi_record("rename_replace.same_ino", "%d", st.st_ino == src_ino ? 1 : 0);
	abi_record("rename_replace.readback", "%s", (rlen == 11 && memcmp(rbuf, msg, 11) == 0) ? "match" : "mismatch");

	fd = open(p4, O_CREAT | O_RDWR, 0600);
	write_all_fd(fd, "swap-peer", 9);
	close(fd);
	struct stat st3, st4, st3_after, st4_after;
	stat(p3, &st3);
	stat(p4, &st4);
	errno = 0;
	int r_excl = renamex_np(p3, p4, RENAME_EXCL);
	abi_record("rename_excl.exists", "%s", abi_err_name(r_excl == 0 ? 0 : errno));
	int r_swap = renamex_np(p3, p4, RENAME_SWAP);
	stat(p3, &st3_after);
	stat(p4, &st4_after);
	abi_record("rename_swap.swapped", "%d",
	    (r_swap == 0 && st3_after.st_ino == st4.st_ino && st4_after.st_ino == st3.st_ino) ? 1 : 0);

	/* 5. Truncate extend (zero-filled sparse tail) and shrink + write_gen */
	uint32_t gen_before_trunc = get_gen_count(p4);
	truncate(p4, 8192);
	stat(p4, &st);
	read_exact_file(p4, rbuf, sizeof(rbuf), &rlen);
	int tail_zero = (rlen == 8192);
	for (size_t i = 11; tail_zero && i < 8192; i++) {
		if (rbuf[i] != 0) {
			tail_zero = 0;
		}
	}
	uint32_t gen_after_trunc = get_gen_count(p4);
	abi_record("truncate_extend.size", "%lld", (long long)st.st_size);
	abi_record("truncate_extend.tail_zero", "%d", tail_zero);
	abi_record("gen_count.after_truncate_vs_write", "%s",
	    gen_after_trunc != gen_before_trunc ? "changed" : "unchanged");

	truncate(p4, 5);
	stat(p4, &st);
	read_exact_file(p4, rbuf, sizeof(rbuf), &rlen);
	abi_record("truncate_shrink.size", "%lld", (long long)st.st_size);
	abi_record("truncate_shrink.prefix", "%s", (rlen == 5 && memcmp(rbuf, "hello", 5) == 0) ? "match" : "mismatch");

	/* 6. Inline xattr + out-of-line 6 KiB dstream xattr + missing removexattr */
	const char *inline_val = "small-xattr-v1";
	setxattr(p4, "user.abi.small", inline_val, strlen(inline_val), 0, 0);
	char xsmall[64];
	ssize_t xs = getxattr(p4, "user.abi.small", xsmall, sizeof(xsmall), 0, 0);
	abi_record("xattr_inline.roundtrip", "%s",
	    (xs == (ssize_t)strlen(inline_val) && memcmp(xsmall, inline_val, (size_t)xs) == 0) ? "match" : "mismatch");

	uint8_t big_in[6144], big_out[6144];
	for (size_t i = 0; i < sizeof(big_in); i++) {
		big_in[i] = (uint8_t)((i * 37u + 13u) & 0xffu);
	}
	setxattr(p4, "user.abi.big6k", big_in, sizeof(big_in), 0, 0);
	ssize_t xb = getxattr(p4, "user.abi.big6k", big_out, sizeof(big_out), 0, 0);
	abi_record("xattr_dstream_6k.roundtrip", "%s",
	    (xb == (ssize_t)sizeof(big_in) && memcmp(big_in, big_out, sizeof(big_in)) == 0) ? "match" : "mismatch");

	errno = 0;
	int rm_missing = removexattr(p4, "user.abi.absent", 0);
	abi_record("xattr_rm_missing", "%s", abi_err_name(rm_missing == 0 ? 0 : errno));

	/* 7. Directory non-empty rmdir -> ENOTEMPTY, empty -> ok, symlink readlink */
	mkdir(dir, 0755);
	fd = open(sub, O_CREAT | O_RDWR, 0644);
	close(fd);
	errno = 0;
	int r_ne = rmdir(dir);
	abi_record("rmdir_nonempty", "%s", abi_err_name(r_ne == 0 ? 0 : errno));
	unlink(sub);
	errno = 0;
	int r_em = rmdir(dir);
	abi_record("rmdir_empty", "%s", abi_err_name(r_em == 0 ? 0 : errno));

	symlink("target/path/rel", sl);
	char sbuf[64];
	ssize_t slen = readlink(sl, sbuf, sizeof(sbuf) - 1);
	if (slen >= 0) {
		sbuf[slen] = '\0';
	}
	abi_record("symlink.readlink", "%s", (slen == 15 && strcmp(sbuf, "target/path/rel") == 0) ? "match" : "mismatch");

	/* Cleanup temp files */
	unlink(sl);
	unlink(p3);
	unlink(p4);
	rmdir(root);

	abi_end();
	return 0;
}
