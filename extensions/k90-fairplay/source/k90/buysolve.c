/* libbuysolve.dylib - appstored buyProduct authorization-dialog replay.
 *
 * Provenance: reconstructed from the deployed binary recovered from
 * /private/var/fpdec/libbuysolve.dylib (86,688 bytes, arm64e Mach-O,
 * SHA-256 e579380821a5f528a2f10596f43121b5b156f0e7186cabe3ac05895c61f4e825).
 * The original temporary /tmp/stage4_build/buysolve.c was not retained; this
 * source follows the recovered symbols, strings and control flow. A clean
 * arm64e -O0 build reproduces the instruction count of every original
 * function; remaining differences are stack-slot/string-pool offsets and the
 * sanitized DSID literal.
 *
 * Build-time DSID: pass -DBUYSOLVE_DSID='"1234567890"' when compiling. The
 * committed default is a placeholder; never commit a real Apple ID DSID.
 */
typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
typedef unsigned long long u64;
typedef long long s64;
typedef void *id;
typedef void *SEL;
typedef void *Method;
typedef void *IMP;

#ifndef BUYSOLVE_DSID
#define BUYSOLVE_DSID "YOUR_DSID"
#endif
#define MD_PATH "/md?dsid=" BUYSOLVE_DSID

/* objc_msgSend must be called through a fixed prototype: variadic calls put
   arguments beyond x2 on the stack, while objc_msgSend reads x0..x7. */
#define MSG0(o, s) ((id (*)(id, SEL))objc_msgSend)((o), sel_registerName(s))
#define MSG1(o, s, a) ((id (*)(id, SEL, id))objc_msgSend)((o), sel_registerName(s), (a))
#define MSG1V(o, s, a) ((void (*)(id, SEL, id))objc_msgSend)((o), sel_registerName(s), (a))
#define MSG2V(o, s, a, b) ((void (*)(id, SEL, id, id))objc_msgSend)((o), sel_registerName(s), (a), (b))
#define MSG1I(o, s, a) ((int (*)(id, SEL, id))objc_msgSend)((o), sel_registerName(s), (a))
#define MSG0U(o, s) ((u64 (*)(id, SEL))objc_msgSend)((o), sel_registerName(s))
#define MSG0V(o, s) ((void (*)(id, SEL))objc_msgSend)((o), sel_registerName(s))

extern id objc_getClass(const char *name);
extern SEL sel_registerName(const char *name);
extern Method class_getInstanceMethod(id cls, SEL sel);
extern IMP method_setImplementation(Method m, IMP imp);
extern id objc_msgSend(id self, SEL op, ...);
extern const char *object_getClassName(id obj);
extern void *dlopen(const char *path, int mode);
extern void *_Block_copy(const void *block);
extern int open(const char *path, int flags, ...);
extern int close(int fd);
extern s64 write(int fd, const void *buf, u64 n);
extern s64 read(int fd, void *buf, u64 n);
extern unsigned long strlen(const char *s);
extern char *strstr(const char *haystack, const char *needle);
extern int socket(int domain, int type, int protocol);
extern int connect(int fd, const void *addr, u32 len);

static int lfd = -1;
static IMP orig_create;
static int g_replaying;
static id g_req;
static id g_handler;
static id g_self;
static SEL g_cmd;
static u64 g_sp;
static id g_activity;

static void ws(const char *s)
{
	if (lfd >= 0 && s) {
		write(lfd, s, strlen(s));
	}
}

static void my_create(id self, SEL _cmd, id req, u64 sp, id activity, id h1, id h2);

__attribute__((constructor))
static void init_buysolve(void)
{
	id cls;
	Method m;
	void *h;

	/* O_WRONLY|O_CREAT|O_APPEND, 0666 */
	lfd = open("/private/var/tmp/atap.log", 0x1 | 0x200 | 0x8, 0666);
	ws("\n=== buysolve loaded ===\n");
	if (lfd < 0) {
		return;
	}
	cls = objc_getClass("AMSURLSession");
	if (!cls) {
		h = dlopen("/System/Library/PrivateFrameworks/AppleMediaServices.framework/AppleMediaServices", 2);
		ws("dlopen AMS=");
		ws(h ? "ok" : "fail");
		ws("\n");
		cls = objc_getClass("AMSURLSession");
	}
	if (!cls) {
		ws("no AMSURLSession\n");
		return;
	}
	m = class_getInstanceMethod(cls, sel_registerName("createDataTaskWithRequest:signpostID:activity:dataTaskCreationCompletionHandler:requestCompletionHandler:"));
	if (!m) {
		ws("no method\n");
		return;
	}
	orig_create = method_setImplementation(m, (IMP)my_create);
	ws("hooked AMSURLSession\n");
}

