#import <Foundation/Foundation.h>
#import <UIKit/UIKit.h>
#include <netinet/in.h>
#include <notify.h>
#include <signal.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/sysctl.h>
#include <unistd.h>

static NSString *probeID;
static const char reply[] = "HTTP/1.1 200 OK\r\nContent-Length: 14\r\nConnection: close\r\n\r\nk90-background";

static void record(NSString *message) {
    NSString *line = [NSString stringWithFormat:@"download-probe: %@ %@", probeID, message];
    const char *bytes = line.UTF8String;
    (void)sysctlbyname("kern.annibale.say", NULL, NULL, (void *)bytes, strlen(bytes) + 1);
}

static int loopbackListener(uint16_t *port) {
    int fd = socket(AF_INET, SOCK_STREAM, 0);
    struct sockaddr_in address = {
        .sin_len = sizeof(address), .sin_family = AF_INET, .sin_addr.s_addr = htonl(INADDR_LOOPBACK),
        .sin_port = htons(*port)
    };
    socklen_t length = sizeof(address);
    if (fd < 0 || bind(fd, (void *)&address, length) != 0 || listen(fd, 1) != 0 ||
        getsockname(fd, (void *)&address, &length) != 0) {
        if (fd >= 0) close(fd);
        record(@"loopback listener failed");
        return -1;
    }
    *port = ntohs(address.sin_port);
    return fd;
}

static NSURLSessionConfiguration *downloadConfig(NSString *identifier) {
    NSURLSessionConfiguration *config = identifier ?
        [NSURLSessionConfiguration backgroundSessionConfigurationWithIdentifier:identifier] :
        [NSURLSessionConfiguration ephemeralSessionConfiguration];
    config.allowsCellularAccess = NO;
    config.discretionary = NO;
    if (identifier) config.sessionSendsLaunchEvents = YES;
    config.timeoutIntervalForResource = 60;
    return config;
}

// The listener runs independently so the response can be held until the client is gone.
static int serve(uint16_t port) {
    int token;
    int released;
    if (notify_register_check(probeID.UTF8String, &token) != NOTIFY_STATUS_OK) return 1;
    if (notify_check(token, &released) != NOTIFY_STATUS_OK) return 1;
    signal(SIGPIPE, SIG_IGN);
    alarm(70);
    int fd = loopbackListener(&port);
    if (fd < 0) return 1;
    record(@"server ready");
    int client = accept(fd, NULL, NULL);
    close(fd);
    if (client < 0) return 1;
    char request[512];
    ssize_t count = recv(client, request, sizeof(request), 0);
    if (count <= 0) return 1;
    record(@"server request received");
    do {
        usleep(50000);
        if (notify_check(token, &released) != NOTIFY_STATUS_OK) return 1;
    } while (!released);
    notify_cancel(token);
    BOOL sent = send(client, reply, sizeof(reply) - 1, 0) == sizeof(reply) - 1;
    close(client);
    record(sent ? @"server response sent" : @"server response failed");
    return sent ? 0 : 1;
}

@interface DownloadProbe : NSObject <NSURLSessionDownloadDelegate>
@property (nonatomic) BOOL downloaded;
@property (nonatomic) BOOL passed;
@property (nonatomic) dispatch_semaphore_t complete;
@property (nonatomic, copy) void (^finishEvents)(BOOL passed);
@end

@implementation DownloadProbe
- (void)URLSession:(NSURLSession *)session downloadTask:(NSURLSessionDownloadTask *)task
        didFinishDownloadingToURL:(NSURL *)location {
    (void)session;
    NSData *data = [NSData dataWithContentsOfURL:location];
    self.downloaded = [data isEqualToData:[@"k90-background" dataUsingEncoding:NSUTF8StringEncoding]];
    record([NSString stringWithFormat:@"download task=%lu bytes=%lu expected_body=%d",
            (unsigned long)task.taskIdentifier, (unsigned long)data.length, self.downloaded]);
}
- (void)URLSession:(NSURLSession *)session task:(NSURLSessionTask *)task
        didCompleteWithError:(NSError *)error {
    (void)session;
    NSInteger status = [(NSHTTPURLResponse *)task.response statusCode];
    self.passed = self.downloaded && error == nil && status == 200;
    record([NSString stringWithFormat:@"complete task=%lu status=%ld error=%@/%ld",
            (unsigned long)task.taskIdentifier, (long)status, error.domain ?: @"none", (long)error.code]);
    if (self.complete) dispatch_semaphore_signal(self.complete);
}
- (void)URLSessionDidFinishEventsForBackgroundURLSession:(NSURLSession *)session {
    (void)session;
    if (self.finishEvents) self.finishEvents(self.passed);
}
@end

