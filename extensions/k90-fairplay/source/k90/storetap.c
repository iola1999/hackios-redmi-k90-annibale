/* libstoretap.dylib — lightweight AppStore NSURLSession observer (no SDK needed)
 * Logs resume/cancel/complete of NSURLSessionTask to /private/var/tmp/storetap.log and fd 2.
 *
 * Optional build-time fallback DSID for /md requests when no X-DSID header is
 * present: -DTAP_FALLBACK_DSID='"<your DSID>"'. The committed default is
 * empty; never commit a real Apple ID DSID.
 */
typedef signed char i8;
typedef unsigned char u8;
typedef unsigned int u32;
typedef unsigned long u64;
typedef long s64;
typedef void *id;
typedef void *SEL;
typedef void *Method;
typedef void *IMP;

extern id objc_getClass(const char *name);
extern id object_getClass(id obj);
extern SEL sel_registerName(const char *name);
extern Method class_getInstanceMethod(id cls, SEL sel);
extern IMP method_setImplementation(Method m, IMP imp);
extern id objc_msgSend(id self, SEL op, ...);
static void *g_msgSend;

extern int open(const char *path, int flags, int mode);
extern long write(int fd, const void *buf, u64 n);
extern int close(int fd);
extern int getpid(void);
extern long time(long *t);
extern int snprintf(char *buf, u64 n, const char *fmt, ...);
extern u64 strlen(const char *s);
extern void *memcpy(void *d, const void *s, u64 n);

#ifndef TAP_FALLBACK_DSID
#define TAP_FALLBACK_DSID ""
#endif

static int g_fd = -2;
static int g_cfd = -2;
static int g_logged = 0;
static void tap_try_ams(void);

extern char *getenv(const char *name);

/* On arm64e processes dyld hands out ptrauth-signed symbol/IMP pointers; our object is
   plain arm64, so strip the signature (xpaci) before indirect calls. */
static __attribute__((always_inline)) inline void *tap_strip(void *p)
{
	__asm__ volatile("xpaci %0" : "+r"(p));
	return p;
}

static int tap_fd(void)
{
	if (g_fd == -2) {
		const char *home = getenv("HOME");
		if (home && home[0] == '/') {
			char p[400];
			snprintf(p, sizeof(p), "%s/tmp/storetap.log", home);
			g_fd = open(p, 0x1 | 0x200 | 0x8, 0644);
		}
		if (g_fd < 0) {
			g_fd = open("/private/var/tmp/storetap.log", 0x1 | 0x200 | 0x8, 0644);
		}
	}
	return g_fd;
}

static int tap_cfd(void)
{
	if (g_cfd == -2) {
		g_cfd = open("/dev/console", 0x1 | 0x8, 0); /* O_WRONLY|O_APPEND */
	}
	return g_cfd;
}

static void tap_raw(const char *s, u64 len)
{
	int fd = tap_fd();
	if (fd >= 0) {
		write(fd, s, len);
	}
	int cfd = tap_cfd();
	if (cfd >= 0) {
		write(cfd, s, len);
	}
	write(2, s, len);
}

static void tap_log3(const char *a, const char *b, const char *c)
{
	char buf[2400];
	int n = snprintf(buf, sizeof(buf), "STAP[%d] %s%s%s\n", getpid(), a ? a : "", b ? b : "", c ? c : "");
	if (n > 0) {
		if ((u64)n > sizeof(buf)) {
			n = (int)sizeof(buf);
		}
		tap_raw(buf, (u64)n);
	}
}

static void tap_log4(const char *a, const char *b, const char *c, const char *d)
{
	char buf[2400];
	int n = snprintf(buf, sizeof(buf), "STAP[%d] %s%s%s%s\n", getpid(), a ? a : "", b ? b : "", c ? c : "", d ? d : "");
	if (n > 0) {
		if ((u64)n > sizeof(buf)) {
			n = (int)sizeof(buf);
		}
		tap_raw(buf, (u64)n);
	}
}