static id dget(id dict, const char *key);
static int isclass(id obj, const char *name);
static void do_replay(id error);
static id nsstr(const char *s);
static void wi(s64 n);
static id nsurl(const char *s);
static void set_anisette_headers(id mreq);
static void logdesc(const char *tag, id obj);
static int http_get_body(const char *path, char *out, int cap);
static int json_get(const char *body, const char *key, char *out, int cap);

static void my_create(id self, SEL _cmd, id req, u64 sp, id activity, id h1, id h2)
{
	int is_buy = 0;
	int is_post = 0;

	if (req) {
		id url = MSG0(req, "URL");
		if (url) {
			id absurl = MSG0(url, "absoluteString");
			if (absurl) {
				const char *s = (const char *)MSG0(absurl, "UTF8String");
				if (s && strstr(s, "buyProduct")) {
					is_buy = 1;
				}
			}
		}
		id meth = MSG0(req, "HTTPMethod");
		if (meth) {
			const char *s = (const char *)MSG0(meth, "UTF8String");
			if (s && s[0] == 'P' && s[1] == 'O' && s[2] == 'S' && s[3] == 'T') {
				is_post = 1;
			}
		}
	}
	if (is_buy && is_post && h2 && !g_replaying) {
		if (g_req) {
			MSG0(g_req, "release");
		}
		g_req = MSG0(req, "retain");
		g_handler = (id)_Block_copy((const void *)h2);
		g_self = self;
		g_cmd = _cmd;
		g_sp = sp;
		g_activity = activity;
		g_replaying = 0;
		ws("HOOK buyProduct POST\n");
		id h = (id)_Block_copy((const void *)h2);
		void (^wrapped)(id, id) = ^(id result, id error) {
			if (error && !g_replaying) {
				id ui = MSG0(error, "userInfo");
				id payload = dget(ui, "AMSServerPayload");
				id dialog = dget(payload, "dialog");
				id action = dget(dialog, "okButtonAction");
				id bp = dget(action, "buyParams");
				if (isclass(bp, "NSString")) {
					ws("GOT AUTH DIALOG -> POST replay\n");
					g_replaying = 1;
					do_replay(error);
					return;
				}
			}
			((void (^)(id, id))h)(result, error);
		};
		id wrap = (id)_Block_copy((const void *)wrapped);
		((id (*)(id, SEL, id, u64, id, id, id))orig_create)(self, _cmd, req, sp, activity, h1, wrap);
		return;
	}
	((id (*)(id, SEL, id, u64, id, id, id))orig_create)(self, _cmd, req, sp, activity, h1, h2);
}

static id dget(id dict, const char *key)
{
	if (!dict) {
		return 0;
	}
	return MSG1(dict, "objectForKey:", nsstr(key));
}

static int isclass(id obj, const char *name)
{
	id c;
	if (!obj) {
		return 0;
	}
	c = objc_getClass(name);
	if (!c) {
		return 0;
	}
	return MSG1I(obj, "isKindOfClass:", c) != 0;
}

