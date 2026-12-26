/*
 * apfs_clone_mac.c: Mac native APFS CoW clonefile(2) baseline probe.
 * Also cross-compiles cleanly for arm64e iOS to run on K90 /private/var/tmp.
 */
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/clonefile.h>
#include <sys/stat.h>
#include <sys/xattr.h>
#include <unistd.h>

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
write_file(const char *path, const uint8_t *buf, size_t n)
{
	int fd = open(path, O_CREAT | O_TRUNC | O_RDWR, 0644);

	if (fd < 0) {
		return -1;
	}
	size_t off = 0;
	while (off < n) {
		ssize_t r = write(fd, buf + off, n - off);
		if (r <= 0) {
			close(fd);
			return -1;
		}
		off += (size_t)r;
	}
	close(fd);
	return 0;
}

static int
read_file(const char *path, uint8_t *buf, size_t n)
{
	int fd = open(path, O_RDONLY);

	if (fd < 0) {
		return -1;
	}
	size_t off = 0;
	while (off < n) {
		ssize_t r = read(fd, buf + off, n - off);
		if (r <= 0) {
			break;
		}
		off += (size_t)r;
	}
	close(fd);
	return off == n ? 0 : -1;
}

int
main(int argc, char **argv)
{
	const char *base = argc > 1 ? argv[1] : "/tmp";
	char root[512];

	snprintf(root, sizeof(root), "%s/abi-apfs-clone-XXXXXX", base);
	if (mkdtemp(root) == NULL) {
		perror("mkdtemp");
		return 2;
	}

	char src[600], dst[600], d1[600], d1f[600], d2[600], d2f[600];
	snprintf(src, sizeof(src), "%s/src.bin", root);
	snprintf(dst, sizeof(dst), "%s/dst.bin", root);
	snprintf(d1, sizeof(d1), "%s/tree1", root);
	snprintf(d1f, sizeof(d1f), "%s/tree1/leaf.bin", root);
	snprintf(d2, sizeof(d2), "%s/tree2", root);
	snprintf(d2f, sizeof(d2f), "%s/tree2/leaf.bin", root);

	uint8_t orig[FILE_BYTES], buf[FILE_BYTES], big_x[6144], big_r[6144];
	fill_pattern(orig, sizeof(orig), 7);
	fill_pattern(big_x, sizeof(big_x), 41);
	write_file(src, orig, sizeof(orig));
	setxattr(src, "user.abi.in", "clone-inline", 12, 0, 0);
	setxattr(src, "user.abi.big", big_x, sizeof(big_x), 0, 0);

	/* 1. Basic file clone */
	errno = 0;
	int cr = clonefile(src, dst, 0);
	struct stat s_src, s_dst;
	stat(src, &s_src);
	stat(dst, &s_dst);
	int r_ok = (read_file(dst, buf, sizeof(buf)) == 0 && memcmp(buf, orig, sizeof(orig)) == 0);
	abi_record("clone.rc", "%s", abi_err_name(cr == 0 ? 0 : errno));
	abi_record("clone.distinct_ino", "%d", s_src.st_ino != s_dst.st_ino ? 1 : 0);
	abi_record("clone.size_equal", "%d", s_src.st_size == s_dst.st_size ? 1 : 0);
	abi_record("clone.content_equal", "%d", r_ok);

	/* 2. Clone onto existing destination -> EEXIST */
	errno = 0;
	int cr_ex = clonefile(src, dst, 0);
	abi_record("clone_exists.rc", "%s", abi_err_name(cr_ex == 0 ? 0 : errno));

	/* 3. Xattrs copied & CoW-isolated */
	char xin[32];
	ssize_t n_in = getxattr(dst, "user.abi.in", xin, sizeof(xin), 0, 0);
	ssize_t n_big = getxattr(dst, "user.abi.big", big_r, sizeof(big_r), 0, 0);
	abi_record("xattr_inline.copied", "%d", (n_in == 12 && memcmp(xin, "clone-inline", 12) == 0) ? 1 : 0);
	abi_record("xattr_dstream_6k.copied", "%d", (n_big == (ssize_t)sizeof(big_x) && memcmp(big_r, big_x, sizeof(big_x)) == 0) ? 1 : 0);

	setxattr(dst, "user.abi.in", "mutated-copy", 12, 0, 0);
	n_in = getxattr(src, "user.abi.in", xin, sizeof(xin), 0, 0);
	abi_record("xattr_cow.src_intact", "%d", (n_in == 12 && memcmp(xin, "clone-inline", 12) == 0) ? 1 : 0);

	/* 4. CoW isolation on dst mid-file overwrite (block 1 = offset 4096..8192) */
	uint8_t patch_dst[4096];
	fill_pattern(patch_dst, sizeof(patch_dst), 99);
	int fd = open(dst, O_RDWR);
	pwrite(fd, patch_dst, sizeof(patch_dst), 4096);
	close(fd);
	uint8_t src_now[FILE_BYTES], dst_now[FILE_BYTES], exp_dst[FILE_BYTES];
	memcpy(exp_dst, orig, sizeof(orig));
	memcpy(exp_dst + 4096, patch_dst, sizeof(patch_dst));
	read_file(src, src_now, sizeof(src_now));
	read_file(dst, dst_now, sizeof(dst_now));
	abi_record("cow_dst_overwrite.src_intact", "%d", memcmp(src_now, orig, sizeof(orig)) == 0 ? 1 : 0);
	abi_record("cow_dst_overwrite.dst_updated", "%d", memcmp(dst_now, exp_dst, sizeof(exp_dst)) == 0 ? 1 : 0);

	/* 5. CoW isolation on src overwrite (block 2 = offset 8192..12288) */
	uint8_t patch_src[4096];
	fill_pattern(patch_src, sizeof(patch_src), 173);
	fd = open(src, O_RDWR);
	pwrite(fd, patch_src, sizeof(patch_src), 8192);
	close(fd);
	uint8_t exp_src[FILE_BYTES];
	memcpy(exp_src, orig, sizeof(orig));
	memcpy(exp_src + 8192, patch_src, sizeof(patch_src));
	read_file(src, src_now, sizeof(src_now));
	read_file(dst, dst_now, sizeof(dst_now));
	abi_record("cow_src_overwrite.dst_intact", "%d", memcmp(dst_now, exp_dst, sizeof(exp_dst)) == 0 ? 1 : 0);
	abi_record("cow_src_overwrite.src_updated", "%d", memcmp(src_now, exp_src, sizeof(exp_src)) == 0 ? 1 : 0);

	/* 6. Unlink src; dst must survive with exact bytes */
	unlink(src);
	int surv = (read_file(dst, dst_now, sizeof(dst_now)) == 0);
	abi_record("unlink_src.dst_survives", "%d", surv ? 1 : 0);
	abi_record("unlink_src.dst_content_intact", "%d", (surv && memcmp(dst_now, exp_dst, sizeof(exp_dst)) == 0) ? 1 : 0);

	/* 7. Recursive directory clone */
	mkdir(d1, 0755);
	write_file(d1f, orig, sizeof(orig));
	errno = 0;
	int dr = clonefile(d1, d2, 0);
	struct stat sd1, sd2;
	stat(d1f, &sd1);
	stat(d2f, &sd2);
	fd = open(d2f, O_RDWR);
	pwrite(fd, patch_dst, sizeof(patch_dst), 0);
	close(fd);
	read_file(d1f, src_now, sizeof(src_now));
	abi_record("dir_clone.rc", "%s", abi_err_name(dr == 0 ? 0 : errno));
	abi_record("dir_clone.distinct_ino", "%d", (dr == 0 && sd1.st_ino != sd2.st_ino) ? 1 : 0);
	abi_record("dir_clone.cow_isolated", "%d", (dr == 0 && memcmp(src_now, orig, sizeof(orig)) == 0) ? 1 : 0);

	unlink(dst);
	unlink(d1f);
	unlink(d2f);
	rmdir(d1);
	rmdir(d2);
	rmdir(root);

	abi_end();
	return 0;
}
