/* Check open-file identity on the volume containing the supplied scratch directory. */
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <unistd.h>

static bool
same_file(struct stat st, struct stat original, nlink_t links)
{
	return st.st_dev == original.st_dev && st.st_ino == original.st_ino && st.st_nlink == links;
}

static bool
has_byte(int fd, char value)
{
	char actual;
	return pread(fd, &actual, 1, 0) == 1 && actual == value;
}

int
main(int argc, char **argv)
{
	if (argc != 2) {
		fputs("usage: apfs-file-links SCRATCH_DIRECTORY\n", stderr);
		return 2;
	}
	char path[PATH_MAX];
	int length = snprintf(path, sizeof(path), "%s/apfs-links.XXXXXX", argv[1]);
	if (length < 0 || (size_t)length >= sizeof(path) || !mkdtemp(path)) return 2;
	int dir = open(path, O_RDONLY | O_DIRECTORY);
	int old = -1, replacement = -1, reopened = -1, result = 1;
	struct stat original, other, st;
	struct statfs volume;
	const char *stage = "setup";
	if (dir < 0 || fstatfs(dir, &volume) != 0) goto done;
	printf("links: filesystem=%s\n", volume.f_fstypename);

	stage = "create";
	old = openat(dir, "old", O_CREAT | O_EXCL | O_RDWR, 0600);
	if (old < 0 || write(old, "a", 1) != 1 || fstat(old, &original) || original.st_nlink != 1) goto done;
	stage = "add-link";
	if (linkat(dir, "old", dir, "alias", 0) || fstatat(dir, "alias", &st, 0) || !same_file(st, original, 2)) goto done;
	stage = "remove-first";
	if (unlinkat(dir, "old", 0) || fstat(old, &st) || !same_file(st, original, 1)) goto done;
	stage = "remove-last";
	if (unlinkat(dir, "alias", 0) || fstat(old, &st) || !same_file(st, original, 0)) goto done;
	if (fstatat(dir, "alias", &st, 0) != -1 || errno != ENOENT || !has_byte(old, 'a')) goto done;
	if (pwrite(old, "b", 1, 0) != 1 || !has_byte(old, 'b')) goto done;
	if (close(old)) { old = -1; goto done; }
	old = -1;
	puts("links: link count 1 -> 2 -> 1 -> 0; unlinked descriptor readable and writable");

	stage = "create-replacement";
	old = openat(dir, "old", O_CREAT | O_EXCL | O_RDWR, 0600);
	replacement = openat(dir, "new", O_CREAT | O_EXCL | O_RDWR, 0600);
	if (old < 0 || replacement < 0 || write(old, "c", 1) != 1 || write(replacement, "d", 1) != 1) goto done;
	if (fstat(old, &original) || fstat(replacement, &other) || original.st_ino == other.st_ino) goto done;
	stage = "replace-open-file";
	if (renameat(dir, "new", dir, "old") || fstat(old, &st) || !same_file(st, original, 0)) goto done;
	reopened = openat(dir, "old", O_RDONLY);
	if (reopened < 0 || fstat(reopened, &st) || !same_file(st, other, 1)) goto done;
	if (!has_byte(old, 'c') || !has_byte(reopened, 'd')) goto done;
	if (pwrite(old, "e", 1, 0) != 1 || !has_byte(old, 'e') || !has_byte(replacement, 'd')) goto done;
	if (fstatat(dir, "new", &st, 0) != -1 || errno != ENOENT) goto done;
	puts("links: replacement path resolves to new inode; old descriptor retains separate contents");
	result = 0;
done:
	if (result) fprintf(stderr, "links: failed at %s (errno %d)\n", stage, errno);
	if (reopened >= 0 && close(reopened)) result = 1;
	if (replacement >= 0 && close(replacement)) result = 1;
	if (old >= 0 && close(old)) result = 1;
	if (dir >= 0) {
		const char *names[] = {"old", "new", "alias"};
		for (size_t i = 0; i < sizeof(names) / sizeof(names[0]); i++)
			if (unlinkat(dir, names[i], 0) && errno != ENOENT) result = 1;
		if (close(dir)) result = 1;
	}
	if (rmdir(path)) result = 1;
	printf("links: exit=%d\n", result);
	return result;
}
