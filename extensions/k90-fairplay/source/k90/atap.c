/* libatap.dylib v7 - observer + auto-confirm replay for appstored buyProduct authorization dialog */
typedef signed char i8; typedef unsigned char u8; typedef unsigned int u32; typedef unsigned long u64; typedef long s64;
typedef void *id; typedef void *SEL; typedef void *Method; typedef void *IMP;
extern id objc_getClass(const char *name);
extern SEL sel_registerName(const char *name);
extern Method class_getInstanceMethod(id cls, SEL sel);
extern IMP method_setImplementation(Method m, IMP imp);
extern id objc_msgSend(id self, SEL op, ...);
static void *g_m;
extern int open(const char *, int, int); extern long write(int, const void *, u64); extern int close(int);
extern int getpid(void); extern int snprintf(char *, u64, const char *, ...); extern u64 strlen(const char *); extern char *getenv(const char *);
extern void *_Block_copy(const void *); extern char *strdup(const char *);
static int g_fd = -2;
static __attribute__((always_inline)) inline void *st(void *p){ __asm__ volatile("xpaci %0" : "+r"(p)); return p; }
static int lfd(void){ if(g_fd==-2){ g_fd=open("/private/var/tmp/atap.log",0x1|0x200|0x8,0644);} return g_fd; }
static void lg4(const char *a, const char *b, const char *c, const char *d){
 char buf[2500]; int n=snprintf(buf,sizeof(buf),"ATAP[%d] %s%s%s%s\n",getpid(),a?a:"",b?b:"",c?c:"",d?d:"");
 if(n>0){ if((u64)n>sizeof(buf)) n=sizeof(buf); int f=lfd(); if(f>=0) write(f,buf,(u64)n); write(2,buf,(u64)n);} }