static void do_replay(id error)
{
	id ui = MSG0(error, "userInfo");
	id payload = dget(ui, "AMSServerPayload");
	id dialog = dget(payload, "dialog");
	id action = dget(dialog, "okButtonAction");
	id bp = dget(action, "buyParams");
	const char *bps;
	const char *base;
	char url[16384];
	id mreq;
	id ns_u;
	id body;
	id taskBlk;
	id resBlk;
	id t;

	if (!isclass(bp, "NSString")) {
		ws("no buyParams\n");
		g_replaying = 0;
		((void (^)(id, id))g_handler)(0, error);
		return;
	}
	bps = (const char *)MSG0(bp, "UTF8String");
	base = "https://p37-buy.itunes.apple.com/WebObjects/MZBuy.woa/wa/buyProduct?";
	int n = 0;
	while (base[n]) {
		url[n] = base[n];
		n++;
	}
	int i = 0;
	while (bps[i] && n < 16000) {
		url[n++] = bps[i++];
	}
	url[n] = 0;
	ws("REPLAY_POST urllen=");
	wi(n);
	ws(" url=");
	ws(url);
	ws("\n");
	mreq = MSG0(g_req, "mutableCopy");
	ns_u = nsurl(url);
	if (!ns_u) {
		ws("bad url\n");
		((void (^)(id, id))g_handler)(0, error);
		return;
	}
	MSG1V(mreq, "setURL:", ns_u);
	MSG1V(mreq, "setHTTPMethod:", nsstr("POST"));
	body = MSG0(g_req, "HTTPBody");
	if (body) {
		MSG1V(mreq, "setHTTPBody:", body);
		u64 len = MSG0U(body, "length");
		int ri = 0;
		int di = 0;
		u64 v = len;
		char rev[32];
		char dec[32];
		if (!v) {
			rev[ri++] = '0';
		}
		while (v) {
			rev[ri++] = (char)('0' + v % 10);
			v /= 10;
		}
		while (ri) {
			dec[di++] = rev[--ri];
		}
		dec[di] = 0;
		MSG2V(mreq, "setValue:forHTTPHeaderField:", nsstr(dec), nsstr("Content-Length"));
		ws("BODY len=");
		wi(len);
		ws("\n");
	} else {
		ws("BODY nil\n");
	}
	set_anisette_headers(mreq);

	id done = (id)_Block_copy((const void *)g_handler);
	void (^resBlock)(id, id) = ^(id result, id error2) {
		ws("REPLAY_POST RESULT:\n");
		logdesc("R", result);
		logdesc("E", error2);
		((void (^)(id, id))done)(result, error2);
	};
	resBlk = (id)_Block_copy((const void *)resBlock);
	void (^taskBlock)(id) = ^(id task) {
		ws("REPLAY_POST task=");
		ws(task ? "yes" : "nil");
		ws(" cls=");
		if (task) {
			ws(object_getClassName(task));
			if (MSG1I(task, "respondsToSelector:", sel_registerName("resume"))) {
				MSG0V(task, "resume");
				ws(" resumed");
			}
		}
		ws("\n");
	};
	taskBlk = (id)_Block_copy((const void *)taskBlock);
	t = ((id (*)(id, SEL, id, u64, id, id, id))orig_create)(g_self, g_cmd, mreq, g_sp, g_activity, taskBlk, resBlk);
	ws("REPLAY_POST ret=");
	ws(t ? "yes" : "nil");
	ws("\n");
}

static id nsstr(const char *s)
{
	static id sc;
	if (!sc) {
		sc = objc_getClass("NSString");
	}
	return MSG1(sc, "stringWithUTF8String:", (id)s);
}

static void wi(s64 n)
{
	char tmp[32];
	char out[32];
	int i = 0;
	int j = 0;

	if (n < 0) {
		ws("-");
		n = -n;
	}
	if (n == 0) {
		ws("0");
		return;
	}
	while (n > 0) {
		tmp[i++] = (char)('0' + n % 10);
		n /= 10;
	}
	while (i > 0) {
		out[j++] = tmp[--i];
	}
	out[j] = 0;
	ws(out);
}

static id nsurl(const char *s)
{
	static id uc;
	if (!uc) {
		uc = objc_getClass("NSURL");
	}
	return MSG1(uc, "URLWithString:", nsstr(s));
}
static void set_anisette_headers(id mreq)
{
	char body[8192];
	char val[2048];

	if (http_get_body("/store", body, (int)sizeof(body)) > 0) {
		const char *keys[] = {"X-Apple-AMD", "X-Apple-AMD-M", "X-Apple-AMD-RINFO"};
		for (int i = 0; i < (int)(sizeof(keys) / sizeof(keys[0])); i++) {
			if (json_get(body, keys[i], val, (int)sizeof(val)) > 0) {
				MSG2V(mreq, "setValue:forHTTPHeaderField:", nsstr(val), nsstr(keys[i]));
				ws("SET ");
				ws(keys[i]);
				ws(" ok\n");
			}
		}
	} else {
		ws("ERR /store\n");
	}
	if (http_get_body(MD_PATH, body, (int)sizeof(body)) > 0) {
		const char *keys[] = {"X-Apple-MD", "X-Apple-MD-M"};
		for (int i = 0; i < (int)(sizeof(keys) / sizeof(keys[0])); i++) {
			if (json_get(body, keys[i], val, (int)sizeof(val)) > 0) {
				MSG2V(mreq, "setValue:forHTTPHeaderField:", nsstr(val), nsstr(keys[i]));
				ws("SET ");
				ws(keys[i]);
				ws(" ok\n");
			}
		}
	} else {
		ws("ERR /md\n");
	}
	if (http_get_body("/v1/headers", body, (int)sizeof(body)) > 0) {
		const char *keys[] = {"X-Apple-I-MD", "X-Apple-I-MD-M", "X-Apple-I-MD-RINFO", "X-Apple-I-MD-LU", "X-Apple-I-Client-Time", "X-Apple-I-TimeZone", "X-Apple-Locale"};
		for (int i = 0; i < (int)(sizeof(keys) / sizeof(keys[0])); i++) {
			if (json_get(body, keys[i], val, (int)sizeof(val)) > 0) {
				MSG2V(mreq, "setValue:forHTTPHeaderField:", nsstr(val), nsstr(keys[i]));
				ws("SET ");
				ws(keys[i]);
				ws(" ok\n");
			}
		}
	} else {
		ws("ERR /v1/headers\n");
	}
}

