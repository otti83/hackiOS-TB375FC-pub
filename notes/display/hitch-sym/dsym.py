import struct, sys, os, json, bisect
D='/tmp/cx1/root/System/Library/Caches/com.apple.dyld'
S=os.path.dirname(os.path.abspath(__file__))
J=json.load(open(os.path.join(S,'dsc.json')))
MAPS=[(m[1],m[2],m[3],m[0]) for m in J['maps']]
MAPS.sort()
IMGS=sorted((a,p) for a,p in J['images'])
IMGA=[a for a,_ in IMGS]
FH={}
def fopen(suf):
    p=D+'/dyld_shared_cache_arm64'+('' if suf=='main' else suf)
    if p not in FH: FH[p]=open(p,'rb')
    return FH[p]
def v2f(va):
    for a,s,fo,suf in MAPS:
        if a<=va<a+s: return suf, fo+va-a
    return None
def rdv(va,n):
    r=v2f(va)
    if not r: return None
    f=fopen(r[0]); f.seek(r[1]); return f.read(n)
def image_for(va):
    i=bisect.bisect_right(IMGA,va)-1
    return IMGS[i] if i>=0 else None
CACHE={}
def load_image(base):
    if base in CACHE: return CACHE[base]
    hdr=rdv(base,32)
    magic,cpu,sub,ft,ncmds,sz,fl,res=struct.unpack('<IiiIIIII',hdr)
    lc=rdv(base+32,sz)
    off=0; segs={}; symtab=None; fstarts=None
    for i in range(ncmds):
        cmd,cs=struct.unpack_from('<II',lc,off)
        if cmd==0x19:
            name=lc[off+8:off+24].rstrip(b'\0').decode()
            vma,vms,fo,fs=struct.unpack_from('<QQQQ',lc,off+24)
            segs[name]=(vma,vms,fo,fs)
        elif cmd==2:
            symtab=struct.unpack_from('<IIII',lc,off+8)
        elif cmd==0x26:
            fstarts=struct.unpack_from('<II',lc,off+8)
        off+=cs
    syms=[]
    le=segs.get('__LINKEDIT')
    text=segs['__TEXT']
    if symtab and le:
        so,ns,stro,strs=symtab
        nl=rdv(le[0]+so-le[2],16*ns); st=rdv(le[0]+stro-le[2],strs)
        for i in range(ns):
            sx,ty,sect,desc,val=struct.unpack_from('<IBBHQ',nl,16*i)
            if ty&0xe0: continue
            if (ty&0x0e)==0x0e and val:
                nm=st[sx:st.index(b'\0',sx)].decode('latin1')
                syms.append((val,nm))
    fs=[]
    if fstarts and le:
        o,s=fstarts; b=rdv(le[0]+o-le[2],s); addr=text[0]; p=0
        while p<len(b):
            v=0;sh=0
            while True:
                c=b[p];p+=1;v|=(c&0x7f)<<sh;sh+=7
                if not c&0x80: break
            if v==0: break
            addr+=v; fs.append(addr)
    CACHE[base]=(sorted(syms),fs,text)
    return CACHE[base]
LOCAL=None
def local_syms(base):
    global LOCAL
    p=D+'/dyld_shared_cache_arm64.symbols'
    f=open(p,'rb')
    h=f.read(0x200)
    lso,lss=struct.unpack_from('<QQ',h,0x48)
    f.seek(lso); info=f.read(24)
    nlo,nlc,sto,sts,eo,ec=struct.unpack('<6I',info)
    if LOCAL is None:
        f.seek(lso+eo); e=f.read(16*ec)
        LOCAL={}
        for i in range(ec):
            dof,si,cnt=struct.unpack_from('<QII',e,16*i)
            LOCAL[0x180000000+dof]=(si,cnt)
    if base not in LOCAL: return []
    si,cnt=LOCAL[base]
    f.seek(lso+nlo+16*si); nl=f.read(16*cnt)
    out=[]
    for i in range(cnt):
        sx,ty,sect,desc,val=struct.unpack_from('<IBBHQ',nl,16*i)
        if ty&0xe0: continue
        if (ty&0x0e)==0x0e and val:
            f.seek(lso+sto+sx); nm=f.read(200).split(b'\0')[0].decode('latin1')
            out.append((val,nm))
    return out
def sym(va, uselocal=True):
    im=image_for(va)
    if not im: return '?'
    base,path=im
    syms,fs,text=load_image(base)
    name=os.path.basename(path)
    if not (text[0]<=va<text[0]+text[1]):
        return '%s(+%#x, outside __TEXT)'%(name,va-base)
    key=('L',base)
    if uselocal and key not in CACHE:
        try: CACHE[key]=sorted(set(s for s in syms if s[1]!='<redacted>')|set(local_syms(base)))
        except Exception as ex: CACHE[key]=syms; print('local err',ex,file=sys.stderr)
    allsyms=CACHE.get(key,syms)
    i=bisect.bisect_right(allsyms,(va,'\xff'))-1
    j=bisect.bisect_right(fs,va)-1
    fstart=fs[j] if j>=0 else None
    if i>=0:
        a,n=allsyms[i]
        if fstart is None or a>=fstart:
            return '%s`%s+%#x'%(name,n,va-a)
    return '%s`func_%x+%#x (unnamed)'%(name,fstart,va-fstart) if fstart else '%s+%#x'%(name,va-base)
if __name__=='__main__':
    slide=int(sys.argv[1],16)
    for a in sys.argv[2:]:
        v=int(a,16); print(a, sym(v-slide))