static const char *u8s(id s){ if(!s) return ""; const char *p=((const char *(*)(id,SEL))st(g_m))(s,sel_registerName("UTF8String")); return p?p:""; }
static const char *requrl(id req){ if(!req) return ""; id x=((id(*)(id,SEL))st(g_m))(req,sel_registerName("URL")); if(!x) return ""; return u8s(((id(*)(id,SEL))st(g_m))(x,sel_registerName("absoluteString"))); }
static int has(const char*s,const char*sub){ if(!s||!sub) return 0; while(*s){const char*a=s,*b=sub; while(*a&&*b&&*a==*b){a++;b++;} if(!*b) return 1; s++;} return 0; }
static int responds(id o, const char *sel){ if(!o) return 0; return ((char(*)(id,SEL,id))st(g_m))(o,sel_registerName("respondsToSelector:"),sel_registerName(sel))?1:0; }
static id str_c(const char *s){ if(!s) return 0; return ((id(*)(id,SEL,const char*))st(g_m))(objc_getClass("NSString"),sel_registerName("stringWithUTF8String:"),s); }
static id dget(id dict, const char *key){
 if(!dict || !responds(dict,"objectForKey:")) return 0;
 id k=str_c(key); if(!k) return 0;
 return ((id(*)(id,SEL,id))st(g_m))(dict,sel_registerName("objectForKey:"),k);
}
static int is_str(id o){ return o && ((char(*)(id,SEL,id))st(g_m))(o,sel_registerName("isKindOfClass:"),objc_getClass("NSString")); }
static void dump_buy_req(id req){
 id hd=((id(*)(id,SEL))st(g_m))(req,sel_registerName("allHTTPHeaderFields"));
 if(hd){ id d=((id(*)(id,SEL))st(g_m))(hd,sel_registerName("description")); const char *s=u8s(d);
  int f=open("/private/var/tmp/atap_buy_hdr.txt",0x1|0x200|0x8,0644); if(f>=0){ if(s) write(f,s,strlen(s)); write(f,"\n",1); close(f);} }
 id body=((id(*)(id,SEL))st(g_m))(req,sel_registerName("HTTPBody"));
 if(body){ u64 bl=((u64(*)(id,SEL))st(g_m))(body,sel_registerName("length")); const void *bp=((const void*(*)(id,SEL))st(g_m))(body,sel_registerName("bytes"));
  if(bp && bl>0){ int f=open("/private/var/tmp/atap_buy_body.bin",0x1|0x200|0x8,0644); if(f>=0){ write(f,bp,bl); close(f);} } }
}
static void log_req(const char *tag, id req){
 const char *u=requrl(req);
 if(!u[0]) return;
 lg4(tag," ",u,"");
 if(!has(u,"buy.itunes")&&!has(u,"MZFinance")&&!has(u,"MZBuy")&&!has(u,"downloaddispatch")&&!has(u,"offers/device")&&!has(u,"purchase")&&!has(u,"volumeStore")&&!has(u,"1.0/api")) return;
 id meth=((id(*)(id,SEL))st(g_m))(req,sel_registerName("HTTPMethod")); const char *ms=meth?u8s(meth):"";
 id body=((id(*)(id,SEL))st(g_m))(req,sel_registerName("HTTPBody")); u64 bl=body?((u64(*)(id,SEL))st(g_m))(body,sel_registerName("length")):0;
 char b[96]; snprintf(b,sizeof(b)," %s len=%lu",ms,(unsigned long)bl);
 lg4("  REQ ",b,"","");
 if(body&&bl>0){ char pb[520]; u64 n=bl<450?bl:450; const u8*pp=(const u8*)((const void*(*)(id,SEL))st(g_m))(body,sel_registerName("bytes")); u64 j=0; for(u64 i=0;i<n&&j<510;i++){u8 c=pp[i]; pb[j++]=(c>=32&&c<127)?(char)c:'.';} pb[j]=0; lg4("  BODY ",pb,"",""); }
 id hd=((id(*)(id,SEL))st(g_m))(req,sel_registerName("allHTTPHeaderFields"));
 if(hd){ id d=((id(*)(id,SEL))st(g_m))(hd,sel_registerName("description")); lg4("  HDR ",u8s(d),"",""); }
 if(has(u,"MZBuy.woa/wa/buyProduct")) dump_buy_req(req);
}
static void log_result(id result, id error, const char *u){
 char b[300]; b[0]=0;
 if(error){ id d=((id(*)(id,SEL))st(g_m))(error,sel_registerName("localizedDescription")); id dom=((id(*)(id,SEL))st(g_m))(error,sel_registerName("domain")); s64 code=((s64(*)(id,SEL))st(g_m))(error,sel_registerName("code")); char b2[1800]; b2[0]=0; id ui=((id(*)(id,SEL))st(g_m))(error,sel_registerName("userInfo")); if(ui){ id ud=((id(*)(id,SEL))st(g_m))(ui,sel_registerName("description")); const char*us=u8s(ud); if(us&&us[0]){ snprintf(b2,sizeof(b2)," UI=%s",us);} } { int pf=open("/private/var/tmp/atap_payload.log",0x1|0x200|0x8,0644); if(pf>=0){ char hd[160]; int hn=snprintf(hd,sizeof(hd),"=== err code=%ld desc=%s ===\n",(long)code,u8s(d)); if(hn>0) write(pf,hd,(u64)hn); if(ui){ id ud=((id(*)(id,SEL))st(g_m))(ui,sel_registerName("description")); const char*us2=u8s(ud); if(us2) write(pf,us2,strlen(us2)); } write(pf,"\n",1); close(pf);} } snprintf(b,sizeof(b)," ERR dom=%s code=%ld desc=%s%s",u8s(dom),(long)code,u8s(d),b2); lg4("AMSRES ",u,"",b); }
 if(result){
  s64 status=-1; u64 dl=0; char body[700]; body[0]=0;
  SEL rsel=sel_registerName("response"); SEL dsel=sel_registerName("data");
  id resp=0, data=0;
  if(((char(*)(id,SEL,id))st(g_m))(result,sel_registerName("respondsToSelector:"),rsel)) resp=((id(*)(id,SEL))st(g_m))(result,rsel);
  if(resp && ((char(*)(id,SEL,id))st(g_m))(resp,sel_registerName("respondsToSelector:"),sel_registerName("statusCode"))) status=((s64(*)(id,SEL))st(g_m))(resp,sel_registerName("statusCode"));
  if(((char(*)(id,SEL,id))st(g_m))(result,sel_registerName("respondsToSelector:"),dsel)) data=((id(*)(id,SEL))st(g_m))(result,dsel);
  if(data){ dl=((u64(*)(id,SEL))st(g_m))(data,sel_registerName("length"));
   if(status!=200 || dl<20000){ u64 n=dl<650?dl:650; const u8 *p=(const u8*)((const void*(*)(id,SEL))st(g_m))(data,sel_registerName("bytes"));
    u64 j=0; for(u64 i=0;i<n && j<640;i++){ u8 c=p[i]; body[j++]=(c>=32&&c<127)?(char)c:'.'; } body[j]=0; }
  }
  char hdr[128]; snprintf(hdr,sizeof(hdr)," http=%ld dlen=%lu",(long)status,(unsigned long)dl);
  lg4("AMSRES ",u,hdr,body);
 }
}
/* ---- v7: replay okButtonAction.buyParams on authorization dialog ---- */
static id (*orig_sess_create)(id, SEL, id, unsigned long long, id, id, id);
static id g_rp_req=0, g_rp_done=0, g_rp_self=0;
static int g_rp_seq=0;
static char g_rp_url[4096];
static void rp_log(const char *a, const char *b){ lg4("REPLAY ",a,b?b:"",""); }