static const char *tap_utf8(id nsstr)
{
	if (!nsstr) {
		return "";
	}
	const char *p = ((const char *(*)(id, SEL))tap_strip(g_msgSend))(nsstr, sel_registerName("UTF8String"));
	return p ? p : "";
}

static const char *tap_task_url(id task)
{
	if (!task) {
		return "";
	}
	id req = ((id (*)(id, SEL))tap_strip(g_msgSend))(task, sel_registerName("originalRequest"));
	if (!req) {
		req = ((id (*)(id, SEL))tap_strip(g_msgSend))(task, sel_registerName("currentRequest"));
	}
	if (!req) {
		return "";
	}
	id url = ((id (*)(id, SEL))tap_strip(g_msgSend))(req, sel_registerName("URL"));
	if (!url) {
		return "";
	}
	id abs = ((id (*)(id, SEL))tap_strip(g_msgSend))(url, sel_registerName("absoluteString"));
	return tap_utf8(abs);
}

static int g_seen = 0;
static id g_task[128];
static int g_task_state[128];

static int tap_slot(id t)
{
	int i;
	for (i = 0; i < g_seen; i++) {
		if (g_task[i] == t) {
			return i;
		}
	}
	if (g_seen < 128) {
		g_task[g_seen] = t;
		g_task_state[g_seen] = 0;
		return g_seen++;
	}
	return -1;
}

static IMP orig_resume;
static id hook_resume(id self, SEL _cmd)
{
	tap_try_ams();
	const char *u = tap_task_url(self);
	tap_log3("resume ", u, "");
	(void)tap_slot(self);
	return ((id (*)(id, SEL))tap_strip(orig_resume))(self, _cmd);
}

static IMP orig_cancel;
static id hook_cancel(id self, SEL _cmd)
{
	const char *u = tap_task_url(self);
	tap_log3("cancel ", u, "");
	return ((id (*)(id, SEL))tap_strip(orig_cancel))(self, _cmd);
}

static IMP orig_state;
static s64 hook_state(id self, SEL _cmd)
{
	s64 st = ((s64 (*)(id, SEL))tap_strip(orig_state))(self, _cmd);
	int slot = tap_slot(self);
	if (slot >= 0 && g_task_state[slot] != (int)st) {
		g_task_state[slot] = (int)st;
		if (st == 3 || st == 2 || st == 4) {
			char extra[1600];
			const char *u = tap_task_url(self);
			s64 code = 0;
			id err = ((id (*)(id, SEL))tap_strip(g_msgSend))(self, sel_registerName("error"));
			id resp = ((id (*)(id, SEL))tap_strip(g_msgSend))(self, sel_registerName("response"));
			s64 status = -1;
			if (resp) {
				status = ((s64 (*)(id, SEL))tap_strip(g_msgSend))(resp, sel_registerName("statusCode"));
			}
			const char *edesc = "";
			if (err) {
				id d = ((id (*)(id, SEL))tap_strip(g_msgSend))(err, sel_registerName("localizedDescription"));
				edesc = tap_utf8(d);
			}
			snprintf(extra, sizeof(extra), " state=%ld http=%ld err=%s", (long)st, (long)status, edesc);
			tap_log3("state ", u, extra);
		}
	}
	return st;
}



static const void *tap_memmem_local(const void *h, const char *needle, u64 nlen)
{
	const char *s = (const char *)h;
	if (!s || !needle || nlen == 0) return 0;
	while (*s) {
		u64 i = 0;
		while (i < nlen && s[i] && s[i] == needle[i]) i++;
		if (i == nlen) return s;
		s++;
	}
	return 0;
}

static int tap_has(const char *s, const char *sub)
{
	if (!s || !sub) return 0;
	while (*s) {
		const char *a = s, *b = sub;
		while (*a && *b && *a == *b) { a++; b++; }
		if (!*b) return 1;
		s++;
	}
	return 0;
}