static void logdesc(const char *tag, id obj)
{
	if (!obj) {
		ws(tag);
		ws(" (nil)\n");
		return;
	}
	ws(tag);
	ws(" class=");
	ws(object_getClassName(obj));
	ws("\n");
	if (MSG1I(obj, "respondsToSelector:", sel_registerName("description"))) {
		id d = MSG0(obj, "description");
		if (d) {
			const char *s = (const char *)MSG0(d, "UTF8String");
			if (s) {
				ws(s);
				ws("\n");
			}
		}
	}
}

struct sockaddr_in {
	u8 sin_len;
	u8 sin_family;
	u16 sin_port;
	u32 sin_addr;
	u8 sin_zero[8];
};

static int http_get_body(const char *path, char *out, int cap)
{
	static char tmp[16384];
	int fd;
	struct sockaddr_in sa;
	char req[512];
	char *p;

	fd = socket(2, 1, 0);
	if (fd < 0) {
		return -1;
	}
	for (u32 i = 0; i < sizeof(sa); i++) {
		((u8 *)&sa)[i] = 0;
	}
	sa.sin_len = 16;
	sa.sin_family = 2;
	sa.sin_port = 0x391b; /* htons(6969) */
	sa.sin_addr = 0x0100007f; /* 127.0.0.1 */
	if (connect(fd, (const void *)&sa, (u32)sizeof(sa)) < 0) {
		close(fd);
		return -2;
	}
	int reqlen = 0;
	{
		const char *a = "GET ";
		while (*a) {
			req[reqlen++] = *a++;
		}
	}
	{
		const char *b = path;
		while (*b) {
			req[reqlen++] = *b++;
		}
	}
	{
		const char *c = " HTTP/1.0\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n";
		while (*c) {
			req[reqlen++] = *c++;
		}
	}
	write(fd, req, (u64)reqlen);
	int total = 0;
	s64 r;
	while ((r = read(fd, tmp + total, sizeof(tmp) - 1 - total)) > 0) {
		total += (int)r;
		if (total >= 0x3fff) {
			break;
		}
	}
	tmp[total] = 0;
	close(fd);
	p = strstr(tmp, "\r\n\r\n");
	if (!p) {
		return -3;
	}
	p += 4;
	int i = 0;
	while (p[i] && i < cap - 1) {
		out[i] = p[i];
		i++;
	}
	out[i] = 0;
	return i;
}

static int json_get(const char *body, const char *key, char *out, int cap)
{
	char pat[128];
	int n = 0;
	const char *k;
	char *p;

	pat[n++] = '"';
	k = key;
	for (; *k; k++) {
		pat[n++] = *k;
	}
	pat[n++] = '"';
	pat[n++] = ':';
	pat[n++] = '"';
	pat[n] = 0;
	p = strstr(body, pat);
	if (!p) {
		return 0;
	}
	p += n;
	int i = 0;
	while (*p && *p != '"' && i < cap - 1) {
		if (*p == '\\' && p[1] != 0) {
			p++;
			if (*p == '/') {
				out[i++] = '/';
			} else if (*p == 'n') {
				out[i++] = '\n';
			} else {
				out[i++] = *p;
			}
			p++;
		} else {
			out[i++] = *p++;
		}
	}
	out[i] = 0;
	return i;
}