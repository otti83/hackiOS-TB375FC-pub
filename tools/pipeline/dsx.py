import struct, sys, glob, bisect, pickle, subprocess, mmap, os
D='/root/osmnt2/root/System/Library/Caches/com.apple.dyld/'
files=[]
for f in sorted(glob.glob(D+'dyld_shared_cache_arm64*')):
    if f.endswith('.symbols') or f.endswith('.map') or f.endswith('.atlas'): continue
    fh=open(f,'rb'); m=mmap.mmap(fh.fileno(),0,access=mmap.ACCESS_READ)
    if m[:4]!=b'dyld': continue
    mo,mc=struct.unpack_from('<II',m,0x10)
    for i in range(mc):
        a,s,o=struct.unpack_from('<QQQ',m,mo+i*32)
        files.append((a,s,o,m))
files.sort(key=lambda x:x[0])
def rd(v,n):
    for a,s,o,m in files:
        if a<=v<a+s: return m[o+v-a:o+v-a+n]
    return None
def cstr(v):
    b=rd(v,200)
    if not b: return None
    e=b.find(b'\0')
    if e<2: return None
    s=b[:e]
    if all(32<=c<127 for c in s): return s.decode()
    return None
def ptr(v):
    b=rd(v,8)
    if not b: return None
    p=struct.unpack('<Q',b)[0]
    return p & 0xfffffffff  # strip chained-fixup high bits (approx)
syms=pickle.load(open('/root/symcache.pkl','rb')); addrs=[a for a,_ in syms]
def sym(v):
    i=bisect.bisect_right(addrs,v)-1
    if i<0: return None,0
    return syms[i][1], v-syms[i][0]
def stubtarget(v):
    b=rd(v,16)
    if not b: return None
    w=struct.unpack('<4I',b)
    if (w[0]&0x9f00001f)==0x90000010:
        imm=(((w[0]>>5)&0x7ffff)<<2)|((w[0]>>29)&3)
        if imm&(1<<20): imm-=1<<21
        page=(v&~0xfff)+(imm<<12)
        if (w[1]&0xffc003ff)==0x91000210: return page+((w[1]>>10)&0xfff)
        if (w[1]&0xffc003ff)==0xf9400210:
            p=ptr(page+((w[1]>>10)&0xfff)*8); return p
    return None
def name(v):
    n,off=sym(v)
    if n and off==0: return n
    t=stubtarget(v)
    if t:
        n2,o2=sym(t)
        if n2 and o2==0: return 'stub->'+n2
        return 'stub->%x'%t
    return '%s+0x%x'%(n,off) if n else hex(v)
if __name__=='__main__':
    arg=sys.argv[1]
    if arg.startswith('0x'): start=int(arg,16)
    else:
        start=[a for a,n in syms if n==arg][0]
    i=bisect.bisect_right(addrs,start)
    end=syms[i][0] if i<len(syms) else start+0x400
    if len(sys.argv)>2: end=start+int(sys.argv[2],16)
    end=min(end,start+0x4000)
    raw=rd(start,end-start)
    txt='\n'.join('0x%02x 0x%02x 0x%02x 0x%02x'%tuple(raw[k:k+4]) for k in range(0,len(raw),4))
    out=subprocess.run(['llvm-mc','--disassemble','-triple=arm64','-mattr=+v8.5a,+pauth'],input=txt,capture_output=True,text=True).stdout
    lines=[l.strip() for l in out.splitlines() if l.strip() and not l.strip().startswith('.')]
    regs={}
    print('==',name(start))
    for k,l in enumerate(lines):
        pc=start+4*k; ann=''
        wd=struct.unpack_from('<I',raw,4*k)[0]
        if (wd&0x9f000000)==0x90000000:
            imm=(((wd>>5)&0x7ffff)<<2)|((wd>>29)&3)
            if imm&(1<<20): imm-=1<<21
            regs[wd&31]=(pc&~0xfff)+(imm<<12)
        elif (wd&0xffc00000)==0x91000000 and ((wd>>5)&31) in regs:
            t=regs[(wd>>5)&31]+((wd>>10)&0xfff); s=cstr(t)
            if s is None:
                # cfstring?
                p=ptr(t+16); s2=cstr(p) if p else None
                ann='-> %x %s'%(t, ('@"%s"'%s2) if s2 else name(t))
            else: ann='-> "%s"'%s
        elif (wd&0xffc00000)==0xf9400000 and ((wd>>5)&31) in regs:
            t=regs[(wd>>5)&31]+((wd>>10)&0xfff)*8; p=ptr(t); s=cstr(p) if p else None
            ann='[%x] %s'%(t, ('sel/str "%s"'%s) if s else (name(p) if p else ''))
        elif (wd&0xfc000000)==0x94000000:
            off=wd&0x3ffffff
            if off&(1<<25): off-=1<<26
            ann='-> '+name(pc+off*4)
        elif (wd&0xff000010)==0x54000000 or (wd&0x7e000000)==0x34000000 or (wd&0xfc000000)==0x14000000:
            pass
        print('%x  %-40s %s'%(pc,l,ann))