static void tap_req_hdr(const char *u, id req)
{
	if (!req || !u) return;
	tap_try_ams();
	if (!tap_has(u, "amp-api") && !tap_has(u, "sf-api-token") && !tap_has(u, "bag.itunes") && !tap_has(u, "gsa.apple")) return;
	id hd = ((id (*)(id, SEL))tap_strip(g_msgSend))(req, sel_registerName("allHTTPHeaderFields"));
	if (hd) {
		id d = ((id (*)(id, SEL))tap_strip(g_msgSend))(hd, sel_registerName("description"));
		const char *ds = tap_utf8(d);
		tap_log3("REQH ", u, "");
		tap_log3("     ", ds, "");
		id keys = ((id (*)(id, SEL))tap_strip(g_msgSend))(hd, sel_registerName("allKeys"));
		if (keys) {
			id kd = ((id (*)(id, SEL))tap_strip(g_msgSend))(keys, sel_registerName("description"));
			tap_log3("KEYS ", tap_utf8(kd), "");
		}
		if (tap_has(u, "sf-api-token")) {
			id keys2 = ((id (*)(id, SEL))tap_strip(g_msgSend))(hd, sel_registerName("allKeys"));
			if (keys2) {
				u64 kc = ((u64 (*)(id, SEL))tap_strip(g_msgSend))(keys2, sel_registerName("count"));
				for (u64 ai = 0; ai < kc && ai < 40; ai++) {
					id kk = ((id (*)(id, SEL, u64))tap_strip(g_msgSend))(keys2, sel_registerName("objectAtIndex:"), ai);
					const char *kss = tap_utf8(kk);
					if (!kss || tap_has(kss, "Cookie")) continue;
					id vv = ((id (*)(id, SEL, id))tap_strip(g_msgSend))(hd, sel_registerName("objectForKey:"), kk);
					const char *vss = tap_utf8(vv);
					tap_log4("AHDR ", kss, "=", vss);
				}
			}
		}
	}
	id meth = ((id (*)(id, SEL))tap_strip(g_msgSend))(req, sel_registerName("HTTPMethod"));
	if (meth) tap_log3("METH ", tap_utf8(meth), "");
	id body = ((id (*)(id, SEL))tap_strip(g_msgSend))(req, sel_registerName("HTTPBody"));
	{
		u64 bl = body ? ((u64 (*)(id, SEL))tap_strip(g_msgSend))(body, sel_registerName("length")) : 0;
		char bb[64];
		snprintf(bb, sizeof(bb), " bodylen=%lu", (unsigned long)bl);
		tap_log3("BLEN ", bb, "");
	}
}

static IMP orig_response, orig_error;
static id hook_response(id self, SEL _cmd)
{
	id r = ((id (*)(id, SEL))tap_strip(orig_response))(self, _cmd);
	if (r) {
		s64 code = ((s64 (*)(id, SEL))tap_strip(g_msgSend))(r, sel_registerName("statusCode"));
		char b[64];
		snprintf(b, sizeof(b), " http=%ld", (long)code);
		tap_log3("RSP ", tap_task_url(self), b);
		id hd = ((id (*)(id, SEL))tap_strip(g_msgSend))(r, sel_registerName("allHeaderFields"));
		if (hd) {
			id d = ((id (*)(id, SEL))tap_strip(g_msgSend))(hd, sel_registerName("description"));
			tap_log3("     ", tap_utf8(d), "");
		}
	}
	return r;
}
static id hook_error(id self, SEL _cmd)
{
	id e = ((id (*)(id, SEL))tap_strip(orig_error))(self, _cmd);
	if (e) {
		id d = ((id (*)(id, SEL))tap_strip(g_msgSend))(e, sel_registerName("localizedDescription"));
		tap_log3("ERR ", tap_task_url(self), tap_utf8(d));
	}
	return e;
}


typedef unsigned short u16;
typedef int BOOL_T;
extern int socket(int domain, int type, int protocol);
extern int connect(int fd, const void *addr, unsigned int len);
extern long read(int fd, void *buf, unsigned long len);
struct tap_sockaddr_in { u8 sin_len; u8 sin_family; u16 sin_port; u8 sin_addr[4]; char zero[8]; };

