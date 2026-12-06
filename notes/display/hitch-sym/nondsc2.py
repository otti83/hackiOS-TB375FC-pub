import struct,sys,bisect
def macho(path):
    d=open(path,'rb').read()
    ncmds,sz=struct.unpack_from('<II',d,16)
    off=32; segs={}; fsr=None
    for i in range(ncmds):
        cmd,cs=struct.unpack_from('<II',d,off)
        if cmd==0x19:
            name=d[off+8:off+24].rstrip(b'\0').decode()
            segs[name]=struct.unpack_from('<QQQQ',d,off+24)
        elif cmd==0x26: fsr=struct.unpack_from('<II',d,off+8)
        off+=cs
    return d,segs,fsr
path=sys.argv[1]
pairs=[(int(a,16),int(b,16)) for a,b in [x.split(':') for x in sys.argv[2].split(',')]]
extra=[int(x,16) for x in sys.argv[3].split(',')] if len(sys.argv)>3 else []
d,segs,fsr=macho(path)
tv,ts,tfo,tfs=segs['__TEXT']
fs=[];o,s=fsr;b=d[o:o+s];a=tv;p=0
while p<len(b):
    v=0;sh=0
    while True:
        c=b[p];p+=1;v|=(c&0x7f)<<sh;sh+=7
        if not c&0x80:break
    if v==0:break
    a+=v;fs.append(a)
FS=set(fs)
print(len(fs),'function starts')
def fstart(v):
    i=bisect.bisect_right(fs,v)-1; return fs[i] if i>=0 else None
def ins(v):
    o=v-tv+tfo
    return struct.unpack_from('<I',d,o)[0] if 0<=o<len(d)-4 else None
allv=[x for p in pairs for x in p]+extra
lo=min(allv)
out=[]
for slide in range((lo-tv-ts)&~0x3fff, lo-tv+0x4000, 0x4000):
    if not all(tv<=v-slide<tv+ts for v in allv): continue
    score=0; det=[]
    for pc,lr in pairs:
        i=ins(lr-slide-4)
        if i is not None and (i&0xFC000000)==0x94000000:
            imm=i&0x3ffffff
            if imm&0x2000000: imm-=0x4000000
            tgt=lr-slide-4+imm*4
            if tgt==fstart(pc-slide): score+=10; det.append('BL==fn(pc)')
            elif tgt in FS: score+=1; det.append('BL->fn')
            else: det.append('BL->?')
        elif i is not None and (i&0xFFFFFC1F)==0xD63F0000: score+=1; det.append('BLR')
        else: det.append('nocall')
    out.append((score,slide,det))
out.sort(reverse=True)
for sc,sl,det in out[:4]:
    print('score',sc,'load base %#x'%(tv+sl),det)
    for v in allv:
        f=fstart(v-sl); print('   %#x -> file vm %#x  func %#x +%#x'%(v,v-sl,f,v-sl-f))