static BOOL runDownload(BOOL background) {
    @autoreleasepool {
        uint16_t port = 0;
        int fd = loopbackListener(&port);
        if (fd < 0) return NO;
        dispatch_async(dispatch_get_global_queue(QOS_CLASS_UTILITY, 0), ^{
            int client = accept(fd, NULL, NULL);
            if (client < 0) return;
            char request[512];
            ssize_t count = recv(client, request, sizeof(request), 0);
            if (count > 0) {
                record(@"loopback request received");
                (void)send(client, reply, sizeof(reply) - 1, 0);
            }
            close(client);
        });
        NSString *identifier = [@"local.hackios.download." stringByAppendingString:NSUUID.UUID.UUIDString];
        NSURLSessionConfiguration *config = downloadConfig(background ? identifier : nil);
        config.timeoutIntervalForResource = 9;
        DownloadProbe *probe = [DownloadProbe new];
        probe.complete = dispatch_semaphore_create(0);
        NSURLSession *session = [NSURLSession sessionWithConfiguration:config delegate:probe delegateQueue:nil];
        NSURL *url = [NSURL URLWithString:[NSString stringWithFormat:@"http://127.0.0.1:%u/download", port]];
        [[session downloadTaskWithURL:url] resume];
        BOOL completed = dispatch_semaphore_wait(probe.complete, dispatch_time(DISPATCH_TIME_NOW, 10 * NSEC_PER_SEC)) == 0;
        [session invalidateAndCancel];
        close(fd);
        BOOL passed = completed && probe.passed;
        record([NSString stringWithFormat:@"%@: %@ download callback", passed ? @"PASS" : @"FAIL",
                background ? @"background" : @"foreground"]);
        return passed;
    }
}

@interface ProbeApp : UIResponder <UIApplicationDelegate>
@property (nonatomic) UIWindow *window;
@property (nonatomic) NSURLSession *session;
@property (nonatomic) BOOL submitted;
@end

@implementation ProbeApp
- (BOOL)application:(UIApplication *)application didFinishLaunchingWithOptions:(NSDictionary *)options {
    (void)application;
    (void)options;
    self.window = [[UIWindow alloc] initWithFrame:UIScreen.mainScreen.bounds];
    self.window.rootViewController = [UIViewController new];
    self.window.rootViewController.view.backgroundColor = UIColor.systemBackgroundColor;
    [self.window makeKeyAndVisible];
    signal(SIGPIPE, SIG_IGN);
    record([NSString stringWithFormat:@"client uid=%u", getuid()]);
    if (!NSBundle.mainBundle.infoDictionary[@"ProbePort"]) {
        dispatch_async(dispatch_get_global_queue(QOS_CLASS_UTILITY, 0), ^{
            BOOL control = runDownload(NO);
            BOOL background = runDownload(YES);
            record(control && background ? @"result=pass" : @"result=fail");
        });
    }
    return YES;
}
- (void)applicationDidBecomeActive:(UIApplication *)application {
    (void)application;
    NSNumber *port = NSBundle.mainBundle.infoDictionary[@"ProbePort"];
    if (!port || self.session) return;
    self.session = [NSURLSession sessionWithConfiguration:downloadConfig(probeID)
                                                delegate:[DownloadProbe new] delegateQueue:nil];
    NSURL *url = [NSURL URLWithString:[NSString stringWithFormat:@"http://127.0.0.1:%@/download", port]];
    NSURLSessionDownloadTask *task = [self.session downloadTaskWithURL:url];
    self.submitted = YES;
    record([NSString stringWithFormat:@"submitted task=%lu", (unsigned long)task.taskIdentifier]);
    [task resume];
}
- (void)applicationDidEnterBackground:(UIApplication *)application {
    (void)application;
    if (!self.submitted) return;
    record(@"initial client exiting in background");
    _exit(0);
}
- (void)application:(UIApplication *)application handleEventsForBackgroundURLSession:(NSString *)identifier
        completionHandler:(void (^)(void))completionHandler {
    (void)application;
    BOOL expected = [identifier isEqualToString:probeID];
    record([NSString stringWithFormat:@"launch event expected_session=%d", expected]);
    if (!expected || self.session) {
        completionHandler();
        return;
    }
    DownloadProbe *probe = [DownloadProbe new];
    probe.finishEvents = ^(BOOL passed) {
        dispatch_async(dispatch_get_main_queue(), ^{
            completionHandler();
            record(passed ? @"result=relaunch-pass" : @"result=relaunch-fail");
        });
    };
    self.session = [NSURLSession sessionWithConfiguration:downloadConfig(identifier) delegate:probe delegateQueue:nil];
}
@end

int main(int argc, char **argv) {
    @autoreleasepool {
        if (argc == 4 && strcmp(argv[1], "--serve") == 0) {
            probeID = @(argv[2]);
            return serve((uint16_t)strtoul(argv[3], NULL, 10));
        }
        probeID = NSBundle.mainBundle.bundleIdentifier;
        return UIApplicationMain(argc, argv, nil, NSStringFromClass(ProbeApp.class));
    }
}