static id tap_nsstr(const char *s)
{
	return ((id (*)(id, SEL, const char *))tap_strip(g_msgSend))(
	    objc_getClass("NSString"), sel_registerName("stringWithUTF8String:"), s ? s : "");
}

static int tap_find_json_str(const char *body, const char *keyq, char *out, u64 cap)
{
	const char *p = body;
	u64 klen = strlen(keyq);
	while ((p = (const char *)tap_memmem_local(p, keyq, klen)) != 0) {
		p += klen;
		while (*p == ' ' || *p == '\t') p++;
		if (*p != '"') continue;
		p++;
		u64 n = 0;
		while (*p && *p != '"' && n + 1 < cap) {
			if (*p == '\\' && p[1]) { p++; }
			out[n++] = *p++;
		}
		out[n] = 0;
		return (int)n;
	}
	return 0;
}


static int tap_http_get(const char *pathq, char *body_out, u64 cap, int *status_out)
{
	*status_out = 0;
	body_out[0] = 0;
	int fd = socket(2, 1, 0);
	if (fd < 0) return 0;
	struct tap_sockaddr_in sa;
	for (u64 i = 0; i < sizeof(sa); i++) ((char *)&sa)[i] = 0;
	sa.sin_len = sizeof(sa);
	sa.sin_family = 2;
	sa.sin_port = (u16)(((6969 & 0xff) << 8) | ((6969 >> 8) & 0xff));
	sa.sin_addr[0] = 127; sa.sin_addr[1] = 0; sa.sin_addr[2] = 0; sa.sin_addr[3] = 1;
	if (connect(fd, &sa, sizeof(sa)) != 0) { close(fd); return 0; }
	char reqbuf[256];
	int n = snprintf(reqbuf, sizeof(reqbuf), "GET %s HTTP/1.0\r\nHost: 127.0.0.1\r\n\r\n", pathq);
	write(fd, reqbuf, (unsigned long)n);
	char buf[6144];
	long total = 0;
	for (int i = 0; i < 8; i++) {
		if (total >= (long)sizeof(buf) - 1) break;
		long r = read(fd, buf + total, (u64)(sizeof(buf) - 1 - total));
		if (r <= 0) break;
		total += r;
	}
	close(fd);
	if (total <= 0) return 0;
	buf[total] = 0;
	if (tap_has(buf, " 200 ")) *status_out = 200;
	else if (tap_has(buf, " 404 ")) *status_out = 404;
	else if (tap_has(buf, " 500 ")) *status_out = 500;
	const char *body = (const char *)tap_memmem_local(buf, "\r\n\r\n", 4);
	if (!body) return 0;
	body += 4;
	u64 blen = strlen(body);
	if (blen >= cap) blen = cap - 1;
	for (u64 i = 0; i < blen; i++) body_out[i] = body[i];
	body_out[blen] = 0;
	return 1;
}

static int tap_http_get_md(const char *dsid, char *md_out, u64 md_cap, char *mdm_out, u64 mdm_cap, int *status_out)
{
	md_out[0] = 0; mdm_out[0] = 0;
	char pathq[128];
	snprintf(pathq, sizeof(pathq), "/md?dsid=%s", dsid);
	char body[4096];
	if (!tap_http_get(pathq, body, sizeof(body), status_out)) return 0;
	int a = tap_find_json_str(body, "\"X-Apple-MD\":", md_out, md_cap);
	int b = tap_find_json_str(body, "\"X-Apple-MD-M\":", mdm_out, mdm_cap);
	return (a > 0 && b > 0) ? 1 : 0;
}

