/* Run clone and watch in separate processes on the same volume. */
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/clonefile.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

static double
now_ms(void)
{
	struct timespec ts;
	clock_gettime(CLOCK_MONOTONIC, &ts);
	return ts.tv_sec * 1000.0 + ts.tv_nsec / 1e6;
}

static int
watch(int seconds)
{
	double end = now_ms() + seconds * 1000.0, worst = 0;
	unsigned count = 0;
	do {
		double start = now_ms();
		int fd = open("probe", O_CREAT | O_EXCL | O_WRONLY, 0600);
		if (fd < 0 || close(fd) || unlink("probe")) {
			perror("probe");
			return 1;
		}
		double elapsed = now_ms() - start;
		if (elapsed > worst) worst = elapsed;
		count++;
		usleep(50000);
	} while (now_ms() < end);
	printf("create/unlink count=%u max_ms=%.3f\n", count, worst);
	return worst < 500.0 ? 0 : 1;
}

static int
verify(int mib)
{
	static unsigned char data[1024 * 1024];
	unsigned char *view = MAP_FAILED;
	int dst = -1, status = 1;
	int src = open("source", O_CREAT | O_EXCL | O_RDWR, 0600);
	if (src < 0) goto fail;
	memset(data, 0x57, sizeof(data));
	for (int i = 0; i < mib; i++) {
		if (write(src, data, sizeof(data)) != sizeof(data)) goto fail;
	}
	if (fsync(src)) goto fail;
	double start = now_ms();
	if (clonefile("source", "clone", 0)) goto fail;
	double elapsed = now_ms() - start;
	dst = open("clone", O_RDWR);
	if (dst < 0) goto fail;
	view = mmap(NULL, 65536, PROT_READ | PROT_WRITE, MAP_SHARED, dst, 0);
	if (view == MAP_FAILED) goto fail;
	view[16383] = 0x14;
	view[16384] = 0x86;
	if (msync(view, 65536, MS_SYNC) || fsync(dst)) goto fail;
	if (munmap(view, 65536)) goto fail;
	view = MAP_FAILED;
	if (pread(src, data, 65536, 0) != 65536) goto fail;
	for (int i = 0; i < 65536; i++) {
		if (data[i] != 0x57) goto mismatch;
	}
	if (pwrite(src, "xyz", 3, 32767) != 3 || fsync(src) || ftruncate(src, 127) || fsync(src)) goto fail;
	if (unlink("source") || close(src)) goto fail;
	src = -1;
	if (close(dst)) goto fail;
	dst = open("clone", O_RDONLY);
	if (dst < 0 || pread(dst, data, 65536, 0) != 65536) goto fail;
	for (int i = 0; i < 65536; i++) {
		unsigned char expected = i == 16383 ? 0x14 : i == 16384 ? 0x86 : 0x57;
		if (data[i] != expected) goto mismatch;
	}
	if (pread(dst, data, 1, (off_t)mib * sizeof(data) - 1) != 1 || data[0] != 0x57) goto mismatch;
	printf("clone MiB=%d clone_ms=%.3f mmap/pwrite/truncate/unlink passed\n", mib, elapsed);
	status = 0;
	goto out;
mismatch:
	errno = EIO;
fail:
	perror("clone isolation");
out:
	if (view != MAP_FAILED) munmap(view, 65536);
	if (src >= 0) close(src);
	if (dst >= 0) close(dst);
	return status;
}

int
main(int argc, char **argv)
{
	char scratch[PATH_MAX], *end;
	if (argc != 4 || (strcmp(argv[2], "clone") && strcmp(argv[2], "watch"))) {
		fputs("usage: apfs-clone DIRECTORY clone MIB | DIRECTORY watch SECONDS\n", stderr);
		return 2;
	}
	long n = strtol(argv[3], &end, 10);
	int is_clone = !strcmp(argv[2], "clone");
	if (*end || n < 1 || n > (is_clone ? 4096 : 600)) return 2;
	int len = snprintf(scratch, sizeof(scratch), "%s/s35.XXXXXX", argv[1]);
	if (len < 0 || (size_t)len >= sizeof(scratch) || !mkdtemp(scratch)) return 1;
	int previous = open(".", O_RDONLY);
	if (previous < 0 || chdir(scratch)) {
		rmdir(scratch);
		return 1;
	}
	int status = is_clone ? verify((int)n) : watch((int)n);
	unlink("probe");
	unlink("source");
	unlink("clone");
	if (fchdir(previous) || rmdir(scratch)) return 1;
	close(previous);
	return status;
}
