import sys,re,struct
from array import array
f='/root/dsc2/dyld_shared_cache_arm64.17'
base=0x1b3874000
b=open(f,'rb').read()
q=array('Q'); q.frombytes(b[:len(b)//8*8])
def strs(names):
    out={}
    for n in names:
        for m in re.finditer(b'\x00'+re.escape(n.encode())+b'\x00',b):
            out[n]=base+m.start()+1; break
    return out
names=sys.argv[1:]
S=strs(names)
print({k:hex(v) for k,v in S.items()})
for mask in ((1<<34)-1,(1<<36)-1,(1<<43)-1):
    cnt=0
    for i in range(2,len(q)):
        v=q[i]
        for n,a in S.items():
            if (v&mask)==a-0x180000000 :
                print('mask',hex(mask),n,'cfstring at',hex(base+(i-2)*8),'raw',hex(v)); cnt+=1
    if cnt: break
