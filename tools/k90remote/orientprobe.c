/* orientprobe: print SpringBoard's active interface orientation through the
 * SpringBoardServices MIG client. SBGetInterfaceOrientation(port, &out) needs
 * the com.apple.springboard.services server port — passing anything else makes
 * the send die with MACH_MSG_SEND_INVALID_DEST, which the function returns as
 * its own result. Answers: 1 portrait, 2 upside-down, 3 landscape home-right,
 * 4 landscape home-left (UIInterfaceOrientation numbering). */
#include <dlfcn.h>
#include <mach/mach.h>
#include <stdio.h>

extern kern_return_t bootstrap_look_up2(mach_port_t bp, const char *service_name,
                                        mach_port_t *sp, int pids, unsigned long long flags);

int main(void) {
    mach_port_t server = MACH_PORT_NULL;
    /* candidates: the historical MIG service first, then the modern naming. */
    const char *names[] = {
        "com.apple.springboard.services",
        "com.apple.springboardservices.services",
        "com.apple.SpringBoard.services",
    };
    kern_return_t kr = KERN_FAILURE;
    for (int i = 0; i < 3 && server == MACH_PORT_NULL; i++)
        kr = bootstrap_look_up2(bootstrap_port, names[i], &server, 0, 0);
    if (server == MACH_PORT_NULL) { printf("orientprobe: lookup failed %d\n", kr); return 1; }

    void *h = dlopen("/System/Library/PrivateFrameworks/SpringBoardServices.framework/SpringBoardServices", RTLD_NOW);
    if (!h) { printf("orientprobe: dlopen: %s\n", dlerror()); return 1; }
    int (*query)(mach_port_t, int *) = (int (*)(mach_port_t, int *))dlsym(h, "SBGetInterfaceOrientation");
    if (!query) { printf("orientprobe: SBGetInterfaceOrientation missing\n"); return 1; }
    int orientation = -1;
    int ret = query(server, &orientation);
    printf("%d %d\n", ret, orientation);
    return 0;
}