static void tap_maybe_inject_md(id req, const char *u)
{
	if (!req || !u) return;
	if (!tap_has(u, "sf-api-token") && !tap_has(u, "amp-api")) return;
	id mutCls = objc_getClass("NSMutableURLRequest");
	if (!mutCls) return;
	BOOL_T isMut = ((BOOL_T (*)(id, SEL, id))tap_strip(g_msgSend))(req, sel_registerName("isKindOfClass:"), mutCls);
	if (!isMut) {
		tap_log3("MDINJ skip-immutable ", u, "");
		return;
	}
	id ex = ((id (*)(id, SEL, id))tap_strip(g_msgSend))(req, sel_registerName("valueForHTTPHeaderField:"), tap_nsstr("X-Apple-MD"));
	if (ex && tap_utf8(ex)[0]) {
		tap_log3("MDINJ already ", tap_utf8(ex), "");
		return;
	}
	char dsid[32] = TAP_FALLBACK_DSID;
	u64 dl = strlen(dsid);
	id ds = ((id (*)(id, SEL, id))tap_strip(g_msgSend))(req, sel_registerName("valueForHTTPHeaderField:"), tap_nsstr("X-DSID"));
	if (ds) {
		const char *dss = tap_utf8(ds);
		if (dss && dss[0]) {
			int ok = 1; u64 i = 0;
			for (; dss[i] && i < sizeof(dsid) - 1; i++) {
				if (dss[i] < '0' || dss[i] > '9') { ok = 0; break; }
				dsid[i] = dss[i];
			}
			if (ok && i > 0) { dsid[i] = 0; dl = i; } else { dl = strlen(dsid); }
		}
	}
	(void)dl;
	if (!dsid[0]) {
		tap_log3("MDINJ no-dsid", u, "");
		return;
	}
	char md[512], mdm[512]; int st = 0;
	int ok = tap_http_get_md(dsid, md, sizeof(md), mdm, sizeof(mdm), &st);
	char lb[200];
	snprintf(lb, sizeof(lb), " dsid=%s st=%d ok=%d mdlen=%lu mdn=%lu", dsid, st, ok, (unsigned long)strlen(md), (unsigned long)strlen(mdm));
	tap_log3("MDINJ ", lb, "");
	if (ok) {
		((void (*)(id, SEL, id, id))tap_strip(g_msgSend))(req, sel_registerName("setValue:forHTTPHeaderField:"), tap_nsstr(mdm), tap_nsstr("X-Apple-MD-M"));
		((void (*)(id, SEL, id, id))tap_strip(g_msgSend))(req, sel_registerName("setValue:forHTTPHeaderField:"), tap_nsstr(md), tap_nsstr("X-Apple-MD"));
		tap_log3("MDINJ set ok", "", "");
	}
	if (tap_has(u, "sf-api-token")) {
		char body2[4096]; int st2 = 0; char lu[256]; lu[0] = 0;
		if (tap_http_get("/", body2, sizeof(body2), &st2)) {
			int l = tap_find_json_str(body2, "\"X-Apple-I-MD-LU\":", lu, sizeof(lu));
			if (l > 0) {
				((void (*)(id, SEL, id, id))tap_strip(g_msgSend))(req, sel_registerName("setValue:forHTTPHeaderField:"), tap_nsstr(lu), tap_nsstr("X-Apple-I-MD-LU"));
			}
			char lb2[160];
			snprintf(lb2, sizeof(lb2), " st=%d lulen=%d", st2, (int)strlen(lu));
			tap_log3("LUINJ ", lb2, "");
		}
		/* v17: X-Apple-Client-Application on sf-api-token causes 401 verificationFailure. Remove if present. */
		id ccv = ((id (*)(id, SEL, id))tap_strip(g_msgSend))(req, sel_registerName("valueForHTTPHeaderField:"), tap_nsstr("X-Apple-Client-Application"));
		if (ccv && tap_utf8(ccv)[0]) {
			((void (*)(id, SEL, id, id))tap_strip(g_msgSend))(req, sel_registerName("setValue:forHTTPHeaderField:"), (id)0, tap_nsstr("X-Apple-Client-Application"));
			tap_log3("CCRM ", tap_utf8(ccv), "");
		}
	}
}

static IMP orig_dt_req_cb, orig_dt_req, orig_dt_url_cb, orig_dt_url, orig_dl_req, orig_dl_req_cb;

