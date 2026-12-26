/*
 * abi_record.h: clean-room record-only ABI probe helper for HackiOS.
 *
 * Probes never assert expectations; they emit deterministic "@ <key>: <value>"
 * lines terminated by "@ __end__: ok", then tools/abi/abi_compare.py compares
 * HackiOS output against Mac native XNU baselines and tools/abi/deviations.txt.
 */
#ifndef HACKIOS_TOOLS_ABI_RECORD_H
#define HACKIOS_TOOLS_ABI_RECORD_H

#include <errno.h>
#include <signal.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/wait.h>
#include <unistd.h>

static inline void
abi_record(const char *key, const char *fmt, ...)
{
	va_list ap;

	printf("@ %s: ", key);
	va_start(ap, fmt);
	vprintf(fmt, ap);
	va_end(ap);
	putchar('\n');
	fflush(stdout);
}

static inline void
abi_end(void)
{
	puts("@ __end__: ok");
	fflush(stdout);
}

static inline const char *
abi_err_name(int err)
{
	switch (err) {
	case 0:          return "ok";
	case EPERM:      return "EPERM";
	case ENOENT:     return "ENOENT";
	case EIO:        return "EIO";
	case EACCES:     return "EACCES";
	case EEXIST:     return "EEXIST";
	case ENOTDIR:    return "ENOTDIR";
	case EISDIR:     return "EISDIR";
	case EINVAL:     return "EINVAL";
	case ENOSPC:     return "ENOSPC";
	case ERANGE:     return "ERANGE";
	case ENOTEMPTY:  return "ENOTEMPTY";
	case ENOTSUP:    return "ENOTSUP";
#ifdef ENOATTR
	case ENOATTR:    return "ENOATTR";
#endif
	default:         return "EOTHER";
	}
}

static inline int
abi_capture_signal(void (*fn)(void))
{
	fflush(stdout);
	pid_t pid = fork();

	if (pid < 0) {
		return -1;
	}
	if (pid == 0) {
		fn();
		_exit(0);
	}
	int status = 0;

	if (waitpid(pid, &status, 0) < 0) {
		return -1;
	}
	if (WIFSIGNALED(status)) {
		return WTERMSIG(status);
	}
	return 0;
}

#endif /* HACKIOS_TOOLS_ABI_RECORD_H */