static void *find_rw_base(void){
 id rcls = objc_getClass("RWDDNoRedirectDelegate");
 if(!rcls) return 0;
 u64 p=(u64)rcls;
 for(u64 off=0; off<=0x200000ULL; off+=0x1000ULL){
  u64 q=(p & ~0xFFFULL)-off;
  if(q<0x100000000ULL) break;
  volatile u32 *hdr=(volatile u32*)q;
  if(hdr[0]==0xfeedfacfU && hdr[3]==6U) return (void*)q;
 }
 return 0;
}
static void apply_hdr(id mreq, id dict, const char *key){
 if(!dict || !responds(dict,"objectForKey:")) return;
 id k=str_c(key); if(!k) return;
 id v=dget(dict,key);
 if(is_str(v)){ const char *vs=u8s(v); if(vs&&vs[0]) ((void(*)(id,SEL,id,id))st(g_m))(mreq,sel_registerName("setValue:forHTTPHeaderField:"),v,k); }
}
static void refresh_anisette(id mreq){
 void *base=find_rw_base();
 if(!base){ rp_log("no_redwood_base",""); return; }
 char b[160]; snprintf(b,sizeof(b)," rw_base=%p",base); rp_log("refresh",b);
 id (*f_root)(int)=(id(*)(int))(void*)((u64)base+0x10204ULL);
 id root=f_root(0);
 if(root){ apply_hdr(mreq,root,"X-Apple-I-MD"); apply_hdr(mreq,root,"X-Apple-I-MD-M"); apply_hdr(mreq,root,"X-Apple-I-MD-RINFO"); apply_hdr(mreq,root,"X-Apple-I-MD-LU"); apply_hdr(mreq,root,"X-Apple-I-Client-Time"); apply_hdr(mreq,root,"X-Apple-I-TimeZone"); rp_log("root_ok",""); } else rp_log("root_nil","");
 id (*f_amd)(void)=(id(*)(void))(void*)((u64)base+0x26510ULL);
 id amd=f_amd();
 if(amd){ apply_hdr(mreq,amd,"X-Apple-AMD"); apply_hdr(mreq,amd,"X-Apple-AMD-M"); rp_log("amd_ok",""); } else rp_log("amd_nil","");
 id store=0, acct=0;
 id accCls=objc_getClass("ACAccountStore");
 if(accCls && responds((id)accCls,"ams_sharedAccountStore")) store=((id(*)(id,SEL))st(g_m))((id)accCls,sel_registerName("ams_sharedAccountStore"));
 if(store && responds(store,"ams_activeiTunesAccount")) acct=((id(*)(id,SEL))st(g_m))(store,sel_registerName("ams_activeiTunesAccount"));
 if(acct){
  id (*f_md)(long,id)=(id(*)(long,id))(void*)((u64)base+0x26128ULL);
  id md=f_md(1,acct);
  if(md){ apply_hdr(mreq,md,"X-Apple-MD"); apply_hdr(mreq,md,"X-Apple-MD-M"); rp_log("md_ok",""); } else rp_log("md_nil","");
 } else rp_log("acct_nil","");
}
static void try_replay(id self, SEL _cmd, id req, unsigned long long spid, id activity, id error, id origDone){
 if(g_rp_seq>=4) return;
 id ui=responds(error,"userInfo")?((id(*)(id,SEL))st(g_m))(error,sel_registerName("userInfo")):0;
 id spd=dget(ui,"AMSServerPayload"); if(!spd) return;
 id dialog=dget(spd,"dialog"); if(!dialog) return;
 id act=dget(dialog,"okButtonAction"); if(!act) return;
 id bp=dget(act,"buyParams"); if(!is_str(bp)) return;
 const char *bps=u8s(bp); if(!bps || strlen(bps)<40) return;
 id metrics=dget(spd,"metrics"); id au=dget(metrics,"actionUrl");
 const char *aus=(is_str(au) && u8s(au)[0])?u8s(au):"p37-buy.itunes.apple.com/WebObjects/MZBuy.woa/wa/buyProduct";
 if(has(aus,"http://")||has(aus,"https://")) snprintf(g_rp_url,sizeof(g_rp_url),"%s%c%s",aus,has(aus,"?")?'&':'?',bps);
 else snprintf(g_rp_url,sizeof(g_rp_url),"https://%s?%s",aus,bps);
 id nsurl=((id(*)(id,SEL,id))st(g_m))(objc_getClass("NSURL"),sel_registerName("URLWithString:"),str_c(g_rp_url));
 if(!nsurl){ rp_log("bad url",""); return; }
 id mreq=((id(*)(id,SEL))st(g_m))(req,sel_registerName("mutableCopy"));
 if(!mreq){ rp_log("no mreq",""); return; }
 ((void(*)(id,SEL,id))st(g_m))(mreq,sel_registerName("setURL:"),nsurl);
 ((void(*)(id,SEL,id))st(g_m))(mreq,sel_registerName("setHTTPMethod:"),str_c("GET"));
 ((void(*)(id,SEL,id))st(g_m))(mreq,sel_registerName("setHTTPBody:"),0);
 ((void(*)(id,SEL,id,id))st(g_m))(mreq,sel_registerName("setValue:forHTTPHeaderField:"),0,str_c("Content-Length"));
 ((void(*)(id,SEL,id,id))st(g_m))(mreq,sel_registerName("setValue:forHTTPHeaderField:"),0,str_c("Content-Type"));
 refresh_anisette(mreq);
 if(!g_rp_done) g_rp_done=(id)_Block_copy((const void*)origDone);
 g_rp_req=mreq;
 if(!g_rp_self) g_rp_self=self;
 g_rp_seq++;
 rp_log("sending GET url=",g_rp_url);
 int rp_dummy=g_rp_seq;
 void (^rblk)(id,id) = ^(id result2, id error2){
  if(rp_dummy==-999) return;
  rp_log("response result=",result2?"yes":"nil");
  log_result(result2,error2,g_rp_url);
  void (^done)(id,id)=g_rp_done;
  if(done){ g_rp_done=0; done(result2,error2); }
 };
 id rblkCopy=(id)_Block_copy((const void*)rblk);
 int cb1_dummy=g_rp_seq;
 void (^cb1)(id) = ^(id task){
  if(cb1_dummy==-999) return;
  id cls=task?((id(*)(id,SEL))st(g_m))(task,sel_registerName("class")):0;
  id cd=cls?((id(*)(id,SEL))st(g_m))(cls,sel_registerName("description")):0;
  rp_log("h1 taskcls=",cd?u8s(cd):"nil");
  if(task && responds(task,"resume")){ ((void(*)(id,SEL))st(g_m))(task,sel_registerName("resume")); rp_log("resumed","yes"); }
  else rp_log("resume missing","");
 };
 id cb1Copy=(id)_Block_copy((const void*)cb1);
 id t=orig_sess_create(self,_cmd,mreq,spid,activity,cb1Copy,rblkCopy);
 rp_log("ret task=",t?"yes":"nil");
 if(t && responds(t,"resume") && !responds(t,"class")) ((void(*)(id,SEL))st(g_m))(t,sel_registerName("resume"));
}
static id (*orig_sess_create)(id, SEL, id, unsigned long long, id, id, id);
static id h_sess(id self, SEL _cmd, id req, unsigned long long sp, id activity, id h1, id h2){
 const char *u=requrl(req);
 log_req("AMSREQ", req);
 if(orig_sess_create==0) return 0;
 int interesting = has(u,"buy.itunes")||has(u,"MZFinance")||has(u,"MZBuy")||has(u,"downloaddispatch")||has(u,"offers/device")||has(u,"volumeStore")||has(u,"purchase")||has(u,"/bag.xml")||has(u,"apiToken")||has(u,"gsa.apple")||has(u,"amp-api");
 if(interesting && h2){
  const char *up = u?strdup(u):"";
  void (^origDone)(id,id) = (void (^)(id,id))h2;
  void (^wr)(id,id) = ^(id result, id error){
   log_result(result, error, up);
   if(error && has(up,"MZBuy.woa/wa/buyProduct") && g_rp_seq<4){
    try_replay(self, _cmd, req, sp, activity, error, origDone);
    return;
   }
   origDone(result, error);
  };
  return orig_sess_create(self,_cmd,req,sp,activity,h1,(id)wr);
 }
 return orig_sess_create(self,_cmd,req,sp,activity,h1,h2);
}
static void (*orig_start_purchase)(id, SEL, id, id);
static void h_start_purchase(id self, SEL _cmd, id purchase, id handler){
 char b[300]; b[0]=0;
 if(purchase){
  SEL isel=sel_registerName("itemID"); SEL bsel=sel_registerName("bundleID");
  s64 item=-1; const char *bid="";
  if(((char(*)(id,SEL,id))st(g_m))(purchase,sel_registerName("respondsToSelector:"),isel)) item=((s64(*)(id,SEL))st(g_m))(purchase,isel);
  if(((char(*)(id,SEL,id))st(g_m))(purchase,sel_registerName("respondsToSelector:"),bsel)) bid=u8s(((id(*)(id,SEL))st(g_m))(purchase,bsel));
  snprintf(b,sizeof(b)," item=%lld bundle=%s",(long long)item,bid);
 }
 lg4("PURCHASE start","","",b);
 if(orig_start_purchase) orig_start_purchase(self,_cmd,purchase,handler);
}
#define HK(cls,sel,fn,orig) do{ Method mm=class_getInstanceMethod(cls,sel_registerName(sel)); if(mm){ orig=method_setImplementation(mm,(IMP)fn); lg4("hook ",sel," ok",""); } else lg4("hook ",sel," MISS",""); }while(0)
static int g_done_ams=0, g_done_asd=0;
static void install_hooks(void){
 if(!g_done_ams){
  id s=objc_getClass("AMSURLSession");
  lg4("probe AMSURLSession=", s?"yes":"no","","");
  if(s){ HK(s,"createDataTaskWithRequest:signpostID:activity:dataTaskCreationCompletionHandler:requestCompletionHandler:",h_sess,orig_sess_create); if(orig_sess_create) g_done_ams=1; }
 }
 if(!g_done_asd){
  id p=objc_getClass("ASDPurchaseManager");
  lg4("probe ASDPurchaseManager=", p?"yes":"no","","");
  if(p){ HK(p,"startPurchase:withResultHandler:",h_start_purchase,orig_start_purchase); if(orig_start_purchase) g_done_asd=1; }
 }
}
static void *watch_thread(void *arg){
 (void)arg;
 extern int usleep(unsigned int);
 for(int i=0;i<900 && (!g_done_ams||!g_done_asd);i++){
  usleep(100000);
  install_hooks();
 }
 return 0;
}
extern void _dyld_register_func_for_add_image(void (*fn)(const void*, long));
__attribute__((constructor)) static void init(void){
 g_m=(void*)&objc_msgSend;
 lg4("=== atap v7 init ===","","","");
 unsigned long th=0;
 extern int pthread_create(unsigned long*, const void*, void*(*)(void*), void*);
 extern int pthread_detach(unsigned long);
 if(pthread_create(&th,0,watch_thread,0)==0) pthread_detach(th);
}