static void tap_req(const char *what, id req)
{
	const char *u = "";
	if (req) {
		id url = ((id (*)(id, SEL))tap_strip(g_msgSend))(req, sel_registerName("URL"));
		if (url) {
			u = tap_utf8(((id (*)(id, SEL))tap_strip(g_msgSend))(url, sel_registerName("absoluteString")));
		}
	}
	tap_maybe_inject_md(req, u);
	tap_log3("mk ", what, " ");
	tap_raw(u, strlen(u));
	tap_raw("\n", 1);
	tap_req_hdr(u, req);
}

static id hook_dt_req_cb(id self, SEL _cmd, id req, id cb)
{
	tap_req("dataTaskWithRequest:completionHandler:", req);
	return ((id (*)(id, SEL, id, id))tap_strip(orig_dt_req_cb))(self, _cmd, req, cb);
}
static id hook_dt_req(id self, SEL _cmd, id req)
{
	tap_req("dataTaskWithRequest:", req);
	return ((id (*)(id, SEL, id))tap_strip(orig_dt_req))(self, _cmd, req);
}
static id hook_dt_url_cb(id self, SEL _cmd, id url, id cb)
{
	tap_req("dataTaskWithURL:completionHandler:", url);
	return ((id (*)(id, SEL, id, id))tap_strip(orig_dt_url_cb))(self, _cmd, url, cb);
}
static id hook_dt_url(id self, SEL _cmd, id url)
{
	tap_req("dataTaskWithURL:", url);
	return ((id (*)(id, SEL, id))tap_strip(orig_dt_url))(self, _cmd, url);
}
static id hook_dl_req(id self, SEL _cmd, id req)
{
	tap_req("downloadTaskWithRequest:", req);
	return ((id (*)(id, SEL, id))tap_strip(orig_dl_req))(self, _cmd, req);
}
static id hook_dl_req_cb(id self, SEL _cmd, id req, id cb)
{
	tap_req("downloadTaskWithRequest:completionHandler:", req);
	return ((id (*)(id, SEL, id, id))tap_strip(orig_dl_req_cb))(self, _cmd, req, cb);
}

static IMP orig_ams_hdrs;
static int g_ams_tried = 0;
static id hook_ams_hdrs(id self, SEL _cmd, id req, id account, long type)
{
	id r = ((id (*)(id, SEL, id, id, long))tap_strip(orig_ams_hdrs))(self, _cmd, req, account, type);
	char tb[48];
	snprintf(tb, sizeof(tb), " type=%ld", type);
	const char *ks = "nil";
	if (r) {
		id d = ((id (*)(id, SEL))tap_strip(g_msgSend))(r, sel_registerName("allKeys"));
		if (d) {
			id ds = ((id (*)(id, SEL))tap_strip(g_msgSend))(d, sel_registerName("description"));
			ks = tap_utf8(ds);
		}
	}
	tap_log3("AMSHDR", tb, " ");
	tap_log3("AMSHDRK", ks, "");
	return r;
}
static void tap_try_ams(void)
{
	if (g_ams_tried) return;
	id cls = objc_getClass("AMSAnisette");
	if (!cls) return;
	g_ams_tried = 1;
	id meta = object_getClass(cls);
	Method m = class_getInstanceMethod(meta, sel_registerName("_headersForRequest:account:type:"));
	if (m) {
		orig_ams_hdrs = method_setImplementation(m, (IMP)hook_ams_hdrs);
		tap_log3("HOOK AMSAnisette hdrs ok", "", "");
	} else {
		tap_log3("HOOK AMSAnisette hdrs MISSING", "", "");
	}
}

static void tap_hook(id cls, const char *sel, IMP imp, IMP *origp)
{
	Method m;
	if (!cls) { tap_log3("noclass ", sel, ""); return; }
	m = class_getInstanceMethod(cls, sel_registerName(sel));
	if (m) { *origp = method_setImplementation(m, imp); }
	tap_log3("hook ", sel, m ? " ok" : " MISSING");
}


/* ===== v15: sapd Mescal sign proxy: listen 127.0.0.1:8099 -> forward to Mac relay ===== */
extern int bind(int fd, const void *addr, unsigned int len);
extern int listen(int fd, int backlog);
extern int accept(int fd, void *addr, unsigned int *lenp);
extern int setsockopt(int fd, int level, int optname, const void *optval, unsigned int optlen);
extern int pthread_create(u64 *thread, const void *attr, void *(*start)(void *), void *arg);
extern int pthread_detach(u64 thread);
extern int usleep(unsigned int usec);

