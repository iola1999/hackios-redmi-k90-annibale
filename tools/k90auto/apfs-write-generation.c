/* Report Darwin file generations for ordinary writes and mappings on a scratch volume. */
#include <sys/attr.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <errno.h>
#include <limits.h>
#include <stdlib.h>
#include <stdio.h>
#include <unistd.h>

static int
report(int fd, const char *stage)
{
	struct attrlist attrs = { .bitmapcount = ATTR_BIT_MAP_COUNT, .commonattr = ATTR_CMN_GEN_COUNT };
	struct { uint32_t size, generation; } value = {0};
	if (fgetattrlist(fd, &attrs, &value, sizeof(value), FSOPT_ATTR_CMN_EXTENDED) || value.size != sizeof(value)) {
		fprintf(stderr, "generation: %s query failed, size=%u errno=%d\n", stage, value.size, errno);
		return 1;
	}
	printf("sample=%s generation=%u\n", stage, value.generation);
	return 0;
}

static int
volume_capability(int fd)
{
	struct attrlist attrs = { .bitmapcount = ATTR_BIT_MAP_COUNT, .volattr = ATTR_VOL_INFO | ATTR_VOL_CAPABILITIES };
	struct { uint32_t size; vol_capabilities_attr_t volume; } value = {0};
	if (fgetattrlist(fd, &attrs, &value, sizeof(value), 0) || value.size != sizeof(value)) return 1;
	printf("volume: generation_valid=%d generation_supported=%d\n",
	    !!(value.volume.valid[VOL_CAPABILITIES_FORMAT] & VOL_CAP_FMT_WRITE_GENERATION_COUNT),
	    !!(value.volume.capabilities[VOL_CAPABILITIES_FORMAT] & VOL_CAP_FMT_WRITE_GENERATION_COUNT));
	return 0;
}

static int
mapping(int fd, int protection, int flags, const char *active, const char *finished, char value)
{
	char *bytes = mmap(NULL, 4096, protection, flags, fd, 0);
	if (bytes == MAP_FAILED) return 1;
	int error = report(fd, active);
	if (!error && (protection & PROT_WRITE)) {
		bytes[0] = value;
		if (flags == MAP_SHARED && msync(bytes, 4096, MS_SYNC)) error = 1;
	}
	if (munmap(bytes, 4096)) return 1;
	return error || report(fd, finished);
}

int
main(int argc, char **argv)
{
	if (argc != 2) {
		fputs("usage: apfs-write-generation SCRATCH_DIRECTORY\n", stderr);
		return 2;
	}
	char path[PATH_MAX];
	int n = snprintf(path, sizeof(path), "%s/apfs-generation.XXXXXX", argv[1]);
	if (n < 0 || (size_t)n >= sizeof(path)) return 2;
	int fd = mkstemp(path);
	if (fd < 0) return 1;
	struct statfs fs;
	int result = 1;
	if (fstatfs(fd, &fs)) goto done;
	printf("filesystem=%s\n", fs.f_fstypename);
	if (volume_capability(fd) || report(fd, "create")) goto done;
	if (pwrite(fd, "a", 1, 0) != 1 || report(fd, "write")) goto done;
	if (pwrite(fd, "b", 1, 0) != 1 || report(fd, "overwrite")) goto done;
	if (fsync(fd) || report(fd, "fsync")) goto done;
	if (ftruncate(fd, 4096) || report(fd, "extend")) goto done;
	if (ftruncate(fd, 4096) || report(fd, "same-size")) goto done;
	if (fchmod(fd, 0640) || report(fd, "chmod")) goto done;
	if (mapping(fd, PROT_READ, MAP_SHARED, "read-map", "read-unmap", 0)) goto done;
	if (mapping(fd, PROT_READ | PROT_WRITE, MAP_PRIVATE, "private-map", "private-unmap", 'c')) goto done;
	if (mapping(fd, PROT_READ | PROT_WRITE, MAP_SHARED, "shared-map", "shared-unmap", 'd')) goto done;
	if (ftruncate(fd, 0) || report(fd, "truncate")) goto done;
	result = 0;
done:
	if (result) perror("generation: file operation");
	if (close(fd)) result = 1;
	if (unlink(path)) result = 1;
	printf("exit=%d\n", result);
	return result;
}
