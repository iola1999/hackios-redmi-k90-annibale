#import <Foundation/Foundation.h>
#include <dlfcn.h>
#include <errno.h>
#include <stdio.h>
#include <sys/stat.h>

int main(void)
{
    @autoreleasepool {
        void *framework = dlopen("/System/Library/PrivateFrameworks/Preferences.framework/Preferences",
                                 RTLD_LAZY | RTLD_LOCAL);
        NSString *(*deviceName)(void) = framework ? dlsym(framework, "DeviceName") : NULL;
        if (!deviceName) {
            puts("getter=unavailable");
            return 2;
        }
        id name = deviceName();
        BOOL hasName = [name isKindOfClass:NSString.class] && [(NSString *)name length] > 0;
        printf("getter=present nonempty=%d ", hasName);

        struct stat info;
        if (lstat("/var/run/lockdown.sock", &info) == -1) {
            int error = errno;
            printf("socket=unavailable errno=%d\n", error);
            return error == ENOENT && hasName ? 0 : 1;
        }
        printf("socket=%s mode=%04o\n", S_ISSOCK(info.st_mode) ? "present" : "wrong-type",
               (unsigned)(info.st_mode & 07777));
        return hasName && S_ISSOCK(info.st_mode) ? 0 : 1;
    }
}
