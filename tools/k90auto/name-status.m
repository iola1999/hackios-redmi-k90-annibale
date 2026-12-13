#import <Foundation/Foundation.h>
#include <dlfcn.h>
#include <errno.h>
#include <stdio.h>
#include <sys/stat.h>

/* These SystemConfiguration exports are private on iOS 26. */
typedef const struct __SCDynamicStore *SCDynamicStoreRef;
extern CFStringRef SCDynamicStoreKeyCreateComputerName(CFAllocatorRef);
extern CFPropertyListRef SCDynamicStoreCopyValue(SCDynamicStoreRef, CFStringRef);
extern CFStringRef SCDynamicStoreCopyComputerName(SCDynamicStoreRef, CFStringEncoding *);
extern int SCError(void);

static void checkComputerName(NSString *deviceName)
{
    CFStringRef key = SCDynamicStoreKeyCreateComputerName(NULL);
    CFPropertyListRef entry = key ? SCDynamicStoreCopyValue(NULL, key) : NULL;
    int entryError = entry ? 0 : SCError();
    CFStringRef computer = SCDynamicStoreCopyComputerName(NULL, NULL);
    int nameError = computer ? 0 : SCError();

    /* Report the caller's view without printing either name. */
    printf("store=%s error=%d computer=%s error=%d\n",
           entry ? "readable" : "unavailable", entryError,
           !computer ? "unavailable" : [deviceName isEqual:(__bridge NSString *)computer] ? "match" : "different",
           nameError);
    if (computer) CFRelease(computer);
    if (entry) CFRelease(entry);
    if (key) CFRelease(key);
}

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
        checkComputerName(hasName ? name : nil);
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