#define SAP_MAC_A 192
#define SAP_MAC_B 168
#define SAP_MAC_C 2
#define SAP_MAC_D 132
#define SAP_MAC_PORT 18099

static u8 g_sap_req[262144];
static u8 g_sap_rsp[262144];

static int tap_lc(int ch) { return (ch >= 'A' && ch <= 'Z') ? ch + 32 : ch; }
static int tap_hdr_match(const u8 *p, const char *lit) {
	int i = 0;
	while (lit[i]) {
		if (tap_lc((int)p[i]) != tap_lc((int)lit[i])) return 0;
		i++;
	}
	return 1;
}

static void tap_sap_handle(int c)
{
	u64 got = 0, total = 0;
	int have_hdr = 0;
	long clen = -1;
	while (got < sizeof(g_sap_req) - 1) {
		long r = read(c, g_sap_req + got, 4096);
		if (r <= 0) break;
		got += (u64)r;
		if (!have_hdr) {
			for (u64 i = 0; i + 4 <= got; i++) {
				if (g_sap_req[i] == '\r' && g_sap_req[i+1] == '\n' && g_sap_req[i+2] == '\r' && g_sap_req[i+3] == '\n') {
					have_hdr = 1;
					total = i + 4;
					for (u64 j = 0; j < i; j++) {
						if (j + 15 <= i && tap_hdr_match(g_sap_req + j, "content-length:")) {
							u64 k = j + 15;
							while (k < i && (g_sap_req[k] == ' ' || g_sap_req[k] == '\t')) k++;
							long v = 0; int any = 0;
							while (k < i && g_sap_req[k] >= '0' && g_sap_req[k] <= '9') { v = v * 10 + (g_sap_req[k] - '0'); k++; any = 1; }
							if (any) clen = v;
							break;
						}
					}
					if (clen < 0) clen = 0;
					total += (u64)clen;
					break;
				}
			}
		}
		if (have_hdr && got >= total) break;
	}
	if (!have_hdr) { tap_log3("SAPD badreq got=", "", ""); return; }
	if (got < total) total = got;
	int fd = socket(2, 1, 0);
	if (fd < 0) { tap_log3("SAPD sockfail", "", ""); return; }
	struct tap_sockaddr_in sa;
	for (u64 i = 0; i < sizeof(sa); i++) ((char *)&sa)[i] = 0;
	sa.sin_len = sizeof(sa);
	sa.sin_family = 2;
	sa.sin_port = (u16)(((SAP_MAC_PORT & 0xff) << 8) | ((SAP_MAC_PORT >> 8) & 0xff));
	sa.sin_addr[0] = SAP_MAC_A; sa.sin_addr[1] = SAP_MAC_B; sa.sin_addr[2] = SAP_MAC_C; sa.sin_addr[3] = SAP_MAC_D;
	if (connect(fd, &sa, sizeof(sa)) != 0) {
		close(fd);
		tap_log3("SAPD connect-mac-fail", "", "");
		return;
	}
	u64 sent = 0;
	while (sent < total) {
		long w = write(fd, g_sap_req + sent, total - sent);
		if (w <= 0) break;
		sent += (u64)w;
	}
	long rtot = 0;
	for (int i = 0; i < 64; i++) {
		if ((u64)rtot >= sizeof(g_sap_rsp)) break;
		long r = read(fd, g_sap_rsp + rtot, (u64)(sizeof(g_sap_rsp) - (u64)rtot));
		if (r <= 0) break;
		rtot += r;
	}
	close(fd);
	char lb[128];
	snprintf(lb, sizeof(lb), " req=%lu rsp=%ld", (unsigned long)sent, rtot);
	tap_log3("SAPD relay", lb, "");
	if (rtot > 0) {
		long ws = 0;
		while (ws < rtot) {
			long w = write(c, g_sap_rsp + ws, (u64)(rtot - ws));
			if (w <= 0) break;
			ws += w;
		}
	}
}

static void *tap_sapd_main(void *arg)
{
	(void)arg;
	int lfd = socket(2, 1, 0);
	if (lfd < 0) return 0;
	int one = 1;
	setsockopt(lfd, 0xffff, 0x0004, &one, 4);
	struct tap_sockaddr_in sa;
	for (u64 i = 0; i < sizeof(sa); i++) ((char *)&sa)[i] = 0;
	sa.sin_len = sizeof(sa);
	sa.sin_family = 2;
	sa.sin_port = (u16)(((8099 & 0xff) << 8) | ((8099 >> 8) & 0xff));
	sa.sin_addr[0] = 127; sa.sin_addr[1] = 0; sa.sin_addr[2] = 0; sa.sin_addr[3] = 1;
	if (bind(lfd, &sa, sizeof(sa)) != 0) {
		tap_log3("SAPD bind8099 failed", "", "");
		return 0;
	}
	if (listen(lfd, 16) != 0) { tap_log3("SAPD listen failed", "", ""); return 0; }
	tap_log3("SAPD proxy up 127.0.0.1:8099 -> mac ", "", "");
	for (;;) {
		int c = accept(lfd, 0, 0);
		if (c < 0) { usleep(50000); continue; }
		tap_sap_handle(c);
		close(c);
	}
	return 0;
}

static void tap_start_sapd(void)
{
	u64 tid = 0;
	/* v18: an on-device sapd owns 127.0.0.1:8099; do not proxy to the Mac relay. */
	int sp = open("/annibale/redwood/sapd/sapd", 0, 0);
	if (sp >= 0) {
		close(sp);
		tap_log3("SAPD local sapd present, proxy off", "", "");
		return;
	}
	if (pthread_create(&tid, 0, tap_sapd_main, 0) == 0) {
		pthread_detach(tid);
		tap_log3("SAPD thread started", "", "");
	} else {
		tap_log3("SAPD thread failed", "", "");
	}
}

__attribute__((constructor)) static void storetap_init(void)
{
	tap_try_ams();
	g_msgSend = (void *)&objc_msgSend;
	id scls = objc_getClass("NSURLSession");
	tap_hook(scls, "dataTaskWithRequest:completionHandler:", (IMP)hook_dt_req_cb, &orig_dt_req_cb);
	tap_hook(scls, "dataTaskWithRequest:", (IMP)hook_dt_req, &orig_dt_req);
	tap_hook(scls, "dataTaskWithURL:completionHandler:", (IMP)hook_dt_url_cb, &orig_dt_url_cb);
	tap_hook(scls, "dataTaskWithURL:", (IMP)hook_dt_url, &orig_dt_url);
	tap_hook(scls, "downloadTaskWithRequest:", (IMP)hook_dl_req, &orig_dl_req);
	tap_hook(scls, "downloadTaskWithRequest:completionHandler:", (IMP)hook_dl_req_cb, &orig_dl_req_cb);
	id cls = objc_getClass("NSURLSessionTask");
	if (cls) {
		Method m;
		m = class_getInstanceMethod(cls, sel_registerName("resume"));
		if (m) {
			orig_resume = method_setImplementation(m, (IMP)hook_resume);
		}
		m = class_getInstanceMethod(cls, sel_registerName("cancel"));
		if (m) {
			orig_cancel = method_setImplementation(m, (IMP)hook_cancel);
		}
		m = class_getInstanceMethod(cls, sel_registerName("state"));
		if (m) {
			orig_state = method_setImplementation(m, (IMP)hook_state);
		}
		m = class_getInstanceMethod(cls, sel_registerName("response"));
		if (m) orig_response = method_setImplementation(m, (IMP)hook_response);
		m = class_getInstanceMethod(cls, sel_registerName("error"));
		if (m) orig_error = method_setImplementation(m, (IMP)hook_error);
	}
	tap_start_sapd();
	tap_log3("init cls=", cls ? "ok" : "missing", "");
	g_logged = 1;
	(void)g_logged;
}